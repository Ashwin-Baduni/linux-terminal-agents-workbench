"""The release gate's lanes (tests/run.py; decision: release-gate-in-lanes): what the parent runner needs to know about
a lane's processes, the evidence a suite's records must hold, and how two runs compare. Standard library only.

A lane is a child runner that runs a fixed list of whole scripts while other lanes run theirs. The parent makes the
lane's marker and scratch root before it starts the child, and puts the marker in the child's own environment, so the
child and everything it or its suites start carry it from their first instruction; the child's own process group is its
pid. The child writes each suite's or shard's process group to the lane's Registry as soon as the start returns, and
retires it after that suite's cleanup. find() is what the parent ends for a lane: the members of the groups still
registered, whatever carries the marker, and the whole group of a marked group leader. Linux does not hand out a
group's number again while a process of that group lives, so a group still registered is the lane's own; a retired
one is never signalled. What left its group and shed its marker is out of reach, as in a serial run.
"""
from collections import Counter
import json
from pathlib import Path
import re

import reaper

# The outcomes a record lists, and the count field each one must match.
COUNTED = {'passed': 'passed', 'failed': 'failed', 'error': 'errors'}
LISTED = {'failed as expected': 'expected_failures', 'passed unexpectedly': 'unexpected_successes',
          'skipped': 'skipped'}
FIELDS = ('found', 'started', 'executed', 'passed', 'failed', 'errors', 'skipped', 'expected_failures',
          'unexpected_successes', 'begun', 'tests')
HOLDER = re.compile(r'(setUpClass|setUpModule) \((?:__main__\.)?([^)]*)\)$')   # a class's or module's own outcome


class Registry:
    """A lane's live process groups: lines '+ <pgid> <start ticks>' and '- <pgid>', appended by the child runner, read
    by the parent. Kept outside the lane's scratch root, so it outlives the child."""

    def __init__(self, path):
        self.path = Path(path)

    def register(self, pgid, started):
        with open(self.path, 'a') as file:
            file.write(f'+ {pgid} {started}\n')

    def retire(self, pgid):
        with open(self.path, 'a') as file:
            file.write(f'- {pgid}\n')

    def live(self):
        """{pgid: start ticks} of the groups registered and not retired; {} for no file; None when it cannot be read."""
        groups = {}
        try:
            lines = self.path.read_text().splitlines()
        except FileNotFoundError:
            return {}
        except OSError:
            return None
        for line in lines:
            parts = line.split()
            if len(parts) == 3 and parts[0] == '+' and parts[1].isdigit():
                groups[int(parts[1])] = int(parts[2]) if parts[2].isdigit() else 0
            elif len(parts) == 2 and parts[0] == '-' and parts[1].isdigit():
                groups.pop(int(parts[1]), None)
        return groups


def find(marker, groups):
    """(processes, process groups) of a lane: the members of its live groups, what carries its marker, and the whole
    group of a marked process that leads its own group (a suite whose helper stayed in the group and shed the marker)."""
    marked = reaper.marked(marker)
    pgids = set(groups) | {proc.pgid for proc in marked if proc.pid == proc.pgid}
    return reaper.unique(reaper.members(pgids), marked), pgids


def clean(marker, groups, hurry=lambda: False, rounds=3):
    """End what a lane left: (ended [reaper.Ended], still running [reaper.Proc]). Several rounds, because ending one
    process can start another; what is still there after them makes the lane's cleanup uncertain."""
    ended = []
    for _ in range(rounds):
        found, pgids = find(marker, groups)
        if not found:
            return ended, []
        ended += reaper.end(found, pgids, hurry=hurry)
    return ended, [proc for proc in find(marker, groups)[0] if reaper.still(proc)]


def pressure():
    """{'cpu': µs, 'memory': µs}: the total time some task waited, from /proc/pressure; a value is None where it cannot
    be read. A diagnostic of how much the lanes slowed each other, not a proof of isolation."""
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
    """Problems where the tests a shard was given and the tests it began differ, counted with multiplicity: one test
    twice and one missing is two problems, whatever the totals say."""
    begun = Counter(test for item in records for test in item['begun'])
    covered = unstarted(assigned, records)
    wanted = Counter(test for test in assigned if test not in covered or test in begun)
    problems = [f'{test} was given {wanted[test]} time(s) and began {begun[test]} time(s)'
                for test in sorted(set(wanted) | set(begun)) if wanted[test] != begun[test]]
    return problems


def outcomes(suites, scripts=None):
    """Counter of (script, test id, outcome, subtest or level) over a report's suites: the multiset two runs are
    compared by, in any order of completion. scripts: only these."""
    return Counter((suite['script'], entry['id'], entry['outcome'], entry.get('subtest') or entry.get('level') or '')
                   for suite in suites if scripts is None or suite['script'] in scripts
                   for entry in suite.get('tests') or [])


def differences(first, second, scripts=None):
    """What one report's suites have that the other's lack, and back: ([(key, count)], [(key, count)])."""
    a, b = outcomes(first, scripts), outcomes(second, scripts)
    return sorted((a - b).items()), sorted((b - a).items())


def main(argv):
    """python3 tools/ci/lanes.py compare FIRST.json SECOND.json [SCRIPT ...]: exit 0 when the two reports give the same
    test ids and outcomes, with multiplicity, for the named scripts (all when none is named)."""
    if len(argv) < 3 or argv[0] != 'compare':
        print(main.__doc__)
        return 2
    reports = [json.loads(Path(path).read_text())['suites'] for path in argv[1:3]]
    scripts = set(argv[3:]) or None
    only_first, only_second = differences(*reports, scripts)
    for title, items in (('Only in the first', only_first), ('Only in the second', only_second)):
        for key, number in items:
            print(f'{title}: {number} x {" | ".join(key)}')
    counted = sum(outcomes(reports[0], scripts).values())
    print(f'{counted} outcomes compared; {"the same" if not (only_first or only_second) else "they differ"}')
    return 1 if only_first or only_second else 0


if __name__ == '__main__':
    import sys
    sys.exit(main(sys.argv[1:]))
