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


if __name__ == '__main__':
    unittest.main(verbosity=2)
