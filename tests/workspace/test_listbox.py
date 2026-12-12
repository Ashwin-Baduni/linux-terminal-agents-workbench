#!/usr/bin/env python3
"""The Workspace's list dialog (listbox.py) behaves like zenity's list: it is driven with real key presses on a
virtual display (an Xvfb of its own from support.virtual_display(), never the live screen; needs xvfb and xdotool,
and skips without them).
Run: tests/run.py palette (or run this file directly)."""
import collections
import importlib.util
import json
import os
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
        # The plain words of the chosen row are rose like its bar, as the standard and the README demos show. The
        # stylesheet's rule for the message area's labels once outranked the row's colour and left them white
        # (photographs of the real dialogs, 2026-12-12); GTK's computed colour shows which rule won.
        spec = {'title': 'Pick', 'rows': [['a', 'First row'], ['b', 'Second row'], ['c', 'Third row']], 'ok': 'Choose'}
        rows = self.reported(spec, 'rows')
        self.assertEqual({colour for selected, colour in rows if selected}, {palette.ROLES['you']}, rows)
        self.assertEqual({colour for selected, colour in rows if not selected}, {palette.TEXT}, rows)

    @unittest.skipUnless(shutil.which('ffmpeg'), 'needs ffmpeg to photograph the virtual display')
    def test_a_photograph_shows_the_chosen_rows_words_in_rose(self):
        # The same on the screen itself: right of the chosen row's rose bar, its words are rose too.
        spec = {'title': 'Pick', 'rows': [['a', 'Chosen words here'], ['b', 'Other']], 'ok': 'Choose'}
        _, frame = self.reported(spec, 'rows', photograph=True)
        pixels = [tuple(frame[i:i + 3]) for i in range(0, len(frame), 3)]
        rose = palette.rgb(palette.ROLES['you'])
        points = [(n % SCREEN[0], n // SCREEN[0]) for n, pixel in enumerate(pixels)
                  if sum(abs(a - b) for a, b in zip(pixel, rose)) <= 30]
        self.assertTrue(points, 'no rose on the screen: the chosen row has no bar')
        left = min(x for x, _ in points)
        bar = [y for x, y in points if x <= left + 2]
        words = [(x, y) for x, y in points if x > left + 5 and min(bar) <= y <= max(bar)]
        ink = collections.Counter(pixels[y * SCREEN[0] + x] for x in range(left + 6, left + 240)
                                  for y in range(min(bar), max(bar) + 1) if sum(pixels[y * SCREEN[0] + x]) > 450)
        shown = '#%02x%02x%02x' % ink.most_common(1)[0][0] if ink else 'nothing'
        self.assertGreater(len(words), 30, f'the chosen row\'s words are drawn mostly in {shown}, not rose')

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


if __name__ == '__main__':
    unittest.main()
