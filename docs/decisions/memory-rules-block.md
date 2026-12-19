# The working rules live in one managed block of MEMORY.md and one note each in rules/

- Status: accepted
- Date: 2026-12-12
- Applies to: `templates/memory/` (`managed-block.md`, `MEMORY.md`, `rules/`), `installer/memory_rules.py`, `installer/plan.py`, the `memory-rules-block` merge and the `seed-or-managed` kind in `manifests/files.toml`
- Enforced by: `tests/installer/test_memory_rules_merge.py`; `tests/memory/starter/test_starter_content.py` (block size, the same block byte for byte in the starter index, every rule linked); `tests/memory/starter/test_starter_privacy.py`; review

## Decision

Keep the working rules every agent follows in one marked block near the top of `~/ai-memory/MEMORY.md`, between `<!-- BEGIN LINUX TERMINAL AGENTS WORKBENCH: memory rules -->` and `<!-- END LINUX TERMINAL AGENTS WORKBENCH: memory rules -->`, and each rule in full as a note in `~/ai-memory/rules/`. The installer owns the text between the markers and the notes it wrote that are still unchanged. Every other byte of the memory belongs to its owner.

## Why

The index loads into every session of both agents, so rules that matter in every folder must be in it. The installer used to seed the index only when there was none, so a machine installed once never saw a changed rule, and machines drifted apart. The index is also written by its owner, by both agents and by `ai-memory link`, so the installer cannot take over the whole file. Codex reads the index through `~/.codex/AGENTS.md`, as a link or through a reference block, and does not follow Claude's `@` imports.

## Options considered

- **Chosen: a managed block in the index, plus managed rule notes.** The short form reaches both agents in every session and the notes hold the why and how. Updates reach every machine, nothing outside the markers changes, and a note its owner changed stays theirs.
- **Rejected: seed the index and compare.** An existing memory would never receive a changed rule, and a report of the difference fixes nothing.
- **Rejected: `@` imports of a rules file from the index.** Claude follows them, Codex does not, so Codex would never see the rules.
- **Rejected: a generated `MEMORY.md`.** The installer would rewrite a file its owner, both agents and `ai-memory link` write to, and lose their lines.

## Consequences

- The block is at most 4 KiB, because it loads into every session. The full rules are notes it links to.
- A hand edit inside the markers is reported by `--check` and replaced by `--install`, with the edited text in the backup. Damaged or doubled markers, or a symlinked index, stop the installer with a repair message before anything changes.
- Rule notes use the manifest kind `seed-or-managed`: installed when missing, updated while unchanged since the installer wrote them, otherwise kept and listed under `kept`. A note that was there first stays until it is moved away. The installer tells its own writing apart through its journals in `~/.local/state/workbench/backups/`.
- A rollback of an index written to since puts back only the block region, so lines added outside it stay.
- Earlier starters are not migrated. Their index gets the block after its heading, so the general rules may appear twice until the owner trims the old copy.
- A rule changes in the checkout, under `templates/memory/`, never in `~/ai-memory`, and passes the starter's privacy gate before it ships.
- `ai-memory link` writes the same index, so the merge holds its lock: [installer-index-lock-order](installer-index-lock-order.md).

## How to check

`tests/installer/test_memory_rules_merge.py` covers insertion, replacement, every byte outside the markers, damaged markers, hand edits, the region rollback and the rule notes. `tests/memory/starter/` covers the sizes, the block byte for byte in the starter index and the privacy gate. A reviewer checks that a changed rule edits `managed-block.md` and `MEMORY.md` together and updates `tests/memory/starter/public-sources.toml`.

## The v4.0.8 update: the budget is 4.5 KiB

The block grows to 4,424 bytes with the line of the new rule `choosing-between-options`, and its budget from 4 KiB to 4.5 KiB (4,608 bytes, `BLOCK_BUDGET` in `tests/memory/starter/test_starter_content.py`). The 4 KiB mark was a guard against drift, not a measured limit, and this line changes how most answers end; trimming other rules' lines to make room was rejected. The starter index stays inside its own 6 KiB (decision: relay-texts-v4-0-8).
