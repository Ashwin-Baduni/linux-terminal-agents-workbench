---
name: memory-scopes
description: Where a fact goes (a global note in global/ or a project memory), how a note and its index line are written, what the top level of the memory holds, and why every agent reads a note again right before editing it or relying on it
metadata:
  type: feedback
---

`~/ai-memory/` is the one memory Claude Code and Codex share. Put each fact in its scope, write it as one small note, and read a note again right before you edit it or rely on it.

**Why:** both agents, and several sessions of each, write here at the same time. A note read an hour ago may have changed since. A fact saved in the wrong scope is not found by the agent that needs it, and one long file of mixed facts cannot be updated safely. A top level that holds only the structure shows at a glance where everything is. The index loads into every session in every folder, so each line in it is read thousands of times: a long or shouted line there costs every session and makes agents over-apply the rule behind it.

**How to apply:**
- **The top level** holds the structure only: `MEMORY.md` (the rules block and the index), `repo-visibility.md` (the public-folder list, which the relay and the OpenCode wrapper read there), and the folders `global/`, `projects/`, `rules/` and `relay-controls/`. No note is saved at the top level.
- **Global** (`~/ai-memory/global/<note>.md`): facts that would still matter if the session had started in another folder: the person, their preferences, this machine. "Update your global memory" means here. Index each one in `~/ai-memory/MEMORY.md` as `- [Title](global/file.md) — hook`.
- **Project** (`~/ai-memory/projects/<name>/`): facts about one folder or repository. The folder holds a one-line `.ai-memory` file naming its project memory; look for it in the working folder and the folders above it (`ai-memory where` prints it). Renaming or moving the folder keeps the memory. Index each note in the project's own `MEMORY.md` as `- [Title](file.md) — hook`.
  - A folder with no `.ai-memory` yet: before saving the first fact about it, run `ai-memory link` in its top folder (never in the home folder itself), then save into the folder it prints.
  - Claude: the folder's `.claude/settings.local.json` points `autoMemoryDirectory` at the project memory. If your auto-memory is somewhere else (a session started in a subfolder), use the project memory instead.
  - Codex: in such a folder, read the project's `MEMORY.md` at the start of the session, then the notes the task needs, and save project facts there.
- **A note:** one fact per file, a kebab-case file name, frontmatter with `name`, `description` and `metadata.type` (user, feedback, project or reference). A rule (feedback or project) states the rule, then a **Why:** line and a **How to apply:** list. Link related notes with `[[name]]`, or with a relative link that leads to the file from where the note sits.
- **An index line** is a title and a short hook that says when to open the note. The rule itself, its reason, its dates and its history stay in the note. A rule the installed block already states is not repeated in the index, and a rule stated once is not stated again in a second line.
- **Wording a rule:** write it once, at normal volume, with its reason and what it covers. Put the exception in the same sentence as the rule ("no window nobody asked for; a result the person asked to see is opened"). Capitals, "READ FIRST" and "never, ever" make an agent apply a rule wider than its reason, so the reason does the work instead.
- **Cautions pile up.** A warning written after one mistake stays long after its cause is gone. When you rely on a note that restricts something, check that its reason still holds; fix the wording when it does not, and keep the person's decision and their reason. A caution about an action that is hard to undo stays until the person lifts it.
- Update an existing note rather than adding a second one, and delete a note that turned out wrong. Write absolute dates (`2026-01-31`, not "yesterday"). Never store passwords, tokens or keys.
- Read a note again right before you edit it. Read the note behind an index line before relying on it, and check that a remembered path or command still exists before recommending it.
- Keep private notes out of a repository's own `AGENTS.md` and `CLAUDE.md`: those are committed and may be public.
- `rules/` and `relay-controls/` are installed from the workbench checkout: change them there ([[workbench-development]]). A rule of your own, or one that holds only for this person or machine, is a note in `global/`.
- A note found at the top level: `ai-memory status` warns about it, and `ai-memory tidy` moves every such note into `global/` and fixes the links to and from it (`ai-memory tidy --dry-run` shows the plan first).
- History: `~/ai-memory` is a local git repository with no remote, and a timer commits it every 15 minutes. To bring back a lost note: `git -C ~/ai-memory log --stat -- <file>`, then `git -C ~/ai-memory checkout <commit> -- <file>`.
