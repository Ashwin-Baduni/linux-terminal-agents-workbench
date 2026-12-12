# One role catalogue names every role, and the palette builds its role words from it

- Status: accepted
- Date: 2026-12-12
- Applies to: `payload/shared/roles.toml`, `payload/workspace/palette.py` and every surface its painters colour; the relay, menus and labels that name roles
- Enforced by: `tests/workspace/test_role_paint.py`; `tests/workspace/test_palette.py` `Agreement.test_the_pane_labels_use_the_role_colours`; review

## Decision

Write each role once, in `payload/shared/roles.toml`: a stable id, the name a label shows, its colour key in `palette.ROLE_COLOURS`, and its aliases, old stored ids, the person flag and exceptions. The palette's role matcher and `palette.ROLES` are built from it; no list of role words is written by hand in the palette. A catalogue the palette cannot use stops the palette's import with an `ImportError`.

## Why

The palette's colours lived in one dictionary and the words it coloured in a separate regex, so a role added to the dictionary stayed uncoloured until someone also edited the regex (round 1 audit, smaller defects). The relay, the menu, the pane labels and the relay's own strip painter each kept a list of their own. The owner's goal is consistency by construction: add a role or change a colour once, and every surface follows.

## Options considered

- **Chosen: a TOML catalogue beside the palette, read by it at import.** TOML is neutral: Python reads it with the standard library, and the relay can read it without importing a UI module. Installed beside `palette.py`, so every program that already loads the palette by path finds it with no new setting.
- **Rejected: role words as a second dictionary inside `palette.py`.** Fixes the regex but keeps the roles inside a colour module that the relay's protocol code should not need to import for ids and old names.
- **Rejected: colours in the catalogue.** Rule S3 keeps every colour in `palette.py`; the catalogue names a colour key instead.
- **Rejected: falling back to built-in roles when the catalogue is missing.** A fallback copy drifts (see `one-palette`); an `ImportError` leaves the text plain where callers guard the load.

## Consequences

- A new role needs a colour in `ROLE_COLOURS`, its catalogue entry, a label branch in `workspace.conf`, and (until the relay reads the catalogue) the relay's strip painter. The tests name each missing place.
- "human" is an alias of the person, as the relay strip already painted it; dialogs and menus now colour it too.
- `palette.role(word)` resolves an id, name, alias or old stored id (`top`) to a role. A pane name ("Agent 3") is never a role.

## How to check

`tests/run.py palette`: a made-up role added to a scratch copy of the catalogue, with its colour, is coloured by `marks()`, `pango()`, `tmux()`, `ansi()` and `terminal()`; every role the relay knows (pair, four, old ids) resolves; each role has one colour of its own, the same on every painter and on the relay strip.
