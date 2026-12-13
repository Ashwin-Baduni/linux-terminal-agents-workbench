"""The relay's rules, version 4, for any topology: one object per relay, one method per event. The runtime says what
happened (a delivery was typed, a turn started with it, a turn ended, failed, was compacted; the human typed or
answered; time passed) and asks what to type next. Every call takes the time; every effect comes back as data. The
moves on deliveries and members (typing, failures, interruptions, urgent mail, clear, compaction) are in moves.py,
which Relay mixes in; the turns, the human's controls and time are here."""
import re

from . import effects, grammar, mail, notes, recovery, requests, state_io, topology
from .moves import Moves
from .types import KNOWN_PROTOCOLS, PROTOCOL, Effect, ProtocolError, State

READY = re.compile(r'[\W_]*(?:ready[\W_]*)?', re.I)
SETUP_READY = re.compile(r'[\W_]*ready\b', re.I)  # a reply to the brief that starts with READY joins the relay
# Small models often put READY under a relay header ("PAIR-REPLY #41" then "READY"): one header line, then READY alone.
HEADED_READY = re.compile(r'[\W_]*PAIR-[A-Z]+[^\n]*\n[\W_]*ready[\W_]*', re.I)


def says_ready(text):
    """READY to the brief: the reply starts with READY, or READY is its only word under one relay header."""
    return bool(SETUP_READY.match(text) or HEADED_READY.fullmatch(text.strip()))
ASK_READY = 3  # notes asking a member for READY; after that only the human is told
HUMAN_WROTE = 'the human wrote to you'
# What may leave a turn the human started: the parts the agent addressed on purpose, and the top's PAIR-DONE (with the
# confirmation it may need first).
HUMAN_TURN_EFFECTS = ('send', 'accept', 'cancel', 'draft', 'done', 'confirm')


class Relay(Moves):
    def __init__(self, shape='four', members=None, protocol=PROTOCOL, folder=''):
        """shape: a topology name; members: {role: pane name}; folder: where the role's reference files are (named in
        reminders). An unknown protocol or a broken topology is refused here, before any state exists."""
        if protocol not in KNOWN_PROTOCOLS:
            raise ProtocolError(f'relay protocol {protocol} is not known to this program (it knows {KNOWN_PROTOCOLS}); '
                                'unpair the relay or update the program')
        self.topo = topology.get(shape)
        self.state = State(shape, topology.members(self.topo, members))
        self.folder = folder

    @classmethod
    def restore(cls, data, folder):
        """The relay a runtime kept as state_io.dump(relay.state), on reopen: the same state, topology and rules;
        folder as at start. Data of another format or protocol is refused (ProtocolError) before anything is built."""
        state = state_io.load(data)
        relay = cls(state.topology, state.members, data['protocol'], folder)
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
        if asked >= ASK_READY:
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

    # --- deliveries and members: moves.Moves (typing, failures, interruptions, urgent mail, clear, compaction) -------

    # --- turns ------------------------------------------------------------------------------------------------------------------
    def turn_ended(self, role, text, now, origin='relay', delivery=None):
        """A turn of this member ended. delivery: the one that started it (only a started delivery to this member
        counts; a turn never settles another). origin: 'relay', 'auto' (its own tool) or 'you' (the human). A turn
        the human started settles no delivery, whatever id comes with it."""
        st, text = self.state, text or ''
        if origin == 'you':
            return recovery.taken_over(st, self.topo, role, now, HUMAN_WROTE) + self._human_turn(role, text, now)
        found = st.deliveries.get(delivery)
        found = found if found and found.to == role and found.state == 'started' else None
        if not found and role in st.brief_paused and says_ready(text):
            return self._brief_resumed(role, now)  # its brief arrived after all
        if not found:
            return self._agent_turn(role, text, now, origin, None)
        mail.answered(st, found)
        return self._unread_urgent(found, now) + self._agent_turn(role, text, now, origin, found)

    def _agent_turn(self, role, text, now, origin, found):
        """The rest of turn_ended for a turn the agent's own work or a relay delivery (found, answered now) started."""
        st = self.state
        kinds = tuple(m.kind for m in mail.messages(st, found)) if found else ()
        if 'brief' in kinds:
            if st.life == 'setup':
                return self._setup_reply(role, text, now)
            if READY.fullmatch(text):
                return [Effect('quiet', role, 'READY to the brief again')]
            found, kinds, origin = None, (), 'auto'  # more than READY: read like its own turn; it answers no work
        if st.life != 'running' and not (st.life == 'paused' and 'checkpoint' in kinds):
            return [Effect('ignored', role, f'the relay is {st.life}')]
        if 'checkpoint' in kinds:
            st.notes.append((now, role, 'checkpoint', text))
            st.pause['in'].append(role)
            return [Effect('checkpoint', role, text)]
        confirm = 'done' if 'confirm-done' in kinds else 'handoff' if 'confirm-handoff' in kinds else None
        turn = requests.Turn(role, origin, now, mail.bound(st, found), kinds, confirm)
        reading = grammar.read(text, self.topo, role, st.members)
        faults, todo = requests.decide(st, self.topo, turn, reading)
        if faults:
            return recovery.hold(st, self.topo, role, text, faults, reading.parts, now)
        if todo and todo[0]['do'] == 'loose':
            return recovery.loose(st, self.topo, role, todo[0]['text'], now)
        outcomes = effects.apply(st, self.topo, turn, todo)
        draft = mail.repair_draft(st, found)
        # Every part with words is the correction: a short reply split from the note it held is the same words.
        sent = [part.body for part in reading.parts if part.body]
        if draft and st.drafts[draft].state == 'open' and recovery.corrects(st.drafts[draft], sent):
            # A draft closes by PAIR-DRAFT or by its correction: the reply to its note that sends its words again. An
            # unrelated send, or a quiet reply, gives nothing up.
            recovery.resolve(st, [draft], 'resent')
            outcomes.append(Effect('resolved', role, f'{draft} resent'))
        st.repairs.pop(role, None)
        return outcomes

    def _human_turn(self, role, text, now):
        """A turn the human started stays with them: only parts the agent addressed on purpose leave it, and the top's
        PAIR-DONE ends the relay."""
        st = self.state
        if st.life != 'running':
            return [Effect('ignored', role, f'the relay is {st.life}')]
        reading = grammar.read(text, self.topo, role, st.members)
        turn = requests.Turn(role, 'you', now)
        faults, todo = requests.decide(st, self.topo, turn, reading, human=True)
        out = [Effect('private', role, 'its parts for the team were not valid: ' + '; '.join(f.detail for f in faults)
                      if faults else '')]
        if not faults and todo:
            out += effects.apply(st, self.topo, turn, [e for e in todo if e['do'] in HUMAN_TURN_EFFECTS])
        return out + (recovery.human_done(st, self.topo, role, now) if st.life == 'running' else [])

    # --- the human ------------------------------------------------------------------------------------------------------------
    def human_typed(self, role, text, now, busy=None):
        """The human typed to a member: that starts the human's own turn, which is private (a relay turn it interrupts
        is never settled by it). PAIR-PAUSE alone pauses the work."""
        out = recovery.taken_over(self.state, self.topo, role, now, HUMAN_WROTE)
        if role in self.state.brief_paused:  # the human acts: the brief is typed again after their turn
            out += self.brief_again(role, now, human=True)
            out.append(Effect('brief resumed', role, 'the human wrote to it; its brief comes again'))
        found = re.fullmatch(r'\s*PAIR[-_]PAUSE\b[.:]?\s*(.*)', text.strip(), re.I | re.S)
        if found and self.state.life == 'running':
            return out + self.pause(found[1].strip() or f"paused from the {role}'s pane", now, busy or {})
        return out  # the turn it starts is private; its end says so

    def answer(self, text, now, question=None):
        """The human's answer goes to the member that asked, with its question quoted. A question number that does not
        exist, or one already answered, is refused: nothing is sent and the saved answer stands."""
        st = self.state
        if question is not None:
            found = st.questions.get(question)
            if found is None or found.state == 'answered':
                why = 'no such question' if found is None else 'it is already answered; the first answer stands'
                return [Effect('refused', None, f'answer to question {question}: {why}', tone='problem')]
        else:
            found = next((q for q in sorted(st.questions.values(), key=lambda q: (not q.blocking, q.id)) if q.state == 'open'), None)
        if found is None:
            mail.queue(st, self.topo.top, 'human', 'answer', text, now, what='a message from the human')
            return [Effect('answer', self.topo.top)]
        late = found.state == 'expired'
        found.state, found.answer, found.answered = 'answered', text, now
        mail.queue(st, found.role, 'human', 'answer', notes.answer_body(found.text, text), now,
                   what='answer to your question' + (' (you have decided meanwhile)' if late else ''))
        return [Effect('answer', found.role)]

    def pause(self, reason, now, busy):
        st = self.state
        asked = [r for r in self.topo.order if busy.get(r) or mail.in_flight(st, r) or any(t.role == r for t in st.timers.values())]
        for role in asked:
            mail.queue(st, role, 'relay', 'checkpoint', notes.checkpoint(reason), now, what='pause')
        st.life, st.pause = 'paused', {'reason': reason, 'asked': asked, 'in': []}
        return [Effect('paused', None, reason)]

    def resume(self, now):
        st = self.state
        if st.life != 'paused':
            return []
        st.life, st.pause = 'running', None
        for message in st.messages.values():
            if message.kind == 'checkpoint' and message.state == 'queued':
                message.state = 'dropped'
        for role in self.topo.order:
            held = requests.held(st, role)
            if held:
                st.prefaces.setdefault(role, []).append(notes.resumed(held))
        return [Effect('resumed', None)]

    def finish(self, now):
        """The human's End: it never lets the PC power off."""
        if self.state.life != 'stopped':
            mail.stop(self.state, 'by you', now)
        return [Effect('stopped', None, 'by you')]

    # --- time -------------------------------------------------------------------------------------------------------------------
    def tick(self, now, busy=None, shutdown_on=False):
        if self.state.life != 'running':
            return []
        busy = busy or {}
        return recovery.timers_due(self.state, now, busy) + recovery.ladder(self.state, self.topo, now, busy, shutdown_on)

    # --- views ------------------------------------------------------------------------------------------------------------------
    def power_off_allowed(self):
        return self.state.life == 'stopped' and self.state.end_reason in ('done', 'partial', 'stuck')

    def drafts(self, state='open'):
        return [{'id': d.id, 'role': d.role, 'text': d.text, 'codes': d.codes}
                for d in self.state.drafts.values() if d.state == state]

    def human_line(self, role):
        return notes.human_line(self.topo, role)

    def status(self):
        st = self.state
        return {'shape': self.topo.name, 'protocol': PROTOCOL, 'order': list(self.topo.order), 'life': st.life,
                'end_reason': st.end_reason, 'holds': {r: [requests.label(i) for i in requests.held(st, r)] for r in self.topo.order},
                'open': [{'number': i.number, 'kind': i.kind, 'from': i.issuer, 'holder': i.holder}
                         for i in sorted(st.items.values(), key=lambda i: i.number) if i.state == 'open'],
                'questions': [{'id': q.id, 'by': q.role, 'text': q.text, 'blocking': q.blocking}
                              for q in st.questions.values() if q.state == 'open'],
                'drafts': len(self.drafts()), 'brief_paused': sorted(st.brief_paused)}
