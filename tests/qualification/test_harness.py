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
from tools.trials import evidence, run as harness, sandbox, scripts  # noqa: E402

RUN = support.REPO / 'tools/trials/run.py'


def owner_home(root, public=False):
    """A made-up owner: an installed relay, a running pair's folder, a memory folder and Claude settings. public: also a
    public list naming a public project (a git repository) and a public dataset folder (none), as OpenCode binds them."""
    home = root / 'owner'
    for rel, text in (('.local/bin/agent-pair', '#!/bin/sh\necho owner\n'), ('.local/bin/workspace-control', '#!/bin/sh\n'),
                      ('.local/state/agent-pair/shutdown.json', '{"on": false}\n'), ('.claude/settings.json', '{}\n'),
                      ('ai-memory/MEMORY.md', '# Memory\n'), ('.local/state/agent-pair/pairs/20261213-010101-abcdef/status.json',
                                                              '{"mode": "running"}\n')):
        (home / rel).parent.mkdir(parents=True, exist_ok=True)
        (home / rel).write_text(text)
    (home / '.local/share/workbench/lib/gen-1').mkdir(parents=True)
    (home / '.local/share/workbench/lib/current').symlink_to('gen-1')
    if public:
        (home / 'work/public-project').mkdir(parents=True)
        subprocess.run(['git', 'init', '-q', str(home / 'work/public-project')], check=True)
        (home / 'data/sets').mkdir(parents=True)
        (home / 'ai-memory/repo-visibility.md').write_text(
            '# Repo visibility\n\n**Public list:**\n- `~/work/public-project` a public repository\n'
            '- `~/data/sets` data folder\n\n**Private:** everything else\n')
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
                                 '--settings', '/run/trial.json', '--strict-mcp-config', '--no-chrome',
                                 '--permission-mode', 'dontAsk', '--tools', ''])
        self.assertEqual(flags[-2:], ['--tools', ''], '--tools takes a list: nothing may follow its empty value')
        # What a ticket records: the switch that removes the advisor tool, then the options.
        self.assertEqual(harness.launch_options(Path('/run/trial.json')), ['CLAUDE_CODE_DISABLE_ADVISOR_TOOL=1', *flags])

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

    def test_claude_starts_as_claude_not_as_its_versioned_file(self):
        """Claude's installer links `claude` to a file named for its version; the relay knows an agent by the name it
        was started as, so resolving the link left every pane 'not running Claude or Codex'."""
        versions = self.root / 'versions'
        versions.mkdir()
        (versions / '2.1.0').write_text('#!/bin/sh\n')
        (self.root / 'bin').mkdir()
        (self.root / 'bin/claude').symlink_to(versions / '2.1.0')
        args = harness.parse(['--script', 'pair', '--agent', 'claude', '--paid', '--claude', str(self.root / 'bin/claude'),
                              '--ticket', str(self.root / 'ticket.json'), '--runs-root', str(self.root), '--owner-home',
                              str(self.root / 'owner'), '--run', 'y'])
        self.assertEqual(Path(args.claude).name, 'claude')
        self.assertIn(' ' + str(self.root / 'bin/claude') + ' --model', harness.Trial(args).launch_line('coder'))

    def test_the_claude_launch_line_lends_only_the_owners_home(self):
        """Of the owner's, only HOME; of its own, the switch that removes Claude's advisor tool, and no Chrome: a trial
        agent is given no tool."""
        args = harness.parse(['--script', 'pair', '--agent', 'claude', '--paid', '--claude', '/bin/true', '--ticket',
                              str(self.root / 'ticket.json'), '--runs-root', str(self.root), '--owner-home',
                              str(self.root / 'owner'), '--run', 'x'])
        line = harness.Trial(args).launch_line('coder')
        self.assertEqual(line, 'exec env HOME=' + str(self.root / 'owner') + ' CLAUDE_CODE_DISABLE_ADVISOR_TOOL=1'
                         ' /bin/true --model claude-haiku-5-5 '
                         '--effort low --setting-sources project --settings ' + str(args.run_dir / 'trial.json')
                         + " --strict-mcp-config --no-chrome --permission-mode dontAsk --tools ''")

    def test_the_tools_a_transcript_names_are_read(self):
        """What the checker judges a real Claude's tools by: the tools its requests name and each call it made, a
        helper's included; a transcript with no request record says nothing, which the checker fails."""
        path = self.root / 'transcript.jsonl'
        rows = [{'type': 'api-request-shape', 'shape': {'system': [], 'tools': [
                    {'name': 'mcp__browser__run_script'}, {'type': 'advisor_20260301', 'name': 'advisor'},
                    {'name': 'DeferredToolPlaceholder'}]}},
                {'type': 'api-request-shape', 'shape': {'system': []}},   # a request with no tools at all
                {'type': 'user', 'message': {'role': 'user', 'content': 'Triple 8.'}},
                {'type': 'assistant', 'message': {'content': [{'type': 'text', 'text': 'One moment.'},
                                                              {'type': 'tool_use', 'name': 'mcp__browser__run_script'}]}},
                {'type': 'assistant', 'isSidechain': True, 'message': {'content': [{'type': 'server_tool_use',
                                                                                   'name': 'advisor'}]}},
                {'type': 'assistant', 'message': {'content': [{'type': 'text', 'text': '24'}]}}]
        path.write_text(''.join(json.dumps(row) + '\n' for row in rows))
        self.assertEqual(evidence.tools_from_transcript(path),
                         {'requests': 2, 'offered': ['DeferredToolPlaceholder', 'advisor', 'mcp__browser__run_script'],
                          'called': ['mcp__browser__run_script', 'advisor']})
        path.write_text(json.dumps(rows[2]) + '\n' + json.dumps(rows[-1]) + '\n')
        self.assertEqual(evidence.tools_from_transcript(path), {'requests': 0, 'offered': [], 'called': []})

    def test_a_compaction_and_the_compact_command_are_no_prompts(self):
        """A /compact typed to Claude leaves its summary, its command and its output as user lines of the transcript;
        no hook reports them and the agent was given nothing, so they are not what it received (made-up text, in the
        shape a real transcript has)."""
        path = self.root / 'compacted.jsonl'
        user = lambda text, **flags: {'type': 'user', 'message': {'role': 'user', 'content': text}, **flags}
        reply = lambda text: {'type': 'assistant', 'message': {'content': [{'type': 'text', 'text': text}]}}
        rows = [user('[relay → coder · setup]\n\nReply READY.'), reply('READY'),
                {'type': 'system', 'subtype': 'compact_boundary'},
                user('This session is being continued from a previous conversation.', isCompactSummary=True,
                     isVisibleInTranscriptOnly=True),
                user('<local-command-caveat>Not sent to you.</local-command-caveat>', isMeta=True),
                user('<command-name>/compact</command-name>\n<command-message>compact</command-message>'),
                user('<local-command-stdout>Compacted</local-command-stdout>'),
                user('[relay → coder · setup]\n\nYour conversation was compacted. Reply READY.'), reply('READY')]
        path.write_text(''.join(json.dumps(row) + '\n' for row in rows))
        self.assertEqual([(row['kind'], row['text'][:16]) for row in evidence.received_from_transcript(path)],
                         [('prompt', '[relay → coder ·'), ('reply', 'READY'), ('prompt', '[relay → coder ·'),
                          ('reply', 'READY')])

    def test_the_environment_drops_the_desktop_tmux_and_agent_pointers(self):
        live = {'DISPLAY': ':0', 'TMUX': '/tmp/tmux-1/workspace,1,0', 'TMUX_PANE': '%3', 'CLAUDECODE': '1',
                'CLAUDE_CODE_ENTRYPOINT': 'cli', 'AGENT_PAIR_DIR': '/x', 'WORKSPACE_STATE_DIR': '/x', 'SSH_AUTH_SOCK': '/x',
                'XAUTHORITY': '/x', 'DBUS_SESSION_BUS_ADDRESS': 'unix:path=/run/user/1/bus', 'AGENT_PAIR_QUESTION': 'box'}
        with mock.patch.dict(os.environ, live):
            env = sandbox.clean_env(self.layout)
        # No relay of a trial opens a box or a banner: the mode the environment asks for is none.
        self.assertEqual((env['AGENT_PAIR_BANNER'], env.get('AGENT_PAIR_QUESTION')), ('none', None))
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

    def project(self):
        project = self.root / 'project'
        project.mkdir(exist_ok=True)
        subprocess.run(['git', 'init', '-q', str(project)], check=True)
        return project

    def test_the_trial_root_is_private_and_outside_every_bind_by_default(self):
        """R100: stage, logs, raw evidence and tickets go to ~/.local/state/workbench/trials."""
        self.assertEqual(sandbox.default_runs_root(), sandbox.REAL_HOME / '.local/state/workbench/trials')
        home, _ = owner_home(self.root)
        self.assertEqual(sandbox.destination_problem(home / '.local/state/workbench/trials/v4-x/r', home), '')

    def test_destinations_that_resolve_into_a_provider_bind_are_refused(self):
        """R100: a public folder, a public dataset folder that is no git repository, the sandbox's own home binds, and
        a trial root reached through a link nested in it: every destination that resolves into a bind is refused, and
        the refused run makes nothing."""
        home, _ = owner_home(self.root, public=True)
        public, data = home / 'work/public-project', home / 'data/sets'
        trials = home / '.local/state/workbench/trials'
        trials.mkdir(parents=True)
        (trials / 'v4-linked').symlink_to(public)   # a nested link inside the trial root, into a public folder
        cases = {'a public folder': public / '.scratch/trials/v4-x/r',
                 'a public dataset folder, no git repository': data / 'trials/v4-x/r',
                 'through a nested link': trials / 'v4-linked/r',
                 "a relay folder of the owner's": home / '.local/state/agent-pair/pairs/x/r',
                 "OpenCode's own state": home / '.local/share/opencode/x/r'}
        for what, run_dir in cases.items():
            with self.subTest(what):
                self.assertIn('resolves to', sandbox.destination_problem(run_dir, home), what)
        args = harness.parse(['--script', 'pair', '--runs-root', str(trials / 'v4-linked'), '--run', 'r',
                              '--owner-home', str(home)])
        with self.assertRaises(sandbox.Refused):
            harness.Trial(args)
        self.assertEqual(sorted(p.name for p in public.iterdir()), ['.git'], 'the refused run wrote into the public folder')

    def test_linked_project_settings_are_refused_without_reading_their_targets(self):
        """R101: a link is refused on what lstat says; its target, here a FIFO that would block any reader, is never
        opened, and any edit of a regular settings file changes the identity, hooks or not."""
        project = self.project()
        owner = self.root / 'owner'
        (project / '.claude').mkdir()
        settings = project / '.claude/settings.json'
        settings.write_text('{"model": "a"}')
        before = sandbox.project_identity(project, owner)
        settings.write_text('{"model": "b"}')   # no hooks added: still another set of settings
        self.assertNotEqual(sandbox.project_identity(project, owner), before)
        fifo = self.root / 'settings.fifo'
        os.mkfifo(fifo)
        settings.unlink()
        settings.symlink_to(fifo)
        (project / '.claude/settings.local.json').symlink_to(fifo)
        code = ('import json, sys; sys.path.insert(0, sys.argv[1]); from tools.trials import sandbox; '
                'print(json.dumps([sandbox.project_settings(sys.argv[2], sys.argv[3])[0], '
                'sandbox.project_identity(sys.argv[2], sys.argv[3])]))')
        try:
            result = subprocess.run([sys.executable, '-c', code, str(support.REPO), str(project), str(owner)],
                                    capture_output=True, text=True, timeout=20)
        except subprocess.TimeoutExpired:
            self.fail("a linked setting's target was read")
        problems, identity = json.loads(result.stdout)
        self.assertTrue(any('settings.json is a symbolic link' in p for p in problems), problems)
        self.assertTrue(any('settings.local.json is a symbolic link' in p for p in problems), problems)
        self.assertEqual(identity['settings']['agents folder settings.json'], 'symbolic link')

    def test_the_private_project_is_validated_against_its_fixed_settings(self):
        """R101: the agents' folder holds exactly the fixed project settings, no local settings, no link, no repository
        around it; the snapshot is what a ticket names."""
        owner = self.root / 'owner'
        private = self.root / 'trials/v4-x/r/project'
        sandbox.write_private_project(private)
        snapshot, problems = sandbox.validate_project(private, owner)
        self.assertEqual(problems, [])
        self.assertEqual(snapshot, sandbox.project_identity(private, owner))
        self.assertIsNone(snapshot['repository'])
        settings = private / '.claude/settings.json'
        cases = {'other settings, no hooks': lambda: settings.write_text('{"model": "b"}'),
                 'hooks': lambda: settings.write_text('{"hooks": {"Stop": []}, "x": 1}'),
                 'a link': lambda: (settings.unlink(), settings.symlink_to(self.root / 'anything.json')),
                 'local settings': lambda: (private / '.claude/settings.local.json').write_text('{}'),
                 'missing': lambda: settings.unlink()}
        for what, change in cases.items():
            with self.subTest(what):
                change()
                found, problems = sandbox.validate_project(private, owner)
                self.assertTrue(problems, what)
                self.assertNotEqual(found, snapshot, what)
                for path in (private / '.claude/settings.local.json', settings):
                    if path.is_symlink() or path.exists():
                        path.unlink()
                sandbox.write_private_project(private)
        repository = self.project()
        sandbox.write_private_project(repository / 'trials/r/project')
        self.assertTrue(any('git repository' in p for p in
                            sandbox.validate_project(repository / 'trials/r/project', owner)[1]))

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
        # With the copy goes what it says about tools; this transcript holds no request record, which the checker fails.
        self.assertEqual(json.loads((args.run_dir / 'evidence/tools/coder.json').read_text()),
                         {'requests': 0, 'offered': [], 'called': []})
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


def bwrap_problem():
    """Why no bubblewrap sandbox can run here, or None (as tests/agents/test_opencode.py asks it)."""
    program = shutil.which('bwrap')
    if not program:
        return 'bubblewrap is not installed'
    try:
        done = subprocess.run([program, '--ro-bind', '/', '/', 'true'], capture_output=True, text=True, timeout=30)
    except (OSError, subprocess.TimeoutExpired) as error:
        return f'bubblewrap did not run ({error})'
    return 'bubblewrap cannot make a sandbox here (user namespaces refused)' if done.returncode else None


BWRAP_PROBLEM = bwrap_problem()


class Rehearsal(unittest.TestCase):
    """Both scripts through the harness, stand-in agents behind the trial's launch line, the legacy relay and
    version 4 (the real trials run with --relay v4)."""

    def rehearse(self, script, relay='legacy', public=False, isolation='strict', beside=None):
        """beside(home): started before the run, a stand-in for the owner's working relay (sealed runs)."""
        root = Path(tempfile.mkdtemp(prefix='q'))
        self.addCleanup(shutil.rmtree, root, ignore_errors=True)
        home, desktop = owner_home(root, public=public)
        if beside:
            beside(home)
        runs = home / '.local/state/workbench/trials'   # the private trial root, in the made-up owner's home
        result = subprocess.run([sys.executable, str(RUN), '--script', script, '--relay', relay, '--runs-root', str(runs),
                                 '--run', 'r', '--owner-home', str(home), '--desktop-tmux', str(desktop),
                                 '--quiet-minutes', '2', '--max-minutes', '6', '--isolation', isolation],
                                capture_output=True, text=True, timeout=600)
        self.root, self.home = root, home
        run_dir = next(runs.glob('v4-*/r'))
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

    def test_the_open_end_script_runs_with_the_shutdown_stand_in_and_passes(self):
        """pair-open-end on version 4 (decision: relay-finish-v4-0-6): a blank start, the run's own shutdown on and off
        again, the hint under the coder's reply, PAIR-DONE after it; the run's power-off trap is never reached."""
        run_dir, facts, printed = self.rehearse('pair-open-end', 'v4')
        self.assertEqual(facts['stop'], {'reason': 'done', 'detail': ''})
        self.assertIn('agent-pair shutdown on: exit 0', printed)
        self.assertIn('agent-pair shutdown off: exit 0', printed)
        orchestrator = (run_dir / 'evidence/received/orchestrator.jsonl').read_text()
        self.assertIn(scripts.V4_HINT, orchestrator)
        self.assertNotIn('poweroff', (run_dir / 'evidence/traps.log').read_text())

    def test_claudes_imports_dialog_is_declined_and_the_agents_come_up(self):
        """Each run's private project is new to Claude, which first asks whether the owner's CLAUDE.md may import files
        from outside it. The harness keeps the dialog's own default, No, once per pane, and the run goes on."""
        with mock.patch.dict(os.environ, {'FAKE_IMPORTS_DIALOG': '1'}):
            run_dir, facts, printed = self.rehearse('pair')
        self.assertEqual(facts['stop'], {'reason': 'done', 'detail': ''})
        self.assertEqual(printed.count('external CLAUDE.md imports declined'), 2)

    def test_an_enter_the_imports_dialog_lost_is_typed_again(self):
        """A real probe: the one Enter came while Claude was still drawing the dialog, so it stayed and no
        SessionStart came. The harness types Enter again while the dialog stays on screen."""
        with mock.patch.dict(os.environ, {'FAKE_IMPORTS_DIALOG': 'late'}):
            run_dir, facts, printed = self.rehearse('pair')
        self.assertEqual(facts['stop'], {'reason': 'done', 'detail': ''})
        self.assertEqual(printed.count('external CLAUDE.md imports declined'), 2)   # said once per pane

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

    def test_the_pair_script_passes_on_version_4(self):
        """The real trials run with --relay v4: the same script end to end, judged with version 4's journal."""
        run_dir, facts, _ = self.rehearse('pair', relay='v4')
        self.assertEqual(facts['relay'], 'v4')
        self.assertEqual(json.loads((run_dir / 'evidence/relay/config.json').read_text()).get('protocol'), 4)
        journal = json.loads((run_dir / 'evidence/journal.json').read_text())
        self.assertEqual((journal['kind'], journal.get('limits')), ('v4', []))
        self.assertNotIn('QUILLFEATHER', (run_dir / 'evidence/received/orchestrator.jsonl').read_text())

    def test_the_four_script_passes_on_version_4(self):
        run_dir, facts, _ = self.rehearse('four', relay='v4')
        self.assertEqual(json.loads((run_dir / 'evidence/relay/config.json').read_text()).get('protocol'), 4)
        journal = json.loads((run_dir / 'evidence/journal.json').read_text())
        self.assertEqual((journal['kind'], journal['activations']), ('v4', 1))
        for role in ('researcher', 'auditor', 'coder'):
            self.assertNotIn(scripts.MARKER, (run_dir / f'evidence/received/{role}.jsonl').read_text())

    def test_the_three_script_passes_on_version_4(self):
        """decision: relay-of-three: the private question stays with the orchestrator, the researcher's number comes
        back as a numbered reply, the coder's plan result carries the product, and PAIR-DONE names 42."""
        run_dir, facts, _ = self.rehearse('three', relay='v4')
        self.assertEqual(facts['stop'], {'reason': 'done', 'detail': ''})
        config = json.loads((run_dir / 'evidence/relay/config.json').read_text())
        self.assertEqual((config.get('protocol'), config.get('shape'), config.get('v4_rules')), (4, 'three', 7))
        for role in ('researcher', 'coder'):
            self.assertNotIn(scripts.MARKER, (run_dir / f'evidence/received/{role}.jsonl').read_text())

    def working_relay(self, home):
        """The owner's working relay, a stand-in that keeps changing its folder all through the run."""
        folder = home / '.local/state/agent-pair/pairs/20261219-090909-feed00'
        (folder / 'events').mkdir(parents=True)
        script = ('import json, sys, time\nfrom pathlib import Path\nfolder = Path(sys.argv[1])\nn = 0\n'
                  'while True:\n    n += 1\n    (folder / "status.json").write_text(json.dumps({"mode": "running", "n": n}))\n'
                  '    time.sleep(0.3)\n')
        process = subprocess.Popen([sys.executable, '-c', script, str(folder)])
        self.addCleanup(process.wait)
        self.addCleanup(process.kill)
        self.working = folder
        return folder

    @unittest.skipIf(BWRAP_PROBLEM, BWRAP_PROBLEM)
    def test_a_sealed_run_passes_beside_a_working_relay_that_keeps_changing(self):
        """decision: trial-isolation: the sealed mode's second stage with stand-ins: the run passes, the working relay's
        changes are counted apart (unattributed), and nothing of the trial reaches its folder."""
        run_dir, facts, _ = self.rehearse('pair', relay='v4', isolation='sealed', beside=self.working_relay)
        self.assertEqual(facts['isolation'], 'sealed')
        verdict = json.loads((run_dir / 'evidence/verdict.json').read_text())
        noted = next(f for f in verdict['findings'] if f['check'] == 'isolation')
        self.assertTrue(noted['ok'], noted)
        self.assertRegex(noted['detail'], r'sealed: [1-9][0-9]* file\(s\) changed')
        self.assertEqual(sorted(p.name for p in self.working.iterdir()), ['events', 'status.json'])
        self.assertEqual(list((self.working / 'events').iterdir()), [])

    @unittest.skipIf(BWRAP_PROBLEM, BWRAP_PROBLEM)
    def test_the_boundary_holds_and_fails_when_it_is_taken_away(self):
        from tools.trials import sealed
        root = Path(tempfile.mkdtemp(prefix='q'))
        self.addCleanup(shutil.rmtree, root, ignore_errors=True)
        home, _ = owner_home(root)
        relay = home / '.local/state/agent-pair/pairs/20261213-010101-abcdef'
        (relay / 'events').mkdir()
        run = home / '.local/state/workbench/trials/v4-x/r'
        run.mkdir(parents=True)
        found = sealed.boundary(run, home, relay)
        self.assertEqual([what for what, held in found if not held], [])
        self.assertEqual(len(found), len(sealed.ATTEMPTS))
        writes = tuple(attempt for attempt in sealed.ATTEMPTS if attempt[2])   # never a real socket without the walls
        with mock.patch.object(sealed, 'profile', lambda *args, **kwargs: []), \
                mock.patch.object(sealed, 'ATTEMPTS', writes):                 # no namespace at all
            broken = sealed.boundary(run, home, relay)
        self.assertTrue([what for what, held in broken if not held])

    @unittest.skipIf(BWRAP_PROBLEM, BWRAP_PROBLEM)
    def test_the_sealed_server_puts_claudes_state_where_the_agent_looks(self):
        """decision: trial-isolation: the run's tmux server has the run's home, but an agent runs with the owner's
        home spelling; Claude's fresh state must be at the owner's spelling inside, or real Claude starts its first-run
        screen and never sends its SessionStart (found by the sealed mode's second stage)."""
        from tools.trials import sealed
        root = Path(tempfile.mkdtemp(prefix='q'))
        self.addCleanup(shutil.rmtree, root, ignore_errors=True)
        home, _ = owner_home(root)
        layout = sandbox.Layout(home / '.local/state/workbench/trials/v4-x/r').make()
        layout.project.mkdir(parents=True, exist_ok=True)
        env = sandbox.clean_env(layout)
        conf = layout.run / 'tmux.conf'
        conf.write_text('')
        shown = sealed.program_folders(env.get('PATH', ''), layout.run, home)
        server = sealed.Server(layout, home, None, env, shown=shown).start(conf)
        self.addCleanup(server.stop)
        seen = layout.run / 'seen'
        subprocess.run(['tmux', '-S', str(layout.socket), 'new-session', '-d',
                        f'test -s "{home}/.claude.json" && touch "{seen}"; sleep 5'], env=env, check=True, timeout=30)
        for _ in range(100):
            if seen.exists():
                break
            time.sleep(0.1)
        self.assertTrue(seen.exists(), 'no ~/.claude.json at the owner home spelling inside the namespace')
        self.assertFalse((home / '.claude.json').exists())   # written inside only; the owner's own home is untouched

    def test_a_strict_run_beside_a_working_relay_fails_its_fingerprints(self):
        root = Path(tempfile.mkdtemp(prefix='q'))
        self.addCleanup(shutil.rmtree, root, ignore_errors=True)
        home, desktop = owner_home(root)
        self.working_relay(home)
        runs = home / '.local/state/workbench/trials'
        result = subprocess.run([sys.executable, str(RUN), '--script', 'pair', '--relay', 'v4', '--runs-root', str(runs),
                                 '--run', 'r', '--owner-home', str(home), '--desktop-tmux', str(desktop),
                                 '--quiet-minutes', '2', '--max-minutes', '6'], capture_output=True, text=True, timeout=600)
        run_dir = next(runs.glob('v4-*/r'))
        self.addCleanup(sandbox.stop_leftovers, run_dir)
        verdict = json.loads((run_dir / 'evidence/verdict.json').read_text())
        self.assertNotEqual(result.returncode, 0)
        self.assertFalse(next(f for f in verdict['findings'] if f['check'] == 'fingerprints')['ok'])

    @unittest.skipIf(BWRAP_PROBLEM, BWRAP_PROBLEM)
    def test_retained_evidence_is_unreadable_to_a_previous_release_sandbox_started_after_the_trial(self):
        """R100: the previous release's sandbox masks no .scratch at all. Started after the trial ended, on the owner's
        public project and dataset folder, it finds neither the evidence file nor the marker anywhere it can read."""
        from tools.trials import restore_drill
        run_dir, _, _ = self.rehearse('pair', public=True)
        evidence = run_dir / 'evidence/notes.json'
        self.assertIn('QUILLFEATHER', evidence.read_text())   # the marker, retained
        old = self.root / 'previous-release-opencode-sandbox'
        commit = restore_drill.release_commit(support.REPO, 'v3.0.5')
        old.write_bytes(subprocess.run(['git', '-C', str(support.REPO), 'show', f'{commit}:payload/opencode/bin/opencode-sandbox'],
                                       capture_output=True, check=True).stdout)
        old.chmod(0o755)
        project, data = self.home / 'work/public-project', self.home / 'data/sets'
        script = (f'test -e {evidence} && echo VISIBLE; grep -rl QUILLFEATHER "$HOME" {project} {data} /tmp 2>/dev/null; '
                  'echo checked')
        result = subprocess.run([sys.executable, str(old), '--roots', str(project), '--ro-roots', str(data), '--cwd',
                                 str(project), '--', '/bin/sh', '-c', script], env=dict(os.environ, HOME=str(self.home)),
                                capture_output=True, text=True, timeout=120)
        self.assertEqual(result.stdout.split(), ['checked'], result.stdout + result.stderr)


if __name__ == '__main__':
    unittest.main()
