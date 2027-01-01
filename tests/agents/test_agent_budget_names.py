#!/usr/bin/env python3
"""Who started a job, and which job was stopped for memory (decision: jobs-name-their-agent): the label read from the
tmux pane, where it shows, the one notice, the kept memory stops, and the sizes of jobs behind env, taskset and nice.
The stand-ins of test_agent_budget_pool are used; the names are also read from a real tmux server on a socket of the
test's own. No notice reaches a screen and nothing reaches the real job pool.
Run: tests/run.py budget (or this file directly)."""
import json
import os
from pathlib import Path
import shutil
import stat
import subprocess
import sys
import tempfile
import time
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
sys.path.insert(0, str(Path(__file__).resolve().parent))
import support  # noqa: E402
import test_agent_budget_pool as pool_fakes  # noqa: E402  (the stand-ins only; its tests are not collected here)

GIB = 1024 ** 3
SERVER_PID = '4242'
# The release before jobs named their agent: old and new tools run side by side while a relay keeps its own.
OLD_RELEASE = '57fea3e'

# tmux as agent-budget asks it: display-message on one socket for one pane. State: {"pid", "panes": {id: {...}}}.
FAKE_TMUX = r'''#!/usr/bin/env python3
import json, os, sys
args = sys.argv[1:]
work = os.environ['FAKE_WORK']
with open(os.path.join(work, 'tmux.log'), 'a') as log:
    log.write(json.dumps(args) + '\n')
with open(os.path.join(work, 'tmux.json')) as file:
    state = json.load(file)
if state.get('hang'):
    os.execvp('sleep', ['sleep', '30'])
pane, text = args[args.index('-t') + 1], args[-1]
found = state['panes'].get(pane)
values = {'pid': state['pid'], 'pane_id': pane if found is not None else '', '@workspace_label': '', '@name': '',
          '@pair_role': '', **(found or {})}
for key, value in values.items():
    text = text.replace('#{%s}' % key, value)
print(text)
'''

# A job that writes an out-of-memory event into its own stand-in scope, then dies as the kernel would end it.
OOM_EVENT = ('import glob, os\nroot = os.environ["AGENT_BUDGET_CGROUP_ROOT"]\n'
             'me = next(os.path.dirname(f) for f in glob.glob(root + "/**/agentjob-*.scope/cgroup.procs", recursive=True)'
             ' if open(f).read().split() == [str(os.getpid())])\n'
             'open(me + "/memory.events.local", "w").write("oom 1\\noom_kill 1\\noom_group_kill 1\\n")\n'
             'os.kill(os.getpid(), 9)\n')
KILLED = 'import os\nos.kill(os.getpid(), 9)\n'


class Fixture(unittest.TestCase):
    MODE = 'enforce'

    def setUp(self):
        fixture = pool_fakes.Pool('test_markers_for_each_exit')
        fixture.MODE = self.MODE
        fixture.setUp()
        self.addCleanup(fixture.doCleanups)
        self.fixture, self.work = fixture, fixture.work
        self.state = self.work / 'state'
        fake = self.work / 'fakes' / 'tmux'
        fake.write_text(FAKE_TMUX)
        fake.chmod(0o755)
        fixture.env['AGENT_BUDGET_TMUX'] = str(fake)

    def panes(self, panes=None, **more):
        state = {'pid': SERVER_PID, 'panes': panes if panes is not None else
                 {'%3': {'@workspace_label': 'Workspace 1', '@name': 'Agent 3', '@pair_role': 'coder'}}, **more}
        (self.work / 'tmux.json').write_text(json.dumps(state))

    def inside(self, pane='%3', pid=SERVER_PID):
        return {'TMUX': f'{self.work}/socket,{pid},0', 'TMUX_PANE': pane}

    def claim(self, env, agent='typed'):
        """The claim a `claim --pid` writes from this environment, read back; then released."""
        sleeper = subprocess.Popen(['sleep', '60'])
        self.addCleanup(sleeper.wait)
        self.addCleanup(sleeper.kill)
        made = self.fixture.tool('claim', '--pid', str(sleeper.pid), '--agent', agent, '--ram', '1', '--threads', '1', env=env)
        self.assertEqual(made.returncode, 0, made.stderr)
        data = json.loads(self.fixture.claims()[0].read_text())
        self.fixture.tool('release', str(sleeper.pid), env=env)
        return data

    def run_job(self, code, env=None, what='GPU test 3', agent='codex', **more):
        return self.fixture.tool('run', '--agent', agent, '--ram', '1', '--threads', '1', '--what', what, '--',
                                 'python3', '-c', code, env={**(env or {}), **more})

    def notices(self):
        log = self.work / 'notify.log'
        return [json.loads(line) for line in log.read_text().splitlines()] if log.exists() else []

    def stops_file(self):
        return self.state / 'agent-budget-stops.json'

    def stops(self):
        return json.loads(self.stops_file().read_text())


class Names(Fixture):
    def test_a_real_tmux_names_the_members_of_every_shape(self):
        socket = self.work / 'tmux.sock'
        quiet = {k: v for k, v in os.environ.items() if k not in ('TMUX', 'TMUX_PANE')}

        def tmux(*args):
            done = subprocess.run(['tmux', '-u', '-S', str(socket), '-f', '/dev/null', *args], env=quiet,
                                  capture_output=True, text=True, timeout=20)
            self.assertEqual(done.returncode, 0, done.stderr)
            return done.stdout.strip()

        tmux('new-session', '-d', '-s', 's', '-x', '200', '-y', '200', 'sleep 120')
        self.addCleanup(subprocess.run, ['tmux', '-S', str(socket), 'kill-server'], env=quiet, capture_output=True)
        tmux('set-option', '-t', 's', '@workspace_label', 'Workspace 1')
        server, pane = tmux('display-message', '-p', '#{pid}'), tmux('display-message', '-p', '#{pane_id}')
        env = {'AGENT_BUDGET_TMUX': 'tmux', 'TMUX': f'{socket},{server},0', 'TMUX_PANE': pane, 'LC_ALL': 'C'}
        shapes = {'pair': ('orchestrator', 'coder'), 'three': ('orchestrator', 'coder', 'researcher'),
                  'four': ('orchestrator', 'coder', 'researcher', 'auditor')}
        tmux('set-option', '-p', '-t', pane, '@name', 'Agent 3')
        for shape, roles in shapes.items():
            for role in roles:
                with self.subTest(shape=shape, role=role):
                    tmux('set-option', '-p', '-t', pane, '@pair_role', role)
                    self.assertEqual(self.claim(env)['label'], f'Workspace 1 · Agent 3 ({role})')
        tmux('set-option', '-p', '-u', '-t', pane, '@pair_role')
        self.assertEqual(self.claim(env)['label'], 'Workspace 1 · Agent 3')     # no role: left out
        tmux('set-option', '-p', '-t', pane, '@name', 'Zoë\nsecond\x1b[2J line \u202e ' + 'x' * 200)
        label = self.claim(env)['label']
        self.assertTrue(label.startswith('Workspace 1 · Zoë second [2J line x'), label)
        self.assertTrue(label.isprintable() and len(label) <= len('Workspace 1 · ') + 32, repr(label))
        self.assertNotIn('label', self.claim(dict(env, TMUX=f'{socket},{int(server) + 1},0')))   # an older server's pane
        self.assertNotIn('label', self.claim(dict(env, TMUX_PANE='%999')))

    def test_without_a_sure_answer_the_typed_name_stays(self):
        self.panes()
        cases = [('no tmux', {'TMUX': '', 'TMUX_PANE': ''}), ('no pane', self.inside(pane='')),
                 ('another server', self.inside(pid='1')), ('a pane that is gone', self.inside(pane='%9'))]
        for name, env in cases:
            with self.subTest(name):
                self.assertNotIn('label', self.claim(env))
        self.panes({'%3': {'@workspace_label': 'Workspace 1', '@pair_role': 'coder'}})      # a pane without a name
        self.assertNotIn('label', self.claim(self.inside()))
        self.panes({'%3': {'@name': 'Agent 3'}})                                          # not in a Workspace
        self.assertEqual(self.claim(self.inside())['label'], 'Agent 3')

    def test_a_tmux_that_never_answers_only_costs_its_time_limit(self):
        self.assertEqual(pool_fakes.load_tool().LABEL_SECONDS, 2.0)
        self.panes(hang=True)
        started = time.monotonic()
        done = self.run_job('pass', env=self.inside(), AGENT_BUDGET_LABEL_SECONDS='0.5')
        self.assertEqual(done.returncode, 0, done.stderr)
        self.assertLess(time.monotonic() - started, 15)
        self.assertIn('agent-budget: claimed RAM 1 GB', done.stderr)
        self.assertEqual(len((self.work / 'tmux.log').read_text().splitlines()), 1)

    def test_the_label_shows_everywhere_and_stays_as_at_launch(self):
        self.panes()
        name = 'Workspace 1 · Agent 3 (coder)'
        proc = self.fixture.start('run', '--agent', 'typed-name', '--ram', '1', '--threads', '1', '--what', 'what words',
                                  '--', 'sleep', '30', env=self.inside())
        self.assertTrue(self.fixture.wait_for(lambda: len(self.fixture.claims()) == 1
                                              and list((self.state / 'agent-budget-runs' / 'active').glob('*.json'))))
        self.assertEqual(len((self.work / 'tmux.log').read_text().splitlines()), 1)       # one call per start
        self.panes({'%3': {'@workspace_label': 'Workspace 9', '@name': 'Renamed'}})        # renamed after the start
        claim = json.loads(self.fixture.claims()[0].read_text())
        self.assertEqual((claim['label'], claim['agent'], claim['pane']), (name, 'typed-name', '%3'))
        status = self.fixture.tool('status', '--quick').stdout
        row = next(line for line in status.splitlines() if '[claim]' in line)
        self.assertIn(f'{name} what words', ' '.join(row.split()))
        self.assertNotIn('typed-name', row)
        painted = self.fixture.tool('status', '--quick', env={'CLICOLOR_FORCE': '1'}).stdout
        self.assertRegex(painted, r'\x1b\[[0-9;]*mcoder')                                # the palette's role colour
        (self.work / 'tmux.json').write_text(json.dumps({'pid': SERVER_PID, 'panes': {}}))     # and closed
        self.assertIn(name, self.fixture.tool('status', '--quick').stdout)
        described = [word for word in json.loads(self.fixture.log.read_text().splitlines()[0])
                     if word.startswith('--description=')]
        self.assertEqual(described, ['--description=agent-budget job · Workspace 1 · Agent 3'])
        proc.terminate()
        _, err = proc.communicate(timeout=30)
        self.assertIn(f'agent-budget: {name} claimed RAM 1 GB', err)
        self.assertRegex(err, r'agent-budget: run [0-9a-f]{12}, Workspace 1 · Agent 3 \(coder\): claimed 1 GB')
        runs = ''.join(p.read_text() for p in (self.state / 'agent-budget-runs').glob('*.jsonl'))
        self.assertNotIn('Workspace 1', runs)                                             # run records stay nameless

    def test_old_and_new_tool_side_by_side(self):
        self.panes()
        old = self.work / 'agent-budget-old'
        old.write_bytes(subprocess.run(['git', '-C', str(support.REPO), 'show', f'{OLD_RELEASE}:payload/agents/bin/agent-budget'],
                                       capture_output=True, check=True).stdout)
        old.chmod(0o755)
        env = {**self.fixture.env, 'FAKE_MODE': 'place', **self.inside()}
        older = subprocess.Popen([str(old), 'run', '--agent', 'old-name', '--ram', '1', '--threads', '1', '--', 'sleep', '30'],
                                 env=env, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
        self.fixture.procs.append(older)
        self.assertTrue(self.fixture.wait_for(lambda: len(self.fixture.claims()) == 1))
        self.assertIn('old-name', self.fixture.tool('status', '--quick').stdout)
        self.fixture.start('run', '--agent', 'new-name', '--ram', '1', '--threads', '1', '--', 'sleep', '30', env=self.inside())
        self.assertTrue(self.fixture.wait_for(lambda: len(self.fixture.claims()) == 2))
        claims = {c['agent']: c for c in (json.loads(p.read_text()) for p in self.fixture.claims())}
        self.assertEqual((claims['old-name'].get('label'), claims['new-name'].get('label')),
                         (None, 'Workspace 1 · Agent 3 (coder)'))                  # the old tool reads the new claim below
        seen =subprocess.run([str(old), 'status', '--quick'], env=env, capture_output=True, text=True, timeout=60)
        self.assertEqual((seen.returncode, 'new-name' in seen.stdout), (0, True), seen.stdout + seen.stderr)
        older.terminate()
        _, err = older.communicate(timeout=30)
        self.assertIn('claimed 1 GB', err)
        self.assertEqual(len(self.fixture.claims()), 1)


class Stops(Fixture):
    def oom(self, level=1, env=None, **more):
        return self.run_job(OOM_EVENT if level == 1 else KILLED, env=env, FAKE_RESULT='oom-kill', FAKE_ACTIVE='failed',
                            FAKE_PEAK=str(int(1.6 * GIB)), **more)

    def test_a_job_stopped_at_its_wall_gives_one_notice_and_is_kept(self):
        self.panes()
        done = self.oom(env=self.inside())
        self.assertEqual(done.returncode, 137, done.stderr)
        self.assertIn('hit its own memory wall', done.stderr)
        who = 'Workspace 1 · Agent 3 (coder)'
        self.assertEqual(self.notices(), [['-a', 'Agent jobs', '-u', 'normal', '--', f'{who}: job stopped for memory',
                                           '"GPU test 3" used 1.6 GB and its limit was 1.5 GB. Other jobs were not touched.']])
        kept = self.stops()
        self.assertEqual(len(kept), 1)
        self.assertEqual({k: kept[0][k] for k in ('label', 'what', 'claim_gb', 'wall', 'peak', 'level')},
                         {'label': who, 'what': 'GPU test 3', 'claim_gb': 1.0, 'wall': 1536 * 1024 * 1024,
                          'peak': int(1.6 * GIB), 'level': 1})
        self.assertRegex(kept[0]['run'], r'^[0-9a-f]{12}$')
        self.assertEqual(stat.S_IMODE(self.stops_file().stat().st_mode), 0o600)

    def test_a_stop_with_the_limit_unknown_says_only_that(self):
        done = self.oom(level=2, what='fits <in> & out')
        self.assertEqual(done.returncode, 137, done.stderr)
        self.assertIn('which limit is not known', done.stderr)
        self.assertEqual([n[-2:] for n in self.notices()],
                         [['codex: job stopped for memory', 'The system stopped "fits &lt;in&gt; &amp; out" for memory.']])
        self.assertEqual(self.stops()[0]['level'], 2)

    def test_no_other_end_gives_a_notice_or_a_kept_stop(self):
        for name, code, more in (('a good end', 'pass', {}), ('exit 1', 'raise SystemExit(1)', {}),
                                 ('exit 137', 'raise SystemExit(137)', {}), ('a signal', KILLED, {}),
                                 ('an event without the result', OOM_EVENT, {'FAKE_RESULT': 'signal'})):
            with self.subTest(name):
                self.run_job(code, **more)
        self.assertEqual(self.notices(), [])
        self.assertFalse(self.stops_file().exists())
        self.oom()                                                    # and the same stand-ins do hear a real stop
        self.assertEqual((len(self.notices()), len(self.stops())), (1, 1))

    def test_a_failing_or_missing_notify_send_changes_nothing(self):
        for name, more in (('failing', {'FAKE_NOTIFY': 'fail'}), ('missing', {'AGENT_BUDGET_NOTIFY': str(self.work / 'none')})):
            with self.subTest(name):
                done = self.oom(**more)
                self.assertEqual(done.returncode, 137, done.stderr)
                self.assertNotIn('Traceback', done.stderr)
        self.assertEqual(len(self.stops()), 2)

    def stop_of(self, number, age=0.0):
        return {'t': time.time() - age, 'run': f'{number:012x}', 'label': f'agent {number}', 'what': f'job {number}',
                'claim_gb': 1.0, 'wall': 1536 * 1024 * 1024, 'peak': None, 'level': 1}

    def put(self, stops):
        self.state.mkdir(parents=True, exist_ok=True)
        self.stops_file().write_text(json.dumps(stops))

    def test_the_last_32_stops_are_kept_and_shown(self):
        self.put([self.stop_of(n, age=1000 - n) for n in range(32)])
        self.assertEqual(self.oom(what='the newest').returncode, 137)
        kept = self.stops()
        self.assertEqual((len(kept), kept[0]['what'], kept[-1]['what']), (32, 'job 1', 'the newest'))
        shown = self.fixture.tool('stops')
        lines = shown.stdout.splitlines()
        self.assertEqual((shown.returncode, len(lines)), (0, 32), shown.stderr)
        self.assertIn('"the newest"', lines[0])
        self.assertIn('"job 1"', lines[-1])
        status = self.fixture.tool('status', '--quick').stdout.split('Stopped for memory in the last 24 hours', 1)[1]
        block = status.split('\n\n')[0].splitlines()[1:]
        self.assertEqual(len(block), 3, status)
        self.assertIn('"the newest"', block[0])
        self.assertIn('"job 31"', block[1])

    def test_old_stops_leave_the_status_and_none_says_so(self):
        self.assertIn('no job has been stopped for memory', self.fixture.tool('stops').stdout)
        self.put([self.stop_of(1, age=90000)])
        self.assertNotIn('Stopped for memory', self.fixture.tool('status', '--quick').stdout)
        self.assertIn('"job 1"', self.fixture.tool('stops').stdout)

    def test_a_damaged_history_is_set_aside_never_fatal(self):
        for damaged in ('{not json', '{"t": 1}', '[{"t": "yesterday"}]', '[{"t": 1, "wall": "big"}]'):
            with self.subTest(damaged):
                self.state.mkdir(parents=True, exist_ok=True)
                self.stops_file().write_text(damaged)
                self.assertEqual(self.fixture.tool('status', '--quick').returncode, 0)
                shown = self.fixture.tool('stops')
                self.assertEqual((shown.returncode, 'damaged' in shown.stderr), (1, True), shown.stderr)
                self.assertEqual(self.stops_file().read_text(), damaged)              # reading leaves it
                done = self.oom()
                self.assertEqual(done.returncode, 137, done.stderr)
                self.assertEqual([s['what'] for s in self.stops()], ['GPU test 3'])
                aside = list(self.state.glob('agent-budget-stops.damaged-*.json'))
                self.assertIn(damaged, [path.read_text() for path in aside])
                for path in aside:
                    path.unlink()

    def test_rotating_run_records_keeps_the_stop(self):
        self.assertEqual(self.oom().returncode, 137)
        runs = self.state / 'agent-budget-runs'
        for number in range(401):
            (runs / f'{number:012x}.jsonl').write_text('{}\n')
        self.assertEqual(self.run_job('pass').returncode, 0)
        self.assertLessEqual(len(list(runs.glob('*.jsonl'))), 401)
        self.assertEqual([s['what'] for s in self.stops()], ['GPU test 3'])


class Wrappers(unittest.TestCase):
    """A job behind env, taskset or nice is learned by its own program, not as "env in this folder"."""

    @classmethod
    def setUpClass(cls):
        cls.tool = pool_fakes.load_tool()

    def setUp(self):
        self.here = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.here, True)
        os.mkdir(os.path.join(self.here, 'sub'))

    def kind(self, command, folder=None):
        return self.tool.job_kind(command.split(), folder or self.here)[0]

    def test_wrapped_jobs_keep_their_own_size(self):
        one, two = self.kind('python3 one.py'), self.kind('python3 two.py')
        self.assertNotEqual(self.kind('env A=1 python3 one.py'), self.kind('env A=1 python3 two.py'))
        for wrapper in ('env', 'env A=1 B=two', 'env -i', 'env -u HOME', 'env -uHOME', 'env --unset=HOME', 'env -- A=1',
                        '/usr/bin/env A=1', 'taskset -c 0-3', 'taskset --cpu-list=0,2', 'nice', 'nice -n 5', 'nice -n5',
                        'nice -10', 'nice --adjustment=5', 'nice -n 5 -- ', 'nice env A=1 taskset -c 1'):
            with self.subTest(wrapper):
                self.assertEqual(self.kind(f'{wrapper} python3 one.py'), one)
                self.assertEqual(self.kind(f'{wrapper} python3 two.py'), two)
        sub = self.kind('python3 one.py', os.path.join(self.here, 'sub'))
        for wrapper in ('env -C sub', 'env --chdir=sub', 'env -Csub'):
            with self.subTest(wrapper):
                self.assertEqual(self.kind(f'{wrapper} python3 one.py'), sub)
        self.assertEqual(self.kind('env A=1 ./run.sh'), self.kind('./run.sh'))

    def test_anything_less_clear_asks_for_a_name(self):
        for command in ('env -S python3', 'env -0', 'env -iu X python3 one.py', 'taskset 0x3 python3 one.py',
                        'taskset -p 12', 'nice --help', 'env A=1', 'env A=1 sh -c x', 'nice python3 -c x'):
            with self.subTest(command):
                key, why = self.tool.job_kind(command.split(), self.here)
                self.assertIsNone(key)
                self.assertTrue(why)
        self.assertTrue(self.tool.job_kind('env -S x'.split(), self.here, 'mine')[0])     # --kind still names it


if __name__ == '__main__':
    unittest.main(verbosity=2)
