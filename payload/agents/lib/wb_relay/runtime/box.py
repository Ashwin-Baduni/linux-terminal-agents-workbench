"""The answer box a relay opens by itself (decision: the-question-banner): for the question a banner would have shown,
once the person has given no keyboard or pointer input for a moment, one self-opened box per desktop at a time.

The relay only decides when. The box is the Workspace's own, started the way a click on a banner starts it, and it
says with its exit code whether it was shown. The locks that keep one self-opened box per desktop are here, shared with
`agent-pair action`, with the mark a box that was shown leaves; the Workspace's menu takes the same files."""
from __future__ import annotations

import contextlib
import fcntl
import os
from pathlib import Path
import re
import shlex
import shutil
import tempfile

from .. import system
from ..system import Late

idle_process = Late(system, 'idle_process')
time = Late(system, 'time')

QUIET_MS = 2000            # this long without input, and the box opens
NO_READING_SECONDS = 5     # the desktop says nothing: open after this
LONGEST_SECONDS = 60       # he never pauses: open anyway
READ_EVERY, READ_TIMEOUT = 0.5, 1.0
BOX_BUSY, BOX_UNSHOWN = 4, 3   # what a self-opened box ends with when it was not shown (menu.py ends with the same)
BOXES_LOCK, OPENING_LOCK = 'answer-box.lock', 'answer-opening.lock'   # held shared by every box; by a self-opened one
QUESTION_MODES = ('box', 'banner', 'none')


def question_mode():
    """How a question reaches the person: 'box' (the answer box opens by itself), 'banner', or 'none' (the ten-second
    notice). AGENT_PAIR_QUESTION names it; unset, AGENT_PAIR_BANNER=none means none (the tests and the trials set it,
    so no relay of theirs opens anything), else box."""
    named = os.environ.get('AGENT_PAIR_QUESTION')
    if named in QUESTION_MODES:
        return named
    return 'none' if os.environ.get('AGENT_PAIR_BANNER') == 'none' else 'box'


def screen_reachable():
    """Whether the environment names a screen that is there: DISPLAY, or a Wayland socket that exists. Without one a
    toolkit may fall back to the desktop's own socket, so nothing is started at all."""
    if os.environ.get('DISPLAY'):
        return True
    named = os.environ.get('WAYLAND_DISPLAY')
    if not named:
        return False
    path = Path(named) if named.startswith('/') else Path(os.environ.get('XDG_RUNTIME_DIR') or '/nonexistent') / named
    return path.is_socket()


def idle_command():
    """The command that reads the desktop's idle time, or None: no reading. The bus is the one the environment names,
    or the one in its runtime folder, given by address so that none is ever started. AGENT_PAIR_IDLE names another
    command, or 'none'."""
    named = os.environ.get('AGENT_PAIR_IDLE')
    if named == 'none':
        return None
    if named:
        return shlex.split(named)
    address = os.environ.get('DBUS_SESSION_BUS_ADDRESS')
    folder = os.environ.get('XDG_RUNTIME_DIR')
    if not address and folder and (Path(folder) / 'bus').exists():
        address = f'unix:path={folder}/bus'
    if not address or not shutil.which('gdbus'):
        return None
    return ['gdbus', 'call', '--address', address, '--dest', 'org.gnome.Mutter.IdleMonitor', '--object-path',
            '/org/gnome/Mutter/IdleMonitor/Core', '--method', 'org.gnome.Mutter.IdleMonitor.GetIdletime']


def box_folder():
    """Where the answer boxes' lock files are (the same folder menu.py uses)."""
    return Path(os.environ.get('XDG_RUNTIME_DIR') or tempfile.gettempdir()) / f'agent-relay-{os.getuid()}'


def question_file(relay_id, number, kind):
    """The name of a question's own file: its answer box's lock ('lock'), or the mark that its box was shown."""
    name = re.sub(r'[^A-Za-z0-9_-]', '_', str(relay_id))
    return f'answer-{name}-q{number}.{kind}'


def lock_taken(name):
    """Whether someone holds this lock file now; False when there is none. Raises OSError when that cannot be asked:
    such a lock is neither free nor held."""
    try:
        handle = open(box_folder() / name)
    except FileNotFoundError:
        return False
    with handle:
        try:
            fcntl.flock(handle, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            return True
    return False


def was_shown(relay_id, number):
    """Whether this question's box has been in front of the person, however it was opened."""
    return (box_folder() / question_file(relay_id, number, 'shown')).exists()


def mark_shown(relay_id, number):
    with contextlib.suppress(OSError):
        box_folder().mkdir(mode=0o700, parents=True, exist_ok=True)
        (box_folder() / question_file(relay_id, number, 'shown')).touch()


def shared_box_lock():
    """Held by an answer box the person opened, so that no box opens over it by itself. Returns the handle to close, or
    None where no lock file can be made."""
    try:
        box_folder().mkdir(mode=0o700, parents=True, exist_ok=True)
        handle = open(box_folder() / BOXES_LOCK, 'a')
    except OSError:
        return None
    with contextlib.suppress(OSError):
        fcntl.flock(handle, fcntl.LOCK_SH)
    return handle


def first_output(stream):
    """What a reader that has ended wrote, at most 4 KB, never waiting for more: a process it started may still hold
    its output open."""
    with contextlib.suppress(OSError, ValueError):
        os.set_blocking(stream.fileno(), False)
    return stream.read(4096) or b''


class Opener:
    """The relay's side of the self-opened box: which question waits, since when, and the box now showing."""

    def __init__(self):
        self.mode = question_mode()
        self.done = set()      # its box was shown: never opened again
        self.waiting, self.since, self.unread = None, 0.0, False
        self.behind = None     # the question said to be waiting for another answer box
        self.child = None      # (question id, the process of the box started for it)
        self.failed = False    # it cannot be shown here: a question keeps the ten-second notice
        self.reading, self.asked_at = None, float('-inf')
        self.retired = []      # killed readers that have not ended yet: collected later, never waited for
        self.clock = lambda: time.monotonic()

    @property
    def covers(self):
        return self.mode == 'box' and not self.failed

    def collect(self):
        """How the box started earlier ended: why one cannot be shown here, or ''."""
        if self.child is None:
            return ''
        key, process = self.child
        code = process.poll()
        if code is None:
            return ''
        self.child = None
        if code == BOX_BUSY:
            return ''            # another box was first: this question waits on
        if code != 0:
            return 'the Workspace could not show it'
        self.done.add(key)
        return ''

    def wait_for(self, key):
        """The question now waiting for a pause in his input; its wait starts when it becomes that one."""
        if key != self.waiting:
            self.drop_reading()
            self.waiting, self.since, self.unread = key, self.clock(), False

    def drop_reading(self):
        process, self.reading = self.reading, None
        self.retired = [old for old in self.retired if old.poll() is None]
        if process is None:
            return
        with contextlib.suppress(OSError):
            process.kill()
        process.stdout.close()
        if process.poll() is None:
            self.retired.append(process)

    def read_idle(self):
        """(whether a reading ended now, its milliseconds or None), without waiting for one. A reading that ended but
        was taken longer ago than a second says nothing about now: it is thrown away and another is taken."""
        now = self.clock()
        if self.reading is not None:
            code, old = self.reading.poll(), now - self.asked_at >= READ_TIMEOUT
            if code is None:
                if not old:
                    return False, None
                self.drop_reading()
                return True, None
            found = re.search(rb'uint64 (\d{1,12})\b', first_output(self.reading.stdout)) if code == 0 else None
            self.drop_reading()
            if found is None:
                return True, None
            if not old:
                return True, int(found[1])
        if now - self.asked_at >= READ_EVERY:
            self.asked_at = now
            command = idle_command()
            if command is None:
                return True, None
            try:
                self.reading = idle_process(command)
            except OSError:
                return True, None
        return False, None

    def quiet(self):
        """Whether this is the moment: he has paused, or has not for a minute, or the desktop cannot say."""
        ended, idle = self.read_idle()
        if ended:
            self.unread = idle is None
        waited = self.clock() - self.since
        if waited >= LONGEST_SECONDS:
            return True
        if ended and idle is not None:
            return idle >= QUIET_MS
        return self.unread and waited >= NO_READING_SECONDS
