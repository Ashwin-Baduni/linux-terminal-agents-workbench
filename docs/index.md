# Documentation map

Every document in this repository, what it is for, and who reads it. A document not listed here should not exist. Review checks that this list and the tree agree and that every relative link resolves.

Readers: **starting** is an agent about to change something; **reviewing** is an agent or person checking a change; **using** is someone installing or using the setup; **owner** is the repository owner deciding what the setup should do.

## Always loaded

| Document | What it is for | Readers |
|---|---|---|
| [AGENTS.md](../AGENTS.md) | The rules (S1–S16) and where to read before touching each part. Short on purpose: agents load it into every session. | starting, reviewing |

Codex reads `AGENTS.md` from the repository root down to its working folder. Claude Code reads it only while no `CLAUDE.md` sits in the working folder or above it, so the repository keeps no `CLAUDE.md`. Part-specific rules live in the standards that the table in `AGENTS.md` points to, not in nested `AGENTS.md` files: an agent started at the root would never load those.

## For people using the setup

| Document | What it is for | Readers |
|---|---|---|
| [README.md](../README.md) | What the setup looks like and how to install it. | using |
| [SUMMARY.md](../SUMMARY.md) | What is included, the latest verification, and what is known and left open. | using, owner |
| [install.md](install.md) | Every installer option, what happens to existing files, rollback. | using |
| [workspace.md](workspace.md) | The Workspace, its menus, relays of two and four, closing and reopening. | using |
| [views/index.html](views/index.html) | Every view in one story-deck: the terminal, the Workspace, menus and dialogs, the relay of two, three and four (animated, each with its messages to read whole), memory, clipboard, colours. Paper and ink, with no decorative badges or pill labels; its buttons are real controls. Written by `views/build.py` from the code, with `views/views.json` naming the code behind each view; `build.py --check` (suite `views`) keeps it true. | using, reviewing |
| [relay-texts.md](relay-texts.md) | Every text the relay types into an agent, word for word, for two and four agents (generated from the code). | using, reviewing |
| [appearance.md](appearance.md) | Fonts and colours, each value and the file it lives in. | using |
| [memory.md](memory.md) | The shared memory for Claude Code and Codex. | using |
| [verification.md](verification.md) | What was tested, with counts, versions and scope. | using, reviewing |

## For changing the setup

| Document | What it is for | Readers |
|---|---|---|
| [standards/coding.md](standards/coding.md) | How code is written: layout, comments, settings, errors, the clock, public-safe text. | starting, reviewing |
| [standards/testing.md](standards/testing.md) | Test layers, what to run when, and the safety rules every test follows. | starting, reviewing |
| [standards/colours-and-ui.md](standards/colours-and-ui.md) | The palette and its meanings, painters and copies, buttons, menus and dialogs. | starting, reviewing |
| [standards/relay.md](standards/relay.md) | One relay for two or four agents: what every change must cover, the words, compatibility with running relays. | starting, reviewing |
| [standards/process.md](standards/process.md) | Plans, a complete change, commits and releases, installing onto a machine, publication. | starting, reviewing, owner |
| [maintenance.md](maintenance.md) | How a change reaches a machine, and keeping the manifests, licences and publication checks in order. | reviewing |
| [decisions/README.md](decisions/README.md) | The index of decision records, and how to write one. | starting, reviewing, owner |
| [decisions/*.md](decisions/) | One file per decision: what was decided, why, what was rejected, how it is checked. Version 4 of the relay (v3.0.6) added [v4-selection](decisions/v4-selection.md), [relay-protocol-4](decisions/relay-protocol-4.md), [route4-over-shared-runtime](decisions/route4-over-shared-runtime.md), [ladder-last-rung](decisions/ladder-last-rung.md), [opencode-sealed-session](decisions/opencode-sealed-session.md) and [trials-haiku-only](decisions/trials-haiku-only.md); the faster tests added [runner-ends-what-it-starts](decisions/runner-ends-what-it-starts.md), [changed-selection-by-reverse-dependencies](decisions/changed-selection-by-reverse-dependencies.md) and [relay-suite-in-shards](decisions/relay-suite-in-shards.md); release v4.0.1 added [question-under-shutdown](decisions/question-under-shutdown.md), [wait-alarm-v4](decisions/wait-alarm-v4.md), [explicit-answers-v4](decisions/explicit-answers-v4.md), [wrapped-path-open](decisions/wrapped-path-open.md), [changed-two-selections](decisions/changed-two-selections.md) and [checks-run-locally](decisions/checks-run-locally.md), which replaces CI on GitHub; release v4.0.3 added [relay-power-off-guard](decisions/relay-power-off-guard.md) and [relay-texts-v4-0-3](decisions/relay-texts-v4-0-3.md); release v4.0.4 added [relay-texts-v4-0-4](decisions/relay-texts-v4-0-4.md); release v4.0.6 added [relay-finish-v4-0-6](decisions/relay-finish-v4-0-6.md); release v4.1 added [relay-of-three](decisions/relay-of-three.md) and [rules-revision-3](decisions/rules-revision-3.md); release v4.1.1 added [relays-keep-their-release](decisions/relays-keep-their-release.md), [trial-isolation](decisions/trial-isolation.md) and [views-deck-packing](decisions/views-deck-packing.md); release v4.1.2 added [relay-sizes-and-purpose](decisions/relay-sizes-and-purpose.md); release v4.1.3 added [plain-and-true-views](decisions/plain-and-true-views.md); release v4.1.4 added [chosen-row-fill](decisions/chosen-row-fill.md); release v4.1.5 added [jobs-in-a-measured-pool](decisions/jobs-in-a-measured-pool.md); release v4.1.6 added [a-wall-per-job](decisions/a-wall-per-job.md); release v4.1.7 added [a-paused-relay-types-its-checkpoint](decisions/a-paused-relay-types-its-checkpoint.md) and [mail-that-waits-is-shown](decisions/mail-that-waits-is-shown.md); release v4.1.8 added [the-relay-does-not-type-over-a-draft](decisions/the-relay-does-not-type-over-a-draft.md); release v4.1.9 added [a-small-release-tests-little](decisions/a-small-release-tests-little.md); release v4.2.1 added [workspaces-kept-and-pinned](decisions/workspaces-kept-and-pinned.md). | starting, reviewing, owner |
| [failure-modes/README.md](failure-modes/README.md) | How failure tables are written and used. | starting, reviewing |
| [failure-modes/relay.md](failure-modes/relay.md), [workspace.md](failure-modes/workspace.md), [dialogs-and-palette.md](failure-modes/dialogs-and-palette.md), [installer.md](failure-modes/installer.md) | For each part: what can go wrong, how it shows, what catches it, the fallback. | starting, reviewing |
| [tests/agents/README.md](../tests/agents/README.md) | What the relay test suites cover. | starting, reviewing |
| [.agent_log.md](../.agent_log.md) | The public log of each release: what changed and how it was verified. | reviewing, owner |

## Where a fact goes

- A rule every change must follow goes in a standard, plus one line in `AGENTS.md` if it applies to every task.
- A choice between options goes in a decision record. Its reasons are never written into a code comment.
- What the setup does for a person goes in `docs/` and, when it shows in a picture, in the README demo.
- A known limitation goes in `SUMMARY.md` under "Known and left open", or in `workspace.md` for relay limitations.
- A way to fail, with its check and fallback, goes in the part's failure table.
- What a release changed and the test counts go in `.agent_log.md` and `docs/verification.md`.
