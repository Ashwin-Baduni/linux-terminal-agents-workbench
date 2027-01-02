#!/usr/bin/env python3
"""A usage limit whose end is known (revision 12, decision: a-limit-with-a-known-end), in the pair, the three and the
four, driven by hand with a fake clock: nothing is typed to the member until then, a short limit is waited out, a long one
pauses the relay once nothing else can move, and Resume, Try again or a turn of the member take it back. Also the words
the end is read from. Run: tests/run.py protocol, or this file directly."""
import json
import os
import sys
import time
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import protocol_harness as h  # noqa: E402

h.stage_or_rerun()
from wb_relay.protocol import outage, state_io  # noqa: E402
from wb_relay.shared.limit_time import ends, when  # noqa: E402

SHAPES = ('pair', 'three', 'four')
HOUR, DAY = 3600, 86400
# A member under the top, per shape, and for the four the one under a plan holder too.
WORKERS = (('pair', 'coder'), ('three', 'researcher'), ('three', 'coder'), ('four', 'researcher'), ('four', 'auditor'))
UNDER_TOP = {'pair': 'coder', 'three': 'coder', 'four': 'auditor'}   # in the four the coder is under the auditor


def asked(shape, worker='coder', rules=None):
    """The top has given a member directly under it one request (MARK-R); the top's turn is over, the member's runs."""
    team = h.Team(shape, rules=rules)
    top = team.topo.top
    team.got(top)
    team.say(top, f'PAIR-REQUEST {worker}\nRun the export. MARK-R')
    team.got(worker)
    return team


def limit(team, role, lasts, error='usageLimitExceeded'):
    """role's running turn stops on a usage limit that ends `lasts` seconds from now."""
    started = team.running.pop(role, None)
    return team.relay.turn_failed(role, team.now, error, delivery=started and started.id,
                                  retry_at=team.now + 300, until=None if lasts is None else team.now + lasts)


def tick(team, seconds=0, **more):
    team.now += seconds
    return team.relay.tick(team.now, {role: True for role in team.running}, **more)


def whats(outcomes):
    return [o.what for o in outcomes]


class ShortLimit(unittest.TestCase):
    def test_it_is_waited_out_then_asked_again(self):
        for shape, worker in WORKERS:
            with self.subTest((shape, worker)):
                team = asked(shape, worker)
                number = team.item('MARK-R').number
                self.assertEqual(whats(limit(team, worker, 2 * HOUR)), ['out'])
                self.assertEqual(team.state.timers, {})
                self.assertEqual(team.relay.status()['retry'], [worker])
                for _ in range(8):   # two hours of ticks: no check-in, no escalation, no stop, no pause
                    self.assertEqual(whats(tick(team, 14 * 60)), [])
                    self.assertIsNone(team.got(worker))
                self.assertEqual(team.state.life, 'running')
                out = tick(team, 10 * 60)
                self.assertIn('reconcile', whats(out))
                self.assertEqual(team.state.out, {})
                self.assertIn(f'#{number} is still yours', team.got(worker))

    def test_an_unknown_end_and_an_older_revision_are_retried_as_before(self):
        for shape in SHAPES:
            for lasts, rules in ((None, None), (6 * DAY, 11)):
                with self.subTest((shape, rules)):
                    team = asked(shape, rules=rules)
                    self.assertEqual(whats(limit(team, 'coder', lasts)), ['error'])
                    self.assertEqual(team.state.out, {})
                    self.assertEqual(team.state.timers[('coder', 'retry')].due, team.now + 300)

    def test_one_note_for_one_end(self):
        team = asked('pair')
        limit(team, 'coder', HOUR)
        self.assertEqual(outage.begin(team.state, 'coder', team.now, team.now + HOUR, when), [])
        self.assertEqual([n[2] for n in team.state.notes], ['usage'])
        self.assertEqual(whats(outage.begin(team.state, 'coder', team.now, team.now + 5 * HOUR, when)), ['out'])


class TheLine(unittest.TestCase):
    def test_a_limit_five_hours_away_is_waited_out_and_one_six_hours_away_pauses(self):
        """A Claude session limit, on a five-hour window, never pauses the relay."""
        for shape in SHAPES:
            for hours, paused in ((5, False), (6, True)):
                with self.subTest((shape, hours)):
                    worker = UNDER_TOP[shape]
                    team = asked(shape, worker)
                    limit(team, worker, hours * HOUR, error='rate_limit')
                    self.assertEqual(whats(tick(team, 5)) == ['paused out'], paused)
                    self.assertEqual(team.state.life, 'paused' if paused else 'running')
                    if not paused:
                        tick(team, hours * HOUR + 120)
                        self.assertIn('is still yours', team.got(worker))


class LongLimit(unittest.TestCase):
    def test_the_relay_pauses_once_nothing_else_can_move(self):
        for shape, worker in WORKERS:
            with self.subTest((shape, worker)):
                team = asked(shape, worker)
                limit(team, worker, 6 * DAY)
                out = tick(team, 5)
                self.assertEqual(whats(out), ['paused out'])
                self.assertEqual(team.state.life, 'paused')
                self.assertTrue(team.state.pause['outage'])
                self.assertIn(f'the {worker} is out of usage until ', out[0].detail)
                self.assertEqual(team.item('MARK-R').state, 'open')
                self.assertEqual(tick(team, HOUR), [])   # no hourly try while paused
                self.assertEqual([m for m in team.state.messages.values() if m.state == 'queued'], [])

    def test_resume_takes_everything_up_again(self):
        for shape, worker in WORKERS:
            with self.subTest((shape, worker)):
                team = asked(shape, worker)
                number = team.item('MARK-R').number
                limit(team, worker, 6 * DAY)
                tick(team, 5)
                team.relay.resume(team.now)
                self.assertEqual((team.state.life, team.state.out), ('running', {}))
                self.assertIn(f'#{number} is still yours', team.got(worker))

    def test_the_others_finish_first(self):
        for shape in ('three', 'four'):
            with self.subTest(shape):
                team = h.Team(shape)
                other = 'researcher'
                out_one = 'coder' if shape == 'three' else 'auditor'
                team.got('orchestrator')
                team.say('orchestrator', f'PAIR-REQUEST {other}\nRead the spec. MARK-S\n---\nPAIR-REQUEST {out_one}\nBuild it. MARK-B')
                team.got(other)
                team.got(out_one)
                limit(team, out_one, 6 * DAY)
                self.assertEqual(tick(team, 5), [])                         # its turn runs
                number = team.item('MARK-S').number
                team.say(other, 'PAIR-WAIT #%d 8m' % number)
                self.assertEqual(tick(team, 60), [])                        # its own job
                tick(team, 8 * 60)
                self.assertEqual(team.state.life, 'running')                # the wake is on its way
                team.got(other)
                team.say(other, f'PAIR-REPLY #{number}\nThe spec is read.')
                self.assertEqual(tick(team, 5), [])                         # the top has its reply to read
                team.got('orchestrator')
                team.say('orchestrator', 'PAIR-NOTHING')
                self.assertEqual(whats(tick(team, 5)), ['paused out'])

    def test_a_member_nobody_waits_for_pauses_nothing(self):
        for shape in SHAPES:
            with self.subTest(shape):
                team = h.Team(shape)
                limit(team, 'coder', 6 * DAY)
                team.got('orchestrator')
                self.assertEqual(tick(team, 5), [])
                team.say('orchestrator', 'PAIR-NOTHING')
                for _ in range(3):
                    self.assertNotIn('paused out', whats(tick(team, 60)))
                self.assertEqual(team.state.life, 'running')

    def test_the_top_out_waits_for_the_workers_then_keeps_their_reply(self):
        for shape in SHAPES:
            with self.subTest(shape):
                worker = UNDER_TOP[shape]
                team = asked(shape, worker)
                number = team.item('MARK-R').number
                team.say(worker, f'PAIR-REPLY #{number}\nExported. MARK-DONE')
                team.got('orchestrator')
                limit(team, 'orchestrator', 6 * DAY)
                self.assertEqual(whats(tick(team, 5)), ['paused out'])
                team.relay.resume(team.now)
                self.assertIn('stopped on an error', team.got('orchestrator'))

    def test_the_humans_own_job_and_question_are_waited_for(self):
        team = asked('three', 'researcher')
        limit(team, 'researcher', 6 * DAY)
        self.assertEqual(tick(team, 5, jobs=True), [])                      # a member's measured job still works
        team.say('orchestrator', 'PAIR-STUCK\nWhich file?')
        self.assertNotIn('paused out', whats(tick(team, 5)))                # waiting for the person's answer

    def test_a_ladder_that_would_climb_to_a_member_out_pauses_instead(self):
        team = h.Team('four')
        team.got('orchestrator')
        team.say('orchestrator', 'PAIR-REQUEST auditor\nHave it built. MARK-A')
        team.got('auditor')
        number = team.item('MARK-A').number
        team.say('auditor', 'PAIR-REQUEST coder\nBuild it. MARK-C')
        team.got('coder')
        limit(team, 'auditor', 6 * DAY)                                     # no turn runs for it; it is out
        team.say('coder', 'PAIR-NOTHING')
        child = team.item('MARK-C').number
        for _ in range(12):
            out = tick(team, 5 * 60)
            if team.state.life != 'running':
                break
            if team.got('coder'):
                team.say('coder', 'PAIR-NOTHING')
        self.assertEqual((team.state.life, team.state.end_reason), ('paused', None), (number, child, out))

    def test_two_out_the_earliest_end_counts_and_the_pause_names_both(self):
        for shape in ('three', 'four'):
            for second, paused_at_once in ((HOUR, False), (5 * DAY, True)):
                with self.subTest((shape, second)):
                    other = 'coder' if shape == 'three' else 'auditor'
                    team = h.Team(shape)
                    team.got('orchestrator')
                    team.say('orchestrator', f'PAIR-REQUEST researcher\nOne. MARK-1\n---\nPAIR-REQUEST {other}\nTwo. MARK-2')
                    team.got('researcher')
                    team.got(other)
                    limit(team, 'researcher', 6 * DAY)
                    limit(team, other, second)
                    out = tick(team, 5)
                    self.assertEqual(whats(out) == ['paused out'], paused_at_once, out)
                    if paused_at_once:
                        self.assertIn('the researcher is out', out[0].detail)
                        self.assertIn(f'the {other} is out', out[0].detail)
                    else:
                        tick(team, HOUR + 120)
                        self.assertEqual(sorted(team.state.out), ['researcher'])
                        number = team.item('MARK-2').number
                        team.got(other)
                        team.say(other, f'PAIR-REPLY #{number}\nDone.')
                        team.got('orchestrator')
                        team.say('orchestrator', 'PAIR-NOTHING')
                        self.assertEqual(whats(tick(team, 5)), ['paused out'])


def unmoved(shape, lasts):
    """A member reports progress, the top's turn with it stops on a limit, and the member then answers every check-in with
    nothing: its request stays open while nobody above it can be asked."""
    worker = UNDER_TOP[shape]
    team = asked(shape, worker)
    top = team.topo.top
    number = team.item('MARK-R').number
    team.say(worker, f'PAIR-FYI orchestrator #{number}\nChecking.')
    team.got(top)
    limit(team, top, lasts)
    return team, worker, number


def quiet(team, minutes, member):
    """minutes of five-second ticks, the member answering whatever reaches it with nothing; the effects seen."""
    seen = []
    for _ in range(int(minutes * 12)):
        seen += whats(tick(team, 5))
        if team.state.life != 'running':
            break
        if team.got(member):
            team.say(member, 'PAIR-NOTHING')
    return seen


class Ladder(unittest.TestCase):
    def test_a_lead_out_for_a_short_limit_is_not_counted_as_told(self):
        for shape in SHAPES:
            with self.subTest(shape):
                team, worker, number = unmoved(shape, 2 * HOUR)
                seen = quiet(team, 100, worker)
                self.assertEqual((team.state.life, seen.count('check-in'), 'lead told' in seen), ('running', 2, False))
                self.assertFalse(team.relay.power_off_allowed())
                # its limit ends 20 minutes on: it is typed to again, and gets its chance before the human's rung
                seen, read = [], []
                for _ in range(60 * 12):
                    seen += whats(tick(team, 5))
                    if team.state.life != 'running':
                        break
                    if team.got(worker):
                        team.say(worker, 'PAIR-NOTHING')
                    found = team.got(team.topo.top)
                    if found:
                        read.append(found)
                        team.say(team.topo.top, 'PAIR-NOTHING')
                self.assertTrue(any(f'#{number} (request from' in found for found in read), read)   # escalated to it
                self.assertLess(seen.index('lead told'), seen.index('stopped'))   # nobody moved it: it still ends

    def test_a_long_limit_with_another_reason_to_run_does_not_end_as_stuck(self):
        for shape in SHAPES:
            with self.subTest(shape):
                team, worker, _ = unmoved(shape, 6 * DAY)
                for _ in range(30):
                    tick(team, 5 * 60, jobs=True)
                    if team.got(worker):
                        team.say(worker, 'PAIR-NOTHING')
                self.assertEqual(team.state.life, 'running')
                self.assertEqual(whats(tick(team, 5)), ['paused out'])   # the job is over: nothing else can move

    def test_a_lead_told_but_never_typed_to_has_not_been_told(self):
        for shape in SHAPES:
            with self.subTest(shape):
                worker = UNDER_TOP[shape]
                team = asked(shape, worker)
                top = team.topo.top
                team.say(worker, 'PAIR-NOTHING')
                seen = []
                while 'lead told' not in seen:               # the two check-ins, then the escalation is queued
                    seen += whats(tick(team, 5 * 60))
                    if team.got(worker):
                        team.say(worker, 'PAIR-NOTHING')
                team.relay.turn_failed(top, team.now, 'usageLimitExceeded', until=team.now + 2 * HOUR)
                for _ in range(20):
                    tick(team, 5 * 60)
                self.assertEqual(team.state.life, 'running')

    def test_the_four_with_the_auditor_out_and_the_coder_holding_a_request(self):
        team = h.Team('four')
        team.got('orchestrator')
        team.say('orchestrator', 'PAIR-HANDOFF auditor\nBuild it. MARK-A')
        team.got('auditor')
        team.say('auditor', 'PAIR-REQUEST coder\nChange it. MARK-C')
        team.got('coder')
        number = team.item('MARK-C').number
        team.say('coder', f'PAIR-FYI auditor #{number}\nChecking.')
        team.got('auditor')
        limit(team, 'auditor', HOUR)
        seen = []
        for _ in range(55 * 12):
            seen += whats(tick(team, 5))
            for role in ('coder', 'orchestrator'):
                if team.got(role):
                    team.say(role, 'PAIR-NOTHING')
        self.assertEqual((team.state.life, 'lead told' in seen), ('running', False))

    def test_with_nobody_out_the_ladder_still_ends(self):
        for shape in SHAPES:
            with self.subTest(shape):
                worker = UNDER_TOP[shape]
                team = asked(shape, worker)
                team.say(worker, 'PAIR-NOTHING')
                for _ in range(12):
                    tick(team, 5 * 60)
                    for role in team.topo.order:
                        if team.got(role):
                            team.say(role, 'PAIR-NOTHING')
                self.assertEqual((team.state.life, team.state.end_reason), ('stopped', 'stuck'))


class Delayed(unittest.TestCase):
    """What only delays the pause."""

    def test_a_turn_of_the_member_that_was_out(self):
        for shape in SHAPES:
            with self.subTest(shape):
                worker = UNDER_TOP[shape]
                team = asked(shape, worker)
                limit(team, worker, 7 * DAY)
                team.relay.human_typed(worker, 'hello', team.now, {worker: True})
                team.now += 5
                self.assertEqual(team.relay.tick(team.now, {worker: True}), [])
                self.assertEqual(team.state.life, 'running')
                team.say(worker, 'Yes, it works again.', origin='you')   # usage was bought: the finished turn says so
                self.assertEqual((team.state.out, team.state.life), ({}, 'running'))

    def test_an_ordinary_question_of_an_available_member(self):
        for shape in SHAPES:
            with self.subTest(shape):
                worker = UNDER_TOP[shape]
                team = h.Team(shape)
                team.got('orchestrator')
                team.say('orchestrator', f'PAIR-REQUEST {worker}\nCheck. MARK-R\n---\nPAIR-ASK\nWhich output?')
                team.got(worker)
                limit(team, worker, 4 * DAY)
                self.assertNotIn('paused out', whats(tick(team, 5)))
                self.assertIn('timed out', whats(tick(team, 11 * 60)))
                self.assertEqual(tick(team, 5), [])          # its notice waits to be typed
                team.got('orchestrator')
                team.say('orchestrator', 'PAIR-NOTHING')
                self.assertEqual(whats(tick(team, 5)), ['paused out'])

    def test_not_a_question_of_the_member_that_is_out(self):
        team = asked('pair')
        team.say('coder', 'PAIR-ASK\nWhich file?')
        limit(team, 'coder', 4 * DAY)
        self.assertEqual(whats(tick(team, 5)), ['paused out'])

    def test_a_relay_of_revision_12_is_as_it_was(self):
        team = h.Team('pair', rules=12)
        team.got('orchestrator')
        team.say('orchestrator', 'PAIR-REQUEST coder\nCheck.\n---\nPAIR-ASK\nWhich output?')
        team.got('coder')
        limit(team, 'coder', 4 * DAY)
        self.assertEqual(whats(tick(team, 5)), ['paused out'])


class BackAtOnce(unittest.TestCase):
    def test_try_again_while_others_move(self):
        for shape in SHAPES:
            with self.subTest(shape):
                worker = UNDER_TOP[shape]
                team = asked(shape, worker)
                limit(team, worker, 6 * DAY)
                out = team.relay.resume(team.now)   # a running relay: Resume is Try again
                self.assertEqual(whats(out), ['retried'])
                self.assertEqual(team.state.out, {})
                self.assertIn('is still yours', team.got(worker))

    def test_the_humans_own_turn_with_it(self):
        for shape in SHAPES:
            with self.subTest(shape):
                worker = UNDER_TOP[shape]
                team = asked(shape, worker)
                limit(team, worker, 6 * DAY)
                team.say(worker, 'Yes, I can work again.', origin='you')
                self.assertEqual(team.state.out, {})
                team.now += 120
                self.assertIn('is still yours', team.got(worker))

    def test_a_turn_it_started_by_itself(self):
        team = asked('pair')
        limit(team, 'coder', 6 * DAY)
        team.say('coder', 'The job finished.', origin='auto')
        self.assertEqual(team.state.out, {})

    def test_the_end_of_the_relay_forgets_it(self):
        team = asked('pair')
        limit(team, 'coder', 6 * DAY)
        team.relay.finish(team.now)
        self.assertEqual((team.state.out, team.state.end_reason), ({}, 'by you'))


class Saved(unittest.TestCase):
    def test_who_is_out_survives_a_restart_and_is_left_out_when_nobody_is(self):
        team = asked('four', 'auditor')
        self.assertNotIn('out', state_io.dump(team.state))
        limit(team, 'auditor', 6 * DAY)
        data = json.loads(json.dumps(state_io.dump(team.state)))
        self.assertEqual(state_io.load(data).out, {'auditor': team.now + 6 * DAY})
        self.assertEqual(state_io.dump(state_io.load(data)), data)


def at(*parts, zone=None):
    return datetime(*parts, tzinfo=zone).timestamp()


class Words(unittest.TestCase):
    """The vendors' own words, read in a fixed local time zone."""

    def setUp(self):
        before = os.environ.get('TZ')
        os.environ['TZ'] = 'UTC'
        time.tzset()
        self.addCleanup(lambda: (os.environ.update(TZ=before) if before else os.environ.pop('TZ', None), time.tzset()))
        self.now = at(2027, 1, 2, 4, 24)

    def test_codex(self):
        words = ('You’ve hit your usage limit. Visit https://example.com/usage to purchase more credits or try again '
                 'at Jan 8th, 2027 6:55 AM.')
        self.assertEqual(ends(words, self.now), at(2027, 1, 8, 6, 55))
        self.assertEqual(ends('or try again at 6:55 AM.', self.now), at(2027, 1, 2, 6, 55))
        self.assertEqual(ends('or try again at 12:05 PM.', self.now), at(2027, 1, 2, 12, 5))
        self.assertEqual(ends('or try again at 12:05 AM.', self.now), at(2027, 1, 3, 0, 5))
        self.assertEqual(ends('Try again in 3 days 2 hours 5 minutes.', self.now), self.now + 3 * DAY + 2 * HOUR + 300)
        self.assertEqual(ends('try again in 1 hour and 1 minute', self.now), self.now + HOUR + 60)

    def test_claude_in_its_own_time_zone(self):
        east = timezone(timedelta(hours=5, minutes=30))
        self.assertEqual(ends("You've hit your session limit · resets 10:50am (Asia/Kolkata)", self.now),
                         at(2027, 1, 2, 10, 50, zone=east))
        self.assertEqual(ends("You've hit your weekly limit · resets Jan 8 at 6am (UTC)", self.now), at(2027, 1, 8, 6))
        self.assertEqual(ends("You've hit your weekly limit · resets Jan 8, 6:30pm (UTC)", self.now),
                         at(2027, 1, 8, 18, 30))

    def test_a_date_after_the_new_year(self):
        late = at(2027, 12, 30, 9, 0)
        self.assertEqual(ends('resets Jan 2 at 6am', late), at(2028, 1, 2, 6))
        self.assertEqual(ends('try again at Jan 2nd, 2028 6:00 AM', late), at(2028, 1, 2, 6))

    def test_what_it_cannot_tell_stays_unknown(self):
        for words in ("You've reached your model limit. Run /usage-credits to continue.", 'Please try again later.',
                      'resets 8 Jan 06:55', 'resets 8/1/2027 6am', 'resets 18:00', 'resets 13pm', 'resets Feb 30 at 6am',
                      'resets 3pm (Mars/Base)', 'resets Jan 1 at 6am', 'try again at Mar 9th, 2027 6:55 AM',
                      'the cache presets 3pm', ''):
            with self.subTest(words):
                self.assertIsNone(ends(words, self.now))

    def test_a_month_by_its_whole_name_or_usual_short_form_only(self):
        for name in ('Jan', 'Jan.', 'January'):
            self.assertEqual(ends(f'resets {name} 8 at 6am (UTC)', self.now), at(2027, 1, 8, 6), name)
        self.assertEqual(ends('resets Sept 8 at 6am', at(2027, 9, 1)), at(2027, 9, 8, 6))
        for name in ('Janus', 'Janu', 'Marchember', 'Decimal'):
            self.assertIsNone(ends(f'resets {name} 8 at 6am', self.now), name)

    def test_a_time_zone_that_is_there_and_not_understood_makes_the_time_unknown(self):
        for zone in ('(UTC+08:00)', '(GMT+5)', '(Mars/Base)', '()', 'UTC+08:00', 'PST', '+05:30', '(local time)'):
            self.assertIsNone(ends(f'resets 10am {zone}', self.now), zone)
        self.assertEqual(ends('resets 6pm (Asia/Singapore)', self.now), at(2027, 1, 2, 18, zone=timezone(timedelta(hours=8))))
        self.assertEqual(ends('resets 10am. Upgrade to go on.', self.now), at(2027, 1, 2, 10))

    def test_a_time_just_past_is_not_read_as_tomorrow(self):
        self.assertIsNone(ends('resets 4:20am', self.now))
        self.assertEqual(ends('resets 3am', self.now), at(2027, 1, 3, 3))

    def test_the_day_is_said_when_it_is_not_today(self):
        self.assertEqual(when(at(2027, 1, 2, 6, 55), self.now), '06:55')
        self.assertEqual(when(at(2027, 1, 8, 6, 55), self.now), 'Fri 8 Jan 06:55')


if __name__ == '__main__':
    unittest.main(verbosity=2)
