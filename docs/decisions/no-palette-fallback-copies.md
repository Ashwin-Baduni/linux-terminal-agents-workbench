# Code that can import the palette keeps no fallback copy of it

- Status: accepted
- Date: 2026-12-13
- Applies to: every program that shows colour and can import `payload/workspace/palette.py`. Known debt: `payload/agents/lib/wb_relay/views.py` and `docs/media/make_demos.py`.
- Enforced by: `scripts/check-colours.py` (a colour literal outside the palette fails unless `manifests/standards-allowlist.toml` declares it), `tests/run.py palette`, review

## Decision

A program that can import the palette paints only through it. It keeps no second table of colours "in case the palette is missing", and no painter of its own. A tool that must run without the workspace component (`agent-budget`, `ai-memory`) prints plain text when the palette is missing. It never prints colours of its own.

## Why

A fallback table is a copy, and copies drift: a colour changed in the palette would stay old wherever a copy was used. That is the problem `one-palette` exists to remove. The workspace component ships `palette.py` next to every program that can import it, so the "missing palette" case a copy guards against does not arise for them.

## Options considered

- **Chosen:** no copies where the palette can be imported; plain text where it cannot. One source; a missing palette is visible, never silently different.
- **Rejected:** keep each copy with a test that compares it to the palette. That still leaves two places to change, and a test per copy, for a case that does not occur.
- **Rejected:** copy the palette into each package at build time. It hides the copy rather than removing it.

## Consequences

- Existing copies are recorded as debt in `manifests/standards-allowlist.toml` (`kind = "baseline"`). Each is removed when its file is next changed for colour: the relay's `views.py` (its fallback colours, `LABEL_COLOURS` and its own `paint()`) and the demo generator.
- New code adds no copy. A colour it needs and the palette lacks becomes a palette entry first (`one-palette`).

## How to check

`scripts/check-colours.py` and `scripts/check-colours.py --self-test`; `tests/run.py palette`. In review, look for a dictionary of colours, or an escape sequence built by hand, in any file that imports or could import `palette`.
