#!/usr/bin/env python3
"""The guard on typing, replayed against stand-in screens (decision: the-relay-does-not-type-over-a-draft). Each case
is a sequence of what the screen shows around the relay's two writes; asserted every time: no paste on a hold, no
Enter after a doubtful paste, no second paste, and no screen content in what the guard reports."""
from pathlib import Path
import subprocess
import sys
import unittest

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parents[1]))
sys.path.insert(0, str(HERE.parents[2] / 'payload' / 'agents' / 'lib'))
from relay.fake_screen import FakeScreen  # noqa: E402
from wb_relay import guard  # noqa: E402
from wb_relay.runtime import turns  # noqa: E402

PANE = '%1'
MAIL = '\n'.join(f'[relay → coder] a made-up message, line {n}' for n in range(8))   # seven line breaks: a label
SHORT = 'A made-up short message.\nSecond line.'                                    # shown as typed


class Wire:
    """tmux for the guard: records each write; the screen hears the paste and the Enter as a client would."""

    def __init__(self, screen, fail=None):
        self.screen, self.fail, self.writes, self.buffers = screen, fail or {}, [], {}

    def __call__(self, *args, input=None, check=True):
        what = args[0]
        if what in self.fail:
            raise subprocess.CalledProcessError(1, args)
        if what == 'load-buffer':
            self.buffers[args[args.index('-b') + 1]] = input
        elif what == 'paste-buffer':
            self.writes.append('paste')
            self.screen.paste(PANE, self.buffers.pop(args[args.index('-b') + 1]))
        elif what == 'send-keys':
            self.writes.append('enter')
            self.screen.pane(PANE)['shown'] = ''
        return subprocess.CompletedProcess(args, 0, '', '')


def typed(screen, text=MAIL, client='claude', mark=None, fail=None, veto=lambda: '', on_read=None):
    screen.pane(PANE)['client'] = client
    screen.on_read = on_read
    wire = Wire(screen, fail)
    seen = {}
    out = guard.Guard(wire, read=screen.read_frame, sleep=lambda s: None, quiet=0.0).type(
        PANE, client, text, veto=veto, mark=lambda instance: mark,
        before_paste=lambda instance: seen.setdefault('paste', instance),
        before_enter=lambda instance, number: seen.setdefault('enter', (instance, number)))
    return out, wire.writes, seen


def after_paste(change):
    """An on_read hook that changes the screen from the given reading after the paste on (readings 1 and 2 are the
    empty box before it)."""
    return lambda pane, count: change(count - 2) if count > 2 else None


class Clean(unittest.TestCase):
    def check(self, out, writes):
        self.assertNotIn('made-up', out.reason)   # never the screen's words
        self.assertLessEqual(writes.count('paste'), 1)
        if out.kind != 'entered':
            self.assertNotIn('enter', writes)


class Ordinary(Clean):
    def test_a_label_with_the_expected_count_is_entered_and_its_number_kept(self):
        screen = FakeScreen()
        out, writes, seen = typed(screen)
        self.assertEqual((out.kind, out.number, out.shown, writes), ('entered', 1, 'chip', ['paste', 'enter']))
        self.assertEqual(seen['enter'][1], 1)

    def test_a_short_text_shown_whole_is_entered(self):
        out, writes, _ = typed(FakeScreen(), SHORT, 'codex')
        self.assertEqual((out.kind, out.shown, writes), ('entered', 'raw', ['paste', 'enter']))

    def test_claude_is_given_three_line_breaks_so_every_text_is_a_label(self):
        # A text shown as typed scrolls out of a low or narrow box with its mark; a label is checked in any pane.
        for text in (SHORT, 'one made-up line', 'x' * 900, MAIL):
            with self.subTest(breaks=text.count('\n'), size=len(text)):
                screen = FakeScreen()
                wire = Wire(screen)
                pasted = []
                screen.paste = lambda pane, sent, client=None, hear=screen.paste: (pasted.append(sent), hear(pane, sent))
                screen.pane(PANE)['client'] = 'claude'
                out = guard.Guard(wire, read=screen.read_frame, sleep=lambda s: None, quiet=0.0).type(PANE, 'claude', text)
                self.assertEqual((out.kind, out.shown), ('entered', 'chip'), out.reason)
                self.assertEqual(pasted, [text + '\n' * max(0, 3 - text.count('\n'))])
                self.assertEqual(guard.KNOWN['opencode'].composed(text, None), text)

    def test_codex_is_padded_only_when_the_pane_is_too_low_for_the_text(self):
        words = ' '.join(['made-up'] * 50)                  # 399 characters: 3 rows at 160 columns, 13 at 38
        unpredictable = 'x' * 200                           # one word wider than the box
        for size, text, padded in (((160, 40), words, False), ((38, 26), words, False), ((38, 24), words, True),
                                   ((27, 26), words, True), ((38, 26), unpredictable, True),
                                   ((38, 26), 'y ' * 501, False)):
            with self.subTest(size=size, chars=len(text)):
                frame = guard.Frame((), size[0], size[1], 0, 0)
                sent = guard.KNOWN['codex'].composed(text, frame)
                self.assertEqual(sent, text + ' ' * (1001 - len(text)) if padded else text)

    def test_a_padded_text_is_the_relays_own_when_it_comes_back_with_or_without_the_padding(self):
        text = '[relay → coder] a made-up header\n\n' + 'made-up words ' * 30
        for client, frame in (('claude', None), ('codex', guard.Frame((), 27, 26, 0, 0))):
            sent = guard.KNOWN[client].composed(text if client == 'codex' else 'one made-up line', frame)
            typed_text = text if client == 'codex' else 'one made-up line'
            self.assertNotEqual(sent, typed_text)
            for back in (sent, sent.rstrip(), f'<pasted_content id="1">\n{sent}\n</pasted_content id="1">'):
                with self.subTest(client=client, back=len(back)):
                    self.assertTrue(turns.carries(back, typed_text))
                    if not back.startswith('<'):    # the digest knows no wrapper; the receipt does
                        self.assertEqual(turns.digest(back), turns.digest(typed_text))
                    self.assertFalse(turns.holds(back, typed_text))

    def test_every_client_takes_its_own_label_and_its_own_raw_text(self):
        for client in ('claude', 'codex', 'opencode'):
            for text in (MAIL, SHORT, 'x' * 1200 + '\nend'):
                with self.subTest(client=client, size=len(text)):
                    out, writes, _ = typed(FakeScreen(), text, client)
                    self.check(out, writes)
                    self.assertEqual(out.kind, 'entered', out.reason)

    def test_a_number_above_the_mark_is_accepted_even_when_numbers_skipped(self):
        screen = FakeScreen()
        screen.pane(PANE)['chips'] = 8          # the person pasted in between
        out, _, _ = typed(screen, mark=5)
        self.assertEqual((out.kind, out.number), ('entered', 9))

    def test_a_fresh_claudes_dim_placeholder_is_an_empty_box(self):
        screen = FakeScreen()
        screen.pane(PANE)['dim'] = True
        out, _, _ = typed(screen)
        self.assertEqual(out.kind, 'entered')


    def test_a_prompt_claude_suggests_after_a_turn_is_an_empty_box(self):
        # Seen in a small Haiku trial: after a turn Claude showed a dim suggested prompt in the box, and the relay waited
        # ten minutes on it as on a draft. One dim row with the cursor before it counts as empty.
        screen = FakeScreen()
        screen.pane(PANE)['dim'] = "check the made-up reply"
        out, _, _ = typed(screen)
        self.assertEqual(out.kind, 'entered')


class BeforeAnyWrite(Clean):
    """Nothing is written: the mail stays queued, with the reason."""

    def queued(self, screen, text=MAIL, client='claude', **kwargs):
        out, writes, seen = typed(screen, text, client, **kwargs)
        self.check(out, writes)
        self.assertEqual((out.kind, writes, seen), ('queued', [], {}), out.reason)
        return out

    def test_a_draft(self):
        screen = FakeScreen()
        screen.type(PANE, 'a made-up draft')
        self.assertIn('not empty', self.queued(screen).reason)

    def test_a_codex_draft_and_codex_dictation(self):
        screen = FakeScreen()
        screen.type(PANE, 'a made-up draft')
        self.assertIn('not empty', self.queued(screen, client='codex').reason)
        screen = FakeScreen()
        screen.pane(PANE)['dictation'] = True   # Codex's voice strip stands in the band above the box
        self.assertIn('not recognised', self.queued(screen, client='codex').reason)

    def test_a_codex_box_with_an_image_another_hint_or_no_cursor(self):
        for change, reason in (({'above': ['[Image #1]']}, 'not recognised'),
                               ({'dim': 'Ask something else'}, 'not the one this release knows'),
                               ({'cursor': False}, 'not empty'), ({'sure': False}, 'not empty')):
            with self.subTest(change=change):
                screen = FakeScreen()
                screen.pane(PANE).update(change)
                self.assertIn(reason, self.queued(screen, client='codex').reason)

    def test_codex_takes_the_cursor_only_from_a_flag_that_says_exactly_one(self):
        def frame(flag):
            values = {name: '0' for name in guard.FIELDS} | {'pane_width': '40', 'pane_height': '3', 'cursor_flag': flag}
            answer = '\t'.join(values[name] for name in guard.FIELDS if flag is not None or name != 'cursor_flag')
            return guard.read_frame(lambda *args: subprocess.CompletedProcess(args, 0, answer, ''), PANE, 'codex')
        for flag, shown, sure in (('1', True, True), ('0', False, False), ('', True, False), ('on', True, False),
                                  (None, True, False)):
            with self.subTest(flag=flag):
                read = frame(flag)
                self.assertEqual((read.cursor, read.sure), (shown, sure))

    def test_a_codex_paste_is_not_entered_once_the_cursor_flag_turns_unsure(self):
        screen = FakeScreen()
        out, writes, _ = typed(screen, SHORT, 'codex',
                               on_read=after_paste(lambda n: screen.pane(PANE).update(sure=False)))
        self.check(out, writes)
        self.assertNotEqual(out.kind, 'entered', out.reason)
        self.assertEqual(writes, ['paste'])

    def test_dim_text_that_is_not_the_placeholder(self):
        screen = FakeScreen()
        screen.type(PANE, '\x1b[2mmade-up speech\x1b[0m')
        self.queued(screen)

    def test_a_dim_suggestion_while_dictation_shows_is_not_empty(self):
        screen = FakeScreen()
        screen.pane(PANE).update(dim='made-up words', dictation=True)
        self.assertIn('dictation', self.queued(screen).reason)

    def test_bright_text_before_dim_words_is_not_empty(self):
        screen = FakeScreen()
        screen.type(PANE, 'kept words \x1b[2mmade-up interim words\x1b[0m')
        self.assertIn('not empty', self.queued(screen).reason)

    def test_dictation_listening(self):
        screen = FakeScreen()
        screen.pane(PANE)['dictation'] = True
        self.assertIn('dictation', self.queued(screen).reason)

    def test_copy_mode(self):
        screen = FakeScreen()
        screen.pane(PANE)['mode'] = True
        self.queued(screen)

    def test_a_shell_in_the_pane(self):
        screen = FakeScreen()
        screen.pane(PANE)['command'] = 'bash'
        self.queued(screen)

    def test_an_unknown_client_process(self):
        screen = FakeScreen()
        screen.pane(PANE)['instance'] = ''
        self.queued(screen)

    def test_the_box_changing_between_its_two_checks(self):
        screen = FakeScreen()
        self.queued(screen, on_read=lambda pane, count: screen.type(PANE, 'k') if count == 2 else None)

    def test_a_torn_reading(self):
        self.queued(FakeScreen(), on_read=lambda pane, count: 'torn')

    def test_a_text_with_control_characters(self):
        self.assertTrue(self.queued(FakeScreen(), 'a\x1b[201~b').unsupported)
        # Claude shows one line of more than 800 characters as a label with no count; the relay never sends it so.
        with self.assertRaises(guard.Unsupported):
            guard.expectation('claude', 'x' * 900)

    def test_a_veto_before_the_paste(self):
        self.queued(FakeScreen(), veto=lambda: 'a click of yours came in')

    def test_hidden_rows(self):
        screen = FakeScreen()
        original = screen.bordered

        def bordered(mark, shown, dim):
            rows, cx, cy = original(mark, shown, dim)
            rows[cy + 1] = '─' * 20 + ' ↑ 2 more ' + '─' * 20
            return rows, cx, cy
        screen.bordered = bordered
        self.assertIn('hidden', self.queued(screen).reason)


class AfterAPossiblePaste(Clean):
    """A paste may be in the box and Enter is not pressed: held."""

    def held(self, on_read=None, text=MAIL, client='claude', **kwargs):
        screen = FakeScreen()
        out, writes, seen = typed(screen, text, client, on_read=on_read and on_read(screen), **kwargs)
        self.check(out, writes)
        self.assertEqual((out.kind, writes), ('held', ['paste']), out.reason)
        self.assertNotIn('enter', seen)
        return out

    def test_a_stale_empty_frame_then_the_label_then_an_extra_space(self):
        def change(screen):
            state = screen.pane(PANE)

            def at(n):
                if n == 1:
                    state['saved'], state['shown'] = state['shown'], ''
                elif n == 2:
                    state['shown'] = state.pop('saved')
                elif n == 3:
                    state['shown'] += ' '
            return after_paste(at)
        self.held(change)

    def test_the_label_then_dim_speech(self):
        self.held(lambda screen: after_paste(lambda n: screen.type(PANE, '\x1b[2m made-up\x1b[0m') if n == 2 else None))

    def test_a_second_label(self):
        self.held(lambda screen: after_paste(lambda n: screen.paste(PANE, MAIL) if n == 1 else None))

    def test_a_number_not_above_the_mark(self):
        self.assertIn('not a new paste', self.held(mark=1).reason)

    def test_the_number_changing_within_the_delivery(self):
        def change(screen):
            state = screen.pane(PANE)
            return after_paste(lambda n: state.update(shown=state['shown'].replace('#1 ', '#2 ')) if n == 2 else None)
        self.held(change)

    def test_a_wrong_count(self):
        def change(screen):
            state = screen.pane(PANE)
            return after_paste(lambda n: state.update(shown=state['shown'].replace('+7 ', '+6 ')) if n == 1 else None)
        self.held(change)

    def test_the_cursor_moving_alone(self):
        def change(screen):
            original = screen.bordered

            def at(n):
                if n == 2:
                    def bordered(mark, shown, dim):
                        rows, cx, cy = original(mark, shown, dim)
                        return rows, cx - 3, cy
                    screen.bordered = bordered
            return after_paste(at)
        self.held(change)

    def test_a_late_question_or_a_mode_switch(self):
        self.held(lambda screen: after_paste(lambda n: screen.pane(PANE).update(mode=True) if n == 2 else None))
        self.held(lambda screen: after_paste(lambda n: screen.pane(PANE).update(command='bash') if n == 2 else None))

    def test_another_program_in_the_pane(self):
        self.held(lambda screen: after_paste(lambda n: screen.restart(PANE) if n == 1 else None))

    def test_an_early_submit(self):
        self.held(lambda screen: after_paste(lambda n: screen.pane(PANE).update(shown='') if n == 2 else None))

    def test_dictation_after_the_paste(self):
        self.held(lambda screen: after_paste(lambda n: screen.pane(PANE).update(dictation=True) if n == 2 else None))

    def test_an_image_or_the_voice_strip_appearing_after_the_paste(self):
        for change in ({'above': ['[Image #1]']}, {'dictation': True}):
            with self.subTest(change=change):
                self.held(lambda screen: after_paste(lambda n: screen.pane(PANE).update(change) if n == 1 else None),
                          text=SHORT, client='codex')

    def test_a_veto_between_paste_and_enter(self):
        calls = []
        self.held(veto=lambda: '' if not calls.append(1) and len(calls) == 1 else 'paused')

    def test_tmux_failing_during_the_paste(self):
        screen = FakeScreen()
        out, writes, seen = typed(screen, fail={'paste-buffer'})
        self.assertEqual((out.kind, writes, 'paste' in seen), ('held', [], True))

    def test_a_tall_codex_text_is_given_the_labels_size_and_one_that_scrolls_all_the_same_is_held(self):
        text = '\n'.join(f'r{n}' for n in range(30))
        out, writes, _ = typed(FakeScreen(height=12), text, 'codex')
        self.assertEqual((out.kind, out.shown, writes), ('entered', 'chip', ['paste', 'enter']))
        screen = FakeScreen()                               # a Codex that shows fewer rows than the measured ones
        draw = screen.codex
        screen.codex = lambda shown, dim, above=(): draw('r29 \x1b[2m↑\x1b[0m' if shown else shown, dim, above)
        out, writes, _ = typed(screen, text, 'codex')
        self.assertEqual((out.kind, writes), ('held', ['paste']), out.reason)


class Enter(Clean):
    def test_tmux_failing_on_enter_is_uncertain_never_sent_twice(self):
        out, writes, seen = typed(FakeScreen(), fail={'send-keys'})
        self.assertEqual((out.kind, out.uncertain, writes), ('entered', True, ['paste']))
        self.assertIn('enter', seen)

    def test_an_equal_count_substitution_before_the_first_check_is_not_caught(self):
        """The stated limit: the person's own paste of the same size replacing the relay's before the first check is
        entered. What proves a delivery is still the turn's own words (the runtime tests: no false receipt)."""
        def change(screen):
            state = screen.pane(PANE)
            return after_paste(lambda n: state.update(shown=state['shown']) if n == 1 else None)
        screen = FakeScreen()
        out, _, _ = typed(screen, on_read=change(screen))
        self.assertEqual(out.kind, 'entered')


class Fits(unittest.TestCase):
    def test_breaks_take_a_space_a_line_break_or_nothing_at_a_full_row(self):
        text = 'aaaa bbbb cccc'
        self.assertTrue(guard.fits(['aaaa', 'bbbb', 'cccc'], text, 10))
        self.assertTrue(guard.fits(['aaaa bbb', 'b cccc'], text, 10))
        self.assertFalse(guard.fits(['aaaa bb', 'bb cccc'], text, 10))   # a break mid-word in a row not full
        self.assertFalse(guard.fits(['aaaa', '', 'bbbb cccc'], text, 10))
        self.assertFalse(guard.fits(['aaaa', 'bbbb', 'cccc', 'x'], text, 10))

    def test_a_last_row_filled_to_the_edge_leaves_the_cursor_on_the_last_column(self):
        # A row filled to the pane's edge leaves the cursor on the last column (a terminal's pending wrap), not one
        # past it. Codex lays out its own rows and cursor: test_frames.py.
        width, text = 20, 'x' * 18 + ' ' + 'y' * 18
        rows = ('', '─' * width, '❯\xa0' + 'x' * 18, '  ' + 'y' * 18, '─' * width, '')
        box = guard.Box(tuple(r[2:] for r in rows[2:4]), 2, 2, rows[2:4])
        client = guard.KNOWN['claude']
        for cursor, shown in (((width - 1, 3), True), ((5, 3), False), ((2, 4), False)):
            frame = guard.Frame(rows, width, len(rows), *cursor)
            self.assertEqual(client.raw_shown(frame, box, guard.Expect('raw', text=text)), shown, cursor)


    def test_a_label_wrapped_over_rows_counts_only_whole_and_with_the_cursor_after_it(self):
        # Four agents side by side in one window leave a pane 27 columns wide: Claude's label then takes two rows,
        # and the guard held every first brief in the offline suite's two-pairs test.
        claude, width = guard.KNOWN['claude'], 19          # the box is 17 columns: a row of 15 or more is full
        expect = claude.expect(MAIL)                       # '[Pasted text #{n} +7 lines]'

        def number(first, second, cursor):
            rows = ('', '─' * width, '❯\xa0' + first, '  ' + second, '─' * width, '')
            frame = guard.Frame(rows, width, len(rows), *cursor)
            return claude.chip_number(frame, claude.box(frame), expect)

        self.assertEqual(number('[Pasted text #12', '+7 lines]', (11, 3)), 12)     # broken at a space
        self.assertEqual(number('[Pasted text #1', '2 +7 lines]', (13, 3)), 12)    # cut at a full row, mid-number
        self.assertIsNone(number('[Pasted text #12', '+7 lines] x', (13, 3)))      # something after it
        self.assertIsNone(number('[Pasted text #12', '+6 lines]', (11, 3)))        # a wrong count
        self.assertIsNone(number('[Pasted te', 'xt #12 +7 lines]', (18, 3)))        # a break mid-word, row not full
        self.assertIsNone(number('[Pasted text #12', '+7 lines]', (5, 3)))         # the cursor elsewhere

    def test_a_label_the_client_wrapped_in_a_narrow_pane_is_entered(self):
        for width in (22, 27):   # wrapped over two rows; one row filled to the edge
            with self.subTest(width=width):
                out, writes, _ = typed(FakeScreen(width=width))
                self.assertEqual((out.kind, out.number, out.shown, writes), ('entered', 1, 'chip', ['paste', 'enter']))


if __name__ == '__main__':
    unittest.main(verbosity=2)
