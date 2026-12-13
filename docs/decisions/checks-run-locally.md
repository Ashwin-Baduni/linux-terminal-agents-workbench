# Checks and suites run on the developer's machine before a release; nothing runs on GitHub

- Status: accepted
- Date: 2026-12-14
- Applies to: `tools/ci/checks.py` (architecture, manifest, boundaries, lint), `tools/ci/public_check.py`, `scripts/check-colours.py`, `scripts/check-clock.py`, `tests/run.py`; the repository's GitHub settings
- Enforced by: `tests/repo/test_publication.py` (`KnownFindings`); `git ls-files .github` prints nothing; review
- Supersedes: [ci-on-github-actions](ci-on-github-actions.md)

## Decision

Nothing runs on GitHub: no workflow, no hosted runner; Actions stays switched off in the repository's settings. Before a release the developer runs, once, `tests/run.py --changed --wide --report <file>`, `tools/ci/checks.py`, the colour and clock checks and the publication scan with the private patterns. The lint check runs the pinned ruff through `uvx` (or a `ruff` of that version) and fails, saying lint did not run, where neither is there.

## Why

The owner decided on 2026-12-14 that nothing runs on GitHub. The workflow's runs had all failed, and a release had never had one clean pass of everything its change reached; the linter was pinned but nothing ran it.

## Options considered

- **Chosen:** local checks, one entry point, lint that cannot be skipped silently.
- **Rejected:** keeping the workflow and making it green. Against the owner's decision.

## Consequences

The workflow, its test and the hosted-runner exemption in `tools/ci/public_check.py` are gone; the known finding of the old merge commit stays, tested in `test_publication.py`.

## How to check

`tools/ci/checks.py` prints four checks; `git ls-files .github` prints nothing.
