# Rules revision 11 — a lead that hands out work, comes back well and is never left silent

- Status: accepted
- Date: 2027-01-01
- Amends: [relay-finish-v4-0-6](relay-finish-v4-0-6.md) (the pending ending, the idle reminder, the final hint),
  [relay-sizes-and-purpose](relay-sizes-and-purpose.md) (a Codex orchestrator gets a duty line of its own)
- Applies to: the pair, the three and the four, protocol 4, rules and state format 11
- Enforced by: `LateFirstInput` in `tests/relay/runtime/test_codex.py`, `UnansweredEnding` in
  `tests/relay/protocol/test_rules.py`, `LeadComesBack` in `tests/relay/protocol/test_comeback.py`,
  `PairLead`, `ThreeLead` and `FourLead` in `tests/relay/runtime/test_revision11.py` and the reference file test in
  `tests/relay/protocol/test_controls.py` (R245 to R249)

## Decision

New relays use revision 11. Saved relays keep revisions 1 to 10 and behave as before.

- **A Codex turn whose text arrives late is the relay's own** when all of this holds: the turn began with no input
  listed, the delivery being typed then is still the one outstanding, the session and the turn are the same, the input
  is the turn's first, it carries nothing but text, and that text is exactly what the relay typed. In any doubt it is
  the person's, and so is every input after the first. A watcher started again reports the same late input as the
  turn's start; the same conditions apply to it.
- **An ending left undecided is asked about once more.** When the orchestrator's confirmation reached it, no decision
  came, and nothing has been open or running for five quiet minutes, one fresh confirmation follows, with the PC
  shutdown on or off. What stands in the way is worked out again and the summary is kept. A confirmation whose turn
  stopped on an error is asked again the same way.
- **Mail between agents that may not have arrived no longer keeps the relay silent.** It is listed as "May not have
  arrived" by the confirmation and by the idle reminder. Mail from the person and a blocking question still hold both.
- **An orchestrator that comes back from an error is told** which replies and results reached its stopped turns, which
  items are still open and with whom, and which of its partners have no open work. Ids and roles only. The words are
  worked out when they are typed. Other members get the note they always got.
- **A Codex orchestrator gets its own duty line.** Only when its configured agent is exactly `codex`: hand builds,
  tests and follow-up fixes out, tell the person at once when instructions conflict or block their goal, delegate the
  most useful work still allowed, check the whole task before `PAIR-DONE`. After a compaction its reminder adds one
  line. It is fixed when the relay starts. Every other agent keeps the duty line of revision 10, byte for byte.
- **For every orchestrator** the first reference file gets two short sections. "Giving out work" also says to tell the
  person early when a directive blocks an outcome they expect, to keep every gate and approval, and never to invent
  work. "Before you end" asks about the person's conditions for finishing. The line under a final result names the task
  and those conditions.

## Why

In real relays a Codex orchestrator's own assignment reply was read as the person's turn, so the wait in it was lost. A
lead that asked to end and then sent only a note was never asked again, and uncertain notes between agents kept every
reminder away. A lead back from a usage limit heard only to carry on, and built by itself while two members sat free.

Across 30 version 4 relays, with members busy, Codex orchestrators made 598 identifiable code-writing calls and Claude
orchestrators 18. Codex orchestrators do give work out at the start, so the fault is building beside the team. In one
night run the directive barred the result the person expected, and the orchestrator reported that 78 minutes later
without asking about it. How sure: high that Codex orchestrators build beside their team, moderate that wording helps,
low that the model alone is the cause.

## Options considered

- **Chosen** — bind a late input only on the exact conditions above. A guess would pass the person's words to another
  agent.
- **Rejected** — compare the text loosely (spacing, wrappers) or accept missing ids. Both widen what can be mistaken.
- **Rejected** — ask again until the lead decides, or end the relay by itself. A relay never ends on silence.
- **Rejected** — a minimum duration, a rule that members must be busy, or a deadline read from the person's words. The
  relay cannot know whether useful work is left.
- **Rejected** — name the conversation file in the recovery note. It holds private turns and answers to other members.
- **Rejected** — put the sentence about assignments in the brief. The brief has a word limit, so it is in the reference
  file.
- **Rejected** — a new duty line for every orchestrator. Claude orchestrators show little of the fault.
- **Rejected** — reference files per agent. One copy per shape is shared, and the brief carries the difference.

## Consequences

One known limit: a person who sends, as a turn's first input, an exact copy of the text the relay is typing at that
moment cannot be told apart from the relay.

Two more limits: a Codex orchestrator that is compacted and ends inside one turn never gets the added line, and its
reference file shows the duty line the other agents get. The brief of a Codex orchestrator of four with the largest
sandbox note is exactly at the word limit.

A confirmation that never started a turn is not asked again. An ending confirmed with uncertain mail between agents is
partial. A job an agent runs outside the relay's items is invisible, so the recovery note says "no open work", not
"idle". Older releases refuse format 11.

## What to measure on the next real Codex-led relay

Time to the first build assignment; who wrote each substantial change; whether the orchestrator built while the builder
was free; when a block was told to the person; whether the stopping conditions were kept. Take the separate line out
when comparable relays show no gain, or when a later Codex model no longer differs.

## First comparison, 2027-01-01

One run a side of a relay of three, the smallest Codex at low effort as orchestrator, offline but for the model calls.
On both sides it wrote a request for the researcher and a plan for the coder in progress messages of its turn, which
the relay does not read (R250), so nothing went out. With the old duty line it then did the work itself and ended; with
the new line it ended its turn on a bare `PAIR-WAIT`. Undecided: the loss is the same on both sides, so the duty line did
not cause it, and one run proves nothing.

In about 450 orchestrator turns of 13 real Codex-led relays no request or plan was lost this way. Notes for the person
were, in about one turn in five: they stay in the pane and never reach Notes. The next real Codex-led relay is the
measurement.

## How to check

Run `tests/run.py relay safety conformance legacy-split protocol relay-runtime selection`. The release trials run no
Codex member (decision: trials-haiku-only), so the late input is shown by offline tests only.
