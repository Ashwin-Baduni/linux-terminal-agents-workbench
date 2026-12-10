#!/usr/bin/env python3
"""An agent started inside another agent's pane must not speak for that pane (2026-12-09).

In a real pair the coder (Codex) ran `ghostty -e claude --model opus` from its pane. The new Claude inherited
TMUX_PANE, so its hooks labelled the pane and reported to the pair as the coder. Real processes on a private tmux
server: a fake "codex" in a pane starts a fake "claude", which fires the Workspace hook and the relay's hook.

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

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import support  # noqa: E402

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
        (self.pair / 'status.json').write_text(json.dumps({'mode': 'running'}))
        (self.tmp / 'event.json').write_text(json.dumps({'hook_event_name': 'UserPromptSubmit', 'session_id': 'stray',
                                                         'prompt': 'The owner assigns both jobs to you.'}))
        self.env = {k: v for k, v in os.environ.items() if k not in ('TMUX', 'TMUX_PANE', 'AGENT_PAIR_DIR', 'AGENT_PAIR_ROLE')}
        self.env.update(WORKSPACE_TMUX_SOCKET=self.socket, AGENT_PAIR_WORKSPACE_PY=str(WORKSPACE_PY),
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


if __name__ == '__main__':
    unittest.main(verbosity=2)
