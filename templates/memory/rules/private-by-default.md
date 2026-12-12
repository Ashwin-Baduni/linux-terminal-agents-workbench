---
name: private-by-default
description: Every folder is private unless repo-visibility.md lists it; private code and data never go to free or third-party model gateways or public places, and anything published is first checked for private names, paths and secrets
metadata:
  type: feedback
---

Treat every repository and folder as private unless the public list in [repo-visibility.md](../repo-visibility.md) names it. Private work never reaches a free or third-party model gateway, a paste site, a public upload or a public push. Before anything is published, check it for private names, paths and secrets.

**Why:** free and trial model gateways may keep or train on what they receive, and whatever is pushed to a public repository stays in its history even after it is removed. A mistake here cannot be taken back.

**How to apply:**
- The list governs outside services: free or open model gateways (OpenCode's free models, for example), new agent vendors, paste sites, public uploads and public pushes. The agent services the person already uses for private work, such as their own Claude Code and Codex, may work in any folder.
- A folder that is not on the list is private. Ask the person whether it may be public. Add it to the list only after an explicit yes, as a line holding its path in backticks. On a no, or when the answer is unclear, leave it off the list: never write a private or undecided folder into the list, not even marked as private, because every path line in the public list counts as public whatever else the line says.
- Before a public push or upload, scan what will be published, its history included, for names of people, companies and projects, home paths, email addresses, machine names, ids and secrets. In the workbench checkout that is `scripts/check-public.py --history`, with the private patterns kept in a file outside the repository.
- Never write private names into a public repository's checks or allow-lists: keep them in a file outside it.
- Keep private notes in the memory, not in a repository's own `AGENTS.md` or `CLAUDE.md`.
- Never hand keys, tokens, browser data or the memory folder to a sandboxed or third-party agent.
