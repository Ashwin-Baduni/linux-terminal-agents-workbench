#!/usr/bin/env python3
"""tests/run.py ends the processes it started, however the run ends, and only those. Each test starts the runner as a
process of its own on a made-up suite that starts helpers the way real suites do (a plain child, a child that left its
process group, a daemon whose parent is gone, one that no longer carries the run's environment), then stops the runner
(SIGTERM, SIGINT) or lets the suite end, and looks at /proc. What the runner started, in a process group of its own or
with the run's marker in its environment, must end. A process it did not start must not, even when its command line
or environment names the run's scratch folder: a person following a test log in another terminal. The helpers sleep for
an odd number of seconds, so the check finds them without trusting the runner.
Run: tests/run.py tooling (or run this file directly)."""
import os
from pathlib import Path
import re
import shutil
import signal
import subprocess
import sys
import threading
import time
import unittest
from unittest import mock

TESTS = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(TESTS))
sys.path.insert(0, str(TESTS.parent / 'tools/ci'))
import reaper  # noqa: E402
import support  # noqa: E402

support.home()

# The odd durations name the helpers; no other process on a machine sleeps for them.
HELPER = re.compile(r'(?:sleep (31[78]\d)|\S*python\S* -c import time; time\.sleep\((31[78]\d)\)(?: .*)?)$')
# What the runner started, and ends: in its suite's group, or still carrying the run's environment.
OWNED = ('3171', '3172', '3174', '3175', '3177', '3178')
# What it cannot show it started, and leaves alone: a helper that left its group with a scrubbed environment, and
# the two observers the tests start themselves.
UNOWNED = ('3173', '3176', '3180', '3181')
RUNNER = ('import sys; sys.path.insert(0, {tests!r}); import run; run.SUITES = {{"made-up": [{script!r}]}}; '
          'run.SPLITS = {{{script!r}: 1}}; sys.argv = ["run.py", *{options!r}, "made-up"]; sys.exit(run.main())')
# What a suite does when it starts helpers: each line says how one of them hides from a naive cleanup.
STARTS_HELPERS = '''
import os, subprocess, sys, time
scratch = os.path.dirname(os.environ['HOME'])
bare = {'PATH': os.environ['PATH']}                                       # an environment with nothing of the run in it
subprocess.Popen(['sleep', '3171'])                                       # an ordinary child, in the suite's own group
subprocess.Popen(['sleep', '3172'], start_new_session=True)               # left the group; the run's environment kept
subprocess.Popen([sys.executable, '-c', 'import time; time.sleep(3173)', scratch],   # left the group, environment
                 start_new_session=True, env=bare)                                    # scrubbed: only its command line
subprocess.Popen(['sh', '-c', 'setsid sleep 3174 > /dev/null 2>&1 &'])    # a daemon whose parent has gone
'''
# Waits to be stopped.
HOLDS = STARTS_HELPERS + "print('READY', flush=True)\ntime.sleep(600)\n"
# Tests that each start a helper that left the group and then wait, for the runner to split over two shards.
HOLDS_IN_SHARDS = '''
import subprocess, time, unittest
class Hold(unittest.TestCase):
    def hold(self, seconds):
        subprocess.Popen(['sleep', seconds], start_new_session=True)
        print('READY', flush=True)
        time.sleep(600)
    def test_a(self):
        self.hold('3177')
    def test_b(self):
        self.hold('3178')
unittest.main()
'''
# Ends by itself, once the test has started its observers (a file appears in the scratch folder), and leaves two helpers
# behind: one in its group with nothing of the run in its environment, one out of the group with that and only the
# scratch folder in its command line.
LEAVES_HELPERS = '''
import os, subprocess, sys, time
scratch = os.path.dirname(os.environ['HOME'])
bare = {'PATH': os.environ['PATH']}
subprocess.Popen(['sleep', '3175'], env=bare)                             # in the suite's group, no environment marker
subprocess.Popen([sys.executable, '-c', 'import time; time.sleep(3176)', scratch],
                 start_new_session=True, env=bare)                        # out of the group, no marker
print('READY', flush=True)
while not os.path.exists(os.path.join(scratch, 'observers-started')):
    time.sleep(0.1)
print('PASS: the made-up check passed', flush=True)
'''


def processes():
    """Every process that is not a zombie: (pid, command line, environment as bytes). Read from /proc, independent of
    the code under test."""
    found = []
    for entry in Path('/proc').iterdir():
        if not entry.name.isdigit() or int(entry.name) == os.getpid():
            continue
        try:
            if (entry / 'stat').read_text().rsplit(')', 1)[1].split()[0] == 'Z':
                continue
            command = (entry / 'cmdline').read_bytes().replace(b'\0', b' ').decode(errors='replace').strip()
            found.append((int(entry.name), command, (entry / 'environ').read_bytes()))
        except (OSError, IndexError):
            continue
    return found


def helpers(*numbers):
    """The made-up helpers (those that sleep for these numbers of seconds; all when none is named) still running."""
    found = set()
    for pid, command, _ in processes():
        match = HELPER.match(command)
        if match and (not numbers or (match.group(1) or match.group(2)) in numbers):
            found.add((pid, command))
    return found


class Runner(unittest.TestCase):
    def start(self, suite, *options):
        """The runner on one made-up suite, in a session of its own, with the lines it prints collected as they come."""
        script = Path(os.environ['TMPDIR']) / f'{self.id().rsplit(".", 1)[1]}.py'
        script.write_text(suite)
        self.addCleanup(script.unlink, missing_ok=True)
        self.process = subprocess.Popen([sys.executable, '-c', RUNNER.format(tests=str(TESTS), script=str(script),
                                                                              options=list(options))],
                                        stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True,
                                        start_new_session=True)
        self.addCleanup(self.end_everything, self.process)
        self.lines, self.changed = [], threading.Condition()
        self.reader = threading.Thread(target=self.read, args=(self.process, self.lines, self.changed), daemon=True)
        self.reader.start()
        return self.process

    @staticmethod
    def read(process, lines, changed):
        """Collect what one runner prints. It ends when every holder of the runner's output has gone, which a helper
        left running by design (one the runner did not start and so did not end) may take a long time to do."""
        for line in process.stdout:
            with changed:
                lines.append(line.rstrip('\n'))
                changed.notify_all()
        process.stdout.close()

    def wait_for_line(self, start, timeout=60):
        """The first line printed that starts with start."""
        deadline = time.monotonic() + timeout
        with self.changed:
            while True:
                for line in self.lines:
                    if line.startswith(start):
                        return line
                if time.monotonic() >= deadline or not self.reader.is_alive():
                    self.fail(f'The runner never printed {start!r}:\n' + '\n'.join(self.lines))
                self.changed.wait(0.3)

    def wait_for_helpers(self, *numbers):
        deadline = time.monotonic() + 20
        while len(helpers(*numbers)) < len(numbers) and time.monotonic() < deadline:
            time.sleep(0.1)
        self.assertEqual(len(helpers(*numbers)), len(numbers), helpers())

    def scratch_of_the_run(self):
        scratch = Path(self.wait_for_line('Staged ').split(' into ', 1)[1]).parent
        self.assertTrue(scratch.name.startswith('workbench-tests-'), scratch)
        self.addCleanup(shutil.rmtree, scratch, ignore_errors=True)   # only a runner that failed leaves it
        return scratch

    def observers(self, scratch):
        """Two processes the test starts itself, not the runner, that a person might leave running: one whose command
        line names the scratch folder (tail -f of a test log), one whose environment does (a shell that cd'd into
        it). Returns their pids."""
        by_command = subprocess.Popen([sys.executable, '-c', 'import time; time.sleep(3180)', str(scratch)],
                                      env={'PATH': os.environ['PATH']}, start_new_session=True)
        by_environment = subprocess.Popen([sys.executable, '-c', 'import time; time.sleep(3181)'],
                                          env={'PATH': os.environ['PATH'], 'PWD': str(scratch)},
                                          start_new_session=True)
        for process in (by_command, by_environment):
            self.addCleanup(process.wait)
            self.addCleanup(process.kill)
        self.wait_for_helpers('3180', '3181')
        return by_command.pid, by_environment.pid

    def end_everything(self, process):
        """Whatever a failing test leaves: the runner's group and the helpers, found without the code under test."""
        for kill in (lambda: os.killpg(process.pid, signal.SIGKILL),
                     *(lambda pid=pid: os.kill(pid, signal.SIGKILL) for pid, _ in helpers())):
            try:
                kill()
            except OSError:
                pass
        process.wait()

    def assert_owned_helpers_ended_and_others_left_alone(self, scratch, text, observers):
        """The helpers the runner started are gone; the ones it could not show it started are running still, and the
        report says it left them alone; the scratch folder is gone."""
        deadline = time.monotonic() + 5
        while helpers(*OWNED) and time.monotonic() < deadline:
            time.sleep(0.2)
        self.assertEqual(helpers(*OWNED), set(), 'the runner left what it started running')
        self.assertFalse(scratch.exists(), 'the run left its scratch folder behind')
        alive = {pid for pid, _ in helpers(*UNOWNED)}
        for pid in observers:
            self.assertIn(pid, alive, f'the runner ended pid {pid}, which it did not start')
            self.assertRegex(text, rf'(?s)Left alone.*pid {pid}: ')

    def test_stopping_the_runner_ends_what_the_suite_started_and_nothing_else(self):
        for number in (signal.SIGTERM, signal.SIGINT):
            with self.subTest(number.name):
                self.start(HOLDS)
                scratch = self.scratch_of_the_run()
                observers = self.observers(scratch)
                self.wait_for_line('READY')
                self.wait_for_helpers('3171', '3172', '3173', '3174')
                self.process.send_signal(number)
                code = self.process.wait(timeout=60)
                self.wait_for_line('Result:')
                text = '\n'.join(self.lines)
                self.assertEqual(code, 128 + number, text)
                self.assertIn(f'Interrupted by {number.name}', text)
                self.assert_owned_helpers_ended_and_others_left_alone(scratch, text, observers)
                # What it ended is listed: the helpers it started, as the system shows them. The one that dropped the
                # run's environment and left the group is among those it left alone.
                for seconds in ('3171', '3172', '3174'):
                    self.assertRegex(text, rf'pid \d+: .*sleep[ (]{seconds}\b')
                ended, _, alone = text.partition('Left alone')
                self.assertIn('time.sleep(3173)', alone)
                self.assertNotIn('time.sleep(3173)', ended)
                self.assertNotIn('Traceback', text)
                for pid, _ in helpers():
                    os.kill(pid, signal.SIGKILL)   # the helpers the runner rightly left running

    def test_stopping_the_runner_ends_every_shard_and_what_each_started(self):
        self.start(HOLDS_IN_SHARDS, '--shards', '2')
        scratch = self.scratch_of_the_run()
        observers = self.observers(scratch)
        script = self.id().rsplit('.', 1)[1]
        self.wait_for_line(f'[{script} 1/2] READY')
        self.wait_for_line(f'[{script} 2/2] READY')
        self.wait_for_helpers('3177', '3178')
        self.process.send_signal(signal.SIGTERM)
        code = self.process.wait(timeout=60)
        self.wait_for_line('Result:')
        text = '\n'.join(self.lines)
        self.assertEqual(code, 128 + signal.SIGTERM, text)
        self.assert_owned_helpers_ended_and_others_left_alone(scratch, text, observers)
        for seconds in ('3177', '3178'):
            self.assertRegex(text, rf'pid \d+: .*sleep[ (]{seconds}\b')
        self.assertNotIn('Traceback', text)

    def test_a_suite_that_ends_leaving_helpers_fails_and_only_what_it_started_is_ended(self):
        self.start(LEAVES_HELPERS)
        scratch = self.scratch_of_the_run()
        observers = self.observers(scratch)
        self.wait_for_line('READY')
        (scratch / 'observers-started').write_text('')
        code = self.process.wait(timeout=60)
        self.wait_for_line('Result:')
        text = '\n'.join(self.lines)
        self.assertEqual(code, 1, text)
        self.assert_owned_helpers_ended_and_others_left_alone(scratch, text, observers)
        self.assertRegex(text, r'left running: pid \d+: .*sleep[ (]3175\b')      # in the group: a safety problem
        # Named only, not started by the run: left alone, and no failure.
        self.assertNotRegex(text, r'left running: pid \d+: .*time\.sleep\(3176\)')
        self.assertRegex(text, r'(?s)Left alone.*pid \d+: .*time\.sleep\(3176\)')
        self.assertNotIn('time.sleep(3176)', text.partition('Left alone')[0])
        for pid, _ in helpers():
            os.kill(pid, signal.SIGKILL)   # the helpers the runner rightly left running


class Reaper(unittest.TestCase):
    def test_a_group_nobody_is_in_is_never_signalled(self):
        # Its number may have been given to some other process since the suite that had it ended.
        unused = max(int(name) for name in os.listdir('/proc') if name.isdigit()) + 100000
        with mock.patch.object(reaper.os, 'killpg') as killpg:
            self.assertEqual(reaper.end([], groups={unused}), [])
        killpg.assert_not_called()

    def test_the_runner_and_its_parents_are_never_ended(self):
        with mock.patch.object(reaper.os, 'kill') as kill, mock.patch.object(reaper.os, 'killpg') as killpg:
            ours = [proc for proc in reaper.everything() if proc.pid in reaper.ancestors()]
            self.assertTrue(ours)
            self.assertEqual(reaper.end(ours, groups={os.getpgrp()}), [])
        kill.assert_not_called()
        killpg.assert_not_called()

    def start(self, environment, command='import time; time.sleep(3182)'):
        process = subprocess.Popen([sys.executable, '-c', command], env=dict(PATH=os.environ['PATH'], **environment),
                                   start_new_session=True)
        self.addCleanup(process.wait)
        self.addCleanup(process.kill)
        return process

    def test_a_process_is_marked_only_by_the_exact_entry_in_its_environment(self):
        wanted = 'f00dfacecafe0001'
        mine = self.start({reaper.MARKER: wanted})
        another_run = self.start({reaper.MARKER: wanted + '9'})                      # a longer id: another run
        inside_a_value = self.start({'NOTE': f'{reaper.MARKER}={wanted}'})           # the text, not the entry
        in_the_command = self.start({}, f'import time; time.sleep(3183)  # {reaper.MARKER}={wanted}')
        deadline = time.monotonic() + 10
        while {proc.pid for proc in reaper.marked(wanted)} != {mine.pid} and time.monotonic() < deadline:
            time.sleep(0.1)
        self.assertEqual({proc.pid for proc in reaper.marked(wanted)}, {mine.pid})
        self.assertEqual({proc.pid for proc in reaper.marked(wanted + '9')}, {another_run.pid})
        del inside_a_value, in_the_command

    def test_naming_a_folder_finds_what_names_it_but_marks_nothing_as_owned(self):
        folder = Path(os.environ['TMPDIR']) / 'named-by-a-reader'
        by_command = self.start({}, f'import time; time.sleep(3184)  # {folder}')
        by_environment = self.start({'PWD': str(folder)})
        deadline = time.monotonic() + 10
        wanted = {by_command.pid, by_environment.pid}
        while {proc.pid for proc in reaper.naming(folder)} != wanted and time.monotonic() < deadline:
            time.sleep(0.1)
        self.assertEqual({proc.pid for proc in reaper.naming(folder)}, wanted)
        self.assertEqual(reaper.marked('anything-the-runner-never-used'), [])

    def test_ending_what_a_run_started_leaves_a_process_that_only_names_its_folder(self):
        run = 'f00dfacecafe0002'
        folder = Path(os.environ['TMPDIR']) / 'named-by-a-reader-2'
        started = self.start({reaper.MARKER: run})
        reader = self.start({}, f'import time; time.sleep(3185)  # {folder}')
        deadline = time.monotonic() + 10
        while not reaper.marked(run) and time.monotonic() < deadline:
            time.sleep(0.1)
        ended = reaper.end(reaper.marked(run), grace=3)
        self.assertEqual([item.proc.pid for item in ended], [started.pid])
        self.assertIsNone(reader.poll(), 'a process that only names the folder was signalled')
        self.assertIsNotNone(started.wait(timeout=10))


if __name__ == '__main__':
    unittest.main(verbosity=2)
