# Every box follows the answer box

- Status: accepted
- Date: 2026-12-23
- Applies to: `payload/workspace/listbox.py`, `payload/workspace/menu.py`, `payload/workspace/lib/wb_workspace/` (`dialogs.py`, `actions.py`, `files.py`, `restore.py`), `payload/agents/lib/wb_relay/pickers.py`, `tools/boxes/boxes.py`
- Enforced by: `tests/workspace/test_producers.py` (every box's producer, no screen), `tests/workspace/test_listbox.py` (the real box on a virtual display), `tests/workspace/test_menu.py` and `test_menu_live.py`

## Decision

Draw every box of the Workspace and the relay's pickers by the contract in [standards/colours-and-ui.md](../standards/colours-and-ui.md#the-box-contract): one heading said once; under it only what the person cannot see otherwise; no label over a single field; a decision made with named buttons; never both `Cancel` and `Back`; long words read whole in the same reader.

## Why

The answer box had been cut down to what the person needs, and no other box had. Repeated headings, sentences that explained the obvious, rows with one forced choice and three buttons for one decision stood where agents and relays are started, two agents with one name could not be told apart when roles were given out, a long text pushed the buttons off the screen, and Back threw a typed task away.

## Options considered

- **Chosen:** optional parts in the one renderer and a structured result, so an older request draws as before and a new box is judged by a check that walks its producer.
- **Chosen:** one way out per box. The first box of a walk, and a confirmation reached straight from a right-click menu, has `Cancel` and the action; every later step has `Back` and the action. `Escape` and closing the window leave the whole walk at every step and are never a yes.
- **Rejected:** `Cancel`, `Back` and the action side by side (the person chose two buttons); a second renderer for the new boxes (two looks again); rules in words only (boxes had already drifted apart under them).

## Consequences

- `listbox.py` stays the only renderer. A new box names parts; it does not style itself.
- A box whose further buttons do something of their own keeps them (Workspaces: `Cancel`, `Open`, `New`, `Pin`). A reader has `Close` alone.
- The answer box keeps what is its own: it opens by itself, watches its question, has no default button and no zenity fallback, and keeps `Cancel` beside `Send answer`.
- zenity cannot return a field together with an extra button, so without the own dialog a walk is simpler and keeps `Cancel` beside `Back`.
- Relay controls no longer name the relay's release; its Status box does, as its last quiet line.
- A relay started by an older release keeps its own pickers, and the dialog draws their requests as before.

## Update (2026-12-24, with v4.3.7): one set of boxes

The relay still carried its own controls dialog, pairing list, partner form and answer box, and the Workspace its older action lists; no row, key, launcher or script reached any of them, and each was a second look to keep in step. They are removed. `agent-pair action` is gone, and a workspace action by a name that is gone is refused in words. What `pickers.py` still draws is New pair window.

Every box is now in `tools/boxes`, the answer box among them as the one to hold the others against. Held against it: the Directory's rows no longer say "selected", for the chosen path stands above them; a box reached through another says so before its heading, and a list of search results says what was searched; the box for a new branch says which folder it starts from; the search inside files is named as its menu row is.

## How to check

The tests above. A reviewer runs `python3 tools/boxes/boxes.py list`, then `capture` on a virtual display, and reads each picture for one heading, two buttons for one decision and no cut words.
