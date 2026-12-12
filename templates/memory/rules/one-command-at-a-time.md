---
name: one-command-at-a-time
description: Run shell commands one action at a time and check each result; a delete is always its own command with a literal path you have just listed
metadata:
  type: feedback
---

Each shell command does one thing: run it, read the result, then run the next. A delete is always a command of its own, with an explicit literal path that you have just listed.

**Why:** a command that bundles a cleanup, a kill and a start is hard for a person, or a permission check, to review. One wrong variable, glob or command substitution in it can remove the wrong thing. Permission checks often stop an agent whose command bundles several actions or looks dangerous, which costs more time than splitting it would have.

**How to apply:**
- No `&&`, `;` or pipes that chain separate actions. Read-only checks may share a command only when they are plainly harmless; when unsure, split.
- Deletes: look at the target first, then delete it in a command of its own with the literal path. Never a path from a variable, a file or `$(...)`, never a glob you have not seen expand, no `-f` unless it is needed, and nothing else in the same command.
- Kill, start, delete and install: each its own command.
- When unsure whether something may go, move it aside instead of deleting it: data a person may still want is not yours to delete.
- If asked why you ran a command, say plainly what it did and what it would have touched.
