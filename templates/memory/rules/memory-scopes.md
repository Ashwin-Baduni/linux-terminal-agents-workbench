---
name: memory-scopes
description: Where a fact goes (a global note or a project memory), how a note is written, and why every agent reads a note again right before editing it or relying on it
metadata:
  type: feedback
---

`~/ai-memory/` is the one memory Claude Code and Codex share. Put each fact in its scope, write it as one small note, and read a note again right before you edit it or rely on it.

**Why:** both agents, and several sessions of each, write here at the same time. A note read an hour ago may have changed since. A fact saved in the wrong scope is not found by the agent that needs it, and one long file of mixed facts cannot be updated safely.

**How to apply:**
- **Global** (the top level of `~/ai-memory/`): facts that would still matter if the session had started in another folder: the person, their preferences, this machine. "Update your global memory" means here.
- **Project** (`~/ai-memory/projects/<name>/`): facts about one folder or repository. The folder holds a one-line `.ai-memory` file naming its project memory; look for it in the working folder and the folders above it (`ai-memory where` prints it). Renaming or moving the folder keeps the memory.
  - A folder with no `.ai-memory` yet: before saving the first fact about it, run `ai-memory link` in its top folder (never in the home folder itself), then save into the folder it prints.
  - Claude: the folder's `.claude/settings.local.json` points `autoMemoryDirectory` at the project memory. If your auto-memory is somewhere else (a session started in a subfolder), use the project memory instead.
  - Codex: in such a folder, read the project's `MEMORY.md` at the start of the session, then the notes the task needs, and save project facts there.
- **A note:** one fact per file, a kebab-case file name, frontmatter with `name`, `description` and `metadata.type` (user, feedback, project or reference). A rule (feedback or project) states the rule, then a **Why:** line and a **How to apply:** list. Link related notes with `[[name]]`.
- **The index:** one line per note in that scope's `MEMORY.md`: `- [Title](file.md) — what it is about`.
- Update an existing note rather than adding a second one, and delete a note that turned out wrong. Write absolute dates (`2026-01-31`, not "yesterday"). Never store passwords, tokens or keys.
- Read a note again right before you edit it. Read the note behind an index line before relying on it, and check that a remembered path or command still exists before recommending it.
- Keep private notes out of a repository's own `AGENTS.md` and `CLAUDE.md`: those are committed and may be public.
- `rules/` and `relay-controls/` are installed from the workbench checkout: change them there ([[workbench-development]]). A rule of your own, or one that holds only for this person or machine, is a top-level note.
- History: `~/ai-memory` is a local git repository with no remote, and a timer commits it every 15 minutes. To bring back a lost note: `git -C ~/ai-memory log --stat -- <file>`, then `git -C ~/ai-memory checkout <commit> -- <file>`.
