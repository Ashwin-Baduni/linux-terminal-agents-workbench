---
name: repo-visibility
description: Every folder is private unless it is on the public list below; a folder is added only after an explicit yes, and OpenCode only ever runs in a listed folder
metadata:
  type: feedback
---

Every repository and project folder is private unless the public list below names it. Agents treat a folder that is not on the list as private. They ask the person before treating it as public, and add it below only after an explicit yes.

OpenCode sends your prompts and code to a third-party model gateway, so `agent-pair` and the `opencode` wrapper run it only in a listed folder or inside one. Add a folder as a list line that starts with a dash and holds the path in backticks, such as `~/projects/my-public-repo`. A line that also says "data folder" marks a public dataset folder: it is shown read-only inside every OpenCode sandbox.

Never add a private or undecided folder, not even marked as private: every path line in the public list counts as public, whatever else the line says. A folder that is not public stays off the list.

**Public list:**

**Private:** every folder not listed above.
