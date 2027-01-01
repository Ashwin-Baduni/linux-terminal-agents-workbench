"""Showing a step and doing what a row says: the tmux menu, the dialogs, the walk. Part of the right-click menu;
menu.py beside the Workspace loads it (decision: the-menu-in-parts)."""
import os
import subprocess

from . import system as _system
from . import facts as _facts
from . import answer as _answer
from .system import CONTROL_BIN, HOME
from .rows import LONG_NAME, SAFE, SEP
from .facts import git_root, still_holds
from .boxes import read_answer
from .answer import click_identity
from .relays import relay_action
from .starting import arrange, place_agent, split, start_relay
from .lists import build


def tmux_label(text):
    """A tmux menu row or title: role words, mentions of the human and times in their colours (tmux 3.6 reads
    #[fg=...] in a menu row; tested 2026-12-12)."""
    return _system.PALETTE.tmux(text) if _system.PALETTE else tmux_text(text)


# --- drawing ---------------------------------------------------------------------------------------------------------
def tmux_text(text):
    return str(text).replace('#', '##')


def item_command(kind, pane, ctx, path):
    for value in (pane, ctx, path):
        if not SAFE.fullmatch(value):
            raise ValueError('Unsafe menu token: ' + value)
    return f"run-shell -b '{CONTROL_BIN} {kind} {pane} {ctx} {path}'"


def size(menu):
    rows = menu.all_rows()
    width = max([len(menu.title) + 4] + [len(r.label) + 4 for r in rows if r is not SEP])
    return width, len(rows) + 2


def needs_models(path):
    return path.startswith('agents/new') or '/n' in path


def show(ws, pane_id, ctx, path):
    """The first list as a tmux menu at the click; every step after it in one centred dialog (tmux submenus
    beside the first one moved with the window layout and vanished when the mouse moved; a dialog in the middle
    of the screen keeps its place)."""
    if path != '.':
        return dialogs(ws, pane_id, ctx, path)
    facts = _facts.gather(ws, pane_id, models=False)
    facts['models'] = {'claude': [], 'codex': []}
    menu = build(path, facts)
    client, x, y = (ctx.split(',') + ['', '0', '0'])[:3]
    found = ws.tmux('display-message', '-p', '-c', client, '#{client_width},#{client_height}', check=False).stdout.strip()
    try:
        cw, ch = (int(v) for v in found.split(','))
    except ValueError:
        cw, ch = 200, 60
    width, height = size(menu)
    if height > ch or width > cw:
        return dialogs(ws, pane_id, ctx, path)
    left = max(0, min(int(x), cw - width))
    top = max(0, min(int(y), ch - height))
    # tmux reads a number given to -y as the line below the menu's bottom border (tested 2026-12-09). -O: the right
    # button's release (on the title line) does not close it; -M: it takes clicks though tmux did not open it on a
    # mouse event; '--': a dimmed first row starts with '-', which tmux would read as an option.
    args = ['display-menu', '-O', '-M', '-c', client, '-t', pane_id, '-x', str(left), '-y', str(top + height),
            '-T', '#[align=centre] ' + tmux_label(menu.title) + ' ', '--']
    for row in menu.all_rows():
        if row is SEP:
            args.append('')
            continue
        label = tmux_text(row.label) if row.dim else tmux_label(row.label)  # A dimmed row stays all dim.
        if row.dim:
            args += ['-' + label, '', '']
        elif row.go:
            args += [label, '', item_command('menu', pane_id, ctx, row.go)]
        else:
            args += [label, '', item_command('menu-do', pane_id, ctx, row.do)]
    selector = ['-S', ws.SOCKET] if '/' in ws.SOCKET else ['-L', ws.SOCKET]
    # Not waited for: a display-menu started from outside tmux returns only when the menu closes.
    subprocess.Popen(['tmux', *selector, *args], stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                     stderr=subprocess.DEVNULL, start_new_session=True)


class Walk:
    """The way a walk of dialogs has come: each step shown, for Back, and a task typed so far, which lives only here:
    never in a menu path, a command line or a file."""

    def __init__(self):
        self.frames, self.draft = [], ''   # (path, the step's name)
        self.chosen = {}   # path: where the row chosen there led, to choose it again on the way back

    def cut(self, path):
        """Forget the steps from this one on."""
        while self.frames and (self.frames[-1][0] == path or self.frames[-1][0].startswith(path + '/')):
            self.frames.pop()


def draw(ws, menu, way, problem='', chosen=None, first=True):
    """One step, drawn: ('cancel', None), ('back', None) or ('row', the Row chosen). way: the names of the steps before
    it. first: the first box the person sees, which has Cancel; a later one has Back in its place, and Escape still
    leaves the whole walk. In the Workspace's own dialog with its parts; a plain list where that cannot run."""
    rows = [r for r in menu.rows if r is not SEP and not r.dim]
    parents = way if menu.parents is None else menu.parents
    lines = [line for line in (menu.info or '').split('\n') if line]
    said = [*menu.facts, *lines, *([problem] if problem else [])]
    own = getattr(ws, 'own_dialog', None)
    if own and _system.PALETTE:
        spec = {'heading': menu.step, 'parents': parents, 'window_title': menu.step, 'facts': said, 'width': 520,
                'result': 'structured', **({'cancel': menu.leave} if first else {'cancel': None, 'back': 'Back'}),
                'extra': []}
        if menu.ask:
            spec.update(ok=rows[0].label, extra=[r.label for r in rows[1:]], destructive=menu.destructive,
                        kinds=menu.kinds)
        elif rows:
            spec.update(rows=[[str(i), ws.markup(r.label)] for i, r in enumerate(rows)], ok=menu.verb, detail=True)
            before = next((str(i) for i, r in enumerate(rows) if chosen is not None and (r.go or r.do) == chosen), None)
            if before is not None:
                spec['select'] = before
        else:   # nothing to choose: its facts say why, and the one button leaves or goes back
            spec.update(ok=None, **({'cancel': 'Close'} if first else {}))
        found = own(spec)
        if found is not None:
            answer = read_answer(found)
            action = answer['action']
            if action == 'Back':
                return 'back', None
            if action == 'ok':
                return 'row', rows[0] if menu.ask else rows[int(answer['key'])]
            picked = next((r for r in rows if menu.ask and r.label == action), None)
            return ('row', picked) if picked else ('cancel', None)
    text = ws.markup(' / '.join([*parents, menu.step])) if parents else ''
    for line in [*([menu.step] if not parents and menu.step != menu.title else []), *said]:
        text += ('\n' if text else '') + ws.markup(line)
    chosen = ws.choose(menu.title, [(str(i), r.label) for i, r in enumerate(rows)],
                       extra=() if first else ('--extra-button=Back',), ok_label=menu.verb, text=text, width=520)
    if chosen is None:
        return 'cancel', None
    if chosen == 'Back':
        return 'back', None
    row = dict((str(i), r) for i, r in enumerate(rows)).get(chosen)
    return ('row', row) if row else ('cancel', None)


def dialogs(ws, pane_id, ctx, path):
    """Every step in a dialog in the middle of the screen, one after another in this one process. Back goes to the step
    really shown before; the first box shown, whatever step it is, has none."""
    walk = Walk()
    while True:
        facts = _facts.gather(ws, pane_id, models=needs_models(path))
        facts.setdefault('models', {'claude': [], 'codex': []})
        held = still_holds(path, facts)
        if held != path:
            walk.cut(held)
            path = held
        menu = build(path, facts)
        what, row = draw(ws, menu, [name for _, name in walk.frames if name], facts['models'].get('error') or '',
                         walk.chosen.get(path), first=not walk.frames)
        if what == 'cancel':
            return
        if what == 'back':
            if walk.frames:
                path = walk.frames.pop()[0]
            elif menu.back in (None, '.'):
                return show(ws, pane_id, ctx, '.')
            else:
                path = menu.back
            continue
        walk.chosen[path] = row.go or row.do
        if row.go:
            walk.frames.append((path, None if menu.ask else menu.step))   # a question is no part of the way
            path = row.go
            continue
        went = do(ws, pane_id, ctx, row.do, walk=walk)
        if went is None:
            return
        if went is not True:   # True: Back, this step again. A path: a choice no longer holds.
            walk.cut(went)
            path = went


def do(ws, pane_id, ctx, path, walk=None):
    expected = click_identity()
    if expected is not None and path.startswith('relay/answer/'):
        code = _answer.answer_click(ws, pane_id, expected, path.rsplit('/', 1)[1])
        if expected.get('opened') and code:
            raise SystemExit(code)     # the relay reads why its box was not shown
        return
    facts = _facts.gather(ws, pane_id, models=False)
    facts['models'] = {'claude': [], 'codex': []}
    head, _, rest = path.partition('/')
    pane = facts['pane']
    plain = {'paste', 'copy-all', 'output', 'search-output', 'export-output', 'history', 'find', 'search', 'review',
             'worktree', 'directory', 'projects'}
    if head in plain:
        if ws.action(pane, head, **({'back': True} if walk else {})) is True:
            return True   # the action's own box went back
    elif head == 'open':
        if len(ws.read_target(pane)[0]) > 1:    # a list first, whose Back is the first menu again
            if ws.open_choice(pane) is True:
                return show(ws, pane_id, ctx, '.')
        else:
            ws.spawn([HOME / '.local/bin/open-path', pane])
    elif head == 'start':
        agent, model, effort = rest.split('/')
        command = [ws.SELF, 'run-agent', agent, 'new']
        command += ['--model', model] if model != 'default' else []
        command += ['--effort', effort] if effort != 'default' else []
        place_agent(ws, facts, command)
    elif head in ('continue', 'resume'):
        place_agent(ws, facts, [ws.SELF, 'run-agent', rest, head])
    elif head == 'goto':
        ws.tmux('select-window', '-t', rest)
        ws.tmux('select-pane', '-t', rest)
    elif head == 'interrupt':
        ws.tmux('send-keys', '-t', pane, 'Escape')
    elif head == 'quit-agent':
        ws.tmux('respawn-pane', '-k', '-t', pane, '-c', facts['cwd'], '/bin/bash -l')
        ws.option(pane, '@workspace_agent', '')
        ws.option(pane, '@workspace_status', '')
    elif head == 'rename':
        which = 'this pane' if len(facts['name']) > LONG_NAME else facts['name']
        name = ws.dialog('entry', 'Rename', f'New name for {which}', '--entry-text=' + facts['name'],
                         '--ok-label=Rename', *(['--back'] if walk else []))
        if name is not None and not isinstance(name, str):
            return True   # its Back
        if name and name.strip():
            ws.option(pane, '@name', name.strip()[:40])
    elif head == 'new-pair-window':
        _system.run_tool([_system.PAIR_BIN, 'new-pair-window', pane])
    elif head == 'power':
        _system.run_tool([_system.PAIR_BIN, 'shutdown', rest])
    elif head in ('pair-start', 'three-start', 'four-start'):
        return start_relay(ws, facts, head.split('-')[0], rest.split('/'), walk)
    elif head == 'relay':
        relay_action(ws, facts, rest)
    elif head == 'split':
        split(ws, facts, rest)
    elif head == 'zoom':
        ws.tmux('resize-pane', '-Z', '-t', pane)
    elif head == 'equalize':
        arrange(ws, facts, 'equal')
    elif head == 'arrange':
        arrange(ws, facts, rest)
    elif head == 'move':
        target = facts['neighbours'].get(rest)
        if target:
            ws.tmux('swap-pane', '-s', pane, '-t', target)
            ws.tmux('select-pane', '-t', pane)
    elif head == 'window':
        ws.tmux('select-window', '-t', rest)
    elif head == 'follow-log':
        ws.layout(pane, 'logs')
    elif head == 'open-folder':
        ws.spawn(['xdg-open', git_root(facts['cwd']) or facts['root'] or facts['cwd']])
    elif head == 'usage':
        # A tab of this workspace (its own window opened on top of the agents and had to be
        # closed to get back). The tab strip shows while a workspace has more than one tab; a click switches.
        ws.resources(pane, 'usage')
    elif head == 'jobs':
        ws.resources(pane, 'jobs')
    elif head == 'new-workspace':
        folder = ws.new_folder()
        if folder:
            env = {k: v for k, v in os.environ.items() if k not in ('TMUX', 'TMUX_PANE')}
            ws.spawn(ws.workspace_args({'folder': folder, 'new': True}), env=env)
    elif head == 'quit':
        ws.close_session(facts['session'])
    elif head == 'close':
        ws.tmux('kill-pane', '-t', pane)
    else:
        raise ValueError('Unknown menu action: ' + path)
