#!/usr/bin/env python3
"""The question banner as the version 4 relay drives it, for the pair, the three and the four (decision:
the-question-banner): which question is offered, when it is withdrawn, what a click starts and what the status
publishes. The banner sender is a stand-in on two pipes of the test's own, so nothing reaches a bus or a screen; the
sender itself is tested in test_banner_helper.py.
Run: tests/run.py relay-runtime, or this file (a staged home is made for it)."""
import importlib.util
import json
import os
import re
from pathlib import Path
import shutil
import sys
import tempfile
import unittest
from unittest import mock

import runtime_harness as h

HOME = h.stage_or_rerun()

SHAPES = ('pair', 'three', 'four')
QUESTION = 'Should archived rows count as well?'
BLOCKER = 'Which database holds the totals?'


class StandIn:
    """The sender's two ends: what the relay told it, and what the test has it say."""

    def __init__(self):
        read_in, write_in = os.pipe()
        read_out, write_out = os.pipe()
        self.stdin, self.stdout = os.fdopen(write_in, 'wb', 0), os.fdopen(read_out, 'rb', 0)
        self.heard_at, self.says_at = read_in, write_out
        os.set_blocking(read_in, False)
        self.buffer, self.ended, self.waited = b'', False, False

    def told(self):
        """The messages since the last call."""
        try:
            while True:
                chunk = os.read(self.heard_at, 65536)
                if not chunk:
                    self.ended = True
                    break
                self.buffer += chunk
        except BlockingIOError:
            pass
        *lines, self.buffer = self.buffer.split(b'\n')
        return [json.loads(line) for line in lines]

    def say(self, event, **fields):
        os.write(self.says_at, (json.dumps({'ev': event, **fields}) + '\n').encode())

    def die(self):
        os.close(self.says_at)

    def wait(self, timeout=None):
        self.waited = True

    def poll(self):
        return None


class Child:
    def poll(self):
        return 0


class Bannered(unittest.TestCase):
    def setUp(self):
        self.senders, self.started_boxes = [], []
        patch = mock.patch.dict(os.environ, {'AGENT_PAIR_QUESTION': 'banner', 'AGENT_PAIR_BANNER': 'stand-in',
                                             'XDG_ACTIVATION_TOKEN': 'an-old-one'})
        patch.start()
        self.addCleanup(patch.stop)

    def team(self, shape):
        """A relay under today's rules, its top's first child holding request #1."""
        team = h.Team(self, shape, rules=5)
        system = sys.modules['wb_relay.system']
        before = system.banner_process, system.spawn
        self.addCleanup(lambda: (setattr(system, 'banner_process', before[0]), setattr(system, 'spawn', before[1])))

        def process(command, errors=None):
            self.senders.append(StandIn())
            return self.senders[-1]

        def spawn(args, env=None):
            self.started_boxes.append(([str(a) for a in args], env))
            return Child()
        system.banner_process, system.spawn = process, spawn
        team.ready()
        team.top, team.worker = team.roles[0], team.route.v4.topo.children(team.roles[0])[0]
        team.take(team.top)
        team.reply(team.top, f'PAIR-REQUEST {team.worker}\nRun the export. MARK-R\n---\nPAIR-WAIT #1 240m')
        team.number = team.item('MARK-R').number
        team.take(team.worker)
        return team

    def ask(self, team, *texts, tell_top=False):
        """The worker's reply: its questions, its wait, and with tell_top a line that gives the top a turn."""
        parts = [f'PAIR-ASK\n{text}' for text in texts or (QUESTION,)]
        if tell_top:
            parts.append(f'PAIR-FYI {team.top}\nStill at it.')
        team.reply(team.worker, '\n---\n'.join(parts + [f'PAIR-WAIT #{team.number} 240m']))
        team.step(2)

    def block(self, team, text=BLOCKER):
        """The top cannot go on: in the turn the worker's line gave it (ask(..., tell_top=True))."""
        team.take(team.top)
        team.reply(team.top, f'PAIR-STUCK\n{text}')
        team.step()

    def told(self):
        return self.senders[-1].told() if self.senders else []

    def test_a_question_shows_one_banner_without_its_words_and_no_notice(self):
        for shape in SHAPES:
            with self.subTest(shape):
                self.senders.clear()
                team = self.team(shape)
                self.ask(team)
                told = self.told()
                self.assertEqual([(m['op'], m['key']) for m in told], [('show', 1)])
                self.assertEqual(told[0]['title'], f'Agent relay — the {team.worker} asks you')
                self.assertEqual(told[0]['body'], 'Q1. Answer shows the question.')
                self.assertNotIn('archived', json.dumps(told))
                self.assertFalse([t for t, _ in team.notified if 'question' in t], team.notified)
                status = team.status()
                self.assertEqual((status['relay_id'], status['capabilities']),
                                 (json.loads((team.directory / 'config.json').read_text())['id'], ['watched-questions']))
                team.step(3)
                self.assertEqual(self.told(), [])   # a tick brings nothing again

    def test_a_blocking_question_takes_the_banner_from_an_ordinary_one(self):
        for shape in SHAPES:
            with self.subTest(shape):
                self.senders.clear()
                team = self.team(shape)
                self.ask(team, tell_top=True)
                self.told()
                self.block(team)
                told = self.told()
                self.assertEqual([(m['op'], m['key']) for m in told], [('close', 1), ('show', 2)])
                self.assertEqual(told[1]['title'], f'Agent relay — the {team.top} needs you')
                self.assertEqual(told[1]['body'], 'Q2 and 1 more. Answer shows the question.')
                team.route.control('answer', {'text': 'the second one', 'question': 2, 'expect': 'open'})
                team.step()
                self.assertEqual([(m['op'], m['key']) for m in self.told()], [('close', 2), ('show', 1)])

    def test_the_count_on_the_banner_follows_the_other_questions(self):
        team = self.team('pair')
        self.ask(team, QUESTION, 'And the drafts too?')
        self.told()
        team.route.control('answer', {'text': 'no', 'question': 2, 'expect': 'open'})
        team.step()
        told = self.told()
        self.assertEqual([(m['op'], m['key'], m['body']) for m in told],
                         [('show', 1, 'Q1. Answer shows the question.')])

    def test_an_answered_question_loses_its_banner_and_the_next_is_offered(self):
        team = self.team('pair')
        self.ask(team, QUESTION, 'And the drafts too?')
        told = self.told()
        self.assertEqual([(m['op'], m['key']) for m in told], [('show', 1)])   # the oldest
        self.assertEqual(told[0]['body'], 'Q1 and 1 more. Answer shows the question.')
        team.route.control('answer', {'text': 'yes', 'question': 1, 'expect': 'open'})
        team.step()
        self.assertEqual([(m['op'], m['key']) for m in self.told()], [('close', 1), ('show', 2)])
        team.route.control('answer', {'text': 'no', 'question': 2, 'expect': 'open'})
        team.step()
        self.assertEqual([(m['op'], m['key']) for m in self.told()], [('close', 2)])

    def test_a_question_that_times_out_or_is_settled_loses_its_banner(self):
        team = self.team('three')
        self.ask(team)
        self.told()
        for _ in range(16):
            team.later(60)
        self.assertEqual([(m['op'], m['key']) for m in self.told()], [('close', 1)])
        team = self.team('pair')
        self.senders.clear()
        self.ask(team)
        self.told()
        team.take(team.worker, 'a look')
        team.reply(team.worker, 'PAIR-NOTE Q1\nI counted them.')
        team.step()
        self.assertEqual([(m['op'], m['key']) for m in self.told()], [('close', 1)])

    def test_clicked_and_dismissed_questions_are_not_offered_again(self):
        for event in ('clicked', 'dismissed', 'closed'):
            with self.subTest(event):
                self.senders.clear()
                team = self.team('pair')
                self.ask(team)
                self.told()
                self.senders[-1].say('shown', key=1)
                self.senders[-1].say(event, key=1, token='')
                team.step(3)
                self.assertEqual(self.told(), [])

    def test_a_click_opens_the_box_for_that_question_of_that_relay(self):
        for shape in SHAPES:
            with self.subTest(shape):
                self.senders.clear()
                self.started_boxes.clear()
                team = self.team(shape)
                config = json.loads((team.directory / 'config.json').read_text())
                config['relay_pane'] = '%9'
                team.route.config['relay_pane'] = '%9'
                self.ask(team)
                self.senders[-1].say('clicked', key=1, token='a-token')
                team.step()
                [(args, env)] = self.started_boxes
                self.assertTrue(args[0].endswith('workspace-control'), args)
                self.assertEqual(args[1:], ['menu-do', '%9', ',0,0', 'relay/answer/1'])
                self.assertEqual(env['XDG_ACTIVATION_TOKEN'], 'a-token')
                self.assertEqual(env['WORKSPACE_TMUX_SOCKET'], sys.modules['wb_relay.system'].SOCKET)
                expected = json.loads(env['AGENT_PAIR_ANSWER'])
                asked = team.state.questions[1]
                self.assertEqual(expected, {'dir': str(team.directory), 'relay': config['id'], 'question': 1,
                                            'by': team.worker, 'asked': asked.asked})
                self.assertNotIn('a-token', team.strip())

    def test_a_click_without_a_token_carries_none(self):
        team = self.team('pair')
        team.route.config['relay_pane'] = '%9'
        self.ask(team)
        self.senders[-1].say('clicked', key=1, token='')
        team.step()
        self.assertNotIn('XDG_ACTIVATION_TOKEN', self.started_boxes[0][1])

    def test_pause_withdraws_an_ordinary_banner_and_resume_shows_it_again(self):
        team = self.team('pair')
        self.ask(team)
        self.told()
        team.route.control('pause', {'reason': 'lunch'})
        team.step()
        self.assertEqual([(m['op'], m['key']) for m in self.told()], [('close', 1)])
        team.relay.event_id = None
        team.route.control('resume', {})
        team.step()
        self.assertEqual([(m['op'], m['key']) for m in self.told()], [('show', 1)])

    def test_a_blocking_banner_stays_through_a_pause(self):
        team = self.team('pair')
        self.ask(team, tell_top=True)
        self.block(team)
        self.told()
        team.route.control('pause', {'reason': 'lunch'})
        team.step()
        self.assertEqual(self.told(), [])

    def test_a_stopped_relay_withdraws_its_banner_before_its_farewell(self):
        team = self.team('pair')
        self.ask(team)
        self.told()
        order, relay = [], team.relay
        closing = team.route.banner_close

        def close():
            order.append('banner')
            closing()

        class Stopped(Exception):
            pass

        def sleep(seconds):
            if seconds == 3600:
                raise Stopped
        team.route.banner_close = close
        relay.farewell = lambda: order.append('farewell')
        relay.policy.introduce = lambda: None
        team.clock.sleep = sleep
        team.route.control('stop', {})
        legacy = sys.modules['wb_relay.legacy.runtime']
        with mock.patch.object(legacy, 'release', lambda *a, **k: order.append('release')), \
                mock.patch.object(legacy, 'print', lambda *a, **k: None):
            self.assertRaises(Stopped, relay.loop)
        self.assertEqual(order[:3], ['banner', 'release', 'farewell'])
        self.assertTrue(self.senders[-1].waited)
        self.senders[-1].told()
        self.assertTrue(self.senders[-1].ended)   # the end of its input: it withdraws what is still up

    def test_a_sender_that_cannot_send_says_so_once_and_is_left_alone(self):
        for how in ('unavailable', 'died'):
            with self.subTest(how):
                self.senders.clear()
                team = self.team('pair')
                self.ask(team)
                if how == 'unavailable':
                    self.senders[-1].say('unavailable', why='there is no notification service')
                else:
                    self.senders[-1].die()
                team.step(3)
                team.route.control('answer', {'text': 'yes', 'question': 1, 'expect': 'open'})
                team.step(3)
                self.assertEqual(len(self.senders), 1)
                self.assertEqual(team.strip().count('No banner for questions on this desktop'), 1)
                self.assertFalse([t for t, _ in team.notified if 'question' in t], team.notified)
                team.step()   # and the relay goes on
                self.assertEqual(team.status()['mode'], 'running')

    def test_a_service_that_comes_back_is_offered_the_question_again(self):
        team = self.team('pair')
        self.ask(team)
        self.told()
        self.senders[-1].say('gone')
        team.step(2)
        self.assertEqual(self.told(), [])
        self.senders[-1].say('back')
        team.step()
        self.assertEqual([(m['op'], m['key']) for m in self.told()], [('show', 1)])

    def test_switched_off_a_question_keeps_the_short_notice(self):
        with mock.patch.dict(os.environ, {'AGENT_PAIR_BANNER': 'none'}):
            team = self.team('pair')
            self.ask(team)
        self.assertEqual(self.senders, [])
        self.assertEqual(len([t for t, _ in team.notified if 'question' in t]), 1, team.notified)


class Picker(unittest.TestCase):
    """`agent-pair action` answers through the same lock and check as the menu (decision: the-question-banner)."""
    STATUS = {'relay_id': 'relay-a', 'mode': 'running', 'capabilities': ['watched-questions'],
              'question': {'id': 3, 'by': 'coder', 'asked': 7.0, 'text': QUESTION},
              'questions': [{'id': 3, 'by': 'coder', 'asked': 7.0, 'text': QUESTION}]}

    def setUp(self):
        h.load()
        self.pickers = sys.modules['wb_relay.pickers']
        self.folder = Path(tempfile.mkdtemp(prefix='picker-'))
        self.addCleanup(shutil.rmtree, self.folder, True)
        (self.folder / 'control').mkdir()
        self.write(self.STATUS)
        patch = mock.patch.dict(os.environ, {'XDG_RUNTIME_DIR': str(self.folder)})
        patch.start()
        self.addCleanup(patch.stop)

    def write(self, status):
        (self.folder / 'status.json').write_text(json.dumps(status))

    def answer(self, typed='main', during=None):
        kept, asked, boxes = [], [], []
        self.about = []

        def box(title, question, watch=None, about=None):
            asked.append(watch)
            self.about.append(about)
            if during:
                self.write(during)
            return typed
        with mock.patch.object(self.pickers, 'answer_box', box), \
                mock.patch.object(self.pickers, 'keep_words', lambda why, words: kept.append((why, words))), \
                mock.patch.object(self.pickers, 'dialog', lambda *args: boxes.append(args)):
            self.pickers.checked_answer(self.folder, self.STATUS)
        sent = [json.loads(f.read_text()) for f in sorted((self.folder / 'control').glob('*.json'))]
        return sent, asked, kept, boxes

    def test_the_answer_is_queued_for_an_open_question_only_and_watched(self):
        sent, asked, kept, _ = self.answer()
        self.assertEqual(sent, [{'command': 'answer', 'text': 'main', 'question': 3, 'expect': 'open'}])
        self.assertEqual((asked[0]['question'], asked[0]['relay'], kept), (3, 'relay-a', []))
        heading, lines = self.about[0]
        plain = lambda markup: re.sub(r'<[^>]+>', '', markup)
        self.assertIn('asks you', plain(heading))
        self.assertIn('Coder', plain(heading))
        self.assertNotIn('Coder', plain(lines))

    def test_gone_while_open_nothing_is_queued_and_the_words_are_shown(self):
        sent, _, kept, _ = self.answer(during={**self.STATUS, 'question': None, 'questions': []})
        self.assertEqual((sent, kept), ([], [('Q3 is no longer open.', 'main')]))

    def test_the_menu_and_the_picker_take_the_same_lock(self):
        spec = importlib.util.spec_from_file_location('menu_for_lock', HOME / '.local/share/workspace/menu.py')
        menu = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(menu)
        held = menu.answer_lock('relay-a', 3)
        sent, asked, _, boxes = self.answer()
        self.assertEqual((sent, asked), ([], []))
        self.assertIn('already open', boxes[0][2])
        held.close()
        self.assertEqual(len(self.answer()[0]), 1)


if __name__ == '__main__':
    unittest.main(verbosity=2)
