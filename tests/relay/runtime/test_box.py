#!/usr/bin/env python3
"""The answer box a version 4 relay opens by itself, for the pair, the three and the four (decision:
the-question-banner): when it starts one, once, and what holds it back. The idle reading, the clock and the start of the
box are stand-ins and the "screen" is a socket of the test's own that nothing listens to, so nothing reaches a bus or a
screen; the box itself is tested in tests/workspace/test_listbox.py and test_menu.py.
Run: tests/run.py relay-runtime, or this file (a staged home is made for it)."""
import importlib.util
import io
import json
import os
from pathlib import Path
import shutil
import signal
import socket
import sys
import tempfile
import unittest
from unittest import mock

import runtime_harness as h

HOME = h.stage_or_rerun()

SHAPES = ('pair', 'three', 'four')
QUESTION = 'Should archived rows count as well?'


def menu_module():
    spec = importlib.util.spec_from_file_location('menu_for_box', HOME / '.local/share/workspace/menu.py')
    menu = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(menu)
    return menu


class Box:
    """The started box's process: open until the test ends it."""

    def __init__(self, held):
        self.code, self.held = None, held

    def poll(self):
        return self.code

    def end(self, code=0):
        self.code = code
        for handle in self.held or ():
            handle.close()


class Reading:
    """One idle reading: its milliseconds, None for a failed one, 'slow' for one that never ends."""

    def __init__(self, value):
        self.value, self.killed = value, False
        self.stdout = io.BytesIO(b'' if value in (None, 'slow') else f'(uint64 {value},)\n'.encode())

    def poll(self):
        return None if self.value == 'slow' and not self.killed else 1 if self.value is None else 0

    def kill(self):
        self.killed = True

    def wait(self, timeout=None):
        return 0


class Opened(unittest.TestCase):
    def setUp(self):
        self.folder = Path(tempfile.mkdtemp(prefix='box-'))
        self.addCleanup(shutil.rmtree, self.folder, True)
        screen = socket.socket(socket.AF_UNIX)
        screen.bind(str(self.folder / 'screen'))
        self.addCleanup(screen.close)
        self.env({'AGENT_PAIR_QUESTION': 'box', 'AGENT_PAIR_IDLE': 'stand-in-idle', 'XDG_RUNTIME_DIR': str(self.folder),
                  'WAYLAND_DISPLAY': str(self.folder / 'screen'), 'XDG_ACTIVATION_TOKEN': 'an-old-one'})
        self.menu = menu_module()
        self.now, self.idle = 1000.0, 5000
        self.boxes, self.readings, self.takes_locks = [], [], False

    def env(self, values):
        patch = mock.patch.dict(os.environ, values)
        patch.start()
        self.addCleanup(patch.stop)

    def team(self, shape, strip='%9'):
        team = h.Team(self, shape, rules=5)
        system = sys.modules['wb_relay.system']
        before = system.spawn, system.idle_process, system.banner_process
        self.addCleanup(lambda: (setattr(system, 'spawn', before[0]), setattr(system, 'idle_process', before[1]),
                                 setattr(system, 'banner_process', before[2])))

        def spawn(args, env=None):
            expected = json.loads(env['AGENT_PAIR_ANSWER'])
            held = self.menu.answer_box_locks(True) if self.takes_locks else []
            box = Box(held)
            self.addCleanup(box.end)
            self.boxes.append(([str(a) for a in args], env, expected, box))
            if held is None:
                box.code = 4   # what menu.py ends with when another box is in front of him
            return box

        def reading(command):
            self.readings.append(command)
            return Reading(self.idle)

        def no_sender(command, errors=None):
            raise AssertionError('box mode starts no banner sender')
        system.spawn, system.idle_process, system.banner_process = spawn, reading, no_sender
        team.route.opener.clock = lambda: self.now
        if strip:
            team.route.config['relay_pane'] = strip
        team.ready()
        team.top, team.worker = team.roles[0], team.route.v4.topo.children(team.roles[0])[0]
        team.take(team.top)
        team.reply(team.top, f'PAIR-REQUEST {team.worker}\nRun the export. MARK-R\n---\nPAIR-WAIT #1 240m')
        team.number = team.item('MARK-R').number
        team.take(team.worker)
        return team

    def tick(self, team, times=1, seconds=0.5):
        for _ in range(times):
            self.now += seconds
            team.step()

    def ask(self, team, *texts, tell_top=False):
        parts = [f'PAIR-ASK\n{text}' for text in texts or (QUESTION,)]
        if tell_top:
            parts.append(f'PAIR-FYI {team.top}\nStill at it.')
        team.reply(team.worker, '\n---\n'.join(parts + [f'PAIR-WAIT #{team.number} 240m']))
        self.tick(team, 2)

    def block(self, team):
        team.take(team.top)
        team.reply(team.top, 'PAIR-STUCK\nWhich database holds the totals?')
        self.tick(team)

    def opened(self):
        return [expected['question'] for _, _, expected, _ in self.boxes]

    def notices(self, team):
        return [t for t, _ in team.notified if 'question' in t or 'needs you' in t]

    def test_it_opens_once_at_a_pause_in_his_input_and_sends_no_notice(self):
        for shape in SHAPES:
            with self.subTest(shape):
                self.boxes.clear()
                self.idle = 100
                team = self.team(shape)
                self.ask(team)
                self.tick(team, 6)
                self.assertEqual(self.opened(), [])          # he is typing
                self.idle = 2500
                self.tick(team, 3)
                [(args, env, expected, box)] = self.boxes
                self.assertEqual(args[1:], ['menu-do', '%9', ',0,0', 'relay/answer/1'])
                self.assertEqual((expected['question'], expected['by'], expected['opened']), (1, team.worker, True))
                self.assertNotIn('XDG_ACTIVATION_TOKEN', env)
                self.tick(team, 5)
                self.assertEqual(self.opened(), [1])         # one box while it is open
                box.end(0)                                   # he closed it without an answer
                self.tick(team, 8)
                self.assertEqual(self.opened(), [1])         # not again
                self.assertFalse(self.notices(team), team.notified)

    def test_after_a_minute_of_typing_it_opens_anyway(self):
        self.idle = 0
        team = self.team('pair')
        self.ask(team)
        self.tick(team, seconds=58)
        self.assertEqual(self.opened(), [])
        self.tick(team, seconds=3)
        self.assertEqual(self.opened(), [1])

    def test_without_a_reading_it_opens_after_five_seconds(self):
        for idle in (None, 'slow', 'no command'):
            with self.subTest(idle):
                self.boxes.clear()
                self.idle = idle
                self.env({'AGENT_PAIR_IDLE': 'none' if idle == 'no command' else 'stand-in-idle'})
                team = self.team('pair')
                self.ask(team)
                self.tick(team, 3, 1.0)
                self.assertEqual(self.opened(), [])
                self.tick(team, 3, 1.0)
                self.assertEqual(self.opened(), [1])

    def test_it_waits_while_another_answer_box_is_open(self):
        team = self.team('three')
        clicked = self.menu.answer_box_locks(False)          # one he opened, for any question
        self.ask(team)
        self.tick(team, 6)
        self.assertEqual(self.opened(), [])
        for handle in clicked:
            handle.close()
        self.tick(team, 3)
        self.assertEqual(self.opened(), [1])

    def test_two_relays_open_one_box_after_the_other(self):
        self.takes_locks = True
        first, second = self.team('pair'), self.team('four')
        self.ask(first)
        self.tick(first, 3)
        self.ask(second)
        self.tick(second, 6)
        self.assertEqual(len(self.boxes), 1)
        self.boxes[0][3].end(0)
        self.tick(second, 3)
        self.assertEqual(len(self.boxes), 2)

    def test_a_box_that_found_another_in_front_is_tried_again(self):
        team = self.team('pair')
        self.ask(team)
        self.tick(team, 2)
        self.boxes[0][3].end(4)
        self.tick(team, 4)
        self.assertEqual(self.opened(), [1, 1])

    def test_a_box_he_was_shown_is_not_opened_again_and_a_lock_alone_is_not_one(self):
        for shown in (True, False):
            with self.subTest(shown=shown):
                self.boxes.clear()
                team = self.team('pair')
                held = self.menu.answer_lock(team.route.relay_id(), 1)
                self.ask(team)
                self.tick(team, 4)
                self.assertEqual(self.opened(), [])
                if shown:
                    self.menu.mark_shown(team.route.relay_id(), 1)
                held.close()
                self.tick(team, 6)
                # A launch that took the lock and then showed nothing (a pause, a screen that failed) is tried again.
                self.assertEqual(self.opened(), [] if shown else [1])

    def test_the_strip_says_once_that_it_waits_for_another_box(self):
        team = self.team('pair')
        clicked = self.menu.answer_box_locks(False)
        self.ask(team)
        self.tick(team, 8)
        self.assertEqual(team.strip().count('waiting for another answer box'), 1, team.strip())
        for handle in clicked:
            handle.close()
        self.tick(team, 3)
        self.assertEqual(self.opened(), [1])

    def test_a_lock_that_cannot_be_asked_is_neither_free_nor_held(self):
        team = self.team('pair')
        held = self.menu.answer_box_locks(False)   # the files are there
        for handle in held:
            handle.close()
        box = sys.modules['wb_relay.runtime.box']

        def broken(*args):
            raise OSError(37, 'No locks available')
        with mock.patch.object(box.fcntl, 'flock', broken):
            self.ask(team)
            self.tick(team, 4)
        self.assertEqual(self.opened(), [])
        self.assertIn('The answer box does not open by itself here', team.strip())
        self.assertEqual(len(self.notices(team)), 1, team.notified)

    def test_a_reading_older_than_a_second_is_thrown_away(self):
        self.idle = 100
        team = self.team('pair')
        self.ask(team)
        self.idle = 5000
        self.tick(team, 4, 5.0)          # every reading is seen five seconds after it was taken
        self.assertEqual(self.opened(), [])
        self.tick(team, 3)
        self.assertEqual(self.opened(), [1])

    def test_after_waiting_for_another_box_it_reads_his_input_afresh(self):
        team = self.team('pair')
        clicked = self.menu.answer_box_locks(False)
        self.ask(team)
        self.tick(team, 6)
        self.idle = 100                  # he types while the other box closes
        for handle in clicked:
            handle.close()
        self.tick(team, 4)
        self.assertEqual(self.opened(), [])

    def test_the_status_names_the_process_that_writes_it(self):
        team = self.team('pair')
        self.ask(team)
        writer = json.loads((team.route.dir / 'status.json').read_text())['writer']
        stat = Path('/proc/self/stat').read_text().rsplit(')', 1)[1].split()
        self.assertEqual(writer, {'boot': Path('/proc/sys/kernel/random/boot_id').read_text().strip(),
                                  'pid': os.getpid(), 'start': int(stat[19])})

    def test_a_blocking_question_is_opened_first(self):
        for shape in SHAPES:
            with self.subTest(shape):
                self.boxes.clear()
                self.idle = 0
                team = self.team(shape)
                self.ask(team, tell_top=True)
                self.block(team)
                self.idle = 5000
                self.tick(team, 3)
                self.assertEqual(self.opened(), [2])
                self.boxes[0][3].end(0)
                self.tick(team, 3)
                self.assertEqual(self.opened(), [2, 1])

    def test_a_pause_holds_back_an_ordinary_box_and_a_stop_every_box(self):
        self.idle = 0
        team = self.team('pair')
        self.ask(team)
        team.route.control('pause', {'reason': 'lunch'})
        self.idle = 5000
        self.tick(team, 8, 10)
        self.assertEqual(self.opened(), [])
        team.relay.event_id = None
        team.route.control('resume', {})
        self.tick(team, 3)
        self.assertEqual(self.opened(), [1])
        self.boxes.clear()
        self.idle = 0
        team = self.team('three')
        self.ask(team)
        team.route.control('stop', {})
        self.idle = 5000
        self.tick(team, 8, 10)
        self.assertEqual(self.opened(), [])

    def test_without_a_screen_nothing_starts_and_the_notice_returns(self):
        for how in ('the test environment', 'a socket that is not there', 'no strip', 'no control program',
                    'the box failed'):
            with self.subTest(how):
                self.boxes.clear()
                if how == 'the test environment':
                    self.env({'WAYLAND_DISPLAY': 'workbench-tests-no-screen'})
                elif how == 'a socket that is not there':
                    self.env({'WAYLAND_DISPLAY': str(self.folder / 'gone')})
                else:
                    self.env({'WAYLAND_DISPLAY': str(self.folder / 'screen')})
                team = self.team('pair', strip='' if how == 'no strip' else '%9')
                if how == 'no control program':
                    def missing(args, env=None):
                        raise FileNotFoundError(2, 'No such file or directory')
                    sys.modules['wb_relay.system'].spawn = missing
                with mock.patch.dict(os.environ, {'TMUX_PANE': ''}):
                    self.ask(team)
                    self.tick(team, 2)
                    if how == 'the box failed':
                        self.boxes[0][3].end(3)
                        self.tick(team, 2)
                self.assertEqual(len(self.boxes), 1 if how == 'the box failed' else 0)
                self.assertEqual(team.strip().count('The answer box does not open by itself here'), 1, team.strip())
                self.assertEqual([t for t, _ in team.notified if 'question' in t],
                                 [f'Agent relay — the {team.worker} has a question'])
                team.route.control('answer', {'text': 'yes', 'question': 1, 'expect': 'open'})
                self.tick(team, 3)
                team.take(team.worker)                       # the answer reaches it in a turn of the relay's
                team.reply(team.worker, f'PAIR-ASK\nAnd the drafts?\n---\nPAIR-WAIT #{team.number} 240m')
                self.tick(team, 4)
                self.assertEqual(len(self.boxes), 1 if how == 'the box failed' else 0)
                self.assertEqual(len([t for t, _ in team.notified if 'question' in t]), 2, team.notified)

    def test_switched_off_nothing_is_read_or_opened(self):
        os.environ.pop('AGENT_PAIR_QUESTION')
        self.env({'AGENT_PAIR_BANNER': 'none'})
        team = self.team('pair')
        self.ask(team)
        self.tick(team, 8, 10)
        self.assertEqual((self.boxes, self.readings), ([], []))
        self.assertEqual(len([t for t, _ in team.notified if 'question' in t]), 1, team.notified)


class Reader(unittest.TestCase):
    """The reading itself never holds the relay's tick."""

    def setUp(self):
        h.load()
        self.opener = sys.modules['wb_relay.runtime.box'].Opener()
        self.opener.clock = lambda: 1000.0

    def test_output_held_open_by_another_process_is_not_waited_for(self):
        read, write = os.pipe()
        self.addCleanup(os.close, write)
        os.write(write, b'(uint64 4321,)\n')

        class Held(Reading):
            stdout = None
        process = Held(4321)
        process.stdout = os.fdopen(read, 'rb')

        def stuck(*args):
            raise AssertionError('the reading waited for the end of its output')
        self.addCleanup(signal.signal, signal.SIGALRM, signal.signal(signal.SIGALRM, stuck))
        signal.alarm(5)
        self.addCleanup(signal.alarm, 0)
        self.opener.reading, self.opener.asked_at = process, 1000.0
        self.assertEqual(self.opener.read_idle(), (True, 4321))

    def test_a_reader_that_does_not_end_is_not_waited_for(self):
        class Stuck(Reading):
            waited = 0

            def poll(self):
                return None

            def wait(self, timeout=None):
                Stuck.waited += 1
                return 0
        process = Stuck('slow')
        self.opener.reading = process
        self.opener.drop_reading()
        self.assertEqual((process.killed, Stuck.waited, self.opener.reading), (True, 0, None))


class Modes(unittest.TestCase):
    """What the environment asks for; a test relay's asks for nothing that opens (tests/support.py)."""

    def setUp(self):
        h.load()
        self.box = sys.modules['wb_relay.runtime.box']

    def test_the_mode(self):
        for named, banner, found in ((None, None, 'box'), (None, 'none', 'none'), (None, 'a-sender', 'box'),
                                     ('banner', None, 'banner'), ('box', 'none', 'box'), ('none', None, 'none'),
                                     ('nonsense', 'none', 'none')):
            values = {k: v for k, v in (('AGENT_PAIR_QUESTION', named), ('AGENT_PAIR_BANNER', banner)) if v}
            with mock.patch.dict(os.environ, values, clear=True):
                self.assertEqual(self.box.question_mode(), found, (named, banner))

    def test_a_test_relay_opens_and_reads_nothing(self):
        import support
        env = support.environment(HOME)
        with mock.patch.dict(os.environ, env, clear=True):
            self.assertEqual(self.box.question_mode(), 'none')
            self.assertFalse(self.box.screen_reachable())
            command = self.box.idle_command()
        # Even a relay told to open a box reads only the bus the test environment names, which leads nowhere.
        self.assertTrue(command is None or env['DBUS_SESSION_BUS_ADDRESS'] in command, command)

    def test_the_idle_reading_never_starts_a_bus(self):
        with mock.patch.dict(os.environ, {'XDG_RUNTIME_DIR': '/nonexistent'}, clear=True):
            self.assertIsNone(self.box.idle_command())

    def test_the_banner_sender_leaves_its_error_output_in_the_log(self):
        folder = Path(tempfile.mkdtemp(prefix='box-log-'))
        self.addCleanup(shutil.rmtree, folder, True)
        process = sys.modules['wb_relay.system'].banner_process(
            [sys.executable, '-c', 'import sys; print("the reason", file=sys.stderr)'], folder / 'relay.log')
        process.wait(timeout=20)
        process.stdin.close()
        process.stdout.close()
        self.assertIn('the reason', (folder / 'relay.log').read_text())


if __name__ == '__main__':
    unittest.main(verbosity=2)
