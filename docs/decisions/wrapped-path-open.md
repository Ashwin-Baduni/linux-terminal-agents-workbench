# Right-click Open joins a path the pane wrapped, works the file out once when the menu opens, and opens that file

- Status: accepted
- Date: 2026-12-14
- Applies to: `payload/workspace/lib/wb_workspace/files.py` (`clicked_target`, `read_click`), `payload/workspace/menu.py` (`open_label`), `payload/workspace/bin/open-path`, `payload/workspace/tmux/workspace.conf` (the right-click binding)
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
