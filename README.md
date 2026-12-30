# MARI

**The Multi-Agent Relay Interface.** Claude Code and Codex work as one visible team in your Linux terminal. Each agent has its own pane, a relay carries the work between them, and you can talk to any of them at any time.

![Four agents in one relay: orchestrator, researcher, auditor and coder, with the relay strip below](docs/media/relay.svg)

You give the team one task. The agents plan it, build it and check each other's work while you watch. Nothing runs hidden, and everything is a right-click away.

## Pick the size of your team

Use the smallest team that helps.

- **One agent** is enough for a straightforward job.
- **Two agents:** you work out the plan with one while the other builds and tests it.
- **Three agents:** a researcher gives the orchestrator an independent view before it settles an open choice, and one coder builds and checks the whole plan.
- **Four agents:** an auditor also divides a long build, checks it and works through fixes with the coder, so the orchestrator hears only what needs its judgement.

Each agent keeps its own conversation and runs on the model that suits its work. The relay numbers every request and keeps it open until it is answered. When an agent needs you, its question waits where you can see it.

## The interface

![The workspace: right-click for the first list, then one choice per step in a dialog](docs/media/workspace.svg)

It runs on tmux, and you drive it with the mouse. Right-click for a short list of where to go. After that, every step asks one thing in a dialog, with a way back.

![The Workspaces list: open workspaces, then the last seven closed, a gold star on each pinned one, each age in one colour](docs/media/workspaces.svg)

Close a workspace and it is saved. Open it again and the panes, conversations and relay come back, with the relay paused until you resume it. Pin one and it stays in the list.

![The colour key: one meaning for each colour](docs/media/colours.svg)

Every colour has one meaning, so you can read the state of everything at a glance.

## Install

Made for and tested on **Ubuntu 26.04 with GNOME 50 on Wayland**, on an amd64 computer. You need your own Claude or Codex account. The installer adds both command-line tools if they are missing.

```bash
git clone https://github.com/Ashwin-Baduni/multi-agent-relay-interface.git
cd multi-agent-relay-interface
./install.sh              # see what would change
./install.sh --install    # install it
```

The first line of the installer only shows its plan. The second applies it and keeps a backup, so `./install.sh --rollback last` can undo the file and settings changes. Log out and back in once, then run `claude` and `codex` to sign in.

It sets up a whole desktop terminal, not only the relay. To choose the parts you want, see [the options](docs/install.md#options).

## Your first relay

1. Open **Workspace** from the applications menu, click **New** and pick a project folder.
2. Right-click a pane and choose **Pairing agents**, then **New pair window**.
3. Pick Claude or Codex for the orchestrator, then for the coder.
4. Type a small task, such as "Read this project and suggest one improvement", and click **Start**.

The strip under the agents shows who has the work. Type into either pane whenever you want to ask something or change direction. [Using the workspace](docs/workspace.md) covers the rest.

## Another system? Ask your agent

This is a personal project, made the way I like it and shared as it is. I don't plan to support other systems. On anything but the system above, the installer stops before it changes anything.

You already have an agent, though, so let it do the work. Give it this:

```text
Clone https://github.com/Ashwin-Baduni/multi-agent-relay-interface and read README.md, AGENTS.md and docs/install.md.
Compare what it needs with my system, then show me your plan for adapting it before you change anything.
```

If you like the result, fork it and make it yours. The licence is MIT. I'm not taking code changes into this version.

## What else comes with it

- **Terminal:** Ghostty in pure black, with the same colours in every tool.
- **Shared memory:** one memory for all your agents, with the working rules they follow. It starts with no notes.
- **Clipboard history:** Super+V opens your recent copies, with search and a preview. It keeps text only, in memory, and forgets it at logout.
- **GNOME look:** dark Yaru blue and a dock that hides itself.
- **OpenCode, if you want it:** a third kind of agent for pairs. It stays in a sandbox and works only in folders you mark as public.

![Clipboard list: recent copies on the left, a preview of the chosen copy on the right](docs/media/clipboard.svg)

## Updating

Run `git pull` in the clone, then `./install.sh --check` and `./install.sh --install`. Running relays normally stay on the release they started with. The [update notes](docs/install.md#updating-a-machine-installed-from-a-clone) name the exceptions.

## Documentation

- [Every view, in one deck](docs/views/index.html): the menus, dialogs and relays, to click through. Download it and open it in a browser.
- [Installing](docs/install.md): every option, what happens to your existing files and what a rollback covers.
- [Using the workspace](docs/workspace.md): menus, relays and saved workspaces.
- [Shared memory](docs/memory.md): one place for your agents, and the rules it starts with.
- [What the relay types](docs/relay-texts.md): every text an agent gets from the relay, word for word.
- [Fonts and colours](docs/appearance.md): the exact values and where they live.
- [Maintaining it](docs/maintenance.md): imports, tests and publication checks.
- [Verification record](docs/verification.md): what was tested and how.

The project's own code is MIT licensed. Bundled upstream material keeps its own licence, listed in [THIRD_PARTY_NOTICES.md](THIRD_PARTY_NOTICES.md).
