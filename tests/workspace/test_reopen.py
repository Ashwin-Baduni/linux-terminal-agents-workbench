#!/usr/bin/env python3
"""Closing a workspace saves it; Open brings it back as it was. Real tmux on a private socket, stand-in agents,
a throwaway home folder: no tokens, and open Workspaces are not touched.

Run:  tests/run.py workspace        (about a minute; or run this file directly)
      WORKSPACE_PY=… AGENT_PAIR=… to test other copies.
"""
import json
import os
from pathlib import Path
import shlex
import shutil
import socket
import struct
import subprocess
import sys
import tempfile
import threading
import time
import unittest
from unittest import mock
import uuid

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import support  # noqa: E402
sys.path.insert(0, str(Path(__file__).resolve().parent))
import workspace_loader  # noqa: E402

STAGE = support.home()   # the staged home, never the real one
WORKSPACE_PY = Path(os.environ.get('WORKSPACE_PY', STAGE / '.local/share/workspace/workspace.py'))
AGENT_PAIR = Path(os.environ.get('AGENT_PAIR', STAGE / '.local/bin/agent-pair'))
CONF = Path(os.environ.get('WORKSPACE_CONF', STAGE / '.config/tmux/workspace.conf'))
PAIR_FAKE = support.REPO / 'tests/agents/fake_agent.py'

# A plain agent: records how it was started, then waits like an agent at its prompt.
PLAIN_FAKE = '''import json, os, sys, time
with open(os.environ["FAKE_STARTS"], "a") as file:
    file.write(json.dumps({"pane": os.environ.get("TMUX_PANE"), "argv": sys.argv}) + "\\n")
print("fake agent", " ".join(sys.argv[1:]), flush=True)
time.sleep(100000)
'''


load = workspace_loader.load


def wait_for(check, timeout=15, what='condition'):
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        value = check()
        if value:
            return value
        time.sleep(0.2)
    raise AssertionError('Timed out waiting for ' + what)


class Reopen(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix='workspace-reopen-'))
        self.home = self.tmp / 'home'
        bin_dir = self.home / '.local/bin'
        bin_dir.mkdir(parents=True)
        self.project = self.tmp / "Project with spaces and ' quotes"
        self.project.mkdir()
        (self.project / 'notes.md').write_text('# Notes\n')
        self.starts = self.tmp / 'starts.jsonl'
        self.starts.touch()
        (self.tmp / 'plain_fake.py').write_text(PLAIN_FAKE)
        for name in ('claude', 'codex'):
            (bin_dir / name).write_text(f'#!/bin/bash\nexec -a {name} {sys.executable} {self.tmp / "plain_fake.py"} "$@"\n')
        (bin_dir / 'work-files').write_text('#!/bin/bash\necho Directory; exec sleep 100000\n')
        (bin_dir / 'notify-send').write_text('#!/bin/sh\nexit 0\n')
        (bin_dir / 'workspace-control').write_text(f'#!/bin/sh\nexec {sys.executable} {shlex.quote(str(WORKSPACE_PY))} "$@"\n')
        for path in bin_dir.iterdir():
            path.chmod(0o755)
        # workspace.py and agent-pair import their packages from the home they run in (~/.local/share/workbench/lib);
        # this home lends the staged one's.
        workspace_loader.link_library(self.home, STAGE)
        self.socket = str(self.tmp / 'socket')
        self.env = {key: value for key, value in os.environ.items() if key not in ('TMUX', 'TMUX_PANE')}
        self.env.update(HOME=str(self.home), PATH=str(bin_dir) + ':' + os.environ['PATH'],
                        WORKSPACE_TMUX_SOCKET=self.socket, WORKSPACE_STATE_DIR=str(self.tmp / 'state'),
                        FAKE_STARTS=str(self.starts), AGENT_PAIR_STATE=str(self.tmp / 'pair-state'),
                        AGENT_PAIR_BIN=str(AGENT_PAIR), WORKSPACE_AGENT_PAIR=str(AGENT_PAIR),
                        AGENT_PAIR_CLAUDE_BIN=str(bin_dir / 'pair-claude'), AGENT_PAIR_CODEX_BIN=str(bin_dir / 'pair-codex'))
        for name in ('claude', 'codex'):  # Pair agents are the relay tests' fake, which speaks the hooks.
            (bin_dir / ('pair-' + name)).write_text(f'#!/bin/bash\nexec -a {name} {sys.executable} {PAIR_FAKE} "$@"\n')
            (bin_dir / ('pair-' + name)).chmod(0o755)
        self.patch = mock.patch.dict(os.environ, self.env, clear=True)
        self.patch.start()
        self.w = load('workspace_under_test', WORKSPACE_PY)
        w = self.w
        w.HOME = self.home
        w.SELF = bin_dir / 'workspace-control'
        w.STATE = self.tmp / 'state'
        w.SOCKET = self.socket
        w.CODEX_SESSIONS = self.home / '.codex/sessions'
        w.CONFIG = self.tmp / 'workspace.conf'
        w.CONFIG.write_text(CONF.read_text().replace('$HOME/.local/bin/', str(bin_dir) + '/'))
        w.THEME = self.tmp / 'no-theme'

    def tearDown(self):
        subprocess.run(['tmux', '-S', self.socket, 'kill-server'], capture_output=True)
        self.patch.stop()
        shutil.rmtree(self.tmp, ignore_errors=True)

    # helpers
    def started(self):
        return [json.loads(line) for line in self.starts.read_text().splitlines()]

    def conversation(self, agent):
        """A saved conversation in the throwaway home, as Claude or Codex keeps one."""
        identifier = str(uuid.uuid4())
        if agent == 'claude':
            path = self.home / '.claude/projects/-project' / (identifier + '.jsonl')
        else:
            path = self.home / '.codex/sessions/2026/10/30' / f'rollout-2026-10-30T18-00-00-{identifier}.jsonl'
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text('{}\n')
        return identifier, path

    def run_in(self, pane, *command):
        self.w.tmux('respawn-pane', '-k', '-t', pane, '-c', str(self.project), shlex.join(map(str, command)))

    def by_name(self, session):
        return {p['@name']: p for p in self.w.panes(session, all_windows=True)}

    def agent_argv(self, pane_id):
        found = [s['argv'] for s in self.started() if s['pane'] == pane_id]
        return found[-1] if found else None

    def geometry(self, layout):
        return [(leaf['w'], leaf['h']) for leaf in self.w.leaves(self.w.parse_layout(layout))]

    def build_workspace(self):
        """Claude on a conversation, Codex on one with its own model and effort, Directory, a Preview, a shell."""
        w = self.w
        session = w.ensure_session(self.project)
        names = self.by_name(session)
        first, second = names['Agent 1']['pane_id'], names['Agent 2']['pane_id']
        claude_id, claude_path = self.conversation('claude')
        codex_id, _ = self.conversation('codex')
        self.run_in(first, w.SELF, 'run-agent', 'claude', 'new')
        self.run_in(second, w.SELF, 'run-agent', 'codex', 'new', '--model', 'gpt-6-astra', '--effort', 'high')
        wait_for(lambda: self.agent_argv(first) and self.agent_argv(second), what='both agents to start')
        pids = {p['pane_id']: p['pane_pid'] for p in w.panes(session)}
        wait_for(lambda: w.agent_process(pids[first])[0] == 'claude' and w.agent_process(pids[second])[0] == 'codex',
                 what='the agent processes')
        # What the agents' own reports set: Claude's hook gives its transcript, the monitor Codex's thread.
        w.option(first, '@workspace_transcript', str(claude_path))
        w.option(second, '@workspace_thread', codex_id)
        w.action(first, 'directory')
        w.preview(first, self.project / 'notes.md')
        w.new_pane(second, 'Terminal', vertical=True)
        w.tmux('resize-pane', '-t', first, '-x', '50')
        w.tmux('select-pane', '-t', second)
        return session, claude_id, codex_id

    # tests
    def test_close_and_open_brings_back_panes_agents_and_conversations(self):
        w = self.w
        session, claude_id, codex_id = self.build_workspace()
        key = w.tmux('show-option', '-v', '-t', session, '@workspace_key').stdout.strip()
        self.assertEqual(len(key), 32)
        w.save_records()
        record = w.read_record(w.saved_folder() / (key + '.json'))
        items = record['windows'][0]['panes']
        kinds = {item['name']: item['kind'] for item in items}
        self.assertEqual(kinds, {'Directory': 'directory', 'Agent 1': 'claude', 'Preview': 'viewer',
                                 'Agent 2': 'codex', 'Terminal': 'shell'})
        agents = {item['kind']: item for item in items if item['kind'] in ('claude', 'codex')}
        self.assertEqual(agents['claude']['conversation'], claude_id)
        self.assertEqual((agents['codex']['conversation'], agents['codex']['model'], agents['codex']['effort']),
                         (codex_id, 'gpt-6-astra', 'high'))
        self.assertEqual(record['label'], 'Workspace 1')
        saved_layout = record['windows'][0]['layout']
        self.assertEqual(saved_layout, w.tmux('display-message', '-p', '-t', session, '#{window_layout}').stdout.strip())

        w.tmux('kill-session', '-t', session)  # The window's X.
        w.save_records()
        record = w.read_record(w.saved_folder() / (key + '.json'))
        self.assertTrue(record['closed'])
        rows, selections = w.workspace_entries()
        self.assertEqual([row[1:] for row in rows], [(self.project.name, '1 minute ago', w.home_path(str(self.tmp)))])

        self.starts.write_text('')
        reopened = w.restore_workspace(key)
        self.assertEqual(w.restore_workspace(key), reopened)  # A second click finds it open.
        names = self.by_name(reopened)
        self.assertEqual(set(names), {'Directory', 'Agent 1', 'Preview', 'Agent 2', 'Terminal'})
        claude, codex = names['Agent 1']['pane_id'], names['Agent 2']['pane_id']
        wait_for(lambda: self.agent_argv(claude) and self.agent_argv(codex), what='agents to start again')
        self.assertEqual(self.agent_argv(claude)[1:][-2:], ['--resume', claude_id])
        self.assertEqual(self.agent_argv(codex)[1:], ['resume', '-m', 'gpt-6-astra', '-c', 'model_reasoning_effort="high"',
                                                      '-c', 'check_for_update_on_startup=false', codex_id])
        wait_for(lambda: 'Directory' in w.tmux('capture-pane', '-p', '-t', names['Directory']['pane_id']).stdout, what='Directory')
        wait_for(lambda: 'render-preview' in w.tmux('display-message', '-p', '-t', names['Preview']['pane_id'],
                                                     '#{pane_start_command}').stdout, what='Preview')
        wait_for(lambda: self.by_name(reopened)['Terminal']['pane_current_command'] == 'bash', what='shell')
        # Same split; same active pane; same name; same key; known conversations from the first moment.
        self.assertEqual(self.geometry(w.tmux('display-message', '-p', '-t', reopened, '#{window_layout}').stdout.strip()),
                         self.geometry(saved_layout))
        self.assertEqual(w.tmux('display-message', '-p', '-t', reopened, '#{@name}').stdout.strip(), 'Agent 2')
        self.assertEqual(w.tmux('show-option', '-v', '-t', reopened, '@workspace_label').stdout.strip(), 'Workspace 1')
        self.assertEqual(w.tmux('show-option', '-v', '-t', reopened, '@workspace_key').stdout.strip(), key)
        self.assertEqual(w.tmux('show-option', '-v', '-t', reopened, '@workspace_restored').stdout.strip(), '1')
        names = self.by_name(reopened)
        self.assertEqual(Path(names['Agent 1']['@workspace_transcript']).stem, claude_id)
        self.assertEqual(names['Agent 2']['@workspace_thread'], codex_id)
        w.save_records()
        again = w.read_record(w.saved_folder() / (key + '.json'))
        self.assertIsNone(again['closed'])
        self.assertEqual([(i['kind'], i.get('conversation')) for i in again['windows'][0]['panes']],
                         [(i['kind'], i.get('conversation')) for i in items])
        rows, _ = w.workspace_entries()
        self.assertEqual([row[2] for row in rows], ['Active · Workspace 1'])
        print('PASS: X saves; Open brings back the split, each agent on its conversation and model, Directory, '
              'Preview and the shell', flush=True)

    def test_the_monitor_learns_which_conversation_a_codex_it_started_is_on(self):
        """Codex started from the Workspace on Codex's shared server came back as a new Codex.
        Under run-agent tmux shows python3, so the monitor never matched its conversation, and on the shared
        server the pane holds no session file to read it from."""
        w = self.w
        session = w.ensure_session(self.project)
        second = self.by_name(session)['Agent 2']['pane_id']
        codex_id, _ = self.conversation('codex')
        other_id, _ = self.conversation('codex')
        self.run_in(second, w.SELF, 'run-agent', 'codex', 'new')
        wait_for(lambda: self.agent_argv(second), what='Codex to start')
        wait_for(lambda: w.agent_process(self.by_name(session)['Agent 2']['pane_pid'])[0] == 'codex', what='the Codex process')
        # Codex names the conversation in the pane's title; the session file is the shared server's, not the pane's.
        w.tmux('select-pane', '-t', second, '-T', 'Fix the export | ' + self.project.name)
        self.assertEqual(self.by_name(session)['Agent 2']['pane_current_command'], 'python3')
        self.assertIsNone(w.open_session_file(self.by_name(session)['Agent 2']['pane_pid']))
        threads = [{'id': other_id, 'cwd': str(self.project), 'name': 'Another conversation', 'status': {'type': 'idle'}},
                   {'id': codex_id, 'cwd': str(self.project), 'name': 'Fix the export', 'status': {'type': 'idle'}}]

        folder = str(self.project)

        class SharedServer:
            def request(self, method, params):
                assert method == 'thread/list' and params['cwd'] == [folder]
                return {'data': threads}
        with mock.patch.dict(os.environ, {'XDG_RUNTIME_DIR': str(self.tmp / 'no-private-tabs')}):
            w.monitor_once(SharedServer())
            self.assertEqual(self.by_name(session)['Agent 2']['@workspace_thread'], codex_id)
            self.assertEqual(self.by_name(session)['Agent 2']['@workspace_status'], 'Ready')
            # The shared server stopped: what the pane is on is unknown, not gone.
            w.monitor_once()
        self.assertEqual(self.by_name(session)['Agent 2']['@workspace_thread'], codex_id)
        items = [item for window in w.capture(w.sessions()[0]) for item in window['panes'] if item['kind'] == 'codex']
        self.assertEqual([item['conversation'] for item in items], [codex_id])
        command = w.run_command(items[0])
        self.assertEqual(command[2:4] + command[-2:], ['codex', 'resume', '--id', codex_id])
        print('PASS: a Codex the Workspace started has its conversation learnt from its title, kept while the '
              'shared server is down, and is reopened on it', flush=True)

    def test_a_conversation_that_is_gone_starts_fresh_and_a_missing_pane_is_dropped(self):
        w = self.w
        session, claude_id, codex_id = self.build_workspace()
        key = w.tmux('show-option', '-v', '-t', session, '@workspace_key').stdout.strip()
        w.new_pane(self.by_name(session)['Agent 2']['pane_id'], 'History', ['sleep', '100000'])
        w.save_records()
        record = w.read_record(w.saved_folder() / (key + '.json'))
        self.assertNotIn('History', [i['name'] for i in record['windows'][0]['panes']])
        self.assertEqual(len(w.leaves(w.parse_layout(record['windows'][0]['layout']))), 5)
        w.tmux('kill-session', '-t', session)
        w.save_records()
        next(self.home.glob(f'.claude/projects/*/{claude_id}.jsonl')).unlink()
        self.starts.write_text('')
        reopened = w.restore_workspace(key)
        claude = self.by_name(reopened)['Agent 1']['pane_id']
        wait_for(lambda: self.agent_argv(claude), what='claude')
        self.assertNotIn('--resume', self.agent_argv(claude))
        self.assertEqual(len(w.panes(reopened)), 5)
        print('PASS: a conversation that is gone starts fresh; History is not reopened and its room goes to a neighbour', flush=True)

    def test_last_seven_and_labels(self):
        w = self.w
        self.assertEqual((w.RECENT, sys.modules['wb_workspace.storage'].RECENT_MIN), (7, 3))
        created, closing = w.RECENT + 2, w.RECENT + 1
        keys = []
        for _ in range(created):
            session = w.ensure_session(self.project, new=True)
            keys.append(w.tmux('show-option', '-v', '-t', session, '@workspace_key').stdout.strip())
            w.save_records()
        labels = sorted(r['label'] for r in w.saved_workspaces())
        self.assertEqual(labels, sorted(f'Workspace {n}' for n in range(1, created + 1)))
        by_key = {s['@workspace_key']: s['session_id'] for s in w.sessions()}
        for key in keys[:closing]:
            w.tmux('kill-session', '-t', by_key[key])
            w.save_records()
            time.sleep(0.05)
        rows, selections = w.workspace_entries()
        # Open ones always, then the last seven closed (nothing pinned), newest first; the eighth closed one is forgotten.
        self.assertEqual([row[2] for row in rows], [f'Active · Workspace {created}'] + ['1 minute ago'] * w.RECENT)
        self.assertEqual([row[0] for row in rows[1:]], ['saved:' + key for key in reversed(keys[1:closing])])
        self.assertFalse((w.saved_folder() / (keys[0] + '.json')).exists())
        # A new workspace takes the lowest number no open one uses (closed ones hold none).
        session = w.ensure_session(self.project, new=True)
        self.assertEqual(w.tmux('show-option', '-v', '-t', session, '@workspace_label').stdout.strip(), 'Workspace 1')
        for _ in range(4):
            s = w.ensure_session(self.project, new=True)
            w.save_records()
            w.tmux('kill-session', '-t', s)
        w.save_records()
        self.assertEqual(sum(1 for r in w.saved_workspaces() if r.get('closed')), w.RECENT)
        with mock.patch.object(w, 'choose', return_value='New'), mock.patch.object(w, 'new_folder', return_value=str(self.project)):
            self.assertEqual(w.picker(), {'folder': str(self.project), 'new': True})
        with mock.patch.object(w, 'choose', return_value=rows[1][0]):
            self.assertEqual(w.picker()['restore'], keys[closing - 1])
        print('PASS: the list shows open ones and the last seven closed (older ones are forgotten); Open and New answer',
              flush=True)

    def test_a_pin_lives_through_close_reopen_and_many_closures(self):
        """Pin, close, reopen, close, then more closures than the list holds: the same key throughout, never forgotten,
        and a second workspace in the same folder stays apart (decision: workspaces-kept-and-pinned)."""
        w = self.w
        storage = sys.modules['wb_workspace.storage']
        session = w.ensure_session(self.project)
        key = w.tmux('show-option', '-v', '-t', session, '@workspace_key').stdout.strip()
        w.save_records()
        self.assertEqual(storage.change_pin(key, True), ('done', []))
        w.tmux('kill-session', '-t', session)
        w.save_records()
        reopened = w.restore_workspace(key)
        self.assertEqual(w.tmux('show-option', '-v', '-t', reopened, '@workspace_key').stdout.strip(), key)
        twin = w.ensure_session(self.project, new=True)                 # a second workspace in the same folder
        twin_key = w.tmux('show-option', '-v', '-t', twin, '@workspace_key').stdout.strip()
        self.assertNotEqual(twin_key, key)
        w.save_records()
        _, selections, pin = sys.modules['wb_workspace.restore'].workspace_list()
        self.assertEqual({selections[row]['key'] for row in pin['pinned']}, {key})   # the open one, by its key
        w.tmux('kill-session', '-t', reopened)
        w.tmux('kill-session', '-t', twin)
        w.save_records()
        for _ in range(w.RECENT + 2):
            time.sleep(0.05)
            s = w.ensure_session(self.project, new=True)
            w.save_records()
            w.tmux('kill-session', '-t', s)
            w.save_records()
        self.assertTrue((w.saved_folder() / (key + '.json')).exists())
        self.assertFalse((w.saved_folder() / (twin_key + '.json')).exists())   # unpinned, it aged out
        rows, selections = w.workspace_entries()
        closed = [row for row in rows if row[0].startswith('saved:')]
        self.assertEqual(len(closed), w.RECENT)
        self.assertIn('saved:' + key, [row[0] for row in closed])
        self.assertEqual(storage.read_pins(), ({key}, ''))
        print('PASS: a pinned workspace keeps its key through close and reopen and outlives more closures than the '
              'list holds; its twin in the same folder ages out on its own', flush=True)

    def test_times_read_naturally(self):
        w = self.w
        now = time.time()
        cases = [(5, '1 minute ago'), (60, '1 minute ago'), (125, '2 minutes ago'), (59 * 60, '59 minutes ago'),
                 (3600, '1 hour ago'), (2 * 3600 + 5, '2 hours ago'), (23 * 3600 + 3599, '23 hours ago'),
                 (86400, '1 day ago'), (2 * 86400, '2 days ago'), (7 * 86400 + 100, '7 days ago')]
        with mock.patch.object(w.time, 'time', return_value=now):
            for seconds, text in cases:
                self.assertEqual(w.ago(now - seconds), text, seconds)
            old = now - 8 * 86400
            self.assertEqual(w.ago(old), time.strftime('%-d %B', time.localtime(old))
                             if time.localtime(old).tm_year == time.localtime(now).tm_year else
                             time.strftime('%-d %B %Y', time.localtime(old)))
        print('PASS: times read 1 minute ago … 23 hours ago, 1 day ago … 7 days ago, then the date', flush=True)

    def test_new_panes_are_numbered_agents_not_terminals(self):
        """Split right/down used to give every new pane the name "Terminal", so with four panes two
        were called Terminal and pairing meant reading carefully. New panes are Agent 3, Agent 4, … instead."""
        w = self.w
        session = w.ensure_session(self.project)
        first = self.by_name(session)['Agent 1']['pane_id']
        w.action(first, 'directory')  # Panes with other names never take a number.
        w.action(first, 'split-right')
        w.action(first, 'split-down')
        names = sorted(n for n in self.by_name(session) if n != 'Directory')
        self.assertEqual(names, ['Agent 1', 'Agent 2', 'Agent 3', 'Agent 4'])
        self.assertNotIn('Terminal', [p['@name'] for p in w.panes(session, all_windows=True)])
        # A closed pane's number is used again; the others keep theirs.
        w.tmux('kill-pane', '-t', self.by_name(session)['Agent 3']['pane_id'])
        w.action(self.by_name(session)['Agent 4']['pane_id'], 'split-right')
        names = sorted(n for n in self.by_name(session) if n != 'Directory')
        self.assertEqual(names, ['Agent 1', 'Agent 2', 'Agent 3', 'Agent 4'])
        # Each workspace counts its own panes.
        other = self.tmp / 'Other project'
        other.mkdir()
        second = w.ensure_session(other)
        w.action(self.by_name(second)['Agent 2']['pane_id'], 'split-right')
        self.assertIn('Agent 3', self.by_name(second))
        # A new pane is a plain shell like before, so Start Claude can use it.
        new = self.by_name(second)['Agent 3']
        wait_for(lambda: w.pane(new['pane_id']) and
                 next(p for p in w.panes(second) if p['pane_id'] == new['pane_id'])['pane_current_command'] == 'bash',
                 what='the new pane to be a shell')
        print('PASS: split panes are named Agent 3, Agent 4, …; a closed number is reused; each workspace counts its own',
              flush=True)

    def test_open_workspaces_never_share_a_number(self):
        w = self.w
        other = self.tmp / 'Other project'
        other.mkdir()
        first = w.ensure_session(self.project)
        second = w.ensure_session(other)  # Another folder: still a different number.
        third = w.ensure_session(self.project, new=True)
        label = lambda s: w.tmux('show-option', '-v', '-t', s, '@workspace_label').stdout.strip()
        self.assertEqual([label(first), label(second), label(third)], ['Workspace 1', 'Workspace 2', 'Workspace 3'])
        # Two open ones sharing a number (an older version numbered per folder): the newer one moves.
        w.tmux('set-option', '-t', third, '@workspace_label', 'Workspace 1')
        w.save_records()
        self.assertEqual([label(first), label(second), label(third)], ['Workspace 1', 'Workspace 2', 'Workspace 3'])
        # A closed one comes back with its number when it is free, otherwise with the lowest free one.
        key = w.tmux('show-option', '-v', '-t', second, '@workspace_key').stdout.strip()
        w.tmux('kill-session', '-t', second)
        w.save_records()
        back = w.restore_workspace(key)
        self.assertEqual(label(back), 'Workspace 2')
        w.tmux('kill-session', '-t', back)
        w.save_records()
        taker = w.ensure_session(other, new=True)
        self.assertEqual(label(taker), 'Workspace 2')
        back = w.restore_workspace(key)
        self.assertEqual(label(back), 'Workspace 4')
        rows, _ = w.workspace_entries()
        # The latest opened on top.
        self.assertEqual([row[2] for row in rows], ['Active · Workspace 4', 'Active · Workspace 2',
                                                    'Active · Workspace 3', 'Active · Workspace 1'])
        print('PASS: open workspaces never share a number, across folders; a reopened one keeps its number when free',
              flush=True)

    def test_nothing_is_saved_while_the_pc_shuts_down(self):
        w = self.w
        session, _, _ = self.build_workspace()
        key = w.tmux('show-option', '-v', '-t', session, '@workspace_key').stdout.strip()
        w.save_records()
        before = (w.saved_folder() / (key + '.json')).read_text()
        with mock.patch.object(w, 'system_stopping', return_value=True):
            w.tmux('kill-pane', '-t', self.by_name(session)['Terminal']['pane_id'])  # Panes closing one by one.
            w.save_records()
            self.assertEqual((w.saved_folder() / (key + '.json')).read_text(), before)
            w.tmux('kill-session', '-t', session)
            w.save_records()
            self.assertEqual((w.saved_folder() / (key + '.json')).read_text(), before)
        w._written.clear()  # The next start of the PC.
        time.sleep(1.1)
        w.save_records()
        record = w.read_record(w.saved_folder() / (key + '.json'))
        self.assertEqual(record['closed'], json.loads(before)['last_seen'])
        self.assertEqual(len(record['windows'][0]['panes']), 5)
        print('PASS: panes closing during shutdown are never saved; after it, the workspace is Closed as it was', flush=True)

    def test_an_agent_still_starting_is_saved_as_that_agent(self):
        w = self.w
        session = w.ensure_session(self.project)
        conversation = str(uuid.uuid4())
        pane = self.by_name(session)['Agent 2']['pane_id']
        # The wrapper's own command line, before Claude itself runs.
        self.run_in(pane, sys.executable, '-c', 'import time; time.sleep(100000)', 'run-agent', 'claude', 'resume',
                    '--keep-name', '--id', conversation, '--model', 'claude-opus-5-5')
        time.sleep(0.5)
        w.save_records()
        key = w.tmux('show-option', '-v', '-t', session, '@workspace_key').stdout.strip()
        item = w.read_record(w.saved_folder() / (key + '.json'))['windows'][0]['panes'][1]
        self.assertEqual((item['kind'], item['conversation'], item['model']), ('claude', conversation, 'claude-opus-5-5'))
        print('PASS: an agent pane still starting is saved as that agent on its conversation', flush=True)

    def test_a_session_being_built_is_left_alone(self):
        w = self.w
        w.tmux('-f', w.CONFIG, 'new-session', '-d', '-s', 'young', '-c', str(self.project), 'sleep 100000')
        w.save_records()
        self.assertEqual(w.saved_workspaces(), [])
        self.assertEqual(w.tmux('show-option', '-v', '-t', 'young', '@workspace_key', check=False).stdout.strip(), '')
        print('PASS: a session younger than ten seconds without a key is not saved (it may still be built)', flush=True)

    def test_a_pair_comes_back_paused_on_its_conversations(self):
        w = self.w
        # The plan sits in the project folder, which the stand-ins restored later read too. The orchestrator gives the same
        # step every time (a stand-in answers its brief by itself); the coder's turn on it is long, so the close cuts it.
        plan = {'orchestrator': ['PAIR-REQUEST coder\nDo the next step.'], 'coder': 'Done: {first_line}',
                'work': {'coder': {'2': {'seconds': 600, 'spinner': True}}}}
        (self.project / 'fake-plan.json').write_text(json.dumps(plan))
        result = subprocess.run([str(AGENT_PAIR), 'start', '--detached', '--folder', str(self.project),
                                 '--orchestrator', 'codex:gpt-6-astra', '--coder', 'claude:claude-opus-5-5',
                                 '--task', 'Build the thing.'], capture_output=True, text=True, timeout=30)
        self.assertEqual(result.returncode, 0, result.stderr)
        pair = Path(result.stdout.strip())
        status = lambda: json.loads((pair / 'status.json').read_text()) if (pair / 'status.json').exists() else {}

        def heard(role, kind):
            log = pair / f'fake-{role}.jsonl'
            rows = [json.loads(line) for line in log.read_text().splitlines()] if log.exists() else []
            return [row['text'] for row in rows if row['kind'] == kind]
        wait_for(lambda: len(heard('coder', 'prompt')) >= 2 and len(status().get('sessions', {})) == 2,
                 timeout=40, what='the coder in its turn on the step')
        config = json.loads((pair / 'config.json').read_text())
        session = config['session']
        w.tmux('set-option', '-t', session, '@workspace_key', 'a' * 32)  # As the monitor gives a pair window one.
        w.save_records()
        record = w.read_record(w.saved_folder() / ('a' * 32 + '.json'))
        roles = {i.get('role'): i for i in record['windows'][0]['panes']}
        self.assertEqual(set(roles), {'orchestrator', 'coder', None})
        self.assertEqual(roles[None]['kind'], 'relay')
        sessions = status()['sessions']
        self.assertEqual(roles['coder']['conversation'], sessions['coder'])

        w.tmux('kill-session', '-t', session)  # X: the agents and the relay are stopped mid-pair.
        w.save_records()
        time.sleep(0.5)
        reopened = w.restore_workspace('a' * 32)
        config = json.loads((pair / 'config.json').read_text())
        self.assertEqual(w.tmux('display-message', '-p', '-t', config['relay_pane'], '#{session_id}').stdout.strip(), reopened)
        wait_for(lambda: status().get('mode') == 'paused' and status().get('reason') == 'by you', what='a paused relay')
        self.assertFalse(status().get('shutdown'))
        for role in ('orchestrator', 'coder'):
            log = pair / f'fake-{role}.jsonl'
            wait_for(lambda: any(json.loads(line) == {'kind': 'resumed', 'text': sessions[role]}
                                 for line in log.read_text().splitlines()), what=role + ' resumed')
        log = (pair / 'relay.log').read_text()
        wait_for(lambda: 'Back after the workspace closed' in (pair / 'relay.log').read_text(), what='the relay note')
        wait_for(lambda: (pair / 'relay.log').read_text().count('is back.') >= 1, what='an agent back')
        self.assertEqual(status()['holds']['coder'], ['#2'])   # the step it was cut off in is still its own
        prompts = lambda: (heard('orchestrator', 'prompt'), heard('coder', 'prompt'))
        sent = prompts()
        time.sleep(2)
        self.assertEqual(prompts(), sent)  # Paused: nothing goes out.
        subprocess.run([str(AGENT_PAIR), 'resume', str(pair)], check=True, timeout=10)
        wait_for(lambda: status().get('mode') == 'running', what='the pair running after Resume')
        words = self.tmp / 'words.txt'
        words.write_text('Carry on.')
        subprocess.run([str(AGENT_PAIR), 'control', str(pair), 'answer', '--text-file', str(words)], check=True, timeout=10)
        wait_for(lambda: heard('coder', 'reply')[-1].startswith('Done:'), timeout=40,
                 what='the message reaching the orchestrator and its next step reaching the coder')
        self.assertTrue(any('Carry on.' in prompt for prompt in heard('orchestrator', 'prompt')))
        print('PASS: a pair comes back paused, both agents on their conversations; after Resume it delivers again', flush=True)

    # --- relays of four (2026-12-09, one relay for two or four agents) ---------------------------------------------
    FOUR = ('orchestrator', 'researcher', 'auditor', 'coder')

    def fake_relay(self, roles=FOUR, legacy=False, number=2):
        """A running relay of these roles in a new workspace, as agent-pair (or, legacy, agent-chain) leaves one:
        each member an agent in its pane on a conversation, and the relay strip. Its folder and panes, by role."""
        w = self.w
        session = w.ensure_session(self.project)
        first = self.by_name(session)['Agent 1']['pane_id']
        while len([p for p in w.panes(session) if p['@name'].startswith('Agent ')]) < len(roles):
            w.action(first, 'split-right')
        agents = sorted((p for p in w.panes(session) if p['@name'].startswith('Agent ')), key=lambda p: p['@name'])
        panes = {role: p['pane_id'] for role, p in zip(roles, agents)}
        kinds = {role: ('claude', 'codex')[i % 2] for i, role in enumerate(roles)}
        conversations, paths = {}, {}
        for role, pane in panes.items():
            conversations[role], paths[role] = self.conversation(kinds[role])
            self.run_in(pane, w.SELF, 'run-agent', kinds[role], 'new')
        wait_for(lambda: all(self.agent_argv(p) for p in panes.values()), what='the members to start')
        pids = {p['pane_id']: p['pane_pid'] for p in w.panes(session)}
        wait_for(lambda: all(w.agent_process(pids[p])[0] == kinds[r] for r, p in panes.items()), what='agent processes')
        for role, pane in panes.items():
            # What the agents' own reports set (a legacy relay saved no conversations: these are all there is).
            w.option(pane, '@workspace_transcript' if kinds[role] == 'claude' else '@workspace_thread',
                     str(paths[role]) if kinds[role] == 'claude' else conversations[role])
        relay = w.new_pane(first, 'Relay', ['sleep', '100000'], vertical=True)
        identifier = '20261209-230000-abcdef'
        folder = self.tmp / 'pair-state' / ('chains' if legacy else 'pairs') / identifier
        (folder / 'events' / 'done').mkdir(parents=True)
        lead = 'top' if legacy else 'orchestrator'
        named = {(lead if r == 'orchestrator' else r): r for r in roles}
        if legacy:  # agent-chain's own config: 'members', the lead as 'top', no conversations in its status.
            config = {'id': identifier, 'folder': str(self.project), 'task': 'Build it.', 'relay_pane': relay,
                      'members': {key: {'pane': panes[r], 'agent': kinds[r], 'name': r, 'token': f'{identifier}:{key}'}
                                  for key, r in named.items()}}
            status = {'mode': 'running', 'phase': 'execution'}
        else:
            config = {'id': identifier, 'folder': str(self.project), 'task': 'Build it.', 'joined': True,
                      'shape': 'pair' if len(roles) == 2 else 'four', 'order': list(roles), 'panes': panes,
                      'roles': {r: {'agent': kinds[r], 'label': r.title(), 'token': f'{identifier}:{r}'} for r in roles},
                      'number': number, 'relay_pane': relay, 'session': session}
            if len(roles) == 2:  # A pair from before 'shape' and 'order'.
                config.pop('shape')
                config.pop('order')
            status = {'mode': 'running', 'sessions': dict(conversations)}
        (folder / 'config.json').write_text(json.dumps(config))
        (folder / 'status.json').write_text(json.dumps(status))
        for key, role in named.items():
            w.option(panes[role], '@pair_dir', str(folder))
            w.option(panes[role], '@pair_role', key)
        w.option(relay, '@pair_dir', str(folder))
        return session, folder, panes, relay, conversations

    def stand_in_pair(self, exit_code=0):
        """agent-pair as a stand-in that records each call; exit_code 2 answers like an agent-pair without --member."""
        calls = self.tmp / 'agent-pair-calls.jsonl'
        fake = self.tmp / 'agent-pair-stand-in'
        fake.write_text(f'#!{sys.executable}\nimport json, sys\nwith open({str(calls)!r}, "a") as f:\n'
                        f'    f.write(json.dumps(sys.argv[1:]) + "\\n")\n'
                        f'if {exit_code}:\n    print("agent-pair: error: unrecognized arguments: --member", file=sys.stderr)\n'
                        f'sys.exit({exit_code})\n')
        fake.chmod(0o755)
        notes = self.tmp / 'messages.jsonl'
        # The message box: workspace-control's `tell`, recorded with whether the open lock was free when it was asked.
        control = self.home / '.local/bin/workspace-control'
        control.write_text(f"""#!{sys.executable}
import fcntl, json, os, sys
if sys.argv[1:2] == ['tell']:
    with open({str(self.tmp / 'state/open.lock')!r}, 'a') as lock:
        try:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
            free = True
        except OSError:
            free = False
    with open({str(notes)!r}, 'a') as f:
        f.write(json.dumps([*sys.argv[2:], free]) + '\\n')
else:
    os.execv({sys.executable!r}, [{sys.executable!r}, {str(WORKSPACE_PY)!r}, *sys.argv[1:]])
""")
        read = lambda path: [json.loads(line) for line in path.read_text().splitlines()] if path.exists() else []  # noqa: E731
        return fake, lambda: read(calls), lambda: read(notes)

    def save_close_reopen(self, session, fake):
        w = self.w
        w.tmux('set-option', '-t', session, '@workspace_key', 'b' * 32)
        w.save_records()
        record = w.read_record(w.saved_folder() / ('b' * 32 + '.json'))
        w.tmux('kill-session', '-t', session)
        w.save_records()
        self.starts.write_text('')
        with mock.patch.dict(os.environ, {'WORKSPACE_AGENT_PAIR': str(fake)}):
            reopened = w.restore_workspace('b' * 32)
        return record, reopened

    def test_a_relay_of_four_is_saved_by_role_and_revived_whole(self):
        session, folder, panes, relay, conversations = self.fake_relay()
        fake, calls, notes = self.stand_in_pair()
        record, reopened = self.save_close_reopen(session, fake)
        items = record['windows'][0]['panes']
        saved = {i.get('role'): i for i in items if i.get('pair') == str(folder)}
        self.assertEqual(set(saved), {*self.FOUR, None})
        self.assertEqual(saved[None]['kind'], 'relay')
        for role in self.FOUR:  # Each member on the conversation its relay knows.
            self.assertEqual(saved[role]['conversation'], conversations[role], role)
        names = {role: saved[role]['name'] for role in self.FOUR}
        by_name = self.by_name(reopened)
        new = {role: by_name[names[role]]['pane_id'] for role in self.FOUR}
        self.assertEqual(calls(), [['revive', str(folder), '--relay', by_name['Relay']['pane_id'],
                                    *sum((['--member', f'{r}={new[r]}'] for r in self.FOUR), []),
                                    *sum((['--member-session', f'{r}={conversations[r]}'] for r in self.FOUR), [])]])
        time.sleep(1)
        self.assertEqual([s for s in self.started() if s['pane'] in new.values()], [], 'agent-pair starts the members')
        self.assertEqual(notes(), [])
        print('PASS: a relay of four is saved member by member and handed whole to agent-pair revive (--member)',
              flush=True)

    def test_a_pair_still_uses_the_old_revive_flags(self):
        session, folder, panes, relay, conversations = self.fake_relay(roles=('orchestrator', 'coder'), number=1)
        fake, calls, notes = self.stand_in_pair()
        record, reopened = self.save_close_reopen(session, fake)
        by_name = self.by_name(reopened)
        saved = {i.get('role'): i['name'] for i in record['windows'][0]['panes'] if i.get('pair')}
        o, c = by_name[saved['orchestrator']]['pane_id'], by_name[saved['coder']]['pane_id']
        self.assertEqual(calls(), [['revive', str(folder), '--relay', by_name['Relay']['pane_id'],
                                    '--orchestrator', o, '--orchestrator-session', conversations['orchestrator'],
                                    '--coder', c, '--coder-session', conversations['coder']]])
        print('PASS: a pair (no shape or order in its config) is revived with the flags agent-pair has always taken',
              flush=True)

    def assert_plain_chats(self, reopened, record, folder, conversations, notes, why):
        names = {i['name']: i for i in record['windows'][0]['panes'] if i['kind'] in self.w.AGENTS}
        by_name = self.by_name(reopened)
        self.assertNotIn('Relay', by_name, 'the strip of a relay that cannot come back is closed')
        for name, item in names.items():
            pane = by_name[name]['pane_id']
            argv = wait_for(lambda: self.agent_argv(pane), what=name + ' as a plain chat')
            self.assertIn(item['conversation'], argv, name)
        self.assertEqual(sorted(i['conversation'] for i in names.values()), sorted(conversations.values()))
        sent = wait_for(notes, what='the message box')
        self.assertEqual(len(sent), 1)
        said, lock_was_free = sent[0]
        self.assertIn('came back as plain chats', said)
        self.assertIn(why, said)
        self.assertTrue(lock_was_free, 'a box that waits for a click is shown outside the lock')

    def test_a_relay_of_four_agent_pair_cannot_revive_comes_back_as_four_plain_chats(self):
        session, folder, panes, relay, conversations = self.fake_relay()
        fake, calls, notes = self.stand_in_pair(exit_code=2)
        record, reopened = self.save_close_reopen(session, fake)
        self.assertEqual(len(calls()), 1)
        self.assert_plain_chats(reopened, record, folder, conversations, notes, 'unrecognized arguments')
        self.assertIn('Relay 2', notes()[0][0])
        print('PASS: when agent-pair cannot revive a relay of four, all four come back as plain chats, with a message',
              flush=True)

    def test_two_relays_that_cannot_return_are_named_in_one_box_each_with_its_reason(self):
        w, restore = self.w, sys.modules['wb_workspace.restore']
        folders = []
        for number in (1, 2):
            folder = self.tmp / f'relay-{number}'
            folder.mkdir()
            (folder / 'config.json').write_text(json.dumps({'number': number, 'order': ['orchestrator', 'coder'],
                                                            'panes': {}}))
            folders.append(folder)
        with mock.patch.object(restore, 'spawn') as started:
            restore.tell_relay_not_back([(folders[0], 'its relay folder is gone'), (folders[1], 'first; second')])
            restore.tell_relay_not_back([])
        [args] = [call.args[0] for call in started.call_args_list]
        self.assertEqual(args[:2], [w.SELF, 'tell'])
        for words in ('Relay 1', 'its relay folder is gone', 'Relay 2', 'first; second', 'Orchestrator, Coder'):
            self.assertIn(words, args[2])

    def test_why_a_relay_did_not_return_keeps_every_line_and_is_never_empty(self):
        folder = self.tmp / 'relay'
        folder.mkdir()
        (folder / 'config.json').write_text(json.dumps({'order': ['orchestrator', 'coder'], 'panes': {}}))
        parts = {role: ('%1', {}, str(self.tmp)) for role in ('orchestrator', 'coder', 'relay')}
        restore = sys.modules['wb_workspace.restore']
        for stderr, found in (('agent-pair: That pair has finished.\n', 'That pair has finished.'),
                              ('agent-pair: two agents\nshare one pane\n', 'two agents share one pane'),
                              ('Traceback (most recent call last):\n  File "x"\nKeyError: 7\n', 'KeyError: 7'),
                              ('', 'it ended with status 1')):
            with self.subTest(stderr), mock.patch.object(restore, 'run', return_value=mock.Mock(
                    returncode=1, stderr=stderr, stdout='')):
                self.assertEqual(restore.revive_pair(str(folder), parts), 'agent-pair could not bring it back: ' + found)

    def test_the_tell_command_shows_one_message_box(self):
        cli = sys.modules['wb_workspace.cli']
        with mock.patch.object(cli, 'dialog') as box, mock.patch.object(sys, 'argv', ['workspace', 'tell', 'a\nb']):
            self.assertEqual(cli.main(None, None), 0)
        box.assert_called_once_with('info', 'Workspace', 'a\nb')

    def test_an_action_that_is_gone_is_refused_in_words(self):
        w, actions = self.w, sys.modules['wb_workspace.actions']
        source = {'session': '$1', 'window': '@1', 'path': str(self.project)}
        for name in ('pair', 'agents-menu', 'view-menu', 'layouts', 'claude-new', 'preview-close'):
            with self.subTest(name), mock.patch.object(actions, 'pane', return_value=source), \
                    mock.patch.object(actions, 'run') as ran:
                with self.assertRaisesRegex(ValueError, f'There is no action called {name}.'):
                    w.action('%1', name)
                ran.assert_not_called()

    def test_a_relay_of_four_missing_a_member_is_never_half_paired(self):
        w = self.w
        session, folder, panes, relay, conversations = self.fake_relay()
        # The auditor left the relay before the save (its pane no longer names the relay): three are found.
        w.tmux('set-option', '-p', '-u', '-t', panes['auditor'], '@pair_dir')
        config = json.loads((folder / 'config.json').read_text())
        config['panes']['auditor'] = '%999'
        (folder / 'config.json').write_text(json.dumps(config))
        fake, calls, notes = self.stand_in_pair()
        record, reopened = self.save_close_reopen(session, fake)
        self.assertEqual(sorted(i.get('role') or '' for i in record['windows'][0]['panes'] if i.get('pair')),
                         ['', 'coder', 'orchestrator', 'researcher'])
        self.assertEqual(calls(), [], 'agent-pair is not asked to revive three of four')
        self.assert_plain_chats(reopened, record, folder, conversations, notes, 'no auditor')
        print('PASS: a relay of four with a member missing comes back as plain chats, never three paired', flush=True)

    def test_relay_members_read_every_config_form(self):
        w = self.w
        pair = {'panes': {'coder': '%2', 'orchestrator': '%1'}, 'roles': {'orchestrator': {'agent': 'claude'}}}
        self.assertEqual(list(w.relay_members(pair).items()), [('orchestrator', '%1'), ('coder', '%2')])
        four = {'shape': 'four', 'order': list(self.FOUR), 'panes': {'coder': '%4', 'orchestrator': '%1',
                                                                     'auditor': '%3', 'researcher': '%2'},
                'roles': {'researcher': {'agent': 'codex'}}}
        self.assertEqual(list(w.relay_members(four).items()),
                         [('orchestrator', '%1'), ('researcher', '%2'), ('auditor', '%3'), ('coder', '%4')])
        self.assertEqual(w.member_agent(four, 'researcher'), 'codex')
        legacy = {'members': {'top': {'pane': '%1', 'agent': 'claude'}, 'researcher': {'pane': '%2', 'agent': 'codex'},
                              'auditor': {'pane': '%3', 'agent': 'claude'}, 'coder': {'pane': '%4', 'agent': 'codex'}}}
        self.assertEqual(list(w.relay_members(legacy)), list(self.FOUR))
        self.assertEqual(w.relay_members(legacy)['orchestrator'], '%1')
        self.assertEqual(w.member_agent(legacy, 'orchestrator'), 'claude')
        self.assertTrue(w.legacy_relay('/s/chains/x', {}))
        self.assertTrue(w.legacy_relay('/s/pairs/x', legacy))
        self.assertFalse(w.legacy_relay('/s/pairs/x', four))
        # An order naming a role with no pane keeps it, so a restore sees that member is missing.
        self.assertEqual(w.relay_members({**four, 'panes': {'orchestrator': '%1'}})['auditor'], '')
        print('PASS: relay members read from order + panes, an old pair, and an agent-chain config (top = orchestrator)',
              flush=True)

    def test_a_legacy_four_agent_relay_comes_back_as_plain_chats(self):
        session, folder, panes, relay, conversations = self.fake_relay(legacy=True)
        fake, calls, notes = self.stand_in_pair()
        record, reopened = self.save_close_reopen(session, fake)
        roles = sorted(i.get('role') or '' for i in record['windows'][0]['panes'] if i.get('pair'))
        self.assertEqual(roles, ['', 'auditor', 'coder', 'orchestrator', 'researcher'])  # 'top' reads as orchestrator.
        self.assertEqual(calls(), [])
        self.assert_plain_chats(reopened, record, folder, conversations, notes, 'before four-agent relays')
        print('PASS: a four-agent relay from agent-chain is saved by role and comes back as plain chats, with a message',
              flush=True)


class CodexServerSocket(unittest.TestCase):
    """Codex's daemon folder gained its update loop's socket next to the app server's. The first one
    listed was taken, so neither the relay nor the Workspace could read a Codex conversation (READY never arrived)."""
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix='workspace-codex-socket-'))
        self.w = load('workspace_socket_test', WORKSPACE_PY)
        self.w.CODEX_DAEMON_DIR = self.tmp / 'codex-daemon'
        self.w.CODEX_DAEMON_DIR.mkdir()
        self.servers = []
        self.patch = mock.patch.dict(os.environ, {'XDG_RUNTIME_DIR': str(self.tmp / 'runtime')})
        self.patch.start()
        os.environ.pop('CODEX_APP_SERVER_SOCKET', None)

    def tearDown(self):
        self.patch.stop()
        for server in self.servers:
            server.close()
        shutil.rmtree(self.tmp, ignore_errors=True)

    def listen(self, name, answer):
        server = socket.socket(socket.AF_UNIX)
        server.bind(str(self.w.CODEX_DAEMON_DIR / name))
        server.listen(4)
        self.servers.append(server)

        def serve():
            while True:
                try:
                    connection, _ = server.accept()
                except OSError:
                    return
                with connection:
                    answer(connection)
        threading.Thread(target=serve, daemon=True).start()

    @staticmethod
    def drops(connection):
        connection.setsockopt(socket.SOL_SOCKET, socket.SO_LINGER, struct.pack('ii', 1, 0))  # A reset, as Codex's does.

    @staticmethod
    def closes(connection):
        connection.recv(4096)

    @staticmethod
    def app_server(connection):
        data = b''
        while b'\r\n\r\n' not in data:
            data += connection.recv(4096)
        connection.sendall(b'HTTP/1.1 101 Switching Protocols\r\nUpgrade: websocket\r\nConnection: Upgrade\r\n\r\n')
        rest = data.split(b'\r\n\r\n', 1)[1]

        def take(count):
            nonlocal rest
            while len(rest) < count:
                chunk = connection.recv(4096)
                if not chunk:
                    raise OSError('closed')
                rest += chunk
            out, rest = rest[:count], rest[count:]
            return out
        try:
            while True:
                _, second = take(2)
                count = second & 127
                if count == 126:
                    count = struct.unpack('!H', take(2))[0]
                elif count == 127:
                    count = struct.unpack('!Q', take(8))[0]
                mask = take(4)
                message = json.loads(bytes(b ^ mask[i % 4] for i, b in enumerate(take(count))))
                if 'id' not in message:
                    continue
                result = {'data': [{'id': 'the-thread', 'name': 'Fix the export'}]} if message['method'] == 'thread/list' else {}
                payload = json.dumps({'id': message['id'], 'result': result}).encode()
                header = bytes([0x81, len(payload)]) if len(payload) < 126 else bytes([0x81, 126]) + struct.pack('!H', len(payload))
                connection.sendall(header + payload)
        except OSError:
            return

    def test_the_socket_that_answers_is_used(self):
        self.listen('a-closes', self.closes)
        self.listen('b-update-loop', self.drops)
        self.listen('c-app-server', self.app_server)
        api = self.w.AppServer()
        try:
            self.assertTrue(api.sock.getpeername().endswith('c-app-server'))
            self.assertEqual(api.request('thread/list', {})['data'][0]['name'], 'Fix the export')
        finally:
            api.close()
        print("PASS: Codex's app server is found among the daemon's other sockets, whatever order they are listed in",
              flush=True)

    def test_no_answer_is_an_error_not_a_hang(self):
        self.listen('a-closes', self.closes)
        self.listen('b-update-loop', self.drops)
        started = time.monotonic()
        with self.assertRaises(OSError):
            self.w.AppServer()
        self.assertLess(time.monotonic() - started, 5)
        print('PASS: with no app server answering, the Workspace and relay get an error at once (read as offline)',
              flush=True)


if __name__ == '__main__':
    unittest.main(verbosity=1)
