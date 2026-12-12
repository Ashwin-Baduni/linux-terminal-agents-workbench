"""What check-colours.py and check-clock.py share: which files to scan, the allow-list, inline markers and the report.

The allow-list is manifests/standards-allowlist.toml. Each check reads its own table ([[colour]] or [[clock]]); every
entry names a path (a glob), a kind and a reason, so `--list-allowed` can show why each exception exists. An entry that
matches no file is itself a problem: exceptions must not outlive the file they were made for. Known debt is pinned to
its lines (`allow`, the exact text of each line), never counted: a count lets one fixed finding make room for a new one.

A single line may carry an inline marker instead, for example `allow-colour: the README quotes the old value`. The
marker needs a reason after the colon; `--list-allowed` lists every marker found, so none hides.

Standard library only (Python 3.11+), like the rest of scripts/.
"""
from __future__ import annotations

import dataclasses
import fnmatch
import re
import subprocess
import sys
import tomllib
from pathlib import Path

ALLOWLIST = 'manifests/standards-allowlist.toml'
# Never scanned by any standards check: upstream code and licence texts are listed in manifests/third-party.toml.
NEVER = ('vendor/*', 'licenses/*', '.scratch/*', '.git/*')
MAX_BYTES = 2_000_000


@dataclasses.dataclass
class Finding:
    path: str
    line: int
    kind: str       # what was found, e.g. 'hex', 'ansi', 'twelve-hour directive'
    literal: str    # the text that matched
    message: str    # what to do about it

    def __str__(self):
        return f'{self.path}:{self.line}: {self.kind}: {self.literal!r}: {self.message}'


@dataclasses.dataclass
class Entry:
    path: str
    kind: str
    reason: str
    extra: dict

    def matches(self, name):
        return fnmatch.fnmatchcase(name, self.path)


def committable(repo: Path) -> list[str]:
    """The files the next commit would contain: tracked plus new files git does not ignore (as check-public.py)."""
    listing = subprocess.run(['git', '-C', str(repo), 'ls-files', '-z', '--cached', '--others', '--exclude-standard'],
                             capture_output=True, text=True, check=True).stdout
    return sorted(name for name in listing.split('\0')
                  if name and (repo / name).is_file() and not (repo / name).is_symlink()
                  and not any(fnmatch.fnmatchcase(name, pattern) for pattern in NEVER))


def read_text(path: Path) -> str | None:
    """The file's text, or None for a binary or oversized file."""
    try:
        data = path.read_bytes()
    except OSError:
        return None
    if len(data) > MAX_BYTES or b'\0' in data[:8192]:
        return None
    return data.decode('utf-8', errors='replace')


def load_allowlist(path: Path, table: str, kinds: dict[str, str]) -> tuple[list[Entry], list[str]]:
    """(entries, problems) for one table of the allow-list. kinds: the kinds this check accepts -> what each means."""
    if not path.exists():
        return [], []
    try:
        data = tomllib.loads(path.read_text())
    except tomllib.TOMLDecodeError as error:
        return [], [f'{path}: not valid TOML: {error}']
    entries, problems = [], []
    for number, item in enumerate(data.get(table, []), 1):
        where = f'{path.name} [[{table}]] #{number}'
        missing = [key for key in ('path', 'kind', 'reason') if not str(item.get(key, '')).strip()]
        if missing:
            problems.append(f'{where}: needs {", ".join(missing)}')
            continue
        if item['kind'] not in kinds:
            problems.append(f'{where}: kind {item["kind"]!r} is not one of {", ".join(kinds)}')
            continue
        extra = {key: value for key, value in item.items() if key not in ('path', 'kind', 'reason')}
        entries.append(Entry(item['path'], item['kind'], item['reason'].strip(), extra))
    return entries, problems


PIN_HELP = 'pin each line with `allow` (its exact text; --pins prints them)'


def pin_problems(entry: Entry | None) -> str | None:
    """What is wrong with an entry's exceptions: `max` (a count) is no longer read, and `allow` must be a list of lines."""
    if entry is None:
        return None
    if 'max' in entry.extra:
        return f'{entry.path}: max counts findings, so a fixed one makes room for a new one; {PIN_HELP}'
    allow = entry.extra.get('allow', [])
    if not isinstance(allow, list) or not all(isinstance(text, str) and text.strip() for text in allow):
        return f'{entry.path}: allow is a list of line texts'
    return None


def apply_pins(name: str, lines: list[str], problems: list[Finding], entry: Entry | None) -> list[Finding]:
    """The findings left once the entry's pinned lines are allowed. `allow` lists the exact text of each line (spaces
    at either end ignored) whose findings are tolerated; a text listed twice allows two such lines. A finding on any
    other line stays, a third copy of a line pinned twice included. A pin with no finding on its line any more is
    itself a finding, so an exception never outlives its line and one fixed line never makes room for a new one."""
    pins: dict[str, int] = {}
    for text in (entry.extra.get('allow', []) if entry else []):
        pins[text.strip()] = pins.get(text.strip(), 0) + 1
    if not pins:
        return problems
    used = set()
    for number in sorted({finding.line for finding in problems}):
        text = lines[number - 1].strip() if 0 < number <= len(lines) else ''
        if pins.get(text, 0) > 0:
            pins[text] -= 1
            used.add(number)
    kept = [finding for finding in problems if finding.line not in used]
    for text, left in pins.items():
        kept += [Finding(name, 0, 'pin', text, 'allowed in the allow-list, but no such line has a finding any more: '
                         'remove it from allow')] * left
    return kept


def pins_for(problems: list[Finding], lines: list[str]) -> str:
    """The `allow` list that pins these findings' lines, as TOML (for --pins): one entry per line, in file order."""
    import json
    numbers = sorted({finding.line for finding in problems if finding.line > 0})
    return 'allow = [\n' + ''.join(f'  {json.dumps(lines[n - 1].strip(), ensure_ascii=False)},\n' for n in numbers) + ']'


def print_pins(names: list[str], findings, repo: Path) -> int:
    """--pins: for each file named, the `allow` list that pins every finding it has today, to paste into its entry
    after review. findings() returns every finding with no pin applied."""
    if not names:
        print('--pins needs the files to pin, by path')
        return 2
    found = findings()
    for name in names:
        mine = [finding for finding in found if finding.path == name]
        lines = (read_text(Path(name) if Path(name).is_absolute() else repo / name) or '').splitlines()
        print(f'# {name}: {len(mine)} finding(s)\n' + pins_for(mine, lines) + '\n')
    return 0


def entry_for(entries: list[Entry], name: str) -> Entry | None:
    """The first entry whose path matches; order in the file decides, so put specific paths before globs."""
    return next((entry for entry in entries if entry.matches(name)), None)


def marker(line: str, word: str) -> tuple[bool, str]:
    """(present, reason) for an inline marker such as 'allow-colour: reason' on this line."""
    found = re.search(re.escape(word) + r':?\s*(.*)', line)
    if not found:
        return False, ''
    reason = re.sub(r'(\*/|-->|\s)+$', '', found[1]).strip()
    return True, reason


def stale_entries(entries: list[Entry], names: list[str]) -> list[str]:
    return [f'allow-list entry {entry.path!r} ({entry.kind}) matches no file: remove it'
            for entry in entries if not any(entry.matches(name) for name in names)]


def list_allowed(entries: list[Entry], kinds: dict[str, str], markers: list[tuple[str, int, str]], names: list[str]):
    print('Kinds:')
    for kind, meaning in kinds.items():
        print(f'  {kind:<12} {meaning}')
    print('\nAllow-list entries (first match wins):')
    for entry in entries:
        count = sum(entry.matches(name) for name in names)
        details = ''.join(f'\n      {key}: {value}' for key, value in entry.extra.items())
        print(f'  {entry.kind:<12} {entry.path}  ({count} file{"s" if count != 1 else ""})\n      reason: {entry.reason}'
              + details)
    print(f'\nInline markers ({len(markers)}):')
    for path, number, reason in markers:
        print(f'  {path}:{number}: {reason or "(NO REASON GIVEN: this marker does not count)"}')


def report(findings: list[Finding], notes: list[str], scanned: int, what: str, failures: list[str] = (),
           summary: bool = False) -> int:
    """Print findings (or one line per file with summary), failures (allow-list problems, stale entries) and notes;
    1 when anything failed."""
    if summary:
        summarise(findings)
    for finding in [] if summary else findings:
        print(finding)
    for failure in failures:
        print('allow-list:', failure)
    for note in notes:
        print('note:', note)
    total = len(findings) + len(failures)
    print(f'{scanned} files checked for {what}: ' + (f'{total} problem(s)' if total else 'clean'))
    return 1 if total else 0


def main_args(parser):
    parser.add_argument('paths', nargs='*', help='files to check (default: every file git would commit)')
    parser.add_argument('--list-allowed', action='store_true', help='show the allow-list and every inline marker')
    parser.add_argument('--self-test', action='store_true', help="run the check's own tests and exit")
    parser.add_argument('--repo', type=Path, default=Path(__file__).resolve().parent.parent,
                        help='the checkout to check (default: this one)')
    parser.add_argument('--allowlist', type=Path, default=None,
                        help=f'the allow-list (default: REPO/{ALLOWLIST})')
    parser.add_argument('--summary', action='store_true', help='one line per file: how many findings of each kind')
    parser.add_argument('--pins', action='store_true',
                        help="print the `allow` list that pins the named files' findings today, to paste after review")
    return parser


def targets(args) -> list[str]:
    repo = args.repo.resolve()
    if not args.paths:
        return committable(repo)
    names = []
    for given in args.paths:
        # A relative path names a file in the checkout (as `git` paths do), wherever the check is started from.
        path = (repo / given).resolve() if not Path(given).is_absolute() and (repo / given).exists() \
            else Path(given).resolve()
        try:
            names.append(str(path.relative_to(repo)))
        except ValueError:
            names.append(str(path))  # Outside the checkout (drafts): checked as given, no allow-list path matches.
    return names


def summarise(findings: list[Finding]):
    by_file: dict[str, dict[str, int]] = {}
    for finding in findings:
        by_file.setdefault(finding.path, {}).setdefault(finding.kind, 0)
        by_file[finding.path][finding.kind] += 1
    for path, kinds in sorted(by_file.items(), key=lambda item: -sum(item[1].values())):
        print(f'{sum(kinds.values()):5}  {path}  ' + ', '.join(f'{kind} {count}' for kind, count in sorted(kinds.items())))


if __name__ == '__main__':
    sys.exit('This module is used by scripts/check-colours.py and scripts/check-clock.py.')
