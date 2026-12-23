"""What is shown about ordinary questions (questions.py has their rules): what a member may settle now and the words
that say how, and the record, every question with its outcome, projected from the state. A runtime writes the record to
questions.json beside the relay's files, for the Questions row, and adds to the human's notes the lines it is owed, by
question and kind, so it can add what is missing after a crash and never write one twice."""
import re

from .questions import ANSWERABLE, TOLD, applies

RECORD_FILE = 'questions.json'   # the record beside the relay's files (runtime record.py)
OUTCOMES = {'open': 'open', 'answered': 'answered', 'expired': 'timed out', 'settled': 'settled by its asker'}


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


# --- the record ------------------------------------------------------------------------------------------------------
def outcome(st, question, ended=False):
    """How the question ended, in words: open while the relay runs; left open at the end once it stopped (ended: the
    runtime is closing the relay, which the protocol may not know)."""
    if question.state == 'open' and (ended or st.life == 'stopped'):
        return 'left open at the end'
    return OUTCOMES.get(question.state, question.state)


def record(st, ended=False):
    """Every question, oldest first, with its outcome: a projection of the state, the same until the state changes
    (a reader works out the time left from limit, used and since). From revision 7 a question settled after its time
    ran out keeps saying so (unanswered: it still holds the number of its timeout notice)."""
    rows = []
    for q in sorted(st.questions.values(), key=lambda q: q.id):
        row = {'id': q.id, 'by': q.role, 'asked': q.asked, 'blocking': q.blocking, 'text': q.text,
               'outcome': outcome(st, q, ended), 'state': q.state}
        if q.state == 'answered':
            row.update(answered=q.answered)
        if q.state in ('expired', 'settled'):
            row.update(closed=q.closed)
        if q.reason is not None:
            row.update(reason=q.reason)
        if st.rules >= TOLD and q.state == 'settled' and q.notice_id:
            row.update(unanswered=True)
        if q.limit and q.state == 'open' and not ended and st.life != 'stopped':
            row.update(limit=q.limit, used=q.used, since=q.since)
        rows.append(row)
    return rows


def owed_notes(st, ended=False):
    """(key, role, text) for each line the human's notes owe about questions: a settlement's reason, a blocking
    question never answered when the relay stopped as stuck and, from revision 7, every question still open or timed
    out when the relay ends, however it ends. Keys are stable ('Q3:settled'); a runtime writes the missing ones and
    remembers them."""
    out = []
    for q in sorted(st.questions.values(), key=lambda q: q.id):
        if q.state == 'settled':
            out.append((f'Q{q.id}:settled', q.role, f'Q{q.id}, settled by the {q.role}: {q.reason}'))
    for _, role, kind, text in st.notes:
        if kind == 'question':
            found = re.match(r'Question #(\d+),', text)
            out.append((f'Q{found[1] if found else text}:never answered', role, text))
    if st.rules >= TOLD and (ended or st.life == 'stopped'):
        listed = {key for key, _, _ in out}
        out += [(f'Q{q.id}:never answered', q.role, f'Question #{q.id}, never answered: {q.text}')
                for q in sorted(st.questions.values(), key=lambda q: q.id)
                if q.state in ANSWERABLE and f'Q{q.id}:never answered' not in listed]
    return out
