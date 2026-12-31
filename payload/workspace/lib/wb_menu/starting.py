"""Starting and placing: who takes which role, the task, the start, a split. Part of the right-click menu; menu.py
beside the Workspace loads it (decision: the-menu-in-parts)."""
import os
import shlex
import tempfile

from . import system as _system
from . import facts as _facts
from . import boxes as _boxes
from .system import FIELDS
from .rows import SHAPES, agent_label, agent_title, complete, Menu, more, parent, places, Row, token_label
from .facts import still_holds
from .boxes import read_answer


def role_menu(kind, tokens, facts, came=None):
    """One role at a time: Orchestrator, then Coder (a pair); Orchestrator, Researcher, Auditor, Coder (four agents).
    Agents already chosen drop out; with four, the last role is not asked when one agent is left. came: where Back
    goes when a pair's role had no agent to choose and went straight to Claude or Codex, past the step never shown."""
    roles, name = SHAPES[kind]
    base = f'pairing/{kind}'
    here = '/'.join([base, *tokens])
    back = parent(here) if tokens else 'pairing'
    chosen = [t for t in tokens if complete(t)]
    partial = tokens[-1] if tokens and not complete(tokens[-1]) else None
    role_key, role_title = roles[len(chosen)]
    # What was chosen for the roles before this one.
    so_far = [f'{title} · {token_label(token, facts)}' for (_, title), token in zip(roles, chosen)]
    if partial:  # A new agent for this role: Claude or Codex, nothing else (/model does the rest).
        prefix = '/'.join([base, *tokens[:-1]])
        rows = []
        for agent in ('claude', 'codex'):
            token = f'n~{agent}~default~default'
            rows.append(next_step(kind, roles, chosen + [token], prefix + '/' + token, facts, agent_title(agent)))
        return Menu(f'{name} · New {role_title.lower()}', rows, back=came or prefix, parents=[name],
                    step=f'New {role_title.lower()}', facts=so_far)
    taken = {t for t in chosen if t.startswith('%')}
    candidates = [a for a in facts['free'] if a['pane'] not in taken]
    where = places(facts['free'])
    rows = [next_step(kind, roles, chosen + [a['pane']], here + '/' + a['pane'], facts, agent_label(a, where))
            for a in candidates]
    left = len(roles) - len(chosen)
    if kind == 'pair' and not candidates:   # nothing to choose between: straight to Claude or Codex for this role
        return role_menu(kind, [*tokens, 'n'], facts, came=back)
    if kind == 'pair':
        rows.append(Row(more('New agent'), go=here + '/n'))
    elif len(candidates) < left:
        needed = len(roles)
        return Menu(f'{name} · {role_title}', [Row('Claude', do='start/claude/default/default'),
                                               Row('Codex', do='start/codex/default/default')], back=back,
                    parents=[], step=name, verb='Start agent',
                    facts=[f'{len(facts["free"])} free in this window, {needed} needed'])
    return Menu(f'{name} · {role_title}', rows, back=back, parents=[name], step=role_title, facts=so_far)


def next_step(kind, roles, chosen, path, facts, label):
    """The row for choosing this: the next role's menu, or the final action when every role has an agent."""
    if kind in ('three', 'four') and len(chosen) == len(roles) - 1:
        rest = [a['pane'] for a in facts['free'] if a['pane'] not in chosen]
        if len(rest) == 1:  # The last role takes the last agent without asking.
            return Row(label, do=f'{kind}-start/' + '/'.join(chosen + rest))
    if len(chosen) == len(roles):
        return Row(label, do=f'{kind}-start/' + '/'.join(chosen))
    return Row(more(label), go=path)


def place_agent(ws, facts, command):
    """An agent starts in the clicked pane when it is an idle shell (Codex's review: it used to pick any idle shell in
    the window), else in a new pane beside it."""
    me = facts['me']
    if facts['kind'] == 'shell' and ws.shell_idle(int(me['pane_pid'])):
        ws.tmux('respawn-pane', '-k', '-t', facts['pane'], '-c', facts['cwd'], shlex.join(map(str, command)))
        target = facts['pane']
    else:
        target = ws.new_agent_pane(facts['pane'], command)
    ws.option(target, 'allow-passthrough', 'on')
    ws.tmux('select-pane', '-t', target)


TASK_NAME = 'Task (optional)'   # what a screen reader calls the box; the eye sees "Optional" inside it


def task_box(ws, name, lines, draft='', back=False):
    """The task, typed in a box: ('start', text), ('back', text) or ('cancel', ''). An empty start is not a cancel: the
    relay starts without a task."""
    own = getattr(ws, 'own_dialog', None)
    if own and _system.PALETTE:
        found = own({'heading': 'Task', 'parents': [name], 'window_title': name + ' · Task', 'facts': lines,
                     'fields': [{'multiline': True, 'height': 92, 'name': TASK_NAME, 'placeholder': 'Optional',
                                 'text': draft}],
                     'ok': 'Start', **({'cancel': None, 'back': 'Back'} if back else {}), 'extra': [], 'width': 640,
                     'result': 'structured'})
        if found is not None:
            answer = read_answer(found)
            text = (answer.get('fields') or [''])[0]
            return {'ok': 'start', 'Back': 'back'}.get(answer['action'], 'cancel'), text
    shown = '\n'.join(lines)
    shown = ws.markup_lines(shown) if hasattr(ws, 'markup_lines') else ws.markup(shown)   # the roles, one a line
    text = _boxes.form(ws, name + ' · Task', shown, [TASK_NAME], 'Start', height=380)
    return ('cancel', '') if text is None else ('start', text)


def split(ws, facts, direction):
    with ws.agent_name_lock():
        name = ws.next_agent_name(facts['pane'])
        args = ['split-window', '-P', '-F', '#{pane_id}', '-t', facts['pane'], '-c', facts['cwd'],
                '-h' if direction in ('left', 'right') else '-v']
        if direction in ('left', 'up'):
            args.append('-b')
        identifier = ws.tmux(*args).stdout.strip()
        ws.option(identifier, '@name', name)
    ws.option(identifier, 'allow-passthrough', 'on')
    ws.tmux('select-pane', '-t', identifier)


def arrange(ws, facts, how):
    """Columns, rows, grid or equal sizes for the working panes; the Directory column and relay strips are set
    aside first and put back along the full height / width (tmux's own layouts would make them equal columns)."""
    rows = ws.records('list-panes', FIELDS, '-t', facts['window'])
    specials = [r for r in rows if r['@name'] in ('Directory', 'Relay') or r['@relay_title']]
    work = [r for r in rows if r not in specials]
    if not work:
        return
    zoomed = ws.tmux('display-message', '-p', '-t', facts['pane'], '#{window_zoomed_flag}').stdout.strip() == '1'
    if zoomed:
        ws.tmux('resize-pane', '-Z', '-t', facts['pane'])
    parked = []
    for r in specials:
        ws.tmux('break-pane', '-d', '-s', r['pane_id'])
        parked.append(r)
    anchor = work[0]['pane_id']
    if how == 'equal':
        for r in work:
            ws.tmux('select-layout', '-E', '-t', r['pane_id'], check=False)
    else:
        ws.tmux('select-layout', '-t', anchor, {'columns': 'even-horizontal', 'rows': 'even-vertical',
                                               'grid': 'tiled'}[how])
    for r in parked:
        if r['@name'] == 'Directory':
            ws.tmux('join-pane', '-d', '-h', '-b', '-f', '-l', '24%', '-s', r['pane_id'], '-t', anchor)
        else:
            ws.tmux('join-pane', '-d', '-v', '-f', '-l', '3', '-s', r['pane_id'], '-t', anchor)
    ws.tmux('select-pane', '-t', facts['pane'], check=False)


def start_relay(ws, facts, kind, tokens, walk=None):
    """agent-pair join for every shape, one --ROLE-pane (or --ROLE agent:model:effort) per role:
        agent-pair join --task-file F --orchestrator-pane P --coder-pane P
        agent-pair join --task-file F --shape three --orchestrator-pane P --researcher-pane P --coder-pane P
        agent-pair join --task-file F --orchestrator-pane P --researcher-pane P --auditor-pane P --coder-pane P
    Three and four agents are always running panes (the steps offer no new agent). The task is optional for both shapes:
    Cancel starts nothing, a blank task joins with --task '' (the relay activates the lead once every member is
    READY), and a typed task is passed on in a file: Linux refuses a command with one argument of 128 KiB or more, and
    a pasted brief can be longer. walk: the steps that led here; then the box has Back (returns True), and a
    chosen agent that is no longer free returns the path to choose again from. None once there is nothing more to show."""
    roles, name = SHAPES[kind]
    path = f'pairing/{kind}/' + '/'.join(tokens)
    if walk and still_holds(path, facts) != path:
        return still_holds(path, facts)
    lines = [f'{title} · {token_label(t, facts)}' for (_, title), t in zip(roles, tokens)]
    answer, text = task_box(ws, name, lines, draft=walk.draft if walk else '', back=walk is not None)
    if walk and answer != 'cancel':
        walk.draft = text
    if answer == 'back':
        return True
    if answer != 'start':
        return None
    if walk:   # the box may have stood open for a long while
        held = still_holds(path, _facts.gather(ws, facts['pane'], models=False))
        if held != path:
            return held
    task = text.strip()
    args = ['--shape', 'three'] if kind == 'three' else []
    for (role, _), token in zip(roles, tokens):
        if token.startswith('%'):
            args += ['--' + role + '-pane', token]
        else:
            _, agent, model, effort = token.split('~')
            if model == 'default':
                args += ['--' + role, agent]  # Its own default model (agent-pair accepts 'claude' / 'codex' alone).
            else:
                args += ['--' + role, f'{agent}:{model}' + ('' if effort == 'default' else ':' + effort)]
    if not task:
        _system.run_tool([_system.PAIR_BIN, 'join', '--task', '', *args])
        return None
    with tempfile.NamedTemporaryFile('w', suffix='.txt', encoding='utf-8', delete=False) as file:
        file.write(task)
    try:
        _system.run_tool([_system.PAIR_BIN, 'join', '--task-file', file.name, *args])
    finally:
        os.unlink(file.name)
    return None
