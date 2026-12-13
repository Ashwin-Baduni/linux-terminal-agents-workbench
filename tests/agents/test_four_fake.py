#!/usr/bin/env python3
"""The four-agent relay end to end in agent-pair, with stand-in agents: four panes on a private tmux server.

`agent-pair join` with four --ROLE-pane options, the relay strip, its controls and `agent-pair revive --member`.
Each test has its own tmux server, state, claims, notify-send and power-off. Run (a few minutes):
    tests/run.py four        (or run this file directly)
    AGENT_PAIR_UNDER_TEST=<agent-pair copy> AGENT_PAIR_WORKSPACE_PY=<workspace.py copy> python3 test_four_fake.py
"""
import json
import os
from pathlib import Path
import re
import shlex
import shutil
import subprocess
import sys
import tempfile
import time
import unittest
import uuid

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import support  # noqa: E402
from relay.legacy_split import relay_loader  # noqa: E402

HOME = support.home()   # the staged home, never the real one
HERE = Path(__file__).resolve().parent
PAIR = Path(os.environ.get('AGENT_PAIR_UNDER_TEST', HOME / '.local/bin/agent-pair'))
WORKSPACE = Path(os.environ.get('AGENT_PAIR_WORKSPACE_PY', HOME / '.local/share/workspace/workspace.py'))
FAKE = HERE / 'fake_agent.py'
CONF = HOME / '.config/tmux/workspace.conf'
NAMES = ('Agent 4', 'Agent 3', 'Agent 2', 'Agent 1')
ORDER = ('orchestrator', 'researcher', 'auditor', 'coder')


def load_pair():
    return relay_loader.load(PAIR, 'agent_pair_under_test')


class FourWithFakes(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix='agent-pair-four-'))
        self.project = self.tmp / 'project'
        self.project.mkdir()
        self.socket = 'agent-pair-four-' + uuid.uuid4().hex[:8]
        quiet = self.tmp / 'bin'
        quiet.mkdir()
        (quiet / 'notify-send').write_text('#!/bin/sh\nprintf "%s\\n" "$*" >> ' + shlex.quote(str(self.tmp / 'notify.log'))
                                           + '\nexit 0\n')
        for name in ('claude', 'codex'):  # What a reopened relay starts (run-agent): the fake under the real names.
            (quiet / name).write_text(f'#!/bin/bash\nexec -a {name} {sys.executable} {FAKE} "$@"\n')
        for path in quiet.iterdir():
            path.chmod(0o755)
        self.marker = self.tmp / 'powered-off'
        poweroff = self.tmp / 'poweroff'
        poweroff.write_text(f'#!/bin/sh\necho off >> {shlex.quote(str(self.marker))}\n')
        poweroff.chmod(0o755)
        self.env = {k: v for k, v in os.environ.items() if k not in ('TMUX', 'TMUX_PANE', 'DISPLAY', 'WAYLAND_DISPLAY')}
        self.env.setdefault('AGENT_PAIR_FOUR_PROTOCOL', '2')  # These are the version-2 tests; version 3's are in v3/tests.
        self.env.setdefault('AGENT_PAIR_PROTOCOL', 'legacy')  # Legacy rules, whatever the default for new relays is.
        self.env.update(WORKSPACE_TMUX_SOCKET=self.socket, AGENT_PAIR_STATE=str(self.tmp / 'state'),
                        AGENT_PAIR_CLAIMS=str(self.tmp / 'claims'), AGENT_PAIR_BIN=str(PAIR),
                        WORKSPACE_AGENT_PAIR=str(PAIR),
                        AGENT_PAIR_CLAUDE_BIN=str(quiet / 'claude'), AGENT_PAIR_CODEX_BIN=str(quiet / 'codex'),
                        AGENT_PAIR_POWEROFF=str(poweroff), AGENT_PAIR_SAVE_COMMAND='true',
                        PATH=str(quiet) + ':' + os.environ['PATH'])
        self.relay = None

    def tearDown(self):
        errors = [line for line in self.log().splitlines() if 'Relay error' in line] if self.relay else []
        subprocess.run(['tmux', '-L', self.socket, 'kill-server'], capture_output=True)
        if errors:
            shutil.copy(self.relay / 'relay.log', Path(tempfile.gettempdir()) / f'failed-{self.id().rsplit(".", 1)[-1]}.relay.log')
        Path(os.environ.get('TMUX_TMPDIR') or '/tmp', f'tmux-{os.getuid()}', self.socket).unlink(missing_ok=True)
        self.addCleanup(shutil.rmtree, self.tmp, ignore_errors=True)
        self.assertEqual(errors, [], 'the relay hit an exception (log kept beside the test)')

    # --- helpers -------------------------------------------------------------------------------------------------
    def tmux(self, *args):
        return subprocess.run(['tmux', '-L', self.socket, *args], capture_output=True, text=True, env=self.env).stdout.strip()

    def cli(self, *args, check=True):
        result = subprocess.run([sys.executable, str(PAIR), *map(str, args)], env=self.env, capture_output=True,
                                text=True, timeout=60)
        if check:
            self.assertEqual(result.returncode, 0, result.stderr)
        return result

    def agent(self, kind, name, plan):
        """A stand-in Claude reporting through the Workspace hook, as a joined agent does. 'orchestrator' fakes follow
        their script; the others answer "Done: <first line>"."""
        log = self.tmp / name
        log.mkdir(exist_ok=True)
        hook = f'{sys.executable} {WORKSPACE} hook'
        hooks = {event: [{'hooks': [{'type': 'command', 'command': hook}]}]
                 for event in ('UserPromptSubmit', 'Stop', 'PreToolUse')}
        command = (f'FAKE_ROLE={kind} FAKE_LOG={shlex.quote(str(log))} FAKE_PLAN={shlex.quote(json.dumps(plan))} '
                   f'exec -a claude {sys.executable} {FAKE} --settings {shlex.quote(json.dumps({"hooks": hooks}))}')
        return 'bash -c ' + shlex.quote(command)

    def window(self, *commands):
        first = subprocess.run(['tmux', '-L', self.socket, '-f', str(CONF), 'new-session', '-d', '-P', '-F', '#{pane_id}',
                                '-s', 'work', '-x', '240', '-y', '60', '-c', str(self.project), commands[0]],
                               env=self.env, capture_output=True, text=True, check=True).stdout.strip()
        panes = [first] + [self.tmux('split-window', '-h', '-P', '-F', '#{pane_id}', '-t', first, '-c', str(self.project), c)
                           for c in commands[1:]]
        self.tmux('select-layout', '-t', first, 'tiled')
        for pane, name in zip(panes, NAMES):
            self.tmux('set-option', '-p', '-t', pane, '@name', name)
        time.sleep(1.5)
        return panes

    def four(self, top, auditor, researcher=None, coder=None, task='Find and fix the misses.'):
        """Four fakes in one window, joined into a relay of four; returns their panes."""
        panes = self.window(self.agent('orchestrator', 'top', top), self.agent('coder', 'researcher', researcher or {}),
                            self.agent('orchestrator', 'auditor', auditor), self.agent('coder', 'coder', coder or {}))
        result = self.cli('join', '--task', task, '--orchestrator-pane', panes[0], '--researcher-pane', panes[1],
                          '--auditor-pane', panes[2], '--coder-pane', panes[3])
        self.relay = Path(result.stdout.strip())
        return panes

    def status(self):
        try:
            return json.loads((self.relay / 'status.json').read_text())
        except (OSError, ValueError):
            return {}

    def log(self):
        path = self.relay / 'relay.log'
        return path.read_text() if path.exists() else ''

    def wait_for(self, check, timeout=60, what='condition'):
        deadline = time.monotonic() + timeout
        while time.monotonic() < deadline:
            status = self.status()
            if check(status):
                return status
            time.sleep(0.3)
        self.fail(f'Timed out waiting for {what}: {json.dumps(self.status())[:1500]}\n--- relay.log\n{self.log()}')

    def prompts(self, name, kind):
        path = self.tmp / name / f'fake-{kind}.jsonl'
        return [json.loads(line)['text'] for line in path.read_text().splitlines()
                if json.loads(line)['kind'] == 'prompt'] if path.exists() else []

    def heard(self, path):
        return [json.loads(line) for line in path.read_text().splitlines()] if path.exists() else []

    def powered(self):
        return self.marker.read_text().count('off') if self.marker.exists() else 0

    # --- tests -----------------------------------------------------------------------------------------------------
    def test_one_whole_cycle_research_plan_steps_result_audit(self):
        top = {'orchestrator': ['READY', 'Researcher: where are people missed?',
                                'Plan: raise the box limit to 64.\nPAIR-HANDOFF', 'Result verified.\nPAIR-DONE']}
        auditor = {'orchestrator': ['READY', 'Step 1: set max_boxes to 64 in config.yaml.', 'Checked: 64 is set.\nPAIR-DONE']}
        panes = self.four(top, auditor)
        # The strip: the same title as a pair's, top of the hierarchy first, each name in its role's colour.
        config = json.loads((self.relay / 'config.json').read_text())
        self.assertEqual(config['shape'], 'four')
        self.assertEqual(config['order'], list(ORDER))
        self.assertEqual(self.relay.parent.name, 'pairs')
        title = self.tmux('show-option', '-p', '-v', '-t', config['relay_pane'], '@relay_title')
        self.assertEqual(re.sub(r'#\[[^\]]*\]', '', title), 'Relay 1 · Agent 4 → Agent 3 → Agent 2 → Agent 1')
        self.assertIn('#[fg=#6cf3dc]Agent 3', title)  # researcher: bright teal
        self.assertIn('#[fg=#f5c451]Agent 2', title)  # auditor: bright gold
        self.assertIn('#[fg=#cba6f7]Agent 4', title)  # orchestrator: purple, as in a pair
        self.assertEqual(self.tmux('show-option', '-p', '-v', '-t', panes[1], '@role_label'), 'Researcher')
        status = self.wait_for(lambda s: s.get('mode') == 'stopped', timeout=120, what='the relay to finish')
        self.assertEqual((status['reason'], status['phase'], status['version'], status['end_reason']), ('done', 'done', 1, 'done'))
        # Who heard what: every message names its sender, and nobody hears what is not theirs.
        researcher = ' '.join(self.prompts('researcher', 'coder'))
        coder = ' '.join(self.prompts('coder', 'coder'))
        auditor_heard = ' '.join(self.prompts('auditor', 'orchestrator'))
        top_heard = ' '.join(self.prompts('top', 'orchestrator'))
        self.assertIn('[the human → orchestrator · the task]', top_heard)
        self.assertIn('Find and fix the misses.', top_heard)
        self.assertIn('[orchestrator · Agent 4 → researcher]', researcher)
        self.assertIn('Researcher: where are people missed?', researcher)
        self.assertNotIn('Step 1', researcher)
        self.assertNotIn('Find and fix the misses.', researcher.split('[orchestrator · Agent 4 → researcher]')[0])
        self.assertIn('[auditor · Agent 2 → coder]', coder)
        self.assertIn('Step 1: set max_boxes to 64', coder)
        self.assertNotIn('Researcher:', coder)
        self.assertIn('[orchestrator · Agent 4 → auditor · plan v1]', auditor_heard)
        self.assertIn('Plan: raise the box limit to 64.', auditor_heard)
        self.assertIn('[coder · Agent 1 → auditor]', auditor_heard)
        self.assertNotIn('where are people missed', auditor_heard.split('Reply READY')[-1])
        self.assertIn('[researcher · Agent 3 → orchestrator]', top_heard)
        self.assertIn('[auditor · Agent 2 → orchestrator · result of plan v1]', top_heard)
        self.assertIn('Checked: 64 is set.', top_heard)
        self.assertNotIn('Step 1', top_heard)
        # The briefs: all four members with their roles, the lead named orchestrator, the duties of each.
        self.assertIn('Agent 2 (Claude): auditor', coder)
        self.assertIn('Agent 4 (Claude): orchestrator ← you', top_heard)
        self.assertIn('You are the ORCHESTRATOR', top_heard)
        self.assertNotIn('top orchestrator', top_heard.lower())
        self.assertIn("Never write or change the project's files yourself", auditor_heard)
        self.assertIn('One control word per message', coder)
        # The strip says it in the relay's words and colours (relay.log keeps the plain text).
        log = self.log()
        for line in ('Relay of four · orchestrator Claude · Agent 4', 'Orchestrator → Researcher', 'Researcher → Orchestrator',
                     'Orchestrator → Auditor · plan v1', 'Auditor → Coder', 'Coder → Auditor',
                     'Auditor → Orchestrator · result of plan v1', 'All four are ready: the task goes to the orchestrator.',
                     '✓ Finished: the orchestrator ended the relay with PAIR-DONE.'):
            self.assertIn(line, log)
        self.assertNotIn('Relay error', log)
        # Everyone heard the relay is off, and the panes are plain chats again.
        self.assertEqual(sorted(status.get('farewell') or self.wait_for(lambda s: s.get('farewell'), 30, 'the farewell')['farewell']),
                         sorted(ORDER))
        self.wait_for(lambda s: self.tmux('display-message', '-p', '-t', panes[0], '#{@pair_dir}') == '', 15,
                      'the panes to be released')
        self.assertEqual(self.tmux('display-message', '-p', '-t', panes[2], '#{@name}'), 'Agent 2')
        self.assertEqual(self.powered(), 0)

    def test_the_pc_powers_off_once_after_the_agents_finish(self):
        """Shutdown on: once the orchestrator's PAIR-DONE ends the relay, the countdown runs and the PC goes off once."""
        self.env['AGENT_PAIR_TIME_SCALE'] = '0.005'
        self.cli('shutdown', 'on')
        top = {'orchestrator': ['READY', 'Plan: write a note in notes.txt about the task.\nPAIR-HANDOFF', 'Done.\nPAIR-DONE']}
        auditor = {'orchestrator': ['READY', 'Checked: the plan needs nothing more.\nPAIR-DONE']}
        self.four(top, auditor, task='A small task.')
        deadline = time.monotonic() + 90
        while time.monotonic() < deadline and not self.powered():
            time.sleep(0.5)
        self.assertEqual(self.powered(), 1, 'the PC was not switched off:\n' + self.log())
        self.assertIn('shuts down at', self.log())
        self.assertIn('the coder took no step in this plan', ' '.join(self.prompts('top', 'orchestrator')))
        time.sleep(3)
        self.assertEqual(self.powered(), 1)  # Once.
        # Off again before the PC goes, so the next run does not inherit it.
        self.assertEqual(self.cli('shutdown').stdout.strip(), 'off')

    def test_a_manual_end_never_powers_off(self):
        """Shutdown on, and the human ends the relay (the controls' End sends stop): the PC stays on."""
        self.env['AGENT_PAIR_TIME_SCALE'] = '0.005'
        self.cli('shutdown', 'on')
        top = {'orchestrator': ['READY', 'Researcher: check the logs.', 'Thinking it over.\nPAIR-WAIT 30m']}
        self.four(top, {'orchestrator': ['READY']})
        self.wait_for(lambda s: s.get('owes') == 'orchestrator' and 'orchestrator' in (s.get('check_ins') or {}), 90,
                      'the orchestrator to wait on its own work')
        self.cli('stop', self.relay)  # What End does first; the relay pane stays, so a countdown could still start.
        status = self.wait_for(lambda s: s.get('mode') == 'stopped' and s.get('farewell') is not None, 30, 'the stop')
        self.assertEqual((status['reason'], status['end_reason']), ('by you', 'by you'))
        time.sleep(15)  # Far longer than a countdown at this speed (900 s × 0.005 = 4.5 s).
        self.assertEqual(self.powered(), 0, self.log())
        self.assertNotIn('shuts down at', self.log())
        self.assertIn('the human stopped it', ' '.join(self.prompts('researcher', 'coder')))
        self.cli('end', self.relay)

    def test_pause_checkpoint_up_the_route_then_resume(self):
        top = {'orchestrator': ['READY', 'Plan: create a.txt with hello.\nPAIR-HANDOFF',
                                'Checkpoint noted; nothing new until the human resumes.', 'Verified.\nPAIR-DONE']}
        auditor = {'orchestrator': ['READY', 'Step 1: create a.txt with hello.',
                                    'Checkpoint: step 1 was running when the pause came.', 'All checked.\nPAIR-DONE']}
        coder = {'work': {'coder': {'2': {'seconds': 8}}}}  # Its first step takes 8 seconds: the pause lands in it.
        self.four(top, auditor, coder=coder)
        deadline = time.monotonic() + 60
        while time.monotonic() < deadline and not any('Step 1' in p for p in self.prompts('coder', 'coder')):
            time.sleep(0.2)
        self.cli('pause', self.relay)
        self.wait_for(lambda s: s.get('mode') == 'paused', 10, 'the pause')
        relay_pane = json.loads((self.relay / 'config.json').read_text())['relay_pane']
        status = self.wait_for(lambda s: s.get('paused') and not s['paused'].get('checkpoint_from') and s.get('owes') is None,
                               60, 'every checkpoint to be in')
        self.assertEqual(status['mode'], 'paused')
        self.assertEqual(self.tmux('show-option', '-p', '-v', '-t', relay_pane, '@workspace_status'), 'Paused')
        auditor_heard = ' '.join(self.prompts('auditor', 'orchestrator'))
        top_heard = ' '.join(self.prompts('top', 'orchestrator'))
        self.assertIn('[coder · Agent 1 → auditor · checkpoint, paused by the human]', auditor_heard)
        self.assertIn('[auditor · Agent 2 → orchestrator · checkpoint, paused by the human]', top_heard)
        self.assertIn('Checkpoint: step 1 was running', top_heard)
        heard_before = len(self.prompts('coder', 'coder'))
        time.sleep(3)
        self.assertEqual(len(self.prompts('coder', 'coder')), heard_before, 'work went out while paused')
        status_text = self.cli('status', self.relay).stdout
        self.assertIn('every checkpoint is in', status_text)
        auditor_before = len(self.prompts('auditor', 'orchestrator'))
        self.cli('resume', self.relay)
        status = self.wait_for(lambda s: s.get('mode') == 'stopped', 90, 'the relay to finish after Resume')
        self.assertEqual(status['reason'], 'done')
        # Resume reaches the phase's lead, the auditor in execution, which drives the coder (live reopen test,
        # 2026-12-10: sent to the coder, the auditor never heard the pause was lifted and kept telling it to hold).
        auditor_after = self.prompts('auditor', 'orchestrator')[auditor_before:]
        self.assertTrue(any('The human lifted the pause' in p and 'goes to the coder' in p for p in auditor_after),
                        auditor_after)
        self.assertIn('Paused by you', self.log())
        self.assertIn('Resumed', self.log())

    def test_a_reopened_relay_of_four_comes_back_paused_with_every_member(self):
        top = {'orchestrator': ['READY', 'Researcher: check the logs.', 'Thinking it over.\nPAIR-WAIT 30m']}
        self.four(top, {'orchestrator': ['READY']})
        status = self.wait_for(lambda s: s.get('owes') == 'orchestrator' and 'orchestrator' in (s.get('check_ins') or {})
                               and len(s.get('sessions') or {}) == 4, 90, 'the orchestrator waiting, four sessions known')
        sessions = status['sessions']
        number = json.loads((self.relay / 'config.json').read_text())['number']
        # The reopened agents read their plan from the folder (fake_agent.py), counting replies from zero.
        (self.project / 'fake-plan.json').write_text(json.dumps({
            'orchestrator': ['Plan: write a.txt.\nPAIR-HANDOFF', 'Verified.\nPAIR-DONE'],
            'coder_script': ['Done: {first_line}', 'All checked.\nPAIR-DONE']}))
        self.tmux('kill-session', '-t', 'work')  # The window closes (the PC went off).
        time.sleep(1.5)
        panes = self.window(*['bash --norc --noprofile'] * 5)
        bad = self.cli('revive', self.relay, '--relay', panes[4], '--member', 'boss=' + panes[0], check=False)
        self.assertNotEqual(bad.returncode, 0)
        self.assertIn('--member takes ROLE=VALUE', bad.stderr)
        few = self.cli('revive', self.relay, '--relay', panes[4], '--member', 'orchestrator=' + panes[0],
                       '--member', 'coder=' + panes[3], check=False)
        self.assertNotEqual(few.returncode, 0)  # A relay of four never comes back with two.
        args = ['revive', self.relay, '--relay', panes[4]]
        for role, pane in zip(ORDER, panes):
            args += ['--member', f'{role}={pane}']
        for role in ORDER:
            args += ['--member-session', f'{role}={sessions[role]}']
        self.cli(*args)
        self.wait_for(lambda s: s.get('mode') == 'paused', 30, 'the paused relay')
        deadline = time.monotonic() + 30
        while time.monotonic() < deadline and not all(
                'resumed' in [e['kind'] for e in self.heard(self.relay / f'fake-{role}.jsonl')] for role in ORDER):
            time.sleep(0.3)
        for role in ORDER:
            kinds = self.heard(self.relay / f'fake-{role}.jsonl')
            self.assertIn({'kind': 'resumed', 'text': sessions[role]}, kinds, role)
        config = json.loads((self.relay / 'config.json').read_text())
        self.assertEqual(config['panes'], dict(zip(ORDER, panes)))
        self.assertEqual(config['number'], number)
        self.assertEqual(re.sub(r'#\[[^\]]*\]', '', self.tmux('show-option', '-p', '-v', '-t', panes[4], '@relay_title')),
                         f'Relay {number} · Agent 4 → Agent 3 → Agent 2 → Agent 1')
        deadline = time.monotonic() + 20
        while time.monotonic() < deadline and 'Back after the workspace closed' not in self.log():
            time.sleep(0.3)
        self.assertIn('all four agents are on their conversations again', self.log())
        time.sleep(1.5)
        self.cli('resume', self.relay)
        status = self.wait_for(lambda s: s.get('mode') == 'stopped', 90, 'the reopened relay to finish')
        self.assertEqual((status['reason'], status['version']), ('done', 1))
        top_heard = [e['text'] for e in self.heard(self.relay / 'fake-orchestrator.jsonl') if e['kind'] == 'prompt']
        self.assertIn('the workspace closed and was reopened', ' '.join(top_heard))
        auditor_heard = ' '.join(e['text'] for e in self.heard(self.relay / 'fake-auditor.jsonl') if e['kind'] == 'prompt')
        self.assertIn('[orchestrator · Agent 4 → auditor · plan v1]', auditor_heard)
        self.assertNotIn('workspace closed', auditor_heard)  # Only the member owing work hears of the reopen.


class FourUnits(unittest.TestCase):
    """The words and views around a relay of four, without agents."""

    @classmethod
    def setUpClass(cls):
        cls.pair = load_pair()

    def folder(self, status, shape='four'):
        directory = Path(tempfile.mkdtemp(prefix='agent-pair-four-unit-'))
        self.addCleanup(shutil.rmtree, directory, ignore_errors=True)
        (directory / 'config.json').write_text(json.dumps({'shape': shape, 'order': list(ORDER), 'folder': '/x', 'id': 'r1'}))
        (directory / 'status.json').write_text(json.dumps(status))
        return directory

    def test_typing_to_a_member_is_private_and_only_pair_pause_moves_it(self):
        status = {'mode': 'running', 'researcher_ready': True, 'coder_ready': True, 'rules': 2, 'phase': 'research'}
        directory = self.folder(status)
        line = self.pair.human_context(directory, 'researcher', 'How is it going?')
        self.assertIn('reaches no other agent', line)
        pause = self.pair.human_context(directory, 'coder', 'Stop after this step please.\nPAIR-PAUSE')
        self.assertIn('Your checkpoint goes to the auditor', pause)
        self.assertIsNone(self.pair.human_context(directory, 'researcher', '[orchestrator · Agent 4 → researcher]\n\nHi'))
        self.assertIsNone(self.pair.human_context(directory, 'researcher', "[the human's answer → orchestrator]\n\nYes"))
        self.assertIsNone(self.pair.human_context(directory, 'auditor', 'Hello'))  # Not ready yet: nothing added.

    def test_relayed_headers_of_both_shapes(self):
        for text in ('[orchestrator → coder · round 2]', '[relay → coder · setup · x:coder]', '[auditor · Agent 2 → coder]',
                     '[orchestrator · Agent 4 → auditor · plan v1]', '[the human → orchestrator · the task]'):
            self.assertTrue(self.pair.RELAYED.search(text), text)
        self.assertEqual(self.pair.COPIED_HEADER.sub('', '[researcher · Agent 3 → orchestrator]\n\nThe answer.'),
                         'The answer.')
        self.assertEqual(self.pair.COPIED_HEADER.sub('', '[Coder -> Orchestrator]\nDone.'), 'Done.')

    def test_the_border_words_and_the_status_text(self):
        label = self.pair.relay_label
        members = tuple(ORDER)
        ready = {role + '_ready': True for role in ORDER}
        self.assertEqual(label({'shape': 'four', 'mode': 'running', 'phase': 'setup'}, members)[0], 'Starting')
        self.assertEqual(label({'shape': 'four', 'mode': 'running', 'phase': 'setup', **ready}, members)[0], 'Ready')
        self.assertEqual(label({'shape': 'four', 'mode': 'running', 'phase': 'execution'}, members), ('Active', 'blue'))
        self.assertEqual(label({'shape': 'four', 'mode': 'paused', 'reason': 'by you', 'phase': 'execution'}, members)[0], 'Paused')
        self.assertEqual(label({'shape': 'four', 'mode': 'waiting', 'reason': 'needs you', 'phase': 'research'}, members)[0], 'Stuck')
        self.assertEqual(label({'shape': 'four', 'mode': 'running', 'phase': 'research', 'question': {'text': 'Q?'}}, members)[0],
                         'Clarification requested')
        self.assertEqual(label({'shape': 'four', 'mode': 'stopped', 'reason': 'done', 'phase': 'done'}, members), ('Finished', 'green'))
        directory = self.folder({'mode': 'running', 'phase': 'execution', 'version': 2, 'owes': 'coder',
                                 'check_ins': {}, 'question': {'text': 'Which camera first?', 'asked': 1.0}})
        text = self.pair.status_text(directory, 'auditor')
        self.assertIn('Relay of four agents r1', text)
        self.assertIn('phase execution, plan v2', text)
        self.assertIn('Coder: owes the next reply; it goes to the auditor.', text)
        self.assertIn('Auditor (you): waiting for its turn.', text)
        self.assertIn('Open question for the human: Which camera first?', text)
        self.assertIs(self.pair.policy_for({'shape': 'four'}), self.pair.FourRoute)
        self.assertIs(self.pair.policy_for({}), self.pair.PairPolicy)

    def test_join_refuses_what_a_relay_of_four_cannot_be(self):
        # The legacy four's versions 2 and 3: named, because version 4 is the default (decision: v4-default).
        env = dict(os.environ, AGENT_PAIR_STATE=tempfile.mkdtemp(prefix='agent-pair-four-state-'),
                   WORKSPACE_TMUX_SOCKET='agent-pair-four-none-' + uuid.uuid4().hex[:6], AGENT_PAIR_PROTOCOL='legacy')
        env.pop('DISPLAY', None)
        env.pop('WAYLAND_DISPLAY', None)
        self.addCleanup(shutil.rmtree, env['AGENT_PAIR_STATE'], ignore_errors=True)
        four = [sys.executable, str(PAIR), 'join', '--orchestrator-pane', '%1', '--researcher-pane', '%2', '--auditor-pane',
                '%3', '--coder-pane', '%4']
        result = subprocess.run(four, env=dict(env, AGENT_PAIR_FOUR_PROTOCOL='2'), capture_output=True, text=True,
                                stdin=subprocess.DEVNULL, timeout=30)
        self.assertNotEqual(result.returncode, 0)
        self.assertIn('need a task', result.stderr)                   # version 2 still needs one
        result = subprocess.run(four, env=env, capture_output=True, text=True, stdin=subprocess.DEVNULL, timeout=30)
        self.assertNotEqual(result.returncode, 0)
        self.assertNotIn('need a task', result.stderr)                # version 3 may start without one (amendment 1)
        self.assertIn('is not an open pane', result.stderr)
        result = subprocess.run([sys.executable, str(PAIR), 'join', '--task', 'T', '--orchestrator-pane', '%1',
                                 '--researcher-pane', '%2', '--auditor-pane', '%3'], env=env, capture_output=True,
                                text=True, stdin=subprocess.DEVNULL, timeout=30)
        self.assertNotEqual(result.returncode, 0)
        self.assertIn('one running pane each', result.stderr)


if __name__ == '__main__':
    unittest.main(verbosity=2)
