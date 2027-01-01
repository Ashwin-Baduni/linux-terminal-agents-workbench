"""Message brackets, reminders and notes, from the topology and registry. The action hint lives in footer.py.
Notes state facts and the next legal action, quoting an agent only where D4 allows (see recovery.escalation)."""
from . import answers, registry
from .types import stranded

BIG = ('fable', 'opus', 'mythos', 'astra')  # Models that get the short relay line; any other or unknown, the long one.
AGAIN = ('Your conversation was compacted, so this is the brief again. Carry on where you were. A reply of only READY '
         'is not passed on.')
ACTIVATION = ('The relay is ready. Continue the task already agreed in this conversation. Send work under its relay '
              'header. If you have no task yet, reply PAIR-NOTHING and wait for the human.')
CLEARED = ('Your conversation was cleared, so this is the brief again. What you hold comes next, with the words you '
           'were given. A reply of only READY is not passed on.')
CLEARED_WHY = 'your conversation was cleared'
UNCONFIRMED = 'the relay could not confirm that it reached the running turn. It is not sent again.'   # urgent mail's words
URGENT = ('Sent while you work, to read now: change course if it asks you to, then carry on. What you are working on '
          'stays yours; answer it as usual.')
# The third note in a row on the same fault says it is the last (recovery.MAX_REPAIRS).
LAST_REPAIR = 'This is the last note on this fault: a reply with the same fault is held without another note.'
NOT_READY = 'The relay starts once every agent has replied READY to its brief, and your reply was something else. Reply READY.'


def is_big(model):
    return bool(model) and any(name in str(model).lower() for name in BIG)


def who(st, role):
    return f'{role} · {st.members[role]}' if role in st.members else role


def what(kind, item=None, how=None, urgent=False):
    """The bracket's tail: what the message is."""
    n = f'#{item}' if item else ''
    text = {'request': f'request {n} · a reply is expected', 'plan': f'plan {n} · it stays open until your PAIR-RESULT',
            'task': f'the task {n}', 'reply': f'reply to your request {n}', 'result': f'result of plan {n}',
            'answer': 'answer to your question', 'cancel': f'request {n} withdrawn', 'brief': 'setup',
            'repair': 'your reply was held', 'check-in': f'check-in on {n}', 'wake': 'your PAIR-WAIT is over',
            'retry': f'carry on with {n}', 'reconcile': f'about {n}', 'escalation': f'about {n}'}.get(kind, '')
    if kind == 'fyi':
        text = {'progress': f'progress on {n} · it stays open', 'update': f'update on {n} · it stays open',
                'late': f'late report on {n} · it was already closed', 'correction': f'about {n}',
                'closed': f'about {n} · it is already closed, no reply expected'}.get(how, 'FYI · no reply expected')
    return ('urgent · ' if urgent else '') + text


def bracket(st, message):
    tail = f' · {message.what}' if message.what else ''
    return f'[{who(st, message.sender)} → {who(st, message.to)}{tail}]'


def label(item):
    return {'plan': f'plan #{item.number}', 'task': f'the task #{item.number}'}.get(item.kind, f'#{item.number}')


def leaf_rule(topo, role):
    lead = topo.lead(role)
    # U3: what plain text does, above PAIR-NOTHING too, without promising that nothing is ever lost: its routing
    # depends on the turn (answers.leaf; decision: relay-texts-v4-0-4). A reply and a wait are alternatives for the
    # same work, and news goes up only when the lead needs it (decision: relay-sizes-and-purpose).
    return (f'When you finish a request, put PAIR-REPLY #41 on its own line and the answer under it. Own job still '
            f'running? Use PAIR-WAIT #41 instead. Plain text can answer the request that started your turn, even above '
            f'PAIR-NOTHING. News the {lead} needs before your result: PAIR-FYI {lead} #41.')


def hub_rule(topo, role):
    child = (topo.children(role) or topo.partners(role))[0]
    return (f'Every part of your reply needs a header on its own line: to give the {child} work, write PAIR-REQUEST '
            f'{child} with the work under it. Text under no header reaches nobody.')


def reminder(topo, role, holds, folder, small):
    """folder: the shape's reference folder (<controls>/v4/<shape>); the role's own is below it."""
    items = ', '.join(f'#{n}' for n in holds) or 'nothing'
    text = (f'(Relay reminder: you are the {role} in a relay of {topo.count_word} agents. You hold: {items}. Your words and '
            f"what the relay's notes mean are in {folder}/{role}.")
    if small:
        text += ' ' + (leaf_rule(topo, role) if role in topo.leaves else hub_rule(topo, role))
    return text + ')'


def human_line(topo, role, rules=1, paused=False):
    """Added to what the human types to an agent: their talk stays private, and how an agent passes something on."""
    partners = topo.partners(role)
    if rules >= 10 and not paused:
        return (f'(Relay: the human wrote this. Answer and ask them here. PAIR-NOTE saves a note for them. '
                f'This turn sets no wait. To share news, use PAIR-FYI {partners[0]}.)')
    if rules >= 6:   # decision: rules-revision-6: what such a turn can do, and nothing it cannot
        share = '' if paused else f' To share news, use PAIR-FYI {partners[0]}.'
        return f'(Relay: the human wrote this. Answer and ask them here; this turn sets no wait and saves no ordinary note.{share})'
    how = f'put it under {"" if len(partners) == 1 else "its header, for example "}PAIR-FYI {partners[0]}'
    return f'(Relay: this message is from the human, not another agent. Your answer stays with them. To pass something on, {how}.)'


# --- the relay's notes ---------------------------------------------------------------------------------------------------
def repair(draft, faults, parts, ids=None, again=False, partners=()):
    """The note on a held reply: what was held, the fault, its fix and how to resend or give it up. ids: the drafts a
    resend names (a held reply that named open drafts resends them too); again: an empty retry, held under the draft it
    named; partners: whom a draft with no header can go to."""
    sent = [f'your PAIR-{p.word}' + (f' to the {p.to}' if p.to else '') for p in parts if p.word in registry.SENDING]
    what_ = (' (' + ', '.join(sent) + ')') if sent else ''
    head = f'Draft {draft.id} is still held' if again else f'Draft {draft.id}{what_} was held'
    conflict = next((f.about for f in faults if f.about), None)
    if conflict and not draft.loose:   # revision 5: the draft form first, then the two ways out (rules-revision-5)
        others = ' '.join(dict.fromkeys(f.fix or registry.FAULTS[f.code] for f in faults if not f.about))
        return (f'{head}: {"; ".join(f.detail for f in faults)}. No part of it was delivered. '
                f'{answers.correction(ids or [draft.id], conflict)}' + (f' {others}' if others else ''))
    fixes = ' '.join(dict.fromkeys(f.fix or registry.FAULTS[f.code] for f in faults))
    asked = next((f.question for f in faults if f.question), None)
    if all(f.unseen for f in faults):   # revision 6: nothing to resend until it has read the work
        end = ''
    elif asked and len(faults) == 1 and len(draft.text.strip().splitlines()) == 1:
        # Revision 6: the whole form, its real id and question, only when that line was the whole reply: copied as it
        # stands, the form would otherwise drop what else the reply held.
        end = (f'Send it like this, or give it up with PAIR-DRAFT {draft.id} drop:\n\n'
               f'PAIR-DRAFT {draft.id}\n---\nPAIR-ASK\n{asked}')
    else:
        end = loose_steps(draft, partners) if draft.loose else resend(ids or [draft.id])
    return f'{head}: {"; ".join(f.detail for f in faults)}. No part of it was delivered. {fixes} {end}'.rstrip()


def resend(ids):
    names = ' and '.join(ids)
    return (f'To resend {names}, put PAIR-DRAFT {" ".join(ids)} alone on the first line, then a line containing only '
            '---, then the complete corrected reply.')


def loose(draft, partners):
    return f'Nobody received draft {draft.id}: it had no header. ' + loose_steps(draft, partners)


def loose_steps(draft, partners):
    """One legal destination as three lines to copy, the others named outside them (decision: relay-texts-v4-0-4)."""
    first, others = partners[0], partners[1:]
    after = [f'For the {p}, the last line is PAIR-REQUEST {p}.' for p in others] + [
        'For a different purpose, put the corrected reply under the ---.',
        f'If it was for nobody, send PAIR-DRAFT {draft.id} drop on a line of its own.']
    return (f'To send its text as it was, as a request to the {first}, reply with these three lines:\n\n'
            f'PAIR-DRAFT {draft.id}\n---\nPAIR-REQUEST {first}\n\n' + ' '.join(after))


def checkin(item, stage, minutes):
    return (f'Check-in on {label(item)}: you hold it, and the relay sees no activity for it. Check whether your job '
            'is still running.' if stage == 0 else
            f'Second check-in on {label(item)}: the relay has seen no progress on it for {minutes} minutes.')


def escalation(st, item, minutes, attempts, received, quote):
    seen = '' if not attempts else (f' {attempts} check-in{"s" if attempts != 1 else ""} {"were" if attempts != 1 else "was"} '
                                    f'typed to it; {received} started a turn.')
    text = (f'{label(item).capitalize()} ({item.kind} from the {item.issuer}) is with the {item.holder} '
            f'({st.members[item.holder]}). It has not moved for {minutes} minutes.{seen}')
    return text + (f' Its last report to you on #{item.number}: "{quote}"' if quote else '')


def alert(item, holder, minutes, why):
    return f'{label(item).capitalize()} is with the {holder} and has not moved for {minutes} minutes: {why}.'


def uncertain(st, message, item, urgent=False):
    on = f' ({what(message.kind, message.about, None).split(" · ")[0]} from the {message.sender})' if item else ''
    return (f'A message for the {message.to} ({st.members[message.to]}){on} may not have arrived: '
            f'{UNCONFIRMED if urgent else "it started no turn. It is not typed again."} Ask the {message.to} about it, or send it again.')


def reconcile(item, why):
    return (f'Your turn on {label(item)} ended before you answered it ({why}). {label(item).capitalize()} is still yours: '
            'carry on, or answer it if you had finished.')


def loop(a, b, count, items, via=None):
    """via: the one of the two the reader instructs (it reaches both through it); None: the reader is the human."""
    on = (' on ' + ', '.join(f'#{n}' for n in items)) if items else ''
    step = f'Give the {via} the next step for both agents.' if via else 'Tell them what to do next.'
    return (f'The {a} and the {b} have exchanged {count} near-identical messages{on}. The last one is held; nothing of it '
            f'is closed. {step}')


def cut(text, limit):
    """Text on one line, cut to limit with a visible mark, so its reader knows something is missing."""
    text = ' '.join(text.split())
    return text if len(text) <= limit else text[:limit - 1] + '…'


def accepted(role, item, evidence):
    return f'The {role} accepted #{item}: {cut(evidence, 200)}'


def cancelled(item, issuer):
    return f'Stop work on #{item}: the {issuer} withdrew it.'


GROUPS = (('item', 'Still open'), ('mail', 'Not read yet'), ('lost', 'May not have arrived'), ('draft', 'Held, never sent'),
          ('timer', 'Under way'), ('withdrawal', 'Under way'), ('turn', 'Under way'), ('question', 'Unanswered'))


def listed(found, lost=()):
    """finish.blockers' {key: words} as sentences, a group per kind, in a fixed order: ids and roles only. lost: the
    keys of mail that may not have arrived, listed apart from mail still to be read."""
    out = []
    for heading in dict.fromkeys(h for _, h in GROUPS):
        words = [w for key, w in found.items() if dict(GROUPS).get('lost' if key in lost else key.split(':')[0]) == heading]
        if words:
            out.append(f'{heading}: ' + ', '.join(words) + '.')
    return ' '.join(out)


def confirm_done(found, applied=(), lost=()):
    """found: {key: words} of what is open (finish.blockers); applied: what of the reply was done. Ids and roles only,
    never an agent's words (decisions: v4-default, relay-finish-v4-0-6)."""
    drafts = ' A held draft is its author\'s to resend, or to give up with PAIR-DRAFT <id> drop.' if any(
        k.startswith('draft:') for k in found) else ''
    return (done_parts(applied) + listed(found, lost) + drafts + ' Resolve the items above first. To end anyway, repeat '
            'PAIR-DONE in this reply. Anything still outstanding makes the finish partial. Your summary is kept: a bare '
            'PAIR-DONE uses it.')


def finish_waits(hard, others, applied=(), lost=()):
    """The ending waits for what no confirmation gives up (mail from the human, a blocking question)."""
    return (done_parts(applied) + f'Your PAIR-DONE waits for this, which no confirmation gives up: {listed(hard, lost)}'
            f'{" Also: " + listed(others, lost) if others else ""} When it clears you get one note to decide; nothing '
            'more comes meanwhile. Your summary is kept.')


def finish_return(found, lost=(), opening='What your PAIR-DONE waited for has cleared. '):
    """One return to a pending ending, once what blocked it cleared; with another opening, the one fresh confirmation."""
    rest = (listed(found, lost) + ' To end anyway, repeat PAIR-DONE in this reply; the finish is then partial. ') if found \
        else 'Nothing stands in the way of ending now. '
    return opening + rest + 'To end, send PAIR-DONE: your summary is kept. Otherwise continue the work.'


def done_parts(applied):
    return ('From your reply: ' + ', '.join(applied) + '; only the ending waits. ') if applied else ''


# The relay line under an answer to the top when nothing else stops a clean end (decision: relay-finish-v4-0-6).
FINISH_HINT = ("Check the whole task and the human's conditions for ending. If the agreed work is complete, end with PAIR-DONE. "
               'Otherwise continue it.')
REMINDER = ('The work you gave out has all closed, and the PC is set to shut down once relays finish: this relay keeps '
            'it on. If the whole job is finished, end the relay with PAIR-DONE. If work remains, continue it. If you '
            'need the human, ask with PAIR-STUCK.')


def drop_and_end(ids):
    """The top's own held drafts are all that stand in the way: the lines that drop them and end in one reply."""
    which = f'draft {ids[0]} is' if len(ids) == 1 else 'drafts ' + ' and '.join(ids) + ' are'
    return (f'Your {which} still held. If its work already reached the right agent, you can drop it and end in one '
            f'reply, with your summary under the last line:\nPAIR-DRAFT {" ".join(ids)} drop\n---\nPAIR-DONE')


def mail_line(kind, item, sender, to):
    return f'{kind}' + (f' on #{item}' if item else '') + f' from the {sender} for the {to}'


def left_open(st):
    """What the relay leaves undone when it stops, for the human's notes: open items, work mail never read, mail that
    may not have arrived, held drafts. Numbers and roles only, never an agent's words. '' when nothing is left."""
    found = []
    items = [i for i in sorted(st.items.values(), key=lambda i: i.number) if i.state == 'open']
    if items:
        found.append('open: ' + ', '.join(f'{label(i)} with the {i.holder}' for i in items))
    for state, words in ((('queued', 'typed', 'held'), 'never read'), (('uncertain',), 'may not have arrived')):
        mail = [m for m in stranded(st) if m.state in state]  # held mail an open item covers is that item, above
        if mail:
            found.append(f'{words}: ' + ', '.join(mail_line(m.kind, m.about, m.sender, m.to) for m in mail))
    drafts = [d for d in st.drafts.values() if d.state == 'open']
    if drafts:
        found.append('drafts not sent: ' + ', '.join(f'{d.id} of the {d.role}' for d in drafts))
    return ('Left at the end: ' + '; '.join(found) + '.') if found else ''


def confirm_handoff(number, rules):
    return (f'Plan #{number} is still open, and a new PAIR-HANDOFF replaces it. To change the plan, send the PAIR-HANDOFF '
            'again; for a question or a correction, use PAIR-REQUEST or PAIR-FYI.'
            + (' No part of that reply was sent: repeat every part you still want.' if rules >= 7 else ''))


def superseded(old, new):
    return f'Plan #{old} is replaced by plan #{new}; its steps that were still waiting are dropped.'


def answer_body(question, text):
    return f'Your question was: "{cut(question, 300)}"\n\n{text}'


def checkpoint(reason):
    return (f'The human paused the work: "{reason}". Finish only what is already running and start nothing new, then '
            'write a short checkpoint as plain text: what is done, what is running or stopped, how to resume.')


RESUMED = 'The human lifted the pause: the relay runs again.'


def resumed(held, ahead=()):
    held, way = ', '.join(map(label, held)) or 'nothing', ', '.join(map(label, ahead))
    return f'{RESUMED} You hold: {held}.' + (f' Not yet with you: {way}.' if way else '')


def failed_left(role, failure):
    """A failure nobody recovered before the relay stopped, for the human's notes (mail.stop)."""
    on = f" on #{failure['item']}" if failure.get('item') else ''
    return f"The {role}'s turn{on} stopped on an error ({failure.get('error')}) and was never tried again."
