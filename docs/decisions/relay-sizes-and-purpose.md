# Each relay size says what it is for, and each role what it owes the others in it

- Status: accepted
- Date: 2026-12-19
- Supersedes: in [relay-of-three](relay-of-three.md), the sentence "Requests are the default" (a plan is the normal way work reaches the three's coder)
- Applies to: `payload/agents/lib/wb_relay/protocol/teaching.py` (`DUTIES`, `PURPOSE`, `purpose`, `duty`, `worked`, `two_parts`), `topology.py` (`ASKED`), `registry.py` (the help of `PAIR-REPLY`, `PAIR-FYI` and `PAIR-WAIT`, two examples), `notes.py` (`leaf_rule`), `footer.py` (the long relay line under a request), `controls.py` (`examples`, `who_you_are`, `files`); the rendered files under `templates/memory/relay-controls/v4/`; `docs/workspace.md`, `README.md`, `docs/relay-texts.md`, the views deck
- Enforced by: `TextsForV412` and `TextsForV403.test_the_pairs_duties_stay_and_the_fours_say_what_each_owes` in `tests/relay/protocol/test_controls.py`, `test_the_duty_lines_and_examples_fit_each_member` in `test_three.py`, the word limits in `test_controls.py`; the four small Haiku trials (`tools/trials/`)

## Context

The owner asked whether to fit the relay to how today's agents behave, or to aim at the purpose he gave each size of relay. Two agents answered apart and came to the same answer. Counts from one long relay of four under rules revision 2 informed it; they are below, under "Measures".

## Decision

**Keep the purpose, the words and the lines between the agents. Teach, by role, the few choices where a plausible message leaves the relay in the wrong state.** No text per model, no quotas, no forced silence. The reasons:

1. The texts showed how to report progress more often than they said when it helps. That can be improved without guessing at a model's habits.
2. The words work: 7 replies were held for a fault in 417 turns, most of them about a target, not about form.
3. Some of what was seen follows from the design, not from a model. A coder cannot return a numbered answer to work it was never given a number for, and a routine update to the orchestrator can cost it a turn. A better model changes neither; a clear text does.
4. A rule written around a habit outlives the habit.

Practice corrects the picture in two places. A research job is a loop, so the line is "what needs the orchestrator's judgement", not "as few messages as possible". And work that needs an answer back needs a request, so that it stays visible until it is checked.

**What each size is for.** One agent for a straightforward job. Two when the plan is worked out with one agent while another builds and tests it. Three when an independent second view could improve the plan and one coder can carry it through. Four when someone also has to divide a long build, check it and work through fixes with the coder. The smallest team that helps: each extra exchange takes time and adds to what someone has to read.

**Where an agent reads it.**
- As conduct, in its duty line. The three's and the four's orchestrator owns the job and its plan and seeks the researcher's independent view before settling an open choice. The researcher gives its independent view. The three's coder divides the plan itself and returns one checked result. The four's auditor groups work into as few requests as the coder can handle reliably, splits for size or dependencies, and resolves routine fixes with the coder. The plan holders save routine updates for the result and flag risks, blockers and decisions early.
- As a short reason, in a part "What this relay is for" in each role's `1-who-you-are.md` and in each shape's README. The plan holder under the orchestrator also reads that a progress message can cost the orchestrator a turn. The four's auditor reads that it should check for an open request before asking again.
- In the help of three words. `PAIR-REPLY` and `PAIR-WAIT` are alternatives for the same work: under rules revision 3, a reply and a wait on the same item hold the whole answer. `PAIR-FYI` points to `PAIR-REQUEST` for work that needs an answer back; the planner corrects a plan on its own number. A wait sends no progress message, and nothing promises that nobody is told: the wait alarm still exists.
- In the worker's one rule and the relay line. The worker's brief names the wait for a job still running. Its progress line now reads "news the lead needs before your result". The long relay line under a request no longer invites progress.
- In the examples. The researcher is asked something to weigh, not a count. The `PAIR-FYI` example is a change the lead needs, not "Half done.". The wait example stands alone; only a member with nobody under it is told that text above a wait can reach its lead.

**What stays.** Every word, rule, route and shape, and the rules revision. The pair's two duty lines stay byte for byte, a named exception to S2: the two real pairs showed a clean exchange, and the pair has no plan words. The pair still gets the shared changes: the worker's rule, the relay line, the word help, the examples and its purpose part. The limits stay: 394 words for a brief and 554 with a sandboxed member. The largest briefs are 383 and 552, both for the four's orchestrator.

## One exception, 2027-01-01

[rules-revision-11](rules-revision-11.md) gives an orchestrator whose configured agent is exactly `codex` its own duty
line, and one line under its reminder after a compaction. The reason: across 30 version 4 relays, with members busy,
Codex orchestrators made 598 identifiable code-writing calls and Claude orchestrators 18. Nothing else differs by
agent: not the reference files, not another role, not another agent. It goes when comparable Codex-led relays show no
gain, or when a later Codex model no longer differs. "No text per model" holds for everything else.

## Rejected

- A text per model (but for the one exception above); quotas; forced silence; leaving the texts as they were.
- A paragraph on purpose in every brief; model names or prices in anything an agent reads.
- "Requests stay the default" for the three (relay-of-three): a plan is the normal way work reaches its coder.
- "Split only where a later step depends on an earlier one" for the auditor; a check after every step (rejected in v4.0.3, and still).
- "Hand the work over whole" for the pair, with no fault seen.
- Forbidding a reply and a wait in one reply: a separate job may really be running, and a wait on another held item is valid.
- For now, two changes of behaviour: holding ordinary notes back until a timer fires (a correction could arrive too late), and silencing the check-in on a plan with nothing open under it (it would also stay silent when the plan was forgotten). Each has its own trigger below.
- Two `PAIR-HANDOFF` parts in one reply when no plan is open are judged against the same state. A narrow edge for a later look at the rules.

## Measures

From one long relay of four under rules revision 2. A three has no auditor and a pair no plan, so a missing row is not a zero.

| Measure | The long relay of four |
|---|---|
| Orchestrator turns started by progress alone | 87 of 114 (one more mixed with a confirmation) |
| What it did on those 87 | 48 sent nothing, 5 a note for the person only, 30 wrote back to the auditor, 4 asked the researcher only |
| Notes between auditor and coder created with no coder request open | 87 of 185 (84 of 178 leaving out urgent and late ones) |
| Coder turns started by information alone with no request open | 41; in 13 of them a background job of the coder's was running |
| Answered requests, and the time to the answer | 19, median 251 seconds |
| Closing replies that also set a timer | 17 of 19; revision 3 would hold 14 of them |
| Coder turns on information alone that came before a pending timer was due | 79 of 81 |
| Check-ins on the auditor's plan | 16, all with nothing open under it; 15 led to progress upward, 13 of those to no answer |
| Replies held for a fault | 7 in 417 turns |

The first real relay of three or four under v4.1.2 is compared by shape, rules revision and kind of job, per plan or per answered request. A lower count alone is not the aim. Read with it:
- did work that needed an answer keep a live item until it was checked;
- did the orchestrator get its decisions in time;
- did a quiet check-in stay quiet;
- was a warning missed;
- was work redone.

**What would bring a rule change,** each by its own symptom, with work properly tracked:
- *A note during a wait:* early turns on information alone, renewals of the same timer, and what the woken member then did, at the waiting member. A quiet turn of the orchestrator is not a measure of this.
- *The check-in:* check-ins on a plan with nothing open under it while its coder still has a timer running.
- *Reply and wait together:* replies held because they also set a wait on the same item.

## What the small Haiku trials do not show

They are short exchanges that are told what to do. They cannot show:
- that an orchestrator chooses a plan by itself;
- that a warning arrives in time;
- how a long wait goes;
- whether a reference file is read.

## Outcome, 2026-12-20

The four small Haiku trials ran on the final wording, sealed beside two working relays, and each passed on the first attempt. In the four, the auditor sent a bare `PAIR-WAIT` after its request to the coder; the relay accepts it, but it is one to count in real relays.

## How to check

`tests/run.py protocol projection`; the trials in `docs/verification.md`.

## v4.4.8: small work beside the main job (2027-01-01)

The owner wants more speed for a small loss of efficiency. Texts only: no word, timer, route or saved state changes, so no new rules revision, and a running relay keeps the texts of its release. Most of the work stays with the coder and the auditor.

| Role | May do beside its main job | Where it is said |
|---|---|---|
| Researcher (three, four) | Run a quick, safe test when that would settle a claim, and report the method and result; propose long or consequential tests first | Duty line; "Testing a claim" in its first file |
| Auditor (four) | Send the coder the main build first; build an independent part only while the coder is busy and review is not delayed, and give a free coder the next ready part first; someone else checks what the auditor builds | Duty line; "Working alongside the coder" |
| Orchestrator (every size) | Check the finished result the next important step depends on, in a turn it already has; keep warnings in a final `PAIR-NOTE` | "Checking work as it arrives" in its first file only |

The coder changes in no shape, and no lead's brief changes: a Codex lead of four is at 554 of 554 words, so what is new for a lead went into its reference file.

**Why these.** Over 33 relays: the auditor already wrote its own tests and tools while the coder worked (15 of 21 plans), and in the newest four it was busy for 93% of the coder's time, with 24 of 108 coder replies waiting behind its work, the longest 267 seconds, so the permission comes with its limits. The researcher ran an experiment for 7 of 93 short answers and no case showed a missing quick test costing a round, so the gain is likely small, and the cost too. The real faults that got through had been checked on a stand-in and not on the real thing.

**Only while the coder is busy.** In a finished four measured the same day the coder had no open work and no turn for 134 of 259 minutes, while the auditor made more code-writing calls than the coder (about 151 against 128). The first wording, "only if it saves time without delaying review", would have encouraged that.

**Left out:** routine checks by the researcher (it was free 13% and 0% of the time in two relays of that day), extra turns of the orchestrator for routine results, a fixed share of the build for the auditor, and any new mechanism.

**To measure on the next real relays,** each apart:
- auditor: independent parts finished while the coder worked, who checked them, and how long coder replies waited;
- coder: how long it had no work while the auditor or the orchestrator was building;
- researcher: tests that changed an answer;
- orchestrator: checks that changed a decision, and its turns and compactions per plan.

A text that only produces extra work goes out again.
