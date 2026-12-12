# Coding

How code in this repository is written. The part-specific standards add to it: [colours-and-ui.md](colours-and-ui.md), [relay.md](relay.md), [testing.md](testing.md).

## Rules (pass or fail)

1. **Python 3.11+, standard library first.** Shipped Python runs on Ubuntu's own Python. A new dependency is an Ubuntu package listed in `manifests/components.toml`. Tests may use extra tools only where the runner reports a clean skip without them (`uv` with pyte, Xvfb).
2. **Every external effect has an override.** A path, socket, command or delay that reaches the machine is read from an environment variable with the real value as default, so tests can point it elsewhere. Examples are `WORKSPACE_TMUX_SOCKET`, `AGENT_PAIR_STATE`, `AGENT_PAIR_POWEROFF`, `AGENT_PAIR_SAVE_COMMAND` and `AGENT_PAIR_TIME_SCALE`. A new one is named in the part's docstring and given a safe default in `tests/support.py`.
3. **Paths from the home, never a user's.** Use `Path.home()`, `$HOME`, `%h` in units and `@HOME@` in rendered files. Never write a literal home path. The publication check fails on one.
4. **Colours only from the palette, times only on the 24-hour clock.** Format clock times with `%H:%M` or `%H:%M:%S`. Never use `%I`, `%l`, `%p`, `%r`, `%X`, `%c`, a locale's time format, am/pm or "o'clock". Write a length in words ("65 minutes") or short form ("40m"), never "1h05m". Code may *read* a compound length an agent wrote, but never shows one. Checked by `scripts/check-colours.py` and `scripts/check-clock.py`. Decision: [twenty-four-hour-clock](../decisions/README.md).
5. **Comments say what and why, never who or when.** Write "Paused is pale amber, the same as the PC-off flag", not "(chosen by <name> on <date>)". The reasons behind a choice live in a decision record. Link it as `decision: <slug>`. Review checks both: no comment names who chose something, and every `decision: <slug>` names a record in `docs/decisions/`.
6. **Words a person reads are plain and exact.** They say what is happening and what to do, in short sentences, and never sound alarming. They say what failed and how to fix it. Labels are plain words, without "…".
7. **Errors stop safely.** A tool that cannot do its job says why on stderr and changes nothing it cannot undo. The installer works out every change before making one, and journals before it changes anything.
8. **State changes are atomic.** Write JSON state through a temporary file and a rename (`atomic_json`). An input file is removed only after it was applied. Take a lock (`flock`) where two processes can race.
9. **One home for each idea.** A pattern, painter, table or constant used in two places lives in one module, and the others import it. One example is the meaning of a time (`palette.TIMES`). When a second copy cannot be avoided (a config file), a test checks that both say the same.
10. **Component boundaries.** A part works with only the parts it requires in `manifests/components.toml`. Anything else it uses is optional and fails soft: `ai-memory` (the memory part, which requires nothing) prints plain text when the Workspace's palette is not installed. Checked by review until the boundaries and an import check are written down.
11. **Agent-facing text is tested.** Briefs, notes and reference files that agents read are checked for length and for teaching only what the rules do (`tests/agents/v3/test_controls.py`).
12. **Public-safe.** No private names, paths, ids, emails or quotes from private work, even in tests and comments. Make examples generic.

## Style

- Python: four-space indents, lines up to 120 characters, names that say what they hold, docstrings that say what a function returns and when it refuses. Follow the file you are in.
- Shell: POSIX `sh` or Bash with `set -eu` where it fits; quote every expansion. Keep shell for thin wrappers, and put logic in Python.
- Data files (TOML, JSON) carry a comment or a README line saying what reads them.
- Keep a function short enough to read in one screen. When a file grows past what one agent can hold, split it by what each piece does rather than by size alone.
