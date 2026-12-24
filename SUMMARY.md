# Summary

The workbench has a sanitized source tree, a working installer and rollback, documentation and a completed Ubuntu 26.04 / GNOME 50 Wayland rehearsal. It is published on `main`, and changes to the setup it came from arrive as numbered updates.

## What is included

- Ghostty with JetBrains Mono at 10 pt, a pure black background and the matching shell/tool themes.
- The tmux workspace, Directory sidebar, a right-click menu that asks one thing per step, saved workspaces that reopen with their agents resumed (the last seven closed, and any you pin, marked with a gold star; a relay comes back paused and, at Resume, checks in at once on a member that was cut off, since v4.4.0), and the agent relay for two, three or four agents (orchestrator and coder; orchestrator, researcher and coder; or orchestrator, researcher, auditor and coder).
- Version 4 of the relay, the default for new relays of both shapes since release v4: one engine and one set of words for the pair and the four (the pair gains `PAIR-NOTHING`, `PAIR-FYI`, `PAIR-ACCEPT`, `PAIR-WAIT`, `PAIR-NOTE`, `PAIR-ASK` and the rest), a journal per relay so a message is never lost or typed twice, and a sealed sandbox for OpenCode members. Since v4.3.8 it is the only set of rules: a relay saved under the older ones is not run again, and its log and conversation stay readable. Since v4.2.2 a new relay's ordinary question times out on its running time (after 10 minutes since v4.3.4, 15 before), its asker can settle it with `PAIR-NOTE Q1`, and every question is kept in a record the strip can show also after the relay stopped. See [using the workspace](docs/workspace.md).
- OpenCode as an optional third pair agent (`--only opencode`), always run in a bubblewrap sandbox and only in folders listed as public, and `agent-budget`, a shared resource budget that agents can start heavy jobs through. Each job runs in a scope of its own in a pool (`agentjobs.slice`), starts once, and leaves a private numbers-only record. Since v4.1.6 each job also has its own memory wall, its claim plus a quarter and at least half a GiB more, so a job that grows too far ends alone and never another; the walls are booked in full under one lock, and the tool learns what repeated jobs need. Since v4.2.2 a relay counts a job in the pool as working by its scope's own processor time, so a job whose workers come and go keeps the PC on.
- A shared memory for Claude Code and Codex with stable project markers and local snapshots. Folder renames retain the project memory name. It starts with no notes, only generic working rules (one marked block in `MEMORY.md` plus `rules/`), an empty `global/` for notes not tied to a project and `projects/` for those that are, and each relay role's rules under `relay-controls/`. `ai-memory tidy` moves the top-level notes of an older memory into `global/` and fixes every link to them inside the memory. A privacy gate keeps the starter free of personal content, and an existing memory keeps everything outside that one block.
- [Every text the relay types into an agent](docs/relay-texts.md), word for word, for two, three and four agents. It is generated from the relay's code and checked by a test.
- [A views deck](docs/views/index.html): every view in one story-deck, captured from the real programs on a private tmux server and a private virtual display, or rendered by the real code (relay texts, the menu tree, the palette). The agents' screens and the Directory are stand-ins, the usage and jobs tabs run on a sample machine (fixtures for every reading and the clock), the clipboard list is rendered from its own stylesheet and functions, and the memory slide shows what an installation leaves; each slide says which. The menus, the dialogs and the relay's tabs answer the pointer and the keys: each dialog is drawn live from the spec the code gave it, beside its photograph, and each menu row is the row the code built, laid over its capture. `docs/views/build.py --check` (suite `views`) fails when the deck no longer matches the code; `tests/views/browser_check.py` drives every click and key path in headless Firefox and Chromium, by hand.
- The Super+V clipboard history (version 2: search, a full preview and colour-coded ages) and the selected GNOME theme and dock settings.
- Faster tests, all on your own machine (nothing runs on GitHub): `tests/run.py --changed` runs the suites whose inputs a change touches while you work, and `tests/run.py --changed --wide`, which contains it, runs once before a release (with `--dry-run` either says which and why). `--shards 4` splits the relay suite over four isolated processes, and the runner ends whatever a suite started, also when it is stopped. `tools/ci/checks.py` runs the map, manifest, import-boundary and lint checks.
- Component manifests, upstream licences, configuration merges, backups, conflict-aware rollback and publication checks. The relay's and the Workspace's Python packages install as whole generations switched in through one link, services restart only when a file they read changed, and the installer will not change what a running relay reads unless told to (`--force-while-relay-runs`). Since v4.1.1 a version 4 relay keeps the release it started on: it is pinned to its generation, every generation is kept, and a library-only install goes ahead past it while new relays start on the newest release.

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

Since v4.3.0 a test run is a pool: every script, and every part of a long one, runs side by side in a child runner of its own, three a thread of the budget offered and at most 36, and only what measures the machine runs alone. On 2026-12-23 all 97 scripts took 3 min 45 s with 12 threads; the gate of v4.2.8, in three lanes, took 16 min 14 s. The seven scripts split for the first time gave the same outcome for each of their 215 tests as unsplit.

Since v4.3.1 a new relay closes or reports work that names no number only once the agent received it, and a failing `agent-pair` command opens no window. Since v4.3.2 a relay's notes and questions are read to their end in the Workspace's own box, and each question says what became of it. Since v4.3.3 every box says its heading once, offers one way out beside the action, keeps what was typed through Back and is checked over every producer. Since v4.3.4 a new relay holds a header written wrong instead of reading it as prose, names every unanswered question when it ends and tells a sender that its mail still waits. Since v4.3.5 the right-click menu is the library package `wb_menu`, one module a subject, behind the same `menu.py`. Since v4.3.6 a short message arrives in a small pane: every text typed to Claude is shown as a paste label, and one too tall for a Codex pane is padded to a label. Since v4.3.7 there is one set of boxes: the relay's older controls, pairing list and answer box and the Workspace's older action lists, which nothing reached, are removed. Since v4.3.8 the relay runs version 4 only; a saved relay from before it can be read, and its agents come back as plain chats. The v4.3.5 gate passed 2,641 tests with none failed; 102 of its 103 suite scripts passed; the one other failed for leaving a slow helper process behind, and the script has waited for its processes since. On one change to two relay files, a `--changed` run went from 4 min 40 s at v4.2.9 to 54 s. The relay's decisions were compared with seven real journals: 270 agree, 2 differ as planned, none could not be judged.

The latest run, on 2026-12-22, tested the batch of v4.2.1 and v4.2.2, in which an ordinary relay question times out and its asker settles it. One wide selection covered both releases: 2,344 tests passed in 91 suite scripts, none failed, 13 known relay faults failed as expected, and there was no safety problem. The sealed small Haiku trials of the questions scripts passed in the pair. The four failed one check: its small orchestrator left the question texts out, so the settlement on an answer was not exercised. The three failed three checks: its researcher resent a held reply without the draft line, so the relay ended partial with nothing lost (R201, open). Together the runs showed the timeout notice, the settlement after it and the reply-and-wait refusal in every shape, and the settlement on an answer in the pair and the three. Nine saved samples keep revisions 1 to 3 byte for byte.

The run before it, on 2026-12-21, tested v4.2.1, which keeps seven closed workspaces and lets you pin one. Its wide selection passed 2,268 tests in 89 suite scripts, with no safety problem; 7 tests in two scripts failed, both faults of this release (the README drawing's star, a deck built before the release label changed), fixed and run again by name with 166 passing. 13 known relay faults failed as expected.

The run before that, on 2026-12-21, tested v4.2.0. It stops cache that ended jobs left from refusing new jobs: that cache, estimated, is no longer booked, and `agent-budget` frees nothing itself. The run was the wide selection under the test-safety environment, which gives no route to the real screen, tmux, power-off or home, with suites inheriting only an allowlisted environment. Results:
- 2,160 tests passed in 85 suite scripts, with no safety problem. 19 tests failed, in three scripts:
  - 15 in the memory starter's privacy check, because the rule texts had changed since they were reviewed;
  - 1 a fault of this release, when the free memory cannot be read;
  - 3 wall tests that counted the run's own other suites as jobs.

  Each was fixed, and the suites run again by name passed: `memory` and `budget`, then `views` after the deck was rebuilt.
- 13 known relay faults failed as expected (the conformance suite records them in advance).
- The new tests fail on v4.1.9, and one rehearsal on the real kernel showed the estimate falling by exactly what a job mapped.
- `tools/ci/checks.py`, the colour and clock checks and the publication scan passed.

The batch before it (v4.1.8 and v4.1.9) passed 2,220 tests in 88 suite scripts, and sealed small Haiku trials of the pair, the three and the four passed. The run before that (v4.1.7) passed 2,182 tests in 86 suite scripts.

The batch before it (v4.0.8 to v4.1.1) passed 2,052 tests in one wide run, and its trials and the sealed mode's proving run passed.

The skips that count against release mode are two network checks that need `WORKBENCH_ONLINE=1` (the official CLI installers and the OpenCode proxy), and `agent-budget` when other jobs run (in v4.2.0's runs it was skipped, since each run is itself a job). The real VM rehearsal of 2026-10-11 passed installation, repeat installation, desktop menus, clipboard, memory rename/relink and snapshots, Park/restore (since removed), rollback and reinstall. See [the verification record](docs/verification.md) for counts, versions and scope.

Sign-ins and a pair of authenticated agents still need your accounts. Hardware-specific display and voice behavior were not tested in the VM. Only Ubuntu 26.04, GNOME 50, Wayland and amd64 are currently accepted for a real install.

[Installation](docs/install.md) explains merges and recovery. [Appearance](docs/appearance.md), [workspace use](docs/workspace.md), [shared memory](docs/memory.md) and [maintenance](docs/maintenance.md) document the setup and how to keep it public-safe.

## Known and left open

These are known and not fixed yet:

- Since v4.3.4 a new relay's question settled after its time ran out reads **Unanswered**; a relay saved earlier still shows **Settled by** its asker's role. Notes and questions show Markdown marks as written, and the relay's own older controls still open the notes file in an editor ([notes-and-questions-are-read-whole](docs/decisions/notes-and-questions-are-read-whole.md)).
- Relays saved before v4.3.1 read a question written on the same line as its word, without a colon (`PAIR-ASK Should …?`), as ordinary text: you are not asked and nobody is told. New relays hold it and ask for the right form ([rules-revision-6](docs/decisions/rules-revision-6.md)).
- When a job is ended at its memory wall, the desktop shows its own "Device memory is nearly full" message. The tool cannot prevent that without weakening the wall, so the message stays.
- Rolling back to a release before v4.2.1 brings back its rule of five closed workspaces with no pins: its next save forgets the closed workspaces past five, pinned or not. Copy `~/.local/state/workspace/workspaces/` aside first ([workspaces-kept-and-pinned](docs/decisions/workspaces-kept-and-pinned.md)).
- From v4.2.7 a relay's question opens its answer box by itself at a pause in your input; an agent taking a question sends no receipt ([rules-revision-4](docs/decisions/rules-revision-4.md)). Seen once each on a real desktop: an answer box opened from a background process came up where it could be used, and the tall box of a long question was placed well. On 2026-12-22 and 23 the person also saw a relay's box open by itself. Not yet shown there: keys typed as it appears, the reading of the real idle monitor checked on its own, and what the box does when the relay's process dies (v4.3.1). A new window may take the keyboard, and it shows the question's words also on a shared screen: the accepted costs of that choice ([the-question-banner](docs/decisions/the-question-banner.md)).
- Since v4.2.5 the guard on typing recognises Codex's real input box; before it, no message was typed into a Codex member by itself. On 2026-12-22 and 23 four briefs were typed into real Codex members by paste and answered; a paste the guard does not recognise is held, and a box with an attached image, the voice strip or an unknown hint is not typed into ([the-relay-does-not-type-over-a-draft](docs/decisions/the-relay-does-not-type-over-a-draft.md)).
- The idle-job check keeps the PC on only for a job that uses processor time: GPU-only jobs, jobs moved to another cgroup or container, and long disk or network waits are outside it, and a relay started before v4.2.2 keeps measuring the live process tree ([jobs-in-a-measured-pool](docs/decisions/jobs-in-a-measured-pool.md)).
- The cache credit of v4.2.0 is an estimate, provisional until the owner confirms it. What stays booked is freed only when the kernel lets go of it; the tool frees nothing ([a-wall-per-job](docs/decisions/a-wall-per-job.md)).

- A relay keeps its release (v4.1.1) for library changes only. The update to v4.1.1 itself, a relay started before version 4 or before v4.1.1, and a release that changes an entry program, the hook settings or what relays share still need running relays ended. Not built: a check at the moment of writing that a pane still holds its agent, a shared lock between a start and an install, a check of the whole generation at a relay's start and reopen, the palette and plugins inside the generation, a notice that a newer release exists, a second look under that lock right before power-off, tests across three releases, and frozen reference copies for a relay with an OpenCode member.

- Version 4 is the default since release v4 after live trials on Claude Haiku 5.5 (the pair passed; the four did the whole job and passed once its checker accepted "eight" for "8"; see the record v4-default). Small models still forget the `---` line between two parts now and then; the relay holds such a reply and asks for it again, which costs a turn.

- Version 3 of the four-agent relay has not been run live through a killed agent or a real reboot.
- A relay member's command to power the PC off is refused in code only for a Claude member in a Workspace pane. A Codex or OpenCode member, a Claude outside a Workspace pane, and a command hidden in a script, a variable, `eval`, `xargs`, a heredoc fed to a shell, a timer or `ssh` to this machine rest on the brief's sentence alone. The refusal was verified offline only: no live run has shown Claude Code honouring it ([relay-power-off-guard](docs/decisions/relay-power-off-guard.md)).
- The texts release v4.0.4 changed for a held reply, an escalation, an expired question and the notices on strangers and jobs are verified offline only: the trial's task never makes them appear. Two of them ask for less than before under a named exception ([relay-texts-v4-0-4](docs/decisions/relay-texts-v4-0-4.md)).
- In the pair's small Haiku trials the orchestrator tends to write the human's note itself instead of asking the coder; the checker fails such a run since v4.0.5, and the task now says whose note it is (relay failure R136, decision trials-haiku-only).
- What the plan holder's new duty saves (work handed on in as few requests as a plan allows) is not measured on a plan of several steps: the trial's plan has one step, so that is read from real nights.
- Small Haiku trials before v4.0.3 gave every agent browser tools and an advisor tool that the launch line was thought to remove; in one run an agent called a browser tool once, which ran nothing. Since v4.0.3 a trial agent has no tool, and the free probe and the checker prove it ([trials-haiku-only](docs/decisions/trials-haiku-only.md)). Relay members in your own sessions still have the browser tools when Claude in Chrome is on by default for you.
- When several questions are open at once, the answer box shows the oldest one, with no way to pick another.
- Three files of the version 3 relay (`payload/agents/v3`) still ship and nothing runs them: the program that reads them is left as it is while relays run, so they go in the first release made with none running.
- The palette does not reach desktop notifications, window titles, what you type into an agent's chat, or the older forms with drop-down lists (the New pair window form that zenity shows without the Workspace's own dialog).
- Since v4.3.3 every box follows one contract, with these left out: the answer box keeps **Cancel** beside **Send answer**; without the Workspace's own dialog zenity's walk is simpler (**Cancel** beside **Back**, a typed field is not kept by **Back**); a typed new name is not kept by **Back** in either; the relay's own older controls change with its release. No box of this release has been used on the real desktop before the install ([every-box-follows-the-answer-box](docs/decisions/every-box-follows-the-answer-box.md)).
- The relay conformance suite (`tests/relay/conformance/`) records 13 known relay faults as expected failures (22 in v3.0.1; v3.0.2 fixed nine). Among them: an inbox blocked by a failed message is not reported to anyone after you take over, a stale compaction reminder, and repair notes queued behind ordinary mail. They are fixed in the coming relay releases, and each case then turns into an ordinary pass.
- A relay started before v3.0.2 keeps naming the role files it writes to `~/.local/share/agent-pair/relay-controls/`; only relays started since name the installed copies in `~/ai-memory/relay-controls/v3/four/`.
- A sealed OpenCode sandbox still sees `~/.local/state/agent-pair/briefs` read-only. It holds every OpenCode member's brief on the machine.
- The test runner cannot clean up after a SIGKILL: what its suite had started keeps running. A helper that leaves its process group and clears its environment cannot be found either; it is listed as left alone.
- The publication check `tools/ci/public_check.py` leaves out one known finding, the author address of the old merge commit `3b113f3baa`, which stays in the published history. It is matched by commit and kind and counted, so the same fault anywhere else still fails.
- Each existing conformance scenario is written for one shape; nothing forces a twin for the other. The tests added in v4.0.1 run on both.
- No live trial with real models was run for v4.0.1; its relay changes are covered by offline tests only.
- A relay started since v4.0.6 runs revision 2 of version 4's rules: its ending never gives up your message or your answer. Do not roll the workbench back to v4.0.5 or earlier while such a relay exists: the older program refuses its state ([relay-finish-v4-0-6](docs/decisions/relay-finish-v4-0-6.md)).
- The reminder that asks a quiet orchestrator once to end, go on or ask you (with the PC shutdown on) is verified offline only; in the live run the orchestrator ended on the hint first. An orchestrator that ignores it still keeps the PC on.
- Agents are guided to settle technical choices within their task and to leave destructive, outward-facing or hard-to-undo steps for your approval (the shared rule `choosing-between-options` and every version 4 brief, since v4.0.8). It is guidance: nothing in the relay checks it, and only real nights show whether agents ask less and still wait for approval ([relay-texts-v4-0-8](docs/decisions/relay-texts-v4-0-8.md)).
- A turn that dies on an error waiting cannot cure is remembered and recovered by Resume or the Try again row beside Pause, the clocks start again after a pause, the log has dates and a member busy at the start is named (since v4.0.9). These paths are shown offline only: the small Haiku trials never reach them. The relay does not bring a busy member in by itself; it says so and waits. A rollback to v4.0.8 or earlier while a failure waits loses its recovery ([relay-comes-back-v4-0-9](docs/decisions/relay-comes-back-v4-0-9.md)).
- The relay of three (since v4.1) starts only by joining three agents already running: launching new agents for it, mixed starts, a read-only check before a reopen, proof of a busy member's turn boundary with private input filtered at the hook, the conformance engines and the trial checker's cross-recipient proofs for it are not built yet ([relay-of-three](docs/decisions/relay-of-three.md)). New relays of every shape run the newest rules revision (8 since v4.4.0) and save state in its format, which releases from before that revision refuse to read; relays saved earlier keep their rules ([rules-revision-3](docs/decisions/rules-revision-3.md), [reopen-check-in](docs/decisions/reopen-check-in.md)).
- The check-in at the Resume after a reopen (since v4.4.0) is shown by offline tests and the restore drill, whose stand-ins are not real agents; it has not been seen with real Claude or Codex members ([reopen-check-in](docs/decisions/reopen-check-in.md)).
- If the relay process stops between saving a note in its journal and writing it into the notes file, that note is missing from Notes for you; the journal keeps it (relay failure R138).
- A Workspace server that still runs the right-click binding from before v4.0.1 opens ordinary paths only: a path an agent wrapped onto two lines needs the binding loaded, by reopening the Workspace on a new server or reloading its configuration.
- Most right-click actions are tested as menu rows, not as actions; Open is the exception since v4.0.1.
- Right-click Open on a bare `file://` address that ends within two columns of the pane's edge, with text on the next row, offers no Open: the two rows read as one address. A link is not affected, since its `)` ends the address ([wrapped-path-open](docs/decisions/wrapped-path-open.md)).
- Rolling back from v4.0.1 to v4 is not promised for a relay that is running: v4 cannot reopen a relay saved by v4.0.1 (the other way round works).

The relay's other known limitations are listed in [using the workspace](docs/workspace.md).
