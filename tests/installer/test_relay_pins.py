#!/usr/bin/env python3
"""A relay keeps its release (decision: relays-keep-their-release): the two entry programs read a version 4 relay's
pin before any import and run that relay's own library generation, never the current one in its place.

Two generations A and B in a scratch home, each a stand-in package whose command line prints which one ran; lib/current
points at B. A relay pinned to A runs A for every command about it (its strip, its members, a revive, a control, its
status, its view, its hook by environment and by pane); a command about no relay, a relay saved before pins and one
started from a checkout run B; a pin to a missing or a forged generation refuses, and a hook then writes nothing. The
Workspace's hook takes the same route by its pane, on its own tmux server only. The library's own side: the pin and the
frozen reference files a start writes. Run: tests/run.py installer, or this file directly."""
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
import tempfile
import unittest

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))
import support  # noqa: E402

support.home()   # a direct run stages a home and runs again inside it
REPO = support.REPO
AGENT_PAIR = REPO / 'payload/agents/bin/agent-pair'
WORKSPACE = REPO / 'payload/workspace/workspace.py'
BEGIN, END = '# --- The relay pin', '# --- end of the relay pin block ---'
A, B = 'gen-' + 'a' * 16, 'gen-' + 'b' * 16
STUB = 'import sys\n\ndef main():\n    print("RAN {name}", " ".join(sys.argv[1:]))\n    return 0\n'


def block(path):
    text = path.read_text()
    return text[text.index(BEGIN):text.index(END) + len(END)]


class Scratch(unittest.TestCase):
    def setUp(self):
        self.root = Path(tempfile.mkdtemp(prefix='relay-pins-'))
        self.addCleanup(shutil.rmtree, self.root, ignore_errors=True)
        self.home = self.root / 'home'
        lib = self.home / '.local/share/workbench/lib'
        for name in (A, B):
            package = lib / name / 'wb_relay'
            package.mkdir(parents=True)
            (package / '__init__.py').write_text('')
            (package / '__main__.py').write_text(STUB.format(name=name))
        (lib / 'current').symlink_to(B)
        self.bin = self.root / 'bin'
        self.bin.mkdir()

    def relay(self, record, name='r1'):
        folder = self.home / '.local/state/agent-pair/pairs' / name
        folder.mkdir(parents=True)
        config = {'id': name, 'shape': 'four', 'protocol': 4}
        if record is not None:
            config['release'] = record
        (folder / 'config.json').write_text(json.dumps(config))
        return folder

    def fake_tmux(self, socket, folder):
        """A tmux that names folder as @pair_dir for the pane on socket only (another server's pane %1 is not it)."""
        script = self.bin / 'tmux'
        script.write_text(f'#!/bin/sh\n[ "$2" = "{socket}" ] && echo "{folder}"\nexit 0\n')
        script.chmod(0o755)

    def run_entry(self, *args, **env):
        environ = {key: value for key, value in os.environ.items() if key not in ('TMUX', 'TMUX_PANE', 'AGENT_PAIR_DIR')}
        environ.update(HOME=str(self.home), PATH=f'{self.bin}:/usr/bin:/bin', **env)
        return subprocess.run([sys.executable, '-I', str(AGENT_PAIR), *map(str, args)], env=environ,
                              capture_output=True, text=True, timeout=60)


class TheBlock(unittest.TestCase):
    def test_both_entry_programs_hold_the_same_block(self):
        self.assertEqual(block(AGENT_PAIR), block(WORKSPACE))

    def test_its_commands_are_the_parsers_commands_about_one_relay_folder(self):
        named = re.search(r"named = \(([^)]*)\)", block(AGENT_PAIR)).group(1)
        listed = set(re.findall(r"'([a-z-]+)'", named))
        cli = (REPO / 'payload/agents/lib/wb_relay/cli.py').read_text()
        with_folder = set()
        for match in re.finditer(r"(\w+) = sub\.add_parser\('([a-z-]+)'", cli):
            variable, name = match.groups()
            if re.search(rf"{variable}\.add_argument\('pair'", cli):
                with_folder.add(name)
        loops = re.findall(r"for name in \(([^)]*)\):\n\s+\w+ = sub\.add_parser\(name", cli)
        for loop in loops:
            with_folder |= set(re.findall(r"'([a-z-]+)'", loop))
        # The block sits in the two entry programs, which are not changed while a relay runs: it still names `skip`, a
        # command that went with the older rules (decision: version-4-only). The parser refuses it.
        self.assertEqual(listed - {'skip'}, with_folder)


class AgentPair(Scratch):
    def test_every_command_about_a_pinned_relay_runs_its_own_release(self):
        folder = self.relay({'pin': 1, 'label': 'vA', 'generation': A, 'shared': 1})
        for args in (('relay', folder), ('run-agent', '--role', 'coder', folder), ('run-agent', folder, '--role', 'coder'),
                     ('revive', folder, '--relay', '%9'), ('human-context', folder, 'coder'), ('status', folder),
                     ('control', folder, 'pause'), ('move-relay', folder, 'left'), ('view', folder, 'log'),
                     ('pause', folder), ('end', folder), ('cancel-shutdown', folder)):
            with self.subTest(args=args[:2]):
                out = self.run_entry(*args)
                self.assertEqual(out.returncode, 0, out.stderr)
                self.assertTrue(out.stdout.startswith(f'RAN {A}'), out.stdout)
        hooked = self.run_entry('hook', AGENT_PAIR_DIR=str(folder))
        self.assertTrue(hooked.stdout.startswith(f'RAN {A}'), hooked.stdout)

    def test_the_pane_names_the_relay_before_the_environment_and_only_on_its_own_server(self):
        pinned = self.relay({'pin': 1, 'label': 'vA', 'generation': A, 'shared': 1})
        other = self.relay(None, name='old')
        self.fake_tmux('/run/one.sock', pinned)
        out = self.run_entry('hook', TMUX='/run/one.sock,1,0', TMUX_PANE='%1', AGENT_PAIR_DIR=str(other))
        self.assertTrue(out.stdout.startswith(f'RAN {A}'), out.stdout)
        out = self.run_entry('hook', TMUX='/run/two.sock,1,0', TMUX_PANE='%1', AGENT_PAIR_DIR=str(other))
        self.assertTrue(out.stdout.startswith(f'RAN {B}'), out.stdout)   # same pane number, another server

    def test_no_relay_no_pin_or_a_checkout_start_runs_the_current_release(self):
        before = self.relay(None, name='before-pins')
        checkout = self.relay({'pin': 1, 'label': 'v4.1.1', 'generation': '', 'shared': 1}, name='checkout')
        for args in (('models',), ('start', '--folder', str(before)), ('status', before), ('status', checkout)):
            with self.subTest(args=args):
                out = self.run_entry(*args)
                self.assertTrue(out.stdout.startswith(f'RAN {B}'), out.stdout + out.stderr)

    def test_a_pin_that_cannot_be_honoured_refuses_and_a_hook_writes_nothing(self):
        for name, record in (('missing', {'pin': 1, 'label': 'vZ', 'generation': 'gen-' + 'c' * 16}),
                             ('forged', {'pin': 1, 'label': 'vZ', 'generation': '../../../../tmp'}),
                             ('newer', {'pin': 2, 'label': 'vZ', 'generation': A})):
            with self.subTest(name=name):
                folder = self.relay(record, name=name)
                out = self.run_entry('status', folder)
                self.assertEqual(out.returncode, 3)
                self.assertEqual(out.stdout, '')                    # never the current release in its place
                self.assertIn(f'the relay in {folder}', out.stderr)
                hooked = self.run_entry('hook', AGENT_PAIR_DIR=str(folder))
                self.assertEqual((hooked.returncode, hooked.stdout), (0, ''))
        link = self.home / '.local/share/workbench/lib' / ('gen-' + 'd' * 16)
        link.symlink_to(A)                                              # a link is never followed to a generation
        folder = self.relay({'pin': 1, 'label': 'vL', 'generation': link.name}, name='link')
        self.assertEqual(self.run_entry('status', folder).returncode, 3)


class WorkspaceHook(Scratch):
    def library(self, argv, environ):
        namespace = {'_os': os}
        exec(compile(block(WORKSPACE), str(WORKSPACE), 'exec'), namespace)
        old = os.environ.get('HOME')
        os.environ['HOME'] = str(self.home)
        path = os.environ['PATH']
        os.environ['PATH'] = f'{self.bin}:{path}'
        try:
            return namespace['_library'](argv, environ, scan=False)
        finally:
            os.environ['HOME'], os.environ['PATH'] = old, path

    def test_only_a_hook_routes_and_only_by_its_pane(self):
        folder = self.relay({'pin': 1, 'label': 'vA', 'generation': A, 'shared': 1})
        self.fake_tmux('/run/one.sock', folder)
        lib = self.home / '.local/share/workbench/lib'
        pane = {'TMUX': '/run/one.sock,1,0', 'TMUX_PANE': '%1'}
        self.assertEqual(self.library(['workspace.py', 'hook'], pane), (str(lib / A), ''))
        self.assertEqual(self.library(['workspace.py', 'menu', str(folder)], pane), (str((lib / B).resolve()), ''))
        missing = self.relay({'pin': 1, 'label': 'vZ', 'generation': 'gen-' + 'c' * 16}, name='missing')
        self.fake_tmux('/run/one.sock', missing)
        where, problem = self.library(['workspace.py', 'hook'], pane)
        self.assertEqual(where, str((lib / B).resolve()))
        self.assertIn('is not installed here', problem)

    def test_a_hook_with_a_problem_forwards_nothing(self):
        source = (REPO / 'payload/workspace/lib/wb_workspace/hooks.py').read_text()
        source = source[source.index('def forward_to_pair('):]
        guard = source.index("if os.environ.get('WB_RELAY_PIN_PROBLEM'):")
        self.assertLess(guard, source.index("values = tmux('display-message', '-p', '-t', target"))


class TheStartWritesThePin(unittest.TestCase):
    """The library's side: the pin and the frozen reference files, before any member, hook or strip runs."""

    def setUp(self):
        sys.path.insert(0, str(REPO / 'payload/agents/lib'))
        from wb_relay import release, selection
        self.release, self.selection = release, selection
        self.root = Path(tempfile.mkdtemp(prefix='relay-freeze-'))
        self.addCleanup(shutil.rmtree, self.root, ignore_errors=True)

    def config(self, shape, agents):
        shared = self.root / 'shared' / 'v4' / shape
        return {'shape': shape, 'controls': str(shared), 'folder': str(self.root / 'project'),
                'roles': {role: {'agent': agent, 'label': f'{agent} · Agent {i}', 'name': f'Agent {i}'}
                          for i, (role, agent) in enumerate(agents.items(), 1)}}

    def test_the_release_label_is_the_newest_release(self):
        log = (REPO / '.agent_log.md').read_text()
        newest = re.search(r'^## Official release (v[0-9.]+)', log, re.M).group(1)
        self.assertEqual(self.release.LABEL, newest)

    def test_a_start_pins_its_release_and_freezes_its_reference_files(self):
        config = self.config('three', {'orchestrator': 'claude', 'researcher': 'codex', 'coder': 'claude'})
        shared = Path(config['controls'])
        (shared / 'coder').mkdir(parents=True)
        (shared / 'coder/2-your-words.md').write_text('MY-OWN-EDIT\n')          # the owner's edit, kept
        relay = self.root / 'relay'
        relay.mkdir()
        self.selection.freeze(relay, config, 'three')
        self.assertEqual(config['release'], {'pin': 1, 'label': self.release.LABEL, 'generation': '', 'shared': 1})
        self.assertEqual(config['reference'], str(relay / 'reference'))
        self.assertEqual((relay / 'reference/coder/2-your-words.md').read_text(), 'MY-OWN-EDIT\n')
        self.assertTrue((relay / 'reference/researcher/2-your-words.md').is_file())   # filled from this release
        (shared / 'coder/2-your-words.md').write_text('A LATER INSTALL\n')
        self.assertEqual((relay / 'reference/coder/2-your-words.md').read_text(), 'MY-OWN-EDIT\n')
        brief = self.selection.v4_brief(config, 'coder')
        self.assertIn(str(relay / 'reference'), brief)
        self.assertNotIn(str(shared), brief)

    def test_a_relay_with_a_sandboxed_member_keeps_the_shipped_copy(self):
        config = self.config('pair', {'orchestrator': 'claude', 'coder': 'opencode:opencode/some-model'})
        shared = Path(config['controls'])
        (shared / 'coder').mkdir(parents=True)
        (shared / 'coder/2-your-words.md').write_text('MY-OWN-EDIT\n')
        relay = self.root / 'relay'
        relay.mkdir()
        self.selection.freeze(relay, config, 'pair')
        self.assertNotIn('reference', config)
        self.assertFalse((relay / 'reference').exists())
        folder = self.selection.project_controls(relay, 'pair')
        self.assertNotIn('MY-OWN-EDIT', ''.join(p.read_text() for p in folder.rglob('*.md')))

    def test_a_generation_is_named_only_inside_one(self):
        self.assertEqual(self.release.generation('/x/lib/gen-0123456789abcdef/wb_relay/release.py'), 'gen-0123456789abcdef')
        self.assertEqual(self.release.generation('/x/payload/agents/lib/wb_relay/release.py'), '')


if __name__ == '__main__':
    unittest.main()
