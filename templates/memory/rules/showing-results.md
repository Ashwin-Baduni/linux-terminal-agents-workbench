---
name: showing-results
description: Tell results plainly first, give every number with what it counts and the question it answers, open what you made for the person when it is ready, and name every file to them by its full absolute path at its first mention, as a Markdown link in your reply
metadata:
  type: feedback
---

Write every account of your work so that a person who did not watch it can follow it: plain words first, then the precise version. Give each result with what it counts, and say which question it answers. Anything you made for the person to look at is opened for them when it is ready. Every file you name to them, in a reply, a note or a summary, has its full absolute path at its first mention.

**Why:** an account heavy on detail and light on the question leaves the reader unable to tell what was found or why it was run. A person cannot decide the next step from a result they have not seen, and a bare name or a partial, relative or `~/` path makes them hunt for the file or cannot be opened at all, while a full path can be copied or clicked as it is. A plain path looks like the text around it, so nothing shows that it can be opened; a link is coloured as one.

**How to apply:**
- Open with a short "in plain words" version, then the precise one. Short sentences with one idea each, active voice, one word for one thing, and each term defined the first time it appears.
- Each result: the number, its numerator and denominator, what it was measured on, what it means and what it does not show. Tell failures as plainly as successes.
- Each experiment: the question it answers, why that question matters for the goal, and what a yes or a no leads to next.
- Open a finished result for the person when it is ready for them to look at: `xdg-open <path>` puts a page in their browser and a picture or document in its viewer; open its folder when nothing opens that kind of file. This is the normal case. What stays closed: anything from a test, a scripted run or an intermediate step, and any window nobody asked for.
- In a relay, one agent opens a result: the one the person asked, or, for the job's final result, the agent that leads the relay. Every other member gives the path to its lead and opens nothing.
- Paths for the person, for every file you name to them, yours or not: the full absolute path at its first mention, not a bare file name, a relative path or a `~/` path; a short name is fine after that. A file you made for them has its path on a line of its own. In your reply, write the path as a Markdown link whose text is the full path and whose address is `file://` followed by that path: `[/srv/reports/summary.md](file:///srv/reports/summary.md)`. Claude Code and Codex then show the path once, coloured as a link, and the Workspace opens it on a right-click as before. In a file, a commit message or a note the relay carries to the person, write the plain path: nothing renders a link there.
- Choose names without spaces for the files and folders you create for the person. For an existing path that has spaces, keep them in the link's text and write each as `%20` in the address, and a `%` as `%25`.
- Paths written for other agents may stay relative: they read files themselves.
