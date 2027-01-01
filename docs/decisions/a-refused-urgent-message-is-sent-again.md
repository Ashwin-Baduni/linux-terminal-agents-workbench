# A refused urgent message is sent again, an unconfirmed one is not

- Status: accepted
- Date: 2027-01-01
- Applies to: `steer()` in `payload/agents/lib/wb_relay/shared/watch.py`, the urgent offer in `runtime/delivery.py`, the words of `protocol/recovery.py`
- Enforced by: `SteerAnswers` and `RefusedUrgent` in `tests/relay/runtime/test_codex.py`

## Decision

Putting a `PAIR-NOW` message into a running Codex turn has three outcomes. Taken: it is received. Refused: it is proven that Codex does not have the text, because nothing was sent, or Codex's reply to that request declines it with one of the errors its core gives before it queues the input. The message then waits and goes first in the next ordinary delivery, once; nothing more is steered into that turn, also after a restart of the relay. Unknown, which is everything else: as before, it is never sent again.

The four replies counted as a refusal are `no active turn to steer`, ``expected active turn id `…` but found `…` ``, `cannot steer a review turn` and `cannot steer a compact turn`, each with code -32600 and matched whole.

The journal records the outcome and a short reason, never the text. An unconfirmed urgent message is no longer said to have "started no turn": it joins a turn and starts none.

## Why

The two outcomes were one flag, so a message refused by a turn that had just ended was never delivered, and the relay later could not end cleanly.

The proof for the four replies is Codex 0.180.0's own source: its core decides each of them before it adds the input to the turn's queue (`steer_input` in `core/src/session/turn_input.rs`), and the app server words them (`turn_processor.rs`). The installed program was asked to steer an idle thread and answered with the first. The code -32600 alone proves nothing: a failure to apply settings after the input is queued answers with it too.

No new rules revision: the protocol's rule is unchanged, that mail the transport proves unread waits again, as an unclaimed Claude hook offer already does. No saved format changes; a relay that is running keeps its own release.

## Options considered

- **Chosen:** refuse only on proof, through the existing path that takes an offer back.
- **Rejected:** sending again after an unknown answer. Codex may have the text, and doing an urgent instruction twice is the worst outcome.
- **Rejected:** treating every error reply, or every -32600, as a refusal. One of them can follow acceptance.
- **Rejected:** guessing from how fast the reply came.

## Consequences

A Codex version that words a refusal differently falls back to unknown, which is the old behaviour. Check the four replies when Codex's steer changes.
