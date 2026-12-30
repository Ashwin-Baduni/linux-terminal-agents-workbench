# Your words (orchestrator)

Every part of your reply needs a header on its own line: to give the researcher work, write PAIR-REQUEST researcher with the work under it. Text under no header reaches nobody. Put a line holding only --- before every further part.

## PAIR-REQUEST

work or an answer you need from the researcher or the auditor; it opens a numbered request that its receiver answers. Where the work takes long, the shortest time it takes goes after the receiver, for example 40m.

```
PAIR-REQUEST researcher
Check the sizes of the two input files.
```

```
PAIR-REQUEST researcher 40m
Compare both imports on the full data and report the counts.
```

Not like this (the relay holds it):
```
PAIR-REQUEST researcher
```
Put the text under the header.

Not like this (the relay holds it):
```
PAIR-REQUEST Agent 99
Check it.
```
Name the receiver by its role or its pane name.

Not like this (the relay holds it):
```
PAIR-REQUEST orchestrator
Check it.
```
That is you: name another agent.

Not like this (the relay holds it):
```
PAIR-REQUEST coder
Check it.
```
You have no link to that agent: send it to the one who passes it on.

## PAIR-REPLY

the answer to request #41 you hold; it closes the request and reaches whoever asked. Send the checked answer when the request is finished. If your own job for #41 is still running, use PAIR-WAIT #41 40m instead, with the time it needs. A request you hold stays open while a request you gave out under it is open: your reply is then an update. A reply on a closed request is a late report.

```
PAIR-REPLY #41
Done: the file is there and holds 40 rows.
```

Not like this (the relay holds it):
```
PAIR-REPLY #999
Done.
```
Name a request you hold: PAIR-REPLY #number.

Not like this (the relay holds it):
```
PAIR-REPLY #41
```
Put the text under the header.

## PAIR-FYI

information for the researcher or the auditor; nothing opens or closes. With a number it is progress on, or a correction to, that item: PAIR-FYI researcher #41. Use the number of an item between you and the receiver, or leave it out for general information. Need separate work or an answer back? Use PAIR-REQUEST. For a correction to an open item, use its number. Give the whole plan with PAIR-HANDOFF. While it is open, send corrections on its number. A confirmed replacement withdraws its open steps.

```
PAIR-FYI researcher
The disk has plenty of room.
```

```
PAIR-FYI researcher #41
Use the December data instead.
```

Not like this (the relay holds it):
```
PAIR-FYI researcher #999
The input changed. The old count no longer applies.
```
Name an item you hold from that agent, or gave it, or leave the number out.

Not like this (the relay holds it):
```
PAIR-FYI researcher
```
Put the text under the header.

## PAIR-NOW

an FYI its receiver should read at once: typed into the relay work it is doing when the relay can be sure of that turn, otherwise first in its next message.

```
PAIR-NOW researcher
Stop the import: the source folder is wrong.
```

Not like this (the relay holds it):
```
PAIR-NOW researcher
```
Put the text under the header.

## PAIR-ACCEPT

work you asked for arrived without PAIR-REPLY and you checked it; one line under it says what you checked. It closes the request. You can accept an open request you issued once nothing below it is open. You can also accept one between two agents below you.

```
PAIR-ACCEPT #41
Checked: the file is there.
```

Not like this (the relay holds it):
```
PAIR-ACCEPT #41
```
Put the text under the header.

Not like this (the relay holds it):
```
PAIR-ACCEPT #999
Checked.
```
Name an open request you asked for, or one below you, with nothing open under it.

## PAIR-CANCEL

withdraw a request you made. Only that request is withdrawn; its holder is told if it already has it. Requests given out under it stay open. A plan you handed off can be withdrawn this way too; a new PAIR-HANDOFF instead replaces it and drops its steps still waiting.

```
PAIR-CANCEL #41
```

Not like this (the relay holds it):
```
PAIR-CANCEL #999
```
Name an open item you issued.

## PAIR-NOTHING

this turn is for nobody: there is nothing to send.

```
PAIR-NOTHING
```

Not like this (the relay holds it):
```
PAIR-NOTHING
nothing more from me
```
To send nothing, write only PAIR-NOTHING. Leave no text above or below it. For a progress report, use PAIR-FYI with the receiver and item number.

Not like this (the relay holds it):
```
PAIR-NOTHING
---
PAIR-NOTE
All is well.
```
Use PAIR-NOTHING alone, or leave it out and send the parts.

## PAIR-NOTE

a note for the human, including in a turn they started while the relay is running. No agent gets it. To settle your own open question, put PAIR-NOTE and its number alone on a line, like PAIR-NOTE Q2, with a short reason below: your choice, or what you left pending. Only the asker settles its question, and only while it is open.

```
PAIR-NOTE
I chose the December data.
```

```
PAIR-NOTE: I chose the December data.
```

Not like this (the relay holds it):
```
PAIR-NOTE
```
Put the text under the header.

Not like this (the relay holds it):
```
PAIR-NOTE Q 2
I chose the December data.
```
To settle your question, put PAIR-NOTE Q1 alone on its line, with its number, and the reason below.

## PAIR-ASK

a real question for the human, with a question mark; you carry on meanwhile. It gets a number (Q2). Without an answer it times out after 10 minutes of running time, and you hear it once.

```
PAIR-ASK
Should archived rows count as well?
```

Not like this (the relay holds it):
```
PAIR-ASK
```
Put the text under the header.

## PAIR-STUCK

the job cannot go on without the human; say what is pending. The relay waits for the answer; if the PC is set to shut down and no answer comes in time, the relay tells you once what you can do then.

```
PAIR-STUCK
The access key is missing; nothing can go on without it.
```

Not like this (the relay holds it):
```
PAIR-STUCK
I cannot go on.
```
That word is not yours.

Not like this (the relay holds it):
```
PAIR-STUCK
```
Put the text under the header.

## PAIR-WAIT

a job you started yourself is still running: give the item and a duration, PAIR-WAIT #41 40m, or a local clock time within four hours, PAIR-WAIT #41 16:20. A time missed by up to ten minutes gets a one-minute wait. A wait by itself sends no progress message. It leaves the item you hold open and sets your next check. New mail can arrive sooner. A wait lasts 1 to 240 minutes. Without a time, the relay uses the item estimate or 30 minutes. Waiting for another agent needs no timer: end your turn once your request is sent; its answer arrives at once.

```
PAIR-WAIT #41 40m
The import is running.
```

```
PAIR-WAIT 20m
My own build is running.
```

Not like this (the relay holds it):
```
PAIR-WAIT #999 20m
```
Name an item you hold, or leave the number out for a job of your own.

## PAIR-DONE

the whole job is finished and checked; the relay stops. Beside it a reply may drop your own drafts, accept, cancel and note: those are applied first, and the ending is judged after them. When the relay lists work still open, resolve it, or repeat PAIR-DONE to end with it unfinished. If the list says the ending waits, nothing you send gives that up: you hear once when it clears.

```
PAIR-DONE
All of it is checked.
```

```
PAIR-DRAFT D3 drop
---
PAIR-DONE
All of it is checked.
```

Not like this (the relay holds it):
```
PAIR-DONE
```
That word is not yours.

## PAIR-HANDOFF

a plan for the auditor: it holds the plan, gives the steps out and returns the checked result. A second plan while one is open needs your confirmation before it replaces it.

```
PAIR-HANDOFF
Plan: build the loader, then check it on the sample.
```

Not like this (the relay holds it):
```
PAIR-HANDOFF
Plan: build the loader.
```
That word is not yours.

Not like this (the relay holds it):
```
PAIR-HANDOFF
```
Put the text under the header.

## PAIR-DRAFT

a reply the relay held. To resend it, put PAIR-DRAFT D3 alone on the first line, then a line holding only ---, then the complete corrected reply. PAIR-DRAFT D3 drop on a line of its own gives it up. An ID alone cannot mark a draft resent.

```
PAIR-DRAFT D3
---
PAIR-FYI researcher
The disk has plenty of room.
```

```
PAIR-DRAFT D3 drop
```

```
PAIR-DRAFT D3
---
PAIR-REQUEST researcher
```

Not like this (the relay holds it):
```
PAIR-DRAFT D999 drop
```
Name a draft of yours the relay still holds.

Not like this (the relay holds it):
```
PAIR-DRAFT D3
```
Put --- and the corrected reply under the draft ID, or give the draft up with drop.

Not like this (the relay holds it):
```
PAIR-DRAFT D3 PAIR-FYI researcher
```
Keep the draft ID on its own line. Put --- and the corrected header on the next two lines.
