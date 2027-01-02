"""The version 4 relay's loop step and its own timers (Timers, part of Route4).

A version 4 relay runs only these: the protocol's clock (its waits, retries, check-ins and ladder), deliveries that
started no turn, urgent offers whose turn is over, and the stall watch (a turn that ended unseen, a screen frozen for
STUCK_SECONDS). The step also runs what the
runtime shares with every relay: the controls, the Codex watchers, the hook events, crash restarts, the note about
another agent in a pane, the shutdown, the pane checks and the saved status."""
from __future__ import annotations

import uuid

from .. import shutdown as pc_shutdown, system
from ..shared.grammar import error_name, minutes, tool_running
from ..shared.settings import ENDED_SECONDS, STUCK_SECONDS
from ..system import Late
from ..protocol import mail
from . import protocol_api as api

screen_busy = Late(system, 'screen_busy')
screen_error = Late(system, 'screen_error')
screen_print = Late(system, 'screen_print')
time = Late(system, 'time')
tmux = Late(system, 'tmux')
shutdown_plan = Late(pc_shutdown, 'shutdown_plan')

TICK_EVERY = 5   # seconds between the protocol's clock ticks (its own timers run in minutes)
LAUNCH_WAIT = 30   # seconds a launched member may take to report its start before the relay types its brief anyway
NOT_STARTED = {'paste': 45, 'queue': 90}   # seconds of still screen after typing before a delivery started no turn


class Timers:
    def step(self, events, done):
        relay = self.relay
        self.reopen_check()
        relay.control()
        for watcher in relay.watchers:
            watcher.poll()
        self.read_shutdown()
        relay.take_events(events, done)
        relay.restarts()
        self.not_started()
        self.settle_offers()
        self.watch()
        self.tick()
        relay.foreign_check()
        self.shared_notes()
        self.starting()
        self.deliver()
        self.offer_urgent()
        relay.pause_reminder()
        relay.sync_shutdown()
        relay.panes_alive()
        self.publish_questions()   # at the start, after a restart, and whenever the questions changed (record.py)
        relay.save()
        self.banner_tick()   # after the status is saved: a click is answered from what the file says (banner.py)

    def busy(self):
        """Who the protocol must not ask or wake now: a turn runs, a delivery is on its way, its agent restarts, or the
        human talked to it within ENDED_SECONDS."""
        now = time.monotonic()
        return {role: (role in self.rec['turns'] or self.in_flight_attempt(role) is not None
                       or self.side.get(role) in ('starting', 'gone')
                       or now - self.heard_human.get(role, -1e9) < ENDED_SECONDS) for role in self.order}

    def starting(self):
        """A member the relay has not typed to since it started: a joined one is up at once (its screen says whether it
        is free), a launched one once its session started, or after LAUNCH_WAIT. A member the runtime restarts waits for
        its own restart to finish."""
        for role in self.order:
            if self.side.get(role) != 'starting' or role in self.relay.restarting:
                continue
            if self.relay.attached.get(role) or role in self.up or time.monotonic() - self.relay.started > LAUNCH_WAIT:
                self.side[role] = 'idle'

    def read_shutdown(self):
        """The PC-wide shutdown and when this period began, read before the step's events and tick and given to the
        protocol, so a PAIR-STUCK and the tick of this step judge by the same switch (decision: question-under-shutdown)."""
        plan = shutdown_plan()
        on, since = bool(plan.get('on')), plan.get('since')
        if ((since or 0.0) if on else None) == self.v4.state.shutdown:
            return
        self.apply(f'shutdown:{uuid.uuid4().hex}', 'shutdown', None, {'on': on, 'since': since},
                   lambda: self.v4.shutdown_switch(on, since, time.time()), always=False)

    def tick(self):
        now = time.time()
        if now < self.next_tick or self.status['mode'] == 'stopped' or self.rec['held']:
            return
        self.next_tick = now + TICK_EVERY
        jobs = bool(self.v4.state.out) and self.own_jobs()
        self.apply(f'tick:{uuid.uuid4().hex}', 'tick', None, {}, lambda: self.v4.tick(now, self.busy(), jobs=jobs),
                   always=False)

    def own_jobs(self):
        """Whether a job started through agent-budget from a member's pane is still working: such work moves."""
        mine = set(self.relay.panes.values())
        return any(job.get('pane') in mine for job in self.relay.working_jobs())

    def outage_pause(self):
        """Whether the relay stands paused for used-up usage, so that the PC need not stay on for it. Not after a
        reopen (the person is there), and not while a turn of a member runs."""
        st = self.v4.state
        return (st.life == 'paused' and bool((st.pause or {}).get('outage')) and not self.rec['held']
                and not self.rec['turns'])

    # --- deliveries that started no turn --------------------------------------------------------------------------------
    def not_started_now(self, attempt, now):
        """The attempt may not have arrived: it is uncertain, never typed again. A brief, the relay's own, is queued
        again as often as the protocol allows; after that it gives the brief-paused effect, typing to that member stops
        (the protocol keeps the count and the pause in its state) and the runtime pauses until the human resumes."""
        delivery = attempt['delivery']
        self.touch(delivery, state='uncertain')
        found = self.v4.state.deliveries.get(delivery)
        if not found or found.state != 'attempted':
            return []
        out = self.v4.delivery_not_started(delivery, now)
        if attempt['kind'] == 'brief':
            out += api.brief_again(self.v4, attempt['role'], now)
        return out

    def not_started(self):
        now = time.time()
        for delivery, attempt in sorted(self.attempts.items()):
            if attempt['state'] != 'typed' or attempt['kind'] == 'urgent':
                continue
            role = attempt['role']
            if role in self.rec['turns'] or screen_busy(self.relay.panes[role]):
                self.busy_seen[delivery] = now   # a turn runs: the message may still wait behind it
                continue
            quiet = now - max(attempt['typed'] or attempt['at'], self.busy_seen.get(delivery, 0))
            if quiet >= NOT_STARTED.get(attempt['via'], NOT_STARTED['paste']):
                self.apply(f'not-started:{delivery}', 'not-started', role, {'delivery': delivery},
                           lambda attempt=attempt: self.not_started_now(attempt, now))
                self.side[role] = 'idle'

    # --- after a reopen ------------------------------------------------------------------------------------------------
    def reopen_check(self):
        """Once, before anything else, for a relay whose journal existed: an attempt whose typing was never confirmed
        may have arrived (uncertain). Reopened by the Workspace (its agents restarted), every open turn ended with
        the window, urgent offers are settled, and nothing is typed until the human resumes."""
        if self.reconciled:
            return
        self.reconciled = True
        if self.fresh:
            return
        revived, now = bool(self.relay.revived), time.time()

        def change():
            out = []
            for _, attempt in sorted(self.attempts.items()):
                if attempt['state'] == 'intent' or (revived and attempt['state'] == 'typed'):
                    out += self.not_started_now(attempt, now)
            # A question's running time stops at its last checkpoint: the time the relay was down never counts.
            out += self.v4.reopened(now, revived)
            if revived:
                for role in list(self.rec['turns']):
                    out += self.close_unseen(role, 'the workspace closed')
                self.rec.update(restored=now, held='the workspace was reopened')
                if self.v4.state.life in ('running', 'paused'):
                    self.rec['reopened'] = True   # its Resume checks in at once; a Pause before it writes over 'held'
                if self.v4.state.life == 'running':
                    out += self.v4.pause('the workspace was reopened', now, {})
            return out
        self.apply(f'reopened:{uuid.uuid4().hex}', 'reopened', None, {'revived': revived}, change, always=False)

    # --- notes the shared runtime queued ----------------------------------------------------------------------------------
    def shared_notes(self):
        """A note the shared runtime queued for a member (another agent found in a pane: the orchestrator hears it) goes
        out through the protocol as the relay's notice."""
        for role in self.order:
            waiting = list(self.queue[role])
            if not waiting:
                continue
            del self.queue[role][:]

            def change(role=role, waiting=waiting, now=time.time()):
                for item in waiting:
                    mail.queue(self.v4.state, role, 'relay', 'notice', str(item.get('text') or ''), now, what='note')
                return []
            self.apply(f'note:{uuid.uuid4().hex}', 'note', role, {'notes': [i.get('text') for i in waiting]}, change)

    # --- stalls -------------------------------------------------------------------------------------------------------------
    def watch(self):
        """A turn that ended without its end being seen (Claude reports no Stop after Esc), after ENDED_SECONDS of still
        screen, is closed: what started it is interrupted and the protocol's ladder takes over, so an agent that holds
        nothing hears nothing. A busy screen unchanged for STUCK_SECONDS is stopped with Esc first."""
        now = time.monotonic()
        if now - self.watched < min(20, ENDED_SECONDS / 4, STUCK_SECONDS / 4):
            return
        self.watched = now
        for role in [role for role in self.order if role in self.rec['turns']]:
            pane, turn = self.relay.panes[role], self.rec['turns'][role]['seq']
            pressed, when = self.esc.get(role, (None, 0))
            if pressed == turn:   # a mark left by a turn that ended another way says nothing about this one
                if not screen_busy(pane) or now - when > 15:
                    del self.esc[role]
                    self.ended_unseen(role, 'stopped by the relay after its screen froze')
                continue
            if screen_busy(pane):
                self.idle_since.pop(role, None)
                screen = screen_print(pane)
                seen, since = self.frozen.get(role, (None, now))
                if screen != seen:
                    self.frozen[role] = (screen, now)
                elif now - since >= STUCK_SECONDS and self.relay.quiet_for(role) >= STUCK_SECONDS:
                    self.frozen.pop(role, None)
                    self.say(f'The {role} has shown no change for {minutes(STUCK_SECONDS)}; stopping that step.')
                    tmux('send-keys', '-t', pane, 'Escape', check=False)
                    self.esc[role] = (turn, now)
                continue
            self.frozen.pop(role, None)
            since = self.idle_since.setdefault(role, now)
            quiet = self.relay.quiet_for(role)
            if now - since >= ENDED_SECONDS and quiet >= ENDED_SECONDS:
                transcript = self.rec['turns'][role].get('transcript')
                if transcript and quiet < STUCK_SECONDS and tool_running(transcript):
                    continue   # Claude is inside a long tool call: the turn has not ended
                self.idle_since.pop(role, None)
                error = screen_error(pane) if (self.config['roles'].get(role) or {}).get('agent') == 'codex' else ''
                if error:
                    self.stopped_on_error(role, {'hook_event_name': 'StopFailure', 'error': error_name(error),
                                                 'error_details': error, 'role': role,
                                                 'session_id': self.rec['turns'][role]['session']},
                                          f'screen-error:{role}:{uuid.uuid4().hex}')
                else:
                    self.ended_unseen(role, 'its turn ended without a reply')

    def ended_unseen(self, role, why):
        self.apply(f'unseen:{role}:{uuid.uuid4().hex}', 'unseen', role, {'why': why}, lambda: self.close_unseen(role, why))
        self.side[role] = 'idle'
        self.say(f"The {role}'s turn ended without a reply", 'quiet', detail=why)
