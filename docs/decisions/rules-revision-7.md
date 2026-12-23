# Rules revision 7: ten-minute questions, what was never answered, mail that waits, and a header written wrong

- Status: accepted
- Date: 2026-12-23
- Amends: [rules-revision-4](rules-revision-4.md) (the question's clock, its record and notes), [rules-revision-6](rules-revision-6.md) (what is held), [mail-that-waits-is-shown](mail-that-waits-is-shown.md)
- Applies to: `payload/agents/lib/wb_relay/protocol/` (`types.py`, `RULES = 7`; `state_io.py`, format 7; `questions.py`, `ledger.py`, new; `grammar.py`, `requests.py`, `answers.py`, `mail.py`, `moves.py`, `footer.py`, `notes.py`, `effects.py`, `registry.py`), `runtime/` (`record.py`, `delivery.py`, `adapter.py`, `status.py`), `legacy/runtime.py` (the last look), `selection.py` (`V4_RULES = 7`), `dispatch.py`, `payload/workspace/menu.py` (the Questions list); the pair, the three and the four
- Enforced by: `tests/relay/protocol/test_revision7.py` (every shape), `tests/relay/runtime/test_unanswered.py`, eighteen saved samples of revisions 1 to 6 in `tests/relay/protocol/test_revisions.py`, `tests/workspace/test_menu.py`, relay failures R225 to R228

## Decision

New relays of every shape save `v4_rules: 7` and state format 7. Relays saved under revisions 1 to 6 keep their rules, texts and actions byte for byte. No state field is added.

- **An ordinary question waits 10 minutes** of the relay's running time, and its timeout notice names that limit. A blocking question (`PAIR-STUCK`) keeps its own rules and never times out into a guess. The other clocks are as they were: a top that asks and then does nothing is checked on at five minutes and at ten, as the question times out, and the relay stops at fifteen with the question in the notes.
- **Unanswered stays shown.** A question settled after its time ran out reads **Unanswered**, with what its asker decided. An answer sent late and before the settlement wins and reads **Answered**; after the settlement an answer by number is refused.
- **A relay that ends names what was never answered.** Each open or timed-out question goes to the notes for the human, once, however the relay ends: finished, partial, stuck, stopped by hand, an agent that left or crashed, a closed pane, a shell found before typing. The runtime takes one last look before the farewell, because several of these never reach the protocol. The note does not say the asker heard of a timeout.
- **A sender hears that its mail still waits.** On the action line of a delivery it gets anyway, one sentence says how many of its own ordinary messages were still queued for a member when the delivery was prepared, and how long the oldest had waited behind that member's one running turn, past five minutes. It is left out whenever the overlap is not certain: after a pause, a hold or a restart it counts from there, and a turn the human took over does not count. No new message, wake, timer or saved state.
- **A header written wrong is held.** A line that begins with upper-case `PAIR-` and a word, at a place a part can start (first, after a `---` line, after a part that takes no text), is no longer prose when it has one to three words the header cannot take, or a receiver or number among them. The whole reply is held and the repair note gives the form to send. On `PAIR-HANDOFF`, `PAIR-RESULT` and `PAIR-REPLY`, naming the member the part goes to anyway is read as if the name were not there; another member is a fault, and a name never chooses between two items. In a turn the person started nothing is held; the strip says a part was not valid, without quoting it.
- **A confirmation says what did not go out.** When a second plan needs confirming, the note says that no part of that reply was sent.

## Why

The owner asked on 2026-12-23 that a question wait 10 minutes and that the list show what was not answered, and on 2026-12-20 that a sender know its message still waits. In 1,868 finished replies of 15 real version 4 relays, 12 parts were lost with nobody told, all behind a short header written wrong; one of them was a whole plan.

## Options considered

- **Chosen:** hold the whole reply on a header written wrong, at any place a part can start.
- **Rejected:** a warning about text above the first header. On the same replies it would have fired 123 times on ordinary introductions and found nothing more.
- **Rejected:** guessing the receiver a header left out and sending the rest. A wrong guess reaches the wrong agent and cannot be taken back.
- **Rejected:** forwarding a waiting message into the running turn by itself. Of 23 long-waiting corrections none matched a turn formally bound to its item; urgency stays the sender's choice (`PAIR-NOW`).
- **Rejected:** a change inside revision 6. It changes which replies are delivered, so running relays keep the rules they started with.

## Consequences

- A relay saved under revision 7 cannot be opened by a program from before this release: it refuses format 7, as it should.
- A short sentence such as `PAIR-NOTE is optional`, written where a header would stand, is held once and corrected. That costs a turn in a rare case.
- A valid part beside a bad header now waits for the correction.
- The hint is a fact about the moment the delivery was prepared. The guard can hold a delivery, so the message may have been read by the time the sender sees it.
