# The project is MARI, the Multi-Agent Relay Interface

- Status: accepted
- Date: 2026-12-30
- Applies to: the repository's name and description, `README.md`, clone addresses, the installer's wording, the views deck
- Enforced by: `tests/run.py installer memory` hold the kept identifiers; review for the rest

## Decision

The repository is `multi-agent-relay-interface` and its short name is MARI. Identifiers already written on installed machines keep the old name: the clipboard extension's ID `clipboard-list@linux-terminal-agents-workbench` and the "LINUX TERMINAL AGENTS WORKBENCH" markers around managed blocks. The project is shared as it is, for one tested system: anyone may fork and adapt it, and code from others is not taken into this version.

## Why

The old name and description spoke of a personal terminal setup. Someone looking for a way to run several agents together could not find the project or tell what it does.

## Options considered

- **Chosen:** `multi-agent-relay-interface` — it says what the project is, uses the words people search for and was free on GitHub.
- **Rejected:** `tmux-agent-relay` — short, but it reads like a small tmux add-on.
- **Rejected:** `agent-relay-workspace` — it starts with the name of a well-known project.
- **Rejected:** renaming the kept identifiers — GNOME would see a second extension, and an update would add a second managed block instead of replacing the first.

## Consequences

GitHub forwards the old address while no other repository takes the old name. The publication scan allows both addresses, because earlier commits hold the old one. Installed paths, commands and the relay do not change. "The workbench" stays the everyday word in the documents.

## How to check

Search the tree for the old name: only the kept identifiers, this record, the scan's exceptions and earlier records may hold it.
