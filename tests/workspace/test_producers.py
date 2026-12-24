#!/usr/bin/env python3
"""The producers' check (decision: every-box-follows-the-answer-box): every box's real producer is run with no screen
and no tmux, with scripted answers and stand-ins behind every button, and every request it makes of the dialog is judged
for its structure, never for an owner's or an agent's words. Every menu step of the menu's scenarios is judged too."""
import html
import json
from pathlib import Path
import re
import subprocess
import sys
import unittest
from unittest import mock

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE.parent), str(HERE), str(HERE.parents[1] / 'tools' / 'boxes')]
import support  # noqa: E402,F401  (the test environment: no screen, traps on PATH)
import boxes  # noqa: E402
import test_menu  # noqa: E402  (as a module: its own tests stay its own)
sys.path.insert(0, str(HERE.parents[1] / 'payload' / 'workspace'))
import palette  # noqa: E402

menu = test_menu.menu

# The samples whose boxes are one walk: each box after the first must offer a way back.
WALKS = ('new-conversation', 'task', 'new-pair-window')
ENDINGS = (':', '…', '...')


def plain(markup):
    return html.unescape(re.sub(r'<[^>]*>', '', str(markup or '')))


def problems(spec):
    """What is wrong with one request made of the dialog, in words; [] when nothing is."""
    found = []
    fields, parents = spec.get('fields') or [], [plain(p) for p in spec.get('parents') or []]
    heading = plain(spec.get('heading') or spec.get('title'))
    authored = [spec.get('ok'), spec.get('cancel'), *spec.get('extra', []), heading, *parents,
                *[f.get('label') or f.get('name') for f in fields], *[f.get('placeholder') for f in fields]]
    for word in map(plain, authored):
        if word.rstrip().endswith(ENDINGS):
            found.append(f'authored words end with a colon or an ellipsis: {word!r}')
    if heading and (heading in parents or heading in plain(spec.get('text')).split('\n')):
        found.append(f'the heading is said twice: {heading!r}')
    if len(fields) == 1 and fields[0].get('label'):
        found.append('a label over the only field')
    if any(not (f.get('label') or f.get('name')) for f in fields):
        found.append('a field with no accessible name')
    rows = [tuple(plain(cell) for cell in row[1:]) for row in spec.get('rows') or []]
    if len(set(rows)) != len(rows):
        found.append('two choices read alike')
    out = [spec.get('back'), *spec.get('extra', []), spec.get('ok')]
    cancels = spec.get('cancel', 'Cancel') == 'Cancel' and spec.get('back') is None
    if cancels and 'Back' in out:
        found.append('two ways out: Cancel and Back')
    return found


def menu_problems(step):
    """What is wrong with one menu step, in words."""
    found = []
    rows = [row for row in step.all_rows() if row is not menu.SEP and not row.dim and row.label != 'Back']
    if len(rows) == 1 and rows[0].go and not step.ask:
        found.append(f'one forced step: {rows[0].label!r}')
    for word in [*[row.label for row in rows], step.step, *(step.parents or []), step.verb, step.leave]:
        if str(word).rstrip().endswith(ENDINGS):
            found.append(f'authored words end with a colon or an ellipsis: {word!r}')
    if len({row.label for row in rows}) != len(rows):
        found.append('two choices read alike')
    return found


class Producers(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.home = boxes.scratch_home()
        cls.folder = cls.home.__enter__()
        cls.addClassCleanup(cls.home.__exit__, None, None, None)

    def requests(self, box, cancel=False):
        """(every request the box's producer made of the dialog, what it printed)."""
        kept = self.folder / f'{box}.json'
        kept.unlink(missing_ok=True)
        env = boxes.environment(self.folder, WAYLAND_DISPLAY='no-screen')
        env.pop('DISPLAY', None)
        args = [sys.executable, str(boxes.__file__), '--inside', box, '--capture', str(kept)]
        run = subprocess.run(args + (['--cancel'] if cancel else []), env=env, capture_output=True, text=True,
                             timeout=60)
        self.assertEqual(run.returncode, 0, run.stderr)
        # A trap on PATH speaks on stderr: a producer reached for a real program.
        self.assertNotIn('(nothing done)', run.stderr, box)
        return json.loads(kept.read_text()), run.stdout

    def test_every_request_of_every_box_is_built_as_the_contract_says(self):
        for box in boxes.BOXES:
            with self.subTest(box):
                specs, _ = self.requests(box)
                self.assertTrue(specs, 'the producer asked for no box')
                for number, spec in enumerate(specs, 1):
                    self.assertEqual(problems(spec), [], f'{box} {number}: {spec}')
                if box in WALKS:
                    self.assertIsNone(specs[0].get('back'), f'{box}: the first box has Cancel')
                    for number, spec in enumerate(specs[1:], 2):
                        self.assertEqual(spec.get('back'), 'Back', f'{box} {number}')

    def test_every_heading_is_one_white(self):
        """The heading's own words are the palette's white in every box, painted by the dialog or left to its
        stylesheet; only a role word or a time takes another colour."""
        css = (boxes.REPO / 'payload/workspace/dialog-theme/gtk-4.0/gtk.css').read_text()
        rule = re.search(r'\.heading-bin label \{([^}]*)\}', css)
        self.assertEqual(re.search(r'(?:^|;)\s*color:\s*([^;\s]+)', rule[1])[1], palette.READ,
                         'the words the dialog does not paint')
        seen = 0
        for box in boxes.BOXES:
            with self.subTest(box):
                for spec in self.requests(box)[0]:
                    heading = str(spec.get('heading') or spec.get('title') or '')
                    painted = re.findall(r'foreground="(#[0-9a-fA-F]{6})"', heading)
                    self.assertNotIn(palette.TEXT, painted, heading)
                    seen += bool(heading)
        self.assertGreater(seen, len(boxes.BOXES), 'the walk read the headings')

    def test_a_walk_keeps_what_was_typed(self):
        for box in ('task', 'new-pair-window'):
            with self.subTest(box):
                specs, _ = self.requests(box)
                typed = [spec['fields'][0].get('text', '') for spec in specs if spec.get('fields')]
                self.assertIn(boxes.TASK, typed[1:], 'Back lost the task')

    def test_back_from_search_results_returns_to_the_words(self):
        specs, _ = self.requests('search')
        self.assertEqual(len(specs), 3, specs)
        self.assertEqual(specs[1]['back'], 'Back')
        self.assertEqual((specs[2]['fields'][0]['text'], specs[2]['heading']), ('export', specs[0]['heading']))
        self.assertIn('reports/export.py · line 14\n', plain(specs[1]['detail']['0']))

    def test_every_later_step_of_the_directory_walk_has_a_way_back(self):
        sys.path[:0] = [str(HERE.parents[1] / 'payload' / 'workspace' / 'lib')]
        from wb_workspace import actions
        picks = iter(['rename', 'mkdir', 'send', 'find', 'search', None])
        asked = []

        def choose(title, rows, **options):
            asked.append((title, options.get('back', False)))
            return actions.BACK if options.get('back') else next(picks)

        def box(kind, title, *args):
            asked.append((title, '--back' in args))
            return actions.BACK

        def find(target, content, back=False):
            asked.append(('search' if content else 'find', back))
            return True

        source = {'window': '@1'}
        with mock.patch.multiple(actions, choose=choose, dialog=box, find_file=find, pane=lambda target: source,
                                 panes=lambda window: [], run=None, tmux=None):
            actions.sidebar(str(self.folder), str(self.folder / 'notes.md'), '%1', 'instance')
        first = ('Directory actions', False)
        self.assertEqual(asked, [first, ('Rename', True), first, ('New folder', True), first,
                                 ('Paste path into a pane', True), first, ('find', True), first, ('search', True),
                                 first])

    def test_cancel_does_nothing(self):
        for box in boxes.BOXES:
            with self.subTest(box):
                specs, printed = self.requests(box, cancel=True)
                self.assertLessEqual(len(specs), 1, 'Cancel led to another box')
                acted = [line for line in printed.split('\n') if line.startswith('(nothing done)')
                         and not line.endswith(('chosen: None', 'starts with: None'))
                         and not line.startswith('(nothing done) would run: agent-pair status')]   # reading it
                self.assertEqual(acted, [], box)

    def test_a_reader_and_a_refused_answer_are_one_box_each(self):
        for box in ('long-note', 'questions', 'refused-answer'):
            with self.subTest(box):
                specs, _ = self.requests(box)
                self.assertEqual(len(specs), 1)
                self.assertNotIn('fields', specs[0])

    def test_every_menu_step_is_built_as_the_contract_says(self):
        for name, facts in test_menu.EveryPath.SCENARIOS.items():
            for path in menu.paths(facts):
                with self.subTest(scenario=name, path=path):
                    self.assertEqual(menu_problems(menu.build(path, facts)), [])

    def test_a_planted_bad_producer_is_caught(self):
        bad = {'heading': 'Task', 'parents': ['Task'], 'ok': 'Start…', 'text': 'Task',
               'fields': [{'label': 'Task (optional):'}]}
        self.assertEqual(len(problems(bad)), 4, problems(bad))
        self.assertEqual(problems({'ok': 'Choose', 'rows': [['1', 'Agent'], ['2', '<b>Agent</b>']]}),
                         ['two choices read alike'])
        self.assertEqual(problems({'ok': 'Search', 'fields': [{}]}), ['a field with no accessible name'])
        self.assertEqual(problems({'ok': 'Choose', 'extra': ['Back']}), ['two ways out: Cancel and Back'])
        forced = menu.Menu('Agents', [menu.Row('This agent…', go='agents/this')], back='.')
        self.assertEqual(len(menu_problems(forced)), 2, menu_problems(forced))


if __name__ == '__main__':
    unittest.main(verbosity=2)
