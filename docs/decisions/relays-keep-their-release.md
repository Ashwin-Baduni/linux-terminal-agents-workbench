# A running relay keeps its release: pinned to its library generation, routed before any import

- Status: accepted
- Date: 2026-12-19
- Amends: [library-generations](library-generations.md) (older generations are no longer pruned, and a relay guard that every running relay is pinned past)
- Applies to: `payload/agents/lib/wb_relay/release.py` (new), `selection.py` (`freeze`), `lifecycle.py`, `runtime/adapter.py`, `runtime/status.py` (`release`, `holds_pc`), `legacy/runtime.py` (`other_activity`), `cli.py` (`status_text`); the pin block at the top of `payload/agents/bin/agent-pair` and `payload/workspace/workspace.py`, `wb_workspace/hooks.py`; `payload/workspace/menu.py` (the release row); `installer/generation.py` (`published`), `installer/transaction.py`, `installer/engine.py` (`relay_guard`, `kept_generations`), `installer/relays.py` (`pinned`)
- Enforced by: `tests/installer/test_relay_pins.py`; in `tests/installer/test_generations.py`, `test_every_published_generation_is_kept_and_listed`, `test_a_relay_pinned_to_its_generation_lets_a_library_only_install_go_ahead`, `test_a_pinned_relay_still_stops_a_change_beyond_the_library_or_to_its_own_generation`, `test_a_rollback_keeps_the_generation_it_published`; review

## Decision

A version 4 relay runs the release it started on until it ends, while new relays start on the newest one.

- **The pin.** At its start (a new pair window, a pairing, or joining three or four agents), a version 4 relay writes a `release` record into its `config.json`: the pin format (1), the release's name (`v4.1.1`), the library generation it was started from (`gen-<16 hex>`) and the version of what all relays share (1). A relay started from a checkout, not from an installed generation, names none and runs the current one.
- **Routing before any import.** `agent-pair` and `workspace.py` open with the same short block, before they import `wb_relay` or `wb_workspace`. For a command about one relay folder (`relay`, `run-agent`, `status`, `control`, `pause`, `end` and the rest), it reads that folder's pin; for a hook or a status line, the pane's `@pair_dir` on its own tmux server, then `AGENT_PAIR_DIR`. A pin to a whole generation folder puts that generation first on the import path. No relay, no pin or an empty generation means the current one. A pin that cannot be honoured (an unknown pin format, a missing, forged or linked generation) is refused: a hook exits quietly and forwards nothing, any other command says "Install that release again, or end the relay by closing its strip pane." and exits 3.
- **Reference files frozen per relay.** The reference files a relay's briefs name are copied at its start into `<relay folder>/reference/`, the owner's edits included, and its briefs and reminders name that copy, so an install that updates `~/ai-memory/relay-controls/` never changes what a running member reads. A relay with a sandboxed (OpenCode) member keeps the shipped folder, which its sandbox can see.
- **Every published generation is kept.** An install no longer removes older generations. No undo, rollback or `--keep-changed` removes or rewrites a generation an install published (switched `lib/current` to). `--check` lists each generation: in use for new relays, held by a running relay (named by its folder), or kept.
- **The guard lets a library-only install past pinned relays.** When every file an install changes is in the library (a new generation and `lib/current`), every running relay is pinned to a generation on disk, and no changed file is inside a held generation, the install goes ahead and says so. Anything else stays as before: a legacy or unpinned relay, a change to an entry program, a hook setting or another file on the `relay-guard` list, or a rewrite of a held generation stops it.
- **What all relays share stays readable by every release.** The Workspace reads the fields it read before; status gains two: `release` (the strip, `agent-pair status` and the relay controls show "on release v4.1.1") and `holds_pc` (whether this relay keeps the PC on, and why), which the leader's shutdown check reads first. A relay whose strip is live but whose status cannot be read keeps the PC on.

## Why

The owner wants to keep relays running on other projects while a new release is installed. Before this release, an install over a running relay had two outcomes: refused, or forced at the risk of a hook running new code against a relay started with old code (relay failure R3). Generations already made each process see one whole set; the pin extends that from one process to the whole life of a relay, its hooks and controls included.

## Options considered

- **Chosen: a pin to the generation, read before any import.** Every process of the relay, whichever program starts it, runs one release. No copy of the code per relay; no daemon.
- **Rejected: an upgrade in place** (a running relay moved to the new code at a safe point). It needs every release to read every older state and plan; a relay moves to the newest release by ending and pairing again instead.
- **Rejected: a copy of the whole library in each relay folder.** The generations already hold that copy, once.
- **Rejected: pinning legacy relays.** Their files predate the generations; the guard keeps refusing an install while one runs.
- **Rejected: a summary file that repeats the whole state for the Workspace.** The fields it reads today, plus one field for the PC, are enough, and nothing can drift between two copies.

## Consequences

- Generations accumulate on disk (each a few hundred kilobytes). They are listed by `--check`; removing an old one by hand is safe once no relay holds it.
- The update to v4.1.1 itself, a legacy relay, and a release that changes an entry program or what relays share still need running relays ended first; such a release says so in its commit.
- Not built in v4.1.1: a re-check at the moment of writing that a pane still holds the agent the event was meant for; a shared lock between a start and an install, and a refusal to start on an unfinished install (the library cannot be half-written, since `lib/current` switches only after the whole generation is checked, but a start during an install may copy a mix of old and new reference files, each whole); a check of the whole generation at a relay's start and reopen; the palette and plugins inside the generation; the Workspace saying that a newer release exists; a second look under that shared lock right before the PC powers off; tests across three releases (A reading C, C reading A); frozen reference copies for a relay with a sandboxed member.

## How to check

`tests/run.py installer` runs `test_relay_pins.py` (the block is identical in both programs and names exactly the parser's relay commands; a pinned relay runs its own generation; the pane names the relay before the environment, only on its own server; no pin runs the current one; a pin that cannot be honoured refuses and a hook writes nothing; a start pins and freezes; a sandboxed member keeps the shipped copy) and the generation and guard tests named above. `tests/run.py relay-runtime` and `workspace` cover the status fields and the menu row.
