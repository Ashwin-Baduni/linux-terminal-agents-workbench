# Working rules

The rules every agent follows on this machine, whatever folder it starts in. `../MEMORY.md` lists them in short form inside its installed block; each note here holds the whole rule: the rule, why it exists, and how to apply it. The reason is part of the rule: where a case is not covered, do what the reason asks.

| Rule | In short |
|---|---|
| [memory-scopes](memory-scopes.md) | Global notes in `global/`, project notes in `projects/<name>/`, the structure only at the top level; an index line is a title and a short hook; read a note again before editing or relying on it |
| [one-command-at-a-time](one-command-at-a-time.md) | One shell action per command, no loops or nested commands; a delete alone, with a literal path you just listed |
| [heavy-and-long-jobs](heavy-and-long-jobs.md) | Heavy jobs through `agent-budget run`, by hand where it is not installed; long jobs watched with check-ins, never killed by a timer |
| [plan-before-bigger-work](plan-before-bigger-work.md) | A plan scaled to the cost that predicts: expected results, what can go wrong and the turn for it, cheapest test first, when to stop and ask |
| [choosing-between-options](choosing-between-options.md) | Within the task, a technical choice is settled by the records, a cheap test or a partner's advice, with the reasons written down; input only the person can give is asked for, and required approval is waited for |
| [quick-test-over-research](quick-test-over-research.md) | A cheap, reversible fix is tried for real rather than researched again |
| [research-before-lasting-fixes](research-before-lasting-fixes.md) | A lasting fix starts from how others solved it and the known bugs; then build, test end to end, report when done |
| [debate-big-decisions](debate-big-decisions.md) | A big decision gets one challenge from a second agent first: one plans, one challenges, forecasts written down, evidence decides |
| [keep-earlier-work](keep-earlier-work.md) | A new direction is a new file; nothing earlier is overwritten; handed-over files are frozen |
| [visible-agents](visible-agents.md) | Every agent visible and talkable; a relay only copies messages between visible agents |
| [private-by-default](private-by-default.md) | Private unless listed in `../repo-visibility.md`, which takes a folder only after an explicit yes; nothing private to third-party gateways or public places |
| [times-from-the-clock](times-from-the-clock.md) | Run `date` before writing a time; the 24-hour clock everywhere |
| [showing-results](showing-results.md) | Plain words first, numbers with what they count; a finished result is opened for the person and named by its full absolute path, as a Markdown link in your reply |
| [project-files-stay-in-project](project-files-stay-in-project.md) | A project's files stay in its folder; big scratch never in `/tmp` or the top of the home |
| [menu-and-dialog-design](menu-and-dialog-design.md) | Any menu or dialog: every action listed first, one decision per step, a way back, nothing cut off |
| [live-tests-smallest-models](live-tests-smallest-models.md) | Live relay tests use the smallest models at the lowest effort |
| [workbench-development](workbench-development.md) | The workbench is changed only in its checkout; relay changes reach every shape |

These notes are installed by the workbench from its checkout (`templates/memory/rules/`). To change a rule for every machine, change it there and install again. The installer does not overwrite a rule that was changed here; its check reports the difference.

A rule of your own, or one that holds only for this person or this machine, is a note in `~/ai-memory/global/`, indexed in `~/ai-memory/MEMORY.md`. Where such a note and a rule here disagree, the note wins on this machine.
