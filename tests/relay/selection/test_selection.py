#!/usr/bin/env python3
"""Which rules a new relay runs (wb_relay.selection): --protocol, then AGENT_PAIR_PROTOCOL, then the PC-wide setting,
then the default; where a version 4 relay's reference files are; and the pair's before-and-after example, shown once.
In process, through the relay's own code from the staged home; `agent-pair protocol` through the staged program.
Nothing reaches tmux, a screen or the PC.
Run: the selection suite (milliseconds, the program runs a few seconds)."""
import io
import json
import os
from pathlib import Path
import pty
import shutil
import subprocess
import sys
import tempfile
import unittest

HERE = Path(__file__).resolve().parent
TESTS = HERE.parents[1]
for path in (TESTS, TESTS / 'relay/legacy_split'):
    if str(path) not in sys.path:
        sys.path.insert(0, str(path))
import support  # noqa: E402
import relay_loader  # noqa: E402

HOME = support.home()   # the staged home, never the real one
PAIR = HOME / '.local/bin/agent-pair'
ESCAPE = '\x1b['


class Selection(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix='relay-selection-'))
        self.addCleanup(shutil.rmtree, self.tmp, ignore_errors=True)
        saved = {key: os.environ.get(key) for key in ('AGENT_PAIR_STATE', 'AGENT_PAIR_PROTOCOL', 'AGENT_PAIR_CONTROLS_ROOT',
                                                      'AGENT_PAIR_FOUR_PROTOCOL', 'NO_COLOR', 'CLICOLOR_FORCE')}
        self.addCleanup(lambda: [os.environ.pop(k, None) if v is None else os.environ.__setitem__(k, v)
                                 for k, v in saved.items()])
        for key in saved:
            os.environ.pop(key, None)
        os.environ['AGENT_PAIR_STATE'] = str(self.tmp / 'state')
        self.pair = relay_loader.load(PAIR, 'agent_pair_selection')
        self.s = sys.modules['wb_relay.selection']

    def put_setting(self, word):
        path = self.tmp / 'state/protocol.json'
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps({'new': word}))


class Precedence(Selection):
    """--protocol, then AGENT_PAIR_PROTOCOL, then the setting, then DEFAULT_NEW: the eight rows of what is given."""

    # (requested, environment, setting): the word that wins. Two sets of values, so each level is seen to beat the one
    # below it with the other word.
    ROWS = {(None, None, None): 'default', ('A', None, None): 'A', (None, 'B', None): 'B', (None, None, 'C'): 'C',
            ('A', 'B', None): 'A', ('A', None, 'C'): 'A', (None, 'B', 'C'): 'B', ('A', 'B', 'C'): 'A'}
    VALUES = ({'A': '4', 'B': 'legacy', 'C': '4'}, {'A': 'legacy', 'B': '4', 'C': 'legacy'})

    def test_the_eight_rows_for_both_shapes_and_both_defaults(self):
        for default in ('legacy', '4'):
            self.s.DEFAULT_NEW = default
            for values in self.VALUES:
                for (requested, env, setting), winner in self.ROWS.items():
                    word = default if winner == 'default' else values[winner]
                    os.environ.pop('AGENT_PAIR_PROTOCOL', None)
                    if env:
                        os.environ['AGENT_PAIR_PROTOCOL'] = values[env]
                    (self.tmp / 'state/protocol.json').unlink(missing_ok=True)
                    if setting:
                        self.put_setting(values[setting])
                    for shape, legacy in (('pair', None), ('four', 3)):
                        with self.subTest(default=default, requested=requested and values[requested],
                                          env=env and values[env], setting=setting and values[setting], shape=shape):
                            got = self.s.new_protocol(shape, values[requested] if requested else None)
                            self.assertEqual(got, 4 if word == '4' else legacy)

    def default(self, shape):
        """What a new session of this shape runs when nothing chooses: derived from DEFAULT_NEW, so switching the
        default is that one line."""
        return 4 if self.s.DEFAULT_NEW == '4' else {'pair': None, 'four': self.pair.FOUR_PROTOCOL}[shape]

    def test_legacy_is_what_each_shape_ran_before_and_saves_no_new_key(self):
        # Chosen explicitly, legacy is the rules each shape ran before version 4, wherever the choice is made.
        self.assertIsNone(self.s.new_protocol('pair', 'legacy'))
        self.assertEqual(self.s.new_protocol('four', 'legacy'), self.pair.FOUR_PROTOCOL)
        self.assertEqual(self.s.new_protocol('four', 'legacy'), 3)
        os.environ['AGENT_PAIR_PROTOCOL'] = 'legacy'
        self.assertEqual((self.s.new_protocol('pair'), self.s.new_protocol('four')), (None, 3))
        os.environ.pop('AGENT_PAIR_PROTOCOL')
        self.put_setting('legacy')
        self.assertEqual((self.s.new_protocol('pair'), self.s.new_protocol('four')), (None, 3))

    def test_with_nothing_chosen_a_new_session_runs_the_default(self):
        self.assertIn(self.s.DEFAULT_NEW, self.s.CHOICES)
        for shape in ('pair', 'four'):
            self.assertEqual(self.s.new_protocol(shape), self.default(shape), shape)

    def test_the_shipped_default_is_version_4_and_a_saved_legacy_relay_keeps_its_rules(self):
        """Since release v4 a fresh start runs version 4: the literal, not derived from DEFAULT_NEW. A relay saved under
        the legacy rules still reopens under them, because its config decides, not the default (decision: v4-default)."""
        self.assertEqual(self.s.DEFAULT_NEW, '4')
        self.assertEqual((self.s.new_protocol('pair'), self.s.new_protocol('four')), (4, 4))
        dispatch = sys.modules['wb_relay.dispatch']
        legacy_pair, legacy_four = {}, {'shape': 'four', 'protocol': self.pair.FOUR_PROTOCOL}
        self.assertEqual(dispatch.protocol_of(legacy_pair), ('pair', None))
        self.assertEqual(dispatch.protocol_of(legacy_four), ('four', 3))
        version_4 = dispatch.policy_for({'protocol': 4})
        for config in (legacy_pair, legacy_four):
            self.assertIsNot(dispatch.policy_for(config), version_4, config)
        self.assertEqual((self.s.new_protocol('pair', 'legacy'), self.s.new_protocol('four', 'legacy')), (None, 3))

    def test_an_empty_environment_variable_is_unset(self):
        os.environ['AGENT_PAIR_PROTOCOL'] = ''
        self.put_setting('4')
        self.assertEqual(self.s.new_protocol('pair'), 4)

    def test_a_word_that_is_not_4_or_legacy_is_refused_wherever_it_comes_from(self):
        with self.assertRaisesRegex(ValueError, r"--protocol: 'v4' is not a relay protocol"):
            self.s.new_protocol('pair', 'v4')
        os.environ['AGENT_PAIR_PROTOCOL'] = '5'
        with self.assertRaisesRegex(ValueError, 'AGENT_PAIR_PROTOCOL'):
            self.s.new_protocol('four')
        os.environ.pop('AGENT_PAIR_PROTOCOL')
        self.put_setting('3')
        with self.assertRaisesRegex(ValueError, 'protocol.json'):
            self.s.new_protocol('pair')
        (self.tmp / 'state/protocol.json').write_text('{"new": ')
        with self.assertRaisesRegex(ValueError, 'cannot be read'):
            self.s.new_protocol('pair')
        with self.assertRaisesRegex(ValueError, 'shape'):
            self.s.new_protocol('six', '4')

    def test_the_setting_is_saved_and_replaced(self):
        self.assertIsNone(self.s.setting())
        self.s.set_setting('4')
        self.assertEqual(self.s.setting(), '4')
        self.s.set_setting('legacy')
        self.assertEqual(json.loads((self.tmp / 'state/protocol.json').read_text()), {'new': 'legacy'})
        (self.tmp / 'state/protocol.json').write_text('damaged')
        self.s.set_setting('4')                                     # a damaged setting is replaced by the choice
        self.assertEqual(self.s.setting(), '4')
        with self.assertRaises(ValueError):
            self.s.set_setting('5')
        self.assertEqual(self.s.setting(), '4')

    def test_a_setting_that_is_there_but_cannot_be_read_is_refused_never_taken_for_none(self):
        path = self.tmp / 'state/protocol.json'
        path.parent.mkdir(parents=True, exist_ok=True)
        damaged = {'a link to a file that is gone': lambda: path.symlink_to(self.tmp / 'gone.json'),
                   'an empty choice': lambda: path.write_text('{"new": null}'),
                   'a number for a word': lambda: path.write_text('{"new": 4}'),
                   'not an object': lambda: path.write_text('["4"]'),
                   'a folder': lambda: path.mkdir()}
        for name, make in damaged.items():
            with self.subTest(name):
                make()
                with self.assertRaisesRegex(ValueError, 'cannot be read'):
                    self.s.new_protocol('pair')
                os.environ['AGENT_PAIR_PROTOCOL'] = 'legacy'              # a choice above it still decides
                self.assertIsNone(self.s.new_protocol('pair'))
                os.environ.pop('AGENT_PAIR_PROTOCOL')
                path.rmdir() if path.is_dir() and not path.is_symlink() else path.unlink()
        for absent in (None, '{}', '{"shown": ["pair-words"]}'):              # no choice made: the default
            with self.subTest(absent=absent):
                if absent is not None:
                    path.write_text(absent)
                self.assertEqual(self.s.new_protocol('pair'), self.default('pair'))
                path.unlink(missing_ok=True)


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


class Terminal(io.StringIO):
    def isatty(self):
        return True


class PairExample(Selection):
    """Opting a pair into version 4 shows one before-and-after example of its words, once, in colour."""

    def test_once_to_a_person_at_a_terminal_in_the_palettes_colours(self):
        screen = Terminal()
        self.assertTrue(self.s.tell_once(screen))
        text = screen.getvalue()
        plain = self.pair.PALETTE.plain(text)
        self.assertIn('PAIR-REQUEST coder', plain)
        self.assertIn('PAIR-SEND is retired', plain)
        self.assertLessEqual(len(plain.splitlines()), 12)                  # short
        palette = self.pair.PALETTE
        for word, colour in (('coder', palette.ROLES['coder']), ('orchestrator', palette.ROLES['orchestrator']),
                             ('you', palette.ROLES['you'])):
            r, g, b = palette.rgb(colour)
            self.assertIn(f'38;2;{r};{g};{b}m{word}', text, word)
        again = Terminal()
        self.assertFalse(self.s.tell_once(again))
        self.assertEqual(again.getvalue(), '')

    def test_showing_it_never_writes_the_choice_back(self):
        # Another `agent-pair protocol` lands while the example is being shown: its choice stands.
        self.s.set_setting('4')
        meanwhile = []

        def printing(*args, file=None, **kwargs):
            if not meanwhile:
                meanwhile.append(self.s.set_setting('legacy'))
            file.write(' '.join(map(str, args)) + '\n')
        self.pair.print = printing
        self.assertTrue(self.s.tell_once(Terminal()))
        self.assertEqual(self.s.setting(), 'legacy')
        self.assertEqual(json.loads((self.tmp / 'state/protocol.json').read_text()), {'new': 'legacy'})
        self.assertFalse(self.s.tell_once(Terminal()))                        # and it still counts as shown

    def test_a_pipe_gets_nothing_and_it_still_counts_as_not_shown(self):
        piped = io.StringIO()
        self.assertFalse(self.s.tell_once(piped))
        self.assertEqual(piped.getvalue(), '')
        self.assertEqual(list((self.tmp / 'state').glob('*')) if (self.tmp / 'state').exists() else [], [])
        os.environ['NO_COLOR'] = '1'
        screen = Terminal()
        self.assertTrue(self.s.tell_once(screen))
        self.assertNotIn(ESCAPE, screen.getvalue())                         # NO_COLOR: shown plain


class Program(unittest.TestCase):
    """`agent-pair protocol [4|legacy]` through the staged program."""

    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix='relay-selection-cli-'))
        self.addCleanup(shutil.rmtree, self.tmp, ignore_errors=True)
        self.env = {k: v for k, v in os.environ.items() if k not in ('DISPLAY', 'NO_COLOR', 'AGENT_PAIR_PROTOCOL')}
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
        for args, code in ((('status', str(self.tmp / 'no-such-relay')), 1), (('action', '%999'), 4)):
            with self.subTest(args[0]):
                refused = subprocess.run([sys.executable, str(PAIR), *args], capture_output=True, text=True, timeout=60,
                                         env=dict(self.env, **screen), stdin=subprocess.DEVNULL)
                self.assertEqual(refused.returncode, code, refused.stdout + refused.stderr)
                self.assertIn('agent-pair: ', refused.stderr)
                self.assertFalse(opened.exists())

    def test_it_prints_and_sets_the_choice_for_new_sessions(self):
        shown = self.cli('protocol')
        self.assertEqual(shown.returncode, 0, shown.stderr)
        relay_loader.load(PAIR, 'agent_pair_selection_default')            # the staged program's own default
        default = sys.modules['wb_relay.selection'].DEFAULT_NEW
        self.assertTrue(shown.stdout.startswith(f'{default} (the default): '), shown.stdout)
        self.assertIn('saved relays keep their rules', shown.stdout)
        made = self.cli('protocol', '4')
        self.assertEqual(made.returncode, 0, made.stderr)
        self.assertTrue(made.stdout.startswith('4 (set for this PC): new pairs and four-agent relays start under relay '
                                               'protocol version 4'), made.stdout)
        self.assertNotIn('PAIR-REQUEST', made.stdout)                        # not a terminal: no example
        self.assertEqual(json.loads((self.tmp / 'state/protocol.json').read_text()), {'new': '4'})
        self.assertTrue(self.cli('protocol', env={'AGENT_PAIR_PROTOCOL': 'legacy'}).stdout.startswith(
            'legacy (AGENT_PAIR_PROTOCOL in this environment): '))
        back = self.cli('protocol', 'legacy')
        self.assertTrue(back.stdout.startswith('legacy (set for this PC): '), back.stdout)
        wrong = self.cli('protocol', '5')
        self.assertEqual(wrong.returncode, 2)
        self.assertIn("invalid choice: '5'", wrong.stderr)
        self.assertEqual(json.loads((self.tmp / 'state/protocol.json').read_text()), {'new': 'legacy'})

    def test_opting_in_at_a_terminal_shows_the_example_once(self):
        def at_terminal(*args):
            main, other = pty.openpty()
            try:
                done = subprocess.run([sys.executable, str(PAIR), *args], stdin=subprocess.DEVNULL, stdout=other,
                                      stderr=other, env=self.env, timeout=60)
                os.close(other)
                other = None
                chunks = []
                while True:
                    try:
                        chunk = os.read(main, 65536)
                    except OSError:
                        break
                    if not chunk:
                        break
                    chunks.append(chunk)
                return done.returncode, b''.join(chunks).decode('utf-8', 'replace')
            finally:
                os.close(main)
                if other is not None:
                    os.close(other)
        code, first = at_terminal('protocol', '4')
        self.assertEqual(code, 0, first)
        self.assertIn('PAIR-REQUEST', first)
        self.assertIn(ESCAPE, first)                                        # in the palette's colours
        code, second = at_terminal('protocol', '4')
        self.assertEqual(code, 0, second)
        self.assertNotIn('PAIR-REQUEST', second)
        self.assertIn('4 (set for this PC)', second)


if __name__ == '__main__':
    unittest.main(verbosity=2)
