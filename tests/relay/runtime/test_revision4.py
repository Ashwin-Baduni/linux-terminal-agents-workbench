#!/usr/bin/env python3
"""Revision 4 of version 4's rules through the real runtime, for the pair, the three and the four (decision:
rules-revision-4): a relay started now names revision 4; an ordinary question times out after 15 minutes and its asker
gets one notice; its asker settles it; questions.json (read-only) and the notes for the human follow the state, also
across a crash between the state's commit and the notes; the answer box's expect-open answer to a timed-out question
is refused and its words are kept in the conversation; the status names the revision, what each member may settle and
the record; the line under what the human types says how to settle, and only the truth while paused; at the end the
strip keeps a read-only link to the relay's folder. A relay under revision 3 gets none of it.
Run: tests/run.py relay-runtime, or this file (a staged home is made for it)."""
import importlib.util
import json
import stat
import subprocess
import sys
import unittest
from unittest import mock
import uuid

import runtime_harness as h

h.stage_or_rerun()

SHAPES = ('pair', 'three', 'four')


def started(test, shape, rules=4):
    """A relay of the shape under the rules: every member ready, the top gives its first child a request, and the
    child asks an ordinary question and waits on the request. Returns (team, top, worker, request number)."""
    team = h.Team(test, shape, rules=rules)
    team.ready()
    top, worker = team.roles[0], team.route.v4.topo.children(team.roles[0])[0]
    team.take(top)
    team.reply(top, f'PAIR-REQUEST {worker}\nRun the export. MARK-R\n---\nPAIR-WAIT #1 240m')
    number = team.item('MARK-R').number
    team.take(worker)
    team.reply(worker, f'PAIR-ASK\nShould archived rows count as well?\n---\nPAIR-WAIT #{number} 240m')
    return team, top, worker, number


def minutes(team, count):
    for _ in range(count):
        team.later(60)


class Revision4(unittest.TestCase):
    def test_the_question_times_out_once_and_the_record_follows(self):
        for shape in SHAPES:
            with self.subTest(shape):
                team, top, worker, number = started(self, shape)
                status = team.status()
                self.assertEqual((status['rules'], status['v4_rules'], status['record']), (2, 4, 'questions.json'))
                self.assertEqual(status['settle'][worker], [1])
                record = team.directory / 'questions.json'
                self.assertEqual(stat.S_IMODE(record.stat().st_mode), 0o444)
                self.assertEqual(json.loads(record.read_text())['questions'][0]['outcome'], 'open')
                team.new()
                minutes(team, 16)
                told = [t for t in team.new(worker) if 'had no answer after 15 minutes' in t]
                self.assertEqual(len(told), 1)
                self.assertEqual(json.loads(record.read_text())['questions'][0]['outcome'], 'timed out')
                self.assertIn('Q1', team.strip())

    def test_a_settlement_reaches_the_notes_once_also_across_a_crash(self):
        for shape in SHAPES:
            with self.subTest(shape):
                team, top, worker, number = started(self, shape)
                team.take(worker, 'a look')
                team.reply(worker, 'PAIR-NOTE Q1\nI counted them: the totals need them.')
                notes = team.directory / 'notes.md'
                line = f'Q1, settled by the {worker}: I counted them: the totals need them.'
                self.assertEqual(notes.read_text().count(line), 1)
                self.assertEqual(json.loads((team.directory / 'questions.json').read_text())['questions'][0]['outcome'],
                                 'settled by its asker')
                team.route.rec['question_notes'] = []          # a crash after the line, before the record: no second line
                team.route.publish_questions()
                self.assertEqual(notes.read_text().count(line), 1)
                notes.write_text(notes.read_text().replace(line, 'gone'))
                team.route.rec['question_notes'] = []          # a crash before the line: it is written then
                team.route.publish_questions()
                self.assertEqual(notes.read_text().count(line), 1)

    def test_the_answer_box_never_turns_into_a_late_answer(self):
        for shape in SHAPES:
            with self.subTest(shape):
                team, top, worker, number = started(self, shape)
                minutes(team, 16)
                team.pair.send_control(team.directory, 'answer', text='Count them. BOX-MARK', question=1, expect='open')
                team.step()
                self.assertEqual(team.state.questions[1].state, 'expired')
                self.assertFalse([t for t in team.typed(worker) if 'BOX-MARK' in t])
                self.assertIn('BOX-MARK', (team.directory / 'conversation.md').read_text())
                team.pair.send_control(team.directory, 'answer', text='Count them. LATE-MARK', question=1)
                team.step()
                self.assertEqual(team.state.questions[1].state, 'answered')

    def test_the_line_under_what_the_human_types_says_how_to_settle_and_the_truth_while_paused(self):
        team, top, worker, number = started(self, 'three')
        line = team.route.human_line(worker, 'How is it going?', team.status())
        self.assertIn('If your question Q1 is settled, put PAIR-NOTE Q1 on its own line', line)
        team.pair.send_control(team.directory, 'pause')
        team.step()
        paused = team.route.human_line(worker, 'How is it going?', team.status())
        self.assertIn('The relay is paused, so nothing in your answer is passed on until the human resumes it.', paused)
        self.assertNotIn('PAIR-NOTE', paused)

    def test_the_stopped_strip_keeps_a_read_only_link(self):
        for rules, linked in ((4, True), (3, False)):
            team, top, worker, number = started(self, 'pair', rules=rules)
            set_options = []
            team.pair.option = lambda *args: set_options.append(args)
            team.route.config['relay_pane'] = '%40'
            team.route.record_link()
            self.assertEqual(set_options, [('%40', '@relay_record', str(team.directory))] if linked else [], rules)
            self.assertEqual((team.directory / 'questions.json').exists(), linked, rules)

    def test_an_older_revision_gets_no_clock_no_notice_and_no_record(self):
        for shape in SHAPES:
            with self.subTest(shape):
                team, top, worker, number = started(self, shape, rules=3)
                minutes(team, 16)
                self.assertFalse([t for t in team.typed(worker) if 'had no answer after' in t])
                status = team.status()
                self.assertNotIn('v4_rules', status)
                self.assertNotIn('If your question', team.route.human_line(worker, 'Hello', status))


class StripLinkInTmux(unittest.TestCase):
    """The link through a real tmux server of the run's own (the staged socket, never the Workspace's): the end of a
    revision 4 relay sets it, release (twice) keeps it while it takes the live link away, the menu reads the record
    through it and only reads, closing the strip ends it, and a new relay on the same pane is read as that relay."""

    def tmux(self, *args, check=True, **kwargs):
        selector = ['-S', self.socket] if '/' in self.socket else ['-L', self.socket]
        return subprocess.run(['tmux', *selector, *args], check=check, capture_output=True, text=True, **kwargs)

    def test_release_twice_menu_close_and_pair_again(self):
        h.load()
        system, panes = sys.modules['wb_relay.system'], sys.modules['wb_relay.panes']
        self.socket = h.support.check_socket(f'{system.SOCKET}-link-{uuid.uuid4().hex[:6]}')
        self.tmux('-f', '/dev/null', 'new-session', '-d', '-x', '120', '-y', '40', 'sleep 600')
        self.addCleanup(self.tmux, 'kill-server', check=False)
        agent = self.tmux('display-message', '-p', '#{pane_id}').stdout.strip()
        strip = self.tmux('split-window', '-d', '-P', '-F', '#{pane_id}', 'sleep 600').stdout.strip()
        team, top, worker, number = started(self, 'pair')
        team.route.config['relay_pane'] = strip
        config = json.loads((team.directory / 'config.json').read_text())
        config.update(relay_pane=strip, panes={'orchestrator': agent, 'coder': '%999'})
        (team.directory / 'config.json').write_text(json.dumps(config))
        self.tmux('set-option', '-p', '-t', strip, '@pair_dir', str(team.directory))
        self.tmux('set-option', '-p', '-t', agent, '@pair_dir', str(team.directory))
        option = lambda target, name, value: self.tmux('set-option', '-p', '-t', target, name, str(value), check=False)
        record = sys.modules['wb_relay.runtime.record']   # the harness stubs each module's option; this one is real
        with mock.patch.object(system, 'tmux', self.tmux), mock.patch.object(system, 'option', option), \
                mock.patch.object(panes, 'tmux', self.tmux), mock.patch.object(record, 'option', option):
            team.route.record_link()
            panes.release(team.directory, config)
            panes.release(team.directory, config)
        spec = importlib.util.spec_from_file_location('menu_link', h.support.REPO / 'payload/workspace/menu.py')
        menu = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(menu)

        def me():
            shown = self.tmux('display-message', '-p', '-t', strip, '#{@relay_record}|#{@pair_dir}').stdout.strip()
            record, live = shown.split('|')
            return {'pane_id': strip, '@relay_record': record, '@pair_dir': live}
        self.assertEqual(me(), {'pane_id': strip, '@relay_record': str(team.directory), '@pair_dir': ''})
        relay = menu.record_link(me())
        self.assertTrue(relay['record_only'])
        self.assertEqual(relay['record_count'], 1)
        self.assertEqual(menu.build('.', {'kind': 'relay', 'relay': relay, 'power': {'on': False, 'due': None},
                                          'pane': strip}).rows[0].label, 'Questions (1)')
        with self.assertRaises(ValueError):
            menu.relay_action(None, {'relay': relay}, 'answer/1')
        self.tmux('set-option', '-p', '-t', strip, '@pair_dir', '/a/new/relay')       # paired again: read as that relay
        self.assertIsNone(menu.record_link(me()))
        self.tmux('kill-pane', '-t', strip)                                           # the strip closed: nothing to read
        self.assertNotIn(strip, self.tmux('list-panes', '-a', '-F', '#{pane_id}').stdout.split())


class StripByOrigin(unittest.TestCase):
    """Red on the strip only where the human is needed or must check, by the origin of each event."""

    @classmethod
    def setUpClass(cls):
        h.load()
        from wb_relay import views
        from wb_relay.runtime import strip
        cls.views, cls.strip = views, strip

    def line(self, what, detail='', **more):
        return self.strip.line({'what': what, 'role': 'coder', 'detail': detail, 'item': None, 'tone': '', **more})

    def test_each_event_takes_the_tone_of_what_it_asks_of_him(self):
        for what in ('question', 'stuck', 'alert', 'failed', 'refused', 'uncertain', 'question open', 'brief-paused'):
            self.assertEqual(self.line(what, 'Why.')[1], 'problem', what)
        for what in ('error', 'lead told', 'loop', 'timed out', 'expired'):   # an agent or the relay goes on with it
            self.assertEqual(self.line(what, 'Why.', tone='problem')[1], '', what)
        self.assertEqual(self.line('sent', 'reply to the orchestrator (held: a loop)')[1], '')
        self.assertEqual(self.line('not ready', 'no READY yet')[1], 'quiet')
        self.assertEqual(self.line('not ready', 'no READY after 3 notes', tone='problem')[1], 'problem')

    def test_a_question_whose_time_ran_out_says_unanswered_in_red_inside_a_normal_line(self):
        red, white = self.views.TONES['problem'], self.views.TONES['']
        for what, detail in (('timed out', 'Q1'), ('expired', 'question #1 was not answered')):
            text, tone, more, message = self.line(what, detail)[:4]
            row = self.views.strip_lines(text, tone, more, message, columns=200)[0]
            self.assertIn(self.views.paint('Unanswered', red), row, what)
            self.assertIn(self.views.paint(': the ', white), row, what)
            self.assertNotIn('record', more, what)        # one thing: no explanation of lists and records

    def test_a_reason_he_needs_is_readable_in_a_narrow_strip(self):
        read = self.views.FOR_YOU
        for what, detail, word in (('refused', 'answer to question 1: the relay has ended', 'ended'),
                                   ('failed', 'its turn stopped on an error; fix it, then Resume', 'Resume'),
                                   ('brief-paused', '', 'Resume')):
            text, tone, more, message, for_you = self.line(what, detail)[:5]
            self.assertTrue(for_you, what)
            self.assertIn(word, message, what)
            rows = self.views.strip_lines(text, tone, more, message, columns=80, for_you=for_you)
            self.assertIn(self.views.paint(message[:10], read).removesuffix('\x1b[0m'), rows[-1], what)
        self.assertNotIn('agent-pair control', self.line('question open', 'Q1')[3])


if __name__ == '__main__':
    unittest.main(verbosity=2)
