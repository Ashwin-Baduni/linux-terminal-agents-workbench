#!/usr/bin/env python3
"""Version 4 sessions of both shapes end to end, through the installed entry points: `agent-pair start` and `join
--protocol 4`, the relay process, the Workspace's hook for joined agents, `agent-pair revive`, `status` and
`control ... answer --question N`, with stand-in agents (tests/agents/fake_agent.py) on a private tmux server.

  - Cancel in the start form makes no session;
  - a blank task gives one activation after every READY, and neither a READY again nor a reopen gives another;
  - a task given is the one numbered root;
  - a task too long for one command argument arrives whole from a file, in every shape;
  - a version 4 pair's status has no rounds, and its questions have numbers an answer names.

The sessions need a staged agent-pair that runs version 4 (dispatch's runtime adapter); where it has none, those tests
skip and release mode fails on the skip. Run: the selection suite (a few minutes once they run)."""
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

HERE = Path(__file__).resolve().parent
TESTS = HERE.parents[1]
for path in (TESTS, TESTS / 'agents'):
    if str(path) not in sys.path:
        sys.path.insert(0, str(path))
import support  # noqa: E402
import four_harness as base  # noqa: E402

HOME = support.home()   # the staged home, never the real one
PAIR = base.PAIR
PAIR_ROLES = ('orchestrator', 'coder')
THREE_ROLES = ('orchestrator', 'researcher', 'coder')
FOUR_ROLES = base.ORDER
TASK = 'Count the rows of data/input.csv.'
ACTIVATION = 'The relay is ready.'
FAKES = {'orchestrator': 'top', 'researcher': 'researcher', 'auditor': 'auditor', 'coder': 'coder'}   # log folders


def version_4_runs():
    """Whether the staged agent-pair runs version 4: its dispatch knows both shapes, as its launcher loads it."""
    lib = HOME / '.local/share/workbench/lib'
    current = lib / 'current'
    folder = os.path.realpath(current) if os.path.lexists(current) else str(lib)
    code = ('import sys; sys.path.insert(0, sys.argv[1]); from wb_relay.dispatch import policy_for; '
            "[policy_for({'shape': shape, 'protocol': 4}) for shape in ('pair', 'four')]")
    return subprocess.run([sys.executable, '-c', code, folder], capture_output=True, timeout=60).returncode == 0


V4 = version_4_runs()
NEEDS = ('needs a staged agent-pair that runs version 4: the runtime adapter (wb_relay.runtime.adapter.Route4) and '
         "dispatch's ('pair', 4) and ('four', 4)")


class Cancel(unittest.TestCase):
    """Cancel makes no session: nothing is written before the person says Start."""

    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix='v4-cancel-'))
        self.addCleanup(shutil.rmtree, self.tmp, ignore_errors=True)
        (self.tmp / 'project').mkdir()
        tools = self.tmp / 'bin'
        tools.mkdir()
        self.dialogs = self.tmp / 'dialogs.log'
        # The person presses Cancel: in the own dialog's first step (its stand-in keeps the request and answers 1), or,
        # where the own dialog cannot run (LISTBOX_EXIT=3), in zenity's form.
        (tools / 'zenity').write_text(f'#!/bin/sh\necho "$*" >> {shlex.quote(str(self.dialogs))}\nexit 1\n')
        (tools / 'zenity').chmod(0o755)
        (tools / 'listbox.py').write_text('import os, sys\n'
                                          f'open({str(self.dialogs)!r}, "a").write(sys.stdin.read() + "\\n")\n'
                                          'sys.exit(int(os.environ.get("LISTBOX_EXIT", "1")))\n')
        self.socket = str(self.tmp / 'tmux.sock')
        self.env = {k: v for k, v in os.environ.items() if k not in ('TMUX', 'TMUX_PANE')}
        self.env.update(AGENT_PAIR_STATE=str(self.tmp / 'state'), AGENT_PAIR_BIN=str(PAIR), WORKSPACE_TMUX_SOCKET=self.socket,
                        AGENT_PAIR_CONTROLS_ROOT=str(self.tmp / 'controls'), PATH=str(tools) + ':' + os.environ['PATH'],
                        WORKSPACE_LISTBOX=str(tools / 'listbox.py'))

    def sessions(self):
        listed = subprocess.run(['tmux', '-S', self.socket, 'list-sessions'], capture_output=True, text=True)
        return listed.stdout.splitlines() if listed.returncode == 0 else []

    def test_cancel_in_the_start_form_makes_no_session(self):
        for how, extra in (('the command line', {}), ('no option', {}), ('the form', {'LISTBOX_EXIT': '3'})):
            with self.subTest(how):
                self.dialogs.unlink(missing_ok=True)
                args = ['start', '--folder', str(self.tmp / 'project')] + (['--protocol', '4'] if how == 'the command line' else [])
                result = subprocess.run([sys.executable, str(PAIR), *args], env=dict(self.env, **extra), capture_output=True,
                                        text=True, stdin=subprocess.DEVNULL, timeout=60)
                self.assertEqual(result.returncode, 0, result.stderr)
                asked = self.dialogs.read_text()                                  # what was shown, and cancelled
                self.assertIn('"New pair window"', asked)
                self.assertEqual('--forms' in asked, how == 'the form')
                self.assertEqual(list((self.tmp / 'state').glob('pairs/*')), [])   # no relay folder
                self.assertFalse((self.tmp / 'controls').exists())                 # no reference files written
                self.assertEqual(self.sessions(), [])                              # no window
                self.assertEqual(result.stdout, '')


class Sessions(unittest.TestCase):
    """Stand-in Claudes joined as a version 4 relay, through `agent-pair join --protocol 4` (the Workspace hook passes
    their turns on, as for any joined Claude)."""
    setUp_base, tearDown = base.FourWithFakes.setUp, base.FourWithFakes.tearDown
    tmux, cli, agent, window = base.FourWithFakes.tmux, base.FourWithFakes.cli, base.FourWithFakes.agent, base.FourWithFakes.window
    status, log, wait_for = base.FourWithFakes.status, base.FourWithFakes.log, base.FourWithFakes.wait_for
    prompts, heard = base.FourWithFakes.prompts, base.FourWithFakes.heard

    def setUp(self):
        if not V4:
            self.skipTest(NEEDS)
        self.setUp_base()
        self.env['AGENT_PAIR_CONTROLS_ROOT'] = str(self.tmp / 'controls')

    def join(self, roles, task, plans=None, task_file=None):
        """Stand-ins in one window, joined under version 4. Each answers READY to its brief, then follows its plan
        (default: PAIR-NOTHING)."""
        plans = plans or {}
        commands = [self.agent('orchestrator', FAKES[role], {'orchestrator': plans.get(role, ['READY', 'PAIR-NOTHING'])})
                    for role in roles]
        panes = self.window(*commands)
        args = ['join', '--protocol', '4', *(['--task-file', task_file] if task_file else ['--task', task])]
        shape = {2: 'pair', 3: 'three', 4: 'four'}[len(roles)]
        if shape == 'three':
            args += ['--shape', 'three']
        for role, pane in zip(roles, panes):
            args += ['--' + role + '-pane', pane]
        self.relay = Path(self.cli(*args).stdout.strip())
        config = json.loads((self.relay / 'config.json').read_text())
        self.assertEqual((config['protocol'], config['controls']),
                         (4, str((self.tmp / 'controls').resolve() / 'v4' / shape)))
        return dict(zip(roles, panes))

    def top_heard(self):
        return self.prompts('top', 'orchestrator')

    def activations(self):
        return sum(prompt.count(ACTIVATION) for prompt in self.top_heard())

    def wait_until(self, check, what, timeout=90):
        deadline = time.monotonic() + timeout
        while time.monotonic() < deadline:
            if check():
                return
            time.sleep(0.3)
        self.fail(f'Timed out waiting for {what}\n--- relay.log\n{self.log()}')

    # --- a blank task --------------------------------------------------------------------------------------------
    def blank(self, roles):
        panes = self.join(roles, '')
        self.wait_until(lambda: self.activations() >= 1, 'the activation')
        self.assertTrue(all(self.status().get(f'{role}_ready') for role in roles), self.status())
        for role in roles:   # every member had its brief and answered READY before the orchestrator heard anything
            first = [e for e in self.heard(self.tmp / FAKES[role] / 'fake-orchestrator.jsonl') if e['kind'] == 'reply'][0]
            self.assertEqual(first['text'], 'READY', role)
        heard = self.top_heard()
        self.assertEqual([ACTIVATION in prompt for prompt in heard[:2]], [False, True])   # its brief, then the activation
        time.sleep(3)
        self.assertEqual(self.activations(), 1)
        return panes

    def test_a_blank_pair_gives_one_activation_after_every_ready(self):
        self.blank(PAIR_ROLES)

    def test_a_blank_four_gives_one_activation_after_every_ready(self):
        self.blank(FOUR_ROLES)

    # --- READY again, and a reopen ----------------------------------------------------------------------------------
    def again_and_reopened(self, roles):
        last = roles[-1]
        plans = {last: ['READY', 'READY', 'PAIR-NOTHING']}
        panes = self.join(roles, '', plans)
        self.wait_until(lambda: self.activations() == 1, 'the activation')
        before = len(self.prompts(FAKES[last], 'orchestrator'))
        self.tmux('send-keys', '-t', panes[last], '/compact', 'Enter')            # its conversation compacted: brief again
        self.wait_until(lambda: len(self.prompts(FAKES[last], 'orchestrator')) > before, f'the brief again for the {last}')
        time.sleep(3)
        self.assertEqual(self.activations(), 1, 'a READY again gave another activation')
        status = self.wait_for(lambda s: len(s.get('sessions') or {}) == len(roles), 60, 'every session known')
        sessions = status['sessions']
        # The reopened agents read their plan from the folder (fake_agent.py).
        (self.project / 'fake-plan.json').write_text(json.dumps({'orchestrator': ['PAIR-NOTHING'],
                                                                  'coder_script': ['PAIR-NOTHING']}))
        self.tmux('kill-session', '-t', 'work')                                   # the window closes
        time.sleep(1.5)
        fresh = self.window(*['bash --norc --noprofile'] * (len(roles) + 1))
        args = ['revive', self.relay, '--relay', fresh[-1]]
        for role, pane in zip(roles, fresh):
            args += ['--member', f'{role}={pane}', '--member-session', f'{role}={sessions[role]}']
        self.cli(*args)
        self.wait_for(lambda s: s.get('mode') == 'paused', 30, 'the reopened relay, paused')
        self.wait_until(lambda: all({'kind': 'resumed', 'text': sessions[role]} in
                                    self.heard(self.relay / f'fake-{role}.jsonl') for role in roles), 'every member back')
        config = json.loads((self.relay / 'config.json').read_text())
        self.assertEqual(config['panes'], dict(zip(roles, fresh)))
        self.cli('resume', self.relay)
        time.sleep(4)
        reopened = [e['text'] for e in self.heard(self.relay / 'fake-orchestrator.jsonl') if e['kind'] == 'prompt']
        self.assertEqual(sum(prompt.count(ACTIVATION) for prompt in reopened), 0, 'a reopen gave another activation')
        self.assertEqual(self.activations(), 1)

    def test_a_pair_hears_no_second_activation_after_ready_again_or_a_reopen(self):
        self.again_and_reopened(PAIR_ROLES)

    def test_a_four_hears_no_second_activation_after_ready_again_or_a_reopen(self):
        self.again_and_reopened(FOUR_ROLES)

    # --- a task given ---------------------------------------------------------------------------------------------
    def tasked(self, roles):
        self.join(roles, TASK)
        self.wait_until(lambda: any(TASK in prompt for prompt in self.top_heard()), 'the task')
        status = self.wait_for(lambda s: s.get('open'), 30, 'the open task')
        self.assertEqual([(item['number'], item['kind']) for item in status['open']], [(1, 'task')])
        time.sleep(3)
        heard = ' '.join(self.top_heard())
        self.assertEqual(heard.count(TASK), 1)
        self.assertEqual(heard.count('· the task #'), 1)
        self.assertIn('· the task #1]', heard)
        self.assertEqual(self.activations(), 0)                                  # a task, so no activation
        return status

    def test_a_pair_with_a_task_has_one_numbered_root(self):
        self.tasked(PAIR_ROLES)
        shown = self.cli('status', self.relay).stdout
        self.assertNotIn('round', shown)                                         # a version 4 pair has no rounds
        self.assertTrue(shown.startswith('Agent pair '), shown)

    def test_four_with_a_task_have_one_numbered_root(self):
        self.tasked(FOUR_ROLES)

    # --- a task longer than one command argument may be (131,072 bytes) -------------------------------------------
    def long_task(self, roles):
        brief = 'Build the simulator · step by step.\n' * 5000 + 'Begin.'
        self.assertGreater(len(brief.encode()), 131072)
        file = self.tmp / 'brief.txt'
        file.write_text(brief, encoding='utf-8')
        self.join(roles, None, task_file=file)
        self.wait_for(lambda s: s.get('open'), 60, 'the open task')
        self.wait_until(lambda: any('· the task #1]' in prompt for prompt in self.top_heard()), 'the task')
        saved = [path.read_text(encoding='utf-8') for path in (self.relay / 'messages').glob('delivery-*.md')]
        self.assertEqual(sum(brief in text for text in saved), 1)                # whole, in the file it is told to read
        self.assertIn(brief, (self.relay / 'conversation.md').read_text(encoding='utf-8'))

    def test_a_pair_gets_a_long_task_whole(self):
        self.long_task(PAIR_ROLES)

    def test_three_get_a_long_task_whole(self):
        self.long_task(THREE_ROLES)

    def test_four_get_a_long_task_whole(self):
        self.long_task(FOUR_ROLES)

    # --- questions ---------------------------------------------------------------------------------------------------
    def test_a_pairs_question_has_a_number_the_answer_names(self):
        self.join(PAIR_ROLES, '', {'orchestrator': ['READY', 'PAIR-REQUEST coder\nCount the rows of data/input.csv.',
                                                    'PAIR-NOTHING'],
                                   'coder': ['READY', 'PAIR-ASK\nShould archived rows count as well?', 'PAIR-NOTHING']})
        self.wait_until(lambda: self.activations() == 1, 'the activation')
        status = self.wait_for(lambda s: (s.get('question') or {}).get('text'), 90, 'the question')
        question = status['question']
        self.assertEqual(question['by'], 'coder')
        self.assertIsInstance(question['id'], int)
        answer = self.tmp / 'answer.txt'
        answer.write_text('Yes, count them.')
        self.cli('control', self.relay, 'answer', '--text-file', answer, '--question', question['id'])
        self.wait_until(lambda: any('Yes, count them.' in p for p in self.prompts('coder', 'orchestrator')), 'the answer')
        self.assertFalse(any('Yes, count them.' in p for p in self.top_heard()))


if __name__ == '__main__':
    unittest.main(verbosity=2)
