"""The runtime's moves on deliveries and members, as methods of Relay (policy.Relay mixes this class in; policy.py
keeps the turns, the human's controls and time). Every change to the protocol's state is made here or in policy, never
by the runtime itself.

  next_delivery, delivery_started, delivery_not_started   typing a delivery, and whether a turn started with it
  turn_failed     a turn stopped on an API error
  interrupted     a started delivery whose turn ended without its end being seen (Esc on Claude, which reports no
                  Stop; the relay's own Esc after a frozen screen; a new Codex turn)
  withdrawn       a typed delivery the transport proves never reached the agent: its messages wait again
  next_urgent, urgent_taken   urgent mail (PAIR-NOW) typed into a running relay turn
  cleared, compacted, brief_again   a member's conversation cleared or compacted, or its brief perhaps lost
  _checkpoint     a reply to the request for a checkpoint that a pause sends (policy.turn_ended calls it)

Each method needs self.state, self.topo and self.folder (set by Relay)."""
from . import mail, notes, outage, receipt, recovery, requests
from .types import Effect

BRIEF_REPEATS = 1  # a brief that started no turn is queued once more; missed again, typing to the member pauses


class Moves:
    lead_agent = ''   # the top's configured agent, set by the runtime from the relay's config; never saved

    # --- typing a delivery ---------------------------------------------------------------------------------------------
    def next_delivery(self, role, now, big=False, behind=None):
        agent = self.lead_agent if self.state.rules >= 11 else ''
        return mail.dispatch(self.state, self.topo, role, now, big, self.folder, behind, agent)

    def delivery_started(self, delivery, now):
        mail.started(self.state, self.state.deliveries[delivery], now)

    def delivery_not_started(self, delivery, now):
        return recovery.uncertain(self.state, self.topo, self.state.deliveries[delivery], now)

    def turn_failed(self, role, now, error, delivery=None, retry_at=None, until=None):
        """until: when the usage limit that stopped it ends, where the vendor said."""
        st = self.state
        found = st.deliveries.get(delivery)
        found = found if found and found.to == role and found.state == 'started' else None
        lost = self._unread_urgent(found, now)
        if not outage.applies(st, until):
            return lost + recovery.interrupted(st, self.topo, role, found, now, error, retry_at)
        recovery.interrupted(st, self.topo, role, found, now, error, None)   # its record; the words are outage's
        return lost + outage.begin(st, role, now, until, self.when)

    def combined(self, delivery_id):
        """The person's message and this typed delivery were submitted together in one prompt: an observation, not a
        receipt. The delivery and its messages are uncertain (the end counts them so), no lead is told and nothing is
        typed again. Anything but a delivery only typed: nothing changes."""
        found = self.state.deliveries.get(delivery_id)
        if found is None or found.state != 'attempted':
            return []
        found.state = 'uncertain'
        for message in mail.messages(self.state, found):
            message.state = 'uncertain'
            self.state.told.add(('uncertain', message.id))
        return []

    def interrupted(self, delivery_id, now, why):
        """A turn that started with this delivery ended without its end being seen: the delivery is interrupted and
        never settled, its item stays open, and urgent mail typed into that turn unread is uncertain (as for a turn the
        human takes over). Anything but a started delivery: nothing changes, and no effect."""
        found = self.state.deliveries.get(delivery_id)
        if found is None or found.state != 'started':
            return []
        return recovery.interrupt(self.state, self.topo, found, now, why)

    def withdrawn(self, delivery_id):
        """The transport proves this typed delivery never reached the agent (urgent mail taken back unread, a pane
        found at a shell before typing): it is removed, and its messages wait again, first in line as before.
        Anything but a delivery only typed: nothing changes, and no effect."""
        found = self.state.deliveries.get(delivery_id)
        if found is None or found.state != 'attempted':
            return []
        mail.untype(self.state, found)
        return [Effect('withdrawn', found.to, 'it never reached the agent; it goes first in its next delivery')]

    def _unread_urgent(self, host, now):
        """The turn host started is over: urgent mail typed into it and never reported read stays uncertain."""
        unread = mail.unread_within(self.state, host) if host else []
        return [e for d in unread for e in recovery.uncertain(self.state, self.topo, d, now)]

    # --- urgent mail --------------------------------------------------------------------------------------------------
    def next_urgent(self, role, now):
        """Urgent mail (PAIR-NOW) to type into this member's running turn, as a Delivery, or None. Only into a turn
        that is positively the relay's, with a single claimed attempt: exactly one delivery in flight to the member,
        and its turn started with it. Otherwise the urgent mail goes first in the next delivery. Report it read with
        urgent_taken; urgent mail never reported read by the end of that turn stays uncertain, never typed again."""
        return mail.urgent(self.state, role, now)

    def urgent_taken(self, delivery, now):
        """The urgent delivery was read inside the running turn: its messages reached the member."""
        found = self.state.deliveries.get(delivery)
        if found and mail.taken(self.state, found):
            return [Effect('urgent read', found.to, 'read during its turn')]
        return []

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

    # --- a member's conversation --------------------------------------------------------------------------------------
    def cleared(self, role, now):
        """The member's conversation was cleared: it remembers nothing of the relay. A delivery in flight to it is
        never settled (interrupted when its turn had started, uncertain when not); its brief comes again, then each
        item it holds, in the words it was given, so it can carry on."""
        st = self.state
        out = recovery.taken_over(st, self.topo, role, now, notes.CLEARED_WHY)
        if st.life == 'stopped' or role not in st.briefs:
            return out
        st.remind.discard(role)  # the brief again says what it holds
        # A clear replaces a brief and restatements still waiting (one paused relay, two clears: one brief, one
        # restatement per item; decision: a-paused-relay-types-its-checkpoint).
        for message in st.messages.values():
            if message.to == role and message.state == 'queued' and message.kind in ('brief', 'reconcile'):
                message.state = 'dropped'
        mail.queue(st, role, 'relay', 'brief', st.briefs[role] + '\n\n' + notes.CLEARED, now)
        mine = requests.held(st, role)
        for item in mine:
            if receipt.untyped(st, item):   # revision 6: work still on its way arrives once, by its own message
                continue
            full = f'#{item.number} {receipt.FULL}' if receipt.applies(st) else None   # and its turn is its receipt
            mail.queue(st, role, 'relay', 'reconcile', receipt.restate(item), now, about=item.number, what=full)
        return out + [Effect('cleared', role, f'the brief again, then {len(mine)} item(s) it holds')]

    def compacted(self, role, now, mid_turn):
        """Mid-turn, the next delivery carries a reminder rendered then; between turns, the brief comes again."""
        st = self.state
        if mid_turn:
            st.remind.add(role)
        elif role in st.briefs and not any(m.to == role and m.kind == 'brief' and m.state == 'queued'
                                           for m in st.messages.values()):
            # One brief waits at a time: repeated compactions, while paused above all, refresh the member once.
            mail.queue(st, role, 'relay', 'brief', st.briefs[role] + '\n\n' + notes.AGAIN, now)
        return [Effect('compacted', role)]

    def brief_again(self, role, now, human=False):
        """A brief that may not have arrived is queued once more: the relay's own setup, never work. Nothing (and no
        effect) when one already waits for the member, when the relay has stopped, when the member has no brief, or
        while its typing is paused. Each handshake gets BRIEF_REPEATS such repeats (the count survives state_io and
        starts over once a brief starts a turn); after them, it returns the 'brief-paused' effect instead, and nothing
        is typed to the member until it answers READY or the human acts. human=True: the human asked for the brief
        again; the pause ends and the count starts over."""
        st = self.state
        if role not in st.briefs or st.life == 'stopped':
            return []
        if human:
            st.brief_paused.discard(role)
            st.brief_tries.pop(role, None)
        if role in st.brief_paused or any(m.to == role and m.kind == 'brief' and m.state == 'queued'
                                          for m in st.messages.values()):
            return []
        tries = st.brief_tries.get(role, 0)
        if not human and tries >= BRIEF_REPEATS:
            st.brief_paused.add(role)
            until = 'you Resume or write to it' if st.rules >= 3 else 'it answers READY or you write to it'
            return [Effect('brief-paused', role, f'its brief started no turn, also after {tries} repeat(s): nothing '
                           f'more is typed to it until {until}', tone='problem')]
        if not human:
            st.brief_tries[role] = tries + 1
        mail.queue(st, role, 'relay', 'brief', st.briefs[role], now)
        return []

    def _brief_resumed(self, role, now):
        """A paused member answered READY on its own (turn_ended): typing to it starts again, and before the relay runs
        that READY joins it."""
        st = self.state
        st.brief_paused.discard(role)
        st.brief_tries.pop(role, None)
        out = [Effect('brief resumed', role, 'it answered READY; it is typed to again')]
        return out + (self._ready(role, now) if st.life == 'setup' else [])
