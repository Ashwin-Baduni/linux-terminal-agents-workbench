#!/usr/bin/env python3
"""The narrow fixes v3.0.2 makes to the legacy engines (round 2, D3), each for both shapes where the behaviour exists
in both: in process, through the relay's own code from the staged home (relay_loader), nothing reaching tmux, a
screen or the PC. The conformance suite holds the same faults as hand-written scenarios; these tests pin the
details (the refusal's text, the exact rules chosen, the files left untouched)."""
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import types
import unittest

HERE = Path(__file__).resolve().parent
for path in (HERE.parents[1], HERE):
    if str(path) not in sys.path:
        sys.path.insert(0, str(path))
import support  # noqa: E402
import relay_loader  # noqa: E402

HOME = support.home()
PAIR = HOME / '.local/bin/agent-pair'
SAMPLE = '20260101-000000-sample'


def scratch(test):
    folder = Path(tempfile.mkdtemp(prefix='relay-fixes-'))
    test.addCleanup(shutil.rmtree, folder, ignore_errors=True)
    return folder


def config(shape, protocol=None, task='Build the loader.'):
    roles = ('orchestrator', 'coder') if shape == 'pair' else ('orchestrator', 'researcher', 'auditor', 'coder')
    made = {'id': SAMPLE, 'shape': shape, 'order': list(roles), 'folder': '/home/you/project', 'task': task, 'joined': True,
            'setup': {}, 'panes': {role: f'%{i}' for i, role in enumerate(roles, 1)},
            'roles': {role: {'agent': 'claude', 'model': '', 'effort': '', 'label': f'Claude · Agent {i}', 'name': f'Agent {i}',
                             'attached': True, 'token': f'{SAMPLE}:{role}', 'handshake': False}
                      for i, role in enumerate(roles, 1)}}
    if protocol is not None:
        made['protocol'] = protocol
    return made


def folder_with(test, made, status=None):
    directory = scratch(test) / 'relay'
    (directory / 'events').mkdir(parents=True)
    (directory / 'config.json').write_text(json.dumps(made))
    (directory / 'status.json').write_text(json.dumps(status or {'mode': 'running', 'rules': 2, 'round': 2, **{
        f'{role}_ready': True for role in made['order']}}))
    return directory


def tree(folder):
    return {str(p.relative_to(folder)): p.read_bytes() for p in sorted(Path(folder).rglob('*')) if p.is_file()}


class Relay(unittest.TestCase):
    """A relay loaded afresh, with every way out to the machine refused."""

    def setUp(self):
        state = scratch(self)
        # These are the legacy engines' fixes: a relay these tests start runs legacy rules whatever the default for new
        # sessions is (selection.DEFAULT_NEW).
        for key, value in {'AGENT_PAIR_STATE': state / 'state', 'AGENT_PAIR_CLAIMS': state / 'claims',
                           'AGENT_PAIR_CONTROLS': state / 'relay-controls', 'AGENT_PAIR_PROTOCOL': 'legacy'}.items():
            os.environ[key] = str(value)
            self.addCleanup(os.environ.pop, key, None)
        self.pair = relay_loader.load(PAIR, 'agent_pair_fixes')

        def refuse(*args, **kwargs):
            raise AssertionError(f'reached the machine: {args!r:.120}')
        for name in ('tmux', 'run', 'spawn', 'notify', 'dialog', 'own_dialog', 'set_shutdown', 'set_shutdown_due'):
            setattr(self.pair, name, refuse)


class ExactDispatch(Relay):
    """Audit finding 10: the rules come from the saved (shape, protocol), exactly; an unknown one is refused before
    anything changes, in setup, hooks, status, revive and the runtime."""

    def test_the_rules_each_known_relay_runs(self):
        pair = self.pair
        self.assertIs(pair.policy_for(config('pair')), pair.PairPolicy)
        self.assertIs(pair.policy_for({}), pair.PairPolicy)                       # a config from before shapes
        self.assertIs(pair.policy_for(config('four')), pair.FourRoute)            # four agents before version 3
        self.assertIs(pair.policy_for(config('four', 2)), pair.FourRoute)
        self.assertIs(pair.policy_for(config('four', 3)), pair.FourRoute3)

    def test_an_unknown_protocol_is_refused_for_both_shapes(self):
        for made in (config('four', 9), config('four', 7), config('pair', 9), config('four', 'x')):
            with self.subTest(shape=made['shape'], protocol=made['protocol']):
                with self.assertRaises(ValueError) as caught:
                    self.pair.policy_for(made)
                self.assertIn('protocol', str(caught.exception))
                with self.assertRaises(ValueError):
                    self.pair.setup_text(made, 'orchestrator')

    def test_the_runtime_refuses_before_it_writes_anything(self):
        for made in (config('four', 7), config('pair', 9)):
            with self.subTest(shape=made['shape']):
                directory = folder_with(self, made)
                before = tree(directory)
                with self.assertRaises(ValueError):
                    self.pair.Relay(directory)
                self.assertEqual(tree(directory), before)          # no journal, no status written

    def test_revive_refuses_before_it_moves_anything(self):
        for made in (config('four', 7), config('pair', 9)):
            with self.subTest(shape=made['shape']):
                directory = folder_with(self, made)
                (directory / 'events' / '1-coder.json').write_text('{}')
                before = tree(directory)
                panes = {role: f'%{9 + i}' for i, role in enumerate(made['order'])}
                with self.assertRaises(ValueError):
                    self.pair.revive(directory, panes, '%99')
                self.assertEqual(tree(directory), before)

    def test_the_hook_adds_no_line_for_rules_it_does_not_know(self):
        for made, role in ((config('four', 7), 'auditor'), (config('pair', 9), 'coder')):
            with self.subTest(shape=made['shape']):
                self.assertIsNone(self.pair.human_context(folder_with(self, made), role, 'How is it going?'))

    HOOK_EVENTS = ({'hook_event_name': 'PreToolUse', 'tool_name': 'Bash'}, {'hook_event_name': 'Stop',
                   'last_assistant_message': 'Done. MARK-STOP'}, {'hook_event_name': 'UserPromptSubmit', 'prompt': 'Hi'})

    @staticmethod
    def snapshot(directory):
        """Every path under the folder with its mode and, where it can be read, its bytes (a config the test made
        unreadable is compared by name and mode; a link by where it points, never followed)."""
        found = {}
        for path in sorted(Path(directory).rglob('*')):
            try:
                content = ('link', os.readlink(path)) if path.is_symlink() else path.read_bytes() if path.is_file() else None
            except PermissionError:
                content = 'unreadable'
            found[str(path.relative_to(directory))] = (path.lstat().st_mode, content)
        return found

    def hooked(self, directory, role, data):
        """The hook run in process for an agent of the folder: (the folder before, after, what it printed)."""
        import contextlib
        import io
        from unittest import mock
        (directory / 'urgent' / role).mkdir(parents=True, exist_ok=True)
        (directory / 'urgent' / role / '1.md').write_text('PAIR-NOW for you. MARK-URGENT')
        before = self.snapshot(directory)
        printed = io.StringIO()
        environment = {k: v for k, v in os.environ.items() if k not in ('TMUX', 'TMUX_PANE')}
        environment.update(AGENT_PAIR_DIR=str(directory), AGENT_PAIR_ROLE=role)
        with mock.patch.dict(os.environ, environment, clear=True), \
                mock.patch('sys.stdin', io.StringIO(json.dumps(data))), contextlib.redirect_stdout(printed):
            self.pair.hook()
        return before, self.snapshot(directory), printed.getvalue()

    def test_the_hook_leaves_a_relay_with_unknown_rules_byte_identical(self):
        """Review finding 8: the hook checks the saved rules before it files an event, touches a heartbeat or claims
        an urgent message (or marks a foreign agent)."""
        for made, role in ((config('four', 7), 'auditor'), (config('pair', 9), 'coder')):
            for data in self.HOOK_EVENTS:
                with self.subTest(shape=made['shape'], event=data['hook_event_name']):
                    before, after, printed = self.hooked(folder_with(self, made), role, data)
                    self.assertEqual(after, before)
                    self.assertEqual(printed, '')
        before, after, printed = self.hooked(folder_with(self, config('four', 3)), 'auditor', self.HOOK_EVENTS[0])
        self.assertNotEqual(after, before)                    # rules it runs: it claims
        self.assertIn('MARK-URGENT', printed)

    def test_the_hook_leaves_a_relay_whose_config_cannot_be_read_byte_identical(self):
        """Review round 2, finding 8: a config that exists but cannot be read (damaged, not an object, no permission)
        is not taken for a pair's missing one: the hook changes nothing. A missing config is still a pair's."""
        damaged = {'malformed': b'{"shape": "four", "protocol": 3, ', 'not an object': b'[1, 2, 3]'}
        for what, content in damaged.items():
            for data in self.HOOK_EVENTS:
                with self.subTest(config=what, event=data['hook_event_name']):
                    directory = folder_with(self, config('four', 3))
                    (directory / 'config.json').write_bytes(content)
                    before, after, printed = self.hooked(directory, 'auditor', data)
                    self.assertEqual((after, printed), (before, ''))
        for data in self.HOOK_EVENTS:
            with self.subTest(config='no permission', event=data['hook_event_name']):
                directory = folder_with(self, config('four', 3))
                (directory / 'config.json').chmod(0)
                self.addCleanup((directory / 'config.json').chmod, 0o600)
                if os.access(directory / 'config.json', os.R_OK):
                    self.skipTest('this user reads files without permission (root)')
                before, after, printed = self.hooked(directory, 'auditor', data)
                self.assertEqual((after, printed), (before, ''))
        directory = folder_with(self, config('pair'))
        (directory / 'config.json').unlink()                  # none at all: a pair's rules, as before
        before, after, printed = self.hooked(directory, 'coder', self.HOOK_EVENTS[0])
        self.assertNotEqual(after, before)
        self.assertIn('MARK-URGENT', printed)

    def test_the_hook_leaves_a_relay_whose_config_is_a_dangling_link_byte_identical(self):
        """Review round 3: a config.json that is a link to a file that is gone raises FileNotFoundError like a missing
        config, but the entry is there: its rules are unknown, not a pair's, and the hook changes nothing."""
        for data in self.HOOK_EVENTS:
            with self.subTest(event=data['hook_event_name']):
                directory = folder_with(self, config('four', 3))
                (directory / 'config.json').unlink()
                (directory / 'config.json').symlink_to(scratch(self) / 'moved-away.json')
                before, after, printed = self.hooked(directory, 'auditor', data)
                self.assertEqual((after, printed), (before, ''))
                self.assertEqual(self.pair.saved_config(directory), None)

    def test_a_new_four_agent_relay_with_unknown_rules_is_refused_before_it_is_made(self):
        state = Path(os.environ['AGENT_PAIR_STATE'])
        os.environ['AGENT_PAIR_FOUR_PROTOCOL'] = '7'          # what a new four-agent relay would run, read at load
        self.addCleanup(os.environ.pop, 'AGENT_PAIR_FOUR_PROTOCOL', None)
        self.setUp()
        with self.assertRaises(ValueError) as caught:
            self.pair.join_four_locked({'orchestrator': '%1', 'researcher': '%2', 'auditor': '%3', 'coder': '%4'}, 'A task.')
        self.assertIn('protocol', str(caught.exception))
        self.assertFalse((state / 'pairs').exists())

    def test_status_refuses_rules_it_does_not_know(self):
        directory = folder_with(self, config('four', 7))
        env = {k: v for k, v in os.environ.items() if k not in ('TMUX', 'TMUX_PANE', 'DISPLAY', 'WAYLAND_DISPLAY')}
        result = subprocess.run([sys.executable, str(PAIR), 'status', str(directory)], capture_output=True, text=True,
                                timeout=60, env=env, cwd=directory)
        self.assertEqual(result.returncode, 1)
        self.assertIn('protocol 7', result.stderr)
        self.assertEqual(result.stdout, '')


class HumanLine(Relay):
    """Audit finding 10: the line the hook adds to what the human types follows the relay's own rules."""

    def test_each_relay_gets_the_line_of_its_own_rules(self):
        pair = self.pair
        four3 = folder_with(self, config('four', 3))
        four2 = folder_with(self, config('four', 2))
        line3 = pair.human_context(four3, 'auditor', 'How is it going?')
        self.assertEqual(line3, pair.FOUR3_HUMAN_CONTEXT)
        self.assertIn('PAIR-FYI', line3)                  # how something can still be passed on, in version 3
        self.assertEqual(pair.human_context(four2, 'auditor', 'How is it going?'), pair.FOUR_HUMAN_CONTEXT)
        self.assertEqual(pair.human_context(four3, 'coder', 'PAIR-PAUSE dinner'), pair.FOUR3_PAUSE_CONTEXT)
        self.assertEqual(pair.human_context(folder_with(self, config('pair')), 'coder', 'How is it going?'),
                         pair.HUMAN_CONTEXT['coder'])


class Journal(Relay):
    """A version 3 journal driven directly, with a clock of the test's own."""

    def journal(self):
        policy = self.pair.four3('policy')
        self.clock = [1_800_000_000.0]
        journal = policy.Relay4(':memory:', {role: f'Agent {i}' for i, role in enumerate(policy.ROLES, 1)},
                                now=lambda: self.clock[0])
        self.addCleanup(journal.db.close)
        journal.setup({}, task='Build the loader.')
        for role in policy.ROLES:
            journal.agent_ready(role)
        self.events = iter(range(1, 10_000))
        return journal

    def turn(self, journal, role, text):
        message = journal.in_flight(role) or journal.next_message(role)
        if message:
            journal.mark(message['id'], 'typed')
            journal.mark(message['id'], 'started')
        return journal.turn_ended(f'e{next(self.events)}', role, 'relay', text, answering=message['id'] if message else None)

    def notes_to(self, journal, role):
        return [m['body'] for m in journal.rows("SELECT * FROM messages WHERE kind = 'lead' AND to_role = ?", (role,))]


class Answers(Journal):
    """The two smaller defects of the audit: an answer naming a question that does not exist reaches nobody, and a
    second answer never overwrites the saved one. (Four agents only: the pair keeps one question at a time, with no
    number and no saved answer.)"""

    def asked(self):
        journal = self.journal()
        self.turn(journal, 'orchestrator', 'PAIR-ASK\nShould the export include archived rows? MARK-Q')
        question = journal.questions()[0]
        return journal, question

    def answers(self, journal):
        return [m for m in journal.rows("SELECT * FROM messages WHERE kind = 'answer'")]

    def test_an_answer_to_a_question_that_does_not_exist_reaches_nobody(self):
        journal, question = self.asked()
        self.assertEqual(journal.human_answered('control:1', 'Yes. MARK-ANS', question=question['id'] + 99),
                         self.pair.four3('policy').NO_QUESTION)
        self.assertEqual(self.answers(journal), [])
        self.assertEqual(journal.one('SELECT state FROM questions WHERE id = ?', (question['id'],))['state'], 'open')

    def test_a_second_answer_reaches_the_asker_but_the_first_stays_saved(self):
        journal, question = self.asked()
        self.assertEqual(journal.human_answered('control:1', 'Yes. MARK-FIRST', question=question['id']), 'orchestrator')
        self.assertEqual(journal.human_answered('control:2', 'No. MARK-SECOND', question=question['id']), 'orchestrator')
        saved = journal.one('SELECT * FROM questions WHERE id = ?', (question['id'],))
        self.assertEqual((saved['state'], saved['answer']), ('answered', 'Yes. MARK-FIRST'))
        bodies = [m['body'] for m in self.answers(journal)]
        self.assertEqual(len(bodies), 2)
        self.assertIn('MARK-SECOND', bodies[1])

    def test_a_late_answer_to_a_question_the_agent_decided_meanwhile_still_goes(self):
        journal, question = self.asked()
        journal.db.execute("UPDATE questions SET state = 'expired' WHERE id = ?", (question['id'],))
        self.assertEqual(journal.human_answered('control:1', 'Yes. MARK-LATE', question=question['id']), 'orchestrator')
        saved = journal.one('SELECT * FROM questions WHERE id = ?', (question['id'],))
        self.assertEqual((saved['state'], saved['answer']), ('answered', 'Yes. MARK-LATE'))

    def test_the_runtime_says_the_answer_was_not_sent(self):
        directory = folder_with(self, config('four', 3))
        relay = self.pair.Relay.__new__(self.pair.Relay)
        relay.dir, relay.config = directory, json.loads((directory / 'config.json').read_text())
        said = []
        relay.say = lambda text, tone='', detail='', message='', for_you=False: said.append((text, tone))
        relay.status = {'mode': 'running'}
        route = self.pair.FourRoute3.__new__(self.pair.FourRoute3)
        route.relay, route.journal = relay, self.asked()[0]
        route.event_key = lambda: 'control:9'
        route.control('answer', {'text': 'Yes. MARK-ANS', 'question': 99})
        self.assertEqual(said, [('Your answer was not sent: the agents asked no question #99.', 'problem')])
        self.assertFalse((directory / 'conversation.md').exists())


class AnswerTheQuestionShown(Journal):
    """Review finding 6: the dialog keeps the number of the question it shows, through the control file to the
    journal. An answer to a question that expired while the dialog was open goes to that question's asker (late),
    never to another asker or the orchestrator; a number that names no question is refused, 0 included. Without a
    number (an older menu) the answer goes to the first open question, as before. (Four agents only: a pair's and
    a version 2 relay's only asker is the orchestrator, and their questions have no number.)"""

    def ask(self, journal, role, text):
        journal.db.execute("INSERT INTO questions (at, role, text, blocking, state) VALUES (?, ?, ?, 1, 'open')",
                           (self.clock[0], role, text))

    def two_askers(self):
        """The coder asks first, the auditor 20 minutes later; with the PC set to shut down, the coder's question
        expires (30 minutes) while the dialog shows it, and the auditor's stays open."""
        journal = self.journal()
        journal.tick({}, shutdown_on=True)
        self.ask(journal, 'coder', 'MARK-Q1 Which customer folder may I read?')
        self.clock[0] += 20 * 60
        self.ask(journal, 'auditor', 'MARK-Q2 Is staging ok?')
        shown = journal.status_view()['question']                        # what the dialog shows: the coder's
        self.assertEqual((shown['by'], shown['text'][:7]), ('coder', 'MARK-Q1'))
        self.clock[0] += 11 * 60
        journal.tick({}, shutdown_on=True)
        self.assertEqual([q['role'] for q in journal.questions()], ['auditor'])
        return journal, shown['id']

    def answers(self, journal):
        return [m for m in journal.rows("SELECT * FROM messages WHERE kind = 'answer'")]

    def answered(self, journal, role):
        return [m['body'] for m in self.answers(journal) if m['to_role'] == role]

    def test_an_answer_to_a_question_that_expired_meanwhile_reaches_its_asker_only(self):
        journal, shown = self.two_askers()
        self.assertEqual(journal.human_answered('control:1', 'The archive. MARK-ANS', question=shown), 'coder')
        self.assertEqual(self.answered(journal, 'auditor') + self.answered(journal, 'orchestrator'), [])
        self.assertIn('MARK-ANS', self.answered(journal, 'coder')[0])
        self.assertEqual(journal.questions()[0]['role'], 'auditor')       # the auditor's question is still open

    def test_question_zero_is_refused_and_differs_from_no_number(self):
        journal, _ = self.two_askers()
        policy = self.pair.four3('policy')
        self.assertEqual(journal.human_answered('control:1', 'Yes. MARK-ZERO', question=0), policy.NO_QUESTION)
        self.assertEqual(self.answers(journal), [])
        self.assertEqual(journal.human_answered('control:2', 'Yes. MARK-NONE'), 'auditor')   # no number: as before

    def test_a_number_that_is_no_number_is_refused_by_the_route(self):
        directory = folder_with(self, config('four', 3))
        relay = self.pair.Relay.__new__(self.pair.Relay)
        relay.dir, relay.config = directory, json.loads((directory / 'config.json').read_text())
        said = []
        relay.say = lambda text, tone='', detail='', message='', for_you=False: said.append((text, tone))
        relay.status = {'mode': 'running'}
        route = self.pair.FourRoute3.__new__(self.pair.FourRoute3)
        route.relay, route.journal = relay, self.two_askers()[0]
        route.event_key = lambda: 'control:9'
        for bad in ('1', True, 1.0, [1]):
            route.control('answer', {'text': 'Yes. MARK-BAD', 'question': bad})
        self.assertEqual(self.answers(route.journal), [])
        self.assertEqual({tone for _, tone in said}, {'problem'})
        self.assertFalse((directory / 'conversation.md').exists())

    def control_files(self, directory):
        return [json.loads(path.read_text()) for path in sorted((directory / 'control').glob('*.json'))]

    def test_the_command_line_carries_the_number(self):
        directory = folder_with(self, config('four', 3))
        answer = directory.parent / 'answer.txt'
        answer.write_text('The archive.\n')
        env = {k: v for k, v in os.environ.items() if k not in ('TMUX', 'TMUX_PANE', 'DISPLAY', 'WAYLAND_DISPLAY')}
        for extra in (['--question', '7'], ['--question', '0'], []):
            result = subprocess.run([sys.executable, str(PAIR), 'control', str(directory), 'answer', '--text-file',
                                     str(answer), *extra], capture_output=True, text=True, timeout=60, env=env)
            self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(self.control_files(directory), [{'command': 'answer', 'text': 'The archive.', 'question': 7},
                                                         {'command': 'answer', 'text': 'The archive.', 'question': 0},
                                                         {'command': 'answer', 'text': 'The archive.'}])
        refused = subprocess.run([sys.executable, str(PAIR), 'control', str(directory), 'pause', '--question', '7'],
                                 capture_output=True, text=True, timeout=60, env=env)
        self.assertNotEqual(refused.returncode, 0)
        self.assertEqual(len(self.control_files(directory)), 3)

    def test_the_relay_controls_send_the_number_of_the_question_they_show(self):
        status = {'mode': 'running', 'rules': 2, 'question': {'text': 'MARK-Q1 Which folder?', 'by': 'coder', 'id': 7}}
        directory = folder_with(self, config('four', 3), status=status)
        replies = iter(['answer', 'The archive.'])
        self.pair.dialog = lambda *args: next(replies)
        self.pair.run_listbox = lambda *args: False     # the zenity path, whose replies are scripted above
        asked = []

        def label(*args, **kwargs):     # the one thing the box asks tmux: which workspace the relay is in
            asked.append(args)
            return types.SimpleNamespace(stdout='Workspace 3\n')
        self.pair.tmux = label
        self.pair.controls('%1', directory)
        self.assertEqual([args[-1] for args in asked], ['#{@workspace_label}'])
        self.assertEqual(self.control_files(directory), [{'command': 'answer', 'text': 'The archive.', 'question': 7}])

    # Review round 2, finding 6: through the command line into a running relay (the conformance suite's runtime).
    def running(self, shape, protocol=None):
        if str(CONFORMANCE) not in sys.path:
            sys.path.insert(0, str(CONFORMANCE))
        import conformance_engines as engines
        import conformance_format as fmt
        engine = engines.LegacyRuntime(shape)
        scenario = fmt.Scenario(name='answer_number', shape=shape, title='', events=(), expected=(), protocol=protocol)
        self.assertTrue(engine.start(scenario))
        engine.pump()
        engine.answer_briefs()
        engine.pump()
        db = getattr(engine.journal, 'db', None)
        if db is not None:
            self.addCleanup(db.close)
        return engine

    def settle(self, engine):
        engine.relay.control()                  # the control files the relay finds, as in its loop
        for _ in range(3):
            engine.clock.advance(30)
            engine.pump()
        return [d for d in engine.obs.deliveries if 'MARK-NUMBERED' in d.text]

    def by_command(self, engine, number):
        answer = engine.relay.dir.parent / 'answer.txt'
        answer.write_text('The archive. MARK-NUMBERED\n')
        env = {k: v for k, v in os.environ.items() if k not in ('TMUX', 'TMUX_PANE', 'DISPLAY', 'WAYLAND_DISPLAY')}
        result = subprocess.run([sys.executable, str(PAIR), 'control', str(engine.relay.dir), 'answer', '--text-file',
                                 str(answer), f'--question={number}'], capture_output=True, text=True, timeout=60, env=env)
        return result, self.control_files(engine.relay.dir), self.settle(engine)

    def by_file(self, engine, number):
        """A control file that names a number anyway (an older or another writer): the relay refuses it too."""
        control = engine.relay.dir / 'control'
        control.mkdir(exist_ok=True)
        (control / '1.json').write_text(json.dumps({'command': 'answer', 'text': 'The archive. MARK-NUMBERED',
                                                    'question': number}))
        typed = self.settle(engine)
        said = [line['text'] for line in engine.obs.strip if 'not sent' in line['text']]
        return typed, said

    def test_a_number_for_a_relay_whose_questions_have_none_is_refused(self):
        for shape, protocol in (('pair', None), ('four', 2)):
            with self.subTest(shape=shape, protocol=protocol):
                engine = self.running(shape, protocol)
                result, written, typed = self.by_command(engine, 1)
                self.assertNotEqual(result.returncode, 0)
                self.assertIn('no numbers', result.stderr)
                self.assertEqual((written, typed), ([], []))
                typed, said = self.by_file(engine, 1)
                self.assertEqual(typed, [])
                self.assertEqual(len(said), 1)

    def test_a_number_beyond_the_journals_integers_is_refused(self):
        engine = self.running('four', 3)
        for number in (2 ** 63, -2 ** 63 - 1):
            result, written, typed = self.by_command(engine, number)
            self.assertNotEqual(result.returncode, 0)
            self.assertEqual((written, typed), ([], []))
        typed, said = self.by_file(engine, 2 ** 63)            # no OverflowError in the relay
        self.assertEqual(typed, [])
        self.assertEqual(len(said), 1)
        result, written, typed = self.by_command(engine, 2 ** 63 - 1)   # the largest: written, then no such question
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(typed, [])


ACTIVATION = ('The relay is ready. Continue the task already agreed in this conversation. Send work under its relay '
              'header. If you have no task yet, reply PAIR-NOTHING and wait for the human.')


class OptionalTask(Journal):
    """Four agents may start without a task. After the last READY the orchestrator hears exactly once that the relay
    is ready; nothing else changes."""

    def blank(self):
        policy = self.pair.four3('policy')
        self.clock = [1_800_000_000.0]
        journal = policy.Relay4(':memory:', {role: f'Agent {i}' for i, role in enumerate(policy.ROLES, 1)},
                                now=lambda: self.clock[0])
        self.addCleanup(journal.db.close)
        journal.setup({}, task='', event_id='setup')
        self.events = iter(range(1, 10_000))
        return journal, policy

    def to_top(self, journal):
        return [(m['sender'], m['kind'], m['body']) for m in journal.rows("SELECT * FROM messages WHERE to_role = 'orchestrator'")]

    def test_the_last_ready_sends_one_activation_and_nothing_more(self):
        journal, policy = self.blank()
        for role in policy.ROLES[:-1]:
            self.assertEqual(journal.agent_ready(role), 'ready')
        self.assertEqual(self.to_top(journal), [])
        journal.agent_ready(policy.ROLES[-1])
        self.assertEqual(self.to_top(journal), [('relay', 'info', ACTIVATION)])
        for role in policy.ROLES:                                  # duplicate READY, a re-brief, a restart
            journal.agent_ready(role, event_id=f'again-{role}')
        journal.resume('resume-1')
        self.assertEqual(len(self.to_top(journal)), 1)
        self.assertEqual(journal.rows("SELECT * FROM requests WHERE kind = 'task'"), [])   # no invented task

    def test_the_orchestrator_may_say_nothing_or_start_work(self):
        journal, policy = self.blank()
        for role in policy.ROLES:
            journal.agent_ready(role)
        self.assertEqual([o['what'] for o in self.turn(journal, 'orchestrator', 'PAIR-NOTHING')], ['quiet'])
        outcomes = self.turn(journal, 'orchestrator', 'PAIR-REQUEST researcher\nLook up the dataset sizes. MARK-R')
        self.assertIn('sent', [o['what'] for o in outcomes])
        self.assertIn('MARK-R', journal.rows("SELECT * FROM messages WHERE to_role = 'researcher'")[-1]['body'])

    def test_a_human_message_before_the_last_ready_stays_private(self):
        journal, policy = self.blank()
        for role in policy.ROLES[:-1]:
            journal.agent_ready(role)
        journal.turn_ended('e-human', 'orchestrator', 'you', 'Sure, here is my plan. MARK-PRIVATE')
        journal.agent_ready(policy.ROLES[-1])
        bodies = [m['body'] for m in journal.rows('SELECT * FROM messages')]
        self.assertFalse([b for b in bodies if 'MARK-PRIVATE' in b])
        self.assertEqual(self.to_top(journal), [('relay', 'info', ACTIVATION)])

    def test_a_relay_with_a_task_starts_as_before(self):
        journal = self.journal()                                   # setup with a task
        self.assertEqual([k for _, k, _ in self.to_top(journal)], ['task'])

    def test_the_strip_says_what_happens_after_the_last_ready(self):
        for task, words in (('Build the loader.', 'the task goes to the orchestrator.'),
                            ('', 'the orchestrator hears that the relay is ready (no task was given).')):
            made = config('four', 3, task=task)
            relay = self.pair.Relay.__new__(self.pair.Relay)
            relay.dir, relay.config, relay.revived, relay.status = folder_with(self, made), made, False, {}
            said = []
            relay.say = lambda text, tone='', detail='', message='', for_you=False: said.append(text)
            route = self.pair.FourRoute3.__new__(self.pair.FourRoute3)
            route.relay, route.controls_problem, route.begun = relay, '', (lambda: False)
            route.introduce()
            self.assertTrue(said[-1].endswith(words), said[-1])

    def test_four_agents_join_without_a_task(self):
        pair, made, options = self.pair, [], {}
        panes = {'orchestrator': '%1', 'researcher': '%2', 'auditor': '%3', 'coder': '%4'}
        info = {pane: {'pane_id': pane, '@name': f'Agent {i}', '@pair_dir': '', 'window_id': '@1', 'session_id': '$1',
                       'pane_current_path': str(scratch(self)), 'pane_current_command': 'claude'}
                for i, pane in enumerate(panes.values(), 1)}

        def tmux(*args, check=True, **kwargs):
            made.append(args)
            out = '%9' if args[0] == 'split-window' else ''
            return type('Done', (), {'stdout': out, 'stderr': '', 'returncode': 0})()
        pair.tmux, pair.pane_info = tmux, lambda pane: info[pane]
        pair.window_panes = lambda window: list(info.values())
        pair.option = lambda target, name, value: options.setdefault(target, {}).update({name: value})
        directory = pair.join_four_locked(panes, '   ')
        saved = json.loads((Path(directory) / 'config.json').read_text())
        self.assertEqual((saved['shape'], saved['protocol'], saved['task']), ('four', 3, ''))
        self.assertFalse((Path(directory) / 'conversation.md').exists())        # no task to record
        self.assertIn('the relay tells you', saved['setup']['orchestrator'])
        self.assertNotIn('The task comes', saved['setup']['orchestrator'])


CONFORMANCE = HERE.parent / 'conformance'


def run_case(test, **fields):
    """One scenario through the real runtime, as the conformance suite drives it (its adapter, its format); returns
    the problems its expected checks find."""
    if str(CONFORMANCE) not in sys.path:
        sys.path.insert(0, str(CONFORMANCE))
    import conformance_engines as engines
    import conformance_format as fmt
    scenario = fmt.Scenario(**fields)
    obs = engines.LegacyRuntime(scenario.shape).run(scenario)
    return [problem for check in scenario.expected for problem in check.check(obs)], obs


class DoneInAReplyToTheHuman(Journal):
    """The human asks the four's orchestrator to end the relay, and its reply ends with PAIR-DONE: the version 3 relay
    ignored it because the turn was the human's. The pair acts on it; the four now does too, and a relay word it does
    not act on in such a reply is said, once."""

    def test_the_top_ends_the_relay_from_a_reply_to_the_human_in_both_shapes(self):
        if str(CONFORMANCE) not in sys.path:
            sys.path.insert(0, str(CONFORMANCE))
        from conformance_format import Human, Life, NeverGot, Reply
        cases = {
            'pair': (Reply('orchestrator', 'Create alpha.txt MARK-1', label='ask'),
                     Reply('coder', 'Created alpha.txt MARK-2', label='report'),
                     Human('orchestrator', 'End the relay, I am rebooting. MARK-ASKED',
                           reply='Ending it now. MARK-PRIVATE\n\nPAIR-DONE', label='human')),
            'four': (Reply('orchestrator', 'PAIR-REQUEST researcher\nLook up the sizes. MARK-R', label='ask'),
                     Reply('researcher', 'PAIR-REPLY\nSizes: 3 GB. MARK-RR', label='answered'),
                     Human('orchestrator', 'End the relay, I am rebooting. MARK-ASKED',
                           reply='Ending it now. MARK-PRIVATE\n---\nPAIR-DONE\nThanks, all: we stop for a reboot. MARK-CLOSE',
                           label='human'))}
        for shape, events in cases.items():
            with self.subTest(shape=shape):
                problems, obs = run_case(self, name=f'{shape}_done_to_the_human', shape=shape, title='', events=events,
                                         expected=(Life('stopped'), NeverGot(('MARK-ASKED', 'MARK-PRIVATE'))))
                self.assertEqual(problems, [])

    def test_the_top_ends_the_relay_once_and_its_private_words_stay_private(self):
        journal = self.journal()
        self.turn(journal, 'orchestrator', 'PAIR-NOTHING')                # the task, answered with nothing
        reply = 'Ending it now. MARK-PRIVATE\n---\nPAIR-DONE\nThanks, all: we stop for a reboot. MARK-CLOSE'
        outcomes = journal.turn_ended('e-human', 'orchestrator', 'you', reply)
        self.assertEqual([o['what'] for o in outcomes], ['private', 'done'])
        self.assertEqual((journal.get('life'), journal.get('end_reason')), ('stopped', 'done'))
        self.assertIn('MARK-CLOSE', journal.notes()[-1]['text'])
        self.assertFalse([m for m in journal.rows('SELECT * FROM messages') if 'MARK-PRIVATE' in m['body']])
        again = journal.turn_ended('e-human', 'orchestrator', 'you', reply)   # the same event read again
        self.assertEqual(again, [{'what': 'ignored', 'why': self.pair.four3('policy').DUPLICATE}])

    def test_open_work_is_confirmed_first_as_in_a_relay_turn(self):
        journal = self.journal()
        self.turn(journal, 'orchestrator', 'PAIR-REQUEST researcher\nLook up the sizes. MARK-R')
        outcomes = journal.turn_ended('e-human', 'orchestrator', 'you', 'Stopping.\n---\nPAIR-DONE\nWe stop here.')
        self.assertEqual([o['what'] for o in outcomes], ['private', 'held'])
        self.assertEqual(journal.get('life'), 'running')
        self.assertEqual([m['kind'] for m in journal.rows("SELECT * FROM messages WHERE to_role = 'orchestrator'")][-1],
                         'confirm-done')

    def test_a_word_not_acted_on_gets_one_note(self):
        journal = self.journal()
        self.turn(journal, 'orchestrator', 'PAIR-HANDOFF\nPlan: the coder exports the table. MARK-PLAN')
        self.turn(journal, 'auditor', 'PAIR-REQUEST coder\nExport the table. MARK-REQ')
        notes = lambda: [m['body'] for m in journal.rows("SELECT * FROM messages WHERE to_role = 'coder' AND kind = 'info'")]
        outcomes = journal.turn_ended('e-1', 'coder', 'you', 'It runs. MARK-PRIVATE\n---\nPAIR-DONE\n---\nPAIR-WAIT 20m')
        self.assertEqual([o['what'] for o in outcomes], ['private', 'told'])
        self.assertEqual(journal.get('life'), 'running')                    # the coder cannot end the relay
        self.assertEqual(len(notes()), 1)
        self.assertIn('PAIR-DONE', notes()[0])
        self.assertIn('PAIR-WAIT', notes()[0])
        self.assertNotIn('MARK-PRIVATE', notes()[0])
        journal.turn_ended('e-2', 'coder', 'you', 'Just chatting.\n---\nPAIR-NOTE\nFor you only.')
        journal.turn_ended('e-3', 'coder', 'you', 'Nothing for the team.\n---\nPAIR-NOTHING')
        self.assertEqual(len(notes()), 1)                                   # a note for the human, or nothing: no note


class ReferenceFolder(Relay):
    """Round 2, D3: a new four-agent relay names, and writes where missing, the reference files in the memory folder
    (~/ai-memory/relay-controls/v3/four), saved in its config; a relay started before keeps the folder its brief named;
    a file the owner changed is never rewritten; a reference that could not be written is said."""

    def fresh(self, controls=None):
        """The relay loaded with AGENT_PAIR_CONTROLS unset (the default folders) or set."""
        if controls is None:
            os.environ.pop('AGENT_PAIR_CONTROLS', None)
        else:
            os.environ['AGENT_PAIR_CONTROLS'] = str(controls)
        self.pair = relay_loader.load(PAIR, 'agent_pair_fixes_controls')
        # A scratch home's relay-controls stands for the legacy folder: the staged home's own is the suite's.
        return self.pair

    def route(self, made):
        relay = self.pair.Relay.__new__(self.pair.Relay)
        relay.dir, relay.config = folder_with(self, made), made
        said = []
        relay.say = lambda text, tone='', detail='', message='', for_you=False: said.append((text, tone, detail))
        relay.revived, relay.status = False, {}
        route = self.pair.FourRoute3.__new__(self.pair.FourRoute3)
        route.relay = relay
        route.journal = self.pair.four3('policy').Relay4(':memory:')
        self.addCleanup(route.journal.db.close)
        return route, said

    def test_a_new_relay_names_the_memory_folder_and_keeps_it(self):
        pair = self.fresh()
        self.assertEqual(pair.NEW_CONTROLS, HOME / 'ai-memory/relay-controls/v3/four')
        made = dict(config('four', 3), controls=str(pair.NEW_CONTROLS))
        self.assertIn(f'{pair.NEW_CONTROLS}/auditor/2-your-words.md', pair.setup_text(made, 'auditor'))
        route, _ = self.route(made)
        self.assertIn(f'{pair.NEW_CONTROLS}/coder', route.relay_note('remind', 'coder'))

    def test_a_relay_started_before_keeps_the_folder_its_brief_named(self):
        pair = self.fresh()
        old = pair.four3('controls').CONTROLS     # the version 3 module's folder (loaded once per process)
        brief = pair.setup_text(config('four', 3), 'auditor')
        self.assertIn(f'{old}/auditor/2-your-words.md', brief)
        self.assertNotIn(str(pair.NEW_CONTROLS), brief)

    def test_a_configured_folder_is_honoured_for_new_relays(self):
        folder = scratch(self) / 'my-controls'
        self.assertEqual(self.fresh(folder).NEW_CONTROLS, folder)

    def test_missing_files_are_written_and_a_changed_one_is_kept(self):
        self.fresh()
        folder = scratch(self) / 'ai-memory/relay-controls/v3/four'
        (folder / 'coder').mkdir(parents=True)
        (folder / 'README.md').write_text('My own notes.\n')
        route, said = self.route(dict(config('four', 3), controls=str(folder)))
        self.assertEqual(route.write_controls(), '')
        self.assertEqual((folder / 'README.md').read_text(), 'My own notes.\n')      # never rewritten
        self.assertTrue((folder / 'coder/2-your-words.md').is_file())

    def test_a_reference_that_cannot_be_written_is_said(self):
        self.fresh()
        blocked = scratch(self) / 'not-a-folder'
        blocked.write_text('a file where the folder should be')
        route, said = self.route(dict(config('four', 3), controls=str(blocked)))
        route.controls_problem = route.write_controls()
        self.assertIn('missing for the orchestrator', route.controls_problem)
        route.begun = lambda: True
        route.introduce()
        self.assertIn(("The agents' reference files are missing", 'problem', route.controls_problem), said)

    def test_join_four_saves_the_folder(self):
        pair = self.fresh()
        panes = {'orchestrator': '%1', 'researcher': '%2', 'auditor': '%3', 'coder': '%4'}
        info = {pane: {'pane_id': pane, '@name': f'Agent {i}', '@pair_dir': '', 'window_id': '@1', 'session_id': '$1',
                       'pane_current_path': str(scratch(self)), 'pane_current_command': 'claude'}
                for i, pane in enumerate(panes.values(), 1)}
        pair.tmux = lambda *args, check=True, **kwargs: type('Done', (), {
            'stdout': '%9' if args[0] == 'split-window' else '', 'stderr': '', 'returncode': 0})()
        pair.pane_info, pair.window_panes = (lambda pane: info[pane]), (lambda window: list(info.values()))
        pair.option = lambda target, name, value: None
        saved = json.loads((Path(pair.join_four_locked(panes, 'A task.')) / 'config.json').read_text())
        self.assertEqual(saved['controls'], str(pair.NEW_CONTROLS))
        self.assertIn(f"{pair.NEW_CONTROLS}/orchestrator/2-your-words.md", saved['setup']['orchestrator'])


class SmallTexts(Relay):
    """Small texts and UI: the note about another agent in a member's pane fits each shape; the relay log and
    conversation tabs are named."""

    def foreign(self, made):
        directory = folder_with(self, made)
        (directory / 'foreign-coder-4242.json').write_text(json.dumps({'pid': 4242, 'role': 'coder', 'command': 'claude'}))
        relay = self.pair.Relay.__new__(self.pair.Relay)
        relay.dir, relay.config, relay.members, relay.lead = directory, made, tuple(made['order']), 'orchestrator'
        relay.status, relay.queue = {}, {role: [] for role in made['order']}
        said, told = [], []
        relay.say = lambda text, tone='', detail='', message='', for_you=False: said.append(detail)
        self.pair.notify = lambda title, body='': told.append(body)
        relay.foreign_check()
        return relay.queue['orchestrator'][0]['text'], said[0], told[0]

    def test_the_foreign_agent_note_fits_each_shape(self):
        note, strip, told = self.foreign(config('pair'))
        self.assertIn('Agents in a pair never start other agents; if work needs another agent, the human starts and '
                      'pairs it.)', note)                                     # the pair's words, unchanged
        self.assertIn('the pair keeps talking', strip)
        note, strip, told = self.foreign(config('four', 3))
        self.assertIn('Agents in a relay never start other agents; if work needs another agent, the human starts it.)', note)
        self.assertNotIn('pair', note + strip + told)

    def name_tab(self, existing):
        calls = []

        def tmux(*args, check=True, **kwargs):
            calls.append(args)
            return type('Done', (), {'stdout': existing, 'stderr': '', 'returncode': 0})()
        self.pair.tmux = tmux
        self.pair.option = lambda target, name, value: calls.append(('option', target, name, value))
        directory = folder_with(self, dict(config('four', 3), number=2))
        os.environ['TMUX_PANE'] = '%7'
        self.addCleanup(os.environ.pop, 'TMUX_PANE', None)
        self.pair.name_tab(directory, 'log')
        self.pair.name_tab(directory, 'conversation')
        return [call for call in calls if call[0] == 'option']

    def test_the_log_and_conversation_tabs_are_named(self):
        self.assertEqual(self.name_tab(''), [('option', '%7', '@name', 'Relay 2 · Relay log'),
                                             ('option', '%7', '@name', 'Relay 2 · Conversation')])

    def test_an_agents_own_pane_keeps_its_name(self):
        self.assertEqual(self.name_tab('Agent 3\n'), [])


class UnrelatedTurn(Journal):
    """Audit finding 1, narrow form (round 2, D3): a turn that demonstrably answers something else does not settle a
    message in flight; where its receipt is uncertain the message is kept, never typed again, and someone is told."""

    def asked(self):
        journal = self.journal()
        self.turn(journal, 'orchestrator', 'PAIR-HANDOFF\nPlan: the coder exports the table. MARK-PLAN')
        self.turn(journal, 'auditor', 'PAIR-REQUEST coder\nExport the table. MARK-REQ')
        message = journal.next_message('coder')
        journal.mark(message['id'], 'typed')
        journal.mark(message['id'], 'started')
        return journal, message

    def state(self, journal, message):
        return journal.message(message['id'])['state']

    def test_a_held_reply_taken_by_guess_does_not_settle_the_message(self):
        journal, message = self.asked()
        outcomes = journal.turn_ended('e-1', 'coder', 'relay', 'PAIR-REPLY #999\nDone.', answering=message['id'], sure=False)
        self.assertIn('held', [o['what'] for o in outcomes])
        self.assertEqual(self.state(journal, message), 'held')                     # kept, and never typed again
        told = self.notes_to(journal, 'auditor')
        self.assertEqual(len(told), 1)
        self.assertIn(f"#{message['id']}", told[0])

    def test_a_valid_reply_taken_by_guess_settles_nothing(self):
        """A plain reply, or PAIR-NOTHING, from a turn no delivery is known to have started is no evidence about the
        message in flight: it is kept for reconciliation, not marked answered."""
        for text in ('Exported the table. MARK-DONE', 'PAIR-NOTHING'):
            with self.subTest(text=text):
                journal, message = self.asked()
                outcomes = journal.turn_ended('e-1', 'coder', 'relay', text, answering=message['id'], sure=False)
                self.assertEqual(self.state(journal, message), 'held')
                self.assertIn('unsure', [o['what'] for o in outcomes])
                self.assertEqual(len(self.notes_to(journal, 'auditor')), 1)

    def test_a_guessed_reply_that_names_the_request_settles_it(self):
        journal, message = self.asked()
        journal.turn_ended('e-1', 'coder', 'relay', f"PAIR-REPLY #{message['request']}\nExported the table.",
                           answering=message['id'], sure=False)
        self.assertEqual(self.state(journal, message), 'done')

    def test_a_reply_naming_the_request_does_not_settle_a_check_in_about_it(self):
        """Review round 2, finding 4: a check-in has its own number and carries the request's. When the coder finishes
        #N on its own while a check-in about #N is in flight, its PAIR-REPLY #N closes the work, and the check-in,
        which nothing shows it read, stays uncertain."""
        journal, work = self.asked()
        journal.db.execute("UPDATE messages SET state = 'done' WHERE id = ?", (work['id'],))   # taken earlier
        probe = journal.note_to('coder', 'probe', 'Is #%d moving? MARK-PROBE' % work['id'], what='check-in',
                                request=work['id'])
        journal.mark(probe, 'typed')                                         # typed; its turn start never seen
        outcomes = journal.turn_ended('e-1', 'coder', 'relay', f"PAIR-REPLY #{work['id']}\nExported the table. MARK-DONE",
                                      answering=probe, sure=False)
        self.assertEqual(journal.one('SELECT state FROM requests WHERE id = ?', (work['id'],))['state'], 'answered')
        self.assertEqual(journal.message(probe)['state'], 'held')            # not marked received
        self.assertIn('unsure', [o['what'] for o in outcomes])

    def test_an_unrelated_automatic_nothing_settles_nothing(self):
        """Through the route: a turn the agent's own notice started, with no delivery behind it, ends with PAIR-NOTHING
        while a message is still in flight. It is not that message's answer."""
        journal, message = self.asked()
        route = self.pair.FourRoute3.__new__(self.pair.FourRoute3)
        relay = self.pair.Relay.__new__(self.pair.Relay)
        relay.event_id, relay.status, relay.dir = 'e-auto', {'waits': {}, 'mode': 'running'}, scratch(self)
        relay.mixed, relay.members = set(), ('orchestrator', 'researcher', 'auditor', 'coder')
        relay.say = lambda *args, **kwargs: None
        route.relay, route.journal = relay, journal
        route.sync = lambda: None
        route.turn_ended('coder', 'relay', 'PAIR-NOTHING', answering=None)
        self.assertNotEqual(self.state(journal, message), 'done')

    def test_a_message_whose_turn_the_human_took_over_is_kept_and_its_lead_told(self):
        journal, message = self.asked()
        self.assertEqual(journal.receipt_unsure(message['id'], 'e-2', 'stopped on an error, and the human took over'),
                         'told the auditor')
        self.assertEqual(self.state(journal, message), 'held')
        self.assertIsNone(journal.in_flight('coder'))                                # mail behind it can flow
        told = self.notes_to(journal, 'auditor')
        self.assertIn('stopped on an error, and the human took over', told[0])
        self.assertNotIn('MARK-REQ', told[0])        # named by its number, not quoted


class NotTypedTwice(Relay):
    """Round 3 review, finding 4: a delivery whose turn start was lost is kept for reconciliation and never typed
    again, across Resume and across a reopen; the orchestrator's too, the activation of a relay without a task too."""

    def test_an_orchestrator_message_that_starts_no_turn_is_typed_once_across_resume(self):
        if str(CONFORMANCE) not in sys.path:
            sys.path.insert(0, str(CONFORMANCE))
        import conformance_engines as engines
        import conformance_format as fmt
        engine = engines.LegacyRuntime('four')
        scenario = fmt.Scenario(name='typed_once', shape='four', title='', events=(), expected=())
        self.assertTrue(engine.start(scenario))
        engine.pump()
        engine.answer_briefs()
        for label, event in (('plan', fmt.Reply('orchestrator', 'PAIR-HANDOFF\nPlan: the coder exports it. MARK-PLAN')),
                             ('gone', fmt.Behave('orchestrator', 'unreachable')),
                             ('ask', fmt.Reply('auditor', 'PAIR-REQUEST orchestrator\nWhich table? MARK-Q')),
                             ('wait', fmt.Tick(2))):
            engine.label = label
            engine.apply(event)
            engine.pump()
        relay = engine.relay
        self.assertEqual(relay.status['mode'], 'paused')                       # the human is asked to look
        engine.label = 'resume'
        relay.apply_control('resume', {})
        engine.modes['orchestrator'] = 'takes'
        for _ in range(4):
            engine.clock.advance(30)
            engine.pump()
        typed = [d for d in engine.obs.deliveries if d.to == 'orchestrator' and 'MARK-Q' in d.text]
        self.assertEqual(len(typed), 1)                                        # one typing attempt, none on Resume
        question = engine.journal.rows("SELECT * FROM messages WHERE to_role = 'orchestrator' AND body LIKE '%MARK-Q%'")[0]
        self.assertEqual(question['state'], 'held')                            # kept, not settled
        engine.journal.db.close()

    def reconciled(self, task):
        policy = self.pair.four3('policy')
        journal = policy.Relay4(':memory:', {role: f'Agent {i}' for i, role in enumerate(policy.ROLES, 1)})
        self.addCleanup(journal.db.close)
        journal.setup({}, task=task)
        for role in policy.ROLES:
            journal.agent_ready(role)
        message = journal.next_message('orchestrator')
        journal.mark(message['id'], 'typed')                                   # typed; its turn start never seen
        relay = self.pair.Relay.__new__(self.pair.Relay)
        relay.members, said = ('orchestrator', 'researcher', 'auditor', 'coder'), []
        relay.say = lambda text, tone='', detail='', message='', for_you=False: said.append(text)
        route = self.pair.FourRoute3.__new__(self.pair.FourRoute3)
        route.relay, route.journal = relay, journal
        route.reconcile()
        return journal, message, said

    def test_a_reopened_relay_does_not_type_the_orchestrators_message_again(self):
        for task, kind in (('Build the loader.', 'task'), ('', 'info')):        # the task, or the activation
            with self.subTest(kind=kind):
                journal, message, said = self.reconciled(task)
                self.assertEqual(message['kind'], kind)
                self.assertEqual(journal.message(message['id'])['state'], 'held')
                self.assertIsNone(journal.next_message('orchestrator'))
                self.assertTrue(any('may not have arrived' in line for line in said))


class LeadNotes(Journal):
    """Round 2, D4: a notice to a lead holds facts and at most one excerpt of a part already delivered to that same
    lead about that same item; never words addressed to someone else."""

    def test_the_pairs_notices_about_the_coder_quote_nothing_it_wrote(self):
        """The pair (the other shape) already keeps to the rule: its notes to the orchestrator about a quiet, looping or
        stuck coder have no place for the coder's words."""
        import string
        pair = self.pair
        for text in (pair.TWICE_NOTE, pair.SKIP_NOTE, pair.CLEARED_NOTE, pair.LOOP_NOTE, pair.QUIET_NOTE, pair.TRIVIAL_NOTE,
                     pair.STUCK_NOTE['orchestrator'], pair.ENDED_NOTE['orchestrator']):
            fields = {name for _, name, _, _ in string.Formatter().parse(text) if name}
            self.assertLessEqual(fields, {'round', 'count', 'minutes', 'what'}, text)

    def test_the_loop_warning_quotes_neither_side(self):
        policy = self.pair.four3('policy')
        self.assertEqual(policy.NOTES['loop'].format(a='auditor', b='coder', count=2),
                         'The auditor and the coder have exchanged 2 near-identical messages. The next one is held. Tell '
                         'them what to do next.')

    def test_an_undelivered_part_from_another_agent_is_named_not_quoted(self):
        journal = self.journal()
        self.turn(journal, 'orchestrator', 'PAIR-HANDOFF\nPlan: the coder exports the table. MARK-PLAN')
        self.turn(journal, 'auditor', 'PAIR-REQUEST coder\nExport the table. MARK-REQ')
        self.turn(journal, 'coder', 'Exported the table. MARK-CODER')
        reply = journal.rows("SELECT * FROM messages WHERE sender = 'coder' AND to_role = 'auditor'")[-1]
        journal.mark(reply['id'], 'typed')
        journal.delivery_unsure(reply['id'])
        told = self.notes_to(journal, 'orchestrator')
        self.assertEqual(len(told), 1)
        self.assertNotIn('MARK-CODER', told[0])                   # the coder wrote it to the auditor, not to the top
        self.assertIn(f"#{reply['id']}, from the coder", told[0])

    def test_an_undelivered_message_is_named_never_quoted_even_to_its_writer(self):
        journal = self.journal()
        self.turn(journal, 'orchestrator', 'PAIR-HANDOFF\nPlan: the coder exports the table. MARK-PLAN')
        plan = journal.rows("SELECT * FROM messages WHERE sender = 'orchestrator' AND to_role = 'auditor'")[-1]
        journal.mark(plan['id'], 'typed')
        journal.delivery_unsure(plan['id'])
        told = self.notes_to(journal, 'orchestrator')
        self.assertEqual(len(told), 1)
        self.assertNotIn('MARK-PLAN', told[0])
        self.assertIn(f"#{plan['id']}, from the orchestrator", told[0])

    def test_a_relay_notice_that_carries_a_question_for_the_human_is_not_quoted_to_the_lead(self):
        """The away notice repeats the asker's question for the human; when the coder misses it, the auditor hears
        only that a relay notice did not arrive (review of v3.0.2, finding 5)."""
        journal = self.journal()
        self.turn(journal, 'orchestrator', 'PAIR-HANDOFF\nPlan: the coder exports the table. MARK-PLAN')
        self.turn(journal, 'auditor', 'PAIR-REQUEST coder\nExport the table. MARK-REQ')
        journal.db.execute("INSERT INTO questions (at, role, text, blocking, state) VALUES (?, 'coder', ?, 1, 'open')",
                           (self.clock[0], 'MARK-QPRIVATE Which customer folder may I read?'))
        journal.tick({}, shutdown_on=True)                               # the PC is set to shut down from now
        self.clock[0] += 31 * 60
        journal.tick({}, shutdown_on=True)
        away = journal.rows("SELECT * FROM messages WHERE to_role = 'coder' AND kind = 'away'")[-1]
        self.assertIn('MARK-QPRIVATE', away['body'])                     # the coder's own question, to the coder
        journal.mark(away['id'], 'typed')
        journal.delivery_unsure(away['id'])
        heard = ' '.join(m['body'] for m in journal.rows("SELECT * FROM messages WHERE to_role = 'auditor'"))
        self.assertNotIn('MARK-QPRIVATE', heard)
        self.assertIn(f"#{away['id']}, from the relay", heard)


if __name__ == '__main__':
    unittest.main(verbosity=2)
