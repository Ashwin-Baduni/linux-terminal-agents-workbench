#!/usr/bin/env python3
"""The version 4 runtime's delivery, for both shapes: a turn's prompt must carry the typed text to count as its
receipt; a turn end settles only its own turn; an event applied twice changes nothing; a delivery whose turn never
starts is uncertain, never typed again, and later mail still moves.

Run: python3 tests/relay/runtime/test_delivery.py (a staged home is made for it), in seconds."""
import unittest

import runtime_harness as h

h.stage_or_rerun()

SHAPES = ('pair', 'four')
WORKER = {'pair': 'coder', 'four': 'researcher'}


class Basics(unittest.TestCase):
    def team(self, shape, **kwargs):
        team = h.Team(self, shape, **kwargs)
        team.pair.codex_server = self.refuse
        return team

    @staticmethod
    def refuse():
        raise ConnectionRefusedError(111, 'no Codex server in a test')

    def start(self, shape):
        """A relay of the shape, every member ready, the task with the orchestrator and its turn running."""
        team = self.team(shape)
        team.ready()
        team.step()
        task = team.last('orchestrator')
        self.assertIn('Build the loader.', task)
        team.take('orchestrator')
        return team

    def test_the_briefs_go_out_then_the_task_once_everyone_is_ready(self):
        for shape in SHAPES:
            with self.subTest(shape):
                team = self.team(shape)
                team.step()
                briefs = team.new()
                self.assertEqual(len(briefs), len(team.roles))
                self.assertTrue(all('Reply READY' in text for text in briefs))
                for role in team.roles:   # each brief holds the member's token (a joined Codex is found by it)
                    self.assertIn(team.route.config['roles'][role]['token'], team.last(role))
                for role in team.roles:
                    team.take(role)
                    team.reply(role, 'READY')
                team.step()
                self.assertEqual([t for t in team.new() if 'Build the loader.' in t], [team.last('orchestrator')])
                status = team.status()
                self.assertEqual((status['protocol'], status['shape'], status['life']), (4, shape, 'running'))
                self.assertTrue(all(status[role + '_ready'] for role in team.roles))

    def test_a_request_and_its_reply_travel_once(self):
        for shape in SHAPES:
            with self.subTest(shape):
                team = self.start(shape)
                worker = WORKER[shape]
                team.reply('orchestrator', f'PAIR-REQUEST {worker}\nCount the rows. MARK-REQ')
                team.step()
                self.assertIn('MARK-REQ', team.last(worker))
                number = team.item('MARK-REQ').number
                team.take(worker, prompt_id='prompt-7')   # Claude names its prompt: the delivery is bound to it
                attempt = team.attempts(worker)[-1]
                self.assertEqual((attempt['state'], attempt['session'], attempt['turn']),
                                 ('started', team.session(worker), 'prompt-7'))
                team.reply(worker, f'PAIR-REPLY #{number}\n40 rows. MARK-ANS')
                team.step()
                self.assertIn('MARK-ANS', team.last('orchestrator'))
                self.assertEqual(team.item('MARK-REQ').state, 'answered')
                self.assertEqual(sum('MARK-REQ' in t for t in team.typed(worker)), 1)
                self.assertEqual(sum('MARK-ANS' in t for t in team.typed('orchestrator')), 1)

    def test_an_empty_prompt_never_counts_as_receipt(self):
        """The legacy runtime took an empty prompt for its message (runtime.py, prompt): no identity, no receipt."""
        for shape in SHAPES:
            with self.subTest(shape):
                team = self.start(shape)
                worker = WORKER[shape]
                team.reply('orchestrator', f'PAIR-REQUEST {worker}\nCount the rows. MARK-REQ')
                team.step()
                team.take(worker, text='')
                attempt = team.attempts(worker)[-1]
                self.assertEqual(attempt['state'], 'typed')
                team.reply(worker, 'Forty rows. MARK-PRIVATE')
                self.assertEqual(team.item('MARK-REQ').state, 'open')
                self.assertFalse(any('MARK-PRIVATE' in t for t in team.typed('orchestrator')))

    def test_an_event_read_twice_under_two_file_names_is_applied_once(self):
        for shape in SHAPES:
            with self.subTest(shape):
                team = self.start(shape)
                worker = WORKER[shape]
                team.hook('orchestrator', 'Stop', last_assistant_message=f'PAIR-REQUEST {worker}\nOne. MARK-ONE')
                team.hook('orchestrator', 'Stop', last_assistant_message=f'PAIR-REQUEST {worker}\nOne. MARK-ONE')
                team.step(2)
                self.assertEqual(len([i for i in team.state.items.values() if 'MARK-ONE' in i.body]), 1)
                self.assertEqual(sum('MARK-ONE' in t for t in team.typed(worker)), 1)
                team.take(worker)
                team.hook(worker, 'UserPromptSubmit', prompt=team.last(worker))   # the same prompt from a second hook
                team.step()
                started = [a for a in team.attempts(worker) if a['state'] == 'started']
                self.assertEqual(len(started), 1)

    def test_a_delivery_that_starts_no_turn_is_uncertain_and_later_mail_moves(self):
        for shape in SHAPES:
            with self.subTest(shape):
                team = self.start(shape)
                worker = WORKER[shape]
                team.reply('orchestrator', f'PAIR-REQUEST {worker}\nFirst. MARK-A')
                team.step()
                self.assertIn('MARK-A', team.last(worker))
                team.later(46)
                self.assertEqual(team.attempts(worker)[-1]['state'], 'uncertain')
                self.assertIn('may not have arrived', team.strip())
                team.later(60, steps=3)
                self.assertEqual(sum('MARK-A' in t for t in team.typed(worker)), 1)   # never typed again
                # The orchestrator hears of it (its own lead is the human in both shapes for the top; the worker's is it).
                told = [t for t in team.typed('orchestrator') if 'may not have arrived' in t]
                self.assertEqual(len(told), 1)
                team.take('orchestrator')
                team.reply('orchestrator', f'PAIR-REQUEST {worker}\nSecond. MARK-B')
                team.step()
                self.assertIn('MARK-B', team.last(worker))
                # A turn end with the first delivery's words but no started turn settles nothing.
                team.take(worker)
                number = team.item('MARK-B').number
                team.reply(worker, f'PAIR-REPLY #{number}\nDone. MARK-DONE-B')
                self.assertEqual(team.item('MARK-A').state, 'open')
                self.assertEqual(team.item('MARK-B').state, 'answered')


class JournalView(unittest.TestCase):
    """journal_view(folder): the journal as the live trials' checker reads it (tools/trials/evidence.py, JOURNAL)."""
    team, start, refuse = Basics.team, Basics.start, staticmethod(Basics.refuse)

    def test_items_deliveries_and_their_receipts(self):
        from wb_relay.runtime.journal import journal_view
        for shape in SHAPES:
            with self.subTest(shape):
                team = self.start(shape)
                worker = WORKER[shape]
                team.reply('orchestrator', f'PAIR-REQUEST {worker}\nCount the rows. MARK-REQ')
                team.step()
                team.take(worker)
                number = team.item('MARK-REQ').number
                team.reply(worker, f'PAIR-REPLY #{number}\n40 rows. MARK-ANS')
                team.step()
                view = journal_view(team.directory)
                self.assertEqual((view['kind'], view['limits'], view['activations']), ('v4', [], 0))
                items = {i['id']: i for i in view['items']}
                self.assertEqual((items[number]['kind'], items[number]['parent'], items[number]['state']),
                                 ('request', items[1]['id'], 'answered'))
                self.assertEqual((items[1]['kind'], items[1]['from'], items[1]['to']), ('task', 'human', 'orchestrator'))
                request = next(d for d in view['deliveries'] if 'MARK-REQ' in d['body'])
                self.assertEqual((request['from'], request['to'], request['item'], request['kind']),
                                 ('orchestrator', worker, number, 'request'))
                attempt = request['attempts'][0]
                self.assertEqual((len(request['attempts']), attempt['typed'], attempt['restart'], attempt['state']),
                                 (1, True, 0, 'settled'))
                self.assertEqual(attempt['settled_by']['role'], worker)
                self.assertIn('MARK-REQ', attempt['settled_by']['prompt'])
                answer = next(d for d in view['deliveries'] if 'MARK-ANS' in d['body'])
                self.assertEqual(answer['attempts'][0]['state'], 'typed')   # no turn of the orchestrator carried it yet

    def test_a_private_turn_settles_nothing_and_a_blank_start_activates_once(self):
        from wb_relay.runtime.journal import journal_view
        for shape in SHAPES:
            with self.subTest(shape):
                team = self.team(shape, task='')
                team.ready()
                team.step()
                self.assertIn('The relay is ready', team.last('orchestrator'))
                team.take('orchestrator')
                team.reply('orchestrator', 'PAIR-NOTHING')
                team.take('orchestrator', text='A private question MARK-SECRET: what colour is the sky?')
                team.reply('orchestrator', 'Blue.')
                view = journal_view(team.directory)
                self.assertEqual(view['activations'], 1)
                self.assertFalse(any('MARK-SECRET' in str((a.get('settled_by') or {}).get('prompt'))
                                     for d in view['deliveries'] for a in d['attempts']))
                self.assertEqual(view['mail'], [])


if __name__ == '__main__':
    unittest.main(verbosity=2)
