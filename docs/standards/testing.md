# Testing

Tests exercise this checkout, installed into a scratch home, and nothing else. They must never reach the real desktop, the real home, the owner's tmux sessions or the power button, even when a test is wrong or stops halfway. Rule S6 in [AGENTS.md](../../AGENTS.md).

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
11. **Another program's screen comes from the real one.** A stand-in that draws a client's screen copies a frame saved from the real client (letters and digits masked, the styling kept), and a test reads the saved frames. A stand-in drawn from a description once let the typing guard miss Codex's real input box, with every test green.

What enforces these today, in `tests/support.py` and `tests/run.py`:
- **Environment:** suites inherit only an allowlist of the caller's environment (no `AGENT_PAIR_*`, `WORKSPACE_*`, `PYTHONPATH`, `XDG_*_HOME` or session pointers), with a private `TMPDIR`.
- **Home and screen:** the staged home, `check_home()` refusing the real home and anything inside it, no `DISPLAY`, a dead `WAYLAND_DISPLAY`, and `listbox.py`'s own refusal without a display.
- **tmux and stand-ins:** a private tmux folder and socket, and traps for power-off, dialogs, notifications, `systemctl` and the live socket.
- **Leftovers:** each suite script runs in a session and process group of its own, with `WORKBENCH_TEST_RUN=<a random id>` in its environment. After it, whatever is left in a process group the runner created, or carries that exact entry, is listed, ended and fails that suite; the final cleanup checks again. A process that only names the run's scratch folder (a `tail -f` of a test log, a shell inside it) is never signalled and is listed under "Left alone". When the runner gets SIGTERM, SIGINT or SIGHUP, it does the same for the running suite, removes the scratch folder and exits with 128 plus the signal's number. Only SIGKILL leaves what was running ([runner-ends-what-it-starts](../decisions/runner-ends-what-it-starts.md)).
- **Counts:** per suite the runner reports found, executed, passed, failed, errors, failed as expected, passed unexpectedly and skipped. `--report FILE` writes them as JSON, and `--require-all` (release mode) fails on any skip it does not declare optional. The JSON also gives each script's `shards`, the `--changed` selection under `changed` (with, per suite, the paths and the rule that chose it, the base, the forcing paths and any label proof), what `--except` left out under `left_out`, and the signal that stopped the run under `interrupted`.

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

- **`--changed [BASE]`**, while you work, is the narrow selection for the files changed since BASE (default `origin/main`, from the merge base, uncommitted changes included). A suite runs when a changed file matches its declared inputs (`[selection.inputs]` in `manifests/architecture.toml`), when one of its tests reads the file directly (`[selection.readers]`, and the views deck's own inventory), or when the file is one of its own scripts. `repo` and `standards` always run; their mere presence does not count as a match, but a file that is one of their declared inputs is matched. A file that matches nothing selects the wide set for it, and the report names the file. A `[run-everything]` path runs every suite. A base git cannot resolve stops with exit 2 rather than guessing.
- **`--changed --wide`**, once before a release, is the wide selection, which contains the narrow one: the suites of the components that own the changed files and of every component that uses them, the contract and agreement tests of the changed components, and the direct readers. A file no component owns runs every suite, and a component with no suite of its own runs `installer` and `repo` ([changed-two-selections](../decisions/changed-two-selections.md)).
- **The direct list**, in both selections: a file listed under `[selection.direct]` (records, documents, drawings, the deck's own files, the colour allowlist, the dialog stylesheet, three standalone test scripts) runs `repo`, `standards`, the suites that declare it an input or own it as a script, its direct readers and the suites its entry names, and is never walked through the components that use it. `release.py` joins it only when its diff against the same base proves that the one canonical label literal is all that changed. Run-everything paths and files no component owns are checked first. The report gives, per suite, the paths that put it there and the rule (normal, always, direct, proved label, forced), with the base, the forcing paths and the label proof ([a-small-release-tests-little](../decisions/a-small-release-tests-little.md)).
- **The list proof**, in the narrow selection only: when `tests/run.py` differs from the base only by new script names in suites it had, or `manifests/architecture.toml` only by new entries in component `tests`, `[selection.inputs]` or `[selection.readers]`, that file runs `repo`, `standards`, `tooling` and the suites whose lists grew instead of every suite, and every other changed file takes its choice under the old map and the new one together. Anything else in either file, a mode or link change or a missing base runs everything, and so does `--wide` ([a-longer-list-is-not-a-new-runner](../decisions/a-longer-list-is-not-a-new-runner.md)).
- **Observed reads.** A run watches which shipped files of its staged home each script read, records them per script in the report (`reads`, `reads_unknown`, `observed`) and ends with a few lines that count, by folder, the reads the map does not declare and those the narrow choice would leave a script out for; the report names each file (`observed_gaps`). Loading a file is not testing it, and the wide gate covers what the narrow choice leaves out. It is a finding aid: it changes no choice and fails nothing, and it does not see a file that is only looked for, a branch not taken or a read in the checkout ([reads-are-observed](../decisions/reads-are-observed.md)).
- **`--dry-run`** with `--changed` prints the chosen suites and why, runs nothing, and on its last line says what `--wide` would add.
- **`--except SUITE|SCRIPT`** leaves named suites or single scripts out and says so.
- **A planned batch of releases is tested once.** For a planned batch with one install and push, run each change's failing example at its step, then run wide once against the commit before the batch, covering every change in the final candidate, and record earlier commits as tested together only. An intermediate install or push ends the batch and requires its own gate ([a-small-release-tests-little](../decisions/a-small-release-tests-little.md)).
- **Release mode (`--require-all`) runs every suite.** It refuses any run that would leave one out: `--changed`, `--except`, `--quick` (which drops the slow relay suite), or a named list missing one. It exits 2 and names what would be left out. It is for a deliberate full check, not for every release: before a push, run the wide selection once, `tests/run.py --changed --wide --report <file>` (decision: [test-what-changed](../decisions/test-what-changed.md)).
- **The pool.** A run of several scripts, or of one that splits, runs them side by side as units ([a-pool-of-test-runners](../decisions/a-pool-of-test-runners.md)): a unit is a script, or one part of a long script (`SPLITS` in `tests/run.py`), in a child runner with a scratch root, home, traps, tmux folder and socket, counts, marker and process groups of its own. Three units a thread of the budget offered (`AGENT_BUDGET_THREADS`) run at once, at most 36, fewer for a small claim of memory, 8 without an offer; `--jobs N` decides instead. It sets the pool's places, not its threads: under a budget leave it out and give the threads to `agent-budget run --threads` alone, and the first line of the run says so when `--jobs` gives fewer places than the budget offers. The longest start first. `test_agent_budget.py` and the cleanup self-test look at every process, so each gets a process list of its own (bubblewrap). The cleanup of the safety self-test and the tests that measure the machine run after the pool, one at a time, each with its reason; where bubblewrap does not work, so do the two that look at every process. A run started inside a suite opens no pool unless it asks for one.
- **The options, exactly.** `--serial` is one unsplit script at a time, the way back and the form of an isolated rerun; it is refused with `--lanes`, with `--jobs` above 1 and with `--shards` above 1. `--shards N` splits every script of `SPLITS` into N parts instead of its own number. `--lanes` is accepted for one release as a name for the pool. `--scripts PATH ...` runs exactly the named scripts, each as `SUITES` lists it; an unknown path or a duplicate is refused, and so is `--scripts` with suites, `--changed`, `--except` or `--require-all`. `--dry-run` and an empty selection start no child. The first line of a run says its mode and why, and a narrow selection equal to the wide one says so: do not run both on one tree.
- **Splitting a script.** A script joins `SPLITS` only with the same tests and outcomes split as unsplit (`python3 tools/ci/pool.py compare A.json B.json [SCRIPT ...]` compares two reports by script and test id, with multiplicity). The parts are dealt from the script's own listing; a listing that fails, is empty or is cut short fails the script, which is never run whole instead.
- **Evidence.** A unittest script's record lists every test's id and outcome (a subtest's and a class's or module's as what they are) and the tests it began. A missing or invalid record fails the script, whatever it exited with and whatever it printed; a shard must begin exactly the tests it was given, counted with multiplicity. `COUNTED_FROM_OUTPUT` names the two scripts counted from their printed PASS, FAIL and SKIP lines by design. A unit counts only when its process has exited, its output is closed, its exit fits its report and both safety passes are done, and nothing that runs alone starts while a cleanup is uncertain.
- **The report** adds per script its start and end on the shared clock and the scripts that overlapped it; per unit its times; per run `wall_seconds`, the processor and memory pressure over the pool (`/proc/pressure`, `unknown` where it cannot be read; a diagnostic, not a proof of isolation) and, for a wide run, `shadow`: what the narrow selection, and the changed files' inputs and readers alone, would have run, and for each failure whether each held it. The shadow is never acted on.
- **A failure in the pool** fails the run and is never turned green. The runner prints the command that runs the script alone (`tests/run.py --scripts <path>`); keep both reports. A pass alone means "load suspected", and `docs/verification.md` gives both. A test that fails only under load twice goes on the alone list with a failure-table row; its waits are not relaxed.
- **Known limit: one whole run at a time.** Two whole test runs at the same time are not made safe (R208). New tests know their helpers by pid and start time, and a test that depends on how fast the machine is waits for what it measures (processor time gained), not for a time on the clock.
- **The `tooling` suite** tests these: ending what a run started, the two selections, the shards and the pool.
- **Nothing runs on GitHub.** The checks and the suites run on the developer's machine before a release ([checks-run-locally](../decisions/checks-run-locally.md)). `tools/ci/checks.py` runs the map, manifest, import-boundary and lint checks; the lint check needs `uvx` (or a `ruff` of the pinned version) and fails, saying it did not run, without one.
- **What `--changed --wide` reaches.** The `repo` component uses `relay` and `workspace`, because the views deck and the trial tools are built on them. So a relay, Workspace or palette change runs the `views` and `qualification` suites under `--wide`; the narrow selection runs `views` only for a file the deck is built from.
- **`nodejs`** is needed for the OpenCode plugin's replay tests (`OpenCodeTurns` in `tests/relay/runtime/test_review.py`).

## What to run

| Change | Run |
|---|---|
| Any change, while working | `tests/run.py --changed --dry-run`, then `tests/run.py --changed`; `scripts/check-colours.py`, `scripts/check-clock.py` |
| Installer, manifests, configuration | `tests/run.py --quick` |
| Relay behaviour | `tests/run.py --shards 4 relay four safety conformance legacy-split`, for every shape; for version 4 also `protocol relay-runtime selection` |
| The runner, `tools/ci/` | `tests/run.py tooling repo` |
| Choosing the rules of a new relay, the Workspace's relay hooks | `tests/run.py selection workspace` |
| The OpenCode sandbox | `tests/run.py opencode` |
| The qualification tools (`tools/trials/`) | `tests/run.py qualification` |
| Colours, dialogs, menus | `tests/run.py palette menu menu-live` |
| Before a release | once: `tests/run.py --changed --wide --report <file>`, which runs in the pool (never repeated after each small fix: rerun only the suites that failed; for a planned batch, once at its end with `--changed=<the commit before the batch>`), `tools/ci/checks.py`, `scripts/check-colours.py`, `scripts/check-clock.py`, `scripts/check-public.py --history --patterns <private file>`, and `tests/memory/starter/starter_checks.py --patterns <private file>` |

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

The `conformance` suite runs every scenario written in version 4's words through the protocol and through the real runtime, and `DEFERRED` is empty. Each scenario is written for one shape; nothing yet forces a twin for the other. Tests added since v4.0.1 loop over both shapes in the same test.

## Regenerating recorded files

Some files are written by a command from the code and checked by a test. When a text, a menu or a rule changes, write them again with their command, read the diff, and commit it with the change:

| Recorded file | Command | Checked by |
|---|---|---|
| The relay's role files, `templates/memory/relay-controls/` | `python3 scripts/build-relay-controls.py` | `tests/agents/test_controls_projection.py` (suite `projection`) |
| The relay texts page, `docs/relay-texts.md` | `python3 scripts/build-relay-texts-doc.py` | `tests/relay/legacy_golden/test_texts_doc.py` (suite `conformance`) |
| The golden texts of the older rules, `tests/relay/legacy_golden/golden/` | `python3 tests/relay/legacy_golden/golden_render.py --write` | `tests/relay/legacy_golden/test_legacy_golden.py` |
| The recorded traces, `tests/relay/legacy_split/traces/` | `python3 tests/relay/legacy_split/traces.py --write` | `tests/relay/legacy_split/test_traces.py` (suite `legacy-split`) |
| The views deck, `docs/views/index.html` and `views.json` | `python3 docs/views/build.py` (about a minute; through `agent-budget run` where it is installed), last, after the others | `docs/views/build.py --check` (suite `views`) |
| The README demos, `docs/media/` | `python3 docs/media/make_demos.py` | review |

## Live tests

- Use the smallest models at the lowest effort, because they show forgotten words and mixed-up senders first. Run both shapes, all-Claude, all-Codex and mixed.
- Use a private tmux socket (`WORKSPACE_TMUX_SOCKET`), a scratch folder outside the repository, and stand-ins for power-off and save.
- Never change an agent's saved model or settings in a test. Answer a folder-trust question by hand, and dismiss an update prompt without updating.
- Every message a lead receives says who sent it (role and agent number). The test checks that the lead's replies show it knew.

**The qualification trial** is the live layer's gate before a new relay rule or default is switched on. The integration owner runs it with `tools/trials/run.py`, never the runner, and only with the ticket `tools/trials/preflight.py --claude-sessionstart` writes once the free pre-flight and the SessionStart probe have passed on the same candidate. It runs Claude Haiku 5.5 at low effort in every role, on one launch line whose isolation the pre-flight checks, with the owner's state fingerprinted before and after ([trials-haiku-only](../decisions/trials-haiku-only.md)). A trial agent has no tool: the probe fails when Claude's debug log names an MCP server, and the checker fails a run whose transcript shows a tool given or called. A trial is **strict** (the default: a quiet machine, no owner relay running, every fingerprint unchanged) or **sealed** (`--isolation sealed`: its tmux, install, hooks and agents inside one bubblewrap namespace beside a working relay, whose folder changes are counted as unattributed); the rehearsal, the ticket, the run and the checker all use the same mode, and a mix fails ([trial-isolation](../decisions/trial-isolation.md)). It does not cover the Codex watcher path; `tests/relay/runtime/test_codex.py`, `test_codex_fake.py` and `test_turns.py` cover that offline.
