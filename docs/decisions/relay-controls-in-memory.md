# The relay's role files are installed into the memory, in versioned folders rendered from the relay's code

- Status: accepted
- Date: 2026-12-12
- Applies to: `templates/memory/relay-controls/` (until v3.0.2: `payload/agents/relay-controls/`), `scripts/build-relay-controls.py`, the `relay-controls` tree in `manifests/files.toml`, `~/ai-memory/relay-controls/`
- Enforced by: `scripts/build-relay-controls.py --check`; `tests/agents/test_controls_projection.py`; `tests/memory/starter/test_starter_privacy.py` (each file is listed as generated and equals a fresh render); review

## Decision

Install each relay role's reference files into `~/ai-memory/relay-controls/`, in folders named by relay version and shape: `v3/four/<role>/` for the four-agent relay, version 3, and `legacy/pair/<role>/` for the two-agent relay's brief. Render them from the relay's own code with `scripts/build-relay-controls.py` and check them in. Never write them by hand, and never write an unversioned `relay-controls/<role>/` folder or `relay-controls/README.md`.

## Why

Small models forget the relay's rules in a long job. The role files let an agent read again who it is, its words and examples. They existed only where a starting relay wrote them, `~/.local/share/agent-pair/relay-controls/`: outside the memory agents and their owner read, and outside review. The pair had no reference files at all, only its brief. A memory may already hold unversioned role folders from an older relay, and those must not be overwritten.

## Options considered

- **Chosen: versioned folders in the memory, rendered from code and checked in.** The text is reviewable, equal to what the relay writes for itself and found where agents look for rules. A new relay version gets a folder of its own beside the old one.
- **Rejected: keep them only where the relay writes them when it starts.** Not reviewable in the repository and not where agents look for rules.
- **Rejected: hand-written reference files.** They drift from the code, and a file that teaches a word the relay does not accept misleads every run (relay failure R54).
- **Rejected: one unversioned folder per role.** It would overwrite an older relay's files, and a relay of one version could read another version's rules.

## Consequences

- The agents component requires the memory, because the files live there.
- This changes one consequence of [single-source](single-source.md), which kept the generated role files out of the repository and the memory. These are generated, checked in and installed, and a test keeps them equal to the code.
- Both relay shapes get their files: the four agents their v3 folders, the pair its brief under `legacy/pair/`.
- A relay started today still writes and names its own copy in `~/.local/share/agent-pair/relay-controls/` (`AGENT_PAIR_CONTROLS` overrides it). Moving new relays to the installed `~/ai-memory/relay-controls/v3/four/`, with each relay session pinned to its version, is the next release's work. Until then the installed copy is a reference no running relay names (installer failure I25).
- A change to the relay's words or briefs runs `scripts/build-relay-controls.py` in the same commit.

## How to check

`scripts/build-relay-controls.py --check` exits 0. `tests/agents/test_controls_projection.py` passes: a fresh render equals the checked-in files, the v3 files equal what the relay writes for itself, the role folders are the relay's roles for both shapes, the legacy brief is the pair's text, and no file holds a home folder. A reviewer checks that `manifests/files.toml` installs only `v3/` and `legacy/` paths.

## Update, release v3.0.2

The next release's work named above is done: a new relay of four names and writes `~/ai-memory/relay-controls/v3/four/` and keeps that path in its configuration, so a relay started earlier goes on naming the folder its brief named. A role file the owner changed is never rewritten, and a reference that could not be written shows on the relay strip. The decision itself is unchanged.

## Update, release v3.0.6

Version 4 of the relay gets folders of its own, rendered by the same script from `protocol/controls.py`: `v4/README.md`, and `v4/<shape>/` with a README per shape and the four files per role (`pair/` for the orchestrator and the coder, `four/` for all four roles).

- **Seed or managed.** Unlike the v3 and legacy files, the v4 files are installed as `seed-or-managed`. A file still as the installer last wrote it follows the repository. A file the owner edited stays theirs and is listed under `kept`, and a rollback leaves it too.
- **The pinned shape folder.** A version 4 relay pins `<root>/v4/<shape>` in its config when it starts, with root `AGENT_PAIR_CONTROLS_ROOT` or `~/ai-memory/relay-controls` ([v4-selection](v4-selection.md)). It writes only files missing there.
- **OpenCode.** An OpenCode member never sees the memory. Its sealed sandbox shows the session's own read-only copy, `<relay>/controls/`, at that same path ([opencode-sealed-session](opencode-sealed-session.md)).

Checked by `tests/agents/test_controls_projection.py` (classes `Version4`, `SessionCopy` and `InstalledReferences`). The decision itself is unchanged.
