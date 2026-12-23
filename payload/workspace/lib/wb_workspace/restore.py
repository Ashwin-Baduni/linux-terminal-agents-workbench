"""Opening a workspace: the Workspaces list, a new one in a folder, or a closed one brought back as it was, its
agents on their conversations and its relays paused."""
from __future__ import annotations

import contextlib
import fcntl
import hashlib
import json
import os
from pathlib import Path
import re
import shlex
import sys
import time
import uuid

from . import system
from .system import atomic_json, CONFIG, HOME, home_path, option, run, SELF, SEP, spawn, STATE, tmux
from .session_files import claude_transcript, codex_session
from .processes import AGENTS
from .panes import free_label, label_number, new_pane, panes, sessions, workspace_label
from .dialogs import (
    active_label, ask, BACK, choose, Coloured, grey, info, last_used, markup, pick_folder, PIN_OR_UNPIN)
from .layout import layout_text, parse_layout
from .storage import (
    _written, catalog, change_pin, kept_closed, legacy_relay, PAIR_ORDER, PLACEHOLDER, read_pins, read_record,
    relay_members, remember, save_records, saved_folder, saved_workspaces)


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
    or, when it cannot come back whole, as plain chats, named with the reason in one message box."""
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
        session, lost = None, []
        try:
            session = build(record, name, folder, lost)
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
    tell_relay_not_back(lost)   # every chat is up, and the lock is free
    return session


def build(record, name, folder, lost=None):
    """The panes of a saved workspace, with their layouts, then each one's command. lost takes (relay folder, why) for
    each relay that could not come back."""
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
        if lost is not None:
            lost.append((directory, problem))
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
    said = [line.strip() for line in (result.stderr or result.stdout or '').splitlines() if line.strip()]
    if any(line.startswith('Traceback') for line in said):
        said = said[-1:]
    why = ' '.join(said).removeprefix('agent-pair: ') or f'it ended with status {result.returncode}'
    return 'agent-pair could not bring it back: ' + why


def relay_not_back(directory, problem):
    """One relay that came back as plain chats: its number, its members and why."""
    config = {}
    with contextlib.suppress(OSError, ValueError):
        config = json.loads((Path(directory) / 'config.json').read_text())
    config = config if isinstance(config, dict) else {}
    name = f'Relay {config["number"]}' if config.get('number') else 'A relay'
    roles = list(relay_members(config)) if config else []
    who = ', '.join(role.title() for role in roles) if roles else 'Its agents'
    return f'{name} came back as plain chats: {who} are back on their conversations, not paired. Why: {problem}'


def tell_relay_not_back(lost):
    """One message box for all of them, so a relay that came back as plain chats is never a surprise. Started apart:
    opening the workspace does not wait for its button."""
    if not lost:
        return
    said = '\n\n'.join(relay_not_back(directory, problem) for directory, problem in lost)
    spawn([SELF, 'tell', said + '\n\nPair them again from Pairing agents.'])


# No box shows HINT any more; the name stays for the Workspace's entry file, which imports it.
HINT = ('Open brings a workspace back as you left it: the same panes, agents and conversations. '
        'Closing its window saves it. A starred workspace is pinned: it stays until you unpin it.')
PINS_UNKNOWN = 'Pinning is off for now: {why}, so every saved workspace is shown and none is forgotten.'
STILL_SAVING = 'This workspace is still being saved. Try again in a moment.'


def workspace_list():
    """The Workspaces list: (rows, selections, pin). Open workspaces first, then the closed ones the counting rule keeps
    (kept_closed: every pinned one, and the most recent others), ranked first and only then those whose folder is
    missing hidden. selections: what each row opens, with its workspace key. pin: the rows shown pinned, the rows that
    can be pinned or unpinned (a saved record under their key), and why pinning is off ('' when it is on)."""
    save_records()
    live = sessions()
    saved = saved_workspaces()
    pins, problem = read_pins()
    rows, selections = [], {}
    # Most recently used first: open ones are in use now (the latest opened on top), then closed ones by when they closed.
    for s in sorted(live, key=lambda s: (-float(s['session_created'] or 0), -int(s['session_id'][1:]))):
        folder, identifier = s['session_path'], 'session:' + s['session_id']
        selections[identifier] = {'folder': folder, 'session': s['session_id'], 'key': s['@workspace_key']}
        # Last used: an open one is Active, with the number its window title shows (two in one folder stay apart).
        rows.append((identifier, Path(folder).name, active_label(workspace_label(s)), parent(folder)))
    open_keys = {s['@workspace_key'] for s in live if s['@workspace_key']}
    for record in kept_closed(saved, open_keys, pins):
        if not Path(record['folder']).is_dir():
            continue                 # kept, and counted, while its drive is away; shown again when it is back
        identifier = 'saved:' + record['key']
        selections[identifier] = {'folder': record['folder'], 'restore': record['key'], 'key': record['key']}
        rows.append(closed_row(record))
    recorded = {r['key'] for r in saved}
    pinned = {i for i, s in selections.items() if pins and s['key'] in pins}
    eligible = {i for i, s in selections.items() if pins is not None and s['key'] in recorded}
    return rows, selections, {'pinned': pinned, 'eligible': eligible, 'problem': problem}


def workspace_entries():
    """Open workspaces first, then the kept closed ones, and what each row opens."""
    rows, selections, _ = workspace_list()
    return rows, selections


def unpin_question(victims):
    """What the box before an unpin says under its heading, when the unpin would forget a workspace at once: for each
    workspace that would go (the one unpinned itself, when it is the oldest), its whole folder and when it was last
    used."""
    lines = []
    for record in victims:
        age = last_used(record['closed'])
        lines.append(markup(f'This will forget the saved layout of the workspace for {home_path(record["folder"])}, '
                            'last used ') + (age.markup if isinstance(age, Coloured) else markup(age)) + '.')
    return '\n'.join(lines)


def change_from_list(verb, row, selections, pin):
    """Pin or unpin the workspace of a row the list showed; the workspace key to choose again, or None. The verb and
    the row are checked against what the list showed, and the change is made by key under the lock (change_pin), so
    a refreshed or changed list never moves the change to a neighbour."""
    selection = selections.get(row)
    key = selection['key'] if selection else ''
    if not selection or row not in pin['eligible'] or (verb == 'unpin') != (row in pin['pinned']):
        return key or None                     # not what the list showed: show it again, change nothing
    outcome, victims, agreed = None, [], None
    while True:
        outcome, victims = change_pin(key, verb == 'pin', agreed)
        if outcome != 'ask':
            break
        if not ask(unpin_question(victims), yes='Unpin', no='Keep pinned',
                   heading=f"Unpin {Path(selection['folder']).name}?", destructive=True):
            return key                         # No, Esc or X: the pin stays
        agreed = [record['key'] for record in victims]
    if outcome == 'gone' and selection.get('session'):
        info(STILL_SAVING)
    return key


def pin_step(rows, selections, pin):
    """zenity only (the own dialog changes a pin from the list itself): the rows that can be pinned or unpinned, a
    pinned one saying so in words. Returns 'cancel', 'back', or the key to choose again after a change."""
    shown = [(row[0], ('Pinned · ' if row[0] in pin['pinned'] else '') + str(row[1]), *row[2:])
             for row in rows if row[0] in pin['eligible']]
    result = choose(PIN_OR_UNPIN, shown, ('Project', 'Last used', 'Directory'), ('--extra-button=Back',),
                    ok_label=PIN_OR_UNPIN, text=grey('Choose a workspace here to pin or unpin it.'), width=980,
                    list_max=468)
    if result == 'Back':
        return 'back'
    if result not in {row[0] for row in shown}:
        return 'cancel'
    return change_from_list('unpin' if result in pin['pinned'] else 'pin', result, selections, pin) or 'back'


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


def new_folder(from_list=False):
    """New: a recent folder, or any other. from_list: reached through the Workspaces list: BACK for its Back (and for a
    folder chooser closed there), None when the box was left."""
    projects = [p for p in catalog()['projects'] if Path(p['path']).is_dir()]
    if not projects:
        return pick_folder() or (BACK if from_list else None)
    selected = choose('New workspace', [(p['path'], Path(p['path']).name, home_path(p['path'])) for p in projects],
                      ('Project', 'Folder'), ('--extra-button=Other folder',), ok_label='Create',
                      parents=('Workspaces',) if from_list else (), back=from_list)
    if selected == 'Other folder':
        return pick_folder() or (BACK if from_list else None)
    return selected


def picker():
    """Cancel, Open, New or Pin / Unpin: a window closes with its X, New covers any folder, and a pin is changed from
    the list itself, which then comes back with the same workspace chosen."""
    again = None    # the workspace key to choose when the list comes back
    while True:
        rows, selections, pin = workspace_list()
        chosen = next((row for row, s in selections.items() if again and s['key'] == again), None)
        # 14 rows fit without scrolling (33 px each and the frame), the 15th scrolls.
        result = choose('Workspaces', rows, ('Project', 'Last used', 'Directory'), ('--extra-button=New',),
                        width=980, list_max=468, pin={**pin, 'select': chosen},
                        warning=PINS_UNKNOWN.format(why=pin['problem']) if pin['problem'] else '',
                        facts=() if rows else ('No workspaces yet.',))
        if result == 'New':
            folder = new_folder(from_list=True)
            if folder is BACK:
                continue
            return {'folder': folder, 'new': True} if folder else None
        if result == PIN_OR_UNPIN:                 # zenity: the second list
            step = pin_step(rows, selections, pin)
            if step == 'cancel':
                return None
            again = None if step == 'back' else step
            continue
        verb, _, row = (result or '').partition(':')
        if verb in ('pin', 'unpin') and row:
            again = change_from_list(verb, row, selections, pin)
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
        selector = ['-S', system.SOCKET] if '/' in system.SOCKET else ['-L', system.SOCKET]
        os.execvp('tmux', ['tmux', *selector, 'attach-session', '-d', '-t', target])
