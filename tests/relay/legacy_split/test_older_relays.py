#!/usr/bin/env python3
"""A relay saved under rules this agent-pair does not run, those from before version 4 included (decision:
version-4-only): refused before anything is written or moved, left byte for byte by the hook, and said in plain words
with where to read it. In process, through the relay's own code from the staged home (relay_loader), nothing reaching
tmux, a screen or the PC. Also the two shared names: the relay's log and conversation tabs, and an agent's own pane."""
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest

HERE = Path(__file__).resolve().parent
for path in (HERE.parents[1], HERE):
    if str(path) not in sys.path:
        sys.path.insert(0, str(path))
import support  # noqa: E402
import relay_loader  # noqa: E402

HOME = support.home()
PAIR = HOME / '.local/bin/agent-pair'
SAMPLE = '20260101-000000-sample'
ROLES = {'pair': ('orchestrator', 'coder'), 'three': ('orchestrator', 'researcher', 'coder'),
         'four': ('orchestrator', 'researcher', 'auditor', 'coder')}
# Every set of rules from before version 4, as a saved config says it (a pair says nothing).
BEFORE = (('pair', None), ('four', None), ('four', 2), ('four', 3))
UNKNOWN = (('four', 7), ('four', 9), ('pair', 9), ('three', 9), ('four', 'x'))


def scratch(test):
    folder = Path(tempfile.mkdtemp(prefix='relay-fixes-'))
    test.addCleanup(shutil.rmtree, folder, ignore_errors=True)
    return folder


def config(shape, protocol=None, task='Build the loader.'):
    roles = ROLES[shape]
    made = {'id': SAMPLE, 'shape': shape, 'order': list(roles), 'folder': '/home/you/project', 'task': task, 'joined': True,
            'setup': {}, 'panes': {role: f'%{i}' for i, role in enumerate(roles, 1)},
            'roles': {role: {'agent': 'claude', 'model': '', 'effort': '', 'label': f'Claude · Agent {i}', 'name': f'Agent {i}',
                             'attached': True, 'token': f'{SAMPLE}:{role}', 'handshake': False}
                      for i, role in enumerate(roles, 1)}}
    if protocol is not None:
        made['protocol'] = protocol
    return made


def folder_with(test, made, status=None):
    directory = scratch(test) / 'relay'
    (directory / 'events').mkdir(parents=True)
    (directory / 'config.json').write_text(json.dumps(made))
    (directory / 'status.json').write_text(json.dumps(status or {'mode': 'running', 'rules': 2, 'round': 2, **{
        f'{role}_ready': True for role in made['order']}}))
    return directory


def tree(folder):
    return {str(p.relative_to(folder)): p.read_bytes() for p in sorted(Path(folder).rglob('*')) if p.is_file()}


class Relay(unittest.TestCase):
    """A relay loaded afresh, with every way out to the machine refused."""

    def setUp(self):
        state = scratch(self)
        for key, value in {'AGENT_PAIR_STATE': state / 'state', 'AGENT_PAIR_CLAIMS': state / 'claims',
                           'AGENT_PAIR_CONTROLS_ROOT': state / 'relay-controls'}.items():
            os.environ[key] = str(value)
            self.addCleanup(os.environ.pop, key, None)
        self.pair = relay_loader.load(PAIR, 'agent_pair_older')

        def refuse(*args, **kwargs):
            raise AssertionError(f'reached the machine: {args!r:.120}')
        for name in ('tmux', 'run', 'spawn', 'notify', 'dialog', 'set_shutdown', 'set_shutdown_due', 'end_shutdown'):
            setattr(self.pair, name, refuse)


class OlderAndUnknownRules(Relay):
    def test_version_4_runs_every_shape(self):
        for shape in ROLES:
            with self.subTest(shape):
                self.assertEqual(self.pair.policy_for(config(shape, 4)).__name__, 'Route4')

    def test_older_and_unknown_rules_are_refused_each_in_its_own_words(self):
        for rules in BEFORE + UNKNOWN:
            made = config(*rules)
            with self.subTest(rules=rules):
                with self.assertRaises(ValueError) as caught:
                    self.pair.policy_for(made)
                said = str(caught.exception)
                self.assertEqual('from before version 4' in said, rules in BEFORE, said)
                self.assertIn('Nothing was changed', said)
                with self.assertRaises(ValueError):
                    self.pair.setup_text(made, 'orchestrator')
        with self.assertRaises(ValueError):
            self.pair.policy_for({})                          # a config from before shapes

    def test_the_runtime_refuses_before_it_writes_anything(self):
        for rules in BEFORE + UNKNOWN[:3]:
            with self.subTest(rules=rules):
                directory = folder_with(self, config(*rules))
                before = tree(directory)
                with self.assertRaises(ValueError):
                    self.pair.Relay(directory)
                self.assertEqual(tree(directory), before)          # no journal, no status written

    def test_revive_refuses_before_it_moves_anything_and_says_where_to_read_it(self):
        for rules in BEFORE + UNKNOWN[:3]:
            with self.subTest(rules=rules):
                made = config(*rules)
                directory = folder_with(self, made)
                (directory / 'events' / '1-coder.json').write_text('{}')
                before = tree(directory)
                panes = {role: f'%{9 + i}' for i, role in enumerate(made['order'])}
                with self.assertRaises(ValueError) as caught:
                    self.pair.revive(directory, panes, '%99')
                self.assertEqual(tree(directory), before)
                self.assertEqual(f'agent-pair view {directory} conversation' in str(caught.exception), rules in BEFORE)

    def test_the_hook_adds_no_line_for_rules_it_does_not_run(self):
        for rules in (('four', 3), ('pair', None), ('four', 7)):
            with self.subTest(rules=rules):
                self.assertIsNone(self.pair.human_context(folder_with(self, config(*rules)), 'coder', 'How is it going?'))

    HOOK_EVENTS = ({'hook_event_name': 'PreToolUse', 'tool_name': 'Bash'}, {'hook_event_name': 'Stop',
                   'last_assistant_message': 'Done. MARK-STOP'}, {'hook_event_name': 'UserPromptSubmit', 'prompt': 'Hi'})

    @staticmethod
    def snapshot(directory):
        """Every path under the folder with its mode and, where it can be read, its bytes (a config the test made
        unreadable is compared by name and mode; a link by where it points, never followed)."""
        found = {}
        for path in sorted(Path(directory).rglob('*')):
            try:
                content = ('link', os.readlink(path)) if path.is_symlink() else path.read_bytes() if path.is_file() else None
            except PermissionError:
                content = 'unreadable'
            found[str(path.relative_to(directory))] = (path.lstat().st_mode, content)
        return found

    def hooked(self, directory, role, data):
        """The hook run in process for an agent of the folder: (the folder before, after, what it printed)."""
        import contextlib
        import io
        from unittest import mock
        (directory / 'urgent' / role).mkdir(parents=True, exist_ok=True)
        (directory / 'urgent' / role / '1.md').write_text('PAIR-NOW for you. MARK-URGENT')
        before = self.snapshot(directory)
        printed = io.StringIO()
        environment = {k: v for k, v in os.environ.items() if k not in ('TMUX', 'TMUX_PANE')}
        environment.update(AGENT_PAIR_DIR=str(directory), AGENT_PAIR_ROLE=role)
        with mock.patch.dict(os.environ, environment, clear=True), \
                mock.patch('sys.stdin', io.StringIO(json.dumps(data))), contextlib.redirect_stdout(printed):
            self.pair.hook()
        return before, self.snapshot(directory), printed.getvalue()

    def test_the_hook_leaves_a_relay_with_older_or_unknown_rules_byte_identical(self):
        """The hook checks the saved rules before it files an event, touches a heartbeat or claims an urgent message."""
        for rules in (('four', 3), ('pair', None), ('four', 7), ('pair', 9)):
            for data in self.HOOK_EVENTS:
                with self.subTest(rules=rules, event=data['hook_event_name']):
                    before, after, printed = self.hooked(folder_with(self, config(*rules)), 'coder', data)
                    self.assertEqual(after, before)
                    self.assertEqual(printed, '')
        before, after, _ = self.hooked(folder_with(self, config('four', 4)), 'auditor', self.HOOK_EVENTS[0])
        self.assertNotEqual(after, before)                    # rules it runs: it leaves its heartbeat

    def test_the_hook_leaves_a_relay_whose_config_cannot_be_read_byte_identical(self):
        """Review round 2, finding 8: a config that exists but cannot be read (damaged, not an object, no permission)
        is not taken for a pair's missing one: the hook changes nothing. A missing config is still a pair's."""
        damaged = {'malformed': b'{"shape": "four", "protocol": 3, ', 'not an object': b'[1, 2, 3]'}
        for what, content in damaged.items():
            for data in self.HOOK_EVENTS:
                with self.subTest(config=what, event=data['hook_event_name']):
                    directory = folder_with(self, config('four', 4))
                    (directory / 'config.json').write_bytes(content)
                    before, after, printed = self.hooked(directory, 'auditor', data)
                    self.assertEqual((after, printed), (before, ''))
        for data in self.HOOK_EVENTS:
            with self.subTest(config='no permission', event=data['hook_event_name']):
                directory = folder_with(self, config('four', 4))
                (directory / 'config.json').chmod(0)
                self.addCleanup((directory / 'config.json').chmod, 0o600)
                if os.access(directory / 'config.json', os.R_OK):
                    self.skipTest('this user reads files without permission (root)')
                before, after, printed = self.hooked(directory, 'auditor', data)
                self.assertEqual((after, printed), (before, ''))
        directory = folder_with(self, config('pair'))
        (directory / 'config.json').unlink()                  # none at all: a pair from before version 4
        before, after, printed = self.hooked(directory, 'coder', self.HOOK_EVENTS[0])
        self.assertEqual((after, printed), (before, ''))

    def test_the_hook_leaves_a_relay_whose_config_is_a_dangling_link_byte_identical(self):
        """Review round 3: a config.json that is a link to a file that is gone raises FileNotFoundError like a missing
        config, but the entry is there: its rules are unknown, not a pair's, and the hook changes nothing."""
        for data in self.HOOK_EVENTS:
            with self.subTest(event=data['hook_event_name']):
                directory = folder_with(self, config('four', 4))
                (directory / 'config.json').unlink()
                (directory / 'config.json').symlink_to(scratch(self) / 'moved-away.json')
                before, after, printed = self.hooked(directory, 'auditor', data)
                self.assertEqual((after, printed), (before, ''))
                self.assertEqual(self.pair.saved_config(directory), None)

    def test_status_says_an_older_relay_is_one_and_refuses_unknown_rules(self):
        env = {k: v for k, v in os.environ.items() if k not in ('TMUX', 'TMUX_PANE', 'DISPLAY', 'WAYLAND_DISPLAY')}

        def status(rules):
            directory = folder_with(self, config(*rules))
            return directory, subprocess.run([sys.executable, str(PAIR), 'status', str(directory)], capture_output=True,
                                             text=True, timeout=60, env=env, cwd=directory)
        directory, result = status(('four', 3))
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn('from before version 4', result.stdout)
        self.assertIn(f'agent-pair view {directory} log', result.stdout)
        _, result = status(('four', 7))
        self.assertEqual((result.returncode, result.stdout), (1, ''))
        self.assertIn('protocol 7', result.stderr)


class TabNames(Relay):
    """The relay's log and conversation tabs are named; an agent's own pane keeps its name."""

    def name_tab(self, existing):
        calls = []

        def tmux(*args, check=True, **kwargs):
            calls.append(args)
            return type('Done', (), {'stdout': existing, 'stderr': '', 'returncode': 0})()
        self.pair.tmux = tmux
        self.pair.option = lambda target, name, value: calls.append(('option', target, name, value))
        directory = folder_with(self, dict(config('four', 4), number=2))
        os.environ['TMUX_PANE'] = '%7'
        self.addCleanup(os.environ.pop, 'TMUX_PANE', None)
        self.pair.name_tab(directory, 'log')
        self.pair.name_tab(directory, 'conversation')
        return [call for call in calls if call[0] == 'option']

    def test_the_log_and_conversation_tabs_are_named(self):
        self.assertEqual(self.name_tab(''), [('option', '%7', '@name', 'Relay 2 · Relay log'),
                                             ('option', '%7', '@name', 'Relay 2 · Conversation')])

    def test_an_agents_own_pane_keeps_its_name(self):
        self.assertEqual(self.name_tab('Agent 3\n'), [])


if __name__ == '__main__':
    unittest.main(verbosity=2)
