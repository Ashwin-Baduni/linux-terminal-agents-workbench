#!/usr/bin/env python3
"""Revision 10 at the runtime boundary, with a fake clock, transport and home, in every shape."""
import sys
import unittest
from unittest.mock import patch

import runtime_harness as h

h.stage_or_rerun()
from wb_relay import selection  # noqa: E402
from wb_relay.runtime import strip  # noqa: E402

SHAPES = ('pair', 'three', 'four')


class Recorded(unittest.TestCase):
    def running(self, shape):
        team = h.Team(self, shape, rules=selection.V4_RULES)
        team.ready()
        team.take(team.roles[0])
        return team

    def test_wait_alarm_reaches_notes_once(self):
        for shape in SHAPES:
            with self.subTest(shape):
                team = self.running(shape)
                top = team.roles[0]
                team.reply(top, 'PAIR-WAIT #1 32m')
                for _ in range(2):
                    team.later(32 * 60 + 1)
                    team.take(top)
                    team.reply(top, 'PAIR-WAIT #1 32m')
                self.assertTrue(team.state.items[1].alarmed)
                team.close()
                team.open()
                team.step()
                self.assertEqual((team.directory / 'notes.md').read_text().count('renewed its wait'), 1)

    def test_strip_uses_local_time_and_item_number(self):
        for shape in SHAPES:
            with self.subTest(shape):
                team = self.running(shape)
                due = team.clock.strftime('%H:%M', team.clock.localtime(team.clock.time() + 720))
                team.reply(team.roles[0], f'PAIR-WAIT #1 {due}')
                self.assertIn(f'#1 until {due}', team.strip())
                self.assertAlmostEqual(team.state.timers[team.roles[0], 1].due % 60, 0, places=4)

    def test_all_note_kinds_survive_both_crash_boundaries_and_repeated_words(self):
        for shape in SHAPES:
            with self.subTest(shape):
                team = self.running(shape)
                top = team.roles[0]
                # A journal commit whose strip and notes have not been written yet.
                entries = [(team.clock.time(), top, kind, text) for kind, text in
                           [('note', 'alpha\nbeta'), ('checkpoint', 'progress'), ('wait alarm', 'alarm'),
                            ('note', 'alpha\nbeta'), ('left open', 'left'), ('summary', 'end')]]
                with patch.object(sys.modules['wb_relay.runtime.strip'], 'show', side_effect=InterruptedError):
                    with self.assertRaises(InterruptedError):
                        team.route.apply('commit', 'test', top, {}, lambda: team.state.notes.extend(entries))
                team.close()
                team.open()
                team.route.publish_questions()
                path = team.directory / 'notes.md'
                self.assertTrue(path.exists())
                before = path.read_text()
                # A crash just after the file reached disk, before another journal commit.
                team.close()
                team.open()
                team.route.publish_questions()
                self.assertEqual(path.read_text(), before)
                self.assertEqual(team.route.status['notes'], len(entries))
                self.assertEqual(before.count('alpha\n  beta'), 2)
                for word in ('progress', 'alarm', 'left', 'end'):
                    self.assertEqual(before.count(word), 1)

    def test_a_note_alongside_done_and_an_unanswered_question_are_not_duplicated(self):
        for shape in SHAPES:
            with self.subTest(shape):
                team = self.running(shape)
                top = team.roles[0]
                team.reply(top, 'PAIR-ASK\nWhich input?')
                team.take(top, 'Now finish.')
                team.reply(top, 'PAIR-NOTE\nCheck the date.\n---\nPAIR-DONE\nComplete.')
                team.route.last_look()
                team.route.last_look()
                notes = (team.directory / 'notes.md').read_text()
                for text in ('Which input?', 'Check the date.', 'Complete.'):
                    self.assertEqual(notes.count(text), 1)
                self.assertEqual(team.state.rules, 11)

    def test_the_conversation_uses_the_heading_that_was_typed(self):
        for shape in SHAPES:
            with self.subTest(shape):
                team = self.running(shape)
                top, worker = team.roles[0], team.route.v4.topo.children(team.roles[0])[0]
                team.reply(top, f'PAIR-REQUEST {worker}\nCheck it.')
                team.take(worker)
                team.take(top, 'A change.')
                team.reply(top, f'PAIR-FYI {worker} #2\nCheck the date.')
                team.reply(worker, 'PAIR-REPLY #2\nDone.')
                self.assertIn('already closed', team.last(worker))
                self.assertIn('already closed', (team.directory / 'conversation.md').read_text())

    def test_writing_to_an_agent_does_not_claim_that_it_answered_ready(self):
        for shape in SHAPES:
            team = self.running(shape)
            for role in team.roles:
                line = strip.line({'what': 'brief resumed', 'role': role, 'detail': 'the human wrote to it'})
                self.assertNotIn('READY', line[0])
                self.assertIn('READY', strip.line({'what': 'brief resumed', 'role': role,
                                                   'detail': 'it answered READY; it is typed to again'})[0])


if __name__ == '__main__':
    unittest.main(verbosity=2)
