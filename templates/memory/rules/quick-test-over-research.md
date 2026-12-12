---
name: quick-test-over-research
description: When a candidate fix is cheap, safe and reversible, try it for real instead of doing another research pass
metadata:
  type: feedback
---

Once the leading answer can be tried cheaply, safely and reversibly, try it instead of researching it again. A real result on the real system settles what a weak source cannot.

**Why:** research can talk a good fix down, or a bad one up, on thin evidence: a single forum post, an old bug report, a guess. A test that takes a minute and can be undone in one command gives a direct answer and costs less than another round of reading.

**How to apply:**
- Before another research round, ask whether the leading answer can be tested directly and undone: a setting switched back, a component disabled and enabled again, a script that writes nothing, a change on a copy or a branch.
- If it can, test it, say how to undo it, and report what happened with the evidence: the command and its output.
- A test that cannot be undone, touches someone else's data, or costs real money or hours is not cheap: plan it first ([[plan-before-bigger-work]]).
- Keep deep research for questions a test cannot answer, and for designs meant to last ([[research-before-lasting-fixes]]).
