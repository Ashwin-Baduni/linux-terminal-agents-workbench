# Mail that waits for a member is counted for the person

- Status: accepted
- Date: 2026-12-20
- Follows: [plain-and-true-views](plain-and-true-views.md)
- Applies to: `payload/agents/lib/wb_relay/protocol/mail.py` (`waiting`), `payload/agents/lib/wb_relay/runtime/status.py` (`mail_waiting`), `payload/workspace/menu.py` (`waiting_lines`)
- Enforced by: `tests/relay/runtime/test_waiting_mail.py`, `tests/workspace/test_menu.py`, review

## Decision

The status record of a version 4 relay gains `mail_waiting`: for each member with mail waiting, how many messages from a member or the person are queued for it, how many of those wait for Resume, how many were typed but have not started a turn, which kinds they are, and why they wait (its turn in progress, the person's turn in progress, being typed, paused until Resume, the agent starting or not running, next to be typed). The relay's controls menu shows one line per member, for example "1 reply waiting for the orchestrator · turn in progress".

- A message counts once, in one of the two counts.
- Mail that cannot be sent yet is left out: a request or plan whose work was withdrawn or closed, and a relay remark not yet due. The relay's own notes and briefs are not counted.
- The count is read without changing anything, never through the selection that drops withdrawn mail.
- It clears when the mail is typed and taken up, withdrawn or cancelled.
- No message text, no new delivery and no strip line.
- What the agents read, `agent-pair status`, does not change in this release, because it is agent text. An older relay writes no such field, and the menu then shows nothing for it.

## Why

A status that said "0 requests open" while an answer waited more than a minute and a half behind a turn the person had started gave the person no way to see why nothing moved.

## Options considered

- **Chosen:** counts and a reason in the status record and the menu.
- **Rejected:** a strip line each time mail waits. The strip scrolls, and a waiting reason that repeats would crowd it.
- **Rejected:** adding the count to `agent-pair status` now. Agents read that text, so it waits for a release that changes agent text.

A paste whose submission is in doubt is counted apart once the paste guard exists, in its own release.
