"""How a relay ends (decision: relay-finish-v4-0-6). PAIR-DONE is judged last: the reply's other valid parts are applied
first, once, and the ending is judged against the state they leave. With nothing open the relay ends clean; otherwise
the top gets one list of what is open, by ids and roles, and only the ending waits.

Two revisions of version 4's rules run here (State.rules). Both get the loss fixes: the other parts are applied, and the
first summary is carried through a confirmation. Revision 2 (every relay started since v4.0.6) adds:
  - beside PAIR-DONE only the author's own draft drops, PAIR-ACCEPT, PAIR-CANCEL and PAIR-NOTE, each id acted on once;
  - more that a clean end waits for: another member's live wait or retry, a withdrawal its holder has not finished
    reading, a turn under way elsewhere; the top's own waits it gives up by ending;
  - what no confirmation gives up: mail from the human not yet read, and a blocking question still open. The ending
    waits for them, the top is told once, and when they clear it gets one return to decide (check);
  - a confirmation that counts only on the turn its own delivery started, for the blockers it listed.
Nothing here ends a relay on its own: an ending always answers the top's PAIR-DONE.

The idle reminder (revision 2, the PC shutdown on, a relay started without a task): once all the work the top gave out
has closed and the relay has been quiet five minutes, counted from the later of that and the switch going on, the top
gets one note offering to finish, to go on, or to ask the human with PAIR-STUCK, never to stay silent. Once per group of
the top's work, saved; quiet starts again after anything happens; at typing time a reminder no longer due is dropped.
The stalled-work ladder, the unanswered question's rules and every shutdown gate stay as they are."""
from . import mail, notes, registry
from .types import MINUTE, Effect, Fault, stranded

REMIND_QUIET = 5 * MINUTE

COMPANIONS = ('DRAFT', 'ACCEPT', 'CANCEL', 'NOTE')   # what may come beside PAIR-DONE under revision 2


def refusals(st, reading):
    """Faults of a reply with PAIR-DONE under revision 2: anything beside it that is not a companion (a part that sends
    has its own fault), a draft named for anything but a drop, two PAIR-DONEs, one id acted on twice."""
    words = [p.word for p in reading.parts]
    if st.rules < 2 or 'DONE' not in words:
        return []
    faults = []
    if words.count('DONE') > 1:
        faults.append(Fault('done-alone', 0, 'one reply holds one PAIR-DONE'))
    for part in reading.parts:
        if part.word not in ('DONE', 'NOTHING') + COMPANIONS + registry.SENDING:
            faults.append(Fault('done-alone', part.line, f'PAIR-{part.word} cannot come with PAIR-DONE'))
        elif part.word == 'DRAFT' and not part.drop:
            faults.append(Fault('done-alone', part.line, 'beside PAIR-DONE a draft can only be dropped'))
    acted = [f'#{p.number}' for p in reading.parts if p.word in ('ACCEPT', 'CANCEL') and p.number is not None]
    acted += [d for p in reading.parts if p.word == 'DRAFT' for d in p.drafts]
    twice = sorted({a for a in acted if acted.count(a) > 1})
    if twice:
        faults.append(Fault('one-action', 0, f'{", ".join(twice)}: one action on each in a reply'))
    return faults


def blockers(st, topo, role, exclude=()):
    """{key: words} of what stands between the top's PAIR-DONE and a clean end, from the state now: keys are stable ids
    ('item:7', 'mail:31', 'draft:D2', ...); words name ids and roles only. exclude: message ids being delivered now."""
    found = {}
    for item in sorted(st.items.values(), key=lambda i: i.number):
        if item.state == 'open' and item.kind != 'task':
            found[f'item:{item.number}'] = f'#{item.number} with the {item.holder}'
    for m in stranded(st):
        if m.id not in exclude and not (m.kind in ('request', 'plan') and st.items.get(m.about)
                                        and st.items[m.about].state != 'open'):
            found[f'mail:{m.id}'] = notes.mail_line(m.kind, m.about, m.sender, m.to)
    for draft in sorted(st.drafts.values(), key=lambda d: int(d.id[1:])):
        if draft.state == 'open':
            found[f'draft:{draft.id}'] = f'draft {draft.id} of the {draft.role}'
    if st.rules < 2:
        return found
    for (who, _), timer in sorted(st.timers.items(), key=lambda kv: str(kv[0])):
        if who != role:   # the top's own wait or retry is its own to give up
            what = 'retry' if timer.kind == 'retry' else 'wait'
            found[f'timer:{who}:{timer.item}:{timer.due}'] = (f'the {who}\'s {what}' + (f' on #{timer.item}'
                                                                                         if timer.item else ''))
    for m in sorted(st.messages.values(), key=lambda m: m.id):
        if m.kind == 'cancel' and m.state == 'received' and m.id not in exclude:
            found[f'withdrawal:{m.id}'] = f'the withdrawal of #{m.about}, which the {m.to} is still reading'
    for delivery in sorted(st.deliveries.values(), key=lambda d: d.id):
        if delivery.to != role and delivery.state == 'started' and delivery.within is None:
            found[f'turn:{delivery.id}'] = f'the {delivery.to}\'s turn under way'
    for question in sorted(st.questions.values(), key=lambda q: q.id):
        if question.blocking and question.state == 'open':
            found[f'question:{question.id}'] = f'question #{question.id} of the {question.role}, still open'
    return found


def fixed(st, found):
    """The blockers no confirmation gives up (revision 2): mail from the human, a blocking question."""
    if st.rules < 2:
        return []
    return [key for key in found if key.startswith('question:')
            or (key.startswith('mail:') and st.messages[int(key[5:])].sender == 'human')]


def judge(st, topo, turn, effect, applied):
    """The top's PAIR-DONE, after the rest of its reply was applied (applied: what of it was, in words)."""
    summary = effect['text'] or (st.finish or {}).get('summary', '')
    found = blockers(st, topo, turn.role)
    if not found:
        return end(st, turn, summary, 'done')
    hard = fixed(st, found)
    saved = st.finish or {}
    if st.rules < 2:
        authority = turn.confirm == 'done'
    else:   # only the turn the current confirmation's own delivery started, for what it listed
        authority = (turn.confirm == 'done' and turn.origin == 'relay' and saved.get('message') in turn.messages
                     and set(found) <= set(saved.get('blockers') or ()))
    if authority and not hard:
        return end(st, turn, summary, 'partial')
    drop_confirmations(st, turn.role)
    if hard:
        if saved.get('waiting') == hard:
            return [Effect('ending waits', turn.role, ', '.join(found[k] for k in hard))]   # told once while blocked
        st.finish = {'summary': summary, 'waiting': hard, 'blockers': sorted(found), 'message': None, 'returned': False}
        mail.queue(st, turn.role, 'relay', 'notice', notes.finish_waits({k: found[k] for k in hard},
                                                                         {k: w for k, w in found.items() if k not in hard},
                                                                         applied), turn.now, what='before PAIR-DONE')
        return [Effect('ending waits', turn.role, ', '.join(found[k] for k in hard))]
    message = mail.queue(st, turn.role, 'relay', 'confirm-done', notes.confirm_done(found, applied),
                         turn.now, what='before PAIR-DONE')
    st.finish = {'summary': summary, 'waiting': [], 'blockers': sorted(found), 'message': message.id, 'returned': False}
    return [Effect('ending asked', turn.role, ', '.join(found.values()))]


def end(st, turn, summary, how):
    """The relay ends: a clean end completes the task its top holds; a partial one leaves it open in the notes."""
    if how == 'done':
        for task in [i for i in st.items.values() if i.kind == 'task' and i.state == 'open' and i.holder == turn.role]:
            mail.close_item(st, task.number, 'answered', turn.now)
    st.finish = None
    mail.stop(st, how, turn.now, summary, turn.role)
    return [Effect('done', turn.role, summary)]


def drop_confirmations(st, role):
    """One confirmation or waiting notice stands at a time: an older one still queued goes."""
    for m in st.messages.values():
        if m.to == role and m.state == 'queued' and m.what == 'before PAIR-DONE':
            m.state = 'dropped'


def cancel(st, role):
    """Newer work from the top, or its turn interrupted: the ending it asked for is no longer its decision."""
    if st.finish:
        st.finish = None
        drop_confirmations(st, role)


def check(st, topo, now):
    """A pending ending whose blockers that no confirmation gives up have cleared: its top gets one return to decide,
    riding on whatever else is queued for it. Still blocked by mail from the human that may not have arrived: the
    person is told once (it is never typed again; the human's End stays theirs)."""
    saved = st.finish
    if not saved or not saved.get('waiting') or saved.get('returned') or st.life != 'running':
        return []
    top = topo.top
    found = blockers(st, topo, top)
    hard = fixed(st, found)
    if hard:
        lost = [k for k in hard if k.startswith('mail:') and st.messages[int(k[5:])].state == 'uncertain']
        out = []
        for key in lost:
            if ('finish uncertain', key) not in st.told:
                st.told.add(('finish uncertain', key))
                out.append(Effect('alert', top, f'the {top}\'s PAIR-DONE waits for {found[key]}, which may not have '
                                                'arrived and is not typed again; End the relay yourself if it is done',
                                  tone='problem'))
        return out
    message = mail.queue(st, top, 'relay', 'confirm-done', notes.finish_return(found), now,
                         what='before PAIR-DONE')
    st.finish = {**saved, 'waiting': [], 'blockers': sorted(found), 'message': message.id, 'returned': True}
    return [Effect('ending can go on', top, ', '.join(found.values()))]


def hint(st, topo, role, batch):
    """The relay line under an answer or a result to the top, when nothing else would stop a clean end: '' when
    something would; with the top's own drafts the only obstacle, the lines that drop them and end in one reply. Judged
    at typing time, leaving out the batch being delivered; never during a question or another member's wait."""
    if role != topo.top or st.life != 'running' or st.finish:
        return ''
    if any(q.state == 'open' for q in st.questions.values()) or any(t.role != role for t in st.timers.values()):
        return ''
    found = blockers(st, topo, role, exclude={m.id for m in batch})
    own = [key[6:] for key in found if key.startswith('draft:') and st.drafts[key[6:]].role == role]
    if len(own) != len(found):
        return ''
    text = notes.FINISH_HINT
    if own:
        text += ' ' + notes.drop_and_end(own)
    return text


def due_group(st, topo, again=False):
    """The newest item of the top's finished work when the idle reminder may come for it, else None. again: for a
    reminder already queued (at typing time), which its own group no longer allows."""
    if st.rules < 2 or st.life != 'running' or st.shutdown is None or st.finish or st.pause or st.brief_paused:
        return None
    if any(i.kind == 'task' for i in st.items.values()):
        return None   # a relay started with a task: the ladder covers its top
    mine = [i.number for i in st.items.values() if i.issuer == topo.top]
    if not mine or (max(mine) <= st.reminded and not again):
        return None
    if any(i.state == 'open' for i in st.items.values()) or st.timers \
            or any(d.state == 'open' for d in st.drafts.values()) \
            or any(q.state == 'open' or q.notice for q in st.questions.values()) \
            or any(d.state in ('attempted', 'started') for d in st.deliveries.values()) \
            or any(m.state in ('queued', 'typed', 'held', 'uncertain') and m.kind != 'reminder' for m in st.messages.values()):
        return None
    return max(mine)


def remind(st, topo, now, busy):
    """The idle reminder, once quiet has lasted REMIND_QUIET (see the module notes)."""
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
    mail.queue(st, topo.top, 'relay', 'reminder', notes.REMINDER, now, what='the PC waits for this relay')
    return [Effect('reminded', topo.top, 'the work it gave out is done, and the PC waits for this relay')]


def stale_reminders(st, topo):
    """At typing time: a reminder whose moment passed (the switch off, new work, anything waiting) is dropped."""
    if due_group(st, topo, again=True) is None:
        for m in st.messages.values():
            if m.kind == 'reminder' and m.state == 'queued':
                m.state = 'dropped'
