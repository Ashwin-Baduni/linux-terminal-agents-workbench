# Maintaining the public setup

This checkout is the only source of the setup, and a machine runs what it installs ([decisions/single-source.md](decisions/single-source.md)). The manifest names every installed file and where it goes. Agent accounts, conversations, memory notes, histories, backups, machine identifiers and hardware configuration are outside it.

From an edit to the machine:

1. Edit the files here, never the installed copies, together with their tests and docs.
2. Run the tests of what changed in a scratch home (below), and the checks.
3. Read what an install would change, install it, and confirm nothing is left, naming the same components each time (here, for a change to the Workspace and the relay):

   ```bash
   ./install.sh --check --only workspace,agents
   ./install.sh --install --only workspace,agents
   ./install.sh --check --only workspace,agents
   ```

4. Commit and push what was installed ([standards/process.md](standards/process.md#commits-and-releases)).

When `./install.sh --check` lists a file this checkout did not change, someone edited the installed copy. Move that change into this checkout and install again; never copy installed files back into the repository. `scripts/import-live.py --diff` shows such a file's differences line by line; its `--write` options belong to the retired live-to-repository direction. Keep extra private names in a pattern file outside this repository and pass `--patterns /path/to/private-patterns.txt` to the publication scanner.

While working, run only what the change reaches:

```bash
tests/run.py --changed --dry-run     # which suites, and why
tests/run.py --changed
```

Before a release, once ([standards/testing.md](standards/testing.md#what-to-run)):

```bash
tests/run.py --changed --wide --report <file>
tools/ci/checks.py
scripts/check-colours.py
scripts/check-clock.py
scripts/check-public.py --history --patterns /path/to/private-patterns.txt
git diff --check
```

Fix what fails and rerun only those suites, by name. Release mode, `WORKBENCH_ONLINE=1 tests/run.py --require-all --report <file>`, runs every suite and fails on a skip it does not declare optional; it is for a deliberate full check, not for every release. When a text, a menu or a rule changes, write the recorded files again ([standards/testing.md](standards/testing.md#regenerating-recorded-files)). `tests/run.py menu` checks every right-click menu path in an instant, and `tests/run.py menu-live` right-clicks in a real tmux client; it needs uv, which supplies the pyte terminal emulator, and reports itself as skipped without it. `tests/run.py palette` checks the one palette and that every hand-written copy of it agrees (the tmux labels, the Ghostty and Claude themes, the relay, the menu, the 24-hour settings), and drives the Workspace's own dialog with real key presses on a private virtual display; that part needs `xvfb` and `xdotool` and skips without them. No test can open a window on your screen: the runner gives the suites no `DISPLAY` and a `WAYLAND_DISPLAY` that leads nowhere. The README demos in `docs/media/` are drawn by `docs/media/make_demos.py`, with labels copied from the code; run it again when a menu label, a strip line or a colour changes. `tests/clipboard/run.sh` tests the clipboard extension in a throwaway headless GNOME Shell. A test-only extension drives it with a virtual keyboard and pointer, and screenshots are saved. It needs `gnome-shell`, takes a few minutes per screen size and is not part of `tests/run.py`. `WORKBENCH_ONLINE=1 tests/run.py installer` also downloads the official CLI installation scripts to check their interfaces. It does not execute those remote scripts. The same variable lets one OpenCode proxy test connect to opencode.ai. The runner stages the optional components too, so `tests/run.py opencode` tests the OpenCode sandbox (with bubblewrap installed) and `tests/run.py budget` tests `agent-budget`, its placement in the jobs pool with stand-ins for systemd, and how the relay reads its claims; one script briefly holds about 1.5 GB of memory. The normal tests use isolated scratch homes and local stand-ins for system changes and agent processes.

Update the manifests when adding an installed file or dependency. Preserve upstream licences and update `THIRD_PARTY_NOTICES.md` and `manifests/third-party.toml` when changing vendored material. Record real installation results separately from offline tests.

The publication scanner checks the working tree, reachable history and commit identities. It is a pattern check, so inspect the staged diff as well. Use a public or GitHub noreply commit identity before committing. A local commit is not a publication; pushing remains a separate action.

## Reproducing a revision

A Git revision fixes the shipped scripts, templates and vendored source. Ubuntu package repositories, snap channels and vendor CLI releases can change. Existing agent CLIs are kept; `--claude-version` and `--codex-version` choose a release only when the CLI is missing. The installed CLI versions are recorded locally. Ubuntu's package manager may install or update dependencies while satisfying a missing package, and native agent updaters follow their own settings.

Keep a private backup of your memory and other personal state separately. Reinstalling this public repository reconstructs the setup; it does not recover those files.
