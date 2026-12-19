# What `~/ai-memory` gets

This folder mirrors the shared memory a fresh install creates for Claude Code and Codex, one to one:

```text
~/ai-memory/
  MEMORY.md            the working rules block, then the index of global notes and of projects   from MEMORY.md here
  global/              every note not tied to a project, one file each                           created empty
  projects/            one folder per project, added by ai-memory link                           created empty
  rules/               each working rule in full, one note each                                  from rules/ here
  relay-controls/      what each relay role may type and what it gets                            from relay-controls/ here
  repo-visibility.md   the list of public folders; it starts empty                               from repo-visibility.md here
```

The top level holds this structure and nothing else: `ai-memory status` warns about a note found there, and `ai-memory tidy` moves it into `global/`. None of these files holds anyone's notes.

## Where each part comes from

| Here | Installed as |
|---|---|
| `MEMORY.md` | `~/ai-memory/MEMORY.md` on a machine that has none: a title, the managed block between its two markers, an empty `## Index` and an empty `## Projects` list. |
| `managed-block.md` | The text between the markers `<!-- BEGIN LINUX TERMINAL AGENTS WORKBENCH: memory rules -->` and `<!-- END LINUX TERMINAL AGENTS WORKBENCH: memory rules -->`, at most 4.5 KiB (4,608 bytes), without the markers. On a machine that already has a `MEMORY.md`, the installer replaces only the text between the markers (or adds the block near the top) and keeps every other byte. `MEMORY.md` holds the same text, byte for byte, between its marker lines. |
| `global/`, `projects/` | Two empty folders. Their README files are here only to show the folders; they are never installed. |
| `rules/` | `~/ai-memory/rules/`: a README and one note per working rule. The block lists each rule in one line and links its note. A rule note changed on the machine is kept and reported, not overwritten. |
| `relay-controls/` | `~/ai-memory/relay-controls/`, with the agents component: `v4/pair/` and `v4/four/` for relay protocol version 4, which a new relay runs, `v3/` for the four-agent relay, version 3, and `legacy/pair/` for the two-agent relay's brief under the older rules. `scripts/build-relay-controls.py` renders these files from the relay's own code; never edit them by hand. |
| `repo-visibility.md` | `~/ai-memory/repo-visibility.md`, only when it does not exist yet: the list of public folders, which starts empty. It stays at the top level because `agent-pair is-public` and the `opencode` wrapper read it there. |
| `CLAUDE.md` | Not in the memory: the block the installer adds to `~/.claude/CLAUDE.md` when that file does not already import `~/ai-memory/MEMORY.md`. Anything else in the file stays. |
| `AGENTS-reference.md` | Not in the memory: the reference block for Codex's `~/.codex/AGENTS.md` when that file exists and is not already a link to the memory. |
| `README.md` | This file; not installed. |

A project's memory is created later by `ai-memory link` in that project's folder. It starts as an empty `MEMORY.md` index in `~/ai-memory/projects/<name>/`.

Runtime data stays out of this repository: the notes themselves, `~/ai-memory/.git`, the `.ai-memory` markers and `.claude/settings.local.json` files in project folders, and the index lock in `~/.local/state/ai-memory/`.

## Changing a rule

1. Edit the note in `rules/`, and its line in `managed-block.md` and in `MEMORY.md` when the short form changes (the two must stay identical between the markers).
2. Keep it generic: no names of people, companies, projects or machines, no home paths, no dates of incidents, no folder lists. A rule that holds only for one person or machine belongs in that person's own memory, not here.
3. Run `tests/run.py memory`. Every file here is on the public source list `tests/memory/starter/public-sources.toml` with the digest of its reviewed text; a changed or new file fails until its entry is updated, so the change shows in review.

The relay's role files change with the relay's code: change the code, run `scripts/build-relay-controls.py`, and check in what it writes into `relay-controls/`. `tests/agents/test_controls_projection.py` fails while they differ.

## The private-pattern check at release

The test suites run in an isolated environment and never read your private patterns (names of people, companies and projects, kept in a file outside the repository). A release therefore runs the starter check with that file explicitly, next to the repository-wide scan, and records the result:

```bash
python3 tests/memory/starter/starter_checks.py --patterns <private patterns file outside the repository>
scripts/check-public.py --history --patterns <the same file>
```

Both exit 1 on any finding. A pass of `tests/run.py` alone says nothing about those patterns.
