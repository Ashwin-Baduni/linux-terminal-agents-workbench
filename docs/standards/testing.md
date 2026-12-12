# Testing

Tests exercise this checkout, installed into a scratch home, and nothing else. They must never reach the real desktop, the real home, the owner's tmux sessions or the power button, even when a test is wrong or stops halfway. Decision: [tests-never-touch-the-desktop](../decisions/README.md).

## Safety rules (pass or fail)

1. **Scratch home only.** Every suite runs with `HOME` at a home staged from this checkout (`tests/support.py`). `support.home()` refuses anything else. Pass: no test reads or writes outside its scratch folder and the system temporary directory.
2. **This checkout's code, never the installed copy.** A test runs `HOME/.local/bin/<tool>` from the staged home, or the file in this checkout. It never runs a shipped tool by bare name, because `PATH` may still lead to the installed copy. Relay tests set `AGENT_PAIR_BIN` to the copy under test. (Leaving it unset once meant the relay suite tested the installed file.)
3. **No window on the real screen.** The runner gives suites no `DISPLAY` and a `WAYLAND_DISPLAY` that leads nowhere. Without either, GTK falls back to the desktop's own Wayland socket, which once put test dialogs on the real screen. A test that opens a window (GTK, the Workspace's own dialog, zenity, Ghostty, a browser, `xdg-open`, `notify-send`) starts its own Xvfb, sets `DISPLAY` to it and ends it, as `tests/workspace/test_listbox.py` does. `listbox.py` itself refuses to start without a named display.
4. **Its own tmux server.** A test uses a socket named for itself and sets `WORKSPACE_TMUX_SOCKET` to it. It never uses the socket `workspace`, which holds the owner's live sessions, or the default socket.
5. **Stand-ins for everything that acts on the machine.** Power-off (`AGENT_PAIR_POWEROFF`), the workspace save (`AGENT_PAIR_SAVE_COMMAND`), `systemctl`, `gsettings`, `sudo`, `apt`, `snap`, `notify-send` and `xdg-open` are stand-ins that log what they were asked. A test that starts a relay sets the power-off and save stand-ins itself: their defaults switch the computer off and save the real Workspace.
6. **Own state folders.** Relay tests set `AGENT_PAIR_STATE`, `AGENT_PAIR_CLAIMS` and `WORKSPACE_STATE_DIR` inside their scratch folder.
7. **Clean up every process.** A test ends what it started (tmux servers, relays, Xvfb, dialogs, stand-in agents) with `addCleanup`, so cleanup also runs when the test fails. A leftover process once opened real dialogs after its test had ended.
8. **No secrets or real data.** Fixtures are made up: neutral names, made-up conversation ids, no quotes from private work.
9. **A fix comes with a test that fails without it.** Run the test against the code before the fix and say so in the change.
10. **Times in tests.** Use a fake clock or a time scale (`AGENT_PAIR_TIME_SCALE`) rather than sleeping, and state any real wait.

What enforces these today: `tests/support.py` for rules 1 and 3 (the staged home, no `DISPLAY`, a dead `WAYLAND_DISPLAY`), and `listbox.py`'s refusal without a display. Everything else is review. Runner defaults for the socket, power-off, save and state folders, a `PATH` without the real home's tools, stand-ins on the test `PATH`, a check for leftover processes after each suite, and a static check of the test files are being added; update this paragraph as each one lands.

The same care applies outside tests: an agent never runs a window-opening command against the real display (rule S16 in [AGENTS.md](../../AGENTS.md)).

## Layers

| Layer | Speed | What it covers | Example |
|---|---|---|---|
| Logic | milliseconds | Pure functions and policies with a fake clock | `tests/agents/v3/test_policy.py`, `tests/workspace/test_palette.py` (painters) |
| Component | seconds | One part through its real entry point with stand-ins | `tests/workspace/test_menu.py`, `tests/agents/test_safety_gaps.py` |
| End to end | minutes | Real tmux, real relay process, stand-in agents | `tests/agents/test_offline.py`, `tests/workspace/test_menu_live.py` |
| Live | tens of minutes, costs tokens | Real signed-in agents, smallest models, private socket and scratch folder | not in `tests/run.py`; run by hand before switching on a new relay rule |
| Desktop rehearsal | hours | A fresh virtual machine, real installation | `docs/verification.md` |

Most new tests belong in the logic layer. Add an end-to-end test only for what only the real process can show. A runner option that picks the suites from the files a change touches is being built; until it exists, run the suites in the table below.

## What to run

| Change | Run |
|---|---|
| Any change | the suites of the parts you touched, `scripts/check-colours.py`, `scripts/check-clock.py` |
| Installer, manifests, configuration | `tests/run.py --quick` |
| Relay behaviour | `tests/run.py relay four safety`, for both shapes |
| Colours, dialogs, menus | `tests/run.py palette menu menu-live` |
| Before a release | every suite, `WORKBENCH_ONLINE=1 tests/run.py installer opencode`, and `scripts/check-public.py --history` |

Run heavy suites through the machine's resource budget where one exists (`agent-budget run …`). Record the counts the runner printed in `docs/verification.md`; never write numbers from memory.

## Live tests

- Use the smallest models at the lowest effort, because they show forgotten words and mixed-up senders first. Run both shapes, all-Claude, all-Codex and mixed.
- Use a private tmux socket (`WORKSPACE_TMUX_SOCKET`), a scratch folder outside the repository, and stand-ins for power-off and save.
- Never change an agent's saved model or settings in a test. Answer a folder-trust question by hand, and dismiss an update prompt without updating.
- Every message a lead receives says who sent it (role and agent number). The test checks that the lead's replies show it knew.
