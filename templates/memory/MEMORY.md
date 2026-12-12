# Global memory (shared by Claude Code and Codex)

<!-- BEGIN LINUX TERMINAL AGENTS WORKBENCH: memory rules -->
`~/ai-memory/` is the memory Claude Code and Codex share. This file loads into every session: Claude imports it from `~/.claude/CLAUDE.md`, and Codex reads it through `~/.codex/AGENTS.md`. The workbench installs this block: change it in the workbench checkout, never here. Your own rules, notes and index go outside it, and where they disagree with a rule here, yours win on this machine.

**Memory** ([rule](rules/memory-scopes.md)):
- Global facts (the person, their preferences, this machine) are top-level notes here. Facts about one folder go in its project memory, `projects/<name>/`, which `ai-memory where` finds. A folder with none gets `ai-memory link`, run in its top folder (never in `~`), before its first fact.
- One fact per note, with frontmatter `name`, `description` and `metadata.type`, and one index line each: `- [Title](file.md) — hook`. Update rather than duplicate, write absolute dates, never store secrets.
- Both agents write here: read a note again right before editing it, and read the note before relying on its index line. `~/ai-memory` is a local git repository committed every 15 minutes, so a lost note can be restored.

**Working rules** (each in full in `rules/`, listed in [rules/README.md](rules/README.md)):
- One shell action per command; a delete is its own command with a literal path you just listed. [rule](rules/one-command-at-a-time.md)
- Heavy jobs start through `agent-budget run`, never around a refusal; where it is not installed, check what is free and ask before a big job. Long jobs get check-ins and a failure path that wakes you, never a timer that kills them. [rule](rules/heavy-and-long-jobs.md)
- Bigger than a quick fix: plan first, with steps, the expected result of each, what can go wrong and how it shows, the fallback, the cheapest test first and stop rules. A planning agent stops at the plan. [rule](rules/plan-before-bigger-work.md)
- Keep earlier work: a new direction is a new file. Never overwrite a plan, record or result, nor edit a file another agent works from. [rule](rules/keep-earlier-work.md)
- Agents stay visible and talkable. In a relay never start another agent, a terminal or a hidden helper: the relay only copies messages between visible agents. [rule](rules/visible-agents.md)
- Every folder is private unless [repo-visibility.md](repo-visibility.md) lists it; add a folder there only after an explicit yes, never one that is private or undecided. Private work never goes to free or third-party model gateways or public places. [rule](rules/private-by-default.md)
- Run `date` before writing a time; show times on the 24-hour clock (17:35). [rule](rules/times-from-the-clock.md)
- Results: plain words first, every number with what it counts, the question each test answers. A file for the person: its full absolute path on its own line. [rule](rules/showing-results.md)
- A project's files stay inside its folder; big scratch goes there, not in `/tmp` or the top of the home. [rule](rules/project-files-stay-in-project.md)
- Changing the workbench: edit only in its checkout, follow its `AGENTS.md`, install with `./install.sh`, and give relay changes to both shapes. [rule](rules/workbench-development.md)
<!-- END LINUX TERMINAL AGENTS WORKBENCH: memory rules -->

## Index

## Projects
Private memory for one folder each, in `projects/<name>/`. `ai-memory status` checks the links.
