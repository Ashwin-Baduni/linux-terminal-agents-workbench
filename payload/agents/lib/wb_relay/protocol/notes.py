"""Every text the relay writes into a message: the bracket over each message, the relay line under a delivery (what the
receiver can do with this item), the reminder after a compaction, and the relay's notes. Built from the topology and
the registry; no role is named here except through them. Notes state facts and the next legal action; they quote an
agent only where D4 allows (see recovery.escalation)."""
from . import registry
from .types import stranded

BIG = ('fable', 'opus', 'mythos', 'astra')  # Models that get the short relay line; any other or unknown, the long one.
AGAIN = ('Your conversation was compacted, so this is the brief again. Carry on where you were. A reply of only READY '
         'is not passed on.')
ACTIVATION = ('The relay is ready. Continue the task already agreed in this conversation. Send work under its relay '
              'header. If you have no task yet, reply PAIR-NOTHING and wait for the human.')
CLEARED = ('Your conversation was cleared, so this is the brief again. What you hold comes next, with the words you '
           'were given. A reply of only READY is not passed on.')
CLEARED_WHY = 'your conversation was cleared'
URGENT = ('Sent while you work, to read now: change course if it asks you to, then carry on. What you are working on '
          'stays yours; answer it as usual.')
# The third note in a row on the same fault says it is the last (recovery.MAX_REPAIRS).
LAST_REPAIR = 'This is the last note on this fault: a reply with the same fault is held without another note.'
NOT_READY = ('The relay starts once every agent has replied READY to its brief, and your reply was something else. '
             'Reply READY.')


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
                'late': f'late report on {n} · it was already closed', 'correction': f'about {n}'}.get(how, 'FYI · no reply expected')
    return ('urgent · ' if urgent else '') + text


def bracket(st, message):
    tail = f' · {message.what}' if message.what else ''
    return f'[{who(st, message.sender)} → {who(st, message.to)}{tail}]'


def footer(st, topo, role, batch, big, held):
    """The relay's line at the end of a delivery: what the receiver can do with what it got. held(role) lists the
    receiver's open items."""
    first = next((m for m in batch if m.kind in ('task', 'plan', 'request')), batch[0])
    item = st.items.get(first.about) if first.about else None
    n, kind = (item.number if item else None), first.kind
    short, more = '', ''
    if kind == 'request' and item and item.state == 'open':
        short = f'Finished #{n}? Put PAIR-REPLY #{n} on its own line, then the result.'
        if item.estimate:
            short += f' The {item.issuer} expects at least {int(item.estimate // 60)} minutes: once your job runs, PAIR-WAIT #{n} with the time it needs.'
        more = f'Progress for the {item.issuer}: PAIR-FYI {item.issuer} #{n}. Need an answer first? PAIR-REQUEST {item.issuer}.'
    elif kind == 'plan' and item:
        short = f'Done with plan #{n}? Put PAIR-RESULT #{n} on its own line, then the checked result.'
        more = f'Give the steps out with PAIR-REQUEST {topo.children(role)[0]}.' if topo.children(role) else ''
    elif kind == 'task':
        short = ' '.join(task_moves(topo, role)) + ' When the whole task is done and checked: PAIR-DONE.'
        more = 'Text under no header reaches nobody.'
    elif kind in ('check-in', 'wake', 'retry', 'reconcile') and item and item.state == 'open':
        finish = {'plan': f'PAIR-RESULT #{n}', 'task': 'PAIR-DONE'}.get(item.kind, f'PAIR-REPLY #{n}')
        short = f'Finished {label(item)}? {finish}. Your own job for it still running? PAIR-WAIT #{n} with the time it needs.'
        more = f'Need an answer first? PAIR-REQUEST {topo.lead(role)}.' if topo.lead(role) else ''
    elif kind == 'wake':
        short = 'Report what your job produced, or PAIR-WAIT with the time it still needs.'
    elif kind == 'fyi' and item and item.state == 'open' and item.issuer == role and item.kind == 'request':
        short = f'#{n} stays open. Checked the finished work? PAIR-ACCEPT #{n}, with what you checked under it.'
    elif kind == 'fyi':
        short, more = 'For information: nothing opens or closes.', 'Nothing to send? PAIR-NOTHING.'
    elif kind in ('reply', 'result') and item:
        short = f'{label(item).capitalize()} is answered: no acknowledgement needed.'
        if role == topo.top and [i.kind for i in held(role)] == ['task']:
            short += ' Next step, or PAIR-DONE once the whole task is checked.'
        more = 'Nothing to send? PAIR-NOTHING.'
    elif kind == 'repair':
        d = first.draft
        short = f'Your fixed reply to this note resends draft {d}. To give it up: PAIR-DRAFT {d} drop.'
    elif kind == 'cancel' and item:
        short = f'Stop work on #{n}. Say in one line what you had already changed.'
    elif kind == 'answer':
        short = "Use the human's answer to continue."
    elif kind == 'escalation' and item:
        holder = item.holder
        short = (f'Ask the {holder} for an update on #{n}'
                 + (f', withdraw it (PAIR-CANCEL #{n})' if item.issuer == role else '')
                 + (f', or raise it with PAIR-REQUEST {topo.lead(role)}.' if topo.lead(role) else ', or ask the human with PAIR-ASK.'))
    if not short:
        return ''
    return short if big or not more else f'{short} {more}'


def task_moves(topo, role):
    moves = [(f'Hand the {child} a plan under PAIR-HANDOFF.' if child == topo.plan_holder and role == topo.planner
              else f'Give the {child} work under PAIR-REQUEST {child}.') for child in topo.children(role)]
    return moves or ['Do the task and report it.']


def label(item):
    return {'plan': f'plan #{item.number}', 'task': f'the task #{item.number}'}.get(item.kind, f'#{item.number}')


def leaf_rule(topo, role):
    lead = topo.lead(role)
    return (f'When you finish a request, put PAIR-REPLY #41 on its own line and the answer under it. Plain text alone '
            f'answers the request that started your turn and goes to the {lead}. Progress: PAIR-FYI {lead} #41.')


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


def human_line(topo, role):
    """Added to what the human types to an agent: their talk stays private, and how an agent passes something on."""
    partners = topo.partners(role)
    example = f'PAIR-FYI {partners[0]}'
    how = (f'put it under PAIR-FYI {partners[0]}' if len(partners) == 1 else f'put it under its header, for example {example}')
    return f'(Relay: this message is from the human, not another agent. Your answer stays with them. To pass something on, {how}.)'


# --- the relay's notes ---------------------------------------------------------------------------------------------------
def repair(draft, faults, parts):
    sent = [f'your PAIR-{p.word}' + (f' to the {p.to}' if p.to else '') for p in parts if p.word in registry.SENDING]
    what_ = (' (' + ', '.join(sent) + ')') if sent else ''
    fixes = ' '.join(dict.fromkeys(registry.FAULTS[f.code] for f in faults))
    return (f'Draft {draft.id}{what_} was held: {"; ".join(f.detail for f in faults)}. No part of it was delivered. '
            f'{fixes} Send the whole reply again, fixed.')


def loose(draft, partners):
    forms = ' or '.join(f'PAIR-REQUEST {p}' for p in partners)
    return (f'Draft {draft.id} had no header, so nobody got it. If it was for someone, send it under its header; to send '
            f'it as it is, reply with only PAIR-DRAFT {draft.id} and the header ({forms}). If it was for nobody, write '
            f'PAIR-DRAFT {draft.id} drop.')


def checkin(item, stage, minutes):
    return (f'Check-in on {label(item)}: you hold it and nothing is running.' if stage == 0 else
            f'Second check-in on {label(item)}: nothing has moved for {minutes} minutes.')


def escalation(st, item, minutes, attempts, received, quote):
    seen = '' if not attempts else (f' {attempts} check-in{"s" if attempts != 1 else ""} {"were" if attempts != 1 else "was"} '
                                    f'typed to it; {received} started a turn.')
    text = (f'{label(item).capitalize()} ({item.kind} from the {item.issuer}) is with the {item.holder} '
            f'({st.members[item.holder]}). It has not moved for {minutes} minutes.{seen}')
    return text + (f' Its last report to you on #{item.number}: "{quote}"' if quote else '')


def alert(item, holder, minutes, why):
    return f'{label(item).capitalize()} is with the {holder} and has not moved for {minutes} minutes: {why}.'


def uncertain(st, message, item):
    on = f' ({what(message.kind, message.about, None).split(" · ")[0]} from the {message.sender})' if item else ''
    return (f'A message for the {message.to} ({st.members[message.to]}){on} may not have arrived: it started no turn. It '
            'is not typed again. Ask the ' + message.to + ' about it, or send it again.')


def reconcile(item, why):
    return (f'Your turn on {label(item)} ended before you answered it ({why}). {label(item).capitalize()} is still yours: '
            'carry on, or answer it if you had finished.')


def restate(item):
    """An item its holder lost with its conversation, in the words it was given (they were addressed to it)."""
    return (f'Your conversation was cleared while you held {label(item)} from the {item.issuer}. It is still yours. It '
            f'said:\n\n{item.body}')


def loop(a, b, count, items):
    on = (' on ' + ', '.join(f'#{n}' for n in items)) if items else ''
    return (f'The {a} and the {b} have exchanged {count} near-identical messages{on}. The last one is held; nothing of it '
            'is closed. Tell them what to do next.')


def cut(text, limit):
    """Text on one line, cut to limit with a visible mark, so its reader knows something is missing."""
    text = ' '.join(text.split())
    return text if len(text) <= limit else text[:limit - 1] + '…'


def accepted(role, item, evidence):
    return f'The {role} accepted #{item}: {cut(evidence, 200)}'


def cancelled(item, issuer):
    return f'Stop work on #{item}: the {issuer} withdrew it.'


def confirm_done(open_items, unread=(), drafts=()):
    """open_items: item numbers; unread: (kind, item, sender, receiver) of mail not read yet (types.stranded); drafts:
    (draft id, author) of replies the relay still holds. Ids and roles only, never a draft's words."""
    text = ('Still open: ' + ', '.join(f'#{n}' for n in open_items) + '. ') if open_items else ''
    if unread:
        text += 'Not read yet: ' + ', '.join(mail_line(*m) for m in unread) + '. '
    if drafts:
        text += ('Held, never sent: ' + ', '.join(f'draft {d} of the {role}' for d, role in drafts)
                 + ' (its author resends it, or gives it up with PAIR-DRAFT <id> drop). ')
    return text + 'Accept, answer or cancel what is open, or send PAIR-DONE again to end anyway.'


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


def confirm_handoff(number):
    return (f'Plan #{number} is still open, and a new PAIR-HANDOFF replaces it. To change the plan, send the PAIR-HANDOFF '
            'again; for a question or a correction, use PAIR-REQUEST or PAIR-FYI.')


def superseded(old, new):
    return f'Plan #{old} is replaced by plan #{new}; its steps that were still waiting are dropped.'


def answer_body(question, text):
    return f'Your question was: "{cut(question, 300)}"\n\n{text}'


def checkpoint(reason):
    return (f'The human paused the work: "{reason}". Finish only what is already running and start nothing new, then '
            'write a short checkpoint as plain text: what is done, what is running or stopped, how to resume.')


def resumed(held):
    return 'The human lifted the pause: the relay runs again. You hold: ' + ', '.join(label(i) for i in held) + '.'
