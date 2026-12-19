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

A job of your own still running on #41:
```
The import is running.
PAIR-WAIT #41 40m
```
A PAIR-WAIT on the last line needs no --- above it.
