#!/usr/bin/env python3
"""Revision 7 of version 4's rules through the real runtime, for the pair, the three and the four (decision:
rules-revision-7). However a relay ends, through its own loop, each question never answered is in the human's notes
once and the record says it was left; an older relay is as before. The sender's hint is typed only while the runtime is
certain of the overlap: not just after a pause or a restart, and not behind a turn the human took over.
Run: tests/run.py relay-runtime, or this file (a staged home is made for it)."""
import json
import sys
import unittest
from unittest import mock

import runtime_harness as h

h.stage_or_rerun()

SHAPES = ('pair', 'three', 'four')
ASKED = 'Should archived rows count as well?'
NEVER = f'Question #1, never answered: {ASKED}'


class Ended(Exception):
    pass


def started(test, shape, rules=7, first=''):
    """Every member ready, the top gives its first child a request, and the child asks an ordinary question and waits
    on the request. first: a question the top asks beside its request. Returns (team, top, worker, request number)."""
    team = h.Team(test, shape, rules=rules)
    team.ready()
    top, worker = team.roles[0], team.route.v4.topo.children(team.roles[0])[0]
    team.take(top)
    ask = f'PAIR-ASK\n{first}\n---\n' if first else ''
    team.reply(top, f'{ask}PAIR-REQUEST {worker}\nRun the export. MARK-R\n---\nPAIR-WAIT #1 240m')
    number = team.item('MARK-R').number
    team.take(worker)
    team.reply(worker, f'PAIR-ASK\n{ASKED}\n---\nPAIR-WAIT #{number} 240m')
    return team, top, worker, number


def to_the_end(team):
    """The relay's own loop on a relay that has stopped, up to the point where it sits and waits to be closed."""
    def sleep(seconds):
        if seconds == 3600:
            raise Ended
    team.relay.policy.introduce = lambda: None
    team.relay.farewell = lambda: None
    team.clock.sleep = sleep
    legacy = sys.modules['wb_relay.legacy.runtime']
    with mock.patch.object(legacy, 'release', lambda *a, **k: None), mock.patch.object(legacy, 'print', lambda *a, **k: None):
        try:
            team.relay.loop()
        except Ended:
            return
    raise AssertionError('the loop returned')


# --- the ways a relay ends ----------------------------------------------------------------------------------------------
def by_hand(team, top, worker):
    team.pair.send_control(team.directory, 'stop')
    team.step()


def done(team, top, worker):
    team.take(top, 'a look')
    team.reply(top, 'PAIR-DONE\nAll checked.')
    team.take(top)                                              # told what is open, it says it again
    team.reply(top, 'PAIR-DONE\nAll checked.')


def agent_left(team, top, worker):
    team.hook(worker, 'Exited', returncode=0)
    team.step()


def crashed(team, top, worker):
    team.relay.status['restarts'][worker] = [team.clock.time()] * 20   # restarted too often: not again
    team.hook(worker, 'Exited', returncode=1)
    team.step()


def pane_closed(team, top, worker):
    real, gone = team.pair.tmux, team.relay.panes[worker]

    def tmux(*args, **kwargs):
        found = real(*args, **kwargs)
        if args[:1] == ('display-message',) and '#{pane_id}' in args and gone in args:
            found.returncode = 1
        return found
    team.pair.tmux = tmux
    team.later(5)


def at_a_shell(team, top, worker):
    gone = sys.modules['wb_relay.system'].AgentGone

    def transmit(role, text):
        raise gone(role)
    team.take(top, 'a look')
    team.route.transmit = transmit
    team.reply(top, f'PAIR-FYI {worker}\nThe March file.')
    team.step()


ENDINGS = (by_hand, done, agent_left, crashed, pane_closed, at_a_shell)


class ToldAtTheEnd(unittest.TestCase):
    def test_however_it_ends_each_question_never_answered_is_noted_once(self):
        for shape in SHAPES:
            for end in ENDINGS:
                for late in (False, True):
                    with self.subTest((shape, end.__name__, late)):
                        team, top, worker, number = started(self, shape)
                        if late:
                            for _ in range(11):
                                team.later(60)
                            self.assertEqual(team.state.questions[1].state, 'expired')
                        end(team, top, worker)
                        self.assertEqual(team.relay.status['mode'], 'stopped')
                        to_the_end(team)
                        team.route.last_look()                  # said once, whatever looks again
                        written = (team.directory / 'notes.md').read_text()
                        self.assertEqual(written.count(NEVER), 1, written)
                        record = json.loads((team.directory / 'questions.json').read_text())
                        self.assertEqual((record['life'], record['questions'][0]['outcome']),
                                         ('stopped', 'timed out' if late else 'left open at the end'))

    def test_two_questions_are_noted_once_each(self):
        for shape in SHAPES:
            with self.subTest(shape):
                team, top, worker, number = started(self, shape, first='Which month is meant?')
                pane_closed(team, top, worker)
                to_the_end(team)
                written = (team.directory / 'notes.md').read_text()
                self.assertEqual((written.count('Question #1, never answered: Which month is meant?'),
                                  written.count(f'Question #2, never answered: {ASKED}')), (1, 1), written)

    def test_an_older_relay_ends_as_it_did(self):
        for shape in SHAPES:
            with self.subTest(shape):
                team, top, worker, number = started(self, shape, rules=6)
                pane_closed(team, top, worker)
                to_the_end(team)
                notes = team.directory / 'notes.md'
                self.assertNotIn('never answered', notes.read_text() if notes.exists() else '')
                record = json.loads((team.directory / 'questions.json').read_text())
                self.assertEqual(record['questions'][0]['outcome'], 'open')


class SendersHint(unittest.TestCase):
    """The worker is in a long turn with mail from the top waiting behind it; the top is typed the human's answer."""

    def waiting(self, shape):
        team = h.Team(self, shape, rules=7)
        team.ready()
        top, worker = team.roles[0], team.route.v4.topo.children(team.roles[0])[0]
        team.take(top)
        team.reply(top, f'PAIR-ASK\nWhich month is meant?\n---\nPAIR-REQUEST {worker}\nRun the export. MARK-R\n---\n'
                        'PAIR-WAIT #1 240m')
        number = team.item('MARK-R').number
        team.take(worker)
        team.busy.add(worker)
        team.take(top, 'a look')
        team.reply(top, f'PAIR-FYI {worker} #{number}\nUse the March file.')
        return team, top, worker

    def answered(self, team, top):
        team.new()
        team.pair.send_control(team.directory, 'answer', text='March.', question=1)   # late or not, it is typed
        team.step()
        return next(t for t in team.new(top) if 'March.' in t)

    def pass_minutes(self, team, count):
        for _ in range(count):
            team.later(60)

    def test_it_says_how_long_its_mail_has_waited_behind_the_running_turn(self):
        for shape in SHAPES:
            with self.subTest(shape):
                team, top, worker = self.waiting(shape)
                self.pass_minutes(team, 7)
                self.assertIn(f'One of your messages was still queued for the {worker} when this was prepared. It had '
                              'waited 7 minutes.', self.answered(team, top))

    def test_after_a_pause_it_counts_from_the_resume(self):
        for shape in SHAPES:
            for more, said in ((0, None), (6, 'It had waited 6 minutes.')):
                with self.subTest((shape, more)):
                    team, top, worker = self.waiting(shape)
                    self.pass_minutes(team, 7)
                    team.pair.send_control(team.directory, 'pause')
                    team.step()
                    self.pass_minutes(team, 3)
                    team.pair.send_control(team.directory, 'resume')
                    team.step()
                    self.pass_minutes(team, more)
                    text = self.answered(team, top)
                    self.assertIn(said, text) if said else self.assertNotIn('still queued', text)

    def test_after_the_relay_restarts_it_counts_from_there(self):
        for shape in SHAPES:
            with self.subTest(shape):
                team, top, worker = self.waiting(shape)
                self.pass_minutes(team, 7)
                team.close()
                team.open()
                team.busy.add(worker)
                team.step()
                self.assertNotIn('still queued', self.answered(team, top))

    def test_a_turn_the_human_took_over_is_not_counted(self):
        for shape in SHAPES:
            with self.subTest(shape):
                team, top, worker = self.waiting(shape)
                team.hook(worker, 'UserPromptAdded', prompt='One more thing from me.', input='1')
                team.step()
                self.pass_minutes(team, 7)
                self.assertNotIn('still queued', self.answered(team, top))


if __name__ == '__main__':
    unittest.main(verbosity=2)
