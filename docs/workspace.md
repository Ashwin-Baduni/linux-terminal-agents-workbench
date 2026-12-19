# Using the workspace

Open **Workspace** from the applications menu or dock. The Workspaces list shows the workspaces that are open now and the last five you closed, one row each, even when several share a folder. An open one reads Active, in blue, with its number. A closed one says when it was last used, from "1 minute ago" to "7 days ago", and then the date, the whole phrase in one colour: green under a day, coral from "1 day ago" on. Choose one and click **Open**, or click **New** for a fresh workspace in a recent or any other folder.

Open windows never share a number, so Alt-Tab tells them apart: Workspace 1, Workspace 2 and so on, with Pair windows counted in the same sequence. A reopened workspace gets its old number back when that number is free. In Files, right-click a project folder and choose **Scripts → Open Workspace Here**. The command `work /path/to/project` opens the same workspace.

Each new workspace starts with two terminal panes, Agent 1 and Agent 2. **Split** adds Agent 3, Agent 4 and so on, taking the lowest free number in the workspace, so a closed pane's number comes back. A pane keeps its number when an agent starts in it or joins a relay, which tells two Claudes apart when you pair them. Click a pane to focus it and drag a border to resize it. The pane you are in has a heavy white border. **Show Directory** adds the file browser when you need it. Its top row shows the folder's path, and its bottom row has **↑ Up**, **⋯ Actions** and **✕ Close**. Close, or the q key, removes the pane at once.

## The right-click menu

Right-click any pane for a short first list at the pointer. Its rows say where they lead, and none carries an arrow:

- **Open** names the file under the pointer, paths with spaces and paths an agent wrapped onto two lines included, and is dimmed when there is none. Each right-click works the file out afresh. A link an agent wrote, shown as `[/path](file:///path)` where it is not rendered, opens from either half; a `file://` address opens the one file it names, or offers no Open when that file is missing. A Workspace server keeps the mouse bindings it loaded: after an install that changes them, a server already running opens wrapped paths only once its configuration is reloaded or it restarts. **Paste** and **Copy everything** follow.
- **Agents**, **Pairing agents**, **Split**, **Window view**, **Output**, **Files**, **Resources** and **Workspace** each lead to their own steps.
- **Close pane** sits at the bottom and asks first. On a relay member it offers that relay's controls before **Close it anyway**. While a PC shutdown countdown runs, **Cancel PC shutdown** appears above it.

Every step after the first list is one dialog in the middle of the screen. It shows the steps so far on top, like a folder path, then the choices, with **Back** and **Cancel**. Each step decides one thing, choices already made drop out, and rows that do not apply here are named in grey.

| Menu | What it offers |
|---|---|
| **Agents** | New conversation, Resume latest or Choose conversation, each for Claude or Codex · Go to agent · This agent: Interrupt turn, Quit to shell, Rename |
| **Pairing agents** | Relay N controls when the pane is in a relay · Pair two agents · Pair three agents · Pair four agents · New pair window · When all relays finish |
| **Split** | Left, Right, Up or Down: a new numbered shell on that side |
| **Window view** | Enlarge pane or Restore size · Equalize panes · Arrange in columns, rows or a grid · Move pane · Show Directory · Switch window |
| **Output** | Read in Text Editor · Search output · Save output · Command history |
| **Files** | Find file · Search inside files · Git: Review changes, New working folder · Follow a log · Open folder in Files |
| **Resources** | System usage and Agent jobs, each as a tab of the workspace · When all relays finish |
| **Workspace** | Open workspace · New workspace · Quit (it is saved) |

A new agent is only ever Claude or Codex: the menu asks no model or effort, since `/model` inside the agent does that.

**Tabs.** System usage (htop over `nvidia-smi`), Agent jobs (`agent-budget`) and a relay's log and conversation open as tabs of the same workspace instead of windows on top. A strip of tabs shows along the top only while a workspace has more than one; click **Agents** to go back. `q` in htop or Ctrl+C in the others closes a tab, and picking the same row again goes to the tab already open. These tool tabs are not saved with the workspace. Ghostty cannot open one of its own tabs running a chosen program, so a tab is a tmux window.

## Agent relays

Sign in to Claude Code and Codex before starting a relay. A relay joins two, three or four agents that are already open in their panes, and one program, `agent-pair`, runs every shape. Start one from **Pairing agents**: choose an agent for each role in turn, or a **New agent** (Claude or Codex), then give the task, or leave the box empty when you have agreed the task with the orchestrator already or will give it later. **New pair window** opens a fresh window with two new agents instead. Every relay gets a strip of its own along the bottom, titled with its number and its members from the top of the hierarchy down, each name in its role's colour: `Relay 1 · Agent 1 → Agent 2`.

**Two agents.** Pairing connects an orchestrator and a coder. Once the work is under way you can talk with either agent, and its answers stay with you. The relay ends when the orchestrator sends `PAIR-DONE`, also in a reply to you (when you ask it to stop, for example); the coder cannot end it. Unpair before starting a different Codex conversation with `/new` or `/resume`.

**Three agents.** **Pair three agents** asks for an orchestrator and a researcher, and the last agent becomes the coder. The researcher and the coder each work for the orchestrator and have no line to each other: the orchestrator asks the researcher for evidence and the coder for changes, and hands the coder a plan when the work should stay open until it is checked. A three runs under version 4 only. `agent-pair join --task T --shape three --orchestrator-pane P --researcher-pane P --coder-pane P` starts one from a shell; starting new agents for a three is not built yet, so open the three agents first ([relay-of-three](decisions/relay-of-three.md)).

**Four agents.** **Pair four agents** asks for an orchestrator, a researcher and an auditor, and the last agent becomes the coder. The four-agent and two-agent pairing walks, step by step, are clickable in [the views deck](views/index.html) (download it and open the file in a browser). The panes read `Orchestrator 1 · Agent 1`, `Researcher 1 · Agent 2` in teal, `Auditor 1 · Agent 3` in gold and `Coder 1 · Agent 4`. `agent-pair join --task T --orchestrator-pane P --researcher-pane P --auditor-pane P --coder-pane P` starts one from a shell.

The task is optional for every shape: the box reads **Task (optional)**, and Cancel starts nothing. With the box left empty (`--task ''`), the orchestrator's brief says the relay will tell it when everyone is ready. Once every member has answered READY, it hears exactly once: "The relay is ready. Continue the task already agreed in this conversation. Send work under its relay header. If you have no task yet, reply PAIR-NOTHING and wait for the human." No task is made up for it, and nothing more comes for a second READY, a re-brief or a resume. What you and the orchestrator say before the last READY stays between you.

### Version 4, the default

A new relay of either shape runs relay protocol version 4: one engine and one set of words for the pair and the four. It became the default in release v4; before that it was opt-in. A saved relay always keeps the rules it started with, so a relay started under the older rules reopens under them (see [the older rules](#the-older-rules) below). To choose:

```bash
agent-pair protocol            # print the rules new relays start under, and where that comes from
agent-pair protocol legacy     # every new relay on this PC runs the rules they had before version 4
agent-pair protocol 4          # back to version 4
agent-pair join --protocol legacy --orchestrator-pane P --coder-pane P   # this one relay only
```

`--protocol 4|legacy` works on `start` and on `join`, for two or four agents, and wins over everything else. Then come the environment variable `AGENT_PAIR_PROTOCOL`, the PC-wide setting and the default. The right-click menu starts relays through `join`, so it follows the setting for the PC. A mistyped word is refused, and a damaged setting stops new relays from starting until `agent-pair protocol 4` (or `legacy`) sets it again; nothing falls back silently ([v4-selection](decisions/v4-selection.md)).

The relay works like a person copying parts of each reply into the other chats. A reply is cut into addressed parts, each a header on its own line with its text under it, and a line holding only `---` before each further part. Each part goes only to the agent it names, under a bracket that says who sent it to whom and what it is, for example `[auditor · Agent 3 → coder · Agent 4 · request #41 · a reply is expected]`. A pair has one link, orchestrator ↔ coder; three agents have orchestrator ↔ researcher and orchestrator ↔ coder; four agents have orchestrator ↔ researcher, orchestrator ↔ auditor and auditor ↔ coder, and a part across a missing link is refused with the way round. The relay keeps a list of numbered requests, so no agent sets a timer to wait for another, and any number of them may work at once.

| Word | Who | What it does |
|---|---|---|
| `PAIR-REQUEST <role> [40m]` | everyone | asks a direct partner for work or an answer, optionally with how long the job runs; it gets a number and stays open until answered |
| `PAIR-REPLY #id` | whoever was asked | answers a request and closes it |
| `PAIR-FYI <role> [#id]` | everyone | informs a partner, for example progress on a request; nothing opens or closes |
| `PAIR-ACCEPT #id` | whoever asked, or an agent above both | closes a request whose work arrived without `PAIR-REPLY`, with one line saying what was checked |
| `PAIR-NOTHING` | everyone | the turn has nothing for anyone; nothing is sent |
| `PAIR-HANDOFF` | the orchestrator of four | gives the auditor a complete plan |
| `PAIR-RESULT` | the auditor | the checked result of the plan; it closes the plan once nothing below it is open |
| `PAIR-CANCEL #id` | whoever asked | withdraws a request, or the orchestrator's plan; work given out under it stays open |
| `PAIR-NOTE` and `PAIR-ASK` | everyone | a note for you, or a real question for you; the answer goes back to the agent that asked |
| `PAIR-STUCK` and `PAIR-DONE` | the orchestrator | cannot go on without you; the whole job is finished |
| `PAIR-WAIT [#id] 40m` | everyone | only for a job the agent started itself, sized to the job: 1 to 240 minutes, and without a time the request's estimate or 30 minutes; waiting for a partner needs none, since its message reaches the agent at once |
| `PAIR-NOW <role>` | everyone | an urgent message, typed into the partner's running turn |
| `PAIR-DRAFT D3` | whoever wrote the held reply | resends it: the ID alone on the first line, a line holding only `---`, then the corrected reply; `PAIR-DRAFT D3 drop` gives it up |

In a pair the orchestrator puts work for the coder under `PAIR-REQUEST coder`, and the coder answers it by number with `PAIR-REPLY #41`. Text with no header from the orchestrator reaches nobody, and above twelve words it is asked who it was for; the coder's and the researcher's plain text goes to their lead. A reply to you stays with you, and to pass something on an agent puts it under its header, for example `PAIR-FYI coder`. A pair started from a terminal shows a before-and-after example of these words once per PC. Each role's reference files, who it is, its words, examples and what the relay's notes mean, are in `~/ai-memory/relay-controls/v4/pair/` or `v4/four/`; every brief, re-brief and compaction reminder names them.

Each message starts with a bracket naming its sender, and a delivery can end with one relay line that suggests what the receiver does next, for example "Finished #41? Put PAIR-REPLY #41 on its own line, then the result." The line names only moves the relay accepts from that agent. Large models get the short form, and other models a longer one, since small models forget the words long after their brief. A reply with one malformed part sends nothing: it is held as a draft, and the agent's next delivery starts with a note that names the draft, the fault and how to resend it (for text with no header, the three lines that send it as it was). An ID alone never marks a draft resent. The third note in a row on the same fault says it is the last; after it, such replies are still held, without a note. What you type to a member stays private and is never quoted to another agent.

What a version 4 relay does for you:

- **A held task gets check-ins, then a stop.** An agent that holds an open request and nothing runs is asked at about 5 and 10 minutes, its lead is told at 15, and the next level at 20. An orchestrator that holds the task and replies `PAIR-NOTHING`, or asks you a question that does not block it, is asked the same way. The relay then stops as stuck, with what was open in Notes for you. With PC shutdown on, that stop can switch the PC off ([ladder-last-rung](decisions/ladder-last-rung.md)).
- **`PAIR-STUCK` waits for you.** With PC shutdown off it waits as long as it takes, and the other members' work goes on. While it waits, nothing stops as stuck: check-ins and the lead's notices still come, the stop waits for your answer. With PC shutdown on, the question expires 30 minutes after it was asked or after the shutdown was switched on, whichever is later. The agent then hears once that its question was not answered. That gives no permission: it goes on only within the permission it already has and notes each assumption, follows an answer that comes later, ends with what is left, or says `PAIR-STUCK` again. A second `PAIR-STUCK` stops the relay as stuck, with the question in Notes for you, and the PC may then go off. A late answer by the question's number still reaches the agent ([question-under-shutdown](decisions/question-under-shutdown.md)).
- **A wait renewed for an hour reaches the agent's lead, once.** An agent that keeps renewing its `PAIR-WAIT` on one request, after at least two real wake-ups and an hour with no new report reaching the one who asked, makes the relay tell that one once in the request's life (you, for the task). A report repeated word for word does not count as new ([wait-alarm-v4](decisions/wait-alarm-v4.md)).
- **Answers are explicit.** Answer a question with **Question for you** on the strip, or `agent-pair control RELAY answer --question N --text-file FILE`. What you type to an agent with an open question is private and answers nothing; the strip says once that the question is still open and where to answer it. A `PAIR-NOTE` with a question mark in it stays a note ([explicit-answers-v4](decisions/explicit-answers-v4.md)).
- **Pause.** **Pause relay**, or a message to any member whose first or last line is `PAIR-PAUSE`, asks each busy agent for its own checkpoint; the text before a closing `PAIR-PAUSE`, or after an opening one, is the reason. A checkpoint that arrives after you resumed is kept in Notes for you. **Resume relay** is offered only when there is something to resume: the relay is paused, it was reopened, or a member's brief was paused. It writes only to an agent that has nothing else coming and tells the others with their next message. `agent-pair skip` belongs to the older pair's rounds and is refused here. The strip says what each did, action first: "Paused · checkpoint queued for the coder" or "Paused · nobody was in a turn", then "Resumed · recovery queued for the auditor" or "Resumed · no messages queued", Resumed in green. The clocks that watch for stalled work start again when you resume, so the first minutes after a long pause never send a stale check-in or stop the relay as stuck.
- **A turn that dies on an error waiting cannot cure** (a revoked key, an invalid request) is remembered. The strip and a desktop notice say "The coder needs you · its turn on #34 stopped on an error (…) that waiting cannot cure · fix the cause, then Try again, or talk to it in its pane". Beside **Pause relay** the menus then offer **Try again: coder** (Resume does it in a paused relay; `agent-pair resume` too). The member that held the work is asked to carry on with it; a lead that was told about another member's work gets a fresh note about that work, never "it is still yours". Talking to the member in its pane counts the same way when your turn with it ends.
- **A member busy when the relay starts** is named after 20 seconds, once: "Waiting for the researcher · pane looks busy. Let it finish or ask it to stop at a safe point. Its brief is waiting." Its reason stays in the status. The relay never types a brief into a busy pane or one that shows a question; it waits.
- **Dates.** The strip, the relay log and the conversation tab show a grey date line for a relay's first entry and whenever the day changes.
- **A relay started without a task waits for you** as long as it takes. The orchestrator hears once that the relay is ready, and nothing more comes until you give it work.
- **Nothing is typed after a reopen until you press Resume.**
- **What you type is always taken.** If a relay message's turn had already started, that turn is interrupted, your turn never counts as its answer, and the agent is asked about it by its number afterwards. A message typed whose turn never started is never typed again, and its lead (you, for the orchestrator) is told. A turn that holds your words beside a relay message, typed together or added to a running Codex turn, is yours, and its reply stays with you.
- **Every member joins with READY.** A reply to the brief that does not start with READY is asked again, up to three times, and then you are told.
- **A brief that never arrives is not typed again and again.** If a member's brief starts no turn (a question or a dialog may be open in its pane), the relay sends it once more. If that is missed too, nothing more is typed to that member: its border reads Unreachable, and the strip and a desktop notice say so. Look at its pane, then press **Resume relay**; typing also starts again when the member answers READY or you write to it.
- **`PAIR-DONE` is judged last.** In the same reply the orchestrator can drop its own obsolete draft, accept or withdraw work and leave a note for you: those are applied first, once, and the ending is judged on what they leave. With nothing open the relay ends. Otherwise it asks first, naming what is open by numbers and roles, and says what of the reply was applied; `PAIR-DONE` again, in the reply to that question, ends the relay anyway with what was listed, and Notes for you list what was never read or sent. Whenever the relay stops, what was left goes into Notes for you first.
- **A relay started since v4.0.6 never gives up your message or your answer.** Its `PAIR-DONE` waits while a message from you has not reached its member or a question that blocks the relay is open; the orchestrator hears that once, and once more when it clears, to decide. An answer of yours that may not have arrived is never typed again: the strip says so, and **End relay** is yours. It also waits for another member's running wait and for a withdrawal its member has not finished reading, unless the orchestrator confirms. A relay started earlier keeps its rules ([relay-finish-v4-0-6](decisions/relay-finish-v4-0-6.md)).
- **The last answer says the job may be done.** When nothing else stands in the way, the orchestrator's line under an answer reads "Check the result. If the whole job is finished, end the relay with PAIR-DONE. Otherwise continue the work.", with the lines to drop its own held draft first when that is all that is left. With the PC set to shut down, a relay started without a task that has finished the work its orchestrator gave out reminds it once after five quiet minutes to end, go on or ask you; the strip says the PC waits for that relay. A relay never ends on silence.
- **A crash loses nothing and types nothing twice.** Each relay keeps a journal, `journal-v4.db`. A message whose arrival is uncertain is not typed again: it stays in the journal, and its lead (you, for the orchestrator) is told, so you decide whether to send it again.
- **An OpenCode member is sealed off** from the relay's folder: it sees only its read-only reference files and its own long messages, and its hooks go through a socket that passes only what OpenCode itself reports and cannot speak for another role. A relay folder it cannot be sure of (version 4's files beside a damaged config, say) stops the sandbox rather than opening it ([opencode-sealed-session](decisions/opencode-sealed-session.md)).

`agent-pair status` and the relay controls show a version 4 relay's phase instead of a round, and the answer box names who asked.

### The relay strip and the PC

**Right-click on a relay strip** for one flat list of that relay's things and nothing else:

- **Question for you (1) · from the orchestrator** and **Notes for you (n)**, first, when there are some. The answer box opens with who asks and when, `Orchestrator · Agent 1 asks you · 13:47`, or says that the relay cannot go on without you, then shows the question in white, wrapped so the box stays narrow. The notes box lists the notes newest first, each with its time and writer, and one row opens the notes file itself. Once the relay has ended, no answer is offered.
- **Pause relay** or **Resume relay**.
- **Position**: Top, Bottom, Left or Right.
- **Relay log** and **Conversation**, each as a tab of the workspace that keeps following what is added (`agent-pair view RELAY log|conversation --follow` prints the same). The tab is named for what it shows, for example `Relay 2 · Relay log` or `Relay 2 · Conversation`; an agent's pane running the view keeps its own name.
- The PC row, always in the same place: **Shut down the PC when relays finish**, **Keep PC on when relays finish**, or **Cancel PC shutdown** with its time during the countdown.
- **Unpair relay**, which leaves the agents running as plain chats, or **End relay**, which stops them and asks first. Once a relay has finished, **Close relay strip** takes their place.

- A dim row, **On release v4.1.1**, right under the status, names the release the relay runs.

**Each relay keeps its release.** A version 4 relay runs the release it started on until it ends, even after an install; the strip's title names it beside the protocol and the rules (`Relay of four · v4.1.1 · …`), and so do `agent-pair status` and the relay controls. New relays start on the newest release. To move a running relay to the newest release, end it (or unpair it) and pair the agents again ([relays-keep-their-release](decisions/relays-keep-their-release.md)).

The same rows are under **Pairing agents → Relay N controls** in an agent's pane. Desktop notices from a relay are titled "Agent relay —", and relay members send no notice each time a turn finishes.

You can also choose to shut the PC down when the relays finish, from the strip's PC row or **When all relays finish**. It is one choice for the whole PC: switch it on or off in any relay and every relay follows, and a new relay starts with it. The PC goes off only once every relay is done and nothing else is still working. A relay waiting for your answer counts as still working when it goes on by itself once the PC is set to shut down: every version 4 relay, and four agents under any rules; a pair under the older rules parks instead. A relay of four counts as done only after its agents' own `PAIR-DONE`, never after **End relay**. A fifteen-minute countdown first gives you time to keep it on, and each Relay label shows the choice in amber. The Workspace layout is saved before the PC goes off; when that save fails, times out or cannot start, the PC stays on and the strip and a desktop notice say why. Only you switch that on: a Claude agent in a relay's pane that tries to power the PC off, restart or suspend it, log you out or switch the shutdown on has the command refused before it runs, and the strip says, in red, that a command in that role's pane to do it was refused; the command itself is never shown ([relay-power-off-guard](decisions/relay-power-off-guard.md)). When a relay ends, each agent still running hears that the relay is off. An agent that crashes is restarted on its own conversation, a few times an hour at most. A turn the relay depends on that stops on an error is tried again, even one you started, once you have left that agent alone for five minutes.

**Nothing you click is lost.** The relay reads two kinds of input file, the agents' hook events and your clicks in the menu, and it removes or archives each one only after it has been applied, so a crash in between can no longer lose it. An input whose handling fails is set aside in a `failed/` folder, never applied twice, and the strip and a notification say which one, for a click which click did not take. A file that cannot be read, for example one left empty by a power cut, is set aside after five seconds. When a workspace reopens, inputs the old relay never applied are kept apart, and the new relay says how many events and which of your clicks to give again. With four agents an input read again after a crash is applied once.

### The older rules

A relay started under the older rules keeps them; `agent-pair protocol legacy` or `--protocol legacy` starts new ones under them.

**A pair under the older rules.** The orchestrator's reply to your task, and its replies to the coder's reports, become the coder's instructions, and the coder's replies return to the orchestrator; the relay keeps one message in flight. It ends when the orchestrator finishes a reply with a line that says only `PAIR-DONE`. A few more words, each alone on the last line of a reply, let it run on its own for hours:

- `PAIR-WAIT` (or `PAIR-WAIT 20m`) sends nothing and checks in later, when the agent's own work is still running.
- `PAIR-ASK` puts a question to you. Answer it with **Question for you** on the relay strip, or by typing in the orchestrator's pane. If no answer comes within fifteen minutes, the orchestrator picks the most sensible option itself and notes it.
- `PAIR-STUCK` says it truly cannot go on without you.
- `PAIR-NOW` gets an urgent message to a coder that is busy.
- `PAIR-SEND` at the end of an answer to you passes it on to the other agent.
- A line starting `PAIR-NOTE:` goes only to you. A note from the orchestrator that asks you something counts as a question too, but one that answers itself ("Is it verified? Only half.") does not.
- **Skip coder report** (or `agent-pair skip RELAY`) gives up on the coder's outstanding report.

When the coder's background work finishes after it has reported, the result goes straight to the orchestrator.

**Four agents under version 3.** The same addressed parts, words and numbered requests as version 4, with its own engine: an agent that keeps renewing its wait on one request for an hour, after at least two real wake-ups and with no new report, makes the relay tell its lead once. **Pause relay**, or a message to any member ending with `PAIR-PAUSE`, asks each busy agent for its own checkpoint. Its role files are under `~/ai-memory/relay-controls/v3/four/<role>/`; a relay of four saves that folder (or the one `AGENT_PAIR_CONTROLS` names) in its own config when it starts. It writes only files that are missing there: a file that differs may be yours and is never rewritten, and when a role's file is still missing the strip says "The agents' reference files are missing", with the folder and why. A relay started before v3.0.2 keeps the folder its brief named, `~/.local/share/agent-pair/relay-controls/`. `python3 ~/.local/share/agent-pair/v3/controls.py FOLDER` writes them by hand. Every decision is kept in one SQLite journal in the relay's folder, so after a crash the relay knows who owes what.

**Four agents under version 2.** A relay of four started before version 3 keeps its own rules (`PAIR-HANDOFF`, `PAIR-BLOCKED`, `PAIR-CONSULT`, one turn at a time), and `AGENT_PAIR_FOUR_PROTOCOL=2` starts a new one under them.

**Known limitations.** These turned up in live runs and are not fixed yet. None of them stops a relay from working:

- A Codex member that writes its full answer as commentary and only a short final message passes on just that short message.
- Restarting the relay program mid-run with Codex members can replay old Codex turns, so a message may be sent twice or set aside. Reopening a workspace, which revives the relay, is not affected.
- A pair's briefs do not tell each agent its own Agent number, so a summary may name a member by role and agent kind only.
- A coder reply that opens with a `PAIR-SEND:` line carrying a header can have its first line moved to the end.
- A relay joined with a task already given still opens with the line asking for the task once both agents say READY.
- Small models as auditors sometimes dictate whole files for the coder, and Codex coders sometimes end a report with `PAIR-DONE`. The report still reaches the right agent.

With the optional opencode component, OpenCode can be one of the two agents. OpenCode sends your prompts and code to a third-party model gateway, so it runs only in folders you list as public in `~/ai-memory/repo-visibility.md`. It always runs inside a sandbox that sees only that folder, has no sudo and reaches only the hosts in `~/.config/opencode-sandbox/allowed-hosts`. The folder's `.scratch`, where private working files are kept, shows as an empty read-only folder. A sandboxed agent asks its partner for anything outside with a `NEED:` line. [Installing](install.md#opencode-optional) explains the setup.

**Copy everything** copies the available conversation or terminal history. Ordinary agent tabs get the mouse menu too when started through the installed shell wrappers. The Workspace's own dialogs are pure black with bold text, in the same colours.

**One palette, on every word.** A colour means one thing wherever text shows. Every role word, in any form ("the coder's", "auditors"), is in its role's colour, "you" is rose, every time and wait length is blue, what needs you is red, what finished is green and anything paused or about the shutdown is pale amber. Words meant for you are pure white, and grey is kept for side remarks. That holds in the first list of the right-click menu, in the rows and headings of every dialog, on the relay strip and in its log and conversation tabs, in `agent-pair status` on a terminal, on the PC-off flag (its clock time blue), and in `agent-budget` and `ai-memory` when a person reads them in a terminal; a pipe, an agent's captured output and `NO_COLOR` stay plain. The terminal's 16 colours carry the same meanings, so other programs printing in colour agree. One exception: an age in the Workspaces list is a single phrase in one colour, green or coral, rather than a blue time. Dialog buttons are coloured by what they do. At rest a button is dark with plain words and a faint edge: blue for the action the box offers (Open, Choose, Start, Send, Pair, Unpair), green for New, Create, OK and Yes, amber for Cancel, No, Close and Keep, plain for Back and Other. Amber, the colour of held-back things like Paused, marks the buttons that leave things as they are; red is kept for what needs you. Under the pointer a button turns fully rose, and the main button is no longer rose at rest. List rows stay as they were on purpose: a faint grey under the pointer and rose only on the selected row, so two rose rows never hide which one Enter picks. The colours are written down once, in `~/.local/share/workspace/palette.py`. The dialogs come from the Workspace's own dialog (`listbox.py`, GTK 4), because zenity cannot colour a row: the lists and forms, and also notes, error boxes, typing boxes (Rename, New folder, Search) and the relay's Unpair and Stop questions. Without GTK 4 for Python the same steps open in zenity, whose rows are plain and whose buttons are coloured by their place only: the first amber, the second blue, a lone one green. Not coloured: desktop notifications, window titles, what you type into an agent's chat, and the older forms with drop-down lists (the New pair window form).

## Closing and reopening

Nothing keeps running without a window. Closing a workspace with its X, or with **Workspace → Quit** in the right-click menu, stops its agents and saves it. A workspace the PC shut down is saved the same way. The save records the split, which agent was in which pane, its conversation, and each relay member's role.

Choose a closed workspace in the Workspaces list and click **Open**. It comes back as it was, and each agent is resumed on its conversation, so you can carry on typing. A relay of two or four comes back whole and paused, with the shutdown choice off. A relay that cannot come back whole, for example because a member's pane is gone, returns as plain chats, and a notice says why. Click **Resume relay** on its strip when you are ready. The lead hears that the relay is running again, and so does an agent that still owes a report. A version 4 relay types nothing at all until you press Resume. Only the last five closed workspaces are kept.

## Checking the setup

```bash
systemctl --user status workspace-monitor.service workspace-save.timer
ai-memory status
```

The monitor updates agent indicators and keeps the saved workspaces current. Blue means working (for the relay: Active). Green means finished. Red says what is needed from you: Permission required, Clarification requested, Stuck, Stalled, Unreachable or Error. Pale amber means a paused relay, with a 🟡 in the window title. Grey means ready, and dark grey stopped.

**Super+V** opens the clipboard list after the extension has loaded at login. Your copies are on the left, newest first, and the selected copy's full text is on the right. Type to search every copy. Click one, or press Enter, to copy it again. Esc, the ✕ or Super+V closes the list.

Each copy shows whether it is text, a link or a path, how many lines it has, and how long ago you copied it: green under fifteen minutes, blue under an hour, coral after that. The list has no fixed length. It keeps everything since you logged in, until the copies reach about 32 MB of text, and then the oldest go first. The newest 200 are listed, and search finds the older ones. It keeps text only, holds it in memory, survives a screen lock and forgets everything at logout. **Super+M** still opens notifications.
