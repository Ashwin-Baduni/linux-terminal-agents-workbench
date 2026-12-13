# Examples (auditor)

For example, you write:
  PAIR-REQUEST coder
  Create alpha.txt and show its content.
The coder gets it as request #41 and answers:
  PAIR-REPLY #41
  Created alpha.txt; cat shows hello.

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
