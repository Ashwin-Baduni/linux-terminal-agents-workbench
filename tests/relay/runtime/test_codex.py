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


class CodexMember(unittest.TestCase):
    def setUp(self):
        self.pair = h.load()

    def team(self, shape):
        worker = WORKER[shape]
        team = h.Team(self, shape, agents={worker: 'codex'}, pair=self.pair)
        api = self.api = Api(team.clock)
        self.queued = []
        team.pair.codex_server = lambda: api
        team.pair.WORKSPACE = type('Workspace', (), {'open_session_files': staticmethod(lambda pid: set())})
        self.addCleanup(setattr, team.pair, 'WORKSPACE', None)
        team.pair.binary = lambda name: '/fake/' + name

        def run(args, **kwargs):
            if args[1:2] == ['queue']:
                self.queued.append(args[args.index('--message') + 1])
            return type('Done', (), {'returncode': 0, 'stdout': 'Queued', 'stderr': ''})()
        team.pair.run = run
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


class OlderRelay(unittest.TestCase):
    def test_an_older_relays_events_gain_the_turn_id_and_nothing_else(self):
        import shutil
        import tempfile
        from pathlib import Path
        pair = h.load('agent_pair_v4_codex_legacy')
        directory = Path(tempfile.mkdtemp(prefix='v4-codex-legacy-'))
        self.addCleanup(shutil.rmtree, directory, ignore_errors=True)
        api = Api(type('Clock', (), {'time': staticmethod(lambda: 10 ** 10)})())
        api.turn('setup', '[relay → coder · setup · T:coder] hi')
        relay = type('Relay', (), {'dir': directory, 'setup_sent': {'coder': True}, 'say': lambda *a, **k: None,
                                   'config': {'roles': {'coder': {'token': 'T:coder'}}}, 'status': {}})()
        pair.codex_server = lambda: api
        pair.WORKSPACE = type('Workspace', (), {'open_session_files': staticmethod(lambda pid: set())})
        self.addCleanup(setattr, pair, 'WORKSPACE', None)
        watch = pair.CodexWatch(relay, 'coder')
        watch.poll()
        found = [json.loads(p.read_text()) for p in sorted((directory / 'events').glob('*.json'))]
        self.assertEqual([(e['hook_event_name'], e.get('turn_id'), 'session_id' in e) for e in found],
                         [('UserPromptSubmit', 'setup', False)])


if __name__ == '__main__':
    unittest.main(verbosity=2)
