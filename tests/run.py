#!/usr/bin/env python3
"""Run the test suites against this checkout, installed into a scratch home.

  tests/run.py                  every suite
  tests/run.py --quick          every suite except the relay (which takes several minutes)
  tests/run.py memory repo      only the named suites
  tests/run.py --keep           leave the scratch folder for inspection
  tests/run.py --require-all    release mode: a skipped check fails the run unless OPTIONAL_SKIPS declares it
  tests/run.py --report FILE    also write every suite's counts to FILE as JSON

The runner stages every component, the optional ones too, into a new folder under the
system temporary directory and runs each suite with HOME pointing there, so nothing
reads or changes the real home. The suites need tmux, git, bash and Python 3.11+; the
workspace check also needs Yazi, and the OpenCode sandbox tests bubblewrap. The menu-live
suite right-clicks in a real tmux client and reads its screen with pyte, which uv supplies;
without uv or pyte it is reported as skipped.

Each suite gets support.environment(): only an allowlist of the caller's variables, a private
tmux folder and socket, no screen, traps for power-off, dialogs, notifications and the like,
and a PATH without the real home's folders (see tests/support.py). After each suite, a process
it left running or a call one of its traps recorded fails it; the processes are listed, then
stopped by pid. A safety problem found at the final cleanup fails the run too.

Results. Each suite's summary line gives the tests it found and executed (ran to an outcome; skips
are not counted), then how many passed, failed, stopped on an error, failed as expected (a known
fault the test marks with expectedFailure), passed unexpectedly (a marked fault that no longer
fails) and were skipped, each apart: unittest's "Ran 65 tests ... OK (skipped=1)" is 65 found,
64 executed, 64 passed, 1 skipped. The tests that failed as expected or passed unexpectedly are
listed by name, as are the skipped ones with their reasons. A unittest suite hands its counts over
through support.py (the file named in WORKBENCH_RESULTS); a plain script is counted by the lines
it prints that start with PASS, FAIL or SKIP. A suite is FAIL when it exits non-zero, a test
fails, errors or passes unexpectedly, or a safety problem is found; SKIP when it passed no check
(everything skipped, the runner could not start it, or no result reached the runner); PASS
otherwise. Skips and expected failures leave an ordinary run green.

Release mode (--require-all) also fails the run on every skip that OPTIONAL_SKIPS does not
declare and on every suite that passed no check, so a release claims only what ran. Run it with
WORKBENCH_ONLINE=1, or the online checks skip.
"""
import argparse
import codecs
from dataclasses import asdict, dataclass, field
import json
import os
from pathlib import Path
import re
import select
import shutil
import subprocess
import sys
import tempfile
import time

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import support  # noqa: E402

SUITES = {
    'repo': ['repo/test_repo.py', 'repo/test_publication.py', 'repo/test_test_safety.py', 'repo/test_run_results.py',
             'repo/test_architecture.py', 'repo/test_boundaries.py'],
    'standards': ['repo/test_standards.py'],
    'installer': ['installer/test_installer.py', 'installer/test_memory_rules_merge.py', 'installer/test_generations.py'],
    'memory': ['memory/test_ai_memory.py', 'memory/starter/test_starter_content.py',
               'memory/starter/test_starter_privacy.py'],
    'copy': ['workspace/test_copy_everything.py'],
    'workspace': ['workspace/check_workspace.py', 'workspace/test_reopen.py', 'workspace/test_agent_names.py',
                  'workspace/test_open_path.py', 'workspace/test_foreign_agent.py', 'workspace/package_api/test_api.py'],
    'menu': ['workspace/test_menu.py', 'workspace/optional_task/test_optional_task.py'],
    'palette': ['workspace/test_palette.py', 'workspace/test_role_paint.py', 'workspace/test_listbox.py'],
    'menu-live': ['workspace/test_menu_live.py'],
    'four': ['agents/test_four_policy.py', 'agents/test_four_fake.py',
             'agents/v3/test_words.py', 'agents/v3/test_policy.py', 'agents/v3/test_controls.py',
             'agents/v3/test_four3_fake.py', 'agents/test_controls_projection.py'],
    # The relay's independent oracle (hand-written expected outcomes, both shapes) and its exact texts, in process.
    'conformance': ['relay/conformance/test_conformance.py', 'relay/legacy_golden/test_legacy_golden.py',
                    'relay/legacy_golden/test_texts_doc.py'],
    # agent-pair as a thin launcher over its wb_relay package: the same help, output, files, briefs and names as the
    # one file had (differential traces), its entry points, version 3 under a qualified name, and the legacy fixes.
    'legacy-split': ['relay/legacy_split/test_traces.py', 'relay/legacy_split/test_entry_points.py',
                     'relay/legacy_split/test_v3_loader.py', 'relay/legacy_split/test_legacy_fixes.py'],
    'safety': ['agents/test_safety_gaps.py'],
    'opencode': ['agents/test_opencode.py'],
    'budget': ['agents/test_agent_budget.py'],
    # The views deck (docs/views): build.py --check against the code, the inventory, the page's size and producers.
    'views': ['views/test_views.py'],
    'relay': ['agents/test_offline.py'],
}
SLOW = {'relay'}
# Scripts that need pyte (a terminal emulator) to read a real tmux client's screen.
NEEDS_PYTE = {'workspace/test_menu_live.py'}
# Skips that leave release mode green, each named exactly: {(script, test): why}. Every other skip is a check the run did
# not make. Most are one branch of a pair whose other branch runs, so nothing goes untested. The conformance suite's
# are the scenarios deliberately written ahead for the next relay engine: the same names as DEFERRED in
# tests/relay/conformance/conformance_scenarios.py (test_run_results.py keeps the two equal; the runner does not import
# test data). Any other scenario that finds no engine skips with the same words, and release mode fails on it.
DEFERRED_TO_THE_NEXT_ENGINE = ('a scenario written ahead for the next relay engine (a shape or words no engine runs '
                               'yet); it runs once an engine supports them')
DEFERRED_SCENARIOS = ('lwc_one_request_one_edge', 'lwc_ladder_quotes_only_addressed_parts',
                      'pair_addressed_one_request_one_edge',
                      'pair_addressed_failed_delivery_is_not_settled_by_an_unrelated_turn',
                      'pair_addressed_ladder_quotes_only_addressed_parts', 'pair_addressed_repair_goes_before_ordinary_mail',
                      'pair_addressed_cancel_of_a_selected_start',
                      'pair_addressed_ordinary_fyis_keep_body_audience_and_identity')
OPTIONAL_SKIPS = {
    **{('relay/conformance/test_conformance.py', f'Scenarios.test_{name}__no_engine'): DEFERRED_TO_THE_NEXT_ENGINE
       for name in DEFERRED_SCENARIOS},
    ('workspace/test_menu_live.py',
     'LiveMenu.test_four_agent_steps_name_where_you_are_and_the_last_agent_becomes_the_coder'):
        'runs only while Pair four agents is switched on; LiveMenu.test_pair_four_agents_shows_dimmed_while_being_merged '
        'runs otherwise',
    ('workspace/test_menu_live.py', 'LiveMenu.test_pair_four_agents_shows_dimmed_while_being_merged'):
        'runs only while Pair four agents is switched off; '
        'LiveMenu.test_four_agent_steps_name_where_you_are_and_the_last_agent_becomes_the_coder runs otherwise',
    ('agents/test_opencode.py', 'Wrapper.test_version_works_anywhere'):
        'needs OpenCode itself, which the staged home never holds; '
        'Wrapper.test_without_opencode_the_wrapper_says_how_to_install_it runs instead',
    ('agents/test_opencode.py', 'Wrapper.test_without_opencode_the_wrapper_says_how_to_install_it'):
        'runs only while OpenCode itself is missing; Wrapper.test_version_works_anywhere runs otherwise',
}
# A plain script's result lines: "PASS: what", "FAIL  what", "SKIP: why".
MARK = re.compile(r'(PASS|FAIL|SKIP)(?:$|:\s*|\s+)(.*)')
WHOLE_SUITE = '(the whole suite)'
SKIP_LINE = '(SKIP line)'


@dataclass
class Result:
    """One suite script's outcome. found: the tests unittest found; started: unittest's testsRun, every test begun,
    skipped ones included; executed: the tests that reached an outcome other than a skip. found and started are None
    where nothing counted them (a plain script, or one the runner could not start)."""
    suite: str
    script: str
    exit: int | None = None    # None: the runner could not start it
    seconds: float = 0.0
    counted_by: str = ''       # 'unittest', 'its output' (PASS/FAIL/SKIP lines) or 'runner'
    found: int | None = None
    started: int | None = None
    executed: int = 0
    passed: int = 0
    failed: int = 0
    errors: int = 0
    expected_failures: list = field(default_factory=list)      # test names: known faults the tests mark as such
    unexpected_successes: list = field(default_factory=list)   # test names: a marked fault that passed (fails the suite)
    skipped: list = field(default_factory=list)   # {'test', 'reason', 'optional'[, 'why']}
    safety: list = field(default_factory=list)

    @property
    def verdict(self):
        if self.exit is None:
            return 'SKIP'
        if self.exit or self.failed or self.errors or self.unexpected_successes or self.safety:
            return 'FAIL'
        return 'PASS' if self.passed else 'SKIP'

    def required_skips(self):
        """What release mode fails on: each skip not declared optional, and a suite that passed no check."""
        required = [skip for skip in self.skipped if not skip['optional']]
        if self.verdict == 'SKIP' and not required:
            required.append({'test': WHOLE_SUITE, 'reason': 'it passed no check', 'optional': False})
        return required

    def counts(self):
        found = '?' if self.found is None else self.found
        return f'{found} found, {self.executed} executed: ' + outcomes(
            self.passed, self.failed, self.errors, len(self.expected_failures), len(self.unexpected_successes),
            len(self.skipped))


def outcomes(passed, failed, errors, expected_failures, unexpected_successes, skipped):
    return (f'{passed} passed, {failed} failed, {errors} errors, {expected_failures} failed as expected, '
            f'{unexpected_successes} passed unexpectedly; {skipped} skipped')


# Every suite script starts through this: support.record_results() hooks unittest first, so a unittest suite hands over
# its counts whether or not it imports support; then the script runs as `python3 <script>` would (as __main__, with
# its own sys.argv and sys.path, importing support and the installer itself). The counts file is taken out of the
# environment its tests see. One line, so process listings and the traps' log show it on one line.
BOOTSTRAP = '; '.join([
    'import os, runpy, sys',
    'script = sys.argv[1]',
    'sys.argv[:] = sys.argv[1:]',
    'sys.path[0] = os.path.dirname(os.path.abspath(script))',
    'path = list(sys.path)',
    f'sys.path.insert(0, {str(HERE)!r})',
    'import support',
    'support.record_results(os.environ.pop(support.RESULTS, None))',
    'sys.path[:] = path',
    "[sys.modules.pop(name) for name in list(sys.modules) if name.split('.')[0] in ('support', 'installer')]",
    "runpy.run_path(script, run_name='__main__')",
])


def command(script, env):
    """How to run a script: with uv supplying pyte where it is needed, else plain Python; None when pyte is missing."""
    run = ['-c', BOOTSTRAP, str(HERE / script)]
    if script not in NEEDS_PYTE:
        return [sys.executable, *run]
    uv = shutil.which('uv', path=env['PATH'])
    if uv:
        return [uv, 'run', '--quiet', '--no-project', '--with', 'pyte', 'python', *run]
    try:
        import pyte  # noqa: F401
    except ImportError:
        return None
    return [sys.executable, *run]


def run_suite(argv, cwd, env, linger=2.0):
    """Run one suite script with its standard output passed through as it comes (standard error, where unittest
    reports, stays the runner's own). Returns its exit status, the (word, text) of each line it printed that starts
    with PASS, FAIL or SKIP, and its output pipe, still open. Something the suite left running may hold that pipe: once
    the suite has ended, its output is read for linger seconds at most. The caller closes the pipe only after the
    leftover check, because a leftover that wrote to a closed pipe would end (SIGPIPE) before the check could see it."""
    process = subprocess.Popen(argv, cwd=cwd, env=env, stdout=subprocess.PIPE)
    decoder = codecs.getincrementaldecoder('utf-8')(errors='replace')
    pipe, marks, partial, ended = process.stdout.fileno(), [], '', None

    def take(text):
        nonlocal partial
        sys.stdout.write(text)
        sys.stdout.flush()
        lines = (partial + text).split('\n')
        partial = lines.pop()
        marks.extend(match.groups() for match in map(MARK.match, lines) if match)

    try:
        while True:
            if ended is None and process.poll() is not None:
                ended = time.monotonic()
            if ended is not None and time.monotonic() > ended + linger:
                break
            if not select.select([pipe], [], [], 0.5)[0]:
                continue
            chunk = os.read(pipe, 65536)
            if not chunk:
                break
            take(decoder.decode(chunk))
    except BaseException:
        process.stdout.close()
        raise
    take(decoder.decode(b'', final=True) + ('\n' if partial else ''))
    return process.wait(), marks, process.stdout


def count(result, record, marks, optional):
    """Fill in result's counts: from the suite's unittest records when it wrote any, else from its result lines."""
    try:
        lines = record.read_text().splitlines()
    except FileNotFoundError:
        lines = []
    records = []
    for line in lines:
        try:
            records.append(json.loads(line))
        except ValueError:
            continue

    def skip(test, reason):
        """'optional': whether the skip leaves release mode green (OPTIONAL_SKIPS names it); 'why': the reason it may."""
        why = optional.get((result.script, test), '')
        return {'test': test, 'reason': reason, 'optional': bool(why), **({'why': why} if why else {})}

    if records:
        result.counted_by = 'unittest'
        for name in ('found', 'started', 'executed', 'passed', 'failed', 'errors'):
            setattr(result, name, sum(r[name] for r in records))
        for name in ('expected_failures', 'unexpected_successes'):
            setattr(result, name, [test for r in records for test in r[name]])
        result.skipped = [skip(test, reason) for r in records for test, reason in r['skipped']]
    else:
        result.counted_by = 'its output'
        words = [word for word, _ in marks]
        result.passed, result.failed = words.count('PASS'), words.count('FAIL')
        result.executed = result.passed + result.failed
        result.skipped = [skip(SKIP_LINE, text.rstrip(' :')) for word, text in marks if word == 'SKIP']


def totals(results):
    return {'passed': sum(r.passed for r in results), 'failed': sum(r.failed for r in results),
            'errors': sum(r.errors for r in results),
            'expected_failures': sum(len(r.expected_failures) for r in results),
            'unexpected_successes': sum(len(r.unexpected_successes) for r in results),
            'skipped': sum(len(r.skipped) for r in results)}


def summary(results, late, require_all, optional):
    """Print the summary; returns (green, the required skips)."""
    print('\nSummary (found: the tests a suite has; executed: those that ran to an outcome, skips not counted)')
    width = max((len(r.script) for r in results), default=0)
    for r in results:
        notes = [f'{r.seconds:.1f} s'] + ([f'exit {r.exit}'] if r.exit else [])
        notes += [f'{len(r.safety)} safety problem(s), listed above'] if r.safety else []
        print(f'  {r.verdict}  {r.suite:<10} {r.script:<{width}}  {r.counts()}  ({"; ".join(notes)})')
    for title, name in (('Passed unexpectedly (a known fault the test marks no longer fails: this fails the suite)',
                         'unexpected_successes'),
                        ('Failed as expected (known faults the tests mark as expected failures)', 'expected_failures')):
        listed = [(r, test) for r in results for test in getattr(r, name)]
        if listed:
            print(f'\n{title}')
            for r, test in listed:
                print(f'  {r.script}  {test}')
    skips = [(r, skip) for r in results for skip in r.skipped]
    if skips:
        print('\nSkipped')
        for r, skip in skips:
            why = f'optional: {skip.get("why", "")}' if skip['optional'] else 'required in release mode'
            print(f'  {r.script}  {skip["test"]}: {skip["reason"]}  ({why})')
    verdicts = [r.verdict for r in results]
    print(f'\n{len(results)} suite scripts: {verdicts.count("PASS")} PASS, {verdicts.count("SKIP")} SKIP, '
          f'{verdicts.count("FAIL")} FAIL; tests: {outcomes(*totals(results).values())}')
    required = [(r, skip) for r in results for skip in r.required_skips()]
    reasons = [f'{verdicts.count("FAIL")} suite script(s) failed'] if 'FAIL' in verdicts else []
    reasons += [f'{len(late)} safety problem(s) at the final cleanup'] if late else []
    reasons += [f'release mode (--require-all): {len(required)} required skip(s)'] if require_all and required else []
    if reasons:
        print('Result: not green: ' + '; '.join(reasons))
    elif required:
        print(f'Result: green, with {len(required)} skip(s) a release run (--require-all) would fail on')
    else:
        print('Result: green')
    return not reasons, required


def main():
    if sys.version_info < (3, 11):
        sys.exit('The tests need Python 3.11 or newer.')
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument('suites', nargs='*', metavar='SUITE', help='any of: ' + ', '.join(SUITES))
    parser.add_argument('--quick', action='store_true', help='skip the slow relay suite')
    parser.add_argument('--keep', action='store_true', help='keep the scratch folder')
    parser.add_argument('--require-all', action='store_true',
                        help='release mode: any skip not declared in OPTIONAL_SKIPS fails the run')
    parser.add_argument('--report', metavar='FILE', type=Path, help='also write the results to FILE as JSON')
    args = parser.parse_args()
    unknown = [name for name in args.suites if name not in SUITES]
    if unknown:
        parser.error('unknown suite(s): ' + ', '.join(unknown))
    chosen = args.suites or [name for name in SUITES if not (args.quick and name in SLOW)]
    optional = dict(OPTIONAL_SKIPS)
    try:   # in the system's temporary folder, never the caller's TMPDIR, which may name a home folder
        scratch = Path(tempfile.mkdtemp(prefix='workbench-tests-', dir=support.scratch_root()))
    except support.LiveHome as error:
        sys.exit(f'Refusing to run: {error}')
    home = scratch / 'home'
    results, late = [], []
    env = None
    try:
        try:
            support.check_home(home)
        except support.LiveHome as error:
            sys.exit(f'Refusing to run: {error}')
        written = support.stage_everything(home)
        print(f'Staged {len(written)} files into {home}', flush=True)
        env = support.environment(home)
        print(f'Test safety: tmux socket {env["WORKSPACE_TMUX_SOCKET"]} in {env["TMUX_TMPDIR"]}; '
              f'traps in {Path(env["AGENT_PAIR_POWEROFF"]).parent}; no screen', flush=True)
        records = scratch / 'results'
        records.mkdir()
        for name in chosen:
            for script in SUITES[name]:
                print(f'\n=== {name}: {script}', flush=True)
                result = Result(name, script)
                results.append(result)
                started = time.monotonic()
                argv = command(script, env)
                if argv is None:
                    print('SKIP: needs uv or the pyte module', flush=True)
                    result.counted_by = 'runner'
                    result.skipped = [{'test': WHOLE_SUITE, 'reason': 'needs uv or the pyte module',
                                       'optional': (script, WHOLE_SUITE) in optional}]
                    if (script, WHOLE_SUITE) in optional:
                        result.skipped[0]['why'] = optional[(script, WHOLE_SUITE)]
                    continue
                record = records / f'{len(results)}.jsonl'
                result.exit, marks, output = run_suite(argv, scratch, dict(env, **{support.RESULTS: str(record)}))
                try:
                    result.seconds = time.monotonic() - started
                    count(result, record, marks, optional)
                    result.safety = support.check_after(home)
                finally:
                    output.close()
                for problem in result.safety:
                    print('SAFETY: ' + problem, flush=True)
    finally:
        if env is not None:   # an interrupted run: what it left running is stopped too
            late = support.check_after(home, wait=0)
            for problem in late:
                print(f'SAFETY: {problem} (found at the final cleanup)', flush=True)
        if args.keep:
            print(f'\nScratch folder kept: {scratch}')
        else:
            shutil.rmtree(scratch, ignore_errors=True)
    green, required = summary(results, late, args.require_all, optional)
    if args.report:
        suites = [dict(asdict(r), verdict=r.verdict, seconds=round(r.seconds, 1)) for r in results]
        args.report.write_text(json.dumps({
            'require_all': args.require_all, 'green': green, 'exit': 0 if green else 1, 'totals': totals(results),
            'suites': suites, 'final_cleanup': late,
            'required_skips': [{'script': r.script, **skip} for r, skip in required]}, indent=2) + '\n')
    return 0 if green else 1


if __name__ == '__main__':
    sys.exit(main())
