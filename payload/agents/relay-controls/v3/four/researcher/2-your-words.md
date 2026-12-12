# Researcher: the words you may use

Four-agent relay, version 3 · written by the relay (v3/controls.py) · do not edit by hand

**Closing a request.** When you finish a request, put `PAIR-REPLY #41` on its own line and your answer below it, with the number from the request. Use `PAIR-FYI orchestrator #41` for progress: an FYI leaves the request open. Plain text alone can answer the request that started your turn. Plain text above `PAIR-WAIT` reports progress and closes nothing.

A part is a header on its own line with the text under it (or `HEADER: short text` on one line). Put a line with only `---` before every further part. Headers inside quotes or code fences do not count.

| Word | Use it when | The relay then |
|---|---|---|
| `PAIR-REPLY #41` | You finished a request you were given (its bracket says "request #41"): PAIR-REPLY #41, with the answer under it. Send it when you have the answer, not to say that you have started. | The answer goes to whoever asked and the request closes. Nobody owes an acknowledgement. A plan is never closed by PAIR-REPLY, and a reply sent while you still wait for work you asked for under that request is delivered as an update: the request stays open. |
| `PAIR-WAIT #41 40m` | A command or job that YOU started is still running. Wait as long as the job needs: a training of about 40 minutes is PAIR-WAIT #41 40m (the number is the request it is for). Without a time it is 30 minutes. | Nobody gets anything. The relay wakes you at that time to check your job. A message from your partner still reaches you at once, so a long wait never keeps anyone waiting. Never use it to wait for another agent. |
| `PAIR-FYI orchestrator` | You only inform a direct partner: progress, a correction, a go-ahead. Progress on one request: PAIR-FYI auditor #41. | It is delivered. An FYI never closes anything: a finished request needs PAIR-REPLY. No reply is expected. |
| `PAIR-REQUEST orchestrator` | You need an answer from the orchestrator before you can finish. Your own step stays open. | It gets a number (#41) and stays on the relay's list until that partner answers. You may go quiet: no timer, no waiting word. The relay brings the answer to you. |
| `PAIR-CANCEL #41` | You withdraw a request you made (PAIR-CANCEL #41). | If it was not delivered yet, your partner never sees it. Otherwise your partner is told to stop and say what it already did. |
| `PAIR-ASK` | A real question for the human (it ends with a question mark) that does not stop you. You carry on. For status or a remark use PAIR-NOTE. | Saved with the time and your name. The human's answer comes back to you. The human may be away for hours: if you cannot go on without the answer, ask your lead instead. |
| `PAIR-NOTE` | The human should read this later. You carry on. | Saved with the time and your name. No agent sees it. |
| `PAIR-NOTHING` | Your turn has nothing for anyone (a relay note you only had to check, an FYI that needs no answer). A short remark may stand above it. | Nothing is sent and nothing is saved. Never combine it with a part for someone. |

**Not your words:** `PAIR-HANDOFF`, `PAIR-RESULT`, `PAIR-STUCK`, `PAIR-DONE`. If you write one, nothing is sent and the relay tells you which words are yours.

## Waiting

Waiting for another agent needs no word and no timer. Send your part and end your turn; the relay brings the answer and watches that the other agent is working. `PAIR-WAIT` is only for a job you started yourself. Give it the time the job needs (a 40-minute training: `PAIR-WAIT #41 40m`), not a few minutes at a time: a message for you still arrives at once.

## The relay's line at the end of a message

Most messages you get end with a line from the relay, for example `[relay → researcher] When finished, answer under PAIR-REPLY #41.` It is the relay, not your partner: it says what closes that message's request.
