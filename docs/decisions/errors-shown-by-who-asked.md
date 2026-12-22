# An error is shown by the program the person asked, and by nothing else

- Status: accepted
- Date: 2026-12-23
- Applies to: `payload/agents/lib/wb_relay/cli.py`, `payload/workspace/lib/wb_workspace/actions.py`, `restore.py`, `cli.py`, `payload/workspace/workspace.py`
- Enforced by: `tests/relay/selection/test_selection.py`, `tests/workspace/test_reopen.py`, `tests/relay/legacy_split/test_entry_points.py`, review

## Decision

- **A failing `agent-pair` command prints its error and exits with a failure code,** at a screen or not. It opens no window of its own. A window belongs to what was asked for one: a picker (`action`, or `start` without arguments) still shows what it has to say.
- **The Workspace shows the errors of what it ran for the person,** once. A refused menu action used to show two boxes, one from the relay and one from the Workspace; now it shows one.
- **A relay pinned to an older release keeps its own behaviour.** It ends a refused action with status 1 and no traceback after showing its own box, and no second box is added for it.
- **Relays that could not come back** after a workspace is opened are listed in one Workspace message box, each with its reason, after all the chats are up and outside every lock. It replaces the desktop notification, which is often off.

## Why

An agent that typed a wrong command opened a dialog on the person's screen, which nobody had asked for. And the person was told twice, or not at all, depending on which program failed.

## Options considered

- **Chosen:** print and exit; the caller shows it.
- **Rejected:** a new option that says whether a person is waiting. Every caller, old ones too, would have had to pass it, and the guarded entry file would have changed.
- **Rejected:** showing the window when the command runs at a screen. An agent's command runs at the same screen as the person's.

## Consequences

`agent-pair` called by hand from a launcher with no terminal shows nothing on failure; its error is in the launcher's output.
