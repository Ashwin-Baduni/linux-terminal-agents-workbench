#!/usr/bin/env python3
"""Mail that waits is shown (decision: mail-that-waits-is-shown), through the real version 4 runtime, in every shape:
the status record counts per member the mail from a member or the person that waits for it and says why, never its
text; a message counts once; mail typed whose turn has not started is counted apart; the count clears when the mail is
typed, taken up or withdrawn. What the agents read (`agent-pair status`) does not change.
Run: tests/run.py relay-runtime, or this file directly."""
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import runtime_harness as rh  # noqa: E402

rh.stage_or_rerun()

SHAPES = tuple(rh.ROLES)


class WaitingMail(unittest.TestCase):
    def working(self, shape):
        """The top has asked its last member for something, and that member has taken it."""
        team = rh.Team(self, shape)
        team.ready()
        team.take('orchestrator')
        worker = {'four': 'researcher'}.get(shape, team.roles[-1])
        team.reply('orchestrator', f'PAIR-REQUEST {worker}\nCount the rows. MARK-REQ')
        team.step()
        team.take(worker)
        return team, worker

    def agents_read_the_same(self, team, status):
        """agent-pair status is built from these two; the count must not reach them."""
        bare = {k: v for k, v in status.items() if k != 'mail_waiting'}
        self.assertEqual(team.route.status_notes(status), team.route.status_notes(bare))
        for role in team.roles:
            self.assertEqual(team.route.member_state(role, status), team.route.member_state(role, bare))

    def test_an_answer_behind_a_turn_the_person_started_is_counted_with_its_reason(self):
        """The timeline the count was made for: the person types to the top, the answer arrives meanwhile and waits."""
        for shape in SHAPES:
            with self.subTest(shape=shape):
                team, worker = self.working(shape)
                self.assertEqual(team.status().get('mail_waiting'), {})
                team.take('orchestrator', text='How is it going over there?')
                number = team.item('MARK-REQ').number
                team.reply(worker, f'PAIR-REPLY #{number}\nForty rows. MARK-ANS')
                team.later(103, steps=3)
                status = team.status()
                self.assertEqual(status['mail_waiting'], {'orchestrator': {
                    'queued': 1, 'paused': 0, 'attempted': 0, 'kinds': {'reply': 1}, 'why': 'your turn in progress'}})
                self.assertNotIn('MARK-ANS', str(status['mail_waiting']))
                self.agents_read_the_same(team, status)
                team.reply('orchestrator', 'Going well.')
                team.later(2, steps=2)
                self.assertTrue(any('MARK-ANS' in t for t in team.typed('orchestrator')))
                waiting = team.status()['mail_waiting']
                self.assertEqual(waiting['orchestrator']['queued'], 0)
                self.assertEqual(waiting['orchestrator']['attempted'], 1)     # typed, its turn not started yet
                team.take('orchestrator')
                team.step()
                self.assertEqual(team.status()['mail_waiting'], {})

    def test_a_batch_counts_each_message_once_and_clears_when_it_is_typed(self):
        for shape in SHAPES:
            with self.subTest(shape=shape):
                team, worker = self.working(shape)
                team.take('orchestrator', text='Wait for the count please.')
                number = team.item('MARK-REQ').number
                team.reply(worker, f'PAIR-FYI orchestrator #{number}\nHalfway. MARK-FYI')
                team.step()
                team.take(worker, text='Carry on.')
                team.reply(worker, f'PAIR-REPLY #{number}\nForty rows. MARK-ANS')
                for _ in range(3):
                    team.later(30, steps=2)
                    waiting = team.status()['mail_waiting']['orchestrator']
                    self.assertEqual((waiting['queued'], waiting['kinds']), (2, {'fyi': 1, 'reply': 1}))
                team.reply('orchestrator', 'Thanks.')
                team.later(2, steps=2)
                batch = [t for t in team.new('orchestrator') if 'MARK-ANS' in t]
                self.assertTrue(batch and 'MARK-FYI' in batch[0], team.typed('orchestrator')[-1:])
                self.assertEqual(team.status()['mail_waiting']['orchestrator']['attempted'], 2)
                team.take('orchestrator')
                team.step()
                self.assertEqual(team.status()['mail_waiting'], {})

    def test_withdrawn_work_and_the_relays_own_notes_are_not_counted(self):
        for shape in SHAPES:
            with self.subTest(shape=shape):
                team = rh.Team(self, shape)
                team.ready()
                team.take('orchestrator')
                worker = {'four': 'researcher'}.get(shape, team.roles[-1])
                team.take(worker, text='Look at the logs first.')     # the person keeps the worker busy
                team.reply('orchestrator', f'PAIR-REQUEST {worker}\nCount the rows. MARK-REQ')
                team.later(5, steps=2)
                self.assertEqual(team.status()['mail_waiting'][worker]['kinds'], {'request': 1})
                number = team.item('MARK-REQ').number
                team.take('orchestrator', text='Drop that one.')
                team.reply('orchestrator', f'PAIR-CANCEL #{number}')
                team.later(5, steps=2)
                kinds = (team.status()['mail_waiting'].get(worker) or {}).get('kinds') or {}
                self.assertNotIn('request', kinds)


if __name__ == '__main__':
    unittest.main(verbosity=2)
