"""What the relay says to a top that has gone quiet: the idle reminder and, from revision 11, one fresh confirmation of
an ending it left undecided. finish.py judges every PAIR-DONE; nothing here ends a relay on its own.

The idle reminder (revision 2, the PC shutdown on, a relay started without a task): once all the work the top gave out
has closed and the relay has been quiet five minutes, counted from the later of that and the switch going on, the top
gets one note offering to finish, to go on, or to ask the human with PAIR-STUCK, never to stay silent. Once per group of
the top's work, saved; quiet starts again after anything happens; at typing time a reminder no longer due is dropped.
The stalled-work ladder, the unanswered question's rules and every shutdown gate stay as they are.

Revision 11 (decision: rules-revision-11): a pending ending whose confirmation reached the top and was not decided, with
nothing open or running for five quiet minutes, gets one fresh confirmation, with the shutdown on or off: its blockers
worked out again, its authority bound to the new delivery, the summary kept. Once per pending ending, saved; one no
longer due at typing time is dropped and may come again. And mail between agents or from the relay that may not have
arrived no longer keeps the reminder or that confirmation away: it is listed as that. The human's mail still does."""
from . import finish, mail, notes
from .types import MINUTE, Effect

REMIND_QUIET = 5 * MINUTE
STILL_WAITS = 'Your PAIR-DONE still waits for your decision, and the relay has been quiet for five minutes. '


def still(st, exclude=()):
    """Whether nothing is open, running or waiting to be read, in a relay started without a task (with one, the ladder
    covers its top). exclude: message ids about to be typed. Before revision 11 any message that may not have arrived
    holds this for good; from it only one of the human's does."""
    if st.life != 'running' or st.pause or st.brief_paused or any(i.kind == 'task' for i in st.items.values()):
        return False
    return not (any(i.state == 'open' for i in st.items.values()) or st.timers
                or any(d.state == 'open' for d in st.drafts.values())
                or any(q.state == 'open' or q.notice for q in st.questions.values())
                or any(d.state in ('attempted', 'started') for d in st.deliveries.values())
                or any(m.id not in exclude and m.kind != 'reminder'
                       and (m.state in ('queued', 'typed', 'held')
                            or m.state == 'uncertain' and (st.rules < 11 or m.sender == 'human'))
                       for m in st.messages.values()))


def due_group(st, topo, again=False):
    """The newest item of the top's finished work when the idle reminder may come for it, else None. again: for a
    reminder already queued (at typing time), which its own group no longer allows."""
    if st.rules < 2 or st.shutdown is None or st.finish or not still(st):
        return None
    mine = [i.number for i in st.items.values() if i.issuer == topo.top]
    if not mine or (max(mine) <= st.reminded and not again):
        return None
    return max(mine)


def unanswered(st, topo):
    """Whether a pending ending may be asked about once more (revision 11): its last confirmation reached a turn of the
    top, answered or stopped on an error, or was dropped before it was typed; and nothing holds it, the top's own
    failure waiting to be recovered included."""
    saved = st.finish
    if st.rules < 11 or not saved or saved.get('waiting') or saved.get('again') or topo.top in st.failures:
        return False
    message = st.messages.get(saved.get('message'))
    return bool(message and message.state in ('answered', 'interrupted', 'dropped')) and still(st)


def ask_again(st, topo, now, busy):
    """The one fresh confirmation of a pending ending, once quiet has lasted REMIND_QUIET (see the module notes)."""
    if not unanswered(st, topo) or any(busy.values()):
        st.quiet = None
        return []
    if st.quiet is None:
        st.quiet = now
        return []
    if now - st.quiet < REMIND_QUIET:
        return []
    st.quiet = None
    found = finish.blockers(st, topo, topo.top)
    message = mail.queue(st, topo.top, 'relay', 'confirm-done', notes.finish_return(found, finish.lost(st, found), STILL_WAITS), now,
                         what='before PAIR-DONE')
    st.finish = {**st.finish, 'message': message.id, 'blockers': sorted(found), 'again': message.id}
    return [Effect('ending asked again', topo.top, ', '.join(found.values()))]


def remind(st, topo, now, busy):
    """The idle reminder, once quiet has lasted REMIND_QUIET (see the module notes); with an ending pending, that
    ending's one fresh confirmation instead."""
    if st.finish:
        return ask_again(st, topo, now, busy)
    group = due_group(st, topo)
    if group is None or any(busy.values()):
        st.quiet = None
        return []
    if st.quiet is None:
        st.quiet = now
        return []
    if now - max(st.quiet, st.shutdown) < REMIND_QUIET:
        return []
    st.reminded, st.quiet = group, None
    found = finish.blockers(st, topo, topo.top)
    gone = finish.lost(st, found)
    body = notes.REMINDER + (' ' + notes.listed({k: w for k, w in found.items() if k in gone}, gone) if gone else '')
    mail.queue(st, topo.top, 'relay', 'reminder', body, now, what='the PC waits for this relay')
    return [Effect('reminded', topo.top, 'the work it gave out is done, and the PC waits for this relay')]


def stale_reminders(st, topo):
    """At typing time: a reminder whose moment passed (the switch off, new work, anything waiting) is dropped, and so is
    a fresh confirmation, which may then come again."""
    if due_group(st, topo, again=True) is None:
        for m in st.messages.values():
            if m.kind == 'reminder' and m.state == 'queued':
                m.state = 'dropped'
    message = st.messages.get(st.finish.get('again')) if st.finish else None
    if message and message.state == 'queued' and (topo.top in st.failures or not still(st, {message.id})):
        message.state = 'dropped'
        st.finish = {k: v for k, v in st.finish.items() if k != 'again'}
