"""The four-agent relay, version 2, as the runtime drives it (FourRoute): FourPolicy's journal behind the runtime's
policy interface, with version 2's briefs, notes and the line the hook adds to what the human types. four_brief
and four_setup_text give a four-agent relay's brief, version 3's through four3_route."""
from __future__ import annotations

import re
import uuid

from .. import system
from ..system import HOME, Late, conversation
from .four2_policy import FOUR_DUPLICATE, FourPolicy, four_body_of, four_find_control, four_split_notes
from .four3_route import four3_brief
from .four_common import FOUR_FAREWELL, FOUR_PARTNER, FOUR_ROLES, FOUR_UP
from .grammar import clock, header, minutes, question_line, question_preview
from .pair_text import JOINED, STATUS_COMMAND
from .settings import LEAD, LONG, STUCK_ANSWER, STUCK_SECONDS, TIME_SCALE, relay_members
from .view import RelayView

notify = Late(system, 'notify')
time = Late(system, 'time')


# === The four-agent route: FourPolicy behind the runtime's policy interface ==========================================
# A relay of four (the same relay as a pair, with a longer route): the runtime (Relay) delivers,
# watches, times, restarts, draws the strip and shuts down exactly as for a pair; FourRoute turns what happens into
# journal events (FourPolicy, four2_policy.py) and the journal's outgoing messages into deliveries. The journal decides who owes
# the next reply and where a reply goes; FourRoute never routes by itself. Briefs: from agent-chain's (seven
# live runs), the lead named "orchestrator" as everywhere else.

FOUR_DUTIES = {
    'orchestrator': ('You are the ORCHESTRATOR: you own the job. Work out a robust plan with the researcher, hand it to '
                     'the auditor, audit the result, then hand over the next plan or finish.\n'
                     '- In research and audit your replies go to the researcher; its replies come to you.\n'
                     '- When the plan is ready, put it above PAIR-HANDOFF: it goes to the auditor, and you hear nothing '
                     'more until the auditor reports a result or needs your decision.\n'
                     '- When the auditor needs your decision, your reply goes to the auditor; to ask the researcher '
                     'first, end with PAIR-CONSULT.\n'
                     "- Never write or change the project's files yourself, not even small ones: the coder does all the "
                     'work, step by step through the auditor. A hand-off is a plan of what to build and how to check it, '
                     'not finished work. You may read files and run quick read-only checks.\n'
                     '- When the whole job is complete, end with PAIR-DONE. PAIR-ASK after a question for the human '
                     '(carry on meanwhile); PAIR-STUCK only when you cannot go on without the human.'),
    'researcher': ('You are the RESEARCHER: you research, debate and check with the orchestrator. Every reply of yours '
                   'goes to the orchestrator. Write little code: short checks only.'),
    'auditor': ('You are the AUDITOR: you receive a plan from the orchestrator, give the coder one small, exact step at a '
                'time, check each report, and give the next step or a fix. Your replies go to the coder.\n'
                '- When the plan is done and checked, write the result (what was done, files, checks, open points) '
                'above PAIR-DONE: it goes to the orchestrator.\n'
                "- Never write or change the project's files yourself: every change is a step for the coder. You may "
                'read files and run checks.\n'
                "- When you need the orchestrator's decision, write the question above PAIR-BLOCKED."),
    'coder': ('You are the CODER: you do the steps the auditor gives you and end each turn with a short report: what '
              'changed and how you checked it. Your replies go to the auditor.'),
}
FOUR_RULES = ("- Every message you get starts with a header that says who sent it, e.g. [researcher · {example} → "
              "orchestrator]. Headers starting [relay are the relay's notes. A message without a header is from the "
              'human: your answer stays with them and reaches no other agent.\n'
              '- One control word per message, alone on the last line. PAIR-WAIT (or PAIR-WAIT 20m) only while your '
              'own command or job runs; never to wait for another agent: just send your message, and the relay brings '
              'the reply to you. A line starting PAIR-NOTE: goes only to the human. `{status}` shows the relay.\n'
              '- Background work: plan a check-in rather than a timeout that kills it, make sure failures reach you, '
              'restart only clear stalls.\n'
              '- Never shut down the computer or start another agent.')
FOUR_SETUP_END = {True: '\n\nReply READY. The task comes once all four agents are ready.', False: '\n\nReply READY.'}
# The orchestrator of four agents started without a task (version 3 only): it keeps the task its conversation has.
FOUR_SETUP_NO_TASK = '\n\nReply READY. Once all four agents are ready, the relay tells you so.'
FOUR_SETUP_AGAIN = ('\n\nYour conversation was compacted, so this is the brief again. Carry on where you were. A reply '
                    'of only READY is not passed on.')
# What the human types to a member (the hook adds it): private, unless it asks for a pause.
FOUR_HUMAN_CONTEXT = ('(Relay: this message is from the human, not another agent. Your answer stays with them and '
                      'reaches no other agent.)')
FOUR_PAUSE_CONTEXT = ('(Relay: the human asks to pause the work. Finish only what is already running and start nothing '
                      'new, then write a short checkpoint: what is done, what is running or stopped, and how to resume. '
                      'Your checkpoint goes to {goes}.)')
# The runtime's notes, in four-agent words: they say where the next reply goes ({partner}).
FOUR_IDLE_NOTE = ('(Relay check-in: your last turn ended {ago} ago and nothing has happened since. You still owe the next '
                  'reply; it goes to the {partner}. Carry on, or end with PAIR-WAIT while your own command or job runs.)')
FOUR_CHECKPOINT_IDLE = ('(Relay check-in: the human paused the work {ago} ago and your checkpoint has not come. Finish '
                        'only what is already running, then write it: what is done, what is running or stopped, and how '
                        'to resume. It goes to {goes}.)')
FOUR_RETRY_NOTE = ('(Relay note: your last turn stopped on an error ({error}). Carry on where you left off; your next '
                   'reply goes to the {partner}.)')
FOUR_RESTARTED_NOTE = ('(Relay note: your session ended unexpectedly, so the relay restarted it on the same conversation. '
                       'Background shells and helpers you started may have stopped with it: check them, then carry on; '
                       'your next reply goes to the {partner}.)')
FOUR_REMIND = ('(Relay reminder: you are the {role} in a relay of four agents. Every message starts with a header that '
               'says who sent it; your next reply goes to the {partner}. One control word per message, alone on the last '
               'line; PAIR-WAIT only while your own command or job runs. ' + STATUS_COMMAND + ' shows the relay.)')
FOUR_STUCK_NOTE = ('(Relay note: nothing changed on your screen for {minutes}, so your last step was stopped. If a '
                   "command hung, rerun it with a timeout or in the background and carry on; if you can't, say what is "
                   'blocking you. Your next reply goes to the {partner}.)')
FOUR_ENDED_NOTE = ('(Relay note: your last turn ended without a reply. Carry on where you left off; your next reply goes '
                   'to the {partner}.)')
FOUR_BRIEFED_NOTE = '(Relay note: carry on where you left off; your next reply goes to the {partner}.)'
FOUR_RESTORED_NOTE = ('(Relay note: the workspace closed and was reopened, perhaps because the PC restarted, and the relay '
                      'is running again. Your conversation carried over, but any shells, background jobs and helpers you '
                      'started before are gone. Check what was lost and restart what is still needed, then carry on; '
                      'your next reply goes to the {partner}.)')
FOUR_QUIET_NOTE = ('(Relay check-in: nothing has happened in this relay for {minutes}: no message, no command and no '
                   'PAIR-WAIT. If you are stuck, say on what. Carry on; your next reply goes to the {partner}. End with '
                   'PAIR-WAIT while your own work runs. The PC shuts down once every relay is done, so a relay that stays '
                   'silent another {answer} is stopped.)')
FOUR_PHASES = {'setup': 'setting up (waiting for READY)', 'research': 'research', 'execution': 'execution',
               'decision': 'decision', 'audit': 'audit', 'done': 'done'}
FOUR_GOES = {'researcher': 'orchestrator', 'auditor': 'coder', 'coder': 'auditor'}
FOUR_SHOWN = ('shape', 'order', 'phase', 'version', 'owes', 'paused', 'end_reason', 'question', 'notes')
FOUR_HEADER_EXTRA = re.compile(r'\[[^\]\n]*?→ \w+(?: · ([^\]\n]*))?\]')


def four_brief(config, role):
    """A member's relay brief: who is who (pane name, agent, role), its duties and the rules every member shares."""
    if int(config.get('protocol') or 2) >= 3:
        return four3_brief(config, role)  # Version 3: from the same table as the reference files (v3/controls.py).
    roles = config['roles']
    who = '\n'.join(f'  - {roles[r].get("name") or roles[r]["label"]} ({roles[r]["agent"].title()}): {r}'
                    + (' ← you' if r == role else '') for r in relay_members(config))
    example = roles.get('researcher', {}).get('name') or 'Agent 3'
    return (f'A relay connects four agents working on one job in {config["folder"]}:\n{who}\n\n{FOUR_DUTIES[role]}\n\n'
            + FOUR_RULES.format(example=example, status=STATUS_COMMAND))


def four_setup_text(config, role, extra='', again=False):
    """The first message for a member that joined (as for a pair, its token lets a joined Codex's conversation be found);
    again: the brief once more, after its conversation was compacted."""
    ending = (FOUR_SETUP_AGAIN if again else FOUR_SETUP_NO_TASK if role == LEAD and not config.get('task') else
              FOUR_SETUP_END[role == LEAD])
    return JOINED.format(role=role, token=config['roles'][role]['token']) + four_brief(config, role) + extra + ending


class FourRoute(RelayView):
    """The four-agent relay's policy for the runtime: every decision is FourPolicy's (one journal, journal.db in the
    relay folder); this class tells it what happened and hands its outgoing messages to the runtime's queues, one per
    member at a time. status.json is the runtime's status plus the journal's view (status_view()): phase, owner, pause,
    question; its 'check_ins' are the journal's PAIR-WAIT check-in times (the runtime keeps its own 'waits')."""
    BRIEF = 'relay brief'
    OTHERS_RUN = 'the other agents keep running'
    FAREWELL = FOUR_FAREWELL
    REVIVED = ('Back after the workspace closed: all four agents are on their conversations again, and the relay is '
               'paused', '', 'right-click → Pairing agents → Relay controls → Resume when you are ready')
    # Pause (after the current jobs, a checkpoint up the route), Resume, End and the human's answer are the journal's.
    OWN_CONTROLS = frozenset({'pause', 'resume', 'stop', 'answer'})

    def __init__(self, relay):
        super().__init__(relay)
        roles = self.config['roles']
        self.journal = FourPolicy(self.dir / 'journal.db',
                                  {role: roles[role].get('name') or roles[role]['label'] for role in FOUR_ROLES})
        self.restored_told = False  # Whether the first Resume after a reopen has told the owner.
        self.reconciled = False  # Whether messages typed just before the window closed were looked at.

    # --- without a relay: the CLI, the menu and the briefs ---------------------------------------------------------
    @staticmethod
    def partner(role):
        """The member a role's plain reply usually goes to (its brief names it; run-agent passes its label)."""
        return FOUR_PARTNER[role]

    @staticmethod
    def launch_brief(config, role):
        return four_brief(config, role)  # A member the relay restarts (or reopens) gets it as its system prompt.

    @staticmethod
    def goes_to(role, status):
        if role == LEAD:
            return 'auditor' if status.get('phase') == 'decision' else 'researcher'
        return FOUR_GOES[role]

    @staticmethod
    def phase_words(status):
        version = status.get('version') or 0
        phase = status.get('phase') or 'setup'
        return 'phase ' + FOUR_PHASES.get(phase, phase) + (f', plan v{version}' if version else '')

    @staticmethod
    def member_state(role, status):
        paused, due = status.get('paused') or {}, (status.get('check_ins') or {}).get(role)
        if paused.get('checkpoint_from') == role:
            return 'writing its checkpoint for the pause'
        if status.get('owes') == role:
            if due:
                return f'waiting on its own work, check-in at {clock(due)}'
            return 'owes the next reply; it goes to the ' + FourRoute.goes_to(role, status)
        return 'waiting for its turn'

    @staticmethod
    def status_notes(status):
        lines = []
        question = status.get('question') or {}
        if question.get('text'):
            lines.append('Open question for the human: ' + question_preview(question['text']))
        paused = status.get('paused')
        if paused:
            lines.append(f"Paused by the human ({paused.get('reason')})" + (
                '.' if paused.get('checkpoint_from') else '; every checkpoint is in. Resume to carry on.'))
        if status.get('held'):
            lines.append(f"{status['held']} message{'s' if status['held'] != 1 else ''} wait for the relay to resume.")
        if status.get('shutdown'):
            lines.append('The PC shuts down once every relay is done (a 15-minute warning first; on for every relay).')
        return lines

    @staticmethod
    def control_rows(status):
        return [('answer', "Answer the orchestrator's question")] if (status.get('question') or {}).get('text') else []

    @staticmethod
    def human_line(role, text, status):
        """The line the hook adds to what the human types to a member."""
        found = four_find_control(text)
        if found and found[1] == 'pause' and not status.get('paused'):
            up = FOUR_UP.get(role)
            return FOUR_PAUSE_CONTEXT.format(goes=f'the {up}' if up else 'the human (it stays in the log)')
        return FOUR_HUMAN_CONTEXT

    # --- the state the runtime keeps ----------------------------------------------------------------------------
    def status_defaults(self):
        return {'shape': 'four', 'order': list(FOUR_ROLES), **{role + '_ready': False for role in FOUR_ROLES}}

    def begin(self):
        self.journal.setup({}, task=self.config.get('task') or None, event_id='setup')  # The task waits for READY.

    def begun(self):
        return self.journal.get('phase') not in ('setup', None)

    def held_count(self):
        return len(self.journal.outbox('ready'))

    def written(self, status):
        view = self.journal.status_view()
        shown = dict(status)
        shown.update({key: view[key] for key in FOUR_SHOWN})
        shown['check_ins'] = view['waits']
        if status['mode'] == 'running' and view['mode'] != 'running':
            shown['mode'], shown['reason'] = view['mode'], view['reason']  # Paused by the human, or waiting for them.
        return shown

    def may_power_off(self):
        return self.journal.power_off_allowed()  # Only the agents' own PAIR-DONE; never End (Codex's review).

    def event_key(self):
        """The id of the event being handled, given out once: a second journal call for the same event, or one from a
        timer afterwards, gets a fresh id (else the journal would drop it as a duplicate)."""
        key, self.relay.event_id = self.relay.event_id, None
        return key or 'local:' + uuid.uuid4().hex

    def owing(self, role):
        """Whether the member owes work now: the journal's owner, or while paused the one whose checkpoint is due."""
        paused = self.journal.get('paused')
        if paused:
            return paused.get('checkpoint_from') == role
        return self.journal.get('owes') == role and self.journal.get('stuck_since') is None

    def owes(self, role, purpose):
        if self.journal.get('phase') in ('setup', 'done', None) or not self.owing(role):
            return False
        if purpose == 'checkin':  # A PAIR-WAIT is the journal's to check in on; a message on its way is not owed yet.
            return role not in (self.journal.get('waits') or {}) and not self.journal.next_message(role)
        return True

    def automatic_origin(self, role):
        return 'relay' if self.owing(role) or role in (self.journal.get('waits') or {}) else 'auto'

    def relay_note(self, kind, role):
        text = {'retry': FOUR_RETRY_NOTE, 'restarted': FOUR_RESTARTED_NOTE, 'remind': FOUR_REMIND}[kind]
        return text.replace('{partner}', self.journal.reply_goes_to(role)).replace('{role}', role)  # {error} stays.

    def folded(self, role):
        self.mixed.add(role)  # The human's words were folded into a relay turn: its reply is held (FourPolicy).

    def title_line(self):
        roles = self.config['roles']
        return 'Relay of four · ' + ' · '.join(f"{role} {roles[role]['label']}" for role in self.members)

    def introduce(self):
        self.say('Right-click → Pairing agents → Relay controls',
                 detail='to pause, resume, answer a question, move this strip or read the conversation')
        if not self.relay.revived and not self.begun():
            self.say('Four agents joined; their conversations carry over. Each gets the relay brief; once all four say '
                     'READY, the task goes to the orchestrator.')

    def slow_starters(self):
        return []  # Four agents always join running: the runtime waits for a busy one before briefing it.

    def farewell_why(self, role, reason):
        if reason == 'done':
            return 'you ended it with PAIR-DONE' if role == LEAD else 'the orchestrator ended it with PAIR-DONE'
        return {'by you': 'the human stopped it', 'parked': 'it was parked because the work needs the human'}.get(
            reason, f'the relay stopped ({reason})' if reason else 'the relay stopped')

    def reminders_for(self, role):
        return (f'\n\n(You still owe the next reply; it goes to the {self.journal.reply_goes_to(role)}.)'
                if self.owing(role) and self.begun() else '')

    def briefed(self, role):
        if self.owing(role) and role not in (self.journal.get('waits') or {}) and self.status['mode'] == 'running':
            self.queue[role].insert(0, {'kind': 'nudge', 'text': FOUR_BRIEFED_NOTE.format(
                partner=self.journal.reply_goes_to(role))})

    def urgent_read(self, role):
        pass  # PAIR-NOW is a pair's word.

    def after_you_check(self, now):
        pass  # A member's talk with the human stays private; its owed reply gets the runtime's check-in.

    # --- time passes, and the journal's messages go out -------------------------------------------------------------
    def early_timers(self):
        if self.relay.revived and not self.reconciled:
            self.reconcile()
        said = self.journal.tick(now_shutdown_on=bool(self.status['shutdown']))
        if said == 'told the orchestrator the human is away':
            self.say('No answer from you for half an hour', 'shutdown', detail='the orchestrator decides by itself now')
        elif said:
            self.say('Checking in on the ' + said.split('check-in for ', 1)[-1], detail='its PAIR-WAIT is up')
        self.sync()

    def late_timers(self):
        # The runtime's check-in for a quiet member goes once the member owes nothing any more (the orchestrator
        # decided for it, or a pause began): a pair's goes with that member's own reply.
        for role, wait in list(self.status['waits'].items()):
            if wait.get('implicit') and not self.owes(role, 'checkin'):
                del self.status['waits'][role]
        self.feed()

    def feed(self):
        """Each member's next journal message into the runtime's queue, one at a time. A queued one the journal no
        longer sends now (a pause began: only pause notes and checkpoints go) goes back until it does."""
        paused = bool(self.journal.get('paused'))
        for role in self.members:
            for item in [item for item in self.queue[role] if item.get('id')]:
                message = self.journal.message(item['id'])
                if not message or message['status'] != 'ready' or (paused and message['kind'] not in ('pause', 'checkpoint')):
                    self.queue[role].remove(item)
            if any(item.get('id') for item in self.queue[role]) or (self.pending.get(role) or {}).get('item', {}).get('id'):
                continue
            message = self.journal.next_message(role)
            if message:
                self.queue[role].append({'kind': 'message', 'id': message['id'], 'four_kind': message['kind'],
                                         'sender': message['sender'], 'text': message['text']})

    def reconcile(self):
        """Reopened after the window closed: a message typed whose turn never showed may not have arrived. The
        orchestrator's is typed again after Resume; another member's is held and the orchestrator decides (Codex's
        review: never type a step twice blindly)."""
        self.reconciled = True
        for role in self.members:
            message = self.journal.in_flight(role)
            if not message or message['status'] != 'attempted':
                continue
            if role == LEAD:
                self.journal.mark(message['id'], 'ready')
            else:
                self.journal.delivery_unsure(message['id'], event_id=f'reopened:{message["id"]}')
                self.say(f'A message to the {role} may not have arrived before the workspace closed',
                         detail='it is not typed again; the orchestrator decides what next')

    def sync(self):
        """The journal finished the work: the runtime stops (and says so once for the agents' PAIR-DONE)."""
        if self.status['mode'] == 'stopped' or self.journal.get('phase') != 'done':
            return
        reason = self.journal.get('end_reason') or 'done'
        self.status.update(mode='stopped', reason=reason, waits={})
        if reason == 'done':
            self.say('✓ Finished: the orchestrator ended the relay with PAIR-DONE.', 'done')
            notify('Agent relay — finished', self.config['folder'].replace(str(HOME), '~'))

    def compose(self, role, item):
        if item.get('composed'):
            return item['composed']
        kind = item['kind']
        if kind == 'setup':
            return item['text']
        text = item['text'] if kind == 'message' else header('relay', role) + '\n\n' + item['text']
        head, _, body = text.partition('\n\n')
        reminders = self.status['reminders'].get(role)
        if reminders:  # Under the relay's own header, never inside another agent's words.
            body += '\n\n' + (header('relay', role) + '\n\n' if kind == 'message' else '') + reminders
        if len(body) > LONG:
            messages = self.dir / 'messages'
            messages.mkdir(exist_ok=True)
            path = messages / f'{time.strftime("%H%M%S")}-{item.get("four_kind") or kind}-{item.get("id") or role}.md'
            path.write_text(body)
            body = (f'This message is {len(body):,} characters, so it was saved to a file. '
                    f'Read the whole file before acting:\n{path}\n\nIt begins:\n\n' + body[:1500] + '\n…')
        return head + '\n\n' + body

    def delivered(self, role, item, again, text):
        body = text.split('\n\n', 1)[-1]
        if item['kind'] != 'message':  # The runtime's own note for the orchestrator (another agent in a pane).
            self.say(f'Relay → {role.title()}', detail='note', message=item['text'][:300])
            return
        self.journal.mark(item['id'], 'attempted')
        sender = item.get('sender') or 'relay'
        who = {'relay': 'Relay', 'human': 'You'}.get(sender, sender.title())
        match = FOUR_HEADER_EXTRA.match(text)
        what = (match[1] if match and match[1] else item.get('four_kind') or 'message').split(' · ')[0]
        self.say(f'{who} → {role.title()}', detail=f'{what} · {len(body):,} chars', message=body[:300])

    def turn_started(self, role, item):
        if item and item.get('id'):
            self.journal.mark(item['id'], 'started')  # Its turn began: after a restart it is not typed again.

    def undelivered(self, role, item):
        """A journal message that started no turn: never typed again. Another member's goes to the orchestrator to
        decide; the orchestrator's own pauses the relay, as a pair's does, and is typed again on Resume."""
        queued = item.get('item') or {}
        if queued.get('kind') != 'message' or role == LEAD:
            return False
        del self.pending[role]
        self.side[role] = 'idle'
        outcome = self.journal.delivery_unsure(queued['id'], event_id=self.event_key())
        self.say(f'The {role} did not take the message', 'problem',
                 detail='it is not typed again; ' + ('the orchestrator decides what next' if outcome == 'told the orchestrator'
                                                     else 'check its pane'))
        notify('Agent relay — could not reach the ' + role, 'Check its pane. The relay does not type the message again.')
        return True

    # --- the human ----------------------------------------------------------------------------------------------
    def human_typed(self, role, text):
        """Typing to a member is private; a message ending PAIR-PAUSE pauses the work after
        the current jobs, and that member's checkpoint goes up the route."""
        if self.journal.human_typed(self.event_key(), role, text) == 'paused':
            up = FOUR_UP.get(role)
            self.say(f"Paused from the {role}'s pane", 'paused', detail='after the current jobs; ' + (
                f'its checkpoint goes to the {up}' if up else 'its checkpoint stays in the log'))

    def control(self, command, data):
        key = self.event_key()
        if command == 'pause':
            if self.status['mode'] != 'running' or self.journal.get('paused'):
                return
            reason = str(data.get('reason') or '').strip() or 'paused from the relay controls'
            if self.journal.pause(key, reason, role=data.get('role')) == 'paused':
                who = (self.journal.get('paused') or {}).get('checkpoint_from')
                self.say('Paused by you', 'paused', detail=(
                    f'the {who} finishes what is running; its checkpoint goes up the relay' if who else
                    'nothing was running; the next message waits for Resume'))
            else:  # Nothing runs yet (the agents are still saying READY): everything waits, as in a paused pair.
                self.status['mode'], self.status['reason'] = 'paused', 'by you'
                self.say('Paused. Messages are held until you resume; you can talk to any agent.', 'paused')
        elif command == 'resume':
            if self.status['mode'] in ('paused', 'waiting'):
                self.relay.resume()
            elif self.journal.get('paused') and not self.resumed():
                self.say('Resumed.')
        elif command == 'stop':
            self.journal.finish(by='human', event_id=key)
            self.status['mode'], self.status['reason'] = 'stopped', 'by you'
            self.say('Relay stopped. All four agents keep running as normal chats.')
        elif command == 'answer' and str(data.get('text') or '').strip():
            answer = str(data['text']).strip()
            self.journal.human_answered(key, answer)
            conversation(self.dir, 'You → Orchestrator · answer', answer)
            self.say('Your answer goes to the orchestrator.' if self.status['mode'] == 'running' else
                     'Your answer goes to the orchestrator when you resume.')

    def resumed(self):
        """After Resume: the journal's pause ends (someone always owes work after it), and after a reopen the member
        owing work hears what happened. True when it said so itself."""
        told = None
        if self.relay.revived and not self.restored_told and self.begun():
            self.restored_told = True
            paused = self.journal.get('paused') or {}
            told = paused.get('checkpoint_from') or self.journal.get('owes')
            if told:
                self.status['waits'].pop(told, None)
                self.queue[told].insert(0, {'kind': 'nudge', 'text': FOUR_RESTORED_NOTE.format(
                    partner=self.journal.reply_goes_to(told))})
        if self.journal.get('paused'):
            outcome = self.journal.resume(self.event_key())
            self.say('Resumed.', detail=outcome + (f'; the {told} is told the workspace was reopened' if told else ''))
            return True
        if told:
            self.say('Resumed.', detail=f'the {told} is told the workspace was reopened')
            return True
        return False

    # --- a member's turn ended -----------------------------------------------------------------------------------
    def became_ready(self, role, text):
        if self.journal.get('phase') == 'setup':
            outcome = self.journal.agent_ready(role, event_id=self.event_key())
            self.say(f'{role.title()} is ready.')
            if outcome == 'all ready: task to orchestrator':
                self.say('All four are ready: the task goes to the orchestrator.')
            return True
        self.say(f'The {role} has the relay brief again.')
        again = self.rebriefed.pop(role, None)
        if re.fullmatch(r'[\W_]*(?:ready[\W_]*)?', text, re.I) or self.status['mode'] == 'stopped':
            if again == 'compact':
                self.briefed(role)
            return True
        return False  # It carried on working instead of saying READY: its reply is routed like any other.

    def answered(self, role, item):
        """The journal message a turn answers: the one whose delivery started it, else the newest one typed to the
        member and not answered yet (its turn began unseen, or it answers a relay note such as a check-in)."""
        if item and item.get('id'):
            return item['id']
        message = self.journal.in_flight(role)
        return message['id'] if message else None

    def turn_ended(self, role, origin, text, answering=None):
        key, before = self.event_key(), len(self.journal.notes())
        if origin == 'you':
            outcome = self.journal.human_turn_ended(key, role, text)
        else:
            mixed = role in self.mixed
            self.mixed.discard(role)
            outcome = self.journal.reply(key, role, self.answered(role, answering), text, mixed=mixed)
        notes = self.journal.notes()[before:]
        if notes:
            self.note(role, notes)
        if origin != 'you':
            self.status['waits'].pop(role, None)  # Its reply ends the runtime's check-in wait on it.
            if not outcome.startswith('ignored') and outcome != FOUR_DUPLICATE:
                self.status['quiet_checkins'].pop(role, None)
        if outcome in ('private', FOUR_DUPLICATE) and origin == 'you':
            conversation(self.dir, f'{role.title()} → You (not forwarded)', text or '(no reply text)')
            self.say(f'The {role} answered you', detail='that reply stays with you')
        else:
            conversation(self.dir, f'{role.title()} · {outcome}', text or '(no reply text)')
            self.tell(role, outcome, text)
        self.sync()

    def tell(self, role, outcome, text):
        """The strip line for what a reply did; a message passed on gets its line when it is delivered."""
        held = outcome.endswith(' (waits for Resume)')
        base = outcome[:-len(' (waits for Resume)')] if held else outcome
        body = four_body_of(four_split_notes(text)[0])
        if base == 'waiting':
            due = (self.journal.get('waits') or {}).get(role)
            reason = next((line.strip(' *_#>`-•') for line in body.splitlines() if line.strip(' *_#>`-•')), '')
            self.say(f'The {role} is waiting on its own work',
                     detail=f'the relay checks in at {clock(due)} unless it carries on first' if due else '',
                     message=reason[:200])
        elif base == 'question for the human':
            self.say('The orchestrator asks you a question', 'problem', detail='it carries on meanwhile',
                     message=question_line(body)[:300], for_you=True)
            notify('Agent relay — the orchestrator has a question', question_line(body)[:300] +
                   '\n\nAnswer it in right-click → Pairing agents → Relay controls.')
        elif base == 'stuck':
            self.say('The orchestrator cannot go on without you', 'problem', detail=(
                'answer it in right-click → Pairing agents → Relay controls; with the PC to shut down it decides by itself after half an hour'
                if self.status['shutdown'] else 'answer it in right-click → Pairing agents → Relay controls'), message=question_line(body)[:300],
                     for_you=True)
            notify('Agent relay — the orchestrator needs you', question_line(body)[:300])
        elif base == 'empty message: told':
            self.say(f'The {role} sent no message, only a control word', 'quiet', detail='nothing passed on; it is told to write it')
        elif base == 'bare wait: told':
            self.say(f'The {role} waited with nothing running', 'quiet', detail='it is told to send its message now')
        elif base == 'empty hand-off':
            self.say('The orchestrator handed off without a plan', 'problem', detail='it is asked to write the plan out')
        elif base == 'result to orchestrator (no coder step)':
            self.say('The auditor passed a plan the coder took no step in', 'problem', detail='the orchestrator is told')
        elif base == 'review by orchestrator':
            self.say('The auditor and the coder have gone back and forth for long', 'problem',
                     detail='the orchestrator reviews once')
        elif base == 'held':
            self.say(f"Held the {role}'s reply", 'problem', detail="your message was folded into the relay's turn; it is "
                                                                   "asked to send the relay's part on its own")
        elif base == 'checkpoint':
            self.say(f"The {role}'s checkpoint goes to the {FOUR_UP[role]}")
        elif base == 'paused' and role == LEAD and not (self.journal.get('paused') or {}).get('checkpoint_from'):
            self.say('The orchestrator wrote its checkpoint', detail='every checkpoint is in; Resume to carry on')
        elif base == 'waiting for its job before the checkpoint':
            self.say(f'The {role} waits for its own job before its checkpoint')
        elif base.startswith('ignored'):
            self.say(f"The {role}'s reply moves nothing", 'quiet', detail=base.split(': ', 1)[-1])
        if held:
            self.say(f"Holding the {role}'s message until you resume.")

    # --- problems the runtime sees -------------------------------------------------------------------------------
    def checkin_text(self, role, wait, now, ago):
        paused = self.journal.get('paused') or {}
        if paused.get('checkpoint_from') == role:
            return FOUR_CHECKPOINT_IDLE.format(ago=ago, goes=self.journal.checkpoint_goes(role))
        return FOUR_IDLE_NOTE.format(ago=ago, partner=self.journal.reply_goes_to(role))

    def quiet_nudge(self, quiet):
        if self.journal.get('paused') or self.journal.get('stuck_since') is not None:
            return None  # The human paused it, or the orchestrator's half hour for the human runs (FourPolicy.tick).
        if any(at > time.time() for at in (self.journal.get('waits') or {}).values()):
            return None  # A member waits on its own work and the journal checks in at its time, as a pair's waits do.
        role = self.journal.get('owes') or LEAD
        return role, FOUR_QUIET_NOTE.format(minutes=minutes(round(quiet)), partner=self.journal.reply_goes_to(role),
                                            answer=minutes(round(STUCK_ANSWER * TIME_SCALE)))

    def stalled(self, role, kind):
        """A stalled member that owes work gets a note; stalling twice on one message, the orchestrator decides (and an
        orchestrator stalling twice pauses the relay, as in a pair)."""
        if not self.owing(role):
            self.say(f"The {role}'s turn ended without a reply", detail='it owes nothing, so it gets no note')
            return
        step = str(self.journal.get('owed'))
        stalls = self.status['stalls'].setdefault(role, {})
        stalls[step] = stalls.get(step, 0) + 1
        if stalls[step] >= 2:
            if role == LEAD:
                self.wait('stuck', 'The orchestrator stalled twice in a row. Resume when you have looked at it.')
            else:
                self.journal.turn_failed(self.event_key(), role, 'stalled twice')
                self.say(f'The {role} stalled twice on this step; the orchestrator decides what next.', 'problem')
            return
        partner = self.journal.reply_goes_to(role)
        note = (FOUR_STUCK_NOTE.format(minutes=minutes(STUCK_SECONDS), partner=partner) if kind == 'stuck' else
                FOUR_ENDED_NOTE.format(partner=partner))
        self.queue[role].insert(0, {'kind': 'nudge', 'text': note})
        self.say(f"The {role}'s turn {'was stuck' if kind == 'stuck' else 'ended without a reply'}; sending it a note.",
                 'problem')

    def cleared(self, role, what, again):
        """A member other than the orchestrator lost the step it owed (/clear, /resume): the orchestrator decides."""
        if role == LEAD or not self.owing(role) or self.journal.get('paused'):
            return False
        self.journal.turn_failed(self.event_key(), role, f'was {what}')
        self.say(f"The {role}'s conversation was {what} while it owed a reply; the orchestrator decides what next."
                 + again, 'problem')
        return True
