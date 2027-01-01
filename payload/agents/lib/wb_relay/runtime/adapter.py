"""Route4: the policy the shared runtime is given for a relay saved with protocol 4, for both shapes.

It owns the relay's delivery outright: the runtime hands it every hook event and every loop step
(decision: one-relay-two-shapes). Every decision is
the protocol's (wb_relay.protocol.Relay); every input is applied once, in one journal transaction with the state it
leaves (journal.py). Pane typing, hooks, Codex watching, crash restarts, shutdown and the strip stay the runtime's."""
from __future__ import annotations

import json
from pathlib import Path
import uuid

from .. import release, selection, system
from ..shared import limit_time
from ..shared.grammar import clock
from ..shared.pair_text import FOUR_FAREWELL
from ..shared.view import RelayView
from ..protocol import comeback, controls as reference, notes as protocol_notes, topology
from ..protocol.policy import Relay as Protocol
from ..protocol.types import Effect, ProtocolError
from ..system import HOME, Late, conversation
from . import banner, box, protocol_api as api, strip
from .banner import Banners
from .delivery import Deliveries
from .inbox import Inbox
from .journal import Journal
from .record import Record
from .status import Status
from .timers import Timers

notify = Late(system, 'notify')
time = Late(system, 'time')


def member_names(config, topo):
    """{role: pane name} for the protocol: each member's name, else its label; Agent 1..n when two would be the same."""
    roles = config.get('roles') or {}
    names = {role: (roles.get(role) or {}).get('name') or (roles.get(role) or {}).get('label') or f'Agent {i}'
             for i, role in enumerate(topo.order, 1)}
    folded = [' '.join(str(name).lower().split()) for name in names.values()]
    return names if len(set(folded)) == len(folded) else {role: f'Agent {i}' for i, role in enumerate(topo.order, 1)}


# A protocol delivery's state, as its attempt records it: typed and offered attempts stay as the runtime saw them.
FOLLOW = {'started': 'started', 'answered': 'answered', 'received': 'answered', 'uncertain': 'uncertain',
          'interrupted': 'interrupted'}


def effect_dict(effect):
    return {'what': effect.what, 'role': effect.role, 'detail': effect.detail, 'item': effect.item, 'tone': effect.tone}


class Route4(Inbox, Deliveries, Timers, Status, Record, Banners, RelayView):
    """A version 4 relay of either shape for the shared runtime (see the module notes)."""
    BRIEF = 'relay brief'
    OTHERS_RUN = 'the other agents keep running'
    FAREWELL = FOUR_FAREWELL
    REVIVED = ('Back after the workspace closed: every agent is on its conversation again, and the relay is paused', '',
               'right-click → Pairing agents → Relay controls → Resume when you are ready')
    OWN_CONTROLS = frozenset({'pause', 'resume', 'stop', 'answer'})

    def __init__(self, relay):
        super().__init__(relay)
        self.shape = self.config.get('shape') or 'pair'
        self.topo = topology.get(self.shape)
        self.order = self.topo.order
        # The folder the briefs name: pinned in the config when the relay started (selection), else the default one.
        # Its own frozen copy when its start made one (selection.freeze; relays-keep-their-release).
        self.reference = Path(self.config.get('reference') or self.config.get('controls')
                              or selection.v4_controls(self.shape))
        self.journal = Journal(self.dir, api.CODEC)
        self.fresh = self.journal.last() is None
        self.reload()
        self.controls_problem = self.write_controls()
        self.sealed_problem = self.write_sealed()
        self.reconciled = False
        self.next_tick, self.watched = 0.0, 0.0
        self.busy_seen, self.esc, self.idle_since, self.frozen, self.up = {}, {}, {}, {}, set()
        self.busy_since, self.busy_said = {}, set()   # a brief waiting behind a busy pane (Deliveries.brief_waits)
        self.steady = None   # since when it has run without a break, for the sender's hint (Deliveries.mark_steady)
        # How a question reaches him (banner.py, box.py); clicked: the boxes a banner's clicks opened.
        self.banner, self.clicked = banner.Sender(self.dir / 'relay.log'), []
        self.opener = box.Opener()
        self.unsupported = {}   # role: the waiting mail the guard cannot check on its client (Deliveries.box_ready)

    # --- the journal -------------------------------------------------------------------------------------------------
    def reload(self):
        """The protocol relay, the runtime record and the attempts as the last transaction left them."""
        saved = self.journal.last()
        rules = self.config.get('v4_rules') or 1   # none named: the rules of a relay started before revision 2
        if saved:
            state, self.rec, self.attempts = saved
            self.v4 = api.restore(state, str(self.reference))
            if self.v4.state.rules != rules:
                # Config and journal must agree on the rules, or neither is trusted: refused before anything is written.
                raise ProtocolError(f'relay {self.dir.name}: its config names revision {rules} of the rules and its '
                                    f'journal revision {self.v4.state.rules}; nothing was changed')
        else:
            self.v4 = Protocol(self.shape, member_names(self.config, self.topo), folder=str(self.reference), rules=rules)
            self.rec = {'turns': {}, 'closed': {}, 'seq': {}, 'compact': {}, 'failures': {}, 'offers': {},
                        'restored': 0.0, 'held': '', 'noted': 0}
            self.attempts = {}
        self.attempts = {int(key): value for key, value in self.attempts.items()}
        self.v4.lead_agent = str(((self.config.get('roles') or {}).get(self.v4.topo.top) or {}).get('agent') or '')
        self.v4.clock, self.v4.when = clock, limit_time.when
        self.last_state = self.encoded()
        self.dirty = set()

    def encoded(self):
        return json.dumps(api.dump_state(self.v4.state), sort_keys=True, ensure_ascii=False)

    def apply(self, key, kind, role, payload, change, always=True):
        """change() as one journalled input: it may call the protocol and change the runtime record; its effects are
        saved with the state it leaves, then shown. Returns (effect dicts, whether it was applied now). An input
        already applied returns its committed outcome and changes nothing; one that raises leaves everything as the
        last commit had it. always=False: an input that changed nothing leaves no row."""
        found = self.journal.outcome(key)
        if found is not None:
            return found, False
        try:
            outcome = [effect_dict(effect) for effect in change() or ()]
            self.follow()
            state = self.encoded()
            if always or outcome or self.dirty or state != self.last_state:
                attempts = [self.attempts[d] for d in sorted(self.dirty) if d in self.attempts]
                self.journal.commit(key, kind, role, time.time(), payload, outcome, state, self.rec, attempts)
            self.last_state, self.dirty = state, set()
        except BaseException:
            self.reload()
            raise
        # Revision 10 writes every journalled note through Record, including ordinary notes and the final summary.
        shown = [e for e in outcome if e['what'] != 'note'] if self.v4.state.rules >= 10 else outcome
        strip.show(self.relay, shown, banner=self.question_covered())
        self.sync()
        self.mark_steady()
        self.publish_questions()
        return outcome, True

    def event_key(self):
        key, self.relay.event_id = self.relay.event_id, None
        return key or 'local:' + uuid.uuid4().hex

    def touch(self, delivery, **fields):
        self.attempts[delivery].update(fields)
        self.dirty.add(delivery)

    def follow(self):
        """Each attempt's state as the protocol's delivery has it now (a delivery the protocol dropped was withdrawn)."""
        deliveries = self.v4.state.deliveries
        for delivery, attempt in self.attempts.items():
            if attempt['state'] in ('withdrawn', 'late', 'combined'):   # combined: an observation kept as such
                continue
            found = deliveries.get(delivery)
            state = 'withdrawn' if found is None else FOLLOW.get(found.state, attempt['state'])
            if state != attempt['state']:
                self.touch(delivery, state=state)

    def sync(self):
        """The runtime's mode follows the protocol's life: stopped when the relay ended, paused while it is paused. While
        the protocol has paused typing to a member whose brief started no turn after its repeat, the border says
        Unreachable (paused, delivery failed) until that member answers READY or the human resumes; the other members'
        mail moves meanwhile."""
        st, status = self.v4.state, self.status
        if st.brief_paused and status['mode'] == 'running':
            status.update(mode='paused', reason='delivery failed')
        elif not st.brief_paused and status['mode'] == 'paused' and status.get('reason') == 'delivery failed':
            status.update(mode='running', reason='')
        if st.life == 'stopped' and status['mode'] != 'stopped':
            reason = st.end_reason or 'done'
            status.update(mode='stopped', reason={'done': 'done', 'partial': 'done', 'stuck': 'needs you'}.get(reason, reason),
                          waits={})
            if reason in ('done', 'partial'):
                self.say(f'✓ Finished: the {self.topo.top} ended the relay with PAIR-DONE.'
                         + (' Some work stayed open.' if reason == 'partial' else ''), 'done')
                notify('Agent relay — finished', self.config.get('folder', '').replace(str(HOME), '~'))
            elif reason == 'stuck':
                self.say('The relay stopped: it needs you', 'problem', detail='what was open is in Notes for you')
                notify('Agent relay — stopped, it needs you', 'Nobody could move the open work. It is in Notes for you.')
            # A blocking question never answered (kind 'question') reaches notes.md under revision 4 only, through
            # record.py, which writes each line once even across a crash (decision: rules-revision-4).
            for _, role, kind, text in st.notes[self.rec.get('noted', 0):]:
                if st.rules < 10 and kind in ('summary', 'left open'):
                    self.note(role, [text])
            self.rec['noted'] = len(st.notes)
        elif st.life == 'paused' and status['mode'] == 'running':
            status.update(mode='paused', reason='out of usage' if (st.pause or {}).get('outage') else 'by you')

    # --- what the runtime asks of a policy ----------------------------------------------------------------------------
    def begun(self):
        return self.v4.state.life != 'setup'

    def may_power_off(self):
        return self.v4.power_off_allowed()

    def owes(self, role, purpose):
        return self.v4.state.life == 'running' and bool(self.v4.status()['holds'].get(role))

    def drafts(self, state='open'):
        return self.v4.drafts(state)

    # --- starting ------------------------------------------------------------------------------------------------------
    def begin(self):
        """A new relay: each member's brief (the full brief typed to a joined member, the short one to a member whose
        full brief is its system prompt) and the task, which goes to the top once every member said READY."""
        task = self.config.get('task')
        task = task.strip() if isinstance(task, str) else ''
        # Every member's first message is the one its start wrote (config['setup']), to a member the relay started as
        # much as to one that joined; rendered the same way (selection) when a config lacks it.
        written, pinned = self.config.get('setup') or {}, {**self.config, 'controls': str(self.reference)}
        briefs = {role: written.get(role) or selection.v4_setup_text(pinned, role) for role in self.order}
        self.apply('setup', 'setup', None, {'task': task}, lambda: self.v4.setup(briefs, task, time.time()))

    def write_controls(self):
        """The reference files where the briefs name them, for the rules that run: only missing files are written (a
        file that differs may be the owner's). Returns what is still missing, or ''."""
        problem = ''
        # Its lead's own variant only into the relay's own copy, never into the folder every relay shares.
        lead = selection.top_agent(self.config, self.topo) if self.config.get('reference') else ''
        try:
            for name, text in reference.files(self.topo, lead).items():
                path = self.reference / name
                if not path.exists():
                    path.parent.mkdir(parents=True, exist_ok=True)
                    path.write_text(text)
        except OSError as error:
            problem = f' ({error})'
        missing = [role for role in self.order if not (self.reference / role / '2-your-words.md').is_file()]
        return f"{self.reference}: missing for the {', '.join(missing)}{problem}" if missing else ''

    def write_sealed(self):
        """<relay>/controls/: this session's own copy of the reference files, each file read-only (0444), for a
        sandboxed member to mount instead of the owner's memory. The start writes it before any member starts
        (selection.project_controls); here it is made sure of, the same way. Returns a problem, or ''."""
        try:
            selection.project_controls(self.dir, self.shape)
        except (OSError, ValueError) as error:
            return f"{self.dir / 'controls'}: {error}"
        return ''

    # --- launching: the system prompt of a member the relay starts or restarts -----------------------------------
    @staticmethod
    def launch_brief(config, role):
        return selection.v4_brief(config, role)

    # --- the runtime's words ---------------------------------------------------------------------------------------------
    def title_line(self):
        roles = self.config.get('roles') or {}
        label = release.label(self.config)   # the release it runs on (relays-keep-their-release)
        return f'Relay of {self.topo.count_word} · ' + (f'{label} · ' if label else '') + ' · '.join(
            f"{role} {(roles.get(role) or {}).get('label', '')}" for role in self.order)

    def introduce(self):
        self.say('Right-click → Pairing agents → Relay controls',
                 detail='to pause, resume, answer a question, move this strip or read the conversation')
        for problem in (self.controls_problem, self.sealed_problem):
            if problem:
                self.say("The agents' reference files are missing", 'problem', detail=problem)
        if not self.relay.revived and not self.begun():
            task = (self.config.get('task') or '').strip() if isinstance(self.config.get('task'), str) else ''
            self.say(f'{self.topo.count_word.title()} agents joined; their conversations carry over. Each gets the relay brief; '
                     f'once all say READY, ' + (f'the task goes to the {self.topo.top}.' if task else
                                                f'the {self.topo.top} hears that the relay is ready (no task was given).'))

    def farewell_why(self, role, reason):
        top = self.topo.top
        if reason == 'done':
            return 'you ended it with PAIR-DONE' if role == top else f'the {top} ended it with PAIR-DONE'
        return {'by you': 'the human stopped it', 'needs you': 'nobody could go on, so it stopped for the human'}.get(
            reason, f'the relay stopped ({reason})' if reason else 'the relay stopped')

    def agent(self, role):
        """The member's agent program: 'claude', 'codex' or 'opencode'."""
        return ((self.config.get('roles') or {}).get(role) or {}).get('agent') or ''

    def big(self, role):
        """Whether this member runs a large model (the short relay line): the model its hooks reported, else the one it
        was started with. Unknown counts as small."""
        model = (self.status.get('models') or {}).get(role) or ((self.config.get('roles') or {}).get(role) or {}).get('model')
        return protocol_notes.is_big(model)

    # --- the controls ----------------------------------------------------------------------------------------------------
    def control(self, command, data):
        key, now = self.event_key(), time.time()
        if command == 'pause':
            reason = str(data.get('reason') or '').strip() or 'paused from the relay controls'
            if self.v4.state.life == 'running':
                self.apply(key, 'pause', None, dict(data), lambda: self.v4.pause(reason, now, self.busy()))
            elif self.status['mode'] != 'stopped':
                self.apply(key, 'pause', None, dict(data), lambda: self.hold(reason))
                self.status.update(mode='paused', reason='by you')
                self.say('Paused. Nothing is typed until you resume; you can talk to any agent.', 'paused')
        elif command == 'resume':
            if self.status['mode'] in ('paused', 'waiting') or self.rec['held'] or self.v4.state.life == 'paused':
                self.relay.event_id = key
                self.relay.resume()
            elif self.v4.status()['retry']:
                # Try again in a running relay (or before it runs): only the members it names; no hold lifts and no
                # unpause is announced (decision: relay-comes-back-v4-0-9).
                self.apply(key, 'retry', None, dict(data), lambda: self.v4.retry(now, self.mid_human()))
        elif command == 'stop':
            self.apply(key, 'stop', None, dict(data), lambda: self.v4.finish(now))
            self.status.update(mode='stopped', reason='by you')
            self.say('Relay stopped. Every agent keeps running as a normal chat.')
        elif command in ('paste-once', 'discarded'):
            self.by_hand(command, data, key, now)
        elif command == 'answer' and str(data.get('text') or '').strip():
            text, question = str(data['text']).strip(), data.get('question')
            if question is not None and type(question) is not int:
                self.say(f'Your answer was not sent: the agents asked no question #{question}.', 'problem')
                return
            expect = 'open' if data.get('expect') == 'open' else None
            outcome, applied = self.apply(key, 'answer', None, dict(data),
                                          lambda: self.v4.answer(text, now, question, expect=expect))
            to = next((effect['role'] for effect in outcome if effect['what'] == 'answer'), None)
            if applied and to:
                conversation(self.dir, f'You → {to.title()} · answer', text)
            elif applied and expect:   # refused as it applied: the words are kept where the person reads them
                conversation(self.dir, f'You · answer to Q{question}, not sent', text)

    def hold(self, reason):
        self.rec['held'] = reason
        return []

    def resumed(self):
        """Resume: what the reopen or the human's pause held goes out again, a member whose brief was paused gets it
        once more (the human has looked at its pane), and every failure waiting is recovered (protocol comeback). The
        strip says what it queued; True, so the runtime's bare "Resumed." never shows for a version 4 relay."""
        st = self.v4.state
        if not self.rec['held'] and st.life != 'paused' and not st.brief_paused and not self.v4.status()['retry']:
            return False
        now, mid = time.time(), self.mid_human()

        def change():
            held, self.rec['held'] = self.rec['held'], ''
            reopened = self.rec.pop('reopened', False)   # in the one transaction with the check-ins it queues
            out, briefed = [], sorted(self.v4.state.brief_paused)
            for role in briefed:
                out += api.brief_again(self.v4, role, now, human=True)
            if self.v4.state.life == 'paused':
                out += self.v4.resume(now, mid)
                if reopened:
                    out += comeback.reopened(self.v4, now, {role: role in self.rec['turns'] for role in self.order})
                return out
            if held:
                out += self.v4.held_lifted(now)   # the reopen's hold: a real unpause, so the clocks start again
            found = self.v4.retry(now, mid)
            if found:
                return out + [Effect('resumed', None, found[0].detail)]
            return out + [Effect('resumed', None, 'brief queued again for the ' + ', '.join(briefed) if briefed
                                 else 'no messages queued')]
        self.apply(self.event_key(), 'resume', None, {}, change)
        st = self.v4.state
        if st.shutdown is not None and st.life != 'stopped' and not any(i.state == 'open' for i in st.items.values()):
            # No open item: no ladder and no idle reminder will end this relay, and the PC waits for it.
            self.say('The relay holds the PC shutdown up', 'shutdown',
                     detail='nothing is open, so nothing ends it by itself: Try again once its members are free, or End it')
        return True

    def mid_human(self):
        """The members in the human's own turn now: their recovery waits for its end."""
        return {role for role, turn in self.rec['turns'].items() if turn.get('origin') == 'you'}

    # --- a crash restart (the runtime's) ----------------------------------------------------------------------------
    def restarted(self, role, was_working):
        """The runtime restarted a crashed agent on its conversation: a delivery it may not have seen is uncertain, and
        an agent that held work is asked to carry on once it is back."""
        now = time.time()

        def change():
            out, turn = [], self.rec['turns'].pop(role, None)
            attempt = self.in_flight_attempt(role)
            if attempt:
                out += self.not_started_now(attempt, now)
            delivery = turn['delivery'] if turn else None
            if turn or self.owes(role, 'restart'):
                out += self.v4.turn_failed(role, now, 'its session ended unexpectedly', delivery=delivery,
                                           retry_at=now + RESTART_WAIT)
                if delivery in self.attempts:
                    self.touch(delivery, state='interrupted')
            return out
        self.apply('local:' + uuid.uuid4().hex, 'restarted', role, {'was_working': was_working}, change)


RESTART_WAIT = 30   # seconds after a crash restart before an agent that held work is asked to carry on
