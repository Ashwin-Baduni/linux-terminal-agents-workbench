"""The four-agent relay, version 3, as the runtime drives it (FourRoute3): every decision is the version 3 journal's
(payload/agents/v3/policy.py); this class tells it what happened and hands its mail to the runtime. Also the loader
of the version 3 modules, the briefs they render and the runtime's notes for four agents."""
from __future__ import annotations

import importlib
import importlib.machinery
import importlib.util
import os
from pathlib import Path
import re
import sys
import uuid

from .. import system
from ..system import HOME, Late, conversation
from .four_common import FOUR_FAREWELL, FOUR_PARTNER, FOUR_ROLES, FOUR_UP
from .grammar import clock, header, minutes, question_line, question_preview
from .pair_text import STATUS_COMMAND
from .settings import ENDED_SECONDS, LEAD, LONG, STUCK_SECONDS, relay_members
from .view import RelayView

notify = Late(system, 'notify')
time = Late(system, 'time')


# --- four agents, version 3 -----------------------------------------------------------------------------
# Addressed parts, numbered requests, all four may work at once. The rules are ~/.local/share/agent-pair/v3/policy.py
# (journal.db), the reader of a reply v3/words.py, what an agent is told v3/controls.py. A relay's config says which
# rules it
# runs ('protocol': 3); a four-agent relay started before keeps version 2 (four2_route.py).
# What a new four-agent relay runs: version 3 since 2026-12-10 (four live runs with Haiku 5.5 low and GPT-5.6-Luna low ended
# with PAIR-DONE). AGENT_PAIR_FOUR_PROTOCOL=2 starts one under the old rules.
FOUR_PROTOCOL = int(os.environ.get('AGENT_PAIR_FOUR_PROTOCOL', 3))
V3_HOME = Path(os.environ.get('AGENT_PAIR_V3', HOME / '.local/share/agent-pair/v3'))


V3_PACKAGE = 'agent_pair_v3'

# The numbers a question can have: the journal's ids are SQLite integers (signed 64-bit). A number outside them names no
# question, and is refused before any lookup (sqlite3 raises OverflowError for it).
QUESTION_NUMBERS = range(-(1 << 63), 1 << 63)


def question_number(value):
    """value when it can be a question's number (a whole number the journal can look up), else None."""
    return value if type(value) is int and value in QUESTION_NUMBERS else None


def four3(name='policy'):
    """One of version 3's modules (policy, words, controls), loaded on first use: a pair never needs them. They load
    as agent_pair_v3.<name> from V3_HOME, never as bare names on sys.path, where another module called policy (the
    next relay engine has one) could stand in for them or they for it."""
    package = sys.modules.get(V3_PACKAGE)
    if package is None:
        spec = importlib.machinery.ModuleSpec(V3_PACKAGE, None, is_package=True)
        spec.submodule_search_locations = [str(V3_HOME)]
        package = importlib.util.module_from_spec(spec)
        sys.modules[V3_PACKAGE] = package
    return importlib.import_module(f'{V3_PACKAGE}.{name}')


# Where a new four-agent relay's reference files are: the copies the installer keeps in the memory folder, or the folder
# AGENT_PAIR_CONTROLS names. The relay saves it in its config when it starts, so its agents are always told the same
# folder; a relay started before saves none and keeps the folder its brief named (round 2, D3: pin what a session is
# told).
NEW_CONTROLS = Path(os.environ.get('AGENT_PAIR_CONTROLS') or HOME / 'ai-memory/relay-controls/v3/four')


def controls_folder(config):
    """The reference folder this relay's agents were told about."""
    return Path(config['controls']) if (config or {}).get('controls') else four3('controls').CONTROLS


def four3_brief(config, role):
    roles = config['roles']
    members = {r: f"{roles[r].get('name') or roles[r]['label']} ({roles[r]['agent'].title()})" for r in relay_members(config)}
    return four3('controls').brief(role, members, config['folder'], STATUS_COMMAND, controls=controls_folder(config))


FOUR3_HUMAN_CONTEXT = ('(Relay: this message is from the human, not another agent. Your answer stays with them and reaches no '
                       'other agent. To pass something on, put it under its header, for example PAIR-FYI or PAIR-REQUEST.)')
FOUR3_PAUSE_CONTEXT = ('(Relay: the human asks to pause the work. Finish only what is already running and start nothing new; '
                       'the relay asks you for a short checkpoint if you have work running.)')
FOUR3_STUCK_NOTE = ('(Relay note: nothing changed on your screen for {minutes}, so your last step was stopped. If a command '
                    "hung, rerun it with a timeout or in the background and carry on; if you can't, say what is blocking you. "
                    'You hold: {items}.)')
FOUR3_ENDED_NOTE = '(Relay note: your last turn ended without a reply. Carry on where you left off. You hold: {items}.)'
FOUR3_RETRY_NOTE = '(Relay note: your last turn stopped on an error ({error}). Carry on where you left off. You hold: {items}.)'
FOUR3_RESTARTED_NOTE = ('(Relay note: your session ended unexpectedly, so the relay restarted it on the same conversation. '
                        'Background shells and helpers you started may have stopped with it: check them, then carry on. You '
                        'hold: {items}.)')
FOUR3_REMIND = ('(Relay reminder: you are the {role} in a relay of four agents. Your words and what the relay\'s notes mean are in '
                '{folder}. You hold: {items}.)')
FOUR3_KINDS = {'request': 'request', 'plan': 'plan', 'reply': 'reply', 'result': 'result', 'fyi': 'FYI', 'task': 'the task',
               'answer': 'your answer', 'cancel': 'withdrawn', 'probe': 'check-in', 'lead': 'told', 'wake': 'wake',
               'repair': 'note', 'info': 'note', 'resume': 'resumed', 'away': 'note', 'checkpoint-ask': 'checkpoint',
               'confirm-done': 'note', 'confirm-handoff': 'note', 'alarm': 'told', 'confirm-result': 'note'}


class FourRoute3(RelayView):
    """The four-agent relay's rules for the runtime, version 3: every decision is the journal's (v3/policy.py); this
    class tells it what happened and hands its mail to the runtime's queues, one message per member at a time. Any
    number of members may be at work at once."""
    BRIEF = 'relay brief'
    OTHERS_RUN = 'the other agents keep running'
    FAREWELL = FOUR_FAREWELL
    REVIVED = ('Back after the workspace closed: all four agents are on their conversations again, and the relay is '
               'paused', '', 'right-click → Pairing agents → Relay controls → Resume when you are ready')
    OWN_CONTROLS = frozenset({'pause', 'resume', 'stop', 'answer'})
    NUMBERED_QUESTIONS = True

    def __init__(self, relay):
        super().__init__(relay)
        roles = self.config['roles']
        self.journal = four3().Relay4(self.dir / 'journal.db',
                                      {role: roles[role].get('name') or roles[role]['label'] for role in FOUR_ROLES})
        self.controls_problem = self.write_controls()  # Said on the strip when the relay starts (introduce()).
        self.restored_told = False
        self.reconciled = False

    def write_controls(self):
        """The reference files the agents were told about, for the rules that run, written where they are missing. In
        a folder saved in the config (the memory folder) a file that differs is kept: it may be the owner's (round 2,
        D3: never rewrite a private file). The relay's own folder of a relay started before is rewritten as before.
        Returns what is wrong, or '': a failed write no longer hides a missing reference."""
        controls, folder, problem = four3('controls'), controls_folder(self.config), ''
        try:
            if self.config.get('controls'):
                for name, text in controls.files().items():
                    path = folder / name
                    if not path.exists():
                        path.parent.mkdir(parents=True, exist_ok=True)
                        path.write_text(text)
            else:
                controls.write(folder)
        except OSError as error:
            problem = f' ({error})'
        missing = [role for role in FOUR_ROLES if not (folder / role / '2-your-words.md').is_file()]
        return f"{folder}: missing for the {', '.join(missing)}{problem}" if missing else ''

    # --- without a relay: the CLI, the menu and the briefs ---------------------------------------------------------
    @staticmethod
    def partner(role):
        return FOUR_PARTNER[role]

    @staticmethod
    def launch_brief(config, role):
        return four3_brief(config, role)

    @staticmethod
    def goes_to(role, status):
        return FOUR_UP[role] if role in ('coder', 'researcher') else 'whoever its headers name'

    @staticmethod
    def phase_words(status):
        open_now = [item for item in status.get('open') or [] if item.get('kind') != 'task']
        return f"{len(open_now)} request{'s' if len(open_now) != 1 else ''} open" if status.get('life') != 'setup' else 'setting up (waiting for READY)'

    @staticmethod
    def member_state(role, status):
        holds, due = (status.get('holds') or {}).get(role) or [], (status.get('check_ins') or {}).get(role)
        if due:
            return f'waiting on its own work, the relay wakes it at {clock(due)}'
        return 'holds ' + ', '.join(holds) if holds else 'holds nothing'

    @staticmethod
    def status_notes(status):
        lines = []
        for question in status.get('questions') or []:
            lines.append(('Waiting for you: the ' if question.get('blocking') else 'Open question from the ') + question['by'] + ': '
                         + question_preview(question['text']))
        if status.get('paused'):
            pause = status['paused']
            missing = [role for role in pause.get('asked', []) if role not in pause.get('in', [])]
            lines.append(f"Paused by the human ({pause.get('reason')})" + (
                '; checkpoints still to come from the ' + ', '.join(missing) + '.' if missing else '; every checkpoint is in. Resume to carry on.'))
        if status.get('held'):
            lines.append(f"{status['held']} message{'s' if status['held'] != 1 else ''} wait for the relay to resume.")
        if status.get('shutdown'):
            lines.append('The PC shuts down once every relay is done (a 15-minute warning first; on for every relay).')
        return lines

    @staticmethod
    def control_rows(status):
        question = status.get('question') or {}
        return [('answer', f"Answer the {question.get('by', 'orchestrator')}'s question")] if question.get('text') else []

    @staticmethod
    def human_line(role, text, status):
        return FOUR3_PAUSE_CONTEXT if re.fullmatch(r'\s*PAIR[-_ ]PAUSE\b.*', text.strip(), re.I | re.S) and not status.get('paused') \
            else FOUR3_HUMAN_CONTEXT

    # --- the state the runtime keeps ----------------------------------------------------------------------------
    def status_defaults(self):
        return {'shape': 'four', 'protocol': 3, 'order': list(FOUR_ROLES), **{role + '_ready': False for role in FOUR_ROLES}}

    def begin(self):
        # A blank task (started without one): the journal tells the orchestrator once that the relay is ready.
        task = self.config.get('task')
        self.journal.setup({}, task=task.strip() if isinstance(task, str) else None, event_id='setup')

    def begun(self):
        return self.journal.get('life') not in ('setup', None)

    def held_count(self):
        return self.journal.one("SELECT COUNT(*) AS n FROM messages WHERE state = 'queued'")['n']

    def written(self, status):
        view = self.journal.status_view()
        shown = dict(status)
        shown.update({key: view[key] for key in ('shape', 'order', 'question', 'questions', 'notes', 'holds', 'open', 'paused',
                                                 'end_reason', 'version', 'life')})
        shown['check_ins'] = view['waits']
        shown['phase'] = {'setup': 'setup', 'stopped': 'done'}.get(view['life'], 'running')  # For the strip's state word.
        shown['owes'] = next((role for role in FOUR_ROLES if view['holds'].get(role)), None)
        if status['mode'] == 'running' and view['mode'] != 'running':
            shown['mode'], shown['reason'] = view['mode'], view['reason']
        return shown

    def may_power_off(self):
        return self.journal.power_off_allowed()

    def event_key(self):
        key, self.relay.event_id = self.relay.event_id, None
        return key or 'local:' + uuid.uuid4().hex

    def items(self, role):
        held = self.journal.held(role)
        return ', '.join(self.journal.label(request) for request in held) or 'nothing'

    def owing(self, role):
        return self.journal.get('life') == 'running' and bool(self.journal.held(role))

    def owes(self, role, purpose):
        if purpose == 'checkin':
            return False  # Every check-in is the journal's (tick): two layers can no longer disagree about who owes.
        return self.owing(role)

    def automatic_origin(self, role):
        return 'relay' if self.owing(role) or self.journal.one('SELECT 1 FROM timers WHERE role = ?', (role,)) else 'auto'

    def relay_note(self, kind, role):
        text = {'retry': FOUR3_RETRY_NOTE, 'restarted': FOUR3_RESTARTED_NOTE, 'remind': FOUR3_REMIND}[kind]
        if kind == 'remind' and role in ('coder', 'researcher') and not self.big(role):
            # A small model forgets its words long after its brief: the rule rides along with the reminder.
            controls = four3('controls')
            text = text[:-1] + ' ' + controls.LEAF_RULE.format(lead=controls.LEAD[role]).replace('**', '').replace('`', '') + ')'
        return text.replace('{items}', self.items(role)).replace('{role}', role).replace(
            '{folder}', str(controls_folder(getattr(self, 'config', None)) / role))  # {error} stays for the runtime.

    def big(self, role):
        """Whether this pane runs a large model, which gets the relay's short line: the model the hooks reported, else
        the one chosen at the start. Unknown counts as small (Codex, 2026-12-11: a missing name must never mean big)."""
        model = (self.status.get('models') or {}).get(role) or (self.config['roles'].get(role) or {}).get('model')
        return four3('policy').is_big(model)

    def folded(self, role):
        self.mixed.add(role)

    def title_line(self):
        roles = self.config['roles']
        return 'Relay of four · ' + ' · '.join(f"{role} {roles[role]['label']}" for role in self.members)

    def introduce(self):
        self.say('Right-click → Pairing agents → Relay controls',
                 detail='to pause, resume, answer a question, move this strip or read the conversation')
        if self.controls_problem:
            self.say("The agents' reference files are missing", 'problem', detail=self.controls_problem)
        if not self.relay.revived and not self.begun():
            self.say('Four agents joined; their conversations carry over. Each gets the relay brief; once all four say '
                     'READY, ' + ('the task goes to the orchestrator.' if (self.config.get('task') or '').strip() else
                                  'the orchestrator hears that the relay is ready (no task was given).'))

    def slow_starters(self):
        return []

    def farewell_why(self, role, reason):
        if reason == 'done':
            return 'you ended it with PAIR-DONE' if role == LEAD else 'the orchestrator ended it with PAIR-DONE'
        return {'by you': 'the human stopped it', 'needs you': 'nobody could go on, so it stopped for the human'}.get(
            reason, f'the relay stopped ({reason})' if reason else 'the relay stopped')

    def reminders_for(self, role):
        return f'\n\n(You hold: {self.items(role)}.)' if self.owing(role) else ''

    def briefed(self, role):
        if self.owing(role) and self.status['mode'] == 'running':
            self.queue[role].insert(0, {'kind': 'nudge', 'text': f'(Relay note: carry on where you left off. You hold: {self.items(role)}.)'})

    def urgent_read(self, role):
        pass

    def after_you_check(self, now):
        pass

    # --- time passes, and the journal's mail goes out ----------------------------------------------------------------
    def busy(self):
        """Who is at work or cannot be asked now: a turn runs, a message is on its way in, or the human is talking to it."""
        recent = time.monotonic()
        return {role: (self.side[role] != 'idle' or role in self.pending or
                       recent - self.heard_human.get(role, -1e9) < ENDED_SECONDS) for role in self.members}

    def early_timers(self):
        if self.relay.revived and not self.reconciled:
            self.reconcile()
        if self.status['mode'] == 'running':
            for outcome in self.journal.tick(self.busy(), shutdown_on=bool(self.status['shutdown'])):
                self.tick_line(outcome)
        self.sync()

    def tick_line(self, outcome):
        what, role = outcome['what'], outcome.get('role')
        if what == 'wake':
            self.say(f'Waking the {role}', detail='its PAIR-WAIT is over')
        elif what == 'check-in':
            self.say(f'Checking in on the {role}', detail=f"quiet for {outcome['minutes']} minutes with #{outcome['number']} open")
        elif what == 'lead told':
            self.say(f"The {outcome['lead']} is told: the {role} has not moved on #{outcome['number']}", 'problem',
                     detail=f"{outcome['minutes']} minutes")
            notify(f'Agent relay — the {role} is stuck', f"The {outcome['lead']} has been told.")
        elif what == 'away':
            self.say('No answer from you for half an hour', 'shutdown', detail=f'the {role} decides by itself now')
        elif what == 'stopped':
            self.say('Stopped: nobody could go on, the orchestrator last', 'problem', detail='what was open is in Notes for you')

    def late_timers(self):
        self.feed()

    def feed(self):
        """Each member's next journal message into the runtime's queue, one at a time."""
        for role in self.members:
            for item in [item for item in self.queue[role] if item.get('id')]:
                message = self.journal.message(item['id'])
                if not message or message['state'] in ('dropped', 'held', 'done'):
                    self.queue[role].remove(item)
            if any(item.get('id') for item in self.queue[role]) or (self.pending.get(role) or {}).get('item', {}).get('id'):
                continue
            message = self.journal.next_message(role)
            if message:
                self.queue[role].append({'kind': 'message', 'id': message['id'], 'four_kind': message['kind'],
                                         'sender': message['sender'], 'text': message['body']})

    def reconcile(self):
        """Reopened after the window closed: a message typed whose turn never showed may or may not have arrived. It is
        kept and never typed again, the orchestrator's too (it was typed again after Resume); another member's lead
        decides, and the human for the orchestrator."""
        self.reconciled = True
        for role in self.members:
            message = self.journal.in_flight(role)
            if not message or message['state'] != 'typed':
                continue
            self.journal.delivery_unsure(message['id'], event_id=f'reopened:{message["id"]}')
            self.say(f'A message to the {role} may not have arrived before the workspace closed',
                     detail='it is not typed again; ' + (f'the {FOUR_UP[role]} decides what next' if role != LEAD else
                                                         f"if #{message['id']} did not arrive, tell the orchestrator yourself"))

    def sync(self):
        if self.status['mode'] == 'stopped' or self.journal.get('life') != 'stopped':
            return
        reason = self.journal.get('end_reason') or 'done'
        shown = {'done': 'done', 'partial': 'done', 'stuck': 'needs you', 'loop': 'needs you'}.get(reason, reason)
        self.status.update(mode='stopped', reason=shown, waits={})
        if reason in ('done', 'partial'):
            self.say('✓ Finished: the orchestrator ended the relay with PAIR-DONE.' + (' Some work stayed open.' if reason == 'partial' else ''), 'done')
            notify('Agent relay — finished', self.config['folder'].replace(str(HOME), '~'))
        elif reason in ('stuck', 'loop'):
            self.say('The relay stopped: it needs you', 'problem', detail='what was open is in Notes for you')
            notify('Agent relay — stopped, it needs you', 'Nobody could go on, the orchestrator last. What was open is in Notes for you.')
        for note in self.journal.rows("SELECT * FROM notes WHERE kind IN ('stopped', 'summary') ORDER BY id DESC LIMIT 1"):
            self.note('relay' if note['kind'] == 'stopped' else LEAD, [note['text']])

    def compose(self, role, item):
        if item.get('composed'):
            return item['composed']
        kind = item['kind']
        if kind == 'setup':
            return item['text']
        if kind != 'message':
            text = header('relay', role) + '\n\n' + item['text']
        else:
            self.journal.mark(item['id'], 'typed')  # The attempt is saved before the text is typed (Codex, round 1).
            text = self.journal.compose(item['id'])
        head, _, body = text.partition('\n\n')
        reminders = self.status['reminders'].get(role)
        if reminders:
            body += '\n\n' + (header('relay', role) + '\n\n' if kind == 'message' else '') + reminders
        if len(body) > LONG:
            messages = self.dir / 'messages'
            messages.mkdir(exist_ok=True)
            saved = messages / f'{time.strftime("%H%M%S")}-{item.get("four_kind") or kind}-{item.get("id") or role}.md'
            saved.write_text(body)
            body = (f'This message is {len(body):,} characters, so it was saved to a file. '
                    f'Read the whole file before acting:\n{saved}\n\nIt begins:\n\n' + body[:1500] + '\n…')
        if kind == 'message':
            # The relay's own line, last, outside the sender's words (what closes this message's request).
            line = self.journal.footer(item['id'], big=self.big(role))
            if line:
                body += f'\n\n[relay → {role}] ' + line
        return head + '\n\n' + body

    def delivered(self, role, item, again, text):
        body = text.split('\n\n', 1)[-1]
        if item['kind'] != 'message':
            self.say(f'Relay → {role.title()}', detail='note', message=item['text'][:300])
            return
        sender = item.get('sender') or 'relay'
        who = {'relay': 'Relay', 'human': 'You'}.get(sender, sender.title())
        message = self.journal.message(item['id']) or {}
        what = (message.get('what') or FOUR3_KINDS.get(item.get('four_kind'), 'message')).split(' · ')[0]
        self.say(f'{who} → {role.title()}', detail=f'{what} · {len(body):,} chars', message=body[:300])

    def turn_started(self, role, item):
        if item and item.get('id'):
            self.journal.mark(item['id'], 'started')

    def undelivered(self, role, item):
        """A message that started no turn may still have arrived (its turn start can be lost): it is kept for
        reconciliation and never typed again, the orchestrator's too (it was typed again on Resume). The receiver's
        lead decides; for the orchestrator the relay pauses for the human."""
        queued = item.get('item') or {}
        if queued.get('kind') != 'message':
            return False
        del self.pending[role]
        self.side[role] = 'idle'
        outcome = self.journal.delivery_unsure(queued['id'], event_id=self.event_key())
        if role == LEAD:
            self.status['mode'], self.status['reason'] = 'paused', 'delivery failed'
            self.say(f"The orchestrator did not take #{queued['id']}. Check its pane, then Resume", 'problem',
                     detail='it is not typed again: if it did not arrive, tell the orchestrator yourself')
        else:
            self.say(f'The {role} did not take the message', 'problem', detail='it is not typed again; ' + outcome)
        notify('Agent relay — could not reach the ' + role, 'Check its pane. The relay does not type the message again.')
        return True

    # --- the human ----------------------------------------------------------------------------------------------
    def human_typed(self, role, text):
        if self.journal.human_typed(self.event_key(), role, text) == 'paused':
            self.say(f"Paused from the {role}'s pane", 'paused', detail='after the current jobs; busy agents write a checkpoint')

    def control(self, command, data):
        key = self.event_key()
        if command == 'pause':
            if self.status['mode'] != 'running' or self.journal.get('life') == 'paused':
                return
            reason = str(data.get('reason') or '').strip() or 'paused from the relay controls'
            if self.journal.pause(key, reason, {role: self.side[role] != 'idle' for role in self.members}) == 'paused':
                asked = (self.journal.get('pause') or {}).get('asked') or []
                self.say('Paused by you', 'paused', detail=('checkpoint asked from the ' + ', '.join(asked) if asked else
                                                            'nothing was running; safe to close'))
            else:
                self.status['mode'], self.status['reason'] = 'paused', 'by you'
                self.say('Paused. Messages are held until you resume; you can talk to any agent.', 'paused')
        elif command == 'resume':
            if self.status['mode'] in ('paused', 'waiting'):
                self.relay.resume()
            elif self.journal.get('life') == 'paused' and not self.resumed():
                self.say('Resumed.')
        elif command == 'stop':
            self.journal.finish(by='human', event_id=key)
            self.status['mode'], self.status['reason'] = 'stopped', 'by you'
            self.say('Relay stopped. All four agents keep running as normal chats.')
        elif command == 'answer' and str(data.get('text') or '').strip():
            answer, asked = str(data['text']).strip(), data.get('question')
            # The number of the question the dialog showed: only that question's asker gets the answer (review
            # finding 6). Anything but a whole number the journal can hold is no question's number, so the answer goes
            # nowhere.
            role = (self.journal.human_answered(key, answer, question=asked)
                    if asked is None or question_number(asked) is not None else four3().NO_QUESTION)
            if role == four3().NO_QUESTION:
                self.say(f'Your answer was not sent: the agents asked no question #{asked}.', 'problem')
                return
            conversation(self.dir, f'You → {str(role).title()} · answer', answer)
            self.say(f'Your answer goes to the {role}.' if self.status['mode'] == 'running' else
                     f'Your answer goes to the {role} when you resume.')

    def resumed(self):
        reopened = self.relay.revived and not self.restored_told and self.begun()
        if self.journal.get('life') != 'paused' and not reopened:
            return False
        self.restored_told = True
        outcome = self.journal.resume(self.event_key(), reopened=reopened)
        self.say('Resumed.', detail=outcome.replace('resumed: ', '') + ('; they are told the workspace was reopened' if reopened else ''))
        return True

    # --- a member's turn ended -----------------------------------------------------------------------------------
    def became_ready(self, role, text):
        if self.journal.get('life') == 'setup':
            outcome = self.journal.agent_ready(role, event_id=self.event_key())
            self.say(f'{role.title()} is ready.')
            if outcome == 'all ready: task to orchestrator':
                self.say('All four are ready: the task goes to the orchestrator.')
            elif outcome == 'all ready: the orchestrator is told':
                self.say('All four are ready: the orchestrator carries on with its own task.',
                         detail='started without a task; it hears once that the relay is ready')
            return True
        self.say(f'The {role} has the relay brief again.')
        again = self.rebriefed.pop(role, None)
        if re.fullmatch(r'[\W_]*(?:ready[\W_]*)?', text, re.I) or self.status['mode'] == 'stopped':
            if again == 'compact':
                self.briefed(role)
            return True
        return False

    def answered(self, role, item):
        """(the journal message this turn answers, whether that is known). The message whose delivery started the turn,
        when there is one. A turn the brief started (a re-brief after a compaction) answers none: its reply is no
        evidence about any earlier message (audit finding 1). Otherwise, the start unseen or a relay note asking it to
        carry on, a guess: the message still in flight for that role, which only a reply the relay does not hold
        settles."""
        if item and item.get('id'):
            return item['id'], True
        if item and item.get('kind') == 'setup':
            return None, True
        message = self.journal.in_flight(role)
        return (message['id'] if message else None), False

    def taken_over(self, role):
        """The human wrote to a member whose relay turn had stopped on an error (its retry is cancelled): whether the
        message in flight was acted on is unknown, so it is kept, never typed again, and its lead (or the human) told."""
        message = self.journal.in_flight(role)
        if not message:
            return
        key = self.relay.event_id  # Read, not taken: the same event's human_typed() keeps its own key.
        outcome = self.journal.receipt_unsure(message['id'], f'{key}:taken-over' if key else None,
                                              'stopped on an error, and the human took over')
        self.say(f"#{message['id']} to the {role} may not have been acted on", 'problem',
                 detail='its turn stopped on an error and you took over; it is not typed again; ' + outcome)

    def turn_ended(self, role, origin, text, answering=None):
        key = self.event_key()
        mixed = role in self.mixed
        self.mixed.discard(role)
        answers, sure = (None, True) if origin == 'you' else self.answered(role, answering)
        outcomes = self.journal.turn_ended(key, role, 'you' if origin == 'you' else 'auto' if origin == 'auto' else 'relay',
                                           text, answering=answers, mixed=mixed and origin != 'you', sure=sure)
        if origin != 'you':
            self.status['waits'].pop(role, None)
        self.tell(role, outcomes, text, origin)
        self.sync()

    def tell(self, role, outcomes, text, origin='relay'):
        """The strip lines and the conversation entries for what a reply did; a message passed on gets its strip line
        when it is typed."""
        title = role.title()
        whats = [outcome['what'] for outcome in outcomes]
        if whats == ['private'] or (origin == 'you' and 'sent' not in whats):
            conversation(self.dir, f'{title} → You (not forwarded)', text or '(no reply text)')
            self.say(f'The {role} answered you', detail='that reply stays with you')
            return
        if not any(what in whats for what in ('sent', 'note', 'question', 'stuck')):
            conversation(self.dir, f'{title} · ' + (whats[0] if whats else 'quiet'), text or '(no reply text)')
        for outcome in outcomes:
            what = outcome['what']
            if what == 'sent':
                kind = FOUR3_KINDS.get(outcome['kind'], outcome['kind'])
                number = f" #{outcome['number']}" if outcome['kind'] in ('request', 'plan') else (
                    f" to #{outcome['closes']}" if outcome.get('closes') else '')
                conversation(self.dir, f"{title} → {outcome['to'].title()} · {kind}{number}", outcome['text'])
                if outcome.get('held'):
                    self.say(f"Held the {role}'s message for the {outcome['to']}", 'problem', detail=outcome['held'] + '; the orchestrator is told')
            elif what == 'note':
                conversation(self.dir, f'{title} · note for you', outcome['text'])
                self.note(role, [outcome['text']])
            elif what in ('question', 'stuck'):
                conversation(self.dir, f'{title} · ' + ('cannot go on without you' if what == 'stuck' else 'question for you'), outcome['text'])
                line = question_line(outcome['text'])[:300]
                if what == 'stuck':
                    self.say(f'The {role} cannot go on without you', 'problem', message=line, for_you=True, detail=(
                        'with the PC to shut down it decides by itself after half an hour' if self.status['shutdown'] else ''))
                    notify(f'Agent relay — the {role} needs you', line)
                else:
                    self.say(f'The {role} asks you a question', 'problem', detail='it carries on meanwhile', message=line, for_you=True)
                    notify(f'Agent relay — the {role} has a question', line + '\n\nAnswer it from the relay strip: right-click → Question for you.')
            elif what == 'waiting':
                self.say(f'The {role} is waiting on its own work', detail=f"the relay wakes it at {clock(outcome['due'])}",
                         message=' '.join(outcome.get('reason', '').split())[:200])
                if outcome.get('lead told'):
                    self.say(f"The {outcome['lead told']} is told: the {role} keeps renewing its wait on "
                             f"#{outcome.get('request')} and has not reported for an hour", 'problem')
            elif what == 'held':
                told = 'it is told how to fix it' if outcome.get('told') else 'the check-ins follow'
                self.say(f"The {role}'s reply was not sent", 'quiet', detail=f"{outcome['why'][:160]}; {told}")
            elif what == 'quiet':
                self.say(f'The {role} has nothing to send', 'quiet')
            elif what == 'unsure':
                self.say(f"#{outcome['number']} to the {role} may not have been acted on", 'problem',
                         detail='its turn ended with a reply the relay held; it is not typed again; ' + outcome['told'])
            elif what == 'accepted':
                self.say(f"The {role} accepted #{outcome['number']}", detail='checked and closed')
            elif what == 'cancelled':
                self.say(f"The {role} withdrew #{outcome['number']}", detail='it was never typed' if not outcome['seen'] else 'its holder is told to stop')
            elif what == 'checkpoint':
                missing = outcome.get('missing') or []
                self.say(f"The {role}'s checkpoint is saved", detail=('still to come: the ' + ', '.join(missing)) if missing
                         else 'every checkpoint is in; safe to close')
            elif what == 'ignored':
                self.say(f"The {role}'s reply moves nothing", 'quiet', detail=outcome.get('why', ''))
            elif what == 'private':
                self.say(f'The {role} answered you', detail='its addressed parts go on; the rest stays with you')

    # --- problems the runtime sees -------------------------------------------------------------------------------
    def checkin_text(self, role, wait, now, ago):
        return f'(Relay check-in: you hold {self.items(role)}.)'

    def quiet_nudge(self, quiet):
        return None  # The journal's ladder asks the one agent that holds the stalled request.

    def stalled(self, role, kind):
        if not self.owing(role):
            self.say(f"The {role}'s turn ended without a reply", detail='it holds nothing, so it gets no note')
            return
        held = self.journal.held(role)
        step = str(held[0]['id'])
        stalls = self.status['stalls'].setdefault(role, {})
        stalls[step] = stalls.get(step, 0) + 1
        if stalls[step] >= 2:
            outcome = self.journal.turn_failed(self.event_key(), role, 'stalled twice')
            if outcome == 'needs the human':
                self.wait('stuck', 'The orchestrator stalled twice in a row. Resume when you have looked at it.')
            else:
                self.say(f'The {role} stalled twice on #{step}', 'problem', detail=outcome)
            return
        note = (FOUR3_STUCK_NOTE.format(minutes=minutes(STUCK_SECONDS), items=self.items(role)) if kind == 'stuck' else
                FOUR3_ENDED_NOTE.format(items=self.items(role)))
        self.queue[role].insert(0, {'kind': 'nudge', 'text': note})
        self.say(f"The {role}'s turn {'was stuck' if kind == 'stuck' else 'ended without a reply'}; sending it a note.", 'problem')

    def cleared(self, role, what, again):
        if role == LEAD or not self.owing(role) or self.journal.get('life') == 'paused':
            return False
        outcome = self.journal.turn_failed(self.event_key(), role, f'was {what}')
        self.say(f"The {role}'s conversation was {what} while it held work" + again, 'problem', detail=outcome)
        return True
