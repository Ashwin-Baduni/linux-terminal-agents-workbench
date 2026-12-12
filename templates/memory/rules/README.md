# Working rules

The rules every agent follows on this machine, whatever folder it starts in. `../MEMORY.md` lists them in short form inside its installed block; each note here holds the whole rule: the rule, why it exists, and how to apply it.

| Rule | In short |
|---|---|
| [memory-scopes](memory-scopes.md) | Where a fact goes, how a note is written, read a note again before editing or relying on it |
| [one-command-at-a-time](one-command-at-a-time.md) | One shell action per command; a delete alone, with a literal path you just listed |
| [heavy-and-long-jobs](heavy-and-long-jobs.md) | Heavy jobs through `agent-budget run`, by hand where it is not installed; long jobs watched with check-ins, never killed by a timer |
| [plan-before-bigger-work](plan-before-bigger-work.md) | A plan that predicts: steps, expected results, failure table, fallbacks, cheapest test first, stop rules |
| [keep-earlier-work](keep-earlier-work.md) | A new direction is a new file; nothing earlier is overwritten; handed-over files are frozen |
| [visible-agents](visible-agents.md) | Every agent visible and talkable; a relay only copies messages between visible agents |
| [private-by-default](private-by-default.md) | Private unless listed in `../repo-visibility.md`, which takes a folder only after an explicit yes; nothing private to third-party gateways or public places |
| [times-from-the-clock](times-from-the-clock.md) | Run `date` before writing a time; the 24-hour clock everywhere |
| [showing-results](showing-results.md) | Plain words first, numbers with what they count, full absolute paths for the person |
| [project-files-stay-in-project](project-files-stay-in-project.md) | A project's files stay in its folder; big scratch never in `/tmp` or the top of the home |
| [workbench-development](workbench-development.md) | The workbench is changed only in its checkout; relay changes reach both shapes |

These notes are installed by the workbench from its checkout (`templates/memory/rules/`). To change a rule for every machine, change it there and install again. The installer does not overwrite a rule that was changed here; its check reports the difference.

A rule of your own, or one that holds only for this person or this machine, is a top-level note in `~/ai-memory/`. Where such a note and a rule here disagree, the note wins on this machine.
