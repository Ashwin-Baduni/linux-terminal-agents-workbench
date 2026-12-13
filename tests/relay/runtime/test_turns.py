#!/usr/bin/env python3
"""The version 4 runtime's turns, for both shapes: whose turn it is, what a turn end may settle, and the relay's own
timers (amendment items 1 and 5).

The human's message always starts their turn, even inside a relay turn: the relay delivery is interrupted, never
settled by the human's turn, and raised again by number after it. A turn end whose start was never seen is private
and settles nothing. A turn that ends unseen (Esc on Claude) is closed by the stall watch, and only the protocol's
ladder speaks after it: one note for an agent that holds work, none for one that holds nothing. Compaction, retries,
cancellation at dispatch, mail that waited for a busy agent, and a DONE with an unread reply, as the runtime binds
them to panes.

Run: python3 tests/relay/runtime/test_turns.py (a staged home is made for it), in seconds."""
import unittest

import runtime_harness as h

h.stage_or_rerun()

SHAPES = ('pair', 'four')
WORKER = {'pair': 'coder', 'four': 'researcher'}


class Turns(unittest.TestCase):
    def setUp(self):
        self.pair = h.load()

    def team(self, shape, **kwargs):
        team = h.Team(self, shape, pair=self.pair, **kwargs)
        team.pair.codex_server = self.refuse
        return team

    @staticmethod
    def refuse():
        raise ConnectionRefusedError(111, 'no Codex server in a test')

    def working(self, shape, marker='MARK-REQ'):
        """A relay of the shape with a request to the worker typed and its relay turn running."""
        team = self.team(shape)
        team.ready()
        team.step()
        team.take('orchestrator')
        worker = WORKER[shape]
        team.reply('orchestrator', f'PAIR-REQUEST {worker}\nCount the rows. {marker}')
        team.step()
        team.take(worker)
        return team, worker

    def test_the_humans_message_inside_a_relay_turn_starts_their_turn_and_settles_nothing(self):
        for shape in SHAPES:
            with self.subTest(shape):
                team, worker = self.working(shape)
                number = team.item('MARK-REQ').number
                team.take(worker, text='Which folder did you use?')
                self.assertEqual(team.route.rec['turns'][worker]['origin'], 'you')
                self.assertEqual(team.attempts(worker)[-1]['state'], 'interrupted')
                team.reply(worker, 'The December folder. 40 rows. MARK-PRIVATE')
                self.assertEqual(team.item('MARK-REQ').state, 'open')
                self.assertFalse(any('MARK-PRIVATE' in t for t in team.typed()))
                team.later(61, steps=2)
                raised = [t for t in team.new(worker) if f'#{number}' in t and 'still yours' in t]
                self.assertEqual(len(raised), 1, team.typed(worker)[-1])

    def test_a_turn_end_whose_start_was_never_seen_is_private(self):
        for shape in SHAPES:
            with self.subTest(shape):
                team = self.team(shape)
                team.ready()
                team.step()
                team.take('orchestrator')
                worker = WORKER[shape]
                team.reply('orchestrator', f'PAIR-REQUEST {worker}\nCount the rows. MARK-REQ')
                team.step()
                team.reply(worker, 'Forty rows. MARK-UNSEEN')   # no prompt event came for this turn
                self.assertEqual(team.item('MARK-REQ').state, 'open')
                self.assertFalse(any('MARK-UNSEEN' in t for t in team.typed()))
                self.assertIn('whose start the relay did not see', team.strip())

    def test_a_turn_that_ends_unseen_gets_one_note_and_none_with_an_empty_inbox(self):
        for shape in SHAPES:
            with self.subTest(shape, holds='work'):
                team, worker = self.working(shape)
                team.new()
                for _ in range(40):          # 20 minutes in half minutes, the screen still
                    team.later(30)
                notes = team.new(worker)
                self.assertNotIn(worker, team.route.rec['turns'])
                self.assertEqual(len(notes), 2, notes)   # the ladder's two check-ins, and nothing else
                self.assertTrue(all('check-in on #' in t.split(']')[0] for t in notes), notes)
            with self.subTest(shape, holds='nothing'):
                team = self.team(shape)
                team.ready()
                team.step()
                team.take('orchestrator')
                team.reply('orchestrator', 'PAIR-NOTHING')
                team.take(worker, text='<task-notification>A background job finished.</task-notification>')
                team.new()
                for _ in range(20):
                    team.later(30)
                self.assertNotIn(worker, team.route.rec['turns'])
                self.assertEqual(team.new(worker), [])

    def test_a_compaction_mid_turn_brings_a_reminder_and_between_turns_the_brief(self):
        for shape in SHAPES:
            with self.subTest(shape):
                team, worker = self.working(shape)
                team.hook(worker, 'SessionStart', source='compact')
                team.hook(worker, 'SessionStart', source='compact')   # reported twice: one compaction
                team.step()
                team.reply(worker, f'PAIR-REPLY #{team.item("MARK-REQ").number}\nForty.')
                team.take('orchestrator')
                team.reply('orchestrator', f'PAIR-REQUEST {worker}\nAnd the columns. MARK-TWO')
                team.step()
                self.assertIn('Relay reminder', team.last(worker))
                team.take(worker)
                team.reply(worker, f'PAIR-REPLY #{team.item("MARK-TWO").number}\nSix.')
                team.hook(worker, 'SessionStart', source='compact')
                team.step(2)
                brief = team.last(worker)
                self.assertIn('compacted', brief)
                team.take(worker)
                team.reply(worker, 'READY')
                self.assertFalse(any(t.strip().endswith('READY') for t in team.typed('orchestrator')))

    def test_a_failed_relay_turn_is_tried_again_and_the_humans_message_takes_over(self):
        for shape in SHAPES:
            with self.subTest(shape):
                team, worker = self.working(shape)
                team.hook(worker, 'StopFailure', error='rate_limit')
                team.step()
                team.new()
                team.later(301, steps=2)
                retry = team.new(worker)
                self.assertEqual(len(retry), 1)
                self.assertIn('stopped on an error (rate_limit)', retry[0])
            with self.subTest(shape, human='takes over'):
                team, worker = self.working(shape)
                team.hook(worker, 'StopFailure', error='rate_limit')
                team.step()
                team.take(worker, text='Never mind, I will look myself.')
                team.reply(worker, 'Fine.')
                team.new()
                team.later(301, steps=2)
                self.assertFalse(any('stopped on an error' in t for t in team.new(worker)))

    def test_a_request_withdrawn_before_it_is_typed_is_never_typed(self):
        for shape in SHAPES:
            with self.subTest(shape):
                team = self.team(shape)
                team.ready()
                team.step()
                team.take('orchestrator')
                worker = WORKER[shape]
                team.busy.add(worker)
                team.reply('orchestrator', f'PAIR-REQUEST {worker}\nCount the rows. MARK-GONE')
                team.step()
                team.take('orchestrator', text='[relay] stand-in')   # a turn of its own to cancel in
                team.reply('orchestrator', f'PAIR-CANCEL #{team.item("MARK-GONE").number}')
                team.busy.clear()
                team.step(2)
                self.assertFalse(any('MARK-GONE' in t for t in team.typed(worker)))

    def test_mail_for_a_busy_agent_waits_and_arrives_once(self):
        for shape in SHAPES:
            with self.subTest(shape):
                team, worker = self.working(shape)
                team.busy.add('orchestrator')
                team.reply(worker, f'PAIR-REPLY #{team.item("MARK-REQ").number}\nForty rows. MARK-LATE')
                team.step(3)
                self.assertFalse(any('MARK-LATE' in t for t in team.typed('orchestrator')))
                team.busy.clear()
                team.step(2)
                self.assertEqual(sum('MARK-LATE' in t for t in team.typed('orchestrator')), 1)

    def test_done_with_an_unread_reply_asks_first_and_loses_nothing(self):
        for shape in SHAPES:
            with self.subTest(shape):
                team, worker = self.working(shape)
                team.busy.add('orchestrator')   # the reply waits: the orchestrator's screen shows a turn
                team.reply(worker, f'PAIR-REPLY #{team.item("MARK-REQ").number}\nForty rows. MARK-ANSWER')
                team.step()
                team.take('orchestrator', text='<task-notification>A background job finished.</task-notification>')
                team.reply('orchestrator', 'PAIR-DONE\nAll checked.')
                team.step()
                self.assertNotEqual(team.status()['mode'], 'stopped')
                team.busy.clear()
                team.step()
                self.assertIn('MARK-ANSWER', team.last('orchestrator'))
                team.take('orchestrator')
                team.reply('orchestrator', 'PAIR-DONE\nAll checked.')
                team.step()
                self.assertEqual((team.status()['mode'], team.state.end_reason), ('stopped', 'done'))

    def test_a_top_idle_on_its_task_is_checked_on_then_the_relay_stops_as_stuck(self):
        """The protocol's ladder for the task the top holds: two check-ins five minutes apart, then the human, and the
        relay stops (what a real user sees when the orchestrator says PAIR-NOTHING and waits)."""
        for shape in SHAPES:
            with self.subTest(shape):
                team = self.team(shape)
                team.ready()
                team.step()
                team.take('orchestrator')
                team.reply('orchestrator', 'PAIR-NOTHING')
                team.new()
                minutes = 0
                while team.status()['mode'] != 'stopped' and minutes < 60:
                    for _ in range(2):
                        team.later(30)
                    minutes += 1
                    for text in team.new('orchestrator'):
                        team.take('orchestrator', text=text)
                        team.reply('orchestrator', 'PAIR-NOTHING')
                self.assertEqual(team.state.end_reason, 'stuck')
                self.assertLessEqual(minutes, 25)
                self.assertIn('needs you', team.status()['reason'])

    def test_a_wait_covers_the_item_until_it_is_due(self):
        for shape in SHAPES:
            with self.subTest(shape):
                team, worker = self.working(shape)
                team.reply(worker, 'The import runs.\nPAIR-WAIT 40m')
                team.new()
                for _ in range(70):   # 35 minutes
                    team.later(30)
                self.assertEqual([t for t in team.new(worker) if 'Check-in' in t], [])
                for _ in range(12):
                    team.later(30)
                self.assertTrue(any('PAIR-WAIT is over' in t for t in team.new(worker)))


if __name__ == '__main__':
    unittest.main(verbosity=2)
