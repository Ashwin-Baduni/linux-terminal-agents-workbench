#!/usr/bin/env python3
"""Four-agent relay, version 3: the rules. One SQLite journal per relay; every decision is here, none in the runtime.

In one paragraph: the relay is
the human copy-pasting between four chats. A reply is cut into addressed parts (words.py); each part goes only to
the agent it names, under a bracket that says who sent it. The relay keeps a list of numbered requests (who asked
whom), so nobody sets a timer to wait for another agent and any number of agents may work at once. A quiet agent
that holds a request is asked at 5 and 10 minutes, its lead is told at 15, the next level at 20; the orchestrator
is the last backup, and when it cannot go on either the relay stops.

Nothing here touches panes, clocks or files other than the journal: the runtime tells it what happened
(turn_ended, tick, mark, human_*) and asks what to type next (next_message, compose)."""
import contextlib
import difflib
import json
import re
import sqlite3
import time

try:
    from . import words
except ImportError:  # Run as a plain module next to words.py.
    import words

ROLES = words.ROLES
LEAD_OF = {'coder': 'auditor', 'researcher': 'orchestrator', 'auditor': 'orchestrator'}  # Who helps when it is stuck.
LINKS = {frozenset(pair) for pair in (('orchestrator', 'researcher'), ('orchestrator', 'auditor'), ('auditor', 'coder'))}
HUBS = ('orchestrator', 'auditor')
LEAVES = ('researcher', 'coder')
TOP = 'orchestrator'
SCHEMA_VERSION = 3
SCALE = float(__import__('os').environ.get('AGENT_PAIR_TIME_SCALE', 1))  # Tests run the clock faster.
STEP = 5 * 60 * SCALE            # One step of the ladder: 5 minutes.
WAIT_DEFAULT = 30 * 60 * SCALE   # A PAIR-WAIT with no time (2026-12-11: was 10; the coder's jobs ran 30-60 minutes).
ALARM_AFTER = 60 * 60 * SCALE    # A request whose holder renewed its checks this long with no progress report: the lead is told.
ALARM_WAKES = 2                  # ... and only after at least this many real wake-ups answered by waiting again.
WAIT_MIN, WAIT_MAX = 60 * SCALE, 60 * 60
AWAY_AFTER = 30 * 60 * SCALE     # With the PC set to shut down, a blocking question waits this long for the human.
LOOSE_WORDS = 12         # A hub's header-less reply longer than this gets the relay's note; shorter is a quiet turn.
MAX_REPAIRS = 3          # Notes at once for the same broken reply in a row; after that the ladder takes over.
NO_QUESTION = 'no such question'  # human_answered: the answer named a question nobody asked, so it reached nobody.
LOOP_REPEATS = 3         # Near-identical exchanges on one link before the next message is held.
DUPLICATE = 'duplicate event'

SCHEMA = '''
CREATE TABLE IF NOT EXISTS state (key TEXT PRIMARY KEY, value TEXT);
CREATE TABLE IF NOT EXISTS inbox (event_id TEXT PRIMARY KEY, seen REAL);
CREATE TABLE IF NOT EXISTS log (id INTEGER PRIMARY KEY, at REAL, kind TEXT, role TEXT, text TEXT);
CREATE TABLE IF NOT EXISTS messages (id INTEGER PRIMARY KEY, to_role TEXT, sender TEXT, kind TEXT, body TEXT, what TEXT,
    state TEXT, created REAL, changed REAL, request INTEGER, ask TEXT, event TEXT);
CREATE TABLE IF NOT EXISTS requests (id INTEGER PRIMARY KEY, kind TEXT, issuer TEXT, holder TEXT, parent INTEGER, body TEXT,
    state TEXT, opened REAL, closed REAL);
CREATE TABLE IF NOT EXISTS notes (id INTEGER PRIMARY KEY, at REAL, role TEXT, kind TEXT, text TEXT);
CREATE TABLE IF NOT EXISTS questions (id INTEGER PRIMARY KEY, at REAL, role TEXT, text TEXT, blocking INTEGER, state TEXT,
    answer TEXT, answered REAL);
CREATE TABLE IF NOT EXISTS timers (role TEXT, request INTEGER, due REAL, reason TEXT, renewals INTEGER, since REAL,
    PRIMARY KEY (role, request));
CREATE TABLE IF NOT EXISTS incidents (id INTEGER PRIMARY KEY, request INTEGER, holder TEXT, stage INTEGER, since REAL,
    acted REAL, state TEXT);
CREATE TABLE IF NOT EXISTS checkpoints (id INTEGER PRIMARY KEY, at REAL, role TEXT, pause INTEGER, text TEXT);
'''

NOTES = {
    'held': 'Your last reply came from a turn that also carried a message the human typed meanwhile, so the relay cannot '
            'tell which words were for the team. Nothing was sent and nothing was saved. If something should go on, send only '
            'that now, under its header.',
    'faults': 'Nothing was sent: {faults}. Fix that and send the whole reply again.{legal}',
    'loose': 'Your last reply had no header, so no agent and no note received it. If part of it was for someone, send that '
             'part under its header ({forms}); or reply with only that header to send your last text under it as it is. If '
             'it was for nobody, write PAIR-NOTHING.',
    'probe': 'Are you OK on {item}? You hold it and nothing is running. {ways}',
    'probe2': 'Second check-in on {item}: nothing has moved for {minutes} minutes. {ways}',
    'lead': 'The {role} ({name}) has not moved on {item} for {minutes} minutes. {probes}{last} Send it a clearer request, '
            'withdraw {number} (PAIR-CANCEL {number}) and do it another way, or {up}.',
    'lead-last': ' Its last message to you on {item} (#{id}): "{excerpt}".',
    'wake': 'Your PAIR-WAIT is over.',
    'unsaid': 'Your last reply answered the human, so {words} in it reached only the human{why}. The relay acts on '
              'relay words only in a relay turn: if one was meant for the relay, send it again in your next relay turn.',
    'activate': 'The relay is ready. Continue the task already agreed in this conversation. Send work under its relay '
                'header. If you have no task yet, reply PAIR-NOTHING and wait for the human.',
    'waits': 'The {role} ({name}) renewed {count} checks on {item}. No new progress report reached the {issuer} for {minutes} '
             'minutes. Check the job. If it is healthy, write PAIR-NOTHING.',
    'confirm-result': 'Plan {plan} still has open work: {open}{stop} Check each item. If all are complete, send PAIR-RESULT {plan} '
                      'alone to release your saved result. If work remains, continue it and send a fresh result when ready.',
    'foreign': '{items} needs a reply from its holder or acceptance by the {who}. Your result for plan {plan} is saved: send '
               'PAIR-RESULT {plan} alone again once it has cleared.',
    'blocker': 'Plan {plan} is finished except {item}, which the {holder} holds. If its work is done, accept it: '
               'PAIR-ACCEPT {number} with what you checked.',
    'away': 'The human has not answered for {minutes} minutes and is most likely away. Decide yourself: make the most '
            'sensible assumption, say it in a PAIR-NOTE so they can change it later, and carry on. If the job truly cannot go '
            'on, end with PAIR-DONE and say what is open. Question: "{question}"',
    'confirm-done': 'Still open: {open}. For each completed request, use PAIR-ACCEPT with its number and what you checked. '
                    'If the job is finished anyway, send PAIR-DONE again with what stays open; otherwise carry on.',
    'confirm-handoff': 'Plan {number} is still open with the auditor and PAIR-HANDOFF replaces it. For a question use '
                       'PAIR-REQUEST auditor, for a correction PAIR-FYI auditor. To replace the plan, send the PAIR-HANDOFF again.',
    'loop': 'The {a} and the {b} have exchanged {count} near-identical messages. The next one is held. Tell them what to '
            'do next.',
    'undelivered': 'A message to the {role} ({name}) did not start a turn: its pane may be waiting on a question or a '
                   'permission. It is not typed again.{message} Decide what next.',
    'unsure': 'A message to the {role} ({name}), #{id} from the {sender}, started a turn that {why}, so it may not have '
              'been acted on. It is not typed again. Ask the {role} about it, or decide what next.',
    'undelivered-from': ' It was #{id}, from the {sender}.',
    'failed': 'The turn of the {role} ({name}) {what} without a reply. It held: {items}. Decide what next.',
    'checkpoint': 'The human paused the work: "{reason}". Finish only what is already running and start nothing new, then '
                  'write a short checkpoint as plain text: what is done, what is running or stopped, how to resume.',
    'resume': 'The human lifted the pause: the relay runs again.{lost} You hold: {items}.{checkpoint}',
    'cancelled': 'Stop work on {number}: the {issuer} withdrew it. Say in one line what you had already changed.',
    'superseded': 'Plan {old} is replaced by plan {new} below; steps of the old plan that were still waiting are dropped.',
}


def linked(a, b):
    return frozenset((a, b)) in LINKS


def above(a, b):
    """Whether a stands above b in the chain of leads (the orchestrator above everyone, the auditor above the coder)."""
    while b in LEAD_OF:
        b = LEAD_OF[b]
        if b == a:
            return True
    return False


BIG = ('fable', 'opus', 'mythos', 'astra')  # Models that get the short relay line; any other or unknown model gets the long one.


def is_big(model):
    return bool(model) and any(name in str(model).lower() for name in BIG)


def similar(a, b):
    a, b = ' '.join(a.lower().split())[:600], ' '.join(b.lower().split())[:600]
    return bool(a and b) and difflib.SequenceMatcher(None, a, b).ratio() >= 0.9


class Relay4:
    """The journal and the rules of one four-agent relay."""

    def __init__(self, path, members=None, now=time.time, readonly=False):
        self.now = now
        self.db = (sqlite3.connect(f'file:{path}?mode=ro', uri=True) if readonly else sqlite3.connect(str(path)))
        self.db.isolation_level = None
        if readonly:
            return
        self.db.execute('PRAGMA journal_mode=WAL')
        with self.tx():
            self.db.executescript(SCHEMA) if False else [self.db.execute(s) for s in SCHEMA.strip().split(';\n') if s.strip()]
            self._migrate()
            if self.raw('schema') is None:
                self.put('schema', SCHEMA_VERSION)
                self.put('members', members or {role: f'Agent {i}' for i, role in enumerate(ROLES, 1)})
                self.put('life', 'setup')  # setup, running, paused, stopped
                self.put('ready', [])

    def _migrate(self):
        """2026-12-11: one timer per agent AND request (request 0: its own job), and requests remember a runtime estimate
        and who accepted them. An older journal is brought along; its timers keep their due times."""
        columns = {row[1]: row[5] for row in self.db.execute('PRAGMA table_info(timers)')}
        if columns.get('role') == 1 and not columns.get('request'):
            self.db.execute('ALTER TABLE timers RENAME TO timers_old')
            self.db.execute('CREATE TABLE timers (role TEXT, request INTEGER, due REAL, reason TEXT, renewals INTEGER, since REAL, '
                            'PRIMARY KEY (role, request))')
            self.db.execute('INSERT INTO timers SELECT role, COALESCE(request, 0), due, reason, renewals, since FROM timers_old')
            self.db.execute('DROP TABLE timers_old')
        have = {row[1] for row in self.db.execute('PRAGMA table_info(requests)')}
        for column, kind in (('estimate', 'REAL'), ('accepted_by', 'TEXT'), ('evidence', 'TEXT')):
            if column not in have:
                self.db.execute(f'ALTER TABLE requests ADD COLUMN {column} {kind}')

    # --- the journal -----------------------------------------------------------------------------------------
    @contextlib.contextmanager
    def tx(self):
        if self.db.in_transaction:
            yield
            return
        self.db.execute('BEGIN IMMEDIATE')
        try:
            yield
        except BaseException:
            self.db.execute('ROLLBACK')
            raise
        self.db.execute('COMMIT')

    def event(self, event_id, work):
        """Apply one event once: its id, what it changes and the mail it queues, in one transaction."""
        with self.tx():
            if event_id is not None:
                if self.db.execute('SELECT 1 FROM inbox WHERE event_id = ?', (str(event_id),)).fetchone():
                    return DUPLICATE
                self.db.execute('INSERT INTO inbox VALUES (?, ?)', (str(event_id), self.now()))
            return work()

    def raw(self, key):
        row = self.db.execute('SELECT value FROM state WHERE key = ?', (key,)).fetchone()
        return row[0] if row else None

    def get(self, key, default=None):
        value = self.raw(key)
        return default if value is None else json.loads(value)

    def put(self, key, value):
        self.db.execute('INSERT INTO state VALUES (?, ?) ON CONFLICT(key) DO UPDATE SET value = excluded.value',
                        (key, json.dumps(value)))

    def record(self, kind, role, text):
        self.db.execute('INSERT INTO log (at, kind, role, text) VALUES (?, ?, ?, ?)', (self.now(), kind, role, text))

    def rows(self, sql, args=()):
        cursor = self.db.execute(sql, args)
        names = [c[0] for c in cursor.description]
        return [dict(zip(names, row)) for row in cursor.fetchall()]

    def one(self, sql, args=()):
        found = self.rows(sql, args)
        return found[0] if found else None

    # --- names and brackets ----------------------------------------------------------------------------------
    def name(self, role):
        return (self.get('members') or {}).get(role, role)

    def names(self):
        """Pane names as the reader may meet them in a header: {'agent 3': 'auditor'}."""
        return {str(name).lower(): role for role, name in (self.get('members') or {}).items()}

    def who(self, role):
        return f'{role} · {self.name(role)}' if role in ROLES else role  # 'relay', 'human'

    def bracket(self, message):
        return f"[{self.who(message['sender'])} → {self.who(message['to_role'])}" + (
            f" · {message['what']}]" if message['what'] else ']')

    # --- mail ------------------------------------------------------------------------------------------------
    def send(self, to_role, sender, kind, body, what='', request=None, ask=None, event=None, state='queued'):
        cursor = self.db.execute(
            'INSERT INTO messages (to_role, sender, kind, body, what, state, created, changed, request, ask, event) '
            'VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)',
            (to_role, sender, kind, body, what, state, self.now(), self.now(), request, json.dumps(ask) if ask else None,
             None if event is None else str(event)))
        return cursor.lastrowid

    def note_to(self, role, kind, text, what='', request=None, ask=None):
        """A message from the relay itself; it has a number like any other, so its answer is never an orphan."""
        return self.send(role, 'relay', kind, text, what=what, request=request, ask=ask)

    def message(self, message_id):
        found = self.one('SELECT * FROM messages WHERE id = ?', (message_id,))
        if found and found['ask']:
            found['ask'] = json.loads(found['ask'])
        return found

    def next_message(self, role):
        """The oldest message waiting for this agent, one at a time: none while one of its messages is being typed or
        answered, none after the end, and while paused only the pause's own."""
        life = self.get('life')
        if life == 'stopped':
            return self.one("SELECT * FROM messages WHERE to_role = ? AND state = 'queued' AND kind = 'farewell' ORDER BY id LIMIT 1", (role,))
        if self.one("SELECT 1 FROM messages WHERE to_role = ? AND state IN ('typed', 'started')", (role,)):
            return None
        extra = " AND kind IN ('checkpoint-ask', 'setup')" if life == 'paused' else ''
        found = self.one(f"SELECT * FROM messages WHERE to_role = ? AND state = 'queued'{extra} ORDER BY id LIMIT 1", (role,))
        if found and found['ask']:
            found['ask'] = json.loads(found['ask'])
        return found

    def compose(self, message_id):
        """The text typed into the receiver's chat: the bracket, the words, and how many more wait."""
        message = self.message(message_id)
        if message['kind'] == 'setup':
            return message['body']
        waiting = self.rows("SELECT sender FROM messages WHERE to_role = ? AND state = 'queued' AND id != ? AND kind != 'farewell'",
                            (message['to_role'], message_id))
        text = self.bracket(message) + '\n\n' + message['body']
        preface = self.get('preface:' + message['to_role'])
        if preface and message['kind'] not in ('checkpoint-ask', 'setup'):
            text += '\n\n(Relay: ' + preface + ')'
            self.put('preface:' + message['to_role'], None)
        if waiting and self.get('life') != 'paused':
            senders = sorted({row['sender'] for row in waiting})
            text += (f"\n\n(also queued for you: {len(waiting)} more, from the {' and the '.join(senders)}; "
                     'they come one at a time)')
        return text

    def footer(self, message_id, big=False):
        """The relay's one line at the end of a delivered message: what the receiver does next. big: the receiver is a
        large model, which gets the short sentence; any other gets the short one and the longer addition (2026-12-11:
        small models forget the words long after their brief)."""
        message = self.message(message_id)
        if not message:
            return ''
        kind, to, number = message['kind'], message['to_role'], message['request']
        request = self.request(number)
        short, more = '', ''
        if kind == 'request' and request:
            short = f'When finished, answer under PAIR-REPLY #{number}.'
            more = (f'Put the header on its own line and the result below. For progress use PAIR-FYI {request["issuer"]} #{number}. '
                    'Plain text above a PAIR-WAIT is only progress.')
            if request.get('estimate'):
                minutes = max(1, int(round(request['estimate'] / 60 / SCALE)))
                short += (f' The {request["issuer"]} expects this to take at least {minutes} minutes. Check that the job started, '
                          f'then PAIR-WAIT #{number} {min(minutes, 60)}m.')
                more += ' Keep completion and error notices active.'
        elif kind == 'plan':
            short, more = f'Return the checked plan under PAIR-RESULT #{number}.', 'Check each requested result against the work delivered.'
        elif kind == 'task':
            short, more = 'Give the plan to the auditor under PAIR-HANDOFF.', 'Use PAIR-DONE when the whole task is checked.'
        elif kind == 'result':
            accepted = (message['ask'] or {}).get('accepted') if isinstance(message['ask'], dict) else None
            short = (f'The auditor accepted {", ".join("#%d" % n for n in accepted)} with plan #{number}. ' if accepted else '')
            short += f'Review plan #{number} before PAIR-DONE.'
            more = 'Check each requested result against the work delivered.'
        elif kind == 'wake':
            due = (message['ask'] or {}).get('requests') if isinstance(message['ask'], dict) else None
            items = [self.request(n) for n in (due or ([number] if number else []))]
            items = [r for r in items if r and r['state'] == 'open']
            if items:
                checks = []
                for r in items:
                    finish = {'plan': f"PAIR-RESULT #{r['id']}", 'task': 'PAIR-DONE'}.get(r['kind'], f"PAIR-REPLY #{r['id']}")
                    checks.append(f"Check #{r['id']}. Finish with {finish}, or use PAIR-WAIT #{r['id']} for the next useful check.")
                short = ' '.join(checks)
                more = (f"If 35 minutes remain, use PAIR-WAIT #{items[0]['id']} 35m. New mail can reach you sooner.")
            else:
                short = 'Check your job. Report anything ready or set its next useful check.'
        elif kind == 'fyi':
            about = self.request((message['ask'] or {}).get('progress')) if isinstance(message['ask'], dict) else None
            if about and about['state'] == 'open' and about['kind'] == 'request' and self.may_accept(to, about):
                short = f"#{about['id']} is open. If you checked the finished work, use PAIR-ACCEPT #{about['id']}."
                more = 'Put what you checked below the header.'
            else:
                short, more = 'For information. If you have nothing to send, write PAIR-NOTHING.', 'This FYI leaves requests open.'
        elif kind == 'reply' and number:
            short, more = f'#{number} is answered.', 'Use the answer. You owe no acknowledgement.'
        elif kind == 'answer':
            short = "Use the human's answer to continue."
        if not short:
            return ''
        return short if big or not more else short + ' ' + more

    def mark(self, message_id, state):
        """Delivery progress: 'typed', 'started' (its turn began), 'held' (uncertain: never typed again), 'queued' (it was
        not typed after all)."""
        assert state in ('queued', 'typed', 'started', 'held'), state
        self.db.execute("UPDATE messages SET state = ?, changed = ? WHERE id = ? AND state NOT IN ('done', 'dropped')",
                        (state, self.now(), message_id))
        if state == 'started' and self.one("SELECT 1 FROM requests WHERE id = ? AND state = 'open'", (message_id,)) \
                and not self.get(f'delivered:{message_id}'):
            # The alarm's clock starts when the work reaches its holder, not when it was queued (Codex).
            self.put(f'delivered:{message_id}', self.now())
            self.put(f'progress:{message_id}', self.now())

    def in_flight(self, role):
        """The message this agent's running turn answers (typed or started, not yet answered)."""
        return self.one("SELECT * FROM messages WHERE to_role = ? AND state IN ('typed', 'started') ORDER BY id DESC LIMIT 1", (role,))

    # --- requests --------------------------------------------------------------------------------------------
    def open_request(self, kind, issuer, holder, body, parent=None, number=None):
        cursor = self.db.execute('INSERT INTO requests (id, kind, issuer, holder, parent, body, state, opened) VALUES (?, ?, ?, ?, ?, ?, ?, ?)',
                                 (number, kind, issuer, holder, parent, body, 'open', self.now()))
        return cursor.lastrowid

    def close_request(self, number, state='answered'):
        self.db.execute("UPDATE requests SET state = ?, closed = ? WHERE id = ? AND state = 'open'", (state, self.now(), number))
        self.db.execute("UPDATE incidents SET state = 'closed' WHERE request = ? AND state = 'open'", (number,))
        self.db.execute('DELETE FROM timers WHERE request = ?', (number,))
        # A wake-up or an alarm about it that has not gone out yet is about nothing now.
        self.db.execute("UPDATE messages SET state = 'dropped', changed = ? WHERE request = ? AND sender = 'relay' "
                        "AND kind IN ('wake', 'alarm', 'probe') AND state = 'queued' AND COALESCE(ask, '') NOT LIKE '%\"own\": true%'",
                        (self.now(), number))

    def open_below(self, number):
        """Open requests anywhere under this one (children, grandchildren), deepest last."""
        found, frontier = [], [number]
        while frontier:
            children = self.rows('SELECT * FROM requests WHERE parent = ? ORDER BY id', (frontier.pop(0),))
            found += [child for child in children if child['state'] == 'open']
            frontier += [child['id'] for child in children]  # A withdrawn child may still have open work below it.
        return found

    def may_accept(self, role, request):
        """The issuer of a request, or an agent above both its issuer and its holder (the bigger model may close what
        the smaller one forgot)."""
        return role == request['issuer'] or (above(role, request['issuer']) and above(role, request['holder']))

    def progressed(self, number, body=None):
        """A report about this request reached its issuer: the alarm's clock and count start again. The same report
        again is not progress (Codex: one FYI repeated every 30 minutes would have hidden a dead job for ever)."""
        if body is not None:
            last = self.get(f'progress-text:{number}')
            if last is not None and ' '.join(last.split()) == ' '.join(body.split()):
                return  # Word for word the same report as last time.
            self.put(f'progress-text:{number}', body)
        self.put(f'progress:{number}', self.now())
        alarm = self.get(f'alarm:{number}') or {}
        alarm['wakes'] = 0
        self.put(f'alarm:{number}', alarm)

    def preface(self, role, text):
        old = self.get('preface:' + role)
        self.put('preface:' + role, (old + ' ' if old else '') + text)

    def request(self, number):
        return self.one('SELECT * FROM requests WHERE id = ?', (number,)) if number is not None else None

    def held(self, role, kinds=None):
        """Open requests this agent must answer, oldest first."""
        found = self.rows("SELECT * FROM requests WHERE holder = ? AND state = 'open' ORDER BY id", (role,))
        return [r for r in found if kinds is None or r['kind'] in kinds]

    def issued(self, role, parent='any'):
        found = self.rows("SELECT * FROM requests WHERE issuer = ? AND state = 'open' ORDER BY id", (role,))
        return [r for r in found if parent == 'any' or r['parent'] == parent]

    def label(self, request):
        """How a request is named to an agent: 'plan #12', 'the task #1', '#41'."""
        return {'plan': f"plan #{request['id']}", 'task': f"the task #{request['id']}"}.get(request['kind'], f"#{request['id']}")

    # --- starting --------------------------------------------------------------------------------------------
    def setup(self, briefs, task=None, event_id=None):
        """Queue each member's brief ({role: text}); every READY is counted, and the task goes out after the fourth.
        task='' (four agents started without a task): after the fourth READY the orchestrator is told once that the
        relay is ready (NOTES['activate']); task=None: the task comes later (start())."""
        def work():
            for role in ROLES:
                if role in briefs:
                    self.send(role, 'relay', 'setup', briefs[role])
            if task is not None:
                self.put('task', task)
            return 'setup'
        return self.event(event_id, work)

    def agent_ready(self, role, event_id=None):
        return self.event(event_id, lambda: self._ready(role))

    def _ready(self, role):
        ready = sorted(set(self.get('ready') or []) | {role})
        self.put('ready', ready)
        if len(ready) == len(ROLES) and self.get('life') == 'setup' and self.get('task'):
            self._begin(self.get('task'))
            return 'all ready: task to orchestrator'
        if len(ready) == len(ROLES) and self.get('life') == 'setup' and self.get('task') == '':
            self._activate()
            return 'all ready: the orchestrator is told'
        return 'ready'

    def _activate(self):
        """Four agents started without a task: the relay runs, and the orchestrator hears once that it is ready. No task is invented; leaving setup makes a second READY, a re-brief or a resume
        send nothing more."""
        self.put('life', 'running')
        self.note_to(TOP, 'info', NOTES['activate'], what='the relay is ready')
        self.record('activated', 'relay', NOTES['activate'])

    def start(self, task, event_id=None):
        """The human's task (given after the briefs): it goes out once all four are ready."""
        def work():
            self.put('task', task)
            if len(self.get('ready') or []) == len(ROLES) and self.get('life') == 'setup':
                self._begin(task)
                return 'task to orchestrator'
            return 'task kept until all four are ready'
        return self.event(event_id, work)

    def _begin(self, task):
        self.put('life', 'running')
        number = self.send(TOP, 'human', 'task', task, what='')
        self.db.execute('UPDATE messages SET what = ?, request = ? WHERE id = ?', (f'the task #{number}', number, number))
        self.open_request('task', 'human', TOP, task, number=number)
        self.record('task', 'human', task)

    # --- a turn ended ----------------------------------------------------------------------------------------
    def turn_ended(self, event_id, role, origin, text, answering=None, mixed=False, sure=True):
        """An agent's turn ended. origin: 'relay' (a relay message started it; answering is that message's number),
        'auto' (its own job's notice) or 'you' (the human typed to it). sure=False: answering is only the message in
        flight for that role, not one the runtime saw start this turn. Only evidence settles it, a part of this reply
        that closes its request by number; otherwise it is kept for reconciliation and never settled by the guess
        (receipt_unsure; audit finding 1). Returns a list of outcomes, each a dict with 'what' ('sent', 'note',
        'question', 'stuck', 'waiting', 'quiet', 'held', 'private', 'done', 'ignored', …) for the strip and the tests."""
        assert role in ROLES, role

        def work():
            outcomes = self._turn(role, origin, text or '', answering, mixed, sure)
            message = self.message(answering) if answering is not None and not sure else None
            if message and message['state'] in ('typed', 'started'):
                named = {part.arg for part in words.read_reply(text or '', self.names()).parts
                         if part.word in ('REPLY', 'RESULT')}   # PAIR-REPLY #41: its number, as written
                # Only the request or plan message itself (its number is the request's): a check-in, a wake-up or a note
                # about #41 has a number of its own and carries 41, and a reply to #41 shows nothing about its receipt.
                original = message['kind'] in ('request', 'plan') and message['request'] == message['id']
                if original and message['id'] in named and any(
                        outcome.get('what') == 'sent' and outcome.get('closes') == message['request'] for outcome in outcomes):
                    self.db.execute("UPDATE messages SET state = 'done', changed = ? WHERE id = ?", (self.now(), answering))
                else:
                    why = ('ended with a reply the relay held' if any(o.get('what') == 'held' for o in outcomes) else
                           'ended with a reply that does not name it')
                    outcomes.append({'what': 'unsure', 'number': answering, 'told': self._unsure(answering, why)})
            return outcomes
        result = self.event(event_id, work)
        return [{'what': 'ignored', 'why': DUPLICATE}] if result == DUPLICATE else result

    def receipt_unsure(self, message_id, event_id=None, why='ended without an answer to it'):
        """A message whose turn ended in a way that says nothing of whether it was acted on (it stopped on an error and
        the human took over): kept, never typed again, and its receiver's lead told (the human, for the orchestrator).
        Mail behind it can flow."""
        def work():
            message = self.message(message_id)
            if not message or message['state'] not in ('typed', 'started'):
                return 'nothing to do'
            return self._unsure(message_id, why)
        return self.event(event_id, work)

    def _unsure(self, message_id, why):
        message = self.message(message_id)
        self.mark(message_id, 'held')
        role = message['to_role']
        self.record('unsure', role, f'#{message_id} {why}')
        if role == TOP:
            return 'needs the human'
        self.note_to(LEAD_OF[role], 'lead', NOTES['unsure'].format(role=role, name=self.name(role), id=message_id,
                                                                   sender=message['sender'], why=why),
                     what=f'about the {role}', request=message['request'])
        return 'told the ' + LEAD_OF[role]

    def _turn(self, role, origin, text, answering, mixed, sure=True):
        envelope = self.message(answering) if answering is not None else None
        if envelope is not None and (envelope['to_role'] != role or envelope['state'] in ('done', 'dropped')):
            self.record('unmatched reply', role, text)
            return [{'what': 'ignored', 'why': 'answers no open relay message'}]
        if envelope is not None and sure:
            self.db.execute("UPDATE messages SET state = 'done', changed = ? WHERE id = ?", (self.now(), envelope['id']))
        elif envelope is not None:
            envelope = None  # A guess is no context: the reply is read as one no delivery started (turn_ended).
        # The human's words stay with them: such a turn is kept as 'private', and only 'reply' is ever quoted to another
        # agent (Codex, 2026-12-11: the lead's note quoted a private turn as the holder's "last words").
        self.record('private' if origin == 'you' or mixed else 'reply', role, text)
        if envelope is not None and envelope['kind'] == 'setup':
            return [{'what': 'ready', 'outcome': self._ready(role)}]
        life = self.get('life')
        if life in ('stopped', 'setup'):
            return [{'what': 'ignored', 'why': 'relay finished' if life == 'stopped' else 'not started'}]
        if origin == 'you':
            return self._human_turn(role, text)
        if mixed:
            # Hold before reading anything, notes too (Codex, round 1): the human's words may be in it.
            self.note_to(role, 'repair', NOTES['held'])
            return [{'what': 'held', 'why': 'the human typed into the same turn'}]
        if envelope is not None and envelope['kind'] == 'checkpoint-ask':
            return self._checkpoint(role, text)
        reply = words.read_reply(text, self.names())
        context = self._context(role, envelope)
        if envelope is not None and envelope['kind'] == 'repair' and (envelope['ask'] or {}).get('draft'):
            done = self._repair_answer(role, reply, envelope, context)
            if done is not None:
                return done
        if role == 'auditor':
            done = self._confirm_result(role, reply, envelope, context)
            if done is not None:
                return done
        faults, effects = self._decide(role, reply, envelope, context)
        if faults:
            return self._hold(role, text, faults)
        for effect in effects:
            if effect['do'] == 'confirm-result':
                effect['draft'] = text
        if any(part.word == 'NOTHING' for part in reply.parts):
            self.put('repairs:' + role, 0)
            return [{'what': 'quiet', 'why': 'PAIR-NOTHING'}]
        if role in HUBS and not reply.parts and words.words_in(reply.preamble) > LOOSE_WORDS:
            return self._loose(role, reply.preamble, context)
        if role in LEAVES and not reply.sends:
            effects = self._leaf_text(role, reply, envelope, context) + effects
        self.put('repairs:' + role, 0)
        outcomes = self._apply(role, effects, context)
        if not outcomes:
            outcomes = [{'what': 'quiet'}]
        return outcomes

    def _context(self, role, envelope):
        """The open request this turn works on: the one that started it, the one its answer belongs to, else the
        long job the agent holds. What the agent sends in the turn becomes that request's child."""
        number = envelope['request'] if envelope else None
        request = self.request(number)
        if request and request['state'] == 'open' and request['holder'] == role:
            return request
        if request and request['issuer'] == role:
            parent = self.request(request['parent'])
            if parent and parent['state'] == 'open' and parent['holder'] == role:
                return parent
        held = self.held(role)
        long_jobs = [r for r in held if r['kind'] in ('plan', 'task')]
        return (long_jobs or held or [None])[-1]

    def _forms(self, role):
        partners = ' or '.join(r for r in ROLES if linked(role, r))
        extra = {'orchestrator': '; PAIR-HANDOFF for a plan', 'auditor': "; PAIR-RESULT for the plan's result"}.get(role, '')
        return f'PAIR-REQUEST, PAIR-REPLY or PAIR-FYI for the {partners}{extra}; PAIR-NOTE for the human'

    def _decide(self, role, reply, envelope, context, confirmed=None):
        """Check the whole reply. Returns (faults, effects); with any fault nothing is done. confirmed: a plan whose open
        work the auditor has just confirmed, so its PAIR-RESULT goes through."""
        faults, effects = [], []
        for fault in reply.faults:
            partner = next((r for r in ROLES if linked(role, r)), 'auditor')
            faults.append(fault.replace('{partner}', LEAD_OF.get(role, partner)))
        if any(part.word == 'NOTHING' for part in reply.parts) and len(reply.parts) > 1:
            faults.append('Use PAIR-NOTHING alone, or remove it and send the addressed parts')
        elif any(part.word == 'NOTHING' and part.body.strip() for part in reply.parts):
            faults.append('PAIR-NOTHING takes no text under it; put a remark above it, or send the text to someone under its header')
        if any(part.word == 'RESULT' for part in reply.parts) and any(part.word == 'REQUEST' for part in reply.parts):
            faults.append('PAIR-RESULT closes the plan; it cannot come with a new PAIR-REQUEST. Send the request first, and '
                          'the result when that work is back')
        held = self.held(role)
        asks = [r['id'] for r in held if r['kind'] == 'request']
        plans = [r['id'] for r in held if r['kind'] == 'plan']
        bound = envelope['request'] if envelope and envelope['kind'] in ('request', 'plan', 'probe', 'wake') else None
        if any(part.word == 'DONE' for part in reply.parts) and reply.sends:
            faults.append('PAIR-DONE ends the relay; it cannot come in the same reply as new work')
        for part in reply.parts:
            word, arg, body = part.word, part.arg, part.body
            if word == 'UNKNOWN':
                continue
            owner = words.WORDS[word]['who']
            if owner != 'all' and owner != role:
                yours = {'DONE': "return a plan's result with PAIR-RESULT" if role == 'auditor' else 'report in plain text',
                         'RESULT': 'answer with PAIR-REPLY' if role == TOP else 'report in plain text',
                         'HANDOFF': 'give a step with PAIR-REQUEST coder' if role == 'auditor' else 'report in plain text',
                         'STUCK': f'ask your lead with PAIR-REQUEST {LEAD_OF.get(role, TOP)}, or the human with PAIR-ASK'}[word]
                faults.append(f"PAIR-{word} is the {owner}'s word; {yours}")
                continue
            if word in ('REQUEST', 'FYI'):
                if arg is None:
                    continue  # The reader has already said that the receiver is missing.
                if arg == role:
                    faults.append(f'PAIR-{word} {arg}: that is you')
                elif not linked(role, arg):
                    via = 'auditor' if {role, arg} == {'orchestrator', 'coder'} else 'orchestrator'
                    faults.append(f'you have no link to the {arg}: give it to the {via}, who passes it on')
                elif not body.strip():
                    faults.append(f'the PAIR-{word} part for the {arg} is empty')
                elif word == 'REQUEST':
                    estimate = words.seconds_of(part.span, self.now()) if part.span else None
                    effects.append({'do': 'send', 'to': arg, 'kind': 'request', 'body': body,
                                    'estimate': estimate * SCALE if estimate else None})
                else:
                    mine = [r for r in held if r['issuer'] == arg]
                    if part.number is not None and part.number not in [r['id'] for r in mine]:
                        have = ', '.join('#%d' % r['id'] for r in mine)
                        faults.append(f'PAIR-FYI {arg} #{part.number}: that is not a request you hold from the {arg}' +
                                      (f' (yours: {have})' if have else ''))
                        continue
                    about = (part.number if part.number is not None else bound if bound in [r['id'] for r in mine] else
                             mine[0]['id'] if len(mine) == 1 else None)
                    effects.append({'do': 'send', 'to': arg, 'kind': 'fyi', 'body': body, 'progress': about,
                                    'what': f'progress on #{about} · it stays open' if about else 'FYI · no reply expected'})
            elif word == 'REPLY':
                if not body.strip():
                    faults.append('PAIR-REPLY needs the answer under it')
                    continue
                target = arg
                if target is None:
                    target = (bound if bound in asks or bound in plans else asks[0] if len(asks) == 1 and not plans else
                              plans[0] if len(plans) == 1 and not asks else None)
                below = target in asks and (self.issued(role, parent=target) or (
                    context is not None and context['id'] == target and any(p.word == 'REQUEST' for p in reply.parts)))
                if target in asks and below:
                    effects.append({'do': 'send', 'to': self.request(target)['issuer'], 'kind': 'fyi', 'body': body,
                                    'what': f'update on #{target} · it stays open while work below it is open'})
                elif target in asks:
                    effects.append({'do': 'send', 'to': self.request(target)['issuer'], 'kind': 'reply', 'body': body,
                                    'closes': target, 'what': f'reply to your request #{target}'})
                elif target in plans:
                    # A reply under a plan reaches the plan's giver and the plan stays open (measured 2026-12-10: both
                    # small models confirmed a plan with PAIR-REPLY, 6 times in 6). Only PAIR-RESULT closes a plan.
                    effects.append({'do': 'send', 'to': self.request(target)['issuer'], 'kind': 'fyi', 'body': body,
                                    'what': f'update on plan #{target} · the plan stays open'})
                else:
                    late = self.request(arg) if arg is not None else None
                    if late and late['holder'] == role and late['state'] != 'open':
                        # A report on work someone already accepted: it still reaches the one who asked, as an update.
                        effects.append({'do': 'send', 'to': late['issuer'], 'kind': 'fyi', 'body': body,
                                        'what': f'late report on #{arg} · it was already closed'})
                        continue
                    have = ', '.join('#%d' % n for n in asks + plans)
                    faults.append('PAIR-REPLY must name one request you hold' + (f' (open for you: {have}); write PAIR-REPLY #number'
                                                                                 if have else ': you hold none, so use PAIR-FYI'))
            elif word == 'RESULT':
                if arg is not None and arg not in plans:
                    faults.append(f'PAIR-RESULT #{arg}: that is not a plan you hold' + (
                        ' (yours: ' + ', '.join('#%d' % n for n in plans) + ')' if plans else ''))
                    continue
                target = arg if arg in plans else (bound if bound in plans else plans[0] if len(plans) == 1 else None)
                below = self.open_below(target) if target is not None else []
                if target is not None and below and confirmed != target and body.strip():
                    effects.append({'do': 'confirm-result', 'plan': target, 'open': [r['id'] for r in below],
                                    'part': f'PAIR-RESULT #{target}\n{body}'})
                    continue
                if target is None:
                    faults.append('PAIR-RESULT closes a plan' + (': name it, PAIR-RESULT #' + ' or #'.join(map(str, plans)) if plans
                                                                 else ', and you hold no open plan; send it with PAIR-FYI orchestrator'))
                elif not body.strip():
                    faults.append('PAIR-RESULT needs the result under it')
                else:
                    effects.append({'do': 'send', 'to': self.request(target)['issuer'], 'kind': 'result', 'body': body,
                                    'closes': target, 'what': f'result of plan #{target}'})
            elif word == 'ACCEPT':
                found = self.request(arg)
                if found and found['kind'] == 'request' and found['state'] in ('answered', 'accepted'):
                    continue  # Closed meanwhile (live run n2, 2026-12-11: the coder's PAIR-REPLY crossed the auditor's accept).
                if not found or found['state'] != 'open' or found['kind'] != 'request':
                    faults.append(f'PAIR-ACCEPT #{arg}: there is no open request #{arg}' + (
                        ' (a plan closes with PAIR-RESULT, the task with PAIR-DONE)' if found and found['kind'] != 'request' else ''))
                elif not self.may_accept(role, found):
                    faults.append(f"PAIR-ACCEPT #{arg}: only the {found['issuer']}, who asked for it, or an agent above both may accept it")
                elif self.open_below(arg):
                    faults.append(f'PAIR-ACCEPT #{arg}: work below it is still open (' +
                                  ', '.join(f"#{r['id']} with the {r['holder']}" for r in self.open_below(arg)) + ')')
                elif not body.strip():
                    faults.append(f'PAIR-ACCEPT #{arg} needs one line under it saying what you checked')
                else:
                    effects.append({'do': 'accept', 'number': arg, 'evidence': body})
            elif word == 'NOTHING':
                continue
            elif word == 'HANDOFF':
                running = [r for r in self.issued(role) if r['kind'] == 'plan']
                confirmed = envelope is not None and envelope['kind'] == 'confirm-handoff'
                if words.words_in(body) < 3:
                    faults.append('PAIR-HANDOFF needs the plan under it')
                elif running and not confirmed:
                    effects.append({'do': 'confirm-handoff', 'plan': running[-1]['id']})
                else:
                    effects.append({'do': 'send', 'to': 'auditor', 'kind': 'plan', 'body': body, 'replaces': [r['id'] for r in running]})
            elif word == 'CANCEL':
                mine = [r['id'] for r in self.issued(role)]
                if arg not in mine:
                    faults.append('PAIR-CANCEL must name a request you made that is still open' + (
                        ' (yours: ' + ', '.join('#%d' % n for n in mine) + ')' if mine else ': you have none open'))
                else:
                    effects.append({'do': 'cancel', 'number': arg})
            elif word in ('NOTE', 'ASK', 'STUCK'):
                if not body.strip():
                    faults.append(f'PAIR-{word} needs its text under it')
                elif word == 'ASK' and '?' not in body:
                    effects.append({'do': 'note', 'text': body})  # No question in it: it is kept as a note.
                else:
                    effects.append({'do': {'NOTE': 'note', 'ASK': 'ask', 'STUCK': 'stuck'}[word], 'text': body})
            elif word == 'WAIT':
                effects.append({'do': 'wait', 'part': part, 'reason': body})
            elif word == 'DONE':
                effects.append({'do': 'done', 'text': body, 'envelope': envelope})
        # A wait belongs to one request: the one it names, else the one this turn is about, else the only one left
        # once this reply's own closures are counted (Codex, 2026-12-11: REPLY #7 plus WAIT had set the timer on #7).
        closing = {e.get('closes') for e in effects if e.get('closes')}
        left = [r for r in held if r['id'] not in closing]
        for effect in [e for e in effects if e['do'] == 'wait']:
            part = effect.pop('part')
            ids = [r['id'] for r in left]
            if part.number is not None:
                if part.number not in ids:
                    faults.append(f'PAIR-WAIT #{part.number}: you hold no open request #{part.number}' +
                                  (' (yours: ' + ', '.join('#%d' % n for n in ids) + ')' if ids else ''))
                    continue
                number = part.number
            elif bound in ids:
                number = bound
            elif (envelope and envelope['kind'] in ('reply', 'answer') and context is not None and context['id'] in ids
                  and context['holder'] == role and context['kind'] == 'request'):
                number = context['id']  # The answer to its own question arrived: the wait is for the request above it.
            elif len(ids) == 1:
                number = ids[0]
            elif not ids:
                number = 0  # Its own job, no request.
            else:
                faults.append('You hold ' + ', '.join('#%d' % n for n in ids) + '. Give this wait a number, for example '
                              f'PAIR-WAIT #{ids[-1]} 35m')
                continue
            seconds = words.seconds_of(part.arg, self.now())
            if not seconds:
                estimate = (self.request(number) or {}).get('estimate') if number else None
                seconds = min(estimate, WAIT_MAX) if estimate else WAIT_DEFAULT
            effect.update({'seconds': min(max(seconds, WAIT_MIN), WAIT_MAX), 'request': number,
                           'renewing': envelope['id'] if (envelope and envelope['kind'] == 'wake' and number and
                                       number in ((envelope['ask'] or {}).get('requests') or [envelope['request']])) else None})
        confirms = [e for e in effects if e['do'] in ('confirm-handoff', 'confirm-result')]
        if confirms and not faults:
            return [], confirms[:1]  # Nothing else of the reply is done until the hand-off or the plan's open work is confirmed.
        return faults, effects

    def _leaf_text(self, role, reply, envelope, context):
        """A leaf's plain text on a turn its lead (or its own job) started always goes to its lead: as the reply when
        the turn answers a request, as progress above a PAIR-WAIT, otherwise as an FYI."""
        body, lead = reply.preamble.strip(), LEAD_OF[role]
        if not body:
            return []
        waits = any(part.word == 'WAIT' for part in reply.parts)
        kind = envelope['kind'] if envelope else None
        held = [r for r in self.held(role)]
        target = None
        if kind in ('request', 'probe', 'wake', 'resume', 'cancel') or envelope is None:
            bound = self.request(envelope['request']) if envelope and envelope['request'] else None
            if bound and bound['state'] == 'open' and bound['holder'] == role:
                target = bound
            elif bound and bound['holder'] == role and kind == 'request':
                # Its request was accepted or withdrawn while it worked: the answer is a late report on that one.
                return [{'do': 'send', 'to': bound['issuer'], 'kind': 'fyi', 'body': body,
                         'what': f"late report on #{bound['id']} · it was already closed"}]
            elif len(held) == 1 and kind != 'cancel':
                target = held[0]
        elif kind in ('reply', 'answer') and context and context['holder'] == role and context['state'] == 'open':
            target = context  # The answer to its own question arrived: its plain text is now the report on that step.
        if envelope is None and not held and not self.one('SELECT 1 FROM timers WHERE role = ?', (role,)):
            return []  # Its own turn with nothing owed: the text stays in its chat.
        if target and not waits and self.issued(role, parent=target['id']):
            # Work it asked for below this request is still open: the answer is an update, as for PAIR-REPLY (Codex).
            return [{'do': 'send', 'to': target['issuer'], 'kind': 'fyi', 'body': body, 'progress': target['id'],
                     'what': f"update on #{target['id']} · it stays open while work below it is open"}]
        if target and not waits:
            return [{'do': 'send', 'to': target['issuer'], 'kind': 'reply', 'body': body, 'closes': target['id'],
                     'what': f"reply to your request #{target['id']}"}]
        what = (f"progress on #{target['id']} · still working" if target and waits else 'FYI · no reply expected')
        return [{'do': 'send', 'to': lead, 'kind': 'fyi', 'body': body, 'what': what,
                 'progress': target['id'] if target and target['issuer'] == lead else None}]

    def _hold(self, role, text, faults):
        """A broken reply: nothing is sent, nothing saved; one exact note at once, at most twice in a row."""
        same = self.get('fault:' + role) == faults[0]
        count = (self.get('repairs:' + role) or 0) + 1 if same else 1  # A different fault starts the count again.
        self.put('repairs:' + role, count)
        self.put('fault:' + role, faults[0])
        self.record('held', role, '; '.join(faults))
        if count <= MAX_REPAIRS:
            legal = ' Your forms: ' + self._forms(role) + '.' if any('not a word' in f or "'s word" in f for f in faults) else ''
            self.note_to(role, 'repair', NOTES['faults'].format(faults='; '.join(faults), legal=legal))
        return [{'what': 'held', 'why': '; '.join(faults), 'told': count <= MAX_REPAIRS}]

    def _loose(self, role, text, context):
        """A hub's longer reply with no header at all: kept, and the hub is asked once what it was."""
        count = (self.get('repairs:' + role) or 0) + 1
        self.put('repairs:' + role, count)
        self.record('no header', role, text)
        if count <= MAX_REPAIRS:
            self.note_to(role, 'repair', NOTES['loose'].format(forms=self._forms(role)),
                         request=context['id'] if context else None, ask={'draft': text})
        return [{'what': 'held', 'why': 'no header: nobody received it', 'told': count <= MAX_REPAIRS}]

    def _repair_answer(self, role, reply, envelope, context):
        """The turn that answers the no-header note. A bare header sends the kept text under it; the same text again
        with no header is kept as a note for the human; anything else is read as an ordinary reply (None)."""
        draft = envelope['ask']['draft']
        bare = [part for part in reply.parts if not part.body.strip()]
        if len(reply.parts) == 1 and bare and words.words_in(reply.preamble) <= 3 and bare[0].word in (
                'REQUEST', 'REPLY', 'FYI', 'HANDOFF', 'RESULT', 'NOTE', 'ASK'):
            bare[0].body = draft
            faults, effects = self._decide(role, words.Reply(parts=reply.parts), envelope, context)
            if faults:
                return self._hold(role, draft, faults)
            self.put('repairs:' + role, 0)
            return self._apply(role, effects, context) or [{'what': 'quiet'}]
        if reply.faults:
            return None
        if not reply.parts and ' '.join(reply.preamble.split()) == ' '.join(draft.split()):
            self.db.execute('INSERT INTO notes (at, role, kind, text) VALUES (?, ?, ?, ?)', (self.now(), role, 'no header', draft))
            self.put('repairs:' + role, 0)
            return [{'what': 'note', 'text': draft, 'kept': 'sent twice with no header'}]
        if not reply.parts:
            self.put('repairs:' + role, 0)
            return [{'what': 'quiet'}]  # It was for nobody.
        return None

    def _confirm_result(self, role, reply, envelope, context):
        """The auditor answers the list of a plan's open work. PAIR-RESULT #plan alone accepts that work and sends the
        saved result; anything else is an ordinary reply and the saved result is dropped (None)."""
        bare = (len(reply.parts) == 1 and reply.parts[0].word == 'RESULT' and not reply.parts[0].body.strip()
                and reply.parts[0].arg is not None and not reply.preamble.strip())
        pending = self.get(f'pending-result:{reply.parts[0].arg}') if bare else None
        if not bare or not pending:
            if envelope is not None and envelope['kind'] == 'confirm-result' and reply.parts and not bare:
                self.put(f"pending-result:{(envelope['ask'] or {}).get('plan')}", None)  # It went on working: the draft is old.
            return None
        plan = reply.parts[0].arg
        if self.request(plan) is None or self.request(plan)['state'] != 'open':
            self.put(f'pending-result:{plan}', None)
            return [{'what': 'quiet', 'why': f'plan #{plan} is no longer open'}]
        below = self.open_below(plan)
        if below and sorted(r['id'] for r in below) != sorted(pending['open']):
            self._ask_result(role, plan, below, pending['draft'])
            return [{'what': 'held', 'why': f'the open work of plan #{plan} changed; asked again', 'told': True}]
        mine = [r for r in below if self.may_accept(role, r)]
        foreign = [r for r in below if not self.may_accept(role, r)]
        if foreign:
            item = ', '.join(f"#{r['id']}" for r in foreign)
            who = TOP
            self.note_to(role, 'info', NOTES['foreign'].format(items=item, who=who, plan=f'#{plan}'))
            for r in foreign:
                self.note_to(who, 'info', NOTES['blocker'].format(plan=f'#{plan}', item=f"#{r['id']}", holder=r['holder'],
                                                                  number=f"#{r['id']}"), request=r['id'])
            pending['open'] = [r['id'] for r in below]
            self.put(f'pending-result:{plan}', pending)  # Kept: the same bare result releases it once this has cleared.
            return [{'what': 'held', 'why': f'plan #{plan} waits for {item}', 'told': True}]
        # The whole draft is checked before anything changes (Codex: a failed draft had already closed the requests).
        draft = words.read_reply(pending['draft'], self.names())
        faults, effects = self._decide(role, draft, None, context, confirmed=plan)
        if faults:
            self.put(f'pending-result:{plan}', None)
            return self._hold(role, pending['draft'], faults)
        self.put(f'pending-result:{plan}', None)
        by_draft = {e['number'] for e in effects if e['do'] == 'accept'}
        accepted = []
        for r in sorted(mine, key=lambda r: -r['id']):  # Deepest first.
            if r['id'] in by_draft:
                continue  # The draft accepts it itself, with its own words.
            self.close_request(r['id'], 'accepted')
            self.db.execute('UPDATE requests SET accepted_by = ?, evidence = ? WHERE id = ?', (role, f'with plan #{plan}', r['id']))
            accepted.append(r['id'])
        for effect in effects:
            if effect.get('kind') == 'result':
                effect['accepted'] = sorted(accepted + list(by_draft))
        self.put('repairs:' + role, 0)
        return self._apply(role, effects, context) or [{'what': 'quiet'}]

    def _ask_result(self, role, plan, below, draft):
        """Keep the draft (the newest one only) and list the plan's open work for the auditor to check."""
        # The quoted work stays exactly as written (a trailing "cd .." keeps its dots); only the stop before
        # "Check each item" is left out when the list already ends with one, so the note never reads "..".
        listed = '; '.join(f"#{r['id']} with the {r['holder']}: {' '.join(r['body'].split())[:80]}" for r in below)
        stop = '' if listed.endswith('.') else '.'
        self.put(f'pending-result:{plan}', {'open': [r['id'] for r in below], 'draft': draft})
        self.db.execute("UPDATE messages SET state = 'dropped', changed = ? WHERE to_role = ? AND kind = 'confirm-result' "
                        "AND request = ? AND state = 'queued'", (self.now(), role, plan))  # An older list is out of date.
        self.note_to(role, 'confirm-result', NOTES['confirm-result'].format(plan=f'#{plan}', open=listed, stop=stop),
                     request=plan, ask={'plan': plan})

    def _apply(self, role, effects, context):
        """Carry out a checked reply. Returns the strip's outcomes."""
        outcomes = []
        parent = context['id'] if context else None
        progress, moved = False, set()
        effects = [e for e in effects if e['do'] != 'wait'] + [e for e in effects if e['do'] == 'wait']  # Reports first.
        for effect in effects:
            do = effect['do']
            if do == 'send':
                outcomes += self._send_part(role, effect, parent)
                progress = True
                if effect.get('progress'):
                    self.progressed(effect['progress'], effect['body'])
                    moved.add(effect['progress'])
                elif parent:
                    moved.add(parent)
            elif do == 'confirm-result':
                self._ask_result(role, effect['plan'], [self.request(n) for n in effect['open']],
                                 effect.get('draft') or effect['part'])
                outcomes.append({'what': 'held', 'why': f"plan #{effect['plan']} still has open work; asked to confirm it", 'told': True})
            elif do == 'accept':
                found = self.request(effect['number'])
                self.close_request(found['id'], 'accepted')
                self.db.execute('UPDATE requests SET accepted_by = ?, evidence = ? WHERE id = ?', (role, effect['evidence'], found['id']))
                line = f"The {role} accepted #{found['id']}: {' '.join(effect['evidence'].split())[:200]}"
                untyped = self.db.execute("UPDATE messages SET state = 'dropped', changed = ? WHERE id = ? AND state = 'queued'",
                                          (self.now(), found['id'])).rowcount
                for other in {found['holder'], found['issuer']} - {role}:
                    if not (untyped and other == found['holder']):  # It never saw that work: nothing to tell it.
                        self.preface(other, line)
                outcomes.append({'what': 'accepted', 'number': found['id']})
                progress = True
            elif do == 'confirm-handoff':
                self.note_to(role, 'confirm-handoff', NOTES['confirm-handoff'].format(number='#%d' % effect['plan']))
                outcomes.append({'what': 'held', 'why': f"a plan (#{effect['plan']}) is still open; asked to confirm the new hand-off", 'told': True})
            elif do == 'cancel':
                outcomes.append(self._cancel(role, effect['number']))
                progress = True
            elif do == 'note':
                self.db.execute('INSERT INTO notes (at, role, kind, text) VALUES (?, ?, ?, ?)', (self.now(), role, 'note', effect['text']))
                outcomes.append({'what': 'note', 'text': effect['text']})
            elif do in ('ask', 'stuck'):
                self.db.execute('INSERT INTO questions (at, role, text, blocking, state) VALUES (?, ?, ?, ?, ?)',
                                (self.now(), role, effect['text'], int(do == 'stuck'), 'open'))
                outcomes.append({'what': 'stuck' if do == 'stuck' else 'question', 'text': effect['text']})
            elif do == 'wait':
                outcomes.append(self._wait(role, effect['seconds'], effect['reason'], effect['request'], effect['renewing']))
            elif do == 'done':
                outcomes += self._done(role, effect['text'], effect['envelope'])
        if progress:
            # A report on one request does not clear another's check-ins (Codex).
            for number in moved:
                self.db.execute("UPDATE incidents SET state = 'closed' WHERE request = ? AND state = 'open'", (number,))
        return outcomes

    def _send_part(self, role, effect, parent):
        to, kind, body = effect['to'], effect['kind'], effect['body']
        held = self._loop(role, to, body) if kind in ('request', 'fyi', 'reply') else False
        ask = {key: effect[key] for key in ('progress', 'accepted') if effect.get(key)} or None
        number = self.send(to, role, kind, body, what=effect.get('what', ''), request=effect.get('closes') or effect.get('progress'),
                           state='held' if held else 'queued', ask=ask)
        out = {'what': 'sent', 'to': to, 'kind': kind, 'number': number, 'text': body}
        if kind in ('request', 'plan'):
            for old in effect.get('replaces') or []:
                self._supersede(old, number)
            self.open_request(kind, role, to, body, parent=parent, number=number)
            if effect.get('estimate'):
                self.db.execute('UPDATE requests SET estimate = ? WHERE id = ?', (effect['estimate'], number))
            self.put(f'progress:{number}', self.now())
            what = (f'plan #{number} · it stays open until your PAIR-RESULT' if kind == 'plan' else
                    f'request #{number} · a reply is expected')
            self.db.execute('UPDATE messages SET what = ?, request = ? WHERE id = ?', (what, number, number))
        if effect.get('closes'):
            self.close_request(effect['closes'])
            out['closes'] = effect['closes']
        if held:
            out['held'] = 'the same message again and again'
        return [out]

    def _supersede(self, old, new):
        self.close_request(old, 'superseded')
        for child in self.rows("SELECT * FROM requests WHERE parent = ? AND state = 'open'", (old,)):
            self.close_request(child['id'], 'withdrawn')
            self.db.execute("UPDATE messages SET state = 'dropped', changed = ? WHERE id = ? AND state = 'queued'", (self.now(), child['id']))
        self.note_to('auditor', 'info', NOTES['superseded'].format(old='#%d' % old, new='#%d' % new))

    def _cancel(self, role, number):
        request = self.request(number)
        message = self.message(number)
        self.close_request(number, 'withdrawn')
        if message and message['state'] == 'queued':
            self.db.execute("UPDATE messages SET state = 'dropped', changed = ? WHERE id = ?", (self.now(), number))
            return {'what': 'cancelled', 'number': number, 'seen': False}
        self.send(request['holder'], role, 'cancel', NOTES['cancelled'].format(number='#%d' % number, issuer=role),
                  what=f'request #{number} withdrawn', request=number)
        return {'what': 'cancelled', 'number': number, 'seen': True}

    def _wait(self, role, seconds, reason, number, renewing=False):
        """A timer for this agent and request (0: its own job). Only a real wake-up answered by waiting again on the same
        request counts toward the alarm; after ALARM_WAKES of them and ALARM_AFTER with no progress report, the one who
        asked is told once in the request's life (2026-12-11: nine alarms in one night came from counting short waits)."""
        self.db.execute('INSERT INTO timers (role, request, due, reason, renewals, since) VALUES (?, ?, ?, ?, 0, ?) '
                        'ON CONFLICT(role, request) DO UPDATE SET due = excluded.due, reason = excluded.reason, '
                        'renewals = renewals + 1', (role, number, self.now() + seconds, reason, self.now()))
        out = {'what': 'waiting', 'due': self.now() + seconds, 'reason': reason, 'request': number or None}
        request = self.request(number) if number else None
        if not request or request['state'] != 'open':
            return out
        alarm = self.get(f'alarm:{number}') or {}
        if renewing and alarm.get('wake') != renewing:  # One wake-up counts once, however many waits answer it.
            alarm['wakes'] = alarm.get('wakes', 0) + 1
            alarm['wake'] = renewing
        self.put(f'alarm:{number}', alarm)
        quiet = self.now() - (self.get(f'progress:{number}') or request['opened'])
        if alarm.get('wakes', 0) >= ALARM_WAKES and quiet >= ALARM_AFTER and not alarm.get('sent') and role in LEAD_OF:
            told = request['issuer'] if request['issuer'] in ROLES and request['issuer'] != role else LEAD_OF[role]
            self.note_to(told, 'alarm', NOTES['waits'].format(role=role, name=self.name(role), count=alarm['wakes'],
                         item=self.label(request), issuer=request['issuer'], minutes=int(quiet // (60 * SCALE))),
                         what=f'about the {role}', request=number)
            alarm['sent'] = True
            self.put(f'alarm:{number}', alarm)
            out['lead told'] = told
        return out

    def _loop(self, sender, to, body):
        """Whether this message repeats the exchange on its link for the third time: then it is held and the lead of
        that link is told once."""
        key = 'talk:' + '>'.join((sender, to))
        back = self.get('talk:' + '>'.join((to, sender))) or []
        mine = (self.get(key) or []) + [body[:600]]
        self.put(key, mine[-LOOP_REPEATS:])
        again = len(mine) >= LOOP_REPEATS and all(similar(mine[-1], other) for other in mine[-LOOP_REPEATS:-1])
        echo = len(back) >= LOOP_REPEATS - 1 and all(similar(back[-1], other) for other in back[-(LOOP_REPEATS - 1):-1] or back[-1:])
        if not (again and echo):
            return False
        pair = '-'.join(sorted((sender, to)))
        if self.get('loop:' + pair):
            return True
        self.put('loop:' + pair, True)
        lead = TOP
        # The facts only: what the two wrote to each other was addressed to each other, not to the lead (round 2, D4).
        self.note_to(lead, 'lead', NOTES['loop'].format(a=sender, b=to, count=LOOP_REPEATS),
                     what=f'about the {sender} and the {to}')
        self.record('loop', sender, body[:200])
        return True

    # --- the end ---------------------------------------------------------------------------------------------
    def _done(self, role, text, envelope):
        open_now = [r for r in self.rows("SELECT * FROM requests WHERE state = 'open' AND kind != 'task' ORDER BY id")]
        numbers = [r['id'] for r in open_now]
        confirmed = envelope is not None and envelope['kind'] == 'confirm-done' and (envelope['ask'] or {}).get('open') == numbers
        if open_now and not confirmed:
            listed = ', '.join(f"{self.label(r)} with the {r['holder']}" for r in open_now)
            self.note_to(role, 'confirm-done', NOTES['confirm-done'].format(open=listed), ask={'open': numbers})
            return [{'what': 'held', 'why': 'work is still open: ' + listed, 'told': True}]
        self._stop('partial' if open_now else 'done', text)
        return [{'what': 'done', 'text': text, 'partial': bool(open_now)}]

    def _stop(self, reason, text=''):
        """The relay ends: 'done' or 'partial' (the orchestrator's PAIR-DONE), 'stuck' (nobody could go on, the
        orchestrator last), 'loop', or 'by you' (the human's End)."""
        if reason in ('stuck', 'loop'):
            open_now = self.rows("SELECT * FROM requests WHERE state = 'open' ORDER BY id")
            pending = '; '.join(f"{self.label(r)} with the {r['holder']}: {' '.join(r['body'].split())[:120]}" for r in open_now)
            self.db.execute('INSERT INTO notes (at, role, kind, text) VALUES (?, ?, ?, ?)',
                            (self.now(), 'relay', 'stopped', (text + ' ' if text else '') + 'Open when it stopped: ' + (pending or 'nothing') + '.'))
        elif text:
            self.db.execute('INSERT INTO notes (at, role, kind, text) VALUES (?, ?, ?, ?)', (self.now(), TOP, 'summary', text))
        self.put('life', 'stopped')
        self.put('end_reason', reason)
        self.put('ended', self.now())
        self.db.execute("UPDATE requests SET state = 'withdrawn', closed = ? WHERE state = 'open'", (self.now(),))
        self.db.execute("UPDATE incidents SET state = 'closed' WHERE state = 'open'")
        self.db.execute("UPDATE messages SET state = 'dropped', changed = ? WHERE state = 'queued'", (self.now(),))
        self.db.execute('DELETE FROM timers')
        self.record('stopped', 'relay', reason)

    def finish(self, by='human', event_id=None):
        """The human's End. It never lets the PC power off."""
        return self.event(event_id, lambda: (self._stop('by you'), 'stopped')[1] if self.get('life') != 'stopped' else 'stopped')

    def power_off_allowed(self):
        """With PC shutdown switched on, the PC may power off after the orchestrator's own PAIR-DONE, or after the
        relay stopped because even the orchestrator could not go on. Never after the human's own End."""
        return self.get('life') == 'stopped' and self.get('end_reason') in ('done', 'partial', 'stuck', 'loop')

    # --- the human -------------------------------------------------------------------------------------------
    def human_typed(self, event_id, role, text):
        """The human typed to an agent. That talk is private; a message that is only PAIR-PAUSE pauses the work."""
        def work():
            if re.fullmatch(r'\s*PAIR[-_ ]PAUSE\b[.:]?\s*(.*)', text.strip(), re.I | re.S) and self.get('life') == 'running':
                reason = re.sub(r'^\s*PAIR[-_ ]PAUSE\b[.:]?\s*', '', text.strip(), flags=re.I).strip() or f"paused from the {role}'s pane"
                self._pause(reason, {})
                return 'paused'
            return 'private'
        return self.event(event_id, work)

    def _human_turn(self, role, text):
        """A turn the human started stays with them. Only parts the agent addressed on purpose leave it, and the top's
        PAIR-DONE, which ends the relay as in a relay turn and as in a pair (its text under the header is the closing
        note; the human asked for the end). Any other relay word here does nothing, and the agent hears so once
        (unsaid(): it vanished silently before)."""
        reply = words.read_reply(text, self.names())
        done = [part for part in reply.parts if part.word == 'DONE']
        if done and role == TOP and not reply.faults and not reply.sends:
            return [{'what': 'private'}] + self._done(role, done[-1].body, None)
        sending = [part for part in reply.parts if part.word in words.SENDING + ('CANCEL', 'ACCEPT')]
        if not sending or reply.faults:
            return [{'what': 'private'}] + self.unsaid(role, reply, reply.faults)
        if any(part.word == 'NOTHING' for part in reply.parts):
            return [{'what': 'private', 'why': 'PAIR-NOTHING came with parts for the team; nothing was sent'}] + self.unsaid(
                role, reply, ['PAIR-NOTHING came with parts for the team'])
        faults, effects = self._decide(role, words.Reply(parts=sending), None, self._context(role, None))
        if faults:
            return [{'what': 'private', 'why': 'its parts for the team were not valid: ' + '; '.join(faults)}] + self.unsaid(
                role, reply, faults)
        return [{'what': 'private'}] + self._apply(role, [e for e in effects if e['do'] in ('send', 'cancel', 'accept', 'confirm-result')],
                                                    self._context(role, None)) + self.unsaid(role, reply, [])

    def unsaid(self, role, reply, faults):
        """One note to an agent whose reply to the human held relay words the relay did not act on: a reply to the
        human passes on only valid addressed parts (and the top's PAIR-DONE). With faults nothing was acted on. A
        PAIR-NOTE or PAIR-NOTHING asks the relay for nothing, and prose the reader took for a word is not one, so
        neither gets a note."""
        found = [part.word for part in reply.parts if part.word not in ('NOTE', 'NOTHING', 'UNKNOWN')]
        left = [word for word in found if faults or word not in words.SENDING + ('CANCEL', 'ACCEPT')]
        if not left:
            return []
        named = ', '.join(dict.fromkeys('PAIR-' + word for word in left))
        why = (' (' + '; '.join(faults) + ')') if faults else ''
        self.note_to(role, 'info', NOTES['unsaid'].format(words=named, why=why), what='your reply to the human')
        return [{'what': 'told', 'why': f'{named} in a reply to the human'}]

    def questions(self, state='open'):
        return self.rows('SELECT * FROM questions WHERE state = ? ORDER BY id', (state,))

    def human_answered(self, event_id, text, question=None):
        """The human's answer goes to the agent that asked, with its question quoted (it may come hours later).
        question: the number of the question the human was shown. Given, the answer goes to that question's asker
        only, even when it expired or was answered meanwhile, and a number that names no question (0 included) reaches
        nobody (NO_QUESTION). Not given (an older menu): the first open question's asker, else the top. A further
        answer to a question already answered reaches the asker as well, but the saved answer stays the first."""
        def work():
            if question is not None and not (type(question) is int and -(1 << 63) <= question < (1 << 63)):
                found = None   # No SQLite integer: no question has it (the lookup would raise OverflowError).
            else:
                found = (self.one('SELECT * FROM questions WHERE id = ?', (question,)) if question is not None else
                         (self.questions() or [None])[0])
            if question is not None and not found:
                self.record('answer to no question', 'human', text)
                return NO_QUESTION
            if not found:
                self.send(TOP, 'human', 'answer', text, what='a message from the human')
                return TOP
            if found['state'] != 'answered':
                self.db.execute("UPDATE questions SET state = 'answered', answer = ?, answered = ? WHERE id = ?",
                                (text, self.now(), found['id']))
            quoted = ' '.join(found['text'].split())
            self.send(found['role'], 'human', 'answer', f'Your question was: "{quoted[:300]}"\n\n{text}',
                      what='answer to your question' + (' (you have decided meanwhile)' if found['state'] == 'expired' else
                                                        ' (another answer)' if found['state'] == 'answered' else ''))
            self.record('answer', 'human', text)
            return found['role']
        return self.event(event_id, work)

    # --- pause and resume ------------------------------------------------------------------------------------
    def pause(self, event_id, reason, busy=None):
        """Nothing new is typed. Each agent that is working or has a job running is asked for its own checkpoint."""
        return self.event(event_id, lambda: self._pause(reason, busy or {}) if self.get('life') == 'running' else 'not running')

    def _pause(self, reason, busy):
        number = (self.get('pauses') or 0) + 1
        self.put('pauses', number)
        asked = [role for role in ROLES if busy.get(role) or self.one('SELECT 1 FROM timers WHERE role = ?', (role,))
                 or self.one("SELECT 1 FROM messages WHERE to_role = ? AND state IN ('typed', 'started')", (role,))]
        for role in asked:
            self.note_to(role, 'checkpoint-ask', NOTES['checkpoint'].format(reason=reason), what='pause')
        self.put('pause', {'number': number, 'reason': reason, 'asked': asked, 'in': [], 'at': self.now()})
        self.put('life', 'paused')
        self.record('paused', 'human', reason)
        return 'paused'

    def _checkpoint(self, role, text):
        pause = self.get('pause') or {}
        self.db.execute('INSERT INTO checkpoints (at, role, pause, text) VALUES (?, ?, ?, ?)', (self.now(), role, pause.get('number'), text))
        pause['in'] = sorted(set(pause.get('in', [])) | {role})
        self.put('pause', pause)
        return [{'what': 'checkpoint', 'text': text, 'missing': [r for r in pause.get('asked', []) if r not in pause['in']]}]

    def resume(self, event_id=None, reopened=False):
        """The pause ends: held mail flows again; every agent with open work is told what it holds and gets its own
        checkpoint back; a lead sees the checkpoints of those below it. reopened: the workspace was closed in between,
        so background jobs are gone."""
        def work():
            if self.get('life') != 'paused' and not (reopened and self.get('life') == 'running'):
                return 'not paused'
            pause = self.get('pause') or {}
            points = {row['role']: row['text'] for row in self.rows('SELECT * FROM checkpoints WHERE pause = ? ORDER BY id', (pause.get('number'),))}
            self.put('life', 'running')
            self.db.execute("UPDATE messages SET state = 'dropped', changed = ? WHERE kind = 'checkpoint-ask' AND state = 'queued'", (self.now(),))
            if reopened:
                self.db.execute('DELETE FROM timers')
            told = []
            for role in ROLES:
                # Only what it has seen: a request still waiting in its queue arrives by itself.
                held = [r for r in self.held(role) if (self.message(r['id']) or {}).get('state') != 'queued']
                below = [f"{other} ({self.name(other)}): {points[other]}" for other in ROLES if LEAD_OF.get(other) == role and other in points]
                if not held and role not in points and not below:
                    continue
                items = ', '.join(f"{self.label(r)} from the {r['issuer']}" for r in held) or 'nothing'
                extra = (' Your checkpoint: ' + points[role]) if role in points else ''
                extra += ''.join(' Checkpoint of the ' + line for line in below)
                missing = [other for other in pause.get('asked', []) if LEAD_OF.get(other) == role and other not in points]
                extra += ''.join(f' The {other} gave no checkpoint.' for other in missing)
                lost = (' The workspace was closed in between: background jobs and shells you had started are gone; check '
                        'what was lost.') if reopened else ''
                text = NOTES['resume'].format(lost=lost, items=items, checkpoint=extra)
                if not held and not below and not missing:
                    continue  # It holds nothing: there is nothing for it to carry on with.
                if self.one("SELECT 1 FROM messages WHERE to_role = ? AND state = 'queued' AND kind != 'checkpoint-ask'", (role,)):
                    # Mail is already on its way to it: the pause's end rides on that message. A message of its own
                    # would be one more turn, and a small model answers every message (live run p1, 2026-12-10: the
                    # auditor sent "step 2" three times, once for each thing that arrived after Resume).
                    self.put('preface:' + role, text)
                else:
                    self.note_to(role, 'resume', text, request=held[0]['id'] if held else None)
                told.append(role)
            self.put('pause', None)
            self.db.execute("UPDATE incidents SET acted = ? WHERE state = 'open'", (self.now(),))
            self.record('resumed', 'human', '')
            return 'resumed: told ' + (', '.join(told) or 'nobody')
        return self.event(event_id, work)

    # --- what the runtime reports ----------------------------------------------------------------------------
    def delivery_unsure(self, message_id, event_id=None):
        """A message that started no turn is never typed again: the receiver's lead decides (for the orchestrator, the
        human)."""
        def work():
            message = self.message(message_id)
            if not message or message['state'] in ('done', 'dropped', 'held'):
                return 'nothing to do'
            self.mark(message_id, 'held')
            role = message['to_role']
            if role == TOP:
                return 'needs the human'
            # Named, never quoted: a delivery whose receipt is uncertain is no confirmed part for the lead, and even a
            # relay notice can carry words for someone else (the away notice repeats a question for the human).
            lead = LEAD_OF[role]
            said = NOTES['undelivered-from'].format(id=message_id, sender=message['sender'])
            self.note_to(lead, 'lead', NOTES['undelivered'].format(role=role, name=self.name(role), message=said),
                         what=f'about the {role}', request=message['request'])
            return 'told the ' + LEAD_OF[role]
        return self.event(event_id, work)

    def turn_failed(self, event_id, role, what='ended'):
        """A turn that ended without a reply (a crash, a stall twice over, a cleared conversation)."""
        def work():
            self.db.execute("UPDATE messages SET state = 'done', changed = ? WHERE to_role = ? AND state IN ('typed', 'started')",
                            (self.now(), role))
            held = self.held(role)
            if not held:
                return 'nothing owed'
            if role == TOP:
                return 'needs the human'
            items = ', '.join(self.label(r) for r in held)
            self.note_to(LEAD_OF[role], 'lead', NOTES['failed'].format(role=role, name=self.name(role), what=what, items=items),
                         what=f'about the {role}', request=held[0]['id'])
            return 'told the ' + LEAD_OF[role]
        return self.event(event_id, work)

    # --- time passes -----------------------------------------------------------------------------------------
    def covered(self, request, busy):
        """Whether something will move this request by itself: its holder is at work or has mail coming, waits on its
        own job, has asked someone else for part of it, or waits for the human."""
        holder = request['holder']
        if busy.get(holder):
            return True
        if self.one("SELECT 1 FROM messages WHERE (to_role = ? AND state IN ('queued', 'typed', 'started')) "
                    "OR (sender = ? AND state IN ('queued', 'typed'))", (holder, holder)):
            return True  # Mail on its way to it, its turn running, or its own mail not yet started.
        if self.one('SELECT 1 FROM timers WHERE role = ? AND request = ?', (holder, request['id'])):
            return True  # A timer on this request; one on another request never hides this one (Codex).
        if self.one('SELECT 1 FROM timers WHERE role = ? AND request = 0', (holder,)) and len(self.held(holder)) == 1:
            return True
        if self.issued(holder, parent=request['id']):
            return True
        if self.one("SELECT 1 FROM questions WHERE role = ? AND blocking = 1 AND state = 'open'", (holder,)):
            return True
        return False

    @staticmethod
    def levels(holder):
        """Who is asked, step by step: the agent twice, then each lead above it once."""
        chain, role = [holder, holder], holder
        while role in LEAD_OF:
            role = LEAD_OF[role]
            chain.append(role)
        return chain

    def tick(self, busy=None, shutdown_on=False):
        """Time passes. busy: {role: True} for agents whose turn is running. Returns the strip's outcomes: timers that
        fell due, check-ins, leads told, and the stop when even the orchestrator could not go on."""
        busy = busy or {}
        if self.get('life') != 'running':
            return []
        with self.tx():
            return self._tick(busy, shutdown_on)

    def _tick(self, busy, shutdown_on):
        now, outcomes = self.now(), []
        since = self.get('shutdown_since')
        if bool(shutdown_on) != (since is not None):
            since = now if shutdown_on else None
            self.put('shutdown_since', since)
        due = {}
        for timer in self.rows('SELECT * FROM timers WHERE due <= ? ORDER BY due', (now,)):
            if not busy.get(timer['role']):
                due.setdefault(timer['role'], []).append(timer['request'])
        for role, numbers in due.items():
            self.db.execute('DELETE FROM timers WHERE role = ? AND due <= ?', (role, now))
            requests = [n for n in numbers if n]
            ask = {'requests': requests, 'own': True} if requests and 0 in numbers else {'requests': requests} if requests else None
            self.note_to(role, 'wake', NOTES['wake'], what='your PAIR-WAIT is over',
                         request=requests[0] if len(requests) == 1 else None, ask=ask)
            outcomes.append({'what': 'wake', 'role': role, 'requests': requests})
        for question in self.rows("SELECT * FROM questions WHERE blocking = 1 AND state = 'open'"):
            if shutdown_on and now - max(question['at'], since or now) >= AWAY_AFTER:
                self.db.execute("UPDATE questions SET state = 'expired' WHERE id = ?", (question['id'],))
                self.note_to(question['role'], 'away', NOTES['away'].format(minutes=int((now - question['at']) // 60),
                             question=' '.join(question['text'].split())[:300]), what='the human is away')
                outcomes.append({'what': 'away', 'role': question['role']})
        handled = set()
        for request in self.rows("SELECT * FROM requests WHERE state = 'open' ORDER BY id"):
            holder = request['holder']
            incident = self.one("SELECT * FROM incidents WHERE request = ? AND state = 'open'", (request['id'],))
            if self.covered(request, busy):
                if incident:
                    self.db.execute('UPDATE incidents SET acted = ? WHERE id = ?', (now, incident['id']))
                continue
            if holder in handled:
                continue  # One check-in per agent at a time: its oldest stalled request first.
            handled.add(holder)
            if not incident:
                self.db.execute("INSERT INTO incidents (request, holder, stage, since, acted, state) VALUES (?, ?, 0, ?, ?, 'open')",
                                (request['id'], holder, now, now))
                continue
            if now - incident['acted'] < STEP:
                continue
            outcome = self._climb(request, incident)
            outcomes.append(outcome)
            if outcome['what'] == 'stopped':
                break
        return outcomes

    def _ways(self, role):
        if role in LEAVES:
            return (f'If it is finished, answer under PAIR-REPLY with its number. If you need an answer, PAIR-REQUEST {LEAD_OF[role]}. '
                    'If a job of your own is still running, PAIR-WAIT with its number and the time the job needs.')
        return ('Answer it (PAIR-REPLY' + (', or PAIR-RESULT for a finished plan' if role == 'auditor' else '') + '), ask for what '
                'you need (PAIR-REQUEST), or PAIR-WAIT with the time a job of your own needs.' + (
                    ' If the whole job is finished, PAIR-DONE.' if role == TOP else ''))

    def _climb(self, request, incident):
        """One more step of the ladder for a request nobody is moving."""
        holder, stage, now = request['holder'], incident['stage'], self.now()
        chain = self.levels(holder)
        minutes = int((now - incident['since']) // 60)
        item = self.label(request)
        if stage >= len(chain):
            # Even the last one asked did not move it. The orchestrator is the final backup.
            text = f"The relay stopped: nobody could move {item} after {minutes} minutes; the orchestrator was the last asked."
            self._stop('stuck', text)
            return {'what': 'stopped', 'why': text}
        target = chain[stage]
        self.db.execute('UPDATE incidents SET stage = ?, acted = ? WHERE id = ?', (stage + 1, now, incident['id']))
        if target == holder:
            also = [self.label(r) for r in self.held(holder) if r['id'] != request['id']]
            text = NOTES['probe' if stage == 0 else 'probe2'].format(item=item, minutes=minutes, ways=self._ways(holder))
            if also:
                text += ' You also hold: ' + ', '.join(also) + '.'
            self.note_to(holder, 'probe', text, what=f'check-in on {item}', request=request['id'])
            return {'what': 'check-in', 'role': holder, 'number': request['id'], 'minutes': minutes, 'stage': stage + 1}
        probes = self.rows("SELECT * FROM messages WHERE kind = 'probe' AND request = ? AND to_role = ? ORDER BY id", (request['id'], holder))
        seen = [p for p in probes if p['state'] == 'done']
        unseen = [p for p in probes if p['state'] in ('held', 'queued', 'typed')]
        how = ('Two check-ins were answered without progress.' if len(seen) >= 2 else
               'The check-ins could not be shown to it (its pane may be busy or waiting on a question).' if unseen and not seen else
               f'{len(seen)} of {len(probes)} check-ins were answered, without progress.')
        # At most one excerpt, and only of a part the holder addressed to this same lead about this same item that
        # reached it (its turn started): never the holder's whole reply, a held draft, a private turn or a part for
        # another agent (round 2, D4; the holder's latest reply was quoted whole before, audit finding 2).
        part = self.one("SELECT id, body FROM messages WHERE sender = ? AND to_role = ? AND request = ? AND kind IN "
                        "('reply', 'fyi', 'result') AND state IN ('started', 'done') ORDER BY id DESC LIMIT 1",
                        (holder, target, request['id']))
        last = NOTES['lead-last'].format(item=item, id=part['id'], excerpt=' '.join(part['body'].split())[:200]) if part else ''
        up = ('ask the human with PAIR-ASK, or end with PAIR-DONE and say what is open' if target == TOP else
              f'raise it with PAIR-REQUEST {LEAD_OF[target]}')
        self.note_to(target, 'lead', NOTES['lead'].format(role=holder, name=self.name(holder), item=item, minutes=minutes, probes=how,
                     last=last, number='#%d' % request['id'], up=up),
                     what=f'about the {holder}', request=request['id'])
        return {'what': 'lead told', 'role': holder, 'lead': target, 'number': request['id'], 'minutes': minutes, 'stage': stage + 1}

    # --- views -----------------------------------------------------------------------------------------------
    def notes(self):
        return self.rows('SELECT * FROM notes ORDER BY id')

    def status_view(self):
        """What the strip, the menu and `agent-pair status` show."""
        life, reason = self.get('life'), self.get('end_reason')
        questions = self.questions()
        blocking = [q for q in questions if q['blocking']]
        if life == 'stopped':
            mode, why = 'stopped', {'stuck': 'needs you', 'loop': 'needs you'}.get(reason, reason or 'done')
        elif life == 'paused':
            mode, why = 'paused', 'by you'
        elif blocking:
            mode, why = 'waiting', 'needs you'
        else:
            mode, why = 'running', ''
        first = (blocking or questions or [None])[0]
        ready = self.get('ready') or []
        holds = {role: [self.label(r) for r in self.held(role)] for role in ROLES}
        timers = {row['role']: row['due'] for row in self.rows('SELECT role, MIN(due) AS due FROM timers GROUP BY role')}
        view = {'shape': 'four', 'version': SCHEMA_VERSION, 'order': list(ROLES), 'mode': mode, 'reason': why, 'life': life,
                'question': ({'text': first['text'], 'asked': first['at'], 'by': first['role'], 'id': first['id'],
                              'blocking': bool(first['blocking'])} if first else None),
                'questions': [{'text': q['text'], 'asked': q['at'], 'by': q['role'], 'id': q['id'], 'blocking': bool(q['blocking'])}
                              for q in questions],
                'notes': self.one('SELECT COUNT(*) AS n FROM notes')['n'], 'holds': holds, 'waits': timers, 'ready': ready,
                'paused': self.get('pause'), 'end_reason': reason,
                'open': [{'number': r['id'], 'kind': r['kind'], 'from': r['issuer'], 'holder': r['holder']} for r in
                         self.rows("SELECT * FROM requests WHERE state = 'open' ORDER BY id")],
                'accepted': [{'number': r['id'], 'by': r['accepted_by'], 'evidence': r['evidence'], 'holder': r['holder']} for r in
                             self.rows("SELECT * FROM requests WHERE state = 'accepted' ORDER BY id")]}
        view.update({role + '_ready': role in ready for role in ROLES})
        return view
