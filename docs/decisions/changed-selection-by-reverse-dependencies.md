# `tests/run.py --changed` runs the suites of the changed components and of every component that uses them

- Status: superseded by [changed-two-selections](changed-two-selections.md) (2026-12-14: the reverse-dependency selection is now part of `--changed --wide`)
- Date: 2026-12-13
- Applies to: `tests/run.py` (`--changed [BASE]`, `--dry-run`, `--except`), `tools/ci/changed.py`, `tools/ci/architecture.py`, `manifests/architecture.toml`
- Enforced by: `tests/run.py tooling` (`tests/repo/test_changed.py`); `tests/run.py repo` (`test_architecture.py`, the map is sound); review

## Decision

`tests/run.py --changed [BASE]` lists the files changed since BASE (default `origin/main`, counted from the merge base, with uncommitted changes included). It maps each file to the components that own it through `manifests/architecture.toml`, adds every component that uses one of them over any kind of edge, transitively, and runs those components' suites.

- A file that matches a `[run-everything]` path (the runner, the staging, the manifests) or that no component owns selects every suite.
- A component with no suite of its own (terminal, gnome-look and clipboard today) runs the floor: `installer`, which installs its files, and `repo`, which checks the manifests.
- A base git cannot resolve stops the run with exit 2. It never guesses.
- `--dry-run` prints the chosen suites and why, and runs nothing. `--quick` drops the slow suites. Naming suites as well is refused.
- `--except SUITE|SCRIPT` leaves named suites or scripts out and says so.
- Release mode (`--require-all`) refuses any run that would leave a suite out: `--changed`, `--except`, `--quick` (it drops the slow relay suite), or a named list missing one. It exits 2 and names what would be left out.

## Why

A run of every suite takes a quarter of an hour and more; the relay suite alone took 877.9 s serially. A change to one part needs that part's suites and those of everything built on it, and nothing a reviewer must trust blindly: the selection says why each suite runs.

## Options considered

- **Chosen:** reverse dependencies from the component map, everything for what the map cannot rule out, and a floor for components without suites.
- **Rejected:** guessing "everything" when git cannot list the changes. A typo in the base would cost a quarter of an hour, and a silent fallback hides the mistake.

## Consequences

- The map has to stay true: a new file belongs to a component, or every `--changed` run selects everything until it does.
- `--changed` is for work in progress. A release runs every suite in release mode, and CI runs the quick suites on every push whatever changed ([ci-on-github-actions](ci-on-github-actions.md)).
- The report JSON records the selection under `changed` (the files, the suites, whether everything was chosen, and the notes) and the suites `--except` left out under `left_out`.

## How to check

`tests/run.py tooling`. `tests/run.py --changed --dry-run` shows the choice for the current change.
