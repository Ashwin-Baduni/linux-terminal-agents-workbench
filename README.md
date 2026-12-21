# Linux Terminal Agents Workbench

A pure black desktop terminal for coding. It works well with multiple agents too. Every colour has one meaning, so the state of everything reads at a glance.

## The workspace

![The workspace: right-click for the first list, then one choice per step in a dialog](docs/media/workspace.svg)

Everything is a right-click away. A short first list says where each row leads, and every step after it asks one thing in a dialog in the middle of the screen, with a way back.

## Multiple agents via relay

![Four agents in one relay: orchestrator, researcher, auditor and coder, with the relay strip below](docs/media/relay.svg)

The relay carries the work between your agents. Use the smallest team that helps.

- With two, you work out the plan with one agent while the other builds and tests it.
- With three, a researcher gives the orchestrator an independent view before it settles an open choice, and one coder takes the whole plan, builds and checks it, and returns one result.
- With four, an auditor also divides a long build, checks it and works through fixes with the coder, so the orchestrator hears only what needs its judgement.

Each agent stays separate, on the model that suits its work, and you can ask any of them anything at any time.

## Clipboard history

![Clipboard list: recent copies on the left, a preview of the chosen copy on the right](docs/media/clipboard.svg)

Super+V opens your clipboard history: your copies on the left, newest first, and a preview of the chosen copy on the right. Type to search, then click a copy or press Enter to copy it again. It keeps text only, in memory, and forgets it at logout.

## Workspaces that come back

![The Workspaces list: open workspaces, then the last seven closed, a gold star on each pinned one, each age in one colour](docs/media/workspaces.svg)

Close a workspace and it is saved. Open it again and everything is where you left it. Pin one and it stays in the list until you unpin it.

## One meaning per colour

![The colour key: one meaning for each colour](docs/media/colours.svg)

## What's inside

**Terminal.** Ghostty in pure black, with the same colours in every tool.

**Workspace.** Panes, a file browser and a right-click menu, all driven by the mouse.

**Agent relays.** Two, three or four visible agents that hand work to each other, each in its own pane. Click through the menus, the dialogs and the pairing walks in [the views deck](docs/views/index.html) (open the file locally). New relays run version 4, one engine and one set of words for every shape, with `PAIR-NOTHING`, `PAIR-FYI`, `PAIR-ACCEPT` and the rest in the pair too. `--protocol legacy` keeps the old rules for one relay, `agent-pair protocol legacy` for every new one on the PC.

**OpenCode, if you want it.** A third kind of agent for pairs. It stays in a sandbox and works only in folders you mark as public.

**Shared memory.** One memory your agents share, with the working rules they follow and each relay role's rules.

**Clipboard history.** Super+V, kept in RAM.

**GNOME look.** Dark Yaru blue and a dock that hides itself.

## Install everything

Made for Ubuntu 26.04 with GNOME 50 on Wayland.

```bash
git clone https://github.com/Ashwin-Baduni/linux-terminal-agents-workbench.git
cd linux-terminal-agents-workbench
./install.sh              # see what would change
./install.sh --install    # install it
```

The first line shows what would change. The second installs it and keeps a backup, so `./install.sh --rollback last` can undo it. Log out and back in once, then sign in to your agents.

**Updating.** In the clone, `git pull`, then `./install.sh --check` and `./install.sh --install`. Relays started under v4.1.1 or later keep running on their release while you update; new relays start on the newest. End running relays first only for the update to v4.1.1 itself, a relay on the older (legacy) rules, or a release whose notes say it changes what relays share. More in [install.md](docs/install.md#updating-a-machine-installed-from-a-clone).

## Just the clipboard

Works with GNOME 50 on Wayland, on any distribution: its metadata declares GNOME Shell 50 only, so another release refuses it until the list names that release.

```bash
git clone https://github.com/Ashwin-Baduni/linux-terminal-agents-workbench.git
cd linux-terminal-agents-workbench
uuid=clipboard-list@linux-terminal-agents-workbench
mkdir -p ~/.local/share/gnome-shell/extensions
cp -r payload/clipboard/$uuid ~/.local/share/gnome-shell/extensions/
glib-compile-schemas ~/.local/share/gnome-shell/extensions/$uuid/schemas
gsettings set org.gnome.shell.keybindings toggle-message-tray "['<Super>m']"
```

The last line moves GNOME's notification list to Super+M. Log out and back in, then switch the clipboard on in the Extensions app.

## More

- [Every view, in one deck](docs/views/index.html): the terminal, the Workspace with one to four agents, every menu and dialog, the relay of two, of three and of four, the memory folder, the clipboard and the colours, each captured or rendered from this code; its menus, dialogs and tabs answer a click (download it and open it in a browser).
- [Installing](docs/install.md): every option, what happens to your existing files and what a rollback covers.
- [Using the workspace](docs/workspace.md): menus, agent pairs and saved workspaces.
- [Shared memory](docs/memory.md): one place for both agents, and the rules it starts with.
- [What the relay types](docs/relay-texts.md): every text an agent gets from the relay, word for word.
- [Fonts and colours](docs/appearance.md): the exact values and where they live.
- [Maintaining the setup](docs/maintenance.md): imports, tests and publication checks.
- [Verification record](docs/verification.md): what was tested and how.

The memory starts with no notes of its own: only the shared working rules and each relay role's rules. This repository holds the setup and none of anyone's notes, accounts or conversations.

```bash
tests/run.py --quick     # install into a scratch home and test it
tests/run.py             # the same, plus the slower relay suite
tests/run.py --changed   # only the suites your change needs
```

The project's own code is MIT licensed. Bundled upstream material keeps its own licence, listed in `THIRD_PARTY_NOTICES.md`.
