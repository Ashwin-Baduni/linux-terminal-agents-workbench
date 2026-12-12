# Orchestrator: the words you may use

Four-agent relay, version 3 · written by the relay (v3/controls.py) · do not edit by hand

**Every part of your reply needs a header.** To stay quiet, write `PAIR-NOTHING` (a short remark may stand above it).

A part is a header on its own line with the text under it (or `HEADER: short text` on one line). Put a line with only `---` before every further part. Headers inside quotes or code fences do not count.

| Word | Use it when | The relay then |
|---|---|---|
| `PAIR-REQUEST researcher / PAIR-REQUEST auditor` | You need work or an answer from a direct partner. For a long job, put the shortest time it takes after the receiver: PAIR-REQUEST auditor 40m. | It gets a number (#41) and stays on the relay's list until that partner answers. You may go quiet: no timer, no waiting word. The relay brings the answer to you. |
| `PAIR-HANDOFF` | You give the auditor a complete plan to run with the coder. | The plan gets a number and stays open until the auditor sends PAIR-RESULT. A second PAIR-HANDOFF while a plan is open replaces it; the relay asks you once to confirm. |
| `PAIR-REPLY #41` | You finished a request you were given (its bracket says "request #41"): PAIR-REPLY #41, with the answer under it. Send it when you have the answer, not to say that you have started. | The answer goes to whoever asked and the request closes. Nobody owes an acknowledgement. A plan is never closed by PAIR-REPLY, and a reply sent while you still wait for work you asked for under that request is delivered as an update: the request stays open. |
| `PAIR-FYI researcher / PAIR-FYI auditor` | You only inform a direct partner: progress, a correction, a go-ahead. Progress on one request: PAIR-FYI auditor #41. | It is delivered. An FYI never closes anything: a finished request needs PAIR-REPLY. No reply is expected. |
| `PAIR-ACCEPT #41` | You checked work that was delivered without PAIR-REPLY (for example as an FYI) and it is complete: PAIR-ACCEPT #41, with one line under it saying what you checked. | The request closes as accepted; the agent that did it is told on its next message. Nobody gets a turn from it. |
| `PAIR-CANCEL #41` | You withdraw a request you made (PAIR-CANCEL #41). | If it was not delivered yet, your partner never sees it. Otherwise your partner is told to stop and say what it already did. |
| `PAIR-ASK` | A real question for the human (it ends with a question mark) that does not stop you. You carry on. For status or a remark use PAIR-NOTE. | Saved with the time and your name. The human's answer comes back to you. The human may be away for hours: if you cannot go on without the answer, ask your lead instead. |
| `PAIR-STUCK` | The job cannot go on without the human. | The work waits for the human. If the PC is set to shut down, you are asked after 30 minutes to decide alone. |
| `PAIR-DONE` | The whole job is finished and checked. | The relay ends. If a plan or a request is still open the relay lists it and asks once: accept what is done with PAIR-ACCEPT, then send PAIR-DONE again. |
| `PAIR-NOTE` | The human should read this later. You carry on. | Saved with the time and your name. No agent sees it. |
| `PAIR-WAIT #41 40m` | A command or job that YOU started is still running. Wait as long as the job needs: a training of about 40 minutes is PAIR-WAIT #41 40m (the number is the request it is for). Without a time it is 30 minutes. | Nobody gets anything. The relay wakes you at that time to check your job. A message from your partner still reaches you at once, so a long wait never keeps anyone waiting. Never use it to wait for another agent. |
| `PAIR-NOTHING` | Your turn has nothing for anyone (a relay note you only had to check, an FYI that needs no answer). A short remark may stand above it. | Nothing is sent and nothing is saved. Never combine it with a part for someone. |

**Not your words:** `PAIR-RESULT`. If you write one, nothing is sent and the relay tells you which words are yours.

## Waiting

Waiting for another agent needs no word and no timer. Send your part and end your turn; the relay brings the answer and watches that the other agent is working. `PAIR-WAIT` is only for a job you started yourself. Give it the time the job needs (a 40-minute training: `PAIR-WAIT #41 40m`), not a few minutes at a time: a message for you still arrives at once.

## The relay's line at the end of a message

Most messages you get end with a line from the relay, for example `[relay → orchestrator] When finished, answer under PAIR-REPLY #41.` It is the relay, not your partner: it says what closes that message's request.
