# When the relay writes to you (orchestrator)

Each message starts with a bracket: [sender · pane → you · pane · what it is]. "request #41 · a reply is expected" opens work for you; "reply to your request #41" closes yours; "progress on #41" leaves it open.

Several messages may come in one delivery, each under its own bracket, in the order they were sent.

## The relay's own notes

- **Your reply was held**: nothing of it was delivered. It is a draft with a number (D3). Your fixed reply to that note resends it; PAIR-DRAFT D3 drop gives it up. Another success does not resolve it.
- **Check-in on #41**: you hold #41 and nothing is running. Finish it, or PAIR-WAIT #41 with the time.
- **About #41** after an error, after the human talked to you or after your conversation was cleared: #41 is still yours.
- **Your PAIR-WAIT is over**: report, or wait again with the time the job still needs.
- **Request #41 withdrawn**: stop, and say in one line what you had already changed.
- **(Relay: ...)** under a message: a remark, such as an item someone accepted.
- **Relay reminder** after your conversation was compacted: what you hold now and where your words are.
- **About the worker** (an escalation): an item below you has not moved. It names the item, the holder and the time; ask for an update, withdraw it, or raise it.
- **Your question #3 was not answered** and the PC is set to shut down (30 minutes after you asked, or after the shutdown was switched on if that came later): go on with the safest choice and say which with PAIR-NOTE, or end with PAIR-DONE saying what is left. PAIR-STUCK again stops the relay as stuck, but only while this notice stands: a late answer, the shutdown switched off, or any other valid reply from you ends it, and a later PAIR-STUCK is then a new question.
