"""When nobody is there: a blocking question while the PC is set to shut down, and a wait renewed for an hour with no
new report. Both reach someone once, and nothing here acts while the person can still answer.

The blocking question (decision: question-under-shutdown). With the shutdown off, a PAIR-STUCK waits for the human as
long as it takes. With it on, the question expires QUESTION_LIMIT after the later of its asking and the start of this
shutdown period; its asker is told once and is then on notice for that question: PAIR-STUCK again stops the relay as
stuck, with the question in the notes. The notice ends when the shutdown is switched off, when the question is
answered (a late answer by its number still reaches the asker) or when the asker sends any other valid reply. While a
blocking question is open and not expired, no item reaches the ladder's last rung; when it expires or is answered, the
incidents start their rung again.

The wait alarm (decision: wait-alarm-v4). A wake-up counts when its wake message really reached the holder and the
turn it started answered with PAIR-WAIT on the same item again, once however many wait parts answer it. A report
counts as new only when it reached its reader and differs from the last one; it resets the count and the clock. After
ALARM_WAKES counted wake-ups and ALARM_QUIET since the last new report (or since the work reached its holder), the
item's issuer is told once in the item's life."""
from . import mail, notes
from .topology import HUMAN
from .types import MINUTE, Effect

QUESTION_LIMIT = 30 * MINUTE
ALARM_WAKES, ALARM_QUIET = 2, 60 * MINUTE


# --- the blocking question under the shutdown ------------------------------------------------------------------------
def switch(st, on, since, now):
    """The PC-wide shutdown as the runtime read it before this step's events. A new period (or the switch off) ends
    every notice; the count of a question still open starts from the new period."""
    period = (since or 0.0) if on else None
    if period == st.shutdown:
        return []
    st.shutdown = period
    for question in st.questions.values():
        question.notice = False
    return []


def blocked(st):
    """A blocking question is open and not expired: the ladder's last rung waits."""
    return any(q.blocking and q.state == 'open' for q in st.questions.values())


def lead_out(st, topo, item, stage):
    """Whether a lead the ladder has asked about item, or asks at this stage, is out of usage."""
    return any(role in st.out for role in topo.levels(item.holder)[:stage + 1] if role not in (item.holder, HUMAN))


def rung_waits(st, topo, item, incident, target):
    """Whether the ladder's next rung cannot be taken yet, and so is not spent: a blocking question waits for the human,
    whom the last rung would reach, or from revision 13 a lead it should ask is out, so that the lead has its chance
    once it is back (decision: a-limit-with-a-known-end)."""
    return (target == HUMAN and blocked(st)) or (st.rules >= 13 and lead_out(st, topo, item, incident.stage))


def restart(st, now):
    """Every incident starts its rung again, so nothing stops on an old rung at once."""
    for incident in st.incidents.values():
        incident.acted = now


def expire(st, topo, now):
    """Blocking questions open for QUESTION_LIMIT of this shutdown period expire; each asker is told once."""
    if st.shutdown is None:
        return []
    out = []
    for question in sorted(st.questions.values(), key=lambda q: q.id):
        if question.state != 'open' or not question.blocking or now - max(question.asked, st.shutdown) < QUESTION_LIMIT:
            continue
        question.state, question.notice = 'expired', True
        mail.queue(st, question.role, 'relay', 'notice', expired(topo, question), now, what=f'your question #{question.id}')
        out.append(Effect('expired', question.role, f'question #{question.id} was not answered and the PC is set to shut '
                                                    'down; it is told to go on', tone='problem'))
    if out:
        restart(st, now)
    return out


def expired(topo, question):
    """The notice on an expired question: past tense, no permission in it, a later answer followed, and PAIR-STUCK
    stopping the relay only while the notice stands; it may be read after an answer or the switch ended it
    (decision: relay-texts-v4-0-4)."""
    lead = topo.lead(question.role)
    end = ('end with PAIR-DONE saying what is left' if question.role == topo.top
           else f'tell the {lead} with PAIR-FYI what is left')
    return (f'Your question #{question.id} ("{notes.cut(question.text, 160)}") was not answered within '
            f'{int(QUESTION_LIMIT // MINUTE)} minutes while the PC was set to shut down. Go on only within the '
            'permission you already have, and record each assumption with PAIR-NOTE. If an answer comes later, follow '
            f'it. If you cannot go on, {end}. While this notice stands, PAIR-STUCK again stops the relay as stuck.')


def answered(st, question, now):
    question.notice = False
    if question.blocking:
        restart(st, now)


def stuck_again(st, role, text, now):
    """PAIR-STUCK from an asker on notice: the relay stops as stuck (outcomes), or None when it is not on notice."""
    found = next((q for q in sorted(st.questions.values(), key=lambda q: q.id) if q.role == role and q.notice), None)
    if found is None:
        return None
    found.notice = False
    mail.stop(st, 'stuck', now, f'PAIR-STUCK again after question #{found.id} expired: {text}', role)
    return [Effect('stopped', role, f'stuck: question #{found.id} was not answered and it cannot go on',
                   tone='problem')]


def end_notice(st, role):
    """Any other valid reply from the asker: a later PAIR-STUCK is an ordinary new question."""
    for question in st.questions.values():
        if question.role == role:
            question.notice = False


# --- the wait alarm (a new report is counted where it reaches its reader: mail.started) ----------------------------
def noted(st, turn, texts):
    """Revision 4: the explicit PAIR-NOTEs of one turn, saved for the human, are a report on the human's task their
    author holds (open and delivered): one block, normalized, that differs from the last such block resets the count
    and the clock, and uses up the wake that started the turn without counting it. Settlements, asks turned into
    notes and the relay's own notes are not in texts (effects.apply)."""
    if st.rules < 4 or not texts:
        return
    tasks = [i for i in st.items.values() if i.kind == 'task' and i.issuer == 'human' and i.holder == turn.role
             and i.state == 'open' and i.delivered is not None]
    if len(tasks) != 1:
        return
    task, block = tasks[0], ' '.join('\n'.join(texts).lower().split())
    if block == task.report:
        return
    task.report, task.progress, task.wakes = block, turn.now, 0
    wake = max((mid for mid, about in turn.wakes if about == task.number), default=None)
    if wake is not None:
        task.woke = max(task.woke or 0, wake)


def renewed(st, topo, role, wakes, number, now):
    """A turn answered with PAIR-WAIT on item number. wakes: (message id, item) of the wake messages the delivery that
    started the turn carried. Counts that wake-up once and tells the issuer once when the alarm is due."""
    item = st.items.get(number) if number else None
    if not item or item.state != 'open' or item.holder != role:
        return []
    wake = max((mid for mid, about in wakes if about == item.number), default=None)
    if wake is None or (item.woke is not None and wake <= item.woke):
        return []
    item.woke, item.wakes = wake, item.wakes + 1
    since = next(t for t in (item.progress, item.delivered, item.opened) if t is not None)
    if item.alarmed or item.wakes < ALARM_WAKES or now - since < ALARM_QUIET:
        return []
    item.alarmed = True
    minutes = int((now - since) // MINUTE)
    if item.issuer not in st.members and st.rules >= 4:   # the human's task: notes saved for them count (noted)
        times = 'twice' if item.wakes == 2 else f'{item.wakes} times'
        text = (f'The {role} has renewed its wait on {item.kind} #{item.number} {times}. No new note from it has been saved for you in {minutes} minutes. Check its pane if you '
                'expected an update.')
        st.notes.append((now, 'relay', 'wait alarm', text))
        return [Effect('alert', role, text, item=item.number, tone='problem')]
    text = (f'The {role} has renewed its PAIR-WAIT on #{item.number} {item.wakes} times, and no new report on it has '
            f'reached the {item.issuer} for {minutes} minutes.')
    if item.issuer in st.members:  # the relay line under it gives the agent its moves (footer.escalate)
        mail.queue(st, item.issuer, 'relay', 'escalation', text, now, about=item.number, what=f'about the {role}')
        return [Effect('lead told', item.issuer, text, item=item.number, tone='problem')]
    text += f' Ask the {role} what its job is doing.'   # the human's alarm keeps its own next step
    st.notes.append((now, 'relay', 'wait alarm', text))
    return [Effect('alert', role, text, item=item.number, tone='problem')]
