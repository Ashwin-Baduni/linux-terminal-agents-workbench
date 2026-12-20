# A small release tests little, and a planned chain of releases is tested once

- Status: accepted
- Date: 2026-12-20
- Applies to: `tools/ci/changed.py` (`narrow`, `wide`, `direct_problems`, `explain`, `label_proof`, `proofs`), `tools/ci/architecture.py`, `manifests/architecture.toml` (`[selection.readers]`, `[selection.direct]`, `[selection.label]`), `tests/run.py` (`--changed` and its report), `docs/standards/process.md`, `docs/standards/testing.md`
- Enforced by: `tests/repo/test_changed.py` (`ASmallReleaseTestsLittle`, `TheReadersCatchTheirInput`, `TheLabelProof`, `Runner.test_the_report_says_why_each_suite_ran`); review of the direct list
- Amends: [changed-two-selections](changed-two-selections.md), for the paths on the direct list only

## Decision

1. **The missing readers are mapped.** `.agent_log.md` and `release.py` are read by `tests/installer/test_relay_pins.py`. `docs/media/workspace.svg` is read by `tests/workspace/test_menu.py`. `manifests/standards-allowlist.toml` is read by `test_palette.py` and `test_listbox.py`. `docs/views/deck_v4.py` is read by `tests/relay/legacy_golden/test_texts_doc.py`. Both selections run them.
2. **A file on the direct list (`[selection.direct]`) is never walked through the components that use it.** In both selections it runs `repo` and `standards`, the suites that declare it an input, its own suite if it is a registered script, its direct readers, and the suites its entry names. The list holds exact paths of records, documents, drawings, the deck's own files, the colour allowlist, the dialog stylesheet and three standalone test scripts. Its one glob is `docs/decisions/*.md`.
3. **The release label goes on the direct list only when its diff proves it.** The proof is taken against the same base as the path list, on the file as tested. Both versions must be regular files with the same mode, each with one canonical `LABEL = 'vX.Y.Z'` line and no other assignment to `LABEL`, and byte-identical once the old literal is replaced by the new one. The proved label runs its readers (`installer`, and `views` through the deck's inventory), not the relay's broad input globs. With no proof, `release.py` takes the ordinary selection. The proof goes into the report with the tested file's hash, so the commit can be checked against it.
4. **What does not change:** run-everything paths and files no component owns are checked first and still choose every suite. Every other path takes the narrow and wide selections exactly as before. For a mixed change the result is the union in suite order, with every reason kept. A listed path never removes an ordinary path's neighbours. An entry naming an unregistered suite, or one that would run nothing, takes the ordinary selection.
5. **The report says why.** Per suite, it gives the paths that put it there and the rule (normal, always, direct, proved label, forced), the base, the forcing paths, the component of each path, and the label proof.
6. **A planned chain of releases is tested once.** Run each change's failing example at its step. Then run wide once, against the commit before the batch, on the final candidate. Record the earlier commits as tested together only. An install or a push in between ends the batch, and that release needs its own gate. A check a batch needs stays due even when an edit was later reverted, because the selection compares end points only.

## Why

Five releases in one night each ran a full pass. The four first wide runs of v4.1.3 to v4.1.6 took about 136 minutes of suite time. The label alone was not the cause: one stylesheet edit selected 72 of 80 scripts through the walk, and a record edit reached tooling, views and qualification through the component that owns the documents. The map also had holes: the test that checks the label against the log was left out in two releases.

On the current table, v4.1.4's files now choose 10 suites in the wide selection (32 scripts) instead of 22 (85 scripts). The drawing generator `docs/media/make_demos.py` keeps its ordinary reach, which adds tooling and qualification, because no test regenerates the drawings and catches drift. v4.1.5 and v4.1.6 changed the runner or the map, so they still choose every suite.

## Options considered

- **Chosen:** fill the reader holes first, then narrow by an exact, reviewed list. The label is narrowed only on a proved diff, and a chain is gated once.
- **Rejected:** narrowing by globs (`docs/**`, `tests/**`, every allowlist or theme): a shared generator or helper under them would lose its consumers. `docs/views/deck_v4.py` feeds the relay text generator, and `tests/relay/fake_screen.py` is shared by nine suites. Both stay ordinary.
- **Rejected:** treating any change to `release.py` as a label bump, since a path alone cannot prove what changed.

## Consequences

A new file on the direct list needs a reviewed reason and a test case in `ASmallReleaseTestsLittle`. A shared helper or generator stays off it. `test_changed.py` fails on an entry that names a missing file or an unregistered suite, uses another glob, or is a run-everything path. The standards say how a batch is tested.

## How to check

`tests/repo/test_changed.py`. `tests/run.py --changed --dry-run` shows the choice and its reasons, and `--report` records them.
