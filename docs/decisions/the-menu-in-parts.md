# The menu is a package of ten modules

- Status: accepted
- Date: 2026-12-24
- Applies to: `payload/workspace/menu.py`, `payload/workspace/lib/wb_menu/`
- Enforced by: `tests/workspace/wb_menu/test_package.py`

## Decision

1. **The right-click menu lives in the library package `wb_menu`,** one module a subject. Lowest first: `system`, `rows`, `facts`, `boxes`, `questions`, `answer`, `relays`, `starting`, `lists`, `front`. A module uses only those before it.
2. **`menu.py` stays the file every caller loads** and passes the names on. It does not touch `sys.path`: the program that loads it has already chosen the library. When the package is not there, it says in one line to open the menu again, which is what a process sees that chose its library just before an installation.
3. **A name that a test or a tool replaces** (`run_tool`, `gather`, `form`, `task_box`, `answer_click`, `model_lists`, `PAIR_BIN`, `PALETTE`, `FOUR_AGENTS_ON`) is reached through its module, and is replaced there, not on `menu`.
4. **The palette is read from beside `menu.py`,** wherever the package is installed.

## Why

One file of 1,933 lines held the lists, the facts, the boxes, the answer box and its locks, and the relay's controls, so any two pieces of work on the menu met in it. No behaviour changed with the move: the rows of every menu on the views deck's panes and the request of every box are equal before and after.

## Options considered

- **Chosen:** a package of its own in the shared library folder.
- **Rejected:** more files beside `menu.py`: the Workspace's folder is not a package, and the installer swaps a library as one set.
- **Rejected:** modules inside `wb_workspace`: the menu is a component of its own, one layer below the Workspace.

## Consequences

- A subject is found by its module's name. This does not make the narrow choice smaller: a change to any module selects the suites a change to the menu selected before.
- A new module is added to the list in `manifests/files.toml` and to the order in the package's test.
- The boundary check reads each file apart and no longer sees that the menu loads `palette.py`, because the file that does so is not beside it. The edge stays declared in the map.
