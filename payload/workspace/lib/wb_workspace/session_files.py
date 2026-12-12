"""Where the agents keep their conversations: Claude's transcripts, Codex's session files, and which conversation
an agent pane is on."""
from __future__ import annotations

import contextlib
import os
from pathlib import Path
import re

from .system import CLAUDE_HOME, CODEX_HOME


SESSION_ID = re.compile(r'[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}')


def claude_transcript(conversation):
    """Where Claude keeps a conversation, if it still exists."""
    if not SESSION_ID.fullmatch(conversation or ''):
        return None
    return next(iter(sorted((CLAUDE_HOME / 'projects').glob(f'*/{conversation}.jsonl'))), None)


def codex_session(conversation):
    if not SESSION_ID.fullmatch(conversation or ''):
        return None
    return next(iter(sorted(CODEX_SESSIONS.glob(f'*/*/*/rollout-*-{conversation}.jsonl'))), None)


def conversation_of(p, agent, argv):
    """The conversation an agent pane is on: from Claude's hook, or the session file Codex writes, or the
    conversation it was started on."""
    if agent == 'claude':
        transcript = p['@workspace_transcript']
        if transcript and Path(transcript).is_file():
            return Path(transcript).stem
    else:
        session = open_session_file(p['pane_pid'])
        found = SESSION_ID.search(session.name) if session else None
        if found:
            return found[0]
        if SESSION_ID.fullmatch(p['@workspace_thread'] or ''):
            return p['@workspace_thread']
    started = ''
    if '--resume' in argv[:-1]:
        started = argv[argv.index('--resume') + 1]
    elif argv[1:2] == ['resume'] and len(argv) > 2:  # codex resume [options] ID
        started = argv[-1]
    return started if SESSION_ID.fullmatch(started) else ''


CODEX_SESSIONS = CODEX_HOME / 'sessions'


def open_session_files(pid):
    """The Codex session files a process (or one of its children) has open: the conversation a Codex on its own
    writes, any earlier one left open after /resume or /new, and those of agents it started."""
    pending, seen, found = [str(pid)], set(), set()
    while pending:
        current = pending.pop()
        if current in seen:
            continue
        seen.add(current)
        with contextlib.suppress(OSError):
            for fd in Path('/proc', current, 'fd').iterdir():
                with contextlib.suppress(OSError):
                    target = os.readlink(fd)
                    if target.startswith(str(CODEX_SESSIONS) + '/') and target.endswith('.jsonl'):
                        found.add(Path(target))
        with contextlib.suppress(OSError):
            pending += Path('/proc', current, 'task', current, 'children').read_text().split()
    return found


def open_session_file(pid):
    """The Codex session file a process (or one of its children) is writing, if any. With several open, the one
    written last."""
    def written(path):
        try:
            return path.stat().st_mtime
        except OSError:
            return 0
    return max(open_session_files(pid), key=written, default=None)
