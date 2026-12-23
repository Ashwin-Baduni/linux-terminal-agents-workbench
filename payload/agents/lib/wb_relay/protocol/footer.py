"""The relay line under a delivery: what its receiver can do with what it got, as one short line (the long variant adds
an alternative for models that are not in notes.BIG). It names only moves the relay accepts from that receiver, from
the state at typing time: a reply or result for what it holds, a wait for its own job, PAIR-ACCEPT only with nothing
open below, and under an escalation a request to an agent it is linked to (decision: relay-texts-v4-0-4)."""
from . import receipt, requests
from .notes import label
from .types import MINUTE, WORK_KINDS


def footer(st, topo, role, batch, big, held):
    """The relay's line at the end of a delivery: what the receiver can do with what it got. held(role) lists the
    receiver's open items."""
    first = next((m for m in batch if receipt.expects(m)), batch[0])   # the one the turn is about (mail.bound)
    item = st.items.get(first.about) if first.about else None
    n, kind = (item.number if item else None), first.kind
    short, more = '', ''
    if kind == 'request' and item and item.state == 'open':
        short = f'Finished #{n}? Put PAIR-REPLY #{n} on its own line, then the result.'
        if item.estimate:
            short += (f' The {item.issuer} expects {estimate(item.estimate)}: once your own job runs, PAIR-WAIT #{n} '
                      f'{wait_example(item.estimate)}m with the time it needs.')
        # No routine progress is invited here: it can cost the issuer a turn (decision: relay-sizes-and-purpose).
        more = f'Need an answer first? PAIR-REQUEST {item.issuer}.'
    elif kind == 'plan' and item:
        short = f'Done with plan #{n}? Put PAIR-RESULT #{n} on its own line, then the checked result.'
        more = f'Give the steps out with PAIR-REQUEST {topo.children(role)[0]}.' if topo.children(role) else ''
    elif kind == 'task':
        short = ' '.join(task_moves(topo, role)) + ' When the whole task is done and checked: PAIR-DONE.'
        more = 'Text under no header reaches nobody.'
    elif kind in ('check-in', 'wake', 'retry', 'reconcile') and item and item.state == 'open' \
            and receipt.untyped(st, item):
        short = f'#{n} has not reached you yet; answer it once you have read it.'
    elif kind in ('check-in', 'wake', 'retry', 'reconcile') and item and item.state == 'open':
        finish = {'plan': f'PAIR-RESULT #{n}', 'task': 'PAIR-DONE'}.get(item.kind, f'PAIR-REPLY #{n}')
        short = f'Finished {label(item)}? {finish}. Your own job for it still running? PAIR-WAIT #{n} with the time it needs.'
        more = f'Need an answer first? PAIR-REQUEST {topo.lead(role)}.' if topo.lead(role) else ''
    elif kind == 'wake':
        short = 'Report what your job produced, or PAIR-WAIT with the time it still needs.'
    elif kind == 'fyi' and item and item.state == 'open' and item.issuer == role and item.kind == 'request' \
            and not requests.open_below(st, item.number):  # with work open below it, PAIR-ACCEPT is refused
        short = f'#{n} stays open. Checked the finished work? PAIR-ACCEPT #{n}, with what you checked under it.'
    elif kind == 'fyi':
        short, more = 'For information: nothing opens or closes.', 'Nothing to send? PAIR-NOTHING.'
    elif kind in ('reply', 'result') and item:
        from .finish import hint   # here: finish reaches mail, which reaches this module
        short = hint(st, topo, role, batch)   # nothing else stops a clean end: the same line for every model
        if not short:
            short = f'{label(item).capitalize()} is answered: no acknowledgement needed.'
            if role == topo.top and [i.kind for i in held(role)] == ['task']:
                short += ' Next step, or PAIR-DONE once the whole task is checked.'
            more = 'Nothing to send? PAIR-NOTHING.'
    elif kind == 'repair' and (first.draft not in st.drafts or st.drafts[first.draft].state == 'open'):
        d = first.draft
        short = f'To discard draft {d}, send PAIR-DRAFT {d} drop on a line of its own.'
    elif kind == 'cancel' and item:
        short = f'Stop work on #{n}. Say in one line what you had already changed.'
    elif kind == 'answer':
        short = "Use the human's answer to continue."
    elif kind == 'escalation' and item and item.state == 'open':
        short = escalate(topo, role, item)
    if not short:
        return ''
    return short if big or not more else f'{short} {more}'


def escalate(topo, role, item):
    """The moves the relay accepts from the reader of an escalation: a request to the holder, or to the agent on the
    way when the reader has no link to it, naming the item in its text; PAIR-CANCEL only from the issuer of an item
    that is not the task; then the reader's lead, or the human (decision: relay-texts-v4-0-4)."""
    n, holder = item.number, item.holder
    via = holder if topo.linked(role, holder) else topo.path(role, holder) if holder != role else None
    text = ''
    if via == holder:
        text = f'For an update, use PAIR-REQUEST {holder} and name #{n} in its text.'
    elif via:
        text = f'For an update, use PAIR-REQUEST {via} and name #{n} in its text: the {via} can reach the {holder}.'
    if item.issuer == role and item.kind != 'task':
        text += f' To withdraw your item, use PAIR-CANCEL #{n}.'
    lead = topo.lead(role)
    return (text + (f' To raise it, use PAIR-REQUEST {lead}.' if lead else ' To ask the human, use PAIR-ASK.')).strip()


def estimate(seconds):
    """An issuer's estimate as words: under a minute is never "0 minutes"."""
    whole = int(seconds // 60)
    return 'under a minute' if whole < 1 else f'at least {whole} minute' + ('s' if whole != 1 else '')


def wait_example(seconds):
    """The minutes in the example wait under a timed request: the estimate, rounded up, within one wait's 1 to 240."""
    return min(max(-(-int(seconds) // 60), 1), int(requests.WAIT_MAX // 60))


def task_moves(topo, role):
    moves = [(f'Hand the {child} a plan under PAIR-HANDOFF.' if child == topo.plan_holder and role == topo.planner
              else f'Give the {child} work under PAIR-REQUEST {child}.') for child in topo.children(role)]
    return moves or ['Do the task and report it.']


# The sender's hint (decision: rules-revision-7): its ordinary mail waited this long behind one running turn.
WAITED = 5 * MINUTE
COUNTS = ('', 'One', 'Two', 'Three', 'Four', 'Five', 'Six', 'Seven', 'Eight', 'Nine', 'Ten')


def still_queued(st, role, batch, behind, now):
    """Revision 7: one past-tense sentence for a member that is being typed ordinary mail anyway, when its own
    ordinary messages have waited more than WAITED behind one running turn. behind: {member: since when its running
    turn is certainly the relay's and unbroken}; the runtime leaves out what it cannot be certain of. Read only: the
    mail is never selected, moved or marked here. Of several receivers, the one with the oldest wait; '' for none."""
    if st.rules < 7 or not behind or not any(m.sender in st.members or m.sender == 'human' for m in batch):
        return ''
    found = []
    for receiver, since in behind.items():
        waits = []
        for message in st.messages.values():
            if message.sender != role or message.to != receiver or message.state != 'queued' or message.urgent \
                    or message.kind not in WORK_KINDS:
                continue
            item = st.items.get(message.about) if message.about else None
            if message.kind in ('request', 'plan') and item and item.state != 'open':
                continue   # withdrawn or closed: it is never typed
            if message.not_before is not None and message.not_before > now:
                continue
            waits.append(now - max(since, message.created, message.not_before or 0.0))
        if waits and max(waits) > WAITED:
            found.append((max(waits), receiver, len(waits)))
    if not found:
        return ''
    waited, receiver, count = max(found)
    said = COUNTS[count] if count < len(COUNTS) else str(count)
    one = count == 1
    return (f'{said} of your messages {"was" if one else "were"} still queued for the {receiver} when this was '
            f'prepared. {"It" if one else "The oldest"} had waited {int(waited // MINUTE)} minutes.')
