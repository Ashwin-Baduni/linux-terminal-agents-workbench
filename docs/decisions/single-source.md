# This repository is the single source; machines are installed from it

- Status: accepted
- Date: 2026-12-12
- Applies to: every shipped file (`manifests/files.toml`), the installer, the way changes are made and released
- Enforced by: `./install.sh --check` on the machine (reports any installed file that differs); the commit history; review

## Decision

Code is changed only in this repository and reaches a machine only through `./install.sh --install`. Installed copies are never edited in place. Nothing is copied back into the repository by hand or through hand-written port notes. Any setup guide built from the setup is built from this repository.

## Why

The same code lived in three places: the installed files (edited in place, with dated backup copies and no history), a private setup guide built from them, and this repository. A second agent ported changes into the repository by hand from notes. Every change was made once and carried twice, and the copies drifted: at one count, about a quarter of the shipped files differed between the machine and the repository. One port note was extended while the agent porting from it was still working, so that agent could not tell what was new. Repository-only fixes such as portable paths and neutral wording had to be reapplied after every import.

## Options considered

- **Chosen: the repository is the source, the installer applies it, and the installer's check mode detects drift.** It gives one history, reviewable changes, tests that run against exactly what is installed, and rollback through the installer's journal.
- **Rejected: keep editing the installed files, then import them into the repository.** Each import needed hand fixes and a second agent, and it drifted anyway.
- **Rejected: symlink the installed locations into the checkout.** A half-edited file would run at once in live relays and the Workspace. Atomic installs, the journal and rollback would be lost, and so would the target home the tests rely on.

## Consequences

- The switch has been made once: every installed file that differed was read line by line, no behaviour was found only on the machine, and the machine was then installed from this repository. `./install.sh --check` for those parts then found every file already in place.
- The live-to-repository direction and the port notes are retired: `scripts/import-live.py --write` is no longer part of any flow. `./install.sh --check` is the drift report; `scripts/import-live.py --diff` may still be used to read a drifted file line by line.
- Installing becomes a deliberate step with its own rules: a tested checkout, a read plan, a commit and push of what was installed, and no install of an incompatible relay change while a relay runs (see [process.md](../standards/process.md#installing-onto-a-machine)). Generated files that are not source stay out of the repository and out of the memory folder: the four agents' per-role reference files are written to `~/.local/share/agent-pair/relay-controls/` (`AGENT_PAIR_CONTROLS` overrides it).
- Repository-only fixes are simply the code; nothing is reapplied.
- Changes that used to be quick edits on the machine now pass through tests and a commit. Running only the suites of the parts a change touches keeps that cheap.

## How to check

After an install, `./install.sh --check` reports nothing to do. When it reports a difference, either someone edited an installed file (move the change into the repository) or the install did not finish (roll back).
