# Relay protocol version 4: one engine and one set of words for both shapes, every input applied once

- Status: accepted; amended by [rules-revision-3](rules-revision-3.md) for new relays (READY joins only as the end of the turn the brief started)
- Date: 2026-12-13
- Applies to: `payload/agents/lib/wb_relay/protocol/` (the rules, words, grammar, texts and saved state), `runtime/journal.py`, `runtime/delivery.py`, `runtime/turns.py`, the urgent handover in `legacy/hooks.py` (`hand_urgent`), the Workspace hook's turn and session ids, `templates/memory/relay-controls/v4/`
- Enforced by: `tests/run.py protocol relay-runtime conformance`; review

## Decision

**One engine.** The protocol is pure rules over a validated topology: the pair, the four, and a synthetic `lead-worker-checker` used only in tests. Only `topology.py` names a role. Every word is defined once in `registry.py`, with who may use it, and the grammar, briefs, relay lines and reference files are written from there.

**The words.** Both shapes use the addressed words: `PAIR-REQUEST`, `PAIR-REPLY`, `PAIR-FYI`, `PAIR-NOW`, `PAIR-ACCEPT`, `PAIR-CANCEL`, `PAIR-NOTHING`, `PAIR-NOTE`, `PAIR-ASK`, `PAIR-STUCK`, `PAIR-WAIT`, `PAIR-DONE` and `PAIR-DRAFT`, with `PAIR-PAUSE` typed by the human. `PAIR-HANDOFF` and `PAIR-RESULT` exist only where a topology has a planner. For the pair this means: work for the coder goes under `PAIR-REQUEST coder`, and the coder answers `PAIR-REPLY #N`. `PAIR-SEND` is retired and refused with the word to use, `PAIR-FYI <partner>`; so are `PAIR-TO`, `PAIR-BLOCKED` and `PAIR-CONSULT`.

**The journal.** `<relay>/journal-v4.db`, never `journal.db`, so no version 3 reader opens it. One SQLite transaction per input holds its identity, the protocol state after it, the delivery attempts it changed and its outcome. An input applied again gets its saved outcome and changes nothing. One relay process at a time holds the journal's lock. An input's identity comes from the provider's session and turn or prompt id. With neither, it is the hook's own timestamp, and a copy of an event with a fresh time is caught by the turn it repeats.

**Delivery and turn identity.**
- A message counts as received only when a turn's prompt carries its exact typed text. An empty prompt is never a receipt.
- The intent (delivery, receiver, messages, the digest of the exact text) is saved before anything is typed, and the text is typed once. Version 4 never presses Enter a second time: a dropped Enter leaves the delivery uncertain, and its lead (the human, for the top) is told.
- A delivery that started no turn is uncertain. It is never typed again, and it does not block the inbox.
- After a reopen nothing is typed until Resume.
- The Codex watcher keeps the real turn id on start and stop, the Workspace hook writes `turn_id` and the session id, and a Claude prompt id binds the delivery it carried. A turn settles only the delivery that started it.

**The human types during a relay turn.**
- What the human types is always taken, and it starts the human's own turn.
- A delivery whose own turn had started is interrupted, never settled by the human's turn, and raised again by its number after it.
- A delivery typed whose turn never started stays uncertain: it is never retyped, and the lead is told.
- Only the parts the agent addressed on purpose and the top's `PAIR-DONE` leave the human's turn.

**READY.** A reply to the setup brief joins only if it starts with READY. Otherwise the member is asked again, up to 3 times; after that only the human is told.

**DONE.** The top's `PAIR-DONE` closes the task. It asks for confirmation first while a reply or result is still unread, and lists it. Whenever the relay stops, what is left goes into the human's notes first.

**PAIR-NOW, both shapes.** An urgent message is handed into a running turn only when that turn is positively the relay's, with a single claimed attempt. Otherwise it goes first in the next safe delivery. The version 4 hook hands the text over first and marks it read after, so a hook stopped in between leaves it uncertain. Older relays keep the old order.

**PAIR-DRAFT.** A reply the relay held is a draft with an id. It stays held until it is resent (the corrected reply to its repair note, or `PAIR-DRAFT D3` on a fixed reply) or dropped (`PAIR-DRAFT D3 drop`). An unrelated send resolves nothing.

**12 words.** Text with no header from a role that leads others reaches nobody. Above 12 words (`LOOSE_WORDS`) that role is also asked who it was for, with a draft to send it on as it is. So 12 words against 13 changes only the repair prompt.

## Why

The two shapes had drifted into two engines with different words and different robustness (relay failures R1 and R2). The pair kept no journal, so a message could be lost in a crash or applied twice (R31, R32), and a delivery whose receipt was unsure was typed again on Resume (R55). The conformance suite recorded 13 known faults of the legacy engines, found by the relay audit of 2026-12-12. The owner's rule is that it is one relay either way ([one-relay-two-shapes](one-relay-two-shapes.md)).

## Options considered

- **Chosen:** one pure protocol over topologies, a journal per relay, receipts by exact text, every message typed once.
- **Rejected:** fixing the legacy pair and the version 3 four side by side. Two engines kept in step by discipline is what failed before.
- **Rejected:** a second Enter, or a retype after a timeout or a reopen. The relay cannot tell a lost Enter from a turn it did not see start, so the same message could arrive twice.
- **Rejected:** keeping `PAIR-SEND` for the pair. It is a second way to forward a reply; `PAIR-FYI` already does it, in both shapes.

## Consequences

- A pair started under version 4 teaches its agents the new words. Saved pairs keep theirs.
- The plan words stay the four's named exception: the pair has no planner (one-relay-two-shapes).
- Agents see new relay texts: the READY reminder, the cleared brief, the urgent line, the note of what was left at the end, and the confirmation before DONE that lists unread mail. [relay-texts.md](../relay-texts.md) is built from the legacy texts; the version 4 texts join it at the default switch (v3.0.7).
- A hook on a version 4 relay takes about 9 ms more, warm, to import the protocol. Legacy hooks gain no import.
- The quiet ladder's last rung is a decision of its own: [ladder-last-rung](ladder-last-rung.md).

## How to check

`tests/run.py protocol relay-runtime conformance`. In `tests/relay/protocol/test_rules.py`: the twelve-word threshold, the human's turn, READY, DONE, PAIR-NOW and the draft tests. In `tests/relay/runtime/`: the journal, delivery, crash and urgent tests. `python3 tests/relay/conformance/test_conformance.py --show NAME` shows what each engine did in one scenario.

## Update, release v3.0.6, after the first review

These rules are added; where they differ from the text above, they replace it.

**Turn attribution and receipt.**
- Each user input of a turn is processed in order. A Codex turn first seen complete is read input by input: the first starts the turn and every other was added to it, so a turn with the human's words added is the human's.
- Only the delivery itself is a receipt: a turn's prompt must be the typed text and nothing else, spacing and Claude Code's paste wrapper aside. A prompt that holds the delivery among other words is the human's turn and settles nothing.
- Each identity is compared in its own namespace: the session with the session, the turn id (Codex) with the turn id, the prompt id (Claude) with the prompt id. A turn end that disagrees on any identity both carry is not the open turn's end. Real Claude hooks carry `prompt_id` on SessionStart, UserPromptSubmit, Stop and StopFailure, so for Claude a delivery's settlement is bound by prompt id.
- An end that ties to the open relay turn only by its session, while an earlier turn of that session that ended unseen may still send its end, is ambiguous. It is left unapplied, never guessed, so it cannot settle the delivery (see the second review's update below).
- The conversation a crash restart resumes is updated only from an event that was applied, never from a stale one.

**PAIR-NOW.** An urgent offer is bound to the turn it is typed into: its session and its turn id or prompt id are written beside the text. Only a tool hook of that same turn can claim it. A heartbeat never claims (the OpenCode plugin marks its heartbeats), and a turn that no id names gets no offer: the message goes first in that member's next delivery.

**Codex submission.** A joined Codex gets a delivery through its own queue. The relay falls back to pasting only on a definite refusal, a queue that cannot even be started. Any other answer, a failure or a timeout, may follow a submission, so the text is never pasted on top: the delivery is uncertain until a turn proves it arrived.

**DONE.** It counts every message from an agent or the human that has not reached its receiver: answers, replies, results, FYIs and the task. The relay's own notes do not count. While one is waiting, DONE asks first and names it (for example "Not read yet: answer from the human for the coder"). DONE again is the explicit decision to end as partial, and the notes at the end list that mail as never read, without its words.

**A brief that does not arrive.** A brief that started no turn is sent once more. If that is missed too, the member is `brief-paused`: the strip shows a problem, the relay border reads Unreachable, a desktop notice says so, and nothing more is typed to that member while the others' mail moves. Typing resumes when the member answers READY on its own, when the human writes to it, or when the human presses Resume, which sends the brief again. `Relay.status()` lists `brief_paused`, and the count survives a reopen.

Checked by `tests/relay/runtime/test_review.py` (`PrivateCodexReply`, `StrictReceipt`, `LateEnds`, `CodexQueue`, `BriefLimit`, `SettledBy`), `Bound` in `test_urgent.py`, the binding tests in `test_hooks.py`, and `AnswerBeforeDone` and the brief tests in `tests/relay/protocol/test_rules.py`.

## Update, release v3.0.6, after the second review

These rules are added; where they differ from the text above, they replace it.

- **Codex inputs by origin.** Every input added to a Codex turn reaches version 4 as `UserPromptAdded` with its position among the turn's inputs, even an image with no text. So any input from the human makes the turn private. A steer the relay itself typed (`PAIR-NOW`) is recognised as the relay's when Codex lists it as an input, and does not make the turn the human's.
- **Ends that cannot be placed.** An end that names only the session, while an earlier turn of that session closed unseen may still send its end, is never applied and never uses up that earlier turn. There is no time window: how late an end can arrive is not known. Once more distinct such ends have come than there are earlier turns, every one of them has ended, the open turn included, so the open turn is closed as interrupted and never settled. A turn ended by its own Interrupt is not kept as one that may still end.
- **Old sessions.** A delayed `SessionEnd` from an older conversation is ignored: it no longer replaces the conversation a restart resumes, or marks the member as quitting.
- **Exact receipt.** Every character counts. Only an outer paste wrapper and spacing may differ, so a prompt `x < y` does not confirm a delivery `x > y`.
- **Urgent binding.** An urgent offer and the tool call that claims it need the same session, at least one matching id (turn id or prompt id), and no id that both carry and that differs.
- **The queue fallback.** When Codex's queue cannot even be launched, version 4 pastes through its own paste-only step, never a second call of the queue.
- **DONE counts held mail too.** Mail the loop check holds counts as unread: an unnumbered `PAIR-FYI` held that way makes DONE ask first. Held mail about an item still open is named once, as that item. One rule, `types.stranded`, serves both DONE and the notes at the end.
- **Known cost.** With a provider that sends no turn or prompt ids (OpenCode today), a turn that ended unseen keeps that session's later relay turns unsettled. Each is closed after 300 seconds of still screen (`ENDED_SECONDS`), as interrupted and visible, never settled. Open for v3.0.7: the OpenCode plugin can send `prompt_id`, the id of the user message that starts each turn; the bridge already passes it.

Checked by `CodexInputs`, `StrictReceipt`, `LateEnds` and `CodexQueue` in `tests/relay/runtime/test_review.py`, `test_a_binding_needs_one_matching_id_and_no_contradiction` in `test_hooks.py`, and the held-mail DONE tests in `tests/relay/protocol/test_rules.py`.

## Update, release v3.0.6, after the third review

- **An input item with any part that is not text** (an image already attached in Codex's composer when a delivery is pasted) is never a receipt and never a steer echo; it makes the turn private.
- **More unseen turns than are kept.** A session in which more turns ended unseen than the runtime keeps stays marked unresolved, so a late end never answers the next request.
- **An old conversation's late `Stop`** is ignored like its `SessionEnd`, whether the present conversation is busy or idle: it never forwards words and never becomes the conversation a restart resumes.
- **A version 4 start never takes an idle shell** already in the window: its new member always gets a pane split for it (see v4-selection).

Checked by `test_the_delivery_with_an_image_in_the_same_input_is_no_receipt`, `test_a_steers_text_with_an_image_in_the_same_input_is_the_humans`, `test_more_unseen_turns_than_are_kept_never_let_a_late_end_answer_the_next_request` and `test_an_old_sessions_event_never_becomes_the_conversation_a_restart_resumes` in `tests/relay/runtime/test_review.py`.

## Update, release v3.0.7

- **READY under a header.** A reply to the brief that is READY alone under one relay header (a small model's `PAIR-REPLY #41` then `READY`) joins the relay. A reply with more words still does not (relay failure R105).
- **OpenCode turn identity.** The OpenCode plugin ties each turn to its user message (`parentID`) and sends that id as `prompt_id`, with its events in order, so an OpenCode member's turns are bound by prompt id like Claude's. An event without a known parent message is sent without one and stays uncertain. This closes the known cost above (relay failure R96).
- **Lost sessions and stale ends.** An unattributed end in a lost session is never applied, whether the member is idle or in a private turn (R98). Scheduled prompts and background tasks change only after an accepted end of the current conversation (R99).
