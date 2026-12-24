# The relay runs version 4 only; a relay from before it is read, not run

- Status: accepted
- Date: 2026-12-24
- Applies to: `payload/agents/lib/wb_relay/` (`dispatch.py`, `selection.py`, `cli.py`, `lifecycle.py`, `legacy/four3_route.py`), `KNOWN_RELAYS` in `payload/workspace/lib/wb_workspace/processes.py`, the relay rows in `payload/workspace/lib/wb_menu/`, `scripts/build-relay-controls.py`
- Supersedes: the parts of [v4-default](v4-default.md) and [v4-selection](v4-selection.md) about choosing or keeping the older rules
- Enforced by: `tests/relay/legacy_split/test_older_relays.py`, `test_traces.py`; `tests/relay/selection/test_selection.py`; the restore drill (`tools/trials/restore_drill.py`)

## Decision

The older pair and the four agents' versions 2 and 3 are removed: their engines, texts, reference files and menu rows, `--protocol legacy`, `AGENT_PAIR_PROTOCOL=legacy`, `agent-pair protocol` and `agent-pair skip`. Every new relay runs version 4; `--protocol 4` is still accepted.

A saved relay from before version 4 keeps its folder. `agent-pair view` shows its log and conversation, `agent-pair status` says which rules it ran, and nothing runs it: reopening its workspace brings the agents back as ordinary conversations with one line saying why, its hooks say nothing, and it never counts as running or holds the PC.

The three version 3 files (`payload/agents/v3`) still ship and nothing runs them. The program that reads them is left as it is while a relay runs, so they go in the first release made with no relay running.

## Why

The older rules were about 6,000 lines beside version 4, and their three end-to-end scripts took close to half of the test work of a full run. A change to typing or to the pickers had to be made and tested twice. No relay had been started under them since version 4 became the default, and no saved workspace held one.

## Options considered

- **Chosen:** remove the rules and keep what a saved relay wrote readable.
- **Rejected:** keep them behind `--protocol legacy`. Every change that touches what relays share would still have to hold for both.
- **Rejected:** convert a saved older relay to version 4. Its rounds and turns have no requests to become, and an agent would be told it owes things nobody asked it for.

## Consequences

- A behaviour the older tests alone held was first moved to a version 4 test, in a commit of its own, before anything was removed.
- The run loop every relay shares keeps its place in `wb_relay/legacy/`. Removing what version 4 cannot reach in it, and moving the rest, is a later release.
- Install a release with this change over a relay only if that relay keeps its release (decision: relays-keep-their-release); end an older relay first.

## How to check

`tests/run.py selection legacy-split conformance`, and `tools/trials/restore_drill.py --old v4.3.5`.

## Update, v4.3.9

The branches of the run loop that version 4 cannot reach are removed, and what every relay shares moved to
`wb_relay/shared/`. `wb_relay/legacy/` keeps only `four3_route.py`, with the two names the entry program imports:
that program is not changed while a relay runs, so the folder goes in the first release made with none running.
The Workspace's own hooks keep the older urgent handover, since the guarded Workspace program imports it.
