#!/usr/bin/env python3
"""The task is optional for four agents, as it is for two: Pairing agents → Pair four agents asks for the task in a
box whose one field says "Optional" while empty and "Task (optional)" to a screen reader. Cancel starts nothing; a blank or whitespace-only task joins the four with an empty
task (the relay then sends its single activation once all four are READY); a task typed in is passed on in a file, so
its length has no limit.

Runs the menu's own form and join code (menu.py from the staged home) with a stand-in dialog and a stand-in
agent-pair that records what it was asked; nothing real starts.
Run: tests/run.py menu (instant; or run this file directly).
"""
import json
import os
from pathlib import Path
import subprocess
import sys
import unittest
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
import support  # noqa: E402

HOME = support.home()   # the staged home, never the real one
MODULE = Path(os.environ.get('MENU_UNDER_TEST', HOME / '.local/share/workspace/menu.py'))
menu = support.load_menu(MODULE, 'menu_optional_task')

ROLES = ['orchestrator', 'researcher', 'auditor', 'coder']
FREE = [{'pane': f'%{i}', 'name': f'Agent {i}', 'agent': 'claude' if i % 2 else 'codex', 'window': '@1',
         'window_name': 'work', 'busy': False, 'in_relay': False} for i in range(1, 5)]


class Dialog:
    """The Workspace as the menu sees it (`ws`), with the own dialog answering as a person would: typed is what the
    task box returns, None for Cancel. It records each box it was asked to show."""

    def __init__(self, typed):
        self.typed, self.shown = typed, []

    def own_dialog(self, spec):
        self.shown.append(spec)
        action = 'cancel' if self.typed is None else 'ok'
        return (0 if action == 'ok' else 1), json.dumps({'action': action, 'key': None, 'fields': [self.typed or '']})

    @staticmethod
    def markup(text):
        return str(text)

    markup_lines = markup

    def info(self, text):
        raise AssertionError('the four-agent task box must not insist on a task: ' + text)


class OptionalTask(unittest.TestCase):
    def start(self, typed, kind='four'):
        """Run Start for four agents (or a pair) with this answer in the task box; returns the joins agent-pair got."""
        joins = []
        ws = Dialog(typed)
        tokens = {'four': ['%4', '%2', '%1', '%3'], 'three': ['%2', '%3', '%1'], 'pair': ['%1', '%2']}[kind]

        def run_tool(args, **kw):
            args = [str(a) for a in args]
            subprocess.run(['/bin/true', *args[1:]], check=True)   # the system takes a command this long
            if '--task-file' in args:   # the file is gone after the call: the record keeps its words
                at = args.index('--task-file') + 1
                args[at] = Path(args[at]).read_text(encoding='utf-8')
            joins.append(args)
        with mock.patch.object(menu.system, 'run_tool', run_tool):
            menu.start_relay(ws, {'free': FREE}, kind, tokens)
        self.ws = ws
        return joins

    def test_cancel_starts_no_relay(self):
        for kind in ('four', 'pair'):
            self.assertEqual(self.start(None, kind), [], kind)

    def test_a_blank_or_whitespace_task_joins_the_four_with_an_empty_task(self):
        for typed in ('', '   ', ' \n\t \n'):
            joins = self.start(typed)
            self.assertEqual(joins, [[str(menu.PAIR_BIN), 'join', '--task', '', '--orchestrator-pane', '%4',
                                      '--researcher-pane', '%2', '--auditor-pane', '%1', '--coder-pane', '%3']], repr(typed))

    def test_a_typed_task_is_passed_on(self):
        joins = self.start('  Count the files in docs/.  ')
        self.assertEqual(joins[0][2:4], ['--task-file', 'Count the files in docs/.'])
        self.assertEqual(len(joins), 1)

    def test_a_task_longer_than_one_argument_may_be_starts_every_shape(self):
        """A pasted brief of 152,000 bytes stopped the start with "Argument list too long" (failure row W35)."""
        brief = 'Build the simulator · step by step.\n' * 5000 + 'Begin.'
        self.assertGreater(len(brief.encode()), 131072)
        for kind in ('pair', 'three', 'four'):
            (join,) = self.start(brief, kind)
            self.assertEqual(join[2:4], ['--task-file', brief], kind)

    def test_the_box_says_the_task_is_optional_and_names_every_role(self):
        self.start('')
        (box,) = self.ws.shown
        self.assertEqual((box['heading'], box['parents'], box['ok']), ('Task', ['Four agents'], 'Start'))
        field = box['fields'][0]
        self.assertEqual((field['name'], field['placeholder'], field['text']), ('Task (optional)', 'Optional', ''))
        self.assertNotIn('label', field)
        self.assertIn('Four agents · Task', box['window_title'])
        self.assertEqual([line.split(' · ')[0] for line in box['facts']],
                         ['Orchestrator', 'Researcher', 'Auditor', 'Coder'])

    def test_the_pair_is_unchanged(self):
        self.assertEqual(self.start('', 'pair')[0][2:4], ['--task', ''])
        self.assertEqual(self.ws.shown[0]['fields'][0]['name'], 'Task (optional)')


if __name__ == '__main__':
    unittest.main(verbosity=2)
