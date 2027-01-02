"""When something goes wrong: held replies, deliveries that may not have arrived, turns that stopped, holders nobody
moves, and loops.

Drafts (finding 7): a held reply is a draft with an id and stable fault codes; its repair note goes first in line and
names the draft, what was held and the exact fix. It stays unresolved until it is resent (the valid reply to its note
that carries its words, or PAIR-DRAFT D3 above a fixed reply) or dropped (PAIR-DRAFT D3 drop); another success, and an
ID with nothing under it, resolve nothing.

Deliveries (finding 1): a typed message whose turn never started is uncertain; one whose turn stopped on an error is interrupted.
Neither is typed again, and neither blocks the inbox. Its item stays open and visible: after a retry, or once the human's own
turn with that agent is over, the agent is asked about the identified item. A later turn settles only the delivery that started it.

The ladder (findings 2 and 5, round 2 D4): an open item is covered while its holder works, a delivery to it is in
flight, a wait or a retry on it is pending, work below it is open, or its holder waits for the human (a blocking
question not expired). Queued or uncertain mail is no cover. Otherwise the holder is asked twice, each lead above it
once, then the human; while any blocking question is open and not expired, that last rung waits (unattended.py). An
escalation states the item, holder, time and check-ins; it may quote only a part the holder addressed to that reader
on that item and that reached it. The loop notice states facts only."""
import difflib
import re

from . import account, answers, mail, notes, receipt, requests, unattended
from .topology import HUMAN
from .types import MINUTE, WORK_KINDS, Draft, Effect, Incident, Timer

STEP = 5 * MINUTE
QUIET = 1 * MINUTE  # a reconcile note waits this long for other mail to ride on
MAX_REPAIRS = 3     # notes in a row for the same fault; after that the ladder takes over
LOOP_REPEATS = 3
QUOTE = 160


# --- drafts --------------------------------------------------------------------------------------------------------------
def hold(st, topo, role, text, faults, parts, now, preamble=''):
    """A reply with a fault becomes a draft, and its author gets a note on it. A reply of nothing but PAIR-DRAFT lines
    naming open drafts of its author (an empty retry) is held under the first draft it names: no second draft holds
    it, and that draft keeps its own text. A held reply that names open drafts besides is a new draft, and its note
    names them all, so resending it resends them (decision: relay-texts-v4-0-4)."""
    named = list(dict.fromkeys(d for p in parts if p.word == 'DRAFT' and not p.drop for d in p.drafts
                               if d in st.drafts and st.drafts[d].role == role and st.drafts[d].state == 'open'))
    again = bool(named) and not preamble.strip() and all(p.word == 'DRAFT' and not p.body.strip() for p in parts)
    if again:
        draft, ids = st.drafts[named[0]], named
        draft.codes = tuple(dict.fromkeys(draft.codes + tuple(f.code for f in faults)))
        for message in st.messages.values():  # one note on a draft waits at a time: this one replaces the queued one
            if message.kind == 'repair' and message.draft == draft.id and message.state == 'queued':
                message.state = 'dropped'
    else:
        draft = Draft(f"D{st.next('draft')}", role, text, tuple(f.code for f in faults), now)
        st.drafts[draft.id] = draft
        ids = named + [draft.id]
        draft.conflict = answers.conflict_of(faults, parts, preamble, named)
    purpose = receipt.sole_purpose(draft, faults, parts, preamble)   # revision 6: what the draft is good for
    if purpose and (purpose == 'drop' or st.items[faults[0].unseen].state != 'open'):
        draft.state = 'dropped'
    elif purpose:
        draft.waits_on = faults[0].unseen
    code, count = st.repairs.get(role, (None, 0))
    count = count + 1 if code == faults[0].code else 1
    st.repairs[role] = (faults[0].code, count)
    if count <= MAX_REPAIRS:   # the last note says so; a later hold on the same fault stays silent, still a draft
        text = notes.repair(draft, faults, parts, ids, again, topo.children(role) or topo.partners(role))
        mail.queue(st, role, 'relay', 'repair', text + (' ' + notes.LAST_REPAIR if count == MAX_REPAIRS else ''), now,
                   draft=draft.id)
    return [Effect('held', role, '; '.join(f.detail for f in faults))]


def loose(st, topo, role, text, now):
    """A hub's text with no header, above the word count: it reached nobody, as any headerless text does, and the
    hub is asked who it was for, with a draft to send it on as it is. The count changes only that prompt."""
    draft = Draft(f"D{st.next('draft')}", role, text, ('no-header',), now, loose=True)
    st.drafts[draft.id] = draft
    mail.queue(st, role, 'relay', 'repair', notes.loose(draft, topo.children(role) or topo.partners(role)), now, draft=draft.id)
    return [Effect('quiet', role, f'no header: it reached nobody; asked who it was for ({draft.id})')]


def corrects(draft, bodies):
    """Whether text sent in reply to a draft's note is that draft corrected: some part carries the draft's words
    (contained in them, containing them, or nearly the same). Another success is no evidence about the draft."""
    lines = draft.text.lower().split('\n')
    if 'ask-line' in draft.codes:   # revision 6: the question stands on its header's own line
        lines = [re.sub(r'^\W*pair[-_]ask\b[*_`]*', '', line) for line in lines]
    held = ' '.join(line for line in lines if not line.strip().startswith(('pair-', 'pair_')) and line.strip() != '---')
    held = ' '.join(held.split())
    for body in [*bodies, ' '.join(bodies)] if len(bodies) > 1 else bodies:   # the parts alone, then together
        sent = ' '.join(body.lower().split())
        if len(sent) >= 8 and held and (sent in held or held in sent or similar(sent, held, 0.6)):
            return True
    return False


def resolve(st, ids, state):
    for draft_id in ids:
        if draft_id in st.drafts and st.drafts[draft_id].state == 'open':
            st.drafts[draft_id].state = state
    for message in st.messages.values():
        if message.kind == 'repair' and message.draft in ids and message.state == 'queued':
            message.state = 'dropped'


# --- deliveries that went wrong --------------------------------------------------------------------------------------------
def uncertain(st, topo, delivery, now):
    """The delivery started no turn, or is urgent mail never confirmed read: it is not typed again; the inbox is free;
    for an agent's mail the receiver's lead is told once (the human, for the top)."""
    delivery.state = 'uncertain'
    out = [Effect('uncertain', delivery.to, notes.UNCONFIRMED if delivery.within is not None else
                  f'a message to the {delivery.to} started no turn', tone='problem')]
    for message in mail.messages(st, delivery):
        message.state = 'uncertain'
        if message.sender not in st.members or ('uncertain', message.id) in st.told:
            continue
        st.told.add(('uncertain', message.id))
        item = st.items.get(message.about) if message.about else None
        lead = topo.lead(message.to)
        if lead:  # about no item: the note is about the receiver, not about the item's holder
            mail.queue(st, lead, 'relay', 'escalation', notes.uncertain(st, message, item, delivery.within), now,
                       what=f'about the {message.to}')
        else:
            out.append(Effect('alert', message.to, notes.uncertain(st, message, item, delivery.within), item=message.about, tone='problem'))
    return out


def interrupted(st, topo, role, delivery, now, error, retry_at):
    """The agent's turn stopped on an API error. A retry is cover until it is due; then the agent is asked to carry on
    with the item that turn was about. With no retry (an error waiting cannot cure, or the waits ran out), and for any
    turn its brief started before the relay runs, the failure is remembered (comeback.py) until Resume, Try again or
    the human's own turn with the member recovers it."""
    item = mail.bound(st, delivery) if delivery else None
    if delivery:
        delivery.state = 'interrupted'
        for message in mail.messages(st, delivery):
            message.state = 'interrupted'
        if role == topo.top and st.rules >= 11:
            account.stopped_with(st, delivery)
    on = f' on {notes.label(item)}' if item else ''
    number = item.number if item else None
    if retry_at is None or st.life == 'setup':
        from .comeback import record   # here: comeback reaches this module
        record(st, role, delivery, item, error, now)
        if st.life == 'setup':
            return [Effect('failed', role, f'its turn with the relay brief stopped on an error ({error}) · fix the '
                           'cause, then Resume, or talk to it in its pane', tone='problem')]
        return [Effect('failed', role, f'its turn{on} stopped on an error ({error}) that waiting cannot cure · fix '
                       'the cause, then Try again, or talk to it in its pane', item=number, tone='problem')]
    st.timers[(role, 'retry')] = Timer(role, number or 0, retry_at, error, kind='retry')
    return [Effect('error', role, f"the {role}'s turn{on} stopped on an error ({error}); it is tried again later",
                   item=number, tone='problem')]


def taken_over(st, topo, role, now, why):
    """The agent's pane started a turn that is not the relay's (the human typed to it, or its conversation was
    cleared): a delivery in flight to it is never settled by that turn. One whose own turn had started is interrupted;
    one typed whose turn never started stays uncertain (no identity, no receipt)."""
    out = []
    for delivery in mail.in_flight(st, role):  # states are read as each is reached: interrupt() may settle the next
        if delivery.state == 'started':
            out += interrupt(st, topo, delivery, now, why)
        elif delivery.state == 'attempted':
            out += uncertain(st, topo, delivery, now)
    return out


def interrupt(st, topo, delivery, now, why):
    """A started delivery whose turn ended without its end being seen: interrupted, never settled, its item still open.
    Urgent mail typed into that turn and never reported read is uncertain."""
    out = [e for unread in mail.unread_within(st, delivery) for e in uncertain(st, topo, unread, now)]
    if delivery.to == topo.top and st.finish:
        from .finish import cancel   # here: finish reaches mail, which reaches this module
        cancel(st, delivery.to)      # its turn interrupted: the ending it asked for is no longer its decision
    delivery.state, delivery.why = 'interrupted', why
    for message in mail.messages(st, delivery):
        message.state = 'interrupted'
    return out + [Effect('interrupted', delivery.to, f'its relay turn ended unanswered: {why}')]


def human_done(st, topo, role, now):
    """The human's own turn with this agent is over: a retry no longer waits, its failure record is used up, and each
    interrupted item is raised by number: with its holder as still its own, with a lead as a fresh escalation about
    the holder (comeback.recover, the rule Resume shares). Alone, the note waits a quiet minute (the human may still be
    there)."""
    from .comeback import recover   # here: comeback reaches this module
    out = recover(st, topo, role, now, not_before=now + QUIET)[0]
    account.ended(st, topo, role)   # after the note is marked: it keeps what it names
    return out


# --- time ---------------------------------------------------------------------------------------------------------------------
def timers_due(st, topo, now, busy):
    out = []
    for key, timer in sorted(st.timers.items(), key=lambda kv: kv[1].due):
        if timer.due > now or busy.get(timer.role):
            continue
        del st.timers[key]
        item = st.items.get(timer.item) if timer.item else None
        if timer.kind == 'retry':
            account.retry(st, topo, timer.role, timer.reason, now, about=timer.item or None)
        else:
            reason = timer.reason or 'your job'
            end = '' if reason.rstrip().endswith(('.', '?', '!')) else '.'   # one full stop, never two
            tag = f'your PAIR-WAIT is over for #{item.number}' if item and st.rules >= 10 else None
            mail.queue(st, timer.role, 'relay', 'wake', f'Your PAIR-WAIT is over: {reason}{end}', now,
                       about=item.number if item else None, what=tag)
        out.append(Effect('wake' if timer.kind == 'wait' else 'retry', timer.role, item=timer.item or None))
    return out


def covered(st, topo, item, busy):
    holder = item.holder
    return bool(holder in st.out or busy.get(holder) or mail.in_flight(st, holder) or (holder, item.number) in st.timers
                or (holder, 'retry') in st.timers
                or ((holder, 0) in st.timers and len(requests.held(st, holder)) == 1 and not receipt.unreceived(st, item))
                or requests.issued(st, holder, parent=item.number)
                or any(q.role == holder and q.blocking and q.state == 'open' for q in st.questions.values()))


def ladder(st, topo, now, busy, shutdown_on):
    out, handled = [], set()
    for item in sorted((i for i in st.items.values() if i.state == 'open'), key=lambda i: i.number):
        if st.life != 'running':
            break  # the last rung stopped the relay
        incident = st.incidents.get(item.number)
        if covered(st, topo, item, busy):
            if incident:
                incident.acted = now
            continue
        if item.holder in handled:
            continue  # one check-in per agent at a time: its oldest stalled item first
        handled.add(item.holder)
        if not incident:
            st.incidents[item.number] = Incident(item.number, item.holder, now, now)
        elif now - incident.acted >= STEP:
            out += climb(st, topo, item, incident, now, shutdown_on)
    return out


def climb(st, topo, item, incident, now, shutdown_on):
    chain, minutes = topo.levels(item.holder), int((now - incident.since) // MINUTE)
    if incident.stage >= len(chain):
        return []  # the human already knows
    target = chain[incident.stage]
    if unattended.rung_waits(st, topo, item, incident, target):
        incident.acted = now  # the human or a lead cannot be asked yet: the stop as stuck waits with it
        return []
    incident.stage, incident.acted = incident.stage + 1, now
    if target == item.holder:  # counted as an attempt when it is typed (mail.dispatch), not here
        words = receipt.checkin_unseen(item) if receipt.untyped(st, item) else notes.checkin(item, incident.stage - 1, minutes)
        mail.queue(st, target, 'relay', 'check-in', words, now, about=item.number)
        return [Effect('check-in', target, f'quiet for {minutes} minutes with #{item.number} open', item=item.number)]
    if target == HUMAN:
        # The last rung: the human is told and the relay stops as stuck, what is left going into the notes first. The
        # PC powers off only by the runtime's own shutdown opt-in and its gates.
        why = 'nobody it reports to could move it' if topo.lead(item.holder) else 'its check-ins did not move it'
        text = notes.alert(item, item.holder, minutes, why)
        mail.stop(st, 'stuck', now, text)
        return [Effect('alert', item.holder, text, item=item.number, tone='problem'),
                Effect('stopped', item.holder, 'stuck: nobody could move ' + notes.label(item)
                       + (', and the PC is set to shut down' if shutdown_on else ''), tone='problem')]
    body = notes.escalation(st, item, minutes, incident.attempts, incident.received, quote(st, item, target))
    mail.queue(st, target, 'relay', 'escalation', body, now, about=item.number, what=f'about the {item.holder}')
    return [Effect('lead told', target, f'the {item.holder} has not moved #{item.number} for {minutes} minutes',
                   item=item.number, tone='problem')]


def quote(st, item, reader):
    """D4: the latest part the holder addressed to this reader, on this item, that reached it; else nothing."""
    found = [m for m in st.messages.values() if m.sender == item.holder and m.to == reader and m.about == item.number
             and m.kind in WORK_KINDS and m.state in ('received', 'answered')]
    if not found:
        return ''
    return notes.cut(max(found, key=lambda m: m.id).body, QUOTE)


# --- loops ---------------------------------------------------------------------------------------------------------------------
def similar(a, b, ratio=0.9):
    return bool(a and b) and difflib.SequenceMatcher(None, a, b).ratio() >= ratio


def loop(st, topo, sender, to, body, about, now):
    """(held, outcomes): whether this message repeats an exchange for the third time, so it is held, and the notice of
    it (facts only) to the top, or to the human when the top is one of the two."""
    mine = st.talk.setdefault((sender, to), [])
    mine.append(' '.join(body.lower().split())[:600])
    del mine[:-LOOP_REPEATS]
    back = st.talk.get((to, sender), [])
    if not (len(mine) >= LOOP_REPEATS and all(similar(mine[-1], other) for other in mine[:-1])
            and len(back) >= LOOP_REPEATS - 1 and similar(back[-1], back[-2])):
        return False, []
    link = frozenset((sender, to))
    if link in st.loops:
        return True, []
    st.loops.add(link)
    items = sorted({m.about for m in st.messages.values() if {m.sender, m.to} == set(link) and m.about} | ({about} - {None}))
    if topo.top in link:
        text = notes.loop(sender, to, LOOP_REPEATS, items[-2:])
        return True, [Effect('alert', sender, text, item=about, tone='problem')]
    # The top instructs the one of the two it is linked to, or the agent on its way to them (decision: relay-texts-v4-0-4).
    via = next((r for r in (sender, to) if topo.linked(topo.top, r)), None) or topo.path(topo.top, sender)
    text = notes.loop(sender, to, LOOP_REPEATS, items[-2:], via)
    mail.queue(st, topo.top, 'relay', 'escalation', text, now, about=about, what=f'about the {sender} and the {to}')
    return True, [Effect('loop', topo.top, text, item=about, tone='problem')]
