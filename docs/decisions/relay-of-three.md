# A relay of three: an orchestrator with a researcher and a coder

- Status: accepted; partly superseded by [relay-sizes-and-purpose](relay-sizes-and-purpose.md) (marked below)
- Date: 2026-12-19
- Applies to: `payload/agents/lib/wb_relay/protocol/topology.py` (`three`, `STARTABLE`), `teaching.py` (new: duty lines and examples per shape), `controls.py`, `registry.py`; `selection.py`, `dispatch.py`, `lifecycle.py` (`join_four_locked(shape=…)`), `cli.py` (`join --shape`), `legacy/settings.py`, `legacy/runtime.py`; `payload/workspace/menu.py`, `processes.py`, `pickers.py`; `scripts/build-relay-controls.py`, `scripts/build-relay-texts-doc.py`; `tools/trials/` (the `three` script)
- Enforced by: `tests/relay/protocol/test_three.py`, `tests/relay/protocol/test_topology.py`, `tests/relay/runtime/test_three.py`, `Version4Starts.test_three_agents*` in `tests/relay/selection/test_configs.py`, the three's rows in `tests/workspace/test_menu.py`, `test_the_three_script_passes_on_version_4` in `tests/qualification/test_harness.py`

## Decision

A third real shape between the pair and the four: an orchestrator with two members under it, a researcher and a coder, and no line between those two.

- **A star, with plans handed to the coder.** The orchestrator asks the researcher for evidence and the coder for changes. Requests are the default; work that should stay open until it is checked goes to the coder as a plan (`PAIR-HANDOFF`). *(Superseded on 2026-12-19 by [relay-sizes-and-purpose](relay-sizes-and-purpose.md): a plan is the normal way work reaches the coder, and requests are for questions and separate pieces.)* The coder holds plans and has nobody under it, so the plan rule of revision 3 (decision: rules-revision-3) lets its progress leave a plan open.
- **Words by place:** 14 for the orchestrator, 11 for the researcher, 12 for the coder (the eleven common ones and `PAIR-RESULT`). A message from one member to the other is held, with a repair that names the orchestrator as the way round.
- **The ladder:** a stalled item held by a member goes to it twice, then to the orchestrator, then to the person; one the orchestrator holds goes to it twice, then to the person.
- **Duty lines as data beside the tree** (`protocol/teaching.py`), for the three only; the pair and the four keep their words. The examples are a count on a sample for the research exchange *(superseded on 2026-12-19: the researcher is now asked something to weigh, and every shape's duty lines say what each role owes the others, decision: relay-sizes-and-purpose)* and a plan with its result for the coder; the brief of a member with nobody under it says nothing about giving work on.
- **One list of the shapes a person can start,** `topology.STARTABLE = ('pair', 'three', 'four')`. The Workspace keeps its own small list across the import boundary, and a test compares the two. The test tree is never startable.
- **Version 4 only, revision 3 only.** A three under the legacy relay is refused before anything changes, naming `--protocol 4`.
- **Started by joining three running agents,** `agent-pair join --shape three --orchestrator-pane P --researcher-pane P --coder-pane P`, or the Workspace's "Pair three agents", one role per step. The shape is always named and never guessed from the roles.
- **A small Haiku trial script, `three`:** a private marker question to the orchestrator, a number from the researcher in a numbered reply, a plan to the coder on that number, its numbered result, and the checked value in `PAIR-DONE`. About 10 replies are planned, with a ceiling of 15.

## Not built in v4.1

These are named in plan 2 and are left for a later release. Each is recorded in `SUMMARY.md`.

- **Starting by launching:** new agents for the three (`start --shape three`, `join --shape three --researcher codex`) and mixed starts are refused with "starting one is not built yet". Only a join of three running agents works.
- **Undo for the group** goes no further than the join's existing undo.
- **Reopen** has no read-only pre-check yet that tells a launch that never started from a chat that cannot be identified.
- **A member busy at the start:** there is no proof of the turn boundary, and private input is not filtered at the hook. v4.0.9's behaviour stays: the brief waits, and the relay names the member once.
- **The conformance engines** do not run the three yet.
- **The trial checker** has no cross-recipient cause proofs for the three beyond the existing bind and identity checks.

## Rejected

- **No plans in the three (plan 1).** The coder's checked work needs an item that stays open until it is checked.
- **A link between the researcher and the coder, or a chain through the researcher.**
- **Every file reading the tree (plan 1).** That would pull the protocol across an import boundary that exists on purpose.
- **Guessing the shape from the roles named.**

## Pair, three and four

Behaviour every shape shares is tested in the same test for each shape. The pair keeps its requests, the four its auditor route, and the three its two direct lines and its direct plan.
