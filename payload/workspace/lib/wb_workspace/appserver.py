"""A read-only client for the local Codex app server (JSON-RPC over its Unix WebSocket)."""
from __future__ import annotations

import base64
import json
import os
from pathlib import Path
import socket
import struct
import time


CODEX_DAEMON_DIR = Path('/tmp') / f'codex-daemon-{os.getuid()}'


class AppServer:
    """Read-only JSON-RPC requests over the local Codex Unix WebSocket."""
    def __init__(self):
        candidates = [Path(os.environ['CODEX_APP_SERVER_SOCKET'])] if os.environ.get('CODEX_APP_SERVER_SOCKET') else []
        runtime = Path(os.environ.get('XDG_RUNTIME_DIR', '/run/user/' + str(os.getuid())))
        candidates += sorted(runtime.glob('codex/**/app-server.sock'))
        candidates += sorted(p for p in CODEX_DAEMON_DIR.glob('*') if p.is_socket())
        if not candidates:
            raise OSError('Codex app server is not running.')
        # The daemon's folder also holds its update loop's socket, which drops this handshake, and the folder lists
        # them in no set order: the first one used to be taken, so the relay could not see a joined
        # Codex at all (READY never arrived). Each is tried until one answers.
        problem = None
        for candidate in candidates:
            try:
                self.connect(candidate)
                return
            except (OSError, ValueError, KeyError) as exc:
                problem = exc
                self.close()
        raise problem if isinstance(problem, OSError) else OSError(f'No Codex app server answered: {problem}')

    def connect(self, path):
        self.sock = socket.socket(socket.AF_UNIX)
        self.sock.settimeout(3)
        self.sock.connect(str(path))
        self.buffer = b''
        self.counter = 0
        key = base64.b64encode(os.urandom(16)).decode()
        self.sock.sendall(('GET / HTTP/1.1\r\nHost: localhost\r\nUpgrade: websocket\r\nConnection: Upgrade\r\n'
                          f'Sec-WebSocket-Key: {key}\r\nSec-WebSocket-Version: 13\r\n\r\n').encode())
        while b'\r\n\r\n' not in self.buffer:
            chunk = self.sock.recv(4096)
            if not chunk:
                raise OSError('Codex closed the connection before answering.')
            self.buffer += chunk
        header, self.buffer = self.buffer.split(b'\r\n\r\n', 1)
        if not header.startswith(b'HTTP/1.1 101'):
            self.close()
            raise OSError('Codex local connection was rejected.')
        self.request('initialize', {'clientInfo': {'name': 'workbench_workspace', 'title': 'Workspace', 'version': '1.0'},
                                    'capabilities': {'experimentalApi': True}})
        self.send({'method': 'initialized', 'params': {}})

    def close(self):
        if getattr(self, 'sock', None):
            self.sock.close()

    def read(self, count):
        while len(self.buffer) < count:
            chunk = self.sock.recv(max(4096, count - len(self.buffer)))
            if not chunk:
                raise OSError('Codex disconnected.')
            self.buffer += chunk
        result, self.buffer = self.buffer[:count], self.buffer[count:]
        return result

    def frame(self, data, opcode=1):
        mask = os.urandom(4)
        length = len(data)
        header = bytes([0x80 | opcode, 0x80 | (length if length < 126 else 126 if length < 65536 else 127)])
        if length >= 126:
            header += struct.pack('!H' if length < 65536 else '!Q', length)
        self.sock.sendall(header + mask + bytes(b ^ mask[i % 4] for i, b in enumerate(data)))

    def send(self, value):
        self.frame(json.dumps(value).encode())

    def receive(self):
        fragments = b''
        while True:
            first, second = self.read(2)
            count = second & 127
            if count in (126, 127):
                count = struct.unpack('!H' if count == 126 else '!Q', self.read(2 if count == 126 else 8))[0]
            if count > 32 * 1024 * 1024:
                raise OSError('Codex response is too large.')
            mask = self.read(4) if second & 128 else None
            data = self.read(count)
            if mask:
                data = bytes(b ^ mask[i % 4] for i, b in enumerate(data))
            opcode = first & 15
            if opcode == 8:
                raise OSError('Codex closed the connection.')
            if opcode == 9:
                self.frame(data, 10)
                continue
            if opcode == 10:
                continue
            fragments += data
            if first & 128:
                return json.loads(fragments)

    def request(self, method, params):
        if method not in ('initialize', 'thread/list', 'thread/turns/list'):
            raise ValueError('Workspace only makes read-only Codex requests.')
        self.counter += 1
        identifier = self.counter
        self.send({'id': identifier, 'method': method, 'params': params})
        deadline = time.monotonic() + 5
        while time.monotonic() < deadline:
            result = self.receive()
            if result.get('id') == identifier:
                if 'error' in result:
                    raise OSError(str(result['error']))
                return result['result']
        raise OSError('Codex request timed out.')
