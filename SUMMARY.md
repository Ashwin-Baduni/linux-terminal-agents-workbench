# Summary

The workbench has a sanitized source tree, a working installer and rollback, documentation and a completed Ubuntu 26.04 / GNOME 50 Wayland rehearsal. It is published on `main`, and changes to the setup it came from arrive as numbered updates.

## What is included

- Ghostty with JetBrains Mono at 10 pt, a pure black background and the matching shell/tool themes.
- The tmux workspace, Directory sidebar, a right-click menu that asks one thing per step, saved workspaces that reopen with their agents resumed, and the agent relay for two or four agents (orchestrator and coder, or orchestrator, researcher, auditor and coder).
- OpenCode as an optional third pair agent (`--only opencode`), always run in a bubblewrap sandbox and only in folders listed as public, and `agent-budget`, a shared resource budget that agents can start heavy jobs through.
- A shared memory for Claude Code and Codex with stable project markers and local snapshots. Folder renames retain the project memory name. It starts with no notes, only eleven generic working rules (one marked block in `MEMORY.md` plus `rules/`) and each relay role's rules under `relay-controls/`. A privacy gate keeps the starter free of personal content, and an existing memory keeps everything outside that one block.
- [Every text the relay types into an agent](docs/relay-texts.md), word for word, for two and four agents. It is generated from the relay's code and checked by a test.
- The Super+V clipboard history (version 2: search, a full preview and colour-coded ages) and the selected GNOME theme and dock settings.
- Component manifests, upstream licences, configuration merges, backups, conflict-aware rollback and publication checks.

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

The latest offline run, on 2026-12-12 for "Official release v3.0.1", ran every suite in release mode under the test-safety environment, with no safety problem. The environment gives no route to the real screen, tmux, power-off or home, and suites inherit only an allowlisted environment. Results:
- 873 tests passed, 0 failed, 0 errors;
- 22 known relay faults failed as expected (the conformance suite records them in advance);
- 11 tests skipped.

The one skip that counts against release mode is `agent-budget`. It skips its exact checks while other jobs run, and it last ran in full on 2026-12-11. The real VM rehearsal of 2026-10-11 passed installation, repeat installation, desktop menus, clipboard, memory rename/relink and snapshots, Park/restore (since removed), rollback and reinstall. See [the verification record](docs/verification.md) for counts, versions and scope.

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
- The relay conformance suite (`tests/relay/conformance/`) records 22 known relay faults as expected failures. Among them: a failed delivery that an unrelated turn can settle, escalation notes that quote text not addressed to the lead, and a stale compaction reminder. They are fixed in the coming relay releases, and each case then turns into an ordinary pass.
- `PAIR-DONE` written by the orchestrator in a reply to the human is ignored, because the whole reply stays with the human. End the relay from its right-click menu (Unpair) instead.
- A relay of four still needs a task typed in its start box.
- A relay started now still writes its role files to `~/.local/share/agent-pair/relay-controls/` and names that folder. The installed copies in `~/ai-memory/relay-controls/v3/four/` are named by new relays from the next release.

The relay's other known limitations are listed in [using the workspace](docs/workspace.md).
