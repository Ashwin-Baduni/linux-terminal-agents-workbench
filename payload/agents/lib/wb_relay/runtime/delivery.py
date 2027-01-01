"""Typing the next delivery into a member's pane (Deliveries, part of Route4), and urgent messages handed into a
running turn.

A delivery is chosen at the moment it is typed (the protocol's selection drops what was withdrawn meanwhile), and its
intent (delivery, recipient, messages, the digest of the exact text) is saved before anything is typed. It is typed
once: no second Enter, no retyping after a timeout or a reopen. A crash before the intent leaves the mail waiting; one
after it leaves the delivery uncertain, shown to the receiver's lead or the human.

PAIR-NOW: an urgent message is handed into a running turn only when that turn is positively the relay's (its prompt
carried the delivery that started it, typed once). A joined Codex gets it through its own steer, for that exact turn;
any other agent through a file its hook claims at its next tool call. A file taken back unread, or a steer Codex
proves it refused, puts the message first in line for the next delivery; a file claimed with no read mark (the hook
stopped between), or a steer with no clear answer, leaves it uncertain."""
from __future__ import annotations

import json
import os
import subprocess
import tempfile
import uuid

from .. import panes, system
from ..shared.settings import LONG
from ..panes import SHELLS
from ..system import AgentGone, Held, Late, NotTyped, conversation
from ..protocol import mail
from . import protocol_api as api, turns

binary = Late(system, 'binary')
on_screen_question = Late(panes, 'on_screen_question')
run = Late(system, 'run')
screen_busy = Late(system, 'screen_busy')
time = Late(system, 'time')
tmux = Late(system, 'tmux')


BUSY_NOTICE = 20   # seconds a brief waits behind a busy pane before the strip says so


class Deliveries:
    def in_flight_attempt(self, role):
        found = [a for _, a in sorted(self.attempts.items())
                 if a['role'] == role and a['kind'] != 'urgent' and a['state'] in ('intent', 'typed', 'held')]
        return found[-1] if found else None

    def free(self, role):
        """Whether the member can be typed to now: no turn of its own, nothing in flight to it, its agent up, its
        screen still."""
        return (role not in self.rec['turns'] and self.in_flight_attempt(role) is None
                and not mail.in_flight(self.v4.state, role) and self.side.get(role) not in ('starting', 'gone')
                and not screen_busy(self.relay.panes[role]))

    def mark_steady(self):
        """Since when this process has seen the relay running without a break (None while it is not). Kept in memory
        only: after a pause, a hold or a restart, how long mail waited behind a running turn is certain from here on."""
        if self.status['mode'] != 'running' or self.rec['held'] or self.v4.state.life != 'running':
            self.steady = None
        elif self.steady is None:
            self.steady = time.time()

    def behind(self):
        """{member: since when} for each member whose running turn is certainly the relay's own: started by the one
        delivery in flight to it, not taken over by the human (decision: rules-revision-7)."""
        self.mark_steady()
        found = {}
        if self.steady is None:
            return found
        for role, turn in self.rec['turns'].items():
            delivery = self.v4.state.deliveries.get(turn.get('delivery'))
            if turn.get('origin') == 'relay' and delivery is not None and delivery.state == 'started' \
                    and len(mail.in_flight(self.v4.state, role)) == 1:
                found[role] = max(turn['at'], self.steady)
        return found

    def deliver(self):
        self.mark_steady()
        if self.rec['held'] or self.status['mode'] == 'stopped' or self.v4.state.life == 'stopped':
            self.busy_since.clear()   # a hold is no waiting: the busy notice counts real waiting only
            return
        for role in self.order:
            waiting = [m for m in self.v4.state.messages.values() if m.to == role and m.state == 'queued']
            brief = any(m.kind == 'brief' for m in waiting)
            if waiting and self.free(role) and not (brief and on_screen_question(self.relay.panes[role])) \
                    and self.box_ready(role, waiting):
                self.busy_since.pop(role, None)
                self.deliver_to(role)
                if self.status['mode'] == 'stopped':
                    return
            elif brief and self.v4.state.life == 'setup':
                self.brief_waits(role)
            else:
                self.busy_since.pop(role, None)

    def box_ready(self, role, waiting):
        """Whether the member's input box was seen empty and still for the guard's quiet interval (one check per step;
        decision: the-relay-does-not-type-over-a-draft). A joined Codex with a known conversation takes its mail through
        Codex's own queue, which never touches the box. Mail the guard cannot check on this client waits, unchanged,
        until the person acts or other mail comes."""
        watcher = self.relay.watching.get(role)
        if watcher and watcher.thread:
            return True
        if self.unsupported.get(role) == tuple(sorted(m.id for m in waiting)):
            return False
        self.unsupported.pop(role, None)
        return self.relay.box_ready(role)

    def brief_waits(self, role):
        """A member's brief waits because its pane is busy (a turn of its own, a question on screen): after BUSY_NOTICE
        seconds of real waiting the strip says so, once, and the status keeps the reason (decision:
        relay-comes-back-v4-0-9). A member still launching or restarting is not busy; its reason is its own."""
        if self.side.get(role) in ('starting', 'gone') or role in self.relay.restarting \
                or self.in_flight_attempt(role) is not None or mail.in_flight(self.v4.state, role):
            self.busy_since.pop(role, None)
            return
        now = time.monotonic()
        since = self.busy_since.setdefault(role, now)
        if now - since >= BUSY_NOTICE and role not in self.busy_said:
            self.busy_said.add(role)
            self.say(f'Waiting for the {role}', detail='pane looks busy. Let it finish or ask it to stop at a safe '
                     'point. Its brief is waiting.')

    def waiting_for(self):
        """Before the relay runs: why each member that has not said READY is waited for (the status and the menus)."""
        st = self.v4.state
        if st.life != 'setup':
            return {}
        reasons = {}
        for role in self.order:
            if role in st.ready:
                continue
            if role in st.brief_paused:
                reasons[role] = 'the brief paused'
            elif (st.failures.get(role) or {}).get('for') == 'brief':
                reasons[role] = 'the start failed'
            elif self.side.get(role) == 'starting':
                reasons[role] = 'launching'
            elif mail.in_flight(st, role) or self.in_flight_attempt(role) is not None:
                reasons[role] = 'brief sent, READY awaited'
            elif role in self.busy_since:
                reasons[role] = 'busy before the brief was sent'
            else:
                reasons[role] = 'brief waiting'
        return reasons

    def typed_text(self, delivery, brief):
        """What is typed for a delivery: its text; a brief that lacks the member's session token gets it (a joined
        Codex's watcher finds its conversation by it; the setup texts written at the start already hold it); a long one
        travels as a file to read."""
        role, text = delivery.to, delivery.text
        token = ((self.config.get('roles') or {}).get(role) or {}).get('token')
        if brief and token and token not in text:
            text += f'\n\n(Relay session {token}.)'
        if len(text) > LONG:
            saved = self.attachment(delivery, text)
            text = (text.split('\n', 1)[0] + f'\n\nThis delivery is {len(text):,} characters, so it was saved to a file. '
                    f'Read the whole file before acting:\n{saved}\n\nIt begins:\n\n' + text[:1500] + '\n…')
        return text

    def attachment(self, delivery, text):
        """Where a long delivery's whole text is written, read-only (0444). An OpenCode member reads it at
        <relay>/attachments/<role>/<message id>.md, a folder its sandbox mounts for that role alone at the same path (the
        relay's own folder is sealed from it); any other member at <relay>/messages/delivery-<id>.md."""
        if self.agent(delivery.to) == 'opencode':
            path = self.dir / 'attachments' / delivery.to / f'{delivery.messages[0]}.md'
        else:
            path = self.dir / 'messages' / f'delivery-{delivery.id}.md'
        path.parent.mkdir(parents=True, exist_ok=True)
        with tempfile.NamedTemporaryFile('w', dir=path.parent, prefix='.', delete=False) as file:
            file.write(text)
        os.chmod(file.name, 0o444)
        os.replace(file.name, path)
        return path

    def transmit(self, role, text):
        """Type the text into the member's pane, or hand it to a joined Codex's own queue: 'paste' or 'queue'. A queue
        that cannot even be started (no Codex program) is a definite refusal before anything was submitted, so the text
        is pasted instead. Any other answer from the queue, a failure or a timeout, may follow a submission: it is never
        pasted on top, and the turn its message starts (or none) decides, as for any typed delivery."""
        watcher = self.relay.watching.get(role)
        if not (watcher and watcher.thread):
            return self.relay.send(role, text)
        if tmux('display-message', '-p', '-t', self.relay.panes[role], '#{pane_current_command}',
                check=False).stdout.strip() in SHELLS | {''}:
            raise AgentGone(role)
        try:
            program = binary('codex')
        except ValueError as error:
            self.say("Codex's queue cannot be used, so the message is pasted instead", detail=str(error)[:160])
            return self.paste(role, text)
        try:
            result = run([program, 'queue', '--thread', watcher.thread, '--message', text], check=False, timeout=30,
                         cwd=self.config['folder'])
        except OSError as error:
            self.say("Codex's queue could not be started, so the message is pasted instead", detail=str(error)[:160])
            return self.paste(role, text)
        except subprocess.TimeoutExpired:
            return 'queue'
        if result.returncode != 0:
            problem = ((result.stderr or result.stdout or '').strip().splitlines() or ['no output'])[-1]
            self.say("Codex's queue gave no clear answer; the message is not typed again", 'problem', detail=problem[:160])
        return 'queue'

    def paste(self, role, text):
        """Paste the text into the member's pane and press Enter, once, under the guard: 'paste'. Never Codex's queue, unlike the shared
        send(): this is the fallback after the queue was refused before it ran, so a second queue invocation for the
        same attempt cannot follow. The caller has checked that the pane runs its agent."""
        return self.relay.guarded(role, text)

    def deliver_to(self, role, by_hand=False):
        """Type the member's next delivery. by_hand: the person's "Paste once for me to check": pasted once, Enter
        never pressed, held for the person (decision: the-relay-does-not-type-over-a-draft)."""
        now, made = time.time(), {}

        def intent():
            delivery = self.v4.next_delivery(role, now, big=self.big(role), behind=self.behind())
            if delivery is None:
                return []
            kinds = [self.v4.state.messages[m].kind for m in delivery.messages]
            text = self.typed_text(delivery, 'brief' in kinds)
            self.attempts[delivery.id] = {'delivery': delivery.id, 'role': role, 'kind': 'brief' if 'brief' in kinds else 'mail',
                                          'messages': list(delivery.messages), 'digest': turns.digest(text), 'text': text,
                                          'via': None, 'state': 'intent', 'at': now, 'typed': None, 'session': None, 'turn': None,
                                          'prompt': None}
            self.dirty.add(delivery.id)
            made.update(delivery=delivery, text=text)
            return []
        self.apply(f'intent:{role}:{uuid.uuid4().hex}', 'intent', role, {}, intent, always=False)
        delivery = made.get('delivery')
        if delivery is None:
            return
        try:
            via = self.relay.paste_for_check(role, made['text']) if by_hand else self.transmit(role, made['text'])
        except NotTyped as why:
            # The guard wrote nothing: the transport proves it never arrived, so it waits again, first in line.
            self.apply(f'untyped:{delivery.id}', 'untyped', role, {'delivery': delivery.id}, lambda: self.unsent(delivery.id))
            if why.unsupported:
                self.unsupported[role] = tuple(sorted(delivery.messages))
            return
        except Held as held:
            # A paste may be in the box and Enter was not pressed: never typed again, never "sent", no timeout; the
            # person checks it (Paste once / I discarded the paste in the relay controls).
            self.apply(f'held:{delivery.id}', 'held', role, {'delivery': delivery.id},
                       lambda: self.touch(delivery.id, state='held', via='paste', typed=time.time()) or [])
            self.side[role] = 'delivering'
            self.relay.told_held(role, held.reason)
            return
        except AgentGone:
            # The pane was back at a shell before anything was typed: the transport proves it never arrived.
            self.apply(f'untyped:{delivery.id}', 'untyped', role, {'delivery': delivery.id}, lambda: self.unsent(delivery.id))
            self.status.update(mode='stopped', reason=role + ' is not running')
            self.say(f'The {role} pane is back at a shell, so the relay stopped instead of typing into it.', 'problem')
            return
        except subprocess.CalledProcessError:
            via = 'unknown'   # tmux failed part-way: the text may be in the pane, so it is never typed again
        if by_hand:
            self.apply(f'held:{delivery.id}', 'held', role, {'delivery': delivery.id, 'by_hand': True},
                       lambda: self.touch(delivery.id, state='held', via='paste', typed=time.time()) or [])
            self.side[role] = 'delivering'
            self.relay.typing_waits(role, 'pasted once for you to check', 'held')
            self.say(f"Pasted once into the {role}'s input for you to check. Press Enter there yourself if it is right; "
                     'the relay will not.')
            return
        self.apply(f'typed:{delivery.id}', 'typed', role, {'delivery': delivery.id, 'via': via},
                   lambda: self.touch(delivery.id, state='typed', via=via, typed=time.time()) or [])
        self.side[role] = 'delivering'
        self.relay.typing_clear(role)
        self.said_typed(role, delivery, made['text'])

    def typing_bound(self, role):
        """What a hand-held click about the member's input box is bound to: the held delivery ('held:<id>'), or the
        mail waiting for it ('mail:<ids>'); '' when neither. A click made on other work does nothing."""
        attempt = self.in_flight_attempt(role)
        if attempt and attempt['state'] == 'held':
            return f"held:{attempt['delivery']}"
        if attempt or mail.in_flight(self.v4.state, role):
            return ''
        ids = sorted(m.id for m in self.v4.state.messages.values() if m.to == role and m.state == 'queued')
        return 'mail:' + ','.join(map(str, ids)) if ids else ''

    def by_hand(self, command, data, key, now):
        """The person's two ways out by hand. paste-once: before any write, the next delivery is pasted once and held
        (never an automatic Enter). discarded: a held paste is taken as not delivered: ordinary uncertainty, never typed
        again. Each is bound to the role, the relay's pane and the work the menu showed, and used once."""
        role, bound = str(data.get('role') or ''), str(data.get('bound') or '')
        self.relay.typing_count('manual')
        if role not in self.order or not bound or bound != self.typing_bound(role):
            self.say('That click was about work that has changed since, so the relay did nothing.', 'problem')
            return
        if command == 'discarded':
            if not bound.startswith('held:'):
                return
            attempt = self.attempts[bound[5:]] if bound[5:] in self.attempts else self.in_flight_attempt(role)
            self.apply(key, 'discarded', role, dict(data), lambda: self.not_started_now(attempt, now))
            self.relay.typing_clear(role)
            self.side[role] = 'idle'
            self.say(f'The relay counts its paste to the {role} as not delivered and will not paste it again.')
            return
        if not bound.startswith('mail:') or self.status['mode'] != 'running' or self.rec['held'] \
                or self.v4.state.life in ('paused', 'stopped') or not self.free(role):
            self.say('Paste once was not done: the relay is paused, or the member is busy.', 'problem')
            return
        self.relay.event_id = key
        self.deliver_to(role, by_hand=True)

    def unsent(self, delivery):
        self.touch(delivery, state='withdrawn')
        return api.withdraw(self.v4, delivery)

    def said_typed(self, role, delivery, text):
        st = self.v4.state
        messages = [st.messages[m] for m in delivery.messages]
        if any(m.kind == 'brief' for m in messages):
            self.relay.setup_sent[role] = True
            self.say(f'Sent the {self.BRIEF} to the {role}.')
            return
        for message in messages:
            if message.sender != 'relay':
                heading = f'{message.sender.title()} → {role.title()} · {message.what or message.kind}'
                conversation(self.dir, heading, message.body)
        first = next((m for m in messages if m.sender != 'relay'), messages[0])
        who = {'relay': 'Relay', 'human': 'You'}.get(first.sender, first.sender.title())
        what = (first.what or first.kind).split(' · ')[0]
        more = f' and {len(messages) - 1} more' if len(messages) > 1 else ''
        self.say(f'{who} → {role.title()}', detail=f'{what}{more} · {len(text):,} chars', message=first.body[:300])

    # --- urgent messages ------------------------------------------------------------------------------------------------
    def offer_urgent(self):
        """Hand waiting urgent mail into a running turn that is positively the relay's (see the module notes)."""
        st = self.v4.state
        if self.rec['held'] or st.life != 'running':
            return
        for role in self.order:
            turn = self.rec['turns'].get(role)
            if role in self.rec['offers'] or not turn or turn['origin'] != 'relay' or turn.get('refused') \
                    or not api.urgent_waiting(st, role):
                continue
            watcher = self.relay.watching.get(role)
            if watcher:
                if not (watcher.api and watcher.thread and turn.get('turn_id') and watcher.active == turn['turn_id']):
                    continue   # a joined Codex whose running turn cannot be named: the message waits for the next delivery
                self.offer(role, turn, watcher)
            elif turn.get('turn_id') or turn.get('prompt_id'):
                self.offer(role, turn, None)
            # Otherwise the provider names no turn its tool hooks could prove they belong to: the message goes first in
            # the member's next delivery instead.

    def offer(self, role, turn, watcher):
        now, made = time.time(), {}

        def change():
            delivery = self.v4.next_urgent(role, now)
            if delivery is None:
                return []   # not exactly one delivery in flight with its turn started: it goes first in the next one
            self.attempts[delivery.id] = {'delivery': delivery.id, 'role': role, 'kind': 'urgent',
                                          'messages': list(delivery.messages), 'digest': turns.digest(delivery.text),
                                          'text': delivery.text, 'via': 'steer' if watcher else 'hook', 'state': 'intent',
                                          'at': now, 'typed': None, 'session': turn['session'], 'turn': turn['turn'],
                                          'prompt': None}
            self.dirty.add(delivery.id)
            self.rec['offers'][role] = {'delivery': delivery.id, 'seq': turn['seq']}
            made.update(delivery=delivery.id, text=delivery.text)
            return []
        self.apply(f'urgent:{role}:{uuid.uuid4().hex}', 'urgent', role, {}, change, always=False)
        delivery = made.get('delivery')
        if delivery is None:
            return
        if watcher:
            # Codex's own steer, for that exact turn. Unknown: it stays claimed and unread, and the protocol makes it
            # uncertain when the turn ends.
            outcome, why = watcher.steer(made['text'])

            def answered():
                if outcome == 'taken':
                    return self.taken(role, delivery)
                if outcome == 'refused':
                    return self.refused(role, delivery)
                return self.touch(delivery, state='offered') or []
            self.apply(f'steered:{delivery}', 'steered', role, {'outcome': outcome, 'why': why}, answered)
            return
        # The offer is bound to its turn: beside the text, the session, turn and prompt ids a tool hook must carry to claim
        # it, so a tool call of the next (private) turn, or a heartbeat that hands nothing over, can never claim it.
        folder = self.dir / 'urgent' / role
        folder.mkdir(parents=True, exist_ok=True)
        bound = {'session': turn['session'], 'turn_id': turn.get('turn_id', ''), 'prompt_id': turn.get('prompt_id', '')}
        for suffix, body in (('json', json.dumps(bound)), ('md', made['text'])):
            temp = folder / f'.{delivery}.{suffix}.tmp'
            temp.write_text(body)
            temp.replace(folder / f'{delivery}.{suffix}')
        self.apply(f'offered:{delivery}', 'offered', role, {},
                   lambda: self.touch(delivery, state='offered', typed=time.time()) or [])

    def taken(self, role, delivery):
        self.rec['offers'].pop(role, None)
        return self.v4.urgent_taken(delivery, time.time())

    def refused(self, role, delivery):
        """Codex does not have the text: it waits again, as an unclaimed hook offer does. Nothing more is steered into
        this turn; the mark is kept on the turn's saved record, so a restarted relay keeps to it and the next turn
        starts without it (decision: a-refused-urgent-message-is-sent-again)."""
        self.rec['turns'][role]['refused'] = True
        self.touch(delivery, state='withdrawn')
        return self.withdrawn(role, delivery)

    def unclaimed(self, role, delivery):
        """Take an offered urgent file back; True when the hook had not claimed it (the transport proves it unread)."""
        path = self.dir / 'urgent' / role / f'{delivery}.md'
        try:
            path.rename(path.with_suffix('.withdrawn'))
        except OSError:
            return False
        return True

    def urgent_read(self, role, event, key):
        """The hook claimed an urgent file and handed its text over (its read mark)."""
        number = str(event.get('file') or '').split('.', 1)[0]
        delivery = int(number) if number.isdigit() else None

        def change():
            attempt = self.attempts.get(delivery)
            if not attempt or attempt['role'] != role or attempt['kind'] != 'urgent':
                return []
            if attempt['state'] == 'offered':
                return self.taken(role, delivery)
            if attempt['state'] == 'uncertain':
                self.touch(delivery, state='late')   # read after its turn ended: it reached the agent after all
            return []
        self.apply(key, 'urgent-read', role, event, change)

    def settle_offers(self):
        """An offer whose turn is no longer open (a reopen, a crash restart): taken back unread, or left uncertain."""
        for role, offer in list(self.rec['offers'].items()):
            turn = self.rec['turns'].get(role)
            if turn and turn['seq'] == offer['seq']:
                continue
            unread = offer['delivery'] if self.unclaimed(role, offer['delivery']) else None

            def change(role=role, offer=offer, unread=unread, now=time.time()):
                out = self.withdrawn(role, unread)
                found = self.v4.state.deliveries.get(offer['delivery'])
                if unread is None and found is not None and found.state == 'attempted':
                    out += self.v4.delivery_not_started(offer['delivery'], now)
                return out
            self.apply(f'settled:{offer["delivery"]}', 'urgent-settled', role, {'unread': unread is not None}, change)
