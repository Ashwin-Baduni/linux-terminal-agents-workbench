#!/usr/bin/env python3
"""The test-safety guards in tests/support.py: the suites' environment, the traps, the leftover check and the
virtual display. Each test builds a scratch environment of its own, so its trapped calls stay out of the runner's log.
Run: tests/run.py repo (or run this file directly)."""
import os
from pathlib import Path
import shutil
import signal
import subprocess
import sys
import tempfile
import unittest
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import support  # noqa: E402

support.home()


def scratch(test):
    folder = Path(tempfile.mkdtemp(prefix='test-safety-'))
    test.addCleanup(shutil.rmtree, folder, ignore_errors=True)
    return folder


class Environment(unittest.TestCase):
    def setUp(self):
        self.root = scratch(self)
        self.home = self.root / 'home'
        self.env = support.environment(self.home)

    def test_the_live_socket_display_and_bus_are_out_of_reach(self):
        env = self.env
        self.assertEqual(env['HOME'], str(self.home))
        self.assertNotEqual(env['WORKSPACE_TMUX_SOCKET'], support.LIVE_SOCKET)
        for name in ('TMUX', 'TMUX_PANE', 'DISPLAY'):
            self.assertNotIn(name, env)
        safety = self.root / support.SAFETY_FOLDER
        for name in ('TMUX_TMPDIR', 'XDG_RUNTIME_DIR'):
            self.assertTrue(Path(env[name]).is_relative_to(safety), name)
        self.assertEqual(Path(env['XDG_RUNTIME_DIR']).stat().st_mode & 0o777, 0o700)
        self.assertFalse((Path(env['XDG_RUNTIME_DIR']) / env['WAYLAND_DISPLAY']).exists())
        self.assertTrue(env['DBUS_SESSION_BUS_ADDRESS'].startswith('unix:path=' + env['XDG_RUNTIME_DIR'] + '/'))

    def test_power_off_and_the_save_are_harmless(self):
        self.assertEqual(Path(self.env['AGENT_PAIR_POWEROFF']), self.root / support.SAFETY_FOLDER / 'traps/poweroff')
        self.assertNotIn('exec ', (self.root / support.SAFETY_FOLDER / 'traps/poweroff').read_text())
        self.assertEqual(self.env['AGENT_PAIR_SAVE_COMMAND'], 'true')

    def test_path_has_the_traps_first_and_nothing_from_the_real_home(self):
        entries = self.env['PATH'].split(os.pathsep)
        self.assertEqual(entries[0], str(self.root / support.SAFETY_FOLDER / 'traps'))
        self.assertEqual(entries[1], str(self.home / '.local/bin'))
        self.assertEqual(entries[-1], str(self.root / support.SAFETY_FOLDER / 'tools'))
        for entry in entries:
            self.assertFalse(Path(entry).resolve().is_relative_to(support.REAL_HOME), entry)

    def test_inherited_pointers_at_the_live_machine_are_dropped(self):
        live = {name: '/live/' + name for name in support.INHERITED_LIVE}
        with mock.patch.dict(os.environ, live):
            env = support.environment(self.home)
        for name in support.INHERITED_LIVE:
            self.assertNotEqual(env.get(name), '/live/' + name, name)

    def test_the_real_home_and_the_live_socket_are_refused(self):
        with self.assertRaises(support.LiveHome):
            support.environment(support.REAL_HOME)
        with self.assertRaises(support.LiveHome):
            support.check_home(Path('/'))
        for name in (support.LIVE_SOCKET, support.LIVE_TMUX_DIR + '/' + support.LIVE_SOCKET):
            with self.assertRaises(support.LiveSocket):
                support.check_socket(name)
        self.assertEqual(support.check_socket('menu-live-1234'), 'menu-live-1234')


class Traps(unittest.TestCase):
    def setUp(self):
        self.root = scratch(self)
        self.env = support.environment(self.root / 'home')

    def run_in(self, *argv, **extra):
        return subprocess.run(argv, env=dict(self.env, **extra), capture_output=True, text=True, timeout=30)

    def calls(self):
        return [line.split('\t')[0] for line in support.take_trap_calls(self.root / 'home')]

    @unittest.skipUnless(shutil.which('tmux'), 'tmux is not installed')
    def test_tmux_refuses_the_live_socket_and_runs_otherwise(self):
        # -V never reaches a server, so these are harmless even if a refusal failed.
        self.assertEqual(self.run_in('tmux', '-L', support.LIVE_SOCKET, '-V').returncode, 1)
        self.assertEqual(self.run_in('tmux', '-S', support.LIVE_TMUX_DIR + '/default', '-V').returncode, 1)
        self.assertEqual(self.run_in('tmux', '-V', TMUX=support.LIVE_TMUX_DIR + '/' + support.LIVE_SOCKET + ',1,0')
                         .returncode, 1)
        self.assertEqual(self.run_in('tmux', '-V', TMUX_TMPDIR='').returncode, 1)   # the desktop's default socket
        self.assertEqual(self.run_in('tmux', '-L', 'own-socket', '-V').returncode, 0)
        self.assertEqual(self.calls(), [f'tmux -L {support.LIVE_SOCKET} -V', f'tmux -S {support.LIVE_TMUX_DIR}/default -V',
                                        'tmux -V', 'tmux -V'])

    @unittest.skipUnless(shutil.which('tmux'), 'tmux is not installed')
    def test_a_bare_tmux_meets_only_the_runs_own_empty_socket(self):
        # What an agent's shell inside the Workspace would run: no -L or -S. TMUX is gone, TMUX_TMPDIR is private.
        result = self.run_in('tmux', 'display', '-p', '#{socket_path}')
        self.assertNotEqual(result.returncode, 0)
        self.assertIn(self.env['TMUX_TMPDIR'] + f'/tmux-{os.getuid()}/default', result.stderr)
        self.assertEqual(self.calls(), [])

    def test_power_dialogs_notifications_and_agents_are_recorded_and_fail(self):
        # The power traps by their own paths, and arguments that would be harmless even for the real programs.
        traps = self.root / support.SAFETY_FOLDER / 'traps'
        self.assertEqual(Path(self.env['AGENT_PAIR_POWEROFF']), traps / 'poweroff')
        for argv in ([self.env['AGENT_PAIR_POWEROFF'], '--help'], [str(traps / 'shutdown'), '--help'],
                     ['zenity', '--info', '--text', 'x'], ['notify-send', 'x'], ['claude', '--version'],
                     ['systemctl', '--user', 'start', 'no-such.service']):
            result = self.run_in(*argv)
            self.assertEqual(result.returncode, 1, argv)
            self.assertIn('workbench tests:', result.stderr)
        self.assertEqual(self.calls(), ['poweroff --help', 'shutdown --help', 'zenity --info --text x', 'notify-send x',
                                        'claude --version', 'systemctl --user start no-such.service'])

    def test_zenity_needs_a_virtual_display_of_the_tests_own(self):
        result = self.run_in('zenity', '--info', '--text', 'x', DISPLAY=':0', WORKBENCH_VIRTUAL_DISPLAY=':0')
        self.assertEqual(result.returncode, 1)
        self.assertEqual(self.calls(), ['zenity --info --text x'])

    @unittest.skipUnless(shutil.which('systemctl'), 'systemctl is not installed')
    def test_a_read_only_systemctl_runs(self):
        result = self.run_in('systemctl', '--version')
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(self.calls(), [])

    def test_a_tests_own_stand_in_wins(self):
        own = self.root / 'bin'
        own.mkdir()
        (own / 'notify-send').write_text('#!/bin/sh\nexit 0\n')
        (own / 'notify-send').chmod(0o755)
        self.assertEqual(self.run_in('notify-send', 'x', PATH=f'{own}:{self.env["PATH"]}').returncode, 0)
        self.assertEqual(self.calls(), [])


class Leftovers(unittest.TestCase):
    def test_a_process_left_running_is_listed_and_stopped_by_pid(self):
        home = scratch(self) / 'home'
        process = subprocess.Popen(['sleep', '60'], env=dict(os.environ, WORKBENCH_STAGE=str(home)),
                                   start_new_session=True)
        self.addCleanup(process.wait)
        self.addCleanup(lambda: process.poll() is None and os.kill(process.pid, signal.SIGKILL))
        said = []
        problems = support.check_after(home, wait=0, say=said.append)
        self.assertEqual(problems, [f'left running: pid {process.pid}: sleep 60'])
        self.assertIn(f'  pid {process.pid}: sleep 60', said)
        self.assertEqual(process.wait(timeout=10), -signal.SIGTERM)
        self.assertEqual(support.leftovers(home), [])

    def test_a_clean_suite_has_no_problems(self):
        self.assertEqual(support.check_after(scratch(self) / 'home', wait=0), [])


@unittest.skipUnless(shutil.which('Xvfb') and shutil.which('xdotool'), 'needs Xvfb and xdotool')
class VirtualDisplay(unittest.TestCase):
    def test_a_display_of_its_own_then_everything_as_it_was(self):
        before = {key: os.environ.get(key) for key in ('DISPLAY', 'WAYLAND_DISPLAY', 'XDG_RUNTIME_DIR')}
        with support.virtual_display('640x480x24') as display:
            self.assertGreaterEqual(int(display.name[1:]), 100)
            self.assertEqual(os.environ['DISPLAY'], display.name)
            self.assertNotIn('WAYLAND_DISPLAY', os.environ)
            self.assertEqual(os.environ['XDG_RUNTIME_DIR'], str(display.runtime))
            size = subprocess.run(['xdotool', 'getdisplaygeometry'], capture_output=True, text=True, timeout=10)
            self.assertEqual(size.stdout.split(), ['640', '480'])
        self.assertEqual({key: os.environ.get(key) for key in before}, before)
        self.assertFalse(display.runtime.exists())
        self.assertFalse(Path(f'/tmp/.X11-unix/X{display.name[1:]}').exists())


if __name__ == '__main__':
    unittest.main()
