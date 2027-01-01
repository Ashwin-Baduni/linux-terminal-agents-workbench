#!/usr/bin/env python3
"""A joined Codex member of a version 4 relay, read through the relay's watcher (the live trials cannot cover it: they
run Claude only).

The watcher keeps Codex's own turn id on every event, start and end alike, and a version 4 relay also gets the
conversation it binds turns to. A delivery goes through Codex's queue; the turn whose message carries it is its
receipt; a turn end for another turn settles nothing; a compaction inside the turn brings a reminder; an urgent
message goes into that exact turn through Codex's steer. An older relay's events gain the turn id and nothing else.

Run: python3 tests/relay/runtime/test_codex.py (a staged home is made for it), in seconds."""
import json
import unittest

import runtime_harness as h

h.stage_or_rerun()
from wb_relay import selection  # noqa: E402

THREAD = 'thread-0003'   # a made-up conversation id on the stand-in server
SHAPES = ('pair', 'four')
WORKER = {'pair': 'coder', 'four': 'researcher'}
NOTICE = '<task-notification>A background job finished.</task-notification>'


def user(text):
    return {'type': 'userMessage', 'content': [{'type': 'text', 'text': text}]}


def agent(text):
    return {'type': 'agentMessage', 'text': text, 'phase': 'final_answer'}


class Api:
    """Codex's shared app server as the watcher reads it: one conversation, its turns, and the steer request."""

    def __init__(self, clock):
        self.clock, self.turns, self.counter, self.steered = clock, [], 0, []

    def request(self, method, params):
        if method == 'thread/list':
            return {'data': [{'id': THREAD, 'updatedAt': self.clock.time()}]}
        return {'data': sorted(self.turns, key=lambda t: -t['startedAt'])[:params['limit']]}

    def send(self, message):
        self.steered.append(message)

    def receive(self):
        return {'id': self.counter, 'result': {}}

    def close(self):
        pass

    def turn(self, name, text):
        found = {'id': name, 'startedAt': len(self.turns) + 1, 'status': 'inProgress', 'items': [user(text)]}
        self.turns.append(found)
        return found


def stand_ins(test, team):
    """Codex's shared app server and its queue for this team: (the server, the messages queued so far)."""
    api, queued = Api(team.clock), []
    team.pair.codex_server = lambda: api
    team.pair.WORKSPACE = type('Workspace', (), {'open_session_files': staticmethod(lambda pid: set())})
    test.addCleanup(setattr, team.pair, 'WORKSPACE', None)
    team.pair.binary = lambda name: '/fake/' + name

    def run(args, **kwargs):
        if args[1:2] == ['queue']:
            queued.append(args[args.index('--message') + 1])
        return type('Done', (), {'returncode': 0, 'stdout': 'Queued', 'stderr': ''})()
    team.pair.run = run
    return api, queued


class CodexMember(unittest.TestCase):
    def setUp(self):
        self.pair = h.load()

    def team(self, shape):
        worker = WORKER[shape]
        team = h.Team(self, shape, agents={worker: 'codex'}, pair=self.pair)
        self.api, self.queued = stand_ins(self, team)
        return team, worker

    def joined(self, shape):
        """Every member ready: the Claudes by their hooks, the Codex through its conversation on the shared server."""
        team, worker = self.team(shape)
        team.step()
        for role in team.roles:
            if role != worker:
                team.take(role)
                team.reply(role, 'READY')
        setup = self.api.turn('t1', team.last(worker))
        team.later(2, steps=2)
        setup.update(status='completed', items=setup['items'] + [agent('READY')])
        team.later(2, steps=2)
        self.assertTrue(team.status()[worker + '_ready'])
        team.step()
        team.take('orchestrator')
        return team, worker

    def events(self, team):
        return [json.loads(p.read_text()) for p in sorted((team.directory / 'events' / 'done').glob('*.json'))]

    def test_a_request_through_the_queue_is_received_and_settled_by_its_own_turn(self):
        for shape in SHAPES:
            with self.subTest(shape):
                team, worker = self.joined(shape)
                team.reply('orchestrator', f'PAIR-REQUEST {worker}\nCount the rows. MARK-REQ')
                team.step()
                self.assertTrue(self.queued and 'MARK-REQ' in self.queued[-1])
                self.assertEqual(team.attempts(worker)[-1]['via'], 'queue')
                running = self.api.turn('t2', self.queued[-1])
                team.later(2, steps=2)
                attempt = team.attempts(worker)[-1]
                self.assertEqual((attempt['state'], attempt['session'], attempt['turn']), ('started', THREAD, 't2'))
                started = [e for e in self.events(team) if e.get('turn_id') == 't2']
                self.assertEqual([(e['hook_event_name'], e['session_id']) for e in started], [('UserPromptSubmit', THREAD)])
                # A turn end for another turn of the same conversation settles nothing.
                team.hook(worker, 'Stop', session_id=THREAD, turn_id='t9', last_assistant_message='Done. MARK-OTHER')
                team.step()
                self.assertEqual(team.item('MARK-REQ').state, 'open')
                # A compaction inside the turn: the next message to it carries a reminder.
                running['items'] = running['items'] + [{'type': 'contextCompaction', 'id': 'c1'}]
                team.later(2, steps=2)
                self.assertIn(worker, team.state.remind)
                number = team.item('MARK-REQ').number
                running.update(status='completed', items=running['items'] + [agent(f'PAIR-REPLY #{number}\nForty. MARK-ANS')])
                team.later(2, steps=2)
                self.assertEqual(team.item('MARK-REQ').state, 'answered')
                self.assertTrue(any('MARK-ANS' in t for t in team.typed('orchestrator')))
                self.assertFalse(any('MARK-OTHER' in t for t in team.typed('orchestrator')))
                ends = [e for e in self.events(team) if e['hook_event_name'] == 'Stop' and e.get('session_id') == THREAD]
                self.assertEqual([e['turn_id'] for e in ends], ['t1', 't9', 't2'])
                team.take('orchestrator')
                team.reply('orchestrator', f'PAIR-REQUEST {worker}\nAnd the columns. MARK-TWO')
                team.step()
                self.assertIn('Relay reminder', self.queued[-1])

    def test_a_paused_relay_queues_only_the_checkpoint_to_codex_and_resume_queues_the_waiting_request_once(self):
        """decision: a-paused-relay-types-its-checkpoint. The queue is a transport too: while paused only the
        checkpoint it asked for goes into it; the request waiting behind the running turn goes on Resume, once."""
        for shape in SHAPES:
            with self.subTest(shape):
                team, worker = self.joined(shape)
                team.reply('orchestrator', f'PAIR-REQUEST {worker}\nCount the rows. MARK-A')
                team.step()
                running = self.api.turn('t2', self.queued[-1])
                team.later(2, steps=2)
                team.take('orchestrator')
                team.reply('orchestrator', f'PAIR-REQUEST {worker}\nAnd the columns. MARK-B')
                team.step()
                before = len(self.queued)
                team.relay.event_id = 'control:pause.json'
                team.relay.apply_control('pause', {})
                team.step()
                number = team.item('MARK-A').number
                running.update(status='completed', items=running['items'] + [agent(f'PAIR-REPLY #{number}\nForty.')])
                team.later(3600, steps=6)
                paused = self.queued[before:]
                self.assertEqual(len(paused), 1, paused)                  # the checkpoint, and nothing else
                self.assertNotIn('MARK-B', paused[0])
                self.assertNotIn('more wait for you', paused[0])
                checkpoint = self.api.turn('t3', paused[0])
                team.later(2, steps=2)
                checkpoint.update(status='completed', items=checkpoint['items'] + [agent('Stopped at a clean point.')])
                team.later(2, steps=2)
                self.assertEqual(self.queued[before + 1:], [])
                team.relay.event_id = 'control:resume.json'
                team.relay.apply_control('resume', {})
                team.later(2, steps=3)
                self.assertEqual(sum('MARK-B' in q for q in self.queued[before:]), 1, self.queued[before:])

    def test_an_interrupted_turn_settles_nothing_and_the_ladder_follows(self):
        for shape in SHAPES:
            with self.subTest(shape):
                team, worker = self.joined(shape)
                team.reply('orchestrator', f'PAIR-REQUEST {worker}\nCount the rows. MARK-REQ')
                team.step()
                running = self.api.turn('t2', self.queued[-1])
                team.later(2, steps=2)
                running['status'] = 'interrupted'
                team.later(2, steps=2)
                self.assertEqual(team.attempts(worker)[-1]['state'], 'interrupted')
                self.assertEqual(team.item('MARK-REQ').state, 'open')
                self.assertNotIn(worker, team.route.rec['turns'])

    def test_an_urgent_message_goes_into_the_running_turn_through_steer(self):
        for shape in SHAPES:
            with self.subTest(shape):
                team, worker = self.joined(shape)
                team.reply('orchestrator', f'PAIR-REQUEST {worker}\nImport the rows. MARK-REQ')
                team.step()
                self.api.turn('t2', self.queued[-1])
                team.later(2, steps=2)
                team.take('orchestrator', text=NOTICE)
                team.reply('orchestrator', f'PAIR-NOW {worker}\nStop the import. MARK-NOW')
                team.step()
                steer = [m for m in self.api.steered if m.get('method') == 'turn/steer']
                self.assertEqual(len(steer), 1)
                self.assertEqual(steer[0]['params']['expectedTurnId'], 't2')
                self.assertIn('MARK-NOW', steer[0]['params']['input'][0]['text'])
                urgent = [a for a in team.attempts(worker) if a['kind'] == 'urgent']
                self.assertEqual(urgent[-1]['state'], 'answered')
                self.assertFalse(any('MARK-NOW' in t for t in self.queued + team.typed(worker)))


class LateFirstInput(unittest.TestCase):
    """Codex's shared server can list a turn before its message. After 15 seconds the relay hears of an empty turn, and
    the message then comes as an input added to it. Exactly the delivery the relay waits on, as that turn's first input,
    it started the turn; in any doubt it is the human's (decision: rules-revision-11)."""

    # Every shape: its lead and the members a request or a plan can reach from it.
    MEMBERS = (('pair', 'orchestrator'), ('pair', 'coder'), ('three', 'orchestrator'), ('three', 'researcher'),
               ('three', 'coder'), ('four', 'orchestrator'), ('four', 'researcher'), ('four', 'auditor'))

    def setUp(self):
        self.pair = h.load()

    def waiting(self, shape, codex, **kwargs):
        """Every member ready and a delivery to the Codex member in Codex's queue, in no turn yet."""
        team = h.Team(self, shape, agents={codex: 'codex'}, pair=self.pair,
                      **{'rules': selection.V4_RULES, **kwargs})
        self.api, self.queued = stand_ins(self, team)
        team.step()
        for role in team.roles:
            if role != codex:
                team.take(role)
                team.reply(role, 'READY')
        setup = self.api.turn('t1', team.last(codex))
        team.later(2, steps=2)
        setup.update(status='completed', items=setup['items'] + [agent('READY')])
        team.later(2, steps=2)
        team.step()
        if codex != 'orchestrator':
            team.take('orchestrator')
            word = 'PAIR-HANDOFF' if codex == team.route.v4.topo.plan_holder else f'PAIR-REQUEST {codex}'
            team.reply('orchestrator', f'{word}\nCount the rows.')
            team.step()
        number = next(i.number for i in team.state.items.values() if i.holder == codex and i.state == 'open')
        return team, number, self.queued[-1]

    def empty_turn(self, team):
        """A turn that still lists no message when the relay hears of it."""
        turn = {'id': 'late', 'startedAt': len(self.api.turns) + 1, 'status': 'inProgress', 'items': []}
        self.api.turns.append(turn)
        team.later(2, steps=2)
        team.later(16, steps=2)
        return turn

    def arrive(self, team, turn, *items):
        turn['items'] = turn['items'] + list(items)
        team.later(2, steps=2)

    def finish(self, team, turn, reply):
        turn.update(status='completed', items=turn['items'] + [agent(reply)])
        team.later(2, steps=2)

    def origin(self, team, codex):
        return team.route.rec['turns'][codex]['origin']

    def state(self, team, codex):
        return team.attempts(codex)[-1]['state']

    def test_the_late_message_started_the_turn_and_its_wait_is_taken(self):
        compaction = {'type': 'contextCompaction', 'id': 'c1'}
        for shape, codex in self.MEMBERS:
            for when in ('none', 'before', 'with it', 'after'):
                with self.subTest(shape, codex=codex, compaction=when):
                    team, number, text = self.waiting(shape, codex)
                    turn = self.empty_turn(team)
                    if when == 'before':
                        self.arrive(team, turn, compaction)
                    self.arrive(team, turn, *[compaction] * (when == 'with it'), user(text))
                    if when == 'after':
                        self.arrive(team, turn, compaction)
                    self.assertEqual((self.state(team, codex), self.origin(team, codex)), ('started', 'relay'))
                    added = [e for e in self.events(team) if e['hook_event_name'] == 'UserPromptAdded']
                    self.assertEqual([(e['input'], e['attachments']) for e in added], [(0, 0)])
                    self.finish(team, turn, f'PAIR-WAIT #{number} 30m')
                    self.assertEqual(self.state(team, codex), 'answered')
                    self.assertIn((codex, number), team.state.timers)

    events = CodexMember.events

    def test_a_second_input_is_the_humans_and_interrupts_the_turn_the_first_started(self):
        for shape, codex in self.MEMBERS:
            with self.subTest(shape, codex=codex):
                team, _, text = self.waiting(shape, codex)
                turn = self.empty_turn(team)
                self.arrive(team, turn, user(text))
                self.assertEqual(self.state(team, codex), 'started')
                self.arrive(team, turn, user('And check the dates.'))
                self.assertEqual((self.state(team, codex), self.origin(team, codex)), ('interrupted', 'you'))

    def test_after_a_restart_of_the_watcher_the_late_message_is_still_received(self):
        for shape, codex in self.MEMBERS:
            with self.subTest(shape, codex=codex):
                team, number, text = self.waiting(shape, codex)
                turn = self.empty_turn(team)
                team.close()
                team.open()
                turn['items'] = [user(text)]
                team.later(2, steps=3)
                self.assertEqual((self.state(team, codex), self.origin(team, codex)), ('started', 'relay'))
                self.finish(team, turn, f'PAIR-WAIT #{number} 30m')
                self.assertIn((codex, number), team.state.timers)

    def test_after_a_restart_other_words_are_the_humans(self):
        for shape, codex in self.MEMBERS:
            with self.subTest(shape, codex=codex):
                team, _, _ = self.waiting(shape, codex)
                turn = self.empty_turn(team)
                team.close()
                team.open()
                turn['items'] = [user('Stop and look at the dates.')]
                team.later(2, steps=3)
                self.assertEqual((self.state(team, codex), self.origin(team, codex)), ('uncertain', 'you'))

    def test_in_any_doubt_the_input_is_the_humans(self):
        """Each of these also holds on the code before: a guard, not a proof of the change."""
        image = {'type': 'image', 'url': 'file:///picture.png'}
        for shape, codex in self.MEMBERS:
            for doubt in ('an image beside the text', 'one space more', 'not the first input', 'no attachment count'):
                with self.subTest(shape, codex=codex, doubt=doubt):
                    team, _, text = self.waiting(shape, codex)
                    turn = self.empty_turn(team)
                    if doubt == 'an image beside the text':
                        self.arrive(team, turn, {'type': 'userMessage', 'content': [{'type': 'text', 'text': text}, image]})
                    elif doubt == 'one space more':
                        self.arrive(team, turn, user(text + ' '))
                    else:
                        fields = {'input': 1, 'attachments': 0} if doubt == 'not the first input' else {'input': 0}
                        team.hook(codex, 'UserPromptAdded', session_id=THREAD, turn_id='late', prompt=text, **fields)
                        team.step()
                    self.assertEqual((self.state(team, codex), self.origin(team, codex)), ('uncertain', 'you'))

    def test_an_input_of_another_turn_changes_nothing_and_none_at_all_is_no_receipt(self):
        """A guard: both hold on the code before."""
        for shape, codex in self.MEMBERS:
            with self.subTest(shape, codex=codex):
                team, _, text = self.waiting(shape, codex)
                turn = self.empty_turn(team)
                team.hook(codex, 'UserPromptAdded', session_id=THREAD, turn_id='other', prompt=text, input=0, attachments=0)
                team.step()
                self.assertEqual((self.state(team, codex), self.origin(team, codex)), ('typed', 'unknown'))
                self.finish(team, turn, 'Looked around.')
                self.assertEqual(self.state(team, codex), 'uncertain')

    def test_a_relay_of_revision_10_reads_it_as_before(self):
        for shape, codex in self.MEMBERS:
            with self.subTest(shape, codex=codex):
                team, _, text = self.waiting(shape, codex, rules=10)
                turn = self.empty_turn(team)
                self.arrive(team, turn, user(text))
                self.assertEqual((self.state(team, codex), self.origin(team, codex)), ('uncertain', 'you'))


if __name__ == '__main__':
    unittest.main(verbosity=2)
