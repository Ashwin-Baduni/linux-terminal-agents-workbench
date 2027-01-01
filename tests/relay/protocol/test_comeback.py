#!/usr/bin/env python3
"""A relay that comes back (decision: relay-comes-back-v4-0-9), in both shapes, driven by hand with a fake clock: a turn
that stopped on an error waiting cannot cure is remembered, and Resume or Try again recovers it with the right words for
the right member; Pause and Resume say what they did; the clocks start again on a real unpause; one resume remark at a
time; the record is plain data an older program drops. Run: tests/run.py protocol, or this file directly."""
import json
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import protocol_harness as h  # noqa: E402

h.stage_or_rerun()
from wb_relay.protocol import comeback, mail, state_io  # noqa: E402

EDGES = (('pair', 'orchestrator', 'coder'), ('four', 'auditor', 'coder'))


def team_at(shape, lead, leaf):
    """The lead has given the leaf one request (MARK-R) and the leaf's turn with it runs."""
    team = h.Team(shape)
    team.got(lead)   # the pair's orchestrator: its turn with the task; the auditor: nothing waits, its own turn
    team.say(lead, f'PAIR-REQUEST {leaf}\nRun the export. MARK-R')
    team.got(leaf)
    return team


def died(team, role, error='invalid_request'):
    """role's running turn stops on an error with no retry (an error waiting cannot cure)."""
    started = team.running.pop(role)
    return team.relay.turn_failed(role, team.now, error, delivery=started.id, retry_at=None)


def reopened(relay):
    return h.Relay.restore(json.loads(json.dumps(state_io.dump(relay.state))), relay.folder)


def queued(team, role):
    return [m for m in team.state.messages.values() if m.to == role and m.state == 'queued']


class FailedTurn(unittest.TestCase):
    def test_a_dead_turn_is_remembered_and_said_once(self):
        for shape, lead, leaf in EDGES:
            team = team_at(shape, lead, leaf)
            number = team.item('MARK-R').number
            out = died(team, leaf)
            self.assertEqual([o.what for o in out], ['failed'], shape)
            self.assertEqual(out[0].detail, f'its turn on #{number} stopped on an error (invalid_request) that waiting '
                             'cannot cure · fix the cause, then Try again, or talk to it in its pane', shape)
            self.assertEqual(team.relay.status()['retry'], [leaf], shape)
            self.assertEqual((team.state.life, queued(team, leaf)), ('running', []), shape)

    def test_try_again_gives_the_holder_its_item_back(self):
        for shape, lead, leaf in EDGES:
            team = team_at(shape, lead, leaf)
            number = team.item('MARK-R').number
            died(team, leaf)
            out = team.relay.resume(team.now)          # a running relay: Resume is Try again
            self.assertEqual([(o.what, o.detail) for o in out], [('retried', f'recovery queued for the {leaf}')], shape)
            text = team.got(leaf)
            self.assertIn(f'#{number} is still yours', text, shape)
            self.assertEqual(team.relay.status()['retry'], [], shape)
            self.assertEqual(team.relay.retry(team.now), [], shape)   # used up: nothing more to do

    def test_a_lead_told_about_another_members_item_gets_a_fresh_escalation(self):
        for shape, lead, leaf in EDGES:
            team = team_at(shape, lead, leaf)
            item = team.item('MARK-R')
            team.say(leaf, 'PAIR-NOTHING')
            mail.queue(team.state, lead, 'relay', 'escalation', f'#{item.number} has not moved.', team.now,
                       about=item.number, what=f'about the {leaf}')
            team.got(lead)
            died(team, lead)
            team.relay.retry(team.now)
            text = team.got(lead)
            self.assertNotIn('is still yours', text, shape)
            self.assertIn(f'is with the {leaf}', text, shape)

    def test_the_humans_own_turn_uses_the_same_rule(self):
        for shape, lead, leaf in EDGES:
            team = team_at(shape, lead, leaf)
            item = team.item('MARK-R')
            team.say(leaf, 'PAIR-NOTHING')
            mail.queue(team.state, lead, 'relay', 'escalation', f'#{item.number} has not moved.', team.now,
                       about=item.number, what=f'about the {leaf}')
            team.got(lead)
            died(team, lead)
            team.say(lead, 'Fixed the key.', origin='you')
            self.assertEqual(team.relay.status()['retry'], [], shape)          # the record is used up
            notes = [m for m in queued(team, lead) if m.kind in ('reconcile', 'escalation')]
            self.assertEqual([m.kind for m in notes], ['escalation'], shape)
            self.assertNotIn('is still yours', notes[0].body, shape)

    def test_two_failures_of_the_same_work_are_one_record_and_one_note(self):
        for shape, lead, leaf in EDGES:
            team = team_at(shape, lead, leaf)
            died(team, leaf)
            team.relay.retry(team.now)
            team.got(leaf)
            died(team, leaf)
            self.assertEqual(team.state.failures[leaf]['count'], 1, shape)   # a recovery used: the next is new
            team.say(leaf, 'Fixed.', origin='you')
            team.relay.retry(team.now)
            self.assertEqual(len([m for m in queued(team, leaf) if m.kind == 'reconcile']), 1, shape)

    def test_closed_work_recovers_nothing_and_clears_the_record(self):
        for shape, lead, leaf in EDGES:
            team = team_at(shape, lead, leaf)
            died(team, leaf)
            number = team.item('MARK-R').number
            team.say(lead, f'PAIR-CANCEL #{number}\nNot needed any more.')
            self.assertEqual(team.relay.status()['retry'], [], shape)
            out = team.relay.retry(team.now)
            self.assertEqual([(o.what, o.detail) for o in out], [('retried', 'no messages queued')], shape)
            self.assertEqual(team.state.failures, {}, shape)

    def test_no_item_gets_the_generic_note(self):
        for shape, _lead, leaf in EDGES:
            team = h.Team(shape)
            team.say(leaf, 'PAIR-NOTHING')
            mail.queue(team.state, leaf, 'relay', 'notice', 'A word from the relay.', team.now)
            team.got(leaf)
            died(team, leaf)
            team.relay.retry(team.now)
            self.assertIn('Your last turn stopped on an error (invalid_request). Carry on where you left off.',
                          team.got(leaf), shape)

    def test_the_humans_turn_with_the_member_makes_its_recovery_wait(self):
        for shape, lead, leaf in EDGES:
            team = team_at(shape, lead, leaf)
            died(team, leaf)
            out = team.relay.retry(team.now, mid={leaf})
            self.assertEqual(out[0].detail, f'waits for the end of your turn with the {leaf}', shape)
            self.assertEqual(team.relay.status()['retry'], [leaf], shape)

    def test_a_stop_puts_an_unrecovered_failure_in_the_notes(self):
        for shape, lead, leaf in EDGES:
            team = team_at(shape, lead, leaf)
            died(team, leaf)
            team.relay.finish(team.now)
            self.assertTrue(any('was never tried again' in n[3] for n in team.state.notes), shape)
            self.assertEqual(team.state.failures, {}, shape)


class SetupRecovered(unittest.TestCase):
    def test_a_brief_whose_turn_died_is_sent_again_once_on_resume(self):
        for shape in ('pair', 'four'):
            relay = h.Relay(shape, folder=f'{h.FOLDER}/v4/{shape}')
            relay.setup({r: f'brief for the {r}' for r in relay.topo.order}, 'Build it.', 0.0)
            role = relay.topo.order[-1]
            delivery = relay.next_delivery(role, 0.0)
            relay.delivery_started(delivery.id, 0.0)
            out = relay.turn_failed(role, 1.0, 'invalid_request', delivery=delivery.id, retry_at=61.0)
            self.assertEqual([o.what for o in out], ['failed'], shape)
            self.assertEqual(relay.status()['retry'], [role], shape)
            out = relay.resume(2.0)
            self.assertEqual(out[0].detail, f'recovery queued for the {role}', shape)
            again = relay.next_delivery(role, 3.0)
            self.assertIn(f'brief for the {role}', again.text, shape)
            self.assertEqual(relay.retry(4.0), [], shape)

    def test_an_interrupted_brief_is_lost_and_resume_sends_it(self):
        for shape in ('pair', 'four'):
            relay = h.Relay(shape, folder=f'{h.FOLDER}/v4/{shape}')
            relay.setup({r: f'brief for the {r}' for r in relay.topo.order}, 'Build it.', 0.0)
            role = relay.topo.order[0]
            delivery = relay.next_delivery(role, 0.0)
            relay.delivery_started(delivery.id, 0.0)
            relay.interrupted(delivery.id, 1.0, 'Esc')
            self.assertEqual(relay.status()['retry'], [role], shape)
            relay.resume(2.0)
            self.assertIn(f'brief for the {role}', relay.next_delivery(role, 3.0).text, shape)


class PauseAndResumeSay(unittest.TestCase):
    def test_pause_says_who_was_asked_for_a_checkpoint(self):
        for shape, lead, leaf in EDGES:
            team = team_at(shape, lead, leaf)
            out = team.relay.pause('lunch', team.now, {leaf: True})
            self.assertEqual(out[0].detail, f'checkpoint queued for the {leaf}', shape)
            team = h.Team(shape)
            self.assertEqual(team.relay.pause('lunch', team.now, {})[0].detail, 'nobody was in a turn', shape)

    def test_resume_says_what_it_queued(self):
        for shape, lead, leaf in EDGES:
            team = team_at(shape, lead, leaf)
            team.relay.pause('lunch', team.now, {})
            self.assertEqual(team.relay.resume(team.now)[0].detail, 'no messages queued', shape)
            died(team, leaf)
            team.relay.pause('lunch', team.now, {})
            self.assertEqual(team.relay.resume(team.now)[0].detail, f'recovery queued for the {leaf}', shape)

    def test_one_resume_remark_at_a_time(self):
        for shape, lead, leaf in EDGES:
            team = team_at(shape, lead, leaf)
            team.say(leaf, 'PAIR-WAIT 30m\nThe export runs.')
            for _ in range(3):
                team.relay.pause('lunch', team.now, {})
                team.relay.resume(team.now)
            team.state.prefaces.setdefault(leaf, []).append('The human lifted the pause: the relay runs again. You hold: #9.')
            team.relay.pause('again', team.now, {})
            team.relay.resume(team.now)
            team.say(lead, f'PAIR-FYI {leaf}\nThe window opens at five.')
            text = team.got(leaf)
            self.assertEqual(text.count('lifted the pause'), 1, shape)
            self.assertNotIn('#9', text, shape)
            self.assertNotIn(leaf, team.state.resumes, shape)   # used once a turn started with it


class Clocks(unittest.TestCase):
    def stalled(self, shape, lead, leaf):
        """The leaf holds the request, idle, and the ladder has reached its second rung."""
        team = team_at(shape, lead, leaf)
        team.say(leaf, 'PAIR-NOTHING')
        for _ in range(3):
            team.later(5)
            for role in team.topo.order:
                if team.got(role):
                    team.say(role, 'PAIR-NOTHING')
        return team

    def test_after_a_long_pause_the_first_tick_ends_nothing(self):
        for shape, lead, leaf in EDGES:
            team = self.stalled(shape, lead, leaf)
            stage = team.state.incidents[team.item('MARK-R').number].stage
            team.relay.pause('the night', team.now, {})
            team.now += 8 * 3600
            team.relay.resume(team.now)
            self.assertEqual(team.relay.tick(team.now, {}), [], shape)
            team.now += 4 * 60
            self.assertEqual(team.relay.tick(team.now, {}), [], shape)
            self.assertEqual(team.state.life, 'running', shape)
            self.assertEqual(team.state.incidents[team.item('MARK-R').number].stage, stage, shape)
            team.now += 60
            self.assertTrue(team.relay.tick(team.now, {}), shape)   # at five minutes the ladder moves on

    def test_a_check_in_queued_before_the_pause_is_dropped_and_its_rung_given_back(self):
        for shape, lead, leaf in EDGES:
            team = team_at(shape, lead, leaf)
            team.say(leaf, 'PAIR-NOTHING')
            team.later(5)
            team.later(5)
            number = team.item('MARK-R').number
            stage = team.state.incidents[number].stage
            self.assertTrue([m for m in queued(team, leaf) if m.kind == 'check-in'], shape)
            team.relay.pause('lunch', team.now, {})
            team.now += 3600
            team.relay.resume(team.now)
            self.assertEqual([m for m in queued(team, leaf) if m.kind == 'check-in'], [], shape)
            self.assertEqual(team.state.incidents[number].stage, stage - 1, shape)

    def test_try_again_restarts_only_the_affected_incident(self):
        for shape, lead, leaf in EDGES:
            team = team_at(shape, lead, leaf)
            died(team, leaf)
            number = team.item('MARK-R').number
            team.later(5)
            team.later(3)
            team.relay.retry(team.now)
            self.assertEqual(team.state.incidents[number].acted, team.now, shape)


class LeadComesBack(unittest.TestCase):
    """The lead back from an error hears which returns reached its stopped turns and who has no open work, worked out
    when it is typed (decision: rules-revision-11). Members keep their own text."""

    SHAPES = ('pair', 'three', 'four')
    LIMIT = 'usageLimitExceeded'
    STOPPED = f'Your last turn stopped on an error ({LIMIT}).'
    CARRY = ' Carry on where you left off.'

    def two_pieces(self, shape, **kwargs):
        """The top has given out two pieces of work, in three and four the second as a plan."""
        team = h.Team(shape, task='', **kwargs)
        top, first = team.topo.top, team.topo.children(team.topo.top)[0]
        second = team.topo.plan_holder or first
        team.got(top)
        team.say(top, 'PAIR-NOTHING')
        team.relay.human_typed(top, 'Give out two things.', team.now)
        hand = 'PAIR-HANDOFF\nPlan: triple it.' if team.topo.plan_holder else f'PAIR-REQUEST {second}\nTriple it.'
        team.say(top, f'PAIR-REQUEST {first}\nCount the rows.\n---\n{hand}', origin='you')
        return team, top, first, second

    def answer(self, team, role, number):
        team.got(role)
        word = 'RESULT' if team.state.items[number].kind == 'plan' else 'REPLY'
        team.say(role, f'PAIR-{word} #{number}\nDone.')

    def stop(self, team, role, retry=True, error=LIMIT):
        started = team.running.pop(role)
        team.relay.turn_failed(role, team.now, error, delivery=started.id, retry_at=team.now + 300 if retry else None)

    def words(self, team, numbers):
        found = []
        for n in numbers:
            item = team.state.items[n]
            what = 'result of plan' if item.kind == 'plan' else 'reply to'
            found.append(f'the {what} #{n} from the {item.holder}')
        return (f' These returns reached turns that stopped on an error: {", ".join(found)}. Check them in your own '
                'conversation or the shared work. If a result is missing, ask its sender for a recap.')

    def free(self, team, *roles):
        return (f' No open work: {", ".join(f"the {r}" for r in roles)}. If useful work remains for them, send it in your '
                'final reply before you start a long step yourself.')

    def came_back(self, team, top, first, second):
        """Both returns reach turns of the top that stop on a limit."""
        self.answer(team, first, 1)
        team.got(top)
        self.stop(team, top)
        self.answer(team, second, 2)
        team.got(top)
        self.stop(team, top)

    def test_repeated_limits_name_every_return_that_reached_a_stopped_turn(self):
        for shape in self.SHAPES:
            with self.subTest(shape):
                team, top, first, second = self.two_pieces(shape)
                self.came_back(team, top, first, second)
                team.later(6, busy={})
                text = team.got(top)
                self.assertIn(self.STOPPED + self.words(team, (1, 2)) + self.free(team, *team.topo.partners(top)), text)
                self.assertIn(' · carry on]', text)
                self.stop(team, top)                               # the retry's own turn stops too
                team.later(6, busy={})
                self.assertIn(self.words(team, (1, 2)), team.got(top))

    def test_a_member_still_at_work_is_named_with_its_item_and_not_as_free(self):
        for shape in self.SHAPES:
            with self.subTest(shape):
                team, top, first, second = self.two_pieces(shape)
                self.answer(team, first, 1)
                team.got(top)
                self.stop(team, top)
                team.later(6, busy={second: True})
                text = team.got(top)
                self.assertIn(self.words(team, (1,)) + f' Still open: #2 with the {second}.', text)
                free = [r for r in team.topo.partners(top) if r != second]
                if free:
                    self.assertIn(self.free(team, *free), text)
                else:
                    self.assertNotIn('No open work', text)

    def test_after_a_good_turn_the_earlier_returns_are_not_named_again(self):
        for shape in self.SHAPES:
            with self.subTest(shape):
                team, top, first, second = self.two_pieces(shape)
                self.came_back(team, top, first, second)
                team.later(6, busy={})
                team.got(top)
                team.say(top, 'PAIR-NOTE\nRead them.')
                team.relay.turn_failed(top, team.now, self.LIMIT, retry_at=team.now + 300)   # a turn of its own
                team.later(6, busy={})
                text = team.got(top)
                self.assertNotIn('These returns', text)
                self.assertIn(self.STOPPED + self.CARRY + self.free(team, *team.topo.partners(top)), text)

    def test_try_again_resume_and_the_humans_turn_say_the_same(self):
        for shape in self.SHAPES:
            for way in ('try again', 'resume', 'human'):
                with self.subTest(shape, way=way):
                    team, top, first, second = self.two_pieces(shape)
                    self.answer(team, first, 1)
                    self.answer(team, second, 2)
                    team.got(top)                                  # both answers in one delivery
                    self.stop(team, top, retry=False)
                    if way == 'human':
                        team.relay.human_typed(top, 'Go on.', team.now)
                        team.say(top, 'Looking.', origin='you')
                    else:
                        if way == 'resume':
                            team.relay.pause('lunch', team.now, {})
                            team.relay.resume(team.now)
                        else:
                            team.relay.retry(team.now)
                    text = team.got(top)
                    self.assertIn('These returns reached turns that stopped on an error:', text)
                    self.assertIn(self.free(team, *team.topo.partners(top)), text)

    def test_a_retry_the_humans_turn_used_up_sends_nothing(self):
        for shape in self.SHAPES:
            with self.subTest(shape):
                team, top, first, _ = self.two_pieces(shape)
                self.answer(team, first, 1)
                team.got(top)
                self.stop(team, top)
                team.relay.human_typed(top, 'Go on.', team.now)
                team.say(top, 'Looking.', origin='you')
                team.later(30, busy={r: True for r in team.topo.order if r != top})
                self.assertFalse([m for m in queued(team, top) if m.kind == 'retry'])
                self.assertNotIn('returns', state_io.dump(team.state))

    def test_a_lead_that_holds_the_task_hears_it_under_its_note(self):
        for shape in self.SHAPES:
            with self.subTest(shape):
                team = h.Team(shape)
                top = team.topo.top
                team.got(top)
                self.stop(team, top, retry=False)
                team.relay.retry(team.now)
                text = team.got(top)
                self.assertIn('The task #1 is still yours', text)
                self.assertIn(self.free(team, *team.topo.partners(top)), text)

    def test_the_record_survives_a_reopen(self):
        for shape in self.SHAPES:
            with self.subTest(shape):
                team, top, first, second = self.two_pieces(shape)
                self.came_back(team, top, first, second)
                again = reopened(team.relay)
                self.assertEqual(state_io.dump(again.state), state_io.dump(team.state))
                again.tick(team.now + 360, {})
                self.assertIn(self.words(team, (1, 2)), again.next_delivery(top, team.now + 360).text)

    def test_members_and_a_relay_of_revision_10_keep_their_text(self):
        plain = self.STOPPED + self.CARRY
        for shape in self.SHAPES:
            with self.subTest(shape):
                team, top, first, _ = self.two_pieces(shape)
                team.got(first)
                self.stop(team, first)
                team.later(6, busy={})
                text = team.got(first)
                self.assertIn(plain, text)
                self.assertNotIn('No open work', text)
                team, top, first, _ = self.two_pieces(shape, rules=10)
                self.answer(team, first, 1)
                team.got(top)
                self.stop(team, top)
                team.later(6, busy={})
                text = team.got(top)
                self.assertIn(plain, text)
                self.assertNotIn('These returns', text)
                self.assertNotIn('No open work', text)
                self.assertNotIn('returns', state_io.dump(team.state))


class Saved(unittest.TestCase):
    def test_no_failure_no_field_and_a_failure_survives_a_reopen(self):
        for shape, lead, leaf in EDGES:
            team = team_at(shape, lead, leaf)
            self.assertNotIn('failures', state_io.dump(team.state), shape)
            self.assertNotIn('resumes', state_io.dump(team.state), shape)
            died(team, leaf)
            again = reopened(team.relay)
            self.assertEqual(again.state.failures, team.state.failures, shape)
            self.assertEqual(state_io.dump(again.state), state_io.dump(team.state), shape)
            again.retry(team.now)
            self.assertIn('is still yours', again.next_delivery(leaf, team.now).text, shape)


class ReopenCheckIn(unittest.TestCase):
    """Revision 8 (decision: reopen-check-in): the Resume that ends a reopen's hold checks in at once on each member cut
    off in its work."""
    SHAPES = (('pair', 'orchestrator', 'coder'), ('three', 'orchestrator', 'coder'), ('four', 'auditor', 'coder'))

    def reopen(self, team):
        """As the runtime does it: a running relay pauses, open turns are gone; then the human's Resume."""
        team.relay.pause('the workspace was reopened', team.now, {})
        team.running.clear()
        team.now += 60
        return team.relay.resume(team.now) + comeback.reopened(team.relay, team.now, {})

    def idle(self, shape, lead, leaf, **kwargs):
        """The leaf holds MARK-R, its turn with it over."""
        team = h.Team(shape, **kwargs)
        team.got(lead)
        team.say(lead, f'PAIR-REQUEST {leaf}\nRun the export. MARK-R')
        team.got(leaf)
        team.say(leaf, 'PAIR-NOTHING')
        return team, team.item('MARK-R')

    def checkins(self, team, role):
        return [m.body for m in queued(team, role) if m.kind == 'check-in']

    def test_the_holder_is_asked_at_once_and_the_five_minutes_start_again(self):
        for shape, lead, leaf in self.SHAPES:
            with self.subTest(shape):
                team, item = self.idle(shape, lead, leaf)
                out = self.reopen(team)
                self.assertEqual([o.role for o in out if o.what == 'check-in'].count(leaf), 1)
                [words] = self.checkins(team, leaf)
                self.assertTrue(words.startswith(f'Check-in on #{item.number}: you hold it'), words)
                self.assertNotIn('MARK-R', words)                      # never the request again
                if lead == 'orchestrator':
                    self.assertEqual(queued(team, lead), [])           # it holds the task its request covers
                self.assertEqual(team.state.incidents[item.number].stage, 1)
                team.got(leaf)
                team.say(leaf, 'PAIR-NOTHING')
                team.later(4, busy={})
                self.assertEqual(self.checkins(team, leaf), [])
                team.later(2, busy={})
                [words] = self.checkins(team, leaf)
                self.assertTrue(words.startswith(f'Second check-in on #{item.number}'), words)

    def test_a_relay_on_earlier_rules_is_not_asked(self):
        for shape, lead, leaf in self.SHAPES:
            with self.subTest(shape):
                team, _ = self.idle(shape, lead, leaf, rules=7)
                self.reopen(team)
                self.assertEqual(self.checkins(team, leaf), [])

    def test_a_member_with_its_own_time_or_word_on_the_way_is_left_to_it(self):
        for shape, lead, leaf in self.SHAPES:
            with self.subTest((shape, 'its PAIR-WAIT, already over')):
                team, item = self.idle(shape, lead, leaf)
                team.say(leaf, f'PAIR-WAIT #{item.number} 30m', origin='auto')
                team.now += 3600
                self.reopen(team)
                self.assertEqual(self.checkins(team, leaf), [])
                team.later(0, busy={})
                self.assertIn('wake', [m.kind for m in queued(team, leaf)])
            with self.subTest((shape, 'a message queued for it')):
                team, _ = self.idle(shape, lead, leaf)
                mail.queue(team.state, leaf, 'relay', 'fyi', 'The file arrived.', team.now)
                self.reopen(team)
                self.assertEqual(self.checkins(team, leaf), [])
            with self.subTest((shape, 'its turn with the human')):
                team, _ = self.idle(shape, lead, leaf)
                team.relay.pause('the workspace was reopened', team.now, {})
                team.relay.resume(team.now)
                self.assertNotIn(leaf, [o.role for o in comeback.reopened(team.relay, team.now, {leaf: True})])

    def test_a_member_whose_question_is_open_is_not_asked_blocking_or_not(self):
        for blocking in (True, False):
            with self.subTest(blocking=blocking):
                team = h.Team('pair')
                team.got('orchestrator')
                team.say('orchestrator', 'PAIR-ASK\nWhich sample, the December one?')
                [question] = team.state.questions.values()
                question.blocking = blocking
                self.reopen(team)
                self.assertEqual(self.checkins(team, 'orchestrator'), [])

    def test_a_member_already_asked_twice_is_asked_once_and_spends_nothing(self):
        for shape, lead, leaf in self.SHAPES:
            with self.subTest(shape):
                team, item = self.idle(shape, lead, leaf)
                team.later(1, busy={})
                for _ in range(2):                  # the ladder's two check-ins of the holder
                    team.later(6, busy={})
                    team.got(leaf)
                    team.say(leaf, 'PAIR-NOTHING')
                self.assertEqual(team.state.incidents[item.number].stage, 2)
                self.reopen(team)
                self.assertEqual(len(self.checkins(team, leaf)), 1)
                self.assertEqual(team.state.incidents[item.number].stage, 2)
                team.now += 60
                team.relay.pause('paused from the relay controls', team.now, {})
                team.now += 60
                team.relay.resume(team.now)         # a real unpause drops the queued check-in and gives back its rung
                self.assertEqual(self.checkins(team, leaf), [])
                self.assertEqual(team.state.incidents[item.number].stage, 2)

    def test_reopened_twice_before_it_was_typed_it_is_still_one_check_in(self):
        for shape, lead, leaf in self.SHAPES:
            with self.subTest(shape):
                team, item = self.idle(shape, lead, leaf)
                self.reopen(team)
                team.now += 60
                self.reopen(team)
                self.assertEqual(len(self.checkins(team, leaf)), 1)
                self.assertEqual(team.state.incidents[item.number].stage, 1)


if __name__ == '__main__':
    unittest.main()
