"""The version 4 relay's journal: <relay>/journal-v4.db, never journal.db, so no version 3 reader opens it.

One SQLite transaction per input holds, together:
  - the input's identity (inputs.id, unique): an input applied again gets the outcome it had and changes nothing;
  - the protocol state after it and the runtime's own record (snapshot, one row, replaced);
  - the delivery attempts it changed (attempts): an attempt's intent (delivery, recipient, messages, the digest of the
    exact text) is saved before anything is typed, so a relay that stops after it knows the text may have arrived;
  - the outcome (inputs.outcome), the protocol's effects as they were shown.
Writers are serialised: one relay process holds the journal's lock for its life, and every transaction begins
IMMEDIATE. The inputs also keep their payloads, so a fault can be found by replaying them."""
from __future__ import annotations

import contextlib
import fcntl
import json
from pathlib import Path
import sqlite3

FILE = 'journal-v4.db'
LOCK = 'journal-v4.lock'
SCHEMA = 1
# An attempt: the delivery, its receiver and kind (brief, mail, urgent), the messages it carries, the digest and text
# of exactly what was typed, how (paste, queue, hook, steer), its state, when it was chosen and typed, and the provider
# session, turn and prompt that received it (prompt: the turn's own prompt text, the evidence of its receipt), and
# ended: the turn that answered it, as its end named it (role, session, turn_id, prompt_id, that turn's prompt, the
# start of its reply, when), kept as JSON.
ATTEMPT_FIELDS = ('delivery', 'role', 'kind', 'messages', 'digest', 'text', 'via', 'state', 'at', 'typed', 'session', 'turn',
                  'prompt', 'ended')
JSON_FIELDS = ('messages', 'ended')

TABLES = """
CREATE TABLE IF NOT EXISTS meta (key TEXT PRIMARY KEY, value TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS inputs (seq INTEGER PRIMARY KEY AUTOINCREMENT, id TEXT NOT NULL UNIQUE, kind TEXT NOT NULL,
    role TEXT, at REAL NOT NULL, payload TEXT NOT NULL, outcome TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS snapshot (id INTEGER PRIMARY KEY CHECK (id = 1), seq INTEGER NOT NULL, codec TEXT NOT NULL,
    state TEXT NOT NULL, runtime TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS attempts (delivery INTEGER PRIMARY KEY, role TEXT NOT NULL, kind TEXT NOT NULL,
    messages TEXT NOT NULL, digest TEXT NOT NULL, text TEXT NOT NULL, via TEXT, state TEXT NOT NULL, at REAL NOT NULL,
    typed REAL, session TEXT, turn TEXT, prompt TEXT, ended TEXT);
"""
# An attempt's state as the trial checker reads it (journal_view): settled, or still open in some way; urgent mail's
# own words (it is read inside a turn, never answered by one).
VIEW_STATE = {'answered': 'settled', 'late': 'uncertain', 'combined': 'uncertain'}
URGENT_STATE = {'answered': 'read', 'late': 'read', 'offered': 'typed'}


class Busy(RuntimeError):
    """Another relay process holds this journal: two processes must never decide for one relay."""


class Unreadable(RuntimeError):
    """The journal was written by another encoding of the protocol state, or a newer schema, than this program reads."""


class Journal:
    """The journal of one relay folder. codec: the name of the protocol state's encoding, saved with each snapshot and
    checked when it is read back."""

    def __init__(self, folder, codec):
        self.codec = codec
        self.lock = open(folder / LOCK, 'a')
        try:
            fcntl.flock(self.lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except OSError:
            self.lock.close()
            raise Busy(f'another relay process is running for {folder}') from None
        self.db = sqlite3.connect(folder / FILE, isolation_level=None, timeout=30)
        self.db.row_factory = sqlite3.Row
        self.db.executescript(TABLES)
        found = self.db.execute("SELECT value FROM meta WHERE key = 'schema'").fetchone()
        if found is None:
            self.db.execute("INSERT INTO meta (key, value) VALUES ('schema', ?), ('protocol', '4')", (str(SCHEMA),))
        elif int(found['value']) > SCHEMA:
            self.close()
            raise Unreadable(f'{folder / FILE} has schema {found["value"]}; this program reads up to {SCHEMA}')

    def close(self):
        with contextlib.suppress(sqlite3.Error):
            self.db.close()
        with contextlib.suppress(OSError):
            self.lock.close()

    @contextlib.contextmanager
    def transaction(self):
        self.db.execute('BEGIN IMMEDIATE')
        try:
            yield self.db
        except BaseException:
            self.db.execute('ROLLBACK')
            raise
        self.db.execute('COMMIT')

    # --- reading ----------------------------------------------------------------------------------------------------------
    def outcome(self, key):
        """The outcome an input with this identity had (a list), or None when it was never applied."""
        found = self.db.execute('SELECT outcome FROM inputs WHERE id = ?', (key,)).fetchone()
        return None if found is None else json.loads(found['outcome'])

    def last(self):
        """(state data, runtime record, {delivery: attempt}) as the last transaction left them; None for a new journal."""
        found = self.db.execute('SELECT * FROM snapshot WHERE id = 1').fetchone()
        if found is None:
            return None
        if found['codec'] != self.codec:
            raise Unreadable(f'the relay state was saved as {found["codec"]}; this program reads {self.codec}')
        attempts = {row['delivery']: self.attempt(row) for row in self.db.execute('SELECT * FROM attempts')}
        return json.loads(found['state']), json.loads(found['runtime']), attempts

    @staticmethod
    def attempt(row):
        found = {key: row[key] if key in row.keys() else None for key in ATTEMPT_FIELDS}
        for key in JSON_FIELDS:
            found[key] = json.loads(found[key]) if found[key] else None
        found['messages'] = found['messages'] or []
        return found

    def inputs(self):
        """Every applied input in order: (seq, id, kind, role, at, payload, outcome)."""
        return [(row['seq'], row['id'], row['kind'], row['role'], row['at'], json.loads(row['payload']),
                 json.loads(row['outcome'])) for row in self.db.execute('SELECT * FROM inputs ORDER BY seq')]

    # --- writing -----------------------------------------------------------------------------------------------------------
    def commit(self, key, kind, role, at, payload, outcome, state, runtime, attempts=()):
        """One input, its transition and the attempts it changed, in one transaction. A key already applied raises
        sqlite3.IntegrityError and changes nothing (callers ask outcome(key) first)."""
        with self.transaction() as db:
            seq = db.execute('INSERT INTO inputs (id, kind, role, at, payload, outcome) VALUES (?, ?, ?, ?, ?, ?)',
                             (key, kind, role, at, json.dumps(payload, ensure_ascii=False, default=str),
                              json.dumps(outcome, ensure_ascii=False))).lastrowid
            db.execute('INSERT INTO snapshot (id, seq, codec, state, runtime) VALUES (1, ?, ?, ?, ?) ON CONFLICT(id) DO '
                       'UPDATE SET seq = excluded.seq, codec = excluded.codec, state = excluded.state, '
                       'runtime = excluded.runtime',
                       (seq, self.codec, state, json.dumps(runtime, ensure_ascii=False)))
            for attempt in attempts:
                row = dict(attempt, messages=json.dumps(list(attempt['messages'])),
                           ended=json.dumps(attempt['ended']) if attempt.get('ended') else None)
                db.execute(f'INSERT OR REPLACE INTO attempts ({", ".join(ATTEMPT_FIELDS)}) VALUES '
                           f'({", ".join("?" * len(ATTEMPT_FIELDS))})', tuple(row.get(key) for key in ATTEMPT_FIELDS))
        return seq


def journal_view(folder):
    """A relay's journal as the trial checker reads every relay's (tools/trials/evidence.py, JOURNAL), read only and
    without the relay's lock, so a running relay can be read:
      items        the task, plans and requests: id, kind, parent, from (issuer), to (holder), state
      deliveries   each message an agent or the human sent: id, to, from, item, kind, body, and its attempts in order,
                   each {typed, restart (always 0: never typed again), state (settled, started, typed, intent,
                   uncertain, interrupted, withdrawn), settled_by {role, session, turn, prompt, ended: {session, turn,
                   event}, reply} for a settled one (see _view_attempt), not_delivered (the transport proved it never
                   arrived); urgent mail's attempts also say urgent, claimed and read}
      mail         messages still waiting to be typed: id, to, from, item, kind, state
      drafts       held replies: id, by, state
      activations  how many times the top was told that a relay started without a task is ready
      open         the items still open, as status.json lists them
      limits       [] (this journal records all of the above)
    The end ({mode, reason, by}) is the relay's status.json; the reader adds it."""
    from ..protocol import notes
    path = Path(folder) / FILE
    db = sqlite3.connect(f'file:{path}?mode=ro', uri=True)
    db.row_factory = sqlite3.Row
    try:
        found = db.execute('SELECT state FROM snapshot WHERE id = 1').fetchone()
        rows = list(db.execute('SELECT * FROM attempts ORDER BY delivery'))
    finally:
        db.close()
    state = json.loads(found['state']) if found else {}
    attempts = [Journal.attempt(row) for row in rows]
    members = set(state.get('members') or {}) | {'human'}
    items = state.get('items') or []
    messages = state.get('messages') or []
    deliveries = []
    for message in messages:
        if message['sender'] not in members or message['kind'] == 'brief':
            continue
        tries = [a for a in attempts if message['id'] in a['messages']]
        deliveries.append({'id': f"m{message['id']}", 'to': message['to'], 'from': message['sender'],
                           'item': message['about'], 'kind': message['kind'], 'body': message['body'],
                           'attempts': [_view_attempt(a) for a in tries]})
    return {'kind': 'v4',
            'items': [{'id': i['number'], 'kind': i['kind'], 'parent': i['parent'], 'from': i['issuer'], 'to': i['holder'],
                       'state': i['state']} for i in items],
            'deliveries': deliveries,
            'mail': [{'id': f"m{m['id']}", 'to': m['to'], 'from': m['sender'], 'item': m['about'], 'kind': m['kind'],
                      'state': m['state']} for m in messages if m['state'] in ('queued', 'held')],
            'drafts': [{'id': d['id'], 'by': d['role'], 'state': d['state']} for d in state.get('drafts') or []],
            'activations': sum(1 for m in messages if m['body'] == notes.ACTIVATION and m['state'] not in ('queued', 'dropped')),
            'open': [{'number': i['number'], 'kind': i['kind'], 'from': i['issuer'], 'holder': i['holder']}
                     for i in items if i['state'] == 'open'],
            'limits': []}


def _view_attempt(attempt):
    """One attempt as the checker reads it. A settled one carries settled_by: the receiving turn (role, session, turn,
    its own prompt) and ended, the turn's end as its event named it (session, turn, event file name). turn is the
    provider's turn id (Codex) or prompt id (Claude) only when both the start and the end name it, so the two can be
    compared; '' otherwise. Urgent mail typed into a running turn is never settled: its state is read (claimed and
    handed over), typed (offered, not yet claimed), uncertain (claimed with no read mark) or withdrawn (taken back
    unread), with claimed and read beside it."""
    raw, urgent = attempt['state'], attempt['kind'] == 'urgent'
    state = URGENT_STATE.get(raw, raw) if urgent else VIEW_STATE.get(raw, raw)
    view = {'typed': raw not in ('intent', 'withdrawn'), 'restart': 0, 'state': state, 'settled_by': {},
            'not_delivered': raw == 'withdrawn'}
    if urgent:
        read = raw in ('answered', 'late')
        claimed = read or (raw == 'uncertain' and attempt.get('via') == 'hook') or (None if raw == 'uncertain' else False)
        view.update(urgent=True, claimed=claimed, read=read)
    ended = attempt.get('ended') or {}
    if state == 'settled' and ended:
        end_turn = str(ended.get('turn_id') or ended.get('prompt_id') or '')
        view['settled_by'] = {'role': ended.get('role') or attempt['role'], 'session': attempt.get('session') or ended.get('session'),
                              'turn': (attempt.get('turn') or '') if end_turn else '',
                              'prompt': attempt.get('prompt') or ended.get('prompt') or '',
                              'ended': {'session': ended.get('stop_session') or '', 'turn': end_turn, 'event': ended.get('event') or ''},
                              'reply': ended.get('reply') or ''}
    return view
