# A relay ends in one reply when it can, and never on silence

- Status: accepted
- Date: 2026-12-14
- Applies to: `payload/agents/lib/wb_relay/protocol/finish.py` (new: `refusals`, `blockers`, `judge`, `check`, `hint`, `remind`), `requests.py` (`done`, the turn's messages), `effects.py` (`apply`, `cancel`, newer work), `policy.py` (the revision, `tick`), `recovery.py` (an interrupted top), `mail.py` (a reminder no longer due), `footer.py` (the hint), `notes.py` (the ending's texts), `registry.py` (the faults, PAIR-DONE's example and closing note), `controls.py` (file 4), `types.py` and `state_io.py` (the revision and its format); `runtime/adapter.py` (config and journal agree), `runtime/strip.py`; `dispatch.py` (an unknown revision refused); `lifecycle.py` and `selection.py` (`v4_rules`); `tools/trials/` (`pair-open-end`, the hint and ending checks); the role files, `docs/relay-texts.md`, `docs/workspace.md`
- Enforced by: `FinishV406`, `IdleReminder`, `SavedBeforeV406` and the updated `Closure`, `AnswerBeforeDone`, `DraftsAtDone` in `tests/relay/protocol/test_rules.py`; the PAIR-DONE examples in `test_registry.py`; `Crashes` in `tests/relay/runtime/test_crash.py`; `OtherRelays` in `test_shutdown.py`; `Version4Starts` in `tests/relay/selection/test_configs.py`; `test_9i`, `test_9j` in `tests/qualification/test_check.py` and the `pair-open-end` rehearsal in `test_harness.py`; the live trials

## Decision

1. **PAIR-DONE is judged last.** The whole reply is validated first: one invalid part leaves every requested effect unapplied. The valid other parts are applied once, in the same journal input, and the ending is judged against the state they leave. With nothing open the relay ends clean. Otherwise the top gets one list of what is open, by ids and roles, with what of its reply was applied, and only the ending waits.
2. **Two revisions of version 4's rules, one engine.** A relay started since this release saves `v4_rules: 2` in its config before setup, on every start and join path, and its journal saves its state in format 2, which the program of v4.0.4 and v4.0.5 refuses. A config or a state that names no revision runs revision 1. An unknown revision, or a config and a journal that disagree, is refused before anything is written. Both revisions get the loss fixes: the other parts applied, and the first summary carried through a confirmation and a bare second PAIR-DONE (an explicit new summary replaces it once). Old queued confirmations and committed outcomes stay as they were.
3. **Revision 2's changed rights and refusals.**
   - Beside one PAIR-DONE a reply may hold only the author's own draft drops, PAIR-ACCEPT, PAIR-CANCEL and PAIR-NOTE, each id acted on once. A draft named for anything but a drop, a second PAIR-DONE, PAIR-WAIT, PAIR-ASK, PAIR-STUCK and PAIR-NOTHING are refused, as anything that sends already was. A PAIR-DONE summary that happens to match never resolves a draft.
   - A clean end also waits for another member's live wait or retry, a withdrawal its holder has not finished reading, and a turn under way elsewhere. The top's own wait it gives up by ending. A request or plan withdrawn before it was typed is given up at once.
   - Mail from the human not yet read and a blocking question still open are never given up: the ending waits for the answer or the existing expiry. The top is told once, gets no repeated prompts while blocked, and gets one return to decide when they clear, on mail queued for it where there is some. Newer work from it, or its turn interrupted, cancels that return. An answer whose typing started no turn is shown to the person once with the manual End, and never typed again.
   - A confirmation counts only on the top's turn that the confirmation's own delivery started, and only for the blockers it listed: anything new gets a fresh list, and one confirmation stands at a time. A turn the human started never confirms.
4. **The hint.** Under an answer or a result to the top, when nothing else would stop a clean end, both shapes and both model variants get: "Check the result. If the whole job is finished, end the relay with PAIR-DONE. Otherwise continue the work." With the top's own drafts as the only obstacle, it also gets their real ids and the three lines that drop them and end, shown as lines. It is judged at typing time, leaving out the batch being delivered and the top's own waits. There is no hint while a question is open, during another member's wait, or while an ending is pending.
5. **The reminder, only with the PC shutdown on** (revision 2, a relay started without a task). Once all the work the top gave out has closed and the relay has been quiet five minutes, counted from the later of that and the switch going on, the top gets one note offering to finish, to continue, or to ask the human with PAIR-STUCK, with no invitation to stay silent. It comes once per group of the top's work, saved across a reload and the switch. Anything happening starts the quiet again, and a reminder no longer due when it would be typed is dropped. The strip says the PC waits for this relay. The stalled-work ladder, the unanswered question's rules and every shutdown gate stay as they were.
6. **Silence alone never ends a relay or lets the PC power off.** Nothing here ends a relay on its own; an ending always answers the top's PAIR-DONE.
7. **The person's copy of a note.** The journal holds every committed note once, replay included. The notes file is written after the journal's commit, so a crash between the two can leave a committed note out of Notes for you (relay failure R138). That gap is recorded, not closed.
8. **Downgrade.** Do not roll the workbench back to v4.0.5 or earlier while a relay started under revision 2 exists: the older program refuses its state, and its hooks would read the config as revision 1.

## Why

In the audit relay of 2026-12-14 the top dropped its last draft, every request was answered, nothing was waiting, and nobody ended the relay: the human did, eight minutes later. The coder's draft showed, on the released code, that a draft drop beside PAIR-DONE was lost, a note beside it was lost, an acceptance beside it was discarded and the end marked partial, a cancellation could drop the worker's stop notice, a bare second PAIR-DONE could give up a new answer from the human, and a quiet blank relay with the shutdown on held the PC on for eight simulated hours. The planning agent and the coder settled the design in three papers (`.scratch/v4.0.5-codex-draft.md`, `-claude-challenge.md`, `-codex-reply.md`); the plan's review is `.scratch/v4.0.5-plan-review.md`.

## Options considered

- **Chosen:** one engine with a saved revision; the loss fixes for every version 4 relay; the changed rights for new relays only.
- **Rejected:** one fix for every relay. A relay started earlier was promised that a repeated PAIR-DONE may give up an unread answer from the human (relay-protocol-4), and its queued confirmation says so.
- **Rejected:** a second engine or a new protocol number.
- **Rejected:** an idle reminder with the shutdown off. Someone is at the desk; the hint and a one-reply finish cover that, and the person can end the relay.
- **Rejected:** a reminder that offers PAIR-NOTHING. It would buy the night it is there to end.
- **Rejected:** the farewell as the withdrawal's only delivery. A pane can be gone before it, and a queued farewell can sit behind a running edit.
- **Rejected:** scripts that tell a model to make a mistake, to trial the confirmation or the one-reply drop (see the exception below).

## The exception to the live-trial rule

Verified offline only, under a named exception: the confirmation's wording and the one-reply drop. Neither can be scripted without telling a model to make a mistake. The hint is trialled in the pair and the four, and the reminder or the hint by `pair-open-end`.

## Trials

Three paid runs on 2026-12-14, Claude Haiku 5.5 at low effort in every role, on this release's final candidate and one ticket, with no relay of the owner's running. Each passed on its first attempt; the cap was 2 attempts each. 32 replies in all.

| Run | Verdict | What happened |
|---|---|---|
| `trial-pair-v4-190154` | PASS | 29 checks, 7 replies. The coder got both asks in one request and wrote `Code word: Zelbranthic`, which reached the human and no agent; the hint reached the orchestrator with the reply; a clean end. |
| `trial-four-v4-190228` | PASS | 43 checks, 17 replies. The orchestrator got the hint with the researcher's answer and went on to the plan, as the job needed; the auditor sent the coder one request and checked the result; the hint came again with the result, and the orchestrator ended clean. |
| `trial-pair-open-end-v4-190327` | PASS | 28 checks, 8 replies. A blank start, the run's own shutdown on; the human asked for a number and said nothing about ending. The orchestrator ended the relay after the coder's reply, **on the hint, with no reminder**: "The job was just this one calculation, so it's finished." The run's shutdown was switched off again; its power-off trap was never reached. |

In all three every message reached the role its header names, each agent was given no tool and called none, and the owner's state was unchanged.

**What the runs do not show.** The reminder was not needed live: `pair-open-end` ended on the hint, so the reminder is verified offline only (`IdleReminder`). The confirmation's wording and the one-reply drop are verified offline only, under the exception above. No paid run met a pending ending or its return.

## Left for later

- The deck's two diagrams still point at v4.0.5's lines (`ad5a3e2`): Archify checks a span against a committed revision, so this release's own lines can be pinned only once it is committed.
- Whether a top answers the reminder as asked: no live run has needed it yet.

## How to check

`tests/run.py protocol relay-runtime selection qualification`; the live runs in `docs/verification.md`.
