#!/usr/bin/env python3
"""The Workspace's list dialog (listbox.py) behaves like zenity's list: it is driven with real key presses on a
virtual display (an Xvfb of its own from support.virtual_display(), never the live screen; needs xvfb and xdotool,
and skips without them).
Run: tests/run.py palette (or run this file directly)."""
import importlib.util
import json
import os
import re
import shutil
import subprocess
import sys
import time
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import support  # noqa: E402

HOME = support.home()   # the staged home, never the real one
LISTBOX = Path(os.environ.get('WORKSPACE_LISTBOX', HOME / '.local/share/workspace/listbox.py'))
DISPLAY = None   # the class's own virtual display, set in setUpClass
SCREEN = (900, 600)
_spec = importlib.util.spec_from_file_location('palette_for_listbox', HOME / '.local/share/workspace/palette.py')
palette = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(palette)


def pinned_chosen_fill():
    """The chosen row's fill as manifests/standards-allowlist.toml pins the stylesheet's rule: the independent value
    the photograph is checked against, so no colour is written in this test (decision: chosen-row-fill)."""
    import tomllib
    allow = tomllib.loads((support.REPO / 'manifests/standards-allowlist.toml').read_text())
    entry = next(e for e in allow['colour'] if e['path'] == 'payload/workspace/dialog-theme/gtk-4.0/gtk.css')
    line = next(l for l in entry['allow'] if l.startswith('columnview > listview > row:selected'))
    return re.search(r'background-color:\s*([^;\s]+)', line)[1]


def themed_env():
    spec = importlib.util.spec_from_file_location('workspace', HOME / '.local/share/workspace/workspace.py')
    ws = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(ws)
    env = dict(ws.themed() or os.environ, DISPLAY=DISPLAY, GDK_BACKEND='x11')
    env.pop('WAYLAND_DISPLAY', None)
    return env


@unittest.skipUnless(shutil.which('Xvfb') and shutil.which('xdotool'), 'needs Xvfb and xdotool')
class Listbox(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        global DISPLAY
        DISPLAY = cls.enterClassContext(support.virtual_display(f'{SCREEN[0]}x{SCREEN[1]}x24')).name   # stopped after the class
        cls.env = themed_env()

    def run_dialog(self, keys=(), click=None, spec=None, typed=None):
        spec = spec or {'title': 'Pick', 'text': 'Which <b>one</b>?', 'rows': [['a', 'First'], ['b', 'Second'], ['c', 'Third']],
                        'ok': 'Choose', 'extra': ['Back'], 'width': 520, 'height': 330}
        proc = subprocess.Popen([sys.executable, str(LISTBOX)], env=self.env, stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                                stderr=subprocess.DEVNULL, text=True)
        proc.stdin.write(json.dumps(spec))
        proc.stdin.close()
        time.sleep(2.0)
        xenv = dict(os.environ, DISPLAY=DISPLAY)
        if typed:
            subprocess.run(['xdotool', 'type', '--delay', '30', typed], env=xenv, check=False)
            time.sleep(0.3)
        if click:
            subprocess.run(['xdotool', 'mousemove', str(click[0]), str(click[1]), 'click', '1'], env=xenv, check=False)
        for key in keys:
            subprocess.run(['xdotool', 'key', key], env=xenv, check=False)
            time.sleep(0.3)
        try:
            out, _ = proc.communicate(timeout=5)
        except subprocess.TimeoutExpired:
            proc.kill()
            self.fail('the dialog did not close')
        return proc.returncode, out.strip()

    def test_enter_picks_the_first_row(self):
        self.assertEqual(self.run_dialog(['Return']), (0, 'a'))

    def test_arrow_down_then_enter_picks_the_second(self):
        self.assertEqual(self.run_dialog(['Down', 'Return']), (0, 'b'))

    def test_escape_cancels_and_prints_nothing(self):
        self.assertEqual(self.run_dialog(['Escape']), (1, ''))

    def test_back_prints_its_label(self):
        # The buttons are Cancel, Choose, Back, as in zenity; Back is the third, at the right.
        self.assertEqual(self.run_dialog(click=(417, 283)), (1, 'Back'))

    def test_a_row_with_markup_is_shown_not_broken(self):
        spec = {'title': '<span foreground="#6cf3dc"><b>Researcher</b></span>', 'text': '',
                'rows': [['x', '<span foreground="#cba6f7"><b>orchestrator</b></span> · Agent 1']], 'ok': 'Choose'}
        self.assertEqual(self.run_dialog(['Return'], spec=spec), (0, 'x'))

    def test_a_form_prints_what_was_typed(self):
        spec = {'title': 'The <span foreground="#cba6f7"><b>orchestrator</b></span> asks', 'text': 'May I?',
                'fields': [{'label': 'Your answer', 'multiline': True}], 'ok': 'Send answer', 'width': 640, 'height': 420}
        # Cancel | Send answer, the main button at the right half of a 640-wide box.
        self.assertEqual(self.run_dialog(spec=spec, typed='yes, go ahead', click=(468, 300)), (0, 'yes, go ahead'))

    def test_a_cancelled_form_prints_nothing(self):
        spec = {'title': 'Task', 'fields': [{'label': 'Task', 'multiline': True}], 'ok': 'Start', 'width': 640}
        self.assertEqual(self.run_dialog(['Escape'], spec=spec), (1, ''))

    def reported(self, spec, what='buttons', photograph=False):
        """What the dialog reports about itself (LISTBOX_REPORT): 'buttons', the class each button got, or 'rows', the
        text colour GTK computed for each drawn row. With photograph, also the screen as raw RGB. Then Escape."""
        env = dict(self.env, LISTBOX_REPORT='1')
        proc = subprocess.Popen([sys.executable, str(LISTBOX)], env=env, stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                                stderr=subprocess.PIPE, text=True)
        proc.stdin.write(json.dumps(spec))
        proc.stdin.close()
        xenv = dict(os.environ, DISPLAY=DISPLAY)
        subprocess.run(['xdotool', 'mousemove', '899', '599'], env=xenv, check=False)  # No button under the pointer.
        time.sleep(2.0)
        frame = photograph and subprocess.run(
            ['ffmpeg', '-loglevel', 'error', '-f', 'x11grab', '-video_size', f'{SCREEN[0]}x{SCREEN[1]}', '-draw_mouse', '0',
             '-i', DISPLAY, '-frames:v', '1', '-f', 'rawvideo', '-pix_fmt', 'rgb24', '-'],
            env=xenv, capture_output=True, timeout=30, check=True).stdout
        subprocess.run(['xdotool', 'key', 'Escape'], env=xenv, check=False)
        try:
            _, err = proc.communicate(timeout=5)
        except subprocess.TimeoutExpired:
            proc.kill()
            self.fail('the dialog did not close')
        line = next((l for l in err.splitlines() if l.startswith(what + ': ')), what + ': {}')
        found = json.loads(line[len(what) + 2:])
        return (found, frame) if photograph else found

    def buttons_of(self, spec):
        return self.reported(spec)

    def test_each_button_gets_the_colour_of_what_it_does(self):
        # Open/Choose/Start/Send blue, New/Create/OK/Yes green, Cancel/No/Close/Keep amber,
        # Back/Other plain; the stylesheet gives each a faint edge and turns every button rose under the pointer.
        found = self.buttons_of({'title': 'Workspaces', 'rows': [['a', 'A']], 'ok': 'Open', 'extra': ['New']})
        self.assertEqual(found, {'Cancel': 'hold', 'Open': 'go', 'New': 'yes'})
        found = self.buttons_of({'title': 'Step', 'rows': [['a', 'A']], 'ok': 'Choose', 'extra': ['Back']})
        self.assertEqual(found, {'Cancel': 'hold', 'Choose': 'go', 'Back': 'plain'})

    def test_the_chosen_row_reads_in_rose_and_the_others_in_white(self):
        # The plain words of the chosen row are rose on its clearer fill, as the standard and the README demos show. The
        # stylesheet's rule for the message area's labels once outranked the row's colour and left them white
        # (photographs of the real dialogs, 2026-12-12); GTK's computed colour shows which rule won.
        spec = {'title': 'Pick', 'rows': [['a', 'First row'], ['b', 'Second row'], ['c', 'Third row']], 'ok': 'Choose'}
        rows = self.reported(spec, 'rows')
        self.assertEqual({colour for selected, colour in rows if selected}, {palette.ROLES['you']}, rows)
        self.assertEqual({colour for selected, colour in rows if not selected}, {palette.TEXT}, rows)

    @unittest.skipUnless(shutil.which('ffmpeg'), 'needs ffmpeg to photograph the virtual display')
    def test_a_photograph_shows_the_chosen_row_by_its_fill_and_rose_words_with_no_bar(self):
        # The same on the screen itself (decision: chosen-row-fill): the chosen row is a broad band of the pinned fill,
        # its plain words rose and its role word in the role's colour; no rose column stands at either inner margin
        # of the band, where the bar was; the other row has no fill. The pointer stays parked off the dialog.
        fill = palette.rgb(pinned_chosen_fill())
        rose, role = palette.rgb(palette.ROLES['you']), palette.rgb(palette.ROLES['orchestrator'])
        spec = {'title': 'Pick', 'ok': 'Choose',
                'rows': [['a', palette.pango('Chosen words here · orchestrator')], ['b', 'Other plain words']]}
        _, frame = self.reported(spec, 'rows', photograph=True)
        width = SCREEN[0]

        def at(x, y):
            return tuple(frame[(y * width + x) * 3:(y * width + x) * 3 + 3])

        def near(pixel, colour, tolerance):
            return sum(abs(a - b) for a, b in zip(pixel, colour)) <= tolerance

        band = [y for y in range(SCREEN[1]) if sum(near(at(x, y), fill, 3) for x in range(width)) >= 200]
        self.assertTrue(band, 'no broad band of the pinned fill: the chosen row does not have the clearer fill')
        top, bottom = min(band), max(band)
        self.assertEqual(band, list(range(top, bottom + 1)), 'the fill is not one band')
        self.assertTrue(20 <= bottom - top + 1 <= 64, f'a band {bottom - top + 1} pixels high is not one row')
        xs = [x for x in range(width) if near(at(x, top + (bottom - top) // 2), fill, 3)]
        left, right = min(xs), max(xs)
        margins = [(x, y) for y in band for x in [*range(left - 4, left + 5), *range(right - 4, right + 5)]
                   if near(at(x, y), rose, 60)]
        self.assertEqual(margins, [], 'a rose column at an inner margin of the chosen row: the bar is back')
        inside = [at(x, y) for y in band for x in range(left + 6, right - 5)]
        self.assertGreater(sum(near(pixel, rose, 30) for pixel in inside), 30, "the chosen row's words are not rose")
        self.assertGreater(sum(near(pixel, role, 30) for pixel in inside), 10, 'the role word lost its colour')
        below = range(bottom + 1, min(SCREEN[1], bottom + 41))
        self.assertLess(max(sum(near(at(x, y), fill, 3) for x in range(width)) for y in below), 50,
                        'the other row has the fill too')

    def test_a_question_answers_with_its_two_buttons(self):
        spec = {'title': '', 'text': 'End this relay?', 'ok': 'Unpair', 'cancel': 'Keep the relay'}
        self.assertEqual(self.run_dialog(['Return'], spec=spec), (0, ''))
        self.assertEqual(self.run_dialog(['Escape'], spec=spec), (1, ''))
        self.assertEqual(self.buttons_of(spec), {'Keep the relay': 'hold', 'Unpair': 'go'})

    def test_a_note_has_only_ok(self):
        spec = {'title': '', 'text': 'Saved at 17:35.', 'ok': 'OK', 'cancel': None}
        self.assertEqual(self.buttons_of(spec), {'OK': 'yes'})
        self.assertEqual(self.run_dialog(['Return'], spec=spec), (0, ''))

    def test_without_a_named_display_it_exits_3_at_once(self):
        # 2026-12-12: with no DISPLAY or WAYLAND_DISPLAY, GTK fell back to the desktop's Wayland socket and sixteen test
        # dialogs opened on the real screen. Now it refuses before GTK picks a screen; the caller shows zenity.
        env = {k: v for k, v in self.env.items() if k not in ('DISPLAY', 'WAYLAND_DISPLAY')}
        started = time.time()
        result = subprocess.run([sys.executable, str(LISTBOX)], env=env, input=json.dumps({'title': 'x', 'rows': [['a', 'A']]}),
                                text=True, capture_output=True, timeout=10)
        self.assertEqual(result.returncode, 3)
        self.assertLess(time.time() - started, 5)

    def test_a_display_that_cannot_be_reached_shows_nothing_and_collects_nothing(self):
        # A named screen GTK cannot open (init_check() still says yes): zenity could not show anything there either, so
        # this is Cancel (exit 1) with nothing printed, as before; exit 3 would send the caller to a zenity that fails.
        env = dict({k: v for k, v in self.env.items() if k != 'DISPLAY'}, WAYLAND_DISPLAY='no-screen')
        spec = {'title': 'x', 'text': '', 'question': 'Which?', 'fields': [{'label': 'Your answer', 'multiline': True}]}
        result = subprocess.run([sys.executable, str(LISTBOX)], env=env, input=json.dumps(spec),
                                text=True, capture_output=True, timeout=10)
        self.assertEqual((result.returncode, result.stdout), (1, ''))
        self.assertIn('cannot be reached', result.stderr)

    def test_a_window_that_fails_to_build_on_a_real_screen_exits_3_not_cancel(self):
        # A failure inside the window's building ended as exit 1, read as Cancel, so an answer box that never appeared
        # collected no answer and zenity was never tried; exit 3 sends the caller to zenity.
        spec = {'title': 'x', 'text': '', 'question': 'Which?', 'width': 'not-a-number',
                'fields': [{'label': 'Your answer', 'multiline': True}]}
        result = subprocess.run([sys.executable, str(LISTBOX)], env=self.env, input=json.dumps(spec),
                                text=True, capture_output=True, timeout=20)
        self.assertEqual((result.returncode, result.stdout), (3, ''), result.stderr)


# A question longer than any label could show (decision: plain-and-true-views): prose, an indented list, a long token
# with no break in it, characters markup would swallow, and a last line that decides the answer.
LONG_QUESTION = ('Before I change the import, here is what I found.\n\n'
                 + 'The two sources disagree on the dates of the archived rows, and the totals differ by a few rows. ' * 24
                 + '\n  - indented: keep the order of the rows as they came\n'
                 + 'token:' + 'x' * 400 + '\n'
                 + 'Markup must stay as written: <b>not bold</b> & <i>not italic</i> <span weight="bold">x</span>\n'
                 + 'More context. ' * 60 + '\nLAST LINE: answer yes to keep the archived rows, or no to drop them?')


def staged_modules():
    """The menu and the relay's pickers as the staged home has them."""
    for folder in (HOME / '.local/share/workspace', HOME / '.local/share/workbench/lib/current'):
        if str(folder) not in sys.path:
            sys.path.insert(0, str(folder))
    import menu
    from wb_relay import pickers
    return menu, pickers


@unittest.skipUnless(shutil.which('Xvfb') and shutil.which('xdotool'), 'needs Xvfb and xdotool')
class WholeQuestion(unittest.TestCase):
    """The question an agent asks is shown whole in the answer box, on both of its paths (the Workspace menu's answer
    box and agent-pair's relay controls): a part that scrolls, the last line reachable, the answer keeping the focus,
    and the window on the screen (decision: plain-and-true-views)."""

    @classmethod
    def setUpClass(cls):
        global DISPLAY
        DISPLAY = cls.enterClassContext(support.virtual_display(f'{SCREEN[0]}x{SCREEN[1]}x24')).name
        cls.env = themed_env()

    def spec_from_menu(self, question):
        menu, _ = staged_modules()
        found = []
        ws = type('Ws', (), {'own_dialog': staticmethod(lambda spec: (found.append(spec), (1, ''))[1]),
                             'markup': staticmethod(lambda text: text)})()
        menu.form(ws, 'Relay 1 · The auditor asks', 'Auditor asks you', ['Your answer'], 'Send answer', question=question)
        return found[0]

    def spec_from_pickers(self, question):
        _, pickers = staged_modules()
        found, real = [], pickers.run_listbox
        pickers.run_listbox = lambda listbox, spec: (found.append(spec), None)[1]
        try:
            os.environ.setdefault('WORKSPACE_LISTBOX', str(LISTBOX))
            pickers.answer_box('The auditor asks', question)
        finally:
            pickers.run_listbox = real
        return found[0]

    def shown(self, spec, scroll=True):
        """Show the spec in the real dialog, turn the mouse wheel over the question, then Escape: its report."""
        proc = subprocess.Popen([sys.executable, str(LISTBOX)], env=dict(self.env, LISTBOX_REPORT='1'),
                                stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
        proc.stdin.write(json.dumps(spec))
        proc.stdin.close()
        xenv = dict(os.environ, DISPLAY=DISPLAY)
        time.sleep(2.0)
        found = subprocess.run(['xdotool', 'search', '--sync', '--name', spec['window_title'], 'getwindowgeometry',
                                '--shell'], env=xenv, capture_output=True, text=True, timeout=10).stdout
        geometry = dict(line.split('=') for line in found.split() if '=' in line)
        if scroll and geometry:
            x, y = int(geometry['X']) + int(geometry['WIDTH']) // 2, int(geometry['Y']) + 140
            subprocess.run(['xdotool', 'mousemove', str(x), str(y)], env=xenv, check=False)
            for _ in range(8):
                subprocess.run(['xdotool', 'click', '--repeat', '20', '--delay', '10', '5'], env=xenv, check=False)
            time.sleep(0.5)
        subprocess.run(['xdotool', 'key', 'Escape'], env=xenv, check=False)
        try:
            _, err = proc.communicate(timeout=10)
        except subprocess.TimeoutExpired:
            proc.kill()
            self.fail('the dialog did not close')
        line = next((l for l in err.splitlines() if l.startswith('question: ')), None)
        self.assertIsNotNone(line, err)
        return json.loads(line[len('question: '):]), geometry

    def test_a_long_question_is_shown_whole_and_its_last_line_can_be_read_on_both_paths(self):
        for path in ('menu', 'pickers'):
            spec = getattr(self, 'spec_from_' + path)(LONG_QUESTION)
            with self.subTest(path=path):
                self.assertEqual(spec['question'], LONG_QUESTION)            # never cut, never escaped twice
                self.assertNotIn('…', json.dumps(spec))
                report, geometry = self.shown(spec)
                self.assertEqual(report['text'], LONG_QUESTION)              # markup shown as written
                self.assertTrue(report['scrolls'])
                self.assertTrue(report['last_line_in_view'], 'the last line was not reached by scrolling')
                self.assertTrue(report['focus_on_answer'])
                self.assertLessEqual(int(geometry['HEIGHT']), SCREEN[1])     # heading and buttons on the screen

    def test_a_short_question_takes_its_natural_height_and_needs_no_scrolling(self):
        spec = self.spec_from_menu('Should archived rows count as well?')
        report, _ = self.shown(spec, scroll=False)
        self.assertEqual(report['text'], 'Should archived rows count as well?')
        self.assertFalse(report['scrolls'])
        self.assertTrue(report['last_line_in_view'])
        self.assertTrue(report['focus_on_answer'])

    def test_the_answer_typed_is_still_what_is_printed(self):
        spec = self.spec_from_menu(LONG_QUESTION)
        proc = subprocess.Popen([sys.executable, str(LISTBOX)], env=self.env, stdin=subprocess.PIPE,
                                stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, text=True)
        proc.stdin.write(json.dumps(spec))
        proc.stdin.close()
        time.sleep(2.0)
        xenv = dict(os.environ, DISPLAY=DISPLAY)
        subprocess.run(['xdotool', 'type', '--delay', '30', 'yes, keep them'], env=xenv, check=False)
        time.sleep(0.3)
        found = subprocess.run(['xdotool', 'search', '--sync', '--name', spec['window_title'], 'getwindowgeometry',
                                '--shell'], env=xenv, capture_output=True, text=True, timeout=10).stdout
        g = {key: int(value) for key, value in (line.split('=') for line in found.split() if '=' in line)}
        # Cancel | Send answer along the bottom: the main button is in the right half.
        subprocess.run(['xdotool', 'mousemove', str(g['X'] + g['WIDTH'] * 3 // 4), str(g['Y'] + g['HEIGHT'] - 30),
                        'click', '1'], env=xenv, check=False)
        out, _ = proc.communicate(timeout=10)
        self.assertEqual((proc.returncode, out.strip()), (0, 'yes, keep them'))


if __name__ == '__main__':
    unittest.main()
