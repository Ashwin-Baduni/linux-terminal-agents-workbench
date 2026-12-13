# Your words (auditor)

Every part of your reply needs a header on its own line: to give the coder work, write PAIR-REQUEST coder with the work under it. Text under no header reaches nobody. Put a line holding only --- before every further part.

## PAIR-REQUEST

work or an answer you need from orchestrator; it opens a numbered request that orchestrator answers. For a long job, put the shortest time it takes after the receiver: PAIR-REQUEST orchestrator 40m.

```
PAIR-REQUEST orchestrator
Check the sizes of the two input files.
```

```
PAIR-REQUEST orchestrator 40m
Run the full import and report the counts.
```

Not like this (the relay holds it):
```
PAIR-REQUEST orchestrator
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
PAIR-REQUEST auditor
Check it.
```
That is you: name another agent.

Not like this (the relay holds it):
```
PAIR-REQUEST researcher
Check it.
```
You have no link to that agent: send it to the one who passes it on.

## PAIR-REPLY

the answer to request 41 you hold; it closes the request and reaches whoever asked.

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

information for orchestrator; nothing opens or closes. With a number it is progress on, or a correction to, that item: PAIR-FYI orchestrator #41.

```
PAIR-FYI orchestrator
The disk has plenty of room.
```

```
PAIR-FYI orchestrator #41
Half done.
```

```
PAIR-FYI coder #41
Use the December data instead.
```

Not like this (the relay holds it):
```
PAIR-FYI orchestrator #999
Half done.
```
Name an item you hold from that agent, or gave it, or leave the number out.

Not like this (the relay holds it):
```
PAIR-FYI orchestrator
```
Put the text under the header.

## PAIR-NOW

an FYI orchestrator should read at once: typed into the relay work it is doing when the relay can be sure of that turn, otherwise first in its next message.

```
PAIR-NOW orchestrator
Stop the import: the source folder is wrong.
```

Not like this (the relay holds it):
```
PAIR-NOW orchestrator
```
Put the text under the header.

## PAIR-ACCEPT

work you asked for arrived without PAIR-REPLY and you checked it; one line under it says what you checked. It closes the request.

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

withdraw a request you made. Only that request is withdrawn; its holder is told if it already has it.

```
PAIR-CANCEL #41
```

Not like this (the relay holds it):
```
PAIR-CANCEL #999
```
Name a request you made that is still open.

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
PAIR-NOTHING takes no text: put a remark above it, or send the text under its header.

Not like this (the relay holds it):
```
PAIR-NOTHING
---
PAIR-NOTE
All is well.
```
Use PAIR-NOTHING alone, or leave it out and send the parts.

## PAIR-NOTE

something the human should read later; no agent gets it.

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

## PAIR-ASK

a real question for the human, with a question mark; you carry on meanwhile.

```
PAIR-ASK
Should archived rows count as well?
```

Not like this (the relay holds it):
```
PAIR-ASK
```
Put the text under the header.

## PAIR-WAIT

a job you started yourself is still running: give the item and the time the job needs, PAIR-WAIT #41 40m. Never use it to wait for another agent; a message for you still arrives at once.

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

## PAIR-RESULT

the checked result of plan 41; it closes the plan once nothing below it is open.

```
PAIR-RESULT #41
Checked: every step is in.
```

Not like this (the relay holds it):
```
PAIR-RESULT
Done.
```
That word is not yours.

Not like this (the relay holds it):
```
PAIR-RESULT #999
Done.
```
Name the plan you hold.

## PAIR-DRAFT

a reply the relay held: put PAIR-DRAFT D3 on the first line of the fixed reply, or PAIR-DRAFT D3 drop to give it up. The fixed reply to the relay's note about a draft resends it too; any other reply leaves it held.

```
PAIR-DRAFT D3 drop
```

Not like this (the relay holds it):
```
PAIR-DRAFT D999 drop
```
Name a draft of yours the relay still holds.
