# Rules revision 3: an answer is about the item that started the turn

- Status: accepted
- Date: 2026-12-19
- Amends: [relay-protocol-4](relay-protocol-4.md), on READY. A paused brief no longer promises that a later READY rejoins.
- Applies to: `payload/agents/lib/wb_relay/protocol/answers.py` (new), `requests.py`, `policy.py`, `moves.py`, `registry.py` (`repair-number`), `types.py` (`RULES = 3`), `state_io.py` (format 3); `selection.py` (`V4_RULES = 3`), `dispatch.py`
- Enforced by: `StaleAnswers`, `DraftCorrection`, `ReadyJoinsOnlyItsOwnTurn`, `SavedRevisions` and `PlanWithNobodyUnder` in `tests/relay/protocol/test_three.py`, and the old reader's refusal of format 3 (`.scratch` check, recorded in `docs/verification.md`)

## Decision

One revision for new relays of every shape. New relays save `v4_rules: 3` and state format 3. A program that reads only revision 2 refuses format 3. Relays saved under revisions 1 and 2 keep their rules.

- **An answer that names no item** is about:
  1. the item the member named;
  2. else the item that started the turn, when it was given to this member, open or closed;
  3. else the member's only open item, but only for a turn no item started;
  4. else nothing, and an unclear reference needs a number.

  Then the existing checks run: a reply on a closed item is a late report, and a stale result is held for repair. A late answer to a cancelled request therefore never answers its replacement.
- **A progress note or a wait with no number, on a withdrawn assignment,** stays late. A wait asks for a number ("name the item you wait on"). A wait for the member's own job stays as it is.
- **A plan held by a member with nobody under it** (the three's coder): plain text on it is progress and leaves it open. Only a valid `PAIR-RESULT` completes it.
- **A held draft's correction never closes work by inference.** Take a repair turn whose delivery also brought new work, a request, a plan or a withdrawal. There, an answer with no item named is held, the draft and the new item both stay open, and the member is told to name the item or drop the draft (fault `repair-number`). A repair that comes alone keeps the older rule. This narrowing is the builder's: plan 2 says "on a repair turn". Holding every unnumbered correction would have changed the repair of a lone draft that revisions 1 and 2 teach, and the stale-answer risk exists only when other work came in the same delivery.
- **READY joins a member only as the end of the turn its brief started.** A late READY from an old turn joins nobody. When the last re-ask is used up, the member is paused for typing and shows as resumable, and Resume sends its setup again (v4.0.9's path). The spelling tolerance, the launch handshake, the tracked re-ask, the person's Resume and what happens after a compaction or a clear all stay.

## Rejected

- **Changing relays already saved.** Their agents were taught the older rules.
- **Putting READY into v4.0.9,** which owns delivery and Resume, not which turn joins.

## Saved relays and rollback

Format 3 is refused by v4.0.9 and earlier, with "update the program". A rollback while a revision 3 relay runs cannot read it. Format 1 and 2 relays are read and saved as before.
