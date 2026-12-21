# Seven closed workspaces are kept in all, and a pinned one stays until it is unpinned

- Status: accepted
- Date: 2026-12-21
- Applies to: `payload/workspace/lib/wb_workspace/storage.py`, `restore.py` and `dialogs.py`; `payload/workspace/listbox.py`; `payload/workspace/pinned-star.svg`; `payload/workspace/palette.py` (`PINNED`, the button kind `pin`); the dialog stylesheet; the README drawing and the views deck
- Enforced by: `tests/workspace/test_pins.py`; `PinList` in `tests/workspace/test_listbox.py`; `test_last_seven_and_labels` and `test_a_pin_lives_through_close_reopen_and_many_closures` in `tests/workspace/test_reopen.py`; `test_palette.py` (the kinds, the tints, `test_the_pinned_star_is_the_palettes_gold`); the Workspaces check in `tests/views/browser_check.py`

## Decision

With `P` closed pinned workspaces, keep every pinned one and the `max(3, 7 - P)` most recently closed others; one function ranks and keeps for the save, the list and the unpin question. Pins live in their own file, `pinned.json`, under the records' lock. The Workspaces list has Cancel, Open, New and a fourth button that reads Pin or Unpin by the chosen row, with a purple edge; a pinned row has a gold star in front of its name. Unpinning asks first when it would forget a workspace at once, naming its folder and when it was last used.

## Why

The owner asked for seven closed workspaces instead of five, and for a way to keep a workspace he returns to rarely. He chose the star and its shape from a sample, gold for it, and purple for the button because gold sat too close to Cancel's amber and blue would look like Open. He asked that the question name the workspace that would go by its whole folder and last use, with no sentence about its files, which stay anyway.

## Options considered

- **Chosen:** a capacity of seven, at least three unpinned; pins outside the records; one button that follows the row; a star picture of our own in a reserved slot; two palette entries that borrow existing colours in a list with no role names (as `AGE_OLDER` does).
- **Rejected:** a flag inside each record — the monitor rewrites records from its cache and would drop it.
- **Rejected:** pinned workspaces counted inside the seven with no floor — enough pins would leave no recent row.
- **Rejected:** a second Pin screen in the own dialog — one more step for a one-click change; zenity keeps one, since it cannot relabel a button.
- **Rejected:** the emoji star (a generic shape), new gold and purple hues (each close to an existing meaning), pale amber, and a blue button like Open.
- **Rejected:** a limit on pins — not asked for; the floor of three keeps recent work in the list.

## Consequences

The list can hold more than fourteen rows with many pins; it scrolls after fourteen, and zenity's window grows with it. An unreadable pins file turns pinning off and forgets nothing until it can be read. A release before v4.2.1 brought back by rollback forgets by its own rule of five and ignores the pins (failure row W30). The star is the one mark allowed on a dialog row, by the owner's choice.

## How to check

Run `tests/run.py workspace palette views`. Look at the list on a virtual display: the star gold on a chosen row, Pin and Unpin following the click and the arrow keys, the question naming the folder and the age.
