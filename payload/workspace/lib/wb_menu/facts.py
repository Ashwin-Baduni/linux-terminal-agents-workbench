"""What the menu reads about panes, relays and the folder before it offers anything. Part of the right-click menu;
menu.py beside the Workspace loads it (decision: the-menu-in-parts)."""
import contextlib
import json
import os
import subprocess
import time
from pathlib import Path

from . import system as _system
from .system import DIRECTIONS, FIELDS, PAIR_STATE, SHELLS, VIEWERS
from .rows import SHAPES, relay_label


# --- facts about the click -------------------------------------------------------------------------------------------
def read_json(path, default=None):
    try:
        return json.loads(Path(path).read_text())
    except (OSError, ValueError):
        return default


def detect_agent(ws, info):
    command = info.get('pane_current_command', '')
    if command in ('claude', 'codex'):
        return command
    if command in SHELLS or not info.get('pane_pid'):
        return ''
    todo, visited = [info['pane_pid']], 0
    while todo and visited < 60:
        pid, visited = todo.pop(), visited + 1
        try:
            name = Path(os.fsdecode(Path('/proc', pid, 'cmdline').read_bytes().split(b'\0')[0])).name
            if name in ('claude', 'codex'):
                return name
            for task in Path('/proc', pid, 'task').iterdir():
                todo += (task / 'children').read_text().split()
        except OSError:
            continue
    return ws.private_agent(info['pane_pid']) or ''


def relay_facts(directory):
    """The clicked pane's relay, read from its folder (the pane's @pair_dir): its shape from config 'shape' ('pair'
    when missing), its status as the shared contract has it. A folder under chains/ is a four-agent relay started by
    agent-chain before the merge (legacy: its controls stay agent-chain's); its status is translated here."""
    directory = Path(directory)
    config = read_json(directory / 'config.json', {}) or {}
    status = dict(read_json(directory / 'status.json', {}) or {})
    legacy = directory.parent.name == 'chains'
    shape = 'four' if legacy else config.get('shape') or 'pair'
    joined = config.get('joined')
    if legacy:
        joined = True  # agent-chain only joined four running agents.
        if status.get('paused') and status.get('mode', 'running') == 'running':
            status['mode'] = 'paused'
    count = status.get('notes') if isinstance(status.get('notes'), int) and not isinstance(status.get('notes'), bool) \
        else 0
    if not count and (directory / 'notes.md').exists():
        try:
            count = sum(1 for line in (directory / 'notes.md').read_text().splitlines() if line.startswith('- '))
        except OSError:
            count = 0
    notes = count or bool(status.get('notes')) or (directory / 'notes.md').exists()
    record = read_json(directory / 'questions.json', {}) or {}   # revision 4's record (wb_relay runtime/record.py)
    asked = record.get('questions') if isinstance(record, dict) and isinstance(record.get('questions'), list) else []
    return {'notes_count': count, 'dir': str(directory), 'shape': shape, 'legacy': legacy, 'status': status, 'config': config,
            'joined': joined, 'number': config.get('number'), 'position': config.get('relay_position', 'bottom'),
            'notes': notes, 'record': [q for q in asked if isinstance(q, dict)], 'record_count': len(asked)}


def record_link(me):
    """A stopped relay's strip: its read-only link to the relay's folder (@relay_record, set when a revision 4 relay
    stops; decision: rules-revision-4), trusted only when that folder names this very pane as its strip. The relay it
    gives reads only (record_only): stopped whatever its status says, never answered, paused or revived."""
    folder = me.get('@relay_record') or ''
    if not folder or me.get('@pair_dir'):
        return None
    config = read_json(Path(folder) / 'config.json', {}) or {}
    if not isinstance(config, dict) or config.get('relay_pane') != me['pane_id']:
        return None
    relay = relay_facts(folder)
    relay['status'] = {**relay['status'], 'mode': 'stopped', 'question': None, 'questions': [], 'resumable': False,
                       'retry': []}
    relay['record_only'] = True
    return relay


def place_of(record):
    """(window number, left, top) of a pane, or None when tmux did not say."""
    try:
        return int(record['window_index']), int(record['pane_left']), int(record['pane_top'])
    except (KeyError, ValueError):
        return None


def gather(ws, pane_id, models=True):
    rows =ws.records('list-panes', FIELDS, '-s', '-t', pane_id)
    me = next((r for r in rows if r['pane_id'] == pane_id), None)
    if me is None:
        raise ValueError('This pane has closed.')
    window = [r for r in rows if r['window_id'] == me['window_id']]
    for r in rows:
        r['agent'] = detect_agent(ws, r) if r['@name'] not in VIEWERS and not r['@relay_title'] else ''
    name = me['@name'] or me['pane_current_command']
    if me['@relay_title'] or (me['@pair_dir'] and me['@name'] == 'Relay'):
        kind = 'relay'
    elif me['@name'] == 'Directory':
        kind = 'directory'
    elif me['@name'] in VIEWERS:
        kind = 'viewer'
    elif me['agent']:
        kind = 'agent'
    else:
        kind = 'shell'
    busy_words = ('Working', 'Starting', 'Active')
    all_agents = [{'pane': r['pane_id'], 'name': r['@name'] or r['pane_id'], 'agent': r['agent'],
                   'window': r['window_id'], 'window_name': r['window_name'], 'in_relay': bool(r['@pair_dir']),
                   'at': place_of(r), 'busy': r['@workspace_status'].startswith(busy_words)} for r in rows if r['agent']]
    # Free for pairing: agents in this window that are in no relay.
    free = [a for a in all_agents if a['window'] == me['window_id'] and not a['in_relay']]
    special = lambda r: r['@name'] in ('Directory', 'Relay') or r['@relay_title']  # noqa: E731
    windows, seen = [], set()
    for r in rows:
        if r['window_id'] not in seen:
            seen.add(r['window_id'])
            count = sum(1 for p in rows if p['window_id'] == r['window_id'] and p['agent'])
            windows.append({'id': r['window_id'], 'label': f'{r["window_index"]} · {r["window_name"] or "window"}'
                            + (f' · {count} agent{"s" if count != 1 else ""}' if count else '')})
    plan = read_json(PAIR_STATE / 'shutdown.json', {}) or {}
    boot = boot_time()
    on = bool(plan.get('on')) and (plan.get('since') or 0) >= boot
    relay = relay_facts(me['@pair_dir']) if me['@pair_dir'] else record_link(me)
    if relay and not relay['number']:
        relay['number'] = me['@relay_no'] or ''
    if relay:
        relay['workspace'] = workspace_label(ws, relay)
    facts = {'pane': pane_id, 'name': name, 'kind': kind, 'agent': me['agent'], 'command': me['pane_current_command'],
             'busy': me['@workspace_status'].startswith(busy_words), 'cwd': me['pane_current_path'],
             'root': me['session_path'], 'window': me['window_id'], 'session': me['session_id'],
             'zoomed': me['window_zoomed_flag'] == '1', 'window_panes': len(window),
             'work_panes': sum(1 for r in window if not special(r)), 'free': free, 'all_agents': all_agents,
             'windows': windows, 'relay': relay, 'power': {'on': on, 'due': plan.get('due') if on else None},
             'directory_open': any(r['@name'] == 'Directory' for r in window),
             'neighbours': neighbours(me, [r for r in window if not special(r)]),
             'git': git_root(me['pane_current_path']) is not None, 'me': me}
    facts['open'] = open_label(ws, me) if kind in ('agent', 'shell', 'viewer', 'directory') else ''
    if models:
        try:
            facts['models'] = model_lists()
        except ValueError as problem:
            # Said in the step (dialogs()); empty lists, never a list of the menu's own that looks like the relay's.
            facts['models'] = {'claude': [], 'codex': [], 'error': str(problem)}
    return facts


def boot_time():
    try:
        for line in Path('/proc/stat').read_text().splitlines():
            if line.startswith('btime '):
                return float(line.split()[1])
    except OSError:
        pass
    return 0.0


def git_root(folder):
    path = Path(folder or '/')
    for candidate in (path, *path.parents):
        if (candidate / '.git').exists():
            return candidate
    return None


def neighbours(me, others):
    """Which sides of the pane have another working pane (Move pane swaps with it)."""
    left, top = int(me['pane_left']), int(me['pane_top'])
    right, bottom = left + int(me['pane_width']), top + int(me['pane_height'])
    found = {d: None for d in DIRECTIONS}
    for o in others:
        if o['pane_id'] == me['pane_id']:
            continue
        ol, ot = int(o['pane_left']), int(o['pane_top'])
        orr, ob = ol + int(o['pane_width']), ot + int(o['pane_height'])
        across = min(bottom, ob) - max(top, ot)  # Rows shared (left/right neighbours).
        along = min(right, orr) - max(left, ol)   # Columns shared (up/down neighbours).
        if orr + 1 == left and across > 0:
            found['left'] = found['left'] or o['pane_id']
        elif ol == right + 1 and across > 0:
            found['right'] = found['right'] or o['pane_id']
        elif ob + 1 == top and along > 0:
            found['up'] = found['up'] or o['pane_id']
        elif ot == bottom + 1 and along > 0:
            found['down'] = found['down'] or o['pane_id']
    return found


def open_label(ws, me):
    """The Open row's file: the target worked out once when the menu opened (ws.read_target, stored on the pane), so
    the row names exactly what bin/open-path opens, a path the pane wrapped onto several lines included. With its folder
    where the screen did not show one (a bare name, or a name looked up); how many, where several files answer."""
    clicked = (me.get('@clicked') or '').strip()
    if not clicked:
        return ''
    try:
        choices, looked = ws.read_target(me['pane_id'])
    except (OSError, ValueError):
        return ''
    choices = [choice for choice in choices if choice[0].exists()]
    if not choices:
        return ''
    path = choices[0][0]
    name = path.name or str(path)
    if len(choices) == 1 and (looked or '/' not in clicked) and path.parent.name:
        name = path.parent.name + '/' + name
    name = name if len(name) <= 30 else name[:14] + '…' + name[-15:]
    return name if len(choices) == 1 else f'{name} · {len(choices)} files'


def model_lists():
    """The relay's model choices, from its own command: `agent-pair models --json` prints {"claude": [...],
    "codex": [...]}. Raises ValueError saying why when it cannot run or gives something else; there is no list of
    the menu's own to fall back on, since a plausible one would hide that the relay could not be read."""
    command = [str(_system.PAIR_BIN), 'models', '--json']
    try:
        done = subprocess.run(command, capture_output=True, text=True, stdin=subprocess.DEVNULL, timeout=15)
    except (OSError, subprocess.SubprocessError) as problem:
        raise ValueError(f'Model lists unavailable: {_system.PAIR_BIN.name} could not run ({problem})') from None
    said = (done.stderr or done.stdout).strip().splitlines()
    if done.returncode:
        raise ValueError(f'Model lists unavailable: {_system.PAIR_BIN.name} models --json failed'
                         + (f': {said[-1]}' if said else f' (exit {done.returncode})'))
    try:
        found = json.loads(done.stdout)
        lists = {agent: found[agent] for agent in ('claude', 'codex')}
    except (ValueError, KeyError, TypeError):
        lists = None
    if lists is None or not all(isinstance(value, list) for value in lists.values()):
        raise ValueError(f'Model lists unavailable: {_system.PAIR_BIN.name} models --json printed something that is not a model list')
    return lists


def still_holds(path, facts):
    """A pairing path, as far as its choices still hold: an agent that has gone, or joined a relay, takes the walk back
    to the first step whose choice it was."""
    parts = path.split('/')
    if len(parts) < 3 or parts[0] != 'pairing' or parts[1] not in SHAPES:
        return path
    free = {a['pane'] for a in facts['free']}
    for index, token in enumerate(parts[2:], 2):
        if token.startswith('%') and token not in free:
            return '/'.join(parts[:index])
    return path


def relay_log(directory, words):
    folder = Path(str(directory or ''))
    if not (directory and (folder / 'relay.log').is_file()):
        return
    with contextlib.suppress(OSError), open(folder / 'relay.log', 'a') as log:
        log.write(f"{time.strftime('%H:%M:%S')}  {words}.\n")


def relay_writes(directory):
    """Whether the relay wrote its status lately, as a running one does several times a second."""
    with contextlib.suppress(OSError):
        return time.time() - (Path(directory) / 'status.json').stat().st_mtime <= 10
    return False


def workspace_label(ws, relay):
    """The workspace a relay is in ('Workspace 3'), from its pane; '' when that cannot be read."""
    config = relay.get('config') or {}
    pane = config.get('relay_pane') or next(iter((config.get('panes') or {}).values()), None)
    label = ''
    tmux = getattr(ws, 'tmux', None)
    if tmux and pane:
        with contextlib.suppress(ValueError, OSError, subprocess.SubprocessError):
            label = str(tmux('display-message', '-p', '-t', pane, '#{@workspace_label}', check=False).stdout).strip()
    return label


def place_label(ws, relay):
    """Which relay of which workspace, the workspace first: 'Workspace 3 · Relay 2'; the relay alone when its workspace
    cannot be read."""
    label = workspace_label(ws, relay)
    return (label + ' · ' if label else '') + relay_label(relay)
