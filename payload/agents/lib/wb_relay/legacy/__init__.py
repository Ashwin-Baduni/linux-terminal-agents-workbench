"""The relay's legacy engines, moved here from the one-file agent-pair without changing what they do: the pair's
rules (pair_policy, pair_text), the four agents' version 2 (four2_policy, four2_route) and version 3 (four3_route,
which drives payload/agents/v3), what both four-agent versions share (four_common), how a reply is read (grammar),
the runtime that types into the panes (runtime), the hooks (hooks) and the Codex watcher (watch). A relay started
under these rules keeps them; new behaviour belongs to the protocol and runtime packages.

The run loop here (runtime: the panes, the hooks, the controls, the shutdown, the strip) is shared by every relay:
version 4 runs on it too, through its adapter wb_relay.runtime.adapter.Route4. Deleting this folder would break
version 4."""
