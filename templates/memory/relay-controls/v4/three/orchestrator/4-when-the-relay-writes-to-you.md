# When the relay writes to you (orchestrator)

Each message starts with a bracket: [sender · pane → you · pane · what it is]. "request #41 · a reply is expected" opens work for you; "reply to your request #41" closes yours; "progress on #41" leaves it open.

Several messages may come in one delivery, each under its own bracket. Repairs, urgent messages and recovery notes can come first.

## The relay's own notes

- **Your reply was held**: nothing of it was delivered. It is a draft with a number (D3). To resend it, put PAIR-DRAFT D3 alone on the first line, then a line holding only ---, then the complete corrected reply; PAIR-DRAFT D3 drop on a line of its own gives it up. An ID alone cannot mark a draft resent, and another success does not resolve it. A draft that had no header comes with the three lines that send it as it was. A reply or result held only because a wait named the item it closes is also settled when you send that reply again alone, with its number and the same words, and no wait.
- **Check-in on #41**: you hold #41 and the relay sees no current activity for it; a job of yours may still run, so check before restarting work. Finish it, or PAIR-WAIT #41 with the time.
- **About #41** after an error, after the human talked to you or after your conversation was cleared: #41 is still yours.
- **Your PAIR-WAIT is over**: report, or wait again with the time the job still needs.
- **Request #41 withdrawn**: stop, and say in one line what you had already changed.
- **(Relay: ...)** under a message: a remark, such as an item someone accepted.
- **Relay reminder** after your conversation was compacted: what you hold now and where your words are.
- **A wait alarm on #41** (it has renewed its PAIR-WAIT), about an item you gave out: its holder answered 2 or more wakes with another wait, and no new report reached you for 60 minutes or more. Check the job with its holder. The relay says this once per item.
- **Q2 had no answer after 10 minutes**: your PAIR-ASK timed out after 10 minutes of running relay time. Continue within the permission you have. Record your choice or what you left pending with PAIR-NOTE Q2 alone on its line and a short reason below. A later answer still reaches you: follow it.
- **About the worker** (an escalation): an item below you has not moved. It names the item, the holder and the time. Ask for an update with PAIR-REQUEST to the holder, or to the agent between you, and name the item in its text; withdraw it with PAIR-CANCEL only if you issued it; or raise it.
- **Before PAIR-DONE**: your PAIR-DONE was judged after the rest of your reply, which was applied; what is still open is listed by ids and roles. Resolve it, or repeat PAIR-DONE in your reply to that note to end with it unfinished; a bare PAIR-DONE keeps your summary. If the note says your ending waits, nothing you send gives that up: you hear once when it clears.
- **The PC waits for this relay**: the PC is set to shut down, and the work you gave out has all closed. If the whole job is finished, end with PAIR-DONE; if work remains, continue it; if you need the human, ask with PAIR-STUCK.
- **Your question #3 was not answered** while the PC was set to shut down (30 minutes after you asked, or after the shutdown was switched on if that came later). It gives no permission: go on only within the permission you already have and record each assumption with PAIR-NOTE, or end with PAIR-DONE saying what is left. A late answer still reaches you, headed "late answer to your question": follow it. PAIR-STUCK again stops the relay as stuck, but only while this notice stands: a late answer, the shutdown switched off, or any other valid reply from you ends it, and a later PAIR-STUCK is then a new question. Typing in a pane leaves a relay question open; an explicit answer closes it.
