"""The relay protocol, version 4, as the shared runtime drives it, for both shapes (a pair and four agents).

The protocol (wb_relay.protocol) decides; this package binds its decisions to panes, hooks and a journal:
  adapter       Route4: the policy the runtime is given for a version 4 relay, which owns its delivery
  journal       <relay>/journal-v4.db: every input applied once, with the state it leaves
  protocol_api  the protocol calls beyond the frozen Relay methods (state saving, restore, urgent handover, ...)
  turns         which provider turn a hook event belongs to, and which delivery started it
  inbox         a hook event, applied
  delivery      typing the next delivery, its intent saved first, and urgent messages handed into a running turn
  timers        the version 4 relay's own timers: the protocol's clock, deliveries that started no turn, stalls
  strip         what the protocol's effects show on the strip, in the conversation and in the notes

Nothing here is imported by a legacy relay: dispatch loads the adapter only for a relay saved with protocol 4."""
