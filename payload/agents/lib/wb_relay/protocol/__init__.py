"""The relay protocol, version 4: one engine for every topology (a pair, four agents, any validated tree).

Pure modules, from the bottom up: types (data), topology (shapes), registry (words), grammar (reading a reply),
notes and controls (texts), requests (what parts do), mail (queueing and dispatch), effects (carrying out a reply;
named apart from wb_relay.lifecycle, which starts and ends sessions), recovery (drafts, failed deliveries, the
ladder, loops) and policy (the Relay object the runtime drives)."""
from .policy import Relay
from .types import KNOWN_PROTOCOLS, PROTOCOL, ProtocolError

__all__ = ['KNOWN_PROTOCOLS', 'PROTOCOL', 'ProtocolError', 'Relay']
