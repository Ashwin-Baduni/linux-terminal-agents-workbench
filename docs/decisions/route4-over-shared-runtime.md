# Version 4 runs as one adapter, Route4, over the shared runtime, and owns its delivery

- Status: accepted
- Date: 2026-12-13
- Applies to: `payload/agents/lib/wb_relay/runtime/` (`adapter.py` with `Route4`, `journal.py`, `delivery.py`, `turns.py`, `inbox.py`, `timers.py`, `strip.py`, `status.py`, `protocol_api.py`), `Relay.strategy` and its hand-off in `handle()`, `step()` and `crashed()` in `payload/agents/lib/wb_relay/legacy/runtime.py`, `dispatch.py`
- Enforced by: `tests/run.py relay-runtime` (`tests/relay/runtime/`); the conformance engines `v4-runtime-pair` and `v4-runtime-four` (`tests/relay/conformance/engines_runtime.py`); review

## Decision

One adapter, `Route4`, serves both shapes of a version 4 relay over the shared runtime loop. The runtime picks one delivery strategy when it starts (`Relay.strategy`: the policy, when it says `OWNS_DELIVERY`, else none). `handle()`, `step()` and `crashed()` hand the strategy control before any legacy prompt matching, retry or requeue runs, and a version 4 relay runs only the strategy's timers. Pane typing, hooks, Codex watching, crash restarts, shutdown and the strip stay shared.

## Why

Shared parts stay shared (rule 4 of [the relay standard](../standards/relay.md)). Version 4 delivers differently from the legacy rules: it types a message once, never presses Enter a second time, and counts a message as received only when a turn's prompt carries its exact text ([relay-protocol-4](relay-protocol-4.md)). If the legacy retries could still act on a version 4 relay, two paths could send the same work, and a message would arrive twice.

## Options considered

- **Chosen:** one adapter for both shapes, one strategy chosen at start and handed control first. A version 4 relay has exactly one path that types work.
- **Rejected:** a new runtime loop for version 4. It would copy the shared loop's more than 1,200 lines and split hooks, Codex watching, restarts, shutdown and the strip by protocol.
- **Rejected:** flags scattered through the legacy loop. They leave two paths able to send the same work.

## Consequences

- Nothing in `wb_relay.runtime` is imported by a legacy relay; `dispatch.py` loads the adapter only for a relay saved with protocol 4.
- Every input to a version 4 relay goes through `Route4.apply`, one journal transaction with the state it leaves (`<relay>/journal-v4.db`).
- `Route4` writes the reference files missing from the pinned folder (never one that differs, which may be the owner's) and makes sure of the session's sealed copy, `<relay>/controls/`, files mode 0444, at start.
- `journal_view(folder)` gives the trial harness a read-only view of a relay's items, deliveries and receipts.
- The legacy delivery code stays for relays started under the legacy rules, until none is left (rule 6 of the relay standard).

## How to check

`tests/run.py relay-runtime conformance`. A reviewer checks that `legacy/runtime.py` calls the strategy before any legacy matching in `handle()`, `step()` and `crashed()`, and that no new delivery path for version 4 appears outside `wb_relay.runtime`.
