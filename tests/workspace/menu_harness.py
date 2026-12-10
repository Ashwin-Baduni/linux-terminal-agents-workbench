"""A real tmux client in a pseudo-terminal, for testing right-click menus without a screen.

The client is attached to a private tmux server; what it draws is fed into pyte (a terminal emulator), so a test can
read the screen as text, right-click a pane and click menu rows exactly as the mouse does. Needs pyte: run the tests
with `uv run --with pyte python ...`.
"""
import fcntl
import os
import pty
import select
import struct
import subprocess
import termios
import threading
import time

import pyte


class Screen(pyte.Screen):
    """pyte's screen, tolerant of the private status queries tmux sends when a client attaches (pyte raises on
    `private=True` there and its reading stops)."""
    def report_device_status(self, *args, **kwargs):
        pass

    def report_device_attributes(self, *args, **kwargs):
        pass

    def set_mode(self, *modes, **kwargs):
        super().set_mode(*modes, **{k: v for k, v in kwargs.items() if k == 'private'})

    def reset_mode(self, *modes, **kwargs):
        super().reset_mode(*modes, **{k: v for k, v in kwargs.items() if k == 'private'})


class Client:
    def __init__(self, socket, session, cols=160, rows=48, env=None, config=None):
        self.cols, self.rows = cols, rows
        self.screen = Screen(cols, rows)
        self.stream = pyte.ByteStream(self.screen)
        self.lock = threading.Lock()
        master, slave = pty.openpty()
        fcntl.ioctl(slave, termios.TIOCSWINSZ, struct.pack('HHHH', rows, cols, 0, 0))
        environment = dict(env or os.environ, TERM='xterm-256color')
        environment.pop('TMUX', None)
        command = ['tmux', '-L', socket, *(['-f', str(config)] if config else []), 'attach', '-t', session]
        self.process = subprocess.Popen(command, stdin=slave, stdout=slave, stderr=slave, env=environment,
                                        start_new_session=True, close_fds=True)
        os.close(slave)
        self.master = master
        self.running = True
        self.first_menu = False  # True right after a right-click: the first menu (-O) is open.
        self.reader = threading.Thread(target=self._read, daemon=True)
        self.reader.start()

    def _read(self):
        while self.running:
            ready, _, _ = select.select([self.master], [], [], 0.1)
            if ready:
                try:
                    data = os.read(self.master, 65536)
                except OSError:
                    return
                if not data:
                    return
                with self.lock:
                    try:
                        self.stream.feed(data)
                    except TypeError:
                        pass  # Another escape sequence pyte cannot handle: skip it rather than stop reading.

    def text(self):
        with self.lock:
            return '\n'.join(self.screen.display)

    def lines(self):
        with self.lock:
            return list(self.screen.display)

    def wait_for(self, needle, timeout=5.0):
        deadline = time.monotonic() + timeout
        while time.monotonic() < deadline:
            if needle in self.text():
                return True
            time.sleep(0.05)
        return False

    def wait_gone(self, needle, timeout=5.0):
        deadline = time.monotonic() + timeout
        while time.monotonic() < deadline:
            if needle not in self.text():
                return True
            time.sleep(0.05)
        return False

    def send(self, data):
        os.write(self.master, data if isinstance(data, bytes) else data.encode())

    def click(self, x, y, button=0, hover=None):
        """A mouse click at screen column x, row y (0-based), as xterm SGR mouse reports it.

        As a real terminal does: a menu opened with -O (the first right-click menu) asks for every pointer move and
        picks the row the pointer last moved over, so the pointer moves there first (35: a move with no button); other
        menus get no moves (to them a move with no button reads as a release, which closes them). hover=None: move
        only when the last thing done was a right-click (the first menu is open)."""
        if hover if hover is not None else self.first_menu:
            self.send(f'\x1b[<35;{x + 1};{y + 1}M')
            time.sleep(0.05)
        self.first_menu = False
        self.send(f'\x1b[<{button};{x + 1};{y + 1}M')
        time.sleep(0.05)
        self.send(f'\x1b[<{button};{x + 1};{y + 1}m')

    def right_click(self, x, y):
        self.click(x, y, button=2, hover=False)
        self.first_menu = True

    def find(self, label):
        """(x, y) of the first place this text is shown, or None."""
        for y, line in enumerate(self.lines()):
            x = line.find(label)
            if x >= 0:
                return x, y
        return None

    def click_label(self, label, timeout=5.0, hover=None):
        if not self.wait_for(label, timeout):
            raise AssertionError(f'{label!r} is not on screen:\n{self.text()}')
        time.sleep(0.15)  # The menu is drawn; let tmux finish opening it.
        found = self.find(label)
        if found is None:
            raise AssertionError(f'{label!r} went away:\n{self.text()}')
        self.click(found[0] + 1, found[1], hover=hover)

    def close(self):
        self.running = False
        try:
            self.process.terminate()
            self.process.wait(timeout=3)
        except Exception:
            self.process.kill()
        try:
            os.close(self.master)
        except OSError:
            pass
