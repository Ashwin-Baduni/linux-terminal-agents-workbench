#!/usr/bin/env python3
"""The right-click menus in a real tmux client: right-click and click rows exactly as the mouse does.

Run: tests/run.py menu-live   (about a minute; needs uv, which supplies pyte:
     uv run --with pyte python tests/workspace/test_menu_live.py)
MENU_TEST_CONF=<tmux config> tests a config before it is installed (default: the installed one).
MENU_TEST_CONTROL=<a workspace-control> tests copies of workspace.py and menu.py: the right-click and the first
list's rows run it instead of ~/.local/bin/workspace-control.
Dialogs and agent-pair join are stand-ins that record what they were asked; nothing real starts.
"""
import json
import os
from pathlib import Path
import shlex
import re
import shutil
import subprocess
import sys
import tempfile
import time
import unittest
import uuid

sys.path.insert(0, str(Path(__file__).resolve().parent))
from menu_harness import Client  # noqa: E402
from test_open_path import agent_wrap, claude_line  # noqa: E402
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import support  # noqa: E402

HOME = support.home()   # the staged home, never the real one
CONF = Path(os.environ.get('MENU_TEST_CONF', HOME / '.config/tmux/workspace.conf'))
CONTROL = os.environ.get('MENU_TEST_CONTROL', '')
PAIR = HOME / '.local/bin/agent-pair'
# Whether the menu under test has Pair four agents switched on (MENU_UNDER_TEST: a copy, as in test_menu.py).
_menu = support.load_menu(os.environ.get('MENU_UNDER_TEST', HOME / '.local/share/workspace/menu.py'), 'menu_for_live')
FOUR_AGENTS_ON = bool(getattr(_menu, 'FOUR_AGENTS_ON', False))


class LiveMenu(unittest.TestCase):
    WRAP_WIDTH = 51   # the narrow pane of the wrapped-path test

    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix='menu-live-'))
        self.socket = 'menu-live-' + uuid.uuid4().hex[:8]
        self.bin = self.tmp / 'bin'
        self.bin.mkdir()
        self.calls = self.tmp / 'calls.jsonl'
        record = (f'import json, sys\nwith open({str(self.calls)!r}, "a") as f:\n'
                  f'    f.write(json.dumps([__file__.rsplit("/", 1)[-1]] + sys.argv[1:]) + "\\n")\n')
        # The stand-in dialog picks the next row from choices.txt, as a click on it would (Back = the Back button).
        self.choices = self.tmp / 'choices.txt'
        (self.bin / 'zenity').write_text('#!/usr/bin/env python3\n' + record + f'''
from pathlib import Path
if "--forms" in sys.argv:
    print("Do the thing")
    sys.exit(0)
if "--list" not in sys.argv:
    sys.exit(1)
script = Path({str(self.choices)!r})
wanted = script.read_text().splitlines() if script.exists() else []
if not wanted:
    sys.exit(1)
script.write_text("".join(line + "\\n" for line in wanted[1:]))
choice = wanted[0]
if choice == "Back":
    print("Back")
    sys.exit(1)
values = [a for a in sys.argv[1:] if not a.startswith("--")]
rows = dict(zip(values[1::2], values[0::2]))
clean = lambda label: label.replace("✓ ", "").strip().removesuffix("")
match = next((key for label, key in rows.items() if clean(label) == clean(choice)), None)
if match is None:
    sys.exit(1)
print(match)
''')
        (self.bin / 'agent-chain').write_text('#!/usr/bin/env python3\n' + record)
        # The task comes in a file that is gone after the call: the record keeps its words in the path's place.
        (self.bin / 'agent-pair').write_text('#!/usr/bin/env python3\nimport sys\nif "--task-file" in sys.argv:\n'
                                             '    at = sys.argv.index("--task-file") + 1\n'
                                             '    sys.argv[at] = open(sys.argv[at]).read()\n' + record +
                                             f'import os\nif sys.argv[1] != "join":\n'
                                             f'    os.execv(sys.executable, [sys.executable, {str(PAIR)!r}] + sys.argv[1:])\n')
        for tool in ('zenity', 'agent-chain', 'agent-pair'):
            (self.bin / tool).chmod(0o755)
        self.env = {k: v for k, v in os.environ.items() if k not in ('TMUX', 'TMUX_PANE', 'DISPLAY', 'WAYLAND_DISPLAY')}
        # The steps' own dialog (listbox.py, tested in test_listbox.py) is left out here: the stand-in zenity above
        # stands for every list, so these tests follow the menu's flow (2026-12-12).
        self.env['WORKSPACE_LISTBOX'] = str(self.tmp / 'no-listbox.py')
        self.env.update(HOME=str(HOME), WORKSPACE_TMUX_SOCKET=self.socket, AGENT_PAIR_STATE=str(self.tmp / 'pair-state'),
                        WORKSPACE_STATE_DIR=str(self.tmp / 'ws-state'), WORKSPACE_AGENT_CHAIN=str(self.bin / 'agent-chain'),
                        WORKSPACE_AGENT_PAIR=str(self.bin / 'agent-pair'), PATH=str(self.bin) + ':' + os.environ['PATH'])
        self.conf = CONF
        if CONTROL:
            self.env['WORKSPACE_CONTROL'] = CONTROL
            self.conf = self.tmp / 'workspace.conf'
            self.conf.write_text(CONF.read_text().replace('$HOME/.local/bin/workspace-control', CONTROL))
        self.client = None

    def tearDown(self):
        if self.client:
            self.client.close()
        subprocess.run(['tmux', '-L', self.socket, 'kill-server'], capture_output=True)
        self.stop_leftovers()
        shutil.rmtree(self.tmp, ignore_errors=True)

    def stop_leftovers(self):
        """End every process this test started that is still running (a menu step, a dialog): left alive, one outlived
        its stand-in zenity and opened the real one, with an error, on the real screen (found 2026-12-12)."""
        marker = ('WORKSPACE_TMUX_SOCKET=' + self.socket).encode()
        for entry in Path('/proc').iterdir():
            if not entry.name.isdigit() or int(entry.name) == os.getpid():
                continue
            try:
                if marker in (entry / 'environ').read_bytes().split(b'\0'):
                    os.kill(int(entry.name), 15)
            except (OSError, ValueError):
                pass

    def tmux(self, *args):
        return subprocess.run(['tmux', '-L', self.socket, *args], capture_output=True, text=True, env=self.env,
                              stdin=subprocess.DEVNULL).stdout.strip()

    def start(self, agents=4, cols=160, rows=48):
        fake = lambda kind: 'bash -c ' + shlex.quote(f'exec -a {kind} sleep 100000')  # noqa: E731
        kinds = ['claude', 'codex'] * 4
        commands = [fake(kinds[i]) for i in range(agents)] or ['bash --norc']
        subprocess.run(['tmux', '-L', self.socket, '-f', str(self.conf), 'new-session', '-d', '-s', 'w', '-x', str(cols),
                        '-y', str(rows), '-c', str(self.tmp), commands[0]], env=self.env, check=True,
                       stdin=subprocess.DEVNULL, capture_output=True)
        for command in commands[1:]:
            self.tmux('split-window', '-t', 'w', '-c', str(self.tmp), command)
            self.tmux('select-layout', '-t', 'w', 'tiled')
        self.panes = self.tmux('list-panes', '-t', 'w', '-F', '#{pane_id}').split()
        for number, pane in enumerate(self.panes, 1):
            self.tmux('set-option', '-p', '-t', pane, '@name', f'Agent {number}')
        self.client = Client(self.socket, 'w', cols=cols, rows=rows, env=self.env)
        time.sleep(1.0)

    def pane_box(self, pane):
        left, top, width, height = map(int, self.tmux('display-message', '-p', '-t', pane,
                                                     '#{pane_left} #{pane_top} #{pane_width} #{pane_height}').split())
        return left, top, width, height

    def right_click(self, pane=None, dx=10, dy=4):
        left, top, _, _ = self.pane_box(pane or self.panes[0])
        self.client.right_click(left + dx, top + dy)
        return left + dx, top + dy

    def calls_of(self, tool):
        if not self.calls.exists():
            return []
        return [c[1:] for c in map(json.loads, self.calls.read_text().splitlines()) if c[0] == tool]

    def wait_call(self, tool, timeout=8, command=None):
        """The calls of tool once there is one (with command as its first argument, when given)."""
        deadline = time.monotonic() + timeout
        while time.monotonic() < deadline:
            found = self.calls_of(tool)
            if found and (command is None or any(c[:1] == [command] for c in found)):
                return found
            time.sleep(0.1)
        self.fail(f'{tool} was not called; screen:\n{self.client.text()}')

    def see(self, label, timeout=6):
        self.assertTrue(self.client.wait_for(label, timeout), f'{label!r} not shown:\n{self.client.text()}')

    def script(self, *choices):
        self.choices.write_text(''.join(c + '\n' for c in choices))

    def lists(self):
        return [c for c in self.calls_of('zenity') if '--list' in c]

    def wait_lists(self, count, timeout=8):
        deadline = time.monotonic() + timeout
        while time.monotonic() < deadline and len(self.lists()) < count:
            time.sleep(0.1)
        found = self.lists()
        self.assertGreaterEqual(len(found), count, f'only {len(found)} dialogs: {found}')
        return found

    def test_first_list_opens_at_the_click_and_its_steps_are_centred_dialogs(self):
        self.start(agents=2)
        x, y = self.right_click()
        self.see('Pairing agents')
        self.see('Close pane')
        title_row = next(i for i, line in enumerate(self.client.lines()) if '╭' in line and 'Agent 1' in line)
        self.assertEqual(title_row, y, 'the first list opens at the click')
        # Split's box is the first one: nothing leads from it back to the list. Split Right adds a pane.
        self.script('Right')
        self.client.click_label('Split')
        dialog = self.wait_lists(1)[0]
        self.assertIn('--title=Split', dialog)
        self.assertNotIn('--extra-button=Back', dialog)
        self.assertEqual([a for a in dialog if not a.startswith('--')][1::2], ['Left', 'Right', 'Up', 'Down'])
        deadline = time.monotonic() + 6
        while time.monotonic() < deadline and len(self.tmux('list-panes', '-t', 'w', '-F', '#{pane_id}').split()) < 3:
            time.sleep(0.1)
        self.assertIn('Agent 3', self.tmux('list-panes', '-t', 'w', '-F', '#{@name}').split('\n'))

    @unittest.skipUnless(FOUR_AGENTS_ON, 'Pair four agents is dimmed until agent-pair runs four-agent relays '
                         "(menu.py's FOUR_AGENTS_ON, 2026-12-09); this runs once it is switched on.")
    def test_four_agent_steps_name_where_you_are_and_the_last_agent_becomes_the_coder(self):
        self.start(agents=4)
        self.script('Pair four agents', 'Agent 4 · Codex', 'Agent 2 · Codex', 'Agent 1 · Claude')
        self.right_click()
        self.client.click_label('Pairing agents')
        call = [c for c in self.wait_call('agent-pair', command='join') if c[0] == 'join'][0]
        p = self.panes
        self.assertEqual(call, ['join', '--task-file', 'Do the thing', '--orchestrator-pane', p[3], '--researcher-pane', p[1],
                                '--auditor-pane', p[0], '--coder-pane', p[2]])
        dialogs = self.lists()
        # The breadcrumb's role word is in its colour since 2026-12-12; the words are the same.
        self.assertIn('--text=Four agents / Orchestrator', [re.sub(r'<[^>]+>', '', a) for a in dialogs[1]])
        self.assertIn('#cba6f7', next(a for a in dialogs[1] if a.startswith('--text=')))
        self.assertIn('--text=Four agents / Researcher\nOrchestrator · Agent 4 · Codex',   # the step, then what is chosen
                      [re.sub(r'<[^>]+>', '', a) for a in dialogs[2]])
        self.assertIn('#6cf3dc', next(a for a in dialogs[2] if a.startswith('--text=')))
        researchers = [a for a in dialogs[2] if not a.startswith('--')][1::2]
        self.assertEqual(researchers, ['Agent 1 · Claude', 'Agent 2 · Codex', 'Agent 3 · Claude'])
        auditors = [a for a in dialogs[3] if not a.startswith('--')][1::2]
        self.assertEqual(auditors, ['Agent 1 · Claude', 'Agent 3 · Claude'])
        task_box = [c for c in self.calls_of('zenity') if '--forms' in c][0]
        self.assertIn('--title=Four agents · Task', task_box)

    def test_pair_four_agents_shows_dimmed_while_being_merged(self):
        if FOUR_AGENTS_ON:
            self.skipTest('Pair four agents is switched on')
        self.start(agents=4)
        self.script('Back')
        self.right_click()
        self.client.click_label('Pairing agents')
        dialog = self.wait_lists(1)[0]
        self.assertIn('Not here: Pair four agents (being merged)', ' '.join(dialog))
        self.assertNotIn('Pair four agents', [a for a in dialog if not a.startswith('--')][1::2])

    def relay_folder(self, parent, config, status):
        relay = self.tmp / 'pair-state' / parent / 'r1'
        relay.mkdir(parents=True)
        (relay / 'status.json').write_text(json.dumps(status))
        (relay / 'config.json').write_text(json.dumps(config))
        for pane in self.panes:
            self.tmux('set-option', '-p', '-t', pane, '@pair_dir', str(relay))
        return relay

    def test_four_agent_relay_controls_are_relay_n_and_call_agent_pair(self):
        self.start(agents=4)
        relay = self.relay_folder('pairs', {'shape': 'four', 'number': 2, 'joined': True,
                                            'order': ['orchestrator', 'researcher', 'auditor', 'coder'],
                                            'panes': dict(zip(['orchestrator', 'researcher', 'auditor', 'coder'],
                                                              self.panes))},
                                  {'mode': 'running', 'question': {'text': 'Which GPU?'}})
        self.script('Relay 2 controls', 'Pause relay')
        self.right_click()
        self.client.click_label('Close pane')
        self.assertIn(['pause', str(relay)], self.wait_call('agent-pair'))
        dialogs = self.lists()
        self.assertEqual([a for a in dialogs[0] if not a.startswith('--')][1::2], ['Relay 2 controls', 'Close anyway'])
        self.assertIn('--title=Relay 2', dialogs[1])
        said = next(a for a in dialogs[1] if a.startswith('--text='))   # the heading says it once; no question before it
        self.assertEqual(re.sub(r'<[^>]+>', '', said), '--text=\u200c')
        self.assertEqual([a for a in dialogs[1] if not a.startswith('--')][1::2],
                         ["Answer the orchestrator's question", 'Status', 'Pause relay', 'Read', 'Strip', 'End'])
        for dialog in dialogs:
            self.assertNotIn('chain', ' '.join(dialog).lower())
            for mark in ('›', '→'):
                self.assertNotIn(mark, ' '.join(dialog))
        self.assertEqual(self.calls_of('agent-chain'), [])

    def test_legacy_four_agent_relay_controls_still_call_agent_chain(self):
        self.start(agents=4)
        relay = self.relay_folder('chains', {'members': {}}, {'mode': 'running', 'paused': True})
        self.script('Relay controls', 'Resume relay')
        self.right_click()
        self.client.click_label('Close pane')
        self.assertEqual(self.wait_call('agent-chain'), [['resume', str(relay)]])
        dialogs = self.lists()
        self.assertEqual([a for a in dialogs[0] if not a.startswith('--')][1::2], ['Relay controls', 'Close anyway'])
        self.assertNotIn('chain', ' '.join(dialogs[1]).lower())

    def test_back_steps_back_one_dialog(self):
        self.start(agents=4)
        self.script('Pair two agents', 'Agent 2 · Codex', 'Back', 'Agent 3 · Claude', 'Agent 1 · Claude')
        self.right_click()
        self.client.click_label('Pairing agents')
        joins = [c for c in self.wait_call('agent-pair', command='join') if c[0] == 'join']
        self.assertEqual(joins[0], ['join', '--task-file', 'Do the thing', '--orchestrator-pane', self.panes[2],
                                    '--coder-pane', self.panes[0]])

    def test_pair_with_a_new_agent_asks_only_claude_or_codex(self):
        """A new agent is Claude or Codex; no model or effort step."""
        self.start(agents=2)
        self.script('Pair two agents', 'Agent 1 · Claude', 'New agent', 'Codex')
        self.right_click()
        self.client.click_label('Pairing agents')
        joins = [c for c in self.wait_call('agent-pair', command='join') if c[0] == 'join']
        self.assertEqual(joins[0], ['join', '--task-file', 'Do the thing', '--orchestrator-pane', self.panes[0],
                                    '--coder', 'codex'])
        # The relay's model lists come from its own command, not from loading its file.
        self.assertIn(['models', '--json'], self.calls_of('agent-pair'))

    def test_open_names_a_clicked_path_with_spaces(self):
        folder = self.tmp / 'Fresh entrance crowds'
        folder.mkdir()
        (folder / 'REPORT.md').write_text('# report\n')
        shown = shlex.quote(f'printf "see {folder}/REPORT.md now\\n"; exec sleep 100000')
        subprocess.run(['tmux', '-L', self.socket, '-f', str(self.conf), 'new-session', '-d', '-s', 'w', '-x', '160', '-y', '48',
                        '-c', str(self.tmp), 'bash --norc -c ' + shown], env=self.env, check=True,
                       stdin=subprocess.DEVNULL, capture_output=True)
        self.panes = self.tmux('list-panes', '-t', 'w', '-F', '#{pane_id}').split()
        self.client = Client(self.socket, 'w', env=self.env)
        self.assertTrue(self.client.wait_for('REPORT.md now', 5))
        x, y = self.client.find('crowds/REPORT.md')
        self.client.right_click(x + 3, y)
        self.see('Open REPORT.md')

    def diagnose(self, pane, ctx):
        """What a failed right-click had to go on: the binding in force, the pane's click options, its rows, and the
        first list's own run with its error shown (the binding runs it with output dropped)."""
        options = self.tmux('display-message', '-p', '-t', pane, '#{@clicked}|#{@clicked_x}|#{@clicked_y}|'
                                                                 '#{@clicked_target}|#{pane_width}|#{scroll_position}')
        control = CONTROL or str(HOME / '.local/bin/workspace-control')
        run = subprocess.run([control, 'menu', pane, ctx, '.'], capture_output=True, text=True, env=self.env,
                             stdin=subprocess.DEVNULL, timeout=20)
        return (f"binding: {self.tmux('list-keys', '-T', 'root', 'MouseDown3Pane')}\n"
                f"options (word|x|y|target|width|scroll): {options}\n"
                f"rows: {self.tmux('capture-pane', '-p', '-t', pane)!r}\n"
                f"first list run by hand: exit {run.returncode}; stderr {run.stderr[-800:]!r}\n"
                f"screen:\n{self.client.text()}")

    def test_open_names_and_opens_a_path_the_pane_wrapped(self):
        """Each half of a path the pane wrapped is clicked on its own row, and each click stores the whole path and
        opens it (decision: wrapped-path-open; the halves have text of their own, so a click on the second half cannot
        land on the first row, as it once could)."""
        deck = self.tmp / 'docs' / ('views-' + 'k' * 30 + 'q' * 20) / 'index.html'
        deck.parent.mkdir(parents=True)
        deck.write_text('<p>deck</p>\n')
        rel, width = str(deck.relative_to(self.tmp)), self.WRAP_WIDTH
        self.assertGreaterEqual(len(rel), 70)
        first, rest = rel[:width - 2], rel[width - 2:]   # an agent's own wrap: the first line runs to the edge
        self.assertNotIn(rest[:12], first)               # the text clicked on the second row is on no other row
        (self.bin / 'xdg-open').write_text((self.bin / 'agent-chain').read_text())   # records its call, opens nothing
        (self.bin / 'xdg-open').chmod(0o755)
        ready = self.tmp / 'width-set'       # the path is printed once the pane has its width
        shown = shlex.quote(f'while [ ! -e {shlex.quote(str(ready))} ]; do sleep 0.1; done; '
                            f'printf "  %s\\n  %s\\n" {shlex.quote(first)} {shlex.quote(rest)}; exec sleep 100000')
        # A narrow pane beside a wide one, in a window of the usual size (a client as narrow as the pane has no room
        # for the first list).
        subprocess.run(['tmux', '-L', self.socket, '-f', str(self.conf), 'new-session', '-d', '-s', 'w', '-x', '160',
                        '-y', '48', '-c', str(self.tmp), 'bash --norc -c "exec sleep 100000"'], env=self.env, check=True,
                       stdin=subprocess.DEVNULL, capture_output=True)
        self.tmux('split-window', '-h', '-l', str(width), '-t', 'w', '-c', str(self.tmp), 'bash --norc -c ' + shown)
        self.panes = [self.tmux('display-message', '-p', '-t', 'w', '#{pane_id}')]
        self.client = Client(self.socket, 'w', env=self.env)
        time.sleep(1.0)                                   # the client is attached: the window has its size
        self.tmux('resize-pane', '-t', self.panes[0], '-x', str(width))
        self.assertEqual(self.tmux('display-message', '-p', '-t', self.panes[0], '#{pane_width}'), str(width))
        ready.write_text('')
        self.assertTrue(self.client.wait_for(rest, 5), self.client.text())
        rows = []
        for half in (first, rest):
            x, y = self.client.find(half[:12])
            rows.append(y)
            self.client.right_click(x + 3, y)
            ctx = f"{self.tmux('list-clients', '-F', '#{client_name}').split()[0]},{x + 3},{y}"
            if not self.client.wait_for('Open index.html', 6):
                self.fail(f'the click on row {y} ({half[:12]!r}) showed no Open row\n' + self.diagnose(self.panes[0], ctx))
            stored = self.tmux('display-message', '-p', '-t', self.panes[0], '#{@clicked_target}')
            self.assertIn(str(deck), stored, f'row {y}')
            calls = len(self.calls_of('xdg-open'))
            self.client.click_label('Open index.html')
            deadline = time.monotonic() + 8
            while time.monotonic() < deadline and len(self.calls_of('xdg-open')) <= calls:
                time.sleep(0.1)
            opened = self.calls_of('xdg-open')
            self.assertGreater(len(opened), calls, f'row {y}: nothing was opened\n{self.client.text()}')
            self.assertEqual(Path(opened[-1][-1]).resolve(), deck.resolve(), f'row {y}')
        self.assertEqual(rows[1], rows[0] + 1, rows)      # two distinct rows of the pane, one under the other

    def narrow_pane(self, rows, width):
        """A pane of width columns beside a wide one that shows rows; xdg-open records its call and opens nothing."""
        (self.bin / 'xdg-open').write_text((self.bin / 'agent-chain').read_text())
        (self.bin / 'xdg-open').chmod(0o755)
        screen, ready = self.tmp / 'screen.txt', self.tmp / 'width-set'
        screen.write_text('\n'.join(rows) + '\n')
        shown = shlex.quote(f'while [ ! -e {shlex.quote(str(ready))} ]; do sleep 0.1; done; '
                            f'cat {shlex.quote(str(screen))}; exec sleep 100000')
        subprocess.run(['tmux', '-L', self.socket, '-f', str(self.conf), 'new-session', '-d', '-s', 'w', '-x', '160',
                        '-y', '48', '-c', str(self.tmp), 'bash --norc -c "exec sleep 100000"'], env=self.env, check=True,
                       stdin=subprocess.DEVNULL, capture_output=True)
        self.tmux('split-window', '-h', '-l', str(width), '-t', 'w', '-c', str(self.tmp), 'bash --norc -c ' + shown)
        self.panes = [self.tmux('display-message', '-p', '-t', 'w', '#{pane_id}')]
        self.client = Client(self.socket, 'w', env=self.env)
        time.sleep(1.0)
        self.tmux('resize-pane', '-t', self.panes[0], '-x', str(width))
        ready.write_text('')
        last = rows[-1].strip()
        self.assertTrue(self.client.wait_for(last, 5), self.client.text())

    def open_row(self, shown, label):
        """A right-click on the text shown, until the first list offers label."""
        x, y = self.client.find(shown)
        self.client.right_click(x + 1, y)
        ctx = f"{self.tmux('list-clients', '-F', '#{client_name}').split()[0]},{x + 1},{y}"
        if not self.client.wait_for(label, 8):
            self.fail(f'no {label!r} row\n' + self.diagnose(self.panes[0], ctx))

    def opened_by(self, label, before):
        self.client.click_label(label)
        deadline = time.monotonic() + 8
        while time.monotonic() < deadline and len(self.calls_of('xdg-open')) <= before:
            time.sleep(0.1)
        opened = self.calls_of('xdg-open')
        self.assertGreater(len(opened), before, f'nothing was opened\n{self.client.text()}')
        return Path(opened[-1][-1]).resolve()

    def test_open_reads_a_path_over_five_rows_of_a_narrow_pane(self):
        report = self.tmp / 'docs' / 'field-notes' / 'north-site' / 'drone-captures' / 'calibration-report.final.md'
        report.parent.mkdir(parents=True)
        report.write_text('x\n')
        rows, _ = agent_wrap('Saved as ' + str(report.relative_to(self.tmp)) + ' for you.', 22)
        self.assertEqual(rows.index('  report.final.md for'), 4, rows)          # the path is on five rows
        self.narrow_pane(rows, 22)
        self.open_row('drone-', 'Open calibr')
        self.assertEqual(self.opened_by('Open calibr', 0), report.resolve())

    def test_open_finds_a_bare_name_in_the_conversation_and_lists_several(self):
        deeper = self.tmp / 'drive' / 'deeper' / 'notes-final.md'
        older, newer = self.tmp / 'a' / 'results.csv', self.tmp / 'b' / 'results.csv'
        for path in (deeper, older, newer):
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text('x\n')
        talk = self.tmp / 'talk.jsonl'
        talk.write_text(''.join(claude_line(f'Wrote {path}.') + '\n' for path in (deeper, older, newer)))
        self.narrow_pane(['see notes-final.md', 'and results.csv', 'done'], 40)
        for name, value in (('@workspace_agent', 'claude'), ('@workspace_transcript', str(talk))):
            self.tmux('set-option', '-p', '-t', self.panes[0], name, value)
        self.open_row('notes-final.md', 'Open deeper/notes-final.md')
        self.assertEqual(self.opened_by('Open deeper/notes-final.md', 0), deeper.resolve())
        label = 'Open results.csv · 2 files'
        self.open_row('results.csv', label)
        self.script('Back')
        self.client.click_label(label)
        listed = self.wait_lists(1)[-1]
        self.assertEqual([a for a in listed if not a.startswith('--')][1::2], [str(newer.resolve()), str(older.resolve())])
        self.assertIn('--title=Open results.csv', listed)
        self.see('Close pane')                      # its Back: the first list again, nothing opened
        self.see(label)
        self.assertEqual(len(self.calls_of('xdg-open')), 1)
        # The pick, through the action the row runs: a first list reopened after a box takes no click under this
        # client, for Split's box as for this one, so the row is not clicked a second time here.
        self.script(str(older.resolve()))
        client = self.tmux('list-clients', '-F', '#{client_name}').split()[0]
        control = CONTROL or str(HOME / '.local/bin/workspace-control')
        done = subprocess.run([control, 'menu-do', self.panes[0], f'{client},1,1', 'open'], capture_output=True, text=True,
                              env=self.env, stdin=subprocess.DEVNULL, timeout=20)
        self.assertEqual(done.returncode, 0, done.stderr)
        deadline = time.monotonic() + 8
        while time.monotonic() < deadline and len(self.calls_of('xdg-open')) < 2:
            time.sleep(0.1)
        self.assertEqual(Path(self.calls_of('xdg-open')[-1][-1]).resolve(), older.resolve())

    def test_pc_power_ticks_the_setting_and_switches_it(self):
        self.start(agents=1)
        self.script('When all relays finish', 'Shut down the PC')
        self.right_click()
        self.client.click_label('Pairing agents')
        deadline = time.monotonic() + 8
        plan = {}
        while time.monotonic() < deadline and not plan.get('on'):
            try:
                plan = json.loads((self.tmp / 'pair-state' / 'shutdown.json').read_text())
            except (OSError, ValueError):
                pass
            time.sleep(0.1)
        self.assertTrue(plan.get('on'), 'the shutdown was not switched on')
        said = lambda listed: re.sub(r'<[^>]+>', '', next(a for a in listed if a.startswith('--text=')))
        self.assertIn('Now: the PC stays on.', said(self.lists()[1]))
        self.script('When all relays finish')
        time.sleep(0.5)
        self.right_click()
        self.client.click_label('Pairing agents')
        self.assertIn('Now: the PC shuts down when they finish.', said(self.wait_lists(4)[3]))

    def test_closing_a_relay_member_offers_its_controls(self):
        self.start(agents=2)
        relay = self.tmp / 'pair-state' / 'pairs' / 'p1'
        relay.mkdir(parents=True)
        (relay / 'status.json').write_text(json.dumps({'mode': 'running'}))
        (relay / 'config.json').write_text(json.dumps({'number': 1, 'joined': True}))
        self.tmux('set-option', '-p', '-t', self.panes[0], '@pair_dir', str(relay))
        self.script('Relay 1 controls')
        self.right_click()
        self.client.click_label('Close pane')
        dialogs = self.wait_lists(2)
        self.assertEqual([a for a in dialogs[0] if not a.startswith('--')][1::2], ['Relay 1 controls', 'Close anyway'])
        self.assertIn('Pause relay', dialogs[1])
        self.assertEqual(len(self.tmux('list-panes', '-t', 'w', '-F', '#{pane_id}').split()), 2, 'nothing was closed')


if __name__ == '__main__':
    unittest.main(verbosity=2)
