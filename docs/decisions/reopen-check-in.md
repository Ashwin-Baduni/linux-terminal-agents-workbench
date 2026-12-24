# At the Resume after a reopen, a member cut off in its work is checked in at once

- Status: accepted
- Date: 2026-12-24
- Applies to: `payload/agents/lib/wb_relay/protocol/comeback.py` (`reopened`), `runtime/adapter.py`, `runtime/timers.py`; rules revision 8
- Enforced by: `ReopenCheckIn` in `tests/relay/protocol/test_comeback.py` and `tests/relay/runtime/test_comeback.py`; the restore drill (`tools/trials/restore_drill.py --with-v4`)

## Decision

When a relay is resumed for the first time after its workspace was reopened, each member that holds open work, has no turn running and has nothing queued for it gets its usual check-in then, instead of after five quiet minutes. The request is never sent again. A member on a `PAIR-WAIT`, or with a question of its own open, is left to it. An ordinary Pause and Resume asks nobody. Relays saved earlier keep their rules.

## Why

Closing a workspace ends an agent's turn wherever it is. The member comes back on its conversation, holds its request and waits for a message that is not coming, so after Resume the relay stood still for five minutes and looked stuck.

## Options considered

- **Chosen:** the first check-in of the quiet ladder, sent once at that Resume. It names the work, quotes nothing, and asks for nothing the member was not already asked.
- **Rejected:** sending the request again. The member may have done part of it, and nothing is typed twice.
- **Rejected:** the same on every Resume. After a pause the agents are still there and were told to carry on.
- **Rejected:** typing it before Resume. Nothing is typed after a reopen until the person presses Resume.

## Consequences

- The relay records that it was reopened; the Resume that follows reads and clears that mark in the transaction that queues the check-ins, so a crash between them loses neither. A second close and reopen marks it again.
- When the item's next rung is its holder's, the check-in is that rung. A member past it is asked all the same and no rung is spent.
- The five quiet minutes start again from the check-in.

## How to check

`tests/run.py protocol relay-runtime`, and `tools/trials/restore_drill.py --with-v4`.
