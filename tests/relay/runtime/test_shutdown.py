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
import sys
import tempfile
import types
import unittest
from unittest import mock

import runtime_harness as h

h.stage_or_rerun()

SHAPES = ('pair', 'four')


class Done:
    def __init__(self, stdout='', stderr='', returncode=0):
        self.stdout, self.stderr, self.returncode = stdout, stderr, returncode


def switchable(team):
    """The PC-wide switch as a dict the relay's stand-ins read and write; on, since the team's clock now."""
    plan = {'on': True, 'since': team.clock.time(), 'due': None, 'reason': 'by you'}
    team.pair.shutdown_plan = lambda: dict(plan)
    team.pair.set_shutdown = lambda on, by='', reason='': plan.update(on=bool(on), reason=reason, due=None)
    team.pair.set_shutdown_due = lambda due: plan.update(due=due) if plan['on'] else None
    team.pair.end_shutdown = h.ending(plan)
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
                self.assertIn("Unanswered: the orchestrator's question", team.strip())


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


class JobNames(unittest.TestCase):
    def test_the_list_of_what_keeps_the_pc_on_names_a_job_by_its_pane(self):
        """The label agent-budget read at launch, where the claim has one; else the typed name (decision:
        jobs-name-their-agent). For the pair, the three and the four alike: it is one line for the human."""
        for shape, role in (('pair', 'coder'), ('three', 'researcher'), ('four', 'auditor')):
            with self.subTest(shape):
                team = h.Team(self, shape)
                claim = {'pid': 7, 'what': 'train', 'started': '2027-01-01 15:04:00', 'agent': 'codex'}
                label = f'Workspace 1 · Agent 3 ({role})'
                team.relay.working_jobs = lambda: [dict(claim, label=label)]
                self.assertIn(f'the job "train" (PID 7, started 15:04 by {label})', team.relay.other_activity())
                team.relay.working_jobs = lambda: [claim]
                self.assertIn('the job "train" (PID 7, started 15:04 by codex)', team.relay.other_activity())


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
        for kind, make in (('pair', lambda: h.Team(self, 'pair')), ('four', lambda: h.Team(self, 'four'))):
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


class TheWaitingLine(unittest.TestCase):
    """The strip's line while the PC waits is written when the relays, chains or jobs waited for change, or when only
    working agents are left; an agent's turn starting or ending beside them writes nothing."""

    def test_only_a_real_change_writes_it_and_what_is_waited_for_does_not_change(self):
        pair, job, other = 'the pair in /work/a', 'the job "train" (PID 5)', 'the job "score" (PID 6)'
        claude, codex = 'Claude working in Agent 1', 'Codex working in Agent 2'
        checks = [[pair, claude], [pair], [pair, codex], [pair, job, other], [pair, other, job, claude], [job, claude],
                  [claude], [claude], [codex]]
        written = [checks[0], checks[3], checks[5], checks[6], checks[8]]
        for shape in ('pair', 'three', 'four'):
            with self.subTest(shape):
                team = h.Team(self, shape)
                switchable(team)
                calls, left = [], [list(found) for found in checks]
                team.pair.run = lambda args, **kwargs: calls.append(list(args)) or Done()
                team.relay.other_activity = lambda: left.pop(0) if left else []
                team.clock.sleep = team.clock.advance
                notice = mock.Mock()
                notice.poll.return_value, notice.stdout.read.return_value = 0, ''
                with mock.patch.object(subprocess, 'Popen', return_value=notice):
                    team.relay.power_off()
                line = 'The PC shuts down once the other work is done · '
                said = [row.split(line, 1)[1] for row in team.strip().splitlines() if line in row]
                self.assertEqual(said, ['; '.join(found) for found in written])
                self.assertEqual(left, [])                    # every finding was waited for, the countdown after them
                self.assertIn(os.environ.get('AGENT_PAIR_POWEROFF', 'systemctl poweroff').split(), calls)


class IdleJobMeasure(unittest.TestCase):
    """The idle-job check every relay shape runs (legacy Relay.working_jobs, under the pair, the three and the four): a
    job agent-budget placed in the pool is measured by its scope's processor counter, which keeps what exited children
    used; any other by its live process tree (decision: jobs-in-a-measured-pool, its update for v4.2.2). Staged claims,
    run records and a stand-in control group tree; the process table and the clock are fakes."""
    RUN = '0123456789ab'
    UNIT = f'agentjob-{RUN}.scope'

    def setUp(self):
        h.load()
        self.shutdown, self.system = sys.modules['wb_relay.shutdown'], sys.modules['wb_relay.system']
        self.runtime = sys.modules['wb_relay.shared.runtime']
        work = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.claims, self.runs, self.root = work / 'agent-claims', work / 'agent-budget-runs', work / 'cgroup'
        self.claims.mkdir()
        (self.runs / 'active').mkdir(parents=True)
        uid = os.getuid()
        self.pool = self.root / f'user.slice/user-{uid}.slice/user@{uid}.service' / 'agentjobs.slice'
        self.pool.mkdir(parents=True)
        self.clock, self.table, self.said = h.Clock(), {}, []
        for name, value in (('CLAIMS', self.claims), ('RUNS', self.runs), ('CGROUP_ROOT', self.root),
                            ('SLICE', 'agentjobs.slice'), ('process_table', lambda: dict(self.table))):
            self.enterContext(mock.patch.object(self.shutdown, name, value))
        self.enterContext(mock.patch.object(self.system, 'time', self.clock))
        self.relay = types.SimpleNamespace(say=lambda title, kind, detail='': self.said.append((title, detail)))

    def claim(self, pid=700, start=1234, what='train'):
        (self.claims / f'{pid}.claim').write_text(json.dumps({'agent': 'claude', 'pid': pid, 'start': start,
                                                               'what': what}))

    def record(self, pid=700, start=1234, run=RUN, unit=UNIT, placement='pool'):
        (self.runs / 'active' / f'{pid}.json').write_text(json.dumps({'pid': pid, 'start': start, 'run': run,
                                                                       'placement': placement, 'unit': unit}))

    def counter(self, usec, unit=UNIT):
        (self.pool / unit).mkdir(exist_ok=True)
        (self.pool / unit / 'cpu.stat').write_text(f'usage_usec {usec}\nuser_usec 0\nsystem_usec 0\n')

    def tree(self, ticks, child=None):
        """The wrapper 700 (start 1234) with ticks of its own, and a child 701 holding child ticks while it lives."""
        self.table = {700: (1, 1234, ticks)}
        if child is not None:
            self.table[701] = (700, 1300, child)

    def working(self):
        return [job['what'] for job in self.runtime.Relay.working_jobs(self.relay)]

    def jobs(self):
        return self.shutdown.budget_jobs()

    def minutes(self, count):
        self.clock.advance(count * 60)

    def test_a_job_whose_tree_shrinks_while_its_scope_counter_rises_keeps_the_pc_on(self):
        self.claim()
        self.record()
        self.tree(5, child=900)
        self.counter(9_000_000)
        self.assertEqual(self.working(), ['train'])
        for usec in (10_100_000, 11_200_000, 12_300_000):     # its worker exited; a new one used 1.1 s each time
            self.minutes(10)
            self.tree(5, child=40)
            self.counter(usec)
            self.assertEqual(self.working(), ['train'])
        self.assertEqual(self.said, [])
        self.assertEqual({(j['source'], j['unit']) for j in self.jobs()}, {('scope', self.UNIT)})

    def test_a_child_gone_between_polls_does_not_reset_or_age_a_scope_job(self):
        self.claim()
        self.record()
        self.tree(5, child=900)
        self.counter(1_000_000)
        self.working()
        self.minutes(8)
        self.tree(5)                     # the child is gone from the tree; its time stays in the scope's counter
        self.counter(1_600_000)
        self.assertEqual(self.working(), ['train'])
        self.minutes(8)
        self.counter(2_100_000)          # 1.1 s since the first reading: the fifteen minutes start again here
        self.assertEqual(self.working(), ['train'])
        self.minutes(14)
        self.assertEqual(self.working(), ['train'])

    def test_a_flat_counter_ages_out_once_with_its_sentence(self):
        self.claim()
        self.record()
        self.tree(5, child=900)
        self.counter(5_000_000)
        self.assertEqual(self.working(), ['train'])
        self.minutes(10)
        self.counter(5_900_000)          # 0.9 s: not one second
        self.tree(5, child=990)          # the tree moved a full second, which a scope job never counts
        self.assertEqual(self.working(), ['train'])
        self.minutes(6)
        self.assertEqual(self.working(), [])
        self.assertEqual(self.working(), [])
        self.assertEqual(len(self.said), 1)
        title, detail = self.said[0]
        self.assertEqual(title, 'A job no longer keeps the PC on')
        self.assertTrue(detail.endswith('No processor time of one second was detected for this job in 15 minutes.'),
                        detail)

    def test_without_scope_evidence_the_tree_is_measured(self):
        cases = {'no record': {}, 'stale pid': {'start': 999}, 'outside the pool': {'placement': 'outside'},
                 'wrong unit': {'unit': 'agentjob-ffffffffffff.scope'}, 'bad run id': {'run': '../../x', 'unit':
                 'agentjob-../../x.scope'}}
        for name, change in cases.items():
            with self.subTest(name):
                for path in self.runs.joinpath('active').glob('*.json'):
                    path.unlink()
                if name != 'no record':
                    self.record(**change)
                self.claim()
                self.tree(5)
                self.counter(1)
                self.assertEqual([(j['source'], j['unit'], j['usage']) for j in self.jobs()], [('tree', None, 5)])

    def test_an_older_claim_without_a_start_is_measured_by_its_tree(self):
        (self.claims / '700.claim').write_text(json.dumps({'agent': 'claude', 'pid': 700, 'what': 'old'}))
        self.record()
        self.counter(1)
        self.tree(5)
        self.assertEqual([j['source'] for j in self.jobs()], ['tree'])

    def test_an_unreadable_counter_of_a_pool_job_keeps_the_pc_on_said_once(self):
        self.claim()
        self.record()
        self.tree(5)
        self.assertEqual([j['source'] for j in self.jobs()], ['unreadable'])     # no cpu.stat at all
        for _ in range(3):
            self.assertEqual(self.working(), ['train'])
            self.minutes(20)
        self.assertEqual([t for t, _ in self.said], ['A job keeps the PC on'])
        (self.pool / self.UNIT).mkdir()
        (self.pool / self.UNIT / 'cpu.stat').write_text('user_usec 4\n')          # a counter file without the field
        self.assertEqual([j['source'] for j in self.jobs()], ['unreadable'])
        outside = self.root / 'elsewhere.scope'
        outside.mkdir()
        (outside / 'cpu.stat').write_text('usage_usec 99\n')
        (self.pool / self.UNIT / 'cpu.stat').unlink()
        (self.pool / self.UNIT).rmdir()
        (self.pool / self.UNIT).symlink_to(outside)                              # a unit that leads out of the pool
        self.assertEqual([j['source'] for j in self.jobs()], ['unreadable'])

    def test_a_source_switch_or_a_counter_going_back_starts_the_time_again(self):
        self.claim()
        self.tree(500)
        self.assertEqual(self.working(), ['train'])           # measured by its tree first
        self.minutes(14)
        self.record()
        self.counter(10)                                     # now by its scope: a new measure, a new fifteen minutes
        self.assertEqual(self.working(), ['train'])
        self.minutes(14)
        self.assertEqual(self.working(), ['train'])
        self.counter(5)                                      # backwards (a new scope under the same name)
        self.assertEqual(self.working(), ['train'])
        self.minutes(14)
        self.assertEqual(self.working(), ['train'])
        self.minutes(2)
        self.assertEqual(self.working(), [])
        self.assertEqual(len(self.said), 1)


if __name__ == '__main__':
    unittest.main(verbosity=2)
