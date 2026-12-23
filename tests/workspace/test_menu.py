#!/usr/bin/env python3
"""The right-click menus (menu.py) without tmux: every scenario of the 2026-12-09 design.

Run: tests/run.py menu   (instant; or run this file directly)
"""
import importlib.util
import html
import json
import os
import re
from pathlib import Path
import shutil
import tempfile
import time
import unittest
from unittest import mock

import sys
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import support  # noqa: E402

MODULE = Path(os.environ.get('MENU_UNDER_TEST', support.home() / '.local/share/workspace/menu.py'))
spec = importlib.util.spec_from_file_location('menu', MODULE)
menu = importlib.util.module_from_spec(spec)
spec.loader.exec_module(menu)

MODELS = {'claude': [('claude-opus-5-5', 'Opus 5.5'), ('claude-haiku-5-5', 'Haiku 5.5')],
          'codex': [('gpt-6.2-astra', 'GPT-6.2-Astra'), ('gpt-5.6-luna', 'GPT-5.6-Luna')]}


def facts(agents=4, kind='agent', relay=None, power=None, windows=1, neighbours=None, zoomed=False, busy=False):
    free = [{'pane': f'%{i}', 'name': f'Agent {i}', 'agent': 'claude' if i % 2 else 'codex', 'window': '@1',
             'window_name': 'work', 'busy': False, 'in_relay': False} for i in range(1, agents + 1)]
    return {'pane': '%1' if agents else '%99', 'name': 'Agent 1' if kind == 'agent' else 'Directory' if kind == 'directory'
            else 'Agent 9', 'kind': kind, 'agent': 'claude' if kind == 'agent' else '', 'command': 'claude', 'busy': busy,
            'cwd': '/tmp/project', 'root': '/tmp/project', 'window': '@1', 'session': '$1', 'zoomed': zoomed,
            'window_panes': agents + 1, 'work_panes': agents, 'free': free, 'all_agents': free,
            'windows': [{'id': f'@{i}', 'label': f'{i} · work'} for i in range(1, windows + 1)], 'relay': relay,
            'power': power or {'on': False, 'due': None}, 'directory_open': False,
            'neighbours': neighbours or {'left': None, 'right': '%2', 'up': None, 'down': None}, 'git': True,
            'open': '', 'models': MODELS, 'me': {}}


def labels(m):
    return [r.label for r in m.all_rows() if r is not menu.SEP]


def row(m, label):
    found = [r for r in m.all_rows() if r is not menu.SEP and r.label.rstrip('').strip(' ✓') == label]
    if not found:
        raise AssertionError(f'{label!r} not in {labels(m)}')
    return found[0]


class FirstList(unittest.TestCase):
    def test_the_first_list_is_the_three_quick_actions_then_groups_then_close_pane(self):
        m = menu.build('.', facts())
        self.assertEqual(labels(m), ['Open', 'Paste', 'Copy everything', 'Agents', 'Pairing agents', 'Split',
                                     'Window view', 'Output', 'Files', 'Resources', 'Workspace', 'Close pane'])
        self.assertTrue(row(m, 'Open').dim)  # No path under the mouse.
        self.assertIsNone(m.back)  # The first list has no Back.

    def test_open_names_the_file_and_cancel_shutdown_appears_only_during_the_countdown(self):
        f = facts(power={'on': True, 'due': 2_000_000_000})
        f['open'] = 'REPORT.md'
        m = menu.build('.', f)
        self.assertEqual(row(m, 'Open REPORT.md').do, 'open')
        self.assertEqual(row(m, 'Cancel PC shutdown').do, 'power/off')
        self.assertNotIn('Cancel PC shutdown', labels(menu.build('.', facts(power={'on': True, 'due': None}))))

    def test_paste_is_dimmed_where_nothing_can_be_typed(self):
        self.assertTrue(row(menu.build('.', facts(kind='directory')), 'Paste').dim)
        self.assertFalse(row(menu.build('.', facts()), 'Paste').dim)


class EveryPath(unittest.TestCase):
    SCENARIOS = {'no agents': facts(0, kind='shell'), 'one': facts(1), 'two': facts(2), 'four': facts(4),
                 'five': facts(5), 'eight': facts(8), 'busy agent': facts(4, busy=True), 'windows': facts(4, windows=3),
                 'pair member': facts(4, relay={'shape': 'pair', 'legacy': False, 'number': 1, 'dir': '/x',
                                                'status': {'mode': 'running'}, 'config': {}, 'joined': True,
                                                'position': 'bottom', 'notes': False}),
                 # A four-agent relay run by agent-pair (the shared contract: question {"text": ...}).
                 'four member': facts(4, relay={'shape': 'four', 'legacy': False, 'number': 2, 'dir': '/f',
                                                'status': {'mode': 'running', 'question': {'text': 'Which GPU?'}},
                                                'config': {'shape': 'four'}, 'joined': True, 'position': 'left',
                                                'notes': True}),
                 # One started by agent-chain before the merge: no number, a plain-string question.
                 'legacy four member': facts(4, relay={'shape': 'four', 'legacy': True, 'number': '', 'dir': '/c',
                                                       'status': {'mode': 'running', 'question': 'Which GPU?'},
                                                       'config': {}, 'joined': True, 'position': 'bottom',
                                                       'notes': False}),
                 'countdown': facts(4, power={'on': True, 'due': 2_000_000_000})}

    def test_every_menu_builds_has_back_fits_and_uses_safe_tokens(self):
        for name, f in self.SCENARIOS.items():
            for path in menu.paths(f):
                with self.subTest(scenario=name, path=path):
                    m = menu.build(path, f)
                    width, height = menu.size(m)
                    self.assertLessEqual(width, 44, f'{path} is too wide: {labels(m)}')
                    self.assertLessEqual(height, 18, f'{path} is too tall')
                    if path != '.':
                        self.assertEqual(labels(m)[-1], 'Back')
                        menu.build(m.back, f)  # Back leads somewhere real.
                    for r in m.all_rows():
                        if r is menu.SEP:
                            continue
                        for target in (r.go, r.do):
                            if target:
                                self.assertRegex(target, r'^[A-Za-z0-9%@~._:/+-]+$')
                        self.assertFalse(r.label.endswith('…'), 'no "…" on labels')

    def test_no_arrows_on_any_row(self):
        """No '›' half-arrow on rows that lead on; the words say where they lead. No arrows
        of any kind in labels or titles."""
        for name, f in self.SCENARIOS.items():
            for path in menu.paths(f):
                m = menu.build(path, f)
                for text in [m.title] + [r.label for r in m.all_rows() if r is not menu.SEP]:
                    for mark in ('›', '→', '←', '->', '»'):
                        self.assertNotIn(mark, text, f'{name} {path}')

    def test_no_chain_anywhere_one_relay_for_two_or_four(self):
        """2026-12-09: the four-agent relay is the same relay with a longer route; nothing says "Chain"."""
        with mock.patch.object(menu, 'FOUR_AGENTS_ON', True):
            for name, f in self.SCENARIOS.items():
                for path in menu.paths(f):
                    m = menu.build(path, f)
                    for text in [m.title] + [r.label for r in m.all_rows() if r is not menu.SEP]:
                        self.assertNotIn('chain', text.lower(), f'{name} {path}')

    def test_the_four_agent_steps_fit_and_go_back_when_switched_on(self):
        with mock.patch.object(menu, 'FOUR_AGENTS_ON', True):
            for name in ('four', 'five', 'eight', 'two'):
                f = self.SCENARIOS[name]
                found = menu.paths(f)
                self.assertIn('pairing/four', found)
                for path in found:
                    m = menu.build(path, f)
                    self.assertLessEqual(menu.size(m)[0], 44, f'{path} is too wide: {labels(m)}')
                    if path != '.':
                        menu.build(m.back, f)


class Pairing(unittest.TestCase):
    def test_pair_asks_the_orchestrator_then_the_coder_without_the_chosen_one(self):
        f = facts(4)
        first = menu.build('pairing/pair', f)
        self.assertEqual(first.title, 'Pair · Orchestrator')
        self.assertEqual(labels(first)[:5], ['Agent 1 · Claude', 'Agent 2 · Codex', 'Agent 3 · Claude',
                                             'Agent 4 · Codex', 'New agent'])
        second = menu.build(row(first, 'Agent 3 · Claude').go, f)
        self.assertEqual(second.title, 'Pair · Coder')
        self.assertNotIn('Agent 3 · Claude', ' '.join(labels(second)))
        self.assertEqual(row(second, 'Agent 2 · Codex').do, 'pair-start/%3/%2')
        self.assertEqual(second.back, 'pairing/pair')

    def test_pair_with_a_new_agent_asks_only_claude_or_codex(self):
        """Never ask model or effort; /model in the agent does that."""
        f = facts(2)
        first = menu.build('pairing/pair', f)
        coder_step = menu.build(row(first, 'Agent 1 · Claude').go, f)
        kinds = menu.build(row(coder_step, 'New agent').go, f)
        self.assertEqual(kinds.title, 'Pair · New coder')
        self.assertEqual(labels(kinds), ['Claude', 'Codex', 'Back'])
        self.assertEqual(row(kinds, 'Codex').do, 'pair-start/%1/n~codex~default~default')
        self.assertEqual(menu.build(kinds.back, f).title, 'Pair · Coder')  # Back is one step.
        # With no other agent there is no coder to choose: straight to Claude or Codex, and Back passes that step.
        alone = facts(1)
        only = menu.build(row(menu.build('pairing/pair', alone), 'Agent 1 · Claude').go, alone)
        self.assertEqual((only.title, labels(only)), ('Pair · New coder', ['Claude', 'Codex', 'Back']))
        self.assertEqual(row(only, 'Codex').do, 'pair-start/%1/n~codex~default~default')
        self.assertEqual(menu.build(only.back, alone).title, 'Pair · Orchestrator')
        new = menu.build('agents/new', f)
        self.assertEqual([(r.label, r.do) for r in new.rows],
                         [('Claude', 'start/claude/default/default'), ('Codex', 'start/codex/default/default')])

    def test_four_agents_asks_three_roles_and_gives_the_last_agent_the_last_role(self):
        f = facts(4)
        top = menu.build('pairing/four', f)
        self.assertEqual((top.title, len(labels(top)) - 1), ('Four agents · Orchestrator', 4))
        researcher = menu.build(row(top, 'Agent 4 · Codex').go, f)
        self.assertEqual((researcher.title, len(labels(researcher)) - 1), ('Four agents · Researcher', 3))
        auditor = menu.build(row(researcher, 'Agent 2 · Codex').go, f)
        self.assertEqual((auditor.title, len(labels(auditor)) - 1), ('Four agents · Auditor', 2))
        # Choosing the auditor starts the relay: the one agent left is the coder.
        self.assertEqual(row(auditor, 'Agent 1 · Claude').do, 'four-start/%4/%2/%1/%3')

    def test_three_agents_asks_two_roles_and_gives_the_last_agent_the_coder(self):
        """decision: relay-of-three: one role per step, chosen panes left out, Back one step."""
        f = facts(3)
        top = menu.build('pairing/three', f)
        self.assertEqual((top.title, len(labels(top)) - 1), ('Three agents · Orchestrator', 3))
        researcher = menu.build(row(top, 'Agent 2 · Codex').go, f)
        self.assertEqual((researcher.title, len(labels(researcher)) - 1), ('Three agents · Researcher', 2))
        self.assertNotIn('Agent 2 · Codex', labels(researcher))
        self.assertEqual(menu.build(researcher.back, f).title, 'Three agents · Orchestrator')
        self.assertEqual(row(researcher, 'Agent 3 · Claude').do, 'three-start/%2/%3/%1')
        few = menu.build('pairing/three', facts(2))
        self.assertEqual((list(few.facts), labels(few)[:2]), (['2 free in this window, 3 needed'], ['Claude', 'Codex']))
        self.assertIn('Pair three agents', labels(menu.build('pairing', facts(4))))

    def test_the_workspace_offers_exactly_the_shapes_the_relay_can_start(self):
        """The Workspace keeps its own list across the import boundary; this compares it with the relay's."""
        import ast
        source = (Path(__file__).resolve().parents[2] / 'payload/agents/lib/wb_relay/protocol/topology.py').read_text()
        startable = next(ast.literal_eval(node.value) for node in ast.parse(source).body
                         if isinstance(node, ast.Assign) and getattr(node.targets[0], 'id', '') == 'STARTABLE')
        self.assertEqual(tuple(menu.SHAPES), startable)
        self.assertEqual(set(menu.COUNT_WORDS), set(startable))

    def test_four_agents_with_five_free_asks_the_coder_too(self):
        f = facts(5)
        auditor = menu.build('pairing/four/%1/%2', f)
        coder = menu.build(row(auditor, 'Agent 3 · Claude').go, f)
        self.assertEqual((coder.title, labels(coder)[:2]), ('Four agents · Coder', ['Agent 4 · Codex', 'Agent 5 · Claude']))
        self.assertEqual(row(coder, 'Agent 5 · Claude').do, 'four-start/%1/%2/%3/%5')

    def test_four_agents_with_too_few_says_so_and_offers_to_start_one(self):
        m = menu.build('pairing/four', facts(2))
        self.assertEqual((m.step, list(m.facts), m.verb),
                         ('Four agents', ['2 free in this window, 4 needed'], 'Start agent'))
        self.assertEqual([(r.label, r.do) for r in m.rows if r.label != 'Back' and hasattr(r, 'do')],
                         [('Claude', 'start/claude/default/default'), ('Codex', 'start/codex/default/default')])

    def test_pair_four_agents_is_switched_by_one_line(self):
        """On since 2026-12-10 (every gate and live run passed); the switch still dims it in one line."""
        on = row(menu.build('pairing', facts(4)), 'Pair four agents')
        self.assertEqual((on.go, on.dim), ('pairing/four', False))
        with mock.patch.object(menu, 'FOUR_AGENTS_ON', False):
            dimmed = row(menu.build('pairing', facts(4)), 'Pair four agents (being merged)')
            self.assertTrue(dimmed.dim)
            self.assertIsNone(dimmed.go)

    def test_relay_controls_come_first_for_a_member(self):
        f = EveryPath.SCENARIOS['pair member']
        self.assertEqual(labels(menu.build('pairing', f))[0], 'Relay 1 controls')
        self.assertEqual(labels(menu.build('pairing', EveryPath.SCENARIOS['four member']))[0], 'Relay 2 controls')
        self.assertEqual(labels(menu.build('pairing', EveryPath.SCENARIOS['legacy four member']))[0], 'Relay controls')
        self.assertEqual(labels(menu.build('pairing', facts(4)))[0], 'Pair two agents')


class PcPower(unittest.TestCase):
    def test_the_current_setting_is_ticked_and_each_row_does_what_it_says(self):
        off = menu.build('power', facts())
        self.assertEqual((labels(off), list(off.facts)), (['Shut down the PC', 'Back'], ['Now: the PC stays on.']))
        self.assertTrue(off.ask and off.destructive)
        self.assertEqual(row(off, 'Shut down the PC').do, 'power/on')
        on = menu.build('power', facts(power={'on': True, 'due': None}))
        self.assertEqual((labels(on), list(on.facts)),
                         (['Keep PC on', 'Back'], ['Now: the PC shuts down when they finish.']))
        self.assertEqual(row(on, 'Keep PC on').do, 'power/off')
        due = menu.build('power', facts(power={'on': True, 'due': 1}))
        self.assertEqual((labels(due), due.leave, row(due, 'Cancel the shutdown').do),
                         (['Cancel the shutdown', 'Back'], 'Close', 'power/off'))
        self.assertEqual(menu.build('power/r', facts()).back, 'resources')
        self.assertEqual(menu.build('power', facts()).back, 'pairing')


class Relays(unittest.TestCase):
    def test_pair_and_four_agent_controls(self):
        pair = EveryPath.SCENARIOS['pair member']
        self.assertEqual(labels(menu.build('relay', pair)), ['Status', 'Pause relay', 'Read', 'Strip', 'End', 'Back'])
        self.assertEqual(menu.build('relay', pair).title, 'Relay 1')
        end = menu.build('relay/end', pair)
        self.assertEqual((labels(end)[0], end.step, list(end.facts)), ('Unpair', 'Unpair Relay 1?', ['Both chats stay.']))
        self.assertTrue(end.ask and end.destructive)
        four = EveryPath.SCENARIOS['four member']
        self.assertEqual(menu.build('relay', four).title, 'Relay 2')
        self.assertEqual(labels(menu.build('relay', four)), ["Answer the orchestrator's question", 'Status', 'Pause relay', 'Read', 'Strip',
                                                             'End', 'Back'])
        strip = menu.build('relay/strip', four)
        self.assertEqual((labels(strip)[:4], list(strip.facts)), (['Top', 'Bottom', 'Left', 'Right'], ['Now: left']))
        end = menu.build('relay/end', four)
        self.assertEqual((labels(end)[0], list(end.facts)), ('Unpair', ['All four chats stay.']))
        legacy = EveryPath.SCENARIOS['legacy four member']
        self.assertEqual(labels(menu.build('relay', legacy))[:3],
                         ["Answer the orchestrator's question", 'Status', 'Pause relay'])
        self.assertEqual(list(menu.build('relay/end', legacy).facts), ['All four chats stay.'])

    def test_skip_is_only_for_a_pair_report(self):
        status = {'mode': 'running', 'ball': 'coder', 'open_round': 3}
        for shape, expected in (('pair', True), ('four', False)):
            f = facts(4, relay={'shape': shape, 'legacy': False, 'number': 1, 'dir': '/x', 'status': status,
                                'config': {}, 'joined': True, 'position': 'bottom', 'notes': False})
            self.assertEqual('Skip coder report' in labels(menu.build('relay', f)), expected, shape)

    def test_resume_only_when_the_relay_can_resume(self):
        for shape in ('pair', 'four'):
            for mode, expected in (('paused', True), ('waiting', True), ('stopped', False)):
                f = facts(4, relay={'shape': shape, 'legacy': False, 'number': 2, 'dir': '/x', 'status': {'mode': mode},
                                    'config': {}, 'joined': False, 'position': 'bottom', 'notes': False})
                self.assertEqual('Resume relay' in labels(menu.build('relay', f)), expected, (shape, mode))
                if mode == 'stopped':
                    self.assertIn('Close relay strip', labels(menu.build('relay', f)))
        self.assertEqual(labels(menu.build('relay/end', f))[0], 'Stop all four agents')

    def test_resume_and_answer_follow_what_the_relay_says_it_can_do(self):
        question = {'text': 'Which GPU?', 'by': 'coder', 'id': 1}
        for shape in ('pair', 'four'):
            for status, resume, answer in (
                    ({'mode': 'waiting', 'reason': 'needs you', 'protocol': 4, 'resumable': False, 'question': question},
                     False, True),
                    ({'mode': 'paused', 'protocol': 4, 'resumable': True}, True, False),
                    ({'mode': 'stopped', 'protocol': 4, 'resumable': False, 'question': question}, False, False)):
                relay = {'shape': shape, 'legacy': False, 'number': 2, 'dir': '/x', 'status': status, 'config': {},
                         'joined': True, 'position': 'bottom', 'notes': False}
                for path in ('relay', '.'):
                    shown = labels(menu.build(path, facts(4, kind='relay' if path == '.' else 'agent', relay=relay)))
                    where = (shape, status['mode'], path)
                    self.assertEqual('Resume relay' in shown, resume, where)
                    self.assertEqual(any(label.startswith(('Answer the', 'Question for you')) for label in shown), answer,
                                     where)

    def test_try_again_stands_beside_pause_while_a_failed_turn_waits(self):
        """decision: relay-comes-back-v4-0-9: both rows in a running relay; Resume alone in a paused one."""
        for shape in ('pair', 'four'):
            for status, rows in (({'mode': 'running', 'protocol': 4, 'resumable': False, 'retry': ['coder', 'auditor']},
                                  ['Pause relay', 'Try again: coder, auditor']),
                                 ({'mode': 'paused', 'protocol': 4, 'resumable': True, 'retry': ['coder']},
                                  ['Resume relay']),
                                 ({'mode': 'running', 'protocol': 4, 'resumable': False, 'retry': []}, ['Pause relay'])):
                relay = {'shape': shape, 'legacy': False, 'number': 2, 'dir': '/x', 'status': status, 'config': {},
                         'joined': True, 'position': 'bottom', 'notes': False}
                for path in ('relay', '.'):
                    shown = labels(menu.build(path, facts(4, kind='relay' if path == '.' else 'agent', relay=relay)))
                    found = [label for label in shown if label.startswith(('Pause', 'Resume', 'Try again'))]
                    self.assertEqual(found, rows, (shape, status['mode'], path))
                    rows_do = [row.do for row in menu.build(path, facts(4, kind='relay' if path == '.' else 'agent',
                                                                         relay=relay)).rows
                               if getattr(row, 'label', '').startswith('Try again')]
                    self.assertTrue(all(do == 'relay/resume' for do in rows_do), rows_do)

    def test_closing_a_relay_member_offers_its_controls_first(self):
        m = menu.build('close', EveryPath.SCENARIOS['pair member'])
        self.assertEqual(labels(m)[:2], ['Relay 1 controls', 'Close anyway'])
        self.assertTrue(m.ask and m.destructive)
        self.assertEqual(labels(menu.build('close', facts()))[0], 'Close pane')


class RelayFolders(unittest.TestCase):
    """The relay's shape comes from its config (the shared contract), not from the folder's name; a chains/ folder
    is a legacy four-agent relay. The controls call the same agent-pair commands for both shapes."""
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix='menu-relays-'))

    def tearDown(self):
        import shutil
        shutil.rmtree(self.tmp, ignore_errors=True)

    def folder(self, parent, name, config, status):
        path = self.tmp / parent / name
        path.mkdir(parents=True)
        (path / 'config.json').write_text(json.dumps(config))
        (path / 'status.json').write_text(json.dumps(status))
        return path

    def test_shape_from_config_and_legacy_chain_folders_translated(self):
        pair = menu.relay_facts(self.folder('pairs', 'p', {'number': 1, 'joined': True}, {'mode': 'running'}))
        self.assertEqual((pair['shape'], pair['legacy'], pair['number']), ('pair', False, 1))
        four = menu.relay_facts(self.folder('pairs', 'f', {'shape': 'four', 'number': 3, 'joined': True,
                                                           'order': ['orchestrator', 'researcher', 'auditor', 'coder']},
                                            {'mode': 'paused', 'question': {'text': 'Which GPU?'}}))
        self.assertEqual((four['shape'], four['legacy'], four['number']), ('four', False, 3))
        self.assertEqual(menu.question_text(four['status']), 'Which GPU?')
        legacy = menu.relay_facts(self.folder('chains', 'c', {'members': {'top': {'pane': '%1'}}},
                                              {'mode': 'running', 'paused': True, 'question': 'Plain text?'}))
        self.assertEqual((legacy['shape'], legacy['legacy'], legacy['joined']), ('four', True, True))
        self.assertEqual(legacy['status']['mode'], 'paused')  # agent-chain's 'paused' flag reads as the contract's mode.
        self.assertEqual(menu.question_text(legacy['status']), 'Plain text?')
        self.assertEqual(menu.question_text({'question': None}), '')

    def calls(self, relay, what, answer='Use the 3090'):
        made = []

        class Ws:
            @staticmethod
            def run(args, **kwargs):
                return mock.Mock(returncode=0, stdout=answer + '\n')

            markup = staticmethod(lambda text: re.sub(r'[\x00-\x1f\x7f]', ' ', str(text)))  # As the real one.
            themed = staticmethod(lambda: {})
            dialog = staticmethod(lambda *args: None)

        def tool(args, **kwargs):
            args = [str(a) for a in args]
            if '--text-file' in args:
                args.append(Path(args[args.index('--text-file') + 1]).read_text())
            made.append(args)
            return 'status\n'
        with mock.patch.object(menu, 'run_tool', tool):
            menu.relay_action(Ws, {'relay': relay}, what)
        return made

    def test_the_answer_names_the_question_shown_even_when_it_expires_meanwhile(self):
        # Two agents asked; the box shows the first question. It expires while the box is open, so the status then
        # names only the second. Without the shown question's id the relay hands the answer to the other asker (or,
        # with no question open, to the orchestrator).
        first = {'text': 'Which GPU?', 'by': 'auditor', 'id': 3, 'blocking': True}
        second = {'text': 'Which branch?', 'by': 'researcher', 'id': 5, 'blocking': False}
        directory = self.folder('pairs', 'two-askers', {'shape': 'four', 'number': 2},
                                {'mode': 'waiting', 'reason': 'needs you', 'question': first, 'questions': [first, second]})
        relay = menu.relay_facts(directory)
        shown, made = [], []

        class Ws:
            @staticmethod
            def run(args, **kwargs):
                shown.append(next(a for a in args if a.startswith('--text=')))
                (directory / 'status.json').write_text(json.dumps({'mode': 'running', 'question': second,
                                                                    'questions': [second]}))
                return mock.Mock(returncode=0, stdout='The 3090\n')

            markup = staticmethod(lambda text: re.sub(r'[\x00-\x1f\x7f]', ' ', str(text)))  # As the real one.
            themed = staticmethod(lambda: {})

        def tool(args, **kwargs):
            args = [str(a) for a in args]
            made.append(args + [Path(args[args.index('--text-file') + 1]).read_text()])
            return ''
        with mock.patch.object(menu, 'run_tool', tool):
            menu.relay_action(Ws, {'relay': relay}, 'answer')
            self.assertIn('Which GPU?', shown[0])
            self.assertEqual(len(made), 1)
            self.assertEqual(made[0][:5], [str(menu.PAIR_BIN), 'control', str(directory), 'answer', '--text-file'])
            self.assertEqual(made[0][6:], ['--question', '3', 'The 3090'])
            # An id of 0 is an id; a status that names none (a pair, four agents under version 2) sends no --question.
            for question, expected in (({'text': 'Q?', 'id': 0}, ['--question', '0']), ({'text': 'Q?'}, []),
                                       ({'text': 'Q?', 'id': True}, [])):
                made.clear()
                (directory / 'status.json').write_text(json.dumps({'mode': 'running', 'question': question}))
                menu.relay_action(Ws, {'relay': menu.relay_facts(directory)}, 'answer')
                self.assertEqual(made[0][6:-1], expected, question)

    def test_both_shapes_call_the_same_agent_pair_commands(self):
        p, c = str(menu.PAIR_BIN), str(menu.CHAIN_BIN)
        for name in ('pair', 'four'):
            directory = self.folder('pairs', name, {'shape': name, 'number': 1}, {'mode': 'running',
                                                                                  'question': {'text': 'Q?'}})
            relay = menu.relay_facts(directory)
            for what in ('pause', 'resume', 'end', 'status'):
                self.assertEqual(self.calls(relay, what), [[p, what, str(directory)]], (name, what))
            answer = self.calls(relay, 'answer')
            self.assertEqual(answer[0][:4], [p, 'control', str(directory), 'answer'])
            self.assertEqual(answer[0][-1], 'Use the 3090')
        legacy = menu.relay_facts(self.folder('chains', 'c', {'members': {}}, {'mode': 'running', 'question': 'Q?'}))
        for what in ('pause', 'resume', 'end', 'status'):
            self.assertEqual(self.calls(legacy, what), [[c, what, legacy['dir']]], what)
        self.assertEqual(self.calls(legacy, 'answer'), [[c, 'answer', legacy['dir'], 'Use the 3090']])

    def long_question_folder(self, name):
        question = 'Context. ' * 300 + '\nLAST LINE: keep the archived rows?'
        directory = self.folder('pairs', name, {'shape': 'four', 'number': 2},
                                {'mode': 'running', 'question': {'text': question, 'by': 'auditor', 'id': 4}})
        return question, menu.relay_facts(directory)

    def answering(self, relay, read_code=0, own=None):
        """relay_action('answer') with zenity stand-ins (and the own dialog, when given): [(args, input)], answers."""
        seen, made = [], []

        class Ws:
            @staticmethod
            def run(args, **kwargs):
                seen.append((args, kwargs.get('input')))
                code = read_code if '--text-info' in args else 0
                return mock.Mock(returncode=code, stdout='' if '--text-info' in args else 'Keep them\n')

            markup = staticmethod(lambda text: re.sub(r'[\x00-\x1f\x7f]', ' ', str(text)))
            themed = staticmethod(lambda: {})
        if own:
            Ws.own_dialog = staticmethod(own)

        def tool(args, **kwargs):
            args = [str(a) for a in args]
            made.append(Path(args[args.index('--text-file') + 1]).read_text())
            return ''
        with mock.patch.object(menu, 'run_tool', tool):
            menu.relay_action(Ws, {'relay': relay}, 'answer')
        return seen, made

    def test_the_own_dialog_gets_the_whole_question_never_cut(self):
        question, relay = self.long_question_folder('own')
        specs = []
        _, made = self.answering(relay, own=lambda spec: (specs.append(spec), (0, 'Keep them'))[1])
        self.assertEqual(specs[0]['question'], question)
        self.assertNotIn('…', json.dumps(specs[0]))
        self.assertNotIn('LAST LINE', specs[0]['text'])       # the question is a part of its own, not the label
        self.assertEqual(made, ['Keep them'])

    def test_without_the_own_dialog_a_long_question_is_read_whole_before_the_answer(self):
        question, relay = self.long_question_folder('fallback')
        seen, made = self.answering(relay)
        self.assertIn('--text-info', seen[0][0])
        self.assertEqual(seen[0][1], question)                # the whole question, as text that scrolls
        self.assertIn('--forms', seen[1][0])
        self.assertNotIn('LAST LINE', ' '.join(seen[1][0]))   # no cut copy in the label
        self.assertEqual(made, ['Keep them'])

    def test_no_answer_is_collected_when_the_long_question_was_not_shown(self):
        _, relay = self.long_question_folder('declined')
        seen, made = self.answering(relay, read_code=1)        # the reading window closed, or zenity could not run
        self.assertEqual([args for args, _ in seen if '--forms' in args], [])
        self.assertEqual(made, [])

    def test_the_answer_box_names_who_asked_and_wraps_the_question(self):
        # The box used to say not who asked, and one long paragraph made it as wide as the screen.
        long = ('I cannot send to the coder directly. ' * 12).strip() + '\n\nResult so far:\n- Round 1 and round 2: ' \
            + 'both confirmed. ' * 10 + '\n- Round 4: not delivered.'
        directory = self.folder('pairs', 'ask', {'shape': 'four', 'number': 2, 'roles': {
            'orchestrator': {'name': 'Agent 1'}, 'auditor': {'name': 'Agent 3'}}},
            {'mode': 'running', 'question': {'text': long, 'asked': 1796890647.9}})
        relay = menu.relay_facts(directory)
        self.assertEqual(menu.question_from(relay)[:2], ('orchestrator', 'Agent 1'))
        seen = []

        class Ws:
            @staticmethod
            def run(args, **kwargs):
                seen.append(args)
                return mock.Mock(returncode=1, stdout='')

            markup = staticmethod(lambda text: re.sub(r'[\x00-\x1f\x7f]', ' ', str(text)))  # As the real one.
            themed = staticmethod(lambda: {})

        menu.relay_action(Ws, {'relay': relay}, 'answer')
        shown = next(a for a in seen[0] if a.startswith('--text='))[len('--text='):]
        head, body = shown.split('\n\n', 1)
        self.assertIn('Orchestrator · Agent 1', head)
        self.assertIn('asks you', head)
        # One palette: the time first and blue, who in its role's colour, the words pure white.
        self.assertLess(head.index(menu.TIME_COLOUR), head.index(menu.ROLE_COLOURS['orchestrator']))
        self.assertIn(menu.TEXT_COLOUR, body)
        self.assertNotIn(menu.SIDE_COLOUR, body)   # The question is never grey; the line saying which relay is.
        self.assertIn('Relay 2', head)
        self.assertIn('The orchestrator asks', next(a for a in seen[0] if a.startswith('--title=')))
        plain = re.sub(r'<[^>]+>', '', body)
        self.assertLessEqual(max(len(line) for line in plain.splitlines()), 88)
        self.assertIn('\n- Round 4: not delivered.', plain)  # A list keeps its lines.
        # A question another member asked (the status names it in 'by') is headed with that member.
        relay['status']['question']['by'] = 'auditor'
        self.assertEqual(menu.question_from(relay)[:2], ('auditor', 'Agent 3'))
        # A relay that waits for the human says so, in the same heading.
        relay['status'].update(mode='waiting', reason='needs you')
        seen.clear()
        menu.relay_action(Ws, {'relay': relay}, 'answer')
        stuck = next(a for a in seen[0] if a.startswith('--text='))
        self.assertIn('cannot go on without you', stuck.split('\n\n', 1)[0])
        self.assertIn(menu.ROLE_COLOURS['auditor'], stuck)
        self.assertEqual(menu.wrapped('one\n\ntwo'), 'one\n\ntwo')

    def test_notes_open_in_a_box_newest_first_with_who_and_when_in_colour(self):
        # The text file had to be read carefully for who said what and when.
        directory = self.folder('pairs', 'notes', {'shape': 'four', 'number': 2, 'roles': {
            'auditor': {'name': 'Agent 3'}, 'coder': {'name': 'Agent 4'}}}, {'mode': 'running'})
        (directory / 'notes.md').write_text(
            '- 2026-12-09 23:10 · Coder: tests are slow\n'
            '- 2026-12-10 13:46 · Auditor: The coder and I are stuck in a hold loop.\n  - no files changed\n')
        notes = menu.read_notes(directory / 'notes.md')
        self.assertEqual([(n['who'], n['time']) for n in notes], [('Coder', '23:10'), ('Auditor', '13:46')])
        self.assertEqual(notes[1]['text'], 'The coder and I are stuck in a hold loop.\n- no files changed')
        relay = menu.relay_facts(directory)
        seen, opened = [], []

        class Ws:
            @staticmethod
            def run(args, **kwargs):
                seen.append((args, kwargs))
                return mock.Mock(returncode=1, stdout='')

            markup = staticmethod(lambda text: html.escape(re.sub(r'[\x00-\x1f\x7f]', ' ', str(text))))  # As the real one.
            themed = staticmethod(lambda: {})
            spawn = staticmethod(lambda args, **kwargs: opened.append(args))

        menu.relay_action(Ws, {'relay': relay}, 'read/notes')
        self.assertEqual(opened, [])  # A box, not the text editor.
        args, kwargs = seen[0]
        self.assertIn('--text-info', args)   # Without the own dialog: zenity's box that scrolls, plain text.
        self.assertIn('--title=Relay 2 · Notes for you (2)', args)
        self.assertNotIn('<span', kwargs['input'])
        self.assertLess(kwargs['input'].index('Auditor · Agent 3'), kwargs['input'].index('Coder · Agent 4'))  # Newest first.
        self.assertNotIn('file', ' '.join(args).lower())

        boxes = []
        Ws.own_dialog = staticmethod(lambda spec: boxes.append(spec) or (0, ''))
        menu.relay_action(Ws, {'relay': relay}, 'read/notes')
        spec = boxes[0]
        shown = spec['read']
        self.assertEqual((spec['ok'], spec['cancel'], 'rows' in spec), ('Close', None, False))   # Close, nothing else.
        self.assertIn(menu.ROLE_COLOURS['auditor'], shown)
        self.assertIn(menu.ROLE_COLOURS['coder'], shown)
        self.assertIn(menu.TIME_COLOUR, shown)  # Times are blue, as on the relay strip.
        self.assertNotIn(menu.SIDE_COLOUR, shown)
        self.assertIn('09 Dec 23:10', shown)
        self.assertIn('10 Dec 13:46', shown)

        # Every note, however many and however long, its lines and indentation as written.
        long = 'first line\n\n    four spaces in\n  - a list\n' + 'word ' * 500
        (directory / 'notes.md').write_text(''.join(
            f'- 2026-12-10 10:{n % 60:02d} · Coder: note {n}\n' for n in range(200))
            + '- 2026-12-10 14:00 · Coder: ' + long.replace('\n', '\n  ') + '\n')
        self.assertEqual(menu.read_notes(directory / 'notes.md')[-1]['text'], long.rstrip())
        menu.relay_action(Ws, {'relay': relay}, 'read/notes')
        shown = html.unescape(re.sub(r'<[^>]*>', '', boxes[-1]['read']))
        self.assertIn('Notes for you (201)', boxes[-1]['window_title'])
        self.assertIn('note 0', shown.split('\n\n')[-1])
        self.assertIn('first line\n\n    four spaces in\n  - a list\n' + 'word ' * 499 + 'word', shown)

        # A file that is not a list of notes is shown as it is, in the same box; no editor is opened.
        (directory / 'notes.md').write_text('# By hand\n\nnothing & <nothing>\n')
        menu.relay_action(Ws, {'relay': relay}, 'read/notes')
        self.assertEqual(html.unescape(re.sub(r'<[^>]*>', '', boxes[-1]['read'])), '# By hand\n\nnothing & <nothing>')
        self.assertEqual(boxes[-1]['window_title'], 'Relay 2 · Notes for you')
        (directory / 'notes.md').unlink()
        menu.notes_box(Ws, relay)
        self.assertIn('cannot be read', boxes[-1]['read'])
        self.assertEqual(opened, [])

        # The workspace comes first in the heading, when it can be read (decision: notes-and-questions-are-read-whole).
        Ws.tmux = staticmethod(lambda *args, **kwargs: mock.Mock(stdout='Workspace 3\n'))
        (directory / 'config.json').write_text(json.dumps({'shape': 'four', 'number': 2, 'relay_pane': '%9'}))
        there = menu.relay_facts(directory)
        (directory / 'notes.md').write_text('- 2026-12-10 13:46 · Coder: done\n')
        menu.notes_box(Ws, there)
        self.assertEqual(boxes[-1]['window_title'], 'Workspace 3 · Relay 2 · Notes for you (1)')
        menu.questions_box(Ws, dict(there, record=[]))
        self.assertEqual(boxes[-1]['window_title'], 'Workspace 3 · Relay 2 · Questions (0)')

    def test_system_usage_and_agent_jobs_open_as_tabs_of_the_workspace(self):
        calls = []
        ws = mock.Mock()
        ws.resources = lambda pane, what: calls.append((pane, what))
        with mock.patch.object(menu, 'gather', lambda *a, **k: {'pane': '%7'}):
            menu.do(ws, '%7', 'c,1,1', 'usage')
            menu.do(ws, '%7', 'c,1,1', 'jobs')
        self.assertEqual(calls, [('%7', 'usage'), ('%7', 'jobs')])
        ws.spawn.assert_not_called()  # No window of its own on top of the agents.

    def test_starting_four_or_three_agents_joins_them_through_agent_pair(self):
        made = []
        f = facts(4)
        with mock.patch.object(menu, 'run_tool', lambda args, **kw: made.append([str(a) for a in args])), \
                mock.patch.object(menu, 'task_box', lambda ws, name, lines, draft='', back=False: made.append([name])
                                  or ('start', 'Do the thing')):
            menu.start_relay(None, f, 'four', ['%4', '%2', '%1', '%3'])
            menu.start_relay(None, f, 'pair', ['%1', 'n~codex~gpt-5.6-luna~low'])
            menu.start_relay(None, f, 'three', ['%2', '%3', '%1'])
        self.assertEqual(made[0], ['Four agents'])
        self.assertEqual(made[1], [str(menu.PAIR_BIN), 'join', '--task', 'Do the thing', '--orchestrator-pane', '%4',
                                   '--researcher-pane', '%2', '--auditor-pane', '%1', '--coder-pane', '%3'])
        self.assertEqual(made[2], ['Pair'])
        self.assertEqual(made[3], [str(menu.PAIR_BIN), 'join', '--task', 'Do the thing', '--orchestrator-pane', '%1',
                                   '--coder', 'codex:gpt-5.6-luna:low'])
        self.assertEqual(made[4], ['Three agents'])
        self.assertEqual(made[5], [str(menu.PAIR_BIN), 'join', '--task', 'Do the thing', '--shape', 'three',
                                   '--orchestrator-pane', '%2', '--researcher-pane', '%3', '--coder-pane', '%1'])


    def test_the_task_box_is_its_heading_its_roles_and_one_field_for_every_shape(self):
        """decision: every-box-follows-the-answer-box: no sentence, no label over the one field; "Optional" sits in the
        empty box, a screen reader is told so, and the zenity fallback names its field the same."""
        shown = []

        class Ws:
            markup_lines = markup = staticmethod(lambda text: text)

            @staticmethod
            def own_dialog(spec):
                shown.append(spec)
                return 1, json.dumps({'action': 'cancel', 'fields': ['']})

        def form(ws, title, text, fields, ok, **kwargs):
            shown.append((title, fields))
            return None
        started = mock.patch.object(menu, 'run_tool', lambda args, **kw: self.fail('Cancel starts nothing'))
        tokens = {'four': ['%4', '%2', '%1', '%3'], 'pair': ['%1', 'n~codex~gpt-5.6-luna~low'],
                  'three': ['%2', '%3', '%1']}
        with started, mock.patch.object(menu, 'form', form):
            for shape, chosen in tokens.items():
                menu.start_relay(Ws, facts(4), shape, chosen)
                if menu.PALETTE:
                    spec = shown.pop()
                    self.assertEqual((spec['heading'], len(spec['facts']), spec['ok'], spec['extra']),
                                     ('Task', len(chosen), 'Start', []), shape)
                    self.assertEqual(spec['fields'], [{'multiline': True, 'height': 92, 'name': 'Task (optional)',
                                                       'placeholder': 'Optional', 'text': ''}])
                    self.assertNotIn('label', json.dumps(spec['fields']))
            with mock.patch.object(menu, 'PALETTE', None):
                for shape, chosen in tokens.items():
                    menu.start_relay(Ws, facts(4), shape, chosen)
        self.assertEqual(shown, [(name + ' · Task', ['Task (optional)']) for name in ('Four agents', 'Pair', 'Three agents')])


class StepWords(unittest.TestCase):
    """The lines above a step's rows (decision: plain-and-true-views). New in v4.1.3: the first step said its own title a
    second time, and a relay's release was a row that could not be chosen, listed among the absent choices."""

    def walk(self, path, given, answers):
        """menu.dialogs() from path with these facts; each step's (title, text) as the dialog was given them."""
        shown, answers = [], list(answers)

        class Ws:
            markup = staticmethod(lambda text: str(text))
            grey = staticmethod(lambda text: str(text))

            @staticmethod
            def choose(title, rows, **kwargs):
                shown.append((title, kwargs.get('text', ''), [label for _, label in rows]))
                return answers.pop(0) if answers else None
        with mock.patch.object(menu, 'gather', lambda ws, pane, models=False: dict(given)):
            menu.dialogs(Ws, '%1', 'c,1,1', path)
        return shown

    def test_the_first_step_does_not_say_its_title_again(self):
        for path in ('pairing', 'pairing/four', 'agents'):
            with self.subTest(path=path):
                title, text, _ = self.walk(path, facts(4), [])[0]
                self.assertNotIn(title, text.split('\n'))
                self.assertFalse(text.startswith('\n'))

    def test_a_deeper_step_shows_the_path_from_the_menus_own_trail(self):
        shown = self.walk('pairing', facts(4), ['2'])   # Pair four agents
        self.assertEqual(shown[0][2][2], 'Pair four agents')
        title, text, _ = shown[1]
        self.assertEqual(title, 'Four agents · Orchestrator')
        self.assertEqual(text.split('\n')[0], 'Four agents / Orchestrator')   # the team and the step, once

    def test_a_relays_release_is_status_information_not_a_line_of_its_controls(self):
        relay = {'shape': 'four', 'legacy': False, 'number': 2, 'dir': '/x', 'config': {}, 'joined': True,
                 'position': 'bottom', 'notes': False, 'status': {'mode': 'running', 'release': 'v4.1.1'}}
        given = facts(4, relay=relay)
        built = menu.build('relay', given)
        self.assertNotIn('On release v4.1.1', labels(built))
        self.assertIsNone(built.info)
        self.assertNotIn('release', self.walk('relay', given, [])[0][1])
        shown = []

        class Ws:
            markup = staticmethod(str)
            own_dialog = staticmethod(lambda spec: (shown.append(spec), (0, ''))[1])
        with mock.patch.object(menu, 'run_tool', lambda args: 'Relay: running.\ncoder: holds nothing'):
            menu.relay_action(Ws, {'relay': relay}, 'status')
        last = re.sub(r'<[^>]*>', '', shown[0]['read']).split('\n')[-1]
        self.assertEqual(last, 'On release v4.1.1')

    def waiting_relay(self, waiting):
        return {'shape': 'three', 'legacy': False, 'number': 2, 'dir': '/x', 'config': {}, 'joined': True,
                'position': 'bottom', 'notes': False,
                'status': {'mode': 'running', 'release': 'v4.1.7', 'mail_waiting': waiting}}

    def test_mail_that_waits_is_said_per_member_with_its_reason_and_never_its_text(self):
        """decision: mail-that-waits-is-shown."""
        waiting = {'orchestrator': {'queued': 1, 'paused': 0, 'attempted': 0, 'kinds': {'reply': 1},
                                    'why': 'your turn in progress'},
                   'coder': {'queued': 3, 'paused': 3, 'attempted': 0, 'kinds': {'request': 1, 'fyi': 2},
                             'why': 'paused until Resume'},
                   'researcher': {'queued': 0, 'paused': 0, 'attempted': 1, 'kinds': {}, 'why': 'being typed'}}
        given = facts(4, relay=self.waiting_relay(waiting))
        built = menu.build('relay', given)
        self.assertEqual(built.info.split('\n'), [
            '1 reply waiting for the orchestrator · your turn in progress',
            '3 messages waiting for the coder · paused until Resume',
            '1 message typed to the researcher, its turn not started yet'])
        _, text, rows = self.walk('relay', given, [])[0]
        self.assertIn('3 messages waiting for the coder · paused until Resume', text.split('\n'))
        self.assertFalse(any('waiting for the' in row for row in rows))

    def test_typing_that_waits_or_is_held_shows_first_with_its_way_out_by_hand(self):
        """decision: the-relay-does-not-type-over-a-draft. Action first, whatever the mail count; each way out bound
        to what the menu shows."""
        relay = self.waiting_relay({})
        relay['status']['typing'] = {
            'coder': {'state': 'held', 'reason': 'the label changed', 'since': 1.0, 'bound': 'held:d7'},
            'researcher': {'state': 'waiting', 'reason': 'the input box is not empty', 'since': 1.0, 'bound': 'mail:3,4'},
            'orchestrator': {'state': 'waiting', 'reason': 'checking', 'since': 1.0, 'bound': ''}}
        built = menu.build('relay', facts(4, relay=relay))
        self.assertEqual(built.info.split('\n'), [
            "Check the coder's input: the relay did not press Enter · the label changed",
            "Clear or send the researcher's input: the relay waits to type · the input box is not empty",
            "Clear or send the orchestrator's input: the relay waits to type · checking"])
        rows = {row.label: row.do for row in built.all_rows() if getattr(row, 'do', None)}
        self.assertEqual(rows["I discarded the paste in the coder's input"], 'relay/discarded/coder/held:d7')
        self.assertEqual(rows["Paste once into the researcher's input for me to check"],
                         'relay/paste-once/researcher/mail:3,4')
        self.assertFalse(any('orchestrator' in label for label in rows))   # nothing bound: no way out offered
        relay['status']['mode'] = 'stopped'
        self.assertFalse(any('paste' in row.label for row in menu.build('relay', facts(4, relay=relay)).all_rows()
                             if row is not menu.SEP))

    def test_a_relay_that_writes_no_waiting_mail_or_a_broken_one_shows_no_line_about_it(self):
        for waiting in (None, {}, {'coder': 'three'}, {'coder': {'queued': 0, 'attempted': 0}}):
            with self.subTest(waiting=waiting):
                built = menu.build('relay', facts(4, relay=self.waiting_relay(waiting)))
                self.assertIsNone(built.info)

    def test_a_relay_with_no_release_says_nothing_of_one(self):
        relay = {'shape': 'four', 'legacy': False, 'number': 2, 'dir': '/x', 'config': {}, 'joined': True,
                 'position': 'bottom', 'notes': False, 'status': {'mode': 'running'}}
        built = menu.build('relay', facts(4, relay=relay))
        self.assertIsNone(built.info)
        self.assertNotIn('release', self.walk('relay', facts(4, relay=relay), [])[0][1])


class AgentsToldApart(unittest.TestCase):
    """decision: every-box-follows-the-answer-box: two agents with one name, or with long names that begin alike, are
    offered with where each sits; a name that stands alone gets no place."""

    @staticmethod
    def agent(pane, name, window=1, left=0, top=0):
        return {'pane': pane, 'name': name, 'window': f'@{window}', 'at': (window, left, top)}

    def test_equal_names_are_told_apart_by_where_they_sit(self):
        one, two, other = (self.agent('%1', 'Reviewer'), self.agent('%2', 'Reviewer', top=20),
                           self.agent('%3', 'Agent 3', left=80))
        self.assertEqual(menu.places([one, two, other]), {'%1': 'Top left', '%2': 'Bottom left'})

    def test_long_names_that_begin_alike_count_as_equal_and_say_the_window(self):
        start = 'a' * menu.LONG_NAME
        found = menu.places([self.agent('%1', start + ' first'), self.agent('%2', start + ' second', window=2)])
        self.assertEqual(sorted(found), ['%1', '%2'])
        self.assertIn('Window 2', found['%2'])


class DrawnMenu(unittest.TestCase):
    """The README's drawing of the pairing walk (docs/media/workspace.svg, drawn by make_demos.py) shows the rows the
    real menu offers in the same situation, and the path of each step as menu.dialogs() writes it. Corrected in v4.1.3:
    the drawing had no Pair three agents, said the first heading twice and dropped the orchestrator from the auditor's
    path (decision: plain-and-true-views)."""
    SVG = Path(__file__).resolve().parents[2] / 'docs/media/workspace.svg'

    def test_the_drawn_pairing_rows_are_the_real_ones(self):
        drawn = re.sub(r'<[^>]+>', '\n', self.SVG.read_text())
        real = [label for label in labels(menu.build('pairing', facts(4))) if label != 'Back']
        order = [drawn.index(label) for label in real]
        self.assertEqual(order, sorted(order), real)

    def test_each_drawn_step_says_its_heading_once_and_has_one_way_out(self):
        text = re.sub(r'\s+', ' ', re.sub(r'<[^>]+>', ' ', self.SVG.read_text()))
        for role in ('Orchestrator', 'Researcher', 'Auditor'):
            self.assertEqual(text.count(f'Four agents / {role}'), 1, role)
        self.assertNotIn('Pairing agents Pairing agents', text)
        self.assertNotIn('Cancel Choose Back', text)
        self.assertEqual((text.count('Cancel Choose'), text.count('Back Choose')), (1, 3))


class RelayStripFirstList(unittest.TestCase):
    """Right-click on a relay strip shows only relay things, the PC row in one place, and the
    rest under Others (as dialog steps)."""
    RELAY = {'kind': 'pair', 'number': 1, 'dir': '/x', 'status': {'mode': 'running'}, 'config': {}, 'joined': True,
             'position': 'bottom', 'notes': False}

    def strip(self, **status):
        relay = dict(self.RELAY, status=dict({'mode': 'running'}, **status))
        return relay

    def test_only_relay_rows_in_one_list(self):
        m = menu.build('.', facts(kind='relay', relay=self.strip()))
        self.assertEqual(m.title, 'Relay 1')
        self.assertEqual(labels(m), ['Pause relay', 'Position', 'Relay log', 'Conversation',
                                     'Shut down the PC when relays finish', 'Unpair relay'])
        for gone in ('Open', 'Paste', 'Copy everything', 'Agents', 'Split', 'Status', 'Others'):
            self.assertNotIn(gone, labels(m))
        self.assertEqual(row(m, 'Unpair relay').do, 'relay/end')  # Unpair keeps the chats: no confirm step.

    def test_the_pc_row_says_what_a_click_does_in_every_state(self):
        on = menu.build('.', facts(kind='relay', relay=self.strip(), power={'on': True, 'due': None}))
        self.assertEqual(row(on, 'Keep PC on when relays finish').do, 'power/off')
        due = menu.build('.', facts(kind='relay', relay=self.strip(), power={'on': True, 'due': 2_000_000_000}))
        cancel = [r for r in due.rows if r is not menu.SEP and r.label.startswith('Cancel PC shutdown (')]
        self.assertEqual(cancel[0].do, 'power/off')
        off = menu.build('.', facts(kind='relay', relay=self.strip()))
        self.assertEqual(row(off, 'Shut down the PC when relays finish').do, 'power/on')

    def test_questions_and_notes_come_first_with_a_count_then_resume(self):
        relay = dict(self.strip(mode='paused', question={'text': 'Which GPU?'}), notes=True, notes_count=3)
        paused = menu.build('.', facts(kind='relay', relay=relay))
        self.assertEqual(labels(paused)[:3], ['Question for you (1) · from the orchestrator', 'Notes for you (3)', 'Resume relay'])
        self.assertEqual(row(paused, 'Question for you (1) · from the orchestrator').do, 'relay/answer')
        self.assertEqual(row(paused, 'Notes for you (3)').do, 'relay/read/notes')
        done = menu.build('.', facts(kind='relay', relay=self.strip(mode='stopped')))
        self.assertIn('Close relay strip', labels(done))
        self.assertNotIn('Unpair relay', labels(done))
        launched = menu.build('.', facts(kind='relay', relay=dict(self.strip(), joined=False)))
        self.assertIn('End relay', labels(launched))

    def test_others_holds_every_other_group_and_back_returns_to_the_strip_list(self):
        m = menu.build('others', facts(kind='relay', relay=self.strip()))
        self.assertEqual(labels(m), ['Agents', 'Pairing agents', 'Split', 'Window view', 'Output', 'Files',
                                     'Resources', 'Workspace', 'Back'])
        self.assertEqual(m.back, '.')

    def test_agent_panes_keep_the_full_first_list(self):
        self.assertIn('Copy everything', labels(menu.build('.', facts(relay=self.strip()))))



class QuestionsByNumber(unittest.TestCase):
    """Revision 4 of version 4's rules (decision: rules-revision-4): the real count of open questions, a step to choose
    among several, the answer box on the chosen number (checked again as it applies), the record of every question
    (Questions (n)) and a stopped strip read through its record link. Relays whose questions have no numbers (a pair
    under the older rules, four agents under version 2) keep their one manual answer."""
    setUp, tearDown, folder, calls = RelayFolders.setUp, RelayFolders.tearDown, RelayFolders.folder, RelayFolders.calls
    ASKED = [{'id': 2, 'by': 'coder', 'text': 'Which branch?', 'blocking': False, 'asked': 1},
             {'id': 5, 'by': 'auditor', 'text': 'Which GPU?', 'blocking': True, 'asked': 2},
             {'id': 7, 'by': 'researcher', 'text': 'Which year?', 'blocking': False, 'asked': 3}]

    def relay(self, questions, rules=4, **more):
        status = {'mode': 'running', 'protocol': 4, 'questions': questions, 'question': (questions or [None])[0]}
        if rules:
            status['v4_rules'] = rules
        return dict({'shape': 'four', 'legacy': False, 'number': 2, 'dir': '/x', 'status': status, 'config': {},
                     'joined': True, 'position': 'bottom', 'notes': False}, **more)

    def test_several_open_questions_give_the_real_count_and_a_choice_blocking_first(self):
        relay = self.relay(self.ASKED)
        for path, kind in (('.', 'relay'), ('relay', 'agent')):
            shown = menu.build(path, facts(kind=kind, relay=relay))
            self.assertEqual(row(shown, 'Questions for you (3)').go, 'relay/choose', path)
        choose = menu.build('relay/choose', facts(kind='relay', relay=relay))
        self.assertEqual([(r.label, r.do) for r in choose.rows],
                         [('Q5 · from the auditor · it cannot go on', 'relay/answer/5'),
                          ('Q2 · from the coder', 'relay/answer/2'), ('Q7 · from the researcher', 'relay/answer/7')])

    def test_one_open_question_opens_the_box_on_its_number(self):
        relay = self.relay(self.ASKED[:1])
        self.assertEqual(row(menu.build('.', facts(kind='relay', relay=relay)), 'Question for you (1) · from the coder').do,
                         'relay/answer/2')
        self.assertEqual(row(menu.build('relay', facts(relay=relay)), "Answer the coder's question").do, 'relay/answer/2')

    def test_questions_without_numbers_keep_the_one_manual_answer(self):
        legacy_pair = self.relay([], rules=None, shape='pair')
        legacy_pair['status']['question'] = {'text': 'Which GPU?', 'by': 'coder'}
        four_v2 = self.relay([{'text': 'Which GPU?', 'by': 'auditor'}], rules=None)
        for relay in (legacy_pair, four_v2):
            self.assertEqual([r.do for r in menu.build('.', facts(kind='relay', relay=relay)).rows
                              if r is not menu.SEP and r.label.startswith('Question for you')], ['relay/answer'])

    def test_four_agents_under_version_3_are_numbered_too(self):
        relay = self.relay(self.ASKED[:2], rules=None)    # version 3 lists its questions by number, without a record
        self.assertEqual(row(menu.build('.', facts(kind='relay', relay=relay)), 'Questions for you (2)').go, 'relay/choose')
        self.assertNotIn('--expect-open', ' '.join(' '.join(c) for c in self.calls(relay, 'answer/5')))

    def test_the_chosen_number_is_sent_and_checked_again_as_it_applies(self):
        made = self.calls(self.relay(self.ASKED), 'answer/7')
        sent = next(c for c in made if 'answer' in c)
        self.assertEqual(sent[sent.index('--question') + 1], '7')
        self.assertIn('--expect-open', sent)

    def test_a_number_no_longer_open_sends_nothing(self):
        shown = []

        class Ws:
            dialog = staticmethod(lambda *args: shown.append(args))
        with mock.patch.object(menu, 'run_tool', lambda *a, **k: self.fail('nothing may be sent')):
            menu.relay_action(Ws, {'relay': self.relay(self.ASKED[:1])}, 'answer/5')
        self.assertEqual(shown[0][2], 'Relay 2 · Q5 closed\nNothing was sent.')

    def test_the_record_gives_questions_n_also_after_the_relay_stopped(self):
        record = {'questions': [{'id': 1, 'by': 'coder', 'text': 'Which branch?', 'outcome': 'settled by its asker',
                                 'reason': 'Main, as the plan says.', 'asked': 1},
                                {'id': 2, 'by': 'coder', 'text': 'Which year?', 'outcome': 'timed out', 'asked': 2}]}
        folder = self.folder('pairs', 'r', {'number': 3, 'joined': True, 'relay_pane': '%40'},
                             {'mode': 'stopped', 'v4_rules': 4})
        (folder / 'questions.json').write_text(json.dumps(record))
        relay = menu.relay_facts(folder)
        stopped = menu.build('.', facts(kind='relay', relay=relay))
        self.assertEqual(row(stopped, 'Questions (2)').do, 'relay/questions')
        self.assertIn('Questions (2)', labels(menu.build('relay/read', facts(relay=relay))))

        class Ws:
            markup = staticmethod(lambda text: str(text))
        text = menu.questions_markup(Ws, relay)

        def plain(markup):
            return re.sub(r'<[^>]*>', '', markup)
        self.assertLess(plain(text).index('Q2 · Unanswered'), plain(text).index('Q1 · Settled by the coder'))   # newest first
        self.assertIn('Reason: Main, as the plan says.', text)

        # What became of each, in words and colour, in its heading line.
        kinds = [('answered', False), ('timed out', False), ('open', True), ('settled by its asker', False),
                 ('left open at the end', False), ('something newer', False)]
        each = [{'id': n, 'by': 'coder', 'text': f'Question {n}?', 'outcome': outcome, 'blocking': blocking, 'asked': n,
                 **({'reason': 'As before.'} if outcome == 'settled by its asker' else {})}
                for n, (outcome, blocking) in enumerate(kinds, 1)]
        shown = menu.questions_markup(Ws, dict(relay, record=each)).split('\n\n<span')
        by_number = {int(re.search(r'Q(\d) · ', plain('<span' + block)).group(1)): block for block in shown
                     if re.search(r'Q\d · ', plain('<span' + block))}
        for number, said, colour in ((1, 'Answered', menu.DONE_COLOUR), (2, 'Unanswered', menu.PROBLEM_COLOUR),
                                     (3, 'Waiting for you', menu.PROBLEM_COLOUR),
                                     (4, 'Settled by the coder', menu.TEXT_COLOUR),
                                     (5, 'Left open when the relay ended', menu.TEXT_COLOUR),
                                     (6, 'something newer', menu.TEXT_COLOUR)):
            self.assertIn(f'<span foreground="{colour}"><b>{said}</b></span>', by_number[number], said)
        whole = plain('\n\n<span'.join(shown))
        self.assertIn('Question 2?\n\nThe coder was told to go on by itself.', whole)
        self.assertNotIn('Question 4?\n\nThe coder was told', whole)
        self.assertIn('Waiting for you · it could not go on without you', whole)

        # Settled after its time ran out: still unanswered, then what its asker did (decision: rules-revision-7).
        late = [{'id': 1, 'by': 'coder', 'text': 'Which year?', 'outcome': 'settled by its asker', 'unanswered': True,
                 'reason': 'This year.', 'asked': 1}]
        shown = menu.questions_markup(Ws, dict(relay, record=late))
        self.assertIn(f'<span foreground="{menu.PROBLEM_COLOUR}"><b>Unanswered</b></span>', shown)
        self.assertIn('Which year?\n\nThe coder decided: This year.', plain(shown))
        self.assertNotIn('Settled by', shown)

        # Every question, however many there are, in a box with Close alone.
        many = [{'id': n, 'by': 'coder', 'text': f'Question {n}?\n\n' + 'detail\n' * 20, 'outcome': 'timed out', 'asked': n}
                for n in range(1, 41)]
        boxes = []
        Ws.own_dialog = staticmethod(lambda spec: boxes.append(spec) or (0, ''))
        menu.questions_box(Ws, dict(relay, record=many))
        self.assertEqual((boxes[0]['ok'], boxes[0]['cancel']), ('Close', None))
        self.assertIn('Questions (40)', boxes[0]['window_title'])
        for n in (1, 40):
            self.assertIn(f'Question {n}?', boxes[0]['read'])
        self.assertNotIn('not shown', boxes[0]['read'])

    def test_a_stopped_strip_reads_its_record_through_its_link_and_does_nothing_else(self):
        folder = self.folder('pairs', 'r', {'number': 3, 'joined': True, 'relay_pane': '%40'},
                             {'mode': 'running', 'v4_rules': 4, 'questions': self.ASKED})
        (folder / 'questions.json').write_text(json.dumps({'questions': self.ASKED}))
        me = {'pane_id': '%40', '@relay_record': str(folder), '@pair_dir': ''}
        relay = menu.record_link(me)
        self.assertTrue(relay['record_only'])
        self.assertEqual((relay['status']['mode'], relay['status']['questions']), ('stopped', []))
        shown = labels(menu.build('.', facts(kind='relay', relay=relay)))
        self.assertEqual(shown[0], 'Questions (3)')
        self.assertNotIn('Position', shown)
        self.assertFalse([label for label in shown if label.startswith(('Question for you', 'Questions for you',
                                                                          'Resume', 'Pause'))])
        for what in ('pause', 'resume', 'answer/2', 'strip/top', 'end'):
            with self.assertRaises(ValueError, msg=what):
                menu.relay_action(None, {'relay': relay}, what)
        self.assertIsNone(menu.record_link(dict(me, pane_id='%41')))          # another pane: not its strip
        self.assertIsNone(menu.record_link(dict(me, **{'@pair_dir': '/y'})))  # a live relay's strip reads that relay
        self.assertIsNone(menu.record_link(dict(me, **{'@relay_record': ''})))

class Panes(unittest.TestCase):
    def test_split_asks_the_side_and_move_dims_sides_without_a_neighbour(self):
        self.assertEqual(labels(menu.build('split', facts()))[:4], ['Left', 'Right', 'Up', 'Down'])
        move = menu.build('view/move', facts())
        self.assertEqual([r.dim for r in move.rows], [True, False, True, True])
        self.assertTrue(row(menu.build('view', facts(neighbours={d: None for d in menu.DIRECTIONS})), 'Move pane').dim)

    def test_window_view_names_follow_the_state(self):
        self.assertEqual(labels(menu.build('view', facts(zoomed=True)))[0], 'Restore size')
        self.assertTrue(row(menu.build('view', facts()), 'Switch window').dim)
        self.assertFalse(row(menu.build('view', facts(windows=2)), 'Switch window').dim)

    def test_this_agent_interrupt_only_while_it_works(self):
        self.assertTrue(row(menu.build('agents/this', facts()), 'Interrupt turn').dim)
        self.assertFalse(row(menu.build('agents/this', facts(busy=True)), 'Interrupt turn').dim)
        self.assertTrue(row(menu.build('agents', facts(kind='shell')), 'This agent').dim)


class ModelLists(unittest.TestCase):
    """The relay's model lists come from its own command, `agent-pair models --json`, never from loading its file.
    When the command fails the step says so and shows no list of the menu's own: a plausible fallback list would hide
    that the relay could not be read at all."""
    FIXTURE = {'claude': [['claude-fixture-zeta-9', 'Fixture Zeta 9']],
               'codex': [['gpt-fixture-omega-3', 'Fixture Omega 3'], ['gpt-fixture-omega-4', 'Fixture Omega 4']]}
    REFUSED = 'sys.stderr.write("agent-pair: error: unrecognized arguments: --json\\n")\nsys.exit(2)\n'

    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix='menu-models-'))
        self.addCleanup(shutil.rmtree, self.tmp, ignore_errors=True)

    def provider(self, body):
        """menu.PAIR_BIN pointed at a stand-in agent-pair that runs body (sys and json imported)."""
        script = self.tmp / 'agent-pair'
        script.write_text('#!/usr/bin/env python3\nimport json, sys\n' + body)
        script.chmod(0o755)
        return mock.patch.object(menu, 'PAIR_BIN', script)

    def test_the_lists_are_exactly_what_the_relay_gives(self):
        body = f'assert sys.argv[1:] == ["models", "--json"], sys.argv\nprint(json.dumps({self.FIXTURE!r}))\n'
        with self.provider(body):
            self.assertEqual(menu.model_lists(), self.FIXTURE)

    def test_a_relay_that_cannot_give_them_is_an_error_never_a_list(self):
        cases = {'unknown option': (self.REFUSED, 'unrecognized arguments: --json'),
                 'not JSON': ('print("Codex · GPT")\n', 'not a model list'),
                 'one agent missing': ('print(json.dumps({"claude": []}))\n', 'not a model list'),
                 'not lists': ('print(json.dumps({"claude": "x", "codex": []}))\n', 'not a model list')}
        for case, (body, words) in cases.items():
            with self.subTest(case), self.provider(body), self.assertRaises(ValueError) as caught:
                menu.model_lists()
            self.assertIn(words, str(caught.exception))
        with mock.patch.object(menu, 'PAIR_BIN', self.tmp / 'no-agent-pair'), self.assertRaises(ValueError) as caught:
            menu.model_lists()
        self.assertIn('could not run', str(caught.exception))

    def test_the_step_shows_the_error_and_no_list_of_its_own(self):
        shown = []

        class Ws:
            @staticmethod
            def records(command, fields, *args):
                found = dict.fromkeys(fields, '')
                found.update({'pane_id': '%1', 'pane_pid': '1', 'pane_current_command': 'claude', 'pane_left': '0',
                              'pane_top': '0', 'pane_width': '80', 'pane_height': '24', 'window_id': '@1',
                              'window_index': '1', 'window_name': 'w', 'window_zoomed_flag': '0', 'session_id': '$1',
                              'session_path': str(Path.home()), 'pane_current_path': str(Path.home()),
                              '@name': 'Agent 1'})
                return [found]

            markup = staticmethod(lambda text: str(text))
            grey = staticmethod(lambda text: str(text))

            @staticmethod
            def choose(title, rows, **kwargs):
                shown.append((title, rows, kwargs.get('text', '')))
                return None

        with self.provider(self.REFUSED):
            gathered = menu.gather(Ws, '%1', models=True)
            menu.dialogs(Ws, '%1', 'c,1,1', 'agents/new')
        self.assertEqual((gathered['models']['claude'], gathered['models']['codex']), ([], []))
        self.assertIn('unrecognized arguments: --json', gathered['models']['error'])
        title, rows, text = shown[0]
        self.assertEqual([label for _, label in rows], ['Claude', 'Codex'])   # the step itself still works
        self.assertIn('Model lists unavailable', text)
        self.assertIn('unrecognized arguments: --json', text)
        for default in ('claude-opus-5-5', 'claude-sonnet-5-5', 'gpt-6-astra', 'Opus 5.5', 'GPT-6-Astra'):
            self.assertNotIn(default, json.dumps(gathered['models']))

    def test_the_menu_never_loads_the_relay_by_path(self):
        source = MODULE.read_text()
        self.assertNotIn('SourceFileLoader', source)
        self.assertNotIn('load_pair', source)
        self.assertEqual(source.count('spec_from_file_location'), 1)   # the palette, beside the menu


class RolesFromTheCatalogue(unittest.TestCase):
    """The menu names roles as the role catalogue does, and keeps no colours of its own (decision: role-catalogue)."""

    class Ws:
        markup = staticmethod(lambda text: re.sub(r'[\x00-\x1f\x7f]', ' ', str(text)))

    def menu_in(self, files):
        """menu.py loaded from a folder of its own holding files: {name: text}, beside it."""
        folder = Path(tempfile.mkdtemp(prefix='menu-alone-'))
        self.addCleanup(shutil.rmtree, folder, ignore_errors=True)
        shutil.copy(MODULE, folder / 'menu.py')
        for name, text in files.items():
            (folder / name).write_text(text)
        loaded = importlib.util.spec_from_file_location('menu_alone', folder / 'menu.py')
        module = importlib.util.module_from_spec(loaded)
        loaded.loader.exec_module(module)
        return module

    def test_role_names_come_from_the_catalogue(self):
        self.assertEqual(menu.SHAPES['four'][0], tuple((r, menu.PALETTE.role(r).name)
                                                       for r in ('orchestrator', 'researcher', 'auditor', 'coder')))
        # Renamed in a scratch copy of the catalogue: every step and heading of the menu follows, with no other edit.
        roles = MODULE.with_name('roles.toml').read_text().replace('name = "Researcher"', 'name = "Scout"')
        renamed = self.menu_in({'palette.py': MODULE.with_name('palette.py').read_text(), 'roles.toml': roles})
        self.assertIn(('researcher', 'Scout'), renamed.SHAPES['four'][0])
        self.assertEqual(renamed.role_name('researcher'), 'Scout')

    def test_without_a_palette_the_menu_writes_no_colour_of_its_own(self):
        alone = self.menu_in({})
        self.assertIsNone(alone.PALETTE)
        head = alone.headed(self.Ws, '17:35', 'orchestrator', 'Orchestrator · Agent 1', 'asks you')
        body = alone.words(self.Ws, 'Which dataset?')
        for shown in (head, body):
            self.assertNotIn('foreground', shown)
            self.assertNotRegex(shown, r'#[0-9a-fA-F]{6}')
        self.assertIn('17:35', head)
        self.assertIn('Orchestrator · Agent 1', head)
        self.assertIn('Which dataset?', body)
        self.assertEqual(alone.SHAPES['pair'][0], (('orchestrator', 'Orchestrator'), ('coder', 'Coder')))


class WatchedAnswer(unittest.TestCase):
    """The answer box of a relay that watches its questions (decision: the-question-banner): one box per question,
    checked again before anything is queued, and a click on a banner bound to its relay and question."""
    setUp, tearDown, folder = RelayFolders.setUp, RelayFolders.tearDown, RelayFolders.folder
    Q1 = {'id': 1, 'by': 'coder', 'text': 'Which branch?', 'blocking': False, 'asked': 1000.0}
    Q2 = {'id': 2, 'by': 'researcher', 'text': 'Which year?', 'blocking': False, 'asked': 1001.0}

    def made(self, name='r', relay_id='relay-a', questions=None, **status):
        questions = [self.Q1] if questions is None else questions
        directory = self.folder('pairs', name, {'id': relay_id, 'number': 2, 'shape': 'pair'},
                                {'mode': 'running', 'protocol': 4, 'v4_rules': 5, 'relay_id': relay_id,
                                 'capabilities': ['watched-questions'], 'questions': questions,
                                 'question': (questions or [None])[0], **status})
        (directory / 'relay.log').write_text('')
        return directory

    def change(self, directory, **status):
        path = directory / 'status.json'
        path.write_text(json.dumps({**json.loads(path.read_text()), **status}))

    def identity(self, directory, question=None, **other):
        question = question or self.Q1
        return {'dir': str(directory), 'relay': json.loads((directory / 'status.json').read_text())['relay_id'],
                'question': question['id'], 'by': question['by'], 'asked': question['asked'], **other}

    def run_box(self, directory, typed='Main', click=None, during=None, fail=False, pane=None, tmux=None):
        """The answer box on a relay folder: typed is what the person types (None: cancels), during what happens while
        it is open. Returns (the dialog specs, agent-pair calls, message boxes)."""
        specs, calls, boxes = [], [], []

        class Ws:
            markup = staticmethod(str)
            dialog = staticmethod(lambda *args: boxes.append(args))

            @staticmethod
            def own_dialog(spec):
                specs.append(spec)
                if spec.get('cancel', '') is None:       # the box that keeps unsent words
                    return 1, ''
                if during:
                    during()
                return (1, '') if typed is None else (0, typed)

        def tool(args, **kwargs):
            args = [str(a) for a in args]
            calls.append(args)
            if fail:
                raise ValueError('that relay is gone')
            return ''
        relay = {**menu.relay_facts(pane or directory), 'number': 2}
        if tmux:
            Ws.tmux = staticmethod(tmux)
        with mock.patch.object(menu, 'run_tool', tool), mock.patch.object(menu, 'gather', lambda *a, **k: {'relay': relay}), \
                mock.patch.dict(os.environ, {'XDG_RUNTIME_DIR': str(self.tmp)}):
            if click is None:
                menu.relay_action(Ws, {'relay': relay}, 'answer/1')
            else:
                menu.answer_click(Ws, '%9', click, '1')
        return specs, calls, boxes

    def test_the_box_watches_its_question_and_says_submitted(self):
        directory = self.made()
        specs, calls, _ = self.run_box(directory)
        self.assertEqual(specs[0]['watch'], {'status': str(directory / 'status.json'),
                                             'record': str(directory / 'questions.json'), 'relay': 'relay-a',
                                             'question': 1, 'by': 'coder', 'asked': 1000.0})
        self.assertNotIn('Send submits', specs[0]['text'])
        self.assertNotIn('deliver', specs[0]['text'])
        self.assertEqual(calls[0][calls[0].index('--question') + 1], '1')
        self.assertIn('--expect-open', calls[0])

    def test_the_box_is_headed_by_who_asks_and_says_which_relay_and_folder(self):
        directory = self.made()
        config = json.loads((directory / 'config.json').read_text())
        config.update(folder=str(menu.HOME) + '/projects/site', relay_pane='%9',
                      roles={'coder': {'name': 'Agent 1'}})
        (directory / 'config.json').write_text(json.dumps(config))
        asked = []

        def tmux(*args, **kwargs):
            asked.append(args)
            return mock.Mock(stdout='Workspace 3\n')
        specs, _, _ = self.run_box(directory, tmux=tmux)
        spec = specs[0]
        plain = lambda markup: re.sub(r'<[^>]+>', '', markup)
        self.assertEqual(plain(spec['title']), f"{menu.when_words(1000.0)}   Coder · Agent 1 asks you")
        self.assertIn(menu.PROBLEM_COLOUR, spec['title'])
        self.assertEqual(spec['window_title'], 'Workspace 3 · Relay 2 · The coder asks')   # the workspace first
        self.assertEqual(plain(spec['text']), 'Workspace 3 · Relay 2\n~/projects/site')
        self.assertIn(menu.SIDE_COLOUR, spec['text'])
        self.assertEqual(asked[0], ('display-message', '-p', '-t', '%9', '#{@workspace_label}'))
        # No label over the one field; a screen reader still has a name for it.
        self.assertEqual(spec['fields'], [{'multiline': True, 'height': 92, 'name': 'Your answer'}])
        self.assertNotIn('height_of_question', spec)
        self.assertNotIn('Your answer', spec['title'] + spec['text'])
        self.assertNotIn('Send submits', json.dumps(spec))
        # A workspace whose label cannot be read leaves the relay alone on its line.
        specs, _, _ = self.run_box(directory)
        self.assertEqual(plain(specs[0]['text']), 'Relay 2\n~/projects/site')

    def test_a_relay_without_the_capability_is_not_watched(self):
        directory = self.made()
        self.change(directory, capabilities=None, v4_rules=4)
        specs, calls, _ = self.run_box(directory, during=lambda: self.change(directory, questions=[], question=None))
        self.assertNotIn('watch', specs[0])
        self.assertIn('--expect-open', calls[0])   # as before: the relay itself refuses a late one

    def test_gone_while_open_the_words_are_shown_again_and_nothing_is_queued(self):
        for how in ({'questions': [], 'question': None}, {'mode': 'stopped'},
                    {'questions': [{**self.Q1, 'asked': 5.0}]}, {'relay_id': 'relay-b'}):
            with self.subTest(how):
                shutil.rmtree(self.tmp)
                directory = self.made()
                specs, calls, _ = self.run_box(directory, during=lambda: self.change(directory, **how))
                if 'relay_id' not in how:
                    self.assertEqual(calls, [])
                    # The draft is there to read and copy, with no field and no button that could send it.
                    self.assertEqual((specs[1]['read'].count('Main'), 'fields' in specs[1], specs[1]['ok'],
                                      specs[1]['cancel']), (1, False, 'Close', None))
                    self.assertEqual(specs[1]['warning'], 'Closing discards this draft.')
                    self.assertEqual(specs[1]['facts'][0], 'Your answer was not sent.')
                    self.assertIn('closed', specs[1]['window_title'])

    def test_a_send_the_relay_does_not_take_keeps_the_words_and_is_not_retried(self):
        directory = self.made()
        specs, calls, _ = self.run_box(directory, fail=True)
        self.assertEqual(len(calls), 1)
        self.assertEqual((specs[1]['read'].count('Main'), 'fields' in specs[1]), (1, False))
        self.assertEqual(specs[1]['window_title'], 'Relay 2 · Answer to Q1 not submitted')
        self.assertEqual(json.dumps(specs[1]).count('that relay is gone'), 1)

    def test_a_click_opens_the_box_for_its_own_question(self):
        directory = self.made(questions=[self.Q1, self.Q2])
        specs, calls, boxes = self.run_box(directory, click=self.identity(directory))
        self.assertEqual(specs[0]['question'], 'Which branch?')
        self.assertEqual((len(calls), boxes), (1, []))

    def test_a_stale_click_opens_nothing_and_leaves_a_line_in_the_log(self):
        other = self.made('other', 'relay-b')   # also has a Q1
        for name, click, change in (
                ('the pane is in another relay', None, None),
                ('another id', {'relay': 'relay-b'}, None),
                ('another asker', {'by': 'auditor'}, None),
                ('asked at another time', {'asked': 2.0}, None),
                ('answered', {}, {'questions': [], 'question': None}),
                ('stopped', {}, {'mode': 'stopped'}),
                ('no capability', {}, {'capabilities': []})):
            with self.subTest(name):
                directory = self.made(name.replace(' ', '-'))
                identity = self.identity(directory, **(click or {}))
                if change:
                    self.change(directory, **change)
                specs, calls, boxes = self.run_box(directory, click=identity, pane=other if click is None else None)
                self.assertEqual((specs, calls, boxes), ([], [], []))
                self.assertIn('A click on a banner opened nothing', (directory / 'relay.log').read_text())

    def test_a_click_on_a_pane_that_has_closed_opens_nothing(self):
        directory = self.made()

        def gone(*args, **kwargs):
            raise ValueError('This pane has closed.')
        with mock.patch.object(menu, 'gather', gone):
            menu.answer_click(mock.Mock(spec=[]), '%9', self.identity(directory), '1')
        self.assertIn('This pane has closed', (directory / 'relay.log').read_text())

    def test_the_click_comes_in_through_the_menu_entry_and_leaves_the_environment(self):
        directory = self.made()
        seen = []
        with mock.patch.dict(os.environ, {menu.CLICKED: json.dumps(self.identity(directory))}), \
                mock.patch.object(menu, 'answer_click', lambda *a: seen.append((a[1:], menu.CLICKED in os.environ))):
            menu.do(None, '%9', ',0,0', 'relay/answer/1')
        self.assertEqual(seen, [(('%9', self.identity(directory), '1'), False)])

    def test_one_box_per_question_also_against_the_unnumbered_action(self):
        directory = self.made()
        with mock.patch.dict(os.environ, {'XDG_RUNTIME_DIR': str(self.tmp)}):
            held = menu.answer_lock('relay-a', 1)
        self.addCleanup(held.close)
        specs, calls, boxes = self.run_box(directory)
        self.assertEqual(([s['heading'] for s in specs], calls, boxes), (['Relay 2 · Q1 is already open'], [], []))
        self.assertNotIn('fields', specs[0])   # nothing to type into: the other box holds the question
        specs, calls, boxes = self.run_box(directory, click=self.identity(directory))
        self.assertEqual((specs, calls, boxes), ([], [], []))
        relay = menu.relay_facts(directory)
        with mock.patch.dict(os.environ, {'XDG_RUNTIME_DIR': str(self.tmp)}), mock.patch.object(menu, 'run_tool'):
            shown = []

            class Ws:
                dialog = staticmethod(lambda *args: shown.append(args))
            menu.relay_action(Ws, {'relay': relay}, 'answer')   # resolves to Q1: the same lock
        self.assertIn('already open', shown[0][2])
        held.close()
        specs, calls, _ = self.run_box(directory)
        self.assertEqual(len(calls), 1)

    def opened_box(self, directory, own=(0, 'Main'), runtime=None, during=None):
        """The box a relay opens by itself, through the menu's entry as the relay starts it: (what the process ends
        with, the dialog specs, agent-pair calls, message boxes, other programs run)."""
        specs, calls, boxes, ran = [], [], [], []

        class Ws:
            markup = staticmethod(str)
            dialog = staticmethod(lambda *args: boxes.append(args))
            run = staticmethod(lambda args, **kwargs: ran.append(args))
            themed = staticmethod(dict)

            @staticmethod
            def own_dialog(spec):
                specs.append(spec)
                if during and spec.get('opened'):
                    during()
                return (1, '') if spec.get('cancel', '') is None else own

        relay = {**menu.relay_facts(directory), 'number': 2}
        identity = json.dumps(self.identity(directory, opened=True))
        with mock.patch.object(menu, 'run_tool', lambda args, **kwargs: calls.append([str(a) for a in args]) or ''), \
                mock.patch.object(menu, 'gather', lambda *a, **k: {'relay': relay}), \
                mock.patch.dict(os.environ, {'XDG_RUNTIME_DIR': str(runtime or self.tmp), menu.CLICKED: identity}):
            try:
                menu.do(Ws, '%9', ',0,0', 'relay/answer/1')
                code = 0
            except SystemExit as ended:
                code = ended.code
        return code, specs, calls, boxes, ran

    def test_a_box_that_opens_by_itself_has_no_line_of_its_own_and_sends_like_any(self):
        directory = self.made()
        code, specs, calls, boxes, ran = self.opened_box(directory)
        self.assertEqual((code, specs[0]['opened'], boxes, ran), (0, True, [], []))
        self.assertNotIn('Opened by itself', json.dumps(specs[0]))   # nothing under the field but its state
        self.assertNotIn('below', specs[0])
        self.assertIn('--expect-open', calls[0])
        self.assertNotIn('opened', self.run_box(directory)[0][0])   # one he opens is as before

    def test_it_waits_behind_any_box_that_is_open(self):
        directory = self.made()
        with mock.patch.dict(os.environ, {'XDG_RUNTIME_DIR': str(self.tmp)}):
            for opened in (False, True):
                held = menu.answer_box_locks(opened)
                code, specs, calls, boxes, _ = self.opened_box(directory)
                self.assertEqual((code, specs, calls, boxes), (menu.BOX_BUSY, [], [], []), opened)
                for handle in held:
                    handle.close()
            # One he opens is never held back, not even by a box that opened by itself.
            held = menu.answer_box_locks(True)
            self.addCleanup(lambda: [handle.close() for handle in held])
            self.assertEqual(len(self.run_box(directory)[0]), 1)

    def marker(self, name='relay-a', number=1):
        return self.tmp / f'agent-relay-{os.getuid()}' / f'answer-{name}-q{number}.shown'

    def test_a_box_that_was_shown_leaves_its_mark_and_no_other_does(self):
        for how in ('opened by itself', 'clicked', 'not shown', 'its relay stopped writing'):
            with self.subTest(how):
                shutil.rmtree(self.tmp)
                directory = self.made()
                if how == 'its relay stopped writing':
                    os.utime(directory / 'status.json', (time.time() - 60,) * 2)
                if how == 'clicked':
                    self.run_box(directory, click=self.identity(directory), typed=None)
                else:
                    self.opened_box(directory, own=None if how == 'not shown' else (1, ''))
                self.assertEqual(self.marker().exists(), how in ('opened by itself', 'clicked'))

    def test_a_box_that_finds_its_question_taken_or_paused_says_busy(self):
        directory = self.made()
        with mock.patch.dict(os.environ, {'XDG_RUNTIME_DIR': str(self.tmp)}):
            held = menu.answer_lock('relay-a', 1)
        self.assertEqual(self.opened_box(directory)[:4], (menu.BOX_BUSY, [], [], []))
        held.close()
        for paused in ({'mode': 'paused'}, {'life': 'paused'}, {'paused': {'reason': 'by you'}}):
            with self.subTest(paused):
                directory = self.made('p' + next(iter(paused)), **paused)
                self.assertEqual(self.opened_box(directory)[:4], (menu.BOX_BUSY, [], [], []))
                self.assertEqual(len(self.run_box(directory)[0]), 1)          # one he opens is not held back
        blocking = {**self.Q1, 'blocking': True}
        directory = self.made('blocking', questions=[blocking], mode='paused')
        self.assertEqual((self.opened_box(directory)[0], len(self.opened_box(directory)[1])), (0, 1))

    def test_a_lock_it_cannot_take_stops_the_box_that_opens_by_itself_not_his(self):
        directory = self.made()

        def broken(*args):
            raise OSError(37, 'No locks available')
        with mock.patch.object(menu.fcntl, 'flock', broken):
            self.assertEqual(self.opened_box(directory)[:4], (menu.BOX_UNSHOWN, [], [], []))
            self.assertEqual(len(self.run_box(directory)[0]), 1)
            self.assertEqual(len(self.run_box(directory, click=self.identity(directory))[0]), 1)

    def test_the_log_says_what_was_seen_of_a_box_that_opened_by_itself(self):
        for how, own, gone, said in (('closed', (1, ''), False, 'it was closed without an answer'),
                                     ('submitted', (0, 'Main'), False, 'an answer was submitted'),
                                     ('gone', (0, 'Main'), True, 'its question had gone')):
            with self.subTest(how):
                shutil.rmtree(self.tmp)
                directory = self.made()
                during = (lambda: self.change(directory, questions=[], question=None)) if gone else None
                self.opened_box(directory, own=own, during=during)
                log = (directory / 'relay.log').read_text()
                self.assertRegex(log, r'\d\d:\d\d:\d\d  The answer box for Q1 opened by itself; ' + said)
                self.assertNotIn('Main', log)
                self.assertNotIn('accepted', log)

    def test_without_the_own_dialog_nothing_else_is_opened(self):
        directory = self.made()
        code, _, calls, boxes, ran = self.opened_box(directory, own=None)
        self.assertEqual((code, calls, boxes, ran), (menu.BOX_UNSHOWN, [], [], []))
        self.assertIn('The answer box did not open by itself', (directory / 'relay.log').read_text())

    def test_a_question_gone_before_it_opened_shows_nothing_at_all(self):
        directory = self.made()
        self.change(directory, questions=[], question=None)
        self.assertEqual(self.opened_box(directory), (0, [], [], [], []))

    def test_an_answer_not_taken_from_such_a_box_never_reaches_zenity(self):
        directory = self.made()
        shown = []

        class Ws:
            markup = staticmethod(str)
            run = staticmethod(lambda args, **kwargs: shown.append(args))
            themed = staticmethod(dict)
            own_dialog = staticmethod(lambda spec: None)
        menu.keep_words(Ws, {'number': 2, 'dir': str(directory)}, 1, 'Main', 'Q1 is no longer open.', opened=True)
        self.assertEqual(shown, [])


if __name__ == '__main__':
    unittest.main(verbosity=1)
