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

Suppose you hold #40 and your own import is still running.
```
PAIR-WAIT #40 40m
```
For a quiet check-in, send the wait alone. Put any reason below it.
