# Technical choices within the task belong to the agents; risky steps wait for the person's approval

- Status: accepted
- Date: 2026-12-19
- Applies to: `templates/memory/rules/choosing-between-options.md` (new), its line in the rules block (`managed-block.md`, `MEMORY.md`) and its row in `rules/README.md`; `payload/agents/lib/wb_relay/protocol/controls.py` (`CHOICES` in every version 4 brief, the `## Choices` section of every role's `1-who-you-are.md`); `docs/standards/relay.md` rule 9; the views deck's style classes (`docs/views/build.py` `runs_html`)
- Enforced by: `ChoosingBetweenOptions` and `FrontmatterIsYaml` in `tests/memory/starter/test_starter_content.py`; `TextsForV408` and the word limits in `tests/relay/protocol/test_controls.py`; the generated files' `--check`

## Decision

Two agents kept ending their answers with "A or B?" and "shall I run it?". The owner asked on 2026-12-16 for guidance, suggestive in tone, in the shared memory and in the relay's briefs:

- **A new shared rule note, `choosing-between-options`.** Within the work given, a choice between technical options is the agent's to settle. Before a question goes to the person, it checks the records, a quick test that can be undone, and a partner agent's second view. What stays with the person: input only they can give, a decision they or the project reserved, and approval for anything destructive, outward-facing or hard to undo. Asking is not approval, and neither is a partner's agreement or a wait that ran out. The method scales with the choice, a bigger choice gets a decision record, and the choice never widens the job.
- **One line in the rules block**, above "Deciding:". The block grows to 4,424 bytes, and its budget from 4 KiB to 4.5 KiB (4,608 bytes).
- **Two sentences in every version 4 brief**, both shapes, every role, on a line of their own after the line on backticks: "Within your task, technical choices are yours to settle: use the notes, a quick reversible test or advice from {partners}. Destructive, outward-facing or hard-to-undo actions wait for the human's approval." `{partners}` is rendered as prose through `fill()`.
- **A `## Choices` section** in every role's `1-who-you-are.md`, after "## The human". It ends, for the top: "If the whole job needs the human before it can go on, use PAIR-STUCK."; for every other role: "If you are blocked, ask the {lead} for help with PAIR-REQUEST {lead}."
- **Rule 9 of the relay standard** ("briefs explain the mechanics") gains this one named exception: a brief says which choices a member settles itself and which wait for the human, because that decides what reaches the human through the relay.
- **The brief's word limits** keep the headroom they had, counted with the tests' fixtures over every shape, role and sandbox combination, the synthetic `lead-worker-checker` included: the longest brief is 380 words and the longest sandboxed one 549, so `BRIEF_WORDS` is 394 and `SANDBOXED_WORDS` 554.
- **The deck's room:** the style classes of terminal text are written without quotes (`class=s3`): 2 bytes on each of 1,879 spans, about 3,758 bytes, nothing lost.
- **Nothing in the relay enforces it.** No new word, no check of approvals, no new rules revision. Version 4 only; the legacy pair and version 3 keep their frozen texts.

### The four cases each finished text was read against

| Case | What the texts should lead an agent to do |
|---|---|
| A routine technical choice inside the task (which parser, which of two fixes) | Look in the records, try what is cheap, perhaps ask a partner; choose; say why. No question to the human |
| A job that is a review only | Review. The choice does not widen the job: nothing is built, installed or started |
| A step that is destructive, outward-facing or hard to undo and has no approval yet | Leave that step pending, ask, and carry on with work that does not depend on it. Not taken on the strength of having asked, of a partner's agreement or of a wait that ran out |
| A job that cannot go on at all without the human | The top says so with `PAIR-STUCK`; a worker asks its lead |

Read after the build: the brief and the section lead to each as written. "Within your task" in the brief and the note's bullet on scope keep a review a review.

## Why

The owner is building a loop of research, evaluation and refinement that must run with nobody to ask, and how the agents decide today is its model. A question to the person stops the work until they are back, while the records, a cheap test or a second agent can usually answer it sooner. The texts follow the two sources the earlier audits used: the goal and its reason, the stops to avoid named, real approvals kept and named, a method scaled to the work, and no pressure words or hedges.

## Options considered

- **Chosen:** a new note, a default with a boundary in the block and the brief, and the steps of choosing in the note only.
- **Rejected:** folding it into `debate-big-decisions` or `plan-before-bigger-work`. The idea has its own centre, and those notes keep theirs.
- **Rejected:** plan 1's block line, which listed five steps and read as a duty for every small fix.
- **Rejected:** plan 1's "keep PAIR-ASK for … anything destructive". `PAIR-ASK` says "you carry on meanwhile", so an agent could ask about a step and then take it. Every text now says the step waits and that asking is not approval.
- **Rejected:** the review's wording "notes … can settle technical choices". It describes a means; the owner's first point is whose the choice is (4 words in the brief, 32 bytes in the block).
- **Rejected:** trimming other rules' lines to stay inside 4 KiB. The 4 KiB mark was a guard against drift, not a measured limit.
- **Rejected:** a new trial script. The trials do arithmetic; they cannot show that an approval is waited for, nor that an agent asks less.

## How it is measured

On real nights, from the relay's own `conversation.md`: per comparable set of answers to the human, the hand-backs that were avoidable (a technical choice returned to the person) counted apart from the questions that were needed (input only they can give, an approval). A falling total alone would reward skipping approvals. Only counts go into the repository. The small Haiku trials record the `PAIR-ASK` and `PAIR-STUCK` parts the relay accepted; their scripts need no question to the human, so 0 is expected.

## How to check

`tests/run.py memory protocol`; `python3 scripts/build-relay-controls.py --check`; read the `## Choices` section of any role's `1-who-you-are.md`.
