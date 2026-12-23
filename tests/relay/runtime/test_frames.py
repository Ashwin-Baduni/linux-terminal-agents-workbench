#!/usr/bin/env python3
"""The guard on frames saved from the real clients (frames/*.json: captured read-only, every letter and digit replaced
or the frame cut to a box of made-up or fixed relay text, the styling kept), and on variants built from them (decision: the-relay-does-not-type-over-a-draft). A client's shape in
a stand-in comes from a saved real frame: Codex's box was first drawn from a description, with borders it does not
have, and the guard then never recognised the real one."""
from dataclasses import replace
import json
from pathlib import Path
import sys
import unittest

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parents[2] / 'payload/agents/lib'))
sys.path.insert(0, str(HERE.parents[1]))   # tests/
from wb_relay import guard  # noqa: E402
from wb_relay.protocol import notes  # noqa: E402
from relay.fake_screen import FakeScreen  # noqa: E402

FRAMES = HERE / 'frames'
CODEX, CLAUDE = guard.KNOWN['codex'], guard.KNOWN['claude']
BAND = '\x1b[48;2;30;30;30m'
SUGGESTION = 'Ask Codex to do anything'


def saved(name):
    data = json.loads((FRAMES / f'{name}.json').read_text())
    return guard.Frame(tuple(data['styled']), data['width'], data['height'], data['cx'], data['cy'])


def dim(text):
    return f'\x1b[2m{text}\x1b[0m' + BAND


HINT = dim(SUGGESTION)


def band(lines, cursor, width=52, footer=('  a made-up model · ~/a-folder',), above=('• An answer.', ''), extra=()):
    """A Codex screen as its real frames draw it: the box is a band of one background (a blank row, the row with "›",
    any continuation rows, a blank row), the styles carried from row to row, the footer below in none. extra: rows Codex
    draws in the band above the box (attached images, the voice strip), after them one blank row."""
    rows = list(above) + [BAND + ' ' * width]
    if extra:
        rows += [line + ' ' * (width - len(line)) for line in extra] + [' ' * width]
    for i, line in enumerate(lines):
        mark = '\x1b[1m›\x1b[0m' + BAND + ' ' if i == 0 else '  '
        plain = guard.SGR.sub('', line)
        rows.append(mark + line + ' ' * max(0, width - 2 - len(plain)))
    top = len(above) + 1 + (len(extra) + 1 if extra else 0)
    rows.append(' ' * width)
    rows += ['\x1b[49m' + footer[0], *footer[1:]]
    return guard.Frame(tuple(rows), width, len(rows), cursor[0], top + cursor[1])


class RealFrames(unittest.TestCase):
    def test_the_real_codex_box_is_recognised_and_empty_wide_and_narrow(self):
        for name in ('codex-wide-empty', 'codex-narrow-empty'):
            with self.subTest(name):
                frame = saved(name)
                box = CODEX.box(frame)
                self.assertIsNotNone(box, 'the input box was not recognised')
                self.assertEqual((box.top, box.left, len(box.rows)), (frame.cy, 2, 1))
                self.assertEqual(box.rows[0], SUGGESTION)
                self.assertEqual(CODEX.waits(frame, box), '')
                self.assertFalse(CODEX.dictating(frame, box))
                self.assertFalse(CODEX.hiding(frame, box))

    def test_the_real_claude_box_is_recognised_and_empty_wide_and_narrow(self):
        for name in ('claude-wide-empty', 'claude-narrow-empty'):
            with self.subTest(name):
                frame = saved(name)
                box = CLAUDE.box(frame)
                self.assertTrue(box and CLAUDE.empty(frame, box))

    def test_the_stand_in_draws_codex_as_the_real_frame_is_drawn(self):
        real = saved('codex-wide-empty')
        drawn = FakeScreen(width=real.width, height=real.height).read_frame(None, '%0', 'codex')
        for frame in (real, drawn):
            box = CODEX.box(frame)
            band = slice(box.top - 1, box.top + len(box.rows) + 1)
            self.assertEqual({fill for row in guard.backgrounds(frame.styled)[band] for fill in row}, {'2;30;30;30'})
            self.assertEqual((box.rows, CODEX.empty(frame, box)), ((SUGGESTION,), True))
            self.assertFalse(any(guard.BORDER.fullmatch(row.strip()) for row in frame.plain))

    def test_nothing_under_the_box_is_part_of_the_test(self):
        frame = saved('codex-narrow-empty')
        top = CODEX.box(frame).top
        for footer in ([], ['\x1b[49m  anything at all · recording · transcript'], ['\x1b[49m'] * 9):
            rows = frame.styled[:top + 2] + tuple(footer)
            other = guard.Frame(rows, frame.width, len(rows), frame.cx, frame.cy)
            box = CODEX.box(other)
            self.assertTrue(box and CODEX.empty(other, box), footer)
            self.assertFalse(CODEX.dictating(other, box), footer)


class SmallPanes(unittest.TestCase):
    """Frames of the real Claude Code in panes of 38 and 27 columns, 26 rows, after a paste of the relay's ready notice,
    cut to the box."""
    NOTICE = '[relay → orchestrator · Agent 2 · the relay is ready]\n\n' + notes.ACTIVATION

    def changed(self, name, text):
        frame = replace(saved(name), command='claude', instance='1:1')
        watch = guard.Guard(None, read=lambda *args: frame, sleep=lambda seconds: None)
        return watch.changed('%1', 'claude', CLAUDE, guard.expectation('claude', text), frame.instance, None)

    def test_the_notice_shown_as_typed_loses_its_first_row_and_cannot_be_checked(self):
        self.assertIsNone(CLAUDE.box(saved('claude-low-typed-notice')))
        self.assertEqual(self.changed('claude-low-typed-notice', self.NOTICE),
                         (None, 'the input box did not show exactly the message'))

    def test_a_tall_draft_is_said_to_have_hidden_rows(self):
        frame = replace(saved('claude-low-draft'), command='claude', instance='1:1')
        watch = guard.Guard(None, read=lambda *args: frame)
        self.assertEqual(watch.look('%1', 'claude')[2], 'some rows of the input box are hidden')

    def test_the_notice_as_the_relay_composes_it_is_a_label_that_is_checked_at_both_widths(self):
        text = CLAUDE.composed(self.NOTICE, None)
        self.assertEqual(text, self.NOTICE + '\n')
        for name in ('claude-low-label', 'claude-low-narrow-label'):
            with self.subTest(name):
                self.assertEqual(self.changed(name, text), (1, ''))


class SmallCodexPanes(unittest.TestCase):
    """Frames of the real Codex CLI in panes of 38 and 27 columns, 26 rows, cut to the box."""
    TEXT = ('made-up words of a long message ' * 22).strip()     # 703 characters

    def look(self, name, text):
        frame = replace(saved(name), command='codex', instance='1:1')
        watch = guard.Guard(None, read=lambda *args: frame, sleep=lambda seconds: None)
        return watch.changed('%1', 'codex', CODEX, guard.expectation('codex', text), frame.instance, None)

    def test_a_tall_text_scrolls_and_cannot_be_checked(self):
        self.assertEqual(self.look('codex-low-scrolled', self.TEXT), (None, 'some rows of the input box are hidden'))

    def test_the_text_as_the_relay_composes_it_for_that_pane_is_a_label_checked_at_both_widths(self):
        for name in ('codex-low-label', 'codex-low-narrow-label'):
            with self.subTest(name):
                sent = CODEX.composed(self.TEXT, saved(name))
                self.assertEqual(sent, self.TEXT + ' ' * (1001 - len(self.TEXT)))
                self.assertEqual(self.look(name, sent), (0, ''))


class Variants(unittest.TestCase):
    def waits(self, frame):
        box = CODEX.box(frame)
        if box is None:
            return 'not recognised'
        return 'hidden' if CODEX.hiding(frame, box) else CODEX.waits(frame, box)

    def test_only_the_main_chats_own_hint_counts_as_empty(self):
        self.assertEqual(self.waits(band([HINT], (2, 0))), '')
        unknown = "Codex's empty-box text is not the one this release knows"
        for line, reason in ((dim('Explain this codebase'), unknown), (dim('Ask in a side conversation'), unknown),
                             (dim('listening…'), unknown), (dim('Ask Codex to do'), unknown),
                             (SUGGESTION, 'the input box is not empty'), ('', 'the input box is not empty'),
                             ('    ', 'the input box is not empty'), ('rm the old file', 'the input box is not empty'),
                             (dim('↑'), 'hidden'), (HINT + ' ' * 20 + dim('↓'), 'hidden')):
            with self.subTest(line=line):
                self.assertEqual(self.waits(band([line], (2, 0))), reason)

    def test_the_cursor_and_the_prompt_mark_say_the_box_takes_keys(self):
        self.assertEqual(self.waits(band([HINT], (5, 0))), 'the input box is not empty')
        frame = band([HINT], (2, 0))
        hidden = guard.Frame(frame.styled, frame.width, frame.height, frame.cx, frame.cy, cursor=False)
        self.assertNotEqual(self.waits(hidden), '')
        dimmed = tuple(row.replace('\x1b[1m›', '\x1b[2m›') for row in frame.styled)
        self.assertNotEqual(self.waits(guard.Frame(dimmed, frame.width, frame.height, frame.cx, frame.cy)), '')

    def test_anything_of_the_band_above_the_one_blank_row_is_not_the_plain_box(self):
        for extra in (['  [Image #1]'], ['  [Image #1]', '  [Image #2]'], ['  voice  ▁▂▃▂▁'],
                      ['  \x1b[1mvoice\x1b[22m']):
            with self.subTest(extra=extra):
                self.assertIsNone(CODEX.box(band([HINT], (2, 0), extra=extra)))
        partial = band([HINT], (2, 0), above=('• An answer.', BAND + '  half a row\x1b[49m'))
        self.assertIsNone(CODEX.box(partial))
        self.assertIsNone(CODEX.box(band([HINT], (2, 0), above=())))   # the screen's top: what is above is unseen

    def test_a_text_is_shown_only_as_codex_lays_it_out(self):
        def shown(text, rows, cursor, width=38):
            frame = band(rows, cursor, width=width)
            box = CODEX.box(frame)
            return bool(box) and CODEX.raw_shown(frame, box, guard.Expect('raw', text=text))

        room = 35                                                        # three cells narrower than the pane
        self.assertTrue(shown('hello there', ['hello there'], (13, 0)))
        self.assertTrue(shown('x' * (room - 1), ['x' * (room - 1)], (room + 1, 0)))
        self.assertTrue(shown('x' * room, ['x' * room, ''], (2, 1)))      # a full row: one more for the cursor
        self.assertFalse(shown('x' * room, ['x' * room], (37, 0)))
        words = 'a' * 20 + ' ' + 'b' * 20
        self.assertTrue(shown(words, ['a' * 20, 'b' * 20], (22, 1)))
        self.assertFalse(shown(words, ['a' * 20, 'b' * 20], (37, 1)))
        self.assertTrue(shown('one\n\ntwo\n', ['one', '', 'two', ''], (2, 3)))
        self.assertTrue(shown('x' * room + '\ny', ['x' * room, '', 'y'], (3, 2)))
        self.assertFalse(shown('x' * room + '\ny', ['x' * room, 'y'], (3, 1)))
        self.assertFalse(shown('red blue', ['red', 'blue'], (6, 1), width=52))   # a break where nothing breaks
        self.assertFalse(shown('y' * 40, ['y' * room, 'y' * 5], (7, 1)))         # a word wider than the box: held

    def test_a_label_as_codex_draws_it_and_nothing_after_it(self):
        label = '[Pasted Content 1200 chars]'
        expect = guard.Expect('chip', label=label)
        for rows, cursor, width, number in (([label], (2 + len(label), 0), 38, 0),
                                            ([label + ' #2'], (5 + len(label), 0), 38, None),
                                            ([label], (3 + len(label), 0), 38, None),
                                            (['[Pasted Content', '1200 chars]'], (13, 1), 22, 0)):
            with self.subTest(rows=rows, cursor=cursor):
                frame = band(rows, cursor, width=width)
                self.assertEqual(CODEX.chip_number(frame, CODEX.box(frame), expect), number)

    def test_control_characters_are_refused_before_any_paste(self):
        for ch in ('\x1b', '\x7f', '\x85', '\x9b'):
            with self.subTest(ch=repr(ch)), self.assertRaises(guard.Unsupported):
                guard.expectation('codex', f'a made-up{ch}text')

    def test_the_box_is_the_one_that_holds_the_cursor_never_an_earlier_message(self):
        past = [BAND + ' ' * 52, '\x1b[1;2m› \x1b[0m' + BAND + 'an earlier message' + ' ' * 32, ' ' * 52,
                '\x1b[49m', '• Done.', '']
        frame = band([HINT], (2, 0), above=past)
        self.assertEqual(CODEX.box(frame).rows, (SUGGESTION,))
        stray = guard.Frame(frame.styled, frame.width, frame.height, 2, 1)   # the cursor on the earlier message
        box = CODEX.box(stray)
        self.assertFalse(box and CODEX.empty(stray, box))
        below = guard.Frame(frame.styled, frame.width, frame.height, 2, frame.height - 1)   # the cursor in the footer
        self.assertIsNone(CODEX.box(below))

    def test_a_row_of_no_band_a_broken_band_and_the_old_drawing_are_not_recognised(self):
        plain = guard.Frame(('', '› hello', '', '  footer'), 40, 4, 7, 1)
        self.assertIsNone(CODEX.box(plain))
        border = '─' * 40
        bordered = guard.Frame(('', border, '› ', border, '  ? for shortcuts'), 40, 5, 2, 2)
        self.assertIsNone(CODEX.box(bordered))
        frame = saved('codex-wide-empty')
        top = CODEX.box(frame).top
        rows = list(frame.styled)
        rows[top - 1] = '\x1b[49m'   # no blank row of the band above
        self.assertIsNone(CODEX.box(guard.Frame(tuple(rows), frame.width, frame.height, frame.cx, frame.cy)))


if __name__ == '__main__':
    unittest.main(verbosity=2)
