"""The relay's runtime (Relay): one process per relay that gives its policy each hook event and loop step, types
what the policy says into the receiver's pane, watches the panes, restarts a crashed agent, draws the strip and
decides the shutdown. The same runtime serves every shape; only the policy's topology differs."""
from __future__ import annotations

import contextlib
import os
from pathlib import Path
import shlex
import subprocess
import sys
import tempfile

from .. import panes
from .. import shutdown
from .. import system
from ..dispatch import policy_for
from ..panes import PANE_FIELDS, SHELLS, busy, release
from ..shutdown import job_ids, job_line, running_chains
from ..system import AgentGone, BIN, Held, NotTyped, HOME, Late, SEP, STATE, atomic_json, binary, conversation, dated, read_json
from ..views import AMBER, BLUE, GREY, TIMES, WHITE, colour, paint, relay_label, strip_lines
from .grammar import clock, header, minutes
from .pair_text import AWAY_NOTE, BACK_NOTE, FAREWELL_JOBS, FOREIGN_NOTE, FOREIGN_WORDS, REFUSED_DETAIL, REFUSED_EVENT, REFUSED_LINE, REFUSED_OTHER, REFUSED_WORDS, RULES
from .settings import JOB_CPU, JOB_IDLE, LEAD, LOW_MEMORY, PAUSE_REMINDER, RESTARTS_PER_HOUR, SHUTDOWN_DELAY, TIME_SCALE, UNREADABLE_AFTER, relay_members, relay_shape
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
end_shutdown = Late(shutdown, 'end_shutdown')
set_shutdown = Late(shutdown, 'set_shutdown')
set_shutdown_due = Late(shutdown, 'set_shutdown_due')
shutdown_plan = Late(shutdown, 'shutdown_plan')
time = Late(system, 'time')
tmux = Late(system, 'tmux')


# --- the relay ---------------------------------------------------------------

class Relay(TypedBox):
    """The relay runtime: what every shape shares. Delivery into the panes, the Codex watcher, health checks, crash
    restarts, the strip, the border and its PC flag, the shutdown controls, reopening and the farewell. What a turn
    means, where it goes and every timer on it are the policy's (self.policy, see policy_for)."""

    def __init__(self, directory):
        self.dir = Path(directory)
        self.config = read_json(self.dir / 'config.json')
        self.members = relay_members(self.config)  # Top of the hierarchy first; the lead is always the orchestrator.
        self.lead = LEAD
        self.policy = policy_for(self.config)(self)
        # The policy is also this relay's delivery strategy: it alone decides setup, attempts, receipt, restarts, urgent
        # handover and timeouts, and the entry points below hand it every event and step.
        self.strategy = self.policy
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
        self.queue = {role: [] for role in self.members}
        # Mail the relay had queued and not yet typed comes back with it: a relay reopened with its workspace, or
        # restarted, that lost a report still waiting would hold the lead's next message for ever (the pair's turn says
        # the report went back). A setup brief is decided afresh, as before.
        for role, items in (saved.get('queued') or {}).items():
            if role in self.queue and isinstance(items, list):
                self.queue[role] = [item for item in items if isinstance(item, dict) and item.get('kind') != 'setup']
        self.checked = self.watched = 0
        self.started = time.monotonic()
        self.attached = {role: roles[role].get('attached', False) for role in self.members}
        # Launched agents get their brief at start; joined ones get it as their first relayed message.
        self.setup_sent = {role: not self.attached[role] or bool(saved) for role in self.members}
        self.watchers = [CodexWatch(self, role) for role in self.members
                         if self.attached[role] and roles[role]['agent'] == 'codex' and not roles[role].get('hooked')]
        self.watching = {watcher.role: watcher for watcher in self.watchers}
        self.idle_since, self.last_event = {}, {}
        self.frozen = {}  # role -> (screen print, since): a busy screen that stopped changing.
        self.last_human = 0
        self.leaving = {}  # role -> when it said its session ended; the relay stops once the agent has gone.
        # From each Claude turn end: its background work still running and the check-ins it scheduled itself,
        # whose prompts arrive looking typed.
        self.background = {role: [] for role in self.members}
        self.crons = {role: set() for role in self.members}
        self.heard_human = {}  # role -> when the human last wrote to it: no check-ins mid-conversation.
        self.restarting = {}  # role -> when the relay restarted it after a crash.
        self.restart_due = {}  # role -> (when to try again, why, give up at): a restart waiting for free memory.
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
        text, detail, message = (system.unmarked(part) for part in (text, detail, message))   # the log above keeps them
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

    def note(self, role, notes):
        path = self.dir / 'notes.md'
        existing = path.read_bytes() if path.exists() else b''
        with tempfile.NamedTemporaryFile(dir=self.dir, prefix='.notes.', delete=False) as file:
            file.write(existing)
            for text in notes:
                body = text.replace('\n', '\n  ')  # A note with a list under it stays one entry.
                file.write(f'- {time.strftime("%Y-%m-%d %H:%M")} · {role.title()}: {body}\n'.encode())
        os.replace(file.name, path)
        self.status['notes'] = self.status.get('notes', 0) + len(notes)
        for text in notes:
            self.say(f'Note for you from the {role}', message=text[:300], for_you=True)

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
        self.strategy.restarted(role, was_working)  # What the restart means for work in flight is the strategy's.
        for table in (self.frozen, self.idle_since, self.status['failures']):
            table.pop(role, None)
        self.leaving.pop(role, None)
        command = shlex.join([sys.executable, str(BIN), 'run-agent', '--role', role, '--resume', session, str(self.dir)])
        tmux('respawn-pane', '-k', '-t', self.panes[role], '-c', self.config['folder'], command, check=False)
        self.side[role] = 'starting'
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
        if self.strategy.handle(event):
            return  # The strategy updates the conversation a restart carries on, from the events it accepts only.
        # What is left is an agent that exited or quit, and the start of one the relay restarted after a crash.
        if event.get('session_id'):
            self.status['sessions'][role] = event['session_id']  # The conversation a restart carries on.
        if name == 'Exited':
            if event.get('returncode') not in (0, None) and role not in self.leaving and self.status['mode'] != 'stopped':
                self.crashed(role, f'exit code {event["returncode"]}')
                return
            self.side[role] = 'gone'
            self.status['mode'], self.status['reason'] = 'stopped', role + ' exited'
            self.say(self.label(role) + ' exited. Relay stopped; ' + self.policy.OTHERS_RUN + '.', 'problem')
        elif name == 'SessionStart':
            self.session_start(role)
        elif name == 'SessionEnd' and event.get('reason') not in ('clear', 'resume'):
            self.leaving[role] = time.monotonic()  # Quitting; the pane check confirms it.

    def session_start(self, role):
        """The start of an agent the relay restarted after a crash, on the same conversation: not a switch to another
        one. Codex reports it only when its first message arrives, so the agent may already be at work."""
        del self.restarting[role]
        if self.side[role] == 'starting':
            self.side[role] = 'idle'
        self.say(f'The {role} is back.')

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
        if command in ('shutdown-on', 'shutdown-off', 'shutdown-cancel'):
            set_shutdown(command == 'shutdown-on', by=self.config.get('id', ''), reason='by you')
            self.sync_shutdown(here=True)
        else:
            self.policy.control(command, data)  # Pause, resume, stop, answering a question, and the rest.

    def quiet_for(self, role):
        """Seconds since the agent last showed it was working: any event, a tool call, a new Codex turn item."""
        try:
            beat = time.time() - (self.dir / f'heartbeat-{role}').stat().st_mtime
        except OSError:
            beat = float('inf')
        return min(beat, time.monotonic() - self.last_event.get(role, float('-inf')))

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
        return self.strategy.step(events, done)  # Only the strategy's timers run, and it calls the shared parts.

    # shutting down when the pair is done
    def countdown_while_paused(self):
        """A relay paused because usage is used up does not keep the PC on: with the shutdown chosen the countdown
        starts from here, as from a relay that stopped (decision: a-limit-with-a-known-end)."""
        if self.status['mode'] == 'paused' and self.policy.outage_pause() and shutdown_plan()['on']:
            self.power_off()

    def power_off(self):
        """The shutdown is on (for every pair) and this pair is done or parked: the PC goes off once every pair is done
        and nothing else works (no agent mid-turn, no agent-budget job still working), after one 15-minute warning for
        the whole PC (the first pair to finish must not decide for the others). One finished
        relay leads the countdown; the others wait and take over if it goes. Keep the PC on, in the notification or in
        any pair's controls, switches the shutdown off for every pair. The Workspace layout is saved first; a save that
        fails, times out or cannot start keeps the PC on, and so does anything that came while it ran
        (save_then_power_off). Every way out releases the leader lock and clears the countdown."""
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
        # Beside a paused relay the countdown gives way to any click or hook event, which the relay's own loop applies.
        paused = self.status['mode'] == 'paused'
        leader, notice, blockers, checked, tried, due, choice = None, None, None, -1e9, -1e9, None, None
        self.say('The PC shuts down once every pair is done', 'shutdown',
                 detail=('this relay is paused, out of usage' if paused else 'this pair is done') + '; the others are checked')

        def warn(when):
            try:
                return subprocess.Popen(['notify-send', '-a', 'Agent relay', '-i', 'system-shutdown', '-u', 'critical', '-w',
                                         '-A', 'cancel=Keep the PC on',
                                         f'Agent pair {"paused, out of usage" if paused else "finished" if done else "stopped: it needs you"} — shutting down at '
                                         f'{clock(when)}',
                                         ('Every pair is done.' if done else 'The others are done; this one is paused until '
                                          'usage is back.' if paused else "Every pair is done or needs you; what this one "
                                          "needs is in the orchestrator's last message.")
                                         + ' Choose Keep the PC on to cancel, for every pair.'],
                                        stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
                                        text=True, start_new_session=True)
            except OSError:
                return None

        try:
            while True:
                clicked = False
                if notice is not None and notice.poll() is not None:
                    clicked = 'cancel' in (notice.stdout.read() or '')
                    notice = None  # Closed without the button: the countdown goes on.
                if paused:   # a joined Codex writes its events only when watched, also while another relay leads
                    for watcher in self.watchers:
                        watcher.poll()
                if self.countdown_clicks(paused, clicked):
                    if leader is not None:   # a follower leaves the leader's deadline as it is
                        set_shutdown_due(None)
                    return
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
                if due and plan.get('since') != choice:
                    due, checked = None, -1e9   # switched off and on again: the newer choice gets its own fifteen minutes
                    if notice is not None and notice.poll() is None:
                        notice.terminate()
                    notice = None
                if leader is None:
                    if self.status.get('shutdown_due') != plan.get('due'):
                        self.status['shutdown_due'] = plan.get('due')
                        self.save()
                    time.sleep(1)
                    continue
                if time.monotonic() - checked >= 15 or (due and time.time() >= due):
                    checked = time.monotonic()
                    if paused:
                        self.save()   # a paused relay is still there: its status stays fresh while it waits
                    found = self.other_activity()
                    # The line is written again when the relays, chains or jobs waited for change, or when only working
                    # agents are left: beside them an agent's turn starting or ending says nothing new.
                    waited = sorted(line for line in found if line.startswith('the ')) or sorted(found)
                    if waited != blockers:
                        blockers = waited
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
                        choice = plan.get('since')
                        set_shutdown_due(due)
                        self.say(f'The PC shuts down at {clock(due)}', 'shutdown',
                                 detail='to keep it on: Keep the PC on in the notification, or right-click → Pairing agents → Relay controls')
                        notice = warn(due)
                    elif not found and time.time() >= due:
                        self.flash(on=True)
                        if self.save_then_power_off(choice, notice, paused):
                            return
                        set_shutdown_due(None)   # something came up meanwhile: a fresh warning once it is quiet
                        if notice is not None and notice.poll() is None:
                            notice.terminate()
                        notice, due, checked = None, None, -1e9
                        continue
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

    def countdown_clicks(self, paused, cancel):
        """The clicks that reached this relay during its countdown. A cancel (cancel: the notification's) switches the
        shutdown off before its file goes. Beside a stopped relay nothing else will ever read the rest, so they go too.
        Beside a paused one they stay, in their order, for its own loop; True when that loop has something to apply, a
        click or a hook event, and no cancel ends the countdown anyway."""
        folder = self.dir / 'control'
        clicks = [(path, (read_json(path, {}) or {}).get('command'))
                  for path in (sorted(folder.glob('*.json')) if folder.is_dir() else [])]
        kept_on = [i for i, (_, command) in enumerate(clicks) if command in ('shutdown-cancel', 'shutdown-off')]
        cancel = cancel or bool(kept_on)
        if cancel:
            set_shutdown(False, by=self.config.get('id', ''), reason='kept on')
        for i, (path, command) in enumerate(clicks):
            # a switch-on clicked before a cancel must not be applied after it
            if not paused or i in kept_on or (command == 'shutdown-on' and kept_on and i < kept_on[-1]):
                path.unlink(missing_ok=True)
        return paused and not cancel and bool(clicks or any((self.dir / 'events').glob('*.json')))

    def save_then_power_off(self, choice, notice, paused):
        """The countdown ran out. Save the Workspace layout, then look again at everything that stops a shutdown: the
        save may take two minutes, and a cancel, a click, a turn or a job in that time counts. choice: when the shutdown
        that was counted down was chosen. True when this countdown is over, whether the PC goes off or stays on; False
        to go on waiting."""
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
        if paused:
            for watcher in self.watchers:
                watcher.poll()
        clicked = notice is not None and notice.poll() is not None and 'cancel' in (notice.stdout.read() or '')
        waiting = self.countdown_clicks(paused, clicked)
        plan = shutdown_plan()
        if not plan['on']:
            self.status['shutdown'] = False
            self.save()
            self.say('Shutdown cancelled', 'shutdown', detail='the PC stays on, for every pair')
            return True
        if plan.get('since') != choice:
            return False
        if problem:
            # The layout is what a reopen restores: without it the PC stays on, and the switch goes off.
            end_shutdown(choice, by=self.config.get('id', ''), reason='not saved')
            self.say('The Workspace layout could not be saved, so the PC stays on', 'problem', detail=str(problem)[:200])
            notify('Agent relay — the PC stays on', 'The Workspace layout could not be saved: ' + str(problem)[:300])
            return True
        if waiting:
            set_shutdown_due(None)
            return True
        if self.other_activity():
            return False
        # Off again before the PC goes, so the next pairs do not inherit it.
        if not end_shutdown(choice, by=self.config.get('id', ''), reason='powered off'):
            return False
        try:
            result = run(shlex.split(os.environ.get('AGENT_PAIR_POWEROFF', 'systemctl poweroff')), check=False, timeout=60)
            problem = result.returncode and ((result.stderr or result.stdout).strip() or f'exit code {result.returncode}')
        except (OSError, subprocess.TimeoutExpired) as exc:
            problem = str(exc)
        if problem:
            self.say('Could not shut down: ' + str(problem)[:200], 'problem')
            notify('Agent relay — could not shut down', str(problem)[:300])
        return True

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
                self.countdown_while_paused()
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
