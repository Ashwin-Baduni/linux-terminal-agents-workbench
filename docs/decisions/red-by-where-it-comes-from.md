# The strip is red by where a line comes from

- Status: accepted
- Date: 2026-12-23
- Applies to: `payload/agents/lib/wb_relay/runtime/strip.py`, `payload/agents/lib/wb_relay/views.py`, `payload/agents/lib/wb_relay/runtime/timers.py`, `payload/agents/lib/wb_relay/legacy/runtime.py`
- Enforced by: `StripByOrigin` in `tests/relay/runtime/test_revision4.py`

## Decision

A strip line is red only where the person is needed or must check something. What an agent or the relay goes on with by itself is in the normal colour: a loop, a reply held by one, work reported to a lead, an error with a retry planned, an automatic restart, a frozen step being stopped, and a question whose time ran out. In that last line the one word **Unanswered** is red, as in the Questions box. A reason the person needs is in the readable words. A line says one thing.

## Why

Many lines were red although nothing was asked of the person: a member being told about a loop, a retry already planned, a question the asker was told to go on without. When much is red, the lines that do need the person are lost among them.

## Options considered

- **Chosen:** the colour follows the event the line comes from, mapped in one place for version 4 relays.
- **Rejected:** colouring by the words of the line (a changed sentence would change its colour); changing the events themselves (the journal, the retries and the notifications stay as they are).

## Consequences

- The journal, the retry rules and desktop notifications do not change.
- A delivery that may not have arrived stays red, also where a lead is told: the line does not know which.
- A banner or answer box that cannot open stays red.
- "The question is still open" no longer prints the command line that answers it; **Question for you** on the strip does.
- A relay keeps the colours of the release it started with.

## How to check

The test above. A reviewer reads a relay's log after a loop and a timed-out question: both are in the normal colour, with **Unanswered** in red.
