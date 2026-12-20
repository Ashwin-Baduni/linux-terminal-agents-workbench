# `--changed` is narrow for the working loop; `--changed --wide`, which contains it, runs once before a release

- Status: accepted
- Date: 2026-12-14
- Applies to: `tools/ci/changed.py` (`narrow`, `wide`, `reverse`, `readers`), `tools/ci/architecture.py`, `manifests/architecture.toml` (`[selection]`), `tests/run.py` (`--changed`, `--wide`, `--dry-run`)
- Enforced by: `tests/repo/test_changed.py` (`TwoSelections`, `MadeUpMap`, `TheRealMap`); review of the inputs table
- Supersedes: [changed-selection-by-reverse-dependencies](changed-selection-by-reverse-dependencies.md)

## Decision

`tests/run.py --changed` runs a suite when a changed file matches its declared inputs (`[selection.inputs]`), is read directly by one of its tests (`[selection.readers]`, plus the views deck's own inventory read from `docs/views/build.py`), or is one of its own scripts; `repo` and `standards` always run and count as no match. A file that matches nothing selects the wide set for it, and the report names it. `tests/run.py --changed --wide` is the union of the reverse-dependency selection, the contract and agreement tests of the changed components, the direct readers and the narrow selection. The wide one runs once before a release. A test keeps the table honest: every suite has inputs, every glob matches a file, every tracked file is matched by some suite's inputs or a run-everything path, and narrow is a subset of wide.

## Why

The reverse-dependency selection chose 18 to 21 of 22 suites (about 16 minutes) for a one-file change to any core part, and five suites for a README edit. It also missed tests that read the changed file directly: a change to `docs/relay-texts.md` did not run `test_texts_doc.py`, nor did the Ghostty theme run `test_palette.py`, although the map named it as the agreement test.

## Options considered

- **Chosen:** two selections, complete first (wide), then narrow for the working loop.
- **Rejected:** narrowing the release run too, before the inputs table has proven itself.

## Consequences

A new suite needs an inputs row, and a new file must be matched by one. A miss in the narrow inputs costs time in the wide run, never a release.

## How to check

`tests/run.py tooling`; `tests/run.py --changed --dry-run` names both.

## Update (2026-12-20): the direct list

[a-small-release-tests-little](a-small-release-tests-little.md) amends this record. A file on the reviewed direct list (`[selection.direct]`), and the release label when its diff proves that only the label changed, is no longer walked through the components that use it, in either selection. It runs what reads it and the suites its entry names. Every other path, every run-everything path and every file no component owns is selected as above. The rejected option, "narrowing the release run too, before the inputs table has proven itself", stays rejected for everything off the list.
