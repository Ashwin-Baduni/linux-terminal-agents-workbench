#!/usr/bin/env python3
"""The relay does not type over the person's draft (decision: the-relay-does-not-type-over-a-draft), in every shape:
mail waits for an empty box and says why; a paste the relay cannot confirm is held, never entered, never typed again,
across a restart too; the person's two ways out by hand; a combined submission and a second submission are told
apart and never taken for a receipt. Asserted throughout: no Enter after a doubtful paste, no second paste, no false
"sent", no screen content in the status or the log."""
import json
from pathlib import Path
import sys
import unittest

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
from runtime_harness import Team, stage_or_rerun  # noqa: E402

stage_or_rerun()
SHAPES = ('pair', 'three', 'four')
DRAFT = 'a made-up draft of mine'


def worker_of(team):
    return 'researcher' if team.shape == 'four' else team.roles[-1]   # whom the orchestrator may ask


def ready(test, shape):
    team = Team(test, shape)
    team.ready()
    return team, worker_of(team)


def request(team, worker, marker='MARK-A'):
    team.reply('orchestrator', f'PAIR-REQUEST {worker}\nCount the rows. {marker}')


def enters(team, role):
    return [key for to, key in team.transport.keys if to == role and key == 'Enter']


def pane(team, role):
    return team.relay.panes[role]


def never_shows_screen(test, team):
    text = (team.directory / 'status.json').read_text() + team.strip()
    test.assertNotIn(DRAFT, text)


class ALowNarrowPane(unittest.TestCase):
    def test_every_shape_types_the_ready_notice_in_a_low_narrow_pane(self):
        # With no task the orchestrator gets a short notice with two line breaks. Claude shows 8 rows of its box in a pane
        # of 26 rows; shown as typed, the notice scrolled out of it and was held.
        for shape in SHAPES:
            for size in ((38, 26), (27, 26)):
                with self.subTest(shape, size=size):
                    team = Team(self, shape, task='', size=size)
                    team.ready()
                    team.step(3)
                    self.assertIn('The relay is ready.', team.last('orchestrator'))
                    self.assertEqual([a['state'] for a in team.attempts('orchestrator') if a['state'] == 'held'], [])
                    self.assertEqual(len(enters(team, 'orchestrator')), 2)   # its brief and the notice


    def test_every_shape_types_a_long_message_to_a_codex_member_in_a_low_narrow_pane(self):
        # Some 700 characters are some 22 rows at 38 columns; Codex shows 15 of them at 26 rows and labels only above
        # 1,000, so the relay adds spaces up to that size.
        for shape in SHAPES:
            for size in ((38, 26), (27, 26)):
                with self.subTest(shape, size=size):
                    worker = {'pair': 'coder', 'three': 'coder', 'four': 'researcher'}[shape]
                    team = Team(self, shape, agents={worker: 'codex'}, size=size)
                    team.ready()
                    worker = worker_of(team)
                    request(team, worker, 'MARK-A ' + 'a made-up row to count, ' * 28)
                    team.step(3)
                    self.assertIn('MARK-A', team.last(worker) or '')
                    self.assertEqual([a['state'] for a in team.attempts(worker) if a['state'] == 'held'], [])
                    self.assertEqual(len(enters(team, worker)), 2)   # its brief and the request
                    team.take(worker)
                    self.assertNotIn(worker, [a['role'] for a in team.attempts() if a['state'] == 'typed'])


class ADraftInTheBox(unittest.TestCase):
    def test_mail_waits_for_an_empty_box_says_why_and_then_goes_once(self):
        for shape in SHAPES:
            with self.subTest(shape):
                team, worker = ready(self, shape)
                team.screen.type(pane(team, worker), DRAFT)
                before = (len(team.typed(worker)), len(enters(team, worker)))
                request(team, worker)
                team.later(30, steps=3)
                self.assertEqual((len(team.typed(worker)), len(enters(team, worker))), before)
                typing = team.status()['typing'][worker]
                self.assertEqual((typing['state'], typing['reason']), ('waiting', 'the input box is not empty'))
                self.assertTrue(typing['bound'].startswith('mail:'))
                self.assertIn(f"Clear or send the {worker}'s input", team.strip())   # said once, after 20 s
                self.assertEqual(team.strip().count(f"Clear or send the {worker}'s input"), 1)
                never_shows_screen(self, team)
                team.screen.pane(pane(team, worker))['shown'] = ''
                team.step(2)
                self.assertIn('MARK-A', team.last(worker))
                self.assertEqual(len(team.typed(worker)), before[0] + 1)
                self.assertNotIn(worker, team.status().get('typing') or {})

    def test_a_brief_waits_too_and_its_reason_shows_with_no_mail_counted(self):
        team = Team(self, 'three')
        team.screen.type(pane(team, 'coder'), DRAFT)
        team.step(2)
        status = team.status()
        self.assertNotIn('coder', status.get('mail_waiting') or {})       # briefs are not counted as mail
        self.assertEqual(status['typing']['coder']['state'], 'waiting')
        self.assertIsNone(team.last('coder'))

    def test_input_waiting_to_be_applied_vetoes_a_write(self):
        team, worker = ready(self, 'pair')
        self.assertEqual(team.relay.write_veto(worker), '')
        (team.directory / 'control').mkdir(exist_ok=True)
        click = team.directory / 'control' / 'zz-pause.json'
        click.write_text(json.dumps({'command': 'pause'}))
        self.assertEqual(team.relay.write_veto(worker), 'a click of yours came in')
        click.unlink()
        team.pair.write_event(team.directory, worker, {'hook_event_name': 'UserPromptSubmit', 'prompt': 'x'})
        self.assertEqual(team.relay.write_veto(worker), f'the {worker} did something meanwhile')
        self.assertEqual(team.relay.write_veto('orchestrator'), '')


def doubt(team, worker):
    """The worker's screen shows a wrong line count after the relay's paste: the guard cannot confirm it."""
    state = team.screen.pane(pane(team, worker))

    def at(_, count):
        if state['shown'].startswith('[Pasted text #'):
            state['shown'] = state['shown'].replace(' lines]', '0 lines]')
    team.screen.on_read = at


class AHeldPaste(unittest.TestCase):
    def held(self, shape):
        team, worker = ready(self, shape)
        doubt(team, worker)
        pasted, entered = len(team.typed(worker)), len(enters(team, worker))
        request(team, worker)
        self.assertEqual(len(team.typed(worker)), pasted + 1)
        self.assertEqual(len(enters(team, worker)), entered)
        return team, worker, pasted + 1, entered

    def test_held_never_entered_never_typed_again_no_timeout_and_the_person_is_told(self):
        for shape in SHAPES:
            with self.subTest(shape):
                team, worker, pasted, entered = self.held(shape)
                team.screen.on_read = None
                team.later(120, steps=4)
                self.assertEqual((len(team.typed(worker)), len(enters(team, worker))), (pasted, entered))
                attempt = team.attempts(worker)[-1]
                self.assertEqual(attempt['state'], 'held')
                self.assertIn(f"Check the {worker}'s input. The relay did not press Enter and won't paste again.",
                              team.strip())
                self.assertNotIn(f'→ {worker.title()} ·', (team.directory / 'conversation.md').read_text())
                typing = team.status()['typing'][worker]
                self.assertEqual((typing['state'], typing['bound']), ('held', f"held:{attempt['delivery']}"))
                self.assertEqual(team.status()['typing_counts'].get('held'), 1)
                # a restart of the relay keeps the hold: nothing is typed again
                team.close()
                team.open()
                team.later(60, steps=3)
                self.assertEqual((len(team.typed(worker)), enters(team, worker)), (pasted, []))
                self.assertEqual(team.attempts(worker)[-1]['state'], 'held')

    def test_the_person_sending_the_held_paste_is_its_receipt(self):
        team, worker, _, _ = self.held('pair')
        team.screen.on_read = None
        team.take(worker)                                       # the person pressed Enter on it
        team.screen.pane(pane(team, worker))['shown'] = ''
        team.reply(worker, f"PAIR-REPLY #{team.item('MARK-A').number}\nForty.")
        self.assertEqual(team.attempts(worker)[-1]['state'], 'answered')   # settled by its own turn
        self.assertNotIn(worker, team.status().get('typing') or {})

    def test_i_discarded_the_paste_is_ordinary_uncertainty_never_a_retry(self):
        for shape in SHAPES:
            with self.subTest(shape):
                team, worker, pasted, entered = self.held(shape)
                team.screen.on_read = None
                bound = team.status()['typing'][worker]['bound']
                team.relay.event_id = 'control:discarded.json'
                team.relay.apply_control('discarded', {'command': 'discarded', 'role': worker, 'bound': bound})
                team.later(60, steps=3)
                self.assertEqual(team.attempts(worker)[-1]['state'], 'uncertain')
                self.assertEqual((len(team.typed(worker)), len(enters(team, worker))), (pasted, entered))
                self.assertIn('will not paste it again', team.strip())

    def test_a_click_bound_to_other_work_does_nothing(self):
        team, worker, pasted, _ = self.held('pair')
        team.relay.event_id = 'control:discarded.json'
        team.relay.apply_control('discarded', {'command': 'discarded', 'role': worker, 'bound': 'held:999'})
        self.assertEqual(team.attempts(worker)[-1]['state'], 'held')
        self.assertIn('work that has changed', team.strip())

    def test_the_person_submitting_their_words_with_the_paste_is_no_receipt(self):
        for shape in SHAPES:
            with self.subTest(shape):
                team, worker, _, _ = self.held(shape)
                text = team.attempts(worker)[-1]['text']
                escalations = sum(1 for m in team.state.messages.values() if m.kind == 'escalation')
                team.take(worker, DRAFT + ' ' + text)
                attempt = team.attempts(worker)[-1]
                self.assertEqual(attempt['state'], 'combined')
                self.assertEqual(team.state.deliveries[attempt['delivery']].state, 'uncertain')
                self.assertIn('Your message and a relay delivery were submitted together.', team.strip())
                self.assertEqual(sum(1 for m in team.state.messages.values() if m.kind == 'escalation'), escalations)


class PasteOnce(unittest.TestCase):
    def test_paste_once_pastes_once_and_never_presses_enter(self):
        for shape in SHAPES:
            with self.subTest(shape):
                team, worker = ready(self, shape)
                team.screen.type(pane(team, worker), DRAFT)
                request(team, worker)
                team.step()
                bound = team.status()['typing'][worker]['bound']
                pasted, entered = len(team.typed(worker)), len(enters(team, worker))
                team.relay.event_id = 'control:paste-once.json'
                team.relay.apply_control('paste-once', {'command': 'paste-once', 'role': worker, 'bound': bound})
                team.later(120, steps=3)
                self.assertEqual((len(team.typed(worker)), len(enters(team, worker))), (pasted + 1, entered))
                self.assertEqual(team.attempts(worker)[-1]['state'], 'held')
                self.assertIn('Press Enter there yourself', team.strip())
                # used once: the same click again is bound to work that changed
                team.relay.event_id = 'control:paste-once-2.json'
                team.relay.apply_control('paste-once', {'command': 'paste-once', 'role': worker, 'bound': bound})
                self.assertEqual(len(team.typed(worker)), pasted + 1)

    def test_paste_once_does_nothing_while_paused(self):
        team, worker = ready(self, 'pair')
        team.screen.type(pane(team, worker), DRAFT)
        request(team, worker)
        bound = team.status()['typing'][worker]['bound']
        team.relay.event_id = 'control:pause.json'
        team.relay.apply_control('pause', {})
        pasted = len(team.typed(worker))
        team.relay.event_id = 'control:paste-once.json'
        team.relay.apply_control('paste-once', {'command': 'paste-once', 'role': worker, 'bound': bound})
        self.assertEqual(len(team.typed(worker)), pasted)


class ChipNumbers(unittest.TestCase):
    def test_the_mark_rises_numbers_may_skip_and_a_number_not_above_it_holds(self):
        team, worker = ready(self, 'pair')
        state = team.screen.pane(pane(team, worker))
        marks = team.status()['chip_marks']
        self.assertEqual(marks.get(state['instance']), state['chips'])
        state['chips'] += 3                       # the person pasted three times in between
        request(team, worker)
        self.assertEqual(team.status()['chip_marks'][state['instance']], state['chips'])
        self.assertEqual(team.attempts(worker)[-1]['state'], 'typed')
        team.take(worker)
        state['shown'] = ''
        team.reply(worker, f"PAIR-REPLY #{team.item('MARK-A').number}\nForty.")
        team.take('orchestrator')
        state['chips'] -= 5                       # a counter that ran backwards inside the same process
        request(team, worker, 'MARK-B')
        found = team.attempts(worker)[-1]
        self.assertIn('MARK-B', found['text'])
        self.assertEqual(found['state'], 'held')

    def test_a_new_client_process_may_start_again_from_one(self):
        team, worker = ready(self, 'pair')
        team.screen.restart(pane(team, worker))
        request(team, worker)
        self.assertEqual(team.attempts(worker)[-1]['state'], 'typed')


class SecondSubmission(unittest.TestCase):
    def test_a_second_claude_submission_under_the_open_prompt_id_is_the_persons_addition_once(self):
        team, worker = ready(self, 'pair')
        request(team, worker)
        team.take(worker, prompt_id='p-7')
        delivery = team.attempts(worker)[-1]['delivery']
        team.hook(worker, 'UserPromptSubmit', prompt='and also check the totals', prompt_id='p-7')
        team.step()
        team.hook(worker, 'UserPromptSubmit', prompt='and also check the totals', prompt_id='p-7')   # resent
        team.step()
        self.assertEqual(team.route.rec['turns'][worker]['origin'], 'you')
        self.assertEqual(team.strip().count(f"You added to the {worker}'s turn."), 1)
        team.reply(worker, 'PAIR-REPLY #1\nForty.', prompt_id='p-7')
        self.assertNotEqual(team.state.deliveries[delivery].state, 'settled')

    def test_a_task_notification_under_the_open_prompt_id_is_not_an_addition(self):
        team, worker = ready(self, 'pair')
        request(team, worker)
        team.take(worker, prompt_id='p-8')
        for n in range(11):
            team.hook(worker, 'UserPromptSubmit', prompt=f'<task-notification>\n<task-id>t{n}</task-id>\n'
                      '<status>completed</status>\n</task-notification>', prompt_id='p-8')
            team.step()
        self.assertEqual(team.route.rec['turns'][worker]['origin'], 'relay')
        self.assertNotIn('You added', team.strip())


class NoFalseReceipt(unittest.TestCase):
    def test_an_equal_count_substitution_is_entered_but_its_turn_settles_nothing(self):
        """The guard's stated limit, and why it is safe: the person's own paste of the same size, entered by the
        relay, starts a turn whose words are not the delivery's, so it is no receipt."""
        team, worker = ready(self, 'pair')
        request(team, worker)
        delivery = team.attempts(worker)[-1]['delivery']
        team.take(worker, '\n'.join(f'my own made-up line {n}' for n in range(8)))
        self.assertNotEqual(team.state.deliveries[delivery].state, 'started')


if __name__ == '__main__':
    unittest.main(verbosity=2)
