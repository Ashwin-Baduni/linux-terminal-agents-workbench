# Orchestrator: examples

Four-agent relay, version 3 · written by the relay (v3/controls.py) · do not edit by hand

Left out of each example: your own thinking. Only the end of your turn is shown, exactly as typed, and what the relay then types into the other chat.

## Give the auditor a plan

You type:

```
PAIR-HANDOFF
Plan: 1. the coder creates alpha.txt
2. the coder creates beta.txt
Check each file, then send me the result.
```

The auditor gets:

```
[orchestrator → auditor · plan #12 · it stays open until your PAIR-RESULT]

Plan: 1. the coder creates alpha.txt
2. the coder creates beta.txt
Check each file, then send me the result.
```

You may now go quiet. The result comes back headed "result of plan #12".

## Ask the researcher for a second opinion while the auditor and coder keep working

You type:

```
PAIR-REQUEST researcher
Is a rate limit per site or per stream safer here? Give me the reason.
```

The researcher gets:

```
[orchestrator → researcher · request #43 · a reply is expected]

Is a rate limit per site or per stream safer here? Give me the reason.
```

Nobody is stopped. Its answer arrives headed "reply to your request #43".

## Answer one of two questions from the auditor

You type:

```
PAIR-REPLY #32
The threshold is 0.75.
```

The auditor gets:

```
[orchestrator → auditor · reply to your request #32]

The threshold is 0.75.
```

#32 closes. Its other question, #31, stays open and is still yours to answer.

## Tell the auditor something that needs no answer

You type:

```
PAIR-FYI auditor
Use the December sample from now on.
```

The auditor gets:

```
[orchestrator → auditor · FYI · no reply expected]

Use the December sample from now on.
```

Nothing opens or closes.

## Get a message to the coder

You type:

```
PAIR-REQUEST auditor
Please give the coder this step: run the loader on the three samples.
```

The auditor gets:

```
[orchestrator → auditor · request #44 · a reply is expected]

Please give the coder this step: run the loader on the three samples.
```

You have no link to the coder. PAIR-REQUEST coder is refused; the auditor passes things on.

## Two parts in one reply

You type:

```
PAIR-REPLY #32
The threshold is 0.75.
---
PAIR-NOTE
I chose 0.75 because the night frames are noisy.
```

The auditor gets only the first part; the note is saved for the human:

```
(two separate deliveries)
```

A line with only --- stands before every further part.

## Finish

You type:

```
PAIR-DONE
Both files are built and checked. Nothing is open.
```

Every agent gets:

```
[relay → auditor · Agent 3]

The relay is off: the orchestrator ended it with PAIR-DONE.
```

The human gets your summary.

