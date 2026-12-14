#!/usr/bin/env python3
"""The shutdown as the runtime runs it, for both shapes (release v4.0.1):

  - the switch is read before a step's events and tick, and the tick uses that reading (a blocking question expires
    under it in the same step: decision question-under-shutdown);
  - another relay waiting for the human keeps the PC on where it goes on by itself (every version 4 relay, four agents
    under any rules), and not where it parks (a pair under the older rules);
  - a Workspace save that fails, times out or cannot start keeps the PC on, and every way out of the countdown
    releases the leader lock, clears the countdown and leaves the switch off.

Nothing is powered off: the save and the power-off are stand-ins, the clock is fake.
Run: python3 tests/relay/runtime/test_shutdown.py (a staged home is made for it)."""
import fcntl
import json
import os
from pathlib import Path
import subprocess
import unittest
from unittest import mock

import runtime_harness as h

h.stage_or_rerun()

SHAPES = ('pair', 'four')


class LegacyTeam(h.Team):
    """A pair under the older rules in the same harness: its config names no protocol."""

    def write_config(self, task):
        super().write_config(task)
        path = self.directory / 'config.json'
        config = json.loads(path.read_text())
        config.pop('protocol', None)
        config['setup'] = {role: f'The pair brief for the {role}.' for role in self.roles}   # the older rules type it
        path.write_text(json.dumps(config))

    def open(self, revived=False):
        try:
            super().open(revived)
        except AttributeError as error:   # the older rules keep no journal for the harness to close
            if 'journal' not in str(error):
                raise
            self.seen = len(self.transport.pasted)


class Done:
    def __init__(self, stdout='', stderr='', returncode=0):
        self.stdout, self.stderr, self.returncode = stdout, stderr, returncode


def switchable(team):
    """The PC-wide switch as a dict the relay's stand-ins read and write; on, since the team's clock now."""
    plan = {'on': True, 'since': team.clock.time(), 'due': None, 'reason': 'by you'}
    team.pair.shutdown_plan = lambda: dict(plan)
    team.pair.set_shutdown = lambda on, by='', reason='': plan.update(on=bool(on), reason=reason, due=None)
    team.pair.set_shutdown_due = lambda due: plan.update(due=due) if plan['on'] else None
    return plan


class SwitchBeforeTick(unittest.TestCase):
    def test_the_switch_read_before_the_tick_is_the_one_the_tick_uses(self):
        for shape in SHAPES:
            with self.subTest(shape):
                team = h.Team(self, shape)
                team.ready()
                team.step()
                team.take('orchestrator')
                team.reply('orchestrator', 'PAIR-STUCK\nWhich database should the loader write to?')
                self.assertEqual(team.status()['mode'], 'waiting')
                self.assertFalse(team.status().get('shutdown'))
                switchable(team)
                team.clock.advance(31 * 60)
                team.step()        # one step: the switch is read, then the tick expires the question
                self.assertAlmostEqual(team.state.shutdown, team.clock.time() - 31 * 60, places=1)
                self.assertEqual(team.state.questions[1].state, 'expired')
                self.assertIn("Nobody answered the orchestrator's question", team.strip())


class OtherRelays(unittest.TestCase):
    def setUp(self):
        self.team = h.Team(self, 'pair')
        self.state = Path(os.environ['AGENT_PAIR_STATE'])
        self.panes = {}
        team = self.team

        def tmux(*args, check=True, **kwargs):
            if args[0] == 'display-message' and '#{@pair_dir}' in args:
                return Done(self.panes.get(args[args.index('-t') + 1], ''))
            return Done()
        team.pair.tmux = tmux
        team.relay.working_jobs = lambda: []

    def sibling(self, name, shape, protocol, mode, reason=''):
        folder = self.state / 'pairs' / name
        folder.mkdir(parents=True, exist_ok=True)
        pane = f'%{len(self.panes) + 50}'
        self.panes[pane] = str(folder)
        config = {'shape': shape, 'relay_pane': pane, 'folder': f'/work/{name}', **({'protocol': protocol} if protocol else {})}
        status = {'mode': mode, 'reason': reason, **({'protocol': 4} if protocol == 4 else {})}
        (folder / 'config.json').write_text(json.dumps(config))
        (folder / 'status.json').write_text(json.dumps(status))
        now = self.team.clock.time()
        os.utime(folder / 'status.json', (now, now))   # saved just now, by the relay's clock
        return folder

    def test_a_relay_waiting_for_the_human_counts_where_it_goes_on_by_itself(self):
        for shape, protocol, counted in (('pair', 4, True), ('four', 4, True), ('pair', None, False), ('four', 3, True)):
            with self.subTest((shape, protocol)):
                folder = self.sibling(f'{shape}-{protocol}', shape, protocol, 'waiting', 'needs you')
                found = self.team.relay.other_activity()
                self.assertEqual(bool(found), counted, found)
                for path in sorted(folder.iterdir()):
                    path.unlink()
                folder.rmdir()

    def test_an_idle_or_waiting_relay_of_either_revision_keeps_the_pc_waiting(self):
        """A relay of revision 2 nobody told to end, or one whose ending waits, still counts: silence never lets the PC
        power off (decision: relay-finish-v4-0-6)."""
        for shape in ('pair', 'four'):
            for rules in (None, 2):
                for mode, reason in (('running', ''), ('waiting', 'needs you')):
                    with self.subTest((shape, rules, mode)):
                        folder = self.sibling(f'{shape}-{rules}-{mode}', shape, 4, mode, reason)
                        if rules:
                            config = json.loads((folder / 'config.json').read_text())
                            (folder / 'config.json').write_text(json.dumps({**config, 'v4_rules': rules}))
                        self.assertTrue(self.team.relay.other_activity())
                        for path in sorted(folder.iterdir()):
                            path.unlink()
                        folder.rmdir()

    def test_one_relay_finished_and_one_blocked_in_either_order(self):
        for names in (('a-done', 'b-blocked'), ('b-done', 'a-blocked')):
            with self.subTest(names):
                done, blocked = names
                made = [self.sibling(done, 'pair', 4, 'stopped', 'done'),
                        self.sibling(blocked, 'pair', 4, 'waiting', 'needs you')]
                found = self.team.relay.other_activity()
                self.assertEqual(found, [f'the pair in /work/{blocked}'])
                for folder in made:
                    for path in sorted(folder.iterdir()):
                        path.unlink()
                    folder.rmdir()


class LegacyStatus(unittest.TestCase):
    def test_the_older_pairs_status_says_when_resume_has_something_to_do_each_time_it_is_saved(self):
        team = LegacyTeam(self, 'pair')
        for mode, resumable in (('running', False), ('paused', True), ('running', False), ('waiting', True)):
            team.relay.status['mode'] = mode
            team.relay.save()
            self.assertEqual(team.status()['resumable'], resumable, mode)
            self.assertNotIn('resumable', team.relay.status)   # the live status is never written into


class SaveBeforePowerOff(unittest.TestCase):
    CASES = {
        'failed': lambda: Done(stderr='Unit workspace-save.service not found.', returncode=5),
        'timeout': lambda: (_ for _ in ()).throw(subprocess.TimeoutExpired('save', 120)),
        'cannot start': lambda: (_ for _ in ()).throw(FileNotFoundError(2, 'No such file or directory', 'systemctl')),
        'saved': lambda: Done(),
    }

    def countdown(self, team, case):
        plan, calls = switchable(team), []
        save = os.environ.get('AGENT_PAIR_SAVE_COMMAND', 'true').split()

        def run(args, check=True, **kwargs):
            calls.append(list(args))
            return self.CASES[case]() if list(args) == save else Done()
        team.pair.run = run
        team.relay.other_activity = lambda: []
        team.clock.sleep = team.clock.advance          # the countdown passes in fake time
        notice = mock.Mock()                           # the countdown's desktop notice: never shown
        notice.poll.return_value, notice.stdout.read.return_value = 0, ''
        with mock.patch.object(subprocess, 'Popen', return_value=notice):
            team.relay.power_off()
        return plan, calls

    def leader_free(self, team):
        with open(Path(os.environ['AGENT_PAIR_STATE']) / 'shutdown.leader', 'a') as handle:
            try:
                fcntl.flock(handle, fcntl.LOCK_EX | fcntl.LOCK_NB)
            except OSError:
                return False
            fcntl.flock(handle, fcntl.LOCK_UN)
            return True

    def test_a_save_that_does_not_succeed_keeps_the_pc_on_under_every_kind_of_relay(self):
        poweroff = os.environ.get('AGENT_PAIR_POWEROFF', 'systemctl poweroff').split()
        for kind, make in (('legacy pair', lambda: LegacyTeam(self, 'pair')), ('v4 pair', lambda: h.Team(self, 'pair')),
                           ('v4 four', lambda: h.Team(self, 'four'))):
            for case in self.CASES:
                with self.subTest((kind, case)):
                    team = make()
                    plan, calls = self.countdown(team, case)
                    powered = poweroff in calls
                    self.assertEqual(powered, case == 'saved', calls)
                    self.assertFalse(plan['on'])                         # the switch is off either way
                    self.assertIsNone(team.relay.status.get('shutdown_due'))
                    self.assertTrue(self.leader_free(team))
                    if case != 'saved':
                        self.assertIn('The Workspace layout could not be saved, so the PC stays on', team.strip())
                        self.assertTrue(any('the PC stays on' in title for title, _ in team.notified), team.notified)


if __name__ == '__main__':
    unittest.main(verbosity=2)
