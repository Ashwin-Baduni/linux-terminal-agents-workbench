# A relay that comes back: a dead turn is remembered, Resume and Try again say what they did, clocks restart

- Status: accepted
- Date: 2026-12-19
- Applies to: `payload/agents/lib/wb_relay/protocol/comeback.py` (new), `recovery.py` (`interrupted`, `human_done`), `policy.py` (`pause`, `resume`, `retry`, `held_lifted`, `status`), `mail.py` (the resume remark, failures into the notes at a stop), `types.py` and `state_io.py` (`failures`, `resumes`); `runtime/adapter.py`, `delivery.py`, `status.py`, `strip.py`; `system.py` and `legacy/runtime.py` (date lines); `views.py`; `payload/workspace/menu.py`, `pickers.py`
- Enforced by: `tests/relay/protocol/test_comeback.py`, `tests/relay/runtime/test_comeback.py`, `test_try_again_stands_beside_pause_while_a_failed_turn_waits` in `tests/workspace/test_menu.py`

## Decision

One real relay of four, running for three days, met five faults: a turn that died on an error waiting cannot cure was never tried again, and Resume did not try it; Pause and Resume said nothing about what they did; the stalled-work clock ran through a pause and a closed Workspace; the log had no dates; a member busy at the start blocked the relay in silence. These are recovery fixes for every version 4 relay. No member's rights change, so there is no new revision of the rules.

- **A failure record, not a mark.** A turn that stops with no retry (a permanent error, or the waits ran out), and any turn a brief started before the relay runs, leaves one record per member: the delivery, the item, the error, what the delivery was for, when, and how often the same work failed. It must know whose work the dead turn was about: the auditor's turn that died had told it about the coder's #34, and plan 1's bare mark would have told the auditor "#34 is still yours".
- **Resume, or Try again, recovers it.** In a paused relay Resume does it; in a running one a "Try again: coder, auditor" row stands beside Pause in both menus and the controls picker, and `agent-pair resume` reaches the same control. What is queued is decided from the state then: the reconcile note for the item's holder; a fresh escalation, with its own footer, for a lead told about another member's item; the generic "Your last turn stopped on an error" note when no item was named; nothing, and the record cleared, when the item has closed or the delivery was a withdrawal or a checkpoint. Before the relay runs, a member whose brief turn failed, was interrupted or was lost in a reopen gets its setup text again, once (`brief_again`, human). The end of the person's own turn with that member uses the same rule. While that turn is open, its recovery waits for it.
- **The record is not a question, a timer or a pause.** The relay keeps running, the ladder treats the item as before, and with open work it may still stop the relay as stuck. A stop puts an unrecovered failure into the person's notes.
- **Pause and Resume say what they did, action first:** "Paused · checkpoint queued for the coder", "Paused · nobody was in a turn", "Resumed · recovery queued for the auditor", "Resumed · no messages queued", "Trying again · recovery queued for the coder". "Resumed" is green. The review kept it as ordinary text; the owner asked on 2026-12-19 why it was white beside the amber "Paused", and green's written meaning is widened to "Finished, and a relay running again". One word from him turns it back.
- **One resume remark at a time,** matched by its pause's number, rendered when it is typed (so its list of held items is current) and dropped when nothing is held. Copies an older program saved as plain remarks are folded away.
- **The clocks start again on a real unpause,** also after a reopened Workspace: every incident's clock restarts with its rung and counts kept. A check-in or an escalation still queued from before carries old minutes, so it is dropped and its rung given back, and the idle reminder's quiet time starts again. A Try again in a running relay restarts only the incidents it recovered, and a recovery just queued gets its first interval, so the tick of the same step cannot stop the relay as stuck over it. Question expiry, wait alarms and job deadlines keep their clocks.
- **Dates.** A grey date line goes before a relay's first entry and wherever the day changes: on the strip, in `relay.ansi`, `relay.log` and `conversation.md` (`## 2026-12-19`). The time is read once per entry for the date and the clock. Each file keeps its own last day. Older lines without dates get none invented. This is the one change the legacy relays get.
- **A member busy at the start: the relay says so and waits.** After 20 seconds of real waiting it says, once: "Waiting for the researcher · pane looks busy. Let it finish or ask it to stop at a safe point. Its brief is waiting." The status keeps the reason (busy before the brief was sent, launching, brief sent and READY awaited, the start failed, the brief paused). A brief is never typed into a pane that shows a question.

## Rejected

- **Revision 3 for these fixes.** They change no member's rights.
- **Retrying a permanent error on a timer,** or pausing the whole relay when one member's turn dies.
- **Typing the brief into a busy member's running turn and counting the READY at that turn's end (plan 1's step 5b).** Three reasons. A READY at the end of that turn cannot show which input it answered: a private turn that ends "Ready for the next run" would join a member that never read the brief. The person's earlier input in that turn could reach the relay's files. Enter can land in a permission question that appeared after the busy check. Bringing a busy member in without the person is a separate design.
- **Reading replies given in the middle of a turn.**

## Saved relays and rollback

The record and the resume remarks are plain data at the top of the state, left out while empty. A program from v4.0.8 or earlier reads such a state and drops them at its next save, so the release is relay-compatible. A rollback while a failure waits loses its recovery. Failures from before the upgrade have no record, and the release does not claim to repair them.

## Not shown live

The small Haiku trials reach none of these paths: a dead turn recovered, the clocks after a Resume, midnight, a busy start and a reopen are shown offline only.
