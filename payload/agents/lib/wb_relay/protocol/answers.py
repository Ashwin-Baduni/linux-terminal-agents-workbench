"""Which item an answer is about when it names none, under revision 3 of version 4's rules (decision:
rules-revision-3). Relays saved under revisions 1 and 2 keep their rules (requests.py takes these only when the state's
rules are 3 or more).

Under the older rules an unnumbered PAIR-REPLY, a progress note or a wait could land on the member's only open item even
when the turn had been started by another item: a late answer to a cancelled request then answered its replacement. Now:

  a number the member gave                      that item, as before
  else the item that started the turn           when it was given to this member, open or not: a closed one makes the
                                                answer a late report (a reply, a note) or a fault (a result, a wait)
  else the member's only open item              only for a turn no item started
  else nothing                                  an unclear reference needs a number

A plan held by a member with nobody under it (the relay of three's coder): plain text on it is progress and leaves it
open; only a valid PAIR-RESULT completes it.

A held draft's correction never closes work by inference: on a repair turn whose delivery also brought other work (a
new request or plan, a withdrawal), an answer that names no item is held, with the old item and the draft named, so the
member says which item it answers or drops the draft. A repair that comes alone keeps the older rule.

The READY rule (policy.py): before the relay runs, a member joins only by the end of the turn its brief started."""
from . import registry
from .types import EXPECTS_REPLY, Fault

REVISION = 3


def applies(st):
    return st.rules >= REVISION


def target(turn, mine):
    """The item an unnumbered answer is about (see the module notes), or None. mine: the member's open items of the
    kinds the answer can be about."""
    bound = turn.bound
    if bound is not None:
        return bound if bound.holder == turn.role else None
    return mine[0] if len(mine) == 1 else None


def progress_about(turn, mine, receiver):
    """The item an unnumbered progress note to receiver is about: (item, how) or (None, None)."""
    found = target(turn, mine)
    if found is None or found.issuer != receiver:
        return None, None
    return found, 'progress' if found.state == 'open' else 'late'


def wait_item(st, turn, left):
    """The item an unnumbered PAIR-WAIT is about: (number, fault). A turn started by an item of this member that has
    closed asks for a number; no item and no single open one: the member's own job (0)."""
    bound = turn.bound if turn.bound is not None and turn.bound.holder == turn.role else None
    if bound is not None and bound.number in left:
        return bound.number, None
    if bound is not None:
        from . import receipt   # here: it reaches this module
        yours = receipt.listed(st, [st.items[n] for n in left])
        return None, Fault('wait-target', 0, f'PAIR-WAIT: #{bound.number}, the item this turn was about, is closed; '
                                             f'name the item you wait on (yours: {yours}), or leave the number out for '
                                             'your own job only when you hold nothing')
    return (left[0] if len(left) == 1 else 0), None


def plain_on_plan(st, topo, turn, target_item):
    """Plain text from a plan holder with nobody under it, on its open plan: progress, never the result."""
    return applies(st) and target_item.kind == 'plan' and not topo.children(turn.role)


def repair_faults(st, turn, reading, leaf):
    """On a repair turn that also brought other work, an answer that names no item is held (see the module notes)."""
    if not applies(st) or 'repair' not in turn.kinds:
        return []
    if not (set(turn.kinds) & (set(EXPECTS_REPLY) | {'cancel'})):
        return []
    unnamed = [p for p in reading.parts if p.word in ('REPLY', 'RESULT') and p.number is None]
    spare = ('DRAFT', 'NOTHING') if st.rules >= 6 else ('DRAFT',)   # revision 6: text above PAIR-NOTHING answers too
    plain = leaf and reading.preamble.strip() and not [p for p in reading.parts if p.word not in spare]
    drafts = sorted({d for d in st.drafts if st.drafts[d].role == turn.role and st.drafts[d].state == 'open'})
    if not unnamed and not plain:
        return []
    named = ', '.join(drafts) or 'the held reply'
    return [Fault('repair-number', unnamed[0].line if unnamed else 0,
                  f'this delivery brings a repair for {named} beside new work, so the answer must name its item: '
                  f'PAIR-REPLY #N or PAIR-RESULT #N for the old item or the new one, or drop the draft with '
                  f'PAIR-DRAFT {drafts[0] if drafts else "D1"} drop')]


# --- what a reply's drafts and waits must hold (requests.decide) -----------------------------------------------------
def draft_lines(topo, turn, reading):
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


def fill_loose_drafts(st, turn, parts):
    """PAIR-DRAFT D3 with a bare header: the header sends the held text as it was."""
    named = [d for p in parts if p.word == 'DRAFT' and not p.drop for d in p.drafts]
    bare = [p for p in parts if p.word in registry.SENDING and not p.body.strip()]
    if len(named) == 1 and len(bare) == 1 and named[0] in st.drafts and st.drafts[named[0]].loose:
        bare[0].body = st.drafts[named[0]].text


def closing_conflict(st, turn, effects, part):
    """Revision 4: a wait on the item a reply or result in the same reply closes, named or (unnumbered) the item the
    turn is about. The fault keeps its code and says which word closes it and the two ways out (decision:
    rules-revision-4); a reply that is only progress (a plan, a parent with open work) closes nothing and is no
    conflict."""
    if st.rules < 4:
        return None
    number = part.number
    if number is None:
        bound = turn.bound
        number = bound.number if bound is not None and bound.holder == turn.role else None
    closer = next((e for e in effects if e.get('closes') is not None and e['closes'] == number), None)
    if closer is None:
        return None
    item, word = st.items[number], 'RESULT' if closer['kind'] == 'result' else 'REPLY'
    what = 'the result' if word == 'RESULT' else 'the reply'
    wait = f'PAIR-WAIT #{number}' if part.number is not None else 'PAIR-WAIT'
    # Revision 5: what the hold keeps to judge a correction, and the note's ways out (decision: rules-revision-5).
    about = {'kind': closer['kind'], 'item': number, 'body': closer['body'], 'issuer': item.issuer,
             'reason': bool(part.body.strip())} if st.rules >= 5 else None
    return Fault('wait-target', part.line, f'PAIR-{word} #{number} would close #{number}. {wait} needs it open',
                 fix=f'If finished, resend {what} without the wait. If your job is running, send the wait without '
                     f'{what}. Use PAIR-FYI {item.issuer} #{number} for progress.', about=about)


def conflict_of(faults, parts, preamble, named):
    """Revision 5: what a draft held for the closing conflict keeps (an empty retry keeps the first hold's). Simple: the
    closer and the wait alone, the wait without words of its own, no other fault, no preamble, no other draft named
    (decision: rules-revision-5)."""
    about = next((f.about for f in faults if f.about), None)
    if about is None:
        return None
    closers = [p for p in parts if p.word in ('REPLY', 'RESULT')]
    simple = (len(faults) == 1 and len(parts) == 2 and len(closers) == 1 and closers[0].word.lower() == about['kind']
              and any(p.word == 'WAIT' for p in parts) and not about['reason'] and not preamble.strip() and not named)
    return {'kind': about['kind'], 'item': about['item'], 'body': about['body'].strip(), 'simple': simple}


def corrected_exactly(st, draft, role, parts, before):
    """Revision 5: whether this reply, applied, is the exact correction of a simple conflict draft: its author; the
    same kind of closer with the same number written out; the same words once its ends are trimmed; and the closing
    send really happened: the item went from open to answered, its message queued (not a late report, a progress
    update or a reply the loop check held). before: the item's state before the reply was applied."""
    conflict = draft.conflict
    if not conflict or not conflict['simple'] or draft.role != role or before != 'open':
        return False
    word, number, body = conflict['kind'].upper(), conflict['item'], conflict['body']
    if not body or not any(p.word == word and p.number == number and p.body.strip() == body for p in parts):
        return False
    item = st.items.get(number)
    return bool(item and item.state == 'answered' and any(
        m.sender == role and m.kind == conflict['kind'] and m.about == number and m.state == 'queued'
        and m.body.strip() == body for m in st.messages.values()))


def correction(ids, conflict):
    """Revision 5's way out of a reply or result and a wait on the item it closes: the draft line first, with every
    linked draft, then what to keep when finished and when the job still runs, each with its real number. How to give
    the draft up is the relay line under the note (footer.py)."""
    n, word = conflict['item'], conflict['kind'].upper()
    what = 'answer' if word == 'REPLY' else 'result'
    return (f'Start the correction with PAIR-DRAFT {" ".join(ids)} on its own line, then --- on its own line. Below '
            f'that, keep the other intended parts. If finished, keep PAIR-{word} #{n} and its {what}, leaving out the '
            f'wait. If the job is still running, keep PAIR-WAIT #{n} with its time and leave out the '
            f'{conflict["kind"]}. For progress use PAIR-FYI {conflict["issuer"]} #{n}.')


# --- the parts of a reply that name no item --------------------------------------------------------------------------
def bind_waits(st, turn, effects):
    """A wait belongs to one item: the one it names, else the one this turn is about, else the only one left once
    this reply's own closures are counted, else the agent's own job (0). (faults, effects) for requests.decide."""
    from . import grammar, receipt, waits
    from .requests import WAIT_DEFAULT, WAIT_MAX, WAIT_MIN, held
    faults, closing = [], {e.get('closes') for e in effects}
    left = [i.number for i in held(st, turn.role) if i.number not in closing]
    for effect in [e for e in effects if e['do'] == 'wait']:
        part = effect.pop('part')
        conflict = closing_conflict(st, turn, effects, part)
        if conflict:
            faults.append(conflict)
            continue
        if part.number is not None and part.number not in left:
            had = [n for n in left if not receipt.untyped(st, st.items[n])]
            faults.append(Fault('wait-target', part.line, f'PAIR-WAIT #{part.number}: you hold no open item '
                                                          f'#{part.number} (yours: {", ".join(f"#{n}" for n in had) or "none"})'))
            continue
        if part.number is not None and receipt.untyped(st, st.items[part.number]):
            faults.append(receipt.fault(st, 'WAIT', part, st.items[part.number]))
            continue
        bound = turn.bound.number if turn.bound else None
        number = part.number if part.number is not None else bound if bound in left else left[0] if len(left) == 1 else 0
        if part.number is None and applies(st):
            number, fault = wait_item(st, turn, left)
            if fault:
                faults.append(fault)
                continue
        if part.number is None and number and receipt.unreceived(st, st.items[number]):
            number = 0   # revision 6: an implied wait needs received work, else it is for the member's own job
        estimate = st.items[number].estimate if number else None
        if part.clock is not None:
            seconds = waits.delay(turn.now, turn.clock, part.clock, WAIT_MIN, WAIT_MAX)
            if seconds is None:
                faults.append(waits.fault(part, number))
                continue
            effect.update(item=number, seconds=seconds, reason=part.body)
            continue
        seconds = grammar.seconds(part.span)
        if st.rules >= 10 and part.span and not seconds:
            faults.append(waits.fault(part, number))
            continue
        seconds = seconds or (min(estimate, WAIT_MAX) if estimate else WAIT_DEFAULT)
        effect.update(item=number, seconds=min(max(seconds, WAIT_MIN), WAIT_MAX), reason=part.body)
    return faults, effects


def leaf(st, topo, turn, reading):
    """What a worker's plain text is (requests module: the leaf rule)."""
    from . import receipt   # here, both: they reach this module
    from .requests import held, issued
    body, lead, target = reading.preamble.strip(), topo.lead(turn.role), turn.bound
    waits = any(p.word == 'WAIT' for p in reading.parts)
    if target and target.holder == turn.role and turn.origin == 'relay' and target.kind in EXPECTS_REPLY:
        if receipt.unreceived(st, target):
            return []   # revision 6: the text answers nothing it has not read, and stays in its own chat
        if target.state != 'open':
            return [{'do': 'send', 'to': target.issuer, 'kind': 'fyi', 'body': body, 'about': target.number, 'how': 'late'}]
        if waits or issued(st, turn.role, parent=target.number) or plain_on_plan(st, topo, turn, target):
            return [{'do': 'send', 'to': target.issuer, 'kind': 'fyi', 'body': body, 'about': target.number,
                     'how': 'progress' if waits else 'update'}]
        return [{'do': 'send', 'to': target.issuer, 'kind': 'reply', 'body': body, 'about': target.number,
                 'closes': target.number}]
    mine = [i for i in held(st, turn.role) if i.issuer == lead]
    if not mine or all(receipt.unreceived(st, i) for i in mine):
        return []  # It owes its lead nothing: the text stays in its own chat.
    send = {'do': 'send', 'to': lead, 'kind': 'fyi', 'body': body}
    if len(mine) == 1 and not (applies(st) and turn.bound is not None) \
            and not receipt.unreceived(st, mine[0]):   # revision 3: no item started it
        send.update(about=mine[0].number, how='progress')
    return [send]


def header_fix(st, topo, author, word, named, number):
    """The form to send for a header the relay could not read (revision 7; grammar.unreadable), with the real receiver
    and number where there is only one possibility. PAIR-ASK with a name is never guessed: both ways are given."""
    if word == 'ASK':
        return ('To ask the human, put PAIR-ASK alone on its line and the question under it. To ask an agent, use '
                f'PAIR-REQUEST {named or "and its role"}.')
    form = f'PAIR-{word}'
    if word in ('REQUEST', 'FYI', 'NOW'):
        item, partners = st.items.get(number), topo.partners(author)
        other = item and (item.issuer if item.holder == author else item.holder if item.issuer == author else None)
        to = next((r for r in (named, other) if r in partners), partners[0] if len(partners) == 1 else None)
        if to is None:
            return f'Put the receiver\'s role after {form}, alone on its line, and the text under it.'
        form += f' {to}'
    if number is not None and word not in ('REQUEST', 'NOTE', 'NOTHING', 'STUCK', 'DONE', 'HANDOFF'):
        form += f' #{number}'
    return f'Send it as {form} alone on its line, with any text under it.'


def wrong_name(topo, part, effect):
    """Revision 7: why the member named on PAIR-HANDOFF, PAIR-RESULT or PAIR-REPLY is not who it goes to, as a Fault;
    None when it is, and the name is read as if it were not there."""
    to = (effect or {}).get('to') or (topo.plan_holder if part.word == 'HANDOFF' else None)
    if part.named == to or to is None:
        return None
    form = f'PAIR-{part.word}' + (f' #{part.number}' if part.number is not None else '')
    return Fault('wrong-name', part.line, f'PAIR-{part.word} names the {part.named}, and it goes to the {to}',
                 fix=f'Send it as {form} alone on its line, without a name.')
