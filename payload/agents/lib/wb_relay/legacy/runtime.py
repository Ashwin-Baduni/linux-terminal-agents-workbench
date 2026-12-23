"""The legacy relay's runtime (Relay), moved whole: one process per relay that reads the hooks' events and the
controls, asks the relay's policy what each reply means, types the next message into the receiver's pane, watches
the panes, times check-ins, retries and restarts, draws the strip and decides the shutdown. The same runtime serves
a pair and four agents; only the policy differs."""
from __future__ import annotations

import contextlib
import os
from pathlib import Path
import shlex
import subprocess
import sys

from .. import panes
from .. import shutdown
from .. import system
from ..dispatch import policy_for, setup_text
from ..panes import PANE_FIELDS, SHELLS, busy, release
from ..shutdown import job_ids, job_line, running_chains
from ..system import AgentGone, BIN, Held, NotTyped, HOME, Late, SEP, STATE, atomic_json, binary, clean, conversation, dated, read_json, screen_error
from ..views import AMBER, BLUE, GREY, TIMES, WHITE, colour, paint, relay_label, strip_lines
from .grammar import AUTOMATIC, RELAYED, clock, error_name, failure_kind, header, human_prompt_place, minutes, question_line, retry_wait, signature, transcript_origin, words
from .pair_text import AWAY_NOTE, BACK_NOTE, FAREWELL_JOBS, FOREIGN_NOTE, FOREIGN_WORDS, REFUSED_DETAIL, REFUSED_EVENT, REFUSED_LINE, REFUSED_OTHER, REFUSED_WORDS, RULES
from .settings import ENDED_SECONDS, FAILING_PARK, JOB_CPU, JOB_IDLE, LEAD, LOW_MEMORY, PARK_AFTER, PAUSE_REMINDER, RESTARTS_PER_HOUR, SHUTDOWN_DELAY, STUCK_ANSWER, STUCK_QUIET, STUCK_SECONDS, TIME_SCALE, UNREADABLE_AFTER, WAIT_ALERT, WAIT_DEFAULT, relay_members, relay_shape
from .typed_box import TypedBox
from .view import RelayView
from .watch import CodexWatch

budget_jobs = Late(shutdown, 'budget_jobs')
memory_available = Late(system, 'memory_available')
notify = Late(system, 'notify')
option = Late(system, 'option')
pane_info = Late(panes, 'pane_info')
print = Late(system, 'print')
run = Late(system, 'run')
running_agent = Late(panes, 'running_agent')
screen_busy = Late(system, 'screen_busy')
screen_print = Late(system, 'screen_print')
set_shutdown = Late(shutdown, 'set_shutdown')
set_shutdown_due = Late(shutdown, 'set_shutdown_due')
shutdown_plan = Late(shutdown, 'shutdown_plan')
time = Late(system, 'time')
tmux = Late(system, 'tmux')


# --- the relay ---------------------------------------------------------------

class Relay(TypedBox):
    """The relay runtime: one message in flight per member, replies matched to the message they answer. It does what
    every shape shares: delivery into the panes, hooks and Codex watching (one event source per member), timers, health
    checks, stalls, API errors, crash restarts, the strip, the border and its PC flag, controls, shutdown, reopening and
    the farewell. What a reply means and where it goes is the shape's policy (self.policy, see policy_for): the runtime
    asks it who owes work, who hears of a problem, and what to send (one relay, a pair or four
    agents being only a shorter or longer route)."""

    def __init__(self, directory):
        self.dir = Path(directory)
        self.config = read_json(self.dir / 'config.json')
        self.members = relay_members(self.config)  # Top of the hierarchy first; the lead is always the orchestrator.
        self.lead = LEAD
        self.policy = policy_for(self.config)(self)
        # A policy that owns its delivery (protocol 4) is this relay's delivery strategy, chosen once from the saved
        # protocol: it alone decides setup, attempts, receipt, restarts, urgent handover and timeouts, and the entry
        # points below hand it every event and step before any legacy matching, retry or requeue runs.
        self.strategy = self.policy if getattr(self.policy, 'OWNS_DELIVERY', False) else None
        self.panes = self.config['panes']
        roles = self.config['roles']
        saved = read_json(self.dir / 'status.json', {})
        self.status = {'mode': 'running', 'reason': '', **self.policy.status_defaults(), 'held': 0, 'models': {},
                       'footnotes': [], 'stalls': {},
                       # failures: a turn that stopped on an API error and when it is tried again; reminders: a note
                       # for an agent whose conversation was compacted, sent with its next message.
                       'failures': {}, 'reminders': {},
                       # waits: an agent waiting on its own work and when the relay checks in; question: one the
                       # orchestrator asked the human.
                       'waits': {}, 'question': None, 'notes': 0, 'sessions': {}, 'restarts': {},
                       'shutdown': shutdown_plan()['on'], 'quiet_checkins': {},
                       **saved}
        if not saved:
            self.policy.begin()
            if self.status['shutdown']:
                self.status['footnotes'].append(AWAY_NOTE)
        # A restarted relay cannot know what happened while it was gone; assume every member waits.
        self.side = {role: 'idle' if saved else 'starting' for role in self.members}
        self.origin = {role: None for role in self.members}  # Who started the running turn: relay, you or before.
        self.queue = {role: [] for role in self.members}
        # Mail the relay had queued and not yet typed comes back with it: a relay reopened with its workspace, or
        # restarted, that lost a report still waiting would hold the lead's next message for ever (the pair's turn says
        # the report went back). A setup brief is decided afresh, as before.
        for role, items in (saved.get('queued') or {}).items():
            if role in self.queue and isinstance(items, list):
                self.queue[role] = [item for item in items if isinstance(item, dict) and item.get('kind') != 'setup']
        self.pending = {}
        # role -> the item whose delivery started the member's running turn: the message its reply answers, which the
        # policy is given with the reply (for the four-agent policy; the pair's rounds already say it).
        self.answering = {}
        self.checked = self.watched = 0
        self.started = time.monotonic()
        self.warned = False
        self.attached = {role: roles[role].get('attached', False) for role in self.members}
        # Launched agents get their brief at start; joined ones get it as their first relayed message.
        self.setup_sent = {role: not self.attached[role] or bool(saved) for role in self.members}
        if not saved and self.strategy is None:
            for role in self.members:
                if self.attached[role]:
                    self.queue[role].append({'kind': 'setup', 'text': self.config['setup'][role]})
        self.watchers = [CodexWatch(self, role) for role in self.members
                         if self.attached[role] and roles[role]['agent'] == 'codex' and not roles[role].get('hooked')]
        self.watching = {watcher.role: watcher for watcher in self.watchers}
        self.busy_warned = set()
        self.idle_since, self.last_event = {}, {}
        self.frozen = {}  # role -> (screen print, since): a busy screen that stopped changing.
        self.interrupting = {}  # role -> when the relay pressed Esc; its next Stop is not a reply.
        # When a member that owed work answered the human instead (the pair's coder owing a report): after
        # ENDED_SECONDS of quiet the policy reminds it to carry on, so a chat with it never leaves the relay waiting.
        self.after_you = {}
        self.stall_time = {}
        self.last_human = 0
        self.leaving = {}  # role -> when it said its session ended; the relay stops once the agent has gone.
        # From each Claude turn end: its background work still running and the check-ins it scheduled itself,
        # whose prompts arrive looking typed.
        self.background = {role: [] for role in self.members}
        self.crons = {role: set() for role in self.members}
        self.heard_human = {}  # role -> when the human last wrote to it: no check-ins mid-conversation.
        self.unsure = {}  # role -> (transcript, prompt id) of a turn that looked typed, checked at its end.
        self.queued_you = {}  # role -> (transcript, prompt id) of a message the human typed while a relay turn ran.
        self.mixed = set()  # Roles whose turn ending now carried the relay's message and a folded one from the human.
        self.restarting = {}  # role -> when the relay restarted it after a crash.
        self.restart_due = {}  # role -> (when to try again, why, give up at): a restart waiting for free memory.
        self.rebriefed = {}  # role -> why it was sent the brief again ('compact').
        self.urgent_checked = 0
        self.event_id = None  # The event (or control) being handled now; see handle().
        # Reopened by the Workspace after its window closed: every agent starts again on its own conversation,
        # which is not a switch to another one (as after a crash restart).
        self.revived = bool(self.status.pop('restored', None))
        if self.revived:
            self.restarting = {role: time.monotonic() for role in self.members}
            self.side = {role: 'starting' for role in self.members}

    def __getattr__(self, name):
        """The policy's own methods and tables, reachable on the relay as before the split (the tests and older
        callers use relay.waiting, relay.compose, relay.instruct). Only names the policy itself defines."""
        policy = self.__dict__.get('policy')
        if policy is None or name.startswith('__') or name in RelayView.__dict__:
            raise AttributeError(name)
        return getattr(policy, name)

    # display and bookkeeping
    def say(self, text, tone='', detail='', message='', for_you=False):
        moment = time.localtime(time.time())   # read once: the date line and the clock agree
        parts = [part for part in (detail, ' '.join(message.split())) if part]
        day = dated(self.dir / 'relay.log', 'log', moment,
                    time.strftime('%H:%M:%S', moment) + '  ' + text + ''.join(' · ' + part for part in parts) + '\n')
        if day:   # a new day (decision: relay-comes-back-v4-0-9): grey on the strip and in the coloured copy
            print(paint(day, GREY), flush=True)
        for row in strip_lines(text, tone, detail, message, for_you=for_you, moment=moment):
            print(row, flush=True)
        with (self.dir / 'relay.ansi').open('a') as file:  # The same line in its colours: `agent-pair view … log`.
            file.write((paint(day, GREY) + '\n' if day else '')
                       + strip_lines(text, tone, detail, message, columns=10 ** 6, for_you=for_you, moment=moment)[0] + '\n')

    def save(self):
        self.status['held'] = sum(len(q) for q in self.queue.values()) if self.status['mode'] != 'running' else 0
        self.status['queued'] = {role: list(items) for role, items in self.queue.items() if items}   # kept across a reopen
        self.status['sides'] = dict(self.side)
        self.status['crons'] = {role: sorted(prompts) for role, prompts in self.crons.items() if prompts}  # For the hook.
        self.status['rules'] = RULES
        # What hooks, the Workspace and the menu read: the runtime's state as the policy shows it (a pair's is its
        # status as it is; four agents add their journal's phase, owner, pause and question).
        shown = dict(self.policy.written(self.status))   # a copy: the pair's rules hand over the live status itself
        # Whether Resume has anything to do (the menus and pickers offer it only then); version 4 says it itself.
        shown.setdefault('resumable', self.status['mode'] in ('paused', 'waiting'))
        atomic_json(self.dir / 'status.json', shown)
        self.border(shown)

    def border(self, shown=None):
        """The Relay pane's border shows its state in the workspace colours: Active while it passes messages. Red words say what it waits on you for:
        Clarification requested, Stuck, Stalled, Error, Unreachable."""
        text, _ = relay_label(self.status if shown is None else shown, self.members)
        if text != getattr(self, 'shown', None) and os.environ.get('TMUX_PANE'):
            self.shown = text
            option(os.environ['TMUX_PANE'], '@workspace_status', text)
        # The shutdown choice stays in sight on the label (amber), and its countdown in red: easy to forget otherwise.
        due = self.status.get('shutdown_due')
        flag = f'⏻ PC off at {clock(due)}' if due else '⏻ PC off when done' if self.status.get('shutdown') else ''
        if flag != getattr(self, 'flag_shown', '') and os.environ.get('TMUX_PANE'):
            self.flag_shown = flag
            if flag:
                option(os.environ['TMUX_PANE'], '@pair_flag', flag)
                # The lit flag: its clock time blue like every time; the flash shows @pair_flag dark.
                amber = '#{:02x}{:02x}{:02x}'.format(*AMBER)
                lit = TIMES.sub(lambda m: '#[fg=#{:02x}{:02x}{:02x}]{}#[fg={}]'.format(*BLUE, m[0], amber), flag)
                option(os.environ['TMUX_PANE'], '@pair_flag_lit', lit)
            else:
                for name in ('@pair_flag', '@pair_flag_lit'):
                    tmux('set-option', '-p', '-u', '-t', os.environ['TMUX_PANE'], name, check=False)

    def label(self, role):
        return role.title() + ' (' + self.config['roles'][role]['label'] + ')'

    def wait(self, reason, text, *, alert=True):
        self.status['mode'], self.status['reason'] = 'waiting', reason
        self.status['alerted'] = {'at': time.time(), 'count': sum(len(q) for q in self.queue.values())
                                  + self.policy.held_count()}
        self.say(text, 'problem')
        if alert:
            notify('Agent relay — ' + text, self.config['folder'].replace(str(HOME), '~'))

    def resume(self):
        self.status.update(mode='running', reason='', quiet_checkins={})
        self.status.pop('alerted', None)
        self.status.pop('paused_at', None)
        for failure in self.status['failures'].values():
            if failure.get('due') is None:
                failure.update(due=time.time(), count=0)
        if not self.policy.resumed():  # The policy says whom the resume reaches; it may say so itself.
            self.say('Resumed.')

    def footnote(self, text):
        if text not in self.status['footnotes']:
            self.status['footnotes'].append(text)

    def checkins(self):
        """Look in on a member the relay waits for: at the time its PAIR-WAIT gave, or after a quiet spell, so a
        relay never waits in silence for good. Never while the human is talking to it. The policy says who owes work
        and what the check-in says."""
        if self.status['mode'] != 'running':
            return
        now = time.time()
        for role in self.members:
            free = (self.side[role] == 'idle' and role not in self.pending and not self.queue[role]
                    and role not in self.status['failures'] and role not in self.interrupting and role not in self.restarting)
            wait = self.status['waits'].get(role)
            if not wait:
                owes = self.policy.owes(role, 'checkin')
                if owes and free and role not in self.after_you and time.monotonic() - self.stall_time.get(role, -1e9) > 60:
                    self.status['waits'][role] = {'since': now, 'at': now, 'due': now + WAIT_DEFAULT * TIME_SCALE,
                                                  'implicit': True, 'tasks': []}
                continue
            if not free or wait.get('due') is None or now < wait['due']:
                continue
            if time.monotonic() - self.heard_human.get(role, -1e9) < ENDED_SECONDS or screen_busy(self.panes[role]):
                continue
            ago = minutes(round(now - wait['at']))
            wait['due'] = None
            if wait.get('implicit'):
                count = self.status['quiet_checkins'][role] = self.status['quiet_checkins'].get(role, 0) + 1
                if count > 3:
                    self.status['quiet_checkins'].pop(role, None)
                    self.wait('stalled', f'The {role} has done nothing after three check-ins. Look at its pane, then Resume.')
                    return
            text = self.policy.checkin_text(role, wait, now, ago)
            self.queue[role].insert(0, {'kind': 'nudge', 'text': text})
            self.say(f'Checking in on the {role}', detail=f"{'quiet' if wait.get('implicit') else 'waiting'} for {ago}")
            if now - wait['since'] >= WAIT_ALERT * TIME_SCALE and not wait.get('alerted'):
                wait['alerted'] = True
                notify(f'Agent relay — the {role} has been waiting for {minutes(round(now - wait["since"]))}',
                       'It is waiting on its own work and the relay keeps checking in. Look at its pane if that seems wrong.')

    def note(self, role, notes):
        with (self.dir / 'notes.md').open('a') as file:
            for text in notes:
                body = text.replace('\n', '\n  ')  # A note with a list under it stays one entry.
                file.write(f'- {time.strftime("%Y-%m-%d %H:%M")} · {role.title()}: {body}\n')
        self.status['notes'] = self.status.get('notes', 0) + len(notes)
        for text in notes:
            self.say(f'Note for you from the {role}', message=text[:300], for_you=True)

    def park(self, why, pending=''):
        """The pair cannot go on without the human. With the shutdown chosen it stops, so the PC can go off and the
        human reads what is pending in the morning; otherwise it pauses and tells them."""
        conversation(self.dir, 'Relay · parked: ' + why, pending or '(nothing more was said)')
        line = question_line(pending) if pending else ''
        self.note('relay', [f'Parked: {why}.' + (f' Pending: {line[:600]}' if line else '')])
        if self.status['shutdown']:
            self.status.update(mode='stopped', reason='parked', waits={})
            self.say(f'Parked: {why}', 'problem', detail='the PC shuts down next; what is pending is in the conversation')
        else:
            self.wait('needs you', f'Parked: {why}. Answer in its pane; the relay then runs again.')

    def away(self):
        """Shutdown chosen: a pair left waiting for the human (a pause they did not choose, or agents unable to
        work for hours) parks, so the PC does not stay on all night for nothing."""
        if not self.status['shutdown']:
            return
        now = time.time()
        if self.status['mode'] in ('waiting', 'paused') and self.status['reason'] not in ('by you', 'needs you'):
            since = self.status.setdefault('paused_at', now)
            if now - since >= PARK_AFTER * TIME_SCALE:
                self.park(f"the relay paused ({self.status['reason']}) and nobody resumed it")
        elif self.status['mode'] == 'waiting' and self.status['reason'] == 'needs you':
            self.status.update(mode='stopped', reason='parked')  # Shutdown switched on after the pair parked.
        elif self.status['mode'] == 'running':
            failing = [f for f in self.status['failures'].values() if now - f.get('since', now) >= FAILING_PARK * TIME_SCALE]
            if failing:
                self.park(f"the agents could not work for hours ({failing[0].get('error', 'an error')})")

    def sync_shutdown(self, here=False):
        """Follow the PC-wide shutdown choice wherever it was made (here: in this pair's own controls)."""
        plan = shutdown_plan()
        if self.status['mode'] != 'stopped':
            self.status['shutdown_due'] = plan.get('due') if plan['on'] else None
        if plan['on'] == bool(self.status['shutdown']):
            return
        self.status['shutdown'] = plan['on']
        where = '' if here else ', chosen in another pair'
        if plan['on']:
            self.footnote(AWAY_NOTE)
            self.say('The PC shuts down once every pair is done', 'shutdown',
                     detail=f'on for every pair{where}; a 15-minute warning first, which you can cancel')
            return
        if AWAY_NOTE in self.status['footnotes']:
            self.status['footnotes'].remove(AWAY_NOTE)  # Never sent: nothing to take back.
        elif self.policy.begun() or self.status['mode'] == 'running':
            self.footnote(BACK_NOTE)
        if plan.get('reason') != 'powered off':
            self.say('The PC stays on when the pairs finish', 'shutdown', detail=f'off for every pair{where}')

    def foreign_check(self):
        """Another agent started inside a member's pane tried to report for it (its hooks wrote a marker): say so
        once per process, and tell the orchestrator, whose messages to that pane still reach the real member."""
        seen = self.status.setdefault('foreign_seen', [])
        for path in sorted(self.dir.glob('foreign-*.json')):
            data = read_json(path, {}) or {}
            key = f"{data.get('role')}:{data.get('pid')}"
            if key in seen or data.get('role') not in self.members:
                continue
            seen.append(key)
            role = data['role']
            command = str(data.get('command') or '')[:160]
            shape = FOREIGN_WORDS.get(relay_shape(self.config), FOREIGN_WORDS['pair'])
            self.say(f'Another agent is running inside the {role}\'s pane', 'problem',
                     detail=f"its messages are ignored; the {shape['relay']} keeps talking to its own " + role, message=command)
            notify(f'Agent relay — another agent runs inside the {role}\'s pane',
                   f"Process {data.get('pid')}: {command}\nThe {shape['relay']} ignores it. Close it if it should not be there.")
            conversation(self.dir, f'Relay · another agent inside the {role}\'s pane (ignored)', command or '(unknown)')
            # The agent's note names no command: that stays with the human's strip, notification and conversation.
            self.queue[self.lead].append({'kind': 'note', 'text': FOREIGN_NOTE.format(
                role=role, members=shape['members'], starts=shape['starts'])})

    def stuck_check(self):
        """Shutdown chosen: a running pair where nothing has happened for STUCK_QUIET, and nothing is waiting on a time
        (no PAIR-WAIT, no retry), is asked whether it is stuck; nothing for STUCK_ANSWER more and it stops, so it does
        not keep the PC on all night."""
        asked = self.status.get('stuck_asked')
        if not self.status['shutdown'] or self.status['mode'] != 'running':
            self.status.pop('stuck_asked', None)
            return
        now = time.time()
        quiet = min([self.quiet_for(role) for role in self.members] + [time.monotonic() - self.started])
        if asked and quiet < now - asked:
            self.status.pop('stuck_asked', None)  # Something happened since: it answered.
            return
        if quiet < STUCK_QUIET * TIME_SCALE or any(self.side[role] in ('working', 'delivering') for role in self.members):
            return
        timed = [w for w in self.status['waits'].values() if w.get('due') and w['due'] > now]
        timed += [f for f in self.status['failures'].values() if f.get('due') and f['due'] > now]
        if timed or self.pending or any(screen_busy(self.panes[role]) for role in self.members):
            return
        if not asked:
            nudge = self.policy.quiet_nudge(quiet)  # The member that owes work is asked.
            if nudge is None:
                return  # The policy's own wait is on (four agents: a pause, or the orchestrator's half hour).
            role, text = nudge
            self.status['stuck_asked'] = now
            self.queue[role].insert(0, {'kind': 'nudge', 'text': text})
            self.say(f'Nothing has happened in this pair for {minutes(round(quiet))}',
                     detail=f'the {role} is asked whether it is stuck; with no answer the pair stops, so the PC can go off')
        elif now - asked >= STUCK_ANSWER * TIME_SCALE:
            self.park(f'nothing happened for {minutes(round(quiet))}, and it did not answer the relay')

    def pause_reminder(self):
        """A pause the human did not choose is announced again, at most every half hour, while messages pile up."""
        if self.status['mode'] not in ('paused', 'waiting') or self.status['reason'] in ('by you', 'done'):
            return
        count = sum(len(q) for q in self.queue.values()) + self.policy.held_count()
        alerted = self.status.setdefault('alerted', {'at': time.time(), 'count': count})
        if count > alerted.get('count', 0) and time.time() - alerted.get('at', 0) >= PAUSE_REMINDER * TIME_SCALE:
            self.status['alerted'] = {'at': time.time(), 'count': count}
            notify(f"Agent relay — still {self.status['mode']} ({self.status['reason']}): {count} message"
                   f"{'s' if count != 1 else ''} waiting", 'Resume from right-click → Pairing agents → Relay controls.')

    # crashes
    def crashed(self, role, why):
        """An agent that ended without being quit (a crash, the out-of-memory killer): it is restarted on its
        conversation, at most a few times an hour, once memory allows."""
        now = time.time()
        recent = [moment for moment in self.status['restarts'].get(role, []) if now - moment < 3600]
        session = self.status['sessions'].get(role)
        spec = self.config['roles'][role]
        reason = ('it was not started by the relay and its conversation is unknown' if not session else
                  'restarts are turned off' if not RESTARTS_PER_HOUR else
                  f'it already restarted {len(recent)} times this hour' if len(recent) >= RESTARTS_PER_HOUR else
                  "a joined Codex reports no session end, so the relay cannot tell a crash from quitting"
                  if self.attached[role] and spec['agent'] == 'codex' and not spec.get('hooked') else '')
        if reason:
            self.restart_due.pop(role, None)
            self.side[role] = 'gone'
            self.status['mode'], self.status['reason'] = 'stopped', role + ' crashed'
            self.say(f'{self.label(role)} ended unexpectedly ({why}); not restarted, because {reason}. Relay stopped.', 'problem')
            notify(f'Agent relay — the {role} ended unexpectedly', 'The relay stopped. Look at its pane.')
            return
        free = memory_available()
        if free is not None and free < LOW_MEMORY:
            first = self.restart_due.get(role, (0, why, now + 600))[2]
            if now >= first:
                self.restart_due.pop(role, None)
                self.side[role] = 'gone'
                self.status['mode'], self.status['reason'] = 'stopped', role + ' crashed'
                self.say(f'Memory stayed low for 10 minutes, so the {role} was not restarted. Relay stopped.', 'problem')
                notify(f'Agent relay — the {role} ended unexpectedly', 'Memory stayed low, so the relay did not restart it.')
                return
            if role not in self.restart_due:
                self.say(f'The {role} ended unexpectedly ({why}); memory is low, so the restart waits for it.')
            self.restart_due[role] = (now + 30, why, first)
            self.side[role] = 'gone'
            return
        self.restart_due.pop(role, None)
        recent.append(now)
        self.status['restarts'][role] = recent
        was_working = self.side[role] in ('working', 'gone')
        if self.strategy is not None:
            self.strategy.restarted(role, was_working)  # What the restart means for work in flight is the strategy's.
        else:
            item = self.pending.pop(role, None)
            if item:
                self.queue[role].insert(0, {**item['item'], 'composed': item['text']})  # Never started: sent again unchanged.
            elif was_working or self.policy.owes(role, 'restart'):
                self.queue[role].insert(0, {'kind': 'nudge', 'text': self.policy.relay_note('restarted', role)})
        for table in (self.interrupting, self.frozen, self.idle_since, self.after_you, self.status['failures']):
            table.pop(role, None)
        self.leaving.pop(role, None)
        command = shlex.join([sys.executable, str(BIN), 'run-agent', '--role', role, '--resume', session, str(self.dir)])
        tmux('respawn-pane', '-k', '-t', self.panes[role], '-c', self.config['folder'], command, check=False)
        self.side[role], self.origin[role] = 'starting', None
        self.restarting[role] = time.monotonic()
        self.say(f'The {role} ended unexpectedly; restarting it on the same conversation',
                 detail=f'{why}; restart {len(recent)} of {RESTARTS_PER_HOUR} this hour')
        if len(recent) == 1:
            notify(f'Agent relay — restarted the {role}', 'It ended unexpectedly; the relay restarted it on the same conversation.')

    def restarts(self):
        """A restart waiting for memory, and a restarted agent that never said it was up."""
        now = time.time()
        for role, (due, why, _) in list(self.restart_due.items()):
            if now >= due:
                self.crashed(role, why)
        for role, since in list(self.restarting.items()):
            if self.side[role] == 'starting' and time.monotonic() - since > 30:
                # Codex reports its start only with its first message; the screen check still guards the paste.
                # The restart stays expected (its start is not a switch of conversation) until that message.
                self.side[role] = 'idle'
            elif time.monotonic() - since > 600:
                del self.restarting[role]

    # events
    def handle(self, event):
        role, name = event.get('role'), event.get('hook_event_name')
        if role not in self.members:
            return
        # The event's own name (its file), which a policy with a journal records so one event is applied once.
        self.event_id = event.get('event_id')
        if event.get('model'):
            self.status['models'][role] = event['model']
        self.last_event[role] = time.monotonic()
        self.idle_since.pop(role, None)
        self.frozen.pop(role, None)
        if name == REFUSED_EVENT:
            # A command of this member's was refused before it ran: a sign of life, and a line for the person in fixed
            # words, before any strategy sees it; no turn state changes (decision: relay-power-off-guard).
            what = REFUSED_WORDS.get(str(event.get('action')), REFUSED_OTHER)
            self.say(REFUSED_LINE.format(role=role, what=what), 'problem', detail=REFUSED_DETAIL)
            return
        if self.strategy is not None and self.strategy.handle(event):
            return  # The strategy updates the conversation a restart carries on, from the events it accepts only.
        if event.get('session_id'):
            self.status['sessions'][role] = event['session_id']  # The conversation a restart carries on.
        if name == 'Exited':
            if event.get('returncode') not in (0, None) and role not in self.leaving and self.status['mode'] != 'stopped':
                self.crashed(role, f'exit code {event["returncode"]}')
                return
            self.side[role] = 'gone'
            self.status['mode'], self.status['reason'] = 'stopped', role + ' exited'
            self.say(self.label(role) + ' exited. Relay stopped; ' + self.policy.OTHERS_RUN + '.', 'problem')
        elif name == 'UserPromptSubmit':
            self.prompt(role, event.get('prompt') or '', event)
        elif name == 'Stop':
            self.background[role] = [task for task in event.get('background_tasks') or []
                                     if isinstance(task, dict) and task.get('status') == 'running']
            self.crons[role] = {str(cron.get('prompt') or '').strip() for cron in event.get('session_crons') or []
                                if isinstance(cron, dict)}
            self.reply(role, clean(event.get('last_assistant_message') or '').strip())
        elif name == 'UrgentRead':
            self.policy.urgent_read(role)
        elif name == 'StopFailure':
            self.failed(role, str(event.get('error') or 'unknown'),
                        clean(event.get('error_details') or event.get('last_assistant_message') or '').strip())
        elif name == 'Interrupt':
            self.interrupted(role)
        elif name == 'SessionStart':
            self.session_start(role, event.get('source'))
        elif name == 'SessionEnd' and event.get('reason') not in ('clear', 'resume'):
            self.leaving[role] = time.monotonic()  # Quitting; the pane check confirms it.

    def prompt(self, role, text, event=None):
        # The turn that starts with the relay's message carries its first words; any other turn leaves
        # the delivery waiting. A header alone also marks the relay's words (a launched agent's first prompt).
        event = event or {}
        pending = self.pending.get(role)
        ours = pending is not None and (not text.strip() or pending['signature'] in words(text))
        if ours:
            del self.pending[role]
            self.answering[role] = pending.get('item')
            self.policy.turn_started(role, pending.get('item'))
        relayed = ours or bool(RELAYED.search(text[:400]))
        # A check-in Claude scheduled for itself arrives as plain text; its last turn end listed it.
        automatic = not relayed and (bool(AUTOMATIC.match(text)) or bool(text.strip() and text.strip() in self.crons[role]))
        if not self.setup_sent[role]:
            self.origin[role] = 'before'
        elif automatic:
            # The agent's own notice continues its work for the relay when it owes work (the policy says);
            # otherwise the turn is its own and its reply goes nowhere.
            if self.origin[role] is None:
                self.origin[role] = self.policy.automatic_origin(role)
        elif not relayed:
            if self.side[role] == 'working' and self.origin[role] in ('relay', 'auto'):
                # Typed while a relay turn runs. Claude may queue it and run it as the next turn, yet report the prompt
                # at once (Haiku test: the coder's report was kept from the orchestrator as an answer to
                # the human, and its answer to the human went on as the report). The turn's end checks the transcript.
                self.queued_you[role] = (event.get('transcript_path'), event.get('prompt_id'), self.origin[role], text)
            self.origin[role] = 'you'  # An answer to the human stays with the human.
            if self.status['failures'].pop(role, None) is not None:  # The human has taken over: no retry on top of them.
                self.policy.taken_over(role)  # What the failed turn was on is now uncertain (the shape says).
            if event.get('prompt_id') and event.get('transcript_path'):
                self.unsure[role] = (event['transcript_path'], event['prompt_id'])  # Checked against the transcript at its end.
        elif self.origin[role] is None:
            self.origin[role] = 'relay'
        self.side[role] = 'working'
        self.restarting.pop(role, None)
        if relayed:
            self.after_you.pop(role, None)
        if relayed or automatic or not self.setup_sent[role]:
            return
        self.last_human = self.heard_human[role] = time.monotonic()
        conversation(self.dir, 'You → ' + role.title(), text)
        self.say('You messaged the ' + role + '.')
        self.policy.human_typed(role, text)  # What the human's own message changes, if anything (the shape says).

    def reply(self, role, text):
        """A turn ended. If the human typed while a relay turn ran, Claude's transcript says whose turn this was: the
        relay's when their message runs later (that next turn is theirs) or was folded into this one; theirs when they
        stopped the relay's turn with Esc and started their own. Without a transcript it is theirs, as before."""
        queued = self.queued_you.pop(role, None)
        place = human_prompt_place(queued[0], queued[1], text, queued[3]) if queued else None
        if place in ('later', 'folded'):
            self.origin[role] = queued[2]
            self.unsure.pop(role, None)
        if place == 'folded':
            self.policy.folded(role)  # Its reply may hold words for the human and for the relay.
        try:
            self.turn_ended(role, text)
        finally:
            if place == 'later':
                self.origin[role], self.side[role] = 'you', 'working'
                self.unsure[role] = (queued[0], queued[1])

    def turn_ended(self, role, text):
        """Whose turn it was and whether the member is ready; then the policy decides what the reply means and where
        it goes, given its origin and the message it answers."""
        origin, self.origin[role] = self.origin[role], None
        unsure = self.unsure.pop(role, None)
        answering = self.answering.pop(role, None)
        if origin == 'you' and unsure and transcript_origin(*unsure) == 'automatic':
            # Claude's transcript says nobody typed it (a scheduled check-in, a notice): the agent's own work.
            origin = self.policy.automatic_origin(role)
        self.side[role] = 'idle'
        self.status['failures'].pop(role, None)
        if role in self.interrupting:  # An agent may confirm the relay's Esc with an empty Stop.
            del self.interrupting[role]
            conversation(self.dir, role.title() + ' (stopped by the relay)', text or '(no reply text)')
            self.stalled(role, 'stuck')
            return
        if origin is None and not text and time.monotonic() - self.stall_time.get(role, -60) < 60:
            return  # A late confirmation of a stall the watchdog already handled.
        if origin is None:
            # No turn start was seen, so this turn may well have been the relay's message.
            answering = (self.pending.pop(role, None) or {}).get('item') or answering
        ready = role + '_ready'
        if not self.setup_sent[role] or origin == 'before' or (origin is None and self.attached[role] and not self.status[ready]):
            self.say(f'The {role} finished a turn from before the pair', detail='not forwarded')
            return
        if not self.status[ready] and origin != 'relay':
            self.say(f'The {role} answered you before its READY', detail='that reply stays with you')
            return
        if not self.status[ready]:
            self.status[ready] = True
            if self.policy.became_ready(role, text):
                return  # Its answer to the brief, which goes nowhere.
        if self.status['mode'] == 'stopped':
            conversation(self.dir, role.title() + ' (not forwarded)', text or '(no reply text)')
            return
        self.policy.turn_ended(role, origin, text, answering)

    def failed(self, role, error, details=''):
        """A turn that stopped on an API error: try it again later, or pause when waiting cannot help."""
        origin, self.origin[role] = self.origin[role], None
        self.side[role] = 'idle'
        self.interrupting.pop(role, None)
        conversation(self.dir, f'{role.title()} · stopped on an error ({error})', details or '(no details)')
        for_relay = origin == 'relay' or (origin is None and self.policy.owes(role, 'relay-turn'))
        # What the relay runs on (the policy says: in a pair the orchestrator, and a coder that still owes a report) is
        # tried again whoever started the turn (overnight the orchestrator's own work sat in
        # Error for 76 minutes, because the human had started that turn). One only talking to the human is left to them.
        if self.status['mode'] == 'stopped' or not (for_relay or self.policy.owes(role, 'retry')):
            self.say(f'The {role} stopped on an error', detail=error)
            return
        failure = self.status['failures'].get(role) or {'count': 0, 'since': time.time()}
        failure.update(count=failure['count'] + 1, error=error, kind=failure_kind(error))
        self.status['failures'][role] = failure
        wait = retry_wait(failure['kind'], failure['count'])
        if wait is None:
            failure['due'] = None  # Tried again when you resume.
            self.wait('error', f'The {role} stopped on an error ({error}). Look at its pane, then Resume.')
            return
        if not for_relay:
            # A turn the human started (or one the relay did not see start) waits until they have been quiet with that
            # agent for ENDED_SECONDS; writing to it before then takes over from the retry, as for any failure.
            wait = max(wait, ENDED_SECONDS - (time.monotonic() - self.heard_human.get(role, -1e9)))
        failure['due'] = time.time() + wait
        self.say(f'The {role} stopped on an error ({error}); trying again in {minutes(round(wait))}'
                 + ('.' if for_relay else ' unless you write to it first.'))
        if failure['kind'] == 'rate_limit' and failure['count'] == 1:
            notify(f'Agent relay — the {role} hit a usage limit',
                   'The relay keeps trying by itself and carries on when the limit resets.')

    def retries(self):
        """Send each failed turn's retry note once its wait is over."""
        if self.status['mode'] != 'running':
            return
        for role, failure in self.status['failures'].items():
            due = failure.get('due')
            if due is None or time.time() < due or self.side[role] != 'idle' or role in self.pending:
                continue
            failure['due'] = None
            self.queue[role].insert(0, {'kind': 'nudge', 'text': self.policy.relay_note('retry', role).format(
                error=failure['error'])})
            self.say(f'Trying the {role} again after the error ({failure["error"]}).')

    def interrupted(self, role):
        """Codex reports Esc as Interrupt, with no Stop."""
        if role in self.interrupting:
            del self.interrupting[role]
            conversation(self.dir, role.title() + ' (stopped by the relay)', '(interrupted)')
            self.stalled(role, 'stuck')
        elif self.side[role] == 'working' and time.monotonic() - self.stall_time.get(role, -60) >= 60:
            # Your Esc. The turn counts as ended without a reply: unless you write to the agent, it gets
            # a note to carry on after ENDED_SECONDS, as a Claude does after Esc.
            self.say(f"The {role}'s turn was interrupted.")

    def session_start(self, role, source):
        if role in self.restarting and source in ('resume', 'startup'):
            # The relay's own restart after a crash, on the same conversation: not a switch to another one.
            # Codex reports it only when its first message arrives, so the agent may already be at work.
            del self.restarting[role]
            if self.side[role] == 'starting':
                self.side[role] = 'idle'
            self.say(f'The {role} is back.')
            return
        if source == 'compact':
            if not self.attached[role]:
                return  # A launched agent's brief is its system prompt, which compacting keeps.
            if self.side[role] == 'working':
                # Compacted mid-turn: that turn carries on, and the next message to it carries a reminder.
                self.status['reminders'][role] = self.policy.relay_note('remind', role)
                self.say(f"The {role}'s conversation was compacted", detail='its next message reminds it of the relay')
            else:
                # Compacted between turns (/compact): the brief may be gone, and the next message may be
                # yours, so it gets the brief again now. Its READY is not forwarded.
                self.queue[role] = [item for item in self.queue[role] if item['kind'] != 'setup']
                self.queue[role].insert(0, {'kind': 'setup', 'handshake': True,
                                            'text': setup_text(self.config, role, extra=self.policy.reminders_for(role),
                                                               again=self.policy.begun())})
                self.status['reminders'].pop(role, None)
                self.rebriefed[role] = 'compact'
                self.say(f"The {role}'s conversation was compacted", detail=f'it gets the {self.policy.BRIEF} again')
        elif source in ('clear', 'resume'):
            self.cleared(role, 'cleared' if source == 'clear' else 'switched to another conversation')

    def cleared(self, role, what):
        """/clear or /resume: the agent no longer knows the step it was on, and a joined one not even the pair."""
        self.side[role], self.origin[role] = 'idle', None
        for table in (self.interrupting, self.after_you, self.frozen, self.idle_since,
                      self.status['failures'], self.status['reminders']):
            table.pop(role, None)
        self.queue[role] = [item for item in self.queue[role] if item['kind'] not in ('nudge', 'setup')]
        if self.attached[role]:
            self.setup_sent[role], self.status[role + '_ready'] = False, False
            self.queue[role].insert(0, {'kind': 'setup', 'text': setup_text(self.config, role)})
        again = f' It gets the {self.policy.BRIEF} again.' if self.attached[role] else ''
        if not self.policy.cleared(role, what, again):  # Work it owed goes back to whoever decides next.
            self.say(f"The {role}'s conversation was {what}." + again)

    def send(self, role, text):
        """Paste the message into the agent's pane and press Enter, under the guard (guarded()); returns 'paste'. A
        joined Codex whose conversation is known gets it through Codex's own queue instead ('queue'): that never
        touches what you may be typing in its composer, and never lands inside a running turn. NotTyped: nothing was
        written; Held: a paste may be in the box, Enter was not pressed."""
        target = self.panes[role]
        # Never type into a pane whose agent has quit back to the shell: the shell would run the text.
        if tmux('display-message', '-p', '-t', target, '#{pane_current_command}', check=False).stdout.strip() in SHELLS | {''}:
            raise AgentGone(role)
        watcher = self.watching.get(role)
        if watcher and watcher.thread:
            try:
                result = run([binary('codex'), 'queue', '--thread', watcher.thread, '--message', text],
                             check=False, timeout=30, cwd=self.config['folder'])
                if result.returncode == 0:
                    return 'queue'
                problem = (result.stderr or result.stdout).strip().splitlines()[-1:] or ['no output']
            except subprocess.TimeoutExpired:
                return 'queue'  # It may well have been queued: never send it twice.
            except (OSError, ValueError) as exc:
                problem = [str(exc)]
            self.say("Codex's queue did not take the message, so it is pasted instead", detail=problem[0][:160])
        return self.guarded(role, text)

    def deliver(self):
        """Send each agent its next message once it is free, and make sure the message started a turn.

        A delivery is confirmed only by the turn whose prompt carries its first words. While the agent
        is busy (its own turn, or one of yours) the delivery waits; after 45 seconds (90 for Codex's queue)
        the relay pauses rather than lose it. Enter is pressed once, by the guard: never a second time
        (decision: the-relay-does-not-type-over-a-draft). A paste the guard held waits for you, with no timeout."""
        now = time.monotonic()
        for role, item in list(self.pending.items()):
            if item['via'] == 'held':
                continue  # A paste may be in the box: you check it; it is never typed again.
            if screen_busy(self.panes[role]):
                item['busy'] = now  # A turn is running; the message may still be waiting behind it.
                continue
            quiet = now - max(item['since'], item.get('busy', 0))
            if quiet >= (45 if item['via'] == 'paste' else 90):
                if self.policy.undelivered(role, item):
                    continue  # The policy took it (four agents: held, never typed again; the orchestrator decides).
                del self.pending[role]
                self.queue[role].insert(0, {**item['item'], 'composed': item['text']})  # Sent again exactly as it was.
                self.side[role] = 'idle'
                self.status['mode'], self.status['reason'] = 'paused', 'delivery failed'
                goal = ' (A Codex working toward a /goal takes no queued messages: pause or clear the goal.)' \
                    if item['via'] == 'queue' else ''
                self.say(f'The {role} did not take the message. Check its pane for a question, then Resume.' + goal, 'problem')
                notify('Agent relay — could not reach the ' + role, 'Check its pane, then resume the relay.')
        if self.status['mode'] != 'running':
            return
        for role in self.members:
            if not self.queue[role] or role in self.pending or self.side[role] != 'idle':
                continue
            if screen_busy(self.panes[role]):
                continue  # Still answering someone: a paste now would land inside that turn.
            watcher = self.watching.get(role)
            if not (watcher and watcher.thread) and not self.box_ready(role):
                continue  # The input box is not seen empty and still yet: nothing is typed over a draft.
            item = self.queue[role][0]
            text = self.policy.compose(role, item)
            try:
                via = self.send(role, text)
            except subprocess.CalledProcessError:
                continue
            except NotTyped:
                continue  # Nothing was written: the message stays first in line.
            except Held as held:
                self.queue[role].pop(0)
                self.pending[role] = {'since': time.monotonic(), 'retried': True, 'item': item, 'text': text,
                                      'via': 'held', 'signature': signature(text)}
                self.side[role] = 'delivering'
                self.told_held(role, held.reason)
                continue
            except AgentGone:
                self.status['mode'], self.status['reason'] = 'stopped', role + ' is not running'
                self.say(f'The {role} pane is back at a shell, so the relay stopped instead of typing into it.', 'problem')
                return
            self.queue[role].pop(0)
            self.pending[role] = {'since': time.monotonic(), 'retried': False, 'item': item, 'text': text,
                                  'via': via, 'signature': signature(text)}
            self.side[role] = 'delivering'
            kind, again = item['kind'], bool(item.get('composed'))
            if not again:
                self.status['reminders'].pop(role, None)  # It went with this message (or the brief).
            if kind == 'setup':
                self.setup_sent[role] = True
                if item.get('handshake'):
                    self.status[role + '_ready'] = False  # Its reply to the brief is a READY again.
                self.say(f'Sent the {self.policy.BRIEF} to the {role}.')
                continue
            if kind == 'nudge':
                self.say(f'Relay → {role.title()}', detail='note', message=item['text'])
                continue
            self.policy.delivered(role, item, again, text)  # What it means for the turn, and its strip line.

    def control(self):
        folder = self.dir / 'control'
        # A control (your click in the menu) is removed only once it has been applied. Before 2026-12-10 it was removed
        # first, so a crash or an error between the two lost the click without a trace (Codex's review). One whose
        # handling raises is set aside (control/failed/) and you are told which click did not take.
        for path in sorted(folder.glob('*.json')) if folder.is_dir() else []:
            data = read_json(path)
            if not isinstance(data, dict) or not data.get('command'):
                if self.unreadable(path):
                    self.set_aside(path, 'A control', 'its file could not be read')
                continue
            command = data['command']
            self.event_id = 'control:' + path.name
            try:
                self.apply_control(command, data)
            except Exception as exc:
                self.set_aside(path, f'Your "{command}"', f'{type(exc).__name__}: {exc}')
                raise
            path.unlink(missing_ok=True)

    def apply_control(self, command, data):
        if command == 'answer' and 'question' in data and not self.policy.NUMBERED_QUESTIONS:
            # An answer naming a question by number, to a relay whose questions have none (a pair, four on version 2):
            # it would reach the orchestrator whatever was asked, so it reaches nobody (review round 2, finding 6).
            self.say(f"Your answer was not sent: this relay's questions have no numbers (#{data['question']}). "
                     'Answer from its relay controls.', 'problem')
            return
        if command in self.policy.OWN_CONTROLS:
            self.policy.control(command, data)  # A shape that pauses, resumes and ends its own way (four agents).
        elif command in ('shutdown-on', 'shutdown-off', 'shutdown-cancel'):
            set_shutdown(command == 'shutdown-on', by=self.config.get('id', ''), reason='by you')
            self.sync_shutdown(here=True)
        elif command == 'pause' and self.status['mode'] == 'running':
            self.status['mode'], self.status['reason'] = 'paused', 'by you'
            self.say('Paused. Replies are held until you resume; you can talk to either agent.', 'paused')
        elif command == 'resume' and self.status['mode'] in ('paused', 'waiting'):
            self.resume()
        elif command == 'stop':
            self.status['mode'], self.status['reason'] = 'stopped', 'by you'
            self.say('Relay stopped. Both agents keep running as normal chats.')
        else:
            self.policy.control(command, data)  # The shape's own: answering its question, skipping a report.

    def startup_warning(self):
        stuck = self.policy.slow_starters()
        if stuck and not self.warned and time.monotonic() - self.started > 25:
            self.warned = True
            self.say('Still waiting for the ' + ' and '.join(stuck) + ' to start. If its pane shows a question '
                     '(folder trust or hook review), answer it there.')

    def refresh_attached(self):
        """Until a joined agent gets its brief, its pane state says whether it is free."""
        for role in self.members:
            if self.attached[role] and not self.setup_sent[role] and role not in self.pending:
                waiting = busy(pane_info(self.panes[role])) or screen_busy(self.panes[role])
                self.side[role] = 'busy' if waiting else 'idle'
                if waiting and role not in self.busy_warned and time.monotonic() - self.started > 20:
                    self.busy_warned.add(role)
                    self.say(f'Waiting for the {role} to finish its current turn before it joins.')

    def watchdog(self):
        """Overnight nobody is there to press Esc or say "carry on", so the relay does.

        A turn that ended without its Stop hook (Esc on Claude) gets a note after ENDED_SECONDS of idle screen.
        A busy screen frozen for STUCK_SECONDS (a hung command) is stopped with Esc, then gets a note.
        The same agent stalling twice on one step goes where the policy says (a pair: the orchestrator decides for
        the coder; an orchestrator stalling twice pauses it)."""
        now = time.monotonic()
        if now - self.watched < min(20, ENDED_SECONDS / 4, STUCK_SECONDS / 4):
            return
        self.watched = now
        self.policy.after_you_check(now)  # A member that owed work and answered the human instead is reminded.
        for role in self.members:
            pane = self.panes[role]
            if self.side[role] != 'working' or self.status['mode'] != 'running':
                self.idle_since.pop(role, None)
                self.frozen.pop(role, None)
                continue
            if role in self.interrupting:
                # Claude reports no Stop after Esc: an idle screen, or 15 seconds, says the step has stopped.
                if not screen_busy(pane) or now - self.interrupting[role] > 15:
                    del self.interrupting[role]
                    self.stalled(role, 'stuck')
                continue
            if screen_busy(pane):
                self.idle_since.pop(role, None)
                screen = screen_print(pane)
                print_, since = self.frozen.get(role, (None, now))
                if screen != print_:
                    self.frozen[role] = (screen, now)
                elif now - since >= STUCK_SECONDS and self.quiet_for(role) >= STUCK_SECONDS:
                    self.frozen.pop(role, None)
                    self.say(f'The {role} has shown no change for {minutes(STUCK_SECONDS)}; stopping that step.')
                    tmux('send-keys', '-t', pane, 'Escape', check=False)
                    self.interrupting[role] = now
                continue
            self.frozen.pop(role, None)
            since = self.idle_since.setdefault(role, now)
            if now - since >= ENDED_SECONDS and self.quiet_for(role) >= ENDED_SECONDS:
                self.idle_since.pop(role, None)
                error = screen_error(pane) if self.config['roles'][role]['agent'] == 'codex' else ''
                if error:
                    self.failed(role, error_name(error), error)  # A Codex turn that failed: its hooks never said.
                else:
                    self.stalled(role, 'ended')

    def beat(self, role):
        try:
            return (self.dir / f'heartbeat-{role}').stat().st_mtime
        except OSError:
            return 0

    def quiet_for(self, role):
        """Seconds since the agent last showed it was working: any event, a tool call, a new Codex turn item."""
        try:
            beat = time.time() - (self.dir / f'heartbeat-{role}').stat().st_mtime
        except OSError:
            beat = float('inf')
        return min(beat, time.monotonic() - self.last_event.get(role, float('-inf')))

    def stalled(self, role, kind):
        """Send the stalled agent back to work, unless it already stalled on this step."""
        self.side[role], self.origin[role] = 'idle', None
        self.stall_time[role] = time.monotonic()
        self.policy.stalled(role, kind)

    def panes_alive(self):
        if time.monotonic() - self.checked < (1 if self.leaving else 3):
            return True
        self.checked = time.monotonic()
        for role, since in list(self.leaving.items()):
            if not running_agent(pane_info(self.panes[role])):
                self.leaving.clear()
                self.side[role] = 'gone'
                self.status['mode'], self.status['reason'] = 'stopped', role + ' exited'
                self.say(self.label(role) + ' exited. Relay stopped; ' + self.policy.OTHERS_RUN + '.', 'problem')
                return False
            if self.checked - since > 20:
                del self.leaving[role]  # Still running: it did not quit after all.
        for role in self.members:
            if tmux('display-message', '-p', '-t', self.panes[role], '#{pane_id}', check=False).returncode:
                self.status['mode'], self.status['reason'] = 'stopped', role + ' pane closed'
                self.say('The ' + role + ' pane closed. Relay stopped.', 'problem')
                return False
        for role in self.members:
            # A joined Claude reports through the workspace hook, so no exit code says it crashed: its pane is
            # back at the shell without its session having ended.
            if (self.attached[role] and self.config['roles'][role]['agent'] == 'claude' and self.setup_sent[role]
                    and self.side[role] not in ('gone', 'starting') and role not in self.leaving and role not in self.restarting):
                info = pane_info(self.panes[role])
                if info['pane_current_command'] in SHELLS and not running_agent(info):
                    self.crashed(role, 'its session ended without quitting')
                    return self.status['mode'] != 'stopped'
        return True

    def set_aside(self, path, what, why):
        """An input that could not be applied leaves the queue for a failed/ folder beside it, and the strip and a
        notification say so. It is never filed with the applied ones and never applied twice."""
        failed = path.parent / 'failed'
        with contextlib.suppress(OSError):
            failed.mkdir(exist_ok=True)
            path.replace(failed / path.name)
        self.say(f'{what} could not be applied and was set aside', 'problem',
                 detail=f'{why}; kept in {path.parent.name}/failed/{path.name}')
        notify('Agent relay — ' + what[0].lower() + what[1:] + ' could not be applied', why)

    def unreadable(self, path):
        """Whether an input that cannot be read has waited long enough to give up on: a file still being written reads
        whole a moment later, an empty one left by a power cut never does."""
        try:
            return time.time() - path.stat().st_mtime > UNREADABLE_AFTER
        except OSError:
            return False  # Gone meanwhile.

    def take_events(self, events, done):
        """Apply each waiting hook event, then archive it. Before 2026-12-10 the file went to done/ first, so a crash
        or an error between the two lost the event without a trace (Codex's review of the four-agent redesign). Now an
        event is archived only once it has been applied; one whose handling raises is set aside (events/failed/) and
        the error goes on to the loop, which says so and carries on with the rest; one that cannot be read waits a few
        seconds and is then set aside too."""
        for path in sorted(events.glob('*.json')):
            event = read_json(path)
            if not isinstance(event, dict) or not event:
                if self.unreadable(path):
                    self.set_aside(path, 'An event', 'its file could not be read')
                continue
            event.setdefault('event_id', path.name)  # Unique per event file: a journal applies it once.
            try:
                self.handle(event)
            except Exception as exc:
                self.set_aside(path, f"An event from the {event.get('role') or 'agents'} ({event.get('hook_event_name') or 'unknown'})",
                               f'{type(exc).__name__}: {exc}')
                raise
            path.replace(done / path.name)

    def step(self, events, done):
        if self.strategy is not None:
            return self.strategy.step(events, done)  # Only the strategy's timers run, and it calls the shared parts.
        self.control()
        for watcher in self.watchers:
            watcher.poll()
        self.take_events(events, done)
        self.refresh_attached()
        self.retries()
        self.restarts()
        self.policy.early_timers()
        self.foreign_check()
        self.checkins()
        self.policy.late_timers()
        self.deliver()
        self.pause_reminder()
        self.sync_shutdown()
        self.away()
        self.stuck_check()
        self.startup_warning()
        self.watchdog()
        self.panes_alive()
        self.save()

    # shutting down when the pair is done
    def power_off(self):
        """The shutdown is on (for every pair) and this pair is done or parked: the PC goes off once every pair is done
        and nothing else works (no agent mid-turn, no agent-budget job still working), after one 15-minute warning for
        the whole PC (the first pair to finish must not decide for the others). One finished
        relay leads the countdown; the others wait and take over if it goes. Keep the PC on, in the notification or in
        any pair's controls, switches the shutdown off for every pair. The Workspace layout is saved first; a save that
        fails, times out or cannot start keeps the PC on. Every way out releases the leader lock and clears the
        countdown."""
        try:
            self.count_down_and_power_off()
        finally:
            leader = self.__dict__.pop('shutdown_leader', None)
            if leader is not None:
                leader.close()
            if self.status.get('shutdown_due') is not None:
                self.status['shutdown_due'] = None
                self.save()

    def count_down_and_power_off(self):
        import fcntl
        done = self.status['reason'] == 'done'
        leader, notice, blockers, checked, tried, due = None, None, None, -1e9, -1e9, None
        self.say('The PC shuts down once every pair is done', 'shutdown', detail='this pair is done; the others are checked')

        def warn(when):
            try:
                return subprocess.Popen(['notify-send', '-a', 'Agent relay', '-i', 'system-shutdown', '-u', 'critical', '-w',
                                         '-A', 'cancel=Keep the PC on',
                                         f'Agent pair {"finished" if done else "stopped: it needs you"} — shutting down at '
                                         f'{clock(when)}',
                                         ('Every pair is done.' if done else "Every pair is done or needs you; what this one "
                                          "needs is in the orchestrator's last message.")
                                         + ' Choose Keep the PC on to cancel, for every pair.'],
                                        stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
                                        text=True, start_new_session=True)
            except OSError:
                return None

        try:
            while True:
                cancel = False
                if notice is not None and notice.poll() is not None:
                    cancel = 'cancel' in (notice.stdout.read() or '')
                    notice = None  # Closed without the button: the countdown goes on.
                folder = self.dir / 'control'
                for path in sorted(folder.glob('*.json')) if folder.is_dir() else []:
                    command = (read_json(path, {}) or {}).get('command')
                    path.unlink(missing_ok=True)
                    cancel = cancel or command in ('shutdown-cancel', 'shutdown-off')
                if cancel:
                    set_shutdown(False, by=self.config.get('id', ''), reason='kept on')
                plan = shutdown_plan()
                if not plan['on']:
                    self.status['shutdown'], self.status['shutdown_due'] = False, None
                    self.save()
                    if plan.get('reason') != 'powered off':
                        self.say('Shutdown cancelled', 'shutdown', detail='the PC stays on, for every pair')
                    return
                if leader is None and time.monotonic() - tried >= 5:
                    tried = time.monotonic()
                    STATE.mkdir(parents=True, exist_ok=True)
                    handle = open(STATE / 'shutdown.leader', 'a')
                    try:
                        fcntl.flock(handle, fcntl.LOCK_EX | fcntl.LOCK_NB)
                        leader = self.shutdown_leader = handle
                    except OSError:
                        handle.close()  # Another finished pair leads the countdown.
                if leader is None:
                    if self.status.get('shutdown_due') != plan.get('due'):
                        self.status['shutdown_due'] = plan.get('due')
                        self.save()
                    time.sleep(1)
                    continue
                if time.monotonic() - checked >= 15 or (due and time.time() >= due):
                    checked = time.monotonic()
                    found = self.other_activity()
                    if found != blockers:
                        blockers = found
                        if found:
                            self.say('The PC shuts down once the other work is done', 'shutdown', detail='; '.join(found))
                    if found and due:
                        due = None  # Something works again: a fresh warning once it is done.
                        set_shutdown_due(None)
                        if notice is not None and notice.poll() is None:
                            notice.terminate()
                        notice = None
                    elif not found and not due:
                        due = time.time() + SHUTDOWN_DELAY * TIME_SCALE
                        set_shutdown_due(due)
                        self.say(f'The PC shuts down at {clock(due)}', 'shutdown',
                                 detail='to keep it on: Keep the PC on in the notification, or right-click → Pairing agents → Relay controls')
                        notice = warn(due)
                    elif not found and time.time() >= due:
                        break
                if self.status.get('shutdown_due') != due:
                    self.status['shutdown_due'] = due
                    self.save()
                if due:
                    self.flash()
                time.sleep(1)
        finally:
            self.flash(on=True)
            if notice is not None and notice.poll() is None:
                notice.terminate()
        # Off again before the PC goes, so the next pairs do not inherit it.
        set_shutdown(False, by=self.config.get('id', ''), reason='powered off')
        self.status['shutdown_due'] = None
        self.save()
        self.say('Saving the Workspace layout, then shutting down.', 'shutdown')
        problem = None
        try:
            saved = run(shlex.split(os.environ.get('AGENT_PAIR_SAVE_COMMAND', 'systemctl --user start workspace-save.service')),
                        check=False, timeout=120)
            if saved.returncode:
                problem = (saved.stderr or saved.stdout or '').strip() or f'exit code {saved.returncode}'
        except subprocess.TimeoutExpired:
            problem = 'the save took longer than two minutes'
        except (OSError, ValueError) as exc:
            problem = f'the save could not start: {exc}'
        if problem:
            # The layout is what a reopen restores: without it the PC stays on (the switch is already off).
            self.say('The Workspace layout could not be saved, so the PC stays on', 'problem', detail=str(problem)[:200])
            notify('Agent relay — the PC stays on', 'The Workspace layout could not be saved: ' + str(problem)[:300])
            return
        try:
            result = run(shlex.split(os.environ.get('AGENT_PAIR_POWEROFF', 'systemctl poweroff')), check=False, timeout=60)
            problem = result.returncode and ((result.stderr or result.stdout).strip() or f'exit code {result.returncode}')
        except (OSError, subprocess.TimeoutExpired) as exc:
            problem = str(exc)
        if problem:
            self.say('Could not shut down: ' + str(problem)[:200], 'problem')
            notify('Agent relay — could not shut down', str(problem)[:300])

    def flash(self, on=None):
        """Ghostty draws no blinking text, so the countdown flag flashes by itself: amber, then dark, each second.
        The pane labels are redrawn at once, through a status refresh of each client showing this session."""
        pane = os.environ.get('TMUX_PANE')
        if not pane:
            return
        self.flash_dim = (not getattr(self, 'flash_dim', False)) if on is None else not on
        option(pane, '@pair_flag_dim', '1' if self.flash_dim else '')
        session = tmux('display-message', '-p', '-t', pane, '#{session_id}', check=False).stdout.strip()
        for client in tmux('list-clients', '-t', session, '-F', '#{client_name}', check=False).stdout.split() if session else []:
            tmux('refresh-client', '-S', '-t', client, check=False)

    def other_activity(self):
        """What a shutdown waits for: another pair still running (its relay alive), an agent anywhere in the middle of a
        turn, or a job started through agent-budget that is still working."""
        found = []
        for folder in sorted((STATE / 'pairs').glob('*')):
            if folder == self.dir:
                continue
            status, config = read_json(folder / 'status.json', {}), read_json(folder / 'config.json', {})
            relay = config.get('relay_pane') or ''
            try:
                fresh = time.time() - (folder / 'status.json').stat().st_mtime < 300  # A live relay saves it each second.
            except OSError:
                fresh = False
            four = relay_shape(config) in ('three', 'four')
            # A relay waiting for the human's answer still counts where it goes on by itself once the PC is set to shut
            # down: four agents (their orchestrator decides alone after half an hour, FourPolicy.tick) and every
            # version 4 relay of either shape (its blocking question expires: decision question-under-shutdown).
            # A pair under the older rules parks instead, so it does not keep the PC on.
            going = status.get('mode') == 'running' or ((four or status.get('protocol') == 4)
                                                        and status.get('mode') == 'waiting'
                                                        and status.get('reason') == 'needs you')
            holds = status.get('holds_pc')
            if isinstance(holds, dict):   # every release since v4.1.1 says it (decision: relays-keep-their-release)
                going = bool(holds.get('on'))
            unknown = not status and (folder / 'status.json').exists()   # a state this release cannot read
            if ((going and fresh) or unknown) and relay and tmux('display-message', '-p', '-t', relay, '#{@pair_dir}',
                                                                 check=False).stdout.strip() == str(folder):
                # A live strip whose state cannot be read holds the PC on; a dead folder from the past does not.
                found.append((f'the relay of {relay_shape(config)} agents in ' if four else 'the pair in ')
                             + str(config.get('folder', '?')).replace(str(HOME), '~'))
        found += running_chains(exclude=self.dir)
        result = tmux('list-panes', '-a', '-F', SEP.join('#{' + f + '}' for f in PANE_FIELDS), check=False)
        for line in result.stdout.splitlines():
            info = dict(zip(PANE_FIELDS, line.split(SEP)))
            agent = running_agent(info)
            if agent and (busy(info) or screen_busy(info['pane_id'])):
                found.append(f'{agent.title()} working in {info["@name"] or info["pane_id"]}')
        found += ['the job ' + job_line(job) for job in self.working_jobs()]
        return found

    def working_jobs(self):
        """Jobs started through agent-budget that used JOB_CPU of processor time in the last JOB_IDLE; a new one counts
        at first. A job agent-budget placed in the pool is measured by its own scope's counter, which keeps the time of
        children that already exited; any other by its live process tree. A new source or identity, or a counter that
        went backwards, starts the time again; a pool job whose counter cannot be read keeps the PC on, said once.
        One that has done nothing that long (finished but never exited, or hung) is left out, and said once (decision:
        jobs-in-a-measured-pool)."""
        seen = self.__dict__.setdefault('job_seen', {})
        idle_said = self.__dict__.setdefault('job_idle_said', set())
        now, tick = time.monotonic(), os.sysconf('SC_CLK_TCK')
        working = []
        for job in budget_jobs():
            source = job.get('source') or 'tree'
            key = (job['pid'], job.get('start'), source, job.get('unit'))
            if source == 'unreadable':
                working.append(job)
                if key not in idle_said:
                    idle_said.add(key)
                    self.say('A job keeps the PC on', 'shutdown',
                             detail=f'{job_line(job)}: its processor time cannot be read, so it counts as working')
                continue
            usage = job['usage'] if job.get('usage') is not None else job['ticks']
            step = JOB_CPU * (1_000_000 if source == 'scope' else tick)
            baseline, since = seen.get(key, (None, now))
            if baseline is None or usage < baseline or usage - baseline >= step:
                seen[key] = baseline, since = usage, now
            if now - since < JOB_IDLE * TIME_SCALE:
                working.append(job)
            elif key not in idle_said:
                idle_said.add(key)
                self.say('A job no longer keeps the PC on', 'shutdown',
                         detail=f'{job_line(job)}. No processor time of one second was detected for this job in '
                                f'{minutes(round(JOB_IDLE * TIME_SCALE))}.')
        return working

    def pair_jobs(self):
        """Jobs started through agent-budget from this pair's panes that still run. A claim that names its pane belongs
        to that pane's pair only, so two pairs in one folder are never asked about each other's jobs; an
        older claim without a pane still counts by folder."""
        folder = Path(self.config['folder']).resolve()
        own_panes = set((self.config.get('panes') or {}).values())
        own_server = os.environ.get('TMUX', '').split(',')[0]
        jobs = []
        for job in budget_jobs():
            if job.get('pane'):
                if job['pane'] in own_panes and (not own_server or not job.get('tmux') or job['tmux'] == own_server):
                    jobs.append(job)
                continue
            try:
                Path(job.get('cwd') or '/').resolve().relative_to(folder)
            except ValueError:
                continue
            jobs.append(job)
        return jobs

    def farewell(self):
        """Tell each agent still running that the relay is off, so it stops reaching for it. Best effort: an agent
        that is busy gets a few seconds to finish, then the note waits in its input like any typed message."""
        reason, told = self.status.get('reason') or '', []
        jobs = self.pair_jobs()
        for role in self.members:
            text = self.policy.FAREWELL.format(head=header('relay', role, 'relay off'),
                                               why=self.policy.farewell_why(role, reason))
            if jobs:  # A job left running keeps the GPU budget, and with the shutdown on, the PC on.
                text += FAREWELL_JOBS.format(jobs=job_ids(jobs, self.config.get('panes')),
                                             why=' The PC stays on while they work.' if shutdown_plan()['on'] else '')
            try:
                deadline = time.monotonic() + 10
                while screen_busy(self.panes[role]) and time.monotonic() < deadline:
                    time.sleep(0.5)
                self.events_from = time.time()   # events are no longer applied: only new ones stop the typing
                watcher = self.watching.get(role)
                if not (watcher and watcher.thread):
                    # The farewell is typed only into a box seen empty and still, like any message; one that is not
                    # is skipped, and the agent is left out of those told (decision: the-relay-does-not-type-over-a-draft).
                    for _ in range(12):   # about three seconds of checks, counted: a stopped clock ends them too
                        if self.box_ready(role):
                            break
                        time.sleep(0.25)
                self.send(role, text)
            except NotTyped:
                continue
            except Held as held:
                self.told_held(role, held.reason)
                continue
            except (AgentGone, OSError, subprocess.SubprocessError):
                continue  # Gone with its pane, or back at the shell: nobody to tell.
            told.append(role)
            conversation(self.dir, f'Relay → {role.title()} · relay off', text)
        self.status['farewell'] = told
        if told:
            self.say('Told the ' + ' and the '.join(told) + ' that the relay is off.', 'quiet')

    def loop(self):
        self.say(self.policy.title_line())
        self.policy.introduce()  # Where its controls are, and how this shape starts: who gets the task first.
        if self.revived:
            waiting = self.status.pop('unapplied', None)
            self.save()
            self.say(*self.policy.REVIVED)
            if waiting:
                clicks = waiting.get('controls') or []
                self.say('When the relay stopped, some input had not been applied', 'problem', detail=(
                    f"{waiting.get('events', 0)} event{'s' if waiting.get('events', 0) != 1 else ''} from the agents"
                    + (', and your ' + ', '.join(f'"{c}"' for c in clicks) + ': give ' + ('it' if len(clicks) == 1 else 'them') + ' again'
                       if clicks else '') + '; kept in events/unapplied and control/unapplied'))
        events = self.dir / 'events'
        done = events / 'done'
        done.mkdir(parents=True, exist_ok=True)
        while self.status['mode'] != 'stopped':
            try:
                self.step(events, done)
            except Exception as exc:  # A long unattended run must not die silently on one bad turn.
                self.say(f'Relay error, carrying on: {type(exc).__name__}: {exc}', 'problem')
                time.sleep(2)
            time.sleep(0.4)
        self.save()
        closing = getattr(self.policy, 'banner_close', None)
        if closing:   # the banner goes before the farewell and before any shutdown warning
            closing()
        look = getattr(self.policy, 'last_look', None)
        if look:   # what was never answered, told before anything is released (decision: rules-revision-7)
            look()
            self.save()
        # A relay with a record keeps a read-only link to its folder on its strip until the strip closes (a pane option
        # release never touches), so the menu can still read its Notes and Questions (decision: rules-revision-4).
        link = getattr(self.policy, 'record_link', None)
        if link:
            link()
        # The policy says which ends may switch the PC off (a pair: done or parked; four agents: only their PAIR-DONE).
        shutdown = self.policy.may_power_off() and shutdown_plan()['on']
        # Pair controls stay reachable to cancel the shutdown. The panes go first, so the agents' answers to the
        # relay-off note reach no pair.
        release(self.dir, self.config, keep_relay=shutdown)
        self.farewell()
        self.save()
        if shutdown:
            self.power_off()
        release(self.dir, self.config)  # Right-click → Pair two agents… can pair the same agents again.
        print('\n' + colour('The relay has stopped. Close this pane when you are done; pair again for a new task.', WHITE)
              + '\n' + paint('Conversation: ' + str(self.dir / 'conversation.md'), GREY), flush=True)
        while True:
            time.sleep(3600)
