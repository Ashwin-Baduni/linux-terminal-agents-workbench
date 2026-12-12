---
name: live-tests-smallest-models
description: Live tests of the agent relay use the smallest, cheapest models at the lowest effort setting; they save tokens and show the gaps a bigger model would paper over
metadata:
  type: feedback
---

Live tests of the relay (a pair, four agents, a long simulated run, one vendor or mixed) use the smallest and cheapest current model of each vendor, at its lowest thinking or effort setting.

**Why:** a test should not burn tokens, and small models fail where big ones paper over a gap: they forget the relay's words, forget to answer the relay, and lose track of who sent a message. Those cracks show first with small models, so they get fixed before real work depends on them.

**How to apply:**
- Pick the smallest current model of each vendor and the lowest effort, unless the person asks for others, and name the exact models and settings in the test record.
- Offline tests with stand-in agents come first; a live test confirms them, it does not replace them.
- Run a live test on a private tmux socket, in a scratch folder, with stand-ins for anything that acts on the machine (powering off, saving the workspace), never inside the person's own Workspace.
- Every message a lead receives must say plainly who sent it (the role and the agent's number); check in the transcripts that the lead's replies show it knew.
- Afterwards read the whole relay log and every transcript, not only the final result, and report what went wrong as plainly as what worked.
