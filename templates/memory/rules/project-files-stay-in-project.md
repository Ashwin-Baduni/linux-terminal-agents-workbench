---
name: project-files-stay-in-project
description: Every file made for a project (runs, logs, scratch, extra storage) stays inside that project's folder; never create folders at the top of the home folder, and keep big scratch out of /tmp
metadata:
  type: feedback
---

Everything an agent makes for a project goes inside that project's folder: runs, logs, scratch, downloads and extra storage. Never create folders or files directly in the home folder, at `/`, or in another top-level place.

**Why:** a home folder kept as one folder per project stays understandable, and a file outside its project is forgotten and never cleaned up. `/tmp` is often held in memory and shared by every agent: large scratch there can starve the machine of RAM or, at its size limit, stop every agent's commands at once.

**How to apply:**
- Need room or a scratch area: a subfolder of the project named for what it holds (for example `scratch/` or `runs/`), left out of version control when it should not be committed.
- Keep `/tmp` and an agent's session scratch to small files, a few hundred MB at most; put large scratch on disk inside the project.
- A project that keeps its data somewhere else says so in its project memory: use that place and nothing else.
- A public project may hold its own runs and results; privacy alone is no reason to put project output elsewhere.
- If a scratch area fills up, stop and tell the person. Move files rather than delete them.
