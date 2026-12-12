"""The four-agent relay, version 2: its decision core (FourPolicy, one SQLite journal per relay) and its words, notes
and readers, unchanged. A relay started under version 2 keeps these rules."""
from __future__ import annotations

import contextlib
import json
from pathlib import Path
import re
import sqlite3

from .. import system
from ..system import Late
from .four_common import FOUR_LEGACY_ROLES, FOUR_ROLES, FOUR_TITLES, FOUR_UP
from .grammar import DRESS, FENCE, NOTE_LINE, SIGN_OFF, SIGN_OFF_CHARS
from .settings import LEAD

time = Late(system, 'time')


# === The four-agent relay: its decision core (FourPolicy, one SQLite journal) =================================
# Was four_policy.py (and before that agent-chain's chain_state.py); merged into agent-pair on 2026-12-09 so that
# one program runs both shapes. Its own names start with FOUR_ / four_ (agent-pair's ROLES, find_control, body_of
# ... keep their pair meanings); DRESS, FENCE, NOTE_LINE, SIGN_OFF and LEAD are the pair's, character for character.
# FourRoute (after this section) puts it behind the runtime's policy interface. What the core says of itself:
#
# The relay's four-agent routing policy: four visible agents on one job, one journal, one owner of the next turn.
#
# History: this was chain_state.py, the decision core of agent-chain (built 2026-12-09). The same night the chain and
# the pair relay became ONE relay program with two routing policies; this module is the four-agent policy. It has no tmux and no terminal: the relay runtime tells it
# what happened (an agent's turn ended, the human typed, a control was clicked, time passed) and delivers what it queues.
# Everything it decides is kept in one SQLite journal (journal.db in the relay folder), so after a crash the next
# process knows who owes what.
#
# Fixed on 2026-12-09 after a review by Codex, which reproduced each bug:
# - Turn ownership. Only the role that owes the reply to the delivered message moves the route. A repeated or late
#   reply is kept in the log and moves nothing; a bare PAIR-WAIT from a role that does not own the turn changes nothing
#   (before, it took the turn away from the agent at work).
# - One transaction per event. The event id, the acceptance of the answered message, the state change and the next
#   message(s) commit together or not at all (before, the event was "seen" and the message "accepted" first, so a crash
#   in between lost the reply).
# - Resume after a pause checkpoint always leaves someone owing work (before, nobody did and the chain stood still).
# - The 30-minute STUCK rule reads the PC-wide shutdown switch the runtime passes in (it read a flag nothing set).
# - Manual End is told apart from the agents' PAIR-DONE: only PAIR-DONE may power the PC off.
# - The lead's internal key is 'orchestrator' like everywhere else; an older journal that says 'top' is read as
#   'orchestrator'.
#
# Roles (any model in any role, chosen per pane by the human):
#   orchestrator  owns the whole job; talks to the researcher, hands plans to the auditor, audits results
#   researcher    researches, debates and audits with the orchestrator
#   auditor       turns a plan into small steps for the coder and checks each one
#   coder         does the steps
# Phases: research (orchestrator <-> researcher) -> execution (auditor <-> coder) -> [decision: the orchestrator answers
# the auditor's blocker] -> audit (orchestrator <-> researcher) -> execution with plan v2 ... -> done.
#
# What the runtime calls (every call that changes something is one transaction; pass the event's id where there is
# one, and the same event given twice is applied once and answers 'duplicate event'):
#   FourPolicy(path, members=None, now=time.time, readonly=False)
#   setup(briefs, task=None, event_id=None)        the setup briefs; the task starts once all four replied READY
#   start(task, event_id=None)                     give the task (now, or when all four are ready)
#   next_message(role) -> {id, sender, kind, text} or None;  mark(id, 'attempted'|'started'|'held'|'ready')
#   reply(event_id, role, answering, text, mixed=False)
#                                                  a turn the relay's message started ended; `answering` is the id of
#                                                  that message, or None for the agent's own turn (a notice that its
#                                                  background job finished) while it waits on its own work;
#                                                  mixed=True when the human typed into that turn meanwhile
#   in_flight(role)                                the delivered message a role is answering (after a restart)
#   human_typed(event_id, role, text), human_turn_ended(event_id, role, text)
#   pause(event_id, reason, role=None), resume(event_id=None), human_answered(event_id, text)
#   finish(body='', by='human'|'agents', event_id=None);  power_off_allowed()
#   turn_failed(event_id, role, what), delivery_unsure(message_id, event_id=None)
#   tick(now_shutdown_on=bool)                     time passes; the PC-wide shutdown switch comes from the runtime
#   status_view()                                  the status.json keys of the shared contract


FOUR_SCHEMA_VERSION = 2
FOUR_DUPLICATE = 'duplicate event'
# Where a test can make the journal fail, in the order an event reaches them (see FourPolicy.crash_at).
FOUR_CRASH_POINTS = ('event seen', 'reply accepted', 'state changed', 'message queued', 'before commit')

FOUR_WORDS = ('DONE', 'ASK', 'STUCK', 'WAIT', 'HANDOFF', 'BLOCKED', 'CONSULT', 'PAUSE')
FOUR_CONTROL_LINE = re.compile(r'PAIR[-_ ](' + '|'.join(FOUR_WORDS) + r')(?![\w-])(.*)', re.I)
# Overnight: a stuck orchestrator gets 30 minutes for the human, then decides alone. The 30
# minutes count from when the shutdown was switched on if that came later (they were at the PC to switch it).
FOUR_AWAY_AFTER = 30 * 60
# Cost guard: after this many auditor -> coder messages on one plan (and every this many after), the orchestrator
# reviews once. Codex suggested "4 wakes on one step without new evidence"; that needs the relay to know when a step is
# accepted, which small models do not mark reliably, so the simple count is used.
FOUR_REVIEW_AFTER = 20
FOUR_RELAY_HEADER = re.compile(r'\s*\[(?:relay|top|orchestrator|researcher|auditor|coder)\b[^\]\n]*\]')

FOUR_AWAY_NOTE = ('The human has not answered for {minutes} minutes and is most likely away (it is night, or they are busy). '
             'Decide yourself: make the most sensible assumption, say it in a PAIR-NOTE: line so they can change it '
             'later, and carry on. If you truly cannot go on, write what is finished, what failed and how to resume, '
             'and end with PAIR-DONE so the PC can switch off.')
FOUR_REVIEW_NOTE = ('The auditor and the coder have exchanged {count} messages on plan v{version} without the auditor '
               'moving on. Here is the last exchange. Decide: reply with guidance for the auditor (it goes to the '
               'auditor), or a new plan ending with PAIR-HANDOFF.\n\n{last}')
# Live test 2026-12-09 (four Claude Haiku 5.5, low effort): the orchestrator wrote its question for the researcher, a
# line "PAIR-CONSULT" in the middle, and ended with "PAIR-WAIT 20m" to wait for the answer. The relay read only the
# last line, sent nothing, and the chain stood still for 25 minutes. A lead never needs to wait for another agent (the
# relay brings the reply), so a wait under a real message that names its partner delivers that message; any other
# wait is a real wait and gets a check-in when its time is up.
# Live run 3 the same day (a Codex GPT-5.6-Luna researcher): a full answer for the orchestrator, then a bare
# "PAIR-WAIT", naming nobody. So the partner's name is not needed: only a wait that says the agent's own work still
# runs is a real wait.
FOUR_CHECK_IN_DEFAULT, FOUR_CHECK_IN_MAX = 15 * 60, 45 * 60
FOUR_OWN_WORK_RUNS = re.compile(r'\b(?:running|started|starting|launched|in progress|still going|in the background|'
                           r'training|downloading|building|compiling|installing|will (?:report|check|come) back|'
                           r'when it (?:finishes|ends|is done)|once it (?:finishes|ends|is done))\b', re.I)
FOUR_CHECK_IN_NOTE = ('Check-in: you ended your last reply with PAIR-WAIT. If your own command or job is still running, '
                 'check it is progressing and end with PAIR-WAIT again. Otherwise carry on with your part. Another '
                 'agent only gets your message when you reply without PAIR-WAIT; you never need to wait for one. '
                 'Your next reply goes to the {partner}.')
FOUR_PAUSED_CHECK_IN_NOTE = ('Check-in: you ended your last reply with PAIR-WAIT while the human has paused the work. If '
                        'your own command or job still runs, check it is progressing and end with PAIR-WAIT again. '
                        'Once it has ended, write your checkpoint: what is done, what is running or stopped, and how '
                        'to resume. Start nothing new. Your checkpoint goes to {goes}.')
# Live run 6 (four Codex GPT-5.6-Luna, low): the task came without a header, which the brief calls the human's own
# message, and the orchestrator answered only PAIR-WAIT, twice; later it sent PAIR-HANDOFF alone, twice, as if the
# auditor had already seen the plan.
FOUR_TASK_NOTE = ('(Relay: this is the job for the relay. Start by working it out with the researcher: your reply goes to '
             'the researcher, who has not seen this task, so include what it needs.)')
FOUR_EMPTY_HANDOFF_NOTE = ('PAIR-HANDOFF needs the plan above it, in the same message. The auditor has seen nothing you '
                      'wrote to the researcher, so write the whole plan out in full, then PAIR-HANDOFF alone on the '
                      'last line.')
FOUR_PAUSE_NOTE = ('The human asked to pause the work: "{reason}". Finish only what is already running, then write a '
              'short checkpoint: what is done, what is running or stopped, and how to resume. Start nothing new.')
# Codex's review, 2026-12-09: after a checkpoint reached the orchestrator and the human pressed Resume, nobody owed
# work and nothing was ready, so the chain stood still. Resume now tells the agent that was at work to carry on.
# Live run 2026-12-10 01:23 (four Codex GPT-5.6-Luna, low): the orchestrator answered the task with a bare PAIR-WAIT
# and again at each 15-minute check-in; 45 minutes passed before it wrote to the researcher. A wait with nothing above
# it names no job of its own, so the relay answers it at once (once; a second bare wait gets the normal check-in).
FOUR_BARE_WAIT_NOTE = ('You ended with PAIR-WAIT and nothing above it. PAIR-WAIT is only for a command or job of yours '
                       'that is running now, said above it. Nothing moves until you write: reply now with your message; '
                       'it goes to the {partner}{extra}.')
FOUR_NEGATION = re.compile(r"\b(?:no|not|nothing|none|never|without|neither|nor|isn't|wasn't|aren't|weren't|hasn't|haven't|n't)\b", re.I)


def four_own_work_runs(text):
    """True when the text says the agent's own job still runs. A negated mention ("No process is running and no
    further work was started") is not one: live run 2026-12-10 02:27, a Codex auditor's pause checkpoint said exactly
    that above PAIR-WAIT, was held as "waits for its own job", and the paused relay never got its last checkpoint."""
    for match in FOUR_OWN_WORK_RUNS.finditer(text or ''):
        # The whole sentence before the word counts (live run 02:49: "no test file creation, full unittest run, or
        # final file audit was started" put the "no" 60+ characters before "started").
        sentence = re.split(r'[.!?\n;]', text[:match.start()])[-1]
        if not FOUR_NEGATION.search(sentence):
            return True
    return False


# Live run 2026-12-10 02:46 (Codex Luna orchestrator): its reply to the task was only "PAIR-CONSULT", and the relay
# passed an empty message to the researcher ("Ready for the research brief."). An empty message is never passed on.
FOUR_EMPTY_NOTE = ('Your reply had no message, only a control word, so nothing was passed on. Write the message itself '
                   'above the control word; it goes to the {partner}{extra}.')
FOUR_RESUME_NOTE = ('The human lifted the pause: the relay runs again. Carry on from your checkpoint (above in this '
                    'conversation): finish what was left and go on with your part{lead}. Your next reply goes to the '
                    '{partner}.')
# From agent-chain: the human typed into a turn the relay started, so its reply mixes both.
FOUR_HELD_NOTE = ('Your last reply came from a turn that also carried a message the human typed meanwhile, so the relay '
             'kept it from the relay. Send the part meant for the relay again, on its own, without the words for the '
             'human.')
# From agent-chain: never re-send blindly (a step may have half run); the orchestrator decides.
FOUR_FAILED_NOTE = ("The {title}'s ({label}) turn {what} without a reply. The human has been told. Reply with what the "
               "relay should do next")
FOUR_UNSURE_NOTE = ("A message to the {title} ({label}) has not started a turn after 90 seconds; its pane may be waiting on "
               "something. The relay will not type it again and the human has been told. Reply with what the relay "
               "should do next")


def four_role_of(value):
    """A role as this module names it ('top' from an older journal is the orchestrator)."""
    return FOUR_LEGACY_ROLES.get(value, value)


def four_control_line(line):
    core = DRESS.sub('', line.strip(), count=1).strip('*`_~[]() \t')
    match = FOUR_CONTROL_LINE.fullmatch(core)
    if not match:
        return None
    kind, rest = match[1].lower(), match[2].strip().strip('*`_~[]()').strip()
    if kind == 'wait' or not re.search(r'[^\W_]', rest):
        return kind, rest if kind == 'wait' else ''
    reason = re.match(r'[:—–-]\s*(.*)', rest)
    if not reason and '?' in rest and match[2][:1].isspace():
        return kind, rest  # The question on the same line: "PAIR-BLOCKED Which file?"
    return (kind, reason[1].strip()) if reason else None


def four_find_control(text):
    """(line index, word, rest) of the control word ending a message, or None (a word only mentioned in a sentence,
    or quoted with text after it, does not count)."""
    lines, after, chars = text.rstrip().splitlines(), 0, 0
    for index in range(len(lines) - 1, -1, -1):
        line = lines[index]
        if not line.strip() or FENCE.fullmatch(line):
            continue
        if line.lstrip().startswith('>'):
            return None  # A quoted control word (a plan that quotes the protocol) has no authority.
        found = four_control_line(line)
        if found:
            return (index, *found)
        after, chars = after + 1, chars + len(line.strip())
        if after > SIGN_OFF or chars > SIGN_OFF_CHARS:
            return None
    return None


def four_body_of(text):
    found = four_find_control(text)
    if not found:
        return text.strip()
    lines, index, kind, rest = text.rstrip().splitlines(), *found
    before, after = lines[:index], lines[index + 1:]
    kept = [rest] if rest and kind != 'wait' else []
    body = '\n'.join(before + kept + [line for line in after if not FENCE.fullmatch(line)])
    return re.sub(r'\n\s*\n(\s*\n)+', '\n\n', body).strip()


def four_take_word_lines(text, word):
    """Remove the lines that hold only this control word, anywhere in the message; True if there were any."""
    kept, found = [], False
    for line in text.splitlines():
        hit = None if line.lstrip().startswith('>') else four_control_line(line)
        if hit and hit[0] == word and not hit[1]:
            found = True
            continue
        kept.append(line)
    return '\n'.join(kept).strip(), found


def four_take_leading_control(text):
    """A control word alone on the FIRST line (live run 5, 2026-12-09: a Codex GPT-5.6-Luna orchestrator opened its
    plan with "PAIR-HANDOFF", once only there and once at both ends; the auditor, handed a plan starting with the
    word, answered only "PAIR-WAIT"). Returns the text without that line and (word, rest), or None."""
    lines = text.splitlines()
    for index, line in enumerate(lines):
        if not line.strip() or FENCE.fullmatch(line):
            continue
        hit = None if line.lstrip().startswith('>') else four_control_line(line)
        if hit and (not hit[1] or hit[0] == 'wait'):
            return '\n'.join(lines[:index] + lines[index + 1:]).strip(), hit
        return text, None
    return text, None


def four_substantive(text):
    """A real message, not just "Waiting." or "Standing by for the reply." (8 words or more)."""
    return len(re.findall(r'[^\W_]+', text or '')) >= 8


def four_seconds_in(text):
    """'20m', '1h', '90 s', '20 minutes' -> seconds, or None."""
    units = {'s': 1, 'm': 60, 'h': 3600}
    total = sum(float(n) * units[u.lower()] for n, u in re.findall(r'(\d+(?:\.\d+)?)\s*([smhSMH])', text or ''))
    return total or None


def four_split_notes(text):
    kept, notes = [], []
    for line in text.splitlines():
        found = NOTE_LINE.fullmatch(line)
        (notes if found else kept).append(found[1].strip() if found else line)
    return '\n'.join(kept).strip(), [n for n in notes if n]


def four_strip_copied_header(text):
    """An agent that copies the header it received does not make the relay think someone else spoke."""
    return FOUR_RELAY_HEADER.sub('', text, count=1).strip() if FOUR_RELAY_HEADER.match(text) else text.strip()


FOUR_SCHEMA = '''
    CREATE TABLE IF NOT EXISTS state (key TEXT PRIMARY KEY, value TEXT);
    CREATE TABLE IF NOT EXISTS outbox (id INTEGER PRIMARY KEY, to_role TEXT, sender TEXT, kind TEXT, text TEXT,
        status TEXT, created REAL, changed REAL, version INTEGER, takes_turn INTEGER, answered_by TEXT);
    CREATE TABLE IF NOT EXISTS inbox (event_id TEXT PRIMARY KEY, seen REAL);
    CREATE TABLE IF NOT EXISTS log (id INTEGER PRIMARY KEY, at REAL, kind TEXT, role TEXT, text TEXT);'''
FOUR_MESSAGE_FIELDS = ('id', 'to', 'sender', 'kind', 'text', 'status', 'version', 'takes_turn')


class FourPolicy:
    """The four-agent relay's state and decisions, kept in one SQLite journal (':memory:' in unit tests).

    Ownership: `owes` is the role that owes the next reply and `owed` the id of the message that handed
    it the turn. A reply moves the route only when it comes from that role, answers that message or a later one to
    it, from the current plan version, and that message has not been answered before."""

    def __init__(self, path, members=None, now=time.time, readonly=False):
        self.now = now
        self.crash_at = None  # Tests only: called with each FOUR_CRASH_POINTS name as an event reaches it; may raise.
        self.depth = 0
        if readonly:
            # For hooks and the menu: reads only, so a journal an older agent-chain still runs is never rewritten.
            self.db = sqlite3.connect(Path(path).resolve().as_uri() + '?mode=ro', uri=True, isolation_level=None)
            return
        self.db = sqlite3.connect(str(path), isolation_level=None, timeout=10)
        self.db.executescript(FOUR_SCHEMA)
        self.upgrade()
        if members is not None and self.get('members') is None:
            members = {four_role_of(role): label for role, label in members.items()}
            assert set(members) == set(FOUR_ROLES), 'a four-agent relay needs exactly the four roles'
            with self.tx():
                self.put('members', members)        # role -> agent label, e.g. {'orchestrator': 'Agent 4', ...}
                self.put('phase', 'setup')
                self.put('version', 0)
                self.put('exchanges', 0)
                self.put('owes', None)               # the role that owes the next reply, or None
                self.put('owed', None)               # the message that handed it the turn
                self.put('paused', None)             # {'reason', 'by', 'at', 'checkpoint_from', 'owner'} while paused
                self.put('stuck_since', None)

    # --- journal -------------------------------------------------------------------------------------------
    @contextlib.contextmanager
    def tx(self):
        """One transaction; nested uses join the outer one, so an event's work commits or rolls back as a whole."""
        if self.depth:
            self.depth += 1
            try:
                yield
            finally:
                self.depth -= 1
            return
        self.db.execute('BEGIN IMMEDIATE')
        self.depth = 1
        try:
            yield
            self.at('before commit')
            self.db.execute('COMMIT')
        except BaseException:
            self.db.execute('ROLLBACK')
            raise
        finally:
            self.depth = 0

    def at(self, point):
        if self.crash_at:
            self.crash_at(point)

    def event(self, event_id, work):
        """Apply one event: its id, everything it changes and the messages it queues commit together. The same id
        a second time (a hook fired twice, a watcher replaying a turn) changes nothing."""
        with self.tx():
            if event_id is not None:
                try:
                    self.db.execute('INSERT INTO inbox VALUES (?, ?)', (str(event_id), self.now()))
                except sqlite3.IntegrityError:
                    return FOUR_DUPLICATE
                self.at('event seen')
            return work()

    def upgrade(self):
        """Bring an older journal up to date once, in one transaction: new outbox columns, the lead 'top' renamed
        'orchestrator', the owed message worked out, and the unused 'shutdown' flag dropped. Never open a
        journal for writing while an old agent-chain process still runs on it; use readonly=True to look."""
        if self.raw('schema') == FOUR_SCHEMA_VERSION:
            return
        with self.tx():
            columns = {row[1] for row in self.db.execute('PRAGMA table_info(outbox)')}
            for name, kind in (('version', 'INTEGER'), ('takes_turn', 'INTEGER'), ('answered_by', 'TEXT')):
                if name not in columns:
                    self.db.execute(f'ALTER TABLE outbox ADD COLUMN {name} {kind}')
            for old, new in FOUR_LEGACY_ROLES.items():
                self.db.execute('UPDATE outbox SET to_role = ? WHERE to_role = ?', (new, old))
                self.db.execute('UPDATE outbox SET sender = ? WHERE sender = ?', (new, old))
                self.db.execute('UPDATE log SET role = ? WHERE role = ?', (new, old))
            for key in ('members', 'owes', 'paused', 'waits', 'ready'):
                if self.raw(key) is not None:
                    self.put(key, self.get(key))
            if self.raw('members') is not None and self.raw('owed') is None and self.get('owes'):
                row = self.db.execute('SELECT MAX(id) FROM outbox WHERE to_role = ?', (self.get('owes'),)).fetchone()
                self.put('owed', row[0])
            self.db.execute("DELETE FROM state WHERE key = 'shutdown'")
            self.put('schema', FOUR_SCHEMA_VERSION)

    def raw(self, key):
        row = self.db.execute('SELECT value FROM state WHERE key = ?', (key,)).fetchone()
        return json.loads(row[0]) if row else None

    def get(self, key, default=None):
        row = self.db.execute('SELECT value FROM state WHERE key = ?', (key,)).fetchone()
        if not row:
            return default
        value = json.loads(row[0])
        # An older journal says 'top' for the lead; it is read as 'orchestrator'.
        if key == 'owes':
            return four_role_of(value)
        if key in ('members', 'waits') and isinstance(value, dict):
            return {four_role_of(role): item for role, item in value.items()}
        if key == 'ready' and isinstance(value, list):
            return [four_role_of(role) for role in value]
        if key == 'paused' and isinstance(value, dict):
            return {k: four_role_of(v) if k in ('by', 'checkpoint_from', 'owner') else v for k, v in value.items()}
        return value

    def put(self, key, value):
        self.db.execute('INSERT OR REPLACE INTO state VALUES (?, ?)', (key, json.dumps(value)))
        self.at('state changed')

    def record(self, kind, role, text):
        self.db.execute('INSERT INTO log (at, kind, role, text) VALUES (?, ?, ?, ?)', (self.now(), kind, role, text))

    def send(self, to_role, sender, kind, text, takes_turn=True):
        """Queue a message as ready (the runtime delivers it: ready -> attempted -> started; the reply accepts it).
        A message that takes the turn makes its receiver the one that owes the next reply. Only this module sends:
        the runtime asks through the methods below, so ownership and the transaction stay in one place."""
        cursor = self.db.execute(
            "INSERT INTO outbox (to_role, sender, kind, text, status, created, changed, version, takes_turn) "
            "VALUES (?, ?, ?, ?, 'ready', ?, ?, ?, ?)",
            (to_role, sender, kind, text, self.now(), self.now(), self.get('version'), int(takes_turn)))
        if takes_turn:
            self.put('owes', to_role)
            self.put('owed', cursor.lastrowid)
        self.at('message queued')
        return cursor.lastrowid

    def header(self, sender, to_role, extra=''):
        if sender == 'relay':
            return f'[relay → {FOUR_TITLES[to_role]}{" · " + extra if extra else ""}]'
        label = self.get('members')[sender]
        return f'[{FOUR_TITLES[sender]} · {label} → {FOUR_TITLES[to_role]}{" · " + extra if extra else ""}]'

    def message(self, message_id):
        row = self.db.execute('SELECT id, to_role, sender, kind, text, status, version, takes_turn FROM outbox '
                              'WHERE id = ?', (message_id,)).fetchone()
        return self.as_message(row) if row else None

    @staticmethod
    def as_message(row):
        message = dict(zip(FOUR_MESSAGE_FIELDS, row))
        message['to'], message['sender'] = four_role_of(message['to']), four_role_of(message['sender'])
        return message

    # --- what the runtime asks -----------------------------------------------------------------------------
    def next_message(self, role):
        """The oldest message ready for this agent. Nothing after the end; while paused only the pause's own
        messages (pause notes, checkpoints, a waiting agent's check-in) go."""
        phase = self.get('phase')
        if phase == 'done':
            return None
        query = "SELECT id, sender, kind, text FROM outbox WHERE to_role IN (?, ?) AND status = 'ready'"
        if self.get('paused'):
            query += " AND kind IN ('pause', 'checkpoint')"
        legacy = next((old for old, new in FOUR_LEGACY_ROLES.items() if new == role), role)
        row = self.db.execute(query + ' ORDER BY id LIMIT 1', (role, legacy)).fetchone()
        if not row:
            return None
        message = dict(zip(('id', 'sender', 'kind', 'text'), row))
        message['sender'] = four_role_of(message['sender'])
        return message

    def mark(self, message_id, status):
        """Delivery progress: 'attempted' (typed), 'started' (its turn began), 'held' (delivery uncertain: never typed
        again), 'ready' (not typed after all). A message is accepted only by the reply event that answers it, in the
        same transaction as what that reply changes (Codex's review, 2026-12-09); an accepted message never changes."""
        assert status in ('ready', 'attempted', 'started', 'held'), status
        self.db.execute("UPDATE outbox SET status = ?, changed = ? WHERE id = ? AND status != 'accepted'",
                        (status, self.now(), message_id))

    def in_flight(self, role):
        """The newest message typed to this role and not yet answered: what its running turn answers. The runtime
        uses it to rebuild its view of the turns after a restart."""
        row = self.db.execute("SELECT id, to_role, sender, kind, text, status, version, takes_turn FROM outbox "
                              "WHERE to_role = ? AND status IN ('attempted', 'started') ORDER BY id DESC LIMIT 1",
                              (role,)).fetchone()
        return self.as_message(row) if row else None

    def outbox(self, status=None):
        rows = self.db.execute('SELECT id, to_role, sender, kind, text, status, version, takes_turn FROM outbox' +
                               (' WHERE status = ?' if status else '') + ' ORDER BY id', (status,) if status else ())
        return [self.as_message(row) for row in rows]

    def notes(self):
        return [r[0] for r in self.db.execute("SELECT text FROM log WHERE kind = 'note' ORDER BY id")]

    def power_off_allowed(self):
        """Only the agents' own PAIR-DONE lets the PC switch off; the human's End never does."""
        return self.get('phase') == 'done' and self.get('end_reason') == 'done'

    def status_view(self):
        """The status.json keys of the shared contract (the same for a pair and four agents), with the same words as a
        pair's, so hooks, Workspace and the menu read both shapes alike. `shutdown` and `shutdown_due` are the
        runtime's to add."""
        phase, paused, question = self.get('phase'), self.get('paused'), self.get('question')
        if phase == 'done':
            mode, reason = 'stopped', self.get('end_reason') or 'done'
        elif paused:
            mode, reason = 'paused', 'by you'
        elif self.get('stuck_since') is not None:
            mode, reason = 'waiting', 'needs you'
        else:
            mode, reason = 'running', ''
        ready = self.get('ready') or []
        notes = self.db.execute("SELECT COUNT(*) FROM log WHERE kind = 'note'").fetchone()[0]
        view = {'shape': 'four', 'order': list(FOUR_ROLES), 'mode': mode, 'reason': reason,
                'question': {'text': question, 'asked': self.get('question_at')} if question else None,
                'notes': notes, 'phase': phase, 'version': self.get('version'), 'owes': self.get('owes'),
                'paused': paused, 'waits': self.get('waits') or {}, 'ready': ready, 'end_reason': self.get('end_reason')}
        view.update({role + '_ready': role in ready for role in FOUR_ROLES})
        return view

    def reply_goes_to(self, role):
        """Where a plain reply from this role goes in the current phase, in words."""
        if role == LEAD:
            return 'auditor (as your decision)' if self.get('phase') == 'decision' else 'researcher'
        return {'researcher': 'orchestrator', 'auditor': 'coder', 'coder': 'auditor'}[role]

    # --- setting up and starting ---------------------------------------------------------------------------
    def setup(self, briefs, task=None, event_id=None):
        """Queue the setup briefs ({role: text}). They hand nobody the turn; each READY is counted (see reply)."""
        def work():
            given = {four_role_of(role): text for role, text in briefs.items()}
            for role in FOUR_ROLES:
                if role in given:
                    self.send(role, 'relay', 'setup', given[role], takes_turn=False)
            if task:
                self.put('task', task)
            return 'setup sent'
        return self.event(event_id, work)

    def start(self, task, event_id=None):
        """The human gives the orchestrator the task: research begins now, or once every briefed agent is ready."""
        def work():
            if self.get('phase') != 'setup':
                return 'already started'
            self.put('task', task)
            briefed = {four_role_of(r[0]) for r in self.db.execute("SELECT to_role FROM outbox WHERE kind = 'setup'")}
            if briefed - set(self.get('ready') or []):
                return 'waiting for the agents to be ready'
            return self.begin(task)
        return self.event(event_id, work)

    def begin(self, task):
        self.put('phase', 'research')
        self.record('task', LEAD, task)
        self.send(LEAD, 'human', 'task', '[the human → orchestrator · the task]\n\n' + task + '\n\n' + FOUR_TASK_NOTE)
        return 'task to orchestrator'

    def agent_ready(self, role, event_id=None):
        """In agent-pair the runtime types the setup briefs itself (as for a pair: a joined agent's first message), so
        each READY comes here as its own event: the last one starts the task given to setup()."""
        return self.event(event_id, lambda: self.ready_reply(four_role_of(role)))

    def ready_reply(self, role):
        """A reply to a setup brief: the agent is ready. It never moves the route; the last READY starts the task."""
        ready = self.get('ready') or []
        if role not in ready:
            ready.append(role)
            self.put('ready', ready)
        if self.get('phase') == 'setup' and set(ready) >= set(FOUR_ROLES) and self.get('task'):
            self.begin(self.get('task'))
            return 'all ready: task to orchestrator'
        return 'ready'

    # --- the human -----------------------------------------------------------------------------------------
    def human_typed(self, event_id, role, text):
        """Typing to an agent is private; only PAIR-PAUSE moves the chain: pause after
        the current jobs, and pass this agent's checkpoint up."""
        role = four_role_of(role)

        def work():
            self.record('human', role, text)
            found = four_find_control(text)
            if found and found[1] == 'pause' and not self.get('paused'):
                reason = four_body_of(text) or found[2] or 'the human asked to pause'
                self.begin_pause(reason, by=role, checkpoint_from=role)
                return 'paused'
            return 'private'
        return self.event(event_id, work)

    def pause(self, event_id, reason, role=None):
        """Pause from the controls (right-click → Relay controls → Pause). The agent at work (or the one named)
        finishes what already runs and writes a checkpoint, which goes up the chain. Its running turn's reply is that
        checkpoint; an agent waiting on its own job, or one named that is not at work, gets the pause note; when the
        owed message was not even typed yet, nothing runs and it simply waits for Resume (before, the
        controls paused 'the coder' whatever it was doing)."""
        def work():
            if self.get('paused') or self.get('phase') in ('setup', 'done'):
                return 'not paused: ' + ('already paused' if self.get('paused') else 'nothing runs')
            owner, owed = self.get('owes'), self.message(self.get('owed'))
            who = four_role_of(role) or owner
            checkpoint_from = who
            if who is None or (who == owner and owed and owed['status'] == 'ready'):
                checkpoint_from = None  # Nothing is running: the queued message waits for Resume.
            elif who == owner and owed and owed['status'] in ('attempted', 'started') and \
                    who not in (self.get('waits') or {}):
                pass  # Its running turn's reply is its checkpoint.
            else:
                self.send(who, 'relay', 'pause', self.header('relay', who) + '\n\n' + FOUR_PAUSE_NOTE.format(reason=reason)
                          + f' Your checkpoint goes to {self.checkpoint_goes(who)}.', takes_turn=False)
            self.begin_pause(reason, by='controls', checkpoint_from=checkpoint_from)
            return 'paused'
        return self.event(event_id, work)

    def begin_pause(self, reason, by, checkpoint_from):
        self.put('paused', {'reason': reason, 'by': by, 'at': self.now(), 'checkpoint_from': checkpoint_from,
                            'owner': self.get('owes')})
        self.record('pause', by, reason)

    def checkpoint_goes(self, role):
        up = FOUR_UP.get(role)
        return f'the {FOUR_TITLES[up]}' if up else 'the human (it stays in the log)'

    def human_turn_ended(self, event_id, role, text):
        """A turn that answered the human stays private, except the checkpoint after the human asked this agent to
        pause: it goes up the chain."""
        role = four_role_of(role)

        def work():
            paused = self.get('paused')
            if paused and paused.get('checkpoint_from') == role:
                body, notes = four_split_notes(four_strip_copied_header(text))
                for note in notes:
                    self.record('note', role, note)
                return self.checkpoint(role, body)
            self.record('private', role, text)
            return 'private'
        return self.event(event_id, work)

    def resume(self, event_id=None):
        """The human resumes. If no message is ready and nobody owes work, the agent that was at work when the pause
        began (or the one that should continue in this phase) is told to carry on from its checkpoint (Codex's review,
        2026-12-09: before, Resume after a finished checkpoint left the chain standing still)."""
        def work():
            paused = self.get('paused')
            if not paused:
                return 'not paused'
            self.put('paused', None)
            self.record('resume', 'human', '')
            phase = self.get('phase')
            if phase in ('setup', 'done'):
                return 'resumed'
            if self.get('stuck_since') is not None:
                return 'resumed: the orchestrator still waits for your answer'
            # A wait begun during the pause (a checkpoint held for the agent's own job) ends with the pause, and a
            # checkpoint chain that never finished means nobody really owes work: the lead gets the note either way
            # (live run 2026-12-10 02:30: Resume sent nothing and all four sat idle).
            incomplete = paused.get('checkpoint_from') is not None
            held = self.get('pause_waits') or []
            if held:
                waits = {r: due for r, due in (self.get('waits') or {}).items() if r not in held}
                self.put('waits', waits)
                self.put('pause_waits', [])
                if self.get('owes') in held:
                    self.put('owes', None)
            ready = self.db.execute("SELECT COUNT(*) FROM outbox WHERE status = 'ready'").fetchone()[0]
            if ready or (self.someone_owes() and not incomplete):
                return 'resumed'
            # The note goes to the phase's lead: the auditor in execution (it drives the coder), else the orchestrator.
            # Live reopen test, 2026-12-10 01:18: it went to the coder that was at work when the pause began; the
            # auditor, whose last word was its pause checkpoint, never heard the pause was lifted and kept telling the
            # coder to hold, and the two bounced "we stay paused" every few seconds.
            who = 'auditor' if phase == 'execution' else LEAD
            lead = ('; tell the coder the pause is lifted and give it the next step' if who == 'auditor' else '')
            self.send(who, 'relay', 'resume', self.header('relay', who) + '\n\n' +
                      FOUR_RESUME_NOTE.format(partner=self.reply_goes_to(who), lead=lead))
            return f'resumed: the {FOUR_TITLES[who]} carries on'
        return self.event(event_id, work)

    def someone_owes(self):
        """True when the owner has something to answer: an unanswered message to it, or its own job (a wait)."""
        owner = self.get('owes')
        if owner is None:
            return False
        if owner in (self.get('waits') or {}):
            return True
        owed = self.message(self.get('owed'))
        return bool(owed and owed['to'] == owner and owed['status'] != 'accepted')

    def human_answered(self, event_id, text):
        """The human answers the orchestrator's question (Relay controls): it goes to the orchestrator, takes the
        turn, and clears a stuck state."""
        def work():
            self.put('stuck_since', None)
            self.put('question', None)
            self.put('question_at', None)
            self.send(LEAD, 'human', 'answer', "[the human's answer → orchestrator]\n\n" + text)
            return 'answer to orchestrator'
        return self.event(event_id, work)

    def finish(self, body='', by='human', event_id=None):
        """End the chain. by='agents' is the orchestrator's PAIR-DONE (end_reason 'done', the only end that may power
        the PC off); by='human' is End in the controls (end_reason 'by you'), the same reasons a pair's status uses."""
        assert by in ('human', 'agents'), by
        return self.event(event_id, lambda: self.end(body, by))

    def end(self, body, by):
        if self.get('phase') == 'done':
            return 'relay finished'
        self.put('phase', 'done')
        self.put('end_reason', 'done' if by == 'agents' else 'by you')
        self.put('owes', None)
        self.put('owed', None)
        self.put('waits', {})
        self.put('paused', None)
        self.put('stuck_since', None)
        self.record('done' if by == 'agents' else 'ended by the human', LEAD if by == 'agents' else 'human', body)
        return 'done' if by == 'agents' else 'ended by the human'

    # --- problems the runtime sees -------------------------------------------------------------------------
    def turn_failed(self, event_id, role, what='failed'):
        """A turn failed (rate limit, network) or was interrupted: the agent is idle with no reply. Never re-send
        blindly (a step may have half run); when the agent owed the turn, the orchestrator decides (agent-chain,
        2026-12-09)."""
        role = four_role_of(role)

        def work():
            self.record('turn failed', role, what)
            if role == LEAD or role != self.get('owes') or self.get('paused') or \
                    self.get('phase') in ('setup', 'done'):
                return 'recorded'
            return self.tell_lead(role, FOUR_FAILED_NOTE.format(title=FOUR_TITLES[role], label=self.get('members')[role],
                                                           what=what))
        return self.event(event_id, work)

    def delivery_unsure(self, message_id, event_id=None):
        """A typed message did not start a turn: it is held (never typed again) and, when its receiver owed the turn,
        the orchestrator decides what happens next."""
        def work():
            message = self.message(message_id)
            if not message or message['status'] == 'accepted':
                return 'nothing to do'
            self.db.execute("UPDATE outbox SET status = 'held', changed = ? WHERE id = ?", (self.now(), message_id))
            self.record('delivery unsure', message['to'], str(message_id))
            role = message['to']
            if role == LEAD or role != self.get('owes') or self.get('paused') or \
                    self.get('phase') in ('setup', 'done'):
                return 'held'
            return self.tell_lead(role, FOUR_UNSURE_NOTE.format(title=FOUR_TITLES[role], label=self.get('members')[role]))
        return self.event(event_id, work)

    def tell_lead(self, role, text):
        """Both problems end the same way: the orchestrator gets the turn and decides."""
        execution = self.get('phase') == 'execution'
        if execution:
            self.put('phase', 'decision')  # Else the orchestrator's answer would be out of turn.
        waits = self.get('waits') or {}
        if waits.pop(role, None) is not None:
            self.put('waits', waits)
        self.send(LEAD, 'relay', 'note', self.header('relay', LEAD) + '\n\n' + text +
                  (': your reply goes to the auditor.' if execution else '.'))
        return 'told the orchestrator'

    # --- an agent's turn ended -----------------------------------------------------------------------------
    def reply(self, event_id, role, answering, text, mixed=False):
        """A turn the relay started has ended: route its reply. `answering` is the id of the message that started the
        turn, or None for the agent's own turn (a notice that its own job finished) while it waits on that job.
        Returns a short word for the strip and the tests."""
        role = four_role_of(role)
        assert role in FOUR_ROLES, role
        return self.event(event_id, lambda: self.take_reply(event_id, role, answering, text, mixed))

    def take_reply(self, event_id, role, answering, text, mixed):
        message = None
        if answering is not None:
            message = self.message(answering)
            if not message or message['to'] != role:
                self.record('unmatched reply', role, text)
                return 'ignored: answers no relay message'
            if message['status'] == 'accepted':
                # Codex's check, 2026-12-09: a second reply to one message queued a second message.
                self.record('repeated reply', role, text)
                return 'ignored: already answered'
            self.db.execute("UPDATE outbox SET status = 'accepted', changed = ?, answered_by = ? WHERE id = ?",
                            (self.now(), None if event_id is None else str(event_id), message['id']))
            self.at('reply accepted')
        elif role not in (self.get('waits') or {}):
            self.record('own turn', role, text)  # Its own turn, not an answer to the relay: it stays in the log.
            return 'ignored: not its turn'
        text, notes = four_split_notes(four_strip_copied_header(text))
        for note in notes:
            self.record('note', role, note)
        self.record('reply', role, text)
        if message and message['kind'] == 'setup':
            return self.ready_reply(role)
        if self.get('phase') == 'done':
            return 'relay finished'
        paused = self.get('paused')
        if paused and paused.get('checkpoint_from') == role:
            return self.checkpoint(role, text)  # The checkpoint the pause asked for, whoever owns the turn.
        if paused and message and message['kind'] in ('checkpoint', 'pause'):
            return 'paused'
        if not self.owns(role, message):
            # Codex's check, 2026-12-09: a bare PAIR-WAIT from the researcher took the turn from the auditor.
            self.record('out of turn', role, text)
            return 'ignored: not its turn'
        self.clear_wait(role)
        if mixed:
            self.record('held', role, text)
            self.send(role, 'relay', 'note', self.header('relay', role) + '\n\n' + FOUR_HELD_NOTE)
            return 'held'
        outcome = self.route(role, text)
        # While paused, what the agent at work sends waits for Resume (next_message holds it back).
        return outcome + ' (waits for Resume)' if paused and outcome != 'waiting' else outcome

    def owns(self, role, message):
        if role != self.get('owes'):
            return False
        if message is None:
            return role in (self.get('waits') or {})
        if message['id'] < (self.get('owed') or 0):
            return False
        return message['version'] is None or message['version'] == self.get('version')

    def clear_wait(self, role):
        waits = self.get('waits') or {}
        if waits.pop(role, None) is not None:
            self.put('waits', waits)

    def read_words(self, role, text):
        """(word, body) of a reply: PAIR-CONSULT on any line for the lead, a word on the first line, a wait under a
        real message read as that message."""
        consult = False
        if role == LEAD:
            text, consult = four_take_word_lines(text, 'consult')  # "PAIR-CONSULT" on any line means: to the researcher
        text, lead = four_take_leading_control(text)
        found = four_find_control(text)
        if not found and lead:
            found = (None, *lead)  # The word was only on the first line.
        word = found[1] if found else None
        body = (four_body_of(text) if found[0] is not None else text) if found else text
        if consult and word in (None, 'wait'):
            word = 'consult'
        return word, body, (found[2] if found else '')

    def real_wait(self, body):
        return not (four_substantive(body) and not four_own_work_runs(body))

    def route(self, role, text):
        word, body, rest = self.read_words(role, text)
        phase = self.get('phase')
        if word == 'wait':
            if not self.real_wait(body):
                # In a decision the lead's message goes to the auditor, unless it is addressed to the researcher.
                consulting = role == LEAD and phase == 'decision' and re.search(r'\bresearchers?\b', body, re.I)
                word = 'consult' if consulting else None
                self.record('wait read as message', role, body[:200])
            elif not re.search(r'[^\W_]', body or '') and role not in (self.get('bare_told') or []):
                told = (self.get('bare_told') or []) + [role]
                self.put('bare_told', told)
                partner = self.reply_goes_to(role)
                extra = (' (it has not seen the task: include what it needs)'
                         if role == LEAD and phase == 'research' and not self.get('researcher_heard') else '')
                self.send(role, 'relay', 'note', self.header('relay', role) + '\n\n' +
                          FOUR_BARE_WAIT_NOTE.format(partner=partner, extra=extra))
                return 'bare wait: told'
            else:
                return self.wait(role, four_seconds_in(rest))
        if word in (None, 'consult') and not re.search(r'[^\W_]', body or '') and phase != 'setup':
            told = self.get('bare_told') or []
            if role not in told:
                self.put('bare_told', told + [role])
                partner = 'researcher' if word == 'consult' else self.reply_goes_to(role)
                extra = (' (it has not seen the task: include what it needs)'
                         if role == LEAD and partner == 'researcher' and not self.get('researcher_heard') else '')
                self.send(role, 'relay', 'note', self.header('relay', role) + '\n\n' +
                          FOUR_EMPTY_NOTE.format(partner=partner, extra=extra))
                return 'empty message: told'
            return self.wait(role, None)
        if word != 'wait' and role in (self.get('bare_told') or []):
            self.put('bare_told', [r for r in self.get('bare_told') if r != role])
        if role == LEAD and phase == 'research' and word in (None, 'consult'):
            self.put('researcher_heard', True)
        return getattr(self, 'reply_' + phase.replace('-', '_'))(role, word, body)

    def wait(self, role, seconds, owns=True):
        """A real wait (the agent's own command runs): the agent owes the next reply; a check-in comes when due."""
        waits = self.get('waits') or {}
        waits[role] = self.now() + min(max(seconds or FOUR_CHECK_IN_DEFAULT, 60), FOUR_CHECK_IN_MAX)
        self.put('waits', waits)
        if owns:
            self.put('owes', role)
        return 'waiting'

    def checkpoint(self, role, text):
        """While paused, the asked-for checkpoint passes one step up: coder -> auditor -> orchestrator. A checkpoint
        that only waits on the agent's own job waits (it gets a check-in); the orchestrator's ends the pause's chain."""
        word, body, rest = self.read_words(role, text)
        if word == 'wait' and self.real_wait(body):
            self.wait(role, four_seconds_in(rest), owns=False)
            self.put('pause_waits', sorted(set((self.get('pause_waits') or []) + [role])))
            return 'waiting for its job before the checkpoint'
        self.clear_wait(role)
        paused, up = self.get('paused'), FOUR_UP.get(role)
        if up is None:
            paused['checkpoint_from'] = None
            self.put('paused', paused)
            self.put('owes', None)
            self.record('checkpoint', role, body)
            return 'paused'
        paused['checkpoint_from'] = up
        self.put('paused', paused)
        if up == LEAD:
            relay = (f'(Relay: the human paused the work: "{paused["reason"]}". Start nothing new until they resume '
                     'it; your reply stays with the human.)')
        else:
            relay = ('(Relay: ' + FOUR_PAUSE_NOTE.format(reason=paused['reason']) +
                     f' Then pass the checkpoint on: your reply goes to {self.checkpoint_goes(up)}.)')
        self.send(up, role, 'checkpoint', self.header(role, up, 'checkpoint, paused by the human') + '\n\n' + body +
                  '\n\n' + relay)
        return 'checkpoint'

    # research and audit: the orchestrator and the researcher talk; the orchestrator hands a plan on or finishes
    def reply_research(self, role, word, body):
        if role == LEAD:
            if word == 'handoff':
                return self.hand_off(body)
            if word == 'done':
                return self.end(body, 'agents')
            if word in ('ask', 'stuck'):
                return self.needs_human(word, body)
            self.send('researcher', LEAD, 'message', self.header(LEAD, 'researcher') + '\n\n' + body)
            return 'to researcher'
        if role == 'researcher':
            self.send(LEAD, 'researcher', 'message', self.header('researcher', LEAD) + '\n\n' + body)
            return 'to orchestrator'
        return self.out_of_turn(role, body)

    reply_audit = reply_research

    def hand_off(self, plan):
        if len(re.findall(r'[^\W_]+', plan)) < 3:
            self.send(LEAD, 'relay', 'note', self.header('relay', LEAD) + '\n\n' + FOUR_EMPTY_HANDOFF_NOTE)
            return 'empty hand-off'
        version = self.get('version') + 1
        self.put('version', version)
        self.put('phase', 'execution')
        self.put('exchanges', 0)
        self.record('plan', LEAD, plan)
        self.send('auditor', LEAD, 'plan', self.header(LEAD, 'auditor', f'plan v{version}') + '\n\n' + plan)
        return f'plan v{version} to auditor'

    def needs_human(self, word, body):
        """The orchestrator asks the human. ASK: it carries on. STUCK: wait for the human (shutdown off) or 30
        minutes (shutdown on), then decide alone."""
        self.record('question', LEAD, body)
        self.put('question', body[-4000:])  # Shown by right-click → Relay controls → Answer question.
        self.put('question_at', self.now())
        if word == 'ask':
            self.put('owes', LEAD)
            return 'question for the human'
        self.put('stuck_since', self.now())
        self.put('owes', None)
        return 'stuck'

    # execution: the auditor drives the coder
    def reply_execution(self, role, word, body):
        if role == 'auditor':
            if word == 'done':
                self.put('phase', 'audit')
                self.record('result', 'auditor', body)
                # Live run 3: the orchestrator wrote the code itself and the auditor passed it with no
                # coder step.
                none = ' · the coder took no step in this plan' if not self.get('exchanges') else ''
                self.send(LEAD, 'auditor', 'result', self.header('auditor', LEAD, f'result of plan v{self.get("version")}'
                                                                 + none) + '\n\n' + body)
                return 'result to orchestrator' + (' (no coder step)' if none else '')
            if word in ('blocked', 'ask', 'stuck'):
                # A lower role's problem goes to the orchestrator, never to the human at night.
                self.put('phase', 'decision')
                self.record('blocker', 'auditor', body)
                self.send(LEAD, 'auditor', 'blocker', self.header('auditor', LEAD, 'needs your decision') + '\n\n' + body)
                return 'blocker to orchestrator'
            exchanges = self.get('exchanges') + 1
            self.put('exchanges', exchanges)
            if exchanges > FOUR_REVIEW_AFTER and (exchanges - 1) % FOUR_REVIEW_AFTER == 0:
                self.put('phase', 'decision')
                self.send(LEAD, 'relay', 'review', self.header('relay', LEAD) + '\n\n' + FOUR_REVIEW_NOTE.format(
                    count=exchanges - 1, version=self.get('version'), last=body[:1500]))
                return 'review by orchestrator'
            self.send('coder', 'auditor', 'step', self.header('auditor', 'coder') + '\n\n' + body)
            return 'step to coder'
        if role == 'coder':
            self.send('auditor', 'coder', 'report', self.header('coder', 'auditor') + '\n\n' + body)
            return 'report to auditor'
        return self.out_of_turn(role, body)

    # decision: the orchestrator answers the auditor's blocker (or reviews a long loop); it may consult the researcher
    def reply_decision(self, role, word, body):
        if role == LEAD:
            if word == 'consult':
                self.send('researcher', LEAD, 'message', self.header(LEAD, 'researcher', 'about a blocker') + '\n\n'
                          + body)
                return 'to researcher'
            if word == 'handoff':
                return self.hand_off(body)
            if word == 'done':
                return self.end(body, 'agents')
            if word in ('ask', 'stuck'):
                return self.needs_human(word, body)
            self.put('phase', 'execution')
            self.record('decision', LEAD, body)
            self.send('auditor', LEAD, 'decision', self.header(LEAD, 'auditor', 'decision') + '\n\n' + body)
            return 'decision to auditor'
        if role == 'researcher':
            self.send(LEAD, 'researcher', 'message', self.header('researcher', LEAD) + '\n\n' + body)
            return 'to orchestrator'
        return self.out_of_turn(role, body)

    def reply_setup(self, role, word, body):
        return self.out_of_turn(role, body)

    def reply_done(self, role, word, body):
        return 'relay finished'

    def out_of_turn(self, role, body):
        """A reply this phase has no route for moves nothing; it is kept in the log."""
        self.record('out of turn', role, body)
        return 'ignored: not its turn'

    # --- time passes ---------------------------------------------------------------------------------------
    def tick(self, *, now_shutdown_on):
        """Time passes. `now_shutdown_on` is the PC-wide shutdown switch as the runtime reads it now (2026-12-09:
        before, this read a journal flag nothing ever set, so the overnight rule never fired). Overnight a stuck
        orchestrator gets 30 minutes for the human, then decides alone; a due wait gets one check-in."""
        now, on_since = self.now(), self.get('shutdown_on_since')
        if bool(now_shutdown_on) != (on_since is not None):
            with self.tx():
                on_since = now if now_shutdown_on else None
                self.put('shutdown_on_since', on_since)
        since, paused = self.get('stuck_since'), self.get('paused')
        if since is not None and now_shutdown_on and not paused and now - max(since, on_since) >= FOUR_AWAY_AFTER:
            with self.tx():
                self.put('stuck_since', None)
                self.send(LEAD, 'relay', 'away', self.header('relay', LEAD) + '\n\n' +
                          FOUR_AWAY_NOTE.format(minutes=int((now - since) // 60)))
            return 'told the orchestrator the human is away'
        waits = self.get('waits') or {}
        due = [role for role, at in waits.items() if now >= at]
        if paused:
            due = [role for role in due if role == paused.get('checkpoint_from')]  # The rest wait for Resume.
        if not due:
            return None
        told = []
        with self.tx():
            for role in due:
                waits.pop(role)
                if paused:
                    self.send(role, 'relay', 'pause', self.header('relay', role) + '\n\n' +
                              FOUR_PAUSED_CHECK_IN_NOTE.format(goes=self.checkpoint_goes(role)), takes_turn=False)
                elif self.get('owes') == role:
                    self.send(role, 'relay', 'check-in', self.header('relay', role) + '\n\n' +
                              FOUR_CHECK_IN_NOTE.format(partner=self.reply_goes_to(role)))
                else:
                    continue  # It lost the turn meanwhile (the orchestrator decided): no check-in.
                told.append(role)
            self.put('waits', waits)
        return 'check-in for ' + ', '.join(FOUR_TITLES[r] for r in told) if told else None
