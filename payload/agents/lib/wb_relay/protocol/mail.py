"""Mail: queueing a message, opening and closing work items, and choosing what is typed to an agent next.

Dispatch decides at typing time, from the state as it is then (round 1, finding 4): a request withdrawn or closed
before it was typed is dropped, never typed. A held reply's repair note goes first, then the relay's notes about work
in hand (a reconcile, a retry, a withdrawal), then ordinary mail by age. Mail that waits for a busy agent goes as one
bounded, ordered batch, each message under its own bracket, with at most one message that expects a reply, so no
message replaces or hides another (round 1, Fix 3). The reminder owed after a compaction and the relay's remarks are
rendered at dispatch from the state then, and are consumed only once a turn starts with the delivery (finding 8).

A delivery is attempted when typed, started when a turn begins with it, answered when that turn ends. A turn
settles only the delivery that started it."""
from . import footer, notes, receipt, requests
from .types import EXPECTS_REPLY, PRIORITY, Delivery, Item, Message

BATCH, BATCH_CHARS = 6, 12000
ABOUT_WORK = ('check-in', 'wake', 'escalation', 'retry', 'reconcile')


def queue(st, to, sender, kind, body, now, about=None, how=None, urgent=False, draft=None, state='queued', what=None,
          not_before=None, pause=None):
    message = Message(st.next('message'), to, sender, kind, body, about,
                      notes.what(kind, about, how, urgent) if what is None else what, state, now, urgent, draft, not_before,
                      pause)
    st.messages[message.id] = message
    return message


def open_item(st, kind, issuer, holder, body, now, parent=None, estimate=None):
    number = st.next('item')
    st.items[number] = Item(number, kind, issuer, holder, body, parent, opened=now, estimate=estimate)
    return st.items[number]


def close_item(st, number, state, now):
    """An item is answered, accepted, withdrawn or superseded: nothing about it is pending any more."""
    item = st.items[number]
    if item.state != 'open':
        return
    item.state, item.closed = state, now
    st.incidents.pop(number, None)
    for key in [key for key, timer in st.timers.items() if timer.item == number]:
        del st.timers[key]
    for message in st.messages.values():
        if message.about == number and message.state == 'queued' and message.kind in ABOUT_WORK:
            message.state = 'dropped'


def stop(st, reason, now, text='', role=None):
    """The relay ends: what it leaves undone goes into the human's notes first, then queued mail is dropped. Stopped as
    stuck, each blocking question never answered goes beside it, in the asker's words (they were for the human)."""
    left = notes.left_open(st)
    if left:
        st.notes.append((now, 'relay', 'left open', left))
    for failed, failure in sorted(st.failures.items()):   # never recovered (comeback.py): the human hears of it
        st.notes.append((now, failed, 'left open', notes.failed_left(failed, failure)))
    st.failures.clear()
    if reason == 'stuck':
        for q in sorted(st.questions.values(), key=lambda q: q.id):
            if q.blocking and q.state in ('open', 'expired'):
                st.notes.append((now, q.role, 'question', f'Question #{q.id}, never answered: {q.text}'))
    st.life, st.end_reason = 'stopped', reason
    for message in st.messages.values():
        if message.state == 'queued':
            message.state = 'dropped'
    st.timers.clear()
    st.incidents.clear()
    if text:
        st.notes.append((now, role or 'relay', 'summary', text))


def in_flight(st, role):
    return [d for d in st.deliveries.values() if d.to == role and d.state in ('attempted', 'started')]


def select(st, role, now):
    """The next batch for this agent, revalidated now. A remark not due yet rides along with other mail; alone, it
    waits for its time."""
    waiting = []
    for message in sorted((m for m in st.messages.values() if m.to == role and m.state == 'queued'), key=lambda m: m.id):
        item = st.items.get(message.about) if message.about else None
        if message.kind in ('request', 'plan') and item and item.state != 'open':
            message.state = 'dropped'  # withdrawn or closed before it was typed
            continue
        if message.question is not None and not typable(st, message):
            continue   # a timeout notice that no longer applies, or held back behind a blocking notice (questions.py)
        waiting.append(message)
    if st.life == 'paused':
        waiting = [m for m in waiting if eligible_paused(st, role, m)]
    if all(m.not_before is not None and m.not_before > now for m in waiting):
        return []
    waiting.sort(key=lambda m: (0 if m.kind == 'brief' else PRIORITY.get(m.kind, 1 if m.urgent else 2), m.id))
    batch, expects, size = [], False, 0
    for message in waiting:
        if message.kind == 'brief' or (batch and batch[0].kind == 'brief'):
            return batch or [message]
        if receipt.expects(message):
            if expects:
                break
            expects = True
        if batch and (len(batch) >= BATCH or size + len(message.body) > BATCH_CHARS):
            break
        batch.append(message)
        size += len(message.body)
    return batch


def typable(st, message):
    from .questions import typable as check   # here: questions reaches this module
    return check(st, message)


def eligible_paused(st, role, message):
    """What a paused relay may type (decision: a-paused-relay-types-its-checkpoint): the checkpoint of the current
    pause, and the brief of a member still being set up. Every other message, a brief queued again by a compaction, a
    clear or a retry included, waits in the saved state for Resume."""
    if message.kind == 'checkpoint':
        return message.pause == (st.pause or {}).get('number')
    return message.kind == 'brief' and role not in st.ready


def waiting(st, role, now):
    """The mail from a member or the human that waits for this one, counted for the person (decision:
    mail-that-waits-is-shown), read only: never through select, which drops what is withdrawn. 'queued' is mail not
    typed yet that could be typed, a pause aside (closed work and a remark not yet due are left out); 'paused' says
    how much of it waits for Resume; 'attempted' is mail typed whose turn has not started. A message counts once."""
    real = lambda m: (m.sender in st.members or m.sender == 'human') and m.kind != 'brief'
    queued = []
    for message in st.messages.values():
        if message.to != role or message.state != 'queued' or not real(message):
            continue
        item = st.items.get(message.about) if message.about else None
        if message.kind in ('request', 'plan') and item and item.state != 'open':
            continue
        if message.not_before is not None and message.not_before > now:
            continue
        queued.append(message)
    typed = {m for d in st.deliveries.values() if d.to == role and d.state == 'attempted' for m in d.messages}
    attempted = [st.messages[m] for m in sorted(typed) if m in st.messages and real(st.messages[m])]
    held = st.life == 'paused' and [m for m in queued if not eligible_paused(st, role, m)]
    kinds = {}
    for message in queued:
        kinds[message.kind] = kinds.get(message.kind, 0) + 1
    return {'queued': len(queued), 'paused': len(held or ()), 'attempted': len(attempted), 'kinds': kinds}


def dispatch(st, topo, role, now, big, folder, behind=None):
    """The Delivery to type to this agent now, or None (one at a time; nothing after the end; nothing while its
    typing is paused because its brief started no turn after the one repeat)."""
    if st.life == 'stopped' or in_flight(st, role) or role in st.brief_paused:
        return None
    from .finish import stale_reminders   # here: finish reaches this module
    stale_reminders(st, topo)
    batch = select(st, role, now)
    if not batch:
        return None
    text = '\n\n'.join(notes.bracket(st, m) + '\n\n' + m.body for m in batch)
    prefaces, holds = tuple(st.prefaces.get(role, ())), None
    if batch[0].kind == 'checkpoint':
        # Bare: its bracket and body only. Prefaces, a resume remark, a compaction reminder, the count of waiting mail
        # and the footer stay owed for the first delivery after Resume.
        prefaces = ()
    elif batch[0].kind == 'brief':
        prefaces = ()
        if st.life != 'setup':
            had, ahead = receipt.split(st, requests.held(st, role), batch)
            holds = tuple(i.number for i in had)
            way = f' Not yet with you: {", ".join(f"#{i.number}" for i in ahead)}.' if ahead else ''
            text += f'\n\n(You hold: {", ".join(f"#{n}" for n in holds) or "nothing"}.{way})'
    else:
        from .comeback import rendered   # here: comeback reaches this module
        again = rendered(st, role, batch)
        prefaces += (again,) if again else ()
        if prefaces:
            text += '\n\n' + '\n'.join(f'(Relay: {p})' for p in prefaces)
        if role in st.remind:
            had, ahead = receipt.split(st, requests.held(st, role), batch)
            holds = tuple(i.number for i in had)
            words = (receipt.reminder(topo, role, had, ahead, folder, small=not big) if receipt.applies(st)
                     else notes.reminder(topo, role, holds, folder, small=not big))
            text += f'\n\n[relay → {role}] ' + words
    bare = batch[0].kind in ('brief', 'checkpoint')
    left = sum(1 for m in st.messages.values() if m.to == role and m.state == 'queued' and m not in batch
               and (m.question is None or typable(st, m)))
    if left and not bare:
        text += f'\n\n({left} more wait for you; they come after this.)'
    line = footer.footer(st, topo, role, batch, big, lambda r: requests.held(st, r)) if not bare else ''
    if line:
        hint = footer.still_queued(st, role, batch, behind, now)
        text += f'\n\n[relay → {role}] {line}' + (f' {hint}' if hint else '')
    for message in batch:
        message.state = 'typed'
        incident = st.incidents.get(message.about) if message.kind == 'check-in' else None
        if incident:
            incident.attempts += 1  # the ladder counts check-ins typed, never ones only queued
    delivery = Delivery(st.next('delivery'), role, tuple(m.id for m in batch), text, now, prefaces=prefaces,
                        reminder=holds is not None and batch[0].kind != 'brief', holds=holds)
    st.deliveries[delivery.id] = delivery
    return delivery


def urgent(st, role, now):
    """Urgent mail (PAIR-NOW) to type into this agent's running turn, as a Delivery, or None. Only into a turn that is
    positively the relay's, with a single claimed attempt: exactly one delivery in flight to the agent, and a turn
    started with it. Otherwise the urgent mail waits, first in line for the next delivery (PRIORITY)."""
    flight = in_flight(st, role)
    if st.life != 'running' or len(flight) != 1 or flight[0].state != 'started':
        return None
    batch = [m for m in sorted(st.messages.values(), key=lambda m: m.id)
             if m.to == role and m.state == 'queued' and m.urgent][:BATCH]
    if not batch:
        return None
    text = '\n\n'.join(notes.bracket(st, m) + '\n\n' + m.body for m in batch) + f'\n\n[relay → {role}] {notes.URGENT}'
    for message in batch:
        message.state = 'typed'
    delivery = Delivery(st.next('delivery'), role, tuple(m.id for m in batch), text, now, within=flight[0].id)
    st.deliveries[delivery.id] = delivery
    return delivery


def taken(st, delivery):
    """Urgent mail typed into a running turn was read there; False when it is not such a delivery or not waiting."""
    if delivery.within is None or delivery.state != 'attempted':
        return False
    delivery.state = 'received'
    for message in messages(st, delivery):
        message.state = 'received'
    return True


def unread_within(st, host):
    """Urgent mail typed into the turn that host started and never reported read."""
    return [d for d in st.deliveries.values() if d.within == host.id and d.state == 'attempted']


def untype(st, delivery):
    """A typed delivery the transport proves never reached the agent: it is forgotten, its messages wait again with
    their place in line (they keep their ids), and a check-in in it no longer counts as typed."""
    del st.deliveries[delivery.id]
    for message in messages(st, delivery):
        if message.state == 'typed':
            message.state = 'queued'
        incident = st.incidents.get(message.about) if message.kind == 'check-in' else None
        if incident and incident.attempts:
            incident.attempts -= 1


def started(st, delivery, now):
    """A turn began with this delivery: it reached the agent. A brief in it ends that handshake's repeats."""
    delivery.state = 'started'
    if any(m.kind == 'brief' for m in messages(st, delivery)):
        st.brief_tries.pop(delivery.to, None)
        st.brief_paused.discard(delivery.to)
    for message in messages(st, delivery):
        message.state = 'received'
        item = st.items.get(message.about) if message.about else None
        if item and message.kind in EXPECTS_REPLY and item.delivered is None:
            item.delivered = item.progress = now  # the alarm's clock starts when the work reaches its holder
        elif item and receipt.restates(message) and item.delivered is None and item.holder == delivery.to:
            receipt.received(st, message, item, now)
        if item and item.state == 'open' and message.kind == 'fyi' and message.sender == item.holder \
                and message.to == item.issuer:
            words = ' '.join(message.body.lower().split())  # a new report reached its reader (unattended.py)
            if words and words != item.report:
                item.report, item.progress, item.wakes = words, now, 0
        incident = st.incidents.get(message.about) if message.kind == 'check-in' else None
        if incident:
            incident.received += 1
    if delivery.prefaces:
        st.prefaces[delivery.to] = [p for p in st.prefaces.get(delivery.to, []) if p not in delivery.prefaces]
        if any(p.startswith(notes.RESUMED) for p in delivery.prefaces):
            st.resumes.pop(delivery.to, None)   # its one resume remark reached it (comeback.remark)
    if delivery.reminder:
        st.remind.discard(delivery.to)


def answered(st, delivery):
    delivery.state = 'answered'
    for message in messages(st, delivery):
        message.state = 'answered'


def messages(st, delivery):
    return [st.messages[i] for i in delivery.messages]


def bound(st, delivery):
    """The item a turn that this delivery started is about: its message that expects a reply, else the item a relay
    note about work names."""
    found = messages(st, delivery) if delivery else []
    for wanted in (receipt.expects, lambda m: m.kind in ABOUT_WORK + ('cancel',)):
        for message in found:
            if wanted(message) and message.about in st.items:
                return st.items[message.about]
    return None


def repair_draft(st, delivery):
    """The one draft whose repair note this delivery carried, or None."""
    drafts = [m.draft for m in messages(st, delivery) if m.kind == 'repair'] if delivery else []
    return drafts[0] if len(drafts) == 1 else None
