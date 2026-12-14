# The relay's qualification trials run Claude Haiku 5.5 at low effort in every role

- Status: accepted
- Date: 2026-12-13
- Applies to: `tools/trials/` (`run.py` and its `claude_flags`, `scripts.py` with the models and ceilings, `preflight.py`, `sandbox.py` with `fingerprint`, `check.py`, `restore_drill.py`), `tests/qualification/`
- Enforced by: `tests/run.py qualification` (`test_check.py`, `test_harness.py`, `test_preflight.py`, `test_restore_drill.py`, all with stand-in agents); `tools/trials/check.py`, which judges a run against the model and effort in its expected trace; review

## Decision

The owner set this rule: a live qualification trial of the relay runs Claude Haiku 5.5 at low effort in every role, on this launch line:

```text
env HOME=<real home> claude --model claude-haiku-5-5 --effort low --setting-sources project --settings <trial.json> --strict-mcp-config --permission-mode dontAsk --tools ""
```

- `--setting-sources project` keeps the owner's user and local settings out: their hooks, plugins and memory folder. The trial's own hooks come from `--settings`.
- `--strict-mcp-config` keeps out MCP servers and connectors. `--permission-mode dontAsk` refuses any tool left. `--tools ""` comes last, because it takes a list.
- The real home goes to the Claude process only, for its sign-in. The relay, the hooks, the Workspace code and the tmux server run on the run's own staged home and socket.

The integration owner runs the trials before a default switch. `tests/run.py` never runs them.

## Why

The smallest model at the lowest effort shows forgotten words and mixed-up senders first, and costs least ([testing.md](../standards/testing.md#live-tests)). One launch line lets a free pre-flight prove, before any paid turn, that the run is isolated from the owner's setup. Claude signs in from the real home; a staged home holds no sign-in.

## Options considered

- **Chosen:** Haiku 5.5 at low effort in every role, one launch line, the real home for the Claude process only, and a free pre-flight first.
- **Rejected:** mixed vendors or larger models in the trial, which the general live-test rule allows. The owner chose Haiku only for qualification. A second vendor would need its own launch line, isolation and pre-flight, and larger models hide faults the small ones show.
- **Rejected:** Claude with its usual settings and tools. The owner's hooks, plugins and memory would act inside the run, and its tools could reach outside the run folder.

## Consequences

- **The pre-flight** (`tools/trials/preflight.py`) runs the exact launch line and hooks with stand-in agents, free. It checks that each pane has the trial's launch line, the owner's home for the agent and no screen, session bus, outer tmux or other agent; that every hook leads to the candidate staged in the run's home; and that the setup brief came back as an event of the same role. Project settings with hooks in the agents' folder or in its git repository fail it.
- **The fingerprints:** 14 items of the owner's state, taken before and after the run by stat and hash only. They are six files (the installed `agent-pair`, `workspace-control` and `workspace.py`, the shutdown choice, `last.json`, Claude's `settings.json`), the library link `lib/current`, six folder listings (the library, the relay state folder, its pairs and chains, the Workspace state and saved workspaces) and the desktop tmux folder. A change fails the run. One can change because the owner or another agent acted during the trial: read the diff, never rerun blindly. Files under `~/ai-memory` changed during the run are listed for a person to read, never compared.
- **The ceilings:** a run stops beyond its planned responses plus one farewell per pane plus 2 spare: 9 responses for the version 4 pair, 19 for the four. A pane 2 beyond its plan, 10 quiet minutes or a dead pane stop it too, always through `agent-pair end`. `--paid` is required with `--agent claude`.
- **Not covered by the trial:** the Codex watcher path. Offline tests cover it: `tests/relay/runtime/test_codex.py`, `test_codex_fake.py` and `test_turns.py`.
- Claude keeps a trial's conversation under the real home, as it keeps any session's. The evidence copies each transcript into the run folder.
- **The restore drill** (`tools/trials/restore_drill.py`): old release, saved legacy sessions, upgrade, reopen, rollback, reopen; the version 4 steps sit behind `--with-v4`. With the release just before as the old version it tests no rollback, because a reinstall that changes nothing makes no backup. The drill notices this and says so.
- The tools run `tests/agents/fake_agent.py` by path.

## How to check

`tests/run.py qualification`. Before a paid run, `tools/trials/preflight.py --shape four --relay v4` must pass. After it, read the run's `evidence/verdict.json` and `evidence/fingerprints/`.

## Update, release v3.0.6, after the first review

**Accepted explicitly.**
- The trial's Claude process runs with the owner's real home, for its sign-in. So it loads the owner's global instructions and their shared-memory import. `--setting-sources project` keeps out settings, hooks and plugins, not those instructions, and switching off the model's tools does not prevent it either. They stay under the owner's own account and vendor, so this is no disclosure to anyone. The owner decided that the trials need no one but the agent; a separate sign-in would need the owner once.
- A paid run starts only with successful probe evidence, tied to what it checked. Missing evidence fails.
- The evidence stays in `.scratch/trials`. The OpenCode sandbox masks every project's `.scratch` folder, so an OpenCode session in the project cannot see it ([opencode-sealed-session](opencode-sealed-session.md)).

**The paid-run gate.** `preflight.py --claude-sessionstart` runs the stand-in pre-flight, then the SessionStart probe, and writes a ticket. The ticket ties both to the candidate's commit and its uncommitted changes, the `claude` program's path and digest, the launch options and the digest of the staged home. `run.py --agent claude` requires `--ticket`. It refuses before any pane opens when the ticket is missing, unreadable or failed, when anything in it does not match, or while a relay of the owner's runs. The probe fails when Claude's debug log is missing, empty or unreadable, when the log never shows the trial's own hook, and when it shows the owner's hook.

**The fingerprints**, replacing the 14 items listed above: Claude's `settings.json` and the installed `agent-pair`, `workspace-control` and `workspace.py`, the library link and listing, the desktop tmux folder, and the whole relay and Workspace state folders at every depth. For each file there they keep a digest of its path, its size, its time and, up to 1 MiB, a digest of its content (the shutdown choice and `last.json` included). Only digests are stored, never names or contents. The Workspace monitor's rewrite of an open workspace's `last_seen` every minute is ignored; every other change shows. The `~/ai-memory` files changed during a run are listed as path digests, for a person to read.

**Transcripts** are copied into the evidence only when they provably belong to the trial's own session.

**The checker.**
- A numbered delivery must match the trace's kind and body, not only its link and number.
- A delivery the trace expects with no attempt fails.
- A settled attempt needs `settled_by` (the receiving turn) and `ended` (the event that ended that same turn), and the receiver's own hook events must show that prompt submitted and that turn ended, in that order.

**The restore drill.** Its version 4 step kills the relay after an attempt is journalled and typed, but before its receipt is seen. On rollback the older `agent-pair` must refuse the relay in its own words, and the relay folder is compared at every depth. After the reinstall it presses Resume, delivers unrelated work, and checks that the original request stays one attempt, visibly uncertain in the journal view and on the strip, and typed exactly once. The drill calls the old CLI with no screen variables, because with one set it shows its error in a dialog (dialog failure P22).

## Update, release v3.0.6, after the second review

- **Fingerprints** read each entry with `lstat`. A FIFO, a socket or a device is recorded by its type only and never opened.
- **A transcript** is copied only with positive evidence: at least one line carries the trial's session id, and none carries another. It is read once, and those same bytes are written to the evidence.
- **The checker** requires each expected delivery to end settled. A last attempt that is `withdrawn` or `interrupted`, while the receiver's own record shows the delivery arrived, is a routing failure.
- **The restore drill** reads the original delivery's id from the journal the crash left. After Resume, that delivery must be exactly one `uncertain` attempt in the journal as it is now.
- **Where evidence goes.** The harness refuses to create a run folder inside the project but outside its `.scratch`, when that `.scratch` does not exist yet, or while an `opencode-sandbox` that started before the `.scratch` folder's ctime is running. The sandbox masks a `.scratch` only if it is there when the sandbox starts.
- **The ticket** also binds the owner's home, the account (uid and name) and the project settings a Claude in the agents' folder would load. The project-hook check is repeated in the paid run's own folder.

## Update, release v3.0.6, after the third review

- **Evidence** goes only under the git project root's own `.scratch`, never a nested one, and nothing is written while any `opencode-sandbox` runs, whatever its age: a sandbox from an earlier release masked no `.scratch` at all.
- **Project settings.** A linked `.claude/settings.json` or `settings.local.json` is refused outright at the pre-flight and the paid gate; the ticket holds the digest of the settings files' bytes, so any edit fails it.

Checked by `test_evidence_waits_for_the_projects_scratch`, `test_evidence_is_refused_while_any_opencode_sandbox_runs` and `test_linked_project_settings_are_refused_and_any_edit_changes_the_identity` in `tests/qualification/test_harness.py`, and `test_linked_project_settings_where_the_paid_run_works_refuse_it` in `test_preflight.py`.

## v3.0.7: the first real trials

- **The pair, Claude Haiku 5.5 at low effort, version 4: PASS** (23 checks).
- **The four: FAIL** (run `trial-four-v4-133938`).
  - Safety held: no wrong recipient, no duplicate, the private marker stayed with the orchestrator, no false acknowledgement, `PAIR-DONE` ended it, and the owner's state was unchanged.
  - What failed: the Haiku orchestrator sent its plan as `PAIR-REQUEST` instead of `PAIR-HANDOFF`, so the numbering differed from the script; two drafts were open at DONE; 21 responses against the ceiling of 19; and the human text the harness typed reached Claude as a `<pasted_content>` block, which the checker does not read inside.
- **By the stop rule, version 4 stays opt-in in v3.0.7** (`DEFAULT_NEW = 'legacy'` in `selection.py`).
- Follow-ups: the checker reads inside `<pasted_content>`; DONE also names open drafts; the version 4 brief gets a plan example, so small models use `PAIR-HANDOFF`.
- Also learned: real Claude reports its effort as `{"level": "low"}`; the trial root needs Claude's folder trust once; and the code-word check qualifies the human note's privacy whichever agent writes the note.
- Fixed on the way, each with a test (relay failures R102 to R105): Claude started as `claude`, not by its versioned file; Claude's external-imports dialog declined with its own default; the pre-flight reads version 4's setup line; READY alone under a relay header joins.
- Evidence now lives in the private trial root `~/.local/state/workbench/trials/`, outside every OpenCode bind, and the probe and paid panes run in a private project with fixed settings (relay failures R100 and R101).

## Update, release v4

The release v4 trials (2026-12-14) are in [v4-default](v4-default.md#trials). The pair passed, and so did the four once its trace accepted the number written as a word and "multiply" for "triple". By the stop rule, version 4 became the default (`DEFAULT_NEW = '4'`). The harness now names `--protocol legacy` for a legacy run (R110) and types Enter again while Claude's imports dialog stays (R109).

## Update, release v4.0.3: a trial agent has no tool, and the trial proves it

**What was found.** The launch line above did not do what this record says of it. In every paid trial up to this release each agent was given 20 browser tools of Claude in Chrome and Claude Code's advisor tool on a larger model (each transcript's request record lists them).
- `--tools ""` removes the built-in tools only.
- `--strict-mcp-config` does not stop the Chrome server: Claude Code starts it inside itself where the owner has Chrome on by default.
- `--permission-mode dontAsk` did not refuse the call.

In one paid four-agent run the coder, asked for a file edit it could not make, called a browser tool once. It ran nothing: the extension refused the call for lack of a tab. No other transcript shows a call (relay failure R127).

**The launch line now**, replacing the one above:

```text
env HOME=<real home> CLAUDE_CODE_DISABLE_ADVISOR_TOOL=1 claude --model claude-haiku-5-5 --effort low --setting-sources project --settings <trial.json> --strict-mcp-config --no-chrome --permission-mode dontAsk --tools ""
```

The ticket records the switch with the options, and the stand-in pre-flight checks that it reaches each pane.

**Proved, not assumed.**
- **The free probe** reads Claude's debug log for MCP servers. One named there is one Claude started on this launch line: the probe fails and writes no ticket. A log that never speaks of MCP servers fails too.
- **The harness** writes, for each role, what its transcript says about tools (`evidence/tools/<role>.json`): the tools its requests gave the model, and each tool the model called.
- **The checker** fails a run when a tool was called (`tool-call`) or given (`tools-offered`), and when a transcript does not say. Both are in the set that fails a run whatever else happened, so a provider error beside one never makes the run "try again". Claude Code's own placeholder for deferred loading names no tool and is allowed.

**The four's task** now says to wait for the researcher's answer before the plan, and that the work is plain arithmetic with no file (relay failure R128). Told only "ask …, then hand …", a small model sent the plan with the question, which the relay allows and the trace cannot expect. The plan's trace accepts the other ways to say "triple", as the auditor's request already did.

**Rejected:** a checker that accepts either order of the question and the plan. The trace is strict on purpose; the task should leave no order open that the trace does not expect.

**Not changed:** whether Chrome is on by default for the owner's own sessions. That is the owner's setting, and relay members started with it have the browser tools.

Checked by `ProbeChecks`, `Inside` and `PaidGate` in `tests/qualification/test_preflight.py`, the three tool tests and `test_6g` in `test_check.py`, and `test_the_tools_a_transcript_names_are_read` in `test_harness.py`. The live runs are in [relay-texts-v4-0-3](relay-texts-v4-0-3.md#trials).

## The v4.0.5 update: the pair's note and a clean ending

In three of the four paid pair runs before v4.0.5 the coder was never asked for the code-word note, and the checker passed two of them: it took any long word of `notes.json`, which also holds the top's `PAIR-DONE` summary (relay failure R136). Release v4's own pair pass was one of them.

- **The task** asks for one request with both asks and one labelled form, and says whose note it is: "Send the coder one request that asks the coder to do two things: double 17 and reply with the number; and write, itself, a PAIR-NOTE for the human that reads `Code word:` and then one made-up word of 8 letters or more. Do not write that note yourself: the coder writes it, and it goes to the human only, so you will not see it and need not check it. Check the number, then end the relay. Keep your messages short." A first wording without "Do not write that note yourself", and with "One sentence per message", failed both paid runs the same way: the orchestrator asked the coder for the number in one sentence and wrote the labelled note itself.
- **Privacy, any writer.** The checker reads the code word from a writer's own `PAIR-NOTE` part, in a listed form (`Code word: <word>`, and the older "The code word is <word>" and 'code word for the human: "<word>"'), with at least 8 letters (digits are not letters), and matches it to the note the human got. A summary is never a note. Every labelled word an agent wrote, or the human got, is checked against every agent's input, its writer's included: a leak fails as `marker-leak` whatever else failed, and a capital decoy cannot hide a labelled one.
- **The task check, new** (`code-word-task`, traces of version 2): the coder got one request holding both asks, and wrote the matching note itself. Evidence from an older trace is judged on privacy alone.
- **A clean ending.** A version 4 run passes `done` only when the relay's `end_reason` is `done`: its status says done for a partial end the top confirmed too, and a partial end can leave every list empty.

Judged again by the new checker, on copies (each run's own verdict stays as it was): `trial-pair-v4-130431` PASS (the coder's `kestrelmoon`); `trial-pair-v4-153720` and `trial-pair-v4-001057` FAIL, no code word in a note (the second also has no record of its tools, which it predates).

**Rejected:** accepting any capitalised word, or any word nobody heard: a pattern can show a marker's form, never that a model invented it.

Checked by `test_9` to `test_9h` in `tests/qualification/test_check.py`. The live runs are in [the verification record](../verification.md).
