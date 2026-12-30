# Rules revision 10 — wait times, headings at delivery and notes for the person

- Status: accepted
- Date: 2026-12-30
- Amends: [rules-revision-6](rules-revision-6.md) (notes from the person's turns), [rules-revision-9](rules-revision-9.md) (closed items and a final sign-off)
- Applies to: the pair, the three and the four, protocol 4, rules and state format 10
- Enforced by: `tests/relay/protocol/test_revision10.py` and `tests/relay/runtime/test_revision10.py` (R138 and R239 to R244)

## Decision

New relays use revision 10. Saved relays keep revisions 1 to 9. No new protocol state field is needed.

- A wait can name a length or a local time, for example `PAIR-WAIT #3 16:20`. Only the time position is read.
  A colon introduces a reason. Without a time the estimate or 30 minutes still applies. A clock time means its
  next occurrence within four real hours, including across midnight or a clock change. Otherwise a time missed
  by at most ten minutes gets a one-minute wait. An impossible or ambiguous time, a tight range such as
  `20m-30m` or a number alone holds the reply and shows a length to send. A spaced dash can introduce a
  reason even if it starts with a count. A leading dash followed by a space, or the words `about`, `around`,
  `for` and `in`, can introduce a length. A bare final `PAIR-NOTHING` can follow a wait.
- The strip shows the item and when the wait ends. A wake for an item names its number.
- At dispatch the relay checks whether the item behind a queued update is still open. The heading the recipient
  sees is also the one recorded, even if the item changes later. This includes urgent updates.
- In a turn the person started and the running relay saw start, an explicit `PAIR-NOTE` saves its own part.
  A new note by the holder counts as a report on the person's task. Plain talk stays private, and a wait or
  question in that turn still does nothing. An unseen turn or a turn during a pause cannot save such a note.
- The runtime reconciles all committed notes against the notes file, including alarms and checkpoints. It
  uses a note's position or a question's key, counts identical entries and replaces the file atomically.

## Why

An agent can miss its next check when a time looks like a reason. A message can wait behind a turn that
closes its item. An agent following a person's request to save a note needs to know whether it was saved.
A crash could leave a note in the journal alone.

## Options considered

- **Chosen** — read a local clock in the time position. The runtime supplies the clock to the pure protocol.
- **Rejected** — refuse every clock time. An unambiguous wait would take another agent turn.
- **Rejected** — search a whole reason for numbers. An estimate inside the reason could move the wake.
- **Rejected** — save an explicit note but ignore it for the alarm. That could warn the person that no new
  note had been saved when one had just arrived.
- **Rejected** — append again on every restart. A crash after the append could double the note.

## Consequences

A clock time becomes a delay when the reply ends. Normal pause and reopen rules still apply.
Older releases refuse format 10. The runtime checks the file when another note is owed.
A wait for an agent's own job with no item still has no number.

## How to check

Run `tests/run.py protocol relay-runtime`. Check midnight and the two seasonal clock changes with the injected
clock, and interrupt a note write on both sides of the file update before reopening the relay.
