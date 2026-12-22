#!/usr/bin/env python3
"""tests/run.py --lanes, --scripts and --serial, and tools/ci/lanes.py (decision: release-gate-in-lanes): whole scripts
run side by side in child runners of their own and give the results of a serial run, test by test; a lane's cleanup
never ends a sibling's processes; what a dead lane left is found by its marker and its registered groups; a signal ends
every lane; a lost or wrong record fails its script. The made-up scripts run in real child runners (CHILD_PATCH gives
the children the made-up tables). Helpers are known by their pid and start time, never by a sleep's length.
Run: tests/run.py tooling (or run this file directly)."""
import contextlib
from collections import Counter
import io
import json
import os
from pathlib import Path
import re
import shutil
import signal
import subprocess
import sys
import tempfile
import time
import unittest
from unittest import mock

TESTS = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(TESTS))
sys.path.insert(0, str(TESTS.parent / 'tools/ci'))
import lanes  # noqa: E402
import reaper  # noqa: E402
import run  # noqa: E402
import support  # noqa: E402

support.home()

HEAD = f'import os, sys, time\nsys.path.insert(0, {str(TESTS)!r})\nimport support\nsupport.home()\n'
# Notes a process's identity (pid and start time) in the run's helper file.
NOTE = '''
def note(pid, what):
    with open(f'/proc/{pid}/stat') as stat:
        started = stat.read().rsplit(')', 1)[1].split()[19]
    with open(HELPERS, 'a') as file:
        file.write(f'{what} {pid} {started}\\n')
'''
# Some outcomes, and a short wait so that two lanes overlap.
QUICK = HEAD + '''import unittest
class Quick(unittest.TestCase):
    def test_pass(self):
        time.sleep(1.5)
    @unittest.skip('a made-up reason')
    def test_skip(self):
        pass
    @unittest.expectedFailure
    def test_known_fault(self):
        self.fail('known')
    def test_subtests(self):
        for n in (1, 2):
            with self.subTest(n=n):
                self.assertTrue(n)
unittest.main()
'''
# Starts a helper in its group and one that left the group with the run's environment, then ends: the lane's own
# cleanup must end both.
LEAVER = HEAD + NOTE + '''import subprocess, unittest
class Leaves(unittest.TestCase):
    def test_leaves_two(self):
        note(subprocess.Popen([sys.executable, '-c', 'import time; time.sleep(600)']).pid, 'leaver-group')
        note(subprocess.Popen([sys.executable, '-c', 'import time; time.sleep(600)'], start_new_session=True).pid,
             'leaver-left')
unittest.main()
'''
# A helper of its own lives through the sibling lane's cleanups, and is ended by this script itself.
STEADY = HEAD + NOTE + '''import subprocess, unittest
class Steady(unittest.TestCase):
    def test_its_helper_lives_through_the_other_lane(self):
        helper = subprocess.Popen([sys.executable, '-c', 'import time; time.sleep(600)'])
        note(helper.pid, 'steady')
        with open(f'/proc/{helper.pid}/stat') as stat:
            before = stat.read()
        time.sleep(WAIT)
        self.assertIsNone(helper.poll(), 'a sibling lane ended this lane\\'s helper')
        with open(f'/proc/{helper.pid}/stat') as stat:
            self.assertEqual(stat.read().split()[21], before.split()[21])
        helper.kill()
        helper.wait()
unittest.main()
'''
# Leaves a helper that kept its group but shed the marker and one that left its group but kept it, then kills its own
# lane runner: the parent must find and end both.
DIES = HEAD + NOTE + '''import signal, subprocess
bare = {'PATH': os.environ['PATH']}
note(subprocess.Popen([sys.executable, '-c', 'import time; time.sleep(600)'], env=bare).pid, 'dies-group')
note(subprocess.Popen([sys.executable, '-c', 'import time; time.sleep(600)'], start_new_session=True).pid, 'dies-left')
os.kill(os.getppid(), signal.SIGKILL)
'''
# Two tests that each start helpers that hide, say so, and wait to be stopped: split over two shards.
HOLDS = HEAD + NOTE + '''import subprocess, unittest
class Hold(unittest.TestCase):
    def hold(self, name):
        bare = {'PATH': os.environ['PATH']}
        note(subprocess.Popen([sys.executable, '-c', 'import time; time.sleep(600)'], start_new_session=True).pid,
             name + '-left')
        note(subprocess.Popen([sys.executable, '-c', 'import time; time.sleep(600)'], env=bare).pid, name + '-group')
        time.sleep(600)
    def test_a(self):
        self.hold('hold-a')
    def test_b(self):
        self.hold('hold-b')
unittest.main()
'''
# Exits 0 and prints a PASS line, but leaves no record.
NO_RECORD = HEAD + "print('PASS: everything was fine')\n"
# Runs test_a where it was given test_b: each shard runs one test, so the counts agree, but b never ran and a twice.
SWAPS = HEAD + '''import unittest
class Two(unittest.TestCase):
    def test_a(self):
        pass
    def test_b(self):
        pass
sys.argv[1:] = ['Two.test_a' if name == 'Two.test_b' else name for name in sys.argv[1:]]
unittest.main()
'''


def alive(identity):
    """Whether the process noted as (pid, start ticks) still runs."""
    proc = reaper.read(identity[0])
    return proc is not None and proc.started == identity[1]


class Made(unittest.TestCase):
    """Made-up suites in a scratch folder, through tests/run.py; its children get the same tables."""

    def setUp(self):
        self.folder = Path(tempfile.mkdtemp(prefix='lanes-'))
        self.addCleanup(shutil.rmtree, self.folder, ignore_errors=True)
        self.addCleanup(self.end_helpers)
        self.helpers = self.folder / 'helpers'

    def script(self, name, text, wait=4):
        path = self.folder / f'{name}.py'
        path.write_text(text.replace('HELPERS', repr(str(self.helpers))).replace('WAIT', str(wait)))
        return str(path)

    def noted(self):
        """{what: (pid, start ticks)} of the helpers the made-up scripts noted."""
        lines = self.helpers.read_text().splitlines() if self.helpers.exists() else []
        return {what: (int(pid), int(started)) for what, pid, started in (line.split() for line in lines)}

    def end_helpers(self):
        for identity in self.noted().values():
            if alive(identity):
                with contextlib.suppress(OSError):
                    os.kill(identity[0], signal.SIGKILL)

    def tables(self, suites, lanes_, shardable=(), printed=()):
        return {'SUITES': suites, 'LANES': lanes_, 'SHARDABLE': tuple(shardable), 'OPTIONAL_SKIPS': {},
                'COUNTED_FROM_OUTPUT': tuple(printed)}

    def patch_lines(self, tables):
        return tuple(f'run.{name} = {value!r}' for name, value in tables.items())

    def run_main(self, tables, *options):
        """(exit status, printed text, the report) for run.main() in this process, its lanes in real children."""
        report = self.folder / f'report-{len(list(self.folder.glob("report-*")))}.json'
        out = io.StringIO()
        saved = os.dup(2)
        self.addCleanup(os.close, saved)
        with contextlib.ExitStack() as stack:
            for name, value in tables.items():
                stack.enter_context(mock.patch.object(run, name, value))
            stack.enter_context(mock.patch.object(run, 'CHILD_PATCH', self.patch_lines(tables)))
            stack.enter_context(contextlib.redirect_stdout(out))
            with open(os.devnull, 'w') as nowhere:
                os.dup2(nowhere.fileno(), 2)
                try:
                    code = run.main(['--report', str(report), *options])
                finally:
                    os.dup2(saved, 2)
        return code, out.getvalue(), json.loads(report.read_text())

    def run_apart(self, tables, *options):
        """The runner as a process of its own on the made-up tables: (Popen, the lines it printed so far)."""
        boot = '; '.join(['import sys', f'sys.path.insert(0, {str(TESTS)!r})', 'import run',
                          *self.patch_lines(tables), *(f'run.CHILD_PATCH = {self.patch_lines(tables)!r}',),
                          f'sys.exit(run.main({list(options)!r}))'])
        process = subprocess.Popen([sys.executable, '-c', boot], stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                                   text=True, start_new_session=True)
        self.addCleanup(lambda: process.poll() is None and os.killpg(process.pid, signal.SIGKILL))
        return process

    def wait_for(self, check, seconds=60, what=''):
        deadline = time.monotonic() + seconds
        while not check():
            if time.monotonic() > deadline:
                self.fail(f'waited {seconds} s for {what}')
            time.sleep(0.1)


class SideBySide(Made):
    def test_two_lanes_give_the_serial_results_test_by_test(self):
        one, two, three = (self.script(name, QUICK) for name in ('one', 'two', 'three'))
        alone = self.script('alone', QUICK)
        tables = self.tables({'made-up': [one, two, three, alone]}, {'X': (one, two), 'Y': (three,)})
        serial_code, _, serial = self.run_main(tables, '--serial', 'made-up')
        code, printed, laned = self.run_main(tables, '--lanes', 'made-up')
        self.assertEqual((code, serial_code), (0, 0), printed)
        self.assertEqual(laned['mode']['lanes'], ['X', 'Y'])
        self.assertEqual(lanes.differences(serial['suites'], laned['suites']), ([], []))
        self.assertEqual([s['script'] for s in laned['suites']], [one, two, three, alone])   # the selection's order
        by = {s['script']: s for s in laned['suites']}
        self.assertEqual([by[s]['lane'] for s in (one, two, three, alone)], ['X', 'X', 'Y', 'alone'])
        self.assertTrue(set(by[three]['overlapped']) & {one, two}, 'the lanes did not run side by side')
        self.assertNotIn(alone, by[three]['overlapped'])
        self.assertEqual(laned['totals'], serial['totals'])
        outcomes = Counter((entry['outcome'], entry.get('subtest', '')) for entry in by[one]['tests'])
        self.assertEqual(outcomes, Counter({('passed', ''): 2, ('skipped', ''): 1, ('failed as expected', ''): 1}))
        self.assertIn('[X] ', printed)
        self.assertIn('[Y] ', printed)
        self.assertIsNotNone(laned['wall_seconds'])
        self.assertEqual(set(laned['pressure']), {'cpu', 'memory'})
        # Each lane's own time: lane Y, one script, ends before lane X, two in a row.
        self.assertLess(laned['lanes']['Y']['seconds'], laned['lanes']['X']['seconds'])

    def test_a_lanes_cleanup_never_ends_a_siblings_processes(self):
        first, second = self.script('leaver1', LEAVER), self.script('leaver2', LEAVER)
        steady = self.script('steady', STEADY, wait=6)
        tables = self.tables({'made-up': [first, second, steady]}, {'X': (first, second), 'Y': (steady,)})
        code, printed, report = self.run_main(tables, '--lanes', 'made-up')
        by = {s['script']: s for s in report['suites']}
        self.assertEqual(by[steady]['verdict'], 'PASS', printed)
        self.assertEqual(by[first]['verdict'], 'FAIL')   # what it left running fails it, in its own lane
        self.assertTrue(by[first]['rerun'].endswith(f'--scripts {first} --serial --shards 1'))
        self.assertIn('to run it alone', printed)
        self.assertEqual(code, 1)
        for what, identity in self.noted().items():
            self.assertFalse(alive(identity), f'{what} is still running')

    def test_what_a_dead_lane_left_is_found_and_ended_and_the_other_lane_lives(self):
        dies, steady = self.script('dies', DIES), self.script('steady', STEADY, wait=6)
        outsider = subprocess.Popen([sys.executable, '-c', 'import time; time.sleep(600)'], start_new_session=True,
                                    env={'PATH': os.environ['PATH'], reaper.MARKER: 'f' * 16})
        self.addCleanup(outsider.wait)
        self.addCleanup(outsider.kill)
        tables = self.tables({'made-up': [dies, steady]}, {'X': (dies,), 'Y': (steady,)})
        code, printed, report = self.run_main(tables, '--lanes', 'made-up')
        by = {s['script']: s for s in report['suites']}
        self.assertEqual(code, 1)
        self.assertEqual(by[steady]['verdict'], 'PASS', printed)
        self.assertEqual(by[dies]['verdict'], 'FAIL')
        self.assertTrue(any('its runner left no report' in p for p in report['problems']), report['problems'])
        noted = self.noted()
        for what in ('dies-group', 'dies-left'):
            self.assertFalse(alive(noted[what]), f'{what} is still running')
            self.assertTrue(any(f'pid {noted[what][0]}:' in p for p in report['problems']), (what, report['problems']))
        self.assertIsNone(outsider.poll(), 'a process with another marker was ended')


class Signals(Made):
    def marker_of(self, pid):
        """The marker entries in a process's environment. The kernel shows the environment only once the new program
        has set it up, a moment after the start returned, so the read is tried again for a little while."""
        deadline = time.monotonic() + 3
        while True:
            try:
                entries = Path(f'/proc/{pid}/environ').read_bytes().split(b'\0')
            except OSError:
                return []
            found = [entry for entry in entries if entry.startswith(reaper.MARKER.encode() + b'=')]
            if found or entries != [b''] or time.monotonic() > deadline:
                return found
            time.sleep(0.01)

    def test_a_signal_at_the_launch_ends_every_lane(self):
        one, two = self.script('one', QUICK), self.script('two', QUICK)
        tables = self.tables({'made-up': [one, two]}, {'X': (one,), 'Y': (two,)})
        process = self.run_apart(tables, '--lanes', 'made-up')
        lines, children, markers = [], {}, []
        for line in process.stdout:
            lines.append(line)
            match = re.match(r'Lane (\w): pid (\d+), .* scratch root (\S+)', line)
            if match:
                children[match[1]] = (int(match[2]), Path(match[3]))
                markers.append(self.marker_of(int(match[2])))
            if len(children) == 2:
                break
        process.send_signal(signal.SIGTERM)
        printed = ''.join(lines) + process.communicate(timeout=120)[0]
        self.assertEqual(process.returncode, 128 + signal.SIGTERM, printed)
        self.assertEqual([len(found) for found in markers], [1, 1], 'each child carries its marker from its start\n'
                         + printed)
        for pid, root in children.values():
            self.assertIsNone(reaper.read(pid), f'lane runner {pid} is still running')
            self.assertFalse(root.exists(), f'{root} was left behind')

    def test_a_signal_in_the_middle_of_a_shard_ends_what_the_lanes_began_and_nothing_else(self):
        holds, steady = self.script('holds', HOLDS), self.script('steady', STEADY, wait=600)
        outsider = subprocess.Popen([sys.executable, '-c', 'import time; time.sleep(600)'], start_new_session=True,
                                    env={'PATH': os.environ['PATH'], reaper.MARKER: 'e' * 16})
        self.addCleanup(outsider.wait)
        self.addCleanup(outsider.kill)
        tables = self.tables({'made-up': [holds, steady]}, {'X': (holds,), 'Y': (steady,)}, shardable=(holds,))
        process = self.run_apart(tables, '--lanes', '--shards', '2', 'made-up')
        self.addCleanup(process.stdout.close)
        wanted = {'hold-a-left', 'hold-a-group', 'hold-b-left', 'hold-b-group', 'steady'}
        self.wait_for(lambda: wanted <= set(self.noted()), what='the helpers to start')
        process.send_signal(signal.SIGTERM)
        printed = process.communicate(timeout=120)[0]
        self.assertEqual(process.returncode, 128 + signal.SIGTERM, printed)
        for what, identity in self.noted().items():
            self.assertFalse(alive(identity), f'{what} is still running:\n{printed}')
        self.assertIsNone(outsider.poll(), 'a process with another marker was ended')


class Evidence(Made):
    def test_a_lost_record_fails_whatever_was_printed(self):
        script = self.script('no_record', NO_RECORD)
        code, printed, report = self.run_main(self.tables({'made-up': [script]}, {}), 'made-up')
        (one,) = report['suites']
        self.assertEqual((code, one['verdict']), (1, 'FAIL'), printed)
        self.assertIn('no record of its tests reached the runner', ' '.join(one['evidence']))
        code, _, report = self.run_main(self.tables({'made-up': [script]}, {}, printed=(script,)), 'made-up')
        self.assertEqual((code, report['suites'][0]['verdict']), (0, 'PASS'))   # a plain script by design

    def test_a_shard_that_ran_one_test_twice_and_another_never_fails(self):
        script = self.script('swaps', SWAPS)
        tables = self.tables({'made-up': [script]}, {}, shardable=(script,))
        code, printed, report = self.run_main(tables, '--shards', '2', 'made-up')
        (one,) = report['suites']
        self.assertEqual((one['found'], one['passed']), (2, 2))   # the counts alone look right
        self.assertEqual((code, one['verdict']), (1, 'FAIL'), printed)
        self.assertTrue(any('Two.test_b was given 1 time(s) and began 0 time(s)' in p for p in one['evidence']))

    def lane(self, name, scripts, report):
        lane = run.Lane(name, scripts, self.folder, '0' * 16, lanes.Registry(self.folder / 'groups'),
                        self.folder / f'{name}.json')
        lane.exit = 0
        if report is not None:
            lane.report.write_text(json.dumps(report))
        return lane

    def item(self, script):
        result = run.Result('made-up', script, exit=0, counted_by='unittest', found=1, started=1, executed=1, passed=1,
                            tests=[{'id': 'T.test', 'outcome': 'passed'}])
        return dict(vars(result), verdict=result.verdict)

    def test_a_lane_without_a_report_or_whose_report_misses_a_script_fails(self):
        suite_of = {'a.py': 'made-up', 'b.py': 'made-up'}
        cases = {'no report': (None, 'its runner left no report'),
                 'one script missing': ({'exit': 0, 'suites': [self.item('a.py')], 'final_cleanup': []}, None),
                 'one script extra': ({'exit': 0, 'suites': [self.item('a.py'), self.item('b.py'), self.item('c.py')],
                                       'final_cleanup': []}, 'which is not its script')}
        for case, (report, problem) in cases.items():
            with self.subTest(case):
                results, problems = run.collect(self.lane('X', ['a.py', 'b.py'], report), suite_of, {}, False)
                if problem:
                    self.assertTrue(any(problem in p for p in problems), problems)
                verdicts = {r.script: r.verdict for r in results}
                self.assertEqual(set(verdicts), {'a.py', 'b.py'})
                if case != 'one script extra':
                    self.assertEqual(verdicts['b.py'], 'FAIL')

    def test_a_lane_whose_only_problem_is_a_late_safety_failure_fails_the_run(self):
        report = {'exit': 0, 'suites': [self.item('a.py')], 'final_cleanup': ['left running: pid 1: made up']}
        results, problems = run.collect(self.lane('X', ['a.py'], report), {'a.py': 'made-up'}, {}, False)
        self.assertEqual([r.verdict for r in results], ['PASS'])
        self.assertEqual(problems, ['lane X: left running: pid 1: made up (found at its final cleanup)'])
        with contextlib.redirect_stdout(io.StringIO()):
            green, _ = run.summary(results, [], False, {}, problems=problems)
        self.assertFalse(green)

    def test_a_record_whose_list_disagrees_with_its_counts_is_refused(self):
        record = self.folder / 'record.jsonl'
        line = {name: 0 for name in ('found', 'started', 'executed', 'passed', 'failed', 'errors')}
        line.update(skipped=[], expected_failures=[], unexpected_successes=[], begun=['T.a'],
                    tests=[{'id': 'T.a', 'outcome': 'passed'}])
        record.write_text(json.dumps(line) + '\n')
        self.assertEqual(lanes.load(record)[1], ['line 1 of its record: 1 passed listed, 0 counted'])
        record.write_text('not json\n')
        self.assertEqual(lanes.load(record)[1], ['line 1 of its record is not JSON'])


class Options(unittest.TestCase):
    def decide(self, *argv):
        with contextlib.redirect_stdout(io.StringIO()):
            parser, args = run.parse(list(argv))
            return run.mode(args)

    def refused(self, *argv):
        with contextlib.redirect_stderr(io.StringIO()) as said, self.assertRaises(SystemExit):
            run.parse(list(argv))
        return said.getvalue()

    def test_the_defaults_and_their_precedence(self):
        with mock.patch.object(run, 'choose_changed'):
            self.assertEqual(self.decide('relay')[:2], (False, 1))
            self.assertEqual(self.decide('--changed', '--wide')[:2], (True, 4))
            self.assertEqual(self.decide('--changed')[:2], (False, 1))
            self.assertEqual(self.decide('--changed', '--wide', '--serial')[:2], (False, 1))
            self.assertEqual(self.decide('--changed', '--wide', '--serial', '--shards', '4')[:2], (False, 4))
            self.assertEqual(self.decide('--changed', '--wide', '--quick')[:2], (False, 1))
            self.assertEqual(self.decide('--changed', '--wide', '--shards', '1')[:2], (True, 1))
            self.assertEqual(self.decide('--lanes', 'relay')[:2], (True, 1))

    def test_refusals(self):
        script = run.SUITES['relay'][0]
        for argv, said in ((['--lanes', '--serial'], 'opposite'), (['--scripts', 'no/such.py'], 'names no script'),
                           (['--scripts', script, script], 'twice'), (['--scripts', script, '--changed'], '--changed'),
                           (['--scripts', script, '--require-all'], '--require-all'),
                           (['relay', '--scripts', script], 'suites'), (['--shards', '0'], 'one or more'),
                           (['--lane-of', 'A', '--scripts', script], 'go together')):
            with self.subTest(argv):
                self.assertIn(said, self.refused(*argv))

    def test_the_lane_plan(self):
        a, b = run.LANES['A'][0], run.LANES['B'][0]
        other = run.SUITES['repo'][0]
        self.assertEqual(run.lane_plan([('relay', a), ('qualification', b), ('repo', other)]), {'A': [a], 'B': [b]})
        self.assertEqual(run.lane_plan([('relay', a), ('repo', other)]), {})   # one lane: no child at all
        self.assertEqual(run.lane_plan([('repo', other)]), {})

    def test_no_child_for_a_dry_run_or_an_empty_selection(self):
        with mock.patch.object(run, 'start_lanes', side_effect=AssertionError('a child was started')), \
                mock.patch.object(run, 'run_alone'), contextlib.redirect_stdout(io.StringIO()):
            self.assertEqual(run.main(['--changed', '--wide', '--dry-run']), 0)
            self.assertEqual(run.main(['--lanes', '--except', *run.SUITES]), 0)

    def test_the_harness_socket_fits_under_every_base(self):
        # 105 bytes under /tmp/workbench-tests-XXXXXXXX today; a lane root is shorter, so it fits under every base.
        serial = len(os.fsencode('/tmp/workbench-tests-XXXXXXXX')) + run.LONGEST_SOCKET_TAIL
        self.assertEqual(serial, 105)
        for base in support.SCRATCH_ROOTS:
            with self.subTest(base):
                self.assertGreaterEqual(run.socket_room(base), 0)


if __name__ == '__main__':
    unittest.main()
