# The relay is one relay: two agents or four is a setting, and every change reaches both

- Status: accepted
- Date: 2026-12-12
- Applies to: `payload/agents/` (`agent-pair` and its parts), the relay code in `payload/workspace/` (menu, reopen, labels), the relay tests and docs
- Enforced by: review of the "Pair and four" section required in relay plans and of the tests for each shape; a conformance suite that runs every behaviour test once per shape, and a check that no test runs for one shape without a record, come with the relay-engine work

## Decision

The two-agent pair and the four agents are one relay with a longer or shorter route. One program, runtime, vocabulary, strip, set of controls and reopen path serve both. The shape is a setting in the relay's configuration. A change to relay behaviour is designed, built and tested for both shapes in the same change. A behaviour that cannot apply to one shape, such as the auditor's plan result, is named in its own decision record and marked in its test.

## Why

The four-agent relay was first built as a separate program, then merged into `agent-pair` as a second routing policy beside the pair's. Its next version and a round of fixes after its first real night went into the four-agent engine only: numbered requests, explicit acknowledgement and "nothing to send" words, per-request waits, a one-time alarm, the quiet ladder, and a relay line on every message. The pair kept its older rules. No test failed, because nothing compared the two shapes; the gap was found in use. The owner's rule is that it is the same relay either way, so updating one side updates the other.

## Options considered

- **Chosen: one engine that takes the shape as data, and a conformance suite that runs every relay behaviour test for both shapes.** A gap shows as a failing or missing test, not as a surprise in use.
- **Rejected: two policies kept in step by discipline (a checklist, a port note).** This is what failed: the checklist existed in memory notes, and the gap still opened.
- **Rejected: a separate program per shape.** Built once and retired the same night: every fix would have to be made twice.

## Consequences

- The pair moves onto the same engine as the four agents. Its words and theirs go into one word table that says which shapes each word applies to; where the shapes behave differently today, the behaviour both get is decided one difference at a time and recorded. A relay started under older rules keeps them through its `rules`/`protocol` number until no such relay is left.
- Relay plans have a "Pair and four" section; commits say `Shapes: both`, or `Shapes: four only (decision: <slug>)`.
- Live tests run both shapes, with the smallest models at the lowest effort.
- Shape-only exceptions are few and written down. Today's list: the plan hand-off and the auditor's `PAIR-RESULT` (four only, because a pair has no auditor).

## How to check

For a relay change, review the plan's "Pair and four" section, the tests for each shape (today `tests/run.py relay` for the pair and `tests/run.py four` for the four agents) and the commit's `Shapes:` line. Once the conformance suite exists, each behaviour test there passes for both shapes or names the decision record that limits it to one.

## Update, release v3.0.2

One temporary exception is added to the list above. A delivery whose receipt is uncertain is held for the human and never typed twice (relay failure R55), but only for four agents on version 3, whose journal can hold it. The pair keeps no journal, so after the human checks the pane and presses Resume it types a paused delivery once more. The exception ends with the one engine (relay protocol version 4), where both shapes share the journal and the same rule.

The supported four on version 2 is in the same exception: its orchestrator's delivery that started no turn pauses the relay and is typed again on Resume (`four2_route.py` `undelivered`); it also ends with version 4.

## Update, release v3.0.6

A relay started under version 4 runs one engine for both shapes: the protocol in `wb_relay.protocol`, driven by one adapter, `Route4`, over the shared runtime ([relay-protocol-4](relay-protocol-4.md), [route4-over-shared-runtime](route4-over-shared-runtime.md)). Both shapes share one word table, one journal per relay and the same delivery rules. For version 4 relays the two temporary exceptions above end: a version 4 pair holds a delivery whose receipt is uncertain and never types it twice, as four agents do.

The conformance suite now runs every scenario written in version 4's words through the protocol and through the real runtime, and no scenario is deferred. Each scenario is written for one shape (37 of 73 for the pair): nothing yet forces a twin for the other, so a behaviour can still be tested for one shape only; the tests added since release v4.0.1 loop over both shapes in the same test. The plan words (`PAIR-HANDOFF` and the auditor's `PAIR-RESULT`) remain the four's named exception, because the pair's topology has no planner.

Version 4 is opt-in for new relays in v3.0.6 ([v4-selection](v4-selection.md)). Relays under the legacy rules keep their two policies, and the exceptions above, until no relay is left on them.

Since release v4, version 4 is the default for new relays of both shapes ([v4-default](v4-default.md)).

Correction, 2026-12-14: the conformance suite does not run each scenario once per shape, as this record and the standards said; each scenario belongs to one shape. Rewriting the existing scenarios for both shapes is left open.
