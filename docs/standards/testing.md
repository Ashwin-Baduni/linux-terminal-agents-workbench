# Testing

Tests exercise this checkout, installed into a scratch home, and nothing else. They must never reach the real desktop, the real home, the owner's tmux sessions or the power button, even when a test is wrong or stops halfway. Decision: [tests-never-touch-the-desktop](../decisions/README.md).

## Safety rules (pass or fail)

1. **Scratch home only.** Every suite runs with `HOME` at a home staged from this checkout (`tests/support.py`). `support.home()` refuses anything else. Pass: no test reads or writes outside its scratch folder. The runner makes that folder in the system's temporary folder (`/tmp` first, never a caller's `TMPDIR`), and the folder holds the suites' own `TMPDIR`.
2. **This checkout's code, never the installed copy.** A test runs `HOME/.local/bin/<tool>` from the staged home, or the file in this checkout. It never runs a shipped tool by bare name, because `PATH` may still lead to the installed copy. Relay tests set `AGENT_PAIR_BIN` to the copy under test. (Leaving it unset once meant the relay suite tested the installed file.)
3. **No window on the real screen.** The runner gives suites no `DISPLAY` and a `WAYLAND_DISPLAY` that leads nowhere. Without either, GTK falls back to the desktop's own Wayland socket, which once put test dialogs on the real screen. A test that opens a window (GTK, the Workspace's own dialog, zenity, Ghostty, a browser, `xdg-open`, `notify-send`) starts its own Xvfb, sets `DISPLAY` to it and ends it, as `tests/workspace/test_listbox.py` does. `listbox.py` itself refuses to start without a named display.
4. **Its own tmux server.** A test uses a socket named for itself and sets `WORKSPACE_TMUX_SOCKET` to it. It never uses the socket `workspace`, which holds the owner's live sessions, or the default socket.
5. **Stand-ins for everything that acts on the machine.** Power-off (`AGENT_PAIR_POWEROFF`), the workspace save (`AGENT_PAIR_SAVE_COMMAND`), `systemctl`, `gsettings`, `sudo`, `apt`, `snap`, `notify-send` and `xdg-open` are stand-ins that log what they were asked. A test that starts a relay sets the power-off and save stand-ins itself: their defaults switch the computer off and save the real Workspace.
6. **Own state folders.** Relay tests set `AGENT_PAIR_STATE`, `AGENT_PAIR_CLAIMS` and `WORKSPACE_STATE_DIR` inside their scratch folder.
7. **Clean up every process.** A test ends what it started (tmux servers, relays, Xvfb, dialogs, stand-in agents) with `addCleanup`, so cleanup also runs when the test fails. A leftover process once opened real dialogs after its test had ended.
8. **No secrets or real data.** Fixtures are made up: neutral names, made-up conversation ids, no quotes from private work.
9. **A fix comes with a test that fails without it.** Run the test against the code before the fix and say so in the change.
10. **Times in tests.** Use a fake clock or a time scale (`AGENT_PAIR_TIME_SCALE`) rather than sleeping, and state any real wait.

What enforces these today, in `tests/support.py` and `tests/run.py`:
- **Environment:** suites inherit only an allowlist of the caller's environment (no `AGENT_PAIR_*`, `WORKSPACE_*`, `PYTHONPATH`, `XDG_*_HOME` or session pointers), with a private `TMPDIR`.
- **Home and screen:** the staged home, `check_home()` refusing the real home and anything inside it, no `DISPLAY`, a dead `WAYLAND_DISPLAY`, and `listbox.py`'s own refusal without a display.
- **tmux and stand-ins:** a private tmux folder and socket, and traps for power-off, dialogs, notifications, `systemctl` and the live socket.
- **Leftovers:** each suite script runs in a session and process group of its own, with `WORKBENCH_TEST_RUN=<a random id>` in its environment. After it, whatever is left in a process group the runner created, or carries that exact entry, is listed, ended and fails that suite; the final cleanup checks again. A process that only names the run's scratch folder (a `tail -f` of a test log, a shell inside it) is never signalled and is listed under "Left alone". When the runner gets SIGTERM, SIGINT or SIGHUP, it does the same for the running suite, removes the scratch folder and exits with 128 plus the signal's number. Only SIGKILL leaves what was running ([runner-ends-what-it-starts](../decisions/runner-ends-what-it-starts.md)).
- **Counts:** per suite the runner reports found, executed, passed, failed, errors, failed as expected, passed unexpectedly and skipped. `--report FILE` writes them as JSON, and `--require-all` (release mode) fails on any skip it does not declare optional. The JSON also gives each script's `shards`, the `--changed` selection under `changed`, what `--except` left out under `left_out`, and the signal that stopped the run under `interrupted`.

A static check of the test files is not built yet; that part is review.

The same care applies outside tests: an agent never runs a window-opening command against the real display (rule S16 in [AGENTS.md](../../AGENTS.md)).

## Layers

| Layer | Speed | What it covers | Example |
|---|---|---|---|
| Logic | milliseconds | Pure functions and policies with a fake clock | `tests/agents/v3/test_policy.py`, `tests/workspace/test_palette.py` (painters) |
| Component | seconds | One part through its real entry point with stand-ins | `tests/workspace/test_menu.py`, `tests/agents/test_safety_gaps.py` |
| End to end | minutes | Real tmux, real relay process, stand-in agents | `tests/agents/test_offline.py`, `tests/workspace/test_menu_live.py` |
| Live | tens of minutes, costs tokens | Real signed-in agents, smallest models, private socket and scratch folder | the relay's qualification trials, `tools/trials/run.py`: never in `tests/run.py`; run by the integration owner before switching on a new relay rule or default (see "Live tests") |
| Desktop rehearsal | hours | A fresh virtual machine, real installation | `docs/verification.md` |

Most new tests belong in the logic layer. Add an end-to-end test only for what only the real process can show. `tests/run.py --changed` picks the suites from the files a change touches (see "Choosing and splitting a run").

## Choosing and splitting a run

- **`--changed [BASE]`** runs the suites of the components that own the files changed since BASE (default `origin/main`, from the merge base, uncommitted changes included) and of every component that uses them, through `manifests/architecture.toml`. A `[run-everything]` path or a file no component owns runs every suite. A component with no suite of its own runs `installer` and `repo`. A base git cannot resolve stops with exit 2 rather than guessing ([changed-selection-by-reverse-dependencies](../decisions/changed-selection-by-reverse-dependencies.md)).
- **`--dry-run`** with `--changed` prints the chosen suites and why, and runs nothing.
- **`--except SUITE|SCRIPT`** leaves named suites or single scripts out and says so.
- **Release mode (`--require-all`) runs every suite.** It refuses any run that would leave one out: `--changed`, `--except`, `--quick` (which drops the slow relay suite), or a named list missing one. It exits 2 and names what would be left out. It is for a deliberate full check, not for every release: before a push, run only what the change reaches, `tests/run.py --changed --report <file>` (decision: [test-what-changed](../decisions/test-what-changed.md)).
- **`--shards N`** splits the relay's end-to-end scripts (`SHARDABLE`) over N processes, each with a staged home and tmux socket of its own; their counts add up to a serial run's. The relay suite took 877.9 s serially and 257.9 s in 4 shards ([relay-suite-in-shards](../decisions/relay-suite-in-shards.md)).
- **The `tooling` suite** tests these: ending what a run started, the selection, the shards and the CI workflow.
- **CI** on GitHub Actions runs the repository checks and `tests/run.py --quick --except views workspace/check_workspace.py` on every push, in an Ubuntu 26.04 container ([ci-on-github-actions](../decisions/ci-on-github-actions.md)).
- **What `--changed` reaches since v3.0.7.** The `repo` component uses `relay` and `workspace`, because the views deck and the trial tools are built on them. So a relay, Workspace or palette change also runs the `views` and `qualification` suites under `--changed`.
- **CI installs `nodejs`** for the OpenCode plugin's replay tests (`OpenCodeTurns` in `tests/relay/runtime/test_review.py`).

## What to run

| Change | Run |
|---|---|
| Any change | `tests/run.py --changed --dry-run`, then `tests/run.py --changed`; `scripts/check-colours.py`, `scripts/check-clock.py` |
| Installer, manifests, configuration | `tests/run.py --quick` |
| Relay behaviour | `tests/run.py --shards 4 relay four safety conformance legacy-split`, for both shapes; for version 4 also `protocol relay-runtime selection` |
| The runner, `tools/ci/`, the CI workflow | `tests/run.py tooling repo` |
| Choosing the rules of a new relay, the Workspace's relay hooks | `tests/run.py selection workspace` |
| The OpenCode sandbox | `tests/run.py opencode` |
| The qualification tools (`tools/trials/`) | `tests/run.py qualification` |
| Colours, dialogs, menus | `tests/run.py palette menu menu-live` |
| Before a release | `tests/run.py --changed --report <file>` (only the suites the change reaches; never repeated after each small fix), `scripts/check-public.py --history --patterns <private file>`, and `tests/memory/starter/starter_checks.py --patterns <private file>` |

Run heavy suites through the machine's resource budget where one exists (`agent-budget run …`). Record the counts from the `--report` JSON in `docs/verification.md`, never from memory: found, executed, passed, failed, errors, failed as expected, passed unexpectedly and skipped. List the expected failures, the deferred scenarios and any required skip with its reason. `agent-budget` skips its exact checks while other jobs run; a release on a busy machine records that skip rather than calling it a pass.

## The suites of relay version 4

Each runs offline, in a scratch home, with no tokens and no screen:

| Suite | What it covers |
|---|---|
| `protocol` | The pure rules in `wb_relay.protocol` with a fake clock: the words and their grammar, the texts, the topologies (the pair, the four and a synthetic `lead-worker-checker`), the saved state, and rules such as READY, DONE, the human's turn, `PAIR-NOW`, drafts and the quiet ladder. |
| `relay-runtime` | `wb_relay.runtime` for both shapes: the journal, delivery and its uncertainty, crashes and reopens, which turn a hook event belongs to for Claude and Codex, urgent messages, hooks and `Route4`, and the regressions of the first v3.0.6 review (`test_review.py`). |
| `selection` | Choosing the rules of a new relay: the precedence, a damaged setting refused, the configs (a legacy config byte for byte as before), a rejected start that leaves nothing, the session's own reference files, the views, and whole version 4 sessions through the installed entry points. |
| `qualification` | The trial tools in `tools/trials/`: the evidence checker, the harness and fingerprints, the pre-flight with its ticket and the paid-run gate, and the restore drill, with stand-in agents on private sockets. No real model is called. |
| `workspace` | Includes `tests/workspace/v4/test_v4_workspace.py`: the Workspace's hook passes a version 4 relay's events on, a reopened version 4 relay of either shape comes back whole and paused, and its answer box names the question. |

The `conformance` suite runs every scenario written in version 4's words once per shape, through the protocol and through the real runtime, and `DEFERRED` is empty.

## Live tests

- Use the smallest models at the lowest effort, because they show forgotten words and mixed-up senders first. Run both shapes, all-Claude, all-Codex and mixed.
- Use a private tmux socket (`WORKSPACE_TMUX_SOCKET`), a scratch folder outside the repository, and stand-ins for power-off and save.
- Never change an agent's saved model or settings in a test. Answer a folder-trust question by hand, and dismiss an update prompt without updating.
- Every message a lead receives says who sent it (role and agent number). The test checks that the lead's replies show it knew.

**The qualification trial** is the live layer's gate before a new relay rule or default is switched on. The integration owner runs it with `tools/trials/run.py`, never the runner, and only with the ticket `tools/trials/preflight.py --claude-sessionstart` writes once the free pre-flight and the SessionStart probe have passed on the same candidate. It runs Claude Haiku 5.5 at low effort in every role, on one launch line whose isolation the pre-flight checks, with the owner's state fingerprinted before and after ([trials-haiku-only](../decisions/trials-haiku-only.md)). It does not cover the Codex watcher path; `tests/relay/runtime/test_codex.py`, `test_codex_fake.py` and `test_turns.py` cover that offline.
