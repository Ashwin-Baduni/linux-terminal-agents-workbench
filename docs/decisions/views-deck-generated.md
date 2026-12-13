# The views deck is generated from the code, never drawn

- Status: accepted
- Date: 2026-12-13
- Applies to: `docs/views/build.py`, `docs/views/index.html`, `docs/views/views.json`, `tests/views/test_views.py`
- Enforced by: `tests/run.py views` (`build.py --check`, the inventory, the page's size and producers), `scripts/check-public.py`, `scripts/check-clock.py`, review

## Decision

Every view in `docs/views/index.html` is either captured from this checkout's real programs (tmux on a private server, dialogs on a private virtual display) or rendered by its real code (relay texts, the menu tree, the palette). `views.json` names the code behind each view, and `build.py --check` fails when the labels, menu rows, colours or texts the code produces differ from the deck.

## Why

The README's animated demos are drawn by hand from copied labels and colours, and they have drifted from the real UI before (the dialogs' selected row was drawn rose while the real one showed white words). The owner asked for one deck that shows every view exactly as it is, for anyone reading the repository.

## Options considered

- **Chosen:** capture and render from the code at build time, with a fast check against the code. The deck changes only when the code does, and a stale deck fails a suite.
- **Rejected:** hand-drawn SVG like `docs/media/make_demos.py`: it copies labels and colours and drifts silently.
- **Rejected:** photographs of the owner's desktop: they would show private paths, names and agents, and cannot be rebuilt by anyone else.

## Consequences

- Where the real program cannot run safely or publicly, the deck shows a stand-in and says so on the slide: the agents' own screens, the Directory (the Yazi snap keeps its data in the real home), and the machine behind the usage and jobs tabs: htop and agent-budget run in a bwrap sandbox of a sample machine whose /proc and /sys readings (CPUs, load, uptime, memory), host name, user and clock are fixtures, and watch's title line and nvidia-smi are stand-ins, so no reading of the machine that builds the page reaches it. The clipboard list is rendered from the extension's own stylesheet, labels and functions, since a capture needs a throwaway GNOME Shell. The memory slide shows the `~/ai-memory` an installation into a scratch home leaves.
- A change to a label, a menu row, a colour, a relay text, the clipboard's words, the installed memory or any file a view is made from needs `python3 docs/views/build.py` and a new commit of the deck; `tests/run.py views` says so. `views.json` records the page's digest and the digest of every input file of every view.
- The builder's helpers (`--inside`) refuse to run outside the build's own stage, socket and display; a safety problem at the build's own cleanup fails the build and nothing is written.
- Each build has an id, carried by its scratch folder's name, its tmux sockets, its record (`views-build.json` in the scratch folder, replaced whole on every change, read without following a link or waiting on a FIFO) and the environment of everything it starts, the display's clients included. Its Xvfb is recorded (display, lock file, cookie file) before it starts and admits only clients holding the build's cookie; the dialog helper runs only on the server the record names (pid, start time, command line, display lock). The relay fixture's folders are opened through descriptors without following a link, its own folder is made new, and each file is created exclusively.
- `build.py --cleanup STATE` only reports, by the integration owner's decision for v3.0.4: stopping a process or removing a folder from a record left by a killed build always leaves a window in which a pid or a folder is no longer the build's. The report first checks the record alone: every field with its type, the builder with its pid, start time and command line, the sockets a list of the build's names, the scratch folder canonical and named after the build id, the record inside it. An invalid record gets its diagnostics and no advice (exit 2). Otherwise each thing the record names falls in one of three groups: verified (a process still the recorded one by pid, start time and command line, or carrying the build's id; a socket file or folder that is there), gone (ended, a zombie, or a pid now used by a later process), or could not inspect. A person is advised to stop verified running processes only, and to remove the scratch folder only when nothing could not be inspected; the exit is 1 while anything is there or uncertain. It never signals a process or removes a folder. The build's own cleanup, inside its own lifetime, still stops what it started. The suites' timeout handler fails with the report.
- The page stays under 1,000,000 bytes (the publication check's limit): terminal views are text, dialog pictures are 48-colour PNGs.
- Every view must be readable on a slide, on a laptop and on a phone. A menu captured on a whole 160-column screen and shown in half a slide could not be read.
  - Each menu capture is cropped to its menu box and the text around it, and the slide says so. The box is found only as a complete rectangle of the rounded corners tmux draws, which nothing else on the screen has, with its sides between them.
  - Positions are counted in terminal cells: a wide character takes two, a combining mark none.
  - The whole screen is on the slides before. A capture that shows no complete menu stops the build.
  - A screen without a menu, such as the usage and jobs tabs, gets a slide of its own at full width.
  - On a phone, whole screens keep a readable 8 px and scroll sideways instead of shrinking.

## How to check

`tests/run.py views`; `env -u DISPLAY -u TMUX -u TMUX_PANE WAYLAND_DISPLAY=no-screen python3 docs/views/build.py --check`; read `views.json` for each slide's producers and the inventory's exclusions.

## v3.0.7: the interactive deck

- **A menu explorer.** The right-click menus are clickable in the deck. The explorer records the menu's dialogs and actions instead of running them: 210 steps from six right-click places, 89 of them distinct. The four-agent and two-agent pairing walks are in it.
- **Version 4 sample runs** come from `docs/views/deck_v4.py`, through the real runtime with synthetic replies.
- **Archify diagrams.** Their sources live in `docs/views/arch/`, and their output is kept in `views.json`. A normal build needs no node or browser. When a source changes, `build.py` refuses until `build.py --arch` has run. Archify is pinned to 3.2.0, in the folder `ARCHIFY` names (dialogs-and-palette failure P23).
- **Size.** The page holds 50 slides at 962,651 bytes, under the 1,000,000-byte limit. Photographs are stored once and reused.
- **The default.** The deck reads the default for new relays from `DEFAULT_NEW`, so in v3.0.7 it shows the legacy relay first.

## 2026-12-14: a deck you can click, checked in Firefox

The owner opened the deck and found it "just like a screenshot". Only the explorer, the walks, the diagrams and the animations answered a click.

- **Live dialogs in chapter 4.** Each photographed dialog is drawn again in HTML by the explorer's own renderer, from the spec the code gave it: a recorded menu step or outcome (`LIVE` in `build.py`), or one of agent-pair's own dialogs, the Unpair question and the New pair window form, recorded by `deck_explorer.record_relay_forms()` with `pickers.run` answering Cancel. Buttons keep their faint edges and turn rose under the pointer. Rows grey under the pointer. The rose row moves with a click or Up and Down. A switch shows the photograph, which stays the proof that the replica is faithful. The zenity form's drop-downs show their next value on a click.
- **Live menus in chapters 1 and 3.** The zoomed captures stay, and the rows inside each menu box become live, rose under the pointer or the keys as `menu-selected-style` makes them. The build checks each row tmux drew against the row the code built, `menu.py`'s first list for that explorer place or `agent-terminal.conf`'s display-menu binding (`solo_menus()`), and stops on any difference. A click opens the explorer at that row, or for the plain terminal says what the row runs.
- **One slide for the relay's tabs.** The log, conversation, usage and jobs captures share one slide behind a strip of their tmux window names. Each still shows at full width, one at a time. This replaces the earlier rule of one slide per tab screen. The deck now has 47 slides.
- **Firefox.** Firefox is the owner's browser, and the explorer had only been tried in headless Chromium. `tests/views/browser_check.py` drives every click and key path in headless Firefox and Chromium with Playwright: Back, Next, the arrows and the slide number in the address, the explorer, both walks, every live dialog and menu, the tab strip, Space on a button, a swipe on a touch screen, print, and the layout at 1440×900 and 390×844. It needs Playwright, so it runs by hand after a build and is not part of a suite (dialogs-and-palette failure P24). No Firefox-only fault turned up. The run did find one fault in both browsers: Space on a focused button also moved the slide. The deck's key handler now leaves a key to the control that takes it. Screenshots in Firefox found one more: the relay animation's message style set the dialogs' message text (the status box, the Unpair question) in a monospace font. It now applies to the animation only.
