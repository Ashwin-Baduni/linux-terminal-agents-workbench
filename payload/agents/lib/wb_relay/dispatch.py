"""Which rules a relay runs, from its saved config: the routing policy for its exact shape and protocol (policy_for),
and the brief a member gets when it joins or after its conversation was compacted (setup_text)."""
from __future__ import annotations

from .legacy.four2_route import FourRoute, four_setup_text
from .legacy.four3_route import FourRoute3
from .legacy.pair_policy import PairPolicy
from .legacy.pair_text import JOINED, SETUP_AGAIN, SETUP_END, role_brief
from .legacy.settings import relay_shape

# The rules this program runs, by (shape, protocol). A relay keeps the rules it was started with: a pair's config
# names no protocol, and a four-agent config without one ran version 2. Any other pair is refused before anything
# changes, so a relay saved by a newer agent-pair is never run under rules its agents were not taught (audit finding
# 10: every four-agent protocol of 3 or more used to run as version 3).
# Version 4 (both shapes) is named here and imported only for a relay saved with protocol 4: a legacy hook pays no
# import, and loading the protocol beside the legacy modules would define Relay twice (decision: v4-selection).
VERSION_4 = 'wb_relay.runtime.adapter:Route4'
POLICIES = {('pair', None): PairPolicy, ('four', 2): FourRoute, ('four', 3): FourRoute3,
            ('pair', 4): VERSION_4, ('three', 4): VERSION_4, ('four', 4): VERSION_4}


class UnknownProtocol(ValueError):
    """A saved relay names a shape and protocol this agent-pair does not run."""


def protocol_of(config):
    """(shape, protocol) of a relay's config, as POLICIES keys them."""
    config = config or {}
    shape, protocol = relay_shape(config), config.get('protocol')
    if shape == 'four' and protocol in (None, 0, ''):
        protocol = 2
    if isinstance(protocol, str) and protocol.isdigit():
        protocol = int(protocol)
    return shape, protocol


def policy_for(config):
    """The routing policy class for a relay's config: PairPolicy for a pair (the shape when none is saved), FourRoute
    for four agents under version 2, FourRoute3 under version 3, Route4 for either shape under version 4;
    UnknownProtocol for anything else."""
    shape, protocol = key = protocol_of(config)
    if key in POLICIES:
        found = POLICIES[key]
        rules = (config or {}).get('v4_rules')
        if protocol == 4 and rules not in (None, 1, 2, 3, 4, 5, 6, 7):
            # A revision of version 4's rules this program does not run: refused before anything is written, as an
            # unknown protocol is; none named means revision 1 (decision: relay-finish-v4-0-6).
            raise UnknownProtocol(f'This relay was started under revision {rules!r} of version 4\'s rules, which this '
                                  'agent-pair does not run. Nothing was changed; update agent-pair to open it.')
        if found == VERSION_4:
            from .runtime.adapter import Route4     # only now: see VERSION_4
            return Route4
        return found
    if shape not in {known for known, _ in POLICIES}:
        raise ValueError('Unknown relay shape: ' + str(shape))
    raise UnknownProtocol(f'This relay was started under rules this agent-pair does not run ({shape}, protocol {protocol}), '
                          'perhaps by a newer version. Nothing was changed; update agent-pair to open it.')


def setup_text(config, role, task='', extra='', again=False):
    """The first message for an agent that joins: the brief, which a launched agent gets as its system prompt.
    extra (what it was waiting on) goes just before the request for READY; again: the brief once more, mid-run."""
    policy_for(config)  # A relay under rules this program does not run gets no brief from it.
    if protocol_of(config)[1] == 4:
        from .selection import v4_setup_text    # version 4's own brief, never the v3 one
        return v4_setup_text(config, role)
    if relay_shape(config) == 'four':
        return four_setup_text(config, role, extra, again)
    other = policy_for(config).partner(role)
    brief = role_brief(role, config['roles'][role]['agent'], config['folder'], config['roles'][other]['label'])
    ending = (SETUP_AGAIN[role] if again else
              SETUP_END['orchestrator-task'].format(task=task) if task and role == 'orchestrator' else SETUP_END[role])
    return JOINED.format(role=role, token=config['roles'][role]['token']) + brief + extra + ending
