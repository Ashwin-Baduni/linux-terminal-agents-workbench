# The relay's and the Workspace's packages are installed as whole generations, switched in through one link

- Status: accepted; amended by relays-keep-their-release (every published generation is kept, and a library-only install goes ahead past relays pinned to their generation)
- Date: 2026-12-12
- Applies to: `installer/generation.py`, `installer/plan.py`, `installer/engine.py`, `installer/stage.py`; the `library = true` entries in `manifests/files.toml`; the bootstrap at the top of `agent-pair` and `workspace.py`; `restart-on` and `relay-guard` in `manifests/components.toml` (`installer/relays.py`)
- Enforced by: `tests/installer/test_generations.py`; `tests/workspace/package_api/test_api.py` (`EntryBootstrap`); review

## Decision

Install every Python package the entry files import into one generation folder, `~/.local/share/workbench/lib/gen-<id>/`, named by a hash of its files, and switch `lib/current` to it by renaming a new link over the old one, only after every file is checked and every module compiles. Write libraries and the switch before the entry files. Entry files resolve `lib/current` once per process. Keep the generation in use before; remove older ones after the next switch. Restart a service only when a file its program reads changed (`restart-on`), and refuse an installation or rollback that changes a file a running relay reads (`relay-guard`) unless `--force-while-relay-runs` is given.

## Why

Splitting `agent-pair` (7,236 lines) and `workspace.py` (2,536) into packages turned one file each into dozens. Hooks start `agent-pair` fresh on every agent event while a relay runs for hours, so an installation that replaced the package files one by one could let a hook import half old and half new modules, and a killed installation could leave a mix for good. The monitor's restart was hard-coded to two files and would have missed a change in its package. An installation over a running relay can change its rules under it (relay failure R3), and nothing in the installer looked for one: the owner had to declare a quiet window by hand.

## Options considered

- **Chosen: content-named generations and one link, switched after a check.** Each process sees one whole set from its first import to its last; a crash at any point leaves `current` on a complete generation; a reinstall without changes makes none; a rollback switches back in one step.
- **Rejected: replacing the package files in place, each atomically.** Every file is whole, but a process can still import a mix of two versions.
- **Rejected: one zip archive imported with zipimport.** Atomic as a file, but no bytecode cache, worse tracebacks, and a running process can still read the new archive for a late import.
- **Rejected: putting the packages inside each entry file again.** Undoes the split the owner asked for, so a small change no longer means testing a small part.
- **Rejected: a relay guard by the age of `status.json`.** An idle relay may not save it for hours, and one that just died may have saved it a moment ago; a running relay process is the sign.

## Consequences

- A library entry names its file by `lib/<package>/...`; the installer refuses one outside a package folder. Its live path, for `--check` and drift, is its file in `lib/current`.
- Staging lays libraries out the same way, so tests import packages through `lib/current`, as the entry files do.
- Two generations are kept on disk. A rollback to a generation already removed refuses.
- An installation over a running relay needs the relay ended first, or `--force-while-relay-runs`. Installing the memory, notes or documents alone is never stopped.

## How to check

`tests/run.py installer` runs `tests/installer/test_generations.py`: a fresh install, an upgrade, a reinstall without changes, carry-over of untouched packages, pruning, a kill before and after the switch, a killed rollback, a rollback to the previous generation and to a pruned one, a damaged generation, a module that does not compile, an old hook process resolving one generation, one restart for a monitor library change and none for an unrelated file, staging, the relay guard (install, rollback, force, a stopped relay, a notes-only install, `--check`). `tests/run.py workspace` checks the entry file finds the package with and without `lib/current`.
