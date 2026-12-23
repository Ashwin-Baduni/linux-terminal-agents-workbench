#!/usr/bin/env python3
"""Build the views deck: docs/views/index.html (one self-contained story-deck) and docs/views/views.json (each view,
the code that produced it, the inventory of surfaces, and the facts --check compares).

  env -u DISPLAY -u TMUX -u TMUX_PANE WAYLAND_DISPLAY=no-screen python3 docs/views/build.py           # write both
  env -u DISPLAY -u TMUX -u TMUX_PANE WAYLAND_DISPLAY=no-screen python3 docs/views/build.py --arch    # and render the
                                                                    # Archify diagrams again (node, pinned Archify)
  env -u DISPLAY -u TMUX -u TMUX_PANE WAYLAND_DISPLAY=no-screen python3 docs/views/build.py --check   # compare only
  python3 docs/views/build.py --cleanup STATE   # report what an interrupted build left; stops and removes nothing

Every view is made from THIS checkout's code, never drawn by hand:
  - tmux views (pane labels, menus, tab strip, relay strip, relay tabs): this checkout staged into a scratch home with
    tests/support.py (no screen, private tmux folder, traps for power-off, dialogs and the live socket); a private
    tmux server runs the staged workspace.conf with stand-in panes (never a real agent); a second private server
    runs a client of each scene in one of its panes, and `capture-pane -e` of that pane is the whole screen as a
    client draws it, in 24-bit colour. Right-clicks are real mouse bytes, so tmux's own binding runs the menu code.
    The usage and jobs tabs run htop and agent-budget in a bwrap sandbox of a sample machine (FIXTURE): every reading
    and clock they show is a fixture, so nothing of the machine building the page reaches it.
  - dialogs: the Workspace's own dialog (listbox.py) and zenity on a virtual X display of this build's own (Xvfb from
    :100 up), at GDK_SCALE=2, each opened by the real command, photographed, and closed with Escape. A picture of a
    button under the pointer is accepted only when the button shows the palette's rose.
  - relay texts: the golden renderer (tests/relay/legacy_golden/golden_render.py) and a version-3 relay journal
    driven by a synthetic chain; strip lines from the relay's own strip_lines() with a fixed sample clock.
  - relays of version 4, every shape, through the real runtime (deck_v4.py, --inside v4): every text the relay types,
    its strip lines and the folder it leaves, with synthetic replies on a clock that moves only when told.
  - the menu explorer (deck_explorer.py, --inside menu): every step of the right-click menu from six places, each step
    the spec menu.dialogs() gives the Workspace's own dialog (recorded, answered Cancel), each final row what menu.do()
    would do on a stand-in that records changes and makes none; laid out as a clickable replica whose colours come
    from workspace.conf's menu styles and the dialog stylesheet, beside photographs of the real dialogs.
  - live views drawn by the explorer's renderer: each photographed dialog of chapter 4 from the spec it was given
    (LIVE: a recorded menu step or outcome, or one of agent-pair's own dialogs recorded by
    deck_explorer.record_relay_forms()), with a Live / Photo switch; and the rows of the captured menus of chapters 1
    and 3 made live over the capture, each checked against the row menu.py built (or agent-terminal.conf binds) and
    opening the explorer at that row. tests/views/browser_check.py drives every click and key path in headless
    Firefox and Chromium (Playwright, by hand: uvx --with playwright python tests/views/browser_check.py).
  - the relay's Archify diagrams (deck_arch.py): native sources in docs/views/arch, rendered by `--arch` with the
    pinned Archify's finalize (headless), the diagram's own SVG kept in views.json with its source's digest, so an
    ordinary build needs neither node nor a browser.
  - the clipboard list from extension.js (its labels read from the source, its words from its own functions in gjs)
    and stylesheet.css; ~/ai-memory and the installed layout as the installer leaves them in a scratch target home.
  - colours from payload/workspace/palette.py; terminal colours from the Ghostty theme in payload/terminal.
--check checks the page's digest and the digest of every view's input files against views.json, then rebuilds the
fast part (tmux views, relay texts, the version 4 runs, the explorer's record, clipboard words, installed memory; no
display) and compares labels, menu rows, button kinds, colours and texts, and each Archify source with the one its
picture was rendered from: exit 1 on any difference, so the deck cannot drift silently from the code (decision:
views-deck-generated).

It refuses to start with DISPLAY or TMUX set, never uses the tmux sockets 'workspace' or 'default', and stops every
process it started (tmux servers by socket, Xvfb by its recorded identity, then anything still carrying the build's id
or the scratch home's marker). A safety problem found at that cleanup fails the build, and nothing is written. Each
build has an id: its scratch folder, its tmux sockets, its record (views-build.json in the scratch folder, replaced
whole on every change) and the environment of every process it starts carry it. Its helpers (--inside) refuse to run
outside its own stage, and the one that opens a dialog only on the Xvfb the record names (its pid, start time, command
line, cookie file and display lock). --cleanup STATE (the file the first line of output names) is a report for a build
killed before its own cleanup. An invalid record gets its diagnostics and no advice (exit 2). Otherwise each thing the
record names is verified (still running as recorded, carrying the build id, or there), gone, or could not be
inspected; a person is advised to stop verified running processes only, and to remove the scratch folder only when
nothing could not be inspected. It never signals a process or removes a folder, and exits 1 while anything is there or
uncertain. Needs tmux, Xvfb, xdotool, ffmpeg (x11grab), Pillow and GTK 4 for Python; bwrap and htop for the usage and
jobs tabs; gjs for the clipboard view. Takes about two minutes.
"""
import argparse
import base64
import contextlib
import hashlib
import html
import io
import json
import os
from pathlib import Path
import re
import secrets
import shlex
import shutil
import signal
import stat
import subprocess
import sys
import tempfile
import time
import unicodedata
import urllib.parse
import uuid

REPO = Path(__file__).resolve().parents[2]
OUT = REPO / 'docs/views'
for folder in (REPO / 'tests', REPO / 'payload/workspace', Path(__file__).resolve().parent):
    if str(folder) not in sys.path:
        sys.path.insert(0, str(folder))
import support  # noqa: E402  the staged home, its safe environment and the virtual display
import palette  # noqa: E402  the one palette (this checkout's)
import deck_arch  # noqa: E402  the relay's Archify diagrams (docs/views/arch)
import deck_explorer  # noqa: E402  the menu explorer: every step, recorded from the menu code
import deck_v4  # noqa: E402  relays of version 4 through the real runtime

THEME = REPO / 'payload/terminal/ghostty/themes/amoled-black'
CLIPBOARD = REPO / 'payload/clipboard/clipboard-list@linux-terminal-agents-workbench'
SIZE_LIMIT = 1_000_000          # scripts/check-public.py rejects a larger tracked file
SCREEN = (2400, 1600)           # the virtual display: room for a 2x dialog
SAMPLE_DAY = '2026-01-01'       # a fixed sample date for clock-dependent words
TASK = 'Add a CSV and a PDF export to the reports page.'

# The deck's own look: the story-deck house style (paper and ink). These are a document's colours, not meanings of
# the UI, so each line says so; the UI's colours below all come from palette.py.
DECK = {
    'paper': '#f6f3ec', 'card': '#fffdf8', 'ink': '#191919', 'ink2': '#5d5b55', 'line': '#e4dfd3',  # allow-colour: deck look (story-deck), not a UI meaning
    'sky': '#1d6aa0', 'blue': '#257de0', 'pinkdeep': '#b03d68', 'green': '#2c7a4b', 'amber': '#e0a526',  # allow-colour: deck look (story-deck), not a UI meaning
    'quote': '#f1ede2', 'body': '#2b2a27', 'red': '#c8323c',  # allow-colour: deck look (story-deck), not a UI meaning
}


ON_CLASS = ' class="on"'   # the lit button of a tab strip or a stepper (kept out of f-strings: Python 3.11)

def refuse_a_screen():
    """Stop unless no window can reach a screen: no DISPLAY, no TMUX, and a WAYLAND_DISPLAY (if any) that names no
    socket (GTK falls back to the desktop's own socket when it is merely unset)."""
    wayland = os.environ.get('WAYLAND_DISPLAY', '')
    runtime = Path(os.environ.get('XDG_RUNTIME_DIR') or f'/run/user/{os.getuid()}')
    live = bool(wayland) and (Path(wayland) if wayland.startswith('/') else runtime / wayland).exists()
    if os.environ.get('DISPLAY') or os.environ.get('TMUX') or live or 'WAYLAND_DISPLAY' not in os.environ:
        sys.exit('build.py: refusing to run where a window could reach a real screen or a live tmux. Run it as\n'
                 '  env -u DISPLAY -u TMUX -u TMUX_PANE WAYLAND_DISPLAY=no-screen python3 docs/views/build.py')


def say(*parts):
    print(time.strftime('%H:%M:%S'), *parts, flush=True)


# --- terminal text -> HTML, in the Ghostty theme's own slots ----------------------------------------------------------

def load_theme():
    slots, fg, bg = {}, palette.READ, palette.BACKGROUND
    for line in THEME.read_text().splitlines():
        if line.lstrip().startswith('#') or '=' not in line:
            continue
        key, _, value = (part.strip() for part in line.partition('='))
        if key == 'palette':
            index, _, colour = value.partition('=')
            slots[int(index)] = colour.strip()
        elif key == 'foreground':
            fg = value
        elif key == 'background':
            bg = value
    return slots, fg, bg


SLOTS, FG, BG = load_theme()
SGR = re.compile(r'\x1b\[([0-9;:]*)m')
OTHER = re.compile(r'\x1b\][^\x07\x1b]*(?:\x07|\x1b\\)|\x1b\[[0-9;?]*[A-Za-ln-z]|\x1b[()][0-9A-Za-z]')
BOX = re.compile(r'([─-╿]+)')


def xterm256(n):
    if n < 16:
        return SLOTS[n]
    if n < 232:
        n -= 16
        steps = [0, 95, 135, 175, 215, 255]
        return '#%02x%02x%02x' % (steps[n // 36], steps[(n // 6) % 6], steps[n % 6])
    return '#%02x%02x%02x' % ((8 + (n - 232) * 10,) * 3)


class Styles:
    """Every distinct terminal style in the deck, as one short CSS class each (inline styles would double the page)."""

    def __init__(self):
        self.names = {}

    def name(self, css):
        if not css:
            return ''
        return self.names.setdefault(css, f's{len(self.names)}')

    def css(self):
        return ''.join(f'.term .{name}{{{css}}}' for css, name in self.names.items())


STYLES = Styles()


def sgr_runs(text):
    """[(line: [(fg, bg, bold, faint, text)])] for terminal text with SGR codes."""
    fg = bg = None
    bold = faint = reverse = False
    lines = []
    for raw in text.split('\n'):
        raw, runs, at = OTHER.sub('', raw), [], 0
        for match in list(SGR.finditer(raw)) + [None]:
            end = match.start() if match else len(raw)
            if end > at:
                f, b = (bg or BG, fg or FG) if reverse else (fg, bg)
                runs.append((f, b, bold, faint, raw[at:end]))
            if not match:
                break
            at = match.end()
            codes = [int(p) if p.isdigit() else 0 for p in re.split('[;:]', match[1])] if match[1] else [0]
            i = 0
            while i < len(codes):
                c = codes[i]
                if c == 0:
                    fg = bg = None
                    bold = faint = reverse = False
                elif c == 1:
                    bold = True
                elif c == 2:
                    faint = True
                elif c == 7:
                    reverse = True
                elif c == 22:
                    bold = faint = False
                elif c == 27:
                    reverse = False
                elif 30 <= c <= 37:
                    fg = SLOTS[c - 30]
                elif c == 39:
                    fg = None
                elif 40 <= c <= 47:
                    bg = SLOTS[c - 40]
                elif c == 49:
                    bg = None
                elif 90 <= c <= 97:
                    fg = SLOTS[c - 82]
                elif 100 <= c <= 107:
                    bg = SLOTS[c - 92]
                elif c in (38, 48) and i + 1 < len(codes):
                    if codes[i + 1] == 5 and i + 2 < len(codes):
                        colour, i = xterm256(codes[i + 2]), i + 2
                    elif codes[i + 1] == 2 and i + 4 < len(codes):
                        colour, i = '#%02x%02x%02x' % tuple(codes[i + 2:i + 5]), i + 4
                    else:
                        colour = None
                    if c == 38:
                        fg = colour
                    else:
                        bg = colour
                i += 1
        lines.append(runs)
    return lines


def cell_width(ch):
    """Terminal cells a character takes: 2 for wide (East Asian wide or full-width), 0 for a combining or enclosing
    mark, a joiner or a variation selector (categories Mn, Me, Cf), 1 otherwise. Box-drawing characters take one
    cell, as tmux draws them."""
    if unicodedata.category(ch) in ('Mn', 'Me', 'Cf'):
        return 0
    return 2 if unicodedata.east_asian_width(ch) in ('W', 'F') else 1


def cell_map(line):
    """{column: character} for one line of plain text, columns counted in terminal cells; zero-width marks dropped."""
    found, column = {}, 0
    for ch in line:
        width = cell_width(ch)
        if width:
            found[column] = ch
        column += width
    return found


def menu_box(text):
    """(top, left, bottom, right) of the menu tmux draws, in terminal cells, or None. A menu is a complete rectangle:
    ╭ and ╮ on one row, ╰ and ╯ below them in the same columns, and only │ or ├ / ┤ between. Nothing else on a
    Workspace screen has rounded corners: pane borders are straight."""
    rows = [cell_map(line) for line in plain(text).split('\n')]
    for top, row in enumerate(rows):
        for left in sorted(column for column, ch in row.items() if ch == '╭'):
            right = next((column for column in sorted(row) if column > left and row[column] == '╮'), None)
            if right is None:
                continue
            for bottom in range(top + 1, len(rows)):
                first, last = rows[bottom].get(left), rows[bottom].get(right)
                if (first, last) == ('╰', '╯'):
                    return top, left, bottom, right
                if first not in ('│', '├') or last not in ('│', '┤'):
                    break
    return None


def menu_rows_in(text, box):
    """[(row, its words)] for each row of the menu box (menu_box()) that is not a separator, top to bottom: the cells
    between its two sides, a wide character once."""
    top, left, bottom, right = box
    lines, found = plain(text).split('\n'), []
    for number in range(top + 1, bottom):
        cells = cell_map(lines[number])
        if cells.get(left) == '├':
            continue
        words, column = [], left + 1
        while column < right:
            ch = cells.get(column)
            words.append(ch or ' ')
            column += cell_width(ch) if ch else 1
        found.append((number, ''.join(words).strip()))
    return found


SOLO_CONF = REPO / 'payload/workspace/tmux/agent-terminal.conf'
MENU_FLAGS = set('bcCHsStTxy')   # display-menu's flags that take a value (-O and -M take none)


def display_menu(command):
    """A tmux display-menu command (its words) as {'title', 'rows': [[label, key, command] or None for a
    separator]}."""
    words = shlex.split(command) if isinstance(command, str) else command
    at, title, rows = words.index('display-menu') + 1, '', []
    while at < len(words) and words[at].startswith('-') and len(words[at]) >= 2:
        flag, attached = words[at][1], words[at][2:]
        takes = flag in MENU_FLAGS and not attached
        title = (words[at + 1] if takes else attached).strip() if flag == 'T' else title
        at += 2 if takes else 1
    while at < len(words):
        if words[at] == '':
            rows.append(None)
            at += 1
        else:
            rows.append(words[at:at + 3])
            at += 3
    return {'title': title, 'rows': rows}


def solo_menus():
    """The plain terminal's right-click menu and its Close step as agent-terminal.conf binds them, read from the
    binding itself: [menu (display_menu())], the first list first, then each step a row of it opens."""
    text = re.sub(r'\\\n', ' ', SOLO_CONF.read_text())
    line = next((l for l in text.splitlines() if 'MouseDown3Pane' in l and 'display-menu' in l), None)
    if line is None:
        raise SystemExit(f'build.py: {SOLO_CONF.name} binds no right-click menu')
    menus = [display_menu(line)]
    menus += [display_menu(row[2]) for row in menus[0]['rows'] if row and row[2].startswith('display-menu')]
    return menus


def solo_says(command):
    """What a row of the plain terminal's menu does, in words, from its own command in agent-terminal.conf."""
    if not command:
        return 'Closes the menu: nothing changes.'
    if command.startswith('display-menu'):
        return f'Opens its next step, {display_menu(command)["title"]}, shown beside it.'
    words = shlex.split(command)
    if words[:2] == ['run-shell', '-b']:
        run = [word for word in shlex.split(words[2]) if '=' not in word.split('/')[0]]
        shown = ' '.join([Path(run[0]).name] + run[1:]).replace('#{pane_id}', '<this pane>')
        return f'Runs {shown}. Recorded from agent-terminal.conf; nothing runs here.'
    return f'Runs the tmux command {command}. Recorded from agent-terminal.conf; nothing runs here.'


def cropped(lines, top, bottom, left, right):
    """The sgr_runs() lines for rows top..bottom-1 and terminal cells left..right-1; each run keeps its own style. A
    wide character cut by an edge leaves a space for each of its cells inside; a combining mark goes with the
    character before it."""
    out = []
    for runs in lines[top:bottom]:
        kept, column, before_kept = [], 0, False
        for fg, bg, bold, faint, part in runs:
            text = []
            for ch in part:
                width = cell_width(ch)
                if not width:
                    if before_kept:
                        text.append(ch)
                    continue
                start, end = column, column + width
                column = end
                before_kept = left <= start and end <= right
                if before_kept:
                    text.append(ch)
                else:
                    text.append(' ' * max(0, min(end, right) - max(start, left)))
            if ''.join(text):
                kept.append((fg, bg, bold, faint, ''.join(text)))
        out.append(kept)
    return out


def runs_html(runs):
    """sgr_runs() runs of one line as HTML: a class per style, box characters stretched to the line height."""
    out = []
    for fg, bg, bold, faint, part in runs:
        css = ''.join([f'color:{fg};' if fg and fg != FG else '', f'background:{bg};' if bg and bg != BG else '',
                       'font-weight:700;' if bold else '', 'opacity:.5;' if faint else ''])
        body = BOX.sub(lambda m: f'<i>{m[1]}</i>', html.escape(part))
        name = STYLES.name(css)
        # The style's class unquoted (s0, s1, ...: letters and digits need none in HTML): about 3,800 bytes of the
        # page's size limit, with nothing lost (decision: relay-texts-v4-0-8).
        out.append(f'<span class={name}>{body}</span>' if name else body)
    return ''.join(out)


def term_html(text, label, crop=None, live=None):
    """One <pre class="term"> for terminal text: a class per style, box characters stretched to the line height. Blank
    lines stay (a screen keeps its height); only the final line break goes. crop=(top, bottom, left, right) keeps
    those rows and columns only. live=(box, {row: attributes}): the cells inside the menu box (menu_box()) on each
    of those rows become one live row (<span class="mr" attributes>) that the page lights and clicks; the screen
    around it stays as captured."""
    lines = sgr_runs(text[:-1] if text.endswith('\n') else text)
    top, bottom, left, right = crop or (0, len(lines), 0, max(
        (sum(cell_width(ch) for run in runs for ch in run[4]) for runs in lines), default=0))
    (_, box_left, _, box_right), rows = live or ((0, 0, 0, 0), {})
    out = []
    for number in range(top, min(bottom, len(lines))):
        if number in rows:
            parts = [cropped(lines, number, number + 1, a, b)[0]
                     for a, b in ((left, box_left + 1), (box_left + 1, box_right), (box_right, right))]
            out.append(f'{runs_html(parts[0])}<span {rows[number]}>{runs_html(parts[1])}</span>{runs_html(parts[2])}')
        else:
            out.append(runs_html(cropped(lines, number, number + 1, left, right)[0] if crop else lines[number]))
    role = 'role="group"' if live else 'role="img"'
    tail = ' tabindex="0"' if live else ''
    return (f'<pre class="term{" live" if live else ""}" {role} aria-label="{html.escape(label)}"{tail}>'
            + '\n'.join(out) + '</pre>')


def plain(text):
    return OTHER.sub('', SGR.sub('', text))


def colours_in(text):
    """The colours a capture draws (foregrounds and backgrounds), for --check."""
    found = set()
    for runs in sgr_runs(text):
        for fg, bg, _, _, part in runs:
            if part.strip():
                found.add(fg or FG)
            if bg:
                found.add(bg)
    return sorted(found)


# --- the build's own scratch home and processes ----------------------------------------------------------------------

STATE_NAME = 'views-build.json'        # a build's record, inside its scratch folder
X_LOCK = '/tmp/.X{}-lock'               # an X server's lock file for its display number: the server's pid
X_SOCKET = '/tmp/.X11-unix/X{}'
BUILD_ID = re.compile(r'[0-9a-f]{16}')
RELAY_CHAIN = ('.local', 'state', 'agent-pair', 'pairs')   # the staged relay folder, below the stage home


def identity(pid):
    """A running process as a record names it: {'pid', 'start', 'cmdline'}. The start time is field 22 of
    /proc/<pid>/stat (clock ticks after boot), so a pid the system hands to a later process shows a different start.
    None once the process has ended (state Z or X included) or cannot be read."""
    try:
        line = Path(f'/proc/{pid}/stat').read_text()
        raw = Path(f'/proc/{pid}/cmdline').read_bytes()
    except (OSError, ValueError):
        return None
    fields = line[line.rindex(')') + 2:].split()
    if fields[0] in ('Z', 'X', 'x') or not raw:
        return None
    parts = raw.split(b'\0')
    return {'pid': pid, 'start': int(fields[19]),
            'cmdline': [os.fsdecode(part) for part in (parts[:-1] if raw.endswith(b'\0') else parts)]}


def same_process(recorded):
    """Whether the process a record names (pid, start time, command line) is still running as that very process."""
    if not isinstance(recorded, dict) or not isinstance(recorded.get('pid'), int) or recorded['pid'] <= 0:
        return False
    now = identity(recorded['pid'])
    return bool(now) and now['start'] == recorded.get('start') and now['cmdline'] == recorded.get('cmdline')


def end_processes(pids, still, grace=5.0):
    """TERM each pid while still(pid) holds, then KILL those for which it still holds after grace seconds: a pid is
    signalled only while it is the process meant, since the system reuses pids."""
    for pid in pids:
        if still(pid):
            with contextlib.suppress(OSError):
                os.kill(pid, signal.SIGTERM)
    deadline = time.monotonic() + grace
    while time.monotonic() < deadline and any(still(pid) for pid in pids):
        time.sleep(0.2)
    for pid in pids:
        if still(pid):
            with contextlib.suppress(OSError):
                os.kill(pid, signal.SIGKILL)


def build_markers(build, home):
    """The environment entries that mark a build's processes: its id, and its stage home's marker when home is known."""
    return {b'VIEWS_BUILD_ID=' + build.encode()} | ({b'WORKBENCH_STAGE=' + os.fsencode(str(home))} if home else set())


def carries(pid, markers):
    """Whether the process carries one of the markers in its environment (only this user's processes can be read)."""
    try:
        return bool(markers & set(Path(f'/proc/{pid}/environ').read_bytes().split(b'\0')))
    except OSError:
        return False


def marked(build, home):
    """Processes (not this one or its parents) carrying the build's id or its stage home's marker in their environment:
    [(pid, command line)]."""
    markers, mine, found = build_markers(build, home), support._ancestors(), []
    for entry in Path('/proc').iterdir():
        if entry.name.isdigit() and int(entry.name) not in mine and carries(int(entry.name), markers):
            try:
                command = (entry / 'cmdline').read_bytes().replace(b'\0', b' ').decode(errors='replace').strip()
            except OSError:
                command = ''
            found.append((int(entry.name), command or '(exiting)'))
    return sorted(found)


def stop_marked(build, home):
    """End every process marked() finds, each only while it still carries a marker. Returns what was found."""
    found, markers = marked(build, home), build_markers(build, home)
    end_processes([pid for pid, _ in found], lambda pid: carries(pid, markers))
    return found


def replace_file(path, data):
    """Replace the file at path whole: the new bytes go to a new temporary file next to it (O_EXCL, never through a
    link), are flushed to disk and renamed over the old name, and the folder is flushed. An interruption leaves the
    old file or the new one, never part of one."""
    path = Path(path)
    temp = path.with_name(f'.{path.name}.{secrets.token_hex(4)}')
    fd = os.open(temp, os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW, 0o600)
    try:
        with os.fdopen(fd, 'wb') as file:
            file.write(data)
            file.flush()
            os.fsync(file.fileno())
        os.replace(temp, path)
    except BaseException:
        with contextlib.suppress(OSError):
            os.unlink(temp)
        raise
    folder = os.open(path.parent, os.O_RDONLY | os.O_DIRECTORY)
    try:
        os.fsync(folder)
    finally:
        os.close(folder)


def write_record(path, record):
    replace_file(path, (json.dumps(record, indent=1) + '\n').encode())


def read_record(path):
    """The JSON object in path: a regular file of this user, never read through a link. Opened without blocking, so a
    FIFO in its place is refused at once instead of waited on."""
    fd = os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
    with os.fdopen(fd) as file:
        info = os.fstat(file.fileno())
        if not stat.S_ISREG(info.st_mode) or info.st_uid != os.getuid():
            raise ValueError(f'{path} is not a regular file of this user')
        record = json.load(file)
    if not isinstance(record, dict):
        raise ValueError(f'{path} holds no record')
    return record


FOLDER = os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW


def open_chain(base, parts):
    """Open base, then each folder of parts below it, never following a link; a missing folder is made (mode 700)
    through its parent's descriptor, so nothing is ever made through a link. Returns the last folder's descriptor.
    OSError (a link: ELOOP; a file: ENOTDIR) when anything but a folder stands in the chain."""
    fd = os.open(base, FOLDER)
    try:
        for part in parts:
            try:
                child = os.open(part, FOLDER, dir_fd=fd)
            except FileNotFoundError:
                os.mkdir(part, 0o700, dir_fd=fd)
                child = os.open(part, FOLDER, dir_fd=fd)
            os.close(fd)
            fd = child
    except BaseException:
        os.close(fd)
        raise
    return fd


def fresh_folder(parent, name):
    """Make name as a new folder in the open folder parent (nothing may be there, not even a link) and open it without
    following links: files are then made in it with write_new(). FileExistsError when anything is there."""
    os.mkdir(name, 0o700, dir_fd=parent)
    return os.open(name, FOLDER, dir_fd=parent)


def write_new(folder, name, text):
    """Write a new file in an open folder with O_CREAT|O_EXCL|O_NOFOLLOW: an existing file or a link in its place is
    FileExistsError, so nothing is written through a link or over a file the build did not make."""
    fd = os.open(name, os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW, 0o600, dir_fd=folder)
    with os.fdopen(fd, 'w') as file:
        file.write(text)


def xauthority(number, cookie):
    """An X authority file with one MIT-MAGIC-COOKIE-1 entry for display number (any host): Xvfb started with
    -auth <file> admits only clients that present this cookie (XAUTHORITY=<file>)."""
    def field(data):
        return len(data).to_bytes(2, 'big') + data
    return (0xFFFF).to_bytes(2, 'big') + field(b'') + field(str(number).encode()) + field(b'MIT-MAGIC-COOKIE-1') + field(cookie)


def lock_pid(number):
    """The pid in the lock file of display number, or None."""
    try:
        return int(Path(X_LOCK.format(number)).read_text().strip())
    except (OSError, ValueError):
        return None


def display_problem(scratch, server, environ):
    """Why environ's DISPLAY is not this build's own Xvfb, or None when it is. It must be the display the record names
    (:100 and up), with WAYLAND_DISPLAY unset and the build's own cookie file as XAUTHORITY; the recorded server must
    still be that very process (pid, start time, command line); its command line must start Xvfb for that display with
    that cookie file; and the display's lock file must hold its pid."""
    display = environ.get('DISPLAY', '')
    if not isinstance(server, dict) or not server.get('display'):
        return f'{display or "none"}: this build has started no display'
    number = re.fullmatch(r':(\d+)', str(server['display']))
    if not number or int(number[1]) < 100:
        return f'the recorded display {server["display"]!r} is not :100 or above'
    if display != server['display'] or environ.get('WORKBENCH_VIRTUAL_DISPLAY') != display:
        return f'{display or "none"} is not the display this build recorded ({server["display"]})'
    if environ.get('WAYLAND_DISPLAY'):
        return f'WAYLAND_DISPLAY is set ({environ["WAYLAND_DISPLAY"]})'
    auth = str(Path(scratch) / 'x/auth')
    if server.get('auth') != auth or environ.get('XAUTHORITY') != auth:
        return f'the cookie file is not this build\'s own ({auth})'
    if not same_process(server):
        return (f'the server on {display} is not the process this build started (pid {server.get("pid")}, start '
                f'{server.get("start")})')
    command = server['cmdline']
    pairs = [command[i:i + 2] for i in range(len(command) - 1)]
    if Path(command[0]).name != 'Xvfb' or display not in command[1:] or ['-auth', auth] not in pairs:
        return f'pid {server["pid"]} is not an Xvfb for {display} with this build\'s cookie file'
    if server.get('lock') != X_LOCK.format(number[1]) or lock_pid(number[1]) != server['pid']:
        return f'the lock of {display} ({X_LOCK.format(number[1])}) is not held by pid {server["pid"]}'
    return None


class Stage:
    """A scratch home staged from this checkout, its safe environment, the private sockets and the processes to stop.
    Its record (announced on the first line of output) names what is left if the build is killed before its own
    cleanup, for the report of build.py --cleanup STATE."""

    def __init__(self):
        self.build = secrets.token_hex(8)
        self.scratch = Path(tempfile.mkdtemp(prefix=f'views-{self.build}-', dir=support.scratch_root()))
        self.home = self.scratch / 'home'
        self.state = self.scratch / STATE_NAME
        self.inner, self.outer, self.solo = (support.check_socket(f'views-{self.build[:6]}{end}')
                                             for end in ('', '-o', '-s'))
        self.tmux_dir = self.scratch / support.SAFETY_FOLDER / 'tmux'   # where support.environment() puts tmux's sockets
        self.builder = identity(os.getpid())
        self.xvfb, self.display, self.xruntime, self.x = None, None, None, None
        self.env = {}
        self.save_state()
        print(f'VIEWS-BUILD-STATE: {self.state}', flush=True)
        support.stage_everything(self.home)
        self.env = support.environment(self.home)
        if Path(self.env['TMUX_TMPDIR']) != self.tmux_dir:
            raise RuntimeError(f'tmux sockets in {self.env["TMUX_TMPDIR"]}, not in the recorded {self.tmux_dir}')
        # VIEWS_BUILD_SCRATCH and VIEWS_BUILD_ID mark this build's own stage: a helper run (--inside) refuses any other,
        # and every process started with this environment can be found by the build id (the --cleanup report).
        self.env.update(WORKSPACE_TMUX_SOCKET=self.inner, TERM='xterm-256color', VIEWS_BUILD_SCRATCH=str(self.scratch),
                        VIEWS_BUILD_ID=self.build)
        self.bin = self.scratch / 'views-bin'
        self.bin.mkdir()
        self.env['PATH'] = f'{self.bin}:{self.env["PATH"]}'
        site = self.scratch / 'views-site'
        site.mkdir()
        (site / 'sitecustomize.py').write_text(SAMPLE_TODAY_SITE)
        self.env.update(PYTHONPATH=str(site), VIEWS_SAMPLE_DAY=SAMPLE_DAY)   # one sample day for the whole stage
        self.demo = self.home / 'projects/demo-site'
        self.sandbox = sandbox_stand_ins(self)

    def save_state(self):
        write_record(self.state, {
            'format': 2, 'build': self.build, 'scratch': str(self.scratch), 'home': str(self.home),
            'builder': self.builder, 'tmux_tmpdir': str(self.tmux_dir), 'sockets': [self.inner, self.outer, self.solo],
            'xvfb': self.x})

    def start_display(self, program=None, first=100, last=1000, timeout=15.0):
        """Start this build's own Xvfb. Before each launch the record names the display, its lock file and the build's
        cookie file (the server admits only clients holding that cookie), and the server carries the build id in its
        environment from its first moment, so the --cleanup report finds it even when the build is killed during the
        launch. Once it answers, the record adds its pid, start time and command line: the identity the question helper
        checks before it trusts the display, and the report checks before it calls the server the build's."""
        program = program or shutil.which('Xvfb') or 'Xvfb'
        folder = self.scratch / 'x'
        folder.mkdir(mode=0o700)
        self.xruntime = folder / 'runtime'
        self.xruntime.mkdir(mode=0o700)
        auth = folder / 'auth'
        env = {key: value for key, value in self.env.items() if key not in ('DISPLAY', 'WAYLAND_DISPLAY')}
        env['XDG_RUNTIME_DIR'] = str(self.xruntime)
        for number in range(first, last):
            if os.path.lexists(X_LOCK.format(number)) or os.path.lexists(X_SOCKET.format(number)):
                continue
            replace_file(auth, xauthority(number, secrets.token_bytes(16)))
            self.x = {'display': f':{number}', 'lock': X_LOCK.format(number), 'auth': str(auth),
                      'pid': None, 'start': None, 'cmdline': None}
            self.save_state()
            self.xvfb = subprocess.Popen([program, f':{number}', '-screen', '0', f'{SCREEN[0]}x{SCREEN[1]}x24',
                                          '-nolisten', 'tcp', '-auth', str(auth)], env=env, stdin=subprocess.DEVNULL,
                                         stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
            found = self.answers(number, auth, timeout) and identity(self.xvfb.pid)
            if found:
                self.x.update(found)
                self.display = f':{number}'
                self.save_state()
                return self.display
            support._end(self.xvfb)   # the number was taken after all, or the server did not answer
            self.xvfb, self.x = None, None
            self.save_state()
        raise RuntimeError(f'No free X display number from :{first} to :{last - 1}.')

    def client_env(self, display=None, auth=None):
        """The environment of a client of this build's display (the readiness probe, xdotool, ffmpeg): the stage's
        own, so it carries the build id and the stage marker and the build's marker scan finds a client left stalled,
        with the display, its cookie file and only the system's programs on PATH."""
        env = {key: value for key, value in self.env.items() if key != 'WAYLAND_DISPLAY'}
        env.update(PATH='/usr/bin:/bin', DISPLAY=display or self.display, XAUTHORITY=str(auth or self.x['auth']),
                   XDG_RUNTIME_DIR=str(self.xruntime))
        return env

    def answers(self, number, auth, timeout):
        """Whether the server just started holds the display's lock and answers a client holding the cookie."""
        env = self.client_env(f':{number}', auth)
        deadline = time.monotonic() + timeout
        while time.monotonic() < deadline:
            if self.xvfb.poll() is not None:
                return False
            if lock_pid(number) == self.xvfb.pid and os.path.exists(X_SOCKET.format(number)):
                with contextlib.suppress(subprocess.TimeoutExpired, OSError):
                    if subprocess.run(['xdotool', 'getdisplaygeometry'], env=env, capture_output=True,
                                      stdin=subprocess.DEVNULL, timeout=5).returncode == 0:
                        return True
            time.sleep(0.1)
        return False

    def run(self, args, env=None, check=True, **kw):
        if 'input' not in kw:
            kw['stdin'] = subprocess.DEVNULL
        done = subprocess.run([str(a) for a in args], env=env or self.env, capture_output=True, text=True, **kw)
        if check and done.returncode:
            raise RuntimeError(f'{shlex.join(map(str, args))[:300]}: exit {done.returncode}: {done.stderr.strip()[-600:]}')
        return done

    def tm(self, sock, *args, conf=None, check=True):
        return self.run(['tmux', '-L', sock, *(['-f', conf] if conf else []), *map(str, args)], check=check)

    def inside(self, task, spec=None, env=None):
        """This file run again inside the staged home (HOME is the scratch home), for code that loads the staged
        modules: prints JSON."""
        done = self.run([sys.executable, __file__, '--inside', task], env=env, input=json.dumps(spec or {}))
        return json.loads(done.stdout)

    def close(self):
        if self.env:
            for sock in (self.outer, self.inner, self.solo):
                self.tm(sock, 'kill-server', check=False)
        if self.xvfb:
            support._end(self.xvfb)
        time.sleep(0.5)
        problems = []
        left = marked(self.build, self.home)
        if left:
            problems += [f'left running (stopped): {pid} {command}' for pid, command in left]
            stop_marked(self.build, self.home)
        problems += ['trapped: ' + line for line in support.take_trap_calls(self.home)]
        return problems


def is_identity(value):
    """Whether value names a process as a record must: a pid, its start time and its command line."""
    def number(item):
        return isinstance(item, int) and not isinstance(item, bool)
    return (isinstance(value, dict) and number(value.get('pid')) and value['pid'] > 0 and number(value.get('start'))
            and value['start'] >= 0 and isinstance(value.get('cmdline'), list) and bool(value['cmdline'])
            and all(isinstance(part, str) for part in value['cmdline']))


def record_problems(given, record):
    """Every reason the record at given is not a valid record of a build in its own scratch folder, from its fields
    alone (no process or socket is looked at): every field with its type, the builder with its pid, start time and
    command line, the sockets a list of the names this build makes, the scratch folder canonical, directly in the
    system temporary folder and named after the build id, and the record inside it. [] when it is valid."""
    problems, build = [], record.get('build')
    if record.get('format') != 2:
        problems.append(f'format: {record.get("format")!r}, not 2')
    if not isinstance(build, str) or not BUILD_ID.fullmatch(build):
        problems.append('build: not a build id (16 hex digits)')
        build = ''
    scratch = record.get('scratch')
    if not isinstance(scratch, str):
        problems.append('scratch: not a path')
    else:
        scratch, root = Path(scratch), support.scratch_root().resolve()
        if not build or not scratch.is_absolute() or Path(os.path.realpath(scratch)) != scratch \
                or scratch.parent != root or not scratch.name.startswith(f'views-{build}-'):
            problems.append(f'scratch: {scratch} is not the canonical scratch folder of build {build or "(none)"} '
                            f'({root}/views-<build id>-...)')
        elif given != scratch / STATE_NAME or Path(os.path.realpath(given)) != given:
            problems.append(f'record: {given} is not the record inside the scratch folder it names '
                            f'({scratch / STATE_NAME})')
        if record.get('home') != str(scratch / 'home'):
            problems.append(f'home: {record.get("home")!r} is not the scratch folder\'s home')
        tmux = record.get('tmux_tmpdir')
        if not isinstance(tmux, str) or not Path(tmux).is_absolute() \
                or not Path(os.path.realpath(tmux)).is_relative_to(scratch):
            problems.append(f'tmux_tmpdir: {tmux!r} is not a folder inside the scratch folder')
    sockets = record.get('sockets')
    if not isinstance(sockets, list) or not all(isinstance(name, str) for name in sockets):
        problems.append(f'sockets: {sockets!r} is not a list of names')
    elif build and sorted(sockets) != sorted(f'views-{build[:6]}{end}' for end in ('', '-o', '-s')):
        # All three, once each: a socket left out of the list would go uninspected and could hide a live server.
        problems.append(f'sockets: {sockets!r} is not exactly the three names this build makes')
    if not is_identity(record.get('builder')):
        problems.append('builder: no pid, start time and command line, so whether it has ended cannot be told')
    if 'xvfb' not in record:
        problems.append('xvfb: missing (an explicit null means the build never started its display)')
    server = record.get('xvfb')
    if server is not None:
        if not isinstance(server, dict) or not all(isinstance(server.get(key), str) for key in ('display', 'lock', 'auth')):
            problems.append('xvfb: not a display record (display, lock and cookie file)')
        elif server.get('pid') is not None and not is_identity(server):
            problems.append('xvfb: a pid without its start time and command line')
    return problems


def recorded_state(recorded):
    """('running' | 'gone' | 'unknown', words) for a process a valid record names. running only when its pid is still
    the recorded process: the same start time (field 22 of /proc/<pid>/stat) and command line, and alive. gone when it
    has ended: no /proc entry, state Z or X (exited, not yet collected: nothing to stop), or the pid now belongs to a
    later process (another start time). unknown when /proc cannot be read for it, or the same process now runs another
    command."""
    pid = recorded['pid']
    try:
        line = Path(f'/proc/{pid}/stat').read_text()
        fields = line[line.rindex(')') + 2:].split()
        state, start = fields[0], int(fields[19])
    except FileNotFoundError:
        return 'gone', 'ended'
    except OSError as problem:
        return 'unknown', f'/proc/{pid}/stat cannot be read ({problem.strerror or problem})'
    except (ValueError, IndexError):
        return 'unknown', f'/proc/{pid}/stat cannot be read as a process status'
    if state in ('Z', 'X', 'x'):
        return 'gone', f'ended, nothing to stop (state {state}: exited, not yet collected by its parent)'
    try:
        raw = Path(f'/proc/{pid}/cmdline').read_bytes()
    except FileNotFoundError:
        return 'gone', 'ended'
    except OSError as problem:
        return 'unknown', f'/proc/{pid}/cmdline cannot be read ({problem.strerror or problem})'
    parts = raw.split(b'\0')
    command = [os.fsdecode(part) for part in (parts[:-1] if raw.endswith(b'\0') else parts)]
    if start != recorded['start']:
        return 'gone', (f'the recorded process has ended; the pid now belongs to another process, started later '
                        f'({shlex.join(command)[:100]}), not the build\'s')
    if command != recorded['cmdline']:
        return 'unknown', f'the same process now runs another command ({shlex.join(command)[:100]}); not verified'
    return 'running', 'the recorded start time and command line'


def cleanup_report(state_path):
    """build.py --cleanup STATE: report what an interrupted build left. It signals no process and removes nothing
    (decision: views-deck-generated). First the record alone is checked (record_problems()): an unreadable or invalid
    record gets its diagnostics, no advice, and exit 2, and nothing is looked at. Then every resource it names goes in
    one of three groups: verified (a process still the recorded one or carrying the build id, a socket file or folder
    that is there), gone, or could not inspect. Stop advice names verified running processes only; removal advice is
    given only when nothing could not be inspected. Exit 1 when anything is verified or could not be inspected (the
    scratch folder is there while the record lies in it), 0 otherwise."""
    def say(line):
        print(f'build.py --cleanup: {line}', flush=True)

    say('report only: nothing is signalled or removed')
    given = Path(os.path.abspath(state_path))
    try:
        record = read_record(given)
    except (OSError, ValueError) as problem:
        say(f'invalid: {given} cannot be read as a build record ({problem}); no advice')
        return 2
    problems = record_problems(given, record)
    if problems:
        for problem in problems:
            say(f'invalid: {problem}')
        say(f'{given} is not a valid record of a build: nothing was looked at, and no advice is given')
        return 2
    build, scratch = record['build'], Path(record['scratch'])
    home, markers = scratch / 'home', build_markers(build, scratch / 'home')
    say(f'record {given}: build {build}, scratch folder {scratch}')
    verified, gone, unknown, stop = [], [], [], []
    for label, recorded in (('builder', record['builder']), ('Xvfb', record['xvfb'])):
        if recorded is None:
            gone.append('Xvfb: none was started')
            continue
        if recorded.get('pid') is None:
            gone.append(f'Xvfb: planned on {recorded["display"]}, no pid recorded (a server started for it carries the '
                        'build id, so it would be listed below)')
            continue
        state, words = recorded_state(recorded)
        pid = recorded['pid']
        if state == 'running':
            owned = ('; it carries the build id' if carries(pid, markers) else '; it does not carry the build id') \
                if label == 'Xvfb' else ''
            verified.append(f'running: {label} pid {pid} ({words}{owned})')
            stop.append(pid)
        else:
            (gone if state == 'gone' else unknown).append(f'{label} pid {pid}: {words}')
    for name in record['sockets']:
        path = Path(record['tmux_tmpdir']) / f'tmux-{os.getuid()}' / name
        try:
            kind = 'socket file' if stat.S_ISSOCK(os.lstat(path).st_mode) else 'file (not a socket)'
            verified.append(f'present: tmux socket {name} at {path} ({kind}; its server, if running, is listed)')
        except FileNotFoundError:
            gone.append(f'tmux socket {name}')
        except OSError as problem:
            unknown.append(f'tmux socket {name} at {path} ({problem.strerror or problem})')
    for pid, command in marked(build, home):
        if pid not in stop:
            verified.append(f'running: pid {pid}: {command[:160]} (carries the build id or the stage marker)')
            stop.append(pid)
    try:
        os.lstat(scratch)
        verified.append(f'present: scratch folder {scratch}')
    except FileNotFoundError:
        gone.append(f'scratch folder {scratch}')
    except OSError as problem:
        unknown.append(f'scratch folder {scratch} ({problem.strerror or problem})')
    for group, lines in (('verified', verified), ('gone', gone), ('could not inspect', unknown)):
        for line in lines:
            say(f'{group}, {line}' if group == 'verified' else f'{group}: {line}')
    if stop:
        say('a person would stop ' + ', '.join(f'pid {pid}' for pid in stop) + ' (each only after /proc/<pid>/environ '
            f'still shows VIEWS_BUILD_ID={build} or its start time still matches the record)')
    if unknown:
        say(f'no removal advice: {len(unknown)} item(s) could not be inspected; look at them first')
    elif verified:
        say(f'a person would remove {scratch}' + (' once those have ended' if stop else ''))
    return 1 if verified or unknown else 0


# The sample machine the System usage and Agent jobs tabs run on: every reading htop, watch and agent-budget show comes
# from these, never from the machine building the page.
FIXTURE = {'cpus': 4, 'load': '0.42 0.37 0.30', 'uptime': 274329, 'host': 'workbench', 'user': 'you',
           'clock': 1767303960}   # 2026-01-01 21:46:00 UTC; uptime 3 days, 04:12:09
MEMINFO = ('MemTotal:       32768000 kB\nMemFree:        19660800 kB\nMemAvailable:   24576000 kB\n'
           'Buffers:          102400 kB\nCached:          3072000 kB\nSwapCached:            0 kB\n'
           'SwapTotal:      16777216 kB\nSwapFree:       16777216 kB\nShmem:            204800 kB\n'
           'SReclaimable:     307200 kB\n')
# A Python program run under the sample clock: time.time, localtime and strftime answer FIXTURE['clock'].
CLOCK_SHIM = """import runpy, sys, time
fixed, local, strftime = float(sys.argv[1]), time.localtime, time.strftime
time.time = lambda: fixed
time.localtime = lambda t=None: local(fixed if t is None else t)
time.strftime = lambda fmt, t=None: strftime(fmt, local(fixed) if t is None else t)
sys.argv = sys.argv[2:]
runpy.run_path(sys.argv[0], run_name='__main__')
"""
# The build's one sample day, for every Python program in its stage (sitecustomize on the stage's PYTHONPATH): with
# VIEWS_SAMPLE_DAY set, localtime() and strftime() asked for "now" answer that day at the real time of day, so a date
# the fixture writes and the date the menu reads it against are the same day on any day the deck is built, across
# midnight too. time.time() stays real: waits, timeouts and the age of a relay's files still use the real clock.
# decision: plain-and-true-views (a deck built at 23:03 failed its own check at 00:00).
SAMPLE_TODAY_SITE = """import os
import time

_day = os.environ.get('VIEWS_SAMPLE_DAY')
if _day:
    _localtime, _strftime, _mktime = time.localtime, time.strftime, time.mktime
    _ymd = tuple(int(part) for part in _day.split('-'))

    def _today():
        real = _localtime(time.time())
        return _localtime(_mktime(_ymd + (real.tm_hour, real.tm_min, real.tm_sec, 0, 0, -1)))

    time.localtime = lambda secs=None: _today() if secs is None else _localtime(secs)
    time.strftime = lambda fmt, t=None: _strftime(fmt, _today() if t is None else t)
"""
# watch's title line (left: the interval and command; right: host name and clock), drawn by a stand-in with the sample
# clock, then the command's output once.
WATCH_STAND_IN = """import os, shutil, signal, subprocess, sys, time
# Pid 1 of its sandbox ignores a signal it has no handler for: hang-up (its pane closed) and terminate end it.
for number in (signal.SIGHUP, signal.SIGTERM, signal.SIGINT):
    signal.signal(number, lambda *_: os._exit(0))
args, interval, command = sys.argv[1:], 2.0, []
while args:
    word = args.pop(0)
    if word in ('-n', '--interval'):
        interval = float(args.pop(0))
    elif word.startswith('--interval='):
        interval = float(word.split('=', 1)[1])
    elif word.startswith('-'):
        continue
    else:
        command = [word] + args
        break
fixed = float(os.environ['VIEWS_FIXED_CLOCK'])
width = shutil.get_terminal_size().columns
left = f'Every {interval:.1f}s: {" ".join(command)}'
right = f'{os.uname().nodename}: ' + time.strftime('%a %b %e %H:%M:%S %Y', time.gmtime(fixed))
print(left + ' ' * max(1, width - len(left) - len(right)) + right + '\\n', flush=True)
try:
    with open(command[0], 'rb') as file:
        first = file.readline()
    python = first.startswith(b'#!') and b'python' in first
except OSError:
    python = False
subprocess.run([sys.executable, os.environ['VIEWS_CLOCK_SHIM'], str(fixed), *command] if python else command)
while True:
    time.sleep(3600)
"""


def sandbox_stand_ins(stage):
    """The System usage and Agent jobs tabs run htop, `watch nvidia-smi` and agent-budget. Stand-ins first on PATH run
    them in a bwrap sandbox of the sample machine (FIXTURE): its own process list, host name "workbench", user "you",
    the staged home as /home/you, and fixture files in place of every /proc and /sys reading those programs show (CPUs,
    load, uptime, memory, htop's own process line). watch is a stand-in that draws watch's title line with the sample
    clock, and nvidia-smi prints a sample GPU. Returns whether bwrap is there."""
    bwrap = shutil.which('bwrap')
    fx = stage.scratch / 'fixture'
    fx.mkdir()
    cpus = FIXTURE['cpus']
    files = {
        'meminfo': MEMINFO, 'loadavg': f'{FIXTURE["load"]} 1/1 1\n', 'uptime': f'{FIXTURE["uptime"]}.00 1000000.00\n',
        'stat': ('cpu  4000 0 2000 400000 100 0 50 0 0 0\n'
                 + ''.join(f'cpu{n} 1000 0 500 100000 25 0 12 0 0 0\n' for n in range(cpus))
                 + 'intr 0\nctxt 1000\nbtime 1767000000\nprocesses 100\nprocs_running 1\nprocs_blocked 0\nsoftirq 0\n'),
        'cpu-range': f'0-{cpus - 1}\n', 'cpu-online': '1\n',
        'statm': '3000 1000 800 40 0 300 0\n',
        'pid-stat': '1 (htop) R 0 1 1 34816 1 4194560 100 0 0 0 0 0 0 0 20 0 1 0 100 12288000 1000 '
                    '18446744073709551615 0 0 0 0 0 0 0 0 0 0 0 0 17 0 0 0 0 0 0 0 0 0 0 0 0 0 0\n',
        'pressure': 'some avg10=0.00 avg60=0.00 avg300=0.00 total=0\nfull avg10=0.00 avg60=0.00 avg300=0.00 total=0\n',
        'passwd': f'root:x:0:0::/root:/bin/sh\n{FIXTURE["user"]}:x:{os.getuid()}:{os.getgid()}::/home/you:/bin/sh\n',
        'group': f'root:x:0:\n{FIXTURE["user"]}:x:{os.getgid()}:\n',
        'clock-shim.py': CLOCK_SHIM, 'watch.py': WATCH_STAND_IN}
    for name, text in files.items():
        (fx / name).write_text(text)
    # agent-budget reads the pool from the control-group tree and the service manager: an empty fixture tree, so the
    # Agent jobs picture never shows this machine's own pool (decision: jobs-in-a-measured-pool). The mode is a fixture
    # too: the default, enforce, so the picture shows the walls (decision: a-wall-per-job).
    (fx / 'cgroup').mkdir()
    (fx / 'budget-config').mkdir()
    (fx / 'budget-config' / 'mode').write_text('enforce\n')
    stage.env.update(AGENT_BUDGET_PSI=str(fx / 'pressure'), AGENT_BUDGET_HOME=str(stage.scratch / 'budget'),
                     AGENT_BUDGET_CGROUP_ROOT=str(fx / 'cgroup'), AGENT_BUDGET_SYSTEMD_RUN='false',
                     AGENT_BUDGET_SYSTEMCTL='false', AGENT_BUDGET_CONFIG=str(fx / 'budget-config'))
    home = str(stage.home)
    q = shlex.quote
    machine = ' '.join([
        f'--ro-bind / / --dev /dev --proc /proc --ro-bind {q(str(fx / "meminfo"))} /proc/meminfo',
        f'--ro-bind {q(str(fx / "stat"))} /proc/stat --ro-bind {q(str(fx / "loadavg"))} /proc/loadavg',
        f'--ro-bind {q(str(fx / "uptime"))} /proc/uptime --tmpfs /sys/devices/system/cpu',
        *[f'--ro-bind {q(str(fx / "cpu-range"))} /sys/devices/system/cpu/{name}' for name in ('possible', 'present', 'online')],
        *[f'--dir /sys/devices/system/cpu/cpu{n} --ro-bind {q(str(fx / "cpu-online"))} /sys/devices/system/cpu/cpu{n}/online'
          for n in range(cpus)],
        f'--ro-bind {q(str(fx / "passwd"))} /etc/passwd --ro-bind {q(str(fx / "group"))} /etc/group',
        f'--tmpfs /home --bind {q(home)} /home/you --setenv HOME /home/you --setenv TZ UTC',
        f'--setenv VIEWS_FIXED_CLOCK {FIXTURE["clock"]} --setenv VIEWS_CLOCK_SHIM {q(str(fx / "clock-shim.py"))}',
        f'--unshare-uts --hostname {FIXTURE["host"]} --unshare-pid --as-pid-1 --die-with-parent'])
    named = stage.scratch / 'sandbox'
    named.mkdir()
    real = {name: shutil.which(name, path='/usr/bin:/bin') for name in ('htop', 'python3')}
    if not (bwrap and all(real.values())):
        return False
    programs = {
        # htop is pid 1 in its sandbox: its own process line reads the fixture statm and stat.
        'htop': (f'--ro-bind {q(str(fx / "statm"))} /proc/1/statm --ro-bind {q(str(fx / "pid-stat"))} /proc/1/stat',
                 q(real['htop'])),
        'watch': ('', f'{q(real["python3"])} {q(str(fx / "watch.py"))}')}
    for name, (extra, command) in programs.items():
        # bwrap started under the program's own name, so the pane label (the running command) reads htop or watch.
        (named / name).symlink_to(bwrap)
        script = stage.bin / name
        script.write_text(
            '#!/bin/bash\n# A views-deck stand-in: the program in a sandbox of the sample machine (docs/views/build.py).\n'
            f'staged={q(home)}; args=(); for a in "$@"; do args+=("${{a//"$staged"//home/you}}"); done\n'
            f'exec {q(str(named / name))} {machine} {extra} {command} "${{args[@]}}"\n')
        script.chmod(0o755)
    gpu = stage.bin / 'nvidia-smi'
    gpu.write_text('#!/bin/sh\n# A views-deck stand-in: a sample GPU, never the machine\'s own.\ncase "$1" in\n'
                   '  --query-compute-apps*) ;;\n  --query-gpu*) echo "0, 24576, 1210, 23366" ;;\n'
                   '  *) printf "%s\\n" "Sample GPU (a stand-in for nvidia-smi)" "" "  GPU  Name          Memory-Usage" '
                   '"    0  Sample GPU    1210MiB / 24576MiB" "" "  No running processes found" ;;\nesac\n')
    gpu.chmod(0o755)
    return True


# --- inside the staged home: code that loads the staged modules --------------------------------------------------------

def guard(task, spec):
    """Refuse (exit 2) unless this helper runs inside the stage a build of this file made: its scratch folder (a
    canonical path named after the build id, holding the build's record), its scratch home staged from this checkout,
    the build's own tmux socket in its own tmux folder, no screen at all (or, for the one helper that opens a dialog,
    only the Xvfb the record names: display_problem()), and a fixture destination that is a new folder directly in the
    stage's relay folder. Checked before any helper code is loaded, so none can reach a real home, the live Workspace
    socket, a screen or a file the build did not make."""
    def refuse(why):
        print(f'build.py --inside {task}: refusing: {why}', file=sys.stderr, flush=True)
        sys.exit(2)

    if task not in ('texts', 'fixture', 'titles', 'menu', 'question', 'v4'):
        refuse(f'unknown helper {task!r}')
    named, build = os.environ.get('VIEWS_BUILD_SCRATCH', ''), os.environ.get('VIEWS_BUILD_ID', '')
    if not named:
        refuse('stage: not inside a stage of this build (VIEWS_BUILD_SCRATCH is unset)')
    scratch = Path(named)
    if not scratch.is_absolute() or Path(os.path.realpath(scratch)) != scratch:
        refuse(f'stage: {scratch} is not a canonical path')
    if not scratch.is_relative_to(support.scratch_root().resolve()):
        refuse(f'stage: {scratch} is not in the system temporary folder')
    if not BUILD_ID.fullmatch(build) or not scratch.name.startswith(f'views-{build}-'):
        refuse(f'stage: {scratch.name} is not the scratch folder of build {build or "(none: VIEWS_BUILD_ID is unset)"}')
    try:
        record = read_record(scratch / STATE_NAME)
    except (OSError, ValueError) as problem:
        refuse(f'stage: no record of build {build} in {scratch} ({problem})')
    if record.get('build') != build or record.get('scratch') != str(scratch):
        refuse(f'stage: the record in {scratch} is not the record of build {build}')
    home = Path(os.environ.get('HOME', '/')).resolve()
    if home != scratch / 'home' or os.environ.get('WORKBENCH_STAGE') != os.environ.get('HOME'):
        refuse(f'home: HOME ({home}) is not the stage home {scratch / "home"}')
    try:
        support.check_home(home)
        marker = json.loads((home / support.MARKER).read_text())
    except (support.LiveHome, OSError, ValueError) as problem:
        refuse(f'home: {home} is not a staged scratch home ({problem})')
    if Path(marker.get('repository', '')).resolve() != REPO:
        refuse(f'home: staged from {marker.get("repository")}, not this checkout')
    socket = os.environ.get('WORKSPACE_TMUX_SOCKET', '')
    if socket != f'views-{build[:6]}' or socket not in record.get('sockets', []):
        refuse(f'socket: {socket!r} is not the private socket of this build (views-{build[:6]})')
    if os.environ.get('TMUX') or os.environ.get('TMUX_PANE'):
        refuse('socket: TMUX is set (a live tmux server)')
    if not Path(os.environ.get('TMUX_TMPDIR') or '/').resolve().is_relative_to(scratch):
        refuse('socket: TMUX_TMPDIR is outside the stage')
    if not Path(os.environ.get('XDG_RUNTIME_DIR') or '/').resolve().is_relative_to(scratch):
        refuse("display: XDG_RUNTIME_DIR is outside the stage (GTK could find the desktop's socket there)")
    display, wayland = os.environ.get('DISPLAY', ''), os.environ.get('WAYLAND_DISPLAY', '')
    if task == 'question':
        problem = display_problem(scratch, record.get('xvfb'), os.environ)
        if problem:
            refuse(f'display: {problem}')
    elif display:
        refuse(f'display: this helper opens no window, but DISPLAY is {display}')
    elif wayland and (Path(wayland) if wayland.startswith('/') else
                      Path(os.environ.get('XDG_RUNTIME_DIR', '/')) / wayland).exists():
        refuse(f'display: WAYLAND_DISPLAY {wayland} names a socket')
    if task == 'fixture':
        relays = home.joinpath(*RELAY_CHAIN)
        destination = Path(str(spec.get('dir', '')))
        if destination.parent != relays or destination.name in ('', '.', '..'):
            refuse(f'fixture: {destination} is not a folder directly in the stage relay folder {relays}')
        step = home
        for part in RELAY_CHAIN:   # each staged folder down to the relay folder: a real folder or not there yet
            step = step / part
            if not os.path.lexists(step):
                break
            if step.is_symlink() or not step.is_dir():
                refuse(f'fixture: {step} is a link or not a folder; nothing is made through it')
        if os.path.lexists(destination):
            refuse(f'fixture: {destination} is already there; a fixture is written only into a folder it makes')
    if task == 'menu':
        contexts = spec.get('contexts') if 'contexts' in spec else [spec]
        if not isinstance(contexts, list) or not contexts:
            refuse('menu: no pane given')
        for context in contexts + ([spec['forms']] if 'forms' in spec else []):
            if not isinstance(context, dict) or not re.fullmatch(r'%\d+', str(context.get('pane', ''))):
                refuse(f'menu: {context!r} does not name a tmux pane id')


def inside(task):
    raw = sys.stdin.read()
    spec = json.loads(raw) if raw.strip() else {}
    guard(task, spec)
    home = Path.home()
    lib = home / '.local/share/workbench/lib'
    sys.path.insert(0, os.path.realpath(lib / 'current') if os.path.lexists(lib / 'current') else str(lib))
    share = home / '.local/share/workspace'
    sys.path.insert(0, str(share))
    if task == 'texts':
        print(json.dumps(relay_texts()))
    elif task == 'fixture':
        print(json.dumps(relay_fixture(spec)))
    elif task == 'titles':
        workspace = load_staged('workspace', share / 'workspace.py')
        workspace.refresh_titles()
        print('{}')
    elif task == 'v4':
        print(json.dumps(deck_v4.runs(REPO, os.environ['VIEWS_BUILD_SCRATCH']), ensure_ascii=False))
    elif task == 'menu' and 'contexts' in spec:
        workspace = load_staged('workspace', share / 'workspace.py')
        import menu
        staged = str(home)

        def status_tool(args):
            done = subprocess.run(args, capture_output=True, text=True, stdin=subprocess.DEVNULL, timeout=60)
            return done.stdout

        def at_home(text):
            return text.replace(staged, '~').replace(os.environ['VIEWS_BUILD_SCRATCH'], '<the build\'s scratch folder>')
        recorded = deck_explorer.record(workspace, menu, spec['contexts'], at_home, status_tool)
        if 'forms' in spec:
            # The relay's own dialogs (the Unpair question, the New pair window form), recorded and answered Cancel.
            from wb_relay import pickers
            forms = deck_explorer.record_relay_forms(pickers, spec['forms']['pane'])
            recorded['forms'] = json.loads(at_home(json.dumps(forms, ensure_ascii=False)))
        print(json.dumps(recorded, ensure_ascii=False))
    elif task == 'menu':
        workspace = load_staged('workspace', share / 'workspace.py')
        import menu
        facts = menu.gather(workspace, spec['pane'], models=False)
        facts['models'] = {'claude': [], 'codex': []}
        tree, shapes = {}, set()
        for path in sorted(menu.paths(facts)):
            shape = re.sub(r'%\d+', '%', re.sub(r'n~[a-z]+~default~default', 'n~', path))
            built = menu.build(path, facts)
            tree[path] = {'title': built.title, 'back': built.back, 'shape': shape, 'new_shape': shape not in shapes,
                          'rows': [None if row is None else {'label': row.label, 'dim': row.dim, 'go': row.go,
                                                             'do': row.do} for row in built.all_rows()]}
            shapes.add(shape)
        print(json.dumps(tree))
    elif task == 'question':
        # agent-pair's own question box, with the arguments its relay controls pass when four agents are unpaired.
        from wb_relay import pickers
        pickers.dialog('--question', '--width=440', '--default-cancel', *pickers.unpair_confirm('four'))
        print('{}')
    else:
        raise SystemExit(f'unknown inside task {task}')


def load_staged(name, path):
    import importlib.util
    found = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(found)
    sys.modules[name] = module
    found.loader.exec_module(module)
    return module


class Clock:
    """time, except strftime('%H:%M') answers the sample time (strip_lines stamps each line with the clock)."""

    def __init__(self, hhmm):
        self.hhmm = hhmm

    def strftime(self, fmt, *rest):
        return self.hhmm if fmt == '%H:%M' and not rest else time.strftime(fmt, *rest)

    def __getattr__(self, name):
        return getattr(time, name)


def relay_texts():
    """Every relay text the deck shows, from the relay's own code: the golden texts, a pair's trace and a four-agent
    chain through a real version-3 journal, each delivery with its strip line."""
    sys.path.insert(0, str(REPO / 'tests/relay/legacy_golden'))
    sys.path.insert(0, str(REPO / 'tests/relay/legacy_split'))
    import golden_render
    import conformance_engines
    import relay_loader
    golden = golden_render.render()
    ap, v3 = conformance_engines.legacy_modules()
    views = relay_loader.owner(ap, 'strip_lines')

    def strip(hhmm, text, tone='', detail='', message='', for_you=False):
        saved, views.time = views.time, Clock(hhmm)
        try:
            return views.strip_lines(text, tone, detail, message, columns=10 ** 6, for_you=for_you)[0]
        finally:
            views.time = saved

    # The two lines a relay of four adds when the auditor leaves a note and asks a question, in its own format.
    extra = {'note': strip('21:40', 'Note for you from the auditor', '', '', 'The PDF header repeats on every page; I kept it.',
                           for_you=True),
             'question': strip('21:42', 'The auditor asks you a question', 'problem', '', FOUR_QUESTION.split('\n')[0],
                               for_you=True)}
    return {'golden': golden, 'pair': pair_trace(golden, strip), 'four': four_chain(v3['policy'], strip),
            'four_extra': extra}


FOUR = ('orchestrator', 'researcher', 'auditor', 'coder')


def sections(text):
    """A golden file of several texts ('### title' above each) as {title: text}."""
    found, title = {}, None
    for line in text.split('\n'):
        if line.startswith('### '):
            title = line[4:]
            found[title] = []
        elif title is not None:
            found[title].append(line)
    return {key: '\n'.join(value).strip('\n') for key, value in found.items()}


def pair_trace(golden, strip):
    """A pair at work: the relay's own framing of each message (golden pair-messages) and the strip line its
    pair_policy writes for it (who → whom, what · size)."""
    messages = sections(golden['pair-messages.txt'])
    steps = [('20:02', None, None, 'Coder is ready.', '', ''),
             ('20:03', None, None, 'You messaged the orchestrator.', '', ''),
             ('20:05', 'orchestrator', 'coder', 'Orchestrator → Coder', 'round 2', messages['instruction']),
             ('20:31', 'coder', 'orchestrator', 'Coder → Orchestrator', 'update', messages['update']),
             ('20:40', 'coder', 'orchestrator', 'Coder → Orchestrator', 'round 2', messages['report']),
             ('20:44', 'orchestrator', None, '✓ Finished: the orchestrator ended the relay with PAIR-DONE.', 'done', '')]
    trace = []
    for hhmm, sender, receiver, said, what, text in steps:
        if receiver:
            body = text.split('\n\n', 1)[-1]
            line = strip(hhmm, said, '', f'{what} · {len(body):,} chars', body[:300])
        else:
            line = strip(hhmm, said, 'done' if what == 'done' else '')
        trace.append({'at': hhmm, 'from': sender, 'to': receiver, 'text': text, 'strip': line,
                      'word': 'PAIR-DONE' if what == 'done' else ''})
    return trace


CHAIN = [  # (minutes after 21:00, role, its reply). Modelled on a real night; every word here is synthetic.
    # {held}: the request this agent holds; {issued}: the request it gave out (numbers come from the journal).
    (4, 'orchestrator', 'PAIR-REQUEST researcher\nWhich PDF library fits what the reports page already uses? '
                        'Compare the two the project could load.'),
    (12, 'researcher', 'PAIR-FYI orchestrator #{held}\nOne library checked: it draws tables but no page breaks. Trying '
                       'the second now.\n---\nPAIR-WAIT #{held} 10m'),
    (13, 'orchestrator', 'Noted.\nPAIR-NOTHING'),
    (24, 'researcher', 'PAIR-REPLY #{held}\nUse the library already in the project: it covers tables and page breaks, '
                       'so nothing new is installed.'),
    (31, 'orchestrator', 'PAIR-HANDOFF\nPlan: 1. CSV export with a test for each column. 2. PDF export with the '
                         'library already in the project. Check each against the reports page.'),
    (33, 'auditor', 'PAIR-REQUEST coder 40m\nStep 1: add the CSV export and a test for each column, then run the '
                    'full suite.'),
    (36, 'coder', 'PAIR-WAIT #{held} 40m'),
    (78, 'coder', 'PAIR-FYI auditor #{held}\nThe CSV export is in and all six column tests pass.'),
    (81, 'auditor', 'PAIR-ACCEPT #{issued}\nChecked: the CSV matches the reports page, column by column.\n---\n'
                    'PAIR-RESULT\nStep 1 is done and checked; step 2 (PDF) is next in a new plan.'),
    (82, 'auditor', 'PAIR-RESULT #{held}'),
    (85, 'orchestrator', 'PAIR-DONE\nThe CSV export is in and checked.'),
]


def hhmm(minutes):
    return f'{21 + minutes // 60:02d}:{minutes % 60:02d}'


CHAIN_START = 1_800_000_000.0   # the journal's clock at 21:00 in the sample chain
SENT_KIND = {'PAIR-REQUEST': 'request', 'PAIR-REPLY': 'reply', 'PAIR-FYI': 'fyi', 'PAIR-HANDOFF': 'plan',
             'PAIR-RESULT': 'result'}


def word_outcome(word, outcome):
    """(where it went, in words; the journal's outcome kind) for one word of a turn, from the journal's outcomes."""
    kinds = {o.get('what') for o in outcome}
    if word in SENT_KIND:
        sent = [o for o in outcome if o.get('what') == 'sent' and o.get('kind') == SENT_KIND[word]]
        if sent:
            return '; '.join(f'to the {o["to"]} as {o["kind"]} #{o["number"]}' + (f', closing #{o["closes"]}' if
                                                                                  o.get('closes') else '') for o in sent), 'sent'
        if 'held' in kinds:
            return 'held: the relay lists the open work and asks to confirm', 'held'
        return None
    if word == 'PAIR-WAIT':
        wait = next((o for o in outcome if o.get('what') == 'waiting'), None)
        return (f'nobody; the relay wakes it at {hhmm(int((wait["due"] - CHAIN_START) // 60))}', 'waiting') if wait else None
    if word == 'PAIR-NOTHING' and 'quiet' in kinds:
        return 'nobody: nothing is sent', 'quiet'
    if word == 'PAIR-ACCEPT':
        accepted = [o for o in outcome if o.get('what') == 'accepted']
        if accepted:
            return 'nobody; ' + ', '.join(f'#{o["number"]}' for o in accepted) + ' closes as accepted', 'accepted'
        return ('held with the result, then applied with it', 'held') if 'held' in kinds else None
    if word == 'PAIR-DONE' and 'done' in kinds:
        return 'nobody: the relay ends', 'done'
    return None


def four_chain(policy, strip):
    """The four-agent sample chain through a real version-3 journal (the same Relay4 a relay of four runs): each
    agent's turn is a synthetic reply; what the relay types to the receiver (bracket, words, relay line) and the strip
    line are the journal's and the strip's own. A wake-up for a PAIR-WAIT comes from the journal's own clock."""
    clock = [1_800_000_000.0]
    journal = policy.Relay4(':memory:', {role: f'Agent {i}' for i, role in enumerate(FOUR, 1)}, now=lambda: clock[0])
    journal.setup({}, task=TASK)
    for role in FOUR:
        journal.agent_ready(role)
    events, start, seen = [], clock[0], 0

    def deliveries(at):
        """Messages the journal queued since the last look, as the relay types them."""
        nonlocal seen
        rows = journal.rows('SELECT id FROM messages WHERE id > ? ORDER BY id', (seen,))
        for row in rows:
            seen = row['id']
            message = journal.message(row['id'])
            if message['kind'] == 'setup' or message['state'] == 'dropped':
                continue
            events.append({'id': row['id'], 'at': hhmm(at), 'kind': message['kind'], 'from': message['sender'],
                           'to': message['to_role'], 'what': message['what'], 'request': message['request']})

    deliveries(0)
    for minutes, role, template in CHAIN:
        clock[0] = start + minutes * 60
        journal.tick({})
        deliveries(minutes)
        held, issued = journal.held(role), journal.issued(role)
        text = template.format(held=held[-1]['id'] if held else '', issued=issued[-1]['id'] if issued else '')
        message = journal.in_flight(role) or journal.next_message(role)
        if message:
            journal.mark(message['id'], 'typed')
            typed = journal.compose(message['id'])
            line = journal.footer(message['id'], big=False)
            if line:
                typed += f'\n\n[relay → {role}] ' + line
            journal.mark(message['id'], 'started')
            event = next(e for e in events if e.get('id') == message['id'])
            body = typed.split('\n\n', 1)[-1]
            who = {'relay': 'Relay', 'human': 'You'}.get(event['from'], event['from'].title())
            what = (event['what'] or event['kind']).split(' · ')[0]
            event.update(typed=typed, footer=line, delivered=hhmm(minutes),
                         strip=strip(hhmm(minutes), f'{who} → {role.title()}', '', f'{what} · {len(body):,} chars',
                                     body[:300]))
        outcome = journal.turn_ended(f'e{minutes}', role, 'relay', text, answering=message['id'] if message else None)
        events.append({'turn': True, 'at': hhmm(minutes), 'role': role, 'reply': text,
                       'words': re.findall(r'^(PAIR-[A-Z]+)', text, re.M),
                       'outcome': [{k: v for k, v in o.items() if isinstance(v, (str, int, float, bool, type(None)))}
                                   for o in (outcome if isinstance(outcome, list) else [])]})
        deliveries(minutes)
    life = journal.get('life')
    journal.db.close()
    return {'events': events, 'life': life}


def relay_fixture(spec):
    """A relay folder as the relay keeps it (config, status, relay.ansi, relay.log, conversation.md, notes.md) and the
    pane options it sets, with its own relay_title(), relay_label() and relay_split(). The folders down to it are
    opened (and made when missing) through descriptors without following a link, the folder itself is made new, and
    each file in it is created exclusively (open_chain(), fresh_folder(), write_new()), so nothing is made or written
    through a link or into a folder the build did not make."""
    from wb_relay import panes as relay_panes
    from wb_relay import views
    directory = Path(spec['dir'])
    try:
        relays = open_chain(Path.home(), RELAY_CHAIN)
        try:
            folder = fresh_folder(relays, directory.name)
        finally:
            os.close(relays)
    except OSError as problem:
        print(f'build.py --inside fixture: refusing: fixture: {directory} cannot be made without following a link or '
              f'writing into a folder already there ({problem})', file=sys.stderr, flush=True)
        sys.exit(2)
    try:
        return write_relay_fixture(spec, directory, folder, relay_panes, views)
    finally:
        os.close(folder)


def write_relay_fixture(spec, directory, folder, relay_panes, views):
    members = tuple(spec['members'])
    asked = time.mktime(time.strptime(time.strftime('%Y-%m-%d') + ' 21:42', '%Y-%m-%d %H:%M'))
    status = dict(spec['status'])
    if status.get('question'):
        status['question'] = dict(status['question'], asked=asked)
    config = {'shape': spec['shape'], 'number': 1, 'joined': True, 'order': list(members), 'panes': spec['panes'],
              'relay_pane': spec['relay_pane'], 'relay_position': 'bottom', 'folder': spec['folder'],
              'id': directory.name, 'roles': {role: {'name': spec['names'][role], 'label': spec['names'][role],
                                                     'agent': spec['agents'][role], 'attached': True} for role in members}}
    if spec['shape'] == 'four':
        config['protocol'] = 3
    write_new(folder, 'config.json', json.dumps(config, indent=2))
    write_new(folder, 'status.json', json.dumps(status, indent=2))
    write_new(folder, 'relay.ansi', ''.join(line + '\n' for line in spec['strip']))
    write_new(folder, 'relay.log', ''.join(plain(line) + '\n' for line in spec['strip']))
    write_new(folder, 'conversation.md', spec['conversation'])
    if spec.get('notes'):
        today = time.strftime('%Y-%m-%d')
        write_new(folder, 'notes.md', ''.join(f'- {today} {at} · {who}: {text}\n' for at, who, text in spec['notes']))
    word, _ = views.relay_label(status, members)
    flag = '⏻ PC off when done' if status.get('shutdown') else ''
    amber = '#{:02x}{:02x}{:02x}'.format(*views.AMBER)
    lit = views.TIMES.sub(lambda m: '#[fg=#{:02x}{:02x}{:02x}]{}#[fg={}]'.format(*views.BLUE, m[0], amber), flag)
    return {'relay_title': views.relay_title(1, [(role, spec['names'][role]) for role in members]), 'relay_word': word,
            'flag': flag, 'flag_lit': lit, 'split': relay_panes.relay_split('bottom', spec['panes']['orchestrator'], None)}


# --- tmux scenes -----------------------------------------------------------------------------------------------------

def screen_lines(*lines):
    """A stand-in agent screen, painted with the palette's own painter."""
    return '\n'.join(lines) + '\n'


AGENT_SCREENS = {
    'working': screen_lines('', palette.ansi('✻ Updating the header…', base=palette.TEXT) + palette.ansi(
        ' (esc to interrupt)', base=palette.SIDE, bold=False), palette.ansi('  ⎿ edited src/app.js', base=palette.SIDE,
                                                                             bold=False), '', palette.ansi('›', base=palette.SIDE)),
    'ready': screen_lines('', palette.ansi('›', base=palette.SIDE)),
    'finished': screen_lines('', palette.ansi('Done: the CSV export and its tests are in place.', base=palette.TEXT), '',
                             palette.ansi('›', base=palette.SIDE)),
    'asks': screen_lines('', palette.ansi('Allow edits to tests/export.test.js?', base=palette.TEXT),
                         palette.ansi('  1. Yes   2. No', base=palette.SIDE, bold=False)),
    'directory': screen_lines(palette.ansi('~/projects/demo-site', base=palette.TEXT), '',
                              *[palette.ansi(name, base=palette.TIME) for name in ('src/', 'docs/', 'tests/')],
                              *[palette.ansi(name, base=palette.TEXT) for name in ('index.html', 'package.json',
                                                                                   'README.md', 'styles.css')],
                              '', palette.ansi('(stand-in: the real pane is Yazi)', base=palette.SIDE, bold=False)),
}
STAND_IN = '''import os, sys
sys.stdout.write(open(sys.argv[1], encoding="utf-8").read())
sys.stdout.flush()
os.execv("/usr/bin/sleep", [sys.argv[2], "infinity"])
'''


# The relay's tabs in the captured relay of four: each capture and the tmux window it shows (its name on the tab strip).
TAB_WINDOWS = (('tab-log', 'Relay log 1'), ('tab-conversation', 'Conversation 1'), ('tab-usage', 'Resources'),
               ('tab-jobs', 'Agent jobs'))


class Scenes:
    """The Workspace scenes on the private inner server, their outer clients, and the captures."""

    def __init__(self, stage, texts):
        self.s, self.texts = stage, texts
        self.conf = stage.home / '.config/tmux/workspace.conf'
        self.solo_conf = stage.home / '.config/tmux/agent-terminal.conf'
        self.outer_conf = stage.scratch / 'outer.conf'
        self.outer_conf.write_text('set -g status off\nset -sg escape-time 0\n')
        self.captures, self.panes, self.titles, self.relays = {}, {}, {}, {}
        self.agents, self.teams = {}, {}   # pane: (its name, its agent); a running relay: {role: (name, agent)}
        demo = stage.demo
        for rel in ('src', 'docs', 'tests', '.git'):
            (demo / rel).mkdir(parents=True, exist_ok=True)
        for rel in ('src/app.js', 'src/report.js', 'index.html', 'package.json', 'README.md', 'styles.css'):
            (demo / rel).write_text('')
        for other in ('projects/notes', 'projects/recipes-app', 'dotfiles'):
            (stage.home / other).mkdir(parents=True, exist_ok=True)
        folder = stage.scratch / 'screens'
        folder.mkdir()
        self.screens = {}
        for name, text in AGENT_SCREENS.items():
            (folder / name).write_text(text)
            self.screens[name] = folder / name
        (stage.scratch / 'standin.py').write_text(STAND_IN)

    def standin(self, kind, which):
        return shlex.join([sys.executable, str(self.s.scratch / 'standin.py'), str(self.screens[which]), kind])

    def tm(self, *args, check=True):
        return self.s.tm(self.s.inner, *args, check=check)

    def session(self, name, command, label, width=160, height=44):
        self.s.tm(self.s.inner, 'new-session', '-d', '-s', name, '-x', width, '-y', height, '-c', self.s.demo, command,
                  conf=self.conf)
        first = self.tm('list-panes', '-t', name, '-F', '#{pane_id}').stdout.split()[0]
        for option, value in (('destroy-unattached', 'off'), ('@workspace_label', label),
                              ('@workspace_key', uuid.uuid4().hex), ('@workspace_path', str(self.s.demo))):
            self.tm('set-option', '-t', name, option, value)
        return first

    def split(self, target, command, *flags):
        return self.tm('split-window', '-P', '-F', '#{pane_id}', '-t', target, *flags, '-c', self.s.demo,
                       command).stdout.strip()

    def options(self, pane, **values):
        for key, value in values.items():
            self.tm('set-option', '-p', '-t', pane, '@' + key, value)

    def agent(self, pane, number, kind, state):
        self.options(pane, name=f'Agent {number}', workspace_agent=kind, workspace_status=state)
        self.tm('set-option', '-p', '-t', pane, 'allow-passthrough', 'on')

    def grid(self, name, label, kinds, states, screens):
        """Agents 1..n, each split from the last so tmux's tiled layout puts them in reading order."""
        panes = [self.session(name, self.standin(kinds[0], screens[0]), label)]
        for kind, screen in zip(kinds[1:], screens[1:]):
            panes.append(self.split(panes[-1], self.standin(kind, screen), '-h'))
        self.tm('select-layout', '-t', name, 'tiled' if len(panes) > 2 else 'even-horizontal')
        for number, (pane, kind, state) in enumerate(zip(panes, kinds, states), 1):
            self.agent(pane, number, kind, state)
            self.agents[pane] = (f'Agent {number}', kind)
        self.tm('select-pane', '-t', panes[0])
        return panes

    def build(self):
        self.panes['ws1'] = self.grid('ws1', 'Workspace 1', ['claude'], ['Working'], ['working'])
        self.panes['ws2'] = self.grid('ws2', 'Workspace 2', ['claude', 'codex'], ['Working', 'Ready'], ['working', 'ready'])
        self.panes['ws3'] = self.grid('ws3', 'Workspace 3', ['claude', 'codex', 'claude'], ['Working', 'Ready', 'Finished'],
                                      ['working', 'ready', 'finished'])
        ws4 = self.grid('ws4', 'Workspace 4', ['claude', 'codex', 'claude', 'codex'],
                        ['Working', 'Ready', 'Finished', 'Permission required'], ['working', 'ready', 'finished', 'asks'])
        # The Directory column as the Workspace opens it (split -hbf -l 24%), with a stand-in in place of Yazi.
        directory = self.split(ws4[0], self.standin('yazi', 'directory'), '-hbf', '-l', '24%')
        self.options(directory, name='Directory')
        self.tm('select-pane', '-t', ws4[0])
        self.panes['ws4'], self.panes['directory'] = ws4, directory
        # The running pair and four hold the teams the guided walks choose (Agent 1 Claude, then Codex, Claude, Codex),
        # so the end of a walk shows the team it chose (decision: plain-and-true-views).
        self.relay('pair', 'Workspace 5', ('orchestrator', 'coder'), ['claude', 'codex'], ['Finished', 'Working'],
                   ['working', 'ready'])
        self.relay('four', 'Workspace 6', FOUR, ['claude', 'codex', 'claude', 'codex'],
                   ['Working', 'Finished', 'Finished', 'Working'], ['working', 'finished', 'finished', 'working'])

    def relay(self, name, label, roles, kinds, states, screens):
        """A relay of two or four: its folder from the relay's own functions, the pane options it sets, and the strip
        along the bottom (showing relay.ansi, which holds the very lines the strip printed)."""
        panes = self.grid(name, label, kinds, states, screens)
        self.teams[name] = {role: self.agents[pane] for role, pane in zip(roles, panes)}
        four = len(roles) == 4
        source = self.texts['four']['events'] if four else self.texts['pair']
        strip = [e['strip'] for e in source if e.get('strip')]
        if four:
            strip += [self.texts['four_extra'][key] for key in ('note', 'question')]
        talk = conversation(self.texts, four)
        spec = {'shape': 'four' if four else 'pair', 'dir': str(self.s.home / '.local/state/agent-pair/pairs' /
                                                                f'{name}-relay'),
                'folder': str(self.s.demo), 'members': roles, 'panes': dict(zip(roles, panes)), 'relay_pane': 'pending',
                'names': {role: f'Agent {i}' for i, role in enumerate(roles, 1)}, 'agents': dict(zip(roles, kinds)),
                'strip': strip, 'conversation': talk,
                # 'release': the release a running relay keeps, said in its controls as information (a sample).
                'status': ({'shape': 'four', 'mode': 'running', 'phase': 'build', 'life': 'running', 'notes': 2,
                            'release': 'v4.1.1',
                            # Mail that waits, counted (decision: mail-that-waits-is-shown; a sample).
                            'mail_waiting': {'orchestrator': {'queued': 1, 'paused': 0, 'attempted': 0,
                                                              'kinds': {'reply': 1}, 'why': 'your turn in progress'}},
                            'open': [{'kind': 'plan'}], 'holds': {'auditor': ['plan #5']}, 'shutdown': True,
                            'question': {'text': FOUR_QUESTION, 'by': 'auditor', 'id': 1},
                            'questions': [{'by': 'auditor', 'text': FOUR_QUESTION.split('\n')[0]}]} if four else
                           {'mode': 'running', 'round': 2, 'ball': 'coder', 'open_round': 2,
                            'orchestrator_ready': True, 'coder_ready': True}),
                'notes': [('21:12', 'Researcher', 'Two people asked for Excel; a CSV opens there, so no separate format.'),
                          ('21:40', 'Auditor', 'The PDF header repeats on every page; I kept it for now.')] if four else []}
        found = self.s.inside('fixture', spec)
        directory = Path(spec['dir'])
        strip_pane = self.split(panes[0], shlex.join(['bash', '-c', f'cat {shlex.quote(str(directory / "relay.ansi"))};'
                                                      ' exec sleep infinity']),
                                *[a for a in found['split'] if a not in ('-t', panes[0])])
        config = read_record(directory / 'config.json')
        config['relay_pane'] = strip_pane
        replace_file(directory / 'config.json', json.dumps(config, indent=2).encode())
        for role, pane in zip(roles, panes):
            self.options(pane, pair_dir=str(directory), pair_role=role, role_label=role.title(), relay_no='1')
        self.options(strip_pane, name='Relay', pair_dir=str(directory), relay_no='1', relay_title=found['relay_title'],
                     workspace_status=found['relay_word'])
        if found['flag']:
            self.options(strip_pane, pair_flag=found['flag'], pair_flag_lit=found['flag_lit'])
        self.tm('select-pane', '-t', panes[0])
        self.panes[name], self.relays[name] = panes, {'dir': directory, 'strip': strip_pane}

    def attach(self):
        s = self.s
        solo = (f'env -u TMUX -u TMUX_PANE TERM=xterm-256color tmux -L {s.solo} -f {shlex.quote(str(self.solo_conf))} '
                f'new-session -s solo -c {shlex.quote(str(s.demo))} {shlex.quote(self.standin("claude", "working"))}')
        s.tm(s.outer, 'new-session', '-d', '-s', 'solo', '-x', 120, '-y', 26, solo, conf=self.outer_conf)
        for scene in ('ws1', 'ws2', 'ws3', 'ws4', 'pair', 'four'):
            s.tm(s.outer, 'new-session', '-d', '-s', scene, '-x', 160, '-y', 44,
                 f'env -u TMUX -u TMUX_PANE TERM=xterm-256color tmux -L {s.inner} attach -t {scene}', conf=self.outer_conf)
        self.wait('solo', 'Updating')
        for scene in ('ws1', 'ws2', 'ws3', 'ws4', 'pair', 'four'):
            self.wait(scene, 'Agent 1')
        time.sleep(0.5)

    def capture(self, scene):
        return self.s.tm(self.s.outer, 'capture-pane', '-e', '-p', '-N', '-t', scene).stdout

    def wait(self, scene, needle, gone=False, timeout=8.0):
        deadline = time.monotonic() + timeout
        while time.monotonic() < deadline:
            if (needle in plain(self.capture(scene))) != gone:
                return True
            time.sleep(0.15)
        raise RuntimeError(f'{scene}: {needle!r} {"still shown" if gone else "never shown"}')

    def keep(self, cid, scene, producer, title=''):
        text = self.capture(scene)
        self.captures[cid] = {'text': text, 'title': title, 'producer': producer}
        say('captured', cid)

    def client(self, scene, sock=None):
        return self.s.tm(sock or self.s.inner, 'list-clients', '-t', scene, '-F', '#{client_name}').stdout.split()[0]

    def box(self, pane):
        return [int(v) for v in self.tm('display-message', '-p', '-t', pane,
                                        '#{pane_left} #{pane_top} #{pane_width} #{pane_height}').stdout.split()]

    def mouse(self, scene, x, y, button=2, motion=False):
        """Mouse bytes into the inner client (0-based cell): an SGR press and release, or a pointer move."""
        def send(sequence):
            self.s.tm(self.s.outer, 'send-keys', '-t', scene, '-H', *(f'{b:02x}' for b in sequence.encode()))
        if motion:
            send(f'\x1b[<35;{x + 1};{y + 1}M')
            return
        send(f'\x1b[<{button};{x + 1};{y + 1}M')
        time.sleep(0.05)
        send(f'\x1b[<{button};{x + 1};{y + 1}m')

    def escape(self, scene):
        self.s.tm(self.s.outer, 'send-keys', '-t', scene, 'Escape')
        time.sleep(0.3)

    def ctx(self, scene, pane, dx=10, dy=4):
        left, top, _, _ = self.box(pane)
        return f'{self.client(scene)},{left + dx},{top + dy}'

    def control(self, *args, env=None):
        return self.s.run([self.s.home / '.local/bin/workspace-control', *args], env=env)

    def shoot(self):
        """Every tmux view: scenes, tabs and right-click menus."""
        s, T = self.s, self.titles
        self.s.inside('titles')
        for scene in ('ws1', 'ws2', 'ws3', 'ws4', 'pair', 'four'):
            T[scene] = self.tm('show-option', '-v', '-t', scene, '@workspace_title', check=False).stdout.strip()
        T['solo'] = ''
        self.attach()
        # The relay's tabs, through the menu's own actions (relay/read/log, relay/read/conversation, usage, jobs).
        four = self.panes['four'][0]
        ctx = self.ctx('four', four)
        for action in ('relay/read/log', 'relay/read/conversation') + (('usage', 'jobs') if s.sandbox else ()):
            self.control('menu-do', four, ctx, action)
        self.tm('select-window', '-t', 'four:0')
        for scene in ('ws1', 'ws2', 'ws3', 'ws4', 'pair', 'four'):
            self.wait(scene, ' is a tab: ', gone=True, timeout=9)
        self.keep('solo', 'solo', 'payload/workspace/tmux/agent-terminal.conf: an agent in a plain terminal')
        for scene in ('ws1', 'ws2', 'ws3', 'ws4'):
            self.keep(scene, scene, 'payload/workspace/tmux/workspace.conf pane-border-format; stand-in panes', T[scene])
        self.keep('pair', 'pair', 'workspace.conf labels; relay options from wb_relay.views relay_title/relay_label', T['pair'])
        self.keep('four', 'four', 'the same, four agents; tab strip from workspace.conf and workspace-tabs.sh', T['four'])
        for cid, window in TAB_WINDOWS:
            if not s.sandbox and cid in ('tab-usage', 'tab-jobs'):
                continue
            self.tm('select-window', '-t', f'four:{window}')
            time.sleep(1.2 if cid in ('tab-usage', 'tab-jobs') else 0.5)
            self.keep(cid, 'four', {'tab-log': 'agent-pair view DIR log --follow (workspace relay_view)',
                                    'tab-conversation': 'agent-pair view DIR conversation --follow',
                                    'tab-usage': 'workspace resources("usage"): htop and watch nvidia-smi, sandboxed',
                                    'tab-jobs': 'workspace resources("jobs"): watch --color agent-budget, sandboxed'}[cid],
                      T['four'])
        self.tm('select-window', '-t', 'four:0')
        time.sleep(0.4)
        # Right-click on "src/app.js" in Agent 1: the first list opens with "Open app.js" on top.
        lines = plain(self.capture('ws2')).split('\n')
        row = next(i for i, line in enumerate(lines) if 'src/app.js' in line)
        self.mouse('ws2', lines[row].index('src/app.js') + 4, row)
        self.wait('ws2', 'Close pane')
        time.sleep(0.3)
        self.keep('menu-first', 'ws2', 'menu.py master() via the MouseDown3Pane binding and display-menu', T['ws2'])
        lines = plain(self.capture('ws2')).split('\n')
        row = next(i for i, line in enumerate(lines) if 'Pairing agents' in line)
        self.mouse('ws2', lines[row].index('Pairing agents') + 2, row, motion=True)
        time.sleep(0.4)
        self.keep('menu-hover', 'ws2', 'menu-selected-style in workspace.conf', T['ws2'])
        self.escape('ws2')
        left, top, _, _ = self.box(self.relays['four']['strip'])
        self.mouse('four', left + 20, top + 1)
        self.wait('four', 'Pause relay')
        time.sleep(0.3)
        self.keep('menu-relay', 'four', 'menu.py relay_master()', T['four'])
        self.escape('four')
        left, top, _, _ = self.box(self.panes['directory'])
        self.mouse('ws4', left + 4, top + 6)
        self.wait('ws4', 'Close pane')
        time.sleep(0.3)
        self.keep('menu-directory', 'ws4', 'menu.py master() for the Directory', T['ws4'])
        self.escape('ws4')
        self.mouse('solo', 30, 4)
        self.wait('solo', 'Copy everything')
        time.sleep(0.3)
        self.keep('menu-solo', 'solo', "agent-terminal.conf's own right-click menu")
        lines = plain(self.capture('solo')).split('\n')
        row = next(i for i, line in enumerate(lines) if 'Close agent' in line)
        # A menu opened with -O picks the row the pointer last moved over: move there, then click.
        self.mouse('solo', lines[row].index('Close agent') + 2, row, motion=True)
        time.sleep(0.1)
        self.mouse('solo', lines[row].index('Close agent') + 2, row, button=0)
        self.wait('solo', 'End this terminal session?')
        time.sleep(0.3)
        self.keep('menu-solo-close', 'solo', "agent-terminal.conf's confirmation step")
        self.escape('solo')


def sample_workspaces(home):
    """Three closed workspaces (2 hours, 26 hours and 5 days ago, the second pinned) and four recent folders under ~/projects, for the
    Workspaces list and New workspace: the menu explorer records them and the dialogs photograph them."""
    saved = home / '.local/state/workspace/workspaces'
    saved.mkdir(parents=True, exist_ok=True)
    now = time.time()
    pinned = []
    for folder, ago in (('projects/notes', 2 * 3600), ('dotfiles', 26 * 3600), ('projects/recipes-app', 5 * 86400)):
        key = uuid.uuid4().hex
        (saved / f'{key}.json').write_text(json.dumps({'key': key, 'folder': str(home / folder), 'windows': [],
                                                       'closed': now - ago}))
        pinned += [key] if folder == 'dotfiles' else []
    # dotfiles is pinned: its row has the star, and the list's fourth button reads Pin or Unpin by the chosen row.
    (home / '.local/state/workspace/pinned.json').write_text(json.dumps(pinned))
    (home / '.local/state/workspace/projects.json').write_text(json.dumps({'projects': [
        {'path': str(home / p), 'last_opened': now - i}
        for i, p in enumerate(('projects/demo-site', 'projects/notes', 'dotfiles', 'projects/recipes-app'))]}))


FOUR_QUESTION = ('Should the PDF export keep the page header on every page?\n\n'
                 'Keeping it costs one line per page; dropping it makes long tables easier to read.')


def conversation(texts, four):
    """conversation.md as the relay writes it ('### HH:MM:SS · who → whom (what)' then the words)."""
    out = []
    if four:
        for event in texts['four']['events']:
            if event.get('typed'):
                who = {'relay': 'Relay', 'human': 'You'}.get(event['from'], event['from'].title())
                what = (event['what'] or event['kind']).split(' · ')[0]
                out.append(f"### {event['delivered']}:00 · {who} → {event['to'].title()} ({what})\n\n"
                           f"{event['typed'].split(chr(10) * 2, 1)[-1]}\n\n")
    else:
        for event in texts['pair']:
            if event['to']:
                out.append(f"### {event['at']}:00 · {event['from'].title()} → {event['to'].title()}\n\n{event['text']}\n\n")
    return ''.join(out)


# --- dialogs on the build's own virtual display -------------------------------------------------------------------

ROSE_PIXELS = 40   # rose pixels in a dialog's button row that show a button under the pointer


def rose_buttons(image):
    """How many pixels of the palette's rose (a button under the pointer) the dialog's button row holds: its bottom
    fifth, below every rose word of its text."""
    rose = palette.rgb(palette.ROLES['you'])
    raw = image.crop((0, int(image.height * 0.8), image.width, image.height)).tobytes()
    return sum(1 for i in range(0, len(raw), 3) if sum((a - b) ** 2 for a, b in zip(raw[i:i + 3], rose)) < 40 ** 2)


# The dialog program a guided walk runs, in front of the real one: it writes down each spec it is given before the window
# opens, then what came back, so the capture checks the window it is about to answer against evidence of its own.
LISTBOX_WITNESS = """import json, os, subprocess, sys
spec = sys.stdin.read()
log = os.environ['VIEWS_WITNESS_LOG']
with open(log, 'a') as out:
    out.write(json.dumps({'shown': json.loads(spec)}) + '\\n')
done = subprocess.run([sys.executable, os.environ['VIEWS_WITNESS_REAL']], input=spec, text=True, capture_output=True)
with open(log, 'a') as out:
    out.write(json.dumps({'code': done.returncode, 'printed': done.stdout}) + '\\n')
sys.stdout.write(done.stdout)
sys.stderr.write(done.stderr)
sys.exit(done.returncode)
"""


class Dialogs:
    def __init__(self, stage, scenes):
        from PIL import Image
        self.Image, self.s, self.scenes = Image, stage, scenes
        stage.start_display()   # recorded before it starts, its identity once it answers
        say('Xvfb', stage.display)
        auth = stage.x['auth']   # the cookie the display admits: every client of it is given this file
        self.env = dict(stage.env, DISPLAY=stage.display, GDK_BACKEND='x11', GDK_SCALE='2', XAUTHORITY=auth,
                        WORKBENCH_VIRTUAL_DISPLAY=stage.display, XDG_RUNTIME_DIR=str(stage.xruntime))
        self.env.pop('WAYLAND_DISPLAY', None)
        self.xenv = stage.client_env()   # xdotool and ffmpeg: marked, so a stalled one is found
        # The Ubuntu desktop's own interface font, for the staged dialog theme (a virtual display has no settings).
        (stage.home / '.local/share/workspace/dialog-theme/gtk-4.0/settings.ini').write_text(
            '[Settings]\ngtk-font-name=Ubuntu Sans 11\ngtk-application-prefer-dark-theme=1\n')
        self.base = set()
        self.base = set(self.visible())
        self.shots, self.evidence = {}, {}

    def xdo(self, *args):
        return self.s.run(['xdotool', *map(str, args)], env=self.xenv, check=False)

    def visible(self):
        return [w for w in self.xdo('search', '--onlyvisible', '--name', '.*').stdout.split() if w and w not in self.base]

    def geometry(self, window):
        values = dict(line.split('=', 1) for line in self.xdo('getwindowgeometry', '--shell', window).stdout.split())
        return int(values['X']), int(values['Y']), int(values['WIDTH']), int(values['HEIGHT'])

    def grab(self, box):
        full = self.s.scratch / 'grab.png'
        self.s.run(['ffmpeg', '-loglevel', 'error', '-y', '-f', 'x11grab', '-draw_mouse', '0', '-video_size',
                    f'{SCREEN[0]}x{SCREEN[1]}', '-i', self.s.display + '+0,0', '-frames:v', '1', full], env=self.xenv)
        x, y, w, h = box
        left, top = min(max(0, x), SCREEN[0] - 1), min(max(0, y), SCREEN[1] - 1)
        image = self.Image.open(full).convert('RGB').crop((left, top, max(left + 1, min(SCREEN[0], x + w)),
                                                           max(top + 1, min(SCREEN[1], y + h))))
        return image

    def window(self, proc, timeout=15.0):
        deadline = time.monotonic() + timeout
        while time.monotonic() < deadline and proc.poll() is None:
            if self.visible():
                time.sleep(0.7)
                sized = []
                for w in self.visible():
                    try:
                        g = self.geometry(w)
                    except (KeyError, ValueError):
                        continue
                    if g[2] > 80 and g[3] > 80 and g[0] < SCREEN[0] and g[1] < SCREEN[1]:
                        sized.append((g[2] * g[3], w, g))
                if sized:
                    return max(sized)[1:]
            time.sleep(0.1)
        return None

    def gone(self, window, timeout=8.0):
        deadline = time.monotonic() + timeout
        while time.monotonic() < deadline and window in self.visible():
            time.sleep(0.1)
        return window not in self.visible()

    def hovered(self, did, hid, box, fx, fy):
        """The dialog photographed with the pointer at (fx of its width, fy: pixels up from its bottom when negative,
        else a fraction of its height). A button under the pointer must show the palette's rose in the button row
        (rose_buttons()), or the shot is not accepted: the pointer tries a few heights, then the build fails rather than
        publish a picture that says "under the pointer" and shows a button at rest. A row under the pointer only greys,
        so a row's shot is taken as it is."""
        heights = [fy] if fy >= 0 else [fy, fy - 12, fy + 12, fy - 28, fy + 24]
        for height in heights:
            x = box[0] + int(box[2] * fx)
            y = box[1] + box[3] + height if height < 0 else box[1] + int(box[3] * height)
            self.xdo('mousemove', x, y - 3)
            time.sleep(0.15)
            self.xdo('mousemove', x, y)
            time.sleep(0.6)
            image = self.grab(box)
            if hid.startswith('hover-row') or rose_buttons(image) > ROSE_PIXELS:
                return image
        raise RuntimeError(f'dialog {did}: {hid} never showed a rose button under the pointer')

    def take(self, did, command, producer, env=None, hovers=(), picks=(), before=()):
        """Run the real command; photograph its dialog (and hovers); picks: keys that choose the next row at each step
        of a walk inside the same process; before: keys pressed before the first photograph. Escape ends it: in every
        dialog here that is Cancel, so nothing is started, sent or renamed."""
        started = time.monotonic()
        proc = subprocess.Popen([str(a) for a in command], env=env or self.env, stdin=subprocess.DEVNULL,
                                stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
        shots = []
        try:
            for step in range(len(picks) + 1):
                found = self.window(proc)
                if found is None:
                    raise RuntimeError(f'dialog {did} step {step}: no window (exit {proc.poll()}) '
                                       f'{(proc.stderr.read() if proc.poll() is not None else "")[-400:]}')
                window, box = found
                self.xdo('mousemove', box[0] + 14, box[1] + 14)
                self.xdo('windowfocus', window)
                time.sleep(0.9)
                for key in (before if step == 0 else ()):
                    self.xdo('key', key)
                    time.sleep(0.3)
                shots.append((f'{did}-{step + 1}' if picks else did, self.grab(box)))
                for hid, (fx, fy) in (hovers if step == 0 else ()):
                    shots.append((f'{did}-{hid}', self.hovered(did, hid, box, fx, fy)))
                    self.xdo('mousemove', box[0] + 14, box[1] + 14)
                self.xdo('windowfocus', window)
                time.sleep(0.2)
                if step < len(picks):
                    for key in picks[step]:
                        self.xdo('key', key)
                        time.sleep(0.15)
                    self.gone(window)
                else:
                    self.xdo('key', 'Escape')
            proc.wait(timeout=8)
        finally:
            if proc.poll() is None:
                proc.terminate()
                proc.wait(timeout=5)
        for name, image in shots:
            self.shots[name] = {'image': image, 'producer': producer}
        say('dialog', did, len(shots), f'{time.monotonic() - started:.1f}s')

    def walk(self, did, command, producer, expected):
        """A guided walk photographed in the real dialogs of one process: each window is checked against the spec the
        witness wrote down for it (a new window, its title, the row the guide picks) before its photograph and before
        any key; the guide's Downs, then Return, and what came back must be that row; the task step must summarise the
        team; then Escape, so nothing starts. A window that surprises stops the walk before Return (decision:
        plain-and-true-views). expected: [{'title', 'label', 'down'}..., {'title', 'summary'}]."""
        started = time.monotonic()
        log = self.s.scratch / f'{did}-witness.jsonl'
        log.write_text('')
        witness = self.s.scratch / 'listbox-witness.py'
        witness.write_text(LISTBOX_WITNESS)
        env = dict(self.env, WORKSPACE_LISTBOX=str(witness), VIEWS_WITNESS_LOG=str(log),
                   VIEWS_WITNESS_REAL=str(self.s.home / '.local/share/workspace/listbox.py'))
        proc = subprocess.Popen([str(a) for a in command], env=env, stdin=subprocess.DEVNULL,
                                stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
        shots, seen = [], []

        def records():
            return [json.loads(line) for line in log.read_text().splitlines() if line.strip()]

        def stop(n, why):
            raise RuntimeError(f'walk {did} step {n}: {why}; stopped before Return')
        try:
            for n, want in enumerate(expected, 1):
                found = self.window(proc)
                if found is None:
                    stop(n, f'no window (exit {proc.poll()})')
                window, box = found
                # A new process can get the closed window's X id again: the last window is known gone (below), and the
                # witness counts the dialogs opened.
                shown = [r['shown'] for r in records() if 'shown' in r]
                if len(shown) != n:
                    stop(n, f'{len(shown)} dialogs were opened, not {n}')
                spec = shown[-1]
                title = unmarked(spec.get('title') or spec.get('heading') or spec.get('window_title'))
                named = self.xdo('getwindowname', window).stdout.strip()
                if title != want['title'] or named != spec.get('window_title', named):
                    stop(n, f'the window is {named!r} titled {title!r}, not {want["title"]!r}')
                self.xdo('mousemove', box[0] + 14, box[1] + 14)
                self.xdo('windowfocus', window)
                time.sleep(0.9)
                shots.append((f'{did}-{n}', self.grab(box)))
                note = {'shot': f'{did}-{n}', 'window': named, 'title': title}
                if 'summary' in want:
                    said = [unmarked(line) for line in spec.get('facts', [])]
                    missing = [line for line in want['summary'] if line not in said]
                    if missing or not spec.get('fields'):
                        stop(n, f'the task step does not say {missing}')
                    seen.append(dict(note, summary=want['summary']))
                    self.xdo('key', 'Escape')
                    break
                rows = spec.get('rows') or []
                if want['down'] >= len(rows) or unmarked(rows[want['down']][1]) != want['label']:
                    stop(n, f'row {want["down"]} is not {want["label"]!r}: {[unmarked(r[1]) for r in rows]}')
                for key in ['Down'] * want['down'] + ['Return']:
                    self.xdo('key', key)
                    time.sleep(0.15)
                if not self.gone(window):
                    stop(n, 'the window did not close after Return')
                # the window goes before the dialog program has ended and the witness has written what it answered
                deadline = time.monotonic() + 8
                came = [r for r in records() if 'code' in r]
                while len(came) < n and time.monotonic() < deadline:
                    time.sleep(0.1)
                    came = [r for r in records() if 'code' in r]
                if len(came) != n or came[-1]['code'] != 0 or json.loads(came[-1]['printed'])['key'] != rows[want['down']][0]:
                    stop(n, f'the dialog answered {came[-1:]} , not the row {rows[want["down"]][0]!r}')
                seen.append(dict(note, chosen=want['label'], keys=['Down'] * want['down'] + ['Return']))
            proc.wait(timeout=8)
        finally:
            if proc.poll() is None:
                proc.terminate()
                proc.wait(timeout=5)
        if len(seen) != len(expected):
            raise RuntimeError(f'walk {did}: {len(seen)} of {len(expected)} windows were checked')
        for name, image in shots:
            self.shots[name] = {'image': image, 'producer': producer}
        self.evidence[did] = seen
        say('dialog', did, len(shots), f'{time.monotonic() - started:.1f}s')

    def shoot(self, walks):
        sc, s = self.scenes, self.s
        control = s.home / '.local/bin/workspace-control'
        ws4 = sc.panes['ws4'][0]
        ctx = sc.ctx('ws4', ws4)
        bottom = -56   # the answer buttons, in pixels up from the bottom of a 2x window
        # The four-agent walk from its first dialog (the tmux first list is not a window here), with the guide's picks.
        self.walk('walk-four', [control, 'menu', ws4, ctx, 'pairing'],
                  "menu.py dialogs() from the first list's row; the guide's rows picked with Down and Return, each window "
                  'checked against what the dialog program was given', walks['four'])
        self.take('step-agents', [control, 'menu', ws4, ctx, 'agents'], 'menu.py agents_menu() in listbox.py',
                  hovers=(('hover-main', (0.75, bottom)), ('hover-row', (0.5, 0.52))))
        self.take('step-pairing-down', [control, 'menu', ws4, ctx, 'pairing'], 'menu.py pairing_menu(); Down pressed',
                  before=['Down'])
        four = sc.panes['four'][0]
        fctx = sc.ctx('four', four)
        self.take('step-relay', [control, 'menu', four, fctx, 'relay'], 'menu.py relay_menu() for a relay member')
        strip = sc.relays['four']['strip']
        sctx = sc.ctx('four', strip, 4, 1)
        self.take('answer', [control, 'menu-do', strip, sctx, 'relay/answer'], 'menu.py relay_action("answer"), headed()',
                  hovers=(('hover-main', (0.75, bottom)),))
        self.take('notes', [control, 'menu-do', strip, sctx, 'relay/read/notes'], 'menu.py notes_box(), notes_markup()')
        self.take('status', [control, 'menu-do', strip, sctx, 'relay/status'],
                  'menu.py relay_action("status"): agent-pair status in a message box')
        self.take('question', [sys.executable, __file__, '--inside', 'question'],
                  'wb_relay.pickers.dialog("--question") with the arguments its relay controls pass')
        self.take('rename', [control, 'menu-do', ws4, ctx, 'rename'], 'workspace dialog("entry") for Rename')
        self.take('workspaces', [control, 'action', ws4, 'projects'], 'workspace picker(): the Workspaces list',
                  hovers=(('hover-new', (0.62, bottom)),))   # New, the third of four buttons
        self.take('new-workspace', [control, 'menu-do', ws4, ctx, 'new-workspace'], 'workspace new_folder()')
        self.take('new-pair-window', [s.home / '.local/bin/agent-pair', 'new-pair-window', sc.panes['ws2'][0]],
                  'agent-pair new-pair-window: its three boxes, Return taking the row chosen at the start',
                  picks=[['Return'], ['Return']])


# --- the deck ----------------------------------------------------------------------------------------------------------

_SCANS = []


def scans():
    """The repository's own text checks a tracked file meets: the 24-hour clock (scripts/check-clock.py) and the
    publication scan (scripts/public_scan.py, this machine's names)."""
    if not _SCANS:
        import importlib.util
        sys.path.insert(0, str(REPO / 'scripts'))
        import public_scan
        found = importlib.util.spec_from_file_location('check_clock', REPO / 'scripts/check-clock.py')
        clock = importlib.util.module_from_spec(found)
        found.loader.exec_module(clock)
        patterns, allowlist = public_scan.patterns(), public_scan.load_allowlist(REPO)
        _SCANS.append(lambda text: clock.findings_in('index.html', text) + public_scan.scan_text(
            'index.html', 'docs/views/index.html', text, patterns, allowlist))
    return _SCANS[0]


# Photographs whose small areas of a palette colour would otherwise merge with a larger neighbour: in the Workspaces
# list median cut gives the gold star no slot of its own (it came out coral at 40, 56 and 64 colours) and pulls the
# green age towards white. Those palette colours are added to the photograph's own colours, so they stay exact
# (decision: workspaces-kept-and-pinned).
PHOTO_COLOURS = {'workspaces': 56, 'workspaces-hover-new': 56}
PHOTO_KEEP = {'workspaces': (palette.PINNED, palette.AGE_TODAY, palette.AGE_OLDER)}
# Photographs shown as a detail, the dialog's button row only: its height in photographed (2x) pixels from the bottom,
# the 36 px buttons, the 24 px margin under them and a little room above. Its slide says so.
PHOTO_DETAIL = {'workspaces-hover-new': 170}


def png(image, colours=40, keep=()):
    """A 2x photograph as a small PNG (a dark interface keeps its look in a few dozen colours), shown at 1x. keep: palette
    colours added exactly to the ones median cut chooses (then every pixel takes its nearest colour, undithered). Base64
    can spell a word by chance (a 12-hour time between a slash and a plus, a user name between two slashes) that the
    repository's text checks would refuse:
    then one colour fewer gives other bytes."""
    from PIL import Image
    for count in range(colours, colours - 12, -1):
        buffer = io.BytesIO()
        quantized = image.quantize(colors=count - len(keep), method=Image.Quantize.MEDIANCUT)
        if keep:
            chosen = quantized.getpalette()[:3 * (count - len(keep))] + [v for c in keep for v in palette.rgb(c)]
            table = Image.new('P', (1, 1))
            table.putpalette(chosen + chosen[:3] * (256 - count))   # the rest repeats the first colour
            quantized = image.quantize(palette=table, dither=Image.Dither.NONE)
        quantized.save(buffer, 'PNG', optimize=True)
        data = base64.b64encode(buffer.getvalue()).decode()
        if not scans()(data):
            return data, image.width // 2
    raise RuntimeError('every encoding of a picture spells a word the text checks refuse')


def esc(text):
    return html.escape(str(text))


def role_colour(role):
    return palette.ROLES.get(role, palette.TEXT)


def colour_classes():
    """{colour: class} for the palette colours the deck paints words in: a role's colour as w-<role>, the others by
    their palette name. The page's style sheet holds one rule for each, so a painted word costs a short class, not an
    inline style (decision: plain-and-true-views)."""
    found = {}
    for role, colour in palette.ROLES.items():
        found.setdefault(colour.lower(), f'w-{role}')
    for name in ('TIME', 'DONE', 'PROBLEM', 'PAUSED', 'READ', 'TEXT', 'SIDE'):
        found.setdefault(getattr(palette, name).lower(), 'w-' + name.lower())
    return found


COLOUR_CLASS = colour_classes()
deck_explorer.CLASS_OF = COLOUR_CLASS   # the explorer's painted dialog words use the same classes
# One rule per painted colour; g-<role> gives an agent card of the animations its role's colour.
COLOUR_CSS = (''.join(f'.{cls}{{color:{colour}}}' for colour, cls in COLOUR_CLASS.items())
              + ''.join(f'.g-{role}{{--c:{colour}}}' for role, colour in palette.ROLES.items()))


def coloured(tag, colour, inner):
    """inner in a tag of this palette colour: its class, or an inline colour for one the palette does not name."""
    cls = COLOUR_CLASS.get((colour or '').lower())
    return f'<{tag} class="{cls}">{inner}</{tag}>' if cls else f'<{tag} style="color:{colour}">{inner}</{tag}>'


def role_word(role, word=None):
    """A role's word as the terminal shows it, its own colour on a black sample, so a pale role colour still reads on
    the light page (decision: plain-and-true-views). A word that is no role stays in ink."""
    if role not in palette.ROLES:
        return f'<b>{esc(word or role)}</b>'
    return f'<b class="rw w-{role}">{esc(word or role)}</b>'


def painted(text, base=None, you=True):
    """HTML for words painted as the palette paints them in dialogs (role words, you, times). you=False: a text
    addressed to an agent, whose "you" is the agent, not the person."""
    out, last = [], 0
    for start, end, colour in palette.marks(text, you):
        out.append(esc(text[last:start]))
        out.append(coloured('b', colour, esc(text[start:end])))
        last = end
    out.append(esc(text[last:]))
    inner = ''.join(out)
    return coloured('span', base, inner) if base else inner


def tmux_painted(text):
    """HTML for words as the palette paints them in a tmux menu row (palette.tmux(): role words, you and times in their
    colours, not bold)."""
    out, last = [], 0
    for start, end, colour in palette.marks(text):
        out.append(esc(text[last:start]))
        out.append(coloured('span', colour, esc(text[start:end])))
        last = end
    out.append(esc(text[last:]))
    return ''.join(out)


def palette_entries():
    """(name, colour, meaning) for every palette entry, the meaning from its own comment in palette.py."""
    source = (REPO / 'payload/workspace/palette.py').read_text().splitlines()
    found = []
    for line in source:
        simple = re.match(r"^([A-Z_]+) = '(#[0-9a-f]{6})'\s*#\s*(.*)", line)
        role = re.match(r"^\s+'([a-z]+)': '(#[0-9a-f]{6})',\s*#\s*(.*)", line)
        if simple:
            found.append((simple[1], simple[2], simple[3]))
        elif role:
            who = palette.role(role[1])
            person = 'you, the person at the screen' if who and who.person else f'the {role[1]}, wherever it is named'
            found.append((f"ROLE_COLOURS['{role[1]}']", role[2], f'{person} ({role[3]})'))
        elif re.match(r"^BACKGROUND = '", line):
            found.append(('BACKGROUND', palette.BACKGROUND, 'the background: pure black'))
    return found


ZOOM_ROWS, ZOOM_COLUMNS = 3, 14  # how much of the screen around a menu a cropped capture keeps


class Deck:
    def __init__(self, texts, scenes, dialogs, tree, clipboard, memory, v4, explorer, arch, look):
        self.texts, self.sc, self.dg, self.tree, self.clip, self.memory = texts, scenes, dialogs, tree, clipboard, memory
        self.v4, self.explorer, self.arch, self.look = v4, explorer, arch, look
        self.slides, self.views, self.encoded, self.placed = [], {}, {}, set()
        self.v4_default = v4['default']['word'] == '4'

    # ----- building blocks
    def screen(self, cid, label, small=False, cls='', zoom=False, live=None):
        """A captured screen. zoom=True crops it to its menu and the text around it: a whole 160-column screen shrunk
        into half a slide leaves a menu too small to read. live: the attributes of each row of that menu, top to
        bottom (separators left out), which make the rows live (term_html())."""
        c = self.sc.captures[cid]
        groups = ['builder', 'palette', 'workspace'] + (['relay'] if cid in RELAY_VIEWS else []) + (
            ['tabs'] if cid in ('tab-usage', 'tab-jobs') else [])
        self.views.setdefault(cid, {'kind': 'capture', 'producer': c['producer'], 'inputs': groups})
        bar = f'<div class="tbar">{esc(c["title"])}</div>' if c['title'] else ''
        crop, box = None, menu_box(c['text']) if zoom or live is not None else None
        if (zoom or live is not None) and not box:
            raise SystemExit(f'build.py: the {cid} capture shows no menu to crop to')
        if zoom:
            top, left, bottom, right = box
            rows = plain(c['text']).rstrip('\n').split('\n')
            width = max(sum(map(cell_width, row)) for row in rows)
            crop = (max(0, top - ZOOM_ROWS), min(len(rows), bottom + 1 + ZOOM_ROWS),
                    max(0, left - ZOOM_COLUMNS), min(width, right + 1 + ZOOM_COLUMNS))
            cls = f'{cls} zoom'.strip()
        shown = None
        if live is not None:
            shown = (box, {number: attributes for (number, _), attributes in zip(menu_rows_in(c['text'], box), live)})
        return (f'<figure class="screen{" sm" if small else ""} {cls}">{bar}{term_html(c["text"], label, crop, shown)}'
                '</figure>')

    def live_menu(self, cid, label, context=None, menu=None):
        """A zoomed menu capture whose rows are live: under the pointer (or Up and Down) a row turns rose as in tmux.
        context: an explorer place (EXPLORER_PLACES) whose first list menu.py built; each row is checked against the
        row tmux drew, and a click opens the explorer at that row. menu: a menu of agent-terminal.conf
        (solo_menus()) instead; a click says what its row runs. Then a line under it for what a click says."""
        drawn = [words for _, words in menu_rows_in(self.sc.captures[cid]['text'], menu_box(self.sc.captures[cid]['text']))]
        rows = []
        if context:
            page = self.explorer['page']
            step = page['steps'][next(c for c in page['contexts'] if c['id'] == context)['paths']['.']]
            built = [(i, row) for i, row in enumerate(step['r']) if row is not None]
            words = [html.unescape(re.sub(r'<[^>]+>', '', row[0])) for _, row in built]
            if words != drawn:
                raise SystemExit(f'build.py: the {cid} capture shows rows {drawn}, menu.py built {words}')
            # data-go: the place and the row's number in the first list, where a click opens the explorer
            rows = ['class="mr dim"' if row[3] else f'class="mr" data-go="{context} {i}"' for i, row in built]
            producer = (f"menu.py build('.') for the explorer's place {context} (deck_explorer.record), each row checked "
                        f'against the {cid} capture it is laid over; menu-selected-style from workspace.conf')
            say = 'Point at a row: it turns rose, as in tmux. Click it (or Up, Down and Enter) to open the menu explorer there.'
        else:
            built = [row for row in menu['rows'] if row]
            if len(built) != len(drawn) or not all(words.startswith(row[0]) and words.endswith(f'({row[1]})')
                                                   for row, words in zip(built, drawn)):
                raise SystemExit(f'build.py: the {cid} capture shows rows {drawn}, agent-terminal.conf binds {built}')
            rows = [f'class="mr" data-says="{esc(solo_says(row[2]))}"' for row in built]
            producer = (f"agent-terminal.conf's display-menu binding (build.py solo_menus()), each row checked against "
                        f'the {cid} capture it is laid over')
            say = 'Point at a row: it turns rose, as in tmux. Click it (or Up, Down and Enter) to see what it runs.'
        self.views.setdefault(f'live-{cid}', {'kind': 'rendered', 'producer': producer, 'inputs': [
            'builder', 'palette', 'workspace'] + (['relay'] if cid in RELAY_VIEWS else [])})
        return f'{self.screen(cid, label, zoom=True, live=rows)}<p class="cap mnote" aria-live="polite">{esc(say)}</p>'

    def image(self, sid, alt):
        """A photograph's <img>: each picture's bytes once in the page; a later use copies them at load."""
        d = self.dg.shots[sid]
        groups = ['builder', 'palette', 'workspace', 'dialogs'] + (['relay'] if sid in RELAY_VIEWS else [])
        self.views.setdefault(sid, {'kind': 'capture', 'producer': d['producer'], 'inputs': groups})
        picture = d['image']
        if sid in PHOTO_DETAIL:
            picture = picture.crop((0, picture.height - PHOTO_DETAIL[sid], picture.width, picture.height))
        data, width = self.encoded.setdefault(sid, png(picture, PHOTO_COLOURS.get(sid, 40), PHOTO_KEEP.get(sid, ())))
        if sid in self.placed:
            return f'<img alt="{esc(alt)}" width="{width}" data-same="img-{sid}">'
        self.placed.add(sid)
        return f'<img id="img-{sid}" alt="{esc(alt)}" width="{width}" src="data:image/png;base64,{data}">'

    def shot(self, sid, alt, cap=''):
        return (f'<figure class="dlg">{self.image(sid, alt)}' + (f'<figcaption class="cap">{cap}</figcaption>' if cap else '')
                + '</figure>')

    def live_shot(self, sid, alt):
        """A photographed dialog drawn live beside its photograph: the explorer's renderer draws the spec the code gave
        it (LIVE), with its rows and buttons answering the pointer and the keys; Live / Photo switches between them."""
        base = HOVERS.get(sid, sid)
        ref = self.explorer['page']['live'][base]
        kind, *where = LIVE[base]
        producer = (f'menu.py dialogs() for the step {where[1]}: the spec it gives listbox.py' if kind == 'step' else
                    f'menu.py do() for {where[1]}: the dialog spec it gives listbox.py' if kind == 'dialog' else
                    f"wb_relay.pickers: the {where[0]} dialog's spec")
        self.views.setdefault(f'live-{base}', {'kind': 'rendered', 'producer': producer + ', recorded (deck_explorer.py); '
                                               "drawn by the explorer's renderer",
            'inputs': ['builder', 'palette', 'workspace', 'dialogs'] + (['relay'] if base in RELAY_VIEWS else [])})
        return (f'<figure class="dlg live" data-live="{esc(json.dumps(ref))}"><div class="lp" role="group" '
                f'aria-label="show the dialog"><button type="button" class="on" data-v="live" aria-pressed="true">Live'
                f'</button><button type="button" data-v="photo" aria-pressed="false">Photo</button></div><div class="lv" '
                f'tabindex="0" role="group" aria-label="{esc(alt)}, live"></div>{self.image(sid, alt)}</figure>')

    def slide(self, sid, kicker, headline, lead, body, foot, views=(), rendered=()):
        for name, producer, groups in rendered:
            self.views.setdefault(name, {'kind': 'rendered', 'producer': producer,
                                         'inputs': ['builder', 'palette'] + [g for g in groups if g != 'palette']})
        self.slides.append({'id': sid, 'kicker': kicker, 'headline': headline,
                            'views': list(views) + [name for name, _, _ in rendered],
                            'html': f'<section class="slide" id="{sid}" data-kicker="{esc(kicker)}"><header>'
                                    f'<p class="kicker">{esc(kicker)}</p><h2>{headline}</h2><p class="lead">{lead}</p>'
                                    f'</header><div class="body">{body}</div><p class="foot">{foot}</p></section>'})

    def legend(self):
        items = ''.join(f'<span><i style="background:{palette.ROLES[r.id]}"></i>{esc(r.name)}</span>'
                        for r in palette.CATALOGUE)
        return f'<div class="legend">{items}</div>'

    # ----- the story
    def build(self):
        self.title_slide()
        self.workspace_slides()
        self.click_slides()
        self.dialog_slides()
        self.path_slides()
        self.relay_slides()
        self.other_slides()
        self.end_slides()
        return self.page()

    def title_slide(self):
        self.slides.append({'id': 'title', 'kicker': 'Views deck', 'headline': 'Every view of the workbench, made from its own code',
                            'views': [], 'html': None})

    def workspace_slides(self):
        first, close = solo_menus()[:2]
        self.slide('plain-terminal', 'Chapter 1 · One agent', 'In a plain terminal an agent gets one pane and a small menu',
                   'An agent started in an ordinary Ghostty tab runs in a private one-pane tmux: no labels, no strip. '
                   'Right-click gives four actions and Close, which asks first. Point at the menus: they answer as tmux '
                   'does, and a click says what the row runs.',
                   f'<div class="cols2">{self.screen("solo", "an agent in a plain terminal", cls="solo")}<div class="stack">'
                   f'{self.live_menu("menu-solo", "its right-click menu", menu=first)}'
                   f'{self.live_menu("menu-solo-close", "the Close step", menu=close)}</div></div>',
                   'Captured from agent-terminal.conf on a private tmux server; the agent screen is a stand-in (no real agent '
                   'runs). bin/agent-terminal starts it this way. The two menus are cropped to the menu and the text around '
                   'it; their rows are live, read from the display-menu binding in agent-terminal.conf and checked against '
                   'the capture. Nothing a row names is run.',
                   ['solo', 'menu-solo', 'menu-solo-close', 'live-menu-solo', 'live-menu-solo-close'])
        rows = [('ws1', 'One agent: its name and state sit on the pane border',
                 'Every pane is named Agent N. Working is blue, the colour that also marks every time.'),
                ('ws2', 'Two agents: the heavy white border marks the pane you are in',
                 'A new workspace opens with two panes side by side. Ready is grey: the agent waits for you.'),
                ('ws3', 'Three agents: Finished turns green',
                 'Split a pane to add one; it gets the next free number.'),
                ('ws4', 'Four agents in a grid, with the Directory on the left',
                 'Red means the agent needs you, and says what for: here, Permission required. The Directory column '
                 'is Yazi in the real Workspace; here it is a stand-in, because the Yazi snap may write to the real home.')]
        for number, (cid, headline, lead) in enumerate(rows, 1):
            self.slide(f'workspace-{number}', 'Chapter 2 · The Workspace', headline, lead,
                       self.screen(cid, headline),
                       'Captured: payload/workspace/tmux/workspace.conf (pane-border-format) on a private tmux server, '
                       'a client drawn by tmux itself; title bar from refresh_titles(). Agent screens are stand-ins.', [cid])

    def click_slides(self):
        self.slide('right-click', 'Chapter 3 · What happens when you click',
                   'Right-click opens a short first list at the pointer',
                   'It was opened by real mouse bytes on "src/app.js", so its first row offers to open that file. '
                   'Under the pointer a row turns rose: point at the left one, then click a row to follow it in the menu '
                   'explorer. Every other step opens as a dialog in the middle of the screen.',
                   f'<div class="cols2"><div>{self.live_menu("menu-first", "the first list", context="agent2")}</div>'
                   f'{self.screen("menu-hover", "the pointer on Pairing agents", zoom=True)}</div>',
                   'Captured: the MouseDown3Pane binding in workspace.conf runs workspace-control menu, which builds '
                   'menu.py master() and shows it with tmux display-menu. Cropped to the menu and the text around it; the '
                   'whole screen is on the slides before. The left menu\'s rows are live: menu.py\'s rows for this pane, '
                   'checked against the capture; the right one is the capture with the real pointer on a row.',
                   ['menu-first', 'menu-hover', 'live-menu-first'])
        self.slide('right-click-elsewhere', 'Chapter 3 · What happens when you click',
                   'The Directory and the relay strip have first lists of their own',
                   'On the Directory, Paste is drawn faint: it does nothing there. On a relay strip the list holds only '
                   'relay things, the question and the notes for you first.',
                   f'<div class="cols2"><div>{self.live_menu("menu-directory", "the Directory first list", context="directory")}'
                   f'</div><div>{self.live_menu("menu-relay", "the relay strip first list", context="strip4")}</div></div>',
                   'Captured the same way: menu.py master() for the Directory, relay_master() for the strip. Cropped to '
                   'the menu and the text around it; the rows are live, menu.py\'s rows checked against each capture, and '
                   'a click opens the menu explorer at that row.',
                   ['menu-directory', 'menu-relay', 'live-menu-directory', 'live-menu-relay'])
        steps = len(self.explorer['page']['steps'])
        reached = len(self.explorer['menus'])
        self.slide('explorer', 'Chapter 3 · What happens when you click',
                   'Click through every menu: each step is the one the code builds',
                   f'Pick where you right-click, then click rows as you would in the Workspace. {reached} menu steps '
                   f'can be reached from these six places ({steps} different ones). A row that acts shows what it does: '
                   'the dialog it opens and the command it runs, recorded and never carried out.',
                   explorer_box(),
                   'Recorded from source in the stage: menu.build() for every path of menu.paths() on the facts of six '
                   'captured panes (menu.gather()); each later step is menu.dialogs() with the Workspace\'s own dialog '
                   'replaced by a recorder (the spec listbox.py would get); each final row is menu.do() on a stand-in '
                   'that records changes instead of making them. Colours: workspace.conf\'s menu styles and the dialog '
                   'stylesheet. The photographs beside it are the real dialogs.',
                   rendered=[('explorer', 'menu.py build(), dialogs(), do(), recorded (deck_explorer.py)',
                              ['workspace', 'dialogs'])])

    LIVE_FOOT = (' Live: the same dialog drawn again by the menu explorer\'s renderer from the spec the code gave it '
                 '(recorded by deck_explorer.py, never shown), its colours from the dialog stylesheet; Photo switches to '
                 'the real one.')

    def dialog_slides(self):
        kinds = [(kind, palette.BUTTON_COLOURS[kind], words) for kind, words in
                 [('go', 'the action the box offers: Open, Choose, Start, Send…')] +
                 [(k, ', '.join(w.title() for w in v)) for k, v in palette._BUTTON_WORDS.items()]]
        legend = ''.join(f'<span><i style="background:{colour or palette.EDGE}"></i><b>{esc(kind)}</b> {esc(words)}</span>'
                         for kind, colour, words in kinds)
        self.slide('buttons', 'Chapter 4 · Dialogs and their colours',
                   'A button\'s faint edge says what it does',
                   'Blue for the action the box offers, green for New, Create, OK and Yes, amber for Cancel, No, Close '
                   'and Keep (held back; red is kept for "needs you"), purple for Pin and Unpin, plain for Back and '
                   'Other. The first word of the label decides.',
                   f'<div class="legend wide">{legend}</div><div class="cols2 tight">'
                   f'{self.live_shot("step-agents", "Cancel and Choose")}{self.live_shot("workspaces", "Cancel, Open, New and Pin")}'
                   f'{self.live_shot("rename", "Cancel and OK")}{self.live_shot("question", "Keep the relay and Unpair")}</div>',
                   'Photo: listbox.py on a private Xvfb at GDK_SCALE=2; button classes from palette.button_kind(), edges '
                   'from dialog-theme/gtk-4.0/gtk.css. Legend from palette.BUTTON_COLOURS and its word lists.' + self.LIVE_FOOT,
                   ['step-agents', 'workspaces', 'rename', 'question',
                    'live-step-agents', 'live-workspaces', 'live-rename', 'live-question'])
        self.slide('hover', 'Chapter 4 · Dialogs and their colours', 'Under the pointer every button turns rose',
                   'Rose is "you" in the palette: the thing your pointer is on. At rest no button is rose. Point at a '
                   'button of a live dialog, or switch to its photograph, taken with the real pointer on it.',
                   f'<div class="cols3">{self.live_shot("step-agents-hover-main", "Choose under the pointer")}'
                   f'{self.live_shot("workspaces-hover-new", "New under the pointer, the button row of the Workspaces list")}'
                   f'{self.live_shot("answer-hover-main", "Send answer under the pointer")}</div>',
                   'Photo: xdotool moved the pointer on the private Xvfb, then the dialog was photographed; the Workspaces '
                   'photograph is a detail, the button row of the same dialog.' + self.LIVE_FOOT,
                   ['step-agents-hover-main', 'workspaces-hover-new', 'answer-hover-main',
                    'live-step-agents', 'live-workspaces', 'live-answer'])
        self.slide('select', 'Chapter 4 · Dialogs and their colours',
                   'The selected row is lighter, with rose words; a row under the pointer only greys',
                   'The selected row is the one Enter picks. The lighter fill marks it, and its plain words turn rose. '
                   'Role names, times and ages keep their colours. Down moves it. Pointing at another row shades it '
                   'faint grey, so it is never in doubt what Enter does. Click a live dialog, then press Up and Down.',
                   f'<div class="cols2">{self.live_shot("step-pairing-down", "Down pressed: the second row is selected")}'
                   f'{self.live_shot("step-agents-hover-row", "the pointer on a row")}</div>',
                   'Photo: Down pressed in a real step (menu.py pairing_menu), and the pointer on a row of another.'
                   + self.LIVE_FOOT,
                   ['step-pairing-down', 'step-agents-hover-row',
                    'live-step-pairing-down', 'live-step-agents'])
        self.slide('workspaces', 'Chapter 4 · Dialogs and their colours',
                   'The Workspaces list colours how long ago each was used',
                   'Open workspaces say Active in blue; closed ones keep their age in one colour, green under a day, coral '
                   'from a day on. A gold star marks a pinned one, and the fourth button reads Pin or Unpin by the chosen '
                   'row. New offers recent folders first.',
                   f'<div class="cols2 wide-left">{self.live_shot("workspaces", "the Workspaces list")}'
                   f'{self.live_shot("new-workspace", "New workspace")}</div>',
                   'Photo: workspace picker() and new_folder() with sample folders under ~/projects; the open rows are this '
                   'build\'s own sessions.' + self.LIVE_FOOT, ['workspaces', 'new-workspace',
                    'live-workspaces', 'live-new-workspace'])
        self.slide('needs-you', 'Chapter 4 · Dialogs and their colours',
                   'Boxes that need you start with the time, who, and what they want',
                   'The question box heads its words the way a note does: the time in blue, who in its role colour, '
                   '"asks you" in red. Notes list newest first. A status box is read and closed: Close is its one button.',
                   f'<div class="cols3">{self.live_shot("answer", "the question box")}{self.live_shot("notes", "notes for you")}'
                   f'{self.live_shot("status", "relay status")}</div>',
                   'Photo: menu-do relay/answer, relay/read/notes and relay/status on the strip of the captured four-agent '
                   'relay; Escape sends nothing.' + self.LIVE_FOOT, ['answer', 'notes', 'status',
                    'live-answer', 'live-notes', 'live-status'])
        self.slide('new-pair', 'Chapter 4 · Dialogs and their colours',
                   'New pair window asks one thing in each box',
                   'The orchestrator\'s agent, then the coder\'s, then the task. The first box has Cancel, every later one '
                   'Back; the choices made stay in view, and Back keeps them and the typed task.',
                   f'<div class="cols3">{self.live_shot("new-pair-window-1", "New pair window, the orchestrator")}'
                   f'{self.live_shot("new-pair-window-2", "New pair window, the coder")}'
                   f'{self.live_shot("new-pair-window-3", "New pair window, the task")}</div>',
                   'Photo: agent-pair new-pair-window on the private Xvfb, the row chosen at the start taken with Return; '
                   'Escape on the task starts nothing. The live boxes are drawn from the specs pickers.start_steps() '
                   'gives.' + self.LIVE_FOOT, ['new-pair-window-1', 'new-pair-window-2', 'new-pair-window-3',
                    'live-new-pair-window-1', 'live-new-pair-window-2', 'live-new-pair-window-3'])

    def path_slides(self):
        """The two pairing walks from the right-click to a running relay, clicked step by step for the reader."""
        walk = ''.join(self.shot(f'walk-four-{n}', f'step {n} of the walk, photographed') for n in range(1, 6))
        for sid, guide, headline, lead, extra in (
                ('pair-path', 'pair', 'Pairing two agents takes four clicks and a task',
                 'Right-click an agent, Pairing agents, Pair two agents, then the orchestrator and the coder: an agent '
                 'already running, or New agent for a fresh one. The task box may stay empty. Press Next to click each '
                 'step.', ''),
                ('four-path', 'four', 'Pairing four agents asks one role at a time, and chosen agents drop out',
                 'Orchestrator, researcher, auditor: each step lists only the agents still free, and the coder takes '
                 'the last one without asking. The line above each list is the path so far, role words in their '
                 'colours. Press Next to click each step; the photographs are the same walk on a virtual screen.',
                 f'<div class="walkshots" hidden>{walk}</div>')):
            self.slide(sid, 'Chapter 5 · From a right-click to a running relay', headline, lead,
                       explorer_box(guide=guide) + extra,
                       'Recorded from source: the steps and the final command come from menu.dialogs() and menu.do() on '
                       'the captured four-agent workspace (agent-pair join is recorded, never run); the running relay is '
                       'the capture of the next chapter, with the team the walk chose. Photographs: one workspace-control '
                       'process on a private Xvfb, the guide\'s rows picked with Down and Return, each window checked '
                       'against the spec the dialog program was given before a key, Escape at the task box.',
                       [f'walk-four-{n}' for n in range(1, 6)] if guide == 'four' else [],
                       rendered=[(sid, 'menu.py dialogs() and do(), recorded (deck_explorer.py)', ['workspace', 'dialogs'])])

    def relay_slides(self):
        self.arch_slides()
        self.slide('pair', 'Chapter 6 · The relay', 'A pair works in two panes; the strip below says what passed',
                   'The orchestrator plans, the coder edits. Each label names the role in its colour, then the agent. '
                   'The strip names who passed what to whom, its size, and the first words.',
                   self.screen('pair', 'a pair and its relay strip'),
                   'Captured: workspace.conf labels with the options agent-pair sets (relay_title(), relay_label()); the strip '
                   'pane shows relay.ansi, the lines strip_lines() printed for the sample trace.', ['pair'])
        self.slide('four', 'Chapter 6 · The relay', 'Four agents share one strip; red says the relay needs you',
                   'Orchestrator, researcher, auditor and coder. The strip state Clarification requested is red; the PC-off '
                   'flag is amber with its time in blue. Tabs show once a workspace has more than one.',
                   self.screen('four', 'four agents in one relay'),
                   'Captured the same way; the strip lines come from the sample chain run through the real version-3 journal.',
                   ['four'])
        self.default_slide()
        if self.v4_default:
            self.v4_slides()
            self.legacy_slides()
        else:
            self.legacy_slides()
            self.v4_slides()
        self.folder_slides()
        self.tabs_slide()

    def tabs_slide(self):
        """The relay's four tabs on one slide: a strip of their names (the tmux windows, TAB_WINDOWS) switches between
        their captures, each at full width with its own caption."""
        about = {
            'tab-log': ('Relay log', 'The relay log tab keeps every strip line',
                        'Relay log opens as a tab of the workspace, in the same colours, and follows as lines are added.'),
            'tab-conversation': ('Conversation', 'The conversation tab shows what each agent was sent',
                                 'Each message under its time and who → whom, the relay\'s brackets in grey, the words in '
                                 'white.'),
            'tab-usage': ('System usage', 'System usage opens as the tab Resources: htop above the GPU',
                          'It ran on a sample machine, not the one that built this page: its four CPUs, load, uptime, '
                          'memory, clock and GPU are fixtures.'),
            'tab-jobs': ('Agent jobs', 'Agent jobs opens as a tab: what the agents\' jobs have claimed',
                         'agent-budget, refreshed every five seconds, on the same sample machine: its numbers are '
                         'fixtures too.')}
        shown = [(cid, window) for cid, window in TAB_WINDOWS if cid in self.sc.captures]
        strip = ''.join(f'<button type="button" role="tab" id="tab-{cid}" aria-controls="tabp-{cid}" '
                        f'aria-selected="{"true" if n == 0 else "false"}" tabindex="{0 if n == 0 else -1}"'
                        f'{ON_CLASS if n == 0 else ""}>{esc(window)}</button>' for n, (cid, window) in enumerate(shown))
        # One tab at a time, each whole screen at full width: two whole screens side by side are too small to read.
        panels = ''.join(f'<div class="tabp{" on" if n == 0 else ""}" role="tabpanel" id="tabp-{cid}" aria-labelledby="tab-{cid}">'
                         f'<p class="tabh"><b>{esc(about[cid][1])}.</b> {esc(about[cid][2])}</p>'
                         f'{self.screen(cid, about[cid][0])}</div>' for n, (cid, window) in enumerate(shown))
        self.slide('relay-tabs', 'Chapter 6 · The relay', 'The relay\'s log, its conversation, the machine and the jobs open '
                   'as tabs of the workspace',
                   'Each is a tmux window beside the agents, named on the tab strip as below. Click a name, or use Left and '
                   'Right on it, to see that tab as it was captured.',
                   f'<div class="rtabs"><div class="tabs" role="tablist" aria-label="the tabs of the captured relay of '
                   f'four">{strip}</div>{panels}</div>',
                   'Captured: menu-do relay/read/log and relay/read/conversation open agent-pair view DIR … --follow as tabs '
                   '(workspace relay_view()); menu-do usage and jobs (workspace resources()) run htop and agent-budget in a '
                   'bwrap sandbox whose /proc and /sys readings, host name, user and clock are fixtures (build.py FIXTURE); '
                   'watch\'s title line and nvidia-smi are stand-ins. The names on the strip are the tmux windows\' own.',
                   [cid for cid, _ in shown],
                   rendered=[('relay-tabs', 'build.py tabs_slide(): the captured tabs behind a strip of their tmux window '
                              'names (TAB_WINDOWS)', ['workspace', 'relay'])])

    # ----- the relay's diagrams (Archify) and which rules a new relay runs
    def arch_slides(self):
        steps = json.loads((REPO / deck_arch.STEPS).read_text())
        for sid, name, headline, lead in (
                ('relay-architecture', 'relay-architecture', 'A relay is one process between the agents\' panes and its rules',
                 'Hooks report each turn as a file; the relay process hands every input to the protocol engine, commits '
                 'it to its journal, and pastes the next message into the right pane. Click a step to light its part, '
                 'or point at a box.'),
                ('relay-sequence', 'request-sequence', 'One request travels through hooks, the relay and the journal',
                 'From the orchestrator\'s PAIR-REQUEST to the coder\'s PAIR-REPLY reaching it: every hop of one request, '
                 'each saved before the next. Click a step to light it.')):
            record = self.arch[name]
            labels = deck_arch.node_labels(REPO, name)
            buttons = ''.join(f'<button type="button" data-step="{i}"{ON_CLASS if i == 0 else ""}>'
                              f'{esc(step["title"])}</button>' for i, step in enumerate(steps[name]))
            data = json.dumps(steps[name], ensure_ascii=False).replace('</', '<\\/')
            body = (f'<div class="archbox"><div class="archsteps">{buttons}</div>'
                    f'<p class="archtext">{esc(steps[name][0]["text"])}</p>'
                    f'<div class="arch arch-{name}{" tall" if record["kind"] == "sequence" else ""}" data-theme="light" '
                    f'data-preset="classic" data-steps=\'{esc(data)}\'>'
                    f'<style>{record["css"]}</style>{record["svg"]}</div></div>')
            missing = [n for step in steps[name] for n in step.get('nodes', []) if n not in labels]
            if missing:
                raise RuntimeError(f'{deck_arch.STEPS}: {name} names parts the diagram does not have: {missing}')
            self.slide(sid, 'Chapter 6 · The relay', headline, lead, body,
                       f'Rendered by Archify {record["archify"]} (finalize: {", ".join(f"{k} {v}" for k, v in record["gates"].items())}) '
                       f'from {record["source"]}, each part citing its source lines; the steps are '
                       f'{deck_arch.STEPS}. The diagram is Archify\'s own SVG with the rules its SVG export keeps.',
                       rendered=[(sid, f'Archify finalize of {record["source"]} (deck_arch.py)', ['arch'])])

    def default_slide(self):
        v4 = self.v4['default']
        word = v4['word']
        lines = ''.join(f'{esc(line)}\n' for line in v4['example'])
        if word == '4':
            headline = 'New relays run version 4; a saved relay keeps the rules it started with'
            lead = ('Every shape starts under relay protocol version 4. To start new relays under the rules they had before, '
                    'run agent-pair protocol legacy; agent-pair protocol 4 switches back.')
        else:
            headline = 'New relays still run the legacy rules; version 4 is one command away'
            lead = ('Version 4 is opt-in in this release: a new pair or relay of four runs the rules it had before, shown '
                    'first below. After agent-pair protocol 4, new relays of every shape run version 4, shown after it; '
                    'agent-pair protocol legacy switches back. A saved relay always keeps its rules.')
        self.slide('default-protocol', 'Chapter 6 · The relay', headline, lead,
                   f'<div class="cols2"><div class="card"><h3>What a person is shown once, when version 4 starts a pair</h3>'
                   f'<pre class="quote">{lines}</pre></div><div class="card"><h3>Which rules a new relay runs</h3>'
                   f'<p>The first of: <code>--protocol</code> on start or join; <code>AGENT_PAIR_PROTOCOL</code>; the '
                   f'setting <code>agent-pair protocol 4</code> or <code>legacy</code> writes for this PC; the default, now '
                   f'<code>{esc(word)}</code>.</p></div></div>',
                   'Rendered from source: wb_relay.selection (DEFAULT_NEW, chosen(), PAIR_EXAMPLE), read when this deck '
                   'was built.', rendered=[('default-protocol', 'wb_relay.selection DEFAULT_NEW and PAIR_EXAMPLE', ['relay'])])

    def kicker(self, v4):
        if v4:
            return 'Chapter 6 · The relay · version 4' + (' (the default)' if self.v4_default else ' (opt-in)')
        return 'Chapter 6 · The relay · legacy' + (' (agent-pair protocol legacy)' if self.v4_default else ' (the default)')

    # ----- the legacy relay
    def legacy_slides(self):
        t, k = self.texts, self.kicker(False)
        self.slide('pair-animated', k, 'In a legacy pair, the orchestrator instructs and the coder reports back',
                   'The animation shows an instruction going to the coder, then the coder\'s update and its report going '
                   'back to the orchestrator, until PAIR-DONE. Each is the relay\'s own framing, with the strip line it '
                   'writes. What either agent answers you stays with you.',
                   self.legend() + animation(t['pair'], ('orchestrator', 'coder'), pair=True),
                   'Rendered from source: message texts from the golden renderer (pair-messages, PairPolicy.compose); strip '
                   'lines from wb_relay.views.strip_lines() with a sample clock; the order is a synthetic trace.',
                   rendered=[('pair-animated', 'golden_render.render() pair-messages; views.strip_lines()', ['relay'])])
        delivered = [e for e in t['four']['events'] if e.get('typed')]
        self.slide('four-animated', k, 'Four legacy agents pass work down and results up',
                   'The orchestrator asks the researcher and hands the plan to the auditor; the auditor drives the coder. '
                   'Each message carries its sender, receiver and number, and ends with the relay\'s line saying what '
                   'closes it.',
                   self.legend() + animation(delivered, FOUR, pair=False),
                   'Rendered from source: a synthetic chain run through the real version-3 journal (Relay4: compose(), '
                   'footer()); strip lines from views.strip_lines().', rendered=[('four-animated', 'v3 policy Relay4; views.strip_lines()', ['relay'])])
        golden = t['golden']
        boxes = ''.join(f'<div class="card"><div class="who">{role_word(r)}</div>'
                        f'<pre class="quote scroll">{esc(golden[f"pair-{r}-brief-task.txt"])}</pre></div>'
                        for r in ('orchestrator', 'coder'))
        self.slide('briefs-pair', k, 'At the start each agent of a legacy pair gets its brief',
                   'The brief is the first message: who it works with, where, and the words that end a turn. With a task, the '
                   'task closes the orchestrator\'s brief. Scroll inside a box for the whole text.',
                   f'<div class="cols2">{boxes}</div>',
                   'Rendered from source: golden_render.render() (pair-*-brief-task), sample values /home/you/project and '
                   'relay id 20260101-000000-sample; the same texts as docs/relay-texts.md.',
                   rendered=[('briefs-pair', 'golden_render.render()', ['relay'])])
        boxes = ''.join(f'<div class="card"><div class="who">{role_word(r)}</div>'
                        f'<pre class="quote scroll">{esc(golden[f"four3-{r}-brief.txt"])}</pre></div>' for r in FOUR)
        self.slide('briefs-four', k, 'Four legacy agents each get a brief for their role',
                   'Each says who the agent answers to and who it may ask, then lists its words. They point to the reference '
                   'files the relay keeps in ~/ai-memory/relay-controls.',
                   f'<div class="cols4">{boxes}</div>',
                   'Rendered from source: golden_render.render() (four3-*-brief), the same texts as docs/relay-texts.md.',
                   rendered=[('briefs-four', 'golden_render.render()', ['relay'])])
        self.chain_slides(k)

    def chain_slides(self, k):
        events = self.texts['four']['events']
        rows = []
        for e in events:
            if e.get('turn'):
                words = ', '.join(e['words']) or '(plain text)'
                rows.append(f'<tr><td class="tm">{e["at"]}</td><td>{role_word(e["role"])} '
                            f'writes</td><td><code>{esc(words)}</code></td><td class="small">{esc(e["reply"].split(chr(10))[1] if chr(10) in e["reply"] else "")}</td></tr>')
            elif e.get('typed'):
                head = e['typed'].split('\n', 1)[0]
                rows.append(f'<tr class="del"><td class="tm">{e["delivered"]}</td><td>relay → {role_word(e["to"])}</td><td><code>{esc(head)}</code></td><td class="small">'
                            f'{esc(("[relay → " + e["to"] + "] " + e["footer"]) if e.get("footer") else "")}</td></tr>')
        self.slide('chain', k, 'A legacy night of four: research up, a plan down, the coder driven by the auditor',
                   'Each agent\'s turn ends with a word; the relay turns it into a numbered message for the right agent and '
                   'adds one line saying what closes it. A PAIR-WAIT sends nothing: the relay wakes the agent later.',
                   f'<div class="card scrollbox"><table class="t chain">{"".join(rows)}</table></div>',
                   'Rendered from source: the synthetic replies below, run turn by turn through the real version-3 journal '
                   '(policy.Relay4 turn_ended(), compose(), footer(), tick()). Modelled on a real night; every word is synthetic.',
                   rendered=[('chain', 'v3 policy Relay4 with CHAIN in docs/views/build.py', ['relay'])])
        # Which word goes where: for each word, the first turn of the chain where it did its work, who wrote it and what
        # the journal did with it (its own outcome for that turn).
        found = {}
        for e in events:
            if not e.get('turn'):
                continue
            for word in e['words']:
                result = word_outcome(word, e['outcome'])
                if result and (word not in found or (found[word][2] == 'held' and result[1] != 'held')):
                    found[word] = (e['role'], result[0], result[1])
        rows = [f'<tr><td><code>{esc(word)}</code></td><td>{role_word(role)}</td>'
                f'<td><span class="dk">{painted(goes)}</span></td></tr>' for word, (role, goes, _) in found.items()]
        self.slide('words', k, 'Which word goes where, in the legacy relay of four',
                   'From the same chain: the first time each word was used, who wrote it, and what the relay sent because of '
                   'it. PAIR-NOTHING, PAIR-WAIT and PAIR-ACCEPT send nothing; PAIR-ACCEPT closes the request it names.',
                   f'<div class="card"><table class="t">{"".join(rows)}</table></div>',
                   'Rendered from source: the messages the real version-3 journal queued after each turn of the sample chain.',
                   rendered=[('words', 'v3 policy Relay4 outcomes', ['relay'])])

    # ----- version 4, from relays run through the real runtime (deck_v4.py)
    V4_FOOT = ('Rendered from runs of the real runtime in the stage (deck_v4.py: the relay process\'s Relay with Route4 and '
               'its journal; tmux a stand-in that records what is typed; hook events written as hooks write them; a clock '
               'that moves only when told). Replies are synthetic; every text the relay typed is its own. Paths under the '
               'sample home /home/you (a sample, not a real home).')

    def v4_slides(self):
        k, pair, four = self.kicker(True), self.v4['pair']['log'], self.v4['four']['log']
        self.slide('v4-pair-animated', k, 'In a pair of version 4 every message names its request, and a reply closes it',
                   'The coder gets request #2 with a line suggesting how to finish it; progress, a wait and the human\'s own '
                   'question come next; PAIR-REPLY #2 closes it, and PAIR-DONE ends the relay. Words that send nothing '
                   'show what the agent wrote and that nobody got it.',
                   self.legend() + animation(v4_frames(pair), ('orchestrator', 'coder'), pair=True, name='b2'),
                   self.V4_FOOT, rendered=[('v4-pair-animated', 'deck_v4 pair run: what the runtime typed; relay.ansi', ['relay'])])
        self.slide('v4-four-animated', k, 'Four agents of version 4: the auditor holds the plan and drives the coder',
                   'Research goes up to the orchestrator, the plan goes down to the auditor under PAIR-HANDOFF, the auditor '
                   'gives the coder its step, and PAIR-RESULT brings the checked plan back. The human answers one question.',
                   self.legend() + animation(v4_frames(four), FOUR, pair=False, name='b4'),
                   self.V4_FOOT, rendered=[('v4-four-animated', 'deck_v4 four run: what the runtime typed; relay.ansi', ['relay'])])
        three = self.v4['three']['log']
        self.slide('v4-three-animated', k, 'Three agents of version 4: the coder holds the plan and hands back the result',
                   'The relay of three has no auditor. The researcher answers the orchestrator, the plan goes to the coder '
                   'under PAIR-HANDOFF, and the coder\'s PAIR-RESULT closes it. Researcher and coder cannot message each '
                   'other (decision: relay-of-three).',
                   self.legend() + animation(v4_frames(three), ('orchestrator', 'researcher', 'coder'), pair=False, name='b3'),
                   self.V4_FOOT, rendered=[('v4-three-animated', 'deck_v4 three run: what the runtime typed; relay.ansi', ['relay'])])
        joined = first_paste(pair, 'orchestrator')
        launched = first_paste(self.v4['launched']['log'], 'coder')
        system = self.v4['launched']['system_prompt']
        self.slide('v4-briefs', k, 'A joined agent is typed its whole brief; an agent the relay started gets a short handshake',
                   'An agent already running when you pair it gets the brief typed into its chat, under its relay token. An '
                   'agent the relay starts has the same brief as its system prompt, so only a short handshake is typed. '
                   'Both answer READY.',
                   f'<div class="cols3">{quote_card("orchestrator", "Joined: typed into its chat", joined)}'
                   f'{quote_card("coder", "Started by the relay: typed", launched)}'
                   f'{quote_card("coder", "…and its system prompt", system)}</div>',
                   self.V4_FOOT + ' The system prompt is Route4.launch_brief() for the started member.',
                   rendered=[('v4-briefs', 'deck_v4 pair and launched runs; Route4.launch_brief()', ['relay'])])
        boxes = ''.join(quote_card(role, role, first_paste(four, role)) for role in FOUR)
        self.slide('v4-briefs-four', k, 'Four agents of version 4 each get a brief written from the same rules',
                   'Who is who, the role\'s duty, whom it can reach, one worked request and reply, and its words. Each '
                   'points to its own reference files. Scroll inside a box for the whole text.',
                   f'<div class="cols4">{boxes}</div>', self.V4_FOOT,
                   rendered=[('v4-briefs-four', 'deck_v4 four run: the first message to each member', ['relay'])])
        lines = relay_lines(pair + four)
        rows = ''.join(f'<tr><td><code>{esc(what)}</code></td><td>{role_word(role)}</td>'
                       f'<td><span class="dk">{painted(line, you=False)}</span></td></tr>' for what, role, line in lines)
        self.slide('v4-relay-line', k, 'A delivery can end with one line suggesting what the receiver can do next',
                   'The line depends on what the message is: a request says how to finish it, progress says it stays open, '
                   'a reply needs no acknowledgement. It names only moves the relay accepts. Small models get the longer '
                   'form shown here; big models a shorter one.',
                   f'<div class="card scrollbox"><table class="t">{rows}</table></div>', self.V4_FOOT,
                   rendered=[('v4-relay-line', 'deck_v4 runs: the [relay → role] line of each delivery', ['relay'])])
        again = next(e['text'] for e in pair if e['kind'] == 'paste' and 'this is the brief again' in e['text'])
        reminder = next(e['text'] for e in four if e['kind'] == 'paste' and '(Relay reminder:' in e['text'])
        self.slide('v4-again', k, 'After a compaction an agent is told again who it is and what it holds',
                   'Between turns the stored setup is typed again with what it holds. During a turn, its next delivery '
                   'carries a reminder instead. The ends of both are shown; scroll for the whole.',
                   f'<div class="cols2">{quote_card("orchestrator", "Between turns: the brief again (its end)", tail(again, 9))}'
                   f'{quote_card("coder", "Inside a turn: the next message carries a reminder", reminder)}</div>',
                   self.V4_FOOT, rendered=[('v4-again', 'deck_v4 runs: compaction between and inside turns', ['relay'])])
        ready = next(e['text'] for e in pair if e['kind'] == 'paste' and 'reply READY]' in e['text'])
        activation = next(e['text'] for e in self.v4['activation']['log'] if e['kind'] == 'paste' and 'the relay is ready]' in e['text'])
        task = next(e['text'] for e in pair if e['kind'] == 'paste' and '· the task #' in e['text'])
        self.slide('v4-start', k, 'The relay starts when every agent says READY, then the task goes to the orchestrator',
                   'An agent that answers its brief with anything else is asked again. Once all are READY the orchestrator '
                   'gets the task; started without a task, it hears that the relay is ready instead.',
                   f'<div class="cols3">{quote_card("coder", "Not READY: asked again", ready)}'
                   f'{quote_card("orchestrator", "All READY, with a task", task)}'
                   f'{quote_card("orchestrator", "All READY, no task", activation)}</div>',
                   self.V4_FOOT, rendered=[('v4-start', 'deck_v4 pair and activation runs', ['relay'])])
        notes = self.v4['pair']['files'].get('notes.md', '') + self.v4['four']['files'].get('notes.md', '')
        off_top = next(e['text'] for e in pair if e['kind'] == 'paste' and e['to'] == 'orchestrator' and 'relay off]' in e['text'])
        off = next(e['text'] for e in pair if e['kind'] == 'paste' and e['to'] == 'coder' and 'relay off]' in e['text'])
        self.slide('v4-end', k, 'At the end each agent hears the relay is off, and you keep the notes',
                   'PAIR-DONE ends the relay: its summary and every PAIR-NOTE go to Notes for you, and every agent is told '
                   'the relay is off so it stops writing for it.',
                   f'<div class="cols3">{quote_card("you", "Notes for you (notes.md of both runs)", notes)}'
                   f'{quote_card("orchestrator", "The orchestrator, which ended it", off_top)}'
                   f'{quote_card("coder", "Every other agent", off)}</div>',
                   self.V4_FOOT, rendered=[('v4-end', 'deck_v4 runs: notes.md and the relay-off notes', ['relay'])])
        for sid, log, headline, lead in (
                ('v4-chain-pair', pair, 'A pair\'s evening: one numbered request, a wait, a private answer, a reply',
                 'The orchestrator asks; the coder reports progress and waits on its own job; the human asks the coder '
                 'something and the answer stays with them; the coder replies with a note for the human; PAIR-DONE.'),
                ('v4-chain-four', four, 'Four agents\' evening: research, a plan handed down, a result handed up',
                 'The three and the four use PAIR-HANDOFF and PAIR-RESULT: here the orchestrator hands the auditor a '
                 'plan, and the auditor returns it checked. The human answers the orchestrator\'s question from the relay controls.')):
            self.slide(sid, k, headline, lead, f'<div class="card scrollbox">{chain_table(log)}</div>', self.V4_FOOT,
                       rendered=[(sid, f'deck_v4 {sid[9:]} run: turns, deliveries and their relay lines', ['relay'])])
        rows = ''.join(f'<tr><td><code>{esc(word)}</code></td><td>{role_word(role)}</td>'
                       f'<td><span class="dk">{painted(what)}</span></td></tr>' for word, role, what in word_effects(pair + four))
        self.slide('v4-words', k, 'Which word goes where in version 4',
                   'The first time each word was used in the two runs, who wrote it, and what the strip said happened. '
                   'PAIR-NOTHING, PAIR-WAIT, PAIR-NOTE and PAIR-ASK send nothing to an agent.',
                   f'<div class="card scrollbox"><table class="t">{rows}</table></div>', self.V4_FOOT,
                   rendered=[('v4-words', 'deck_v4 runs: each word and the strip lines its turn wrote', ['relay'])])

    # ----- folders
    def folder_slides(self):
        tree = self.v4['four']['tree']
        rows = []
        for rel, _kind, count in tree:
            depth = rel.rstrip('/').count('/')
            if rel.startswith('controls/') and depth >= 2:
                continue   # one line per role folder is enough: the four files are the same for each role
            about = RELAY_FOLDER.get(rel) or RELAY_FOLDER.get(re.sub(r'^controls/[a-z]+/$', 'controls/<role>/', rel))
            if about is None:
                raise RuntimeError(f'the relay folder holds {rel}, which RELAY_FOLDER does not describe')
            name = rel + (f' ({count} files)' if count else '')
            rows.append(f'<tr><td><code>{"  " * depth}{esc(name)}</code></td><td class="small">{esc(about)}</td></tr>')
        self.slide('relay-folder', 'Chapter 6 · The relay', 'A relay keeps everything in one folder',
                   'This is the folder the run of four left in ~/.local/state/agent-pair/pairs/, its event files folded: '
                   'the journal is the record the relay reopens from; the rest is what you and the agents read.',
                   f'<div class="card scrollbox"><table class="t tree">{"".join(rows)}</table></div>',
                   self.V4_FOOT + ' The folder is listed as the run of four left it; each line\'s words are RELAY_FOLDER in '
                   'build.py, which the build checks covers every file.',
                   rendered=[('relay-folder', 'deck_v4 four run: the relay folder it left', ['relay'])])

    def installed_slide(self):
        rows = []
        for rel, about in self.memory['installed']:
            rows.append(f'<tr><td><code>~/{esc(rel)}</code></td><td class="small">{esc(about)}</td></tr>')
        self.slide('installed', 'Chapter 7 · Also', 'An installation puts programs in ~/.local and keeps each generation',
                   'The Workspace and relay libraries go in a numbered generation, and current points at the one in use, '
                   'so an upgrade can be rolled back. Commands go in ~/.local/bin, tmux settings in ~/.config/tmux.',
                   f'<div class="card scrollbox"><table class="t tree">{"".join(rows)}</table></div>',
                   'Rendered from an installation: install.sh --install --only agents --target-home into a scratch home '
                   '(the same one the memory slide reads); a relay\'s own folder appears under ~/.local/state/agent-pair '
                   'once it runs.', rendered=[('installed', 'installer --target-home: the installed layout', ['memory'])])

    def other_slides(self):
        self.memory_slide()
        self.installed_slide()
        self.clipboard_slide()
        entries = palette_entries()
        cards = ''.join(f'<div class="sw"><i style="background:{colour}"></i><b>{esc(name)}</b> <code>{colour}</code>'
                        f'<span>{esc(meaning)}</span></div>' for name, colour, meaning in entries)
        slots = ''.join(f'<i title="{n}" style="background:{c}"></i>' for n, c in sorted(palette.TERMINAL.items()))
        self.slide('colours', 'Chapter 7 · Also', 'One colour, one meaning, everywhere',
                   'Every role word, every "you" and every time is painted wherever text shows: labels, menus, dialogs, the '
                   'strip and the terminal. The terminal\'s 16 colours carry the same meanings.',
                   f'<div class="swatches">{cards}</div><div class="slots">terminal slots 0–15: {slots}</div>',
                   'Rendered from source: payload/workspace/palette.py, each meaning from its own comment; terminal slots from '
                   'palette.TERMINAL (the Ghostty theme copies them).', rendered=[('colours', 'payload/workspace/palette.py', ['palette'])])

    def memory_slide(self):
        """~/ai-memory as the installer leaves it (memory_model(): a real installation into a scratch home)."""
        tree, about, links = self.memory['tree'], self.memory['about'], self.memory['links']
        tops = [entry for entry in tree if '/' not in entry.rstrip('/')]
        blocks = []
        files = [entry for entry in tops if not entry.endswith('/')]
        inner = ''.join(f'<p><code>{esc(name)}</code> <span class="small">{esc(about.get(name, ""))}</span></p>'
                        for name in files)
        blocks.append(f'<div class="card"><h3>~/ai-memory/</h3>{inner}</div>')
        for folder in [entry for entry in tops if entry.endswith('/')]:
            inside = [entry for entry in tree if entry.startswith(folder) and not entry.endswith('/')]
            if not inside:
                text = '<p class="small">empty: created by the installer, for your notes</p>'
            elif folder == 'rules/':
                text = (f'<p class="small">{len(inside)} files: '
                        + ', '.join(esc(Path(name).stem) for name in inside) + '</p>')
            else:
                text = ''.join(f'<p class="small"><code>{esc(line)}</code></p>' for line in folded(inside, folder))
            blocks.append(f'<div class="card"><h3>~/ai-memory/{esc(folder)}</h3>{text}</div>')
        read = ''.join(f'<p><code>~/{esc(name)}</code> <span class="small">{esc(how)}</span></p>'
                       for name, how in links.items())
        blocks.append(f'<div class="card"><h3>Read by both agents</h3>{read}</div>')
        self.slide('memory', 'Chapter 7 · Also', '~/ai-memory holds the rules both agents load, and room for notes',
                   'Claude Code and Codex share one memory folder. An installation puts in it the working rules, each '
                   'relay role\'s reference files and the public-folder list, and leaves global/ and projects/ empty '
                   'for notes.',
                   f'<div class="cols3 mem">{"".join(blocks)}</div>',
                   'Rendered from an installation: install.sh --install --only agents --target-home into a scratch home, '
                   'then the ~/ai-memory it left; each line is the file\'s own first heading or description.',
                   rendered=[('memory', 'installer --target-home: the installed ~/ai-memory', ['memory'])])

    def clipboard_slide(self):
        self.slide('clipboard', 'Chapter 7 · Also', 'Super+V lists what you copied, newest first',
                   'The copies on the left, a preview of the chosen copy on the right, a rose bar on the selection. Each copy '
                   'says what it is and how long ago, green for the last 15 minutes, blue for the hour, coral after.',
                   self.clip,
                   'Rendered from source, not captured: the layout of extension.js with its own stylesheet.css; every '
                   'label read from extension.js, and kind, age, first line and counts computed by its own functions (run '
                   'in gjs) on sample copies; ⌕ stands in for GNOME\'s search icon. A capture needs a throwaway GNOME Shell, '
                   'which this build does not start.',
                   rendered=[('clipboard', 'extension.js labels and functions in gjs; stylesheet.css', ['clipboard'])])

    def end_slides(self):
        rows = []
        for slide in self.slides:
            if not slide['views']:
                continue
            kinds = {self.views[v]['kind'] for v in slide['views']}
            rows.append(f'<tr><td>{esc(slide["headline"])}</td><td>{"captured" if kinds == {"capture"} else "rendered" if kinds == {"rendered"} else "both"}</td></tr>')
        third = (len(rows) + 2) // 3
        tables = ''.join(f'<div class="card"><table class="t made">{"".join(rows[i:i + third])}</table></div>'
                         for i in range(0, len(rows), third))
        self.slide('made', 'Chapter 8 · How this deck is made', 'Every view was captured or rendered by build.py from this checkout',
                   'Captured: drawn by the real program on a private tmux server or a private virtual display. Rendered: '
                   'computed by the real code and laid out here. Nothing is drawn by hand.',
                   f'<div class="cols3">{tables}</div>',
                   'docs/views/build.py writes this page and docs/views/views.json (each view and its producer); '
                   'build.py --check compares labels, menu rows, colours and texts with the code.', rendered=[('made', 'build.py', [])])
        lines = ''.join(f'<li><b>{esc(item["surface"])}</b>: {esc(item["excluded"])}</li>'
                        for item in INVENTORY if item.get('excluded'))
        self.slide('fine-print', 'Chapter 9 · The fine print', 'What this deck does not show',
                   'Stand-ins: the agents\' own screens and the Directory (Yazi); the usage and jobs tabs run on a sample '
                   'machine. Times are a sample evening. The relays of version 4 ran with synthetic replies and a '
                   'tmux stand-in; the explorer records what a row would run and never runs it, and its replicas are '
                   'drawn from recorded data beside photographs of the real dialogs, as are the live dialogs of chapter 4 '
                   '(a switch shows the photograph) and the live menu rows laid over their captures. These surfaces have '
                   'no slide:',
                   f'<div class="card"><ul class="plain">{lines}</ul></div>',
                   'The inventory with each surface\'s slide or reason, and every reachable menu step with the clicks '
                   'that reach it, are in docs/views/views.json.')

    def page(self):
        first = self.slides[0]
        count = len(self.slides)
        first['html'] = (f'<section class="slide first" id="title" data-kicker="Views deck"><p class="kicker">Views deck · '
                         f'linux-terminal-agents-workbench</p><h1>{esc(first["headline"])}</h1><p class="lead">The terminal, '
                         f'the Workspace, every menu to click through, the dialogs, the relay itself under its legacy '
                         f'rules and under version 4, its folders, the memory, the clipboard and the colours, in {count} '
                         f'slides. Click through pairing two or four agents. The four-agent walk includes photographs. '
                         f'See all three team sizes at work. Each slide is a capture or a rendering made by '
                         f'docs/views/build.py from this checkout.</p><p class="meta">Sample folders under ~/projects; '
                         f'agent screens are stand-ins; no real agent, relay or desktop was used.</p></section>')
        body = '\n'.join(slide['html'] for slide in self.slides)
        data = json.dumps(deck_explorer.pack(self.explorer['page']), ensure_ascii=False,
                          separators=(',', ':')).replace('</', '<\\/')
        body += f'\n<script type="application/json" id="xdata">{data}</script>'
        css = STYLES.css() + ANIMATION_CSS + deck_explorer.css(self.look) + ARCH_CSS
        return TEMPLATE.replace('/*TERMINAL*/', css).replace('<!--SLIDES-->', body)


def explorer_box(guide=None, context='agent4'):
    """The frame of a menu explorer (deck_explorer.JS fills it): the places to right-click or the guide's buttons, the
    path so far, the replica and its note, and the real picture beside it (a button shows it on a phone)."""
    top = ('<span class="xctl"><button type="button" class="xnext go">Next</button> '
           '<button type="button" class="xagain">Start over</button></span>' if guide else
           '<span>Right-click on:</span><span class="xtabs"></span>')
    attribute = f'data-guide="{guide}"' if guide else f'data-context="{context}"'
    return (f'<div class="xp" {attribute}><div class="xtop">{top}<button type="button" class="xsidebtn">Compare with '
            f'the real one</button></div><div class="xcrumbs"></div><div><div class="xstage" role="group" '
            f'aria-label="a replica of the menu"></div><p class="xnote"></p></div><div class="xside"></div></div>')


def folded(files, folder):
    """Installed files under a folder, one line per role folder: files inside a folder named for a role (the role
    catalogue) are listed once, followed by the roles that have them: 'v3/four/<role>/1-brief.md, …  (auditor, coder)'."""
    groups, lines = {}, []
    for name in files:
        parts = name[len(folder):].split('/')
        if len(parts) >= 2 and palette.role(parts[-2]):
            key = '/'.join(parts[:-2] + ['<role>', ''])
            stems, roles = groups.setdefault(key, ([], []))
            if parts[-1] not in stems:
                stems.append(parts[-1])
            if parts[-2] not in roles:
                roles.append(parts[-2])
        else:
            lines.append(name[len(folder):])
    for key, (stems, roles) in groups.items():
        lines.append(f'{key}{", ".join(stems)}  ({", ".join(roles)})')
    return lines


def describe(path):
    """A file's own one-line description: its frontmatter description, else its first heading or line."""
    try:
        text = path.read_text(encoding='utf-8')
    except (OSError, UnicodeDecodeError):
        return ''
    found = re.search(r'^description:\s*(.+)$', text, re.M)
    if found:
        return found[1].strip().strip('"')
    for line in text.splitlines():
        line = line.strip().lstrip('#').strip()
        if line and not line.startswith(('---', '<!--')):
            return line[:110]
    return ''


STAGES = {2: 'two', 3: 'three', 4: 'four'}   # the stage's grid class by the number of agents


def animation(events, roles, pair, name=None):
    """A relay at work as CSS frames: the agents (role colour, state), the message being typed (its own text) and the
    strip under them (its own lines). An event may instead be a reply that sends nothing ('reply', with a 'note' on
    where it went) or what the human typed ('from': 'you'); an event with 'lines' brings the strip lines to show with it.
    Frames step every few seconds; reduced motion shows the last one."""
    frames, strip = [], []
    for e in events:
        sender, receiver = e.get('from'), e.get('to')
        if e.get('strip'):
            strip.append(e['strip'])
        shown_lines = e['lines'][-3:] if e.get('lines') is not None else strip[-3:]
        text = e.get('typed') or e.get('text') or ''
        cards = ''.join(f'<div class="agent g-{r}{" from" if r == sender else ""}{" to" if r == receiver else ""}">'
                        f'<b>{r.title()}</b><span>Agent {i}</span><em>'
                        f'{"Working" if r == receiver else "Finished" if r == sender else "Ready"}</em></div>'
                        for i, r in enumerate(roles, 1))
        message = ''
        if e.get('reply') is not None:
            message = (f'<div class="msg"><div class="mh">{esc(sender.title())} writes · {esc(e["note"])}</div>'
                       f'<pre>{esc(e["reply"])}</pre></div>')
        elif sender == 'you':
            message = f'<div class="msg"><div class="mh">You type to the {esc(receiver)}</div><pre>{esc(text)}</pre></div>'
        elif text:
            head, _, rest = text.partition('\n\n')
            message = f'<div class="msg"><div class="mh">{esc(head)}</div><pre>{esc(rest)}</pre></div>'
        frames.append(f'<div class="stage {STAGES[len(roles)]}">{cards}</div>{message}'
                      f'<figure class="screen sm">{term_html(chr(10).join(shown_lines), "the relay strip")}</figure>')
    seconds = 4.0
    total = seconds * len(frames)
    css, groups = [], []
    name = name or ('a2' if pair else 'a4')
    for n, body in enumerate(frames):
        a, b = 100 * n / len(frames), 100 * (n + 1) / len(frames)
        steps = (f'0%{{opacity:1}}{b:.2f}%{{opacity:0}}100%{{opacity:0}}' if n == 0 else
                 f'0%{{opacity:0}}{a:.2f}%{{opacity:1}}100%{{opacity:1}}' if n == len(frames) - 1 else
                 f'0%{{opacity:0}}{a:.2f}%{{opacity:1}}{b:.2f}%{{opacity:0}}100%{{opacity:0}}')
        css.append(f'@keyframes {name}{n}{{{steps}}}.{name}.run .f{n}{{animation:{name}{n} {total:.0f}s steps(1,end) infinite}}')
        groups.append(f'<div class="frame f{n}{" last" if n == len(frames) - 1 else ""}">{body}</div>')
    # Each frame holds its whole message; while it moves the box shows its start. "Read messages" lays every message
    # out in order, outside the moving frames, from the same content (decision: plain-and-true-views).
    return (f'<style>{"".join(css)}</style><details class="readall"><summary>Read messages</summary></details>'
            f'<div class="anim {name} run" aria-label="the relay at work, animated">{"".join(groups)}</div>')


# --- version 4 from the runs (deck_v4.py): what the slides read from a run's log ------------------------------------------

def sender_of(text):
    """Who wrote a delivery, from its first bracket: a role, 'relay' or 'human'."""
    found = re.match(r'\[([a-z]+)', text)
    return found[1] if found else 'relay'


SILENT = {'PAIR-WAIT', 'PAIR-NOTHING', 'PAIR-DONE', 'PAIR-ASK', 'PAIR-ACCEPT', 'PAIR-NOTE'}   # send nothing to an agent
SENDING = {'PAIR-REQUEST', 'PAIR-REPLY', 'PAIR-FYI', 'PAIR-HANDOFF', 'PAIR-RESULT', 'PAIR-NOW'}


def v4_frames(log):
    """The animation of a run, from the first message after the briefs to PAIR-DONE: each delivery (its sender and
    receiver, its exact text), each reply that sends nothing to an agent, and what the human typed; each frame with the
    strip lines written up to and right after it."""
    frames, strip, started = [], [], False
    for e in log:
        if e['kind'] == 'strip':
            strip.append(e['line'])
            if frames:
                frames[-1]['lines'] = list(strip)
            continue
        if e['kind'] == 'paste' and not started:
            started = '· the task #' in e['text'] or 'the relay is ready]' in e['text']
        if not started:
            continue
        if e['kind'] == 'paste':
            if 'relay off]' not in e['text']:
                frames.append({'from': sender_of(e['text']), 'to': e['to'], 'typed': e['text'], 'lines': list(strip)})
        elif e['kind'] == 'turn':
            words = set(e['words'])
            if e['origin'] == 'you':
                frames.append({'from': e['role'], 'to': None, 'reply': e['reply'], 'note': 'its answer stays with you',
                               'lines': list(strip)})
            elif words & SILENT and not words & SENDING:
                frames.append({'from': e['role'], 'to': None, 'reply': e['reply'], 'lines': list(strip),
                               'note': 'the relay ends' if 'PAIR-DONE' in words else 'nothing goes to an agent'})
        elif e['kind'] == 'human':
            frames.append({'from': 'you', 'to': e['role'], 'text': e['text'], 'lines': list(strip)})
    return frames


def first_paste(log, role):
    return next(e['text'] for e in log if e['kind'] == 'paste' and e['to'] == role)


def tail(text, paragraphs):
    """The last paragraphs of a text, after a mark that the rest is above."""
    parts = text.split('\n\n')
    return text if len(parts) <= paragraphs else '…\n\n' + '\n\n'.join(parts[-paragraphs:])


def quote_card(role, title, text):
    """A quoted text in a card: its role once on a dark sample, then what the card shows in ink."""
    said = ' '.join(part for part in (role_word(role) if role in palette.ROLES else '',
                                      esc(title) if title != role else '') if part)
    return (f'<div class="card"><div class="who">{said}</div>'
            f'<pre class="quote scroll">{esc(text)}</pre></div>')


def relay_lines(log):
    """[(what the message is, its receiver, the relay line under it)] for each kind of delivery in the runs, the first
    of each kind."""
    found, seen = [], set()
    for e in log:
        if e['kind'] != 'paste' or '\n[relay → ' not in e['text']:
            continue
        head = e['text'].split('\n', 1)[0]
        what = head.split(' · ', 3)[-1].rstrip(']') if head.count(' · ') >= 2 else head
        what = re.sub(r'#\d+', '#n', what)
        line = e['text'].rsplit('\n[relay → ', 1)[1].split('] ', 1)[1]
        if what not in seen:
            seen.add(what)
            found.append((what, e['to'], line))
    return found


def chain_table(log):
    """A run as a table: each turn (time, who, its words, its first line) and each delivery (time, the relay → whom,
    its bracket, its relay line), from the first message after the briefs."""
    rows, started = [], False
    for e in log:
        if e['kind'] == 'paste':
            started = started or '· the task #' in e['text']
            if not started or 'relay off]' in e['text']:
                continue
            head = e['text'].split('\n', 1)[0]
            line = e['text'].rsplit('\n[relay → ', 1)
            line = ('[relay → ' + line[1]) if len(line) == 2 else ''
            rows.append(f'<tr class="del"><td class="tm">{e["at"]}</td><td>relay → {role_word(e["to"])}</td><td><code>{esc(head)}</code></td><td class="small">{esc(line[:240])}</td></tr>')
        elif e['kind'] == 'turn' and started:
            words = ', '.join(e['words']) or '(plain text)'
            who = (f'{role_word(e["role"])} '
                   + ('answers you' if e['origin'] == 'you' else 'writes'))
            first = e['reply'].split('\n')
            said = first[1] if len(first) > 1 and first[0].startswith('PAIR-') else first[0]
            rows.append(f'<tr><td class="tm">{e["at"]}</td><td>{who}</td><td><code>{esc(words)}</code></td>'
                        f'<td class="small">{esc(said)}</td></tr>')
        elif e['kind'] == 'human' and started:
            rows.append(f'<tr><td class="tm">{e["at"]}</td><td>{role_word("you")} type to '
                        f'the {esc(e["role"])}</td><td><code>(no header)</code></td><td class="small">{esc(e["text"])}</td></tr>')
        elif e['kind'] == 'answer' and started:
            rows.append(f'<tr><td class="tm">{e["at"]}</td><td>{role_word("you")} answer '
                        f'from the menu</td><td><code>Answer</code></td><td class="small">{esc(e["text"])}</td></tr>')
    return f'<table class="t chain">{"".join(rows)}</table>'


def word_effects(log):
    """[(word, who wrote it, what the strip said happened)] for the first use of each word: the strip lines its turn
    wrote, their time stamps left off."""
    found, current = {}, []
    for e in log:
        if e['kind'] == 'turn':
            current = [word for word in e['words'] if word not in found]
            for word in current:
                found[word] = [e['role'], []]
        elif e['kind'] == 'strip':
            words = plain(e['line']).split('  ', 1)[-1]
            for word in current:
                found[word][1].append(words)
        elif e['kind'] in ('human', 'answer'):
            current = []
    return [(word, role, ' / '.join(lines[:2]) or '(no strip line)') for word, (role, lines) in found.items()]


# What each file of a relay folder holds (one line each). The build stops when the folder of a run holds a file this
# does not describe.
RELAY_FOLDER = {
    'config.json': 'The relay as it was started: its shape, protocol, members, panes, folder, task and reference folder.',
    'status.json': 'What the menu and the strip read now: running or paused, who holds what, the open question.',
    'events/': 'Where the hooks drop one file per turn start, turn end or failure.',
    'events/done/': 'Events already applied, kept in order.',
    'control/': 'Where the menu drops your controls (pause, resume, answer, end); the relay takes each once.',
    'controls/': "This relay's own read-only copy of the reference files its briefs name.",
    'controls/README.md': 'Which role folder is whose.',
    'controls/<role>/': "One role's files: who it is, its words with examples, examples, the relay's notes.",
    'journal-v4.db': 'The journal (SQLite): every input once, with its outcome and the state it left; a reopen starts here.',
    'journal-v4.lock': 'Held while a relay process runs, so a second one cannot open the journal.',
    'notes.md': 'Notes for you: PAIR-NOTE, the summary of PAIR-DONE, what was left open.',
    'conversation.md': 'Everything typed to each agent, under its time and who → whom.',
    'relay.log': 'Every strip line, plain.',
    'relay.ansi': 'The same lines in their colours, for the relay log tab.',
}


# The Archify diagrams in the deck: step buttons, the lit part (everything else faded, as story-deck's archify_steps.py
# fades it), its arrows moving, and a box under the pointer lit with its neighbours. Opacity only: Archify's own rules
# (deck_arch.extract) give the diagram its colours.
ARCH_CSS = ('.archbox{display:flex;flex-direction:column;gap:8px}.archsteps{display:flex;flex-wrap:wrap;gap:6px}'
            '.archsteps button{font:inherit;font-size:.8em;padding:.3em .8em;border-radius:6px;border:1px solid var(--line);'
            'background:var(--card);color:var(--ink);cursor:pointer}.archsteps button.on{background:var(--ink);color:var(--card)}'
            '.archtext{margin:0;font-size:.9em;color:var(--body);min-height:2.6em}'
            '.arch{background:var(--card);border:1px solid var(--line);border-radius:14px;padding:6px;overflow:auto}'
            '.arch svg{width:100%;height:auto;display:block;max-height:50vh}'
            '.arch.tall{max-height:54vh}.arch.tall svg{width:min(100%,920px);min-width:860px;max-height:none;margin:0 auto}'
            '.t.made{font-size:.74em}.t.made td{padding:.18em .4em}'
            '.arch [data-node-id],.arch [data-edge-id]{transition:opacity .3s}.arch [data-node-id]{cursor:pointer}'
            '.arch.lit [data-node-id]:not(.on){opacity:.14}.arch.lit [data-edge-id]:not(.on){opacity:.1}'
            '.arch.lit [data-edge-id].on path{stroke-dasharray:7 5;animation:archflow 1.1s linear infinite}'
            '@keyframes archflow{to{stroke-dashoffset:-24}}'
            '@media (prefers-reduced-motion:reduce){.arch.lit [data-edge-id].on path{animation:none}}'
            '.t.tree code{white-space:pre}.walkshots[hidden]{display:none}'
            # On a phone a diagram keeps a readable size and scrolls sideways, as whole screens do.
            '@media (max-width:760px){.arch svg{max-height:none;min-width:760px}.arch{max-height:62vh}'
            '.archsteps button{font-size:.74em}}')

EXTRA_JS = """
(function(){
  [].forEach.call(document.querySelectorAll('img[data-same]'),function(i){
    var s=document.getElementById(i.getAttribute('data-same')); if(s) i.src=s.getAttribute('src');});
  [].forEach.call(document.querySelectorAll('.archbox'),function(box){
    var arch=box.querySelector('.arch'), steps=JSON.parse(arch.getAttribute('data-steps')), text=box.querySelector('.archtext');
    var buttons=[].slice.call(box.querySelectorAll('.archsteps button')), current=0;
    function all(s){return [].slice.call(arch.querySelectorAll(s));}
    function light(nodes,edges){
      arch.classList.toggle('lit',!!(nodes&&nodes.length));
      all('[data-node-id]').forEach(function(n){n.classList.toggle('on',(nodes||[]).indexOf(n.getAttribute('data-node-id'))>=0);});
      all('[data-edge-id]').forEach(function(e){e.classList.toggle('on',(edges||[]).indexOf(e.getAttribute('data-edge-id'))>=0);});
    }
    function show(i){current=i;buttons.forEach(function(b,k){b.classList.toggle('on',k===i);});
      text.textContent=steps[i].text;light(steps[i].nodes,steps[i].edges);
      var lit=arch.querySelector('[data-edge-id].on');
      if(arch.classList.contains('tall')){
        arch.scrollTop=lit?lit.getBoundingClientRect().top-arch.getBoundingClientRect().top+arch.scrollTop-60:0;}}
    buttons.forEach(function(b,i){b.addEventListener('click',function(){show(i);});});
    all('[data-node-id]').forEach(function(n){
      n.addEventListener('mouseenter',function(){
        var id=n.getAttribute('data-node-id'), nodes=[id], edges=[];
        all('[data-edge-id]').forEach(function(e){
          if(e.getAttribute('data-edge-from')===id||e.getAttribute('data-edge-to')===id){
            edges.push(e.getAttribute('data-edge-id'));nodes.push(e.getAttribute('data-edge-from'),e.getAttribute('data-edge-to'));}});
        light(nodes,edges);});
      n.addEventListener('mouseleave',function(){show(current);});
    });
    show(0);
  });
  // the relay's tabs: a click or Left and Right on the strip shows one tab's capture
  [].forEach.call(document.querySelectorAll('.rtabs'),function(box){
    var tabs=[].slice.call(box.querySelectorAll('[role=tab]')), panels=[].slice.call(box.querySelectorAll('[role=tabpanel]'));
    function pick(n,focus){tabs.forEach(function(t,k){var on=k===n;t.classList.toggle('on',on);t.setAttribute('aria-selected',on?'true':'false');
      t.tabIndex=on?0:-1;panels[k].classList.toggle('on',on);});if(focus)tabs[n].focus();}
    tabs.forEach(function(t,n){t.addEventListener('click',function(){pick(n);});
      t.addEventListener('keydown',function(e){var d=e.key==='ArrowRight'?1:e.key==='ArrowLeft'?-1:0;
        if(d){pick((n+d+tabs.length)%tabs.length,true);e.preventDefault();e.stopPropagation();}});});
  });
})();
"""

ANIMATION_CSS = (f'.anim{{position:relative;min-height:22em}}.anim .frame{{position:absolute;inset:0;opacity:0}}'
                 f'.anim .frame.last{{opacity:1}}.anim.run .frame.last{{opacity:0}}'
                 f'.stage{{display:grid;gap:.6em}}.stage.two{{grid-template-columns:1fr 1fr}}.stage.four{{grid-template-columns:repeat(4,1fr)}}.stage.three{{grid-template-columns:repeat(3,1fr)}}'
                 f'.agent{{background:{palette.BACKGROUND};color:{palette.TEXT};border:2px solid {palette.EDGE};border-radius:10px;'
                 f'padding:.4em .6em;font:600 .8em "JetBrains Mono",monospace;display:flex;gap:.6em;align-items:baseline}}'
                 f'.agent b{{color:var(--c)}}.agent em{{font-style:normal;color:{palette.SIDE};margin-left:auto}}'
                 f'.agent.to{{border-color:{palette.READ}}}.agent.to em{{color:{palette.TIME}}}.agent.from em{{color:{palette.DONE}}}'
                 # scoped to the animation: the dialogs' message text is .xx.msg, in the dialog's own font
                 f'.anim .msg{{background:{palette.BACKGROUND};color:{palette.READ};border-radius:10px;margin:.6em 0;padding:.5em .8em;'
                 f'font:.72em/1.35 "JetBrains Mono",monospace}}.anim .msg .mh{{color:{palette.SIDE};font-weight:700}}'
                 f'.anim .msg pre{{margin:.3em 0 0;white-space:pre-wrap;max-height:9.5em;overflow:hidden}}'
                 f'.readall summary{{cursor:pointer;color:var(--ink);font-size:.86em;width:fit-content}}'
                 f'.readall[open]+.anim{{min-height:0}}.readall[open]+.anim .frame{{position:static;opacity:1!important;'
                 f'animation:none!important}}.readall[open]+.anim .stage,.readall[open]+.anim .screen{{display:none}}'
                 f'.readall[open]+.anim .msg pre{{max-height:none}}'
                 f'@media (prefers-reduced-motion:reduce){{.anim .frame{{animation:none!important;opacity:0}}.anim .frame.last{{opacity:1!important}}}}')


CLIPBOARD_SAMPLES = [('npm run build -- --watch', 0.4), ('https://example.org/docs/exports', 6),
                     ('~/projects/demo-site/src/report.js', 12),
                     ('Add a CSV and a PDF export to the reports page.\nKeep the header on every page.\nCheck each column.', 26),
                     ('git log --oneline -5', 48), ('Step 1 is done and checked;\nstep 2 (PDF) is next.', 130),
                     ('https://example.org/library/tables', 300)]
CLIPBOARD_COPIES = 1284   # how many copies the sample list holds (the count in its footer)


def clipboard_model(stage):
    """The clipboard list's words, all from extension.js: its labels (search hint, close button, footer hint, name) read
    from the source, and each row's first line, kind, line count and age, and the footer's count, computed by the
    extension's own functions and expressions (run in gjs) on sample copies."""
    source = (CLIPBOARD / 'extension.js').read_text()

    def found(pattern, what, flags=re.S):
        match = re.search(pattern, source, flags)
        if not match:
            raise RuntimeError(f'extension.js: {what} not found: the clipboard view needs its source read again')
        return match[1]

    labels = {'search': found(r"hint_text:\s*'([^']*)'", 'the search hint'),
              'close': found(r"style_class: 'clipboard-list-close',\s*label: '([^']*)'", 'the close button'),
              'hint': found(r"text: '([^']*)',\s*style_class: 'clipboard-list-hint',", 'the footer hint'),
              'name': found(r"text: '([^']*)', style_class: 'clipboard-list-name'", "the list's name")}
    total = found(r'const total = (`[^`]*`);', "the footer's count")
    functions = [found(rf'^((?:const {name} = .*?;|function {name}\(.*?^\}}))$', name, re.M | re.S)
                 for name in ('thousands', 'lineCount', 'firstLine', 'kind', 'age')]
    now = 1_800_000_000_000_000
    entries = [{'text': text, 'time': now - int(minutes * 60e6)} for text, minutes in CLIPBOARD_SAMPLES]
    script = ('\n'.join(functions) + f'\nconst entries = {json.dumps(entries)};\nconst now = {now};\n'
              f'const history = {{length: {CLIPBOARD_COPIES}}};\nconst total = {total};\n'
              'print(JSON.stringify({rows: entries.map(e => ({first: firstLine(e.text), kind: kind(e.text), '
              'lines: lineCount(e.text), size: thousands(lineCount(e.text)), age: age(e.time, now)})), count: total}));')
    gjs = shutil.which('gjs', path='/usr/bin:/bin')
    if not gjs:
        raise RuntimeError('gjs is needed for the clipboard view')
    computed = json.loads(stage.run([gjs, '-c', script]).stdout)
    labels['count'] = computed['count']
    return {'labels': labels, 'rows': computed['rows']}


def clipboard_view(model):
    """The clipboard list, laid out as extension.js builds it (header, list and preview, footer), styled by its own
    stylesheet.css, every word from clipboard_model()."""
    labels, rows = model['labels'], model['rows']
    css = (CLIPBOARD / 'stylesheet.css').read_text()
    css = re.sub(r'/\*.*?\*/', '', css, flags=re.S)
    # St's names for the web's: spacing is gap, icon-size has no meaning here; every rule scoped to the view.
    css = css.replace('spacing:', 'gap:').replace('icon-size:', '--icon-size:')
    css = re.sub(r'(^|})\s*([^{}]+)\{', lambda m: m[1] + ','.join('.clipview ' + sel.strip() for sel in m[2].split(',')) + '{', css)
    css = css.replace(':selected', '.selected').replace('StLabel.hint-text', '.hint-text')
    items = []
    for number, row in enumerate(rows):
        detail = f'<span class="clipboard-list-kind">{esc(row["kind"])}</span>'
        if row['lines'] > 1:
            detail += f'<span class="clipboard-list-dot"> · </span><span class="clipboard-list-size">{esc(row["size"])} lines</span>'
        detail += (f'<span class="clipboard-list-dot"> · </span><span class="clipboard-list-age {row["age"][1]}">'
                   f'{esc(row["age"][0])}</span>')
        items.append(f'<div class="clipboard-list-item{" selected" if number == 3 else ""}"><div class="clipboard-list-bar">'
                     f'</div><div class="clipboard-list-copy"><div class="clipboard-list-text">{esc(row["first"])}</div>'
                     f'<div class="clipboard-list-details">{detail}</div></div></div>')
    preview = esc(CLIPBOARD_SAMPLES[3][0])
    # The search box's icon is GNOME's edit-find-symbolic; ⌕ stands in for that icon only.
    return (f'<style>{css}.clipview{{font-family:Ubuntu,"Ubuntu Sans",sans-serif;font-size:13px;max-width:930px}}'
            f'.clipview .clipboard-list-dialog{{display:flex;flex-direction:column}}.clipview .clipboard-list-header,'
            f'.clipview .clipboard-list-body,.clipview .clipboard-list-footer,.clipview .clipboard-list-item,'
            f'.clipview .clipboard-list-details{{display:flex}}.clipview .clipboard-list-search{{flex:1}}'
            f'.clipview .clipboard-list-scroll{{height:auto;width:360px}}.clipview .clipboard-list-preview{{height:auto;flex:1;width:auto}}'
            f'.clipview .clipboard-list-copy{{flex:1}}.clipview .clipboard-list-preview-text{{white-space:pre-wrap}}'
            f'.clipview .clipboard-list-hint:first-child{{flex:1}}</style>'
            f'<div class="clipview" role="img" aria-label="the clipboard list"><div class="clipboard-list-dialog">'
            f'<div class="clipboard-list-header"><div class="clipboard-list-search"><span class="hint-text">⌕  '
            f'{esc(labels["search"])}</span></div><div class="clipboard-list-close">{esc(labels["close"])}</div></div>'
            f'<div class="clipboard-list-body"><div class="clipboard-list-scroll">{"".join(items)}</div>'
            f'<div class="clipboard-list-preview"><div class="clipboard-list-preview-text">{preview}</div></div></div>'
            f'<div class="clipboard-list-footer"><span class="clipboard-list-hint">{esc(labels["hint"])}</span>'
            f'<span class="clipboard-list-hint clipboard-list-count">{esc(labels["count"])}</span>'
            f'<span class="clipboard-list-name">{esc(labels["name"])}</span></div></div></div>')


def memory_model(stage):
    """~/ai-memory as an installation leaves it: the installer run for the agents component (which brings the memory)
    into a scratch target home, under the stage's safe environment. Returns its tree, each file's own first heading or
    description, and where the two agents' instruction files point."""
    target = stage.scratch / 'installed'
    target.mkdir()
    stage.run([sys.executable, '-m', 'installer', '--install', '--only', 'agents', '--target-home', target], cwd=REPO,
              timeout=300)
    memory = target / 'ai-memory'
    tree, about = [], {}
    for path in sorted(memory.rglob('*')):
        rel = path.relative_to(memory)
        if rel.parts[0] == '.git':
            continue
        tree.append(f'{rel}/' if path.is_dir() else str(rel))
        if path.is_file():
            about[str(rel)] = describe(path)
    links = {}
    for name in ('.claude/CLAUDE.md', '.codex/AGENTS.md'):
        path = target / name
        if path.is_symlink():
            links[name] = 'a link to ~/' + str(Path(os.path.realpath(path)).relative_to(target.resolve()))
        elif path.is_file():
            lines = [line.strip() for line in path.read_text().splitlines() if line.strip().startswith('@')]
            links[name] = 'imports ' + ', '.join(lines) if lines else describe(path)
    return {'tree': tree, 'about': about, 'links': links, 'installed': installed_layout(target)}


# The folders an installation fills, each with what it holds. Inside the library folder and the folders of commands and
# tmux settings each entry is listed with its own first line of description.
INSTALLED = [
    ('.local/share/workbench/lib', 'The Python libraries of the Workspace and the relay (wb_workspace, wb_relay)'),
    ('.local/bin', 'The commands'),
    ('.config/tmux', "tmux's settings"),
    ('.local/share/workspace', "The Workspace's own files: workspace.py, menu.py, palette.py, the dialog and its theme"),
    ('.local/share/agent-pair', "The relay's version 3 code, kept for relays of four started under it"),
    ('.local/state/agent-pair', "The relay's state: made when the first relay starts, each relay's folder in pairs/<id>/"),
]


def command_about(path):
    """A command's own first line of description: its docstring's or its first comment's, past the #! line."""
    try:
        text = path.read_text(encoding='utf-8')
    except (OSError, UnicodeDecodeError):
        return ''
    def sentence(words):
        words = ' '.join(words.split())
        return (words.split('. ')[0].rstrip('.') + '.')[:150] if words else ''
    found = re.search(r'^(?:"""|\'\'\')(.+?)(?:"""|\'\'\'|\n\n)', text, re.M | re.S)
    if found:
        return sentence(found[1])
    lines = [line for line in text.splitlines() if not line.startswith('#!')]
    block = []
    for line in lines:
        if line.startswith('#') and line.lstrip('#').strip() and not line.lstrip('#').strip().startswith('---'):
            block.append(line.lstrip('#').strip())
        elif block:
            break
    if block:
        return sentence(' '.join(block))
    code = next((line.strip() for line in lines if line.strip()), '')
    return f'runs: {code}'[:150] if code else ''


def installed_layout(target):
    """[(path under the home, what it holds)] for INSTALLED in an installation into target: the library generations
    and the link to the one in use, every command and tmux file with its own description."""
    rows = []
    for folder, about in INSTALLED:
        rows.append((folder + '/', about))
        path = target / folder
        if not path.is_dir():
            continue
        for entry in sorted(path.iterdir()):
            rel = f'{folder}/{entry.name}'
            if folder.endswith('lib'):
                # A generation is named after its contents' digest: shown as gen-<digest>, so the deck does not change
                # with every library edit.
                if entry.is_symlink():
                    rows.append((rel, 'a link to the generation in use'))
                elif entry.is_dir() and entry.name.startswith('gen-'):
                    rows.append((f'{folder}/gen-<digest>/', 'one installed generation, named after its contents: ' + ', '.join(
                        sorted(p.name for p in entry.iterdir() if p.is_dir() and not p.name.startswith('__')))))
            elif folder in ('.local/bin', '.config/tmux') and entry.is_file():
                rows.append((rel, command_about(entry) or describe(entry)))
    return rows


# --- the inventory: every surface, its slide or why it has none --------------------------------------------------------

INVENTORY = [
    {'id': 'pane-label', 'surface': 'Pane label (name and state)', 'slides': ['workspace-1', 'workspace-4']},
    {'id': 'active-border', 'surface': 'Heavy white border round the pane you are in', 'slides': ['workspace-2']},
    {'id': 'role-label', 'surface': 'Role label in a relay', 'slides': ['pair', 'four']},
    {'id': 'strip-title', 'surface': 'Relay strip title', 'slides': ['pair', 'four']},
    {'id': 'strip-state', 'surface': 'Relay strip state word and PC-off flag', 'slides': ['four']},
    {'id': 'strip-lines', 'surface': 'Relay strip lines', 'slides': ['pair', 'four', 'pair-animated', 'four-animated',
                                                                   'v4-pair-animated', 'v4-four-animated',
                                                                   'v4-three-animated']},
    {'id': 'tab-strip', 'surface': 'Tab strip', 'slides': ['four', 'relay-tabs']},
    {'id': 'window-title', 'surface': 'Window title with coloured dots', 'slides': ['workspace-1']},
    {'id': 'first-list', 'surface': 'Right-click first list on an agent', 'slides': ['right-click']},
    {'id': 'first-list-directory', 'surface': 'First list on the Directory', 'slides': ['right-click-elsewhere']},
    {'id': 'first-list-relay', 'surface': 'First list on a relay strip', 'slides': ['right-click-elsewhere']},
    {'id': 'first-list-countdown', 'surface': 'First list during a PC shutdown countdown',
     'excluded': 'one more row ("Cancel PC shutdown (HH:MM)") in the same list; the countdown is not staged'},
    {'id': 'solo-menu', 'surface': 'Plain-terminal agent menu and its Close step', 'slides': ['plain-terminal']},
    {'id': 'solo', 'surface': 'One agent in a plain terminal', 'slides': ['plain-terminal']},
    {'id': 'tab-log', 'surface': 'Relay log tab', 'slides': ['relay-tabs']},
    {'id': 'tab-conversation', 'surface': 'Conversation tab', 'slides': ['relay-tabs']},
    {'id': 'tab-jobs', 'surface': 'Agent jobs tab', 'slides': ['relay-tabs']},
    {'id': 'tab-usage', 'surface': 'System usage tab', 'slides': ['relay-tabs']},
    {'id': 'directory', 'surface': 'Directory sidebar (Yazi)', 'slides': ['workspace-4'],
     'note': 'a stand-in: the Yazi snap may write to the real home'},
    {'id': 'viewers', 'surface': 'Viewer panes: Preview, Logs, Changes, History',
     'excluded': 'third-party programs (glow, tail, git diff, atuin) in an ordinary labelled pane'},
    {'id': 'notices', 'surface': 'tmux notices ("… is a tab: …")',
     'excluded': 'a five-second line in the status bar; the build waits until it has gone'},
    {'id': 'terminal-samples', 'surface': 'agent-pair colours, palette.py sample, agent-pair status',
     'slides': ['colours', 'needs-you']},
    {'id': 'terminal-look', 'surface': 'Ghostty theme, prompt and agent themes', 'slides': ['colours'],
     'note': 'the theme slots; the prompt itself is not shown'},
    {'id': 'menu-steps', 'surface': 'Every step after the first list', 'slides': ['explorer', 'four-path', 'select', 'new-pair']},
    {'id': 'explorer', 'surface': 'Every menu step and what each final row does, clickable', 'slides': ['explorer']},
    {'id': 'pairing-paths', 'surface': 'Pair two and pair four, from the right-click to a running relay',
     'slides': ['pair-path', 'four-path']},
    {'id': 'breadcrumb', 'surface': 'The path so far above each step', 'slides': ['explorer', 'four-path']},
    {'id': 'workspaces', 'surface': 'Workspaces list', 'slides': ['workspaces']},
    {'id': 'new-workspace', 'surface': 'New workspace', 'slides': ['workspaces']},
    {'id': 'folder-chooser', 'surface': 'Folder chooser (zenity --file-selection)',
     'excluded': "GNOME's own file chooser, not styled by the Workspace"},
    {'id': 'typing-box', 'surface': 'Typing boxes (Rename, Find file, …)', 'slides': ['buttons']},
    {'id': 'message', 'surface': 'Message box with a lone OK', 'slides': ['needs-you']},
    {'id': 'status-box', 'surface': 'Relay status box', 'slides': ['needs-you']},
    {'id': 'question-box', 'surface': 'Question box', 'slides': ['needs-you', 'hover']},
    {'id': 'notes-box', 'surface': 'Notes for you', 'slides': ['needs-you']},
    {'id': 'task-box', 'surface': 'Task box', 'slides': ['pair-path', 'four-path']},
    {'id': 'result-lists', 'surface': 'Search results, Files, Matching output',
     'excluded': 'the same list dialog as every step, filled by rg or fdfind'},
    {'id': 'directory-actions', 'surface': 'Directory actions', 'excluded': 'opened from Yazi, which is a stand-in here'},
    {'id': 'relay-dialogs', 'surface': "agent-pair's own dialogs (New pair window, Unpair question)",
     'slides': ['new-pair', 'buttons']},
    {'id': 'older-lists', 'surface': "Older action lists in workspace action() ('*-menu')",
     'excluded': 'superseded by the right-click menu; kept in the code for older callers'},
    {'id': 'clipboard', 'surface': 'Clipboard list (Super+V)', 'slides': ['clipboard'],
     'note': 'rendered from the extension\'s own CSS and functions, not captured'},
    {'id': 'notifications', 'surface': 'Desktop notifications and the dock icon',
     'excluded': "GNOME draws notifications, in plain text; the icon is a static picture"},
    {'id': 'briefs', 'surface': 'What the agents get at the start', 'slides': ['briefs-pair', 'briefs-four', 'v4-briefs',
                                                                                'v4-briefs-four', 'v4-start']},
    {'id': 'v4-texts', 'surface': 'Version 4: the relay line, the brief again, READY, the activation, the end notes',
     'slides': ['v4-relay-line', 'v4-again', 'v4-start', 'v4-end']},
    {'id': 'relay-architecture', 'surface': 'The relay\'s parts and one request through them (Archify)',
     'slides': ['relay-architecture', 'relay-sequence']},
    {'id': 'default-protocol', 'surface': 'Which rules a new relay runs, and how to switch', 'slides': ['default-protocol']},
    {'id': 'relay-folder', 'surface': 'A relay\'s folder', 'slides': ['relay-folder']},
    {'id': 'installed', 'surface': 'The installed layout', 'slides': ['installed']},
    {'id': 'chain', 'surface': 'How the agents divide the work, and which word goes where',
     'slides': ['chain', 'words', 'v4-chain-pair', 'v4-chain-four', 'v4-words']},
    {'id': 'memory', 'surface': 'The ~/ai-memory folder', 'slides': ['memory']},
    {'id': 'colours', 'surface': 'The colour scheme and its meanings', 'slides': ['colours', 'buttons']},
]


# --- the page template (story-deck) -------------------------------------------------------------------------------

CSS = """
:root{--paper:%(paper)s;--card:%(card)s;--ink:%(ink)s;--ink2:%(ink2)s;--line:%(line)s;--sky:%(sky)s;--blue:%(blue)s;
--pinkdeep:%(pinkdeep)s;--green:%(green)s;--amber:%(amber)s;--quote:%(quote)s;--body:%(body)s;--red:%(red)s;color-scheme:light}
html,body{margin:0;background:var(--paper);color:var(--ink)}
body{font-family:system-ui,-apple-system,"Segoe UI",Roboto,Helvetica,Arial,sans-serif;font-size:clamp(14px,1.02vw,17px);line-height:1.45;-webkit-text-size-adjust:100%%}
.slide{min-height:100vh;min-height:100dvh;box-sizing:border-box;padding:clamp(14px,2.2vh,32px) clamp(14px,4vw,72px) 80px;display:flex;flex-direction:column;justify-content:center;gap:clamp(6px,1.2vh,16px);border-bottom:1px solid var(--line)}
.js .slide{display:none;border-bottom:0}.js .slide.on{display:flex}
.kicker{font-family:"JetBrains Mono",ui-monospace,Menlo,Consolas,monospace;font-size:clamp(11px,.85vw,13px);color:var(--sky);margin:0}
h1,h2{font-family:Georgia,"Times New Roman",serif;font-weight:500;letter-spacing:-.01em;margin:.15em 0 .2em;text-wrap:balance}
h1{font-size:clamp(34px,5.2vw,76px);line-height:1.04;max-width:16ch}h2{font-size:clamp(22px,2.4vw,36px);line-height:1.1}
.lead{font-size:clamp(14px,1.1vw,18px);color:var(--ink2);max-width:100ch;margin:0}.slide.first .lead{font-size:clamp(17px,1.7vw,26px);max-width:44ch}
.meta{font-family:"JetBrains Mono",ui-monospace,monospace;font-size:.8em;color:var(--ink2)}
.body{display:flex;flex-direction:column;gap:clamp(8px,1.2vh,14px);min-width:0}
.card{background:var(--card);border:1px solid var(--line);border-radius:14px;padding:clamp(8px,1vw,16px);min-width:0}
.card h3{font-size:1em;margin:0 0 .35em}.card p,.card li{color:var(--body);margin:.25em 0}
.cols2{display:grid;gap:clamp(10px,1.2vw,18px);grid-template-columns:1fr 1fr;align-items:start}.cols2.wide-left{grid-template-columns:1.5fr 1fr}
.cols3{display:grid;gap:clamp(10px,1.2vw,18px);grid-template-columns:repeat(3,1fr);align-items:start}
.cols4{display:grid;gap:clamp(8px,1vw,14px);grid-template-columns:repeat(4,1fr);align-items:start}
.stack{display:flex;flex-direction:column;gap:clamp(8px,1vw,14px)}.cols2>*,.cols3>*,.stack>*{min-width:0}
.small{font-size:.86em;color:var(--ink2)}.foot{font-size:.76em;color:var(--ink2);max-width:140ch;margin:0}.cap{font-size:.78em;color:var(--ink2);margin-top:.25em}
.quote{font-family:"JetBrains Mono",ui-monospace,monospace;font-size:.72em;background:var(--quote);border-radius:6px;padding:.55em .8em;margin:.35em 0;white-space:pre-wrap;overflow-wrap:anywhere}.card .quote{background:none;padding:.2em 0}
.scroll{max-height:46vh;overflow:auto}.scrollbox{max-height:56vh;overflow:auto}
.who{font-family:"JetBrains Mono",ui-monospace,monospace;font-size:.78em;font-weight:700}
.rw{background:%(background)s;padding:0 .3em;border-radius:3px}.dk{background:%(background)s;color:%(textcolour)s;padding:.05em .35em;border-radius:3px;line-height:1.75;-webkit-box-decoration-break:clone;box-decoration-break:clone}
.legend{display:flex;flex-wrap:wrap;gap:.3em 1.4em;font-size:.84em;color:var(--ink2)}.legend.wide{gap:.4em 1.6em}
.legend i{display:inline-block;width:11px;height:11px;border-radius:50%%;margin-right:.45em;vertical-align:-1px;border:1px solid var(--ink2)}
table.t{border-collapse:collapse;width:100%%;font-size:.86em}table.t td{border-bottom:1px solid var(--line);padding:.3em .5em;vertical-align:top}
table.t td.tm{font-family:"JetBrains Mono",monospace;color:var(--sky);white-space:nowrap}table.chain tr.del td{background:var(--quote)}
code{font-family:"JetBrains Mono",ui-monospace,monospace;font-size:.88em}
ul.plain{margin:.2em 0;padding-left:1.2em}ul.rows{list-style:none;margin:0;padding:0;font-size:.86em}ul.rows li.dim{opacity:.45}
.map .card{padding:.6em .8em}.mem .card p{margin:.15em 0}
figure{margin:0}.dlg img{display:block;max-width:100%%;height:auto;border-radius:12px}
.screen{background:%(background)s;border-radius:12px;padding:6px 10px;overflow:auto;width:fit-content;max-width:100%%;box-sizing:border-box}
.screen .tbar{font:12px Ubuntu,"Ubuntu Sans",system-ui,sans-serif;color:%(textcolour)s;text-align:center;padding:2px 0 6px;white-space:nowrap;overflow:hidden;text-overflow:ellipsis}
.term{margin:0;color:%(foreground)s;background:%(background)s;font-family:"JetBrains Mono","DejaVu Sans Mono",monospace;font-size:min(.8vw,1.1vh);line-height:1.18;white-space:pre}
.screen.sm .term,.cols2 .screen .term{font-size:min(.4vw,.72vh)}.screen.solo .term{font-size:min(.62vw,1.5vh)}
.screen.zoom .term,.cols2 .screen.zoom .term{font-size:min(.85vw,1.7vh)}
.term i{font-style:normal;display:inline-block;transform:scaleY(1.25)}
.anim .screen .term{font-size:min(.72vw,1.3vh);white-space:pre-wrap}
.tight .dlg img{max-height:30vh;width:auto}
.clipview .clipboard-list-dot{white-space:pre}
.walk{display:grid;grid-template-columns:repeat(5,1fr);gap:10px;align-items:start}
.swatches{display:grid;grid-template-columns:repeat(4,1fr);gap:6px 14px;font-size:.82em}
.sw{display:grid;grid-template-columns:28px 1fr;column-gap:8px;align-items:center}.sw i{grid-row:span 2;width:28px;height:28px;border-radius:6px;border:1px solid var(--line)}
.sw span{grid-column:2;color:var(--ink2)}.slots{font-size:.82em;color:var(--ink2)}.slots i{display:inline-block;width:22px;height:14px;margin:0 2px;border-radius:3px;vertical-align:-2px}
.bar{position:fixed;left:0;right:0;bottom:0;display:none;align-items:center;gap:12px;padding:10px clamp(16px,5vw,88px);background:var(--paper);border-top:1px solid var(--line)}
.js .bar{display:flex}.bar button{font:inherit;font-weight:650;padding:.5em 1.2em;border-radius:6px;border:1px solid var(--ink);background:var(--card);color:var(--ink);cursor:pointer}
.bar button#next{background:var(--ink);color:var(--card)}.bar button:disabled{opacity:.3;cursor:default}
.bar .count{font-family:"JetBrains Mono",ui-monospace,monospace;font-size:.85em;color:var(--ink2);min-width:5.5em;text-align:center}
.bar .track{position:absolute;left:0;top:-2px;height:2px;background:var(--blue);width:0;transition:width .25s ease}
@media (prefers-reduced-motion:reduce){.bar .track{transition:none}}
.rtabs{display:flex;flex-direction:column;gap:8px;min-width:0}.rtabs .tabs{display:flex;flex-wrap:wrap;gap:6px}
.rtabs .tabs button{font:inherit;font-size:.86em;padding:.3em .9em;border-radius:6px;border:1px solid var(--line);background:var(--card);color:var(--ink);cursor:pointer}
.rtabs .tabs button.on{background:var(--ink);color:var(--card)}.tabp{display:flex;flex-direction:column;gap:6px;min-width:0}.js .tabp{display:none}.js .tabp.on{display:flex}
.tabh{margin:0;font-size:.9em;color:var(--body)}.mnote{min-height:1.2em}
@media (max-width:760px){.cols2,.cols2.wide-left,.cols3,.cols4,.walk,.swatches{grid-template-columns:1fr}.slide{justify-content:flex-start}.stage.four{grid-template-columns:1fr 1fr}.anim{min-height:30em}
  .js .slide.on{height:100vh;height:100dvh;min-height:0;overflow:hidden}.js .slide.on>.body{flex:1;min-height:0;overflow:auto}
  .term,.screen.sm .term,.cols2 .screen .term,.screen.solo .term{font-size:3.4px}.anim .screen .term{font-size:8px}
  .body>.screen .term{font-size:8px}.tabp>.screen .term{font-size:8px}.screen.zoom .term,.cols2 .screen.zoom .term{font-size:max(10px,2.6vw)}
  table.t td{overflow-wrap:anywhere}.scroll{max-height:none}.agent{flex-wrap:wrap}}
@media print{.js .slide{display:flex;min-height:auto;page-break-after:always}.bar{display:none!important}}
.near-b{float:right;position:sticky;top:0;right:0;z-index:1;font:inherit;font-size:.72em;line-height:1.3;padding:.1em .6em;border-radius:6px;border:1px solid var(--line);background:var(--card);color:var(--ink);cursor:pointer;margin:0 0 2px 8px}
.screen.near{max-height:72vh}.screen.near .term{font-size:11px!important;white-space:pre}
"""

SCRIPT = """
(function(){
  var root=document.documentElement; root.classList.add('js');
  var slides=[].slice.call(document.querySelectorAll('.slide'));
  var prev=document.getElementById('prev'),next=document.getElementById('next'),count=document.getElementById('count'),track=document.getElementById('track');
  var i=0;
  function show(n,push){
    i=Math.max(0,Math.min(slides.length-1,n));
    slides.forEach(function(s,k){s.classList.toggle('on',k===i);});
    [].forEach.call(slides[i].querySelectorAll('.anim'),function(a){a.classList.remove('run');void a.offsetWidth;a.classList.add('run');});
    count.textContent=(i+1)+' / '+slides.length;
    track.style.width=(100*(i+1)/slides.length)+'%'; prev.disabled=i===0; next.disabled=i===slides.length-1;
    if(push!==false){try{history.replaceState(null,'','#'+(i+1));}catch(e){}}
    window.scrollTo(0,0);
  }
  function fromHash(){var m=/^#(\\d+)$/.exec(location.hash);return m?parseInt(m[1],10)-1:0;}
  prev.addEventListener('click',function(){show(i-1);}); next.addEventListener('click',function(){show(i+1);});
  window.deckGo=function(id){var k=slides.indexOf(document.getElementById(id));if(k>=0)show(k);};
  document.addEventListener('keydown',function(e){if(e.altKey||e.ctrlKey||e.metaKey||e.defaultPrevented)return;
    // a key a control takes is its own: typing, and Space on a button or anything focusable, never move the slide
    var t=e.target, tag=t&&t.tagName;
    if(tag==='INPUT'||tag==='TEXTAREA'||tag==='SELECT'||(t&&t.isContentEditable))return;
    if(e.key===' '&&t&&t.closest&&t.closest('button,a,[tabindex]'))return;
    if(e.key==='ArrowRight'||e.key==='PageDown'||e.key===' '){show(i+1);e.preventDefault();}
    else if(e.key==='ArrowLeft'||e.key==='PageUp'){show(i-1);e.preventDefault();}
    else if(e.key==='Home'){show(0);}else if(e.key==='End'){show(slides.length-1);}});
  // a whole terminal picture shrinks to fit; Read closer shows it at a readable size, to scroll through
  [].forEach.call(document.querySelectorAll('figure.screen'),function(f){
    if(f.classList.contains('zoom')||f.closest('.anim')||!f.querySelector('.term'))return;
    var b=document.createElement('button');b.type='button';b.className='near-b';b.textContent='Read closer';
    b.addEventListener('click',function(){var on=f.classList.toggle('near');b.textContent=on?'Whole screen':'Read closer';});
    f.insertBefore(b,f.firstChild);});
  // a swipe turns the slide; a touch that starts inside a picture, a diagram or a scrolled box is that box's own
  var x0=null, OWN='figure,img,svg,.anim,.arch,.archbox,.xp,.dlg,.scroll,.scrollbox,.screen,table';
  document.addEventListener('touchstart',function(e){var t=e.target;
    x0=e.touches.length===1&&!(t.closest&&t.closest(OWN))?e.touches[0].clientX:null;},{passive:true});
  document.addEventListener('touchmove',function(e){if(e.touches.length>1)x0=null;},{passive:true});
  document.addEventListener('touchcancel',function(){x0=null;},{passive:true});
  document.addEventListener('touchend',function(e){if(x0===null||e.touches.length)return;var dx=e.changedTouches[0].clientX-x0;x0=null;if(Math.abs(dx)>70){show(i+(dx<0?1:-1));}},{passive:true});
  window.addEventListener('hashchange',function(){show(fromHash(),false);});
  show(fromHash(),false);
  if(/[?&]check\\b/.test(location.search)){
    var out=[]; var vh=window.innerHeight;
    slides.forEach(function(s,k){show(k,false);
      var over=s.scrollHeight-vh, wide=s.scrollWidth-s.clientWidth;
      var words=(s.innerText||'').split(/\\s+/).filter(Boolean).length;
      out.push({slide:k+1,kicker:s.getAttribute('data-kicker')||'',headline:((s.querySelector('h1,h2')||{}).innerText||''),
        overflowY:over>2?over:0,overflowX:wide>2?wide:0,words:words,visuals:s.querySelectorAll('img,svg,.stat,.quote,.ba,.flow,table,.steps,.chk,.screen,.anim,.clipview,.swatches,.map,.mem,ul.plain,.dlg').length,
        noAlt:s.querySelectorAll('img:not([alt])').length});});
    var pre=document.createElement('pre'); pre.id='deck-check'; pre.textContent=JSON.stringify(out); document.body.appendChild(pre);
  }
})();
"""

TEMPLATE = ('<!doctype html>\n<html lang="en">\n<head>\n<meta charset="utf-8">\n'
            '<meta name="viewport" content="width=device-width, initial-scale=1">\n'
            '<title>Views deck · linux-terminal-agents-workbench</title>\n'
            '<!-- Generated by docs/views/build.py from this checkout; do not edit by hand. -->\n<style>'
            + CSS % dict(DECK, background=palette.BACKGROUND, foreground=FG, textcolour=palette.TEXT)
            + COLOUR_CSS + '/*TERMINAL*/</style>\n</head>\n<body>\n'
            '<main id="deck">\n<!--SLIDES-->\n</main>\n<nav class="bar" aria-label="Slides"><i class="track" id="track"></i>'
            '<button id="prev" type="button">Back</button><span class="count" id="count"></span>'
            '<button id="next" type="button">Next</button></nav>\n'
            '<script>' + SCRIPT + EXTRA_JS + deck_explorer.JS + '</script>\n</body>\n</html>\n')


# --- --check: the facts a rebuild must reproduce, and the inputs each view was made from ------------------------------

def digest(value):
    return hashlib.sha256(json.dumps(value, sort_keys=True, ensure_ascii=False).encode()).hexdigest()[:16]


# The files each kind of view is made from. A view's inputs are recorded with their digests when the deck is built;
# --check reports every input that changed since, so a change the fast rebuild cannot see (a dialog's colour, the
# builder itself) still marks the deck as stale.
INPUT_GROUPS = {
    'builder': ['docs/views/build.py', 'docs/views/deck_*.py'],
    'palette': ['payload/workspace/palette.py', 'payload/shared/roles.toml', 'payload/terminal/ghostty/themes/amoled-black'],
    'workspace': ['payload/workspace/tmux/*', 'payload/workspace/menu.py', 'payload/workspace/workspace.py',
                  'payload/workspace/lib/wb_menu/*.py', 'payload/workspace/lib/wb_workspace/*.py', 'payload/workspace/bin/*'],
    'dialogs': ['payload/workspace/listbox.py', 'payload/workspace/dialog-theme/gtk-4.0/gtk.css', 'tests/support.py'],
    'relay': ['payload/agents/bin/agent-pair', 'payload/agents/lib/wb_relay/*.py', 'payload/agents/lib/wb_relay/legacy/*.py',
              'payload/agents/lib/wb_relay/protocol/*.py', 'payload/agents/lib/wb_relay/runtime/*.py',
              'payload/agents/v3/*.py', 'tests/relay/legacy_golden/golden_render.py',
              'tests/relay/conformance/conformance_engines.py', 'tests/relay/runtime/runtime_harness.py'],
    'arch': ['docs/views/arch/*.json'],
    'tabs': ['payload/agents/bin/agent-budget', 'payload/agents/systemd/agentjobs.slice'],
    'clipboard': ['payload/clipboard/clipboard-list@linux-terminal-agents-workbench/extension.js',
                  'payload/clipboard/clipboard-list@linux-terminal-agents-workbench/stylesheet.css'],
    'memory': ['templates/memory/**/*', 'manifests/files.toml', 'manifests/components.toml', 'installer/*.py'],
}
RELAY_VIEWS = {'pair', 'four', 'tab-log', 'tab-conversation', 'tab-usage', 'tab-jobs', 'menu-relay', 'answer',
               'answer-hover-main', 'notes', 'status', 'question', 'new-pair-window-1', 'new-pair-window-2',
               'new-pair-window-3', 'step-relay'}


def input_digests(repo=None):
    """{group: {path: digest}} for every file of every input group, as they are in the checkout now."""
    repo = repo or REPO
    found = {}
    for group, patterns in INPUT_GROUPS.items():
        files = {}
        for pattern in patterns:
            for path in sorted(repo.glob(pattern)):
                if path.is_file() and '__pycache__' not in path.parts:
                    files[str(path.relative_to(repo))] = hashlib.sha256(path.read_bytes()).hexdigest()[:16]
        found[group] = files
    return found


def changed_inputs(stored, record):
    """['input changed: path (views ...)'] between the recorded input digests and the checkout's."""
    now, lines = input_digests(), []
    users = {}
    for view, entry in record.get('views', {}).items():
        for group in entry.get('inputs', []):
            users.setdefault(group, []).append(view)
    for group in sorted(set(stored) | set(now)):
        before, after = stored.get(group, {}), now.get(group, {})
        for path in sorted(set(before) | set(after)):
            if before.get(path) != after.get(path):
                state = 'new' if path not in before else 'gone' if path not in after else 'edited'
                views = users.get(group, [])
                lines.append(f'input changed: {path} ({state}; group {group}; views: '
                             f'{", ".join(views[:6])}{" …" if len(views) > 6 else ""})')
    return lines


def facts(scenes, texts, tree, clip, memory, v4, explorer, look):
    """What --check compares: per tmux view its words and colours (the usage and jobs tabs too: their readings are
    fixtures); the relay texts; the menu tree; the menu explorer's steps, dialogs and outcomes as the page has them and
    the colours of its replicas; the version 4 runs; the Archify sources; the palette; the clipboard list's words; the
    installed memory and layout."""
    views = {}
    for cid, capture in scenes.captures.items():
        lines = [line.rstrip() for line in plain(capture['text']).split('\n')]
        views[cid] = {'labels': [line.strip() for line in lines if '━' in line or '─' in line or '│' in line][:40],
                      'words': digest(lines), 'colours': colours_in(capture['text']), 'title': capture['title']}
    chain = [{k: e.get(k) for k in ('at', 'kind', 'from', 'to', 'what', 'typed', 'footer', 'strip', 'words')}
             for e in texts['four']['events']]
    page = explorer['page']
    return {'views': views,
            'texts': {'golden': {name: digest(text) for name, text in texts['golden'].items()},
                      'chain': digest(chain), 'pair': digest(texts['pair']), 'chain_end': texts['four']['life']},
            'menu': digest(tree), 'palette': digest(palette_entries()),
            'explorer': {'steps': digest(page['steps']), 'dialogs': digest(page['dialogs']),
                         'targets': digest(page['targets']), 'contexts': digest(page['contexts']),
                         'guides': digest(page['guides']), 'look': look, 'live': page['live'],
                         'forms': page['forms']},
            'solo_menu': solo_menus(),
            'v4': {'default': v4['default']['word'],
                   **{name: digest(v4[name]['log']) for name in ('pair', 'four', 'launched', 'activation')},
                   'tree': digest(v4['four']['tree']), 'system_prompt': digest(v4['launched']['system_prompt'])},
            'arch': deck_arch.facts(REPO),
            'clipboard': {'labels': clip['labels'], 'rows': digest(clip['rows'])},
            'memory': {'tree': memory['tree'], 'about': digest(memory['about']), 'links': memory['links'],
                       'installed': digest(memory['installed'])}}


# --- the menu explorer: where to right-click, the replicas' colours, the guided walks -------------------------------------

GTK_CSS = REPO / 'payload/workspace/dialog-theme/gtk-4.0/gtk.css'
WORKSPACE_CONF = REPO / 'payload/workspace/tmux/workspace.conf'
SLOT_NAMES = ('black', 'red', 'green', 'yellow', 'blue', 'magenta', 'cyan', 'white')


def css_colour(value):
    """A GTK colour value as CSS: alpha(#rrggbb, a) becomes rgba with the same alpha; a colour stays as it is."""
    found = re.fullmatch(r'alpha\((#[0-9a-fA-F]{6}),\s*([0-9.]+)\)', value.strip())
    if found:
        r, g, b = palette.rgb(found[1])
        return f'rgba({r},{g},{b},{found[2]})'
    return value.strip()


def tmux_colour(name):
    """A tmux style colour: #rrggbb, or a named slot of the terminal (brightblack is slot 8 of palette.TERMINAL)."""
    if name.startswith('#'):
        return name
    bright = name.startswith('bright')
    return palette.TERMINAL[SLOT_NAMES.index(name.removeprefix('bright')) + (8 if bright else 0)]


def replica_look():
    """The colours of the explorer's replicas, read from the files the real menu and dialog draw with: the tmux menu
    styles in workspace.conf and the dialog stylesheet gtk.css. None is written in this file."""
    rules = {' '.join(prelude.split()): body for prelude, body in deck_arch.rules(GTK_CSS.read_text())}

    def prop(selector, name):
        body = rules[selector]
        found = re.search(rf'(?:^|;)\s*{re.escape(name)}\s*:\s*([^;]+)', body)
        if not found:
            raise RuntimeError(f'{GTK_CSS.name}: {selector} has no {name}')
        return found[1].strip()

    button = 'window.messagedialog .response-area > button'
    styles = {}
    for line in WORKSPACE_CONF.read_text().splitlines():
        found = re.match(r"set -g (menu-style|menu-selected-style|menu-border-style) '([^']*)'", line)
        if found:
            styles[found[1]] = dict(part.split('=', 1) for part in found[2].split(',') if '=' in part)
    return {
        'bg': palette.BACKGROUND,
        'menu': {'bg': tmux_colour(styles['menu-style']['bg']), 'fg': tmux_colour(styles['menu-style']['fg']),
                 'sel_bg': tmux_colour(styles['menu-selected-style']['bg']),
                 'sel_fg': tmux_colour(styles['menu-selected-style']['fg']),
                 'border': tmux_colour(styles['menu-border-style']['fg'])},
        'dialog': {'text': prop('window.messagedialog', 'color'),
                   'side': prop('window.messagedialog .message-area box > label, window.messagedialog .message-area '
                                'frame > label', 'color'),
                   'edge': prop(button, 'border').split()[-1],
                   'row_hover': prop('columnview > listview > row:hover', 'background-color'),
                   'row_sel_bg': prop('columnview > listview > row:selected', 'background-color'),
                   'row_sel_fg': prop('columnview > listview > row:selected', 'color'),
                   'button_bg': prop(button, 'background-color'),
                   'edges': {kind: css_colour(prop(f'{button}.tint-{kind}', 'border-color'))
                             for kind in palette.BUTTON_COLOURS},
                   'star': pinned_star(),
                   'hover': prop(f'{button}:hover', 'color'),
                   'hover_bg': css_colour(prop(f'{button}:hover', 'background-color')),
                   'entry_bg': prop('entry, textview, dropdown > button, combobox > box > button, spinbutton',
                                    'background-color')}}


def pinned_star():
    """The Workspaces list's star as shipped (payload/workspace/pinned-star.svg, a declared copy of palette.PINNED), as
    a data URL for the replicas' stylesheet."""
    svg = re.sub(r'<!--.*?-->', '', (REPO / 'payload/workspace/pinned-star.svg').read_text(), flags=re.S)
    return 'data:image/svg+xml,' + urllib.parse.quote(' '.join(svg.split()), safe='=:/ ,.')


EXPLORER_PLACES = [  # (id, where you right-click, the scene and pane, the captured first list it is compared with)
    ('agent4', 'An agent, four in the window', ('ws4', 0), 'the first list'),
    ('agent2', 'An agent, two in the window', ('ws2', 0), 'the first list'),
    ('member4', 'An agent in a relay of four', ('four', 0), 'the first list'),
    ('member2', 'An agent in a pair', ('pair', 0), 'the first list'),
    ('strip4', 'A relay strip', ('four', 'strip'), 'the relay strip first list'),
    ('directory', 'The Directory', ('directory', None), 'the Directory first list'),
]
GUIDES = [  # (name, the rows clicked from the first list, the captured relay it ends on, what the end says, photographs)
    ('pair', ['Pairing agents', 'Pair two agents', 'Agent 1 · Claude', 'Agent 2 · Codex'], 'a pair and its relay strip',
     'The relay starts: each agent gets its brief, and the strip under them says what passes (a pair at work, captured).',
     []),
    ('four', ['Pairing agents', 'Pair four agents', 'Agent 1 · Claude', 'Agent 2 · Codex', 'Agent 3 · Claude'],
     'four agents in one relay',
     'The relay starts: four agents and one strip (a relay of four at work, captured).',
     [None, 'walk-four-1', 'walk-four-2', 'walk-four-3', 'walk-four-4', 'walk-four-5']),
]


# Each photographed dialog of chapter 4 and the recorded spec its live replica is drawn from: a later step of the menu
# (an explorer place, its path, the selected row), a dialog a final row opens (the place, the action, which of its
# dialogs) or one of the relay's own dialogs (deck_explorer.record_relay_forms()). The real dialog is the photograph.
LIVE = {
    'step-agents': ('step', 'agent4', 'agents', 0),
    'step-pairing-down': ('step', 'agent4', 'pairing', 1),   # Down pressed: the second row selected
    'step-relay': ('step', 'member4', 'relay', 0),
    'workspaces': ('dialog', 'agent4', 'projects', 0),
    'new-workspace': ('dialog', 'agent4', 'new-workspace', 0),
    'rename': ('dialog', 'agent4', 'rename', 0),
    'answer': ('dialog', 'strip4', 'relay/answer', 0),
    'notes': ('dialog', 'strip4', 'relay/read/notes', 0),
    'status': ('dialog', 'member4', 'relay/status', 0),
    'question': ('form', 'question'),
    'new-pair-window-1': ('form', 'new-pair-window'),
    'new-pair-window-2': ('form', 'new-pair-window-coder'),
    'new-pair-window-3': ('form', 'new-pair-window-task'),
}
HOVERS = {'step-agents-hover-main': 'step-agents', 'step-agents-hover-row': 'step-agents',
          'workspaces-hover-new': 'workspaces', 'answer-hover-main': 'answer'}   # a photograph with the pointer on it


def live_refs(page):
    """{photograph: where its live replica's spec is in the page's data}: {'s', 'p', 'i'} for a step (its place, path
    and selected row), {'d'} for a dialog (its number). A spec LIVE names that the record does not hold stops the build."""
    contexts, found = {c['id']: c for c in page['contexts']}, {}
    for sid, (kind, *where) in LIVE.items():
        if kind == 'step':
            cid, path, row = where
            if path not in contexts[cid]['paths']:
                raise RuntimeError(f'LIVE {sid}: the place {cid} has no menu step {path}')
            found[sid] = {'s': cid, 'p': path, 'i': row}
        elif kind == 'dialog':
            cid, action, which = where
            target = page['targets'][contexts[cid]['targets'][action]] if action in contexts[cid]['targets'] else {}
            if len(target.get('d', [])) <= which:
                raise RuntimeError(f'LIVE {sid}: {action} at {cid} opens no dialog {which}')
            found[sid] = {'d': target['d'][which]}
        else:
            found[sid] = {'d': page['forms'][where[0]]}
    return found


def explorer_places(scenes):
    found = []
    for cid, label, (scene, which), _ in EXPLORER_PLACES:
        if scene == 'directory':
            pane = scenes.panes['directory']
        elif which == 'strip':
            pane = scenes.relays[scene]['strip']
        else:
            pane = scenes.panes[scene][which]
        found.append({'id': cid, 'label': label, 'pane': pane, 'ctx': 'client,0,0'})
    return found


def unmarked(text):
    """Pango or HTML markup as the words a person reads."""
    return html.unescape(re.sub(r'<[^>]+>', '', text or ''))


def joined_team(target):
    """{role: pane} from the one join command the recorder kept for a walk's last row: its --ROLE-pane flags."""
    joins = [command for command in target['commands'] if command[1:2] == ['join']]
    if len(joins) != 1:
        raise RuntimeError(f'a guided walk ends on {len(joins)} join commands, not one: {target["commands"]}')
    command = joins[0]
    return {word[2:-len('-pane')]: command[i + 1] for i, word in enumerate(command[:-1])
            if word.startswith('--') and word.endswith('-pane')}


def explorer_model(raw, look, scenes=None):
    """The explorer as the page holds it, the guided walks, and the inventory of every menu step and its click path.
    With the scenes, each walk is also checked apart from its guide: the team its last row joins (the recorded
    --ROLE-pane flags) and the task step's summary must be the team its running example shows (decision:
    plain-and-true-views). 'walks' holds what the capture of a walk must meet at each window."""
    guides, walks = {}, {}
    for name, labels, running, done, shots in GUIDES:
        walk, final = deck_explorer.guide(raw, 'agent4', labels)
        context = raw['contexts']['agent4']
        steps = []
        for entry in walk:
            step = raw['steps'][context['paths'][entry['path']]]
            label = entry['pick']
            if step['spec'] is None:
                entry['pick'] = next(i for i, row in enumerate(step['rows']) if row and row['label'] == label)
            else:
                built = step['rows'][:len(step['rows']) - 2] if step['back'] is not None else step['rows']
                usable = [row for row in built if row is not None and not row['dim']]
                entry['pick'] = next(i for i, row in enumerate(usable) if row['label'] == label)
                steps.append({'title': step['spec']['heading'], 'label': label, 'down': entry['pick']})
        target = context['targets'][final]
        if scenes is not None:
            team = {role: scenes.agents.get(pane) for role, pane in joined_team(target).items()}
            if team != scenes.teams[name]:
                raise RuntimeError(f'guide {name}: its last row joins {team}; the running example shows '
                                   f'{scenes.teams[name]}')
            task = next((spec for spec in target['specs'] if spec.get('fields')), None)
            said = [unmarked(line) for line in task.get('facts', [])] if task else []
            summary = [f'{role.capitalize()} · {agent} · {kind.capitalize()}' for role, (agent, kind) in team.items()]
            missing = [line for line in summary if line not in said]
            if missing:
                raise RuntimeError(f'guide {name}: the task step does not say {missing}; it says {said!r}')
            steps.append({'title': unmarked(task['heading']), 'summary': summary})
        walks[name] = steps
        guides[name] = {'context': 'agent4', 'walk': walk, 'final': final, 'running': running, 'done': done,
                        'shots': shots}
    page = deck_explorer.page_data(raw, palette.button_kind, tmux_painted, guides, raw.get('forms'))
    page['shots'] = dict(page['shots'], taskFor=guides['four']['final'])   # the team the task photograph shows
    firsts = {cid: first for cid, _, _, first in EXPLORER_PLACES}
    for context in page['contexts']:
        context['first'] = firsts[context['id']]
    page['live'] = live_refs(page)
    return {'page': page, 'menus': deck_explorer.click_paths(raw), 'walks': walks}


def compare(stored, fresh, path='facts'):
    """[difference] between two facts trees."""
    found = []
    if isinstance(stored, dict) and isinstance(fresh, dict):
        for key in sorted(set(stored) | set(fresh)):
            if key not in fresh:
                found.append(f'{path}.{key}: gone from the code')
            elif key not in stored:
                found.append(f'{path}.{key}: new in the code, not in the deck')
            else:
                found += compare(stored[key], fresh[key], f'{path}.{key}')
    elif stored != fresh:
        found.append(f'{path}: deck {str(stored)[:120]!r} != code {str(fresh)[:120]!r}')
    return found


def publish(out, page, record, problems):
    """Write the page and its record only when the build's cleanup found nothing: a safety problem fails the build and
    publishes nothing. The record carries the page's own digest, so a same-size edit of the page is still caught."""
    if problems:
        for problem in problems:
            print('SAFETY:', problem, flush=True)
        print('build.py: nothing was written: safety problems above', flush=True)
        return 1
    data = page.encode()
    record = dict(record, bytes=len(data), html_sha256=hashlib.sha256(data).hexdigest())
    Path(out).mkdir(parents=True, exist_ok=True)
    (Path(out) / 'index.html').write_bytes(data)
    (Path(out) / 'views.json').write_text(json.dumps(record, indent=1, ensure_ascii=False) + '\n')
    return 0


# --- main --------------------------------------------------------------------------------------------------------------

def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument('--check', action='store_true', help='rebuild the fast part and compare with views.json')
    parser.add_argument('--arch', action='store_true', help='render the Archify diagrams again (needs node and the '
                        'pinned Archify; its browser check runs headless), then build the deck')
    parser.add_argument('--keep', action='store_true', help='keep the scratch folder (its captures) for inspection')
    parser.add_argument('--cleanup', metavar='STATE', help='report what an interrupted build left (its state file): '
                        'what still runs and what remains; it stops and removes nothing')
    parser.add_argument('--inside', help=argparse.SUPPRESS)
    args = parser.parse_args()
    if args.inside:
        return inside(args.inside)
    if args.cleanup:
        return cleanup_report(args.cleanup)
    refuse_a_screen()
    started = time.monotonic()
    previous = json.loads((OUT / 'views.json').read_text()) if (OUT / 'views.json').is_file() else {}
    stage = Stage()
    timings, outcome = {}, None
    try:
        t = time.monotonic()
        texts = stage.inside('texts')
        v4 = stage.inside('v4')
        timings['texts'] = round(time.monotonic() - t, 1)
        t = time.monotonic()
        scenes = Scenes(stage, texts)
        scenes.build()
        sample_workspaces(stage.home)
        scenes.shoot()
        tree = stage.inside('menu', {'pane': scenes.panes['ws4'][0]})
        look = replica_look()
        explorer = explorer_model(stage.inside('menu', {'contexts': explorer_places(scenes),
                                                        'forms': {'pane': scenes.panes['ws2'][0]}}), look, scenes)
        timings['tmux'] = round(time.monotonic() - t, 1)
        clip, memory = clipboard_model(stage), memory_model(stage)
        fresh = facts(scenes, texts, tree, clip, memory, v4, explorer, look)
        if args.check:
            record = previous
            found = []
            if hashlib.sha256((OUT / 'index.html').read_bytes()).hexdigest() != record.get('html_sha256'):
                found.append('page: docs/views/index.html is not the page views.json was written with')
            found += changed_inputs(record.get('inputs', {}), record)
            found += compare(record['facts'], fresh)
            found += [f'arch: {line}' for line in deck_arch.stale(REPO, record.get('arch'))]
            outcome = ('check', found, fresh)
        else:
            if args.arch:
                t = time.monotonic()
                environment = {key: value for key, value in os.environ.items() if key not in ('DISPLAY', 'TMUX', 'TMUX_PANE')}
                environment['WAYLAND_DISPLAY'] = 'no-screen'
                arch = deck_arch.render(REPO, stage.scratch, environment)
                timings['arch'] = round(time.monotonic() - t, 1)
            else:
                arch = previous.get('arch') or {}
                stale = deck_arch.stale(REPO, arch)
                if stale:
                    raise RuntimeError('the Archify diagrams are not current: ' + '; '.join(stale))
            t = time.monotonic()
            dialogs = Dialogs(stage, scenes)
            dialogs.shoot(explorer['walks'])
            timings['dialogs'] = round(time.monotonic() - t, 1)
            deck = Deck(texts, scenes, dialogs, tree, clipboard_view(clip), memory, v4, explorer, arch, look)
            page = deck.build()
            size = len(page.encode())
            if size >= SIZE_LIMIT:
                (stage.scratch / 'too-big.html').write_text(page)   # for --keep: the page as it would have been
                raise RuntimeError(f'index.html would be {size:,} bytes, over the {SIZE_LIMIT:,}-byte limit')
            # The publication scan the repository runs on every tracked file (this machine's home, user and host
            # names, secrets, emails, ids), before the page is written.
            sys.path.insert(0, str(REPO / 'scripts'))
            import public_scan
            # The explorer's data unpacked as well: packing may split a text at a space (deck_explorer.pack).
            whole = page + '\n' + json.dumps(explorer['page'], ensure_ascii=False)
            refused = public_scan.scan_text('index.html', 'docs/views/index.html', whole, public_scan.patterns(),
                                            public_scan.load_allowlist(REPO))
            if refused:
                (stage.scratch / 'refused.html').write_text(page)   # for --keep: the page as it would have been
                raise RuntimeError('the page would not pass the publication scan:\n' + '\n'.join(refused[:10]))
            slide_ids = {slide['id'] for slide in deck.slides}
            for item in INVENTORY:
                missing = [s for s in item.get('slides', []) if s not in slide_ids]
                if missing or not (item.get('slides') or item.get('excluded')):
                    raise RuntimeError(f'inventory {item["id"]}: slides {missing} missing, or neither a slide nor an exclusion')
            timings['total'] = round(time.monotonic() - started, 1)
            record = {'format': 1, 'generator': 'docs/views/build.py', 'html': 'docs/views/index.html', 'seconds': timings,
                      'slides': [{'number': n, 'id': s['id'], 'kicker': s['kicker'],
                                  'headline': re.sub(r'<[^>]+>', '', s['headline']), 'views': s['views']}
                                 for n, s in enumerate(deck.slides, 1)],
                      'views': deck.views, 'inputs': input_digests(), 'inventory': INVENTORY,
                      'menus': explorer['menus'], 'facts': fresh, 'arch': arch,
                      'walks': {'expected': explorer['walks'], 'captured': dialogs.evidence}}
            outcome = ('publish', page, record, len(deck.slides))
    finally:
        problems = stage.close()
        if args.keep:
            print(f'scratch folder kept: {stage.scratch}', flush=True)
        else:
            shutil.rmtree(stage.scratch, ignore_errors=True)
    if outcome[0] == 'check':
        _, found, fresh = outcome
        for line in found:
            print('DIFFERS:', line)
        for problem in problems:
            print('SAFETY:', problem, flush=True)
        print(f'views --check: {len(found)} difference(s) between docs/views and the code ({len(fresh["views"])} tmux '
              'views, ' f'{len(fresh["texts"]["golden"])} golden texts, the chain, the menu, the palette, the clipboard, '
              'the memory, the page digest and every view\'s inputs)' + (f'; {len(problems)} safety problem(s)' if problems else ''))
        return 1 if found or problems else 0
    _, page, record, count = outcome
    code = publish(OUT, page, record, problems)
    if code == 0:
        say(f'wrote docs/views/index.html ({len(page.encode()):,} bytes, {count} slides) and views.json in '
            f'{timings["total"]} s')
    return code


if __name__ == '__main__':
    sys.exit(main())
