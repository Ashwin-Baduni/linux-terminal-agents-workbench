# The relay

`agent-pair` joins visible, long-lived agents in their own panes and passes work between them, as a pair (orchestrator and coder) or as four (orchestrator, researcher, auditor, coder). It is one relay with two shapes, so a longer route is still the same relay. Decision: [one-relay-two-shapes](../decisions/one-relay-two-shapes.md).

What the relay is for decides every change. Each model runs as its own visible agent with its own memory, so tokens are spent only by the model that should spend them. The person can type to any agent at any time. There is one leader and one direction at a time. It is not a swarm and not background helpers.

## Rules (pass or fail)

1. **Both shapes in one change.** A change to relay behaviour reaches the pair and the four agents in the same commit. That includes words, waits, alarms, briefs and prompts, robustness, the strip, controls, colours, reopen and shutdown. Pass: the new behaviour has a test for each shape, and both are green. For version 4, the behaviour's test loops over both shapes in the same test, because a conformance scenario is written for one shape (`tests/run.py conformance`, and the table below). For the legacy rules it means a test in the pair's suite (`tests/run.py relay`) and one in the four agents' suites (`tests/run.py four`).
2. **A one-shape behaviour is a named exception.** Some behaviour cannot apply to two agents, such as the auditor's plan result. It needs a decision record, and its test names that record (a comment `decision: <slug>` today; a `one_shape` mark once the conformance suite provides one). Review fails a relay behaviour tested for one shape without such a record.
3. **Every relay plan has a "Pair and four" section.** It says what each shape gets and which tests cover each. Review fails a relay plan without it.
4. **Shared parts stay shared.** Delivery, hooks, Codex watching, the strip, controls, numbering, shutdown and reopen serve both shapes from one program; a change never splits one of them by shape. The legacy routing rules are still two (the pair's and the four agents'), with different control words for some of the same things ([failure-modes/relay.md](../failure-modes/relay.md), R2). A change must not widen that gap: a new word or rule is added for both shapes, or recorded as an exception (rule 2). Version 4 has one set of rules and one word table for both shapes, run by one adapter over the shared runtime ([relay-protocol-4](../decisions/relay-protocol-4.md), [route4-over-shared-runtime](../decisions/route4-over-shared-runtime.md)).
5. **Running relays keep working through an install.** Hooks start the installed `agent-pair` fresh for every event, while a running relay process keeps the code it started with. A change is **relay-compatible** when the new file reads the running relay's `config.json`, `status.json` and journal and acts as before for it (the `rules` and `protocol` numbers say which rules a relay follows). The commit says `Relay-compatible: yes` or `no`. Install a `no` change only when no relay is running.
6. **Old relays keep their rules.** A changed rule takes a new `rules` or `protocol` number (for version 4, the revision `v4_rules`; decision: relay-finish-v4-0-6); a relay started earlier keeps its number. When no relay can still be on the old number, retire its code in a change of its own.
7. **Agents stay visible and alone in their pane.** The relay never starts hidden agents, and briefs tell agents never to start another agent or shut down the computer. Only the pane's own agent may speak for that pane; another process inside it is ignored and reported once. A shell command from a Claude member in a Workspace pane that would power the PC off, restart or suspend it, log the person out or switch the relay's PC shutdown on is refused in code while its relay runs, and the strip says so without the command (decision: relay-power-off-guard). A Codex or OpenCode member, a Claude outside a Workspace pane, and a command hidden in a script, a variable or `eval` rest on the brief's sentence alone.
8. **What the person types stays with them.** Answers to the person are not forwarded unless the agent asks for it (`PAIR-SEND` under the legacy pair's rules; in version 4, only the parts the agent addresses on purpose, such as `PAIR-FYI`). A private turn is never quoted to another agent.
9. **Briefs explain the mechanics, not how to work.** They stay short (word limits are tested). Every message has its own sender bracket. A delivery ends with one relay line when a next step helps, longer for small models; the setup and a notice that stands alone have none. A relay line names only moves the relay accepts from its reader (decision: relay-texts-v4-0-4).
10. **Checks are gentle.** The relay notes, asks and nudges before it pauses, and it never kills an agent's work for taking time. Background work gets check-ins, not kill timeouts.
11. **Inputs are applied before they are consumed.** A hook event or a click is archived only after it was applied; one that fails goes to `failed/` and is reported once.
12. **Every strip line uses the palette** (see [colours-and-ui.md](colours-and-ui.md)): the time in blue first, then the roles in their colours and the words in white, with particulars after a dot in grey.

## Tests for a relay change

| Layer | What | When |
|---|---|---|
| Rules | The policy with a fake clock: the words, requests, waits, ladders, journal. Runs in milliseconds, for both shapes. Version 4's protocol: `tests/run.py protocol`. | Every change |
| Conformance | Scenarios written by hand from the design, never from the code, run on every engine that reads their words (`tests/run.py conformance`). Version 4 runs every scenario written in its words through the protocol behind a stand-in runtime (the pair, the four and the synthetic `lead-worker-checker`) and through the real runtime, `Route4` (the pair and the four). Each scenario is written for one shape; nothing forces its twin for the other, so a new behaviour test loops over both shapes in the same test. The legacy pair and four run their own. `DEFERRED` is empty: every scenario has an engine. | Every behaviour change |
| Safety | Inputs applied before consumed, crash points, reopen. Version 4's runtime: `tests/run.py relay-runtime`. | Changes to the runtime |
| Live | Real agents on a private tmux socket in a scratch folder, using the smallest models at the lowest effort: they forget words and confuse senders first. Both shapes, mixed vendors. The qualification trial before a default switch is the exception: Claude Haiku 5.5 at low effort in every role, run by the integration owner ([trials-haiku-only](../decisions/trials-haiku-only.md)). | Before switching a new rule on for new relays |

For a relay change run `tests/run.py relay four safety conformance legacy-split`, and for version 4 also `protocol relay-runtime selection`.

## Before you change the relay

- Read [failure-modes/relay.md](../failure-modes/relay.md); add a row for any new way to fail.
- Check whether the behaviour exists in the other shape, and write it into the plan's "Pair and four" section.
- Decide whether the change is relay-compatible (rule 5) before you write it.
- After the change, update `docs/workspace.md` (what a person sees), the strip sample (`agent-pair colours`) and the README relay demo when it shows the change.
