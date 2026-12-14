# Right-click Open joins a path the pane wrapped, works the file out once when the menu opens, and opens that file

- Status: accepted
- Date: 2026-12-14
- Applies to: `payload/workspace/lib/wb_workspace/files.py` (`clicked_target`, `read_click`, `forget_click`), `payload/workspace/lib/wb_workspace/cli.py`, `payload/workspace/menu.py` (`open_label`), `payload/workspace/bin/open-path`, `payload/workspace/tmux/workspace.conf` (the right-click binding)
- Enforced by: `tests/workspace/test_open_path.py` (`WrappedPath`); `tests/workspace/test_menu_live.py` (`test_open_names_and_opens_a_path_the_pane_wrapped`); Workspace failure row for the wrapped path

## Decision

The right-click binding keeps the clicked row as well as the word, line and column. When the menu opens, the target is worked out once from the pane's lines around that row (as the pane shows them, also scrolled back): the clicked line, alone and joined with up to 3 lines above and below across lines that reach the pane's right edge, indents and gutters left out. Of every reference there that covers the click and exists, the longest wins. It is stored on the pane, and the Open row and `open-path` both use it.

## Why

An agent wraps a long path itself, and tmux gives only the clicked line, so Open never appeared for a wrapped path, or opened a folder that was only the path's beginning, or a bare file name that happened to exist in the pane's folder.

## Options considered

- **Chosen:** join only across lines that reach the edge, prefer the longest existing reference, decide once.
- **Rejected:** working the file out again when Open is clicked. The screen may have moved on, and the action would open something else than the row named.

## Consequences

A Workspace opened before this release keeps its old binding until it is reopened; Open then works on single lines as before.

## How to check

`tests/run.py workspace menu-live`.

## The v4.0.5 update: a new click forgets the last one

On the owner's machine a Workspace server kept the binding it loaded before v4.0.1, which neither keeps the row nor unsets the stored target. The first click's "no file" stayed on the pane, and Open was gone from every later right-click until the binding was loaded by hand.

- **The stored target is forgotten once per new click**: when the first list is opened from the binding (`workspace-control menu PANE CTX .`), before anything is read. Back to the first list, inside the menu's own steps, is no new click and keeps it. The binding's own unset stays.
- **Under the older binding** there is no clicked row, so only the one-line fallback works there: ordinary paths open, a wrapped one does not until the binding is loaded.
- **An install that changes `workspace.conf`** says once: "A running Workspace server keeps its mouse bindings until the configuration is reloaded or the server restarts." Nothing probes or reloads a server.
- **The live test was red since v4.0.1 for its own reason.** It closed the first menu with `q`, after which tmux took the next right-click as no new press: the pane's click options still held the first click, and no menu came. Its second click also landed on the first row, because the text it searched for was on both. The test now clicks a distinct text on each row, checks both rows, the stored target and the path the opener got for each click, and prints the binding, the click options, the rows and the first list's own error when a menu does not come.

Checked by `NewClick` in `tests/workspace/test_open_path.py`, `WorkspaceBindingNote` in `tests/installer/test_installer.py` and `test_open_names_and_opens_a_path_the_pane_wrapped` in `tests/workspace/test_menu_live.py`.
