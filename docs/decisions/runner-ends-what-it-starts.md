# The test runner ends what it starts: by process group, then by the run's own mark

- Status: accepted
- Date: 2026-12-13
- Applies to: `tests/run.py` (each suite's session and process group, the signal handlers), `tools/ci/reaper.py`, the shards of `--shards`
- Enforced by: `tests/run.py tooling` (`tests/repo/test_run_cleanup.py`); the runner's leftover check after every suite; review

## Decision

Each suite script runs in a session and process group of its own, and its environment carries `WORKBENCH_TEST_RUN=<a random id for this run>`. When a suite ends, whatever is left in a process group the runner created, or carries that exact environment entry, is listed, ended and counted as a failure of that suite. A process that only names the run's scratch folder is never signalled; it is listed once under "Left alone". When the runner gets SIGTERM, SIGINT or SIGHUP, it does the same for the suite that is running (every shard of it), says which processes it ended, removes the scratch folder and exits with 128 plus the signal's number. A second signal during that cleanup only shortens the waits.

## Why

A leftover process once opened real dialogs after its test had ended ([testing.md](../standards/testing.md)). A helper can leave its group (`setsid`, a daemon whose parent has gone), but it keeps the environment it was started with, mark included, which is how it is found again. A path in a command line is no proof: a `tail -f` of a test log, or a person's shell inside the scratch folder, names it too and was not started by the run. A runner stopped halfway, by a person or by a timeout, must not leave relays, tmux servers or stand-in agents behind.

## Options considered

- **Chosen:** the process groups the runner created, then every process carrying the run's exact environment entry. Neither can reach a process that is not the run's.
- **Rejected:** ending every process whose command line or environment names the scratch folder. It also ends observers the run never started, such as a `tail -f` of a test log.
- **Rejected:** `pkill` by name. It would also end the owner's own tmux servers and agents, which share the names.
- **Rejected:** cgroups. They need a cgroup the runner may write to, which it cannot count on in a desktop session or a container.

## Consequences

- SIGKILL cannot be caught, so a runner killed that way leaves what its suite started. The leftover check of the next run does not see it, because it belongs to another scratch folder.
- Accepted trade: a helper that leaves its process group and scrubs its environment cannot be found, and is reported like an observer, under "Left alone".
- Release mode (`--require-all`) refuses any run that would leave a suite out, so a release report always covers every suite ([testing.md](../standards/testing.md#choosing-and-splitting-a-run)).
- The runner and its parents are never ended, and a group nobody is in is never signalled.
- The report JSON says when a run was `interrupted`, and by which signal.

## How to check

`tests/run.py tooling`: stopping the runner ends what the suite started and every shard's processes, and nothing else; a suite that ends leaving helpers fails and only what it started is ended; a process is marked only by the exact entry in its environment; a process that only names the run's folder is left alone.

## Update, release v3.0.6, after the second review

The text above was corrected in this release: the runner first also ended every process that named the scratch folder, and now ends only its own process groups and what carries its mark (`WORKBENCH_TEST_RUN`). Release mode refusing a run that leaves a suite out is new too.
