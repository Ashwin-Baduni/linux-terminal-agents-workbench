"""Saved workspaces: the records of what each workspace holds, kept current while it is open, and the recent
folders."""
from __future__ import annotations

import contextlib
import fcntl
import json
import os
from pathlib import Path
import re
import time
import uuid

from .system import atomic_json, records, run, STATE, tmux
from .session_files import conversation_of, SESSION_ID
from .processes import agent_process, AGENTS, EFFORT_LEVELS, launch_options, MODEL
from .panes import number_workspaces, panes, sessions, tool_window, workspace_label
from .layout import layout_text, leaves, parse_layout, prune


# Workspaces closed with X (or by the PC going off) come back as they were: the Workspaces list shows the open ones
# and seven closed ones in all, pinned ones included and never fewer than three unpinned; older ones are forgotten
# (decision: workspaces-kept-and-pinned). It is a capacity: a record once forgotten does not come back.
RECENT = 7
RECENT_MIN = 3
PIN_KEY = re.compile(r'[A-Za-z0-9_-]{1,64}')   # a workspace key as the Workspace writes one (uuid4().hex)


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


# --- Saved workspaces ----------------------------------------------------------
# Each workspace (one tmux session) has a key that stays with it when it closes and opens again. Its record
# says what to bring back: each window's split and, pane by pane, what ran there: which agent on which
# conversation (and the pair it belonged to), Directory, a viewer, or a shell in its folder. The monitor keeps
# the records current every few seconds, so closing the window with X, or the PC going off, loses nothing.

PAIR_ORDER = ('orchestrator', 'coder')  # A pair's members when its config names no 'order' (every pair before 2026-12-09).
VIEWERS = {'Preview', 'Logs', 'Changes'}  # Read-only panes whose command runs again; History is not reopened.
# A pane being built for a reopened workspace waits on this until it gets its own command.
PLACEHOLDER = 'sleep infinity'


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


# --- Pins (decision: workspaces-kept-and-pinned) -------------------------------------------------------------------
# A pinned workspace is never forgotten for age. The pins live in a file of their own beside saved.lock, never inside a
# record: the monitor rewrites an open workspace's record from its own cache, which would drop a mark kept there.

def pins_path():
    return STATE / 'pinned.json'


def read_pins():
    """(the pinned keys, ''), an empty set when there is no file yet; (None, why) when the file cannot be read or is
    not a list of keys. Unknown is never read as none: nothing is forgotten while the pins are unknown."""
    try:
        data = json.loads(pins_path().read_bytes())
    except FileNotFoundError:
        return set(), ''
    except OSError:
        return None, 'the file of pinned workspaces cannot be read'
    except ValueError:
        return None, 'the file of pinned workspaces is damaged'
    if not isinstance(data, list) or not all(isinstance(key, str) and PIN_KEY.fullmatch(key) for key in data):
        return None, 'the file of pinned workspaces is damaged'
    return set(data), ''


def write_pins(keys):
    atomic_json(pins_path(), sorted(keys))


def ranked_closed(records_now, live_keys):
    """Every closed record outside the open workspaces, most recently closed first; equal times by key, so the same
    records always come out in the same order."""
    return sorted((r for r in records_now if r['key'] not in live_keys and r.get('closed')),
                  key=lambda r: (-r['closed'], r['key']))


def kept_closed(records_now, live_keys, pins):
    """The closed records kept, in rank order: every pinned one, and the max(RECENT_MIN, RECENT - P) most recently closed
    unpinned ones, P being the closed pinned ones. With the pins unknown (None), every one. The one rule for the
    deletion, the Workspaces list and the question before an unpin; a folder that is offline still counts here, and the
    list hides it only after."""
    ranked = ranked_closed(records_now, live_keys)
    if pins is None:
        return ranked
    pinned = [r for r in ranked if r['key'] in pins]
    others = [r for r in ranked if r['key'] not in pins]
    kept = {r['key'] for r in pinned} | {r['key'] for r in others[:max(RECENT_MIN, RECENT - len(pinned))]}
    return [r for r in ranked if r['key'] in kept]


def forgotten_by_unpin(records_now, live_keys, pins, key):
    """The closed records unpinning key would forget at once, newest first: kept now, not kept after."""
    before = {r['key'] for r in kept_closed(records_now, live_keys, pins)}
    after = {r['key'] for r in kept_closed(records_now, live_keys, pins - {key})}
    return [r for r in ranked_closed(records_now, live_keys) if r['key'] in before - after]


def change_pin(key, wanted, agreed=None):
    """Pin (wanted True) or unpin (False) one workspace, read again and written under saved.lock. Returns (outcome,
    records): 'done'; 'same' (already so); 'gone' (no saved record under that key: an open workspace still being saved,
    or one forgotten meanwhile); 'unknown' (the pins cannot be read; nothing is written); 'ask' with the records the
    unpin would forget, when they differ from agreed (the records the person already said yes to, by key). No lock
    is held while the caller asks. After an agreed unpin, what it forgets goes in the same locked snapshot."""
    folder = saved_folder()
    folder.mkdir(parents=True, exist_ok=True)
    with (STATE / 'saved.lock').open('a') as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        pins, _ = read_pins()
        if pins is None:
            return 'unknown', []
        if not PIN_KEY.fullmatch(key) or read_record(folder / (key + '.json')) is None:
            return 'gone', []
        if (key in pins) == wanted:
            return 'same', []
        if wanted:
            write_pins(pins | {key})
            return 'done', []
        live = {s['@workspace_key'] for s in sessions() if s['@workspace_key']}
        records_now = saved_workspaces()
        victims = forgotten_by_unpin(records_now, live, pins, key)
        if victims and [r['key'] for r in victims] != list(agreed or []):
            return 'ask', victims          # asked for the first time, or what would go changed while it was asked
        write_pins(pins - {key})
        for record in victims:
            (folder / (record['key'] + '.json')).unlink(missing_ok=True)
            _written.pop(record['key'], None)
        return 'done', victims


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
        pins, _ = read_pins()
        if pins is None:
            return      # The pins are unknown: forget nothing until they can be read again.
        kept = {r['key'] for r in kept_closed(records_now, alive, pins)}
        for record in ranked_closed(records_now, alive):
            if record['key'] not in kept:
                (folder / (record['key'] + '.json')).unlink(missing_ok=True)
                _written.pop(record['key'], None)


def snapshot():
    """The save timer and a pair about to turn the PC off: every open workspace's record, now."""
    save_records()
