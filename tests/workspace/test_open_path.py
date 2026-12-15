#!/usr/bin/env python3
"""Right-click → Open on file paths, including paths with spaces (2026-12-09).

Run:  tests/run.py workspace          (under a second for this file; or run it directly)
      WORKSPACE_PY=<copy> to test another copy.
"""
import json
import os
from pathlib import Path
import shutil
import tempfile
import unittest

import sys
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import support  # noqa: E402
sys.path.insert(0, str(Path(__file__).resolve().parent))
import workspace_loader  # noqa: E402

WORKSPACE_PY = Path(os.environ.get('WORKSPACE_PY', support.home() / '.local/share/workspace/workspace.py'))


def load():
    return workspace_loader.load('workspace_under_test', WORKSPACE_PY)


class ClickedReference(unittest.TestCase):
    def setUp(self):
        self.w = load()
        self.tmp = Path(tempfile.mkdtemp(prefix='open path '))  # The temp folder itself has a space.
        self.report = self.tmp / 'Fresh entrance crowds 2026-12-09' / 'REPORT.md'
        self.report.parent.mkdir()
        self.report.write_text('# report\n')
        self.plain = self.tmp / 'plain.md'
        self.plain.write_text('x\n')

    def tearDown(self):
        shutil.rmtree(self.tmp, ignore_errors=True)

    def click(self, line, word, folder=None):
        x = line.index(word) + 1
        return self.w.clicked_reference(word, line, str(x), str(folder or self.tmp))

    def test_a_path_with_spaces_opens_from_any_part_that_looks_like_a_path(self):
        full = str(self.report)
        line = f'Full report: {full} (5 minutes)'
        words = full.split(' ')
        for word in (words[0], words[-1]):  # The first and last parts carry slashes, so the menu offers Open.
            path, line_no, column = self.click(line, word)
            self.assertEqual(path, self.report, word)

    def test_quoted_backticked_and_bracketed_paths(self):
        full = str(self.report)
        for line in (f'see `{full}` now', f'open "{full}".', f'[the report](<{full}>)', f'<{full}>'):
            word = [w for w in line.split(' ') if 'REPORT.md' in w][0]
            self.assertEqual(self.click(line, word)[0], self.report, line)

    def test_a_line_and_column_still_work(self):
        full = str(self.report)
        path, line_no, column = self.click(f'error at {full}:12:4 here', 'crowds')  # hint: the word may lack a slash
        self.assertEqual((path, line_no, column), (self.report, 12, 4))

    def test_the_old_cases_are_unchanged(self):
        self.assertEqual(self.click(f'see {self.plain} now', str(self.plain))[0], self.plain)
        self.assertEqual(self.click('see plain.md:3 now', 'plain.md:3')[:2], (self.plain, 3))
        missing = self.click('see /nope/missing.md now', '/nope/missing.md')[0]
        self.assertFalse(missing.exists())

    def test_the_longest_existing_path_wins_and_a_wrong_one_is_not_opened(self):
        (self.tmp / 'Fresh').mkdir()  # A shorter path that also exists must not win over the full one.
        full = str(self.report)
        self.assertEqual(self.click(f'{full} and more words', full.split(' ')[0])[0], self.report)
        # Two different paths on one line: the clicked one is opened.
        line = f'{self.plain} then {full}'
        self.assertEqual(self.click(line, full.split(' ')[-1])[0], self.report)
        self.assertEqual(self.click(line, str(self.plain))[0], self.plain)



class WrappedPath(unittest.TestCase):
    """A path the pane wrapped onto two or more lines (an agent wraps a long path itself; tmux gives only the clicked
    line): clicked_target joins the lines around the click across lines that reach the right edge (decision:
    wrapped-path-open)."""
    WIDTH = 51

    def setUp(self):
        self.w = load()
        self.tmp = Path(tempfile.mkdtemp(prefix='wrapped path '))
        self.addCleanup(shutil.rmtree, self.tmp, ignore_errors=True)
        self.deck = self.tmp / 'docs' / ('views-' + 'x' * 44) / 'index.html'
        self.deck.parent.mkdir(parents=True)
        self.deck.write_text('<p>deck</p>\n')
        self.rel = str(self.deck.relative_to(self.tmp))

    def wrapped(self, text, indent='  ', left='', right=''):
        """text as a pane of WIDTH columns shows it, cut at the edge, each line after the same indent and gutters."""
        room = self.WIDTH - len(indent) - len(left) - len(right)
        cut = [text[i:i + room] for i in range(0, len(text), room)]
        return [left + indent + part.ljust(room if right else 0) + right for part in cut]

    def target(self, lines, row, x, word=None):
        word = word if word is not None else lines[row][x:].split(' ')[0]
        return self.w.clicked_target(word, lines, row, x, self.WIDTH, str(self.tmp))

    def test_either_half_of_a_wrapped_path_opens_the_whole_path(self):
        lines = ['  The deck is ready:'] + self.wrapped(self.rel) + ['', '  Anything else?']
        self.assertEqual(len(lines), 5)
        for row in (1, 2):
            found = self.target(lines, row, 5)
            self.assertEqual(found[0], self.deck, row)

    def test_a_path_wrapped_onto_three_lines(self):
        deep = self.deck.parent / ('more-' + 'y' * 50)
        deep.mkdir()
        (deep / 'notes.md').write_text('notes\n')
        rel = str((deep / 'notes.md').relative_to(self.tmp))
        lines = self.wrapped(rel)
        self.assertEqual(len(lines), 3)
        for row in range(3):
            self.assertEqual(self.target(lines, row, 4)[0], deep / 'notes.md', row)

    def test_a_short_line_above_is_not_joined(self):
        (self.tmp / 'ab').mkdir()
        lines = ['  ab'] + self.wrapped(self.rel)
        self.assertEqual(self.target(lines, 1, 4)[0], self.deck)

    def test_indentation_and_a_gutter_are_left_out(self):
        lines = self.wrapped(self.rel, indent='   ', left='│', right=' │')
        self.assertTrue(all(len(line) == self.WIDTH for line in lines), lines)
        for row in range(len(lines)):
            self.assertEqual(self.target(lines, row, 6)[0], self.deck, row)

    def test_a_word_twice_on_the_line_opens_the_one_clicked(self):
        other = self.tmp / 'other'
        other.mkdir()
        (other / 'plain.md').write_text('x\n')
        (self.tmp / 'plain.md').write_text('x\n')
        line = 'plain.md and other/plain.md'
        self.assertEqual(self.target([line], 0, 1)[0], self.tmp / 'plain.md')
        self.assertEqual(self.target([line], 0, line.rindex('plain.md') + 1, 'other/plain.md')[0], other / 'plain.md')

    def test_a_path_with_a_space_wrapped_at_the_space(self):
        spaced = self.tmp / ('long folder ' + 'z' * 30) / 'REPORT.md'
        spaced.parent.mkdir()
        spaced.write_text('# r\n')
        head, tail = str(spaced).rsplit(' ', 1)          # the pane broke the line at the space inside the path
        width = len(head) + 2                            # its first line reaches the edge
        lines = ['  ' + head, '  ' + tail]
        word = tail.split(' ')[0]
        self.assertEqual(self.w.clicked_target(word, lines, 1, 4, width, str(self.tmp))[0], spaced)

    def test_a_second_half_that_exists_in_the_panes_folder_loses_to_the_whole_path(self):
        lines = self.wrapped(self.rel)
        tail = lines[1].strip()
        (self.tmp / tail).parent.mkdir(parents=True, exist_ok=True)
        (self.tmp / tail).write_text('a decoy\n')
        self.assertEqual(self.target(lines, 1, 4)[0], self.deck)

    def test_a_file_that_does_not_exist_gives_nothing(self):
        lines = self.wrapped('docs/' + 'n' * 80 + '/missing.html')
        self.assertIsNone(self.target(lines, 0, 4))
        self.assertIsNone(self.target(lines, 1, 4))

    def test_a_pane_scrolled_back_is_read_where_it_shows(self):
        files = sys.modules['wb_workspace.files']
        lines = ['  earlier output'] * 3 + self.wrapped(self.rel) + ['  later'] * 3
        asked, stored = [], {}
        values = {'@clicked': lines[4].strip(), '@clicked_line': lines[4], '@clicked_x': '5', '@clicked_y': '5',
                  'pane_width': str(self.WIDTH), 'scroll_position': '10', 'history_size': '200',
                  'pane_current_path': str(self.tmp), '@clicked_target': ''}

        class Done:
            def __init__(self, stdout):
                self.stdout, self.returncode = stdout, 0

        def tmux(*args, check=True, **kwargs):
            if args[0] == 'display-message':
                return Done('\x1f'.join(values[f[2:-1]] for f in args[-1].split('\x1f')) + '\n')
            asked.append(args)
            return Done('\n'.join(lines))
        saved = files.tmux, files.option
        files.tmux, files.option = tmux, lambda target, name, value: stored.update({name: value})
        self.addCleanup(lambda: (setattr(files, 'tmux', saved[0]), setattr(files, 'option', saved[1])))
        found = files.read_click('%1')
        self.assertEqual(asked[0][-4:], ('-S', '-8', '-E', '-2'))   # row 5 of the screen, 10 lines back
        self.assertEqual(found[0], self.deck)
        self.assertEqual(stored['@clicked_target'].count(str(self.deck)), 1)
        values['@clicked_target'] = stored['@clicked_target']        # the action reads what the menu stored
        asked.clear()
        self.assertEqual(files.read_click('%1')[0], self.deck)
        self.assertEqual(asked, [])


class NewClick(unittest.TestCase):
    """The target a click stored is forgotten once per new click, whatever binding the Workspace server loaded: under a
    binding from before v4.0.1 (no row kept, nothing unset) the first click's "no file" stuck on the pane and Open was
    gone. Back to the first list keeps it (decision: wrapped-path-open, the v4.0.5 update)."""

    def setUp(self):
        load()
        self.files = sys.modules['wb_workspace.files']
        self.cli = sys.modules['wb_workspace.cli']
        self.tmp = Path(tempfile.mkdtemp(prefix='new-click-'))
        self.addCleanup(shutil.rmtree, self.tmp, ignore_errors=True)
        for name in ('alpha.md', 'beta.md'):
            (self.tmp / name).write_text('x\n')
        self.pane = {'pane_width': '80', 'scroll_position': '0', 'history_size': '0', 'pane_current_path': str(self.tmp)}
        self.lines = ['']

        class Done:
            def __init__(self, stdout):
                self.stdout, self.returncode = stdout, 0

        def tmux(*args, check=True, **kwargs):
            if args[0] == 'display-message':
                return Done('\x1f'.join(self.pane.get(f[2:-1], '') for f in args[-1].split('\x1f')) + '\n')
            if args[:2] == ('set-option', '-pu'):
                self.pane.pop(args[-1], None)
            return Done('\n'.join(self.lines))
        saved = self.files.tmux, self.files.option
        self.files.tmux = tmux
        self.files.option = lambda target, name, value: self.pane.update({name: value})
        self.addCleanup(lambda: (setattr(self.files, 'tmux', saved[0]), setattr(self.files, 'option', saved[1])))

    def old_click(self, text):
        """A right-click under the binding from before v4.0.1: the word and the line, no row, nothing unset."""
        self.lines = [text]
        self.pane.update({'@clicked': text.split()[-1], '@clicked_line': text, '@clicked_x': str(len(text) - 1)})

    def fresh(self):
        self.files.forget_click('%1')       # what the first list does on a new click (cli)
        return self.files.read_click('%1')

    def test_stale_no_file_then_a_path_then_another_then_no_file_in_one_pane(self):
        self.old_click('nothing to open here')
        self.assertIsNone(self.fresh())
        self.old_click('see alpha.md')
        self.assertIsNone(self.files.read_click('%1'))          # without forgetting: the stale "no file", as before
        self.assertEqual(self.fresh()[0], self.tmp / 'alpha.md')
        self.old_click('then beta.md')
        self.assertEqual(self.fresh()[0], self.tmp / 'beta.md')
        self.old_click('and nothing')
        self.assertIsNone(self.fresh())

    def test_back_to_the_first_list_keeps_the_target_though_the_screen_moved(self):
        self.old_click('see alpha.md')
        self.assertEqual(self.fresh()[0], self.tmp / 'alpha.md')
        self.lines = ['the screen scrolled on']
        self.assertEqual(self.files.read_click('%1')[0], self.tmp / 'alpha.md')   # show(..., '.') from Back

    def test_only_the_first_list_opened_from_a_click_forgets(self):
        from unittest import mock
        forgot, shown = [], []

        class Menu:
            @staticmethod
            def show(entry, pane, ctx, path):
                shown.append(path)

            do = show
        for argv, expect in ((['menu', '%1', 'c,1,1', '.'], ['%1']), (['menu', '%1', 'c,1,1', 'agents'], []),
                             (['menu-do', '%1', 'c,1,1', 'open'], [])):
            forgot.clear()
            with mock.patch.object(sys, 'argv', ['workspace-control', *argv]), \
                    mock.patch.object(self.cli, 'forget_click', forgot.append):
                self.assertEqual(self.cli.main(None, lambda: Menu), 0)
            self.assertEqual(forgot, expect, argv)


SEPARATORS = ' "\'()[]{}<>,;|`'   # the Workspace's word-separators (payload/workspace/tmux/workspace.conf)


def mouse_word(line, x):
    """The word tmux hands over for a click at column x: the text between the Workspace's separators."""
    if not 0 <= x < len(line) or line[x] in SEPARATORS:
        return ''
    start, end = x, x + 1
    while start > 0 and line[start - 1] not in SEPARATORS:
        start -= 1
    while end < len(line) and line[end] not in SEPARATORS:
        end += 1
    return line[start:end]


class FileAddress(unittest.TestCase):
    """A local file:// address, in a link shown unrendered (`[/p](file:///p)` in a relay tab or a printed file) or
    bare: a right-click anywhere on it, its scheme included, opens the file it names, decoded once, or nothing; the
    longest existing reference does not apply inside it (decision: wrapped-path-open, the v4.0.7 update). Through
    clicked_target only, with the word tmux would really hand over."""
    WIDE = 1000   # a pane wide enough that a one-line case never reaches the edge

    def setUp(self):
        self.w = load()
        self.tmp = Path(tempfile.mkdtemp(prefix='open-address-'))   # no space: the basic cases need none
        self.addCleanup(shutil.rmtree, self.tmp, ignore_errors=True)
        self.pane = self.tmp / 'pane'   # the pane's own folder: empty, so only an address can name the files here
        self.pane.mkdir()
        self.report = self.make('report-' + 'k' * 40 + '.md')

    def make(self, name, text='x\n'):
        path = self.tmp / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text)
        return path

    def at(self, lines, row, x, width=None):
        lines = [lines] if isinstance(lines, str) else lines
        return self.w.clicked_target(mouse_word(lines[row], x), lines, row, x, width or self.WIDE, str(self.pane))

    def file(self, lines, row, x, width=None):
        found = self.at(lines, row, x, width)
        return found and found[0]

    def address(self, path):
        return 'file://' + str(path)

    def test_a_an_unrendered_link_opens_from_either_half(self):
        link = f'[{self.report}]({self.address(self.report)})'
        line = 'Ready: ' + link
        start = line.index('file://')
        end = line.index(')', start)
        for x in (start, (start + end) // 2, end - 1):        # the f of file, the middle, the last character
            self.assertEqual(self.file(line, 0, x), self.report, x)
        self.assertEqual(self.file(line, 0, line.index('[') + 3), self.report)   # the text half, as before

    def test_b_a_bare_address(self):
        for line in (self.address(self.report), f'See {self.address(self.report)}.', f'(see {self.address(self.report)})',
                     f'({self.address(self.report)})'):
            start = line.index('file://')
            for x in (start, start + 12, start + len(self.address(self.report)) - 1):
                self.assertEqual(self.file(line, 0, x), self.report, (line, x))

    ROOM = 80   # a wrapped case's pane: 80 columns of text after a two-column indent

    def wrap(self, text, room=ROOM, indent='  '):
        """text as a pane of len(indent) + room columns shows it: cut at the edge, each row after the indent."""
        return [indent + text[i:i + room] for i in range(0, len(text), room)], len(indent) + room

    def sized(self, length):
        """A file whose full path is length characters long, so a split falls where a case needs it whatever the
        scratch folder's own length."""
        name = length - len(str(self.tmp)) - 1 - len('.md')
        self.assertGreater(name, 8, 'the scratch folder is too long for this case')
        return self.make('w' * name + '.md')

    def test_c_a_link_wrapped_over_three_rows(self):
        path = self.sized(95)
        text = f'[{path}]({self.address(path)})'
        rows, width = self.wrap(text)
        self.assertEqual(len(rows), 3)
        address = text.index('file://')
        self.assertLess(self.ROOM, address)                  # the first break falls in the text half,
        self.assertLess(address + 7, 2 * self.ROOM)          # the second inside the address's path
        clicks = [(r, x) for r in range(3) for x in (2, 3, len(rows[r]) - 2, len(rows[r]) - 1)]
        clicks += [(1, 2 + address - self.ROOM), (1, 2 + address - self.ROOM + 4)]    # the f of file, its ://
        for row, x in clicks:
            if rows[row][x] in '[]()':
                continue
            with self.subTest(row=row, x=x):
                self.assertEqual(self.file(rows + ['', '  Anything else?'], row, x, width), path)

    def test_c_a_bare_address_wrapped_over_three_rows_on_both_sides_of_each_break(self):
        path = self.sized(2 * self.ROOM - 10)
        text = 'Saved as ' + ' ' * (self.ROOM - 9 - 3) + self.address(path)   # the first break: fil|e://
        rows, width = self.wrap(text)
        self.assertEqual(len(rows), 3)
        self.assertTrue(rows[0].endswith(' fil'), rows[0])
        for row, x in ((0, width - 3), (0, width - 1), (1, 2), (1, width - 1), (2, 2), (2, len(rows[2]) - 1)):
            with self.subTest(row=row, x=x):
                self.assertEqual(self.file(rows, row, x, width), path)

    def test_c_a_break_inside_an_escape(self):
        spaced = self.make('space ' + 'q' * 30 + '.md')
        text = 'file://' + str(self.tmp) + '/space%20' + 'q' * 30 + '.md'
        cut = text.index('%20') + 2
        rows, width = self.wrap(text, room=cut)
        self.assertTrue(rows[0].endswith('%2'), rows)
        for row in (0, 1):
            self.assertEqual(self.file(rows, row, len(rows[row]) - 1, width), spaced, row)
            self.assertEqual(self.file(rows, row, 2, width), spaced, row)

    def test_d_decoded_exactly_once(self):
        literal, spaced = self.make('a%20b'), self.make('a b')
        plus, colon = self.make('a+b'), self.make('a:12')
        self.make('a')
        for name, expect in (('a%20b', spaced), ('a%2520b', literal), ('a+b', plus), ('a%3A12', colon)):
            line = f'see file://{self.tmp}/{name} now'
            with self.subTest(name=name):
                self.assertEqual(self.at(line, 0, line.index('file://') + 2), (expect, None, None))

    def test_e_no_target_and_no_exception(self):
        (self.tmp / 'sub').mkdir()
        self.make('pane/notes.md')
        self.make('pane/file:/nowhere-at-all/notes.md')     # a relative file:/... tree in the pane's folder
        self.make('a.md')
        self.make('a%zz.md')
        cases = [f'file://{self.tmp}/missing.md',
                 f'file://{self.tmp}/sub/missing.md',        # a shorter folder exists
                 'file:///nowhere-at-all/notes.md',          # its last name exists in the pane's folder; so does the tree
                 f'profile://{self.tmp}/a.md',
                 f'https://example.invalid/?next=file://{self.tmp}/a.md',
                 f'file://server{self.tmp}/a.md',            # a host
                 f'file://{self.tmp}/a%zz.md',               # an invalid escape
                 f'file://{self.tmp}/a%0A.md']               # an escape that decodes to a control character
        for address in cases:
            for line in (address, f'[x]({address})'):
                at = line.index(address)
                for x in (at, at + len(address) - 1):
                    with self.subTest(line=line, x=x):
                        self.assertIsNone(self.at(line, 0, x))

    def test_f_its_own_end(self):
        a = self.make('a.md')
        self.make('a.md today')
        line = f'see file://{self.tmp}/a.md today'
        self.assertEqual(self.file(line, 0, line.index('file://')), a)

    def test_f_a_wrapped_address_is_joined_with_nothing_between(self):
        joined = self.make('longname')
        self.make('long name')
        text = f'file://{self.tmp}/longname'
        rows, width = self.wrap(text, room=text.index('name'))
        for row in (0, 1):
            self.assertEqual(self.file(rows, row, len(rows[row]) - 1, width), joined, row)

    def test_f_each_half_opens_its_own_file_and_an_ordinary_path_beside_it_still_opens(self):
        other = self.make('other.md')
        third = self.make('third.md')
        line = f'[{self.report}]({self.address(other)}) and {third}'
        for x, expect in ((line.index('[') + 2, self.report), (line.index('file://') + 9, other),
                          (line.rindex('third') + 1, third)):
            with self.subTest(expect=expect.name):
                self.assertEqual(self.file(line, 0, x), expect)

    def test_g_the_stored_target_for_an_address(self):
        files = sys.modules['wb_workspace.files']
        line = f'  [{self.report}]({self.address(self.report)})'
        x = line.index('file://') + 3
        lines = ['  earlier'] + [line] + ['  later']
        asked, stored = [], {}
        values = {'@clicked': mouse_word(line, x), '@clicked_line': line, '@clicked_x': str(x), '@clicked_y': '1',
                  'pane_width': str(self.WIDE), 'scroll_position': '0', 'history_size': '0',
                  'pane_current_path': str(self.pane), '@clicked_target': ''}

        class Done:
            def __init__(self, stdout):
                self.stdout, self.returncode = stdout, 0

        def tmux(*args, check=True, **kwargs):
            if args[0] == 'display-message':
                return Done('\x1f'.join(values[f[2:-1]] for f in args[-1].split('\x1f')) + '\n')
            asked.append(args)
            return Done('\n'.join(lines))
        saved = files.tmux, files.option
        files.tmux, files.option = tmux, lambda target, name, value: stored.update({name: value})
        self.addCleanup(lambda: (setattr(files, 'tmux', saved[0]), setattr(files, 'option', saved[1])))
        self.assertEqual(files.read_click('%1')[0], self.report)
        self.assertEqual(json.loads(stored['@clicked_target']), [str(self.report), None, None])
        values['@clicked_target'] = stored['@clicked_target']        # the action reads what the menu stored
        asked.clear()
        self.assertEqual(files.read_click('%1')[0], self.report)
        self.assertEqual(asked, [])


if __name__ == '__main__':
    unittest.main(verbosity=2)
