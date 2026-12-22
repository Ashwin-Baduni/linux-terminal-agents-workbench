#!/usr/bin/env python3
"""tests/run.py --shards N and tools/ci/shard.py: one unittest script split over parallel processes must give the same
results as one process, with every shard in a scratch home and tmux socket of its own, and must say so when a test is
lost. The dealing is tried on lists first; the rest runs a made-up unittest script through the runner, serially and
sharded, in this process. Run: tests/run.py tooling (or run this file directly)."""
import contextlib
import io
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest
from unittest import mock

TESTS = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(TESTS))
sys.path.insert(0, str(TESTS.parent / 'tools/ci'))
import run  # noqa: E402
import shard  # noqa: E402
import support  # noqa: E402

support.home()

HEAD = f'import sys\nsys.path.insert(0, {str(TESTS)!r})\nimport support\nsupport.home()\n'
# One of each outcome, an inherited test run twice (as AfterTheReport does with OwnMessages), and every test noting
# which home, tmux socket and tmux folder it ran in. 12 tests found; the skipped one never reaches its setUp.
SCRIPT = HEAD + '''import os, unittest
LOG = LOGPATH
def note(test):
    where = [os.environ[name] for name in ('HOME', 'WORKSPACE_TMUX_SOCKET', 'TMUX_TMPDIR')]
    with open(LOG, 'a') as log:
        log.write('|'.join([test.id(), *where]) + '\\n')
class Base(unittest.TestCase):
    def setUp(self):
        note(self)
    def test_inherited_one(self):
        pass
    def test_inherited_two(self):
        pass
class Child(Base):
    def test_own_pass(self):
        pass
    def test_own_fail(self):
        self.fail('made up')
    def test_own_error(self):
        raise RuntimeError('made up')
    @unittest.skip('a made-up reason')
    def test_own_skip(self):
        pass
    @unittest.expectedFailure
    def test_own_known_fault(self):
        self.fail('a known fault')
    @unittest.expectedFailure
    def test_own_fixed_fault(self):
        pass
class Other(unittest.TestCase):
    def setUp(self):
        note(self)
    def test_a(self):
        pass
    def test_b(self):
        pass
unittest.main()
'''
# A test that ends its own process: its shard never reports.
DIES = HEAD + '''import os, unittest
class Dies(unittest.TestCase):
    def test_a(self):
        pass
    def test_b(self):
        pass
    def test_c_ends_the_process(self):
        os._exit(3)
    def test_d(self):
        pass
unittest.main()
'''
EVERY_ID = ['Base.test_inherited_one', 'Base.test_inherited_two', 'Child.test_inherited_one',
            'Child.test_inherited_two', 'Child.test_own_error', 'Child.test_own_fail', 'Child.test_own_fixed_fault',
            'Child.test_own_known_fault', 'Child.test_own_pass', 'Child.test_own_skip', 'Other.test_a', 'Other.test_b']


class Shardable(unittest.TestCase):
    """Which scripts the runner may split: those whose tests are independent, shown to give a serial run's results."""

    def test_the_scripts_that_split_are_those_shown_to_give_an_unsplit_runs_results(self):
        self.assertEqual(set(run.SPLITS), {
            'qualification/test_harness.py', 'agents/test_offline.py', 'agents/test_four_fake.py',
            'agents/v3/test_four3_fake.py', 'repo/test_changed.py', 'relay/selection/test_v4_sessions.py',
            'workspace/test_listbox.py', 'agents/test_agent_budget_walls.py', 'agents/test_agent_budget_pool.py',
            'agents/test_budget_contract.py'})

    def test_the_version_3_fake_suite_is_split_only_once_its_main_takes_the_names_it_is_given(self):
        # Its main runs the whole class Four3WithFakes whatever names follow, so each shard would run all 7 tests
        # (35 found for 7: the runner's own count check caught it). When its main takes the names, add it.
        text = (TESTS / 'agents/v3/test_four3_fake.py').read_text()
        forced = "unittest.main(argv=[sys.argv[0], 'Four3WithFakes'] + sys.argv[1:])" in text
        self.assertEqual('agents/v3/test_four3_fake.py' in run.SPLITS, not forced)

    def test_every_split_script_is_in_a_suite_and_lists_its_tests(self):
        suites = {script for scripts in run.SUITES.values() for script in scripts}
        home = Path(tempfile.mkdtemp(prefix='shardable-')) / 'home'
        self.addCleanup(shutil.rmtree, home.parent, ignore_errors=True)
        support.stage_everything(home)
        env = support.environment(home)
        for script in run.SPLITS:
            self.assertIn(script, suites)
            tests, problem = run.list_tests(script, env, home.parent)
            self.assertIsNone(problem, script)
            self.assertGreater(len(tests), 1, f'{script} lists {len(tests)} test(s), so it cannot be split')


class Dealing(unittest.TestCase):
    def test_every_test_goes_to_exactly_one_shard_in_order(self):
        tests = [f'T.test_{n:02d}' for n in range(23)]
        for count in (1, 2, 3, 4, 7, 23, 40):
            shards = shard.split(tests, count)
            self.assertEqual(sorted(test for part in shards for test in part), tests, count)
            for part in shards:
                self.assertEqual(part, sorted(part), count)
                self.assertTrue(part, 'no empty shard')

    def test_the_shards_differ_by_one_test_at_most(self):
        sizes = [len(part) for part in shard.split([str(n) for n in range(23)], 4)]
        self.assertEqual(sorted(sizes), [5, 6, 6, 6])

    def test_neighbours_go_to_different_shards(self):
        # Tests that sit together in a script are often one slow class: dealt out, not cut in blocks.
        shards = shard.split(['a', 'b', 'c', 'd', 'e', 'f'], 3)
        self.assertEqual(shards, [['a', 'd'], ['b', 'e'], ['c', 'f']])

    def test_nothing_to_deal_gives_no_shard(self):
        self.assertEqual(shard.split([], 4), [])
        self.assertEqual(shard.split(['only'], 4), [['only']])
        self.assertEqual(shard.split(['a', 'b'], 0), [['a', 'b']])

    def test_a_listing_is_read_from_its_marked_lines_only(self):
        output = 'loading...\nTEST A.test_x\nnoise\nTEST B.test_y \nLISTED 2\n'
        self.assertEqual(shard.tests_in(output), ['A.test_x', 'B.test_y'])
        self.assertEqual(shard.listed(output), 2)
        self.assertIsNone(shard.listed('TEST A.test_x\n'))


class Reading(unittest.TestCase):
    def test_lines_from_several_processes_come_out_whole_and_labelled(self):
        code = ('import sys, time\nfor n in range(3):\n    sys.stdout.write(sys.argv[1] + str(n))\n'
                '    sys.stdout.flush()\n    time.sleep(0.05)\n    print()\n')
        processes = {label: subprocess.Popen([sys.executable, '-c', code, label], stdout=subprocess.PIPE)
                     for label in ('a', 'b')}
        heard = []
        shard.pump(processes, lambda label, line: heard.append((label, line)))
        for process in processes.values():
            process.wait()
            process.stdout.close()
        self.assertEqual(sorted(heard), [('a', 'a0'), ('a', 'a1'), ('a', 'a2'), ('b', 'b0'), ('b', 'b1'), ('b', 'b2')])


class Sharded(unittest.TestCase):
    """The made-up script through tests/run.py, in this process."""

    def setUp(self):
        self.folder = Path(tempfile.mkdtemp(prefix='shard-'))
        self.addCleanup(shutil.rmtree, self.folder, ignore_errors=True)

    def script(self, text, name='made_up.py'):
        path = self.folder / name
        path.write_text(text.replace('LOGPATH', repr(str(self.folder / 'seen.log'))))
        (self.folder / 'seen.log').unlink(missing_ok=True)
        return str(path)

    def run_main(self, script, *options, optional=None):
        """(exit status, printed text, the report) for the script as the only suite, which --shards may split.
        optional: {(script, test): why}, skips declared optional for release mode."""
        report = self.folder / 'report.json'
        out = io.StringIO()
        saved = os.dup(2)
        self.addCleanup(os.close, saved)
        with contextlib.ExitStack() as stack:
            for patch in (mock.patch.object(sys, 'argv', ['run.py', *options, '--report', str(report), 'made-up']),
                          mock.patch.object(run, 'SUITES', {'made-up': [script]}),
                          mock.patch.object(run, 'SPLITS', {script: 1}),
                          mock.patch.object(run, 'OPTIONAL_SKIPS', optional or {}),
                          contextlib.redirect_stdout(out)):
                stack.enter_context(patch)
            with open(os.devnull, 'w') as nowhere:
                os.dup2(nowhere.fileno(), 2)
                try:
                    code = run.main()
                finally:
                    os.dup2(saved, 2)
        return code, out.getvalue(), json.loads(report.read_text())

    def seen(self):
        """[(test, home, socket, tmux folder)] the tests noted."""
        path = self.folder / 'seen.log'
        return [tuple(line.split('|')) for line in path.read_text().splitlines()] if path.exists() else []

    def test_the_listing_names_every_test_and_runs_none(self):
        script = self.script(SCRIPT)
        home = self.folder / 'home'
        support.stage_everything(home)
        self.assertEqual(run.list_tests(script, support.environment(home), self.folder), (EVERY_ID, None))
        self.assertEqual(self.seen(), [])

    def test_a_sharded_run_gives_the_results_of_a_serial_one(self):
        script = self.script(SCRIPT)
        serial_code, _, serial = self.run_main(script)
        serial_seen = self.seen()
        script = self.script(SCRIPT)
        code, printed, sharded = self.run_main(script, '--shards', '3')
        for field in ('found', 'started', 'executed', 'passed', 'failed', 'errors', 'expected_failures',
                      'unexpected_successes', 'skipped', 'verdict', 'exit', 'safety'):
            self.assertEqual(sharded['suites'][0][field], serial['suites'][0][field], field)
        self.assertEqual((serial['suites'][0]['found'], serial['suites'][0]['executed'], serial['suites'][0]['passed'],
                          serial['suites'][0]['failed'], serial['suites'][0]['errors']), (12, 11, 7, 1, 1))
        self.assertEqual((serial['suites'][0]['shards'], sharded['suites'][0]['shards']), (1, 3))
        self.assertEqual((code, serial_code), (1, 1))   # the made-up failure and error fail it either way
        self.assertEqual(sharded['totals'], serial['totals'])
        self.assertIn('3 shards', printed)
        self.assertIn('[made_up 1/3] ', printed)
        self.assertIn('[made_up 3/3] ', printed)
        # Every test ran once, wherever it ran.
        self.assertEqual(sorted(test for test, *_ in self.seen()), sorted(test for test, *_ in serial_seen))
        self.assertEqual(len(self.seen()), 11)

    def test_a_release_run_in_shards_writes_the_report_of_a_serial_release_run(self):
        # --require-all --shards N --report: the same per-suite counts, the same skips and the same required skips as
        # the serial run, whether the one skip is declared optional or not. Only the time and the shard count differ.
        for declared in (False, True):
            with self.subTest(skip_declared_optional=declared):
                script = self.script(SCRIPT)
                optional = {(script, 'Child.test_own_skip'): 'made up'} if declared else {}
                serial_code, _, serial = self.run_main(script, '--require-all', optional=optional)
                script = self.script(SCRIPT)
                optional = {(script, 'Child.test_own_skip'): 'made up'} if declared else {}
                code, _, sharded = self.run_main(script, '--require-all', '--shards', '4', optional=optional)
                self.assertEqual(code, serial_code)
                (one,), (four,) = serial['suites'], sharded['suites']
                self.assertEqual((one['shards'], four['shards']), (1, 4))
                for report in (one, four):   # what differs by how it ran: the time, the shards, the order of outcomes
                    del report['seconds'], report['shards'], report['start'], report['end'], report['overlapped']
                    del report['unit'], report['rerun']
                    report['tests'] = sorted(report['tests'], key=json.dumps)
                self.assertEqual(four, one)
                how = ('suites', 'mode', 'wall_seconds', 'units', 'pressure')   # how it ran: its shards and its time
                self.assertEqual({key: value for key, value in sharded.items() if key not in how},
                                 {key: value for key, value in serial.items() if key not in how})
                self.assertEqual((serial['mode']['shards'], sharded['mode']['shards']), (1, 4))
                self.assertEqual(len(sharded['required_skips']), 0 if declared else 1)
                self.assertEqual(sharded['suites'][0]['skipped'][0]['optional'], declared)

    def test_every_shard_has_a_home_a_socket_and_a_tmux_folder_of_its_own(self):
        script = self.script(SCRIPT)
        self.run_main(script, '--shards', '3')
        seen = self.seen()
        homes, sockets, folders = ({row[index] for row in seen} for index in (1, 2, 3))
        self.assertEqual((len(homes), len(sockets), len(folders)), (3, 3, 3), seen)
        for home in homes:
            self.assertRegex(home, r'/wbt-u-[^/]+/home$')
        for socket in sockets:
            self.assertRegex(socket, r'^workbench-tests-\d+$')
            self.assertNotEqual(socket, support.LIVE_SOCKET)
        # One shard's tests all ran in that shard's own folders.
        by_home = {}
        for _test, home, socket, folder in seen:
            by_home.setdefault(home, set()).add((socket, folder))
        self.assertTrue(all(len(pairs) == 1 for pairs in by_home.values()), by_home)

    def test_a_script_with_one_test_is_not_split(self):
        script = self.script(HEAD + 'import unittest\nclass One(unittest.TestCase):\n'
                             '    def test_a(self):\n        pass\nunittest.main()\n')
        code, printed, report = self.run_main(script, '--shards', '4')
        self.assertEqual((code, report['suites'][0]['shards'], report['suites'][0]['passed']), (0, 1, 1))

    def test_a_shard_that_loses_its_tests_fails_the_suite_and_says_how(self):
        code, printed, report = self.run_main(self.script(DIES), '--shards', '2')
        suite = report['suites'][0]
        self.assertEqual((code, suite['verdict']), (1, 'FAIL'))
        self.assertTrue(any('shards found' in problem for problem in suite['safety']), suite['safety'])
        self.assertNotEqual(suite['exit'], 0)

    def test_a_script_whose_main_ignores_the_tests_it_is_given_fails_the_suite_and_says_how(self):
        # What agents/v3/test_four3_fake.py does: its main always runs one whole class, so every shard runs all of it.
        forced = HEAD + ('import sys, unittest\nclass Forced(unittest.TestCase):\n    def test_a(self):\n        pass\n'
                         '    def test_b(self):\n        pass\n    def test_c(self):\n        pass\n'
                         "unittest.main(argv=[sys.argv[0], 'Forced'] + sys.argv[1:])\n")
        code, printed, report = self.run_main(self.script(forced), '--shards', '3')
        suite = report['suites'][0]
        self.assertEqual((code, suite['verdict']), (1, 'FAIL'))
        self.assertGreater(suite['found'], 3)
        self.assertTrue(any('found' in problem and "script's 3 tests" in problem for problem in suite['safety']),
                        suite['safety'])

    def test_naming_no_shards_or_a_negative_number_is_refused(self):
        for bad in ('0', '-2'):
            with self.assertRaises(SystemExit), contextlib.redirect_stderr(io.StringIO()):
                self.run_main(self.script(SCRIPT), '--shards', bad)


if __name__ == '__main__':
    unittest.main(verbosity=2)
