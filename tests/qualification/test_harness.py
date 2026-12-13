#!/usr/bin/env python3
"""The trial harness (tools/trials/run.py, sandbox.py): its pieces, then both scripts rehearsed end to end with
stand-in agents on a private socket, judged by the checker, with a made-up owner home whose fingerprints must not move.

Run: tests/run.py qualification (or this file directly). The rehearsals take about half a minute each.
"""
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import time
import unittest
from unittest import mock

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))
import support  # noqa: E402

support.home()   # a direct run stages a home and runs again inside it
sys.path.insert(0, str(support.REPO))
from tools.trials import run as harness, sandbox, scripts  # noqa: E402

RUN = support.REPO / 'tools/trials/run.py'


def owner_home(root):
    """A made-up owner: an installed relay, a running pair's folder, a memory folder and Claude settings."""
    home = root / 'owner'
    for rel, text in (('.local/bin/agent-pair', '#!/bin/sh\necho owner\n'), ('.local/bin/workspace-control', '#!/bin/sh\n'),
                      ('.local/state/agent-pair/shutdown.json', '{"on": false}\n'), ('.claude/settings.json', '{}\n'),
                      ('ai-memory/MEMORY.md', '# Memory\n'), ('.local/state/agent-pair/pairs/20261213-010101-abcdef/status.json',
                                                              '{"mode": "running"}\n')):
        (home / rel).parent.mkdir(parents=True, exist_ok=True)
        (home / rel).write_text(text)
    (home / '.local/share/workbench/lib/gen-1').mkdir(parents=True)
    (home / '.local/share/workbench/lib/current').symlink_to('gen-1')
    desktop = root / 'desktop-tmux'
    desktop.mkdir()
    (desktop / 'workspace').write_text('')
    return home, desktop


class Pieces(unittest.TestCase):
    def setUp(self):
        self.root = Path(tempfile.mkdtemp(prefix='q'))
        self.addCleanup(shutil.rmtree, self.root, ignore_errors=True)
        self.layout = sandbox.Layout(self.root / 'run').make()

    def test_the_claude_options_are_the_trials(self):
        flags = harness.claude_flags(Path('/run/trial.json'))
        self.assertEqual(flags, ['--model', 'claude-haiku-5-5', '--effort', 'low', '--setting-sources', 'project',
                                 '--settings', '/run/trial.json', '--strict-mcp-config', '--permission-mode', 'dontAsk',
                                 '--tools', ''])
        self.assertEqual(flags[-2:], ['--tools', ''], '--tools takes a list: nothing may follow its empty value')

    def test_trial_settings_hold_only_the_candidates_hooks_run_in_the_run(self):
        data = sandbox.trial_settings(support.REPO, self.layout)
        source = json.loads((support.REPO / 'payload/agents/claude-settings.json').read_text())
        self.assertEqual(set(data), {'hooks', 'autoMemoryEnabled'})
        self.assertFalse(data['autoMemoryEnabled'])
        self.assertEqual(set(data['hooks']), set(source['hooks']))
        prefix = f'env HOME={self.layout.home} WORKSPACE_TMUX_SOCKET={self.layout.socket} {self.layout.home}/.local/bin/'
        for event, groups in data['hooks'].items():
            for group, original in zip(groups, source['hooks'][event]):
                self.assertEqual({k: v for k, v in group.items() if k != 'hooks'},
                                 {k: v for k, v in original.items() if k != 'hooks'})   # matchers kept
                for hook in group['hooks']:
                    self.assertTrue(hook['command'].startswith(prefix), hook['command'])
                    self.assertNotIn('@HOME@', hook['command'])
        self.assertEqual(json.loads(self.layout.settings.read_text()), data)

    def test_a_paid_run_needs_paid(self):
        with mock.patch('sys.stderr'), self.assertRaises(SystemExit):
            harness.parse(['--script', 'pair', '--agent', 'claude', '--runs-root', str(self.root)])

    def test_the_claude_launch_line_lends_only_the_owners_home(self):
        args = harness.parse(['--script', 'pair', '--agent', 'claude', '--paid', '--claude', '/bin/true', '--ticket',
                              str(self.root / 'ticket.json'), '--runs-root', str(self.root), '--owner-home',
                              str(self.root / 'owner'), '--run', 'x'])
        line = harness.Trial(args).launch_line('coder')
        self.assertEqual(line, 'exec env HOME=' + str(self.root / 'owner') + f" {Path('/bin/true').resolve()} --model claude-haiku-5-5 "
                         '--effort low --setting-sources project --settings ' + str(args.run_dir / 'trial.json')
                         + " --strict-mcp-config --permission-mode dontAsk --tools ''")

    def test_the_environment_drops_the_desktop_tmux_and_agent_pointers(self):
        live = {'DISPLAY': ':0', 'TMUX': '/tmp/tmux-1/workspace,1,0', 'TMUX_PANE': '%3', 'CLAUDECODE': '1',
                'CLAUDE_CODE_ENTRYPOINT': 'cli', 'AGENT_PAIR_DIR': '/x', 'WORKSPACE_STATE_DIR': '/x', 'SSH_AUTH_SOCK': '/x',
                'XAUTHORITY': '/x', 'DBUS_SESSION_BUS_ADDRESS': 'unix:path=/run/user/1/bus'}
        with mock.patch.dict(os.environ, live):
            env = sandbox.clean_env(self.layout)
        for key in ('DISPLAY', 'TMUX', 'TMUX_PANE', 'CLAUDECODE', 'CLAUDE_CODE_ENTRYPOINT', 'AGENT_PAIR_DIR',
                    'WORKSPACE_STATE_DIR', 'SSH_AUTH_SOCK', 'XAUTHORITY'):
            self.assertNotIn(key, env)
        self.assertEqual((env['HOME'], env['WAYLAND_DISPLAY'], env['WORKSPACE_TMUX_SOCKET']),
                         (str(self.layout.home), 'no-screen', str(self.layout.socket)))
        self.assertTrue(env['DBUS_SESSION_BUS_ADDRESS'].startswith('unix:path=' + str(self.layout.runtime)))
        self.assertEqual(env['PATH'].split(os.pathsep)[:2], [str(self.layout.bin), str(self.layout.home / '.local/bin')])
        self.assertEqual(env['AGENT_PAIR_SAVE_COMMAND'], 'true')
        self.assertEqual(env['AGENT_PAIR_POWEROFF'], str(self.layout.bin / 'poweroff'))

    def test_the_workspace_socket_and_desktop_servers_are_refused(self):
        for bad in (Path('/tmp/x/workspace'), sandbox.DESKTOP_TMUX / 'default', sandbox.DESKTOP_RUNTIME / 'tmux.sock',
                    Path('relative.sock')):
            with self.assertRaises(sandbox.Refused):
                sandbox.check_socket(bad)
        self.assertEqual(sandbox.check_socket(self.layout.socket), self.layout.socket)

    def test_the_traps_record_and_refuse(self):
        sandbox.write_traps(self.layout)
        env = sandbox.clean_env(self.layout)
        for command, code in ((['poweroff'], 1), (['tmux', '-L', 'workspace', 'ls'], 1), (['zenity', '--info'], 1),
                              (['claude', '--help'], 1), (['notify-send', 'hello'], 0),
                              (['systemctl', 'is-system-running'], 0), (['systemctl', 'poweroff'], 1)):
            result = subprocess.run([str(self.layout.bin / command[0]), *command[1:]], env=env, capture_output=True,
                                    text=True)
            self.assertEqual(result.returncode, code, command)
        lines = self.layout.traps_log.read_text().splitlines()
        self.assertEqual(len(lines), 7)
        standins = [line.split('\t')[0] for line in lines if line.split('\t')[1].startswith('stand-in')]
        self.assertEqual(standins, ['notify-send hello', 'systemctl is-system-running'])

    def test_fingerprints_see_changes_inside_the_relay_and_workspace_folders(self):
        home, desktop = owner_home(self.root)
        status = home / '.local/state/agent-pair/pairs/20261213-010101-abcdef/status.json'
        record = home / '.local/state/workspace/workspaces/0123456789abcdef0123456789abcdef.json'
        record.parent.mkdir(parents=True)
        record.write_text('{"closed": null}\n')
        before = sandbox.fingerprint(home, desktop)
        stamp = status.stat()
        status.write_text('{"mode": "paused"}\n')    # same size, same time: only the content says it changed
        os.utime(status, ns=(stamp.st_atime_ns, stamp.st_mtime_ns))
        self.assertNotEqual(sandbox.fingerprint(home, desktop)['items'], before['items'])
        before = sandbox.fingerprint(home, desktop)
        (status.parent / 'events').mkdir()
        (status.parent / 'events/1-coder.json').write_text('{}')   # a new file deep inside an existing relay folder
        self.assertNotEqual(sandbox.fingerprint(home, desktop)['items'], before['items'])
        before = sandbox.fingerprint(home, desktop)
        record.write_text('{"closed": 1}\n')
        changed = sandbox.fingerprint(home, desktop)
        self.assertNotEqual(changed['items'], before['items'])
        self.assertEqual(sandbox.fingerprint_changes(before['items'], changed['items']),
                         ['tree ~/.local/state/workspace (1 changed)'])

    def test_the_workspace_monitors_heartbeat_is_not_a_change_but_any_other_edit_is(self):
        """The owner's Workspace monitor rewrites an open workspace's record every minute with a new last_seen only."""
        home, desktop = owner_home(self.root)
        record = home / '.local/state/workspace/workspaces/0123456789abcdef0123456789abcdef.json'
        record.parent.mkdir(parents=True)
        saved = {'key': '0123456789abcdef0123456789abcdef', 'folder': '/x', 'label': 'Workspace 1', 'windows': [],
                 'opened': 1.0, 'closed': None, 'last_seen': 100.0}
        record.write_text(json.dumps(saved))
        before = sandbox.fingerprint(home, desktop)
        record.write_text(json.dumps({**saved, 'last_seen': 160.25}))
        os.utime(record, (2_000_000_000, 2_000_000_000))
        self.assertEqual(sandbox.fingerprint(home, desktop)['items'], before['items'])
        record.write_text(json.dumps({**saved, 'last_seen': 220.0, 'closed': 220.0}))
        self.assertEqual(sandbox.fingerprint_changes(before['items'], sandbox.fingerprint(home, desktop)['items']),
                         ['tree ~/.local/state/workspace (1 changed)'])

    def test_a_fifo_in_the_owners_state_is_fingerprinted_by_type_never_opened(self):
        """Opening a FIFO with no writer blocks for ever: special entries are known by lstat, never read."""
        home, desktop = owner_home(self.root)
        os.mkfifo(home / '.local/state/agent-pair/pairs/20261213-010101-abcdef/events.fifo')
        code = ('import json, sys; sys.path.insert(0, sys.argv[1]); from tools.trials import sandbox; '
                'print(json.dumps(sandbox.fingerprint(sys.argv[2], sys.argv[3])["items"]["tree ~/.local/state/agent-pair"]))')
        try:
            result = subprocess.run([sys.executable, '-c', code, str(support.REPO), str(home), str(desktop)],
                                    capture_output=True, text=True, timeout=20)
        except subprocess.TimeoutExpired:
            self.fail('the fingerprint blocked on a FIFO in the owner\'s state')
        self.assertIn(['fifo'], json.loads(result.stdout).values(), result.stderr)

    def project(self, scratch=True):
        project = self.root / 'project'
        project.mkdir(exist_ok=True)
        subprocess.run(['git', 'init', '-q', str(project)], check=True)
        if scratch:
            (project / '.scratch').mkdir(exist_ok=True)
        return project

    def test_evidence_waits_for_the_projects_scratch(self):
        """The OpenCode sandbox masks a project's .scratch only if it is there when the sandbox starts (Codex, round 2)."""
        project = self.project(scratch=False)
        run_dir = project / '.scratch/trials/v4-x/r'
        self.assertIn('does not exist yet', sandbox.evidence_problem(run_dir, processes=[]))
        args = harness.parse(['--script', 'pair', '--runs-root', str(project / '.scratch/trials'), '--run', 'r',
                              '--owner-home', str(self.root / 'owner')])
        with self.assertRaises(sandbox.Refused):
            harness.Trial(args)
        self.assertFalse((project / '.scratch').exists(), 'the refused run made the .scratch it was waiting for')
        (project / '.scratch').mkdir()
        self.assertEqual(sandbox.evidence_problem(run_dir, processes=[]), '')
        self.assertIn('outside its .scratch', sandbox.evidence_problem(project / 'runs/r', processes=[]))
        self.assertEqual(sandbox.evidence_problem(self.root / 'elsewhere/r', processes=[]), '')   # no project at all

    def test_evidence_is_refused_while_any_opencode_sandbox_runs(self):
        """Whatever its age: a sandbox of the previous release masked no .scratch at all (Codex, round 3)."""
        project = self.project()
        run_dir, since = project / '.scratch/trials/v4-x/r', (project / '.scratch').stat().st_ctime
        for pid, started in ((4242, since - 5), (4243, since + 5)):
            problem = sandbox.evidence_problem(run_dir, processes=[(pid, started)])
            self.assertIn(str(pid), problem)
            self.assertIn('previous release', problem)
        self.assertEqual(sandbox.evidence_problem(run_dir, processes=[]), '')

    def test_only_the_project_roots_own_scratch_holds_evidence(self):
        """The sandbox masks only <project root>/.scratch: a nested subdir/.scratch stays visible (Codex, round 3)."""
        project = self.project()
        (project / 'subdir/.scratch').mkdir(parents=True)
        problem = sandbox.evidence_problem(project / 'subdir/.scratch/trials/v4-x/r', processes=[])
        self.assertIn(str(project / '.scratch'), problem)
        self.assertIn('only', problem)
        self.assertEqual(sandbox.evidence_problem(project / '.scratch/trials/v4-x/r', processes=[]), '')

    def test_a_running_opencode_sandbox_is_found_by_its_start_time(self):
        stand_in = self.root / 'bin' / 'opencode-sandbox'
        stand_in.parent.mkdir()
        stand_in.write_text('import time\ntime.sleep(60)\n')
        started = time.time()
        process = subprocess.Popen([sys.executable, str(stand_in)])
        self.addCleanup(process.wait)
        self.addCleanup(process.kill)
        deadline = time.monotonic() + 10
        while time.monotonic() < deadline and process.pid not in dict(sandbox.opencode_sandboxes()):
            time.sleep(0.1)
        found = dict(sandbox.opencode_sandboxes())
        self.assertIn(process.pid, found)
        self.assertLess(abs(found[process.pid] - started), 5)
        time.sleep(0.2)
        project = self.project()   # its .scratch is made after the sandbox started
        self.assertIn(str(process.pid), sandbox.evidence_problem(project / '.scratch/trials/v4-x/r'))

    def test_linked_project_settings_are_refused_and_any_edit_changes_the_identity(self):
        """Codex, round 3: a linked settings file was fingerprinted by its link's spelling only, and an edit without a
        'hooks' key passed the recheck."""
        project = self.project()
        agents = project / '.scratch/trials/v4-x/r/project'
        agents.mkdir(parents=True)
        owner = self.root / 'owner'
        (project / '.claude').mkdir()
        settings = project / '.claude/settings.json'
        settings.write_text('{"model": "a"}')
        self.assertEqual(sandbox.project_settings(agents, owner)[0], [])
        before = sandbox.project_identity(agents, owner)
        settings.write_text('{"model": "b"}')   # no hooks added: still another set of settings
        self.assertNotEqual(sandbox.project_identity(agents, owner), before)
        target = self.root / 'elsewhere-settings.json'
        target.write_text('{"model": "a"}')
        settings.unlink()
        settings.symlink_to(target)
        linked = sandbox.project_identity(agents, owner)
        target.write_text('{"model": "c"}')   # the target edited in place, the link unchanged
        problems = sandbox.project_settings(agents, owner)[0]
        self.assertTrue(any('symbolic link' in p and str(settings) in p for p in problems), problems)
        self.assertNotEqual(sandbox.project_identity(agents, owner), linked)
        settings.unlink()
        settings.write_text('{}')
        (project / '.claude/settings.local.json').symlink_to(target)
        self.assertTrue(any('settings.local.json' in p for p in sandbox.project_settings(agents, owner)[0]))

    def test_fingerprints_hold_digests_never_names_or_contents(self):
        home, desktop = owner_home(self.root)
        record = home / '.local/state/workspace/workspaces/0123456789abcdef0123456789abcdef.json'
        record.parent.mkdir(parents=True)
        record.write_text('{"folder": "secret-project"}\n')
        before = sandbox.fingerprint(home, desktop)
        (home / 'ai-memory/client-plans.md').write_text('private\n')
        after = json.dumps(sandbox.fingerprint(home, desktop, since=before['taken'] - 1))
        for private in ('20261213-010101-abcdef', '0123456789abcdef0123456789abcdef', 'secret-project', 'client-plans',
                        'running', 'private'):
            self.assertNotIn(private, after)

    def test_a_transcript_is_copied_only_when_it_is_the_trial_sessions(self):
        args = harness.parse(['--script', 'pair', '--agent', 'claude', '--paid', '--claude', '/bin/true', '--ticket',
                              str(self.root / 'ticket.json'), '--runs-root', str(self.root), '--owner-home',
                              str(self.root / 'owner'), '--run', 't'])
        trial = harness.Trial(args)
        session, other = 'session-trial-one', 'session-other-two'
        folder = self.root / 'projects'
        folder.mkdir()

        def transcript(name, sessions, where=folder):
            where.mkdir(exist_ok=True)
            path = where / f'{name}.jsonl'
            path.write_text(''.join(json.dumps({'type': 'user', 'sessionId': s, 'message': {'role': 'user', 'content': 'Hi'}})
                                    + '\n' for s in sessions))
            return str(path)

        good = transcript(session, [session, session])
        events = [{'hook_event_name': 'UserPromptSubmit', 'session_id': session, 'transcript_path': good}]
        rows, why = trial.transcript_rows('coder', events, good)
        self.assertEqual((len(rows), why), (2, ''))   # its two prompts
        self.assertEqual((args.run_dir / 'evidence/transcripts/coder.jsonl').read_bytes(), Path(good).read_bytes())
        bare = folder / 'bare' / f'{session}.jsonl'   # rightly named, yet no line says which session it is
        bare.parent.mkdir()
        bare.write_text(json.dumps({'type': 'user', 'message': {'role': 'user', 'content': 'Hi'}}) + '\n')
        linked = folder / 'linked' / f'{session}.jsonl'
        linked.parent.mkdir()
        linked.symlink_to(good)
        cases = {'named for another session': (transcript(other, [session]), good),
                 'holding another session': (transcript(session, [session, other], folder / 'mixed'), None),
                 'holding no line of its session': (str(bare), None),
                 'a link, not the file': (str(linked), None),
                 'not the pane\'s own': (good, '/elsewhere/' + session + '.jsonl'),
                 'missing': (str(folder / (session + '-gone.jsonl')), None)}
        for what, (path, pane) in cases.items():
            with self.subTest(what):
                shutil.rmtree(args.run_dir / 'evidence/transcripts', ignore_errors=True)
                found = [{'hook_event_name': 'Stop', 'session_id': session, 'transcript_path': path}]
                rows, why = trial.transcript_rows('coder', found, path if pane is None else pane)
                self.assertEqual(rows, [])
                self.assertTrue(why, what)
                self.assertFalse((args.run_dir / 'evidence/transcripts/coder.jsonl').exists(), what)

    def test_fingerprints_see_a_change_and_list_memory_for_review(self):
        home, desktop = owner_home(self.root)
        before = sandbox.fingerprint(home, desktop)
        self.assertEqual(sandbox.fingerprint(home, desktop)['items'], before['items'])
        (home / 'ai-memory/new-note.md').write_text('x\n')   # other agents write memory: for review, not compared
        after = sandbox.fingerprint(home, desktop, since=before['taken'] - 1)
        self.assertEqual(after['items'], before['items'])
        self.assertIn(sandbox.name_digest('ai-memory/new-note.md'),
                      after['review']['ai-memory files changed during the run (path digests)'])
        for change in (lambda: (home / '.local/bin/agent-pair').write_text('changed\n'),
                       lambda: (home / '.local/state/agent-pair/pairs/20261213-020202-fedcba').mkdir(),
                       lambda: (home / '.local/share/workbench/lib/current').unlink(),
                       lambda: (desktop / 'default').write_text('')):
            change()
            self.assertNotEqual(sandbox.fingerprint(home, desktop)['items'], before['items'])
            before = sandbox.fingerprint(home, desktop)


class Rehearsal(unittest.TestCase):
    """Both scripts through the harness, stand-in agents behind the trial's launch line, the legacy relay."""

    def rehearse(self, script):
        root = Path(tempfile.mkdtemp(prefix='q'))
        self.addCleanup(shutil.rmtree, root, ignore_errors=True)
        home, desktop = owner_home(root)
        result = subprocess.run([sys.executable, str(RUN), '--script', script, '--runs-root', str(root), '--run', 'r',
                                 '--owner-home', str(home), '--desktop-tmux', str(desktop), '--quiet-minutes', '2',
                                 '--max-minutes', '6'], capture_output=True, text=True, timeout=600)
        run_dir = next(root.glob('v4-*/r'))
        self.addCleanup(sandbox.stop_leftovers, run_dir)
        self.assertEqual(result.returncode, 0, result.stdout[-4000:] + result.stderr[-2000:])
        verdict = json.loads((run_dir / 'evidence/verdict.json').read_text())
        self.assertEqual(verdict['verdict'], 'PASS')
        failed = [f for f in verdict['findings'] if not f['ok']]
        self.assertEqual(failed, [])
        self.assertFalse((run_dir / 'tmux.sock').exists() and subprocess.run(
            ['tmux', '-S', str(run_dir / 'tmux.sock'), 'list-sessions'], capture_output=True).returncode == 0,
            'the run left its tmux server running')
        self.assertEqual(sandbox.leftovers(run_dir), [])
        self.assertEqual((home / '.local/bin/agent-pair').read_text(), '#!/bin/sh\necho owner\n')
        harness_facts = json.loads((run_dir / 'evidence/harness.json').read_text())
        self.assertIn('tmux -S ' + str(run_dir / 'tmux.sock') + ' attach', result.stdout)
        self.assertEqual([p['name'] for p in harness_facts['panes'].values()],
                         [f'Agent {n}' for n in range(1, len(scripts.ROLES[script]) + 1)])
        return run_dir, harness_facts, result.stdout

    def test_the_pair_script_passes_with_stand_ins(self):
        run_dir, facts, _ = self.rehearse('pair')
        self.assertEqual(facts['stop'], {'reason': 'done', 'detail': ''})
        notes = json.loads((run_dir / 'evidence/notes.json').read_text())
        self.assertEqual([n['by'] for n in notes], ['coder'])
        orchestrator = (run_dir / 'evidence/received/orchestrator.jsonl').read_text()
        self.assertIn('17 doubled is 34.', orchestrator)
        self.assertNotIn('QUILLFEATHER', orchestrator)   # the note's code word went to the human only
        self.assertIn('relay off', (run_dir / 'evidence/received/coder.jsonl').read_text())   # the farewell arrived

    def test_the_one_command_rehearsal_runs_the_preflight_then_the_script(self):
        root = Path(tempfile.mkdtemp(prefix='q'))
        self.addCleanup(shutil.rmtree, root, ignore_errors=True)
        home, desktop = owner_home(root)
        result = subprocess.run([sys.executable, str(support.REPO / 'tools/trials/rehearse.py'), '--scripts', 'pair',
                                 '--runs-root', str(root), '--owner-home', str(home), '--desktop-tmux', str(desktop)],
                                capture_output=True, text=True, timeout=900)
        for run_dir in root.glob('v4-*/*'):
            self.addCleanup(sandbox.stop_leftovers, run_dir)
        self.assertEqual(result.returncode, 0, result.stdout[-4000:] + result.stderr[-2000:])
        summary = result.stdout.split('Rehearsal (legacy relay):', 1)[1].split()
        self.assertEqual(summary, ['PASS', 'pre-flight', 'PASS', 'rehearsal', 'pair'])
        self.assertEqual(sorted(p.name.rsplit('-', 1)[0] for p in root.glob('v4-*/*')),
                         ['preflight-pair-legacy', 'rehearsal-pair-legacy'])

    def test_the_four_script_passes_with_stand_ins(self):
        run_dir, facts, _ = self.rehearse('four')
        self.assertEqual([s['role'] for s in facts['scripted']], ['orchestrator', 'orchestrator'])
        self.assertIn(scripts.MARKER, facts['scripted'][0]['text'])
        journal = json.loads((run_dir / 'evidence/journal.json').read_text())
        self.assertEqual((journal['kind'], journal['activations']), ('four-v3', 1))
        for role in ('researcher', 'auditor', 'coder'):
            self.assertNotIn(scripts.MARKER, (run_dir / f'evidence/received/{role}.jsonl').read_text())


if __name__ == '__main__':
    unittest.main()
