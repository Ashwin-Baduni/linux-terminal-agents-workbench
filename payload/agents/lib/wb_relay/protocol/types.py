"""The relay protocol, version 4: the data every part of it shares.

The protocol is pure. Events come in as method calls with the time as an argument; effects go out as data (mail
queued for a receiver, outcomes for the strip and the human). Nothing here reads a clock, a file, a pane or a
database: the runtime binds these effects to agents and keeps the state where it likes."""
from dataclasses import dataclass, field

PROTOCOL = 4
KNOWN_PROTOCOLS = (4,)
# Revisions of version 4's rules (decision: relay-finish-v4-0-6): 1, the rules every relay started before v4.0.6 keeps
# (a state or config that names none); 2, the rules of relays started from v4.0.6; 3, of relays started from v4.1
# (decision: rules-revision-3); 4, of every relay started since v4.2.2: questions that time out, settle and leave a
# record (decision: rules-revision-4); 5, of every relay started since v4.2.4: a plain, exact correction of the simple
# reply-and-wait conflict settles its draft (decision: rules-revision-5); 6, of every relay started since v4.3.1: work
# closes or reports only once it has reached its holder (decision: rules-revision-6); 7, of every relay started since
# v4.3.4: a question waits 10 minutes and shows Unanswered, a relay that ends tells the human which questions were
# never answered, and a sender hears that its mail still waits (decision: rules-revision-7); 8, of every relay started
# since v4.4.0: the Resume that ends a reopen's hold checks in at once on each member cut off in its work (decision:
# reopen-check-in); 9, of every relay started
# since v4.4.2: a lost brief comes again when the human's own turn with its member ends, a note on a closed item is
# delivered, and a closing PAIR-NOTHING is dropped (decision: rules-revision-9). One engine runs them all (finish.py,
# answers.py, questions.py, recovery.py, receipt.py, mail.py).
# Revision 10 reads local clocks, refreshes headings and saves explicit notes (decision: rules-revision-10).
# Revision 11 takes a Codex turn's late first input as its start, asks once more about an ending left undecided and tells
# the top what its failed turns had (decision: rules-revision-11).
# Revision 12 waits out a usage limit whose end is known, and pauses the relay when nothing else can move (decision:
# a-limit-with-a-known-end).
# Revision 13 spends no rung while a lead it should ask is out, and pauses for usage only when no turn runs and no
# question of an available member is open (the same decision, 2027-01-02).
RULES, KNOWN_RULES = 13, (1, 2, 3, 4, 5, 6, 7, 8, 9, 10, 11, 12, 13)
MINUTE = 60.0

# Message kinds. A reply-expecting kind binds the turn its delivery starts to its work item.
EXPECTS_REPLY = ('task', 'plan', 'request')
WORK_KINDS = ('task', 'plan', 'request', 'reply', 'result', 'fyi')
# Priority at dispatch: repairs first, then the relay's own notices about work in hand, then ordinary mail.
PRIORITY = {'repair': 0, 'reconcile': 1, 'retry': 1, 'cancel': 1}
UNREAD = ('queued', 'typed', 'uncertain', 'held')  # message states that never reached the receiver
COUNTERS = {'item': 0, 'message': 0, 'delivery': 0, 'draft': 0, 'question': 0, 'pause': 0}


def unread(st, message):
    """Whether mail from an agent or the human has not reached its receiver (queued; typed with no turn started;
    uncertain; held by the loop check). The relay's own notes are not counted."""
    return (message.sender in st.members or message.sender == 'human') and message.state in UNREAD


def stranded(st):
    """The unread mail DONE asks about and the end-of-relay notes name, oldest first. Held mail counts too (an
    unnumbered FYI the loop check holds has no item), except held mail about an item still open: that item names it."""
    open_items = {i.number for i in st.items.values() if i.state == 'open'}
    return [m for m in sorted(st.messages.values(), key=lambda m: m.id)
            if unread(st, m) and not (m.state == 'held' and m.about in open_items)]


class ProtocolError(ValueError):
    """The relay cannot be opened or used as asked: an unknown protocol, a broken topology, an unknown member."""


@dataclass
class Fault:
    code: str           # stable: 'header-inside-part', 'no-link', ... (registry.FAULTS)
    line: int           # 1-based line of the reply, 0 when the fault is the reply's as a whole
    detail: str         # the exact words for the author
    fix: str = None     # its own fix, in place of the code's general one (registry.FAULTS) in the repair note
    # Revision 5, the closing conflict (answers.closing_conflict): {'kind': 'reply' or 'result', 'item', 'body',
    # 'issuer', 'reason': whether the wait carried words}
    about: dict = None
    unseen: int = None      # revision 6: the item the part names that has not reached its author (receipt.fault)
    question: str = None    # revision 6: the question written on PAIR-ASK's own line (grammar.read)
    header: tuple = None    # revision 7, a header written wrong: (word, member named, number) (grammar.unreadable)


@dataclass
class Part:
    word: str           # 'REQUEST', 'NOTE', ...
    to: str = None      # the receiver's role, resolved from a role name or a pane name
    number: int = None  # the work item it names (#41)
    span: str = None    # time words: a request's shortest runtime, a wait's length
    drafts: tuple = ()  # PAIR-DRAFT: the draft ids it names
    drop: bool = False  # PAIR-DRAFT ... drop
    extra: str = ''     # PAIR-DRAFT: what its line holds besides its ids and drop (a fault: requests.decide)
    body: str = ''
    line: int = 0
    inferred: bool = False  # the receiver was left out and the author has exactly one partner
    question: int = None    # PAIR-NOTE Q1, revision 4: the question it settles (questions.py)
    clock: str = None     # WAIT only: a local HH:MM, or an invalid time to refuse at binding
    named: str = None       # revision 7: a member named on a word that takes none; right only if it goes there


@dataclass
class Reading:
    preamble: str = ''  # text above the first header: it reaches nobody, except a worker's report (the leaf rule)
    parts: list = field(default_factory=list)
    faults: list = field(default_factory=list)


@dataclass
class Item:
    """A work item: the task, a plan or a request, numbered #1, #2, ..."""
    number: int
    kind: str           # 'task', 'plan', 'request'
    issuer: str         # a role, or 'human' for the task
    holder: str
    body: str
    parent: int = None
    state: str = 'open'  # open, answered, accepted, withdrawn, superseded
    opened: float = 0.0
    closed: float = None
    estimate: float = None   # seconds the issuer expects it to take at least
    delivered: float = None  # when its request first reached the holder (a turn started with it)
    progress: float = None   # when a report on it last reached its issuer
    accepted_by: str = None
    evidence: str = None
    held_result: int = None  # a closing message the loop check holds: the item stays open until it is released
    # The wait alarm (unattended.py): wake-ups its holder answered with PAIR-WAIT on it again, counted once each.
    woke: int = None         # the last wake message counted
    wakes: int = 0           # wake-ups counted since the last new report
    report: str = None       # the last distinct report that reached its issuer
    alarmed: bool = False    # the issuer was told, once in the item's life


@dataclass
class Message:
    """One addressed piece of mail for one receiver."""
    id: int
    to: str
    sender: str         # a role, 'relay' or 'human'
    kind: str           # task, plan, request, reply, result, fyi, cancel, answer, repair, reconcile, retry, check-in,
                        # wake, escalation, notice, brief
    body: str
    about: int = None   # the work item it concerns
    what: str = ''      # the bracket's tail: 'request #5 · a reply is expected'
    state: str = 'queued'  # queued, typed, received, answered, uncertain, interrupted, held, dropped
    created: float = 0.0
    urgent: bool = False
    draft: str = None   # a repair note: the draft it is about
    not_before: float = None  # a remark that rides on the next delivery; alone only from this time on
    pause: int = None   # a checkpoint request: the pause it belongs to (None: an older relay's, a pause that is over)
    question: int = None  # a timeout notice: the question it is about, checked again when it is typed (questions.py)
    # Revision 11, a note that brings the top back from an error (saved only when set): the returns its failed turns had
    # when the note was queued; who is free is worked out when it is typed (comeback.account).
    returns: tuple = None


@dataclass
class Delivery:
    """One text typed into one pane: one or more messages, in order, each under its own bracket."""
    id: int
    to: str
    messages: tuple
    text: str
    at: float
    state: str = 'attempted'  # attempted, started, answered, uncertain, interrupted; received (read mid-turn)
    prefaces: tuple = ()      # relay remarks it carried (consumed once a turn starts with it)
    reminder: bool = False    # it carried the reminder owed after a compaction
    holds: tuple = None       # the items that reminder named as held
    why: str = ''             # why its turn ended unanswered, when that was not an error ('the human wrote to you')
    within: int = None        # urgent mail typed into a running turn: the delivery that turn started with


@dataclass
class Draft:
    """A reply the relay held: nothing of it was delivered. It stays unresolved until resent or dropped."""
    id: str             # 'D1'
    role: str
    text: str
    codes: tuple
    at: float
    state: str = 'open'  # open, resent, dropped
    loose: bool = False  # a hub's text with no header at all (it can be sent as it is under a header)
    # Revision 5, held for the closing conflict: {'kind', 'item', 'body', 'simple'} (recovery.hold). A simple one
    # settles by its exact correction alone; no conflict draft settles by the near-match test (decision: rules-revision-5).
    conflict: dict = None
    waits_on: int = None  # revision 6, held only because this item had not reached its author (receipt.settle_drafts)


@dataclass
class Question:
    id: int
    role: str
    text: str
    blocking: bool
    asked: float
    state: str = 'open'  # open, answered, expired (timed out), settled (by its asker: revision 4)
    answer: str = None
    answered: float = None
    notice: bool = False  # expired under the shutdown and its asker told: PAIR-STUCK again stops the relay as stuck
    # Revision 4 (questions.py; decision: rules-revision-4), saved only when not at their default (state_io.LATER).
    limit: float = None   # seconds of running time it waits for an answer; None: no limit (blocking, older revisions)
    used: float = 0.0     # running time it waited before `since`
    since: float = None   # when its present span of running time began; None while the relay is paused or held
    seen: float = None    # the last checkpoint inside that span: what a closed Workspace or a crash can count at most
    closed: float = None  # when it timed out or was settled
    reason: str = None    # its asker's reason, when it settled it (PAIR-NOTE Q1)
    notice_id: int = None  # the queued message that tells its asker it timed out


@dataclass
class Timer:
    role: str
    item: int           # 0: the agent's own job
    due: float
    reason: str = ''
    kind: str = 'wait'  # wait (its PAIR-WAIT), retry (its turn stopped on an API error)
    renewals: int = 0


@dataclass
class Incident:
    """An open item nobody is moving: the ladder's place for it."""
    item: int
    holder: str
    since: float
    acted: float
    stage: int = 0
    attempts: int = 0   # relay check-ins typed to the holder
    received: int = 0   # of those, how many started a turn


@dataclass
class Effect:
    """What a call did, for the strip, the notes and the tests: 'sent', 'held', 'private', 'quiet', 'note',
    'question', 'stuck', 'waiting', 'accepted', 'cancelled', 'done', 'ready', 'not ready', 'ignored', 'alert',
    'refused', 'uncertain', 'interrupted', 'withdrawn', 'urgent read', 'cleared', 'compacted', 'stopped',
    'brief-paused', 'brief resumed', ..."""
    what: str
    role: str = None
    detail: str = ''
    item: int = None
    tone: str = ''      # '' or 'problem' (shown to the human as needing attention)


@dataclass
class State:
    topology: str
    members: dict                      # role -> pane name ('Agent 3')
    life: str = 'setup'                # setup, running, paused, stopped
    task: str = ''
    end_reason: str = None
    briefs: dict = field(default_factory=dict)      # role -> its brief, sent again after a compaction between turns
    ready: set = field(default_factory=set)
    counters: dict = field(default_factory=lambda: dict(COUNTERS))
    items: dict = field(default_factory=dict)
    messages: dict = field(default_factory=dict)
    deliveries: dict = field(default_factory=dict)
    drafts: dict = field(default_factory=dict)
    questions: dict = field(default_factory=dict)
    notes: list = field(default_factory=list)       # (time, role, kind, text) for the human
    timers: dict = field(default_factory=dict)      # (role, item) -> Timer
    incidents: dict = field(default_factory=dict)   # item -> Incident
    prefaces: dict = field(default_factory=dict)    # role -> [remark]: ride on its next delivery
    remind: set = field(default_factory=set)        # roles owed a reminder after a compaction
    talk: dict = field(default_factory=dict)        # (sender, receiver) -> recent bodies, for the loop check
    loops: set = field(default_factory=set)         # links whose loop the top has heard of
    repairs: dict = field(default_factory=dict)     # role -> (fault code, notes in a row)
    told: set = field(default_factory=set)          # one-off notices already given: (kind, item, role)
    pause: dict = None
    brief_tries: dict = field(default_factory=dict)  # role -> briefs queued again since its last brief started a turn
    brief_paused: set = field(default_factory=set)   # roles typed nothing until they answer READY or the human acts
    shutdown: float = None  # while the PC is set to shut down: when that period began (unattended.py); None while off
    rules: int = 1          # the revision of version 4's rules this relay follows (RULES); 1 when its data names none
    finish: dict = None     # an ending the top asked for that has not happened yet (finish.py)
    reminded: int = 0       # the top's newest work item the idle reminder already answered (quiet.remind)
    quiet: float = None     # since when a relay eligible for that reminder has been quiet (not saved past a restart)
    failures: dict = field(default_factory=dict)  # role -> its failure record (comeback.py); left out while empty
    resumes: dict = field(default_factory=dict)   # role -> the pause whose resume remark it is owed (comeback.remark)
    # Revision 11: the replies and results (message ids) that reached turns of the top that stopped on an error, until
    # one of its turns ends (comeback.stopped_with); left out while empty.
    returns: list = field(default_factory=list)
    # Revision 12: role -> when its used-up usage ends (outage.py); left out while empty.
    out: dict = field(default_factory=dict)

    def next(self, counter):
        self.counters[counter] += 1
        return self.counters[counter]
