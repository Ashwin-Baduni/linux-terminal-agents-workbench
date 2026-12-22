# The relay suite may run in shards, each with its own home and tmux server, with the results of a serial run

- Status: accepted
- Date: 2026-12-13
- Applies to: `tests/run.py` (`--shards N`, `SHARDABLE`), `tools/ci/shard.py`
- Enforced by: `tests/run.py tooling` (`tests/repo/test_shard.py`); the runner's check that the shards found exactly the script's tests

## Decision

`tests/run.py --shards N` splits each script in `SHARDABLE` (`agents/test_offline.py`, `agents/test_four_fake.py`, `agents/v3/test_four3_fake.py`) over N processes. Each shard gets a staged home, a tmux folder and a socket of its own. The tests are dealt out in order, neighbours to different shards, and the shards' counts are added into one result, which must equal a serial run's. Release runs use `--shards 4`.

## Why

The relay suite took 877.9 s serially and 257.9 s in 4 shards (the longest shard), with 169 of 169 tests and the same test names as the serial run. That was measured on one machine, with another full test run going beside it.

## Options considered

- **Chosen:** a fixed deal over N processes, each isolated like a suite of its own.
- **Rejected:** a work queue, or a file of test durations to balance the shards. About 15% faster, for more moving parts to keep right.

## Consequences

- A script joins `SHARDABLE` only once its tests give the same results split as whole, and its main runs only the test names it is given.
- When the shards find a different number of tests than the script has (a shard that died, a test run twice), the suite fails and says so.
- Each shard is checked for leftovers like a suite, and stopping the runner ends every shard ([runner-ends-what-it-starts](runner-ends-what-it-starts.md)).
- The report JSON gives each script's `shards`; a release run in shards writes the same report as a serial one.
- Update 2026-12-22: the release gate also runs whole scripts side by side in lanes, and `--changed --wide` uses 4 shards by default ([release-gate-in-lanes](release-gate-in-lanes.md)). A shard must now begin exactly the tests it was given, counted with multiplicity, and a shard interrupted by a signal keeps its group until the cleanup has ended it.
- Update 2026-12-23: `SPLITS` replaces `SHARDABLE`, a shard is a unit of the pool, and every run of several scripts uses the pool ([a-pool-of-test-runners](a-pool-of-test-runners.md)).

## How to check

`tests/run.py tooling`: a made-up script with every outcome, run serially and in 3 shards, gives equal results, and every shard has a home, a socket and a tmux folder of its own.
