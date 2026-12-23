# When the relay writes to you (auditor)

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
