"""Which rules a relay runs, from its saved config: the routing policy for its exact shape and protocol (policy_for),
and the brief a member gets when it joins or after its conversation was compacted (setup_text). Version 4 is the only
rules this program runs (decision: version-4-only)."""
from __future__ import annotations

from .shared.settings import relay_shape

# The rules this program runs, by (shape, protocol). A relay keeps the rules it was started with, so any other pair is
# refused before anything changes: a relay saved by a newer agent-pair is never run under rules its agents were not
# taught (audit finding 10), and one from before version 4 is left as it is, for its log and conversation to be read.
# A relay started under v4.1.1 or later runs its own release's code, so only older folders are ever refused here.
# The adapter is imported only when asked for, so a hook or a command that needs no rules pays nothing for the
# protocol's modules.
VERSION_4 = 'wb_relay.runtime.adapter:Route4'
POLICIES = {('pair', 4): VERSION_4, ('three', 4): VERSION_4, ('four', 4): VERSION_4}
# What a config from before version 4 reads as: a pair named no protocol, four agents ran 2 (named or not) or 3.
BEFORE_VERSION_4 = {('pair', None), ('four', 2), ('four', 3)}


class UnknownProtocol(ValueError):
    """A saved relay names a shape and protocol this agent-pair does not run."""


class BeforeVersion4(UnknownProtocol):
    """A saved relay under the rules from before version 4."""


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
    """The routing policy class for a relay's config: Route4 for every shape under version 4; BeforeVersion4 for a relay
    from before it, UnknownProtocol for anything else."""
    shape, protocol = key = protocol_of(config)
    if key in POLICIES:
        rules = (config or {}).get('v4_rules')
        if rules not in (None, 1, 2, 3, 4, 5, 6, 7, 8, 9, 10, 11, 12, 13):
            # A revision of version 4's rules this program does not run: refused before anything is written, as an
            # unknown protocol is; none named means revision 1 (decision: relay-finish-v4-0-6).
            raise UnknownProtocol(f'This relay was started under revision {rules!r} of version 4\'s rules, which this '
                                  'agent-pair does not run. Nothing was changed; update agent-pair to open it.')
        if POLICIES[key] != VERSION_4:
            return POLICIES[key]                    # a class put in its place, as tests do
        from .runtime.adapter import Route4         # only now: see VERSION_4
        return Route4
    if key in BEFORE_VERSION_4:
        raise BeforeVersion4('This relay was started under the rules from before version 4, which this agent-pair no '
                             'longer runs. Nothing was changed; its log and conversation can still be read.')
    if shape not in {known for known, _ in [*POLICIES, *BEFORE_VERSION_4]}:
        raise ValueError('Unknown relay shape: ' + str(shape))
    raise UnknownProtocol(f'This relay was started under rules this agent-pair does not run ({shape}, protocol {protocol}), '
                          'perhaps by a newer version. Nothing was changed; update agent-pair to open it.')


def setup_text(config, role, **_):
    """The first message for an agent that joins: the brief, which a launched agent gets as its system prompt. Keywords
    a caller written for the older rules still passes are not used."""
    policy_for(config)  # A relay under rules this program does not run gets no brief from it.
    from .selection import v4_setup_text
    return v4_setup_text(config, role)
