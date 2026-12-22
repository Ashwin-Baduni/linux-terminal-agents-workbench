# Rules revision 4: an ordinary question times out, and its asker can settle it

- Status: accepted
- Date: 2026-12-21
- Amends: [explicit-answers-v4](explicit-answers-v4.md) (the menu's count and choice, the answer checked as it applies) and [wait-alarm-v4](wait-alarm-v4.md) (notes on the person's task count as its reports)
- Applies to: `payload/agents/lib/wb_relay/protocol/questions.py` (new), `types.py` (`RULES = 4`), `state_io.py` (format 4), `grammar.py`, `requests.py`, `answers.py`, `effects.py`, `unattended.py`, `policy.py`, `comeback.py`, `mail.py`, `notes.py`, `registry.py`, `controls.py`; `runtime/record.py` (new), `adapter.py`, `inbox.py`, `timers.py`, `status.py`, `strip.py`; `legacy/runtime.py` (the strip's link at the end); `cli.py` (`--expect-open`); `selection.py` (`V4_RULES = 4`), `dispatch.py`; `payload/workspace/menu.py`; the pair, the three and the four
- Enforced by: `tests/relay/protocol/test_revisions.py` (the saved samples of revisions 1 to 3, the clock, the notice, the settlement, the answer, the alarm, the held reply and wait), `tests/relay/runtime/test_revision4.py` (the runtime, the record, the notes across a crash, the strip's link in a private tmux server), `QuestionsByNumber` in `tests/workspace/test_menu.py`, relay failures R194 to R199, workspace failures W31 and W32

## Decision

One revision for new relays of every shape. New relays save `v4_rules: 4` and state format 4; relays saved under revisions 1 to 3 keep their rules, texts and actions, byte for byte.

- **An ordinary question (`PAIR-ASK`) waits 15 minutes of the relay's running time.** A pause, a Workspace that was closed and the time a crashed relay process was down do not count; a revive or a crash gives back at most one minute of waiting (a checkpoint each minute), never takes any. Then it times out: the strip says so, and its asker gets one notice that quotes the question, gives no permission and says how to record the choice. The notice is checked again when it is typed: dropped when the question was answered or settled first, held back while the asker is on a blocking question's notice. A blocking question (`PAIR-STUCK`) and its shutdown clock keep their own rules.
- **The asker settles its own ordinary question** with `PAIR-NOTE Q1` alone on its line and the reason below, open or timed out. The reason goes to the notes for the person. Near misses (`PAIR-NOTE Q 1`, `#1`, `Q1: reason`, `Q01`, …) are held with the exact form; another member's question, a blocking one, one already answered or settled, and one settled twice in a reply are refused. A turn the person started may settle; an unseen one may not.
- **A record of every question**, `questions.json` beside the relay's files, read-only, projected from the committed state, with its outcome: open, answered, timed out, settled by its asker, or left open at the end. Lines owed to the notes are reconciled by key, so a crash neither loses nor doubles one. At the end the strip keeps a read-only link to the relay's folder (`@relay_record`), trusted only while the folder's config names that pane as its strip; through it the menu only reads.
- **An answer by number is checked as it applies:** only an open or a timed-out question takes it (late), never a settled one or one in an ended relay. The answer box sends `--expect-open`, so a question that timed out while the box was open is not answered late by accident; the refused words are kept in the conversation. An ordinary Send never answers a timed-out question.
- **The menu shows the real count** of open questions and a step to choose among several, blocking first, each by its own number. The pair under the older rules and the four under version 2 have no question numbers and keep their one manual answer. The relay's own controls dialog (`agent-pair action`) keeps its separate manual form in this release.
- **The wait alarm on the person's task** counts a note its holder saved for the person as a report, and its words say no note was saved.
- **A reply and a wait on the same item** are held with what is wrong and how to fix it.

## Why

A question nobody saw stayed open for the whole night, and the asker could neither close it nor be told; the lists then counted it for ever. The older rules had a 15-minute limit. Agents also sent a reply and a wait on one item, which the relay refused without saying how to fix it.

## Options considered

- **Chosen:** a numbered note, `PAIR-NOTE Q1`: the fifteen words stay fifteen, and a note is what the reason is.
- **Rejected:** `PAIR-CANCEL` or `PAIR-ACCEPT` with a number. A lost "Q" would cancel or accept real work with the same number.
- **Rejected:** reading what the person typed into a pane as an answer. It would guess; answers stay explicit.
- **Rejected:** wall-clock time. A paused or closed relay would time its questions out while nobody could answer.

## Not built here

A window or banner that opens by itself, an answer box that watches its question while open, and a receipt when an agent takes a question (planned for v4.2.3 then, now v4.2.6).

## How to check

`tests/run.py protocol relay-runtime menu`, and the conformance suite for the older revisions. A reviewer checks that every new branch returns at once for a relay under revisions 1 to 3.

## Update 2026-12-22

Revision 5 replaces, for relays started from v4.2.4, the reply-and-wait refusal's words and how its draft settles: the note names the draft form first, and a plain, exact correction of the simple conflict settles the draft (decision: rules-revision-5). Relays under revision 4 keep the words and the test above.
