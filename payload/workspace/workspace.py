#!/usr/bin/env python3
"""Mouse-driven Ghostty/tmux workspace controls; no user paths run through a shell."""
from __future__ import annotations

import argparse
import base64
import contextlib
import fcntl
import hashlib
import html
import importlib.util
import json
import os
from pathlib import Path
import re
import shlex
import shutil
import socket
import struct
import subprocess
import sys
import tempfile
import time
import uuid

HOME = Path.home()
SELF = HOME / '.local/bin/workspace-control'
CONFIG = HOME / '.config/tmux/workspace.conf'
STATE = Path(os.environ.get('WORKSPACE_STATE_DIR', HOME / '.local/state/workspace'))
SOCKET = os.environ.get('WORKSPACE_TMUX_SOCKET', 'workspace')
SEP = '\x1f'
# Yazi's snap puts ya in /snap/bin, which a desktop session's PATH may lack.
YA = '/snap/bin/ya' if os.path.exists('/snap/bin/ya') else shutil.which('ya') or 'ya'
# The agents' own folders, when moved for the whole session with CODEX_HOME / CLAUDE_CONFIG_DIR.
CLAUDE_HOME = Path(os.environ.get('CLAUDE_CONFIG_DIR') or HOME / '.claude').expanduser()
CODEX_HOME = Path(os.environ.get('CODEX_HOME') or HOME / '.codex').expanduser()
# The Workspace's own dialog look (pure black, bold, the terminal's colours); file choosers keep GNOME's.
THEME = HOME / '.local/share/workspace/dialog-theme'
# The one palette and its painters, and the Workspace's own list and form dialog, which shows colour in
# its heading and rows where zenity's list cannot.
LISTBOX = Path(os.environ.get('WORKSPACE_LISTBOX', Path(__file__).with_name('listbox.py')))


def _load_palette():
    try:
        spec = importlib.util.spec_from_file_location('workspace_palette', Path(__file__).with_name('palette.py'))
        module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(module)
        return module
    except (OSError, ImportError, AttributeError):
        return None


PALETTE = _load_palette()
# Workspaces closed with X (or by the PC going off) come back as they were: the Workspaces list shows the
# open ones and the last five closed; older ones are forgotten.
RECENT = 5


def run(args, *, check=True, **kwargs):
    return subprocess.run([str(arg) for arg in args], check=check, text=True,
                          capture_output=True, **kwargs)


def spawn(args, **kwargs):
    return subprocess.Popen([str(arg) for arg in args], stdin=subprocess.DEVNULL,
                            stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                            start_new_session=True, **kwargs)


def tmux(*args, check=True, **kwargs):
    selector = ['-S', SOCKET] if '/' in SOCKET else ['-L', SOCKET]
    return run(['tmux', *selector, *args], check=check, **kwargs)


@contextlib.contextmanager
def server(name):
    """Point tmux() at another server, such as an ordinary tab's private agent server."""
    global SOCKET
    previous, SOCKET = SOCKET, name
    try:
        yield
    finally:
        SOCKET = previous


def private_sockets():
    """Sockets of agent-terminal's one-pane servers for agents in ordinary Ghostty tabs."""
    runtime = os.environ.get('XDG_RUNTIME_DIR')
    return sorted(str(p) for p in Path(runtime).glob('agent-terminal-*/tmux.sock')) if runtime else []


def private_agent(pid):
    """agent-terminal panes run `python3 agent-terminal --child STATUS BINARY ...`."""
    try:
        args = Path('/proc', pid, 'cmdline').read_bytes().split(b'\0')
    except OSError:
        return ''
    return Path(os.fsdecode(args[4])).name if len(args) > 4 and args[2] == b'--child' else ''


def clean(text):
    return re.sub(r'[\x00-\x1f\x7f]', ' ', str(text))


def themed():
    """The environment for a zenity dialog in the Workspace look. GTK reads a user stylesheet from its config
    folder, so the dialogs get a folder of their own that borrows the real settings, fonts and dconf."""
    if not (THEME / 'gtk-4.0/gtk.css').is_file():
        return None
    config = Path(os.environ.get('XDG_CONFIG_HOME') or HOME / '.config')
    for name in ('dconf', 'glib-2.0', 'fontconfig'):
        link = THEME / name
        if not link.is_symlink() and (config / name).exists() and config != THEME:
            with contextlib.suppress(OSError):
                link.symlink_to(config / name)
    return dict(os.environ, XDG_CONFIG_HOME=str(THEME))


def markup(text):
    """Plain words for a dialog's text (Pango markup), every role word, mention of the human and time in its palette
    colour (wherever the word is, it is coloured)."""
    if PALETTE:
        return PALETTE.pango(clean(text))
    return html.escape(clean(text), quote=False)


def grey(text):
    """A side remark: grey, its role words and times still in their colours."""
    if PALETTE:
        return PALETTE.pango(clean(text), base=PALETTE.SIDE, bold=False)
    return '<span foreground="#9698a8">' + markup(text) + '</span>'


class Coloured(str):
    """A list cell coloured by its own rule: the str is its plain words (zenity and the tests see those), .markup its
    GTK markup, which choose() shows as it is."""

    def __new__(cls, words, markup_text):
        cell = super().__new__(cls, words)
        cell.markup = markup_text
        return cell


def last_used(moment):
    """The Workspaces list's "Last used" cell for a closed workspace: its age green under a
    day, coral from "1 day ago" on (dates too). An open one shows active_label() instead."""
    words = ago(moment)
    if not PALETTE:
        return words
    colour = PALETTE.AGE_TODAY if time.time() - moment < 86400 else PALETTE.AGE_OLDER
    return Coloured(words, f'<span foreground="{colour}">{html.escape(words, quote=False)}</span>')


def active_label(label):
    """'Active · Workspace 2' with "Active" in blue: the blue of Active and Working in the pane labels."""
    words = 'Active · ' + clean(label)
    if not PALETTE:
        return words
    return Coloured(words, f'<span foreground="{PALETTE.ACTIVE}">Active</span> · ' + html.escape(clean(label), quote=False))


def own_dialog(spec):
    """The Workspace's own list or form dialog (listbox.py). Returns (exit code, printed text), or None when it cannot
    run here (no GTK 4 for Python), so the caller falls back to zenity."""
    if not LISTBOX.is_file():
        return None
    try:
        result = subprocess.run([sys.executable, str(LISTBOX)], input=json.dumps(spec), text=True, capture_output=True,
                                env=themed(), check=False)
    except OSError:
        return None
    if result.returncode not in (0, 1):
        return None  # It could not start (exit 3): zenity shows the same thing without colour.
    return result.returncode, result.stdout.rstrip('\n')


def markup_lines(text):
    """Like markup(), but keeping the text's own lines (markup() turns a line break into a space, which had put the
    relay status box and the pairing summary on one line; found in Codex's inventory, 2026-12-12)."""
    return '\n'.join(markup(line) for line in str(text).split('\n'))


def dialog(kind, title, text='', *extra):
    """A message (info, error) or a typing box (entry), in the Workspace's own dialog so its buttons carry their
    colours like every other box; zenity when that cannot run."""
    options = dict(option[2:].split('=', 1) for option in extra if option.startswith('--') and '=' in option)
    if PALETTE and kind in ('info', 'error', 'entry') and set(options) <= {'entry-text', 'width'}:
        spec = {'title': '', 'window_title': title, 'text': markup_lines(text) if kind != 'entry' else '',
                'ok': 'OK', 'cancel': 'Cancel' if kind == 'entry' else None}
        if kind == 'entry':
            spec['fields'] = [{'label': markup(text), 'text': options.get('entry-text', '')}]
            spec['height'] = -1  # As tall as the box needs (a list's default left an empty block under it).
        if 'width' in options:
            spec['width'] = int(options['width'])
        found = own_dialog(spec)
        if found is not None:
            return found[1] if found[0] == 0 else None
    # Message dialogs read markup; an entry's prompt is shown as it is.
    shown = clean(text) if kind == 'entry' else markup_lines(text)
    result = run(['zenity', '--' + kind, '--title=' + title, '--text=' + shown, *extra], check=False, env=themed())
    return result.stdout.rstrip('\n') if result.returncode == 0 else None


def choose(title, rows, columns=('Action',), extra=(), ok_label='Open', text='', width=850):
    """A list to pick from; text (markup) goes above it. Short lists get a short dialog. The heading and every row show
    role words and times in their colours (the Workspace's own dialog); zenity, without colour, if that cannot run."""
    height = min(470, 150 + 33 * max(len(rows), 3) + (35 if text else 0))
    if PALETTE:
        buttons = [option.split('=', 1)[1] for option in extra if option.startswith('--extra-button=')]
        found = own_dialog({'title': PALETTE.pango(clean(title)), 'window_title': clean(title), 'text': text,
                            'rows': [[clean(row[0])] + [value.markup if isinstance(value, Coloured) else PALETTE.pango(clean(value))
                                                        for value in row[1:]] for row in rows],
                            'ok': ok_label, 'extra': buttons, 'width': width, 'height': height})
        if found is not None:
            return found[1] or None
    # Without words of its own, zenity says "Select items from the list below."; a one-pixel line says nothing.
    args = ['zenity', '--list', '--title=' + title, f'--width={width}', f'--height={height}',
            '--text=' + (text or '<span size="1">\u200c</span>'), '--column=ID', *['--column=' + c for c in columns],
            '--hide-column=1', '--print-column=1', '--hide-header', '--ok-label=' + ok_label, *extra]
    for row in rows:
        args.extend(clean(value) for value in row)
    result = run(args, check=False, env=themed())
    # Zenity also prints the label of a clicked extra button.
    return result.stdout.rstrip('\n') or None


def info(text):
    dialog('info', 'Workspace', text)


def error(text):
    dialog('error', 'Workspace', text)


def atomic_json(path, data):
    path.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile(mode='w', dir=path.parent, delete=False) as file:
        json.dump(data, file, ensure_ascii=False, indent=2)
        temp = Path(file.name)
    os.chmod(temp, 0o600)
    temp.replace(path)


def catalog(update=None):
    STATE.mkdir(parents=True, exist_ok=True)
    with (STATE / 'catalog.lock').open('a') as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        path = STATE / 'projects.json'
        try:
            data = json.loads(path.read_text())
        except (OSError, ValueError):
            data = {'projects': []}
        if update:
            update(data)
            atomic_json(path, data)
        return data


def remember(folder):
    """Recent folders, newest first, for New's list."""
    folder = str(Path(folder).resolve())
    def update(data):
        existing = next((p for p in data['projects'] if p['path'] == folder), None)
        if existing is None:
            existing = {'path': folder}
            data['projects'].append(existing)
        existing['last_opened'] = time.time()
        data['projects'] = sorted(data['projects'], key=lambda p: -p.get('last_opened', 0))[:60]
    catalog(update)


def records(command, fields, *args):
    result = tmux(command, *args, '-F', SEP.join('#{' + f + '}' for f in fields), check=False)
    if result.returncode:
        return []
    return [dict(zip(fields, line.split(SEP))) for line in result.stdout.splitlines()]


def sessions():
    return records('list-sessions', ['session_id', 'session_name', 'session_path', 'session_attached',
                                    'session_created', '@workspace_label', '@workspace_key'])


def workspace_label(session):
    return session.get('@workspace_label') or 'Workspace ' + str(int(session['session_id'][1:]) + 1)


def panes(target=None, *, all_windows=False):
    args = ['-t', target] if target else ['-a']
    if target and all_windows:
        args.insert(0, '-s')
    return records('list-panes', ['pane_id', 'pane_pid', 'pane_current_path', 'pane_current_command',
                                'pane_active', 'pane_dead', 'pane_width', 'pane_height', 'pane_title',
                                '@name', '@workspace_status', '@workspace_agent', '@workspace_thread',
                                '@workspace_transcript', '@workspace_started', '@pair_dir', '@workspace_command'], *args)


def pane(identifier):
    result = tmux('display-message', '-p', '-t', identifier,
                  SEP.join('#{' + f + '}' for f in ('pane_id', 'session_id', 'session_path',
                                                   'pane_current_path', 'window_id')), check=False)
    if result.returncode:
        raise ValueError('This workspace pane has closed.')
    return dict(zip(('id', 'session', 'root', 'cwd', 'window'), result.stdout.rstrip('\n').split(SEP)))


def option(target, name, value):
    tmux('set-option', '-p', '-t', target, name, str(value), check=False)


def new_pane(target, name, command=None, folder=None, *, vertical=False, percent=None):
    source = pane(target)
    args = ['split-window', '-P', '-F', '#{pane_id}', '-t', source['id'],
            '-v' if vertical else '-h', '-c', folder or source['cwd']]
    if percent:
        args += ['-l', str(percent) + '%']
    if command:
        args += [shlex.join([str(a) for a in command])]
    identifier = tmux(*args).stdout.strip()
    option(identifier, '@name', name)
    if command:
        # A viewer (Preview, Logs, Changes) runs it again when its workspace is reopened.
        option(identifier, '@workspace_command', json.dumps([str(a) for a in command]))
    if name != 'Directory':
        option(identifier, 'allow-passthrough', 'on')
    return identifier


def next_agent_name(target):
    """The lowest free "Agent N" in the target's workspace, so a new pane is never one of several "Terminal"s.

    With four panes (Agent 1, Agent 2, Terminal, Terminal) the panes could not be told apart when pairing.
    Every window of the session counts, and a number frees up when its pane closes. A pane joined
    to a pair keeps its "Agent N" name, so the numbers never collide when the pair ends.
    """
    used = {int(match.group(1)) for p in panes(pane(target)['session'], all_windows=True)
            if (match := re.fullmatch(r'Agent (\d+)', p['@name']))}
    return 'Agent ' + str(min(set(range(1, len(used) + 2)) - used))


@contextlib.contextmanager
def agent_name_lock():
    """Held while choosing an "Agent N" and giving it to a pane. The menu runs each action in the background, so a
    double-click on Split runs two at once: both picked "Agent 3" (tested 2026-12-05)."""
    STATE.mkdir(parents=True, exist_ok=True)
    with (STATE / 'agent-names.lock').open('a') as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        yield


def new_agent_pane(target, command=None, *, vertical=False):
    """Split off a pane named by next_agent_name; the lock makes a second split wait until this pane has its name."""
    with agent_name_lock():
        return new_pane(target, next_agent_name(target), command, vertical=vertical)


def pick_folder(title='Choose a workspace folder'):
    result = run(['zenity', '--file-selection', '--directory', '--title=' + title], check=False)
    return result.stdout.strip() if result.returncode == 0 else None


# --- Saved workspaces ----------------------------------------------------------
# Each workspace (one tmux session) has a key that stays with it when it closes and opens again. Its record
# says what to bring back: each window's split and, pane by pane, what ran there: which agent on which
# conversation (and the pair it belonged to), Directory, a viewer, or a shell in its folder. The monitor keeps
# the records current every few seconds, so closing the window with X, or the PC going off, loses nothing.

AGENTS = ('claude', 'codex')
# A pane's role in a relay of two agents (a pair) or four; 'top' is the lead of a four-agent relay started by the
# separate agent-chain before it was merged into agent-pair, read as 'orchestrator'.
PAIR_ROLES = ('orchestrator', 'coder', 'top', 'researcher', 'auditor')
PAIR_ORDER = ('orchestrator', 'coder')  # A pair's members when its config names no 'order' (every pair before 2026-12-09).
VIEWERS = {'Preview', 'Logs', 'Changes'}  # Read-only panes whose command runs again; History is not reopened.
# A pane being built for a reopened workspace waits on this until it gets its own command.
PLACEHOLDER = 'sleep infinity'
MODEL = re.compile(r'[\w.:\[\]-]{1,80}')
EFFORT_LEVELS = {'minimal', 'low', 'medium', 'high', 'xhigh', 'max', 'ultra'}
SESSION_ID = re.compile(r'[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}')
LAYOUT_CELL = re.compile(r'(\d+)x(\d+),(\d+),(\d+)')
LAYOUT_ID = re.compile(r',(\d+)(?![\dx])')
_written = {}  # key -> the record this process last wrote, so the monitor rewrites only what changed.


def saved_folder():
    return STATE / 'workspaces'


def read_record(path):
    with contextlib.suppress(OSError, ValueError):
        data = json.loads(Path(path).read_text())
        if isinstance(data, dict) and data.get('key') == Path(path).stem and isinstance(data.get('windows'), list):
            return data
    return None


def saved_workspaces():
    """Every saved workspace, most recently used first."""
    folder = saved_folder()
    found = [r for r in (read_record(p) for p in folder.glob('*.json')) if r] if folder.is_dir() else []
    return sorted(found, key=lambda r: -(r.get('closed') or r.get('last_seen') or 0))


def parse_layout(text):
    """A tmux layout string as a tree: a pane is {w, h, x, y, id}; a split has kind ('{' side by side,
    '[' stacked) and cells instead of an id."""
    body = text.split(',', 1)[1] if ',' in text else ''
    position = 0

    def cell():
        nonlocal position
        match = LAYOUT_CELL.match(body, position)
        if not match:
            raise ValueError('Unreadable layout: ' + text)
        node = dict(zip('whxy', map(int, match.groups())))
        position = match.end()
        if body[position:position + 1] in ('{', '['):
            node['kind'], node['cells'] = body[position], []
            while True:
                position += 1  # Past the opening bracket, then past each comma.
                node['cells'].append(cell())
                if body[position:position + 1] != ',':
                    break
            if body[position:position + 1] != ('}' if node['kind'] == '{' else ']'):
                raise ValueError('Unreadable layout: ' + text)
            position += 1
        else:
            match = LAYOUT_ID.match(body, position)
            if not match:
                raise ValueError('Unreadable layout: ' + text)
            node['id'] = int(match[1])
            position = match.end()
        return node

    root = cell()
    if position != len(body):
        raise ValueError('Unreadable layout: ' + text)
    return root


def leaves(node):
    return [node] if 'cells' not in node else [leaf for cell in node['cells'] for leaf in leaves(cell)]


def grow(node, axis, amount):
    """Lengthen a cell along w or h; inside it, the last column (or row) along that way takes the change."""
    node[axis] += amount
    if 'cells' in node:
        along = (node['kind'] == '{') == (axis == 'w')
        for cell in node['cells'][-1:] if along else node['cells']:
            grow(cell, axis, amount)


def prune(node, drop):
    """The layout without the panes whose ids are in drop, each one's room going to its neighbour."""
    if 'cells' not in node:
        return None if node['id'] in drop else node
    axis = 'w' if node['kind'] == '{' else 'h'
    kept, spare = [], 0
    for original in node['cells']:
        cell = prune(original, drop)
        if cell is None:
            if kept:
                grow(kept[-1], axis, original[axis] + 1)
            else:
                spare += original[axis] + 1
        else:
            if spare:
                grow(cell, axis, spare)
                spare = 0
            kept.append(cell)
    if not kept:
        return None
    if len(kept) == 1:
        only = kept[0]
        grow(only, 'w', node['w'] - only['w'])
        grow(only, 'h', node['h'] - only['h'])
        return only
    cells = []
    for cell in kept:  # Splits the same way nested in each other read as one.
        cells += cell['cells'] if cell.get('kind') == node['kind'] else [cell]
    return {'w': node['w'], 'h': node['h'], 'x': node['x'], 'y': node['y'], 'kind': node['kind'], 'cells': cells}


def layout_text(node):
    """The tree as a tmux layout string, positions worked out again, with tmux's checksum."""
    def place(n, x, y):
        n['x'], n['y'] = x, y
        for cell in n.get('cells', []):
            place(cell, x, y)
            if n['kind'] == '{':
                x += cell['w'] + 1
            else:
                y += cell['h'] + 1

    def text(n):
        head = f"{n['w']}x{n['h']},{n['x']},{n['y']}"
        if 'cells' not in n:
            return head + ',' + str(n['id'])
        return head + n['kind'] + ','.join(text(c) for c in n['cells']) + ('}' if n['kind'] == '{' else ']')

    place(node, 0, 0)
    body = text(node)
    checksum = 0
    for byte in body.encode():
        checksum = ((checksum >> 1) + ((checksum & 1) << 15) + byte) & 0xFFFF
    return f'{checksum:04x},{body}'


def agent_process(pid):
    """The Claude or Codex running in a pane, under a wrapper or a shell: (its name, its arguments)."""
    todo, seen = [str(pid)], 0
    while todo and seen < 80:
        current, seen = todo.pop(0), seen + 1
        with contextlib.suppress(OSError):
            argv = [os.fsdecode(a) for a in Path('/proc', current, 'cmdline').read_bytes().split(b'\0')[:-1]]
            if argv and Path(argv[0]).name in AGENTS:
                return Path(argv[0]).name, argv
            for task in Path('/proc', current, 'task').iterdir():
                todo += (task / 'children').read_text().split()
    return '', []


def process_name(pid):
    with contextlib.suppress(OSError, IndexError):
        argv0 = Path('/proc', str(pid), 'cmdline').read_bytes().split(b'\0')[0]
        return Path(os.fsdecode(argv0)).name
    return ''


def pane_agent_pid(pane_pid):
    """The pane's own agent: the shallowest Claude or Codex process under the pane's shell or wrapper."""
    todo, seen = [str(pane_pid)], 0
    while todo and seen < 80:
        current, seen = todo.pop(0), seen + 1
        if process_name(current) in AGENTS:
            return int(current)
        with contextlib.suppress(OSError):
            for task in Path('/proc', current, 'task').iterdir():
                todo += (task / 'children').read_text().split()
    return None


def calling_agent_pid():
    """The Claude or Codex that runs this hook: the nearest agent among this process's ancestors."""
    pid = os.getppid()
    for _ in range(40):
        if pid <= 1:
            return None
        if process_name(pid) in AGENTS:
            return pid
        try:
            pid = int(Path('/proc', str(pid), 'stat').read_text().rsplit(')', 1)[1].split()[1])
        except (OSError, ValueError, IndexError):
            return None
    return None


def foreign_agent(target):
    """The pid of an agent reporting through this pane that is not the pane's own agent, else None.

    Seen in a real pair: the coder (Codex) started `ghostty -e claude --model opus` from inside its pane. That
    Claude inherited the pane's TMUX_PANE, so its hooks labelled the pane and reported to the pair as the coder: its
    start-up prompt was logged as the human writing to the coder, the real coder's report was filed as an answer to
    the human, and 14 of its progress lines reached the orchestrator as the coder's. Only the pane's own agent (the
    shallowest one under the pane) may speak for it; when either side cannot be found, nothing is blocked."""
    pane_pid = tmux('display-message', '-p', '-t', target, '#{pane_pid}', check=False).stdout.strip()
    own = pane_agent_pid(pane_pid) if pane_pid.isdigit() else None
    mine = calling_agent_pid()
    return mine if own and mine and own != mine else None


def note_foreign(target, pid):
    """Tell the pane's pair (if any) once per process that a foreign agent tried to speak for its member."""
    values = tmux('display-message', '-p', '-t', target, '#{@pair_dir}' + SEP + '#{@pair_role}',
                  check=False).stdout.rstrip('\n').split(SEP)
    if len(values) != 2 or values[1] not in PAIR_ROLES or not Path(values[0], 'events').is_dir():
        return
    marker = Path(values[0], f'foreign-{values[1]}-{pid}.json')
    if not marker.exists():
        with contextlib.suppress(OSError):
            marker.write_text(json.dumps({'pid': pid, 'role': values[1], 'time': time.time(),
                                          'command': ' '.join(Path('/proc', str(pid), 'cmdline').read_bytes()
                                                              .decode(errors='replace').split('\0'))[:400]}))


def launch_options(argv):
    """The model and effort an agent was started with, from its command line ('' when it used the defaults)."""
    model = effort = ''
    for index, arg in enumerate(argv[1:], 1):
        following = argv[index + 1] if index + 1 < len(argv) else ''
        if arg in ('--model', '-m'):
            model = following
        elif arg.startswith('--model='):
            model = arg.split('=', 1)[1]
        elif arg == '--effort':
            effort = following
        elif arg.startswith('--effort='):
            effort = arg.split('=', 1)[1]
        elif arg in ('-c', '--config'):
            key, _, value = following.partition('=')
            value = value.strip().strip('"\'')
            if key.strip() == 'model_reasoning_effort':
                effort = value
            elif key.strip() == 'model':
                model = value
    return model if MODEL.fullmatch(model) else '', effort if effort in EFFORT_LEVELS else ''


def claude_transcript(conversation):
    """Where Claude keeps a conversation, if it still exists."""
    if not SESSION_ID.fullmatch(conversation or ''):
        return None
    return next(iter(sorted((CLAUDE_HOME / 'projects').glob(f'*/{conversation}.jsonl'))), None)


def codex_session(conversation):
    if not SESSION_ID.fullmatch(conversation or ''):
        return None
    return next(iter(sorted(CODEX_SESSIONS.glob(f'*/*/*/rollout-*-{conversation}.jsonl'))), None)


def conversation_of(p, agent, argv):
    """The conversation an agent pane is on: from Claude's hook, or the session file Codex writes, or the
    conversation it was started on."""
    if agent == 'claude':
        transcript = p['@workspace_transcript']
        if transcript and Path(transcript).is_file():
            return Path(transcript).stem
    else:
        session = open_session_file(p['pane_pid'])
        found = SESSION_ID.search(session.name) if session else None
        if found:
            return found[0]
        if SESSION_ID.fullmatch(p['@workspace_thread'] or ''):
            return p['@workspace_thread']
    started = ''
    if '--resume' in argv[:-1]:
        started = argv[argv.index('--resume') + 1]
    elif argv[1:2] == ['resume'] and len(argv) > 2:  # codex resume [options] ID
        started = argv[-1]
    return started if SESSION_ID.fullmatch(started) else ''


def legacy_relay(directory, config):
    """A four-agent relay started by agent-chain before the merge: its folder is under chains/ and its config lists
    'members' {role: {'pane', 'agent', ...}} with the lead as 'top', no 'panes' or 'order' and no saved conversations.
    agent-pair cannot bring one back, so a reopened workspace gives its agents back as plain chats."""
    return Path(directory).parent.name == 'chains' or ('members' in config and 'panes' not in config)


def relay_members(config):
    """A relay's members, top of the hierarchy first: {role: pane}. agent-pair's config gives 'order' and 'panes' for
    both shapes (the shared contract); a pair from before 'order' is orchestrator, coder;
    an agent-chain relay lists 'members', its 'top' read as 'orchestrator'."""
    if config.get('panes'):
        panes = {('orchestrator' if r == 'top' else r): p for r, p in config['panes'].items()}
    else:
        panes = {('orchestrator' if r == 'top' else r): (m or {}).get('pane', '')
                 for r, m in (config.get('members') or {}).items() if isinstance(m, dict)}
    order = [('orchestrator' if r == 'top' else r)
             for r in config.get('order') or (PAIR_ORDER if config.get('panes') else list(panes) or PAIR_ORDER)]
    # Every role in 'order' (no pane: ''), then any the panes have that it does not, so a member is never lost.
    return {role: panes.get(role, '') for role in [*order, *(r for r in panes if r not in order)]}


def member_agent(config, role):
    """Which agent (claude or codex) a relay launched for this role, from its config."""
    for key in (role, 'top') if role == 'orchestrator' else (role,):
        found = (config.get('roles') or {}).get(key) or (config.get('members') or {}).get(key) or {}
        if isinstance(found, dict) and found.get('agent'):
            return found['agent']
    return ''


def pair_part(directory, pane_id, cache):
    """A pane's part in a relay (a pair or four agents) that is still going: {'dir', 'role', 'session'}, or None."""
    if directory not in cache:
        folder = Path(directory)
        with contextlib.suppress(OSError, ValueError):
            cache[directory] = (json.loads((folder / 'config.json').read_text()),
                                json.loads((folder / 'status.json').read_text()) if (folder / 'status.json').is_file() else {})
    config, status = cache.get(directory) or ({}, {})
    if not config or status.get('mode') == 'stopped':
        return None
    role = 'relay' if config.get('relay_pane') == pane_id else \
        next((r for r, p in relay_members(config).items() if p and p == pane_id), '')
    return {'dir': directory, 'role': role, 'session': (status.get('sessions') or {}).get(role, '')} if role else None


def starting_agent(pid, part, cache):
    """An agent pane in its first moment, before Claude or Codex itself is running: read from the wrapper that
    starts it (run-agent here, or agent-pair's), so a workspace closed right after opening keeps it."""
    with contextlib.suppress(OSError):
        argv = [os.fsdecode(a) for a in Path('/proc', str(pid), 'cmdline').read_bytes().split(b'\0')[:-1]]
        if 'run-agent' not in argv:
            return {}
        rest = argv[argv.index('run-agent') + 1:]

        def value(flag):
            return rest[rest.index(flag) + 1] if flag in rest[:-1] else ''

        if rest[:1] and rest[0] in AGENTS:
            kind, conversation = rest[0], value('--id')
        elif part and part['role'] != 'relay':
            config = (cache.get(part['dir']) or ({}, {}))[0]
            kind, conversation = member_agent(config, part['role']), value('--resume')
        else:
            return {}
        if kind in AGENTS:
            return {'kind': kind, 'conversation': conversation if SESSION_ID.fullmatch(conversation) else '',
                    'model': value('--model') if MODEL.fullmatch(value('--model')) else '',
                    'effort': value('--effort') if value('--effort') in EFFORT_LEVELS else ''}
    return {}


def describe_pane(p, cache):
    """What to bring back in this pane, or None for a pane that is not reopened (History, a finished pair's Relay)."""
    item = {'id': int(p['pane_id'][1:]), 'name': p['@name'], 'cwd': p['pane_current_path'], 'active': p['pane_active'] == '1'}
    part = pair_part(p['@pair_dir'], p['pane_id'], cache) if p['@pair_dir'] else None
    if p['@name'] == 'Directory':
        return {**item, 'kind': 'directory'}
    if part and part['role'] == 'relay':
        return {**item, 'kind': 'relay', 'pair': part['dir']}
    agent, argv = agent_process(p['pane_pid'])
    if agent:
        model, effort = launch_options(argv)
        item.update(kind=agent, conversation=conversation_of(p, agent, argv), model=model, effort=effort)
    else:
        item.update(starting_agent(p['pane_pid'], part, cache))
    if item.get('kind'):
        if part:
            item.update(pair=part['dir'], role=part['role'], conversation=part['session'] or item['conversation'])
        return item
    if p['@name'] in ('Relay', 'History'):
        return None
    if p['@name'] in VIEWERS and p['@workspace_command']:
        with contextlib.suppress(ValueError):
            command = json.loads(p['@workspace_command'])
            if isinstance(command, list) and command and all(isinstance(a, str) for a in command):
                return {**item, 'kind': 'viewer', 'command': command}
    return {**item, 'kind': 'shell'}


def capture(session):
    """A workspace as it is now, window by window (Resources is left out)."""
    windows, cache = [], {}
    for window in records('list-windows', ['window_id', 'window_name', 'window_layout', 'window_active'],
                          '-t', session['session_id']):
        if tool_window(window['window_name']):
            continue
        try:
            tree = parse_layout(window['window_layout'])
        except ValueError:
            continue
        found = {int(p['pane_id'][1:]): p for p in panes(window['window_id'])}
        items, drop = [], set()
        for leaf in leaves(tree):
            item = describe_pane(found[leaf['id']], cache) if leaf['id'] in found else None
            if item is None:
                drop.add(leaf['id'])
            else:
                items.append(item)
        tree = prune(tree, drop)
        if tree and items:
            windows.append({'name': window['window_name'], 'active': window['window_active'] == '1',
                            'layout': layout_text(tree), 'panes': items})
    return windows


def system_stopping():
    """While the PC shuts down or the user logs out, panes close one by one: that is never saved."""
    for scope in ([], ['--user']):
        if run(['systemctl', *scope, 'is-system-running'], check=False).stdout.strip() == 'stopping':
            return True
    return False


def save_records():
    """Bring each open workspace's record up to date, and mark the ones that have closed."""
    folder = saved_folder()
    folder.mkdir(parents=True, exist_ok=True)
    now, stopping = time.time(), None
    with (STATE / 'saved.lock').open('a') as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        alive = set()
        live = sessions()
        number_workspaces(live, now)
        for s in live:
            key = s['@workspace_key']
            if not key:
                # A session from before saving existed, or a pair window opened on its own. One still being
                # built has no key yet (it gets one once complete), and one younger than this may be one.
                if now - float(s['session_created'] or now) < 10:
                    continue
                key = uuid.uuid4().hex
                tmux('set-option', '-t', s['session_id'], '@workspace_key', key, check=False)
            alive.add(key)
            windows = capture(s)
            if not windows:
                continue
            path = folder / (key + '.json')
            old = _written.get(key) or read_record(path) or {}
            record = {'key': key, 'folder': s['session_path'], 'label': workspace_label(s), 'windows': windows,
                      'opened': old.get('opened') or now, 'closed': None, 'last_seen': now}
            same = all(old.get(field) == record[field] for field in ('folder', 'label', 'windows', 'closed'))
            if same and now - old.get('last_seen', 0) < 60:
                continue
            if not same:
                stopping = system_stopping() if stopping is None else stopping
                if stopping:
                    return
            atomic_json(path, record)
            _written[key] = record
        records_now = saved_workspaces()
        for record in records_now:
            if record['key'] in alive or record.get('closed'):
                continue
            stopping = system_stopping() if stopping is None else stopping
            if stopping:
                return
            # Closed while this process watched (X, right-click → Close workspace): now. Otherwise (the PC went off) when last seen.
            seen = record.get('last_seen') or now
            record['closed'] = now if record['key'] in _written and now - seen < 90 else seen
            atomic_json(folder / (record['key'] + '.json'), record)
            _written[record['key']] = record
        closed = sorted((r for r in records_now if r['key'] not in alive and r.get('closed')), key=lambda r: -r['closed'])
        for record in closed[RECENT:]:
            (folder / (record['key'] + '.json')).unlink(missing_ok=True)
            _written.pop(record['key'], None)


def run_command(item):
    """The command that brings a pane back ([] for a shell)."""
    kind = item['kind']
    if kind in AGENTS:
        exists = claude_transcript(item.get('conversation')) if kind == 'claude' else codex_session(item.get('conversation'))
        command = [SELF, 'run-agent', kind, 'resume' if exists else 'new', '--keep-name', '--quiet']
        if exists:
            command += ['--id', item['conversation']]
        for flag in ('model', 'effort'):
            if item.get(flag):
                command += ['--' + flag, item[flag]]
        return command
    if kind == 'directory':
        return [HOME / '.local/bin/work-files']
    if kind == 'viewer':
        return item['command']
    return []


def restore_workspace(key):
    """Open a closed workspace as it was: its windows and splits, each agent back in its pane on its own
    conversation, Directory, viewers and shells in their folders. A relay (a pair or four agents) comes back paused,
    or, when it cannot come back whole, as plain chats with a notification."""
    record = read_record(saved_folder() / (key + '.json'))
    if not record:
        raise ValueError('That workspace is no longer saved. Choose New to start one in its folder.')
    folder = record['folder']
    if not Path(folder).is_dir():
        raise ValueError('Its folder is gone: ' + folder)
    STATE.mkdir(parents=True, exist_ok=True)
    with (STATE / 'open.lock').open('a') as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        running = next((s for s in sessions() if s['@workspace_key'] == key), None)
        if running:
            return running['session_id']
        name = 'work-' + hashlib.sha256(folder.encode()).hexdigest()[:12]
        if any(s['session_name'] == name for s in sessions()):
            name += '-' + uuid.uuid4().hex[:8]
        session = None
        try:
            session = build(record, name, folder)
        except BaseException:
            if session is None:
                tmux('kill-session', '-t', '=' + name, check=False)
            raise
        tmux('set-option', '-t', session, '@workspace_path', folder)
        old = record.get('label') or ''
        tmux('set-option', '-t', session, '@workspace_label',
             free_label(re.sub(r'\s*\d*$', '', old) or 'Workspace', label_number(old)))
        # Its own split comes back as it was: no evening out when the window opens.
        tmux('set-option', '-t', session, '@workspace_restored', '1')
        tmux('set-option', '-t', session, '@workspace_key', key)  # Complete: the monitor may save it again.
        atomic_json(saved_folder() / (key + '.json'), {**record, 'closed': None, 'opened': time.time(), 'last_seen': time.time()})
        _written.pop(key, None)
        remember(folder)
    return session


def build(record, name, folder):
    """The panes of a saved workspace, with their layouts, then each one's command."""
    session, starts, pairs, active_window = None, [], {}, None
    for window in record['windows']:
        items = window.get('panes') or []
        if not items:
            continue
        cwds = [item['cwd'] if Path(item.get('cwd') or '').is_dir() else folder for item in items]
        holder = [[] if item['kind'] == 'shell' else [PLACEHOLDER] for item in items]
        fields = '-P', '-F', '#{session_id}' + SEP + '#{window_id}' + SEP + '#{pane_id}'
        if session is None:
            out = tmux('-f', CONFIG, 'new-session', '-d', *fields, '-s', name, '-c', cwds[0], '-x', '300', '-y', '80',
                       *holder[0]).stdout.strip()
        else:
            out = tmux('new-window', '-d', *fields, '-t', session + ':', '-c', cwds[0], *holder[0]).stdout.strip()
        session, window_id, first = out.split(SEP)
        if window.get('name') == 'Pair':
            tmux('rename-window', '-t', window_id, 'Pair')
        ids = [first]
        for cwd, command in zip(cwds[1:], holder[1:]):
            ids.append(tmux('split-window', '-d', '-h', '-f', '-t', ids[-1], '-P', '-F', '#{pane_id}', '-c', cwd,
                            *command).stdout.strip())
        tree = parse_layout(window['layout'])
        tmux('select-layout', '-t', window_id, layout_text(tree))
        for pane_id, item, cwd in zip(ids, items, cwds):
            if item.get('name'):
                option(pane_id, '@name', item['name'])
            if item['kind'] != 'directory':
                option(pane_id, 'allow-passthrough', 'on')
            if item.get('pair') and item['kind'] in ('relay', *AGENTS):
                pairs.setdefault(item['pair'], {})[item.get('role') or 'relay'] = (pane_id, item, cwd)
            else:
                starts.append((pane_id, item, cwd))
            if item.get('active'):
                tmux('select-pane', '-t', pane_id)
        if window.get('active'):
            active_window = window_id
    if session is None:
        raise ValueError('That workspace has nothing saved to bring back.')
    for directory, parts in pairs.items():
        problem = revive_pair(directory, parts)
        if not problem:
            continue
        # The relay cannot come back whole: every one of its agents comes back as a plain chat on its conversation,
        # never some of them paired (Codex's review, 2026-12-09: a four-agent relay must not come back as two).
        for role, (pane_id, item, cwd) in parts.items():
            if role == 'relay':
                tmux('kill-pane', '-t', pane_id, check=False)
            else:
                starts.append((pane_id, item, cwd))
        tell_relay_not_back(directory, problem)
    for pane_id, item, cwd in starts:
        command = run_command(item)
        if command or item['kind'] == 'shell':
            # A shell pane started as one; the others replace their placeholder.
            if command:
                tmux('respawn-pane', '-k', '-t', pane_id, '-c', cwd, shlex.join(map(str, command)))
            if item['kind'] == 'viewer':
                option(pane_id, '@workspace_command', json.dumps(command))
            option(pane_id, '@workspace_status', 'Starting' if item['kind'] in AGENTS else 'Ready')
    if active_window:
        tmux('select-window', '-t', active_window)
    return session


def revive_pair(directory, parts):
    """A relay that was still going (a pair or four agents): agent-pair restarts every member on its conversation
    and the relay, paused. parts: {role or 'relay': (pane, item, cwd)} as saved. Only the exact member set of the
    relay's config comes back paired; '' when it did, else what kept it from coming back."""
    config = {}
    with contextlib.suppress(OSError, ValueError):
        config = json.loads((Path(directory) / 'config.json').read_text())
    if not isinstance(config, dict) or not config:
        return 'its relay folder is gone'
    if legacy_relay(directory, config):
        return 'it was started before four-agent relays could be reopened'
    order = list(relay_members(config))
    saved = [role for role in parts if role != 'relay']
    if 'relay' not in parts or set(saved) != set(order) or len(saved) != len(order):
        missing = [role for role in order if role not in parts] + (['relay strip'] if 'relay' not in parts else [])
        extra = [role for role in saved if role not in order]
        return ('not all of it was saved' + (': no ' + ', '.join(missing) if missing else '')
                + ('; unknown ' + ', '.join(extra) if extra else ''))
    args = [os.environ.get('WORKSPACE_AGENT_PAIR', HOME / '.local/bin/agent-pair'), 'revive', directory,
            '--relay', parts['relay'][0]]
    if tuple(order) == PAIR_ORDER:
        # A pair: the flags every agent-pair understands (unchanged since 2026-10-30):
        #   agent-pair revive DIR --relay PANE --orchestrator PANE [--orchestrator-session ID] --coder PANE [--coder-session ID]
        for role in PAIR_ORDER:
            pane_id, item, _ = parts[role]
            args += ['--' + role, pane_id]
            if item.get('conversation'):
                args += ['--' + role + '-session', item['conversation']]
    else:
        # Four agents (or any other route): the generic form agent-pair's revive accepts since the one-relay merge,
        # one --member per role in the
        # config's 'order', top of the hierarchy first:
        #   agent-pair revive DIR --relay PANE --member ROLE=PANE ... [--member-session ROLE=ID ...]
        # An agent-pair from before the merge refuses it (unknown flag), and the agents come back as plain chats.
        for role in order:
            args += ['--member', f'{role}={parts[role][0]}']
        for role in order:
            if parts[role][1].get('conversation'):
                args += ['--member-session', f'{role}={parts[role][1]["conversation"]}']
    result = run(args, check=False, timeout=60)
    if result.returncode == 0:
        return ''
    said = (result.stderr or result.stdout or '').strip().splitlines()
    return 'agent-pair could not bring it back' + (': ' + said[-1] if said else '')


def tell_relay_not_back(directory, problem):
    """A notification, so a relay that came back as plain chats is never a surprise."""
    config = {}
    with contextlib.suppress(OSError, ValueError):
        config = json.loads((Path(directory) / 'config.json').read_text())
    config = config if isinstance(config, dict) else {}
    name = f'Relay {config["number"]}' if config.get('number') else 'A relay'
    roles = list(relay_members(config)) if config else []
    who = ', '.join(role.title() for role in roles) if roles else 'Its agents'
    spawn(['notify-send', '-a', 'Workspace', '-i', 'utilities-terminal', '-t', '15000',
           f'{name} came back as plain chats',
           f'{who} are back on their conversations, not paired: {problem}. Pair them again from Pairing agents.'])


def ago(moment):
    """How long since a workspace was last open: '1 minute ago' … '23 hours ago',
    '1 day ago' … '7 days ago', then the date."""
    seconds = max(0, time.time() - moment)
    for size, unit, limit in ((60, 'minute', 60), (3600, 'hour', 24), (86400, 'day', 8)):
        count = max(1, int(seconds // size))
        if seconds < size * limit:
            return f"{count} {unit}{'s' if count != 1 else ''} ago"
    then = time.localtime(moment)
    return time.strftime('%-d %B' if then.tm_year == time.localtime().tm_year else '%-d %B %Y', then)


def label_number(label):
    match = re.search(r'(\d+)$', label or '')
    return int(match[1]) if match else None


def free_label(prefix='Workspace', wanted=None):
    """'Workspace N' with the lowest number no open workspace shows (Alt-Tab shows only
    the start of a title, so two open windows must never share a number, even in different folders). Closed ones
    hold no number; a reopened one gets its old number back when it is free."""
    used = {label_number(s['@workspace_label']) for s in sessions()}
    number = wanted if wanted and wanted not in used else 1
    while number in used:
        number += 1
    return f'{prefix} {number}'


def number_workspaces(live, now):
    """Open workspaces never share a number: the older one keeps it and the newer one takes the lowest free one."""
    kept, renumber = set(), []
    for s in sorted(live, key=lambda s: float(s['session_created'] or 0)):
        if not s['@workspace_key'] and now - float(s['session_created'] or now) < 10:
            continue  # Still being built; whatever builds it gives it its number.
        number = label_number(s['@workspace_label'])
        if number is None or number in kept:
            renumber.append(s)
        else:
            kept.add(number)
    for s in renumber:
        number = 1
        while number in kept:
            number += 1
        kept.add(number)
        prefix = re.sub(r'\s*\d*$', '', s['@workspace_label']) or 'Workspace'
        s['@workspace_label'] = f'{prefix} {number}'
        tmux('set-option', '-t', s['session_id'], '@workspace_label', s['@workspace_label'], check=False)
    if renumber:
        refresh_titles()


HINT = ('Open brings a workspace back as you left it: the same panes, agents and conversations. '
        'Closing its window saves it.')


def workspace_entries():
    """Open workspaces first, then the last five closed ones, and what each row opens."""
    save_records()
    live = sessions()
    saved = saved_workspaces()
    rows, selections = [], {}
    # Most recently used first: open ones are in use now (the latest opened on top), then closed ones by when they closed.
    for s in sorted(live, key=lambda s: (-float(s['session_created'] or 0), -int(s['session_id'][1:]))):
        folder, identifier = s['session_path'], 'session:' + s['session_id']
        selections[identifier] = {'folder': folder, 'session': s['session_id']}
        # Last used: an open one is Active, with the number its window title shows (two in one folder stay apart).
        rows.append((identifier, Path(folder).name, active_label(workspace_label(s)), parent(folder)))
    open_keys = {s['@workspace_key'] for s in live}
    closed = sorted((r for r in saved if r['key'] not in open_keys and r.get('closed') and Path(r['folder']).is_dir()),
                    key=lambda r: -r['closed'])
    for record in closed[:RECENT]:
        identifier = 'saved:' + record['key']
        selections[identifier] = {'folder': record['folder'], 'restore': record['key']}
        rows.append(closed_row(record))
    return rows, selections


def closed_row(record):
    return ('saved:' + record['key'], Path(record['folder']).name, last_used(record['closed']), parent(record['folder']))


def parent(folder):
    """The folder a project sits in, last in its row (it can be long): the project's own name comes first."""
    return home_path(str(Path(folder).parent))


def close_session(identifier):
    """Stop a workspace and its agents; it is saved first, so Open brings it back as it was."""
    save_records()
    tmux('kill-session', '-t', identifier, check=False)
    save_records()


def new_folder():
    """New: a recent folder, or any other."""
    projects = [p for p in catalog()['projects'] if Path(p['path']).is_dir()]
    if not projects:
        return pick_folder()
    selected = choose('New workspace', [(p['path'], Path(p['path']).name, home_path(p['path'])) for p in projects],
                      ('Project', 'Folder'), ('--extra-button=Other folder',), ok_label='Create',
                      text=grey('A fresh workspace with two empty panes, in the folder you choose.'))
    return pick_folder() if selected == 'Other folder' else selected


def picker():
    """Cancel, Open or New: a window closes with its X, and New covers any folder."""
    while True:
        rows, selections = workspace_entries()
        result = choose('Workspaces', rows, ('Project', 'Last used', 'Directory'),
                        ('--extra-button=New',), text=grey(HINT), width=980)
        if result == 'New':
            folder = new_folder()
            if folder:
                return {'folder': folder, 'new': True}
            continue
        return selections.get(result)


def ensure_session(folder, new=False):
    folder = str(Path(folder).resolve(strict=True))
    if not Path(folder).is_dir() or any(c in folder for c in '\n\r\x1f'):
        raise ValueError('Choose a folder with a single-line path.')
    STATE.mkdir(parents=True, exist_ok=True)
    with (STATE / 'open.lock').open('a') as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        existing = None if new else next((s for s in sessions() if s['session_path'] == folder), None)
        if existing:
            identifier = existing['session_id']
            tmux('set-option', '-t', identifier, '@workspace_label', workspace_label(existing))
        else:
            label = free_label()
            name = 'work-' + hashlib.sha256(folder.encode()).hexdigest()[:12]
            if any(s['session_name'] == name for s in sessions()):
                name += '-' + uuid.uuid4().hex[:8]
            identifier = tmux('-f', CONFIG, 'new-session', '-d', '-P', '-F', '#{session_id}',
                              '-s', name, '-c', folder, '-x', '160', '-y', '44').stdout.strip()
            first = panes(identifier)[0]['pane_id']
            option(first, '@name', 'Agent 1')
            option(first, 'allow-passthrough', 'on')
            new_pane(first, 'Agent 2', folder=folder)
            # Directory opens on demand from the right-click menu (Show Directory), not at start.
            tmux('select-pane', '-t', first)
            tmux('set-option', '-t', identifier, 'destroy-unattached', 'off')
            tmux('set-option', '-t', identifier, '@workspace_label', label)
            tmux('set-option', '-t', identifier, '@workspace_key', uuid.uuid4().hex)
        tmux('set-option', '-t', identifier, '@workspace_path', folder)
        remember(folder)
    return identifier


def workspace_args(selection):
    folder = selection['folder']
    args = ['xdg-terminal-exec', '--dir=' + folder, str(SELF), 'open', folder]
    if selection.get('new'):
        args.append('--new')
    elif selection.get('session'):
        args += ['--session', selection['session']]
    elif selection.get('restore'):
        args += ['--restore', selection['restore']]
    return args


def open_workspace(folder=None, pick=False, new=False, session=None, restore=None):
    if pick:
        selected = picker()
        if not selected:
            return
        folder, session, restore = selected['folder'], selected.get('session'), selected.get('restore')
        new = new or selected.get('new', False)
    folder = str(Path(folder or os.getcwd()).resolve())
    if not Path(folder).is_dir():
        raise ValueError('Not a folder: ' + folder)
    inside = os.environ.get('TMUX', '')
    expected_socket = tmux('display-message', '-p', '#{socket_path}', check=False).stdout.strip() if inside else ''
    foreign_tmux = inside and inside.split(',')[0] != expected_socket
    if not sys.stdout.isatty() or (new and inside) or foreign_tmux:
        args = workspace_args({'folder': folder, 'new': new, 'session': session, 'restore': restore})
        os.environ.pop('TMUX', None)
        os.environ.pop('TMUX_PANE', None)
        os.execvp(args[0], args)
    if session:
        selected = next((s for s in sessions() if s['session_id'] == session), None)
        if not selected or selected['session_path'] != folder:
            raise ValueError('That workspace has closed. Choose it again from Workspace.')
        target = session
    elif restore:
        target = restore_workspace(restore)
    else:
        target = ensure_session(folder, new=new)
    if os.environ.get('TMUX'):
        tmux('switch-client', '-t', target)
    else:
        selector = ['-S', SOCKET] if '/' in SOCKET else ['-L', SOCKET]
        os.execvp('tmux', ['tmux', *selector, 'attach-session', '-d', '-t', target])


CODEX_DAEMON_DIR = Path('/tmp') / f'codex-daemon-{os.getuid()}'


class AppServer:
    """Read-only JSON-RPC requests over the local Codex Unix WebSocket."""
    def __init__(self):
        candidates = [Path(os.environ['CODEX_APP_SERVER_SOCKET'])] if os.environ.get('CODEX_APP_SERVER_SOCKET') else []
        runtime = Path(os.environ.get('XDG_RUNTIME_DIR', '/run/user/' + str(os.getuid())))
        candidates += sorted(runtime.glob('codex/**/app-server.sock'))
        candidates += sorted(p for p in CODEX_DAEMON_DIR.glob('*') if p.is_socket())
        if not candidates:
            raise OSError('Codex app server is not running.')
        # The daemon's folder also holds its update loop's socket, which drops this handshake, and the folder lists
        # them in no set order: the first one used to be taken, so the relay could not see a joined
        # Codex at all (READY never arrived). Each is tried until one answers.
        problem = None
        for candidate in candidates:
            try:
                self.connect(candidate)
                return
            except (OSError, ValueError, KeyError) as exc:
                problem = exc
                self.close()
        raise problem if isinstance(problem, OSError) else OSError(f'No Codex app server answered: {problem}')

    def connect(self, path):
        self.sock = socket.socket(socket.AF_UNIX)
        self.sock.settimeout(3)
        self.sock.connect(str(path))
        self.buffer = b''
        self.counter = 0
        key = base64.b64encode(os.urandom(16)).decode()
        self.sock.sendall(('GET / HTTP/1.1\r\nHost: localhost\r\nUpgrade: websocket\r\nConnection: Upgrade\r\n'
                          f'Sec-WebSocket-Key: {key}\r\nSec-WebSocket-Version: 13\r\n\r\n').encode())
        while b'\r\n\r\n' not in self.buffer:
            chunk = self.sock.recv(4096)
            if not chunk:
                raise OSError('Codex closed the connection before answering.')
            self.buffer += chunk
        header, self.buffer = self.buffer.split(b'\r\n\r\n', 1)
        if not header.startswith(b'HTTP/1.1 101'):
            self.close()
            raise OSError('Codex local connection was rejected.')
        self.request('initialize', {'clientInfo': {'name': 'workbench_workspace', 'title': 'Workspace', 'version': '1.0'},
                                    'capabilities': {'experimentalApi': True}})
        self.send({'method': 'initialized', 'params': {}})

    def close(self):
        if getattr(self, 'sock', None):
            self.sock.close()

    def read(self, count):
        while len(self.buffer) < count:
            chunk = self.sock.recv(max(4096, count - len(self.buffer)))
            if not chunk:
                raise OSError('Codex disconnected.')
            self.buffer += chunk
        result, self.buffer = self.buffer[:count], self.buffer[count:]
        return result

    def frame(self, data, opcode=1):
        mask = os.urandom(4)
        length = len(data)
        header = bytes([0x80 | opcode, 0x80 | (length if length < 126 else 126 if length < 65536 else 127)])
        if length >= 126:
            header += struct.pack('!H' if length < 65536 else '!Q', length)
        self.sock.sendall(header + mask + bytes(b ^ mask[i % 4] for i, b in enumerate(data)))

    def send(self, value):
        self.frame(json.dumps(value).encode())

    def receive(self):
        fragments = b''
        while True:
            first, second = self.read(2)
            count = second & 127
            if count in (126, 127):
                count = struct.unpack('!H' if count == 126 else '!Q', self.read(2 if count == 126 else 8))[0]
            if count > 32 * 1024 * 1024:
                raise OSError('Codex response is too large.')
            mask = self.read(4) if second & 128 else None
            data = self.read(count)
            if mask:
                data = bytes(b ^ mask[i % 4] for i, b in enumerate(data))
            opcode = first & 15
            if opcode == 8:
                raise OSError('Codex closed the connection.')
            if opcode == 9:
                self.frame(data, 10)
                continue
            if opcode == 10:
                continue
            fragments += data
            if first & 128:
                return json.loads(fragments)

    def request(self, method, params):
        if method not in ('initialize', 'thread/list', 'thread/turns/list'):
            raise ValueError('Workspace only makes read-only Codex requests.')
        self.counter += 1
        identifier = self.counter
        self.send({'id': identifier, 'method': method, 'params': params})
        deadline = time.monotonic() + 5
        while time.monotonic() < deadline:
            result = self.receive()
            if result.get('id') == identifier:
                if 'error' in result:
                    raise OSError(str(result['error']))
                return result['result']
        raise OSError('Codex request timed out.')


# An agent waiting on the human says what for: a permission prompt, or a question.
# 'Needs input' is the older word, still set by pairs started before the change.
ASKING = ('Permission required', 'Clarification requested', 'Needs input')


def status_for_thread(thread, previous=''):
    status = thread.get('status', {})
    kind = status.get('type')
    if kind == 'active':
        flags = set(status.get('activeFlags', []))
        return ('Permission required' if 'waitingOnApproval' in flags else
                'Clarification requested' if 'waitingOnUserInput' in flags else 'Working')
    if kind == 'systemError':
        return 'Error'
    if kind == 'idle':
        return 'Finished' if previous in ('Working', 'Finished', *ASKING) else 'Ready'
    return 'Ready'


def codex_title_name(title):
    title = re.sub(r'^[\u2800-\u28ff✓✔✗⚠⏸▶●◐◑◒◓ ]+', '', title.strip())
    # Attention titles add a separate segment ahead of the conversation name.
    title = re.sub(r'^\[[^\]]*\]\s*(?:Action Required|Working|Idle|Done|Finished)\s*\|\s*',
                   '', title, flags=re.I)
    # The last segment is the project, so a conversation name may contain |.
    return title.rsplit(' | ', 1)[0]


def notify(target, status):
    data = pane(target)
    title = tmux('display-message', '-p', '-t', target, '#{@name}').stdout.strip() or 'Agent'
    spawn(['notify-send', '-a', 'Workspace', '-i', 'utilities-terminal', '-t', '8000',
           title + ' — ' + status, Path(data['root']).name])


def set_status(target, status, *, attention=False):
    previous = tmux('show-option', '-p', '-v', '-t', target, '@workspace_status', check=False).stdout.strip()
    if previous == status:
        return
    option(target, '@workspace_status', status)
    refresh_titles()
    if attention and status in ('Finished', 'Error', *ASKING) and previous in ('Working', *ASKING):
        # An agent in a relay finishes a turn every few seconds (a live four-agent run sent 21 "Finished" notices in
        # 90 s, 2026-12-10); the relay itself notifies when the whole job is done. Errors and questions still notify.
        if status == 'Finished' and tmux('show-option', '-p', '-v', '-t', target, '@pair_dir', check=False).stdout.strip():
            return
        notify(target, status)


# Panes showing tools rather than an agent or terminal stay out of the window title.
TOOL_PANES = {'Directory', 'Preview', 'Logs', 'Changes', 'History', 'GPU', 'Relay'}
# Tabs that show tools: never saved with the workspace, and out of the window title.
TOOL_WINDOWS = {'Resources', 'Agent jobs'}


def tool_window(name):
    """Whether a tab shows a tool (usage, jobs, a relay's log or conversation) rather than agents."""
    return name in TOOL_WINDOWS or name.startswith(('Relay log', 'Conversation'))
# Window titles cannot be coloured, so each state gets a coloured dot in the pane labels' colours.
TITLE_STATES = {'Working': '🔵 Working', 'Starting': '🔵 Starting', 'Finished': '🟢 Finished',
                'Permission required': '🔴 Permission required', 'Clarification requested': '🔴 Clarification requested',
                'Needs input': '🔴 Needs you', 'Error': '🔴 Error', 'Ready': '⚪ Ready', 'Running': '⚪ Running',
                'Stopped': '⚪ Stopped', 'Paused': '🟡 Paused'}


def home_path(path):
    home = str(HOME)
    return '~' + path[len(home):] if path == home or path.startswith(home + '/') else path


def refresh_titles():
    """Title each window: workspace label (or agent), folder, then each pane's state left to right."""
    rows = records('list-panes', ['session_id', 'session_path', 'window_name', '@workspace_label',
                                  '@workspace_title', '@name', '@workspace_agent', '@workspace_status'], '-a')
    for identifier in dict.fromkeys(r['session_id'] for r in rows):
        own = [r for r in rows if r['session_id'] == identifier]
        states = [TITLE_STATES.get(r['@workspace_status'], r['@workspace_status']) for r in own
                  if r['@workspace_status'] and r['@name'] not in TOOL_PANES and not tool_window(r['window_name'])]
        name = own[0]['@workspace_label'] or own[0]['@workspace_agent'].title() or 'Workspace'
        title = clean(' — '.join(filter(None, (name, home_path(own[0]['session_path']), ' · '.join(states)))))
        if title != own[0]['@workspace_title']:
            tmux('set-option', '-t', identifier, '@workspace_title', title, check=False)


def runs_codex(p):
    if p['pane_current_command'] == 'codex':
        return True
    if p['@workspace_agent'] != 'codex':
        return False
    # Codex the Workspace started (a reopened pane, Start Codex) runs under run-agent, so tmux shows python3.
    # Without this its conversation was never learnt while Codex ran on its shared server.
    return p['private'] or p['pane_current_command'] == 'python3' and agent_process(p['pane_pid'])[0] == 'codex'


def monitor_once(api=None):
    # The workspace server first, then each ordinary tab's private agent server.
    servers = [(SOCKET, False), *((s, True) for s in private_sockets())]
    current = []
    for socket_name, private in servers:
        with server(socket_name):
            for p in panes():
                p['socket'], p['private'] = socket_name, private
                if private and not p['@workspace_agent'] and private_agent(p['pane_pid']):
                    p['@workspace_agent'] = private_agent(p['pane_pid'])
                    option(p['pane_id'], '@workspace_agent', p['@workspace_agent'])
                current.append(p)
    codex = [p for p in current if runs_codex(p)]
    threads = None  # Unknown without the Codex server: a pane keeps the conversation it had.
    if codex and api:
        folders = list({p['pane_current_path'] for p in codex})
        threads = api.request('thread/list', {'cwd': folders, 'limit': 100, 'sortKey': 'updated_at',
                                               'useStateDbOnly': True, 'sourceKinds': ['cli', 'vscode', 'appServer']})['data']
    for p in current:
        with server(p['socket']):
            monitor_pane(p, threads)
    for socket_name, _ in servers:
        with server(socket_name):
            refresh_titles()  # Also drops panes that closed since the last poll.


def monitor_pane(p, threads):
    name, cmd, identifier = p['@name'], p['pane_current_command'], p['pane_id']
    if name == 'Directory':
        return
    if p['pane_dead'] == '1':
        set_status(identifier, 'Stopped')
    elif runs_codex(p):
        option(identifier, '@workspace_agent', 'codex')
        title = codex_title_name(p['pane_title'])
        local_threads = [t for t in threads or [] if t.get('cwd') == p['pane_current_path']]
        matches = [t for t in local_threads if t.get('name') == title]
        cached = next((t for t in local_threads if t['id'] == p['@workspace_thread']), None)
        if len(matches) > 1 and cached in matches:
            matches = [cached]
        elif not matches and cached and (not title or not cached.get('name')):
            matches = [cached]
        if not matches and threads is not None:
            option(identifier, '@workspace_thread', '')
        if len(matches) == 1:
            thread = matches[0]
            option(identifier, '@workspace_thread', thread['id'])
            set_status(identifier, status_for_thread(thread, p['@workspace_status']), attention=not p['private'])
        elif p['pane_title'] and '\u2800' <= p['pane_title'][0] <= '\u28ff':
            set_status(identifier, 'Working')
        else:
            set_status(identifier, 'Running')
    elif cmd in ('bash', 'zsh', 'fish'):
        if p['@workspace_started']:
            set_status(identifier, 'Working')
        elif p['@workspace_status'] not in ('Finished', 'Error'):
            set_status(identifier, 'Ready')
    elif cmd == 'claude' or p['@workspace_agent'] == 'claude':
        if not p['@workspace_status']:
            set_status(identifier, 'Running')
    elif name.startswith('Agent'):
        set_status(identifier, 'Working' if p['@workspace_started'] else 'Running')


def monitor():
    STATE.mkdir(parents=True, exist_ok=True)
    lock = (STATE / 'monitor.lock').open('a')
    try:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
    except BlockingIOError:
        return
    api = None
    while True:
        try:
            if api is None:
                api = AppServer()
            monitor_once(api)
        except (OSError, ValueError, KeyError, subprocess.SubprocessError):
            if api:
                api.close()
            api = None
            try:
                monitor_once()
            except (OSError, ValueError, KeyError, subprocess.SubprocessError):
                pass  # A pane may disappear while the monitor is polling it.
        try:
            save_records()
        except Exception as exc:  # Saving must never stop the activity indicators.
            print('Saving workspaces failed:', type(exc).__name__, exc, file=sys.stderr, flush=True)
        time.sleep(3)


def hook():
    """Claude events update only the matching workspace or private-tab pane; never alter prompts."""
    try:
        event = json.load(sys.stdin)
        target = os.environ.get('TMUX_PANE')
        if not target or not os.environ.get('TMUX'):
            return
        socket_name = os.environ['TMUX'].split(',')[0]
        expected = tmux('display-message', '-p', '#{socket_path}', check=False).stdout.strip()
        private = socket_name != expected
        if private and socket_name not in private_sockets():
            return
        with server(socket_name if private else SOCKET):
            stranger = foreign_agent(target)
            if stranger:
                # Another agent started inside this pane (it inherited TMUX_PANE): it must not label the pane or
                # speak for it to a pair. Checked before anything is changed.
                note_foreign(target, stranger)
                return
            option(target, '@workspace_agent', 'claude')
            # A background helper (subagent) reports its tool calls through these same hooks, marked
            # with agent_id. They keep the pane's label honest (work is going on) but say nothing about
            # the conversation itself: whether it is mid-turn, which transcript it writes, or what a pair sees.
            helper = bool(event.get('agent_id'))
            if event.get('transcript_path') and not helper:
                option(target, '@workspace_transcript', event['transcript_path'])
            name = event.get('hook_event_name')
            turn = None if helper or (name == 'SessionStart' and event.get('source') == 'compact') else TURN.get(name)
            if turn:
                # The conversation's own turn, for an agent pair deciding whether it may type in this pane.
                option(target, '@workspace_turn', turn)
                option(target, '@workspace_turn_at', f'{time.time():.1f}')
            mapping = {'SessionStart': 'Ready', 'UserPromptSubmit': 'Working', 'PreToolUse': 'Working',
                       'PermissionRequest': 'Permission required', 'Stop': 'Finished', 'StopFailure': 'Error', 'SessionEnd': 'Ready'}
            state = mapping.get(name)
            if name == 'Notification' and event.get('notification_type') == 'permission_prompt':
                state = 'Permission required'
            elif name == 'Notification' and event.get('notification_type') == 'elicitation_dialog':
                state = 'Clarification requested'
            if state:
                # Ordinary tabs keep their previous behavior: no desktop notifications.
                set_status(target, state, attention=not private)
            forward_to_pair(target, event)
    except (OSError, ValueError, subprocess.SubprocessError):
        pass


PAIR_EVENTS = ('UserPromptSubmit', 'Stop', 'StopFailure', 'SessionStart', 'SessionEnd')
# Whether Claude's conversation itself is in a turn. An interrupted turn (Esc) sends no Stop, so readers
# also look at @workspace_turn_at: a turn they cannot see on screen counts only while it is fresh.
TURN = {'UserPromptSubmit': 'working', 'PreToolUse': 'working', 'PermissionRequest': 'working',
        'Stop': 'idle', 'StopFailure': 'idle', 'SessionStart': 'idle', 'SessionEnd': 'idle'}


def forward_to_pair(target, event):
    """A Claude that joined an agent pair after it started reports its turns to the pair's relay:
    turn start and end, a failed turn, a cleared or compacted conversation, quitting, and each tool
    call as a heartbeat (a file the relay reads, not an event)."""
    name = event.get('hook_event_name')
    if os.environ.get('AGENT_PAIR_DIR') or name not in PAIR_EVENTS + ('PreToolUse',):
        return  # Agents launched by agent-pair report through their own hook.
    if event.get('agent_id') and name != 'PreToolUse':
        return  # A background helper's turn is not the agent's own; its tool calls still count as signs of life.
    values = tmux('display-message', '-p', '-t', target, '#{@pair_dir}' + SEP + '#{@pair_role}',
                  check=False).stdout.rstrip('\n').split(SEP)
    if len(values) != 2 or values[1] not in PAIR_ROLES or not Path(values[0], 'events').is_dir():
        return
    if name == 'PreToolUse':
        Path(values[0], 'heartbeat-' + values[1]).touch()
        # A message the orchestrator marked PAIR-NOW reaches Claude next to this tool call; never a helper's.
        urgent = None if event.get('agent_id') else take_urgent(values[0], values[1])
        if urgent:
            print(json.dumps({'hookSpecificOutput': {'hookEventName': 'PreToolUse', 'additionalContext': urgent}}))
        return
    # Its background work and own check-ins tell the relay that it will wake by itself, and which plain-text
    # prompts are its scheduled check-ins rather than the human typing.
    fields = ('hook_event_name', 'session_id', 'prompt', 'last_assistant_message', 'model', 'transcript_path',
              'source', 'reason', 'error', 'error_details', 'background_tasks', 'session_crons', 'prompt_id', 'effort')
    data = {key: event[key] for key in fields if event.get(key) is not None}
    data.update(role=values[1], time=time.time())
    events = Path(values[0], 'events')
    with tempfile.NamedTemporaryFile(mode='w', dir=events, prefix='.', delete=False) as file:
        json.dump(data, file, ensure_ascii=False)
        temp = Path(file.name)
    temp.replace(events / f'{time.time_ns()}-{values[1]}.json')
    if name == 'UserPromptSubmit' and event.get('prompt'):
        # What the human types carries a line saying where the agent's answer goes (agent-pair decides).
        try:
            context = subprocess.run([os.environ.get('WORKSPACE_AGENT_PAIR', str(HOME / '.local/bin/agent-pair')),
                                      'human-context', values[0], values[1]], input=event['prompt'], text=True,
                                     capture_output=True, timeout=5).stdout.strip()
        except (OSError, subprocess.SubprocessError):
            context = ''
        if context:
            print(json.dumps({'hookSpecificOutput': {'hookEventName': 'UserPromptSubmit', 'additionalContext': context}}))


def take_urgent(directory, role):
    """The pair's oldest unread urgent message for this agent, claimed so the relay never sends it as well
    (agent-pair claims one the same way)."""
    folder = Path(directory, 'urgent', role)
    for path in sorted(folder.glob('*.md')) if folder.is_dir() else []:
        taken = path.with_suffix('.read')
        try:
            path.rename(taken)
        except OSError:
            continue
        events = Path(directory, 'events')
        with tempfile.NamedTemporaryFile(mode='w', dir=events, prefix='.', delete=False) as file:
            json.dump({'hook_event_name': 'UrgentRead', 'file': taken.name, 'role': role, 'time': time.time()}, file)
            temp = Path(file.name)
        temp.replace(events / f'{time.time_ns()}-{role}.json')
        return taken.read_text()
    return None


def run_agent(agent, mode, conversation='', model='', effort='', keep_name=False, quiet=False):
    """An agent in this pane: new, a conversation to choose, the latest one, or (reopening a workspace) the
    conversation it was on, with the model and effort it was started with. quiet: no Codex update prompt
    in the way of a reopened conversation (Update now is its default answer)."""
    target = os.environ.get('TMUX_PANE')
    if target:
        option(target, '@workspace_agent', agent)
        # A conversation it resumes is known from the start, so the workspace saves it even before the agent reports.
        transcript = claude_transcript(conversation) if agent == 'claude' and conversation else None
        option(target, '@workspace_thread', conversation if agent == 'codex' else '')
        option(target, '@workspace_transcript', transcript or '')
        if not keep_name:
            # Since 2026-12-05 an agent pane keeps a number ("Agent 3"), so two Claudes are never both "Claude";
            # which agent runs there shows in its status, the window title and the pair picker. The name is read
            # inside the lock: a pane Start Claude splits off runs this before its creator has named it.
            with agent_name_lock():
                current = tmux('display-message', '-p', '-t', target, '#{@name}').stdout.strip()
                if not re.fullmatch(r'Agent \d+', current):
                    option(target, '@name', next_agent_name(target))
        set_status(target, 'Starting')
    options = []
    if model:
        options += ['--model', model] if agent == 'claude' else ['-m', model]
    if effort:
        options += ['--effort', effort] if agent == 'claude' else ['-c', 'model_reasoning_effort=' + json.dumps(effort)]
    if quiet and agent == 'codex':
        options += ['-c', 'check_for_update_on_startup=false']
    if agent == 'claude':
        args = ['claude', *options, *({'resume': ['--resume', *([conversation] if conversation else [])],
                                        'continue': ['--continue']}.get(mode, []))]
    else:
        args = ['codex', *({'resume': ['resume'], 'continue': ['resume', '--last']}.get(mode, [])), *options,
                *([conversation] if mode == 'resume' and conversation else [])]
    try:
        subprocess.run(args, check=False)
    finally:
        if target:
            set_status(target, 'Ready')
        os.execvp('/bin/bash', ['/bin/bash', '-l'])


def start_agent(target, agent, mode):
    source = pane(target)
    available = next((p for p in panes(source['window'])
                      if p['pane_current_command'] == 'bash' and p['@name'].startswith('Agent') and
                      shell_idle(int(p['pane_pid']))), None)
    command = [SELF, 'run-agent', agent, mode]
    if available:
        identifier = available['pane_id']
        # Only replace an idle shell with no foreground job or child processes.
        tmux('respawn-pane', '-k', '-t', identifier, '-c', available['pane_current_path'], shlex.join(map(str, command)))
    else:
        identifier = new_agent_pane(target, command)
    option(identifier, 'allow-passthrough', 'on')
    tmux('select-pane', '-t', identifier)


def shell_idle(pid):
    try:
        children = Path(f'/proc/{pid}/task/{pid}/children').read_text().strip()
        return not children
    except OSError:
        return False


def open_file(path, line=None, column=None):
    path = Path(path).resolve()
    if not path.exists():
        raise ValueError('File not found: ' + str(path))
    if line and path.is_file():
        spawn(['gnome-text-editor', path, f'+{line}:{column or 1}'])
    else:
        spawn(['xdg-open', path])


def parse_reference(word, folder):
    value = word.strip()
    line = column = None
    previous = None
    while previous != value:
        previous = value
        value = value.strip('`\'"()[]<>{}').rstrip('.,;!?')
        match = re.search(r':(\d+)(?::(\d+))?:?$', value)
        if match:
            line = int(match[1])
            column = int(match[2]) if match[2] else None
            value = value[:match.start()]
        value = value.rstrip(':')
    return Path(folder, os.path.expanduser(value)).resolve(), line, column


def clicked_reference(word, text_line, x, folder):
    """The file a right-click points at, also when its path has spaces. tmux gives only the space-separated word
    under the mouse, so a path like `~/Project notes/REPORT.md` was split and never opened. The word alone is tried first, as
    before; otherwise every stretch of the clicked line that covers the word, starts like a path and ends at a word
    boundary is tried, longest first, and the first that exists wins."""
    first = parse_reference(word, folder)
    if first[0].exists() or not text_line or not word:
        return first
    spots = [m.start() for m in re.finditer(re.escape(word), text_line)]
    if not spots:
        return first
    try:
        click = int(x)
    except (TypeError, ValueError):
        click = spots[0]
    at = min(spots, key=lambda s: abs(s + len(word) / 2 - click))
    end_of_word = at + len(word)
    # A path starts at /, ~ or ./ after a space, a quote or a bracket (or at the line start).
    starts = [i for i in range(0, at + 1) if text_line[i] in '/~.' and (i == 0 or text_line[i - 1] in ' \t\'"`(<[{')]
    ends = [j for j in range(end_of_word, len(text_line) + 1)
            if j == len(text_line) or text_line[j] in ' \t\'"`)>]}']
    found = []
    for i in starts:
        for j in ends:
            if j - i > 4096:
                break
            path, line, column = parse_reference(text_line[i:j], folder)
            if path.exists():
                found.append((j - i, (path, line, column)))
    return max(found, key=lambda f: f[0])[1] if found else first


def find_file(target, content=False):
    root = Path(pane(target)['root'])
    query = dialog('entry', 'Search project' if content else 'Find file',
                   'Text to find:' if content else 'Part of the file name:')
    if not query:
        return
    if content:
        result = run(['rg', '--json', '--fixed-strings', '--max-count=30', '--', query, '.'],
                     cwd=root, check=False)
        matches = []
        for raw in result.stdout.splitlines():
            item = json.loads(raw)
            if item['type'] == 'match':
                data = item['data']
                name = data['path'].get('text')
                if name:
                    line = data['line_number']
                    matches.append((str(len(matches)), name, str(line), data['lines'].get('text', '').strip()))
                    if len(matches) >= 300:
                        break
        selected = choose('Search results', matches, ('File', 'Line', 'Text')) if matches else None
        if selected is not None:
            entry = matches[int(selected)]
            open_file(root / entry[1], int(entry[2]))
    else:
        result = run(['fdfind', '--type', 'f', '--hidden', '--exclude', '.git', '--fixed-strings',
                      '--', query, '.'], cwd=root, check=False)
        files = result.stdout.splitlines()[:500]
        selected = choose('Files', [(str(i), file) for i, file in enumerate(files)]) if files else None
        if selected is not None:
            open_file(root / files[int(selected)])
    if not (matches if content else files):
        info('No matches in this project.')


def git_root(target):
    folder = pane(target)['root']
    result = run(['git', '-C', folder, 'rev-parse', '--show-toplevel'], check=False)
    if result.returncode:
        raise ValueError('This workspace is not a Git repository.')
    return Path(result.stdout.strip())


def review(target):
    spawn(['meld', git_root(target)])


def worktree(target):
    root = git_root(target)
    branch = dialog('entry', 'Separate working folder', 'Name for the new branch:')
    if not branch:
        return
    result = run(['git', 'check-ref-format', '--branch', branch], check=False)
    if result.returncode or branch in ('main', 'master'):
        raise ValueError('Choose a valid new feature branch name.')
    base = pick_folder('Choose the parent folder for the separate checkout')
    if not base:
        return
    destination = Path(base) / (root.name + '-' + branch.replace('/', '-'))
    if destination.exists():
        raise ValueError('That folder already exists: ' + str(destination))
    result = run(['git', '-C', root, 'worktree', 'add', '-b', branch, destination], check=False)
    if result.returncode:
        raise ValueError(result.stderr.strip())
    remember(destination)
    spawn(['xdg-terminal-exec', '--dir=' + str(destination), str(SELF), 'open', destination])


def preview(target, path):
    source = pane(target)
    existing = next((p for p in panes(source['window']) if p['@name'] == 'Preview'), None)
    command = shlex.join([str(SELF), 'render-preview', str(path)])
    if existing:
        tmux('respawn-pane', '-k', '-t', existing['pane_id'], command)
        option(existing['pane_id'], '@workspace_command', json.dumps([str(SELF), 'render-preview', str(path)]))
    else:
        new_pane(target, 'Preview', [SELF, 'render-preview', path], percent=40)


def render_preview(path):
    path = Path(path)
    if not path.is_file():
        raise ValueError('Choose a text or Markdown file to preview.')
    command = ['glow', '-s', 'dark', '-w', '80', str(path)] if path.suffix == '.md' else \
              ['batcat', '--color=always', '--style=numbers', '--paging=never', '--', str(path)]
    result = run(command, check=False)
    STATE.mkdir(parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile(mode='w', dir=STATE, suffix='.preview') as file:
        file.write(result.stdout or result.stderr)
        file.flush()
        subprocess.run(['less', '-R', '--mouse', '--wheel-lines=1', file.name])


def extract_item(item):
    kind = item.get('type', '')
    if kind == 'userMessage':
        text = '\n'.join(block.get('text', '') for block in item.get('content', []) if block.get('type') == 'text')
    elif kind == 'agentMessage':
        text = item.get('text', '')
    elif kind == 'commandExecution':
        text = item.get('command', '') + '\n' + (item.get('aggregatedOutput') or '')
    else:
        return ''
    return kind + '\n' + text + '\n\n'


def output_text(target):
    details = next(p for p in panes() if p['pane_id'] == target)
    if details['@workspace_thread']:
        try:
            api = AppServer()
            turns, cursor = [], None
            try:
                for _ in range(100):
                    args = {'threadId': details['@workspace_thread'], 'limit': 100, 'itemsView': 'full'}
                    if cursor:
                        args['cursor'] = cursor
                    result = api.request('thread/turns/list', args)
                    turns += result['data']
                    cursor = result.get('nextCursor')
                    if not cursor:
                        break
                if turns:
                    turns.sort(key=lambda turn: turn.get('startedAt') or 0)
                    return ''.join(extract_item(item) for turn in turns for item in turn.get('items', []))
            finally:
                api.close()
        except (OSError, KeyError, ValueError):
            pass
    transcript = details['@workspace_transcript']
    if transcript and Path(transcript).is_file():
        pieces = []
        with Path(transcript).open() as file:
            for line in file:
                try:
                    message = json.loads(line)
                    if message.get('type') in ('user', 'assistant'):
                        content = message.get('message', {}).get('content', [])
                        text = content if isinstance(content, str) else '\n'.join(c.get('text', '') for c in content if c.get('type') == 'text')
                        if text:
                            pieces.append(message['type'] + '\n' + text + '\n\n')
                except ValueError:
                    continue
        if pieces:
            return ''.join(pieces)
    return tmux('capture-pane', '-p', '-t', target, '-S', '-').stdout


def pane_output(target, action):
    text = output_text(target)
    if action == 'export':
        result = run(['zenity', '--file-selection', '--save', '--confirm-overwrite',
                      '--title=Save agent output', '--filename=agent-output.txt'], check=False)
        if result.returncode == 0:
            Path(result.stdout.strip()).write_text(text)
        return
    STATE.mkdir(parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile(mode='w', prefix='agent-output-', suffix='.txt', dir=STATE, delete=False) as file:
        file.write(text)
        path = Path(file.name)
    if action == 'search':
        query = dialog('entry', 'Search agent output', 'Text to find:')
        if query is None:
            path.unlink()
            return
        matches = [(str(i), str(i + 1), line) for i, line in enumerate(text.splitlines()) if query.casefold() in line.casefold()]
        selected = choose('Matching output', matches[:300], ('Line', 'Text')) if matches else None
        if selected is None:
            if not matches:
                info('No matches in this agent’s output.')
            path.unlink()
            return
        open_file(path, int(selected) + 1)
    else:
        open_file(path)


CODEX_SESSIONS = CODEX_HOME / 'sessions'
CLAUDE_TOOLS = {'Bash': ('ran', 'command'), 'Read': ('read', 'file_path'), 'Edit': ('edited', 'file_path'),
                'MultiEdit': ('edited', 'file_path'), 'Write': ('wrote', 'file_path'),
                'NotebookEdit': ('edited', 'notebook_path'), 'Grep': ('searched for', 'pattern'),
                'Glob': ('looked for', 'pattern'), 'WebFetch': ('fetched', 'url'),
                'WebSearch': ('searched the web for', 'query'), 'Agent': ('asked an agent to', 'description'),
                'Task': ('asked an agent to', 'description'), 'Skill': ('used the skill', 'skill'),
                'Monitor': ('watched', 'description'), 'TaskStop': ('stopped a background task', '')}
# The agent's own plumbing, not work worth reading about.
HIDDEN_TOOLS = {'ToolSearch'}
# Pasted into Claude Code, a path to an existing image can turn into an attached image and break
# the surrounding lines apart, so tool lines name images by file name only.
IMAGE_FILE = re.compile(r'\.(?:png|jpe?g|gif|webp|bmp|tiff?|heic|avif|svg)$', re.IGNORECASE)
IMAGE_PATH = re.compile(r'(?<![\w.~/-])(?:~|\.{0,2})?/(?:[^\s\'"`/]+/)*([^\s\'"`/]+\.(?:png|jpe?g|gif|webp|bmp|tiff?|heic|avif|svg))\b',
                        re.IGNORECASE)


def tidy(text):
    """Trailing spaces and blank lines at either end removed."""
    lines = [line.rstrip() for line in text.splitlines()]
    while lines and not lines[-1]:
        lines.pop()
    while lines and not lines[0]:
        lines.pop(0)
    return '\n'.join(lines)


def tool_line(verb, detail=''):
    """One line for something the agent did: '  • ran: npm test'."""
    detail = next((line.strip() for line in str(detail or '').splitlines() if line.strip()), '')
    detail = IMAGE_PATH.sub(r'\1', home_path(detail))
    if len(detail) > 160:
        detail = detail[:159] + '…'
    return '  • ' + verb + (': ' + detail if detail else '')


def claude_prompt(text):
    """What the person typed, without Claude Code's wrappers; '' for Claude's own messages."""
    text = re.sub(r'<system-reminder>.*?</system-reminder>', '', text, flags=re.S)
    if re.match(r'\s*<(task-notification|local-command-stdout|local-command-stderr)>', text):
        return ''
    command = re.search(r'<command-name>(.*?)</command-name>', text, re.S)
    if command:
        arguments = re.search(r'<command-args>(.*?)</command-args>', text, re.S)
        return (command[1].strip() + ' ' + (arguments[1].strip() if arguments else '')).strip()
    shell = re.search(r'<bash-input>(.*?)</bash-input>', text, re.S)
    if shell:
        return '! ' + shell[1].strip()
    text = re.sub(r'</?(pasted_content|bash-stdout|bash-stderr)\b[^>]*>', '', text)
    return text.strip()


def claude_conversation(path):
    """[speaker, [text, ...]] entries from a Claude Code transcript, in order."""
    entries, queued, typed = [], [], []

    def add(speaker, text):
        if not text:
            return
        if entries and entries[-1][0] == speaker:
            entries[-1][1].append(text)
        else:
            entries.append([speaker, [text]])

    with Path(path).open(errors='replace') as file:
        for line in file:
            try:
                message = json.loads(line)
            except ValueError:
                continue
            if not isinstance(message, dict) or message.get('isSidechain'):
                continue
            kind = message.get('type')
            if kind == 'system' and message.get('subtype') == 'compact_boundary':
                add('', '(The conversation was compacted here.)')
            elif kind == 'attachment':
                # A message typed while Claude was busy reaches it mid-turn as an attachment.
                item = message.get('attachment') or {}
                if item.get('type') == 'queued_command' and (item.get('origin') or {}).get('kind') == 'human' \
                        and isinstance(item.get('prompt'), str):
                    text = claude_prompt(item['prompt'])
                    if text in typed:
                        typed.remove(text)
                    elif text:
                        queued.append(text)
                        add('You', text)
            elif kind == 'user' and not (message.get('isMeta') or message.get('isCompactSummary')
                                         or message.get('isVisibleInTranscriptOnly')):
                content = message.get('message', {}).get('content')
                blocks = [{'type': 'text', 'text': content}] if isinstance(content, str) else content or []
                parts = [claude_prompt(b.get('text', '')) if b.get('type') == 'text' else
                         '[image]' if b.get('type') == 'image' else '' for b in blocks if isinstance(b, dict)]
                text = '\n'.join(part for part in parts if part)
                if text in queued:
                    queued.remove(text)
                elif text:
                    typed.append(text)
                    add('You', text)
            elif kind == 'assistant':
                for block in message.get('message', {}).get('content') or []:
                    if not isinstance(block, dict):
                        continue
                    if block.get('type') == 'text' and block.get('text', '').strip():
                        add('Claude', block['text'].strip())
                    elif block.get('type') == 'tool_use' and block.get('name') not in HIDDEN_TOOLS:
                        verb, field = CLAUDE_TOOLS.get(block.get('name'), (block.get('name', 'tool'), ''))
                        detail = (block.get('input') or {}).get(field, '') if field else ''
                        if block.get('name') == 'Read' and IMAGE_FILE.search(str(detail)):
                            verb, detail = 'viewed image', Path(str(detail)).name
                        add('Claude', tool_line(verb, detail))
    return entries


def codex_entries(items):
    """[speaker, [text, ...]] entries from Codex conversation items: the Codex server's
    (userMessage, agentMessage, …) or a saved session file's (UserMessage, AgentMessage, …)."""
    entries = []

    def add(speaker, text):
        if text:
            if entries and entries[-1][0] == speaker:
                entries[-1][1].append(text)
            else:
                entries.append([speaker, [text]])

    def texts(content):
        return '\n'.join(block.get('text', '') if block.get('type', '').lower() == 'text' else '[image]'
                         for block in content or [] if isinstance(block, dict)).strip()

    for item in items:
        kind = str(item.get('type', '')).lower()
        if kind == 'usermessage':
            add('You', texts(item.get('content')))
        elif kind == 'agentmessage':
            add('Codex', (item.get('text') or texts(item.get('content'))).strip())
        elif kind == 'commandexecution':
            command = item.get('command', '')
            actions = item.get('commandActions') or []
            if actions and actions[0].get('command'):
                command = actions[0]['command']
            elif isinstance(command, list):
                command = command[2] if len(command) > 2 and command[1] in ('-lc', '-c') else shlex.join(command)
            add('Codex', tool_line('ran', command))
        elif kind == 'filechange':
            changes = item.get('changes') or []
            paths = list(changes) if isinstance(changes, dict) else [c.get('path', '') for c in changes]
            add('Codex', tool_line('edited', ', '.join(home_path(p) for p in paths if p)))
        elif kind == 'websearch':
            add('Codex', tool_line('searched the web for', item.get('query', '')))
        elif kind == 'imageview':
            add('Codex', tool_line('viewed image', Path(item['path']).name if item.get('path') else ''))
        elif kind == 'contextcompaction':
            add('', '(The conversation was compacted here.)')
    return entries


def open_session_files(pid):
    """The Codex session files a process (or one of its children) has open: the conversation a Codex on its own
    writes, any earlier one left open after /resume or /new, and those of agents it started."""
    pending, seen, found = [str(pid)], set(), set()
    while pending:
        current = pending.pop()
        if current in seen:
            continue
        seen.add(current)
        with contextlib.suppress(OSError):
            for fd in Path('/proc', current, 'fd').iterdir():
                with contextlib.suppress(OSError):
                    target = os.readlink(fd)
                    if target.startswith(str(CODEX_SESSIONS) + '/') and target.endswith('.jsonl'):
                        found.add(Path(target))
        with contextlib.suppress(OSError):
            pending += Path('/proc', current, 'task', current, 'children').read_text().split()
    return found


def open_session_file(pid):
    """The Codex session file a process (or one of its children) is writing, if any. With several open, the one
    written last."""
    def written(path):
        try:
            return path.stat().st_mtime
        except OSError:
            return 0
    return max(open_session_files(pid), key=written, default=None)


def codex_conversation(details):
    """Entries from the pane's Codex conversation: its saved session file, else the Codex server."""
    thread = details['@workspace_thread']
    files = sorted(CODEX_SESSIONS.glob(f'*/*/*/rollout-*-{thread}.jsonl')) if thread else []
    session = files[-1] if files else open_session_file(details['pane_pid'])
    if session and session.is_file():
        items = []
        with session.open(errors='replace') as file:
            for line in file:
                with contextlib.suppress(ValueError, AttributeError):
                    record = json.loads(line)
                    payload = record.get('payload') or {}
                    if record.get('type') == 'event_msg' and payload.get('type') == 'item_completed':
                        items.append(payload.get('item') or {})
        if items:
            return codex_entries(items)
    if thread:
        with contextlib.suppress(OSError, KeyError, ValueError):
            api = AppServer()
            try:
                turns, cursor = [], None
                for _ in range(100):
                    arguments = {'threadId': thread, 'limit': 100, 'itemsView': 'full'}
                    if cursor:
                        arguments['cursor'] = cursor
                    result = api.request('thread/turns/list', arguments)
                    turns += result['data']
                    cursor = result.get('nextCursor')
                    if not cursor:
                        break
            finally:
                api.close()
            turns.sort(key=lambda turn: turn.get('startedAt') or 0)
            return codex_entries([item for turn in turns for item in turn.get('items', [])])
    return []


def render_conversation(agent, folder, entries):
    lines = [f'Conversation with {agent} in {home_path(folder)} '
             f'(copied {time.strftime("%Y-%m-%d %H:%M")})']
    for speaker, parts in entries:
        lines.append('')
        if speaker:
            lines.append(speaker + ':')
        # A step repeated back to back (the same file read four times) is one line with a count.
        folded = []
        for part in parts:
            if folded and part.startswith('  • ') and folded[-1][0] == part:
                folded[-1][1] += 1
            else:
                folded.append([part, 1])
        for index, (part, times) in enumerate(folded):
            if times > 1:
                part += f' (×{times})'
            if index and not part.startswith('  • '):
                lines.append('')
            lines.append(part)
    return '\n'.join(lines) + '\n'


def copy_everything(target):
    """Right-click → Copy everything: an agent's whole conversation, or a terminal's whole history."""
    details = next((p for p in panes() if p['pane_id'] == target), None)
    if details is None:
        raise ValueError('This pane has closed.')
    agent = details['pane_current_command'] if details['pane_current_command'] in ('claude', 'codex') else \
        private_agent(details['pane_pid'])
    text, note = '', ''
    if agent in ('claude', 'codex'):
        name = agent.title()
        entries = []
        if agent == 'claude' and details['@workspace_transcript'] and Path(details['@workspace_transcript']).is_file():
            entries = claude_conversation(details['@workspace_transcript'])
        elif agent == 'codex':
            entries = codex_conversation(details)
        if entries:
            text = render_conversation(name, details['pane_current_path'], entries)
            messages = sum(1 for speaker, _ in entries if speaker)
            note = f'Copied the whole conversation with {name} ({messages} messages). Paste with Ctrl+V.'
        else:
            note = f'Copied what is on screen: {name}’s full conversation was not found. Paste with Ctrl+V.'
    if not text:
        # Joined lines, so wrapped commands and output paste as they were typed and printed.
        text = tidy(tmux('capture-pane', '-p', '-J', '-t', target, '-S', '-', '-E', '-').stdout)
        if text:
            text += '\n'
            note = note or f'Copied everything in this terminal ({text.count(chr(10))} lines). Paste with Ctrl+V.'
    if not text:
        tmux('display-message', '-d', '3000', '-t', target, 'Nothing to copy yet.', check=False)
        return
    subprocess.run(['wl-copy'], input=text, text=True, check=False, timeout=15,
                   stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    tmux('display-message', '-d', '4000', '-t', target, note, check=False)


def resources(target, what='usage'):
    """System usage (htop over nvidia-smi) or the agents' jobs, as a tab of this workspace: a window of its own in the
    same session, named in the tab strip (workspace.conf shows the strip while there is more than one tab). Picking it
    again goes to the tab that is open. q in htop, or Ctrl+C in the jobs list, closes the tab."""
    source = pane(target)
    name = {'usage': 'Resources', 'jobs': 'Agent jobs'}[what]
    existing = tmux('list-windows', '-t', source['session'], '-F', '#{window_id}' + SEP + '#{window_name}').stdout
    for row in existing.splitlines():
        identifier, found = row.split(SEP, 1)
        if found == name:
            tmux('select-window', '-t', identifier)
            return
    if what == 'jobs':
        tmux('new-window', '-t', source['session'] + ':', '-n', name, '-c', source['root'],
             'CLICOLOR_FORCE=1 watch --color -n 5 ' + shlex.quote(str(HOME / '.local/bin/agent-budget')))  # In the palette's colours.
        tmux('display-message', '-d', '5000', 'Agent jobs is a tab: click another tab above to go back; Ctrl+C closes it')
        return
    # htop's own q closes the whole tab, wherever the view is by then.
    identifier = tmux('new-window', '-P', '-F', '#{window_id}', '-t', source['session'] + ':', '-n', name,
                      '-c', source['root'], 'htop; tmux kill-window -t "$TMUX_PANE"').stdout.strip()
    monitor = 'watch -n 2 nvidia-smi' if shutil.which('nvidia-smi') else shlex.join(
        ['bash', '-c', "printf '%s\\n' 'NVIDIA telemetry is unavailable on this computer.' 'Press Enter to close this panel.'; read -r"])
    gpu = tmux('split-window', '-d', '-v', '-t', identifier, '-l', '45%',
               '-P', '-F', '#{pane_id}', monitor).stdout.strip()
    option(gpu, '@name', 'GPU')
    tmux('display-message', '-d', '5000', 'System usage is a tab: click another tab above to go back; q closes it')


def relay_view(target, directory, what, number=None):
    """A relay's log or conversation as a tab of this workspace, in the Workspace palette (the
    same colours in every terminal-like view; the text editor showed them plain). The tab follows what is added;
    picking it again goes to the open tab; Ctrl+C closes it."""
    source = pane(target)
    name = ('Relay log' if what == 'log' else 'Conversation') + (f' {number}' if number else '')
    existing = tmux('list-windows', '-t', source['session'], '-F', '#{window_id}' + SEP + '#{window_name}').stdout
    for row in existing.splitlines():
        identifier, found = row.split(SEP, 1)
        if found == name:
            tmux('select-window', '-t', identifier)
            return
    command = shlex.join([str(HOME / '.local/bin/agent-pair'), 'view', str(directory), what, '--follow'])
    identifier = tmux('new-window', '-P', '-F', '#{window_id}', '-t', source['session'] + ':', '-n', name,
                      '-c', source['root'], command).stdout.strip()
    tmux('set-option', '-w', '-t', identifier, 'history-limit', '50000', check=False)
    tmux('display-message', '-d', '5000', name + ' is a tab: click another tab above to go back; Ctrl+C closes it')


def layout(target, kind):
    source = pane(target)
    all_panes = panes(source['window'])
    if kind == 'one':
        if tmux('display-message', '-p', '-t', target, '#{window_zoomed_flag}').stdout.strip() != '1':
            tmux('resize-pane', '-Z', '-t', target)
    elif kind == 'two':
        agents = [p for p in all_panes if p['@name'] != 'Directory']
        if len(agents) < 2:
            new_agent_pane(target)
        tmux('resize-pane', '-Z', '-t', target) if tmux('display-message', '-p', '-t', target, '#{window_zoomed_flag}').stdout.strip() == '1' else None
        reset_layout(target)
    elif kind == 'logs':
        result = run(['zenity', '--file-selection', '--title=Choose a log file'], check=False)
        if result.returncode == 0:
            new_pane(target, 'Logs', ['tail', '-n', '100', '-F', '--', result.stdout.strip()], vertical=True, percent=30)
    elif kind == 'review':
        root = git_root(target)
        new_pane(target, 'Changes', ['git', '-C', root, '-c', 'core.pager=less -R --mouse --wheel-lines=1',
                                   'diff', 'HEAD'], vertical=True, percent=40)
        review(target)
    elif kind == 'reset':
        reset_layout(target)


def reset_layout(target):
    source = pane(target)
    tmux('select-layout', '-t', source['window'], 'even-horizontal')
    directory = next((p for p in panes(source['window']) if p['@name'] == 'Directory'), None)
    if directory:
        width = int(tmux('display-message', '-p', '-t', target, '#{window_width}').stdout.strip())
        tmux('resize-pane', '-t', directory['pane_id'], '-x', str(max(20, width * 24 // 100)))


def sidebar(folder, selected, target, instance):
    selected_path = Path(selected) if selected else None
    source = pane(target)
    choices = [('copy', 'Copy full path'), ('rename', 'Rename selected file or folder'),
               ('mkdir', 'New folder'), ('hidden', 'Show / hide hidden files'),
               ('send', 'Paste selected path into an agent'), ('preview', 'Preview selected file'),
               ('find', 'Find a file'), ('search', 'Search inside project files'),
               ('review', 'Review Git changes')]
    action = choose('Directory actions', choices)
    if not action:
        return
    if action == 'copy' and selected_path:
        run(['wl-copy'], input=str(selected_path))
    elif action == 'rename' and selected_path:
        name = dialog('entry', 'Rename', 'New name:', '--entry-text=' + selected_path.name)
        if name:
            if name in ('.', '..') or '/' in name or '\0' in name:
                raise ValueError('Enter a file name without a slash.')
            destination = selected_path.with_name(name)
            if destination.exists() or destination.is_symlink():
                raise ValueError('That name already exists.')
            selected_path.rename(destination)
    elif action == 'mkdir':
        name = dialog('entry', 'New folder', 'Folder name:')
        if name:
            if name in ('.', '..') or '/' in name or '\0' in name:
                raise ValueError('Enter a folder name without a slash.')
            (Path(folder) / name).mkdir()
    elif action == 'hidden':
        run([YA, 'emit-to', instance, 'hidden', 'toggle'])
    elif action == 'send' and selected_path:
        candidates = [p for p in panes(source['window']) if p['@name'] != 'Directory']
        recipient = choose('Paste path into which agent?', [(p['pane_id'], p['@name'] or p['pane_current_command']) for p in candidates])
        if recipient:
            buffer = 'workspace-' + uuid.uuid4().hex
            tmux('load-buffer', '-b', buffer, '-', input=shlex.quote(str(selected_path)))
            tmux('paste-buffer', '-p', '-d', '-b', buffer, '-t', recipient)
            tmux('select-pane', '-t', recipient)
    elif action == 'preview' and selected_path:
        preview(target, selected_path)
    elif action in ('find', 'search'):
        find_file(target, action == 'search')
    elif action == 'review':
        review(target)


def snapshot():
    """The save timer and a pair about to turn the PC off: every open workspace's record, now."""
    save_records()


def action(target, name):
    source = pane(target)
    if name == 'paste':
        # A named buffer avoids races with another pane's copy/paste operation.
        result = run(['wl-paste', '--no-newline'], check=False)
        if result.returncode == 0 and result.stdout:
            buffer = 'workspace-' + uuid.uuid4().hex
            tmux('load-buffer', '-b', buffer, '-', input=result.stdout)
            tmux('paste-buffer', '-p', '-d', '-b', buffer, '-t', target)
    elif name == 'copy-all':
        copy_everything(target)
    elif name in ('split-right', 'split-down'):
        new_agent_pane(target, vertical=name == 'split-down')
    elif name.endswith('-menu'):
        menus = {
            'agents-menu': [('pair', 'Pair two agents: orchestrator + coder…'),
                            ('claude-new', 'Start Claude'), ('codex-new', 'Start Codex'),
                            ('claude-resume', 'Choose a Claude conversation'), ('codex-resume', 'Choose a Codex conversation'),
                            ('claude-continue', 'Continue latest Claude conversation'), ('codex-continue', 'Continue latest Codex conversation')],
            'project-menu': [('find', 'Find a file'), ('search', 'Search inside project files'),
                             ('review', 'Review Git changes'), ('worktree', 'Create a separate working folder')],
            'view-menu': [('layouts', 'Choose layout / reset pane sizes'), ('directory', 'Show Directory'),
                          ('preview-close', 'Close preview panel'), ('output', 'Read agent output in Text Editor'),
                          ('search-output', 'Search agent output'), ('export-output', 'Save agent output'),
                          ('history', 'Search command history'), ('resources', 'CPU, RAM and GPU usage'),
                          ('agents-window', 'Return to agents')],
        }
        selected = choose(name.replace('-menu', '').title(), menus[name])
        if selected:
            action(target, selected)
    elif name == 'pair':
        run([HOME / '.local/bin/agent-pair', 'action', target], check=False)
    elif name.startswith(('claude-', 'codex-')):
        agent, mode = name.split('-', 1)
        start_agent(target, agent, mode)
    elif name == 'projects':
        selected = picker()
        if selected:
            env = {key: value for key, value in os.environ.items() if key not in ('TMUX', 'TMUX_PANE')}
            spawn(workspace_args(selected), env=env)
    elif name == 'close':
        close_session(source['session'])
    elif name == 'close-pane':
        tmux('kill-pane', '-t', target)  # The Directory's Close: at once, where yazi's own quit takes seconds.
    elif name == 'review':
        review(target)
    elif name in ('find', 'search'):
        find_file(target, name == 'search')
    elif name in ('output', 'search-output', 'export-output'):
        pane_output(target, {'output': 'view', 'search-output': 'search', 'export-output': 'export'}[name])
    elif name == 'resources':
        resources(target)
    elif name == 'agents-window':
        windows = records('list-windows', ['window_id', 'window_name'], '-t', source['session'])
        candidates = [w for w in windows if not tool_window(w['window_name'])]
        if candidates:
            tmux('select-window', '-t', candidates[0]['window_id'])
    elif name == 'layouts':
        selected = choose('Workspace layout', [('one', 'One agent — enlarge this pane'),
                                               ('two', 'Two agents'), ('logs', 'Agents + a log file'),
                                               ('review', 'Review mode'), ('reset', 'Reset pane sizes')])
        if selected:
            layout(target, selected)
    elif name == 'preview-close':
        existing = next((p for p in panes(source['window']) if p['@name'] == 'Preview'), None)
        if existing:
            tmux('kill-pane', '-t', existing['pane_id'])
    elif name == 'worktree':
        worktree(target)
    elif name == 'history':
        new_pane(target, 'History', [SELF, 'show-history', target])
    elif name == 'directory':
        existing = next((p for p in panes(source['window']) if p['@name'] == 'Directory'), None)
        if existing:
            tmux('select-pane', '-t', existing['pane_id'])
        else:
            identifier = tmux('split-window', '-hbf', '-l', '24%', '-t', target, '-P', '-F', '#{pane_id}',
                              '-c', source['root'], str(HOME / '.local/bin/work-files')).stdout.strip()
            option(identifier, '@name', 'Directory')


def shell_start(target):
    if os.environ.get('TMUX', '').split(',')[0] != tmux('display-message', '-p', '#{socket_path}', check=False).stdout.strip():
        return
    option(target, '@workspace_started', str(time.time()))
    set_status(target, 'Working')


def show_history(target):
    folder = pane(target)['cwd']
    env = dict(os.environ, PWD=folder, ATUIN_SESSION=uuid.uuid4().hex,
               ATUIN_SHELL_BASH='t', ATUIN_LOG='error')
    result = subprocess.run(['atuin', 'search', '-i', '--filter-mode', 'directory'],
                            stderr=subprocess.PIPE, text=True, env=env, cwd=folder)
    selected = result.stderr.strip().removeprefix('__atuin_accept__:')
    if result.returncode == 0 and selected:
        buffer = 'workspace-' + uuid.uuid4().hex
        tmux('load-buffer', '-b', buffer, '-', input=selected)
        tmux('paste-buffer', '-p', '-d', '-b', buffer, '-t', target)
        tmux('select-pane', '-t', target)


def shell_done(target, code):
    if os.environ.get('TMUX', '').split(',')[0] != tmux('display-message', '-p', '#{socket_path}', check=False).stdout.strip():
        return
    value = tmux('show-option', '-p', '-v', '-t', target, '@workspace_started', check=False).stdout.strip()
    elapsed = time.time() - float(value) if value else 0
    option(target, '@workspace_started', '')
    set_status(target, ('Error' if code else 'Finished') if elapsed >= 10 else 'Ready', attention=elapsed >= 10)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest='command', required=True)
    opening = sub.add_parser('open')
    opening.add_argument('folder', nargs='?')
    opening.add_argument('--pick', action='store_true')
    opening_mode = opening.add_mutually_exclusive_group()
    opening_mode.add_argument('--new', action='store_true')
    opening_mode.add_argument('--session')
    opening_mode.add_argument('--restore', metavar='KEY', help='Reopen a closed workspace')
    sub.add_parser('monitor')
    sub.add_parser('snapshot')
    sub.add_parser('hook')
    status = sub.add_parser('status-once')
    status.add_argument('--offline', action='store_true')
    acting = sub.add_parser('action')
    acting.add_argument('pane')
    acting.add_argument('name')
    runner = sub.add_parser('run-agent')
    runner.add_argument('agent', choices=('claude', 'codex'))
    runner.add_argument('mode', choices=('new', 'resume', 'continue'))
    runner.add_argument('--id', default='', help='The conversation to resume')
    runner.add_argument('--model', default='')
    runner.add_argument('--effort', default='')
    runner.add_argument('--keep-name', action='store_true')
    runner.add_argument('--quiet', action='store_true', help='No Codex update prompt (a reopened workspace)')
    bar = sub.add_parser('sidebar')
    for field in ('folder', 'selected', 'pane', 'instance'):
        bar.add_argument(field)
    renderer = sub.add_parser('render-preview')
    renderer.add_argument('path')
    starting = sub.add_parser('shell-start')
    starting.add_argument('pane')
    ending = sub.add_parser('shell-done')
    ending.add_argument('pane')
    ending.add_argument('code', type=int)
    history = sub.add_parser('show-history')
    history.add_argument('pane')
    for name in ('menu', 'menu-do'):  # The right-click menu (menu.py, 2026-12-09).
        menu_parser = sub.add_parser(name)
        menu_parser.add_argument('pane')
        menu_parser.add_argument('ctx', help='client,x,y of the right-click')
        menu_parser.add_argument('path', nargs='?', default='.')
    args = parser.parse_args()
    try:
        if args.command == 'open':
            open_workspace(args.folder, args.pick, args.new, args.session, args.restore)
        elif args.command == 'action':
            action(args.pane, args.name)
        elif args.command == 'run-agent':
            run_agent(args.agent, args.mode, args.id, args.model, args.effort, args.keep_name, args.quiet)
        elif args.command == 'sidebar':
            sidebar(args.folder, args.selected, args.pane, args.instance)
        elif args.command == 'render-preview':
            render_preview(args.path)
        elif args.command == 'shell-start':
            shell_start(args.pane)
        elif args.command == 'shell-done':
            shell_done(args.pane, args.code)
        elif args.command == 'show-history':
            show_history(args.pane)
        elif args.command in ('menu', 'menu-do'):
            sys.path.insert(0, str(Path(__file__).resolve().parent))
            import menu
            this = sys.modules[__name__]
            (menu.show if args.command == 'menu' else menu.do)(this, args.pane, args.ctx, args.path)
        elif args.command == 'status-once':
            api = None if args.offline else AppServer()
            try:
                monitor_once(api)
            finally:
                if api:
                    api.close()
        else:
            globals()[args.command]()
    except (ValueError, OSError, subprocess.SubprocessError) as exc:
        if args.command in ('hook', 'monitor', 'snapshot', 'shell-start', 'shell-done'):
            print(str(exc), file=sys.stderr)
        else:
            error(str(exc))
        return 1
    return 0


if __name__ == '__main__':
    sys.exit(main())
