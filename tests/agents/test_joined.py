#!/usr/bin/env python3
"""Version 4 relays in real panes: agents joined where they already run, unpaired and paired again, two relays in one
window, and the relay's pane. Real tmux, the real relay and hooks, stand-in agents, no tokens.

Run:  tests/run.py relay        (a few minutes; or run this file directly)
"""
import atexit
import json
import os
from pathlib import Path
import shlex
import shutil
import subprocess
import sys
import tempfile
import time
import unittest
from unittest import mock
import uuid

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))
import support  # noqa: E402
from relay.legacy_split import relay_loader  # noqa: E402

STAGE = support.home()
PAIR = STAGE / '.local/bin/agent-pair'
# No test reads or writes the real relay state (the PC-wide shutdown choice lives there) or sees the real job claims.
SANDBOX = Path(tempfile.mkdtemp(prefix='agent-pair-joined-state-'))
os.environ['AGENT_PAIR_STATE'] = str(SANDBOX / 'state')
os.environ['AGENT_PAIR_CLAIMS'] = str(SANDBOX / 'claims')
atexit.register(shutil.rmtree, SANDBOX, ignore_errors=True)
FAKE = HERE / 'fake_agent.py'
WORKSPACE_HOOK = str(STAGE / '.local/bin/workspace-control') + ' hook'
CONF = STAGE / '.config/tmux/workspace.conf'


def ask(step):
    """The orchestrator's reply that gives the coder one step."""
    return 'PAIR-REQUEST coder\n' + step


DONE = 'All verified.\nPAIR-DONE'
# A stand-in's script has one line for every prompt it gets, its brief's among them (which it answers READY itself).
# A relay joined without a task then tells the orchestrator once that it is ready: it has nothing to send yet.
JOINED = ['(brief)', 'PAIR-NOTHING']
ONE_STEP = {'orchestrator': [*JOINED, ask('Step 1: create a.txt'), DONE]}


class RealPanes(unittest.TestCase):
    """A private tmux server, a folder and a state of the test's own; nothing reaches the desktop."""

    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix='agent-pair-joined-'))
        self.project = self.tmp / 'project'
        self.project.mkdir()
        self.socket = 'agent-pair-joined-' + uuid.uuid4().hex[:8]
        quiet = self.tmp / 'bin'   # a silent notify-send keeps test runs off the desktop; it logs what it was asked
        quiet.mkdir()
        (quiet / 'notify-send').write_text('#!/bin/sh\nprintf "%s\\n" "$*" >> ' + shlex.quote(str(self.tmp / 'notify.log'))
                                           + '\nexit 0\n')
        for name in ('claude', 'codex'):   # launched stand-ins show up under the real agent names
            (quiet / name).write_text(f'#!/bin/bash\nexec -a {name} {sys.executable} {FAKE} "$@"\n')
        for path in quiet.iterdir():
            path.chmod(0o755)
        self.env = dict(os.environ, WORKSPACE_TMUX_SOCKET=self.socket, AGENT_PAIR_STATE=str(self.tmp / 'state'),
                        AGENT_PAIR_CLAIMS=str(self.tmp / 'claims'), AGENT_PAIR_BIN=str(PAIR),
                        AGENT_PAIR_CLAUDE_BIN=str(quiet / 'claude'), AGENT_PAIR_CODEX_BIN=str(quiet / 'codex'),
                        PATH=str(quiet) + ':' + os.environ['PATH'])
        for name in ('TMUX', 'TMUX_PANE', 'AGENT_PAIR_DIR', 'AGENT_PAIR_ROLE', 'AGENT_PAIR_PROTOCOL'):
            self.env.pop(name, None)

    def tearDown(self):
        subprocess.run(['tmux', '-L', self.socket, 'kill-server'], capture_output=True)
        Path(os.environ.get('TMUX_TMPDIR') or '/tmp', f'tmux-{os.getuid()}', self.socket).unlink(missing_ok=True)
        self.end_own_processes()
        shutil.rmtree(self.tmp, ignore_errors=True)

    def own_processes(self):
        """Processes started for this test: they carry its state folder in their environment."""
        marker = ('AGENT_PAIR_STATE=' + str(self.tmp / 'state')).encode()
        found = []
        for entry in Path('/proc').iterdir():
            if not entry.name.isdigit() or int(entry.name) == os.getpid():
                continue
            try:
                if marker in (entry / 'environ').read_bytes().split(b'\0'):
                    found.append(int(entry.name))
            except OSError:
                continue
        return found

    def end_own_processes(self, grace=5.0):
        """Wait for this test's processes to exit; stop what is still running after the grace period."""
        deadline = time.monotonic() + grace
        while (left := self.own_processes()) and time.monotonic() < deadline:
            time.sleep(0.1)
        for pid in left:
            try:
                os.kill(pid, 15)
            except ProcessLookupError:
                pass
        deadline = time.monotonic() + 2.0
        while self.own_processes() and time.monotonic() < deadline:
            time.sleep(0.1)

    # --- the relay -----------------------------------------------------------------------------------------------------
    def start(self, plan, task='Build the thing.', orchestrator='codex:gpt-6-astra', coder='claude:claude-opus-5-5'):
        result = subprocess.run([PAIR, 'start', '--detached', '--folder', self.project, '--orchestrator', orchestrator,
                                 '--coder', coder, '--task', task],
                                env=dict(self.env, FAKE_PLAN=json.dumps(plan)), capture_output=True, text=True, timeout=30)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.relay = Path(result.stdout.strip())
        return self.relay

    def join(self, *args):
        result = subprocess.run([PAIR, 'join', *args], env=self.env, capture_output=True, text=True, timeout=30)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.relay = Path(result.stdout.strip())
        return self.relay

    def config(self, relay=None):
        return json.loads(((relay or self.relay) / 'config.json').read_text())

    def status(self):
        try:
            return json.loads((self.relay / 'status.json').read_text())
        except (OSError, ValueError):
            return {}

    def relay_log(self):
        path = self.relay / 'relay.log'
        return path.read_text() if path.exists() else ''

    def wait_for(self, check, timeout=40, what='condition'):
        deadline = time.monotonic() + timeout
        while time.monotonic() < deadline:
            try:
                if check(self.status()):
                    return self.status()
            except KeyError:
                pass   # the relay has not written that field yet
            time.sleep(0.3)
        self.fail(f'Timed out waiting for {what}. Status: {self.status()}\nRelay log:\n{self.relay_log()}')

    def wait_until(self, condition, timeout=30, what='the condition'):
        deadline = time.monotonic() + timeout
        while time.monotonic() < deadline:
            if condition():
                return
            time.sleep(0.2)
        self.fail(f'timed out waiting for {what}\n{self.relay_log() if hasattr(self, "relay") else ""}')

    def finished(self, timeout=60):
        return self.wait_for(lambda s: s.get('mode') == 'stopped' and s.get('reason') == 'done', timeout, 'PAIR-DONE')

    def ready(self):
        self.wait_for(lambda s: s['orchestrator_ready'] and s['coder_ready'], what='both READY')

    # --- the window ----------------------------------------------------------------------------------------------------
    def tmux(self, *args):
        # With the test's environment: a pane gets the PATH of the client that asked for it, so a split made without it
        # started agents without the test's own bin folder (its silent notify-send, its stand-in claude and codex).
        return subprocess.run(['tmux', '-L', self.socket, *args], capture_output=True, text=True, check=True,
                              env=self.env).stdout.strip()

    def agent(self, role, plan=None, log=None, wrapped=False):
        """The shell command of a stand-in Claude already running, reporting through the Workspace hook."""
        hooks = {event: [{'hooks': [{'type': 'command', 'command': WORKSPACE_HOOK}]}]
                 for event in ('UserPromptSubmit', 'Stop', 'PreToolUse')}
        set_ = f'FAKE_ROLE={role} ' + (f'FAKE_LOG={shlex.quote(str(log))} ' if log else '') + \
            (f'FAKE_PLAN={shlex.quote(json.dumps(plan))} ' if plan is not None else '')
        run = f'{set_}exec -a claude {sys.executable} {FAKE} --settings {shlex.quote(json.dumps({"hooks": hooks}))}'
        if not wrapped:
            return 'bash -c ' + shlex.quote(run)
        # Like the menu's "Start Claude": a Python wrapper runs the agent, then the pane returns to a shell.
        script = (f'import os, subprocess; subprocess.run(["bash", "-c", {run!r}]); '
                  'os.execvp("bash", ["bash", "--norc", "--noprofile"])')
        return shlex.join([sys.executable, '-c', script])

    def window(self, plan, *commands):
        env = dict(self.env, FAKE_PLAN=json.dumps(plan), FAKE_LOG=str(self.tmp))
        first = subprocess.run(['tmux', '-L', self.socket, '-f', CONF, 'new-session', '-d', '-P', '-F', '#{pane_id}',
                                '-s', 'work', '-x', '220', '-y', '50', '-c', self.project, commands[0]],
                               env=env, capture_output=True, text=True, check=True).stdout.strip()
        panes = [first] + [self.tmux('split-window', '-h', '-P', '-F', '#{pane_id}', '-t', first, '-c', self.project, c)
                           for c in commands[1:]]
        time.sleep(1.5)
        return panes

    def two_agents(self, plan, **coder):
        return self.window(plan, self.agent('orchestrator'), self.agent('coder', **coder))

    def joined(self, plan, **coder):
        orchestrator, coder = self.two_agents(plan, **coder)
        self.join('--orchestrator-pane', orchestrator, '--coder-pane', coder)
        return orchestrator, coder

    def heard(self, role, kind='prompt', log=None):
        path = (log or self.tmp) / f'fake-{role}.jsonl'
        rows = [json.loads(line) for line in path.read_text().splitlines()] if path.exists() else []
        return [row['text'] for row in rows if row['kind'] == kind]

    def say(self, pane, text):
        self.tmux('send-keys', '-t', pane, '-l', text)
        self.tmux('send-keys', '-t', pane, 'Enter')

    def give_task(self, pane, text='Please create a.txt.', log=None):
        """The task, typed by the human once the orchestrator has answered the note that the relay is ready (the latest
        relay's: a second relay on the same pane brings a second note)."""
        self.ready()
        rid = self.relay.name

        def answered():
            path = (log or self.tmp) / 'fake-orchestrator.jsonl'
            rows = [json.loads(line) for line in path.read_text().splitlines()] if path.exists() else []
            brief = max((i for i, row in enumerate(rows) if rid + ':orchestrator' in row['text']), default=None)
            if brief is None:
                return False
            after = rows[brief + 1:]
            note = next((i for i, row in enumerate(after) if 'The relay is ready.' in row['text']), None)
            return note is not None and any(row['kind'] == 'reply' for row in after[note + 1:])
        self.wait_until(answered, what='the orchestrator answering that the relay is ready')
        self.say(pane, text)

    def option(self, pane, name):
        return self.tmux('display-message', '-p', '-t', pane, '#{' + name + '}')


class Joining(RealPanes):
    def test_a_claude_waiting_on_background_helpers_is_briefed_at_once(self):
        """Its helpers' tool calls make the pane read Working, but the conversation waits at its prompt."""
        plan = {'orchestrator': ['Started a helper.', *ONE_STEP['orchestrator']], 'helpers': {'orchestrator': {'1': 9}}}
        orchestrator, coder = self.two_agents(plan)
        self.say(orchestrator, 'Start your helper.')
        self.wait_until(lambda: 'start' in self.heard('orchestrator', 'helpers'), what='the helper starting')
        time.sleep(1)
        self.assertEqual(self.option(orchestrator, '@workspace_status'), 'Working')   # what used to hold the brief
        joined = time.monotonic()
        self.join('--orchestrator-pane', orchestrator, '--coder-pane', coder)
        self.wait_for(lambda s: s['orchestrator_ready'], timeout=15, what='the brief while its helper works')
        self.assertNotIn('end', self.heard('orchestrator', 'helpers'), 'briefed only after the helper finished')
        self.assertLess(time.monotonic() - joined, 12)
        # The helper's own API error at the end is not the orchestrator's turn failing.
        self.wait_until(lambda: 'end' in self.heard('orchestrator', 'helpers'), what='the helper finishing')
        time.sleep(2)
        self.assertNotIn('stopped on an error', self.relay_log())
        self.assertNotEqual(self.option(orchestrator, '@workspace_transcript'), '/tmp/fake-helper-transcript.jsonl')
        self.give_task(orchestrator)
        self.finished()

    def test_an_interrupted_claude_turn_does_not_hold_the_brief_for_good(self):
        """Esc ends a Claude turn without its Stop hook, so the pane would read Working for good."""
        plan = {'orchestrator': ['(interrupted)', *ONE_STEP['orchestrator']], 'hang': {'orchestrator': [1]}}
        orchestrator, coder = self.two_agents(plan)
        self.say(orchestrator, 'Do something long.')
        time.sleep(1.5)
        self.tmux('send-keys', '-t', orchestrator, 'Escape')
        time.sleep(1)
        self.assertEqual(self.option(orchestrator, '@workspace_status'), 'Working')
        self.env['AGENT_PAIR_TURN_FRESH'] = '4'
        self.join('--orchestrator-pane', orchestrator, '--coder-pane', coder)
        self.wait_for(lambda s: s['orchestrator_ready'], timeout=40, what='the brief after an interrupted turn')
        self.give_task(orchestrator)
        self.finished()

    def test_a_busy_agent_finishes_its_own_turn_before_joining(self):
        plan = {'orchestrator': ['Pre-pair answer.', *ONE_STEP['orchestrator']], 'delay': 3}
        orchestrator, coder = self.two_agents(plan)
        self.say(orchestrator, 'Think about this first.')
        time.sleep(1)
        self.join('--orchestrator-pane', orchestrator, '--coder-pane', coder)
        self.give_task(orchestrator)
        self.finished()
        self.assertFalse(any('Pre-pair answer.' in prompt for prompt in self.heard('coder')))
        self.assertIn(' · setup]', self.heard('orchestrator')[1])

    def test_a_joined_agent_quitting_stops_the_relay(self):
        orchestrator, coder = self.joined(ONE_STEP, wrapped=True)
        self.ready()
        self.say(coder, '/quit')
        status = self.wait_for(lambda s: s.get('mode') == 'stopped', timeout=20, what='relay stop')
        self.assertEqual(status['reason'], 'coder exited')

    def test_one_vendor_on_both_sides(self):
        self.start({'orchestrator': ['(brief)', ask('Step 1: create a.txt'), DONE]}, orchestrator='claude:claude-opus-5-5')
        self.finished()
        self.assertTrue(any('Step 1: create a.txt' in p for p in self.heard('coder', log=self.relay)))


class Unpairing(RealPanes):
    def test_unpair_keeps_both_agents_and_their_names(self):
        plan = {'orchestrator': [*JOINED, ask('Create alpha.txt please.'), 'PAIR-WAIT 30m']}
        orchestrator, coder = self.two_agents(plan)
        self.tmux('set-option', '-p', '-t', orchestrator, '@name', 'Agent 1')
        self.tmux('set-option', '-p', '-t', coder, '@name', 'Agent 2')
        self.join('--orchestrator-pane', orchestrator, '--coder-pane', coder)
        self.give_task(orchestrator)
        self.wait_until(lambda: any('Create alpha.txt' in p for p in self.heard('coder')), what='the step at the coder')
        self.assertEqual((self.option(coder, '@role_label'), self.option(coder, '@name')), ('Coder', 'Agent 2'))
        subprocess.run([PAIR, 'end', self.relay], env=self.env, check=True, timeout=60)
        time.sleep(0.5)
        panes = self.tmux('list-panes', '-t', 'work', '-F', '#{pane_id}').split()
        self.assertEqual(sorted(panes), sorted([orchestrator, coder]))
        self.assertEqual([self.option(p, '@name') for p in (orchestrator, coder)], ['Agent 1', 'Agent 2'])
        self.assertEqual([self.option(p, '@pair_dir') for p in (orchestrator, coder)], ['', ''])
        self.assertEqual([self.option(p, '@role_label') for p in (orchestrator, coder)], ['', ''])
        self.assertEqual(self.option(coder, 'pane_current_command'), 'claude')
        # Unpair waits for the relay to tell both agents it is off before its pane goes.
        self.wait_until(lambda: all('relay off]' in self.heard(r)[-1] for r in ('orchestrator', 'coder')),
                        what='the relay-off note')

    def test_the_same_agents_pair_again_after_pair_done(self):
        plan = {'orchestrator': [*JOINED, ask('Step 1: create a.txt'), DONE, 'Understood.', *JOINED,
                                 ask('Step 2: create b.txt'), DONE]}
        orchestrator, coder = self.joined(plan)
        self.give_task(orchestrator)
        self.finished()
        first = self.relay
        self.wait_until(lambda: all('relay off]' in self.heard(r)[-1] for r in ('orchestrator', 'coder')),
                        what='the relay-off note')
        time.sleep(2)   # their one-line answers
        applied = len(list((first / 'events' / 'done').glob('*.json')))
        self.join('--orchestrator-pane', orchestrator, '--coder-pane', coder)
        self.assertNotEqual(self.relay, first)
        self.give_task(orchestrator, 'Next: create b.txt.')
        self.finished()
        self.assertEqual(len(list((first / 'events' / 'done').glob('*.json'))), applied)   # the old relay hears nothing
        self.assertTrue(any('Step 2: create b.txt' in p for p in self.heard('coder')))

    def test_the_relay_runs_under_all_panes_and_can_move_left(self):
        orchestrator, coder = self.two_agents({'delay': 1})
        directory = self.tmux('split-window', '-hbf', '-l', '24%', '-P', '-F', '#{pane_id}', '-t', orchestrator, 'sleep 600')
        self.tmux('set-option', '-p', '-t', directory, '@name', 'Directory')
        self.join('--orchestrator-pane', orchestrator, '--coder-pane', coder)
        relay = self.config()['relay_pane']

        def along_the_bottom():
            self.assertEqual(self.option(relay, 'pane_width'), self.option(relay, 'window_width'))
            self.assertEqual(self.option(relay, 'pane_bottom'), str(int(self.option(relay, 'window_height')) - 1))
            for pane in (directory, orchestrator, coder):
                self.assertLess(int(self.option(pane, 'pane_bottom')), int(self.option(relay, 'pane_top')))

        along_the_bottom()
        subprocess.run([PAIR, 'move-relay', self.relay, 'left'], env=self.env, check=True)
        self.assertEqual(self.option(relay, 'pane_left'), self.option(directory, 'pane_left'))
        self.assertLess(int(self.option(relay, 'pane_top')), int(self.option(directory, 'pane_top')))
        self.assertEqual(json.loads((self.tmp / 'state' / 'last.json').read_text())['relay_position'], 'left')
        subprocess.run([PAIR, 'move-relay', self.relay, 'bottom'], env=self.env, check=True)
        along_the_bottom()


class TwoRelaysInOneWindow(RealPanes):
    """Two unrelated relays side by side in one window (audio work and visual work in one repository, say)."""

    def four_agents(self, plans):
        logs = {name: self.tmp / name for name in ('a', 'b')}
        for folder in logs.values():
            folder.mkdir()
        panes = self.window({}, *(self.agent(role, plans[name], logs[name])
                                  for name in ('a', 'b') for role in ('orchestrator', 'coder')))
        return panes, logs

    def test_two_relays_in_one_window_stay_apart(self):
        plans = {'a': {'orchestrator': [*JOINED, ask('Audio: write audio.txt'), 'Audio checked.\nPAIR-DONE']},
                 'b': {'orchestrator': [*JOINED, ask('Visual: write visual.txt'), 'Visual checked.\nPAIR-DONE']}}
        panes, logs = self.four_agents(plans)
        first = self.join('--orchestrator-pane', panes[0], '--coder-pane', panes[1])
        second = self.join('--orchestrator-pane', panes[2], '--coder-pane', panes[3])
        self.assertNotEqual(first, second)
        configs = [self.config(d) for d in (first, second)]
        self.assertEqual([c['number'] for c in configs], [1, 2])
        relays = [c['relay_pane'] for c in configs]
        self.assertTrue(self.option(relays[0], '@relay_title').startswith('Relay 1 · '))
        self.assertTrue(self.option(relays[1], '@relay_title').startswith('Relay 2 · '))
        self.assertEqual([self.option(p, '@relay_no') for p in panes], ['1', '1', '2', '2'])
        # Right-click: each pane, and each relay's own pane, belongs to its own relay.
        with mock.patch.dict(os.environ, self.env):
            pair = relay_loader.load(PAIR, 'agent_pair_joined')   # it reads the tmux server from the environment
            self.assertEqual([pair.pair_of(p) for p in panes + relays], [first, first, second, second, first, second])
        for directory, orchestrator, task, name in ((first, panes[0], 'Do the audio.', 'a'),
                                                    (second, panes[2], 'Do the visual.', 'b')):
            self.relay = directory
            self.give_task(orchestrator, task, log=logs[name])
        for directory in (first, second):
            self.relay = directory
            self.finished()

        def coder_heard(name):
            return ' '.join(self.heard('coder', log=logs[name]))
        self.assertIn('Audio: write audio.txt', coder_heard('a'))
        self.assertNotIn('Visual', coder_heard('a'))
        self.assertIn('Visual: write visual.txt', coder_heard('b'))
        self.assertNotIn('Audio', coder_heard('b'))

    def test_ending_one_relay_leaves_the_other_running(self):
        plan = {'orchestrator': JOINED}
        panes, _ = self.four_agents({'a': plan, 'b': plan})
        first = self.join('--orchestrator-pane', panes[0], '--coder-pane', panes[1])
        second = self.join('--orchestrator-pane', panes[2], '--coder-pane', panes[3])
        subprocess.run([PAIR, 'end', first], env=self.env, check=True, timeout=60)
        self.wait_until(lambda: json.loads((first / 'status.json').read_text()).get('mode') == 'stopped', what='relay 1')
        self.relay = second
        self.assertNotEqual(self.status().get('mode'), 'stopped')
        self.assertEqual([self.option(p, '@pair_dir') for p in panes], ['', '', str(second), str(second)])
        self.assertEqual([self.option(p, '@relay_no') for p in panes], ['', '', '2', '2'])
        # A free agent can pair again; the new relay takes the free number 1.
        third = self.join('--orchestrator-pane', panes[0], '--coder-pane', panes[1])
        self.assertEqual(self.config(third)['number'], 1)

    def test_two_pairings_at_once_cannot_take_the_same_agent(self):
        panes = self.two_agents({'orchestrator': JOINED})
        # Without a screen the loser's error is printed, not shown in a dialog that would wait for a click.
        quiet = {k: v for k, v in self.env.items() if k not in ('DISPLAY', 'WAYLAND_DISPLAY')}
        runs = [subprocess.Popen([PAIR, 'join', '--orchestrator-pane', panes[0], '--coder-pane', panes[1]], env=quiet,
                                 stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True) for _ in range(2)]
        results = [run.communicate(timeout=60) + (run.returncode,) for run in runs]
        self.assertEqual(sorted(r[2] for r in results), [0, 1], results)
        self.assertIn('already in a', next(r[1] for r in results if r[2]))

    def test_ending_a_launched_relay_keeps_other_panes_in_its_window(self):
        self.start({'orchestrator': ['(brief)', 'PAIR-WAIT 30m']})
        relay = self.config()['relay_pane']
        window = self.tmux('display-message', '-p', '-t', relay, '#{window_id}')
        other = self.tmux('split-window', '-P', '-F', '#{pane_id}', '-t', relay, 'sleep 600')
        subprocess.run([PAIR, 'end', self.relay], env=self.env, check=True, timeout=60)
        time.sleep(1)
        alive = self.tmux('list-panes', '-a', '-F', '#{pane_id} #{window_id}')
        self.assertIn(f'{other} {window}', alive)   # the window and the other pane survive


class CrashesAndPowerOff(RealPanes):
    """Launched stand-ins that are killed, and the countdown after a relay is done. The power-off and the Workspace save
    are stand-ins that only write a mark."""

    def setUp(self):
        super().setUp()
        self.marker = self.tmp / 'powered-off'
        script = self.tmp / 'bin' / 'fake-poweroff'
        script.write_text(f'#!/bin/sh\necho off >> {shlex.quote(str(self.marker))}\n')
        script.chmod(0o755)
        self.env.update(AGENT_PAIR_TIME_SCALE='0.005', AGENT_PAIR_POWEROFF=str(script), AGENT_PAIR_SAVE_COMMAND='true')

    def powered(self):
        return self.marker.read_text().count('off') if self.marker.exists() else 0

    def cli(self, *args):
        return subprocess.run([PAIR, *map(str, args)], env=self.env, check=True, capture_output=True, text=True,
                              timeout=60)

    def test_a_coder_that_crashed_between_steps_is_restarted_for_the_next(self):
        self.start({'orchestrator': ['(brief)', ask('Step 1: create a.txt'), ask('Step 2: create b.txt'), DONE],
                    'crash_after': {'coder': 2}})
        status = self.finished(90)
        self.assertEqual(len(status['restarts']['coder']), 1)
        self.assertEqual(self.heard('coder', 'resumed', log=self.relay), [status['sessions']['coder']])
        self.assertTrue(any('Step 2' in p for p in self.heard('coder', log=self.relay)))

    def test_a_coder_that_crashed_mid_step_is_restarted_and_carries_on(self):
        self.start({'orchestrator': ['(brief)', ask('Step 1: create a.txt'), DONE], 'crash_in': {'coder': 2}})
        status = self.finished(120)
        self.assertEqual(len(status['restarts']['coder']), 1)
        self.assertTrue(any('session ended unexpectedly' in p for p in self.heard('coder', log=self.relay)))

    def test_the_pc_goes_off_once_after_pair_done_when_chosen(self):
        self.cli('shutdown', 'on')
        self.start({'orchestrator': ['(brief)', ask('Step 1: create a.txt'), DONE]})
        self.wait_until(self.powered, timeout=90, what='the power-off')
        self.assertIn('shuts down at', self.relay_log())
        time.sleep(3)
        self.assertEqual(self.powered(), 1)
        self.assertEqual(self.cli('shutdown').stdout.strip(), 'off')   # off again, so the next run does not inherit it

    def test_a_relay_the_human_ends_never_powers_off(self):
        self.cli('shutdown', 'on')
        self.start({'orchestrator': ['(brief)', 'PAIR-WAIT 30m']})
        self.wait_until(lambda: 'PAIR-WAIT' in ' '.join(self.heard('orchestrator', 'reply', log=self.relay)),
                        what='the orchestrator waiting')
        self.cli('stop', self.relay)
        status = self.wait_for(lambda s: s.get('mode') == 'stopped', what='the stop')
        self.assertEqual(status['reason'], 'by you')
        time.sleep(12)   # far longer than a countdown at this speed (900 s × 0.005 = 4.5 s)
        self.assertEqual(self.powered(), 0, self.relay_log())
        self.assertNotIn('shuts down at', self.relay_log())


class Refused(RealPanes):
    def test_join_refuses_panes_that_are_not_there_and_a_relay_of_four_with_three(self):
        four = ['--orchestrator-pane', '%1', '--researcher-pane', '%2', '--auditor-pane', '%3']
        for args, words in ((['--orchestrator-pane', '%1', '--coder-pane', '%2'], 'is not running Claude or Codex'),
                            (four, 'one running pane each')):
            with self.subTest(words):
                result = subprocess.run([PAIR, 'join', *args], env=self.env, capture_output=True, text=True,
                                        stdin=subprocess.DEVNULL, timeout=30)
                self.assertNotEqual(result.returncode, 0)
                self.assertIn(words, result.stderr)


if __name__ == '__main__':
    unittest.main(verbosity=2)
