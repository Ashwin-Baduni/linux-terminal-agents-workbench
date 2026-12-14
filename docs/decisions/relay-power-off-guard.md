# A relay member's command to power the PC off is refused in code

- Status: accepted
- Date: 2026-12-14
- Applies to: `payload/workspace/lib/wb_workspace/processes.py` (`power_action`), `hooks.py` (`refuse_power_off`, `relay_member`, `running_relay`, `report_refusal`), `payload/agents/lib/wb_relay/legacy/runtime.py` (`handle`), `legacy/pair_text.py` (the refusal's words), `protocol/controls.py` (the reference entry "What the relay does itself")
- Enforced by: `PowerDecision`, `PowerGuard` and `RefusalLine` in `tests/relay/runtime/test_hooks.py`; `TextsForV403` in `tests/relay/protocol/test_controls.py`; relay failures R125 and R126, Workspace failures W21 and W22

## Decision

While its relay runs, a Claude member in a Workspace pane has a shell command refused before it runs when the command would power the PC off, restart or suspend it, log the person out, or switch the relay's PC shutdown on (`agent-pair shutdown on`, `--shutdown-when-done`). The refusal gives the agent the reason and the switch that does it. The relay's strip says, in fixed words, which role's pane had which of the five actions refused, never the command.

- Reading the setting, switching it off, cancelling a shutdown and asking for help stay allowed: they power nothing off.
- Which relay a pane belongs to: the pane's `@pair_dir`, then the launch environment's `AGENT_PAIR_DIR`, as the relay's own hook reads it. The relay must be there, under rules the hook knows, and not stopped; a folder with no `status.json` yet is a relay still starting.
- It holds for the pane's own agent, a helper it started (`agent_id`) and an agent started inside the pane, under every rule set the hook knows (a pair, four on versions 2 and 3, a pair and four on version 4).
- The guard fails open before its decision: an error while deciding or while reading the relay lets the call through. After the decision it stands firm: the refusal is printed and flushed before the relay is told, so an error while telling it changes nothing.
- The report is one more hook event in the relay's `events/` folder, so both of the runtime's loops read it, apply it before archiving it and set it aside when it cannot be applied. It changes no turn state.

## Why

Only a sentence in the brief stood between an agent and `shutdown`. A member that powers the PC off loses the other agents' work and skips the Workspace save; the person decides whether the PC goes off, and the relay then does it once no relay is still working. A prompt-and-harness audit (finding H4) asked for the rule in code.

## Options considered

- **Chosen:** a refusal in the Workspace's hook before a tool call. It already runs for every Claude in a Workspace pane, so it covers a member that joined from an open pane, the usual case.
- **Rejected:** a deny rule in the settings the relay passes at launch. It covers only agents the relay starts and gives no reason.
- **Rejected:** a permission question. Nobody answers it at night, and the relay would stall.
- **Rejected:** also refusing the helper-agent tool. It would refuse a helper the person asks a member for in a private turn; the sentence stays, and the relay still reports an agent started inside a member's pane.
- **Rejected:** leaving `agent-pair shutdown on` open. A member could then do through the relay what the guard refuses directly, recorded as the person's own choice.
- **Rejected:** version 4 only. Every version's brief already forbids the command, so no relay's rules change (relay standard, rule 6).
- **Rejected:** showing the command on the strip. A private turn's text could reach logs other members read (relay standard, rule 8).
- **Rejected:** a one-off live run with a tool-using agent. It would run outside the paid trial gate, whose ticket binds the launch options with tools off.

## Consequences

This guards against a forgetful agent and is never a sandbox. It does not see a script, a variable holding the command, `eval`, `xargs`, a heredoc fed to a shell, a timer or `ssh` to this machine. Codex has no hook before a tool call here and a joined Codex is only watched; OpenCode runs in its sandbox; a Claude outside a Workspace pane has no Workspace hook. Those rest on the brief's sentence alone. The refusal was verified offline only: no live run showed Claude Code honouring it. Its format is the documented one, and the same hook's other output has worked in real relays.

## How to check

`tests/run.py --changed` (the relay runtime suite holds the table and the hook); read `power_action` against the table in `tests/relay/runtime/test_hooks.py`.
