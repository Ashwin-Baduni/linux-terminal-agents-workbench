# Decision records

One file per decision: what was decided, why, what was rejected, and how it is checked. Records replace the reasons that used to sit in code comments and private notes, so an agent starting a task can find them, and so can a reviewer checking one.

## When to write one

- A change chooses between options, and someone could later ask "why not the other one?"
- The owner sets a rule or a preference: a colour, a timing, a label, a behaviour.
- A rule in a standard needs its reason kept.

There is no need for one when only one option is reasonable, or for a bug fix that restores intended behaviour; the test covers that.

## How

1. Copy [_template.md](_template.md) to `docs/decisions/<slug>.md`. The slug is two to five lowercase words naming the subject (`one-palette`, `twenty-four-hour-clock`). Records carry no numbers, so agents working in parallel cannot pick the same one.
2. Keep it to one screen. Long evidence stays in the plan that produced the decision; the record keeps the conclusion and the rejected options.
3. Add a row to the table below, in its group. Review checks that every record has a row and every row has a record.
4. In the code that follows the decision, add a comment `decision: <slug>`. Review checks that the record exists.
5. Changing a decision means a new record. Set the old one's status to `superseded by <new slug>` and leave it in place.

## Records

### Repository and process

| Record | Decision | Status |
|---|---|---|
| [single-source](single-source.md) | This repository is the only source; machines are installed from it. | accepted |
| [project-name](project-name.md) | The project is MARI, the Multi-Agent Relay Interface; identifiers on installed machines keep the old name; it is shared as it is, to fork and adapt. | accepted |
| [batch-of-four-releases](batch-of-four-releases.md) | v4.0.8, v4.0.9, v4.1 and v4.1.1 were built in order, one local commit each, and tested, tried live and installed once at the end, on the owner's word. | accepted |

### The installer and the memory

| Record | Decision | Status |
|---|---|---|
| [memory-rules-block](memory-rules-block.md) | The working rules live in one managed block of `~/ai-memory/MEMORY.md` and one note each in `~/ai-memory/rules/`; everything else in the memory is its owner's. | accepted |
| [installer-index-lock-order](installer-index-lock-order.md) | The installer takes the index lock `ai-memory link` takes, before its own, and installs packages before files. | accepted |
| [result-paths-as-links](result-paths-as-links.md) | A result's path, in a reply, is a Markdown link whose text is the full path and whose address is `file://` and that path; files, commits and relay notes keep the plain path. | accepted |
| [library-generations](library-generations.md) | The relay's and the Workspace's packages are installed as whole generations under `~/.local/share/workbench/lib/`, switched in through `lib/current`; services restart on what they read, and nothing a running relay reads is changed without `--force-while-relay-runs`. | accepted; amended by relays-keep-their-release |

### The relay

| Record | Decision | Status |
|---|---|---|
| [one-relay-two-shapes](one-relay-two-shapes.md) | One relay for two or four agents; every change reaches both shapes. | accepted |
| [relay-controls-in-memory](relay-controls-in-memory.md) | Each role's reference files are rendered from the relay's code into versioned folders under `~/ai-memory/relay-controls/`; unversioned folders are never written. | accepted |
| [v4-selection](v4-selection.md) | A new relay runs version 4 only when chosen (`--protocol`, `AGENT_PAIR_PROTOCOL`, `agent-pair protocol`, then the default: `legacy` until v3.0.7, `4` since v4, see v4-default); a saved relay keeps its rules. | accepted; the older rules: superseded by version-4-only |
| [v4-default](v4-default.md) | New relays run version 4 by default; with it the planner's brief shows `PAIR-HANDOFF`, `PAIR-DONE` names held drafts and ends `partial` if sent again, and the trial checker reads the human's text beside relayed mail. | accepted; the older rules: superseded by version-4-only |
| [version-4-only](version-4-only.md) | The relay runs version 4 only; a relay saved under older rules can be read and is never run. | accepted |
| [relay-protocol-4](relay-protocol-4.md) | Version 4 is one engine and one set of words for both shapes: a journal per relay, receipt by exact text, every message typed once, `PAIR-SEND` retired. | accepted; amended by rules-revision-3 |
| [route4-over-shared-runtime](route4-over-shared-runtime.md) | Version 4 runs as one adapter, `Route4`, over the shared runtime, and owns its delivery outright. | accepted |
| [ladder-last-rung](ladder-last-rung.md) | The quiet ladder's last rung always stops the relay as stuck, notes first; the shutdown opt-in alone decides power-off; a relay with no open work waits. | accepted (updated by question-under-shutdown) |
| [question-under-shutdown](question-under-shutdown.md) | A blocking question waits for the person; with the PC set to shut down it expires after 30 minutes of that period, and a second `PAIR-STUCK` stops the relay as stuck. | accepted |
| [wait-alarm-v4](wait-alarm-v4.md) | Version 4 tells an item's issuer once after 2 real wake-ups and an hour with no new report. | accepted; amended by rules-revision-4 |
| [explicit-answers-v4](explicit-answers-v4.md) | Under version 4 answers are explicit, a note that asks stays a note, Resume is offered only when there is something to resume, and skip is refused where there is nothing to skip. | accepted; amended by rules-revision-4 |
| [relay-texts-v4-0-2](relay-texts-v4-0-2.md) | Texts that say what the relay already does ship on offline tests; texts that change what an agent is asked wait for a live trial; the third repair note says it is the last; a timed request is shown only to a role that gives work out. | accepted |
| [relay-power-off-guard](relay-power-off-guard.md) | While its relay runs, a Claude member in a Workspace pane has a command to power the PC off, restart, suspend, log out or switch the PC shutdown on refused in code; the strip says so in fixed words; fails open before the decision, firm after it. | accepted |
| [relay-texts-v4-0-3](relay-texts-v4-0-3.md) | The brief gives the reason for its one prohibition once, inside the limits; the plan holder hands on the plan's work in as few requests as it allows and checks the finished work (four only); a PASS counts only for the wording it ran on. | accepted |
| [relay-texts-v4-0-4](relay-texts-v4-0-4.md) | The relay's texts say what the program does: a held reply is resent or given up only on purpose (an ID alone cannot mark it resent), a relay line names only moves the relay accepts, an unanswered question gives no permission, and agents read no other process's command line; no word or limit changes; release needs a pass of both shapes on the final wording, with a named exception for two narrowing sentences no scripted task reaches. | accepted |
| [relay-texts-v4-0-8](relay-texts-v4-0-8.md) | Within its task an agent settles technical choices itself (a new shared rule, a line in the rules block, two sentences in every version 4 brief); input only the person can give is asked for, and destructive, outward-facing or hard-to-undo steps wait for their approval: asking is not approval. | accepted |
| [relay-comes-back-v4-0-9](relay-comes-back-v4-0-9.md) | A turn that died on an error waiting cannot cure is remembered and recovered by Resume or a Try again row beside Pause, for the right member; Pause and Resume say what they did (Resumed in green); the clocks restart on a real unpause; date lines in the log; a member busy at the start is named and waited for, never typed into. | accepted |
| [relay-of-three](relay-of-three.md) | A third shape: an orchestrator with a researcher and a coder under it and no line between them; plans go to the coder; one list of startable shapes in the relay, a small one in the Workspace, a test between them; joined running agents only in v4.1. | accepted; "requests are the default" superseded by relay-sizes-and-purpose |
| [rules-revision-3](rules-revision-3.md) | New relays: an unnumbered answer is about the item that started the turn, a correction beside new work names its item, a plan holder with nobody under it reports progress in plain text, READY joins only as the end of the brief's own turn; format 3. | accepted |
| [rules-revision-4](rules-revision-4.md) | New relays: an ordinary question times out after 15 minutes of running time with one notice, its asker settles it with `PAIR-NOTE Q1`, every question is kept in a record the stopped strip can read, an answer by number is checked as it applies, notes count for the wait alarm on the person's task; format 4. | accepted; amended by rules-revision-5 |
| [rules-revision-5](rules-revision-5.md) | New relays: a plain, exact correction of the simple reply-and-wait conflict settles its held draft; no near-match test for a conflict draft; the refusal names the draft form first; format 5. | accepted |
| [rules-revision-6](rules-revision-6.md) | New relays: a part that names no number closes or reports work only once a turn started with it; a number is refused only while the work was certainly never typed; nothing is typed twice; after a cleared conversation queued work arrives once; a shorter line under what the person types; a one-line `PAIR-ASK` is held; format 6. | accepted |
| [rules-revision-7](rules-revision-7.md) | New relays: a question waits 10 minutes and one settled later still reads Unanswered; a relay that ends names each question never answered; a sender hears how long its mail has waited behind one running turn; a header written wrong holds the reply; format 7. | accepted |
| [reopen-check-in](reopen-check-in.md) | New relays: at the Resume that follows a reopen, a member cut off in its work gets its check-in at once, once, and its request is not sent again; rules revision 8, format 8. | accepted |
| [rules-revision-10](rules-revision-10.md) | Local clock waits, headings checked at dispatch, explicit notes in a turn the person started and recovery of all notes. Format 10. | accepted |
| [rules-revision-11](rules-revision-11.md) | New relays: a Codex message whose text arrives late stays the relay's; an ending left undecided is asked about once more after five quiet minutes; uncertain mail between agents no longer keeps the relay silent; an orchestrator back from an error is told what reached its stopped turns and who has no open work; a Codex orchestrator gets its own duty line; new final hint, "Giving out work" and "Before you end"; format 11. | accepted |
| [rules-revision-9](rules-revision-9.md) | New relays: your turn with a member whose brief was lost sends the brief again; a note about a closed item is delivered, not refused; a bare closing `PAIR-NOTHING` is dropped; format 9. | accepted |
| [the-question-banner](the-question-banner.md) | Relays started from v4.2.6 show one banner per relay for the most pressing open question, sent by a helper of their own, with no words of the question; the answer box is bound to that relay and question, takes one lock and watches its question; nothing opens, sends or copies by itself; since v4.2.7 the box opens by itself at a pause in his input, the banner is a choice and the box has no Copy button. | accepted; updated 2026-12-23 |
| [notes-and-questions-are-read-whole](notes-and-questions-are-read-whole.md) | A relay's notes and questions are shown whole in the Workspace's own box, which keeps its width, scrolls past three quarters of the screen and has only Close; each question's heading line says in words and colour what became of it. | accepted |
| [notes-without-marks](notes-without-marks.md) | The notes, the questions and the answer box show what Markdown marks mean instead of the marks; the strip and notices drop `**`; files and what agents are sent stay as written. | accepted |
| [every-box-follows-the-answer-box](every-box-follows-the-answer-box.md) | Every box says its heading once and only what cannot be seen otherwise, decides with named buttons, has Cancel on the first box and Back on later ones and never both, and reads long words whole; one renderer, one check over every producer. | accepted |
| [red-by-where-it-comes-from](red-by-where-it-comes-from.md) | A relay strip line is red only where the person is needed or must check; what an agent or the relay goes on with is in the normal colour, with the one word Unanswered in red for a question whose time ran out. | accepted |
| [errors-shown-by-who-asked](errors-shown-by-who-asked.md) | A failing `agent-pair` command prints and exits and opens no window; the Workspace shows the errors of what it ran, once; relays that could not come back are listed in one message box. | accepted |
| [relays-keep-their-release](relays-keep-their-release.md) | A version 4 relay is pinned to the library generation it started on and every program of it routes there before any import; its reference files are frozen in its folder; every published generation is kept; a library-only install goes ahead past pinned relays; status gains `release` and `holds_pc`. | accepted |
| [trial-isolation](trial-isolation.md) | Small Haiku trials run strict on a quiet machine, or sealed in a bubblewrap namespace beside a working relay, whose folders are counted as unattributed; one mode from rehearsal to checker; the boundary test fails when the walls are taken away. | accepted |
| [views-deck-packing](views-deck-packing.md) | The views deck's explorer data holds each repeated text once, losslessly and in plain text, so the deck stays under 1,000,000 bytes with the relay of three. | accepted |
| [relay-sizes-and-purpose](relay-sizes-and-purpose.md) | Each relay size says what it is for and each role what it owes the others in it; reply and wait are taught as alternatives, a request for work that needs an answer back; no word, rule or route changes, and the pair's duty lines stay; supersedes "requests are the default" for the three. Since v4.4.8 the researcher, the four's auditor and the orchestrator may each do small work beside their main job. | accepted |
| [plain-and-true-views](plain-and-true-views.md) | What a newcomer sees is true, readable and plain: a walk's photographs checked by a witness apart from the guide, the whole question or no answer collected, each line said once, the deck readable then plain, one sample day for the build; the owner chooses style from pictures. | accepted |
| [relay-finish-v4-0-6](relay-finish-v4-0-6.md) | PAIR-DONE is judged after the rest of its reply, which is applied once; a relay started since v4.0.6 runs revision 2 of version 4's rules (saved as `v4_rules`), where mail from the human and a blocking question are never given up, a pending ending returns once, and a quiet relay with the shutdown on reminds its top once; silence never ends a relay. | accepted |
| [opencode-sealed-session](opencode-sealed-session.md) | An OpenCode member of a version 4 relay gets the session's read-only reference files and a role-fixed hook socket, never the relay folder. | accepted |

### Colours and UI

| Record | Decision | Status |
|---|---|---|
| [one-palette](one-palette.md) | One palette defines every colour; every word is painted by meaning. | accepted |
| [no-palette-fallback-copies](no-palette-fallback-copies.md) | Code that can import the palette keeps no fallback copy of it; a tool that runs without it prints plain text. | accepted |
| [role-catalogue](role-catalogue.md) | One role catalogue (`payload/shared/roles.toml`) names every role; the palette builds its role words from it. | accepted |
| [views-deck-generated](views-deck-generated.md) | The views deck (`docs/views`) is captured or rendered from the code, never drawn; `build.py --check` fails when it differs. | accepted |
| [chosen-row-fill](chosen-row-fill.md) | The chosen row of a list dialog is marked by a clearer fill and rose words, with no bar; GTK's own keyboard focus ring stays; only the dialogs' list rows change. | accepted |

### The Workspace

| Record | Decision | Status |
|---|---|---|
| [wrapped-path-open](wrapped-path-open.md) | Right-click Open joins a path the pane wrapped, works the file out once when the menu opens, and opens that file; a local `file://` address opens the one file it names, or nothing. | accepted |
| [workspaces-kept-and-pinned](workspaces-kept-and-pinned.md) | Every pinned closed workspace and the `max(3, 7 - P)` most recent others are kept, by one function; pins live in `pinned.json`; a gold star marks a pinned row and the fourth button reads Pin or Unpin by the chosen row, with a purple edge; an unpin that would forget a workspace asks first, naming its folder and last use. | accepted |

### Agent jobs

| Record | Decision | Status |
|---|---|---|
| [jobs-in-a-measured-pool](jobs-in-a-measured-pool.md) | `agent-budget run` starts each job once, in a scope of its own in a passive pool slice that measures and sets no limit; admission also counts what is really free; the ceiling waits for evidence from real jobs. | accepted; its ceiling on the pool superseded by a-wall-per-job |
| [a-wall-per-job](a-wall-per-job.md) | Each job's scope gets its own wall, claim + max(0.5 GiB, claim/4), booked in full under one lock and read back before the go; no wall on the pool, no throttle; the end line says only what the evidence supports; sizes are learned from the last five good runs; `measure` is the operator's way back. | accepted; amended in v4.2.0: estimated cache of ended jobs not booked, no reclaim (provisional) |
| [jobs-name-their-agent](jobs-name-their-agent.md) | A job is named by the pane that started it, read once at launch; a job stopped for memory gives one notice and is kept in a short private history; no relay reminder, no bigger walls, nothing changed in GNOME's own notice. | accepted |
| [a-paused-relay-types-its-checkpoint](a-paused-relay-types-its-checkpoint.md) | While paused a relay types only the current pause's checkpoint, bare; briefs queued by a compaction, a clear or a retry wait and go once on Resume, repeats merged; for every shape and transport. | accepted |
| [mail-that-waits-is-shown](mail-that-waits-is-shown.md) | The status record and the relay's controls menu count, per member, the mail that waits for it and say why, never its text; `agent-pair status` is unchanged. | accepted |
| [the-relay-does-not-type-over-a-draft](the-relay-does-not-type-over-a-draft.md) | The relay pastes only into an input box seen empty and presses Enter only when it shows exactly the expected paste; otherwise nothing is written, or the paste is held for the person. Best effort, with what is not caught listed. | accepted |

### Testing

| Record | Decision | Status |
|---|---|---|
| [trials-haiku-only](trials-haiku-only.md) | The relay's qualification trials run Claude Haiku 5.5 at low effort in every role, on one isolated launch line that gives an agent no tool, run by the integration owner before a default switch. | accepted |
| [test-what-changed](test-what-changed.md) | Before a push, run only the suites the change reaches (`tests/run.py --changed`); a second agent reviews the plan once, not the code round after round. | accepted |
| [runner-ends-what-it-starts](runner-ends-what-it-starts.md) | Each suite runs in its own process group; what is left in it, or still names the run's scratch folder, is ended, also when the runner is stopped by a signal. | accepted |
| [changed-selection-by-reverse-dependencies](changed-selection-by-reverse-dependencies.md) | `tests/run.py --changed` runs the suites of the changed components and of every component that uses them; what the map cannot rule out runs everything; a base git cannot resolve stops the run. | superseded by changed-two-selections |
| [changed-two-selections](changed-two-selections.md) | `--changed` is narrow (declared inputs, direct readers, own scripts) for the working loop; `--changed --wide`, which contains it, runs once before a release. | accepted, amended by a-small-release-tests-little |
| [a-small-release-tests-little](a-small-release-tests-little.md) | A file on the reviewed direct list, and a release label proved by its diff, run what reads them and are never walked through the components that use them; a planned chain of releases is tested once, against the commit before it. | accepted |
| [a-longer-list-is-not-a-new-runner](a-longer-list-is-not-a-new-runner.md) | While working, a runner or map whose only change is new entries in its test lists, proved against the base, runs what grew instead of everything; a release gate is unchanged. | accepted |
| [the-menu-in-parts](the-menu-in-parts.md) | The right-click menu is the library package `wb_menu`, ten modules in one order; `menu.py` stays the file every caller loads. | accepted |
| [reads-are-observed](reads-are-observed.md) | The runner sees which shipped files each script read, from access times, and lists the reads the map does not declare; it chooses and fails nothing. | accepted |
| [relay-suite-in-shards](relay-suite-in-shards.md) | `--shards N` splits the relay's end-to-end scripts over isolated processes with the results of a serial run; releases use 4. | accepted |
| [release-gate-in-lanes](release-gate-in-lanes.md) | `--changed --wide` runs three fixed lanes of whole scripts side by side, each in a child runner of its own, then the rest alone, in 4 shards; a lost record fails its script. | superseded by a-pool-of-test-runners |
| [a-pool-of-test-runners](a-pool-of-test-runners.md) | Every script or shard is a unit with a home, socket and processes of its own, three a thread offered and at most 36; only what measures the machine or cannot share it runs alone. | accepted |
| [ci-on-github-actions](ci-on-github-actions.md) | CI on GitHub Actions runs the repository checks and the quick suites in an Ubuntu 26.04 container, public, with no secret and no third-party action. | superseded by checks-run-locally |
| [checks-run-locally](checks-run-locally.md) | Nothing runs on GitHub; the checks (lint included) and the suites run on the developer's machine before a release. | accepted |
| [a-refused-urgent-message-is-sent-again](a-refused-urgent-message-is-sent-again.md) | An urgent message Codex provably did not take waits and goes once in the next delivery; one with no clear answer is never sent again. | accepted |
| [a-codex-lead-is-told-where-notes-are-read](a-codex-lead-is-told-where-notes-are-read.md) | A Codex orchestrator is told that only addressed parts of its final reply are forwarded; progress messages stay unread. | accepted |
| [a-limit-with-a-known-end](a-limit-with-a-known-end.md) | A usage limit whose end the vendor names is waited out when it ends within five and a half hours (a Claude session limit always does); a later one pauses the relay once nothing else can move, without holding the PC; rules revision 12. | accepted |
