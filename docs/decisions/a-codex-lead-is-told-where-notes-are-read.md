# A Codex lead is told that notes are read from its final reply

- Status: accepted; adds to [rules-revision-11](rules-revision-11.md)
- Date: 2027-01-01
- Applies to: `FORWARDS` and `CODEX_NOTED` in `payload/agents/lib/wb_relay/protocol/teaching.py`, the brief and `files()` in `protocol/controls.py`, `freeze()` in `selection.py`
- Enforced by: `tests/relay/runtime/test_revision11.py`

## Decision

In the pair, the three and the four, an orchestrator whose configured agent is Codex reads one other sentence in its brief, with the same number of words: "It forwards only addressed parts of your final reply. Put important warnings and decisions there under PAIR-NOTE. Never call another agent yourself." In the copy of its first reference file that its relay keeps, the line on notes is replaced: "Use plain progress updates. The human may miss a direct alert. Save important warnings and decisions once under `PAIR-NOTE` in your next final reply, even if you sent an alert. Leave sensitive details out." Every other member's texts, and a Claude lead's, are unchanged.

## Why

Codex leads write many of their `PAIR-NOTE` parts in progress messages, which the relay does not read, so those never reach the person's notes (failure R250).

The shared reference folder serves leads of either kind, so these words go into each relay's own frozen copy. A relay with an OpenCode member has no such copy and reads the shared files, so its Codex lead has the brief's sentence only.

No new rules revision: words only, and a relay that is running keeps the texts of its release.

## Options considered

- **Chosen:** change the words.
- **Rejected:** reading notes out of progress messages. It would fill the notes with routine commentary and collect text the agent never addressed to anyone, also from turns the person started.
- **Rejected:** copying a Codex lead's direct messages to the person into the relay.
