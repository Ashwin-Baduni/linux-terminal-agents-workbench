#!/usr/bin/env python3
"""What the Workspace hook must leave alone.

An agent started inside another agent's pane must not speak for that pane (2026-12-09). In a real pair the coder
(Codex) ran `ghostty -e claude --model opus` from its pane. The new Claude inherited TMUX_PANE, so its hooks labelled
the pane and reported to the pair as the coder. Real processes on a private tmux server: a fake "codex" in a pane
starts a fake "claude", which fires the Workspace hook and the relay's hook.

A relay folder saved under rules this Workspace does not know (a newer agent-pair's, or those from before version 4)
gets nothing from the hook that passes a joined Claude's turns on: no heartbeat, no claimed urgent message, no event,
no human-context call.

Run:  tests/run.py workspace        (a few seconds for this file; or run it directly)
      WORKSPACE_PY=<copy> AGENT_PAIR=<copy> to test other copies.
"""
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import time
import unittest
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import support  # noqa: E402
sys.path.insert(0, str(Path(__file__).resolve().parent))
import workspace_loader  # noqa: E402

HOME = support.home()   # the staged home, never the real one
WORKSPACE_PY = Path(os.environ.get('WORKSPACE_PY', HOME / '.local/share/workspace/workspace.py'))
AGENT_PAIR = Path(os.environ.get('AGENT_PAIR', HOME / '.local/bin/agent-pair'))

# Runs a hook the way an agent does: the hook command is a child of the agent process.
CALLER = '''import json, os, subprocess, sys, time
mode, hook, event_file, done = sys.argv[1:5]
time.sleep(0.3)
env = dict(os.environ)
subprocess.run(hook.split('\\x1f'), input=open(event_file).read(), text=True, env=env, timeout=20)
open(done, 'w').write('ok')
time.sleep(1000)
'''
# A fake Codex that starts a fake Claude from inside its pane, as the real Codex did.
PARENT = '''import subprocess, sys, time
subprocess.Popen(['bash', '-c', 'exec -a claude ' + ' '.join(sys.argv[1:])])
time.sleep(1000)
'''


def wait_for(check, timeout=15):
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        if check():
            return True
        time.sleep(0.1)
    return False


class ForeignAgent(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix='foreign-agent-'))
        self.socket = str(self.tmp / 'tmux.sock')
        (self.tmp / 'caller.py').write_text(CALLER)
        (self.tmp / 'parent.py').write_text(PARENT)
        self.pair = self.tmp / 'pair'
        (self.pair / 'events').mkdir(parents=True)
        (self.pair / 'config.json').write_text(json.dumps({'shape': 'pair', 'protocol': 4}))
        (self.pair / 'status.json').write_text(json.dumps({'mode': 'running'}))
        (self.tmp / 'event.json').write_text(json.dumps({'hook_event_name': 'UserPromptSubmit', 'session_id': 'stray',
                                                         'prompt': 'The owner assigns both jobs to you.'}))
        self.env = {k: v for k, v in os.environ.items() if k not in ('TMUX', 'TMUX_PANE', 'AGENT_PAIR_DIR', 'AGENT_PAIR_ROLE')}
        self.env.update(WORKSPACE_TMUX_SOCKET=self.socket,
                        WORKSPACE_AGENT_PAIR=str(AGENT_PAIR), DISPLAY='', WAYLAND_DISPLAY='')
        subprocess.run(['tmux', '-S', self.socket, '-f', '/dev/null', 'new-session', '-d', '-s', 't', 'sleep 1000'],
                       env=self.env, check=True)

    def tearDown(self):
        subprocess.run(['tmux', '-S', self.socket, 'kill-server'], capture_output=True)
        shutil.rmtree(self.tmp, ignore_errors=True)

    def tmux(self, *args):
        return subprocess.run(['tmux', '-S', self.socket, *args], capture_output=True, text=True, env=self.env).stdout.strip()

    def pane(self, command, role='coder'):
        pane = self.tmux('new-window', '-P', '-F', '#{pane_id}', command)
        self.tmux('set-option', '-p', '-t', pane, '@pair_dir', str(self.pair))
        self.tmux('set-option', '-p', '-t', pane, '@pair_role', role)
        return pane

    def run_case(self, hook, stranger, name):
        done = self.tmp / f'{name}.done'
        caller = f"python3 {self.tmp / 'caller.py'} x {hook} {self.tmp / 'event.json'} {done}"
        if stranger:  # codex in the pane, and the claude it started runs the hook
            command = f"bash -c 'exec -a codex python3 {self.tmp / 'parent.py'} {caller}'"
        else:  # the pane's own claude runs the hook
            command = f"bash -c 'exec -a claude {caller}'"
        pane = self.pane(command)
        self.assertTrue(wait_for(done.exists), 'the hook did not run')
        return pane

    def events(self):
        return sorted(p.name for p in (self.pair / 'events').glob('*.json'))

    def markers(self):
        return sorted(p.name for p in self.pair.glob('foreign-*.json'))

    def test_the_workspace_hook_ignores_an_agent_started_inside_the_pane(self):
        hook = '\x1f'.join([sys.executable, str(WORKSPACE_PY), 'hook'])
        pane = self.run_case(hook, True, 'stranger')
        self.assertEqual(self.events(), [])  # Nothing reached the pair.
        self.assertEqual(len(self.markers()), 1)  # The pair hears of it once.
        self.assertEqual(self.tmux('display-message', '-p', '-t', pane, '#{@workspace_agent}'), '')  # Pane untouched.
        marker = json.loads(next(self.pair.glob('foreign-*.json')).read_text())
        self.assertEqual(marker['role'], 'coder')
        # The pane's own agent still reports as before.
        pane = self.run_case(hook, False, 'own')
        self.assertTrue(wait_for(lambda: len(self.events()) == 1, 5), self.events())
        self.assertEqual(self.tmux('display-message', '-p', '-t', pane, '#{@workspace_agent}'), 'claude')

    def test_the_relays_own_hook_ignores_it_too(self):
        hook = '\x1f'.join([sys.executable, str(AGENT_PAIR), 'hook'])
        self.env.update(AGENT_PAIR_DIR=str(self.pair), AGENT_PAIR_ROLE='coder')  # A launched agent's environment.
        self.run_case(hook, True, 'stranger-launched')
        self.assertEqual(self.events(), [])
        self.assertEqual(len(self.markers()), 1)
        self.run_case(hook, False, 'own-launched')
        self.assertTrue(wait_for(lambda: len(self.events()) == 1, 5), self.events())


def snapshot(folder):
    """Every entry under folder, never followed: a link's target, a file's bytes (None for a folder), and the entry's
    own modification time."""
    def content(path):
        return ('link', os.readlink(path)) if path.is_symlink() else None if path.is_dir() else path.read_bytes()
    return {str(p.relative_to(folder)): (content(p), p.lstat().st_mtime_ns) for p in sorted(folder.rglob('*'))}


class RelayRules(unittest.TestCase):
    """The forwarding hook checks the relay folder's saved rules before it writes anything there (review finding 8,
    Workspace half): a folder saved under a shape and protocol agent-pair's dispatch does not know stays byte-identical."""

    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix='relay-rules-'))
        self.addCleanup(shutil.rmtree, self.tmp, ignore_errors=True)
        self.socket = str(self.tmp / 'tmux.sock')
        self.asked = self.tmp / 'human-context.log'
        context = self.tmp / 'agent-pair'
        context.write_text(f'#!/bin/sh\necho "$@" >> {self.asked}\necho "Your answer goes to the human."\n')
        context.chmod(0o755)
        self.patch = mock.patch.dict(os.environ, {'WORKSPACE_TMUX_SOCKET': self.socket, 'WORKSPACE_AGENT_PAIR': str(context)})
        self.patch.start()
        self.addCleanup(self.patch.stop)
        for name in ('AGENT_PAIR_DIR', 'AGENT_PAIR_ROLE'):
            os.environ.pop(name, None)
        self.w = workspace_loader.load('workspace_relay_rules', WORKSPACE_PY)
        subprocess.run(['tmux', '-S', self.socket, '-f', '/dev/null', 'new-session', '-d', '-s', 't', 'sleep 1000'],
                       check=True)
        self.addCleanup(subprocess.run, ['tmux', '-S', self.socket, 'kill-server'], capture_output=True)
        self.pane = self.w.tmux('display-message', '-p', '-t', 't', '#{pane_id}').stdout.strip()

    def relay(self, name, config):
        """A relay folder holding what a hook could touch: events/, an urgent message for the coder, a status."""
        folder = self.tmp / name
        (folder / 'events').mkdir(parents=True)
        (folder / 'urgent' / 'coder').mkdir(parents=True)
        (folder / 'urgent' / 'coder' / '1-now.md').write_text('Stop and report.\n')
        (folder / 'status.json').write_text(json.dumps({'mode': 'running', 'coder_ready': True}))
        if config is not None:
            (folder / 'config.json').write_text(config if isinstance(config, str) else json.dumps(config))
        self.w.option(self.pane, '@pair_dir', str(folder))
        self.w.option(self.pane, '@pair_role', 'coder')
        return folder

    def fire(self):
        """Everything the Workspace's hook can do to a relay folder: a joined Claude's tool call, prompt and turn end,
        and the note that a stranger tried to speak for the pane."""
        for event in ({'hook_event_name': 'PreToolUse', 'tool_name': 'Bash'},
                      {'hook_event_name': 'UserPromptSubmit', 'session_id': 's', 'prompt': 'Use the 3090.'},
                      {'hook_event_name': 'Stop', 'session_id': 's', 'last_assistant_message': 'Done.'}):
            self.w.forward_to_pair(self.pane, event)
        self.w.note_foreign(self.pane, os.getpid())

    def test_a_folder_under_unknown_rules_stays_byte_identical(self):
        for name, config in (('four-v9', {'shape': 'four', 'protocol': 9}), ('pair-v9', {'protocol': 9}),
                             ('six', {'shape': 'six'}), ('unreadable', '{"shape": "four", '), ('a-list', '[1, 2]'),
                             ('pair-older', {'shape': 'pair'}), ('pair-before-shapes', None),
                             ('four-v2', {'shape': 'four'}), ('four-v3', {'shape': 'four', 'protocol': 3}),
                             ('four-v3-text', {'shape': 'four', 'protocol': '3'})):
            with self.subTest(name):
                folder = self.relay(name, config)
                before = snapshot(folder)
                time.sleep(0.01)
                self.fire()
                self.assertEqual(snapshot(folder), before)
                self.assertFalse(self.asked.exists(), 'agent-pair human-context was run for it')

    def test_a_config_link_to_a_file_that_is_gone_is_unreadable_not_absent(self):
        # A missing config.json is a pair's; a config.json that is a link to nothing is there and cannot be read, as
        # the relay's own reader (wb_relay.system.saved_config) takes it: the rules are unknown, so nothing changes.
        folder = self.relay('dangling', None)
        (folder / 'config.json').symlink_to(folder / 'gone' / 'config.json')
        before = snapshot(folder)
        self.assertEqual(before['config.json'][0], ('link', str(folder / 'gone' / 'config.json')))
        time.sleep(0.01)
        self.fire()
        self.assertEqual(snapshot(folder), before)
        self.assertFalse(self.asked.exists(), 'agent-pair human-context was run for it')
        self.assertIsNone(sys.modules['wb_workspace.processes'].relay_rules(folder))

    def test_folders_under_known_rules_still_hear_the_turns(self):
        for name, config in (('pair', {'shape': 'pair', 'protocol': 4}), ('three', {'shape': 'three', 'protocol': 4}),
                             ('four', {'shape': 'four', 'protocol': 4}), ('four-text', {'shape': 'four', 'protocol': '4'})):
            with self.subTest(name):
                folder = self.relay(name, config)
                self.fire()
                self.assertTrue((folder / 'heartbeat-coder').exists())
                self.assertEqual(len(list((folder / 'events').glob('*-coder.json'))), 2)   # the turn's two ends
                self.assertTrue((folder / f'foreign-coder-{os.getpid()}.json').exists())

    def test_the_known_rules_are_the_relays_own(self):
        # The Workspace cannot import the relay; it keeps a copy of the relay's table, and this keeps the two equal.
        sys.path.insert(0, str(HOME / '.local/share/workbench/lib'))
        try:
            from wb_relay import dispatch
        finally:
            sys.path.pop(0)
        hooks = sys.modules['wb_workspace.processes']
        self.assertEqual(hooks.KNOWN_RELAYS, set(dispatch.POLICIES))
        for number, config in enumerate(({}, {'shape': 'pair'}, {'shape': 'four'}, {'shape': 'four', 'protocol': 0},
                                         {'shape': 'four', 'protocol': ''}, {'shape': 'four', 'protocol': '3'},
                                         {'shape': 'four', 'protocol': 3}, {'shape': 'four', 'protocol': 4},
                                         {'protocol': 2}, {'shape': 'six', 'protocol': 1})):
            folder = self.tmp / f'config-{number}'
            folder.mkdir()
            (folder / 'config.json').write_text(json.dumps(config))
            self.assertEqual(hooks.relay_rules(folder), dispatch.protocol_of(config), config)


if __name__ == '__main__':
    unittest.main(verbosity=2)
