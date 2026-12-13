"""What a legacy routing policy sees of the runtime (RelayView), and the interface every policy gives the runtime: one
runtime, one policy per shape and version."""
from __future__ import annotations


# --- routing policies ----------------------------------------------------------
# One runtime (Relay) and one policy per shape. The runtime delivers, watches, times, restarts,
# draws and shuts down; the policy decides what a member's reply means and where it goes. A policy is a class built
# with the runtime, Policy(relay), reaching the runtime's state through RelayView. What the runtime calls on it:
#
#   status_defaults()             The policy's own status.json keys and their starting values, including each member's
#                                 '<role>_ready' (the border says Ready once all are true). begin(): a fresh relay starts.
#   turn_ended(role, origin, text, answering)
#                                 A member's turn ended with text. origin: 'relay' (the relay's message, or its own work
#                                 for the relay), 'you' (the human's), 'auto' (its own notice, owing nothing) or None (no
#                                 turn start seen). answering: the queue item whose delivery started the turn (None when
#                                 unknown). The policy queues deliveries (self.queue[role].append(item)), changes its
#                                 state in self.status, and says what happened (self.say). Called only once the member is
#                                 ready, the turn is the relay's to judge and the relay is not stopped.
#   became_ready(role, text)      The member's first ready reply (after the brief): True when the turn is spent on it.
#   compose(role, item)           The text pasted for a queued item (header and body); delivered(role, item, again, text)
#                                 after it went: the state change and its strip line ('setup' and 'nudge' items are the
#                                 runtime's own).
#   owes(role, purpose)           Whether the member owes work now. purpose: 'checkin' (a quiet spell gets a check-in),
#                                 'restart' (a restart after a crash tells it to carry on), 'relay-turn' (a failed turn
#                                 whose start went unseen was the relay's), 'retry' (its failed turns are tried again
#                                 whoever started them). The answers differ slightly by purpose in a pair, kept as they were.
#   automatic_origin(role)        The origin of a turn its own tool started ('relay' when it owes the relay work).
#   checkin_text(role, wait, now, ago), quiet_nudge(quiet) -> (role, text), relay_note(kind, role),
#   reminders_for(role), stalled(role, kind), cleared(role, what, again) -> handled, after_you_check(now),
#   farewell_why(role, reason), slow_starters(), held_count(), begun(), resumed() -> said, folded(role),
#   control(command, data), urgent_read(role), early_timers(), late_timers(), title_line(), introduce().
#   Added with the four-agent route (integration): turn_started(role, item) (the turn a delivery started has
#   begun), human_typed(role, text) (the human wrote to a member), undelivered(role, item) -> handled (a message that
#   started no turn), written(status) -> the status.json the menu, hooks and Workspace read, quiet_nudge may return None
#   (nobody is to be asked), may_power_off() (whether this end may switch the PC off), OWN_CONTROLS (controls the policy
#   runs itself, pause/resume/stop/answer for four agents), and the words BRIEF, OTHERS_RUN, FAREWELL, REVIVED.
#   NUMBERED_QUESTIONS: whether its questions to the human have numbers an answer can name (version 3 only).
#   Without a relay (CLI, menu): partner(role), member_state(role, status), status_notes(status), control_rows(status),
#   launch_brief(config, role) (the system prompt of a member the relay starts or restarts; None: the pair brief).
#   A delivery strategy (OWNS_DELIVERY true: protocol 4, wb_relay.runtime.adapter.Route4) is chosen once when the relay
#   starts and owns its delivery outright. The runtime gives it each hook event first, handle(event) -> taken (False
#   leaves an agent that exited or quit, and the start of one it restarted, to the runtime), each loop step,
#   step(events, done), which runs only the strategy's timers and calls the shared parts itself, and each crash restart,
#   restarted(role, was_working). The legacy prompt matching, retries, requeues, check-ins and quiet nudge never run for
#   it. Every other policy keeps OWNS_DELIVERY false and is driven exactly as before.
#
# The pair's policy keeps every rule the pair had (ball, rounds, held and urgent messages, PAIR-SEND/NOW/WAIT/ASK/STUCK,
# a leading WAIT rejected, a final quoted '> PAIR-DONE' accepted). The four-agent policy (FourRoute, below) is the
# journal's decision core (FourPolicy) behind the same interface: its own words (HANDOFF, CONSULT, BLOCKED, PAUSE), turn
# ownership by the message a reply answers, and one SQLite transaction per event (Codex's review, 2026-12-09).


class RelayView:
    """What a policy sees of the runtime: its state read through on every use (the runtime or a test may replace a
    whole table), and the runtime's own actions."""
    NUMBERED_QUESTIONS = False  # A pair's and a version 2 four's only asker is the orchestrator, with no numbers.
    OWNS_DELIVERY = False  # A legacy policy: the runtime's own delivery, retries and timers serve it.

    def __init__(self, relay):
        self.relay = relay

    dir = property(lambda self: self.relay.dir)
    config = property(lambda self: self.relay.config)
    members = property(lambda self: self.relay.members)
    lead = property(lambda self: self.relay.lead)
    status = property(lambda self: self.relay.status)
    queue = property(lambda self: self.relay.queue)
    side = property(lambda self: self.relay.side)
    origin = property(lambda self: self.relay.origin)
    pending = property(lambda self: self.relay.pending)
    attached = property(lambda self: self.relay.attached)
    watching = property(lambda self: self.relay.watching)
    background = property(lambda self: self.relay.background)
    after_you = property(lambda self: self.relay.after_you)
    heard_human = property(lambda self: self.relay.heard_human)
    mixed = property(lambda self: self.relay.mixed)
    rebriefed = property(lambda self: self.relay.rebriefed)
    say = property(lambda self: self.relay.say)
    wait = property(lambda self: self.relay.wait)
    footnote = property(lambda self: self.relay.footnote)
    note = property(lambda self: self.relay.note)
    park = property(lambda self: self.relay.park)
    beat = property(lambda self: self.relay.beat)
    pair_jobs = property(lambda self: self.relay.pair_jobs)

    def taken_over(self, role):
        """The human wrote to a member whose relay turn had stopped on an error, which cancels its retry; a policy
        that can tell what that leaves uncertain says so (audit finding 1). Nothing by default."""
