"""The legacy relay's shapes, roles and timers: which members a relay has, in which order, and how long it waits
before it checks in, retries, reminds, parks or shuts the PC down. Tests shorten the timers through the environment."""
from __future__ import annotations

import os


ROLES = ('orchestrator', 'coder')  # A pair's members, the lead first.
# One relay, two shapes (four agents are the same relay with a longer route, so updating the relay
# updates both). A relay's members come from its config: 'shape' ('pair' when missing, as in every pair started before)
# and 'order', its roles from the top of the hierarchy down. The lead is always the orchestrator; what a reply means
# and where it goes is the shape's policy (PairPolicy, see policy_for); everything else is the one runtime, Relay.
LEAD = 'orchestrator'
SHAPE_ORDER = {'pair': ROLES, 'three': ('orchestrator', 'researcher', 'coder'),
               'four': ('orchestrator', 'researcher', 'auditor', 'coder')}
MEMBER_ROLES = SHAPE_ORDER['four']  # Every role a member can have (run-agent, revive).
# Roles a hook may report for: a pair's two, and a chain's four (agent-chain, 2026-12-09).
HOOK_ROLES = ROLES + ('top', 'researcher', 'auditor')


def relay_shape(config):
    """'pair' or 'four'; a config without 'shape' is a pair (every relay before 2026-12-09)."""
    return (config or {}).get('shape') or 'pair'


def relay_members(config):
    """The relay's roles in order, top of the hierarchy first: config['order'], else its shape's own. The four-agent
    relay's old key 'top' is read as the orchestrator."""
    order = (config or {}).get('order') or SHAPE_ORDER.get(relay_shape(config))
    if not order:
        raise ValueError('Unknown relay shape: ' + str(relay_shape(config)))
    return tuple(LEAD if role == 'top' else role for role in order)


LONG = 20000  # Longer messages travel as a file the receiver is told to read.
SIMILAR = 0.9  # Two messages at least this alike count as a repeat.
LOOP_REPEATS = 2  # The same instruction and the same report twice more in a row: a loop.
QUIET_ROUNDS = int(os.environ.get('AGENT_PAIR_QUIET_ROUNDS', 10))  # Reports in a row that changed no files.
REMINDER_EVERY = int(os.environ.get('AGENT_PAIR_REMINDER_EVERY', 20))  # Reports between quiet PAIR-DONE reminders.
ENDED_SECONDS = int(os.environ.get('AGENT_PAIR_ENDED_SECONDS', 300))  # Idle screen, no report: the turn ended unseen.
STUCK_SECONDS = int(os.environ.get('AGENT_PAIR_STUCK_SECONDS', 1800))  # A busy screen that has not changed this long.
# A turn that stopped on an API error is tried again after these waits. A usage limit keeps being tried
# hourly until it resets; other errors pause the pair once the waits run out, and some pause at once.
RETRY_WAITS = {'rate_limit': (300, 900, 1800, 3600), 'transient': (60, 180, 600), 'permanent': ()}
RETRY_SCALE = float(os.environ.get('AGENT_PAIR_RETRY_SCALE', 1))  # Tests shorten the waits.
# Timers for waiting, questions, reminders, restarts and the shutdown; tests shorten them all.
TIME_SCALE = float(os.environ.get('AGENT_PAIR_TIME_SCALE', 1))
UNREADABLE_AFTER = 5  # Seconds an event or control file that cannot be read may wait before it is set aside.
# Claude's prompt cache lasts an hour and its idle compaction runs at 54 minutes, so a check-in by 45 minutes still
# reads the cache: one at an hour came just after the compaction (18 of 46 idle compactions in real
# transcripts were agents woken at 54–59 minutes, wasted work and lost detail). So: 45 minutes. A wait asked
# for up to 75 minutes is checked at 45 too.
WAIT_DEFAULT, WAIT_BACKGROUND, WAIT_MIN, WAIT_MAX = 900, 2700, 60, 4 * 3600
WAIT_CACHE, WAIT_CACHE_UP_TO = 2700, 4500
WAIT_ALERT = 4 * 3600  # Waiting this long in a row: the human hears once.
QUESTION_NOTE, QUESTION_REMINDERS = 900, (3600, 7200, 14400)  # Fifteen minutes.
PARK_AFTER = 900  # Shutdown chosen: a pair stuck waiting for the human this long stops, so the PC can go off.
FAILING_PARK = 5 * 3600  # Shutdown chosen: agents unable to work this long (a usage limit) stop too.
PAUSE_REMINDER = 1800  # A pause the human did not choose is announced again while messages pile up.
SHUTDOWN_DELAY = 900  # Fifteen minutes to cancel.
# Shutdown chosen: a running pair where nothing has happened for 45 minutes, with no
# PAIR-WAIT, is asked whether it is stuck; still nothing 15 minutes later, it stops, so it no longer keeps the PC on.
STUCK_QUIET, STUCK_ANSWER = 45 * 60, 15 * 60
# A job started through agent-budget keeps the PC on while it works: it used at least JOB_CPU seconds of processor
# time in the last JOB_IDLE seconds. One that finished but never exited, or hangs, stops counting.
JOB_IDLE, JOB_CPU = 15 * 60, 1.0
RESTARTS_PER_HOUR = int(os.environ.get('AGENT_PAIR_RESTARTS', 3))  # 0 turns crash restarts off.
LOW_MEMORY = 2 * 1024 ** 3  # A restart after the out-of-memory killer waits for this much free memory.
RELAY_LINES = 3  # The bottom strip: the latest exchanges, one line each; scroll it for more.
