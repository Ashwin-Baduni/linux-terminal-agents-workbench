# Using the workspace

Open **Workspace** from the applications menu or dock. The Workspaces list shows the workspaces that are open now and the last five you closed, one row each, even when several share a folder. An open one reads Active with its number. A closed one says when it was last used, from "1 minute ago" to "7 days ago", and then the date. Choose one and click **Open**, or click **New** for a fresh workspace in a recent or any other folder.

Open windows never share a number, so Alt-Tab tells them apart: Workspace 1, Workspace 2 and so on, with Pair windows counted in the same sequence. A reopened workspace gets its old number back when that number is free. In Files, right-click a project folder and choose **Scripts → Open Workspace Here**. The command `work /path/to/project` opens the same workspace.

Each new workspace starts with two terminal panes. Click a pane to focus it and drag a border to resize it. The pane you are in has a heavy white border. Right-click for **Agents…**, **Pair two agents…**, **Project / review…**, **Layout / output / resources…** and **Workspaces…**. **Show Directory** adds the file browser when you need it. Its top row shows the folder's path, and its bottom row has **↑ Up**, **⋯ Actions** and **✕ Close**. Close, or the q key, removes the pane at once.

Sign in to Claude Code and Codex before starting a pair. Pairing connects an orchestrator and a coder. The orchestrator's final replies become the coder's instructions, and the coder's replies return to the orchestrator. The relay keeps one message in flight. Use **Pair controls…** to manage a running pair. The relay ends when the orchestrator finishes a reply with a line that says only `PAIR-DONE`; the coder cannot end it. Unpair before starting a different Codex conversation with `/new` or `/resume`.

A few more words, each alone on the last line of a reply, let a pair run on its own for hours:

- `PAIR-WAIT` (or `PAIR-WAIT 20m`) sends nothing and checks in later, when the work is still running.
- `PAIR-ASK` puts a question to you. You answer through **Pair controls…**. If no answer comes within fifteen minutes, the orchestrator picks the most sensible option itself and notes it.
- `PAIR-STUCK` says it truly cannot go on without you.
- `PAIR-NOW` gets an urgent message to a coder that is busy.
- A line starting `PAIR-NOTE:` goes only to you.

When you start a pair you can also choose to shut the PC down when it finishes. After `PAIR-DONE` a fifteen-minute countdown gives you time to keep the PC on, and the Relay label shows the choice in amber the whole time. An agent that crashes is restarted on its own conversation, a few times an hour at most. A turn the pair depends on that stops on an error is tried again, even one you started, once you have left that agent alone for five minutes. When the coder's background work finishes after it has reported, the result goes straight to the orchestrator.

**Copy everything** copies the available conversation or terminal history. The right-click menu also provides paste, pane splitting and opening file paths. Ordinary agent tabs get the mouse menu too when started through the installed shell wrappers. The Workspace's own dialogs are pure black with bold text, in the same colours.

## Closing and reopening

Nothing keeps running without a window. Closing a workspace with its X, or with **Close workspace** in the right-click menu, stops its agents and saves it. A workspace the PC shut down is saved the same way. The save records the split, which agent was in which pane, its conversation, and a pair's roles.

Choose a closed workspace in the Workspaces list and click **Open**. It comes back as it was, and each agent is resumed on its conversation, so you can carry on typing. A pair comes back paused, with the shutdown choice off. Click **Resume** in **Pair controls…** when you are ready. Only the last five closed workspaces are kept.

## Checking the setup

```bash
systemctl --user status workspace-monitor.service workspace-save.timer
ai-memory status
```

The monitor updates agent indicators and keeps the saved workspaces current. Blue means working (for the relay: Active). Green means finished. Red says what is needed from you: Permission required, Clarification requested, Stuck, Stalled, Unreachable or Error. Grey means ready, paused or stopped.

**Super+V** opens the clipboard list after the extension has loaded at login. Your copies are on the left, newest first, and the selected copy's full text is on the right. Type to search every copy. Click one, or press Enter, to copy it again. Esc, the ✕ or Super+V closes the list.

Each copy shows whether it is text, a link or a path, how many lines it has, and how long ago you copied it: green under fifteen minutes, blue under an hour, coral after that. The list has no fixed length. It keeps everything since you logged in, until the copies reach about 32 MB of text, and then the oldest go first. The newest 200 are listed, and search finds the older ones. It keeps text only, holds it in memory, survives a screen lock and forgets everything at logout. **Super+M** still opens notifications.
