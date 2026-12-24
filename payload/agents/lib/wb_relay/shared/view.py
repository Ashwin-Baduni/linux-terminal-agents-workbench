"""What a routing policy sees of the runtime (RelayView), and the interface the runtime calls on it."""
from __future__ import annotations


# --- routing policies ----------------------------------------------------------
# One runtime (Relay) and one policy, version 4's (wb_relay.runtime.adapter.Route4), for every shape. The runtime
# watches, restarts, draws and shuts down; the policy owns delivery: it decides setup, attempts, receipt, restarts,
# urgent handover, timeouts and what a member's reply means and where it goes. It is built with the runtime,
# Policy(relay), and reaches the runtime's state through RelayView. What the runtime calls on it:
#
#   handle(event) -> taken        Each hook event, first. False leaves an agent that exited or quit, and the start of
#                                 one the relay restarted, to the runtime.
#   step(events, done)            Each loop step: the policy's timers, calling the runtime's shared parts itself.
#   restarted(role, was_working)  After the runtime restarted a member that crashed.
#   status_defaults(), begin()    A fresh relay: the policy's own status.json keys, and its start.
#   written(status)               The status.json the menu, hooks and Workspace read.
#   resumed(), held_count(), begun(), control(command, data), title_line(), introduce(), may_power_off(), and the
#   words OTHERS_RUN, FAREWELL and REVIVED.
#   Without a relay (CLI, menu): partner(role), member_state(role, status), status_notes(status), control_rows(status),
#   human_line(role, text, status), launch_brief(config, role) (the system prompt of a member the relay starts or
#   restarts).


class RelayView:
    """What a policy sees of the runtime: its state read through on every use (the runtime or a test may replace a
    whole table), and the runtime's own actions."""

    def __init__(self, relay):
        self.relay = relay

    dir = property(lambda self: self.relay.dir)
    config = property(lambda self: self.relay.config)
    lead = property(lambda self: self.relay.lead)
    status = property(lambda self: self.relay.status)
    queue = property(lambda self: self.relay.queue)
    side = property(lambda self: self.relay.side)
    heard_human = property(lambda self: self.relay.heard_human)
    say = property(lambda self: self.relay.say)
    note = property(lambda self: self.relay.note)

    def taken_over(self, role):
        """The human wrote to a member whose relay turn had stopped on an error, which cancels its retry; a policy
        that can tell what that leaves uncertain says so (audit finding 1). Nothing by default."""
