"""The code every relay shares, moved here from the one-file agent-pair: how a reply is read (grammar), the runtime that
types into the panes (runtime), the hooks (hooks), the Codex watcher (watch), the settings, the runtime's own words
(pair_text, four_common) and the two names the entry program still reads (four3_route). The older rules that lived
beside it are gone: version 4 is the only rules (decision: version-4-only), and it runs on this run loop through its
adapter, wb_relay.runtime.adapter.Route4. Deleting this folder would break it."""
