"""What the top is told when it comes back from an error, from revision 11 (decision: rules-revision-11).

A turn that stops on an error can have had answers the top never acted on, and while it was down nobody else could give
out work. So the note that brings it back also says which replies and results reached turns of its that stopped, which
items are still open with whom, and which of its partners have none. The returns are remembered while its turns keep
failing (State.returns) and forgotten once one ends. The note is marked when it is queued (Message.returns) and the rest
is worked out when it is typed, so a member given work meanwhile is not called free. Ids and roles only, never another
agent's words; a member gets the words it always got. Pure, like the rest of the protocol."""
from dataclasses import replace

from . import mail, requests

CARRY_ON = 'Carry on where you left off.'


def returned(messages):
    """The replies and results that reached turns of the top that stopped on an error, by item and sender."""
    named = ', '.join(f'the {"result of plan" if m.kind == "result" else "reply to"} #{m.about} from the {m.sender}'
                      for m in messages)
    return (f'These returns reached turns that stopped on an error: {named}. Check them in your own conversation or the '
            'shared work. If a result is missing, ask its sender for a recap.')


def still_open(items):
    return 'Still open: ' + ', '.join(f'#{i.number} with the {i.holder}' for i in items) + '.'


def no_open_work(roles):
    """"No open work", never "idle": the relay cannot see a job outside its items."""
    return (f'No open work: {", ".join(f"the {r}" for r in roles)}. If useful work remains for them, send it in your final '
            'reply before you start a long step yourself.')


def mark(st, topo, note):
    """A note that brings role back from an error: the top's gets the account when it is typed."""
    if note.to == topo.top and st.rules >= 11:
        note.returns = tuple(st.returns)


def retry(st, topo, role, error, now, about=None):
    """Queue the note that has role try again after an error. From revision 11 one about no item is headed "carry on"."""
    what = 'carry on' if not about and st.rules >= 11 else None
    body = f'Your last turn stopped on an error ({error}). {CARRY_ON}'
    mark(st, topo, mail.queue(st, role, 'relay', 'retry', body, now, about=about, what=what))


def stopped_with(st, delivery):
    """A turn of the top stopped on an error with this delivery in it: remember the replies and results it had, those
    read into it as urgent mail included, and those an earlier recovery note in it named."""
    found = []
    for d in [delivery] + [d for d in st.deliveries.values() if d.within == delivery.id and d.state == 'received']:
        for message in mail.messages(st, d):
            found += [message.id] if message.kind in ('reply', 'result') else list(message.returns or ())
    st.returns += [i for i in dict.fromkeys(found) if i not in st.returns]


def ended(st, topo, role):
    """A turn of role ran to its end: the top has read what it had, so its returns are forgotten."""
    if role == topo.top:
        st.returns.clear()


def account(st, topo, body, named):
    """A recovery note for the top as it reads now. named: the returns its notes were queued with; those added since are
    named too. A partner has no open work only when nothing of the relay's is with it: no open item, no wait, no
    delivery under way, and its typing not paused."""
    returns = [st.messages[i] for i in sorted(set(named) | set(st.returns)) if i in st.messages]
    said = []
    if returns:
        body = body.removesuffix(' ' + CARRY_ON)
        said.append(returned(returns))
    held = [i for i in sorted(st.items.values(), key=lambda i: i.number) if i.state == 'open' and i.holder != topo.top]
    if held:
        said.append(still_open(held))
    free = [r for r in topo.partners(topo.top)
            if not (requests.held(st, r) or mail.in_flight(st, r) or r in st.brief_paused or r in st.out
                    or any(t.role == r for t in st.timers.values()))]
    if free:
        said.append(no_open_work(free))
    return ' '.join([body, *said])


def told(st, topo, batch):
    """The batch as it is typed: the last recovery note in it with the account under it. The saved message keeps its
    own words, so a delivery that is withdrawn is worked out afresh."""
    back = [m for m in batch if m.returns is not None]
    if not back:
        return batch
    body = account(st, topo, back[-1].body, [i for m in back for i in m.returns])
    return [replace(m, body=body) if m is back[-1] else m for m in batch]
