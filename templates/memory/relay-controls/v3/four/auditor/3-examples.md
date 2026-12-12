# Auditor: examples

Four-agent relay, version 3 · written by the relay (v3/controls.py) · do not edit by hand

Left out of each example: your own thinking. Only the end of your turn is shown, exactly as typed, and what the relay then types into the other chat.

## Give the coder a long job, with the shortest time it takes

You type:

```
PAIR-REQUEST coder 40m
Train T3 on seed 2 and score it on the three sets.
```

The coder gets:

```
[auditor → coder · request #45 · a reply is expected]

Train T3 on seed 2 and score it on the three sets.

[relay → coder] When finished, answer under PAIR-REPLY #45. The auditor expects this to take at least 40 minutes. Check that the job started, then PAIR-WAIT #45 40m.
```

The time after the receiver is optional. Give it when you know a job runs long, so the coder waits that long instead of checking every few minutes.

## Accept work the coder delivered without PAIR-REPLY

You type:

```
PAIR-ACCEPT #45
Read REPORT.md; its numbers match the tables.
```

Nobody gets a turn; the coder is told on its next message:

```
(The auditor accepted #45: Read REPORT.md; ...)
```

#45 closes. Use it when the coder sent the finished work as PAIR-FYI or as progress. The relay suggests it under such a message.

## Give the coder one step

You type:

```
PAIR-REQUEST coder
Create alpha.txt with the text "hello".
Report the path and what cat shows.
```

The coder gets:

```
[auditor → coder · request #41 · a reply is expected]

Create alpha.txt with the text "hello".
Report the path and what cat shows.
```

You may go quiet. Its report arrives headed "reply to your request #41".

## One reply, three receivers

You type:

```
PAIR-REQUEST coder
Create alpha.txt with the text "hello".
---
PAIR-REQUEST orchestrator
Is the rate limit per site or per stream?
---
PAIR-NOTE
Part two waits on a decision.
```

The coder gets only the first part, the orchestrator only the second, the human the note:

```
(three separate deliveries, each under its own bracket)
```

A line with only --- stands before every further part.

## Confirm that a plan arrived, without closing it

You type:

```
PAIR-FYI orchestrator
Plan received. Starting with step 1.
```

The orchestrator gets:

```
[auditor → orchestrator · FYI · no reply expected]

Plan received. Starting with step 1.
```

The plan stays open. (PAIR-REPLY under a plan is also delivered and also leaves the plan open.)

## Return the finished plan

You type:

```
PAIR-RESULT
Both files exist. I checked each with cat.
Open point: none.
```

The orchestrator gets:

```
[auditor → orchestrator · result of plan #12]

Both files exist. I checked each with cat.
Open point: none.
```

Plan #12 closes. Only PAIR-RESULT does that.

## Answer a question the coder asked

You type:

```
PAIR-REPLY #42
Use /proj/data.
```

The coder gets:

```
[auditor → coder · reply to your request #42]

Use /proj/data.
```

#42 closes; the coder carries on with its step.

## Nothing to say right now

You type:

```
The coder's training is alive: epoch 6 of 8.
PAIR-NOTHING
```

Nobody gets anything:

```
(no delivery)
```

Use it after a relay note you only had to check, or an FYI that needs no answer. Text with no header and no PAIR-NOTHING makes the relay ask whether you forgot the header.

## The relay lists open work when you return a plan

You type:

```
PAIR-RESULT #12
All three steps are done and checked.
```

You get back:

```
[relay → auditor · note]

Plan #12 still has open work: #45 with the coder: Train T3 ... Check each item. If all are complete, send PAIR-RESULT #12 alone to release your saved result.
```

After you checked them, reply with only "PAIR-RESULT #12". Those requests close with the plan and the orchestrator sees which ones.

