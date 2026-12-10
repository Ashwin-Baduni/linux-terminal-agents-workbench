# Using the workspace

Open **Workspace** from the applications menu or dock. The Workspaces list shows the workspaces that are open now and the last five you closed, one row each, even when several share a folder. An open one reads Active with its number. A closed one says when it was last used, from "1 minute ago" to "7 days ago", and then the date. Choose one and click **Open**, or click **New** for a fresh workspace in a recent or any other folder.

Open windows never share a number, so Alt-Tab tells them apart: Workspace 1, Workspace 2 and so on, with Pair windows counted in the same sequence. A reopened workspace gets its old number back when that number is free. In Files, right-click a project folder and choose **Scripts → Open Workspace Here**. The command `work /path/to/project` opens the same workspace.

Each new workspace starts with two terminal panes, Agent 1 and Agent 2. **Split** adds Agent 3, Agent 4 and so on, taking the lowest free number in the workspace, so a closed pane's number comes back. A pane keeps its number when an agent starts in it or joins a relay, which tells two Claudes apart when you pair them. Click a pane to focus it and drag a border to resize it. The pane you are in has a heavy white border. **Show Directory** adds the file browser when you need it. Its top row shows the folder's path, and its bottom row has **↑ Up**, **⋯ Actions** and **✕ Close**. Close, or the q key, removes the pane at once.

## The right-click menu

Right-click any pane for a short first list at the pointer. Its rows say where they lead, and none carries an arrow:

- **Open** names the file under the pointer, paths with spaces included, and is dimmed when there is none. **Paste** and **Copy everything** follow.
- **Agents**, **Pairing agents**, **Split**, **Window view**, **Output**, **Files**, **Resources** and **Workspace** each lead to their own steps.
- **Close pane** sits at the bottom and asks first. On a relay member it offers that relay's controls before **Close it anyway**. While a PC shutdown countdown runs, **Cancel PC shutdown** appears above it.

Every step after the first list is one dialog in the middle of the screen. It shows the steps so far on top, like a folder path, then the choices, with **Back** and **Cancel**. Each step decides one thing, choices already made drop out, and rows that do not apply here are named in grey.

| Menu | What it offers |
|---|---|
| **Agents** | New conversation, Resume latest or Choose conversation, each for Claude or Codex · Go to agent · This agent: Interrupt turn, Quit to shell, Rename |
| **Pairing agents** | Relay N controls when the pane is in a relay · Pair two agents · Pair four agents · New pair window · When all relays finish |
| **Split** | Left, Right, Up or Down: a new numbered shell on that side |
| **Window view** | Enlarge pane or Restore size · Equalize panes · Arrange in columns, rows or a grid · Move pane · Show Directory · Switch window |
| **Output** | Read in Text Editor · Search output · Save output · Command history |
| **Files** | Find file · Search inside files · Git: Review changes, New working folder · Follow a log · Open folder in Files |
| **Resources** | System usage and Agent jobs, each in its own window · When all relays finish |
| **Workspace** | Open workspace · New workspace · Quit (it is saved) |

A new agent is only ever Claude or Codex: the menu asks no model or effort, since `/model` inside the agent does that.

## Agent relays

Sign in to Claude Code and Codex before starting a relay. A relay joins two or four agents that are already open in their panes, and one program, `agent-pair`, runs both shapes. Start one from **Pairing agents**: choose an agent for each role in turn, or a **New agent** (Claude or Codex), then give the task. **New pair window** opens a fresh window with two new agents instead. Every relay gets a strip of its own along the bottom, titled with its number and its members from the top of the hierarchy down, each name in its role's colour: `Relay 1 · Agent 1 → Agent 2`.

**Two agents.** Pairing connects an orchestrator and a coder. The orchestrator's reply to your task, and its replies to the coder's reports, become the coder's instructions. The coder's replies return to the orchestrator. Once the work is under way you can talk with either agent, and its answers stay with you. The relay keeps one message in flight. It ends when the orchestrator finishes a reply with a line that says only `PAIR-DONE`; the coder cannot end it. Unpair before starting a different Codex conversation with `/new` or `/resume`.

**Four agents.** **Pair four agents** asks for an orchestrator, a researcher and an auditor, and the last agent becomes the coder. The orchestrator agrees a plan with the researcher and hands it on with `PAIR-HANDOFF`. The auditor gives the coder one step at a time and sends the result up with `PAIR-DONE`, or a question with `PAIR-BLOCKED`, which the orchestrator may first take to the researcher with `PAIR-CONSULT`. The panes read `Orchestrator 1 · Agent 1`, `Researcher 1 · Agent 2` in teal, `Auditor 1 · Agent 3` in gold and `Coder 1 · Agent 4`. Typing to a member is private. A message that ends with `PAIR-PAUSE`, or **Pause relay**, lets the agent at work finish, and its checkpoint goes up the relay. **Resume** tells the lead of the current phase to carry on. The orchestrator and the auditor never write project files themselves. Every decision is kept in a small SQLite journal in the relay's folder, so after a crash the relay knows who owes what. `agent-pair join --task T --orchestrator-pane P --researcher-pane P --auditor-pane P --coder-pane P` starts one from a shell.

**Right-click on a relay strip** for one flat list of that relay's things and nothing else:

- **Question for you (1)** and **Notes for you (n)**, first, when there are some.
- **Pause relay** or **Resume relay**.
- **Position**: Top, Bottom, Left or Right.
- **Relay log** and **Conversation**.
- The PC row, always in the same place: **Shut down the PC when relays finish**, **Keep PC on when relays finish**, or **Cancel PC shutdown** with its time during the countdown.
- **Unpair relay**, which leaves the agents running as plain chats, or **End relay**, which stops them and asks first. Once a relay has finished, **Close relay strip** takes their place.

The same rows are under **Pairing agents → Relay N controls** in an agent's pane. Desktop notices from a relay are titled "Agent relay —", and relay members send no notice each time a turn finishes.

A few more words, each alone on the last line of a reply, let a relay run on its own for hours:

- `PAIR-WAIT` (or `PAIR-WAIT 20m`) sends nothing and checks in later, when the agent's own work is still running. In a relay of four, a `PAIR-WAIT` with nothing written above it is answered at once, telling the agent where its message goes.
- `PAIR-ASK` puts a question to you. Answer it with **Question for you** on the relay strip, or by typing in the orchestrator's pane. If no answer comes within fifteen minutes, the orchestrator picks the most sensible option itself and notes it.
- `PAIR-STUCK` says it truly cannot go on without you.
- `PAIR-NOW` gets an urgent message to a coder that is busy.
- `PAIR-SEND` at the end of an answer to you passes it on to the other agent.
- A line starting `PAIR-NOTE:` goes only to you. A note from the orchestrator that asks you something counts as a question too, but one that answers itself ("Is it verified? Only half.") does not.

You can also choose to shut the PC down when the relays finish, from the strip's PC row or **When all relays finish**. It is one choice for the whole PC: switch it on or off in any relay and every relay follows, and a new relay starts with it. The PC goes off only once every relay is done and nothing else is still working. A relay of four counts as done only after its agents' own `PAIR-DONE`, never after **End relay**. A fifteen-minute countdown first gives you time to keep it on, and each Relay label shows the choice in amber. When a relay ends, each agent still running hears that the relay is off. An agent that crashes is restarted on its own conversation, a few times an hour at most. A turn the pair depends on that stops on an error is tried again, even one you started, once you have left that agent alone for five minutes. When the coder's background work finishes after it has reported, the result goes straight to the orchestrator.

**Known limitations.** These turned up in live runs and are not fixed yet. None of them stops a relay from working:

- A Codex member that writes its full answer as commentary and only a short final message passes on just that short message.
- Restarting the relay program mid-run with Codex members can replay old Codex turns, so a message may be sent twice or set aside. Reopening a workspace, which revives the relay, is not affected.
- A pair's briefs do not tell each agent its own Agent number, so a summary may name a member by role and agent kind only.
- A coder reply that opens with a `PAIR-SEND:` line carrying a header can have its first line moved to the end.
- A relay joined with a task already given still opens with the line asking for the task once both agents say READY.
- Small models as auditors sometimes dictate whole files for the coder, and Codex coders sometimes end a report with `PAIR-DONE`. The report still reaches the right agent.

With the optional opencode component, OpenCode can be one of the two agents. OpenCode sends your prompts and code to a third-party model gateway, so it runs only in folders you list as public in `~/ai-memory/repo-visibility.md`. It always runs inside a sandbox that sees only that folder, has no sudo and reaches only the hosts in `~/.config/opencode-sandbox/allowed-hosts`. A sandboxed agent asks its partner for anything outside with a `NEED:` line. [Installing](install.md#opencode-optional) explains the setup.

**Copy everything** copies the available conversation or terminal history. Ordinary agent tabs get the mouse menu too when started through the installed shell wrappers. The Workspace's own dialogs are pure black with bold text, in the same colours.

## Closing and reopening

Nothing keeps running without a window. Closing a workspace with its X, or with **Workspace → Quit** in the right-click menu, stops its agents and saves it. A workspace the PC shut down is saved the same way. The save records the split, which agent was in which pane, its conversation, and each relay member's role.

Choose a closed workspace in the Workspaces list and click **Open**. It comes back as it was, and each agent is resumed on its conversation, so you can carry on typing. A relay of two or four comes back whole and paused, with the shutdown choice off. A relay that cannot come back whole, for example because a member's pane is gone, returns as plain chats, and a notice says why. Click **Resume relay** on its strip when you are ready. The lead hears that the relay is running again, and so does an agent that still owes a report. Only the last five closed workspaces are kept.

## Checking the setup

```bash
systemctl --user status workspace-monitor.service workspace-save.timer
ai-memory status
```

The monitor updates agent indicators and keeps the saved workspaces current. Blue means working (for the relay: Active). Green means finished. Red says what is needed from you: Permission required, Clarification requested, Stuck, Stalled, Unreachable or Error. Pale amber means a paused relay, with a 🟡 in the window title. Grey means ready, and dark grey stopped.

**Super+V** opens the clipboard list after the extension has loaded at login. Your copies are on the left, newest first, and the selected copy's full text is on the right. Type to search every copy. Click one, or press Enter, to copy it again. Esc, the ✕ or Super+V closes the list.

Each copy shows whether it is text, a link or a path, how many lines it has, and how long ago you copied it: green under fifteen minutes, blue under an hour, coral after that. The list has no fixed length. It keeps everything since you logged in, until the copies reach about 32 MB of text, and then the oldest go first. The newest 200 are listed, and search finds the older ones. It keeps text only, holds it in memory, survives a screen lock and forgets everything at logout. **Super+M** still opens notifications.
