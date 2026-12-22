# Under version 4 answers are explicit, and a note that asks stays a note

- Status: accepted
- Date: 2026-12-14
- Applies to: `payload/agents/lib/wb_relay/protocol/policy.py` (`human_typed`, `answer`, `status`), `grammar.py` (`pause_reason`), `runtime/status.py`, `runtime/strip.py`, `cli.py` (skip), `pickers.py`, `payload/workspace/menu.py`; both shapes
- Enforced by: `tests/relay/protocol/test_rules.py` (`TypedControls`, `LateCheckpoint`); `tests/relay/selection/test_views.py` (`ResumeAndAnswer`); `tests/workspace/test_menu.py` (`test_resume_and_answer_follow_what_the_relay_says_it_can_do`); relay failures R118 to R121

## Decision

A question is answered only through **Question for you** on the strip or `agent-pair control RELAY answer --question N`. What the person types to a member is private and closes no question; when they type to a member with an open question, the strip says once that it is still open and where to answer it. A `PAIR-NOTE` with a question mark stays a note. `PAIR-PAUSE` pauses when it is the first or the last line of what the person typed, read by one parser for the protocol and the runtime. The status says whether there is something to resume, and every place that offers Resume uses it; Answer is offered only while a question is open and never after the relay ended. `agent-pair skip` is refused, before anything is queued, for a relay whose rules have no reports to skip. A checkpoint reply belongs to the pause that asked for it; one for a pause that is over is kept as a note.

## Why

Release v4 offered Resume while a relay waited on a question (nothing to resume), accepted `skip` and did nothing, paused on `PAIR-PAUSE` only at the start of a message although the documents said "ending with", and raised an error on a checkpoint that arrived after Resume.

## Options considered

- **Chosen:** explicit answers and a one-time hint.
- **Rejected:** closing a member's question on any message typed to it. A correction, an inquiry or a pause would settle a question it did not answer.
- **Rejected:** reading a note with a question mark as a question, as the older pair did. Agents ask in notes rhetorically, and the person would be asked to answer it.

## Consequences

[workspace.md](../workspace.md) says how to answer. A relay saved by v4 has checkpoint requests with no pause number; their replies are kept as notes.

## How to check

`tests/run.py protocol selection menu`.

## Update (2026-12-21, with v4.2.2): the count, the choice and the answer checked as it applies

[rules-revision-4](rules-revision-4.md) amends this record for relays started from v4.2.2. The menu shows the real number of open questions and a step to choose among several, each by its own number; the pair under the older rules and the four under version 2, whose questions have no numbers, keep the one manual answer. An answer by number is checked as it applies: only an open or a timed-out question takes it, and the answer box asks for an open one, so a question that timed out while the box was open is not answered late by accident. The asker may now settle its own ordinary question with `PAIR-NOTE Q1`; what the person types to a member still closes nothing by itself.

## Update 2026-12-22

[the-question-banner](the-question-banner.md) adds, for relays started from v4.2.6, a banner whose button opens the answer box for one question. Answers stay explicit: the banner sends nothing, the box says it submitted the answer, and `agent-pair action` now queues an answer only while the question is still open.

## Update 2026-12-23

[rules-revision-6](rules-revision-6.md): for relays started from v4.3.1 the line added under what the person types names what such a turn can do ("Answer and ask them here; this turn sets no wait and saves no ordinary note"). What the person types still closes no question.
