"""A hook event for a member of a version 4 relay, applied (Inbox, part of Route4).

Each event is one journalled input under its own identity (turns.identity). A turn's start binds it to the delivery
its prompt is; its end settles only that delivery, and only when every identity both carry agrees (turns.belongs). An
end that could belong to an earlier turn closed unseen is left unapplied and uses nothing up, however late it comes;
once such ends account for every turn that could own them, the open turn is over, never settled (turns.unplaced). One
from another turn settles nothing.
What the human types is always accepted and starts their own turn, even while a relay turn runs (a Codex input added to
a running turn too): the protocol interrupts a delivery whose turn had started (it is raised again by number after the
human's turn) and leaves one typed but never started uncertain; only the parts the agent addresses on purpose, and
the top's PAIR-DONE, leave a human turn. The one added input that is no addition is the first message of a Codex turn
reported before it listed any (first_input; decision: rules-revision-11). The conversation a crash restart resumes is updated only from an event that
was applied, never from a stale one, nor from the delayed SessionEnd of an older conversation."""
from __future__ import annotations

from .. import system
from ..shared.grammar import failure_kind, retry_wait, transcript_origin
from ..shared.limit_time import ends
from ..system import Late, clean, conversation
from ..protocol.types import Effect
from . import protocol_api as api, turns

time = Late(system, 'time')
UNENDED_KEPT = 4   # turns closed unseen remembered per member, each able to absorb its own late end
UNPLACED = "its end could not be told from an earlier turn's"
UNPLACED_DETAIL = 'it could be the end of an earlier turn; it settles nothing'


class Inbox:
    def handle(self, event):
        """Apply a hook event: True when it was taken here, False for what the shared runtime does for every relay (an
        agent that exited or quit, and the start of an agent it restarted after a crash)."""
        role, name = event.get('role'), event.get('hook_event_name')
        if name == 'SessionEnd' and not self.present(role, event):
            # A delayed end of an older conversation: the member is not quitting the one it is in, and the conversation
            # a crash restart resumes stays the present one.
            self.say(f'An older conversation of the {role} ended', 'quiet', detail='not its present one; nothing changes')
            return True
        if name in ('Exited', 'SessionEnd'):
            return False
        if name == 'SessionStart' and role in self.relay.restarting and event.get('source') in ('resume', 'startup'):
            return False
        self.reopen_check()
        handler = {'UserPromptSubmit': self.prompt, 'Stop': self.ended, 'StopFailure': self.stopped_on_error,
                   'Interrupt': self.interrupted, 'SessionStart': self.session_started, 'UrgentRead': self.urgent_read,
                   'UserPromptAdded': self.added}.get(name)
        self.relay.event_id = None   # never the file's name: the event's own identity (turns.identity) is its key
        if handler:
            handler(role, event, turns.identity(role, event))
        return True

    def accepted(self, role, event):
        """An applied event of this member: its session is the conversation a crash restart resumes."""
        if event.get('session_id'):
            self.status['sessions'][role] = event['session_id']

    def present(self, role, event):
        """Whether an event the shared runtime acts on (SessionEnd) is of the member's present conversation: not from
        before a reopen, and of the session the relay knows it by (one that names none, or a member whose session is
        not known yet, cannot be told apart and is taken as before)."""
        known, session = self.status['sessions'].get(role) or '', str(event.get('session_id') or '')
        return not self.stale(event) and (not known or not session or session == known)

    def lost(self, role):
        """The member's sessions in which a turn closed unseen was forgotten while its end may still come (more were
        closed than UNENDED_KEPT): kept for good in the journal (close_unseen)."""
        return self.rec.setdefault('lost', {}).setdefault(role, [])

    # --- a turn starts -------------------------------------------------------------------------------------------------
    def classify(self, role, text, attachments=0):
        """(origin, delivery) of a turn from its prompt: the relay's when it is the delivery in flight to this member,
        'late' when it is one already called uncertain, 'unknown' when it is empty (no identity: never a receipt), the
        agent's own for its notices and scheduled check-ins, else the human's. attachments: parts of the input that are
        not text (an image beside the text); the relay types text only, so such an input is the human's, never a
        receipt, whatever its text."""
        if attachments:
            return 'you', None
        attempt = self.in_flight_attempt(role)
        if attempt and attempt['state'] in ('typed', 'held') and turns.carries(text, attempt['text']):
            return 'relay', attempt['delivery']
        if attempt and attempt['state'] in ('typed', 'held') and turns.holds(text, attempt['text']):
            return 'combined', attempt['delivery']
        late = [a for _, a in sorted(self.attempts.items()) if a['role'] == role and a['state'] == 'uncertain'
                and turns.carries(text, a['text'])]
        if late:
            return 'late', late[-1]['delivery']
        if not text.strip():
            return 'unknown', None
        if turns.automatic(text, self.relay.crons.get(role, set())):
            return 'auto', None
        return 'you', None

    def opened(self, role, event, origin, delivery, seq, now):
        return turns.opened(event, origin, delivery, seq, now, transcript=self.agent(role) == 'claude')

    def prompt(self, role, event, key):
        now, text, human, took, combined = time.time(), event.get('prompt') or '', [], [], []
        attachments = event.get('attachments') or 0
        rec = self.rec
        open_, unread = rec['turns'].get(role), None
        if self.first_again(role, event, open_):
            return self.added(role, event, f'{key}:first-input')
        if self.second_submit(role, event, open_, text):
            return self.added_by_you(role, event, f'{key}:second:{turns.digest(text)}')
        if open_ and not turns.repeats_open(open_, event) and self.classify(role, text, attachments)[0] == 'you':
            offer = rec['offers'].get(role)   # the human takes the turn over: an urgent file still unclaimed comes back
            if offer and offer['seq'] == open_['seq'] and self.unclaimed(role, offer['delivery']):
                unread = offer['delivery']

        def change():
            open_ = rec['turns'].get(role)
            if open_ and turns.repeats_open(open_, event):
                return []   # the same prompt again (two hook settings, or a resent hook): its turn is already open
            origin, delivery = self.classify(role, text, attachments)
            out = []
            if origin == 'combined':
                # The person's words and the relay's whole paste went in one prompt: an observation, never a receipt.
                # It settles nothing, tells no lead and is never sent again; the turn is the person's (decision:
                # the-relay-does-not-type-over-a-draft).
                out += self.v4.combined(delivery)
                self.touch(delivery, state='combined')
                combined.append(delivery)
                origin, delivery = 'you', None
            if open_ and event.get('turn_id') and open_.get('turn_id') and str(event['turn_id']) != open_['turn_id']:
                out += self.close_unseen(role, 'a new turn started before its end was seen')
            elif open_:
                if origin != 'you':
                    return []   # the agent's own notice, a relay text, or a prompt with no identity inside a running turn
                human.append(text)   # the human's message starts their turn; the relay's turn is over
                took.append(True)
                out += self.withdrawn(role, unread) if rec['offers'].get(role) else []
                seq = rec['seq'][role] = rec['seq'].get(role, 0) + 1
                rec['turns'][role] = self.opened(role, event, 'you', None, seq, now)
                return out + self.v4.human_typed(role, text, now, self.busy())
            if origin == 'late':
                out.append(Effect('late', role, f'a message called uncertain reached the {role} after all'))
                self.touch(delivery, state='late')
                origin, delivery = 'auto', None
            took.append(True)
            seq = rec['seq'][role] = rec['seq'].get(role, 0) + 1
            rec['turns'][role] = self.opened(role, event, origin, delivery, seq, now)
            self.await_first(role, event)
            if origin == 'relay':
                self.relay.typing_clear(role)   # a held paste the person sent: its turn is the receipt
                self.v4.delivery_started(delivery, now)
                self.touch(delivery, session=event.get('session_id') or '', turn=turns.turn_name(event), prompt=text)
            elif origin == 'you':
                human.append(text)
                out += self.v4.human_typed(role, text, now, self.busy())
            return out
        _, applied = self.apply(key, 'prompt', role, event, change)
        if applied and took:
            self.accepted(role, event)
            self.side[role] = 'working'
            self.relay.restarting.pop(role, None)
        for delivery in combined if applied else ():
            filed = 'saved to a file' in str((self.attempts.get(delivery) or {}).get('text') or '')
            self.say("Your prompt included the relay's paste." if filed else
                     'Your message and a relay delivery were submitted together. The whole delivery was in the prompt. '
                     'Check your message before continuing. The relay will not send it again.', 'problem')
        for said in human if applied else ():
            self.relay.last_human = self.heard_human[role] = time.monotonic()
            conversation(self.dir, 'You → ' + role.title(), said)
            self.say('You messaged the ' + role + '.')

    def second_submit(self, role, event, open_, text):
        """Whether a Claude prompt is a second submission under the open turn's own prompt id with other words: the
        person sent more while the turn ran, or sent the relay's held paste with words of their own. It is told apart
        before the journal would take it for a copy of the first (decision: the-relay-does-not-type-over-a-draft). A
        notification Claude starts by itself is never one."""
        return bool(open_ and self.agent(role) == 'claude' and turns.agree(open_, event) and turns.decisive(open_, event)
                    and turns.digest(text) != open_['digest'] and text.strip()
                    and not turns.automatic(text, self.relay.crons.get(role, set())))

    def added_by_you(self, role, event, key):
        """A second submission in a running Claude turn: the person's addition, once. The turn is theirs from now:
        the delivery that started it is never settled by it, and its Stop still ends it."""
        now, text = time.time(), event.get('prompt') or ''

        def change():
            open_ = self.rec['turns'].get(role)
            if not open_ or not turns.agree(open_, event):
                return []
            if open_['origin'] == 'you':
                return []   # their own turn already: only the words are kept
            open_.update(origin='you', delivery=None)
            return self.v4.human_typed(role, text, now, self.busy())
        _, applied = self.apply(key, 'added', role, event, change)
        if applied:
            self.relay.last_human = self.heard_human[role] = time.monotonic()
            conversation(self.dir, 'You → ' + role.title() + ' · added', text)
            self.say('You added to the ' + role + "'s turn.")

    def await_first(self, role, event):
        """A turn reported before it listed any input, from revision 11: it keeps the delivery in flight to the member
        now, which only its first input may turn out to be (first_input)."""
        attempt = self.in_flight_attempt(role)
        if event.get('empty') and self.v4.state.rules >= 11 and attempt and attempt['state'] in ('typed', 'held'):
            self.rec['turns'][role]['awaits'] = attempt['delivery']

    def first_again(self, role, event, open_):
        """Whether a prompt is that first input, reported as the turn's start by a watcher started again (it has seen
        nothing of the turn). Its identity is the empty start's, so it is recognised before the journal drops it."""
        return bool(open_ and 'awaits' in open_ and (event.get('prompt') or event.get('attachments'))
                    and turns.agree(open_, event) and turns.decisive(open_, event))

    def first_input(self, role, event, open_, awaited):
        """The delivery this first input is, else None. Every condition, or it is the human's: the same delivery still
        outstanding; the session and the turn named on both sides and equal; the input's index 0 and no part but text,
        both given (a watcher started again reports the turn's start, which is its first input); the text exactly the
        one typed (never turns.carries, which allows other spacing and a wrapper)."""
        attempt = self.in_flight_attempt(role)
        index = 0 if event.get('hook_event_name') == 'UserPromptSubmit' else event.get('input')
        same = all(open_.get(name) and str(event.get(field) or '') == open_[name]
                   for name, field in (('session', 'session_id'), ('turn_id', 'turn_id')))
        if attempt and attempt['delivery'] == awaited and attempt['state'] in ('typed', 'held') and same \
                and index == 0 and event.get('attachments') == 0 and event.get('prompt') == attempt['text']:
            return awaited
        return None

    def added(self, role, event, key):
        """An input added to a running Codex turn (Codex takes it into that turn). The first input of a turn reported
        empty, when it is the delivery in flight, is that turn's start. Any other is the human's: the turn is theirs
        now, so the delivery that started it is interrupted, never settled by it."""
        now, text, took = time.time(), event.get('prompt') or '', []

        def change():
            open_ = self.rec['turns'].get(role)
            if not open_ or not turns.agree(open_, event) or open_['origin'] == 'you':
                return []
            if 'awaits' in open_:
                delivery = self.first_input(role, event, open_, open_.pop('awaits'))   # used up, a mismatch too
                if delivery is not None:
                    took.append(True)
                    open_.update(origin='relay', delivery=delivery, digest=turns.digest(text), prompt=text)
                    self.relay.typing_clear(role)
                    self.v4.delivery_started(delivery, now)
                    self.touch(delivery, session=open_['session'], turn=open_['turn'], prompt=text)
                    return []
            open_.update(origin='you', delivery=None)
            return self.v4.human_typed(role, text, now, self.busy())
        _, applied = self.apply(key, 'added', role, event, change)
        if applied and took:
            self.side[role] = 'working'

    # --- whose end is it -----------------------------------------------------------------------------------------------
    def stale(self, event):
        restored = self.rec.get('restored') or 0
        return bool(restored and (event.get('time') or restored) < restored)

    def match(self, role, event):
        """(verdict, turn) for a turn end, failure or interrupt: 'open' (the open turn's), 'ambiguous' (it could be the
        open turn's or an earlier turn's closed unseen, or, in a lost session, it names nothing: not applied, and it
        uses nothing up), 'unplaced' (the
        ambiguous ends now account for every one of those turns: the open turn is over, never settled), 'stale'
        (another turn's, from before a reopen, or of another conversation than the member's present one), 'repeat' (an
        end already applied, under another file name) or 'unseen' (no turn is open: its start was never seen). A late
        end that an earlier turn closed unseen positively owns (it names it, or nothing else is open) is used up by
        it."""
        rec = self.rec
        open_, closed = rec['turns'].get(role), rec['closed'].setdefault(role, [])
        unended, lost = rec.setdefault('unended', {}).setdefault(role, []), self.lost(role)
        if open_ is not None:
            verdict = turns.belongs(open_, event, unended, lost)
            if verdict == 'yes':
                return 'open', open_
            if verdict == 'ambiguous':
                return ('unplaced' if turns.unplaced(open_, event, unended, lost) else 'ambiguous'), open_
            old = turns.owner(unended, event)
            if old is not None:
                unended.remove(old)
            return ('repeat' if turns.repeats_closed(closed, event) else 'stale'), old
        if turns.repeats_closed(closed, event):
            return 'repeat', None
        if turns.unattributed(event) and turns.identities(event)['session'] in lost:
            # The lost-session guard, before an end can become an unseen private turn whose addressed words would go on:
            # it could be the late end of a forgotten turn of that session (R98).
            return 'ambiguous', None
        old = turns.owner(unended, event)
        if old is not None:
            unended.remove(old)
            return 'stale', old
        # An end of another conversation than the member's present one is no turn of it: its words go nowhere, and its
        # session never becomes the one a crash restart resumes.
        return ('unseen' if self.present(role, event) else 'stale'), None

    # --- a turn ends ---------------------------------------------------------------------------------------------------
    def ended(self, role, event, key):
        now, text, said = time.time(), clean(event.get('last_assistant_message') or '').strip(), []
        relay, rec = self.relay, self.rec
        # What the end says runs in the background and what the agent scheduled for itself: taken only from an end the
        # journal accepts as the present conversation's (R99), never from a stale, repeated or unplaced one.
        tasks = [task for task in event.get('background_tasks') or []
                 if isinstance(task, dict) and task.get('status') == 'running']
        crons = {str(cron.get('prompt') or '').strip() for cron in event.get('session_crons') or [] if isinstance(cron, dict)}
        unread = self.take_back(role, event, now)

        def change():
            verdict, open_ = self.match(role, event)
            said.append(verdict)
            if verdict in ('repeat', 'stale', 'ambiguous'):
                return []
            if verdict == 'unplaced':
                return self.close_unplaced(role)
            closed = rec['closed'].setdefault(role, [])
            if verdict == 'unseen':
                turns.remember(closed, turns.closing(None, event))
                if self.v4.state.life == 'setup':
                    said.append('before')
                    return []
                # private, and it settles nothing: no delivery, and no question (decision: rules-revision-4)
                return self.v4.turn_ended(role, text, now, origin='you', settle=False)
            out = self.withdrawn(role, unread)
            origin, delivery = open_['origin'], open_['delivery']
            seen = origin == 'you'   # a start the relay saw as the human's: only that turn may settle a question
            if origin == 'unknown':
                origin = 'you'
            if origin == 'you' and open_.get('prompt_id') and open_.get('transcript') \
                    and transcript_origin(open_['transcript'], open_['prompt_id']) == 'automatic':
                origin = 'auto'   # Claude's own transcript says nobody typed it: the agent's own scheduled turn
            out += self.v4.turn_ended(role, text, now, origin=origin, delivery=delivery if origin == 'relay' else None,
                                      settle=seen)
            found = self.v4.state.deliveries.get(delivery) if origin == 'relay' else None
            if found is not None and found.state == 'answered':
                self.touch(delivery, ended=self.ending(role, open_, event, text, now))
            turns.remember(closed, turns.closing(open_, event))
            rec['turns'].pop(role, None)
            rec['failures'].pop(role, None)
            said.append(origin)
            return out
        outcome, applied = self.apply(key, 'ended', role, event, change)
        if applied:
            if said and said[0] in ('open', 'unseen'):
                self.accepted(role, event)
                relay.background[role], relay.crons[role] = tasks, crons
            if said and said[0] in ('open', 'unseen', 'unplaced'):
                self.side[role] = 'idle'
            self.log_reply(role, text, outcome, said)

    @staticmethod
    def ending(role, turn, event, text, now):
        """The turn that ended a delivery, as the journal keeps it (journal_view reports it in settled_by): the receiving
        turn's session and own prompt, and the end as its event named it (its session, turn id, prompt id and event
        file name), with the start of its reply."""
        found = turns.identities(event)
        return {'role': role, 'session': turn['session'], 'prompt': turn.get('prompt', ''), 'stop_session': found['session'],
                'turn_id': found['turn_id'], 'prompt_id': found['prompt_id'], 'event': str(event.get('event_id') or ''),
                'reply': text[:500], 'at': now}

    def take_back(self, role, event, now):
        """Before a turn end is applied: the urgent file offered to the turn it ends, taken back if its hook never
        claimed it. Returns the delivery taken back unread, else None."""
        offer, open_ = self.rec['offers'].get(role), self.rec['turns'].get(role)
        if not offer or not open_ or open_['seq'] != offer['seq']:
            return None
        if turns.belongs(open_, event, self.rec.get('unended', {}).get(role, ()), self.lost(role)) != 'yes':
            return None
        return offer['delivery'] if self.unclaimed(role, offer['delivery']) else None

    def withdrawn(self, role, unread):
        """The offer of the turn now ending is over: unread, it waits again; claimed with no read mark, the protocol
        leaves it uncertain when the turn ends."""
        self.rec['offers'].pop(role, None)
        return api.withdraw(self.v4, unread) if unread is not None else []

    def close_unseen(self, role, why, late=True):
        """The open turn is over without an end the relay can apply (Esc on Claude, a new Codex turn, the relay's own
        Esc, its own interrupt, an end it cannot place): what started it is interrupted, never settled, and an urgent
        file offered to it is taken back or left uncertain. late: its end may still come (it was never seen), so it is
        remembered until a late end positively its own uses it up, and meanwhile an end that names only its session
        settles nothing else."""
        open_ = self.rec['turns'].pop(role, None)
        if not open_:
            return []
        offer, out, now = self.rec['offers'].get(role), [], time.time()
        if offer and offer['seq'] == open_['seq']:
            out += self.withdrawn(role, offer['delivery'] if self.unclaimed(role, offer['delivery']) else None)
        record = {'session': open_['session'], 'turn_id': open_.get('turn_id', ''), 'prompt_id': open_.get('prompt_id', '')}
        turns.remember(self.rec['closed'].setdefault(role, []), {**record, 'turn': open_['turn'], 'digest': '',
                                                                  'kind': 'unseen'})
        if late:
            unended = self.rec.setdefault('unended', {}).setdefault(role, [])
            unended.append({**record, 'at': now})
            for old in unended[:-UNENDED_KEPT]:
                # Forgotten while its end may still come: its session is marked for good, never cleared by a count (a
                # new session is free of it), so that no count of late ends closes a turn of that session, and no end
                # that names only that session settles one.
                lost = self.lost(role)
                if old['session'] not in lost:
                    lost.append(old['session'])
            del unended[:-UNENDED_KEPT]
        if open_['delivery'] is not None:
            out += api.interrupt(self.v4, open_['delivery'], now, why)
        return out

    def close_unplaced(self, role):
        """The ends that came account for every turn that could own them, the open one among them (turns.unplaced):
        it is over, its end was seen but cannot be told apart, so it is never settled and leaves no late end behind."""
        return self.close_unseen(role, UNPLACED, late=False)

    def log_reply(self, role, text, outcome, said):
        title, whats = role.title(), [effect['what'] for effect in outcome]
        body = text or '(no reply text)'
        if 'stale' in said:
            conversation(self.dir, f'{title} (a turn end from another turn, not applied)', body)
            self.say(f'The {role} finished another turn', detail='not applied: it is not the turn the relay waits on')
        elif 'ambiguous' in said or 'unplaced' in said:
            conversation(self.dir, f'{title} (a turn end that could be an earlier turn\'s, not applied)', body)
            self.say(f'The {role} finished a turn the relay cannot place', 'quiet', detail=UNPLACED_DETAIL)
        elif 'before' in said:
            conversation(self.dir, f'{title} (a turn from before the relay, not forwarded)', body)
            self.say(f'The {role} finished a turn from before the relay', detail='not forwarded')
        elif 'unseen' in said or 'you' in said:
            gone = 'sent' in whats or 'done' in whats
            conversation(self.dir, f'{title} → You' + (' (its addressed parts went on)' if gone else ' (not forwarded)'), body)
            if 'unseen' in said:
                self.say(f'The {role} finished a turn whose start the relay did not see', detail='it settles nothing')
        elif len(said) > 1:
            conversation(self.dir, title, body)

    # --- a turn stops on an error, or is interrupted --------------------------------------------------------------------
    def stopped_on_error(self, role, event, key):
        now, error = time.time(), str(event.get('error') or 'unknown')
        details = clean(event.get('error_details') or event.get('last_assistant_message') or '').strip()
        rec, took, unplaced = self.rec, [], []
        unread = self.take_back(role, event, now)

        def change():
            verdict, open_ = self.match(role, event)
            if verdict in ('repeat', 'stale', 'ambiguous'):
                return []
            if verdict == 'unplaced':
                unplaced.append(True)
                return self.close_unplaced(role)
            took.append(True)
            if verdict == 'unseen':
                open_ = {'origin': 'unknown', 'delivery': None, 'session': event.get('session_id') or '',
                         'turn': turns.turn_name(event)}
            out = self.withdrawn(role, unread)
            rec['turns'].pop(role, None)
            turns.remember(rec['closed'].setdefault(role, []), turns.closing(open_ if verdict == 'open' else None, event))
            if open_['origin'] in ('you', 'unknown') and not self.owes(role, 'retry'):
                return out   # the human's own turn: they are there to see it
            count = rec['failures'][role] = rec['failures'].get(role, 0) + 1
            kind = failure_kind(error)
            wait, said_by = retry_wait(kind, count), f"{details}\n{event.get('last_assistant_message') or ''}"
            return out + self.v4.turn_failed(role, now, error, delivery=open_['delivery'],
                                             retry_at=None if wait is None else now + wait,
                                             until=ends(said_by, now) if kind == 'rate_limit' else None)
        _, applied = self.apply(key, 'failed', role, event, change)
        if applied and took:
            self.accepted(role, event)
            self.side[role] = 'idle'
            conversation(self.dir, f'{role.title()} · stopped on an error ({error})', details or '(no details)')
        if applied and unplaced:
            self.side[role] = 'idle'
            self.say(f'The {role} finished a turn the relay cannot place', 'quiet', detail=UNPLACED_DETAIL)

    def interrupted(self, role, event, key):
        """The provider reports the turn interrupted (OpenCode's plugin and the Codex watcher; neither reports a Stop
        after it): that is its end, seen, so it leaves no late end to wait for."""
        took, unplaced = [], []

        def change():
            verdict, _ = self.match(role, event)
            if verdict == 'unplaced':
                unplaced.append(True)
                return self.close_unplaced(role)
            if verdict != 'open':
                return []
            took.append(True)
            return self.close_unseen(role, 'its turn was interrupted', late=False)
        _, applied = self.apply(key, 'interrupted', role, event, change)
        if applied and took:
            self.accepted(role, event)
            self.side[role] = 'idle'
            self.esc.pop(role, None)
            self.say(f"The {role}'s turn was interrupted.")
        if applied and unplaced:
            self.side[role] = 'idle'
            self.esc.pop(role, None)
            self.say(f'The {role} finished a turn the relay cannot place', 'quiet', detail=UNPLACED_DETAIL)

    # --- the conversation itself -----------------------------------------------------------------------------------------
    def session_started(self, role, event, key):
        source, now, rec = event.get('source'), time.time(), self.rec
        if source == 'startup':
            self.up.add(role)   # a launched member is up: its brief can be typed

        def change():
            open_ = rec['turns'].get(role)
            if source == 'compact':
                where = [event.get('session_id') or '', open_['seq'] if open_ else -rec['seq'].get(role, 0)]
                if rec['compact'].get(role) == where:
                    return []   # the same compaction reported again
                rec['compact'][role] = where
                return self.v4.compacted(role, now, mid_turn=open_ is not None)
            if source in ('clear', 'resume'):
                return self.close_unseen(role, f'its conversation was {source}ed') + self.v4.cleared(role, now)
            return []
        _, applied = self.apply(key, 'session', role, event, change)
        if applied:
            self.accepted(role, event)
        if applied and source in ('clear', 'resume'):
            self.side[role] = 'idle'
            self.relay.setup_sent[role] = False
