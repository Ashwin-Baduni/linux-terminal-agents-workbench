#!/usr/bin/env python3
"""The Workspace's and the relay's boxes, opened with made-up content, to be looked at (decision:
every-box-follows-the-answer-box).

  boxes.py list                        the boxes and what each should show
  boxes.py show ID                     opens the real box on this screen; walk through it as you like
  boxes.py capture FOLDER [ID ...]     photographs them on a virtual screen of its own, never on this one

The words and the steps are the product's own: each box is made by the real producer, staged from this checkout into a
scratch home. Everything behind a button is a stand-in that only prints what would have run, so no agent starts, no
pane closes, nothing is saved and no relay is touched. The scratch home is removed when the box is left.
"""
import argparse
import contextlib
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
import tempfile
import time

REPO = Path(__file__).resolve().parents[2]
SCREEN = (1280, 800)
# What no box may reach, whatever a producer does: a stand-in on PATH that only says it was called.
TRAPPED = ('tmux', 'agent-pair', 'agent-chain', 'workspace-control', 'claude', 'codex', 'xdg-open', 'gnome-text-editor',
           'meld', 'notify-send', 'systemctl', 'gsettings', 'wl-copy', 'xdg-terminal-exec', 'zenity')
TASK = ('Add a CSV and a PDF export to the reports page. Keep the column order of the table on screen, name each file '
        'after the report and its date, and leave the filters as they were set.\n\n'
        'Add a test for each column and one for an empty report.\n'
        'Write down which library the PDF uses and why it was chosen over the other one.\n\n') * 4
NOTE = ('The export works for all three report kinds. Two things to know before you merge:\n'
        '  1. the PDF library reads the whole table into memory, so a report over 100 000 rows takes about a minute;\n'
        '  2. the column order follows the screen, not the database.\n'
        'The test data is in tests/fixtures/reports/ and can be removed if you would rather not keep it.')


def stand_in_for(name):
    return lambda *args, **_kwargs: print(f'(nothing done) {name}', *[str(a) for a in args][:4], flush=True)


def done(out='', code=0):
    return subprocess.CompletedProcess([], code, out, '')


# --- inside the scratch home -----------------------------------------------------------------------------------------
class Boxes:
    """The producers, loaded from the staged home, and what stands in for everything behind them."""

    def __init__(self, home, answers=None, record=None):
        self.home, self.answers, self.record = home, answers, record
        sys.path[:0] = [str(home / '.local/share/workbench/lib/current'), str(home / '.local/share/workspace')]
        import menu
        from wb_relay import pickers
        from wb_workspace import actions, dialogs, files, restore
        self.menu, self.pickers, self.actions, self.dialogs = menu, pickers, actions, dialogs
        self.files, self.restore = files, restore
        self.project = home / 'projects' / 'site'
        self.project.mkdir(parents=True, exist_ok=True)
        if answers is not None:          # capture: scripted answers, and every box's request kept
            dialogs.own_dialog = self.scripted
            pickers.run_listbox = lambda _listbox, spec: self.scripted(spec)[1] or None
        menu.system.run_tool = self.tool
        self.ws = self.workspace()

    def scripted(self, spec):
        self.record.append(spec)
        action, key, fields = self.answers.pop(0) if self.answers else ('cancel', None, [])
        if spec.get('result') == 'structured':
            return (0 if action == 'ok' else 1), json.dumps({'action': action, 'key': key, 'fields': fields})
        said = [*spec.get('extra', []), spec.get('back')]
        return (0, key or '') if action == 'ok' else (1, action if action in said or action.startswith('unpin:') else '')

    def tool(self, args, **_kwargs):
        args = [str(a) for a in args]
        print('(nothing done) would run:', Path(args[0]).name, *[a if len(a) < 60 else a[:57] + '...' for a in args[1:]],
              flush=True)
        return ('Relay of three agents in ~/projects/site.\nRelay: running, the coder works on plan #2.\n'
                'orchestrator: waiting for the coder\nresearcher: holds nothing\ncoder: holds plan #2')

    def workspace(self):
        """The Workspace as the menu sees it: real boxes, stand-ins for every other call."""
        dialogs, run = self.dialogs, lambda *a, **k: done()

        class Workspace:
            SELF, SOCKET = 'workspace-control', 'boxes-never-opened'
            markup, markup_lines = staticmethod(dialogs.markup), staticmethod(dialogs.markup_lines)
            grey, themed = staticmethod(dialogs.grey), staticmethod(dialogs.themed)
            own_dialog = staticmethod(lambda spec: dialogs.own_dialog(spec))
            choose, dialog = staticmethod(dialogs.choose), staticmethod(dialogs.dialog)
            info, error = staticmethod(dialogs.info), staticmethod(dialogs.error)

            def tmux(self, *args, **_kwargs):
                return done('Workspace 3\n' if '#{@workspace_label}' in args else '')

            def records(self, *_args):
                return []

            def shell_idle(self, _pid):
                return True

            def new_agent_pane(self, *args):
                stand_in_for('a new agent pane')(*args)
                return '%90'

            @contextlib.contextmanager
            def agent_name_lock(self):
                yield

            def next_agent_name(self, _pane):
                return 'Agent 7'

            def __getattr__(self, name):
                return stand_in_for(name)
        ws = Workspace()
        ws.run = run
        return ws

    # --- made-up facts ---------------------------------------------------------------------------------------------
    def facts(self, names=('Agent 1', 'Agent 2', 'Agent 3', 'Agent 4'), relay=None, kind='agent'):
        kinds = ['claude', 'codex']
        agents = [{'pane': f'%{i + 1}', 'name': name, 'agent': kinds[i % 2], 'window': '@1', 'window_name': 'work',
                   'busy': False, 'in_relay': False, 'at': (1, 80 * (i % 2), 22 * (i // 2))}
                  for i, name in enumerate(names)]
        return {'pane': '%1', 'name': names[0], 'kind': kind, 'agent': 'claude', 'command': 'claude', 'busy': False,
                'cwd': str(self.project), 'root': str(self.project), 'window': '@1', 'session': '$1', 'zoomed': False,
                'window_panes': len(names), 'work_panes': len(names), 'free': [] if relay else agents,
                'all_agents': agents, 'windows': [{'id': '@1', 'label': '1 · work'}], 'relay': relay,
                'power': {'on': False, 'due': None}, 'directory_open': False,
                'neighbours': {'left': None, 'right': '%2', 'up': None, 'down': '%3'}, 'git': True, 'open': '',
                'models': {'claude': [], 'codex': []}, 'me': {'pane_pid': '1'}}

    def walk(self, facts, path):
        self.menu.facts.gather = lambda *_a, **_k: facts
        self.menu.dialogs(self.ws, facts['pane'], 'client,1,1', path)

    def relay(self, notes=(), questions=(), status=None, shape='three', joined=True):
        folder = self.home / '.local/state/agent-pair/pairs/sample'
        folder.mkdir(parents=True, exist_ok=True)
        now = time.time()
        config = {'number': 1, 'shape': shape, 'joined': joined, 'folder': str(self.project), 'relay_pane': '%9',
                  'roles': {'orchestrator': {'name': 'Agent 2'}, 'researcher': {'name': 'Agent 3'},
                            'coder': {'name': 'Agent 1'}}}
        asked = [{'id': n + 1, 'by': by, 'text': text, 'blocking': blocking, 'asked': now - 3600 + 60 * n,
                  **extra} for n, (by, text, blocking, extra) in enumerate(questions)]
        (folder / 'config.json').write_text(json.dumps(config))
        (folder / 'status.json').write_text(json.dumps({'mode': 'running', 'relay_id': 'sample', **(status or {}),
                                                        'questions': [q for q in asked if 'outcome' not in q]}))
        (folder / 'questions.json').write_text(json.dumps({'relay': 'sample', 'questions': [
            {'outcome': 'open', **q} for q in asked]}))
        (folder / 'notes.md').write_text(''.join(
            f'- {time.strftime("%Y-%m-%d %H:%M", time.localtime(now - 600 * n))} · {who}: '
            + text.replace('\n', '\n  ') + '\n' for n, (who, text) in reversed(list(enumerate(notes)))))  # oldest first
        return {**self.menu.relay_facts(folder), 'workspace': 'Workspace 3'}   # as gather reads it

    # --- the boxes ---------------------------------------------------------------------------------------------------
    def new_conversation(self):
        self.walk(self.facts(), 'agents')

    def task(self):
        self.walk(self.facts(('Reviewer', 'Agent 2', 'Reviewer', 'Agent 4')), 'pairing')   # no role is forced

    def close_pane(self):
        self.walk(self.facts(), 'close')

    def long_note(self):
        notes = [('Coder', NOTE + '\n\n' + NOTE), ('Researcher', 'Checked the library’s licence: it allows this use.'),
                 *[('Coder', f'Step {n} of the export is done and its test passes.') for n in range(9, 0, -1)]]
        self.menu.notes_box(self.ws, self.relay(notes=notes))

    def questions(self):
        asked = [('coder', 'Which date format should the file name carry?', False,
                  {'outcome': 'settled by its asker', 'reason': 'The one the table already uses.'}),
                 ('researcher', NOTE + '\n\nShould the old export button stay until the new one has been used for a week?',
                  False, {}),
                 ('orchestrator', 'May the test data stay in the repository?', True, {})]
        self.menu.questions_box(self.ws, self.relay(questions=asked))

    def relay_controls(self):
        relay = self.relay(notes=[('Coder', 'The export is ready to try.')],
                           questions=[('orchestrator', 'May the test data stay in the repository?', True, {})],
                           status={'mode': 'waiting', 'reason': 'needs you', 'protocol': 4, 'release': 'v4.3.2'})
        self.walk(self.facts(relay=relay), 'relay')

    def status(self):
        self.menu.relay_action(self.ws, {'relay': self.relay(), 'pane': '%1'}, 'status')

    def refused_answer(self):
        relay = self.relay()
        self.menu.keep_words(self.ws, relay, 1, 'Keep it, but move it into tests/fixtures/ with the other samples.\n\n'
                             'And say in the README that the numbers are made up.', 'Q1 is no longer open.')

    def workspaces(self):
        folder = str(self.project)
        far = self.home / 'work/clients/example-company/reporting/quarterly-exports-and-dashboards'
        rows = [('session:$1', 'site', self.dialogs.active_label('Workspace 1'), '~/projects'),
                ('saved:b', 'quarterly-exports-and-dashboards', self.dialogs.last_used(time.time() - 3600),
                 '~/' + str(far.parent.relative_to(self.home))),
                ('saved:c', 'notes', self.dialogs.last_used(time.time() - 200000), '~/Documents')]
        selections = {row[0]: {'folder': folder, 'key': row[0]} for row in rows}
        pins = {'pinned': {'saved:c'}, 'eligible': {row[0] for row in rows}, 'problem': ''}

        def change(key, pin, agreed=None):
            if pin:
                pins['pinned'].add('saved:' + key.removeprefix('saved:'))
                return 'done', []
            if agreed is None:
                return 'ask', [{'key': key, 'folder': folder, 'closed': time.time() - 200000}]
            pins['pinned'].discard(key)
            return 'done', []
        self.restore.workspace_list = lambda: (rows, selections, pins)
        self.restore.change_pin = change
        self.restore.catalog = lambda: {'projects': [{'path': folder}, {'path': str(self.home)}]}
        self.restore.pick_folder = stand_in_for('the folder chooser')
        print('(nothing done) chosen:', self.restore.picker(), flush=True)

    def search(self):
        lines = [('reports/export.py', 14, 'def export(report, kind, filters=None, columns=None, file_name=None):'),
                 ('reports/templates/quarterly/summary-with-totals-by-region-and-product.html', 203,
                  '<a class="button export" href="/reports/{{ report.id }}/export?kind=pdf&amp;filters={{ filters }}">'),
                 ('tests/test_export.py', 8, 'from reports.export import export')]
        found = '\n'.join(json.dumps({'type': 'match', 'data': {'path': {'text': name}, 'line_number': number,
                                                               'lines': {'text': text}}}) for name, number, text in lines)
        self.files.pane = lambda _target: {'root': str(self.project)}
        self.files.run = lambda *_a, **_k: done(found)
        self.files.open_file = stand_in_for('open')
        self.files.find_file('%1', content=True)

    def new_pair_window(self):
        print('(nothing done) starts with:', self.pickers.start_dialog(str(self.project)), flush=True)

    def power(self):
        self.walk(self.facts(), 'power')

    def pick(self, path):
        """One final row of the menu, on made-up facts."""
        facts = self.facts()
        self.menu.facts.gather = lambda *_a, **_k: facts
        self.menu.do(self.ws, facts['pane'], 'client,1,1', path)

    def rename_pane(self):
        self.pick('rename')

    def answer(self):
        words = 'May the test data stay in the repository?'
        relay = self.relay(questions=[('orchestrator', words, True, {})], status={'question': {'text': words}})
        facts = self.facts(relay=relay)
        self.menu.facts.gather = lambda *_a, **_k: facts
        self.menu.do(self.ws, facts['pane'], 'client,1,1', 'relay/answer')

    def end_relay(self):
        self.walk(self.facts(relay=self.relay(joined=False)), 'relay/end')

    def unpair(self):
        self.walk(self.facts(relay=self.relay()), 'relay/end')

    def error(self):
        self.dialogs.error('That name already exists.')

    def find_file(self):
        names = ['reports/export.py', 'reports/templates/quarterly/summary-with-totals-by-region-and-product.html']
        self.files.pane = lambda _target: {'root': str(self.project)}
        self.files.run = lambda *_a, **_k: done('\n'.join(names))
        self.files.open_file = stand_in_for('open')
        self.files.find_file('%1')

    def search_output(self):
        self.files.output_text = lambda _target: ('Running the export tests.\n12 passed, 1 failed: test_export_keeps_the_column_order\n'
                                                 'The export writes the columns in the database order.\n')
        self.files.STATE = self.home / '.local/state/workspace'
        self.files.open_file = stand_in_for('open')
        self.files.pane_output('%1', 'search')

    def new_branch(self):
        self.files.git_root = lambda _target: self.project
        self.files.worktree('%1')

    def directory(self):
        chosen = self.project / 'reports' / 'export.py'
        chosen.parent.mkdir(parents=True, exist_ok=True)
        chosen.touch()
        self.actions.pane = lambda _target: {'window': '@1'}
        self.actions.panes = lambda _window: [{'pane_id': '%1', '@name': 'Agent 1', 'pane_current_command': 'claude'},
                                              {'pane_id': '%2', '@name': '', 'pane_current_command': 'bash'}]
        for name in ('tmux', 'run', 'preview', 'find_file', 'review'):
            setattr(self.actions, name, stand_in_for(name))
        self.actions.sidebar(str(self.project), str(chosen), '%1', 'sample')


# ID: (method, what it should show, answers that walk it for the camera)
OK = ('ok', '0', [])
BOXES = {
    'new-conversation': ('new_conversation', 'Agents (Cancel · Choose), then New conversation (Back · Start): one '
                         'heading "Agents / New conversation", Claude and Codex.', [('ok', '0', [])]),
    'task': ('task', 'Choose "Pair three agents". Two agents are named "Reviewer" and told apart by where they are; '
             'the Task box grows as you type, and Back keeps the words.',
             [('ok', '1', []), OK, OK, OK, ('Back', None, [TASK]), OK]),
    'close-pane': ('close_pane', 'Two named buttons; neither is the default, so Enter does not close.', []),
    'long-note': ('long_note', 'A long note read to its end by scrolling; Close stays in view.', []),
    'questions': ('questions', 'Every question and how it ended, newest first, scrolling; Close.', []),
    'workspaces': ('workspaces', 'No sentences above the list; a cut row is shown in full under it. Unpin the starred '
                   'row to see "Keep pinned · Unpin".', []),
    'search': ('search', 'First "Search inside files" with one field, then the results with the chosen row in full; '
               'Back returns to the field with the words.', [('ok', 'export', []), ('Back', None, [])]),
    'relay-controls': ('relay_controls', 'What waits for you first; the release last, quiet.', []),
    'status': ('status', 'The same reader as the notes, with the relay\'s status in it; Close.', []),
    'refused-answer': ('refused_answer', 'The draft in a frame, to read and select, with no way to send it.', []),
    'new-pair-window': ('new_pair_window', 'Three steps: Orchestrator, Coder, Task; Back keeps choices and task.',
                        [('ok', 'Codex', []), ('ok', 'Claude', []), ('Back', None, [TASK]), ('ok', 'Claude', [])]),
    'power': ('power', 'The present state, then Cancel · Shut down the PC (Back in place of Cancel when reached by a walk).', []),
    'directory': ('directory', 'The actions for a chosen file, its path above them.', []),
    'rename-file': ('directory', 'The new name, the old one in the field.', [('ok', 'rename', [])]),
    'new-folder': ('directory', 'The new folder\'s name, the folder it goes into said under the heading.',
                   [('ok', 'mkdir', [])]),
    'paste-path': ('directory', 'The panes a path can be pasted into, the path above them.', [('ok', 'send', [])]),
    'rename-pane': ('rename_pane', 'The new name, the old one in the field.', []),
    'new-branch': ('new_branch', 'The name of a new branch in a folder of its own.', []),
    'find-file': ('find_file', '"Find file by name", then the files found, under what was typed.',
                  [('ok', 'export', [])]),
    'search-output': ('search_output', '"Search this pane’s output", then the matching lines, under what was typed.',
                      [('ok', 'export', [])]),
    'unpin': ('workspaces', 'Keep pinned · Unpin, after Unpin on the pinned row.', [('unpin:saved:c', None, [])]),
    'answer': ('answer', 'The answer box: the standard the others are held against.', []),
    'end-relay': ('end_relay', 'A relay that stops its agents asks first.', []),
    'unpair': ('unpair', 'A joined relay: the chats stay.', []),
    'error': ('error', 'One plain sentence and OK.', []),
}


def inside(box, capture_to, cancel=False):
    """Run one box's producer in the scratch home (HOME points at it); capture_to: keep the requests, answer them.
    cancel: answer the first box with Cancel (the producers' check)."""
    home = Path(os.environ['HOME'])
    method, _, answers = BOXES[box]
    if cancel:
        answers = []
    record = []
    boxes = Boxes(home, list(answers) if capture_to else None, record)
    getattr(boxes, method)()
    if capture_to:
        Path(capture_to).write_text(json.dumps(record))


# --- outside: the scratch home, the screen ----------------------------------------------------------------------------
@contextlib.contextmanager
def scratch_home():
    sys.path.insert(0, str(REPO))
    from installer.manifest import load
    from installer.stage import stage
    folder = Path(tempfile.mkdtemp(prefix='boxes_')).resolve()
    try:
        stage(folder / 'home', list(load(REPO).components))
        (folder / 'traps').mkdir()
        for name in TRAPPED:
            trap = folder / 'traps' / name
            trap.write_text(f'#!/bin/sh\necho "(nothing done) {name} $*" >&2\nexit 1\n')
            trap.chmod(0o755)
        yield folder
    finally:
        shutil.rmtree(folder, ignore_errors=True)


def environment(folder, **more):
    """The environment inside the scratch home: no tmux, no relay state and no settings of the real home are reachable
    through it."""
    env = {k: v for k, v in os.environ.items()
           if k not in ('TMUX', 'TMUX_PANE', 'AGENT_PAIR_STATE', 'WORKSPACE_STATE_DIR', 'XDG_STATE_HOME',
                        'XDG_DATA_HOME', 'XDG_CACHE_HOME')}
    home = folder / 'home'
    env.update(HOME=str(home), PATH=str(folder / 'traps') + os.pathsep + env['PATH'], PYTHONDONTWRITEBYTECODE='1',
               WORKSPACE_TMUX_SOCKET='boxes-never-opened', WORKSPACE_LISTBOX=str(home / '.local/share/workspace/listbox.py'),
               **more)
    return env


def show(box):
    config = os.environ.get('XDG_CONFIG_HOME') or str(Path.home() / '.config')   # the desktop's font and text size
    with scratch_home() as folder:
        return subprocess.run([sys.executable, str(Path(__file__).resolve()), '--inside', box],
                              env=environment(folder, XDG_CONFIG_HOME=config), check=False).returncode


@contextlib.contextmanager
def virtual_screen(folder):
    """An Xvfb of our own, on the number it picks; yields its DISPLAY name."""
    read, write = os.pipe()
    server = subprocess.Popen(['Xvfb', '-displayfd', str(write), '-screen', '0', f'{SCREEN[0]}x{SCREEN[1]}x24',
                               '-nolisten', 'tcp'], pass_fds=(write,), stdout=subprocess.DEVNULL,
                              stderr=subprocess.DEVNULL, env={**os.environ, 'XDG_RUNTIME_DIR': str(folder)})
    os.close(write)
    try:
        with os.fdopen(read) as said:
            yield ':' + said.readline().strip()
    finally:
        server.terminate()
        server.wait(10)


def photograph(spec, path, folder, display):
    runtime = folder / 'runtime'
    runtime.mkdir(mode=0o700, exist_ok=True)
    env = environment(folder, DISPLAY=display, GDK_BACKEND='x11', XDG_RUNTIME_DIR=str(runtime), NO_AT_BRIDGE='1',
                      XDG_CONFIG_HOME=str(folder / 'home/.local/share/workspace/dialog-theme'))
    env.pop('WAYLAND_DISPLAY', None)
    env.pop('DBUS_SESSION_BUS_ADDRESS', None)
    box = subprocess.Popen([sys.executable, str(folder / 'home/.local/share/workspace/listbox.py')], env=env, text=True,
                           stdin=subprocess.PIPE, stdout=subprocess.DEVNULL, stderr=subprocess.PIPE)
    try:
        box.stdin.write(json.dumps(spec))
        box.stdin.close()
        title = '^' + re.escape(spec.get('window_title') or 'Workspace') + '$'
        found = subprocess.run(['xdotool', 'search', '--sync', '--name', title, 'getwindowgeometry', '--shell'], env=env,
                               capture_output=True, text=True, timeout=20)
        at = dict(line.split('=', 1) for line in found.stdout.split() if '=' in line)
        time.sleep(1.5)
        crop = f"crop={at['WIDTH']}:{at['HEIGHT']}:{max(0, int(at['X']))}:{max(0, int(at['Y']))}"
        subprocess.run(['ffmpeg', '-loglevel', 'error', '-y', '-f', 'x11grab', '-video_size', f'{SCREEN[0]}x{SCREEN[1]}',
                        '-draw_mouse', '0', '-i', display, '-frames:v', '1', '-vf', crop, str(path)], env=env,
                       check=True, timeout=30)
    finally:
        box.kill()
        box.communicate()


def capture(out, wanted):
    out = Path(out).resolve()
    out.mkdir(parents=True, exist_ok=True)
    failed = []
    with scratch_home() as folder, virtual_screen(folder) as display:
        for box in wanted or list(BOXES):
            requests = folder / f'{box}.json'
            (folder / 'inside').mkdir(mode=0o700, exist_ok=True)
            env = environment(folder, WAYLAND_DISPLAY='no-screen', XDG_RUNTIME_DIR=str(folder / 'inside'))
            env.pop('DISPLAY', None)
            env.pop('DBUS_SESSION_BUS_ADDRESS', None)
            run = subprocess.run([sys.executable, str(Path(__file__).resolve()), '--inside', box, '--capture',
                                  str(requests)], env=env, capture_output=True, text=True, check=False, timeout=60)
            if run.returncode or not requests.is_file():
                failed.append(f'{box}: {run.stderr.strip()[-600:]}')
                continue
            for number, spec in enumerate(json.loads(requests.read_text()), 1):
                path = out / f'{box}-{number}.png'
                try:
                    photograph(spec, path, folder, display)
                    print(path)
                except (subprocess.SubprocessError, KeyError, OSError) as problem:
                    failed.append(f'{box}-{number}: {type(problem).__name__}: {problem}')
    for line in failed:
        print('FAILED', line, file=sys.stderr)
    return 1 if failed else 0


def main():
    if sys.argv[1:2] == ['--inside']:
        inside(sys.argv[2], sys.argv[4] if sys.argv[3:4] == ['--capture'] else None, '--cancel' in sys.argv[5:])
        return 0
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    commands = parser.add_subparsers(dest='command', required=True)
    commands.add_parser('list')
    commands.add_parser('show').add_argument('id', choices=list(BOXES))
    camera = commands.add_parser('capture')
    camera.add_argument('folder')
    camera.add_argument('ids', nargs='*', metavar='ID')
    args = parser.parse_args()
    if args.command == 'list':
        for box, (_, shows, _) in BOXES.items():
            print(f'{box:18} {shows}')
        return 0
    if args.command == 'show':
        return show(args.id)
    unknown = [box for box in args.ids if box not in BOXES]
    if unknown:
        parser.error('no such box: ' + ', '.join(unknown))
    return capture(args.folder, args.ids)


if __name__ == '__main__':
    sys.exit(main())
