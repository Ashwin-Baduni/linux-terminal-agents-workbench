#!/usr/bin/env python3
"""The Workspace's list dialog (listbox.py) behaves like zenity's list: it is driven with real key presses on a
virtual display (an Xvfb of its own from support.virtual_display(), never the live screen; needs xvfb and xdotool,
and skips without them).
Run: tests/run.py palette (or run this file directly)."""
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
        DISPLAY = cls.enterClassContext(support.virtual_display('900x600x24')).name   # stopped after the class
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

    def buttons_of(self, spec):
        """The class each button got (LISTBOX_REPORT), then Escape."""
        env = dict(self.env, LISTBOX_REPORT='1')
        proc = subprocess.Popen([sys.executable, str(LISTBOX)], env=env, stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                                stderr=subprocess.PIPE, text=True)
        proc.stdin.write(json.dumps(spec))
        proc.stdin.close()
        time.sleep(2.0)
        subprocess.run(['xdotool', 'key', 'Escape'], env=dict(os.environ, DISPLAY=DISPLAY), check=False)
        try:
            _, err = proc.communicate(timeout=5)
        except subprocess.TimeoutExpired:
            proc.kill()
            self.fail('the dialog did not close')
        line = next((l for l in err.splitlines() if l.startswith('buttons: ')), 'buttons: {}')
        return json.loads(line[len('buttons: '):])

    def test_each_button_gets_the_colour_of_what_it_does(self):
        # Open/Choose/Start/Send blue, New/Create/OK/Yes green, Cancel/No/Close/Keep amber,
        # Back/Other plain; the stylesheet gives each a faint edge and turns every button rose under the pointer.
        found = self.buttons_of({'title': 'Workspaces', 'rows': [['a', 'A']], 'ok': 'Open', 'extra': ['New']})
        self.assertEqual(found, {'Cancel': 'hold', 'Open': 'go', 'New': 'yes'})
        found = self.buttons_of({'title': 'Step', 'rows': [['a', 'A']], 'ok': 'Choose', 'extra': ['Back']})
        self.assertEqual(found, {'Cancel': 'hold', 'Choose': 'go', 'Back': 'plain'})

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
