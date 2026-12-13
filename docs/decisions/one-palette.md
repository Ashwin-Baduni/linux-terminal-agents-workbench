# One palette defines every colour, and every word is painted by meaning

- Status: accepted
- Date: 2026-12-12
- Applies to: everything a person sees: the Workspace menus and dialogs, the relay strip, labels and views, terminal output of the shipped tools, the terminal and editor themes, the clipboard list, the README demos
- Enforced by: `scripts/check-colours.py`; `tests/workspace/test_palette.py` (painters, copies, buttons, ages); `tests/workspace/test_listbox.py`; review for meaning

## Decision

`payload/workspace/palette.py` is the only place a colour is defined, and each colour has one meaning. Programs import it and paint text with its painters (`pango()`, `tmux()`, `ansi()`, `terminal()`). These colour every role word, every "you" meaning the person, and every time, wherever text is shown. A file that cannot import Python holds a declared copy, which may use palette values only and is checked by a test.

## Why

The setup is read by colour: who is speaking, when, and whether something needs the person, at a glance and across several workspaces. Colours used to be written into each program by hand. Role words and times were coloured in some views and not in others. A time once showed in grey, and a question box put its time at the end, so the person had to read each line closely to see who said what and when. Every new menu or dialog had to be fixed by hand after the fact. Copies of the colours drifted apart. Some programs also kept fallback tables, and nothing checked those.

## Options considered

- **Chosen: one Python module with painters, declared copies, and checks.** Python code imports the module. tmux, GTK CSS and the terminal themes hold copies that a test compares with it, and a static check fails on any colour written anywhere else. New surfaces inherit the colours by calling a painter, so the colouring is not redone by hand each time.
- **Rejected: fix each surface by hand when the colour is noticed missing.** This is what happened before; every new view repeated the omission.
- **Rejected: a shared stylesheet only (CSS variables).** It cannot reach tmux formats, terminal escapes or the relay strip, which are most of the surfaces.
- **Rejected: a constant table copied into each program, with a test per copy.** Copies are the drift this decision removes. Where Python can import the module, a copy is debt (see [no-palette-fallback-copies](no-palette-fallback-copies.md)).

## Consequences

- A new meaning is added to `palette.py` first, with a colour not close in hue to an existing one. A colour is never given a second meaning, and a meaning never a second colour.
- Times are blue everywhere, even inside another colour. Red is kept for what needs the person, and grey for side remarks.
- A person at a terminal gets colour. Pipes, files, an agent's captured output and `NO_COLOR` stay plain.
- Some surfaces cannot be coloured: desktop notifications, window titles, text typed into an agent's chat, zenity drop-down forms. They are listed in `SUMMARY.md`. The Workspace's own dialog (`listbox.py`) replaced zenity wherever rows must be coloured.
- The allow-list records the existing debt: neutral greys the palette does not name (how to name them is still open), fallback copies in code, the demo generator's own table. It only goes down.

## How to check

`scripts/check-colours.py` (no literal outside the palette and its declared copies; copies and docs hold palette values only). `tests/run.py palette` (painters, escaping, each copy's meaning, buttons, ages, the own dialog on a virtual display). For a new surface, a test shows that a role word, "you" and a time in it are coloured. Review asks whether a new colour is a new meaning.
