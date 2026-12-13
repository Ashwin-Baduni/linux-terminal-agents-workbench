#!/usr/bin/env python3
"""PAIR-NOW under version 4, for both shapes (amendment item 6).

An urgent message is handed into a running turn only when that turn is positively the relay's: its prompt was the
delivery that started it, typed once, and the provider names the turn (a prompt or turn id) so a tool hook can prove it
belongs to it. Only a tool hook of that turn claims it, never a heartbeat; it hands the text over and only then marks
it read. Taken back unread when the turn ends, or when a private turn starts first, it goes first in the next
delivery; claimed with no read mark (the hook stopped between the two), it is uncertain and never typed again. In a
turn that is not the relay's, or one no id names, it waits for the next safe delivery.

Run: python3 tests/relay/runtime/test_urgent.py (a staged home is made for it), in seconds."""
import json
import unittest

import runtime_harness as h

h.stage_or_rerun()

SHAPES = ('pair', 'four')
WORKER = {'pair': 'coder', 'four': 'researcher'}
NOTICE = '<task-notification>A background job finished.</task-notification>'


class Urgent(unittest.TestCase):
    def setUp(self):
        self.pair = h.load()

    def team(self, shape):
        team = h.Team(self, shape, pair=self.pair)
        team.pair.codex_server = self.refuse
        return team

    @staticmethod
    def refuse():
        raise ConnectionRefusedError(111, 'no Codex server in a test')

    def urgent_sent(self, shape, human=False, named=True):
        """The worker's turn runs (the relay's, or the human's; its prompt named prompt-1 unless named is False), and the
        orchestrator sends it PAIR-NOW."""
        team = self.team(shape)
        team.ready()
        team.step()
        team.take('orchestrator')
        worker = WORKER[shape]
        team.reply('orchestrator', f'PAIR-REQUEST {worker}\nImport the rows. MARK-REQ')
        team.step()
        named_turn = {'prompt_id': 'prompt-1'} if named else {}
        team.take(worker, text='Look at the logs first.' if human else None, **named_turn)
        team.take('orchestrator', text=NOTICE)
        team.reply('orchestrator', f'PAIR-NOW {worker}\nStop the import: the source is wrong. MARK-NOW')
        team.step()
        return team, worker

    @staticmethod
    def tool(team, worker, prompt='prompt-1', **fields):
        """A tool hook's event of the worker's turn named prompt."""
        return {'session_id': team.session(worker), 'prompt_id': prompt, **fields}

    def files(self, team, worker):
        folder = team.directory / 'urgent' / worker
        return sorted(p.name for p in folder.iterdir()) if folder.is_dir() else []

    def test_read_in_the_running_relay_turn(self):
        for shape in SHAPES:
            with self.subTest(shape):
                team, worker = self.urgent_sent(shape)
                offered = self.files(team, worker)
                self.assertEqual(sorted(name.split('.')[-1] for name in offered), ['json', 'md'])   # bound to its turn
                said = []
                team.pair.print = lambda *args, **kwargs: said.append(
                    (args[0], sorted(p.name for p in (team.directory / 'events').glob('*.json'))))
                team.pair.hand_urgent(team.directory, worker, 'PreToolUse', self.tool(team, worker))
                team.pair.print = lambda *args, **kwargs: None
                self.assertIn('MARK-NOW', json.loads(said[0][0])['hookSpecificOutput']['additionalContext'])
                self.assertEqual(said[0][1], [])   # handed over before the read mark was written
                team.step()
                urgent = [a for a in team.attempts(worker) if a['kind'] == 'urgent']
                self.assertEqual(urgent[-1]['state'], 'answered')
                team.reply(worker, f'PAIR-REPLY #{team.item("MARK-REQ").number}\nStopped. MARK-ANS')
                team.step(3)
                self.assertFalse(any('MARK-NOW' in t for t in team.typed(worker)))   # never typed as well
                self.assertTrue(any('MARK-ANS' in t for t in team.typed('orchestrator')))

    def test_taken_back_unread_it_goes_first_in_the_next_delivery(self):
        for shape in SHAPES:
            with self.subTest(shape):
                team, worker = self.urgent_sent(shape)
                team.reply(worker, f'PAIR-REPLY #{team.item("MARK-REQ").number}\nImported. MARK-ANS')
                team.step(2)
                self.assertTrue(any(name.endswith('.withdrawn') for name in self.files(team, worker)))
                self.assertEqual(sum('MARK-NOW' in t for t in team.typed(worker)), 1)
                self.assertIn('MARK-NOW', team.last(worker))

    def test_claimed_with_no_read_mark_it_is_uncertain_and_never_typed(self):
        for shape in SHAPES:
            with self.subTest(shape):
                team, worker = self.urgent_sent(shape)
                offer = next(name for name in self.files(team, worker) if name.endswith('.md'))
                path = team.directory / 'urgent' / worker / offer
                path.rename(path.with_suffix('.read'))   # a hook that claimed it and stopped before its mark
                team.reply(worker, f'PAIR-REPLY #{team.item("MARK-REQ").number}\nImported.')
                team.later(60, steps=3)
                urgent = [a for a in team.attempts(worker) if a['kind'] == 'urgent']
                self.assertEqual(urgent[-1]['state'], 'uncertain')
                self.assertFalse(any('MARK-NOW' in t for t in team.typed(worker)))

    def test_in_a_turn_that_is_not_the_relays_it_waits_for_the_next_delivery(self):
        for shape in SHAPES:
            with self.subTest(shape):
                team, worker = self.urgent_sent(shape, human=True)
                self.assertEqual(self.files(team, worker), [])
                team.reply(worker, 'The logs look fine.')
                team.step(2)
                self.assertEqual(sum('MARK-NOW' in t for t in team.typed(worker)), 1)


class Bound(unittest.TestCase):
    """The offer is bound to its turn (blocker 5 of the v3.0.6 review)."""
    setUp, team, urgent_sent, files = Urgent.setUp, Urgent.team, Urgent.urgent_sent, Urgent.files
    refuse, tool = staticmethod(Urgent.refuse), staticmethod(Urgent.tool)

    def offered(self, team, worker):
        return [name for name in self.files(team, worker) if name.endswith('.md')]

    def test_a_heartbeat_before_a_real_tool_result_claims_nothing(self):
        for shape in SHAPES:
            with self.subTest(shape):
                team, worker = self.urgent_sent(shape)
                said = []
                team.pair.print = lambda *args, **kwargs: said.append(args[0])
                team.pair.hand_urgent(team.directory, worker, 'PostToolUse', self.tool(team, worker, heartbeat=True))
                self.assertEqual((said, len(self.offered(team, worker))), ([], 1))
                team.pair.hand_urgent(team.directory, worker, 'PostToolUse', self.tool(team, worker))
                team.pair.print = lambda *args, **kwargs: None
                self.assertIn('MARK-NOW', said[0])
                team.step()
                self.assertEqual([a for a in team.attempts(worker) if a['kind'] == 'urgent'][-1]['state'], 'answered')

    def test_a_private_turn_that_starts_before_the_offer_is_withdrawn_cannot_claim_it(self):
        for shape in SHAPES:
            with self.subTest(shape):
                team, worker = self.urgent_sent(shape)
                team.hook(worker, 'UserPromptSubmit', prompt='Wait, look at the logs.', prompt_id='prompt-2')
                said = []
                team.pair.print = lambda *args, **kwargs: said.append(args[0])
                team.pair.hand_urgent(team.directory, worker, 'PreToolUse', self.tool(team, worker, 'prompt-2'))
                team.pair.print = lambda *args, **kwargs: None
                self.assertEqual((said, len(self.offered(team, worker))), ([], 1))
                team.step()                                       # the private turn: the offer comes back unread
                self.assertEqual(self.offered(team, worker), [])
                team.reply(worker, 'The logs are clean.', prompt_id='prompt-2')
                team.later(61, steps=2)
                self.assertEqual(sum('MARK-NOW' in t for t in team.typed(worker)), 1)

    def test_a_turn_no_id_names_gets_no_offer(self):
        for shape in SHAPES:
            with self.subTest(shape):
                team, worker = self.urgent_sent(shape, named=False)
                self.assertEqual(self.files(team, worker), [])
                team.reply(worker, f'PAIR-REPLY #{team.item("MARK-REQ").number}\nImported.')
                team.step(2)
                self.assertEqual(sum('MARK-NOW' in t for t in team.typed(worker)), 1)


if __name__ == '__main__':
    unittest.main(verbosity=2)
