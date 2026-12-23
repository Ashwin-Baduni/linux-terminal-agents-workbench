"""The New pair window form: the Workspace's own dialog (listbox.py) in three steps, or zenity in the Workspace look.
Every other box about a relay belongs to the right-click menu (wb_menu)."""
from __future__ import annotations

import contextlib
import html
import json
import os
from pathlib import Path
import sys

from . import system
from .lifecycle import create
from .models import parse_spec
from .system import HOME, Late, SEP, STATE, atomic_json, clean, read_json
from .views import PALETTE

run = Late(system, 'run')
tmux = Late(system, 'tmux')


THEME = HOME / '.local/share/workspace/dialog-theme'  # The Workspace's dialog look, shared with workspace-control.


def themed():
    """zenity in the Workspace look: GTK reads a user stylesheet from its config folder, so the dialogs get
    a folder of their own that borrows the real settings, fonts and dconf."""
    if not (THEME / 'gtk-4.0/gtk.css').is_file():
        return None
    config = Path(os.environ.get('XDG_CONFIG_HOME') or HOME / '.config')
    for name in ('dconf', 'glib-2.0', 'fontconfig'):
        link = THEME / name
        if not link.is_symlink() and (config / name).exists() and config != THEME:
            with contextlib.suppress(OSError):
                link.symlink_to(config / name)
    return dict(os.environ, XDG_CONFIG_HOME=str(THEME))


def run_listbox(listbox, spec):
    """listbox.py with this spec: what it printed (None when cancelled), or False when it cannot run (then zenity)."""
    try:
        result = run([sys.executable, str(listbox)], check=False, env=themed(), input=json.dumps(spec))
    except OSError:
        return False
    if result.returncode not in (0, 1):
        return False
    return result.stdout.rstrip('\n') if result.returncode == 0 or result.stdout.strip() else None


def dialog(*args):
    """A zenity box in the Workspace look: what it printed, or None when cancelled."""
    result = run(['zenity', *args], check=False, env=themed())
    return result.stdout.rstrip('\n') if result.returncode == 0 else None


def markup(text):
    """Words for zenity's --text, which reads Pango markup; every role word, mention of the human and time in its
    colour."""
    if PALETTE:
        return PALETTE.pango(clean(text), bold=False)
    return html.escape(clean(text), quote=False)


def start_steps(folder, offered):
    """New pair window as three steps in the own dialog: the orchestrator's agent, the coder's, then the task. offered:
    each role's two agents, the last choice first. Returns (orchestrator, coder, task), None when cancelled, or False
    when the own dialog cannot run (then the form). Back goes one step and keeps the choices and the typed task."""
    listbox = Path(os.environ.get('WORKSPACE_LISTBOX', Path.home() / '.local/share/workspace/listbox.py'))
    if not PALETTE or not listbox.is_file():
        return False
    chosen, task, at = {role: agents[0] for role, agents in offered.items()}, '', 0
    where = 'Folder: ' + folder.replace(str(HOME), '~')
    while True:
        spec = {'parents': ['New pair window'], 'window_title': 'New pair window', 'result': 'structured',
                'width': 520, **({'cancel': None, 'back': 'Back'} if at else {})}
        made = [f'{role.title()} · {chosen[role]}' for role in ('orchestrator', 'coder')[:at]]
        if at < 2:
            role = ('orchestrator', 'coder')[at]
            spec.update(heading=role.title(), facts=[*made, where], ok='Choose', select=chosen[role],
                        rows=[[agent, PALETTE.pango(agent)] for agent in offered[role]])
        else:
            spec.update(heading='Task', facts=[*made, where], ok='Start pair', width=640,
                        fields=[{'multiline': True, 'text': task, 'name': 'Task (optional)', 'placeholder': 'Optional'}])
        shown = run_listbox(listbox, spec)
        if shown is False:
            return False
        try:
            answer = json.loads(shown or '')
        except ValueError:
            return None
        if at == 2 and answer.get('fields'):
            task = answer['fields'][0]
        if answer.get('action') == 'Back' and at:
            at -= 1
        elif answer.get('action') != 'ok':
            return None
        elif at == 2:
            return chosen['orchestrator'], chosen['coder'], task
        else:
            chosen[role] = answer['key']
            at += 1


def start_dialog(folder):
    """Clickable steps for a new pair window: Claude or Codex for each role, and an optional task. No model or effort
    (anyone can pick a model with /model, and model lists kept breaking), and no
    PC setting here: that is the relay's right-click (When all relays finish)."""
    last = read_json(STATE / 'last.json', {})
    agents = ['Claude', 'Codex']

    def ordered(role, fallback):
        preferred = str(last.get(role, fallback)).split(':')[0].title()
        return [preferred] + [a for a in agents if a != preferred] if preferred in agents else agents
    offered = {'orchestrator': ordered('orchestrator', 'codex'), 'coder': ordered('coder', 'claude')}
    steps = start_steps(folder, offered)
    if steps is None:
        return None
    if steps:
        return started(last, steps[0].lower(), steps[1].lower(), steps[2])
    result = dialog('--forms', '--title=New pair window', '--width=560', '--separator=' + SEP,
                    '--text=Folder: ' + markup(folder.replace(str(HOME), '~')),
                    '--add-combo=Orchestrator', '--combo-values=' + '|'.join(offered['orchestrator']),
                    '--add-combo=Coder', '--combo-values=' + '|'.join(offered['coder']),
                    '--add-multiline-entry=Task (optional)', '--ok-label=Start pair')
    if result is None:
        return None
    fields = (result.split(SEP) + [''] * 3)[:3]
    orchestrator = (fields[0].strip() or offered['orchestrator'][0]).lower()
    coder = (fields[1].strip() or offered['coder'][0]).lower()
    return started(last, orchestrator, coder, fields[2])


def started(last, orchestrator, coder, task):
    """What a new pair starts with; the choices are the next time's first ones."""
    last.pop('max_rounds', None)  # Older versions had a round limit.
    atomic_json(STATE / 'last.json', {**last, 'orchestrator': orchestrator, 'coder': coder})
    return {'orchestrator': parse_spec(orchestrator), 'coder': parse_spec(coder), 'task': task, 'shutdown': None}


def start_from_pane(pane_id):
    session, folder = tmux('display-message', '-p', '-t', pane_id,
                           '#{session_id}' + SEP + '#{?@workspace_path,#{@workspace_path},#{pane_current_path}}').stdout.strip().split(SEP)
    chosen = start_dialog(folder)
    if chosen:
        create(folder, chosen['orchestrator'], chosen['coder'], chosen['task'], session=session, shutdown=chosen['shutdown'])
