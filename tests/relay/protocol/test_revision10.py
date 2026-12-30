#!/usr/bin/env python3
"""Revision 10 (decision: rules-revision-10), in each shape, with an injected clock."""
import sys
import unittest
from datetime import datetime
from pathlib import Path
from zoneinfo import ZoneInfo

sys.path.insert(0, str(Path(__file__).resolve().parent))
import protocol_harness as h  # noqa: E402

h.stage_or_rerun()


def started(shape, rules=None):
    team = h.Team(shape, rules=rules)
    top = team.topo.top
    team.got(top)
    return team, top, team.topo.children(top)[0]


class Waits(unittest.TestCase):
    def waiting(self, shape, span, start='2026-03-03 23:41:20', zone='Asia/Kathmandu', rules=None):
        team, role, _ = started(shape, rules)
        tz = ZoneInfo(zone)
        team.now = datetime.fromisoformat(start).replace(tzinfo=tz).timestamp()
        team.relay.clock = lambda t: datetime.fromtimestamp(t, tz).strftime('%H:%M')
        out = team.say(role, f'PAIR-WAIT #1 {span}')
        return team, role, out

    def test_the_next_clock_minute_and_the_shortest_wait_when_recently_due(self):
        for shape in h.SHAPES:
            for span, delay in [('00:06', 1480), ('until 0:06', 1480), ('[00:06]', 1480), ('at [00:06]', 1480),
                                ('23:32', 60), ('23:41', 60), ('23:42', 60), ('03:41', 14380)]:
                with self.subTest(shape=shape, span=span):
                    team, role, out = self.waiting(shape, span)
                    timer = team.state.timers[role, 1]
                    self.assertEqual((timer.due - team.now, timer.reason), (delay, ''))
                    self.assertIn('until ' + team.relay.clock(timer.due), out[0].detail)

    def test_a_clock_change_counts_real_minutes_and_skips_missing_times(self):
        for shape in h.SHAPES:
            for start, target, delay in [('2026-03-08 01:50', '03:10', 1200), ('2026-03-08 01:50', '02:10', None),
                                         ('2026-11-01 01:55', '01:05', 600), ('2026-11-01 00:55', '01:05', 600)]:
                with self.subTest(shape=shape, start=start, target=target):
                    team, role, out = self.waiting(shape, target, start, 'America/New_York')
                    if delay:
                        self.assertEqual(team.state.timers[role, 1].due - team.now, delay)
                    else:
                        self.assertTrue(team.held(out))

    def test_ambiguous_or_impossible_time_holds_the_reply_and_teaches_a_length(self):
        for shape in h.SHAPES:
            for span in ('25', 'at 12:15', '23:31', '03:42', '24:04', '8:65', '23:8', '[00:20', '25-30m', '1h70',
                         '00:08:30', '20m-25m', '-20m', '0m', 'until 13:42:30', '20m-30m', '14:33-15:00', '45'):
                with self.subTest(shape=shape, span=span):
                    team, role, out = self.waiting(shape, span)
                    self.assertTrue(team.held(out))
                    self.assertFalse(team.state.timers)
                    self.assertIn('PAIR-WAIT #1 20m', team.got(role))

    def test_a_spaced_dash_separates_a_reason_and_a_leading_word_can_introduce_a_length(self):
        cases = [('20m — 3 jobs still running', 1200, '3 jobs still running'),
                 ('#2 20m - 2 of 5 done', 1200, '2 of 5 done'), ('#2 14:33 — 3 jobs left', 1975, '3 jobs left'),
                 ('— 3 jobs still running', 1800, '3 jobs still running'), ('2 – 3 jobs left', 1800, '2 – 3 jobs left'),
                 ('- 20m', 1200, ''), ('1h 30', 3600, '30'), ('20m 3', 1200, '3'), ('20m — waiting', 1200, 'waiting'),
                 ('about 3 jobs', 1800, 'about 3 jobs'), ('20m -3 jobs', 1200, '3 jobs')]
        cases += [(f'{word} 20m', 1200, '') for word in ('about', 'for', 'in', 'around')]
        for shape in h.SHAPES:
            for span, delay, reason in cases:
                with self.subTest(shape=shape, span=span):
                    team, top, other = started(shape)
                    team.now = 14 * 3600 + 5
                    team.say(top, f'PAIR-REQUEST {other}\nCheck the batch.')
                    team.got(other)
                    out = team.say(other, f'PAIR-WAIT {span}')
                    self.assertFalse(team.held(out))
                    timer = team.state.timers[other, 2]
                    self.assertEqual((timer.due - team.now, timer.reason), (delay, reason))

    def test_compact_lengths_and_reasons(self):
        for shape in h.SHAPES:
            for span, delay, reason in [('1h30', 5400, ''), ('~20m', 1200, ''), ('90m', 5400, ''),
                                        ('12m 30s', 750, ''), ('00:06: see output', 1480, 'see output'),
                                        (': run finishes about 00:20', 1800, 'run finishes about 00:20'),
                                        ('3 tests still run', 1800, '3 tests still run'), ('', 1800, '')]:
                with self.subTest(shape=shape, span=span):
                    team, role, out = self.waiting(shape, span)
                    timer = team.state.timers[role, 1]
                    self.assertEqual((timer.due - team.now, timer.reason), (delay, reason))
                    self.assertIn('until', out[0].detail)

    def test_both_wakes_name_their_item_even_in_one_delivery(self):
        for shape in h.SHAPES:
            team, top, other = started(shape)
            for token in ('first', 'second'):
                team.say(top, f'PAIR-REQUEST {other}\n{token}')
                team.got(other)
                number = team.item(token).number
                team.say(other, f'PAIR-WAIT #{number} 5m')
            team.later(5)
            headers = [line for line in team.got(other).splitlines() if line.startswith('[relay ·') or
                       line.startswith('[relay →') and 'PAIR-WAIT is over' in line]
            self.assertEqual(len(headers), 2)
            self.assertIn('#2', headers[0])
            self.assertIn('#3', headers[1])

    def test_closing_word_does_not_break_the_final_wait(self):
        for shape in h.SHAPES:
            for marker in ('\n', '\n---\n'):
                team, top, other = started(shape)
                out = team.say(top, f'PAIR-FYI {other}\nWorking.\nPAIR-WAIT #1 5m{marker}PAIR-NOTHING')
                self.assertEqual(team.held(out), [], shape)
                self.assertEqual(team.state.timers[top, 1].due, 300)

    def test_old_clock_and_notes_stay_old(self):
        for shape in h.SHAPES:
            team, top, _ = self.waiting(shape, '00:06', rules=9)
            timer = team.state.timers[top, 1]
            self.assertEqual((timer.due - team.now, timer.reason), (1800, '00:06'))
            team.say(top, 'PAIR-NOTE\nKeep private', 'you')
            self.assertFalse(team.state.notes)
            self.assertIn('saves no ordinary note', team.relay.human_line(top))
            self.assertGreater(h.grammar.RULES, team.state.rules)


class Headings(unittest.TestCase):
    def test_queued_correction_follows_the_answer_or_withdrawal(self):
        for shape in h.SHAPES:
            for withdrawn in (True, False):
                team, top, other = started(shape)
                team.say(top, f'PAIR-REQUEST {other}\nCheck it.')
                if not withdrawn:
                    team.got(other)
                team.say(top, f'PAIR-FYI {other} #2\nAlso check this.')
                if withdrawn:
                    team.say(top, 'PAIR-CANCEL #2')
                else:
                    team.say(other, 'PAIR-REPLY #2\nChecked.')
                text = team.got(other)
                self.assertIn('withdrawn' if withdrawn else 'already closed', text, shape)
                self.assertIn('no reply expected', text)
                self.assertIn('Also check this.', text)

    def test_a_progress_report_can_arrive_beside_the_result(self):
        for shape in h.SHAPES:
            team, top, other = started(shape)
            team.say(top, f'PAIR-REQUEST {other}\nCheck it.')
            team.got(other)
            team.say(other, f'PAIR-NOW {top} #2\nOne left.')
            team.say(other, 'PAIR-REPLY #2\nAll done.')
            text = team.got(top)
            self.assertIn('urgent', text)
            self.assertIn('no reply expected', text, shape)
            self.assertNotIn('stays open', text)
            self.assertIn('All done.', text)

    def test_running_turn_urgent_heading_and_attempt_stability(self):
        for shape in h.SHAPES:
            team, top, other = started(shape)
            team.say(other, f'PAIR-REQUEST {top}\nCheck it.')
            team.say(other, f'PAIR-NOW {top} #2\nCorrection.')
            team.say(other, 'PAIR-CANCEL #2')
            delivery = team.relay.next_urgent(top, team.now)
            self.assertIn('no reply expected', delivery.text, shape)
            self.assertIn('urgent', delivery.text)


class PrivateNotes(unittest.TestCase):
    def test_explicit_note_only_and_only_when_seen_and_running(self):
        for shape in h.SHAPES:
            team, top, other = started(shape)
            for role in (top, other):
                team.relay.turn_ended(role, 'PAIR-NOTE\nUnseen.', team.now, 'you', settle=False)
            self.assertFalse(team.state.notes)
            task = team.state.items[1]
            task.wakes = 2
            team.now = 123
            team.say(top, f'Private.\nPAIR-FYI {other}\nPublic.\n---\nPAIR-NOTE\nFor later.\n---\n'
                          'PAIR-WAIT 5m\n---\nPAIR-ASK\nOld?', 'you')
            self.assertEqual(team.state.notes, [(123, top, 'note', 'For later.')], shape)
            self.assertEqual((task.wakes, task.progress), (0, 123))
            self.assertFalse(team.state.questions or team.state.timers)
            self.assertNotIn('Private.', team.got(other))
            self.assertIn('PAIR-NOTE', team.relay.human_line(top))
            team.relay.pause('break', team.now, {})
            team.say(top, 'PAIR-NOTE\nPaused.', 'you')
            self.assertEqual(len(team.state.notes), 1)
            self.assertNotIn('PAIR-NOTE', team.relay.human_line(top))


if __name__ == '__main__':
    unittest.main(verbosity=2)
