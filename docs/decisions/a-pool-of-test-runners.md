# A test run is a pool of child runners, one per script or shard, as many at once as the budget offered allows

- Status: accepted
- Date: 2026-12-23
- Applies to: `tests/run.py` (`SPLITS`, `ALONE`, `ALONE_TESTS`, `PRIVATE_PROCESSES`, `--jobs`, `--serial`, the report), `tools/ci/pool.py`, `tools/ci/reaper.py`, `tools/ci/shard.py`, `tools/ci/changed.py` (`raw`)
- Enforced by: `tests/run.py tooling` (`tests/repo/test_pool.py`, `test_shard.py`, `test_run_cleanup.py`); the runner's own checks of every listing and every unit's report and cleanup

## Decision

Run every script, and every shard of the long ones, as a unit with a scratch root, home, socket, marker and process groups of its own, three units at once for each thread offered and at most 36. Run alone, after the pool and with the reason said, only what measures the machine or cannot share it. A failure in the pool fails the run and is never turned green.

## Why

The full set still took about a quarter of an hour (974 s for the gate of v4.2.8 in three lanes), and every change waited for it. Measured on 2026-12-23: 88 of 90 scripts ran side by side in 166 s with the same outcomes, because the units mostly wait (about 850 processor seconds against about 3,700 seconds of units); at 34 to 37 units on 10 processors nothing failed that did not fail for a known reason, and memory peaked at 2.9 GB. So the number of slots matters more than the number of threads. The harness alone takes 515 s whole and 94 s in 8 shards with the same 34 tests and outcomes.

## Options considered

- **Chosen:** a pool that starts the longest units first, with tested splits of the long scripts and a short list that runs alone.
- **Rejected:** more fixed lanes. A lane waits for its slowest script, and the balance has to be kept by hand.
- **Rejected:** balancing by saved test times. About 15% faster, for a file that goes stale.
- **Rejected:** more than three slots a thread. Not tried, so not allowed.
- **Rejected:** making the narrow selection narrower by itself to save time. The wide report only records what the narrow choices would have run ("shadow"); the selection does not change.

## Consequences

- A script joins `SPLITS` only with the same tests and outcomes split as whole, and a listing that fails, is empty or is cut short fails the script; it is never run whole instead.
- A script that looks at every process gets a process list of its own (bubblewrap); where none works it runs alone.
- A test whose verdict depends on how fast the machine is must wait for what it measures (processor time gained), not for a time on the clock.
- A test that fails twice only under load goes on the alone list with a row in the failure table.
- `--lanes` is accepted for one release as a name for the pool. This record replaces [release-gate-in-lanes](release-gate-in-lanes.md).
- Two whole runs at the same time are still not made safe.

## How to check

`tests/run.py tooling`: a made-up set run in the pool gives a serial run's results test by test; one unit's cleanup leaves a sibling's processes; a dead unit's helpers are found and ended; a reused process id is never signalled; an unreadable listing or registry fails its unit; the options and their refusals hold. `python3 tools/ci/pool.py compare A.json B.json [SCRIPT ...]` compares two reports by script and test id.
