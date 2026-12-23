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
  tests/run.py --jobs 8         run at most 8 units at once in the pool (see Pool below)
  tests/run.py --serial         no pool: one script at a time, unsplit, in this process
  tests/run.py --shards 4       split every script of SPLITS into 4 parts instead of its own number
  tests/run.py --scripts agents/test_offline.py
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

Pool. A run of several scripts (or of one that splits) runs them side by side as units, a unit being a script or one
part of a split script (SPLITS, tools/ci/shard.py), each in a child runner with a scratch root, home, traps, tmux
folder and socket, counts, marker and process groups of its own (tools/ci/pool.py). How many at once: three a thread
of the budget offered, at most SLOT_CAP, fewer for a small claim; SLOTS_WITHOUT_OFFER without one. The longest start
first (LONG_FIRST). A script that looks at every process gets a process list of its own (PRIVATE_PROCESSES). What
measures, or cannot share the machine, runs after the pool, one at a time, each with its reason (ALONE, ALONE_TESTS).
A listed script whose listing fails, is empty or cut short fails and is never run whole instead. A run started inside
a suite opens no pool unless it asks for one. --lanes is accepted for one release as a name for the pool.

A failure in the pool fails the run and is never turned green; the runner prints the command that runs the script
alone (a pass there means "load suspected", nothing more). The report adds, per script, its start and end on the shared
clock and the scripts that overlapped it; per unit, its times; per run, the wall time, the processor and memory
pressure over the pool (/proc/pressure) and, for a wide run, what the narrower choices would have run (shadow). Two
whole runs at the same time are not made safe.

Release mode (--require-all) also fails the run on every skip that OPTIONAL_SKIPS does not
declare and on every suite that passed no check, so a release claims only what ran. It runs every suite: the runner
refuses it with --quick, --changed, --except, or a list of suites that leaves any out. Run it with
WORKBENCH_ONLINE=1, or the online checks skip.
"""
import argparse
import codecs
import contextlib
from dataclasses import asdict, dataclass, field
import functools
import io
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
import pool  # noqa: E402
import reads as observation  # noqa: E402
import reaper  # noqa: E402
import shard  # noqa: E402
import support  # noqa: E402

SUITES = {
    'repo': ['repo/test_repo.py', 'repo/test_publication.py', 'repo/test_test_safety.py', 'repo/test_run_results.py',
             'repo/test_architecture.py', 'repo/test_boundaries.py'],
    'standards': ['repo/test_standards.py'],
    # The runner and its tools (tools/ci): ending what a run started, choosing suites from a change, sharding, the pool.
    'tooling': ['repo/test_run_cleanup.py', 'repo/test_changed.py', 'repo/test_shard.py', 'repo/test_pool.py',
                'repo/test_reads.py'],
    'installer': ['installer/test_installer.py', 'installer/test_memory_rules_merge.py', 'installer/test_generations.py',
                  'installer/test_relay_pins.py'],
    'memory': ['memory/test_ai_memory.py', 'memory/starter/test_starter_content.py',
               'memory/starter/test_starter_privacy.py'],
    'copy': ['workspace/test_copy_everything.py'],
    'workspace': ['workspace/check_workspace.py', 'workspace/test_reopen.py', 'workspace/test_pins.py',
                  'workspace/test_agent_names.py',
                  'workspace/test_open_path.py', 'workspace/test_foreign_agent.py', 'workspace/package_api/test_api.py',
                  'workspace/v4/test_v4_workspace.py'],
    'menu': ['workspace/test_menu.py', 'workspace/optional_task/test_optional_task.py', 'workspace/test_producers.py',
             'workspace/wb_menu/test_package.py'],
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
                      'relay/runtime/test_typing.py', 'relay/runtime/test_revision4.py', 'relay/runtime/test_unanswered.py',
                      'relay/runtime/test_banner_helper.py', 'relay/runtime/test_banner.py', 'relay/runtime/test_box.py',
                      'relay/runtime/test_shared.py', 'relay/runtime/test_parts.py'],
    # The pure version 4 protocol (wb_relay.protocol): its rules, words, grammar, controls, topologies and saved state.
    'protocol': ['relay/protocol/test_rules.py', 'relay/protocol/test_registry.py', 'relay/protocol/test_grammar.py',
                 'relay/protocol/test_controls.py', 'relay/protocol/test_topology.py',
                 'relay/protocol/test_state_io.py', 'relay/protocol/test_comeback.py', 'relay/protocol/test_three.py',
                 'relay/protocol/test_paused.py', 'relay/protocol/test_revisions.py',
                 'relay/protocol/test_revision5.py', 'relay/protocol/test_revision6.py', 'relay/protocol/test_revision7.py'],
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
    'relay': ['agents/test_offline.py', 'agents/test_joined.py'],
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
    unit: str = 'alone'        # how it ran: in the 'pool', 'alone' (also: in this process), or both
    start: float | None = None   # on the clock parent and children share (time.time())
    end: float | None = None
    overlapped: list = field(default_factory=list)   # the scripts that ran at the same time
    exit_signal: str | None = None   # the signal that ended it, when one did
    rerun: str | None = None   # for a failure in the pool: the command that runs it alone
    reads: list = field(default_factory=list)      # shipped files seen read (tools/ci/reads.py)
    reads_unknown: list = field(default_factory=list)   # replaced or gone, so their reading cannot be told
    observed: str = ''         # what the reads are worth: 'measured', 'partly measured: ...', 'not measured: ...'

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
        """A Result from a report's entry (a unit's child runner wrote it); the fields the report adds are dropped."""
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
# Scripts whose tests are independent of each other, and the parts the pool splits each into. Each test makes its own
# folders and sockets (tests/agents/test_offline.py: PairTest.setUp and the like); a script is added only once a split
# run of it gave the same test ids and outcomes as an unsplit one (tools/ci/pool.py compare).
SPLITS = {'qualification/test_harness.py': 8, 'agents/test_offline.py': 16, 'agents/test_four_fake.py': 9,
          'agents/v3/test_four3_fake.py': 7, 'repo/test_changed.py': 4, 'relay/selection/test_v4_sessions.py': 8,
          'workspace/test_listbox.py': 4, 'agents/test_agent_budget_walls.py': 4, 'agents/test_agent_budget_pool.py': 3,
          'agents/test_budget_contract.py': 2, 'agents/test_joined.py': 8}
# The plain scripts, counted from the PASS, FAIL and SKIP lines they print by design. Every other script is a unittest
# script and must leave a valid record (a lost one fails it).
COUNTED_FROM_OUTPUT = ('workspace/check_workspace.py', 'agents/test_agent_budget.py')
# The pool (decision: a-pool-of-test-runners). The units that take longest start first, so that none is left to run on
# its own at the end; the order is advice and nothing depends on it.
LONG_FIRST = ('qualification/test_harness.py', 'agents/test_offline.py', 'agents/test_joined.py', 'repo/test_changed.py',
              'qualification/test_restore_drill.py', 'relay/selection/test_v4_sessions.py',
              'workspace/test_listbox.py', 'agents/test_agent_budget_walls.py', 'qualification/test_preflight.py',
              'agents/test_budget_contract.py', 'agents/test_agent_budget_pool.py')
# What runs after the pool, one at a time: whole scripts, then single tests of a script, each with why.
ALONE = {'repo/test_test_safety.py': 'a display number it freed, taken by a neighbour, would read as a leak'}
ALONE_TESTS = {
    'agents/test_agent_budget_pool.py': (('Cheap.test_the_watcher_costs_almost_nothing',),
                                         'it measures processor time'),
    'agents/test_agent_budget_walls.py': (('WallsCheap.test_the_watcher_costs_almost_nothing',),
                                          'it measures processor time'),
    'agents/test_budget_contract.py': (('Contract.test_every_generation_reads_the_jobs_alike',
                                        'ContractWalls.test_every_generation_reads_the_jobs_alike'),
                                       'it compares readings taken at the same moment'),
}
# Scripts that look at every process on the machine: in the pool each gets a process list of its own; where that does
# not work (no bubblewrap), each runs alone.
PRIVATE_PROCESSES = ('repo/test_run_cleanup.py', 'agents/test_agent_budget.py')
SLOTS_PER_THREAD = 3         # units mostly wait; 34 to 37 at once were measured on 10 processors
SLOT_CAP = 36
SLOTS_WITHOUT_OFFER = 8      # no budget offered: a small run surprises nobody
SLOT_GB, SLOT_SPARE_GB = 0.1, 1.5   # memory a unit needs, and what the budget suite alone holds
UNIT_PREFIX = 'wbt-u-'       # a unit's scratch root, <base>/wbt-u-XXXXXXXX: 10 bytes shorter than workbench-tests-XXXXXXXX
SOCKET_PATH_MAX = 107        # bytes a unix socket's path holds (tools/trials/sandbox.py)
LONGEST_SOCKET_TAIL = 76     # the qualification harness's longest socket path below a scratch root: 105 bytes in all
                             # under /tmp/workbench-tests-XXXXXXXX
LISTING_SECONDS = 120        # a script's listing that takes longer is ended and fails it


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
            raise pool.Interrupted(signum)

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
        self.leaders = {}          # {pgid: its leader's start time}: a number handed out again is never signalled
        self.registry = registry   # a unit's child runner: tells the parent each group it starts and retires

    def add(self, pgid):
        super().add(pgid)
        self.leaders[pgid] = reaper.start_of(pgid) or 0
        if self.registry:
            self.registry.register(pgid, self.leaders[pgid])

    def clear(self):
        if self.registry:
            for pgid in sorted(self):
                self.registry.retire(pgid)
        self.leaders.clear()
        super().clear()

    def live(self):
        """The group numbers that may still be signalled."""
        return reaper.ours(self.leaders)


def owned_by_the_run(groups):
    """The processes the run started and may end: those in its process groups, and those carrying its marker."""
    return reaper.unique(reaper.members(groups.live()), reaper.marked(groups.run_id))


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
    ended = reaper.end(found, groups.live()) if found else []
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
        ended += reaper.end(found, groups.live(), hurry=lambda: stop.again)
    print(f'Ended {len(ended)} process(es):' if ended else 'Nothing of the run was still running.', flush=True)
    for e in ended:
        print(f'  {reaper.shown(e.proc)}' + (' (needed KILL)' if e.how == 'KILL' else ''), flush=True)
    say_what_is_left_alone(groups, scratch, [e.proc for e in ended])
    return name


def list_tests(script, env, cwd, groups=None):
    """(the ids of the tests a unittest script defines, what is wrong with the listing or None), found by running the
    script with unittest.main() replaced by a listing (tools/ci/shard.py). A listing is test code too: it runs in a
    stage with the run's marker and a group of its own, its exit is checked, and what it leaves is ended and fails it.
    Its output goes to files, so nothing left running can hold it open."""
    groups = Owned(secrets.token_hex(8)) if groups is None else groups
    env = dict(env, **{reaper.MARKER: groups.run_id})
    with tempfile.TemporaryFile(dir=cwd) as out, tempfile.TemporaryFile(dir=cwd) as said:
        process = subprocess.Popen([sys.executable, '-c', LISTING, str(HERE / script)], cwd=cwd, env=env, stdout=out,
                                   stderr=said, start_new_session=True)
        groups.add(process.pid)
        try:
            code = process.wait(timeout=LISTING_SECONDS)
        except subprocess.TimeoutExpired:
            code = None
        left = support.check_after(Path(env['HOME']), wait=0.5) + sweep(groups, cwd)
        groups.clear()
        process.wait()
        out.seek(0)
        said.seek(0)
        output, errors = (stream.read().decode(errors='replace') for stream in (out, said))
    tests = shard.tests_in(output)
    if code != 0:
        sys.stdout.write(errors[-3000:])
        return tests, 'its listing did not end' if code is None else f'its listing failed (exit {code})'
    if left:
        return tests, 'its listing: ' + '; '.join(left)
    if shard.listed(output) != len(tests):
        return tests, 'its listing is not complete'
    if not tests:
        return tests, 'it listed no test'
    twice = sorted({test for test in tests if tests.count(test) > 1})
    return tests, f'its listing names a test twice: {", ".join(twice)}' if twice else None


def run_script(result, script, argv, env, scratch, home, record, groups, optional, assigned=None):
    """Run one suite script and fill in result (exit status, seconds, counts, safety problems). assigned: the tests of
    a split script this run is given, which must be exactly the tests it begins."""
    started = time.monotonic()
    result.start = time.time()
    try:
        result.exit, marks, output = run_suite(argv + (assigned or []), scratch,
                                               dict(env, **{support.RESULTS: str(record)}), groups=groups)
        try:
            result.seconds = time.monotonic() - started
            count(result, record, marks, optional)
            if assigned is not None:
                result.evidence += pool.compare_assigned(assigned, pool.load(record)[0])
            result.safety = support.check_after(home) + sweep(groups, scratch)
            groups.clear()   # only once its cleanup is done: after a signal, end_run() still needs the group
        finally:
            output.close()
    finally:
        result.end = time.time()
        if result.exit is not None and result.exit < 0:
            result.exit_signal = signal.Signals(-result.exit).name


def count(result, record, marks, optional):
    """Fill in result's counts and outcomes: from the suite's unittest records, or, for a script in COUNTED_FROM_OUTPUT,
    from its result lines. A missing or invalid record is a problem of the script's evidence."""
    if result.script in COUNTED_FROM_OUTPUT:
        records, problems = [], []
    else:
        records, problems = pool.load(record)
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
    the run. problems: the run's own, such as a unit whose report is missing or whose cleanup is uncertain."""
    print('\nSummary (found: the tests a suite has; executed: those that ran to an outcome, skips not counted)')
    width = max((len(r.script) for r in results), default=0)
    for r in results:
        notes = [f'{r.seconds:.1f} s'] + ([f'{r.shards} shards'] if r.shards > 1 else [])
        notes += [r.unit] if r.unit != 'alone' else []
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
        print('\nFailed in the pool; to run it alone (a pass there means "load suspected", never a green gate):')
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
    proved = changed.proofs(REPO, ancestor, files, arch, SUITES)
    selection = (changed.wide if wide else changed.narrow)(files, arch, SUITES, REPO, proved)
    selection.proved = proved
    selection.triggers = changed.explain(selection, arch, SUITES, REPO, proved, wide)
    selection.base = {'named': base, 'merge_base': ancestor}
    where = f'{base} (merge base {ancestor[:7]})'
    slow = [name for name in selection.suites if quick and name in SLOW]
    selection.suites = [name for name in selection.suites if name not in slow]
    print('\n'.join(changed.report(selection, where)))
    if wide:
        selection.shadow = {'narrow': changed.narrow(files, arch, SUITES, REPO, proved).suites,
                            'raw': changed.raw(files, arch, SUITES, REPO)}
    elif not selection.everything and set(selection.suites) == set(changed.wide(files, arch, SUITES, REPO,
                                                                                proved).suites):
        print("This choice equals the release run's (--wide): do not run both on one tree.")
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
                             'one)')
    parser.add_argument('--dry-run', action='store_true',
                        help='with --changed: say which suites it chooses, run nothing')
    parser.add_argument('--shards', type=int, metavar='N',
                        help='split every script of SPLITS into N parts instead of its own number')
    parser.add_argument('--jobs', type=int, metavar='N', help='run at most N units at once')
    parser.add_argument('--scripts', nargs='+', metavar='PATH',
                        help='run exactly these scripts, each named as SUITES lists it; not with suites, --changed, '
                             '--except or --require-all')
    parser.add_argument('--lanes', action='store_true', help='a name for the pool, kept for one release')
    parser.add_argument('--serial', action='store_true',
                        help='no pool: one script at a time, unsplit, in this process')
    parser.add_argument('--except', dest='left_out', nargs='+', default=[], metavar='NAME',
                        help='leave these suites, or these scripts of a suite (as SUITES lists them), out of the '
                             'run; not in release mode; put it last')
    parser.add_argument('--keep', action='store_true', help='keep the scratch folder')
    parser.add_argument('--require-all', action='store_true',
                        help='release mode: any skip not declared in OPTIONAL_SKIPS fails the run')
    parser.add_argument('--report', metavar='FILE', type=Path, help='also write the results to FILE as JSON')
    # A unit's child runner, started by the parent runner only: the file that tells it its script, tests, scratch
    # root, registry and report. Its marker comes in its own environment (reaper.MARKER).
    parser.add_argument('--unit', type=Path, help=argparse.SUPPRESS)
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
    if args.jobs is not None and args.jobs < 1:
        parser.error('--jobs takes a number of one or more')
    for given, name in ((args.lanes, '--lanes'), (args.jobs and args.jobs > 1, '--jobs'),
                        (args.shards and args.shards > 1, '--shards')):
        if args.serial and given:
            parser.error(f'--serial and {name} ask for opposite things; give one')
    if args.unit and (args.suites or args.changed or args.scripts or args.left_out or args.require_all):
        parser.error('--unit comes from the parent runner and takes no choice of suites')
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
    return parser, args


def number(text, kind=int):
    try:
        return kind(text)
    except (TypeError, ValueError):
        return 0


def pool_size(args):
    """(slots, why): how many units may run at once. Three a thread of the budget offered (AGENT_BUDGET_THREADS), since
    units mostly wait, with a cap and less for a small claim of memory; SLOTS_WITHOUT_OFFER without an offer. --jobs
    decides instead (it says so when that is fewer than the offer gives: it sets places, not threads), --serial means
    one, and a run started inside a suite opens no pool unless it asks for one."""
    if args.serial:
        return 1, '--serial'
    nested = os.environ.get('WORKBENCH_NESTED')
    if args.jobs:
        offered = None if nested or not number(os.environ.get('AGENT_BUDGET_THREADS')) else offered_slots()[0]
        if offered and args.jobs < offered:
            return args.jobs, f'--jobs: fewer places than the {offered} the budget offers'
        return args.jobs, '--jobs'
    if nested:
        return args.shards or 1, 'a run inside a run: no pool unless it asks for one'
    return offered_slots()


def offered_slots():
    """(slots, why) from the budget's offer alone."""
    threads = number(os.environ.get('AGENT_BUDGET_THREADS'))
    if not threads:
        return SLOTS_WITHOUT_OFFER, 'no budget offered'
    slots, why = min(SLOT_CAP, SLOTS_PER_THREAD * threads), f'{threads} thread(s) offered'
    memory = number(os.environ.get('AGENT_BUDGET_RAM_GB'), float)
    if memory and slots > max(2, int((memory - SLOT_SPARE_GB) / SLOT_GB)):
        slots, why = max(2, int((memory - SLOT_SPARE_GB) / SLOT_GB)), f'{memory:g} GB claimed'
    return slots, why


@functools.lru_cache(maxsize=None)
def private_processes_work():
    """Whether a unit can have a process list of its own here (bubblewrap, unprivileged namespaces)."""
    if not shutil.which('bwrap'):
        return False
    try:
        return subprocess.run([*pool.PRIVATE, 'true'], capture_output=True, timeout=30).returncode == 0
    except (OSError, subprocess.TimeoutExpired):
        return False


def labels(pairs):
    """{script: the name its units carry}: the file's name, with its folder where two files share one."""
    stems = [Path(script).stem for _, script in pairs]
    return {script: Path(script).stem if stems.count(Path(script).stem) == 1
            else f'{Path(script).parent.name}/{Path(script).stem}' for _, script in pairs}


def plan_units(pairs, splits, env, scratch, groups):
    """(units of the pool, units that run after it one at a time, {script: its tests' number} for the listed scripts,
    [a failed Result for each script whose listing cannot be trusted]). splits: --shards N, or None for SPLITS."""
    together, alone, totals, broken = [], [], {}, []
    names = labels(pairs)
    for suite, script in pairs:
        name = names[script]
        private = script in PRIVATE_PROCESSES and private_processes_work()
        reason = ALONE.get(script)
        if script in PRIVATE_PROCESSES and not private:
            reason = ('it looks at every process, and no process list of its own works here (bubblewrap)')
        if reason:
            alone.append(pool.Unit(name, suite, script, phase='alone', reason=reason))
            continue
        apart, why = ALONE_TESTS.get(script, ((), ''))
        parts = (splits or SPLITS[script]) if script in SPLITS else 1
        if parts < 2 and not apart:
            together.append(pool.Unit(name, suite, script, private=private))
            continue
        tests, problem = list_tests(script, env, scratch, groups)
        if problem:
            print(f'EVIDENCE: {script}: {problem}', flush=True)
            broken.append(Result(suite, script, counted_by='runner', evidence=[problem]))
            continue
        totals[script] = len(tests)
        shares = shard.split([test for test in tests if test not in apart], parts)
        together += [pool.Unit(f'{name} {number_}/{len(shares)}' if len(shares) > 1 else name, suite, script,
                               tests=share, private=private) for number_, share in enumerate(shares, 1)]
        measured = [test for test in tests if test in apart]
        if measured:
            alone.append(pool.Unit(f'{name} alone', suite, script, tests=measured, phase='alone', reason=why))
    first = {script: index for index, script in enumerate(LONG_FIRST)}
    together.sort(key=lambda unit: first.get(unit.script, len(first)))   # a stable sort: then the table's order
    return together, alone, totals, broken


def unit_command(spec):
    """A unit's child runner: this module from a clean start (the caller's environment, not the parent's stage), told
    everything by its spec file."""
    boot = '; '.join(['import sys', f'sys.path.insert(0, {str(HERE)!r})', 'import run', 'sys.exit(run.main())'])
    return [sys.executable, '-c', boot, '--unit', str(spec)]


def start_unit(unit, number_, folder):
    """Make the unit's root, marker, registry and spec, then start its child. They exist before the child does, so a
    signal during the start still finds what the child began by the marker."""
    unit.root = Path(tempfile.mkdtemp(prefix=UNIT_PREFIX, dir=support.scratch_root()))
    unit.marker = secrets.token_hex(8)
    unit.registry = pool.Registry(folder / f'{number_}.groups')
    unit.report, unit.spec = folder / f'{number_}.json', folder / f'{number_}.spec'
    unit.spec.write_text(json.dumps({'suite': unit.suite, 'script': unit.script, 'tests': unit.tests,
                                     'root': str(unit.root), 'registry': str(unit.registry.path),
                                     'report': str(unit.report), 'counted': unit.script in COUNTED_FROM_OUTPUT}))
    argv = unit_command(unit.spec)
    unit.started = time.time()
    unit.process = subprocess.Popen(pool.PRIVATE + argv if unit.private else argv, cwd=unit.root,
                                    env=dict(os.environ, **{reaper.MARKER: unit.marker}), stdout=subprocess.PIPE,
                                    stderr=subprocess.STDOUT, start_new_session=True)
    unit.leader = reaper.start_of(unit.process.pid) or 0
    print(f'Unit {unit.label}: pid {unit.process.pid}, scratch root {unit.root}'
          + (f' (alone: {unit.reason})' if unit.phase == 'alone' else ''), flush=True)


def collect(unit, optional, stopped):
    """(the unit's Result, problems of the run): the report must cover its script once and fit its exit; a missing
    report, another script in it, an interruption the parent did not cause and the child's final-cleanup problems are
    the run's problems. Without a result, one that fails on its evidence."""
    problems, items, report, name = [], [], None, f'unit {unit.label}'
    try:
        report = json.loads(unit.report.read_text())
        items = [item for item in report['suites'] if isinstance(item, dict) and 'script' in item]
    except (OSError, ValueError, KeyError, TypeError, AttributeError):
        report = None
        problems.append(f'{name}: its runner left no report (exit {unit.exit})')
    if report is not None:
        if report.get('exit') != unit.exit:
            problems.append(f'{name}: its runner exited {unit.exit}, its report says {report.get("exit")}')
        if report.get('interrupted') and not stopped:
            problems.append(f'{name}: its runner was interrupted by {report["interrupted"]}')
        problems += [f'{name}: {problem} (found at its final cleanup)' for problem in report.get('final_cleanup') or []]
        problems += [f'{name}: its report has {script}, which is not its script'
                     for script in sorted({item['script'] for item in items} - {unit.script})]
    found = [item for item in items if item['script'] == unit.script]
    if len(found) == 1:
        result = Result.from_report(found[0])
        for skip in result.skipped:   # the parent's declarations decide what release mode accepts
            why = optional.get((unit.script, skip['test']), '')
            skip.pop('why', None)
            skip.update(optional=bool(why), **({'why': why} if why else {}))
    else:
        result = Result(unit.suite, unit.script, exit=unit.exit, counted_by='runner')
        result.evidence.append(f'{name}: its report has this script {len(found)} time(s), not once')
    return result, problems


def merge(suite, script, parts, total):
    """One Result for a script from its units' results, as if it had run once: the counts added up, the first non-zero
    exit, every problem under its unit's name. parts: [(unit, Result or None when it never started)]; total: the
    number of tests the script listed (None where it was not listed), which the parts together must have found."""
    if len(parts) == 1 and parts[0][1] is not None and parts[0][0].tests is None:
        return parts[0][1]
    merged = Result(suite, script, shards=len(parts))
    done = [(unit, result) for unit, result in parts if result is not None]
    for unit, result in parts:
        if result is None:
            merged.evidence.append(f'{unit.label}: not started')
            continue
        merged.evidence += [f'{unit.label}: {problem}' for problem in result.evidence]
        merged.safety += [f'{unit.label}: {problem}' for problem in result.safety]
    if not done:
        return merged
    exits = [result.exit for _, result in done if result.exit is not None]
    merged.exit = next((code for code in exits if code), 0) if exits else None
    merged.exit_signal = next((result.exit_signal for _, result in done if result.exit_signal), None)
    merged.start, merged.end = min(unit.started for unit, _ in done), max(unit.ended for unit, _ in done)
    merged.seconds = max(0.0, merged.end - merged.start)
    merged.counted_by = done[0][1].counted_by
    merged.reads = sorted({path for _, result in done for path in result.reads})
    merged.reads_unknown = sorted({path for _, result in done for path in result.reads_unknown})
    merged.observed = max((result.observed for _, result in done), key=lambda text: (
        text.startswith('not'), text.startswith('partly'), len(text)))
    merged.unit = ' and '.join(sorted({unit.phase for unit, _ in done}, reverse=True))
    merged.found = sum(result.found or 0 for _, result in done)
    merged.started = sum(result.started or 0 for _, result in done)
    for name in ('executed', 'passed', 'failed', 'errors'):
        setattr(merged, name, sum(getattr(result, name) for _, result in done))
    for name in ('expected_failures', 'unexpected_successes', 'skipped', 'tests'):
        setattr(merged, name, [item for _, result in done for item in getattr(result, name)])
    if total is not None and merged.found != total:
        merged.safety.append(f'the {len(parts)} shards found {merged.found} of the script\'s {total} tests '
                             '(a shard stopped early, or ran a test twice)')
    return merged


@dataclass
class Pooled:
    """What the pool's units gave: their results, the run's problems, and whether a cleanup is uncertain."""
    units: list = field(default_factory=list)      # every unit planned, in the order planned
    results: dict = field(default_factory=dict)    # {id(unit): Result}
    totals: dict = field(default_factory=dict)
    broken: list = field(default_factory=list)
    problems: list = field(default_factory=list)
    uncertain: bool = False
    pressure: dict | None = None


def run_pool(state, pairs, slots, splits, env, scratch, groups, optional, stop, keep):
    """Plan the units, run the pool, then what runs alone, one at a time; an alone unit never starts while a cleanup is
    uncertain. state (a Pooled) is filled as they end, so an interrupted run still reports what ran."""
    together, alone, state.totals, state.broken = plan_units(pairs, splits, env, scratch, groups)
    state.units = together + alone
    folder = scratch / 'units'   # the specs, registries and reports: outside the units' roots
    folder.mkdir()
    numbers = {id(unit): number_ for number_, unit in enumerate(state.units, 1)}

    def start(unit):
        start_unit(unit, numbers[id(unit)], folder)

    def finish(unit, running):
        stop.cleaning = True   # a signal that comes now is acted on once this unit is settled
        problems, unsure = pool.settle(unit, running, hurry=lambda: stop.again)
        result, more = collect(unit, optional, stop.signum is not None)
        stop.cleaning = stop.signum is not None
        unit.ended = unit.ended or time.time()
        result.unit = unit.phase
        state.results[id(unit)] = result
        state.problems += problems + more
        state.uncertain = state.uncertain or unsure
        print(f'Unit {unit.label}: {result.verdict} after {unit.ended - unit.started:.1f} s', flush=True)
        if unit.root and not keep:
            shutil.rmtree(unit.root, ignore_errors=True)
        elif unit.root:
            print(f'Unit {unit.label}: scratch root kept: {unit.root}', flush=True)

    before = pool.pressure()
    pool.run_units(together, slots, start, finish, stop)
    state.pressure = pool.pressure_change(before, pool.pressure())
    if stop.signum is not None:
        raise pool.Interrupted(stop.signum)
    if alone and state.uncertain:
        state.problems.append("a unit's cleanup is uncertain: what runs alone was not started")
    else:
        pool.run_units(alone, 1, start, finish, stop)
    if stop.signum is not None:
        raise pool.Interrupted(stop.signum)


def pooled_results(state):
    """One Result per script from the units, and the listings that failed."""
    by_script = {}
    for unit in state.units:
        by_script.setdefault(unit.script, []).append((unit, state.results.get(id(unit))))
    results = [merge(parts[0][0].suite, script, parts, state.totals.get(script)) for script, parts in by_script.items()
               if any(result is not None for _, result in parts) or state.uncertain]
    for result in results:
        if result.verdict == 'FAIL':
            result.rerun = f'tests/run.py --scripts {result.script}'
    return results + state.broken


def run_alone(pairs, env, scratch, home, records, groups, optional, results, assigned=None, shared=False):
    """Suites' scripts in this process, one after another: each appended to results as it starts. assigned: the tests a
    unit's child was given of its one script."""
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
        record = records / f'{len(results)}.jsonl'
        result.reads, result.reads_unknown, result.observed = observation.watch(
            REPO, home, HERE / script, shared,
            lambda: run_script(result, script, argv, env, scratch, home, record, groups, optional, assigned))
        for problem in result.safety:
            print('SAFETY: ' + problem, flush=True)
        for problem in result.evidence:
            print('EVIDENCE: ' + problem, flush=True)


def overlaps(results):
    """Fill in, for each script, the scripts that ran at the same time (on the shared clock)."""
    timed = [r for r in results if r.start is not None and r.end is not None]
    for r in timed:
        r.overlapped = [o.script for o in timed if o is not r and o.start < r.end and o.end > r.start]


def shadow(selection, results, problems, interrupted):
    """What the narrower choices would have run, and for every failure whether each held it (never acted on: the wide
    selection runs). A problem of the run or an interruption belongs to no suite, so neither can say: None."""
    narrow, raw = selection.shadow['narrow'], selection.shadow['raw']
    found = [{'script': r.script, 'suite': r.suite, 'narrow': r.suite in narrow, 'raw': r.suite in raw}
             for r in results if r.verdict == 'FAIL']
    found += [{'problem': what, 'narrow': None, 'raw': None}
              for what in [*problems, *([f'interrupted by {interrupted}'] if interrupted else [])]]
    return {**selection.shadow, 'failures': found}


def scratch_for(unit_root):
    """The run's scratch folder: a new one under the system's temporary base, or, for a unit's child, the empty root
    its parent made there. Refuses (LiveHome) what is neither."""
    if unit_root is None:   # in the system's temporary folder, never the caller's TMPDIR, which may name a home folder
        return Path(tempfile.mkdtemp(prefix='workbench-tests-', dir=support.scratch_root()))
    root = Path(unit_root).resolve()
    if root.parent != support.scratch_root().resolve() or not root.name.startswith(UNIT_PREFIX) \
            or not root.is_dir() or any(root.iterdir()):
        raise support.LiveHome(f'{unit_root} is not an empty unit root its parent made under the system base')
    return root


def main(argv=None):
    if sys.version_info < (3, 11):
        sys.exit('The tests need Python 3.11 or newer.')
    began = time.time()
    parser, args = parse(argv)
    spec, assigned = None, None
    if args.unit:
        spec = json.loads(args.unit.read_text())
        assigned = spec['tests']
        if assigned is not None and not assigned:
            sys.exit('Refusing to run: a unit given no test would run its whole script')
        globals()['COUNTED_FROM_OUTPUT'] = (spec['script'],) if spec['counted'] else ()
        args.report = Path(spec['report'])
    selection = choose_changed(args.changed, args.quick, args.wide, args.dry_run) if args.changed else None
    suite_of = {}
    for name, listed in SUITES.items():
        for script in listed:
            suite_of.setdefault(script, name)
    if spec:
        chosen, left_out = [], []
        pairs = [(spec['suite'], spec['script'])]
    elif args.scripts is not None:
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
    slots, why = pool_size(args)
    pooled = not spec and slots > 1 and (len(pairs) > 1 or any(s in SPLITS or s in ALONE_TESTS for _, s in pairs))
    if not spec:
        if args.lanes:
            print('--lanes is now the pool (this name goes in the next release).', flush=True)
        print(f'Mode: a pool of {slots}, each unit a child runner ({why})' if pooled else
              f'Mode: one script at a time, unsplit ({why})', flush=True)
    if args.dry_run:
        return 0
    optional = dict(OPTIONAL_SKIPS)
    try:
        scratch = scratch_for(spec['root'] if spec else None)
    except support.LiveHome as error:
        sys.exit(f'Refusing to run: {error}')
    home = scratch / 'home'
    results, late, state = [], [], Pooled()
    env = None
    if spec:
        marker = os.environ.get(reaper.MARKER, '')
        if not re.fullmatch(r'[0-9a-f]{16}', marker):
            sys.exit('Refusing to run: a unit runner needs the marker its parent made, in its environment')
        groups = Owned(marker, pool.Registry(spec['registry']))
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
            env = dict(support.environment(home), **{reaper.MARKER: groups.run_id})   # who started a suite's processes
            if not spec:
                print(f'Staged {len(written)} files into {home}', flush=True)
                print(f'Test safety: tmux socket {env["WORKSPACE_TMUX_SOCKET"]} in {env["TMUX_TMPDIR"]}; '
                      f'traps in {Path(env["AGENT_PAIR_POWEROFF"]).parent}; no screen', flush=True)
            records = scratch / 'results'
            records.mkdir()
            if pooled:
                run_pool(state, pairs, slots, args.shards, env, scratch, groups, optional, stop, args.keep)
            else:
                run_alone(pairs, env, scratch, home, records, groups, optional, results, assigned,
                          shared=not spec and len(pairs) > 1)
        except pool.Interrupted:
            pass   # stop.signum says which: the cleanup below ends what the run started
        finally:
            stop.cleaning = True   # a further signal now only shortens the grace periods
            if stop.signum is not None:
                end_run(groups, scratch, stop)
                if results and results[-1].exit is None and results[-1].counted_by == '':
                    results[-1].exit = 128 + stop.signum   # the suite that was running when the signal came
            if env is not None:   # a run that ended some other way: what it left running is stopped too
                late = support.check_after(home, wait=0)
                for problem in late:
                    print(f'SAFETY: {problem} (found at the final cleanup)', flush=True)
            if args.keep:
                print(f'\nScratch folder kept: {scratch}')
            elif not spec:   # a unit's root is its parent's to remove
                shutil.rmtree(scratch, ignore_errors=True)
        results += pooled_results(state)
        order = {script: index for index, (_, script) in enumerate(pairs)}
        results.sort(key=lambda r: order.get(r.script, len(order)))
        overlaps(results)
        interrupted = signal.Signals(stop.signum).name if stop.signum is not None else None
        with contextlib.redirect_stdout(io.StringIO()) if spec else contextlib.nullcontext():
            green, required = summary(results, late, args.require_all, optional, interrupted, state.problems)
        gaps = None
        if not spec and any(result.reads for result in results):
            gaps = observation.gaps(results, changed.architecture.load(REPO), SUITES, REPO)
            print('\n'.join(observation.report(results, gaps)))
        code = 128 + stop.signum if interrupted else 0 if green else 1
        if args.report:
            run_facts = {'mode': {'pool': slots if pooled else 0, 'shards': args.shards or 1, 'why': why},
                         'wall_seconds': round(time.time() - began, 1),
                         'units': {unit.label: {'script': unit.script, 'phase': unit.phase, 'start': unit.started,
                                                'end': unit.ended, 'exit': unit.exit,
                                                'tests': None if unit.tests is None else len(unit.tests)}
                                   for unit in state.units if unit.process is not None},
                         'pressure': state.pressure, 'problems': list(state.problems)}
            if gaps:
                run_facts['observed_gaps'] = observation.listing(gaps)
            if selection and args.wide:
                run_facts['shadow'] = shadow(selection, results, state.problems, interrupted)
            write_report(args, code, green, interrupted, left_out, selection, results, late, required, run_facts)
        return code
    finally:
        for number_, handler in handlers.items():
            signal.signal(number_, handler)


def write_report(args, code, green, interrupted, left_out, selection, results, late, required, run_facts):
    suites = [dict(asdict(r), verdict=r.verdict, seconds=round(r.seconds, 1)) for r in results]
    args.report.write_text(json.dumps({
        'require_all': args.require_all, 'green': green, 'exit': code, 'interrupted': interrupted,
        'left_out': left_out,
        'changed': None if selection is None else {
            'files': selection.changed, 'suites': selection.suites, 'everything': selection.everything,
            'notes': selection.notes, 'wide': args.wide, 'base': selection.base,
            'why': selection.why, 'triggers': selection.triggers, 'forcing': selection.forcing,
            'components': selection.components, 'label_proof': selection.proved},
        **run_facts,
        'totals': totals(results), 'suites': suites, 'final_cleanup': late,
        'required_skips': [{'script': r.script, **skip} for r, skip in required]}, indent=2) + '\n')


if __name__ == '__main__':
    sys.exit(main())
