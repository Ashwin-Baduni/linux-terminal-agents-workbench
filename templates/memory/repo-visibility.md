---
name: repo-visibility
description: Every folder is private unless it is on the public list below; OpenCode only ever runs in a listed folder
metadata:
  type: feedback
---

Every repository and project folder is private unless the public list below names it. Agents treat a folder that is not on the list as private, and ask before treating it as public.

OpenCode sends your prompts and code to a third-party model gateway, so `agent-pair` and the `opencode` wrapper run it only in a listed folder or inside one. Add a folder as a list line made of the path in backticks, such as `~/projects/my-public-repo`. A line that also says "data folder" marks a public dataset folder: it is shown read-only inside every OpenCode sandbox.

**Public list:**

**Private:** every folder not listed above.
