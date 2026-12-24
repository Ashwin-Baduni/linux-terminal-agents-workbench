#!/usr/bin/env python3
"""The Workspace's list dialog (listbox.py) behaves like zenity's list: it is driven with real key presses on a
virtual display (an Xvfb of its own from support.virtual_display(), never the live screen; needs xvfb and xdotool,
and skips without them).
Run: tests/run.py palette (or run this file directly)."""
import html
import importlib.util
import json
import os
import re
import select
import shutil
import subprocess
import sys
import tempfile
import time
import unittest
from pathlib import Path
from unittest import mock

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
        # The Workspaces list's four (decision: workspaces-kept-and-pinned): Pin and Unpin purple.
        for label in ('Pin', 'Unpin'):
            found = self.buttons_of({'title': 'Workspaces', 'rows': [['a', 'A']], 'ok': 'Open', 'extra': ['New', label]})
            self.assertEqual(found, {'Cancel': 'hold', 'Open': 'go', 'New': 'yes', label: 'pin'})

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
        # A box nobody asked for says instead that it was not shown (3): "Cancel" would mean he had closed it.
        result = subprocess.run([sys.executable, str(LISTBOX)], env=env, input=json.dumps({**spec, 'opened': True}),
                                text=True, capture_output=True, timeout=10)
        self.assertEqual((result.returncode, result.stdout), (3, ''), result.stderr)

    def test_a_window_that_fails_to_build_on_a_real_screen_exits_3_not_cancel(self):
        # A failure inside the window's building ended as exit 1, read as Cancel, so an answer box that never appeared
        # collected no answer and zenity was never tried; exit 3 sends the caller to zenity.
        spec = {'title': 'x', 'text': '', 'question': 'Which?', 'width': 'not-a-number',
                'fields': [{'label': 'Your answer', 'multiline': True}]}
        result = subprocess.run([sys.executable, str(LISTBOX)], env=self.env, input=json.dumps(spec),
                                text=True, capture_output=True, timeout=20)
        self.assertEqual((result.returncode, result.stdout), (3, ''), result.stderr)


TALL = (1280, 1000)   # the pin cases: a list 468 px high in a window that grows to hold it


def pin_spec(count=4, pinned=(0, 2), eligible=None, select=None, **more):
    """The Workspaces list's shape: rows r00 … with three cells, New, then the Pin / Unpin button (pin_action)."""
    ids = [f'r{n:02d}' for n in range(count)]
    eligible = ids if eligible is None else [ids[n] for n in eligible]
    first = select if select is not None else ids[0]
    spec = {'title': 'Workspaces', 'window_title': 'Workspaces', 'text': 'Pick one.', 'ok': 'Open', 'width': 980,
            'height': 470, 'list_max': 468,
            'rows': [[i, f'project-{i}', '2 hours ago', '~/projects'] for i in ids],
            'extra': ['New', 'Unpin' if ids.index(first) in pinned else 'Pin'],
            'pin_action': {'extra': 1, 'pinned': [ids[n] for n in pinned], 'eligible': eligible, 'select': select}}
    spec.update(more)
    return spec


@unittest.skipUnless(shutil.which('Xvfb') and shutil.which('xdotool'), 'needs Xvfb and xdotool')
class PinList(unittest.TestCase):
    """The Workspaces list's one opt-in entry (decision: workspaces-kept-and-pinned): the fourth button follows the
    chosen row and reads Pin or Unpin, prints what it means, and each pinned row shows the star."""

    @classmethod
    def setUpClass(cls):
        global DISPLAY
        DISPLAY = cls.enterClassContext(support.virtual_display(f'{TALL[0]}x{TALL[1]}x24')).name
        cls.env = themed_env()

    def open(self, spec):
        """Show the spec with reports on; returns (process, report file, xdotool environment)."""
        report = Path(tempfile.mkstemp(prefix='listbox-report-')[1])
        self.addCleanup(report.unlink, True)
        err = report.open('w')
        self.addCleanup(err.close)
        proc = subprocess.Popen([sys.executable, str(LISTBOX)], env=dict(self.env, LISTBOX_REPORT='1'),
                                stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=err, text=True)
        self.addCleanup(lambda: proc.poll() is None and proc.kill())
        proc.stdin.write(json.dumps(spec))
        proc.stdin.close()
        xenv = dict(os.environ, DISPLAY=DISPLAY)
        subprocess.run(['xdotool', 'mousemove', str(TALL[0] - 1), str(TALL[1] - 1)], env=xenv, check=False)
        deadline = time.time() + 15
        while time.time() < deadline and not self.reports(report, 'list_at'):
            time.sleep(0.1)
        time.sleep(0.3)
        return proc, report, xenv

    def reports(self, report, what):
        return [json.loads(line[len(what) + 2:]) for line in report.read_text().splitlines()
                if line.startswith(what + ': ')]

    def key(self, xenv, *keys):
        for name in keys:
            subprocess.run(['xdotool', 'key', name], env=xenv, check=False)
            time.sleep(0.3)

    def click(self, xenv, x, y, double=False):
        subprocess.run(['xdotool', 'mousemove', str(x), str(y), 'click', *(['--repeat', '2'] if double else []), '1'],
                       env=xenv, check=False)
        time.sleep(0.4)
        subprocess.run(['xdotool', 'mousemove', str(TALL[0] - 1), str(TALL[1] - 1)], env=xenv, check=False)

    def window(self, xenv):
        found = subprocess.run(['xdotool', 'search', '--sync', '--name', 'Workspaces', 'getwindowgeometry', '--shell'],
                               env=xenv, capture_output=True, text=True, timeout=10).stdout
        return {key: int(value) for key, value in (line.split('=') for line in found.split() if '=' in line)}

    def row_at(self, report, xenv, n):
        """The screen point of the nth row (0 the first), from the list's place in the window and 33 px rows."""
        g, at = self.window(xenv), self.reports(report, 'list_at')[0]
        return g['X'] + at[0] + 120, g['Y'] + at[1] + 33 * n + 17

    def button_at(self, xenv, n, buttons=4):
        """The screen point of the nth answer button: equal widths across the bottom of the window."""
        g = self.window(xenv)
        width = (g['WIDTH'] - 48 - 10 * (buttons - 1)) / buttons
        return g['X'] + round(24 + n * (width + 10) + width / 2), g['Y'] + g['HEIGHT'] - 47

    def end(self, proc, *keys, xenv=None):
        if keys:
            self.key(xenv, *keys)
        try:
            out, _ = proc.communicate(timeout=10)
        except subprocess.TimeoutExpired:
            proc.kill()
            self.fail('the dialog did not close')
        return proc.returncode, out.strip()

    def test_the_button_follows_the_row_by_keys_and_by_click(self):
        proc, report, xenv = self.open(pin_spec(eligible=(0, 1, 2)))
        self.key(xenv, 'Down', 'Down', 'Down')                     # keys: r01, r02 (pinned), r03 (not eligible)
        self.click(xenv, *self.row_at(report, xenv, 1))           # then a click on r01
        self.key(xenv, 'Up')                                       # then a key again: r00
        states = [(r['label'], r['enabled']) for r in self.reports(report, 'pin')]
        self.assertEqual(states, [('Unpin', True), ('Pin', True), ('Unpin', True), ('Pin', False), ('Pin', True),
                                  ('Unpin', True)])
        self.assertEqual({tuple(r['classes']) for r in self.reports(report, 'pin')}, {('tint-pin',)})
        self.assertEqual(self.end(proc, 'Escape', xenv=xenv), (1, ''))
        print('PASS: the fourth button reads Pin or Unpin by the chosen row, by keys, by click and keys after a click, '
              'is off on a row that cannot be pinned, and keeps its purple class both ways', flush=True)

    def test_the_button_prints_what_it_means(self):
        for keys, expected in (((), 'unpin:r00'), (('Down',), 'pin:r01')):
            proc, report, xenv = self.open(pin_spec())
            self.key(xenv, *keys)
            self.click(xenv, *self.button_at(xenv, 3))
            self.assertEqual(self.end(proc), (1, expected))
        proc, report, xenv = self.open(pin_spec(eligible=(0,)))
        self.key(xenv, 'Down')                                     # r01 cannot be pinned: the click does nothing
        self.click(xenv, *self.button_at(xenv, 3))
        self.assertIsNone(proc.poll())
        self.assertEqual(self.end(proc, 'Escape', xenv=xenv), (1, ''))
        print('PASS: Pin prints pin:<row>, Unpin prints unpin:<row>, both with exit 1; switched off, it does nothing',
              flush=True)

    def test_open_new_cancel_enter_and_double_click_are_unchanged(self):
        proc, report, xenv = self.open(pin_spec())
        self.assertEqual(self.end(proc, 'Down', 'Return', xenv=xenv), (0, 'r01'))
        proc, report, xenv = self.open(pin_spec())
        self.click(xenv, *self.row_at(report, xenv, 2), double=True)
        self.assertEqual(self.end(proc), (0, 'r02'))
        proc, report, xenv = self.open(pin_spec())
        self.click(xenv, *self.button_at(xenv, 2))
        self.assertEqual(self.end(proc), (1, 'New'))
        proc, report, xenv = self.open(pin_spec())
        self.click(xenv, *self.button_at(xenv, 1))
        self.assertEqual(self.end(proc), (0, 'r00'))
        proc, report, xenv = self.open(pin_spec())
        self.click(xenv, *self.button_at(xenv, 0))
        self.assertEqual(self.end(proc), (1, ''))
        print('PASS: with the pin button, Enter, a double click, Open, New and Cancel answer as before', flush=True)

    def test_the_row_chosen_again_is_in_view_and_where_the_keys_start(self):
        proc, report, xenv = self.open(pin_spec(30, pinned=(20,), select='r20'))
        self.assertEqual(self.reports(report, 'pin')[0]['label'], 'Unpin')
        self.assertEqual(self.end(proc, 'Down', 'Return', xenv=xenv), (0, 'r21'))
        drawn = self.reports(report, 'stars')[-1]
        chosen = [row for row in drawn if row[2]]
        self.assertEqual([row[0] for row in chosen], ['project-r21'])
        self.assertTrue(0 <= chosen[0][3] <= 468 - 33, chosen)      # in view, not past the list's bottom
        print('PASS: the row chosen again (the 21st) is scrolled into view and the arrow keys start there', flush=True)

    def test_no_star_is_left_on_a_reused_row(self):
        pinned = tuple(n for n in range(40) if n % 3 == 0)
        proc, report, xenv = self.open(pin_spec(40, pinned=pinned))
        self.key(xenv, 'End', 'Page_Up', 'Up', 'Up')
        self.assertEqual(self.end(proc, 'Escape', xenv=xenv), (1, ''))
        drawn = self.reports(report, 'stars')[-1]
        expected = {f'project-r{n:02d}' for n in pinned}
        self.assertGreater(len(drawn), 14)
        wrong = [row for row in drawn if row[1] != (row[0] in expected)]
        self.assertEqual(wrong, [], 'a star on the wrong row after scrolling')
        print(f'PASS: after scrolling a list of 40, each of {len(drawn)} drawn rows has a star exactly when pinned',
              flush=True)

    def test_fourteen_rows_fit_and_the_fifteenth_scrolls(self):
        for count, fits in ((14, True), (15, False)):
            proc, report, xenv = self.open(pin_spec(count))
            self.assertEqual(self.end(proc, 'Escape', xenv=xenv), (1, ''))
            drawn = self.reports(report, 'stars')[-1]
            inside = [row for row in drawn if row[3] + 33 <= 468]
            self.assertEqual(len(inside) == count, fits, (count, drawn))
        print('PASS: 14 rows show without scrolling, the 15th scrolls', flush=True)

    @unittest.skipUnless(shutil.which('ffmpeg'), 'needs ffmpeg to photograph the virtual display')
    def test_the_star_keeps_its_gold_on_the_chosen_row(self):
        proc, report, xenv = self.open(pin_spec())
        frame = subprocess.run(
            ['ffmpeg', '-loglevel', 'error', '-f', 'x11grab', '-video_size', f'{TALL[0]}x{TALL[1]}', '-draw_mouse', '0',
             '-i', DISPLAY, '-frames:v', '1', '-f', 'rawvideo', '-pix_fmt', 'rgb24', '-'],
            env=xenv, capture_output=True, timeout=30, check=True).stdout
        g, at = self.window(xenv), self.reports(report, 'list_at')[0]
        self.assertEqual(self.end(proc, 'Escape', xenv=xenv), (1, ''))
        at = (g['X'] + at[0], g['Y'] + at[1])
        gold, fill = palette.rgb(palette.PINNED), palette.rgb(pinned_chosen_fill())

        def at_(x, y):
            return tuple(frame[(y * TALL[0] + x) * 3:(y * TALL[0] + x) * 3 + 3])

        def near(pixel, colour, tolerance):
            return sum(abs(a - b) for a, b in zip(pixel, colour)) <= tolerance
        for n, chosen in ((0, True), (2, False)):
            top = at[1] + 33 * n
            band = [at_(x, y) for y in range(top + 2, top + 31) for x in range(at[0], at[0] + 60)]
            self.assertGreater(sum(near(p, gold, 40) for p in band), 20, f'row {n}: no gold star')
            self.assertEqual(any(near(p, fill, 3) for p in band), chosen, f'row {n}: the chosen fill')
        print('PASS: the star is gold on the chosen row and on another one', flush=True)


# A question longer than any label could show (decision: plain-and-true-views): prose, an indented list, a long token
# with no break in it, characters markup would swallow, and a last line that decides the answer.
LONG_QUESTION = ('Before I change the import, here is what I found.\n\n'
                 + 'The two sources disagree on the dates of the archived rows, and the totals differ by a few rows. ' * 24
                 + '\n  - indented: keep the order of the rows as they came\n'
                 + 'token:' + 'x' * 400 + '\n'
                 + 'Markup must stay as written: <b>not bold</b> & <i>not italic</i> <span weight="bold">x</span>\n'
                 + 'More context. ' * 60 + '\nLAST LINE: answer yes to keep the archived rows, or no to drop them?')

# The same as the box shows it: its list line has a bullet for its dash (decision: notes-without-marks).
LONG_QUESTION_SHOWN = LONG_QUESTION.replace('  - indented', '  • indented')


def staged_modules():
    """The menu as the staged home has it."""
    for folder in (HOME / '.local/share/workspace', HOME / '.local/share/workbench/lib/current'):
        if str(folder) not in sys.path:
            sys.path.insert(0, str(folder))
    import menu
    return menu


@unittest.skipUnless(shutil.which('Xvfb') and shutil.which('xdotool'), 'needs Xvfb and xdotool')
class WholeQuestion(unittest.TestCase):
    """The question an agent asks is shown whole in the answer box: a part that scrolls, the last line reachable, the
    answer keeping the focus, and the window on the screen (decision: plain-and-true-views)."""

    @classmethod
    def setUpClass(cls):
        global DISPLAY
        DISPLAY = cls.enterClassContext(support.virtual_display(f'{SCREEN[0]}x{SCREEN[1]}x24')).name
        cls.env = themed_env()

    def shown(self, spec, scroll=True, drag=False, photograph=False):
        """Show the spec in the real dialog, turn the mouse wheel over the question (or drag its scroll bar to the end),
        then Escape: its report."""
        proc = subprocess.Popen([sys.executable, str(LISTBOX)], env=dict(self.env, LISTBOX_REPORT='1'),
                                stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
        proc.stdin.write(json.dumps(spec))
        proc.stdin.close()
        xenv = dict(os.environ, DISPLAY=DISPLAY)
        time.sleep(2.0)
        found = subprocess.run(['xdotool', 'search', '--sync', '--name', spec['window_title'], 'getwindowgeometry',
                                '--shell'], env=xenv, capture_output=True, text=True, timeout=10).stdout
        geometry = dict(line.split('=') for line in found.split() if '=' in line)
        if drag and geometry:
            # The bar stands at the right edge of the question: take it near its top and pull past the bottom.
            x = str(int(geometry['X']) + int(geometry['WIDTH']) - 33)
            top, bottom = int(geometry['Y']) + 140, int(geometry['Y']) + int(geometry['HEIGHT'])
            for step in (['mousemove', x, str(top)], ['mousedown', '1'], ['mousemove', x, str(bottom)],
                         ['mouseup', '1']):
                subprocess.run(['xdotool', *step], env=xenv, check=False)
                time.sleep(0.3)
        elif scroll and geometry:
            x, y = int(geometry['X']) + int(geometry['WIDTH']) // 2, int(geometry['Y']) + 140
            subprocess.run(['xdotool', 'mousemove', str(x), str(y)], env=xenv, check=False)
            for _ in range(8):
                subprocess.run(['xdotool', 'click', '--repeat', '20', '--delay', '10', '5'], env=xenv, check=False)
            time.sleep(0.5)
        if photograph:
            width, height = self.SIZE
            subprocess.run(['xdotool', 'mousemove', str(width - 1), str(height - 1)], env=xenv, check=False)
            time.sleep(0.5)
            self.frame = subprocess.run(
                ['ffmpeg', '-loglevel', 'error', '-f', 'x11grab', '-video_size', f'{width}x{height}', '-draw_mouse', '0',
                 '-i', DISPLAY, '-frames:v', '1', '-f', 'rawvideo', '-pix_fmt', 'rgb24', '-'],
                env=xenv, capture_output=True, timeout=30, check=True).stdout
        subprocess.run(['xdotool', 'key', 'Escape'], env=xenv, check=False)
        try:
            _, err = proc.communicate(timeout=10)
        except subprocess.TimeoutExpired:
            proc.kill()
            self.fail('the dialog did not close')
        if 'read' in spec:   # words only to be read are a part of the box: its report
            line = next((l for l in err.splitlines() if l.startswith('layout: ')), None)
            self.assertIsNotNone(line, err)
            part = json.loads(line[len('layout: '):])['parts']['read']
            return dict(part, last_line_in_view=part['value'] + part['page'] >= part['upper'] - 2), geometry
        line = next((l for l in err.splitlines() if l.startswith('question: ')), None)
        self.assertIsNotNone(line, err)
        return json.loads(line[len('question: '):]), geometry

    def test_a_long_question_is_shown_whole_and_its_last_line_can_be_read(self):
        spec = menu_spec(LONG_QUESTION)
        self.assertEqual(spec['question'], LONG_QUESTION)            # never cut, never escaped twice
        self.assertNotIn('…', json.dumps(spec))
        report, geometry = self.shown(spec)
        self.assertEqual(report['text'], LONG_QUESTION_SHOWN)        # markup shown as written
        self.assertTrue(report['scrolls'])
        self.assertTrue(report['last_line_in_view'], 'the last line was not reached by scrolling')
        self.assertTrue(report['focus_on_answer'])
        self.assertLessEqual(int(geometry['HEIGHT']), SCREEN[1])     # heading and buttons on the screen

    def test_the_menus_box_of_every_shape_shows_the_whole_question(self):
        for shape, asker in ASKERS:
            with self.subTest(shape=shape):
                spec = menu_spec(LONG_QUESTION, shape)
                self.assertIn(asker.capitalize(), spec['title'] + spec['text'])   # the box names who asks
                report, geometry = self.shown(spec)
                self.assertEqual(report['text'], LONG_QUESTION_SHOWN)
                self.assertTrue(report['last_line_in_view'] and report['focus_on_answer'], report)
                self.assertLessEqual(int(geometry['HEIGHT']), SCREEN[1])

    def test_a_reading_of_the_marks_that_cannot_be_shown_leaves_the_question_as_written(self):
        spec = dict(menu_spec('Keep <both> rows?'), question_markup='<b>Keep <both> rows?')
        report, _ = self.shown(spec)
        self.assertEqual(report['text'], 'Keep <both> rows?')

    def reading(self, markup):
        """The box of the relay's notes and questions (decision: notes-and-questions-are-read-whole)."""
        return {'title': 'Reading', 'window_title': 'Reading', 'read': markup, 'ok': 'Close', 'cancel': None,
                'width': 700}

    def test_what_is_only_to_be_read_scrolls_to_its_end_and_never_widens_the_box(self):
        # A table, a path or a link with no space in it, a code block, one long line: the box keeps its width.
        wide = ('| report | rows | time |\n|---|---|---|\n| ' + 'quarterly ' * 40 + '| 100000 | 60 s |\n'
                + '/very/long/' + 'folder-' * 90 + 'name.py\n' + 'https://example.org/' + 'a1b2' * 150 + '\n'
                + '```\n' + '    value = ' + 'x' * 300 + '\n```\n' + 'word ' * 200)
        words = wide + '\n\n' + 'one more line\n' * 300 + 'LAST LINE'
        heading = {'title': 'Workspace 3 · Relay 1 · ' + 'a very long heading ' * 8 + '(10)'}   # it wraps
        report, geometry = self.shown(dict(self.reading('<b>' + words + '</b>'), **heading))
        self.assertEqual(report['text'], words)
        self.assertTrue(report['scrolls'] and report['bar'] and report['last_line_in_view'], report)
        self.assertEqual(int(geometry['WIDTH']), 700)   # the window's own width, as asked
        self.assertLessEqual(int(geometry['HEIGHT']), SCREEN[1] * 3 // 4)

    def test_a_short_reading_takes_its_natural_height_with_no_bar(self):
        report, geometry = self.shown(self.reading('All done.'), scroll=False)
        self.assertEqual((report['text'], report['scrolls'], report['bar'], int(geometry['WIDTH'])),
                         ('All done.', False, False, 700))
        self.assertLess(int(geometry['HEIGHT']), 250)

    @unittest.skipUnless(shutil.which('xclip'), 'needs xclip')
    def test_what_is_read_is_selected_and_copied_by_keys_and_close_is_no_answer(self):
        proc = subprocess.Popen([sys.executable, str(LISTBOX)], env=self.env, stdin=subprocess.PIPE,
                                stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, text=True)
        self.addCleanup(proc.kill)
        proc.stdin.write(json.dumps(self.reading('first line\n  second &amp; last')))
        proc.stdin.close()
        xenv = dict(os.environ, DISPLAY=DISPLAY)
        xenv.pop('WAYLAND_DISPLAY', None)
        subprocess.run(['xdotool', 'search', '--sync', '--name', 'Reading'], env=xenv, capture_output=True, timeout=10)
        time.sleep(1.5)
        for key in ('ctrl+a', 'ctrl+c'):
            subprocess.run(['xdotool', 'key', key], env=xenv, check=False)
            time.sleep(0.3)
        copied = subprocess.run(['xclip', '-o', '-selection', 'clipboard'], env=xenv, capture_output=True, text=True,
                                timeout=10).stdout
        self.assertEqual(copied, 'first line\n  second & last')
        subprocess.run(['xdotool', 'key', 'Return'], env=xenv, check=False)
        out, _ = proc.communicate(timeout=10)
        self.assertEqual((proc.returncode, out), (0, ''))

    def test_a_short_question_takes_its_natural_height_and_needs_no_scrolling(self):
        spec = menu_spec('Should archived rows count as well?')
        report, _ = self.shown(spec, scroll=False)
        self.assertEqual(report['text'], 'Should archived rows count as well?')
        self.assertFalse(report['scrolls'])
        self.assertTrue(report['last_line_in_view'])
        self.assertTrue(report['focus_on_answer'])

    def test_the_answer_typed_is_still_what_is_printed(self):
        spec = menu_spec(LONG_QUESTION)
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


# Who asks in each shape's box.
ASKERS = (('pair', 'coder'), ('three', 'researcher'), ('four', 'auditor'))


def menu_spec(question, shape='four'):
    """The spec the menu builds for an open question of a relay, through its own path from the relay's folder."""
    menu = staged_modules()
    found = []
    ws = type('Ws', (), {'own_dialog': staticmethod(lambda spec: (found.append(spec), (1, ''))[1]),
                         'markup': staticmethod(lambda text: html.escape(text, quote=False)),
                         'dialog': staticmethod(lambda *args: None)})()
    folder = Path(tempfile.mkdtemp(prefix='spec-'))
    try:
        asker = dict(ASKERS)[shape]
        (folder / 'config.json').write_text(json.dumps({'id': 'relay-a', 'number': 1, 'shape': shape,
                                                        'folder': str(menu.HOME / 'projects/site'),
                                                        'roles': {asker: {'name': 'Agent 3'}}}))
        asked = {'id': 1, 'by': asker, 'text': question, 'blocking': False, 'asked': 1000.0}
        (folder / 'status.json').write_text(json.dumps({'mode': 'running', 'protocol': 4, 'relay_id': 'relay-a',
                                                        'capabilities': ['watched-questions'], 'question': asked,
                                                        'questions': [asked]}))
        relay = {**menu.relay_facts(folder), 'number': 1}
        with mock.patch.dict(os.environ, {'XDG_RUNTIME_DIR': str(folder)}):
            menu.relay_action(ws, {'relay': relay}, 'answer/1')
    finally:
        shutil.rmtree(folder, ignore_errors=True)
    return {key: value for key, value in found[0].items() if key != 'watch'}   # nothing rewrites that status


@unittest.skipUnless(shutil.which('Xvfb') and shutil.which('xdotool'), 'needs Xvfb and xdotool')
class TallQuestion(WholeQuestion):
    """The dialog grows with the question, up to three quarters of the screen; only beyond that does it scroll."""
    SIZE = (1920, 1080)

    @classmethod
    def setUpClass(cls):
        global DISPLAY
        DISPLAY = cls.enterClassContext(support.virtual_display(f'{cls.SIZE[0]}x{cls.SIZE[1]}x24')).name
        cls.env = themed_env()

    def track(self, geometry):
        """Where the bar stands, at the right edge of the question: the upright stretch with no background showing
        that holds the most of the bar's two greys, as its length and how many pixels of each it has."""
        greys = {'trough': palette.rgb(palette.EDGE), 'slider': palette.rgb(palette.SIDE)}
        black = palette.rgb(palette.BACKGROUND)
        width, left, top = self.SIZE[0], int(geometry['X']), int(geometry['Y'])
        best = {'length': 0, 'trough': 0, 'slider': 0}
        for x in range(left + int(geometry['WIDTH']) - 36, left + int(geometry['WIDTH']) - 31):
            run = dict.fromkeys(best, 0)
            for y in range(top, top + int(geometry['HEIGHT'])):
                at = (y * width + x) * 3
                pixel = self.frame[at:at + 3]
                if sum(abs(a - b) for a, b in zip(pixel, black)) <= 12:
                    run = dict.fromkeys(best, 0)
                    continue
                run['length'] += 1
                for name, grey in greys.items():
                    run[name] += sum(abs(a - b) for a, b in zip(pixel, grey)) <= 6
                if (run['trough'] + run['slider'], run['length']) > (best['trough'] + best['slider'], best['length']):
                    best = dict(run)
        return best

    @unittest.skipUnless(shutil.which('ffmpeg'), 'needs ffmpeg to photograph the virtual display')
    def test_the_bar_that_stays_has_a_track_over_the_whole_question(self):
        height, tracks = {}, {}
        for count in (1, 10, 60, 600):
            question = '\n'.join(f'Line {n}: should the archived rows be counted with the others?'
                                 for n in range(1, count + 1))
            _, geometry = self.shown(menu_spec(question), scroll=False, photograph=True)
            height[count], tracks[count] = int(geometry['HEIGHT']), self.track(geometry)
        for count in (1, 10):   # it all fits: neither a track nor a slider
            self.assertLess(tracks[count]['trough'] + tracks[count]['slider'], 8, (count, tracks))
        # What the area grew by over a one-line question, at least: the bar runs the whole way down it.
        self.assertGreaterEqual(tracks[60]['length'], height[60] - height[1], (tracks, height))
        self.assertGreater(tracks[60]['slider'], 40, tracks)    # long enough to be taken hold of
        self.assertGreater(tracks[60]['trough'], 40, tracks)    # and track left for it to move in
        # Six hundred lines: a slider in proportion would be some 20 pixels; it keeps a length that can be taken.
        self.assertGreaterEqual(tracks[600]['slider'], 40, tracks)
        print(f'\nthe bar in pixels, beside sixty lines: {tracks[60]}, beside six hundred: {tracks[600]}', flush=True)

    def test_one_ten_and_sixty_lines(self):
        heights = {}
        for count in (1, 10, 60):
            question = '\n'.join(f'Line {n}: should the archived rows be counted with the others?'
                                 for n in range(1, count + 1))
            report, geometry = self.shown(menu_spec(question), scroll=False)
            heights[count] = int(geometry['HEIGHT'])
            self.assertEqual(report['scrolls'], count == 60, (count, report['height'], heights))
            # A bar stands there before anything is scrolled, and only where there is more to read.
            self.assertEqual(report['bar'], count == 60, (count, report))
            self.assertEqual(report['last_line_in_view'], count != 60, count)
            if count == 60:
                reached, _ = self.shown(menu_spec(question), drag=True)
                self.assertTrue(reached['last_line_in_view'], 'the last line was not reached with the bar')
                self.assertTrue(reached['focus_on_answer'])
            self.assertTrue(report['focus_on_answer'], count)
            self.assertTrue(report['field_named'], count)               # no label shown, and still named
        print(f'\ndialog heights on a {self.SIZE[1]} high screen: {heights}', flush=True)
        self.assertLess(heights[1], 400, heights)                       # no fixed height under a short question
        self.assertGreater(heights[10], heights[1] + 120, heights)      # it grew with the lines
        self.assertLessEqual(heights[60], self.SIZE[1] * 3 // 4, heights)
        self.assertGreater(heights[60], self.SIZE[1] * 3 // 4 - 80, heights)


# Only its own test on the tall screen: the rest ran already on the small one.
for _name in [name for name in dir(WholeQuestion) if name.startswith('test_')]:
    setattr(TallQuestion, _name, None)


LONG_ROW = 'projects/reports/2026/quarterly/exports/final/reviewed/second-pass/accounts-summary-with-notes.md'


@unittest.skipUnless(shutil.which('Xvfb') and shutil.which('xdotool'), 'needs Xvfb and xdotool')
class BoxParts(unittest.TestCase):
    """The parts every box can name (decision: every-box-follows-the-answer-box): one heading with its way, facts,
    words to read, a placeholder, named buttons, a result that keeps what was typed, and a box that stays within three
    quarters of the screen."""

    @classmethod
    def setUpClass(cls):
        global DISPLAY
        DISPLAY = cls.enterClassContext(support.virtual_display(f'{SCREEN[0]}x{SCREEN[1]}x24')).name
        cls.env = themed_env()
        cls.xenv = dict(os.environ, DISPLAY=DISPLAY)

    def open(self, spec):
        # Not a word of the program's own name, which names a window of its own that a search would find too.
        spec = {'window_title': 'Parted sample', 'result': 'structured', 'width': 520, **spec}
        proc = subprocess.Popen([sys.executable, str(LISTBOX)], env=dict(self.env, LISTBOX_REPORT='1'),
                                stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
        self.addCleanup(lambda: proc.poll() is None and proc.kill())
        proc.stdin.write(json.dumps(spec))
        proc.stdin.close()
        proc.stdin = None
        time.sleep(2.0)
        found = subprocess.run(['xdotool', 'search', '--sync', '--name', spec['window_title'], 'getwindowgeometry',
                                '--shell'], env=self.xenv, capture_output=True, text=True, timeout=10).stdout
        self.geometry = {key: int(value) for key, value in (line.split('=') for line in found.split() if '=' in line)}
        return proc

    def do(self, *args):
        subprocess.run(['xdotool', *args], env=self.xenv, check=False)
        time.sleep(0.4)

    def press(self, number, count):
        """Click the number-th of count buttons along the bottom, from the left."""
        g = self.geometry
        self.do('mousemove', str(g['X'] + g['WIDTH'] * (2 * number + 1) // (2 * count)), str(g['Y'] + g['HEIGHT'] - 38),
                'click', '1')

    def closed(self, proc):
        out, err = proc.communicate(timeout=10)
        line = next((l for l in err.splitlines() if l.startswith('layout: ')), None)
        self.assertIsNotNone(line, err)
        return (json.loads(out) if out.strip() else None), proc.returncode, json.loads(line[len('layout: '):])

    TASK = {'heading': 'Task', 'parents': ['Three agents'], 'facts': ['Orchestrator · Agent 1 · Claude'], 'ok': 'Start',
            'extra': ['Back'], 'fields': [{'multiline': True, 'height': 92, 'name': 'Task (optional)',
                                           'placeholder': 'Optional'}]}

    def test_back_returns_the_typed_task_with_every_line_of_it(self):
        typed = 'Back'
        proc = self.open(self.TASK)
        self.do('type', '--delay', '20', typed)
        self.do('key', 'Return', 'Return')
        self.do('type', '--delay', '20', 'a|b|c')
        self.do('key', 'Return')
        self.press(2, 3)
        result, code, layout = self.closed(proc)
        self.assertEqual(result, {'action': 'Back', 'key': None, 'fields': ['Back\n\na|b|c\n']})
        self.assertEqual(code, 1)
        self.assertEqual(layout['placeholders'], [False])

    def test_a_sentence_that_wraps_only_in_the_boxs_own_font_is_shown_whole(self):
        # The unpin question: in the font it is first measured in it fits one line, in the box's own it does not.
        proc = self.open({'heading': 'Unpin site?', 'ok': 'Unpin', 'cancel': 'Keep pinned', 'width': 640,
                          'destructive': True, 'text': 'This will forget the saved layout of the workspace for '
                          '~/projects/site, last used ' + palette.pango('2 days ago') + '.'})
        self.do('key', 'Escape')
        _, _, layout = self.closed(proc)
        part = layout['parts']['text']
        self.assertGreaterEqual(part['page'], part['upper'], part)    # every line of it on the screen
        self.assertFalse(part['bar'], part)

    def test_an_empty_start_a_cancel_and_the_placeholder(self):
        proc = self.open(self.TASK)
        self.press(1, 3)
        result, code, layout = self.closed(proc)
        self.assertEqual(result, {'action': 'ok', 'key': None, 'fields': ['']})   # never the placeholder's word
        self.assertEqual(code, 0)
        self.assertEqual(layout['placeholders'], [True])
        self.assertTrue(layout['named'])
        self.assertEqual(layout['heading'], 'Three agents / Task')
        proc = self.open({**self.TASK, 'fields': [{**self.TASK['fields'][0], 'text': 'kept from before'}]})
        self.do('key', 'Escape')
        result, code, layout = self.closed(proc)
        self.assertEqual(result, {'action': 'cancel', 'key': None, 'fields': ['kept from before']})
        self.assertEqual(code, 1)
        self.assertEqual(layout['placeholders'], [False])

    def test_the_field_grows_with_the_task_and_the_box_stays_on_the_screen(self):
        proc = self.open(self.TASK)
        for n in range(16):
            self.do('type', '--delay', '5', f'line {n} of a dictated task')
            self.do('key', 'Return')
        grown = subprocess.run(['xdotool', 'search', '--name', 'Parted sample', 'getwindowgeometry', '--shell'],
                               env=self.xenv, capture_output=True, text=True, timeout=10).stdout
        height = int(dict(l.split('=') for l in grown.split() if '=' in l)['HEIGHT'])
        self.assertGreater(height, self.geometry['HEIGHT'] + 40)
        self.assertLessEqual(height, SCREEN[1] * 3 // 4 + 4)
        self.do('key', 'Escape')
        _, _, layout = self.closed(proc)
        self.assertGreater(layout['parts']['field']['height'], 150)
        self.assertTrue(layout['parts']['field']['scrolls'])
        self.assertTrue(layout['parts']['field']['bar'])

    def test_long_facts_and_a_long_list_share_the_screen_and_both_scroll(self):
        rows = [[str(n), f'Row {n}'] for n in range(40)]
        facts = [f'Fact {n}: the relay holds a message for the coder.' for n in range(30)]
        proc = self.open({'heading': 'Relay 1', 'facts': facts, 'rows': rows, 'ok': 'Choose', 'extra': ['Back']})
        self.assertLessEqual(self.geometry['HEIGHT'], SCREEN[1] * 3 // 4 + 4)
        for _ in range(45):
            self.do('key', 'Down')
        self.press(1, 3)
        result, _, layout = self.closed(proc)
        self.assertEqual(result, {'action': 'ok', 'key': '39', 'fields': []})   # the last row, reached by keys
        for name in ('facts', 'list'):
            self.assertTrue(layout['parts'][name]['scrolls'], name)
            self.assertTrue(layout['parts'][name]['bar'], name)
            self.assertGreaterEqual(layout['parts'][name]['height'], 70, name)

    def test_what_fits_has_no_bar(self):
        proc = self.open({'heading': 'Relay 1', 'facts': ['One fact.'], 'rows': [['a', 'Status'], ['b', 'End']],
                          'detail': True})
        self.do('key', 'Escape')
        _, _, layout = self.closed(proc)
        self.assertEqual(sorted(layout['parts']), ['facts', 'list'])   # no row is cut: no second showing of it
        for name, part in layout['parts'].items():
            self.assertFalse(part['scrolls'], name)
            self.assertFalse(part['bar'], name)

    def test_words_to_read_keep_their_lines_and_their_end_is_reached(self):
        text = 'First\n    indented <b>not bold</b> & kept\n\n' + '\n'.join(f'line {n}' for n in range(120)) + '\nLAST'
        markup = palette.pango(text.split('\n')[0]) + text[len('First'):].replace('&', '&amp;').replace('<', '&lt;')
        proc = self.open({'heading': 'Notes for you', 'read': markup, 'ok': 'Open notes file', 'cancel': 'Close',
                          'width': 700})
        self.assertLessEqual(self.geometry['HEIGHT'], SCREEN[1] * 3 // 4 + 4)
        self.do('key', 'ctrl+End')
        self.press(0, 2)
        result, _, layout = self.closed(proc)
        self.assertEqual(result['action'], 'cancel')
        read = layout['parts']['read']
        self.assertEqual(read['text'], text)
        self.assertTrue(read['scrolls'])
        self.assertTrue(read['bar'])
        self.assertGreaterEqual(read['value'] + read['page'], read['upper'] - 2, 'the last line was not reached')

    def test_long_button_words_widen_the_box_and_never_stack(self):
        spec = {'heading': 'When all relays finish', 'facts': ['Now: the PC stays on.'], 'ok': 'Shut down the PC now',
                'extra': ['Keep the PC on please', 'Back'], 'destructive': True, 'width': 420}
        proc = self.open(spec)
        width, height = self.geometry['WIDTH'], self.geometry['HEIGHT']
        self.do('key', 'Escape')
        self.closed(proc)
        self.assertGreater(width, 700)    # four buttons, each as wide as the longest words
        self.assertLess(height, 240)      # one row of them

    def test_a_framed_draft_stands_above_what_closing_does(self):
        proc = self.open({'heading': 'Q1 closed', 'facts': ['Your answer was not sent.'], 'read': 'My draft.',
                          'framed': True, 'warning': 'Closing discards this draft.', 'ok': 'Close', 'cancel': None})
        self.do('key', 'Escape')
        _, _, layout = self.closed(proc)
        self.assertEqual((layout['parts']['read']['text'], layout['parts']['read']['scrolls']), ('My draft.', False))

    def test_a_row_may_say_itself_in_full_in_its_own_way(self):
        long = 'reports/templates/' + 'quarterly-' * 20 + 'summary.html'
        proc = self.open({'heading': 'Search results', 'rows': [['0', long, '203', 'the text']], 'width': 520,
                          'detail': {'0': long + ' · line 203\nthe text'}})
        self.do('key', 'Escape')
        _, _, layout = self.closed(proc)
        self.assertEqual(layout['parts']['detail']['text'], long + ' · line 203\nthe text')

    def test_back_stands_where_cancel_did_and_escape_still_leaves(self):
        spec = {'heading': 'End Relay 2?', 'back': 'Back', 'ok': 'End', 'destructive': True, 'kinds': {'End': 'go'}}
        for keys, expected in (('Escape', 'cancel'), ('Return', 'Back')):   # Back has the keyboard: Enter is no yes
            with self.subTest(keys):
                proc = self.open(spec)
                self.do('key', keys)
                result, code, layout = self.closed(proc)
                self.assertEqual((result['action'], code), (expected, 1))
                self.assertEqual(layout['buttons'], ['Back', 'End'])
                self.assertIsNone(layout['default'])

    def test_a_destructive_box_has_no_default_and_enter_leaves_it_alone(self):
        spec = {'heading': 'Close Agent 1?', 'ok': 'Close pane', 'extra': ['Back'], 'destructive': True,
                'kinds': {'Close pane': 'go'}}
        proc = self.open(spec)
        self.do('key', 'Return')
        result, code, layout = self.closed(proc)
        self.assertEqual((result['action'], code), ('cancel', 1))
        self.assertIsNone(layout['default'])
        self.assertEqual(layout['focused'], 'Cancel')

    def test_the_nearest_step_stays_when_the_way_is_too_long_for_one_line(self):
        proc = self.open({'heading': 'Researcher', 'parents': ['Pairing agents and everything about them here',
                                                              'Pair three agents and so on', 'Three agents'],
                          'rows': [['a', 'Agent 1']]})
        self.do('key', 'Escape')
        _, _, layout = self.closed(proc)
        self.assertEqual(layout['heading'], 'Pair three agents and so on / Three agents / Researcher')

    def test_the_chosen_row_is_shown_in_full_where_a_row_is_cut(self):
        proc = self.open({'heading': 'Find a file', 'rows': [['0', 'short.md'], ['1', LONG_ROW]], 'detail': True,
                          'ok': 'Open'})
        self.do('key', 'Down')
        self.press(0, 2)
        result, _, layout = self.closed(proc)
        self.assertEqual(result['action'], 'cancel')
        self.assertEqual(layout['parts']['detail']['text'], LONG_ROW)

    def test_nothing_to_choose_leaves_the_action_off(self):
        proc = self.open({'heading': 'Workspaces', 'facts': ['No saved workspaces.'], 'rows': [], 'ok': 'Open',
                          'extra': ['New']})
        self.press(1, 3)   # the greyed Open does nothing
        self.press(2, 3)
        result, _, _ = self.closed(proc)
        self.assertEqual(result['action'], 'New')


def status_of(folder, **changes):
    """A relay's status with Q1 open, written afresh."""
    found = {'relay_id': 'relay-a', 'mode': 'running', 'life': 'running',
             'questions': [{'id': 1, 'by': 'coder', 'asked': 1000.0, 'text': 'Which branch?'}]}
    found.update(changes)
    (folder / 'status.tmp').write_text(json.dumps(found))
    (folder / 'status.tmp').replace(folder / 'status.json')


def watch_of(folder):
    return {'status': str(folder / 'status.json'), 'record': str(folder / 'questions.json'), 'relay': 'relay-a',
            'question': 1, 'by': 'coder', 'asked': 1000.0}


class WatchState(unittest.TestCase):
    """What the files say about the watched question (decision: the-question-banner): gone only on fresh evidence."""
    @classmethod
    def setUpClass(cls):
        spec = importlib.util.spec_from_file_location('listbox_watch', LISTBOX)
        cls.listbox = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(cls.listbox)

    def setUp(self):
        self.folder = Path(tempfile.mkdtemp(prefix='watch-'))
        self.addCleanup(shutil.rmtree, self.folder, True)
        status_of(self.folder)

    def state(self, later=0):
        return self.listbox.watch_state(watch_of(self.folder), time.time() + later)

    def test_open_while_a_fresh_status_lists_it(self):
        self.assertEqual(self.state(), ('open', ''))

    def test_anything_unsure_is_checking(self):
        self.assertEqual(self.state(later=60), ('checking', ''))   # not rewritten lately
        for changes in ({'relay_id': 'relay-b'}, {'mode': 'restored'}, {'questions': None},
                        {'questions': [{'id': 'one'}]}):
            status_of(self.folder, **changes)
            self.assertEqual(self.state(), ('checking', ''), changes)
        (self.folder / 'status.json').write_text('{"relay_id": ')
        self.assertEqual(self.state(), ('checking', ''))
        (self.folder / 'status.json').unlink()
        self.assertEqual(self.state(), ('checking', ''))

    def test_gone_when_it_is_no_longer_listed_and_the_record_says_why(self):
        status_of(self.folder, questions=[])
        self.assertEqual(self.state(), ('gone', 'Q1 is no longer open.'))
        record = {'relay': 'relay-a', 'questions': [{'id': 1, 'asked': 1000.0, 'outcome': 'timed out'}]}
        (self.folder / 'questions.json').write_text(json.dumps(record))
        self.assertEqual(self.state(), ('gone', 'Q1 was closed while this box was open: timed out.'))
        (self.folder / 'questions.json').write_text(json.dumps({**record, 'relay': 'relay-b'}))
        self.assertEqual(self.state(), ('gone', 'Q1 is no longer open.'))
        status_of(self.folder, questions=[{'id': 1, 'by': 'auditor', 'asked': 1000.0}])   # another's Q1
        self.assertEqual(self.state()[0], 'gone')

    def writer(self, **changes):
        """This process, as a relay names itself in its status."""
        stat = Path('/proc/self/stat').read_text().rsplit(')', 1)[1].split()
        return {'boot': Path('/proc/sys/kernel/random/boot_id').read_text().strip(), 'pid': os.getpid(),
                'start': int(stat[19]), **changes}

    def dead(self):
        """Writers that are certainly gone: no such process, its id now another's, another boot, ended."""
        ended = subprocess.Popen(['true'])
        self.addCleanup(ended.wait)
        for _ in range(500):
            if Path(f'/proc/{ended.pid}/stat').read_text().rsplit(')', 1)[1].split()[0] == 'Z':
                break
            time.sleep(0.01)
        gone = subprocess.Popen(['true'])
        gone.wait()
        stat = Path(f'/proc/{ended.pid}/stat').read_text().rsplit(')', 1)[1].split()
        return {'no such process': self.writer(pid=gone.pid), 'another start': self.writer(start=1),
                'another boot': self.writer(boot='an-earlier-boot'),
                'ended, not collected': self.writer(pid=ended.pid, start=int(stat[19]))}

    def test_a_dead_relay_is_gone_only_once_its_status_is_stale_too(self):
        for name, writer in self.dead().items():
            with self.subTest(name):
                status_of(self.folder, writer=writer)
                self.assertEqual(self.state(), ('open', ''))                 # just written: still its word
                self.assertEqual(self.state(later=60), ('gone', 'The relay has stopped.'))

    def test_a_stale_status_alone_or_a_writer_it_cannot_judge_is_only_checking(self):
        whole = self.writer()
        for name, writer in (('alive and slow', whole), ('none named', None), ('words missing', {'pid': 1}),
                             ('not numbers', {**whole, 'pid': 'x'}), ('no boot', {**whole, 'boot': ''})):
            with self.subTest(name):
                status_of(self.folder, **({'writer': writer} if writer else {}))
                self.assertEqual(self.state(later=60), ('checking', ''))

    def test_a_status_gone_missing_counts_only_after_a_confirmed_death(self):
        for name, writer, found in (('dead', self.dead()['another start'], ('gone', 'The relay has stopped.')),
                                    ('alive', self.writer(), ('checking', '')), ('unnamed', None, ('checking', ''))):
            with self.subTest(name):
                status_of(self.folder, **({'writer': writer} if writer else {}))
                watch = watch_of(self.folder)
                self.listbox.watch_state(watch, time.time())
                (self.folder / 'status.json').unlink()
                self.assertEqual(self.listbox.watch_state(watch, time.time()), found)

    def test_a_revived_relay_names_itself_and_the_box_watches_on(self):
        status_of(self.folder, writer=self.dead()['another start'])
        watch = watch_of(self.folder)
        self.listbox.watch_state(watch, time.time())
        status_of(self.folder, mode='paused')                    # revive writes, naming no writer yet
        self.assertEqual(self.listbox.watch_state(watch, time.time() + 60), ('checking', ''))
        status_of(self.folder, writer=self.writer())
        self.assertEqual(self.listbox.watch_state(watch, time.time()), ('open', ''))

    def test_a_stopped_relay_is_the_last_word_however_old_or_full(self):
        for changes in ({'mode': 'stopped'}, {'life': 'stopped'}):
            status_of(self.folder, **changes)
            self.assertEqual(self.state(later=3600), ('gone', 'The relay has stopped.'), changes)


@unittest.skipUnless(shutil.which('Xvfb') and shutil.which('xdotool'), 'needs Xvfb and xdotool')
class WatchedBox(unittest.TestCase):
    """The answer box on a virtual display while its question's files change under it."""
    @classmethod
    def setUpClass(cls):
        cls.display = cls.enterClassContext(support.virtual_display(f'{SCREEN[0]}x{SCREEN[1]}x24')).name
        global DISPLAY
        DISPLAY = cls.display
        cls.env = themed_env()

    def setUp(self):
        self.folder = Path(tempfile.mkdtemp(prefix='watch-'))
        self.addCleanup(shutil.rmtree, self.folder, True)
        status_of(self.folder)
        self.xenv = dict(os.environ, DISPLAY=self.display)
        self.seen, self.buffer = [], b''

    def box(self, program=None, **more):
        spec = {'title': 'The coder asks', 'text': '', 'question': 'Which branch?', 'ok': 'Send answer', 'width': 640,
                'height': 420, 'fields': [{'multiline': True, 'name': 'Your answer'}], 'watch': watch_of(self.folder),
                **more}
        self.proc = subprocess.Popen([sys.executable, *(program or [str(LISTBOX)])], stdin=subprocess.PIPE,
                                     env=dict(self.env, LISTBOX_REPORT='1'), stdout=subprocess.PIPE,
                                     stderr=subprocess.PIPE)

        def end():
            if self.proc.poll() is None:
                self.proc.kill()
                self.proc.wait(timeout=5)
            for stream in (self.proc.stdout, self.proc.stderr):
                stream.close()
        self.addCleanup(end)
        self.proc.stdin.write(json.dumps(spec).encode())
        self.proc.stdin.close()

    def report(self, state, timeout=8):
        """The next report of this state (the status is rewritten meanwhile, as a running relay does)."""
        end = time.monotonic() + timeout
        while time.monotonic() < end:
            if self.fresh:
                os.utime(self.folder / 'status.json')
            if select.select([self.proc.stderr], [], [], 0.2)[0]:
                chunk = os.read(self.proc.stderr.fileno(), 65536)
                if not chunk:
                    break
                self.buffer += chunk
                *lines, self.buffer = self.buffer.split(b'\n')
                found = [json.loads(line[7:]) for line in lines if line.startswith(b'watch: ')]
                self.seen += found
                for one in found:
                    if one['state'] == state:
                        return one
        self.fail(f'no {state!r} report in {self.seen}')

    fresh = True

    def keys(self, *keys, typed=None):
        time.sleep(0.4)
        if typed:
            subprocess.run(['xdotool', 'type', '--delay', '30', typed], env=self.xenv, check=False)
        for key in keys:
            subprocess.run(['xdotool', 'key', key], env=self.xenv, check=False)
            time.sleep(0.2)
        time.sleep(0.3)

    def ended(self, timeout=5):
        try:
            code = self.proc.wait(timeout=timeout)
        except subprocess.TimeoutExpired:
            self.fail(f'the box did not close: {self.seen}')
        return code, self.proc.stdout.read().decode().strip()

    def centre_of_send(self):
        """Where the main button is drawn: the right half, along the bottom of a window that is as tall as its
        question and field need."""
        found = subprocess.run(['xdotool', 'search', '--sync', '--name', 'Workspace', 'getwindowgeometry', '--shell'],
                               env=self.xenv, capture_output=True, text=True, timeout=10).stdout
        geometry = dict(line.split('=') for line in found.split() if '=' in line)
        return (int(geometry['X']) + int(geometry['WIDTH']) * 3 // 4,
                int(geometry['Y']) + int(geometry['HEIGHT']) - 47)

    def test_a_box_that_opened_by_itself_takes_no_stray_key(self):
        self.box(opened=True)
        self.report('open')
        self.keys('Return', 'space', 'Tab', 'space', 'Return', 'shift+Tab', 'Return')
        self.assertIsNone(self.proc.poll(), self.seen)          # nothing sent, nothing closed
        self.keys('Escape')                                     # typed now (the spaces and new lines): it stays
        self.assertIsNone(self.proc.poll())
        self.keys('ctrl+a', 'BackSpace')                        # the helper types before it presses keys
        self.keys(typed='main')
        self.keys('Escape')
        self.assertIsNone(self.proc.poll())
        self.keys('ctrl+Return')
        self.assertEqual(self.ended(), (0, 'main'))

    def test_an_untouched_box_that_opened_by_itself_closes_on_escape(self):
        self.box(opened=True)
        self.report('open')
        self.keys('Escape')
        self.assertEqual(self.ended(), (1, ''))

    def test_a_click_sends_from_a_box_that_opened_by_itself(self):
        self.box(opened=True)
        self.report('open')
        self.keys(typed='main')
        x, y = self.centre_of_send()
        subprocess.run(['xdotool', 'mousemove', str(x), str(y), 'click', '1'], env=self.xenv, check=False)
        self.assertEqual(self.ended(), (0, 'main'))

    def test_control_enter_sends_nothing_while_send_is_off(self):
        os.utime(self.folder / 'status.json', (time.time() - 60,) * 2)
        self.fresh = False
        self.box(opened=True)
        self.report('checking')
        self.keys('ctrl+Return', typed='main')
        self.keys('ctrl+Return')
        self.assertIsNone(self.proc.poll())

    def test_an_untouched_box_closes_as_cancel_when_the_question_goes(self):
        self.box()
        self.report('open')
        status_of(self.folder, questions=[])
        self.assertTrue(self.report('gone')['closing'])
        self.assertEqual(self.ended(), (1, ''))

    def test_typed_words_stay_to_be_selected_with_send_off_then_close(self):
        self.box()
        self.report('open')
        self.keys(typed='keep the main one')
        status_of(self.folder, mode='stopped')
        gone = self.report('gone')
        self.assertEqual((gone['closing'], gone['ok'], gone['cancel'], gone['editable']), (False, False, 'Close', False))
        self.assertEqual(gone['note'], 'The relay has stopped. Your words were not sent.')
        self.keys('ctrl+a', 'ctrl+c', typed='x')       # no longer edited; still selected and copied
        self.assertIsNone(self.proc.poll())
        if shutil.which('xclip'):
            copied = subprocess.run(['xclip', '-selection', 'clipboard', '-o'], env=self.xenv, capture_output=True,
                                    text=True, timeout=5)
            self.assertEqual(copied.stdout.strip(), 'keep the main one')
        self.keys('Escape')
        self.assertEqual(self.ended(), (1, ''))

    def test_a_stale_status_turns_send_off_until_a_fresh_one_comes(self):
        os.utime(self.folder / 'status.json', (time.time() - 60,) * 2)
        self.fresh = False
        self.box()
        checking = self.report('checking')
        self.assertEqual((checking['ok'], checking['note']), (False, 'Checking whether the question is still open'))
        self.fresh = True
        self.assertTrue(self.report('open')['ok'])
        self.keys(typed='main')
        # Cancel | Send answer, the main button at the right half of a 640-wide box, as for any form; Return in the
        # field is a new line, so the button is reached by Tab.
        self.keys('Tab', 'Tab', 'Return')
        code, out = self.ended()
        self.assertEqual((code, out), (0, 'main'))

    def test_a_word_being_composed_counts_as_typing(self):
        driver = self.folder / 'driver.py'
        driver.write_text(f"""import importlib.util, json
spec = importlib.util.spec_from_file_location('listbox', {str(LISTBOX)!r})
listbox = importlib.util.module_from_spec(spec)
spec.loader.exec_module(listbox)
watching = listbox.watching


def composing_first(dialog, box, fields, composing, watch):
    fields[0].emit('preedit-changed', 'ni')   # an input method has begun a word; the field still reads empty
    status = json.load(open(watch['status']))
    status['questions'] = []
    json.dump(status, open(watch['status'], 'w'))
    watching(dialog, box, fields, composing, watch)


listbox.watching = composing_first
listbox.main()
""")
        self.box([str(driver)])
        gone = self.report('gone')
        self.assertEqual((gone['closing'], gone['ok'], gone['editable']), (False, False, True))   # the word ends first
        self.assertIsNone(self.proc.poll())


if __name__ == '__main__':
    unittest.main()
