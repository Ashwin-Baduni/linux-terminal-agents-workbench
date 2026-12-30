# MARI

**Multi-Agent Relay Interface**

Run multiple AI agents side by side in a single Linux terminal. Give them a goal and watch them work together. Each agent has its own role while an advanced relay carries the work between them and keeps track of every request. You can jump in and talk to any of them whenever you like.

Around them is a workspace built for running many agents at once. Colours tell you what is happening before you read a word. Your agents share one memory. Everything you need is a right-click away.

![Four agents in one relay: orchestrator, researcher, auditor and coder, with the relay strip below](docs/media/relay.svg)

## A team that passes work along

Open as many agents as your screen has room for. When a job needs teamwork you can connect up to four of them in a relay.

| Team | How they work |
|---|---|
| **Two agents** | One plans the work and the other builds and tests it. |
| **Three agents** | A researcher joins to give the planner an independent view. |
| **Four agents** | An auditor joins to split up bigger jobs and check the results. |

You never have to copy messages from one agent to another. The relay delivers them and gives every request a number that stays open until it is answered. If an agent goes quiet the relay checks in on it. If an agent needs a decision its question comes to you.

You can read the whole conversation between your agents at any time. You can also pause the relay and carry on later.

## Colours that tell you what is happening

![The colour key: one meaning for each colour](docs/media/colours.svg)

When several agents work at once you should not have to read every pane to know what is going on. MARI uses semantic colour coding, which means that every colour stands for something.

| Colour | Role | | Colour | State |
|---|---|---|---|---|
| Purple | Orchestrator | | Blue | Working |
| Teal | Researcher | | Green | Finished |
| Gold | Auditor | | Amber | Paused |
| Coral | Coder | | Red | Needs you |
| Rose | You | | White | Worth reading |

The same colours follow you through the panes and menus and into the relay and the clipboard. Learn them once and you can read the whole screen at a glance. It all sits on pure black so the colours stand out.

## One memory for all your agents

Tell one agent how you like things done and the others know it too. MARI creates a folder called `ai-memory` in your home folder and your agents read from it and write to it as they work.

```text
~/ai-memory/
  MEMORY.md         the index that loads into every session
  global/           what your agents know about you and how you work
  projects/         what they learn about each project
  rules/            how they should work
  relay-controls/   how they talk to each other in a relay
```

A decision you make with one agent today can guide another one next week. You don't have to explain it twice.

The notes are plain Markdown files that you can open and edit yourself. They stay on your computer and a local history saves changes every 15 minutes, so you can bring back an earlier version. Your memory starts empty and grows with you.

## A workspace you drive with the mouse

![The workspace: right-click for the first list, then one choice per step in a dialog](docs/media/workspace.svg)

Right-click any pane to start an agent or open a file. Split the screen and drag the borders until it looks right. There are no tmux shortcuts to learn. Each menu asks one thing at a time and always gives you a way back.

![The Workspaces list: open workspaces, then the last seven closed, a gold star on each pinned one, each age in one colour](docs/media/workspaces.svg)

Close a workspace when you are done for the day. Open it again and your agents are back in their places with their conversations. A relay comes back paused and waits for you to resume it. Pin the projects you return to most and they stay in the list.

## A clipboard that remembers

![Clipboard list: recent copies on the left, a preview of the chosen copy on the right](docs/media/clipboard.svg)

Working with agents means copying a lot of text. Press **Super+V** to see everything you copied recently with a full preview beside it. Type to search and click a copy to use it again.

It keeps text only and holds it in memory. When you log out it is gone.

## Leave them to it

Give your agents a long job and walk away. They leave notes for you as they go. A built-in resource budget gives each heavy job its own memory limit, so a runaway job is stopped without ending the others. You can even have the PC shut itself down once every relay has finished.

## Install

You need **Ubuntu 26.04** with GNOME 50 on Wayland and an amd64 computer. MARI works with Claude Code and Codex and installs them if they are missing. You sign in with your own accounts.

```bash
git clone https://github.com/Ashwin-Baduni/multi-agent-relay-interface.git
cd multi-agent-relay-interface
./install.sh              # see what would change
./install.sh --install    # install it
```

The first run only shows you the plan. The second one installs everything and backs up the files and settings it changes. Log out and back in once, then run `claude` and `codex` to sign in.

You can also [install only the parts you want](docs/install.md#options). To undo the file and settings changes run `./install.sh --rollback last`.

## Start your first relay

1. Open **Workspace** from your applications menu. Click **New** and pick a project folder.
2. Right-click a pane and choose **Pairing agents**, then **New pair window**.
3. Pick an agent for the orchestrator and one for the coder.
4. Type a small task and click **Start**.

Try something like this:

> Look through this project and suggest one improvement. Explain it to me before you change anything.

The strip below your agents shows who has the work. Right-click it to read their conversation or pause the relay. There is more in [using the workspace](docs/workspace.md).

## Make it yours

MARI is open source under the MIT licence, so fork it and shape it the way you like.

On another Linux system the installer stops before it changes anything. Your own agent can help you adapt it. Start with this:

```text
Clone https://github.com/Ashwin-Baduni/multi-agent-relay-interface
Read README.md, AGENTS.md and docs/install.md.
Compare what it needs with my system.
Show me your plan for adapting it before you change anything.
```

## Update

```bash
git pull
./install.sh --check
./install.sh --install
```

Running relays normally stay on the version they started with. The [update notes](docs/install.md#updating-a-machine-installed-from-a-clone) list the exceptions.

## Documentation

| | |
|---|---|
| [Interactive tour](docs/views/index.html) | Click through the menus and dialogs. Download it and open it in a browser. |
| [Installing](docs/install.md) | Every option and what happens to your existing files |
| [Using the workspace](docs/workspace.md) | Menus, relays and saved workspaces |
| [Shared memory](docs/memory.md) | How your agents store and share what they know |
| [Fonts and colours](docs/appearance.md) | The exact values and where they live |
| [Relay messages](docs/relay-texts.md) | Every text an agent gets from the relay |
| [Maintenance](docs/maintenance.md) | How the project is organised and tested |
| [Verification](docs/verification.md) | What was tested and how |

Bundled third-party software keeps its own licence. See the [third-party notices](THIRD_PARTY_NOTICES.md).
