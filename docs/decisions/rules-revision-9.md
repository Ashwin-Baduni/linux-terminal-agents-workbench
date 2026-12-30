# Rules revision 9: a lost brief comes back after your turn, a note on a closed item arrives, and a bare closing PAIR-NOTHING is dropped

- Status: accepted
- Amended by: [rules-revision-10](rules-revision-10.md) for queued headings and a sign-off after a wait
- Date: 2026-12-27
- Amends: [rules-revision-6](rules-revision-6.md) (what a number on a note may name)
- Applies to: `payload/agents/lib/wb_relay/protocol/` (`types.py`, `RULES = 9`; `state_io.py`, format 9; `comeback.py`, `policy.py`, `requests.py`, `notes.py`, `grammar.py`), `selection.py` (`V4_RULES = 9`), `dispatch.py`; the pair, the three and the four
- Enforced by: `tests/relay/protocol/test_revision9.py` and `FailedStart` in `tests/relay/runtime/test_comeback.py` (every shape), relay failures R234, R235 and R237

## Decision

New relays of every shape save `v4_rules: 9` and state format 9. Relays saved under revisions 1 to 8 keep their rules. No state field is added.

- **Talking to a member whose brief was lost sends the brief again.** Before the relay runs, a brief that reached no turn that ended is lost (its turn stopped on an error, or its delivery is uncertain). When your own turn with that member ends, the brief is queued again, once per turn. Try again pressed during such a turn waits for the turn to end and does the same. Nothing else of the turn moves, and READY still joins only as the end of the brief's own turn. A turn whose start the relay did not see sends nothing, because it may be the brief's own.
- **A note about a closed item arrives.** A `PAIR-FYI` or `PAIR-NOW` with the number of an item this member issued to that receiver is delivered when the item is already closed, under its number, saying that the item is closed and no reply is expected. It reopens nothing. A number that was never between the two is refused as before.
- **A bare `PAIR-NOTHING` closing a reply is dropped.** As the last line, below another part and with nothing under it, it is left out and the other parts go. With text under it, or between parts, it is a fault as before.

## Why

Met in use on 2026-12-27. Both briefs of a new relay failed with a sign-in error; after signing in, talking to the agents did nothing and the relay stayed in setup, although the strip had said that talking to them counts. A note sent about a request that had closed a moment earlier held the whole reply. A reply that ended with `PAIR-NOTHING` under a finished part was held whole and cost a second turn.

## Options considered

- **Chosen:** send the brief again at the end of your turn, and let the brief's own turn answer READY.
- **Rejected:** taking READY from your turn. A turn you take part in is private, and a word in it is not the member's answer to the relay.
- **Rejected:** sending the brief while your turn still runs. It would type into the conversation you are holding.
- **Rejected:** a change inside revision 8. It changes which replies are delivered and what is typed, so running relays keep the rules they started with.

## Consequences

- A relay saved under revision 9 cannot be opened by a program from before this release: it refuses format 9, as it should.
- If the sign-in still fails, the new brief fails the same way and the strip asks for you again. Nothing retries by itself.
- A brief that was typed together with your own words counts as lost too, so it can arrive twice. The second READY changes nothing.
- A note about a closed item costs its receiver a turn, as any note does.

## How to check

`tests/run.py protocol relay-runtime`.
