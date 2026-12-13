# Texts that say what the relay already does ship on offline tests; texts that change what an agent is asked wait for a trial

- Status: accepted
- Date: 2026-12-14
- Applies to: `payload/agents/lib/wb_relay/protocol/notes.py` (`cut`, `LAST_REPAIR`), `recovery.py` (`hold`, `quote`), `controls.py` (`relay_writes`), `registry.py` (the summaries of `PAIR-REQUEST` and `PAIR-STUCK`, the timed example), the rendered role files under `templates/memory/relay-controls/v4/`; `templates/memory/` (the starter's rule notes); `AGENTS.md` S9, `docs/standards/process.md`
- Enforced by: `tests/relay/protocol/test_rules.py` (`CutText`, `LastRepairNote`), `tests/relay/protocol/test_controls.py` (`TextsForV401`), `tests/relay/protocol/test_registry.py` (the `leads` situation); relay failure R124

## Decision

A text that says what the relay already does (no word, rule, limit or default changes) ships on offline tests for both shapes: a mark on text the relay cuts, the third repair note saying it is the last, the reference entry and the `PAIR-STUCK` summary for the notice a question nobody answered gets under the shutdown, and the request word's long-job text. A text that changes what an agent is asked to do (the auditor's duty, the brief's never-rule) waits for a live trial the owner decides.

- The third repair note on the same fault says it is the last; the fourth hold stays silent and is still a draft.
- A timed request is shown only to a role that gives work out (`{child}`, situation `leads`); the summary of the word is neutral.
- In a relay, one agent opens a result for the person: the one the person asked, or the lead for the job's final result.
- The menu rule has one threshold: a new menu, a dialog of several steps or a redesign gets a second inventory and the person's agreement; a new row or a one-step dialog gets neither.
- The plan template stays; S9 says when a short plan is enough.

## Why

An audit of the texts against current guidance for newer models found rules without their reasons or exceptions, a timed request shown to workers as if they handed their lead a long job, text cut with no mark, a last repair note that did not say so, and reference files silent about what v4.0.1 already does.

## Options considered

- **Chosen:** offline tests for texts that describe; a trial for texts that change what is asked.
- **Rejected:** holding every text for a trial. Agents would read reference files silent about v4.0.1.
- **Rejected:** a fourth repair note. It brings back the loop the limit exists to end.
- **Rejected:** a neutral timed example for every role. It shows a worker handing its lead a long job.
- **Rejected:** no agent opens anything in a relay. The over-wide reading the owner corrected on 2026-12-14.

## How to check

`tests/run.py protocol projection memory`; read the rendered `templates/memory/relay-controls/v4/`.
