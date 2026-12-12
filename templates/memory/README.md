# Memory templates

These files start a new shared memory in `~/ai-memory`: its rules, the working rules every agent follows, and empty indexes. They never hold anyone's notes.

| File | Becomes |
|---|---|
| `MEMORY.md` | `~/ai-memory/MEMORY.md` on a machine that has none: a title, the managed block between its two markers, an empty `## Index` and an empty `## Projects` list. |
| `managed-block.md` | The text between the markers `<!-- BEGIN LINUX TERMINAL AGENTS WORKBENCH: memory rules -->` and `<!-- END LINUX TERMINAL AGENTS WORKBENCH: memory rules -->`, at most 4 KiB, without the markers. On a machine that already has a `MEMORY.md`, the installer replaces only the text between the markers (or adds the block near the top) and keeps every other byte. `MEMORY.md` holds the same text, byte for byte, between its marker lines. |
| `rules/` | `~/ai-memory/rules/`: a README and one note per working rule. The block lists each rule in one line and links its note. |
| `repo-visibility.md` | `~/ai-memory/repo-visibility.md`, only when it does not exist yet: the list of public folders, which starts empty. |
| `CLAUDE.md` | The block the installer adds to `~/.claude/CLAUDE.md` when that file does not already import `~/ai-memory/MEMORY.md`. Anything else in the file stays. |
| `AGENTS-reference.md` | The reference block for Codex's `~/.codex/AGENTS.md` when that file exists and is not already a link to the memory. |

The memory's `relay-controls/` folder is filled from `payload/agents/relay-controls/`, which `scripts/build-relay-controls.py` renders from the relay's own code.

A project's memory is created later by `ai-memory link` in that project's folder. It starts as an empty `MEMORY.md` index in `~/ai-memory/projects/<name>/`.

Runtime data stays out of this repository: the notes themselves, `~/ai-memory/.git`, the `.ai-memory` markers and `.claude/settings.local.json` files in project folders, and the index lock in `~/.local/state/ai-memory/`.

## Changing a rule

1. Edit the note in `rules/`, and its line in `managed-block.md` and in `MEMORY.md` when the short form changes (the two must stay identical between the markers).
2. Keep it generic: no names of people, companies, projects or machines, no home paths, no dates of incidents, no folder lists. A rule that holds only for one person or machine belongs in that person's own memory, not here.
3. Run `tests/run.py memory`. Every file here is on the public source list `tests/memory/starter/public-sources.toml` with the digest of its reviewed text; a changed or new file fails until its entry is updated, so the change shows in review.

## The private-pattern check at release

The test suites run in an isolated environment and never read your private patterns (names of people, companies and projects, kept in a file outside the repository). A release therefore runs the starter check with that file explicitly, next to the repository-wide scan, and records the result:

```bash
python3 tests/memory/starter/starter_checks.py --patterns <private patterns file outside the repository>
scripts/check-public.py --history --patterns <the same file>
```

Both exit 1 on any finding. A pass of `tests/run.py` alone says nothing about those patterns.
