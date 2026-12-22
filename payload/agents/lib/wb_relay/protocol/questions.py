"""An ordinary question's life under revision 4 of version 4's rules (decision: rules-revision-4). Relays under
revisions 1 to 3 never reach anything here: every entry point returns at once for them.

A PAIR-ASK waits LIMIT of the relay's running time for the human's answer. Running time is the time the relay runs:
a pause, a Workspace that was closed, and the time a crashed relay process was down do not count. The question keeps
what it has waited (`used`) and when its present span began (`since`), so nothing is written per tick; inside a span
a checkpoint (`seen`) is saved every CHECKPOINT, and a closed Workspace or a crash counts the span only up to it, so
at most CHECKPOINT of waiting is given back, never taken.

Its states: open; answered (by the human, explicitly, as before); expired, "timed out" (its asker is told once, by one
queued notice that is checked again when it is typed: dropped if the question was answered or settled first, held back
while its asker is on a blocking question's notice, never typed beside that notice); settled by its asker with
`PAIR-NOTE Q1` on its own line and the reason below (the asker's own ordinary question, open or timed out, never a
blocking one, never an answer and never approval); and, when the relay ends with it open, left open at the end (shown
so, the saved state keeps it open). A blocking question (PAIR-STUCK) keeps its own rules (unattended.py).

The record: every question with its outcome, projected from the state, for questions.json beside the relay's files
(runtime) and the Questions row; and the lines owed to the human's notes, by question and kind, so a runtime can add
what is missing after a crash and never write one twice."""
import re

from . import mail, notes, unattended
from .types import MINUTE, Effect, Fault

REVISION = 4
RECORD_FILE = 'questions.json'   # the record beside the relay's files (runtime record.py)
LIMIT = 15 * MINUTE
CHECKPOINT = MINUTE
# The settlement's header: PAIR-NOTE, one space, Q and a positive number, alone on its line (grammar.header).
SETTLE = re.compile(r'PAIR-NOTE Q([1-9][0-9]{0,5})')
# What reads as a question's number after PAIR-NOTE without being the settlement's form (refused, never a note).
NEAR = re.compile(r'(?:[Qq]\s*#?\s*\d+|[Qq]|#\s*\d+|\d+)\b.*', re.S)
ANSWERABLE = ('open', 'expired')   # a question an answer by its number may still reach (late when expired)
OUTCOMES = {'open': 'open', 'answered': 'answered', 'expired': 'timed out', 'settled': 'settled by its asker'}


def applies(st):
    return st.rules >= REVISION


# --- the clock -----------------------------------------------------------------------------------------------------
def opened(st, question, now):
    """A new ordinary question under revision 4 starts its allowance; a blocking one keeps its own rules."""
    if applies(st) and not question.blocking:
        question.limit, question.since = LIMIT, (now if st.life == 'running' else None)


def counting(st):
    return [q for q in sorted(st.questions.values(), key=lambda q: q.id) if q.limit and q.state == 'open']


def waited(question, now):
    """The running time this question has waited for its answer, now."""
    return question.used + (max(0.0, now - question.since) if question.since is not None else 0.0)


def stop_clocks(st, now, until=None):
    """The relay stops running (a pause, a closed Workspace): each open question keeps what it waited. until: the last
    moment the relay is known to have run (its checkpoint), for a stop noticed only afterwards."""
    for question in counting(st):
        if question.since is not None:
            end = now if until is None else max(question.since, until(question))
            question.used += max(0.0, end - question.since)
            question.since = question.seen = None


def start_clocks(st, now):
    """The relay runs again: each open question's next span begins now."""
    if not applies(st):
        return
    for question in counting(st):
        if question.since is None:
            question.since, question.seen = now, None


def reopened(st, now, revived):
    """A relay process opened on a saved state. The span that was under way when it stopped counts up to its last
    checkpoint only: revived (the Workspace was closed and opened again; the relay is paused next), or restarted
    after a crash (the next span begins now)."""
    if not applies(st):
        return []
    stop_clocks(st, now, until=lambda q: q.seen if q.seen is not None else q.since)
    if not revived and st.life == 'running':
        start_clocks(st, now)
    return []


def checkpoint(st, now):
    for question in counting(st):
        if question.since is not None and now - max(question.since, question.seen or 0.0) >= CHECKPOINT:
            question.seen = now


def expire(st, now):
    """Each open ordinary question that has waited its allowance times out; its asker gets one queued notice."""
    if not applies(st) or st.life != 'running':
        return []
    out = []
    for question in counting(st):
        if waited(question, now) < question.limit:
            continue
        stop_clocks_one(question, now)
        question.state, question.closed = 'expired', now
        message = mail.queue(st, question.role, 'relay', 'notice', timed_out(question), now,
                             what=f'your question Q{question.id}')
        message.question, question.notice_id = question.id, message.id
        out.append(Effect('timed out', question.role, f'Q{question.id}', tone='problem'))
    return out


def stop_clocks_one(question, now):
    if question.since is not None:
        question.used += max(0.0, now - question.since)
        question.since = question.seen = None


def timed_out(question):
    """The notice: what happened, the permission it does not give, how to record the choice, and that a later answer
    still counts. It quotes the asker's own question, so the number is never a puzzle."""
    n = question.id
    return (f'Q{n} ("{notes.cut(question.text, 160)}") had no answer after {int(LIMIT // MINUTE)} minutes. Continue '
            f'within the permission you have. Record your choice or what you left pending with PAIR-NOTE Q{n} and a '
            'short reason below. Follow any later answer.')


def on_blocking_notice(st, role):
    return any(q.notice and q.role == role for q in st.questions.values())


def typable(st, message):
    """A timeout notice at typing time: True to type it now, False to leave it waiting (its asker is on a blocking
    question's notice); one that no longer applies is dropped here."""
    if message.question is None:
        return True
    question = st.questions.get(message.question)
    if question is None or question.state != 'expired' or question.notice_id != message.id:
        message.state = 'dropped'
        return False
    return not on_blocking_notice(st, message.to)


def drop_notice(st, question):
    message = st.messages.get(question.notice_id) if question.notice_id else None
    if message is not None and message.state == 'queued':
        message.state = 'dropped'


def answered(st, question):
    """The human answered it (in time or late): a timeout notice still waiting is dropped."""
    if applies(st):
        stop_clocks_one(question, question.answered or 0.0)
        drop_notice(st, question)


# --- the human's answer ------------------------------------------------------------------------------------------------
def answer(st, topo, text, now, number=None, expect=None):
    """The human's answer goes to the member that asked, with its question quoted. By number: one that does not exist,
    or is already answered, is refused, nothing is sent and the saved answer stands; under revision 4 also one its
    asker settled, and any while the relay has ended, all checked as the answer applies. Without a number: the first
    open question, blocking first, never a timed-out one (an ordinary Send is never a late answer), else a message
    to the top. expect='open' (the answer box, revision 4): only a question still open takes it, so a timeout between
    the box and the relay never turns it into a late answer."""
    if number is not None:
        found = st.questions.get(number)
        allowed = ('open',) if expect == 'open' else ANSWERABLE
        later = applies(st) and (st.life == 'stopped' or (found is not None and found.state not in allowed))
        if found is None or found.state == 'answered' or later:
            why = ('no such question' if found is None else 'it is already answered; the first answer stands'
                   if found.state == 'answered' else 'the relay has ended' if st.life == 'stopped'
                   else 'its asker settled it; send a new message instead' if found.state == 'settled'
                   else 'it timed out before your answer arrived; your words are in the conversation')
            return [Effect('refused', None, f'answer to question {number}: {why}', tone='problem')]
    else:
        found = next((q for q in sorted(st.questions.values(), key=lambda q: (not q.blocking, q.id)) if q.state == 'open'),
                     None)
    if found is None:
        mail.queue(st, topo.top, 'human', 'answer', text, now, what='a message from the human')
        return [Effect('answer', topo.top)]
    late = found.state == 'expired'
    found.state, found.answer, found.answered = 'answered', text, now
    unattended.answered(st, found, now)
    answered(st, found)
    mail.queue(st, found.role, 'human', 'answer', notes.answer_body(found.text, text), now,
               what=('late answer to your question' if late else 'answer to your question'))
    return [Effect('answer', found.role)]


def settleable(st, role):
    """The numbers of this member's ordinary questions it may settle now (open or timed out), oldest first."""
    return [q.id for q in sorted(st.questions.values(), key=lambda q: q.id)
            if applies(st) and q.role == role and not q.blocking and q.state in ANSWERABLE]


def human_hint(ids, paused):
    """Revision 4's words under what the human types to a member (runtime status.human_line): while the relay is
    paused the truth and no instruction; else how to settle its own question, by its real number."""
    if paused:
        return 'The relay is paused, so nothing in your answer is passed on until the human resumes it.'
    if not ids:
        return ''
    if len(ids) == 1:
        return (f'If your question Q{ids[0]} is settled, put PAIR-NOTE Q{ids[0]} on its own line and a short reason '
                'below. Leave private details out.')
    listed = ', '.join(f'Q{n}' for n in ids[:-1]) + f' and Q{ids[-1]}'
    return (f'Your open questions are {listed}. If one is settled, put PAIR-NOTE and its number, like PAIR-NOTE '
            f'Q{ids[0]}, on its own line and a short reason below. Leave private details out.')


# --- the settlement ----------------------------------------------------------------------------------------------------
def header(bare, rest):
    """For PAIR-NOTE with more on its line than a colon body (grammar.header): (question number, None), (None, Fault
    code and words) for a near miss, or (None, None) for prose."""
    found = SETTLE.fullmatch(bare)
    if found:
        return int(found[1]), None
    if NEAR.fullmatch(rest):
        return None, ('a settlement is PAIR-NOTE and the question\'s number alone on its line, like PAIR-NOTE Q1, '
                      'with the reason on the lines below')
    return None, None


def settle_fault(st, role, part):
    """Why this settlement is refused, as a Fault, or None. Words quote nothing the agent wrote."""
    n = part.question
    question = st.questions.get(n)
    why = ('there is no question Q{n}' if question is None
           else 'Q{n} is the {who}\'s question: only its asker settles it' if question.role != role
           else 'Q{n} blocks the relay: only the human\'s answer closes it' if question.blocking
           else 'Q{n} is already answered' if question.state == 'answered'
           else 'Q{n} is already settled' if question.state == 'settled' else '')
    if not why:
        return None
    return Fault('settle-target', part.line, f'PAIR-NOTE Q{n}: ' + why.format(n=n, who=question.role if question else ''))


def twice(parts):
    """Faults for a question settled more than once in one reply."""
    numbers = [p.question for p in parts if p.word == 'NOTE' and p.question is not None]
    return [Fault('settle-twice', 0, f'Q{n}: one settlement in a reply') for n in sorted({n for n in numbers
                                                                                           if numbers.count(n) > 1})]


def settle(st, role, number, reason, now):
    question = st.questions[number]
    stop_clocks_one(question, now)
    question.state, question.closed, question.reason = 'settled', now, reason
    drop_notice(st, question)
    return [Effect('settled', role, f'Q{number}')]


def note(st, topo, turn, part):
    """A note for the human, or under revision 4 the settlement of the author's own question (PAIR-NOTE Q1)."""
    if part.question is None:
        return None, {'do': 'note', 'text': part.body}
    fault = settle_fault(st, turn.role, part)
    return fault, None if fault else {'do': 'settle', 'question': part.question, 'text': part.body}


# --- the record ------------------------------------------------------------------------------------------------------
def outcome(st, question):
    """How the question ended, in words: open while the relay runs; left open at the end once it stopped."""
    if question.state == 'open' and st.life == 'stopped':
        return 'left open at the end'
    return OUTCOMES.get(question.state, question.state)


def record(st):
    """Every question, oldest first, with its outcome: a projection of the state, the same until the state changes
    (a reader works out the time left from limit, used and since)."""
    rows = []
    for q in sorted(st.questions.values(), key=lambda q: q.id):
        row = {'id': q.id, 'by': q.role, 'asked': q.asked, 'blocking': q.blocking, 'text': q.text,
               'outcome': outcome(st, q), 'state': q.state}
        if q.state == 'answered':
            row.update(answered=q.answered)
        if q.state in ('expired', 'settled'):
            row.update(closed=q.closed)
        if q.reason is not None:
            row.update(reason=q.reason)
        if q.limit and q.state == 'open' and st.life != 'stopped':
            row.update(limit=q.limit, used=q.used, since=q.since)
        rows.append(row)
    return rows


def owed_notes(st):
    """(key, role, text) for each line the human's notes owe about questions: a settlement's reason, and a blocking
    question never answered when the relay stopped as stuck. Keys are stable ('Q3:settled'); a runtime writes the
    missing ones and remembers them."""
    out = []
    for q in sorted(st.questions.values(), key=lambda q: q.id):
        if q.state == 'settled':
            out.append((f'Q{q.id}:settled', q.role, f'Q{q.id}, settled by the {q.role}: {q.reason}'))
    for _, role, kind, text in st.notes:
        if kind == 'question':
            found = re.match(r'Question #(\d+),', text)
            out.append((f'Q{found[1] if found else text}:never answered', role, text))
    return out
