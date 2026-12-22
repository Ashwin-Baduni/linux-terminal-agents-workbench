#!/usr/bin/env python3
"""What each way of starting a relay writes, now that a new session may choose version 4: a legacy start writes the
bytes it wrote before (legacy-configs.json, recorded from the code before the choice existed), and a version 4 start
of either shape saves protocol 4, its shape's reference folder and the version 4 first messages, with every member
named in its brief. In process, through the relay's own code from the staged home, with tmux and the panes answered
by stand-ins (config_harness.py); the protocol is driven directly to show that the config starts it as it should.
Run: the selection suite (seconds)."""
import json
from pathlib import Path
import shutil
import sys
import tempfile
import unittest

HERE = Path(__file__).resolve().parent
if str(HERE) not in sys.path:
    sys.path.insert(0, str(HERE))
import config_harness as harness  # noqa: E402

HOME = harness.HOME


class StandInRoute4:
    """What dispatch gives a version 4 relay where this program has no runtime adapter yet: the start only asks
    whether the rules are known."""
    NUMBERED_QUESTIONS = True


class Starts(unittest.TestCase):
    def setUp(self):
        self.scratch = Path(tempfile.mkdtemp(prefix='relay-configs-'))
        self.addCleanup(shutil.rmtree, self.scratch, ignore_errors=True)

    def load(self, env=None, v4=True):
        """The relay, loaded afresh; v4: dispatch knows version 4 (a stand-in where it has no adapter yet)."""
        self.pair, _ = harness.load(self, self.scratch, env)
        self.selection = sys.modules['wb_relay.selection']
        if v4:
            for shape in ('pair', 'three', 'four'):
                self.pair.POLICIES.setdefault((shape, 4), StandInRoute4)
        else:
            for shape in ('pair', 'three', 'four'):
                self.pair.POLICIES.pop((shape, 4), None)
        return self.pair

    def start(self, case, **options):
        seen = self.seen = []   # the Machine of the start in progress: seen[-1]
        try:
            self.directory, self.machine = harness.start(self.pair, self.scratch, case, seen, **options)
        finally:
            self.machine = seen[-1] if seen else None
        return json.loads((self.directory / 'config.json').read_text())

    def setting(self, word):
        path = self.scratch / 'state/protocol.json'
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps({'new': word}))


class LegacyStarts(Starts):
    GOLDEN = json.loads(harness.GOLDEN.read_text())

    def check(self, **options):
        for name, case in harness.CASES:
            with self.subTest(case=name, **{k: str(v) for k, v in options.items()}):
                shutil.rmtree(self.scratch / 'state/pairs', ignore_errors=True)
                self.start(case, **options)
                text = (self.directory / 'config.json').read_text()
                self.assertEqual(harness.scrubbed(text, self.directory, self.scratch), self.GOLDEN[name])

    def test_every_legacy_start_writes_the_bytes_it_wrote_before(self):
        self.assertEqual(list(self.GOLDEN), [name for name, _ in harness.CASES])
        self.load()
        self.check(protocol='legacy')
        self.assertNotIn('wb_relay.protocol', sys.modules)        # a legacy start never loads version 4's modules

    def test_a_start_with_nothing_chosen_runs_this_releases_default(self):
        # Whichever DEFAULT_NEW says: legacy writes the bytes it wrote before, 4 a version 4 config.
        self.load()
        if self.selection.DEFAULT_NEW == 'legacy':
            self.check()
            return
        for name, case in harness.CASES:
            with self.subTest(case=name):
                self.assertEqual(self.start(case)['protocol'], 4)

    def test_legacy_chosen_on_the_command_line_beats_version_4_set_elsewhere(self):
        self.load(env={'AGENT_PAIR_PROTOCOL': '4'})
        self.setting('4')
        self.check(protocol='legacy')

    def test_legacy_set_for_the_pc_or_in_the_environment(self):
        self.load()
        self.setting('legacy')
        self.check()
        self.load(env={'AGENT_PAIR_PROTOCOL': 'legacy'})
        self.setting('4')
        self.check()


class Version4Starts(Starts):
    FOUR = harness.FOUR

    def assert_v4(self, config, shape):
        self.assertEqual(config['protocol'], 4)
        self.assertIs(type(config['protocol']), int)                     # the number, never the text '4'
        self.assertEqual(config['v4_rules'], 5)                          # every start saves the revision before setup
        self.assertEqual(config['shape'], shape)
        self.assertEqual(config['controls'], str(self.selection.v4_controls(shape)))
        self.assertEqual(config['controls'], str(HOME / f'ai-memory/relay-controls/v4/{shape}'))
        self.assertEqual(set(config['setup']), set(config['order']))  # every member gets its first message from the relay
        names = [config['roles'][role]['name'] for role in config['order']]
        self.assertEqual(len(set(names)), len(names))
        for role in config['order']:
            spec = config['roles'][role]
            self.assertFalse(spec['handshake'])
            brief = self.selection.v4_launch_brief(config, role)
            self.assertIn(f'You are the {role.upper()}', brief)
            for other in config['order']:
                self.assertIn(f"{config['roles'][other]['name']} (", brief)   # every member by its pane name
            if spec['attached']:
                self.assertEqual(config['setup'][role], f"(Relay {spec['token']}. If you had a relay brief before, this "
                                                        'one replaces it.)\n\n' + brief)
            else:
                self.assertEqual(config['setup'][role], self.selection.v4_handshake(config, role))
                # The brief is its system prompt (Claude: --append-system-prompt; Codex: developer_instructions, quoted).
                self.assertTrue(any(arg in (brief, 'developer_instructions=' + json.dumps(brief, ensure_ascii=False))
                                    for arg in spec['command']), spec['command'])
                self.assertNotIn(config['setup'][role], spec['command'])  # and it starts with no prompt of its own

    def test_four_agents(self):
        self.load()
        for task in (harness.TASK, '  '):
            with self.subTest(task=task):
                config = self.start(('join_four', task), protocol='4')
                self.assert_v4(config, 'four')
                self.assertEqual(config['task'], task.strip())
                legacy = json.loads(LegacyStarts.GOLDEN['four, with a task'])
                v4_only = ('v4_rules', 'release', 'reference')
                self.assertEqual([k for k in config if k not in v4_only], list(legacy))   # the same keys, in order;
                # v4_rules: the revision of version 4's rules, saved by version 4 only (relay-finish-v4-0-6); release
                # and reference: its pin and frozen reference files (relays-keep-their-release)
                self.assertEqual(config['roles']['orchestrator'], {**legacy['roles']['orchestrator'],
                                                                   'token': config['id'] + ':orchestrator'})

    def test_three_agents(self):
        """decision: relay-of-three: a join of three running agents, version 4 with revision 3, the four's keys."""
        self.load()
        for task in (harness.TASK, ''):
            with self.subTest(task=task):
                config = self.start(('join_three', task), protocol='4')
                self.assert_v4(config, 'three')
                self.assertEqual(config['order'], list(harness.THREE))
                self.assertEqual(config['task'], task)
                four = self.start(('join_four', task), protocol='4')
                self.assertEqual(list(config), list(four))

    def test_three_agents_refuse_the_legacy_relay_before_anything_changes(self):
        self.load()
        with self.assertRaisesRegex(Exception, '--protocol 4'):
            self.start(('join_three', harness.TASK), protocol='legacy')
        self.assertFalse(any('@pair_dir' in o for o in self.machine.options.values()))
        self.assertEqual(self.machine.opened, [])

    def test_a_pair_of_running_agents(self):
        self.load()
        for task in (harness.TASK, ''):
            with self.subTest(task=task):
                config = self.start(('join', {'orchestrator': 'codex', 'coder': 'claude'}, task), protocol='4')
                self.assert_v4(config, 'pair')
                self.assertTrue(all(config['roles'][r]['attached'] for r in ('orchestrator', 'coder')))
                self.assertEqual([args for args, _ in self.machine.launched()], [])   # nothing started

    def test_a_pair_with_a_member_the_relay_starts(self):
        self.load()
        config = self.start(('join', {'orchestrator': 'codex', 'coder': 'claude:claude-haiku-5-5:low'}, harness.TASK),
                            protocol='4')
        self.assert_v4(config, 'pair')
        coder = config['roles']['coder']
        self.assertEqual((coder['attached'], coder['name'], coder['model']), (False, 'Agent 6', 'claude-haiku-5-5'))
        self.assertIn('Agent 6 (Claude): coder ← you', self.selection.v4_launch_brief(config, 'coder'))
        pane = config['panes']['coder']
        started = [args for args, _ in self.machine.calls if pane in args or (args and args[-1] == 'sleep infinity')]
        self.assertEqual(started[0][-1], 'sleep infinity')                        # it waits for its name
        self.assertEqual(self.machine.options[pane]['@name'], 'Agent 6')
        (respawn,) = [args for args, _ in self.machine.launched()]
        self.assertEqual(respawn[:4], ('respawn-pane', '-k', '-t', pane))
        self.assertIn('run-agent --role coder', respawn[-1])

    def test_a_new_pair_window(self):
        self.load()
        config = self.start(('create', 'codex:gpt-6-astra', 'claude:claude-opus-5-5', harness.TASK), protocol='4')
        self.assert_v4(config, 'pair')
        self.assertEqual(config['task'], harness.TASK)
        launched = [args for args, _ in self.machine.launched()]
        self.assertEqual([args[3] for args in launched], [config['panes']['orchestrator'], config['panes']['coder']])
        relay = next(i for i, (args, _) in enumerate(self.machine.calls) if 'relay' in str(args[-1]).split())
        last = max(i for i, (args, _) in enumerate(self.machine.calls) if 'run-agent' in str(args[-1]))
        self.assertLess(last, relay)                                               # the members first, then the relay
        self.assertEqual((self.directory / 'conversation.md').read_text().count(harness.TASK), 1)

    def test_version_4_set_for_the_pc_or_in_the_environment(self):
        self.load()
        self.setting('4')
        self.assert_v4(self.start(('join_four', harness.TASK)), 'four')
        self.load(env={'AGENT_PAIR_PROTOCOL': '4'})
        self.assert_v4(self.start(('join', {'orchestrator': 'codex', 'coder': 'claude'}, '')), 'pair')

    def test_the_reference_folder_is_the_root_given_when_the_relay_starts(self):
        root = self.scratch / 'controls'
        self.load(env={'AGENT_PAIR_CONTROLS_ROOT': root})
        config = self.start(('join', {'orchestrator': 'codex', 'coder': 'claude'}, ''), protocol='4')
        self.assertEqual(config['controls'], str(root.resolve() / 'v4/pair'))

    def test_a_program_without_version_4_refuses_before_anything_is_written(self):
        self.load(v4=False)
        cases = (('join_four', harness.TASK), ('join', {'orchestrator': 'codex', 'coder': 'claude'}, ''),
                 ('create', 'claude', 'codex', ''))
        for case in cases:
            with self.subTest(case=case[0]):
                with self.assertRaisesRegex(ValueError, 'protocol 4'):
                    self.start(case, protocol='4')
                self.assertEqual(list((self.scratch / 'state').glob('pairs/*')), [])
                self.assertEqual(self.machine.calls, [])                                     # no pane touched

    def test_each_brief_names_its_own_reference_file_and_the_handshake_is_the_protocols(self):
        self.load()
        from wb_relay.protocol import controls, topology
        for case, shape in ((('join', {'orchestrator': 'codex', 'coder': 'claude'}, ''), 'pair'),
                            (('join_four', harness.TASK), 'four'), (('create', 'claude', 'codex', ''), 'pair')):
            with self.subTest(case=case[0]):
                config = self.start(case, protocol='4')
                # The relay's own frozen copy of the shared files (decision: relays-keep-their-release).
                self.assertEqual(config['reference'], str(self.directory / 'reference'))
                for role in config['order']:
                    path = f"{config['reference']}/{role}/2-your-words.md"
                    self.assertIn(path, self.selection.v4_launch_brief(config, role))
                    self.assertTrue(Path(path).is_file(), path)
                    self.assertEqual(Path(path).read_text(), Path(f"{config['controls']}/{role}/2-your-words.md").read_text())
                    if not config['roles'][role]['attached']:
                        self.assertEqual(config['setup'][role], controls.handshake(topology.get(shape), role))


class RecordsShutdown(Starts):
    """Starts whose PC-wide shutdown choice is recorded (and kept in the scratch state) instead of refused."""
    READS = ('capture-pane', 'display-message', 'show-option', 'list-panes', 'list-sessions')   # tmux calls that change nothing

    def load(self, env=None, v4=True):
        self.shutdowns = []
        pair = super().load(env, v4)
        self.set_shutdown = pair.set_shutdown       # the real one, writing the scratch state's shutdown.json
        return pair

    def start(self, case, **options):
        """As Starts.start, with the PC-wide shutdown recorded instead of refused."""
        wire = harness.wire

        def chosen(on, by='', reason=''):
            self.shutdowns.append((on, reason))
            self.set_shutdown(on, by=by, reason=reason)

        def recording(pair, machine):
            wire(pair, machine)
            pair.set_shutdown = chosen
        harness.wire = recording
        try:
            return super().start(case, **options)
        finally:
            harness.wire = wire


class RejectedStarts(RecordsShutdown):
    """A version 4 start that cannot go ahead leaves nothing behind: a member that cannot start here is refused before
    the shutdown setting, a pane or the relay folder changes, and a start that fails once its panes are open closes
    them, removes its folder and puts the shutdown setting back."""
    LAUNCHED = (('create', 'opencode:opencode/deepseek-v4.1-flash-free', 'claude', ''),
                ('join', {'orchestrator': 'codex', 'coder': 'opencode:opencode/deepseek-v4.1-flash-free'}, ''))

    def assert_nothing_changed(self):
        changes = [args for args, _ in self.machine.calls if args[0] not in self.READS]
        self.assertEqual(changes, [])                                              # no window, pane or option
        self.assertEqual(self.machine.options, {})
        self.assertEqual(self.shutdowns, [])
        self.assertEqual(list((self.scratch / 'state').glob('pairs/*')), [])
        self.assertFalse((self.scratch / 'state/briefs').exists())                # no brief file written either

    def test_opencode_in_a_folder_that_is_not_public_is_refused_first(self):
        self.load()
        for case in self.LAUNCHED:
            with self.subTest(case=case[0]):
                with self.assertRaisesRegex(ValueError, 'only runs in public folders'):
                    self.start(case, protocol='4', shutdown=True)
                self.assert_nothing_changed()

    def test_a_program_that_is_not_installed_is_refused_first(self):
        self.load()

        def binary(agent):
            raise ValueError(f'Install {agent} and sign in first.')
        self.pair.binary = binary
        for case in (('create', 'codex', 'claude', ''), ('join', {'orchestrator': 'codex', 'coder': 'claude:claude-haiku-5-5'}, '')):
            with self.subTest(case=case[0]):
                with self.assertRaisesRegex(ValueError, 'Install'):
                    self.start(case, protocol='4', shutdown=True)
                self.assert_nothing_changed()

    def test_a_start_that_fails_once_its_panes_are_open_closes_them_and_leaves_nothing(self):
        self.load()

        def broken(directory, shape):
            raise OSError('No space left on device')
        self.pair.project_controls = broken
        for case in (('create', 'codex', 'claude', ''), ('join', {'orchestrator': 'codex', 'coder': 'claude:claude-haiku-5-5'}, '')):
            with self.subTest(case=case[0]):
                with self.assertRaisesRegex(OSError, 'No space'):
                    self.start(case, protocol='4', shutdown=True)
                self.assertTrue(self.machine.opened)
                self.assertEqual(sorted(self.machine.killed()), sorted(self.machine.opened))   # its own panes only
                self.assertNotIn('%1', self.machine.killed())                    # a running agent that joined stays
                self.assertEqual(self.machine.launched(), [])                    # no member started
                self.assertEqual(self.shutdowns, [])
                self.assertEqual(list((self.scratch / 'state').glob('pairs/*')), [])

    def test_a_start_that_fails_after_the_shutdown_choice_puts_it_back(self):
        self.load()
        place = sys.modules['wb_relay.panes'].place_relay

        def broken(*args, **kwargs):
            raise OSError('the relay pane could not open')
        sys.modules['wb_relay.lifecycle'].place_relay = broken
        self.addCleanup(setattr, sys.modules['wb_relay.lifecycle'], 'place_relay', place)
        for case in (('create', 'codex', 'claude', ''), ('join', {'orchestrator': 'codex', 'coder': 'claude:claude-haiku-5-5'}, '')):
            with self.subTest(case=case[0]):
                self.shutdowns.clear()
                with self.assertRaises(OSError):
                    self.start(case, protocol='4', shutdown=True)
                self.assertEqual([on for on, _ in self.shutdowns], [True, False])   # chosen, then put back
                self.assertEqual(sorted(self.machine.killed()), sorted(self.machine.opened))
                self.assertEqual(list((self.scratch / 'state').glob('pairs/*')), [])


class RejectedFours(RecordsShutdown):
    """The same for four agents (S2: both shapes), version 4 and legacy: a later failure undoes only what this start
    did: the relay pane it opened, the four running agents' options and any name it gave them, the shutdown choice
    (made just before the relay pane), the new relay folder. None of the four agents is ever closed."""
    JOINED = ('%1', '%2', '%3', '%4')

    def assert_undone(self, given_names=()):
        machine = self.machine
        self.assertEqual(sorted(machine.killed()), sorted(machine.opened))           # only a pane it opened
        self.assertFalse(set(machine.killed()) & set(self.JOINED))
        unset = machine.unset()
        for pane in self.JOINED:
            if '@pair_dir' in machine.options.get(pane, {}):                          # options it gave are taken back
                self.assertIn((pane, '@pair_dir'), unset, pane)
        for pane in given_names:
            self.assertIn((pane, '@name'), unset, pane)                                # a name it gave is taken back
        self.assertEqual(list((self.scratch / 'state').glob('pairs/*')), [])

    def test_a_version_4_four_whose_reference_files_fail_leaves_nothing(self):
        self.load()

        def broken(directory, shape):
            raise OSError('No space left on device')
        self.pair.project_controls = broken
        with self.assertRaisesRegex(OSError, 'No space'):
            self.start(('join_four', ''), protocol='4', shutdown=True, unnamed=('%2',))
        self.assertEqual(self.machine.options.get('%2', {}).get('@name'), 'Agent 6')   # named first, for the brief
        self.assert_undone(given_names=('%2',))
        self.assertEqual(self.machine.opened, [])                                    # the relay pane never opened
        self.assertEqual(self.shutdowns, [])
        self.assertFalse(any('@pair_dir' in o for o in self.machine.options.values()))   # files before options

    def test_a_four_that_fails_after_the_shutdown_choice_puts_everything_back(self):
        place = sys.modules['wb_relay.panes'].place_relay
        for protocol in ('4', 'legacy'):
            with self.subTest(protocol=protocol):
                self.load()

                def broken(*args, **kwargs):
                    raise OSError('the relay pane could not open')
                sys.modules['wb_relay.lifecycle'].place_relay = broken
                self.addCleanup(setattr, sys.modules['wb_relay.lifecycle'], 'place_relay', place)
                with self.assertRaisesRegex(OSError, 'relay pane'):
                    self.start(('join_four', harness.TASK), protocol=protocol, shutdown=True)
                self.assertEqual([on for on, _ in self.shutdowns], [True, False])       # chosen, then put back
                self.assertFalse(self.pair.shutdown_plan()['on'])
                self.assert_undone()
                self.assertTrue(all((pane, '@pair_dir') in self.machine.unset() for pane in self.JOINED))

    def test_a_running_agent_named_by_a_failed_version_4_pair_gets_its_name_back(self):
        self.load()

        def broken(directory, shape):
            raise OSError('No space left on device')
        self.pair.project_controls = broken
        with self.assertRaises(OSError):
            self.start(('join', {'orchestrator': 'codex', 'coder': 'claude:claude-haiku-5-5'}, ''), protocol='4',
                       unnamed=('%1',))
        self.assertIn(('%1', '@name'), self.machine.unset())
        self.assertNotIn('%1', self.machine.killed())

    def test_a_legacy_four_still_writes_the_bytes_it_wrote_before(self):
        self.load()
        golden = json.loads(harness.GOLDEN.read_text())
        for name, case in harness.CASES:
            if case[0] == 'join_four':
                with self.subTest(case=name):
                    self.start(case, protocol='legacy')
                    text = (self.directory / 'config.json').read_text()
                    self.assertEqual(harness.scrubbed(text, self.directory, self.scratch), golden[name])
                    self.assertEqual(self.machine.killed(), [])
        self.start(('join_four', harness.TASK), protocol='legacy', shutdown=True)   # chosen and kept on success
        self.assertEqual([on for on, _ in self.shutdowns], [True])
        self.assertTrue(json.loads((self.directory / 'config.json').read_text())['shutdown'])


class FoursFinishInsideTheUnwind(RecordsShutdown):
    """Writing the task to the conversation and selecting the lead are the start's last steps, inside its unwind: when
    either fails the start is reported failed and nothing of it keeps running (version 4 and legacy)."""

    def test_a_four_whose_last_steps_fail_leaves_no_relay_running(self):
        for protocol in ('4', 'legacy'):
            for step in ('conversation', 'select-pane'):
                with self.subTest(protocol=protocol, step=step):
                    self.load()
                    conversation = sys.modules['wb_relay.lifecycle'].conversation
                    fail_on = ('select-pane',) if step == 'select-pane' else ()
                    if step == 'conversation':
                        def broken(*args, **kwargs):
                            raise OSError('conversation.md could not be written')
                        sys.modules['wb_relay.lifecycle'].conversation = broken
                        self.addCleanup(setattr, sys.modules['wb_relay.lifecycle'], 'conversation', conversation)
                    with self.assertRaises(OSError):
                        self.start(('join_four', harness.TASK), protocol=protocol, shutdown=True, fail_on=fail_on)
                    self.assertTrue(self.machine.opened)                                      # the relay pane opened
                    self.assertEqual(sorted(self.machine.killed()), sorted(self.machine.opened))   # and it is closed
                    self.assertFalse(set(self.machine.killed()) & {'%1', '%2', '%3', '%4'})
                    self.assertTrue(all((p, '@pair_dir') in self.machine.unset() for p in ('%1', '%2', '%3', '%4')))
                    self.assertEqual([on for on, _ in self.shutdowns], [True, False])
                    self.assertEqual(list((self.scratch / 'state').glob('pairs/*')), [])


class IdleShellUntouched(RecordsShutdown):
    """A version 4 start never takes an idle shell already in the window: its new member gets a pane split for it, and
    only that pane is closed when the start fails. The owner may start an editor or a job in the shell at any moment
    (here: while the reference files are written), and nothing of the start touches it (review round 3, blocker 5).
    The legacy pair join keeps taking an idle shell, as before."""
    CASE = ('join', {'orchestrator': 'codex', 'coder': 'claude:claude-haiku-5-5'}, '')
    SHELL = {'%7': 'Agent 7'}

    def load(self, env=None, v4=True):
        pair = super().load(env, v4)
        pair.shell_idle = lambda pid: True          # '%7' runs nothing when the start looks
        return pair

    def editor_starts_meanwhile(self, then=None):
        """The owner starts an editor in '%7' while the start writes its reference files; then: raise it after."""
        real = self.pair.project_controls

        def projecting(directory, shape):
            self.seen[-1].info['%7']['pane_current_command'] = 'vim'
            if then:
                raise then
            return real(directory, shape)
        self.pair.project_controls = projecting

    def assert_shell_untouched(self):
        touched = [args for args, _ in self.machine.calls if '%7' in args and args[0] not in self.READS]
        self.assertEqual(touched, [])                                       # never respawned, killed or renamed
        self.assertNotIn('%7', self.machine.options)
        self.assertNotIn('%7', self.machine.killed())

    def test_the_member_gets_a_pane_of_its_own_and_the_shell_is_left_alone(self):
        self.load()
        self.editor_starts_meanwhile()
        config = self.start(self.CASE, protocol='4', shells=self.SHELL)
        self.assertIn(config['panes']['coder'], self.machine.opened)       # a pane split for it
        self.assertNotEqual(config['panes']['coder'], '%7')
        self.assert_shell_untouched()
        self.assertEqual(self.machine.killed(), [])

    def test_a_failure_closes_only_the_pane_split_for_the_member(self):
        self.load()
        self.editor_starts_meanwhile(then=OSError('No space left on device'))
        with self.assertRaisesRegex(OSError, 'No space'):
            self.start(self.CASE, protocol='4', shells=self.SHELL)
        self.assertEqual(sorted(self.machine.killed()), sorted(self.machine.opened))
        self.assert_shell_untouched()
        self.assertEqual(list((self.scratch / 'state').glob('pairs/*')), [])

    def test_a_failure_after_the_member_started_closes_only_its_own_pane(self):
        self.load()
        self.editor_starts_meanwhile()
        place = sys.modules['wb_relay.lifecycle'].place_relay

        def broken(*args, **kwargs):
            raise OSError('the relay pane could not open')
        sys.modules['wb_relay.lifecycle'].place_relay = broken
        self.addCleanup(setattr, sys.modules['wb_relay.lifecycle'], 'place_relay', place)
        with self.assertRaises(OSError):
            self.start(self.CASE, protocol='4', shells=self.SHELL)
        self.assertEqual(sorted(self.machine.killed()), sorted(self.machine.opened))
        self.assert_shell_untouched()


class ReferenceFilesFirst(Starts):
    """The session's read-only reference files exist before any member starts, and the config already names version 4
    and the folder (what the OpenCode sandbox checks before it starts a member), for every start and a reopen."""

    def assert_ready_before(self, calls, config):
        controls = str((self.directory / 'controls').relative_to(self.scratch))
        self.assertTrue(calls)
        for args, seen in calls:
            self.assertIn(controls, seen, f'started before its reference files: {args}')
        from wb_relay.protocol import controls as rendered, topology
        files = rendered.files(topology.get(config['shape']))
        folder = self.directory / 'controls'
        self.assertEqual({str(p.relative_to(folder)) for p in folder.rglob('*') if p.is_file()}, set(files))

    def relay_pane_started(self):
        return [(args, seen) for args, seen in self.machine.calls if args[0] == 'split-window' and 'relay' in str(args[-1]).split()]

    def test_every_start_writes_them_before_any_member_or_the_relay(self):
        self.load()
        for case in (('create', 'codex:gpt-6-astra', 'claude:claude-opus-5-5', ''),
                     ('join', {'orchestrator': 'codex', 'coder': 'claude:claude-haiku-5-5:low'}, harness.TASK),
                     ('join', {'orchestrator': 'codex', 'coder': 'claude'}, ''), ('join_four', '')):
            with self.subTest(case=case[0]):
                config = self.start(case, protocol='4')
                self.assert_ready_before(self.machine.launched() + self.relay_pane_started(), config)

    def test_a_legacy_start_writes_none(self):
        self.load()
        for name, case in harness.CASES:
            with self.subTest(case=name):
                self.start(case, protocol='legacy')
                self.assertFalse((self.directory / 'controls').exists())

    def test_a_reopened_relay_gets_them_again_before_its_members_restart(self):
        self.load()
        config = self.start(('create', 'claude', 'codex:gpt-6-astra', ''), protocol='4')
        shutil.rmtree(self.directory / 'controls')
        self.machine.calls.clear()
        self.machine.options.clear()           # its window closed: no pane names the relay any more
        panes = {'orchestrator': '%31', 'coder': '%32'}
        self.pair.revive(self.directory, panes, '%33', {'orchestrator': 'session-1', 'coder': 'session-2'})
        restarted = [(args, seen) for args, seen in self.machine.calls if args[0] == 'respawn-pane']
        self.assertEqual([args[3] for args, _ in restarted], ['%31', '%32', '%33'])   # the members, then the relay
        self.assert_ready_before(restarted, config)
        self.assertEqual(json.loads((self.directory / 'status.json').read_text())['mode'], 'paused')


class TheConfigStartsTheProtocol(Starts):
    """The protocol itself, given a version 4 config: one activation after every READY when there is no task, one
    numbered root when there is one, each member's first message exactly its setup text."""

    def run_setup(self, config):
        from wb_relay.protocol import Relay
        relay = Relay(config['shape'], {r: config['roles'][r]['name'] for r in config['order']}, folder=config['controls'])
        relay.setup(config['setup'], config['task'], 0)
        clock = 1
        for role in config['order']:
            delivery = relay.next_delivery(role, clock)
            self.assertIn(config['setup'][role], delivery.text)
            relay.delivery_started(delivery.id, clock)
            relay.turn_ended(role, 'READY', clock, delivery=delivery.id)
            clock += 1
        return relay

    def test_both_shapes_with_and_without_a_task(self):
        self.load()
        cases = {('four', True): ('join_four', harness.TASK), ('four', False): ('join_four', ''),
                 ('pair', True): ('join', {'orchestrator': 'codex', 'coder': 'claude:claude-haiku-5-5'}, harness.TASK),
                 ('pair', False): ('create', 'claude', 'codex', '')}
        for (shape, tasked), case in cases.items():
            with self.subTest(shape=shape, task=tasked):
                shutil.rmtree(self.scratch / 'state', ignore_errors=True)
                config = self.start(case, protocol='4')
                relay = self.run_setup(config)
                top = config['order'][0]
                first = relay.next_delivery(top, 100)
                self.assertIsNotNone(first)
                if tasked:
                    self.assertIn('· the task #1]', first.text)
                    self.assertIn(harness.TASK, first.text)
                    self.assertEqual(relay.status()['open'], [{'number': 1, 'kind': 'task', 'from': 'human', 'holder': top}])
                else:
                    self.assertIn('The relay is ready.', first.text)
                    self.assertEqual(relay.status()['open'], [])
                relay.delivery_started(first.id, 101)
                relay.turn_ended(top, 'PAIR-NOTHING', 102, delivery=first.id)
                self.assertIsNone(relay.next_delivery(top, 103))                 # nothing more: one activation, one root


if __name__ == '__main__':
    unittest.main(verbosity=2)
