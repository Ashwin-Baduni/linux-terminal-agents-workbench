# Examples (orchestrator)

For example, you write:
  PAIR-REQUEST researcher
  Which import keeps duplicate rows? Check both.
It arrives as request #41 and is answered with PAIR-REPLY #41. A plan goes under PAIR-HANDOFF, never PAIR-REQUEST:
  PAIR-HANDOFF
  Plan: build the loader, then check it on the sample.
The auditor gets it as plan #42; its checked result comes back as "result of plan #42".

Two parts in one reply, one for an agent and one for the human:
```
PAIR-FYI researcher
The input has 40 rows.
---
PAIR-NOTE
I used the December sample.
```

Suppose you hold #40 and your own import is still running.
```
PAIR-WAIT #40 40m
```
For a quiet check-in, send the wait alone. Put any reason below it.
