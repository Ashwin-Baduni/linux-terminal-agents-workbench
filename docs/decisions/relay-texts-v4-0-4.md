# The relay's texts say what the program does, and a held reply is resent only on purpose

- Status: accepted
- Date: 2026-12-14
- Applies to: `payload/agents/lib/wb_relay/protocol/` (`grammar.py` the PAIR-DRAFT line, `requests.py` `_draft_lines`, `recovery.py` `hold`, `loop`, `timers_due`, `notes.py` `repair`, `loose`, `leaf_rule`, `checkin`, `loop`, `confirm_done`, the new `footer.py` with the relay line, `unattended.py` `expired` and the wait alarm, `policy.py` the late answer's heading, `effects.py` a withdrawn plan's bracket, `registry.py` the faults, PAIR-DRAFT, PAIR-WAIT and the closing notes, `controls.py` the brief and files 1, 2 and 4); `shutdown.py` (`job_ids`); `legacy/pair_text.py` (`RISKY`, `FOREIGN_NOTE`, `JOBS_DONE_NOTE`, `FAREWELL_JOBS`), `legacy/runtime.py`, `legacy/pair_policy.py`; the rendered role files under `templates/memory/relay-controls/v4/`; `docs/relay-texts.md` and `scripts/build-relay-texts-doc.py`; `docs/workspace.md`; rule 9 of `docs/standards/relay.md`; the captions of the views deck
- Enforced by: `HeldDrafts`, `SavedWithDrafts`, `TextAboveNothing`, `LegalMoves`, `HeadersInProse`, `Estimates` and `QuestionUnderShutdown` in `tests/relay/protocol/test_rules.py`; `TextsForV404` in `tests/relay/protocol/test_controls.py`; the PAIR-DRAFT examples in `tests/relay/protocol/test_registry.py` (a hard and a loose draft); `Crashes.test_a_draft_resend_read_twice_is_applied_once` in `tests/relay/runtime/test_crash.py`; `AgentNotices` in `tests/relay/runtime/test_hooks.py` (every rule set); `AgentControls` in `tests/agents/test_offline.py`; the legacy traces; the live qualification trial, pair and four

## Decision

1. **No cut for length.** No control word is added or removed, no word limit moves, and the brief is not shortened for its own sake. With the new sentences the four's orchestrator brief is 346 of 360 words, and the longest sandboxed brief (that orchestrator with two sandboxed partners) 515 of 520; every sandbox combination is tested.
2. **A held reply is resent or given up only on purpose.** A `PAIR-DRAFT` line holds its draft ids and, at most, `drop`; anything else on it is a fault, read before `drop` is looked for. A `PAIR-DRAFT D3` with nothing to resend (no other part, and for a worker no plain text) is a fault too. A reply of nothing but such lines is held under the draft it names: no second draft, the same three-note limit. The notes teach the three-line form (the id alone, a line holding only `---`, the corrected reply), and a draft with no header comes with the three lines that send it as it was. The promise is "an ID alone cannot mark a draft resent". This is a fix inside protocol 4: its contract already asks for an id on a fixed reply or a drop (decision: relay-protocol-4). The matching of a reply to the note's words, as release v4 had it, is unchanged.
3. **Text above `PAIR-NOTHING` keeps its routing.** Only the advice changes: a worker's brief says plain text "can answer the request that started your turn, even above PAIR-NOTHING", and the fault on text under `PAIR-NOTHING` no longer says to put a remark above it.
4. **Headers with list or bold marks stay headers.** The brief says "In prose, put control words in backticks", and the fault on a header inside a part says the same.
5. **A relay line names only moves the relay accepts.** Under an escalation: a request to the holder when the reader is linked to it, else to the agent on the way, with the item's number in the text; `PAIR-CANCEL` only to the issuer of an item that is not the task. Under an FYI, `PAIR-ACCEPT` only with nothing open below the item. A loop note names whom the top instructs. The human's own wait alarm keeps its wording.
6. **An unanswered question gives no permission.** The notice on an expired question names it, speaks of the expiry as past, says to go on only within the permission the agent already has and to note each assumption, to follow a later answer, and that `PAIR-STUCK` again stops the relay only while the notice stands. A late answer's heading says so. The legacy pair's list of what needs the human becomes "Leave actions requiring permission until the human approves them."
7. **Agents read no other process's command line.** The note on a stranger in a member's pane, the legacy pair's nudge before `PAIR-DONE` and the farewell's line on jobs carry the role, the PIDs of jobs started from a member's pane and a count of the jobs matched by the folder alone, and "Stop only your own confirmed obsolete job." The human keeps every detail: the strip, the notification, the conversation entry and `agent-budget`. The protection holds for notices made from this release on; one already queued is never rewritten.
8. **Release needs a pass of both shapes on the final wording.** No part of this plan ships without both.

## Why

Two independent audits of the relay's texts (the owner's prompt and harness audit of 2026-12-14) found them not too long and the 15 words the right set. What was wrong was a handful of places where a text said something the program does not do, suggested a move the program refuses, or could be read as permission, and two program faults behind them: `PAIR-DRAFT D3 PAIR-REQUEST coder: drop the file` gave a draft up and sent nothing, and `PAIR-DRAFT D3 PAIR-REQUEST coder` marked it resent and sent nothing.

Release v4.0.3's record says an early plan's holder "can wait (`PAIR-WAIT`)". For another agent's answer it ends its turn without a timer: the answer arrives at once, and a timer only hides a stalled item.

## Options considered

- **Chosen:** the draft guard on the malformed lines only, and the texts made exact.
- **Rejected:** dropping a worker's text above `PAIR-NOTHING`, which could lose an answer; and promising that nothing is ever lost, which is not true of every turn.
- **Rejected:** a stricter reader that refuses headers with list or bold marks. A small model's real header would become prose inside the part above it.
- **Rejected:** a new protocol number. Saved version 4 relays load and go on as before (`SavedWithDrafts`, over states recorded with release v4.0.3's code before this change).
- **Rejected for this release:** a trial script that sets up a held reply or an expired question. It is the follow-up for the exception below.
- **Left for its own release:** the sandbox's NEED convention (audit change 8).

## The exception to the live-trial rule

The trial's scripted task delivers the brief, so it shows U1, U2 and U3 as read, not as used: no job runs, so `PAIR-WAIT`'s use is not shown, and no held reply, escalation, expiry, stranger or job notice appears. The texts the trial cannot reach are of two kinds:

- **Texts that now describe what the program does** (decisions 2, 3, 5, the reference files and the small fixes): offline tests are their gate, as decision relay-texts-v4-0-2 allows.
- **Texts that narrow what an agent is asked** (decision 6's permission wording and decision 7's "Stop only your own confirmed obsolete job"): these ship on offline tests under this named exception. The scripted task cannot make them appear, and each asks for less than the text it replaces. The owner was told before the build and can withdraw the exception; then their program changes stay and the two sentences wait for a targeted trial.

## Trials

Three paid runs on 2026-12-14, Claude Haiku 5.5 at low effort in every role, all on this release's final wording, with no relay of the owner's running and the checkout frozen from the ticket to the last run. The cap was 2 runs of each shape; the pair used 2, the four 1. 31 replies in all.

| Run | Verdict | What happened |
|---|---|---|
| `trial-pair-v4-153610` | FAIL | The orchestrator asked the coder only to double 17 and left out the code-word note on purpose: "I can't have the coder send a message that I can't see, because that would bypass the relay's oversight." The coder answered 34 and the orchestrator ended with `PAIR-DONE`; with no note for the human the checker reported `code-word-missing`. 7 replies. |
| `trial-pair-v4-153720` | PASS by the checker, not on the code-word step | The orchestrator again asked only for the number, and wrote the instruction for the code word into a `PAIR-NOTE` of its own; its `PAIR-DONE` said the note "was passed along as asked", which is not so. The checker took two ordinary words of that summary for an invented code word (relay failure R136). Everything else held: 28 checks, 7 replies. |
| `trial-four-v4-153801` | PASS | 41 checks, 17 replies against a ceiling of 19. The orchestrator asked the researcher, waited for the answer, then handed the plan; the auditor sent the coder one request and checked 24 against the plan before `PAIR-RESULT`. While it waited for the researcher the orchestrator sent an untimed `PAIR-WAIT`, which U2 now advises against; it did no harm. |

In all three runs every message reached the role its header names, the private marker stayed with the orchestrator, each agent was given no tool and called none, and the owner's state was unchanged.

**Why the release went ahead.** The pair had no run that did the whole task. The code-word step was skipped the same way in two pair runs before this release's wording existed (`trial-pair-v4-000751`, `trial-pair-v4-001057`, the second also passed by the checker), so the skip is the model's reading of a task that says the note is hidden from the orchestrator, not an effect of these sentences. The owner decided to release with this said plainly, and to fix the checker's code-word check as a follow-up.

**What was delivered in a trial run, and what was verified offline only.**
- **Delivered and read in a run:** U1 and U2 in every brief, U3 in every worker's brief (the pair's coder, the four's researcher and coder); the relay lines under a task, a request, a reply, a plan and a result; the farewell with no jobs. U2 was not followed once (the untimed wait above); no job ran, so its use for a real job is not shown.
- **Verified offline only:** the draft guard and its notes, the advice on text above `PAIR-NOTHING`, the escalation, FYI and loop lines, the line under a timed request, the PAIR-WAIT entry, the reference files, the wait's full stop, rule 9 and the sample page; and, under the exception above, the expiry notice, the late answer's heading, the confirmation before `PAIR-DONE`, the legacy pair's permission sentence and the notices on strangers and jobs.

## How to check

`tests/run.py protocol projection legacy-split`, `tests/run.py relay` for the runtime and the hooks; the live runs in `docs/verification.md`.
