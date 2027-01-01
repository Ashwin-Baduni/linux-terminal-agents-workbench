# Installing

## What you need

The installer is tested on Ubuntu 26.04 with GNOME 50 in a Wayland session on an amd64 computer. Elsewhere it stops before changing anything and says why. Python 3.11 or newer must be there, which Ubuntu includes. Run it as your own user from a terminal inside your desktop session. It asks for your password through `sudo` only when it installs Ubuntu packages.

## Install

```bash
git clone https://github.com/Ashwin-Baduni/multi-agent-relay-interface.git
cd multi-agent-relay-interface
./install.sh              # read the plan; nothing changes
./install.sh --install    # apply it
```

When it finishes, open a new terminal window. Log out and back in once so GNOME loads the clipboard extension. Then run `claude` and `codex` once each to sign in. The installer never signs in for you.

## Options

| Option | What it does |
|---|---|
| `--check` | Shows the plan and changes nothing. This is also what happens with no option. |
| `--install` | Installs the selected components. |
| `--only terminal,memory` | Chooses components. Whatever they need is added: workspace needs terminal, agents needs workspace and memory, and opencode needs agents and memory. The optional opencode component is installed only this way. |
| `--agent-policy full-access` | Also turns off the approval prompts of Claude Code and Codex (see below). |
| `--claude-version`, `--codex-version` | The release used when that CLI is missing. The default is `latest`. Claude Code also takes `stable`, and both take an exact version such as `2.1.89`. |
| `--no-activate` | Files only. No packages, agent CLIs, GNOME settings or services. |
| `--target-home DIR` | Stages the files into a separate folder instead of your home, for trying it out. Nothing on the computer itself changes. Your own home, or a folder that contains it, is refused here. |
| `--rollback BACKUP` | Restores the state before an installation. `last` means the most recent one. |
| `--keep-changed` | With `--rollback`: keeps files, settings and services changed since the installation, and restores everything else. |
| `--force-while-relay-runs` | Installs or rolls back even though a running relay reads a file this changes. Without it the installer stops and names the relay (see [Libraries, services and a running relay](#libraries-services-and-a-running-relay)). |

## Components

| Component | What you get |
|---|---|
| terminal | Ghostty with the pure black theme and JetBrains Mono, the Bash setup, Starship, Atuin, zoxide, fzf, bat, eza, glow, micro, Yazi and their colours, plus the Markdown viewer and Ctrl+Alt+T in Ghostty. It also sets times to the 24-hour clock: `LC_TIME=C.UTF-8` for shells and, through `~/.config/environment.d/`, for the desktop session from the next login, and GNOME's clock to 24h |
| workspace | The mouse-driven tmux workspace and its right-click menu, the one colour palette and the Workspace's own list and form dialog (GTK 4 through `python3-gi` and `gir1.2-adw-1`; zenity is used where they are missing), the Directory sidebar, the menu-enabled agent tabs, Open Workspace Here in Files, the dock launcher and the two services that watch agents and save layouts |
| agents | The agent relay for two, three or four agents, each relay role's rules and words in `~/ai-memory/relay-controls/`, Claude Code and Codex when they are missing, their theme, voice, copy and hook settings, and `agent-budget`. It brings the memory along. |
| memory | A shared memory in `~/ai-memory` with no notes in it: the working rules (one block in `MEMORY.md` and one note each in `rules/`), an empty index, an empty `global/` for notes not tied to a project, an empty list of public folders, the `ai-memory` helper and its snapshot timer, and the links both agents read. See [memory.md](memory.md). |
| clipboard | The Super+V clipboard history: search, a preview of the chosen copy, and how long ago each one was copied. It keeps text only and forgets it at logout. |
| gnome-look | Dark Yaru blue style and a bottom dock that hides itself |
| opencode (optional) | OpenCode as a pair agent: the `opencode` wrapper, its bubblewrap sandbox and the relay plugin. It reads the memory's public-folder list. Install it with `--only opencode`. |

`manifests/files.toml` lists every file and where it goes. `manifests/components.toml` lists the packages, services and GNOME settings.

`agent-budget` is a shared RAM, VRAM, swap and CPU budget that agents can start heavy jobs through: `agent-budget run --agent claude --ram 10 --threads 6 -- python job.py` checks what is left, refuses a job that does not fit and claims its share. With the shutdown chosen, the PC waits while such a job is still working. Its limits, `LIMITS` at the top of `~/.local/bin/agent-budget`, suit a desktop with about 32 GB of RAM and a 24 GB GPU, so set them for your own machine.

Each job started with `agent-budget run` goes into a systemd scope of its own in one user slice, `agentjobs.slice`, which the agents component installs as a plain file in `~/.config/systemd/user/`. The slice measures and sets no limit, so nothing in it is slowed or killed for its size. The installer only lets systemd reread that file; it never starts, stops or restarts the slice, because that could stop the jobs inside. A job starts once, after the wrapper has checked where it landed; where the pool cannot be used, it runs as before after one line saying why. A job also has to fit what is really free: available memory, less what running jobs may still grow into, must leave 4 GiB for the desktop, and a job asking for GPU memory needs a fresh reading of the card that leaves 1 GiB free. When a job ends, one line gives its run id, its claim, its sampled peak and the scope's peak, and how it ended. A private, numbers-only record of each run stays in `~/.local/state/agent-budget-runs/`. `agent-budget` shows the pool and where each job runs. OpenCode's sandbox has no `agent-budget` inside it, so heavy work from an OpenCode session is handed to an agent on the host (decision: jobs-in-a-measured-pool).

**Each job has its own wall** (decision: a-wall-per-job). In the default mode, `enforce`, a job's scope may hold its claim plus a quarter, and at least half a GiB more: a claim of 8 GiB gets a wall of 10, a claim of 1 GiB a wall of 1.5. Below 2 GiB the half GiB is more than a quarter. Inside the buffer nothing happens to the job; `agent-budget` only suggests what to claim next time. A job that passes its wall is ended by the kernel, the whole job and nothing else, and its end line says "the job hit its own memory wall" with its peak against its wall. When the evidence is thinner, the line says "the kernel ended this job for memory; which limit is not known", or gives only the job's own exit code; a plain exit 137 proves nothing. The exit code is always the job's own. The wall is booked in full: the walls of all jobs, what earlier jobs left in the pool and 1.25 GiB of slack must fit the 20 GiB budget. Of what earlier jobs left, the part estimated to be disposable file cache is not booked, and the status shows how much that is; the tool frees nothing itself (decision: a-wall-per-job, provisional until the owner confirms). What is free must still leave 4 GiB after this job's wall and every running job's room up to its own. So a clean pool takes one 15 GiB claim, or three of 5 GiB, but not ten of 1.5 GiB. A job that does not fit is refused with the sum, never squeezed. A job never starts without its wall: if the wall cannot be set and read back, it is refused with exit 3.

**Who started a job** (decision: jobs-name-their-agent). From a Workspace pane, a job is named by that pane, "Workspace 1 · Agent 3 (coder)", in the status, in its start and end lines, in the scope's description and in the PC shutdown's list; elsewhere by its `--agent` name. The name is read from tmux once, at launch, so a pane renamed or closed later changes nothing for that job. Give `--what` a few words you would recognise. When a job is stopped for memory, one desktop notice says who, which job, what it used and its limit; `agent-budget stops` keeps the last 32 such stops, and the status shows the newest three of the last day.

The wall covers everything charged to the job, file cache included: a job that reads much more than its wall makes the kernel drop its own cache, and a data loader close to its wall can stall, fail or be ended, and crossing the wall does not always end it at once. Only jobs started with `agent-budget run` have a wall; anything started another way does not. GNOME shows a notice of its own, "Application Stopped. Device memory is nearly full", whenever a job is ended for memory, also when the job only passed its own wall and the device has memory to spare, and it can show more than once for one stop. It is the desktop's, not `agent-budget`'s: no supported switch turns it off for one job. The "Agent jobs" notice beside it says what happened.

`agent-budget` remembers what the last five good runs of the same job took (the program, its script or module, and the folder; `--kind NAME` for `sh -c` and `python -c`), counting memory the job really held, not file cache. It sees through plain `env`, `taskset -c` and `nice` to the program behind them; a wrapper with other options needs `--kind`. When they took more than you ask for, it books the median, rounded up to the next half GiB, and says so; the job is still told its own request in `AGENT_BUDGET_RAM_GB`. A run that was killed, failed or was too short teaches nothing; after a run ended at its wall, the next unchanged attempt gets a warning and nothing is raised for it. `agent-budget forget --kind NAME` (or `-- command`) forgets a job. The history holds hashes and numbers only.

`agent-budget mode` shows the mode. An operator can switch to `measure` (`agent-budget mode measure`, between jobs only), which runs jobs without walls as v4.1.5 did, and back with `agent-budget mode enforce`. It is not a way around a refusal.

## OpenCode (optional)

OpenCode is a terminal agent that reaches many models, some of them free, through its own gateway. That gateway is a third party, so the opencode component keeps it on a short lead:

- It runs only in folders you list as public in `~/ai-memory/repo-visibility.md`. The list starts empty, so nothing is public until you add a folder.
- The `opencode` wrapper stops it from reading Claude Code's files, which hold your shared memory.
- Every run, yours or a pair's, happens inside `opencode-sandbox`: only that folder is visible, there is no sudo, and the network reaches only the hosts in `~/.config/opencode-sandbox/allowed-hosts`. The folder's `.scratch`, where private working files are kept, is covered by an empty read-only folder.

The component installs the wrapper, the sandbox, the relay plugin, the list of allowed hosts and the `bubblewrap` and `npm` packages. The public-folder list comes with the memory component, which opencode brings along, because the memory's private-by-default rule reads it too. Install OpenCode itself as your user, never with sudo:

```bash
./install.sh --install --only opencode
npm install --prefix ~/.local/opt/opencode opencode-ai
```

Then add a public folder to the list and choose an OpenCode model as the coder or orchestrator when you start a pair.

Once installed, the opencode component is upgraded together with the relay (`upgrade-with = ["agents"]` in `components.toml`). A later default installation that changes the relay takes an installed OpenCode along and says so. It counts as installed when its files are in place, or when a completed installation listed it and some of its files remain. The sandbox then always binds the relay's library. If it cannot be upgraded, the installation stops before it changes the relay's launcher.

## What happens to your existing files

Nothing is overwritten without a backup. The plan names every file before anything changes.

- **Plain configuration files** (themes, scripts, units) are replaced when they differ. Their permissions are kept, and scripts stay executable.
- **`~/.bashrc`** gets one managed block. An older version of the same terminal block is replaced, once. Everything else stays.
- **`~/.inputrc`** gets the key bindings added once.
- **`~/.claude/settings.json`** gets the theme, voice, copy and hook settings. Your other settings and hooks stay. The workspace hook is added unless a group with the same event and matcher already runs the same command. A hook limited to some tools does not count. A new file is private (0600).
- **`~/.codex/config.toml`** gets the copy settings, changed in place. Projects, providers, MCP servers and comments stay. A new file is private.
- **`mimeapps.list`** gets defaults only for file types that have none. Your own choices win.
- **The git ignore list** (the one git uses, `core.excludesfile` included) gets the two memory patterns.
- **`~/.claude/CLAUDE.md`** gets the shared-memory import unless it is already there.
- **`~/.codex/AGENTS.md`** becomes a link to the shared memory when you have none. If you already have one, it keeps your instructions and gains a short block that tells Codex to read the shared memory. `AGENTS.override.md` gets the same block, because Codex reads it first.
- **`~/ai-memory`**: a new memory starts with the working rules and empty indexes. In an existing one your notes and index lines stay as they are, and the installer adds or changes only these:
  - `MEMORY.md` gets one block of working rules between `<!-- BEGIN LINUX TERMINAL AGENTS WORKBENCH: memory rules -->` and `<!-- END LINUX TERMINAL AGENTS WORKBENCH: memory rules -->`, after its first heading and the paragraph under it. A later install replaces only the text between the markers. An edit inside them is reported by `--check` and replaced by `--install`, with your text in the backup. Damaged or doubled markers stop the installer before anything changes, and so does a `MEMORY.md` that is a symlink.
  - `rules/` gets the rule notes it lacks. A note is updated only while it is still what the installer last wrote; one you changed, or one that was there first, stays yours and is listed under `kept`.
  - `relay-controls/v4/` (with the agents component) gets the reference files of relay protocol version 4, for the pair, the three and the four, the way `rules/` gets its notes: a file is updated only while it is still what the installer last wrote. One you edited stays yours and is listed under `kept`, and a rollback leaves it. Nothing else under `relay-controls/` is written or removed: a `v3/`, `legacy/` or unversioned `relay-controls/<role>/` folder, or a `README.md`, that an older release left stays as it is.
  - `repo-visibility.md` is added only when it is missing.
  - `global/` is added as an empty folder when it is missing. Notes already at the top level stay where they are; `ai-memory tidy` moves them into it when you choose (see [memory.md](memory.md)).

  [memory.md](memory.md) has the details.
- **Symlinks:** a symlink where a file goes is replaced by the file, and the file it pointed to is left alone. A symlinked folder is followed only when it stays inside your home. The installer refuses one that leads elsewhere. The links it creates are worked out from where their folder really is, so they still work inside a symlinked `~/.codex` or `~/.config/yazi-sidebar`.
- **Masked services:** these keep their mask:
  - a unit you masked, whose file in `~/.config/systemd/user` links to `/dev/null`;
  - a unit masked only until logout (`systemctl --user mask --runtime`);
  - a unit masked for every user in `/etc/systemd/user` or `/run/systemd/user`;
  - any unit systemd reports as masked.

  On a real installation the installer asks systemd before planning any file. For a masked unit it writes no unit file, so the mask can't be undone, and it does not enable or start the unit. It names the unit at the end.

`CODEX_HOME` and `CLAUDE_CONFIG_DIR` are honoured when they point inside your home. If you use either one, set it for the whole desktop session, not only in `~/.bashrc`. The workspace, its menus and its monitor service start outside your shell, and they would otherwise read the default folders. Put the variable in a file such as `~/.config/environment.d/agents.conf`, for example `CODEX_HOME=$HOME/.config/codex`, then log out and back in. The installer only points out a mismatch. It never changes the session environment itself.

## The memory index lock

`ai-memory link` and the installer both write `~/ai-memory/MEMORY.md`. `ai-memory link` holds a lock on it, `~/.local/state/ai-memory/index.lock`, from reading the index until its new text is in place. An installation or a rollback that changes anything under `~/ai-memory` takes the same lock first, then the installer's own, and holds both from reading the index until it is replaced. A link started meanwhile waits, so neither loses the other's lines.

An installation runs in this order:
1. It works out every file change. A broken settings file, an unsafe symlink or damaged memory markers stop it here, before anything is installed.
2. It installs missing packages and agent CLIs, holding only the installer's own lock. A link never waits for a package download.
3. It takes the memory index lock, then its own, works out the file changes again and makes them.

When an `ai-memory` command holds the index, the installer says it is waiting and waits up to `WORKBENCH_INDEX_LOCK_WAIT` seconds, 60 by default. If the lock is still held after that, it stops without changing any file and asks you to run it again. Packages and agent CLIs it installed in step 2 stay, and the message names them. A rollback waits the same way. `--check` takes no lock and writes nothing. To wait longer:

```bash
WORKBENCH_INDEX_LOCK_WAIT=300 ./install.sh --install
```

Only programs that take the lock, such as `ai-memory link`, are kept apart from the installer completely. Agents and editors that write `MEMORY.md` directly take no lock, so the installer checks instead:
- An installation merges into the exact text it read and checks the index again right before it replaces it. A change found then stops the installation, which undoes what it had done and keeps that program's text.
- A rollback checks every file again right before it restores or removes it. An index written to since it planned gets only its rules block rolled back, worked out again from the new text. Any other file changed since stops the rollback and stays as it is; run the rollback again.
- A short moment remains between the last check and the replacement. A write that lands in exactly that moment can still be lost.

## Claude Code and Codex

An agent CLI you already have is kept and never upgraded. A missing one is installed with its vendor's official native installer:

- **Claude Code:** [code.claude.com/docs/en/setup](https://code.claude.com/docs/en/setup), `https://claude.ai/install.sh`
- **Codex:** [learn.chatgpt.com/docs/codex/cli](https://learn.chatgpt.com/docs/codex/cli), `https://chatgpt.com/codex/install.sh`

During a normal installation, every CLI found or installed must successfully report `--version`. A crash, timeout, unreadable executable or empty response stops the installation with the executable's path and repair instructions. Existing executables are left in place for you to repair through the vendor's installer. `--check`, `--target-home` and `--no-activate` do not execute agent CLIs. Files-only installations record an existing executable's path without checking its version.

The installer downloads each script over HTTPS into `~/.local/state/workbench/downloads/` and prints its SHA-256. Before running a script, it checks it against the interface that was reviewed: the argument that selects the release, the non-interactive switch, the `~/.local/bin` destination, and the list of releases the script accepts. A script whose interface no longer matches is not run. These checks do not pin the entire script to a fixed checksum. The installer stops and points to the vendor's own instructions. A script that passes is run as you and kept with a `SHA256SUMS` file for inspection. `./install.sh --check` shows which installers would run, with which release. Both CLIs land in `~/.local/bin`. The versions found or installed are printed at the end and recorded in `~/.local/state/workbench/installed.json`. Claude Code's native install keeps itself updated, as its documentation describes.

## Agent permissions

By default the installer leaves your approval and sandbox settings and your model choices exactly as they are. `--agent-policy full-access` is a deliberate choice: Claude Code starts in bypass-permissions mode, and Codex runs with `approval_policy = "never"`, `sandbox_mode = "danger-full-access"` and live web search. Both stop asking before they act. Use it only on a machine where that is what you want.

## GNOME and services

On a real installation the installer applies the GNOME settings in `payload/*/gsettings.json`:
- the default terminal and Super+T
- the dock launcher
- the clipboard extension, with Super+V taken from GNOME's notification list (Super+M still opens that list)
- with gnome-look, the dark Yaru blue style and the dock layout

Lists such as enabled extensions are added to, never replaced. Another installed extension that uses the same clipboard settings schema is switched off, not deleted. The extension's settings schema is compiled during installation.

It enables and starts the selected user services: `workspace-monitor.service`, `workspace-save.timer` and `ai-memory-snapshot.timer`. It refreshes bat's theme cache and the desktop database.

## Libraries, services and a running relay

**Library generations.** The relay, the Workspace and its right-click menu are Python packages, `wb_relay`, `wb_workspace` and `wb_menu`, that `agent-pair`, `workspace.py` and `menu.py` import from `~/.local/share/workbench/lib/`. They are installed together as one complete set, a generation, in `lib/gen-<id>/`. The id comes from the files, so a reinstall that changes no library makes no new generation.
- A new generation is written beside the one in use and checked right before `lib/current` switches to it: every file is there as written and every module compiles. The switch renames a new link over the old one, so `current` always names a complete generation, even after a killed installation or rollback. A module that does not compile stops the plan.
- Libraries and the switch come first in the plan, the program files after, so a rollback, going backwards, puts the program files back before it switches back.
- A program reads `lib/current` once, when it starts. A hook, the relay or the Workspace monitor started before an installation keeps its generation to the end.
- Every generation an install published stays, for a rollback and for relays still running on it: no install, undo or rollback removes or rewrites one (decision: relays-keep-their-release). A rollback removes only a generation it emptied that no install published, and one that would need a generation removed by hand refuses.
- `--check` shows one line per generation on disk: the one in use for new relays, one held by a running relay (named by its folder), or kept. One that no relay holds can be removed by hand.

**Services restart on what they read.** `components.toml` names, for each service, the files its running program reads (`restart-on`). The Workspace monitor restarts once when `workspace.py`, `workspace-control`, `palette.py`, `roles.toml` or any `wb_workspace` file changes, and not for anything else.

**Rolling back and saved relays.** A newer release reads the relays an older one saved, but not always the other way round: release v4 cannot reopen a version 4 relay saved by v4.0.1 (its state has fields v4 does not know, and it refuses them rather than guess). Roll back from v4.0.1 to v4 only when no version 4 relay is running or saved that you still want to reopen.

**A relay keeps its release.** From v4.1.1 on, a version 4 relay is pinned to the generation it started on (its `config.json` records it). Every program of that relay, the relay process, its hooks, `agent-pair status` and the controls, reads the pin before it imports anything and runs that generation, so an install that adds a new generation changes nothing for it. Its reference files are copied into its own folder at its start, so an updated `~/ai-memory/relay-controls/` does not change them either. New relays start on the newest release. The strip, `agent-pair status` and the relay controls name a relay's release ("v4.1.1"). To move a relay to the newest release, end it (or unpair it) and pair again. A pin that cannot be honoured (its generation was removed) is refused: hooks forward nothing, and other commands say to install that release again or end the relay by closing its strip pane.

**A running relay.** An installation or a rollback that changes a file a running relay, its agents' hooks or the Workspace monitor read stops before it changes anything. Those files are listed in `components.toml` (`relay-guard`): `agent-pair` and its rules, `workspace-control` and `workspace.py`, `palette.py` and `roles.toml`, every library generation and `lib/current`, and Claude Code's settings with their hooks. The message names each relay: the folder its agents work in, its process, and the command that ends it, `agent-pair end <folder>`. Notes, memory and documents are not on the list, so an installation of the memory alone goes ahead.
- **How a relay is found:** from the running processes. A process of yours counts when it is `agent-pair relay <folder>`: the launcher as the program, or right after a Python interpreter, with `relay` right after it. It counts wherever its folder is, including a relay started with another `AGENT_PAIR_STATE`. A file viewer or editor given those words as operands is not a relay.
- **Which relays count:** a relay belongs to the home being installed when its folder lies in that home or its process runs with that `HOME`. It counts as running when its `status.json` does not say stopped. How long ago it saved its status does not count.
- **When it cannot tell:** if `/proc`, one of your processes or a relay's status cannot be read, the answer is "cannot tell" rather than "none". The installation or rollback stops and names what it could not read, unless `--force-while-relay-runs` is given.
- An installation checks before any package, agent CLI or file is touched, and again under its locks right before the changes. A rollback checks before it restores anything, against what the installation recorded. `--check` names a running relay and says that `--install` would stop.
- **Past relays that keep their release:** when every running relay is pinned to a generation on disk, and the installation changes only the library (a new generation and `lib/current`) and nothing inside a held generation, it goes ahead: "N relay(s) running, each on its own release …". A legacy relay, a relay started before v4.1.1, or a change to anything else on the `relay-guard` list (an entry program, the rules, Claude Code's hook settings) still stops it.
- End the relay, or unpair it from its strip, then run it again. `--force-while-relay-runs` goes ahead with a warning; the relay may then fail at its next hook or reply, and starting it again fixes that.

## Updating a machine installed from a clone

```bash
cd multi-agent-relay-interface
git pull
./install.sh --check      # what would change, and which relays it would meet
./install.sh --install
```

Relays started under v4.1.1 or later keep running on their release while the update installs; new relays start on the newest one. End running relays first in one case: the update to v4.1.1 itself, a relay started with the older (legacy) rules, or a release whose notes say it changes what relays share or an entry program. `--check` says when an install would stop for a relay. This is the same on every machine: the installer and the relay program do it, not a local setting.

## Rollback

Every installation that changes something writes a journal and a copy of each file it replaces to `~/.local/state/workbench/backups/<time>/`. This happens before the first change. The journal also records the previous GNOME values and the services' previous state.

`./install.sh --rollback last` (or the folder printed at the end) first checks everything. If a file, a GNOME setting or a service's enablement changed after the installation, it lists what changed and restores nothing. Run it again with `--keep-changed` to keep those changes and restore everything else. A rollback also refuses a backup copy that no longer matches its checksum, and a folder that has since become a symlink leading outside your home.

When nothing conflicts, the rollback goes in this order:
1. It stops and disables the services the installation started or enabled, while their unit files are still in place.
2. It brings back the old files, symlinks and permissions, and removes what the installation created.
3. It sets the GNOME values back.
4. It reloads systemd and restarts the services that were running before, so they run the restored files.

These stay after a rollback:
- installed Ubuntu packages and snaps
- the agent CLIs
- sign-ins
- memory you wrote after installing: in a `~/ai-memory/MEMORY.md` you have added to, only the rules block is rolled back, so lines you added outside it stay. An index the installation created loses the block, because the rollback also removes the rule notes it links to; an index that was there before gets its earlier block back, or none.
- rule notes in `~/ai-memory/rules/` you changed after installing
- version 4 relay role files in `~/ai-memory/relay-controls/v4/` you changed

In an index that was there before, a rules block you edited after installing counts as a change: the rollback lists it and restores nothing until you run it again with `--keep-changed`, which keeps the whole index as it is. An index the installation created, with a block you edited, stays as it is. Whenever `~/ai-memory/MEMORY.md` stays, whole or with only its block rolled back, and whether or not that installation changed it, a file the rollback would remove stays if one of the index's lines links to it, and it is listed. The rollback checks the index as it stands right before each removal, so none of its lines points at nothing.

If an installation fails, it undoes what it had done at once. That includes a step that failed halfway, such as a setting that was written before an error, or a service that was enabled but would not start. If something you changed during the installation is in the way, the undo keeps your change. It records the installation as failed, not rolled back, and names what it could not undo. The next run then refuses to continue until you have run `--rollback` (with `--keep-changed` if you want to keep your change).

If an installation is killed partway, the next run also refuses to continue until you run `--rollback` on it. That rollback covers the step the installation was on, too.

A rollback writes its own progress into the journal as it goes. If it stops partway, because a service fails to restart or the rollback is interrupted, the journal says so and lists what was already restored. The installer then refuses to install again until you run the same `--rollback` once more. That run continues from where the last one stopped. Before changing anything, each attempt records which services it intends to restart. A retry starts those if they ended up stopped, and leaves alone any service you stopped yourself. Services already stopped or disabled are listed among the restored items, so a partial report shows them too.

## Trying it without touching your setup

```bash
mkdir /tmp/try-home
./install.sh --install --target-home /tmp/try-home
./install.sh --rollback last --target-home /tmp/try-home
```

This writes and merges files inside `/tmp/try-home` only. It installs no packages or CLIs, changes no GNOME settings and starts no services. Paths in the installed files point at the target folder.

## Limits

- Only the tested Ubuntu, GNOME and Wayland versions are accepted for a real installation.
- The home path must not contain spaces or shell characters, because it is written into desktop entries and configuration files.
- Planning does not need Git: without it, the installer reads `core.excludesFile` straight from your Git configuration files. Git `include` directives are not followed in that case. Once Git has been installed, the plan is made again with Git itself.
- Before installing any package or agent CLI, the installer works out every file change. A broken settings file or an unsafe symlink therefore stops it before anything else happens.
- A disposable Ubuntu 26.04 / GNOME 50 Wayland rehearsal passed real installation, desktop, memory and rollback checks. [The verification record](verification.md) lists exact coverage and versions. Sign-ins and authenticated agent pairs still require your accounts; automated relay tests use stand-ins.
- Hide Top Bar, display tuning and other personal machine settings are not included.
