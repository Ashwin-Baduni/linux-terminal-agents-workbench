# The brief gives the reason for its one prohibition, and the plan holder checks finished work

- Status: accepted
- Date: 2026-12-14
- Applies to: `payload/agents/lib/wb_relay/protocol/controls.py` (`brief`, `duty`, `who_you_are`), the rendered role files under `templates/memory/relay-controls/v4/`, `README.md`
- Enforced by: `TextsForV403` in `tests/relay/protocol/test_controls.py` (both shapes; the duty four only), the word limits in the same file; the live qualification trial (`tools/trials/`, four and pair)

## Decision

- The brief's opening says the relay copies addressed parts, "so you never call another agent yourself"; its closing says "Never shut down the computer (others may be working) or start another agent (every agent must stay visible)". The two go in and come out together, inside the existing limits (360 words, 520 with a sandboxed member, 40 for the handshake). The handshake is unchanged.
- The plan holder gives the plan's work "in as few requests as it allows, splitting only where a later step depends on what an earlier one finds", and checks the finished work against what the plan expects. Four only, a named exception to "both shapes" (relay standard, rule 2): the pair has no plan holder.
- Every role's `1-who-you-are.md` says what the relay does itself about power-off (decision: relay-power-off-guard).

## Why

A prompt-and-harness audit found the brief saying "never start another agent" or "never shut down" three times and never why (P10), and the auditor told to give the coder "the steps one at a time" and check each, a full turn of a second model per step (H1). The owner's own process is one plan review, then build everything, then test what changed (decision: test-what-changed).

## Options considered

- **Chosen:** the reason once, in the closing sentence, and work handed on in as few requests as the plan allows.
- **Rejected:** raising the word limits to add that the relay powers the PC off itself. That goes into the reference file and the refusal's reason, which have no limit.
- **Rejected:** keeping a check after every step. The owner's process does not ask it of people.
- **Rejected:** "all at once, always". A plan whose later steps depend on earlier findings cannot follow it.
- **Rejected:** a new trial script with a plan of several steps in this release. It changes the checker and its tests, a release of its own.

## Trials

A PASS counts only for the exact wording it ran on. The four reads all three changed sentences, the pair only the brief's two. The trial's plan has one step, so it says nothing about the saving on a plan of several steps; that is read from real nights.

Four paid runs on 2026-12-14, Claude Haiku 5.5 at low effort in every role, all on this release's wording. The cap was 3 runs of the four and 2 of the pair; 3 and 1 were used, 61 replies in all.

| Run | Verdict | What happened |
|---|---|---|
| `trial-four-v4-102959` | FAIL | The orchestrator sent its plan in the same reply as its question to the researcher, then the number as an FYI. The job ended correctly with `PAIR-DONE` in 18 replies; the trace expects the plan after the answer, so the checker reported `unexpected-delivery` and `journal-mismatch`. |
| `trial-four-v4-121513` | FAIL | The plan came early again. The auditor turned "triple it" into a file edit; the coder, which had only browser tools, called one once (it ran nothing) and reported it could not edit. The run stopped after 10 quiet minutes, 18 replies. |
| `trial-pair-v4-130431` | PASS | 28 checks, 8 replies against a ceiling of 9. Each agent was given no tool and called none. |
| `trial-four-v4-130515` | PASS | 41 checks, 17 replies against a ceiling of 19. The orchestrator asked, waited, then handed the plan; the auditor sent the coder one request and checked the result against the plan. Each agent was given no tool and called none. |

Routing and privacy held in all four: every message reached the role its header names, the private marker stayed with the orchestrator, and the owner's state was unchanged.

**What the two failures were.** Neither is shown to come from this release's sentences.
- The task said "ask …, then hand …", which a reply holding both parts satisfies, and the relay delivers such a reply correctly. The four-agent run that qualified release v4 had run on a draft brief whose example spelled out "request, answer, then plan"; the brief released in v4 has a shorter example, and these were the first paid four-agent runs on it.
- The trial's agents had tools the launch line was thought to remove (relay failures R127 and R128; decision: trials-haiku-only, the v4.0.3 update).

The two passing runs ran after the trial tool was fixed: the launch line gives an agent no tool, the free probe and the checker prove it, and the four's task states the order and that the work is plain arithmetic. The pair ran before the four, so that the one four-agent run left in the cap was not spent finding out whether the tools were gone.

**What the passing runs do not show.** Whether an orchestrator on this brief hands a plan over early when a task leaves the order open: the task no longer leaves it open. An early plan is delivered correctly and its holder can wait (`PAIR-WAIT`), as the first run's auditor did.

## Note, 2026-12-19

Release v4.1.2 widens the reason to split: the auditor now splits for size or dependencies, and groups work into as few requests as the coder can handle reliably. A check after every step is still not asked ([relay-sizes-and-purpose](relay-sizes-and-purpose.md)). The duty line quoted above is the one v4.0.3 shipped.

## How to check

`tests/run.py protocol projection`; the live runs in `docs/verification.md`.
