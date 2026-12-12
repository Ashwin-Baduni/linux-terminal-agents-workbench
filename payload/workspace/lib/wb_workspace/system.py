"""The process and socket context every part shares: home folders, the tmux server, commands, atomic writes.

SOCKET names the tmux server tmux() talks to; server() points it elsewhere for a while, so other modules read it
here at call time (system.SOCKET), never from a copy of their own."""
from __future__ import annotations

import contextlib
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import tempfile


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
LISTBOX = Path(os.environ.get('WORKSPACE_LISTBOX', HOME / '.local/share/workspace/listbox.py'))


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


def atomic_json(path, data):
    path.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile(mode='w', dir=path.parent, delete=False) as file:
        json.dump(data, file, ensure_ascii=False, indent=2)
        temp = Path(file.name)
    os.chmod(temp, 0o600)
    temp.replace(path)


def records(command, fields, *args):
    result = tmux(command, *args, '-F', SEP.join('#{' + f + '}' for f in fields), check=False)
    if result.returncode:
        return []
    return [dict(zip(fields, line.split(SEP))) for line in result.stdout.splitlines()]


def option(target, name, value):
    tmux('set-option', '-p', '-t', target, name, str(value), check=False)


def home_path(path):
    home = str(HOME)
    return '~' + path[len(home):] if path == home or path.startswith(home + '/') else path
