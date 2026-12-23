#!/usr/bin/env python3
"""What a person reads about a version 4 relay: `agent-pair status` and the relay's own controls dialog show a version
4 pair without rounds (the phase words its rules give, as for four agents), and its answer box names the asker and
sends the question's number. A legacy pair keeps its rounds and its unnumbered answer.

In process, through the relay's own code from the staged home. Dispatch's version 4 rules are a stand-in here, with
recognisable words, so the test sees which text each view uses whatever runtime adapter the program has. The dialog
is a stand-in too: no window. Run: the selection suite (milliseconds)."""
import json
import os
from pathlib import Path
import shutil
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
QUESTION = {'id': 2, 'by': 'coder', 'text': 'Should archived rows count as well?', 'asked': 1797000000.0}


class StandInRules:
    """The CLI and menu half of a version 4 policy, with words a test can find."""
    NUMBERED_QUESTIONS = True

    @staticmethod
    def phase_words(status):
        return 'PHASE-WORDS'

    @staticmethod
    def member_state(role, status):
        return f'STATE-OF-{role}'

    @staticmethod
    def status_notes(status):
        return ['NOTE-LINE']

    @staticmethod
    def control_rows(status):
        question = status.get('question') or {}
        return [('answer', f"Answer the {question.get('by')}'s question")] if question.get('text') else []


class Views(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix='relay-views-'))
        self.addCleanup(shutil.rmtree, self.tmp, ignore_errors=True)
        saved = os.environ.get('AGENT_PAIR_STATE')
        os.environ['AGENT_PAIR_STATE'] = str(self.tmp / 'state')
        self.addCleanup(lambda: os.environ.pop('AGENT_PAIR_STATE') if saved is None else os.environ.update(AGENT_PAIR_STATE=saved))
        self.pair = relay_loader.load(PAIR, 'agent_pair_views')
        for shape in ('pair', 'four'):
            self.pair.POLICIES[(shape, 4)] = StandInRules

    def folder(self, shape, protocol, question=QUESTION):
        order = ['orchestrator', 'coder'] if shape == 'pair' else ['orchestrator', 'researcher', 'auditor', 'coder']
        config = {'id': f'relay-{shape}-{protocol}', 'shape': shape, 'order': order, 'folder': '/srv/project', 'joined': True,
                  'roles': {role: {'agent': 'claude', 'label': f'Claude · Agent {i}', 'name': f'Agent {i}'}
                            for i, role in enumerate(order, 1)}}
        if protocol is not None:
            config['protocol'] = protocol
        directory = self.tmp / config['id']
        directory.mkdir()
        (directory / 'config.json').write_text(json.dumps(config))
        status = {'mode': 'running', 'round': 3, 'question': question, **{f'{role}_ready': True for role in order}}
        (directory / 'status.json').write_text(json.dumps(status))
        return directory


class Status(Views):
    def test_a_version_4_pair_reads_without_rounds(self):
        text = self.pair.status_text(self.folder('pair', 4), 'coder')
        lines = text.split('\n')
        self.assertEqual(lines[:2], ['Agent pair relay-pair-4 in /srv/project; you are the coder.', 'Relay: running, PHASE-WORDS.'])
        self.assertEqual(lines[2:], ['Orchestrator: STATE-OF-orchestrator.', 'Coder (you): STATE-OF-coder.', 'NOTE-LINE'])
        self.assertNotIn('round', text)

    def test_a_legacy_pair_keeps_its_rounds(self):
        lines = self.pair.status_text(self.folder('pair', None)).split('\n')
        self.assertEqual(lines[1], 'Relay: running, round 3.')


class Border(Views):
    """The relay pane's border word: a version 4 pair at work is Active from its phase, as four agents are; it has no
    rounds to count."""
    ready = {'orchestrator_ready': True, 'coder_ready': True}

    def test_a_version_4_pair_at_work_is_active(self):
        status = {'mode': 'running', 'shape': 'pair', 'protocol': 4, 'phase': 'work', **self.ready}
        self.assertEqual(self.pair.relay_label(status)[0], 'Active')

    def test_a_version_4_pair_setting_up_is_not(self):
        status = {'mode': 'running', 'shape': 'pair', 'protocol': 4, 'phase': 'setup', **self.ready}
        self.assertEqual(self.pair.relay_label(status)[0], 'Ready')

    def test_a_legacy_pair_still_counts_rounds(self):
        self.assertEqual(self.pair.relay_label({'mode': 'running', 'round': 2, **self.ready})[0], 'Active')
        self.assertEqual(self.pair.relay_label({'mode': 'running', 'round': 0, **self.ready})[0], 'Ready')


class ControlsDialog(Views):
    def controls(self, directory, choose='answer', answer='Yes, count them.'):
        shown, answers = [], [choose, answer]
        self.pair.dialog = lambda *args: (shown.append(args), answers.pop(0))[1]
        self.pair.run_listbox = lambda *args: False     # the zenity path: these tests read its arguments
        self.pair.controls('%1', directory)
        sent = [json.loads(p.read_text()) for p in sorted((directory / 'control').glob('*.json'))]
        return shown, sent

    @staticmethod
    def option(args, name):
        return next(a for a in args if a.startswith(f'--{name}='))

    def test_a_version_4_relay_shows_its_phase_and_names_the_question(self):
        for shape in ('pair', 'four'):
            with self.subTest(shape=shape):
                shown, sent = self.controls(self.folder(shape, 4))
                label = self.pair.PALETTE.plain(self.option(shown[0], 'text'))
                self.assertIn('· PHASE-WORDS', label)
                self.assertNotIn('round', label)
                self.assertIn("Answer the coder's question", shown[0])                 # the rules' own row
                self.assertEqual(self.option(shown[1], 'title'), '--title=The coder asks')
                self.assertEqual(sent, [{'command': 'answer', 'text': 'Yes, count them.', 'question': 2}])

    def test_a_legacy_pair_keeps_its_round_and_its_unnumbered_answer(self):
        shown, sent = self.controls(self.folder('pair', None, question={'text': 'Which GPU?'}))
        self.assertIn('· round 3', self.pair.PALETTE.plain(self.option(shown[0], 'text')))
        self.assertEqual(self.option(shown[1], 'title'), '--title=The orchestrator asks')
        self.assertEqual(sent, [{'command': 'answer', 'text': 'Yes, count them.'}])


class WholeQuestion(Views):
    """agent-pair's own answer box shows the whole question, never cut; without the own dialog a long question is read
    whole first, or no answer is collected (decision: plain-and-true-views)."""
    QUESTION = 'Context. ' * 300 + '\nLAST LINE: keep the archived rows?'

    def answer(self, listbox=False, read_code=0):
        calls = {'listbox': [], 'run': [], 'dialog': []}
        pickers = self.pair
        saved = (pickers.run_listbox, pickers.run, pickers.dialog)
        pickers.run_listbox = lambda path, spec: (calls['listbox'].append(spec), 'Keep them' if listbox else False)[1]
        pickers.run = lambda args, **kw: (calls['run'].append((args, kw.get('input'))),
                                          type('Done', (), {'returncode': read_code, 'stdout': ''})())[1]
        pickers.dialog = lambda *args: (calls['dialog'].append(args), 'Keep them')[1]
        try:
            return pickers.answer_box('The auditor asks', self.QUESTION), calls
        finally:
            pickers.run_listbox, pickers.run, pickers.dialog = saved

    def test_the_own_dialog_gets_the_whole_question(self):
        os.environ.setdefault('WORKSPACE_LISTBOX', str(Path(__file__)))   # any file: the stand-in never runs it
        answer, calls = self.answer(listbox=True)
        self.assertEqual(answer, 'Keep them')
        self.assertEqual(calls['listbox'][0]['question'], self.QUESTION)
        self.assertEqual(calls['dialog'], [])

    def test_without_it_a_long_question_is_read_whole_first(self):
        answer, calls = self.answer()
        self.assertIn('--text-info', calls['run'][0][0])
        self.assertEqual(calls['run'][0][1], self.QUESTION)
        self.assertNotIn('LAST LINE', ' '.join(calls['dialog'][0]))
        self.assertEqual(answer, 'Keep them')

    def test_no_answer_is_collected_when_it_was_not_shown(self):
        answer, calls = self.answer(read_code=1)
        self.assertIsNone(answer)
        self.assertEqual(calls['dialog'], [])

    def test_a_short_question_stays_in_the_label(self):
        pickers = self.pair
        saved = (pickers.run_listbox, pickers.dialog)
        shown = []
        pickers.run_listbox = lambda path, spec: False
        pickers.dialog = lambda *args: (shown.append(args), 'Yes')[1]
        try:
            self.assertEqual(pickers.answer_box('The coder asks', 'Which GPU?'), 'Yes')
        finally:
            pickers.run_listbox, pickers.dialog = saved
        self.assertIn('Which GPU?', next(a for a in shown[0] if a.startswith('--text=')))


class AnswerBoxOrigin(Views):
    def test_the_box_names_the_workspace_before_the_relay(self):
        pickers = self.pair
        config = {'number': 2, 'relay_pane': '%9', 'folder': '/tmp/project'}
        shown = type('Done', (), {'stdout': 'Workspace 3\n'})()
        with mock.patch.object(pickers.system, 'tmux', lambda *a, **k: shown):
            _, under = pickers.box_about(Path('/tmp/relay'), config, {'by': 'coder', 'text': 'Which?'})
        self.assertEqual(pickers.PALETTE.plain(under).split('\n')[0], 'Workspace 3 · Relay 2')


class ResumeAndAnswer(Views):
    """Resume is offered only where there is something to resume (the status's resumable), Answer only while a question
    is open and never after the relay ended; skip is refused for a relay whose rules have no reports to skip."""

    def rows(self, shape, status):
        directory = self.tmp / f'relay-{shape}-4'
        if not directory.exists():
            directory = self.folder(shape, 4)
        (directory / 'status.json').write_text(json.dumps(status))
        shown = []
        self.pair.dialog = lambda *args: (shown.append(args), None)[1]     # Cancel: nothing is sent
        self.pair.controls('%1', directory)
        return ' '.join(str(arg) for arg in shown[0])

    def test_the_controls_offer_resume_and_answer_by_the_relays_state(self):
        for shape in ('pair', 'four'):
            with self.subTest(shape=shape):
                waiting = self.rows(shape, {'mode': 'waiting', 'reason': 'needs you', 'resumable': False,
                                            'question': QUESTION})
                self.assertNotIn('Resume the relay', waiting)
                self.assertIn("Answer the coder's question", waiting)
                paused = self.rows(shape, {'mode': 'paused', 'resumable': True, 'question': None})
                self.assertIn('Resume the relay', paused)
                ended = self.rows(shape, {'mode': 'stopped', 'resumable': False, 'question': QUESTION})
                self.assertNotIn('Resume the relay', ended)
                self.assertNotIn('Answer the', ended)

    def skip(self, directory, *words):
        saved = sys.argv
        sys.argv = ['agent-pair', *words]
        self.addCleanup(setattr, sys, 'argv', saved)
        import contextlib
        import io
        err = io.StringIO()
        with contextlib.redirect_stderr(err):
            code = self.pair.main()
        return code, err.getvalue(), sorted((directory / 'control').glob('*.json'))

    def test_skip_is_refused_for_a_relay_with_no_reports_to_skip(self):
        for shape in ('pair', 'four'):
            directory = self.folder(shape, 4)
            for words in (('skip', str(directory)), ('control', str(directory), 'skip')):
                with self.subTest((shape, words)):
                    code, said, queued = self.skip(directory, *words)
                    self.assertEqual((code, queued), (1, []))
                    self.assertIn('no reports to skip', said)

    def test_skip_still_reaches_a_pair_under_the_older_rules(self):
        directory = self.folder('pair', None)
        code, said, queued = self.skip(directory, 'skip', str(directory))
        self.assertEqual((code, len(queued)), (0, 1), said)


class PartnerDialog(Views):
    """Where the dialog that starts a partner for one running agent says it opens: a version 4 pair always splits a
    pane of its own beside the running agent; a legacy pair may use an idle shell, as its words have always said."""

    def where(self, word):
        saved = os.environ.get('AGENT_PAIR_PROTOCOL')
        os.environ['AGENT_PAIR_PROTOCOL'] = word
        self.addCleanup(lambda: os.environ.pop('AGENT_PAIR_PROTOCOL') if saved is None
                        else os.environ.update(AGENT_PAIR_PROTOCOL=saved))
        shown = []
        self.pair.dialog = lambda *args: shown.append(args)        # Cancel: nothing is started
        self.assertIsNone(self.pair.partner_dialog('coder', 'codex'))
        return self.pair.PALETTE.plain(next(a for a in shown[0] if a.startswith('--text=')))

    def test_a_version_4_pair_opens_beside_the_running_agent(self):
        text = self.where('4')
        self.assertTrue(text.endswith('The new coder opens beside the running agent.'), text)
        self.assertNotIn('idle shell', text)

    def test_a_legacy_pair_keeps_its_words(self):
        text = self.where('legacy')
        self.assertTrue(text.endswith('The new coder opens in an idle shell pane in this window, or beside the running '
                                      'agent.'), text)


if __name__ == '__main__':
    unittest.main(verbosity=2)
