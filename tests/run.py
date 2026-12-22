#!/usr/bin/env python3
"""Run the test suites against this checkout, installed into a scratch home.

  tests/run.py                  every suite
  tests/run.py --quick          every suite except the relay (which takes several minutes)
  tests/run.py memory repo      only the named suites
  tests/run.py --changed        while working: the narrow selection for the files changed since origin/main: the
                                suites whose declared inputs, direct readers or own scripts match a changed file,
                                plus repo and standards ([selection] of manifests/architecture.toml, through
                                tools/ci/changed.py); a file that matches nothing selects the wide set, and the
                                report names it; every suite for a [run-everything] path.
  tests/run.py --changed --wide before a release, once: the wide selection, which contains the narrow one: the suites
                                of the components that own the changed files and of every component that uses
                                those, their contract and agreement tests, and the direct readers.
                                --changed=BASE counts from another commit, and --dry-run says which suites it would
                                run, and why (and what --wide would add), without running them. Name no suites with it.
  tests/run.py --quick --except views   leave named suites out (never in release mode)
  tests/run.py --shards 4       split the relay suite (SHARDABLE) over 4 processes, each with a scratch home and
                                tmux socket of its own; its counts are the sum, equal to a serial run's
                                (tools/ci/shard.py)
  tests/run.py --lanes          run the selected scripts of LANES in their lanes, side by side, each lane a child
                                runner with a scratch root, home, socket, marker and process groups of its own; then
                                every other script alone, as before (tools/ci/lanes.py). --changed --wide does this
                                with 4 shards by default; --serial (with --shards N where wanted) is the way back.
  tests/run.py --scripts agents/test_offline.py --serial --shards 4
                                run exactly these scripts, each named as SUITES lists it (to rerun one alone)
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

The runner ends what it started, and only that. Each suite script runs in a session and process group of its own,
and every suite's environment carries WORKBENCH_TEST_RUN=<a random id for this run>. When the suite ends, whatever is
left in its group, and whatever carries the marker (a helper that left the group with setsid, or a daemon whose parent
has gone), is listed, ended and counted as a failure of that suite. When the runner gets SIGTERM, SIGINT or SIGHUP, it
does the same for the suite that is running, says which processes it ended, removes the scratch folder and exits with
128 plus the signal's number. A second signal during that cleanup only shortens the waits. A process that only names
the scratch folder in its command line or environment, such as a person's `tail -f` of a test log, is never signalled:
it is listed once under "Left alone". The code that finds and ends processes is tools/ci/reaper.py.

Results. Each suite's summary line gives the tests it found and executed (ran to an outcome; skips
are not counted), then how many passed, failed, stopped on an error, failed as expected (a known
fault the test marks with expectedFailure), passed unexpectedly (a marked fault that no longer
fails) and were skipped, each apart: unittest's "Ran 65 tests ... OK (skipped=1)" is 65 found,
64 executed, 64 passed, 1 skipped. The tests that failed as expected or passed unexpectedly are
listed by name, as are the skipped ones with their reasons. A unittest suite hands its counts over
through support.py (the file named in WORKBENCH_RESULTS), with every test's id and outcome; the
scripts in COUNTED_FROM_OUTPUT are counted by the lines they print that start with PASS, FAIL or
SKIP. Every other script must leave a valid record: a missing or invalid one fails it, whatever it
exited with and whatever it printed, and a shard must begin exactly the tests it was given. A suite
is FAIL when it exits non-zero, a test fails, errors or passes unexpectedly, its evidence is
missing or wrong, or a safety problem is found; SKIP when it passed no check (everything skipped,
or the runner could not start it); PASS otherwise. Skips and expected failures leave an ordinary
run green.

Lanes. A failure in a lane fails the run and is never turned green; the runner prints the command that runs the script
alone. The report adds, per script, its start and end on the shared clock, its lane ("alone" for the parent's), the
scripts that overlapped it and the signal that ended it; per run, the wall time and the processor and memory pressure
over the lanes (/proc/pressure). Two whole runs at the same time are not made safe: the cleanup self-test finds its
helpers among all processes by their sleep durations.

Release mode (--require-all) also fails the run on every skip that OPTIONAL_SKIPS does not
declare and on every suite that passed no check, so a release claims only what ran. It runs every suite: the runner
refuses it with --quick, --changed, --except, or a list of suites that leaves any out. Run it with
WORKBENCH_ONLINE=1, or the online checks skip.
"""
import argparse
import codecs
import contextlib
from dataclasses import asdict, dataclass, field
import json
import os
from pathlib import Path
import re
import secrets
import select
import shutil
import signal
import subprocess
import sys
import tempfile
import time

HERE = Path(__file__).resolve().parent
REPO = HERE.parent
sys.path.insert(0, str(HERE))
sys.path.insert(0, str(HERE.parent / 'tools/ci'))
import changed  # noqa: E402
import lanes  # noqa: E402
import reaper  # noqa: E402
import shard  # noqa: E402
import support  # noqa: E402

SUITES = {
    'repo': ['repo/test_repo.py', 'repo/test_publication.py', 'repo/test_test_safety.py', 'repo/test_run_results.py',
             'repo/test_architecture.py', 'repo/test_boundaries.py'],
    'standards': ['repo/test_standards.py'],
    # The runner and its tools (tools/ci): ending what a run started, choosing suites from a change, sharding, lanes.
    'tooling': ['repo/test_run_cleanup.py', 'repo/test_changed.py', 'repo/test_shard.py', 'repo/test_lanes.py'],
    'installer': ['installer/test_installer.py', 'installer/test_memory_rules_merge.py', 'installer/test_generations.py',
                  'installer/test_relay_pins.py'],
    'memory': ['memory/test_ai_memory.py', 'memory/starter/test_starter_content.py',
               'memory/starter/test_starter_privacy.py'],
    'copy': ['workspace/test_copy_everything.py'],
    'workspace': ['workspace/check_workspace.py', 'workspace/test_reopen.py', 'workspace/test_pins.py',
                  'workspace/test_agent_names.py',
                  'workspace/test_open_path.py', 'workspace/test_foreign_agent.py', 'workspace/package_api/test_api.py',
                  'workspace/v4/test_v4_workspace.py'],
    'menu': ['workspace/test_menu.py', 'workspace/optional_task/test_optional_task.py'],
    'palette': ['workspace/test_palette.py', 'workspace/test_role_paint.py', 'workspace/test_listbox.py'],
    'menu-live': ['workspace/test_menu_live.py'],
    'four': ['agents/test_four_policy.py', 'agents/test_four_fake.py',
             'agents/v3/test_words.py', 'agents/v3/test_policy.py', 'agents/v3/test_controls.py',
             'agents/v3/test_four3_fake.py'],
    # The relay's reference files rendered from the code (scripts/build-relay-controls.py, both generations) and the
    # installer that ships them: a suite of its own, so neither protocol nor four carries it.
    'projection': ['agents/test_controls_projection.py'],
    # The relay's independent oracle (hand-written expected outcomes, both shapes) and its exact texts, in process.
    'conformance': ['relay/conformance/test_conformance.py', 'relay/legacy_golden/test_legacy_golden.py',
                    'relay/legacy_golden/test_texts_doc.py'],
    # Choosing version 4 for a new relay (wb_relay.selection): the precedence, the configs, the session's own reference
    # files, the views, and whole v4 sessions through the installed entry points.
    'selection': ['relay/selection/test_selection.py', 'relay/selection/test_configs.py',
                  'relay/selection/test_session_files.py', 'relay/selection/test_views.py',
                  'relay/selection/test_v4_sessions.py'],
    # Version 4's runtime (wb_relay.runtime): the journal, delivery and its uncertainty, crashes and reopens, turn
    # attribution for Claude and Codex, urgent messages, hooks and Route4, for both shapes.
    'relay-runtime': ['relay/runtime/test_journal.py', 'relay/runtime/test_delivery.py', 'relay/runtime/test_crash.py',
                      'relay/runtime/test_turns.py', 'relay/runtime/test_route4.py', 'relay/runtime/test_urgent.py',
                      'relay/runtime/test_codex.py', 'relay/runtime/test_hooks.py', 'relay/runtime/test_codex_fake.py',
                      'relay/runtime/test_review.py', 'relay/runtime/test_shutdown.py', 'relay/runtime/test_comeback.py',
                      'relay/runtime/test_three.py', 'relay/runtime/test_paused.py',
                      'relay/runtime/test_waiting_mail.py', 'relay/runtime/test_guard.py', 'relay/runtime/test_frames.py',
                      'relay/runtime/test_typing.py', 'relay/runtime/test_revision4.py',
                      'relay/runtime/test_banner_helper.py', 'relay/runtime/test_banner.py', 'relay/runtime/test_box.py'],
    # The pure version 4 protocol (wb_relay.protocol): its rules, words, grammar, controls, topologies and saved state.
    'protocol': ['relay/protocol/test_rules.py', 'relay/protocol/test_registry.py', 'relay/protocol/test_grammar.py',
                 'relay/protocol/test_controls.py', 'relay/protocol/test_topology.py',
                 'relay/protocol/test_state_io.py', 'relay/protocol/test_comeback.py', 'relay/protocol/test_three.py',
                 'relay/protocol/test_paused.py', 'relay/protocol/test_revisions.py',
                 'relay/protocol/test_revision5.py'],
    # agent-pair as a thin launcher over its wb_relay package: the same help, output, files, briefs and names as the
    # one file had (differential traces), its entry points, version 3 under a qualified name, and the legacy fixes.
    'legacy-split': ['relay/legacy_split/test_traces.py', 'relay/legacy_split/test_entry_points.py',
                     'relay/legacy_split/test_v3_loader.py', 'relay/legacy_split/test_legacy_fixes.py'],
    'safety': ['agents/test_safety_gaps.py'],
    'opencode': ['agents/test_opencode.py'],
    'budget': ['agents/test_agent_budget.py', 'agents/test_agent_budget_pool.py', 'agents/test_agent_budget_walls.py',
               'agents/test_budget_contract.py'],
    # The views deck (docs/views): build.py --check against the code, the inventory, the page's size and producers.
    'views': ['views/test_views.py'],
    # The relay's qualification tools (tools/trials): the evidence checker, the harness, the pre-flight and the restore
    # drill, all with stand-in agents on private sockets; no real model is called.
    'qualification': ['qualification/test_check.py', 'qualification/test_harness.py', 'qualification/test_preflight.py',
                      'qualification/test_restore_drill.py'],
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
# Empty since version 4: every scenario written ahead now has an engine (the v4 pair, four and lead-worker-checker).
DEFERRED_SCENARIOS = ()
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
    shards: int = 1            # the parallel processes the script ran in (--shards); its counts are the sum
    evidence: list = field(default_factory=list)   # what is wrong with its record (a lost record...): fails it
    tests: list = field(default_factory=list)      # {'id', 'outcome'[, 'subtest' | 'level'][, 'reason']} per outcome
    lane: str = 'alone'        # the lane it ran in, or 'alone' for the parent's own scripts
    start: float | None = None   # on the clock parent and children share (time.time())
    end: float | None = None
    overlapped: list = field(default_factory=list)   # the scripts that ran at the same time
    exit_signal: str | None = None   # the signal that ended it, when one did
    rerun: str | None = None   # for a failure in a lane: the command that runs it alone

    @property
    def verdict(self):
        if self.evidence:
            return 'FAIL'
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

    @classmethod
    def from_report(cls, item):
        """A Result from a report's entry (a lane's child runner wrote it); the fields the report adds are dropped."""
        known = {name for name in cls.__dataclass_fields__}
        return cls(**{name: value for name, value in item.items() if name in known})


def outcomes(passed, failed, errors, expected_failures, unexpected_successes, skipped):
    return (f'{passed} passed, {failed} failed, {errors} errors, {expected_failures} failed as expected, '
            f'{unexpected_successes} passed unexpectedly; {skipped} skipped')


# Every suite script starts through this: support.record_results() hooks unittest first, so a unittest suite hands over
# its counts whether or not it imports support; then the script runs as `python3 <script>` would (as __main__, with
# its own sys.argv and sys.path, importing support and the installer itself). The counts file is taken out of the
# environment its tests see. One line, so process listings and the traps' log show it on one line.
BOOT = [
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
]
BOOTSTRAP = '; '.join(BOOT)
# The same start, except that the script only lists its tests (tools/ci/shard.py), before the path is put back.
LISTING = '; '.join(BOOT[:8] + [f'sys.path.insert(0, {str(HERE.parent / "tools/ci")!r})', 'import shard',
                                'shard.list_instead_of_run()'] + BOOT[8:])
# Scripts whose tests are independent of each other, so --shards may split them over processes. Each test makes its
# own folders and tmux socket (tests/agents/test_offline.py: PairTest.setUp; the version 2 four-agent fakes the same, in
# FourWithFakes.setUp, and the version 3 ones in Four3WithFakes.setUp); a script is added only once its tests give the
# same results split as whole. agents/v3/test_four3_fake.py joined once its main ran only the names it is given.
SHARDABLE = ('agents/test_offline.py', 'agents/test_four_fake.py', 'agents/v3/test_four3_fake.py')
# The plain scripts, counted from the PASS, FAIL and SKIP lines they print by design. Every other script is a unittest
# script and must leave a valid record (a lost one fails it).
COUNTED_FROM_OUTPUT = ('workspace/check_workspace.py', 'agents/test_agent_budget.py')
# The release gate's lanes (decision: release-gate-in-lanes): fixed lists of the long scripts, each run one after
# another in a child runner of its own while the other lanes run theirs; every other script runs afterwards, alone.
# The budget suite, the scripts that need a screen and the cleanup self-tests stay out of every lane.
LANES = {
    'A': ('agents/test_offline.py', 'agents/test_four_fake.py', 'agents/v3/test_four3_fake.py'),
    'B': ('qualification/test_harness.py',),
    'C': ('repo/test_changed.py', 'relay/selection/test_v4_sessions.py', 'qualification/test_preflight.py',
          'qualification/test_restore_drill.py', 'installer/test_installer.py'),
}
LANE_PREFIX = 'wbt-'   # a lane's scratch root, <base>/wbt-a-XXXXXXXX: 10 bytes shorter than workbench-tests-XXXXXXXX
# Statements a lane's child runner runs after importing this module and before main(): empty, except in the tooling
# tests, which give their children the made-up tables they gave the parent.
CHILD_PATCH = ()
SOCKET_PATH_MAX = 107        # bytes a unix socket's path holds (tools/trials/sandbox.py)
LONGEST_SOCKET_TAIL = 76     # the qualification harness's longest socket path below a scratch root: 105 bytes in all
                             # under /tmp/workbench-tests-XXXXXXXX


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


class Interrupted(BaseException):
    """SIGTERM, SIGINT or SIGHUP reached the runner. Not an Exception, so nothing in the runner can swallow it before
    the cleanup in main() has ended what the run started."""

    def __init__(self, signum):
        super().__init__(signum)
        self.signum = signum


class Stop:
    """Which signal ended the run, and whether another came while it was being cleaned up (the grace periods then
    end at once)."""

    def __init__(self):
        self.signum = None
        self.again = False
        self.cleaning = False


def listen(stop):
    """Make SIGTERM, SIGINT and SIGHUP raise Interrupted in the main thread, once: a later signal only sets
    stop.again. Returns the handlers it replaced; where signals cannot be set (not the main thread) nothing changes."""
    def handle(signum, frame):
        if stop.signum is not None:
            stop.again = True
            return
        stop.signum = signum
        if not stop.cleaning:
            raise Interrupted(signum)

    previous = {}
    for number in (signal.SIGTERM, signal.SIGINT, signal.SIGHUP):
        try:
            previous[number] = signal.signal(number, handle)
        except ValueError:
            break
    return previous


def run_suite(argv, cwd, env, linger=2.0, groups=None):
    """Run one suite script, in a session and process group of its own (its pid is added to groups), with its
    standard output passed through as it comes (standard error, where unittest reports, stays the runner's own).
    Returns its exit status, the (word, text) of each line it printed that starts with PASS, FAIL or SKIP, and its
    output pipe, still open. Something the suite left running may hold that pipe: once the suite has ended, its output
    is read for linger seconds at most. The caller closes the pipe only after the leftover check, because a leftover
    that wrote to a closed pipe would end (SIGPIPE) before the check could see it."""
    process = subprocess.Popen(argv, cwd=cwd, env=env, stdout=subprocess.PIPE, start_new_session=True)
    if groups is not None:
        groups.add(process.pid)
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


class Owned(set):
    """The process groups the run created (the set itself), and who the run is: the id of the marker it puts in every
    suite's environment. The runner signals only what is in these groups or carries that marker. told: the processes it
    has already said it leaves alone, so a long-lived one is not named after every suite."""

    def __init__(self, run_id, registry=None):
        super().__init__()
        self.run_id = run_id
        self.told = set()
        self.registry = registry   # a lane's child runner: tells the parent each group it starts and retires

    def add(self, pgid):
        super().add(pgid)
        if self.registry:
            proc = reaper.read(pgid)
            self.registry.register(pgid, proc.started if proc else 0)

    def clear(self):
        if self.registry:
            for pgid in sorted(self):
                self.registry.retire(pgid)
        super().clear()


def owned_by_the_run(groups):
    """The processes the run started and may end: those in its process groups, and those carrying its marker."""
    return reaper.unique(reaper.members(groups), reaper.marked(groups.run_id))


def say_what_is_left_alone(groups, scratch, mine):
    """Name the processes that mention the run's scratch folder but that the run did not start (a person following a
    log, a shell that changed into the folder): they are never signalled, and each is named once."""
    started = {proc.pid for proc in mine}
    others = [proc for proc in reaper.naming(scratch)
              if proc.pid not in started and (proc.pid, proc.started) not in groups.told]
    if others:
        print("Left alone: these name the run's scratch folder, but the run did not start them (it ends only what "
              'it started):', flush=True)
        for proc in others:
            print('  ' + reaper.shown(proc), flush=True)
            groups.told.add((proc.pid, proc.started))


def sweep(groups, scratch):
    """After a suite: what it left running that the environment-marker check (support.check_after) did not find, such
    as a helper that dropped the environment variables that name the stage: the suite's process group, and anything
    carrying the run's marker. They are listed and ended; returns one safety problem for each. What only names the
    scratch folder is said, apart, and left alone."""
    found = owned_by_the_run(groups)
    if found:
        print('Left running by this suite, without the run\'s environment marker (ending them):', flush=True)
        for proc in found:
            print('  ' + reaper.shown(proc), flush=True)
    ended = reaper.end(found, groups) if found else []
    killed = [str(e.proc.pid) for e in ended if e.how == 'KILL']
    if killed:
        print('  needed KILL: ' + ' '.join(killed), flush=True)
    say_what_is_left_alone(groups, scratch, found)
    return [f'left running: {reaper.shown(e.proc)}' for e in ended]


def end_run(groups, scratch, stop):
    """The run was stopped: end every process it started (its suites' process groups, then whatever carries the run's
    marker, a few times over because ending one can start another) and say which. What only names the scratch folder is
    said, apart, and left alone. Returns the signal's name."""
    name = signal.Signals(stop.signum).name
    print(f'\nInterrupted by {name}: ending what the run started.', flush=True)
    ended = []
    for _ in range(3):
        found = owned_by_the_run(groups)
        if not found:
            break
        ended += reaper.end(found, groups, hurry=lambda: stop.again)
    print(f'Ended {len(ended)} process(es):' if ended else 'Nothing of the run was still running.', flush=True)
    for e in ended:
        print(f'  {reaper.shown(e.proc)}' + (' (needed KILL)' if e.how == 'KILL' else ''), flush=True)
    say_what_is_left_alone(groups, scratch, [e.proc for e in ended])
    return name


def list_tests(script, env, cwd):
    """The ids of the tests a unittest script defines, found by running it with unittest.main() replaced by a listing
    (tools/ci/shard.py). Empty when the script lists none (it is not a unittest script, or it failed to load)."""
    done = subprocess.run([sys.executable, '-c', LISTING, str(HERE / script)], cwd=cwd, env=env, capture_output=True,
                          text=True, start_new_session=True)
    return shard.tests_in(done.stdout)


def run_shards(result, script, shards, scratch, env, record, groups, optional, linger=2.0):
    """Run one unittest script as parallel processes, each with a staged home, tmux folder and socket of its own and
    its share of the tests, and fill in result as if the script had run once: the shards' counts are added up, the
    first non-zero exit is the script's, and a shard that lost or never ran a test shows as a safety problem (the total
    found must equal the script's tests). Output lines carry their shard, "[2/4] ...". Returns False, having run
    nothing, when the script lists fewer than two tests."""
    tests = list_tests(script, env, scratch)
    parts = shard.split(tests, shards)
    if len(parts) < 2:
        return False
    started = time.monotonic()
    running = {}
    for number, part in enumerate(parts, 1):
        home = scratch / f'shard-{record.stem}-{number}' / 'home'
        support.check_home(home)
        support.stage_everything(home)
        shard_env = dict(support.environment(home), **{reaper.MARKER: groups.run_id})
        shard_env['WORKSPACE_TMUX_SOCKET'] = support.check_socket(f'{env["WORKSPACE_TMUX_SOCKET"]}-{number}')
        counts = record.with_name(f'{record.stem}-{number}.jsonl')
        process = subprocess.Popen(command(script, shard_env) + part, cwd=scratch,
                                   env=dict(shard_env, **{support.RESULTS: str(counts)}), stdout=subprocess.PIPE,
                                   stderr=subprocess.STDOUT, start_new_session=True)
        groups.add(process.pid)
        running[number] = (process, home, counts)
    try:
        shard.pump({number: process for number, (process, _, _) in running.items()},
                   lambda number, line: print(f'[{number}/{len(parts)}] {line}', flush=True), linger)
        result.exit = next((code for code in (process.wait() for process, _, _ in running.values()) if code), 0)
        result.seconds = time.monotonic() - started
        record.write_text(''.join(counts.read_text() for _, _, counts in running.values() if counts.exists()))
        count(result, record, [], optional, check=False)
        for number, (_, _, counts) in running.items():   # each shard left a record and began exactly its tests
            records, problems = lanes.load(counts)
            result.evidence += [f'shard {number}/{len(parts)}: {problem}' for problem in
                                problems + lanes.compare_assigned(parts[number - 1], records)]
        result.shards = len(parts)
        result.safety = [f'shard {number}/{len(parts)}: {problem}' for number, (_, home, _) in running.items()
                         for problem in support.check_after(home)] + sweep(groups, scratch)
        if result.found != len(tests):
            result.safety.append(f'the {len(parts)} shards found {result.found} of the script\'s {len(tests)} tests '
                                 '(a shard stopped early, or ran a test twice)')
        groups.clear()   # only once the shards' cleanup is done: after a signal, end_run() still needs their groups
    finally:
        for process, _, _ in running.values():
            process.stdout.close()
    return True


def run_script(result, script, argv, env, scratch, home, record, groups, optional, shards):
    """Run one suite script, split into `shards` processes where it may be, and fill in result (exit status, seconds,
    counts, safety problems)."""
    started = time.monotonic()
    result.start = time.time()
    try:
        split = shards > 1 and script in SHARDABLE
        if split and run_shards(result, script, shards, scratch, env, record, groups, optional):
            return
        result.exit, marks, output = run_suite(argv, scratch, dict(env, **{support.RESULTS: str(record)}),
                                               groups=groups)
        try:
            result.seconds = time.monotonic() - started
            count(result, record, marks, optional)
            result.safety = support.check_after(home) + sweep(groups, scratch)
            groups.clear()   # only once its cleanup is done: after a signal, end_run() still needs the group
        finally:
            output.close()
    finally:
        result.end = time.time()
        if result.exit is not None and result.exit < 0:
            result.exit_signal = signal.Signals(-result.exit).name


def count(result, record, marks, optional, check=True):
    """Fill in result's counts and outcomes: from the suite's unittest records, or, for a script in COUNTED_FROM_OUTPUT,
    from its result lines. check: a missing or invalid record is a problem of the script's evidence (a sharded
    script's records are checked shard by shard)."""
    if result.script in COUNTED_FROM_OUTPUT:
        records, problems = [], []
    else:
        records, problems = lanes.load(record)
    if check:
        result.evidence += problems

    def skip(test, reason):
        """'optional': whether the skip leaves release mode green (OPTIONAL_SKIPS names it); 'why': the reason it may."""
        why = optional.get((result.script, test), '')
        return {'test': test, 'reason': reason, 'optional': bool(why), **({'why': why} if why else {})}

    if result.script not in COUNTED_FROM_OUTPUT:
        result.counted_by = 'unittest'
        result.tests = [entry for r in records for entry in r['tests']]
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
        # Its named marks, listed as such: a printed line, not a unittest test.
        said = {'PASS': 'passed', 'FAIL': 'failed', 'SKIP': 'skipped'}
        result.tests = [{'id': text.strip(), 'outcome': said[word], 'level': 'printed line'} for word, text in marks]


def totals(results):
    return {'passed': sum(r.passed for r in results), 'failed': sum(r.failed for r in results),
            'errors': sum(r.errors for r in results),
            'expected_failures': sum(len(r.expected_failures) for r in results),
            'unexpected_successes': sum(len(r.unexpected_successes) for r in results),
            'skipped': sum(len(r.skipped) for r in results)}


def summary(results, late, require_all, optional, interrupted=None, problems=()):
    """Print the summary; returns (green, the required skips). interrupted: the name of the signal that stopped
    the run. problems: the run's own, such as a lane whose report is missing or whose cleanup is uncertain."""
    print('\nSummary (found: the tests a suite has; executed: those that ran to an outcome, skips not counted)')
    width = max((len(r.script) for r in results), default=0)
    for r in results:
        notes = [f'{r.seconds:.1f} s'] + ([f'{r.shards} shards'] if r.shards > 1 else [])
        notes += [f'lane {r.lane}'] if r.lane != 'alone' else []
        notes += [f'exit {r.exit}'] if r.exit else []
        notes += [f'{len(r.safety)} safety problem(s), listed above'] if r.safety else []
        notes += [f'evidence: {"; ".join(r.evidence)}'] if r.evidence else []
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
    reruns = [r for r in results if r.rerun]
    if reruns:
        print('\nFailed in a lane; to run it alone (a pass there means "load suspected", never a green gate):')
        for r in reruns:
            print(f'  {r.rerun}')
    if problems:
        print('\nProblems of the run')
        for problem in problems:
            print(f'  {problem}')
    reasons = [f'interrupted by {interrupted}'] if interrupted else []
    reasons += [f'{len(problems)} problem(s) of the run'] if problems else []
    reasons += [f'{verdicts.count("FAIL")} suite script(s) failed'] if 'FAIL' in verdicts else []
    reasons += [f'{len(late)} safety problem(s) at the final cleanup'] if late else []
    reasons += [f'release mode (--require-all): {len(required)} required skip(s)'] if require_all and required else []
    if reasons:
        print('Result: not green: ' + '; '.join(reasons))
    elif required:
        print(f'Result: green, with {len(required)} skip(s) a release run (--require-all) would fail on')
    else:
        print('Result: green')
    return not reasons, required


def choose_changed(base, quick, wide=False, dry_run=False):
    """--changed: the narrow Selection for the files changed since base (tools/ci/changed.py), or with wide the wide
    one, printed with its reasons; a dry run of the narrow one also says what --wide would add. Where git cannot list
    the changes (a base that is no commit here, a typo) nothing runs and the exit status is 2: guessing "everything"
    would cost a quarter of an hour on a typo. --quick drops the slow suites from the selection."""
    try:
        ancestor, files = changed.changed_files(REPO, base)
    except changed.ChangedError as error:
        print(f'Cannot list the changes since {base}: {error}\nName a commit that exists here: --changed=BASE.',
              file=sys.stderr)
        sys.exit(2)
    arch = changed.architecture.load(REPO)
    # The release label is on the direct list only when the diff against this same base proves it (decision:
    # a-small-release-tests-little); the proof goes into the report, so the commit can be checked against it.
    proved = changed.proofs(REPO, ancestor, files, arch)
    selection = (changed.wide if wide else changed.narrow)(files, arch, SUITES, REPO, proved)
    selection.proved = proved
    selection.triggers = changed.explain(selection, arch, SUITES, REPO, proved, wide)
    selection.base = {'named': base, 'merge_base': ancestor}
    where = f'{base} (merge base {ancestor[:7]})'
    slow = [name for name in selection.suites if quick and name in SLOW]
    selection.suites = [name for name in selection.suites if name not in slow]
    print('\n'.join(changed.report(selection, where)))
    if dry_run and not wide:
        more = [name for name in changed.wide(files, arch, SUITES, REPO, proved).suites if name not in selection.suites]
        print('--wide would add: ' + (', '.join(more) if more else 'nothing'))
    if slow:
        print(f'--quick leaves out the slow suite(s): {", ".join(slow)}')
    return selection


def parse(argv=None):
    """(parser, args) with every refusal of the options applied; see the notes at the top."""
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument('suites', nargs='*', metavar='SUITE', help='any of: ' + ', '.join(SUITES))
    parser.add_argument('--quick', action='store_true', help='skip the slow relay suite')
    parser.add_argument('--changed', nargs='?', const=changed.DEFAULT_BASE, metavar='BASE',
                        help=f'run only the suites the files changed since BASE ({changed.DEFAULT_BASE}) need, and '
                             'say why; write --changed=BASE to name one (for a planned batch of releases: the commit '
                             'before the batch); files on the direct list run only what reads them')
    parser.add_argument('--wide', action='store_true',
                        help='with --changed: the wide selection, run once before a release (it contains the narrow '
                             'one); in lanes and 4 shards unless --serial, --quick or --shards N says otherwise')
    parser.add_argument('--dry-run', action='store_true',
                        help='with --changed: say which suites it chooses, run nothing')
    parser.add_argument('--shards', type=int, metavar='N',
                        help='run each script that may be split (the relay suite) as N parallel processes, each in a '
                             'scratch home and tmux socket of its own; the counts are the sum (default 1, or 4 for '
                             '--changed --wide)')
    parser.add_argument('--scripts', nargs='+', metavar='PATH',
                        help='run exactly these scripts, each named as SUITES lists it; not with suites, --changed, '
                             '--except or --require-all')
    parser.add_argument('--lanes', action='store_true',
                        help='run the selected scripts of LANES in their lanes, side by side, then the rest alone')
    parser.add_argument('--serial', action='store_true',
                        help='no lanes, and one shard unless --shards N is given: one script at a time')
    parser.add_argument('--except', dest='left_out', nargs='+', default=[], metavar='NAME',
                        help='leave these suites, or these scripts of a suite (as SUITES lists them), out of the '
                             'run; not in release mode; put it last')
    parser.add_argument('--keep', action='store_true', help='keep the scratch folder')
    parser.add_argument('--require-all', action='store_true',
                        help='release mode: any skip not declared in OPTIONAL_SKIPS fails the run')
    parser.add_argument('--report', metavar='FILE', type=Path, help='also write the results to FILE as JSON')
    # A lane's child runner, started by the parent runner only: its lane, the scratch root and the registry the parent
    # made for it. Its marker comes in its own environment (reaper.MARKER).
    parser.add_argument('--lane-of', choices=sorted(LANES), help=argparse.SUPPRESS)
    parser.add_argument('--lane-root', type=Path, help=argparse.SUPPRESS)
    parser.add_argument('--lane-registry', type=Path, help=argparse.SUPPRESS)
    args = parser.parse_args(argv)
    unknown = [name for name in args.suites if name not in SUITES]
    if unknown:
        parser.error('unknown suite(s): ' + ', '.join(unknown))
    scripts = {script for listed in SUITES.values() for script in listed}
    unknown = [name for name in args.left_out if name not in SUITES and name not in scripts]
    if unknown:
        parser.error('--except names no suite or script: ' + ', '.join(unknown))
    if args.left_out and args.require_all:
        parser.error('release mode (--require-all) runs every suite: it cannot leave any out')
    if args.changed and args.require_all:
        parser.error('release mode (--require-all) runs every suite: --changed picks some, and on a clean tree none')
    if args.shards is not None and args.shards < 1:
        parser.error('--shards takes a number of one or more')
    if args.changed and args.suites:
        parser.error('--changed chooses the suites itself; do not name any')
    if args.dry_run and not args.changed:
        parser.error('--dry-run goes with --changed')
    if args.wide and not args.changed:
        parser.error('--wide goes with --changed')
    if args.lanes and args.serial:
        parser.error('--lanes and --serial ask for opposite things; give one')
    if args.scripts is not None:
        unknown = [path for path in args.scripts if path not in scripts]
        twice = sorted({path for path in args.scripts if args.scripts.count(path) > 1})
        if unknown:
            parser.error('--scripts names no script of SUITES: ' + ', '.join(unknown))
        if twice:
            parser.error('--scripts names a script twice: ' + ', '.join(twice))
        for given, name in ((args.suites, 'suites'), (args.changed, '--changed'), (args.left_out, '--except'),
                            (args.require_all, '--require-all')):
            if given:
                parser.error(f'--scripts runs exactly the scripts it names: not with {name}')
    lane_options = (args.lane_of, args.lane_root, args.lane_registry)
    if any(lane_options) and not (all(lane_options) and args.scripts and not args.lanes):
        parser.error('--lane-of, --lane-root and --lane-registry go together with --scripts, from the parent runner')
    return parser, args


def mode(args):
    """(lanes wanted, shards, why): --changed --wide runs in lanes and 4 shards unless --serial, --quick or an explicit
    --shards N says otherwise (each for what it governs); --lanes asks for lanes in any run; a lane's child never
    starts lanes."""
    default = bool(args.changed and args.wide and not args.serial and not args.quick and not args.lane_of)
    shards = args.shards if args.shards is not None else 4 if default else 1
    wanted = (args.lanes or default) and not args.lane_of
    why = ('lane ' + args.lane_of + ' of a parent run' if args.lane_of else
           '--lanes' if args.lanes else 'the default of --changed --wide' if default else
           '--serial' if args.serial else '--quick' if args.quick and args.changed and args.wide else
           'the default of every run but --changed --wide')
    return wanted, shards, why


def lane_plan(pairs):
    """{lane: [scripts]} of the selected lane scripts, in the selection's order; {} when they fall in one lane or none,
    for then no child is needed."""
    plan = {name: [script for _, script in pairs if script in listed] for name, listed in LANES.items()}
    plan = {name: scripts for name, scripts in plan.items() if scripts}
    return plan if len(plan) > 1 else {}


def socket_room(base):
    """The bytes left for the longest socket path (the qualification harness's) below a lane's scratch root under base;
    negative when it would not fit."""
    root = os.path.join(str(base), f'{LANE_PREFIX}b-XXXXXXXX')
    return SOCKET_PATH_MAX - len(os.fsencode(root)) - LONGEST_SOCKET_TAIL


@dataclass
class Lane:
    """One lane of a run: what the parent made for it before the child started, and how the child ended."""
    name: str
    scripts: list
    root: Path
    marker: str
    registry: lanes.Registry
    report: Path
    process: subprocess.Popen | None = None
    started: float = 0.0
    ended: float = 0.0
    exit: int | None = None


def child_command(lane, shards):
    """The child runner of a lane: this module from a clean start (the caller's environment, not the parent's stage),
    told its lane, root, registry and report, running exactly its scripts. CHILD_PATCH runs before main()."""
    boot = '; '.join(['import sys', f'sys.path.insert(0, {str(HERE)!r})', 'import run', *CHILD_PATCH,
                      'sys.exit(run.main())'])
    return [sys.executable, '-c', boot, '--lane-of', lane.name, '--lane-root', str(lane.root), '--lane-registry',
            str(lane.registry.path), '--report', str(lane.report), '--shards', str(shards), '--scripts', *lane.scripts]


def start_lanes(plan, shards, folder, started):
    """Start one child runner per lane, side by side. Each lane's marker and scratch root (a sibling of the run's,
    under the same base) exist, and the lane is in started, before its child does: a signal during the start still
    finds what the child began by the marker."""
    base = support.scratch_root()
    for name, scripts in plan.items():
        root = Path(tempfile.mkdtemp(prefix=f'{LANE_PREFIX}{name.lower()}-', dir=base))
        lane = Lane(name, scripts, root, secrets.token_hex(8), lanes.Registry(folder / f'{name}.groups'),
                    folder / f'{name}.json')
        started.append(lane)
        lane.started = time.time()
        lane.process = subprocess.Popen(child_command(lane, shards), cwd=root,
                                        env=dict(os.environ, **{reaper.MARKER: lane.marker}),
                                        stdout=subprocess.PIPE, stderr=subprocess.STDOUT, start_new_session=True)
        print(f'Lane {name}: pid {lane.process.pid}, {len(scripts)} script(s), scratch root {root}', flush=True)


def follow(started, stop=None, limit=None, linger=2.0):
    """Pass on the lanes' output, each line with its lane's name, until every child has ended. After a signal (stop),
    a second one is passed on to the children so their cleanup hurries too; limit: seconds after which a child still
    running is killed (what it began is then found by its marker and registry like any lane's)."""
    running = [lane for lane in started if lane.process]
    partial = {lane.name: b'' for lane in running}
    ended, forwarded = {}, False
    deadline = time.monotonic() + limit if limit else None
    while running:
        if stop and stop.again and not forwarded:
            forwarded = True
            for lane in running:
                with contextlib.suppress(OSError):
                    os.kill(lane.process.pid, stop.signum)
        if deadline and time.monotonic() > deadline:
            for lane in running:
                with contextlib.suppress(OSError):
                    os.kill(lane.process.pid, signal.SIGKILL)
            deadline = None
        for lane in list(running):
            if lane.name not in ended and lane.process.poll() is not None:
                ended[lane.name] = time.monotonic()
                lane.ended = time.time()
            if lane.name in ended and time.monotonic() > ended[lane.name] + linger:
                running.remove(lane)
        pipes = {lane.process.stdout.fileno(): lane for lane in running}
        if not pipes:
            break
        for fd in select.select(list(pipes), [], [], 0.5)[0]:
            lane = pipes[fd]
            chunk = os.read(fd, 65536)
            if not chunk:   # its output closed: the child is ending, and this is its lane's end time
                running.remove(lane)
                lane.ended = lane.ended or time.time()
                continue
            *lines, partial[lane.name] = (partial[lane.name] + chunk).split(b'\n')
            for line in lines:
                print(f'[{lane.name}] {line.decode("utf-8", errors="replace")}', flush=True)
    for lane in started:
        if lane.process:
            lane.exit = lane.process.wait()
            lane.ended = lane.ended or time.time()
            lane.process.stdout.close()
        if partial.get(lane.name):
            print(f'[{lane.name}] {partial[lane.name].decode("utf-8", errors="replace")}', flush=True)


def collect(lane, suite_of, optional, stopped):
    """(results, problems) of a lane that ended: its report's results, which must cover exactly its scripts, each once;
    a missing report, a script missing or extra, a report that does not match the child's exit, an interruption the
    parent did not cause and the child's final-cleanup problems are the run's problems. A script without a result gets
    one that fails on its evidence."""
    problems, items = [], []
    try:
        report = json.loads(lane.report.read_text())
        items = [item for item in report['suites'] if isinstance(item, dict) and 'script' in item]
    except (OSError, ValueError, KeyError, TypeError):
        report = None
        problems.append(f'lane {lane.name}: its runner left no report (exit {lane.exit})')
    if report is not None:
        if report.get('exit') != lane.exit:
            problems.append(f'lane {lane.name}: its runner exited {lane.exit}, its report says {report.get("exit")}')
        if report.get('interrupted') and not stopped:
            problems.append(f'lane {lane.name}: its runner was interrupted by {report["interrupted"]}')
        problems += [f'lane {lane.name}: {problem} (found at its final cleanup)' for problem in
                     report.get('final_cleanup') or []]
        extra = sorted({item['script'] for item in items} - set(lane.scripts))
        problems += [f'lane {lane.name}: its report has {script}, which is not its script' for script in extra]
    results = []
    for script in lane.scripts:
        found = [item for item in items if item['script'] == script]
        if len(found) == 1:
            result = Result.from_report(found[0])
            for skip in result.skipped:   # the parent's declarations decide what release mode accepts
                why = optional.get((script, skip['test']), '')
                skip.pop('why', None)
                skip.update(optional=bool(why), **({'why': why} if why else {}))
        else:
            result = Result(suite_of[script], script)
            result.evidence.append(f'lane {lane.name}: its report has this script {len(found)} time(s), not once')
        result.lane = lane.name
        if result.verdict == 'FAIL':
            result.rerun = f'tests/run.py --scripts {script} --serial --shards {result.shards}'
        results.append(result)
    return results, problems


def check_lane(lane, stop=None):
    """End what the lane left running (its registered groups, its child's own group, what carries its marker) and say
    so; returns (problems, uncertain)."""
    groups = lane.registry.live()
    if groups is None:
        return [f'lane {lane.name}: its registry of process groups could not be read'], True
    hurry = (lambda: stop.again) if stop else (lambda: False)
    owned = set(groups) | ({lane.process.pid} if lane.process else set())
    ended, left = lanes.clean(lane.marker, owned, hurry=hurry)
    problems = [f'lane {lane.name}: left running: {reaper.shown(e.proc)}' + (' (needed KILL)' if e.how == 'KILL' else '')
                for e in ended]
    problems += [f'lane {lane.name}: still running after its cleanup: {reaper.shown(proc)}' for proc in left]
    for problem in problems:
        print('SAFETY: ' + problem, flush=True)
    return problems, bool(left)


def run_lanes(plan, shards, folder, suite_of, optional, stop, keep):
    """Run the lanes side by side and check each: (results, problems, uncertain, the lanes, pressure). A signal stops
    nothing in the middle: every child is told, its output read while it cleans up, and every lane is checked."""
    started, before = [], lanes.pressure()
    try:
        start_lanes(plan, shards, folder, started)
        follow(started)
        stop.cleaning = True   # every lane is checked whatever comes now; a signal that comes is acted on afterwards
    except Interrupted:
        stop.cleaning = True
        for lane in started:
            if lane.process and lane.process.poll() is None:
                with contextlib.suppress(OSError):
                    os.kill(lane.process.pid, stop.signum)
        follow(started, stop=stop, limit=120)
    after = lanes.pressure()
    signalled = stop.signum is not None
    results, problems, uncertain = [], [], False
    for lane in started:
        lane_results, lane_problems = collect(lane, suite_of, optional, signalled)
        cleaned, unsure = check_lane(lane, stop)
        results += lane_results
        problems += lane_problems + cleaned
        uncertain = uncertain or unsure
        if keep:
            print(f'Lane {lane.name}: scratch root kept: {lane.root}', flush=True)
        else:
            shutil.rmtree(lane.root, ignore_errors=True)
    stop.cleaning = stop.signum is not None
    return results, problems, uncertain, started, lanes.pressure_change(before, after)


def run_alone(pairs, env, scratch, home, records, groups, optional, shards, results):
    """The parent's own scripts, one after another, as before lanes: each appended to results as it starts."""
    for name, script in pairs:
        print(f'\n=== {name}: {script}', flush=True)
        result = Result(name, script)
        results.append(result)
        argv = command(script, env)
        if argv is None:
            print('SKIP: needs uv or the pyte module', flush=True)
            result.counted_by = 'runner'
            result.skipped = [{'test': WHOLE_SUITE, 'reason': 'needs uv or the pyte module',
                               'optional': (script, WHOLE_SUITE) in optional}]
            if (script, WHOLE_SUITE) in optional:
                result.skipped[0]['why'] = optional[(script, WHOLE_SUITE)]
            continue
        run_script(result, script, argv, env, scratch, home, records / f'{len(results)}.jsonl', groups, optional,
                   shards)
        for problem in result.safety:
            print('SAFETY: ' + problem, flush=True)
        for problem in result.evidence:
            print('EVIDENCE: ' + problem, flush=True)


def overlaps(results):
    """Fill in, for each script, the scripts that ran at the same time (on the shared clock)."""
    timed = [r for r in results if r.start is not None and r.end is not None]
    for r in timed:
        r.overlapped = [o.script for o in timed if o is not r and o.start < r.end and o.end > r.start]


def scratch_for(args):
    """The run's scratch folder: a new one under the system's temporary base, or, for a lane's child, the empty root
    its parent made there. Refuses (LiveHome) what is neither."""
    if not args.lane_of:   # in the system's temporary folder, never the caller's TMPDIR, which may name a home folder
        return Path(tempfile.mkdtemp(prefix='workbench-tests-', dir=support.scratch_root()))
    root = args.lane_root.resolve()
    if root.parent != support.scratch_root().resolve() or not root.name.startswith(LANE_PREFIX) \
            or not root.is_dir() or any(root.iterdir()):
        raise support.LiveHome(f'{args.lane_root} is not an empty lane root its parent made under the system base')
    return root


def main(argv=None):
    if sys.version_info < (3, 11):
        sys.exit('The tests need Python 3.11 or newer.')
    began = time.time()
    parser, args = parse(argv)
    selection = choose_changed(args.changed, args.quick, args.wide, args.dry_run) if args.changed else None
    suite_of = {}
    for name, listed in SUITES.items():
        for script in listed:
            suite_of.setdefault(script, name)
    if args.scripts is not None:
        chosen, left_out = [], []
        pairs = [(suite_of[script], script) for script in args.scripts]
    else:
        if selection:
            chosen = selection.suites
        else:
            chosen = args.suites or [name for name in SUITES if not (args.quick and name in SLOW)]
        left_out = [name for name in chosen if name in args.left_out]
        chosen = [name for name in chosen if name not in left_out]
        left_out += [script for name in chosen for script in SUITES[name] if script in args.left_out]
        if left_out:
            print(f'--except leaves out: {", ".join(left_out)}', flush=True)
        missing = [name for name in SUITES if name not in chosen]
        if args.require_all and missing:   # --quick, or suites named: a report that says "every suite" must be one
            parser.error('release mode (--require-all) runs every suite, but this run would leave out: '
                         + ', '.join(missing))
        pairs = [(name, script) for name in chosen for script in SUITES[name] if script not in left_out]
    wanted, shards, why = mode(args)
    plan = lane_plan(pairs) if wanted else {}
    in_lanes = {script for scripts in plan.values() for script in scripts}
    alone = [(name, script) for name, script in pairs if script not in in_lanes]
    if plan:
        print(f'Mode: lanes {", ".join(f"{name} ({len(s)} script(s))" for name, s in plan.items())} side by side, then '
              f'{len(alone)} script(s) alone; {shards} shard(s) for a script that splits ({why})', flush=True)
    else:
        print(f'Mode: one script at a time, {shards} shard(s) for a script that splits ({why}'
              + ('; the selected lane scripts are in one lane or none' if wanted else '') + ')', flush=True)
    if args.dry_run:
        return 0
    optional = dict(OPTIONAL_SKIPS)
    try:
        scratch = scratch_for(args)
    except support.LiveHome as error:
        sys.exit(f'Refusing to run: {error}')
    home = scratch / 'home'
    results, late, problems, started, pressure = [], [], [], [], None
    env = None
    if args.lane_of:
        marker = os.environ.get(reaper.MARKER, '')
        if not re.fullmatch(r'[0-9a-f]{16}', marker):
            sys.exit('Refusing to run: a lane runner needs the marker its parent made, in its environment')
        groups = Owned(marker, lanes.Registry(args.lane_registry))
    else:
        groups = Owned(secrets.token_hex(8))
    stop = Stop()
    handlers = listen(stop)
    try:
        try:
            try:
                support.check_home(home)
            except support.LiveHome as error:
                sys.exit(f'Refusing to run: {error}')
            written = support.stage_everything(home)
            print(f'Staged {len(written)} files into {home}', flush=True)
            env = dict(support.environment(home), **{reaper.MARKER: groups.run_id})   # who started a suite's processes
            print(f'Test safety: tmux socket {env["WORKSPACE_TMUX_SOCKET"]} in {env["TMUX_TMPDIR"]}; '
                  f'traps in {Path(env["AGENT_PAIR_POWEROFF"]).parent}; no screen', flush=True)
            records = scratch / 'results'
            records.mkdir()
            if plan:
                folder = scratch / 'lanes'   # the lanes' registries and reports: outside their roots
                folder.mkdir()
                lane_results, problems, uncertain, started, pressure = run_lanes(
                    plan, shards, folder, suite_of, optional, stop, args.keep)
                results += lane_results
                if stop.signum is not None:
                    raise Interrupted(stop.signum)
                if uncertain:
                    problems.append("a lane's cleanup is uncertain: the scripts that run alone were not started")
                    alone = []
            run_alone(alone, env, scratch, home, records, groups, optional, shards, results)
        except Interrupted:
            pass   # stop.signum says which: the cleanup below ends what the run started
        finally:
            stop.cleaning = True   # a further signal now only shortens the grace periods
            if stop.signum is not None:
                end_run(groups, scratch, stop)
                if results and results[-1].exit is None and results[-1].counted_by == '' \
                        and results[-1].lane == 'alone':
                    results[-1].exit = 128 + stop.signum   # the suite that was running when the signal came
            if env is not None:   # a run that ended some other way: what it left running is stopped too
                late = support.check_after(home, wait=0)
                for problem in late:
                    print(f'SAFETY: {problem} (found at the final cleanup)', flush=True)
            if args.keep:
                print(f'\nScratch folder kept: {scratch}')
            elif not args.lane_of:   # a lane's root is its parent's to remove
                shutil.rmtree(scratch, ignore_errors=True)
        order = {script: index for index, (_, script) in enumerate(pairs)}
        results.sort(key=lambda r: order.get(r.script, len(order)))
        overlaps(results)
        interrupted = signal.Signals(stop.signum).name if stop.signum is not None else None
        green, required = summary(results, late, args.require_all, optional, interrupted, problems)
        code = 128 + stop.signum if interrupted else 0 if green else 1
        if args.report:
            write_report(args, code, green, interrupted, left_out, selection, results, late, required, problems,
                         started, pressure, shards, why, time.time() - began)
        return code
    finally:
        for number, handler in handlers.items():
            signal.signal(number, handler)


def write_report(args, code, green, interrupted, left_out, selection, results, late, required, problems, started,
                 pressure, shards, why, wall):
    suites = [dict(asdict(r), verdict=r.verdict, seconds=round(r.seconds, 1)) for r in results]
    args.report.write_text(json.dumps({
        'require_all': args.require_all, 'green': green, 'exit': code, 'interrupted': interrupted,
        'left_out': left_out,
        'changed': None if selection is None else {
            'files': selection.changed, 'suites': selection.suites, 'everything': selection.everything,
            'notes': selection.notes, 'wide': args.wide, 'base': selection.base,
            'why': selection.why, 'triggers': selection.triggers, 'forcing': selection.forcing,
            'components': selection.components, 'label_proof': selection.proved},
        'mode': {'lanes': [lane.name for lane in started], 'shards': shards, 'why': why},
        'wall_seconds': round(wall, 1),
        'lanes': {lane.name: {'scripts': lane.scripts, 'exit': lane.exit,
                              'seconds': round(lane.ended - lane.started, 1) if lane.ended else None}
                  for lane in started},
        'pressure': pressure,
        'problems': list(problems),
        'totals': totals(results), 'suites': suites, 'final_cleanup': late,
        'required_skips': [{'script': r.script, **skip} for r, skip in required]}, indent=2) + '\n')


if __name__ == '__main__':
    sys.exit(main())
