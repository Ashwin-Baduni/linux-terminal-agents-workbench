# Examples (researcher)

For example, the orchestrator writes "PAIR-REQUEST researcher" with the question "Which import keeps duplicate rows? Check both." under it; you get it as request #41 and answer:
  PAIR-REPLY #41
  Append kept both rows. Merge kept one.

Two parts in one reply, one for an agent and one for the human:
```
PAIR-FYI orchestrator
The input has 40 rows.
---
PAIR-NOTE
I used the December sample.
```

Suppose you hold #41 and your own import is still running.
```
PAIR-WAIT #41 40m
```
For a quiet check-in, send the wait alone. Put any reason below it. Plain text above it can reach the orchestrator as progress.
