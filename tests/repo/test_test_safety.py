#!/usr/bin/env python3
"""The test-safety guards in tests/support.py: the suites' environment, the traps, the leftover check and the
virtual display. Each test builds a scratch environment of its own, so its trapped calls stay out of the runner's log.
Run: tests/run.py repo (or run this file directly)."""
import json
import os
from pathlib import Path
import shutil
import signal
import subprocess
import sys
import tempfile
import unittest
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import support  # noqa: E402

support.home()


def scratch(test):
    folder = Path(tempfile.mkdtemp(prefix='test-safety-'))
    test.addCleanup(shutil.rmtree, folder, ignore_errors=True)
    return folder


class Environment(unittest.TestCase):
    def setUp(self):
        self.root = scratch(self)
        self.home = self.root / 'home'
        self.env = support.environment(self.home)

    def test_the_live_socket_display_and_bus_are_out_of_reach(self):
        env = self.env
        self.assertEqual(env['HOME'], str(self.home))
        self.assertNotEqual(env['WORKSPACE_TMUX_SOCKET'], support.LIVE_SOCKET)
        for name in ('TMUX', 'TMUX_PANE', 'DISPLAY'):
            self.assertNotIn(name, env)
        safety = self.root / support.SAFETY_FOLDER
        for name in ('TMUX_TMPDIR', 'XDG_RUNTIME_DIR'):
            self.assertTrue(Path(env[name]).is_relative_to(safety), name)
        self.assertEqual(Path(env['XDG_RUNTIME_DIR']).stat().st_mode & 0o777, 0o700)
        self.assertFalse((Path(env['XDG_RUNTIME_DIR']) / env['WAYLAND_DISPLAY']).exists())
        self.assertTrue(env['DBUS_SESSION_BUS_ADDRESS'].startswith('unix:path=' + env['XDG_RUNTIME_DIR'] + '/'))

    def test_power_off_and_the_save_are_harmless(self):
        self.assertEqual(Path(self.env['AGENT_PAIR_POWEROFF']), self.root / support.SAFETY_FOLDER / 'traps/poweroff')
        self.assertNotIn('exec ', (self.root / support.SAFETY_FOLDER / 'traps/poweroff').read_text())
        self.assertEqual(self.env['AGENT_PAIR_SAVE_COMMAND'], 'true')

    def test_path_has_the_traps_first_and_nothing_from_the_real_home(self):
        entries = self.env['PATH'].split(os.pathsep)
        self.assertEqual(entries[0], str(self.root / support.SAFETY_FOLDER / 'traps'))
        self.assertEqual(entries[1], str(self.home / '.local/bin'))
        self.assertEqual(entries[-1], str(self.root / support.SAFETY_FOLDER / 'tools'))
        for entry in entries:
            self.assertFalse(Path(entry).resolve().is_relative_to(support.REAL_HOME), entry)

    def test_inherited_pointers_at_the_live_machine_are_dropped(self):
        live = {name: '/live/' + name for name in support.INHERITED_LIVE}
        with mock.patch.dict(os.environ, live):
            env = support.environment(self.home)
        for name in support.INHERITED_LIVE:
            self.assertNotEqual(env.get(name), '/live/' + name, name)

    def test_only_the_allowlist_is_inherited(self):
        with mock.patch.dict(os.environ, {'SOME_MADE_UP_SETTING': 'x', 'WORKBENCH_ONLINE': '1', 'LC_TIME': 'en_US.UTF-8',
                                          'LANG': 'en_US.UTF-8', 'OMP_NUM_THREADS': '2', 'PYTHONHOME': '/elsewhere',
                                          'TERMINFO': str(support.REAL_HOME / '.terminfo'),
                                          'TMPDIR': str(support.REAL_HOME / 'tmp')}):
            env = support.environment(self.home)
        # The suite's temporary folder is a private one in this run, whatever the caller's TMPDIR said.
        self.assertEqual(env['TMPDIR'], str(self.root / 'tmp'))
        self.assertEqual(Path(env['TMPDIR']).stat().st_mode & 0o777, 0o700)
        for name in ('SOME_MADE_UP_SETTING', 'LC_TIME', 'PYTHONHOME', 'TERMINFO'):   # TERMINFO: a folder in the real home
            self.assertNotIn(name, env)
        self.assertEqual(env['LANG'], 'C.UTF-8')
        self.assertEqual(env['WORKBENCH_ONLINE'], '1')   # a switch the tests themselves define
        self.assertEqual(env['OMP_NUM_THREADS'], '2')    # the thread cap of the budget the run was started under
        unexplained = [name for name in env if name not in support.INHERITED and name not in support.SET_HERE]
        self.assertEqual(unexplained, [])

    def test_the_real_home_and_the_live_socket_are_refused(self):
        with self.assertRaises(support.LiveHome):
            support.environment(support.REAL_HOME)
        with self.assertRaises(support.LiveHome):
            support.check_home(Path('/'))
        with self.assertRaises(support.LiveHome):   # a folder inside the real home is the owner's, not a scratch one
            support.check_home(support.REAL_HOME / 'scratch' / 'home')

    def test_a_marked_stage_inside_the_real_home_is_refused_on_reuse(self):
        # A suite run with WORKBENCH_STAGE already set (a direct run, or a child of the runner) reuses that stage. The
        # staging helper allows a folder inside the real home, so a correctly marked stage there passes the marker,
        # HOME, repository and socket checks: home() must refuse it first. Here the real home is a synthetic one.
        real = self.root / 'real-home'
        staged = real / 'scratch' / 'home'
        support.stage(staged, ['memory'])
        self.assertTrue((staged / support.MARKER).is_file())
        reuse = {'WORKBENCH_STAGE': str(staged), 'HOME': str(staged), 'WORKSPACE_TMUX_SOCKET': 'own-socket'}
        with mock.patch.object(support, 'REAL_HOME', real.resolve()), mock.patch.dict(os.environ, reuse):
            with self.assertRaises(support.LiveHome):
                support.home()
            (staged / support.MARKER).unlink()   # refused before the marker is read: no marker changes nothing
            with self.assertRaises(support.LiveHome):
                support.home()

    def test_the_scratch_root_ignores_the_callers_temporary_folder(self):
        for callers in (support.REAL_HOME / 'tmp', self.root / 'another-home'):
            with mock.patch.dict(os.environ, {'TMPDIR': str(callers), 'TEMP': str(callers), 'TMP': str(callers)}):
                root = support.scratch_root()
            self.assertIn(str(root), ('/tmp', '/var/tmp', '/usr/tmp'))
            self.assertFalse(root.resolve().is_relative_to(support.REAL_HOME), root)
        for name in (support.LIVE_SOCKET, support.LIVE_TMUX_DIR + '/' + support.LIVE_SOCKET):
            with self.assertRaises(support.LiveSocket):
                support.check_socket(name)
        self.assertEqual(support.check_socket('menu-live-1234'), 'menu-live-1234')


class InheritedOverrides(unittest.TestCase):
    """Overrides in the caller's environment that the payload or Python reads (a relay folder, the version-3 modules,
    the palette, the dialog, a module path) never reach a suite: they would lead it to files outside the staged home.
    Each override here points into a second scratch folder; its sentinel files record being loaded or written to."""
    OVERRIDES = ('AGENT_PAIR_CONTROLS', 'AGENT_PAIR_V3', 'AGENT_PAIR_FOUR_PROTOCOL', 'AGENT_PAIR_MADE_UP', 'WORKSPACE_LISTBOX',
                 'WORKSPACE_PALETTE', 'WORKSPACE_MADE_UP', 'WORKBENCH_MADE_UP', 'OCSB_ROOTS', 'AGENT_BUDGET_AGENT',
                 'PYTHONPATH', 'PYTHONSTARTUP', 'CLAUDE_CONFIG_DIR', 'CODEX_HOME', 'XDG_CONFIG_HOME', 'XDG_DATA_HOME',
                 'SSH_AUTH_SOCK')

    def setUp(self):
        self.root = scratch(self)
        self.home = self.root / 'home'
        support.stage_everything(self.home)
        self.elsewhere = scratch(self)
        self.markers = self.elsewhere / 'loaded'
        self.markers.mkdir()
        record = f'import pathlib\npathlib.Path({str(self.markers)!r}, __file__.replace("/", "_")).touch()\n'
        for name in ('v3/controls.py', 'v3/policy.py', 'palette.py', 'listbox.py', 'python/sitecustomize.py'):
            (self.elsewhere / name).parent.mkdir(exist_ok=True)
            (self.elsewhere / name).write_text(record)
        (self.elsewhere / 'controls').mkdir()
        self.overrides = {name: str(self.elsewhere / name.lower()) for name in self.OVERRIDES}
        self.overrides.update(AGENT_PAIR_CONTROLS=str(self.elsewhere / 'controls'), AGENT_PAIR_V3=str(self.elsewhere / 'v3'),
                              AGENT_PAIR_FOUR_PROTOCOL='2', WORKSPACE_PALETTE=str(self.elsewhere / 'palette.py'),
                              WORKSPACE_LISTBOX=str(self.elsewhere / 'listbox.py'),
                              PYTHONPATH=str(self.elsewhere / 'python'))
        with mock.patch.dict(os.environ, self.overrides):
            self.env = support.environment(self.home)

    def test_no_override_reaches_the_suite(self):
        self.assertEqual([name for name in self.OVERRIDES if name in self.env], [])
        self.assertEqual([name for name, value in self.env.items() if str(self.elsewhere) in value], [])

    def test_the_relay_and_the_workspace_use_the_staged_homes_files(self):
        # The entry program can still load the shipped version 3 files (four3('controls').write()), and the Workspace
        # finds its dialog, run with the suite's environment.
        script = '''import json, runpy
from pathlib import Path
home = Path.home()
pair = runpy.run_path(str(home / '.local/bin/agent-pair'))
controls = pair['four3']('controls')
workspace = runpy.run_path(str(home / '.local/share/workspace/workspace.py'))
print(json.dumps([controls.__file__, controls.write(), pair['FOUR_PROTOCOL'], str(workspace['LISTBOX'])]))
'''
        result = subprocess.run([sys.executable, '-c', script], env=self.env, cwd=self.root, capture_output=True,
                                text=True, timeout=60)
        self.assertEqual(sorted(p.name for p in self.markers.iterdir()), [], 'loaded from the second scratch folder')
        self.assertEqual(list((self.elsewhere / 'controls').iterdir()), [], 'written into the second scratch folder')
        self.assertEqual(result.returncode, 0, result.stderr)
        module, written, protocol, listbox = json.loads(result.stdout.splitlines()[-1])
        self.assertEqual(Path(module), self.home / '.local/share/agent-pair/v3/controls.py')
        self.assertTrue(written)
        for path in written:
            self.assertTrue(Path(path).is_relative_to(self.home / '.local/share/agent-pair/relay-controls'), path)
        self.assertEqual(protocol, 3)
        self.assertEqual(Path(listbox), self.home / '.local/share/workspace/listbox.py')


class Traps(unittest.TestCase):
    def setUp(self):
        self.root = scratch(self)
        self.env = support.environment(self.root / 'home')

    def run_in(self, *argv, **extra):
        return subprocess.run(argv, env=dict(self.env, **extra), capture_output=True, text=True, timeout=30)

    def calls(self):
        return [line.split('\t')[0] for line in support.take_trap_calls(self.root / 'home')]

    @unittest.skipUnless(shutil.which('tmux'), 'tmux is not installed')
    def test_tmux_refuses_the_live_socket_and_runs_otherwise(self):
        # -V never reaches a server, so these are harmless even if a refusal failed.
        self.assertEqual(self.run_in('tmux', '-L', support.LIVE_SOCKET, '-V').returncode, 1)
        self.assertEqual(self.run_in('tmux', '-S', support.LIVE_TMUX_DIR + '/default', '-V').returncode, 1)
        self.assertEqual(self.run_in('tmux', '-V', TMUX=support.LIVE_TMUX_DIR + '/' + support.LIVE_SOCKET + ',1,0')
                         .returncode, 1)
        self.assertEqual(self.run_in('tmux', '-V', TMUX_TMPDIR='').returncode, 1)   # the desktop's default socket
        self.assertEqual(self.run_in('tmux', '-L', 'own-socket', '-V').returncode, 0)
        self.assertEqual(self.calls(), [f'tmux -L {support.LIVE_SOCKET} -V', f'tmux -S {support.LIVE_TMUX_DIR}/default -V',
                                        'tmux -V', 'tmux -V'])

    @unittest.skipUnless(shutil.which('tmux'), 'tmux is not installed')
    def test_a_bare_tmux_meets_only_the_runs_own_empty_socket(self):
        # What an agent's shell inside the Workspace would run: no -L or -S. TMUX is gone, TMUX_TMPDIR is private.
        result = self.run_in('tmux', 'display', '-p', '#{socket_path}')
        self.assertNotEqual(result.returncode, 0)
        self.assertIn(self.env['TMUX_TMPDIR'] + f'/tmux-{os.getuid()}/default', result.stderr)
        self.assertEqual(self.calls(), [])

    def test_power_dialogs_notifications_and_agents_are_recorded_and_fail(self):
        # The power traps by their own paths, and arguments that would be harmless even for the real programs.
        traps = self.root / support.SAFETY_FOLDER / 'traps'
        self.assertEqual(Path(self.env['AGENT_PAIR_POWEROFF']), traps / 'poweroff')
        for argv in ([self.env['AGENT_PAIR_POWEROFF'], '--help'], [str(traps / 'shutdown'), '--help'],
                     ['zenity', '--info', '--text', 'x'], ['notify-send', 'x'], ['claude', '--version'],
                     ['systemctl', '--user', 'start', 'no-such.service']):
            result = self.run_in(*argv)
            self.assertEqual(result.returncode, 1, argv)
            self.assertIn('workbench tests:', result.stderr)
        self.assertEqual(self.calls(), ['poweroff --help', 'shutdown --help', 'zenity --info --text x', 'notify-send x',
                                        'claude --version', 'systemctl --user start no-such.service'])

    def test_a_call_is_recorded_on_one_line(self):
        # A multi-line argument, from a caller whose own command line holds a newline and a tab.
        result = self.run_in(sys.executable, '-c', 'import subprocess\nsubprocess.run(["notify-send", "two\\nlines\\tx"])')
        self.assertEqual(result.returncode, 0, result.stderr)
        log = (self.root / support.SAFETY_FOLDER / 'trapped.log').read_text()
        self.assertEqual(len(log.splitlines()), 1, log)
        self.assertEqual(self.calls(), ['notify-send two lines x'])

    def test_zenity_needs_a_virtual_display_of_the_tests_own(self):
        result = self.run_in('zenity', '--info', '--text', 'x', DISPLAY=':0', WORKBENCH_VIRTUAL_DISPLAY=':0')
        self.assertEqual(result.returncode, 1)
        self.assertEqual(self.calls(), ['zenity --info --text x'])

    def tools_with(self, name, systemctl):
        """A folder of the programs a trap needs (tr) and, if systemctl, a stand-in systemctl that says what it was
        asked. The suites' environment is then made from a PATH of only this folder, so the traps find "the real
        systemctl" there or nowhere, whatever this machine has."""
        folder = self.root / name
        folder.mkdir()
        (folder / 'tr').symlink_to(shutil.which('tr'))
        if systemctl:
            (folder / 'systemctl').write_text('#!/bin/sh\necho "stand-in systemctl $*"\n')
            (folder / 'systemctl').chmod(0o755)
        with mock.patch.dict(os.environ, {'PATH': str(folder)}):
            self.env = support.environment(self.root / 'home')

    def test_a_read_only_systemctl_runs_the_real_one(self):
        self.tools_with('with-systemctl', systemctl=True)
        for argv in (['--version'], ['is-system-running'], ['--user', 'is-system-running'],
                     ['show', '-p', 'MainPID', 'x']):
            result = self.run_in('systemctl', *argv)
            self.assertEqual((result.returncode, result.stdout), (0, f'stand-in systemctl {" ".join(argv)}\n'), argv)
        self.assertEqual(self.calls(), [])
        # Anything that changes a service is still refused and recorded.
        self.assertEqual(self.run_in('systemctl', '--user', 'start', 'x.service').returncode, 1)
        self.assertEqual(self.calls(), ['systemctl --user start x.service'])

    def test_without_a_real_systemctl_every_call_is_refused_and_recorded(self):
        # A machine with none (a container): the read-only calls cannot run anything, so they are refused like the rest.
        self.tools_with('without-systemctl', systemctl=False)
        result = self.run_in('systemctl', '--version')
        self.assertEqual(result.returncode, 1)
        self.assertIn('workbench tests: systemctl refused', result.stderr)
        self.assertEqual(self.calls(), ['systemctl --version'])

    def test_a_tests_own_stand_in_wins(self):
        own = self.root / 'bin'
        own.mkdir()
        (own / 'notify-send').write_text('#!/bin/sh\nexit 0\n')
        (own / 'notify-send').chmod(0o755)
        self.assertEqual(self.run_in('notify-send', 'x', PATH=f'{own}:{self.env["PATH"]}').returncode, 0)
        self.assertEqual(self.calls(), [])


class Leftovers(unittest.TestCase):
    def test_a_process_left_running_is_listed_and_stopped_by_pid(self):
        home = scratch(self) / 'home'
        process = subprocess.Popen(['sleep', '60'], env=dict(os.environ, WORKBENCH_STAGE=str(home)),
                                   start_new_session=True)
        self.addCleanup(process.wait)
        self.addCleanup(lambda: process.poll() is None and os.kill(process.pid, signal.SIGKILL))
        said = []
        problems = support.check_after(home, wait=0, say=said.append)
        self.assertEqual(problems, [f'left running: pid {process.pid}: sleep 60'])
        self.assertIn(f'  pid {process.pid}: sleep 60', said)
        self.assertEqual(process.wait(timeout=10), -signal.SIGTERM)
        self.assertEqual(support.leftovers(home), [])

    def test_a_clean_suite_has_no_problems(self):
        self.assertEqual(support.check_after(scratch(self) / 'home', wait=0), [])


@unittest.skipUnless(shutil.which('Xvfb') and shutil.which('xdotool'), 'needs Xvfb and xdotool')
class VirtualDisplay(unittest.TestCase):
    def test_a_display_of_its_own_then_everything_as_it_was(self):
        before = {key: os.environ.get(key) for key in ('DISPLAY', 'WAYLAND_DISPLAY', 'XDG_RUNTIME_DIR')}
        with support.virtual_display('640x480x24') as display:
            self.assertGreaterEqual(int(display.name[1:]), 100)
            self.assertEqual(os.environ['DISPLAY'], display.name)
            self.assertNotIn('WAYLAND_DISPLAY', os.environ)
            self.assertEqual(os.environ['XDG_RUNTIME_DIR'], str(display.runtime))
            size = subprocess.run(['xdotool', 'getdisplaygeometry'], capture_output=True, text=True, timeout=10)
            self.assertEqual(size.stdout.split(), ['640', '480'])
        self.assertEqual({key: os.environ.get(key) for key in before}, before)
        self.assertFalse(display.runtime.exists())
        self.assertFalse(Path(f'/tmp/.X11-unix/X{display.name[1:]}').exists())


if __name__ == '__main__':
    unittest.main()
