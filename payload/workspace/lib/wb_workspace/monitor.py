"""The monitor service: each pane's state from Codex's server and the panes themselves, and the saved workspaces
kept current."""
from __future__ import annotations

import fcntl
import re
import subprocess
import sys
import time

from . import system
from .system import option, private_agent, private_sockets, server, STATE
from .appserver import AppServer
from .processes import agent_process
from .panes import ASKING, panes, refresh_titles, set_status
from .storage import save_records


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
    servers = [(system.SOCKET, False), *((s, True) for s in private_sockets())]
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
