#!/usr/bin/env python3
"""agent-budget's wall per job (decision: a-wall-per-job): the formula and its rounding, the reservations under one
lock, admission by walls, the mode and the read-back before the go, the end line at the level the evidence supports,
learning sizes, and the advice. The stand-ins of test_agent_budget_pool are used: nothing reaches the real service
manager, and every workload is tiny. Run: tests/run.py budget (or this file directly)."""
import json
import os
from pathlib import Path
import select
import signal
import stat
import subprocess
import sys
import tempfile
import time
import types
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parent))
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import test_agent_budget_pool as pool_fakes  # noqa: E402

GIB = 1024 ** 3
MIB = 1024 ** 2
TOOL = pool_fakes.TOOL

# A job that finds its own stand-in scope (the fake lists the job's pid in it) and writes a counter file there.
FIND_SCOPE = ('import glob, os, sys, time\nroot = os.environ["AGENT_BUDGET_CGROUP_ROOT"]\n'
              'me = next(os.path.dirname(f) for f in glob.glob(root + "/**/agentjob-*.scope/cgroup.procs", recursive=True)'
              ' if open(f).read().split() == [str(os.getpid())])\n'
              'def put(name, text):\n    open(os.path.join(me, name), "w").write(text)\n')


def grows_to(gb, then='exit', seconds=1.2):
    """A job whose scope reads gb of anonymous memory for a while, then exits 0 (or is ended by a signal)."""
    tail = {'exit': 'sys.exit(0)', 'kill': 'os.kill(os.getpid(), 9)'}[then]
    return FIND_SCOPE + (f'put("memory.stat", "anon {int(gb * GIB)}\\nfile {3 * GIB}\\nshmem 0\\nkernel {MIB}\\n")\n'
                         f'time.sleep({seconds})\n{tail}\n')


class Formula(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tool = pool_fakes.load_tool()

    def test_the_wall_is_the_claim_plus_a_quarter_at_least_half_a_gib(self):
        t = self.tool
        cases = [(0, 512, 0), (0.001, 2 + 512, 1), (1, 1024 + 512, 103), (2, 2048 + 512, 205), (2.5, 2560 + 640, 256),
                 (5.5, 5632 + 1408, 564), (6, 6144 + 1536, 615), (15, 15360 + 3840, 1536)]
        for claim, wall, swap in cases:
            with self.subTest(claim=claim):
                self.assertEqual(t.wall_mib(claim), wall)
                self.assertEqual(t.swap_mib(claim), swap)
                self.assertEqual(t.wall_mib(claim) * MIB % os.sysconf('SC_PAGE_SIZE'), 0)   # whole pages
        self.assertEqual(t.wall_mib(5.5) * MIB / GIB, 6.875)
        # below 2 GiB the half GiB is more than a quarter; above it the quarter is
        self.assertGreater(t.wall_mib(1.9) - t.mib_up(1.9), t.mib_up(1.9) / 4)
        self.assertEqual(t.wall_mib(4) - t.mib_up(4), 1024)

    def test_learning_takes_the_median_of_the_last_five(self):
        t, now = self.tool, time.time()
        obs = lambda *gb: {'obs': [{'t': now - 100 + i, 'gb': g} for i, g in enumerate(gb)]}
        self.assertEqual(t.learned_figure(obs(5.0), now), (5.0, 1))
        self.assertEqual(t.learned_figure(obs(5.0, 5.2), now), (5.0, 2))         # of two, the lower
        self.assertEqual(t.learned_figure(obs(5.0, 5.2, 5.5), now), (5.2, 3))    # from three, the median
        figure, _ = t.learned_figure(obs(5.0, 5.2, 5.5), now)
        self.assertEqual(t.effective_claim(4, figure), 5.5)                      # the next half GiB above
        self.assertEqual(t.wall_mib(t.effective_claim(4, figure)) * MIB / GIB, 6.875)   # the worked case
        self.assertEqual(t.effective_claim(8, figure), 8)                        # never below the request
        self.assertEqual(t.learned_figure(obs(5, 5, 5, 5, 20), now)[0], 5)       # one outlier does not move it
        self.assertEqual(t.learned_figure(obs(9, 9, 9, 1, 1, 1, 1, 1), now), (1, 5))   # the last five only
        old = {'obs': [{'t': now - 61 * 86400, 'gb': 9.0}, {'t': now - 10, 'gb': 3.0}]}
        self.assertEqual(t.learned_figure(old, now), (3.0, 1))                   # ageing
        self.assertEqual(t.learned_figure({}, now), (None, 0))

    def test_a_kind_is_the_program_its_script_and_its_folder(self):
        t = self.tool
        here, other = tempfile.mkdtemp(), tempfile.mkdtemp()
        self.assertIsNone(t.job_kind(['sh', '-c', 'x'], here)[0])
        self.assertIsNone(t.job_kind(['python3', '-c', 'x'], here)[0])
        self.assertIn('--kind', t.job_kind(['python3', '-c', 'x'], here)[1])
        script = t.job_kind(['python3', 'train.py', '--epochs', '3'], here)[0]
        self.assertEqual(script, t.job_kind(['python3', 'train.py', '--epochs', '9'], here)[0])
        self.assertNotEqual(script, t.job_kind(['python3', 'train.py'], other)[0])
        self.assertNotEqual(script, t.job_kind(['python3', 'eval.py'], here)[0])
        self.assertEqual(t.job_kind(['python3', '-m', 'pkg.x'], here)[0], t.job_kind(['python3', '-m', 'pkg.x', 'a'], here)[0])
        self.assertEqual(t.job_kind(['sh', '-c', 'x'], here, 'embed')[0], t.job_kind([], here, 'embed')[0])
        self.assertRegex(script, r'^[0-9a-f]{20}$')                              # a hash only

    def test_the_end_line_says_only_what_the_evidence_supports(self):
        t, wall = self.tool, 2560 * MIB
        line, level = t.explain_end(-9, 'oom-kill', 1, 0, wall, wall, 3 * MIB)
        self.assertEqual(level, 1)
        self.assertIn('hit its own memory wall', line)
        self.assertIn('peak 2.5 GB against its wall of 2.5 GB', line)
        self.assertEqual(t.explain_end(-9, 'oom-kill', 0, 1, wall, wall, None)[1], 1)   # below the pool, at the wall
        line, level = t.explain_end(-9, 'oom-kill', 0, 1, wall // 2, wall, None)       # an event elsewhere
        self.assertEqual(level, 2)
        self.assertIn('which limit is not known', line)
        self.assertEqual(t.explain_end(-9, 'oom-kill', 0, 0, None, wall, None)[1], 2)
        self.assertEqual(t.explain_end(-9, 'success', 0, 0, wall, wall, None), ('signal SIGKILL', 3))
        self.assertEqual(t.explain_end(137, None, 0, 0, None, None, None), ('exit 137', 3))   # a plain 137 is no evidence
        self.assertEqual(t.explain_end(-9, None, 5, 5, wall, wall, None), ('signal SIGKILL', 3))   # no result, no claim


class Sums(unittest.TestCase):
    """Admission by walls, with the numbers of the plan."""

    @classmethod
    def setUpClass(cls):
        cls.tool = pool_fakes.load_tool()

    def st(self, avail=60, reserved=0, residual=0, swap=0, pending=0):
        return {'stop': [], 'block': [], 'mode': 'enforce', 'left': {'ram': 20, 'vram': 20, 'swap': 20, 'threads': 14},
                'pending': {'ram': pending * GIB, 'vram': 0}, 'sys': {'avail': avail, 'gpu': None},
                'pool': {'reserved': (reserved + residual) * GIB, 'residual_ram': residual * GIB, 'swap_allowances': swap * GIB,
                         'live_scopes': set()}}

    def ask(self, ram):
        return types.SimpleNamespace(ram=ram, vram=0.0, threads=1)

    def test_the_free_check_uses_the_wall(self):
        why = self.tool.refusal_reasons(self.st(avail=10), self.ask(6), None, 6)
        self.assertEqual(len(why), 1, why)
        self.assertIn('its wall of 7.5 GB does not fit what is free', why[0])
        self.assertEqual(self.tool.refusal_reasons(self.st(avail=10), self.ask(4), None, 4), [])   # wall 5, 5 left
        # a running job's room up to its wall is not free
        self.assertTrue(self.tool.refusal_reasons(self.st(avail=10, pending=1.5), self.ask(4), None, 4))

    def test_the_walls_and_the_slack_fit_the_budget(self):
        refused = self.tool.refusal_reasons(self.st(reserved=12), self.ask(6), None, 6)
        self.assertEqual(len(refused), 1)
        self.assertIn('the pool is full for this job: its wall is 7.5 GB', refused[0])
        self.assertIn('so a wall of 6.8 GB fits now', refused[0])
        self.assertEqual(self.tool.refusal_reasons(self.st(reserved=12), self.ask(5), None, 5), [])   # 12+1.25+6.25
        refused = self.tool.refusal_reasons(self.st(reserved=10, residual=3), self.ask(5), None, 5)
        self.assertIn('earlier jobs left 3.0 GB charged to the pool', refused[0])

    def test_the_swap_allowances_fit(self):
        refused = self.tool.refusal_reasons(self.st(swap=1.9), self.ask(2), None, 2)
        self.assertIn('its swap allowance of 205 MiB does not fit', refused[0])
        self.assertEqual(self.tool.refusal_reasons(self.st(swap=1.7), self.ask(2), None, 2), [])

    def test_what_a_clean_pool_takes(self):
        st = self.st()
        self.assertEqual(self.tool.largest_claim(st), 15.0)        # one claim of 15 GiB
        self.assertGreaterEqual(self.tool.largest_claim(st, 3), 5.0)   # three of 5
        self.assertLess(self.tool.largest_claim(st, 10), 1.5)       # ten of 1.5 do not fit

    def test_measure_keeps_the_old_sums(self):
        st = dict(self.st(avail=12), mode='measure', left={'ram': 10, 'vram': 20, 'swap': 20, 'threads': 14})
        self.assertEqual(self.tool.refusal_reasons(st, self.ask(8), None), [])   # no wall in measure


class Walls(pool_fakes.Pool):
    MODE = 'enforce'
    # Pool's own tests run in its file, in measure mode; only its fixtures are used here.
    for _name in [n for n in dir(pool_fakes.Pool) if n.startswith('test_')]:
        locals()[_name] = None
    del _name

    def ledger(self):
        folder = self.work / 'state' / 'agent-budget-reservations'
        return sorted(folder.glob('*.json')) if folder.is_dir() else []

    def scopes(self):
        root = self.work / 'cgroup' / f'user.slice/user-{pool_fakes.UID}.slice/user@{pool_fakes.UID}.service/{pool_fakes.SLICE}'
        return sorted(root.glob('agentjob-*.scope'))

    def settings(self, **values):
        path = self.work / 'settings.json'
        path.write_text(json.dumps(values))
        return {'AGENT_BUDGET_SETTINGS': str(path)}

    # --- the wall is set and read back before the go -------------------------------------------------------------------
    def test_a_job_runs_behind_its_own_wall(self):
        result = self.tool('run', '--agent', 't', '--ram', '2', '--threads', '1', '--', 'python3', '-c',
                           FIND_SCOPE + 'print(open(os.path.join(me, "memory.max")).read().strip(), os.environ["AGENT_BUDGET_RAM_GB"])')
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(result.stdout.split(), [str(2560 * MIB), '2'])
        self.assertIn('its memory wall is 2.5 GB (the claim and its buffer), swap 205 MiB', result.stderr)
        args = json.loads(self.log.read_text().splitlines()[-1])
        self.assertIn('MemoryMax=2560M', args)
        self.assertIn('MemorySwapMax=205M', args)
        self.assertIn('OOMPolicy=kill', args)
        self.assertFalse(any('MemoryHigh' in a or 'MemoryLow' in a for a in args))
        scope = self.scopes()[-1]
        self.assertEqual((scope / 'memory.oom.group').read_text(), '1')
        self.assertEqual((self.ledger(), self.claims()), ([], []))

    def test_enforce_never_starts_a_job_without_its_wall(self):
        cases = [('the wall does not read back', dict(mode='nowall'), 'memory.max reads max'),
                 ('a throttle is set', dict(mode='throttled'), 'memory.high reads 1048576'),
                 ('systemd-run refuses the scope', dict(mode='fail'), 'could not make the scope'),
                 ('the scope lands in another slice', dict(mode='wrongslice'), 'not in the installed'),
                 ('the pool carries a limit', dict(mode='limit'), 'carries a limit'),
                 ('the slice was made on the spot', dict(env={'FAKE_FRAGMENT': ''}), 'not the installed pool'),
                 ('the pool is not installed', dict(env={'AGENT_BUDGET_SLICE_FILE': str(self.work / 'none.slice')}), 'missing')]
        for name, kwargs, words in cases:
            with self.subTest(name):
                self.marker.unlink(missing_ok=True)
                kwargs.setdefault('env', {})['AGENT_BUDGET_PLACE_SECONDS'] = '1.5'
                result = self.run_marked(**kwargs)
                self.assertEqual(result.returncode, 3, result.stderr)
                self.assertEqual(self.markers(), 0, result.stderr)
                self.assertIn('its own memory wall could not be set and checked', result.stderr)
                self.assertIn(words, result.stderr)
                self.assertNotIn('outside the pool', result.stderr)                      # no fallback
                self.assertEqual((self.claims(), self.ledger()), ([], []))

    def test_an_invalid_mode_starts_nothing(self):
        (self.work / 'config' / 'mode').write_text('enforced\n')
        result = self.run_marked()
        self.assertEqual((result.returncode, self.markers(), self.placements()), (3, 0, 0))
        self.assertIn('neither enforce nor measure', result.stderr)
        self.assertEqual(self.tool('check', '--ram', '1', '--threads', '1').returncode, 3)
        self.assertIn('mode: NOT set', self.tool('status', '--quick').stdout)

    def test_the_mode_is_changed_between_jobs_only(self):
        self.assertEqual(self.tool('mode').stdout.strip(), 'agent-budget mode: enforce')
        (self.work / 'config' / 'mode').unlink()
        self.assertEqual(self.tool('mode').stdout.strip(), 'agent-budget mode: enforce')   # the default
        proc = self.start('run', '--agent', 't', '--ram', '1', '--threads', '1', '--', 'sleep', '20')
        self.assertTrue(self.wait_for(lambda: self.ledger() and self.claims()))
        refused = self.tool('mode', 'measure')
        self.assertEqual(refused.returncode, 1)
        self.assertIn('between jobs', refused.stderr)
        proc.terminate()
        proc.communicate(timeout=30)
        self.assertEqual(self.tool('mode', 'measure').returncode, 0)
        self.assertEqual((self.work / 'config' / 'mode').read_text(), 'measure\n')
        self.assertIn('mode: measure', self.tool('status', '--quick').stdout)
        # a refusal never offers the mode as a way out
        self.meminfo(avail_gb=3)
        self.assertNotIn('mode', self.run_marked().stderr.split('job NOT started', 1)[-1])

    # --- one lock: reading, checking and publishing together ---------------------------------------------------------------
    def test_two_callers_with_one_place_left(self):
        """One place left and two callers: the first is held inside the lock between its check and its publishing,
        and the second is seen waiting for the lock (in /proc/locks), never at its own check. No sleeps."""
        seam = self.work / 'seam'
        seam.mkdir()
        os.mkfifo(seam / 'arrive')
        arrive = os.open(seam / 'arrive', os.O_RDWR)
        self.addCleanup(os.close, arrive)
        env = {**self.settings(ram=5, slack=0.5), 'AGENT_BUDGET_TEST_SEAM': str(seam)}
        callers = [self.start('run', '--agent', f'c{n}', '--ram', '2', '--threads', '1', '--', 'sleep', '20', env=env)
                   for n in (1, 2)]
        pids = {c.pid for c in callers}
        pending = []

        def drain(seconds):
            ready, _, _ = select.select([arrive], [], [], seconds)
            if ready:
                pending.extend(line.split() for line in os.read(arrive, 4096).decode().splitlines())
            return bool(pending)

        def arrival():
            self.assertTrue(pending or drain(60), 'no caller reached the seam')
            pid, stage = pending.pop(0)
            return int(pid), stage

        def go(pid, stage):
            with open(seam / f'go-{pid}-{stage}', 'w') as file:
                file.write('go\n')

        def waits_for_lock(pid):
            return any('->' in line and f' {pid} ' in line for line in Path('/proc/locks').read_text().splitlines())

        first, stage = arrival()
        self.assertEqual(stage, 'check')
        second = (pids - {first}).pop()
        go(first, 'check')
        self.assertEqual(arrival(), (first, 'publish'))        # held between its check and its publishing
        self.assertTrue(self.wait_for(lambda: waits_for_lock(second) or drain(0), 30))
        self.assertEqual(pending, [], 'the second caller reached its check while the first held its place unpublished')
        go(first, 'publish')
        self.assertEqual(arrival(), (second, 'check'))
        go(second, 'check')
        loser = next(c for c in callers if c.pid == second)
        _, err = loser.communicate(timeout=30)
        self.assertEqual(loser.returncode, 3, err)
        self.assertIn('the pool is full for this job', err)
        self.assertEqual((len(self.claims()), len(self.ledger())), (1, 1))

    # --- reservations ------------------------------------------------------------------------------------------------------
    def test_the_reservation_is_kept_for_the_job_whatever_else_is_done(self):
        proc = self.start('run', '--agent', 't', '--ram', '3', '--threads', '1', '--', 'sleep', '20')
        self.assertTrue(self.wait_for(lambda: self.ledger() and self.claims()))
        record = json.loads(self.ledger()[0].read_text())
        self.assertEqual((record['wall'], record['swap'], record['requested_gb'], record['mode']),
                         (3840 * MIB, 308 * MIB, 3, 'enforce'))
        self.assertEqual(stat.S_IMODE(self.ledger()[0].stat().st_mode), 0o600)
        self.assertEqual(stat.S_IMODE(self.ledger()[0].parent.stat().st_mode), 0o700)
        self.assertEqual(self.tool('release', str(proc.pid)).returncode, 1)
        self.assertEqual(self.tool('claim', '--pid', str(proc.pid), '--ram', '0', '--threads', '0').returncode, 1)
        self.claims()[0].unlink()                                     # even a claim file removed by hand
        self.assertEqual(self.tool('prune').returncode, 0)
        status = self.tool('status', '--quick').stdout
        self.assertIn('asked RAM 3, booked 3, wall 3.8 GB', status)
        self.assertIn('(protected: its own wall)', status)
        self.assertIn('RAM reserved: 3.8 GB for jobs', status)
        proc.terminate()
        proc.communicate(timeout=30)
        self.assertEqual(self.ledger(), [])

    def test_an_orphan_scope_keeps_its_whole_wall(self):
        worker = subprocess.Popen(['sleep', '30'])
        self.addCleanup(worker.wait)
        self.addCleanup(worker.kill)
        gone = subprocess.Popen(['true'])
        gone.wait()
        root = self.work / 'cgroup' / f'user.slice/user-{pool_fakes.UID}.slice/user@{pool_fakes.UID}.service/{pool_fakes.SLICE}'
        scope = root / 'agentjob-left.scope'
        scope.mkdir(parents=True)
        for name in ('memory.max', 'memory.high', 'memory.swap.max'):
            (root / name).write_text('max\n')
        (root / 'memory.current').write_text(str(GIB))
        (scope / 'memory.current').write_text(str(GIB))
        (scope / 'cgroup.procs').write_text(f'{worker.pid}\n')
        folder = self.work / 'state' / 'agent-budget-reservations'
        folder.mkdir(parents=True)
        (folder / 'agentjob-left.scope.json').write_text(json.dumps(
            {'unit': 'agentjob-left.scope', 'pid': gone.pid, 'start': 1, 'mode': 'enforce', 'requested_gb': 12,
             'effective_gb': 12, 'wall': 15360 * MIB, 'swap': 1229 * MIB}))
        env = self.settings(ram=20, slack=1.25)
        refused = self.tool('check', '--ram', '4', '--threads', '1', env=env)   # 15 + 1.25 + 5 > 20
        self.assertEqual(refused.returncode, 3, refused.stdout)
        self.assertIn('the pool is full for this job', refused.stdout)
        self.assertIn('its wrapper has ended; the scope still holds processes', self.tool('status', '--quick').stdout)
        worker.kill()
        worker.wait()
        self.assertEqual(self.tool('check', '--ram', '4', '--threads', '1', env=env).returncode, 0)
        self.assertEqual(self.ledger(), [])                      # an emptied orphan is let go

    def test_a_reservation_that_cannot_be_written_starts_nothing(self):
        (self.work / 'state').mkdir()
        (self.work / 'state' / 'agent-budget-reservations').write_text('a file where the folder would go')
        result = self.run_marked()
        self.assertEqual((result.returncode, self.markers(), self.placements(), self.claims()), (3, 0, 0, []))
        self.assertIn('the booking could not be written', result.stderr)

    def test_a_wrapper_ended_hard_frees_its_place_once_its_scope_is_empty(self):
        proc = self.start('run', '--agent', 't', '--ram', '1', '--threads', '1', '--', 'sleep', '20')
        self.assertTrue(self.wait_for(lambda: self.ledger() and self.children(proc.pid)))
        job = self.children(proc.pid)[0]
        self.assertTrue(self.wait_for(lambda: self.comm(job) == 'sleep'))
        proc.kill()                       # the wrapper only; its job lives on in the scope (and holds its pipes)
        proc.wait(timeout=10)
        self.addCleanup(lambda: os.path.exists(f'/proc/{job}') and os.kill(job, signal.SIGKILL))
        status = self.tool('status', '--quick').stdout
        self.assertIn('its wrapper has ended', status)
        os.kill(job, signal.SIGKILL)
        self.assertTrue(self.wait_for(lambda: not os.path.exists(f'/proc/{job}')))
        self.assertEqual(self.tool('check', '--ram', '1', '--threads', '1').returncode, 0)
        self.assertEqual(self.ledger(), [])

    def test_a_signal_during_placement_leaves_no_booking(self):
        result = self.start('run', '--agent', 't', '--ram', '1', '--threads', '1', '--', 'sh', '-c',
                            f'echo started >> {self.marker}', mode='hang', env={'AGENT_BUDGET_PLACE_SECONDS': '30'})
        self.assertTrue(self.wait_for(lambda: self.placements() == 1))
        result.send_signal(signal.SIGINT)
        _, err = result.communicate(timeout=30)
        self.assertEqual(result.returncode, 128 + signal.SIGINT, err)
        self.assertEqual((self.markers(), self.claims(), self.ledger()), (0, [], []))

    # --- the end line ------------------------------------------------------------------------------------------------------
    def ended(self, job, **env):
        return self.tool('run', '--agent', 't', '--ram', '1', '--threads', '1', '--', 'python3', '-c', job,
                         env={'FAKE_ACTIVE': 'failed', **env})

    def test_the_end_line_at_each_level(self):
        own = FIND_SCOPE + ('time.sleep(0.5)\nput("memory.events.local", "low 0\\nhigh 0\\nmax 9\\noom 1\\noom_kill 1\\n'
                            'oom_group_kill 1\\n")\ntime.sleep(0.8)\nos.kill(os.getpid(), 9)\n')
        result = self.ended(own, FAKE_RESULT='oom-kill', FAKE_PEAK=str(1536 * MIB))
        self.assertEqual(result.returncode, 137, result.stderr)               # the job's own code
        self.assertIn('the job hit its own memory wall (peak 1.5 GB against its wall of 1.5 GB', result.stderr)
        self.assertIn('No other job was touched', result.stderr)
        self.assertIn('reset-failed', (Path(str(self.log) + '.systemctl')).read_text())
        bare = FIND_SCOPE + 'time.sleep(0.3)\nos.kill(os.getpid(), 9)\n'
        result = self.ended(bare, FAKE_RESULT='oom-kill')
        self.assertIn('the kernel ended this job for memory; which limit is not known', result.stderr)
        self.assertNotIn('its own memory wall', result.stderr)
        result = self.ended(bare)
        self.assertIn('ended: signal SIGKILL', result.stderr)
        self.assertNotIn('memory;', result.stderr.split('ended:')[-1])
        plain = self.tool('run', '--agent', 't', '--ram', '1', '--threads', '1', '--', 'sh', '-c', 'exit 137')
        self.assertEqual(plain.returncode, 137)
        self.assertIn('ended: exit 137', plain.stderr)

    # --- learning ----------------------------------------------------------------------------------------------------------
    def learn(self, gb, *extra, then='exit', seconds=1.2, ram='4', env=None):
        return self.tool('run', '--agent', 't', '--ram', ram, '--threads', '1', '--kind', 'embed', *extra, '--',
                         'python3', '-c', grows_to(gb, then, seconds), env=env)

    def test_learning_the_worked_case(self):
        for gb in (5.0, 5.2, 5.5):
            result = self.learn(gb)
            self.assertEqual(result.returncode, 0, result.stderr)
            self.assertIn(f'RAM excluding file cache {gb:.1f} GB', result.stderr)
        history = self.work / 'state' / 'agent-budget-history.json'
        self.assertEqual(stat.S_IMODE(history.stat().st_mode), 0o600)
        data = json.loads(history.read_text())
        self.assertEqual(data['schema'], 1)
        self.assertNotIn('embed', history.read_text())                          # a hash, never the name or command
        check = self.tool('check', '--ram', '4', '--threads', '1', '--kind', 'embed')
        self.assertEqual(check.returncode, 0, check.stdout)
        self.assertIn('earlier runs of this job took up to 5.2 GB of RAM (not counting file cache; 3 runs): '
                      'booking 5.5 GB (wall 6.9 GB); the job is still told 4 GB', check.stdout)
        result = self.tool('run', '--agent', 't', '--ram', '4', '--threads', '1', '--kind', 'embed', '--', 'python3', '-c',
                           FIND_SCOPE + 'print(open(os.path.join(me, "memory.max")).read().strip(), os.environ["AGENT_BUDGET_RAM_GB"])')
        self.assertEqual(result.stdout.split(), [str(7040 * MIB), '4'], result.stderr)
        self.assertIn('claimed 4 GB (booked 5.5, wall 6.9 GB)', result.stderr)
        self.assertEqual(self.tool('forget', '--kind', 'embed').returncode, 0)
        self.assertNotIn('earlier runs', self.tool('check', '--ram', '4', '--threads', '1', '--kind', 'embed').stdout)

    def test_what_is_never_learned_from(self):
        history = self.work / 'state' / 'agent-budget-history.json'
        short = self.learn(9, seconds=0)                                         # too short for a sample
        self.assertIn('RAM excluding file cache not enough data', short.stderr)
        self.assertFalse(history.exists())
        self.learn(9, then='kill', env={'FAKE_RESULT': 'oom-kill', 'FAKE_ACTIVE': 'failed'})   # ended for memory
        entry = next(iter(json.loads(history.read_text())['kinds'].values()))
        self.assertEqual(entry['obs'], [])
        self.assertEqual(entry['wall_hit']['request_gb'], 4)
        warned = self.tool('check', '--ram', '4', '--threads', '1', '--kind', 'embed')
        self.assertIn('the last run of this job was ended at its wall', warned.stdout)
        self.assertIn('nothing was raised for you', warned.stdout)
        failing = self.tool('run', '--agent', 't', '--ram', '1', '--threads', '1', '--kind', 'embed', '--', 'python3', '-c',
                            grows_to(9) .replace('sys.exit(0)', 'sys.exit(2)'))
        self.assertEqual(failing.returncode, 2)
        self.assertEqual(next(iter(json.loads(history.read_text())['kinds'].values()))['obs'], [])
        inline = self.tool('run', '--agent', 't', '--ram', '1', '--threads', '1', '--', 'python3', '-c', grows_to(9))
        self.assertIn('sizes not learned for this job: an inline program cannot be told apart', inline.stderr)
        self.assertIn('learning left out', self.tool('check', '--ram', '1', '--threads', '1').stdout)

    def test_a_damaged_history_never_changes_the_job(self):
        (self.work / 'state').mkdir()
        (self.work / 'state' / 'agent-budget-history.json').write_text('{not json')
        result = self.learn(5.0, ram='1')
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn('cannot be read', result.stderr)
        self.assertEqual((self.work / 'state' / 'agent-budget-history.json').read_text(), '{not json')
        self.assertEqual(self.run_marked(code=4).returncode, 4)

    # --- advice --------------------------------------------------------------------------------------------------------------
    def test_advice_names_only_your_own_job(self):
        self.meminfo(avail_gb=2)
        status = self.tool('status', '--quick').stdout
        self.assertIn('start nothing new and tell the person; stop only your own job, and only if you know it causes this',
                      status)
        for word in ('heaviest', 'biggest'):
            self.assertNotIn(word, status)


class WallsCheap(pool_fakes.Cheap):
    """The watcher's cost again, with walls on (the tick bound of decision: jobs-in-a-measured-pool)."""
    MODE = 'enforce'


if __name__ == '__main__':
    unittest.main(verbosity=2)
