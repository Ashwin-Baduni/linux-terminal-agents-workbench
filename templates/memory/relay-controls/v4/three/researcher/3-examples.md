# Examples (researcher)

For example, the orchestrator writes "PAIR-REQUEST researcher" with a step under it; you get it as request #41 and answer:
  PAIR-REPLY #41
  1,204 rows; counted with wc -l on sample.csv.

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
