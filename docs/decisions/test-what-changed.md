# Test only what changed; review the plan once

- Status: accepted
- Date: 2026-12-13
- Applies to: every change and release of this repository, and every agent working on it
- Enforced by: review; `tests/run.py --changed` makes the selection

## Decision

Before a change is pushed, run only the suites it reaches: `tests/run.py --changed`. A change to the runner or the manifests reaches every suite, and then every suite runs once. A second agent reviews the plan once, before building, and its changes are adopted. The finished code is not sent back for review round after review round, and a small fix reruns only the suites that fix reaches.

## Why

The owner set this rule. Releases v3.0.1 to v3.0.6 took about twelve hours: each code review found more edge cases, and each finding meant a fix, a 25-minute run of every suite and another review. The suites were green each time; the loop, not the tests, cost the time.

## Options considered

- **Chosen:** plan review once; build; the changed suites; push. Mistakes found later become follow-ups in the next release.
- **Rejected:** a full release-mode run of every suite before every push, and a code review until the reviewer says "ship". This is the loop that took twelve hours.

## Consequences

- `AGENTS.md` and `docs/standards/testing.md` name `tests/run.py --changed --report <file>` as the release run. `--require-all` stays available for a deliberate full check.
- The release record states which suites ran and why, from the `--changed` report.
- A code review by a second agent happens only when the owner asks for one, and then once.

## How to check

The release record names the suites `--changed` chose. In review, look for repeated review rounds or full runs repeated after small fixes.

## Update, release v3.0.7: the owner's full rule

The owner's whole process, for every change:
1. Research the root cause.
2. Plan with a second agent, and debate the plan.
3. One plan review.
4. Build everything, start to finish, with no tests between the builds.
5. Test only what changed: `tests/run.py --changed`.
6. Fix what broke, and rerun only those suites.
7. Push.

This is a hobby project: a small fix takes 5 to 10 minutes. There are no review rounds on code.

## Update (2026-12-20): which changes reach every suite

"The runner or the manifests" means the paths listed under `[run-everything]` in `manifests/architecture.toml`. `manifests/standards-allowlist.toml` is a manifest but not among them: it runs its readers (decision: a-small-release-tests-little). A planned chain of releases runs the wide selection once, at its end, against the commit before the chain.
