#!/usr/bin/env python3
"""The event producers a version 4 relay settles turns by (amendment item 1).

- The Workspace's hook, which passes a joined Claude's turns to its relay, writes the turn's ids (session_id,
  turn_id, prompt_id) into its events; for a version 4 relay it hands an urgent message over before it marks it read,
  for an older relay in the old order.
- The relay's own hook gives a version 4 relay's members, in both shapes, the protocol's line on what the human types.

Run: python3 tests/relay/runtime/test_hooks.py (a staged home is made for it), in seconds."""
import contextlib
import io
import json
import os
from pathlib import Path
import shutil
import sys
import tempfile
import unittest
from unittest import mock

import runtime_harness as h

h.stage_or_rerun()

BOUND = {'session': 's-1', 'turn_id': '', 'prompt_id': 'p-1'}   # the turn a version 4 offer is bound to
TOOL = {'session_id': 's-1', 'prompt_id': 'p-1'}                  # a tool call of that turn


class WorkspaceHook(unittest.TestCase):
    def setUp(self):
        h.load()
        import wb_workspace.hooks as hooks
        self.hooks = hooks
        self.tmp = Path(tempfile.mkdtemp(prefix='v4-hooks-'))
        self.addCleanup(shutil.rmtree, self.tmp, ignore_errors=True)
        patcher = mock.patch.dict(os.environ)
        patcher.start()
        self.addCleanup(patcher.stop)
        for name in ('AGENT_PAIR_DIR', 'AGENT_PAIR_ROLE'):
            os.environ.pop(name, None)
        os.environ['WORKSPACE_AGENT_PAIR'] = '/bin/true'   # no human-context program is run

    def relay(self, config):
        folder = self.tmp / f'relay-{len(list(self.tmp.iterdir()))}'
        (folder / 'events').mkdir(parents=True)
        (folder / 'urgent' / 'coder').mkdir(parents=True)
        (folder / 'urgent' / 'coder' / '7.json').write_text(json.dumps(BOUND))   # a version 4 offer's binding
        (folder / 'urgent' / 'coder' / '7.md').write_text('Stop the import. MARK-NOW\n')
        (folder / 'config.json').write_text(json.dumps(config))
        sep = self.hooks.SEP

        def tmux(*args, check=True, **kwargs):
            return type('Done', (), {'stdout': f'{folder}{sep}coder\n', 'stderr': '', 'returncode': 0})()
        known = set(self.hooks.KNOWN_RELAYS) | {('pair', 4), ('four', 4)}
        for name, value in (('tmux', tmux), ('KNOWN_RELAYS', known)):
            patcher = mock.patch.object(self.hooks, name, value)
            patcher.start()
            self.addCleanup(patcher.stop)
        return folder

    def events(self, folder):
        return [json.loads(p.read_text()) for p in sorted((folder / 'events').glob('*.json'))]

    def test_events_carry_the_turns_ids(self):
        for config in ({'shape': 'pair', 'protocol': 4}, {'shape': 'four', 'protocol': 3}, {'shape': 'pair'}):
            with self.subTest(config):
                folder = self.relay(config)
                for event in ({'hook_event_name': 'UserPromptSubmit', 'session_id': 's-1', 'turn_id': 't-1',
                               'prompt_id': 'p-1', 'prompt': 'Count the rows.'},
                              {'hook_event_name': 'Stop', 'session_id': 's-1', 'turn_id': 't-1',
                               'last_assistant_message': 'Forty.'}):
                    with contextlib.redirect_stdout(io.StringIO()):
                        self.hooks.forward_to_pair('%1', event)
                found = self.events(folder)
                self.assertEqual([(e['hook_event_name'], e['session_id'], e['turn_id']) for e in found],
                                 [('UserPromptSubmit', 's-1', 't-1'), ('Stop', 's-1', 't-1')])
                self.assertEqual(found[0]['prompt_id'], 'p-1')

    def test_version_4_hands_the_urgent_message_over_before_marking_it_read(self):
        for config, first in (({'shape': 'pair', 'protocol': 4}, 'text'), ({'shape': 'four', 'protocol': 4}, 'text'),
                              ({'shape': 'four', 'protocol': 3}, 'mark'), ({'shape': 'pair'}, 'mark')):
            with self.subTest(config):
                folder = self.relay(config)
                order = []
                real = self.hooks.mark_read if hasattr(self.hooks, 'mark_read') else None

                def mark(*args, **kwargs):
                    order.append('mark')
                    return real(*args, **kwargs)

                class Out(io.StringIO):
                    def write(self, text):
                        if text.strip():
                            order.append('text')
                        return super().write(text)
                out = Out()
                with mock.patch.object(self.hooks, 'mark_read', mark), contextlib.redirect_stdout(out):
                    self.hooks.forward_to_pair('%1', {'hook_event_name': 'PreToolUse', 'tool_name': 'Bash', **TOOL})
                self.assertEqual(order[0], first)
                self.assertIn('MARK-NOW', out.getvalue())
                self.assertEqual([e['hook_event_name'] for e in self.events(folder)], ['UrgentRead'])
                self.assertTrue((folder / 'urgent' / 'coder' / '7.read').exists())

    def test_a_helpers_tool_call_claims_nothing(self):
        folder = self.relay({'shape': 'pair', 'protocol': 4})
        with contextlib.redirect_stdout(io.StringIO()) as out:
            self.hooks.forward_to_pair('%1', {'hook_event_name': 'PreToolUse', 'agent_id': 'helper-1', **TOOL})
        self.assertEqual(out.getvalue(), '')
        self.assertTrue((folder / 'urgent' / 'coder' / '7.md').exists())

    def test_version_4_claims_only_an_offer_bound_to_the_calls_own_turn(self):
        folder = self.relay({'shape': 'four', 'protocol': 4})
        for other in ({'prompt_id': 'p-2'}, {'session_id': 's-2'}, {'heartbeat': True}, {'prompt_id': ''}):
            with self.subTest(other), contextlib.redirect_stdout(io.StringIO()) as out:
                self.hooks.forward_to_pair('%1', {'hook_event_name': 'PreToolUse', **TOOL, **other})
                self.assertEqual(out.getvalue(), '')
                self.assertTrue((folder / 'urgent' / 'coder' / '7.md').exists())

    def test_the_relay_and_the_workspace_read_a_binding_the_same_way(self):
        """The Workspace cannot import the relay (component boundary), so the rule has two copies; they must agree."""
        relay_hooks = sys.modules['wb_relay.legacy.hooks']
        path = self.tmp / 'offer.md'
        cases = [({'session': 's', 'prompt_id': 'p'}, {'session_id': 's', 'prompt_id': 'p'}),
                 ({'session': 's', 'prompt_id': 'p'}, {'session_id': 's', 'prompt_id': 'q'}),
                 ({'session': 's', 'prompt_id': 'p'}, {'session_id': 't', 'prompt_id': 'p'}),
                 ({'session': 's', 'turn_id': 't', 'prompt_id': 'p'}, {'session_id': 's', 'turn_id': 'u', 'prompt_id': 'p'}),
                 ({'session': 's', 'turn_id': 't'}, {'session_id': 's', 'turn_id': 't'}),
                 ({'session': 's'}, {'session_id': 's'}), (None, {'session_id': 's', 'prompt_id': 'p'})]
        for bound, event in cases:
            with self.subTest(bound=bound, event=event):
                binding = path.with_suffix('.json')
                binding.unlink(missing_ok=True)
                if bound is not None:
                    binding.write_text(json.dumps(bound))
                self.assertEqual(relay_hooks.urgent_bound(path, event), self.hooks.urgent_bound(path, event))

    def test_a_binding_needs_one_matching_id_and_no_contradiction(self):
        """Both copies: the same session, at least one id the offer names matched by the call, and no id both carry
        that differs. A matching turn id never covers a contradictory prompt id, nor the reverse."""
        relay_hooks = sys.modules['wb_relay.legacy.hooks']
        path = self.tmp / 'offer.md'
        both = {'session': 's', 'turn_id': 't', 'prompt_id': 'p'}
        cases = [(both, {'session_id': 's', 'turn_id': 't', 'prompt_id': 'p'}, True),
                 (both, {'session_id': 's', 'turn_id': 't'}, True),                       # one id supplied, it matches
                 (both, {'session_id': 's', 'prompt_id': 'p'}, True),
                 (both, {'session_id': 's', 'turn_id': 't', 'prompt_id': 'q'}, False),     # the prompt id contradicts
                 (both, {'session_id': 's', 'turn_id': 'u', 'prompt_id': 'p'}, False),     # the turn id contradicts
                 (both, {'session_id': 's'}, False),                                       # no positive match
                 (both, {'session_id': 'x', 'turn_id': 't', 'prompt_id': 'p'}, False),     # another session
                 ({'session': 's', 'turn_id': '', 'prompt_id': 'p'}, {'session_id': 's', 'turn_id': 't', 'prompt_id': 'p'},
                  True),                                                                    # an id the offer never named
                 ({'session': 's', 'turn_id': '', 'prompt_id': ''}, {'session_id': 's', 'turn_id': 't'}, False)]
        for bound, event, expected in cases:
            with self.subTest(bound=bound, event=event):
                path.with_suffix('.json').write_text(json.dumps(bound))
                self.assertEqual((relay_hooks.urgent_bound(path, event), self.hooks.urgent_bound(path, event)),
                                 (expected, expected))


class RelayHook(unittest.TestCase):
    def test_the_human_line_is_the_protocols_in_both_shapes(self):
        for shape, role in (('pair', 'coder'), ('pair', 'orchestrator'), ('four', 'auditor')):
            with self.subTest(shape=shape, role=role):
                team = h.Team(self, shape)
                team.pair.codex_server = lambda: (_ for _ in ()).throw(ConnectionRefusedError())
                team.ready()
                team.step()
                line = team.pair.human_context(team.directory, role, 'How is it going?')
                from wb_relay.protocol import notes, topology
                self.assertEqual(line, notes.human_line(topology.get(shape), role))
                self.assertIn('pause the work', team.pair.human_context(team.directory, role, 'PAIR-PAUSE'))

    def test_the_relays_own_envelope_from_the_human_gets_no_line_and_a_quoted_one_does(self):
        # Revision 6: the task and an answer reach a member as "[human → role · pane · what]", not as something typed.
        team = h.Team(self, 'three', rules=6)
        team.pair.codex_server = lambda: (_ for _ in ()).throw(ConnectionRefusedError())
        team.ready()
        team.step()
        role, long = 'orchestrator', 'Build the loader and check it. ' * 40
        for what in ('the task #1', 'answer to your question'):
            for body in ('Yes.', long):
                with self.subTest(what=what, size=len(body)):
                    envelope = f'[human → {role} · Agent 2 · {what}]\n\n{body}'
                    self.assertIsNone(team.pair.human_context(team.directory, role, envelope))
        envelope = f'[human → {role} · Agent 2 · the task #1]'
        for typed in (f'What does "{envelope}" mean?', f'> {envelope}\nWhy did this come?', f'Earlier it said\n{envelope}'):
            with self.subTest(typed=typed[:20]):
                self.assertIn('the human wrote this', team.pair.human_context(team.directory, role, typed))
        older = h.Team(self, 'three', rules=5)   # its relays keep their behaviour
        older.pair.codex_server = team.pair.codex_server
        older.ready()
        older.step()
        self.assertIn('To pass something on', older.pair.human_context(older.directory, role, envelope))

    def test_the_relays_own_hook_marks_an_urgent_message_read_after_handing_it_over(self):
        team = h.Team(self, 'pair')
        folder = team.directory / 'urgent' / 'coder'
        folder.mkdir(parents=True)
        (folder / '9.json').write_text(json.dumps(BOUND))
        (folder / '9.md').write_text('MARK-NOW')
        said = []
        team.pair.print = lambda *args, **kwargs: said.append(sorted(p.name for p in (team.directory / 'events').glob('*.json')))
        team.pair.hand_urgent(team.directory, 'coder', 'PreToolUse', dict(TOOL))
        self.assertEqual(said, [[]])
        self.assertEqual([json.loads(p.read_text())['hook_event_name'] for p in (team.directory / 'events').glob('*.json')],
                         ['UrgentRead'])



# --- the power-off guard (decision: relay-power-off-guard) ---------------------------------------------------------------
# Every rule set the Workspace's hooks know, as (shape, protocol) and the config that saves it.
RULE_SETS = {('pair', None): {'shape': 'pair'}, ('four', 2): {'shape': 'four'}, ('four', 3): {'shape': 'four', 'protocol': 3},
             ('pair', 4): {'shape': 'pair', 'protocol': 4}, ('four', 4): {'shape': 'four', 'protocol': 4}}
REFUSED = {'power-off': ['shutdown now', 'shutdown -h +5', 'sudo shutdown -h now', 'sudo -n shutdown now',
                         'sudo -u root /usr/sbin/shutdown now', '/sbin/poweroff', 'poweroff -f', 'halt', 'systemctl poweroff',
                         'systemctl -i poweroff', 'systemctl halt', 'loginctl poweroff', 'init 0', 'telinit 0',
                         'gnome-session-quit --power-off',
                         'busctl call org.freedesktop.login1 /org/freedesktop/login1 org.freedesktop.login1.Manager PowerOff b '
                         'false',
                         'dbus-send --system --print-reply --dest=org.freedesktop.login1 /org/freedesktop/login1 '
                         'org.freedesktop.login1.Manager.PowerOff boolean:true',
                         'gdbus call --system --dest org.freedesktop.login1 --object-path /org/freedesktop/login1 --method '
                         'org.freedesktop.login1.Manager.PowerOff false'],
           'restart': ['reboot', 'sudo reboot', 'sudo systemctl reboot', 'systemctl kexec', 'systemctl soft-reboot',
                       'loginctl reboot', 'init 6', 'telinit 6',
                       'busctl call org.freedesktop.login1 /org/freedesktop/login1 org.freedesktop.login1.Manager Reboot b '
                       'false'],
           'suspend': ['systemctl suspend', 'systemctl hibernate', 'systemctl hybrid-sleep', 'systemctl suspend-then-hibernate',
                       'loginctl suspend', 'loginctl hibernate',
                       'gdbus call --system --dest org.freedesktop.login1 --object-path /org/freedesktop/login1 --method '
                       'org.freedesktop.login1.Manager.Suspend true',
                       'busctl call org.freedesktop.login1 /org/freedesktop/login1 org.freedesktop.login1.Manager Hibernate '
                       'b false',
                       'busctl call org.freedesktop.login1 /org/freedesktop/login1 org.freedesktop.login1.Manager '
                       'HybridSleep b false'],
           'log-out': ['gnome-session-quit --logout --no-prompt', 'loginctl terminate-user 1000', 'loginctl terminate-session 3',
                       'loginctl kill-user 1000', 'loginctl kill-session 3'],
           'shutdown-on': ['agent-pair shutdown on', '~/.local/bin/agent-pair shutdown on',
                           'agent-pair start --orchestrator claude:x --coder codex:y --shutdown-when-done',
                           'agent-pair join --orchestrator-pane %1 --coder-pane %2 --shutdown-when-done']}
# The same command in every place a shell runs it: (line, action).
POSITIONS = [('make test && shutdown now', 'power-off'), ('make test; reboot', 'restart'), ('false || poweroff', 'power-off'),
             ('sleep 600 & shutdown now', 'power-off'), ('echo done | sudo reboot', 'restart'),
             ('make test\nshutdown now', 'power-off'), ('if make test; then shutdown now; fi', 'power-off'),
             ('while true; do reboot; done', 'restart'), ('( poweroff )', 'power-off'), ('{ reboot; }', 'restart'),
             ('FOO=1 shutdown now', 'power-off'), ('env shutdown now', 'power-off'), ('env -i FOO=1 poweroff', 'power-off'),
             ('nohup shutdown now &', 'power-off'), ('exec reboot', 'restart'), ('time -p reboot', 'restart'),
             ('command shutdown now', 'power-off'), ('nice -n 5 reboot', 'restart'), ('setsid poweroff', 'power-off'),
             ('timeout 5 reboot', 'restart'), ('echo "$(reboot)"', 'restart'), ('echo `poweroff`', 'power-off'),
             ('x=$(shutdown now)', 'power-off'), ("sh -c 'shutdown now'", 'power-off'), ("bash -lc 'poweroff'", 'power-off'),
             ('bash -c "sudo sh -c \'reboot\'"', 'restart')]
ALLOWED = ['shutdown -c', 'shutdown --show', 'shutdown --help', 'reboot --help', 'systemctl poweroff --help', 'agent-pair shutdown',
           'agent-pair shutdown off', 'agent-pair cancel-shutdown /a/relay', 'agent-pair status',
           'grep -rn shutdown payload/', 'echo "shutdown -h now"', "echo 'run $(reboot) later'",
           'git commit -m "reboot fix; shutdown later"', '# shutdown now', 'ls # reboot', "cat > notes.txt <<'EOF'\nshutdown now\nEOF",
           'man shutdown', 'which reboot', 'type poweroff', 'command -v shutdown', 'cat docs/shutdown.md', 'journalctl -g reboot',
           'ssh build-box reboot', './shutdown.sh', './shutdown', 'python3 reboot_test.py', 'systemctl status',
           'systemctl is-system-running', 'systemctl list-jobs', 'systemctl --user restart workspace-monitor.service',
           'sudo systemctl restart docker', 'loginctl list-sessions', 'docker restart web', 'tests/run.py relay',
           'echo "an open quote']


class PowerDecision(unittest.TestCase):
    """Which shell command line powers the PC off, restarts or suspends it, logs the person out or switches the relay's
    PC shutdown on. It has no shape."""

    def setUp(self):
        h.load()
        from wb_workspace import processes
        self.decide = processes.power_action

    def test_every_refused_form_gives_its_action(self):
        for action, lines in REFUSED.items():
            for line in lines:
                self.assertEqual(self.decide(line), action, line)

    def test_a_refused_command_in_every_position_a_shell_runs_it(self):
        for line, action in POSITIONS:
            self.assertEqual(self.decide(line), action, line)

    def test_what_powers_nothing_off_or_is_text_or_another_program_is_allowed(self):
        for line in ALLOWED:
            self.assertIsNone(self.decide(line), line)

    def test_the_workspace_and_the_relay_name_the_same_event_and_actions(self):
        """The Workspace cannot import the relay (component boundary): the writer and the reader keep two copies."""
        from wb_workspace import hooks, processes
        from wb_relay.legacy import pair_text
        self.assertEqual(hooks.REFUSED_EVENT, pair_text.REFUSED_EVENT)
        self.assertEqual(processes.POWER_ACTIONS, pair_text.REFUSED_WORDS)
        self.assertEqual(set(REFUSED), set(processes.POWER_ACTIONS))


class Done:
    def __init__(self, stdout='', returncode=0):
        self.stdout, self.stderr, self.returncode = stdout, '', returncode


class PowerGuard(unittest.TestCase):
    """The Workspace's hook before a tool call, through its real entry (an event on its input), for a relay under every
    rule set it knows."""

    def setUp(self):
        h.load()
        import wb_workspace.hooks as hooks
        self.hooks = hooks
        self.tmp = Path(tempfile.mkdtemp(prefix='power-guard-'))
        self.addCleanup(shutil.rmtree, self.tmp, ignore_errors=True)
        patcher = mock.patch.dict(os.environ)
        patcher.start()
        self.addCleanup(patcher.stop)
        for name in ('AGENT_PAIR_DIR', 'AGENT_PAIR_ROLE'):
            os.environ.pop(name, None)
        os.environ.update(TMUX='/tmp/guard-test.sock,1,0', TMUX_PANE='%1', WORKSPACE_AGENT_PAIR='/bin/true')
        self.pane = ('', '')
        self.stranger = None

        def tmux(*args, check=True, **kwargs):
            if '#{socket_path}' in args:
                return Done('/tmp/guard-test.sock\n')
            if '#{@pair_dir}' + hooks.SEP + '#{@pair_role}' in args:
                return Done(self.pane[0] + hooks.SEP + self.pane[1] + '\n')
            return Done('')
        from wb_workspace import processes
        for module, name, value in ((hooks, 'tmux', tmux), (processes, 'tmux', tmux), (hooks, 'option', lambda *a, **k: None),
                                    (hooks, 'set_status', lambda *a, **k: None),
                                    (hooks, 'foreign_agent', lambda target: self.stranger)):
            patcher = mock.patch.object(module, name, value)
            patcher.start()
            self.addCleanup(patcher.stop)

    def relay(self, rules=('pair', 4), mode='running', events=True):
        folder = self.tmp / f'relay-{len(list(self.tmp.iterdir()))}'
        folder.mkdir()
        if events:
            (folder / 'events').mkdir()
        config = RULE_SETS.get(rules, {'shape': rules[0], 'protocol': rules[1]})
        (folder / 'config.json').write_text(json.dumps(config))
        if mode:
            (folder / 'status.json').write_text(json.dumps({'mode': mode}))
        return folder

    def run_hook(self, command, tool='Bash', **fields):
        """What the hook printed, as objects, for one tool call."""
        event = {'hook_event_name': 'PreToolUse', 'tool_name': tool, 'tool_input': {'command': command},
                 'session_id': 's-1', 'prompt_id': 'p-1', **fields}
        with mock.patch('sys.stdin', io.StringIO(json.dumps(event))), contextlib.redirect_stdout(io.StringIO()) as out:
            self.hooks.hook()
        return [json.loads(line) for line in out.getvalue().splitlines() if line.strip()]

    def refused(self, printed):
        return [p for p in printed if p.get('hookSpecificOutput', {}).get('permissionDecision') == 'deny']

    def reports(self, folder):
        return [json.loads(p.read_text()) for p in sorted((folder / 'events').glob('*.json'))
                if json.loads(p.read_text()).get('hook_event_name') == self.hooks.REFUSED_EVENT]

    def test_a_members_refused_command_prints_one_refusal_and_tells_its_relay(self):
        for rules in RULE_SETS:
            for action, lines in REFUSED.items():
                with self.subTest(rules=rules, action=action):
                    folder = self.relay(rules)
                    self.pane = (str(folder), 'coder')
                    printed = self.run_hook('MARK_7731=1 ' + lines[0])   # a word only the command holds
                    self.assertEqual(len(printed), 1, printed)
                    self.assertEqual(printed[0], {'hookSpecificOutput': {
                        'hookEventName': 'PreToolUse', 'permissionDecision': 'deny',
                        'permissionDecisionReason': self.hooks.REFUSAL}})
                    reports = self.reports(folder)
                    self.assertNotIn('MARK_7731', json.dumps([printed, reports]))
                    self.assertEqual([(r['role'], r['action']) for r in reports], [('coder', action)])
                    self.assertEqual(set(reports[0]), {'hook_event_name', 'role', 'action', 'time'})   # no command

    def test_an_allowed_command_is_not_refused(self):
        for rules in RULE_SETS:
            folder = self.relay(rules)
            self.pane = (str(folder), 'coder')
            for line in ('ls -la', 'tests/run.py relay', 'agent-pair shutdown off'):
                with self.subTest(rules=rules, line=line):
                    self.assertEqual(self.refused(self.run_hook(line)), [])
                    self.assertEqual(self.reports(folder), [])

    def test_a_member_the_relay_started_is_refused_before_its_relay_has_a_status(self):
        for rules in RULE_SETS:
            with self.subTest(rules=rules):
                folder = self.relay(rules, mode=None)
                self.pane = (str(folder), '')
                os.environ.update(AGENT_PAIR_DIR=str(folder), AGENT_PAIR_ROLE='auditor')
                self.assertEqual(len(self.refused(self.run_hook('reboot'))), 1)
                self.assertEqual([r['role'] for r in self.reports(folder)], ['auditor'])

    def test_the_pane_wins_over_the_launch_environment(self):
        for rules in RULE_SETS:
            with self.subTest(rules=rules, case='a stopped relay in the environment, a running one on the pane'):
                stopped, running = self.relay(rules, mode='stopped'), self.relay(rules)
                os.environ.update(AGENT_PAIR_DIR=str(stopped), AGENT_PAIR_ROLE='orchestrator')
                self.pane = (str(running), 'coder')
                self.assertEqual(len(self.refused(self.run_hook('poweroff'))), 1)
                self.assertEqual([r['role'] for r in self.reports(running)], ['coder'])
                self.assertEqual(self.reports(stopped), [])
            with self.subTest(rules=rules, case='a stopped relay in the environment, no label on the pane'):
                self.pane = ('', '')
                self.assertEqual(self.refused(self.run_hook('poweroff')), [])
                self.assertEqual(self.reports(stopped), [])
            with self.subTest(rules=rules, case='two running relays'):
                first, second = self.relay(rules), self.relay(rules)
                os.environ.update(AGENT_PAIR_DIR=str(first), AGENT_PAIR_ROLE='orchestrator')
                self.pane = (str(second), 'coder')
                self.assertEqual(len(self.refused(self.run_hook('halt'))), 1)
                self.assertEqual(([r['role'] for r in self.reports(second)], self.reports(first)), (['coder'], []))
            with self.subTest(rules=rules, case='a pane with a folder and no role, the environment another folder'):
                self.pane = (str(second), '')
                before = len(self.reports(second))
                self.assertEqual(len(self.refused(self.run_hook('halt'))), 1)
                self.assertEqual((len(self.reports(second)), self.reports(first)), (before, []))   # nothing reported

    def test_a_helpers_call_and_a_strangers_call_in_the_pane_are_refused_too(self):
        for rules in RULE_SETS:
            with self.subTest(rules=rules):
                folder = self.relay(rules)
                self.pane = (str(folder), 'coder')
                self.assertEqual(len(self.refused(self.run_hook('shutdown now', agent_id='helper-1'))), 1)
                self.stranger = os.getpid()
                self.assertEqual(len(self.refused(self.run_hook('shutdown now'))), 1)
                self.assertEqual(len(list(folder.glob('foreign-coder-*.json'))), 1)   # the stranger is still noted
                self.stranger = None
                self.assertEqual(len(self.reports(folder)), 2)

    def test_no_running_relay_no_refusal(self):
        unknown = self.relay(('five', 9))
        cases = {'a pane in no relay': ('', ''), 'a relay that has ended': (str(self.relay(mode='stopped')), 'coder'),
                 'a folder that is gone': (str(self.tmp / 'gone'), 'coder'), 'a folder under unknown rules': (str(unknown), 'coder')}
        files = {p: p.read_bytes() for p in unknown.rglob('*') if p.is_file()}
        for name, pane in cases.items():
            with self.subTest(name):
                self.pane = pane
                self.assertEqual(self.refused(self.run_hook('shutdown now')), [])
        self.assertEqual({p: p.read_bytes() for p in unknown.rglob('*') if p.is_file()}, files)

    def test_a_refused_call_leaves_the_urgent_message_unclaimed(self):
        for rules in RULE_SETS:
            with self.subTest(rules=rules):
                folder = self.relay(rules)
                (folder / 'urgent' / 'coder').mkdir(parents=True)
                (folder / 'urgent' / 'coder' / '7.json').write_text(json.dumps(BOUND))
                (folder / 'urgent' / 'coder' / '7.md').write_text('Stop the import. MARK-NOW\n')
                self.pane = (str(folder), 'coder')
                printed = self.run_hook('reboot')
                self.assertEqual(len(printed), 1)
                self.assertNotIn('MARK-NOW', json.dumps(printed))
                self.assertTrue((folder / 'urgent' / 'coder' / '7.md').exists())
                self.assertEqual(self.run_hook('ls')[0]['hookSpecificOutput']['additionalContext'],
                                 'Stop the import. MARK-NOW\n')   # the next tool call brings it

    def test_another_tool_is_never_refused(self):
        folder = self.relay()
        self.pane = (str(folder), 'coder')
        for tool in ('Write', 'Read', 'Task', 'Agent'):
            with self.subTest(tool):
                self.assertEqual(self.refused(self.run_hook('shutdown now', tool=tool)), [])

    def test_an_error_while_deciding_or_reading_the_relay_lets_the_call_through(self):
        folder = self.relay()
        self.pane = (str(folder), 'coder')
        for name in ('power_action', 'running_relay'):
            with self.subTest(name), mock.patch.object(self.hooks, name, side_effect=RuntimeError('broken')):
                self.assertEqual(self.refused(self.run_hook('shutdown now')), [])

    def test_a_report_that_cannot_be_written_leaves_the_refusal_standing(self):
        without = self.relay(events=False)
        locked = self.relay()
        (locked / 'events').chmod(0o500)
        self.addCleanup((locked / 'events').chmod, 0o700)
        for folder in (without, locked):
            with self.subTest(folder.name):
                self.pane = (str(folder), 'coder')
                self.assertEqual(len(self.refused(self.run_hook('shutdown now'))), 1)


class RefusalLine(unittest.TestCase):
    """The line for the person: one report, one strip line and one relay.log line, under every rule set."""

    def team(self, rules):
        shape, protocol = rules

        class Team(h.Team):
            def write_config(self, task):
                super().write_config(task)
                path = self.directory / 'config.json'
                config = json.loads(path.read_text())
                config.pop('protocol', None)
                config.update({'protocol': protocol} if protocol in (3, 4) else {})
                config['setup'] = {role: f'The brief for the {role}.' for role in self.roles}   # the older rules type it
                path.write_text(json.dumps(config))

            def open(self, revived=False):
                try:
                    super().open(revived)
                except AttributeError as error:   # the older rules keep no journal for the harness to close
                    if 'journal' not in str(error):
                        raise
        team = Team(self, shape)
        team.said = []
        team.pair.print = lambda *args, **kwargs: team.said.append(' '.join(str(a) for a in args))
        import wb_workspace.hooks as hooks
        team.report = lambda role, action: hooks.report_refusal(team.directory, role, action)
        team.events = lambda: team.relay.take_events(team.directory / 'events', team.directory / 'events' / 'done')
        return team

    def lines(self, team):
        return [line for line in team.strip().splitlines() if 'was refused' in line]

    def test_one_report_one_line_with_the_role_and_fixed_words_and_no_command(self):
        from wb_relay.legacy import pair_text
        for rules in RULE_SETS:
            for action, words in pair_text.REFUSED_WORDS.items():
                with self.subTest(rules=rules, action=action):
                    team = self.team(rules)
                    sides = dict(team.relay.side)
                    sessions = dict(team.relay.status['sessions'])
                    team.report('coder', action)
                    team.events()
                    first = next(line for line in team.strip().splitlines() if not line.startswith('──'))   # not a date line
                    self.assertEqual(self.lines(team), [f"{first[:8]}  A command in the coder's pane "
                                                        f"to {words} was refused · {pair_text.REFUSED_DETAIL}"])
                    self.assertEqual(sum('was refused' in s for s in team.said), 1)
                    self.assertTrue(all('\x1b[' in s for s in team.said if 'was refused' in s))   # painted (S4)
                    self.assertEqual((team.relay.side, team.relay.status['sessions']), (sides, sessions))
                    self.assertEqual(list((team.directory / 'events').glob('*.json')), [])

    def test_two_refusals_at_one_moment_give_two_events_and_two_lines(self):
        for rules in RULE_SETS:
            with self.subTest(rules=rules), mock.patch('time.time_ns', return_value=1):
                team = self.team(rules)
                team.report('coder', 'restart')
                with mock.patch('os.getpid', return_value=os.getpid() + 1):
                    team.report('orchestrator', 'power-off')
                self.assertEqual(len(list((team.directory / 'events').glob('*.json'))), 2)
                team.events()
                self.assertEqual(len(self.lines(team)), 2)

    def test_an_event_applied_before_a_stop_is_applied_again_once_and_archived(self):
        for rules in RULE_SETS:
            with self.subTest(rules=rules):
                team = self.team(rules)
                team.report('coder', 'suspend')
                path = next((team.directory / 'events').glob('*.json'))
                team.relay.handle(json.loads(path.read_text()))   # applied, then the relay stops before archiving it
                with contextlib.suppress(AttributeError):
                    team.close()
                team.open()
                team.pair.print = lambda *args, **kwargs: None
                team.events()
                team.events()
                self.assertEqual(len(self.lines(team)), 2)
                self.assertEqual(list((team.directory / 'events').glob('*.json')), [])
                self.assertTrue((team.directory / 'events' / 'done' / path.name).exists())

    def test_an_unknown_action_gets_general_words_and_an_unknown_role_nothing(self):
        from wb_relay.legacy import pair_text
        for rules in RULE_SETS:
            with self.subTest(rules=rules):
                team = self.team(rules)
                team.report('coder', 'teleport')
                team.report('stranger', 'restart')
                team.events()
                self.assertEqual(len(self.lines(team)), 1)
                self.assertIn(pair_text.REFUSED_OTHER, self.lines(team)[0])
                self.assertEqual(list((team.directory / 'events').glob('*.json')), [])



class AgentNotices(unittest.TestCase):
    """Under every rule set: the note on another agent in a member's pane and the farewell's line on jobs carry no
    command and no description, only the role, PIDs of jobs from a member's pane and a count of the rest; the human's
    strip, notification and conversation keep the command (decision: relay-texts-v4-0-4)."""
    team = RefusalLine.team

    def agent_texts(self, team):
        """Every text an agent was typed or has waiting."""
        texts = list(team.typed()) + [str(i.get('text')) for q in team.relay.queue.values() for i in q]
        state = getattr(getattr(team.relay.strategy, 'v4', None), 'state', None)
        return texts + ([m.body for m in state.messages.values()] if state else [])

    def test_the_note_on_a_stranger_names_no_command_while_the_human_reads_it(self):
        for rules in RULE_SETS:
            with self.subTest(rules=rules):
                team = self.team(rules)
                told = []
                team.pair.notify = lambda title, body='': told.append(body)
                (team.directory / 'foreign-coder-4242.json').write_text(json.dumps(
                    {'pid': 4242, 'role': 'coder', 'time': 0, 'command': 'claude MARK-CMD-SECRET'}))
                team.relay.foreign_check()
                team.step(2)
                agents = self.agent_texts(team)
                self.assertTrue([t for t in agents if "inside the coder's pane. The relay ignores it" in t])
                self.assertFalse([t for t in agents if 'MARK-CMD' in t])
                self.assertIn('MARK-CMD-SECRET', ''.join(told))
                self.assertIn('MARK-CMD-SECRET', (team.directory / 'conversation.md').read_text())

    def test_the_farewell_lists_pids_of_the_members_jobs_and_a_count_of_the_rest(self):
        for rules in RULE_SETS:
            for on in (False, True):
                with self.subTest(rules=rules, shutdown=on), mock.patch.dict(os.environ, {'TMUX': '/s/own,1,0'}):
                    team = self.team(rules)
                    panes = json.loads((team.directory / 'config.json').read_text())['panes']
                    secret = {'what': 'MARK-DESC-SECRET', 'cmd': 'python MARK-CMD-SECRET'}
                    folder = str(team.base / 'project')
                    jobs = [{'pid': 501, 'pane': panes['coder'], 'tmux': '/s/own', 'cwd': folder, **secret},
                            {'pid': 502, 'pane': panes['orchestrator'], 'cwd': folder, **secret},
                            {'pid': 503, 'pane': panes['coder'], 'tmux': '/s/other', 'cwd': folder, **secret},
                            {'pid': 504, 'pane': '%31', 'cwd': folder, **secret},     # another relay, same folder
                            {'pid': 505, 'cwd': folder, **secret}, {'pid': 506, 'cwd': folder, **secret}]
                    team.pair.budget_jobs = lambda: jobs
                    team.pair.shutdown_plan = lambda: {'on': on}
                    team.relay.farewell()
                    goodbyes = [t for t in team.typed() if 'relay off' in t]
                    self.assertEqual(len(goodbyes), len(team.roles))
                    for text in goodbyes:
                        self.assertIn("Agent-budget still lists jobs for this relay: PID 501 from the coder's pane; PID "
                                      "502 from the orchestrator's pane; 2 more in this folder whose owner is unknown, "
                                      "which are the human's to judge.", text)
                        self.assertIn('Stop only your own confirmed obsolete job.', text)
                        self.assertEqual('The PC stays on while they work.' in text, on)
                        for gone in ('MARK-', '503', '504', '505', '506'):
                            self.assertNotIn(gone, text)

if __name__ == '__main__':
    unittest.main(verbosity=2)
