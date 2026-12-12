---
name: plan-before-bigger-work
description: Work bigger than a quick fix starts from a written plan with steps, the expected result of each, what can go wrong and how it would show, the fallback, the cheapest test first and stop rules
metadata:
  type: feedback
---

Work bigger than a quick fix starts from a written plan, and the plan predicts. Each step says what you expect (a number and a range where there is one), what can go wrong, how that would show, and what you do then. The cheapest test that can decide goes first, and every long job has an early look and a rule that can stop it.

**Why:** a surprise found after hours of work is the most expensive kind. A written prediction makes a result checkable, a failure table turns most surprises into planned turns, and a plan with its own rules lets the agents who carry it out continue and change course without waiting for a person.

**How to apply:**
- Scale it to the cost: a few lines for a short job, a full plan for a run that takes hours.
- A plan holds: the steps; the expected result of each; a table of what can go wrong, how it would show, whether it is caught before the cost is spent, and the fallback; the cheapest test first; stop rules; and the short list of cases where the executors stop and ask.
- Hunt failures on purpose: give the work bad inputs and check that it fails gracefully. Trace a fault to the step that causes it by changing one thing at a time.
- A cheap, safe and reversible candidate fix is tried for real rather than researched again. For a lasting design, first look at how others solved the same problem and for known bugs; then build it, test it end to end, and report when it is done, not halfway.
- Roles: a planning agent researches, writes the plan and stops there; the person's approval of a plan is not an order for the planner to start. Executors follow the plan and turn by its rules instead of redesigning it. For a big decision two agents research apart, write their forecasts down before the test, and check each other's numbers.
- After the work: the forecast beside the result, what it changed, where the files are, and what was not proven. Numbers come from files a script wrote, never from memory.
- Earlier plans and results stay: [[keep-earlier-work]].
