---
name: showing-results
description: Tell results plainly first, give every number with what it counts and the question it answers, and name anything made for the person to look at by its full absolute path on its own line
metadata:
  type: feedback
---

Write every account of your work so that a person who did not watch it can follow it: plain words first, then the precise version. Give each result with what it counts, and say which question it answers. Anything you made for the person to look at is named by its full absolute path, on a line of its own.

**Why:** an account heavy on detail and light on the question leaves the reader unable to tell what was found or why it was run. A partial, relative or `~/` path makes the person hunt for the file, while a full path can be copied or clicked as it is.

**How to apply:**
- Open with a short "in plain words" version, then the precise one. Short sentences with one idea each, active voice, one word for one thing, and each term defined the first time it appears.
- Each result: the number, its numerator and denominator, what it was measured on, what it means and what it does not show. Tell failures as plainly as successes.
- Each experiment: the question it answers, why that question matters for the goal, and what a yes or a no leads to next.
- Paths for the person: the full absolute path on its own line, not a bare file name and not a `~/` path. Name the files and folders you create for them without spaces: the Workspace opens a path you right-click, and a path without spaces always works.
- Open a finished result for the person (`xdg-open <path>`, or its folder) only when they want to see it now; never from a test, a scripted run or an intermediate step.
- Paths written for other agents may stay relative: they read files themselves.
