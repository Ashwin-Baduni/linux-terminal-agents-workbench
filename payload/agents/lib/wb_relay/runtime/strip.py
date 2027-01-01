"""What the protocol's effects show: a line on the relay strip (and relay.log), a note for the human, a desktop
notification for what needs them. The words follow the shared strip's: the role first, plain words, particulars in the
detail."""
from __future__ import annotations

from .. import system
from ..protocol.notes import UNCONFIRMED
from ..shared.grammar import question_line
from ..system import Late

notify = Late(system, 'notify')


def line(effect):
    """(text, tone, detail, message, for_you, notification or None) for one effect, or None when it shows nothing.
    'problem', red, only where the human is needed or must check; what the relay or an agent handles is in the normal
    colour. A reason he needs is the message, for_you, so a narrow strip shows it in readable words."""
    what, role, detail = effect['what'], effect.get('role') or 'relay', effect.get('detail') or ''
    title = role.title()
    if what == 'ready':
        if detail == 'every member is ready':
            return 'Every member is ready.', '', '', '', False, None
        return f'{title} is ready.', '', '', '', False, None
    if what == 'quiet':
        return f'The {role} has nothing to send', 'quiet', detail, '', False, None
    if what == 'private':
        return f'The {role} answered you', '', detail or 'that reply stays with you', '', False, None
    if what == 'held':
        return f"The {role}'s reply was not sent", 'quiet', detail[:200], '', False, None
    # The rest of a reply with PAIR-DONE was applied; only the ending waits (decision: relay-finish-v4-0-6).
    if what == 'ending asked':
        return f'The {role} asked to end the relay', 'quiet', 'what is still open went back to it: ' + detail[:180], '', \
            False, None
    if what == 'ending asked again':
        return f'The {role} is asked once more about ending the relay', 'quiet', 'it asked to end and the relay is quiet', \
            '', False, None
    if what == 'ending waits':
        return f"The {role}'s ending waits", 'quiet', 'for ' + detail[:200], '', False, None
    if what == 'reminded':
        return f'The {role} was asked once to end the relay or go on', 'shutdown', 'the PC waits for this relay: ' \
            'the work it gave out is done', '', False, None
    if what == 'ending can go on':
        return f'What held the {role}\'s ending has cleared', '', 'it is asked once more', '', False, None
    if what == 'sent':
        return (f'The {role} sent {detail}', '', '', '', False, None) if '(held' in detail else None
    if what == 'question':
        text = question_line(detail)[:300]
        return (f'The {role} asks you a question', 'problem', 'it carries on meanwhile', text, True,
                (f'Agent relay — the {role} has a question', text))
    if what == 'stuck':
        text = question_line(detail)[:300]
        return f'The {role} cannot go on without you', 'problem', '', text, True, (f'Agent relay — the {role} needs you', text)
    if what == 'waiting':
        return f'The {role} is waiting on its own work', '', detail, '', False, None
    if what == 'accepted':
        return f'The {role} accepted {detail}', '', 'checked and closed', '', False, None
    if what == 'cancelled':
        return f'The {role} withdrew {detail}', '', '', '', False, None
    if what == 'resolved':
        return f"The {role}'s draft is settled", 'quiet', detail, '', False, None
    if what == 'uncertain':
        urgent = detail == UNCONFIRMED
        return (f'A message to the {role} may not have arrived', 'problem', detail if urgent else 'it is not typed again',
                '', False, (f'Agent relay — a message to the {role} may not have arrived',
                            detail[:1].upper() + detail[1:] if urgent else 'It is not typed again. ' + detail))
    if what == 'alert':
        return f'The {role} needs you', 'problem', '', detail[:300], True, (f'Agent relay — the {role} needs you', detail[:300])
    if what == 'error':
        return f'The {role} stopped on an error', '', detail, '', False, None      # a retry is already planned
    if what == 'reconcile':
        return f'The {role} is asked about its open work', '', detail, '', False, None
    if what == 'wake':
        return f'Waking the {role}', '', 'its PAIR-WAIT is over', '', False, None
    if what == 'retry':
        return f'Trying the {role} again after the error', '', '', '', False, None
    if what == 'check-in':
        return f'Checking in on the {role}', '', detail, '', False, None
    if what == 'lead told':
        return (f'The {role} is told about work below it', '', detail, '', False,
                (f'Agent relay — work is stuck below the {role}', detail))
    if what == 'loop':
        return f'The {role} is told about a loop', '', '', detail[:300], False, None
    if what == 'out':
        text = f'The {role} is out of usage until {detail}'
        return text, 'problem', 'its work stays open', '', False, (f'Agent relay — {text[0].lower() + text[1:]}',
                                                                   'Nothing is typed to it before then.')
    if what == 'paused out':
        return ('Paused: nothing can move without usage', 'paused', detail + ' · Resume when it is back or was bought',
                '', False, ('Agent relay — paused, out of usage', detail + '. The open work is kept.'))
    if what == 'paused':
        return 'Paused', 'paused', detail, '', False, None
    if what == 'resumed':   # green: running again (decision: relay-comes-back-v4-0-9)
        return 'Resumed', 'done', detail, '', False, None
    if what == 'retried':
        return 'Trying again', '', detail, '', False, None
    if what == 'failed':
        return (f'The {role} needs you', 'problem', '', detail[:300], True,
                (f'Agent relay — the {role} needs you', detail[:300]))
    if what == 'answer':
        return f'Your answer goes to the {role}.', '', '', '', False, None
    if what == 'refused':
        return 'Your answer was not sent', 'problem', '', detail[:300], True, None
    if what == 'checkpoint':
        return f"The {role}'s checkpoint is saved", '', '', detail[:300], False, None
    if what == 'late checkpoint':
        return f"The {role}'s checkpoint came after the pause ended", '', 'it is saved in the notes', detail[:300], False, None
    # A question whose time ran out: in the normal colour, its one word Unanswered in red, as the Questions list
    # shows it (views.strip_lines).
    if what == 'expired':
        return (f"Unanswered: the {role}'s question", '', 'the PC is set to shut down, so it is told to go on', '', False,
                (f'Agent relay — the {role} goes on without your answer', detail))
    # Revision 4 (decision: rules-revision-4): no notification and no question text, so nothing reaches a lock screen.
    if what == 'timed out':
        return f"Unanswered: the {role}'s question {detail}", '', 'it is told to go on', '', False, None
    if what == 'settled':
        return f'The {role} settled its question {detail}', '', 'its reason is in Notes and under Questions', '', False, None
    if what == 'question open':
        return f"The {role}'s question is still open", 'problem', detail, 'answer it with Question for you', True, None
    if what == 'compacted':
        return f"The {role}'s conversation was compacted", '', '', '', False, None
    if what == 'interrupted':
        return f"The {role}'s turn ended before it answered", 'quiet', 'its work stays open', '', False, None
    if what == 'cleared':
        return f"The {role}'s conversation was cleared", '', 'it gets the relay brief again', '', False, None
    if what == 'urgent read':
        return f'The {role} read an urgent message in its running turn', '', '', '', False, None
    if what == 'not ready':
        notice = (f'Agent relay — the {role} has not joined', detail) if effect.get('tone') == 'problem' else None
        return f'The {role} has not said READY', effect.get('tone') or 'quiet', detail, '', False, notice
    if what == 'brief-paused':
        text = f'The {role} has not taken its brief; nothing more is typed to it'
        return (text, 'problem', '', 'look at its pane (a question or a dialog may be open), then Resume', True,
                (f'Agent relay — the {role} has not taken its brief',
                 'Nothing more is typed to it. Look at its pane, then Resume.'))
    if what == 'brief resumed':
        if 'READY' in detail:
            return f'The {role} answered READY; it is typed to again', '', '', '', False, None
        return f'The {role} gets its brief again', '', detail, '', False, None
    if what == 'late':
        return f'A message to the {role} arrived after all', '', 'it was not typed again', '', False, None
    if what == 'withdrawn':
        return f'A message for the {role} waits for its next delivery', 'quiet', detail, '', False, None
    if what == 'ignored':
        return f"The {role}'s reply moves nothing", 'quiet', detail, '', False, None
    if what in ('setup', 'done', 'stopped'):
        return None   # the start is said by introduce(), the end by the adapter's sync()
    return f'{what}: the {role}', effect.get('tone') or '', detail[:200], '', False, None


def show(relay, effects, banner=False):
    """Each effect's strip line, the human's notes and notifications. banner: an open question reaches him as the
    answer box or a banner (runtime/banner.py), so a question sends no notice here."""
    for effect in effects:
        if effect['what'] == 'note':
            relay.note(effect.get('role') or 'relay', [effect.get('detail') or ''])
            continue
        found = line(effect)
        if found is None:
            continue
        text, tone, detail, message, for_you, notice = found
        relay.say(text, tone, detail=detail, message=message, for_you=for_you)
        if notice and not (banner and effect['what'] in ('question', 'stuck')):
            notify(*notice)
