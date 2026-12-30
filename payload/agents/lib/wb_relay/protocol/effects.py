"""Carrying out a checked reply: the mail it sends, the items it opens and closes, its waits, notes and questions.
Every effect here was validated by requests.decide first.

Closure needs delivery (round 1, finding 3): a reply or result the loop check holds does not close its item; the item
stays open with the held result attached until it is released. ACCEPT and CANCEL act on the exact item they name; a
withdrawn request that was never typed is dropped, one already seen gets a note to stop. Nothing replaces anything
implicitly: a new hand-off over an open plan needs the planner's confirmation."""
from . import finish, mail, notes, questions, recovery, requests, unattended
from .types import Effect, Question, Timer


def apply(st, topo, turn, effects):
    """The outcomes of a checked reply's effects, in order: reports first, then waits, and PAIR-DONE last, judged
    against the state the rest left (finish.judge; decision: relay-finish-v4-0-6)."""
    parent = requests.context(st, turn)
    outcomes, first = [], [e for e in effects if e['do'] not in ('wait', 'done')]
    for effect in first:
        outcomes += DO[effect['do']](st, topo, turn, effect, parent)
    # Revision 4: the turn's explicit notes as one report on the human's task its author holds, before its waits count.
    unattended.noted(st, turn, [e['text'] for e in first if e['do'] == 'note'])
    for effect in [e for e in effects if e['do'] == 'wait']:
        outcomes += DO[effect['do']](st, topo, turn, effect, parent)
    for effect in [e for e in effects if e['do'] == 'done']:
        outcomes += finish.judge(st, topo, turn, effect, applied(outcomes))
    return outcomes or [Effect('quiet', turn.role)]


def applied(outcomes):
    """What a reply's other parts did, in words, for the confirmation: ids only."""
    words = {'resolved': lambda o: o.detail, 'note': lambda o: 'your note saved', 'accepted': lambda o: f'{o.detail} accepted',
             'cancelled': lambda o: f'{o.detail} withdrawn'}
    return [words[o.what](o) for o in outcomes if o.what in words]


def send(st, topo, turn, effect, parent):
    role, to, kind, body, now = turn.role, effect['to'], effect['kind'], effect['body'], turn.now
    about = effect.get('about')
    if kind in ('request', 'plan'):
        if role == topo.top:
            finish.cancel(st, role)   # newer work: an ending the top asked for is no longer its decision
        for old in effect.get('replaces') or ():
            supersede(st, topo, old, now)
        item = mail.open_item(st, kind, role, to, body, now, parent=parent.number if parent else None,
                              estimate=effect.get('estimate'))
        about = item.number
        if effect.get('replaces'):
            st.prefaces.setdefault(to, []).append(notes.superseded(effect['replaces'][-1], about))
    held, said = recovery.loop(st, topo, role, to, body, about, now) if kind in ('request', 'fyi', 'reply') else (False, [])
    message = mail.queue(st, to, role, kind, body, now, about=about, how=effect.get('how'), urgent=effect.get('urgent'),
                         state='held' if held else 'queued')
    closes = effect.get('closes')
    if closes and held:
        st.items[closes].held_result = message.id  # It never reached the issuer: the item stays open.
    elif closes:
        mail.close_item(st, closes, 'answered', now)
    item = st.items.get(about) if about else None
    if item and item.holder == role:
        st.incidents.pop(about, None)  # its holder moved it (a report is new only when it reaches its reader: mail.started)
    return [Effect('sent', role, f'{kind} to the {to}' + (' (held: a loop)' if held else ''), item=about)] + said


def accept(st, topo, turn, effect, parent):
    item, role = st.items[effect['number']], turn.role
    mail.close_item(st, item.number, 'accepted', turn.now)
    item.accepted_by, item.evidence = role, effect['evidence']
    seen = item.delivered is not None or any(
        m.about == item.number and m.kind == 'request' and m.state not in ('queued', 'dropped') for m in st.messages.values())
    for m in st.messages.values():
        if m.about == item.number and m.kind == 'request' and m.state == 'queued':
            m.state = 'dropped'
    for other in {item.holder, item.issuer} - {role}:
        if other != item.holder or seen:  # the holder that never saw the work hears nothing of it
            st.prefaces.setdefault(other, []).append(notes.accepted(role, item.number, effect['evidence']))
    return [Effect('accepted', role, f'#{item.number}', item=item.number)]


def cancel(st, topo, turn, effect, parent):
    item = st.items[effect['number']]
    typed = [m for m in st.messages.values() if m.about == item.number and m.kind in ('request', 'plan')
             and m.state not in ('queued', 'dropped')]
    mail.close_item(st, item.number, 'withdrawn', turn.now)
    for m in st.messages.values():   # never typed: given up now, so nothing waits on it
        if m.about == item.number and m.kind in ('request', 'plan') and m.state == 'queued':
            m.state = 'dropped'
    if typed or item.delivered is not None:  # a plan's bracket says plan (decision: relay-texts-v4-0-4)
        mail.queue(st, item.holder, turn.role, 'cancel', notes.cancelled(item.number, turn.role), turn.now, about=item.number,
                   what=f'plan #{item.number} withdrawn' if item.kind == 'plan' else None)
    said = '' if typed or item.delivered is not None else ' (never typed)'
    return [Effect('cancelled', turn.role, f'#{item.number}' + said, item=item.number)]


def supersede(st, topo, old, now):
    mail.close_item(st, old, 'superseded', now)
    for child in requests.open_below(st, old):
        mail.close_item(st, child.number, 'withdrawn', now)


def note(st, topo, turn, effect, parent):
    st.notes.append((turn.now, turn.role, 'note', effect['text']))
    return [Effect('note', turn.role, effect['text'])]


def ask(st, topo, turn, effect, parent, blocking=False):
    if not blocking and '?' not in effect['text']:
        return note(st, topo, turn, effect, parent)  # no question in it: kept as a note
    stopped = unattended.stuck_again(st, turn.role, effect['text'], turn.now) if blocking else None
    if stopped is not None:
        return stopped  # on notice after its question expired under the shutdown
    number = st.next('question')
    st.questions[number] = Question(number, turn.role, effect['text'], blocking, turn.now)
    questions.opened(st, st.questions[number], turn.now)
    return [Effect('stuck' if blocking else 'question', turn.role, effect['text'], tone='problem')]


def wait(st, topo, turn, effect, parent):
    key = (turn.role, effect['item'])
    renewals = st.timers[key].renewals + 1 if key in st.timers else 0
    st.timers[key] = Timer(turn.role, effect['item'], turn.now + effect['seconds'], effect['reason'], renewals=renewals)
    detail = f"{int(effect['seconds'] // 60)} minutes"
    if st.rules >= 10:
        item = f"#{effect['item']} " if effect['item'] else ''
        detail = f'{item}until {turn.clock(st.timers[key].due)}'
    return ([Effect('waiting', turn.role, detail, item=effect['item'] or None)]
            + unattended.renewed(st, topo, turn.role, turn.wakes, effect['item'], turn.now))


def confirm(st, topo, turn, effect, parent):
    mail.queue(st, turn.role, 'relay', 'confirm-handoff', notes.confirm_handoff(effect['item'], st.rules), turn.now,
               what='before PAIR-HANDOFF')
    return [Effect('held', turn.role, f"asked to confirm PAIR-{effect['what'].upper()}")]


def draft(st, topo, turn, effect, parent):
    state = 'dropped' if effect['drop'] else 'resent'
    recovery.resolve(st, effect['ids'], state)
    return [Effect('resolved', turn.role, f"{', '.join(effect['ids'])} {state}")]


def settle(st, topo, turn, effect, parent):
    return questions.settle(st, turn.role, effect['question'], effect['text'], turn.now)


DO = {'send': send, 'accept': accept, 'cancel': cancel, 'note': note, 'ask': ask, 'wait': wait, 'settle': settle,
      'confirm': confirm, 'draft': draft, 'quiet': lambda st, topo, turn, e, p: [Effect('quiet', turn.role)],
      'stuck': lambda st, topo, turn, e, p: ask(st, topo, turn, e, p, blocking=True)}
