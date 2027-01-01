# A job is named by the pane that started it, and a memory stop is said and kept

- Status: accepted; amends [jobs-in-a-measured-pool](jobs-in-a-measured-pool.md), which keeps the pane out of what is recorded
- Date: 2027-01-01
- Applies to: `payload/agents/bin/agent-budget`, the PC shutdown's list in `payload/agents/lib/wb_relay/shutdown.py`
- Enforced by: `tests/agents/test_agent_budget_names.py`, `JobNames` in `tests/relay/runtime/test_shutdown.py`, review

## Decision

At launch `agent-budget` asks the tmux server in `TMUX`, once and for at most two seconds, how the Workspace names the pane: "Workspace 1 · Agent 3 (coder)". That label stays with the job and shows in the claim (a new `label` field; `agent`, `pane` and `tmux` keep their meaning), the status, the start and end lines, the scope's description (without the role) and the PC shutdown's list. Where no sure answer comes, the typed `--agent` name shows as before.

A job stopped for memory (an end with the unit's out-of-memory result, never a plain exit 137) gives one desktop notice saying who, which job, what it used and its limit. The last 32 such stops are kept in a private file of their own, shown by `agent-budget stops` and, for a day, in the status. The run records stay without names.

The same release sees through plain `env`, `taskset -c` and `nice` when it learns sizes: before, every job behind `env` in one folder shared one.

## Why

With ten agents in three workspaces, the names agents typed ("codex", "coder") did not say whose job had been stopped, and the desktop's own notice names nothing and says the device's memory is nearly full, also when one job only passed its own wall. The run records that could have told were mostly rotated out.

## Options considered

- **Chosen:** ask tmux at launch and freeze the answer. The pane and socket were already in the claim; the name is what the person sees on screen.
- **Rejected:** a relay reminder about a stopped job. All eight stops seen in a week were noticed by their agents within 18 seconds, so it would repeat what the agent knows. Build it if the history shows a stop its agent missed.
- **Rejected:** bigger walls, or a retry with more memory. In half of the cases the right answer was a smaller job.
- **Rejected:** names in GNOME's own notice, through a unit name and made-up `.desktop` files. By its source that works, but it fills the applications folder and the notice would still say that the device's memory is nearly full.
