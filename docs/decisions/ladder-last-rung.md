# The quiet ladder's last rung always stops the relay as stuck; the shutdown opt-in alone decides power-off

- Status: accepted
- Date: 2026-12-13
- Applies to: `payload/agents/lib/wb_relay/protocol/recovery.py` (`ladder`, `climb`, `covered`), `topology.py` (`levels`), `mail.py` (`stop`), `policy.py` (`power_off_allowed`), `Route4.sync` in `runtime/adapter.py`, the runtime's PC shutdown
- Enforced by: `tests/relay/protocol/test_rules.py` (`test_the_last_rung_stops_the_relay_as_stuck_with_what_is_left_in_the_notes_first`, `test_an_escalation_never_counts_check_ins_that_were_not_typed`); the conformance scenarios `four_without_a_task_waits_for_the_human_as_long_as_it_takes` and `pair_addressed_without_a_task_waits_for_the_human_as_long_as_it_takes`, and the ladder scenarios; the shutdown tests of relay failures R40 and R41

## Decision

In a version 4 relay, an open work item whose holder is not covered climbs a ladder, one rung every 5 minutes: the holder is asked twice, each lead above it once, then the human. A holder is covered while it works, while a delivery to it is in flight, while a wait or a retry on it is pending, while work below the item is open, or while it waits on a blocking question to the human. A check-in counts as an attempt when it is typed, not when it is queued.

The last rung always tells the human and stops the relay as `stuck`, and what was left open goes into the human's notes first. Whether the PC then goes off is decided only by the existing PC-wide shutdown opt-in and its gates: every relay done, no job still working, and the 15-minute countdown. A relay with no open item has nothing to climb, so a relay started without a task waits for the human as long as it takes.

## Why

An item nobody moves would otherwise keep a relay running all night, and keep the PC on although the person chose to switch it off when the relays finish. A relay that only waits for the person must not be stopped, because a stop can power the PC off while nothing was wrong. A check-in that was queued but never typed must not count, or an escalation would say an agent was asked when it was not.

## Options considered

- **Chosen:** always stop at the last rung, notes first. The shutdown opt-in alone decides power-off, and with no open item there is no ladder.
- **Rejected:** a stop at the last rung that never lets the PC go off, like the human's End. A stuck relay would then hold the PC on overnight against the person's choice.
- **Rejected:** a timer on the top's idleness alone, with or without a task. A relay started without a task waits for the person by design (relay failure R44).

## Consequences

- An orchestrator that holds a task and replies `PAIR-NOTHING`, or asks a question that does not block, gets check-ins at about 5 and 10 minutes. The relay then stops as stuck at about 15 to 20 minutes. With shutdown on, that stop can switch the PC off. Version 3 does the same for a held task. [workspace.md](../workspace.md) says so.
- `power_off_allowed()` is true after a stop that is done, partial or stuck, and never after the human's End (relay failure R41).
- The rung length is `STEP` in `recovery.py`; who is asked comes from the topology (`levels`), so both shapes and any later topology climb the same way.

## How to check

The tests above. `python3 tests/relay/conformance/test_conformance.py --show four_without_a_task_waits_for_the_human_as_long_as_it_takes` shows an hour with no check-in and no stop.

## Update, release v4.0.1

While a blocking question is open and not expired, the last rung waits; when the question expires under the shutdown or is answered, every incident starts its rung again ([question-under-shutdown](question-under-shutdown.md)).
