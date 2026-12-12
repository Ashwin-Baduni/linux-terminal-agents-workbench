# Relay controls: what each agent may type, and what it gets

Four-agent relay, version 3 · written by the relay (v3/controls.py) · do not edit by hand

For the four-agent relay (orchestrator, researcher, auditor, coder). The relay's brief tells each agent its role and
points to its folder here, so an agent that has forgotten a rule in a long job can read it again. An agent opens only
its own folder:

| Role | Folder |
|---|---|
| Orchestrator | `orchestrator/` |
| Researcher | `researcher/` |
| Auditor | `auditor/` |
| Coder | `coder/` |

Each folder holds the same four files:

1. `1-who-you-are.md` · your role, who you can reach, who helps when something is stuck
2. `2-your-words.md` · the words you may use, each with when to use it and what the relay then does
3. `3-examples.md` · what you type and what the other agent gets, case by case
4. `4-when-the-relay-writes-to-you.md` · how to read the bracket on a message, what the relay's notes mean, common mistakes

These rules are version 3 of the four-agent relay. They apply to a relay whose brief names this folder; a two-agent
relay, or an older four-agent relay, follows its own brief.
