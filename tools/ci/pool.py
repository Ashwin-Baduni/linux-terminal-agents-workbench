"""The runner's pool (tests/run.py; decision: a-pool-of-test-runners): what the parent needs to run units side by side
and to trust what they report. Standard library only.

A unit is one script, or one part of a script that is split, run by a child runner of its own. The parent makes the
unit's marker and scratch root before it starts the child, and puts the marker in the child's own environment, so the
child and everything it or its suites start carry it from their first instruction; the child's own process group is its
pid. The child writes each suite's process group, with its leader's start time, to the unit's Registry as soon as the
start returns, and retires it after that suite's cleanup. find() is what the parent ends for a unit: the members of the
groups still registered, whatever carries the marker, and the whole group of a marked group leader. Linux does not hand
out a group's number again while a process of that group lives, so a group whose leader is gone is still the unit's own
while members are left; a number whose leader is now another process (another start time) was reused and is never
signalled. What left its group and shed its marker is out of reach, as in a serial run. A private unit runs under a
process list of its own (bubblewrap): its registry holds that list's numbers, which mean nothing outside it, so the
parent goes by the marker and the unit's own group, and the kernel ends what is left when the unit's runner exits.
"""
import collections
from collections import Counter
import contextlib
from dataclasses import dataclass
import json
import os
from pathlib import Path
import re
import select
import subprocess
import sys
import time

import reaper

# The outcomes a record lists, and the count field each one must match.
COUNTED = {'passed': 'passed', 'failed': 'failed', 'error': 'errors'}
LISTED = {'failed as expected': 'expected_failures', 'passed unexpectedly': 'unexpected_successes',
          'skipped': 'skipped'}
FIELDS = ('found', 'started', 'executed', 'passed', 'failed', 'errors', 'skipped', 'expected_failures',
          'unexpected_successes', 'begun', 'tests')
HOLDER = re.compile(r'(setUpClass|setUpModule) \((?:__main__\.)?([^)]*)\)$')   # a class's or module's own outcome
# A process list of the unit's own: what a script that looks at other processes gets.
PRIVATE = ['bwrap', '--dev-bind', '/', '/', '--unshare-pid', '--proc', '/proc', '--die-with-parent', '--']


class Interrupted(BaseException):
    """SIGTERM, SIGINT or SIGHUP reached the runner. Not an Exception, so nothing in the runner can swallow it before
    the cleanup has ended what the run started."""

    def __init__(self, signum):
        super().__init__(signum)
        self.signum = signum


class Registry:
    """A unit's live process groups: lines '+ <pgid> <start ticks>' and '- <pgid>', appended by the child runner, read
    by the parent. Kept outside the unit's scratch root, so it outlives the child."""

    def __init__(self, path):
        self.path = Path(path)

    def register(self, pgid, started):
        with open(self.path, 'a') as file:
            file.write(f'+ {pgid} {started}\n')

    def retire(self, pgid):
        with open(self.path, 'a') as file:
            file.write(f'- {pgid}\n')

    def live(self):
        """{pgid: start ticks} of the groups registered and not retired; {} for no file; None when it cannot be read or
        holds a line that is neither, for then what it should have named is unknown."""
        groups = {}
        try:
            lines = self.path.read_text().splitlines()
        except FileNotFoundError:
            return {}
        except (OSError, ValueError):
            return None
        for line in lines:
            parts = line.split()
            if len(parts) == 3 and parts[0] == '+' and parts[1].isdigit() and parts[2].isdigit():
                groups[int(parts[1])] = int(parts[2])
            elif len(parts) == 2 and parts[0] == '-' and parts[1].isdigit():
                groups.pop(int(parts[1]), None)
            else:
                return None
        return groups


def find(marker, groups):
    """(processes, process groups) of a unit: the members of its live groups, what carries its marker, and the whole
    group of a marked process that leads its own group (a suite whose helper stayed in the group and shed the marker).
    groups: {pgid: its leader's start time}."""
    marked = reaper.marked(marker)
    pgids = reaper.ours(groups) | {proc.pgid for proc in marked if proc.pid == proc.pgid}
    return reaper.unique(reaper.members(pgids), marked), pgids


def clean(marker, groups, hurry=lambda: False, rounds=3):
    """End what a unit left: (ended [reaper.Ended], still running [reaper.Proc]). Several rounds, because ending one
    process can start another; what is still there after them makes the unit's cleanup uncertain."""
    ended = []
    for _ in range(rounds):
        found, pgids = find(marker, groups)
        if not found:
            return ended, []
        ended += reaper.end(found, pgids, hurry=hurry)
    return ended, [proc for proc in find(marker, groups)[0] if reaper.still(proc)]


@dataclass
class Unit:
    """One unit: what it runs, what the parent made for it before the child started, and how the child ended."""
    label: str                      # what its output lines and report entry carry, 'test_x' or 'test_x 2/8'
    suite: str
    script: str
    tests: list | None = None       # the tests it is given; None: the whole script
    phase: str = 'pool'             # 'pool', or 'alone' for what runs after the pool, one at a time
    reason: str = ''                # why it runs alone
    private: bool = False           # under a process list of its own
    marker: str = ''
    registry: Registry | None = None
    report: Path | None = None
    spec: Path | None = None        # what the child is told
    root: Path | None = None        # its scratch root
    process: subprocess.Popen | None = None
    leader: int = 0                 # the child's start time: its group's identity
    started: float = 0.0            # on the clock parent and children share (time.time())
    ended: float = 0.0
    exited: float | None = None     # time.monotonic() when the child was found gone
    closed: bool = False            # its output reached its end
    partial: bytes = b''
    exit: int | None = None


def clean_unit(unit, hurry=lambda: False):
    """End what a unit left running (its registered groups, its child's own group, what carries its marker) and say so;
    returns (problems, uncertain)."""
    problems, uncertain = [], False
    groups = {} if unit.private or unit.registry is None else unit.registry.live()
    if groups is None:
        problems.append(f'unit {unit.label}: its registry of process groups could not be read')
        groups, uncertain = {}, True
    if unit.process is not None:
        groups = {**groups, unit.process.pid: unit.leader}
    ended, left = clean(unit.marker, groups, hurry=hurry)
    problems += [f'unit {unit.label}: left running: {reaper.shown(e.proc)}' + (' (needed KILL)' if e.how == 'KILL' else '')
                 for e in ended]
    problems += [f'unit {unit.label}: still running after its cleanup: {reaper.shown(proc)}' for proc in left]
    for problem in problems:
        print('SAFETY: ' + problem, flush=True)
    return problems, uncertain or bool(left)


def signal_unit(unit, signum):
    """Tell a unit's runner to stop, so that it ends what it started. A private unit's runner sits under the sandbox,
    which would die without telling it, so the runner itself is found by its marker and told."""
    if unit.process is None or unit.process.poll() is not None:
        return
    pids = [unit.process.pid]
    if unit.private:
        pids = [proc.pid for proc in reaper.marked(unit.marker)
                if proc.command.startswith(sys.executable) and str(unit.spec) in proc.command] or pids
    for pid in pids:
        with contextlib.suppress(OSError):
            os.kill(pid, signum)


def say_lines(unit, chunk, end=False):
    """Pass on a unit's output, whole lines only, each with the unit's label."""
    *lines, unit.partial = (unit.partial + chunk).split(b'\n')
    if end and unit.partial:
        lines, unit.partial = [*lines, unit.partial], b''
    for line in lines:
        print(f'[{unit.label}] {line.decode("utf-8", errors="replace")}', flush=True)


def drain(units, wait=0.2):
    """Read what the units have printed, waiting up to wait seconds for the first of it."""
    pipes = {unit.process.stdout.fileno(): unit for unit in units if unit.process is not None and not unit.closed}
    if not pipes:
        time.sleep(wait)
        return
    for fd in select.select(list(pipes), [], [], wait)[0]:
        unit = pipes[fd]
        chunk = os.read(fd, 65536)
        if not chunk:
            unit.closed = True
        say_lines(unit, chunk, end=not chunk)


def settle(unit, running, hurry=lambda: False, seconds=2.0):
    """A unit that has ended: end what it left, then read its output to the end. (problems, uncertain): an output that
    something still holds open after the cleanup belongs to a process the cleanup could not find."""
    def draining():
        drain(running, 0)
        return hurry()
    problems, uncertain = clean_unit(unit, hurry=draining)
    if unit.process is None:
        return problems, uncertain
    deadline = time.monotonic() + seconds
    while not unit.closed and time.monotonic() < deadline:
        drain(running, 0.1)
    if not unit.closed:
        problems.append(f'unit {unit.label}: its output is still held open after its cleanup')
        uncertain = True
    unit.exit = unit.process.wait()
    say_lines(unit, b'', end=True)
    unit.process.stdout.close()
    return problems, uncertain


def run_units(units, slots, start, finish, stop, linger=2.0, limit=120):
    """Run the units, at most slots at a time, in the order given. start(unit) makes its child; finish(unit, running)
    settles and collects it. stop is the runner's note of the signal that ends the run: every running unit is then told,
    its output read while it cleans up and every one finished; no other unit starts. Returns the units never started."""
    queue, running, never = collections.deque(units), [], []
    told = forwarded = False
    deadline = None
    while queue or running:
        try:
            if stop.signum is not None and not told:
                told = True
                never += queue
                queue.clear()
                for unit in running:
                    signal_unit(unit, stop.signum)
                deadline = time.monotonic() + limit
            if stop.again and not forwarded:
                forwarded = True
                for unit in running:
                    signal_unit(unit, stop.signum)
            while queue and len(running) < slots and stop.signum is None:
                unit = queue.popleft()
                running.append(unit)
                start(unit)
            drain(running)
            if deadline and time.monotonic() > deadline:
                for unit in running:
                    if unit.process is not None and unit.process.poll() is None:
                        unit.process.kill()
                deadline = None
            for unit in list(running):
                if unit.process is not None:
                    if unit.exited is None and unit.process.poll() is not None:
                        unit.exited, unit.ended = time.monotonic(), time.time()
                    if unit.exited is None or not (unit.closed or time.monotonic() > unit.exited + linger):
                        continue
                finish(unit, running)
                running.remove(unit)
        except Interrupted:
            continue   # stop.signum says which; the loop tells the units and finishes them
    return never


def pressure():
    """{'cpu': µs, 'memory': µs}: the total time some task waited, from /proc/pressure; a value is None where it cannot
    be read. A diagnostic of how much the units slowed each other, not a proof of isolation."""
    found = {}
    for name in ('cpu', 'memory'):
        try:
            line = next(line for line in Path(f'/proc/pressure/{name}').read_text().splitlines()
                        if line.startswith('some '))
            found[name] = int(dict(item.split('=') for item in line.split()[1:])['total'])
        except (OSError, StopIteration, KeyError, ValueError):
            found[name] = None
    return found


def pressure_change(before, after):
    """The change between two readings, in seconds, 'unknown' where either is missing."""
    return {name: 'unknown' if before.get(name) is None or after.get(name) is None
            else round((after[name] - before[name]) / 1e6, 1) for name in ('cpu', 'memory')}


def load(record):
    """(records, problems) of one counts file: one JSON object per line, each with every field; a missing file, an
    empty one or a line that is no such object is a problem."""
    try:
        lines = Path(record).read_text().splitlines()
    except FileNotFoundError:
        return [], ['no record of its tests reached the runner (a lost record fails the script, whatever it printed)']
    except OSError as error:
        return [], [f'its record could not be read: {error}']
    records, problems = [], []
    for number, line in enumerate(lines, 1):
        try:
            item = json.loads(line)
        except ValueError:
            problems.append(f'line {number} of its record is not JSON')
            continue
        missing = [name for name in FIELDS if not isinstance(item, dict) or name not in item]
        if missing:
            problems.append(f'line {number} of its record lacks {", ".join(missing)}')
            continue
        problems += [f'line {number} of its record: {problem}' for problem in agree(item)]
        records.append(item)
    if not records and not problems:
        problems.append('its record is empty (a lost record fails the script, whatever it printed)')
    return records, problems


def agree(item):
    """Where a record's counts and its list of outcomes disagree."""
    told = Counter(entry.get('outcome') for entry in item['tests'])
    problems = [f'{told[outcome]} {outcome} listed, {item[field]} counted' for outcome, field in COUNTED.items()
                if told[outcome] != item[field]]
    return problems + [f'{told[outcome]} {outcome} listed, {len(item[field])} counted' for outcome, field in LISTED.items()
                       if told[outcome] != len(item[field])]


def unstarted(assigned, records):
    """The assigned tests a class's or module's own skip or error accounts for (they never began)."""
    covered = set()
    for item in records:
        for entry in item['tests']:
            match = HOLDER.match(entry['id']) if entry.get('level') else None
            if not match:
                continue
            kind, name = match.groups()
            covered |= {test for test in assigned
                        if kind == 'setUpModule' or test.rsplit('.', 1)[0].split('.')[-1] == name.split('.')[-1]}
    return covered


def compare_assigned(assigned, records):
    """Problems where the tests a part was given and the tests it began differ, counted with multiplicity: one test
    twice and one missing is two problems, whatever the totals say."""
    begun = Counter(test for item in records for test in item['begun'])
    covered = unstarted(assigned, records)
    wanted = Counter(test for test in assigned if test not in covered or test in begun)
    return [f'{test} was given {wanted[test]} time(s) and began {begun[test]} time(s)'
            for test in sorted(set(wanted) | set(begun)) if wanted[test] != begun[test]]


def outcomes(suites, scripts=None):
    """Counter of (script, test id, outcome, subtest or level, reason of a skip) over a report's suites: the multiset
    two runs are compared by, in any order of completion. scripts: only these."""
    return Counter((suite['script'], entry['id'], entry['outcome'], entry.get('subtest') or entry.get('level') or '',
                    entry.get('reason') or '')
                   for suite in suites if scripts is None or suite['script'] in scripts
                   for entry in suite.get('tests') or [])


def differences(first, second, scripts=None):
    """What one report's suites have that the other's lack, and back: ([(key, count)], [(key, count)])."""
    a, b = outcomes(first, scripts), outcomes(second, scripts)
    return sorted((a - b).items()), sorted((b - a).items())


def troubles(suites, scripts=None):
    """{script: (safety problems, evidence problems)} of the scripts that have any."""
    return {suite['script']: (suite.get('safety') or [], suite.get('evidence') or []) for suite in suites
            if (scripts is None or suite['script'] in scripts) and (suite.get('safety') or suite.get('evidence'))}


def main(argv):
    """python3 tools/ci/pool.py compare FIRST.json SECOND.json [SCRIPT ...]: exit 0 when the two reports give the same
    test ids, outcomes and skip reasons, with multiplicity, for the named scripts (all when none is named), and neither
    has a safety or evidence problem in them."""
    if len(argv) < 3 or argv[0] != 'compare':
        print(main.__doc__)
        return 2
    reports = [json.loads(Path(path).read_text())['suites'] for path in argv[1:3]]
    scripts = set(argv[3:]) or None
    only_first, only_second = differences(*reports, scripts)
    for title, items in (('Only in the first', only_first), ('Only in the second', only_second)):
        for key, number in items:
            print(f'{title}: {number} x {" | ".join(key)}')
    bad = [(which, script, found) for which, report in zip(('first', 'second'), reports)
           for script, found in troubles(report, scripts).items()]
    for which, script, found in bad:
        print(f'In the {which}, {script}: {found}')
    counted = sum(outcomes(reports[0], scripts).values())
    same = not (only_first or only_second or bad)
    print(f'{counted} outcomes compared; {"the same" if same else "they differ"}')
    return 0 if same else 1


if __name__ == '__main__':
    sys.exit(main(sys.argv[1:]))
