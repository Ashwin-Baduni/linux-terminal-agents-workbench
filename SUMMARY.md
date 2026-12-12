# Summary

The workbench has a sanitized source tree, a working installer and rollback, documentation and a completed Ubuntu 26.04 / GNOME 50 Wayland rehearsal. It is published on `main`, and changes to the setup it came from arrive as numbered updates.

## What is included

- Ghostty with JetBrains Mono at 10 pt, a pure black background and the matching shell/tool themes.
- The tmux workspace, Directory sidebar, a right-click menu that asks one thing per step, saved workspaces that reopen with their agents resumed, and the agent relay for two or four agents (orchestrator and coder, or orchestrator, researcher, auditor and coder).
- OpenCode as an optional third pair agent (`--only opencode`), always run in a bubblewrap sandbox and only in folders listed as public, and `agent-budget`, a shared resource budget that agents can start heavy jobs through.
- An empty shared-memory system for Claude Code and Codex, stable project markers and local snapshots. Folder renames retain the project memory name.
- The Super+V clipboard history (version 2: search, a full preview and colour-coded ages) and the selected GNOME theme and dock settings.
- Component manifests, upstream licences, configuration merges, backups, conflict-aware rollback and publication checks.

Personal notes, credentials, conversations, histories, machine tuning and account state are excluded. Existing memory is preserved. Agent permission and model choices stay as they are unless `--agent-policy full-access` is explicitly selected. Public installation reconstructs the machinery; restore your own memory from a separate private backup.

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

The latest offline run, on 2026-12-12 for "Official release v3", ran every suite under the new test-safety environment (no route to the real screen, tmux, power-off or home) with no safety problem. It passed the repository, publication, test-safety, component-map, boundary and standards checks, the installer, memory, copy and OpenCode suites, all nine workspace scenarios, the reopen, numbered-pane, open-path and foreign-agent tests, the right-click menu tests (also in a real tmux client), the palette and own-dialog tests, the four-agent relay tests for versions 2 and 3, the relay input-safety tests and 169 offline relay tests. The `agent-budget` suite last ran in full on 2026-12-11. The real VM rehearsal of 2026-10-11 passed installation, repeat installation, desktop menus, clipboard, memory rename/relink and snapshots, Park/restore (since removed), rollback and reinstall. See [the verification record](docs/verification.md) for counts, versions and scope.

Sign-ins and a pair of authenticated agents still need your accounts. Hardware-specific display and voice behavior were not tested in the VM. Only Ubuntu 26.04, GNOME 50, Wayland and amd64 are currently accepted for a real install.

[Installation](docs/install.md) explains merges and recovery. [Appearance](docs/appearance.md), [workspace use](docs/workspace.md), [shared memory](docs/memory.md) and [maintenance](docs/maintenance.md) document the setup and how to keep it public-safe.

## Known and left open

These are known and not fixed yet:

- Version 3 of the four-agent relay has not been run live through a killed agent or a real reboot.
- When several questions are open at once, the answer box shows the oldest one, with no way to pick another.
- `PAIR-NOW` exists only for pairs, not for a relay of four.
- The version-2 four-agent code still ships in `agent-pair`, so a relay started under it keeps its rules (`protocol` in its `config.json`).
- A pair's message that is queued but not yet typed into the agent lives in memory only, so it is lost if the relay process dies.
- The palette does not reach desktop notifications, window titles, what you type into an agent's chat, or the older forms with drop-down lists (the New pair window form).

The relay's other known limitations are listed in [using the workspace](docs/workspace.md).
