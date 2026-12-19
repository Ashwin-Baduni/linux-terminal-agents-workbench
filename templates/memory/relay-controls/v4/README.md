# Relay controls, version 4

Relay, version 4 · index rendered from protocol/controls.py by scripts/build-relay-controls.py · do not edit by hand

Each relay shape keeps its reference files for version 4 in a folder of its own. Each shape's README says what that size of relay is for and what its folder holds. Each role has a folder of its own, and an agent opens only its own:

| Shape | Folder | Roles |
|---|---|---|
| The two-agent relay | `pair/` | orchestrator, coder |
| The three-agent relay | `three/` | orchestrator, researcher, coder |
| The four-agent relay | `four/` | orchestrator, researcher, auditor, coder |

Every role folder holds the same four files: `1-who-you-are.md`, `2-your-words.md`, `3-examples.md` and `4-when-the-relay-writes-to-you.md`.

A relay of Claude and Codex members started under v4.1.1 or later reads its own copy of these files, frozen in its relay folder when it starts, so a later install does not change what it reads. A relay with an OpenCode member reads the read-only copy its sandbox mounts.

Relays of an earlier version keep their own folders: `../v3/` for the four agents and `../legacy/pair/` for the two-agent relay's brief.
