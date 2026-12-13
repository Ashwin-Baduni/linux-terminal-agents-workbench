#!/usr/bin/env python3
"""A version 4 pair whose coder is the stand-in agent in its Codex mode, end to end: `agent-pair start --protocol 4`
launches both members on a private tmux server, the relay process types each its short brief, and the Codex-mode
stand-in reports its turns through the hooks a launched Codex gets (no Claude settings, no turn names). The request
is received by the coder's own turn and settled by its end; the orchestrator's PAIR-DONE ends the relay.

It needs a staged agent-pair that runs version 4 (dispatch's ('pair', 4)); without one it skips, and release mode
fails on the skip. Run: python3 tests/relay/runtime/test_codex_fake.py (under a minute once it runs)."""
import json
import os
from pathlib import Path
import subprocess
import sys
import unittest

HERE = Path(__file__).resolve().parent
TESTS = HERE.parents[1]
for path in (TESTS, TESTS / 'agents'):
    if str(path) not in sys.path:
        sys.path.insert(0, str(path))
import support  # noqa: E402

HOME = support.home()   # the staged home, never the real one
import test_offline as offline  # noqa: E402  (a module, so its own tests are not collected here)


def version_4_runs():
    """Whether the staged agent-pair runs version 4: its dispatch knows the pair, as its launcher loads it."""
    lib = HOME / '.local/share/workbench/lib'
    current = lib / 'current'
    folder = os.path.realpath(current) if os.path.lexists(current) else str(lib)
    code = ('import sys; sys.path.insert(0, sys.argv[1]); from wb_relay.dispatch import policy_for; '
            "policy_for({'shape': 'pair', 'protocol': 4})")
    return subprocess.run([sys.executable, '-c', code, folder], capture_output=True, timeout=60).returncode == 0


V4 = version_4_runs()


class CodexCoder(offline.PairTest):
    def setUp(self):
        if not V4:
            self.skipTest("needs a staged agent-pair that runs version 4 (dispatch's ('pair', 4))")
        super().setUp()
        self.env['AGENT_PAIR_CONTROLS_ROOT'] = str(self.tmp / 'controls')

    def test_a_launched_codex_coder_takes_a_request_and_its_reply_ends_the_relay(self):
        plan = {'orchestrator': ['READY', 'PAIR-REQUEST coder\nCreate a.txt. MARK-STEP', 'Checked.\nPAIR-DONE\nAll verified.']}
        result = subprocess.run([offline.PAIR, 'start', '--detached', '--protocol', '4', '--folder', self.project,
                                 '--orchestrator', 'claude:claude-opus-5-5', '--coder', 'codex:gpt-6-luna',
                                 '--task', 'Build the thing.'], env=dict(self.env, FAKE_PLAN=json.dumps(plan)),
                                capture_output=True, text=True, timeout=60)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.pair = Path(result.stdout.strip())
        status = self.wait_for(lambda s: s.get('mode') == 'stopped', timeout=90, what='the end of the relay')
        self.assertEqual((status['protocol'], status['reason'], status['end_reason']), (4, 'done', 'done'))
        coder = self.prompts('coder')
        self.assertIn('Reply READY', coder[0])                     # its short brief: the long one is its instructions
        self.assertEqual(sum('MARK-STEP' in prompt for prompt in coder), 1)
        self.assertIn('Done: Create a.txt. MARK-STEP', ' '.join(self.prompts('orchestrator')))
        events = [json.loads(p.read_text()) for p in sorted((self.pair / 'events' / 'done').glob('*.json'))]
        starts = [e for e in events if e.get('role') == 'coder' and e['hook_event_name'] == 'UserPromptSubmit']
        self.assertTrue(starts and all(e.get('session_id') for e in starts))   # Codex's hooks name the session
        sys.path.insert(0, str(Path(os.path.realpath(HOME / '.local/share/workbench/lib/current'))))
        from wb_relay.runtime.journal import journal_view
        view = journal_view(self.pair)
        request = next(d for d in view['deliveries'] if 'MARK-STEP' in d['body'])
        attempt = request['attempts'][-1]
        self.assertEqual((len(request['attempts']), attempt['state'], attempt['settled_by']['role']), (1, 'settled', 'coder'))
        self.assertIn('MARK-STEP', attempt['settled_by']['prompt'])
        self.assertEqual([i['state'] for i in view['items']], ['answered', 'answered'])   # the task closed by DONE too


if __name__ == '__main__':
    unittest.main(verbosity=2)
