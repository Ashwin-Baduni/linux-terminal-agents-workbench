# CI runs on GitHub Actions: the repository checks and the quick suites, public, with no secret

- Status: superseded by [checks-run-locally](checks-run-locally.md) (2026-12-14: nothing runs on GitHub; the workflow and its test are removed)
- Date: 2026-12-13
- Applies to: `.github/workflows/ci.yml`, `tools/ci/public_check.py`, `tools/ci/checks.py`
- Enforced by: `tests/run.py tooling` (`tests/repo/test_ci_workflow.py`, with actionlint where it is installed); review

## Decision

One workflow runs on every push and pull request, with a read-only token and no secret. Its one job runs in an `ubuntu:26.04` container, the release the project supports, and runs the checks and suites as an unprivileged user whose shell is bash; only the setup runs as root. Its steps are the repository's own commands:

- `tools/ci/checks.py`: the component map, the manifests and the boundaries between components;
- `scripts/check-colours.py` and `scripts/check-clock.py`;
- `tools/ci/public_check.py --history`: `scripts/check-public.py` with the generic patterns only, never a private patterns file. It leaves out exactly one known finding, the author address of the old merge commit `3b113f3baa`, matched by commit id and kind, and counts it. On a hosted runner it also leaves out the patterns of the machine's own account, a common word the repository's text uses;
- `tests/run.py --quick --except views workspace/check_workspace.py`.

The only action is `actions/checkout`, pinned to a full commit id.

## Why

The owner approved CI for this public repository. Every push is then checked on a machine that holds none of the owner's setup, so a test that passes only because of it shows.

## Options considered

- **Chosen:** the supported Ubuntu release in a container, the repository's own commands, no secret.
- **Rejected:** an `ubuntu-24.04` virtual machine. It is not the release the project supports, and its tools are other versions.
- **Rejected:** third-party actions. Code the repository did not review would run with its token.
- **Rejected:** `--changed` in CI. CI runs the quick suites on every push, so a wrong component map cannot hide a failure.

## Consequences

- CI does not run the relay suite (the release run does, `--shards 4`), the views deck and the bubblewrap tests (a container refuses the user namespaces they need, so `bwrap` is moved aside), the Yazi check (Yazi is a snap, not in apt), or anything that needs a signed-in agent or a real desktop.
- Until its first real run on GitHub the workflow is checked by simulation: its steps tried in an `ubuntu:26.04` container, and `test_ci_workflow.py` parsing it.
- The `3b113f3baa` exception stays, because published history stays as it is. The same fault in any other commit still fails.
- A release still runs `scripts/check-public.py --history --patterns <private file>` on the owner's machine.

## How to check

`tests/run.py tooling`. Read the workflow's run on GitHub once it exists.
