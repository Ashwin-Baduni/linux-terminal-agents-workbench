# Version 4 tells the issuer once when a wait is renewed for an hour with no new report

- Status: accepted
- Date: 2026-12-14
- Applies to: `payload/agents/lib/wb_relay/protocol/unattended.py` (`renewed`), `mail.py` (`started`: a new report), `effects.py` (`wait`), `types.py` (`Item.woke`, `wakes`, `report`, `alarmed`); both shapes
- Enforced by: `tests/relay/protocol/test_rules.py` (`WaitAlarm`, each test for the pair and the four); relay failure R117

## Decision

Per work item, count a wake-up when a wake message for that item really reached its holder and the turn it started answered with `PAIR-WAIT` on the item again, once however many wait parts answer it. A report is new only when it reached its reader and its words differ from the last one; a new report resets the count and the clock. After 2 counted wake-ups and 60 minutes since the last new report (or since the work reached its holder), tell the item's issuer once in the item's life: who waits, on which item, for how long; for the task, the person (a strip line and a note). The counts are saved with the relay.

## Why

Under release v4 the renewal count was always 0 (the wake-up deleted the timer it counted from), and any report, also a held or identical one, counted as progress. Ten renewals over five simulated hours gave 0 messages to the orchestrator. The older four told the lead once after 2 real wake-ups and an hour.

## Options considered

- **Chosen:** the older four's rule, 2 real wake-ups and 60 minutes, once per item.
- **Rejected:** an alarm on every renewal. Under the older rules that gave nine alarms in one night.

## Consequences

A stalled job is seen within about an hour; a job that reports something new each time is never flagged. `ALARM_WAKES` and `ALARM_QUIET` in `unattended.py` are the limits.

## How to check

`tests/run.py protocol`: one alarm for ten renewals, none before two wake-ups or for early renewals, duplicate wait parts counted once, a new report resets the count but never the alarm, and the counts survive a reload.

## Update (2026-12-21, with v4.2.2): notes on the person's task count

[rules-revision-4](rules-revision-4.md) amends this record for relays started from v4.2.2. On the person's task, a note its holder saved for the person, different from its last one, is a new report: it resets the count and the clock and uses up the wake that started its turn. The alarm's words for the person say that no new note was saved and suggest checking the pane. Items an agent issued keep the rule above.
