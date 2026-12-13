"""The protocol as the version 4 runtime calls it: state_io and Relay.restore, and three moves the runtime asks of the
protocol, which owns every change to its state (Relay.interrupted, Relay.withdrawn, Relay.brief_again). The briefs
come from wb_relay.selection, which a start uses too.

  interrupt   a turn that started with a delivery ended without its end being seen (Esc on Claude, which reports no
              Stop; the relay's own Esc after a frozen screen; a new Codex turn): the delivery is interrupted, never
              settled, and urgent mail typed into it unread is uncertain;
  withdraw    a delivery the transport proves never reached the agent (an urgent file taken back unread, a pane found
              at a shell before typing): its messages wait again, first in line as before;
  brief_again a brief that may not have arrived is queued once more: it is the relay's own setup, never work."""
from ..protocol import state_io
from ..protocol.policy import Relay

CODEC = f'protocol.state_io/{state_io.FORMAT}'


def dump_state(state):
    return state_io.dump(state)


def restore(data, folder):
    """The protocol relay over saved state (ProtocolError for a format or protocol this program does not run)."""
    return Relay.restore(data, folder)


def interrupt(relay, delivery_id, now, why):
    return relay.interrupted(delivery_id, now, why)


def withdraw(relay, delivery_id):
    return relay.withdrawn(delivery_id)


def brief_again(relay, role, now, human=False):
    return relay.brief_again(role, now, human=human)


def urgent_waiting(st, role):
    return any(m.to == role and m.urgent and m.state == 'queued' for m in st.messages.values())
