"""What the legacy relay tells the agents of a pair: their briefs (and the additions for an OpenCode agent in its
sandbox), the setup and handshake lines, every relay note, check-in and reminder, the farewell, the line the hook
adds to what the human types, and the notes the runtime also uses for four agents (the foreign agent, a mixed turn)."""
from __future__ import annotations

import shlex

from ..system import BIN
from .grammar import header


# What the agents are told explains the relay; the human's own instructions (often an overnight script)
# decide how to work. Beyond the mechanics there are two rules: PAIR-DONE, because in a relay an agent
# cannot stop by going quiet, and, at the human's request, how to watch background work (agents often
# missed a helper that failed, and a timeout that kills a download loses it).
BRIEFS = {
    'orchestrator': """A relay connects you with a coding agent ({other}); you both work in {folder}.
You are the orchestrator: you plan and review, and the coder (in its own pane, not a helper you start) does the work. Edit files yourself only for quick fixes.
- Your replies to the coder's reports and to relay notes go to the coder; its replies come headed [coder → orchestrator].
- Notes headed [relay → orchestrator] come from the relay; messages without a header, from the human. Your reply to their first message (the task) goes to the coder; later answers stay with the human.
- When needed, end a turn with one of these words alone on its last line:
  PAIR-DONE when the work is complete; the relay stops.
  PAIR-WAIT, or PAIR-WAIT 50m, while your own work runs; it reaches nobody, not even the human. The relay checks in then.
  PAIR-ASK after a question for the human. Carry on meanwhile.
  PAIR-STUCK after saying what is pending, when you cannot go on without the human.
  PAIR-NOW after a message the coder must read at once; otherwise one sent while it works comes back with its report.
  PAIR-SEND after an answer to the human that the coder should also get.
- A line starting PAIR-NOTE: goes only to the human. Never message just to acknowledge or to say you wait. `{status}` shows the relay.
- Background work: plan a check-in rather than a timeout that kills it, make sure failures reach you, restart only clear stalls.
- Never shut down the computer or start another agent.""",
    'coder': """A relay connects you with an orchestrating agent ({other}); you both work in {folder}.
You are the coder: the orchestrator gives you the work.
- Instructions arrive headed [orchestrator → coder]. Do the work, then end your turn with a short report for the orchestrator: what changed, how you checked it.
- Notes headed [relay → coder] come from the relay. Messages without a header come from the human; your answers stay with them. What they ask you to pass on goes in a PAIR-SEND: line to the orchestrator.
- End with PAIR-WAIT (or PAIR-WAIT 20m) only while your own work runs, under a line saying what you wait for; the relay checks in then. Never use it to wait for the orchestrator: report, and its next message continues the work. Never report just to acknowledge.
- An urgent instruction can arrive mid-task: read it and adjust.
- A line starting PAIR-NOTE: goes only to the human. `{status}` shows the relay.
- Background work: plan a check-in rather than a timeout that kills it, make sure failures reach you, restart only clear stalls.
- Never shut down the computer or start another agent.""",
}
STATUS_COMMAND = shlex.quote(str(BIN)) + ' status'
HANDSHAKE = header('relay', 'coder', 'setup') + ' Reply READY. Instructions come next.'

# An OpenCode agent runs in a sandbox (see opencode-sandbox), so it cannot fetch, install or reach anything outside
# its folder. These notes teach both sides the one convention for that: a report line starting NEED: asks the
# other agent, which has full access, to do it.
SANDBOX_SELF = """
You run inside a sandbox. You can read and write only {folder} (the project folder). There is no sudo and no other folder, drive, browser or key, and the only network is HTTPS to opencode.ai (your model). A blocked network step says "blocked by opencode-sandbox". A path outside this folder, or a link in it that points outside, is hidden, not missing, even though the error says "No such file": run `sandbox-info PATH` to check, and `sandbox-info` alone to see the limits and the links that point outside. Do not look for workarounds. When you need something outside, such as a file from elsewhere, a download or package install, a root command or another web host, do everything else you can first, then end your report with a line starting `NEED:` that says exactly what, why, and where in this folder to put it. {help}"""
SANDBOX_HELP = {True: 'Your partner ({other}) is sandboxed too, so put the NEED: in a PAIR-NOTE: line for the human.',
                False: 'Your partner ({other}) has full access and will answer.'}
SANDBOX_OTHER = """
The {role} ({other}) runs inside a sandbox: it sees only {folder}, with no sudo, drives, keys or browser, and its only network is its model gateway. A report line starting `NEED:` asks for something only you can do. Do it yourself (download, install, run a command) and put the result in {folder}, then tell it where. A file kept outside the folder may be there on purpose, because it is private or too big: do not copy it in just because it was asked for. Do the step that needs it yourself, or give a small harmless excerpt, or ask the human with PAIR-ASK. Never copy in anything private (keys, tokens, browser data, the memory folder): the folder's content goes to a third-party model. Never widen its network (`~/.config/opencode-sandbox/allowed-hosts`) unless the human said so; fetch things yourself instead. Its blocked requests are logged in `~/.local/state/opencode-sandbox/proxy.log`."""


def role_brief(role, own_agent, folder, other):
    """The brief for a role; other is the partner's label ('Claude · Opus 5.5', 'OpenCode · ...')."""
    brief = BRIEFS[role].format(other=other, folder=folder, status=STATUS_COMMAND)
    partner_sandboxed = other.startswith('OpenCode')
    if own_agent == 'opencode':
        brief += SANDBOX_SELF.format(folder=folder, help=SANDBOX_HELP[partner_sandboxed].format(other=other))
    elif partner_sandboxed:
        brief += SANDBOX_OTHER.format(role='coder' if role == 'orchestrator' else 'orchestrator', other=other, folder=folder)
    return brief
NEW_ORCHESTRATOR = header('relay', 'orchestrator', 'setup') + ' Reply READY. The task comes next.'
# Agents already running in a window get the brief as their first message; the token finds a joined Codex's conversation.
JOINED = '[relay → {role} · setup · {token}]\n\n(If you had a relay brief before, this one replaces it.)\n\n'
SETUP_END = {'orchestrator': '\n\nReply READY. The task comes next.',
             'orchestrator-task': '\n\nThe task: {task}',
             'coder': '\n\nReply READY. Instructions come next.'}
# The brief again, mid-run, after the agent's conversation was compacted: "the task comes next" misled agents that
# were mid-task.
SETUP_AGAIN = {'orchestrator': ('\n\nYour conversation was compacted, so this is the brief again. Carry on where you '
                                'were. A reply of only READY is not passed on.'),
               'coder': ('\n\nYour conversation was compacted, so this is the brief again. Carry on where you were and '
                         'report to the orchestrator as before. A reply of only READY is not passed on.')}
HELD = 'While the coder was working, you also wrote this. It was not sent to the coder:\n\n'
REMINDER = '(Relay reminder: PAIR-DONE ends the relay when needed.)'
LOOP_NOTE = ('(Relay note: the last few messages between you and the coder look almost the same. '
             'If the work is complete, end with PAIR-DONE; otherwise try a different approach.)')
QUIET_NOTE = ('(Relay note: the last {count} reports changed no files. If that is intended, carry on; '
              'if the work is complete, end with PAIR-DONE.)')
SKIP_NOTE = "The coder's last turn ended without a report. Decide what to send next."
# The relay's last message to each agent still running when it stops (newer Claude and Codex remembered
# the brief after PAIR-DONE and kept ending turns with pair words or checking the relay, which was gone).
FAREWELL = ('{head}\n\nThe relay is off: {why}. It is disconnected until further notice. '
            'If the pair is started again, you will get a new brief.')
FAREWELL_WHY = {'done': {'orchestrator': 'you ended it with PAIR-DONE', 'coder': 'the orchestrator ended it with PAIR-DONE'},
                'by you': 'the human stopped it', 'parked': 'it was parked because the work needs the human'}
# Notes for an agent whose turn stalled. A stuck one is stopped with Esc first.
STUCK_NOTE = {
    'coder': ('(Relay note: nothing changed on your screen for {minutes}, so your last step was stopped. If a command '
              "hung, rerun it with a timeout or in the background and carry on; if you can't, report what is "
              'blocking you to the orchestrator.)'),
    'orchestrator': ('(Relay note: nothing changed on your screen for {minutes}, so your last step was stopped. '
                     'If a command hung, rerun it with a timeout or in the background and carry on.)'),
}
ENDED_NOTE = {
    'coder': '(Relay note: your last turn ended without a report. Carry on where you left off, then report to the orchestrator.)',
    'orchestrator': '(Relay note: your last turn ended without a message for the coder. Carry on where you left off.)',
}
# After the coder answered the human while it still owed a report ("your last turn ended without a report"
# contradicted a coder whose report had been taken as its answer to the human, in scans of real pairs).
AFTER_YOU_NOTE = ('(Relay note: your last reply went to the human, not the orchestrator, and the orchestrator is still '
                  'waiting for your report on round {round}. Carry on, then report; end with PAIR-WAIT only while your own '
                  'work is still running.)')
TWICE_NOTE = '(Relay note: the coder got stuck twice on this step. Decide what to send next.)'
# The orchestrator waits for a coder that has nothing to do (Haiku: it gave the work to a helper agent of
# its own, called it "the coder's agent", and waited for "the coder's report" while the real coder sat idle).
# Or it ended its instruction with PAIR-WAIT, meaning "now I wait for the report", so nothing was sent (Haiku,
# the first message of a run).
CODER_IDLE_NOTE = ('(Relay note: the coder has nothing to do: the relay has not sent it anything yet. You ended your turn with '
                   'PAIR-WAIT, so nothing you '
                   'wrote in it was sent. Only a message without PAIR-WAIT reaches the coder, and a helper agent you start '
                   'yourself is not the coder. If that message was for the coder, send it again now without PAIR-WAIT; '
                   'the coder\'s report wakes you. If you are waiting on your own work, end with PAIR-WAIT again. If '
                   'you are waiting for the human, ask with PAIR-ASK, or say what is pending and end with PAIR-STUCK.)')
RETRY_NOTE = {
    'coder': '(Relay note: your last turn stopped on an error ({error}). Carry on where you left off, then report to the orchestrator.)',
    'orchestrator': '(Relay note: your last turn stopped on an error ({error}). Carry on where you left off.)',
}
CLEARED_NOTE = "(Relay note: the coder's conversation was cleared, so it lost the step it was on. Decide what to send next.)"
RESUMED_NOTE = '(Relay note: the relay is running again. Carry on; your next message goes to the coder.)'
# The first Resume after the workspace was reopened tells both agents, whoever holds the turn (after a
# power cut the coder held the turn, so neither agent heard anything and the human had to explain it).
RESTORED = ('(Relay note: the workspace closed and was reopened, perhaps because the PC restarted, and the relay is '
            'running again. Your conversation carried over, but any shells, background jobs and helpers {who} started '
            'before are gone. {then})')
RESTORED_THEN = {
    'coder': 'Check what was lost and restart what is still needed, then carry on with round {round} and report to the '
             'orchestrator.',
    'orchestrator-waits': 'The coder is still on round {round} and has been told the same; its report comes to you. If '
                          'nothing needs saying to it now, end your turn with PAIR-WAIT.',
    'orchestrator': 'Check what was lost; your next message goes to the coder.'}
BRIEFED_NOTE = {'coder': '(Relay note: carry on with the step you were on, then report to the orchestrator.)',
                'orchestrator': '(Relay note: carry on where you left off; your next message goes to the coder.)'}
# Waiting. An agent that ends with PAIR-WAIT hears from the relay at the time it gave, or after a default
# that is longer when Claude's own background work will wake it anyway. One that just went quiet while
# the pair waits on it gets the same check-in, so a pair never waits forever in silence.
# It says plainly that a PAIR-WAIT turn sent nothing (a coder put its whole report above PAIR-WAIT,
# then answered six check-ins with "holding until you've checked", while the orchestrator never saw the report).
CHECKIN_NOTE = ('(Relay check-in: you ended your turn with PAIR-WAIT {ago} ago.{tasks}{above}{owed} Check that your '
                'background work is still making progress, and restart only what has clearly stalled or failed. Then carry '
                'on{carry}, or end with PAIR-WAIT again while your own work is still running. If you are waiting for the '
                '{other} instead, end your turn without PAIR-WAIT, and what you write goes to it.{human})')
# What became of the text above that PAIR-WAIT: a coder's long progress goes on (see PROGRESS_ABOVE_WAIT).
CHECKIN_ABOVE = {'unsent': ' A turn that ends with PAIR-WAIT sends nothing, so the {other} has not seen what you wrote in it.',
                 'sent': ' What you wrote above it went to the {other} as progress.', '': ''}
# A Haiku orchestrator told the human "nothing can move until you create key.txt", then PAIR-WAIT 50m,
# which reaches nobody.
CHECKIN_HUMAN = {'orchestrator': ' If you are waiting for the human, ask with PAIR-ASK, or say what is pending and end '
                                 'with PAIR-STUCK: PAIR-WAIT does not reach them.', 'coder': ''}
CHECKIN_OWED = {'coder': ' The orchestrator is still waiting for your report on round {round}.',
                'orchestrator': ' The coder is still waiting for your next message.'}
IDLE_NOTE = ('(Relay check-in: your last turn ended {ago} ago and nothing has happened since.{owed} Carry on{carry}, or end '
             'with PAIR-WAIT if you are waiting on your own work.{human})')
# After answers to the human that stayed with them, while the coder has nothing to do (the
# pair should still carry on by itself once they have gone).
HUMAN_IDLE_NOTE = ('(Relay check-in: you last answered the human {ago} ago, and nothing has happened since. Those answers '
                   'went only to them; the coder has nothing to do. If work for the coder is ready, send it now: what you '
                   'write goes to it. If you are waiting for the human, ask with PAIR-ASK, or say what is pending and end '
                   'with PAIR-STUCK. If the work is complete, end with PAIR-DONE.)')
# The relay's routing rules, saved in status.json: 2 since answers to the human stay with them. The hook
# (always the newest file) adds HUMAN_CONTEXT only for a pair whose relay follows them.
RULES = 2
# Added to what the human types to an agent of a running pair (Claude and Codex hooks), so that even a small model
# knows where its answer goes.
HUMAN_CONTEXT = {
    'orchestrator': ('(Relay: this message is from the human, not the coder. Your answer stays with them; end it with '
                     'PAIR-SEND if the coder should get it too.)'),
    'coder': ('(Relay: this message is from the human, not the orchestrator. Your answer stays with them; put anything '
              'they ask you to pass on in a line starting PAIR-SEND:.)')}
CARRY = {'coder': ' and report on round {round} to the orchestrator', 'orchestrator': '; your next message goes to the coder'}
OWED = {'coder': ' You still owe the orchestrator your report on round {round}.',
        'orchestrator': ' The coder is waiting for your next message.'}
WAIT_REMINDER = ('\n\n(You were waiting on your own work: you ended a turn with PAIR-WAIT at {since}, and the relay checks '
                 'in at {due} unless you carry on first.)')
OWED_REMINDER = '\n\n(You still owe the orchestrator your report on round {round}.)'
TRIVIAL_NOTE = '(Relay note: the coder answered round {round} with only {what}, so nothing else was sent.)'
# Asking the human: the question stays open until answered; the orchestrator hears once that no answer came.
# Agents tend to stop and ask rather than work; the human would rather they carry on, avoiding only what is risky. A
# closed list of what needs the human read as leave for everything else (decision: relay-texts-v4-0-4).
RISKY = 'Leave actions requiring permission until the human approves them.'
ASK_NOTE = ('(Relay note: the human has not answered your question for {minutes} and most likely cannot answer for now. '
            'Answer it yourself: pick the most sensible option, tell the human which in a PAIR-NOTE: line so they can change '
            'it later, and carry on with everything you can. ' + RISKY +
            ' If you truly cannot go on without them, say what is pending and end with PAIR-STUCK. Their answer still '
            'reaches you here if it comes.)')
# Shutting down when done means the human is away: the orchestrator hears so with its next message.
AWAY_NOTE = ('(Relay note: the human is away, and the PC shuts down once every pair on it has finished. Work through '
             'everything you can rather than stopping to ask: make the decisions yourself and note them in PAIR-NOTE: lines '
             'so the human can change them later. ' + RISKY +
             ' End with PAIR-DONE when the work is done; if you truly cannot go on without the human, say what is pending '
             'and end with PAIR-STUCK.)')
PUSH_NOTE = ('(Relay note: before you stop, make sure nothing is left that you can do without the human. Where a decision '
              'is missing, make it yourself, note it in a PAIR-NOTE: line and carry on. ' + RISKY + ' If you still cannot go '
              'on, end with PAIR-STUCK again: {then}.)')
AWAY_WAIT = ('(The human is away: if what you are waiting for is them, end with PAIR-STUCK instead, so '
             'the PC can shut down.)')
PUSH_THEN = {True: 'the relay then stops and the PC shuts down, and the human reads what is pending in the morning',
              False: 'the relay then pauses and tells the human'}
# Switched off again for every pair after the away note went: the human may well be back.
BACK_NOTE = '(Relay note: the PC no longer shuts down when the pairs finish.)'
# Shutdown chosen: a pair where nothing has happened for a while (STUCK_QUIET) is asked once (as asked:
# "check up and say, hey, are you stuck").
QUIET_PAIR_NOTE = ('(Relay check-in: nothing has happened in this pair for {minutes}: no message, no command and no '
                   'PAIR-WAIT. If you are stuck, say on what. Carry on{carry}; end with PAIR-WAIT while your own work '
                   'runs, or with PAIR-STUCK if you need the human. The PC shuts down once every pair is done, so a pair '
                   'that stays silent another {answer} is stopped.)')
# Shutdown chosen: PAIR-DONE while jobs it started through agent-budget still run (agents
# forget a job, or one that is done never exits, and it keeps the PC on).
# The jobs in an agent's notes are PIDs and a count (shutdown.job_ids), never a command: another process's words stay
# with the human's strip, notification and agent-budget; each agent stops only its own job (decision: relay-texts-v4-0-4).
JOBS_DONE_NOTE = ('(Relay note: you ended with PAIR-DONE, but jobs started through agent-budget for this pair are still '
                  'running, and the PC stays on while they work: {jobs}. Stop only your own confirmed obsolete job; one '
                  'that must finish can keep running. Then end with PAIR-DONE again.)')
FAREWELL_JOBS = (' Agent-budget still lists jobs for this relay: {jobs}.{why} Stop only your own confirmed obsolete job.')
ANSWER = 'The human answered your question:\n\n{text}'
URGENT_TAIL = ('\n\n(Relay: the orchestrator sent this while you were working on round {round}. Read it now and adjust; '
               'your report on round {round} still goes back when you finish.)')
UNSENT_URGENT = 'You ended this with PAIR-NOW, but the coder finished round {round} before it could read it:\n\n'
RESTARTED_NOTE = {
    'coder': ('(Relay note: your session ended unexpectedly, so the relay restarted it on the same conversation. Background '
              'shells and helpers you started may have stopped with it: check them, carry on where you left off, then report '
              'to the orchestrator.)'),
    'orchestrator': ('(Relay note: your session ended unexpectedly, so the relay restarted it on the same conversation. '
                     'Background shells and helpers you started may have stopped with it: check them, then carry on.)'),
}
# An agent that joined got its brief as a message, which compacting its conversation may summarise away.
REMIND = {
    'orchestrator': ('(Relay reminder: you are the orchestrator. Your reply to the coder\'s reports and to relay notes goes '
                     'to the coder, and its replies come back headed [coder → orchestrator]. Your answers to the human stay '
                     'with them; end one with PAIR-SEND when the coder should get it too. End with PAIR-WAIT only while '
                     'your own work runs, PAIR-ASK after a question for the human, and PAIR-DONE on its own line when the '
                     'work is complete. ' + STATUS_COMMAND + ' shows the relay.)'),
    'coder': ('(Relay reminder: you are the coder. Instructions arrive headed [orchestrator → coder]; end each turn with a '
              'short report of what you changed and how you checked it, which goes back to the orchestrator. End with '
              'PAIR-WAIT only while your own work is still running, never to wait for the orchestrator. Your answers to '
              'the human stay with them; a line starting PAIR-SEND: passes something on. '
              + STATUS_COMMAND + ' shows the relay.)'),
}

# Seen in a real pair: the coder started its own Claude window from inside its pane, and that window's hooks spoke
# for the coder. The relay now ignores it and says so once.
FOREIGN_NOTE = ('(Relay note: another agent was started inside the {role}\'s pane. The relay ignores it: its '
                'messages are not the {role}\'s, and nothing you write goes to it. {members} never start other '
                'agents; if work needs another agent, the human {starts}.)')
# The note and the strip line go to both shapes; a relay of four is not "a pair".
FOREIGN_WORDS = {'pair': {'members': 'Agents in a pair', 'starts': 'starts and pairs it', 'relay': 'pair'},
                 'four': {'members': 'Agents in a relay', 'starts': 'starts it', 'relay': 'relay'}}
# A member's command to power the PC off, refused by the Workspace's hook before it ran (decision: relay-power-off-guard).
# The hook writes this event with the role and one of these keys, never the command; the strip says the fixed words, the
# same under every rule set. The Workspace keeps the same name and keys (wb_workspace.hooks.REFUSED_EVENT,
# wb_workspace.processes.POWER_ACTIONS); tests/relay/runtime/test_hooks.py holds them equal.
REFUSED_EVENT = 'PowerCommandRefused'
REFUSED_WORDS = {'power-off': 'power off the PC', 'restart': 'restart the PC', 'suspend': 'suspend the PC',
                 'log-out': 'log you out', 'shutdown-on': 'switch on the PC shutdown'}
REFUSED_LINE = "A command in the {role}'s pane to {what} was refused"
REFUSED_OTHER = "change the PC's power"   # an action this relay has no words for
REFUSED_DETAIL = 'the relay powers the PC off itself when you switch it on'
# Seen in a real pair: the human's question was folded into the turn that carried their answer, and the
# orchestrator's reply (an answer for them, a note for the coder, a bare PAIR-SEND) went to the coder whole.
MIXED_NOTE = ('(Relay note: your last reply came from a turn that carried both the relay\'s message and a message the human '
              'typed meanwhile, so the relay cannot tell which words were for the coder. Nothing went to the coder; '
              'that reply stays with the human. If the coder should get something, send only that part now, in a new '
              'reply, without the words for the human.{done})')
