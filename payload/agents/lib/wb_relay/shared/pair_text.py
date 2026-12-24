"""The relay's own words that the shared runtime says under any rules: that the human is away or back, what is left
running at the end, another agent found in a member's pane, and a power command that was refused. What version 4 tells
its agents about their work is in protocol/ (decision: version-4-only)."""
from __future__ import annotations

import shlex

from ..system import BIN


STATUS_COMMAND = shlex.quote(str(BIN)) + ' status'
# The relay's routing rules, saved in status.json: 2 since answers to the human stay with them. The hook (always the
# newest file) adds its line to what the human types only for a relay that follows them.
RULES = 2
# A closed list of what needs the human read as leave for everything else (decision: relay-texts-v4-0-4).
RISKY = 'Leave actions requiring permission until the human approves them.'
# Shutting down when done means the human is away: the lead hears so with its next message.
AWAY_NOTE = ('(Relay note: the human is away, and the PC shuts down once every pair on it has finished. Work through '
             'everything you can rather than stopping to ask: make the decisions yourself and note them in PAIR-NOTE: lines '
             'so the human can change them later. ' + RISKY +
             ' End with PAIR-DONE when the work is done; if you truly cannot go on without the human, say what is pending '
             'and end with PAIR-STUCK.)')
# Switched off again for every pair after the away note went: the human may well be back.
BACK_NOTE = '(Relay note: the PC no longer shuts down when the pairs finish.)'
FOUR_FAREWELL = ('{head}\n\nThe relay is off: {why}. It is disconnected until further notice. If the relay is started '
                 'again, you will get a new brief.')
# The jobs in an agent's notes are PIDs and a count (shutdown.job_ids), never a command: another process's words stay
# with the human's strip, notification and agent-budget; each agent stops only its own job (decision: relay-texts-v4-0-4).
FAREWELL_JOBS = (' Agent-budget still lists jobs for this relay: {jobs}.{why} Stop only your own confirmed obsolete job.')

# Seen in a real pair: the coder started its own Claude window from inside its pane, and that window's hooks spoke
# for the coder. The relay now ignores it and says so once.
FOREIGN_NOTE = ('(Relay note: another agent was started inside the {role}\'s pane. The relay ignores it: its '
                'messages are not the {role}\'s, and nothing you write goes to it. {members} never start other '
                'agents; if work needs another agent, the human {starts}.)')
# The note and the strip line go to every shape; a relay of three or four is not "a pair".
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
