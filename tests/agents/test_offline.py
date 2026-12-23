#!/usr/bin/env python3
"""Offline tests for agent-pair: real tmux, real relay and hooks, fake agents, no tokens.

Run:  tests/run.py relay        (several minutes; or run this file directly)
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
import tomllib
import unittest
from unittest import mock
import uuid

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import support  # noqa: E402
from relay.legacy_split import relay_loader  # noqa: E402

STAGE = support.home()
PAIR = STAGE / '.local/bin/agent-pair'
# No test reads or writes the real relay state (the PC-wide shutdown choice lives there) or sees the real job claims.
SANDBOX = Path(tempfile.mkdtemp(prefix='agent-pair-offline-state-'))
os.environ['AGENT_PAIR_STATE'] = str(SANDBOX / 'state')
os.environ['AGENT_PAIR_CLAIMS'] = str(SANDBOX / 'claims')
# These are the legacy pair's tests: they choose its rules, whatever this agent-pair's default for new relays is.
os.environ.setdefault('AGENT_PAIR_PROTOCOL', 'legacy')
atexit.register(shutil.rmtree, SANDBOX, ignore_errors=True)
FAKE = HERE / 'fake_agent.py'
WORKSPACE_HOOK = str(STAGE / '.local/bin/workspace-control') + ' hook'
CONF = STAGE / '.config/tmux/workspace.conf'


def load_pair_module():
    """A fresh relay from the staged home: its names, read and replaced where they are defined (relay_loader)."""
    return relay_loader.load(PAIR, 'agent_pair')


class PairTest(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix='agent-pair-offline-'))
        self.project = self.tmp / 'project'
        self.project.mkdir()
        self.socket = 'agent-pair-offline-' + uuid.uuid4().hex[:8]
        quiet = self.tmp / 'bin'  # A silent notify-send keeps test runs off the desktop; it logs what it was asked.
        quiet.mkdir()
        (quiet / 'notify-send').write_text('#!/bin/sh\nprintf "%s\\n" "$*" >> ' + shlex.quote(str(self.tmp / 'notify.log'))
                                           + '\nexit 0\n')
        for name in ('claude', 'codex'):  # Launched fakes show up as the real agent names do.
            (quiet / name).write_text(f'#!/bin/bash\nexec -a {name} {sys.executable} {FAKE} "$@"\n')
        for path in quiet.iterdir():
            path.chmod(0o755)
        # AGENT_PAIR_BIN: the relay, the agents' hooks and restarts run the same file as `start` (a copy under test,
        # or the installed one); without it they ran the installed file whatever PAIR pointed at.
        self.env = dict(os.environ, WORKSPACE_TMUX_SOCKET=self.socket, AGENT_PAIR_STATE=str(self.tmp / 'state'),
                        AGENT_PAIR_CLAIMS=str(self.tmp / 'claims'),
                        AGENT_PAIR_BIN=str(PAIR),
                        AGENT_PAIR_CLAUDE_BIN=str(quiet / 'claude'), AGENT_PAIR_CODEX_BIN=str(quiet / 'codex'),
                        PATH=str(quiet) + ':' + os.environ['PATH'])
        for name in ('TMUX', 'TMUX_PANE'):
            self.env.pop(name, None)

    def tearDown(self):
        subprocess.run(['tmux', '-L', self.socket, 'kill-server'], capture_output=True)
        # tmux leaves the socket file behind; remove it so test runs don't pile them up.
        Path(os.environ.get('TMUX_TMPDIR') or '/tmp', f'tmux-{os.getuid()}', self.socket).unlink(missing_ok=True)
        # The test's own processes (a stand-in agent's last hook, the relay) may still be finishing: let them end before
        # their folder goes, and stop what is left, so nothing of this test runs on into the next one.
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

    def start(self, plan=None, task='Build the thing.', orchestrator='codex:gpt-6-astra', coder='claude:claude-opus-5-5', **env):
        env = dict(self.env, FAKE_PLAN=json.dumps(plan or {}), **env)
        result = subprocess.run([PAIR, 'start', '--detached', '--folder', self.project, '--orchestrator', orchestrator,
                                 '--coder', coder, '--task', task],
                                env=env, capture_output=True, text=True, timeout=30)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.pair = Path(result.stdout.strip())
        return self.pair

    def status(self):
        try:
            return json.loads((self.pair / 'status.json').read_text())
        except (OSError, ValueError):
            return {}

    def wait_for(self, check, timeout=30, what='condition'):
        deadline = time.monotonic() + timeout
        while time.monotonic() < deadline:
            status = self.status()
            try:
                if check(status):
                    return status
            except KeyError:
                pass  # The relay has not written that field yet.
            time.sleep(0.3)
        log = (self.pair / 'relay.log').read_text() if (self.pair / 'relay.log').exists() else ''
        self.fail(f'Timed out waiting for {what}. Status: {self.status()}\nRelay log:\n{log}')

    def prompts(self, role, kind='prompt'):
        path = self.pair / f'fake-{role}.jsonl'
        if not path.exists():
            return []
        return [json.loads(line)['text'] for line in path.read_text().splitlines() if json.loads(line)['kind'] == kind]

    def panes(self):
        return json.loads((self.pair / 'config.json').read_text())['panes']

    def type_into(self, role, text):
        pane = self.panes()[role]
        subprocess.run(['tmux', '-L', self.socket, 'send-keys', '-t', pane, '-l', text], check=True)
        subprocess.run(['tmux', '-L', self.socket, 'send-keys', '-t', pane, 'Enter'], check=True)

    def conversation(self):
        return (self.pair / 'conversation.md').read_text()


class Relay(PairTest):
    def test_full_loop_finishes_on_pair_done(self):
        self.start()
        status = self.wait_for(lambda s: s.get('reason') == 'done', what='PAIR-DONE')
        self.assertEqual(status['relayed'], {'orchestrator': 2, 'coder': 2})
        self.assertEqual(status['round'], 2)
        coder = self.prompts('coder')
        self.assertTrue(coder[0].startswith('[relay → coder · setup]'))
        self.assertTrue(coder[1].startswith('[orchestrator → coder]\n\n'))
        self.assertIn('Step 1: create a.txt', coder[1])
        orchestrator = self.prompts('orchestrator')
        self.assertTrue(orchestrator[0].startswith('[relay → orchestrator · task from the human]'))
        self.assertTrue(orchestrator[2].startswith('[coder → orchestrator]\n\n'))
        self.assertEqual((status['mode'], status['reason']), ('stopped', 'done'))
        self.assertIn('Done: Step 2: create b.txt', orchestrator[2])
        self.assertTrue((self.project / 'coder-step-2.txt').exists())
        conversation = self.conversation()
        self.assertEqual(conversation.count('Orchestrator → Coder · round'), 2)
        self.assertEqual(conversation.count('Coder → Orchestrator · report on round'), 2)
        self.assertEqual(conversation.count('Orchestrator · done'), 1)
        self.assertNotIn('READY', conversation)  # The coder's handshake is never forwarded.

    def test_after_pair_done_nothing_is_forwarded(self):
        self.start()
        self.wait_for(lambda s: s.get('reason') == 'done', what='PAIR-DONE')
        # The relay's own last note comes first (2026-11-26); after it, nothing.
        deadline = time.monotonic() + 30
        while 'that the relay is off.' not in (self.pair / 'relay.log').read_text() and time.monotonic() < deadline:
            time.sleep(0.2)
        self.assertTrue(self.prompts('coder')[-1].startswith('[relay → coder · relay off]'))
        time.sleep(1)
        before = len(self.prompts('coder'))
        self.type_into('orchestrator', 'Good morning. What did you do overnight?')
        time.sleep(3)
        self.assertEqual(len(self.prompts('coder')), before)  # Morning chat stays between you and the agent.
        self.assertEqual(self.status()['mode'], 'stopped')
        tmux = ['tmux', '-L', self.socket, 'display-message', '-p', '-t']
        for pane in self.panes().values():
            self.assertEqual(subprocess.run(tmux + [pane, '#{@pair_dir}'], capture_output=True, text=True).stdout.strip(), '')

    def test_pause_holds_replies_and_resume_delivers_them(self):
        self.start({'orchestrator': ['Create alpha.txt please.', 'Now write the beta notes file.',
                                     'Check the gamma output carefully.'], 'delay': 2.5})
        self.wait_for(lambda s: s['relayed']['orchestrator'] >= 1, what='first instruction')
        subprocess.run([PAIR, 'pause', self.pair], env=self.env, check=True)
        self.wait_for(lambda s: s.get('mode') == 'paused', what='pause')
        held = self.wait_for(lambda s: s.get('held', 0) >= 1, timeout=15, what='a held reply')
        relayed = dict(held['relayed'])
        time.sleep(2)
        self.assertEqual(self.status()['relayed'], relayed)  # Nothing moves while paused.
        subprocess.run([PAIR, 'resume', self.pair], env=self.env, check=True)
        self.wait_for(lambda s: sum(s['relayed'].values()) > sum(relayed.values()), what='delivery after resume')

    def test_long_message_travels_as_a_file(self):
        long_reply = 'Implement this spec.\n' + 'x' * 25000
        self.start({'orchestrator': [long_reply, 'Looks good.\nPAIR-DONE']})
        self.wait_for(lambda s: s.get('reason') == 'done', what='PAIR-DONE')
        self.assertIn('saved to a file', self.prompts('coder')[1])
        saved = list((self.pair / 'messages').glob('*-instruction-round-1.md'))
        self.assertEqual(len(saved), 1)
        self.assertEqual(saved[0].read_text(), long_reply)

    def test_a_lost_enter_is_never_pressed_again(self):
        """decision: the-relay-does-not-type-over-a-draft. Until v4.1.8 the relay pressed Enter a second time after 12
        seconds, which could send whatever was in the box by then. Enter is pressed once: a message whose Enter was
        lost waits in the box, and the relay pauses and says so."""
        self.start({'ignore_first_enter': True})
        status = self.wait_for(lambda s: s.get('mode') == 'paused', timeout=90, what='the pause after a lost Enter')
        self.assertEqual(status['reason'], 'delivery failed')
        # The brief came with the coder's start; the first message pasted to it lost its Enter, which was not pressed again.
        self.assertEqual([p for p in self.prompts('coder') if '· setup]' not in p], [])

    def test_agent_exit_stops_the_relay(self):
        self.start({'exit_after': {'coder': 2}, 'orchestrator': ['Create alpha.txt please.', 'Now write the beta notes.']})
        status = self.wait_for(lambda s: s.get('mode') == 'stopped', what='relay stop on exit')
        self.assertEqual(status['reason'], 'coder exited')

    def test_same_vendor_pairs_work(self):
        for orchestrator, coder in (('codex:gpt-6-astra', 'codex:gpt-6-luna'),
                                    ('claude:claude-fable-5-1', 'claude:claude-opus-5-5')):
            with self.subTest(orchestrator=orchestrator, coder=coder):
                self.start(orchestrator=orchestrator, coder=coder)
                self.wait_for(lambda s: s.get('reason') == 'done', what='PAIR-DONE')


class StayingInSync(PairTest):
    """One message in flight: every report answers the instruction before it, whatever the human does."""

    def test_an_answer_to_you_while_the_coder_works_stays_with_you(self):
        # Until 2026-11-29 it was held and came back with the report; now an answer to the human stays with them.
        self.start({'orchestrator': ['Step 1: create a.txt', 'Status: the coder is busy.', 'All verified.\nPAIR-DONE'],
                    'delay': 3})
        self.wait_for(lambda s: s['relayed']['orchestrator'] >= 1, what='first instruction')
        self.type_into('orchestrator', 'How is it going?')
        status = self.wait_for(lambda s: s.get('reason') == 'done', timeout=60, what='PAIR-DONE')
        self.assertEqual(status['relayed'], {'orchestrator': 1, 'coder': 1})
        self.assertEqual(len(self.prompts('coder')), 2)  # Handshake and the one instruction: no second message in flight.
        report = self.prompts('orchestrator')[-1]
        self.assertTrue(report.startswith('[coder → orchestrator]'))
        self.assertNotIn('Status: the coder is busy.', report)
        self.assertIn('Orchestrator → You (not sent to the coder)', self.conversation())
        self.assertNotIn('held until the report', self.conversation())

    def test_coder_answers_to_you_stay_private(self):
        self.start({'orchestrator': ['Step 1: create a.txt', 'Step 2: write the notes file.', 'All verified.\nPAIR-DONE'],
                    'delay': 1})
        self.wait_for(lambda s: s['relayed']['coder'] >= 1, what='first report')
        self.type_into('coder', 'Quick question from the human')
        status = self.wait_for(lambda s: s.get('reason') == 'done', timeout=60, what='PAIR-DONE')
        self.assertEqual(status['relayed'], {'orchestrator': 2, 'coder': 2})
        self.assertFalse(any('Quick question' in prompt for prompt in self.prompts('orchestrator')))
        self.assertIn('Coder → You (not forwarded)', self.conversation())
        self.assertTrue(self.prompts('orchestrator')[2].startswith('[coder → orchestrator]'))

    def test_an_interrupted_turn_can_be_skipped(self):
        self.start({'no_stop': {'coder': 2}, 'orchestrator': ['Step 1: create a.txt', 'Try another way.', 'All verified.\nPAIR-DONE']})
        self.wait_for(lambda s: s['relayed']['orchestrator'] >= 1 and s.get('open_round') == 1, what='first instruction')
        time.sleep(2)
        self.assertEqual(self.status()['ball'], 'coder')  # No report came back: the pair would wait forever.
        subprocess.run([PAIR, 'skip', self.pair], env=self.env, check=True)
        self.wait_for(lambda s: s['relayed']['orchestrator'] >= 2, what='next instruction after skipping')
        note = next(p for p in self.prompts('orchestrator') if p.startswith('[relay → orchestrator]'))
        self.assertIn('ended without a report', note)

    def test_an_empty_report_still_returns_the_turn(self):
        self.start({'coder': '', 'orchestrator': ['Step 1: create a.txt', 'All verified.\nPAIR-DONE']})
        self.wait_for(lambda s: s.get('reason') == 'done', what='PAIR-DONE after an empty report')
        self.assertIn('without a written report', self.prompts('orchestrator')[1])


class Stalls(PairTest):
    """Overnight nobody presses Esc or says "carry on": the relay does, then hands a second stall to the orchestrator."""

    def test_a_frozen_turn_is_stopped_and_sent_back_to_work(self):
        self.start({'hang': {'coder': [2]}}, AGENT_PAIR_STUCK_SECONDS='4')
        self.wait_for(lambda s: s.get('reason') == 'done', timeout=60, what='PAIR-DONE after a frozen turn')
        note = next(p for p in self.prompts('coder') if p.startswith('[relay → coder]'))
        self.assertIn('nothing changed on your screen for 4 seconds', note)
        self.assertIn('report what is blocking you to the orchestrator', note)
        self.assertIn('stopping that step', (self.pair / 'relay.log').read_text())

    def test_a_turn_that_ended_without_a_report_gets_a_note(self):
        self.start({'no_stop': {'coder': 2}}, AGENT_PAIR_ENDED_SECONDS='3')
        self.wait_for(lambda s: s.get('reason') == 'done', timeout=60, what='PAIR-DONE after a silent turn')
        self.assertTrue(any('ended without a report' in p for p in self.prompts('coder')))
        self.assertEqual(self.status()['relayed']['coder'], 2)  # The reply to the note became the report.

    def test_stalling_twice_on_one_step_goes_to_the_orchestrator(self):
        self.start({'hang': {'coder': [2, 3]}, 'orchestrator': ['Step 1: create a.txt', 'Try a smaller step.',
                                                                  'All verified.\nPAIR-DONE']},
                   AGENT_PAIR_STUCK_SECONDS='4')
        self.wait_for(lambda s: s.get('reason') == 'done', timeout=90, what='PAIR-DONE after two stalls')
        note = next(p for p in self.prompts('orchestrator') if p.startswith('[relay → orchestrator]'))
        self.assertIn('stuck twice on this step', note)
        self.assertIn('Try a smaller step.', self.prompts('coder')[-1])


class RunawayChecks(PairTest):
    """No round limit. A quiet reminder now and then; loops and idle rounds get a note first, a pause only after it."""

    def test_reminder_rides_along_every_n_reports(self):
        steps = ['Audit the parser', 'Benchmark startup time', 'Check licence headers', 'Document the CLI flags',
                 'All verified.\nPAIR-DONE']
        self.start({'orchestrator': steps}, AGENT_PAIR_REMINDER_EVERY='2')
        self.wait_for(lambda s: s.get('reason') == 'done', timeout=60, what='PAIR-DONE')
        reports = self.prompts('orchestrator')[1:]
        self.assertEqual(['PAIR-DONE ends the relay' in r for r in reports], [False, True, False, True])

    def test_a_loop_gets_a_note_then_a_pause(self):
        self.start({'orchestrator': ['Please run the tests again.']})
        status = self.wait_for(lambda s: s.get('reason') == 'loop', timeout=90, what='pause after the loop note')
        self.assertTrue(any('look almost the same' in p for p in self.prompts('orchestrator')))
        self.assertLessEqual(status['relayed']['orchestrator'], 8)

    def test_rounds_without_file_changes_get_a_note_then_a_pause(self):
        topics = ['Audit the parser', 'Benchmark startup time', 'Check licence headers', 'Document the CLI flags',
                  'Explore cache misses', 'Fix flaky timeouts', 'Gather crash reports', 'Harden input checks',
                  'Inspect memory growth', 'Justify the defaults']
        self.start({'orchestrator': topics, 'coder': '{first_line}', 'no_files': True}, AGENT_PAIR_QUIET_ROUNDS='3')
        status = self.wait_for(lambda s: s.get('reason') == 'no progress', timeout=90, what='pause after the quiet note')
        self.assertTrue(any('reports changed no files' in p for p in self.prompts('orchestrator')))
        self.assertEqual(status['relayed']['orchestrator'], 6)


class Joined(PairTest):
    """Helpers for pairing agents that are already running in a window."""

    def tmux(self, *args):
        # With the test's environment: tmux gives a pane it creates the PATH of the client that asked, so a split made
        # without it started agents without the test's own bin folder (its silent notify-send, its fake claude/codex)
        # and their hooks reached the real desktop's notify-send.
        return subprocess.run(['tmux', '-L', self.socket, *args], capture_output=True, text=True, check=True,
                              env=self.env).stdout.strip()

    def running(self, role, wrapped=False):
        """A fake Claude reporting through the workspace hook, as a real running Claude does."""
        hooks = {event: [{'hooks': [{'type': 'command', 'command': WORKSPACE_HOOK}]}] for event in ('UserPromptSubmit', 'Stop')}
        agent = f'FAKE_ROLE={role} exec -a claude {sys.executable} {FAKE} --settings {shlex.quote(json.dumps({"hooks": hooks}))}'
        if not wrapped:
            return 'bash -c ' + shlex.quote(agent)
        # Like the Agents… menu: a Python wrapper runs the agent, then the pane returns to a shell.
        script = (f'import os, subprocess; subprocess.run(["bash", "-c", {agent!r}]); '
                  'os.execvp("bash", ["bash", "--norc", "--noprofile"])')
        return shlex.join([sys.executable, '-c', script])

    def window(self, plan, *commands, **extra):
        env = dict(self.env, FAKE_PLAN=json.dumps(plan), FAKE_LOG=str(self.tmp), **extra)
        first = subprocess.run(['tmux', '-L', self.socket, '-f', CONF, 'new-session', '-d', '-P', '-F', '#{pane_id}',
                                '-s', 'work', '-x', '220', '-y', '50', '-c', self.project, commands[0]],
                               env=env, capture_output=True, text=True, check=True).stdout.strip()
        panes = [first] + [self.tmux('split-window', '-h', '-P', '-F', '#{pane_id}', '-t', first, '-c', self.project, c)
                           for c in commands[1:]]
        time.sleep(1.5)
        return panes

    def join(self, *args):
        result = subprocess.run([PAIR, 'join', *args], env=self.env, capture_output=True, text=True, timeout=30)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.pair = Path(result.stdout.strip())
        return self.pair

    def log(self, role, kind):
        path = self.tmp / f'fake-{role}.jsonl'
        rows = [json.loads(line) for line in path.read_text().splitlines()] if path.exists() else []
        return [row['text'] for row in rows if row['kind'] == kind]

    def say(self, pane, text):
        self.tmux('send-keys', '-t', pane, '-l', text)
        self.tmux('send-keys', '-t', pane, 'Enter')

    def give_task(self, pane, text='Please create a.txt.'):
        """Joined agents wait for you: both say READY, then you give the orchestrator the work."""
        self.wait_for(lambda s: s['orchestrator_ready'] and s['coder_ready'], what='both READY')
        self.assertEqual(self.status()['relayed'], {'orchestrator': 0, 'coder': 0})  # READY is never forwarded.
        self.say(pane, text)

    def wait_until(self, condition, timeout=15, what='the condition'):
        deadline = time.monotonic() + timeout
        while time.monotonic() < deadline:
            if condition():
                return
            time.sleep(0.2)
        self.fail(f'timed out waiting for {what}')

    def option(self, pane, name):
        return self.tmux('display-message', '-p', '-t', pane, '#{' + name + '}')


class Join(Joined):
    """Agents that were already running in a window are paired without restarting them."""

    def test_two_running_agents_pair_and_earlier_chat_stays_private(self):
        plan = {'orchestrator': ['Noted, waiting for the go.', '(brief)', 'Step 1: create a.txt', 'All verified.\nPAIR-DONE']}
        orchestrator, coder = self.window(plan, self.running('orchestrator'), self.running('coder'))
        self.say(orchestrator, 'We will build a.txt soon.')
        deadline = time.monotonic() + 10
        while not self.log('orchestrator', 'reply') and time.monotonic() < deadline:
            time.sleep(0.2)
        self.join('--orchestrator-pane', orchestrator, '--coder-pane', coder)
        self.give_task(orchestrator)
        status = self.wait_for(lambda s: s.get('reason') == 'done', what='PAIR-DONE')
        self.assertEqual(status['relayed'], {'orchestrator': 1, 'coder': 1})
        coder_prompts = self.log('coder', 'prompt')
        self.assertTrue(coder_prompts[0].startswith('[relay → coder · setup · ') and 'READY' in coder_prompts[0])
        self.assertIn('Step 1: create a.txt', coder_prompts[1])
        self.assertFalse(any('Noted, waiting' in prompt for prompt in coder_prompts))
        brief = self.log('orchestrator', 'prompt')[1]
        self.assertTrue(brief.startswith('[relay → orchestrator · setup · '))
        self.assertTrue(brief.endswith('Reply READY. The task comes next.'))
        deadline = time.monotonic() + 5
        # Both panes: the relay releases them one after the other (checking only the first raced).
        while any(self.option(p, '@pair_dir') for p in (orchestrator, coder)) and time.monotonic() < deadline:
            time.sleep(0.2)
        self.assertEqual([self.option(p, '@pair_dir') for p in (orchestrator, coder)], ['', ''])  # Released when done.
        relay = json.loads((self.pair / 'config.json').read_text())['relay_pane']
        self.assertEqual(self.option(relay, 'pane_width'), self.option(relay, 'window_width'))  # Bottom strip by default.
        self.assertEqual(self.option(relay, '@workspace_status'), 'Finished')
        # The relay's last word to each agent: it is off, so neither keeps reaching for it (2026-11-26).
        self.wait_until(lambda: all(self.log(r, 'prompt')[-1].startswith('[relay → ' + r + ' · relay off]')
                                    for r in ('orchestrator', 'coder')), timeout=30, what='the relay-off note')
        self.assertIn('you ended it with PAIR-DONE', self.log('orchestrator', 'prompt')[-1])
        self.assertIn('the orchestrator ended it with PAIR-DONE', self.log('coder', 'prompt')[-1])
        self.assertEqual(status['relayed'], {'orchestrator': 1, 'coder': 1})  # Not counted as relayed.
        self.assertIn('Relay → Coder · relay off', (self.pair / 'conversation.md').read_text())

    def test_a_busy_agent_finishes_its_own_turn_before_joining(self):
        plan = {'orchestrator': ['Pre-pair answer.', '(brief)', 'Step 1: create a.txt', 'All verified.\nPAIR-DONE'], 'delay': 3}
        orchestrator, coder = self.window(plan, self.running('orchestrator'), self.running('coder'))
        self.say(orchestrator, 'Think about this first.')
        time.sleep(1)
        self.join('--orchestrator-pane', orchestrator, '--coder-pane', coder)
        self.give_task(orchestrator)
        self.wait_for(lambda s: s.get('reason') == 'done', timeout=60, what='PAIR-DONE')
        self.assertFalse(any('Pre-pair answer.' in prompt for prompt in self.log('coder', 'prompt')))
        self.assertTrue(self.log('orchestrator', 'prompt')[1].startswith('[relay → orchestrator · setup · '))
        self.assertIn('from before the pair', (self.pair / 'relay.log').read_text())

    def test_a_claude_waiting_on_background_helpers_is_briefed_at_once(self):
        """Its helpers' tool calls make the pane read Working, but the conversation waits at its prompt."""
        plan = {'orchestrator': ['Started a helper.', '(brief)', 'Step 1: create a.txt', 'All verified.\nPAIR-DONE'],
                'helpers': {'orchestrator': {'1': 9}}}
        orchestrator, coder = self.window(plan, self.running('orchestrator'), self.running('coder'))
        self.say(orchestrator, 'Start your helper.')
        self.wait_until(lambda: 'start' in self.log('orchestrator', 'helpers'), what='the helper starting')
        time.sleep(1)
        self.assertEqual(self.option(orchestrator, '@workspace_status'), 'Working')  # What used to hold the brief.
        self.assertEqual(self.option(orchestrator, '@workspace_turn'), 'idle')
        joined = time.monotonic()
        self.join('--orchestrator-pane', orchestrator, '--coder-pane', coder)
        self.wait_for(lambda s: s['orchestrator_ready'], timeout=10, what='the orchestrator briefed while its helper works')
        self.assertNotIn('end', self.log('orchestrator', 'helpers'), 'briefed only after the helper finished')
        self.assertLess(time.monotonic() - joined, 8)
        # The helper's own API error at the end is not the orchestrator's turn failing.
        self.wait_until(lambda: 'end' in self.log('orchestrator', 'helpers'), timeout=20, what='the helper finishing')
        time.sleep(2)
        self.assertEqual(self.status()['failures'], {})
        self.assertNotIn('stopped on an error', (self.pair / 'relay.log').read_text())
        self.assertNotEqual(self.option(orchestrator, '@workspace_transcript'), '/tmp/fake-helper-transcript.jsonl')
        self.give_task(orchestrator)
        self.wait_for(lambda s: s.get('reason') == 'done', timeout=60, what='PAIR-DONE')

    def test_an_interrupted_claude_turn_does_not_hold_the_brief_for_good(self):
        """Esc ends a Claude turn without its Stop hook, so the pane would read Working for good."""
        plan = {'orchestrator': ['(interrupted)', '(brief)', 'Step 1: create a.txt', 'All verified.\nPAIR-DONE'],
                'hang': {'orchestrator': [1]}}
        orchestrator, coder = self.window(plan, self.running('orchestrator'), self.running('coder'))
        self.say(orchestrator, 'Do something long.')
        time.sleep(1.5)
        self.tmux('send-keys', '-t', orchestrator, 'Escape')
        time.sleep(1)
        self.assertEqual(self.option(orchestrator, '@workspace_status'), 'Working')
        self.assertEqual(self.option(orchestrator, '@workspace_turn'), 'working')
        self.env['AGENT_PAIR_TURN_FRESH'] = '4'
        self.join('--orchestrator-pane', orchestrator, '--coder-pane', coder)
        # 30 seconds: the brief also waits for the box to be seen empty and still (decision: the-relay-does-not-type-over-a-draft).
        self.wait_for(lambda s: s['orchestrator_ready'], timeout=30, what='the orchestrator briefed after an interrupted turn')
        self.give_task(orchestrator)
        self.wait_for(lambda s: s.get('reason') == 'done', timeout=60, what='PAIR-DONE')

    def test_one_running_agent_gets_a_new_coder_in_the_idle_shell(self):
        plan = {'orchestrator': ['(brief)', 'Step 1: create a.txt', 'All verified.\nPAIR-DONE']}
        orchestrator, shell = self.window(plan, self.running('orchestrator'), 'bash --norc --noprofile')
        self.join('--orchestrator-pane', orchestrator, '--coder', 'claude:claude-opus-5-5')
        self.give_task(orchestrator)
        self.wait_for(lambda s: s.get('reason') == 'done', what='PAIR-DONE')
        self.assertEqual(json.loads((self.pair / 'config.json').read_text())['panes']['coder'], shell)
        coder = self.log('coder', 'prompt')
        self.assertTrue(coder[0].startswith('[relay → coder · setup]'))
        self.assertIn('Step 1: create a.txt', coder[1])

    def test_relay_never_types_into_a_shell(self):
        # The coder vanishes without its session ending, as in a crash; with restarts off the relay stops.
        self.env['AGENT_PAIR_RESTARTS'] = '0'
        plan = {'orchestrator': ['(brief)', 'Create alpha.txt please.', 'Now write the beta notes.'], 'exit_after': {'coder': 2}}
        orchestrator, coder = self.window(plan, self.running('orchestrator'), self.running('coder', wrapped=True))
        self.assertEqual(self.option(coder, 'pane_current_command'), 'python3')  # Pairing looks underneath the wrapper.
        self.join('--orchestrator-pane', orchestrator, '--coder-pane', coder)
        self.give_task(orchestrator)
        status = self.wait_for(lambda s: s.get('mode') == 'stopped', timeout=40, what='relay stop')
        self.assertIn(status['reason'], ('coder is not running', 'coder crashed'))
        self.assertNotIn('→ coder]', self.tmux('capture-pane', '-p', '-t', coder))
        time.sleep(1)
        self.assertEqual(self.option(orchestrator, '@pair_role'), '')  # Released on stop.

    def test_unpair_keeps_both_agents_and_their_names(self):
        plan = {'orchestrator': ['(brief)', 'Create alpha.txt please.', 'Now write the beta notes.']}
        orchestrator, coder = self.window(plan, self.running('orchestrator'), self.running('coder'))
        self.tmux('set-option', '-p', '-t', orchestrator, '@name', 'Agent 1')
        self.tmux('set-option', '-p', '-t', coder, '@name', 'Agent 2')
        self.join('--orchestrator-pane', orchestrator, '--coder-pane', coder)
        self.give_task(orchestrator)
        self.wait_for(lambda s: s['relayed']['orchestrator'] >= 1, what='first instruction')
        self.assertEqual((self.option(coder, '@role_label'), self.option(coder, '@name')), ('Coder', 'Agent 2'))
        subprocess.run([PAIR, 'end', self.pair], env=self.env, check=True)
        time.sleep(0.5)
        panes = self.tmux('list-panes', '-t', 'work', '-F', '#{pane_id}').split()
        self.assertEqual(sorted(panes), sorted([orchestrator, coder]))
        self.assertEqual([self.option(p, '@name') for p in (orchestrator, coder)], ['Agent 1', 'Agent 2'])
        self.assertEqual([self.option(p, '@pair_dir') for p in (orchestrator, coder)], ['', ''])
        self.assertEqual([self.option(p, '@role_label') for p in (orchestrator, coder)], ['', ''])
        self.assertEqual(self.option(coder, 'pane_current_command'), 'claude')
        # Unpair waits for the relay to tell both agents it is off before its pane goes (2026-11-26).
        self.wait_until(lambda: all(self.log(r, 'prompt')[-1].startswith('[relay → ' + r + ' · relay off]')
                                    for r in ('orchestrator', 'coder')), timeout=30, what='the relay-off note')
        self.assertIn('the human stopped it', self.log('coder', 'prompt')[-1])

    def test_the_same_agents_pair_again_after_pair_done(self):
        plan = {'orchestrator': ['Step 1: create a.txt', 'All verified.\nPAIR-DONE', 'Understood.', '(brief)',
                                 'Step 2: create b.txt', 'All verified again.\nPAIR-DONE']}
        self.start(plan)
        self.wait_for(lambda s: s.get('reason') == 'done', what='first PAIR-DONE')
        first, panes = self.pair, self.panes()
        # Both are told the relay is off, and answer that, before the human pairs them again.
        self.wait_until(lambda: 'Told the orchestrator and the coder that the relay is off.' in (first / 'relay.log').read_text(),
                        timeout=30, what='the relay-off note')
        time.sleep(2)  # Their one-line answers.
        first_events = len(list((first / 'events' / 'done').glob('*.json')))
        self.join('--orchestrator-pane', panes['orchestrator'], '--coder-pane', panes['coder'])
        self.assertNotEqual(self.pair, first)
        self.wait_for(lambda s: s['orchestrator_ready'] and s['coder_ready'], what='both READY again')
        self.say(panes['orchestrator'], 'Next: create b.txt.')
        status = self.wait_for(lambda s: s.get('reason') == 'done', what='second PAIR-DONE')
        self.assertEqual(status['relayed'], {'orchestrator': 1, 'coder': 1})
        self.assertEqual(len(list((first / 'events' / 'done').glob('*.json'))), first_events)  # The old pair hears nothing.
        self.assertTrue(json.loads((self.pair / 'config.json').read_text())['roles']['coder']['hooked'])

    def test_relay_runs_under_all_panes_and_can_move_left(self):
        orchestrator, coder = self.window({'delay': 1}, self.running('orchestrator'), self.running('coder'))
        directory = self.tmux('split-window', '-hbf', '-l', '24%', '-P', '-F', '#{pane_id}', '-t', orchestrator, 'sleep 600')
        self.tmux('set-option', '-p', '-t', directory, '@name', 'Directory')
        self.join('--orchestrator-pane', orchestrator, '--coder-pane', coder)
        relay = json.loads((self.pair / 'config.json').read_text())['relay_pane']

        def along_the_bottom():
            self.assertEqual(self.option(relay, 'pane_width'), self.option(relay, 'window_width'))
            self.assertEqual(self.option(relay, 'pane_bottom'), str(int(self.option(relay, 'window_height')) - 1))
            for pane in (directory, orchestrator, coder):
                self.assertLess(int(self.option(pane, 'pane_bottom')), int(self.option(relay, 'pane_top')))

        along_the_bottom()
        subprocess.run([PAIR, 'move-relay', self.pair, 'left'], env=self.env, check=True)
        self.assertEqual(self.option(relay, 'pane_left'), self.option(directory, 'pane_left'))
        self.assertLess(int(self.option(relay, 'pane_top')), int(self.option(directory, 'pane_top')))
        self.assertEqual(json.loads((self.tmp / 'state' / 'last.json').read_text())['relay_position'], 'left')
        subprocess.run([PAIR, 'move-relay', self.pair, 'bottom'], env=self.env, check=True)
        along_the_bottom()


class TwoPairsInOneWindow(Joined):
    """Two unrelated pairs side by side in one window (e.g. audio work and visual work in one repo).
    Before, right-clicking any pane opened the window's first pair, so a second pair was impossible."""

    def agent(self, role, log, plan):
        hooks = {event: [{'hooks': [{'type': 'command', 'command': WORKSPACE_HOOK}]}] for event in ('UserPromptSubmit', 'Stop')}
        command = (f'FAKE_ROLE={role} FAKE_LOG={shlex.quote(str(log))} FAKE_PLAN={shlex.quote(json.dumps(plan))} '
                   f'exec -a claude {sys.executable} {FAKE} --settings {shlex.quote(json.dumps({"hooks": hooks}))}')
        return 'bash -c ' + shlex.quote(command)

    def test_two_pairs_in_one_window_stay_apart(self):
        logs = {name: self.tmp / name for name in ('a', 'b')}
        for folder in logs.values():
            folder.mkdir()
        plans = {'a': {'orchestrator': ['(brief)', 'Audio: write audio.txt', 'Audio checked.\nPAIR-DONE']},
                 'b': {'orchestrator': ['(brief)', 'Visual: write visual.txt', 'Visual checked.\nPAIR-DONE']}}
        panes = self.window({}, self.agent('orchestrator', logs['a'], plans['a']), self.agent('coder', logs['a'], plans['a']),
                            self.agent('orchestrator', logs['b'], plans['b']), self.agent('coder', logs['b'], plans['b']))
        first = self.join('--orchestrator-pane', panes[0], '--coder-pane', panes[1])
        second = self.join('--orchestrator-pane', panes[2], '--coder-pane', panes[3])
        self.assertNotEqual(first, second)
        configs = [json.loads((d / 'config.json').read_text()) for d in (first, second)]
        self.assertEqual([c['number'] for c in configs], [1, 2])
        relays = [c['relay_pane'] for c in configs]
        self.assertTrue(self.option(relays[0], '@relay_title').startswith('Relay 1 · '))
        self.assertTrue(self.option(relays[1], '@relay_title').startswith('Relay 2 · '))
        self.assertEqual([self.option(p, '@relay_no') for p in panes], ['1', '1', '2', '2'])
        # Right-click: each pane, and each relay strip, belongs to its own pair.
        with mock.patch.dict(os.environ, self.env):
            pair = load_pair_module()  # It reads the tmux server from the environment when loaded.
            self.assertEqual([pair.pair_of(p) for p in panes + relays], [first, first, second, second, first, second])
        # Both work at the same time; nothing crosses.
        for directory, orchestrator, task in ((first, panes[0], 'Do the audio.'), (second, panes[2], 'Do the visual.')):
            self.pair = directory
            self.wait_for(lambda s: s['orchestrator_ready'] and s['coder_ready'], what='both READY')
            self.say(orchestrator, task)
        for directory in (first, second):
            self.pair = directory
            self.wait_for(lambda s: s.get('reason') == 'done', timeout=60, what='PAIR-DONE')

        def coder_prompts(name):
            path = logs[name] / 'fake-coder.jsonl'
            return ' '.join(json.loads(line)['text'] for line in path.read_text().splitlines()
                            if json.loads(line)['kind'] == 'prompt')
        self.assertIn('Audio: write audio.txt', coder_prompts('a'))
        self.assertNotIn('Visual', coder_prompts('a'))
        self.assertIn('Visual: write visual.txt', coder_prompts('b'))
        self.assertNotIn('Audio', coder_prompts('b'))

    def test_ending_one_pair_leaves_the_other_running(self):
        logs = {name: self.tmp / name for name in ('a', 'b')}
        for folder in logs.values():
            folder.mkdir()
        plan = {'orchestrator': ['Step 1.']}
        panes = self.window({}, *(self.agent(role, logs[n], plan) for n in ('a', 'b') for role in ('orchestrator', 'coder')))
        first = self.join('--orchestrator-pane', panes[0], '--coder-pane', panes[1])
        second = self.join('--orchestrator-pane', panes[2], '--coder-pane', panes[3])
        subprocess.run([PAIR, 'end', first], env=self.env, check=True, timeout=60)
        self.wait_until(lambda: json.loads((first / 'status.json').read_text()).get('mode') == 'stopped', what='pair 1 stopped')
        self.pair = second
        self.assertNotEqual(self.status().get('mode'), 'stopped')
        self.assertEqual([self.option(p, '@pair_dir') for p in panes], ['', '', str(second), str(second)])
        self.assertEqual([self.option(p, '@relay_no') for p in panes], ['', '', '2', '2'])
        # A free agent can pair again; the new pair takes the free number 1.
        third = self.join('--orchestrator-pane', panes[0], '--coder-pane', panes[1])
        self.assertEqual(json.loads((third / 'config.json').read_text())['number'], 1)

    def test_two_pairings_at_once_cannot_take_the_same_agent(self):
        plan = {'orchestrator': ['Step 1.']}
        panes = self.window({}, *(self.agent(role, self.tmp, plan) for role in ('orchestrator', 'coder')))
        # Without a screen the loser's error is printed, not shown in a dialog that would wait for a click.
        quiet = {k: v for k, v in self.env.items() if k not in ('DISPLAY', 'WAYLAND_DISPLAY')}
        runs = [subprocess.Popen([PAIR, 'join', '--orchestrator-pane', panes[0], '--coder-pane', panes[1]], env=quiet,
                                 stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True) for _ in range(2)]
        results = [run.communicate(timeout=60) + (run.returncode,) for run in runs]
        self.assertEqual(sorted(r[2] for r in results), [0, 1], results)
        self.assertIn('already in a pair', next(r[1] for r in results if r[2]))

    def test_ending_a_launched_pair_keeps_other_panes_in_its_window(self):
        self.start({'orchestrator': ['Step 1.']})
        relay = json.loads((self.pair / 'config.json').read_text())['relay_pane']
        window = self.tmux('display-message', '-p', '-t', relay, '#{window_id}')
        other = self.tmux('split-window', '-P', '-F', '#{pane_id}', '-t', relay, 'sleep 600')
        subprocess.run([PAIR, 'end', self.pair], env=self.env, check=True, timeout=60)
        time.sleep(1)
        alive = self.tmux('list-panes', '-a', '-F', '#{pane_id} #{window_id}')
        self.assertIn(f'{other} {window}', alive)  # The window and the other pane survive.


class CodexJoin(unittest.TestCase):
    """A joined Codex has no pair hooks, so its turns are read from Codex's shared server."""

    class Api:
        def __init__(self, turns):
            self.turns = turns

        def request(self, method, params):
            if method == 'thread/list':
                return {'data': [{'id': 'other', 'updatedAt': time.time()}, {'id': 'mine', 'updatedAt': time.time()}]}
            return {'data': sorted(self.turns.get(params['threadId'], []), key=lambda t: -t['startedAt'])[:params['limit']]}

        def close(self):
            pass

    def test_turns_become_events_and_older_turns_are_skipped(self):
        pair = load_pair_module()
        directory = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, directory, ignore_errors=True)

        def user(text):
            return {'type': 'userMessage', 'content': [{'type': 'text', 'text': text}]}

        def answer(text, phase='final_answer'):
            return {'type': 'agentMessage', 'text': text, 'phase': phase}

        turns = {'other': [{'id': 'x', 'startedAt': 1, 'status': 'completed', 'items': [user('unrelated')]}],
                 'mine': [{'id': f'old{n}', 'startedAt': n / 10, 'status': 'completed',
                           'items': [user(f'earlier chat {n}'), answer(f'old answer {n}')]} for n in range(1, 8)]
                         + [{'id': 'setup', 'startedAt': 2, 'status': 'inProgress', 'items': [user('[relay → coder · setup · T:coder] hi')]}]}
        relay = type('Relay', (), {'dir': directory, 'setup_sent': {'coder': True}, 'say': lambda *a, **k: None,
                                   'config': {'roles': {'coder': {'token': 'T:coder'}}}, 'status': {}})()
        watch = pair.CodexWatch(relay, 'coder')
        api = self.Api(turns)
        pair.codex_server = lambda: api
        watch.poll()

        def events():
            return [json.loads(p.read_text()) for p in sorted((directory / 'events').glob('*.json'))]

        self.assertEqual([e['hook_event_name'] for e in events()], ['UserPromptSubmit'])
        self.assertIn('T:coder', events()[0]['prompt'])
        turns['mine'][-1].update(status='completed', items=[user('[relay → coder · setup · T:coder] hi'),
                                                            answer('thinking', 'commentary'), answer('READY')])
        for _ in range(3):  # Later polls read further back than the first one did.
            watch.next = 0
            watch.poll()
        self.assertEqual(len(events()), 2)
        turns['mine'].append({'id': 'next', 'startedAt': 3, 'status': 'interrupted', 'items': [user('[orchestrator → coder] go')]})
        watch.next = 0
        watch.poll()
        names = [(e['hook_event_name'], e.get('last_assistant_message')) for e in events()]
        # Esc is an Interrupt, never an empty reply that would count as a report.
        self.assertEqual(names, [('UserPromptSubmit', None), ('Stop', 'READY'), ('UserPromptSubmit', None), ('Interrupt', None)])
        heartbeat = directory / 'heartbeat-coder'
        heartbeat.unlink(missing_ok=True)
        working = {'id': 'busy', 'startedAt': 4, 'status': 'inProgress', 'items': [user('[orchestrator → coder] next')]}
        turns['mine'].append(working)
        watch.next = 0
        watch.poll()
        self.assertTrue(heartbeat.exists())  # A turn that moves is a sign of life.
        heartbeat.unlink()
        watch.next = 0
        watch.poll()
        self.assertFalse(heartbeat.exists())  # Nothing new: no heartbeat.
        working['items'] = working['items'] + [{'type': 'contextCompaction', 'id': 'c1'}, answer('more', 'commentary')]
        watch.next = 0
        watch.poll()
        self.assertTrue(heartbeat.exists())
        working.update(status='failed', error={'message': "You've hit your usage limit.", 'codexErrorInfo': 'usageLimitExceeded',
                                               'additionalDetails': None})
        watch.next = 0
        watch.poll()
        watch.next = 0
        watch.poll()  # Each change is reported once.
        tail = [(e['hook_event_name'], e.get('source') or e.get('error')) for e in events()[4:]]
        self.assertEqual(tail, [('UserPromptSubmit', None), ('SessionStart', 'compact'), ('StopFailure', 'usageLimitExceeded')])
        self.assertEqual(events()[-1]['error_details'], "You've hit your usage limit.")
        self.assertEqual(watch.thread, 'mine')
        # Remembered, so a restarted relay keeps reading the same conversation from the same point.
        again = pair.CodexWatch(relay, 'coder')
        self.assertEqual((again.thread, again.start), ('mine', 2))

    def test_the_humans_message_is_read_before_its_turn_is_reported(self):
        # 2026-11-29 scans: the shared server lists a turn before its message, so three of the human's messages to a
        # joined Codex (one an overnight script of 8,768 characters) reached the relay empty; and what the human added to a
        # running turn was recorded nowhere.
        pair = load_pair_module()
        directory = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, directory, ignore_errors=True)

        def user(text):
            return {'type': 'userMessage', 'content': [{'type': 'text', 'text': text}]}

        turns = {'mine': [{'id': 'setup', 'startedAt': 2, 'status': 'completed',
                           'items': [user('[relay → orchestrator · setup · T:orch] hi'),
                                     {'type': 'agentMessage', 'text': 'READY', 'phase': 'final_answer'}]}]}
        said = []
        relay = type('Relay', (), {'dir': directory, 'setup_sent': {'orchestrator': True},
                                   'say': lambda self, text, *a, **k: said.append(text),
                                   'config': {'roles': {'orchestrator': {'token': 'T:orch'}}}, 'status': {}})()
        watch = pair.CodexWatch(relay, 'orchestrator')
        api = self.Api(turns)
        pair.codex_server = lambda: api

        def poll():
            watch.next = 0
            watch.poll()

        def prompts():
            return [json.loads(p.read_text()).get('prompt') for p in sorted((directory / 'events').glob('*.json'))
                    if json.loads(p.read_text())['hook_event_name'] == 'UserPromptSubmit']

        poll()
        typed = {'id': 'h', 'startedAt': 3, 'status': 'inProgress', 'items': []}
        turns['mine'].append(typed)
        poll()
        self.assertEqual(len(prompts()), 1)  # Only the setup's: the new turn has no message yet.
        typed['items'] = [user('Overnight: train all three models.')]
        poll()
        self.assertEqual(prompts()[-1], 'Overnight: train all three models.')
        typed['items'] = typed['items'] + [user("Also: don't copy to the second drive.")]
        poll()
        self.assertIn("don't copy to the second drive", (directory / 'conversation.md').read_text())
        self.assertIn("You added a message to the orchestrator's running turn.", said)
        # A turn whose message never comes is reported after 15 seconds anyway.
        turns['mine'].append({'id': 'bare', 'startedAt': 4, 'status': 'inProgress', 'items': []})
        poll()
        count = len(prompts())
        with mock.patch.object(pair.time, 'monotonic', return_value=time.monotonic() + 16):
            poll()
        self.assertEqual(len(prompts()), count + 1)


class CodexOnItsOwn(unittest.TestCase):
    """A reopened workspace starts Codex with -c options, so it runs on its own and writes its session file
    itself. Codex's shared server showed its running turn as interrupted, and the relay took
    READY for an Esc. After a restart no shared server was running at all, so the relay could read
    nothing. The relay now reads such a Codex's own file and needs no server."""

    THREAD = '00000000-0000-7000-8000-000000000001'

    def test_replies_are_read_from_its_own_file_without_the_shared_server(self):
        pair = load_pair_module()
        directory = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, directory, ignore_errors=True)
        session = directory / f'rollout-2026-11-19T23-45-56-{self.THREAD}.jsonl'
        helper = directory / 'rollout-2026-11-21T10-40-00-00000000-0000-7000-8000-000000000002.jsonl'
        session.write_text(json.dumps({'type': 'session_meta', 'payload': {'id': self.THREAD}}) + '\n')
        helper.write_text('')
        screen = {'text': 'working'}

        def tmux(*args, **kwargs):
            out = '4242' if args[0] == 'display-message' else screen['text']
            return subprocess.CompletedProcess(args, 0, out, '')

        def mark(kind, turn, file=session, **fields):
            with file.open('a') as handle:
                handle.write(json.dumps({'type': 'event_msg', 'payload': {'type': kind, 'turn_id': turn, **fields}}) + '\n')

        def said_to_it(turn, text, started):
            mark('task_started', turn, started_at=started)
            mark('item_completed', turn, item={'type': 'UserMessage', 'content': [{'type': 'text', 'text': text}]})

        held = {'pid': '4242'}
        pair.WORKSPACE = type('Workspace', (), {'open_session_files': staticmethod(
            lambda pid: {session, helper} if pid == held['pid'] else set())})
        self.addCleanup(setattr, pair, 'WORKSPACE', None)
        mock.patch.object(pair, 'tmux', tmux).start()
        self.addCleanup(mock.patch.stopall)

        def refuse():
            raise ConnectionRefusedError(111, 'Connection refused')
        pair.codex_server = refuse  # No shared server at all, as after a restart.
        said = []
        relay = type('Relay', (), {'dir': directory, 'setup_sent': {'coder': True},
                                   'say': lambda self, text, *a, **k: said.append(text), 'panes': {'coder': '%0'},
                                   'config': {'roles': {'coder': {'token': 'T:coder'}}}, 'status': {}})()
        watch = pair.CodexWatch(relay, 'coder')

        def poll():
            watch.next = 0
            watch.poll()

        def events():
            return [(e['hook_event_name'], e.get('last_assistant_message') or e.get('error') or e.get('source'))
                    for e in (json.loads(p.read_text()) for p in sorted((directory / 'events').glob('*.json')))]
        said_to_it('own', 'the human, before the pair', 1)  # Its own conversation: never relayed.
        mark('task_complete', 'own', last_agent_message='done')
        mark('task_started', 'setup', started_at=2)  # Its message is not written yet.
        poll()
        self.assertEqual((events(), watch.thread), ([], None))
        mark('item_completed', 'setup', item={'type': 'UserMessage', 'content': [{'type': 'text', 'text': '[relay → coder · setup · T:coder] hi'}]})
        poll()
        self.assertEqual(events(), [('UserPromptSubmit', None)])
        self.assertEqual((watch.thread, watch.start), (self.THREAD, 2))
        self.assertEqual(relay.status['threads']['coder'], {'id': self.THREAD, 'start': 2})
        (directory / 'heartbeat-coder').unlink(missing_ok=True)
        mark('item_completed', 'setup', item={'type': 'AgentMessage', 'id': 'a1'})
        mark('task_started', 'sub', file=helper, started_at=3)  # An agent it started writes its own file.
        poll()
        self.assertTrue((directory / 'heartbeat-coder').exists())  # A new step is a sign of life.
        line = json.dumps({'type': 'event_msg', 'payload': {'type': 'task_complete', 'turn_id': 'setup', 'last_agent_message': 'READY'}})
        with session.open('a') as handle:
            handle.write(line[:40])  # Codex is still writing the line.
        poll()
        self.assertEqual(len(events()), 1)
        with session.open('a') as handle:
            handle.write(line[40:] + '\n')
        poll()
        poll()
        self.assertEqual(events(), [('UserPromptSubmit', None), ('Stop', 'READY')])
        # An Esc.
        said_to_it('esc', '[orchestrator → coder] go', 4)
        mark('turn_aborted', 'esc', reason='interrupted')
        poll()
        self.assertEqual(events()[2:], [('UserPromptSubmit', None), ('Interrupt', None)])
        # Compacted mid-turn, then ended with no reply and an error on screen: a failed turn.
        said_to_it('failed', '[orchestrator → coder] more', 5)
        mark('item_completed', 'failed', item={'type': 'ContextCompaction', 'id': 'c1'})
        poll()
        self.assertEqual(watch.active, 'failed')
        mark('task_complete', 'failed', last_agent_message=None)
        screen['text'] = 'something\n■ stream disconnected before completion: 503 Service Unavailable\n'
        poll()
        self.assertEqual(events()[4:], [('UserPromptSubmit', None), ('SessionStart', 'compact'), ('StopFailure', 'unknown')])
        self.assertIsNone(watch.active)
        self.assertEqual(said, [])  # Never a word about the shared server.
        # Codex quit: no file is open, so it is the shared server's turn, which cannot be reached.
        held['pid'] = None
        poll()
        watch.failing -= 31
        poll()
        self.assertEqual(len(said), 1)
        self.assertIn("Cannot reach Codex's shared server", said[0])
        print("PASS: a Codex on its own is relayed from its own file with no shared server: READY, an Esc, a "
              "compaction and a failure; its own earlier turns, a half-written line and a helper agent's file are left alone",
              flush=True)

    def test_an_unreachable_server_is_said_not_silent(self):
        pair = load_pair_module()
        directory = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, directory, ignore_errors=True)
        said = []
        relay = type('Relay', (), {'dir': directory, 'setup_sent': {'coder': True}, 'say': lambda self, text, *a, **k: said.append(text),
                                   'config': {'roles': {'coder': {'token': 'T:coder'}}}, 'status': {}})()
        watch = pair.CodexWatch(relay, 'coder')

        def refuse():
            raise ConnectionResetError(104, 'Connection reset by peer')
        pair.codex_server = refuse
        watch.poll()
        self.assertEqual(said, [])
        watch.failing -= 31
        for _ in range(2):
            watch.next = 0
            watch.poll()
        self.assertEqual(len(said), 1)
        self.assertIn("Cannot reach Codex's shared server", said[0])
        print("PASS: when Codex's shared server cannot be reached for 30 seconds, the strip says so once", flush=True)


class Handshake(unittest.TestCase):
    """Only the turn that answered the brief is the READY; a message of the human's never takes its place."""

    def test_an_earlier_turn_is_not_mistaken_for_ready(self):
        pair = load_pair_module()
        directory = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, directory, ignore_errors=True)
        (directory / 'config.json').write_text(json.dumps({
            'folder': str(directory), 'panes': {'orchestrator': '%0', 'coder': '%1'},
            'roles': {'orchestrator': {'agent': 'claude', 'label': 'Claude', 'handshake': True},
                      'coder': {'agent': 'claude', 'label': 'Claude'}}}))
        relay = pair.Relay(directory)
        relay.status['coder_ready'] = True
        brief = '[relay → orchestrator · setup · T:orchestrator]\n\nA relay connects you with a coding agent'
        relay.pending['orchestrator'] = {'since': 0, 'retried': False, 'item': {}, 'via': 'paste', 'text': brief,
                                         'signature': pair.signature(brief)}  # The brief was just pasted.
        relay.prompt('orchestrator', 'ok go ahead with the old task')
        self.assertIn('orchestrator', relay.pending)  # Still waiting for the brief's own turn.
        relay.reply('orchestrator', 'Implemented throughout the site.')
        self.assertFalse(relay.status['orchestrator_ready'])
        relay.prompt('orchestrator', '  <pasted_content id="1"> [relay → orchestrator · setup · T:orchestrator]\n\nA relay '
                                     'connects you with a coding agent </pasted_content id="1">')
        relay.reply('orchestrator', 'READY')
        self.assertTrue(relay.status['orchestrator_ready'])
        self.assertEqual(relay.queue['coder'], [])  # READY is never forwarded.
        relay.prompt('orchestrator', 'Please build the thing.')
        relay.reply('orchestrator', 'Step 1: create a.txt')
        self.assertEqual([item['text'] for item in relay.queue['coder']], ['Step 1: create a.txt'])

    def test_busy_screens(self):
        pair = load_pair_module()
        busy = ['✢ Scampering… (27m 59s · ↓ 77.0k tokens)\n❯\n  ⏵⏵ bypass permissions on · 1 shell · esc to…',
                '• Working (3s • esc to interrupt)\n› Ask Codex to do anything']
        idle = ['✻ Churned for 13s · done 8:40 PM\n❯\n  ⏵⏵ bypass permissions on · ← for agents',
                '• PONG\n  Worked for 3s • 6:16 PM\n› Ask Codex to do anything']
        self.assertTrue(all(pair.BUSY_SCREEN.search(screen) for screen in busy))
        self.assertFalse(any(pair.BUSY_SCREEN.search(screen) for screen in idle))


class OwnMessages(unittest.TestCase):
    """Claude's own notices (a background command finishing) are not the human; the human's are."""

    def make(self):
        os.environ['AGENT_PAIR_ENDED_SECONDS'] = '1'
        self.addCleanup(os.environ.pop, 'AGENT_PAIR_ENDED_SECONDS', None)
        pair = load_pair_module()
        directory = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, directory, ignore_errors=True)
        (directory / 'config.json').write_text(json.dumps({
            'folder': str(directory), 'panes': {'orchestrator': '%0', 'coder': '%1'},
            'roles': {'orchestrator': {'agent': 'codex', 'label': 'Codex'}, 'coder': {'agent': 'claude', 'label': 'Claude'}}}))
        relay = pair.Relay(directory)
        relay.status.update(coder_ready=True, orchestrator_ready=True, ball='coder', open_round=1, round=1)
        relay.side = {'orchestrator': 'idle', 'coder': 'idle'}
        return pair, relay, directory

    NOTICE = '<task-notification>\n<task-id>bvjunj2jp</task-id>\n<status>completed</status>\n</task-notification>'

    def test_background_notices_continue_the_task(self):
        pair, relay, directory = self.make()
        relay.prompt('coder', '\n\n<pasted_content id="7d09">\n[orchestrator → coder]\n\nBuild the row.')
        relay.prompt('coder', self.NOTICE)  # Mid-task: part of the same turn.
        relay.reply('coder', 'Built the row; checks pass.')
        self.assertEqual([item['text'] for item in relay.queue['orchestrator']], ['Built the row; checks pass.'])
        relay.prompt('coder', self.NOTICE)  # After the report: its result goes on as an update (since 2026-11-03).
        relay.reply('coder', 'The background comparison also finished.')
        self.assertEqual([item['kind'] for item in relay.queue['orchestrator']], ['report', 'update'])
        log = directory / 'relay.log'
        self.assertNotIn('You messaged', log.read_text() if log.exists() else '')

    def test_a_notice_that_starts_a_turn_while_a_report_is_owed_leads_to_the_report(self):
        pair, relay, directory = self.make()
        relay.prompt('coder', self.NOTICE)
        relay.reply('coder', 'All done: final report.')
        self.assertEqual([item['text'] for item in relay.queue['orchestrator']], ['All done: final report.'])

    def test_your_message_mid_task_stays_private_then_the_coder_is_reminded(self):
        pair, relay, directory = self.make()
        relay.prompt('coder', '[orchestrator → coder]\n\nBuild the row.')
        relay.prompt('coder', 'u done?')  # Typed after Esc, while the relay's task was still running.
        relay.reply('coder', 'Not yet. Should I carry on?')
        self.assertEqual(relay.queue['orchestrator'], [])  # The answer to you is not sent on.
        self.assertIn('You messaged the coder', (directory / 'relay.log').read_text())
        time.sleep(1.2)
        relay.watched = 0
        relay.watchdog()
        self.assertEqual(relay.queue['coder'][0], {'kind': 'nudge', 'text': pair.AFTER_YOU_NOTE.format(round=1)})
        self.assertIn('your last reply went to the human, not the orchestrator', relay.queue['coder'][0]['text'])


class AfterTheReport(OwnMessages):
    """Seen 2026-11-03: the coder reported while its helpers still ran; their results (a gate's FAIL verdict among
    them) went nowhere, and the orchestrator learned of them only when its own PAIR-WAIT timer ran out."""

    def reported(self):
        pair, relay, directory = self.make()
        relay.prompt('coder', '[orchestrator → coder]\n\nBuild the row.')
        relay.reply('coder', 'Built the row; the judges are still running.')
        relay.queue['orchestrator'].clear()
        relay.status['ball'] = 'orchestrator'  # The report has gone in.
        return pair, relay, directory

    def test_a_result_after_the_report_goes_to_the_orchestrator(self):
        pair, relay, directory = self.reported()
        relay.prompt('coder', self.NOTICE)
        relay.reply('coder', 'The judges finished: FAIL on the door leaf.')
        self.assertEqual(relay.queue['orchestrator'], [{'kind': 'update', 'round': 1,
                                                        'text': 'The judges finished: FAIL on the door leaf.'}])
        self.assertTrue(relay.compose('orchestrator', relay.queue['orchestrator'][0])
                        .startswith('[coder → orchestrator · update]\n\nThe judges finished'))
        self.assertIn('update after its background work', (directory / 'conversation.md').read_text())

    def test_a_turn_still_waiting_or_saying_nothing_stays(self):
        pair, relay, directory = self.reported()
        for text in ('Two judges left.\n\nPAIR-WAIT', 'PAIR-WAIT 20m', '.', ''):
            relay.prompt('coder', self.NOTICE)
            relay.reply('coder', text)
        self.assertEqual(relay.queue['orchestrator'], [])

    def test_updates_that_pile_up_go_as_one(self):
        pair, relay, directory = self.reported()
        for text in ('Judge 1 done.', 'All judges done: PASS.'):
            relay.prompt('coder', self.NOTICE)
            relay.reply('coder', text)
        self.assertEqual(len(relay.queue['orchestrator']), 1)
        self.assertEqual(relay.queue['orchestrator'][0]['text'], 'Judge 1 done.\n\n---\n\nAll judges done: PASS.')

    def test_an_update_ends_the_orchestrators_wait(self):
        pair, relay, directory = self.reported()
        relay.prompt('orchestrator', '[coder → orchestrator]\n\nBuilt the row; the judges are still running.')
        relay.reply('orchestrator', 'I will look once the judges finish.\n\nPAIR-WAIT 30m')
        self.assertIsNotNone(relay.status['waits']['orchestrator']['due'])  # The ball is its own: a timed check-in.
        relay.prompt('orchestrator', '[coder → orchestrator · update]\n\nThe judges finished: PASS.')
        relay.reply('orchestrator', 'Good. Next: wire the gate into the nightly run.')
        self.assertNotIn('orchestrator', relay.status['waits'])
        self.assertEqual(relay.queue['coder'][-1]['text'], 'Good. Next: wire the gate into the nightly run.')

    def test_an_orchestrator_waiting_only_for_the_coder_gets_no_timer(self):
        pair, relay, directory = self.make()  # The coder owes the report on round 1.
        relay.prompt('orchestrator', 'how is it going?')  # The human.
        relay.reply('orchestrator', 'The coder is on it; nothing for it yet.\n\nPAIR-WAIT 45m')
        wait = relay.status['waits']['orchestrator']
        self.assertEqual((wait['due'], wait['for_coder']), (None, True))
        relay.prompt('orchestrator', 'and the door?')
        relay.reply('orchestrator', 'Still being rendered.\n\nPAIR-WAIT')
        log = (directory / 'relay.log').read_text()
        self.assertEqual(log.count("The orchestrator waits for the coder's report on round 1"), 1)
        self.assertNotIn('checks in', log)
        with mock.patch.object(pair.time, 'time', return_value=time.time() + 5 * 3600):
            relay.checkins()
        self.assertEqual(relay.queue['orchestrator'], [])  # No check-in: the coder's report wakes it.
        relay.save()
        self.assertIn("waiting for the coder's report on round 1", pair.status_text(directory))

    def test_an_orchestrator_with_its_own_work_keeps_its_timer(self):
        pair, relay, directory = self.make()
        relay.background['orchestrator'] = [{'status': 'running', 'description': 'Research the gate'}]
        relay.prompt('orchestrator', '[coder → orchestrator]\n\nStill rendering.')
        relay.reply('orchestrator', 'PAIR-WAIT 20m')
        self.assertIsNotNone(relay.status['waits']['orchestrator']['due'])

    def test_a_wait_repeated_at_once_is_said_once(self):
        pair, relay, directory = self.make()
        for _ in range(5):  # Each helper that finishes wakes the coder, which waits again.
            relay.waiting('coder', 2 * 3600, 'Still waiting.\n\nPAIR-WAIT 2h')
        relay.waiting('coder', 20 * 60, 'Nearly there.\n\nPAIR-WAIT 20m')  # The check-in moves 100 minutes.
        log = (directory / 'relay.log').read_text()
        self.assertEqual(log.count('The coder is waiting for 2 hours'), 1)
        self.assertEqual(log.count('The coder is waiting for 20 minutes'), 1)
        self.assertEqual((directory / 'conversation.md').read_text().count('Coder · waiting (not sent)'), 6)


class UpdateLive(PairTest):
    def test_the_coders_late_result_reaches_a_waiting_orchestrator_at_once(self):
        # The coder reports while its work runs; the orchestrator waits 30 minutes; the work finishes a second later.
        plan = {'orchestrator': ['Step 1: build it', 'I will check when the judges finish.\nPAIR-WAIT 30m', 'All verified.\nPAIR-DONE'],
                'coder_script': ['Done: {first_line}. The judges are still running.', 'The judges finished: PASS on all twelve.'],
                'wake': {'coder': {'2': 2}}}
        self.start(plan)
        status = self.wait_for(lambda s: s['mode'] == 'stopped', timeout=60, what='PAIR-DONE after the update')
        self.assertEqual(status['reason'], 'done')
        prompts = self.prompts('orchestrator')
        self.assertTrue(any(p.startswith('[coder → orchestrator · update]') and 'PASS on all twelve' in p for p in prompts), prompts)
        self.assertNotIn('Checking in on the orchestrator', (self.pair / 'relay.log').read_text())


class Hook(unittest.TestCase):
    def run_hook(self, env, payload):
        return subprocess.run([PAIR, 'hook'], input=payload, env=env, capture_output=True, text=True, timeout=10)

    def test_silent_outside_a_pair(self):
        env = {k: v for k, v in os.environ.items() if not k.startswith('AGENT_PAIR')}
        result = self.run_hook(env, json.dumps({'hook_event_name': 'Stop', 'last_assistant_message': 'hi'}))
        self.assertEqual((result.returncode, result.stdout, result.stderr), (0, '', ''))

    def test_bad_input_never_blocks_the_agent(self):
        with tempfile.TemporaryDirectory() as directory:
            env = {k: v for k, v in os.environ.items() if k not in ('TMUX', 'TMUX_PANE')}  # Not inside any pane.
            env.update(AGENT_PAIR_DIR=directory, AGENT_PAIR_ROLE='coder')
            result = self.run_hook(env, 'not json')
            self.assertEqual((result.returncode, result.stdout), (0, ''))
            result = self.run_hook(env, json.dumps({'hook_event_name': 'Stop', 'last_assistant_message': 'hi'}))
            self.assertEqual((result.returncode, result.stdout), (0, ''))
            events = list(Path(directory, 'events').glob('*.json'))
            self.assertEqual(len(events), 1)
            self.assertEqual(json.loads(events[0].read_text())['last_assistant_message'], 'hi')
            Path(directory, 'status.json').write_text(json.dumps({'mode': 'stopped', 'reason': 'done'}))
            self.run_hook(env, json.dumps({'hook_event_name': 'Stop', 'last_assistant_message': 'later'}))
            self.assertEqual(len(list(Path(directory, 'events').glob('*.json'))), 1)  # A finished pair hears nothing.

    def test_an_urgent_message_goes_to_the_agent_never_to_its_helpers(self):
        with tempfile.TemporaryDirectory() as directory:
            env = {k: v for k, v in os.environ.items() if k not in ('TMUX', 'TMUX_PANE')}
            env.update(AGENT_PAIR_DIR=directory, AGENT_PAIR_ROLE='coder')
            Path(directory, 'urgent', 'coder').mkdir(parents=True)
            Path(directory, 'urgent', 'coder', '1.md').write_text('[orchestrator → coder · round 1 · urgent]\n\nUse v2.')
            helper = self.run_hook(env, json.dumps({'hook_event_name': 'PostToolUse', 'tool_name': 'Bash', 'agent_id': 'h1'}))
            self.assertEqual(helper.stdout, '')
            self.assertTrue(Path(directory, 'urgent', 'coder', '1.md').exists())
            result = self.run_hook(env, json.dumps({'hook_event_name': 'PostToolUse', 'tool_name': 'Bash'}))
            output = json.loads(result.stdout)['hookSpecificOutput']
            self.assertEqual(output, {'hookEventName': 'PostToolUse',
                                      'additionalContext': '[orchestrator → coder · round 1 · urgent]\n\nUse v2.'})
            self.assertEqual(self.run_hook(env, json.dumps({'hook_event_name': 'PostToolUse'})).stdout, '')  # Read once.
            events = [json.loads(p.read_text()) for p in Path(directory, 'events').glob('*.json')]
            self.assertEqual([e['hook_event_name'] for e in events], ['UrgentRead'])

    def test_what_the_human_types_says_where_the_answer_goes(self):
        # 2026-11-29: small models forget the brief; a message typed by the human carries a line saying where the
        # answer goes. Never on the relay's own messages, the agent's notices, the task, or a message typed mid-turn.
        with tempfile.TemporaryDirectory() as directory:
            env = {k: v for k, v in os.environ.items() if k not in ('TMUX', 'TMUX_PANE')}
            env.update(AGENT_PAIR_DIR=directory, AGENT_PAIR_ROLE='orchestrator')
            status = {'mode': 'running', 'orchestrator_ready': True, 'coder_ready': True, 'round': 2, 'rules': 2,
                      'sides': {'orchestrator': 'idle', 'coder': 'working'}, 'crons': {'orchestrator': ['check the run']}}
            Path(directory, 'status.json').write_text(json.dumps(status))

            def context(prompt, role='orchestrator'):
                env['AGENT_PAIR_ROLE'] = role
                result = self.run_hook(env, json.dumps({'hook_event_name': 'UserPromptSubmit', 'prompt': prompt}))
                self.assertEqual((result.returncode, result.stderr), (0, ''))
                return json.loads(result.stdout)['hookSpecificOutput']['additionalContext'] if result.stdout else None

            self.assertIn('end it with PAIR-SEND', context('How is it going?'))
            self.assertIsNone(context('[coder → orchestrator]\n\nRound 2 done.'))
            self.assertIsNone(context('<task-notification>\n<task-id>x</task-id>\n</task-notification>'))
            self.assertIsNone(context('check the run'))  # A check-in it scheduled for itself.
            self.assertIsNone(context('Tell the orchestrator.', role='coder'))  # Typed while the coder works.
            status['sides']['coder'] = 'idle'
            Path(directory, 'status.json').write_text(json.dumps(status))
            self.assertIn('PAIR-SEND:', context('Tell the orchestrator.', role='coder'))
            status['round'] = 0
            Path(directory, 'status.json').write_text(json.dumps(status))
            self.assertIsNone(context('Build a converter.'))  # The task.
            status.update(round=2, rules=None)
            Path(directory, 'status.json').write_text(json.dumps(status))
            self.assertIsNone(context('How is it going?'))  # A pair run by an older relay, which sends answers on.
            # The Workspace's hook asks the same for a joined Claude.
            status['rules'] = 2
            Path(directory, 'status.json').write_text(json.dumps(status))
            asked = subprocess.run([PAIR, 'human-context', directory, 'orchestrator'], input='How is it going?',
                                   capture_output=True, text=True, timeout=10)
            self.assertEqual(asked.stdout.strip(), load_pair_module().HUMAN_CONTEXT['orchestrator'])
            relayed = subprocess.run([PAIR, 'human-context', directory, 'orchestrator'], input='[coder → orchestrator] hi',
                                     capture_output=True, text=True, timeout=10)
            self.assertEqual((relayed.returncode, relayed.stdout, relayed.stderr), (0, '', ''))
            self.assertEqual(len(list(Path(directory, 'events').glob('*.json'))), 8)  # Every prompt still reported.

    def test_a_helpers_own_turn_and_error_are_not_the_agents(self):
        with tempfile.TemporaryDirectory() as directory:
            env = {k: v for k, v in os.environ.items() if k not in ('TMUX', 'TMUX_PANE')}
            env.update(AGENT_PAIR_DIR=directory, AGENT_PAIR_ROLE='orchestrator')
            self.run_hook(env, json.dumps({'hook_event_name': 'StopFailure', 'error': 'rate_limit', 'agent_id': 'h1'}))
            self.assertEqual(list(Path(directory).glob('events/*.json')), [])
            self.run_hook(env, json.dumps({'hook_event_name': 'PostToolUse', 'agent_id': 'h1'}))
            self.assertTrue(Path(directory, 'heartbeat-orchestrator').exists())  # Its tool calls are still signs of life.
            self.run_hook(env, json.dumps({'hook_event_name': 'Stop', 'last_assistant_message': 'PAIR-WAIT',
                                           'background_tasks': [{'type': 'subagent', 'status': 'running'}],
                                           'session_crons': [{'prompt': 'check'}], 'prompt_id': 'p1'}))
            event = json.loads(next(Path(directory, 'events').glob('*.json')).read_text())
            self.assertEqual((event['background_tasks'][0]['type'], event['session_crons'][0]['prompt'], event['prompt_id']),
                             ('subagent', 'check', 'p1'))

    def test_tool_calls_only_touch_the_heartbeat(self):
        with tempfile.TemporaryDirectory() as directory:
            env = {k: v for k, v in os.environ.items() if k not in ('TMUX', 'TMUX_PANE')}
            env.update(AGENT_PAIR_DIR=directory, AGENT_PAIR_ROLE='coder')
            for name in ('PostToolUse', 'PostToolUseFailure'):
                result = self.run_hook(env, json.dumps({'hook_event_name': name, 'tool_name': 'Bash'}))
                self.assertEqual((result.returncode, result.stdout), (0, ''))
            self.assertTrue(Path(directory, 'heartbeat-coder').exists())
            self.assertEqual(list(Path(directory).glob('events/*.json')), [])
            self.run_hook(env, json.dumps({'hook_event_name': 'StopFailure', 'error': 'rate_limit', 'error_details': 'x'}))
            event = json.loads(next(Path(directory, 'events').glob('*.json')).read_text())
            self.assertEqual((event['error'], event['error_details']), ('rate_limit', 'x'))


class Commands(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.pair = load_pair_module()

    def test_specs(self):
        self.assertEqual(self.pair.parse_spec('codex:gpt-6-luna:high'),
                         {'agent': 'codex', 'model': 'gpt-6-luna', 'effort': 'high'})
        self.assertEqual(self.pair.parse_spec('claude:claude-fable-5-1')['effort'], '')
        with self.assertRaises(ValueError):
            self.pair.parse_spec('gemini:pro')

    def test_codex_command_is_valid_toml(self):
        spec = self.pair.parse_spec('codex:gpt-6-luna:high')
        args = self.pair.agent_command(spec, 'coder', '/tmp/x "quoted"', 'Claude · Fable 5.1', 'go')
        overrides = [args[i + 1] for i, arg in enumerate(args) if arg == '-c']
        parsed = {}
        for override in overrides:
            key, value = override.split('=', 1)
            parsed[key] = tomllib.loads('v = ' + value)['v']
        for event in ('UserPromptSubmit', 'Stop', 'Interrupt', 'SessionStart', 'SessionEnd', 'PostToolUse'):
            self.assertEqual(parsed['hooks.' + event][0]['hooks'][0]['command'], self.pair.HOOK)
        self.assertIn('/tmp/x "quoted"', parsed['developer_instructions'])
        self.assertEqual(parsed['model_reasoning_effort'], 'high')
        self.assertEqual(args[args.index('-m') + 1], 'gpt-6-luna')
        self.assertEqual(args[-1], 'go')
        self.assertIs(parsed['check_for_update_on_startup'], False)  # The relay's Enter must never meet an update prompt.

    def test_a_restart_resumes_the_same_conversation(self):
        codex = self.pair.agent_command(self.pair.parse_spec('codex:gpt-6-luna'), 'coder', '/tmp/x', 'Claude', '', resume='s-1')
        self.assertEqual((codex[1], codex[-1]), ('resume', 's-1'))
        claude = self.pair.agent_command({'agent': 'claude', 'model': '', 'effort': ''}, 'coder', '/tmp/x', 'Codex', '',
                                         resume='s-2')
        self.assertEqual(claude[-2:], ['--resume', 's-2'])
        self.assertNotIn('--model', claude)  # A joined agent's model is unknown: its default.
        self.assertIn('--settings', claude)

    def test_claude_command(self):
        spec = self.pair.parse_spec('claude:claude-opus-5-5:max')
        args = self.pair.agent_command(spec, 'orchestrator', '/p', 'Codex · GPT-6-Luna', '')
        settings = json.loads(args[args.index('--settings') + 1])
        self.assertEqual(sorted(settings['hooks']), sorted(self.pair.CLAUDE_HOOKS))
        self.assertIn('StopFailure', settings['hooks'])
        self.assertEqual(args[args.index('--model') + 1], 'claude-opus-5-5')
        self.assertEqual(args[args.index('--effort') + 1], 'max')
        brief = args[args.index('--append-system-prompt') + 1]
        self.assertIn('You are the orchestrator', brief)
        self.assertIn('alone on its last line:\n  PAIR-DONE when the work is complete', brief)
        self.assertNotIn('PAIR-HUMAN', brief)
        # Short: the human's own instructions decide how to work. The control words (2026-10-28) need a few lines.
        # 2026-11-29: 270, for where answers to the human go and that the coder is not a helper it starts.
        self.assertLess(len(brief.split()), 270)
        coder = self.pair.agent_command(spec, 'coder', '/p', 'Codex · GPT-6-Luna', '')
        self.assertLess(len(coder[coder.index("--append-system-prompt") + 1].split()), 200)

    def test_similarity_and_folder_state(self):
        self.assertTrue(self.pair.similar('Please run the tests again.', 'Please run the tests again!'))
        self.assertFalse(self.pair.similar('Audit the parser', 'Benchmark startup time'))
        with tempfile.TemporaryDirectory() as folder:
            before = self.pair.folder_state(folder)
            self.assertEqual(before, self.pair.folder_state(folder))
            Path(folder, 'a.txt').write_text('x')
            self.assertNotEqual(before, self.pair.folder_state(folder))



class Failures(PairTest):
    """A turn that stops on an API error is tried again on its own; errors waiting cannot fix pause the pair."""

    def notes(self, role):
        return [p for p in self.prompts(role) if p.startswith(f'[relay → {role}]')]

    def test_a_claude_error_is_tried_again(self):
        self.start({'fail': {'coder': {'2': 'overloaded'}}}, AGENT_PAIR_RETRY_SCALE='0.02')
        status = self.wait_for(lambda s: s.get('reason') == 'done', timeout=60, what='PAIR-DONE after an error')
        self.assertEqual(len(self.notes('coder')), 1)
        self.assertIn('your last turn stopped on an error (overloaded)', self.notes('coder')[0])
        self.assertEqual(status['relayed'], {'orchestrator': 2, 'coder': 2})
        self.assertEqual(status['failures'], {})
        self.assertIn('trying again in 1 second.', (self.pair / 'relay.log').read_text())

    def test_a_codex_error_is_read_off_its_screen(self):
        # Codex calls no hook for a failed turn: the relay sees a quiet screen and the "■" error line.
        self.start({'fail': {'coder': {'2': 'rate_limit'}}}, coder='codex:gpt-6-luna',
                   AGENT_PAIR_ENDED_SECONDS='2', AGENT_PAIR_RETRY_SCALE='0.01')
        self.wait_for(lambda s: s.get('reason') == 'done', timeout=60, what='PAIR-DONE after a usage limit')
        self.assertIn('stopped on an error (rate_limit)', self.notes('coder')[0])
        self.assertIn("You've hit your usage limit", self.conversation())
        self.assertNotIn('ended without a report', ' '.join(self.prompts('coder')))

    def test_a_sign_in_error_pauses_until_you_resume(self):
        self.start({'fail': {'coder': {'2': 'authentication_failed'}}})
        status = self.wait_for(lambda s: s.get('reason') == 'error', what='a pause on a sign-in error')
        self.assertEqual(status['mode'], 'waiting')
        time.sleep(2)
        self.assertEqual(len(self.prompts('coder')), 2)  # Nothing is retried while it waits for you.
        subprocess.run([PAIR, 'resume', self.pair], env=self.env, check=True)
        self.wait_for(lambda s: s.get('reason') == 'done', timeout=60, what='PAIR-DONE after resume')
        self.assertEqual(len(self.notes('coder')), 1)

    def test_errors_that_keep_coming_pause_after_three_tries(self):
        errors = {str(n): 'server_error' for n in range(2, 6)}
        self.start({'fail': {'coder': errors}}, AGENT_PAIR_RETRY_SCALE='0.01')
        self.wait_for(lambda s: s.get('reason') == 'error', timeout=40, what='a pause after three retries')
        self.assertEqual(len(self.prompts('coder')), 5)  # The handshake, the instruction and three retries.
        subprocess.run([PAIR, 'resume', self.pair], env=self.env, check=True)
        self.wait_for(lambda s: s.get('reason') == 'done', timeout=60, what='PAIR-DONE after resume')

    def test_an_error_in_a_turn_you_started_on_the_orchestrator_is_tried_again(self):
        # The coder works; you ask the orchestrator for something; that turn dies on a server error. Once you have
        # been quiet for ENDED_SECONDS the relay tries it again, and the pair carries on to PAIR-DONE.
        plan = {'orchestrator': ['Step 1: create a.txt', 'Logs checked.\nPAIR-WAIT', 'All verified.\nPAIR-DONE'],
                'fail': {'orchestrator': {'2': 'server_error'}}, 'work': {'coder': {'2': {'seconds': 8, 'spinner': True}}}}
        self.start(plan, orchestrator='claude:claude-opus-5-5', AGENT_PAIR_ENDED_SECONDS='2', AGENT_PAIR_RETRY_SCALE='0.02')
        self.wait_for(lambda s: s.get('open_round') == 1, what='round 1 at the coder')
        self.type_into('orchestrator', 'Also check the logs.')
        self.wait_for(lambda s: s.get('reason') == 'done', timeout=60, what='PAIR-DONE after the retried error')
        retries = [p for p in self.prompts('orchestrator') if 'your last turn stopped on an error (server_error)' in p]
        self.assertEqual(len(retries), 1)
        self.assertIn('unless you write to it first', (self.pair / 'relay.log').read_text())

    def test_your_message_takes_over_from_a_waiting_retry(self):
        self.start({'fail': {'coder': {'2': 'rate_limit'}}}, AGENT_PAIR_ENDED_SECONDS='3')  # The retry would be 5 minutes away.
        self.wait_for(lambda s: 'coder' in s.get('failures', {}), what='the failure')
        self.type_into('coder', 'Are you still there?')
        self.wait_for(lambda s: s.get('reason') == 'done', timeout=60, what='PAIR-DONE after your message')
        notes = ' '.join(self.notes('coder'))
        self.assertNotIn('stopped on an error', notes)
        self.assertIn('your last reply went to the human', notes)  # It still owed its report, so it was reminded.


class Interrupts(PairTest):
    """Codex reports Esc as Interrupt. The relay's own Esc is a stall; yours ends the turn, and a note follows later."""

    def test_codex_confirms_the_relays_esc(self):
        self.start({'hang': {'coder': [2]}}, coder='codex:gpt-6-luna', AGENT_PAIR_STUCK_SECONDS='4')
        self.wait_for(lambda s: s.get('reason') == 'done', timeout=60, what='PAIR-DONE after a frozen Codex turn')
        events = [json.loads(p.read_text()) for p in (self.pair / 'events' / 'done').glob('*.json')]
        self.assertTrue(any(e['hook_event_name'] == 'Interrupt' and e['role'] == 'coder' for e in events))
        self.assertIn('nothing changed on your screen for 4 seconds', self.prompts('coder')[2])

    def test_your_esc_on_codex_gets_a_note_later(self):
        self.start({'hang': {'coder': [2]}}, coder='codex:gpt-6-luna', AGENT_PAIR_ENDED_SECONDS='3')
        self.wait_for(lambda s: s.get('open_round') == 1 and s['sides']['coder'] == 'working', what='the coder at work')
        time.sleep(1)
        subprocess.run(['tmux', '-L', self.socket, 'send-keys', '-t', self.panes()['coder'], 'Escape'], check=True)
        self.wait_for(lambda s: s.get('reason') == 'done', timeout=60, what='PAIR-DONE after your Esc')
        self.assertIn("The coder's turn was interrupted.", (self.pair / 'relay.log').read_text())
        notes = [p for p in self.prompts('coder') if p.startswith('[relay → coder]')]
        self.assertEqual(len(notes), 1)
        self.assertIn('ended without a report', notes[0])  # Not taken for an error: "■ Conversation interrupted".


class Heartbeat(PairTest):
    """Tool calls are a sign of life: a still screen or a missing spinner is not a stall while they keep coming."""

    def test_a_still_screen_with_tool_calls_is_left_alone(self):
        self.start({'work': {'coder': {'2': {'seconds': 8, 'spinner': True}}}}, AGENT_PAIR_STUCK_SECONDS='3')
        self.wait_for(lambda s: s.get('reason') == 'done', timeout=60, what='PAIR-DONE')
        self.assertNotIn('stopping that step', (self.pair / 'relay.log').read_text())
        self.assertFalse(any(p.startswith('[relay → coder]') for p in self.prompts('coder')))

    def test_work_without_a_spinner_gets_no_note(self):
        self.start({'work': {'coder': {'2': {'seconds': 8, 'spinner': False}}}}, AGENT_PAIR_ENDED_SECONDS='3')
        self.wait_for(lambda s: s.get('reason') == 'done', timeout=60, what='PAIR-DONE')
        self.assertNotIn('ended without', (self.pair / 'relay.log').read_text())
        self.assertFalse(any(p.startswith('[relay → coder]') for p in self.prompts('coder')))


class Sessions(PairTest):
    def test_a_cleared_coder_hands_its_step_back(self):
        self.start({'no_stop': {'coder': 2}})
        deadline = time.monotonic() + 20
        while len(self.prompts('coder', 'reply')) < 2 and time.monotonic() < deadline:
            time.sleep(0.2)
        self.assertEqual(len(self.prompts('coder', 'reply')), 2)  # Its report, whose Stop never came.
        self.type_into('coder', '/clear')
        status = self.wait_for(lambda s: s.get('reason') == 'done', timeout=60, what='PAIR-DONE after /clear')
        note = next(p for p in self.prompts('orchestrator') if p.startswith('[relay → orchestrator]'))
        self.assertIn("the coder's conversation was cleared", note)
        self.assertEqual(status['relayed'], {'orchestrator': 2, 'coder': 1})
        self.assertEqual(len([p for p in self.prompts('coder') if '· setup' in p]), 1)  # Its brief is its system prompt.


class JoinedSessions(Joined):
    """A joined Claude reports clear, compact, quitting, errors and tool calls through the workspace hook."""

    def test_a_cleared_joined_agent_is_briefed_again(self):
        plan = {'orchestrator': ['(brief)', 'Step 1: create a.txt', 'All verified.\nPAIR-DONE']}
        orchestrator, coder = self.window(plan, self.running('orchestrator'), self.running('coder'))
        self.join('--orchestrator-pane', orchestrator, '--coder-pane', coder)
        self.wait_for(lambda s: s['orchestrator_ready'] and s['coder_ready'], what='both READY')
        self.say(coder, '/clear')
        self.wait_for(lambda s: s['coder_ready'] and len([p for p in self.log('coder', 'prompt') if '· setup ·' in p]) == 2,
                      what='a second brief and READY')
        self.say(orchestrator, 'Please create a.txt.')
        status = self.wait_for(lambda s: s.get('reason') == 'done', what='PAIR-DONE')
        self.assertEqual(status['relayed'], {'orchestrator': 1, 'coder': 1})
        self.assertIn('Step 1: create a.txt', self.log('coder', 'prompt')[2])

    def test_compacting_between_turns_brings_the_brief_again(self):
        # Found live: after /compact a joined Claude no longer knew the relay, and your next message came first.
        plan = {'orchestrator': ['(brief)', '(brief again)', 'Step 1: create a.txt', 'All verified.\nPAIR-DONE']}
        orchestrator, coder = self.window(plan, self.running('orchestrator'), self.running('coder'))
        self.join('--orchestrator-pane', orchestrator, '--coder-pane', coder)
        self.wait_for(lambda s: s['orchestrator_ready'] and s['coder_ready'], what='both READY')
        self.say(orchestrator, '/compact')
        self.wait_for(lambda s: s['orchestrator_ready'] and len([p for p in self.log('orchestrator', 'prompt')
                                                                 if '· setup ·' in p]) == 2, what='the brief again')
        self.give_task(orchestrator)
        status = self.wait_for(lambda s: s.get('reason') == 'done', what='PAIR-DONE')
        self.assertEqual(status['relayed'], {'orchestrator': 1, 'coder': 1})
        self.assertNotIn('READY', ' '.join(self.log('coder', 'prompt')[1:]))  # The second READY went nowhere.

    def test_compacting_mid_turn_adds_a_reminder_to_the_next_message(self):
        plan = {'orchestrator': ['(brief)', 'Step 1: create a.txt', 'Step 2: create b.txt', 'All verified.\nPAIR-DONE'],
                'compact': {'coder': [2]}}
        orchestrator, coder = self.window(plan, self.running('orchestrator'), self.running('coder'))
        self.join('--orchestrator-pane', orchestrator, '--coder-pane', coder)
        self.give_task(orchestrator)
        self.wait_for(lambda s: s.get('reason') == 'done', what='PAIR-DONE')
        prompts = self.log('coder', 'prompt')
        self.assertNotIn('Relay reminder', prompts[1])
        self.assertIn('Relay reminder: you are the coder', prompts[2])  # Step 2, after the compaction during step 1.
        self.assertEqual(len([p for p in prompts if '· setup ·' in p]), 1)

    def test_a_joined_agent_quitting_stops_the_relay(self):
        plan = {'orchestrator': ['(brief)', 'Step 1: create a.txt']}
        orchestrator, coder = self.window(plan, self.running('orchestrator'), self.running('coder', wrapped=True))
        self.join('--orchestrator-pane', orchestrator, '--coder-pane', coder)
        self.wait_for(lambda s: s['orchestrator_ready'] and s['coder_ready'], what='both READY')
        self.say(coder, '/quit')
        status = self.wait_for(lambda s: s.get('mode') == 'stopped', timeout=15, what='relay stop')
        self.assertEqual(status['reason'], 'coder exited')

    def test_a_joined_claude_error_is_tried_again(self):
        plan = {'orchestrator': ['(brief)', 'Step 1: create a.txt', 'All verified.\nPAIR-DONE'],
                'fail': {'coder': {'2': 'overloaded'}}}
        orchestrator, coder = self.window(plan, self.running('orchestrator'), self.running('coder'),
                                          AGENT_PAIR_RETRY_SCALE='0.02')
        self.join('--orchestrator-pane', orchestrator, '--coder-pane', coder)
        self.give_task(orchestrator)
        self.wait_for(lambda s: s.get('reason') == 'done', timeout=60, what='PAIR-DONE after the error')
        self.assertIn('stopped on an error (overloaded)', self.log('coder', 'prompt')[2])

    def test_a_joined_claude_at_work_without_a_spinner_gets_no_note(self):
        plan = {'orchestrator': ['(brief)', 'Step 1: create a.txt', 'All verified.\nPAIR-DONE'],
                'work': {'coder': {'2': {'seconds': 8, 'spinner': False}}}}
        orchestrator, coder = self.window(plan, self.running('orchestrator'), self.running('coder'),
                                          AGENT_PAIR_ENDED_SECONDS='3')
        self.join('--orchestrator-pane', orchestrator, '--coder-pane', coder)
        self.give_task(orchestrator)
        self.wait_for(lambda s: s.get('reason') == 'done', timeout=60, what='PAIR-DONE')
        self.assertFalse(any(p.startswith('[relay → coder]') for p in self.log('coder', 'prompt')))


class RelayUnit(unittest.TestCase):
    """A relay driven directly, with tmux, notifications and the clock under the test's control."""

    def make(self, attached=(), agents=('codex', 'claude'), **env):
        directory = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, directory, ignore_errors=True)
        # Its own state and job-claims folders: no test may switch the real PC-wide shutdown or see real jobs.
        state = getattr(self, 'shared_state', None) or Path(tempfile.mkdtemp())
        if not getattr(self, 'shared_state', None):
            self.addCleanup(shutil.rmtree, state, ignore_errors=True)
        defaults = {'AGENT_PAIR_CODEX_BIN': '/fake/codex', 'AGENT_PAIR_STATE': str(state / 'state'),
                    'AGENT_PAIR_CLAIMS': str(state / 'claims')}
        for key, value in {**defaults, **env}.items():
            os.environ[key] = value
            self.addCleanup(os.environ.pop, key, None)
        pair = load_pair_module()
        roles = {role: {'agent': agent, 'label': agent.title(), 'attached': role in attached, 'token': 'T:' + role}
                 for role, agent in zip(('orchestrator', 'coder'), agents)}
        config = {'folder': str(directory), 'panes': {'orchestrator': '%0', 'coder': '%1'}, 'roles': roles}
        config['setup'] = {role: pair.setup_text(config, role) for role in attached}
        (directory / 'config.json').write_text(json.dumps(config))
        self.calls, self.busy, self.command, self.screen = [], False, 'claude', ''
        pair.tmux = self.tmux
        pair.screen_busy = lambda pane: self.busy
        self.notified = []
        pair.notify = lambda *args: self.notified.append(args)
        pair.print = lambda *args, **kwargs: None  # The relay strip's lines; relay.log keeps them.
        pair.time = type('Clock', (), {name: staticmethod(getattr(time, name))
                                       for name in ('monotonic', 'time', 'strftime', 'time_ns', 'localtime')})
        pair.time.sleep = staticmethod(lambda seconds: None)
        relay = pair.Relay(directory)
        relay.status.update(coder_ready=True, orchestrator_ready=True)
        relay.side = {'orchestrator': 'idle', 'coder': 'idle'}
        relay.queue = {'orchestrator': [], 'coder': []}
        relay.setup_sent = {'orchestrator': True, 'coder': True}
        return pair, relay, directory

    def tmux(self, *args, check=True, **kwargs):
        self.calls.append((args, kwargs.get('input')))
        out = self.command if '#{pane_current_command}' in args else self.screen if 'capture-pane' in args else ''
        return type('Done', (), {'stdout': out, 'stderr': '', 'returncode': 0})()

    def pasted(self):
        return [text for args, text in self.calls if args[0] == 'load-buffer']

    def enters(self):
        return [args for args, _ in self.calls if args[0] == 'send-keys' and args[-1] == 'Enter']

    def instruct(self, pair, relay, text='Build the row.'):
        relay.status.update(ball='coder', round=1)
        relay.queue['coder'].append({'kind': 'instruction', 'round': 1, 'text': text})
        relay.deliver()
        return relay.pending['coder']['text']

    # delivery is confirmed by the turn that carries it


class Units(RelayUnit):
    """The relay's bookkeeping driven directly, with tmux and the clock under the test's control."""

    def test_busy_judges_a_claude_by_its_conversation_not_its_helpers(self):
        pair = load_pair_module()
        now = time.time()
        claude = lambda **fields: dict({'pane_title': '✳ task', '@workspace_agent': 'claude'}, **fields)
        cases = [
            ('helpers working, conversation at its prompt',
             claude(**{'@workspace_status': 'Working', '@workspace_turn': 'idle', '@workspace_turn_at': str(now - 5)}), False),
            ('a session from before the fix: status only', claude(**{'@workspace_status': 'Working'}), False),
            ('a turn just started', claude(**{'@workspace_status': 'Working', '@workspace_turn': 'working',
                                               '@workspace_turn_at': str(now - 3)}), True),
            ('a turn reported long ago (Esc)', claude(**{'@workspace_status': 'Working', '@workspace_turn': 'working',
                                                          '@workspace_turn_at': str(now - 120)}), False),
            ('a dialog waiting for an answer', claude(**{'@workspace_status': 'Needs input'}), True),
            ('a permission prompt', claude(**{'@workspace_status': 'Permission required'}), True),
            ('a question box', claude(**{'@workspace_status': 'Clarification requested'}), True),
            ('starting up', claude(**{'@workspace_status': 'Starting'}), True),
            ('a broken timestamp', claude(**{'@workspace_turn': 'working', '@workspace_turn_at': 'x'}), False),
            ('known only by its command', {'pane_title': '✳ x', 'pane_current_command': 'claude',
                                           '@workspace_status': 'Working'}, False),
            ('Codex spinning its title', {'pane_title': '⠹ Refine', '@workspace_status': 'Finished'}, True),
            ('Codex working', {'pane_title': 'Refine', 'pane_current_command': 'codex', '@workspace_status': 'Working'}, True),
            ('Codex finished', {'pane_title': 'Refine', 'pane_current_command': 'codex', '@workspace_status': 'Finished'}, False),
        ]
        for name, info, expected in cases:
            self.assertEqual(pair.busy(info), expected, name)

    def test_only_the_turn_carrying_the_message_confirms_it(self):
        pair, relay, directory = self.make()
        sent = self.instruct(pair, relay)
        self.assertEqual(sent, '[orchestrator → coder]\n\nBuild the row.')
        relay.prompt('coder', 'are you there?')  # Your message got in first.
        self.assertIn('coder', relay.pending)
        relay.reply('coder', 'Yes, working on it.')
        self.assertIn('coder', relay.pending)  # Still waiting for the instruction's own turn.
        self.assertEqual(relay.queue['orchestrator'], [])
        relay.prompt('coder', f'<pasted_content id="1">\n{sent}\n</pasted_content id="1">')
        self.assertNotIn('coder', relay.pending)
        self.assertEqual(relay.origin['coder'], 'relay')
        relay.reply('coder', 'Built the row.')
        self.assertEqual([item['text'] for item in relay.queue['orchestrator']], ['Built the row.'])

    def test_words_typed_before_the_paste_still_confirm_it(self):
        pair, relay, directory = self.make()
        sent = self.instruct(pair, relay)
        relay.prompt('coder', 'half-typed words ' + sent.replace('\n\n', '\n'))
        self.assertNotIn('coder', relay.pending)
        self.assertEqual(relay.origin['coder'], 'relay')

    def test_a_header_an_agent_copies_into_its_reply_is_dropped(self):
        pair, relay, directory = self.make()
        sent = self.instruct(pair, relay)
        relay.prompt('coder', sent)
        relay.reply('coder', '**[coder → orchestrator]**\n\nBuilt the row; see [coder → orchestrator] notes.')
        self.assertEqual(relay.queue['orchestrator'][0]['text'], 'Built the row; see [coder → orchestrator] notes.')
        relay.deliver()
        self.assertEqual(relay.pending['orchestrator']['text'].count('[coder → orchestrator]'), 2)  # Ours, and the quoted one.
        self.assertTrue(relay.pending['orchestrator']['text'].startswith('[coder → orchestrator]\n\nBuilt the row'))

    def test_a_turn_whose_start_went_unseen_takes_the_delivery(self):
        pair, relay, directory = self.make()
        self.instruct(pair, relay)
        relay.reply('coder', 'Built the row.')
        self.assertNotIn('coder', relay.pending)
        self.assertEqual([item['text'] for item in relay.queue['orchestrator']], ['Built the row.'])

    def test_a_busy_agent_holds_the_retry_and_a_lost_message_is_sent_again_unchanged(self):
        pair, relay, directory = self.make()
        sent = self.instruct(pair, relay)
        item = relay.pending['coder']
        item['since'] -= 100
        self.busy = True
        relay.deliver()
        self.assertEqual(self.enters(), [(('send-keys', '-t', '%1', 'Enter'))])  # Only the paste's own Enter.
        self.busy = False
        relay.deliver()
        self.assertEqual(len(self.enters()), 1)  # Quiet for a moment only.
        item['busy'] -= 13
        relay.deliver()
        # Quiet a while: still no second Enter, which could submit a draft (decision: the-relay-does-not-type-over-a-draft).
        self.assertEqual(len(self.enters()), 1)
        item['busy'] -= 40
        relay.deliver()
        self.assertEqual((relay.status['mode'], relay.status['reason']), ('paused', 'delivery failed'))
        self.assertEqual(relay.queue['coder'][0]['composed'], sent)
        relay.resume()
        relay.deliver()
        first, second = self.pasted()
        self.assertEqual(first, second)
        self.assertEqual(first.rstrip('\n'), sent)  # Nothing added but the line breaks that make Claude show a label.
        self.assertEqual(relay.status['relayed']['orchestrator'], 1)  # Counted once.

    def test_a_joined_codex_gets_messages_through_its_queue(self):
        pair, relay, directory = self.make(attached=('coder',), agents=('claude', 'codex'))
        runs = []
        pair.run = lambda args, **kwargs: runs.append(args) or type('Done', (), {'returncode': 0, 'stdout': 'Queued', 'stderr': ''})()
        relay.watching['coder'].thread = 'T1'
        sent = self.instruct(pair, relay)
        self.assertEqual(runs, [['/fake/codex', 'queue', '--thread', 'T1', '--message', sent]])
        self.assertEqual(self.pasted(), [])
        self.assertEqual(relay.pending['coder']['via'], 'queue')
        relay.pending['coder']['since'] -= 50
        relay.deliver()
        self.assertEqual(self.enters(), [])  # An Enter could submit whatever you are typing.
        self.assertIn('coder', relay.pending)
        relay.pending['coder']['since'] -= 50
        relay.deliver()
        self.assertEqual(relay.status['reason'], 'delivery failed')

    def test_a_refused_queue_falls_back_to_pasting(self):
        pair, relay, directory = self.make(attached=('coder',), agents=('claude', 'codex'))
        pair.run = lambda args, **kwargs: type('Done', (), {'returncode': 1, 'stdout': '', 'stderr': 'error: no such thread'})()
        relay.watching['coder'].thread = 'T1'
        sent = self.instruct(pair, relay)
        self.assertEqual(self.pasted(), [sent])
        self.assertEqual(relay.pending['coder']['via'], 'paste')
        self.assertIn('no such thread', (directory / 'relay.log').read_text())

    def test_never_queues_for_an_agent_that_quit(self):
        pair, relay, directory = self.make(attached=('coder',), agents=('claude', 'codex'))
        runs = []
        pair.run = lambda args, **kwargs: runs.append(args)
        relay.watching['coder'].thread = 'T1'
        self.command = 'bash'
        relay.status.update(ball='coder', round=1)
        relay.queue['coder'].append({'kind': 'instruction', 'round': 1, 'text': 'Build the row.'})
        relay.deliver()
        self.assertEqual((relay.status['mode'], relay.status['reason']), ('stopped', 'coder is not running'))
        self.assertEqual(runs, [])

    # failed turns
    def test_retry_schedule(self):
        pair = load_pair_module()
        self.assertEqual([pair.retry_wait('rate_limit', n) for n in range(1, 7)], [300, 900, 1800, 3600, 3600, 3600])
        self.assertEqual([pair.retry_wait('transient', n) for n in range(1, 5)], [60, 180, 600, None])
        self.assertIsNone(pair.retry_wait('permanent', 1))
        self.assertEqual([pair.failure_kind(e) for e in ('rate_limit', 'usageLimitExceeded', 'overloaded', 'serverOverloaded',
                                                         'max_output_tokens', 'billing_error', 'unauthorized', 'something new')],
                         ['rate_limit', 'rate_limit', 'transient', 'transient', 'transient', 'permanent', 'permanent', 'transient'])
        self.assertEqual(pair.error_name("You've hit your usage limit. Upgrade to Pro or try again at 3:05 AM."), 'rate_limit')
        self.assertEqual(pair.error_name('{"type":"error","status":400,"error":{"message":"not supported"}}'), 'invalid_request')
        self.assertEqual(pair.error_name('stream disconnected before completion'), 'unknown')

    def test_failures_are_tried_again_then_pause(self):
        pair, relay, directory = self.make(AGENT_PAIR_RETRY_SCALE='0')
        sent = self.instruct(pair, relay)
        relay.prompt('coder', sent)
        relay.failed('coder', 'overloaded', 'API Error: overloaded')
        self.assertEqual((relay.side['coder'], relay.status['failures']['coder']['count']), ('idle', 1))
        relay.retries()
        self.assertEqual(relay.queue['coder'][0]['text'], pair.RETRY_NOTE['coder'].format(error='overloaded'))
        relay.retries()
        self.assertEqual(len(relay.queue['coder']), 1)  # Once per failure.
        relay.queue['coder'].clear()
        relay.status['failures']['coder']['count'] = 3
        relay.origin['coder'] = 'relay'
        relay.failed('coder', 'overloaded')
        self.assertEqual((relay.status['mode'], relay.status['reason']), ('waiting', 'error'))
        relay.retries()
        self.assertEqual(relay.queue['coder'], [])  # Nothing while it waits for you.
        relay.resume()
        relay.retries()
        self.assertEqual(len(relay.queue['coder']), 1)
        self.assertEqual(relay.status['failures']['coder']['count'], 0)
        relay.prompt('coder', '[relay → coder]\n\n' + relay.queue['coder'][0]['text'])
        relay.reply('coder', 'Built the row.')
        self.assertEqual(relay.status['failures'], {})  # A good turn ends the streak.

    def test_a_sign_in_error_pauses_at_once(self):
        pair, relay, directory = self.make()
        relay.origin['coder'] = 'relay'
        relay.status['open_round'] = 1
        relay.failed('coder', 'authentication_failed')
        self.assertEqual(relay.status['reason'], 'error')
        self.assertIsNone(relay.status['failures']['coder']['due'])

    def test_an_orchestrator_turn_you_started_is_tried_again_once_you_are_quiet(self):
        # Seen 2026-11-09: the orchestrator carried on with its own work in a turn the human had started, the turn
        # died on a server_error, and it sat in Error for 76 minutes because only the relay's own turns were retried.
        pair, relay, directory = self.make()
        relay.status.update(open_round=1, ball='coder')
        relay.prompt('orchestrator', 'Read Instagram as well while the coder works.')
        before = time.time()
        relay.failed('orchestrator', 'server_error')
        failure = relay.status['failures']['orchestrator']
        self.assertGreaterEqual(failure['due'], before + pair.ENDED_SECONDS - 5)  # You were just talking to it.
        self.assertIn('unless you write to it first', (directory / 'relay.log').read_text())
        relay.retries()
        self.assertEqual(relay.queue['orchestrator'], [])  # Not yet.
        with mock.patch.object(pair.time, 'time', return_value=failure['due'] + 1):
            relay.retries()
        self.assertEqual(relay.queue['orchestrator'],
                         [{'kind': 'nudge', 'text': pair.RETRY_NOTE['orchestrator'].format(error='server_error')}])

    def test_your_message_takes_over_from_the_retry(self):
        pair, relay, directory = self.make()
        relay.prompt('orchestrator', 'Read Instagram as well.')
        relay.failed('orchestrator', 'server_error')
        self.assertIn('orchestrator', relay.status['failures'])
        relay.prompt('orchestrator', 'Are you there?')
        self.assertEqual(relay.status['failures'], {})

    def test_a_coder_turn_you_started_is_tried_again_only_while_it_owes_a_report(self):
        pair, relay, directory = self.make()
        relay.status.update(open_round=1, ball='coder')
        relay.prompt('coder', 'How is it going?')
        relay.failed('coder', 'overloaded')
        self.assertIn('coder', relay.status['failures'])  # It still owes its report.
        relay.status['failures'].clear()
        relay.status.update(open_round=0, ball='orchestrator')
        relay.prompt('coder', 'Quick question about the logs.')
        relay.failed('coder', 'overloaded')
        self.assertEqual(relay.status['failures'], {})  # Only talking to you: left to you.
        self.assertNotIn('coder', relay.after_you)

    def test_codex_errors_on_screen(self):
        pair, relay, directory = self.make()
        self.screen = '› do it\n■ stream disconnected before completion\n› next\n• answer\n■ You\'ve hit your usage limit.\n› '
        self.assertEqual(pair.screen_error('%1'), "You've hit your usage limit.")
        self.screen = '■ You\'ve hit your usage limit.\n› go\n■ Conversation interrupted - tell the model what to do differently.\n› '
        self.assertEqual(pair.screen_error('%1'), '')  # Only the latest "■" line counts.
        self.screen = '• All done.\n› Ask Codex to do anything'
        self.assertEqual(pair.screen_error('%1'), '')

    # interrupts, stalls, sessions
    def test_codex_interrupts(self):
        pair, relay, directory = self.make()
        sent = self.instruct(pair, relay)
        relay.prompt('coder', sent)
        relay.interrupting['coder'] = time.monotonic()
        relay.interrupted('coder')
        self.assertEqual(relay.queue['coder'][0]['text'], pair.STUCK_NOTE['coder'].format(minutes='30 minutes'))
        relay.queue['coder'].clear()
        relay.stall_time.clear()
        relay.prompt('coder', '[relay → coder]\n\ncarry on')
        relay.interrupted('coder')  # Your Esc: the turn ended; a note comes only after a quiet spell.
        self.assertEqual((relay.side['coder'], relay.queue['coder']), ('working', []))

    def test_a_coder_owing_nothing_gets_no_stall_note(self):
        pair, relay, directory = self.make()
        relay.side['coder'] = 'working'
        relay.stalled('coder', 'ended')
        self.assertEqual((relay.side['coder'], relay.queue['coder']), ('idle', []))

    def test_a_joined_agent_compacted_between_turns_is_briefed_again(self):
        pair, relay, directory = self.make(attached=('coder',))
        relay.status.update(round=2, ball='coder', open_round=2)
        relay.session_start('coder', 'compact')
        self.assertEqual(relay.queue['coder'][0]['kind'], 'setup')
        self.assertTrue(relay.status['coder_ready'])  # Until the brief goes, a reply is still a reply.
        relay.deliver()
        brief = relay.pending['coder']['text']
        self.assertTrue(brief.startswith('[relay → coder · setup · T:coder]'))
        self.assertTrue(brief.endswith(pair.SETUP_AGAIN['coder']))  # Mid-run: carry on, not "instructions come next".
        self.assertFalse(relay.status['coder_ready'])
        relay.prompt('coder', brief)
        relay.reply('coder', 'READY')
        self.assertEqual((relay.status['coder_ready'], relay.queue['orchestrator']), (True, []))  # Not a report.
        self.assertIn('has the pair brief again', (directory / 'relay.log').read_text())
        # 2026-11-29 scans: agents given the brief again often carried on instead of answering READY, and that turn
        # was thrown away. A turn that says more than READY is handled like any other.
        relay.queue['coder'] = []
        relay.session_start('coder', 'compact')
        relay.deliver()
        relay.prompt('coder', relay.pending['coder']['text'])
        relay.reply('coder', 'Carried on: round 2 is done, 9 tests pass.\nPAIR-NOTE: the disk is 90% full')
        self.assertEqual([(i['kind'], i['round'], i['text']) for i in relay.queue['orchestrator']],
                         [('report', 2, 'Carried on: round 2 is done, 9 tests pass.')])
        self.assertIn('the disk is 90% full', (directory / 'notes.md').read_text())

    def test_a_joined_agent_compacted_mid_turn_is_reminded_once(self):
        pair, relay, directory = self.make(attached=('coder',))
        relay.side['coder'] = 'working'
        relay.session_start('coder', 'compact')
        relay.side['coder'] = 'idle'
        sent = self.instruct(pair, relay)
        self.assertTrue(sent.endswith(pair.REMIND['coder']))
        relay.prompt('coder', sent)
        relay.reply('coder', 'Built the row.')
        relay.status['ball'] = 'coder'
        relay.queue['coder'].append({'kind': 'instruction', 'round': 2, 'text': 'Next.'})
        relay.deliver()
        self.assertEqual(relay.pending['coder']['text'], '[orchestrator → coder]\n\nNext.')
        launched = self.make()[1]
        launched.session_start('coder', 'compact')
        self.assertEqual(launched.status['reminders'], {})  # Its brief is its system prompt: compacting keeps it.

    def test_clear_briefs_a_joined_agent_again_and_hands_its_step_back(self):
        pair, relay, directory = self.make(attached=('coder',))
        relay.status.update(open_round=3, ball='coder', round=3)
        relay.queue['coder'].append({'kind': 'nudge', 'text': 'old note'})
        relay.session_start('coder', 'clear')
        self.assertEqual((relay.setup_sent['coder'], relay.status['coder_ready'], relay.status['open_round']), (False, False, 0))
        self.assertEqual([item['kind'] for item in relay.queue['coder']], ['setup'])
        self.assertTrue(relay.queue['coder'][0]['text'].startswith('[relay → coder · setup · T:coder]'))
        self.assertEqual(relay.queue['orchestrator'], [{'kind': 'note', 'text': pair.CLEARED_NOTE}])
        relay.session_start('orchestrator', 'resume')  # A launched agent keeps its brief in its system prompt.
        self.assertEqual(relay.queue['orchestrator'], [{'kind': 'note', 'text': pair.CLEARED_NOTE}])
        self.assertTrue(relay.status['orchestrator_ready'])
        relay.session_start('coder', 'startup')
        self.assertEqual([item['kind'] for item in relay.queue['coder']], ['setup'])

    def test_resume_tells_an_orchestrator_left_waiting_to_carry_on(self):
        pair, relay, directory = self.make()
        relay.status.update(mode='waiting', reason='stuck', ball='orchestrator', round=2)
        relay.resume()
        self.assertEqual(relay.queue['orchestrator'], [{'kind': 'nudge', 'text': pair.RESUMED_NOTE}])
        for status in ({'round': 0}, {'round': 2, 'ball': 'coder'}):
            relay = self.make()[1]
            relay.status.update({'mode': 'paused', 'reason': 'by you', 'ball': 'orchestrator', **status})
            relay.resume()
            self.assertEqual(relay.queue['orchestrator'], [])

    def test_the_first_resume_after_a_reopen_tells_both_agents(self):
        # 2026-11-29, after a power cut: the coder held the turn (round 4, waiting on GPU jobs), so on Resume neither
        # agent heard anything; their shells and jobs were gone and the human had to explain it.
        pair, relay, directory = self.make()
        relay.revived = True
        relay.status.update(mode='paused', reason='by you', ball='coder', open_round=4, round=4,
                            waits={'coder': {'since': 0, 'at': 0, 'due': 1e12, 'tasks': []}})
        relay.resume()
        coder, orchestrator = relay.queue['coder'][0]['text'], relay.queue['orchestrator'][0]['text']
        self.assertIn('the workspace closed and was reopened', coder)
        self.assertIn('carry on with round 4 and report to the orchestrator', coder)
        self.assertIn('The coder is still on round 4 and has been told the same', orchestrator)
        self.assertNotIn('coder', relay.status['waits'])  # The note takes the place of its check-in.
        relay.status.update(mode='paused')
        relay.queue = {'coder': [], 'orchestrator': []}
        relay.resume()  # Only the first Resume after the reopen.
        self.assertEqual(relay.queue, {'coder': [], 'orchestrator': []})
        # The orchestrator holding the turn: only it is told, and that its next message goes to the coder.
        relay = self.make()[1]
        relay.revived = True
        relay.status.update(mode='paused', reason='by you', ball='orchestrator', open_round=0, round=3)
        relay.resume()
        self.assertEqual(relay.queue['coder'], [])
        self.assertIn('your next message goes to the coder', relay.queue['orchestrator'][0]['text'])

    def test_a_report_still_queued_when_the_workspace_closed_comes_back_with_the_relay(self):
        # The workspace closed after the coder's report was counted but before it was typed (the box check's quiet
        # interval made that gap seconds wide): the reopened relay had an empty queue while the turn still read
        # "coder", so the orchestrator's next instruction was held for a report that never came.
        pair, relay, directory = self.make()
        relay.status.update(mode='running', ball='coder', open_round=0, round=1, reports=1)
        report = {'kind': 'report', 'round': 1, 'text': 'Done: made-up step one.'}
        relay.queue = {'orchestrator': [report], 'coder': []}
        relay.save()
        saved = json.loads((directory / 'status.json').read_text())
        (directory / 'status.json').write_text(json.dumps(dict(saved, mode='paused', reason='by you', restored=True)))
        relay = pair.Relay(directory)
        self.assertTrue(relay.revived)
        self.assertEqual(relay.queue, {'orchestrator': [report], 'coder': []})
        relay.status.update(coder_ready=True, orchestrator_ready=True)
        relay.resume()
        self.assertEqual([item['kind'] for item in relay.queue['orchestrator']], ['nudge', 'report'])
        relay.policy.delivered('orchestrator', report, False, report['text'])   # the report reaches the orchestrator
        self.assertEqual(relay.status['ball'], 'orchestrator')
        relay.instruct('Do step two.')
        self.assertEqual(relay.queue['coder'][-1]['text'], 'Do step two.')   # not held
        self.assertEqual(relay.status['held_notes'], [])

    def test_quitting_is_confirmed_by_the_pane(self):
        pair, relay, directory = self.make()
        running = ['claude']
        pair.running_agent = lambda info: running[0]
        pair.pane_info = lambda pane: {'pane_id': pane}
        relay.handle({'role': 'coder', 'hook_event_name': 'SessionEnd', 'reason': 'clear'})
        self.assertEqual(relay.leaving, {})
        relay.handle({'role': 'coder', 'hook_event_name': 'SessionEnd', 'reason': 'prompt_input_exit'})
        relay.checked = 0
        self.assertTrue(relay.panes_alive())  # Not gone yet.
        running[0] = ''
        relay.checked = 0
        self.assertFalse(relay.panes_alive())
        self.assertEqual((relay.status['mode'], relay.status['reason']), ('stopped', 'coder exited'))


class AgentControls(RelayUnit):
    """What the agents can tell the relay beyond passing messages on: wait, ask, note, redirect; and what it does
    for them: check-ins, restarts, and a status summary."""

    def stop(self, relay, role, text, **event):
        relay.handle({'role': role, 'hook_event_name': 'Stop', 'last_assistant_message': text, **event})

    def test_control_words(self):
        pair = load_pair_module()
        cases = {'All done.\nPAIR-DONE': ('done', None), 'Waiting.\nPAIR-WAIT': ('wait', None),
                 'PAIR-WAIT 50m': ('wait', 3000), '**PAIR-WAIT 1h 30m**': ('wait', 5400),
                 'PAIR-WAIT until the build ends (~20 min)': ('wait', 1200), 'Q?\n**PAIR-ASK**': ('ask', None),
                 'Stop that.\nPAIR-NOW': ('now', None), 'Need the key.\nPAIR-STUCK': ('stuck', None),
                 'PAIR-STUCK: waiting for the password': ('stuck', None), 'PAIR-DONE - all tests pass': ('done', None),
                 'PAIR-DONE is what I send at the very end': None,
                 'PAIR-WAITING for you': None, 'pair-wait': ('wait', None),  # Any case, since 2026-11-29.
                 'Use PAIR-WAIT when idle.\nThanks': None}
        for text, expected in cases.items():
            self.assertEqual(pair.marker(text), expected, text)
        self.assertEqual([pair.trivial(t) for t in ('.', '…', ' — ', '', 'ok', '1')], [True, True, True, True, False, False])
        self.assertEqual(pair.split_notes('Do X.\nPAIR-NOTE: key expires\n- **PAIR-NOTE: disk full**\nThen Y.'),
                         ('Do X.\nThen Y.', ['key expires', 'disk full']))
        self.assertEqual(pair.split_notes('No notes here.'), ('No notes here.', []))
        self.assertEqual(pair.body_of('Docs are done.\nPAIR-STUCK: the deploy needs the password'),
                         'Docs are done.\nthe deploy needs the password')  # A reason after the word is kept.

    def test_control_words_as_small_models_write_them(self):
        # 2026-11-29, Haiku tests: a full stop, a heading, an emoji, lower case, a code fence or a sign-off after
        # PAIR-DONE made the relay send the "done" message to the coder as a new instruction.
        pair = load_pair_module()
        body = 'All three files are written and the tests pass.\n\n'
        for tail in ('PAIR-DONE.', '## PAIR-DONE', '[PAIR-DONE]', 'pair-done', 'Pair-Done', 'PAIR_DONE', 'PAIR DONE',
                     '```\nPAIR-DONE\n```', 'PAIR-DONE\n\nThanks for the help!', 'PAIR-DONE ✅', '> PAIR-DONE', '- PAIR-DONE'):
            self.assertEqual(pair.marker(body + tail), ('done', None), tail)
        self.assertEqual(pair.marker(body + 'PAIR-WAIT 20m\n\nWill check back soon.'), ('wait', 1200))
        self.assertEqual(pair.marker(body + 'PAIR-SEND.'), ('send', None))
        for text in ('Plan step 3.\nPAIR-DONE when the work is complete; the relay stops.',
                     'I will end with PAIR-DONE once the checks pass.', 'Remember: PAIR-WAIT is only for your own work.',
                     'Step one.\nPAIR-DONE\nLine two.\nLine three.\nLine four.', 'PAIR-DONEZO',
                     '- PAIR-ASK after a question for the human (not the coder).',
                     'PAIR-WAIT\n' + 'Then build the next part. ' * 30):
            self.assertIsNone(pair.marker(text), text)  # Mentions, and a control word followed by real content.
        # What is pending written after the word instead of above it.
        stuck = 'All three files are written.\n\nPAIR-STUCK\nPending: the human must create `key.txt` in this folder with the real API key. I cannot run the script with the real key until it exists.'
        self.assertEqual(pair.marker(stuck), ('stuck', None))
        self.assertTrue(pair.body_of(stuck).endswith('until it exists.'))
        self.assertEqual(pair.body_of('Report.\n\n```\nPAIR-DONE\n```'), 'Report.')
        self.assertEqual(pair.body_of('Report.\n\nPAIR-DONE\n\nThanks!'), 'Report.\n\nThanks!')
        self.assertEqual(pair.body_of('All done here.\n\nPAIR-WAIT 20m\nWill check back.'), 'All done here.\n\nWill check back.')
        notes = 'Report.\n**PAIR-NOTE:** bold label\nPAIR-NOTE - a dash\npair-note: lower\n**PAIR-NOTE**: outside\nPAIR-NOTE:\nnext line\n'
        self.assertEqual(pair.split_notes(notes), ('Report.', ['bold label', 'a dash', 'lower', 'outside', 'next line']))
        self.assertEqual(pair.split_notes('Note: PAIR-NOTE: inside a sentence')[1], [])

    def test_what_the_relay_adds_to_a_message_has_its_own_header(self):
        pair, relay, directory = self.make()
        relay.status.update(footnotes=['(Relay note: the human is away.)'], held_notes=['Also check the logs.'])
        text = relay.compose('orchestrator', {'kind': 'report', 'round': 2, 'text': 'Built it.'})
        report, added = text.split('\n\n[relay → orchestrator]\n\n')
        self.assertEqual(report, '[coder → orchestrator]\n\nBuilt it.')
        self.assertTrue(added.startswith('While the coder was working, you also wrote this.'))
        self.assertIn('(Relay note: the human is away.)', added)
        note = relay.compose('orchestrator', {'kind': 'note', 'text': '(Relay note: x)'})
        self.assertEqual(note.count('[relay → orchestrator]'), 1)  # Already the relay's: no second header.

    def test_a_question_put_in_a_note_is_still_a_question(self):
        pair, relay, directory = self.make()
        relay.status.update(ball='orchestrator', round=1)
        self.stop(relay, 'orchestrator', 'Step 2: write notes.md with a placeholder title.\nPAIR-NOTE: What title should notes.md use?')
        self.assertEqual(relay.status['question']['text'], 'What title should notes.md use?')
        self.assertEqual(relay.queue['coder'][0]['text'], 'Step 2: write notes.md with a placeholder title.')
        # Seen live: the question in a note, the coder's instructions above a closing PAIR-ASK. They still go on.
        relay = self.make()[1]
        relay.status.update(ball='orchestrator', round=1)
        self.stop(relay, 'orchestrator', 'PAIR-NOTE: What title should notes.md use?\nCoder: write notes.md with a placeholder '
                                         'title.\nPAIR-ASK')
        self.assertEqual(relay.status['question']['text'], 'What title should notes.md use?')
        self.assertEqual(relay.queue['coder'][0]['text'], 'Coder: write notes.md with a placeholder title.')

    def test_a_question_the_note_answers_itself_is_not_one_for_the_human(self):
        """2026-12-08: two notes held a "?" the orchestrator answered at once, and the pair said
        Clarification requested for an hour; its answer box was as wide as the screen."""
        pair, relay, directory = self.make()
        relay.status.update(ball='orchestrator', round=1)
        self.stop(relay, 'orchestrator',
                  'PAIR-NOTE: Your question first: did moving away from the old model help? No. The small '
                  'experiment came out for the other direction.\n'
                  'PAIR-NOTE: Is it verified? Only half. Codex ran its own separate test, designed before it read mine.\n'
                  'Task 26: score the boxes.')
        self.assertIsNone(relay.status['question'])
        self.assertEqual(relay.status['notes'], 2)  # Still notes for the human, in notes.md.
        self.assertEqual(relay.queue['coder'][0]['text'], 'Task 26: score the boxes.')
        # Real questions from the scanned pairs still open one, with context after the question mark.
        for note in ('One decision for you, about disk space. Can I delete `sources/dataset-full/val.zip` (41.9 GB)? '
                     'Its images are unpacked and checked, so the zip is now a spare.',
                     'Do you want me to carry on with step 2, the GPU candidates (about 36 minutes)? Reply "go on", or '
                     'tell me what to do instead.',
                     'Two questions for the stage after that. (1) Shall I have it installed, or do we keep our own timer?'):
            self.assertTrue(pair.note_asks(note), note)
        for note in ('Is it verified? Only half.', 'Did it help? No, not on far video.', 'Does it hold? Partly: on near video.',
                     'Your point about the cause: could it be the camera? Probably not, the test repeats it.'):
            self.assertFalse(pair.note_asks(note), note)
        # The answer box wraps a long question instead of growing as wide as the screen.
        long_question = ' '.join(['word'] * 400) + '?\n\nAnd a second paragraph?'
        lines = pair.wrapped(long_question).splitlines()
        self.assertLessEqual(max(map(len, lines)), 90)
        self.assertIn('', lines)  # The paragraph break is kept.

    def test_a_wait_sends_nothing_and_the_check_in_names_the_running_work(self):
        pair, relay, directory = self.make(agents=('claude', 'codex'))
        relay.status.update(ball='orchestrator', round=1)
        relay.prompt('orchestrator', '[coder → orchestrator]\n\nDone.')
        helper = {'id': 'a1', 'type': 'subagent', 'status': 'running', 'description': 'Interview Deepesh'}
        self.stop(relay, 'orchestrator', 'My helpers are on it.\nPAIR-WAIT 50m', background_tasks=[helper])
        wait = relay.status['waits']['orchestrator']
        # 50 minutes is checked at 45, inside the hour of Claude's prompt cache.
        self.assertAlmostEqual(wait['due'] - wait['at'], 2700, delta=2)
        self.assertEqual((relay.queue, relay.status['round']), ({'orchestrator': [], 'coder': []}, 1))
        relay.checkins()
        self.assertEqual(relay.queue['orchestrator'], [])  # Not yet due.
        wait['due'] = 0
        relay.heard_human['orchestrator'] = time.monotonic()
        relay.checkins()
        self.assertEqual(relay.queue['orchestrator'], [])  # Never while the human is talking to it.
        relay.heard_human.clear()
        relay.checkins()
        text = relay.queue['orchestrator'][0]['text']
        self.assertIn('PAIR-WAIT', text)
        self.assertIn('helper "Interview Deepesh"', text)
        self.assertIsNone(wait['due'])
        # Without a time: an hour when its own background work will wake it, a quarter of an hour otherwise.
        for tasks, span in (([helper], 2700), ([], 900)):
            relay.queue['orchestrator'] = []
            self.stop(relay, 'orchestrator', 'PAIR-WAIT', background_tasks=tasks)
            wait = relay.status['waits']['orchestrator']
            self.assertAlmostEqual(wait['due'] - wait['at'], span, delta=2)

    def test_a_report_above_pair_wait_is_named_at_the_check_in(self):
        # Seen in a real pair: the coder put its whole report above "PAIR-WAIT [15:10]" and answered six check-ins with
        # "holding until you've checked", while the orchestrator never saw the report.
        pair, relay, directory = self.make()
        relay.status.update(ball='coder', open_round=1, round=1)
        relay.prompt('coder', '[orchestrator → coder]\n\nRun package N.')
        clock = time.strftime('%H:%M', time.localtime(time.time() + 600))
        self.stop(relay, 'coder', 'Package N is done: 13 of 23 linked.\n\nReady for your check.\n\nPAIR-WAIT [' + clock + ']')
        self.assertEqual(relay.queue['orchestrator'], [])  # PAIR-WAIT still sends nothing.
        wait = relay.status['waits']['coder']
        self.assertAlmostEqual(wait['due'] - wait['at'], 600, delta=61)  # The clock time is read.
        wait['due'] = 0
        relay.checkins()
        text = relay.queue['coder'][0]['text']
        self.assertIn('sends nothing, so the orchestrator has not seen what you wrote in it', text)
        self.assertIn('The orchestrator is still waiting for your report on round 1.', text)
        self.assertIn('If you are waiting for the orchestrator instead, end your turn without PAIR-WAIT', text)
        self.assertIn('Never use it to wait for the orchestrator', pair.BRIEFS['coder'])
        # Long text above PAIR-WAIT goes to the orchestrator as progress, and the wait goes on (2026-11-29 scans: as
        # the report it closed rounds while jobs still ran; left unsent, results sat unseen for hours).
        relay.queue['coder'] = []
        report = 'Package N is done.\n\n' + '| arm | linked |\n|---|---|\n| stock | 10 |\n' * 80 + '\nReady for your check.'
        self.stop(relay, 'coder', report + '\n\nPAIR-WAIT [' + clock + ']')
        sent = relay.queue['orchestrator'][-1]
        self.assertEqual(sent['kind'], 'update')
        self.assertTrue(sent['text'].startswith('(Progress on round 1, written while the coder waits'))
        self.assertTrue(sent['text'].endswith('Ready for your check.'))
        self.assertEqual(relay.status['open_round'], 1)
        wait = relay.status['waits']['coder']
        self.assertEqual(wait['above'], 'sent')
        self.assertIn('carries on first · Package N is done: 13 of 23', (directory / 'relay.log').read_text())  # Its reason, in the strip.
        wait['due'] = 0
        relay.checkins()
        self.assertIn('What you wrote above it went to the orchestrator as progress.', relay.queue['coder'][0]['text'])
        # Delivering it leaves the turn with the coder: the orchestrator's reply reaches the waiting coder.
        relay.queue['coder'] = []
        relay.deliver()
        self.assertEqual(relay.status['ball'], 'coder')
        relay.prompt('orchestrator', relay.pending['orchestrator']['text'])
        self.stop(relay, 'orchestrator', 'Checked: go on with package O.')
        self.assertEqual(relay.queue['coder'][-1].get('extra'), 'while you wait')
        self.assertEqual(relay.status['round'], 1)

    def test_pair_send_passes_on_a_reply_the_human_asked_for(self):
        # The human told both coders to send something to the orchestrator; their replies stayed with the human.
        pair, relay, directory = self.make()
        relay.status.update(ball='orchestrator', round=2)
        relay.prompt('coder', 'What is the GPU doing?')
        self.stop(relay, 'coder', 'Building engines.')
        self.assertEqual(relay.queue['orchestrator'], [])  # A plain answer to the human stays with them.
        relay.prompt('coder', 'Tell the orchestrator about the overlap.')
        self.stop(relay, 'coder', '388 of 1,500 images overlap.\nPAIR-SEND')
        sent = relay.queue['orchestrator'][-1]
        self.assertEqual((sent['kind'], sent['text']), ('update', '388 of 1,500 images overlap.'))
        # While it owes a report, what it sends at the human's request is that report.
        relay.queue['orchestrator'] = []
        relay.status.update(ball='coder', open_round=3, round=3)
        relay.prompt('coder', 'Send your report to the orchestrator now.')
        self.stop(relay, 'coder', 'Round 3 report: all done.\n\nPAIR-SEND')
        sent = relay.queue['orchestrator'][-1]
        self.assertEqual((sent['kind'], sent['round'], sent['text']), ('report', 3, 'Round 3 report: all done.'))
        self.assertEqual(relay.status['open_round'], 0)
        self.assertIn('PAIR-SEND', pair.BRIEFS['coder'])

    def test_a_pair_send_line_goes_on_whatever_the_turn_ends_with(self):
        # 2026-11-29, Haiku coder, asked by the human mid-round: it wrote a "PAIR-SEND: …" line, then PAIR-WAIT 5m.
        pair, relay, directory = self.make()
        relay.status.update(ball='coder', open_round=1, round=1)
        relay.prompt('coder', 'Please tell the orchestrator that negative temperatures must also work.')
        self.stop(relay, 'coder', 'Negative inputs already work.\nPAIR-SEND: Message from the human: negative '
                                  'temperatures must also work. Checked: -40 C prints -40 F.\nPAIR-WAIT 5m')
        sent = relay.queue['orchestrator'][-1]
        self.assertEqual(sent['kind'], 'update')
        self.assertEqual(sent['text'], 'Message from the human: negative temperatures must also work. Checked: -40 C prints -40 F.')
        self.assertEqual(relay.status['open_round'], 1)  # Its round is still open: it still owes the report.
        # Inside a report the line stays part of the report: one message, not two.
        relay.queue['orchestrator'] = []
        relay.prompt('coder', '[orchestrator → coder]\n\nCarry on.')
        self.stop(relay, 'coder', 'Round 1 done.\nPAIR-SEND: also, the human wants kelvin.')
        self.assertEqual([(i['kind'], i['text']) for i in relay.queue['orchestrator']],
                         [('report', 'Round 1 done.\n\nalso, the human wants kelvin.')])

    def test_the_orchestrators_answers_to_the_human_stay_with_them(self):
        # Talking with the orchestrator turned into work for the coder. Each answer went on as
        # the next round, or rode along while the coder worked, even a status answer or a question back to the human.
        pair, relay, directory = self.make()
        relay.status.update(ball='orchestrator', round=2)  # The coder reported round 2 and has nothing to do.
        relay.prompt('orchestrator', 'How did round 2 go?')
        self.stop(relay, 'orchestrator', 'Well: 14 tests pass. Shall we add kelvin next?')
        self.assertEqual(relay.queue['coder'], [])
        self.assertEqual((relay.status['round'], relay.status['ball']), (2, 'orchestrator'))
        self.assertIn('Orchestrator → You (not sent to the coder)', (directory / 'conversation.md').read_text())
        self.assertIn('nothing went to the coder', (directory / 'relay.log').read_text())
        relay.prompt('orchestrator', 'Yes, add a --kelvin option.')
        self.stop(relay, 'orchestrator', 'Agreed.\n\nCoder: add a --kelvin option, with a test.\n\nPAIR-SEND')
        self.assertEqual([(i['kind'], i['round'], i['text']) for i in relay.queue['coder']],
                         [('instruction', 3, 'Agreed.\n\nCoder: add a --kelvin option, with a test.')])
        self.assertNotIn('answered_human', relay.status)
        # While the coder works, a chat with the orchestrator is neither held for its report nor sent to it.
        relay.queue['coder'] = []
        relay.status['open_round'] = 3
        relay.side['coder'] = 'working'
        relay.prompt('orchestrator', 'Is it going ok?')
        self.stop(relay, 'orchestrator', 'Yes, the coder is on round 3.')
        self.assertEqual((relay.queue['coder'], relay.status['held_notes']), ([], []))
        # A PAIR-SEND: line goes on by itself (here held for the report, as the coder is busy); the rest stays.
        relay.prompt('orchestrator', 'Tell it Celsius stays the default.')
        self.stop(relay, 'orchestrator', 'Will do.\nPAIR-SEND: Keep Celsius as the default unit.')
        self.assertEqual(relay.status['held_notes'], ['Keep Celsius as the default unit.'])
        # PAIR-NOW, or a header for the coder, means the whole answer is for it.
        relay.prompt('orchestrator', 'Stop, kelvin must be the only unit.')
        self.stop(relay, 'orchestrator', 'Coder: switch to kelvin only.\nPAIR-NOW')
        self.assertEqual(relay.status['urgent']['text'], 'Coder: switch to kelvin only.')
        relay.status.update(ball='orchestrator', open_round=0, held_notes=[])
        relay.side['coder'] = 'idle'
        relay.prompt('orchestrator', 'Where were we?')
        self.stop(relay, 'orchestrator', '[orchestrator → coder]\n\nResend: build v31.')
        self.assertEqual(relay.queue['coder'][-1]['text'], 'Resend: build v31.')
        # Before the first round the human's message is the task: the reply to it goes to the coder.
        pair, relay, directory = self.make()
        relay.prompt('orchestrator', 'Build a converter.')
        self.stop(relay, 'orchestrator', 'Coder: write convert.py.')
        self.assertEqual([(i['kind'], i['round']) for i in relay.queue['coder']], [('instruction', 1)])
        brief = pair.role_brief('orchestrator', 'claude', '/p', 'Claude')
        self.assertIn('later answers stay with the human', brief)
        self.assertIn('PAIR-SEND after an answer to the human', brief)

    def test_after_a_chat_with_the_human_the_pair_carries_on_by_itself(self):
        # The pair must still run overnight, so once the human has gone quiet the
        # orchestrator hears that its answers went only to them and the coder has nothing to do.
        pair, relay, directory = self.make()
        relay.status.update(ball='orchestrator', round=2)
        relay.prompt('orchestrator', 'What next?')
        self.stop(relay, 'orchestrator', 'Kelvin, I think. I will plan it.')
        relay.heard_human['orchestrator'] = time.monotonic() - 2 * pair.ENDED_SECONDS
        relay.checkins()  # The quiet spell starts.
        self.assertTrue(relay.status['waits']['orchestrator'].get('implicit'))
        with mock.patch.object(pair.time, 'time', return_value=time.time() + pair.WAIT_DEFAULT + 5):
            relay.checkins()
        text = relay.queue['orchestrator'][0]['text']
        self.assertTrue(text.startswith('(Relay check-in: you last answered the human'), text)
        self.assertIn('went only to them', text)
        # Its reply to the check-in goes to the coder.
        relay.queue['orchestrator'] = []
        relay.prompt('orchestrator', '[relay → orchestrator]\n\n' + text)
        self.stop(relay, 'orchestrator', 'Coder: add a --kelvin option.')
        self.assertEqual(relay.queue['coder'][-1]['text'], 'Coder: add a --kelvin option.')
        self.assertNotIn('answered_human', relay.status)

    def test_writing_to_a_parked_orchestrator_runs_the_relay_again(self):
        # Parked because it needed the human, the pair stayed paused after they answered in its pane, and
        # what the orchestrator then sent the coder waited for a Resume they did not know they had to press.
        pair, relay, directory = self.make()
        relay.status.update(ball='orchestrator', round=2, stuck_pushed=True)
        relay.prompt('orchestrator', '[coder → orchestrator]\n\nDone; the key is missing.')
        self.stop(relay, 'orchestrator', 'Pending: the API key.\nPAIR-STUCK')
        self.assertEqual((relay.status['mode'], relay.status['reason']), ('waiting', 'needs you'))
        self.assertIn('Answer in its pane; the relay then runs again.', (directory / 'relay.log').read_text())
        relay.prompt('orchestrator', 'The key is in ~/key.txt now.')
        self.assertEqual(relay.status['mode'], 'running')
        self.stop(relay, 'orchestrator', 'Thanks.\n\nCoder: read the key from ~/key.txt and finish.\nPAIR-SEND')
        self.assertEqual(relay.queue['coder'][-1]['round'], 3)
        # A pause the human chose is theirs to end.
        relay.status.update(mode='paused', reason='by you', ball='orchestrator', open_round=0)
        relay.prompt('orchestrator', 'Hello?')
        self.assertEqual(relay.status['mode'], 'paused')

    def test_the_reminders_after_compacting_match_the_briefs(self):
        # 2026-11-29: the reminder a compacted agent gets still said "End with PAIR-WAIT when you have nothing to send".
        pair = load_pair_module()
        self.assertIn('PAIR-WAIT only while your own work runs', pair.REMIND['orchestrator'])
        self.assertIn('answers to the human stay with them', pair.REMIND['orchestrator'])
        self.assertIn('never to wait for the orchestrator', pair.REMIND['coder'])
        self.assertIn('PAIR-SEND:', pair.REMIND['coder'])

    def test_words_for_the_human_before_a_header_for_the_coder_stay_with_the_human(self):
        # 2026-11-29 scans: orchestrators wrote a part for the human, then "[orchestrator → coder]" and the coder's
        # part; both went to the coder (23 times in one project).
        pair, relay, directory = self.make()
        relay.status.update(ball='orchestrator', round=1)
        relay.prompt('orchestrator', '[coder → orchestrator]\n\nRound 1 done.')
        self.stop(relay, 'orchestrator', "Sam: round 1 is good; I'm sending the next job.\n\n"
                                         '**[orchestrator → coder]**\n\nNext: add a --kelvin option.')
        self.assertEqual(relay.queue['coder'][-1]['text'], 'Next: add a --kelvin option.')
        self.assertIn("round 1 is good; I'm sending", (directory / 'conversation.md').read_text())
        # In an answer to the human, the header is what sends the coder's part on.
        relay.queue['coder'] = []
        relay.status.update(ball='orchestrator', open_round=0)
        relay.prompt('orchestrator', 'Can you also make it print in kelvin?')
        self.stop(relay, 'orchestrator', 'Yes, I will ask the coder.\n\n[orchestrator → coder]\nAlso print kelvin.')
        self.assertEqual(relay.queue['coder'][-1]['text'], 'Also print kelvin.')
        # A header only quoted inside a line is not one.
        relay.queue['coder'] = []
        relay.status.update(ball='orchestrator', open_round=0)
        relay.prompt('orchestrator', 'What does it see?')
        self.stop(relay, 'orchestrator', 'Its messages open with [orchestrator → coder], then the instruction.')
        self.assertEqual(relay.queue['coder'], [])

    def test_a_note_takes_the_list_under_it(self):
        # 2026-11-29 scans: "PAIR-NOTE: the round-2 fixes are in:" reached the human ending in a colon, and its bullets
        # went to the coder as the next round.
        pair = load_pair_module()
        text, notes = pair.split_notes('PAIR-NOTE: I checked the render; the round-2 fixes are in:\n\n- intro fixed\n'
                                       '- logo sharp\n\nCoder: export it at 4K.')
        self.assertEqual(notes, ['I checked the render; the round-2 fixes are in:\n- intro fixed\n- logo sharp'])
        self.assertEqual(text, 'Coder: export it at 4K.')
        text, notes = pair.split_notes('**PAIR-NOTE:** Status at 18:05.\n- deck built\n- tests pass\nNext: build v7.')
        self.assertEqual(notes, ['Status at 18:05.\n- deck built\n- tests pass'])
        self.assertEqual(text, 'Next: build v7.')
        # A plain line under a note is still the message.
        self.assertEqual(pair.split_notes('PAIR-NOTE: disk 90% full\nRun the tests again.'),
                         ('Run the tests again.', ['disk 90% full']))
        self.assertEqual(pair.split_notes('PAIR-NOTE:\nThe disk is\n90% full.\n\nGo on.'), ('Go on.', ['The disk is 90% full.']))

    def test_a_coder_reply_for_the_orchestrator_goes_to_it(self):
        # 2026-11-29: asked to tell the orchestrator, coders wrote "**To the orchestrator: progress…**" or resent a
        # report under "[coder → orchestrator]"; both stayed with the human.
        pair, relay, directory = self.make()
        relay.status.update(ball='orchestrator', round=2)
        relay.prompt('coder', 'Tell the orchestrator how much time is left.')
        self.stop(relay, 'coder', '**To the orchestrator:** about 2 hours of training are left.')
        self.assertEqual(relay.queue['orchestrator'][-1]['kind'], 'update')
        self.assertIn('about 2 hours', relay.queue['orchestrator'][-1]['text'])
        relay.queue['orchestrator'] = []
        relay.status.update(ball='coder', open_round=3, round=3)
        relay.prompt('coder', 'Resend your report.')
        self.stop(relay, 'coder', '[coder → orchestrator]\n\nRound 3: all done.')
        self.assertEqual([(i['kind'], i['text']) for i in relay.queue['orchestrator']], [('report', 'Round 3: all done.')])
        relay.queue['orchestrator'] = []
        relay.status.update(ball='coder', open_round=4, round=4)
        relay.prompt('coder', 'Tell it the queue length.')
        self.stop(relay, 'coder', 'To the orchestrator: 3 jobs queued.\nPAIR-WAIT 20m')
        self.assertEqual([(i['kind'], i['text']) for i in relay.queue['orchestrator']], [('update', 'To the orchestrator: 3 jobs queued.')])
        self.assertEqual(relay.status['open_round'], 4)  # Still waiting on its work: the round stays open.
        # A plain answer that only mentions the orchestrator stays with the human.
        relay.queue['orchestrator'] = []
        relay.prompt('coder', 'Who reviews this?')
        self.stop(relay, 'coder', 'The orchestrator reviews it after my report.')
        self.assertEqual(relay.queue['orchestrator'], [])

    def test_waiting_on_the_other_side_is_read_from_the_wait_line(self):
        # 2026-11-29, Haiku pair: the orchestrator wrote "PAIR-ASK Should I add kelvin support next? …" (no colon), so
        # its question went to the coder as round 2; the coder then ended "PAIR-WAIT: the orchestrator's answer".
        pair, relay, directory = self.make()
        self.assertEqual(pair.marker('Done.\n\nPAIR-ASK Should I add kelvin support next? Both files pass.'), ('ask', None))
        self.assertIsNone(pair.marker('PAIR-ASK after a question for the human'))  # A mention, not a question.
        relay.status.update(ball='orchestrator', round=1)
        relay.prompt('orchestrator', '[coder → orchestrator]\n\nRound 1 done.')
        self.stop(relay, 'orchestrator', 'Checks out.\n\nPAIR-ASK Should I add kelvin support next?')
        self.assertEqual(relay.queue['coder'], [])
        self.assertIn('Should I add kelvin support next?', relay.status['question']['text'])
        # The coder waiting on the orchestrator: its turn is its report.
        relay.status.update(ball='coder', open_round=2, round=2, question=None)
        relay.prompt('coder', '[orchestrator → coder]\n\nWait for the human.')
        self.stop(relay, 'coder', "Acknowledged; nothing changed.\n\nPAIR-WAIT: the orchestrator's answer on kelvin support.")
        self.assertEqual([(i['kind'], i['text']) for i in relay.queue['orchestrator']],
                         [('report', 'Acknowledged; nothing changed.')])
        self.assertNotIn('coder', relay.status['waits'])
        # Waiting on its own work is still a wait.
        relay.queue['orchestrator'] = []
        relay.status.update(ball='coder', open_round=3, round=3)
        relay.prompt('coder', '[orchestrator → coder]\n\nTrain it.')
        self.stop(relay, 'coder', 'Training started.\n\nPAIR-WAIT 30m: the training run')
        self.assertEqual(relay.queue['orchestrator'], [])
        self.assertIn('coder', relay.status['waits'])
        # The orchestrator waiting on the human: that is a question for them.
        relay.status.update(ball='orchestrator', open_round=0, round=3)
        relay.prompt('orchestrator', '[coder → orchestrator]\n\nRound 3 done.')
        self.stop(relay, 'orchestrator', 'I need the API key to go on.\n\nPAIR-WAIT for the human to add key.txt')
        self.assertEqual(relay.status['question']['text'], 'I need the API key to go on.')

    def test_an_orchestrator_waiting_on_an_idle_coder_is_told(self):
        # 2026-11-29, Haiku: it gave the work to a helper agent of its own and waited for "the coder's report"; the
        # relay had sent the coder nothing.
        pair, relay, directory = self.make()
        relay.prompt('orchestrator', '[relay → orchestrator · setup · T:orchestrator]\n\nThe task: build it.')
        self.stop(relay, 'orchestrator', "The coder is working on the files; I'll review its report.\n\nPAIR-WAIT",
                  background_tasks=[{'type': 'subagent', 'status': 'running', 'description': 'Write wordcount and tests'}])
        note = relay.queue['orchestrator'][0]['text']
        self.assertTrue(note.startswith('(Relay note: the coder has nothing to do: the relay has not sent it anything yet.'))
        self.assertIn('a helper agent you start yourself is not the coder', note)
        relay.queue['orchestrator'] = []
        relay.prompt('orchestrator', '[relay → orchestrator]\n\n' + note)
        self.stop(relay, 'orchestrator', 'Still waiting for the coder.\nPAIR-WAIT')
        self.assertEqual(relay.queue['orchestrator'], [])  # Once.
        self.assertIn('not a helper you start', pair.BRIEFS['orchestrator'])
        self.assertIn('If you are waiting for the human, ask with PAIR-ASK', note)
        # Once the coder has had work, a wait while it idles is often right (its judges finish after its report): the
        # check-in at the time given covers it.
        relay.status.update(round=1, ball='orchestrator', open_round=0)
        relay.prompt('orchestrator', '[coder → orchestrator]\n\nDone; the judges are still running.')
        self.stop(relay, 'orchestrator', 'I will look once the judges finish.\nPAIR-WAIT')
        self.assertEqual(relay.queue['orchestrator'], [])

    def test_a_result_that_says_nothing_changed_is_not_passed_on(self):
        # 2026-11-29, Haiku coder: after its report, its background job finished and it wrote "nothing new to report",
        # which woke the orchestrator for nothing.
        pair, relay, directory = self.make()
        relay.status.update(ball='orchestrator', round=1)
        relay.prompt('coder', '<task-notification>\n<task-id>x</task-id>\n</task-notification>')
        self.stop(relay, 'coder', "The setup job finished with exit code 0. There's nothing new to report; the earlier report stands.")
        self.assertEqual(relay.queue['orchestrator'], [])
        relay.prompt('coder', '<task-notification>\n<task-id>y</task-id>\n</task-notification>')
        self.stop(relay, 'coder', 'The gate run finished: FAIL on 3 of 40 clips.')
        self.assertEqual(relay.queue['orchestrator'][-1]['kind'], 'update')

    def test_a_message_from_an_agents_own_helper_is_not_the_human(self):
        # 2026-11-29 scans: 18 of 51 "You messaged" lines in one project were the agents' own helper agents; one
        # closed the orchestrator's open question.
        pair, relay, directory = self.make()
        relay.status.update(ball='orchestrator', round=1, question={'text': 'Which language?', 'asked': time.time(),
                                                                    'noted': False, 'reminded': 0})
        relay.prompt('orchestrator', '<agent-message from="build-lead">The build passed.</agent-message>')
        self.assertIsNotNone(relay.status['question'])
        self.assertNotIn('You messaged', (directory / 'relay.log').read_text() if (directory / 'relay.log').exists() else '')

    def test_a_message_typed_mid_turn_does_not_take_over_the_relays_turn(self):
        # 2026-11-29, Haiku test: the human typed to the coder while it worked on round 1. Claude queued the message
        # but reported it at once; the round-1 report was kept from the orchestrator as an answer to the human, and
        # the answer to the human went on as the report.
        pair, relay, directory = self.make()
        transcript = directory / 'coder.jsonl'
        transcript.write_text('')
        relay.status.update(ball='coder', open_round=1, round=1)
        relay.prompt('coder', '[orchestrator → coder]\n\nFix the median test.')
        relay.prompt('coder', 'Please tell the orchestrator that empty lists must raise.',
                     {'transcript_path': str(transcript), 'prompt_id': 'p-human'})
        with transcript.open('a') as file:  # Claude writes the queued prompt only after round 1's answer.
            file.write(json.dumps({'type': 'assistant', 'message': {'content': [{'type': 'text', 'text': 'Round 1 done: 3 tests pass.'}]}}) + '\n')
            file.write(json.dumps({'type': 'user', 'promptId': 'p-human', 'promptSource': 'queued',
                                   'message': {'content': 'Please tell the orchestrator that empty lists must raise.'}}) + '\n')
        self.stop(relay, 'coder', 'Round 1 done: 3 tests pass.')
        self.assertEqual([(i['kind'], i['text']) for i in relay.queue['orchestrator']], [('report', 'Round 1 done: 3 tests pass.')])
        self.assertEqual((relay.origin['coder'], relay.side['coder']), ('you', 'working'))  # The human's turn comes next.
        self.stop(relay, 'coder', 'Already handled.\nPAIR-SEND: empty lists must raise ValueError.')
        self.assertEqual([(i['kind'], i['text']) for i in relay.queue['orchestrator']],
                         [('report', 'Round 1 done: 3 tests pass.'), ('update', 'empty lists must raise ValueError.')])
        self.assertIn('Coder → You (not forwarded)', (directory / 'conversation.md').read_text())
        # Folded into the running turn instead (the transcript shows it before that turn's answer): no extra turn.
        relay.queue['orchestrator'] = []
        relay.status.update(ball='coder', open_round=2, round=2)
        relay.prompt('coder', '[orchestrator → coder]\n\nNow the docs.')
        relay.prompt('coder', 'Use British spelling.', {'transcript_path': str(transcript), 'prompt_id': 'p-steer'})
        with transcript.open('a') as file:
            file.write(json.dumps({'type': 'user', 'promptId': 'p-steer', 'promptSource': 'queued',
                                   'message': {'content': 'Use British spelling.'}}) + '\n')
            file.write(json.dumps({'type': 'assistant', 'message': {'content': [{'type': 'text', 'text': 'Docs written, British spelling.'}]}}) + '\n')
        self.stop(relay, 'coder', 'Docs written, British spelling.')
        self.assertEqual([i['kind'] for i in relay.queue['orchestrator']], ['report'])
        self.assertEqual((relay.origin['coder'], relay.side['coder']), (None, 'idle'))
        # Stopped with Esc, then a fresh typed message: that turn and its answer are the human's.
        relay.queue['orchestrator'] = []
        relay.status.update(ball='coder', open_round=3, round=3)
        relay.prompt('coder', '[orchestrator → coder]\n\nNow the changelog.')
        relay.prompt('coder', 'u done?', {'transcript_path': str(transcript), 'prompt_id': 'p-esc'})
        with transcript.open('a') as file:
            file.write(json.dumps({'type': 'user', 'promptId': 'p-esc', 'promptSource': 'typed',
                                   'message': {'content': 'u done?'}}) + '\n')
            file.write(json.dumps({'type': 'assistant', 'message': {'content': [{'type': 'text', 'text': 'Not yet, halfway.'}]}}) + '\n')
        self.stop(relay, 'coder', 'Not yet, halfway.')
        self.assertEqual(relay.queue['orchestrator'], [])
        self.assertEqual(relay.status['open_round'], 3)  # It still owes the report on round 3.
        # Folded in the way Claude 2.1.332 writes it: a queued_command attachment, and the hook carrying the running
        # turn's own prompt id (2026-11-29, Haiku rerun).
        relay.prompt('coder', '[relay → coder]\n\n(check-in)')
        relay.side['coder'], relay.origin['coder'] = 'working', 'relay'
        relay.prompt('coder', 'Also print the key length.', {'transcript_path': str(transcript), 'prompt_id': 'p-running'})
        with transcript.open('a') as file:
            file.write(json.dumps({'type': 'user', 'promptId': 'p-running', 'promptSource': 'typed',
                                   'message': {'content': '[relay → coder]\n\n(check-in)'}}) + '\n')
            file.write(json.dumps({'type': 'attachment', 'attachment': {'type': 'queued_command',
                                   'prompt': 'Also print the key length.', 'origin': {'kind': 'human'}}}) + '\n')
            file.write(json.dumps({'type': 'assistant', 'message': {'content': [{'type': 'text', 'text': 'Changelog written; key length noted.'}]}}) + '\n')
        self.stop(relay, 'coder', 'Changelog written; key length noted.')
        self.assertEqual([(i['kind'], i['round']) for i in relay.queue['orchestrator']], [('report', 3)])

    def fold(self, relay, transcript, typed, answer):
        """The human types while the orchestrator works on the relay's message, and Claude folds it into that turn."""
        relay.prompt('orchestrator', typed, {'transcript_path': str(transcript), 'prompt_id': 'p-fold'})
        with transcript.open('a') as file:
            file.write(json.dumps({'type': 'attachment', 'attachment': {'type': 'queued_command', 'prompt': typed,
                                                                        'origin': {'kind': 'human'}}}) + '\n')
            file.write(json.dumps({'type': 'assistant', 'message': {'content': [{'type': 'text', 'text': answer}]}}) + '\n')

    def test_a_reply_mixing_an_answer_to_the_human_with_the_relays_turn_is_held(self):
        """Replay of a real pair: the human's answer went to the orchestrator; they then asked
        "what work do I give Opus?", Claude folded it into that turn, and the reply (an answer for them, a note for the
        coder, a bare PAIR-SEND) went to the coder whole as round 9."""
        pair, relay, directory = self.make()
        transcript = directory / 'orchestrator.jsonl'
        transcript.write_text('')
        relay.status.update(ball='orchestrator', round=8)
        relay.prompt('orchestrator', "[relay → orchestrator · the human's answer]\n\nThe human answered your question: limit of 32?")
        reply = ('**Give Opus these two jobs now.** Paste this into Opus: run the two plans.\n\n'
                 'For Codex: check my reading of the zone code.\n\nPAIR-SEND')
        self.fold(relay, transcript, 'So what work do I have to give Opus?', reply)
        self.stop(relay, 'orchestrator', reply, transcript_path=str(transcript))
        self.assertEqual(relay.queue['coder'], [])  # Nothing reached the coder.
        nudge = relay.queue['orchestrator'][0]
        self.assertEqual(nudge['kind'], 'nudge')
        self.assertIn('send only that part now', nudge['text'])
        log = (directory / 'conversation.md').read_text()
        self.assertIn("held: your message was folded into the relay's turn", log)
        self.assertIn('Give Opus these two jobs now', log)
        # Its next, clean reply to the relay's note goes to the coder as usual.
        relay.queue['orchestrator'].pop(0)
        relay.prompt('orchestrator', '[relay → orchestrator]\n\n' + nudge['text'])
        self.stop(relay, 'orchestrator', 'Codex: check my reading of the zone code in detection_zones.hpp.')
        self.assertEqual(relay.queue['coder'][-1]['text'], 'Codex: check my reading of the zone code in detection_zones.hpp.')
        # Explicit routes still work in a mixed turn: an addressed section, or PAIR-SEND: lines.
        relay.queue['coder'] = []
        relay.status.update(ball='orchestrator')
        relay.prompt('orchestrator', '[coder → orchestrator]\n\nDone with the zone check.')
        reply = 'Thanks, that answers you.\n\n[orchestrator → coder]\n\nNow check the 16-track limit.'
        self.fold(relay, transcript, 'any news?', reply)
        self.stop(relay, 'orchestrator', reply, transcript_path=str(transcript))
        self.assertEqual(relay.queue['coder'][-1]['text'], 'Now check the 16-track limit.')
        relay.queue['coder'] = []
        relay.status.update(ball='orchestrator')
        relay.prompt('orchestrator', '[coder → orchestrator]\n\n16 is set in the daemon.')
        reply = 'It is 16, set in the daemon.\nPAIR-SEND: also note where the 64 cap lives.'
        self.fold(relay, transcript, 'and the cap?', reply)
        self.stop(relay, 'orchestrator', reply, transcript_path=str(transcript))
        self.assertEqual(relay.queue['coder'][-1]['text'], 'also note where the 64 cap lives.')
        self.assertFalse(any(i['kind'] == 'nudge' for i in relay.queue['orchestrator']))

    def test_another_agent_inside_a_members_pane_is_reported_once(self):
        """2026-12-09: the coder started its own Claude window from inside its pane; its hooks wrote a marker."""
        pair, relay, directory = self.make()
        (directory / 'foreign-coder-4242.json').write_text(json.dumps(
            {'pid': 4242, 'role': 'coder', 'time': time.time(), 'command': 'claude --model opus The owner assigns both jobs'}))
        relay.foreign_check()
        relay.foreign_check()
        notes = [i for i in relay.queue['orchestrator'] if i['kind'] == 'note']
        self.assertEqual(len(notes), 1)
        self.assertIn("another agent was started inside the coder's pane.", notes[0]['text'])
        self.assertNotIn('The owner assigns', notes[0]['text'])   # its command is the human's to read, never an agent's
        conversation = (directory / 'conversation.md').read_text()
        self.assertIn('another agent inside the coder', conversation)
        self.assertIn('The owner assigns both jobs', conversation)

    def test_an_agent_that_keeps_waiting_with_nothing_running_is_brought_to_the_humans_attention(self):
        # 2026-11-29, Haiku orchestrator: "nothing can move until you create key.txt", then PAIR-WAIT 50m, which
        # reaches nobody; it answered the check-in with another PAIR-WAIT.
        pair, relay, directory = self.make()
        relay.status.update(ball='orchestrator', round=1)
        relay.prompt('orchestrator', '[coder → orchestrator]\n\nkey.txt is still missing.')
        self.stop(relay, 'orchestrator', 'Nothing can move until you create key.txt.\nPAIR-WAIT 50m')
        for _check_in in range(2):
            relay.status['waits']['orchestrator']['due'] = 0
            relay.checkins()
            note = relay.queue['orchestrator'].pop(0)['text']
            self.assertIn('If you are waiting for the human, ask with PAIR-ASK', note)
            relay.prompt('orchestrator', '[relay → orchestrator]\n\n' + note)
            self.stop(relay, 'orchestrator', 'Still waiting for the key.\nPAIR-WAIT 50m')
        self.assertEqual(len([n for n in self.notified if 'may be stuck waiting' in n[0]]), 1)
        self.assertIn('keeps answering check-ins with PAIR-WAIT', (directory / 'relay.log').read_text())
        # Real background work running: no alert.
        self.notified.clear()
        helper = {'id': 'b1', 'type': 'local_bash', 'status': 'running', 'description': 'Train the model'}
        relay.status['waits'].clear()
        self.stop(relay, 'orchestrator', 'Training.\nPAIR-WAIT 50m', background_tasks=[helper])
        for _check_in in range(3):
            relay.status['waits']['orchestrator']['due'] = 0
            relay.checkins()
            relay.prompt('orchestrator', '[relay → orchestrator]\n\n' + relay.queue['orchestrator'].pop(0)['text'])
            self.stop(relay, 'orchestrator', 'Still training.\nPAIR-WAIT 50m', background_tasks=[helper])
        self.assertEqual(self.notified, [])

    def test_a_message_that_missed_the_waiting_coder_goes_back_with_its_report(self):
        # 2026-11-29, Haiku: a "while you wait" instruction was still queued when the coder reported, was delivered
        # after the report anyway, and the orchestrator sent it again as the next round.
        pair, relay, directory = self.make()
        relay.status.update(ball='coder', open_round=1, round=1)
        relay.prompt('coder', '[orchestrator → coder]\n\nBuild it.')
        self.stop(relay, 'coder', 'Tests running.\nPAIR-WAIT 5m')
        self.busy = True  # It is busy again, so the message waits in the queue.
        relay.side['coder'] = 'busy'
        relay.prompt('orchestrator', 'Also add a --kelvin option.')
        self.stop(relay, 'orchestrator', 'Add a --kelvin option.\nPAIR-SEND')
        self.assertEqual(relay.queue['coder'][-1].get('extra'), 'while you wait')
        relay.prompt('coder', '[relay → coder]\n\n(check-in)')
        self.stop(relay, 'coder', 'Both files built; 14 tests pass.')
        self.assertFalse(any(item.get('extra') == 'while you wait' for item in relay.queue['coder']))
        report = relay.queue['orchestrator'][-1]
        self.assertEqual(report['kind'], 'report')
        self.assertIn('Add a --kelvin option.', relay.compose('orchestrator', report))  # Handed back, marked unsent.

    def test_a_lone_dot_is_not_passed_on_by_either_agent(self):
        pair, relay, directory = self.make()
        relay.status.update(ball='orchestrator', round=1)
        relay.prompt('orchestrator', '[coder → orchestrator]\n\nDone.')
        self.stop(relay, 'orchestrator', '.')
        self.assertEqual(relay.queue['coder'], [])
        self.assertIn('orchestrator', relay.status['waits'])
        relay.status.update(ball='coder', open_round=2, round=2)
        relay.prompt('coder', '[orchestrator → coder]\n\nThanks.')
        self.stop(relay, 'coder', '.')
        self.assertEqual((relay.queue['orchestrator'], relay.status['ball'], relay.status['open_round']), ([], 'orchestrator', 0))
        # The orchestrator hears of it with its next message: here the check-in when nothing else happens.
        relay.status['waits'].clear()
        relay.checkins()
        relay.status['waits']['orchestrator']['due'] = 0
        relay.checkins()
        text = relay.queue['orchestrator'][0]['text']
        self.assertIn('Relay check-in', text)
        self.assertIn('answered round 2 with only "."', text)
        self.assertEqual(relay.status['footnotes'], [])

    def test_a_dot_with_held_messages_sends_them_back(self):
        pair, relay, directory = self.make()
        relay.status.update(ball='coder', open_round=3, round=3, held_notes=['Also check the logs.'])
        relay.prompt('coder', '[orchestrator → coder]\n\nThanks.')
        self.stop(relay, 'coder', '.')
        self.assertEqual(relay.queue['orchestrator'][0]['kind'], 'note')
        self.assertIn('Also check the logs.', relay.compose('orchestrator', relay.queue['orchestrator'][0]))

    def test_an_idle_agent_the_pair_waits_on_is_checked_in_on_then_paused(self):
        pair, relay, directory = self.make()
        relay.status.update(ball='orchestrator', round=2)
        for count in range(4):
            relay.checkins()  # Starts the quiet clock.
            relay.status['waits']['orchestrator']['due'] = 0
            relay.checkins()
            if count < 3:
                self.assertIn('nothing has happened since', relay.queue['orchestrator'].pop()['text'])
                relay.prompt('orchestrator', '[relay → orchestrator]\n\n(Relay check-in…)')
                self.stop(relay, 'orchestrator', '')
        self.assertEqual((relay.status['mode'], relay.status['reason']), ('waiting', 'stalled'))
        # A coder owing a report is looked in on the same way; one owing nothing is left alone.
        pair, relay, directory = self.make()
        relay.status.update(ball='coder', open_round=4, round=4)
        relay.checkins()
        relay.status['waits']['coder']['due'] = 0
        relay.checkins()
        self.assertIn('report on round 4', relay.queue['coder'][0]['text'])
        relay = self.make()[1]
        relay.status.update(ball='coder', open_round=0, round=4)
        relay.checkins()
        self.assertEqual(relay.status['waits'], {})

    def test_a_message_reaches_a_waiting_coder_at_once(self):
        pair, relay, directory = self.make()
        relay.status.update(ball='coder', open_round=2, round=2)
        relay.prompt('coder', '[orchestrator → coder]\n\nBuild it.')
        self.stop(relay, 'coder', 'The build runs in the background.\nPAIR-WAIT 20m')
        self.assertEqual(relay.queue['orchestrator'], [])
        self.assertEqual(relay.status['open_round'], 2)
        relay.prompt('orchestrator', '<task-notification>\n<task-id>x</task-id>\n</task-notification>')
        self.stop(relay, 'orchestrator', 'Also add a README while it builds.')
        item = relay.queue['coder'][0]
        self.assertEqual((item['kind'], item['round'], item['extra']), ('instruction', 2, 'while you wait'))
        self.assertTrue(relay.compose('coder', item).startswith('[orchestrator → coder · while you wait]\n\n'))
        self.assertEqual(relay.status['held_notes'], [])

    def test_pair_now_goes_to_a_busy_coder_and_back_if_it_finished_first(self):
        pair, relay, directory = self.make()
        relay.status.update(ball='coder', open_round=5, round=5)
        relay.prompt('coder', '[orchestrator → coder]\n\nRefactor the parser.')
        relay.prompt('orchestrator', '<task-notification>\n<task-id>x</task-id>\n</task-notification>')
        self.stop(relay, 'orchestrator', 'Stop: the parser moved to v2.\nPAIR-NOW')
        files = list((directory / 'urgent' / 'coder').glob('*.md'))
        self.assertEqual(len(files), 1)
        self.assertTrue(files[0].read_text().startswith('[orchestrator → coder · round 5 · urgent]\n\nStop: the parser moved to v2.'))
        relay.urgent_unread()
        self.assertEqual(len(list((directory / 'urgent' / 'coder').glob('*.md'))), 1)  # Still working: it waits.
        self.assertEqual(pair.take_urgent(directory, 'coder')[:40], files[0].with_suffix('.read').read_text()[:40])
        relay.handle({'role': 'coder', 'hook_event_name': 'UrgentRead'})
        self.assertIsNone(relay.status['urgent'])
        self.assertEqual(relay.status['relayed']['orchestrator'], 1)
        # The second one arrives too late: the coder reports first, so it goes back with the report.
        relay.prompt('orchestrator', '<task-notification>\n<task-id>y</task-id>\n</task-notification>')
        self.stop(relay, 'orchestrator', 'Also rename it.\nPAIR-NOW')
        self.stop(relay, 'coder', 'Refactored; tests pass.')
        relay.urgent_unread()
        self.assertIn('You ended this with PAIR-NOW, but the coder finished round 5', relay.status['held_notes'][0])
        self.assertIn('Also rename it.', relay.compose('orchestrator', relay.queue['orchestrator'][0]))

    def test_a_question_is_noted_once_reminded_and_answered(self):
        pair, relay, directory = self.make()
        relay.status.update(ball='orchestrator', round=1)
        relay.prompt('orchestrator', '[coder → orchestrator]\n\nDone.')
        self.stop(relay, 'orchestrator', 'English or Hindi for the report?\nPAIR-ASK')
        self.assertEqual(relay.queue['coder'], [])
        self.assertEqual(relay.status['question']['text'], 'English or Hindi for the report?')
        self.assertIn('has a question', self.notified[-1][0])
        relay.checkins()
        self.assertEqual(relay.status['waits'], {})  # An open question is not a stall.
        relay.status['question']['asked'] -= 1801
        relay.questions()
        relay.questions()
        notes = [item['text'] for item in relay.queue['orchestrator']]
        self.assertEqual(len(notes), 1)
        self.assertIn('most likely cannot answer', notes[0])
        self.assertIn('Answer it yourself', notes[0])
        self.assertIn('Leave actions requiring permission until the human approves them.', notes[0])
        self.assertNotIn('pushing code', notes[0])   # a closed list read as leave for the rest (decision: relay-texts-v4-0-4)
        relay.status['question']['asked'] -= 1800
        relay.questions()
        self.assertIn('still waiting for your answer', self.notified[-1][0])
        relay.queue['orchestrator'] = []
        pair.send_control(directory, 'answer', text='English, please.')
        relay.control()
        self.assertIsNone(relay.status['question'])
        item = relay.queue['orchestrator'][0]
        self.assertEqual(relay.compose('orchestrator', item),
                         "[relay → orchestrator · the human's answer]\n\nThe human answered your question:\n\nEnglish, please.")
        # Typing in its pane answers too.
        self.stop(relay, 'orchestrator', 'Another one?\nPAIR-ASK')
        relay.prompt('orchestrator', 'Hindi.')
        self.assertIsNone(relay.status['question'])

    def test_a_copied_header_after_a_note_is_dropped(self):
        pair, relay, directory = self.make()
        relay.status.update(ball='orchestrator', round=1)
        relay.prompt('orchestrator', 'Where were we?')
        self.stop(relay, 'orchestrator', 'PAIR-NOTE: Thanks for telling me.\n[orchestrator → coder] Resend: build v31.')
        self.assertEqual(relay.queue['coder'][0]['text'], 'Resend: build v31.')

    def test_notes_go_to_the_human_only(self):
        pair, relay, directory = self.make()
        relay.status.update(ball='coder', open_round=1, round=1)
        relay.prompt('coder', '[orchestrator → coder]\n\nBuild it.')
        self.stop(relay, 'coder', 'Built it.\nPAIR-NOTE: the disk is 90% full')
        self.assertEqual(relay.queue['orchestrator'][0]['text'], 'Built it.')
        self.assertIn('Coder: the disk is 90% full', (directory / 'notes.md').read_text())
        self.assertEqual(relay.status['notes'], 1)

    def test_the_agents_own_check_ins_are_not_the_human(self):
        pair, relay, directory = self.make(agents=('codex', 'claude'))
        relay.status.update(ball='coder', open_round=1, round=1)
        relay.prompt('coder', '[orchestrator → coder]\n\nBuild it.')
        cron = {'id': 'c1', 'schedule': '7 * * * *', 'recurring': False, 'prompt': 'Check the build log.'}
        self.stop(relay, 'coder', 'PAIR-WAIT', session_crons=[cron])
        relay.prompt('coder', 'Check the build log.')
        self.stop(relay, 'coder', 'The build passed.')
        self.assertEqual(relay.queue['orchestrator'][0]['text'], 'The build passed.')
        self.assertNotIn('You messaged', (directory / 'relay.log').read_text())
        # One the relay could not match is decided by Claude's transcript at the turn's end.
        transcript = directory / 'transcript.jsonl'
        for origin, forwarded in (('scheduled', True), ('human', False)):
            relay.queue['orchestrator'] = []
            relay.status.update(ball='coder', open_round=2)
            transcript.write_text(json.dumps({'type': 'user', 'promptId': 'p-' + origin, 'turnOrigin': origin,
                                              'message': {'role': 'user', 'content': 'look at it'}}) + '\n')
            relay.handle({'role': 'coder', 'hook_event_name': 'UserPromptSubmit', 'prompt': 'look at it',
                          'prompt_id': 'p-' + origin, 'transcript_path': str(transcript)})
            self.stop(relay, 'coder', 'Looked: fine.')
            self.assertEqual(bool(relay.queue['orchestrator']), forwarded, origin)

    def test_a_fresh_brief_reminds_a_waiting_agent(self):
        pair, relay, directory = self.make(attached=('coder',))
        relay.status.update(ball='coder', open_round=4, round=4)
        relay.prompt('coder', '[orchestrator → coder]\n\nBuild it.')
        self.stop(relay, 'coder', 'PAIR-WAIT 30m')
        relay.session_start('coder', 'compact')
        setup = relay.queue['coder'][0]['text']
        self.assertIn('you ended a turn with PAIR-WAIT', setup)
        self.assertIn('report on round 4', setup)
        relay.queue['coder'].pop(0)
        relay.status['coder_ready'] = False
        relay.prompt('coder', '[relay → coder · setup]\n\nbrief')
        self.stop(relay, 'coder', 'READY')
        self.assertEqual(relay.queue['coder'], [])  # Still waiting on its build: no nudge.
        relay.status['waits'].clear()
        relay.session_start('coder', 'compact')
        relay.queue['coder'].pop(0)
        relay.status['coder_ready'] = False
        relay.prompt('coder', '[relay → coder · setup]\n\nbrief')
        self.stop(relay, 'coder', 'READY')
        self.assertEqual(relay.queue['coder'], [{'kind': 'nudge', 'text': pair.BRIEFED_NOTE['coder']}])

    def test_a_guard_pause_says_what_is_held_and_reminds_you(self):
        pair, relay, directory = self.make()
        relay.status.update(mode='waiting', reason='no progress', ball='coder', open_round=0, round=20)
        relay.queue['orchestrator'] = [{'kind': 'report', 'round': 20, 'text': '.'}]
        relay.prompt('orchestrator', '<task-notification>\n<task-id>x</task-id>\n</task-notification>')
        self.stop(relay, 'orchestrator', 'The art lead finished the Deepesh interview.')
        log = (directory / 'relay.log').read_text()
        self.assertIn('the coder finished round 20, but the relay is waiting (no progress)', log)
        self.assertNotIn('still on round', log)
        relay.status['alerted'] = {'at': time.time() - 1801, 'count': 1}
        relay.pause_reminder()
        self.assertIn('2 messages waiting', self.notified[-1][0])
        count = len(self.notified)
        relay.pause_reminder()
        self.assertEqual(len(self.notified), count)  # Not again until more pile up and half an hour passes.

    def test_a_crash_restarts_the_agent_on_its_conversation(self):
        pair, relay, directory = self.make()
        relay.status.update(ball='coder', open_round=3, round=3)
        relay.handle({'role': 'coder', 'hook_event_name': 'SessionStart', 'session_id': 'sess-1', 'source': 'startup'})
        relay.side['coder'] = 'working'
        pair.memory_available = lambda: 8 * 1024 ** 3
        relay.handle({'role': 'coder', 'hook_event_name': 'Exited', 'returncode': -9})
        respawn = [args for args, _ in self.calls if args[0] == 'respawn-pane']
        self.assertEqual(len(respawn), 1)
        self.assertIn('--resume sess-1', respawn[0][-1])
        self.assertEqual(relay.side['coder'], 'starting')
        self.assertEqual(relay.queue['coder'], [{'kind': 'nudge', 'text': pair.RESTARTED_NOTE['coder']}])
        relay.session_start('coder', 'resume')  # Its own restart, not a switch to another conversation.
        self.assertEqual((relay.side['coder'], relay.status['open_round']), ('idle', 3))
        for _ in range(2):
            relay.handle({'role': 'coder', 'hook_event_name': 'Exited', 'returncode': 1})
        self.assertEqual(relay.status['mode'], 'running')
        relay.handle({'role': 'coder', 'hook_event_name': 'Exited', 'returncode': 1})
        self.assertEqual((relay.status['mode'], relay.status['reason']), ('stopped', 'coder crashed'))
        # Quitting is not a crash; low memory delays the restart.
        relay = self.make()[1]
        relay.leaving['coder'] = time.monotonic()
        relay.handle({'role': 'coder', 'hook_event_name': 'Exited', 'returncode': 130})
        self.assertEqual(relay.status['reason'], 'coder exited')
        pair, relay, directory = self.make()
        relay.status['sessions']['coder'] = 'sess-2'
        pair.memory_available = lambda: 100 * 1024 ** 2
        self.calls.clear()
        relay.handle({'role': 'coder', 'hook_event_name': 'Exited', 'returncode': -9})
        self.assertIn('coder', relay.restart_due)
        self.assertEqual([a for a, _ in self.calls if a[0] == 'respawn-pane'], [])
        pair.memory_available = lambda: 8 * 1024 ** 3
        relay.restart_due['coder'] = (0,) + relay.restart_due['coder'][1:]
        relay.restarts()
        self.assertEqual(len([a for a, _ in self.calls if a[0] == 'respawn-pane']), 1)

    def test_a_restarted_codex_that_reports_its_start_late_keeps_its_step(self):
        pair, relay, directory = self.make(agents=('claude', 'codex'))
        relay.status.update(ball='coder', open_round=1, round=1)
        relay.status['sessions']['coder'] = 'thread-1'
        relay.side['coder'] = 'working'
        pair.memory_available = lambda: 8 * 1024 ** 3
        relay.handle({'role': 'coder', 'hook_event_name': 'Exited', 'returncode': -9})
        relay.restarting['coder'] -= 31  # Codex says nothing until its first message arrives.
        relay.restarts()
        self.assertEqual(relay.side['coder'], 'idle')
        relay.deliver()
        self.assertEqual(relay.side['coder'], 'delivering')
        relay.session_start('coder', 'resume')  # Only now, with the restart note.
        self.assertEqual((relay.status['open_round'], relay.side['coder']), (1, 'delivering'))
        self.assertNotIn('switched to another conversation', (directory / 'relay.log').read_text())
        self.assertEqual(relay.queue['orchestrator'], [])

    def test_the_question_line_is_the_one_that_asks(self):
        pair = load_pair_module()
        self.assertEqual(pair.question_line('Round 1 is done: files ok.\n\nShould I add a second file?\nOr finish?'),
                         'Should I add a second file? Or finish?')
        self.assertEqual(pair.question_line('Round 1 is done.\nTell me which colour to use.'),
                         'Round 1 is done. Tell me which colour to use.')

    def test_stuck_is_questioned_once_then_pauses_for_you(self):
        pair, relay, directory = self.make()
        relay.status.update(ball='orchestrator', round=3)
        relay.prompt('orchestrator', '[coder → orchestrator]\n\nDone.')
        self.stop(relay, 'orchestrator', 'I need the API key to go on.\nPAIR-STUCK')
        note = relay.queue['orchestrator'].pop(0)['text']
        self.assertIn('make sure nothing is left', note)
        self.assertIn('the relay then pauses', note)
        self.assertEqual(relay.status['mode'], 'running')
        relay.prompt('orchestrator', '[relay → orchestrator]\n\n' + note)
        self.stop(relay, 'orchestrator', 'Still blocked: the key.\nPAIR-STUCK')
        self.assertEqual((relay.status['mode'], relay.status['reason']), ('waiting', 'needs you'))
        self.assertIn('Pending: Still blocked: the key.', (directory / 'notes.md').read_text())
        self.assertEqual(relay.queue['coder'], [])

    def test_with_the_shutdown_chosen_a_stuck_pair_stops_so_the_pc_can_go_off(self):
        pair, relay, directory = self.make()
        relay.status.update(ball='orchestrator', round=3, shutdown=True)
        relay.prompt('orchestrator', '[coder → orchestrator]\n\nDone.')
        self.stop(relay, 'orchestrator', 'I need the API key.\nPAIR-STUCK')
        self.assertIn('the PC shuts down', relay.queue['orchestrator'].pop(0)['text'])
        self.stop(relay, 'orchestrator', 'Carried on with the docs; the deploy still needs the key.\nPAIR-STUCK')
        self.assertEqual((relay.status['mode'], relay.status['reason']), ('stopped', 'parked'))
        # Carrying on in between earns a fresh "make sure" next time.
        relay = self.make()[1]
        relay.status.update(ball='orchestrator', round=3)
        self.stop(relay, 'orchestrator', 'Blocked.\nPAIR-STUCK')
        self.stop(relay, 'orchestrator', 'Found a way round it: step 4.')
        relay.status['ball'] = 'orchestrator'
        relay.queue = {'orchestrator': [], 'coder': []}
        self.stop(relay, 'orchestrator', 'Blocked again.\nPAIR-STUCK')
        self.assertIn('make sure', relay.queue['orchestrator'][0]['text'])

    def test_with_the_shutdown_chosen_a_pair_left_waiting_parks(self):
        pair, relay, directory = self.make()
        relay.status.update(shutdown=True, mode='waiting', reason='no progress')
        relay.away()
        self.assertEqual(relay.status['mode'], 'waiting')  # Not yet: fifteen minutes first.
        relay.status['paused_at'] -= 901
        relay.away()
        self.assertEqual((relay.status['mode'], relay.status['reason']), ('stopped', 'parked'))
        relay = self.make()[1]
        relay.status.update(shutdown=True, mode='paused', reason='by you', paused_at=0)
        relay.away()
        self.assertEqual(relay.status['mode'], 'paused')  # Your own pause is left alone.
        relay = self.make()[1]
        relay.status.update(shutdown=True)
        relay.status['failures']['coder'] = {'count': 6, 'error': 'rate_limit', 'since': time.time() - 5 * 3600 - 1}
        relay.away()
        self.assertEqual(relay.status['reason'], 'parked')
        relay = self.make()[1]
        relay.status['failures']['coder'] = {'count': 6, 'error': 'rate_limit', 'since': 0}
        relay.away()
        self.assertEqual(relay.status['mode'], 'running')  # Without the shutdown it keeps trying.

    def test_choosing_the_shutdown_tells_the_orchestrator_the_human_is_away(self):
        pair, relay, directory = self.make()
        pair.send_control(directory, 'shutdown-on')
        relay.control()
        self.assertIn(pair.AWAY_NOTE, relay.status['footnotes'])
        self.assertIn('rather than stopping to ask', pair.AWAY_NOTE)
        pair.send_control(directory, 'shutdown-off')
        relay.control()
        self.assertNotIn(pair.AWAY_NOTE, relay.status['footnotes'])
        # On for every pair: a pair that starts then hears it with its first report.
        pair.set_shutdown(True)
        (directory / 'status.json').unlink(missing_ok=True)
        self.assertIn(pair.AWAY_NOTE, pair.Relay(directory).status['footnotes'])
        pair.set_shutdown(False)
        # A wait with nothing running, when the human is away, is pointed at PAIR-STUCK.
        relay.status.update(shutdown=True, ball='orchestrator', round=2)
        relay.waiting('orchestrator', None, 'PAIR-WAIT')
        relay.status['waits']['orchestrator']['due'] = 0
        relay.checkins()
        self.assertIn('end with PAIR-STUCK instead', relay.queue['orchestrator'][0]['text'])

    def test_the_shutdown_is_one_choice_for_every_pair(self):
        # Switched on or off in one pair, it is on or off in all, and a new pair inherits it.
        self.shared_state = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.shared_state, ignore_errors=True)
        pair, first, first_dir = self.make()
        pair, second, second_dir = self.make()
        pair.send_control(first_dir, 'shutdown-on')
        first.control()
        self.assertTrue(pair.shutdown_plan()['on'])
        self.assertTrue(first.status['shutdown'])
        second.sync_shutdown()
        self.assertTrue(second.status['shutdown'])
        self.assertIn(pair.AWAY_NOTE, second.status['footnotes'])
        self.assertIn('chosen in another pair', (second_dir / 'relay.log').read_text())
        third = pair.Relay(self.make()[2])
        self.assertTrue(third.status['shutdown'])  # A new pair starts with it.
        # Off in the second: off in the first too; an away note not yet sent is simply taken back.
        pair.send_control(second_dir, 'shutdown-off')
        second.control()
        first.sync_shutdown()
        self.assertFalse(first.status['shutdown'])
        self.assertNotIn(pair.AWAY_NOTE, first.status['footnotes'])
        self.assertNotIn(pair.BACK_NOTE, first.status['footnotes'])
        # One already sent is followed by a note that the PC stays on.
        pair.set_shutdown(True)
        first.sync_shutdown()
        first.status.update(footnotes=[], round=2)
        pair.set_shutdown(False)
        first.sync_shutdown()
        self.assertEqual(first.status['footnotes'], [pair.BACK_NOTE])
        # A choice made before the PC last started is void: last night's never reaches the morning's pairs.
        pair.set_shutdown(True)
        plan = json.loads((pair.STATE / 'shutdown.json').read_text())
        plan['since'] = pair.boot_time() - 60
        (pair.STATE / 'shutdown.json').write_text(json.dumps(plan))
        self.assertFalse(pair.shutdown_plan()['on'])
        self.assertIn('once every pair is done', pair.WHEN_DONE[1])

    def test_a_quiet_pair_is_asked_once_then_stops(self):
        # With the shutdown on, a pair where nothing happened for 45 minutes (no PAIR-WAIT) is
        # asked whether it is stuck; nothing for 15 minutes more, and it stops, so it does not keep the PC on.
        pair, relay, directory = self.make()
        pair.set_shutdown(True)
        relay.sync_shutdown()
        relay.status.update(ball='coder', open_round=2, round=2)
        relay.started -= 3 * 3600
        quiet = {'seconds': 30 * 60}
        relay.quiet_for = lambda role: quiet['seconds']
        relay.stuck_check()
        self.assertEqual(relay.queue['coder'], [])  # Thirty minutes: not yet.
        quiet['seconds'] = 46 * 60
        relay.stuck_check()
        note = relay.queue['coder'].pop(0)['text']
        self.assertTrue(note.startswith('(Relay check-in: nothing has happened in this pair for 46 minutes'), note)
        self.assertIn('report on round 2 to the orchestrator', note)
        asked = relay.status['stuck_asked']
        relay.stuck_check()
        self.assertEqual(relay.queue['coder'], [])  # Asked once.
        quiet['seconds'] = 62 * 60
        with mock.patch.object(pair.time, 'time', return_value=asked + 16 * 60):
            relay.stuck_check()
        self.assertEqual((relay.status['mode'], relay.status['reason']), ('stopped', 'parked'))
        # An answer clears the question; a PAIR-WAIT with its time still to come is not quiet.
        pair, relay, directory = self.make()
        pair.set_shutdown(True)
        relay.sync_shutdown()
        relay.started -= 3 * 3600
        relay.quiet_for = lambda role: quiet['seconds']
        quiet['seconds'] = 46 * 60
        relay.stuck_check()
        relay.queue['orchestrator'] = []
        quiet['seconds'] = 5  # It answered a minute after the question.
        with mock.patch.object(pair.time, 'time', return_value=relay.status['stuck_asked'] + 60):
            relay.stuck_check()
        self.assertNotIn('stuck_asked', relay.status)
        quiet['seconds'] = 46 * 60
        relay.status['waits']['coder'] = {'since': 0, 'at': 0, 'due': time.time() + 600, 'tasks': []}
        relay.stuck_check()
        self.assertEqual(relay.queue['orchestrator'], [])
        # Without the shutdown nothing changes.
        pair.set_shutdown(False)
        relay.sync_shutdown()
        relay.status['waits'].clear()
        relay.stuck_check()
        self.assertEqual(relay.queue['orchestrator'], [])

    def test_a_job_belongs_to_the_pair_whose_pane_started_it(self):
        """2026-12-09: two pairs in one folder; a job started from pair 2's pane is never offered to pair 1."""
        pair, relay, directory = self.make()
        relay.config['panes'] = {'orchestrator': '%11', 'coder': '%12'}
        jobs = [{'pid': 1, 'cwd': str(directory), 'pane': '%12', 'tmux': ''},   # this pair's coder
                {'pid': 2, 'cwd': str(directory), 'pane': '%31', 'tmux': ''},   # the other pair, same folder
                {'pid': 3, 'cwd': str(directory)},                               # an old claim: by folder, as before
                {'pid': 4, 'cwd': '/elsewhere'}]
        with mock.patch.object(pair, 'budget_jobs', return_value=jobs):
            self.assertEqual([j['pid'] for j in relay.pair_jobs()], [1, 3])

    def test_pair_done_with_jobs_still_running_asks_once(self):
        # Agents forget a job started through agent-budget, or one that is done never exits,
        # and it keeps the PC on. At PAIR-DONE the orchestrator is asked once; the goodbye note names the job too.
        pair, relay, directory = self.make()
        job = subprocess.Popen(['sleep', '60'], cwd=directory)
        self.addCleanup(job.kill)
        start = pair.process_table()[job.pid][1]
        pair.CLAIMS.mkdir(parents=True, exist_ok=True)
        (pair.CLAIMS / f'claude-coder-{job.pid}.claim').write_text(json.dumps(
            {'agent': 'claude-coder', 'pid': job.pid, 'start': start, 'cwd': str(directory),
             'started': '2026-11-29 22:22:05', 'what': 'Train the model'}))
        pair.set_shutdown(True)
        relay.sync_shutdown()
        relay.status.update(ball='orchestrator', round=3)
        relay.prompt('orchestrator', '[coder → orchestrator]\n\nRound 3 done.')
        self.stop(relay, 'orchestrator', 'All done.\nPAIR-DONE')
        self.assertEqual(relay.status['mode'], 'running')
        note = relay.queue['orchestrator'].pop(0)['text']
        # An old claim names no pane: the agent reads only a count, and that the job is the human's to judge; its
        # description and PID stay with the human (decision: relay-texts-v4-0-4).
        self.assertIn('1 in this folder whose owner is unknown', note)
        self.assertIn('Stop only your own confirmed obsolete job', note)
        self.assertNotIn('Train the model', note)
        self.assertNotIn(str(job.pid), note)
        self.stop(relay, 'orchestrator', 'It must finish; leaving it.\nPAIR-DONE')
        self.assertEqual((relay.status['mode'], relay.status['reason']), ('stopped', 'done'))
        relay.farewell()
        goodbye = (directory / 'conversation.md').read_text().split('relay off')[-1]
        self.assertIn('Agent-budget still lists jobs for this relay: 1 in this folder whose owner is unknown', goodbye)
        self.assertNotIn('Train the model', goodbye)
        # A job somewhere else, or no shutdown: PAIR-DONE is final at once.
        pair, relay, directory = self.make()
        relay.status.update(ball='orchestrator', round=1)
        self.stop(relay, 'orchestrator', 'All done.\nPAIR-DONE')
        self.assertEqual(relay.status['mode'], 'stopped')

    def test_a_job_keeps_the_pc_on_only_while_it_works(self):
        pair, relay, directory = self.make(AGENT_PAIR_TIME_SCALE='0.002')  # Fifteen minutes idle → 1.8 seconds.
        pair.CLAIMS.mkdir(parents=True, exist_ok=True)
        idle = subprocess.Popen(['sleep', '60'])
        self.addCleanup(idle.kill)
        busy = subprocess.Popen([sys.executable, '-c', 'while True: pass'])
        self.addCleanup(busy.kill)
        table = pair.process_table()
        for name, proc in (('idle', idle), ('busy', busy)):
            (pair.CLAIMS / f'{name}.claim').write_text(json.dumps({'agent': 'claude-coder', 'pid': proc.pid,
                                                                   'start': table[proc.pid][1], 'what': name + ' job'}))

        def used():   # the processor time the busy loop has had, in seconds
            fields = Path(f'/proc/{busy.pid}/stat').read_text().rsplit(')', 1)[1].split()
            return (int(fields[11]) + int(fields[12])) / os.sysconf('SC_CLK_TCK')

        first = time.monotonic()
        self.assertEqual(sorted(job['what'] for job in relay.working_jobs()), ['busy job', 'idle job'])  # New: both count.
        # A busy job is one that gained JOB_CPU of processor time: wait for that much, however long the machine takes
        # to give it, and read the clock as if the idle time had passed since the first look. The cap means "broken".
        gained = used() + 1.2
        while used() < gained:
            self.assertLess(time.monotonic() - first, 120, 'the busy loop got almost no processor time')
            time.sleep(0.1)
        with mock.patch.object(pair.time, 'monotonic', return_value=first + 2.5):
            working = [job['what'] for job in relay.working_jobs()]
        self.assertEqual(working, ['busy job'])  # The sleeper used no processor time.
        self.assertIn('A job no longer keeps the PC on', (directory / 'relay.log').read_text())
        self.assertIn('the job "busy job"', ' '.join(relay.other_activity()))

    def test_the_relay_label_shows_the_shutdown_choice_and_countdown(self):
        pair, relay, directory = self.make()
        os.environ['TMUX_PANE'] = '%9'
        self.addCleanup(os.environ.pop, 'TMUX_PANE', None)
        flags = lambda: [args[-1] for args, _ in self.calls if '@pair_flag' in args]
        relay.border()
        self.assertEqual(flags(), [])
        relay.status['shutdown'] = True
        relay.border()
        relay.border()
        self.assertEqual(flags(), ['⏻ PC off when done'])  # Set once, not on every step.
        relay.status['shutdown_due'] = time.time() + 900
        relay.border()
        self.assertTrue(flags()[-1].startswith('⏻ PC off at '))
        # Lit, the flag's clock time is blue like every time, the rest amber.
        clock_at = flags()[-1].rsplit(' ', 1)[-1]
        lit = [args[-1] for args, _ in self.calls if '@pair_flag_lit' in args][-1]
        self.assertEqual(lit, f'⏻ PC off at #[fg=#89b4fa]{clock_at}#[fg=#f9e2af]')
        relay.status.update(shutdown=False, shutdown_due=None)
        relay.border()
        unset = [args[-1] for args, _ in self.calls if args[:5] == ('set-option', '-p', '-u', '-t', '%9')]
        self.assertEqual(unset[-2:], ['@pair_flag', '@pair_flag_lit'])  # Cancelled: the flag goes, lit and plain.
        conf = CONF.read_text()
        self.assertIn('#{@pair_flag}', conf)  # The pane label shows it.
        self.assertIn('#[fg=#f9e2af]#{?#{@pair_flag_lit},#{@pair_flag_lit},#{@pair_flag}}', conf)
        self.assertIn('#[fg=#4a4a4a]#{@pair_flag}', conf)  # Dimmed: the plain flag, all dark.
        # The countdown flashes by itself (Ghostty draws no blinking text): dark, then amber again.
        self.calls.clear()
        relay.flash()
        relay.flash()
        dims = [args[-1] for args, _ in self.calls if '@pair_flag_dim' in args]
        self.assertEqual(dims, ['1', ''])
        self.assertIn('#{@pair_flag_dim}', conf)

    def test_times_are_blue_and_a_wait_says_how_long(self):
        pair = load_pair_module()
        self.assertEqual([pair.span_words(n) for n in (45, 1200, 3600, 5400, 9000)],
                         ['45 seconds', '20 minutes', '1 hour', '1 hour 30 minutes', '2 hours 30 minutes'])
        blue = '38;2;137;180;250m'
        line = pair.colour('The coder is waiting for 20 minutes', pair.WHITE)
        self.assertIn(blue + '20 minutes', line)
        self.assertIn('38;2;255;168;145mcoder', line)  # Names keep their colours.
        detail = pair.colour('the relay checks in at 01:45; v3.1 render', pair.GREY, names=False)
        self.assertIn(blue + '01:45', detail)
        self.assertNotIn(blue + '3.1', detail)
        pair, relay, directory = self.make()
        relay.status.update(ball='coder', open_round=2, round=2)
        relay.waiting('coder', 1200, 'PAIR-WAIT 20m')
        self.assertIn('The coder is waiting for 20 minutes · the relay checks in at', (directory / 'relay.log').read_text())

    def test_red_labels_say_what_they_wait_on_you_for(self):
        pair, relay, directory = self.make()
        os.environ['TMUX_PANE'] = '%9'
        self.addCleanup(os.environ.pop, 'TMUX_PANE', None)
        def shown(**status):
            relay.status.update({'mode': 'running', 'reason': '', 'question': None, 'round': 3, **status})
            relay.shown = None
            relay.border()
            return [args[-1] for args, _ in self.calls if '@workspace_status' in args][-1]
        cases = [({'question': {'text': 'Which title?'}}, 'Clarification requested'),
                 ({'mode': 'waiting', 'reason': 'needs you'}, 'Stuck'), ({'mode': 'stopped', 'reason': 'parked'}, 'Stuck'),
                 ({'mode': 'waiting', 'reason': 'loop'}, 'Stalled'), ({'mode': 'waiting', 'reason': 'no progress'}, 'Stalled'),
                 ({'mode': 'waiting', 'reason': 'stalled'}, 'Stalled'), ({'mode': 'waiting', 'reason': 'stuck'}, 'Stalled'),
                 ({'mode': 'waiting', 'reason': 'error'}, 'Error'), ({'mode': 'paused', 'reason': 'delivery failed'}, 'Unreachable'),
                 ({'mode': 'paused', 'reason': 'by you'}, 'Paused'), ({}, 'Active')]
        for status, word in cases:
            self.assertEqual(shown(**status), word, status)
        conf = CONF.read_text()
        for word in ('Permission required', 'Clarification requested', 'Stuck', 'Stalled', 'Unreachable'):
            self.assertIn(word, conf)  # Red on the pane label.

    def test_status_summary(self):
        pair, relay, directory = self.make()
        relay.status.update(ball='coder', open_round=7, round=7, held_notes=['x'], shutdown=True,
                            question={'text': 'Ship it?', 'asked': time.time(), 'noted': False, 'reminded': 0})
        relay.side['coder'] = 'working'
        relay.waiting('orchestrator', 600, 'PAIR-WAIT 10m')
        relay.save()
        text = pair.status_text(directory, 'coder')
        # Waiting only for the coder (no background work of its own): no timer since 2026-11-03.
        for words in ('you are the coder', "Orchestrator: waiting for the coder's report on round 7", 'Coder (you): working on round 7',
                      'Open question for the human', '1 message from the orchestrator held', 'The PC shuts down'):
            self.assertIn(words, text)


class RelayControls(PairTest):
    """The same, end to end with the real relay, hooks and tmux; the clock runs 200 times faster."""

    FAST = {'AGENT_PAIR_TIME_SCALE': '0.005'}

    def test_a_waiting_orchestrator_sends_nothing_and_hears_from_the_relay(self):
        self.start({'orchestrator': ['Step 1: create a.txt', 'Waiting for my helpers.\nPAIR-WAIT 10m',
                                     'Helpers done. Step 2: create b.txt', 'All verified.\nPAIR-DONE']}, **self.FAST)
        status = self.wait_for(lambda s: s.get('reason') == 'done', timeout=60, what='PAIR-DONE')
        self.assertEqual(status['relayed']['orchestrator'], 2)
        self.assertFalse(any('Waiting for my helpers' in p for p in self.prompts('coder')))
        self.assertEqual(sum('Relay check-in' in p and 'PAIR-WAIT' in p for p in self.prompts('orchestrator')), 1)

    def test_dots_no_longer_bounce_between_the_agents(self):
        self.start({'orchestrator': ['Step 1: create a.txt', '.', 'Step 2: create b.txt', '.', 'All verified.\nPAIR-DONE'],
                    'coder_script': ['Done step 1.', '.', 'Done step 2.']}, **self.FAST)
        self.wait_for(lambda s: s.get('reason') == 'done', timeout=90, what='PAIR-DONE')
        bodies = [p.split('\n\n', 1)[-1].strip() for p in self.prompts('coder')[1:]]
        self.assertNotIn('.', bodies)
        self.assertFalse(any(p.split('\n\n', 1)[-1].startswith('.') for p in self.prompts('orchestrator')[1:]))

    def test_a_claude_orchestrator_waiting_on_helpers_wakes_itself(self):
        self.start({'orchestrator': ['Step 1: create a.txt', 'Helpers are on it.\nPAIR-WAIT',
                                     'Helper done. Step 2: create b.txt', 'All verified.\nPAIR-DONE'],
                    'background': {'orchestrator': {'2': ['Interview Deepesh']}}, 'wake': {'orchestrator': {'2': 2}}},
                   orchestrator='claude:claude-opus-5-5', coder='codex:gpt-6-astra', **self.FAST)
        self.wait_for(lambda s: s.get('reason') == 'done', timeout=60, what='PAIR-DONE')
        self.assertFalse(any('Relay check-in' in p for p in self.prompts('orchestrator')))
        self.assertIn('helper "Interview Deepesh"', (self.pair / 'relay.log').read_text())
        self.assertEqual(self.status()['relayed']['orchestrator'], 2)

    def test_a_coder_waiting_on_its_build_reports_when_it_finishes(self):
        self.start({'orchestrator': ['Step 1: build it', 'All verified.\nPAIR-DONE'],
                    'coder_script': ['The build runs in the background.\nPAIR-WAIT 20m', 'The build passed.'],
                    'wake': {'coder': {'2': 2}}}, **self.FAST)
        status = self.wait_for(lambda s: s.get('reason') == 'done', timeout=60, what='PAIR-DONE')
        reports = self.prompts('orchestrator')[1:]
        self.assertEqual(len(reports), 1)
        self.assertIn('The build passed.', reports[0])
        self.assertNotIn('PAIR-WAIT', reports[0])
        self.assertEqual(status['relayed'], {'orchestrator': 1, 'coder': 1})

    def test_a_question_waits_for_your_answer_from_pair_controls(self):
        self.start({'orchestrator': ['Step 1: create a.txt', 'English or Hindi for the report?\nPAIR-ASK',
                                     'English it is. Step 2: write the report', 'All verified.\nPAIR-DONE']}, **self.FAST)
        self.wait_for(lambda s: s.get('question'), timeout=30, what='the question')
        coder = len(self.prompts('coder'))
        self.assertIn('has a question', (self.tmp / 'notify.log').read_text())
        time.sleep(1)
        self.assertEqual(len(self.prompts('coder')), coder)
        load_pair_module().send_control(self.pair, 'answer', text='English, please.')
        self.wait_for(lambda s: s.get('reason') == 'done', timeout=60, what='PAIR-DONE')
        self.assertTrue(any(p.startswith("[relay → orchestrator · the human's answer]") and 'English, please.' in p
                            for p in self.prompts('orchestrator')))

    def test_an_unanswered_question_is_noted_once(self):
        self.start({'orchestrator': ['Step 1: create a.txt', 'English or Hindi?\nPAIR-ASK',
                                     'No answer, so English. Step 2: write it', 'All verified.\nPAIR-DONE']}, **self.FAST)
        self.wait_for(lambda s: s.get('reason') == 'done', timeout=60, what='PAIR-DONE')
        self.assertEqual(sum('most likely cannot answer' in p for p in self.prompts('orchestrator')), 1)

    def test_pair_now_reaches_a_busy_coder_after_its_current_tool_call(self):
        self.start({'orchestrator': ['Step 1: refactor the parser', 'Stop: the parser moved to v2.\nPAIR-NOW',
                                     'All verified.\nPAIR-DONE'],
                    'wake': {'orchestrator': {'1': 2}}, 'work': {'coder': {'2': {'seconds': 6}}}}, **self.FAST)
        self.wait_for(lambda s: s.get('reason') == 'done', timeout=60, what='PAIR-DONE')
        context = self.prompts('coder', 'context')
        self.assertEqual(len(context), 1)
        self.assertTrue(context[0].startswith('[orchestrator → coder · round 1 · urgent]\n\nStop: the parser moved to v2.'))
        self.assertIn('read mid-turn', (self.pair / 'relay.log').read_text())
        self.assertFalse(any('PAIR-NOW' in p for p in self.prompts('orchestrator')))

    def test_a_coder_that_crashed_between_steps_is_restarted_for_the_next(self):
        self.start({'orchestrator': ['Step 1: create a.txt', 'Step 2: create b.txt', 'All verified.\nPAIR-DONE'],
                    'crash_after': {'coder': 2}}, **self.FAST)
        status = self.wait_for(lambda s: s.get('reason') == 'done', timeout=60, what='PAIR-DONE after a restart')
        self.assertEqual(len(status['restarts']['coder']), 1)
        resumed = self.prompts('coder', 'resumed')
        self.assertEqual(resumed, [status['sessions']['coder']])
        self.assertFalse(any('ended unexpectedly' in p for p in self.prompts('coder')))  # It owed nothing then.
        self.assertTrue((self.project / 'coder-step-2.txt').exists())

    def test_a_coder_that_crashed_mid_step_is_restarted_and_finishes_it(self):
        self.start({'orchestrator': ['Step 1: create a.txt', 'All verified.\nPAIR-DONE'], 'crash_in': {'coder': 2}},
                   **self.FAST)
        status = self.wait_for(lambda s: s.get('reason') == 'done', timeout=60, what='PAIR-DONE after a restart')
        self.assertEqual(len(status['restarts']['coder']), 1)
        self.assertTrue(any('ended unexpectedly' in p for p in self.prompts('coder')))
        self.assertEqual(status['relayed'], {'orchestrator': 1, 'coder': 1})

    def shutdown_env(self):
        marker = self.tmp / 'powered-off'
        script = self.tmp / 'bin' / 'fake-poweroff'
        script.write_text(f'#!/bin/sh\ntouch {shlex.quote(str(marker))}\n')
        script.chmod(0o755)
        return marker, dict(self.FAST, AGENT_PAIR_POWEROFF=str(script), AGENT_PAIR_SAVE_COMMAND='true')

    def start_with_shutdown(self, plan=None, **env):
        env = dict(self.env, FAKE_PLAN=json.dumps(plan or {}), **env)
        result = subprocess.run([PAIR, 'start', '--detached', '--shutdown-when-done', '--folder', self.project,
                                 '--orchestrator', 'codex:gpt-6-astra', '--coder', 'claude:claude-opus-5-5',
                                 '--task', 'Build the thing.'], env=env, capture_output=True, text=True, timeout=30)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.pair = Path(result.stdout.strip())

    def test_the_pc_shuts_down_after_pair_done_when_chosen(self):
        marker, env = self.shutdown_env()
        self.start_with_shutdown(**env)
        self.wait_for(lambda s: s.get('reason') == 'done', timeout=60, what='PAIR-DONE')
        deadline = time.monotonic() + 30
        while not marker.exists() and time.monotonic() < deadline:
            time.sleep(0.3)
        self.assertTrue(marker.exists())
        self.assertIn('shutting down at', (self.tmp / 'notify.log').read_text())
        # Without the choice, nothing happens.
        marker.unlink()
        self.start(**env)
        self.wait_for(lambda s: s.get('reason') == 'done', timeout=60, what='PAIR-DONE')
        time.sleep(4)
        self.assertFalse(marker.exists())

    def test_a_pair_stuck_on_you_overnight_still_shuts_the_pc_down(self):
        marker, env = self.shutdown_env()
        self.start_with_shutdown({'orchestrator': ['Step 1: create a.txt', 'The deploy needs the API key.\nPAIR-STUCK',
                                                   'Still blocked on the API key; docs are done.\nPAIR-STUCK']}, **env)
        self.wait_for(lambda s: s.get('reason') == 'parked', timeout=60, what='the pair parking')
        prompts = self.prompts('orchestrator')
        self.assertTrue(any('the human is away, and the PC shuts down' in p for p in prompts))  # With the first report.
        self.assertEqual(sum('make sure nothing is left' in p for p in prompts), 1)
        deadline = time.monotonic() + 30
        while not marker.exists() and time.monotonic() < deadline:
            time.sleep(0.3)
        self.assertTrue(marker.exists())
        self.assertIn('it needs you', (self.tmp / 'notify.log').read_text())
        self.assertIn('Still blocked on the API key', (self.pair / 'notes.md').read_text())

    def test_a_shutdown_can_be_cancelled(self):
        marker, env = self.shutdown_env()
        env['AGENT_PAIR_TIME_SCALE'] = '0.02'  # Eighteen seconds to cancel.
        self.start_with_shutdown(**env)
        self.wait_for(lambda s: s.get('shutdown_due'), timeout=60, what='the countdown')
        subprocess.run([PAIR, 'cancel-shutdown', self.pair], env=self.env, check=True)
        self.wait_for(lambda s: not s.get('shutdown') and not s.get('shutdown_due'), timeout=15, what='the cancel')
        time.sleep(19)
        self.assertFalse(marker.exists())

    def test_with_two_pairs_the_pc_goes_off_only_after_the_last(self):
        # The first pair to finish must not turn the PC off while another works, and the
        # shutdown switched on in one pair is on for every pair (here the second was started without it).
        marker, env = self.shutdown_env()
        other = self.tmp / 'project2'
        other.mkdir()
        (other / 'fake-plan.json').write_text(json.dumps({'work': {'coder': {'2': {'seconds': 20}}}}))  # A slow coder.
        result = subprocess.run([PAIR, 'start', '--detached', '--folder', other, '--orchestrator', 'codex:gpt-6-astra',
                                 '--coder', 'claude:claude-opus-5-5', '--task', 'Build the slow thing.'],
                                env=dict(self.env, **env), capture_output=True, text=True, timeout=30)
        self.assertEqual(result.returncode, 0, result.stderr)
        second = Path(result.stdout.strip())
        self.start_with_shutdown(**env)
        first = self.pair
        self.wait_for(lambda s: s.get('reason') == 'done', timeout=60, what='the first pair finishing')
        self.pair = second
        self.wait_for(lambda s: s.get('shutdown'), timeout=30, what='the second pair following the shutdown')
        self.assertNotEqual(self.status().get('mode'), 'stopped')
        deadline = time.monotonic() + 30  # The first relay says goodbye to its agents, then waits for the second.
        while 'once the other work is done' not in (first / 'relay.log').read_text() and time.monotonic() < deadline:
            time.sleep(0.3)
        self.assertIn('once the other work is done', (first / 'relay.log').read_text())
        self.assertFalse(marker.exists())  # The second still works.
        self.wait_for(lambda s: s.get('reason') == 'done', timeout=90, what='the second pair finishing')
        deadline = time.monotonic() + 60
        while not marker.exists() and time.monotonic() < deadline:
            time.sleep(0.3)
        self.assertTrue(marker.exists())
        plan = json.loads((self.tmp / 'state' / 'shutdown.json').read_text())
        self.assertEqual((plan['on'], plan['reason']), (False, 'powered off'))  # Off again for the next pairs.
        self.assertEqual((self.tmp / 'notify.log').read_text().count('shutting down at'), 1)  # One warning, not two.


class JoinedControls(Joined):
    def test_a_joined_claude_coder_reads_an_urgent_message_through_the_workspace_hook(self):
        hooks = {event: [{'hooks': [{'type': 'command', 'command': WORKSPACE_HOOK}]}]
                 for event in ('UserPromptSubmit', 'Stop', 'PreToolUse')}
        coder = (f'FAKE_ROLE=coder exec -a claude {sys.executable} {FAKE} --settings '
                 f'{shlex.quote(json.dumps({"hooks": hooks}))}')
        plan = {'orchestrator': ['(brief)', 'Step 1: refactor the parser', 'Stop: use v2.\nPAIR-NOW', 'All verified.\nPAIR-DONE'],
                'wake': {'orchestrator': {'2': 2}}, 'work': {'coder': {'2': {'seconds': 6}}}}
        orchestrator, coder_pane = self.window(plan, self.running('orchestrator'), 'bash -c ' + shlex.quote(coder))
        self.join('--orchestrator-pane', orchestrator, '--coder-pane', coder_pane)
        self.give_task(orchestrator)
        self.wait_for(lambda s: s.get('reason') == 'done', timeout=60, what='PAIR-DONE')
        context = self.log('coder', 'context')
        self.assertEqual(len(context), 1)
        self.assertIn('urgent]\n\nStop: use v2.', context[0])


class StatusCommand(unittest.TestCase):
    def test_an_agent_sees_its_own_pair(self):
        with tempfile.TemporaryDirectory() as directory:
            Path(directory, 'config.json').write_text(json.dumps({'id': 'p1', 'folder': '/tmp/x', 'roles': {}}))
            Path(directory, 'status.json').write_text(json.dumps({'mode': 'running', 'round': 3, 'ball': 'coder',
                                                                  'open_round': 3, 'sides': {'coder': 'working'}}))
            env = {k: v for k, v in os.environ.items() if k not in ('TMUX', 'TMUX_PANE')}
            env.update(AGENT_PAIR_DIR=directory, AGENT_PAIR_ROLE='coder')
            result = subprocess.run([PAIR, 'status'], env=env, capture_output=True, text=True, timeout=10)
            self.assertEqual(result.returncode, 0, result.stderr)
            self.assertIn('you are the coder', result.stdout)
            self.assertIn('Coder (you): working on round 3.', result.stdout)
            result = subprocess.run([PAIR, 'status', directory, '--json'], env=env, capture_output=True, text=True, timeout=10)
            self.assertEqual(json.loads(result.stdout)['round'], 3)


if __name__ == '__main__':
    unittest.main(verbosity=2)
