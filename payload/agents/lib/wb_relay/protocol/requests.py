"""What a reply's parts do to the work items: the task, plans and requests. decide() checks every part against the
topology and the items and returns (faults, effects); with any fault the caller holds the reply and nothing changes.
Each registered word has one handler here (HANDLERS), keyed by its registry effect.

The leaf rule: a role that leads nobody may answer in plain text. On a turn a delivery about an item it holds
started, its text is the reply that closes it (progress when it also waits, an update while work it asked for below
is open); on its own turn the text goes to its lead as an FYI. Length plays no part, and nothing is guessed."""
from dataclasses import dataclass

from . import answers, grammar, registry
from .types import EXPECTS_REPLY, MINUTE, Fault

WAIT_DEFAULT, WAIT_MIN, WAIT_MAX = 30 * MINUTE, 1 * MINUTE, 240 * MINUTE
LOOSE_WORDS = 12  # A hub's text with no header reaches nobody; above this count the hub is also asked who it was for.


@dataclass
class Turn:
    role: str
    origin: str             # 'relay' (a delivery started it), 'auto' (its own tool), 'you' (the human)
    now: float
    bound: object = None    # the Item the delivery that started it is about
    kinds: tuple = ()       # the kinds of that delivery's messages
    confirm: str = None     # a confirmation that delivery asked for: 'done', 'handoff'
    wakes: tuple = ()       # (message id, item) of the wake messages in that delivery (unattended.renewed)
    messages: tuple = ()    # the ids of that delivery's messages (a confirmation counts only on its own: finish.judge)


# --- items ------------------------------------------------------------------------------------------------------------
def held(st, role, kinds=None):
    return [i for i in sorted(st.items.values(), key=lambda i: i.number)
            if i.holder == role and i.state == 'open' and (kinds is None or i.kind in kinds)]


def issued(st, role, parent='any'):
    return [i for i in sorted(st.items.values(), key=lambda i: i.number)
            if i.issuer == role and i.state == 'open' and (parent == 'any' or i.parent == parent)]


def open_below(st, number):
    found, frontier = [], [number]
    while frontier:
        parent = frontier.pop(0)
        children = [i for i in st.items.values() if i.parent == parent]
        found += [child for child in children if child.state == 'open']
        frontier += [child.number for child in children]
    return sorted(found, key=lambda i: i.number)


def context(st, turn):
    """The open item a turn works on; what it asks for in the turn becomes that item's child."""
    bound = turn.bound
    if bound and bound.state == 'open' and bound.holder == turn.role:
        return bound
    if bound and bound.issuer == turn.role and bound.parent and st.items[bound.parent].holder == turn.role:
        return st.items[bound.parent]
    mine = held(st, turn.role)
    return ([i for i in mine if i.kind in ('plan', 'task')] or mine or [None])[-1]


def label(item):
    return {'plan': f'plan #{item.number}', 'task': f'the task #{item.number}'}.get(item.kind, f'#{item.number}')


# --- the handlers: (st, topo, turn, part) -> (fault or None, effect or None) ---------------------------------------
def _receiver(topo, turn, part):
    if part.to == turn.role:
        return Fault('that-is-you', part.line, f'PAIR-{part.word} {part.to}: that is you')
    if not topo.linked(turn.role, part.to):
        via = topo.path(turn.role, part.to)
        return Fault('no-link', part.line, f'you have no link to the {part.to}: give it to the {via}, who passes it on')
    return None


def request(st, topo, turn, part):
    fault = _receiver(topo, turn, part)
    seconds = grammar.seconds(part.span)
    return fault, None if fault else {'do': 'send', 'to': part.to, 'kind': 'request', 'body': part.body, 'estimate': seconds}


def fyi(st, topo, turn, part):
    fault = _receiver(topo, turn, part)
    if fault:
        return fault, None
    send = {'do': 'send', 'to': part.to, 'kind': 'fyi', 'body': part.body, 'urgent': part.word == 'NOW'}
    item = st.items.get(part.number) if part.number is not None else None
    if part.number is not None:
        if item and item.holder == turn.role and item.issuer == part.to:
            send.update(about=item.number, how='progress' if item.state == 'open' else 'late')
        elif item and item.issuer == turn.role and item.holder == part.to and item.state == 'open':
            send.update(about=item.number, how='correction')  # the issuer writes to the holder about its item
        else:
            return Fault('fyi-target', part.line, f'PAIR-{part.word} {part.to} #{part.number}: #{part.number} is not an item '
                                                  f'you hold from the {part.to} or gave it'), None
    elif answers.applies(st):   # revision 3: the item that started the turn, else the only one (answers.py)
        about, how = answers.progress_about(turn, [i for i in held(st, turn.role) if i.issuer == part.to], part.to)
        if about:
            send.update(about=about.number, how=how)
    else:
        bound, mine = turn.bound, [i for i in held(st, turn.role) if i.issuer == part.to]
        about = bound if bound in mine else (mine[0] if len(mine) == 1 else None)
        if about:
            send.update(about=about.number, how='progress')
    return None, send


def reply(st, topo, turn, part):
    mine = held(st, turn.role, ('request', 'plan'))
    target = st.items.get(part.number) if part.number is not None else answers.target(turn, mine) \
        if answers.applies(st) else (turn.bound if turn.bound in mine else mine[0] if len(mine) == 1 else None)
    if target and target.holder == turn.role and target.kind in ('request', 'plan'):
        if target.state != 'open':  # R5: a late report keeps its number
            return None, {'do': 'send', 'to': target.issuer, 'kind': 'fyi', 'body': part.body, 'about': target.number,
                          'how': 'late'}
        if target.kind == 'plan' or issued(st, turn.role, parent=target.number):
            return None, {'do': 'send', 'to': target.issuer, 'kind': 'fyi', 'body': part.body, 'about': target.number,
                          'how': 'update'}
        return None, {'do': 'send', 'to': target.issuer, 'kind': 'reply', 'body': part.body, 'about': target.number,
                      'closes': target.number}
    have = ', '.join(f'#{i.number}' for i in mine) or 'none'
    return Fault('reply-target', part.line, f'PAIR-REPLY must name one request you hold (yours: {have})'), None


def accept(st, topo, turn, part):
    item = st.items.get(part.number)
    if item and item.kind == 'request' and item.state in ('answered', 'accepted'):
        return None, {'do': 'quiet'}  # it was closed meanwhile: accepting it again changes nothing
    if not item or item.kind != 'request' or item.state != 'open' or open_below(st, item.number) \
            or not topo.may_accept(turn.role, item.issuer, item.holder):
        return Fault('accept-target', part.line, f'PAIR-ACCEPT #{part.number}: not an open request you asked for, or one '
                                                 'below you, with nothing open under it'), None
    return None, {'do': 'accept', 'number': item.number, 'evidence': part.body}


def cancel(st, topo, turn, part):
    item = st.items.get(part.number)
    if not item or item.state != 'open' or item.issuer != turn.role or item.kind == 'task':
        mine = ', '.join(f'#{i.number}' for i in issued(st, turn.role) if i.kind != 'task') or 'none'
        return Fault('cancel-target', part.line, f'PAIR-CANCEL #{part.number}: not a request you made that is still '
                                                 f'open (yours: {mine})'), None
    return None, {'do': 'cancel', 'number': item.number}


def handoff(st, topo, turn, part):
    running = [i for i in issued(st, turn.role) if i.kind == 'plan']
    if running and turn.confirm != 'handoff':
        return None, {'do': 'confirm', 'what': 'handoff', 'item': running[-1].number}
    return None, {'do': 'send', 'to': topo.plan_holder, 'kind': 'plan', 'body': part.body,
                  'replaces': [i.number for i in running]}


def result(st, topo, turn, part):
    plans = held(st, turn.role, ('plan',))
    target = st.items.get(part.number) if part.number is not None else answers.target(turn, plans) \
        if answers.applies(st) else (turn.bound if turn.bound in plans else plans[0] if len(plans) == 1 else None)
    if target not in plans:
        return Fault('result-target', part.line, 'PAIR-RESULT must name the plan you hold'), None
    below = open_below(st, target.number)
    if below:
        listed = ', '.join(f'#{i.number} with the {i.holder}' for i in below)
        return Fault('plan-open-work', part.line, f'plan #{target.number} still has open work: {listed}'), None
    return None, {'do': 'send', 'to': target.issuer, 'kind': 'result', 'body': part.body, 'about': target.number,
                  'closes': target.number}


def wait(st, topo, turn, part):
    return None, {'do': 'wait', 'part': part}


def done(st, topo, turn, part):
    """PAIR-DONE is judged after the rest of the reply was applied (finish.judge; decision: relay-finish-v4-0-6)."""
    return None, {'do': 'done', 'text': part.body}


def draft(st, topo, turn, part):
    mine = [d for d in part.drafts if d in st.drafts and st.drafts[d].role == turn.role and st.drafts[d].state == 'open']
    if len(mine) != len(part.drafts):
        return Fault('draft-target', part.line, f'PAIR-DRAFT: {", ".join(part.drafts)} is not a draft of yours the relay '
                                                'still holds'), None
    return None, {'do': 'draft', 'ids': part.drafts, 'drop': part.drop}


def simple(do):
    return lambda st, topo, turn, part: (None, {'do': do, 'text': part.body})


HANDLERS = {'request': request, 'reply': reply, 'fyi': fyi, 'accept': accept, 'cancel': cancel, 'handoff': handoff,
            'result': result, 'wait': wait, 'done': done, 'draft': draft, 'nothing': simple('quiet'),
            'note': simple('note'), 'ask': simple('ask'), 'stuck': simple('stuck')}


# --- a whole reply ---------------------------------------------------------------------------------------------------
def decide(st, topo, turn, reading, human=False):
    """(faults, effects) for one reading. human: a turn the human started, where only addressed parts may leave."""
    faults, effects, parts = list(reading.faults), [], reading.parts
    words = [p.word for p in parts]
    if 'NOTHING' in words and len(parts) > 1:
        faults.append(Fault('nothing-with-parts', 0, 'Use PAIR-NOTHING alone, or leave it out and send the parts'))
    if 'RESULT' in words and 'REQUEST' in words:
        faults.append(Fault('result-with-request', 0, 'PAIR-RESULT closes the plan; it cannot come with a new request'))
    if 'DONE' in words and any(w in registry.SENDING for w in words):
        faults.append(Fault('done-with-work', 0, 'PAIR-DONE ends the relay; it cannot come with new work'))
    _fill_loose_drafts(st, turn, parts)
    faults += _draft_lines(topo, turn, reading)
    from .finish import refusals   # here: finish reaches mail, which reaches this module
    faults += refusals(st, reading) + answers.repair_faults(st, turn, reading, turn.role in topo.leaves)
    for part in parts:
        word = registry.WORDS[part.word]
        if not topo.may_use(turn.role, word.who):
            faults.append(Fault('not-your-word', part.line, registry.hint(topo, turn.role, part.word)))
        elif word.body == 'required' and not part.body.strip():
            faults.append(Fault('empty-part', part.line, f'the PAIR-{part.word} part is empty: put the text under it'))
        elif word.body == 'none' and part.body.strip():
            code = 'draft-with-text' if part.word == 'DRAFT' else 'nothing-with-text'
            faults.append(Fault(code, part.line, f'PAIR-{part.word} takes no text under it'))
        elif not human or part.word in registry.SENDING + ('ACCEPT', 'CANCEL', 'DRAFT', 'DONE'):
            fault, effect = HANDLERS[word.effect](st, topo, turn, part)
            faults += [fault] if fault else []
            effects += [effect] if effect else []
    if faults:
        return faults, []
    faults, effects = _bind_waits(st, turn, effects)
    confirms = [e for e in effects if e['do'] == 'confirm']
    if faults or confirms:
        return faults, confirms[:1]
    if not human and not any(w in registry.SENDING for w in words) and reading.preamble:
        if turn.role in topo.leaves:
            effects = _leaf(st, topo, turn, reading) + effects
        elif not parts and turn.origin == 'relay' and grammar.words_in(reading.preamble) > LOOSE_WORDS:
            effects = [{'do': 'loose', 'text': reading.preamble}]
    return [], effects


def _draft_lines(topo, turn, reading):
    """A PAIR-DRAFT line with more than its ids and drop on it, and a PAIR-DRAFT that names a draft to resend with
    nothing to resend it with (no other part; for a worker, no plain text either), are faults: the draft stays held. An
    ID alone cannot mark a draft resent (decision: relay-texts-v4-0-4)."""
    faults, drafts = [], [p for p in reading.parts if p.word == 'DRAFT']
    for part in [p for p in drafts if p.extra]:
        faults.append(Fault('draft-line', part.line, f'line {part.line}: the PAIR-DRAFT line holds only its draft ids, '
                                                     'or its ids and drop'))
    resend = [d for p in drafts if not p.drop and not p.extra for d in p.drafts]
    others = [p for p in reading.parts if p.word != 'DRAFT']
    plain = reading.preamble and turn.role in topo.leaves
    if resend and not others and not plain and not any(p.body.strip() for p in drafts):
        faults.append(Fault('draft-empty', 0, f'{" ".join(resend)} still needs its reply: an ID alone cannot mark a '
                                              'draft resent'))
    return faults


def _fill_loose_drafts(st, turn, parts):
    """PAIR-DRAFT D3 with a bare header: the header sends the held text as it was."""
    named = [d for p in parts if p.word == 'DRAFT' and not p.drop for d in p.drafts]
    bare = [p for p in parts if p.word in registry.SENDING and not p.body.strip()]
    if len(named) == 1 and len(bare) == 1 and named[0] in st.drafts and st.drafts[named[0]].loose:
        bare[0].body = st.drafts[named[0]].text


def _bind_waits(st, turn, effects):
    """A wait belongs to one item: the one it names, else the one this turn is about, else the only one left once
    this reply's own closures are counted, else the agent's own job (0)."""
    faults, closing = [], {e.get('closes') for e in effects}
    left = [i.number for i in held(st, turn.role) if i.number not in closing]
    for effect in [e for e in effects if e['do'] == 'wait']:
        part = effect.pop('part')
        if part.number is not None and part.number not in left:
            faults.append(Fault('wait-target', part.line, f'PAIR-WAIT #{part.number}: you hold no open item '
                                                          f'#{part.number} (yours: {", ".join(f"#{n}" for n in left) or "none"})'))
            continue
        bound = turn.bound.number if turn.bound else None
        number = part.number if part.number is not None else bound if bound in left else left[0] if len(left) == 1 else 0
        if part.number is None and answers.applies(st):
            number, fault = answers.wait_item(st, turn, left)
            if fault:
                faults.append(fault)
                continue
        estimate = st.items[number].estimate if number else None
        seconds = grammar.seconds(part.span) or (min(estimate, WAIT_MAX) if estimate else WAIT_DEFAULT)
        effect.update(item=number, seconds=min(max(seconds, WAIT_MIN), WAIT_MAX), reason=part.body)
    return faults, effects


def _leaf(st, topo, turn, reading):
    body, lead, target = reading.preamble.strip(), topo.lead(turn.role), turn.bound
    waits = any(p.word == 'WAIT' for p in reading.parts)
    if target and target.holder == turn.role and turn.origin == 'relay' and target.kind in EXPECTS_REPLY:
        if target.state != 'open':
            return [{'do': 'send', 'to': target.issuer, 'kind': 'fyi', 'body': body, 'about': target.number, 'how': 'late'}]
        if waits or issued(st, turn.role, parent=target.number) or answers.plain_on_plan(st, topo, turn, target):
            return [{'do': 'send', 'to': target.issuer, 'kind': 'fyi', 'body': body, 'about': target.number,
                     'how': 'progress' if waits else 'update'}]
        return [{'do': 'send', 'to': target.issuer, 'kind': 'reply', 'body': body, 'about': target.number,
                 'closes': target.number}]
    mine = [i for i in held(st, turn.role) if i.issuer == lead]
    if not mine:
        return []  # It owes its lead nothing: the text stays in its own chat.
    send = {'do': 'send', 'to': lead, 'kind': 'fyi', 'body': body}
    if len(mine) == 1 and not (answers.applies(st) and turn.bound is not None):   # revision 3: no item started it
        send.update(about=mine[0].number, how='progress')
    return [send]
