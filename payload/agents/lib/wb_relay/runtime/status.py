"""What a version 4 relay shows (Status, part of Route4): the status.json the menu, the hooks, the Workspace and
`agent-pair status` read, and the views they ask a policy for without a running relay. The keys are the ones the menu
reads today (the status contract): shape, protocol, order, question, questions, notes, holds, open, paused, life,
end_reason, check_ins, phase, owes, mail_waiting and each member's <role>_ready. Questions have numbers (NUMBERED_QUESTIONS), in
both shapes."""
from __future__ import annotations

import functools
import os
from pathlib import Path
import time

from .. import release
from ..shared import limit_time
from ..shared.grammar import clock, question_preview
from ..shared.settings import LEAD
from ..protocol import grammar, ledger, mail, notes as protocol_notes, questions as asked_rules, topology
from .banner import CAPABILITY

PARTNER = {'orchestrator': 'coder', 'coder': 'orchestrator', 'researcher': 'orchestrator', 'auditor': 'orchestrator'}
PAUSE_LINE = ('(Relay: the human asks to pause the work. Finish only what is already running and start nothing new; '
              'the relay asks you for a short checkpoint if you have work running.)')


@functools.lru_cache(maxsize=1)
def writer(pid):
    """The process that writes the status, so that a box watching it can tell a dead relay from a slow one: the boot,
    its id and when it started. None where the system will not say."""
    try:
        boot = Path('/proc/sys/kernel/random/boot_id').read_text().strip()
        start = int(Path(f'/proc/{pid}/stat').read_text().rsplit(')', 1)[1].split()[19])
    except (OSError, ValueError, IndexError):
        return None
    return {'boot': boot, 'pid': pid, 'start': start}


class Status:
    def status_defaults(self):
        return {'shape': self.shape, 'protocol': 4, 'order': list(self.order),
                **{role + '_ready': False for role in self.order}}

    def written(self, status):
        """The runtime's status as the protocol's state shows it. A blocking question (PAIR-STUCK) makes the border say
        the relay waits for the human; the other members' work goes on."""
        st, view = self.v4.state, self.v4.status()
        shown = dict(status)
        asked = sorted((q for q in st.questions.values() if q.state == 'open'), key=lambda q: (not q.blocking, q.id))
        questions = [{'id': q.id, 'by': q.role, 'text': q.text, 'asked': q.asked, 'blocking': q.blocking} for q in asked]
        timers = {}
        for timer in st.timers.values():
            timers[timer.role] = min(timer.due, timers.get(timer.role, timer.due))
        shown.update(shape=self.shape, protocol=4, order=list(self.order), life=st.life, end_reason=st.end_reason,
                     holds=view['holds'], open=view['open'], questions=questions, question=(questions or [None])[0],
                     paused=st.pause, check_ins=timers, drafts=view['drafts'], retry=view['retry'],
                     waiting_for=self.waiting_for(), release=release.label(self.config),
                     resumable=bool(view['resumable'] or (self.rec.get('held') and st.life != 'stopped')),
                     phase={'setup': 'setup', 'stopped': 'done'}.get(st.life, 'running'),
                     owes=next((role for role in self.order if view['holds'].get(role)), None),
                     **{role + '_ready': role in st.ready for role in self.order})
        shown.update(relay_id=self.relay_id(), capabilities=[CAPABILITY],   # additive (decision: the-question-banner)
                     writer=writer(os.getpid()))
        shown['mail_waiting'] = self.mail_waiting()
        shown['out'] = dict(st.out)   # additive: members whose usage is used up, and until when
        shown['typing'] = self.typing_shown(status)
        if shown['mode'] == 'running' and any(q['blocking'] for q in questions):
            shown['mode'], shown['reason'] = 'waiting', 'needs you'
        shown['holds_pc'] = holds_pc(shown)
        if asked_rules.applies(st):   # additive, from the validated state; 'rules' keeps its older meaning for the hooks
            shown.update(v4_rules=st.rules, settle={role: ledger.settleable(st, role) for role in self.order},
                         record=ledger.RECORD_FILE)
        return shown

    def typing_shown(self, status):
        """Per member, why typing to it waits or is held (decision: the-relay-does-not-type-over-a-draft), shown
        whatever the mail count: briefs are not counted as mail. A wait with nothing left to type is dropped; a held
        paste stays until the person or its turn settles it. Each carries what a click about it is bound to."""
        shown = {}
        for role, entry in (status.get('typing') or {}).items():
            if role not in self.order or not isinstance(entry, dict):
                continue
            bound = self.typing_bound(role)
            if entry.get('state') == 'waiting' and not bound.startswith('mail:'):
                continue
            shown[role] = {**entry, 'bound': bound}
        return shown

    def mail_waiting(self):
        """Per member, the mail that waits for it and why (decision: mail-that-waits-is-shown): counts and a reason,
        never a message's text. A member with nothing waiting is left out."""
        st, now, shown = self.v4.state, time.time(), {}
        for role in self.order:
            count = mail.waiting(st, role, now)
            if not (count['queued'] or count['attempted']):
                continue
            turn = self.rec['turns'].get(role)
            if role in st.out:
                why = f'out of usage until {self.v4.when(st.out[role], now)}'
            elif count['paused'] and count['paused'] == count['queued'] and not count['attempted']:
                why = 'paused until Resume'
            elif turn:
                why = 'your turn in progress' if turn.get('origin') == 'you' else 'turn in progress'
            elif count['attempted'] or mail.in_flight(st, role) or self.side.get(role) == 'delivering':
                why = 'being typed'
            elif self.side.get(role) == 'starting':
                why = 'agent starting'
            elif self.side.get(role) == 'gone':
                why = 'agent not running'
            else:
                why = 'next to be typed'
            shown[role] = {**count, 'why': why}
        return shown

    def held_count(self):
        return sum(1 for message in self.v4.state.messages.values() if message.state == 'queued')

    # --- without a relay: the command line, the menu and the hooks ---------------------------------------------------
    @staticmethod
    def partner(role):
        return PARTNER.get(role, LEAD)

    @staticmethod
    def goes_to(role, status):
        return 'whoever its headers name'

    @staticmethod
    def phase_words(status):
        if status.get('life') in (None, 'setup'):
            return 'setting up (waiting for READY)'
        open_now = [item for item in status.get('open') or [] if item.get('kind') != 'task']
        return f"{len(open_now)} request{'s' if len(open_now) != 1 else ''} open"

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
            lines.append(('Waiting for you: the ' if question.get('blocking') else 'Open question from the ')
                         + str(question.get('by')) + f" (#{question.get('id')}): "
                         + question_preview(question.get('text') or ''))
        out = status.get('out') or {}
        pause = status.get('paused')
        if pause and pause.get('outage'):
            lines.append(f"Paused: {pause.get('reason')}. Resume when usage is back or was bought; the work is kept.")
        elif out:
            lines += [f'The {role} is out of usage until {limit_time.when(until, time.time())}; Try again if it is back sooner.'
                      for role, until in out.items()]
        if pause and not pause.get('outage'):
            missing = [role for role in pause.get('asked', []) if role not in pause.get('in', [])]
            lines.append(f"Paused by the human ({pause.get('reason')})" + (
                '; checkpoints still to come from the ' + ', '.join(missing) + '.' if missing
                else '; every checkpoint is in. Resume to carry on.'))
        for role, reason in (status.get('waiting_for') or {}).items():
            lines.append(f'Waiting for the {role}: {reason}.')
        broken = [role for role in status.get('retry') or [] if role not in out]
        if broken:
            lines.append('A turn stopped on an error waiting cannot cure: Try again for the ' + ', '.join(broken)
                         + ' once its cause is fixed.')
        if status.get('drafts'):
            count = status['drafts']
            lines.append(f"{count} held repl{'ies' if count != 1 else 'y'} wait to be resent or dropped.")
        if status.get('shutdown'):
            lines.append('The PC shuts down once every relay is done (a 15-minute warning first; on for every relay).')
        return lines

    @staticmethod
    def human_line(role, text, status):
        """The line added to what the human types to a member: private talk, or the pause it asks for."""
        if grammar.pause_reason(text) is not None and not status.get('paused'):
            return PAUSE_LINE
        rules = status['v4_rules'] if isinstance(status.get('v4_rules'), int) else 1
        line = protocol_notes.human_line(topology.get(status.get('shape') or 'pair'), role, rules,
                                         status.get('life') == 'paused')
        if rules < asked_rules.REVISION:
            return line
        # Revision 4 (decision: rules-revision-4): the truth while paused, else how this member settles its question.
        paused = status.get('life') == 'paused'
        ids = [n for n in ((status.get('settle') or {}).get(role) or []) if isinstance(n, int)]
        hint = ledger.human_hint(ids, paused)
        if paused and rules < 6:   # from revision 6 the line is written for a paused relay (notes.human_line)
            line = line.replace(' To pass something on, ' + line.split(' To pass something on, ')[-1], ')')
        return line[:-1] + ' ' + hint + ')' if hint else line


def holds_pc(status):
    """Whether this relay keeps the PC on when the shutdown is chosen, and why: the one field every release writes and
    every release reads (decision: relays-keep-their-release, its "shared" version 1). Running, or waiting for the
    person's answer (a version 4 relay goes on by itself once its question expires), holds it; a pause the person
    made, a setup or a delivery that failed, and an ended relay do not."""
    mode, reason = status.get('mode'), status.get('reason') or ''
    if mode == 'running':
        return {'on': True, 'why': 'running'}
    if mode == 'waiting' and reason == 'needs you':
        return {'on': True, 'why': 'waiting for your answer; it goes on by itself'}
    return {'on': False, 'why': f'{mode or "unknown"}' + (f' ({reason})' if reason else '')}

