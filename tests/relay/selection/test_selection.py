#!/usr/bin/env python3
"""Which rules a new relay runs (wb_relay.selection), where its reference files are and what its brief says of a
sandbox. In process, through the relay's own code from the staged home, and the staged program's own refusals.
Nothing reaches tmux, a screen or the PC.
Run: the selection suite (milliseconds, the program runs a few seconds)."""
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest
from unittest import mock

HERE = Path(__file__).resolve().parent
TESTS = HERE.parents[1]
for path in (TESTS, TESTS / 'relay/legacy_split'):
    if str(path) not in sys.path:
        sys.path.insert(0, str(path))
import support  # noqa: E402
import relay_loader  # noqa: E402

HOME = support.home()   # the staged home, never the real one
PAIR = HOME / '.local/bin/agent-pair'


class Selection(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix='relay-selection-'))
        self.addCleanup(shutil.rmtree, self.tmp, ignore_errors=True)
        saved = {key: os.environ.get(key) for key in ('AGENT_PAIR_STATE', 'AGENT_PAIR_CONTROLS_ROOT')}
        self.addCleanup(lambda: [os.environ.pop(k, None) if v is None else os.environ.__setitem__(k, v)
                                 for k, v in saved.items()])
        for key in saved:
            os.environ.pop(key, None)
        os.environ['AGENT_PAIR_STATE'] = str(self.tmp / 'state')
        self.pair = relay_loader.load(PAIR, 'agent_pair_selection')
        self.s = sys.modules['wb_relay.selection']


class Rules(Selection):
    """Version 4 is the only rules a new relay runs (decision: version-4-only)."""

    def test_every_shape_runs_version_4_named_or_not(self):
        for shape in ('pair', 'three', 'four'):
            for requested in (None, '4'):
                with self.subTest(shape=shape, requested=requested):
                    self.assertEqual(self.s.new_protocol(shape, requested), 4)

    def test_a_setting_or_variable_left_from_the_older_rules_changes_nothing(self):
        path = self.tmp / 'state/protocol.json'
        path.parent.mkdir(parents=True)
        path.write_text(json.dumps({'new': 'legacy'}))
        with mock.patch.dict(os.environ, {'AGENT_PAIR_PROTOCOL': 'legacy'}):
            self.assertEqual(self.s.new_protocol('pair'), 4)
        self.assertEqual(path.read_text(), json.dumps({'new': 'legacy'}))   # left as it is: an older release may read it

    def test_any_other_word_or_shape_is_refused(self):
        for word in ('legacy', 'v4', '3', ''):
            with self.subTest(word), self.assertRaisesRegex(ValueError, 'is not a relay protocol'):
                self.s.new_protocol('pair', word)
        with self.assertRaisesRegex(ValueError, 'shape'):
            self.s.new_protocol('six', '4')


class ControlsFolder(Selection):
    def test_the_shape_folder_under_the_memory_folder_or_the_given_root(self):
        self.assertEqual(self.s.v4_controls('pair'), (HOME / 'ai-memory/relay-controls/v4/pair').resolve())
        root = self.tmp / 'controls root'
        os.environ['AGENT_PAIR_CONTROLS_ROOT'] = str(root)
        self.assertEqual(self.s.v4_controls('four'), root.resolve() / 'v4/four')

    def test_the_folder_is_resolved_when_the_relay_starts(self):
        real = self.tmp / 'real'
        real.mkdir()
        (self.tmp / 'link').symlink_to(real)
        os.environ['AGENT_PAIR_CONTROLS_ROOT'] = str(self.tmp / 'link')
        found = self.s.v4_controls('pair')
        self.assertTrue(found.is_absolute())
        self.assertEqual(found, real.resolve() / 'v4/pair')


class SandboxNotes(Selection):
    """A version 4 brief tells an OpenCode member, and the roles linked to it, about NEED: lines; nobody else."""

    def config(self, shape, opencode=()):
        roles = ('orchestrator', 'coder') if shape == 'pair' else ('orchestrator', 'researcher', 'auditor', 'coder')
        return {'shape': shape, 'folder': '/work/project', 'controls': f'~/ai-memory/relay-controls/v4/{shape}',
                'roles': {role: {'agent': 'opencode' if role in opencode else 'claude', 'label': f'Agent {n}'}
                          for n, role in enumerate(roles, 1)}}

    def test_the_pair_tells_both_sides(self):
        config = self.config('pair', opencode=('coder',))
        for role in ('orchestrator', 'coder'):
            self.assertIn('NEED:', self.s.v4_brief(config, role), role)

    def test_the_four_tells_the_sandboxed_member_and_its_links_only(self):
        config = self.config('four', opencode=('coder',))
        self.assertIn('NEED:', self.s.v4_brief(config, 'coder'))
        self.assertIn('NEED:', self.s.v4_brief(config, 'auditor'))   # the coder's only link
        self.assertNotIn('NEED:', self.s.v4_brief(config, 'orchestrator'))
        self.assertNotIn('NEED:', self.s.v4_brief(config, 'researcher'))

    def test_without_opencode_nobody_hears_of_it(self):
        for shape in ('pair', 'four'):
            config = self.config(shape)
            for role in config['roles']:
                self.assertNotIn('NEED:', self.s.v4_brief(config, role), (shape, role))


class Program(unittest.TestCase):
    """The staged program's own words."""

    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix='relay-selection-cli-'))
        self.addCleanup(shutil.rmtree, self.tmp, ignore_errors=True)
        self.env = {k: v for k, v in os.environ.items() if k not in ('DISPLAY', 'NO_COLOR')}
        self.env.update(AGENT_PAIR_STATE=str(self.tmp / 'state'), AGENT_PAIR_BIN=str(PAIR))

    def cli(self, *args, env=None):
        return subprocess.run([sys.executable, str(PAIR), *args], capture_output=True, text=True, timeout=60,
                              env=dict(self.env, **(env or {})))

    def test_a_refusal_is_printed_even_with_a_screen_variable_that_leads_nowhere(self):
        """A sandbox, a test or a trial sets WAYLAND_DISPLAY to nothing real: the error dialog cannot open there, so the
        reason must still reach standard error."""
        refused = self.cli('status', str(self.tmp / 'no-such-relay'), env={'WAYLAND_DISPLAY': 'no-screen'})
        self.assertEqual(refused.returncode, 1, refused.stdout + refused.stderr)
        self.assertIn('agent-pair: ', refused.stderr)

    def test_a_failing_command_opens_no_window_even_at_a_screen(self):
        """An agent runs these commands too: the reason is printed, and whoever ran one for a person shows it. The
        screen named is nobody's and both ways to open a window are stand-ins that record being called."""
        opened = self.tmp / 'opened'
        for name in ('zenity', 'listbox'):
            stub = self.tmp / name
            stub.write_text(f'#!{sys.executable}\nfrom pathlib import Path\nPath({str(opened)!r}).touch()\n')
            stub.chmod(0o755)
        screen = {'DISPLAY': ':99', 'WORKSPACE_LISTBOX': str(self.tmp / 'listbox'),
                  'PATH': str(self.tmp) + os.pathsep + self.env['PATH']}
        # 4 from the menu's relay controls: nothing was shown, so the Workspace shows it (an older release's 1 had).
        for args, code in ((('status', str(self.tmp / 'no-such-relay')), 1),):
            with self.subTest(args[0]):
                refused = subprocess.run([sys.executable, str(PAIR), *args], capture_output=True, text=True, timeout=60,
                                         env=dict(self.env, **screen), stdin=subprocess.DEVNULL)
                self.assertEqual(refused.returncode, code, refused.stdout + refused.stderr)
                self.assertIn('agent-pair: ', refused.stderr)
                self.assertFalse(opened.exists())


    def test_the_older_rules_and_the_commands_that_chose_them_are_gone(self):
        for args in (('start', '--protocol', 'legacy'), ('join', '--protocol', 'legacy'), ('protocol', '4'),
                     ('skip', str(self.tmp))):
            with self.subTest(args[:2]):
                refused = self.cli(*args)
                self.assertEqual(refused.returncode, 2, refused.stdout + refused.stderr)
                self.assertIn('invalid choice', refused.stderr)


if __name__ == '__main__':
    unittest.main(verbosity=2)
