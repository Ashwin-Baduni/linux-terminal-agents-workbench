"""How the legacy relay reads what agents write, without acting on it: the message headers, the control words at the
end of a turn (PAIR-DONE, PAIR-WAIT ...), notes for the human, wait lengths, questions, a turn's place in a
transcript, error names and retry waits, and the words a strip or a note uses for times."""
from __future__ import annotations

import difflib
import json
import os
import re
import textwrap

from .. import system
from .settings import RETRY_SCALE, RETRY_WAITS, SIMILAR
from ..system import Late

time = Late(system, 'time')


# Every relayed message opens with a header naming its sender and receiver, such as
# "[orchestrator → coder]". The arrow travels intact through Claude Code and Codex (tested both
# ways); "@" is avoided because both open a file picker on it. A four-agent relay's headers also name the sender's
# pane ("[auditor · Agent 2 → coder]"), and the human's task and answer travel as "[the human → orchestrator · the
# task]" and "[the human's answer → orchestrator]".
RELAYED = re.compile(r"\[(?:orchestrator|coder|relay|researcher|auditor|the human(?:'s answer)?)(?: · [^\]\n→]*)? → "
                     r"(?:orchestrator|coder|researcher|auditor)(?: · [^\]\n]*)?\]")


# Agents copy the headers they see and sometimes open a reply with one (seen live: an orchestrator wrote
# "[relay → coder]"); the relay adds the right header itself, so a copied one at the start is dropped.
# Also as small models invent it: "[relay → coder, from orchestrator]" (Haiku), "[Coder -> Orchestrator]".
COPIED_HEADER = re.compile(r'\A\s*[*_`#>]*\s*\[(?:orchestrator|coder|relay|researcher|auditor)(?:\s*·[^\]\n→]*)?'
                           r'\s*(?:→|->)\s*(?:orchestrator|coder|researcher|auditor)'
                           r'(?:[\s·,:;-][^\]\n]*)?\][*_`]*[ \t]*\n*', re.I)
# An orchestrator's answer to the human that opens with a header for the coder is meant for the coder. Written on a
# line of its own after words for the human, the header splits the message: those words stay with the human (scans of
# 21 real pairs: 23 times in one project both halves went to the coder; "Do I give this to the agent, or
# did you give it to the coder to fix?").
TO_CODER = re.compile(r'\A\s*[*_`#>]*\s*\[(?:orchestrator|relay)\s*(?:→|->)\s*coder\b', re.I)
INLINE_TO_CODER = re.compile(r'[ \t]*[*_`#>]*[ \t]*\[(?:orchestrator|relay)\s*(?:→|->)\s*coder\b[^\]\n]*\][*_`]*[ \t]*',
                             re.I)
# A coder's answer to the human that opens with a header for the orchestrator, or "To the orchestrator:", is meant for
# it ("**To the orchestrator: progress…**" and a resent report under "[coder → orchestrator]" both stayed
# with the human).
TO_ORCHESTRATOR = re.compile(r'\A\s*[*_`#>]*\s*(?:\[(?:coder|relay)\s*(?:→|->)\s*orchestrator\b'
                             r'|(?:to|for) the orchestrator\s*[*_`]*\s*[:—–-])', re.I)


def split_for_coder(text):
    """(words for the human, the message for the coder) when a line of its own opens with a header for the coder after
    some words for the human; None otherwise."""
    lines = text.splitlines()
    for index, line in enumerate(lines):
        match = INLINE_TO_CODER.match(line)
        if match and index and '\n'.join(lines[:index]).strip():
            rest = '\n'.join([line[match.end():]] + lines[index + 1:]).strip()
            return '\n'.join(lines[:index]).strip(), rest
    return None


def header(sender, receiver, extra=''):
    return f'[{sender} → {receiver}' + (f' · {extra}' if extra else '') + ']'


def words(text):
    """The text's words only: Claude Code may wrap a paste in <pasted_content> tags, and spacing may change."""
    return ' '.join(re.sub(r'[^\w→]+', ' ', re.sub(r'</?pasted_content[^>]*>', ' ', text)).split())


def signature(text):
    """A message's first words, to tell the turn it starts from any other turn."""
    return words(text)[:160]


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


def last_line(text):
    lines = [line.strip().strip('*`_ ') for line in text.strip().splitlines() if line.strip()]
    return lines[-1] if lines else ''


# The control words an agent ends a turn with, each on its own line: PAIR-DONE, PAIR-WAIT [time], PAIR-ASK,
# PAIR-NOW, PAIR-STUCK and PAIR-SEND. A line starting PAIR-NOTE: anywhere goes to the human only.
# Small models dress them (Haiku tests): bold, a heading or list mark, a full stop or an emoji, any
# case, a code fence, a short sign-off line after. All of that still counts; a sentence that only mentions the
# word ("PAIR-DONE when the work is complete") does not. A reason may follow: "PAIR-STUCK: need the password".
CONTROL_LINE = re.compile(r'PAIR[-_ ](DONE|ASK|NOW|STUCK|SEND|WAIT)(?![\w-])(.*)', re.I)
DRESS = re.compile(r'^(?:[#>*+•-]+\s*|\d+[.)]\s+)+')
FENCE = re.compile(r'\s*(?:```|~~~)[\w-]*\s*')
# Lines a control word may still be followed by: a sign-off ("Thanks!"), or what is pending written after the word
# instead of above it (Haiku: "PAIR-STUCK" then "Pending: the human must create key.txt …").
SIGN_OFF, SIGN_OFF_CHARS = 2, 600
# A coder's turn that ends with PAIR-WAIT but holds this much text above it: results or a report the orchestrator
# should see. It goes on as progress, and the wait goes on.
PROGRESS_ABOVE_WAIT = int(os.environ.get('AGENT_PAIR_PROGRESS_ABOVE_WAIT', 800))
# A coder's turn after its background work that only says nothing changed.
NOTHING_NEW = re.compile(r"\bnothing (?:new|more|else|further) (?:to report|to add)\b|\bnothing has changed\b", re.I)
# What a PAIR-WAIT line says it waits for: the other agent or the human, whom PAIR-WAIT never reaches.
WAITS_FOR_OTHER = re.compile(r"\b(?:orchestrator|human|your|approval|go-ahead)\b", re.I)
WAITS_FOR_HUMAN = re.compile(r"\bhuman\b", re.I)
PROGRESS_LEAD = ('(Progress on round {round}, written while the coder waits on its own work; its report comes later. '
                 'Reply only if it needs something from you now; otherwise end with PAIR-WAIT.)\n\n')
NOTE_LINE = re.compile(r'[\s*_`>#•+-]*PAIR[-_ ]NOTE[*_`]*\s*[:—–-][*_`\s]*(.*?)[\s*_`]*', re.I)
# A coder's line for the orchestrator, written like a note (Haiku put "PAIR-SEND: …" in a reply to the
# human that ended with PAIR-WAIT).
SEND_LINE = re.compile(r'[\s*_`>#•+-]*PAIR[-_ ]SEND[*_`]*\s*[:—–-][*_`\s]*(.*?)[\s*_`]*', re.I)


def control_line(line):
    """The control word on one line, however it is dressed: (kind, rest) or None. For PAIR-WAIT the rest is its
    time; for the others a reason after a colon or dash ('' when there is none)."""
    core = DRESS.sub('', line.strip(), count=1).strip('*`_~[]() \t')
    match = CONTROL_LINE.fullmatch(core)
    if not match:
        return None
    kind, rest = match[1].lower(), match[2].strip().strip('*`_~[]()').strip()
    if kind == 'wait' or not re.search(r'[^\W_]', rest):
        return kind, rest if kind == 'wait' else ''  # Nothing after it, or only a full stop or an emoji.
    reason = re.match(r'[:—–-]\s*(.*)', rest)
    if not reason and kind == 'ask' and '?' in rest and match[2][:1].isspace():
        return kind, rest  # The question on the same line: "PAIR-ASK Should I add kelvin next?" (Haiku).
    return (kind, reason[1].strip()) if reason else None


def find_control(text):
    """(line index, kind, rest) of the control word ending the message, or None: the last line that is one, with
    nothing after it but code fences and at most two lines (600 characters)."""
    lines, after, chars = text.rstrip().splitlines(), 0, 0
    for index in range(len(lines) - 1, -1, -1):
        line = lines[index]
        if not line.strip() or FENCE.fullmatch(line):
            continue
        found = control_line(line)
        if found:
            return (index, *found)
        after, chars = after + 1, chars + len(line.strip())
        if after > SIGN_OFF or chars > SIGN_OFF_CHARS:
            return None
    return None


def marker(text):
    """('done' | 'ask' | 'now' | 'stuck' | 'send', None), ('wait', seconds or None), or None for an ordinary message."""
    found = find_control(text)
    if not found:
        return None
    return ('wait', duration(found[2])) if found[1] == 'wait' else (found[1], None)


def duration(text, now=None):
    """'50m', '1h 30m', 'until the build ends (~20 min)' -> seconds; a clock time ('[15:10]', 'until 15:10')
    -> the seconds until then; None when no time is given or the time has passed."""
    total = 0
    for number, unit in re.findall(r'(\d+(?:\.\d+)?)\s*([A-Za-z]+)', text or ''):
        total += float(number) * {'s': 1, 'm': 60, 'h': 3600}.get(unit[0].lower(), 0)
    clock_ = re.search(r'(?<![\d:])([01]?\d|2[0-3]):([0-5]\d)(?![\d:])', text or '')
    if total or not clock_:
        return total or None
    import datetime
    start = datetime.datetime.fromtimestamp(time.time() if now is None else now)
    then = start.replace(hour=int(clock_[1]), minute=int(clock_[2]), second=0, microsecond=0)
    if (then - start).total_seconds() < -12 * 3600:
        then += datetime.timedelta(days=1)  # Just past midnight.
    seconds = (then - start).total_seconds()
    return seconds if seconds > 0 else None


def body_of(text):
    """The message without its control word and a code fence around it (a reason written after it on the same
    line is kept, and so is a sign-off after it)."""
    found = find_control(text)
    if not found:
        return text.strip()
    lines, index, kind, rest = text.rstrip().splitlines(), *found
    before, after = lines[:index], lines[index + 1:]
    if before and FENCE.fullmatch(before[-1]) and after and FENCE.fullmatch(after[0]):
        before, after = before[:-1], after[1:]
    kept = [rest] if rest and kind != 'wait' else []
    body = '\n'.join(before + kept + [line for line in after if not FENCE.fullmatch(line)])
    return re.sub(r'\n\s*\n(\s*\n)+', '\n\n', body).strip()


def trivial(text):
    """A reply with no words at all, such as a lone ".": nothing to pass on."""
    return not re.search(r'[^\W_]', text)


def split_notes(text):
    """The message without its PAIR-NOTE: lines, and those notes for the human."""
    return split_lines(text, NOTE_LINE)


def split_sends(text):
    """The coder's message without its PAIR-SEND: lines, and what those lines are for the orchestrator."""
    return split_lines(text, SEND_LINE)


LIST_ITEM = re.compile(r'\s*(?:[-*+•]|\d+[.)])\s+\S')


def split_lines(text, pattern):
    """The message without the lines that start with one prefix, and what those lines say. A line with nothing after
    the prefix, or ending in a colon, takes the paragraph or list below it; a list straight under the line is part of
    it too (scans of real pairs: "PAIR-NOTE: the round-2 fixes are in:" reached the human ending in a colon,
    and its six bullets went to the coder as the next round)."""
    kept, notes, lines = [], [], text.splitlines()

    def ends_block(line):
        return (not line.strip() or find_control(line) or pattern.fullmatch(line) or NOTE_LINE.fullmatch(line)
                or SEND_LINE.fullmatch(line) or INLINE_TO_CODER.match(line) or RELAYED.match(line.strip()))

    index = 0
    while index < len(lines):
        match = pattern.fullmatch(lines[index])
        index += 1
        if not match:
            kept.append(lines[index - 1])
            continue
        note = match[1].strip()
        if not note or note.endswith(':'):  # The paragraph or list below it is the note (or its rest).
            if note and index + 1 < len(lines) and not lines[index].strip() and not ends_block(lines[index + 1]):
                index += 1  # A blank line between "…are in:" and its list.
            listed = index < len(lines) and bool(LIST_ITEM.match(lines[index]))
            while index < len(lines) and not ends_block(lines[index]):
                line = lines[index].strip() if not listed else lines[index].rstrip()
                note += ('\n' if listed else ' ' if note else '') + line
                index += 1
        else:
            while index < len(lines) and LIST_ITEM.match(lines[index]) and not ends_block(lines[index]):
                note += '\n' + lines[index].rstrip()
                index += 1
        if note.strip():
            notes.append(note.strip())
    return ('\n'.join(kept).strip() if notes else text), notes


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


def human_prompt_place(path, prompt_id, ended, typed=''):
    """Where a message the human typed while a relay turn ran sits in Claude's transcript, against the answer that
    just ended: 'later' (not written yet, or after it: Claude queued it and runs it next), 'folded' (Claude added it
    to the running turn: a queued_command attachment, or a prompt marked queued before the answer), 'own' (a typed
    prompt before it: the human stopped the turn with Esc and started their own), or None when it cannot tell.
    Found by its text: a folded message carries the running turn's prompt id (Claude 2.1.332)."""
    if not path or not (prompt_id or typed):
        return None
    try:
        with open(path, 'rb') as file:
            file.seek(0, 2)
            file.seek(max(0, file.tell() - 1024 * 1024))
            lines = file.read().splitlines()
    except OSError:
        return None
    def same(text):
        return isinstance(text, str) and ' '.join(text.split())[:200] == ' '.join(typed.split())[:200]
    probe, prompt_at, folded_at, answer_at, queued = ended.strip()[:60], None, None, None, False
    for index, line in enumerate(lines):
        if not (b'queued_command' in line or b'user' in line or b'assistant' in line):
            continue
        try:
            row = json.loads(line)
        except ValueError:
            continue
        if not isinstance(row, dict):
            continue
        kind, message, attachment = row.get('type'), row.get('message') or {}, row.get('attachment')
        content = message.get('content') if isinstance(message, dict) else None
        if typed and isinstance(attachment, dict) and attachment.get('type') == 'queued_command' and same(attachment.get('prompt')):
            folded_at = index
        elif kind == 'user' and (same(content) if typed else (
                prompt_at is None and prompt_id and row.get('promptId') == prompt_id
                and ('promptSource' in row or isinstance(content, str)))):
            prompt_at, queued = index, row.get('promptSource') == 'queued'
        elif kind == 'assistant' and probe and isinstance(content, list) and any(
                isinstance(part, dict) and probe in (part.get('text') or '') for part in content):
            answer_at = index
    if folded_at is not None and (answer_at is None or folded_at < answer_at):
        return 'folded'
    if prompt_at is None:
        return 'later'
    if answer_at is None:
        return None
    return 'later' if prompt_at > answer_at else 'folded' if queued else 'own'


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


# A question the note answers at once ("Is it verified? Only half.") is the agent's own, not one for the human.
SELF_ANSWER = re.compile(r"(?:yes|no|nope|not (?:yet|really|quite|clearly)|only (?:half|partly|in part)|partly|half|mostly|"
                         r"largely|both|neither|probably|likely|unclear|short answer|in short)\b[\s,.;:!—–-]", re.I)
ECHOED = re.compile(r'(?:your|the human\'s|his) (?:question|worry|point|ask)\b', re.I)


def note_asks(text):
    """Whether a note asks the human something. Before 2026-12-08 any "?" did: in one project a note opening
    "Is it verified? Only half. …" (and one repeating the human's question, "Your question first: did … help? No.")
    became an open question, and the pair said Clarification requested for an hour. Of 471 orchestrator notes in the real
    pairs, 12 held a "?"; this keeps the 10 that ask and drops those 2."""
    flat = ' '.join(text.split())
    for mark in re.finditer(r'\?', flat):
        before = flat[:mark.start()]
        sentence_start = max(before.rfind('. '), before.rfind('? '), before.rfind(': '), before.rfind('! '))
        lead_in = before[:sentence_start + 1].rsplit('. ', 1)[-1] if sentence_start >= 0 else ''
        after = flat[mark.end():].lstrip(' *_"\')»”’')
        if SELF_ANSWER.match(after + ' ') or ECHOED.search(lead_in):
            continue
        return True
    return False


def wrapped(text, width=90):
    """Text for a dialog, wrapped: zenity's form never wraps its label, so one long paragraph made the answer box as
    wide as the screen, its buttons stretched along the bottom."""
    paragraphs = [' '.join(part.split()) for part in re.split(r'\n\s*\n', text) if part.strip()]
    return '\n\n'.join(textwrap.fill(part, width) for part in paragraphs)


def task_label(task):
    """One of Claude's background tasks, as a check-in names it."""
    kind = {'subagent': 'helper', 'shell': 'shell'}.get(task.get('type'), task.get('type') or 'task')
    return f'{kind} "{str(task.get("description") or task.get("command") or task.get("id") or "")[:60]}"'


def clock(seconds):
    return time.strftime('%H:%M', time.localtime(seconds))


def span_words(seconds):
    """20 minutes, 1 hour 30 minutes, 45 seconds."""
    seconds = round(seconds)
    if seconds < 120:
        return f'{seconds} second' + ('' if seconds == 1 else 's')
    hours, mins = divmod(round(seconds / 60), 60)
    if not hours:
        return f'{mins} minutes'
    return f'{hours} hour' + ('s' if hours > 1 else '') + (f' {mins} minutes' if mins else '')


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


def similar(a, b):
    a, b = (' '.join(text.lower().split())[:3000] for text in (a, b))
    if not (a and b):
        return False
    matcher = difflib.SequenceMatcher(None, a, b)  # The cheap upper bounds skip most full comparisons.
    return matcher.real_quick_ratio() >= SIMILAR and matcher.quick_ratio() >= SIMILAR and matcher.ratio() >= SIMILAR
