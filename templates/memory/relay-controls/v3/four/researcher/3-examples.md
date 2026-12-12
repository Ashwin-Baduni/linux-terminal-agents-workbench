# Researcher: examples

Four-agent relay, version 3 · written by the relay (v3/controls.py) · do not edit by hand

Left out of each example: your own thinking. Only the end of your turn is shown, exactly as typed, and what the relay then types into the other chat.

## Answer the orchestrator

You type:

```
PAIR-REPLY #43
Per site is safer: one busy stream cannot starve the others. Source: the vendor guide, section 4.
```

The orchestrator gets:

```
[researcher → orchestrator · reply to your request #43]

Per site is safer: one busy stream cannot starve the others. Source: the vendor guide, section 4.
```

#43 closes. Plain text alone does the same when nothing of yours is still running.

## Ask the orchestrator something you need in order to finish

You type:

```
PAIR-REQUEST orchestrator
Do you mean the limit in the loader or in the uploader?
```

The orchestrator gets:

```
[researcher → orchestrator · request #44 · a reply is expected]

Do you mean the limit in the loader or in the uploader?
```

Your job #43 stays open. The answer arrives headed "reply to your request #44".

## A long job of your own is running

You type:

```
The download is running; first findings: the limit is documented per site.
PAIR-WAIT #43 30m
```

The orchestrator gets your first line as progress; in 30 minutes the relay writes to you:

```
[relay → researcher · your PAIR-WAIT is over]

Your PAIR-WAIT is over.

[relay → researcher] Check #43. Finish with PAIR-REPLY #43, or use PAIR-WAIT #43 for the next useful check.
```

Wait as long as the job needs. Never use PAIR-WAIT to wait for the orchestrator.

