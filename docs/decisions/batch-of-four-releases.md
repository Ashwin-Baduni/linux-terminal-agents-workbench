# Four releases built in one go and tested once, at the end

- Status: accepted
- Date: 2026-12-19
- Applies to: "Official release v4.0.8", "v4.0.9", "v4.1" and "v4.1.1"; the hand-over `.scratch/v4.1.1-batch-handover.md`
- Enforced by: review; `docs/verification.md` (the three earlier sections point to v4.1.1's)

## Decision

On 2026-12-19 the owner asked for four planned releases to be built in order and tested once, at the very end, not after each. He ended his working relay for it.

- **One local commit per release**, each named "Official release vX.Y.Z" with its own records, and one push of all four at the end.
- **While building:** the failing cases each plan asks for are written and run at their step, alone. No suite run, no wide run, no small Haiku trial and no install between releases.
- **Generated files:** the reference files and `docs/relay-texts.md` are rebuilt in each release, since the next builds on them. The views deck is rebuilt once, in v4.1.1.
- **At the end, once, on v4.1.1:** the tests for everything the four touched, selected against v4.0.7; the wide run and the release checks; one ticket of small Haiku trials covering the pair, the three, the four and the open-ended pair; one install.
- **Records:** the three earlier commits are made before the tests run, so their sections in `docs/verification.md` say "tested with the batch, see v4.1.1". v4.1.1's section holds the real counts for all four. A fix found at the end goes into the v4.1.1 commit, and its record says which release's code it touched.
- **A name:** "small Haiku trials" or "live relay tests", in place of "paid trials" and "paid runs", in everything new and in the documents these releases touch anyway. The trial tool's `--paid` switch keeps its name.

## Why

Four releases tested one by one would each need the machine quiet, a wide run, trials and an install. Built together, the owner ends his relays once, and after v4.1.1 a running relay keeps its release, so later installs need no quiet machine.

## Options considered

- **Chosen:** build all, test once, one push.
- **Rejected:** four single releases. The same tests would run four times, and the owner's relays would be ended four times.

## Consequences

A fault found at the end may lie in an earlier release's code, while that release's commit is already made. The fix goes into the v4.1.1 commit and is named there. The three earlier commits on `main` are not each tested on their own.

## How to check

`git log` shows four commits after v4.0.7; `docs/verification.md` holds the counts in v4.1.1's section.
