"""What the protocol tests share: the protocol package from this checkout, and a Team that drives one relay by hand
with a fake clock (no runtime, no panes, nothing outside the process)."""
import os
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
TESTS = HERE.parents[1]
LIB = TESTS.parent / 'payload/agents/lib'
PROTOCOL = LIB / 'wb_relay/protocol'
for path in (TESTS, LIB):
    if str(path) not in sys.path:
        sys.path.insert(0, str(path))
import support  # noqa: E402


def stage_or_rerun():
    """Outside a staged home, support.home() stages one, runs the same command inside it and exits with that result;
    under unittest discover that exit would be caught as a failed import, so this process ends with it instead."""
    try:
        return support.home()
    except SystemExit as done:
        sys.stdout.flush()
        sys.stderr.flush()
        os._exit(done.code if isinstance(done.code, int) else 1)


from wb_relay.protocol import Relay, controls, grammar, notes, registry, topology  # noqa: E402, F401 (the tests use them as h.grammar …)

if not Path(controls.__file__).resolve().is_relative_to(LIB.resolve()):
    raise RuntimeError(f'the protocol came from {controls.__file__}, not this checkout')

FOLDER = '/home/you/ai-memory/relay-controls'  # the reference files' root; a relay pins <root>/v4/<shape>

SHAPES = tuple(topology.TOPOLOGIES)


class Team:
    """One relay of a shape, every member ready and the task with the top. got(role) types the next delivery to it and
    starts its turn; say(role, text) ends the running turn (or its own turn when none runs)."""

    def __init__(self, shape='four', task='Build the loader.', names=None, rules=None):
        """rules: the revision of version 4's rules (None: a new relay's, the newest)."""
        self.now, self.running = 0.0, {}
        self.relay = Relay(shape, names, folder=f'{FOLDER}/v4/{shape}', **({'rules': rules} if rules else {}))
        self.topo, self.state = self.relay.topo, self.relay.state
        self.relay.setup({role: f'brief for the {role}' for role in self.topo.order}, task, self.now)
        for role in self.topo.order:
            self.got(role)
            self.say(role, 'READY')

    def got(self, role, big=False):
        if role in self.running:
            return None
        delivery = self.relay.next_delivery(role, self.now, big)
        if delivery is None:
            return None
        self.relay.delivery_started(delivery.id, self.now)
        self.running[role] = delivery
        return delivery.text

    def say(self, role, text, origin=None):
        delivery = self.running.pop(role, None)
        origin = origin or ('relay' if delivery else 'auto')
        return self.relay.turn_ended(role, text, self.now, origin=origin, delivery=delivery.id if delivery else None)

    def later(self, minutes, busy=None):
        self.now += minutes * 60
        return self.relay.tick(self.now, busy or {role: True for role in self.running})

    def item(self, marker):
        return next(i for i in self.state.items.values() if marker in i.body)

    def held(self, outcomes):
        return [o for o in outcomes if o.what == 'held']
