#!/usr/bin/env python3
"""agent-budget's wall per job (decision: a-wall-per-job): the formula and its rounding, the reservations under one
lock, admission by walls, the mode and the read-back before the go, the end line at the level the evidence supports,
learning sizes, and the advice. The stand-ins of test_agent_budget_pool are used: nothing reaches the real service
manager, and every workload is tiny. Run: tests/run.py budget (or this file directly)."""
import json
import os
from pathlib import Path
import select
import shutil
import signal
import stat
import subprocess
import sys
import tempfile
import time
import types
import unittest
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent))
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import test_agent_budget_pool as pool_fakes  # noqa: E402

GIB = 1024 ** 3
MIB = 1024 ** 2
TOOL = pool_fakes.TOOL
CALM_PSI_HIGH = ('some avg10=50.00 avg60=0.00 avg300=0.00 total=0\n'
                 'full avg10=20.00 avg60=0.00 avg300=0.00 total=0\n')   # pressure past STOP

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

    def st(self, avail=60, reserved=0, residual=0, swap=0, pending=0, credit=0):
        return {'stop': [], 'block': [], 'mode': 'enforce', 'left': {'ram': 20, 'vram': 20, 'swap': 20, 'threads': 14},
                'pending': {'ram': pending * GIB, 'vram': 0}, 'sys': {'avail': avail, 'gpu': None},
                'pool': {'reserved': (reserved + residual - credit) * GIB, 'jobs_booked': reserved * GIB,
                         'residual_ram': residual * GIB, 'credit': credit * GIB, 'booked_residue': (residual - credit) * GIB,
                         'no_credit': '', 'problem': '', 'swap_allowances': swap * GIB, 'live_scopes': set()}}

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


# The night of the fault, as read from the jobs slice (decision: a-wall-per-job, update of v4.2.0): what two ended jobs
# left in the pool outside its live scopes. anon, kernel and mapped are stand-ins of the order measured that night.
NIGHT_RESIDUE = 6 * GIB
NIGHT = {'anon': 50 * MIB, 'file': 6_243_303_424, 'kernel': 100 * MIB, 'shmem': 21_868_544,
         'inactive_file': 5_815_517_184, 'file_mapped': 144 * MIB, 'file_dirty': 4096, 'file_writeback': 0}
NIGHT_CREDIT = 5_815_517_184 - 144 * MIB - 4096          # inactive file is the smallest cap; less mapped and dirty


def stat_text(fields):
    return ''.join(f'{name} {value}\n' for name, value in fields.items())


def group(folder, current, fields, swap=0, procs=None):
    """A stand-in control group: its charge, swap, memory.stat and (a job scope) its processes."""
    folder.mkdir(parents=True, exist_ok=True)
    (folder / 'memory.current').write_text(f'{current}\n')
    (folder / 'memory.swap.current').write_text(f'{swap}\n')
    (folder / 'memory.stat').write_text(stat_text(fields))
    if procs is not None:
        (folder / 'cgroup.procs').write_text(''.join(f'{p}\n' for p in procs))
    return folder


def plus(*parts):
    return {name: sum(part.get(name, 0) for part in parts) for name in NIGHT}


class Credit(unittest.TestCase):
    """The cache credit with exact bytes: only clean inactive file pages that ended jobs left are not booked."""

    @classmethod
    def setUpClass(cls):
        cls.tool = pool_fakes.load_tool()

    def credit(self, residue, **mib):
        fields = {name: mib.get(name, 0) * MIB for name in NIGHT}
        return self.tool.credit_of(residue * MIB, fields)

    def test_clean_cache_only_gives_full_credit(self):
        self.assertEqual(self.credit(500, file=500, inactive_file=500), (500 * MIB, ''))

    def test_mapped_dirty_and_writeback_are_each_taken_off(self):
        for name in ('file_mapped', 'file_dirty', 'file_writeback'):
            with self.subTest(name):
                self.assertEqual(self.credit(500, file=500, inactive_file=500, **{name: 30}), (470 * MIB, ''))
        self.assertEqual(self.credit(500, file=500, inactive_file=500, file_mapped=30, file_dirty=20, file_writeback=10),
                         (440 * MIB, ''))

    def test_shared_memory_is_never_credited_and_anon_and_kernel_stay_booked(self):
        self.assertEqual(self.credit(500, file=500, shmem=200, inactive_file=500), (300 * MIB, ''))
        self.assertEqual(self.credit(500, anon=100, kernel=50, file=350, inactive_file=350), (350 * MIB, ''))
        self.assertEqual(self.credit(400, anon=100, kernel=50, file=350, inactive_file=350), (250 * MIB, ''))

    def test_the_reviewers_case(self):
        # 100 MiB charged, 40 anon, 70 file, 70 inactive file, 20 mapped: 40, not 50 (the cap comes before the cuts)
        self.assertEqual(self.credit(100, anon=40, file=70, inactive_file=70, file_mapped=20), (40 * MIB, ''))

    def test_no_credit_without_every_reading(self):
        self.assertEqual(self.credit(100, anon=150, file=10, inactive_file=10), (0, ''))          # a negative cap
        fields = {name: 0 for name in NIGHT}
        del fields['file_writeback']
        self.assertEqual(self.tool.credit_of(GIB, fields), (0, 'a reading was missing'))
        self.assertEqual(self.tool.credit_of(None, {name: 0 for name in NIGHT}), (0, 'a reading was missing'))
        self.assertEqual(self.credit(100, file=-1, inactive_file=50), (0, 'the readings did not add up'))
        self.assertEqual(self.credit(-1, file=50, inactive_file=50), (0, 'the readings did not add up'))

    def test_the_nights_figures(self):
        credit, why = self.tool.credit_of(NIGHT_RESIDUE, NIGHT)
        self.assertEqual((credit, why), (NIGHT_CREDIT, ''))
        self.assertLess(NIGHT_RESIDUE - credit, GIB)                       # what stays booked: under 1 GiB
        self.assertEqual(NIGHT_RESIDUE - credit, 777_932_800)


class Readings(unittest.TestCase):
    """One snapshot of a staged pool: what is credited, what stays booked, and every reading that fails."""

    @classmethod
    def setUpClass(cls):
        cls.tool = pool_fakes.load_tool()

    def setUp(self):
        self.pool = Path(tempfile.mkdtemp(prefix='agent-budget-readings-'))
        self.addCleanup(shutil.rmtree, self.pool, True)
        self.addCleanup(os.chmod, self.pool, 0o700)          # runs first: a test may take the listing away
        self.job = {name: 0 for name in NIGHT} | {'anon': 2 * GIB, 'file': 10 * MIB, 'inactive_file': 5 * MIB}
        self.job_charge = 2 * GIB + 10 * MIB
        group(self.pool / 'agentjob-live.scope', self.job_charge, self.job, procs=[os.getpid()])
        self.write_pool()

    def write_pool(self, *extra, extra_charge=0):
        group(self.pool, self.job_charge + NIGHT_RESIDUE + extra_charge, plus(self.job, NIGHT, *extra))

    def test_a_steady_pool_credits_the_cache_ended_jobs_left(self):
        r = self.tool.pool_snapshot(self.pool)
        self.assertEqual((r['raw'], r['credit'], r['booked'], r['why'], r['live']),
                         (NIGHT_RESIDUE, NIGHT_CREDIT, NIGHT_RESIDUE - NIGHT_CREDIT, '', {'agentjob-live.scope'}))

    def test_an_ended_but_visible_scope_and_another_subgroup_stay_booked(self):
        cache = {name: 0 for name in NIGHT} | {'file': GIB, 'inactive_file': GIB}
        group(self.pool / 'agentjob-ended.scope', GIB, cache, procs=[])
        group(self.pool / 'something-else', GIB, cache)
        self.write_pool(cache, cache, extra_charge=2 * GIB)
        r = self.tool.pool_snapshot(self.pool)
        self.assertEqual((r['raw'], r['credit'], r['live']), (NIGHT_RESIDUE + 2 * GIB, NIGHT_CREDIT, {'agentjob-live.scope'}))
        self.assertEqual(r['booked'], NIGHT_RESIDUE - NIGHT_CREDIT + 2 * GIB)

    def test_a_failed_listing_is_never_no_job(self):
        os.chmod(self.pool, 0o100)                       # its files can be read by name, the folder not listed
        r = self.tool.pool_snapshot(self.pool)
        self.assertEqual((r['raw'], r['credit'], r['why']), (self.job_charge + NIGHT_RESIDUE, 0, 'the jobs could not be listed'))

    def test_a_child_that_goes_between_the_listings(self):
        real, calls = self.tool.list_children, []

        def listing(folder, gone_from=(2,)):
            calls.append(1)
            if len(calls) in gone_from:
                return {'agentjob-live.scope': 1}        # the second listing misses a child the first saw
            return real(folder)

        with mock.patch.object(self.tool, 'list_children', side_effect=listing):
            r = self.tool.pool_snapshot(self.pool)       # one fresh reading, then the credit
        self.assertEqual((len(calls), r['credit'], r['why']), (4, NIGHT_CREDIT, ''))
        calls.clear()
        with mock.patch.object(self.tool, 'list_children', side_effect=lambda f: listing(f, (2, 4))):
            r = self.tool.pool_snapshot(self.pool)       # still unstable: no credit, all of it booked
        self.assertEqual((len(calls), r['credit'], r['why'], r['raw']),
                         (4, 0, 'the jobs changed during the reading', NIGHT_RESIDUE))

    def test_the_fresh_reading_never_reuses_a_figure_of_the_first(self):
        real, calls = self.tool.list_children, []

        def listing(folder):
            calls.append(1)
            if len(calls) == 2:
                self.write_pool(extra_charge=GIB)        # the pool's charge moves while the children changed
                return {}
            return real(folder)

        with mock.patch.object(self.tool, 'list_children', side_effect=listing):
            r = self.tool.pool_snapshot(self.pool)
        self.assertEqual(r['raw'], NIGHT_RESIDUE + GIB)  # the second attempt's own figures

    def test_an_unreadable_pool_charge_is_said_never_zero(self):
        (self.pool / 'memory.current').unlink()
        r = self.tool.pool_snapshot(self.pool)
        self.assertEqual(r['problem'], "the pool's memory accounting could not be read")
        self.assertEqual(r['live'], {'agentjob-live.scope'})
        self.assertEqual(self.tool.residue_of({'current': 5, 'swap': None, 'stat': {}}, {}, True, True)['problem'],
                         "the pool's memory accounting could not be read")

    def test_a_missing_field_or_a_live_scope_that_cannot_be_read_gives_no_credit(self):
        stat = self.pool / 'memory.stat'
        stat.write_text(stat.read_text().replace('file_writeback', 'something_else'))
        self.assertEqual(self.tool.pool_snapshot(self.pool)['why'], 'a reading was missing')
        self.write_pool()
        (self.pool / 'agentjob-live.scope' / 'memory.current').unlink()
        r = self.tool.pool_snapshot(self.pool)            # its charge cannot be taken out, so it stays in the residue
        self.assertEqual((r['raw'], r['credit'], r['why']), (self.job_charge + NIGHT_RESIDUE, 0, 'a reading was missing'))


class Walls(pool_fakes.Pool):
    MODE = 'enforce'
    # Pool's own tests run in its file, in measure mode; only its fixtures are used here.
    for _name in [n for n in dir(pool_fakes.Pool) if n.startswith('test_')]:
        locals()[_name] = None
    del _name

    def setUp(self):
        super().setUp()
        # These tests assert bookings, walls and refusals, never the detection of unclaimed processes: every unclaimed
        # process on the machine (the other suites of a wide run, another relay's job) is ignored through a scratch
        # ignore list, never the host's, so the sums are the staged ones alone.
        everything = self.work / 'ignore-everything'
        everything.write_text('.\n')
        self.env['AGENT_BUDGET_IGNORE'] = str(everything)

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
        status = self.tool('status', '--quick').stdout                  # unclaimed processes are ignored (setUp)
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
        (root / 'memory.swap.current').write_text('0')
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

    # --- what ended jobs left (decision: a-wall-per-job, update of v4.2.0) -------------------------------------------------
    def pool_root(self):
        return self.work / 'cgroup' / f'user.slice/user-{pool_fakes.UID}.slice/user@{pool_fakes.UID}.service/{pool_fakes.SLICE}'

    def stage_night(self):
        """The night: a 10 GB job whose wrapper is gone (wall 12.5 GiB) still running, and 6.0 GiB that ended jobs
        left in the pool, of which about 0.7 stays booked."""
        worker = subprocess.Popen(['sleep', '60'])
        self.addCleanup(worker.wait)
        self.addCleanup(worker.kill)
        gone = subprocess.Popen(['true'])
        gone.wait()
        root = self.pool_root()
        job = {name: 0 for name in NIGHT} | {'anon': 2 * GIB, 'file': 10 * MIB}
        group(root / 'agentjob-night.scope', 2 * GIB + 10 * MIB, job, procs=[worker.pid])
        group(root, 2 * GIB + 10 * MIB + NIGHT_RESIDUE, plus(job, NIGHT))
        for name in ('memory.max', 'memory.high', 'memory.swap.max'):
            (root / name).write_text('max\n')
        folder = self.work / 'state' / 'agent-budget-reservations'
        folder.mkdir(parents=True)
        (folder / 'agentjob-night.scope.json').write_text(json.dumps(
            {'unit': 'agentjob-night.scope', 'pid': gone.pid, 'start': 1, 'mode': 'enforce', 'requested_gb': 10,
             'effective_gb': 10, 'wall': 12800 * MIB, 'swap': 1024 * MIB}))
        return self.settings(ram=20, slack=1.25)

    def test_the_staged_night_both_outcomes(self):
        env = self.stage_night()
        admitted = self.tool('check', '--ram', '4', '--threads', '1', env=env)       # 12.5 + 0.7 + 1.25 + 5 fits 20
        self.assertEqual(admitted.returncode, 0, admitted.stdout)
        status = self.tool('status', '--quick', env=env).stdout
        self.assertIn('left by earlier jobs: 6.0 GB charged to the pool, of which 5.3 GB is estimated disposable file '
                      'cache and not booked, and 0.7 GB stays booked', status)
        refused = self.tool('check', '--ram', '6', '--threads', '1', env=env)        # the walls and the slack alone
        self.assertEqual(refused.returncode, 3, refused.stdout)                      # leave no room for 7.5
        self.assertIn('earlier jobs left 6.0 GB charged to the pool, of which 5.3 GB is estimated disposable file '
                      'cache and not booked, and 0.7 GB stays booked', refused.stdout)
        self.assertIn('this tool frees nothing', refused.stdout)
        # The 4 GiB kept free still holds: the pool has room after the credit, the free memory has not.
        self.meminfo(avail_gb=20)
        tight = self.tool('check', '--ram', '4', '--threads', '1', env=env)
        self.assertEqual(tight.returncode, 3, tight.stdout)
        self.assertIn('does not fit what is free', tight.stdout)
        self.assertNotIn('the pool is full', tight.stdout)
        # A learned size is applied before the sums: 5.2 GB learned books 5.5 (wall 6.9), which no longer fits.
        self.meminfo(avail_gb=60)
        kind = pool_fakes.load_tool().job_kind([], str(self.work), 'night')[0]
        now = time.time()
        (self.work / 'state' / 'agent-budget-history.json').write_text(json.dumps(
            {'schema': 1, 'kinds': {kind: {'obs': [{'t': now - 3 + i, 'gb': 5.2} for i in range(3)]}}}))
        learned = self.tool('check', '--ram', '4', '--threads', '1', '--kind', 'night', env=env, cwd=self.work)
        self.assertEqual(learned.returncode, 3, learned.stdout)
        self.assertIn('booking 5.5 GB', learned.stdout)
        self.assertIn('the pool is full for this job: its wall is 6.9 GB', learned.stdout)

    def test_an_unreadable_pool_charge_starts_nothing(self):
        env = self.stage_night()
        (self.pool_root() / 'memory.current').unlink()
        refused = self.tool('check', '--ram', '1', '--threads', '1', env=env)
        self.assertEqual(refused.returncode, 3, refused.stdout)
        self.assertIn("the pool's memory accounting could not be read (read twice)", refused.stdout)
        self.assertIn('left by earlier jobs: no reading', self.tool('status', '--quick', env=env).stdout)

    def test_a_reservation_whose_processes_cannot_be_read_is_kept(self):
        env = self.stage_night()
        procs = self.pool_root() / 'agentjob-night.scope' / 'cgroup.procs'
        procs.chmod(0)
        self.addCleanup(procs.chmod, 0o644)
        if os.access(procs, os.R_OK):
            self.skipTest('the processes file can be read anyway (run as root)')
        self.tool('check', '--ram', '1', '--threads', '1', env=env)
        self.assertEqual([p.name for p in self.ledger()], ['agentjob-night.scope.json'])   # never deleted on a read error
        self.assertIn('its wrapper has ended', self.tool('status', '--quick', env=env).stdout)

    def test_no_command_writes_to_memory_reclaim(self):
        root = self.pool_root()
        anon = {name: 0 for name in NIGHT} | {'anon': 16 * GIB}
        group(root, 16 * GIB, anon)                   # an idle pool that ended jobs left full
        for name in ('memory.max', 'memory.high', 'memory.swap.max'):
            (root / name).write_text('max\n')
        reclaim = root / 'memory.reclaim'
        refusals = [('the pool', ['--ram', '4', '--threads', '1']), ('threads', ['--ram', '0', '--threads', '99']),
                    ('GPU memory', ['--ram', '0', '--vram', '99', '--threads', '1'])]
        for name, args in refusals:
            with self.subTest(name):
                self.assertEqual(self.tool('check', *args).returncode, 3)
        (self.work / 'psi').write_text(CALM_PSI_HIGH)
        self.assertEqual(self.tool('check', '--ram', '0', '--threads', '1').returncode, 3)          # STOP
        (self.work / 'psi').write_text(pool_fakes.CALM_PSI)
        self.tool('status', '--quick')
        self.assertEqual(self.run_marked(code=0).returncode, 0)            # a plain start: 16 + 1.25 + 1.5 fits
        group(root, GIB, {name: 0 for name in NIGHT} | {'anon': GIB})
        before = set(self.scopes())                                        # the job above left its scope
        proc = self.start('run', '--agent', 't', '--ram', '1', '--threads', '1', '--', 'sleep', '20')
        # The stand-in writes the pool's files after it makes the scope: wait for its last write, or it lands on the pool
        # staged next.
        placed = lambda: [s for s in set(self.scopes()) - before if (s / 'memory.pressure').exists()]
        self.assertTrue(self.wait_for(lambda: self.ledger() and placed()))
        (placed()[0] / 'cgroup.procs').write_text('')                      # booked, its scope still empty
        group(root, 18 * GIB, {name: 0 for name in NIGHT} | {'anon': 18 * GIB})
        self.assertEqual(self.tool('check', '--ram', '4', '--threads', '1').returncode, 3)
        proc.terminate()
        proc.communicate(timeout=30)
        self.assertFalse(reclaim.exists(), 'something wrote to memory.reclaim')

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
