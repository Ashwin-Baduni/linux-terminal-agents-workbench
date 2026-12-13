"""The conformance format: what a scenario says happens (events), what an engine was seen to do (an Observation), and
the hand-written checks that compare the two.

Nothing here knows an engine or imports relay code. A scenario names roles and markers (made-up words such as
MARK-1 that the agents write); the checks look for those markers in what reached each agent. Relay wording is not
the contract: where a check needs to know what the relay said (who a reminder says holds what), the engine's adapter
reads its own wording into a neutral field of the Observation.

Work numbers are the engine's own. A check names a work item by a marker in its body: '{#MARK-A}' in a check's
text stands for '#<number of the work item whose body holds MARK-A>'. The same placeholder in an event's text (an
agent naming a request by its number) is filled in by the engine when the event happens."""
import re
from dataclasses import dataclass, field

MINUTE = 60.0

# --- events: what happens, in order ---------------------------------------------------------------------------------
# Every event may carry a label; checks name events by label ('human', 'rebrief-reply'). An event without one is
# labelled by its position ('#3').


@dataclass(frozen=True)
class Reply:
    """The agent's running turn ends with this text. The turn is the one the relay's latest delivery to it started
    (or a turn already running). An agent with no running turn and nothing delivered is a mistake in the scenario."""
    role: str
    text: str
    label: str = None


@dataclass(frozen=True)
class OwnTurn:
    """The agent's own tool starts a turn (a background job finished) and the turn ends with this text; text None:
    the turn keeps running."""
    role: str
    text: str = None
    label: str = None


@dataclass(frozen=True)
class Human:
    """The human types into the agent's pane. With a reply, that turn ends with it; without, it keeps running."""
    role: str
    typed: str
    reply: str = None
    label: str = None


@dataclass(frozen=True)
class Fail:
    """The agent's running turn stops on an API error (a usage limit by default)."""
    role: str
    error: str = 'rate_limit'
    label: str = None


@dataclass(frozen=True)
class Compact:
    """The agent's conversation is compacted: between turns when it is idle, mid-turn when a turn runs."""
    role: str
    label: str = None


@dataclass(frozen=True)
class Tick:
    """Time passes on the fake clock, in half-minute steps; timers, check-ins and deliveries run at each step."""
    minutes: float
    label: str = None


@dataclass(frozen=True)
class Answer:
    """The human answers a question through the relay's controls. question: a marker in the question's text, or
    'id:<n>' for an explicit question number (an invalid one is a valid scenario); None: no number given."""
    text: str
    question: str = None
    label: str = None


@dataclass(frozen=True)
class Behave:
    """How an agent treats deliveries from now on.
    'takes'        a delivery starts its turn at once (the default); the turn runs until a Reply ends it
    'unreachable'  a delivery never starts a turn (a question on its screen, a dead pane)
    'auto:<text>'  each delivery starts a turn that ends at once with <text>
    'fails:<err>'  each delivery starts a turn that stops at once on the API error <err>
    'held'         its pane looks busy: the runtime may select mail for it but types nothing until another mode"""
    role: str
    mode: str
    label: str = None


EVENTS = (Reply, OwnTurn, Human, Fail, Compact, Tick, Answer, Behave)


# --- what an engine was seen to do ----------------------------------------------------------------------------------

# Neutral kinds of delivery an adapter maps its own kinds to.
KINDS = ('brief', 'task', 'work', 'answer', 'check-in', 'escalation', 'repair', 'retry', 'reminder', 'notice')


@dataclass
class Delivery:
    seq: int
    to: str
    text: str           # exactly what was typed into the pane
    sender: str         # a role, 'relay' or 'human'
    kind: str           # one of KINDS
    label: str          # the event during which it was typed ('start' before the first event)
    at: float           # fake-clock seconds since the scenario started
    confirmed: bool = False  # a turn started with it (it reached the agent)
    settled_by: str = None   # label of the event whose turn was taken as its answer
    holds_named: tuple = None  # work numbers a reminder in it says the receiver holds; None: no such reminder
    engine_id: object = None
    # Several messages typed as one delivery, each under its own bracket: ((sender, kind, its text), ...). Empty: the
    # delivery is one message (sender, kind, text). A check filtered by kind or sender reads only the matching ones.
    blocks: tuple = ()

    def units(self):
        return self.blocks or ((self.sender, self.kind, self.text),)

    def matching(self, kind=None, sender=None):
        return [text for s, k, text in self.units() if (kind is None or k == kind) and (sender is None or s == sender)]


@dataclass
class Observation:
    engine: str
    labels: list = field(default_factory=list)      # event labels in order
    times: dict = field(default_factory=dict)        # label -> fake-clock seconds when the event happened
    deliveries: list = field(default_factory=list)
    outcomes: list = field(default_factory=list)     # dicts: label, role, what, why
    work: list = field(default_factory=list)         # dicts: number, kind, issuer, holder, state, body
    questions: list = field(default_factory=list)    # dicts: id, role, text, state, answer
    notes: list = field(default_factory=list)        # dicts: label, role, text (for the human)
    hidden: list = field(default_factory=list)       # dicts: label, role, line (added to what the human typed)
    strip: list = field(default_factory=list)        # dicts: label, at, text, tone, detail
    alerts: list = field(default_factory=list)       # dicts: label, at, title, body (desktop notifications)
    # dicts: role, text: the held replies the engine itself keeps as unresolved, read from its state. None: the engine
    # keeps no such state (an adapter never fills this in on the engine's behalf).
    drafts: list = None
    life: str = ''
    refused: str = None                              # why the engine refused to open the relay
    # Whether the engine selects mail for an agent before it is typed (today's runtime queues it ahead); then
    # selected holds, after each event, what was selected and not yet typed: dicts label, role, text.
    selects_ahead: bool = False
    selected: list = field(default_factory=list)
    # Every rung of the quiet ladder as typed or raised: dicts label, item (number), to (a role or 'human'), text.
    rungs: list = field(default_factory=list)

    def number(self, marker):
        found = [w['number'] for w in self.work if marker in (w.get('body') or '')]
        return found[0] if found else None

    def resolve(self, text):
        """'{#MARK-A}' -> '#12'. An unknown marker stays visible as '#?MARK-A'."""
        def one(match):
            number = self.number(match[1])
            return f'#{number}' if number is not None else f'#?{match[1]}'
        return re.sub(r'\{#([^}]+)\}', one, text)

    def after(self, label):
        return self.labels.index(label)

    def index(self, label):
        return -1 if label == 'start' else self.labels.index(label)


# --- checks: the expected outcomes, written by hand -----------------------------------------------------------------
# check(obs) returns a list of problems; an empty list is a pass.

def _match(delivery, to=None, has=(), lacks=(), line=None, kind=None, sender=None, obs=None):
    """Whether the delivery to `to` matches; with a kind or sender, one of its messages of that kind and sender must
    hold the markers and the line by itself."""
    if to and delivery.to != to:
        return False
    texts = delivery.matching(kind, sender) if (kind or sender) else [delivery.text]
    for text in texts:
        if any(obs.resolve(marker) not in text for marker in has) or any(obs.resolve(m) in text for m in lacks):
            continue
        if line is not None and obs.resolve(line) not in [row.strip() for row in text.splitlines()]:
            continue
        return True
    return False


def _window(obs, delivery, after=None, by=None):
    """Whether the delivery happened after the event `after` and no later than the event `by`."""
    position = obs.index(delivery.label)
    if after is not None and position <= obs.index(after):
        return False
    if by is not None and position > obs.index(by):
        return False
    return True


def _show(obs, role=None):
    rows = [d for d in obs.deliveries if role is None or d.to == role]
    return '; '.join(f"[{d.seq} {d.label} {d.sender}->{d.to} {d.kind}{'' if d.confirmed else ' unconfirmed'}] "
                     f"{' '.join(d.text.split())[:90]!r}" for d in rows) or 'nothing'


@dataclass(frozen=True)
class Got:
    """Some delivery that reached `to` (a turn started with it) holds every marker in `has`, none in `lacks`, and the
    exact line `line` when given; optionally of one kind or sender, and within a window of events."""
    to: str
    has: tuple = ()
    lacks: tuple = ()
    line: str = None
    kind: str = None
    sender: str = None
    after: str = None
    by: str = None

    def check(self, obs):
        for delivery in obs.deliveries:
            if delivery.confirmed and _match(delivery, self.to, self.has, self.lacks, self.line, self.kind, self.sender, obs) \
                    and _window(obs, delivery, self.after, self.by):
                return []
        return [f'{self} not seen; the {self.to} got: {_show(obs, self.to)}']


@dataclass(frozen=True)
class NeverGot:
    """No text typed into a pane (whether or not a turn started with it) holds any of these markers. to: only that
    agent's pane; kind: only deliveries of that kind; after: only deliveries after that event."""
    markers: tuple
    to: str = None
    kind: str = None
    after: str = None

    def check(self, obs):
        problems = []
        for delivery in obs.deliveries:
            if self.to and delivery.to != self.to:
                continue
            if self.after is not None and obs.index(delivery.label) <= obs.index(self.after):
                continue
            text = '\n'.join(delivery.matching(self.kind)) if self.kind else delivery.text
            leaked = [m for m in self.markers if obs.resolve(m) in text]
            if leaked:
                problems.append(f'{leaked} reached the {delivery.to} in delivery {delivery.seq} ({delivery.kind} from '
                                f'the {delivery.sender}, during {delivery.label})')
        return problems


@dataclass(frozen=True)
class FirstOf:
    """Both reach `to`, and the first arrives no later than the other (in the same delivery counts). Each side is a
    marker, or a kind of delivery (first_kind, then_kind: its first delivery of that kind after event `after`)."""
    to: str
    first: str = None
    then: str = None
    first_kind: str = None
    then_kind: str = None
    after: str = None

    def check(self, obs):
        def seq(marker, kind):
            found = [d.seq for d in obs.deliveries if d.confirmed and d.to == self.to
                     and (marker is None or obs.resolve(marker) in d.text) and (kind is None or d.matching(kind))
                     and (self.after is None or obs.index(d.label) > obs.index(self.after))]
            return found[0] if found else None
        a, b = seq(self.first, self.first_kind), seq(self.then, self.then_kind)
        if a is None or b is None:
            return [f'{self}: the first came in delivery {a}, the other in {b}; the {self.to} got: {_show(obs, self.to)}']
        return [] if a <= b else [f'{self}: the first came in delivery {a}, after the other in delivery {b}']


@dataclass(frozen=True)
class NoDelivery:
    """No delivery of this kind (or from this sender) was typed to `to` after event `after`."""
    to: str
    kind: str = None
    sender: str = None
    after: str = None

    def check(self, obs):
        found = [d for d in obs.deliveries if d.to == self.to and d.matching(self.kind, self.sender)
                 and (self.after is None or obs.index(d.label) > obs.index(self.after))]
        return [f'{self}: {_show(type(obs)(obs.engine, deliveries=found, labels=obs.labels), self.to)}'] if found else []


@dataclass(frozen=True)
class Settled:
    """The delivery holding `marker` (the first to its receiver) was taken as answered by the turn of event `by`
    (None: not answered at all)."""
    marker: str
    by: str = None

    def check(self, obs):
        found = _carrying(obs, self.marker)
        if not found:
            return [f'{self}: no delivery holds {self.marker}']
        return [] if found[0].settled_by == self.by else [f'{self}: settled by {found[0].settled_by!r}']


def _carrying(obs, marker):
    """Deliveries in which a message from an agent or the human (not the relay's own note) holds the marker."""
    return [d for d in obs.deliveries if any(obs.resolve(marker) in text for s, _, text in d.units() if s != 'relay')]


@dataclass(frozen=True)
class NotSettledBy:
    """The delivery holding `marker` was not taken as answered by any of these events' turns."""
    marker: str
    labels: tuple

    def check(self, obs):
        found = _carrying(obs, self.marker)
        if not found:
            return [f'{self}: no delivery holds {self.marker}']
        return [f'{self}: it was settled by {found[0].settled_by!r}'] if found[0].settled_by in self.labels else []


@dataclass(frozen=True)
class Outcome:
    """During event `label`, the engine reported this outcome for the agent ('held', 'private', 'question', ...),
    with every word of why_has in its reason."""
    label: str
    what: str
    role: str = None
    why_has: tuple = ()

    def check(self, obs):
        for row in obs.outcomes:
            if row['label'] == self.label and row['what'] == self.what and (self.role is None or row['role'] == self.role) \
                    and all(word in (row.get('why') or '') for word in self.why_has):
                return []
        seen = [(r['role'], r['what'], (r.get('why') or '')[:80]) for r in obs.outcomes if r['label'] == self.label]
        return [f'{self} not seen; during {self.label}: {seen}']


@dataclass(frozen=True)
class NoOutcome:
    """During event `label` the engine reported no outcome `what` (for any agent, or for `role`)."""
    label: str
    what: str
    role: str = None

    def check(self, obs):
        rows = [r for r in obs.outcomes if r['label'] == self.label and r['what'] == self.what
                and (self.role is None or r['role'] == self.role)]
        return [f'{self}: {[(r["role"], (r.get("why") or "")[:120]) for r in rows]}'] if rows else []


@dataclass(frozen=True)
class Work:
    """The work item whose body holds `marker` is in this state ('open', or 'closed' for any other)."""
    marker: str
    state: str

    def check(self, obs):
        found = [w for w in obs.work if self.marker in (w.get('body') or '')]
        if not found:
            return [f'{self}: no work item holds {self.marker}']
        state = 'open' if found[0]['state'] == 'open' else 'closed'
        return [] if state == self.state else [f'{self}: it is {found[0]["state"]}']


@dataclass(frozen=True)
class Hidden:
    """The line the relay adds to what the human typed during event `label` holds `has` and none of `lacks`."""
    label: str
    has: tuple = ()
    lacks: tuple = ()

    def check(self, obs):
        rows = [r for r in obs.hidden if r['label'] == self.label]
        if not rows:
            return [f'{self}: no hidden line recorded for {self.label}']
        line = rows[0]['line'] or ''
        missing = [w for w in self.has if w not in line]
        extra = [w for w in self.lacks if w in line]
        return [f'{self}: missing {missing}, unwanted {extra}; the line: {line!r}'] if missing or extra else []


@dataclass(frozen=True)
class Refused:
    """The engine refused to open the relay (refused=True) or opened it (refused=False)."""
    refused: bool = True

    def check(self, obs):
        return [] if bool(obs.refused) == self.refused else [f'{self}: refused={obs.refused!r}']


@dataclass(frozen=True)
class QuestionAnswer:
    """The question holding `marker` is answered, and its saved answer holds `has` and none of `lacks`."""
    marker: str
    has: tuple = ()
    lacks: tuple = ()

    def check(self, obs):
        found = [q for q in obs.questions if self.marker in (q.get('text') or '')]
        if not found:
            return [f'{self}: no question holds {self.marker}']
        answer = found[0].get('answer') or ''
        bad = [w for w in self.has if w not in answer] + [w for w in self.lacks if w in answer]
        return [f'{self}: the saved answer is {answer!r}'] if bad else []


@dataclass(frozen=True)
class Escalated:
    """Within `minutes` after event `after`, the incident reached its destination: the work item holding `about`,
    held by `holder`, named (its number and the holder's role) in what `to` received. to='human': a notification, or
    a strip line marked as a problem; to=<role>: an escalation delivered to that agent. Anything not naming both the
    holder and the item does not count, so an unrelated error cannot pass for it. happened=False: no such thing."""
    after: str
    minutes: float
    about: str
    holder: str
    to: str = 'human'
    happened: bool = True

    def check(self, obs):
        start, number = obs.times[self.after], obs.number(self.about)
        end = start + self.minutes * MINUTE
        if number is None:
            return [f'{self}: no work item holds {self.about}']
        names = re.compile(rf'#{number}\b')

        def names_it(text):
            return bool(names.search(text)) and re.search(rf'\b{self.holder}\b', text, re.I) is not None

        def inside(label, at):
            return start <= at <= end and obs.index(label) > obs.index(self.after)
        if self.to == 'human':
            found = [f"alert {a['title']!r}" for a in obs.alerts
                     if inside(a['label'], a['at']) and names_it(a['title'] + ' ' + a['body'])]
            found += [f"strip {s['text']!r}" for s in obs.strip if s['tone'] == 'problem' and inside(s['label'], s['at'])
                      and names_it(s['text'] + ' ' + s['detail'])]
        else:  # an agent is told only by an escalation that reached it (a turn started with it)
            found = [f'escalation to the {d.to}' for d in obs.deliveries if d.to == self.to and d.confirmed
                     and inside(d.label, d.at) and any(names_it(text) for text in d.matching('escalation'))]
        if self.happened:
            return [] if found else [f'{self}: nothing reached the {self.to} naming the {self.holder} and #{number}']
        return [f'{self}: {found}'] if found else []


@dataclass(frozen=True)
class ReminderHolds:
    """The first delivery to `to` holding `marker` (or of `kind`, after event `after`) carries a reminder of what the
    receiver holds, naming exactly the work items whose bodies hold `items` (markers)."""
    to: str
    items: tuple
    marker: str = None
    kind: str = None
    after: str = None

    def check(self, obs):
        found = [d for d in obs.deliveries if d.to == self.to and (self.marker is None or obs.resolve(self.marker) in d.text)
                 and (self.kind is None or d.kind == self.kind)
                 and (self.after is None or obs.index(d.label) > obs.index(self.after))]
        if not found:
            return [f'{self}: no such delivery to the {self.to}']
        want = sorted(obs.number(m) for m in self.items)
        named = found[0].holds_named
        if named is None:
            return [f'{self}: that delivery carries no reminder of what the {self.to} holds']
        return [] if sorted(named) == want else [f'{self}: the reminder names {sorted(named)}, the {self.to} holds {want}']


@dataclass(frozen=True)
class Drafts:
    """The held replies of `role` that the engine keeps as unresolved match these markers one to one: each draft
    holds exactly one of the markers, and each marker is in exactly one draft. An engine that keeps no draft state
    fails this."""
    role: str
    unresolved: tuple

    def check(self, obs):
        if obs.drafts is None:
            return [f'{self}: the engine keeps no state for held replies, so none can be recovered']
        kept = [d['text'] for d in obs.drafts if d['role'] == self.role]
        holds = [{m for m in self.unresolved if _has_marker(text, m)} for text in kept]
        one_to_one = (len(kept) == len(self.unresolved) and all(len(found) == 1 for found in holds)
                      and set().union(*holds) == set(self.unresolved))
        return [] if one_to_one else [f'{self}: the engine keeps {kept!r}']


def _has_marker(text, marker):
    """The marker as a word of its own (MARK-DB is not in MARK-DB-FIXED)."""
    return re.search(re.escape(marker) + r'(?![\w-])', text) is not None


@dataclass(frozen=True)
class NoDraftState:
    """The engine keeps no state for held replies (today's engines): nothing names a held draft or resolves it."""

    def check(self, obs):
        return [] if obs.drafts is None else [f'{self}: the engine keeps {obs.drafts!r}']


@dataclass(frozen=True)
class Count:
    """The marker reaches `to` in exactly `times` deliveries that started a turn (no loss, no duplicate)."""
    to: str
    marker: str
    times: int = 1

    def check(self, obs):
        found = [d.seq for d in obs.deliveries if d.confirmed and d.to == self.to and obs.resolve(self.marker) in d.text]
        return [] if len(found) == self.times else [f'{self}: in deliveries {found}']


@dataclass(frozen=True)
class Deliveries:
    """Exactly `times` texts were typed to `to` (whether or not a turn started) after event `after` and no later than
    event `by`; of that kind and from that sender when given. For what the relay itself says, whose words are not the
    contract: a notice it must send once, and nothing more for repeats of what caused it. A typing that carries several
    messages counts once, when any of them is of that kind and sender."""
    to: str
    times: int
    kind: str = None
    sender: str = None
    after: str = None
    by: str = None

    def check(self, obs):
        found = [d for d in obs.deliveries if d.to == self.to and d.matching(self.kind, self.sender)
                 and _window(obs, d, self.after, self.by)]
        if len(found) == self.times:
            return []
        return [f'{self}: {len(found)}: {_show(type(obs)(obs.engine, deliveries=found, labels=obs.labels), self.to)}']


@dataclass(frozen=True)
class Life:
    """The relay's state at the end: 'running', 'paused', 'waiting' or 'stopped'."""
    value: str

    def check(self, obs):
        return [] if obs.life == self.value else [f'{self}: it is {obs.life!r}']


@dataclass(frozen=True)
class Selected:
    """Just after event `at`, the message holding the marker was waiting for `to` and had not been typed to it; on an
    engine that selects mail ahead of typing, it had also been selected (the window a withdrawal must cover)."""
    to: str
    marker: str
    at: str

    def check(self, obs):
        problems = [f'{self}: it was typed in delivery {d.seq}' for d in obs.deliveries
                    if d.to == self.to and obs.resolve(self.marker) in d.text and obs.index(d.label) <= obs.index(self.at)]
        if obs.selects_ahead and not any(s['label'] == self.at and s['role'] == self.to and obs.resolve(self.marker) in s['text']
                                         for s in obs.selected):
            problems.append(f'{self}: the engine selects ahead, and it had not selected it')
        return problems


@dataclass(frozen=True)
class Exactly:
    """After event `after`, the deliveries that reached `to` were exactly these messages: one delivery record per marker,
    each holding its own marker and no other. A delivery holding none of them, or two of them merged into one message,
    fails. A delivery that types several messages, each under its own bracket, counts each message as its own record."""
    to: str
    markers: tuple
    after: str

    def check(self, obs):
        found = [(d.seq, text) for d in obs.deliveries
                 if d.to == self.to and d.confirmed and obs.index(d.label) > obs.index(self.after) for _, _, text in d.units()]
        problems = []
        for seq, text in found:
            held = [m for m in self.markers if obs.resolve(m) in text]
            if len(held) != 1:
                what = 'none of them' if not held else f'{len(held)} of them merged ({", ".join(held)})'
                problems.append(f'{self}: a message in delivery {seq} carries {what}: {" ".join(text.split())[:90]!r}')
        for marker in self.markers:
            count = sum(1 for _, text in found if obs.resolve(marker) in text)
            if count != 1:
                problems.append(f'{self}: {marker} came in {count} messages')
        return problems


@dataclass(frozen=True)
class Rungs:
    """The quiet ladder for the item holding `about` asked these recipients, in this order (more may follow), and no
    rung's text holds a forbidden marker, or a marker allowed only to another recipient. allowed: ((role, markers),):
    a part that role may be quoted. A rung that states only facts passes."""
    about: str
    sequence: tuple
    forbidden: tuple = ()
    allowed: tuple = ()

    def check(self, obs):
        number = obs.number(self.about)
        rungs = [r for r in obs.rungs if r['item'] == number]
        problems = []
        if tuple(r['to'] for r in rungs[:len(self.sequence)]) != tuple(self.sequence):
            problems.append(f'{self}: the rungs went to {[r["to"] for r in rungs]}')
        for index, rung in enumerate(rungs):
            bad = [m for m in self.forbidden if _has_marker(rung['text'], m)]
            bad += [m for role, markers in self.allowed if role != rung['to'] for m in markers if _has_marker(rung['text'], m)]
            if bad:
                problems.append(f'rung {index + 1} (to the {rung["to"]}, during {rung["label"]}) quotes {bad}')
        return problems


CHECKS = (Got, NeverGot, FirstOf, NoDelivery, Count, Deliveries, Exactly, Selected, Settled, NotSettledBy, Outcome,
          NoOutcome, Work, Hidden, Refused, QuestionAnswer, Escalated, ReminderHolds, Rungs, Drafts, NoDraftState, Life)


# --- a scenario -----------------------------------------------------------------------------------------------------

# The words agents write in a scenario's texts. An engine runs only the vocabularies it reads.
VOCABULARIES = {
    'plain': "today's pair: plain text goes to the other agent; PAIR-SEND:, PAIR-WAIT, PAIR-ASK, PAIR-NOW, PAIR-STUCK, "
             'PAIR-DONE on the last line',
    'addressed': "today's four (and the next engine for both shapes): one part per receiver under PAIR-REQUEST, "
                 'PAIR-REPLY, PAIR-FYI, PAIR-NOTE ... headers, --- between parts',
}


@dataclass(frozen=True)
class Scenario:
    """One case. expected: the correct outcome, written by hand from the audit (never from the code under test).
    legacy_observed: what today's code does, recorded by running it, when that differs; then known_fault says why
    and the expected checks run as an expected failure against today's engines. history: a sequence today's engines
    were seen to produce, kept as a regression fixture for them only; it is not a contract for any engine."""
    name: str
    shape: str                    # a topology name: 'pair', 'four', or a synthetic one
    title: str
    events: tuple
    expected: tuple
    finding: str = ''             # 'audit 1', 'small: question id', 'fault: repairs behind mail', 'basic'
    legacy_observed: tuple = None
    known_fault: str = ''
    history: tuple = None
    task: str = 'Build the loader.'
    names: tuple = None           # ((role, pane name), ...) when not the default Agent 1..n in order
    models: tuple = None          # ((role, model), ...)
    protocol: int = None          # four agents: the protocol number saved in the relay's config
    ready: bool = True            # every member answers its brief with READY before the events
    agents: tuple = ()            # ((role, mode), ...) starting behaviours, as Behave
    words: str = None             # the vocabulary of the agents' texts, see VOCABULARIES; None: the shape's own today

    @property
    def vocabulary(self):
        return self.words or ('plain' if self.shape == 'pair' else 'addressed')

    def label_of(self, index):
        return self.events[index].label or f'#{index}'

    @property
    def labels(self):
        return [self.label_of(i) for i in range(len(self.events))]


def run_checks(checks, obs):
    """Every problem of every check, each prefixed with its check."""
    problems = []
    for check in checks:
        problems += check.check(obs)
    return problems
