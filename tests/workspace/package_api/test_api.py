#!/usr/bin/env python3
"""The Workspace's API for other components (wb_workspace.api), loaded from the staged home's library folder as an
installed home has it: exactly seven names, each with the arguments, results, exceptions and locking the relay relies
on; nothing else is reached by importing it; workspace.py hands out the same objects; and the entry file finds the
package with or without a `current` generation link.

Run: tests/run.py workspace (a few seconds; or run this file directly).
"""
import json
import os
from pathlib import Path
import shutil
import signal
import socket
import struct
import subprocess
import sys
import tempfile
import threading
import time
import unittest
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
import support  # noqa: E402

HOME = support.home()   # the staged home, never the real one
LIBRARY = HOME / '.local/share/workbench/lib'
# Where the staged home's packages are, found as the entry files' bootstrap finds them: the generation lib/current
# points to (the installer and staging keep generations), else lib/ itself.
PACKAGES = Path(os.path.realpath(LIBRARY / 'current')) if os.path.lexists(LIBRARY / 'current') else LIBRARY
ENTRY = HOME / '.local/share/workspace/workspace.py'
NAMES = ['agent_name_lock', 'next_agent_name', 'pane_agent_pid', 'calling_agent_pid', 'AppServer',
         'open_session_files', 'open_session_file']
# What importing the API may load of the package: the API and the modules its names live in.
ALLOWED = {'wb_workspace', 'wb_workspace.api', 'wb_workspace.appserver', 'wb_workspace.panes',
           'wb_workspace.processes', 'wb_workspace.session_files', 'wb_workspace.system'}


def purge():
    for name in [n for n in sys.modules if n == 'wb_workspace' or n.startswith('wb_workspace.')]:
        del sys.modules[name]


def python(code, env=None, **kwargs):
    """Run Python code in a child process with the suite's environment (plus env); its stdout, stripped."""
    done = subprocess.run([sys.executable, '-c', code], env=dict(os.environ, **(env or {})), capture_output=True,
                          text=True, timeout=30, **kwargs)
    if done.returncode:
        raise AssertionError(done.stderr)
    return done.stdout.strip()


class Api(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = Path(tempfile.mkdtemp(prefix='workspace-api-'))
        cls.socket = str(cls.tmp / 'tmux.sock')
        cls.env = {'WORKSPACE_STATE_DIR': str(cls.tmp / 'state'), 'WORKSPACE_TMUX_SOCKET': cls.socket,
                   'CODEX_HOME': str(cls.tmp / 'codex'), 'XDG_RUNTIME_DIR': str(cls.tmp / 'runtime')}
        cls.patch = mock.patch.dict(os.environ, cls.env)
        cls.patch.start()
        purge()
        sys.path.insert(0, str(PACKAGES))
        import wb_workspace.api
        cls.api = wb_workspace.api
        # Never the machine's own Codex daemon: the folder it would look in is one of this test's.
        cls.appserver = sys.modules['wb_workspace.appserver']
        cls.appserver.CODEX_DAEMON_DIR = cls.tmp / 'codex-daemon'

    @classmethod
    def tearDownClass(cls):
        subprocess.run(['tmux', '-S', cls.socket, 'kill-server'], capture_output=True)
        cls.patch.stop()
        sys.path.remove(str(PACKAGES))
        purge()
        shutil.rmtree(cls.tmp, ignore_errors=True)

    def start(self, *args):
        """A process in a process group of its own, ended with everything it started when the test ends."""
        process = subprocess.Popen([str(a) for a in args], stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                                   stderr=subprocess.DEVNULL, start_new_session=True)
        self.addCleanup(process.wait, 5)
        self.addCleanup(lambda: process.poll() is None and os.killpg(process.pid, signal.SIGKILL))
        return process

    def tmux(self, *args):
        return subprocess.run(['tmux', '-S', self.socket, *args], capture_output=True, text=True, check=True).stdout.strip()

    def children(self, pid, count=1, wait=5.0):
        """The process's children once it has count of them, each already running its own program."""
        deadline = time.monotonic() + wait
        while time.monotonic() < deadline:
            found = [int(p) for p in Path(f'/proc/{pid}/task/{pid}/children').read_text().split()]
            if len(found) >= count and all(Path(f'/proc/{p}/cmdline').read_bytes()[:4] != b'bash' for p in found):
                return found
            time.sleep(0.05)
        raise AssertionError(f'process {pid} did not start {count} children')

    # --- the names ---------------------------------------------------------------------------------------------------
    def test_exactly_the_seven_names(self):
        self.assertEqual(self.api.__all__, NAMES)
        public = {n for n, v in vars(self.api).items() if not n.startswith('_') and not isinstance(v, type(os))}
        self.assertEqual(public, set(NAMES))
        self.assertIsInstance(self.api.AppServer, type)

    def test_importing_it_reaches_no_dialog_palette_menu_or_monitor(self):
        loaded = json.loads(python(f'import json, sys\nsys.path.insert(0, {str(PACKAGES)!r})\nimport wb_workspace.api\n'
                                   'print(json.dumps(sorted(sys.modules)))'))
        package = {name for name in loaded if name.split('.')[0] == 'wb_workspace'}
        self.assertEqual(package - ALLOWED, set())
        self.assertFalse({'menu', 'palette', 'workspace_palette', 'listbox'} & set(loaded))

    def test_workspace_py_hands_out_the_same_objects(self):
        # The relay loads workspace.py by path until it imports the API; both must give the same functions.
        same = json.loads(python(
            'import importlib.util, json\n'
            f'spec = importlib.util.spec_from_file_location("workspace_control", {str(ENTRY)!r})\n'
            'entry = importlib.util.module_from_spec(spec); spec.loader.exec_module(entry)\n'
            'import wb_workspace.api as api\n'
            f'print(json.dumps([getattr(entry, n) is getattr(api, n) for n in {NAMES!r}]))'))
        self.assertEqual(same, [True] * len(NAMES))

    # --- each name at work -------------------------------------------------------------------------------------------
    def test_the_naming_lock_is_one_flock_in_the_state_folder(self):
        lock = self.tmp / 'state' / 'agent-names.lock'
        probe = ('import fcntl, sys\nwith open(sys.argv[1], "a") as f:\n'
                 '    try:\n        fcntl.flock(f, fcntl.LOCK_EX | fcntl.LOCK_NB)\n    except BlockingIOError:\n'
                 '        sys.exit(3)\n')
        with self.api.agent_name_lock():
            self.assertTrue(lock.is_file())
            held = subprocess.run([sys.executable, '-c', probe, str(lock)], timeout=10)
        free = subprocess.run([sys.executable, '-c', probe, str(lock)], timeout=10)
        self.assertEqual((held.returncode, free.returncode), (3, 0))

    def test_next_agent_name_takes_the_lowest_free_number_in_the_whole_workspace(self):
        subprocess.run(['tmux', '-S', self.socket, '-f', '/dev/null', 'new-session', '-d', '-s', 'api', '-x', '200',
                        '-y', '50', 'sleep 600'], check=True)
        first = self.tmux('display-message', '-p', '-t', 'api', '#{pane_id}')
        self.tmux('set-option', '-p', '-t', first, '@name', 'Agent 1')
        third = self.tmux('split-window', '-P', '-F', '#{pane_id}', '-t', first, 'sleep 600')
        self.tmux('set-option', '-p', '-t', third, '@name', 'Agent 3')
        other = self.tmux('new-window', '-P', '-F', '#{pane_id}', '-t', 'api:', 'sleep 600')
        self.tmux('set-option', '-p', '-t', other, '@name', 'Agent 4')   # another window of the same workspace
        self.assertEqual(self.api.next_agent_name(first), 'Agent 2')
        self.tmux('set-option', '-p', '-t', first, '@name', 'Directory')
        self.assertEqual(self.api.next_agent_name(third), 'Agent 1')
        self.tmux('kill-server')
        with self.assertRaises(ValueError):   # tmux cannot answer for the pane
            self.api.next_agent_name(third)

    def test_pane_agent_pid_is_the_shallowest_agent_under_the_pane(self):
        shell = self.start('bash', '-c', '(exec -a claude bash -c "exec -a codex sleep 600 & wait") & wait')
        below = self.children(shell.pid)
        self.children(below[0])
        self.assertEqual(self.api.pane_agent_pid(shell.pid), below[0])   # the Claude, not the Codex it started
        self.assertEqual(self.api.pane_agent_pid(str(shell.pid)), below[0])   # tmux gives the pid as text
        plain = self.start('bash', '-c', 'sleep 600 & wait')
        self.children(plain.pid)
        self.assertIsNone(self.api.pane_agent_pid(plain.pid))
        self.assertIsNone(self.api.pane_agent_pid('no-such-pid'))

    def test_calling_agent_pid_is_the_nearest_agent_above_the_caller(self):
        out = self.tmp / 'calling.json'
        inner = (f'import json, os, sys\nsys.path.insert(0, {str(PACKAGES)!r})\nimport wb_workspace.api as api\n'
                 f'open({str(out)!r}, "w").write(json.dumps([api.calling_agent_pid(), os.getppid()]))\n')
        script = self.tmp / 'inner.py'
        script.write_text(inner)
        # The interpreter by its full path: in a process called codex, sys.executable would be looked up as codex.
        agent = self.start('bash', '-c', f'exec -a codex {sys.executable} -c "import subprocess; '
                                         f'subprocess.run([\'{sys.executable}\', \'{script}\'])"')
        agent.wait(20)
        calling, parent = json.loads(out.read_text())
        self.assertEqual(calling, parent)
        self.assertEqual(calling, agent.pid)

    def test_open_session_files_and_the_single_file_form(self):
        sessions = self.tmp / 'codex/sessions/2026/12/01'
        sessions.mkdir(parents=True)
        older, newer = (sessions / f'rollout-2026-12-01T10-00-0{n}-{n}{"0" * 7}-0000-0000-0000-000000000000.jsonl'
                        for n in (1, 2))
        stray = self.tmp / 'elsewhere.jsonl'
        for path in (older, newer, stray):
            path.write_text('{}\n')
        os.utime(older, (time.time() - 60, time.time() - 60))
        holder = ('import subprocess, sys, time\nkeep = [open(p) for p in sys.argv[1:-1]]\n'
                  'child = subprocess.Popen([sys.executable, "-c", "import sys, time; f = open(sys.argv[1]); '
                  'time.sleep(600)", sys.argv[-1]])\ntime.sleep(600)\n')
        process = self.start(sys.executable, '-c', holder, older, stray, newer)
        self.children(process.pid)
        deadline = time.monotonic() + 5
        while time.monotonic() < deadline and len(self.api.open_session_files(process.pid)) < 2:
            time.sleep(0.05)
        self.assertEqual(self.api.open_session_files(process.pid), {older, newer})   # its child's file counts too
        self.assertEqual(self.api.open_session_file(process.pid), newer)            # the one written last
        idle = self.start('sleep', '600')
        self.assertEqual((self.api.open_session_files(idle.pid), self.api.open_session_file(idle.pid)), (set(), None))

    def test_app_server_reads_only_and_says_when_none_answers(self):
        with self.assertRaises(OSError):   # no socket anywhere
            self.api.AppServer()
        path = self.tmp / 'app-server.sock'
        server = socket.socket(socket.AF_UNIX)
        server.bind(str(path))
        server.listen(1)
        self.addCleanup(server.close)
        threading.Thread(target=fake_app_server, args=(server,), daemon=True).start()
        with mock.patch.dict(os.environ, {'CODEX_APP_SERVER_SOCKET': str(path)}):
            client = self.api.AppServer()
        try:
            self.assertEqual(client.request('thread/list', {})['data'], [{'id': 'thread-1'}])
            with self.assertRaises(ValueError):
                client.request('turn/start', {})
        finally:
            client.close()


def fake_app_server(server):
    """Codex's app server, as little as the client needs: the WebSocket upgrade, then a reply to each request."""
    try:
        connection, _ = server.accept()
    except OSError:
        return
    with connection:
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
                count = take(2)[1] & 127
                if count == 126:
                    count = struct.unpack('!H', take(2))[0]
                mask = take(4)
                message = json.loads(bytes(b ^ mask[i % 4] for i, b in enumerate(take(count))))
                if 'id' in message:
                    result = {'data': [{'id': 'thread-1'}]} if message['method'] == 'thread/list' else {}
                    payload = json.dumps({'id': message['id'], 'result': result}).encode()
                    connection.sendall(bytes([0x81, len(payload)]) + payload)
        except OSError:
            return


class EntryBootstrap(unittest.TestCase):
    """workspace.py finds the package under the home it runs with: in lib/ itself, or in the generation lib/current
    points to once the installer keeps generations."""

    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix='workspace-bootstrap-'))
        self.addCleanup(shutil.rmtree, self.tmp, ignore_errors=True)
        self.home = self.tmp / 'home'
        entry = self.home / '.local/share/workspace/workspace.py'
        entry.parent.mkdir(parents=True)
        shutil.copy(ENTRY, entry)
        self.lib = self.home / '.local/share/workbench/lib'
        self.lib.mkdir(parents=True)

    def found(self):
        return python('import runpy, sys\nfrom pathlib import Path\n'
                      'runpy.run_path(str(Path.home() / ".local/share/workspace/workspace.py"))\n'
                      'print(sys.modules["wb_workspace"].__file__)', env={'HOME': str(self.home)})

    def test_without_generations_it_uses_lib_itself(self):
        shutil.copytree(PACKAGES / 'wb_workspace', self.lib / 'wb_workspace')
        self.assertEqual(Path(self.found()), self.lib / 'wb_workspace/__init__.py')

    def test_with_a_current_link_it_uses_that_generation(self):
        shutil.copytree(PACKAGES / 'wb_workspace', self.lib / 'gen-2/wb_workspace')
        (self.lib / 'current').symlink_to('gen-2')
        self.assertEqual(Path(self.found()), (self.lib / 'gen-2/wb_workspace/__init__.py').resolve())


if __name__ == '__main__':
    unittest.main(verbosity=2)
