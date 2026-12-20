#!/usr/bin/env python3
"""The agreement between agent-budget's claims and the relay's readers (decision: jobs-in-a-measured-pool).

The staged agent-budget places real child processes in a stand-in pool; the relay's own readers read their claims:
this checkout's library and the two generations relays may still hold (v4.1.1 and v4.1.3, taken from git, never
from the installed home). Covered: the claim's shape, pane and server attribution, another relay in the same folder,
a busy job and a sleeping one, completion, death by a signal and workers left behind, for the pair, the three, the
four and an older claim without a pane. The PC shutdown is never switched on; nothing here can power anything off.
Run: tests/run.py budget (or this file directly)."""
import json
import os
from pathlib import Path
import shutil
import signal
import subprocess
import sys
import tempfile
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
sys.path.insert(0, str(Path(__file__).resolve().parent))
import support  # noqa: E402
import test_agent_budget_pool as pool_fakes  # noqa: E402  (the stand-ins only; its tests are not collected here)

TOOL = pool_fakes.TOOL
# The generations a running relay may hold: the pinned releases, read from git.
GENERATIONS = {'v4.1.1': 'eb225d0', 'v4.1.3': '996b975'}
SERVER, OTHER_SERVER = '/tmp/tmux-contract/relay-a', '/tmp/tmux-contract/relay-b'

READER = r'''
import json, os, sys, time, types
sys.path.insert(0, sys.argv[1])
from wb_relay import shutdown
from wb_relay.legacy import runtime
configs = json.loads(sys.argv[2])
out = {'budget': shutdown.budget_jobs()}
stubs = {name: types.SimpleNamespace(config=config, say=lambda *a, **k: None) for name, config in configs.items()}
for name, stub in stubs.items():
    out[name] = sorted(job['pid'] for job in runtime.Relay.pair_jobs(stub))
working = types.SimpleNamespace(config={}, say=lambda *a, **k: None)
for _ in range(3):              # the relay's own rule: processor time within JOB_IDLE (scaled down here)
    out['working'] = sorted(job['pid'] for job in runtime.Relay.working_jobs(working))
    time.sleep(1.6)
out['working'] = sorted(job['pid'] for job in runtime.Relay.working_jobs(working))
print(json.dumps(out))
'''


class Contract(unittest.TestCase):
    MODE = 'measure'
    @classmethod
    def setUpClass(cls):
        cls.scratch = Path(tempfile.mkdtemp(prefix='budget-contract-'))
        cls.libraries = {'this checkout': str(support.REPO / 'payload' / 'agents' / 'lib')}
        for name, commit in GENERATIONS.items():
            target = cls.scratch / name
            target.mkdir()
            archive = subprocess.run(['git', '-C', str(support.REPO), 'archive', commit, 'payload/agents/lib'],
                                     capture_output=True, check=True).stdout
            subprocess.run(['tar', '-x', '-C', str(target)], input=archive, check=True)
            cls.libraries[name] = str(target / 'payload' / 'agents' / 'lib')

    @classmethod
    def tearDownClass(cls):
        shutil.rmtree(cls.scratch, ignore_errors=True)

    def setUp(self):
        fixture = pool_fakes.Pool('test_markers_for_each_exit')
        fixture.MODE = self.MODE
        fixture.setUp()
        self.addCleanup(fixture.doCleanups)
        self.fixture, self.work = fixture, fixture.work
        self.claims = self.work / 'state' / 'agent-claims'
        self.folder = self.work / 'project'
        self.folder.mkdir()

    def start(self, command, pane=None, server=SERVER, what='job'):
        env = {'AGENT_BUDGET_PACE': '1,60,10,2,30,900'}
        if pane:
            env.update(TMUX=f'{server},1,0', TMUX_PANE=pane)
        else:
            env.update(TMUX='', TMUX_PANE='')
        return self.fixture.start('run', '--agent', 'claude', '--ram', '1', '--threads', '1', '--what', what, '--',
                                  *command, env=env, cwd=self.folder)

    def read(self, library, configs):
        env = {**self.fixture.env, 'AGENT_PAIR_CLAIMS': str(self.claims), 'AGENT_PAIR_TIME_SCALE': '0.003',
               'TMUX': f'{SERVER},1,0'}
        result = subprocess.run([sys.executable, '-I', '-c', READER, library, json.dumps(configs)], env=env,
                                capture_output=True, text=True, timeout=60)
        self.assertEqual(result.returncode, 0, result.stderr)
        return json.loads(result.stdout)

    def shapes(self, pane):
        return {
            'pair': {'folder': str(self.folder), 'panes': {'coder': pane, 'reviewer': '%90'}},
            'three': {'folder': str(self.folder), 'panes': {'coder': pane, 'orchestrator': '%91', 'researcher': '%92'}},
            'four': {'folder': str(self.folder), 'panes': {'coder': pane, 'reviewer': '%93', 'orchestrator': '%94',
                                                           'researcher': '%95'}},
        }

    def test_every_generation_reads_the_jobs_alike(self):
        busy = self.start(['python3', '-c', 'import time\nend = time.time() + 40\nwhile time.time() < end: pass'],
                          pane='%11', what='busy')
        sleeper = self.start(['sleep', '40'], pane='%11', what='sleeping')
        neighbour = self.start(['sleep', '40'], pane='%22', what="the other relay's")
        elsewhere = self.start(['sleep', '40'], pane='%11', server=OTHER_SERVER, what='another server')
        older = self.start(['sleep', '40'], what='no pane')
        everyone = sorted(p.pid for p in (busy, sleeper, neighbour, elsewhere, older))
        self.assertTrue(self.fixture.wait_for(lambda: len(list(self.claims.glob('*.claim'))) == 5))
        self.assertTrue(self.fixture.wait_for(lambda: all(self.fixture.children(p.pid) for p in (busy, sleeper))))
        configs = {f'{shape} A': config for shape, config in self.shapes('%11').items()}
        configs.update({f'{shape} B': config for shape, config in self.shapes('%22').items()})
        for name, library in self.libraries.items():
            with self.subTest(name):
                seen = self.read(library, configs)
                jobs = {job['pid']: job for job in seen['budget']}
                self.assertEqual(sorted(jobs), everyone)
                for job in jobs.values():
                    self.assertIsInstance(job['start'], int)
                    self.assertEqual(job['cwd'], str(self.folder))
                    self.assertGreaterEqual(job['ticks'], 0)
                    for key in ('what', 'cmd', 'started', 'agent', 'pane', 'tmux'):
                        self.assertIn(key, job)
                self.assertEqual(jobs[busy.pid]['tmux'], SERVER)
                for shape in ('pair', 'three', 'four'):
                    self.assertEqual(seen[f'{shape} A'], sorted([busy.pid, sleeper.pid, older.pid]), shape)
                    self.assertEqual(seen[f'{shape} B'], sorted([neighbour.pid, older.pid]), shape)
                self.assertEqual(seen['working'], [busy.pid])   # a sleeping job stops keeping the PC on; the busy one does not

    def test_completion_signals_and_workers_leave_no_claim(self):
        done = self.start(['sh', '-c', 'exit 0'], pane='%11')
        self.assertEqual(done.wait(timeout=30), 0)
        killed = self.start(['sleep', '40'], pane='%11')
        self.assertTrue(self.fixture.wait_for(lambda: self.fixture.children(killed.pid)
                                              and self.fixture.comm(self.fixture.children(killed.pid)[0]) == 'sleep'))
        os.kill(self.fixture.children(killed.pid)[0], signal.SIGKILL)
        _, err = killed.communicate(timeout=30)
        self.assertEqual(killed.returncode, 128 + signal.SIGKILL)
        self.assertIn('ended: signal SIGKILL', err)
        self.assertNotIn('for memory', err)                      # 137 alone is not called a memory kill
        worker_pid = self.work / 'worker.pid'
        leader = self.start(['sh', '-c', f'sleep 30 & echo $! > {worker_pid}; exit 0'], pane='%11')
        self.assertEqual(leader.wait(timeout=30), 0)
        worker = int(worker_pid.read_text())
        self.addCleanup(lambda: os.kill(worker, signal.SIGKILL) if Path(f'/proc/{worker}').exists() else None)
        for name, library in self.libraries.items():
            with self.subTest(name):
                self.assertEqual(self.read(library, {})['budget'], [])
        self.assertEqual(list(self.claims.glob('*.claim')), [])



class ContractWalls(Contract):
    """The same readers, with every job behind its own wall (decision: a-wall-per-job): the claim file keeps its shape,
    so each relay generation reads the jobs alike in either mode."""
    MODE = 'enforce'


if __name__ == '__main__':
    unittest.main(verbosity=2)
