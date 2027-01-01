"""Whether work has reached its holder, under revision 6 of version 4's rules (decision: rules-revision-6). Relays saved
under older revisions keep their rules.

Two questions, for two kinds of answer. A part that names no number closes or reports work only once it was received: the
message that gave it started a turn, or its restatement after a Clear did. A part that names a number is refused only
while the work has certainly not been typed: once it was, the holder may have read it although no turn was seen, and
nobody else knows the number. Work that may be lost is not typed again (recovery.uncertain tells the lead); a check-in,
a number on the strip or in a reminder, and a turn that only touches the item are no receipt."""
from . import notes, teaching
from .types import EXPECTS_REPLY, Fault

REVISION = 6
FULL = 'again, in full'     # the bracket's tail of the restatement after a Clear: it gives the work, as the original does


def applies(st):
    return st.rules >= REVISION


def restates(message):
    return message.kind == 'reconcile' and message.what.endswith(FULL)


def expects(message):
    """Whether this message gives its reader work to answer."""
    return message.kind in EXPECTS_REPLY or restates(message)


def kind(st, message):
    """A message's kind as a turn's rules read it: a restatement counts as the work it gives."""
    return st.items[message.about].kind if restates(message) else message.kind


def carriers(st, item):
    """The messages that give item to its holder."""
    return [m for m in st.messages.values() if m.about == item.number and m.to == item.holder and expects(m)]


def unreceived(st, item):
    """No turn has started with a message that gives item."""
    return applies(st) and item is not None and item.delivered is None


def untyped(st, item):
    """item has certainly not reached its holder: no message that gives it was ever typed (queued, or held before)."""
    if not unreceived(st, item):
        return False
    typed = {i for d in st.deliveries.values() for i in d.messages}
    return not any(m.id in typed for m in carriers(st, item))


def refused(st, item, numbered):
    """Whether a part may not close or report item: by its number, or named by none."""
    return untyped(st, item) if numbered else unreceived(st, item)


def coming(st, item):
    return any(m.state in ('queued', 'typed', 'held') for m in carriers(st, item))


def received(st, message, item, now):
    """A turn began with the restatement: it is the work's receipt, and the uncertain copy before it is settled. Whoever
    withdraws or accepts the item later goes by item.delivered (effects.py)."""
    item.delivered = item.progress = now
    for other in carriers(st, item):
        if other.id != message.id and other.state == 'uncertain':
            other.state = 'dropped'


def split(st, items, batch=()):
    """(with the holder, on their way): items certainly not typed yet are on their way, unless this delivery gives one."""
    here = {m.about for m in batch if expects(m)}
    had = [i for i in items if i.number in here or not untyped(st, i)]
    return had, [i for i in items if i not in had]


def listed(st, items):
    """"#2, #3" of the items a part may name by number, for a fault's list."""
    return ', '.join(f'#{i.number}' for i in items if not untyped(st, i)) or 'none'


def settle_drafts(st):
    """A held draft whose only purpose was work that had not arrived has nothing left to say once that work is closed."""
    for draft in st.drafts.values():
        if draft.state == 'open' and draft.waits_on and st.items[draft.waits_on].state != 'open':
            draft.state = 'dropped'


def sole_purpose(draft, faults, parts, preamble):
    """A draft of one part and nothing else, held only because its item had not been typed: a wait has no words to keep
    and goes at once, as does a report on closed work; another goes when its item closes (settle_drafts). A draft with
    anything more is its author's to resend or drop."""
    if len(faults) != 1 or len(parts) != 1 or preamble.strip() or not faults[0].unseen:
        return ''
    return 'drop' if parts[0].word == 'WAIT' else 'wait'


# --- the texts ---------------------------------------------------------------------------------------------------------
def closing(item):
    return {'plan': f'PAIR-RESULT #{item.number}', 'task': 'PAIR-DONE'}.get(item.kind, f'PAIR-REPLY #{item.number}')


def reminder(topo, role, held, ahead, folder, small, agent=''):
    """The reminder of revision 6 (decision: rules-revision-6): the member's own numbers, each with the word that closes
    it, apart from what is still on its way; no example number. agent: the top's configured one; a Codex top also
    hears to keep handing work out, whatever the model's size (rules-revision-11)."""
    items = ', '.join(f'#{i.number}' for i in held) or 'nothing'
    way = f' Not yet with you: {", ".join(f"#{i.number}" for i in ahead)}.' if ahead else ''
    text = (f'(Relay reminder: you are the {role} in a relay of {topo.count_word} agents. You hold: {items}.{way} Your '
            f"words and what the relay's notes mean are in {folder}/{role}.")
    if small and role not in topo.leaves:
        text += ' ' + notes.hub_rule(topo, role)
    if small and held:
        lead, first = topo.lead(role), held[-1].number
        words = ', '.join(closing(i) for i in held)
        text += f' When finished: {words}, with the result under it. Own job still running? PAIR-WAIT #{first} instead.'
        if role in topo.leaves:
            text += (' Plain text can answer the request that started your turn, even above PAIR-NOTHING. News the '
                     f'{lead} needs before your result: PAIR-FYI {lead} #{first}.')
    if agent == 'codex' and role == topo.top and topo.name in teaching.CODEX_AGAIN:
        text += ' ' + teaching.CODEX_AGAIN[topo.name]
    return text + ')'


def restate(item):
    """An item its holder lost with its conversation, in the words it was given (they were addressed to it)."""
    return (f'Your conversation was cleared while you held {notes.label(item)} from the {item.issuer}. It is still yours. It '
            f'said:\n\n{item.body}')


def checkin_unseen(item):
    return f'Check-in: {notes.label(item)} is yours, but it has not reached you yet.'


def fault(st, word, part, item):
    """The fault of a part that closes or reports work which may not be its author's to answer yet (refused)."""
    n = item.number
    named = f'PAIR-{word} #{n}' if part.number is not None else f'PAIR-{word}'
    news = (f'News for the {item.issuer} can go now as PAIR-FYI {item.issuer} with no number.' if item.issuer != 'human'
            else 'News for the human can go in a PAIR-NOTE.')
    if not untyped(st, item):   # typed, no turn seen: only an answer that names it can be its
        return Fault('not-received', part.line, f'{named}: the relay saw no turn start with #{n}, so it takes no answer that '
                     'names no number', fix=f'If you have it, name it: PAIR-{word} #{n}.')
    if item.state != 'open':
        return Fault('not-received', part.line, f'{named}: #{n} had not reached you, and it is closed',
                     fix=f'There is nothing to report on it. {news}', unseen=n)
    state = ': it is still on its way' if coming(st, item) else ''
    own = 'A PAIR-WAIT with no number waits for a job of your own. ' if word == 'WAIT' else ''
    return Fault('not-received', part.line, f'{named}: #{n} had not reached you{state}',
                 fix=f'Nothing is closed for it. {own}{news} Answer it once you have read it.', unseen=n)
