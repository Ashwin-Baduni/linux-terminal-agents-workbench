---
name: repo-visibility
description: The list of public folders, where free or third-party models such as OpenCode may work; every other folder is private for them, and a folder is added only after an explicit yes. The agents you already use for private work may work in any folder
metadata:
  type: feedback
---

Every repository and project folder is private unless the public list below names it. Agents treat a folder that is not on the list as private. They ask the person before treating it as public, and add it below only after an explicit yes.

The list is for free and third-party services, which may keep or train on what they are sent. OpenCode sends your prompts and code to a third-party model gateway, so `agent-pair` and the `opencode` wrapper run it only in a listed folder or inside one. The same holds for a paste site, a public upload or a public push. The list does not limit the agent services you already use for private work, such as your own Claude Code and Codex: they may work in any folder and do not ask whether it is public.

Add a folder as a list line that starts with a dash and holds the path in backticks, such as `~/projects/my-public-repo`. A line that also says "data folder" marks a public dataset folder: it is shown read-only inside every OpenCode sandbox.

Never add a private or undecided folder, not even marked as private: every path line in the public list counts as public, whatever else the line says. A folder that is not public stays off the list.

**Public list:**

**Private:** every folder not listed above.
