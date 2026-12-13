# A blocking question waits for the person; with the PC set to shut down it expires after 30 minutes of that shutdown period

- Status: accepted
- Date: 2026-12-14
- Applies to: `payload/agents/lib/wb_relay/protocol/unattended.py`, `recovery.py` (`climb`), `policy.py` (`shutdown_switch`, `tick`, `answer`), `effects.py` (`ask`), `mail.py` (`stop`), `runtime/timers.py` (`read_shutdown`), `legacy/runtime.py` (`other_activity`); both shapes
- Enforced by: `tests/relay/protocol/test_rules.py` (`QuestionUnderShutdown`, each test for the pair and the four); `tests/relay/runtime/test_shutdown.py` (`SwitchBeforeTick`, `OtherRelays`); relay failures R115 and R116

## Decision

With the PC-wide shutdown off, a `PAIR-STUCK` question waits for the person as long as it takes. With it on, the question expires 30 minutes after the later of its asking and the start of this shutdown period. Its asker is told once to go on with the safest choice and note it, to end with what is left, or to say `PAIR-STUCK` again; while on notice for that question, a second `PAIR-STUCK` stops the relay as stuck with the question in the notes. The notice ends when the shutdown is switched off, when the question is answered (a late answer by its number still arrives) or when the asker sends any other valid reply. While a blocking question is open and not expired, no item reaches the ladder's last rung; when it expires or is answered, every incident starts its rung again. The runtime reads the switch before a step's events and tick.

A version 4 relay waiting for the person counts as still working for another relay's shutdown, in both shapes.

## Why

Under release v4 a relay that said `PAIR-STUCK` waited for ever, also with the shutdown on: no reminder, no stop, the PC never went off (120 simulated ticks over two hours gave 0 effects for both shapes). A blocked pair and a blocked four were also judged differently by another relay's shutdown. The older four had an unattended decision after half an hour.

## Options considered

- **Chosen:** expire after 30 minutes of this shutdown period, then a second `PAIR-STUCK` stops as stuck. The agent may still be able to go on, and the PC still goes off when it cannot.
- **Rejected:** keep the PC on all night while a question waits. Against the person's shutdown choice.
- **Rejected:** stop at once when the question expires. The agent may be able to go on with a safe choice.
- **Rejected:** count the 30 minutes from the question alone. A shutdown switched on late would end an old question at once.

## Consequences

This updates [ladder-last-rung](ladder-last-rung.md): the last rung waits while a blocking question is open and not expired. The limit is one constant, `QUESTION_LIMIT` in `unattended.py`; the countdown and Keep the PC on still apply. Relays saved by v4 load with no question on notice.

## How to check

`tests/run.py protocol relay-runtime`; read `QuestionUnderShutdown` for the whole sequence, a late answer, the switch off and on again, a stalled helper and a relay with no task.
