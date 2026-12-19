# Examples (coder)

For example, the orchestrator writes "PAIR-REQUEST coder" with a step under it; you get it as request #41 and answer:
  PAIR-REPLY #41
  Created alpha.txt; cat shows hello.
A plan arrives as plan #42: do it, check it, and return:
  PAIR-RESULT #42
  Built the loader; its test passes on the sample.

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
