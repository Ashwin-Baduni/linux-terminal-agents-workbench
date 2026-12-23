# Colours and UI

A person reads this setup by colour: who said it, when, and whether it needs them, at a glance and across windows. That only works if a colour means one thing everywhere and every new surface uses the same meanings. Decision: [one-palette](../decisions/one-palette.md).

## The palette

`payload/workspace/palette.py` is the only place a colour is written for programs. The background is pure black and text is bold.

| Meaning | Name in `palette.py` | Colour |
|---|---|---|
| A clock time or a length of time (also Working and Active in labels) | `TIME` | `#89b4fa` blue |
| Orchestrator | `ROLE_COLOURS['orchestrator']` | `#cba6f7` purple |
| Researcher | `ROLE_COLOURS['researcher']` | `#6cf3dc` teal |
| Auditor | `ROLE_COLOURS['auditor']` | `#f5c451` gold |
| Coder | `ROLE_COLOURS['coder']` | `#ffa891` light coral |
| You, the person at the screen | `ROLE_COLOURS['you']` | `#ff91c8` rose |
| Finished, and a relay running again (Resumed) | `DONE` | `#a6e3a1` green |
| Needs you, a problem | `PROBLEM` | `#ff5555` red |
| Paused, the PC shutdown | `PAUSED` | `#f9e2af` pale amber |
| Words meant to be read | `READ` | `#ffffff` white |
| Ordinary text | `TEXT` | `#e4e4e4` |
| Side remarks only | `SIDE` | `#9698a8` grey |
| Faint edges | `EDGE` | `#2f2f2f` |
| Background | `BACKGROUND` | `#000000` |

The Workspaces list shows no role names, so its own meanings borrow role colours there, by name: `AGE_OLDER` (an age from a day on) is the coder's light coral, `PINNED` (the star in front of a pinned workspace) is the auditor's gold, and `BUTTON_COLOURS['pin']` (the edge of Pin and Unpin) is the orchestrator's purple. No new hue is added for them (decision: [workspaces-kept-and-pinned](../decisions/workspaces-kept-and-pinned.md)).

The terminal's 16 colours carry the same meanings (`palette.TERMINAL`), so any program that prints in colour agrees: red problem, green finished, yellow paused, blue time, magenta orchestrator, cyan researcher, bright red coder, bright yellow auditor, bright magenta you.

## The roles

Who the roles are is written once, in the role catalogue `payload/shared/roles.toml` (installed beside the palette as `~/.local/share/workspace/roles.toml`). Each entry has a stable `id` (what relay configs and journals store), a `name` (what a label shows), a `colour` key into `ROLE_COLOURS`, and optionally `aliases` (other spellings), `legacy` (ids older relay folders stored), `person` (the human) and `except` (phrases that start with its word but do not mean it, such as "your request"). A pane name such as "Agent 3" is never an alias.

The palette builds the words its painters colour from the catalogue: `palette.ROLES` maps each id to its colour, `palette.CATALOGUE` lists the roles and `palette.role(word)` finds one by id, name, alias or old id. No list of role words is written by hand anywhere else.

To add a role: give it a colour in `ROLE_COLOURS` (rule 4 below), add its entry to the catalogue, then run `tests/run.py palette`. Every painter colours it with no other edit. The tests then name each place that still needs the role: the tmux pane labels in `workspace.conf` and the relay's own strip painter. A catalogue the palette cannot use (a role without a colour, a word two roles claim) stops the palette's import with an `ImportError`, so a program that loads the palette carries on as it does without one, uncoloured, rather than colouring a word wrongly.

## Rules (pass or fail)

1. **No colour outside the palette.** Code never writes a colour literal: no hex, no escape, no RGB tuple, no named terminal colour. It imports `palette.py` or calls its painters. `scripts/check-colours.py` fails on any literal outside the palette and its declared copies.
2. **Copies are declared and hold palette values only.** A file that cannot import Python is a copy listed in `manifests/standards-allowlist.toml` as `kind = "copy"`: the tmux configs, the GTK stylesheet, the Ghostty, Claude Code, micro and Yazi themes, the Starship prompt, the clipboard stylesheet and the dock icon. Every colour in a copy must be one the palette defines, and `verified_by` names the tests that check the copy means the same thing (`tests/workspace/test_palette.py`, classes `Agreement` and `CopiesMeanTheSame`); the check fails when a named test does not exist, and reports a copy without one. Today's exceptions, mostly neutral greys the palette does not name, are pinned to their lines: `allow` on the copy's entry lists the exact text of each line. A finding on any other line fails, and so does a pin whose line no longer has one, so a fixed exception never makes room for a new one. `scripts/check-colours.py --pins PATH` prints a file's pins after a reviewed change.
3. **No fallback copies in code.** Code that can import the palette does not keep a second table "in case the palette is missing". The workspace component ships `palette.py`. A tool that can run without it prints plain text when it is missing, as `agent-budget` and `ai-memory` do. Today the relay (`payload/agents/lib/wb_relay/views.py`) and the demo generator `docs/media/make_demos.py` still keep tables of their own (`menu.py` dropped its own in v3.0.2 and takes its role names from the role catalogue); the allow-list counts them as debt (`kind = "baseline"`). Decision: [no-palette-fallback-copies](../decisions/no-palette-fallback-copies.md).
4. **One meaning per colour, one colour per meaning.** A new meaning gets a new palette entry first, with a comment that says what it means, chosen so it is not close in hue to an existing meaning. An existing meaning never gets a second colour. A colour is never reused for something else. Review checks this. The palette table in this file and in `docs/appearance.md` must list every entry; the colour check fails on a doc that quotes a value the palette does not have.
5. **Paint every word, by meaning.** Text shown to a person goes through a painter: `pango()` for dialogs, `tmux()` for tmux menus and labels, `ansi()` or `terminal()` for a terminal. Every role word is coloured in any form ("Orchestrator", "the coder's", "auditors"), as is "you", "your", "yours" and "human" meaning the person, and every time ("14:30", "20 minutes", "40m"). Times stay blue even inside another colour.
6. **"You" is the person only.** In words one agent writes to another, "you" is that agent: paint with `you=False`.
7. **Terminal colour only for a person.** Colour goes to a terminal only when `palette.wanted(stream)` is true. Pipes, files, an agent's captured output and `NO_COLOR` stay plain; `CLICOLOR_FORCE=1` forces colour. Text typed into an agent's chat is never coloured, because escape codes would reach the model.
8. **Headings read the same everywhere:** the time (blue), then who (role colour, bold), then what happened ("asks you" and "cannot go on without you" in red), then the text in white.
9. **Grey is for side remarks only.** Never grey for words a person must read.
10. **Red means only "needs you".** A label that needs the person says what for: Permission required, Clarification requested, Stuck, Stalled, Unreachable, Error. One exception, set by the owner: in the Questions box a question whose time ran out reads **Unanswered** in red, though nothing is asked of the person now (decision: [notes-and-questions-are-read-whole](../decisions/notes-and-questions-are-read-whole.md)).
11. **What cannot be coloured stays plain.** Desktop notifications, window titles (they use coloured dots instead), zenity drop-down forms and text typed into an agent's chat. Listed in `SUMMARY.md` under "Known and left open".

## Which meaning holds where

Rules 10 and 4 hold for the relay's prompts, lines and states. A few surfaces use a colour for something else by design; they are named here so that no new one joins them unnoticed.

- **The relay strip, by where each line comes from** (decision: [red-by-where-it-comes-from](../decisions/red-by-where-it-comes-from.md)). Red only where the person is needed or must check: a question, stuck, a question still open, an answer refused, an alert, a failure that waits for them, a member that never said READY after the last note, a delivery nobody else can settle. In the normal colour: what an agent or the relay goes on with (a loop, a reply held by one, work reported to a lead, an error with a retry planned, an automatic restart, a question whose time ran out). Inside that last line the one word **Unanswered** is red. A reason the person needs stands in the readable words, also in a narrow strip.
- **Amber** on the strip and the labels: the relay is paused, or anything about the PC shutdown.
- **tmux's one-line notices** ("Copied everything …") are the normal text on the background (`message-style` in both configurations).
- **Designed uses elsewhere, kept as they are:** the shell prompt marks a failed command and root in red; the Workspace's file browser draws Close amber, Actions rose and Up green (the standalone one is neutral); Claude Code's theme has its own error and warning colours; a chosen row is rose; the clipboard list's Close is red.

## Buttons and rows

- At rest a button is dark with plain words and a faint edge by what it does (`palette.button_kind(label)`):
  - blue for the action the box offers (Open, Choose, Start, Send, Pair, Unpair, Stop);
  - green for New, Create, OK and Yes;
  - amber for Cancel, No, Close and Keep: amber means held back, and red is kept for needs you;
  - purple for Pin and Unpin, in the Workspaces list only (the button follows the chosen row);
  - plain for Back and Other.
- Under the pointer a button is fully rose. It is never rose at rest.
- List rows are faint grey under the pointer and rose only when selected, so it is never in doubt which row Enter picks.
- A new label: choose its kind by the rule above and add its first word to `_BUTTON_WORDS` in `palette.py`. A label meant to be blue needs no entry, since blue is the default; it needs only its line in the test. `tests/workspace/test_palette.py` lists every label's kind.

Decision: [buttons-by-kind](../decisions/README.md).

## Menus

1. **Inventory first.** Before a menu or dialog is built or rearranged, its plan lists every action in every situation, then groups them.
2. **A short first list.** It holds only the everyday one-click actions plus groups whose names say where they lead. Rows carry no arrows or marks. One exception, set by the owner: in the Workspaces list a pinned workspace has a gold star in front of its name, a picture (`pinned-star.svg`) that cannot be clicked, in a slot every row keeps so names line up (decision: [workspaces-kept-and-pinned](../decisions/workspaces-kept-and-pinned.md)).
3. **One decision per step.** Each later step asks one thing about one aspect, and choices already made drop out. When only one choice is left, it is not asked.
4. **Steps are boxes,** one in the middle of the screen each, not tmux submenus beside the list, which moved with the layout and vanished.
5. **Nothing is cut off,** with few or many agents and in a narrow pane. Tests run each path.
6. **Mouse first:** add no keyboard shortcut unless asked. Lead docs with the mouse path.
7. **Agents are only "Agent N".** A new agent is asked only as Claude or Codex: no model or effort step, since `/model` in the agent does that.

Decision: [menus-narrow-down](../decisions/README.md).

## The box contract

Every box a person is shown follows it (decision: [every-box-follows-the-answer-box](../decisions/every-box-follows-the-answer-box.md)).

1. **One renderer.** `payload/workspace/listbox.py` draws lists, forms, messages, readers and questions, from named parts (its docstring lists them). Zenity is the fallback (exit code 3): it has no colour in rows and cannot return a field together with an extra button, so its walks are simpler. The dialog refuses to start without a named display, and a named display it cannot reach is Cancel (exit code 1), because zenity could not show there either.
2. **One heading, said once.** A step carries its way in the same line, `Agents / New conversation`, parents in the side colour. No second line repeats it. Where it is too long, distant parents go first. A long name moves to a fact under a short heading.
3. **Under it, only what the person cannot see otherwise,** one fact a line: the target, the choices made, a limit, a consequence, the state now. No sentence that explains what the box or a role is for.
4. **A single field has no label;** its words are the heading, and it keeps an accessible name. `Optional` may stand dim inside an empty field, never as part of its text. Several fields keep labels.
5. **A decision is made with named buttons,** not a list with one forced row. The action's button names the action (`Close pane`, `Shut down the PC`). A destructive action is never the default and never what closing the box means.
6. **One way out, never three buttons for one decision.** The first box of a walk, and a confirmation reached straight from a right-click menu, has `Cancel` and the action. Every later step, confirmations and results inside a walk included, has `Back` and the action. A box opened directly by a command is a first box; where a forced step was skipped, "first" means the first box really seen. The way out or back is on the left, the action on the right. A box whose further buttons do something of their own keeps them (Workspaces: `Cancel`, `Open`, `New`, `Pin`). A reader has `Close` alone.
7. **`Escape` and closing the window leave the whole walk** at every step and never count as a yes. `Back` is the only thing that goes one step, and it returns to the step really come from, with the choice and a typed task still there.
8. **Words to be read are never cut.** A box that only shows text (notes, questions, status) shows all of it, keeps its width, and scrolls past three quarters of the screen with heading and button in view (decision: [notes-and-questions-are-read-whole](../decisions/notes-and-questions-are-read-whole.md)). Every other long text uses that same reader, not a variant. Words of the person's own that are only shown (a draft that was not sent) stand in the frame of a field.
9. **The whole box is bounded together:** heading, warning and buttons stay in view; the rest shares what is left and scrolls, its bar drawn only where something does not fit. Buttons stand side by side; a box is made wider before they stack.
10. **The chosen row can be read in full** before acting. A list that was cut says so.
11. **Choices can be told apart.** Equal names, or names whose visible beginning is equal, get their place (window and position).
12. **The workspace comes first.** Where a relay is named with its workspace, the order is `Workspace 3 · Relay 2`.
13. **States and warnings are in readable colour,** never in the side colour.
14. **An error says once what happened,** in plain words, with a next step where there is one; no program prefix and no error number.
15. **Plain labels:** no trailing "…" on buttons, no trailing colon or "…" in authored words, no `›` on rows.

The answer box keeps what is its own: it opens by itself, watches its question, takes no default button, has no zenity form, and keeps `Cancel` beside `Send answer` (decision: [the-question-banner](../decisions/the-question-banner.md)).

`tools/boxes/boxes.py` lists, photographs and opens a sample of every box, with made-up content and nothing real behind it; `tests/workspace/test_producers.py` walks every producer and judges its structure.

Give the reader a clear next action. Keep the chosen item, the keyboard focus and the pointer distinguishable. Use decoration only where it helps someone read, compare or act. Compare the real view with its public picture at the size people use. Decision: [plain-and-true-views](../decisions/plain-and-true-views.md).

## Adding a surface (a menu, a dialog, a view, a tool's output)

- [ ] Every text goes through a painter, and every colour comes from the palette.
- [ ] A test shows that a role word, "you" and a time in it are coloured, and that a pipe stays plain where that applies.
- [ ] If the surface cannot be coloured, add it to the line on what the palette does not reach in `SUMMARY.md` ("Known and left open").
- [ ] Photograph the real dialog on a virtual display before calling it done; a stand-in once hid a real bug (the rendered markup turned line breaks into spaces).
- [ ] Show a look change as a coloured sample in the terminal (`agent-pair colours`, `python3 payload/workspace/palette.py`), not as a web page.
- [ ] Redraw the README demos (`python3 docs/media/make_demos.py`) when a label, a strip line or a colour they show changes.
