"""The relay's ways out to the machine: its folders, processes, tmux, notifications, files and the Workspace's own
module. Tests replace these to keep the relay off the desktop.

A function a test replaces (a seam) is defined once, here or in another module of the package; every other module
binds it with Late(owner, 'name'), which looks the name up in its owner at each call. So a test that replaces
owner.name replaces it for every caller, as when the relay was one file. The clock (time) and print are seams too:
tests stop the one and silence the other."""
from __future__ import annotations

import builtins
import contextlib
import hashlib
import json
import os
from pathlib import Path
import re
import shlex
import shutil
import subprocess
import tempfile
import time


class Late:
    """Another module's seam (see the module notes): looked up there at each call or attribute read."""
    __slots__ = ('_owner', '_name')

    def __init__(self, owner, name):
        self._owner, self._name = owner, name

    def __call__(self, *args, **kwargs):
        return getattr(self._owner, self._name)(*args, **kwargs)

    def __getattr__(self, attribute):
        return getattr(getattr(self._owner, self._name), attribute)

    def __repr__(self):
        return f'Late({self._owner.__name__}.{self._name})'


print = builtins.print  # A seam: tests silence the relay strip's lines (relay.log keeps them).


HOME = Path.home()
# Codex remembers hook approval per command string, so the hook command never varies.
BIN = Path(os.environ.get('AGENT_PAIR_BIN', HOME / '.local/bin/agent-pair'))
HOOK = shlex.join([str(BIN), 'hook'])
STATE = Path(os.environ.get('AGENT_PAIR_STATE', HOME / '.local/state/agent-pair'))
SOCKET = os.environ.get('WORKSPACE_TMUX_SOCKET', 'workspace')
CONFIG = HOME / '.config/tmux/workspace.conf'
SEP = '\x1f'


# --- small helpers in the style of workspace-control -------------------------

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


def option(target, name, value):
    tmux('set-option', '-p', '-t', target, name, str(value), check=False)


def atomic_json(path, data):
    path.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile(mode='w', dir=path.parent, prefix='.', delete=False) as file:
        json.dump(data, file, ensure_ascii=False, indent=2)
        temp = Path(file.name)
    temp.replace(path)


def read_json(path, default=None):
    try:
        return json.loads(Path(path).read_text())
    except (OSError, ValueError):
        return default


def saved_config(directory):
    """A relay folder's config.json as the rules are chosen from it: {} when there is none (a pair's, as dispatch reads
    it), None when one exists but cannot be read as a JSON object (no permission, damaged, a list, a link to a file
    that is gone): then the rules are unknown and nothing may act on the folder. read_json's default would take such a
    config for a missing one."""
    path = Path(directory) / 'config.json'
    try:
        config = json.loads(path.read_text())
    except FileNotFoundError:
        try:
            path.lstat()   # The entry itself, never followed: a link whose target is gone is there, and unreadable.
        except FileNotFoundError:
            return {}
        except OSError:
            pass
        return None
    except (OSError, ValueError):
        return None
    return config if isinstance(config, dict) else None


def process_table():
    """pid -> (parent pid, start time, processor ticks so far) for this user's processes."""
    table, me = {}, os.getuid()
    for name in os.listdir('/proc'):
        if not name.isdigit():
            continue
        try:
            if os.stat(f'/proc/{name}').st_uid != me:
                continue
            with open(f'/proc/{name}/stat') as file:
                raw = file.read()
        except OSError:
            continue
        rest = raw[raw.rfind(')') + 2:].split()
        try:
            table[int(name)] = (int(rest[1]), int(rest[19]), int(rest[11]) + int(rest[12]))
        except (IndexError, ValueError):
            continue
    return table


def clean(text):
    """Keep newlines and tabs; drop escape and other control bytes a terminal would act on."""
    return re.sub(r'[\x00-\x08\x0b-\x1f\x7f]', '', str(text))


def banner_process(command, errors=None):
    """The banner sender (runtime/banner.py), in a session of its own: closing the relay's window ends the relay, and
    the end of the sender's input then makes it withdraw its banner before it ends. errors: the file its error output
    is added to (the relay's log), so that a sender that dies leaves its reason."""
    stream = None
    if errors is not None:
        try:
            stream = open(errors, 'ab')
        except OSError:
            pass
    try:
        return subprocess.Popen([str(arg) for arg in command], stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                                stderr=stream or subprocess.DEVNULL, start_new_session=True)
    finally:
        if stream:
            stream.close()


def idle_process(command):
    """One reading of the desktop's idle time (runtime/box.py): its output is read when it has ended."""
    return subprocess.Popen([str(arg) for arg in command], stdin=subprocess.DEVNULL, stdout=subprocess.PIPE,
                            stderr=subprocess.DEVNULL, start_new_session=True)


def unmarked(text):
    """Text for the strip or a notice without the bold marks agents write (wb_menu/marks.py, from the library
    generation the launcher put on sys.path; decision: notes-without-marks). Files keep what was written."""
    from wb_menu import marks
    return marks.unbold(text)


def notify(title, body=''):
    spawn(['notify-send', '-a', 'Agent relay', '-i', 'utilities-terminal', '-t', '10000', title, unmarked(body)])


def binary(agent):
    found = os.environ.get('AGENT_PAIR_' + agent.upper() + '_BIN') or shutil.which(agent)
    if not found:
        raise ValueError('Install ' + agent + ' and sign in first.')
    return found


def write_event(directory, role, data):
    events = Path(directory) / 'events'
    events.mkdir(parents=True, exist_ok=True)
    data = {**data, 'role': role, 'time': time.time()}
    with tempfile.NamedTemporaryFile(mode='w', dir=events, prefix='.', delete=False) as file:
        json.dump(data, file, ensure_ascii=False)
        temp = Path(file.name)
    temp.replace(events / f'{time.time_ns()}-{role}.json')


def heartbeat(directory, role):
    """A tool call: the agent is working even when its screen looks still."""
    (Path(directory) / f'heartbeat-{role}').touch()


DATE_LINES = {'log': re.compile(r'^── (\d{4}-\d\d-\d\d) ──$', re.M), 'talk': re.compile(r'^## (\d{4}-\d\d-\d\d)$', re.M)}
DATE_TAIL = 1 << 20   # how far back a file is read for its last date line
_days = {}            # path -> (its last date, its size then): read again when another writer changed the file


def date_line(path, kind, moment):
    """The date line to write before an entry at moment (a struct_time) into path, or '' (decision:
    relay-comes-back-v4-0-9): one for a relay's first entry and whenever the day changed since the file's last date line.
    Entries already in a file without dates keep none; none is invented for them. kind: 'log' (relay.log, relay.ansi and
    the strip) or 'talk' (conversation.md)."""
    path, day = Path(path), time.strftime('%Y-%m-%d', moment)
    try:
        size = path.stat().st_size
    except OSError:
        size = 0
    last, known = _days.get(str(path), (None, -1))
    if known != size:
        last = None
        if size:
            with path.open('rb') as file:
                file.seek(max(0, size - DATE_TAIL))
                found = DATE_LINES[kind].findall(file.read().decode('utf-8', 'replace'))
            last = found[-1] if found else None
    _days[str(path)] = (day, size)
    if last == day:
        return ''
    return f'── {day} ──' if kind == 'log' else f'## {day}'


def dated(path, kind, moment, text):
    """Append text to path, after its date line when one is due (date_line); the size is remembered after the write."""
    line = date_line(path, kind, moment)
    with Path(path).open('a') as file:
        file.write((line + '\n\n' if line and kind == 'talk' else line + '\n' if line else '') + text)
    _days[str(path)] = (time.strftime('%Y-%m-%d', moment), Path(path).stat().st_size)
    return line


def conversation(directory, heading, text):
    moment = time.localtime(time.time())
    dated(Path(directory) / 'conversation.md', 'talk', moment,
          '### ' + time.strftime('%H:%M:%S', moment) + ' · ' + heading + '\n\n' + text.strip() + '\n\n')


def memory_available():
    try:
        for line in Path('/proc/meminfo').read_text().splitlines():
            if line.startswith('MemAvailable:'):
                return int(line.split()[1]) * 1024
    except (OSError, ValueError, IndexError):
        pass
    return None


WORKSPACE = None


def workspace():
    """The Workspace's seven public names (wb_workspace.api: pane names, agent processes, the Codex server client and
    session files), imported once from the library generation the launcher put on sys.path. Never the installed
    workspace.py by path: that entry resolves lib/current again, so after an install a running relay would mix two
    generations (review finding 7)."""
    global WORKSPACE
    if WORKSPACE is None:
        from wb_workspace import api
        WORKSPACE = api
    return WORKSPACE


def codex_server():
    """The workspace controller's read-only client for Codex's shared app server."""
    return workspace().AppServer()


class AgentGone(Exception):
    pass


class NotTyped(Exception):
    """The guard wrote nothing to the pane (decision: the-relay-does-not-type-over-a-draft): the message stays queued."""

    def __init__(self, reason, unsupported=False):
        super().__init__(reason)
        self.reason, self.unsupported = reason, unsupported


class Held(Exception):
    """The guard may have pasted into the pane and did not press Enter: never pasted again; the person checks."""

    def __init__(self, outcome):
        super().__init__(outcome.reason)
        self.reason, self.outcome = outcome.reason, outcome


def screen_print(pane):
    """The agent's screen without its ticking timers and spinner glyphs, to tell a frozen turn from a working one."""
    lines = [line for line in tmux('capture-pane', '-p', '-t', pane, check=False).stdout.splitlines() if line.strip()]
    text = re.sub(r'[\d⠀-⣿✻✢✳✶✽✺·•*]+', '', '\n'.join(lines[-40:]))
    return hashlib.sha256(' '.join(text.split()).encode()).hexdigest()


# While a turn runs, Claude shows a spinner line such as "✢ Scampering… (27m 59s · ↓ 77k tokens)" and Codex
# "• Working (3s • esc to interrupt)"; both footers say "esc to interrupt" (OpenCode's says "esc interrupt"), which a narrow pane may cut short.
BUSY_SCREEN = re.compile(r'esc (to )?(interrupt|…)|…\s*\(\d+[hms]|\bWorking \(\d+[hms]')


def screen_busy(pane):
    lines = [line for line in tmux('capture-pane', '-p', '-t', pane, check=False).stdout.splitlines() if line.strip()]
    return bool(BUSY_SCREEN.search('\n'.join(lines[-14:])))


def screen_error(pane):
    """The error a Codex turn stopped on, read off its screen; '' when there is none. Codex reports no
    failed turn to its hooks: it shows the error as a "■" line, as it does an interrupted turn."""
    lines = [line.strip() for line in tmux('capture-pane', '-p', '-J', '-t', pane, check=False).stdout.splitlines()]
    for line in reversed([line for line in lines if line][-15:]):
        if line.startswith('■ '):  # Only the latest one counts: an older error may still be on screen.
            return '' if line.startswith('■ Conversation interrupted') else line[2:].strip()
    return ''


SKIP_DIRS = {'.git', 'node_modules', '__pycache__', '.venv', 'venv', '.cache', 'dist', 'build'}


def folder_state(folder):
    """A fingerprint of the project's files, to notice rounds that change nothing."""
    digest = hashlib.sha256()
    status = run(['git', '-C', folder, 'status', '--porcelain=v1', '-uall', '-z'], check=False)
    if status.returncode == 0:
        digest.update(status.stdout.encode())
        digest.update(run(['git', '-C', folder, 'diff', 'HEAD', '--no-ext-diff'], check=False).stdout.encode())
        for entry in status.stdout.split('\0'):
            if entry.startswith('?? '):
                with contextlib.suppress(OSError):
                    info = Path(folder, entry[3:]).stat()
                    digest.update(f'{entry}{info.st_mtime_ns}{info.st_size}'.encode())
        return digest.hexdigest()
    count = 0
    for root, folders, files in os.walk(folder):
        folders[:] = sorted(f for f in folders if f not in SKIP_DIRS)
        for name in sorted(files):
            count += 1
            if count > 20000:
                return digest.hexdigest()
            with contextlib.suppress(OSError):
                info = os.stat(os.path.join(root, name))
                digest.update(f'{root}/{name}{info.st_mtime_ns}{info.st_size}'.encode())
    return digest.hexdigest()
