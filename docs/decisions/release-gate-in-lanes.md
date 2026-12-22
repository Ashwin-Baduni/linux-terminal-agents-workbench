# The release gate runs its long scripts side by side, in fixed lanes of child runners

- Status: superseded by [a-pool-of-test-runners](a-pool-of-test-runners.md)
- Date: 2026-12-22
- Applies to: `tests/run.py` (`LANES`, `--lanes`, `--serial`, `--scripts`, `COUNTED_FROM_OUTPUT`, the report), `tests/support.py` (`record_results`), `tools/ci/lanes.py`
- Enforced by: `tests/run.py tooling` (`tests/repo/test_lanes.py`, `test_shard.py`, `test_run_cleanup.py`), `tests/repo/test_run_results.py`; the parent's check of every lane's report and cleanup

## Decision

`tests/run.py --changed --wide` runs three fixed lanes of whole scripts at the same time, each in a child runner with a scratch root, home, socket, marker and process groups of its own, and then every other script alone. It uses 4 shards by default, and `--serial` turns both off. Every unittest script must leave a record listing each test's id and outcome; a missing or invalid record fails it.

## Why

The owner found the last run before a release too long: 35 minutes 36 seconds for 91 scripts in 4 shards on v4.2.2, and 55 minutes the day before, when the split was forgotten. Thirteen scripts held 86% of the time. Two scripts at once in one runner would end each other's healthy processes, because the cleanup after a suite ends whatever carries the run's marker, so whole lanes need runners of their own. The count files held summaries only: a script that lost its record and printed a PASS line could pass, and two runs could not be compared test by test.

## Options considered

- **Chosen:** whole scripts in fixed lanes, by child runners, lanes first and then the parent alone. The budget suite, the scripts that need a screen and the cleanup self-tests stay out of every lane.
- **Rejected:** threading the present loop. One stage, so one suite's cleanup ends a sibling's processes.
- **Rejected:** more scripts in `SHARDABLE`. Perfect four-way splits of the next two give about 27 minutes 42 seconds, and the harness would exceed its socket path.
- **Rejected:** a work queue with a timing database, and a fourth lane of short scripts (15.8 seconds to gain).

## Consequences

- The parent makes each lane's marker and root before its child starts, and the child registers each suite's process group with the parent and retires it after its cleanup. A lane that dies, and a signal at any moment, is cleaned by marker and registered groups. A helper that left its group and shed its marker stays out of reach, as in a serial run.
- A failure in a lane fails the run. The runner prints the command that runs the script alone; a pass there means "load suspected", never a green gate, and a script that fails only in its lane twice leaves its lane.
- Only `--changed --wide` is fast by default; `--serial` is the way back and the form of the isolated rerun.
- Two whole test runs at the same time are not made safe: the cleanup self-test finds its helpers by sleep durations.
- A lane's scratch root (`<base>/wbt-<lane>-XXXXXXXX`) is 10 bytes shorter than a serial run's, so the harness's longest socket path fits under every temporary base.

## How to check

`tests/run.py tooling`: two lanes give a serial run's results test by test, a lane's cleanup leaves the sibling's helper alone, a dead lane's helpers are found and ended, a signal at the launch and one in the middle of a shard end every lane and spare a process with another marker, a lost record and a swapped test fail, and the options and their refusals hold. The release's wide run is compared with a serial baseline of the nine lane scripts by `tools/ci/lanes.py compare`.
