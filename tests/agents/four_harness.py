"""Stand-in Claudes in real panes on a private tmux server, for tests of relays of agents already running: a scratch
project, their own relay state, job claims, notify-send and power-off."""
import json
import os
from pathlib import Path
import shlex
import shutil
import subprocess
import sys
import tempfile
import time
import unittest
import uuid

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))
import support  # noqa: E402

HOME = support.home()   # the staged home, never the real one
PAIR = Path(os.environ.get('AGENT_PAIR_UNDER_TEST', HOME / '.local/bin/agent-pair'))
WORKSPACE = Path(os.environ.get('AGENT_PAIR_WORKSPACE_PY', HOME / '.local/share/workspace/workspace.py'))
FAKE = HERE / 'fake_agent.py'
CONF = HOME / '.config/tmux/workspace.conf'
NAMES = ('Agent 4', 'Agent 3', 'Agent 2', 'Agent 1')
ORDER = ('orchestrator', 'researcher', 'auditor', 'coder')


class FourWithFakes(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix='agent-pair-four-'))
        self.project = self.tmp / 'project'
        self.project.mkdir()
        self.socket = 'agent-pair-four-' + uuid.uuid4().hex[:8]
        quiet = self.tmp / 'bin'
        quiet.mkdir()
        (quiet / 'notify-send').write_text('#!/bin/sh\nprintf "%s\\n" "$*" >> ' + shlex.quote(str(self.tmp / 'notify.log'))
                                           + '\nexit 0\n')
        for name in ('claude', 'codex'):  # What a reopened relay starts (run-agent): the fake under the real names.
            (quiet / name).write_text(f'#!/bin/bash\nexec -a {name} {sys.executable} {FAKE} "$@"\n')
        for path in quiet.iterdir():
            path.chmod(0o755)
        self.marker = self.tmp / 'powered-off'
        poweroff = self.tmp / 'poweroff'
        poweroff.write_text(f'#!/bin/sh\necho off >> {shlex.quote(str(self.marker))}\n')
        poweroff.chmod(0o755)
        self.env = {k: v for k, v in os.environ.items() if k not in ('TMUX', 'TMUX_PANE', 'DISPLAY', 'WAYLAND_DISPLAY')}
        self.env.update(WORKSPACE_TMUX_SOCKET=self.socket, AGENT_PAIR_STATE=str(self.tmp / 'state'),
                        AGENT_PAIR_CLAIMS=str(self.tmp / 'claims'), AGENT_PAIR_BIN=str(PAIR),
                        WORKSPACE_AGENT_PAIR=str(PAIR),
                        AGENT_PAIR_CLAUDE_BIN=str(quiet / 'claude'), AGENT_PAIR_CODEX_BIN=str(quiet / 'codex'),
                        AGENT_PAIR_POWEROFF=str(poweroff), AGENT_PAIR_SAVE_COMMAND='true',
                        PATH=str(quiet) + ':' + os.environ['PATH'])
        self.relay = None

    def tearDown(self):
        errors = [line for line in self.log().splitlines() if 'Relay error' in line] if self.relay else []
        subprocess.run(['tmux', '-L', self.socket, 'kill-server'], capture_output=True)
        if errors:
            shutil.copy(self.relay / 'relay.log', Path(tempfile.gettempdir()) / f'failed-{self.id().rsplit(".", 1)[-1]}.relay.log')
        Path(os.environ.get('TMUX_TMPDIR') or '/tmp', f'tmux-{os.getuid()}', self.socket).unlink(missing_ok=True)
        self.addCleanup(shutil.rmtree, self.tmp, ignore_errors=True)
        self.assertEqual(errors, [], 'the relay hit an exception (log kept beside the test)')

    # --- helpers -------------------------------------------------------------------------------------------------
    def tmux(self, *args):
        return subprocess.run(['tmux', '-L', self.socket, *args], capture_output=True, text=True, env=self.env).stdout.strip()

    def cli(self, *args, check=True):
        result = subprocess.run([sys.executable, str(PAIR), *map(str, args)], env=self.env, capture_output=True,
                                text=True, timeout=60)
        if check:
            self.assertEqual(result.returncode, 0, result.stderr)
        return result

    def agent(self, kind, name, plan):
        """A stand-in Claude reporting through the Workspace hook, as a joined agent does. 'orchestrator' fakes follow
        their script; the others answer "Done: <first line>"."""
        log = self.tmp / name
        log.mkdir(exist_ok=True)
        hook = f'{sys.executable} {WORKSPACE} hook'
        hooks = {event: [{'hooks': [{'type': 'command', 'command': hook}]}]
                 for event in ('UserPromptSubmit', 'Stop', 'PreToolUse')}
        command = (f'FAKE_ROLE={kind} FAKE_LOG={shlex.quote(str(log))} FAKE_PLAN={shlex.quote(json.dumps(plan))} '
                   f'exec -a claude {sys.executable} {FAKE} --settings {shlex.quote(json.dumps({"hooks": hooks}))}')
        return 'bash -c ' + shlex.quote(command)

    def window(self, *commands):
        first = subprocess.run(['tmux', '-L', self.socket, '-f', str(CONF), 'new-session', '-d', '-P', '-F', '#{pane_id}',
                                '-s', 'work', '-x', '240', '-y', '60', '-c', str(self.project), commands[0]],
                               env=self.env, capture_output=True, text=True, check=True).stdout.strip()
        panes = [first] + [self.tmux('split-window', '-h', '-P', '-F', '#{pane_id}', '-t', first, '-c', str(self.project), c)
                           for c in commands[1:]]
        self.tmux('select-layout', '-t', first, 'tiled')
        for pane, name in zip(panes, NAMES):
            self.tmux('set-option', '-p', '-t', pane, '@name', name)
        time.sleep(1.5)
        return panes

    def status(self):
        try:
            return json.loads((self.relay / 'status.json').read_text())
        except (OSError, ValueError):
            return {}

    def log(self):
        path = self.relay / 'relay.log'
        return path.read_text() if path.exists() else ''

    def wait_for(self, check, timeout=60, what='condition'):
        deadline = time.monotonic() + timeout
        while time.monotonic() < deadline:
            status = self.status()
            if check(status):
                return status
            time.sleep(0.3)
        self.fail(f'Timed out waiting for {what}: {json.dumps(self.status())[:1500]}\n--- relay.log\n{self.log()}')

    def prompts(self, name, kind):
        path = self.tmp / name / f'fake-{kind}.jsonl'
        return [json.loads(line)['text'] for line in path.read_text().splitlines()
                if json.loads(line)['kind'] == 'prompt'] if path.exists() else []

    def heard(self, path):
        return [json.loads(line) for line in path.read_text().splitlines()] if path.exists() else []
