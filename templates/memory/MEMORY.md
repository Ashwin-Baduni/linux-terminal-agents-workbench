# Global memory (shared by Claude Code and Codex)

<!-- BEGIN LINUX TERMINAL AGENTS WORKBENCH: memory rules -->
`~/ai-memory/` is the memory Claude Code and Codex share. This file loads into every session: Claude imports it from `~/.claude/CLAUDE.md`, and Codex reads it through `~/.codex/AGENTS.md`. The workbench installs this block: change it in its checkout, never here. Your own rules and notes go outside it, and where they disagree with a rule here, yours win on this machine.

**Memory** ([rule](rules/memory-scopes.md)):
- The top level holds only `MEMORY.md` (this index), `repo-visibility.md` and the folders `global/`, `projects/`, `rules/` and `relay-controls/`. A note not tied to one project goes in `global/`, indexed here as `- [Title](global/file.md) — hook`: a short hook that says when to open the note, whose rule and reason stay in the note. A note about one folder goes in its project memory, `projects/<name>/`, which `ai-memory where` finds; a folder with none gets `ai-memory link` (run in its top folder, never in `~`) before its first note. `ai-memory tidy` moves stray top-level notes into `global/`.
- One fact per note, with frontmatter `name`, `description` and `metadata.type`. Update rather than duplicate, write absolute dates, never store secrets.
- Both agents write here: read a note again right before editing it or relying on its index line. A local git history, committed every 15 minutes, can restore a lost note.

**Working rules** (each in full in `rules/`, listed in [rules/README.md](rules/README.md)):
- One shell action per command, with no loops or nested commands; a delete is its own command with a literal path you just listed. [rule](rules/one-command-at-a-time.md)
- Heavy jobs start through `agent-budget run`, never around a refusal; where it is not installed, check what is free and ask before a big job. Long jobs get check-ins and a failure path that wakes you, never a timer that kills them. [rule](rules/heavy-and-long-jobs.md)
- Bigger than a quick fix: write a plan first, scaled to the cost of the work: what you expect at each step, what could go wrong and the turn for it, the cheapest test first, and when to stop and ask. A planning agent stops at the plan. [rule](rules/plan-before-bigger-work.md)
- A good default: within your task, technical choices are yours to settle. Use the records, a quick reversible test or a partner's advice, and explain why. Ask for input only the person can give. Wait for required approval, including for destructive, outward-facing or hard-to-undo actions. [rule](rules/choosing-between-options.md)
- Deciding: a quick, reversible test beats more research ([rule](rules/quick-test-over-research.md)); a lasting fix starts from how others solved it and the known bugs ([rule](rules/research-before-lasting-fixes.md)); a big decision gets one challenge from a second agent before it is made ([rule](rules/debate-big-decisions.md)).
- Keep earlier work: a new direction is a new file. Never overwrite a plan, record or result, nor edit a file another agent works from. [rule](rules/keep-earlier-work.md)
- Agents stay visible and talkable; in a relay never start another agent, a terminal or a hidden helper. [rule](rules/visible-agents.md)
- Every folder is private unless [repo-visibility.md](repo-visibility.md) lists it; add a folder there only after an explicit yes, never one that is private or undecided. Private work never goes to free or third-party model gateways or public places. The list limits those services, not the agents the person already uses for private work. [rule](rules/private-by-default.md)
- Run `date` before writing a time; show times on the 24-hour clock (17:35). [rule](rules/times-from-the-clock.md)
- Results: plain words first, every number with what it counts. Every file named to the person: its full absolute path at first mention, in your reply as a link, `[/full/path](file:///full/path)`; open what you made for them. [rule](rules/showing-results.md)
- A project's files stay inside its folder; big scratch goes there, not in `/tmp` or the top of the home. [rule](rules/project-files-stay-in-project.md)
- Menus and dialogs: list every action first, one decision per step, a way back, nothing cut off. [rule](rules/menu-and-dialog-design.md)
- Live relay tests use the smallest models at the lowest effort. [rule](rules/live-tests-smallest-models.md)
- Changing the workbench: edit only in its checkout, follow its `AGENTS.md`, install with `./install.sh`, and give relay changes to every shape. [rule](rules/workbench-development.md)
<!-- END LINUX TERMINAL AGENTS WORKBENCH: memory rules -->

## Index

## Projects
Private memory for one folder each, in `projects/<name>/`. `ai-memory status` checks the links.
