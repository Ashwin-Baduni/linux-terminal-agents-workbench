# Coder: examples

Four-agent relay, version 3 · written by the relay (v3/controls.py) · do not edit by hand

Left out of each example: your own thinking. Only the end of your turn is shown, exactly as typed, and what the relay then types into the other chat.

## Report a finished step

You type:

```
PAIR-REPLY #41
Created /proj/alpha.txt.
cat shows: hello
```

The auditor gets:

```
[coder → auditor · reply to your request #41]

Created /proj/alpha.txt.
cat shows: hello
```

#41 closes. Plain text alone does the same when nothing of yours is still running.

## Finish one request while a job for another still runs

You type:

```
PAIR-REPLY #41
The report is written. I checked all twelve rows.
---
PAIR-WAIT #43 35m
Training started and the first checkpoint passed.
```

The auditor gets the reply to #41; in 35 minutes the relay wakes you about #43:

```
[coder → auditor · reply to your request #41]

The report is written. I checked all twelve rows.
```

#41 closes; #43 stays yours. Plain text above PAIR-WAIT would only be progress, and PAIR-FYI never closes anything: a finished request needs PAIR-REPLY with its number.

## Ask the auditor something you need in order to finish

You type:

```
PAIR-REQUEST auditor
Which folder: /proj or /proj/data?
```

The auditor gets:

```
[coder → auditor · request #42 · a reply is expected]

Which folder: /proj or /proj/data?
```

Your step #41 stays open. The answer arrives headed "reply to your request #42".

## A long job of your own is running

You type:

```
Started the training in the background: about 40 minutes.
PAIR-WAIT #41 40m
```

The auditor gets your first line as progress; in 40 minutes the relay writes to you:

```
[relay → coder · your PAIR-WAIT is over]

Your PAIR-WAIT is over.

[relay → coder] Check #41. Finish with PAIR-REPLY #41, or use PAIR-WAIT #41 for the next useful check.
```

Wait as long as the job needs, not a few minutes at a time: a message from the auditor still reaches you at once. Never use PAIR-WAIT to wait for the auditor.

## Tell the human something

You type:

```
Created /proj/alpha.txt.
---
PAIR-NOTE
The tests are slow: four minutes a run.
```

The auditor gets the report; the note is saved for the human:

```
(two separate deliveries)
```

A line with only --- stands before every further part.

