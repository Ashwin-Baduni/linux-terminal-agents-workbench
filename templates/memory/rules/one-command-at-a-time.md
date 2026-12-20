---
name: one-command-at-a-time
description: Run shell commands one action at a time and check each result, with no loops or nested commands; a delete is always its own command with a literal path you have just listed
metadata:
  type: feedback
---

Each shell command does one thing: run it, read the result, then run the next. A delete is always a command of its own, with an explicit literal path that you have just listed.

**Why:** a command that bundles a cleanup, a kill and a start is hard for a person, or a permission check, to review. One wrong variable, glob or command substitution in it can remove the wrong thing. Permission checks often stop an agent whose command bundles several actions or looks dangerous, which costs more time than splitting it would have. A permission check that cannot tell what a command does stops the agent and makes the person click, also when nothing would be deleted.

**How to apply:**
- No `&&`, `;` or pipes that chain separate actions.
- The rule holds for commands that only read, too: no shell loops (`for`, `while`), no nested `$(...)`, no `&&`/`||` logic inside a command. To do the same thing to several files, run that many plain commands, use the file-reading tool, or write a small script file in the project's scratch folder and run it as one command.
- Deletes: look at the target first, then delete it in a command of its own with the literal path. Never a path from a variable, a file or `$(...)`, never a glob you have not seen expand, no `-f` unless it is needed, and nothing else in the same command.
- Kill, start, delete and install: each its own command.
- When unsure whether something may go, move it aside instead of deleting it: data a person may still want is not yours to delete.
- If asked why you ran a command, say plainly what it did and what it would have touched.
