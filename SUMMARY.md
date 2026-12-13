# Summary

The workbench has a sanitized source tree, a working installer and rollback, documentation and a completed Ubuntu 26.04 / GNOME 50 Wayland rehearsal. It is published on `main`, and changes to the setup it came from arrive as numbered updates.

## What is included

- Ghostty with JetBrains Mono at 10 pt, a pure black background and the matching shell/tool themes.
- The tmux workspace, Directory sidebar, a right-click menu that asks one thing per step, saved workspaces that reopen with their agents resumed, and the agent relay for two or four agents (orchestrator and coder, or orchestrator, researcher, auditor and coder).
- Version 4 of the relay, opt-in for new relays of both shapes: one engine and one set of words for the pair and the four, a journal per relay so a message is never lost or typed twice, and a sealed sandbox for OpenCode members. Choose it for one relay with `--protocol 4` on `agent-pair start` or `join`, or for every new relay on the PC with `agent-pair protocol 4` (`agent-pair protocol legacy` goes back). Legacy stays the default in v3.0.6, and a saved relay keeps its rules. See [using the workspace](docs/workspace.md).
- OpenCode as an optional third pair agent (`--only opencode`), always run in a bubblewrap sandbox and only in folders listed as public, and `agent-budget`, a shared resource budget that agents can start heavy jobs through.
- A shared memory for Claude Code and Codex with stable project markers and local snapshots. Folder renames retain the project memory name. It starts with no notes, only sixteen generic working rules (one marked block in `MEMORY.md` plus `rules/`), an empty `global/` for notes not tied to a project and `projects/` for those that are, and each relay role's rules under `relay-controls/`. `ai-memory tidy` moves the top-level notes of an older memory into `global/` and fixes every link to them inside the memory. A privacy gate keeps the starter free of personal content, and an existing memory keeps everything outside that one block.
- [Every text the relay types into an agent](docs/relay-texts.md), word for word, for two and four agents. It is generated from the relay's code and checked by a test.
- [A views deck](docs/views/index.html): every view in one story-deck, captured from the real programs on a private tmux server and a private virtual display, or rendered by the real code (relay texts, the menu tree, the palette). The agents' screens and the Directory are stand-ins, the usage and jobs tabs run on a sample machine (fixtures for every reading and the clock), the clipboard list is rendered from its own stylesheet and functions, and the memory slide shows what an installation leaves; each slide says which. `docs/views/build.py --check` (suite `views`) fails when the deck no longer matches the code.
- The Super+V clipboard history (version 2: search, a full preview and colour-coded ages) and the selected GNOME theme and dock settings.
- Faster tests and CI: `tests/run.py --changed` runs only the suites a change needs (with `--dry-run` it says which and why), `--shards 4` splits the relay suite over four isolated processes, the runner ends whatever a suite started, also when it is stopped, and a GitHub Actions workflow runs the repository checks and the quick suites on every push.
- Component manifests, upstream licences, configuration merges, backups, conflict-aware rollback and publication checks. The relay's and the Workspace's Python packages install as whole generations switched in through one link, services restart only when a file they read changed, and the installer will not change what a running relay reads unless told to (`--force-while-relay-runs`).

Personal notes, credentials, conversations, histories, machine tuning and account state are excluded. Existing memory is preserved apart from the one rules block. Agent permission and model choices stay as they are unless `--agent-policy full-access` is explicitly selected. Public installation reconstructs the machinery; restore your own memory from a separate private backup.

## Run or test it

From this checkout, preview without making changes:

```bash
./install.sh --check
```

On a supported Ubuntu desktop, apply it:

```bash
./install.sh --install
```

Open a new terminal and log out and back in once. Run `claude` and `codex` to sign in. Open Workspace from the applications menu or dock. In each project, run `ai-memory link` to register or reconnect its memory.

To try the file installation without altering your own setup:

```bash
trial_home=$(mktemp -d)
./install.sh --install --target-home "$trial_home"
./install.sh --rollback last --target-home "$trial_home"
```

The scratch folder is left for inspection. A real rollback uses `./install.sh --rollback last`; it checks for later edits before changing anything. Packages, agent CLIs and memory written afterwards stay.

## Verification and limits

The latest offline run, on 2026-12-13 for "Official release v3.0.6", ran every suite in release mode under the test-safety environment, with no safety problem. The environment gives no route to the real screen, tmux, power-off or home, and suites inherit only an allowlisted environment. Results:
- 1,745 tests passed, 0 failed, 0 errors;
- 13 known relay faults failed as expected (the conformance suite records them in advance; 9 of v3.0.1's 22 now pass);
- 11 tests skipped.

The one skip that counts against release mode is `agent-budget`. It skips its exact checks while other jobs run, and it last ran in full on 2026-12-11. The real VM rehearsal of 2026-10-11 passed installation, repeat installation, desktop menus, clipboard, memory rename/relink and snapshots, Park/restore (since removed), rollback and reinstall. See [the verification record](docs/verification.md) for counts, versions and scope.

Sign-ins and a pair of authenticated agents still need your accounts. Hardware-specific display and voice behavior were not tested in the VM. Only Ubuntu 26.04, GNOME 50, Wayland and amd64 are currently accepted for a real install.

[Installation](docs/install.md) explains merges and recovery. [Appearance](docs/appearance.md), [workspace use](docs/workspace.md), [shared memory](docs/memory.md) and [maintenance](docs/maintenance.md) document the setup and how to keep it public-safe.

## Known and left open

These are known and not fixed yet:

- Version 4 (opt-in) has two rare runtime cases and the trial tools two gaps, each fixed in v3.0.7 before the trials and before version 4 becomes the default: relay rows R98–R101.

- Version 3 of the four-agent relay has not been run live through a killed agent or a real reboot.
- When several questions are open at once, the answer box shows the oldest one, with no way to pick another.
- Under the legacy rules `PAIR-NOW` exists only for pairs, not for a relay of four. Version 4 has it in both shapes.
- The version-2 four-agent code still ships (in the relay's package, `wb_relay.legacy`), so a relay started under it keeps its rules (`protocol` in its `config.json`).
- A legacy pair's message that is queued but not yet typed into the agent lives in memory only, so it is lost if the relay process dies. A version 4 relay keeps it in its journal.
- The palette does not reach desktop notifications, window titles, what you type into an agent's chat, or the older forms with drop-down lists (the New pair window form).
- The relay conformance suite (`tests/relay/conformance/`) records 13 known relay faults as expected failures (22 in v3.0.1; v3.0.2 fixed nine). Among them: an inbox blocked by a failed message is not reported to anyone after you take over, a stale compaction reminder, and repair notes queued behind ordinary mail. They are fixed in the coming relay releases, and each case then turns into an ordinary pass.
- A relay started before v3.0.2 keeps naming the role files it writes to `~/.local/share/agent-pair/relay-controls/`; only relays started since name the installed copies in `~/ai-memory/relay-controls/v3/four/`.
- Version 4 is opt-in. The default switches in v3.0.7, after its live qualification trial; [the relay texts page](docs/relay-texts.md) gets the version 4 texts then, and a version 4 pair started from the menu does not show the one-time example of its new words until then.
- A sealed OpenCode sandbox still sees `~/.local/state/agent-pair/briefs` read-only, as a legacy one does. It holds every OpenCode member's brief on the machine.
- When `agent-pair` is not run from a terminal and `DISPLAY` or `WAYLAND_DISPLAY` is set but no display can be reached, it shows its error in a dialog that fails to open, so the message reaches no one. It should print to standard error then.
- The test runner cannot clean up after a SIGKILL: what its suite had started keeps running. A helper that leaves its process group and clears its environment cannot be found either; it is listed as left alone.
- In a version 4 relay, an OpenCode member's provider sends no turn or prompt ids, so after one of its turns ends unseen, each later delivery to it waits for the 300-second still-screen fallback and is closed as interrupted, never settled. The OpenCode plugin can send `prompt_id` in v3.0.7; the sandbox's bridge already passes it.
- The CI workflow has been checked by simulation (its steps tried in an Ubuntu 26.04 container, and a test that parses it) until its first real run on GitHub.
- CI's publication check leaves out one known finding, the author address of the old merge commit `3b113f3baa`, which stays in the published history. It is matched by commit and kind and counted, so the same fault anywhere else still fails.

The relay's other known limitations are listed in [using the workspace](docs/workspace.md).
