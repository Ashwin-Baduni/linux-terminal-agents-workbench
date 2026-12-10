#!/usr/bin/env python3
"""Right-click → Open on file paths, including paths with spaces (2026-12-09).

Run:  tests/run.py workspace          (under a second for this file; or run it directly)
      WORKSPACE_PY=<copy> to test another copy.
"""
import importlib.machinery
import importlib.util
import os
from pathlib import Path
import shutil
import tempfile
import unittest

import sys
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import support  # noqa: E402

WORKSPACE_PY = Path(os.environ.get('WORKSPACE_PY', support.home() / '.local/share/workspace/workspace.py'))


def load():
    loader = importlib.machinery.SourceFileLoader('workspace_under_test', str(WORKSPACE_PY))
    spec = importlib.util.spec_from_loader('workspace_under_test', loader)
    module = importlib.util.module_from_spec(spec)
    loader.exec_module(module)
    return module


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


if __name__ == '__main__':
    unittest.main(verbosity=2)
