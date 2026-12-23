"""The relay's dialogs and pickers: the Workspace's own dialog (listbox.py) or zenity in the Workspace look, the form
for a new pair, the right-click Pair menu (pair the running agents, or open a running relay's controls), the
relay controls (pause, resume, answer, notes, move, the PC-wide shutdown, unpair) and the partner picker."""
from __future__ import annotations

import contextlib
import fcntl
import html
import json
import os
from pathlib import Path
import re
import subprocess
import sys
import tempfile

from . import panes
from . import shutdown
from . import system
from .dispatch import policy_for
from .legacy.four2_route import FourRoute
from .legacy.grammar import clock, wrapped
from .legacy.settings import relay_members, relay_shape
from .lifecycle import create, end, join
from .models import EFFORTS, choices, parse_spec
from .panes import move_relay, pair_of, send_control
from .runtime.banner import CAPABILITY
from .runtime.box import mark_shown, shared_box_lock
from .selection import V4, is_v4, new_protocol
from .system import HOME, Late, SEP, STATE, atomic_json, clean, read_json
from .views import LABEL_COLOURS, PALETTE, plain_title, relay_label

time = Late(system, 'time')

pane_info = Late(panes, 'pane_info')
run = Late(system, 'run')
running_agent = Late(panes, 'running_agent')
shutdown_plan = Late(shutdown, 'shutdown_plan')
spawn = Late(system, 'spawn')
tmux = Late(system, 'tmux')
window_panes = Late(panes, 'window_panes')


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


def own_dialog(args):
    """A zenity --list, or a --forms of typing boxes only, shown in the Workspace's own dialog (listbox.py), whose
    heading and rows show role words and times in their colours (zenity's rows cannot). Returns the same
    as dialog(), or False when it does not apply or cannot run (then zenity shows it)."""
    listbox = Path(os.environ.get('WORKSPACE_LISTBOX', Path.home() / '.local/share/workspace/listbox.py'))
    if not PALETTE or not listbox.is_file() or not args or args[0] not in ('--list', '--forms', '--question', '--info',
                                                                        '--error'):
        return False
    options, values = {}, []
    columns, extra, fields = 0, [], []
    for arg in args[1:]:
        if arg.startswith('--'):
            name, _, value = arg[2:].partition('=')
            if name == 'column':
                columns += 1
            elif name == 'extra-button':
                extra.append(value)
            elif name == 'add-multiline-entry':
                fields.append({'label': PALETTE.pango(value), 'multiline': True})
            elif name == 'add-entry':
                fields.append({'label': PALETTE.pango(value)})
            elif name in ('title', 'text', 'width', 'height', 'ok-label', 'cancel-label', 'separator', 'default-cancel'):
                options[name] = value
            elif name not in ('hide-column', 'print-column', 'hide-header'):
                return False  # A combo box or another zenity feature the own dialog does not have.
        else:
            values.append(arg)
    title = options.get('title', 'Agent pair')
    spec = {'title': PALETTE.pango(title), 'window_title': title, 'text': options.get('text', ''),
            'ok': options.get('ok-label', 'OK'), 'cancel': options.get('cancel-label', 'Cancel'), 'extra': extra,
            'width': int(options.get('width', 600)), 'height': int(options.get('height', 400))}
    if args[0] in ('--question', '--info', '--error'):
        # A message with its buttons (so they carry their colours too): a question asks Yes or No by
        # default, a note or an error has only OK; its words go under the heading, like zenity's.
        if values or columns or fields or extra:
            return False
        spec.update(title='', text=options.get('text', ''), width=int(options.get('width', 440)))
        spec.pop('height')
        if args[0] == '--question':
            spec.update(ok=options.get('ok-label', 'Yes'), cancel=options.get('cancel-label', 'No'))
        else:
            spec['cancel'] = None
        spec['bounded'] = True
        if 'default-cancel' in options:
            spec['destructive'] = True
    elif args[0] == '--forms':
        if not fields:
            return False
        spec.update(fields=fields, separator=options.get('separator', '|'))
    else:
        if not columns:
            return False
        spec['rows'] = [[values[i]] + [PALETTE.pango(clean(v)) for v in values[i + 1:i + columns]]
                        for i in range(0, len(values), columns)]
        spec['detail'] = True
    return run_listbox(listbox, spec)


def run_listbox(listbox, spec):
    """listbox.py with this spec: what it printed (None when cancelled), or False when it cannot run (then zenity)."""
    try:
        result = run([sys.executable, str(listbox)], check=False, env=themed(), input=json.dumps(spec))
    except OSError:
        return False
    if result.returncode not in (0, 1):
        return False
    return result.stdout.rstrip('\n') if result.returncode == 0 or result.stdout.strip() else None


# A question a zenity label can show whole: its label cannot scroll (decision: plain-and-true-views).
LABEL_CHARS, LABEL_LINES = 1500, 24


def answer_lock(relay_id, number):
    """One answer box per question, whichever way it was opened: the same path as the Workspace's menu takes
    (menu.py). None: another box holds it. True: the lock cannot be used here, so the box opens without it."""
    folder = Path(os.environ.get('XDG_RUNTIME_DIR') or tempfile.gettempdir()) / f'agent-relay-{os.getuid()}'
    name = re.sub(r'[^A-Za-z0-9_-]', '_', str(relay_id))
    try:
        folder.mkdir(mode=0o700, parents=True, exist_ok=True)
        handle = open(folder / f'answer-{name}-q{number}.lock', 'a')
    except OSError:
        return True
    try:
        fcntl.flock(handle, fcntl.LOCK_EX | fcntl.LOCK_NB)
    except OSError as error:
        handle.close()
        return None if isinstance(error, BlockingIOError) else True
    return handle


def still_open(directory, wanted):
    """Whether the relay still lists this question (its number, who asked, when), read now."""
    status = read_json(directory / 'status.json', {}) or {}
    if status.get('mode') == 'stopped' or status.get('life') == 'stopped':
        return False
    return any(isinstance(q, dict) and (q.get('id'), q.get('by'), q.get('asked')) == wanted
               for q in status.get('questions') or [])


def box_about(directory, config, question):
    """What heads the answer box, as the Workspace's menu writes it: (the top line: when, who, what they did; the lines
    under it: the relay and its workspace, then the folder it works in, the home written as ~). Both Pango markup."""
    role = question.get('by') or 'orchestrator'
    name = ((config.get('roles') or {}).get(role) or {}).get('name') or ''
    number = config.get('number')
    pane = config.get('relay_pane') or next(iter((config.get('panes') or {}).values()), None)
    label = ''
    if pane:
        with contextlib.suppress(ValueError, OSError, subprocess.SubprocessError):
            label = str(system.tmux('display-message', '-p', '-t', pane, '#{@workspace_label}',
                                    check=False).stdout).strip()
    lines = [(label + ' · ' if label else '') + (f'Relay {number}' if number else 'Relay')]   # the workspace first
    folder, home = str(config.get('folder') or ''), str(system.HOME)
    if folder:
        lines.append('~' + folder[len(home):] if folder == home or folder.startswith(home + '/') else folder)
    who = role.title() + (' · ' + name if name else '')
    when = clock(question['asked']) + '   ' if question.get('asked') else ''
    said = 'cannot go on without you' if question.get('blocking') else 'asks you'
    if not PALETTE:
        return f'{when}{who} {said}', '\n'.join(lines)
    heading = PALETTE.pango(when + who) + ' ' + PALETTE.pango(said, base=PALETTE.PROBLEM)
    return heading, '\n'.join(PALETTE.pango(line, base=PALETTE.SIDE, bold=False) for line in lines)


def checked_answer(directory, status):
    """Answer the question a relay shows, for one that watches its questions (decision: the-question-banner): one box
    per question, the question checked again before the answer is queued, and the words shown again, never sent, when
    it is no longer open."""
    shown = status.get('question') or {}
    number, asker, asked = shown.get('id'), shown.get('by'), shown.get('asked')
    if not shown.get('text') or number is None:
        return
    lock = answer_lock(status.get('relay_id'), number)
    if lock is None:
        dialog('--info', '--title=Relay controls', f'--text=The answer box for Q{number} is already open.')
        return
    boxes = shared_box_lock()
    try:
        watch = {'status': str(directory / 'status.json'), 'record': str(directory / 'questions.json'),
                 'relay': status.get('relay_id'), 'question': number, 'by': asker, 'asked': asked}
        about = box_about(directory, read_json(directory / 'config.json', {}) or {}, shown)
        answer = (answer_box(f'The {asker} asks', shown['text'], watch, about) or '').strip()
        with contextlib.suppress(OSError):   # closed by the person, not by a relay that stopped under it
            if time.time() - (directory / 'status.json').stat().st_mtime <= 10:
                mark_shown(status.get('relay_id'), number)
        if not answer:
            return
        if still_open(directory, (number, asker, asked)):
            send_control(directory, 'answer', text=answer, question=number, expect='open')
        else:
            keep_words(f'Q{number} is no longer open.', answer)
    finally:
        for held in (lock, boxes):
            if hasattr(held, 'close'):
                held.close()


def keep_words(why, answer):
    """An answer that was not submitted, shown again to be kept: to read and select, with no way to send it."""
    listbox = Path(os.environ.get('WORKSPACE_LISTBOX', Path.home() / '.local/share/workspace/listbox.py'))
    if PALETTE and listbox.is_file():
        shown = run_listbox(listbox, {'heading': 'Answer not submitted', 'window_title': 'Not submitted', 'facts': [why],
                                      'warning': 'Closing discards this draft.',
                                      'read': PALETTE.pango(system.clean(answer), bold=False), 'framed': True,
                                      'ok': 'Close', 'cancel': None, 'width': 700})
        if shown is not False:
            return
    said = f'{why} Your answer was not submitted. Select it and copy it if you want to keep it.'
    run(['zenity', '--text-info', '--title=Not submitted', '--width=640', '--height=420', '--ok-label=Close'],
        check=False, env=themed(), input=f'{said}\n\n{answer}')


def answer_box(title, question, watch=None, about=None):
    """The answer to an agent's question, the whole question shown above it and never cut: in the own dialog a part
    that scrolls; in zenity a short question in the label, a long one first as text that scrolls. about: box_about()'s
    heading and lines. Returns the answer, or None when cancelled or when the question could not be shown whole (no
    answer is collected then)."""
    listbox = Path(os.environ.get('WORKSPACE_LISTBOX', Path.home() / '.local/share/workspace/listbox.py'))
    if PALETTE and listbox.is_file():
        heading, lines = about or (PALETTE.pango(title), '')
        shown = run_listbox(listbox, {'title': heading, 'window_title': title, 'text': lines,
                                      'question': question, 'ok': 'Send answer', 'width': 640,
                                      'fields': [{'multiline': True, 'height': 92, 'name': 'Your answer'}],
                                      **({'watch': watch} if watch else {})})
        if shown is not False:
            return shown
    text = wrapped(question)
    if len(question) > LABEL_CHARS or text.count('\n') >= LABEL_LINES:
        read = run(['zenity', '--text-info', '--title=' + title, '--width=640', '--height=520', '--ok-label=Answer it'],
                   check=False, env=themed(), input=question)
        if read.returncode != 0:
            return None
        text = 'Your answer to the question you just read.'
    words = markup(text, LABEL_COLOURS['white'])
    if about:                        # zenity shows the same words in the same order
        words = '\n'.join(part for part in about if part) + '\n' + words
    return dialog('--forms', '--title=' + title, '--width=640', '--text=' + words,
                  '--add-multiline-entry=' + (' ' if about else 'Your answer'), '--ok-label=Send answer')


def dialog(*args):
    shown = own_dialog(args)
    if shown is not False:
        return shown
    result = run(['zenity', *args], check=False, env=themed())
    return result.stdout.rstrip('\n') if result.returncode == 0 else None


def markup(text, colour=None):
    """Words for zenity's --text, which reads Pango markup; optionally in one of the Workspace colours, and every role
    word, mention of the human and time in its own."""
    if PALETTE:
        return PALETTE.pango(clean(text), base=colour, bold=False)
    text = html.escape(clean(text), quote=False)
    return f'<span foreground="{colour}">{text}</span>' if colour else text


# One choice for every pair; the form starts from it, and what is chosen there applies to every pair.
WHEN_DONE = ('Keep the PC on', 'Shut down the PC once every pair is done (15-minute warning you can cancel)')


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


def action(pane_id):
    """Right-click → Pair: the clicked pane's own pair (a member or its relay strip), otherwise pair the agents
    already running here. Before 2026-12-09 any pane opened the window's first pair, so a second pair was impossible."""
    directory = pair_of(pane_id)
    if directory:
        controls(pane_id, directory)
    else:
        choose_pairing(pane_id)


def unpair_confirm(shape):
    """What unpairing a relay of three or four asks first."""
    return ('--title=Unpair', f'--text=End this relay? All {shape} agents keep running as normal chats.',
            '--ok-label=Unpair', '--cancel-label=Keep the relay')


def controls(pane_id, directory):
    status = read_json(directory / 'status.json', {})
    config = read_json(directory / 'config.json', {})
    mode = status.get('mode', 'running')
    if mode == 'stopped' and status.get('shutdown_due'):
        rows = [('shutdown-cancel', f"Keep the PC on (it shuts down at {clock(status['shutdown_due'])})"),
                ('read', 'Read the pair conversation in Text Editor')]
    else:
        waiting = status.get('held', 0) + len(status.get('held_notes') or [])
        # Resume only where the relay accepts it (paused or waiting); a stopped pair offered it and then refused.
        # Resume only where there is something to resume (the status says so; one written before it did, by its mode).
        resumable = status.get('resumable', mode in ('paused', 'waiting'))
        several = relay_shape(config) in ('three', 'four')
        rows = [('resume', 'Resume the relay' + (f' ({waiting} waiting message{"s" if waiting != 1 else ""} go out)'
                                                 if waiting else ''))] if resumable else \
               [('pause', f'Pause the relay (talk to {"any" if several else "either"} agent privately)')] \
                   if mode in ('running', 'waiting') else []
        if status.get('retry') and not resumable and mode != 'stopped':   # beside Pause (relay-comes-back-v4-0-9)
            rows += [('resume', 'Try again: ' + ', '.join(status['retry']))]
        rows += [row for row in policy_for(config).control_rows(status)  # The shape's own: answer its question, Skip.
                 if not (mode == 'stopped' and row[0] == 'answer')]   # never an answer after the relay ended
        rows += [('read', f'Read the {"relay" if several else "pair"} conversation in Text Editor')]
        if status.get('notes'):
            rows += [('notes', f"Read the notes the agents left for you ({status['notes']})")]
        if mode != 'stopped':
            rows += [('shutdown-off', 'Keep the PC on when the relays finish (now: shut down; for every relay)')
                     if shutdown_plan()['on'] else ('shutdown-on', 'Shut down the PC once every relay is done (for every relay)')]
    if mode == 'stopped' and status.get('shutdown_due'):
        pass
    elif config.get('relay_position', 'bottom') == 'left':
        rows += [('move-bottom', 'Move the relay to the bottom')]
    else:
        rows += [('move-left', 'Move the relay to the left column')]
    four = relay_shape(config) == 'four'
    if not (mode == 'stopped' and status.get('shutdown_due')):
        rows += [('end', 'Unpair (all three agents keep running here)' if relay_shape(config) == 'three' else
                  'Unpair (all four agents keep running here)' if four else
                  'Unpair (both agents keep running here)' if config.get('joined') else 'End this pair (close its window)'),
                 ('new', 'Start another pair in a new window')]
    word, colour = relay_label(status, relay_members(config))
    shutdown = (f"⏻ PC off at {clock(status['shutdown_due'])}" if status.get('shutdown_due') else
                '⏻ PC off when done' if status.get('shutdown') else '')
    # The Relay's own label, in its colours: the state word, the round (four agents and version 4: the phase as the
    # rules word it, for a pair has no rounds there), the shutdown in amber.
    phase = (policy_for(config).phase_words(status) if is_v4(config) else FourRoute.phase_words(status) if four else
             f"round {status.get('round', 0)}")
    text = (markup('Relay — ', LABEL_COLOURS['white']) + markup(word, LABEL_COLOURS[colour])
            + markup(f' · {phase}', LABEL_COLOURS['grey'])
            + (markup(' · ', LABEL_COLOURS['grey']) + markup(shutdown, LABEL_COLOURS['amber']) if shutdown else ''))
    args = ['--list', '--title=Relay controls', '--width=600', f'--height={185 + 33 * len(rows)}', '--text=' + text,
            '--column=ID', '--column=Action', '--hide-column=1', '--print-column=1', '--hide-header', '--ok-label=Choose']
    for key, label in rows:
        args += [key, label]
    selected = dialog(*args)
    if selected in ('pause', 'resume', 'skip', 'shutdown-on', 'shutdown-off', 'shutdown-cancel'):
        send_control(directory, selected)
    elif selected == 'answer' and CAPABILITY in (status.get('capabilities') or []):
        checked_answer(directory, status)
    elif selected == 'answer':
        # The number of the question shown goes with the answer (four agents): if it expires while the dialog is open,
        # the answer still goes to its asker and to no one else (review finding 6). A pair's question has no number.
        asked = status.get('question') or {}
        question = asked.get('text', '')
        # Under version 4 any member may ask (its status names it); a legacy pair's only asker is the orchestrator.
        asker = (asked.get('by') if is_v4(config) else None) or 'orchestrator'
        boxes = shared_box_lock()   # no box opens by itself over this one
        try:
            answer = answer_box(f'The {asker} asks', question,   # the whole question, never cut
                                about=box_about(directory, config, asked))
        finally:
            if hasattr(boxes, 'close'):
                boxes.close()
        if answer and answer.strip():
            send_control(directory, 'answer', text=answer.strip(),
                         **({'question': asked['id']} if asked.get('id') is not None else {}))
    elif selected == 'notes':
        spawn(['gnome-text-editor', directory / 'notes.md'])
    elif selected == 'read':
        spawn(['gnome-text-editor', directory / 'conversation.md'])
    elif selected in ('move-left', 'move-bottom'):
        move_relay(directory, selected.split('-')[1])
    elif selected == 'end':
        if relay_shape(config) in ('three', 'four'):
            confirm = unpair_confirm(relay_shape(config))
        elif config.get('joined'):
            confirm = ('--title=Unpair', '--text=Unpair these agents? Both keep running as normal chats.',
                       '--ok-label=Unpair', '--cancel-label=Keep the pair')
        else:
            confirm = ('--title=End this pair', '--text=Close this pair window and stop both agents?',
                       '--ok-label=Stop both agents', '--cancel-label=Keep them')
        if dialog('--question', '--width=440', '--default-cancel', *confirm) is not None:
            end(directory)
    elif selected == 'new':
        start_from_pane(pane_id)


def choose_pairing(pane_id):
    """Two running agents pair in one click; with one, a partner starts next to it; with none, the full form."""
    info = pane_info(pane_id)
    agents = sorted((p for p in window_panes(info['window_id']) if running_agent(p) and not p['@pair_dir']),
                    key=lambda p: p['pane_id'] != pane_id)

    def name(p):
        return running_agent(p).title() + ' (' + (p['@name'] or p['pane_id']) + ')'

    rows = []
    if len(agents) >= 2:
        clicked = [p for p in agents if p['pane_id'] == pane_id]
        pairs = [(a, b) for a in agents for b in agents if a is not b and (not clicked or pane_id in (a['pane_id'], b['pane_id']))]
        # Codex usually orchestrates, so Codex directing Claude is offered first.
        pairs.sort(key=lambda ab: (not (running_agent(ab[0]) == 'codex' and running_agent(ab[1]) == 'claude'),
                                   ab[0]['pane_id'] != pane_id))
        rows = [('join:' + a['pane_id'] + ':' + b['pane_id'], name(a) + ' orchestrates · ' + name(b) + ' codes')
                for a, b in pairs]
        text = 'Pair the agents already running in this window. Their conversations carry over.'
    elif len(agents) == 1:
        a = agents[0]
        rows = [('one:orchestrator:' + a['pane_id'], name(a) + ' orchestrates · start a new coder next to it'),
                ('one:coder:' + a['pane_id'], name(a) + ' codes · start a new orchestrator next to it')]
        text = 'One agent is running in this window. Its conversation carries over.'
    # The pairs already running in this window (two pairs per window); their controls are one click away.
    running = []
    for p in window_panes(info['window_id']):
        directory = pair_of(p['pane_id']) if p['@pair_dir'] else None
        if directory and directory not in running and read_json(directory / 'status.json', {}).get('mode') != 'stopped':
            running.append(directory)
    pair_rows = []
    for directory in running:
        config = read_json(directory / 'config.json', {}) or {}
        title = plain_title(tmux('show-option', '-p', '-v', '-t', config.get('relay_pane', ''), '@relay_title',
                                 check=False).stdout.strip())
        pair_rows.append(('controls:' + str(directory), (title or 'Relay') + ' · its controls'))
    if not rows and not pair_rows:
        start_from_pane(pane_id)
        return
    if not rows:
        text = 'No free agent in this window. Open a running pair\'s controls, or start a new pair.'
    rows += pair_rows
    rows.append(('new', 'Start two new agents in a new Pair window'))
    shutdown = shutdown_plan()['on']
    while True:
        args = ['--list', '--title=Pair two agents', '--width=640', f'--height={185 + 33 * (len(rows) + 1)}',
                '--text=' + markup(text, LABEL_COLOURS['grey']), '--column=ID', '--column=Pairing', '--hide-column=1',
                '--print-column=1', '--hide-header', '--ok-label=Pair']
        switch = ('When every relay finishes: shut down the PC (choose to keep it on)' if shutdown else
                  'When every relay finishes: keep the PC on (choose to shut it down)')
        for key, label in rows + [('when-done', switch)]:
            args += [key, label]
        selected = dialog(*args)
        if selected != 'when-done':
            break
        shutdown = not shutdown
    if not selected:
        return
    if selected == 'new':
        start_from_pane(pane_id)
    elif selected.startswith('controls:'):
        controls(pane_id, Path(selected.split(':', 1)[1]))
    elif selected.startswith('join:'):
        _, orchestrator, coder = selected.split(':')
        join({'orchestrator': {'pane': orchestrator}, 'coder': {'pane': coder}}, shutdown=shutdown)
    else:
        _, role, pane = selected.split(':')
        other = 'coder' if role == 'orchestrator' else 'orchestrator'
        spec = partner_dialog(other, running_agent(pane_info(pane)))
        if spec:
            join({role: {'pane': pane}, other: {'spec': spec}}, shutdown=shutdown)


def partner_dialog(role, existing):
    """Pick the agent to start next to a running one; the other vendor comes first, since mixing models is the point."""
    last = read_json(STATE / 'last.json', {})
    rows = choices()
    preferred = last.get(role, '')
    if preferred.split(':')[0] in ('', existing) or preferred not in dict(rows):
        preferred = next((spec for spec, _ in rows if not spec.startswith(existing + ':')), rows[0][0])
    labels = [dict(rows)[preferred]] + [label for spec, label in rows if spec != preferred]
    efforts = ['Default'] + list(EFFORTS)
    # Where it opens: a legacy pair gives it an idle shell when the window has one; a version 4 pair always splits a
    # pane of its own beside the running agent (it never takes an existing pane).
    where = ('beside the running agent.' if new_protocol('pair') == V4 else
             'in an idle shell pane in this window, or beside the running agent.')
    result = dialog('--forms', '--title=Start the ' + role, '--width=520', '--separator=' + SEP,
                    '--text=The new ' + markup(role, LABEL_COLOURS[role]) + ' opens ' + where,
                    '--add-combo=' + role.title(), '--combo-values=' + '|'.join(labels),
                    '--add-combo=Effort', '--combo-values=' + '|'.join(efforts), '--ok-label=Start and pair')
    if result is None:
        return None
    fields = (result.split(SEP) + ['', ''])[:2]
    spec = {label: spec for spec, label in rows}.get(fields[0].strip(), preferred)
    effort = fields[1].strip()
    atomic_json(STATE / 'last.json', {**last, role: spec})
    return parse_spec(spec + (':' + effort if effort and effort != 'Default' else ''))


def start_from_pane(pane_id):
    session, folder = tmux('display-message', '-p', '-t', pane_id,
                           '#{session_id}' + SEP + '#{?@workspace_path,#{@workspace_path},#{pane_current_path}}').stdout.strip().split(SEP)
    chosen = start_dialog(folder)
    if chosen:
        create(folder, chosen['orchestrator'], chosen['coder'], chosen['task'], session=session, shutdown=chosen['shutdown'])
