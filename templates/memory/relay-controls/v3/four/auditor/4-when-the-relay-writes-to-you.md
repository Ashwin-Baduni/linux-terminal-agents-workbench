# Auditor: when the relay writes to you

Four-agent relay, version 3 · written by the relay (v3/controls.py) · do not edit by hand

Every message you get starts with a bracket. Read it left to right:

```
[orchestrator · Agent 3 → auditor · Agent 1 · request #41 · a reply is expected]
```

- `orchestrator · Agent 3` who sent it (the pane names here are only an example)
- `→ auditor · Agent 1` who gets it: you, and only you
- `request #41` what it is, and its number on the relay's list
- `a reply is expected` what the sender now waits for

| The bracket says | It means | What you do |
|---|---|---|
| `request #41 · a reply is expected` | Someone needs work or an answer from you. | Do it and answer with `PAIR-REPLY #41`. |
| `reply to your request #41` | The answer to something you asked. | Use it. You owe nothing back. |
| `FYI · no reply expected` | Information only. | Use it. If you have nothing to send, `PAIR-NOTHING`. |
| `progress on #41 · it stays open` | Your partner reports on a request it holds. | Use it. If it is the finished work and you checked it, `PAIR-ACCEPT #41` with what you checked. |
| `plan #12 · it stays open until your PAIR-RESULT` | A plan to run with the coder. | Give the coder steps; when all is done and checked, send `PAIR-RESULT`. |
| `[human → … · answer to your question]` | The human answered your `PAIR-ASK`. | Carry on with it. |
| `[relay → …]` | The relay itself, never another agent. | See below. |

## What the relay says, and the way out

| The relay writes | Why | Do this |
|---|---|---|
| "Nothing was sent: …" | Your reply had a fault (no such link, a word that is not yours, an empty part). | Fix that one thing and send the whole reply again. |
| "Your last reply had no header, so nobody received it." | You wrote more than a few words under no header. | Send it again under its header (orchestrator or coder), or reply with only the header to send your last text as it is. If it was for nobody, write `PAIR-NOTHING`. |
| "Are you OK on #41? You hold it and nothing is running." | You have been quiet for 5 minutes with open work. | Answer the request (`PAIR-REPLY #41`), ask for what you need (`PAIR-REQUEST`), or `PAIR-WAIT #41` with the time a job of your own still needs. "Still working" does not count as progress. |
| "Your PAIR-WAIT is over." | The time you gave has passed. | Check your job. Finished: `PAIR-REPLY #41`. Still running: `PAIR-WAIT #41` with the time it still needs. |
| "The auditor accepted #41: ..." | Your work was accepted although you sent no PAIR-REPLY. | Nothing: #41 is closed. |
| "The coder renewed 2 checks on #41. No new progress report ..." | Your partner keeps waiting on its own job and has not reported for an hour. | Check the job (files, the GPU). Healthy: `PAIR-NOTHING`. If not, tell it what to do. |
| "Plan #12 still has open work: ..." | You sent PAIR-RESULT while requests under the plan were open. | Check each one. All complete: reply `PAIR-RESULT #12` alone. Otherwise carry on. |
| "also queued for you: 1 from the auditor" | More messages wait behind this one. | Nothing: they come one at a time. |
| "The human paused the work." | A pause. | Write the short checkpoint it asks for and start nothing new. |

## Mistakes small models make here

- Closing a plan by accident: only `PAIR-RESULT` closes a plan.
- Writing a note for the human without `PAIR-NOTE` above it.
- Putting text above the first header: it reaches nobody.
- Writing a long remark with no header: end it with `PAIR-NOTHING`.
- Forgetting the `---` line between two parts.
