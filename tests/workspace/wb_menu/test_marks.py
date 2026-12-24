#!/usr/bin/env python3
"""The marks agents write, as the boxes and the strip read them (decision: notes-without-marks): each mark, and each
near miss that must stay as written."""
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[3] / 'payload/workspace/lib'))

from wb_menu import marks  # noqa: E402


class Marks(unittest.TestCase):
    def test_bold_and_code_lose_their_marks_and_say_what_they_were(self):
        self.assertEqual(marks.pieces('Run **the export** with `build.py --all` now.'),
                         [('Run ', False, False), ('the export', True, False), (' with ', False, False),
                          ('build.py --all', False, True), (' now.', False, False)])
        self.assertEqual(marks.pieces('**`agent-pair` waits**'),
                         [('agent-pair', True, True), (' waits', True, False)])
        self.assertEqual(marks.plain('(**one**), **two**: done'), '(one), two: done')

    def test_a_line_that_starts_with_a_dash_is_a_bullet(self):
        self.assertEqual(marks.plain('Done:\n- the loader\n  - its **test**'), 'Done:\n• the loader\n  • its test')

    def test_a_link_shows_its_text_and_its_target_only_when_that_says_more(self):
        self.assertEqual(marks.plain('See [the report](file:///srv/out/report.html).'),
                         'See the report (file:///srv/out/report.html).')
        for same in ('[/srv/out/a b.md](file:///srv/out/a%20b.md)', '[https://example.org](https://example.org/)',
                     '[example.org/x](https://example.org/x)'):
            self.assertNotIn('(', marks.plain(same), same)
        self.assertEqual(marks.plain('[**bold**](notes.md)'), 'bold (notes.md)')

    def test_what_is_not_a_whole_mark_stays_as_written(self):
        for text in ('2 ** 3', 'def f(**kwargs):', 'f(**a, **b)', 'x**2 + y**2', 'an **unfinished mark',
                     '**/*.py and **/*.md', 'src/**/tests/**', 'a lone ` backtick', "don`t and can`t", '***', '** spaced **',
                     'row[0](x)', '![a picture](shot.png)', '[not a link] (spaced)', '* a star list', '- - -', '-dash',
                     '| - |', '``two ticks``'):
            self.assertEqual(marks.plain(text), text)
            self.assertEqual(marks.unbold(text), text)

    def test_a_mark_is_read_on_one_line_only(self):
        text = '**starts here\nends here**'
        self.assertEqual(marks.plain(text), text)

    def test_a_fenced_block_stays_as_written(self):
        text = '```\n- not a bullet\nx = `y` **z**\n```\n- a bullet'
        self.assertEqual(marks.plain(text), text.replace('\n- a bullet', '\n• a bullet'))
        self.assertEqual(marks.unbold(text), text)

    def test_the_strip_drops_bold_and_nothing_else(self):
        self.assertEqual(marks.unbold('- **Done**: `a **b** c` [**x**](y)'), '- Done: `a **b** c` [x](y)')


if __name__ == '__main__':
    unittest.main()
