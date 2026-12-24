# A new relay runs version 4 only when chosen; a saved relay keeps the rules it started with

- Status: accepted; what it says about the older rules is superseded by [version-4-only](version-4-only.md)
- Date: 2026-12-13
- Applies to: `payload/agents/lib/wb_relay/selection.py`, `dispatch.py`, `session_files.py`, `lifecycle.py` (`create`, `join`, `join_four` and the reopen), `cli.py` (`agent-pair protocol`, `--protocol` on `start` and `join`), `KNOWN_RELAYS` in `payload/workspace/lib/wb_workspace/processes.py`
- Enforced by: `tests/run.py selection` (`test_selection.py`, `test_configs.py`, `test_session_files.py`, `test_views.py`, `test_v4_sessions.py`); `tests/workspace/v4/test_v4_workspace.py`; review

## Decision

A new relay takes its rules from the first of these, highest first:

1. `--protocol 4|legacy` on `agent-pair start` and `agent-pair join`;
2. the environment variable `AGENT_PAIR_PROTOCOL` (empty counts as unset);
3. the PC-wide setting in `~/.local/state/agent-pair/protocol.json`, written by `agent-pair protocol 4|legacy`;
4. `DEFAULT_NEW` in `selection.py`, which is `legacy` in v3.0.6.

`legacy` is what a new relay of that shape ran before version 4: a pair saves no protocol key, and four agents save `FOUR_PROTOCOL` (version 3). A saved relay keeps the rules its config names for its whole life. A word that is not `4` or `legacy` is refused wherever it comes from, and a damaged `protocol.json` refuses new starts with a message that says how to set it again. Nothing falls back silently.

## Why

Version 4 changes the words both shapes use: the pair gains numbered requests and loses `PAIR-SEND`. It has to be tried on new relays first, before it becomes the default. Hooks run the newly installed `agent-pair` against relays started earlier, so a relay already running must keep the words its agents were taught (rules 5 and 6 of [the relay standard](../standards/relay.md)). A person who chose version 4 must never get the old rules without knowing.

## Options considered

- **Chosen:** one precedence for both shapes. A per-relay option, an environment variable for scripts and tests, a PC-wide setting that the menu follows, and a default the next release can switch by changing one value.
- **Rejected:** a row in the right-click menu to pick the rules. The menu starts both shapes through `join` and asks one thing per step; a choice most people make once belongs in a setting, not in every start.
- **Rejected:** falling back to `legacy` when `protocol.json` cannot be read. A person who opted in would run the old rules unawares.

## Consequences

- A legacy start writes byte for byte what it wrote before v3.0.6.
- A version 4 start saves `protocol: 4`, the reference folder (`controls`) and each member's first message (`setup`) in its config. A running member gets a token line and the whole brief. A member the relay starts gets the brief as its system prompt, and the relay types a short handshake.
- The reference folder is `selection.v4_controls(shape)`: `<root>/v4/<shape>`, with root `AGENT_PAIR_CONTROLS_ROOT` or `~/ai-memory/relay-controls`. It is resolved when the relay starts and pinned in its config.
- The session's own read-only copy, `<relay>/controls/`, is written before any member or the relay starts, and again on reopen (`session_files.py`; `scripts/build-relay-controls.py` imports the same module).
- A program whose dispatch has no version 4 refuses before it writes anything. `dispatch.py` imports the version 4 runtime only for a relay saved with protocol 4, so a legacy hook pays no import. A version 4 hook takes about 9 ms more, warm.
- The Workspace's forwarding hook accepts `('pair', 4)` and `('four', 4)` (`KNOWN_RELAYS`).
- `agent-pair status` and the relay controls dialog show a version 4 relay's phase instead of a round. The version 4 answer box names who asked and passes `--question N`.
- The pair's one-time example of its new words goes only to a person at a terminal, once per PC, painted through the palette: on standard error after `start` or `join`, on standard output after `agent-pair protocol 4`. A version 4 pair started from the menu does not show it. That comes with the default switch.
- Switching the default is a change of `DEFAULT_NEW` alone, planned for v3.0.7 after the live trial ([trials-haiku-only](trials-haiku-only.md)).

## How to check

`tests/run.py selection workspace`. `agent-pair protocol` prints the word first, then where it comes from. A new relay's `config.json` holds `"protocol": 4` only when version 4 was chosen.

## Update, release v3.0.6, after the first review

These rules are added; where they differ from the text above, they replace it.

- **A saved choice never silently becomes the default.** A `protocol.json` that is there but cannot be read as a choice is refused, never taken for "no choice": damaged, a link to a file that is gone, a folder, an explicit `"new": null` or any other value that is not a word. Only a file with no `new` key, or no file, means no choice was made.
- **One writer.** `agent-pair protocol 4|legacy` is the only program that writes `protocol.json`, and it replaces the whole file.
- **The announcement flag is its own file.** That the pair's example was shown is recorded in `~/.local/state/agent-pair/pair-words.shown`, created once, before the example is printed, and only if it was not there. Showing the example never reads or writes `protocol.json`, so it cannot put an older choice back over a newer one, and two commands at once show it once.
- **A rejected start leaves nothing behind.** Before anything changes, a version 4 pair's start (a new pair window, or `join` of running agents with or without a new one) refuses a member it would start that cannot start here: its program is not installed, or it is OpenCode and the folder is not on the public list. A step that fails later undoes what the start had done: the panes it opened are closed (never a running agent that joined), joined agents get their names and options back, the PC-wide shutdown choice is put back, and the new relay folder is removed. The shutdown choice is applied only after the members started. A four's start (`join_four`, version 4 and legacy alike) does the same: a version 4 four writes its reference files before the agents get their options, the shutdown choice is made just before the relay pane opens, and a later failure closes only the relay pane it opened, gives the four agents back their options and names, puts the shutdown choice back and removes the new folder. The four's last steps, writing the task to the conversation and selecting the lead's pane, are inside that undo too, for version 4 and legacy fours. A legacy four's successful start is unchanged. A version 4 start never takes an idle shell already in the window: its new member always gets a pane split for it, and only that pane is closed on a failure, so a shell the owner may be typing in is never touched. (The legacy pair still takes an idle shell, as before.)

Checked by `test_a_setting_that_is_there_but_cannot_be_read_is_refused_never_taken_for_none` and `test_showing_it_never_writes_the_choice_back` in `tests/relay/selection/test_selection.py`, and `RejectedStarts`, `RejectedFours`, `FoursFinishInsideTheUnwind` and `IdleShellUntouched` in `tests/relay/selection/test_configs.py`.

## Update, release v4

The order of choices above stands. The default at its end changed: since release v4, `DEFAULT_NEW` is `4`, so a new relay with nothing chosen runs version 4 ([v4-default](v4-default.md)). `agent-pair protocol legacy` and `--protocol legacy` keep the old rules, and a saved relay keeps its own.
