"""A test's own private corner for a real relay on real tmux: a scratch project, a private tmux socket, its own relay
state, job claims and notify-send, and stand-ins under the names claude and codex. Every process it starts is ended."""
import atexit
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

STAGE = support.home()
PAIR = STAGE / '.local/bin/agent-pair'
# No test reads or writes the real relay state (the PC-wide shutdown choice lives there) or sees the real job claims.
SANDBOX = Path(tempfile.mkdtemp(prefix='agent-pair-harness-state-'))
os.environ['AGENT_PAIR_STATE'] = str(SANDBOX / 'state')
os.environ['AGENT_PAIR_CLAIMS'] = str(SANDBOX / 'claims')
atexit.register(shutil.rmtree, SANDBOX, ignore_errors=True)
FAKE = HERE / 'fake_agent.py'


class PairTest(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix='agent-pair-offline-'))
        self.project = self.tmp / 'project'
        self.project.mkdir()
        self.socket = 'agent-pair-offline-' + uuid.uuid4().hex[:8]
        quiet = self.tmp / 'bin'  # A silent notify-send keeps test runs off the desktop; it logs what it was asked.
        quiet.mkdir()
        (quiet / 'notify-send').write_text('#!/bin/sh\nprintf "%s\\n" "$*" >> ' + shlex.quote(str(self.tmp / 'notify.log'))
                                           + '\nexit 0\n')
        for name in ('claude', 'codex'):  # Launched fakes show up as the real agent names do.
            (quiet / name).write_text(f'#!/bin/bash\nexec -a {name} {sys.executable} {FAKE} "$@"\n')
        for path in quiet.iterdir():
            path.chmod(0o755)
        # AGENT_PAIR_BIN: the relay, the agents' hooks and restarts run the same file as `start` (a copy under test,
        # or the installed one); without it they ran the installed file whatever PAIR pointed at.
        self.env = dict(os.environ, WORKSPACE_TMUX_SOCKET=self.socket, AGENT_PAIR_STATE=str(self.tmp / 'state'),
                        AGENT_PAIR_CLAIMS=str(self.tmp / 'claims'),
                        AGENT_PAIR_BIN=str(PAIR),
                        AGENT_PAIR_CLAUDE_BIN=str(quiet / 'claude'), AGENT_PAIR_CODEX_BIN=str(quiet / 'codex'),
                        PATH=str(quiet) + ':' + os.environ['PATH'])
        for name in ('TMUX', 'TMUX_PANE'):
            self.env.pop(name, None)

    def tearDown(self):
        subprocess.run(['tmux', '-L', self.socket, 'kill-server'], capture_output=True)
        # tmux leaves the socket file behind; remove it so test runs don't pile them up.
        Path(os.environ.get('TMUX_TMPDIR') or '/tmp', f'tmux-{os.getuid()}', self.socket).unlink(missing_ok=True)
        # The test's own processes (a stand-in agent's last hook, the relay) may still be finishing: let them end before
        # their folder goes, and stop what is left, so nothing of this test runs on into the next one.
        self.end_own_processes()
        shutil.rmtree(self.tmp, ignore_errors=True)

    def own_processes(self):
        """Processes started for this test: they carry its state folder in their environment."""
        marker = ('AGENT_PAIR_STATE=' + str(self.tmp / 'state')).encode()
        found = []
        for entry in Path('/proc').iterdir():
            if not entry.name.isdigit() or int(entry.name) == os.getpid():
                continue
            try:
                if marker in (entry / 'environ').read_bytes().split(b'\0'):
                    found.append(int(entry.name))
            except OSError:
                continue
        return found

    def end_own_processes(self, grace=5.0):
        """Wait for this test's processes to exit; stop what is still running after the grace period."""
        deadline = time.monotonic() + grace
        while (left := self.own_processes()) and time.monotonic() < deadline:
            time.sleep(0.1)
        for pid in left:
            try:
                os.kill(pid, 15)
            except ProcessLookupError:
                pass
        deadline = time.monotonic() + 2.0
        while self.own_processes() and time.monotonic() < deadline:
            time.sleep(0.1)

    def status(self):
        try:
            return json.loads((self.pair / 'status.json').read_text())
        except (OSError, ValueError):
            return {}

    def wait_for(self, check, timeout=30, what='condition'):
        deadline = time.monotonic() + timeout
        while time.monotonic() < deadline:
            status = self.status()
            try:
                if check(status):
                    return status
            except KeyError:
                pass  # The relay has not written that field yet.
            time.sleep(0.3)
        log = (self.pair / 'relay.log').read_text() if (self.pair / 'relay.log').exists() else ''
        self.fail(f'Timed out waiting for {what}. Status: {self.status()}\nRelay log:\n{log}')

    def prompts(self, role, kind='prompt'):
        path = self.pair / f'fake-{role}.jsonl'
        if not path.exists():
            return []
        return [json.loads(line)['text'] for line in path.read_text().splitlines() if json.loads(line)['kind'] == kind]
