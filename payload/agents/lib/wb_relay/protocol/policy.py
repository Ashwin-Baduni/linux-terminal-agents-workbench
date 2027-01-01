"""The relay's rules, version 4, for any topology: one object per relay, one method per event. The runtime says what
happened (a delivery was typed, a turn started with it, a turn ended, failed, was compacted; the human typed or
answered; time passed) and asks what to type next. Every call takes the time; every effect comes back as data. The
moves on deliveries and members (typing, failures, interruptions, urgent mail, clear, compaction) are in moves.py,
which Relay mixes in; the turns, the human's controls and time are here."""
import re

from . import (account, answers, comeback, effects, finish, grammar, mail, notes, questions, quiet, receipt, recovery, requests,
               state_io, topology, unattended, waits)
from .moves import Moves
from .types import KNOWN_PROTOCOLS, KNOWN_RULES, PROTOCOL, RULES, Effect, ProtocolError, State

READY = re.compile(r'[\W_]*(?:ready[\W_]*)?', re.I)
SETUP_READY = re.compile(r'[\W_]*ready\b', re.I)  # a reply to the brief that starts with READY joins the relay
# Small models often put READY under a relay header ("PAIR-REPLY #41" then "READY"): one header line, then READY alone.
HEADED_READY = re.compile(r'[\W_]*PAIR-[A-Z]+[^\n]*\n[\W_]*ready[\W_]*', re.I)


def says_ready(text):
    """READY to the brief: the reply starts with READY, or READY is its only word under one relay header."""
    return bool(SETUP_READY.match(text) or HEADED_READY.fullmatch(text.strip()))
ASK_READY = 3  # notes asking a member for READY; after that only the human is told
HUMAN_WROTE = 'the human wrote to you'
HUMAN_TURN_EFFECTS = requests.HUMAN_EFFECTS  # what may leave a turn the human started (the reasons stand there)


class Relay(Moves):
    clock = staticmethod(waits.utc)   # the runtime supplies its local clock on start and reload
    def __init__(self, shape='four', members=None, protocol=PROTOCOL, folder='', rules=RULES):
        """shape: a topology name; members: {role: pane name}; folder: where the role's reference files are (named in
        reminders); rules: the revision of version 4's rules (a new relay: the newest). An unknown protocol or revision,
        or a broken topology, is refused here, before any state exists."""
        if protocol not in KNOWN_PROTOCOLS:
            raise ProtocolError(f'relay protocol {protocol} is not known to this program (it knows {KNOWN_PROTOCOLS}); '
                                'unpair the relay or update the program')
        if rules not in KNOWN_RULES:
            raise ProtocolError(f'revision {rules!r} of the rules is not known to this program (it knows {KNOWN_RULES})')
        self.topo = topology.get(shape)
        self.state = State(shape, topology.members(self.topo, members), rules=rules)
        self.folder = folder

    @classmethod
    def restore(cls, data, folder):
        """The relay a runtime kept as state_io.dump(relay.state), on reopen: the same state, topology and rules;
        folder as at start. Data of another format or protocol is refused (ProtocolError) before anything is built."""
        state = state_io.load(data)
        relay = cls(state.topology, state.members, data['protocol'], folder, state.rules)
        relay.state = state
        return relay

    # --- starting --------------------------------------------------------------------------------------------------------
    def setup(self, briefs, task, now):
        """Queue each member's brief ({role: text}); the task (or, without one, the activation note) goes to the top
        once every member has answered READY."""
        st = self.state
        st.task, st.briefs = (task or '').strip(), dict(briefs)
        for role in self.topo.order:
            mail.queue(st, role, 'relay', 'brief', briefs[role], now)
        return [Effect('setup', None, f'{len(briefs)} briefs')]

    def _setup_reply(self, role, text, now):
        """A reply to the brief before the relay runs: READY joins; anything else does not, and the member is asked
        for READY again (a few times; then only the human hears of it)."""
        if says_ready(text):
            return self._ready(role, now)
        st = self.state
        asked = sum(1 for m in st.messages.values() if m.to == role and m.kind == 'brief' and m.body == notes.NOT_READY)
        if asked >= ASK_READY:   # revision 3: typing to it stops, and Resume sends its brief again (rules-revision-3)
            st.brief_paused.update([role] if st.rules >= 3 else [])
            return [Effect('not ready', role, f'it has not replied READY after {asked} notes', tone='problem')]
        mail.queue(st, role, 'relay', 'brief', notes.NOT_READY, now, what='setup · reply READY')
        return [Effect('not ready', role, 'its reply to the brief was not READY; it is asked again')]

    def _ready(self, role, now):
        st = self.state
        st.ready.add(role)
        if st.ready != set(self.topo.order):
            return [Effect('ready', role)]
        st.life, top = 'running', self.topo.top
        if st.task:
            item = mail.open_item(st, 'task', 'human', top, st.task, now)
            mail.queue(st, top, 'human', 'task', st.task, now, about=item.number)
        else:
            mail.queue(st, top, 'relay', 'notice', notes.ACTIVATION, now, what='the relay is ready')
        return [Effect('ready', role, 'every member is ready')]


    # --- turns ------------------------------------------------------------------------------------------------------------------
    def turn_ended(self, role, text, now, origin='relay', delivery=None, settle=True):
        """A turn of this member ended. delivery: the one that started it (only a started delivery to this member
        counts; a turn never settles another). origin: 'relay', 'auto' (its own tool) or 'you' (the human). A turn
        the human started settles no delivery, whatever id comes with it. settle: False for a turn the runtime counts
        as the human's without having seen it start (unseen, or of unknown origin): it settles no question."""
        st, text = self.state, text or ''
        if origin == 'you':
            return recovery.taken_over(st, self.topo, role, now, HUMAN_WROTE) + self._human_turn(role, text, now, settle)
        found = st.deliveries.get(delivery)
        found = found if found and found.to == role and found.state == 'started' else None
        if not found and role in st.brief_paused and says_ready(text) and st.rules < 3:   # revision 3: answers.py
            return self._brief_resumed(role, now)  # its brief arrived after all
        if not found:
            return self._agent_turn(role, text, now, origin, None)
        mail.answered(st, found)
        return self._unread_urgent(found, now) + self._agent_turn(role, text, now, origin, found)

    def _agent_turn(self, role, text, now, origin, found):
        """The rest of turn_ended for a turn the agent's own work or a relay delivery (found, answered now) started."""
        st = self.state
        account.ended(st, self.topo, role)
        kinds = tuple(receipt.kind(st, m) for m in mail.messages(st, found)) if found else ()
        if 'brief' in kinds:
            if st.life == 'setup':
                return self._setup_reply(role, text, now)
            if READY.fullmatch(text):
                return [Effect('quiet', role, 'READY to the brief again')]
            found, kinds, origin = None, (), 'auto'  # more than READY: read like its own turn; it answers no work
        if st.life != 'running' and not (st.life == 'paused' and 'checkpoint' in kinds):
            return [Effect('ignored', role, f'the relay is {st.life}')]
        if 'checkpoint' in kinds:
            return self._checkpoint(role, text, now, found)
        confirm = 'done' if 'confirm-done' in kinds else 'handoff' if 'confirm-handoff' in kinds else None
        wakes = tuple((m.id, m.about) for m in mail.messages(st, found) if m.kind == 'wake') if found else ()
        turn = requests.Turn(role, origin, now, mail.bound(st, found), kinds, confirm, wakes,
                             tuple(found.messages) if found else (), self.clock)
        reading = grammar.read(text, self.topo, role, st.members, st.rules)
        faults, todo = requests.decide(st, self.topo, turn, reading)
        if faults:
            return recovery.hold(st, self.topo, role, text, faults, reading.parts, now, reading.preamble)
        if todo and todo[0]['do'] == 'loose':
            return recovery.loose(st, self.topo, role, todo[0]['text'], now)
        draft = mail.repair_draft(st, found)
        conflict = st.drafts[draft].conflict if draft else None
        before = st.items[conflict['item']].state if conflict and conflict['item'] in st.items else None
        outcomes = effects.apply(st, self.topo, turn, todo)
        # Every part with words is the correction: a short reply split from the note it held is the same words.
        # Under revision 2 a PAIR-DONE summary that happens to match is never the draft's correction (relay-finish-v4-0-6).
        # Under revision 5 a draft held for the closing conflict settles by its exact correction only, never by the
        # near-match test (decision: rules-revision-5).
        sent = [part.body for part in reading.parts if part.body and not (st.rules >= 2 and part.word == 'DONE')]
        if draft and st.drafts[draft].state == 'open' and (
                answers.corrected_exactly(st, st.drafts[draft], role, reading.parts, before) if conflict
                else recovery.corrects(st.drafts[draft], sent)):
            # A draft closes by PAIR-DRAFT or by its correction: the reply to its note that sends its words again. An
            # unrelated send, or a quiet reply, gives nothing up.
            recovery.resolve(st, [draft], 'resent')
            outcomes.append(Effect('resolved', role, f'{draft} resent'))
        st.repairs.pop(role, None)
        receipt.settle_drafts(st)
        if not any(part.word == 'STUCK' for part in reading.parts):
            unattended.end_notice(st, role)
        return outcomes

    def _checkpoint(self, role, text, now, found):
        """A reply to a checkpoint request: it counts toward its own pause only while that pause lasts. One for a pause
        that is over (resumed, or replaced by a later pause; an older relay's request names none) is kept as a note."""
        st = self.state
        st.notes.append((now, role, 'checkpoint', text))
        pauses = {m.pause for m in mail.messages(st, found) if m.kind == 'checkpoint'}
        if st.life == 'paused' and st.pause and st.pause.get('number') is not None and st.pause['number'] in pauses:
            st.pause['in'].append(role)
            return [Effect('checkpoint', role, text)]
        return [Effect('late checkpoint', role, text)]

    def _human_turn(self, role, text, now, settle=True):
        """A turn the human started stays with them: only parts the agent addressed on purpose leave it, the top's
        PAIR-DONE ends the relay, and (revision 4) the agent may settle its own question. What is refused is said on
        the strip in words that quote nothing; nothing of it is held or repaired."""
        st = self.state
        if st.life != 'running':
            return comeback.talked(self, role, now, settle) or [Effect('ignored', role, f'the relay is {st.life}')]
        reading = grammar.read(text, self.topo, role, st.members, st.rules)
        turn = requests.Turn(role, 'you', now)
        faults, todo = requests.decide(st, self.topo, turn, reading, human=True, settle=settle)
        out = [Effect('private', role, requests.human_said(st, reading, faults, settle))]
        if not faults and todo:
            out += effects.apply(st, self.topo, turn, [e for e in todo if e['do'] in HUMAN_TURN_EFFECTS])
            receipt.settle_drafts(st)
        return out + (recovery.human_done(st, self.topo, role, now) if st.life == 'running' else [])

    # --- the human ------------------------------------------------------------------------------------------------------------
    def human_typed(self, role, text, now, busy=None):
        """The human typed to a member: that starts the human's own turn, which is private (a relay turn it interrupts
        is never settled by it) and answers no question. PAIR-PAUSE as the first or the last line pauses the work."""
        st = self.state
        out = recovery.taken_over(st, self.topo, role, now, HUMAN_WROTE)
        if role in st.brief_paused:  # the human acts: the brief is typed again after their turn
            out += self.brief_again(role, now, human=True)
            out.append(Effect('brief resumed', role, 'the human wrote to it; its brief comes again'))
        for question in sorted(st.questions.values(), key=lambda q: q.id):
            if question.role == role and question.state == 'open' and ('question open', question.id) not in st.told:
                st.told.add(('question open', question.id))  # answers are explicit (decision: explicit-answers-v4)
                out.append(Effect('question open', role, f'question #{question.id} stays open: what you type to the '
                                  f'{role} answers nothing', tone='problem'))
        if (reason := grammar.pause_reason(text)) is not None and st.life == 'running':
            return out + self.pause(reason or f"paused from the {role}'s pane", now, busy or {})
        return out  # the turn it starts is private; its end says so

    def answer(self, text, now, question=None, expect=None):
        """The human's answer goes to the member that asked, with its question quoted (questions.answer)."""
        return questions.answer(self.state, self.topo, text, now, question, expect)

    def pause(self, reason, now, busy):
        """Under revision 4 a question whose time ran out before the pause times out first; the rest stop waiting."""
        st = self.state
        out = questions.expire(st, now)
        questions.stop_clocks(st, now)
        asked = [r for r in self.topo.order if busy.get(r) or mail.in_flight(st, r) or any(t.role == r for t in st.timers.values())]
        number = st.next('pause')
        for role in asked:
            mail.queue(st, role, 'relay', 'checkpoint', notes.checkpoint(reason), now, what='pause', pause=number)
        st.life, st.pause = 'paused', {'reason': reason, 'asked': asked, 'in': [], 'number': number}
        return out + [Effect('paused', None, 'checkpoint queued for the ' + ', '.join(asked) if asked
                             else 'nobody was in a turn')]

    def resume(self, now, mid=()):
        """The human's Resume of a pause: the clocks start again (comeback.clocks), each member that holds work gets one
        resume remark, and every failure waiting is recovered. mid: members in the human's own turn now; theirs waits
        for its end (human_done). In a running relay or before it runs, Resume is Try again (retry)."""
        st = self.state
        if st.life != 'paused':
            return self.retry(now, mid)
        number = (st.pause or {}).get('number')
        st.life, st.pause = 'running', None
        for message in st.messages.values():
            if message.kind == 'checkpoint' and message.state == 'queued':
                message.state = 'dropped'
        comeback.clocks(st, now)
        for role in self.topo.order:
            if requests.held(st, role):
                comeback.remark(st, role, number)
        queued, waits, _ = comeback.recover_all(self, now, mid)
        return [Effect('resumed', None, comeback.said('resumed', queued, waits))]

    def retry(self, now, mid=()):
        """Try again: each failure waiting is recovered, and before the relay runs a member whose brief was lost gets
        its setup text once more. Only the incidents of what it recovered start their clocks again; no other hold
        lifts. Nothing to do: no effect."""
        st = self.state
        if st.life not in ('running', 'setup') or not (st.failures or comeback.lost_briefs(st, self.topo)):
            return []
        queued, waits, items = comeback.recover_all(self, now, mid)
        comeback.clocks(st, now, items)
        return [Effect('retried', None, comeback.said('retried', queued, waits))]

    def reopened(self, now, revived):
        """A runtime opened this relay on its saved state (revived: after the Workspace was closed). Only the question
        clocks care: the time it was not running does not count (questions.reopened)."""
        return questions.reopened(self.state, now, revived)

    def held_lifted(self, now):
        """The runtime's own hold (a reopened Workspace) ended: the clocks start again as after a pause."""
        comeback.clocks(self.state, now)
        return []

    def finish(self, now):
        """The human's End: it never lets the PC power off."""
        if self.state.life != 'stopped':
            mail.stop(self.state, 'by you', now)
        return [Effect('stopped', None, 'by you')]

    # --- time -------------------------------------------------------------------------------------------------------------------
    def shutdown_switch(self, on, since, now):
        """The PC-wide shutdown as the runtime read it, before the events and the tick of its step: on or off, and when
        this period began (unattended.py)."""
        return unattended.switch(self.state, on, since, now)

    def tick(self, now, busy=None, shutdown_on=None):
        """Time passed. shutdown_on: the switch as last given to shutdown_switch unless the caller says otherwise."""
        st = self.state
        if st.life != 'running':
            return []
        busy = busy or {}
        shutdown_on = st.shutdown is not None if shutdown_on is None else shutdown_on
        out = (unattended.expire(st, self.topo, now) + finish.check(st, self.topo, now) + recovery.timers_due(st, self.topo, now, busy)
               + recovery.ladder(st, self.topo, now, busy, shutdown_on) + quiet.remind(st, self.topo, now, busy))
        questions.checkpoint(st, now)
        return out + questions.expire(st, now)   # after the ladder: a relay it stopped keeps the question open

    # --- views ------------------------------------------------------------------------------------------------------------------
    def power_off_allowed(self):
        return self.state.life == 'stopped' and self.state.end_reason in ('done', 'partial', 'stuck')

    def drafts(self, state='open'):
        return [{'id': d.id, 'role': d.role, 'text': d.text, 'codes': d.codes}
                for d in self.state.drafts.values() if d.state == state]

    def human_line(self, role):
        return notes.human_line(self.topo, role, self.state.rules, self.state.life == 'paused')

    def status(self):
        st = self.state
        return {'shape': self.topo.name, 'protocol': PROTOCOL, 'order': list(self.topo.order), 'life': st.life,
                'end_reason': st.end_reason, 'holds': {r: [requests.label(i) for i in requests.held(st, r)] for r in self.topo.order},
                'open': [{'number': i.number, 'kind': i.kind, 'from': i.issuer, 'holder': i.holder}
                         for i in sorted(st.items.values(), key=lambda i: i.number) if i.state == 'open'],
                'questions': [{'id': q.id, 'by': q.role, 'text': q.text, 'blocking': q.blocking}
                              for q in st.questions.values() if q.state == 'open'],
                'drafts': len(self.drafts()), 'brief_paused': sorted(st.brief_paused),
                'resumable': st.life == 'paused' or bool(st.brief_paused and st.life != 'stopped'),
                'retry': comeback.waiting(st, self.topo)}
