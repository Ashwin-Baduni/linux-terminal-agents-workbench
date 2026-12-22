"""A fixed run of one relay, step by step, for the saved samples of revisions 1 to 4 (test_revisions.py): each step's
outcomes, every text typed and the digest of the whole saved state after it as canonical JSON (the last state whole). The
samples in saved/golden-*.json were recorded with v4.2.2's code, from before revision 5 existed; the same run under the
same revision must give the same bytes, so a change that leaks into an older relay shows as a difference (decisions:
rules-revision-4, rules-revision-5).

The run touches what revisions 4 and 5 change: ordinary and blocking questions, a note that names a question, an answer
by number, a pause across fifteen minutes, a reply and a wait on the same request, a held draft and its resend, the
simple conflict corrected by a plain short reply, the wait alarm on the human's task, the PC shutdown, a save and revive
in the middle, and the end."""
import hashlib
import json

import protocol_harness as h
from wb_relay.protocol import Relay, state_io


def canonical(state):
    return json.dumps(state_io.dump(state), sort_keys=True, ensure_ascii=False)


def effects(outcomes):
    return [[o.what, o.role, o.detail, o.item, o.tone] for o in outcomes or ()]


class Recorder:
    def __init__(self, shape, rules):
        self.team = h.Team(shape, rules=rules)
        self.top = self.team.topo.top
        self.worker = self.team.topo.children(self.top)[0]
        self.steps = []

    def step(self, name, outcomes=(), typed=None):
        state = canonical(self.team.state)   # kept whole only at the end; each step by its digest
        self.steps.append({'step': name, 'now': self.team.now, 'effects': effects(outcomes), 'typed': typed,
                           'state': hashlib.sha256(state.encode()).hexdigest()})

    def got(self, role):
        text = self.team.got(role)
        self.step(f'got {role}', typed=text)
        return text

    def say(self, role, text, origin=None):
        self.step(f'say {role}', self.team.say(role, text, origin=origin))

    def later(self, minutes, busy=None):
        self.step(f'later {minutes}', self.team.later(minutes, busy))

    def revive(self):
        """Saved and opened again, as a runtime does after a restart: the live turns stay as they were."""
        team = self.team
        data = json.loads(json.dumps(state_io.dump(team.state)))
        team.relay = Relay.restore(data, team.relay.folder)
        team.state = team.relay.state
        self.step('revived')


def run(shape, rules):
    r = Recorder(shape, rules)
    team, top, worker = r.team, r.top, r.worker
    r.got(top)
    r.say(top, f'PAIR-REQUEST {worker}\nRun the export. MARK-R')
    r.got(worker)
    r.say(worker, 'PAIR-ASK\nShould archived rows count as well?\n---\nPAIR-WAIT #2 20m\nThe export runs.')
    r.later(20)
    r.got(worker)
    r.say(worker, 'PAIR-REPLY #2\nDone: 40 rows.\n---\nPAIR-WAIT #2 20m\nStill checking.')   # held: reply and wait
    r.got(worker)
    r.say(worker, 'PAIR-DRAFT D1\n---\nPAIR-REPLY #2\nDone: 40 rows.')
    r.got(top)
    r.say(top, 'PAIR-NOTE Q1\nI chose to include them.\n---\nPAIR-WAIT #1 30m\nThe review runs.')
    r.step('human typed', team.relay.human_typed(worker, 'Yes, include them.', team.now))
    r.say(worker, 'PAIR-NOTE Q1\nSettled: they are included.', origin='you')
    r.say(top, 'PAIR-NOTE: Q1 is the first quarter\n---\nPAIR-ASK\nIs the deadline Friday?\n---\nPAIR-WAIT #1 240m')
    r.revive()
    r.later(16, busy={})
    r.step('pause', team.relay.pause('lunch', team.now, {}))
    r.later(20, busy={})
    r.step('resume', team.relay.resume(team.now))
    r.later(16, busy={})
    r.step('answer', team.relay.answer('Yes, Friday.', team.now, question=2))
    r.got(top)
    r.say(top, 'PAIR-NOTE\nStep one done.\n---\nPAIR-WAIT #1 60m')
    r.later(61, busy={})
    r.got(top)
    r.say(top, 'PAIR-NOTE\nStep two done.\n---\nPAIR-WAIT #1 60m')
    r.later(61, busy={})
    r.got(top)
    r.say(top, 'PAIR-NOTE\nStep three done.\n---\nPAIR-WAIT #1 60m')
    r.step('shutdown on', team.relay.shutdown_switch(True, team.now, team.now))
    r.later(61, busy={})
    r.got(top)
    r.say(top, 'PAIR-STUCK\nThe access key is missing.')
    r.later(31, busy={})
    r.got(top)
    r.say(top, 'PAIR-NOTE\nGoing on without the key.')
    r.step('answer late', team.relay.answer('Use the spare key.', team.now, question=3))
    r.got(top)
    r.say(top, f'PAIR-REQUEST {worker}\nOne more count. MARK-S')
    count = team.item('MARK-S').number
    r.got(worker)
    r.say(worker, f'PAIR-REPLY #{count}\nYes.\n---\nPAIR-WAIT #{count} 5m')   # held: the simple conflict
    r.got(worker)
    r.say(worker, f'PAIR-REPLY #{count}\nYes.')   # its plain correction, shorter than the near-match test reads
    r.got(top)
    r.say(top, 'PAIR-DONE\nAll of it is checked.')
    r.got(top)
    r.say(top, 'PAIR-DONE')
    r.step('end', [])
    return {'shape': shape, 'rules': rules, 'steps': r.steps, 'final': json.loads(canonical(team.state))}
