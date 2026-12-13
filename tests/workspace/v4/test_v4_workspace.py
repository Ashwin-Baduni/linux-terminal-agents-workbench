#!/usr/bin/env python3
"""The Workspace accepts version 4 relays of both shapes.

Its forwarding hook passes a joined Claude's turns only to relay folders whose saved (shape, protocol) it knows
(KNOWN_RELAYS): a version 4 pair or four left out would lose every turn, heartbeat and urgent claim of its joined
Claudes. Reopening a workspace hands a version 4 relay whole to `agent-pair revive`, as it does any relay, so it comes
back paused with every member rather than as plain chats. The menu's answer box for a version 4 pair sends the number
of the question it shows.

Real tmux on private sockets, the staged workspace.py and menu.py, stand-ins for agent-pair and the dialog
(tests/workspace/test_foreign_agent.py and tests/workspace/test_reopen.py lend their harnesses). Run: the workspace suite
(seconds)."""
import importlib.util
import json
import os
from pathlib import Path
import re
import shutil
import sys
import tempfile
import time
import unittest
from unittest import mock

HERE = Path(__file__).resolve().parent
for path in (HERE.parents[1], HERE.parent):
    if str(path) not in sys.path:
        sys.path.insert(0, str(path))
import support  # noqa: E402
import test_foreign_agent as foreign  # noqa: E402  (a module, so its own tests are not collected here)
import test_reopen as reopen  # noqa: E402

HOME = support.home()   # the staged home, never the real one


class V4Turns(unittest.TestCase):
    """A joined Claude in a version 4 relay reports through the Workspace hook: its turns, heartbeat, urgent claim,
    the human line, and the note about a stranger in its pane all reach the relay folder. A version 4 urgent offer is
    bound to one turn (<id>.json beside it: the session and the prompt id, as the runtime writes it), and only a tool
    call of that turn claims it."""
    setUp = foreign.RelayRules.setUp
    relay = foreign.RelayRules.relay
    fire = foreign.RelayRules.fire
    SESSION, PROMPT = 's', 'prompt-1'

    def v4_relay(self, name, config, bound=True):
        """A relay folder as for legacy rules, its urgent offer for the coder bound to the coder's current turn."""
        folder = self.relay(name, config)
        if bound:
            (folder / 'urgent' / 'coder' / '1-now.json').write_text(json.dumps({'session': self.SESSION,
                                                                                 'prompt_id': self.PROMPT}))
        return folder

    def fire_v4(self):
        """What the hook sees of that turn: its prompt, a tool call carrying the turn's ids, its end; and a stranger."""
        for event in ({'hook_event_name': 'UserPromptSubmit', 'session_id': self.SESSION, 'prompt_id': self.PROMPT,
                       'prompt': 'Use the 3090.'},
                      {'hook_event_name': 'PreToolUse', 'tool_name': 'Bash', 'session_id': self.SESSION,
                       'prompt_id': self.PROMPT},
                      {'hook_event_name': 'Stop', 'session_id': self.SESSION, 'last_assistant_message': 'Done.'}):
            self.w.forward_to_pair(self.pane, event)
        self.w.note_foreign(self.pane, os.getpid())

    def events(self, folder):
        return sorted(json.loads(p.read_text())['hook_event_name'] for p in (folder / 'events').glob('*-coder.json'))

    def test_the_workspace_knows_both_version_4_shapes(self):
        known = sys.modules['wb_workspace.processes'].KNOWN_RELAYS
        self.assertLessEqual({('pair', 4), ('four', 4)}, known)
        self.assertLessEqual({('pair', None), ('four', 2), ('four', 3)}, known)   # the legacy rules stay known

    def test_no_turn_of_a_version_4_relay_is_dropped(self):
        for name, config in (('pair-v4', {'shape': 'pair', 'protocol': 4}), ('four-v4', {'shape': 'four', 'protocol': 4}),
                             ('four-v4-text', {'shape': 'four', 'protocol': '4'})):
            with self.subTest(name):
                self.asked.unlink(missing_ok=True)
                folder = self.v4_relay(name, config)
                self.fire_v4()
                self.assertTrue((folder / 'heartbeat-coder').exists(), 'the heartbeat was dropped')
                self.assertTrue((folder / 'urgent' / 'coder' / '1-now.read').exists(), 'the urgent message was not claimed')
                self.assertEqual(self.events(folder), ['Stop', 'UrgentRead', 'UserPromptSubmit'])
                self.assertTrue(self.asked.exists(), 'agent-pair was not asked for the human line')
                self.assertTrue((folder / f'foreign-coder-{os.getpid()}.json').exists())

    def test_an_urgent_offer_bound_to_no_turn_or_another_is_not_claimed(self):
        cases = {'no binding': (False, self.PROMPT), 'another turn': (True, 'prompt-2')}
        for name, (bound, prompt) in cases.items():
            with self.subTest(name):
                folder = self.v4_relay(name.replace(' ', '-'), {'shape': 'pair', 'protocol': 4}, bound=bound)
                self.w.forward_to_pair(self.pane, {'hook_event_name': 'PreToolUse', 'tool_name': 'Bash',
                                                   'session_id': self.SESSION, 'prompt_id': prompt})
                self.assertTrue((folder / 'heartbeat-coder').exists())                # its sign of life still counts
                self.assertTrue((folder / 'urgent' / 'coder' / '1-now.md').exists())  # the offer stays the relay's
                self.assertFalse((folder / 'urgent' / 'coder' / '1-now.read').exists())
                self.assertNotIn('UrgentRead', self.events(folder))

    def test_rules_still_unknown_stay_untouched(self):
        for name, config in (('pair-v9', {'shape': 'pair', 'protocol': 9}), ('four-v5', {'shape': 'four', 'protocol': 5})):
            with self.subTest(name):
                folder = self.relay(name, config)
                before = foreign.snapshot(folder)
                time.sleep(0.01)
                self.fire()
                self.assertEqual(foreign.snapshot(folder), before)


class V4Reopen(unittest.TestCase):
    """A closed workspace's version 4 relay is handed whole to agent-pair revive (the pair by its own flags, four by
    --member), never brought back as plain chats."""
    FOUR = reopen.Reopen.FOUR
    setUp, tearDown = reopen.Reopen.setUp, reopen.Reopen.tearDown
    started, conversation, run_in = reopen.Reopen.started, reopen.Reopen.conversation, reopen.Reopen.run_in
    by_name, agent_argv = reopen.Reopen.by_name, reopen.Reopen.agent_argv
    fake_relay, stand_in_pair = reopen.Reopen.fake_relay, reopen.Reopen.stand_in_pair
    save_close_reopen = reopen.Reopen.save_close_reopen

    def v4_relay(self, roles):
        session, folder, panes, relay, conversations = self.fake_relay(roles=roles, number=1)
        config = json.loads((folder / 'config.json').read_text())
        config.update(shape='pair' if len(roles) == 2 else 'four', order=list(roles), protocol=4,
                      controls=str(HOME / f'ai-memory/relay-controls/v4/{"pair" if len(roles) == 2 else "four"}'))
        (folder / 'config.json').write_text(json.dumps(config))
        return session, folder, conversations

    def reopened(self, roles):
        session, folder, conversations = self.v4_relay(roles)
        fake, calls, notes = self.stand_in_pair()
        record, reopened = self.save_close_reopen(session, fake)
        saved = {i.get('role'): i['name'] for i in record['windows'][0]['panes'] if i.get('pair') == str(folder)}
        self.assertEqual(set(saved), {*roles, None})
        by_name = self.by_name(reopened)
        new = {role: by_name[saved[role]]['pane_id'] for role in roles}
        return folder, conversations, calls(), notes(), by_name['Relay']['pane_id'], new

    def test_a_version_4_pair(self):
        folder, conversations, calls, notes, relay, new = self.reopened(('orchestrator', 'coder'))
        self.assertEqual(calls, [['revive', str(folder), '--relay', relay,
                                  '--orchestrator', new['orchestrator'], '--orchestrator-session', conversations['orchestrator'],
                                  '--coder', new['coder'], '--coder-session', conversations['coder']]])
        self.assertEqual(notes, [])

    def test_a_version_4_four(self):
        folder, conversations, calls, notes, relay, new = self.reopened(self.FOUR)
        self.assertEqual(calls, [['revive', str(folder), '--relay', relay,
                                  *sum((['--member', f'{r}={new[r]}'] for r in self.FOUR), []),
                                  *sum((['--member-session', f'{r}={conversations[r]}'] for r in self.FOUR), [])]])
        self.assertEqual(notes, [])


class V4Answer(unittest.TestCase):
    """The Workspace menu's answer box for a version 4 pair names the question's asker and sends its number
    (`agent-pair control DIR answer --question N`), as for four agents: any member of a version 4 pair may ask."""

    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix='v4-answer-'))
        self.addCleanup(shutil.rmtree, self.tmp, ignore_errors=True)
        module = HOME / '.local/share/workspace/menu.py'
        spec = importlib.util.spec_from_file_location('menu_v4_answer', module)
        self.menu = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(self.menu)

    def test_a_version_4_pairs_answer_names_the_question(self):
        menu = self.menu
        directory = self.tmp / 'pairs' / 'v4-pair'
        directory.mkdir(parents=True)
        (directory / 'config.json').write_text(json.dumps({'shape': 'pair', 'protocol': 4, 'number': 1, 'joined': True,
                                                           'order': ['orchestrator', 'coder']}))
        question = {'id': 2, 'by': 'coder', 'text': 'Should archived rows count as well?'}
        (directory / 'status.json').write_text(json.dumps({'mode': 'running', 'question': question, 'questions': [question]}))
        relay = menu.relay_facts(directory)
        shown, made = [], []

        class Ws:
            @staticmethod
            def run(args, **kwargs):
                shown.append(args)
                return mock.Mock(returncode=0, stdout='Yes, count them.\n')

            markup = staticmethod(lambda text: re.sub(r'[\x00-\x1f\x7f]', ' ', str(text)))
            themed = staticmethod(lambda: {})

        def tool(args, **kwargs):
            args = [str(a) for a in args]
            made.append(args + [Path(args[args.index('--text-file') + 1]).read_text()])
            return ''
        with mock.patch.object(menu, 'run_tool', tool):
            menu.relay_action(Ws, {'relay': relay}, 'answer')
        self.assertIn('The coder asks', ' '.join(shown[0]))
        self.assertEqual(made, [[str(menu.PAIR_BIN), 'control', str(directory), 'answer', '--text-file', made[0][5],
                                 '--question', '2', 'Yes, count them.']])


if __name__ == '__main__':
    unittest.main(verbosity=2)
