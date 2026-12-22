#!/usr/bin/env python3
"""tests/run.py's results are the ones that happened: a skipped test is never counted as passed, a suite that passed no
check is SKIP rather than PASS, release mode (--require-all) fails on a skip nobody declared optional, and a safety
problem found only at the final cleanup still fails the run. Each test runs the runner in this process on made-up
suites written to a scratch folder. Run: tests/run.py repo (or run this file directly)."""
import ast
import contextlib
import io
import json
import os
from pathlib import Path
import shutil
import sys
import tempfile
import unittest
from unittest import mock

TESTS = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(TESTS))
import support  # noqa: E402
import run  # noqa: E402

support.home()

HEAD = f'import sys\nsys.path.insert(0, {str(TESTS)!r})\nimport support\nsupport.home()\n'
CONFORMANCE = 'relay/conformance/test_conformance.py'
# Two passes, one skip and one failure; a test also prints a PASS line, as some suites do, which must not count twice.
MIXED = HEAD + '''import unittest
class Mixed(unittest.TestCase):
    def test_passes(self):
        print('PASS: printed by a test')
    def test_passes_too(self):
        pass
    @unittest.skip('a made-up reason')
    def test_skips(self):
        pass
    def test_fails(self):
        self.fail('made up')
unittest.main()
'''
# One of each outcome unittest knows: a pass, a skip, an expected failure and an unexpected success (which fails it).
EVERY_OUTCOME = HEAD + '''import unittest
class Outcomes(unittest.TestCase):
    def test_passes(self):
        pass
    @unittest.skip('a made-up reason')
    def test_skips(self):
        pass
    @unittest.expectedFailure
    def test_fails_as_expected(self):
        self.fail('a known fault')
    @unittest.expectedFailure
    def test_passes_unexpectedly(self):
        pass
unittest.main()
'''
# A known fault marked as an expected failure: the suite passes, and the failure is still reported.
KNOWN_FAULT = HEAD + '''import unittest
class Known(unittest.TestCase):
    def test_passes(self):
        pass
    @unittest.expectedFailure
    def test_known_fault(self):
        self.fail('a known fault')
unittest.main()
'''
# unittest says "Ran 3 tests ... OK (skipped=1)": 2 passed, 1 skipped, for want of a tool this machine lacks.
NEEDS_A_TOOL = HEAD + '''import shutil, unittest
class Some(unittest.TestCase):
    def test_one(self):
        pass
    def test_two(self):
        pass
    @unittest.skipUnless(shutil.which('no-such-tool-for-workbench-tests'), 'needs no-such-tool-for-workbench-tests')
    def test_needs_a_tool(self):
        pass
unittest.main()
'''
ALL_SKIPPED = HEAD + '''import unittest
@unittest.skip('nothing here can run today')
class Nothing(unittest.TestCase):
    def test_a(self):
        pass
    def test_b(self):
        pass
unittest.main()
'''
# A plain script that skips its checks and exits 0, as the agent-budget suite does while other jobs run.
SKIPS_ITS_CHECKS = HEAD + ('print("SKIP: other jobs are running right now, so exact numbers cannot be asserted:")\n'
                           'print("(the status the script printed)")\nsys.exit(0)\n')
PLAIN_PASSES = HEAD + 'print("PASS: one")\nprint("PASS  two")\n'
# Writes scratch the way tests do; the caller's TMPDIR is named by CALLERS.
USES_TEMPORARY_FILES = HEAD + '''import os, tempfile, unittest
class Temporary(unittest.TestCase):
    def test_scratch_goes_to_the_runs_own_folder(self):
        folder = tempfile.mkdtemp(prefix='made-up-')
        with open(os.path.join(folder, 'note.txt'), 'w') as note:
            note.write('scratch')
        self.assertNotIn(CALLERS, folder)
        self.assertNotIn(CALLERS, os.environ['HOME'])   # the runner's staged home and scratch folder
        self.assertTrue(folder.startswith(os.environ['TMPDIR'] + os.sep), folder)
unittest.main()
'''
# Leaves a process behind that keeps writing to the suite's output after the suite has ended.
LEAVES_A_WRITER = HEAD + '''import subprocess
subprocess.Popen([sys.executable, '-c', 'import time\\nfor _ in range(300):\\n    print("still here", flush=True)\\n    time.sleep(0.1)'])
print('PASS: started a writer')
'''
SAYS_NOTHING = HEAD
CLEAN = HEAD + '''import unittest
class Clean(unittest.TestCase):
    def test_a(self):
        pass
unittest.main()
'''
# A suite that reads only the checkout and never imports support, as test_architecture.py does; it also checks that
# it runs as `python3 script.py` would: as __main__, its own folder first on sys.path, its arguments in sys.argv.
WITHOUT_SUPPORT = '''import os, sys, unittest
class Alone(unittest.TestCase):
    def test_runs_as_a_script(self):
        self.assertEqual(sys.path[0], os.path.dirname(os.path.abspath(__file__)))
        self.assertEqual(os.path.abspath(sys.argv[0]), os.path.abspath(__file__))
    def test_the_counts_file_is_not_passed_on(self):
        self.assertNotIn('WORKBENCH_RESULTS', os.environ)
if __name__ == '__main__':
    unittest.main()
'''


def scratch(test):
    folder = Path(tempfile.mkdtemp(prefix='run-results-'))
    test.addCleanup(shutil.rmtree, folder, ignore_errors=True)
    return folder


class Runner(unittest.TestCase):
    def runner(self, scripts, *options, optional=None, report=False, patches=(), plain=()):
        """tests/run.py on made-up suites {name: source}: (exit status, what it printed, the --report JSON or None).
        optional: {(suite name, test): why}, declared for the script that suite runs. patches: applied around the run
        only (this test's own folders are made before). plain: the suites whose script is counted from its printed
        lines by design (COUNTED_FROM_OUTPUT); every other one must leave a record."""
        folder = scratch(self)
        suites = {}
        for name, text in scripts.items():
            (folder / f'{name}.py').write_text(text)
            suites[name] = [str(folder / f'{name}.py')]
        declared = {(suites[name][0], test): why for (name, test), why in (optional or {}).items()}
        printed = tuple(suites[name][0] for name in plain)
        return self.main(folder, suites, options, report, mock.patch.object(run, 'OPTIONAL_SKIPS', declared, create=True),
                         mock.patch.object(run, 'COUNTED_FROM_OUTPUT', printed), *patches)

    def main(self, folder, suites, options, report, *patches):
        """run.main() with these suites and options, its report in folder; the suites' standard error is kept out of
        this suite's log, where a made-up "FAIL: test_fails" would read as a real one."""
        argv = ['run.py', *options, *(['--report', str(folder / 'report.json')] if report else []), *suites]
        out = io.StringIO()
        with contextlib.ExitStack() as stack:
            errors = stack.enter_context(open(folder / 'stderr', 'w+'))
            for patch in (mock.patch.object(sys, 'argv', argv), mock.patch.object(run, 'SUITES', suites), *patches,
                          contextlib.redirect_stdout(out), contextlib.redirect_stderr(errors)):
                stack.enter_context(patch)
            saved = os.dup(2)
            os.dup2(errors.fileno(), 2)
            try:
                code = run.main()
            finally:
                os.dup2(saved, 2)
                os.close(saved)
            errors.seek(0)
            self.stderr = errors.read()
        return code, out.getvalue(), json.loads((folder / 'report.json').read_text()) if report else None

    def conformance(self, unsupported=None):
        """The conformance suite, copied into a scratch tests folder (its support.py a link to this checkout's), run in
        release mode with the runner's own declarations. unsupported: a pair scenario given a vocabulary no engine
        reads, as if it had lost its engine (version 4 reads addressed words for the pair, so those no longer do)."""
        tests = scratch(self) / 'tests'
        shutil.copytree(TESTS / 'relay/conformance', tests / 'relay/conformance',
                        ignore=shutil.ignore_patterns('__pycache__'))
        # The engines load agent-pair and its package through the relay tests' loader.
        shutil.copytree(TESTS / 'relay/legacy_split', tests / 'relay/legacy_split',
                        ignore=shutil.ignore_patterns('__pycache__', 'traces'))
        # The loader installs the relay tests' stand-in screen, which sits beside those folders.
        shutil.copy2(TESTS / 'relay/fake_screen.py', tests / 'relay/fake_screen.py')
        (tests / 'support.py').symlink_to(TESTS / 'support.py')
        if unsupported:
            scenarios = tests / 'relay/conformance/conformance_scenarios.py'
            old = f"case(name='{unsupported}', shape='pair', finding='basic',"
            self.assertEqual(scenarios.read_text().count(old), 1, old)
            scenarios.write_text(scenarios.read_text().replace(
                old, f"case(name='{unsupported}', shape='pair', words='unread', finding='basic',"))
        return self.main(tests.parent, {'conformance': [CONFORMANCE]}, ['--require-all'], True,
                         mock.patch.object(run, 'HERE', tests))

    def line(self, printed, name):
        """The suite's line in the summary."""
        summary = printed.rsplit('\nSummary', 1)[1]
        return next(line for line in summary.splitlines() if line.split()[1:2] == [name])

    def test_skipped_tests_are_counted_apart_from_passed_ones(self):
        code, printed, report = self.runner({'mixed': MIXED, 'some': NEEDS_A_TOOL}, report=True)
        self.assertEqual(code, 1)
        self.assertTrue(self.line(printed, 'mixed').lstrip().startswith('FAIL'))
        self.assertIn('4 found, 3 executed: 2 passed, 1 failed, 0 errors, 0 failed as expected, 0 passed unexpectedly; '
                      '1 skipped', self.line(printed, 'mixed'))
        self.assertTrue(self.line(printed, 'some').lstrip().startswith('PASS'))
        self.assertIn('3 found, 2 executed: 2 passed, 0 failed, 0 errors, 0 failed as expected, 0 passed unexpectedly; '
                      '1 skipped', self.line(printed, 'some'))
        mixed, some = report['suites']
        self.assertEqual({k: mixed[k] for k in ('suite', 'verdict', 'exit', 'found', 'started', 'executed', 'passed',
                                                'failed', 'errors')},
                         {'suite': 'mixed', 'verdict': 'FAIL', 'exit': 1, 'found': 4, 'started': 4, 'executed': 3,
                          'passed': 2, 'failed': 1, 'errors': 0})
        self.assertEqual(mixed['skipped'], [{'test': 'Mixed.test_skips', 'reason': 'a made-up reason', 'optional': False}])
        self.assertEqual((some['verdict'], some['passed'], len(some['skipped'])), ('PASS', 2, 1))
        self.assertFalse(report['green'])

    def test_expected_failures_and_unexpected_successes_are_reported(self):
        code, printed, report = self.runner({'every': EVERY_OUTCOME, 'known': KNOWN_FAULT}, report=True)
        self.assertEqual(code, 1)
        every, known = self.line(printed, 'every'), self.line(printed, 'known')
        self.assertTrue(every.lstrip().startswith('FAIL'), every)   # the unexpected success fails it, and the line says so
        self.assertIn('4 found, 3 executed: 1 passed, 0 failed, 0 errors, 1 failed as expected, 1 passed unexpectedly; '
                      '1 skipped', every)
        self.assertTrue(known.lstrip().startswith('PASS'), known)
        self.assertIn('2 found, 2 executed: 1 passed, 0 failed, 0 errors, 1 failed as expected, 0 passed unexpectedly; '
                      '0 skipped', known)
        after = printed.rsplit('\nSummary', 1)[1]
        for test in ('Outcomes.test_fails_as_expected', 'Outcomes.test_passes_unexpectedly', 'Known.test_known_fault'):
            self.assertIn(test, after)
        self.assertIn('tests: 2 passed, 0 failed, 0 errors, 2 failed as expected, 1 passed unexpectedly; 1 skipped', after)
        suites = {suite['suite']: suite for suite in report['suites']}
        self.assertEqual((suites['every']['found'], suites['every']['started'], suites['every']['executed']), (4, 4, 3))
        self.assertEqual(suites['every']['expected_failures'], ['Outcomes.test_fails_as_expected'])
        self.assertEqual(suites['every']['unexpected_successes'], ['Outcomes.test_passes_unexpectedly'])
        self.assertEqual(suites['known']['expected_failures'], ['Known.test_known_fault'])
        self.assertEqual(report['totals'], {'passed': 2, 'failed': 0, 'errors': 0, 'expected_failures': 2,
                                            'unexpected_successes': 1, 'skipped': 1})

    def test_a_unittest_suite_is_counted_without_importing_support(self):
        code, printed, _ = self.runner({'alone': WITHOUT_SUPPORT})
        self.assertIn('2 found, 2 executed: 2 passed, 0 failed, 0 errors, 0 failed as expected, 0 passed unexpectedly; '
                      '0 skipped', self.line(printed, 'alone'))
        self.assertEqual(code, 0, self.stderr)

    def test_a_suite_that_passed_no_check_is_skip_not_pass(self):
        code, printed, report = self.runner({'budget': SKIPS_ITS_CHECKS, 'nothing': ALL_SKIPPED, 'silent': SAYS_NOTHING,
                                             'plain': PLAIN_PASSES}, report=True, plain=('budget', 'silent', 'plain'))
        self.assertEqual(code, 0)   # skips leave an ordinary run green
        for name in ('budget', 'nothing', 'silent'):
            self.assertTrue(self.line(printed, name).lstrip().startswith('SKIP'), self.line(printed, name))
        self.assertIn('? found, 0 executed: 0 passed, 0 failed, 0 errors, 0 failed as expected, 0 passed unexpectedly; '
                      '1 skipped', self.line(printed, 'budget'))
        self.assertIn('2 found, 0 executed: 0 passed, 0 failed, 0 errors, 0 failed as expected, 0 passed unexpectedly; '
                      '2 skipped', self.line(printed, 'nothing'))
        self.assertTrue(self.line(printed, 'plain').lstrip().startswith('PASS'))
        self.assertIn('? found, 2 executed: 2 passed, 0 failed, 0 errors, 0 failed as expected, 0 passed unexpectedly; '
                      '0 skipped', self.line(printed, 'plain'))
        verdicts = {suite['suite']: suite['verdict'] for suite in report['suites']}
        self.assertEqual(verdicts, {'budget': 'SKIP', 'nothing': 'SKIP', 'silent': 'SKIP', 'plain': 'PASS'})
        budget = report['suites'][0]['skipped']
        self.assertEqual(budget, [{'test': '(SKIP line)', 'reason': 'other jobs are running right now, so exact numbers '
                                   'cannot be asserted', 'optional': False}])

    def test_release_mode_fails_on_a_skip_nobody_declared_optional(self):
        self.assertEqual(self.runner({'some': NEEDS_A_TOOL})[0], 0)
        code, printed, report = self.runner({'some': NEEDS_A_TOOL}, '--require-all', report=True)
        self.assertEqual(code, 1)
        self.assertIn('Some.test_needs_a_tool', printed.rsplit('\nSummary', 1)[1])
        self.assertFalse(report['green'])
        self.assertTrue(report['require_all'])
        self.assertEqual(self.runner({'budget': SKIPS_ITS_CHECKS}, '--require-all')[0], 1)
        self.assertEqual(self.runner({'clean': CLEAN}, '--require-all')[0], 0)

    def test_a_skip_declared_optional_leaves_release_mode_green(self):
        code, printed, report = self.runner({'some': NEEDS_A_TOOL}, '--require-all', report=True,
                                            optional={('some', 'Some.test_needs_a_tool'): 'the made-up tool is optional'})
        self.assertEqual(code, 0, printed)
        self.assertEqual(report['suites'][0]['skipped'][0]['optional'], True)
        self.assertTrue(report['green'])
        self.assertIn('the made-up tool is optional', printed.rsplit('\nSummary', 1)[1])

    def test_the_runners_deferred_scenarios_are_the_suites(self):
        # DEFERRED in the conformance data, read as text: the runner declares exactly those, and nothing else there.
        tree = ast.parse((TESTS / 'relay/conformance/conformance_scenarios.py').read_text())
        deferred = next(ast.literal_eval(node.value) for node in tree.body if isinstance(node, ast.Assign)
                        and [getattr(target, 'id', None) for target in node.targets] == ['DEFERRED'])
        self.assertEqual(set(run.DEFERRED_SCENARIOS), deferred)
        self.assertEqual(len(run.DEFERRED_SCENARIOS), len(deferred))
        self.assertEqual({test for script, test in run.OPTIONAL_SKIPS if script == CONFORMANCE},
                         {f'Scenarios.test_{name}__no_engine' for name in deferred})

    def test_release_mode_fails_when_a_supported_scenario_loses_its_engine(self):
        # Since version 4 every scenario has an engine: none is deferred, none skips, and release mode is green.
        code, printed, report = self.conformance()
        self.assertEqual(code, 0, printed + '\n' + self.stderr[-3000:])   # the suite's own traceback, when it fails
        deferred = sorted(skip['test'] for skip in report['suites'][0]['skipped'])
        self.assertEqual(deferred, sorted(test for script, test in run.OPTIONAL_SKIPS if script == CONFORMANCE))
        self.assertEqual(len(deferred), 0)
        # An ordinary scenario that loses its engine skips with the same words, and release mode fails on it. (The
        # suite's own check, that only DEFERRED cases may have no engine, fails it too; the runner must not need that.)
        code, printed, report = self.conformance('pair_report_goes_back_and_done_ends')
        self.assertEqual(code, 1, printed)
        self.assertEqual([(skip['test'], skip['reason'].split(' (')[0]) for skip in report['required_skips']],
                         [('Scenarios.test_pair_report_goes_back_and_done_ends__no_engine', 'no engine supports it yet')])

    def test_the_callers_temporary_folder_stays_untouched(self):
        # The caller's TMPDIR names a second home of someone's; neither the runner's scratch home nor a suite's
        # temporary files may land there. (tempfile caches its folder, so the cache is cleared for the run.)
        other = scratch(self) / 'another-home'
        other.mkdir()
        code, printed, report = self.runner(
            {'temporary': USES_TEMPORARY_FILES.replace('CALLERS', repr(str(other)))}, report=True,
            patches=(mock.patch.dict(os.environ, {'TMPDIR': str(other)}), mock.patch.object(tempfile, 'tempdir', None)))
        self.assertEqual(list(other.iterdir()), [])
        self.assertEqual((code, report['suites'][0]['passed']), (0, 1), printed + self.stderr)

    def test_a_suite_the_runner_could_not_start_is_a_required_skip(self):
        with mock.patch.object(run, 'command', return_value=None):
            code, printed, report = self.runner({'clean': CLEAN}, report=True)
            self.assertEqual(code, 0)
            self.assertTrue(self.line(printed, 'clean').lstrip().startswith('SKIP'))
            self.assertEqual(self.runner({'clean': CLEAN}, '--require-all')[0], 1)

    def test_a_leftover_that_keeps_writing_is_caught(self):
        # The suite's output stays open until the leftover check has run: a leftover writing to a closed pipe would
        # end (SIGPIPE) before the check could list it.
        code, printed, report = self.runner({'writer': LEAVES_A_WRITER}, report=True)
        self.assertEqual(code, 1)
        safety = report['suites'][0]['safety']
        self.assertEqual(len(safety), 1, printed)
        self.assertTrue(safety[0].startswith('left running: pid '), safety)
        self.assertEqual(report['suites'][0]['verdict'], 'FAIL')

    def test_a_safety_problem_found_only_at_the_final_cleanup_fails_the_run(self):
        real = support.check_after

        def at_the_end(home, wait=2.0, say=print):
            return real(home, wait=wait, say=say) + (['left running: pid 1: made up'] if wait == 0 else [])
        with mock.patch.object(support, 'check_after', at_the_end):
            code, printed, _ = self.runner({'clean': CLEAN})
        self.assertIn('SAFETY: left running: pid 1: made up', printed)
        self.assertTrue(self.line(printed, 'clean').lstrip().startswith('PASS'))
        self.assertEqual(code, 1)


if __name__ == '__main__':
    unittest.main()
