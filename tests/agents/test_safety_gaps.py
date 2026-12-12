#!/usr/bin/env python3
"""The two safety gaps of the shared relay runtime, and nothing else (2026-12-10; found by Codex's review of the
four-agent redesign): a hook event was archived before it was applied, and a control (a click in the menu) was
removed before it was applied, so a crash or an error between the two lost it without a trace.

These tests drive the real Relay.take_events and Relay.control of the staged agent-pair with a stand-in for
everything around them. Run (under a second): tests/run.py relay, or this file directly."""
import inspect
import json
import os
import shutil
import sys
import tempfile
import time
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import support  # noqa: E402
from relay.legacy_split import relay_loader  # noqa: E402

HOME = support.home()   # the staged home, never the real one
PAIR = Path(os.environ.get('AGENT_PAIR_UNDER_TEST', HOME / '.local/bin/agent-pair'))


def load_pair():
    return relay_loader.load(PAIR, 'agent_pair_safety')


class Died(BaseException):
    """The relay process dying in the middle of a step (a power cut, the out-of-memory killer): nothing catches it."""


class Policy:
    OWN_CONTROLS = frozenset({'answer'})

    def __init__(self):
        self.controls, self.fail = [], None

    def control(self, command, data):
        if self.fail:
            failure, self.fail = self.fail, None
            raise failure
        self.controls.append((command, data.get('text')))


class Gaps(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.pair = load_pair()
        cls.told = []
        cls.pair.notify = lambda title, text='': cls.told.append((title, text))  # No desktop notifications from a test.

    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix='agent-pair-gaps-'))
        self.addCleanup(shutil.rmtree, self.tmp, ignore_errors=True)
        self.events, self.done = self.tmp / 'events', self.tmp / 'events' / 'done'
        self.done.mkdir(parents=True)
        (self.tmp / 'control').mkdir()
        self.relay = self.pair.Relay.__new__(self.pair.Relay)   # The real methods, nothing of a running relay.
        self.said, self.handled, self.fail = [], [], None
        self.relay.dir, self.relay.config, self.relay.event_id = self.tmp, {'id': 'r1'}, None
        self.relay.status = {'mode': 'running', 'reason': ''}
        self.relay.policy = Policy()
        self.relay.say = lambda text, tone='', detail='', message='', for_you=False: self.said.append((text, tone, detail))
        self.relay.handle = self.handle
        self.relay.resume = lambda: self.relay.status.update(mode='running')
        self.told.clear()

    def handle(self, event):
        if self.fail:
            failure, self.fail = self.fail, None
            raise failure
        self.handled.append((event['event_id'], event.get('last_assistant_message')))

    def event(self, name, **data):
        path = self.events / name
        path.write_text(json.dumps({'role': 'coder', 'hook_event_name': 'Stop', **data}))
        return path

    def click(self, name, command, **data):
        path = self.tmp / 'control' / name
        path.write_text(json.dumps({'command': command, **data}))
        return path

    def names(self, folder):
        return sorted(p.name for p in folder.glob('*.json')) if folder.is_dir() else []

    # --- gap 1: a hook event -----------------------------------------------------------------------------------------
    def test_an_event_is_archived_only_after_it_was_applied(self):
        self.event('1-coder.json', last_assistant_message='the report')
        self.relay.take_events(self.events, self.done)
        self.assertEqual(self.handled, [('1-coder.json', 'the report')])
        self.assertEqual((self.names(self.events), self.names(self.done)), ([], ['1-coder.json']))

    def test_a_crash_between_reading_and_applying_does_not_lose_the_event(self):
        self.event('1-coder.json', last_assistant_message='the report')
        self.fail = Died()
        with self.assertRaises(Died):
            self.relay.take_events(self.events, self.done)
        # Before the fix the file was already in done/ here: filed as applied, though nothing had applied it.
        self.assertEqual((self.names(self.events), self.names(self.done)), (['1-coder.json'], []))
        self.assertEqual(self.handled, [])
        self.relay.take_events(self.events, self.done)   # The same relay folder, read again: it is applied, once.
        self.assertEqual(self.handled, [('1-coder.json', 'the report')])
        self.assertEqual((self.names(self.events), self.names(self.done)), ([], ['1-coder.json']))

    def test_an_event_whose_handling_fails_is_set_aside_said_and_never_applied_twice(self):
        self.event('1-coder.json', last_assistant_message='breaks')
        self.event('2-coder.json', last_assistant_message='fine')
        self.fail = ValueError('boom')
        with self.assertRaises(ValueError):   # The relay's loop catches it, says "Relay error" and carries on.
            self.relay.take_events(self.events, self.done)
        self.assertEqual(self.names(self.events / 'failed'), ['1-coder.json'])
        self.assertEqual(self.names(self.done), [])                       # Not filed as applied.
        self.assertEqual(len(self.said), 1)
        self.assertIn('An event from the coder (Stop) could not be applied and was set aside', self.said[0][0])
        self.assertIn('ValueError: boom', self.said[0][2])
        self.assertIn('events/failed/1-coder.json', self.said[0][2])
        self.assertEqual(len(self.told), 1)                               # And a notification.
        self.relay.take_events(self.events, self.done)                    # The next step: the rest goes on,
        self.assertEqual(self.handled, [('2-coder.json', 'fine')])        # and the failed one is not tried again.
        self.assertEqual(self.names(self.done), ['2-coder.json'])

    def test_an_event_that_cannot_be_read_waits_then_is_set_aside_instead_of_filed_as_applied(self):
        path = self.events / '1-coder.json'
        path.write_text('')                                               # As a power cut leaves a file just written.
        self.relay.take_events(self.events, self.done)
        self.assertEqual((self.names(self.events), self.names(self.done), self.said), (['1-coder.json'], [], []))
        old = time.time() - 60
        os.utime(path, (old, old))
        self.relay.take_events(self.events, self.done)
        self.assertEqual((self.names(self.events), self.names(self.done)), ([], []))
        self.assertEqual(self.names(self.events / 'failed'), ['1-coder.json'])
        self.assertIn('could not be read', self.said[0][2])
        self.assertEqual(self.handled, [])

    # --- gap 2: a control (a click in the menu) ----------------------------------------------------------------------
    def test_a_control_is_removed_only_after_it_was_applied(self):
        self.click('1.json', 'pause')
        self.relay.control()
        self.assertEqual((self.relay.status['mode'], self.names(self.tmp / 'control')), ('paused', []))

    def test_a_crash_between_reading_and_applying_does_not_lose_the_click(self):
        self.click('1.json', 'answer', text='Use the December sample.')
        self.relay.policy.fail = Died()
        with self.assertRaises(Died):
            self.relay.control()
        # Before the fix the file was already gone here, and the answer with it.
        self.assertEqual(self.names(self.tmp / 'control'), ['1.json'])
        self.relay.control()
        self.assertEqual(self.relay.policy.controls, [('answer', 'Use the December sample.')])
        self.assertEqual(self.names(self.tmp / 'control'), [])
        self.relay.control()
        self.assertEqual(len(self.relay.policy.controls), 1)              # Once.

    def test_a_control_whose_handling_fails_is_set_aside_and_you_are_told_which_click(self):
        self.click('1.json', 'answer', text='Use the December sample.')
        self.click('2.json', 'pause')
        self.relay.policy.fail = RuntimeError('journal is broken')
        with self.assertRaises(RuntimeError):
            self.relay.control()
        self.assertEqual(self.names(self.tmp / 'control' / 'failed'), ['1.json'])
        self.assertIn('Your "answer" could not be applied and was set aside', self.said[0][0])
        self.assertIn('RuntimeError: journal is broken', self.said[0][2])
        self.assertEqual(len(self.told), 1)
        self.assertEqual(json.loads((self.tmp / 'control' / 'failed' / '1.json').read_text())['text'], 'Use the December sample.')
        self.relay.control()                                              # The next step: the other click still works.
        self.assertEqual((self.relay.status['mode'], self.names(self.tmp / 'control')), ('paused', []))
        self.assertEqual(self.relay.policy.controls, [])                  # The failed one is not applied behind your back.

    def test_a_control_that_cannot_be_read_waits_then_is_set_aside(self):
        path = self.tmp / 'control' / '1.json'
        path.write_text('{"command":')
        self.relay.control()
        self.assertEqual(self.names(self.tmp / 'control'), ['1.json'])
        old = time.time() - 60
        os.utime(path, (old, old))
        self.relay.control()
        self.assertEqual((self.names(self.tmp / 'control'), self.names(self.tmp / 'control' / 'failed')), ([], ['1.json']))

    # --- the four-agent journal: the same input read twice is applied once -------------------------------------------
    def test_with_four_agents_an_input_read_again_after_a_crash_is_applied_once(self):
        """The crash can also come after the journal saved the effect and before the file was archived or removed.
        Then the file is read again, and the journal knows its name."""
        sys.path.insert(0, str(HOME / '.local/share/agent-pair/v3'))
        import policy
        clock = [1_800_000_000.0]
        relay = policy.Relay4(':memory:', now=lambda: clock[0])
        relay.setup({}, task='A task.')
        for role in policy.ROLES:
            relay.agent_ready(role)
        task = relay.next_message('orchestrator')
        relay.mark(task['id'], 'started')
        first = relay.turn_ended('1700-orchestrator.json', 'orchestrator', 'relay', 'PAIR-ASK\nWhich sample?', answering=task['id'])
        again = relay.turn_ended('1700-orchestrator.json', 'orchestrator', 'relay', 'PAIR-ASK\nWhich sample?', answering=task['id'])
        self.assertEqual((first[0]['what'], again[0]['why']), ('question', policy.DUPLICATE))
        self.assertEqual(len(relay.questions()), 1)
        self.assertEqual(relay.human_answered('control:1701.json', 'The December one.'), 'orchestrator')
        self.assertEqual(relay.human_answered('control:1701.json', 'The December one.'), policy.DUPLICATE)
        answers = relay.rows("SELECT * FROM messages WHERE kind = 'answer'")
        self.assertEqual(len(answers), 1)                                 # The answer is typed to the agent once.

    # --- reopening: what was still waiting is kept apart and reported ------------------------------------------------
    def test_reopening_keeps_unapplied_input_apart_and_says_which_click_never_took(self):
        # The code of revive() (which files the inputs) and of the runtime (which reports them), wherever each is.
        source = inspect.getsource(self.pair.revive) + inspect.getsource(self.pair.Relay)
        self.assertIn("path.replace(events / 'unapplied' / path.name)", source)
        self.assertIn("path.replace(directory / 'control' / 'unapplied' / path.name)", source)
        self.assertNotIn("for path in (directory / 'control').glob('*.json'):\n        path.unlink(missing_ok=True)", source)
        self.assertIn('When the relay stopped, some input had not been applied', source)


if __name__ == '__main__':
    unittest.main(verbosity=2)
