"""The menu explorer of the views deck: every step of the Workspace's right-click menu, as the code builds it, and what
each final row does, recorded from the real menu code in the build's stage (build.py --inside menu), then laid out as
a clickable replica in the page.

Recording (inside the stage, never on a screen):
  - each context is a pane of the captured Workspace (an agent among four, an agent beside one other, a member of a
    relay of four, a member of a pair, a relay strip, the Directory) and its facts (menu.gather());
  - the first list is menu.build('.') as tmux shows it; every later step is menu.dialogs() run for its path with the
    Workspace's own dialog function replaced by a recorder, so each step is the very spec its list dialog
    (listbox.py) would be given: title, words, rows, buttons. The recorder answers Cancel, so nothing goes on;
  - each final row runs menu.do() on a stand-in of the Workspace module that records every call that would change
    something (tmux commands that are not reads, starting programs, the Workspace's actions) and lets reads through;
    the menu's own commands (agent-pair ...) are recorded, never run, except `agent-pair status`, which only reads.
    A form (a task, an answer) is answered with a sample text so the command it leads to is recorded too.
Nothing is started, closed, sent or switched off: every destructive action stops at its record."""
from contextlib import suppress
import html
import json
import re
import shlex
import subprocess
from types import SimpleNamespace

SAMPLE_TASK = 'Add a CSV export to the reports page.'
SAMPLE_ANSWER = 'Yes, keep the header on every page.'
READS = {'display-message', 'show-option', 'show-options', 'list-panes', 'list-windows', 'list-sessions',
         'list-clients', 'show-buffer'}
# The Workspace functions the menu may call that only read or that show a dialog (the dialog layer is recorded):
# they run for real. Every other attribute the menu asks for is recorded and does nothing.
THROUGH = {'records', 'markup', 'grey', 'markup_lines', 'clicked_reference', 'shell_idle', 'private_agent',
           'next_agent_name', 'agent_name_lock', 'choose', 'dialog', 'new_folder', 'info', 'error', 'themed', 'SELF',
           'SOCKET', 'PALETTE', 'pane', 'panes', 'git_root'}


class Recorder:
    """The dialog layer, replaced: each spec the Workspace's own dialog would get is kept, and answered."""

    def __init__(self):
        self.specs = []

    def __call__(self, spec):
        self.specs.append(json.loads(json.dumps(spec)))
        labels = ' '.join(re.sub(r'<[^>]+>', '', str(f.get('label', ''))) for f in spec.get('fields', []))
        if 'Task' in labels:
            return 0, SAMPLE_TASK
        if 'Your answer' in labels:
            return 0, SAMPLE_ANSWER
        if 'rows' not in spec and 'fields' not in spec:
            return 0, ''
        return 1, ''


class StandIn:
    """The Workspace module as the menu sees it (`ws`), with every change recorded instead of made."""

    def __init__(self, ws, recorder):
        self._ws, self._recorder, self.calls = ws, recorder, []

    def own_dialog(self, spec):
        return self._recorder(spec)

    def tmux(self, *args, check=True, **kwargs):
        if args and args[0] in READS:
            return self._ws.tmux(*args, check=check, **kwargs)
        self.calls.append(['tmux', *map(str, args)])
        return SimpleNamespace(stdout='%99\n', stderr='', returncode=0)

    def __getattr__(self, name):
        if name in THROUGH:
            return getattr(self._ws, name)

        def record(*args, **kwargs):
            self.calls.append([name, *[shlex.join(map(str, a)) if isinstance(a, (list, tuple)) else str(a)
                                       for a in args]])
            return {'new_agent_pane': '%99', 'run': subprocess.CompletedProcess(args, 1, '', '')}.get(name)
        return record


def patch_dialogs(modules, recorder):
    """Every module's own_dialog (the Workspace's list and form dialog) is the recorder from now on, and GNOME's folder
    chooser (zenity --file-selection, which the Workspace does not style) is recorded as a spec of its own."""
    def pick_folder(title='Choose a workspace folder'):
        recorder.specs.append({'chooser': title})
        return None
    for module in modules:
        if hasattr(module, 'own_dialog'):
            module.own_dialog = recorder
        if hasattr(module, 'pick_folder'):
            module.pick_folder = pick_folder


def record(ws, menu, contexts, plain, status_tool):
    """{context id: {...}, 'steps': {...}, 'targets': {...}}: every step of every context (deduplicated by content) and
    every final row's outcome. plain(text) shows a staged path as it would be at home."""
    import sys
    recorder = Recorder()
    patch_dialogs([module for name, module in list(sys.modules.items())
                   if name == 'workspace' or name.startswith('wb_workspace')], recorder)
    menu.model_lists = lambda: {'claude': [], 'codex': []}   # the steps here show no model list
    commands = []

    def run_tool(args, **kwargs):
        args = [str(a) for a in args]
        commands.append(args)
        if len(args) == 3 and args[1] == 'status':   # the one command that only reads: run it for its words
            return status_tool(args)
        return ''
    menu.run_tool = run_tool
    steps = {}
    out = {'contexts': {}, 'steps': steps}

    def keep(step):
        key = json.dumps(step, sort_keys=True)
        found = next((k for k, v in steps.items() if v['_key'] == key), None)
        if found is None:
            found = f's{len(steps)}'
            steps[found] = dict(step, _key=key)
        return found

    for context in contexts:
        pane, ctx = context['pane'], context['ctx']
        facts = menu.gather(ws, pane, models=False)
        facts['models'] = {'claude': [], 'codex': []}
        paths, done = {}, {}
        for path in sorted(menu.paths(facts)):
            built = menu.build(path, facts)
            rows = [None if row is None else {'label': row.label, 'dim': row.dim, 'go': row.go, 'do': row.do}
                    for row in built.all_rows()]
            spec = None
            if path != '.':
                recorder.specs.clear()
                menu.dialogs(StandIn(ws, recorder), pane, ctx, path)
                spec = recorder.specs[0] if recorder.specs else None
                if spec is None:
                    raise RuntimeError(f'menu step {path} showed no dialog')
            paths[path] = keep({'title': built.title, 'back': built.back, 'rows': rows, 'spec': spec})
            for row in rows:
                if row and row['do'] and not row['dim'] and row['do'] not in done:
                    done[row['do']] = outcome(ws, menu, recorder, commands, pane, ctx, row['do'], plain)
        out['contexts'][context['id']] = {'label': context['label'], 'pane': pane, 'name': facts['name'],
                                          'kind': facts['kind'], 'paths': paths, 'targets': done}
    for step in steps.values():
        step.pop('_key')
    return json.loads(plain(json.dumps(out, ensure_ascii=False)))


def outcome(ws, menu, recorder, commands, pane, ctx, action, plain):
    """What a final row does: the dialogs it opens (their specs), the commands it runs and the Workspace calls it makes,
    in order, each recorded and never carried out."""
    recorder.specs.clear()
    del commands[:]
    stand_in = StandIn(ws, recorder)
    error = ''
    try:
        menu.do(stand_in, pane, ctx, action)
    except Exception as problem:   # noqa: BLE001 - recorded: the deck says what the row would do, or why it cannot
        error = f'{type(problem).__name__}: {problem}'
    calls = list(stand_in.calls)
    specs = list(recorder.specs)
    for command in commands:   # a temporary file's name changes on every run: say what it holds instead
        for i, word in enumerate(command[:-1]):
            if word == '--text-file':
                command[i + 1] = '<a temporary file holding the answer>'
    if any(call[:1] == ['action'] and call[-1] == 'projects' for call in calls):
        # The Workspace's own action for Open workspace: its Workspaces list, then (New) its New workspace list.
        recorder.specs.clear()
        with suppress(Exception):
            ws.picker()
        specs += recorder.specs
        recorder.specs.clear()
        with suppress(Exception):
            ws.new_folder()
        specs += recorder.specs
    return {'specs': specs, 'commands': [list(c) for c in commands], 'calls': calls, 'error': error}


# --- in the page ------------------------------------------------------------------------------------------------------

PANGO_TAG = re.compile(r'<(/?)(span|b|i|small|tt)((?:\s+[a-z_]+="[^"]*")*)\s*>')


def pango_html(markup):
    """Pango markup (what the real dialog renders) as HTML: a span's foreground becomes its colour, bold and italic
    stay; any other tag is shown as text. Entities are already HTML's."""
    out, at = [], 0
    for match in PANGO_TAG.finditer(markup):
        out.append(markup[at:match.start()].replace('\n', '<br>'))
        closing, tag, attrs = match.groups()
        if tag == 'span':
            if closing:
                out.append('</span>')
            else:
                colour = re.search(r'foreground="(#[0-9a-fA-F]{6})"', attrs or '')
                out.append(f'<span style="color:{colour[1]}">' if colour else '<span>')
        else:
            out.append(f'<{closing}{tag}>')
        at = match.end()
    out.append(markup[at:].replace('\n', '<br>'))
    return ''.join(out)


def shell_line(args):
    """A command as a person types it: quoted where needed, a path under the home with its ~ left unquoted."""
    return re.sub(r"'(~/[^' ]+)'", r'\1', shlex.join(args))


def esc(text):
    return html.escape(str(text), quote=False)


# --- what each final row does, in words (the recorded commands and calls are shown under it) ----------------------------
# Keyed by the action's head (and, for the relay, its second word). A row whose action has no entry stops the build:
# a new action needs its sentence here.
DOES = {
    'open': 'Opens the file under the pointer in its own app (open-path).',
    'paste': 'Pastes what you copied into this pane.',
    'copy-all': "Copies the pane's whole output.",
    'start': 'Starts a new conversation in a pane beside this one.',
    'continue': "Resumes that agent's latest conversation in a pane beside this one.",
    'resume': "Opens that agent's own list of conversations in a pane beside this one.",
    'goto': 'Switches to that agent.',
    'interrupt': "Presses Esc in the agent's pane: its turn stops, the conversation stays.",
    'quit-agent': 'Ends the agent; the pane becomes a shell.',
    'rename': 'Asks for the new name of the pane.',
    'new-pair-window': "Opens agent-pair's own form for a new window with a pair in it.",
    'power': 'Sets what the PC does once every relay has finished.',
    'pair-start': 'Asks for the task (it may stay empty), then joins the two agents into a relay.',
    'four-start': 'Asks for the task (it may stay empty), then joins the four agents into a relay.',
    'relay/status': "Shows the relay's status in a message box.",
    'relay/pause': 'Pauses the relay: nothing is typed until you resume.',
    'relay/resume': 'Resumes the relay.',
    'relay/answer': 'Shows the question and sends your answer to the agent that asked.',
    'relay/read': 'Opens the notes in their box, or the relay log or the conversation as a tab of this workspace.',
    'relay/strip': 'Moves the relay strip to that side.',
    'relay/end': 'Ends the relay; joined agents keep running as plain chats.',
    'relay/skip': "Skips the coder's report of this round.",
    'relay/close-strip': 'Closes the strip of a relay that has stopped.',
    'split': 'Opens a new pane on that side, named with the next free Agent number.',
    'zoom': 'Enlarges this pane to the whole window, or restores it.',
    'equalize': 'Gives the working panes equal sizes.',
    'arrange': 'Arranges the working panes in columns, rows or a grid; the Directory and relay strips stay at the edge.',
    'move': 'Swaps this pane with its neighbour on that side.',
    'directory': 'Shows the Directory column, or goes to it.',
    'window': 'Switches to that window.',
    'output': "Opens the pane's output in the Text Editor.",
    'search-output': "Asks what to find in the pane's output, then lists the matching lines.",
    'export-output': "Saves the pane's output to a file.",
    'history': 'Opens the shell history search in a pane.',
    'find': 'Asks for a file name, then lists the matching files (fdfind).',
    'search': 'Asks for words, then lists the files holding them (rg).',
    'review': 'Opens the Git changes for review.',
    'worktree': 'Makes a separate working folder (a Git worktree) and opens it.',
    'follow-log': 'Opens a pane that follows a log file.',
    'open-folder': 'Opens the project folder in Files.',
    'usage': 'Opens System usage as a tab of this workspace.',
    'jobs': 'Opens Agent jobs as a tab of this workspace.',
    'projects': 'Opens the Workspaces list.',
    'new-workspace': 'Asks for the folder of a new workspace.',
    'quit': 'Quits this workspace; it is saved first and reopens as it was.',
    'close': 'Closes the pane.',
}
# The real dialog photographed for each kind of dialog the explorer shows (its id among the deck's pictures).
SHOTS = {'step': 'step-agents', 'task': 'walk-four-5', 'answer': 'answer', 'entry': 'rename', 'notes': 'notes',
         'status': 'status', 'workspaces': 'workspaces', 'new-workspace': 'new-workspace'}


def does(action):
    head = action.split('/')
    key = '/'.join(head[:2]) if head[0] == 'relay' else head[0]
    if key not in DOES:
        raise RuntimeError(f'menu action {action!r} has no sentence in deck_explorer.DOES')
    return DOES[key]


def button_list(spec, kind_of):
    """The answer buttons as listbox.py adds them: Cancel (unless the spec drops it), the main one, then the extras;
    each with the kind palette.button_kind() gives it."""
    cancel = spec.get('cancel', 'Cancel')
    labels = ([cancel] if cancel is not None else []) + [spec.get('ok', 'OK')] + list(spec.get('extra', []))
    return [[label, kind_of(label)] for label in labels]


def dialog_kind(spec):
    if 'chooser' in spec:
        return 'chooser'
    title = re.sub(r'<[^>]+>', '', spec.get('window_title') or spec.get('title') or '')
    labels = ' '.join(re.sub(r'<[^>]+>', '', str(f.get('label', ''))) for f in spec.get('fields', []))
    if 'Task' in labels:
        return 'task'
    if 'Your answer' in labels:
        return 'answer'
    if 'fields' in spec:
        return 'entry'
    if title == 'Workspaces':
        return 'workspaces'
    if title == 'New workspace':
        return 'new-workspace'
    if 'Notes for you' in title:
        return 'notes'
    if 'rows' in spec:
        return 'step' if 'Back' in spec.get('extra', []) else 'list'
    return 'status' if title.endswith('Status') else 'message'


def dialog_page(spec, kind_of):
    """One recorded dialog spec as the page draws it."""
    kind = dialog_kind(spec)
    if kind == 'chooser':
        return {'k': kind, 't': esc(spec['chooser'])}
    shown = {'k': kind, 't': pango_html(spec.get('title') or ''), 'w': esc(spec.get('window_title') or ''),
             'x': pango_html(spec.get('text') or ''), 'b': button_list(spec, kind_of)}
    if 'rows' in spec:
        shown['r'] = [[pango_html(str(cell)) for cell in row[1:]] for row in spec['rows']]
    if 'fields' in spec:
        sample = {'task': SAMPLE_TASK, 'answer': SAMPLE_ANSWER}.get(kind, '')
        shown['f'] = [[pango_html(str(f.get('label', ''))), bool(f.get('multiline')), esc(f.get('text') or sample)]
                      for f in spec['fields']]
    return shown


def page_data(data, kind_of, paint, guides):
    """The explorer's data in the page: steps, dialogs and outcomes, each kept once; contexts name them by number.
    A step's rows are the rows its dialog showed (the recorded spec), each with where it goes or what it does."""
    tables = {'steps': [], 'dialogs': [], 'targets': [], 'words': []}
    index = {name: {} for name in tables}

    def keep(table, value):
        key = json.dumps(value, sort_keys=True, ensure_ascii=False)
        if key not in index[table]:
            index[table][key] = len(tables[table])
            tables[table].append(value)
        return index[table][key]

    contexts = []
    for cid, context in data['contexts'].items():
        paths, targets = {}, {}
        for path, sid in context['paths'].items():
            step = data['steps'][sid]
            spec = step['spec']
            if spec is None:   # the first list: a tmux menu at the pointer
                rows = [None if row is None else [esc(row['label']) if row['dim'] else paint(row['label']), row['go'],
                                                  row['do'], 1 if row['dim'] else 0] for row in step['rows']]
                shown = {'f': 1, 't': paint(step['title']), 'r': rows}
            else:
                built = step['rows'][:len(step['rows']) - 2] if step['back'] is not None else step['rows']
                usable = [row for row in built if row is not None and not row['dim']]
                cells = [pango_html(str(r[1])) for r in spec['rows']]
                if len(cells) != len(usable):
                    raise RuntimeError(f'menu step {path}: {len(cells)} rows shown, {len(usable)} rows built')
                head, _, rest = (spec.get('text') or '').partition('\n')
                shown = {'t': pango_html(spec.get('title') or ''), 'p': pango_html(head), 'n': pango_html(rest),
                         'r': [[cell, row['go'], row['do']] for cell, row in zip(cells, usable)],
                         'b': button_list(spec, kind_of), 'k': step['back']}
            paths[path] = keep('steps', shown)
        for action, outcome in context['targets'].items():
            shown = {'x': keep('words', esc(does(action))),
                     'd': [keep('dialogs', dialog_page(spec, kind_of)) for spec in outcome['specs']],
                     'c': [esc(shell_line(c)) for c in outcome['commands']],
                     'w': [esc(' '.join(call)) for call in outcome['calls']], 'e': esc(outcome['error'])}
            targets[action] = keep('targets', {key: value for key, value in shown.items() if value or key == 'x'})
        contexts.append({'id': cid, 'label': esc(context['label']), 'name': esc(context['name']), 'paths': paths,
                         'targets': targets})
    return {'contexts': contexts, 'steps': tables['steps'], 'dialogs': tables['dialogs'], 'targets': tables['targets'],
            'words': tables['words'], 'shots': SHOTS, 'guides': guides}


def click_paths(data):
    """Every reachable menu step of every context with the rows clicked to reach it from the right-click: the inventory
    views.json keeps (one entry per menu or submenu)."""
    found = []
    for cid, context in data['contexts'].items():
        steps = {path: data['steps'][sid] for path, sid in context['paths'].items()}
        trail, queue = {'.': []}, ['.']
        while queue:
            path = queue.pop(0)
            for row in steps[path]['rows']:
                if row and row['go'] and not row['dim'] and row['go'] in steps and row['go'] not in trail:
                    trail[row['go']] = trail[path] + [row['label']]
                    queue.append(row['go'])
        for path in sorted(steps):
            found.append({'context': cid, 'path': path, 'title': steps[path]['title'],
                          'clicks': ['right-click'] + trail.get(path, ['(not reached from the first list)'])})
    return found


def css(look):
    """The replicas' look: the tmux menu from workspace.conf's menu styles, the dialogs from the dialog stylesheet
    (dialog-theme/gtk-4.0/gtk.css), every colour read from those files or from palette.py by build.py (look)."""
    m, d = look['menu'], look['dialog']
    kinds = ''.join(f'.xd .xb button.k-{kind}{{border-color:{edge}}}' for kind, edge in d['edges'].items())
    return (
        f'.xp{{display:grid;grid-template-columns:minmax(0,1.25fr) minmax(0,1fr);gap:14px;align-items:start}}'
        f'.xp .xtop{{grid-column:1/-1;display:flex;flex-wrap:wrap;gap:6px 10px;align-items:center;font-size:.84em}}'
        f'.xp .xtabs button,.xp .xctl button,.xp .xsidebtn{{font:inherit;font-size:.92em;padding:.25em .8em;border-radius:999px;'
        f'border:1px solid var(--line);background:var(--card);color:var(--ink);cursor:pointer}}'
        f'.xp .xtabs button.on{{background:var(--ink);color:var(--card)}}.xp .xctl button.go{{background:var(--ink);color:var(--card)}}'
        f'.xp .xcrumbs{{grid-column:1/-1;font-size:.82em;color:var(--ink2);overflow-wrap:anywhere}}'
        f'.xp .xcrumbs a{{color:var(--sky);cursor:pointer;text-decoration:underline}}'
        f'.xp .xstage{{background:{look["bg"]};border-radius:14px;padding:14px;min-height:18em;outline:none;'
        f'font-family:Ubuntu,"Ubuntu Sans",system-ui,sans-serif}}'
        f'.xp .xside{{font-size:.8em;color:var(--ink2)}}.xp .xside img{{max-width:100%;height:auto;border-radius:10px;display:block}}'
        f'.xp .xside .screen{{max-width:100%}}.xp .xnote{{font-size:.84em;color:var(--body);margin:.4em 0 0}}'
        # the first list: a tmux menu
        f'.xm{{display:inline-block;min-width:14em;border:1px solid {m["border"]};border-radius:8px;background:{m["bg"]};'
        f'color:{m["fg"]};font:13px/1.35 "JetBrains Mono","DejaVu Sans Mono",monospace;padding:2px 0 4px;position:relative}}'
        f'.xm .xmt{{text-align:center;margin:-11px 0 2px;}}.xm .xmt span.t{{background:{m["bg"]};padding:0 .4em}}'
        f'.xm .row{{padding:1px 1.2em;cursor:pointer;white-space:nowrap}}.xm .row.dim{{opacity:.45;cursor:default}}'
        f'.xm .row:not(.dim):hover,.xm .row.pulse{{background:{m["sel_bg"]};color:{m["sel_fg"]};font-weight:700}}'
        f'.xm .xsep{{border-top:1px solid {m["border"]};margin:2px 0}}'
        # the dialogs: listbox.py in the dialog stylesheet
        f'.xd{{background:{look["bg"]};color:{d["text"]};border-radius:16px;box-shadow:0 0 0 1px {d["edge"]};'
        f'font-weight:700;padding:18px 20px 16px;max-width:34em;margin:0 auto 10px}}'
        f'.xd .xw{{font-size:.72em;color:{d["side"]};text-align:center;margin:-8px 0 8px;font-weight:400}}'
        f'.xd .xh{{font-size:1.1em;font-weight:800;text-align:center;margin-bottom:10px}}'
        f'.xd .xx{{color:{d["side"]};font-size:.9em;margin-bottom:10px;overflow-wrap:anywhere}}.xd .xx.msg{{color:{d["text"]}}}'
        f'.xd .xl{{border:1px solid {d["edge"]};border-radius:10px;overflow:hidden;max-height:20em;overflow-y:auto}}'
        f'.xd .xl .row{{padding:7px 12px;cursor:pointer;display:flex;gap:1.2em}}.xd .xl .row span+span:last-child{{margin-left:auto}}'
        f'.xd .xl .row:hover{{background:{d["row_hover"]}}}'
        f'.xd .xl .row.sel{{background:{d["row_sel_bg"]};color:{d["row_sel_fg"]};box-shadow:inset 3px 0 {d["row_sel_bar"]}}}'
        f'.xd .xl .row.pulse{{outline:2px solid {d["row_sel_bar"]};outline-offset:-2px}}'
        f'.xd .xf{{margin:6px 0}}.xd .xf .xfl{{margin-bottom:4px}}.xd .xf .xfv{{background:{d["entry_bg"]};border:1px solid {d["edge"]};'
        f'border-radius:10px;padding:8px 10px;color:{d["text"]};font-weight:400;min-height:1.2em;white-space:pre-wrap}}'
        f'.xd .xf .xfv.multi{{min-height:4.5em}}'
        f'.xd .xb{{display:flex;justify-content:center;gap:10px;margin-top:14px;flex-wrap:wrap}}'
        f'.xd .xb button{{font:inherit;font-weight:700;background:{d["button_bg"]};color:{d["text"]};border:1px solid {d["edge"]};'
        f'border-radius:10px;padding:7px 16px;cursor:pointer}}{kinds}'
        f'.xd .xb button:hover{{background:{d["hover_bg"]};border-color:{d["hover"]};color:{d["hover"]}}}'
        f'.xt .xcmd{{font:12px/1.4 "JetBrains Mono",monospace;color:{d["text"]};background:{d["entry_bg"]};border-radius:8px;'
        f'padding:6px 10px;margin:6px 0;overflow-wrap:anywhere;font-weight:400}}.xt .xcmd::before{{content:"$ ";color:{d["side"]}}}'
        f'.xt .xcall{{font:11px/1.35 "JetBrains Mono",monospace;color:{d["side"]};overflow-wrap:anywhere;margin:2px 0}}'
        f'.xt .xwhat{{color:{d["text"]};font-weight:400;margin:0 0 8px}}.xt .xclosed{{color:{d["side"]};font-weight:400}}'
        f'@media (max-width:760px){{.xp{{grid-template-columns:1fr}}.xp .xstage{{padding:8px;min-height:12em}}'
        f'.xm{{font-size:12px}}.xd{{padding:12px 10px}}.xp .xside{{display:none}}.xp .xside.open{{display:block}}}}'
        f'@media (min-width:761px){{.xp .xsidebtn{{display:none}}}}')


JS = r"""
(function(){
  var node=document.getElementById('xdata'); if(!node) return;
  var D=JSON.parse(node.textContent), byId={};
  D.contexts.forEach(function(c){byId[c.id]=c;});
  function plain(h){var t=document.createElement('div');t.innerHTML=h;return t.textContent;}
  function figure(label){var p=document.querySelector('pre[aria-label="'+label+'"]');return p?p.closest('figure').cloneNode(true):null;}
  function shot(kind,given){var id=given||D.shots[kind];var img=id&&document.getElementById('img-'+id);if(!img)return null;
    var c=document.createElement('img');c.src=img.getAttribute('src');c.alt='the real dialog, photographed';return c;}
  function Explorer(root){
    var guideName=root.getAttribute('data-guide'), G=guideName?D.guides[guideName]:null;
    var ctx=byId[G?G.context:root.getAttribute('data-context')], stack=[], sel=0, target=null, targetLabel='', closed=false, gi=0, running=false;
    var q=function(s){return root.querySelector(s);};
    var tabs=q('.xtabs'), crumbs=q('.xcrumbs'), stage=q('.xstage'), side=q('.xside'), note=q('.xnote');
    if(tabs){D.contexts.forEach(function(c){var b=document.createElement('button');b.type='button';b.textContent=c.label;
      b.addEventListener('click',function(){ctx=c;reset();});tabs.appendChild(b);});}
    var next=q('.xnext'), again=q('.xagain'), sidebtn=q('.xsidebtn');
    if(next) next.addEventListener('click',step);
    if(again) again.addEventListener('click',function(){reset();});
    if(sidebtn) sidebtn.addEventListener('click',function(){side.classList.toggle('open');});
    function cur(){return stack[stack.length-1];}
    function stepOf(path){return D.steps[ctx.paths[path]];}
    function reset(){stack=['.'];sel=0;target=null;closed=false;gi=0;running=false;draw();}
    function open(row){
      if(row[1]){stack.push(row[1]);sel=0;target=null;}
      else if(row[2]){target=row[2];targetLabel=plain(row[0]);}
      draw();
    }
    function back(){
      if(target){target=null;}else if(stack.length>1){stack.pop();sel=0;}
      draw();
    }
    function buttons(list, handlers){
      var box=document.createElement('div');box.className='xb';
      list.forEach(function(b){var e=document.createElement('button');e.type='button';e.className='k-'+b[1];e.textContent=b[0];
        e.addEventListener('click',function(){(handlers[b[0]]||handlers['*']||function(){})();});box.appendChild(e);});
      return box;
    }
    function firstList(s){
      var m=document.createElement('div');m.className='xm';
      m.innerHTML='<div class="xmt"><span class="t">'+s.t+'</span></div>';
      s.r.forEach(function(r,i){
        if(r===null){var hr=document.createElement('div');hr.className='xsep';m.appendChild(hr);return;}
        var e=document.createElement('div');e.className='row'+(r[3]?' dim':'');e.innerHTML=r[0];e.setAttribute('data-i',i);
        if(!r[3]) e.addEventListener('click',function(){open(r);});
        m.appendChild(e);});
      return m;
    }
    function crumbTitles(){
      return stack.slice(1).map(function(p){return stepOf(p).p;});
    }
    function dialogStep(s){
      var d=document.createElement('div');d.className='xd';
      var where=crumbTitles().join(' / ');
      d.innerHTML='<div class="xh">'+s.t+'</div><div class="xx">'+where+(s.n?'<br>'+s.n:'')+'</div>';
      var l=document.createElement('div');l.className='xl';
      s.r.forEach(function(r,i){var e=document.createElement('div');e.className='row'+(i===sel?' sel':'');e.setAttribute('data-i',i);
        e.innerHTML='<span>'+r[0]+'</span>';e.addEventListener('click',function(){sel=i;open(r);});l.appendChild(e);});
      d.appendChild(l);
      d.appendChild(buttons(s.b,{'Cancel':function(){closed=true;draw();},'Choose':function(){if(s.r[sel])open(s.r[sel]);},
        'Back':function(){back();}}));
      return d;
    }
    function dialog(x){
      var d=document.createElement('div');d.className='xd';
      if(x.k==='chooser'){d.innerHTML='<div class="xw">'+x.t+'</div><div class="xx msg">GNOME’s own folder chooser opens here (not styled by the Workspace).</div>';return d;}
      var h=(x.t?'<div class="xh">'+x.t+'</div>':'<div class="xw">'+x.w+'</div>');
      d.innerHTML=h+(x.x?'<div class="xx'+(x.r||x.f?'':' msg')+'">'+x.x+'</div>':'');
      if(x.r){var l=document.createElement('div');l.className='xl';x.r.forEach(function(r,i){var e=document.createElement('div');
        e.className='row'+(i===0?' sel':'');e.innerHTML=r.map(function(c){return '<span>'+c+'</span>';}).join('');
        e.addEventListener('click',function(){[].forEach.call(l.children,function(o){o.classList.remove('sel');});e.classList.add('sel');});
        l.appendChild(e);});d.appendChild(l);}
      if(x.f){x.f.forEach(function(f){var e=document.createElement('div');e.className='xf';
        e.innerHTML='<div class="xfl">'+f[0]+'</div><div class="xfv'+(f[1]?' multi':'')+'">'+f[2]+'</div>';d.appendChild(e);});}
      d.appendChild(buttons(x.b,{'*':function(){}}));
      return d;
    }
    function outcome(t){
      var o=document.createElement('div');o.className='xt';
      var w=document.createElement('p');w.className='xwhat';w.innerHTML=D.words[t.x]+' <span class="xclosed">(recorded from the code; nothing was run)</span>';o.appendChild(w);
      (t.d||[]).forEach(function(i){o.appendChild(dialog(D.dialogs[i]));});
      (t.c||[]).forEach(function(c){var e=document.createElement('div');e.className='xcmd';e.innerHTML=c;o.appendChild(e);});
      (t.w||[]).forEach(function(c){var e=document.createElement('div');e.className='xcall';e.innerHTML='Workspace: '+c;o.appendChild(e);});
      if(t.e){var e=document.createElement('div');e.className='xcall';e.innerHTML='It stops: '+t.e;o.appendChild(e);}
      return o;
    }
    function compare(kind, first){
      side.innerHTML='';
      var cap=document.createElement('p');
      var k=target?(G?G.walk.length:-1):stack.length-1, given=G&&G.shots&&G.shots[k];
      if(given) first=null;
      var real=first?figure(first):shot(kind,given);
      if(real){side.appendChild(real);cap.textContent=first?'The real first list, captured from tmux.':'The real dialog of this kind, photographed on a virtual screen.';}
      else{cap.textContent='No photograph of this kind: the replica is drawn from the recorded data alone.';}
      side.appendChild(cap);
    }
    function draw(){
      stage.innerHTML='';
      var path=cur(), s=stepOf(path);
      var names=['Right-click'].concat(stack.slice(1).map(function(p){return plain(stepOf(p).t);}));
      if(target) names.push(targetLabel);
      crumbs.innerHTML='<b>'+ctx.label+'</b> · '+names.map(function(n,i){return i<stack.length-(target?0:1)?'<a data-k="'+i+'">'+n+'</a>':n;}).join(' › ');
      [].forEach.call(crumbs.querySelectorAll('a'),function(a){a.addEventListener('click',function(){stack=stack.slice(0,+a.getAttribute('data-k')+1);target=null;sel=0;draw();});});
      if(tabs)[].forEach.call(tabs.children,function(b,i){b.classList.toggle('on',D.contexts[i]===ctx);});
      if(running){var f=figure(G.running);stage.appendChild(f||document.createTextNode(''));note.innerHTML=G.done;compare('',null);side.innerHTML='';return;}
      if(closed){stage.innerHTML='<div class="xd"><div class="xx msg">Cancel closes the dialog: nothing changes.</div></div>';
        note.textContent='Cancel (or Esc) at any step closes it and changes nothing.';return;}
      if(target){var t=D.targets[ctx.targets[target]];stage.appendChild(outcome(t));
        var k=(t.d||[]).length?D.dialogs[t.d[0]].k:'';compare(k,null);
        note.textContent=(t.d||[]).length?'The dialog this row opens, from the spec the code gave it.':'This row acts at once.';}
      else if(s.f){stage.appendChild(firstList(s));compare('',ctx.first||'the first list');
        note.textContent='The first list opens at the pointer. Under the pointer a row turns rose; a faint row does nothing here.';}
      else{stage.appendChild(dialogStep(s));compare('step',null);
        note.textContent='Every later step opens in the middle of the screen. Up and Down move the rose row, Enter or Choose opens it, Back goes one step back.';}
      if(G&&next){next.textContent=gi<=G.walk.length?'Next':'Again';}
    }
    function step(){
      if(gi>G.walk.length){reset();return;}
      if(gi===G.walk.length){running=true;gi++;draw();return;}
      var w=G.walk[gi];
      if(cur()!==w.path||target){stack=G.walk.slice(0,gi+1).map(function(x){return x.path;});target=null;sel=0;draw();}
      var s=stepOf(w.path), row=s.r[w.pick], box=stage.querySelector('.xm,.xl');
      var e=box&&box.querySelector('[data-i="'+w.pick+'"]');
      if(!s.f){sel=w.pick;draw();box=stage.querySelector('.xl');e=box&&box.querySelector('[data-i="'+w.pick+'"]');}
      if(e) e.classList.add('pulse');
      gi++;
      setTimeout(function(){open(row);},650);
    }
    stage.setAttribute('tabindex','0');
    stage.addEventListener('keydown',function(e){
      var s=stepOf(cur());if(target||closed||s.f)return;
      if(e.key==='ArrowDown'){sel=Math.min(s.r.length-1,sel+1);draw();stage.focus();e.preventDefault();e.stopPropagation();}
      else if(e.key==='ArrowUp'){sel=Math.max(0,sel-1);draw();stage.focus();e.preventDefault();e.stopPropagation();}
      else if(e.key==='Enter'){if(s.r[sel])open(s.r[sel]);e.preventDefault();}
    });
    reset();
  }
  [].forEach.call(document.querySelectorAll('.xp'),function(r){Explorer(r);});
})();
"""


def guide(data, cid, labels):
    """A guided walk from the first list: the row to click at each step (by its label, as recorded), ending on a row
    that acts. Returns ([{'path', 'pick'}], the final action)."""
    context, steps = data['contexts'][cid], data['steps']
    path, walk = '.', []
    for label in labels:
        step = steps[context['paths'][path]]
        rows = [row for row in step['rows'] if row and not row['dim'] and row['label'] != 'Back']
        row = next((r for r in rows if r['label'] == label), None)
        if row is None:
            raise RuntimeError(f'guide: no row {label!r} at {path} (rows: {[r["label"] for r in rows]})')
        walk.append({'path': path, 'pick': label})
        if row['do']:
            return walk, row['do']
        path = row['go']
    raise RuntimeError(f'guide: the walk {labels} ends on the step {path}, not on a row that acts')
