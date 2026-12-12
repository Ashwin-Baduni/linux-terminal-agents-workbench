---
name: research-before-lasting-fixes
description: Before settling the design of a lasting fix or a new piece of setup, look at how others solved the same problem and at the known bugs behind it; then build it, test it end to end, and report when it is done
metadata:
  type: feedback
---

Before you settle the design of a lasting fix or a new piece of setup, find out how other people solved the same problem and whether a known bug is behind it. Then build it, test it properly from end to end, and report once it is done, not halfway.

**Why:** a first idea for a lasting fix is often a patch on a symptom. Existing tools, upstream bug reports and the threads where others hit the same wall regularly change the whole design, and they show which workarounds have already proved themselves.

**How to apply:**
- Look for tools that already do it, upstream bug reports and their workarounds, and discussions of the same symptom. Say briefly what you found and what it changed in the design.
- Prefer a known, maintained solution over a new one, unless you can say why it does not fit.
- Test on the real system as well as in isolation, through the path a person actually uses.
- Report when the work is finished and checked: what was built, how it was tested, and what is still open.
- This is for designs meant to last. A cheap, reversible candidate fix is still tried directly first ([[quick-test-over-research]]).
