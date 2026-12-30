# Rules revision 6: only received work can be closed without naming it

- Status: accepted
- Amended by: [rules-revision-10](rules-revision-10.md) for an explicit note in a turn the person started
- Date: 2026-12-23
- Amends: [rules-revision-3](rules-revision-3.md) (what an unnumbered answer is about), [rules-revision-4](rules-revision-4.md) (a wait), [explicit-answers-v4](explicit-answers-v4.md)
- Applies to: `payload/agents/lib/wb_relay/protocol/` (`receipt.py`, new; `types.py`, `RULES = 6`; `state_io.py`, format 6; `requests.py`, `answers.py`, `mail.py`, `moves.py`, `effects.py`, `recovery.py`, `footer.py`, `policy.py`, `notes.py`, `grammar.py`, `registry.py`), `legacy/hooks.py`, `guard.py`, `selection.py` (`V4_RULES = 6`), `dispatch.py`; the pair, the three and the four
- Enforced by: `tests/relay/protocol/test_revision6.py` (every shape), fifteen saved samples of revisions 1 to 5 in `tests/relay/protocol/test_revisions.py`, `tests/relay/runtime/test_guard.py`, `tests/relay/runtime/test_hooks.py`, relay failures R215 and R220 to R224

## Decision

New relays of every shape save `v4_rules: 6` and state format 6. Relays saved under revisions 1 to 5 keep their rules, texts and actions byte for byte.

**Received** means that a turn started with the message that gave the work, or with its full restatement after a cleared conversation. A check-in, a number on the strip or in a reminder, and a turn that only touches the item are no receipt.

- **A part that names no number** closes or reports work only once it was received: a progress update, a reply, a result, a worker's plain text, an unnumbered wait, and the parent of new work. Uniqueness is judged first and receipt second: two candidates never become one because one of them had not arrived. The turn's own item decides first, and new work never moves to another item in its place.
- **A part that names a number** is refused only while the work has certainly not been typed (queued, or held before typing). Once it was typed, also when its arrival is uncertain, the holder may answer, report and wait on it by number, as before: nobody can know the number without having seen it, except by a guess.
- **Nothing is typed twice.** Work whose arrival is uncertain keeps the behaviour it had: it is not typed again, and the lead is told and can ask or send it again.
- **After a cleared conversation,** work still on its way arrives once, by its own message. Work already received or typed is restated in full, and a turn that starts with that restatement is its receipt.
- **Cancelling, replacing and accepting** reach a holder that has received the work, also when it received it as a restatement.
- **A held draft** whose only content was one part about work that had not arrived is dropped by itself when that work closes (a wait, and a report on closed work, at once). A draft with another part, text above the first header or a second fault is its author's to resend or drop.
- **What the writer is told** names the work and says that it is still on its way, and what can be sent now. It never asks for a number that would be refused. Footers, the re-brief and the reminder after a compaction list received work apart from what is on its way, and give no example number.
- **The line under a message the person types** says what such a turn can do: "Answer and ask them here; this turn sets no wait and saves no ordinary note. To share news, use PAIR-FYI <partner>." While the relay is paused the second sentence is left out. A word that such a turn does not act on no longer fails the valid parts beside it, and the strip names the ignored words, never their text.
- **The task and an answer from the person** reach a member under the relay's own `[human → <role> · …]` envelope, and get no such line: they are not typed by hand.
- **`PAIR-ASK` with its question on the same line** is held. When that line was the whole reply, the note shows the corrected form with the draft's id; otherwise it asks for the complete corrected reply, so that nothing beside the question is left out. Only an unquoted header at the start of a reply or right after a separator counts; prose is never changed, and the colon form asks as before.
- **Codex's input box** is read as visible only when tmux's cursor flag is exactly `1`, before the paste and after it. This one is the guard's, not a rule's: it holds for every relay started from this release.

## Why

An agent could close or update work it had never been given: the number was inferred from the one open item, or the turn that answered had started with something else. The line under the person's messages claimed their answer stayed private although addressed parts leave such a turn. In small Haiku trials of 2026-12-22 a one-line `PAIR-ASK` was forwarded as prose and the person was never asked (R215).

## Options considered

- **Chosen:** receipt for implied matches, "certainly never typed" for explicit numbers, and no second copy of anything.
- **Rejected:** typing a second full copy of uncertain work (when its holder answers, when the relay ends, or in place of a check-in). It was built and reviewed, and the review reproduced seven defects, most of them from the second copy itself. It cost more rules than the case is worth.
- **Rejected:** refusing an explicit number until a turn is seen to start. A member whose turn start was missed could never answer, and nothing but the second copy opened that again.
- **Rejected:** a change inside revision 5. It changes which replies are delivered, so running relays keep the rules they started with.

## Consequences

- A relay saved under revision 6 cannot be opened by a program from before this release: it refuses format 6, as it should.
- Where the relay typed work and saw no turn start, an answer that names no number is held and asks for the number. That is one more round in a rare case.
- **Compared with real journals.** Seven journals of 2026-12-22 and 23 (revisions 4 and 5) were replayed decision by decision, under their own revision and under 6. 270 rebuilt decisions agree, 2 differ and none could not be judged. Both differences are implied matches on work that had not been typed yet, typed 0.1 and 2.9 seconds after the turn ended: an unnumbered progress update becomes general news, and a new request gets no parent. This compares decisions, not a live run.
