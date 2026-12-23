#!/usr/bin/env python3
"""tests/run.py's pool and tools/ci/pool.py (decision: a-pool-of-test-runners): each unit (a script, or a part of one)
runs in a child runner of its own, side by side, and gives the results of a serial run, test by test; a unit's cleanup
never ends a sibling's processes; what a dead unit left is found by its marker and its registered groups; a signal ends
every unit; a lost or wrong record fails its script; a listing that cannot be trusted fails its script; what must run
alone runs after the pool. The made-up scripts run in real child runners, which are told their script and tests, so
they need none of the made-up tables. Helpers are known by their pid and start time, never by a sleep's length.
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
import pool  # noqa: E402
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
# Some outcomes, and a short wait so that two units overlap.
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
# Starts a helper in its group and one that left the group with the run's environment, then ends: the unit's own
# cleanup must end both.
LEAVER = HEAD + NOTE + '''import subprocess, unittest
class Leaves(unittest.TestCase):
    def test_leaves_two(self):
        note(subprocess.Popen([sys.executable, '-c', 'import time; time.sleep(600)']).pid, 'leaver-group')
        note(subprocess.Popen([sys.executable, '-c', 'import time; time.sleep(600)'], start_new_session=True).pid,
             'leaver-left')
unittest.main()
'''
# A helper of its own lives through the sibling unit's cleanups, and is ended by this script itself.
STEADY = HEAD + NOTE + '''import subprocess, unittest
class Steady(unittest.TestCase):
    def test_its_helper_lives_through_the_other_unit(self):
        helper = subprocess.Popen([sys.executable, '-c', 'import time; time.sleep(600)'])
        note(helper.pid, 'steady')
        with open(f'/proc/{helper.pid}/stat') as stat:
            before = stat.read()
        time.sleep(WAIT)
        self.assertIsNone(helper.poll(), 'a sibling unit ended this unit\\'s helper')
        with open(f'/proc/{helper.pid}/stat') as stat:
            self.assertEqual(stat.read().split()[21], before.split()[21])
        helper.kill()
        helper.wait()
unittest.main()
'''
# Leaves a helper that kept its group but shed the marker and one that left its group but kept it, then kills its own
# unit runner: the parent must find and end both.
DIES = HEAD + NOTE + '''import signal, subprocess
bare = {'PATH': os.environ['PATH']}
note(subprocess.Popen([sys.executable, '-c', 'import time; time.sleep(600)'], env=bare).pid, 'dies-group')
note(subprocess.Popen([sys.executable, '-c', 'import time; time.sleep(600)'], start_new_session=True).pid, 'dies-left')
os.kill(os.getppid(), signal.SIGKILL)
'''
# Two tests that each start helpers that hide, say so, and wait to be stopped: split into two units.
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
# Six tests, each noting where it ran and when; two of them are the "measuring" ones.
SIX = HEAD + '''import unittest
class Six(unittest.TestCase):
    def note(self):
        start = time.time()
        time.sleep(0.6)
        with open(LOG, 'a') as log:
            log.write(f'{self.id().removeprefix("__main__.")}|{os.environ["HOME"]}|{start}|{time.time()}\\n')
    def test_1(self): self.note()
    def test_2(self): self.note()
    def test_3(self): self.note()
    def test_4(self): self.note()
    def test_measure_1(self): self.note()
    def test_measure_2(self): self.note()
unittest.main()
'''
# Counts the processes it can see.
LOOKS = HEAD + '''import unittest
class Looks(unittest.TestCase):
    def test_only_its_own_processes_are_visible(self):
        seen = [name for name in os.listdir('/proc') if name.isdigit()]
        self.assertLess(len(seen), 15, seen)
unittest.main()
'''
# Exits 0 and prints a PASS line, but leaves no record.
NO_RECORD = HEAD + "print('PASS: everything was fine')\n"
# Runs test_a where it was given test_b: each part runs one test, so the counts agree, but b never ran and a twice.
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
    """Made-up suites in a scratch folder, through tests/run.py."""

    def setUp(self):
        self.folder = Path(tempfile.mkdtemp(prefix='pool-'))
        self.addCleanup(shutil.rmtree, self.folder, ignore_errors=True)
        self.addCleanup(self.end_helpers)
        self.helpers = self.folder / 'helpers'
        self.log = self.folder / 'seen.log'

    def script(self, name, text, wait=4):
        path = self.folder / f'{name}.py'
        path.write_text(text.replace('HELPERS', repr(str(self.helpers))).replace('WAIT', str(wait))
                        .replace('(LOG,', f'({str(self.log)!r},'))
        return str(path)

    def noted(self):
        """{what: (pid, start ticks)} of the helpers the made-up scripts noted."""
        lines = self.helpers.read_text().splitlines() if self.helpers.exists() else []
        return {what: (int(pid), int(started)) for what, pid, started in (line.split() for line in lines)}

    def seen(self):
        """[(test, home, start, end)] the tests of SIX noted."""
        lines = self.log.read_text().splitlines() if self.log.exists() else []
        return [(test, home, float(start), float(end)) for test, home, start, end in (l.split('|') for l in lines)]

    def end_helpers(self):
        for identity in self.noted().values():
            if alive(identity):
                with contextlib.suppress(OSError):
                    os.kill(identity[0], signal.SIGKILL)

    def tables(self, suites, **more):
        return {'SUITES': suites, 'SPLITS': {}, 'OPTIONAL_SKIPS': {}, 'COUNTED_FROM_OUTPUT': (), 'ALONE': {},
                'ALONE_TESTS': {}, 'PRIVATE_PROCESSES': (), 'LONG_FIRST': (), **more}

    def run_main(self, tables, *options):
        """(exit status, printed text, the report) for run.main() in this process, its units in real children."""
        report = self.folder / f'report-{len(list(self.folder.glob("report-*")))}.json'
        out = io.StringIO()
        saved = os.dup(2)
        self.addCleanup(os.close, saved)
        with contextlib.ExitStack() as stack:
            for name, value in tables.items():
                stack.enter_context(mock.patch.object(run, name, value))
            stack.enter_context(contextlib.redirect_stdout(out))
            with open(os.devnull, 'w') as nowhere:
                os.dup2(nowhere.fileno(), 2)
                try:
                    code = run.main(['--report', str(report), *options])
                finally:
                    os.dup2(saved, 2)
        return code, out.getvalue(), json.loads(report.read_text())

    def run_apart(self, tables, *options):
        """The runner as a process of its own on the made-up tables."""
        lines = [f'run.{name} = {value!r}' for name, value in tables.items()]
        boot = '; '.join(['import sys', f'sys.path.insert(0, {str(TESTS)!r})', 'import run', *lines,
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


def most_at_once(spans):
    """The largest number of (start, end) spans open at one moment."""
    events = sorted([(start, 1) for start, _ in spans] + [(end, -1) for _, end in spans])
    most = now = 0
    for _, step in events:
        now += step
        most = max(most, now)
    return most


class SideBySide(Made):
    def test_the_pool_gives_the_serial_results_test_by_test(self):
        one, two, six = self.script('one', QUICK), self.script('two', QUICK), self.script('six', SIX)
        tables = self.tables({'made-up': [one, two, six]}, SPLITS={six: 3})
        serial_code, _, serial = self.run_main(tables, '--serial', 'made-up')
        code, printed, pooled = self.run_main(tables, '--jobs', '4', 'made-up')
        self.assertEqual((code, serial_code), (0, 0), printed)
        self.assertEqual(pooled['mode']['pool'], 4)
        self.assertEqual(serial['mode']['pool'], 0)
        self.assertEqual(pool.differences(serial['suites'], pooled['suites']), ([], []))
        self.assertEqual([s['script'] for s in pooled['suites']], [one, two, six])   # the selection's order
        self.assertEqual([s['shards'] for s in pooled['suites']], [1, 1, 3])
        self.assertEqual(pooled['totals'], serial['totals'])
        by = {s['script']: s for s in pooled['suites']}
        self.assertTrue(set(by[one]['overlapped']) & {two, six}, 'the units did not run side by side')
        outcomes = Counter((entry['outcome'], entry.get('subtest', '')) for entry in by[one]['tests'])
        self.assertEqual(outcomes, Counter({('passed', ''): 2, ('skipped', ''): 1, ('failed as expected', ''): 1}))
        self.assertIn('[one] ', printed)
        self.assertIn('[six 3/3] ', printed)
        self.assertIsNotNone(pooled['wall_seconds'])
        self.assertEqual(set(pooled['pressure']), {'cpu', 'memory'})
        self.assertEqual(len(pooled['units']), 5)

    def test_no_more_units_run_at_once_than_there_are_slots(self):
        scripts = [self.script(f'q{n}', QUICK) for n in range(5)]
        _, printed, report = self.run_main(self.tables({'made-up': scripts}), '--jobs', '2', 'made-up')
        spans = [(unit['start'], unit['end']) for unit in report['units'].values()]
        self.assertEqual(len(spans), 5, printed)
        self.assertEqual(most_at_once(spans), 2, spans)

    def test_the_long_scripts_start_first(self):
        short, long = self.script('short', QUICK), self.script('long', QUICK)
        third = self.script('third', QUICK)
        tables = self.tables({'made-up': [short, third, long]}, LONG_FIRST=(long,))
        _, printed, _ = self.run_main(tables, '--jobs', '2', 'made-up')
        started = re.findall(r'^Unit (\S+): pid', printed, re.M)
        self.assertEqual(started, ['long', 'short', 'third'], printed)

    def test_what_must_run_alone_runs_after_the_pool_and_no_two_of_them_together(self):
        six, one, lonely = self.script('six', SIX), self.script('one', QUICK), self.script('lonely', QUICK)
        measured = ('Six.test_measure_1', 'Six.test_measure_2')
        tables = self.tables({'made-up': [six, lonely, one]}, SPLITS={six: 2},
                             ALONE={lonely: 'a made-up reason'}, ALONE_TESTS={six: (measured, 'they measure')})
        _, _, serial = self.run_main(tables, '--serial', 'made-up')
        self.log.unlink()
        code, printed, report = self.run_main(tables, '--jobs', '4', 'made-up')
        self.assertEqual(code, 0, printed)
        self.assertEqual(pool.differences(serial['suites'], report['suites']), ([], []))
        seen = {test: (start, end) for test, _, start, end in self.seen()}
        self.assertEqual(sorted(seen), sorted(['Six.test_1', 'Six.test_2', 'Six.test_3', 'Six.test_4', *measured]))
        units = report['units']
        together = [units[name] for name in units if units[name]['phase'] == 'pool']
        alone = [units[name] for name in units if units[name]['phase'] == 'alone']
        self.assertEqual(sorted(units[name]['script'] for name in units if units[name]['phase'] == 'alone'),
                         sorted([six, lonely]))
        self.assertGreaterEqual(min(u['start'] for u in alone), max(u['end'] for u in together))
        self.assertEqual(most_at_once([(u['start'], u['end']) for u in alone]), 1)
        self.assertGreaterEqual(min(seen[test][0] for test in measured), max(u['end'] for u in together))
        self.assertIn('a made-up reason', printed)
        self.assertIn('they measure', printed)

    def test_a_units_cleanup_never_ends_a_siblings_processes(self):
        first, second = self.script('leaver1', LEAVER), self.script('leaver2', LEAVER)
        steady = self.script('steady', STEADY, wait=6)
        tables = self.tables({'made-up': [first, second, steady]})
        code, printed, report = self.run_main(tables, '--jobs', '3', 'made-up')
        by = {s['script']: s for s in report['suites']}
        self.assertEqual(by[steady]['verdict'], 'PASS', printed)
        self.assertEqual(by[first]['verdict'], 'FAIL')   # what it left running fails it, in its own unit
        self.assertEqual(by[first]['rerun'], f'tests/run.py --scripts {first}')
        self.assertIn('to run it alone', printed)
        self.assertEqual(code, 1)
        for what, identity in self.noted().items():
            self.assertFalse(alive(identity), f'{what} is still running')

    def test_what_a_dead_unit_left_is_found_and_ended_and_the_other_unit_lives(self):
        dies, steady = self.script('dies', DIES), self.script('steady', STEADY, wait=6)
        outsider = subprocess.Popen([sys.executable, '-c', 'import time; time.sleep(600)'], start_new_session=True,
                                    env={'PATH': os.environ['PATH'], reaper.MARKER: 'f' * 16})
        self.addCleanup(outsider.wait)
        self.addCleanup(outsider.kill)
        code, printed, report = self.run_main(self.tables({'made-up': [dies, steady]}), '--jobs', '2', 'made-up')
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

    def test_nothing_runs_alone_while_a_cleanup_is_uncertain(self):
        one, lonely = self.script('one', QUICK), self.script('lonely', QUICK)
        other = self.script('other', QUICK)
        tables = self.tables({'made-up': [one, other, lonely]}, ALONE={lonely: 'a made-up reason'})
        real = pool.clean_unit

        def unsure(unit, *args, **kwargs):
            problems, _ = real(unit, *args, **kwargs)
            return problems + ['a made-up leftover that would not end'], True
        with mock.patch.object(pool, 'clean_unit', unsure):
            code, printed, report = self.run_main(tables, '--jobs', '2', 'made-up')
        by = {s['script']: s for s in report['suites']}
        self.assertEqual(code, 1, printed)
        self.assertEqual(by[lonely]['verdict'], 'FAIL')
        self.assertTrue(any('not started' in e for e in by[lonely]['evidence']), by[lonely]['evidence'])
        self.assertNotIn('Unit lonely: pid', printed)


class Private(Made):
    """A script that looks at other processes gets a process list of its own, or else runs alone."""

    def test_it_sees_only_its_own_processes(self):
        if not run.private_processes_work():
            self.skipTest('needs bubblewrap with unprivileged namespaces')
        looks, one = self.script('looks', LOOKS), self.script('one', QUICK)
        tables = self.tables({'made-up': [looks, one]}, PRIVATE_PROCESSES=(looks,))
        code, printed, report = self.run_main(tables, '--jobs', '2', 'made-up')
        self.assertEqual(code, 0, printed)
        self.assertEqual({u['phase'] for u in report['units'].values()}, {'pool'})

    def test_without_the_sandbox_it_runs_alone_and_the_run_says_so(self):
        looks, one, two = self.script('looks', QUICK), self.script('one', QUICK), self.script('two', QUICK)
        tables = self.tables({'made-up': [looks, one, two]}, PRIVATE_PROCESSES=(looks,))
        with mock.patch.object(run, 'private_processes_work', return_value=False):
            code, printed, report = self.run_main(tables, '--jobs', '2', 'made-up')
        self.assertEqual(code, 0, printed)
        phases = {u['script']: u['phase'] for u in report['units'].values()}
        self.assertEqual(phases, {looks: 'alone', one: 'pool', two: 'pool'})
        self.assertIn('bubblewrap', printed)

    def test_a_signal_ends_a_private_unit_and_what_it_started(self):
        if not run.private_processes_work():
            self.skipTest('needs bubblewrap with unprivileged namespaces')
        steady, one = self.script('steady', STEADY, wait=600), self.script('one', QUICK)
        tables = self.tables({'made-up': [steady, one]}, PRIVATE_PROCESSES=(steady,))
        process = self.run_apart(tables, '--jobs', '2', 'made-up')
        self.addCleanup(process.stdout.close)
        lines = []
        for line in process.stdout:
            lines.append(line)
            if line.startswith('Unit steady: pid'):
                break
        time.sleep(2)
        process.send_signal(signal.SIGTERM)
        printed = ''.join(lines) + process.communicate(timeout=120)[0]
        self.assertEqual(process.returncode, 128 + signal.SIGTERM, printed)
        self.assertEqual([p.command for p in reaper.everything() if 'time.sleep(600)' in p.command
                          and str(self.folder) in p.command], [])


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

    def test_a_signal_at_the_launch_ends_every_unit(self):
        one, two, three = (self.script(name, QUICK) for name in ('one', 'two', 'three'))
        process = self.run_apart(self.tables({'made-up': [one, two, three]}), '--jobs', '2', 'made-up')
        lines, children, markers = [], [], []
        for line in process.stdout:
            lines.append(line)
            match = re.match(r'Unit \S+: pid (\d+), scratch root (\S+)', line)
            if match:
                children.append((int(match[1]), Path(match[2])))
                markers.append(self.marker_of(int(match[1])))
            if len(children) == 2:
                break
        process.send_signal(signal.SIGTERM)
        printed = ''.join(lines) + process.communicate(timeout=120)[0]
        self.assertEqual(process.returncode, 128 + signal.SIGTERM, printed)
        self.assertEqual([len(found) for found in markers], [1, 1], 'each child carries its marker from its start\n'
                         + printed)
        for pid, root in children:
            self.assertIsNone(reaper.read(pid), f'unit runner {pid} is still running')
            self.assertFalse(root.exists(), f'{root} was left behind')
        self.assertNotIn('Unit three: pid', printed)   # nothing new starts once the run is stopped

    def test_a_signal_in_the_middle_of_a_part_ends_what_the_units_began_and_nothing_else(self):
        holds, steady = self.script('holds', HOLDS), self.script('steady', STEADY, wait=600)
        outsider = subprocess.Popen([sys.executable, '-c', 'import time; time.sleep(600)'], start_new_session=True,
                                    env={'PATH': os.environ['PATH'], reaper.MARKER: 'e' * 16})
        self.addCleanup(outsider.wait)
        self.addCleanup(outsider.kill)
        tables = self.tables({'made-up': [holds, steady]}, SPLITS={holds: 2})
        process = self.run_apart(tables, '--jobs', '3', 'made-up')
        self.addCleanup(process.stdout.close)
        wanted = {'hold-a-left', 'hold-a-group', 'hold-b-left', 'hold-b-group', 'steady'}
        self.wait_for(lambda: wanted <= set(self.noted()), what='the helpers to start')
        process.send_signal(signal.SIGTERM)
        printed = process.communicate(timeout=120)[0]
        self.assertEqual(process.returncode, 128 + signal.SIGTERM, printed)
        for what, identity in self.noted().items():
            self.assertFalse(alive(identity), f'{what} is still running:\n{printed}')
        self.assertIsNone(outsider.poll(), 'a process with another marker was ended')


class Listing(Made):
    """A script that splits is listed first, as protected as a test run; a listing that cannot be trusted fails the
    script, which is never run whole instead."""

    def fails(self, text, said):
        script, other = self.script('listed', text), self.script('other', QUICK)
        tables = self.tables({'made-up': [script, other]}, SPLITS={script: 2})
        code, printed, report = self.run_main(tables, '--jobs', '2', 'made-up')
        by = {s['script']: s for s in report['suites']}
        self.assertEqual(code, 1, printed)
        self.assertEqual(by[script]['verdict'], 'FAIL', printed)
        self.assertEqual(by[other]['verdict'], 'PASS', printed)
        self.assertTrue(any(said in e for e in by[script]['evidence'] + by[script]['safety']),
                        (by[script]['evidence'], by[script]['safety']))
        self.assertNotIn('Unit listed', printed)
        return by[script]

    def test_a_script_that_cannot_load(self):
        self.fails(HEAD + 'raise SystemExit(3)\n', 'exit 3')

    def test_a_script_that_lists_nothing(self):
        self.fails(HEAD + 'import unittest\nunittest.main()\n', 'listed no test')

    def test_a_listing_cut_short(self):
        self.fails(HEAD + "print('TEST A.test_a', flush=True)\nos._exit(0)\n", 'not complete')

    def test_a_helper_left_by_the_listing_is_ended_and_does_not_hold_it_open(self):
        text = HEAD + NOTE + '''import subprocess, unittest
note(subprocess.Popen([sys.executable, '-c', 'import time; time.sleep(600)']).pid, 'listing')
class Two(unittest.TestCase):
    def test_a(self):
        pass
    def test_b(self):
        pass
unittest.main()
'''
        began = time.monotonic()
        self.fails(text, 'left running')
        self.assertLess(time.monotonic() - began, 60)
        self.assertFalse(alive(self.noted()['listing']))

    def test_an_empty_part_is_never_run_as_the_whole_script(self):
        script = self.script('one', HEAD + 'import unittest\nclass One(unittest.TestCase):\n'
                             '    def test_a(self):\n        pass\nunittest.main()\n')
        other = self.script('other', QUICK)
        tables = self.tables({'made-up': [script, other]}, SPLITS={script: 4})
        code, printed, report = self.run_main(tables, '--jobs', '2', 'made-up')
        by = {s['script']: s for s in report['suites']}
        self.assertEqual((code, by[script]['shards'], by[script]['passed']), (0, 1, 1), printed)


class Identity(unittest.TestCase):
    """A process group is known by its number and its leader's start time."""

    def setUp(self):
        self.folder = Path(tempfile.mkdtemp(prefix='pool-groups-'))
        self.addCleanup(shutil.rmtree, self.folder, ignore_errors=True)

    def start(self, code='import time; time.sleep(600)', **more):
        process = subprocess.Popen([sys.executable, '-c', code], env={'PATH': os.environ['PATH']},
                                   start_new_session=True, **more)
        self.addCleanup(process.wait)
        self.addCleanup(lambda: process.poll() is None and process.kill())
        return process

    def test_a_reused_leader_is_never_signalled(self):
        stranger = self.start()
        real = reaper.start_of(stranger.pid)
        self.assertTrue(real)
        ended, left = pool.clean('0' * 16, {stranger.pid: real - 1})   # the number now belongs to another process
        self.assertEqual((ended, left), ([], []))
        self.assertIsNone(stranger.poll())
        ended, _ = pool.clean('0' * 16, {stranger.pid: real})
        self.assertEqual([item.proc.pid for item in ended], [stranger.pid])

    def test_a_leader_that_is_gone_with_members_left_is_still_cleaned(self):
        note = self.folder / 'member'
        leader = self.start('import subprocess, sys\nmember = subprocess.Popen([sys.executable, "-c", '
                            f'"import time; time.sleep(600)"])\nopen({str(note)!r}, "w").write(str(member.pid))\n'
                            'sys.stdin.read()', stdin=subprocess.PIPE)
        deadline = time.monotonic() + 10
        while not (note.exists() and note.read_text()) and time.monotonic() < deadline:
            time.sleep(0.05)
        started, member = reaper.start_of(leader.pid), int(note.read_text())
        leader.stdin.close()
        leader.wait(timeout=10)
        ended, left = pool.clean('0' * 16, {leader.pid: started})
        self.assertEqual(([item.proc.pid for item in ended], left), ([member], []))

    def test_a_damaged_registry_is_not_read_as_empty(self):
        for text in ('+ 12 34\nnonsense\n', '+ 12\n', '+ 12 34\n- x\n'):
            with self.subTest(text):
                (self.folder / 'groups').write_text(text)
                self.assertIsNone(pool.Registry(self.folder / 'groups').live())
        (self.folder / 'groups').write_text('+ 12 34\n+ 13 35\n- 12\n')
        self.assertEqual(pool.Registry(self.folder / 'groups').live(), {13: 35})

    def test_an_unreadable_registry_fails_the_unit_and_the_marked_processes_still_end(self):
        marker = 'f00dfacecafe0003'
        marked = subprocess.Popen([sys.executable, '-c', 'import time; time.sleep(600)'], start_new_session=True,
                                  env={'PATH': os.environ['PATH'], reaper.MARKER: marker})
        self.addCleanup(marked.wait)
        self.addCleanup(lambda: marked.poll() is None and marked.kill())
        deadline = time.monotonic() + 10
        while not reaper.marked(marker) and time.monotonic() < deadline:
            time.sleep(0.05)
        (self.folder / 'groups').write_text('nonsense\n')
        unit = pool.Unit('one', 'made-up', 'one.py', marker=marker, registry=pool.Registry(self.folder / 'groups'))
        with contextlib.redirect_stdout(io.StringIO()):
            problems, uncertain = pool.clean_unit(unit)
        self.assertTrue(uncertain)
        self.assertTrue(any('registry' in p for p in problems), problems)
        self.assertIsNotNone(marked.wait(timeout=10))


class Evidence(Made):
    def test_a_lost_record_fails_whatever_was_printed(self):
        script = self.script('no_record', NO_RECORD)
        code, printed, report = self.run_main(self.tables({'made-up': [script]}), 'made-up')
        (one,) = report['suites']
        self.assertEqual((code, one['verdict']), (1, 'FAIL'), printed)
        self.assertIn('no record of its tests reached the runner', ' '.join(one['evidence']))
        tables = self.tables({'made-up': [script]}, COUNTED_FROM_OUTPUT=(script,))
        code, _, report = self.run_main(tables, 'made-up')
        self.assertEqual((code, report['suites'][0]['verdict']), (0, 'PASS'))   # a plain script by design

    def test_a_part_that_ran_one_test_twice_and_another_never_fails(self):
        script = self.script('swaps', SWAPS)
        tables = self.tables({'made-up': [script]}, SPLITS={script: 2})
        code, printed, report = self.run_main(tables, '--jobs', '2', 'made-up')
        (one,) = report['suites']
        self.assertEqual((one['found'], one['passed']), (2, 2))   # the counts alone look right
        self.assertEqual((code, one['verdict']), (1, 'FAIL'), printed)
        self.assertTrue(any('Two.test_b was given 1 time(s) and began 0 time(s)' in p for p in one['evidence']))

    def unit(self, script, report):
        unit = pool.Unit(Path(script).stem, 'made-up', script, marker='0' * 16,
                         report=self.folder / f'{Path(script).stem}.json')
        unit.exit = 0
        if report is not None:
            unit.report.write_text(json.dumps(report))
        return unit

    def item(self, script):
        result = run.Result('made-up', script, exit=0, counted_by='unittest', found=1, started=1, executed=1, passed=1,
                            tests=[{'id': 'T.test', 'outcome': 'passed'}])
        return dict(vars(result), verdict=result.verdict)

    def test_a_unit_without_a_report_or_whose_report_is_not_of_its_script_fails(self):
        cases = {'no report': (None, 'its runner left no report'),
                 'another script': ({'exit': 0, 'suites': [self.item('c.py')], 'final_cleanup': []}, 'not its script'),
                 'the script twice': ({'exit': 0, 'suites': [self.item('a.py'), self.item('a.py')],
                                       'final_cleanup': []}, '2 time(s)'),
                 'another exit': ({'exit': 1, 'suites': [self.item('a.py')], 'final_cleanup': []}, 'its report says 1')}
        for case, (report, problem) in cases.items():
            with self.subTest(case):
                result, problems = run.collect(self.unit('a.py', report), {}, False)
                problems += result.evidence
                self.assertTrue(any(problem in p for p in problems), problems)
                self.assertEqual(result.script, 'a.py')
                if case in ('no report', 'another script', 'the script twice'):
                    self.assertEqual(result.verdict, 'FAIL')

    def test_a_unit_whose_only_problem_is_a_late_safety_failure_fails_the_run(self):
        report = {'exit': 0, 'suites': [self.item('a.py')], 'final_cleanup': ['left running: pid 1: made up']}
        result, problems = run.collect(self.unit('a.py', report), {}, False)
        self.assertEqual(result.verdict, 'PASS')
        self.assertEqual(problems, ['unit a: left running: pid 1: made up (found at its final cleanup)'])
        with contextlib.redirect_stdout(io.StringIO()):
            green, _ = run.summary([result], [], False, {}, problems=problems)
        self.assertFalse(green)

    def test_a_record_whose_list_disagrees_with_its_counts_is_refused(self):
        record = self.folder / 'record.jsonl'
        line = {name: 0 for name in ('found', 'started', 'executed', 'passed', 'failed', 'errors')}
        line.update(skipped=[], expected_failures=[], unexpected_successes=[], begun=['T.a'],
                    tests=[{'id': 'T.a', 'outcome': 'passed'}])
        record.write_text(json.dumps(line) + '\n')
        self.assertEqual(pool.load(record)[1], ['line 1 of its record: 1 passed listed, 0 counted'])
        record.write_text('not json\n')
        self.assertEqual(pool.load(record)[1], ['line 1 of its record is not JSON'])


class Options(unittest.TestCase):
    def size(self, *argv, **environment):
        return self.pool(*argv, **environment)[0]

    def pool(self, *argv, **environment):
        keep = {k: v for k, v in os.environ.items()
                if k not in ('WORKBENCH_NESTED', 'AGENT_BUDGET_THREADS', 'AGENT_BUDGET_RAM_GB')}
        with contextlib.redirect_stdout(io.StringIO()), mock.patch.dict(os.environ, {**keep, **environment},
                                                                      clear=True):
            _, args = run.parse(list(argv))
            return run.pool_size(args)

    def refused(self, *argv):
        with contextlib.redirect_stderr(io.StringIO()) as said, self.assertRaises(SystemExit):
            run.parse(list(argv))
        return said.getvalue()

    def test_the_slots_follow_the_budget_with_a_cap(self):
        self.assertEqual(self.size('relay'), 8)                                   # no offer
        self.assertEqual(self.size('relay', AGENT_BUDGET_THREADS='2'), 6)         # three a thread
        self.assertEqual(self.size('relay', AGENT_BUDGET_THREADS='12'), 36)
        self.assertEqual(self.size('relay', AGENT_BUDGET_THREADS='64'), 36)       # the cap
        self.assertEqual(self.size('relay', AGENT_BUDGET_THREADS='12', AGENT_BUDGET_RAM_GB='2.5'), 10)   # small claim
        self.assertEqual(self.size('relay', AGENT_BUDGET_THREADS='12', AGENT_BUDGET_RAM_GB='8'), 36)
        self.assertEqual(self.size('relay', '--jobs', '5', AGENT_BUDGET_THREADS='12'), 5)
        self.assertEqual(self.size('relay', '--serial', AGENT_BUDGET_THREADS='12'), 1)

    def test_jobs_below_the_offer_is_said_on_the_first_line(self):
        self.assertEqual(self.pool('relay', '--jobs', '12', AGENT_BUDGET_THREADS='12'),
                         (12, '--jobs: fewer places than the 36 the budget offers'))
        self.assertEqual(self.pool('relay', '--jobs', '36', AGENT_BUDGET_THREADS='12'), (36, '--jobs'))
        self.assertEqual(self.pool('relay', '--jobs', '2'), (2, '--jobs'))                        # no offer to compare

    def test_a_run_inside_a_run_opens_no_pool_of_that_size(self):
        inside = {'WORKBENCH_NESTED': '1', 'AGENT_BUDGET_THREADS': '12'}
        self.assertEqual(self.size('relay', **inside), 1)
        self.assertEqual(self.size('relay', '--shards', '3', **inside), 3)   # what a test asks for on purpose
        self.assertEqual(self.size('relay', '--jobs', '2', **inside), 2)

    def test_every_suite_gets_the_sign_that_it_is_inside_a_run(self):
        self.assertEqual(os.environ.get('WORKBENCH_NESTED'), '1')

    def test_refusals(self):
        script = run.SUITES['relay'][0]
        for argv, said in ((['--lanes', '--serial'], 'opposite'), (['--serial', '--jobs', '2'], 'opposite'),
                           (['--serial', '--shards', '2'], 'opposite'), (['--jobs', '0'], 'one or more'),
                           (['--scripts', 'no/such.py'], 'names no script'),
                           (['--scripts', script, script], 'twice'), (['--scripts', script, '--changed'], '--changed'),
                           (['--scripts', script, '--require-all'], '--require-all'),
                           (['relay', '--scripts', script], 'suites'), (['--shards', '0'], 'one or more'),
                           (['--unit', 'x.json', 'relay'], '--unit')):
            with self.subTest(argv):
                self.assertIn(said, self.refused(*argv))

    def test_the_old_name_for_side_by_side_is_accepted_and_says_so(self):
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            self.assertEqual(run.main(['--lanes', '--dry-run', '--changed=HEAD']), 0)
        self.assertIn('--lanes is now the pool', out.getvalue())

    def test_every_listed_split_and_alone_entry_is_a_registered_script(self):
        scripts = {script for listed in run.SUITES.values() for script in listed}
        for table in (run.SPLITS, run.ALONE, run.ALONE_TESTS, run.PRIVATE_PROCESSES, run.LONG_FIRST):
            self.assertEqual(set(table) - scripts, set())

    def test_the_measuring_tests_named_exist(self):
        home = Path(tempfile.mkdtemp(prefix='alone-')) / 'home'
        self.addCleanup(shutil.rmtree, home.parent, ignore_errors=True)
        support.stage_everything(home)
        for script, (ids, _) in run.ALONE_TESTS.items():
            tests, problem = run.list_tests(script, support.environment(home), home.parent)
            self.assertIsNone(problem, script)
            self.assertEqual(set(ids) - set(tests), set(), script)

    def test_the_longest_socket_path_fits_under_every_base(self):
        # 105 bytes under /tmp/workbench-tests-XXXXXXXX; a unit's root is shorter.
        self.assertEqual(len(os.fsencode('/tmp/workbench-tests-XXXXXXXX')) + run.LONGEST_SOCKET_TAIL, 105)
        for base in support.SCRATCH_ROOTS:
            with self.subTest(base):
                root = tempfile.mkdtemp(prefix=run.UNIT_PREFIX, dir=support.scratch_root())
                os.rmdir(root)
                longest = os.path.join(base, os.path.basename(root))
                self.assertLessEqual(len(os.fsencode(longest)) + run.LONGEST_SOCKET_TAIL, run.SOCKET_PATH_MAX)


if __name__ == '__main__':
    unittest.main()
