#!/usr/bin/env python3
"""No colour is written outside the one palette (payload/workspace/palette.py).

  scripts/check-colours.py                  every file git would commit
  scripts/check-colours.py PATH ...         only these files
  scripts/check-colours.py --summary        one line per file instead of one per finding
  scripts/check-colours.py --list-allowed   the allow-list with its reasons, and every inline marker
  scripts/check-colours.py --pins PATH ...  the `allow` list that pins these files' findings today (to paste)
  scripts/check-colours.py --self-test      the check's own tests

A colour literal is any of:
  hex      #rrggbb or #rrggbbaa anywhere; #rgb in stylesheets only (elsewhere "#123" is an issue number)
  ansi     a terminal colour escape: 38;2;r;g;b / 48;2;… (true colour), 38;5;n (256 colours), ESC[31m and the like
  named    a named or numbered terminal colour in a style: tmux fg=red / bg=colour238, Yazi fg("red"), micro "238"
  css      rgb()/rgba() with numbers, or a named CSS colour after a colour property (color: white)
  rgb      a Python tuple of three numbers 0-255 on a line about colour (WHITE = (228, 228, 228))

Where a literal may stand is listed in manifests/standards-allowlist.toml, table [[colour]] (see --list-allowed):
  palette      the palette itself: anything
  copy         a file that cannot import the palette (tmux, GTK CSS, terminal themes): only colours the palette
               defines, and named terminal colours (the terminal's 16 slots are the palette); verified_by names the
               test that checks each copy means the same as the palette, and must name tests that exist
  docs         documentation quoting a colour: only colours the palette defines, so a doc never shows a stale value
  fixture      a test asserting an exact rendering: only colours the palette defines
  generated    written by a generator (named in `generator`): not scanned; the generator itself is
  third-party  taken from another project (also in manifests/third-party.toml): not scanned
  baseline     known debt, scanned like code: only on the lines pinned in `allow`
  check        this check and its self-test data: not scanned
Any entry may carry `allow`: the exact text of each line whose findings are tolerated for now (a text listed twice
allows two such lines). A finding on any other line fails, and so does a pinned line that no longer has one: one
fixed exception never makes room for a new one, and the list only shrinks. `max` (a count) is no longer read.
A file with no entry is code: no colour literal at all. Take colours from palette.py: import it (Python), or use
its painters pango(), tmux(), ansi(), terminal() and its constants.

One line may carry `allow-colour: <reason>` (in any comment syntax). A marker without a reason does not count.
"""
from __future__ import annotations

import argparse
import ast
import re
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import standards_scan as scan  # noqa: E402

PALETTE_FILE = 'payload/workspace/palette.py'
KINDS = {
    'palette': 'the palette itself: anything',
    'copy': 'cannot import the palette: only palette colours and named terminal slots; verified_by names its test',
    'docs': 'documentation: only palette colours, so no doc shows a stale value',
    'fixture': 'a test asserting an exact rendering: only palette colours',
    'generated': 'written by a generator (generator = its source): not scanned',
    'third-party': "another project's theme (listed in manifests/third-party.toml): not scanned",
    'capture': "a screen saved from another program, its letters and digits masked: that program's colours; not scanned",
    'baseline': 'known debt, scanned like code: only on the lines pinned in `allow`',
    'check': "a standards check and its self-test data: not scanned",
}
MARKER = 'allow-colour'

SLOTS = ('black', 'red', 'green', 'yellow', 'blue', 'magenta', 'cyan', 'white')
SLOT_NAMES = set(SLOTS) | {'bright' + name for name in SLOTS} | {'bright' + 'black'}
NEUTRAL = {'default', 'terminal', 'none', 'reset', 'inherit', 'transparent', 'currentcolor', 'initial', 'unset'}
CSS_NAMES = {'white', 'black', 'red', 'green', 'blue', 'yellow', 'orange', 'purple', 'pink', 'grey', 'gray', 'cyan',
             'magenta', 'silver', 'gold', 'teal', 'navy', 'maroon', 'lime', 'olive', 'aqua', 'fuchsia', 'coral',
             'salmon', 'violet', 'indigo', 'brown', 'beige', 'ivory', 'khaki', 'crimson', 'tomato', 'orchid', 'plum',
             'turquoise', 'lavender', 'tan', 'chocolate', 'darkgrey', 'darkgray', 'lightgrey', 'lightgray', 'dimgray'}

HEX6 = re.compile(r'(?<![\w&/])#([0-9a-fA-F]{8}|[0-9a-fA-F]{6})(?![0-9a-zA-Z_])')
HEX3 = re.compile(r'(?<![\w&/])#([0-9a-fA-F]{3})(?![0-9a-zA-Z_])')
TRUECOLOUR = re.compile(r'(?:38|48);2;(\d{1,3});(\d{1,3});(\d{1,3})|(?:38|48);2;\{')
INDEXED = re.compile(r'(?:38|48);5;(?:\d{1,3}|\{)')
BASIC_SGR = re.compile(r'(?:\\x1b|\\033|\\e|\\u001b|\x1b)\[(?:\d{1,3};)*(?:3[0-7]|9[0-7]|4[0-7]|10[0-7])(?:;\d{1,3})*m')
TPUT = re.compile(r'\btput\s+seta[fb]\b')
TMUX_STYLE = re.compile(r'\b(?:fg|bg|us)=([a-zA-Z]+[0-9]*)\b')
LUA_STYLE = re.compile(r':(?:fg|bg)\(\s*["\']([a-zA-Z]+)["\']\s*\)')
PANGO_NAMED = re.compile(r'\b(?:foreground|background|fgcolor|bgcolor|color)=\\?["\']([a-zA-Z]+)\\?["\']')
MICRO_LINK = re.compile(r'^\s*color-link\s+\S+\s+"([^"]*)"')
CSS_FUNC = re.compile(r'\brgba?\(\s*\d{1,3}\s*,\s*\d{1,3}\s*,\s*\d{1,3}')
CSS_NAMED = re.compile(r'\b(?:color|background(?:-color)?|border(?:-[a-z]+)?-color|border|outline|fill|stroke|'
                       r'caret-color|box-shadow|text-shadow)\s*:\s*([^;{}]*)')
RGB_TUPLE = re.compile(r'\((\d{1,3}),\s*(\d{1,3}),\s*(\d{1,3})\)')
COLOURISH = re.compile(r'(?i)colou?r|rgb|hex|tone|white|grey|gray|blue|amber|dim\b|paint|palette|[A-Z]{3,}\s*=')
STYLESHEET = ('.css', '.scss')


def is_python(name: str, text: str) -> bool:
    return name.endswith('.py') or (Path(name).suffix == '' and text.startswith('#!') and 'python' in text.split('\n', 1)[0])


def palette_values(text: str) -> dict[str, str]:
    """Every colour palette.py defines: value -> the name it has there (for messages)."""
    names: dict[str, str] = {}
    try:
        tree = ast.parse(text)
    except SyntaxError:
        tree = None
    for node in (tree.body if tree else []):
        if isinstance(node, ast.Assign) and len(node.targets) == 1 and isinstance(node.targets[0], ast.Name):
            target = node.targets[0].id
            if isinstance(node.value, ast.Constant) and isinstance(node.value.value, str):
                if re.fullmatch(r'#[0-9a-fA-F]{6}', node.value.value):
                    names.setdefault(node.value.value.lower(), target)
            elif isinstance(node.value, ast.Dict):
                for key, value in zip(node.value.keys, node.value.values):
                    if isinstance(value, ast.Constant) and isinstance(value.value, str) \
                            and re.fullmatch(r'#[0-9a-fA-F]{6}', value.value):
                        label = key.value if isinstance(key, ast.Constant) else '?'
                        names.setdefault(value.value.lower(), f'{target}[{label!r}]')
    for match in HEX6.finditer(text):  # Anything else written in the file (comments, expressions) still counts.
        names.setdefault('#' + match[1][:6].lower(), 'palette.py')
    return names


def normalise(value: str) -> str:
    value = value.lower().lstrip('#')
    if len(value) == 3:
        value = ''.join(ch * 2 for ch in value)
    return '#' + value[:6]


def literals(name: str, text: str) -> list[tuple[int, str, str, str | None]]:
    """Every colour literal: (line, kind, literal, value) where value is '#rrggbb', 'slot' for a named terminal slot,
    or None when it can never be a palette colour (a 256-colour index, an escape built from variables)."""
    found = []
    python = is_python(name, text)
    stylesheet = name.endswith(STYLESHEET)
    micro = name.endswith('.micro')
    for number, line in enumerate(text.splitlines(), 1):
        for match in HEX6.finditer(line):
            found.append((number, 'hex', match[0], normalise(match[1])))
        if stylesheet:
            for match in HEX3.finditer(line):
                found.append((number, 'hex', match[0], normalise(match[1])))
        for match in TRUECOLOUR.finditer(line):
            if not match[1]:  # Built from variables: a painter of its own (or a test rebuilding the palette's).
                found.append((number, 'ansi', match[0], 'builder'))
                continue
            numbers = [int(x) for x in match.groups()]
            found.append((number, 'ansi', match[0], '#%02x%02x%02x' % tuple(numbers) if max(numbers) <= 255 else None))
        for match in INDEXED.finditer(line):
            found.append((number, 'ansi', match[0], None))
        for match in BASIC_SGR.finditer(line):
            found.append((number, 'ansi', match[0], None))
        for match in TPUT.finditer(line):
            found.append((number, 'ansi', match[0], None))
        for match in TMUX_STYLE.finditer(line):
            word = match[1].lower()
            if word in NEUTRAL or word.startswith('#'):
                continue
            found.append((number, 'named', match[0], 'slot' if word in SLOT_NAMES else None))
        for match in LUA_STYLE.finditer(line):
            word = match[1].lower()
            if word not in NEUTRAL:
                found.append((number, 'named', match[0], 'slot' if word in SLOT_NAMES else None))
        for match in PANGO_NAMED.finditer(line):  # <span foreground="red">, an SVG fill name is caught as css below.
            word = match[1].lower()
            if word in CSS_NAMES:
                found.append((number, 'named', match[0], None))
        if micro:
            link = MICRO_LINK.match(line)
            if link:
                for word in re.split(r'[\s,]+', link[1]):
                    if word.isdigit():
                        found.append((number, 'named', word, None))
                    elif word in SLOT_NAMES:
                        found.append((number, 'named', word, 'slot'))
        if stylesheet:
            for match in CSS_FUNC.finditer(line):
                numbers = [int(x) for x in re.findall(r'\d{1,3}', match[0])[:3]]
                found.append((number, 'css', match[0] + '…', '#%02x%02x%02x' % tuple(numbers)
                              if max(numbers) <= 255 else None))
            for match in CSS_NAMED.finditer(line):
                for word in re.findall(r'[a-zA-Z]+', match[1]):
                    if word.lower() in CSS_NAMES:
                        found.append((number, 'css', word, None))
        if python and COLOURISH.search(line):
            for match in RGB_TUPLE.finditer(line):
                numbers = [int(x) for x in match.groups()]
                if max(numbers) <= 255 and max(numbers) >= 16:
                    found.append((number, 'rgb', match[0], '#%02x%02x%02x' % tuple(numbers)))
    return found


def check_file(name: str, text: str, entry, palette: dict[str, str], pinned=False):
    """(findings, notes, markers) for one file under its allow-list entry (None: code). pinned: leave out the entry's
    `allow`, so every finding shows (for --pins)."""
    kind = entry.kind if entry else 'code'
    if kind in ('palette', 'generated', 'third-party', 'capture', 'check'):
        return [], [], []
    lines = text.splitlines()
    problems, markers = [], []
    seen_marker_lines = set()
    for number, what, literal, value in literals(name, text):
        line = lines[number - 1] if number - 1 < len(lines) else ''
        present, reason = scan.marker(line, MARKER)
        if present and number not in seen_marker_lines:
            markers.append((name, number, reason))
            seen_marker_lines.add(number)
        if present and reason:
            continue
        if kind in ('copy', 'docs', 'fixture'):
            if value == 'slot' and kind != 'fixture':
                continue
            if value == 'builder' and kind == 'fixture':
                continue  # A test rebuilding the escape from palette constants checks the palette's own output.
            if value in palette:
                continue
            if value == 'builder':
                message = 'builds its own colour escape: paint with palette.ansi()/terminal() instead'
            elif value and value != 'slot':
                message = 'not a colour the palette defines: add it to palette.py with its meaning first, then copy it here'
            else:
                message = 'cannot be a palette colour (a 256-colour index or a variable): use a palette value'
        elif value == 'builder':
            message = 'builds its own colour escape (a second painter): paint with palette.ansi()/terminal() instead'
        else:
            known = f' (the palette has it as {palette[value]})' if value in palette else ''
            message = ('a colour written outside the palette' + known + ': take it from palette.py (import it, or use '
                       'pango()/tmux()/ansi()/terminal())')
        problems.append(scan.Finding(name, number, what, literal, message))
    notes = []
    if not pinned:
        problems = scan.apply_pins(name, lines, problems, entry)
    if entry and entry.kind == 'copy' and not entry.extra.get('verified_by'):
        notes.append(f'{name}: a copy with no verified_by test: nothing checks that its colours mean the same')
    return problems, notes, markers


def missing_tests(repo: Path, verified_by: str) -> list[str]:
    """The tests a copy's verified_by names that do not exist. It reads 'tests/x.py Class.test_a, Class.test_b (note);
    tests/y.py': each part a test file, then the Class.test names in it (none: the file itself is the evidence)."""
    missing = []
    for part in re.sub(r'\([^)]*\)', '', verified_by).split(';'):   # Notes in brackets are words, not tests.
        found = re.search(r'\S+\.py\b', part)
        if not found:
            missing.append(f'{part.strip()!r} names no test file')
            continue
        source = scan.read_text(repo / found[0])
        if source is None:
            missing.append(f'{found[0]} does not exist')
            continue
        for cls, test in re.findall(r'\b([A-Z]\w*)\.(test_\w+)', part):
            body = re.search(rf'^class {cls}\b.*?(?=^class |\Z)', source, re.M | re.S)
            if not body or not re.search(rf'^\s+def {test}\(', body[0], re.M):
                missing.append(f'{found[0]} has no {cls}.{test}')
    return missing


def run(repo: Path, names: list[str], allowlist: Path, pinned=False):
    """pinned=False: the allow-list's pinned lines are allowed; True: every finding, as --pins shows them."""
    entries, failures = scan.load_allowlist(allowlist, 'colour', KINDS)
    palette_text = scan.read_text(repo / PALETTE_FILE) or ''
    palette = palette_values(palette_text)
    findings, notes, markers = [], [], []
    if not palette:
        failures.append(f'{PALETTE_FILE} not found or holds no colours')
    for entry in entries:
        failures += [problem for problem in [scan.pin_problems(entry)] if problem]
        if entry.kind == 'copy' and entry.extra.get('verified_by'):
            failures += [f'{entry.path}: verified_by: {problem}' for problem in missing_tests(repo, entry.extra['verified_by'])]
    for name in names:
        path = Path(name) if Path(name).is_absolute() else repo / name
        text = scan.read_text(path)
        if text is None:
            continue
        found, file_notes, file_markers = check_file(name, text, scan.entry_for(entries, name), palette, pinned)
        findings += found
        notes += file_notes
        markers += file_markers
    return findings, notes, markers, entries, palette, failures


def self_test() -> int:
    palette_src = "TIME = '#89b4fa'\nROLES = {'you': '#ff91c8'}\nEDGE = '#2f2f2f'\n"
    palette = palette_values(palette_src)
    cases = 0

    def expect(name, text, kind, count, extra=None):
        nonlocal cases
        entry = scan.Entry(name, kind, 'test', extra or {}) if kind else None
        found, _, _ = check_file(name, text, entry, palette)
        assert len(found) == count, (name, text, kind, [str(f) for f in found])
        cases += 1

    assert palette == {'#89b4fa': 'TIME', '#ff91c8': "ROLES['you']", '#2f2f2f': 'EDGE'}, palette
    expect('a.py', "X = '#89b4fa'\n", None, 1)                              # Code: even a palette value counts.
    expect('a.py', "x = 'request #123 and #41'\n", None, 0)               # Issue numbers are not colours.
    expect('a.py', "x = '#add'\n", None, 0)                               # Three-digit hex only in stylesheets.
    expect('a.css', 'a { color: #fff; }\n', None, 1)
    expect('a.css', 'a { color: #89b4fa; }\n', 'copy', 0)                 # A copy may hold a palette value...
    expect('a.css', 'a { color: #123456; }\n', 'copy', 1)                 # ...but not another one.
    expect('a.css', 'a { color: rgba(0, 0, 0, 0.6); }\n', 'copy', 1)
    expect('a.css', 'a { color: white; }\n', None, 1)
    expect('a.css', 'a { color: inherit; border: 1px solid #2f2f2f; }\n', 'copy', 0)
    expect('a.py', "s = f'\\x1b[38;2;{r};{g};{b}m'\n", None, 1)           # A painter outside the palette.
    expect('t.py', "self.assertIn(f'38;2;{r};{g};{b}m', line)\n", 'fixture', 0)  # A test rebuilding the palette's.
    expect('a.py', "s = '\\x1b[38;2;137;180;250m'\n", 'copy', 0)           # The palette's blue, as an escape.
    expect('a.py', "s = '\\x1b[0m\\x1b[1m'\n", None, 0)                    # Reset and bold are not colours.
    expect('a.py', "s = '\\x1b[31mred\\x1b[0m'\n", None, 1)
    expect('a.conf', "set -g status-style 'fg=brightblack,bg=default'\n", None, 1)
    expect('a.conf', "set -g status-style 'fg=brightblack,bg=default'\n", 'copy', 0)  # A slot is the palette.
    expect('a.conf', "set -g status-style 'fg=colour238'\n", 'copy', 1)  # A 256-colour index is not.
    expect('a.lua', 'ui.Style():fg("red")\n', None, 1)
    expect('a.py', "m = '<span foreground=\"red\">x</span>'\n", None, 1)  # A Pango colour by name.
    expect('a.py', "m = '<span foreground=\"' + palette.TIME + '\">x</span>'\n", None, 0)
    expect('a.py', 'WHITE = (228, 228, 228)\n', None, 1)
    expect('a.py', 'if sys.version_info < (3, 11, 0): pass\n', None, 0)  # A version is not a colour.
    expect('a.md', 'Time is blue `#89b4fa`, old rose `#ff00ff`.\n', 'docs', 1)
    expect('a.py', "X = '#89b4fa'  # allow-colour: fallback when the palette is missing\n", None, 0)
    expect('a.py', "X = '#89b4fa'  # allow-colour:\n", None, 1)            # A marker needs a reason.
    pins = {'allow': ["A = '#111111'", "B = '#222222'"]}
    expect('a.py', "A = '#111111'\nB = '#222222'\n", 'baseline', 0, pins)                 # Each pinned line.
    expect('a.py', "A = '#111111'\nB = '#222222'\nC = '#333333'\n", 'baseline', 1, pins)  # A new line fails...
    expect('a.py', "A = '#111111'\nC = '#333333'\n", 'baseline', 2, pins)                # ...also when one went (C; B's pin).
    expect('a.py', "A = '#111111'\nA = '#111111'\n", 'baseline', 1, {'allow': ["A = '#111111'"]})  # A copy of a pin.
    expect('a.py', "A = '#111111'\nA = '#111111'\n", 'baseline', 0, {'allow': ["A = '#111111'"] * 2})
    expect('a.py', "    A = '#111111'  \n", 'baseline', 0, {'allow': ["A = '#111111'"]})  # Spaces at the ends.
    expect('a.py', "A = '#111111' \n", 'baseline', 2, {'allow': ["A = '#11111'"]})        # Exact text only; a stale pin.
    expect('a.css', 'a { color: #123456; }\n', 'copy', 0, {'allow': ['a { color: #123456; }']})
    expect('a.svg', '<rect fill="#123456"/>\n', 'generated', 0)
    assert 'allow' in scan.pin_problems(scan.Entry('a.py', 'baseline', 'test', {'max': 2})), 'max is refused'
    cases += 1
    with tempfile.TemporaryDirectory() as folder:
        toml = Path(folder) / 'allow.toml'
        toml.write_text('[[colour]]\npath = "x"\nkind = "copy"\n')
        _, problems = scan.load_allowlist(toml, 'colour', KINDS)
        assert problems and 'reason' in problems[0], problems
        tests = Path(folder) / 'tests'
        tests.mkdir()
        (tests / 't.py').write_text('class A:\n    def test_a(self):\n        pass\n\n\nclass B:\n    def test_b(self):\n'
                                    '        pass\n')
        assert missing_tests(Path(folder), 'tests/t.py A.test_a, B.test_b (two); tests/t.py') == []
        assert len(missing_tests(Path(folder), 'tests/t.py A.test_b, C.test_a; tests/none.py; review')) == 4
        cases += 3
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
    findings, notes, markers, entries, palette, failures = run(repo, names, allowlist)
    if not args.paths:
        failures += scan.stale_entries(entries, names)
    if args.list_allowed:
        print(f'The palette ({PALETTE_FILE}) defines {len(palette)} colours.\n')
        scan.list_allowed(entries, KINDS, markers, names)
        return 0
    return scan.report(findings, notes, len(names), 'colour literals outside the palette', failures, args.summary)


if __name__ == '__main__':
    sys.exit(main())
