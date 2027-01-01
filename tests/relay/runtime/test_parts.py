#!/usr/bin/env python3
"""The parts every relay uses whatever its rules: Codex's watcher (a joined Codex has no hooks of the relay's), the hook
process, the commands agents are started with, what reads as busy, and the relay pane's words and shutdown flag.

Run: python3 tests/relay/runtime/test_parts.py (a staged home is made for it), in seconds."""
import json
import os
from pathlib import Path
import shutil
import subprocess
import tempfile
import time
import tomllib
import unittest
from unittest import mock

import runtime_harness as h

STAGE = h.stage_or_rerun()
PAIR = STAGE / '.local/bin/agent-pair'
CONF = STAGE / '.config/tmux/workspace.conf'
load_pair_module = h.load


class CodexJoin(unittest.TestCase):
    """A joined Codex has no pair hooks, so its turns are read from Codex's shared server."""

    class Api:
        def __init__(self, turns):
            self.turns = turns

        def request(self, method, params):
            if method == 'thread/list':
                return {'data': [{'id': 'other', 'updatedAt': time.time()}, {'id': 'mine', 'updatedAt': time.time()}]}
            return {'data': sorted(self.turns.get(params['threadId'], []), key=lambda t: -t['startedAt'])[:params['limit']]}

        def close(self):
            pass

    def test_turns_become_events_and_older_turns_are_skipped(self):
        pair = load_pair_module()
        directory = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, directory, ignore_errors=True)

        def user(text):
            return {'type': 'userMessage', 'content': [{'type': 'text', 'text': text}]}

        def answer(text, phase='final_answer'):
            return {'type': 'agentMessage', 'text': text, 'phase': phase}

        turns = {'other': [{'id': 'x', 'startedAt': 1, 'status': 'completed', 'items': [user('unrelated')]}],
                 'mine': [{'id': f'old{n}', 'startedAt': n / 10, 'status': 'completed',
                           'items': [user(f'earlier chat {n}'), answer(f'old answer {n}')]} for n in range(1, 8)]
                         + [{'id': 'setup', 'startedAt': 2, 'status': 'inProgress', 'items': [user('[relay → coder · setup · T:coder] hi')]}]}
        relay = type('Relay', (), {'dir': directory, 'setup_sent': {'coder': True}, 'say': lambda *a, **k: None,
                                   'config': {'roles': {'coder': {'token': 'T:coder'}}}, 'status': {}})()
        watch = pair.CodexWatch(relay, 'coder')
        api = self.Api(turns)
        pair.codex_server = lambda: api
        watch.poll()

        def events():
            return [json.loads(p.read_text()) for p in sorted((directory / 'events').glob('*.json'))]

        self.assertEqual([e['hook_event_name'] for e in events()], ['UserPromptSubmit'])
        self.assertIn('T:coder', events()[0]['prompt'])
        turns['mine'][-1].update(status='completed', items=[user('[relay → coder · setup · T:coder] hi'),
                                                            answer('thinking', 'commentary'), answer('READY')])
        for _ in range(3):  # Later polls read further back than the first one did.
            watch.next = 0
            watch.poll()
        self.assertEqual(len(events()), 2)
        turns['mine'].append({'id': 'next', 'startedAt': 3, 'status': 'interrupted', 'items': [user('[orchestrator → coder] go')]})
        watch.next = 0
        watch.poll()
        names = [(e['hook_event_name'], e.get('last_assistant_message')) for e in events()]
        # Esc is an Interrupt, never an empty reply that would count as a report.
        self.assertEqual(names, [('UserPromptSubmit', None), ('Stop', 'READY'), ('UserPromptSubmit', None), ('Interrupt', None)])
        heartbeat = directory / 'heartbeat-coder'
        heartbeat.unlink(missing_ok=True)
        working = {'id': 'busy', 'startedAt': 4, 'status': 'inProgress', 'items': [user('[orchestrator → coder] next')]}
        turns['mine'].append(working)
        watch.next = 0
        watch.poll()
        self.assertTrue(heartbeat.exists())  # A turn that moves is a sign of life.
        heartbeat.unlink()
        watch.next = 0
        watch.poll()
        self.assertFalse(heartbeat.exists())  # Nothing new: no heartbeat.
        working['items'] = working['items'] + [{'type': 'contextCompaction', 'id': 'c1'}, answer('more', 'commentary')]
        watch.next = 0
        watch.poll()
        self.assertTrue(heartbeat.exists())
        working.update(status='failed', error={'message': "You've hit your usage limit.", 'codexErrorInfo': 'usageLimitExceeded',
                                               'additionalDetails': None})
        watch.next = 0
        watch.poll()
        watch.next = 0
        watch.poll()  # Each change is reported once.
        tail = [(e['hook_event_name'], e.get('source') or e.get('error')) for e in events()[4:]]
        self.assertEqual(tail, [('UserPromptSubmit', None), ('SessionStart', 'compact'), ('StopFailure', 'usageLimitExceeded')])
        self.assertEqual(events()[-1]['error_details'], "You've hit your usage limit.")
        self.assertEqual(watch.thread, 'mine')
        # Remembered, so a restarted relay keeps reading the same conversation from the same point.
        again = pair.CodexWatch(relay, 'coder')
        self.assertEqual((again.thread, again.start), ('mine', 2))

    def test_the_humans_message_is_read_before_its_turn_is_reported(self):
        # 2026-11-29 scans: the shared server lists a turn before its message, so three of the human's messages to a
        # joined Codex (one an overnight script of 8,768 characters) reached the relay empty; and what the human added to a
        # running turn was recorded nowhere.
        pair = load_pair_module()
        directory = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, directory, ignore_errors=True)

        def user(text):
            return {'type': 'userMessage', 'content': [{'type': 'text', 'text': text}]}

        turns = {'mine': [{'id': 'setup', 'startedAt': 2, 'status': 'completed',
                           'items': [user('[relay → orchestrator · setup · T:orch] hi'),
                                     {'type': 'agentMessage', 'text': 'READY', 'phase': 'final_answer'}]}]}
        said = []
        relay = type('Relay', (), {'dir': directory, 'setup_sent': {'orchestrator': True},
                                   'say': lambda self, text, *a, **k: said.append(text),
                                   'config': {'roles': {'orchestrator': {'token': 'T:orch'}}}, 'status': {}})()
        watch = pair.CodexWatch(relay, 'orchestrator')
        api = self.Api(turns)
        pair.codex_server = lambda: api

        def poll():
            watch.next = 0
            watch.poll()

        def prompts():
            return [json.loads(p.read_text()).get('prompt') for p in sorted((directory / 'events').glob('*.json'))
                    if json.loads(p.read_text())['hook_event_name'] == 'UserPromptSubmit']

        poll()
        typed = {'id': 'h', 'startedAt': 3, 'status': 'inProgress', 'items': []}
        turns['mine'].append(typed)
        poll()
        self.assertEqual(len(prompts()), 1)  # Only the setup's: the new turn has no message yet.
        typed['items'] = [user('Overnight: train all three models.')]
        poll()
        self.assertEqual(prompts()[-1], 'Overnight: train all three models.')
        typed['items'] = typed['items'] + [user("Also: don't copy to the second drive.")]
        poll()
        self.assertIn("don't copy to the second drive", (directory / 'conversation.md').read_text())
        self.assertIn("You added a message to the orchestrator's running turn.", said)
        # A turn whose message never comes is reported after 15 seconds anyway.
        turns['mine'].append({'id': 'bare', 'startedAt': 4, 'status': 'inProgress', 'items': []})
        poll()
        count = len(prompts())
        with mock.patch.object(pair.time, 'monotonic', return_value=time.monotonic() + 16):
            poll()
        self.assertEqual(len(prompts()), count + 1)
        # The start is marked empty, and the late message comes as the turn's first added input, with the number of its
        # parts that are not text, so the relay can tell its own late message from another (decision: rules-revision-11).
        def events():
            return [json.loads(p.read_text()) for p in sorted((directory / 'events').glob('*.json'))]

        start = [e for e in events() if e.get('turn_id') == 'bare'][-1]
        self.assertEqual((start['prompt'], start.get('empty'), start.get('attachments')), ('', True, None))
        turns['mine'][-1]['items'] = [user('Here it is.')]
        poll()
        late = [e for e in events() if e.get('turn_id') == 'bare'][-1]
        self.assertEqual((late['hook_event_name'], late['prompt'], late['input'], late['attachments']),
                         ('UserPromptAdded', 'Here it is.', 0, 0))
        self.assertEqual([e.get('empty') for e in events() if e.get('turn_id') == 'h'
                          and e['hook_event_name'] == 'UserPromptSubmit'], [None])   # a start with its message


class CodexOnItsOwn(unittest.TestCase):
    """A reopened workspace starts Codex with -c options, so it runs on its own and writes its session file
    itself. Codex's shared server showed its running turn as interrupted, and the relay took
    READY for an Esc. After a restart no shared server was running at all, so the relay could read
    nothing. The relay now reads such a Codex's own file and needs no server."""

    THREAD = '00000000-0000-7000-8000-000000000001'

    def test_replies_are_read_from_its_own_file_without_the_shared_server(self):
        pair = load_pair_module()
        directory = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, directory, ignore_errors=True)
        session = directory / f'rollout-2026-11-19T23-45-56-{self.THREAD}.jsonl'
        helper = directory / 'rollout-2026-11-21T10-40-00-00000000-0000-7000-8000-000000000002.jsonl'
        session.write_text(json.dumps({'type': 'session_meta', 'payload': {'id': self.THREAD}}) + '\n')
        helper.write_text('')
        screen = {'text': 'working'}

        def tmux(*args, **kwargs):
            out = '4242' if args[0] == 'display-message' else screen['text']
            return subprocess.CompletedProcess(args, 0, out, '')

        def mark(kind, turn, file=session, **fields):
            with file.open('a') as handle:
                handle.write(json.dumps({'type': 'event_msg', 'payload': {'type': kind, 'turn_id': turn, **fields}}) + '\n')

        def said_to_it(turn, text, started):
            mark('task_started', turn, started_at=started)
            mark('item_completed', turn, item={'type': 'UserMessage', 'content': [{'type': 'text', 'text': text}]})

        held = {'pid': '4242'}
        pair.WORKSPACE = type('Workspace', (), {'open_session_files': staticmethod(
            lambda pid: {session, helper} if pid == held['pid'] else set())})
        self.addCleanup(setattr, pair, 'WORKSPACE', None)
        mock.patch.object(pair, 'tmux', tmux).start()
        self.addCleanup(mock.patch.stopall)

        def refuse():
            raise ConnectionRefusedError(111, 'Connection refused')
        pair.codex_server = refuse  # No shared server at all, as after a restart.
        said = []
        relay = type('Relay', (), {'dir': directory, 'setup_sent': {'coder': True},
                                   'say': lambda self, text, *a, **k: said.append(text), 'panes': {'coder': '%0'},
                                   'config': {'roles': {'coder': {'token': 'T:coder'}}}, 'status': {}})()
        watch = pair.CodexWatch(relay, 'coder')

        def poll():
            watch.next = 0
            watch.poll()

        def events():
            return [(e['hook_event_name'], e.get('last_assistant_message') or e.get('error') or e.get('source'))
                    for e in (json.loads(p.read_text()) for p in sorted((directory / 'events').glob('*.json')))]
        said_to_it('own', 'the human, before the pair', 1)  # Its own conversation: never relayed.
        mark('task_complete', 'own', last_agent_message='done')
        mark('task_started', 'setup', started_at=2)  # Its message is not written yet.
        poll()
        self.assertEqual((events(), watch.thread), ([], None))
        mark('item_completed', 'setup', item={'type': 'UserMessage', 'content': [{'type': 'text', 'text': '[relay → coder · setup · T:coder] hi'}]})
        poll()
        self.assertEqual(events(), [('UserPromptSubmit', None)])
        self.assertEqual((watch.thread, watch.start), (self.THREAD, 2))
        self.assertEqual(relay.status['threads']['coder'], {'id': self.THREAD, 'start': 2})
        (directory / 'heartbeat-coder').unlink(missing_ok=True)
        mark('item_completed', 'setup', item={'type': 'AgentMessage', 'id': 'a1'})
        mark('task_started', 'sub', file=helper, started_at=3)  # An agent it started writes its own file.
        poll()
        self.assertTrue((directory / 'heartbeat-coder').exists())  # A new step is a sign of life.
        line = json.dumps({'type': 'event_msg', 'payload': {'type': 'task_complete', 'turn_id': 'setup', 'last_agent_message': 'READY'}})
        with session.open('a') as handle:
            handle.write(line[:40])  # Codex is still writing the line.
        poll()
        self.assertEqual(len(events()), 1)
        with session.open('a') as handle:
            handle.write(line[40:] + '\n')
        poll()
        poll()
        self.assertEqual(events(), [('UserPromptSubmit', None), ('Stop', 'READY')])
        # An Esc.
        said_to_it('esc', '[orchestrator → coder] go', 4)
        mark('turn_aborted', 'esc', reason='interrupted')
        poll()
        self.assertEqual(events()[2:], [('UserPromptSubmit', None), ('Interrupt', None)])
        # Compacted mid-turn, then ended with no reply and an error on screen: a failed turn.
        said_to_it('failed', '[orchestrator → coder] more', 5)
        mark('item_completed', 'failed', item={'type': 'ContextCompaction', 'id': 'c1'})
        poll()
        self.assertEqual(watch.active, 'failed')
        mark('task_complete', 'failed', last_agent_message=None)
        screen['text'] = 'something\n■ stream disconnected before completion: 503 Service Unavailable\n'
        poll()
        self.assertEqual(events()[4:], [('UserPromptSubmit', None), ('SessionStart', 'compact'), ('StopFailure', 'unknown')])
        self.assertIsNone(watch.active)
        self.assertEqual(said, [])  # Never a word about the shared server.
        # Codex quit: no file is open, so it is the shared server's turn, which cannot be reached.
        held['pid'] = None
        poll()
        watch.failing -= 31
        poll()
        self.assertEqual(len(said), 1)
        self.assertIn("Cannot reach Codex's shared server", said[0])
        print("PASS: a Codex on its own is relayed from its own file with no shared server: READY, an Esc, a "
              "compaction and a failure; its own earlier turns, a half-written line and a helper agent's file are left alone",
              flush=True)

    def test_an_unreachable_server_is_said_not_silent(self):
        pair = load_pair_module()
        directory = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, directory, ignore_errors=True)
        said = []
        relay = type('Relay', (), {'dir': directory, 'setup_sent': {'coder': True}, 'say': lambda self, text, *a, **k: said.append(text),
                                   'config': {'roles': {'coder': {'token': 'T:coder'}}}, 'status': {}})()
        watch = pair.CodexWatch(relay, 'coder')

        def refuse():
            raise ConnectionResetError(104, 'Connection reset by peer')
        pair.codex_server = refuse
        watch.poll()
        self.assertEqual(said, [])
        watch.failing -= 31
        for _ in range(2):
            watch.next = 0
            watch.poll()
        self.assertEqual(len(said), 1)
        self.assertIn("Cannot reach Codex's shared server", said[0])
        print("PASS: when Codex's shared server cannot be reached for 30 seconds, the strip says so once", flush=True)


class Screens(unittest.TestCase):
    """What on a screen or a pane says a turn is running."""

    def test_busy_screens(self):
        pair = load_pair_module()
        busy = ['✢ Scampering… (27m 59s · ↓ 77.0k tokens)\n❯\n  ⏵⏵ bypass permissions on · 1 shell · esc to…',
                '• Working (3s • esc to interrupt)\n› Ask Codex to do anything']
        idle = ['✻ Churned for 13s · done 8:40 PM\n❯\n  ⏵⏵ bypass permissions on · ← for agents',
                '• PONG\n  Worked for 3s • 6:16 PM\n› Ask Codex to do anything']
        self.assertTrue(all(pair.BUSY_SCREEN.search(screen) for screen in busy))
        self.assertFalse(any(pair.BUSY_SCREEN.search(screen) for screen in idle))

    def test_busy_judges_a_claude_by_its_conversation_not_its_helpers(self):
        pair = load_pair_module()
        now = time.time()
        claude = lambda **fields: dict({'pane_title': '✳ task', '@workspace_agent': 'claude'}, **fields)
        cases = [
            ('helpers working, conversation at its prompt',
             claude(**{'@workspace_status': 'Working', '@workspace_turn': 'idle', '@workspace_turn_at': str(now - 5)}), False),
            ('a session from before the fix: status only', claude(**{'@workspace_status': 'Working'}), False),
            ('a turn just started', claude(**{'@workspace_status': 'Working', '@workspace_turn': 'working',
                                               '@workspace_turn_at': str(now - 3)}), True),
            ('a turn reported long ago (Esc)', claude(**{'@workspace_status': 'Working', '@workspace_turn': 'working',
                                                          '@workspace_turn_at': str(now - 120)}), False),
            ('a dialog waiting for an answer', claude(**{'@workspace_status': 'Needs input'}), True),
            ('a permission prompt', claude(**{'@workspace_status': 'Permission required'}), True),
            ('a question box', claude(**{'@workspace_status': 'Clarification requested'}), True),
            ('starting up', claude(**{'@workspace_status': 'Starting'}), True),
            ('a broken timestamp', claude(**{'@workspace_turn': 'working', '@workspace_turn_at': 'x'}), False),
            ('known only by its command', {'pane_title': '✳ x', 'pane_current_command': 'claude',
                                           '@workspace_status': 'Working'}, False),
            ('Codex spinning its title', {'pane_title': '⠹ Refine', '@workspace_status': 'Finished'}, True),
            ('Codex working', {'pane_title': 'Refine', 'pane_current_command': 'codex', '@workspace_status': 'Working'}, True),
            ('Codex finished', {'pane_title': 'Refine', 'pane_current_command': 'codex', '@workspace_status': 'Finished'}, False),
        ]
        for name, info, expected in cases:
            self.assertEqual(pair.busy(info), expected, name)


class Commands(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.pair = load_pair_module()

    def test_specs(self):
        self.assertEqual(self.pair.parse_spec('codex:gpt-6-luna:high'),
                         {'agent': 'codex', 'model': 'gpt-6-luna', 'effort': 'high'})
        self.assertEqual(self.pair.parse_spec('claude:claude-fable-5-1')['effort'], '')
        with self.assertRaises(ValueError):
            self.pair.parse_spec('gemini:pro')

    def test_codex_command_is_valid_toml(self):
        spec = self.pair.parse_spec('codex:gpt-6-luna:high')
        args = self.pair.agent_command(spec, '/tmp/x "quoted"', 'Work in /tmp/x "quoted".', 'go')
        overrides = [args[i + 1] for i, arg in enumerate(args) if arg == '-c']
        parsed = {}
        for override in overrides:
            key, value = override.split('=', 1)
            parsed[key] = tomllib.loads('v = ' + value)['v']
        for event in ('UserPromptSubmit', 'Stop', 'Interrupt', 'SessionStart', 'SessionEnd', 'PostToolUse'):
            self.assertEqual(parsed['hooks.' + event][0]['hooks'][0]['command'], self.pair.HOOK)
        self.assertIn('/tmp/x "quoted"', parsed['developer_instructions'])
        self.assertEqual(parsed['model_reasoning_effort'], 'high')
        self.assertEqual(args[args.index('-m') + 1], 'gpt-6-luna')
        self.assertEqual(args[-1], 'go')
        self.assertIs(parsed['check_for_update_on_startup'], False)  # The relay's Enter must never meet an update prompt.

    def test_a_restart_resumes_the_same_conversation(self):
        codex = self.pair.agent_command(self.pair.parse_spec('codex:gpt-6-luna'), '/tmp/x', 'A brief.', resume='s-1')
        self.assertEqual((codex[1], codex[-1]), ('resume', 's-1'))
        claude = self.pair.agent_command({'agent': 'claude', 'model': '', 'effort': ''}, '/tmp/x', 'A brief.', resume='s-2')
        self.assertEqual(claude[-2:], ['--resume', 's-2'])
        self.assertNotIn('--model', claude)  # A joined agent's model is unknown: its default.
        self.assertIn('--settings', claude)

    def test_claude_command(self):
        spec = self.pair.parse_spec('claude:claude-opus-5-5:max')
        args = self.pair.agent_command(spec, '/p', 'A brief.')
        settings = json.loads(args[args.index('--settings') + 1])
        self.assertEqual(sorted(settings['hooks']), sorted(self.pair.CLAUDE_HOOKS))
        self.assertIn('StopFailure', settings['hooks'])
        self.assertEqual(args[args.index('--model') + 1], 'claude-opus-5-5')
        self.assertEqual(args[args.index('--effort') + 1], 'max')
        self.assertEqual(args[args.index('--append-system-prompt') + 1], 'A brief.')


class Hook(unittest.TestCase):
    def run_hook(self, env, payload):
        return subprocess.run([PAIR, 'hook'], input=payload, env=env, capture_output=True, text=True, timeout=10)

    def relay_folder(self):
        folder = tempfile.TemporaryDirectory()
        Path(folder.name, 'config.json').write_text(json.dumps({'shape': 'pair', 'protocol': 4}))
        return folder

    def test_silent_outside_a_relay(self):
        env = {k: v for k, v in os.environ.items() if not k.startswith('AGENT_PAIR')}
        result = self.run_hook(env, json.dumps({'hook_event_name': 'Stop', 'last_assistant_message': 'hi'}))
        self.assertEqual((result.returncode, result.stdout, result.stderr), (0, '', ''))

    def test_bad_input_never_blocks_the_agent(self):
        with self.relay_folder() as directory:
            env = {k: v for k, v in os.environ.items() if k not in ('TMUX', 'TMUX_PANE')}  # Not inside any pane.
            env.update(AGENT_PAIR_DIR=directory, AGENT_PAIR_ROLE='coder')
            result = self.run_hook(env, 'not json')
            self.assertEqual((result.returncode, result.stdout), (0, ''))
            result = self.run_hook(env, json.dumps({'hook_event_name': 'Stop', 'last_assistant_message': 'hi'}))
            self.assertEqual((result.returncode, result.stdout), (0, ''))
            events = list(Path(directory, 'events').glob('*.json'))
            self.assertEqual(len(events), 1)
            self.assertEqual(json.loads(events[0].read_text())['last_assistant_message'], 'hi')
            Path(directory, 'status.json').write_text(json.dumps({'mode': 'stopped', 'reason': 'done'}))
            self.run_hook(env, json.dumps({'hook_event_name': 'Stop', 'last_assistant_message': 'later'}))
            self.assertEqual(len(list(Path(directory, 'events').glob('*.json'))), 1)  # A finished relay hears nothing.

    def test_a_helpers_own_turn_and_error_are_not_the_agents(self):
        with self.relay_folder() as directory:
            env = {k: v for k, v in os.environ.items() if k not in ('TMUX', 'TMUX_PANE')}
            env.update(AGENT_PAIR_DIR=directory, AGENT_PAIR_ROLE='orchestrator')
            self.run_hook(env, json.dumps({'hook_event_name': 'StopFailure', 'error': 'rate_limit', 'agent_id': 'h1'}))
            self.assertEqual(list(Path(directory).glob('events/*.json')), [])
            self.run_hook(env, json.dumps({'hook_event_name': 'PostToolUse', 'agent_id': 'h1'}))
            self.assertTrue(Path(directory, 'heartbeat-orchestrator').exists())  # Its tool calls are still signs of life.
            self.run_hook(env, json.dumps({'hook_event_name': 'Stop', 'last_assistant_message': 'PAIR-WAIT',
                                           'background_tasks': [{'type': 'subagent', 'status': 'running'}],
                                           'session_crons': [{'prompt': 'check'}], 'prompt_id': 'p1'}))
            event = json.loads(next(Path(directory, 'events').glob('*.json')).read_text())
            self.assertEqual((event['background_tasks'][0]['type'], event['session_crons'][0]['prompt'], event['prompt_id']),
                             ('subagent', 'check', 'p1'))

    def test_tool_calls_only_touch_the_heartbeat(self):
        with self.relay_folder() as directory:
            env = {k: v for k, v in os.environ.items() if k not in ('TMUX', 'TMUX_PANE')}
            env.update(AGENT_PAIR_DIR=directory, AGENT_PAIR_ROLE='coder')
            for name in ('PostToolUse', 'PostToolUseFailure'):
                result = self.run_hook(env, json.dumps({'hook_event_name': name, 'tool_name': 'Bash'}))
                self.assertEqual((result.returncode, result.stdout), (0, ''))
            self.assertTrue(Path(directory, 'heartbeat-coder').exists())
            self.assertEqual(list(Path(directory).glob('events/*.json')), [])
            self.run_hook(env, json.dumps({'hook_event_name': 'StopFailure', 'error': 'rate_limit', 'error_details': 'x'}))
            event = json.loads(next(Path(directory, 'events').glob('*.json')).read_text())
            self.assertEqual((event['error'], event['error_details']), ('rate_limit', 'x'))


class RelayPane(unittest.TestCase):
    """The relay pane's state word, its colour, and the shutdown flag beside it."""

    def setUp(self):
        self.pair = h.load()

    def test_each_state_that_waits_on_you_has_its_red_word(self):
        ready = {'shape': 'pair', 'protocol': 4, 'phase': 'running', 'orchestrator_ready': True, 'coder_ready': True}
        cases = [({'mode': 'running', 'question': {'text': 'Which title?'}}, 'Clarification requested', 'red'),
                 ({'mode': 'waiting', 'reason': 'needs you'}, 'Stuck', 'red'),
                 ({'mode': 'waiting', 'reason': 'error'}, 'Error', 'red'),
                 ({'mode': 'paused', 'reason': 'delivery failed'}, 'Unreachable', 'red'),
                 ({'mode': 'paused', 'reason': 'by you'}, 'Paused', 'paused'),
                 ({'mode': 'stopped', 'reason': 'done'}, 'Finished', 'green'),
                 ({'mode': 'running'}, 'Active', 'blue')]
        for status, word, colour in cases:
            self.assertEqual(self.pair.relay_label({**ready, **status}), (word, colour), status)
        conf = CONF.read_text()
        for word in ('Clarification requested', 'Stuck', 'Unreachable'):
            self.assertIn(word, conf)   # red on the pane label

    def test_a_length_of_time_is_painted_blue(self):
        blue = '38;2;137;180;250m'
        line = self.pair.colour('The coder is waiting for 20 minutes', self.pair.WHITE)
        self.assertIn(blue + '20 minutes', line)
        self.assertIn('38;2;255;168;145mcoder', line)   # names keep their colours
        detail = self.pair.colour('the relay checks in at 01:45; v3.1 render', self.pair.GREY, names=False)
        self.assertIn(blue + '01:45', detail)
        self.assertNotIn(blue + '3.1', detail)

    def test_the_pane_label_shows_the_shutdown_choice_and_the_countdown(self):
        team = h.Team(self, 'pair', pair=self.pair)
        set_options, tmux = [], []
        team.pair.option = lambda pane, name, value: set_options.append((name, value))
        team.pair.tmux = lambda *args, **kwargs: tmux.append(args) or type('Done', (), {'stdout': '', 'returncode': 0})()
        flags = lambda name: [value for found, value in set_options if found == name]
        with mock.patch.dict(os.environ, {'TMUX_PANE': '%9'}):
            relay = team.relay
            relay.status['shutdown'] = True
            relay.border()
            relay.border()
            self.assertEqual(flags('@pair_flag'), ['⏻ PC off when done'])   # set once, not on every step
            relay.status['shutdown_due'] = team.clock.time() + 900
            relay.border()
            clock_at = flags('@pair_flag')[-1].rsplit(' ', 1)[-1]
            self.assertTrue(flags('@pair_flag')[-1].startswith('⏻ PC off at '))
            self.assertEqual(flags('@pair_flag_lit')[-1], f'⏻ PC off at #[fg=#89b4fa]{clock_at}#[fg=#f9e2af]')
            relay.status.update(shutdown=False, shutdown_due=None)
            relay.border()
            self.assertEqual([args[-1] for args in tmux if args[:3] == ('set-option', '-p', '-u')][-2:],
                             ['@pair_flag', '@pair_flag_lit'])
            relay.flash()                                                   # Ghostty draws no blinking text
            relay.flash()
            self.assertEqual(flags('@pair_flag_dim')[-2:], ['1', ''])
        conf = CONF.read_text()
        for words in ('#{@pair_flag}', '#{@pair_flag_dim}', '#{@pair_flag_lit}'):
            self.assertIn(words, conf)

if __name__ == '__main__':
    unittest.main(verbosity=2)
