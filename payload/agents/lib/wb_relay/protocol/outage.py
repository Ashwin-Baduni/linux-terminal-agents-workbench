"""A member whose usage is used up until a known time, from revision 12 (decision: a-limit-with-a-known-end).

Until then nothing is typed to it and the ladder leaves its work alone (State.out); its failure record keeps what it was
doing (comeback.py). A limit that ends within SOON is waited out: the relay tries again just after it ends. One that
ends later is waited out only while somebody else can still move; then the relay pauses itself, all open work kept, and
Resume carries on. A turn of the member that ends, Try again and Resume take it back at once: usage may have been bought.
Pure, like the rest of the protocol: the runtime supplies how a time is said (Relay.when)."""
from . import comeback, recovery, requests, unattended
from .types import MINUTE, Effect

REVISION = 12
SAFER = 13            # the later rules of the pause and the ladder (the same decision)
SOON = 330 * MINUTE   # a limit that ends within this is waited out: Claude's session window is five hours
AFTER = MINUTE        # tried again this long after the end the vendor named


def applies(st, until):
    return st.rules >= REVISION and until is not None and st.life != 'setup'


def begin(st, role, now, until, when):
    """The member is out until `until`: said once for each end, on the strip and in the human's notes."""
    old = st.out.get(role)
    st.out[role] = until
    st.timers.pop((role, 'retry'), None)
    if old is not None and abs(old - until) < MINUTE:
        return []
    said = when(until, now)
    st.notes.append((now, role, 'usage', f'Out of usage until {said}. Nothing is typed to it before then; its work '
                     'stays open. If usage is back sooner, use Try again or Resume in the relay controls.'))
    return [Effect('out', role, said, tone='problem')]


def back(st, topo, role, now):
    """Its time came, or a turn of it ended: what it was doing is asked for again."""
    st.out.pop(role, None)
    return comeback.recover(st, topo, role, now)[0]


def due(st, topo, now, busy):
    """Take back each member whose limit ended a minute ago, once it is free."""
    out = []
    for role, until in sorted(st.out.items()):
        if now >= until + AFTER and not busy.get(role):
            out += back(st, topo, role, now) or [Effect('retry', role)]
    return out


def stalled(st, topo, now, busy):
    """The members the relay now waits for and nothing else can move without, else []. Anything that can still happen by
    itself keeps the relay running: a turn or a delivery, a wait or a retry, mail to type, a question the person may
    answer, and an item the ladder can still ask somebody about."""
    if st.life != 'running':
        return []
    # Somebody waits for the top always, for another member only while it holds work.
    needed = [r for r in st.out if r == topo.top or requests.held(st, r)]
    if not needed or min(st.out[r] for r in needed) - now <= SOON:
        return []
    others, safer = [r for r in topo.order if r not in st.out], st.rules >= SAFER
    # From revision 13 a turn of any member delays it, one that is out included (usage may have been bought), and so does
    # any open question of an available member, until it is answered or times out.
    if (any(busy.get(r) for r in (topo.order if safer else others)) or any(t.role in others for t in st.timers.values())
            or any((safer or q.blocking) and q.state == 'open' and q.role in others for q in st.questions.values())
            or any(m.state == 'queued' and m.to in others and m.to not in st.brief_paused for m in st.messages.values())):
        return []
    for item in st.items.values():
        if item.state == 'open' and item.holder in others and not recovery.covered(st, topo, item, busy):
            incident = st.incidents.get(item.number)
            stage = incident.stage if incident else 0
            rest = topo.levels(item.holder)[stage:]
            waits = rest and (unattended.lead_out(st, topo, item, stage) if safer else rest[0] in st.out)
            if not waits:   # the ladder can still ask somebody who can answer
                return []
    return [r for r in topo.order if r in st.out]


def check(relay, now, busy, jobs):
    """Pause when nothing can move without a member that is out. jobs: a member's own measured job still works."""
    st = relay.state
    names = [] if jobs else stalled(st, relay.topo, now, busy)
    if not names:
        return []
    reason = ', '.join(f'the {r} is out of usage until {relay.when(st.out[r], now)}' for r in names)
    before = [e for e in relay.pause(reason, now, {}) if e.what != 'paused']   # a question timed out meanwhile
    st.pause['outage'] = True
    return before + [Effect('paused out', None, reason, tone='problem')]
