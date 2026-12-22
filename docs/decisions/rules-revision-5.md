# Rules revision 5: an exact correction settles the simple reply-and-wait draft

- Status: accepted
- Date: 2026-12-22
- Amends: [rules-revision-4](rules-revision-4.md) (the reply-and-wait refusal's words, and how its draft settles)
- Applies to: `payload/agents/lib/wb_relay/protocol/types.py` (`RULES = 5`, `Fault.about`, `Draft.conflict`), `state_io.py` (format 5; the new field left out of older dumps), `answers.py` (`closing_conflict`, `conflict_of`, `corrected_exactly`, `correction`), `recovery.py` (`hold`), `policy.py` (the settlement after a turn), `notes.py` (the note), `controls.py` (the reference sentence); `selection.py` (`V4_RULES = 5`), `dispatch.py`; the pair, the three and the four
- Enforced by: `tests/relay/protocol/test_revision5.py` (every shape: the pair's coder on a request, the researcher of the three and the four on a request, the plan holder on a plan's result), the twelve saved samples of revisions 1 to 4 in `tests/relay/protocol/test_revisions.py`, `QuestionsCheck` in `tests/qualification/test_check.py`, relay failures R201 and R209 to R211

## Decision

New relays of every shape save `v4_rules: 5` and state format 5. Relays saved under revisions 1 to 4 keep their rules, texts and actions byte for byte.

- **The hold keeps what it needs.** When a reply or a result is held because a wait in the same reply names the item it closes, the draft keeps the closer's kind, the item's number as it was resolved (also when it was inferred), the closer's words with their ends trimmed, and whether the draft is **simple**: the closer and the wait alone, the wait with no words of its own, no other part, no other fault, no text above the first header, and no other draft named. An empty retry keeps the first hold's details.
- **An exact correction settles a simple draft.** A later reply settles it as `resent` when all of these hold:
  - the turn was started by that draft's repair note, and it is the one repair note of the delivery;
  - the same author sends it;
  - the reply carries the same kind of closer, with the same number written out;
  - the body is identical once its ends are trimmed, with case and inner spacing kept;
  - the close really happened: the item went from open to answered and its message was queued.

  A late report, a progress update or a reply held by the loop check is not that. Other valid parts may come beside it, and any length counts, one character included.
- **No near-match test for a conflict draft.** A conflict draft that is not simple stays held until its author resends it with the draft line or drops it; the relay never sends its other parts on its own. Accept, cancel, a turn the person started, a reply that failed validation and the repair of another draft never settle one by themselves. Explicit draft lines stay legal where they were.
- **Every other draft** keeps the near-match test and its 8-character floor.
- **The note names the draft form first.** It begins "Start the correction with PAIR-DRAFT D1 on its own line, then --- on its own line", lists every linked draft, then gives both ways out with their real numbers: when finished, keep the closer and leave out the wait; when the job still runs, keep the numbered wait with its time and leave out the closer. It ends with where progress goes. The relay line under the note already says how to give the draft up, so the note does not repeat it.

## Why

In the three's small Haiku trial of v4.2.2 an agent was refused a reply and a wait on one request and resent its four-character reply plainly, as the old fix sentence said. The reply was delivered, but the draft stayed: the near-match test reads nothing under 8 characters, and the relay ended partial (R201).

## Options considered

- **Chosen:** settle only the simple conflict draft, and only by its exact correction. What the agent meant is then certain: the draft held nothing else.
- **Rejected:** dropping every held draft whose closer targets the item. A draft with other parts would lose them without a word.
- **Rejected:** lowering the 8-character floor for every draft. Short words match far too much.
- **Rejected:** a change inside revision 4. Whether a draft survives decides whether `PAIR-DONE` ends cleanly, so relays already running keep the rules they started with.

## Consequences

- A relay saved under revision 5 cannot be opened by a program from before v4.2.4: it refuses format 5, as it should.
- The reference files are installed outside the library generation that a running relay keeps. A relay still on revision 4 shows its members the new sentence that a plain resend settles such a draft. Under revision 4 that holds for replies of 8 characters or more; a shorter one stays held, as before (R211).
- The trial checker judges a resend by what happened to the draft: its state, one reply on its item and a clean end. Whether the agent used the draft line is a detail of its output.
