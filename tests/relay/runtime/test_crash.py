#!/usr/bin/env python3
"""The version 4 journal's crash boundaries and reopening, for both shapes (amendment item 5).

A crash before a delivery's intent is saved leaves the mail waiting, and it is typed once after the reopen. A crash
after the intent (just before or just after the paste) leaves it uncertain: never typed again, its lead told, later
mail still moving. A reopen after the Workspace closed ends every open turn, holds everything until Resume, and a turn
end from before the reopen settles nothing. Each is checked on the next event, not only by reading the state back.

Run: python3 tests/relay/runtime/test_crash.py (a staged home is made for it), in seconds."""
import json
import unittest

import runtime_harness as h

h.stage_or_rerun()

SHAPES = ('pair', 'four')
WORKER = {'pair': 'coder', 'four': 'researcher'}


class Died(BaseException):
    """The relay process dying in the middle of a step: nothing in it catches this."""


class Crashes(unittest.TestCase):
    def setUp(self):
        self.pair = h.load()

    def team(self, shape, **kwargs):
        team = h.Team(self, shape, pair=self.pair, **kwargs)
        team.pair.codex_server = self.refuse
        return team

    @staticmethod
    def refuse():
        raise ConnectionRefusedError(111, 'no Codex server in a test')

    def running(self, shape):
        team = self.team(shape)
        team.ready()
        team.step()
        team.take('orchestrator')
        return team

    def reopen(self, team, revived=False):
        team.close()
        team.open(revived=revived)
        team.pair.codex_server = self.refuse

    def request(self, team, worker, marker):
        team.hook('orchestrator', 'Stop', last_assistant_message=f'PAIR-REQUEST {worker}\nCount the rows. {marker}')

    def test_one_event_applied_twice_is_applied_once(self):
        """The same event file read again after a crash between applying it and filing it as done."""
        for shape in SHAPES:
            with self.subTest(shape):
                team = self.running(shape)
                worker = WORKER[shape]
                self.request(team, worker, 'MARK-ONCE')
                path = sorted((team.directory / 'events').glob('*.json'))[-1]
                saved = path.read_text()
                team.step()
                path.write_text(saved)   # the file is back, as if the archive never happened
                team.step(2)
                self.assertEqual(len([i for i in team.state.items.values() if 'MARK-ONCE' in i.body]), 1)
                self.assertEqual(sum('MARK-ONCE' in t for t in team.typed(worker)), 1)

    def test_a_draft_resend_read_twice_is_applied_once(self):
        """The reply that resends a held draft, its event file back after a crash between applying it and filing it:
        the draft is resent once, its words typed once, and nothing typed or stored before changes (review 3 of the
        v4.0.4 plan; decision: relay-texts-v4-0-4)."""
        for shape in SHAPES:
            with self.subTest(shape):
                team = self.running(shape)
                worker = WORKER[shape]
                self.request(team, worker, 'MARK-ASK')
                team.step(2)
                team.take(worker)
                team.reply(worker, 'PAIR-FYI orchestrator #999\nThe table has 40 rows. MARK-HELD')
                team.step()
                team.take(worker)                                   # the note on draft D1
                self.assertEqual([d.state for d in team.state.drafts.values()], ['open'])
                before = {key: dict(a) for key, a in team.route.attempts.items()}
                team.hook(worker, 'Stop', last_assistant_message='PAIR-DRAFT D1\n---\nPAIR-FYI orchestrator\n'
                                                                 'The table has 40 rows. MARK-FIX')
                path = sorted((team.directory / 'events').glob('*.json'))[-1]
                saved = path.read_text()
                team.step()
                path.write_text(saved)
                team.step(3)
                self.assertEqual([d.state for d in team.state.drafts.values()], ['resent'])
                self.assertEqual(len([m for m in team.state.messages.values() if 'MARK-FIX' in m.body]), 1)
                self.assertEqual(sum('MARK-FIX' in t for t in team.typed('orchestrator')), 1)
                self.assertFalse([t for t in team.typed('orchestrator') if 'MARK-HELD' in t])
                for key, attempt in before.items():                 # an earlier receipt keeps its digest and text
                    self.assertEqual((team.route.attempts[key]['digest'], team.route.attempts[key]['text']),
                                     (attempt['digest'], attempt['text']))

    def test_a_revision_the_program_does_not_run_or_a_journal_that_disagrees_is_refused_before_any_write(self):
        """Revision 2 of version 4's rules (decision: relay-finish-v4-0-6): a config naming another revision is refused
        as an unknown protocol is; a config and a journal that disagree are refused, and the journal stays as it was."""
        from wb_relay import dispatch
        from wb_relay.protocol import ProtocolError
        for shape in SHAPES:
            with self.subTest(shape):
                for rules in (10, '2', 0):         # revision 9 is known since v4.4.2 (decision: rules-revision-9)
                    with self.assertRaises(dispatch.UnknownProtocol):
                        dispatch.policy_for({'shape': shape, 'protocol': 4, 'v4_rules': rules})
                for rules in (None, 1, 2, 3, 4, 5, 6, 7, 8, 9):
                    self.assertEqual(dispatch.policy_for({'shape': shape, 'protocol': 4, 'v4_rules': rules}).__name__,
                                     'Route4')
                team = self.running(shape)
                self.assertEqual(team.state.rules, 2)
                journal = team.directory / 'journal-v4.db'
                team.close()
                before = journal.read_bytes()
                path = team.directory / 'config.json'
                config = json.loads(path.read_text())
                path.write_text(json.dumps({**config, 'v4_rules': 1}))
                with self.assertRaises(ProtocolError):
                    team.open()
                self.assertEqual(journal.read_bytes(), before)

    def test_a_note_and_done_read_twice_are_applied_once(self):
        """One reply with a note and PAIR-DONE, its event file back after a crash: one note, one summary, one end."""
        for shape in SHAPES:
            with self.subTest(shape):
                team = self.running(shape)
                team.hook('orchestrator', 'Stop', last_assistant_message='PAIR-NOTE\nFor you. MARK-NOTE\n---\n'
                                                                         'PAIR-DONE\nAll of it is checked. MARK-END')
                path = sorted((team.directory / 'events').glob('*.json'))[-1]
                saved = path.read_text()
                team.step()
                path.write_text(saved)
                team.step(2)
                notes = [(kind, text) for _, _, kind, text in team.state.notes if kind in ('note', 'summary')]
                self.assertEqual(notes, [('note', 'For you. MARK-NOTE'), ('summary', 'All of it is checked. MARK-END')])
                self.assertEqual((team.state.life, team.state.end_reason), ('stopped', 'done'))
                self.assertEqual((team.directory / 'notes.md').read_text().count('MARK-NOTE'), 1)

    def test_a_crash_before_the_intent_leaves_the_mail_waiting(self):
        for shape in SHAPES:
            with self.subTest(shape):
                team = self.running(shape)
                worker = WORKER[shape]
                team.busy.add(worker)
                self.request(team, worker, 'MARK-EARLY')
                team.step()
                team.busy.clear()
                chosen = team.route.v4.next_delivery

                def dies(*args, **kwargs):
                    chosen(*args, **kwargs)
                    raise Died()
                team.route.v4.next_delivery = dies
                with self.assertRaises(Died):
                    team.step()
                self.reopen(team)
                self.assertEqual([a for a in team.attempts(worker) if a['state'] == 'intent'], [])
                team.step()
                self.assertEqual(sum('MARK-EARLY' in t for t in team.typed(worker)), 1)
                team.take(worker)   # the next event: the delivery is received and its reply moves
                number = team.item('MARK-EARLY').number
                team.reply(worker, f'PAIR-REPLY #{number}\nForty. MARK-EARLY-ANS')
                team.step()
                self.assertIn('MARK-EARLY-ANS', team.last('orchestrator'))

    def test_a_crash_just_before_or_just_after_the_paste_leaves_the_delivery_uncertain(self):
        for shape in SHAPES:
            for pasted in (False, True):
                with self.subTest(shape=shape, pasted=pasted):
                    team = self.running(shape)
                    worker = WORKER[shape]
                    send = team.relay.send

                    def dies(role, text, send=send, pasted=pasted):
                        if pasted:
                            send(role, text)
                        raise Died()
                    team.relay.send = dies
                    self.request(team, worker, 'MARK-MID')
                    with self.assertRaises(Died):
                        team.step()
                    self.reopen(team)
                    team.step()
                    attempt = team.attempts(worker)[-1]
                    self.assertEqual(attempt['state'], 'uncertain')
                    self.assertEqual(sum('MARK-MID' in t for t in team.typed(worker)), 1 if pasted else 0)
                    team.later(60, steps=3)
                    self.assertEqual(sum('MARK-MID' in t for t in team.typed(worker)), 1 if pasted else 0)   # never retyped
                    told = [t for t in team.typed('orchestrator') if 'may not have arrived' in t]
                    self.assertEqual(len(told), 1)
                    # The next event: later mail still moves, and the uncertain one is settled by nothing.
                    team.take('orchestrator')
                    team.reply('orchestrator', f'PAIR-REQUEST {worker}\nAgain, fresh. MARK-NEXT')
                    team.step()
                    self.assertIn('MARK-NEXT', team.last(worker))
                    team.take(worker)
                    team.reply(worker, f'PAIR-REPLY #{team.item("MARK-NEXT").number}\nDone.')
                    self.assertEqual((team.item('MARK-MID').state, team.item('MARK-NEXT').state), ('open', 'answered'))

    def test_a_reopen_holds_everything_and_a_stale_turn_end_settles_nothing(self):
        for shape in SHAPES:
            with self.subTest(shape):
                team = self.running(shape)
                worker = WORKER[shape]
                self.request(team, worker, 'MARK-OPEN')
                team.step(2)
                team.take(worker)   # the worker's relay turn runs when the window closes
                team.step()
                self.reopen(team, revived=True)
                team.new()
                team.step()
                self.assertEqual(team.route.rec['turns'], {})
                self.assertEqual(team.state.life, 'paused')
                # The old agent's turn end, stamped before the reopen, arrives late.
                team.pair.write_event(team.directory, worker, {
                    'hook_event_name': 'Stop', 'session_id': team.session(worker),
                    'last_assistant_message': f'PAIR-REPLY #{team.item("MARK-OPEN").number}\nForty. MARK-STALE'})
                path = sorted((team.directory / 'events').glob('*.json'))[-1]
                data = json.loads(path.read_text())
                data['time'] = team.route.rec['restored'] - 5
                path.write_text(json.dumps(data))
                team.later(60, steps=3)
                self.assertEqual(team.item('MARK-OPEN').state, 'open')
                self.assertFalse(any('MARK-STALE' in t for t in team.typed('orchestrator')))
                self.assertEqual(team.new(), [])   # nothing typed while held
                team.relay.apply_control('resume', {})
                team.step()
                self.assertEqual(team.status()['mode'], 'running')
                self.assertEqual(team.state.life, 'running')

    def test_the_state_reads_back_the_same_and_acts_the_same(self):
        for shape in SHAPES:
            with self.subTest(shape):
                team = self.running(shape)
                worker = WORKER[shape]
                self.request(team, worker, 'MARK-RT')
                team.step(2)
                before = team.route.encoded()
                self.reopen(team)
                self.assertEqual(team.route.encoded(), before)
                team.take(worker)
                team.reply(worker, f'PAIR-REPLY #{team.item("MARK-RT").number}\nForty. MARK-RT-ANS')
                team.step()
                self.assertIn('MARK-RT-ANS', team.last('orchestrator'))

    def test_a_second_relay_process_cannot_open_the_journal(self):
        team = self.running('pair')
        from wb_relay.runtime.journal import Busy, Journal
        with self.assertRaises(Busy):
            Journal(team.directory, 'x')


if __name__ == '__main__':
    unittest.main(verbosity=2)
