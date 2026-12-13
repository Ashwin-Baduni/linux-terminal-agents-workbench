# Examples (orchestrator)

For example, you write:
  PAIR-REQUEST researcher
  Count the rows in the sample.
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

A job of your own still running on #41:
```
The import is running.
PAIR-WAIT #41 40m
```
A PAIR-WAIT on the last line needs no --- above it.
