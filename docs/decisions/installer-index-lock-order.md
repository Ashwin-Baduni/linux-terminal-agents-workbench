# The installer shares the memory index lock, takes it before its own, and installs packages before files

- Status: accepted
- Date: 2026-12-12
- Applies to: `installer/engine.py` (installation and rollback), `installer/memory_rules.py` (`index_lock`), the index lock in `payload/memory/bin/ai-memory`
- Enforced by: the `Locking` and `Interrupted` tests in `tests/installer/test_memory_rules_merge.py`; review

## Decision

An installation or rollback that changes anything under `~/ai-memory` takes the flock `ai-memory link` takes on `~/.local/state/ai-memory/index.lock`, then the installer's own lock, and holds both from reading `MEMORY.md` until its replacement is in place. Packages and agent CLIs install before that, under the installer's lock alone. The installer waits for the index lock up to `WORKBENCH_INDEX_LOCK_WAIT` seconds (60), then stops without changing a file.

## Why

With the rules block, the installer writes `MEMORY.md`, which `ai-memory link` also rewrites to add a project line. A link between the installer's read and its replacement would make the installer stop and undo itself at its check before replacing, or, without that check, lose the link's line. `ai-memory link` already locked the index against other `ai-memory` runs, so the installer joins that lock. Package downloads and vendor installers can take minutes, agents run `ai-memory link` while they work, and a link waits for the lock with no limit.

## Options considered

- **Chosen: the helper's own lock, taken first and only around the file phase.** Links and installations take turns, a link waits seconds rather than minutes, and installation and rollback take the locks in the same order.
- **Rejected: no shared lock, relying on the check before replacing.** No text would be lost, but every overlap with a link would fail the installation and undo it.
- **Rejected: a new lock of the installer's own.** `ai-memory link` would not know it.
- **Rejected: holding the index lock for the whole run, packages included.** A link started by an agent would hang for as long as a package or vendor installer runs.
- **Rejected: a different order in installation and rollback.** With one order everywhere, two runs can never each hold one lock while waiting for the other.

## Consequences

- An installation plans its files once before installing packages, so a broken file stops it early, and again under both locks, so it applies what it read while holding them. If the memory first looked unchanged and then needs a change, it plans once more with the index lock.
- A rollback reads which backup to undo before taking the locks, then reads it again under them and refuses when "last" now means a different backup.
- After the wait the installer stops with no file changed; packages and agent CLIs installed before that stay. `--check` takes no lock and writes nothing.
- A program that writes the index without the lock still cannot have its text lost: the check right before replacing stops and undoes the installation (installer failure I20).
- The lock file stays after use: removing a file others may be waiting on would let two of them in at once.

## How to check

`tests/installer/test_memory_rules_merge.py`: `test_ai_memory_link_waits_while_the_block_is_merged`, `test_the_merge_waits_while_ai_memory_holds_the_index`, `test_a_busy_index_stops_the_install_after_the_wait`, `test_install_and_rollback_take_the_index_lock_before_their_own` (packages without the index lock, then file phase and rollback with it), `test_rollback_waits_while_ai_memory_holds_the_index`, `test_no_lock_when_the_memory_is_not_changed` and `test_an_index_changed_right_before_its_replacement_stops_the_install`.
