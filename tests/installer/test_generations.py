#!/usr/bin/env python3
"""Library generations: packages installed into ~/.local/share/workbench/lib/gen-<id>/, switched in through the
lib/current link; the restarts they cause; and the guard that keeps an install or rollback away from a running relay.

Every test installs the fixture manifest in tests/installer/fixtures/generations (copied, so a test can change a
file) into a scratch home with this checkout's installer. Launchers are run as fresh processes with HOME pointing at
that scratch home, through the bootstrap every entry file starts with.
"""
import json
import os
from pathlib import Path
import re
import shutil
import stat
import subprocess
import sys
import tempfile
import time
import unittest
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import support  # noqa: E402
from installer import generation, packages, relays, transaction  # noqa: E402
from installer.engine import Options, Refused, Run, rollback  # noqa: E402
from installer.fsops import Home  # noqa: E402
from installer.manifest import ManifestError, load, problems  # noqa: E402
from installer.stage import stage  # noqa: E402

support.home()
REPO = support.REPO
FIXTURE = Path(__file__).resolve().parent / 'fixtures/generations'
LIB = '.local/share/workbench/lib'
CURRENT = LIB + '/current'
MONITOR = 'workspace-monitor.service'
# The bootstrap every entry file starts with, word for word (final plan, amendment 3).
BOOTSTRAP = '''import os as _os
import sys as _sys
_LIB = _os.path.expanduser('~/.local/share/workbench/lib')
_CURRENT = _os.path.join(_LIB, 'current')
_sys.path.insert(0, _os.path.realpath(_CURRENT) if _os.path.lexists(_CURRENT) else _LIB)
'''
MODULES = ('wb_workspace.api', 'wb_workspace.monitor', 'wb_relay.words', 'wb_relay.legacy.pair')
PROBE = BOOTSTRAP + f'''
import importlib, json
modules = [importlib.import_module(name) for name in {MODULES!r}]
print(json.dumps({{'path': _sys.path[0], 'files': [m.__file__ for m in modules],
                  'versions': [m.VERSION for m in modules]}}))
'''
LIBRARY_FILES = ['wb_relay/__init__.py', 'wb_relay/legacy/__init__.py', 'wb_relay/legacy/pair.py', 'wb_relay/words.py',
                 'wb_workspace/__init__.py', 'wb_workspace/api.py', 'wb_workspace/monitor.py']


def snapshot(home):
    """Everything in a home except the installer's records: path -> (kind, mode, bytes or link)."""
    found = {}
    for path in sorted(Path(home).rglob('*')):
        rel = str(path.relative_to(home))
        if rel.startswith('.local/state') or rel in ('.local',):
            continue
        info = path.lstat()
        if stat.S_ISLNK(info.st_mode):
            found[rel] = ('link', None, os.readlink(path))
        elif stat.S_ISDIR(info.st_mode):
            found[rel] = ('dir', None, None)
        else:
            found[rel] = ('file', stat.S_IMODE(info.st_mode), path.read_bytes())
    return found


class StubDesktop:
    """Enough of installer.desktop.Desktop to plan services: every unit is enabled and running."""
    masked = []

    def plan_settings(self, operations):
        return [], []

    def unit_state(self, unit):
        return {'enabled': 'enabled', 'active': 'active'}

    def plan_units(self, units, restart=()):
        return [{'unit': unit, 'before': self.unit_state(unit), 'after': {**self.unit_state(unit), 'restart': True}}
                for unit in units if unit in restart]


class Fixture(unittest.TestCase):
    def setUp(self):
        self.root = Path(tempfile.mkdtemp(prefix='workbench-generations-'))
        self.addCleanup(shutil.rmtree, self.root, ignore_errors=True)
        self.repo = self.root / 'repo'
        shutil.copytree(FIXTURE, self.repo, symlinks=True)
        self.home = self.root / 'home'
        self.home.mkdir()

    def run_for(self, log, components=None, desktop=None, **options):
        return Run(Options(home=self.home, real=False, components=components, desktop=desktop is not None, **options),
                   log=log.append, desktop=desktop, manifest=load(self.repo))

    def install(self, components=None, **options):
        log = []
        self.run_for(log, components, **options).install()
        return '\n'.join(log)

    def check(self):
        log = []
        self.run_for(log).check()
        return '\n'.join(log)

    def rollback(self, keep_changed=False, **options):
        log = []
        rollback(Options(home=self.home, real=False, **options), 'last', log=log.append, keep_changed=keep_changed)
        return '\n'.join(log)

    def bump(self, rel, version):
        """Change a fixture file's version number, as a new release of it would."""
        path = self.repo / 'payload' / rel
        path.write_text(re.sub(r'(VERSION = |ENTRY = |Version )\d+', lambda m: m[1] + str(version), path.read_text()))

    def current(self):
        return os.readlink(self.home / CURRENT)

    def generations(self):
        folder = self.home / LIB
        return sorted(p.name for p in folder.iterdir() if p.name.startswith('gen-')) if folder.is_dir() else []

    def files_of(self, name):
        root = self.home / LIB / name
        return sorted(str(p.relative_to(root)) for p in root.rglob('*') if p.is_file())

    def probe(self, bytecode=False):
        """A fresh launcher process: the bootstrap, then every fixture module; where each came from."""
        flags = ['-I'] + ([] if bytecode else ['-B'])
        result = subprocess.run([sys.executable, *flags, '-c', PROBE], env=dict(os.environ, HOME=str(self.home)),
                                capture_output=True, text=True, timeout=60)
        self.assertEqual(result.returncode, 0, result.stderr)
        return json.loads(result.stdout)

    def assertResolves(self, versions, name=None):
        """A fresh launcher finds one complete generation (name, default: the current one) holding these versions."""
        found = self.probe()
        name = name or self.current()
        self.assertEqual(found['path'], str((self.home / LIB / name).resolve()))
        for file in found['files']:
            self.assertTrue(file.startswith(found['path'] + '/'), file)
        self.assertEqual(found['versions'], versions)

    def backups(self):
        folder = self.home / '.local/state/workbench/backups'
        return sorted(folder.iterdir()) if folder.is_dir() else []

    def journal(self):
        return json.loads((self.backups()[-1] / 'journal.json').read_text())


class Layout(Fixture):
    def test_a_fresh_install_puts_the_libraries_in_one_generation(self):
        self.install()
        name = self.current()
        self.assertRegex(name, r'^gen-[0-9a-f]{16}$')
        self.assertEqual(self.generations(), [name])
        self.assertEqual(self.files_of(name), LIBRARY_FILES)
        self.assertFalse((self.home / LIB / 'wb_workspace').exists())          # never straight into lib/
        self.assertEqual(list((self.home / LIB).rglob('__pycache__')), [])    # the check wrote no bytecode
        self.assertResolves([1, 1, 1, 1])
        # Libraries and their switch first, entry files after.
        paths = [step['path'] for step in self.journal()['steps'] if step['type'] == 'path']
        switch = paths.index(CURRENT)
        self.assertTrue(all(paths.index(f'{LIB}/{name}/{rel}') < switch for rel in LIBRARY_FILES))
        for entry in ('.local/share/workspace/workspace.py', '.local/bin/agent-pair'):
            self.assertGreater(paths.index(entry), switch)

    def test_the_generation_in_use_is_known_to_every_removal(self):
        self.install()
        first = self.current()
        self.bump('workspace/lib/wb_workspace/api.py', 2)
        self.install()
        home = Home(self.home)
        self.assertTrue(generation.in_use(home, f'{LIB}/{self.current()}/wb_workspace/api.py'))
        self.assertTrue(generation.in_use(home, f'{LIB}/{self.current()}'))
        self.assertFalse(generation.in_use(home, f'{LIB}/{first}/wb_workspace/api.py'))
        self.assertFalse(generation.in_use(home, f'{LIB}/{self.current()}-other/x.py'))
        self.assertTrue(generation.inside_generation(f'{LIB}/{first}/wb_workspace/api.py'))
        self.assertTrue(generation.inside_generation(f'{LIB}/{first}'))
        for path in (CURRENT, LIB, f'{LIB}/{first}-other/x.py', 'ai-memory/rules/x.md', '.local/bin/agent-pair'):
            self.assertFalse(generation.inside_generation(path), path)

    def test_check_shows_one_line_for_the_generation(self):
        out = self.check()
        self.assertRegex(out, r'generation +~/\.local/share/workbench/lib/gen-[0-9a-f]{16} ')
        self.assertNotIn('wb_workspace/api.py', out)
        self.assertFalse((self.home / '.local').exists())

    def test_a_changed_library_gets_a_new_generation_and_keeps_the_old_one(self):
        self.install()
        first = self.current()
        kept = snapshot(self.home / LIB / first)
        self.bump('workspace/lib/wb_workspace/api.py', 2)
        self.install()
        second = self.current()
        self.assertNotEqual(second, first)
        self.assertEqual(self.generations(), sorted([first, second]))
        self.assertEqual(snapshot(self.home / LIB / first), kept)
        self.assertResolves([2, 1, 1, 1])

    def test_a_reinstall_without_changes_makes_no_generation(self):
        self.install()
        installed = snapshot(self.home)
        self.assertIn('nothing was changed', self.install())
        self.assertEqual(snapshot(self.home), installed)
        self.assertEqual(len(self.generations()), 1)
        self.assertEqual(len(self.backups()), 1)

    def test_a_generation_carries_the_packages_this_install_leaves_alone(self):
        self.install()
        self.bump('workspace/lib/wb_workspace/api.py', 2)
        self.bump('agents/lib/wb_relay/words.py', 2)        # a newer relay, not installed this time
        self.install(components=['workspace'])
        self.assertEqual(self.files_of(self.current()), LIBRARY_FILES)
        self.assertResolves([2, 1, 1, 1])

    def test_every_published_generation_is_kept_and_listed(self):
        """decision: relays-keep-their-release: a relay pinned to any of them keeps running it; nothing prunes."""
        self.install()
        first = self.current()
        self.bump('workspace/lib/wb_workspace/api.py', 2)
        self.install()
        second = self.current()
        self.probe(bytecode=True)               # a launcher leaves bytecode in the generation it used
        self.bump('workspace/lib/wb_workspace/api.py', 3)
        out = self.install()
        self.assertEqual(self.generations(), sorted([first, second, self.current()]))
        self.assertNotIn('older library generation', out)
        self.assertResolves([3, 1, 1, 1])
        listed = self.check()
        for name in (first, second):
            self.assertIn(f'~/{LIB}/{name} (kept)', listed)
        self.assertIn(f'~/{LIB}/{self.current()} (in use for new relays)', listed)


INTERRUPT = '''
import os, sys
sys.path.insert(0, {repo!r})
from pathlib import Path
from installer import transaction
from installer.engine import Options, Run
from installer.manifest import load
original = transaction.Transaction._do
def stop(self, step):
    if step.get('path') == {current!r} and {before!r}:
        os._exit(9)     # killed with the generation written, before current switches
    original(self, step)
    if step.get('path') == {current!r}:
        os._exit(9)     # killed right after the switch, before the entry files
transaction.Transaction._do = stop
Run(Options(home=Path({home!r}), real=False), log=lambda *a: None, manifest=load(Path({fixture!r}))).install()
'''

ROLLBACK_INTERRUPT = '''
import os, sys
sys.path.insert(0, {repo!r})
from pathlib import Path
from installer import transaction
from installer.engine import Options, rollback
original = transaction.restore
def stop_after_the_switch(*args, progress=None, **kwargs):
    def tracked(item):
        progress(item)
        if item == '~/' + {current!r}:
            os._exit(9)     # killed right after current switched back
    return original(*args, progress=tracked, **kwargs)
transaction.restore = stop_after_the_switch
rollback(Options(home=Path({home!r}), real=False), 'last', log=lambda *a: None)
'''

HOOK = BOOTSTRAP + '''
import importlib, json, pathlib, time
pathlib.Path(_sys.argv[2]).write_text(_sys.path[0])
while not pathlib.Path(_sys.argv[1]).exists():
    time.sleep(0.02)
modules = [importlib.import_module(name) for name in ('wb_workspace.api', 'wb_workspace.monitor')]
print(json.dumps({'files': [m.__file__ for m in modules], 'versions': [m.VERSION for m in modules]}))
'''


def without(found, names):
    """A home snapshot without these generation folders."""
    return {k: v for k, v in found.items() if not any(k == f'{LIB}/{n}' or k.startswith(f'{LIB}/{n}/') for n in names)}


class Recovery(Fixture):
    def script(self, text):
        result = subprocess.run([sys.executable, '-c', text.format(repo=str(REPO), current=CURRENT, home=str(self.home),
                                                                  fixture=str(self.repo), before=self.before_switch)],
                                capture_output=True, text=True, timeout=120)
        self.assertEqual(result.returncode, 9, result.stderr)

    before_switch = None

    def upgrade_killed(self, before):
        self.install()
        self.first = self.current()
        self.installed = snapshot(self.home)
        self.bump('workspace/lib/wb_workspace/api.py', 2)
        self.bump('workspace/workspace.py', 2)
        self.before_switch = before
        self.script(INTERRUPT)

    def recover(self, published):
        """The rollback of the killed upgrade puts back everything but a generation it published: a switch that
        happened, even one the journal had not yet recorded, keeps its generation (decision: relays-keep-their-release);
        a generation written but never switched to goes."""
        new = [name for name in self.generations() if name != self.first]
        with self.assertRaises(Refused) as refused:
            self.install()
        self.assertIn('did not finish', str(refused.exception))
        self.rollback()
        self.assertEqual(self.generations(), sorted([self.first] + (new if published else [])))
        self.assertEqual(without(snapshot(self.home), new), self.installed)
        self.assertResolves([1, 1, 1, 1], self.first)
        self.install()
        self.assertResolves([2, 1, 1, 1])

    def test_killed_before_the_switch_leaves_the_old_generation_in_use(self):
        self.upgrade_killed(before=True)
        self.assertEqual(self.current(), self.first)
        self.assertResolves([1, 1, 1, 1])
        self.recover(published=False)

    def test_killed_after_the_switch_leaves_the_new_complete_generation_in_use(self):
        self.upgrade_killed(before=False)
        self.assertNotEqual(self.current(), self.first)
        self.assertResolves([2, 1, 1, 1])
        self.assertIn('ENTRY = 1', (self.home / '.local/share/workspace/workspace.py').read_text())   # entries after
        self.recover(published=True)

    def test_a_generation_damaged_before_the_switch_is_never_used(self):
        self.install()
        first, installed = self.current(), snapshot(self.home)
        self.bump('workspace/lib/wb_workspace/api.py', 2)
        original = transaction.Transaction._do

        def damaged_first(self_, step):
            if step.get('path') == CURRENT:     # something writes into the new generation after it was written
                (self.home / LIB / step['library']['generation'] / 'wb_workspace/api.py').write_text('broken(\n')
            original(self_, step)

        with mock.patch.object(transaction.Transaction, '_do', damaged_first), self.assertRaises(ValueError) as stopped:
            self.install()
        self.assertIn('not what was written', str(stopped.exception))
        self.assertEqual(self.current(), first)
        self.assertResolves([1, 1, 1, 1])
        # The damaged file was written by someone else, so the undo keeps it and says so, as for any such file.
        self.assertEqual(self.journal()['status'], 'failed')
        self.rollback(keep_changed=True)
        self.assertEqual({k: v for k, v in snapshot(self.home).items() if not k.startswith(LIB + '/gen-')},
                         {k: v for k, v in installed.items() if not k.startswith(LIB + '/gen-')})
        self.install()                          # the next installation writes the generation whole again
        self.assertResolves([2, 1, 1, 1])

    def test_a_library_that_does_not_compile_stops_the_plan(self):
        self.install()
        installed = snapshot(self.home)
        (self.repo / 'payload/workspace/lib/wb_workspace/api.py').write_text('VERSION = (\n')
        with self.assertRaises(Refused) as refused:
            self.install()
        self.assertIn('wb_workspace/api.py does not compile', str(refused.exception))
        self.assertEqual(snapshot(self.home), installed)
        self.assertEqual(len(self.backups()), 1)

    def test_rollback_returns_to_the_previous_generation(self):
        self.install()
        first, installed = self.current(), snapshot(self.home)
        self.bump('workspace/lib/wb_workspace/api.py', 2)
        self.bump('workspace/workspace.py', 2)
        self.install()
        second = self.current()
        self.probe(bytecode=True)       # bytecode in the new generation, which the rollback must take with it
        self.rollback()
        self.assertEqual(self.current(), first)
        self.assertIn(second, self.generations())       # published, so kept (decision: relays-keep-their-release)
        self.assertEqual(without(snapshot(self.home), [second]), installed)
        self.assertResolves([1, 1, 1, 1])

    def test_a_rollback_killed_after_switching_back_leaves_the_previous_generation_in_use(self):
        self.install()
        first = self.current()
        self.bump('workspace/lib/wb_workspace/api.py', 2)
        self.install()
        self.script(ROLLBACK_INTERRUPT)
        self.assertEqual(self.current(), first)
        self.assertResolves([1, 1, 1, 1])
        self.rollback()
        self.assertEqual(len(self.generations()), 2)    # the second, published, is kept
        self.assertIn(first, self.generations())
        self.assertEqual(self.current(), first)
        self.assertEqual(self.journal()['status'], 'rolled-back')

    def test_rollback_refuses_to_switch_back_to_a_generation_removed_by_hand(self):
        self.install()
        first = self.current()
        self.bump('workspace/lib/wb_workspace/api.py', 2)
        self.install()
        second = self.current()
        shutil.rmtree(self.home / LIB / first)          # nothing prunes now; only a person removes one
        with self.assertRaises(transaction.RollbackRefused) as refused:
            self.rollback()
        self.assertIn('no longer kept', str(refused.exception))
        self.assertEqual(self.current(), second)
        self.assertResolves([2, 1, 1, 1])
        # --keep-changed waives changes made since, never this: the generation in use would lose its files.
        before = snapshot(self.home)
        with self.assertRaises(transaction.RollbackRefused) as refused:
            self.rollback(keep_changed=True)
        self.assertIn('no longer kept', str(refused.exception))
        self.assertEqual(self.current(), second)
        self.assertEqual(snapshot(self.home), before)
        self.assertResolves([2, 1, 1, 1])               # both packages still import

    def respelled_current(self, spell):
        """Generations A then B; the owner then points lib/current at B another way (spell(B's folder) gives the
        link text). Returns B's name."""
        self.install()
        self.bump('workspace/lib/wb_workspace/api.py', 2)
        self.install()
        second = self.current()
        link = self.home / CURRENT
        link.unlink()
        link.symlink_to(spell(self.home / LIB / second))
        return second

    def test_another_spelling_of_current_keeps_its_generation_through_any_rollback(self):
        for name, spell in (('./gen-B', lambda folder: f'./{folder.name}'), ('absolute', lambda folder: str(folder))):
            with self.subTest(name):
                self.setUp()
                second = self.respelled_current(spell)
                self.assertResolves([2, 1, 1, 1], second)       # the launcher follows it to B
                with self.assertRaises(transaction.RollbackRefused):
                    self.rollback()                               # current changed since: refused
                self.assertResolves([2, 1, 1, 1], second)
                self.rollback(keep_changed=True)                  # keeps the link, so keeps what it points to
                self.assertEqual(self.files_of(second), LIBRARY_FILES)
                self.assertResolves([2, 1, 1, 1], second)       # both packages still import

    def test_a_generation_named_alias_of_current_keeps_the_generation_it_reaches(self):
        # gen-0123456789abcdef looks like a generation but is a link to B: the launcher follows both links to B.
        alias = 'gen-0123456789abcdef'
        second = self.respelled_current(lambda folder: alias)
        (self.home / LIB / alias).symlink_to(second)
        self.assertResolves([2, 1, 1, 1], second)
        with self.assertRaises(transaction.RollbackRefused):
            self.rollback()
        self.rollback(keep_changed=True)
        self.assertEqual(self.files_of(second), LIBRARY_FILES)
        self.assertResolves([2, 1, 1, 1], second)               # both packages still import

    def test_an_unplaceable_current_does_not_stop_a_rollback_that_removes_no_library(self):
        self.install()
        self.install(components=['notes'])                       # a later installation of notes only
        link = self.home / CURRENT
        target = os.readlink(link)
        link.unlink()
        link.symlink_to(self.root / 'nowhere-the-installer-knows')
        self.rollback()
        self.assertFalse((self.home / '.local/share/notes/readme.md').exists())
        self.assertEqual(self.journal()['status'], 'rolled-back')
        link.unlink()
        link.symlink_to(target)
        self.assertResolves([1, 1, 1, 1])

    def test_a_current_the_installer_cannot_place_stops_every_generation_removal(self):
        self.install()
        self.bump('workspace/lib/wb_workspace/api.py', 2)
        self.install()
        second = self.current()
        elsewhere = self.root / 'elsewhere'
        shutil.copytree(self.home / LIB / second, elsewhere)    # importable, but not a generation of this home
        link = self.home / CURRENT
        link.unlink()
        link.symlink_to(elsewhere)
        before = snapshot(self.home)
        for keep_changed in (False, True):
            with self.subTest(keep_changed=keep_changed), self.assertRaises(transaction.RollbackRefused) as refused:
                self.rollback(keep_changed=keep_changed)
            self.assertIn('cannot match', str(refused.exception))
        self.assertEqual(snapshot(self.home), before)
        self.assertEqual(self.files_of(second), LIBRARY_FILES)

    def test_an_old_hook_process_resolves_exactly_one_generation(self):
        self.install()
        first = (self.home / LIB / self.current()).resolve()
        go, resolved = self.root / 'go', self.root / 'resolved'
        hook = subprocess.Popen([sys.executable, '-I', '-B', '-c', HOOK, str(go), str(resolved)],
                                env=dict(os.environ, HOME=str(self.home)), stdout=subprocess.PIPE, text=True)
        self.addCleanup(lambda: hook.poll() is None and hook.kill())
        deadline = time.monotonic() + 30
        while not resolved.exists() and time.monotonic() < deadline:
            time.sleep(0.02)
        self.assertEqual(resolved.read_text(), str(first))
        self.bump('workspace/lib/wb_workspace/api.py', 2)
        self.bump('workspace/lib/wb_workspace/monitor.py', 2)
        self.install()                          # the upgrade, while the hook is between its imports
        go.write_text('')
        out, _ = hook.communicate(timeout=60)
        found = json.loads(out)
        self.assertEqual(found['versions'], [1, 1])
        self.assertTrue(all(file.startswith(str(first) + '/') for file in found['files']), found['files'])
        self.assertResolves([2, 2, 1, 1])       # a fresh one takes the new generation, whole


class Restarts(Fixture):
    def restarts(self):
        log = []
        run = self.run_for(log, desktop=StubDesktop())
        _, units, _ = run.desktop_steps(run.plan())
        return [step['unit'] for step in units if step['after'].get('restart')]

    def test_a_monitor_library_change_restarts_the_monitor_once(self):
        self.install()
        self.bump('workspace/lib/wb_workspace/monitor.py', 2)
        self.assertEqual(self.restarts(), [MONITOR])

    def test_the_entry_file_and_the_palette_restart_it_too(self):
        self.install()
        for rel in ('workspace/workspace.py', 'workspace/palette.py'):
            self.bump(rel, 2)
            with self.subTest(rel):
                self.assertEqual(self.restarts(), [MONITOR])
            self.install()

    def test_an_unrelated_change_restarts_nothing(self):
        self.install()
        self.bump('workspace/other.txt', 2)
        self.assertEqual(self.restarts(), [])
        self.bump('agents/lib/wb_relay/words.py', 2)        # a library the monitor does not import
        self.assertEqual(self.restarts(), [])


class Guard(Fixture):
    def fake_relay(self, mode='running', live=True, name='fake', state=None, its_home=None):
        """A relay folder like agent-pair keeps (in state, default this home's), and (live) a process started the
        way the relay is, `<python> <agent-pair> relay <folder>`, with HOME its_home (default: the suite's own)."""
        folder = (state or self.home / '.local/state/agent-pair') / 'pairs' / name
        folder.mkdir(parents=True)
        (folder / 'status.json').write_text(json.dumps({'mode': mode}))
        (folder / 'config.json').write_text(json.dumps({'folder': str(self.home / 'proj')}))
        if not live:
            return folder, None
        launcher = self.root / 'fake-bin/agent-pair'
        launcher.parent.mkdir(exist_ok=True)
        launcher.write_text('import time\ntime.sleep(120)\n')
        env = dict(os.environ, **({'HOME': str(its_home)} if its_home else {}))
        process = subprocess.Popen([sys.executable, str(launcher), 'relay', str(folder)], env=env)
        self.addCleanup(process.wait)
        self.addCleanup(process.kill)
        return folder, process

    def test_a_viewer_opening_the_launcher_and_a_relay_folder_is_not_a_relay(self):
        self.upgrade()
        folder, relay = self.fake_relay()
        relay.kill()
        relay.wait()
        viewer = self.root / 'viewer.py'                # a program shown agent-pair, the word relay and the folder
        viewer.write_text('import time\ntime.sleep(120)\n')
        process = subprocess.Popen([sys.executable, str(viewer), str(self.root / 'fake-bin/agent-pair'), 'relay',
                                    str(folder)])
        self.addCleanup(process.wait)
        self.addCleanup(process.kill)
        self.install()
        self.assertResolves([2, 1, 1, 1])

    def test_the_launcher_and_its_relay_subcommand_are_read_where_they_stand(self):
        launcher = '/home/someone/.local/bin/agent-pair'
        for argv, folder in ((['/usr/bin/python3', launcher, 'relay', '/f'], '/f'),
                             (['python3.11', launcher, 'relay', 'f'], 'f'),
                             ([launcher, 'relay', '/f'], '/f'),
                             (['less', launcher, 'relay', '/f'], None),
                             (['/usr/bin/python3', '/tmp/view.py', launcher, 'relay', '/f'], None),
                             (['/usr/bin/python3', launcher, 'status', 'relay', '/f'], None),
                             (['/usr/bin/python3', launcher, 'relay'], None),
                             (['/usr/bin/python3', '/opt/not-agent-pair', 'relay', '/f'], None),
                             # Interpreter options before the launcher: skipped, a value with -X and -W too.
                             (['python3', '-B', launcher, 'relay', '/f'], '/f'),
                             (['python3', '-I', launcher, 'relay', '/f'], '/f'),
                             (['python3', '-X', 'dev', launcher, 'relay', '/f'], '/f'),
                             (['python3', '-Xdev', '-W', 'ignore', '-B', launcher, 'relay', '/f'], '/f'),
                             (['python3', '--', launcher, 'relay', '/f'], '/f'),
                             # A command or a module instead of a script, and a viewer behind options: no relay.
                             (['python3', '-c', 'pass', launcher, 'relay', '/f'], None),
                             (['python3', '-m', 'viewer', launcher, 'relay', '/f'], None),
                             (['python3', '-B', '/tmp/view.py', launcher, 'relay', '/f'], None),
                             (['python3', '-X'], None),
                             # The long option with a value (python3 --help), separate or after "=".
                             (['python3', '--check-hash-based-pycs', 'always', launcher, 'relay', '/f'], '/f'),
                             (['python3', '--check-hash-based-pycs=always', launcher, 'relay', '/f'], '/f'),
                             # A bare "-" reads the program from standard input: no script, so no relay.
                             (['python3', '-', launcher, 'relay', '/f'], None),
                             # Short options clustered as Python reads them: -X's value next, -c runs a command.
                             (['python3', '-BX', 'dev', launcher, 'relay', '/f'], '/f'),
                             (['python3', '-Bc', 'pass', launcher, 'relay', '/f'], None),
                             (['python3', '-BWignore', launcher, 'relay', '/f'], '/f')):
            with self.subTest(argv=argv):
                self.assertEqual(relays.relay_operand(argv), folder)

    def test_a_relay_started_with_interpreter_options_is_found(self):
        self.upgrade()
        folder, relay = self.fake_relay()
        relay.kill()
        relay.wait()
        process = subprocess.Popen([sys.executable, '-B', '-X', 'dev', str(self.root / 'fake-bin/agent-pair'), 'relay',
                                    str(folder)])
        self.addCleanup(process.wait)
        self.addCleanup(process.kill)
        with self.assertRaises(Refused) as refused:
            self.install()
        self.assertIn(f'process {process.pid}', str(refused.exception))

    def test_a_relay_whose_state_is_elsewhere_is_found(self):
        # Started with another AGENT_PAIR_STATE: its folder is outside this home, but its process runs for it.
        self.upgrade()
        _, process = self.fake_relay(state=self.root / 'other-state', its_home=self.home)
        with self.assertRaises(Refused) as refused:
            self.install()
        self.assertIn(f'process {process.pid}', str(refused.exception))

    def test_a_relay_of_another_home_does_not_count(self):
        self.upgrade()
        self.fake_relay(state=self.root / 'other-state', its_home=self.root / 'another-home')
        self.install()
        self.assertResolves([2, 1, 1, 1])

    def test_a_relay_folder_that_cannot_be_read_refuses_unless_forced(self):
        self.upgrade()
        folder, _ = self.fake_relay()
        folder.chmod(0o000)
        self.addCleanup(folder.chmod, 0o755)
        with self.assertRaises(Refused) as refused:
            self.install()
        self.assertIn('cannot tell whether a relay is running', str(refused.exception))
        self.assertIn('--force-while-relay-runs', str(refused.exception))
        out = self.install(force_relay=True)
        self.assertIn('cannot tell whether a relay is running', out)
        self.assertResolves([2, 1, 1, 1])

    def test_processes_that_cannot_be_inspected_refuse(self):
        self.upgrade()
        fake = self.root / 'fake-proc'
        (fake / '4242').mkdir(parents=True)
        (fake / '4242/cmdline').write_bytes(b'python3\0agent-pair\0relay\0/somewhere\0')
        (fake / '4242/cmdline').chmod(0o000)          # a process of this user whose command cannot be read
        self.addCleanup((fake / '4242/cmdline').chmod, 0o644)
        for proc in (self.root / 'no-proc-at-all', fake):
            with self.subTest(proc=proc.name), mock.patch.object(relays, 'PROC', str(proc)), \
                    self.assertRaises(Refused) as refused:
                self.install()
            self.assertIn('cannot tell whether a relay is running', str(refused.exception))
        self.assertEqual(self.files_of(self.current()), LIBRARY_FILES)
        self.assertResolves([1, 1, 1, 1])

    def upgrade(self):
        self.install()
        self.bump('workspace/lib/wb_workspace/api.py', 2)

    def test_a_running_relay_stops_an_install_before_packages_and_files(self):
        self.upgrade()
        _, process = self.fake_relay()
        before, installed = snapshot(self.home), []
        with mock.patch.object(Run, 'missing', lambda run: (['a-package'], [])), \
                mock.patch.object(packages, 'install_apt', lambda names, log: installed.extend(names)), \
                self.assertRaises(Refused) as refused:
            self.install()
        message = str(refused.exception)
        for words in ('~/proj', f'process {process.pid}', 'agent-pair end', '--force-while-relay-runs'):
            self.assertIn(words, message)
        self.assertEqual(installed, [])
        self.assertEqual(snapshot(self.home), before)
        self.assertEqual(len(self.backups()), 1)

    def test_force_goes_ahead_with_a_warning(self):
        self.upgrade()
        self.fake_relay()
        out = self.install(force_relay=True)
        self.assertIn('--force-while-relay-runs', out)
        self.assertResolves([2, 1, 1, 1])

    def test_a_running_relay_stops_a_rollback(self):
        self.upgrade()
        self.install()
        upgraded = snapshot(self.home)
        self.fake_relay()
        with self.assertRaises(Refused) as refused:
            self.rollback()
        self.assertIn('~/proj', str(refused.exception))
        self.assertEqual(snapshot(self.home), upgraded)
        self.assertIn('--force-while-relay-runs', self.rollback(force_relay=True))
        self.assertResolves([1, 1, 1, 1])

    def test_a_stopped_relay_or_one_without_a_process_does_not_count(self):
        self.upgrade()
        self.fake_relay(mode='stopped')                     # its process lives on, but the relay has stopped
        self.install()
        self.assertResolves([2, 1, 1, 1])
        self.fake_relay(live=False, name='gone')            # says running, but no process runs it
        self.bump('workspace/lib/wb_workspace/api.py', 3)
        self.install()
        self.assertResolves([3, 1, 1, 1])

    def pin(self, folder, name):
        config = json.loads((folder / 'config.json').read_text())
        config['release'] = {'pin': 1, 'label': 'vA', 'generation': name, 'shared': 1}
        (folder / 'config.json').write_text(json.dumps(config))

    def test_a_relay_pinned_to_its_generation_lets_a_library_only_install_go_ahead(self):
        """decision: relays-keep-their-release: only a new generation and the default link change; the relay's own
        generation stays whole."""
        self.install()
        held = self.current()
        self.bump('workspace/lib/wb_workspace/api.py', 2)
        folder, _ = self.fake_relay()
        self.pin(folder, held)
        out = self.install()
        self.assertIn('each on its own release', out)
        self.assertNotEqual(self.current(), held)
        self.assertEqual(self.files_of(held), LIBRARY_FILES)   # the relay's own release, whole
        self.assertResolves([2, 1, 1, 1])

    def test_a_pinned_relay_still_stops_a_change_beyond_the_library_or_to_its_own_generation(self):
        self.upgrade()
        held = self.current()
        folder, _ = self.fake_relay()
        self.pin(folder, held)
        self.bump('workspace/workspace.py', 2)               # an entry program every relay shares
        with self.assertRaises(Refused):
            self.install()
        self.bump('workspace/workspace.py', 1)
        self.pin(folder, 'gen-0000000000000000')             # pinned to a generation that is not there: unpinned
        with self.assertRaises(Refused):
            self.install()

    def test_a_rollback_keeps_the_generation_it_published(self):
        self.install()
        first = self.current()
        self.bump('workspace/lib/wb_workspace/api.py', 2)
        self.install()
        second = self.current()
        self.rollback()
        self.assertEqual(self.current(), first)
        self.assertEqual(self.files_of(second), LIBRARY_FILES)   # a relay may have started on it
        self.assertResolves([1, 1, 1, 1])

    def test_an_install_of_notes_only_goes_ahead(self):
        self.install()
        self.fake_relay()
        self.install(components=['notes'])
        self.assertTrue((self.home / '.local/share/notes/readme.md').is_file())

    def test_check_names_the_running_relay_and_changes_nothing(self):
        self.upgrade()
        self.fake_relay()
        before = snapshot(self.home)
        out = self.check()
        self.assertIn('~/proj', out)
        self.assertIn('--force-while-relay-runs', out)
        self.assertEqual(snapshot(self.home), before)


class Staging(Fixture):
    def test_staging_lays_the_libraries_out_as_a_generation(self):
        manifest = load(self.repo)
        stage(self.home, manifest=manifest)
        name = self.current()
        self.assertEqual(self.files_of(name), LIBRARY_FILES)
        self.assertResolves([1, 1, 1, 1])
        stage(self.home, manifest=manifest)
        self.assertEqual(self.generations(), [name])


class ManifestRules(unittest.TestCase):
    def setUp(self):
        self.root = Path(tempfile.mkdtemp(prefix='workbench-generations-manifest-'))
        self.addCleanup(shutil.rmtree, self.root, ignore_errors=True)
        self.repo = self.root / 'repo'
        shutil.copytree(FIXTURE, self.repo, symlinks=True)

    def edit(self, name, old, new):
        path = self.repo / 'manifests' / name
        text = path.read_text()
        self.assertIn(old, text)
        path.write_text(text.replace(old, new, 1))

    def test_the_fixture_manifest_is_sound(self):
        manifest = load(FIXTURE)
        self.assertEqual(problems(manifest), [])
        self.assertEqual(sum(entry.library for entry in manifest.entries), len(LIBRARY_FILES))

    def test_a_library_goes_into_the_library_folder_only(self):
        self.edit('files.toml', 'target = ".local/share/workbench/lib/wb_relay"', 'target = ".local/share/wb_relay"')
        with self.assertRaises(ManifestError):
            load(self.repo)

    def test_restart_on_names_a_unit_of_its_component(self):
        self.edit('components.toml', 'restart-on = { "workspace-monitor.service"', 'restart-on = { "other.service"')
        with self.assertRaises(ManifestError):
            load(self.repo)

    def test_the_generation_name_follows_the_content(self):
        files = {'pkg/a.py': (b'A = 1\n', 0o644)}
        self.assertEqual(generation.name_for(files), generation.name_for(dict(files)))
        self.assertNotEqual(generation.name_for(files), generation.name_for({'pkg/a.py': (b'A = 2\n', 0o644)}))
        self.assertNotEqual(generation.name_for(files), generation.name_for({'pkg/a.py': (b'A = 1\n', 0o755)}))


if __name__ == '__main__':
    unittest.main(verbosity=2)
