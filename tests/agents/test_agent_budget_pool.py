#!/usr/bin/env python3
"""agent-budget's pool, its placement handshake, its evidence and its admission sums (decision:
jobs-in-a-measured-pool), with stand-ins for systemd-run, systemctl, the control-group tree, nvidia-smi and the
memory readings. Nothing here reaches the real service manager or the GPU, and every workload is tiny.
Run: tests/run.py budget (or this file directly)."""
import importlib.machinery
import importlib.util
import json
import os
from pathlib import Path
import shutil
import signal
import stat
import subprocess
import sys
import tempfile
import time
import types
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import support  # noqa: E402

TOOL = str(support.home() / '.local' / 'bin' / 'agent-budget')
GIB = 1024 ** 3
UID = os.getuid()
SLICE = 'agentjobs.slice'

# systemd-run as it behaves on the tested desktop: a scope runs its command in place (the same process, a child of
# the caller, in the caller's process group) and adds INVOCATION_ID. The control groups are folders in a scratch tree.
FAKE_SYSTEMD_RUN = r'''#!/usr/bin/env python3
import json, os, sys
args = sys.argv[1:]
mode = os.environ.get('FAKE_MODE', 'place')
with open(os.environ['FAKE_LOG'], 'a') as log:
    log.write(json.dumps(args) + '\n')
option = lambda name: next(a.split('=', 1)[1] for a in args if a.startswith(name + '='))
command = args[args.index('--') + 1:]
if mode == 'fail':
    print('Failed to start transient scope unit: stand-in refusal', file=sys.stderr)
    sys.exit(1)
if mode == 'hang':
    import time
    time.sleep(60)
    sys.exit(1)
unit, slice_ = option('--unit'), option('--slice')
root = os.environ['AGENT_BUDGET_CGROUP_ROOT']
service = f'user.slice/user-{os.getuid()}.slice/user@{os.getuid()}.service'
parent = 'other.slice' if mode == 'wrongslice' else slice_
pool, scope = os.path.join(root, service, parent), os.path.join(root, service, parent, unit)
os.makedirs(scope, exist_ok=True)
def put(folder, name, text):
    with open(os.path.join(folder, name), 'w') as file:
        file.write(text)
for name, value in (('memory.current', '1048576'), ('memory.swap.current', '0'), ('memory.max', '1073741824' if mode == 'limit' else 'max'),
                    ('memory.high', 'max'), ('memory.swap.max', 'max'), ('memory.events', 'oom_kill 0\n'),
                    ('memory.events.local', 'oom_kill 0\n'), ('memory.stat', 'anon 4096\nfile 8192\n'),
                    ('memory.pressure', 'some avg10=0.00 avg60=0.00 avg300=0.00 total=12\nfull avg10=0.00 avg60=0.00 avg300=0.00 total=3\n')):
    put(pool, name, value)
props = dict(args[i + 1].split('=', 1) for i, a in enumerate(args[:args.index('--')]) if a == '-p')
size = lambda text: str(int(text[:-1]) * 1024 * 1024) if text.endswith('M') else text
wall = {'memory.max': size(props.get('MemoryMax', 'max')), 'memory.swap.max': size(props.get('MemorySwapMax', 'max')),
        'memory.oom.group': '1' if props.get('OOMPolicy') == 'kill' else '0', 'memory.high': 'max'}
if mode == 'nowall':
    wall['memory.max'] = 'max'           # a unit that says it started but whose wall never reads back
if mode == 'throttled':
    wall['memory.high'] = '1048576'
for name, value in wall.items():
    put(scope, name, value)
for name, value in (('memory.current', '524288'), ('memory.peak', '786432'), ('memory.swap.current', '0'),
                    ('memory.events.local', 'oom_kill 0\n'), ('memory.stat', 'anon 4096\nfile 8192\nshmem 0\n'),
                    ('cgroup.procs', f'{os.getpid()}\n'),
                    ('memory.pressure', 'some avg10=0.00 avg60=0.00 avg300=0.00 total=1\nfull avg10=0.00 avg60=0.00 avg300=0.00 total=0\n')):
    put(scope, name, value)
proc = os.path.join(os.environ['FAKE_WORK'], f'proc-cgroup-{os.getpid()}')
put(os.path.dirname(proc), os.path.basename(proc), f'0::/{service}/{parent}/{unit}\n')
os.environ['AGENT_BUDGET_PROC_CGROUP'] = proc
os.environ['INVOCATION_ID'] = 'stand-in-invocation'
if mode == 'lose':
    # The scope goes away between its report and the go: the channel is closed first, then the report is written.
    go, report = int(command[4]), int(command[5])
    os.close(go)
    os.write(report, (json.dumps({'pid': os.getpid(), 'cgroup': f'/{service}/{parent}/{unit}', 'cwd': os.getcwd()}) + '\n').encode())
    sys.exit(0)
os.execvp(command[0], command)
'''

FAKE_SYSTEMCTL = r'''#!/bin/sh
echo "$*" >> "$FAKE_LOG.systemctl"
case "$*" in
  *show*FragmentPath*) printf '%s\n' "${FAKE_FRAGMENT-$AGENT_BUDGET_SLICE_FILE}" ;;
  *show*Result*) printf 'LoadState=loaded\nActiveState=%s\nResult=%s\nMemoryPeak=%s\nMemorySwapPeak=%s\n' \
                   "${FAKE_ACTIVE-inactive}" "${FAKE_RESULT-success}" "${FAKE_PEAK-[not set]}" "${FAKE_SWAP_PEAK-0}" ;;
esac
'''

FAKE_NVSMI = r'''#!/bin/sh
echo x >> "$FAKE_WORK/nvsmi-calls"
case "$1" in
  --query-compute-apps*) cat "$FAKE_WORK/gpu-apps" ;;
  --query-gpu*) cat "$FAKE_WORK/gpu-device" ;;
esac
'''

# notify-send: one JSON line of its words per call; FAKE_NOTIFY=fail makes it fail after logging (S6: no test
# shows a real notice).
FAKE_NOTIFY = r'''#!/usr/bin/env python3
import json, os, sys
with open(os.path.join(os.environ['FAKE_WORK'], 'notify.log'), 'a') as log:
    log.write(json.dumps(sys.argv[1:]) + '\n')
sys.exit(1 if os.environ.get('FAKE_NOTIFY') == 'fail' else 0)
'''

MEMINFO = 'MemTotal: {total} kB\nMemFree: {avail} kB\nMemAvailable: {avail} kB\nSwapTotal: 0 kB\nSwapFree: 0 kB\n'
CALM_PSI = 'some avg10=0.00 avg60=0.00 avg300=0.00 total=0\nfull avg10=0.00 avg60=0.00 avg300=0.00 total=0\n'
# Signal dispositions of a job: SigIgn from its own /proc entry.
SIGIGN = "sed -n 's/^SigIgn:[[:space:]]*//p' /proc/$$/status"


def load_tool():
    """The staged agent-budget as a module, for its sums and its parser."""
    loader = importlib.machinery.SourceFileLoader('agent_budget_under_test', TOOL)
    spec = importlib.util.spec_from_loader(loader.name, loader)
    module = importlib.util.module_from_spec(spec)
    loader.exec_module(module)
    return module


class Pool(unittest.TestCase):
    def setUp(self):
        self.work = Path(tempfile.mkdtemp(prefix='agent-budget-pool-'))
        self.addCleanup(shutil.rmtree, self.work, True)
        fakes = self.work / 'fakes'
        fakes.mkdir()
        for name, body in (('systemd-run', FAKE_SYSTEMD_RUN), ('systemctl', FAKE_SYSTEMCTL), ('nvidia-smi', FAKE_NVSMI),
                           ('notify-send', FAKE_NOTIFY)):
            (fakes / name).write_text(body)
            (fakes / name).chmod(0o755)
        self.slice_file = self.work / 'units' / SLICE
        self.slice_file.parent.mkdir()
        self.slice_file.write_text('[Slice]\nMemoryAccounting=yes\n')
        (self.work / 'cgroup').mkdir()
        (self.work / 'config').mkdir()
        # v4.1.5's behaviour is measure mode, chosen explicitly; the walls have their own tests (decision: a-wall-per-job)
        (self.work / 'config' / 'mode').write_text(getattr(self, 'MODE', 'measure') + '\n')
        (self.work / 'psi').write_text(CALM_PSI)
        self.meminfo(avail_gb=60)
        (self.work / 'gpu-device').write_text('0, 24576, 600, 23976\n')
        (self.work / 'gpu-apps').write_text('')
        self.log = self.work / 'systemd-run.log'
        self.marker = self.work / 'marker'
        self.env = dict(os.environ, AGENT_BUDGET_HOME=str(self.work / 'state'), AGENT_BUDGET_PSI=str(self.work / 'psi'),
                        AGENT_BUDGET_IO_PSI=str(self.work / 'psi'), AGENT_BUDGET_MEMINFO=str(self.work / 'meminfo'),
                        AGENT_BUDGET_NVSMI=str(fakes / 'nvidia-smi'), AGENT_BUDGET_SYSTEMD_RUN=str(fakes / 'systemd-run'),
                        AGENT_BUDGET_SYSTEMCTL=str(fakes / 'systemctl'), AGENT_BUDGET_SLICE_FILE=str(self.slice_file),
                        AGENT_BUDGET_CGROUP_ROOT=str(self.work / 'cgroup'), AGENT_BUDGET_IGNORE=str(self.work / 'no-ignore'),
                        AGENT_BUDGET_PACE='0.2,1,0.5,0.25,0.4,1', AGENT_BUDGET_PLACE_SECONDS='10',
                        AGENT_BUDGET_CONFIG=str(self.work / 'config'), AGENT_BUDGET_NOTIFY=str(fakes / 'notify-send'),
                        TMUX='', TMUX_PANE='',      # never the pane the suite itself was started from
                        FAKE_LOG=str(self.log), FAKE_WORK=str(self.work))
        self.procs = []
        self.addCleanup(self.stop_all)

    def meminfo(self, avail_gb, total_gb=64):
        (self.work / 'meminfo').write_text(MEMINFO.format(total=int(total_gb * 1024 * 1024), avail=int(avail_gb * 1024 * 1024)))

    def stop_all(self):
        """TERM first, which each wrapper passes on to its job, so no job outlives the test; KILL only a straggler."""
        for proc in self.procs:
            if proc.poll() is None:
                proc.terminate()
        for proc in self.procs:
            try:
                proc.communicate(timeout=15)
            except subprocess.TimeoutExpired:
                proc.kill()
                proc.communicate(timeout=10)

    def tool(self, *args, mode='place', env=None, **kwargs):
        return subprocess.run([TOOL, *args], env={**self.env, 'FAKE_MODE': mode, **(env or {})}, capture_output=True,
                              text=True, timeout=120, **kwargs)

    def start(self, *args, mode='place', env=None, **kwargs):
        proc = subprocess.Popen([TOOL, *args], env={**self.env, 'FAKE_MODE': mode, **(env or {})}, stdout=subprocess.PIPE,
                                stderr=subprocess.PIPE, text=True, **kwargs)
        self.procs.append(proc)
        return proc

    def run_marked(self, code=0, mode='place', program=None, env=None):
        """A job that leaves one line in the marker file each time it really starts, then exits with code."""
        command = program or ['sh', '-c', f'echo started >> {self.marker}; exit {code}']
        return self.tool('run', '--agent', 't', '--ram', '1', '--threads', '1', '--what', 'marked job', '--', *command,
                         mode=mode, env=env)

    def markers(self):
        return len(self.marker.read_text().split()) if self.marker.exists() else 0

    def placements(self):
        return len(self.log.read_text().splitlines()) if self.log.exists() else 0

    def claims(self):
        folder = self.work / 'state' / 'agent-claims'
        return sorted(folder.glob('*.claim')) if folder.is_dir() else []

    def wait_for(self, condition, seconds=10):
        end = time.monotonic() + seconds
        while time.monotonic() < end:
            if condition():
                return True
            time.sleep(0.05)
        return False

    # --- a job never starts twice ----------------------------------------------------------------------------------
    def test_markers_for_each_exit(self):
        cases = [
            ('a job that exits 1', dict(code=1), 1, 1),
            ('a job that exits 3', dict(code=3), 3, 1),
            ('a job that exits 0', dict(code=0), 0, 1),
            ('a command that is not there', dict(program=['no-such-program-xyz']), 127, 0),
            ('a scope lost after the go', dict(mode='lose'), 125, 0),
            ('systemd-run refuses the scope', dict(mode='fail', code=5), 5, 1),
            ('the scope lands in another slice', dict(mode='wrongslice', code=6), 6, 1),
            ('the pool carries a limit', dict(mode='limit', code=7), 7, 1),
            ('the slice was made on the spot', dict(code=8, env={'FAKE_FRAGMENT': ''}), 8, 1),
            ('the pool is not installed', dict(code=9, env={'AGENT_BUDGET_SLICE_FILE': str(self.work / 'none.slice')}), 9, 1),
            ('the scope never reports in time', dict(mode='hang', code=4, env={'AGENT_BUDGET_PLACE_SECONDS': '1'}), 4, 1),
        ]
        for name, kwargs, rc, starts in cases:
            with self.subTest(name):
                self.marker.unlink(missing_ok=True)
                result = self.run_marked(**kwargs)
                self.assertEqual(result.returncode, rc, result.stderr)
                self.assertEqual(self.markers(), starts, result.stderr)
                self.assertEqual(self.claims(), [])
                fallback = [line for line in result.stderr.splitlines() if 'outside the pool' in line and 'runs' in line]
                expected = 1 if kwargs.get('mode') in ('fail', 'wrongslice', 'limit', 'hang') or 'env' in kwargs else 0
                self.assertEqual(len(fallback), expected, result.stderr)
        result = self.run_marked(mode='lose')
        self.assertIn('NOT started again', result.stderr)

    def test_admission_refusal_never_places_or_starts(self):
        self.meminfo(avail_gb=3)
        result = self.run_marked(code=0)
        self.assertEqual((result.returncode, self.markers(), self.placements(), self.claims()), (3, 0, 0, []))
        self.assertIn('job NOT started', result.stderr)

    def test_a_signal_during_placement_cancels(self):
        proc = self.start('run', '--agent', 't', '--ram', '1', '--threads', '1', '--', 'sh', '-c',
                          f'echo started >> {self.marker}', mode='hang')
        self.assertTrue(self.wait_for(lambda: self.placements() == 1))
        proc.send_signal(signal.SIGTERM)
        _, err = proc.communicate(timeout=30)
        self.assertEqual(proc.returncode, 128 + signal.SIGTERM, err)
        self.assertIn('cancelled', err)
        self.assertEqual((self.markers(), self.claims()), (0, []))

    # --- what a job sees is what it saw before ---------------------------------------------------------------------
    def test_the_job_gets_its_own_argv_stdin_cwd_env_and_signals(self):
        folder = self.work / 'job folder'
        folder.mkdir()
        probe = ('import json, os, sys; print(json.dumps({"argv": sys.argv[1:], "stdin": sys.stdin.read(), '
                 '"cwd": os.getcwd(), "env": dict(os.environ), "ppid": os.getppid(), "pgid": os.getpgid(0)}))')
        seen = {}
        for mode in ('place', 'fail'):
            result = subprocess.run([TOOL, 'run', '--agent', 't', '--ram', '1', '--threads', '2', '--', 'python3', '-c',
                                     probe, '$HOME', '', 'a b', '--ram'], env={**self.env, 'FAKE_MODE': mode},
                                    input='through the pipe\n', capture_output=True, text=True, timeout=60, cwd=folder)
            self.assertEqual(result.returncode, 0, result.stderr)
            seen[mode] = json.loads(result.stdout)
            ign = subprocess.run([TOOL, 'run', '--agent', 't', '--ram', '1', '--threads', '1', '--', 'sh', '-c', SIGIGN],
                                 env={**self.env, 'FAKE_MODE': mode}, capture_output=True, text=True, timeout=60)
            seen[mode]['sigign'] = ign.stdout.strip()
        pool, old = seen['place'], seen['fail']
        self.assertEqual(pool['argv'], ['$HOME', '', 'a b', '--ram'])
        self.assertEqual(pool['stdin'], 'through the pipe\n')
        self.assertEqual(pool['cwd'], str(folder))
        same = lambda env: {k: v for k, v in env.items() if k != 'FAKE_MODE'}
        self.assertEqual(same(pool['env']), same(old['env']))   # INVOCATION_ID and the stand-in's own variables stay out
        self.assertNotIn('INVOCATION_ID', pool['env'])
        self.assertEqual(pool['env']['OMP_NUM_THREADS'], '2')
        self.assertEqual(pool['sigign'], old['sigign'])      # SIGPIPE is not left ignored by the verifier
        self.assertEqual((pool['pgid'], old['pgid']), (os.getpgid(0), os.getpgid(0)))   # the wrapper's process group

    def test_the_claim_keeps_its_shape_and_the_job_its_place(self):
        proc = self.start('run', '--agent', 'shape', '--ram', '1', '--threads', '1', '--what', 'shape', '--', 'sleep', '20',
                          env={'TMUX': '/tmp/tmux-test/socket,1,0', 'TMUX_PANE': '%7'})
        self.assertTrue(self.wait_for(lambda: len(self.claims()) == 1))
        claim = json.loads(self.claims()[0].read_text())
        self.assertEqual(set(claim), {'agent', 'pid', 'start', 'cwd', 'started', 'ram_gb', 'vram_gb', 'threads', 'what',
                                      'cmd', 'pane', 'tmux'})
        self.assertEqual((claim['pid'], claim['pane'], claim['tmux']), (proc.pid, '%7', '/tmp/tmux-test/socket'))
        self.assertTrue(self.wait_for(lambda: self.children(proc.pid)))
        job = self.children(proc.pid)[0]
        self.assertTrue(self.wait_for(lambda: self.comm(job) == 'sleep'))
        self.assertEqual(os.getpgid(job), os.getpgid(proc.pid))
        status = self.tool('status', '--quick')
        self.assertIn('(in the pool)', status.stdout)
        self.assertIn('pool: measuring, no kernel ceiling', status.stdout)
        proc.terminate()
        proc.communicate(timeout=30)
        self.assertEqual(self.claims(), [])

    def test_a_direct_term_reaches_the_job_once(self):
        counter = self.work / 'terms'
        job = (f'import signal, time\ndef on(*_):\n    open({str(counter)!r}, "a").write("t\\n")\n    raise SystemExit(0)\n'
               'signal.signal(signal.SIGTERM, on)\nopen(' + repr(str(self.marker)) + ', "a").write("s\\n")\ntime.sleep(30)\n')
        for mode in ('place', 'fail'):
            with self.subTest(mode):
                counter.unlink(missing_ok=True)
                self.marker.unlink(missing_ok=True)
                proc = self.start('run', '--agent', 't', '--ram', '1', '--threads', '1', '--', 'python3', '-c', job, mode=mode)
                self.assertTrue(self.wait_for(self.marker.exists))
                proc.send_signal(signal.SIGTERM)
                proc.communicate(timeout=30)
                self.assertEqual(proc.returncode, 0)
                self.assertEqual(counter.read_text().split(), ['t'])

    @staticmethod
    def children(pid):
        found = subprocess.run(['pgrep', '-P', str(pid)], capture_output=True, text=True).stdout.split()
        return [int(p) for p in found]

    @staticmethod
    def comm(pid):
        try:
            return Path(f'/proc/{pid}/comm').read_text().strip()
        except OSError:
            return None

    # --- the evidence ------------------------------------------------------------------------------------------------
    def test_evidence_is_private_bounded_and_says_no_command(self):
        result = self.tool('run', '--agent', 't', '--ram', '2', '--threads', '1', '--what', 'secret-what-words', '--',
                           'sh', '-c', 'sleep 2.5; echo secret-command-word >/dev/null', env={'TMUX_PANE': '%99'})
        self.assertEqual(result.returncode, 0, result.stderr)
        runs = self.work / 'state' / 'agent-budget-runs'
        self.assertEqual(stat.S_IMODE(runs.stat().st_mode), 0o700)
        files = list(runs.glob('*.jsonl'))
        self.assertEqual(len(files), 1)
        self.assertEqual(stat.S_IMODE(files[0].stat().st_mode), 0o600)
        text = files[0].read_text()
        for private in ('secret-what-words', 'secret-command-word', 'sleep', '%99', os.getcwd()):
            self.assertNotIn(private, text)
        records = [json.loads(line) for line in text.splitlines()]
        header = records[0]
        self.assertEqual((header['schema'], header['placement'], header['pool']), (1, 'pool', SLICE))
        self.assertIn('boot', header)
        samples = [r for r in records if r.get('k') == 's']
        self.assertGreaterEqual(len(samples), 3)
        self.assertIn('scope', samples[0])
        self.assertIn('pool', samples[0])
        self.assertIn('host', samples[0])
        self.assertTrue(any('pss_sampled' in r for r in samples))
        end = records[-1]
        self.assertEqual((end['end'], end['rc'], end['workers_left']), ('exit 0', 0, 0))   # only live processes count
        self.assertEqual(list((runs / 'active').glob('*.json')), [])
        line = [line for line in result.stderr.splitlines() if line.startswith('agent-budget: run ')]
        self.assertEqual(len(line), 1, result.stderr)
        self.assertIn(header['run'], line[0])
        self.assertIn('claimed 2 GB (booked 2), sampled peak 0.0 GB, scope peak 0.0 GB, RAM excluding file cache 0.0 GB; ended: exit 0', line[0])
        self.assertNotIn('killed', line[0])

    def test_evidence_that_cannot_be_kept_never_ends_the_job(self):
        (self.work / 'state').mkdir()
        (self.work / 'state' / 'agent-budget-runs').write_text('a file where the folder would go')
        result = self.run_marked(code=4)
        self.assertEqual((result.returncode, self.markers(), self.claims()), (4, 1, []))
        self.assertIn('its evidence could not be kept', result.stderr)

    def test_a_closed_output_never_hides_the_exit(self):
        proc = subprocess.Popen([TOOL, 'run', '--agent', 't', '--ram', '1', '--threads', '1', '--', 'sh', '-c',
                                 f'sleep 0.5; echo started >> {self.marker}; exit 6'],
                                env={**self.env, 'FAKE_MODE': 'place'}, stdout=subprocess.DEVNULL, stderr=subprocess.PIPE)
        proc.stderr.close()
        self.assertEqual(proc.wait(timeout=60), 6)
        self.assertEqual((self.markers(), self.claims()), (1, []))

    def test_old_runs_are_pruned_and_active_ones_kept(self):
        runs = self.work / 'state' / 'agent-budget-runs'
        (runs / 'active').mkdir(parents=True)
        old = runs / 'old.jsonl'
        old.write_text('{}\n')
        os.utime(old, (time.time() - 60 * 86400,) * 2)
        live = runs / 'live.jsonl'
        live.write_text('{}\n')
        os.utime(live, (time.time() - 60 * 86400,) * 2)
        me = load_tool().read_stat(os.getpid())
        (runs / 'active' / f'{os.getpid()}.json').write_text(json.dumps({'pid': os.getpid(), 'start': me['start'], 'run': 'live'}))
        self.assertEqual(self.run_marked().returncode, 0)
        self.assertFalse(old.exists())
        self.assertTrue(live.exists())

    # --- status --------------------------------------------------------------------------------------------------------
    def test_status_names_the_pool_and_workers_left_behind(self):
        self.assertIn('pool: measuring, no kernel ceiling', self.tool('status', '--quick').stdout)
        scope = self.work / 'cgroup' / f'user.slice/user-{UID}.slice/user@{UID}.service/{SLICE}/agentjob-gone.scope'
        scope.mkdir(parents=True)
        for name in ('memory.max', 'memory.high', 'memory.swap.max'):
            (scope.parent / name).write_text('max\n')
        (scope.parent / 'memory.current').write_text(str(3 * GIB))
        (scope / 'memory.current').write_text(str(2 * GIB))
        (scope / 'cgroup.procs').write_text(f'{os.getpid()}\n')
        status = self.tool('status', '--quick').stdout
        self.assertIn(f'{SLICE} holds 3.0 GiB', status)
        # A scope no reservation covers (a run of an earlier release, or one by hand) is counted, and said unprotected.
        self.assertRegex(status, rf'\[scope\] pid {os.getpid()} .*agentjob-gone.scope .*using RAM 2.0 .*unprotected')
        (scope.parent / 'memory.high').unlink()
        self.assertIn('no readable memory accounting', self.tool('status', '--quick').stdout)   # all three, or no reading
        (scope.parent / 'memory.high').write_text('max\n')
        (scope.parent / 'memory.max').write_text('1073741824\n')
        self.assertIn('carries a limit', self.tool('status', '--quick').stdout)
        status = self.tool('status', '--quick', env={'AGENT_BUDGET_SLICE_FILE': str(self.work / 'none.slice')}).stdout
        self.assertIn('pool: not installed', status)

    def test_status_says_no_reading_rather_than_a_number(self):
        (self.work / 'meminfo').write_text('')
        (self.work / 'gpu-device').write_text('0, [N/A], [N/A], [N/A]\n')
        status = self.tool('status', '--quick')
        self.assertIn('MemAvailable no reading', status.stdout)
        self.assertIn('GPU: no reading', status.stdout)
        self.assertIn('free memory could not be read', status.stdout)

    # --- the amounts and the GPU reading ---------------------------------------------------------------------------------
    def test_amounts_must_be_finite_and_not_negative(self):
        for value in ('-1', 'nan', 'inf', '-inf', 'lots'):
            with self.subTest(value):
                result = self.tool('check', '--ram', value, '--threads', '1')
                self.assertEqual(result.returncode, 2, result.stderr)
        self.assertEqual(self.tool('check', '--ram', '1', '--vram', '-2', '--threads', '1').returncode, 2)
        self.assertEqual(self.tool('check', '--ram', '1', '--threads', '-1').returncode, 2)

    def test_a_gpu_job_needs_a_fresh_reading(self):
        (self.work / 'gpu-device').write_text('')
        result = self.tool('check', '--ram', '1', '--vram', '1', '--threads', '1')
        self.assertEqual(result.returncode, 3)
        self.assertIn('could not verify free GPU memory', result.stdout)
        self.assertEqual(self.tool('check', '--ram', '1', '--threads', '1').returncode, 0)
        (self.work / 'gpu-device').write_text('0, 24576, 600, 23976\n')
        calls = self.work / 'nvsmi-calls'
        self.tool('status', '--quick')
        before = len(calls.read_text().split())
        self.assertEqual(self.tool('check', '--ram', '1', '--vram', '1', '--threads', '1').returncode, 0)
        self.assertEqual(len(calls.read_text().split()) - before, 2)   # read afresh, not from the 15 s cache


class Sums(unittest.TestCase):
    """The admission sums of the plan, as written (decision: jobs-in-a-measured-pool)."""

    @classmethod
    def setUpClass(cls):
        cls.tool = load_tool()

    def job(self, claimed_gb, live_gb, vram_claimed=0.0, vram_live=0.0, nested=False):
        return {'kind': 'claim', 'nested': nested, 'claimed': (claimed_gb * GIB, vram_claimed * GIB, 1),
                'live': (live_gb * GIB, vram_live * GIB, 0.0)}

    def snapshot(self, jobs, avail_gb, gpu=None):
        used = sum(max(j['claimed'][0], j['live'][0]) for j in jobs) / GIB
        vram = sum(max(j['claimed'][1], j['live'][1]) for j in jobs) / GIB
        left = {'ram': self.tool.LIMITS['ram'] - used, 'vram': self.tool.LIMITS['vram'] - vram, 'swap': 20, 'threads': 14}
        return {'stop': [], 'block': [], 'left': left, 'pending': self.tool.pending_of(jobs),
                'sys': {'avail': avail_gb, 'gpu': gpu}}

    def ask(self, ram=0.0, vram=0.0, threads=1):
        return types.SimpleNamespace(ram=ram, vram=vram, threads=threads)

    def test_host_example(self):
        # 12 GiB available; A claimed 8 and holds 6; B claimed 2 and holds 4: pending is 2 (B's overrun is not credited)
        jobs = [self.job(8, 6), self.job(2, 4)]
        st = self.snapshot(jobs, 12)
        self.assertEqual(st['pending']['ram'], 2 * GIB)
        self.assertEqual(self.tool.refusal_reasons(st, self.ask(ram=6), None), [])
        refused = self.tool.refusal_reasons(st, self.ask(ram=7), None)
        self.assertEqual(len(refused), 1)
        self.assertIn('so 6.0 GiB fits now', refused[0])

    def test_gpu_example(self):
        # 8 GiB free on the card; one claim of 6 holds 4 there; margin 1: another 5 fits, 6 does not
        jobs = [self.job(1, 1, vram_claimed=6, vram_live=4)]
        gpu = {'free': 8 * GIB, 'total': 24 * GIB, 'used': 16 * GIB, 'apps': {}}
        st = self.snapshot(jobs, 60, gpu)
        self.assertEqual(self.tool.refusal_reasons(st, self.ask(ram=1, vram=5), gpu), [])
        refused = self.tool.refusal_reasons(st, self.ask(ram=1, vram=6), gpu)
        self.assertEqual(len(refused), 1)
        self.assertIn('so 5.0 GiB fits now', refused[0])

    def test_a_nested_claim_is_not_counted_twice(self):
        self.assertEqual(self.tool.pending_of([self.job(8, 2), self.job(8, 0, nested=True)])['ram'], 6 * GIB)

    def test_no_gpu_reading_refuses_only_gpu_jobs(self):
        st = self.snapshot([], 60)
        self.assertEqual(self.tool.refusal_reasons(st, self.ask(ram=1), {'error': 'x'}), [])
        refused = self.tool.refusal_reasons(st, self.ask(ram=1, vram=1), {'error': 'nvidia-smi failed'})
        self.assertIn('could not verify free GPU memory (nvidia-smi failed)', refused[0])

    def test_gpu_parser(self):
        work = Path(tempfile.mkdtemp(prefix='agent-budget-gpu-'))
        self.addCleanup(shutil.rmtree, work, True)
        fake = work / 'nvidia-smi'
        cases = [
            ('one device, no programs', '0, 24576, 600, 23976\n', '', {'free': 23976, 'total': 24576, 'apps': {}}),
            ('one device and a program', '0, 24576, 4600, 19976\n', '123, 4000\n', {'free': 19976, 'apps': {123: 4000}}),
            ('a program line that is no number', '0, 24576, 600, 23976\n', '123, [N/A]\n', {'partial': True, 'apps': {}}),
            ('two devices', '0, 24576, 600, 23976\n1, 24576, 600, 23976\n', '', None),
            ('not a number', '0, [N/A], 600, 23976\n', '', None),
            ('the old short query', '600, 24576\n', '', None),
            ('a negative number', '0, 24576, -1, 23976\n', '', None),
            ('nothing at all', '', '', None),
        ]
        for name, device, apps, want in cases:
            with self.subTest(name):
                fake.write_text(f"#!/bin/sh\ncase \"$1\" in\n  --query-gpu*) printf '{device}' ;;\n"
                                f"  --query-compute-apps*) printf '{apps}' ;;\nesac\n")
                fake.chmod(0o755)
                self.tool.NVSMI = str(fake)
                got = self.tool.gpu_read()
                if want is None:
                    self.assertIn('error', got)
                    continue
                self.assertNotIn('error', got, got)
                for key, value in want.items():
                    if key == 'apps':
                        value = {pid: mib * 1024 ** 2 for pid, mib in value.items()}
                    elif key in ('free', 'total'):
                        value *= 1024 ** 2
                    self.assertEqual(got[key], value, key)
        self.tool.NVSMI = str(work / 'missing')
        self.assertIn('error', self.tool.gpu_read())


class Cheap(Pool):
    """The watcher's own processor time, measured: the relay counts the wrapper's time as the job's, and one second in
    900 keeps a PC on (decision: jobs-in-a-measured-pool)."""
    BOUND_SLOW = 0.3 / 900        # CPU seconds per second of the job after the first minute: under a third of the rule
    BOUND_FAST = 0.5 / 60         # the first minute, at a sample a second: with the rest, under 1 s in the first 900 s

    def cpu(self, pid):
        total = 0
        for task in Path(f'/proc/{pid}/task').iterdir():
            try:
                total += int((task / 'schedstat').read_text().split()[0])
            except (OSError, ValueError, IndexError):
                continue
        return total / 1e9

    def measure(self, pace, seconds):
        proc = self.start('run', '--agent', 't', '--ram', '1', '--threads', '1', '--', 'sleep', str(seconds + 4),
                          env={'AGENT_BUDGET_PACE': pace})
        self.assertTrue(self.wait_for(lambda: self.children(proc.pid) and self.comm(self.children(proc.pid)[0]) == 'sleep'))
        time.sleep(1.5)
        first, started = self.cpu(proc.pid), time.monotonic()
        time.sleep(seconds)
        used, elapsed = self.cpu(proc.pid) - first, time.monotonic() - started
        proc.terminate()
        proc.communicate(timeout=30)
        return used / elapsed

    def test_the_watcher_costs_almost_nothing(self):
        slow = self.measure('1,0,10,2,30,900', 12)
        fast = self.measure('1,60,10,2,30,900', 8)
        print(f'\nwatcher cost: {slow * 900:.4f} CPU s per 900 s at the slow pace, {fast * 60:.4f} CPU s per minute '
              'at the first minute\'s pace', file=sys.stderr)
        self.assertLess(slow, self.BOUND_SLOW)
        self.assertLess(fast, self.BOUND_FAST)

    # Cheap reuses Pool's fixtures only; its tests are not run twice.
    for _name in [n for n in dir(Pool) if n.startswith('test_')]:
        locals()[_name] = None
    del _name


if __name__ == '__main__':
    unittest.main(verbosity=2)
