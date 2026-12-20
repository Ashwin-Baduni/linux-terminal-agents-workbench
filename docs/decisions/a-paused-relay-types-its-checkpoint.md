# A paused relay types only the checkpoint it asked for

- Status: accepted
- Date: 2026-12-20
- Follows: [relay-protocol-4](relay-protocol-4.md) (pause and checkpoints), [relay-of-three](relay-of-three.md)
- Applies to: `payload/agents/lib/wb_relay/protocol/mail.py` (`select`, `eligible_paused`, `dispatch`), `payload/agents/lib/wb_relay/protocol/moves.py` (`compacted`, `cleared`)
- Enforced by: `tests/relay/protocol/test_paused.py`, `tests/relay/runtime/test_paused.py`, `tests/relay/runtime/test_codex.py` (the queue while paused), the sealed small Haiku trials with a pause, a compaction and a Resume in each shape, review

## Decision

While a relay is paused, the only thing it may type to a member is the checkpoint of the current pause, and that checkpoint goes out bare: its bracket and its body, with no count of waiting mail, no preface, no remark that an earlier pause was lifted, no compaction reminder and no footer. Those stay owed and ride on the first delivery after Resume.

- **Briefs wait.** A brief queued again by a compaction, a clear, a retry or a provider session coming back waits in the saved state. On Resume it is typed once, with what the member then holds, before ordinary work.
- **Repeats merge.** A member compacted twice gets one brief. A clear replaces a brief and restatements still waiting, so two clears give one brief and one restatement per open item.
- **Setup keeps its own path.** The brief of a member still being set up is typed while paused, as before; so are a failed handshake's repeats.
- **Every transport.** The rule is in the protocol's selection, so it holds for a paste and for Codex's queue alike. The legacy runtime types nothing while not running and is unchanged.
- **No new text.** Agents are sent the same texts as before; only which ones and when changes.

## Why

A relay paused for a person to work in peace still typed into the panes: a compaction during the pause queued a brief, and the brief went out with the earlier pause's remark and the count of waiting mail riding along. A pause the person asked for must leave the panes alone apart from the one checkpoint the relay announced.

## Options considered

- **Chosen:** filter what may be selected while paused, in the protocol, so every runtime and transport obeys it, and merge repeated briefs where they are queued.
- **Rejected:** dropping the briefs a compaction queues while paused. The member would come back without its brief.
- **Rejected:** a check in each transport. The Codex queue and the paste would each need it, and a third transport could miss it.

## Not in this decision

A Pause or Stop that arrives between a paste and its Enter does not yet veto the Enter. That needs the hold on a possible paste and comes with the paste guard in its own release.
