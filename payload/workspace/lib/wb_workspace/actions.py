"""What the menu and the Directory run in a pane: agents, splits, layouts, tool tabs and the older action
lists."""
from __future__ import annotations

import json
import os
from pathlib import Path
import re
import shlex
import shutil
import subprocess
import uuid

from .system import home_path, HOME, option, records, run, SELF, SEP, spawn, tmux, YA
from .session_files import claude_transcript
from .processes import shell_idle
from .panes import agent_name_lock, new_agent_pane, new_pane, next_agent_name, pane, panes, set_status, tool_window
from .dialogs import BACK, choose, dialog
from .restore import close_session, picker, workspace_args
from .transcripts import copy_everything
from .files import find_file, git_root, pane_output, preview, review, worktree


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
    # What needs a chosen file is offered only when one is chosen.
    choices = [(key, words) for key, words, needs in (
        ('copy', 'Copy full path', True), ('rename', 'Rename selected file or folder', True),
        ('mkdir', 'New folder', False), ('hidden', 'Show / hide hidden files', False),
        ('send', 'Paste selected path into a pane', True), ('preview', 'Preview selected file', True),
        ('find', 'Find a file', False), ('search', 'Search inside project files', False),
        ('review', 'Review Git changes', False)) if selected_path or not needs]
    while True:
        action = choose('Directory actions', choices, ok_label='Choose',
                        facts=[home_path(str(selected_path))] if selected_path else ())
        if not action or sidebar_step(target, source, folder, selected_path, instance, action) is not True:
            return


def sidebar_step(target, source, folder, selected_path, instance, action):
    """What the chosen Directory action does; True when its box's Back was pressed."""
    if action == 'copy' and selected_path:
        run(['wl-copy'], input=str(selected_path))
    elif action == 'rename' and selected_path:
        name = dialog('entry', 'Rename', f'New name for {selected_path.name}', '--entry-text=' + selected_path.name,
                      '--ok-label=Rename', '--back')
        if name is BACK:
            return True
        if name:
            if name in ('.', '..') or '/' in name or '\0' in name:
                raise ValueError('Enter a file name without a slash.')
            destination = selected_path.with_name(name)
            if destination.exists() or destination.is_symlink():
                raise ValueError('That name already exists.')
            selected_path.rename(destination)
    elif action == 'mkdir':
        name = dialog('entry', 'New folder', 'New folder name', '--ok-label=Create',
                      '--fact=In ' + home_path(str(folder)), '--back')
        if name is BACK:
            return True
        if name:
            if name in ('.', '..') or '/' in name or '\0' in name:
                raise ValueError('Enter a folder name without a slash.')
            (Path(folder) / name).mkdir()
    elif action == 'hidden':
        run([YA, 'emit-to', instance, 'hidden', 'toggle'])
    elif action == 'send' and selected_path:
        candidates = [p for p in panes(source['window']) if p['@name'] != 'Directory']
        recipient = choose('Paste path into a pane', [(p['pane_id'], p['@name'] or p['pane_current_command'])
                                                      for p in candidates],
                           ok_label='Paste path', facts=[home_path(str(selected_path))], back=True)
        if recipient is BACK:
            return True
        if recipient:
            buffer = 'workspace-' + uuid.uuid4().hex
            tmux('load-buffer', '-b', buffer, '-', input=shlex.quote(str(selected_path)))
            tmux('paste-buffer', '-p', '-d', '-b', buffer, '-t', recipient)
            tmux('select-pane', '-t', recipient)
    elif action == 'preview' and selected_path:
        preview(target, selected_path)
    elif action in ('find', 'search'):
        return find_file(target, action == 'search', back=True)
    elif action == 'review':
        review(target)


def refused_relay_controls(result):
    """Why the relay controls did not open, raised so that it is shown once. Status 1 with no traceback is a relay pinned
    to an older release, which has shown a box of its own."""
    said = (result.stderr or result.stdout or '').strip()
    crashed = 'Traceback' in said
    if result.returncode == 0 or result.returncode == 1 and not crashed:
        return
    if crashed:
        said = said.splitlines()[-1]
    raise ValueError(said.removeprefix('agent-pair: ') or 'The relay controls did not open.')


def action(target, name, back=False):
    """One named action. back: its box is a later step (Back where Cancel was); True when that Back was pressed."""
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
            'agents-menu': [('pair', 'Pair two agents: orchestrator + coder'),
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
        while True:
            selected = choose(name.replace('-menu', '').title(), menus[name], ok_label='Choose')
            if not selected or action(target, selected, back=True) is not True:
                break
    elif name == 'pair':
        refused_relay_controls(run([HOME / '.local/bin/agent-pair', 'action', target], check=False))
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
        return find_file(target, name == 'search', back)
    elif name in ('output', 'search-output', 'export-output'):
        return pane_output(target, {'output': 'view', 'search-output': 'search', 'export-output': 'export'}[name], back)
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
                                               ('review', 'Review mode'), ('reset', 'Reset pane sizes')], back=back)
        if selected is BACK:
            return True
        if selected:
            layout(target, selected)
    elif name == 'preview-close':
        existing = next((p for p in panes(source['window']) if p['@name'] == 'Preview'), None)
        if existing:
            tmux('kill-pane', '-t', existing['pane_id'])
    elif name == 'worktree':
        return worktree(target, back)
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
