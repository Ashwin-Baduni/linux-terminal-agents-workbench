"""Which process in a pane is its agent, and which agent runs a hook: read from /proc."""
from __future__ import annotations

import contextlib
import json
import os
from pathlib import Path
import re
import time

from .system import SEP, tmux


AGENTS = ('claude', 'codex')
# A pane's role in a relay of two agents (a pair) or four; 'top' is the lead of a four-agent relay started by the
# separate agent-chain before it was merged into agent-pair, read as 'orchestrator'.
PAIR_ROLES = ('orchestrator', 'coder', 'top', 'researcher', 'auditor')
# The relay rules whose folders the Workspace's hooks may write into: (shape, protocol), as agent-pair's dispatch keys
# them (wb_relay.dispatch.POLICIES; the Workspace cannot import the relay, and tests/workspace/test_foreign_agent.py
# keeps the two equal). A folder saved under other rules, by a newer agent-pair, gets nothing from these hooks. Version 4
# runs both shapes (a pair and four agents): a joined Claude in either reports its turns through these hooks.
KNOWN_RELAYS = {('pair', None), ('four', 2), ('four', 3), ('pair', 4), ('four', 4)}


def relay_rules(directory):
    """(shape, protocol) of a relay folder's saved config, read as agent-pair's dispatch reads it: no config.json is a
    pair, a four-agent config without a protocol ran version 2. None when the config cannot be read as an object,
    a link to a file that is gone included (as wb_relay.system.saved_config takes it)."""
    path = Path(directory, 'config.json')
    try:
        config = json.loads(path.read_text())
    except FileNotFoundError:
        try:
            path.lstat()   # The entry itself, never followed: a link whose target is gone is there, and unreadable.
        except FileNotFoundError:
            config = {}
        except OSError:
            return None
        else:
            return None
    except (OSError, ValueError):
        return None
    if not isinstance(config, dict):
        return None
    shape, protocol = config.get('shape') or 'pair', config.get('protocol')
    if shape == 'four' and protocol in (None, 0, ''):
        protocol = 2
    if isinstance(protocol, str) and protocol.isdigit():
        protocol = int(protocol)
    return shape, protocol


MODEL = re.compile(r'[\w.:\[\]-]{1,80}')
EFFORT_LEVELS = {'minimal', 'low', 'medium', 'high', 'xhigh', 'max', 'ultra'}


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
    if relay_rules(values[0]) not in KNOWN_RELAYS:
        return  # A folder under rules the Workspace does not know is left as it is.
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


def shell_idle(pid):
    try:
        children = Path(f'/proc/{pid}/task/{pid}/children').read_text().strip()
        return not children
    except OSError:
        return False
