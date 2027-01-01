#!/usr/bin/env python3
"""A usage limit whose end is known, through the real version 4 runtime (revision 12, decision: a-limit-with-a-known-end),
in the pair, the three and the four: the vendors' words arrive in their own hook events, the relay says who is out and
until when, pauses without keeping the PC on, starts the countdown where the shutdown is chosen and lets a click or an
event stop it. Run: tests/run.py relay-runtime, or this file directly."""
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
        team = h.Team(self, shape, rules=12)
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
