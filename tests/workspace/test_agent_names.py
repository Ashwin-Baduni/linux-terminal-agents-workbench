#!/usr/bin/env python3
"""Numbered agent panes (2026-12-05): what could go wrong, on the test_reopen harness (private tmux, throwaway home).

New panes used to be all "Terminal", so pairing meant reading carefully; they are Agent 3, Agent 4, … now.
Found by these tests and fixed before install: a double-click on Split gave two panes the same number (a lock now
covers choosing and giving a name), and Start Claude/Codex renamed a pane plain "Claude"/"Codex" (two Claudes
were both "Claude"); an agent pane now keeps its number.

Run:  tests/run.py workspace        (about 15 seconds for this file; or run it directly)
      WORKSPACE_PY=<copy> to test another copy."""
import os
from pathlib import Path
import subprocess
import sys
import time
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parent))
import test_reopen as base  # noqa: E402
wait_for = base.wait_for


class FailureModes(base.Reopen):
    def agent_names(self, session):
        return sorted((p['@name'] for p in self.w.panes(session, all_windows=True) if p['@name'].startswith('Agent')),
                      key=lambda n: int(n.split()[1]))

    def no_screen(self):
        """agent-pair shows errors in a dialog when it has a screen: keep them as text, off the desktop."""
        return {k: v for k, v in os.environ.items() if k not in ('DISPLAY', 'WAYLAND_DISPLAY')}

    def pane_named(self, session, name):
        return self.by_name(session)[name]['pane_id']

    def test_1_two_splits_at_once_get_different_names(self):
        w = self.w
        session = w.ensure_session(self.project)
        first = self.pane_named(session, 'Agent 1')
        w.tmux('resize-window', '-t', session, '-x', '400', '-y', '120')  # Room for every split.
        for _ in range(3):  # Like a double-click: the menu runs both in the background.
            procs = [subprocess.Popen([str(w.SELF), 'action', first, kind], env=os.environ.copy())
                     for kind in ('split-right', 'split-down')]
            for p in procs:
                p.wait(timeout=30)
        names = self.agent_names(session)
        print('  after 3 double-clicks:', names, flush=True)
        self.assertEqual(names, ['Agent ' + str(n) for n in range(1, 9)])

    def test_2_reopen_keeps_names_and_numbering_goes_on(self):
        w = self.w
        session, _, _ = self.build_workspace()  # It has an old-style "Terminal" pane, as older saved workspaces do.
        w.tmux('resize-window', '-t', session, '-x', '300', '-y', '80')
        w.action(self.pane_named(session, 'Agent 1'), 'split-right')
        w.action(self.pane_named(session, 'Agent 1'), 'split-down')
        before = self.agent_names(session)
        self.assertEqual(before, ['Agent 1', 'Agent 2', 'Agent 3', 'Agent 4'])
        key = w.tmux('show-option', '-v', '-t', session, '@workspace_key').stdout.strip()
        w.save_records()
        w.tmux('kill-session', '-t', session)
        w.save_records()
        reopened = w.restore_workspace(key)
        wait_for(lambda: self.agent_names(reopened) == before, what='names back: ' + str(before))
        self.assertIn('Terminal', self.by_name(reopened))  # The old name is kept and nothing breaks.
        # The agents come back with --keep-name, so a reopened Claude keeps "Agent 1".
        wait_for(lambda: self.agent_argv(self.pane_named(reopened, 'Agent 1')), what='Agent 1 agent back')
        time.sleep(1)
        self.assertEqual(self.agent_names(reopened), before)
        w.tmux('resize-window', '-t', reopened, '-x', '300', '-y', '80')
        w.action(self.pane_named(reopened, 'Agent 3'), 'split-right')
        self.assertEqual(self.agent_names(reopened), before + ['Agent 5'])
        print('  reopened:', sorted(self.by_name(reopened)), flush=True)

    def test_3_joining_a_pair_and_unpairing_keeps_the_numbers(self):
        w = self.w
        session = w.ensure_session(self.project)
        w.tmux('resize-window', '-t', session, '-x', '300', '-y', '80')
        first = self.pane_named(session, 'Agent 1')
        w.action(first, 'split-right')
        w.action(first, 'split-right')
        three, four = self.pane_named(session, 'Agent 3'), self.pane_named(session, 'Agent 4')
        bin_dir = self.home / '.local/bin'
        self.run_in(three, bin_dir / 'claude')  # Agents typed into the panes by hand.
        self.run_in(four, bin_dir / 'codex')
        for pane_ in (three, four):
            wait_for(lambda: next(p for p in w.panes(session) if p['pane_id'] == pane_)['pane_current_command']
                     not in ('bash', ''), what='the agent in ' + pane_)
        time.sleep(1)
        print('  commands:', [(p['@name'], p['pane_current_command']) for p in w.panes(session)], flush=True)
        result = subprocess.run([str(base.AGENT_PAIR), 'join', '--orchestrator-pane', three, '--coder-pane', four],
                                capture_output=True, text=True, timeout=30, env=self.no_screen())
        self.assertEqual(result.returncode, 0, result.stderr + result.stdout)
        pair = Path(result.stdout.strip().splitlines()[-1])
        during = {p['pane_id']: p['@name'] for p in w.panes(session, all_windows=True)}
        print('  while paired:', sorted(during.values()), flush=True)
        self.assertEqual((during[three], during[four]), ('Agent 3', 'Agent 4'))  # Joined panes keep their names.
        w.action(first, 'split-down')  # A new pane during the pair takes the next free number.
        self.assertIn('Agent 5', self.agent_names(session))
        subprocess.run([str(base.AGENT_PAIR), 'end', str(pair)], capture_output=True, timeout=30, env=self.no_screen())
        wait_for(lambda: not w.tmux('display-message', '-p', '-t', three, '#{@pair_dir}').stdout.strip(),
                 what='the pair to let go')
        names = self.agent_names(session)
        print('  after unpairing:', names, flush=True)
        self.assertEqual(names, ['Agent 1', 'Agent 2', 'Agent 3', 'Agent 4', 'Agent 5'])

    def test_4_start_claude_uses_an_idle_numbered_pane_never_a_busy_one(self):
        w = self.w
        session = w.ensure_session(self.project)
        w.tmux('resize-window', '-t', session, '-x', '300', '-y', '80')
        first, second = self.pane_named(session, 'Agent 1'), self.pane_named(session, 'Agent 2')
        self.run_in(first, 'sleep', '100000')   # Busy panes: a job runs in them.
        self.run_in(second, 'bash', '-c', 'sleep 100000')
        w.action(first, 'directory')
        w.action(first, 'split-right')
        three = self.pane_named(session, 'Agent 3')
        def idle_shell():
            # The new shell has finished its start-up files (no child left, its prompt shown), as start_agent requires;
            # checked only for 'bash', a login shell's profile subshells made start_agent pass the pane over.
            found = next(p for p in w.panes(session) if p['pane_id'] == three)
            return (found['pane_current_command'] == 'bash' and w.shell_idle(int(found['pane_pid']))
                    and w.tmux('capture-pane', '-p', '-t', three).stdout.strip())

        wait_for(idle_shell, what='Agent 3 to be an idle shell')
        before = {p['pane_id'] for p in w.panes(session)}
        w.start_agent(first, 'claude', 'new')
        wait_for(lambda: self.agent_argv(three), what='Claude in Agent 3')
        self.assertEqual({p['pane_id'] for p in w.panes(session)}, before)  # No new pane: the idle one was used.
        self.assertEqual(self.by_name(session)['Agent 3']['pane_id'], three)  # And it keeps its number.
        # No idle pane left: Start Codex makes a new one, numbered, and its agent does not renumber it.
        w.start_agent(first, 'codex', 'new')
        new = wait_for(lambda: next((p['pane_id'] for p in w.panes(session) if p['pane_id'] not in before), None),
                       what='a new pane')
        wait_for(lambda: self.agent_argv(new), what='Codex in the new pane')
        time.sleep(0.5)
        names = self.agent_names(session)
        print('  after Start Claude, Start Codex:', names, flush=True)
        self.assertEqual(names, ['Agent 1', 'Agent 2', 'Agent 3', 'Agent 4'])
        self.assertEqual(self.by_name(session)['Agent 4']['pane_id'], new)
        self.assertIsNone(self.agent_argv(first))  # The busy panes were never taken over.
        self.assertIsNone(self.agent_argv(second))

    def test_5_start_claude_in_an_old_terminal_pane_gives_it_a_number(self):
        w = self.w
        session = w.ensure_session(self.project)
        old = w.new_pane(self.pane_named(session, 'Agent 2'), 'Terminal')  # From a workspace saved before the change.
        w.tmux('respawn-pane', '-k', '-t', old, '-c', str(self.project),
               f'{w.SELF} run-agent claude new')
        wait_for(lambda: self.agent_argv(old), what='Claude in the old Terminal pane')
        self.assertEqual(w.tmux('display-message', '-p', '-t', old, '#{@name}').stdout.strip(), 'Agent 3')

    def test_6_two_agents_layout_with_agent_2_closed(self):
        w = self.w
        session = w.ensure_session(self.project)
        w.tmux('kill-pane', '-t', self.pane_named(session, 'Agent 2'))
        w.layout(self.pane_named(session, 'Agent 1'), 'two')
        self.assertEqual(self.agent_names(session), ['Agent 1', 'Agent 2'])
        w.action(self.pane_named(session, 'Agent 1'), 'split-right')
        w.tmux('kill-pane', '-t', self.pane_named(session, 'Agent 2'))
        w.layout(self.pane_named(session, 'Agent 1'), 'two')  # Two panes already (1 and 3): nothing is added.
        self.assertEqual(self.agent_names(session), ['Agent 1', 'Agent 3'])

    def test_7_a_hand_given_number_and_many_panes(self):
        w = self.w
        session = w.ensure_session(self.project)
        w.option(self.pane_named(session, 'Agent 2'), '@name', 'Agent 12')  # Renamed by hand, or from a pair.
        w.tmux('resize-window', '-t', session, '-x', '400', '-y', '120')
        for _ in range(3):
            w.action(self.pane_named(session, 'Agent 1'), 'split-down')
        self.assertEqual(self.agent_names(session), ['Agent 1', 'Agent 2', 'Agent 3', 'Agent 4', 'Agent 12'])
        # Another window of the same workspace (e.g. Resources) counts too.
        w.tmux('new-window', '-d', '-t', session)
        other = w.tmux('list-panes', '-s', '-t', session, '-F', '#{pane_id} #{window_index}').stdout.split('\n')
        extra = next(line.split()[0] for line in other if line and line.split()[1] != '0'
                     and line.split()[0] not in [p['pane_id'] for p in w.panes(session)])
        w.action(extra, 'split-right')
        self.assertIn('Agent 5', self.agent_names(session))


def load_tests(loader, tests, pattern):
    """Only these tests: the inherited test_reopen ones run in their own file."""
    return unittest.TestSuite(FailureModes(name) for name in sorted(vars(FailureModes)) if name.startswith('test_'))


if __name__ == '__main__':
    unittest.main(argv=[sys.argv[0], '-v'] + sys.argv[1:])
