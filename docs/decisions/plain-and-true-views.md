# What a newcomer sees is true, readable and plain; the owner chooses style from pictures

- Status: accepted
- Date: 2026-12-20
- Applies to: `docs/views/build.py` (the walk's capture and its witness, `explorer_model`, the sample day, the colour classes, `role_word`, the reading mode of the animations, the page's style and script), `docs/views/deck_explorer.py` (the photograph lookup, the path from step titles, `pango_html`), `payload/workspace/listbox.py` (the question part), `payload/workspace/menu.py` (`form`, `Menu.info`, the first step's lines), `payload/agents/lib/wb_relay/pickers.py` (`answer_box`, `run_listbox`), `docs/media/make_demos.py`, `README.md`, `docs/media/clipboard.svg`, `docs/workspace.md`, `docs/install.md`
- Enforced by: `Walk`, `Plain` and `SampleDay` in `tests/views/test_views.py`; `WholeQuestion` in `tests/workspace/test_listbox.py` and in `tests/relay/selection/test_views.py`; `StepWords`, `DrawnMenu` and the long-question tests of `RelayFolders` in `tests/workspace/test_menu.py`; `tests/views/browser_check.py` in Firefox and Chromium

## Context

A review of what a newcomer sees found three kinds of fault. Some pictures were untrue: after "Pair three agents" was added, one Down from the first row chose it. So four of the five photographs of the four-agent walk showed the three-agent route. The team at the end of the walk was not the team it chose. Some things could not be read: a question longer than 1,500 characters was cut in the box where the owner answers it, and the label that showed it could not scroll. Role words stood in pale terminal colours on a near-white page, and replies in the animations lost their ends. The rest was decoration: a blue edge on quotes, the chapter in capitals twice, slides that rose into view and fully round controls. The deck also changed with the day it was built.

## Decision

**Correct and make readable first. Decoration second. Style the owner chooses from pictures, in a release of its own, and only if he picks a change.**

1. **The guide navigates; separate evidence says who was chosen.** The capture of a walk runs the real dialogs behind a witness that writes down each spec it is given and what came back. Before any key, each window must be the step the guide names, with the guide's row where it expects it. A window that surprises stops the walk before Return. The team a walk joins is read from the recorded `agent-pair join` flags and the task step's summary, and must be the team its running example shows. The page shows a walk's photograph only on that walk's own path, and the task photograph only for its own team.
2. **The whole question, or no answer collected.** The own dialog shows the question in a read-only part that scrolls inside a bounded height; focus and the returned value stay with the answer. Without the own dialog, a short question stays in zenity's label. A long one is first shown whole as text that scrolls, and the form follows only when it was read. A dialog program that fails while building its window on a screen that answers exits 3, so the caller falls back instead of taking it as Cancel; a named screen it cannot reach stays Cancel, because zenity could not show anything there either. The strip's answer box is the Workspace's and holds for every relay. A relay pinned to a release before v4.1.3 keeps that release's `agent-pair action` controls, which still cut a question at 1,500 characters (decision: relays-keep-their-release).
3. **Each line says something once.** The first step shows no path line, since its title says it. A deeper step shows the path from the menu's own trail. A relay's release is information about the step, never a row that cannot be chosen.
4. **Readable, then plain.** A role word on the light page stands once in its own colour on a black sample. Painted table text stands on a dark sample, and captions are in ink, with no new colour and no changed meaning. Each animation frame holds its whole message. "Read messages" lays every message out in order outside the moving frames, also with reduced motion. "Read closer" shows a whole terminal picture at a readable size. A touch that starts inside a picture is the picture's. Quotes have no left edge; the chapter stands once, in ordinary case; slides do not rise into view; controls have a short radius. The deck has no decorative badges or pill labels; its buttons are real controls.
5. **One sample day for the whole build.** Every program of the stage reads the same day through a `sitecustomize` shim, so the same sources give the same page on any day. Waits and explicit times keep the real clock.

Rejected: restyling the dialogs on our own judgement; waiting for the owner's choice before fixing what is wrong; trusting the window titles alone (a skipped key can still give the expected title); a longer cut; deleting the cut and leaving a label that cannot scroll; a new deck style; removing cards wholesale; a scanner for decoration.

## Out of this decision

The chosen row, the weight of text, the order and emphasis of buttons, the palette and the clipboard list are unchanged. The owner sees them only as pictures of each choice, one thing changed per pair.
