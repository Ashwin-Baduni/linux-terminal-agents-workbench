"""Workspaces and their panes on the tmux server: names ("Agent N" under one lock), labels, states and window
titles."""
from __future__ import annotations

import contextlib
import fcntl
import json
from pathlib import Path
import re
import shlex

from .system import clean, home_path, option, records, SEP, spawn, STATE, tmux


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


# An agent waiting on the human says what for: a permission prompt, or a question.
# 'Needs input' is the older word, still set by pairs started before the change.
ASKING = ('Permission required', 'Clarification requested', 'Needs input')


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
