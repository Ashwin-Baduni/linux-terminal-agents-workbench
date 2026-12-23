# A longer test list is not a new runner

- Status: accepted
- Date: 2026-12-23
- Applies to: `tools/ci/changed.py` (`list_proof`, `proofs`, `narrow`, `explain`), `tools/ci/architecture.py` (`parse`), `tests/run.py` (`--changed`)
- Enforced by: `tests/repo/test_changed.py` (`TheListProof`)
- Amends: [changed-two-selections](changed-two-selections.md), for the narrow selection only

## Decision

1. **The runner is proved, not trusted.** `tests/run.py` differs from the base only in its table `SUITES`, and there only by new script names in suites it already had: one plain assignment in the same place, a literal table of lists, no script twice, the old entries in their old order, and the same first two lines.
2. **So is the map.** `manifests/architecture.toml` differs only by new entries in a component's `tests`, in `[selection.inputs]` and in `[selection.readers]`. A new direct entry, owner path, use or suite that always runs is a change of policy and proves nothing.
3. **What a proved file runs:** `repo`, `standards`, `tooling` and the suites whose lists grew, instead of every suite.
4. **A new entry never takes a suite away.** When the map is proved, every other changed file takes the union of its choice under the base's map and under the new one.
5. **Only while working.** The wide selection does not use the proof: what a release runs is unchanged. Any other forced path still runs everything, and a missing base, a changed mode, a link or a file that cannot be read proves nothing.
6. **The report keeps the proof:** what grew, the base, its blob and the tested file's hash.

## Why

Adding one test script to a list ran every suite, also while working: nine and a half minutes for the change of v4.3.3, where the files beside the two lists needed two thirds of it. Of the releases since 2026-12-12 that touched either file, the real function lets off the seven that only grew the lists, and v4.3.3, and none of the eighteen others.

## Options considered

- **Chosen:** a proof against the base, like the release label's, in the narrow selection.
- **Rejected:** taking the two files off the run-everything list. A changed line in either can alter any suite.
- **Rejected:** letting new direct entries or new splits through. An empty direct entry takes suites away from the file it names, and a split changes how a script's tests share their setup.

## Consequences

- A release that only registers a test still runs every suite once, at its gate.
- A new input can leave a file that matched nothing before with a narrower choice; the union with the old map covers the change that adds it, not the ones after.
