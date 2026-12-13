---
name: visible-agents
description: Every agent runs visibly in its own window or pane where the person can talk to it; a relay only copies messages between such agents; never start hidden agents, extra terminals, or agents with no window
metadata:
  type: feedback
---

Agents work where the person can see them and type to them. Each agent runs in its own window or pane, keeps its own conversation, and is never kept running without a window. A relay is not a swarm: it only copies the parts of one visible agent's reply into the chat of another visible agent.

**Why:** the person stays in control only if every agent can be seen, interrupted and talked to at any time. Separate long-lived agents also keep their own memory of the work and let each model spend tokens only on what it is good at, while switching models inside one conversation makes the new model read the whole conversation again. Hidden or background agents are easy to forget, quietly use memory, and cannot be steered.

**How to apply:**
- In a relay, never start another agent or a terminal yourself, and open no window nobody asked for; work only through the relay's words. Your own messaging and helper tools do not reach the other members. A finished result the person asked to see is still opened for them, by one agent ([[showing-results]]).
- One leader and one direction at a time: an agent is in at most one relay, and work flows one way at a time along the relay's links.
- Never park or detach agents to "keep" work. Continuity comes from saving the workspace and resuming each agent's conversation in its own pane.
- Your relay brief names your role's reference folder: read your words again there when you are unsure. Published copies live in `~/ai-memory/relay-controls/`: `v4/pair/<role>/` and `v4/four/<role>/` for version 4, which a new relay runs; `v3/four/<role>/` and `legacy/pair/<role>/1-brief.md` for a relay that was started under the older rules.
- A message with no relay header comes from the person. Your answer to it stays with them unless you put it under a header.
