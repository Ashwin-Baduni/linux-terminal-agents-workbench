"""The menu explorer of the views deck: every step of the Workspace's right-click menu, as the code builds it, and what
each final row does, recorded from the real menu code in the build's stage (build.py --inside menu), then laid out as
a clickable replica in the page.

Recording (inside the stage, never on a screen):
  - each context is a pane of the captured Workspace (an agent among four, an agent beside one other, a member of a
    relay of four, a member of a pair, a relay strip, the Directory) and its facts (menu.gather());
  - the first list is menu.build('.') as tmux shows it; every later step is menu.dialogs() walked to it, box by box
    as a person clicks there, with the Workspace's own dialog function replaced by a recorder, so each step is the very
    spec listbox.py would be given: heading, facts, rows, buttons (Back only after the first box). At the step itself
    the recorder answers Cancel, so nothing goes on;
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


def field_names(spec):
    """What a form asks for: each field's label, or the name a screen reader is given where it shows none."""
    return ' '.join(re.sub(r'<[^>]+>', '', str(f.get('label') or f.get('name') or '')) for f in spec.get('fields', []))


class Recorder:
    """The dialog layer, replaced: each spec the Workspace's own dialog would get is kept, and answered."""

    def __init__(self):
        self.specs, self.script = [], []   # script: the answers of the boxes on the way to a step

    def __call__(self, spec):
        self.specs.append(json.loads(json.dumps(spec)))
        if self.script:
            return 0, json.dumps(self.script.pop(0))
        labels = field_names(spec)
        if 'Task' in labels:
            started = json.dumps({'action': 'ok', 'key': None, 'fields': [SAMPLE_TASK]})
            return 0, started if spec.get('result') == 'structured' else SAMPLE_TASK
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
    menu.facts.model_lists = lambda: {'claude': [], 'codex': []}   # the steps here show no model list
    commands = []

    def run_tool(args, **kwargs):
        args = [str(a) for a in args]
        commands.append(args)
        if len(args) == 3 and args[1] == 'status':   # the one command that only reads: run it for its words
            return status_tool(args)
        return ''
    menu.system.run_tool = run_tool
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
        every = {path: menu.build(path, facts) for path in sorted(menu.paths(facts))}
        above, queue = {'.': None}, ['.']   # the step each step is first reached from, by clicking from the first list
        while queue:
            path = queue.pop(0)
            for row in every[path].rows:
                if row is not menu.SEP and row.go in every and row.go not in above:
                    above[row.go] = path
                    queue.append(row.go)
        for path, built in every.items():
            rows = [None if row is None else {'label': row.label, 'dim': row.dim, 'go': row.go, 'do': row.do}
                    for row in built.all_rows()]
            spec = None
            if path != '.':
                chain = [path]
                while above.get(chain[0]) not in (None, '.'):
                    chain.insert(0, above[chain[0]])
                recorder.specs.clear()
                recorder.script = [choosing(menu, every[here], there) for here, there in zip(chain, chain[1:])]
                menu.dialogs(StandIn(ws, recorder), pane, ctx, chain[0])
                if recorder.script or len(recorder.specs) < len(chain):
                    raise RuntimeError(f'menu step {path} was not reached by clicking {chain}')
                spec = recorder.specs[len(chain) - 1]
            paths[path] = keep({'title': built.title, 'back': built.back, 'rows': rows, 'spec': spec})
            for row in rows:
                if row and row['do'] and not row['dim'] and row['do'] not in done:
                    done[row['do']] = outcome(ws, menu, recorder, commands, pane, ctx, row['do'], plain)
        out['contexts'][context['id']] = {'label': context['label'], 'pane': pane, 'name': facts['name'],
                                          'kind': facts['kind'], 'paths': paths, 'targets': done}
    for step in steps.values():
        step.pop('_key')
    return json.loads(plain(json.dumps(out, ensure_ascii=False)))


def choosing(menu, step, there):
    """What a person's click on step's row that leads to there gives back."""
    rows = [row for row in step.rows if row is not menu.SEP and not row.dim]
    at = next(i for i, row in enumerate(rows) if row.go == there)
    return {'action': rows[at].label if step.ask else 'ok', 'key': None if step.ask else str(at), 'fields': []}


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


def record_relay_forms(pickers, pane):
    """The relay's own dialogs that the menu reaches only through agent-pair, for the deck's live replicas: the
    four-agent Unpair question (the spec pickers.own_dialog() gives listbox.py, with the arguments its relay controls
    pass) and the three boxes of New pair window for pane (the specs pickers.start_steps() gives).
    pickers.run is replaced by a recorder that takes the chosen row on the first two and cancels the task, so nothing is
    shown, started or paired."""
    seen = []

    def run(args, check=True, **kwargs):
        spec = json.loads(kwargs['input']) if kwargs.get('input') else None
        seen.append(spec)
        if spec and spec.get('result') == 'structured' and spec.get('rows'):
            return subprocess.CompletedProcess(args, 0, json.dumps({'action': 'ok', 'key': spec['select']}), '')
        return subprocess.CompletedProcess(args, 1, '', '')
    pickers.run = run
    pickers.dialog('--question', '--width=440', '--default-cancel', *pickers.unpair_confirm('four'))
    question = next((spec for spec in seen if spec), None)
    del seen[:]
    pickers.start_from_pane(pane)
    steps = [spec for spec in seen if spec]
    if question is None or len(steps) != 3:
        raise RuntimeError(f'the Unpair question showed no dialog, or New pair window {len(steps)} boxes, not 3')
    return {'question': question, **dict(zip(('new-pair-window', 'new-pair-window-coder', 'new-pair-window-task'),
                                             steps))}


# --- in the page ------------------------------------------------------------------------------------------------------

PANGO_TAG = re.compile(r'<(/?)(span|b|i|small|tt)((?:\s+[a-z_]+="[^"]*")*)\s*>')


CLASS_OF = {}   # {colour: class}: build.py's palette classes, so a painted word costs a class, not an inline style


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
                cls = colour and CLASS_OF.get(colour[1].lower())
                out.append(f'<span class="{cls}">' if cls else f'<span style="color:{colour[1]}">' if colour else '<span>')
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
    'new-pair-window': "Opens agent-pair's three boxes for a new window with a pair in it.",
    'power': 'Sets what the PC does once every relay has finished.',
    'pair-start': 'Asks for the task (it may stay empty), then joins the two agents into a relay.',
    'four-start': 'Asks for the task (it may stay empty), then joins the four agents into a relay.',
    'three-start': 'Asks for the task (it may stay empty), then joins the three agents into a relay of three.',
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
    """The answer buttons as listbox.py adds them: Back where a later step has it, else Cancel (unless the spec drops
    it); the main one (unless the spec drops it); then the extras. Each with the kind the spec names for it, else the one
    palette.button_kind() gives it."""
    left = spec.get('back') or spec.get('cancel', 'Cancel')
    main = spec.get('ok', 'OK')
    labels = ([left] if left is not None else []) + ([main] if main is not None else []) + list(spec.get('extra', []))
    return [[label, spec.get('kinds', {}).get(label) or kind_of(label)] for label in labels]


def dialog_kind(spec):
    if 'chooser' in spec:
        return 'chooser'
    title = re.sub(r'<[^>]+>', '', spec.get('window_title') or spec.get('title') or '')
    labels = field_names(spec)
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
    if title.endswith('Status'):
        return 'status'
    if 'rows' in spec:
        return 'step' if spec.get('back') or 'Back' in spec.get('extra', []) else 'list'
    return 'message'


def heading_html(spec, paint):
    """One heading, said once: the way in the quieter shade, then the step (decision: every-box-follows-the-answer-box)."""
    if not spec.get('heading'):
        return pango_html(spec.get('title') or '')
    parents = ''.join(f'{parent} / ' for parent in spec.get('parents') or [])
    return (f'<span class="xpar">{esc(parents)}</span>' if parents else '') + paint(spec['heading'])


def facts_html(spec, paint):
    """What stands under the heading: the words of an older request, else its facts, one a line, and a warning."""
    said = spec.get('text') or spec.get('read')
    lines = [pango_html(said)] if said else [paint(fact) for fact in spec.get('facts') or []]
    return '<br>'.join(lines + ([paint(spec['warning'])] if spec.get('warning') else []))


def dialog_page(spec, kind_of, paint):
    """One recorded dialog spec as the page draws it."""
    kind = dialog_kind(spec)
    if kind == 'chooser':
        return {'k': kind, 't': esc(spec['chooser'])}
    shown = {'k': kind, 't': heading_html(spec, paint), 'w': esc(spec.get('window_title') or ''),
             'x': facts_html(spec, paint), 'b': button_list(spec, kind_of)}
    if 'read' in spec:
        shown['q'] = 1   # words to be read, not a message's sentence: they stand left, like the box draws them
    if 'rows' in spec:
        shown['r'] = [[pango_html(str(cell)) for cell in row[1:]] for row in spec['rows']]
    if 'rows' in spec and spec.get('pin_action'):
        # The Workspaces list's pins, one flag a row in order: 2 pinned (a star, Unpin), 1 can be pinned (Pin), 0 not
        # (the button greyed); the page sets the last button's label from it (decision: workspaces-kept-and-pinned).
        pin = spec['pin_action']
        shown['p'] = [2 if row[0] in pin['pinned'] else 1 if row[0] in pin['eligible'] else 0 for row in spec['rows']]
    if 'fields' in spec:
        # Each field: its label (none over a single field), whether it is a box of several lines, its text as the dialog
        # opens, the sample text the explorer shows typed in (a task, an answer) and the dim words of an empty one.
        sample = {'task': SAMPLE_TASK, 'answer': SAMPLE_ANSWER}.get(kind, '')
        shown['f'] = [[pango_html(str(f.get('label') or '')), bool(f.get('multiline')), esc(f.get('text') or ''),
                       esc(sample), esc(f.get('placeholder') or '')] for f in spec['fields']]
    return shown


def page_data(data, kind_of, paint, guides, forms=None):
    """The explorer's data in the page: steps, dialogs and outcomes, each kept once; contexts name them by number.
    A step's rows are the rows its dialog showed (the recorded spec), each with where it goes or what it does. forms:
    the relay's own dialogs (record_relay_forms()), kept with the dialogs and named in 'forms' by their number."""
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
                if 'rows' in spec:
                    cells = [pango_html(str(r[1])) for r in spec['rows']]
                    if len(cells) != len(usable):
                        raise RuntimeError(f'menu step {path}: {len(cells)} rows shown, {len(usable)} rows built')
                else:   # a decision: its choices are the buttons themselves
                    cells = [paint(row['label']) for row in usable]
                    named = [label for label in [spec.get('ok'), *spec.get('extra', [])] if label is not None]
                    if named != [row['label'] for row in usable]:
                        raise RuntimeError(f'menu step {path}: buttons {named}, rows {[r["label"] for r in usable]}')
                shown = {'t': paint(spec['heading']), 'h': heading_html(spec, paint), 'n': facts_html(spec, paint),
                         'r': [[cell, row['go'], row['do']] for cell, row in zip(cells, usable)],
                         'b': button_list(spec, kind_of), 'k': step['back'] if spec.get('back') else None,
                         **({} if 'rows' in spec else {'a': 1})}
            paths[path] = keep('steps', shown)
        for action, outcome in context['targets'].items():
            shown = {'x': keep('words', esc(does(action))),
                     'd': [keep('dialogs', dialog_page(spec, kind_of, paint)) for spec in outcome['specs']],
                     'c': [esc(shell_line(c)) for c in outcome['commands']],
                     'w': [esc(' '.join(call)) for call in outcome['calls']], 'e': esc(outcome['error'])}
            targets[action] = keep('targets', {key: value for key, value in shown.items() if value or key == 'x'})
        contexts.append({'id': cid, 'label': esc(context['label']), 'name': esc(context['name']), 'paths': paths,
                         'targets': targets})
    named = {name: keep('dialogs', dialog_page(spec, kind_of, paint)) for name, spec in (forms or {}).items()}
    return {'contexts': contexts, 'steps': tables['steps'], 'dialogs': tables['dialogs'], 'targets': tables['targets'],
            'words': tables['words'], 'shots': SHOTS, 'guides': guides, 'forms': named}



# The explorer's data written with each repeated text once (decision: views-deck-packing). A string, or its start up
# to a space, used more than once goes into 'S'; each use becomes MARK, its index, ';' and the rest of the string.
# Nothing is lost (unpack() gives the data back, and the build checks that), every text stays plain in the page, and
# the build's publication scan reads the unpacked data as well, so a name split at a space is still seen.
MARK = '\u00a4'
SHORTEST = 10   # a shorter start saves nothing once its reference is written


def _strings(value, out):
    if isinstance(value, str):
        out.append(value)
    elif isinstance(value, list):
        for item in value:
            _strings(item, out)
    elif isinstance(value, dict):
        for item in value.values():
            _strings(item, out)
    return out


def _starts(text):
    """The whole text and each of its starts that ends at a space."""
    return [text] + [text[:i + 1] for i, ch in enumerate(text) if ch == ' ' and i + 1 < len(text)]


def pack(data):
    """{'R': texts the shared ones start with, 'S': shared texts, 'D': data with references}; see MARK. Dict keys stay
    as they are. The shared texts are packed once more against 'R': many share a long start (the Task step's grey line
    before each set of roles), which the first level keeps once per set."""
    first = _pack_once(data)
    second = _pack_once(first['S'])
    packed = {'R': second['S'], 'S': second['D'], 'D': first['D']}
    if unpack(packed) != data:
        raise RuntimeError('the packed explorer data does not give the data back')
    return packed


def _pack_once(data):
    """{'S': shared texts, 'D': data with references}; see MARK."""
    every = _strings(data, [])
    if any(text.startswith(MARK) for text in every):
        raise RuntimeError(f'a text of the explorer starts with {MARK!r}, the packing mark')
    counted, uses = {}, {}
    for text in every:
        counted[text] = counted.get(text, 0) + 1
    for text, count in counted.items():
        for start in _starts(text):
            uses[start] = uses.get(start, 0) + count

    def best(text):
        good = [start for start in _starts(text) if uses[start] > 1 and len(start) >= SHORTEST]
        return max(good, key=len) if good else None

    def pick(allowed):
        chosen = {}
        for text, count in counted.items():
            start = best(text)
            if start in allowed:
                chosen[start] = chosen.get(start, 0) + count
        shared = sorted((start for start, count in chosen.items() if count > 1), key=lambda start: (-chosen[start], start))
        return shared, {start: number for number, start in enumerate(shared)}

    def swap(value, index):
        if isinstance(value, str):
            start = best(value)
            if start in index:
                reference = f'{MARK}{index[start]};{value[len(start):]}'
                if len(reference) < len(value):
                    return reference
            return value
        if isinstance(value, list):
            return [swap(item, index) for item in value]
        if isinstance(value, dict):
            return {key: swap(item, index) for key, item in value.items()}
        return value

    # A shared text whose references would not be shorter where it is used is dropped, until each one left is used
    # at least twice.
    allowed = set(uses)
    while True:
        shared, index = pick(allowed)
        out = swap(data, index)
        used = {}
        for text in _strings(out, []):
            if text.startswith(MARK):
                number = int(text[1:text.index(';')])
                used[number] = used.get(number, 0) + 1
        dropped = {start for start, number in index.items() if used.get(number, 0) < 2}
        if not dropped:
            break
        allowed -= dropped
    packed = {'S': shared, 'D': out}
    if unpack(packed) != data:
        raise RuntimeError('the packed explorer data does not give the data back')
    return packed


def unpack(packed):
    """The data pack() was given (the page's script does the same)."""
    shared = _unpacked(packed.get('R') or [], packed['S'])
    return _unpacked(shared, packed['D'])


def _unpacked(shared, data):
    def back(value):
        if isinstance(value, str):
            if value.startswith(MARK):
                cut = value.index(';')
                return shared[int(value[1:cut])] + value[cut + 1:]
            return value
        if isinstance(value, list):
            return [back(item) for item in value]
        if isinstance(value, dict):
            return {key: back(item) for key, item in value.items()}
        return value
    return back(data)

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
        f'.xp .xtabs button,.xp .xctl button,.xp .xsidebtn{{font:inherit;font-size:.92em;padding:.25em .8em;border-radius:6px;'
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
        f'font-weight:700;padding:18px 20px 16px;max-width:34em;margin:0 auto 10px;'
        f'font-family:Ubuntu,"Ubuntu Sans",system-ui,sans-serif}}'
        f'.xd .xw{{font-size:.72em;color:{d["side"]};text-align:center;margin:-8px 0 8px;font-weight:400}}'
        f'.xd .xh{{font-size:1.1em;font-weight:800;text-align:center;margin-bottom:10px}}.xd .xpar,.xd .ph{{opacity:.6}}'
        f'.xd .xx{{color:{d["text"]};font-size:.9em;margin-bottom:10px;overflow-wrap:anywhere}}'
        f'.xd .xl{{border:1px solid {d["edge"]};border-radius:10px;overflow:hidden;max-height:20em;overflow-y:auto;position:relative}}'
        f'.xd .xl .row{{padding:7px 12px;cursor:pointer;display:flex;gap:1.2em}}.xd .xl .row span+span:last-child{{margin-left:auto}}'
        f'.xd .xl .row span{{min-width:0;overflow-wrap:anywhere}}'
        f'.xd .xl .row:hover{{background:{d["row_hover"]}}}'
        # the chosen row: the stylesheet's clearer fill and rose words, no bar (decision: chosen-row-fill)
        f'.xd .xl .row.sel{{background:{d["row_sel_bg"]};color:{d["row_sel_fg"]}}}'
        # a pinned row's star, the shipped picture, in a slot every row of a list with pins keeps
        f'.xd .xl .row[class*=" p"]>span:first-child::before{{content:"";display:inline-block;width:1em;height:1em;'
        f'margin-right:.45em;vertical-align:-.15em}}.xd .xl .row.p2>span:first-child::before{{background:url("{d["star"]}") '
        f'center/contain no-repeat}}.xd .xb button:disabled{{opacity:.45}}'
        f'.xd .xf{{margin:6px 0}}.xd .xf .xfl{{margin-bottom:4px}}.xd .xf .xfv{{background:{d["entry_bg"]};border:1px solid {d["edge"]};'
        f'border-radius:10px;padding:8px 10px;color:{d["text"]};font-weight:400;min-height:1.2em;white-space:pre-wrap}}'
        f'.xd .xf .xfv.multi{{min-height:4.5em}}'
        f'.xd .xb{{display:flex;justify-content:center;gap:10px;margin-top:14px;flex-wrap:wrap}}'
        f'.xd .xb button{{font:inherit;font-weight:700;background:{d["button_bg"]};color:{d["text"]};border:1px solid {d["edge"]};'
        f'border-radius:10px;padding:7px 16px;cursor:pointer;flex:1 1 0;min-width:5.5em}}{kinds}'
        f'.xd .xb button:hover{{background:{d["hover_bg"]};border-color:{d["hover"]};color:{d["hover"]}}}'
        f'.xt .xcmd{{font:12px/1.4 "JetBrains Mono",monospace;color:{d["text"]};background:{d["entry_bg"]};border-radius:8px;'
        f'padding:6px 10px;margin:6px 0;overflow-wrap:anywhere;font-weight:400}}.xt .xcmd::before{{content:"$ ";color:{d["side"]}}}'
        f'.xt .xcall{{font:11px/1.35 "JetBrains Mono",monospace;color:{d["side"]};overflow-wrap:anywhere;margin:2px 0}}'
        f'.xt .xwhat{{color:{d["text"]};font-weight:400;margin:0 0 8px}}.xt .xclosed{{color:{d["side"]};font-weight:400}}'
        # the live menus: rows of a captured tmux menu, rose under the pointer or the keys as menu-selected-style
        f'.term .mr{{cursor:pointer}}.term .mr.dim{{cursor:default}}'
        f'.term .mr:not(.dim):hover,.term .mr.on{{background:{m["sel_bg"]};color:{m["sel_fg"]};font-weight:700}}'
        f'.term.live{{outline:none}}.term.live:focus-visible{{box-shadow:0 0 0 2px {m["sel_fg"]}}}'
        # the live dialogs of chapter 4: the replica, and the photograph one click away
        f'.dlg.live .lp{{display:none;gap:4px;justify-content:flex-end;margin:0 0 4px}}.js .dlg.live .lp{{display:flex}}'
        f'.dlg.live .lp button{{font:inherit;font-size:.72em;padding:.15em .8em;border-radius:6px;border:1px solid var(--line);'
        f'background:var(--card);color:var(--ink);cursor:pointer}}.dlg.live .lp button.on{{background:var(--ink);color:var(--card)}}'
        f'.js .dlg.live>img{{display:none}}.js .dlg.live.photo>img{{display:block}}'
        f'.dlg.live .lv{{display:none;outline:none;border-radius:16px}}.js .dlg.live .lv{{display:block}}'
        f'.js .dlg.live.photo .lv{{display:none}}.lv .xd{{margin:0;max-width:none}}'
        f'.lv:focus-visible .xd{{box-shadow:0 0 0 1px {d["edge"]},0 0 0 3px {d["hover"]}}}'
        f'.cols3 .lv .xd{{font-size:.82em;padding:14px 14px 12px}}'
        f'.tight .lv .xd{{font-size:.74em;padding:10px 12px}}.tight .lv .xd .xl{{max-height:8.5em}}'
        f'@media (max-width:760px){{.xp{{grid-template-columns:1fr}}.xp .xstage{{padding:8px;min-height:12em}}'
        f'.xm{{font-size:12px}}.xd{{padding:12px 10px}}.xp .xside{{display:none}}.xp .xside.open{{display:block}}'
        f'.lv .xd,.cols3 .lv .xd{{font-size:.8em;padding:10px}}}}'
        f'@media (min-width:761px){{.xp .xsidebtn{{display:none}}}}')


JS = r"""
(function(){
  var node=document.getElementById('xdata'); if(!node) return;
  var P=JSON.parse(node.textContent), byId={};
  // the data with each repeated text once (deck_explorer.pack): MARK, the shared text's index, ';', the rest
  // and the shared texts packed once more against P.R the same way
  function unpacked(S,v){function back(v){if(typeof v==='string'){if(v.charAt(0)==='\u00a4'){var k=v.indexOf(';');return S[+v.slice(1,k)]+v.slice(k+1);}return v;}
    if(Array.isArray(v))return v.map(back);if(v&&typeof v==='object'){var o={};for(var key in v)o[key]=back(v[key]);return o;}return v;}
    return back(v);}
  var D=unpacked(unpacked(P.R||[],P.S),P.D);
  D.contexts.forEach(function(c){byId[c.id]=c;});
  function plain(h){var t=document.createElement('div');t.innerHTML=h;return t.textContent;}
  function figure(label){var p=document.querySelector('pre[aria-label="'+label+'"]');if(!p)return null;
    // a copy to compare with: the live rows of the original stay where they are
    var f=p.closest('figure').cloneNode(true),c=f.querySelector('pre');
    c.classList.remove('live');c.removeAttribute('tabindex');c.setAttribute('role','img');
    [].forEach.call(f.querySelectorAll('.mr'),function(m){m.removeAttribute('class');});
    return f;}
  function shot(kind,given){var id=given||D.shots[kind];var img=id&&document.getElementById('img-'+id);if(!img)return null;
    var c=document.createElement('img');c.src=img.getAttribute('src');c.alt='the real dialog, photographed';return c;}
  // the steps from the first list to path, as clicking through them stacks them
  function prefixes(ctx,path){var out=['.'];if(path==='.')return out;var parts=path.split('/');
    for(var i=1;i<parts.length;i++){var p=parts.slice(0,i).join('/');if(ctx.paths[p]!==undefined)out.push(p);}
    out.push(path);return out;}
  // --- the renderer: one tmux first list, one later step, one dialog; the explorer and the live views share it
  function buttons(list,handlers){
    var box=document.createElement('div');box.className='xb';
    list.forEach(function(b){var e=document.createElement('button');e.type='button';e.className='k-'+b[1];e.textContent=b[0];
      e.addEventListener('click',function(){(handlers[b[0]]||handlers['*']||function(){})(b[0]);});box.appendChild(e);});
    return box;
  }
  function firstList(s,onRow){
    var m=document.createElement('div');m.className='xm';
    m.innerHTML='<div class="xmt"><span class="t">'+s.t+'</span></div>';
    s.r.forEach(function(r,i){
      if(r===null){var hr=document.createElement('div');hr.className='xsep';m.appendChild(hr);return;}
      var e=document.createElement('div');e.className='row'+(r[3]?' dim':'');e.innerHTML=r[0];e.setAttribute('data-i',i);
      if(!r[3]) e.addEventListener('click',function(){onRow(i);});
      m.appendChild(e);});
    return m;
  }
  function stepBox(s,sel,onRow,handlers){
    var d=document.createElement('div');d.className='xd';
    d.innerHTML='<div class="xh">'+s.h+'</div>'+(s.n?'<div class="xx">'+s.n+'</div>':'');
    if(!s.a){var l=document.createElement('div');l.className='xl';
      s.r.forEach(function(r,i){var e=document.createElement('div');e.className='row'+(i===sel?' sel':'');e.setAttribute('data-i',i);
        e.innerHTML='<span>'+r[0]+'</span>';e.addEventListener('click',function(){onRow(i);});l.appendChild(e);});
      d.appendChild(l);}
    d.appendChild(buttons(s.b,handlers));
    return d;
  }
  function field(f,live){
    var e=document.createElement('div');e.className='xf';
    // the explorer shows a form answered with its sample; a live view shows it as it opens
    var said=live?f[2]:(f[2]||f[3]);
    e.innerHTML=(f[0]?'<div class="xfl">'+f[0]+'</div>':'')+'<div class="xfv'+(f[1]?' multi':'')+'">'+
      (said||(f[4]?'<span class="ph">'+f[4]+'</span>':''))+'</div>';
    return e;
  }
  function dialogBox(x,live){
    var d=document.createElement('div');d.className='xd';
    if(x.k==='chooser'){d.innerHTML='<div class="xw">'+x.t+'</div><div class="xx msg">GNOME’s own folder chooser opens here (not styled by the Workspace).</div>';return d;}
    var h=(x.t?'<div class="xh">'+x.t+'</div>':'<div class="xw">'+x.w+'</div>');
    d.innerHTML=h+(x.x?'<div class="xx'+(x.r||x.f||x.q?'':' msg')+'">'+x.x+'</div>':'');
    if(x.r){var l=document.createElement('div');l.className='xl';x.r.forEach(function(r,i){var e=document.createElement('div');
      e.className='row'+(i===0?' sel':'')+(x.p?' p'+x.p[i]:'');e.innerHTML=r.map(function(c){return '<span>'+c+'</span>';}).join('');
      e.addEventListener('click',function(){[].forEach.call(l.children,function(o){o.classList.remove('sel');});e.classList.add('sel');if(d.xf)d.xf(i);});
      l.appendChild(e);});d.appendChild(l);}
    if(x.f){x.f.forEach(function(f){d.appendChild(field(f,live));});}
    d.appendChild(buttons(x.b,{'*':function(){}}));
    // the Workspaces list: its last button reads Pin or Unpin by the chosen row, greyed on a row that cannot be pinned
    if(x.p){d.xf=function(i){var b=d.lastChild.lastChild;b.textContent=x.p[i]>1?'Unpin':'Pin';b.disabled=!x.p[i];};d.xf(0);}
    return d;
  }
  function outcome(t){
    var o=document.createElement('div');o.className='xt';
    var w=document.createElement('p');w.className='xwhat';w.innerHTML=D.words[t.x]+' <span class="xclosed">(recorded from the code; nothing was run)</span>';o.appendChild(w);
    (t.d||[]).forEach(function(i){o.appendChild(dialogBox(D.dialogs[i],false));});
    (t.c||[]).forEach(function(c){var e=document.createElement('div');e.className='xcmd';e.innerHTML=c;o.appendChild(e);});
    (t.w||[]).forEach(function(c){var e=document.createElement('div');e.className='xcall';e.innerHTML='Workspace: '+c;o.appendChild(e);});
    if(t.e){var e=document.createElement('div');e.className='xcall';e.innerHTML='It stops: '+t.e;o.appendChild(e);}
    return o;
  }
  // --- the explorer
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
    // another slide's live view opens the explorer here: the place, the step, and the row it clicked
    root.xgo=function(cid,path,i){
      if(!byId[cid]||byId[cid].paths[path]===undefined)return;
      ctx=byId[cid];stack=prefixes(ctx,path);sel=0;target=null;closed=false;gi=0;running=false;
      var s=stepOf(path),row=s.r[i];
      if(row&&!(s.f&&row[3])){if(!s.f)sel=i;open(row);}else draw();
    };
    function compare(kind, first){
      side.innerHTML='';
      var cap=document.createElement('p');
      // a walk's photograph only on its own path, and at its end only for its own last row (decision: plain-and-true-views)
      var given=null, on=G&&G.shots&&stack.every(function(p,i){return G.walk[i]&&G.walk[i].path===p;});
      if(on&&!target)given=G.shots[stack.length-1];
      else if(on&&target===G.final&&stack.length===G.walk.length)given=G.shots[G.walk.length];
      if(given) first=null;
      if(kind==='task'&&target!==D.shots.taskFor)kind='';   // the task photographed is the four-agent walk's team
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
        note.textContent='Escape at any step, or Cancel on the first box, closes it and changes nothing.';return;}
      if(target){var t=D.targets[ctx.targets[target]];stage.appendChild(outcome(t));
        var k=(t.d||[]).length?D.dialogs[t.d[0]].k:'';compare(k,null);
        note.textContent=(t.d||[]).length?'The dialog this row opens, from the spec the code gave it.':'This row acts at once.';}
      else if(s.f){stage.appendChild(firstList(s,function(i){open(s.r[i]);}));compare('',ctx.first||'the first list');
        note.textContent='The first list opens at the pointer. Under the pointer a row turns rose; a faint row does nothing here.';}
      else{var leave=function(){closed=true;draw();};
        stage.appendChild(stepBox(s,sel,function(i){sel=i;open(s.r[i]);},
          {'Cancel':leave,'Close':leave,'Back':function(){back();},'*':function(label){
            if(!s.a){if(s.r[sel])open(s.r[sel]);return;}
            s.r.forEach(function(r){if(plain(r[0])===label)open(r);});}}));
        compare('step',null);
        note.textContent='Every later step opens in the middle of the screen. Up and Down move the rose row, Enter or Choose opens it, Back goes one step back.';}
      if(G&&next){next.textContent=gi<=G.walk.length?'Next':'Again';}
    }
    function step(){
      if(gi>G.walk.length){reset();return;}
      if(gi===G.walk.length){running=true;gi++;draw();return;}
      var w=G.walk[gi];
      if(cur()!==w.path||target){stack=G.walk.slice(0,gi+1).map(function(x){return x.path;});target=null;sel=0;draw();}
      var s=stepOf(w.path), row=s.r[w.pick], box=stage.querySelector('.xm');
      var e=box&&box.querySelector('[data-i="'+w.pick+'"]');
      // In a dialog the guided row is the chosen row during the hold, so it is said in words, not outlined
      // (decision: chosen-row-fill); the first list, a tmux menu, still lights its row.
      if(!s.f){sel=w.pick;draw();note.textContent='Choosing '+plain(row[0]);}
      else if(e) e.classList.add('pulse');
      gi++;
      setTimeout(function(){open(row);},650);
    }
    stage.setAttribute('tabindex','0');
    stage.addEventListener('keydown',function(e){
      var s=stepOf(cur());if(target||closed||s.f)return;
      if(e.key==='ArrowDown'){sel=Math.min(s.r.length-1,sel+1);draw();stage.focus();e.preventDefault();e.stopPropagation();}
      else if(e.key==='ArrowUp'){sel=Math.max(0,sel-1);draw();stage.focus();e.preventDefault();e.stopPropagation();}
      else if(e.key==='Enter'){if(!s.a&&s.r[sel])open(s.r[sel]);e.preventDefault();}
    });
    reset();
  }
  [].forEach.call(document.querySelectorAll('.xp'),function(r){Explorer(r);});
  // the explorer of chapter 3 at a place, a step and a row, then its slide (window.deckGo: the deck's own Back/Next)
  function goExplorer(cid,path,i){
    var root=document.querySelector('#explorer .xp');if(!root||!root.xgo)return;
    root.xgo(cid,path,i);
    if(window.deckGo)window.deckGo('explorer');
    var st=root.querySelector('.xstage');if(st)st.focus({preventScroll:true});
  }
  // --- live dialogs (chapter 4): the photographed dialog drawn from the spec it was given, beside the photograph
  function Live(fig){
    var ref=JSON.parse(fig.getAttribute('data-live')), box=fig.querySelector('.lv'), el;
    function rows(){return [].slice.call(box.querySelectorAll('.xl .row'));}
    function current(){var r=rows();for(var k=0;k<r.length;k++){if(r[k].classList.contains('sel'))return k;}return 0;}
    function pick(i){var r=rows();if(!r.length)return;i=Math.max(0,Math.min(r.length-1,i));
      r.forEach(function(e,k){e.classList.toggle('sel',k===i);});if(el&&el.xf)el.xf(i);
      var l=r[i].parentNode, top=r[i].offsetTop, bottom=top+r[i].offsetHeight;
      if(top<l.scrollTop)l.scrollTop=top;else if(bottom>l.scrollTop+l.clientHeight)l.scrollTop=bottom-l.clientHeight;}
    if(ref.s){var ctx=byId[ref.s], s=D.steps[ctx.paths[ref.p]];
      var stay=function(){};
      el=stepBox(s,ref.i||0,pick,{'Cancel':stay,'Back':stay,'*':function(){goExplorer(ref.s,ref.p,current());}});}
    else el=dialogBox(D.dialogs[ref.d],true);
    box.appendChild(el);
    box.addEventListener('keydown',function(e){
      if((e.key==='ArrowDown'||e.key==='ArrowUp')&&rows().length){pick(current()+(e.key==='ArrowDown'?1:-1));e.preventDefault();e.stopPropagation();}
      else if(e.key==='Enter'&&ref.s&&e.target===box){goExplorer(ref.s,ref.p,current());e.preventDefault();}
    });
    var switches=[].slice.call(fig.querySelectorAll('.lp button'));
    switches.forEach(function(b){b.addEventListener('click',function(){
      fig.classList.toggle('photo',b.getAttribute('data-v')==='photo');
      switches.forEach(function(o){o.classList.toggle('on',o===b);o.setAttribute('aria-pressed',o===b?'true':'false');});});});
  }
  [].forEach.call(document.querySelectorAll('.dlg.live'),function(f){Live(f);});
  // --- live menus (chapters 1 and 3): the rows of a captured tmux menu, rose under the pointer or Up and Down
  [].forEach.call(document.querySelectorAll('pre.term.live'),function(pre){
    var rows=[].slice.call(pre.querySelectorAll('.mr:not(.dim)')), at=-1, fig=pre.closest('figure');
    var note=fig&&fig.nextElementSibling&&fig.nextElementSibling.classList.contains('mnote')?fig.nextElementSibling:null;
    function mark(i){at=i;rows.forEach(function(r,k){r.classList.toggle('on',k===i);});}
    function act(r){var go=r.getAttribute('data-go');
      if(go){var g=go.split(' ');goExplorer(g[0],'.',+g[1]);}
      else if(note){note.textContent=r.getAttribute('data-says')||'';}}
    rows.forEach(function(r,i){r.addEventListener('mouseenter',function(){mark(i);});
      r.addEventListener('click',function(){mark(i);act(r);});});
    pre.addEventListener('mouseleave',function(){mark(-1);});
    pre.addEventListener('keydown',function(e){
      if(e.key==='ArrowDown'||e.key==='ArrowUp'){var d=e.key==='ArrowDown'?1:-1;
        mark(at<0?(d>0?0:rows.length-1):(at+d+rows.length)%rows.length);e.preventDefault();e.stopPropagation();}
      else if(e.key==='Enter'&&at>=0){act(rows[at]);e.preventDefault();}
    });
  });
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
