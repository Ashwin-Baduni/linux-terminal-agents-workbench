"""What the runtime reads off text without acting on it: the message headers, an agent's own notices, a turn's origin
in a transcript, question lines and numbers, error names and retry waits, and the words a strip uses for times."""
from __future__ import annotations

import json
import re

from .. import system
from .settings import RETRY_SCALE, RETRY_WAITS
from ..system import Late

time = Late(system, 'time')


# Every relayed message opens with a header naming its sender and receiver, such as
# "[orchestrator → coder]". The arrow travels intact through Claude Code and Codex (tested both
# ways); "@" is avoided because both open a file picker on it. A four-agent relay's headers also name the sender's
# pane ("[auditor · Agent 2 → coder]"), and the human's task and answer travel as "[the human → orchestrator · the
# task]" and "[the human's answer → orchestrator]".
RELAYED = re.compile(r"\[(?:orchestrator|coder|relay|researcher|auditor|the human(?:'s answer)?)(?: · [^\]\n→]*)? → "
                     r"(?:orchestrator|coder|researcher|auditor)(?: · [^\]\n]*)?\]")


def header(sender, receiver, extra=''):
    return f'[{sender} → {receiver}' + (f' · {extra}' if extra else '') + ']'


# Messages an agent's own tool sends itself, such as Claude Code's notice that a background command
# finished, or a message from one of its own helper agents (18 of 51 "You messaged" lines in one project's pairs
# in a scan of real pairs; one closed the orchestrator's open question). They continue the agent's work; they are not the
# human talking.
AUTOMATIC = re.compile(r'\s*<(task-notification|system-reminder|local-command-stdout|bash-notification|agent-message)\b')
# Claude Code's StopFailure names and Codex's codexErrorInfo names.
RATE_LIMITS = {'rate_limit', 'usageLimitExceeded', 'rateLimitExceeded'}
PERMANENT = {'authentication_failed', 'oauth_org_not_allowed', 'account_on_hold', 'verification_required', 'billing_error',
             'invalid_request', 'model_not_found', 'cloud_credential_error', 'unauthorized', 'badRequest',
             'contextWindowExceeded', 'sessionBudgetExceeded', 'cyberPolicy', 'misalignmentPolicyViolation',
             'sandboxError', 'threadRollbackFailed', 'tooManyDenials'}


def transcript_origin(path, prompt_id):
    """'automatic' when Claude's transcript says nobody typed the turn (a scheduled check-in or a background
    notice), 'typed' when someone did, None when the transcript cannot tell."""
    try:
        with open(path, 'rb') as file:
            file.seek(0, 2)
            file.seek(max(0, file.tell() - 1024 * 1024))
            lines = file.read().splitlines()
    except OSError:
        return None
    for line in lines:
        if prompt_id.encode() not in line:
            continue
        try:
            row = json.loads(line)
        except ValueError:
            continue
        # The prompt's own line; the turn's tool results carry the same id but say nothing of who started it.
        if (isinstance(row, dict) and row.get('type') == 'user' and row.get('promptId') == prompt_id
                and ('turnOrigin' in row or isinstance((row.get('message') or {}).get('content'), str))):
            automatic = row.get('promptSource') == 'system' or row.get('turnOrigin') in ('scheduled', 'task_notification')
            return 'automatic' if automatic else 'typed'
    return None


def tool_running(path):
    """Whether Claude's transcript ends inside a tool call: one with no result yet. A long call reports nothing until it
    ends, and its screen does not always read as busy."""
    try:
        with open(path, 'rb') as file:
            file.seek(0, 2)
            file.seek(max(0, file.tell() - 1024 * 1024))
            lines = file.read().splitlines()
    except OSError:
        return False
    done = set()
    for line in reversed(lines):
        try:
            row = json.loads(line)
            kind, message = row.get('type'), row.get('message') or {}
            content = message.get('content')
        except (ValueError, AttributeError):
            continue
        if kind not in ('user', 'assistant'):
            continue
        blocks = [block for block in content if isinstance(block, dict)] if isinstance(content, list) else []
        if kind == 'user':
            results = {block.get('tool_use_id') for block in blocks if block.get('type') == 'tool_result'}
            if not results:
                return False   # a prompt or the note of an interrupt: nothing after it is unfinished
            done |= results
        elif any(block.get('type') == 'tool_use' and block.get('id') not in done for block in blocks):
            return True
        elif message.get('stop_reason') == 'end_turn':
            return False
    return False


def question_line(text):
    """The question itself, on one line: the last paragraph with a question mark (a summary often comes first),
    else the first paragraph."""
    paragraphs = [' '.join(part.split()) for part in re.split(r'\n\s*\n', text) if part.strip()]
    asking = [part for part in paragraphs if '?' in part]
    return asking[-1] if asking else (paragraphs or [''])[0]


def question_preview(text, most=200):
    """The question in a status line: cut at `most`, and then saying so and where the whole of it is."""
    line = question_line(text)
    return line if len(line) <= most else line[:most] + '… (shortened; Questions has the whole)'


# The numbers a question can have: the journal's ids are SQLite integers (signed 64-bit). A number outside them names
# no question, and is refused before any lookup (sqlite3 raises OverflowError for it).
QUESTION_NUMBERS = range(-(1 << 63), 1 << 63)


def question_number(value):
    """value when it can be a question's number (a whole number the journal can look up), else None."""
    return value if type(value) is int and value in QUESTION_NUMBERS else None


def clock(seconds):
    return time.strftime('%H:%M', time.localtime(seconds))


def minutes(seconds):
    return f'{seconds // 60} minutes' if seconds >= 120 else f'{seconds} second' + ('' if seconds == 1 else 's')


def error_name(text):
    """A name for an error read off a screen, in Claude Code's words."""
    text = text.lower()
    if re.search(r'usage limit|rate limit|too many requests|\b429\b|quota|try again (at|in)', text):
        return 'rate_limit'
    if re.search(r'\b40[013]\b|unauthori[sz]ed|forbidden|not supported|invalid_request|log ?in|sign ?in|billing|context window', text):
        return 'invalid_request'
    return 'unknown'


def failure_kind(error):
    return 'rate_limit' if error in RATE_LIMITS else 'permanent' if error in PERMANENT else 'transient'


def retry_wait(kind, count):
    """Seconds before trying the failed turn again for the count-th time in a row; None to pause instead."""
    waits = RETRY_WAITS[kind]
    if count <= len(waits):
        return waits[count - 1] * RETRY_SCALE
    return waits[-1] * RETRY_SCALE if kind == 'rate_limit' else None
