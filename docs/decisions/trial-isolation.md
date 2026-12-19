# Small Haiku trials run strict on a quiet machine, or sealed in a namespace beside a working relay

- Status: accepted; the sealed mode ships switched on (see "Outcome")
- Date: 2026-12-19
- Applies to: `tools/trials/sealed.py` (new), `tools/trials/run.py` (`--isolation`), `preflight.py`, `check.py`, `sandbox.py` (`fingerprint(sealed=…)`), `evidence.py` (`unattributed`)
- Enforced by: in `tests/qualification/test_harness.py`, `test_a_sealed_run_passes_beside_a_working_relay_that_keeps_changing`, `test_the_boundary_holds_and_fails_when_it_is_taken_away`, `test_a_strict_run_beside_a_working_relay_fails_its_fingerprints`, `test_the_sealed_server_puts_claudes_state_where_the_agent_looks`; the `isolation` finding of `tools/trials/check.py`

## Decision

A small Haiku trial runs in one of two modes, and the rehearsal, the pre-flight, the ticket, the run and the checker all use the same one. Evidence that is missing, mixed or from the other mode is refused.

- **Strict** (as before): a quiet machine. No owner relay may be running, and every fingerprint of the owner's state must be unchanged after the run.
- **Sealed**: the trial's tmux server, its install, its hooks, its control client and its agents run inside one bubblewrap namespace. The system folders are read-only; `/home`, `/tmp`, `/run`, `/var`, `/mnt` and `/media` are empty; the home is a synthetic one of the same spelling holding the run folder (writable), Claude's program folder and its sign-in file (both read-only), and a minimal Claude state the runner writes (no copy of the owner's). The trial's transcripts go to a private folder inside the run. An owner relay may keep working beside it: changes inside its relay folders are counted as "unattributed", never called unchanged and never called the owner's; every other fingerprint (installed programs, the default link, the generations, hook settings, the shutdown choice, unrelated folders, protected markers, sockets) must still be unchanged.
- **The boundary is tested, and fails when taken away.** Seven attempts from inside, against a throwaway stand-in owner: a stop command with no identity in it, a misdirected hook event, the shutdown choice and an installed program by absolute path, the owner's state through an alias, the default tmux socket and the Workspace's socket. Each must be refused and the stand-in must keep working; with the walls removed, the same test must fail.
- **A sealed trial refuses to start** without `bwrap`, with a sign-in that expires within the hour (the read-only sign-in cannot refresh; its expiry is read, never printed), and, for real Claude, unless the mode is proved (`sealed.PROVED`) or the proving run itself is being made (`WORKBENCH_SEALED_STAGE_2=1`).

## Why

The owner wants to keep relays running while a release is tested. A strict trial cannot run then: its fingerprints would see the working relay change. Plan 1 searched for the trial's own processes and files among the owner's; that check can pass after the trial has stopped the very work it should protect, so it was rejected in review. A namespace that cannot reach the owner's state at all is checkable from outside, and a test proves the walls hold.

## Options considered

- **Chosen: a bubblewrap namespace with only the sign-in file, read-only, from the owner's profile.** Proved in two stages before anything was built on it: stage 1, a SessionStart hook fired inside it with a private tmux (6 s); stage 2, one Claude Haiku 5.5 call with no tools answered READY ($0.0006).
- **Rejected: binding the real profile, copying the sign-in, or a separate identity.** Each is the owner's decision, and none was needed.
- **Rejected: leaving the working relays' folders out of the check.** Their changes are counted, as "unattributed".
- **Rejected: identifying the trial's processes among the owner's** (plan 1).

## Outcome

The second stage, one scripted run with real Claude beside a stand-in relay folder whose status kept changing in the real state folder, passed on 2026-12-19 at 22:07, so the sealed mode ships switched on (`sealed.PROVED = True`). The pair script on Claude Haiku 5.5 at low effort ended in PAIR-DONE after 7 responses, every check passed, the owner's 10 fingerprinted items were unchanged, and the stand-in's changes were counted as 1 unattributed file. Its first attempt found a bug before any model turn: the sealed server wrote Claude's state into the run's home, not the owner's home spelling the agent runs with, so Claude showed its first-run screen and the SessionStart probe failed. Fixed, with `test_the_sealed_server_puts_claudes_state_where_the_agent_looks`, before the proving run. The stand-in folder was removed afterwards; the trial wrote nothing into it.

## Consequences

- A strict trial still needs a quiet machine; a sealed one needs only that no install runs at the same time.
- A sealed trial cannot refresh the sign-in; a long batch of trials may need a fresh sign-in between runs.
- Not built: an exclusion between a host install and a whole trial (the home's lock or a checked busy mark); the ticket does not yet hash every mount.
