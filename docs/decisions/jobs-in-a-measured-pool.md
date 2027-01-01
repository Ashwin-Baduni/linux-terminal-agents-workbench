# Agent jobs run in a pool of their own, measured first and limited later

- Status: accepted; its next step, a ceiling on the pool, is superseded by [a-wall-per-job](a-wall-per-job.md) (a wall on each job instead); amended by [jobs-name-their-agent](jobs-name-their-agent.md) (the claim and the kept memory stops name the pane; run records do not)
- Date: 2026-12-20
- Applies to: `payload/agents/bin/agent-budget`, `payload/agents/systemd/agentjobs.slice`, the installer's handling of slice files (`installer/transaction.py`, `installer/engine.py`)
- Enforced by: `tests/agents/test_agent_budget_pool.py`, `tests/agents/test_budget_contract.py`, `PassiveSlice` in `tests/installer/test_installer.py`, review

## Decision

`agent-budget run` starts each job in a systemd scope of its own inside one user slice, `agentjobs.slice`, which measures and sets no limit. The job starts once, after the wrapper has checked where it landed; where that cannot be done, the job runs as before after one line. Admission also counts what is really free, on the host and on the GPU, and the run keeps a private series of what the job, the pool and the desktop really took. The slice is a passive file: the installer places it and lets systemd reread it, and never enables, starts, stops or restarts it.

## Why

A night's desktop lag came from a burst of memory use under heavy reclaim, with plenty of swap free; which job caused it could not be shown, because nothing recorded what each job really took over time. The budget counted bookings only, so a start could be admitted into memory that was not there. A kernel ceiling on agent jobs is wanted, but its right size, and whether it would have helped that night, can only come from measurements of real jobs. The tool is shared and starts real work, so the first step must not change what a job sees or when it may be killed.

## Options considered

- **Chosen:** a measuring pool now (a scope per job, no limit), sampled evidence, admission against what is really free and a fresh GPU reading; the ceiling in a later release, sized from the evidence.
- **Rejected:** a soft limit at each job's claim. A job a little over its claim is throttled hard; in a small test one more MiB took 27 seconds once the group was over such a limit.
- **Rejected:** a memory floor for the desktop session, as first proposed. It cannot set aside memory the session is not using, and it counts only with matching protection on the units above it.
- **Rejected:** a ceiling on all applications (`app.slice`). It would put the browser and the terminal under the very stalls this is meant to remove.
- **Rejected:** a GPU fence through MPS. The card and driver offer no kernel fence for GPU memory; admission against a fresh reading is what can be done.
- **Rejected:** a ceiling switched on by the same install that brings the pool. A budget counted the tool's way is not the same contract as a charge limit, and running jobs would meet it unannounced.

## Consequences

The scope is entered through a handshake: `systemd-run --scope` starts a verifier (a hidden mode of the same file), the wrapper checks the exact scope, its parent slice, that the slice comes from the installed file and carries no limit, and only then lets the verifier become the command. Before that point a failure falls back once to the old way; after it, nothing starts the job again (exit 125). The command line, environment, working folder, signals, process group and the claim file are as before. The watcher reads a few small counter files on a pace of its own and never walks the process list; its cost is measured by a test. The evidence (`~/.local/state/agent-budget-runs/`, mode 0700) holds numbers only, never the command, its words, the folder or the pane. Workers a job leaves behind stay in its scope, are said at the leader's exit and are shown by `agent-budget` status; they are not counted as a job. Sandboxes: a trial runner started through the tool brings its sealed namespace into the pool; OpenCode's sandbox has no tool, claims or bus inside, so heavy work there is handed to an agent on the host.

The next step, a ceiling on the pool, waits for a gate: traces of real jobs covering a start, overlapping jobs, a checkpoint and the desktop at rest and busy; a disposable capped pilot with real checkpoint recovery; no stuck claim; a job that dies at a limit says why; the desktop stayed responsive. It is switched on at a clean boundary between jobs and never lowered under running ones.

## How to check

`tests/run.py budget` (the handshake's markers for every exit, signals, the evidence, the sums of both worked examples, the GPU parser, the watcher's cost) and `tests/run.py installer` (`PassiveSlice`). A reviewer checks that nothing ever enables, starts, stops or restarts the slice, and that the slice file sets no limit.

## Update (2026-12-21, with v4.2.2): a job in the pool is measured by its scope

A relay's idle-job check (a job keeps the PC on while it used one second of processor time in the last 15 minutes) now reads, for a job `agent-budget` placed in the pool, the scope's own `cpu.stat` `usage_usec`, which keeps the time of children that already exited. The scope is found from the run's record (`agent-budget-runs/active/<pid>.json`), matched on the wrapper's process id, its start and the pool placement, with the unit name derived from the run id and read only beneath the jobs slice of the current user. Any other job is measured by its live process tree, as before. A change of source or identity, or a counter that goes backwards, starts the 15 minutes again. A pool job whose counter cannot be read keeps the PC on and is said once. The tool also records the scope's processor time in its samples, so a later case can be read from the evidence.

Limits: a relay started before v4.2.2 keeps the tree measure. GPU-only jobs, jobs moved to another cgroup or container, and long disk or network waits use no processor time and are outside the guarantee. Failure row R200.
