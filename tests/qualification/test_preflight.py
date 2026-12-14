#!/usr/bin/env python3
"""The pre-flight (tools/trials/preflight.py): what it reads from inside a pane must fail a launch line, socket or hook
that leads anywhere but the candidate in the run's home; and both shapes pass it end to end on the legacy relay (a
pair, four agents on version 3), with a made-up owner home whose fingerprints must not move.

Run: tests/run.py qualification (or this file directly). The end-to-end part takes about half a minute.
"""
import argparse
import json
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest
from unittest import mock

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))
import support  # noqa: E402

support.home()   # a direct run stages a home and runs again inside it
sys.path.insert(0, str(HERE))
sys.path.insert(0, str(support.REPO))
from test_harness import owner_home  # noqa: E402
from tools.trials import preflight, run as harness, sandbox  # noqa: E402
from tools.trials.evidence import write_json, write_jsonl  # noqa: E402

TOOL = support.REPO / 'tools/trials/preflight.py'



class SetupLine(unittest.TestCase):
    """R104: the pre-flight finds a brief by its setup line, which version 4 writes with the pane's name."""

    def test_both_relays_setup_lines_are_found_and_nothing_else(self):
        for text in ('[relay → coder · setup · T:coder]\n\nA relay connects you',
                     '  [relay → coder · Agent 2 · setup]\n\nA relay connects two agents',
                     '[relay → coder · Agent 12 · setup]'):
            self.assertTrue(preflight.is_setup_brief('coder', text), text)
        for text in ('[relay → orchestrator · Agent 1 · setup]', '[relay → coder · Agent 2 · reply to your request #2]',
                     'A relay connects [relay → coder · setup]', '[orchestrator → coder · setup]', ''):
            self.assertFalse(preflight.is_setup_brief('coder', text), text)

class Inside(unittest.TestCase):
    """Preflight.inside and Preflight.joined on recorded panes, no tmux."""

    def setUp(self):
        self.root = Path(tempfile.mkdtemp(prefix='q'))
        self.addCleanup(shutil.rmtree, self.root, ignore_errors=True)
        self.owner, _ = owner_home(self.root)
        args = argparse.Namespace(agent='fake', relay='legacy', claude=None, run_dir=self.root / 'run',
                                  owner_home=self.owner, desktop_tmux=self.root / 'desktop-tmux', candidate=support.REPO,
                                  up_seconds=5)
        self.check = preflight.Preflight(args, 'pair')
        self.layout = self.check.layout
        sandbox.stage(support.REPO, self.layout, sandbox.clean_env(self.layout), lambda _: None)
        sandbox.trial_settings(support.REPO, self.layout)
        sandbox.write_private_project(self.layout.project)
        self.check.panes = {'orchestrator': '%1', 'coder': '%2'}

    def launch(self, **change):
        """What fake_claude.py records in a pane that is set up right, with changes."""
        home, socket = self.layout.home, self.layout.socket
        hook = {'event': 'Stop', 'env': {'HOME': str(home), 'WORKSPACE_TMUX_SOCKET': str(socket)},
                'program': str(home / '.local/bin/workspace-control'),
                'resolved': str((home / '.local/bin/workspace-control').resolve()),
                'workspace_py': str((home / '.local/share/workspace/workspace.py').resolve()),
                'library': str((home / '.local/share/workbench/lib/current').resolve())}
        record = {'argv': harness.claude_flags(self.layout.settings), 'cwd': str(self.layout.project),
                  'env': {'HOME': str(self.owner), 'TMUX': f'{socket},123,0', 'TMUX_PANE': '%2',
                          'WAYLAND_DISPLAY': 'no-screen', 'XDG_RUNTIME_DIR': str(self.layout.runtime),
                          'DBUS_SESSION_BUS_ADDRESS': f'unix:path={self.layout.runtime}/no-session-bus'},
                  'claude_code': ['CLAUDE_CODE_DISABLE_ADVISOR_TOOL'], 'hooks': [hook]}
        for key, value in change.items():
            if key == 'hook':
                hook.update(value)
            elif key == 'env':
                record['env'].update(value)
            else:
                record[key] = value
        write_json(self.layout.agents / 'coder' / 'launch.json', record)

    def test_a_pane_set_up_right_passes(self):
        self.launch()
        self.assertEqual(self.check.inside('coder'), [])

    def test_what_leads_elsewhere_fails(self):
        owner_hook = str(self.owner / '.local/bin/workspace-control')
        cases = {'a hook with the owner\'s HOME': {'hook': {'env': {'HOME': str(self.owner),
                                                                   'WORKSPACE_TMUX_SOCKET': str(self.layout.socket)}}},
                 'a hook program in the owner\'s home': {'hook': {'resolved': owner_hook}},
                 'a hook naming another socket': {'hook': {'env': {'HOME': str(self.layout.home),
                                                                   'WORKSPACE_TMUX_SOCKET': 'workspace'}}},
                 'the Workspace socket in the pane': {'env': {'TMUX': '/tmp/tmux-1/workspace,1,0'}},
                 'a screen': {'env': {'DISPLAY': ':0'}},
                 'an outer agent\'s session': {'env': {'CLAUDECODE': '1'}},
                 'an outer agent\'s switch': {'claude_code': ['CLAUDE_CODE_DISABLE_ADVISOR_TOOL', 'CLAUDE_CODE_ENTRYPOINT']},
                 'without the trial\'s own switch': {'claude_code': []},
                 'another launch line': {'argv': ['--model', 'claude-opus-5-5']},
                 'the agent with the run\'s HOME': {'env': {'HOME': str(self.layout.home)}},
                 'no hooks': {'hooks': []}}
        for what, change in cases.items():
            with self.subTest(what):
                self.launch(**change)
                self.assertTrue(self.check.inside('coder'), what)

    def test_project_settings_with_hooks_in_the_repository_above_the_agents_folder_fail(self):
        self.assertEqual(self.check.project_settings(), ([], []))
        subprocess.run(['git', 'init', '-q', str(self.layout.run)], check=True)   # the run folder holds the project
        settings = self.layout.run / '.claude' / 'settings.json'
        settings.parent.mkdir()
        settings.write_text('{"hooks": {"Stop": [{"hooks": [{"type": "command", "command": "true"}]}]}}')
        (self.layout.run / 'CLAUDE.md').write_text('# Rules\n')
        refused, instructions = self.check.project_settings()
        self.assertIn(f'{settings} holds hooks', refused)
        self.assertTrue(any('lies in the git repository' in p for p in refused), refused)
        self.assertEqual(instructions, [str(self.layout.run / 'CLAUDE.md')])

    def test_a_brief_reported_under_another_role_fails(self):
        relay = self.layout.home / '.local/state/agent-pair/pairs/20261213-010101-abcdef'
        brief = '[relay → coder · setup · x:coder]\n\nReply READY.'
        write_jsonl(self.layout.agents / 'coder' / 'fake-coder.jsonl', [{'kind': 'prompt', 'text': brief}])
        write_jsonl(self.layout.agents / 'orchestrator' / 'fake-orchestrator.jsonl',
                    [{'kind': 'prompt', 'text': '[relay → orchestrator · setup · x:orchestrator]\n\nReply READY.'}])
        (relay / 'events/done').mkdir(parents=True)
        (relay / 'events/done/1-orchestrator.json').write_text(json.dumps(
            {'hook_event_name': 'UserPromptSubmit', 'role': 'orchestrator', 'prompt': brief, 'session_id': 's'}))
        self.check.relay = relay
        problems = self.check.joined()
        self.assertIn("the coder's brief came back as 0 events of the coder", problems)
        self.assertIn("the coder's brief came back as an event of the orchestrator", problems)


class ProbeChecks(unittest.TestCase):
    """The SessionStart probe's judgement: missing or unreadable evidence never passes."""

    def setUp(self):
        self.root = Path(tempfile.mkdtemp(prefix='q'))
        self.addCleanup(shutil.rmtree, self.root, ignore_errors=True)
        self.trial_hook, self.owner_hook = '/stage/trial/.local/bin/workspace-control', '/owner/.local/bin/workspace-control'

    def judge(self, log, up=True, changed=()):
        before = {'items': {'a': 1}}
        after = {'items': {'a': 2 if changed else 1}}
        checks = preflight.probe_checks(up, None, before, after, log, self.trial_hook, self.owner_hook)
        return {c['check']: c for c in checks}

    MCP_NONE = '[DEBUG] [STARTUP] Loading MCP configs...\n[DEBUG] [STARTUP] MCP configs resolved in 0ms\n'

    def test_a_debug_log_showing_only_the_trial_hook_passes(self):
        log = self.root / 'claude-debug.log'
        log.write_text(self.MCP_NONE + f'[DEBUG] Hook SessionStart: running env HOME=/run/home {self.trial_hook} hook\n')
        self.assertTrue(all(c['ok'] for c in self.judge(log).values()), self.judge(log))
        self.assertEqual(set(self.judge(log)), harness.PROBE_CHECKS - {'project-settings'})   # the gate asks for each

    def test_an_mcp_server_claude_started_by_itself_fails(self):
        """Claude Code adds its browser server by itself where the owner has it on by default: --strict-mcp-config and
        --tools "" do not stop it, and its tools reached the agents of a paid trial."""
        log = self.root / 'claude-debug.log'
        hook = f'[DEBUG] Hook SessionStart: running env HOME=/run/home {self.trial_hook} hook\n'
        log.write_text(self.MCP_NONE + hook + '[DEBUG] MCP server "browser-one": In-process MCP server started\n'
                       '[DEBUG] MCP server "browser-one": Successfully connected (transport: stdio) in 4ms\n')
        found = self.judge(log)
        self.assertFalse(found['mcp-servers']['ok'])
        self.assertIn('names the MCP server(s) browser-one', found['mcp-servers']['detail'])
        self.assertTrue(found['user-hooks']['ok'])
        log.write_text(hook)   # a log that never speaks of MCP servers shows nothing about them
        self.assertFalse(self.judge(log)['mcp-servers']['ok'])

    def test_missing_unreadable_empty_or_silent_debug_logs_fail(self):
        empty, silent, unreadable = self.root / 'empty.log', self.root / 'silent.log', self.root / 'a-folder.log'
        empty.write_text('')
        silent.write_text('[DEBUG] Starting.\n')
        unreadable.mkdir()
        for what, log in (('missing', self.root / 'none.log'), ('unreadable', unreadable), ('empty', empty),
                          ('silent about hooks', silent)):
            with self.subTest(what):
                self.assertFalse(self.judge(log)['user-hooks']['ok'], what)
                self.assertFalse(self.judge(log)['mcp-servers']['ok'], what)

    def test_the_owners_hook_in_the_debug_log_fails(self):
        log = self.root / 'claude-debug.log'
        log.write_text(f'running {self.trial_hook} hook\nrunning {self.owner_hook} hook\n')
        self.assertFalse(self.judge(log)['user-hooks']['ok'])

    def test_no_sessionstart_or_a_changed_fingerprint_fails(self):
        log = self.root / 'claude-debug.log'
        log.write_text(f'running {self.trial_hook} hook\n')
        self.assertFalse(self.judge(log, up=False)['sessionstart']['ok'])
        self.assertFalse(self.judge(log, changed=True)['fingerprints']['ok'])


# A stand-in for claude in the SessionStart probe: it writes the debug log Claude's --debug-file would, naming the
# hooks it was given, then becomes the stand-in agent behind the trial's launch line.
PROBE_STANDIN = '''#!/usr/bin/env python3
import json, os, sys
args = sys.argv[1:]
at = args.index('--debug-file')
log = args[at + 1]
del args[at:at + 2]
settings = json.load(open(args[args.index('--settings') + 1]))
with open(log, 'w') as file:
    file.write('[DEBUG] [STARTUP] Loading MCP configs...\\n')
    for event, groups in settings['hooks'].items():
        for group in groups:
            for hook in group['hooks']:
                file.write('[DEBUG] Hook ' + event + ': running ' + hook['command'] + '\\n')
os.execv(sys.executable, [sys.executable, {fake!r}, *args])
'''


class PaidGate(unittest.TestCase):
    """A paid run starts only with a ticket from both pre-flights (the stand-ins and the SessionStart probe) passed on
    the same candidate, claude program, launch options and stage. Real Claude is never started: the probe's claude is a
    stand-in here, and every paid run stops at the gate."""

    @classmethod
    def setUpClass(cls):
        cls.root = Path(tempfile.mkdtemp(prefix='q'))
        cls.addClassCleanup(shutil.rmtree, cls.root, ignore_errors=True)
        cls.owner, cls.desktop = owner_home(cls.root)
        cls.claude = cls.root / 'claude'
        cls.claude.write_text(PROBE_STANDIN.format(fake=str(support.REPO / 'tools/trials/fake_claude.py')))
        cls.claude.chmod(0o755)
        result = subprocess.run([sys.executable, str(TOOL), '--shape', 'pair', '--claude-sessionstart', '--claude',
                                 str(cls.claude), '--runs-root', str(cls.root), '--owner-home', str(cls.owner),
                                 '--desktop-tmux', str(cls.desktop)], capture_output=True, text=True, timeout=600)
        for run_dir in cls.root.glob('v4-*/*'):
            cls.addClassCleanup(sandbox.stop_leftovers, run_dir)
        cls.output = result
        tickets = list(cls.root.glob('v4-*/probe-*/evidence/ticket.json'))
        cls.ticket = tickets[0] if len(tickets) == 1 else None
        if cls.ticket:
            cls.trial = harness.Trial(harness.parse(
                ['--script', 'pair', '--agent', 'claude', '--paid', '--claude', str(cls.claude), '--ticket', str(cls.ticket),
                 '--runs-root', str(cls.root), '--owner-home', str(cls.owner), '--desktop-tmux', str(cls.desktop),
                 '--run', 'paid']))
            cls.trial.prepare()

    def setUp(self):
        self.assertIsNotNone(self.ticket, self.output.stdout[-3000:] + self.output.stderr[-2000:])
        self.trial.args.ticket = self.ticket

    def changed_ticket(self, change):
        data = json.loads(self.ticket.read_text())
        change(data)
        path = self.root / f'ticket-{self.id().rsplit(".", 1)[-1]}.json'
        path.write_text(json.dumps(data))
        self.trial.args.ticket = path

    def assertRefused(self, words):
        with self.assertRaises(sandbox.Refused) as caught:
            self.trial.gate()
        self.assertIn(words, str(caught.exception))

    def test_both_preflights_passed_write_a_ticket_that_opens_the_gate(self):
        self.assertEqual(self.output.returncode, 0, self.output.stdout[-3000:])
        self.assertIn('SessionStart probe: PASS', self.output.stdout)
        ticket = json.loads(self.ticket.read_text())
        self.assertEqual(ticket['verdict'], 'PASS')
        self.assertEqual(ticket['options'], harness.launch_options(harness.SETTINGS))
        self.trial.gate()   # no exception: the paid run may start

    def test_a_missing_or_unreadable_ticket_refuses(self):
        self.trial.args.ticket = self.root / 'no-ticket.json'
        self.assertRefused('cannot be read')
        bad = self.root / 'bad-ticket.json'
        bad.write_text('{not json')
        self.trial.args.ticket = bad
        self.assertRefused('cannot be read')

    def test_each_mismatch_refuses(self):
        cases = {'another commit': (lambda t: t['candidate'].update(commit='0' * 40), 'commit'),
                 'other changes in the candidate': (lambda t: t['candidate'].update(changes='0' * 64), 'commit'),
                 'another claude': (lambda t: t['claude'].update(sha256='0' * 64), 'claude program'),
                 'other options': (lambda t: t.update(options=t['options'][:-2]), 'launch options'),
                 'another stage': (lambda t: t.update(stage='0' * 64), 'stage'),
                 'a failed verdict': (lambda t: t.update(verdict='FAIL'), 'did not pass'),
                 'no probe': (lambda t: t.update(probe=None), 'SessionStart probe'),
                 'another owner home': (lambda t: t['owner'].update(home='/elsewhere'), 'owner'),
                 'another account': (lambda t: t['owner'].update(uid=t['owner']['uid'] + 1), 'owner'),
                 'other project settings': (lambda t: t['project'].update(repository='/another/repository'),
                                            'project settings'),
                 'no stand-in pre-flight for this shape': (lambda t: t.update(standin=[]), 'stand-in pre-flight')}
        for what, (change, words) in cases.items():
            with self.subTest(what):
                self.changed_ticket(change)
                self.assertRefused(words)

    def test_probe_evidence_missing_or_failed_refuses(self):
        probe = json.loads(self.ticket.read_text())['probe']['evidence']
        saved = Path(probe).read_text()
        self.addCleanup(Path(probe).write_text, saved)
        data = json.loads(saved)
        for check in data['checks']:
            if check['check'] == 'user-hooks':
                check['ok'] = False
        Path(probe).write_text(json.dumps(data))
        self.assertRefused('SessionStart probe')
        Path(probe).unlink()
        self.assertRefused('SessionStart probe')

    def test_a_changed_stage_refuses(self):
        path = self.trial.layout.home / '.local/bin/agent-pair'
        saved, stage = path.read_bytes(), self.trial.stage
        self.addCleanup(setattr, self.trial, 'stage', stage)
        self.addCleanup(path.write_bytes, saved)
        path.write_bytes(saved + b'\n# changed\n')
        self.trial.stage = sandbox.stage_digest(self.trial.layout.home)   # as a fresh staging of this tree would read
        self.assertRefused('stage')

    def test_project_hooks_where_the_paid_run_works_refuse_it(self):
        """A probe in one place cannot authorize a paid run under a repository whose project settings carry hooks:
        --setting-sources project would load them (Codex, round 2)."""
        repository = self.root / 'h'   # short: the run's tmux socket lives under it
        (repository / '.claude').mkdir(parents=True)
        subprocess.run(['git', 'init', '-q', str(repository)], check=True)
        (repository / '.claude/settings.json').write_text(
            '{"hooks": {"Stop": [{"hooks": [{"type": "command", "command": "true"}]}]}}')
        (repository / '.scratch').mkdir()
        trial = harness.Trial(harness.parse(
            ['--script', 'pair', '--agent', 'claude', '--paid', '--claude', str(self.claude), '--ticket', str(self.ticket),
             '--runs-root', str(repository / '.scratch/trials'), '--owner-home', str(self.owner), '--desktop-tmux',
             str(self.desktop), '--run', 'p']))
        trial.prepare()
        with self.assertRaises(sandbox.Refused) as caught:
            trial.gate()
        self.assertIn('holds hooks', str(caught.exception))
        self.assertIn('lies in the git repository', str(caught.exception))
        self.assertIn('the ticket names other project settings', str(caught.exception))

    def test_a_changed_private_project_refuses_the_paid_run(self):
        """R101: an edit of the private project's settings after staging, hooks or not, is no longer the validated
        snapshot the ticket was issued for."""
        settings = self.trial.layout.project / '.claude/settings.json'
        saved = settings.read_bytes()
        self.addCleanup(settings.write_bytes, saved)
        settings.write_text('{"model": "another"}')
        self.assertRefused("the paid run's private project is not the validated one")
        self.assertRefused('the ticket names other project settings')

    def test_a_linked_setting_prevents_the_probe_from_launching(self):
        """R101: validated immediately before the real probe opens; a link (its target never read) means no launch."""
        target = self.root / 'probe-settings-target.json'
        target.write_text('{}')

        class LinkedProbe(preflight.SessionStartProbe):
            def prepare(self, expected=None):
                super().prepare(expected)
                settings = self.layout.project / '.claude/settings.json'
                settings.unlink()
                settings.symlink_to(target)

        args = argparse.Namespace(agent='claude', relay='legacy', claude=str(self.claude), owner_home=self.owner,
                                  desktop_tmux=self.desktop, candidate=support.REPO, up_seconds=30,
                                  run_dir=self.root / 'v4-x' / 'linked-probe')
        probe = LinkedProbe(args, ['orchestrator'])
        self.assertFalse(probe.run())
        checks = {c['check']: c for c in probe.checks}
        self.assertFalse(checks['project-settings']['ok'])
        self.assertIn('is a symbolic link', checks['project-settings']['detail'])
        self.assertFalse(checks['sessionstart']['ok'])
        self.assertFalse((args.run_dir / 'tmux.sock').exists(), 'the probe opened a pane on a refused project')
        ticket = preflight.write_ticket(probe, [], False)
        self.assertEqual(ticket['verdict'], 'FAIL')

    def test_linked_project_settings_where_the_paid_run_works_refuse_it(self):
        """A settings file that is a link is refused outright, hooks or not (Codex, round 3)."""
        repository = self.root / 'l'   # short: the run's tmux socket lives under it
        (repository / '.claude').mkdir(parents=True)
        subprocess.run(['git', 'init', '-q', str(repository)], check=True)
        target = self.root / 'settings-target.json'
        target.write_text('{"model": "a"}')
        (repository / '.claude/settings.json').symlink_to(target)
        (repository / '.scratch').mkdir()
        trial = harness.Trial(harness.parse(
            ['--script', 'pair', '--agent', 'claude', '--paid', '--claude', str(self.claude), '--ticket', str(self.ticket),
             '--runs-root', str(repository / '.scratch/trials'), '--owner-home', str(self.owner), '--desktop-tmux',
             str(self.desktop), '--run', 'p']))
        trial.prepare()
        with self.assertRaises(sandbox.Refused) as caught:
            trial.gate()
        self.assertIn('is a symbolic link', str(caught.exception))

    def test_a_paid_run_without_a_ticket_is_refused_before_anything_starts(self):
        with mock.patch('sys.stderr'), self.assertRaises(SystemExit):
            harness.parse(['--script', 'pair', '--agent', 'claude', '--paid', '--claude', str(self.claude),
                           '--runs-root', str(self.root)])
        bad = self.root / 'refused.json'
        bad.write_text('{}')
        code = harness.main(['--script', 'pair', '--agent', 'claude', '--paid', '--claude', str(self.claude),
                             '--ticket', str(bad), '--runs-root', str(self.root), '--owner-home', str(self.owner),
                             '--desktop-tmux', str(self.desktop), '--run', 'refused'])
        self.assertEqual(code, 3)
        run_dir = next(self.root.glob('v4-*/refused'))
        self.assertFalse((run_dir / 'tmux.sock').exists(), 'a refused paid run opened panes')
        self.assertFalse(list((run_dir / 'evidence').glob('verdict.json')))


class EndToEnd(unittest.TestCase):
    def test_both_shapes_pass_on_the_legacy_relay(self):
        root = Path(tempfile.mkdtemp(prefix='q'))
        self.addCleanup(shutil.rmtree, root, ignore_errors=True)
        home, desktop = owner_home(root)
        result = subprocess.run([sys.executable, str(TOOL), '--runs-root', str(root), '--owner-home', str(home),
                                 '--desktop-tmux', str(desktop)], capture_output=True, text=True, timeout=600)
        for run_dir in root.glob('v4-*/preflight-*'):
            self.addCleanup(sandbox.stop_leftovers, run_dir)
        self.assertEqual(result.returncode, 0, result.stdout[-4000:] + result.stderr[-2000:])
        self.assertTrue(result.stdout.rstrip().endswith('Pre-flight: PASS'), result.stdout)
        reports = sorted(json.loads(p.read_text())['shape'] for p in root.glob('v4-*/preflight-*/evidence/preflight.json'))
        self.assertEqual(reports, ['four', 'pair'])
        for path in root.glob('v4-*/preflight-*/evidence/preflight.json'):
            checks = json.loads(path.read_text())['checks']
            self.assertEqual([c for c in checks if not c['ok']], [])
            self.assertEqual({c['check'] for c in checks},
                             {'up', 'project-settings', 'inside', 'joined', 'traps', 'fingerprints'})
        for run_dir in root.glob('v4-*/preflight-*'):
            self.assertEqual(sandbox.leftovers(run_dir), [])


if __name__ == '__main__':
    unittest.main()
