#!/usr/bin/env python3
"""What version 4 takes from the runtime every relay shares, driven through a version 4 relay: the stall watch on a
screen that froze, the error read off Codex's screen and the retry limit, a member that quit, crashed or came back, and
Keep the PC on during the countdown.

Run: python3 tests/relay/runtime/test_shared.py (a staged home is made for it), in seconds."""
import json
import os
from pathlib import Path
import re
import subprocess
import sys
import types
import unittest
from unittest import mock

import runtime_harness as h

h.stage_or_rerun()

SHAPES = ('pair', 'four')
WORKER = {'pair': 'coder', 'four': 'researcher'}
USAGE_LIMIT = "You've hit your usage limit. Upgrade to Pro or try again at 3:05 AM."


def refuse():
    raise ConnectionRefusedError(111, 'no Codex server in a test')


def settings():
    return sys.modules['wb_relay.shared.settings']


class Shared(unittest.TestCase):
    def setUp(self):
        self.pair = h.load()

    def working(self, shape='pair', agent='claude', marker='MARK-REQ'):
        """A relay of the shape with a request to the worker typed and its relay turn running."""
        worker = WORKER[shape]
        team = h.Team(self, shape, pair=self.pair, agents={worker: agent})
        team.pair.codex_server = refuse
        team.ready()
        team.step()
        team.take('orchestrator')
        team.reply('orchestrator', f'PAIR-REQUEST {worker}\nCount the rows. {marker}')
        team.step()
        team.take(worker)
        return team, worker

    def escapes(self, team, role):
        return [key for to, key in team.transport.keys if to == role and key == 'Escape']

    def freeze(self, team, worker, seconds=None):
        """The worker's screen shows a running turn and does not change for STUCK_SECONDS."""
        team.busy.add(worker)
        team.later(30)
        team.later((seconds or settings().STUCK_SECONDS) + 30)


class FrozenScreen(Shared):
    def test_a_busy_screen_that_froze_gets_esc_and_the_turn_is_closed_once_it_stops(self):
        for shape in SHAPES:
            with self.subTest(shape):
                team, worker = self.working(shape)
                self.freeze(team, worker)
                self.assertEqual(len(self.escapes(team, worker)), 1)
                self.assertIn('stopping that step', team.strip())
                team.busy.clear()
                team.later(30)
                self.assertNotIn(worker, team.route.rec['turns'])
                self.assertEqual(team.attempts(worker)[-1]['state'], 'interrupted')
                self.assertEqual(team.item('MARK-REQ').state, 'open')

    def test_a_screen_that_still_changes_is_left_alone(self):
        team, worker = self.working()
        team.pair.screen_print = lambda pane: str(team.clock.time())
        self.freeze(team, worker)
        self.assertEqual(self.escapes(team, worker), [])
        self.assertIn(worker, team.route.rec['turns'])

    def test_tool_calls_keep_a_still_screen_alive(self):
        team, worker = self.working()
        team.busy.add(worker)
        beat = team.directory / f'heartbeat-{worker}'
        beat.touch()
        for _ in range(int(settings().STUCK_SECONDS / 60) + 3):
            os.utime(beat, (team.clock.time(),) * 2)   # a tool call's hook touches it
            team.later(60)
        self.assertEqual(self.escapes(team, worker), [])
        self.assertIn(worker, team.route.rec['turns'])

    def test_work_with_no_running_line_on_screen_gets_no_note(self):
        for shape in SHAPES:
            with self.subTest(shape):
                team, worker = self.working(shape)
                beat = team.directory / f'heartbeat-{worker}'
                beat.touch()
                typed = len(team.attempts(worker))
                for _ in range(int(settings().ENDED_SECONDS / 10) + 6):
                    os.utime(beat, (team.clock.time(),) * 2)
                    team.later(10)
                self.assertIn(worker, team.route.rec['turns'])
                self.assertEqual(len(team.attempts(worker)), typed)

    def test_codex_reporting_the_interrupt_closes_the_turn(self):
        team, worker = self.working(agent='codex')
        self.freeze(team, worker)
        self.assertEqual(len(self.escapes(team, worker)), 1)
        team.hook(worker, 'Interrupt')
        team.step()
        self.assertNotIn(worker, team.route.rec['turns'])
        self.assertIn(f"The {worker}'s turn was interrupted.", team.strip())

    def test_the_esc_mark_of_a_turn_that_ended_another_way_never_closes_the_next_one(self):
        team, worker = self.working()
        self.freeze(team, worker)
        team.busy.clear()
        team.reply(worker, f'PAIR-REPLY #{team.item("MARK-REQ").number}\nForty.')   # it ended before the watch looked
        team.step()
        team.take('orchestrator')
        team.reply('orchestrator', f'PAIR-REQUEST {worker}\nAnd the columns. MARK-TWO')
        team.step()
        team.take(worker)
        team.busy.add(worker)
        team.later(30, steps=2)
        self.assertIn(worker, team.route.rec['turns'])
        self.assertEqual(team.attempts(worker)[-1]['state'], 'started')


class FailedTurns(Shared):
    def test_an_error_on_codexs_screen_fails_the_turn_and_it_is_tried_again(self):
        for shape in SHAPES:
            with self.subTest(shape):
                team, worker = self.working(shape, agent='codex')
                team.pair.screen_error = lambda pane: USAGE_LIMIT
                team.later(30)
                team.later(settings().ENDED_SECONDS + 30)   # Codex calls no hook for a failed turn
                self.assertNotIn(worker, team.route.rec['turns'])
                team.pair.screen_error = lambda pane: ''
                team.new()
                team.later(301, steps=2)
                retry = team.new(worker)
                self.assertEqual(len(retry), 1, retry)
                self.assertIn('stopped on an error (rate_limit)', retry[0])

    def test_errors_that_keep_coming_are_tried_three_times_and_then_wait_for_you(self):
        team, worker = self.working()
        for wait in (60, 180, 600):
            team.hook(worker, 'StopFailure', error='server_error')
            team.step()
            team.new()
            team.later(wait + 1, steps=2)
            retry = team.new(worker)
            self.assertEqual(len(retry), 1, (wait, retry))
            team.take(worker, text=retry[0])
        team.hook(worker, 'StopFailure', error='server_error')
        team.step()
        self.assertIn('that waiting cannot cure', team.strip())
        team.new()
        team.later(3600, steps=2)
        self.assertFalse(any('stopped on an error' in text for text in team.new(worker)))


class MembersThatLeave(Shared):
    def at_a_shell(self, team, worker):
        """The worker's pane is back at a shell, with no agent under it."""
        gone = team.relay.panes[worker]
        team.pair.pane_info = lambda pane: {'pane_current_command': 'bash' if pane == gone else 'claude',
                                            'pane_id': pane, '@name': '', 'pane_title': ''}
        team.pair.running_agent = lambda info: '' if info['pane_current_command'] == 'bash' else 'claude'

    def respawns(self, team):
        return [args for args in team.transport.other if args[0] == 'respawn-pane']

    def test_a_joined_claude_that_quit_stops_the_relay_once_its_pane_shows_it(self):
        for shape in SHAPES:
            with self.subTest(shape):
                team, worker = self.working(shape)
                team.hook(worker, 'SessionEnd', reason='prompt_input_exit')
                team.step()
                team.later(5)
                self.assertEqual(team.status()['mode'], 'running')   # still there: not gone yet
                self.at_a_shell(team, worker)
                team.later(5)
                self.assertEqual((team.status()['mode'], team.status()['reason']), ('stopped', f'{worker} exited'))
                self.assertEqual(self.respawns(team), [])

    def test_a_joined_claude_back_at_its_shell_without_quitting_is_restarted_on_its_conversation(self):
        for shape in SHAPES:
            with self.subTest(shape):
                team, worker = self.working(shape)
                team.pair.memory_available = lambda: 8 * 1024 ** 3
                self.at_a_shell(team, worker)
                team.later(5)
                self.assertEqual(len(self.respawns(team)), 1, team.strip())
                self.assertIn(f'--resume session-{worker}', self.respawns(team)[0][-1])
                self.assertEqual(team.status()['mode'], 'running')
                self.assertNotIn(worker, team.route.rec['turns'])

    def test_a_restarted_codex_that_reports_its_start_late_keeps_its_step(self):
        team, worker = self.working(agent='codex')
        team.relay.attached[worker] = False   # a launched Codex: the relay may restart it
        team.pair.memory_available = lambda: 8 * 1024 ** 3
        team.hook(worker, 'Exited', returncode=-9)
        team.step()
        self.assertEqual(len(self.respawns(team)), 1, team.strip())
        number = team.item('MARK-REQ').number
        team.new()
        team.later(31, steps=2)                # Codex says nothing until its first message arrives
        team.later(31, steps=2)
        carried_on = team.new(worker)
        self.assertEqual(len(carried_on), 1, carried_on)
        team.hook(worker, 'SessionStart', source='resume')   # only now
        team.step()
        self.assertIn(f'The {worker} is back.', team.strip())
        self.assertNotIn('switched to another conversation', team.strip())
        team.take(worker, text=carried_on[0])
        team.reply(worker, f'PAIR-REPLY #{number}\nForty.')
        self.assertEqual(team.item('MARK-REQ').state, 'answered')

    def test_nothing_is_queued_for_a_joined_codex_that_quit(self):
        worker = WORKER['pair']
        team = h.Team(self, 'pair', pair=self.pair, agents={worker: 'codex'})
        team.pair.codex_server = refuse
        team.ready()
        team.step()
        team.take('orchestrator')
        runs, tmux = [], team.pair.tmux
        team.pair.run = lambda args, **kwargs: runs.append(args)
        team.pair.binary = lambda name: '/fake/' + name
        team.relay.watching[worker] = types.SimpleNamespace(role=worker, thread='thread-1', poll=lambda: None)

        def at_a_shell(*args, **kwargs):
            found = tmux(*args, **kwargs)
            if args[0] == 'display-message' and '#{pane_current_command}' in args and team.relay.panes[worker] in args:
                found.stdout = 'bash'
            return found
        team.pair.tmux = at_a_shell
        team.reply('orchestrator', f'PAIR-REQUEST {worker}\nCount the rows.')
        team.step()
        self.assertEqual((team.status()['mode'], team.status()['reason']), ('stopped', f'{worker} is not running'))
        self.assertEqual(runs, [])


class WhatIsCarried(Shared):
    def test_a_long_message_travels_as_a_file_and_arrives_whole(self):
        for shape in SHAPES:
            with self.subTest(shape):
                team, worker = self.working(shape)
                body = 'A long report. ' * 3000 + 'MARK-END'
                team.reply(worker, f'PAIR-REPLY #{team.item("MARK-REQ").number}\n{body}')
                team.step()
                typed = team.last('orchestrator')
                self.assertIn('saved to a file', typed)
                self.assertNotIn('MARK-END', typed)
                saved = Path(next(line for line in typed.splitlines() if line.endswith('.md')))
                self.assertIn('MARK-END', saved.read_text())

    def test_after_the_relay_is_done_nothing_an_agent_says_is_passed_on(self):
        for shape in SHAPES:
            with self.subTest(shape):
                team, worker = self.working(shape)
                team.reply(worker, f'PAIR-REPLY #{team.item("MARK-REQ").number}\nForty.')
                team.step()
                team.take('orchestrator')
                team.reply('orchestrator', 'PAIR-DONE\nAll checked.')
                team.step()
                self.assertEqual((team.status()['mode'], team.status()['reason']), ('stopped', 'done'))
                team.step(3)   # the farewell goes out
                team.new()
                team.take(worker, text='One more question.')
                team.reply(worker, 'PAIR-FYI orchestrator\nMARK-AFTER')
                team.step(3)
                self.assertFalse(any('MARK-AFTER' in text for text in team.typed()))


class MarksOnTheStrip(Shared):
    def test_the_strip_drops_bold_marks_and_the_files_keep_them(self):
        for shape in ('pair', 'three', 'four'):
            with self.subTest(shape):
                team = h.Team(self, shape, pair=self.pair)
                team.ready()
                team.step()
                team.take('orchestrator')
                team.reply('orchestrator', 'PAIR-NOTE\nThe **export** is slow, f(**kwargs). MARK-N')
                team.step()
                shown = re.sub(r'\x1b\[[0-9;]*m', '', (team.directory / 'relay.ansi').read_text())
                self.assertIn('The export is slow, f(**kwargs). MARK-N', shown)      # only the marks are dropped
                self.assertIn('**export**', team.strip())                                     # relay.log as written
                self.assertIn('**export**', (team.directory / 'notes.md').read_text())


class TheRelaysState(Shared):
    def test_an_agent_sees_its_own_relay(self):
        for shape in SHAPES:
            with self.subTest(shape):
                team, worker = self.working(shape)
                env = {k: v for k, v in os.environ.items() if k not in ('TMUX', 'TMUX_PANE')}
                env.update(AGENT_PAIR_DIR=str(team.directory), AGENT_PAIR_ROLE=worker)
                command = [str(h.stage_or_rerun() / '.local/bin/agent-pair'), 'status']
                shown = subprocess.run(command, env=env, capture_output=True, text=True, timeout=10)
                self.assertEqual(shown.returncode, 0, shown.stderr)
                self.assertIn(f'you are the {worker}', shown.stdout)
                self.assertIn(f'{worker.title()} (you): ', shown.stdout)
                raw = subprocess.run(command + [str(team.directory), '--json'], env=env, capture_output=True, text=True,
                                     timeout=10)
                self.assertEqual(json.loads(raw.stdout)['mode'], 'running')


class ControlsNeedARelay(Shared):
    def test_a_folder_that_holds_no_relay_is_refused_and_nothing_is_written(self):
        program = str(h.stage_or_rerun() / '.local/bin/agent-pair')
        env = {k: v for k, v in os.environ.items() if k not in ('TMUX', 'TMUX_PANE', 'AGENT_PAIR_DIR', 'AGENT_PAIR_ROLE')}
        for shape in ('pair', 'three', 'four'):
            with self.subTest(shape):
                team = h.Team(self, shape, pair=self.pair)
                relay_id = json.loads((team.directory / 'config.json').read_text())['id']
                (team.base / 'words.txt').write_text('March.')
                here = team.base / 'elsewhere'
                here.mkdir()
                for args in (['pause', relay_id], ['resume', relay_id], ['stop', relay_id], ['end', relay_id],
                             ['cancel-shutdown', relay_id], ['control', relay_id, 'resume'],
                             ['control', relay_id, 'answer', '--text-file', str(team.base / 'words.txt')]):
                    done = subprocess.run([program, *args], cwd=here, env=env, capture_output=True, text=True, timeout=20)
                    self.assertEqual((done.returncode, done.stderr),
                                     (1, f"agent-pair: No relay is in {relay_id}: give the relay's folder.\n"), args)
                    self.assertEqual(list(here.iterdir()), [], args)
                done = subprocess.run([program, 'pause', str(team.directory)], cwd=here, env=env, capture_output=True,
                                      text=True, timeout=20)
                self.assertEqual((done.returncode, done.stderr), (0, ''))
                self.assertEqual(len(list((team.directory / 'control').glob('*.json'))), 1)


class KeepThePcOn(Shared):
    def countdown(self, team, press):
        """The relay's countdown with stand-ins for the switch, the notification and the power-off; press(notice) is the
        person, once the warning is up."""
        plan = {'on': True, 'since': team.clock.time(), 'due': None, 'reason': 'by you'}
        team.pair.shutdown_plan = lambda: dict(plan)
        team.pair.set_shutdown = lambda on, by='', reason='': plan.update(on=bool(on), reason=reason, due=None)
        team.pair.set_shutdown_due = lambda due: plan.update(due=due) if plan['on'] else None
        team.pair.end_shutdown = h.ending(plan)
        calls = []
        team.pair.run = lambda args, **kwargs: calls.append(list(args)) or types.SimpleNamespace(
            stdout='', stderr='', returncode=0)
        team.relay.other_activity = lambda: []
        team.clock.sleep = team.clock.advance
        notice = mock.Mock()
        notice.poll.return_value = None

        def warned(*args, **kwargs):
            press(notice)
            return notice
        with mock.patch.object(subprocess, 'Popen', side_effect=warned):
            team.relay.power_off()
        return plan, calls

    def test_the_notifications_button_and_the_menus_control_both_keep_the_pc_on(self):
        poweroff = os.environ.get('AGENT_PAIR_POWEROFF', 'systemctl poweroff').split()
        for shape in SHAPES:
            for how in ('button', 'control'):
                with self.subTest((shape, how)):
                    team = h.Team(self, shape, pair=self.pair)

                    def press(notice, team=team, how=how):
                        if how == 'button':
                            notice.poll.return_value, notice.stdout.read.return_value = 0, 'cancel\n'
                        else:
                            team.pair.send_control(team.directory, 'shutdown-cancel')
                    plan, calls = self.countdown(team, press)
                    self.assertFalse(plan['on'])
                    self.assertNotIn(poweroff, calls)
                    self.assertIn('Shutdown cancelled', team.strip())
                    self.assertIsNone(team.relay.status.get('shutdown_due'))


if __name__ == '__main__':
    unittest.main(verbosity=2)
