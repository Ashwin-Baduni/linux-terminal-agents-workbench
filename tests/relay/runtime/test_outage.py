#!/usr/bin/env python3
"""A usage limit whose end is known, through the real version 4 runtime (revision 12, decision: a-limit-with-a-known-end),
in the pair, the three and the four: the vendors' words arrive in their own hook events, the relay says who is out and
until when, pauses without keeping the PC on, starts the countdown where the shutdown is chosen and lets a click or an
event stop it. Run: tests/run.py relay-runtime, or this file directly."""
import fcntl
import json
import os
from pathlib import Path
import subprocess
import sys
import unittest
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent))
import runtime_harness as h  # noqa: E402

h.stage_or_rerun()

SHAPES = ('pair', 'three', 'four')
WORKER = {'pair': 'coder', 'three': 'coder', 'four': 'researcher'}   # a member directly under the top
# h.START is 2027-01-15 08:00 UTC; each vendor's words as it writes them, ending a week later and within the hour.
CODEX = {'error': 'usageLimitExceeded', 'error_details': 'You’ve hit your usage limit. Visit https://example.com/usage to '
         'purchase more credits or try again at Jan 22nd, 2027 6:55 AM.'}
CLAUDE = {'error': 'rate_limit', 'last_assistant_message': "You've hit your weekly limit · resets Jan 22 at 6am (UTC)"}


class Done:
    stdout, stderr, returncode = '', '', 0


class Base(unittest.TestCase):
    def out(self, shape, words=CODEX):
        """Every member ready; the worker has the top's request and its turn stopped on the limit."""
        team = h.Team(self, shape, rules=13)
        team.relay.working_jobs = lambda: []
        team.ready()
        worker = WORKER[shape]
        team.take('orchestrator')
        team.reply('orchestrator', f'PAIR-REQUEST {worker}\nRun the export. MARK-R')
        team.step()
        team.take(worker)
        team.hook(worker, 'StopFailure', **words)
        team.step()
        return team, worker

    def control(self, team, command):
        team.relay.event_id = f'control:{command}.json'
        team.relay.apply_control(command, {})
        team.step()


class Paused(Base):
    def test_both_vendors_words_pause_the_relay_and_the_pc_is_not_held(self):
        for shape in SHAPES:
            for words, until in ((CODEX, '22 Jan'), (CLAUDE, '22 Jan')):
                with self.subTest((shape, words['error'])):
                    team, worker = self.out(shape, words)
                    team.later(6, steps=2)
                    status = team.status()
                    self.assertEqual((status['mode'], status['reason']), ('paused', 'out of usage'))
                    self.assertEqual(status['holds_pc'], {'on': False, 'why': 'paused (out of usage)'})
                    self.assertIn(worker, status['out'])
                    self.assertIn(f'The {worker} is out of usage until Fri {until}', team.strip())
                    self.assertIn('Paused: nothing can move without usage', team.strip())
                    notes = (team.directory / 'notes.md').read_text()
                    self.assertEqual(notes.count('Out of usage until'), 1, notes)
                    self.assertTrue(any('out of usage' in title for title, _ in team.notified), team.notified)
                    self.assertTrue(any(line.startswith('Paused: ') for line in team.route.status_notes(status)))
                    self.assertTrue(team.route.outage_pause())

    def test_resume_types_to_it_again(self):
        for shape in SHAPES:
            with self.subTest(shape):
                team, worker = self.out(shape)
                team.later(6, steps=2)
                team.new()
                team.later(3600, steps=3)
                self.assertEqual(team.new(), [])                # no hourly try while paused
                self.control(team, 'resume')
                self.assertEqual(team.status()['mode'], 'running')
                self.assertEqual(team.status()['out'], {})
                self.assertTrue([t for t in team.new(worker) if 'is still yours' in t])

    def test_a_job_started_from_a_members_pane_still_moves(self):
        team, _ = self.out('pair')
        team.relay.working_jobs = lambda: [{'pane': '%2', 'pid': 7}]
        team.later(6, steps=2)
        self.assertEqual(team.status()['mode'], 'running')
        team.relay.working_jobs = lambda: [{'pane': '%99', 'pid': 7}]   # somebody else's job
        team.later(6, steps=2)
        self.assertEqual(team.status()['mode'], 'paused')


class Countdown(Base):
    def paused(self, shape='pair'):
        team, worker = self.out(shape)
        team.later(6, steps=2)
        plan = {'on': True, 'since': team.clock.time(), 'due': None, 'reason': 'by you'}
        team.pair.shutdown_plan = lambda: dict(plan)
        team.pair.set_shutdown = lambda on, by='', reason='': plan.update(on=bool(on), reason=reason, due=None)
        team.pair.set_shutdown_due = lambda due: plan.update(due=due) if plan['on'] else None
        team.pair.end_shutdown = h.ending(plan)
        team.relay.other_activity = lambda: []
        calls = []
        team.pair.run = lambda args, check=True, **kwargs: calls.append(list(args)) or Done()
        return team, plan, calls

    def run_countdown(self, team, during=lambda: None):
        def sleep(seconds):
            during()
            team.clock.advance(seconds)
        team.clock.sleep = sleep
        notice = mock.Mock()                           # the countdown's desktop notice: never shown
        notice.poll.return_value, notice.stdout.read.return_value = 0, ''
        with mock.patch.object(subprocess, 'Popen', return_value=notice) as popen:
            team.relay.countdown_while_paused()
        return popen

    def poweroff(self):
        return os.environ.get('AGENT_PAIR_POWEROFF', 'systemctl poweroff').split()

    def test_the_paused_relay_starts_the_ordinary_countdown(self):
        for shape in SHAPES:
            with self.subTest(shape):
                team, plan, calls = self.paused(shape)
                start = team.clock.time()
                popen = self.run_countdown(team)
                self.assertIn(self.poweroff(), calls)
                self.assertGreaterEqual(team.clock.time() - start, 15 * 60)
                self.assertIn('paused, out of usage', popen.call_args.args[0][-2])
                self.assertFalse(plan['on'])

    def test_a_click_or_an_event_stops_it_and_is_left_for_the_relay(self):
        for what in ('control', 'event'):
            with self.subTest(what):
                team, plan, calls = self.paused()
                path = team.directory / ('control' if what == 'control' else 'events') / '1.json'
                path.parent.mkdir(exist_ok=True)

                def click(path=path):
                    if team.clock.time() - start > 60 and not path.exists():
                        path.write_text(json.dumps({'command': 'resume'} if what == 'control' else
                                                   {'hook_event_name': 'Stop', 'role': 'coder'}))
                start = team.clock.time()
                self.run_countdown(team, click)
                self.assertNotIn(self.poweroff(), calls)
                self.assertTrue(path.exists())
                self.assertTrue(plan['on'])
                self.assertIsNone(plan['due'])
                self.assertIsNone(team.relay.status.get('shutdown_due'))

    def test_keep_the_pc_on_still_cancels_it(self):
        team, plan, calls = self.paused()
        folder = team.directory / 'control'
        folder.mkdir(exist_ok=True)
        (folder / '1.json').write_text(json.dumps({'command': 'shutdown-cancel'}))
        self.run_countdown(team)
        self.assertEqual((plan['on'], calls), (False, []))

    def test_a_cancel_is_not_lost_when_something_else_arrives_with_it(self):
        """The notification's Keep the PC on in the same second as an event, and a cancel click queued before another."""
        for what in ('notification and event', 'two clicks'):
            with self.subTest(what):
                team, plan, calls = self.paused()
                folder = team.directory / 'control'
                folder.mkdir(exist_ok=True)
                notice = mock.Mock()
                notice.poll.return_value, notice.stdout.read.return_value = 0, 'cancel' if what != 'two clicks' else ''

                def sleep(seconds, team=team, what=what):
                    team.clock.advance(seconds)
                    if what != 'two clicks':   # the warning is up, its button is read on the next turn, with this event
                        (team.directory / 'events' / '1.json').write_text('{}')
                if what == 'two clicks':
                    (folder / '1.json').write_text(json.dumps({'command': 'shutdown-cancel'}))
                    (folder / '2.json').write_text(json.dumps({'command': 'resume'}))
                team.clock.sleep = sleep
                with mock.patch.object(subprocess, 'Popen', return_value=notice):
                    team.relay.countdown_while_paused()
                self.assertEqual((plan['on'], calls), (False, []))

    def test_no_countdown_for_the_persons_own_pause_or_after_a_reopen(self):
        team, plan, calls = self.paused()
        team.close()
        team.open(revived=True)
        team.step()
        self.assertFalse(team.route.outage_pause())
        other = h.Team(self, 'pair', rules=12)
        other.ready()
        self.control(other, 'pause')
        self.assertFalse(other.route.outage_pause())


class Countdowns(Base):
    """One countdown beside a stopped or a paused relay, every way out a stand-in."""
    """The save may take two minutes: what comes in that time stops the power-off (decision: a-limit-with-a-known-end,
    2027-01-02). Beside a relay that stopped and beside one paused for usage."""

    def countdown(self, team, plan, during_save=lambda: None, during_wait=lambda: None, until=2400):
        """One countdown with the save and the power-off as stand-ins. during_save runs while the layout is saved (once),
        during_wait at each second. Returns (what was run, the seconds the countdown took). It is cut off after `until`
        seconds, when the switch is turned off."""
        calls, start, saved = [], team.clock.time(), []
        save = os.environ.get('AGENT_PAIR_SAVE_COMMAND', 'true').split()

        def run(args, check=True, **kwargs):
            calls.append(list(args))
            if list(args) == save and not saved:
                saved.append(True)
                during_save()
            return Done()

        def sleep(seconds):
            team.clock.advance(seconds)
            during_wait()
            if team.clock.time() - start > until:
                plan.update(on=False, reason='test over')
        team.pair.run, team.clock.sleep = run, sleep
        notice = mock.Mock()
        notice.poll.return_value, notice.stdout.read.return_value = None, ''
        self.notice = notice
        with mock.patch.object(subprocess, 'Popen', return_value=notice):
            team.relay.power_off()
        return calls, team.clock.time() - start

    def finished(self, shape):
        """A relay that ended by its agents' PAIR-DONE, with the shutdown chosen."""
        team = h.Team(self, shape, rules=13)
        team.ready()
        team.relay.status.update(mode='stopped', reason='done')
        team.relay.other_activity = lambda: []
        plan = {'on': True, 'since': team.clock.time(), 'due': None, 'reason': 'by you'}
        team.pair.shutdown_plan = lambda: dict(plan)
        team.pair.set_shutdown = lambda on, by='', reason='': plan.update(on=bool(on), reason=reason, due=None,
                                                                         since=team.clock.time())
        team.pair.set_shutdown_due = lambda due: plan.update(due=due) if plan['on'] else None
        team.pair.end_shutdown = h.ending(plan)
        return team, plan

    def paused(self, shape):
        team, worker = self.out(shape)
        team.later(6, steps=2)
        team.relay.other_activity = lambda: []
        plan = {'on': True, 'since': team.clock.time(), 'due': None, 'reason': 'by you'}
        team.pair.shutdown_plan = lambda: dict(plan)
        team.pair.set_shutdown = lambda on, by='', reason='': plan.update(on=bool(on), reason=reason, due=None,
                                                                         since=team.clock.time())
        team.pair.set_shutdown_due = lambda due: plan.update(due=due) if plan['on'] else None
        team.pair.end_shutdown = h.ending(plan)
        return team, plan

    def off(self):
        return os.environ.get('AGENT_PAIR_POWEROFF', 'systemctl poweroff').split()

    def put(self, team, folder, name, data):
        path = team.directory / folder / name
        path.parent.mkdir(exist_ok=True)
        path.write_text(json.dumps(data))
        return path

class SavedThenChecked(Countdowns):
    """The save may take two minutes: what comes in that time stops the power-off (decision: a-limit-with-a-known-end,
    2027-01-02). Beside a relay that stopped and beside one paused for usage."""

    def test_a_quiet_countdown_runs_900_seconds_saves_and_powers_off(self):
        for shape in SHAPES:
            for make in (self.finished, self.paused):
                with self.subTest((shape, make.__name__)):
                    team, plan = make(shape)
                    calls, took = self.countdown(team, plan)
                    self.assertEqual(calls[-1], self.off())
                    self.assertTrue(900 <= took < 930, took)
                    self.assertEqual((plan['on'], plan['reason']), (False, 'powered off'))

    def test_a_job_that_starts_during_the_save_gets_a_fresh_countdown_once_it_is_over(self):
        for make in (self.finished, self.paused):
            with self.subTest(make.__name__):
                team, plan = make('pair')
                jobs = []
                team.relay.other_activity = lambda: ['the job "train"'] if jobs and jobs.pop() else []
                calls, took = self.countdown(team, plan, during_save=lambda: jobs.extend([False, True]))
                self.assertEqual(calls.count(self.off()), 1)
                self.assertGreaterEqual(took, 1800)   # the whole fifteen minutes again after the job

    def test_a_cancel_during_the_save_keeps_the_pc_on(self):
        for make in (self.finished, self.paused):
            for how in ('control', 'notification', 'switch'):
                with self.subTest((make.__name__, how)):
                    team, plan = make('pair')

                    def cancel(team=team, plan=plan, how=how):
                        if how == 'control':
                            self.put(team, 'control', '1.json', {'command': 'shutdown-cancel'})
                        elif how == 'notification':
                            self.notice.poll.return_value, self.notice.stdout.read.return_value = 0, 'cancel\n'
                        else:
                            plan.update(on=False, reason='by you')   # switched off in another relay
                    calls, _ = self.countdown(team, plan, during_save=cancel)
                    self.assertNotIn(self.off(), calls)
                    self.assertFalse(plan['on'])
                    self.assertIn('Shutdown cancelled', team.strip())

    def test_a_newer_choice_during_the_save_is_kept_and_counted_down_anew(self):
        team, plan = self.finished('pair')
        calls, took = self.countdown(team, plan, during_save=lambda: plan.update(since=team.clock.time() + 1))
        self.assertEqual(calls.count(self.off()), 1)
        self.assertGreaterEqual(took, 1800)

    def test_a_click_or_an_event_during_the_save_goes_to_the_paused_relay(self):
        for folder, data in (('control', {'command': 'resume'}), ('events', {'hook_event_name': 'Stop', 'role': 'coder'})):
            with self.subTest(folder):
                team, plan = self.paused('pair')
                found = []
                calls, _ = self.countdown(team, plan, during_save=lambda: found.append(self.put(team, folder, '1.json', data)))
                self.assertNotIn(self.off(), calls)
                self.assertTrue(found[0].exists())
                self.assertEqual((plan['on'], plan['due']), (True, None))

    def test_a_failed_save_keeps_the_pc_on_and_never_overwrites_a_newer_choice(self):
        for newer in (False, True):
            with self.subTest(newer=newer):
                team, plan = self.finished('pair')
                calls = []

                def run(args, check=True, **kwargs):
                    calls.append(list(args))
                    if newer and len(calls) == 1:
                        plan.update(since=team.clock.time() + 1)
                    return type('Failed', (), {'stdout': '', 'stderr': 'no unit', 'returncode': 5})()
                team.pair.run, team.clock.sleep = run, team.clock.advance
                with mock.patch.object(subprocess, 'Popen', return_value=mock.Mock(**{'poll.return_value': None})):
                    team.relay.power_off()
                self.assertNotIn(self.off(), calls)
                self.assertEqual((len(calls), plan['on']), (2 if newer else 1, False))


class ClicksBesideAPausedRelay(Countdowns):
    """A cancel is the only thing the countdown uses up; the rest waits, in order, for the relay's own loop."""

    def test_what_came_with_a_cancel_stays(self):
        for other in ('resume', 'answer', 'stop'):
            for first in (True, False):
                for how in ('control', 'notification'):
                    with self.subTest((other, first, how)):
                        team, plan = self.paused('pair')
                        names = ('2.json', '1.json') if first else ('1.json', '2.json')
                        found = []

                        def click(team=team, how=how, names=names, found=found, other=other):
                            if self.notice.poll.return_value is None and not found and team.clock.time() - start > 60:
                                found.append(self.put(team, 'control', names[1], {'command': other, 'text': 'Yes.'}))
                                if how == 'control':
                                    self.put(team, 'control', names[0], {'command': 'shutdown-cancel'})
                                else:
                                    self.notice.poll.return_value, self.notice.stdout.read.return_value = 0, 'cancel\n'
                        start = team.clock.time()
                        calls, _ = self.countdown(team, plan, during_wait=click)
                        self.assertEqual((calls, plan['on']), ([], False))
                        self.assertEqual(sorted(p.name for p in (team.directory / 'control').glob('*.json')), [names[1]])

    def test_a_switch_on_clicked_before_a_cancel_does_not_come_back(self):
        team, plan = self.paused('pair')
        self.put(team, 'control', '1.json', {'command': 'shutdown-on'})
        self.put(team, 'control', '2.json', {'command': 'shutdown-cancel'})
        self.countdown(team, plan)
        self.assertEqual((plan['on'], list((team.directory / 'control').glob('*.json'))), (False, []))

    def test_a_relay_that_only_follows_leaves_the_leaders_deadline(self):
        team, plan = self.paused('pair')
        state = Path(os.environ['AGENT_PAIR_STATE'])
        state.mkdir(parents=True, exist_ok=True)
        with open(state / 'shutdown.leader', 'a') as leader:
            fcntl.flock(leader, fcntl.LOCK_EX | fcntl.LOCK_NB)      # another relay counts down
            plan['due'] = team.clock.time() + 500
            due = plan['due']
            self.countdown(team, plan, during_wait=lambda: self.put(team, 'control', '1.json', {'command': 'resume'}))
        self.assertEqual((plan['on'], plan['due']), (True, due))


class CodexWatched(Countdowns):
    """A joined Codex writes its events only when its watcher is polled."""

    class Watcher:
        def __init__(self, team, after):
            self.team, self.after, self.at, self.role = team, after, None, 'coder'

        def poll(self):
            self.at = self.at or self.team.clock.time()
            if self.after is not None and self.team.clock.time() - self.at >= self.after:
                self.after = None
                path = self.team.directory / 'events' / '1.json'
                path.write_text(json.dumps({'hook_event_name': 'UserPromptSubmit', 'role': 'coder'}))

    def test_a_turn_it_reports_stops_the_countdown_whether_this_relay_leads_or_follows(self):
        for follows in (False, True):
            with self.subTest(follows=follows):
                team, plan = self.paused('pair')
                team.relay.watchers = [self.Watcher(team, 5)]
                state = Path(os.environ['AGENT_PAIR_STATE'])
                state.mkdir(parents=True, exist_ok=True)
                with open(state / 'shutdown.leader', 'a') as leader:
                    if follows:
                        fcntl.flock(leader, fcntl.LOCK_EX | fcntl.LOCK_NB)
                    calls, took = self.countdown(team, plan)
                self.assertEqual((calls, plan['on']), ([], True))
                self.assertLess(took, 20)

    def test_no_countdown_while_a_members_turn_is_open(self):
        team, plan = self.paused('pair')
        team.hook('coder', 'UserPromptSubmit', prompt='Are you back?')
        team.step()
        self.assertEqual(team.status()['mode'], 'paused')
        self.assertFalse(team.route.outage_pause())
        team.hook('coder', 'Stop', last_assistant_message='Yes.')
        team.step()
        self.assertTrue(team.route.outage_pause())


class LongToolCall(Base):
    """A Claude turn inside one long command reports nothing and its screen may read as idle: its transcript shows the
    call with no result, so the turn is not over and nothing is typed into it."""

    def working(self, shape, rows):
        team = h.Team(self, shape, rules=12)
        team.ready()
        transcript = Path(team.base) / 'transcript.jsonl'
        transcript.write_text(''.join(json.dumps(row) + '\n' for row in rows))
        team.take('orchestrator', transcript_path=str(transcript), prompt_id='p1')
        for _ in range(2):
            team.later(301)
        return team

    def test_the_turn_stays_open_while_the_call_runs_and_no_longer(self):
        prompt = {'type': 'user', 'message': {'content': 'Do it.'}}
        call = {'type': 'assistant', 'message': {'content': [{'type': 'tool_use', 'id': 't1', 'name': 'Bash'}]}}
        other = {'type': 'assistant', 'message': {'content': [{'type': 'tool_use', 'id': 't2', 'name': 'Write'}]}}
        wrote = {'type': 'user', 'message': {'content': [{'type': 'tool_result', 'tool_use_id': 't2'}]}}
        ran = {'type': 'user', 'message': {'content': [{'type': 'tool_result', 'tool_use_id': 't1'}]}}
        queued = {'type': 'attachment', 'attachment': {'type': 'queued_command'}}
        ended = {'type': 'assistant', 'message': {'stop_reason': 'end_turn', 'content': [{'type': 'text', 'text': 'x'}]}}
        stopped = {'type': 'user', 'message': {'content': [{'type': 'text', 'text': '[Request interrupted by user]'}]}}
        cases = {'running': ([prompt, call], True), 'running beside a finished call': ([prompt, call, other, wrote, queued], True),
                 'returned': ([prompt, call, ran], False), 'ended': ([prompt, call, ran, ended], False),
                 'interrupted': ([prompt, call, stopped], False)}
        for shape in SHAPES:
            for name, (rows, runs) in cases.items():
                with self.subTest((shape, name)):
                    team = self.working(shape, rows)
                    self.assertEqual('orchestrator' in team.route.rec['turns'], runs, team.strip())
                    if runs:
                        team.later(1800)   # silent for longer than any call may run: the turn is closed after all
                        team.later(301)
                        self.assertNotIn('orchestrator', team.route.rec['turns'])


if __name__ == '__main__':
    unittest.main(verbosity=2)
