#!/usr/bin/env python3
"""Times are shown on the 24-hour clock only (17:35, 13:02:17): no 12-hour format in code, settings or words.

  scripts/check-clock.py                  every file git would commit
  scripts/check-clock.py PATH ...         only these files
  scripts/check-clock.py --list-allowed   the allow-list with its reasons, and every inline marker
  scripts/check-clock.py --pins PATH ...  the `allow` list that pins these files' findings today (to paste)
  scripts/check-clock.py --self-test      the check's own tests

What counts:
  directive   a 12-hour strftime directive (%I %l %p %P %r, also with a flag such as %-I) in a time format: a string
              that holds another time directive, or a line that formats a time (strftime, os.date, date +, format);
              also a piece of a format kept apart and joined later (fmt = '%I', then strftime(fmt + ':%M')): a string
              of nothing but directives and separators holding %I %l %p or %P, in a file that formats a time
              anywhere (not in Lua, where %l and %p are pattern classes)
  locale      a format that follows the locale's clock, which is 12-hour in some locales: %X or %c in a time format,
              JavaScript toLocaleTimeString()/toLocaleString()/Intl.DateTimeFormat without hour12: false or hourCycle h23
  setting     a setting that switches to 12 hours: use_12hr = true, clock-format '12h', hour12: true, hourCycle h11/h12,
              tmux clock-mode-style 12
  words       a time written the 12-hour way: 2 pm, 2:30 PM, 9 a.m., 2 o'clock; a compound length such as 1h05m
              (write "65 minutes" or "1 hour 5 minutes"), or code that builds one ({h}h{m:02d}m)
Lengths in words ("20 minutes", "1.5 hours") and short waits ("40m") are fine.

What it cannot see: a directive built from pieces that are not themselves directives ('%' + 'I'), a format read
from a file or a setting, a lone fragment in a file that never formats a time itself (a module handing it to
another), and a program's own 12-hour output. Rendered output is checked by the tests (test_palette.py
TwentyFourHourClock, the relay strip tests).

Exceptions live in manifests/standards-allowlist.toml, table [[clock]]:
  fixture      a test reproducing another program's output (an agent CLI prints "try again at 3:05 AM"), or
               asserting that a 12-hour form is absent
  explains     a comment or doc that names the 12-hour form in order to forbid it
  input        code that reads a form agents or people may write (PAIR-WAIT 1h 30m) and never shows it
  third-party  another project's file: not scanned
  baseline     known debt: only on the lines pinned in `allow`
  check        this check, its self-test data and the allow-list itself: not scanned
fixture, explains and input need `context`: the text that marks each line they cover, so an exception never covers
a whole file. One line may carry `allow-12-hour: <reason>`. A marker without a reason does not count.
"""
from __future__ import annotations

import argparse
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import standards_scan as scan  # noqa: E402

KINDS = {
    'fixture': "a test reproducing another program's 12-hour output, or asserting a 12-hour form is absent",
    'explains': 'names the 12-hour form to forbid it (limit with context = "text on the line")',
    'input': 'reads a form agents or people may write (PAIR-WAIT 1h 30m); never shown (limit with context)',
    'third-party': "another project's file: not scanned",
    'baseline': 'known debt: only on the lines pinned in `allow`',
    'check': 'a standards check, its self-test data or its allow-list: not scanned',
}
MARKER = 'allow-12-hour'

TWELVE = re.compile(r'%[-_0^#]?[IlpPr](?![a-zA-Z(])')
LOCALE = re.compile(r'%[-_0^#]?[Xc](?![a-zA-Z(])')
OTHER_DIRECTIVE = re.compile(r'%[-_0^#]?[HMSdmyYbBaAejZzTRDFkus](?![a-zA-Z(])')
# A piece of a format kept in a string of its own: nothing but directives and separators ('%I', ' %p', '%l:').
# %r alone is left out: in Python it is the repr directive of %-formatting.
FRAGMENT = re.compile(r'(?:%[-_0^#]?[A-Za-z]|[ :.,/-])+')
TWELVE_PIECE = re.compile(r'%[-_0^#]?[IlpP](?![a-zA-Z(])')
TIME_CALL = re.compile(r'strftime|strptime|os\.date|\bdate\s+["\']?\+|time_format|DateTime|\.format\(\s*["\']%|'
                       r'clock|localtime|gmtime|datetime|format_time|tmux.*#\{t:')
STRING = re.compile(r'"(?:[^"\\\n]|\\.)*"|\'(?:[^\'\\\n]|\\.)*\'')
JS_LOCALE = re.compile(r'\b(?:toLocaleTimeString|toLocaleString|Intl\.DateTimeFormat)\s*\(')
JS_24 = re.compile(r'hour12\s*:\s*false|hourCycle\s*:\s*["\']h2[34]["\']')
SETTINGS = [
    (re.compile(r'\buse_12hr\s*=\s*true\b'), 'starship use_12hr = true'),
    (re.compile(r'clock-format\W{1,6}12h'), "GNOME clock-format '12h'"),
    (re.compile(r'\bhour12\s*:\s*true\b'), 'hour12: true'),
    (re.compile(r'\bhourCycle\s*:\s*["\']h1[12]["\']'), 'hourCycle h11/h12'),
    (re.compile(r'\bclock-mode-style\s+12\b'), 'tmux clock-mode-style 12'),
]
WORDS = [
    (re.compile(r'(?i)(?<![\w:.])(?:[01]?\d|2[0-3])(?::[0-5]\d){0,2}\s?(?:a\.m\.|p\.m\.|am|pm)(?![\w])'), '12-hour time'),
    (re.compile(r"(?i)\b(?:[1-9]|1[0-2]|one|two|three|four|five|six|seven|eight|nine|ten|eleven|twelve)\s+o['’]clock\b"),
     "o'clock"),
    (re.compile(r'(?<![\w#])\d{1,3}h\s?\d{1,2}m(?:\s?\d{1,2}s)?\b'), 'compound length (1h05m)'),
    (re.compile(r'\}h\{[^}]*\}m|%d\s?h\s?%0?2?d\s?m|\{\}h\{:?0?2?d?\}m'), 'builds a compound length (1h05m)'),
    (re.compile(r'\b(?:hours?|hh|tm_hour|getHours\(\)|\.hour)\s*%\s*12\b'), 'turns hours into a 12-hour clock'),
]


def findings_in(name: str, text: str) -> list[tuple[int, str, str, str]]:
    """(line, kind, literal, message) for every 12-hour form in the text."""
    found = []
    # A file that formats a time anywhere: a string holding only a piece of a format there is part of one.
    formats = not name.endswith('.lua') and bool(TIME_CALL.search(text))
    for number, line in enumerate(text.splitlines(), 1):
        call = bool(TIME_CALL.search(line))
        for literal in [m[0] for m in STRING.finditer(line)] or ([line] if call else []):
            others = bool(OTHER_DIRECTIVE.search(literal))
            if not (others or call):
                if formats and FRAGMENT.fullmatch(literal[1:-1]) and TWELVE_PIECE.search(literal):
                    found.append((number, 'directive', TWELVE_PIECE.search(literal)[0],
                                  f'a piece of a 12-hour time format {literal!r}, joined into one elsewhere: use %H:%M'))
                continue
            for match in TWELVE.finditer(literal):
                found.append((number, 'directive', match[0], f'12-hour directive in a time format {literal[:40]!r}: '
                              'use %H:%M or %H:%M:%S'))
            for match in LOCALE.finditer(literal):
                found.append((number, 'locale', match[0], f'{match[0]} follows the locale, which may be 12-hour: write '
                              '%H:%M:%S (and the date parts you need) instead'))
        if JS_LOCALE.search(line) and not JS_24.search(line):
            found.append((number, 'locale', JS_LOCALE.search(line)[0], "the locale's clock: pass {hourCycle: 'h23'} "
                          '(or hour12: false), or format the hours and minutes yourself'))
        for pattern, label in SETTINGS:
            for match in pattern.finditer(line):
                found.append((number, 'setting', match[0], f'{label}: the clock is 24-hour only'))
        for pattern, label in WORDS:
            for match in pattern.finditer(line):
                found.append((number, 'words', match[0], f'{label}: write 17:35, or a length in words'))
    return found


LIMITED = ('fixture', 'explains', 'input')   # kinds that cover only the lines holding their `context`


def contexts_of(entry) -> list[str]:
    context = entry.extra.get('context') if entry else None
    return [context] if isinstance(context, str) else list(context or [])


def check_file(name: str, text: str, entry, pinned=False):
    """(findings, notes, markers) for one file under its allow-list entry (None: code). pinned: leave out the entry's
    `allow`, so every finding shows (for --pins)."""
    kind = entry.kind if entry else 'code'
    if kind in ('third-party', 'check'):
        return [], [], []
    lines = text.splitlines()
    contexts = contexts_of(entry)
    problems, markers, marked = [], [], set()
    for number, what, literal, message in findings_in(name, text):
        line = lines[number - 1]
        present, reason = scan.marker(line, MARKER)
        if present and number not in marked:
            markers.append((name, number, reason))
            marked.add(number)
        if present and reason:
            continue
        if kind in LIMITED and any(text in line for text in contexts):
            continue
        problems.append(scan.Finding(name, number, what, literal, message))
    if not pinned:
        problems = scan.apply_pins(name, lines, problems, entry)
    return problems, [], markers


def run(repo: Path, names: list[str], allowlist: Path, pinned=False):
    entries, failures = scan.load_allowlist(allowlist, 'clock', KINDS)
    for entry in entries:
        failures += [problem for problem in [scan.pin_problems(entry)] if problem]
        if entry.kind in LIMITED and not contexts_of(entry):
            failures.append(f'{entry.path}: a {entry.kind} exception needs `context`, the text that marks each line it '
                            'covers; without it, it would cover the whole file')
    findings, notes, markers = [], [], []
    for name in names:
        path = Path(name) if Path(name).is_absolute() else repo / name
        text = scan.read_text(path)
        if text is None:
            continue
        found, file_notes, file_markers = check_file(name, text, scan.entry_for(entries, name), pinned)
        findings += found
        notes += file_notes
        markers += file_markers
    return findings, notes, markers, entries, failures


def self_test() -> int:
    cases = 0

    def expect(text, count, name='a.py', kind=None, extra=None):
        nonlocal cases
        entry = scan.Entry(name, kind, 'test', extra or {}) if kind else None
        found, _, _ = check_file(name, text, entry)
        assert len(found) == count, (text, kind, [str(f) for f in found])
        cases += 1

    expect("stamp = time.strftime('%H:%M')\n", 0)
    expect("stamp = time.strftime('%I:%M %p')\n", 2)
    expect("stamp = time.strftime('%-I:%M')\n", 1)
    expect("when = time.strftime('%X')\n", 1)                       # Locale clock.
    expect("when = time.strftime('%Y-%m-%d %H:%M')\n", 0)
    expect("local word = s:match('%l+%p')\n", 0, 'a.lua')          # Lua patterns are not time formats.
    expect("local t = os.date('%I:%M')\n", 1, 'a.lua')
    expect('date +%r\n', 1, 'a.sh')
    expect("print('%d files' % n)\n", 0)                            # printf-style, no time.
    expect("const t = d.toLocaleTimeString();\n", 1, 'a.js')
    expect("const t = d.toLocaleTimeString([], {hourCycle: 'h23'});\n", 0, 'a.js')
    expect('use_12hr = true\n', 1, 'a.toml')
    expect('"clock-format", "\'12h\'"\n', 1, 'a.json')
    expect("msg = 'try again at 3:05 AM'\n", 1)
    expect("msg = 'try again at 3:05 AM'\n", 0, 't.py', 'fixture', {'context': 'try again at'})
    expect("msg = 'try again at 3:05 AM'\n", 1, 't.py', 'fixture')        # No context covers no line.
    # A piece of a format kept apart, in a file that formats a time.
    expect("fmt = '%I'\nstamp = time.strftime(fmt + ':%M')\n", 1)
    expect("AMPM = ' %p'\nx = now.strftime('%H:%M' + AMPM)\n", 1)
    expect("HOUR = '%-l:'\nx = now.strftime(HOUR + '%M')\n", 1)
    expect("print('%r' % x)\nstamp = time.strftime('%H:%M')\n", 0)       # %r alone: Python's repr.
    expect("fmt = '%I'\n", 0)                                              # No time formatted here: not told apart.
    expect("local p = '%p'\nlocal t = os.date('%H:%M')\n", 0, 'a.lua')   # Lua pattern classes.
    expect("h = '%' + 'I'\nstamp = time.strftime(h)\n", 0)                # Built from pieces that are not directives.
    # Known debt is pinned to its lines.
    pins = {'allow': ["x = '4 pm'"]}
    expect("x = '4 pm'\n", 0, 'a.py', 'baseline', pins)
    expect("x = '4 pm'\ny = '5 pm'\n", 1, 'a.py', 'baseline', pins)
    expect("y = '5 pm'\n", 2, 'a.py', 'baseline', pins)                   # The new line, and the stale pin.
    expect("msg = 'the meeting is at 2 pm'\n", 1)
    expect("msg = 'call at two o'clock'\n", 1)
    expect("msg = 'waited 1h05m'\n", 1)
    expect("msg = f'{hours}h{minutes:02d}m'\n", 1)
    expect("msg = 'waits 40m, then 20 minutes, then 1.5 hours'\n", 0)
    expect("h = now.tm_hour % 12 or 12\n", 1)                       # A 12-hour clock built by hand.
    expect("const h = d.getHours() % 12;\n", 1, 'a.js')
    expect("msg = 'I am here; npm and AMOLED'\n", 0)                 # Words, not times.
    expect("msg = 'issue #12h3m'\n", 0)
    expect('# en_US prints "01:02 PM"\n', 0, 'a.sh', 'explains', {'context': 'en_US prints'})
    expect('# en_US prints "01:02 PM"\nx = "4 pm"\n', 1, 'a.sh', 'explains', {'context': 'en_US prints'})
    expect("a = 'done 8:40 PM'\nb = 'PAIR-WAIT 1h 30m'\n", 0, 't.py', 'fixture', {'context': ['done 8:40', '1h 30m']})
    expect("msg = '4 pm'  # allow-12-hour: quoting a vendor message\n", 0)
    expect("msg = '4 pm'  # allow-12-hour:\n", 1)
    print(f'self-test: {cases} cases passed')
    return 0


def main():
    parser = scan.main_args(argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter))
    args = parser.parse_args()
    if args.self_test:
        return self_test()
    repo = args.repo.resolve()
    allowlist = args.allowlist or repo / scan.ALLOWLIST
    names = scan.targets(args)
    if args.pins:
        return scan.print_pins(names, lambda: run(repo, names, allowlist, pinned=True)[0], repo)
    findings, notes, markers, entries, failures = run(repo, names, allowlist)
    if not args.paths:
        failures += scan.stale_entries(entries, names)
    if args.list_allowed:
        scan.list_allowed(entries, KINDS, markers, names)
        return 0
    return scan.report(findings, notes, len(names), '12-hour times', failures, args.summary)


if __name__ == '__main__':
    sys.exit(main())
