"""The pair's routing rules (PairPolicy), unchanged: the orchestrator's message opens a round and the coder's report
closes it; the ball says whose reply moves the pair forward; held and urgent messages, PAIR-SEND, NOW, WAIT, ASK,
STUCK and DONE."""
from __future__ import annotations

import re

from .. import system
from ..shutdown import job_ids
from ..system import HOME, Late, conversation
from .grammar import COPIED_HEADER, NOTHING_NEW, PROGRESS_ABOVE_WAIT, PROGRESS_LEAD, TO_CODER, TO_ORCHESTRATOR, WAITS_FOR_HUMAN, WAITS_FOR_OTHER, body_of, clock, find_control, header, marker, minutes, note_asks, question_line, question_preview, similar, span_words, split_for_coder, split_notes, split_sends, task_label, trivial
from .pair_text import AFTER_YOU_NOTE, ANSWER, ASK_NOTE, AWAY_WAIT, BRIEFED_NOTE, CARRY, CHECKIN_ABOVE, CHECKIN_HUMAN, CHECKIN_NOTE, CHECKIN_OWED, CLEARED_NOTE, CODER_IDLE_NOTE, ENDED_NOTE, FAREWELL, FAREWELL_WHY, HELD, HUMAN_IDLE_NOTE, IDLE_NOTE, JOBS_DONE_NOTE, LOOP_NOTE, MIXED_NOTE, OWED, OWED_REMINDER, PUSH_NOTE, PUSH_THEN, QUIET_NOTE, QUIET_PAIR_NOTE, REMIND, REMINDER, RESTARTED_NOTE, RESTORED, RESTORED_THEN, RESUMED_NOTE, RETRY_NOTE, SKIP_NOTE, STUCK_NOTE, TRIVIAL_NOTE, TWICE_NOTE, UNSENT_URGENT, URGENT_TAIL, WAIT_REMINDER
from .settings import ENDED_SECONDS, LONG, LOOP_REPEATS, QUESTION_NOTE, QUESTION_REMINDERS, QUIET_ROUNDS, REMINDER_EVERY, STUCK_ANSWER, STUCK_SECONDS, TIME_SCALE, WAIT_BACKGROUND, WAIT_CACHE, WAIT_CACHE_UP_TO, WAIT_DEFAULT, WAIT_MAX, WAIT_MIN
from .view import RelayView

folder_state = Late(system, 'folder_state')
notify = Late(system, 'notify')
time = Late(system, 'time')


class PairPolicy(RelayView):
    """Turn-taking between the two agents of a pair: the orchestrator's message opens a round, the coder's report
    closes it; the ball says whose reply moves the pair forward. Its rules are the pair relay's from before the split
   , moved here unchanged."""

    # The runtime's words for this shape and the controls it leaves to the runtime (all of them).
    BRIEF = 'pair brief'
    OTHERS_RUN = 'the other agent keeps running'
    FAREWELL = FAREWELL
    REVIVED = ('Back after the workspace closed: both agents are on their conversations again, and the relay is paused',
               '', 'right-click → Pairing agents → Relay controls → Resume when you are ready')
    OWN_CONTROLS = frozenset()
    SKIPS = True   # Skip the coder's outstanding report: only these rules have rounds (agent-pair skip checks it)

    def __init__(self, relay):
        super().__init__(relay)
        self.wait_said = {}  # role -> what its last wait line said, so a wait repeated at once is not said again.
        self.restored_told = False  # Whether the first Resume has told the agents the workspace was reopened.

    # without a relay: the CLI, the menu and the briefs
    @staticmethod
    def partner(role):
        """The other agent of the pair, whose label the brief names."""
        return 'coder' if role == 'orchestrator' else 'orchestrator'

    @staticmethod
    def launch_brief(config, role):
        return None  # The pair brief (role_brief).

    # what the runtime asks since the four-agent route; for a pair, what it did before
    def turn_started(self, role, item):
        pass

    def human_typed(self, role, text):
        """The human wrote to a member: in the orchestrator's pane that answers its open question, and resumes a pair
        parked because it needed them."""
        if role == self.lead and self.status['question']:
            self.status['question'] = None
            self.say("The orchestrator's question counts as answered", detail='you wrote in its pane')
        if role == self.lead and self.status['mode'] == 'waiting' and self.status['reason'] == 'needs you':
            # Parked because it needed the human: their message in its pane is what it waited for.
            self.relay.resume()
            self.say('The relay runs again', detail='you wrote to the orchestrator it was parked for')

    def undelivered(self, role, item):
        return False  # The runtime pauses and the message is typed again on Resume.

    def written(self, status):
        return status

    def may_power_off(self):
        return self.status['reason'] in ('done', 'parked')

    @staticmethod
    def member_state(role, status):
        """One member's line in `agent-pair status`."""
        mode, round_ = status.get('mode', 'running'), status.get('round', 0)
        wait = (status.get('waits') or {}).get(role)
        sides = status.get('sides') or {}
        if wait and wait.get('for_coder'):
            return f"waiting for the coder's report on round {status.get('open_round') or round_}"
        if wait and not wait.get('implicit'):
            due = f", check-in at {clock(wait['due'])}" if wait.get('due') else ', check-in sent'
            return f"waiting on its own work since {clock(wait['since'])}{due}"
        if role == 'coder' and status.get('open_round'):
            return (f"working on round {status['open_round']}" if sides.get(role) in ('working', 'delivering')
                    else f"owes the report on round {status['open_round']}")
        if role == 'orchestrator' and status.get('ball') == 'orchestrator':
            return 'has the turn: its next message goes to the coder' if round_ else 'waiting for the task from the human'
        if role == 'coder' and status.get('ball') == 'coder':
            return f'finished round {round_}; its report goes to the orchestrator' + (' on Resume' if mode != 'running' else '')
        return 'waiting for the coder' if role == 'orchestrator' else 'waiting for an instruction'

    @staticmethod
    def status_notes(status):
        """The lines under the members in `agent-pair status`."""
        lines = []
        question = status.get('question')
        if question:
            lines.append(f"Open question for the human (asked {clock(question['asked'])}): {question_preview(question['text'])}")
        held = len(status.get('held_notes') or [])
        if held:
            lines.append(f"{held} message{'s' if held != 1 else ''} from the orchestrator held for the coder's next report.")
        if status.get('held'):
            lines.append(f"{status['held']} message{'s' if status['held'] != 1 else ''} wait for the relay to resume.")
        if status.get('urgent'):
            lines.append('An urgent message waits for the coder to read it after its current command.')
        if status.get('shutdown'):
            lines.append('The PC shuts down once every pair is done (a 15-minute warning first; on for every pair).')
        return lines

    @staticmethod
    def control_rows(status):
        """The pair's own rows in its controls: answer the orchestrator's question, stop waiting for a report (Skip
        only while a report is outstanding)."""
        rows = []
        if status.get('question'):
            rows += [('answer', "Answer the orchestrator's question")]
        if status.get('ball') == 'coder' and status.get('open_round'):
            rows += [('skip', f"Stop waiting for the coder's report on round {status['open_round']}")]
        return rows

    # the pair's state
    def status_defaults(self):
        handshake = self.config['roles']['orchestrator'].get('handshake')
        return {'round': 0, 'reports': 0, 'coder_ready': False, 'orchestrator_ready': not handshake,
                'relayed': {'orchestrator': 0, 'coder': 0},
                # ball: whose reply moves the pair forward; open_round: the instruction the coder owes a report on.
                'ball': 'orchestrator', 'open_round': 0, 'held_notes': [], 'nudged': {},
                'repeats': {}, 'last': {}, 'quiet': 0, 'fingerprint': '',
                # urgent: a PAIR-NOW message the coder has not read yet.
                'urgent': None, 'report_at': time.time()}

    def begin(self):
        self.status['fingerprint'] = folder_state(self.config['folder'])

    def begun(self):
        """Whether the work has begun: the coder has had its first round."""
        return bool(self.status['round'])

    def held_count(self):
        """Messages the policy holds back for a later delivery (the orchestrator's, until the coder's report)."""
        return len(self.status['held_notes'])

    def owes(self, role, purpose):
        status = self.status
        if purpose == 'checkin':
            return (status['ball'] == 'coder' and status['open_round'] if role == 'coder' else
                    status['ball'] == 'orchestrator' and status['round'] and not status['question'])
        if purpose == 'restart':
            return (status['open_round'] if role == 'coder' else
                    status['ball'] == 'orchestrator' and status['round'])
        if purpose == 'relay-turn':
            return status['open_round'] if role == 'coder' else status['ball'] == 'orchestrator'
        if purpose == 'retry':
            return role == 'orchestrator' or status['open_round']
        raise ValueError('Unknown purpose: ' + purpose)

    def automatic_origin(self, role):
        """The agent's own notice continues its work: a coder still owing a report keeps working for the relay."""
        return 'relay' if role == 'orchestrator' or self.status['open_round'] else 'auto'

    def relay_note(self, kind, role):
        return {'retry': RETRY_NOTE, 'restarted': RESTARTED_NOTE, 'remind': REMIND}[kind][role]

    def folded(self, role):
        if role == 'orchestrator':
            self.mixed.add(role)  # Its reply may hold words for the human and for the coder.

    def title_line(self):
        roles = self.config['roles']
        return f"Pair · orchestrator {roles['orchestrator']['label']} · coder {roles['coder']['label']}"

    def introduce(self):
        self.say('Right-click → Pairing agents → Relay controls', detail='to pause, resume, answer a question, move this pane or read the conversation')
        if self.config.get('joined'):
            self.say('Pairing agents that were already running; their conversations carry over. '
                     'When both say READY, give the orchestrator the task.')
        elif not self.config.get('task'):
            self.say('Tell the orchestrator the task in its pane; its reply goes to the coder.')

    def slow_starters(self):
        """The agents still starting that should have said something by now."""
        expected = [r for r in self.members if r == 'coder' or self.config.get('task')]
        return [r for r in expected if self.side[r] == 'starting' and not (r == 'coder' and self.status['coder_ready'])]

    def farewell_why(self, role, reason):
        why = FAREWELL_WHY.get(reason, f'the {self.partner(role)} disconnected')
        return why[role] if isinstance(why, dict) else why

    def early_timers(self):
        self.urgent_unread()

    def late_timers(self):
        self.questions()

    def resumed(self):
        """After Resume: the agent owing the next step hears that the relay runs again. True when it said so itself."""
        self.status.update(repeats={}, quiet=0, nudged={})
        round_ = self.status['open_round'] or self.status['round']
        if self.relay.revived and not self.restored_told and self.status['round']:
            self.restored_told = True
            coder_owes = self.status['ball'] == 'coder' and bool(self.status['open_round'])
            if coder_owes:
                self.status['waits'].pop('coder', None)  # The note takes the place of its check-in.
                self.queue['coder'].insert(0, {'kind': 'nudge', 'text': RESTORED.format(
                    who='you', then=RESTORED_THEN['coder'].format(round=round_))})
            self.queue['orchestrator'].insert(0, {'kind': 'nudge', 'text': RESTORED.format(
                who='you or the coder', then=RESTORED_THEN['orchestrator-waits' if coder_owes else 'orchestrator'].format(round=round_))})
            self.say('Resumed.', detail='both agents are told the workspace was reopened' if coder_owes else
                     'the orchestrator is told the workspace was reopened')
            return True
        # The orchestrator owes the next message but has nothing coming (it stalled, or answered you while
        # paused): without a word from the relay the pair would wait forever.
        if (self.status['ball'] == 'orchestrator' and self.status['round'] and self.side['orchestrator'] == 'idle'
                and not self.queue['orchestrator'] and 'orchestrator' not in self.pending
                and 'orchestrator' not in self.status['failures']):
            self.queue['orchestrator'].append({'kind': 'nudge', 'text': RESUMED_NOTE})
        return False

    def checkin_text(self, role, wait, now, ago):
        """What a check-in says: what it is owed, what became of its text above PAIR-WAIT, where its reply goes."""
        round_ = self.status['open_round'] or self.status['round']
        carry = CARRY[role].format(round=round_)
        if wait.get('implicit'):
            answered = self.status.get('answered_human') if role == 'orchestrator' else None
            text = (HUMAN_IDLE_NOTE.format(ago=minutes(round(now - answered))) if answered else
                    IDLE_NOTE.format(ago=ago, owed=OWED[role].format(round=round_), carry=carry, human=CHECKIN_HUMAN[role]))
        else:
            tasks = (' At the end of that turn you had running: ' + ', '.join(wait['tasks']) + '.') if wait.get('tasks') else ''
            owes = (self.status['ball'] == 'coder' and self.status['open_round'] if role == 'coder' else
                    self.status['ball'] == 'orchestrator' and self.status['round'])
            other = self.partner(role)
            owed = CHECKIN_OWED[role].format(round=round_) if owes else ''
            above = CHECKIN_ABOVE[wait.get('above', 'unsent')].format(other=other)
            text = CHECKIN_NOTE.format(ago=ago, tasks=tasks, above=above, carry=carry, other=other, owed=owed,
                                       human=CHECKIN_HUMAN[role])
        if role == 'orchestrator' and self.status['shutdown'] and (
                self.status.get('stuck_pushed') or self.status['question'] or not wait.get('tasks')):
            text += ' ' + AWAY_WAIT  # An over-careful agent might wait all night for the human.
        if role == 'orchestrator' and self.status['footnotes']:
            text += '\n\n' + '\n'.join(self.status['footnotes'])  # Relay notes otherwise wait for a report.
            self.status['footnotes'] = []
        return text

    def quiet_nudge(self, quiet):
        """Shutdown chosen and nothing happened for a while: the agent owing the next step is asked if it is stuck."""
        role = 'coder' if self.status['ball'] == 'coder' and self.status['open_round'] else 'orchestrator'
        round_ = self.status['open_round'] or self.status['round']
        return role, QUIET_PAIR_NOTE.format(minutes=minutes(round(quiet)), carry=CARRY[role].format(round=round_),
                                            answer=minutes(round(STUCK_ANSWER * TIME_SCALE)))

    def after_you_check(self, now):
        """The coder answered the human while it owed a report, and has been quiet since: it is reminded to report."""
        since = self.after_you.get('coder')
        if (since is not None and now - since >= ENDED_SECONDS and self.status['mode'] == 'running'
                and self.side['coder'] == 'idle' and self.status['open_round'] and not self.queue['coder']
                and 'coder' not in self.pending and not self.status['waits'].get('coder')):
            del self.after_you['coder']
            self.queue['coder'].insert(0, {'kind': 'nudge', 'text': AFTER_YOU_NOTE.format(round=self.status['open_round'])})
            self.say('The coder still owes its report after talking to you; sending it a note.')

    def stalled(self, role, kind):
        """A stalled agent is sent back to work, unless it already stalled on this step: the coder's step then goes to
        the orchestrator, and an orchestrator stalling twice pauses the pair."""
        if role == 'coder' and not self.status['open_round']:
            # A coder owing no report was answering you or itself: "carry on, then report" would
            # send the orchestrator a report nobody asked for.
            self.say("The coder's turn ended without a reply", detail='it owes no report, so it gets no note')
            return
        step = str(self.status['open_round'] if role == 'coder' else self.status['round'])
        stalls = self.status['stalls'].setdefault(role, {})
        stalls[step] = stalls.get(step, 0) + 1
        if stalls[step] >= 2:
            if role == 'coder':
                self.status['open_round'] = 0
                self.queue['orchestrator'].append({'kind': 'note', 'text': TWICE_NOTE})
                self.say('The coder stalled twice on this step; the orchestrator decides what next.', 'problem')
            else:
                self.wait('stuck', 'The orchestrator stalled twice in a row. Resume when you have looked at it.')
            return
        note = (STUCK_NOTE[role].format(minutes=minutes(STUCK_SECONDS)) if kind == 'stuck' else ENDED_NOTE[role])
        self.queue[role].insert(0, {'kind': 'nudge', 'text': note})
        self.say(f"The {role}'s turn {'was stuck' if kind == 'stuck' else 'ended without a reply'}; sending it a note.", 'problem')

    def cleared(self, role, what, again):
        """A coder cleared while it owed a report: the orchestrator decides what next. True when said here."""
        if role == 'coder' and self.status['open_round']:
            round_, self.status['open_round'] = self.status['open_round'], 0
            self.queue['orchestrator'].append({'kind': 'note', 'text': CLEARED_NOTE})
            self.say(f"The coder's conversation was {what} while it owed the report on round {round_}; "
                     'the orchestrator decides what next.' + again, 'problem')
            return True
        return False

    def control(self, command, data):
        """The pair's own controls: the human's answer to the orchestrator's question, and Skip."""
        if command == 'answer' and str(data.get('text') or '').strip():
            answer = str(data['text']).strip()
            self.status['question'] = None
            conversation(self.dir, 'You → Orchestrator · answer', answer)
            self.queue['orchestrator'].insert(0, {'kind': 'answer', 'text': answer})
            self.say('Your answer goes to the orchestrator.' if self.status['mode'] == 'running' else
                     'Your answer goes to the orchestrator when you resume.')
        elif command == 'skip' and self.status['ball'] == 'coder':
            round_ = self.status['open_round'] or self.status['round']
            self.queue['coder'] = [item for item in self.queue['coder'] if item['kind'] not in ('instruction', 'nudge')]
            self.status['open_round'] = 0
            self.status['failures'].pop('coder', None)
            self.after_you.pop('coder', None)
            # The coder's turn ended without its hook (Esc), so it is free again; the screen check still guards the paste.
            self.side['coder'], self.origin['coder'] = 'idle', None
            self.queue['orchestrator'].append({'kind': 'note', 'text': SKIP_NOTE})
            self.say(f"Stopped waiting for the coder's report on round {round_}; the orchestrator decides what next.")

    def delivered(self, role, item, again, text):
        """A message went into a pane: an instruction opens its round, a report (or a relay note) gives the
        orchestrator the ball and takes the held messages and footnotes along."""
        kind = item['kind']
        if kind == 'answer':
            self.say(f'Relay → {role.title()}', detail='your answer', message=item['text'])
            return
        if kind == 'instruction':
            self.status['open_round'] = item['round']
            self.status['relayed']['orchestrator'] += not again
        elif kind == 'update':
            # The turn stays where it is: while a round is open or queued, the orchestrator's reply to an update goes
            # to the waiting coder or back with its report (handing it the turn made its reply a
            # second round for a coder already on round 3). Held messages and relay notes wait for a report.
            pass
        else:
            self.status.update(ball='orchestrator', held_notes=[], footnotes=[])
            if kind == 'report':
                self.status['relayed']['coder'] += not again
        body = text.split('\n\n', 1)[-1]
        who, what = {'instruction': ('Orchestrator → Coder', f"round {item.get('round')}"
                                                                + (f" · {item['extra']}" if item.get('extra') else '')),
                     'report': ('Coder → Orchestrator', f"round {item.get('round')}"),
                     'update': ('Coder → Orchestrator', 'update'),
                     'note': ('Relay → Orchestrator', 'note')}[kind]
        self.say(who, detail=f'{what} · {len(body):,} chars', message=body[:300])

    # replies
    def became_ready(self, role, text):
        """Its first ready reply after the brief (the runtime has marked it ready): True when the turn is spent on it."""
        if not self.status['round']:
            self.say('Coder is ready.' if role == 'coder' else 'Orchestrator is ready: tell it the task in its pane.')
            return True
        self.say(f'The {role} has the pair brief again.')
        again = self.rebriefed.pop(role, None)
        # Given the brief again mid-run, agents often carried on working instead of answering READY, and that turn
        # was thrown away (scans of real pairs: five times, once a PAIR-NOW of 4,000 characters, and
        # notes for the human). A turn that says more than READY is handled like any other.
        if (re.fullmatch(r'[\W_]*(?:ready[\W_]*)?', text, re.I) or self.status['mode'] == 'stopped'
                or (role == 'coder' and not self.status['open_round'])):
            if again == 'compact':
                self.briefed(role)
            return True
        return False

    def taken_over(self, role):
        """The human wrote to the coder after its turn on the open round stopped on an error: whether it finished that
        round is unknown until it answers a relay message about it (see turn_ended)."""
        if role == 'coder' and self.status['open_round'] and self.status['ball'] == 'coder':
            self.status.setdefault('taken_over', {})['coder'] = self.status['open_round']

    def turn_ended(self, role, origin, text, answering=None):
        """A turn of the pair's, to route: notes go to the human, then the coder's report or the orchestrator's
        message. The pair's rounds say what a reply answers; answering (the item that started the turn) matters once:
        after the human took over a failed round, the reply to the brief typed again is no report on that round."""
        if role == 'coder' and origin == 'relay':
            uncertain = (self.status.get('taken_over') or {}).pop('coder', None)
            if uncertain and uncertain == self.status['open_round'] and (answering or {}).get('kind') == 'setup':
                # Audit finding 1: it goes on as progress and the round stays open; the orchestrator decides.
                origin = 'auto'
                self.say(f'The coder answered its brief again; round {uncertain} stays open', 'problem',
                         detail='its turn on that round stopped on an error and you took over; its reply goes on as '
                                'progress, not as the report')
        asked = False
        text, notes = split_notes(text)  # Notes first: a header the agent copied may follow one.
        if notes:
            self.note(role, notes)
            asking = [note for note in notes if note_asks(note)]
            if role == 'orchestrator' and asking and not self.status['question'] and self.status['mode'] != 'stopped':
                self.ask('\n\n'.join(asking))  # Seen live: a question put in a note; it still gets the 15-minute push.
                asked = True
        split = split_for_coder(text) if role == 'orchestrator' else None
        if split and split[1] and not trivial(split[0]):
            # Words for the human, then a header and the message for the coder: only the message goes on.
            conversation(self.dir, 'Orchestrator → You (before its message for the coder)', split[0])
            text, addressed = split[1], True
        else:  # Opening with a header for the other agent: meant for it, even in an answer to the human.
            addressed = bool((TO_CODER if role == 'orchestrator' else TO_ORCHESTRATOR).match(text))
        text = COPIED_HEADER.sub('', text, count=1).strip() or text
        # A turn of its own work ends the wait it was in (a new PAIR-WAIT carries on from it); a reply to
        # the human does not.
        previous = self.status['waits'].pop(role, None) if origin != 'you' else None
        if role == 'coder':
            self.coder_reply(origin, text, bool(notes), previous, addressed)
        else:
            self.orchestrator_reply(origin, text, bool(notes), previous, asked, addressed)

    # waiting, questions, notes and urgent messages
    def waiting(self, role, seconds, text, previous=None, sent=False):
        """The agent has nothing to pass on yet: nothing is sent (sent: its text above went on as progress), and the
        relay checks in later."""
        now = time.time()
        tasks = [task_label(task) for task in self.background[role]]
        previous = previous or {}
        conversation(self.dir, f'{role.title()} · waiting' + (' (its text went on as progress)' if sent else ' (not sent)'),
                     text or '(only a note for the human)')
        above = body_of(text or '')
        # What it waits for, in the strip (asked: "Why are you waiting for 20 minutes even though
        # nothing is working?"; the strip said only how long).
        reason = next((line.strip(' *_#>`-•') for line in above.splitlines() if line.strip(' *_#>`-•')), '')
        round_ = self.status['open_round']
        if role == 'orchestrator' and not tasks and self.status['ball'] == 'coder' and round_:
            # It only waits for the coder (often after answering the human): the coder's report or update wakes it,
            # so no timer and no check-in (those check-ins only cost turns).
            self.status['waits'][role] = {'since': previous.get('since', now), 'at': now, 'due': None, 'tasks': [],
                                          'for_coder': True, 'alerted': previous.get('alerted', False)}
            if self.wait_said.get(role) != ('coder', round_):
                self.wait_said[role] = ('coder', round_)
                self.say(f"The orchestrator waits for the coder's report on round {round_}")
            return
        span = min(max(seconds, WAIT_MIN), WAIT_MAX) if seconds else WAIT_BACKGROUND if tasks else WAIT_DEFAULT
        if WAIT_CACHE < span <= WAIT_CACHE_UP_TO:
            span = WAIT_CACHE  # Within the hour of Claude's prompt cache, before its idle compaction.
        due = now + span * TIME_SCALE
        # Answering a check-in with PAIR-WAIT again while nothing of its own runs: it is probably waiting for the other
        # agent or the human, which PAIR-WAIT tells nobody (a coder for 1 h 40 min; a Haiku
        # orchestrator waiting for a key only the human had). The human hears of it once, after two in a row.
        checked = bool(previous) and previous.get('due') is None and not previous.get('for_coder')
        idle = previous.get('idle', 0) + 1 if checked and not tasks else 0
        self.status['waits'][role] = {'since': previous.get('since', now), 'at': now, 'due': due,
                                      'tasks': tasks[:6], 'alerted': previous.get('alerted', False), 'idle': idle,
                                      'idle_alerted': previous.get('idle_alerted', False) if idle else False,
                                      'above': 'sent' if sent else 'unsent' if above else ''}
        if idle >= 2 and not self.status['waits'][role]['idle_alerted']:
            self.status['waits'][role]['idle_alerted'] = True
            self.say(f'The {role} keeps answering check-ins with PAIR-WAIT, with nothing of its own running that the '
                     'relay can see', 'problem', detail='it may be waiting for the other agent or for you: look at its pane')
            notify(f'Agent relay — the {role} may be stuck waiting',
                   'It answered two check-ins in a row with PAIR-WAIT, with no background work the relay can see. '
                   'Look at its pane.')
        # A Claude woken by each helper that finishes waits again at once: say it again only when the check-in
        # moves by ten minutes or more, or ten minutes after the last line (12 lines in 5 minutes were seen).
        said = self.wait_said.get(role)
        if said and said[0] == 'time' and abs(due - said[1]) < 600 * TIME_SCALE and now - said[2] < 600 * TIME_SCALE:
            return
        self.wait_said[role] = ('time', due, now)
        running = ', '.join(tasks[:3]) + (', …' if len(tasks) > 3 else '') + '; ' if tasks else ''
        self.say(f'The {role} is waiting for {span_words(span * TIME_SCALE)}',
                 detail=f'{running}the relay checks in at {clock(due)} unless it carries on first', message=reason[:200])

    def ask(self, question):
        """A question for the human that does not stop the relay; it stays open until they answer."""
        self.status['question'] = {'text': question[:6000], 'asked': time.time(), 'noted': False, 'reminded': 0}
        self.status['waits'].pop('orchestrator', None)
        conversation(self.dir, 'Orchestrator → You · question (not sent to the coder)', question)
        line = question_line(question)
        self.say('The orchestrator asks you a question', 'problem', message=line[:300], for_you=True)
        notify('Agent relay — the orchestrator has a question', line[:300] + '\n\nAnswer in its pane, or right-click → Pairing agents → Relay controls.')

    def questions(self):
        """An open question: the human is reminded now and then; once, the orchestrator hears no answer came."""
        question = self.status['question']
        if not question:
            return
        elapsed = time.time() - question['asked']
        due = [limit for limit in QUESTION_REMINDERS if elapsed >= limit * TIME_SCALE]
        if len(due) > question['reminded']:
            question['reminded'] = len(due)
            notify('Agent relay — the orchestrator is still waiting for your answer', question_line(question['text'])[:300])
        if (not question['noted'] and elapsed >= QUESTION_NOTE * TIME_SCALE and self.status['mode'] == 'running'
                and self.side['orchestrator'] == 'idle' and 'orchestrator' not in self.pending and not self.queue['orchestrator']
                and time.monotonic() - self.heard_human.get('orchestrator', -1e9) >= ENDED_SECONDS):
            question['noted'] = True
            self.queue['orchestrator'].insert(0, {'kind': 'nudge', 'text': ASK_NOTE.format(minutes=minutes(round(elapsed)))})
            self.say(f'No answer from you for {minutes(round(elapsed))}', detail='the orchestrator is told to assume and carry on')

    def send_urgent(self, text, round_):
        """PAIR-NOW: the coder reads the message after its current tool call, through its hooks (or a joined
        Codex's server), instead of it coming back to the orchestrator with the report."""
        body = header('orchestrator', 'coder', f'round {round_} · urgent') + '\n\n' + text
        if len(body) > 9000:  # Hook context is capped at 10,000 characters.
            messages = self.dir / 'messages'
            messages.mkdir(exist_ok=True)
            path = messages / f'{time.strftime("%H%M%S")}-urgent-round-{round_}.md'
            path.write_text(text)
            body = (header('orchestrator', 'coder', f'round {round_} · urgent') +
                    f'\n\nAn urgent message from the orchestrator was saved to a file. Read it now:\n{path}')
        body += URGENT_TAIL.format(round=round_)
        conversation(self.dir, f'Orchestrator → Coder · round {round_} · urgent', text)
        watcher = self.watching.get('coder')
        if watcher:
            if watcher.steer(body):
                self.status['relayed']['orchestrator'] += 1
                self.say('Orchestrator → Coder', detail=f'round {round_} · urgent, added to its running turn', message=text[:300])
            else:
                self.status['held_notes'].append(UNSENT_URGENT.format(round=round_) + text)
                self.say("The coder's running turn did not take the urgent message; it goes back to the orchestrator "
                         'with the report.', 'problem')
            return
        folder = self.dir / 'urgent' / 'coder'
        folder.mkdir(parents=True, exist_ok=True)
        name = f'{time.time_ns()}.md'
        (folder / (name + '.part')).write_text(body)
        (folder / (name + '.part')).replace(folder / name)
        self.status['urgent'] = {'file': name, 'round': round_, 'text': text}
        self.say(f'Urgent message for the coder on round {round_}', detail='it reads it after its current command')

    def urgent_read(self, role):
        urgent = self.status['urgent']
        if role != 'coder' or not urgent:
            return
        self.status['urgent'] = None
        self.status['relayed']['orchestrator'] += 1
        self.say('Orchestrator → Coder', detail=f'round {urgent["round"]} · urgent, read mid-turn', message=urgent['text'][:300])

    def urgent_unread(self):
        """An urgent message the coder's turn ended before reading: a waiting coder gets it at once; otherwise
        it goes back to the orchestrator with the report, like any message written while the coder worked."""
        urgent = self.status['urgent']
        if not urgent or self.side['coder'] in ('working', 'delivering', 'starting') or 'coder' in self.pending:
            return
        path = self.dir / 'urgent' / 'coder' / urgent['file']
        try:
            path.rename(path.with_suffix('.relay'))  # The hook claims it the same way, so it is never read twice.
        except OSError:
            return  # The hook took it after all; its event says so.
        self.status['urgent'] = None
        if self.status['open_round'] and self.status['mode'] == 'running':
            self.queue['coder'].append({'kind': 'instruction', 'round': urgent['round'], 'text': urgent['text'],
                                        'extra': 'urgent'})
        else:
            self.status['held_notes'].append(UNSENT_URGENT.format(round=urgent['round']) + urgent['text'])
            self.say('The coder finished before reading the urgent message; it goes back to the orchestrator with the report.')

    def reminders_for(self, role):
        """What a fresh brief adds for an agent the pair was waiting on."""
        extra = ''
        wait = self.status['waits'].get(role)
        if wait and not wait.get('implicit') and not wait.get('for_coder'):
            extra += WAIT_REMINDER.format(since=clock(wait['at']), due=clock(wait['due'] or time.time()))
        if role == 'coder' and self.status['open_round']:
            extra += OWED_REMINDER.format(round=self.status['open_round'])
        return extra

    def briefed(self, role):
        """Back from a fresh brief: an agent the pair waits on carries on, unless it is waiting on its own work."""
        if self.status['waits'].get(role) or self.status['mode'] != 'running':
            return
        owes = (self.status['ball'] == 'coder' and self.status['open_round'] if role == 'coder' else
                self.status['ball'] == 'orchestrator' and not self.status['question'])
        if owes:
            self.queue[role].insert(0, {'kind': 'nudge', 'text': BRIEFED_NOTE[role]})

    def coder_reply(self, origin, text, noted=False, previous=None, addressed=False):
        """The coder's turn. A line starting PAIR-SEND: goes to the orchestrator whatever the rest of the turn does:
        inside a report it stays in the report; otherwise (a reply to the human, a wait) it goes as an update."""
        text, sends = split_sends(text)
        self.coder_turn(origin, text, noted, previous, sends, addressed)
        if sends and self.status['mode'] != 'stopped':
            self.update('\n\n'.join(sends), 'sent with PAIR-SEND')
            self.say('The coder sent the orchestrator a message', detail='with PAIR-SEND, as an update')

    def coder_turn(self, origin, text, noted, previous, sends, addressed=False):
        """Everything of the coder's turn but its PAIR-SEND: lines; a path that forwards the turn takes them along
        (and empties the list)."""
        def take_sends(body):
            together = '\n\n'.join([body] + sends if body else sends)
            sends.clear()
            return together
        open_round = self.status['open_round']
        mark = marker(text)
        send = bool(mark and mark[0] == 'send')
        if send:
            # The human asked it to pass this on: without PAIR-SEND its answer to them stays with them.
            text, mark = body_of(text), None
        elif addressed and origin == 'you':
            # It opened with a header for the orchestrator, or "To the orchestrator:": as if it had used PAIR-SEND.
            if mark and mark[0] == 'wait':
                sends.append(body_of(text))  # Progress while it still waits: an update, and the wait goes on.
                text, mark = '', None
            else:
                send = True
        if origin == 'auto':
            # Its background work finished after it had reported. A result goes on to the orchestrator at once: before,
            # a gate's FAIL verdict and four other results sat unseen until the orchestrator's own timer.
            # A turn that is still waiting (PAIR-WAIT) or says nothing stays here, so the two never ping-pong.
            progress = bool(mark and mark[0] == 'wait') and len(body_of(text)) >= PROGRESS_ABOVE_WAIT
            # "…has finished. There's nothing new to report" woke the orchestrator for nothing (Haiku).
            unchanged = len(text) < 600 and bool(NOTHING_NEW.search(text))
            if (not text or trivial(text) or (mark and mark[0] == 'wait' and not progress) or unchanged
                    or self.status['mode'] == 'stopped'):
                conversation(self.dir, 'Coder, after a background task (not forwarded)', text or '(no reply text)')
                return
            self.update(take_sends(body_of(text) if progress else text))
            return
        if not (origin == 'relay' or (origin is None and open_round) or send):
            conversation(self.dir, 'Coder → You (not forwarded)', text or '(no reply text)')
            if text or not sends:
                self.say('The coder answered you', detail='that reply stays with you')
            if open_round:
                self.after_you['coder'] = time.monotonic()
            return
        if send and not open_round:
            if not text or trivial(text) or self.status['mode'] == 'stopped':
                conversation(self.dir, 'Coder · PAIR-SEND with nothing to send (not forwarded)', text or '(no reply text)')
                return
            self.update(take_sends(text), 'passed on at your request')  # It owes no report, so this goes as an update.
            self.say('The coder passed on what you asked it to send', detail='to the orchestrator as an update')
            return
        if mark and mark[0] == 'wait':
            # Results and reports written above PAIR-WAIT go to the orchestrator as progress, and the wait goes on
            # (scans of 21 real pairs: 17 of 167 coder waits in one project hid results, once for 8 hours;
            # treating such text as the report, as tried that morning, closed rounds while their jobs still ran).
            above = body_of(text)
            found = find_control(text)
            if open_round and above and WAITS_FOR_OTHER.search(found[2] if found else ''):
                # It says it waits for the orchestrator (or the human): "PAIR-WAIT: the orchestrator's answer on kelvin
                # support" (Haiku). That wait would reach nobody; its turn is its report.
                text, mark = above, None
                self.say('The coder ended with PAIR-WAIT for the orchestrator', detail='its turn is passed on as its report')
            else:
                sent = len(above) >= PROGRESS_ABOVE_WAIT and self.status['mode'] != 'stopped'
        if mark and mark[0] == 'wait':
            if sent:
                self.update(take_sends(above), 'progress, written above PAIR-WAIT',
                            lead=PROGRESS_LEAD.format(round=open_round) if open_round else '')
                self.say('The coder wrote its progress above PAIR-WAIT', detail='it goes to the orchestrator; the wait goes on')
            if open_round:
                self.waiting('coder', mark[1], text, previous, sent=sent)
            else:
                conversation(self.dir, 'Coder · waiting (it owes no report)', text)
            return
        self.after_you.pop('coder', None)
        self.status['quiet_checkins'].pop('coder', None)
        round_ = open_round or self.status['round']
        self.status['open_round'] = 0
        # A message for it while it waited that has not reached it yet goes back with this report, so it is never
        # delivered after the report as well as sent again (Haiku: the coder got --kelvin twice).
        late = [item for item in self.queue['coder'] if item.get('extra') == 'while you wait']
        if late:
            self.queue['coder'] = [item for item in self.queue['coder'] if item not in late]
            self.status['held_notes'] += [item['text'] for item in late]
            self.say("The orchestrator's message did not reach the coder before its report",
                     detail='it goes back to the orchestrator with the report')
        if sends:
            text = take_sends(text)
        if (text and trivial(text)) or (noted and not text):
            # Nothing to pass on (a lone "."): the turn goes back to the orchestrator without waking it.
            what = f'"{text[:40]}"' if text else 'a note for the human'
            conversation(self.dir, f'Coder → Orchestrator · report on round {round_} (not sent: nothing in it)',
                         text or '(only a note for the human)')
            note = TRIVIAL_NOTE.format(round=round_, what=what)
            if self.status['held_notes']:
                self.queue['orchestrator'].append({'kind': 'note', 'text': note})  # Its held messages go back now.
            else:
                self.footnote(note)
                self.status['ball'] = 'orchestrator'
            self.say(f'The coder answered round {round_} with nothing to pass on', detail='the orchestrator is not disturbed')
            return
        text = text or '(The coder ended its turn without a written report.)'
        conversation(self.dir, f'Coder → Orchestrator · report on round {round_}', text)
        self.queue['orchestrator'].append({'kind': 'report', 'round': round_, 'text': text})
        self.status['reports'] += 1
        if self.status['reports'] % REMINDER_EVERY == 0:
            self.footnote(REMINDER)
        self.progress_check()
        self.loop_check('report', text)
        if self.status['mode'] == 'paused':
            self.say("Holding the coder's report until you resume.")

    def update(self, text, why='update after its background work', lead=''):
        """The coder's result from work that finished after its report (or a message the human asked it to pass on,
        or progress written above PAIR-WAIT): to the orchestrator, ending any wait it is in. Updates that pile up while
        the orchestrator is busy go as one."""
        conversation(self.dir, f'Coder → Orchestrator · {why}', text)
        text = lead + text
        queued = next((item for item in self.queue['orchestrator'] if item['kind'] == 'update'), None)
        if queued:
            queued['text'] += '\n\n---\n\n' + text
        else:
            self.queue['orchestrator'].append({'kind': 'update', 'round': self.status['round'], 'text': text})
        if self.status['mode'] == 'paused':
            self.say("Holding the coder's update until you resume.")

    def orchestrator_reply(self, origin, text, noted=False, previous=None, asked=False, addressed=False):
        """The orchestrator's turn. Its reply to the relay (a report, a note) goes to the coder. Its answer to the human
        stays with them once the work has begun, unless it ends with PAIR-SEND (or PAIR-NOW, or opens with a header for
        the coder); lines starting PAIR-SEND: go to the coder on their own. Before the first round the human's message
        is the task, and the reply to it goes to the coder."""
        # Talking with the orchestrator must not turn into work for the coder. Each answer
        # to the human went on as the next round (or rode along while the coder worked), even a status answer or a question.
        human = origin == 'you' and bool(self.status['round'])
        # Seen in a real pair: a reply to a turn that also carried the human's folded message went to the coder
        # whole (a bare PAIR-SEND at its end). Such a reply stays with the human; only an addressed section or
        # PAIR-SEND: lines may go on, and otherwise the orchestrator is asked to send the coder's part on its own.
        mixed = 'orchestrator' in self.mixed and bool(self.status['round'])
        self.mixed.discard('orchestrator')
        if mixed:
            human = True
        sends = []
        if human:
            text, sends = split_sends(text)
        if not text and not noted and not sends:
            conversation(self.dir, 'Orchestrator (not forwarded)', '(no reply text)')
            self.say('The orchestrator ended its turn without a reply; nothing to forward.', 'problem')
            return
        mark = marker(text)
        whole = bool(mark and mark[0] == 'send')
        if mark and mark[0] in ('send', 'now'):
            text = body_of(text) or text  # The word itself is not passed on.
            mark = None if whole else mark
        explicit = whole or addressed or bool(mark and mark[0] == 'now')
        if mixed and not addressed and not sends and ((mark is None and not trivial(text)) or whole or
                                                     (mark and mark[0] in ('now', 'done'))):
            self.hold_mixed(text, done=bool(mark and mark[0] == 'done'))
            return
        if mixed and not addressed:
            explicit = False  # A bare PAIR-SEND or PAIR-NOW cannot make a mixed reply the coder's.
            if mark and mark[0] in ('now', 'done'):
                mark = None
        if human and explicit:
            human = False  # Meant for the coder as a whole.
            text, sends = '\n\n'.join(part for part in [text, *sends] if part), []
        if human and sends and mark and mark[0] in ('wait', 'ask', 'stuck'):
            self.instruct('\n\n'.join(sends))  # Its PAIR-SEND: lines go on whatever the rest of the turn does.
            sends = []
        if mark and mark[0] == 'done':
            jobs = self.pair_jobs() if self.status['shutdown'] and not self.status.get('done_pushed') else []
            if jobs:
                # They keep the PC on while they work: once, the orchestrator is asked to stop what is not needed.
                self.status['done_pushed'] = True
                conversation(self.dir, 'Orchestrator · done (asked about the jobs still running)', text)
                self.queue['orchestrator'].insert(0, {'kind': 'nudge', 'text': JOBS_DONE_NOTE.format(
                    jobs=job_ids(jobs, self.config.get('panes')))})
                self.say('The orchestrator ended with PAIR-DONE while jobs from this folder still run', 'shutdown',
                         detail='it is asked once to stop only its own jobs that are no longer needed')
                return
            # Final: the relay stops and lets the panes go, so nothing said afterwards is forwarded.
            conversation(self.dir, 'Orchestrator · done', text)
            self.status.update(mode='stopped', reason='done', held_notes=[], footnotes=[], waits={}, question=None)
            self.say('✓ Finished: the orchestrator ended the relay with PAIR-DONE.', 'done')
            notify('Agent relay — finished', self.config['folder'].replace(str(HOME), '~'))
            return
        if self.status['mode'] != 'running' and origin != 'relay' and not (explicit or sends):
            conversation(self.dir, 'Orchestrator → You (not forwarded: relay paused)', text)
            self.say('The orchestrator answered you while the relay is paused', detail='that reply stays with you')
            return
        if human and not (mark and mark[0] in ('wait', 'ask', 'stuck')):
            self.status['answered_human'] = time.time()  # The check-in after a quiet spell says so.
            if (self.status['waits'].get('orchestrator') or {}).get('implicit'):
                del self.status['waits']['orchestrator']  # Its quiet spell starts again from this answer.
            if text and not trivial(text):
                conversation(self.dir, 'Orchestrator → You (not sent to the coder)', text)
            if not sends:
                self.say('The orchestrator answered you', detail='that reply stays with you; nothing went to the coder')
                return
            self.say('The orchestrator answered you', detail='its PAIR-SEND: lines go to the coder; the rest stays with you')
            self.instruct('\n\n'.join(sends))
            return
        self.status.pop('answered_human', None)
        found = find_control(text) if mark and mark[0] == 'wait' else None
        if found and WAITS_FOR_HUMAN.search(found[2]) and body_of(text) and not self.status['question']:
            # "PAIR-WAIT for the human's answer": PAIR-WAIT reaches nobody, so it is their question (Haiku
            # waited on the human that way and was never answered).
            self.ask(body_of(text))
            return
        if (mark and mark[0] == 'wait') or trivial(text):
            self.idle_coder_check(origin, text)
            self.waiting('orchestrator', mark[1] if mark else None, text, previous)
            return
        if mark and mark[0] == 'ask':
            if not asked:
                self.ask(body_of(text) or text)
                return
            # Seen live: the question went in a note, the coder's instructions above PAIR-ASK. Those still go on.
            text, mark = body_of(text), None
            if not text or trivial(text):
                return
        if mark and mark[0] == 'stuck':
            if not self.status.get('stuck_pushed'):
                # Agents give up too readily: once, they are asked to make sure.
                self.status['stuck_pushed'] = True
                conversation(self.dir, 'Orchestrator · stuck (asked to make sure)', text)
                self.queue['orchestrator'].insert(0, {'kind': 'nudge',
                                                      'text': PUSH_NOTE.format(then=PUSH_THEN[bool(self.status['shutdown'])])})
                self.say('The orchestrator says it cannot go on without you', 'problem', detail='it is asked once to make sure')
            else:
                self.park('the orchestrator cannot go on without you', body_of(text) or text)
            return
        self.instruct(text, urgent=bool(mark and mark[0] == 'now'))

    def hold_mixed(self, text, done=False):
        """A mixed reply is kept from the coder; the orchestrator is asked once to send the coder's part on its own,
        so nothing waits for the human at night."""
        conversation(self.dir, 'Orchestrator → You (held: your message was folded into the relay\'s turn)', text)
        self.say('Held the orchestrator\'s reply', 'problem',
                 detail='your message was folded into the relay\'s turn; it is asked to send the coder\'s part on its own')
        self.queue['orchestrator'].insert(0, {'kind': 'nudge', 'text': MIXED_NOTE.format(
            done=' If you meant to end the pair, send PAIR-DONE again on its own.' if done else '')})

    def idle_coder_check(self, origin, text):
        """A wait before the coder has had any work, after words that were probably meant for it (or speak of it as
        busy): the orchestrator hears at once that nothing went, rather than at the check-in."""
        above = body_of(text)
        # Only before the coder's first round: later, a wait while the coder idles is often right (its background
        # judges finish after its report; a job outside both agents), and the check-in at the time given covers it.
        if (origin == 'you' or self.status['ball'] != 'orchestrator' or self.status['open_round'] or self.status['round']
                or not above or trivial(above) or self.status['mode'] != 'running' or self.status.get('idle_told') == 0):
            return
        if self.background['orchestrator'] and not re.search(r'\bcoder\b', above, re.I):
            return  # It waits on its own helper or job.
        self.status['idle_told'] = 0
        self.queue['orchestrator'].insert(0, {'kind': 'nudge', 'text': CODER_IDLE_NOTE})
        self.say('The orchestrator ended with PAIR-WAIT, but the coder has nothing to do', 'problem',
                 detail='it is told that nothing was sent')

    def instruct(self, text, urgent=False):
        """The orchestrator's message for the coder: the next round, or, while the coder still owes a report, straight
        to it if it waits, at once if urgent, and otherwise back to the orchestrator with that report."""
        self.status['stuck_pushed'] = False
        self.status.pop('done_pushed', None)
        self.status.pop('answered_human', None)
        self.status['waits'].pop('orchestrator', None)
        self.status['quiet_checkins'].pop('orchestrator', None)
        if self.status['ball'] == 'coder':
            open_round = self.status['open_round']
            round_ = open_round or self.status['round']
            running = self.status['mode'] == 'running'
            if open_round and running and (self.status['waits'].get('coder') or self.side['coder'] == 'idle'):
                # The coder is between turns (waiting on its own job): the message can go straight to it.
                self.queue['coder'].append({'kind': 'instruction', 'round': round_, 'text': text, 'extra': 'while you wait'})
                conversation(self.dir, f'Orchestrator → Coder · round {round_}, while the coder waits', text)
                return
            if open_round and running and urgent:
                self.send_urgent(text, round_)
                return
            self.status['held_notes'].append(text)
            conversation(self.dir, f'Orchestrator · held until the report on round {round_}', text)
            if open_round:
                self.say("Holding the orchestrator's message",
                         detail=f'the coder is still on round {round_}; it goes back to the orchestrator with that report')
            elif self.status['mode'] == 'running':
                self.say("Holding the orchestrator's message",
                         detail=f'round {round_} is on its way to the coder; it goes back to the orchestrator with that report')
            else:
                why = f" ({self.status['reason']})" if self.status['reason'] else ''
                self.say("Holding the orchestrator's message",
                         detail=f"the coder finished round {round_}, but the relay is {self.status['mode']}{why}; "
                                'it goes to the orchestrator with that report when you resume')
            return
        self.status['round'] += 1
        round_ = self.status['round']
        conversation(self.dir, f'Orchestrator → Coder · round {round_}', text)
        self.queue['coder'].append({'kind': 'instruction', 'round': round_, 'text': text})
        self.status['ball'] = 'coder'
        self.loop_check('instruction', text)
        if self.status['mode'] == 'paused':
            self.say("Holding the orchestrator's instruction until you resume.")

    # runaway checks: a note to the orchestrator first, a pause only if it happens again after the note
    def loop_check(self, kind, text):
        repeats, last, nudged = self.status['repeats'], self.status['last'], self.status['nudged']
        repeats[kind] = repeats.get(kind, 0) + 1 if similar(last.get(kind, ''), text) else 0
        last[kind] = text[:4000]
        both = repeats.get('instruction', 0) >= LOOP_REPEATS and repeats.get('report', 0) >= LOOP_REPEATS
        if not (both or max(repeats.values()) >= 2 * LOOP_REPEATS):
            if not any(repeats.values()):
                nudged.pop('loop', None)  # A fresh message: the earlier note did its job.
            return
        if self.status['mode'] != 'running':
            return
        if nudged.get('loop'):
            self.wait('loop', 'The agents still look stuck in a loop after a note. Resume to carry on.')
            return
        nudged['loop'], self.status['repeats'] = True, {}
        self.footnote(LOOP_NOTE)
        self.say('The last few messages look almost the same; the orchestrator gets a note with the next report.', 'problem')

    def progress_check(self):
        state, nudged = folder_state(self.config['folder']), self.status['nudged']
        # Tool calls by either agent (or their helpers) since the last report count as work too: research
        # changes no files.
        since, self.status['report_at'] = self.status.get('report_at', 0), time.time()
        worked = any(self.beat(role) > since for role in self.members)
        if state != self.status['fingerprint'] or worked:
            self.status.update(fingerprint=state, quiet=0)
            nudged.pop('quiet', None)
            return
        self.status['quiet'] += 1
        if self.status['quiet'] < QUIET_ROUNDS or self.status['mode'] != 'running':
            return
        if nudged.get('quiet'):
            self.wait('no progress', f'Another {QUIET_ROUNDS} reports changed no files after a note. Resume to carry on.')
            return
        nudged['quiet'], self.status['quiet'] = True, 0
        self.footnote(QUIET_NOTE.format(count=QUIET_ROUNDS))
        self.say(f'{QUIET_ROUNDS} reports in a row changed no files; the orchestrator gets a note with the next report.', 'problem')

    # delivery
    def compose(self, role, item):
        kind, round_ = item['kind'], item.get('round', 0)
        if item.get('composed'):
            return item['composed']
        if kind == 'setup':
            return item['text']
        head = {'instruction': header('orchestrator', 'coder', item.get('extra', '')), 'report': header('coder', 'orchestrator'),
                'update': header('coder', 'orchestrator', 'update'),
                'note': header('relay', 'orchestrator'), 'nudge': header('relay', role),
                'answer': header('relay', 'orchestrator', "the human's answer")}[kind]
        body = ANSWER.format(text=item['text']) if kind == 'answer' else item['text']
        # A reminder for an agent whose earlier messages were compacted away rides along with its next one.
        reminders = self.status['reminders'].get(role)
        # What the relay adds goes under its own header, so the agent never takes it for the other agent's words
        # (seen live: an orchestrator ignored a relay note that seemed to come from inside the coder's report).
        added = []
        if kind in ('report', 'note') and self.status['held_notes']:
            added.append(HELD + '\n\n---\n\n'.join(self.status['held_notes']))
        if kind in ('report', 'note') and self.status['footnotes']:
            added.append('\n'.join(self.status['footnotes']))
        if reminders:
            added.append(reminders)
        if added:
            body += '\n\n' + ('' if kind in ('note', 'nudge', 'answer') else header('relay', role) + '\n\n') + '\n\n'.join(added)
        if len(body) > LONG:
            messages = self.dir / 'messages'
            messages.mkdir(exist_ok=True)
            path = messages / f'{time.strftime("%H%M%S")}-{kind}-round-{round_}.md'
            path.write_text(body)
            body = (f'This message is {len(body):,} characters, so it was saved to a file. '
                    f'Read the whole file before acting:\n{path}\n\nIt begins:\n\n' + body[:1500] + '\n…')
        return head + '\n\n' + body
