# Relay controls, version 4

Relay, version 4 · index rendered from protocol/controls.py by scripts/build-relay-controls.py · do not edit by hand

Both relay shapes keep their reference files for version 4 in a folder of their own. Each shape's README says what its folder holds. Each role has a folder of its own, and an agent opens only its own:

| Shape | Folder | Roles |
|---|---|---|
| The two-agent relay | `pair/` | orchestrator, coder |
| The three-agent relay | `three/` | orchestrator, researcher, coder |
| The four-agent relay | `four/` | orchestrator, researcher, auditor, coder |

Every role folder holds the same four files: `1-who-you-are.md`, `2-your-words.md`, `3-examples.md` and `4-when-the-relay-writes-to-you.md`.

Relays of an earlier version keep their own folders: `../v3/` for the four agents and `../legacy/pair/` for the two-agent relay's brief.
