"""A relay that comes back (decision: relay-comes-back-v4-0-9): a turn that stopped on an error waiting cannot cure is
remembered, and Resume, or its Try again row in a running relay, recovers it; the clocks start again on a real unpause.

The failure record (State.failures, role -> plain dict, left out of a saved state while empty, so an older program reads
the state and drops it at its next save): the delivery, the item, the error, what that delivery was for, when, and how
many times the same work failed. One record per member; repeated failures of the same work stay one record. It is no
question, timer or pause: the relay keeps running and the ladder treats the item as before. It ends when its work is
recovered or closed, or the relay stops (mail.stop puts what is left into the human's notes first). A checkpoint, an
unrelated reply or a private exchange does not end it.

What a recovery queues, decided when it is made, from the state then:
  the member holds the item and it is open       the reconcile note ("#34 is still yours")
  the delivery told a lead about another's item  a fresh escalation about the present holder, never "still yours"
  the delivery was about no item                 the generic "Your last turn stopped on an error (...)" note
  the item closed, or a withdrawal or checkpoint nothing; the record is cleared
The same rule serves the end of the human's own turn with the member (recovery.human_done): every interruption it
covers is marked together, a note already waiting is reused, and an automatic retry of the same failure is cancelled.

From revision 11 the top's note also says what its stopped turns had and who is free (account.py)."""
from . import account, mail, notes, questions, receipt, recovery, requests
from .types import EXPECTS_REPLY, Effect, Incident

NOTHING = ('cancel', 'checkpoint')   # a delivery of only these kinds leaves nothing to recover


def purpose(st, role, delivery, item):
    """What the failed delivery was for: 'brief', 'none' (a withdrawal or a checkpoint), 'lead' (it told this member
    about another member's item), or 'work'."""
    kinds = {m.kind for m in mail.messages(st, delivery)} if delivery else set()
    if 'brief' in kinds:
        return 'brief'
    if kinds and kinds <= set(NOTHING):
        return 'none'
    return 'lead' if item is not None and item.holder != role else 'work'


def record(st, role, delivery, item, error, now):
    """A turn of role stopped on an error the relay does not retry by itself: its record, one per member."""
    why, number = purpose(st, role, delivery, item), item.number if item else None
    old = st.failures.get(role)
    same = bool(old) and old.get('item') == number and old.get('for') == why
    st.failures[role] = {'delivery': delivery.id if delivery else None, 'item': number, 'error': error, 'for': why,
                         'at': now, 'count': old['count'] + 1 if same else 1}


def waiting(st, topo):
    """The members a Try again would reach, in the shape's order: a failure record that still has something to do, or
    before the relay runs a brief that was lost (lost_briefs)."""
    if st.life == 'stopped':
        return []
    lost = lost_briefs(st, topo)
    return [r for r in topo.order if r in lost or r in st.out or (r in st.failures and _live(st, r, st.failures[r]))]


def lost_briefs(st, topo):
    """Before the relay runs: members not ready whose brief reached no turn that ended (interrupted, uncertain), with
    no brief waiting or in flight."""
    if st.life != 'setup':
        return []
    return [r for r in topo.order if r not in st.ready and not mail.in_flight(st, r)
            and not any(m.to == r and m.kind == 'brief' and m.state == 'queued' for m in st.messages.values())
            and any(d.to == r and d.state in ('interrupted', 'uncertain') for d in st.deliveries.values())]


def talked(relay, role, now, seen):
    """Before the relay runs, the end of the human's own turn with a member whose brief was lost sends that brief again,
    once (revision 9, decision: rules-revision-9). Only a turn whose start the relay saw as theirs (seen): one of unknown
    start may be the brief's own. Nothing else of the turn moves, and READY still joins only as the brief's own end."""
    st = relay.state
    if not seen or st.rules < 9 or st.life != 'setup' or role not in lost_briefs(st, relay.topo):
        return []
    st.failures.pop(role, None)
    relay.brief_again(role, now, human=True)
    return [Effect('private', role, 'its brief had not reached it, so it is sent again')]


def recover_all(relay, now, mid=()):
    """Resume and Try again: every member's recovery, a lost brief sent again once (Moves.brief_again, human=True).
    mid: members in the human's own turn now; theirs waits for its end. Returns (queued for, waiting for, items)."""
    st, queued, waits, items = relay.state, [], [], []
    lost = lost_briefs(st, relay.topo)
    st.out.clear()   # usage may be back, or was bought: everybody is typed to again (outage.py)
    for role in relay.topo.order:
        if role in mid and role in st.failures:
            waits.append(role)
            continue
        brief = role in lost
        if role in st.failures:
            _, owed, done, sent = recover(st, relay.topo, role, now, scan=False)
            items += done
            brief = brief or owed
            if sent:
                queued.append(role)
        if brief:
            relay.brief_again(role, now, human=True)
            queued += [] if role in queued else [role]
    return queued, waits, items


def _live(st, role, failure):
    if failure.get('for') == 'none':
        return False
    if failure.get('for') == 'brief':
        return st.life == 'setup' and role not in st.ready
    item = st.items.get(failure.get('item')) if failure.get('item') else None
    return item is None or item.state == 'open'


def _queued(st, role, kind, number):
    return next((m for m in st.messages.values() if m.to == role and m.kind == kind and m.about == number
                 and m.state == 'queued'), None)


def _escalation(st, role, item, now):
    """A fresh escalation to role about item's present holder, with the escalation's own footer (footer.py)."""
    incident = st.incidents.get(item.number)
    since = incident.since if incident else (item.delivered or item.opened)
    minutes = max(0, int((now - since) // 60))
    body = notes.escalation(st, item, minutes, incident.attempts if incident else 0,
                            incident.received if incident else 0, recovery.quote(st, item, role))
    return mail.queue(st, role, 'relay', 'escalation', body, now, about=item.number, what=f'about the {item.holder}')


def recover(st, topo, role, now, why='', not_before=None, scan=True):
    """Queue role's recovery (see the module notes): from its failure record and, with scan, from every interrupted
    delivery to it not yet raised (the end of the human's own turn). Returns (effects, whether its brief is owed
    again, the items recovered, whether a message was queued)."""
    out, items, done, brief, queued = [], [], set(), False, False
    st.out.pop(role, None)
    failure = st.failures.pop(role, None)
    failed = failure.get('delivery') if failure else None
    lost = [(d.id, mail.bound(st, d), d.why) for d in sorted(st.deliveries.values(), key=lambda d: d.id)
            if scan and d.to == role and d.state == 'interrupted' and d.id != failed and ('reconcile', d.id) not in st.told]
    if failure is not None and failure['for'] == 'brief':
        brief = st.life == 'setup' and role not in st.ready
    elif failure is not None and failure['for'] != 'none':
        lost.insert(0, (failed, st.items.get(failure['item']) if failure.get('item') else None,
                        f"an error: {failure['error']}"))
    retry = st.timers.pop((role, 'retry'), None)
    for delivery, item, cause in lost:
        error = not cause or cause.startswith('an error')   # a turn that stopped on one keeps no other reason
        if delivery is not None:
            st.told.add(('reconcile', delivery))
        if item is None:
            if failure is not None and delivery == failed and not _queued(st, role, 'retry', None):
                account.retry(st, topo, role, failure['error'], now)
                out.append(Effect('retry', role, 'its last turn, about no item'))
                queued = True
            continue
        if item.state != 'open' or item.number in done:
            continue
        done.add(item.number)
        if item.holder == role:
            if not _queued(st, role, 'reconcile', item.number):
                cause = cause or why or (f'an error: {retry.reason}' if retry else 'an error')
                note = mail.queue(st, role, 'relay', 'reconcile', notes.reconcile(item, cause), now, about=item.number,
                                  not_before=not_before)
                if error:
                    account.mark(st, topo, note)
            out.append(Effect('reconcile', role, f'asked about {notes.label(item)}', item=item.number))
        elif _lead_of(topo, role, item):
            if not _queued(st, role, 'escalation', item.number):
                note = _escalation(st, role, item, now)
                if error:
                    account.mark(st, topo, note)
            out.append(Effect('lead told', role, f'the {item.holder} still holds #{item.number}', item=item.number))
        else:
            continue
        items.append(item.number)
        queued = True
        incident = st.incidents.get(item.number)
        if incident:
            incident.acted = now   # a recovery just queued gets its first interval before the ladder moves
    return out, brief, items, queued


def _lead_of(topo, role, item):
    return role in topo.levels(item.holder) or role == item.issuer


# --- the clocks --------------------------------------------------------------------------------------------------------------
def clocks(st, now, items=None):
    """A real unpause (items None): every incident starts again from now, its rung and counts kept; check-ins and
    escalations still queued from before carry old minutes and are dropped, and the rung each spent is given back; the
    idle reminder's quiet time starts again. A retry in a running relay: only the incidents of the items it recovered."""
    for number, incident in st.incidents.items():
        if items is not None and number not in items:
            continue
        incident.acted = incident.since = now
        if items is not None:
            continue
        for message in st.messages.values():
            if message.state == 'queued' and message.about == number and message.kind in ('check-in', 'escalation') \
                    and message.sender == 'relay' and message.created < now:
                message.state = 'dropped'
                if message.pause != 0:   # 0: it spent no rung (recovery.reopened)
                    incident.stage = max(0, incident.stage - 1)
    if items is None:
        st.quiet = None
        questions.start_clocks(st, now)


# --- the resume remark ---------------------------------------------------------------------------------------------------
def remark(st, role, pause):
    """One resume remark at a time: the waiting one is replaced (matched by its pause's number, kept in State.resumes),
    and copies an older program saved as plain remarks are folded away. Its words are rendered when it is typed."""
    st.prefaces[role] = [p for p in st.prefaces.get(role, []) if not p.startswith(notes.RESUMED)]
    if not st.prefaces[role]:
        del st.prefaces[role]
    st.resumes[role] = pause


def rendered(st, role, batch=()):
    """The resume remark owed to role, as it reads now; None when none is owed (dropped when it holds nothing). batch:
    the delivery it rides on."""
    if role not in st.resumes:
        return None
    held = requests.held(st, role)
    if not held:
        del st.resumes[role]
        return None
    return notes.resumed(*receipt.split(st, held, batch))


# --- what Resume and Try again did, for the strip ---------------------------------------------------------------------
def said(word, queued, busy=()):
    """'recovery queued for the auditor', 'no messages queued'; a member busy in its own turn is named apart."""
    parts = []
    if queued:
        parts.append('recovery queued for the ' + ', '.join(queued))
    if busy:
        parts.append('waits for the end of your turn with the ' + ', '.join(busy))
    return ' · '.join(parts) or 'no messages queued'


def expects_reply(st, delivery):
    return any(m.kind in EXPECTS_REPLY for m in mail.messages(st, delivery)) if delivery else False


def reopened(relay, now, working):
    """The check-ins of the Resume that ends a reopen's hold, from revision 8 (decision: reopen-check-in): each member
    cut off in its work is asked now instead of after five quiet minutes. Called after resume(), whose recoveries count
    as mail already queued. Each member once, on the oldest item the ladder would check it in on, when it also has no
    turn open (working: {role: bool}), nothing queued for it, no PAIR-WAIT or retry pending and no question of its own
    open. The words are a first check-in's. When the item's next rung is its holder's this is that rung; past it, the
    member is asked all the same and no rung is spent (its message says so with pause 0, so a later unpause that drops
    it gives none back)."""
    st, topo = relay.state, relay.topo
    if st.rules < 8 or st.life != 'running':
        return []
    out, handled = [], set()
    for item in sorted((i for i in st.items.values() if i.state == 'open'), key=lambda i: i.number):
        role = item.holder
        if role in handled or recovery.covered(st, topo, item, working):
            continue
        handled.add(role)
        if (any(m.to == role and m.state == 'queued' for m in st.messages.values())
                or any(timer.role == role for timer in st.timers.values())
                or any(q.role == role and q.state == 'open' for q in st.questions.values())):
            continue
        incident = st.incidents.get(item.number)
        if not incident:
            incident = st.incidents[item.number] = Incident(item.number, role, now, now)
        chain = topo.levels(role)
        spends = incident.stage < len(chain) and chain[incident.stage] == role
        incident.stage += spends
        incident.acted = now   # the five minutes start again from here
        words = receipt.checkin_unseen(item) if receipt.untyped(st, item) else notes.checkin(item, 0, 0)
        mail.queue(st, role, 'relay', 'check-in', words, now, about=item.number, pause=None if spends else 0)
        out.append(Effect('check-in', role, f'the workspace was reopened with #{item.number} open', item=item.number))
    return out
