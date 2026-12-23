#!/usr/bin/env python3
"""Revision 4 of version 4's rules, for the pair, the three and the four (decision: rules-revision-4), and the
promise that relays under revisions 1 to 3 do not change.

  - the saved samples of revisions 1 to 3 (golden.py, recorded before revision 4 existed) come out byte for byte;
  - an ordinary question waits 15 minutes of running time: a pause stops its clock, a revive gives back at most a
    minute, a crash restart starts a new span; then it times out and its asker gets one notice, dropped if the
    question closes first and held back while the asker is on a blocking question's notice;
  - its asker settles it with PAIR-NOTE Q<n> alone on its line; near misses, another member's question, a blocking one,
    one already closed and one settled twice are refused; a turn the human started may settle, an unseen one may not;
  - an answer by number is checked as it applies; the answer box's expect='open' refuses a timed-out question;
  - the wait alarm on the human's task counts its holder's notes; its words name the notes;
  - a reply and a wait on the same item are held with the words that say how to fix it.
Run: tests/run.py protocol, or this file."""
import json
from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parent))
import protocol_harness as h  # noqa: E402

h.stage_or_rerun()
import golden  # noqa: E402
from wb_relay.protocol import Relay, ledger, questions, state_io  # noqa: E402
from wb_relay.protocol.types import RULES  # noqa: E402

SAVED = Path(__file__).resolve().parent / 'saved'
SHAPES = ('pair', 'three', 'four')


def worker_of(team):
    return team.topo.children(team.topo.top)[0]


def with_question(shape, rules=None, text='Should archived rows count as well?'):
    """The top gives its first child a request; the child asks an ordinary question and waits on the request. Returns
    (team, top, worker, request number); every turn has ended."""
    team = h.Team(shape, rules=rules)
    top, worker = team.topo.top, worker_of(team)
    team.got(top)
    team.say(top, f'PAIR-REQUEST {worker}\nRun the export. MARK-Q\n---\nPAIR-WAIT #1 240m')
    number = team.item('MARK-Q').number
    team.got(worker)
    team.say(worker, f'PAIR-ASK\n{text}\n---\nPAIR-WAIT #{number} 240m\nThe export runs.')
    return team, top, worker, number


def notices(team, role):
    return [m for m in team.state.messages.values() if m.to == role and m.question is not None]


def question(team, n=1):
    return team.state.questions[n]


def revived(team):
    relay = Relay.restore(json.loads(json.dumps(state_io.dump(team.relay.state))), team.relay.folder)
    team.relay, team.state = relay, relay.state
    return team


def repairs(team, role):
    return ' '.join(m.body for m in team.state.messages.values() if m.to == role and m.state == 'queued')


class OlderRevisions(unittest.TestCase):
    def test_the_saved_samples_of_revisions_1_to_6_come_out_byte_for_byte(self):
        for rules in (1, 2, 3, 4, 5, 6):   # each revision's three, recorded with the last code that wrote it
            for shape in SHAPES:
                with self.subTest(rules=rules, shape=shape):
                    path = SAVED / f'golden-r{rules}-{shape}.json'
                    now = json.dumps(golden.run(shape, rules), indent=1, ensure_ascii=False, sort_keys=True) + '\n'
                    self.assertEqual(now, path.read_text())

    def test_an_older_relay_has_no_clock_no_settlement_and_no_record_fields(self):
        for shape in SHAPES:
            team, top, worker, number = with_question(shape, rules=3)
            team.later(60, busy={})
            self.assertEqual(question(team).state, 'open', shape)
            self.assertEqual(notices(team, worker), [], shape)
            self.assertEqual(ledger.settleable(team.state, worker), [], shape)
            dumped = state_io.dump(team.state)
            self.assertNotIn('limit', json.dumps(dumped['questions']), shape)


class Clock(unittest.TestCase):
    """The 15 minutes of revisions 4 to 6; revision 7's ten are in test_revision7.py."""

    def test_a_new_relay_keeps_the_clock_through_a_save(self):
        self.assertGreaterEqual(RULES, 4)   # revision 5 keeps revision 4's clock (decision: rules-revision-5)
        for shape in SHAPES:
            team, top, worker, number = with_question(shape)
            self.assertEqual(team.state.rules, RULES)
            team.later(5, busy={})
            again = revived(team)
            self.assertEqual(question(again).limit, questions.LIMIT, shape)
            self.assertEqual(question(again).since, question(team).since, shape)

    def test_it_times_out_after_fifteen_minutes_with_one_notice_for_its_asker(self):
        for shape in SHAPES:
            team, top, worker, number = with_question(shape, rules=6)
            team.later(14, busy={})
            self.assertEqual(question(team).state, 'open', shape)
            out = team.later(1, busy={})
            self.assertEqual(question(team).state, 'expired', shape)
            self.assertEqual([(o.what, o.role, o.detail) for o in out if o.what == 'timed out'], [('timed out', worker, 'Q1')])
            self.assertEqual(len(notices(team, worker)), 1, shape)
            text = team.got(worker)
            self.assertIn('Q1 ("Should archived rows count as well?") had no answer after 15 minutes.', text)
            self.assertIn('PAIR-NOTE Q1', text)
            team.say(worker, 'PAIR-NOTHING')
            team.later(30, busy={})
            self.assertEqual(len(notices(team, worker)), 1, shape)       # told once
            self.assertEqual(team.got(worker), None, shape)

    def test_a_pause_stops_the_clock_and_a_resume_starts_it(self):
        for shape in SHAPES:
            team, top, worker, number = with_question(shape, rules=6)
            team.later(10, busy={})
            team.relay.pause('lunch', team.now, {})
            team.later(60, busy={})
            self.assertEqual(question(team).state, 'open', shape)
            team.relay.resume(team.now)
            team.later(4, busy={})
            self.assertEqual(question(team).state, 'open', shape)
            team.later(1, busy={})
            self.assertEqual(question(team).state, 'expired', shape)

    def test_a_revive_gives_back_at_most_a_minute_and_a_crash_restart_counts_from_its_checkpoint(self):
        for shape in SHAPES:
            for revive in (True, False):
                team, top, worker, number = with_question(shape, rules=6)
                for _ in range(5):
                    team.later(1, busy={})                   # a checkpoint each minute: the last at five
                team.later(0.5, busy={})
                team.now += 120                              # the process was down for two minutes
                again = revived(team)
                again.relay.reopened(again.now, revive)
                self.assertEqual(question(again).used, 300.0, (shape, revive))
                if revive:
                    self.assertIsNone(question(again).since)
                    again.relay.pause('closed', again.now, {})
                    again.relay.resume(again.now)
                self.assertEqual(question(again).since, again.now, (shape, revive))
                again.later(9.9, busy={})
                self.assertEqual(question(again).state, 'open', (shape, revive))
                again.later(0.2, busy={})
                self.assertEqual(question(again).state, 'expired', (shape, revive))

    def test_a_blocking_question_keeps_its_own_rules(self):
        team = h.Team('pair')
        team.got('orchestrator')
        team.say('orchestrator', 'PAIR-STUCK\nThe key is missing.')
        team.later(60, busy={})
        self.assertEqual((question(team).state, question(team).limit), ('open', None))


class Notice(unittest.TestCase):
    def test_a_notice_is_dropped_when_its_question_was_answered_or_settled_first(self):
        for shape in SHAPES:
            for close in ('answer', 'settle'):
                team, top, worker, number = with_question(shape)
                team.later(15, busy={})
                if close == 'answer':
                    team.relay.answer('Yes, count them.', team.now, question=1)
                else:
                    team.relay.turn_ended(worker, 'PAIR-NOTE Q1\nI counted them.', team.now, origin='auto')
                text = team.got(worker) or ''
                self.assertNotIn('had no answer', text, (shape, close))
                self.assertEqual([m.state for m in notices(team, worker)], ['dropped'], (shape, close))

    def test_a_late_answer_by_number_reaches_a_timed_out_question_but_not_the_answer_box(self):
        for shape in SHAPES:
            team, top, worker, number = with_question(shape)
            team.later(15, busy={})
            refused = team.relay.answer('Yes.', team.now, question=1, expect='open')
            self.assertEqual(refused[0].what, 'refused', shape)
            self.assertIn('timed out before your answer arrived', refused[0].detail)
            self.assertEqual(question(team).state, 'expired', shape)
            team.relay.answer('No send without a number.', team.now)   # an ordinary Send is never a late answer
            self.assertEqual(question(team).state, 'expired', shape)
            out = team.relay.answer('Yes, count them.', team.now, question=1)
            self.assertEqual(out[0].what, 'answer', shape)
            self.assertEqual(question(team).state, 'answered', shape)
            heads = [m.what for m in team.state.messages.values() if m.to == worker and m.kind == 'answer']
            self.assertIn('late answer to your question', heads)

    def test_a_settled_question_and_an_ended_relay_refuse_an_answer(self):
        team, top, worker, number = with_question('three')
        team.relay.turn_ended(worker, 'PAIR-NOTE Q1\nI counted them.', team.now, origin='auto')
        out = team.relay.answer('Yes.', team.now, question=1)
        self.assertEqual(out[0].what, 'refused')
        self.assertIn('its asker settled it', out[0].detail)


class Settlement(unittest.TestCase):
    def test_the_asker_settles_its_own_question_open_or_timed_out(self):
        for shape in SHAPES:
            for wait in (0, 15):
                team, top, worker, number = with_question(shape)
                team.later(wait, busy={})
                team.got(worker)
                out = team.say(worker, 'PAIR-NOTE Q1\nI counted them: the totals need them.')
                self.assertIn(('settled', worker, 'Q1'), [(o.what, o.role, o.detail) for o in out], (shape, wait))
                q = question(team)
                self.assertEqual((q.state, q.reason), ('settled', 'I counted them: the totals need them.'))
                self.assertIn(('Q1:settled', worker, f'Q1, settled by the {worker}: I counted them: the totals need '
                               'them.'), ledger.owed_notes(team.state))
                self.assertEqual(ledger.record(team.state)[0]['outcome'], 'settled by its asker')

    def test_near_misses_are_refused_and_prose_stays_a_note(self):
        for text in ('PAIR-NOTE Q 1\nDone.', 'PAIR-NOTE #1\nDone.', 'PAIR-NOTE Q1: done', 'PAIR-NOTE Q01\nDone.',
                     'PAIR-NOTE 1\nDone.'):
            team, top, worker, number = with_question('pair')
            team.got(worker)
            team.say(worker, text)
            self.assertEqual(question(team).state, 'open', text)
            self.assertIn('like PAIR-NOTE Q1', repairs(team, worker), text)
        for text in ('PAIR-NOTE: Q1 is the first quarter.', 'PAIR-NOTE\nQ1 is settled for me.'):
            team, top, worker, number = with_question('pair')
            team.got(worker)
            team.say(worker, text)
            self.assertEqual(question(team).state, 'open', text)
            self.assertNotIn('like PAIR-NOTE Q1', repairs(team, worker), text)

    def test_only_the_asker_settles_and_only_once(self):
        for shape in SHAPES:
            team, top, worker, number = with_question(shape)
            team.got(top)
            team.say(top, 'PAIR-NOTE Q1\nI decided for it.')
            self.assertEqual(question(team).state, 'open', shape)
            self.assertIn(f"Q1 is the {worker}'s question: only its asker settles it", repairs(team, top))
            team.got(worker)
            team.say(worker, 'PAIR-NOTE Q1\nOne.\n---\nPAIR-NOTE Q1\nTwo.')
            self.assertEqual(question(team).state, 'open', shape)
            self.assertIn('one settlement in a reply', repairs(team, worker))
            team.got(worker)
            team.say(worker, 'PAIR-NOTE Q7\nNo such.')
            self.assertIn('there is no question Q7', repairs(team, worker))

    def test_a_blocking_question_is_never_settled(self):
        team = h.Team('pair')
        team.got('orchestrator')
        team.say('orchestrator', 'PAIR-STUCK\nThe key is missing.')
        team.got('orchestrator')
        team.say('orchestrator', 'PAIR-NOTE Q1\nI found it myself.')
        self.assertEqual(question(team).state, 'open')
        self.assertIn('Q1 blocks the relay', repairs(team, 'orchestrator'))

    def test_a_turn_the_human_started_may_settle_an_unseen_one_may_not(self):
        for shape in SHAPES:
            team, top, worker, number = with_question(shape)
            team.relay.human_typed(worker, 'Count them. PRIVATE-MARK', team.now)
            out = team.relay.turn_ended(worker, 'Thanks.\nPAIR-NOTE Q1\nCounted, as the human said.', team.now,
                                        origin='you', settle=False)
            self.assertEqual(question(team).state, 'open', shape)
            self.assertFalse([o for o in out if o.what == 'held'], shape)
            team.relay.human_typed(worker, 'Count them. PRIVATE-MARK', team.now)
            team.relay.turn_ended(worker, 'Thanks.\nPAIR-NOTE Q1\nCounted, as the human said.', team.now, origin='you')
            self.assertEqual(question(team).state, 'settled', shape)
            mail = ' '.join(m.body for m in team.state.messages.values())
            saved = ' '.join(text for *_, text in team.state.notes)
            self.assertNotIn('PRIVATE-MARK', mail + saved, shape)


class Alarm(unittest.TestCase):
    def cycle(self, team, top, n, note):
        team.later(61, busy={})
        team.got(top)
        return team.say(top, (f'PAIR-NOTE\nStep {n} done.\n---\n' if note else '') + 'PAIR-WAIT #1 60m')

    def test_notes_on_the_human_task_keep_the_alarm_quiet_and_silence_raises_it_once(self):
        for shape in SHAPES:
            for rules, note in ((4, True), (4, False), (3, True)):
                team = h.Team(shape, rules=rules)
                top = team.topo.top
                team.got(top)
                team.say(top, 'PAIR-WAIT #1 60m')
                for n in range(4):
                    self.cycle(team, top, n, note)
                said = [text for _, _, kind, text in team.state.notes if kind == 'wait alarm']
                self.assertEqual(len(said), 0 if note and rules == 4 else 1, (shape, rules, note))
                if rules == 4 and not note:
                    self.assertIn('No new note from it has been saved for you', said[0])


class Conflict(unittest.TestCase):
    def test_a_reply_and_a_wait_on_one_item_are_held_with_the_fix(self):
        for shape in SHAPES:   # revision 4's words; revision 5's are in test_revision5.py
            team, top, worker, number = with_question(shape, rules=4)
            team.got(worker)
            out = team.say(worker, f'PAIR-REPLY #{number}\nDone: 40 rows.\n---\nPAIR-WAIT #{number} 20m')
            self.assertTrue(team.held(out), shape)
            text = repairs(team, worker)
            self.assertIn(f'PAIR-REPLY #{number} would close #{number}. PAIR-WAIT #{number} needs it open', text)
            self.assertIn('If finished, resend the reply without the wait.', text)
            self.assertEqual(team.state.items[number].state, 'open', shape)
            self.assertEqual([m for m in team.state.messages.values() if m.to == top and 'Done: 40 rows' in m.body], [])


if __name__ == '__main__':
    unittest.main(verbosity=2)
