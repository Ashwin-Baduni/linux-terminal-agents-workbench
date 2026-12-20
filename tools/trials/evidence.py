"""A trial's evidence: the files the harness writes, how each one reads, and the relay's message headers.

Folder layout (format 1), all under <run>/evidence/:
  expected.json          the trace written before the run (scripts.py); the checker judges against it
  harness.json           what the harness did: the panes, responses per role, the scripted turns, how it stopped
  received/<role>.jsonl  what each agent received and answered, from its own record: the transcript of a real Claude,
                         the stand-in's log in a rehearsal. One line per turn part: {"kind": "prompt"|"reply", "text"}
  tools/<role>.json      a real Claude only: the tools its transcript says it was given and the tools it called
                         ({"requests", "offered", "called"}); a trial agent has none
  hooks/<role>.jsonl     the hook events of that role in the relay folder, as the joined hook wrote them
  journal.json           the relay's own record, in one shape for every relay (JOURNAL below)
  notes.json             the notes for the human: [{"by": role, "text": ...}]
  fingerprints/before.json, fingerprints/after.json   the owner's state, read only (sandbox.fingerprint)
  traps.log              each call a trap refused or stood in for, one per line
  relay/                 a copy of the relay folder; panes/<role>.txt each pane's scrollback; transcripts/ copies

The receivers' records and the journal are read independently: a delivery counts only when the receiving agent's own
record shows it, and the journal must agree.
"""
from __future__ import annotations

from dataclasses import dataclass, field
import json
from pathlib import Path
import re
import sqlite3

FORMAT = 1
MEMBERS = ('orchestrator', 'researcher', 'auditor', 'coder')

# JOURNAL: the relay's own record, normalised so one checker reads a pair, four agents on version 3 and version 4.
#   kind         'legacy-pair' | 'four-v3' | 'v4' | 'synthetic'
#   items        [{"id", "kind" (task|request|plan|question), "parent", "from", "to", "state"}]
#   deliveries   [{"id", "to", "from", "item", "kind", "body", "attempts": [{"typed", "restart", "state",
#                  "settled_by", "not_delivered"}]}]; every attempt in state 'settled' needs settled_by:
#                  {"role": the receiver, "session", "turn", "prompt": the provider session, turn id (Codex turn_id,
#                   Claude prompt_id; '' when the provider gives none) and own prompt of the turn that carried it,
#                   "ended": {"session", "turn", "event"}: the turn that actually ended the delivery, as the Stop that
#                   ended it names it (event: that hook event's file name, when there was one)}
#                  The checker corroborates it with the receiver's own hook events and record (check._settlement).
#   mail         [{"id", "to", "from", "item", "kind", "state"}]      what waits to be typed
#   drafts       [{"id", "by", "state"}]
#   activations  how many times the orchestrator heard that a blank relay is ready
#   end          {"mode", "reason", "by"}
#   open         what the relay itself lists as open at the end (status.json 'open'), when it says
#   limits       what this kind of journal cannot say (the checker reports those checks as journal-blind)
OPEN_ITEM = {'open', 'accepted', 'started', 'pending', 'active'}
UNSETTLED = {'typed', 'started', 'held', 'uncertain', 'pending', 'intent'}
WAITING_MAIL = {'queued', 'pending', 'held', 'waiting'}
OPEN_DRAFT = {'open', 'held', 'pending'}

# A relayed message opens with a header naming its sender and receiver: "[orchestrator → coder]" (a pair),
# "[auditor · Agent 2 → coder · Agent 1 · request #4 · a reply is expected]" (four agents), "[relay → coder · setup ·
# <token>]", "[human → orchestrator · Agent 4 · the task #1]". Read at the start of a line only, so a header quoted inside
# a message body does not split it. Claude Code may wrap a paste in <pasted_content> tags.
HEADER = re.compile(r"(?m)^[ \t]*(?:<pasted_content[^>]*>\s*)?\[(?P<sender>orchestrator|coder|researcher|auditor|relay|"
                    r"the human's answer|the human|human's answer|human)(?P<sender_extra>(?: · [^\]\n→]*)?) → "
                    r"(?P<recipient>orchestrator|coder|researcher|auditor)(?P<extra>(?: · [^\]\n]*)?)\]")
NUMBER = re.compile(r'#(\d+)')


@dataclass
class Segment:
    """One message inside a prompt: the header's parts and the text up to the next header."""
    sender: str             # a member role, 'relay' or 'human'
    recipient: str
    extra: str              # the header's words after the recipient, ' · ' joined
    body: str
    header: str
    number: int | None = None
    words: set = field(default_factory=set)


# Claude Code wraps a paste in <pasted_content id=N> ... </pasted_content id=N>. Queued input is merged into one
# prompt, so a relay note pasted while the agent was busy and the human's own typing can arrive together.
PASTED = re.compile(r'<pasted_content\b[^>]*>(?P<inner>.*?)</pasted_content\b[^>]*>', re.S)


def _spans(text):
    """Each relayed message's (header match, end): a message pasted inside a <pasted_content> block ends at that
    block's end at the latest, so text typed after the block is not taken for part of it."""
    text = text or ''
    blocks = [(m.start(), m.end('inner')) for m in PASTED.finditer(text)]
    found = list(HEADER.finditer(text))
    spans = []
    for index, match in enumerate(found):
        end = found[index + 1].start() if index + 1 < len(found) else len(text)
        inside = next((b for b in blocks if b[0] <= match.start() < b[1]), None)
        spans.append((match, min(end, inside[1]) if inside else end))
    return spans


def human_text(text):
    """What the human typed or pasted in one prompt: the prompt without its relayed messages and without the paste
    tags. A paste that holds no relay header is the human's. '' when the prompt is only relayed mail."""
    text = text or ''
    keep, at = [], 0
    for match, end in _spans(text):
        keep.append(text[at:match.start()])
        at = end
    keep.append(text[at:])
    return re.sub(r'</?pasted_content\b[^>]*>', ' ', ''.join(keep)).strip()


def segments(text):
    """The relayed messages in one prompt, in order; [] when the prompt has no header (the human typed it)."""
    result = []
    for match, end in _spans(text):
        sender = match['sender']
        if sender.startswith(('the human', 'human')):
            sender = 'human'
        extra = match['extra'].removeprefix(' · ')
        number = NUMBER.search(extra)
        result.append(Segment(sender=sender, recipient=match['recipient'], extra=extra,
                              body=text[match.end():end].strip(), header=match[0].strip(),
                              number=int(number[1]) if number else None,
                              words=set(re.findall(r'[a-z]+', extra.lower()))))
    return result


def words_of(text):
    """The text's words, lower case, one space apart: the form two records of one message are compared in."""
    return ' '.join(re.findall(r'[\w#-]+', re.sub(r'</?pasted_content[^>]*>', ' ', text or '').lower()))


def contains_word(text, token):
    """token in text, as a whole word (case-insensitive): '8' must not match '18', '24' not '2024'."""
    return re.search(r'(?<![\w-])' + re.escape(token.lower()) + r'(?![\w-])', (text or '').lower()) is not None


UNATTRIBUTED = 'unattributed '


def unattributed(before, after):
    """How many files changed in the owner's working relays' folders during a sealed run (counted, never named)."""
    count = 0
    for key in set(before) | set(after):
        if key.startswith(UNATTRIBUTED):
            old, new = before.get(key), after.get(key)
            old, new = (old if isinstance(old, dict) else {}), (new if isinstance(new, dict) else {})
            count += sum(1 for k in old.keys() | new.keys() if old.get(k) != new.get(k))
    return count


def fingerprint_changes(before, after):
    """What changed between two fingerprints' items (sandbox.fingerprint), one line per item; a file tree's changes are
    counted, never named."""
    lines = []
    for key in sorted(set(before) | set(after)):
        if key.startswith(UNATTRIBUTED):
            continue   # the owner's working relays beside a sealed run: counted apart (unattributed), never compared
        old, new = before.get(key), after.get(key)
        if old == new:
            continue
        if isinstance(old, dict) and isinstance(new, dict):
            counts = {'changed': sum(1 for k in old.keys() & new.keys() if old[k] != new[k]),
                      'added': len(new.keys() - old.keys()), 'removed': len(old.keys() - new.keys())}
            lines.append(f"{key} ({', '.join(f'{n} {what}' for what, n in counts.items() if n)})")
        else:
            lines.append(key)
    return lines


# --- reading and writing ---------------------------------------------------------------------------------------------

def read_json(path, default=None):
    try:
        return json.loads(Path(path).read_text())
    except (OSError, ValueError):
        return default


def read_jsonl(path):
    rows = []
    try:
        lines = Path(path).read_text(errors='replace').splitlines()
    except OSError:
        return rows
    for line in lines:
        try:
            row = json.loads(line)
        except ValueError:
            continue
        if isinstance(row, dict):
            rows.append(row)
    return rows


def write_json(path, data):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data, ensure_ascii=False, indent=2) + '\n')


def write_jsonl(path, rows):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(''.join(json.dumps(row, ensure_ascii=False) + '\n' for row in rows))


# --- what each agent received: its own record -------------------------------------------------------------------------

def received_from_fake_log(path):
    """The stand-in agent's log (tests/agents/fake_agent.py): its prompts and replies, in order."""
    return [{'kind': row['kind'], 'text': row.get('text') or '', 'source': 'fake-log'}
            for row in read_jsonl(path) if row.get('kind') in ('prompt', 'reply')]


def _content_text(content):
    if isinstance(content, str):
        return content
    if isinstance(content, list):
        parts = []
        for block in content:
            if isinstance(block, dict) and block.get('type') == 'text':
                parts.append(block.get('text') or '')
            elif isinstance(block, dict) and block.get('type') == 'tool_result':
                return None   # a tool's result, not a prompt
        return '\n'.join(parts)
    return None


LOCAL_COMMAND = ('<command-name>', '<local-command-stdout>', '<local-command-stderr>', '<local-command-caveat>')


def received_from_transcript(path):
    """A real Claude's transcript (JSONL): each prompt it was given and the text of each reply, in order. Tool results,
    meta lines and the agent's own helper turns are left out; the text blocks of one reply are joined."""
    rows, reply = [], None
    for entry in read_jsonl(path):
        # A compaction's summary and a command typed to Claude Code itself (/compact: its name and its output) are
        # no prompt: no hook reports them, and the agent was given nothing.
        if entry.get('isSidechain') or entry.get('isMeta') or entry.get('isCompactSummary'):
            continue
        message = entry.get('message') or {}
        if entry.get('type') == 'user' and message.get('role') == 'user':
            text = _content_text(message.get('content'))
            if text is None or not text.strip() or text.lstrip().startswith(LOCAL_COMMAND):
                continue
            if reply is not None:
                rows.append(reply)
                reply = None
            rows.append({'kind': 'prompt', 'text': text, 'source': 'transcript'})
        elif entry.get('type') == 'assistant':
            text = _content_text(message.get('content')) or ''
            if text.strip():
                reply = reply or {'kind': 'reply', 'text': '', 'source': 'transcript'}
                reply['text'] = (reply['text'] + '\n' + text).strip()
    if reply is not None:
        rows.append(reply)
    return rows


def tools_from_transcript(path):
    """What a real Claude's transcript says about tools: how many of its request records say what the model was given
    ('requests'), the tools those name ('offered'), and each tool the model called, in order ('called'), a helper's
    calls included. Claude Code writes a request's tools in an 'api-request-shape' line (shape.tools) and a call as a
    tool_use block of an assistant message."""
    requests, offered, called = 0, set(), []
    for entry in read_jsonl(path):
        shape = entry.get('shape') if entry.get('type') == 'api-request-shape' else None
        if isinstance(shape, dict):
            requests += 1
            tools = shape.get('tools')
            offered.update(str(tool.get('name') or tool.get('type') or '?')
                           for tool in (tools if isinstance(tools, list) else []) if isinstance(tool, dict))
        message = entry.get('message') if entry.get('type') == 'assistant' else None
        content = message.get('content') if isinstance(message, dict) else None
        for block in content if isinstance(content, list) else []:
            if isinstance(block, dict) and str(block.get('type') or '').endswith('tool_use'):
                called.append(str(block.get('name') or '?'))
    return {'requests': requests, 'offered': sorted(offered), 'called': called}


# --- the relay folder ---------------------------------------------------------------------------------------------------

EVENT_FOLDERS = ('', 'done', 'failed', 'unapplied')


def hooks_from_relay(relay):
    """{role: [event, ...]} from a relay folder's events (waiting, applied, set aside and unapplied), oldest first. Each
    event keeps its file name as event_id and the folder it was found in as 'where'."""
    found = []
    for name in EVENT_FOLDERS:
        folder = Path(relay, 'events', name) if name else Path(relay, 'events')
        for path in sorted(folder.glob('*.json')) if folder.is_dir() else []:
            event = read_json(path)
            if isinstance(event, dict):
                found.append((path.name, {**event, 'event_id': path.name, 'where': name or 'waiting'}))
    by_role = {}
    for _, event in sorted(found, key=lambda pair: pair[0]):
        by_role.setdefault(event.get('role') or '?', []).append(event)
    return by_role


NOTE_LINE = re.compile(r'^- (\d{4}-\d\d-\d\d \d\d:\d\d) · ([A-Za-z]+): (.*)$')


def notes_from_markdown(text):
    """The relay's notes.md: '- 2026-12-13 07:40 · Coder: text', continued on lines indented by two spaces."""
    notes = []
    for line in (text or '').splitlines():
        match = NOTE_LINE.match(line)
        if match:
            notes.append({'by': match[2].lower(), 'text': match[3], 'at': match[1]})
        elif line.startswith('  ') and notes:
            notes[-1]['text'] += '\n' + line[2:]
    return notes


def journal_for(relay, view=None):
    """The relay folder's record as a JOURNAL, chosen by its saved shape and protocol. view: version 4's journal as
    the candidate's own reader gave it (run.py asks the staged relay for it), if any."""
    config = read_json(Path(relay, 'config.json'), {}) or {}
    shape, protocol = config.get('shape') or 'pair', config.get('protocol')
    if str(protocol) == '4':
        return journal_v4(relay, view)
    if shape == 'four' and str(protocol) == '3':
        return journal_four_v3(relay)
    if shape == 'pair':
        return journal_legacy_pair(relay)
    return {'kind': f'unsupported ({shape}, protocol {protocol})', 'limits': ['everything'], 'end': _end(relay)}


def _end(relay):
    status = read_json(Path(relay, 'status.json'), {}) or {}
    return {'mode': status.get('mode'), 'reason': status.get('reason'), 'end_reason': status.get('end_reason'),
            'by': status.get('done_by') or ('orchestrator' if status.get('reason') == 'done' else None),
            'typing': status.get('typing_counts') if 'typing_counts' in status else None}


def journal_legacy_pair(relay):
    """A legacy pair keeps no journal: its status says how it ended and what it still holds."""
    status = read_json(Path(relay, 'status.json'), {}) or {}
    queued = sum(len(v) for v in (status.get('queue') or {}).values() if isinstance(v, list))
    return {'kind': 'legacy-pair', 'items': [], 'deliveries': [], 'drafts': [],
            'mail': [{'id': f'queued-{n}', 'state': 'queued'} for n in range(queued)],
            'activations': None, 'end': _end(relay), 'open': status.get('open') or [],
            'limits': ['items', 'deliveries', 'activations', 'settled_by']}


def journal_four_v3(relay):
    """Four agents on version 3: journal.db's requests, messages and log, read only."""
    path = Path(relay, 'journal.db')
    if not path.is_file():
        return {'kind': 'four-v3', 'limits': ['everything'], 'end': _end(relay), 'error': 'no journal.db'}
    db = sqlite3.connect(f'file:{path}?mode=ro', uri=True)
    db.row_factory = sqlite3.Row
    try:
        requests = [dict(r) for r in db.execute('SELECT * FROM requests ORDER BY id')]
        messages = [dict(r) for r in db.execute('SELECT * FROM messages ORDER BY id')]
        activations = db.execute("SELECT COUNT(*) FROM log WHERE kind = 'activated'").fetchone()[0]
    finally:
        db.close()
    status = read_json(Path(relay, 'status.json'), {}) or {}
    members = set(MEMBERS) | {'human'}
    deliveries = []
    for m in messages:
        if m['sender'] not in members or m['kind'] == 'farewell':
            continue
        typed = m['state'] in ('typed', 'started', 'held', 'done')
        deliveries.append({'id': f"m{m['id']}", 'to': m['to_role'], 'from': m['sender'], 'item': m['request'],
                           'kind': m['kind'], 'body': m['body'] or '',
                           'attempts': [{'typed': typed, 'restart': 0,
                                         'state': {'done': 'settled', 'held': 'uncertain'}.get(m['state'], m['state'])}]
                           if typed or m['state'] != 'queued' else []})
    return {'kind': 'four-v3',
            'items': [{'id': r['id'], 'kind': r['kind'], 'parent': r['parent'], 'from': r['issuer'], 'to': r['holder'],
                       'state': r['state']} for r in requests],
            'deliveries': deliveries,
            'mail': [{'id': f"m{m['id']}", 'to': m['to_role'], 'from': m['sender'], 'item': m['request'], 'kind': m['kind'],
                      'state': m['state']} for m in messages if m['state'] in WAITING_MAIL and m['kind'] != 'farewell'],
            'drafts': [], 'activations': activations, 'end': _end(relay), 'open': status.get('open') or [],
            'limits': ['settled_by', 'drafts']}


def journal_v4(relay, view=None):
    """Version 4: journal-v4.db, one snapshot per applied input (package E). Its view for the checker comes from the
    candidate's own reader (run.py calls wb_relay.runtime.journal.journal_view(folder) in the staged home once E ships
    it); without one every journal check is blind, which fails qualification."""
    if not Path(relay, 'journal-v4.db').is_file():
        return {'kind': 'v4', 'limits': ['everything'], 'end': _end(relay), 'error': 'no journal-v4.db'}
    if isinstance(view, dict):
        return {**view, 'kind': 'v4', 'end': view.get('end') or _end(relay)}
    return {'kind': 'v4', 'limits': ['everything'], 'end': _end(relay),
            'error': "no journal view: the candidate's wb_relay.runtime.journal has no journal_view() yet"}
