---
name: plan-before-bigger-work
description: Work bigger than a quick fix starts from a written plan, scaled to its cost, that predicts each step's result, names what can go wrong and the turn for it, puts the cheapest test first and says when to stop and ask
metadata:
  type: feedback
---

Work bigger than a quick fix starts from a written plan, and the plan predicts. Each step says what you expect (a number and a range where there is one), what can go wrong, how that would show, and what you do then. The cheapest test that can decide goes first, and every long job has an early look and a rule that can stop it.

**Why:** a surprise found after hours of work is the most expensive kind. A written prediction makes a result checkable, a failure table turns most surprises into planned turns, and a plan with its own rules lets the agents who carry it out continue and change course without waiting for a person.

**How to apply:**
- Scale it to the cost: a few lines for a short job, a full plan for a run that takes hours. A quick fix needs no plan.
- A complete plan answers these, in whatever form fits the work: what the steps are; what you expect from each; what can go wrong, how it would show, whether it is caught before the cost is spent, and the fallback; which cheapest test goes first; when the work stops; and the short list of cases where the executors stop and ask. Everything else they decide themselves.
- Hunt failures on purpose: give the work bad inputs and check that it fails gracefully. Trace a fault to the step that causes it by changing one thing at a time.
- A cheap, safe and reversible candidate fix is tried for real rather than researched again ([[quick-test-over-research]]). A lasting design starts from how others solved the same problem and the known bugs ([[research-before-lasting-fixes]]).
- Roles: a planning agent researches, writes the plan and stops there; the person's approval of a plan is not an order for the planner to start. Executors follow the plan and turn by its rules instead of redesigning it. A big decision gets one challenge from a second agent before the plan settles it ([[debate-big-decisions]]).
- After the work: the forecast beside the result, what it changed, where the files are, and what was not proven. Numbers come from files a script wrote, never from memory.
- Earlier plans and results stay: [[keep-earlier-work]].
