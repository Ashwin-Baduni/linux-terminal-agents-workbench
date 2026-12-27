#!/usr/bin/env python3
"""Revision 9 (decision: rules-revision-9), in every shape, driven by hand with a fake clock: a brief that was lost
comes again when the person's own turn with its member ends; a note on an item that was just closed is delivered; a bare
PAIR-NOTHING under a real part says nothing more. Run: tests/run.py protocol, or this file directly."""
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import protocol_harness as h  # noqa: E402

h.stage_or_rerun()
from wb_relay.protocol import Relay, types  # noqa: E402

SIGNED_OUT = 'oauth_org_not_allowed'


class Start:
    """One relay before it runs: every brief typed, nobody ready yet."""

    def __init__(self, shape, rules=None):
        """rules: None for a new relay's, the newest."""
        self.now = 0.0
        self.relay = Relay(shape, None, folder=f'{h.FOLDER}/v4/{shape}', **({'rules': rules} if rules else {}))
        self.state, self.order = self.relay.state, self.relay.topo.order
        self.relay.setup({role: f'brief for the {role}' for role in self.order}, '', 0.0)

    def type(self, role):
        delivery = self.relay.next_delivery(role, self.now, False)
        if delivery:
            self.relay.delivery_started(delivery.id, self.now)
        return delivery

    def fail(self, role):
        """The turn the brief started stops on a sign-in error."""
        delivery = self.type(role)
        return self.relay.turn_failed(role, self.now, SIGNED_OUT, delivery=delivery.id, retry_at=None)

    def talk(self, role, said='Signed in.'):
        """The person types to the member and its turn ends."""
        self.relay.human_typed(role, 'say ready', self.now)
        return self.relay.turn_ended(role, said, self.now, origin='you')

    def briefs(self, role):
        return [m for m in self.state.messages.values() if m.to == role and m.kind == 'brief' and m.state == 'queued']

    def join(self, role):
        delivery = self.type(role)
        return delivery and self.relay.turn_ended(role, 'READY', self.now, delivery=delivery.id)


class LostBrief(unittest.TestCase):
    def test_talking_to_a_member_whose_brief_failed_sends_it_again_and_the_relay_starts(self):
        for shape in h.SHAPES:
            with self.subTest(shape):
                start = Start(shape)
                for role in start.order:
                    start.fail(role)
                self.assertEqual(start.relay.status()['retry'], list(start.order))
                for role in start.order:
                    out = start.talk(role, 'READY')
                    self.assertEqual([(o.what, o.detail) for o in out],
                                     [('private', 'its brief had not reached it, so it is sent again')])
                    self.assertEqual([m.body for m in start.briefs(role)], [f'brief for the {role}'])
                self.assertEqual((start.state.life, start.state.ready), ('setup', set()))   # READY there joins nobody
                self.assertEqual(start.relay.status()['retry'], [])
                for role in start.order:
                    start.join(role)
                self.assertEqual(start.state.life, 'running')

    def test_one_turn_gives_one_brief_and_a_second_failure_waits_for_you_again(self):
        for shape in h.SHAPES:
            with self.subTest(shape):
                start = Start(shape)
                role = start.order[-1]
                start.fail(role)
                start.talk(role)
                start.talk(role)                                       # one waits already
                self.assertEqual(len(start.briefs(role)), 1)
                out = start.fail(role)                                 # still signed out
                self.assertEqual([o.what for o in out], ['failed'])
                self.assertEqual((start.briefs(role), start.relay.status()['retry']), ([], [role]))
                start.now += 3600
                self.assertEqual((start.relay.tick(start.now, {}), start.briefs(role)), ([], []))
                start.talk(role)
                self.assertEqual(len(start.briefs(role)), 1)

    def test_try_again_during_your_turn_is_done_when_that_turn_ends(self):
        for shape in h.SHAPES:
            with self.subTest(shape):
                start = Start(shape)
                role = start.order[0]
                start.fail(role)
                start.relay.human_typed(role, 'say ready', 1.0)
                out = start.relay.retry(2.0, mid={role})
                self.assertEqual([o.detail for o in out], [f'waits for the end of your turn with the {role}'])
                self.assertEqual(start.briefs(role), [])
                start.relay.turn_ended(role, 'Ready.', 3.0, origin='you')
                self.assertEqual(len(start.briefs(role)), 1)

    def test_nothing_else_of_your_turn_moves_before_the_relay_runs(self):
        for shape in h.SHAPES:
            with self.subTest(shape):
                start = Start(shape)
                done, role = start.order[0], start.order[-1]
                start.join(done)
                self.assertEqual([o.what for o in start.talk(done)], ['ignored'])      # ready: nothing is owed
                self.assertEqual(start.briefs(done), [])
                self.assertEqual([o.what for o in start.talk(role)], ['ignored'])      # its brief still waits
                self.assertEqual(len(start.briefs(role)), 1)
                start.type(role)
                before = len(start.state.messages)
                # The brief is in flight now; what a turn of yours says for the team still moves nothing here.
                start.relay.turn_ended(role, f'PAIR-NOTE\nMARK\n---\nPAIR-FYI {done}\nMARK', 1.0, origin='you',
                                       settle=False)
                self.assertEqual((len(start.state.messages), start.state.notes), (before, []))

    def test_a_turn_the_relay_did_not_see_start_sends_no_brief(self):
        for shape in h.SHAPES:
            with self.subTest(shape):
                start = Start(shape)
                role = start.order[-1]
                start.fail(role)
                start.relay.turn_ended(role, 'Ready.', 1.0, origin='you', settle=False)
                self.assertEqual(start.briefs(role), [])
                self.assertEqual(start.relay.status()['retry'], [role])

    def test_a_relay_on_earlier_rules_still_waits_for_resume(self):
        for shape in h.SHAPES:
            with self.subTest(shape):
                start = Start(shape, rules=8)
                role = start.order[-1]
                start.fail(role)
                self.assertEqual([o.what for o in start.talk(role)], ['ignored'])
                self.assertEqual(start.briefs(role), [])


def closed_request(shape, rules=None):
    """The top asked a member it is linked to, and the answer came: (team, top, member, the number)."""
    team = h.Team(shape, rules=rules)
    top = team.topo.top
    other = team.topo.partners(top)[-1]
    team.got(top)
    team.say(top, f'PAIR-REQUEST {other}\nCheck the loader. MARK-R')
    number = team.item('MARK-R').number
    team.got(other)
    team.say(other, f'PAIR-REPLY #{number}\nIt works.')
    return team, top, other, number


class NoteOnAClosedItem(unittest.TestCase):
    def test_the_note_is_delivered_says_the_item_is_closed_and_opens_nothing(self):
        for shape in h.SHAPES:
            for word in ('FYI', 'NOW'):
                with self.subTest((shape, word)):
                    team, top, other, number = closed_request(shape)
                    items = {i.number: i.state for i in team.state.items.values()}
                    out = team.say(top, f'PAIR-{word} {other} #{number}\nOne more thing. MARK-F', 'auto')
                    self.assertEqual(team.held(out), [])
                    sent = next(m for m in team.state.messages.values() if 'MARK-F' in m.body)
                    self.assertEqual((sent.to, sent.about), (other, number))
                    self.assertNotIn(sent.kind, types.EXPECTS_REPLY)
                    self.assertIn(f'about #{number} · it is already closed, no reply expected', sent.what)
                    self.assertIn('MARK-F', team.got(other))
                    self.assertEqual({i.number: i.state for i in team.state.items.values()}, items)

    def test_a_withdrawn_request_too(self):
        for shape in h.SHAPES:
            with self.subTest(shape):
                team = h.Team(shape)
                top = team.topo.top
                other = team.topo.partners(top)[-1]
                team.got(top)
                team.say(top, f'PAIR-REQUEST {other}\nCheck the loader. MARK-R')
                number = team.item('MARK-R').number
                team.say(top, f'PAIR-CANCEL #{number}', 'auto')
                out = team.say(top, f'PAIR-FYI {other} #{number}\nNever mind the loader.', 'auto')
                self.assertEqual(team.held(out), [])

    def test_a_number_that_was_never_between_the_two_is_still_refused(self):
        for shape in h.SHAPES:
            with self.subTest(shape):
                team, top, other, number = closed_request(shape)
                for wrong in (1, number + 40):                     # 1: the human's task, never this member's
                    out = team.say(top, f'PAIR-FYI {other} #{wrong}\nMARK-W', 'auto')
                    self.assertEqual([o.detail for o in team.held(out)],
                                     [f'PAIR-FYI {other} #{wrong}: #{wrong} is not an item you hold from the {other} or '
                                      'gave it'])
                self.assertFalse([m for m in team.state.messages.values() if m.body == 'MARK-W'])

    def test_a_relay_on_earlier_rules_refuses_it_as_before(self):
        for shape in h.SHAPES:
            with self.subTest(shape):
                team, top, other, number = closed_request(shape, rules=8)
                out = team.say(top, f'PAIR-FYI {other} #{number}\nOne more thing.', 'auto')
                self.assertEqual(len(team.held(out)), 1)


class ClosingNothing(unittest.TestCase):
    def ask(self, shape, reply, rules=None):
        team = h.Team(shape, rules=rules)
        top = team.topo.top
        other = team.topo.partners(top)[-1]
        team.got(top)
        return team, team.say(top, reply.format(other=other))

    def test_under_a_real_part_it_is_dropped_with_or_without_the_line(self):
        for shape in h.SHAPES:
            for end in ('\n\nPAIR-NOTHING', '\nPAIR-NOTHING.', '\n---\nPAIR-NOTHING', '\n**PAIR-NOTHING**\n\n'):
                with self.subTest((shape, end)):
                    team, out = self.ask(shape, 'PAIR-REQUEST {other}\nCheck it. MARK-R' + end)
                    self.assertEqual(team.held(out), [])
                    self.assertEqual(team.item('MARK-R').body, 'Check it. MARK-R')

    def test_a_workers_reply_closes_its_request_without_the_closing_word(self):
        for shape in h.SHAPES:
            with self.subTest(shape):
                team = h.Team(shape)
                top = team.topo.top
                other = team.topo.partners(top)[-1]
                team.got(top)
                team.say(top, f'PAIR-REQUEST {other}\nCheck it. MARK-R')
                item = team.item('MARK-R')
                team.got(other)
                team.say(other, f'PAIR-REPLY #{item.number}\nIt works. MARK-A\nPAIR-NOTHING')
                self.assertEqual(item.state, 'answered')
                self.assertEqual([m.body for m in team.state.messages.values() if 'MARK-A' in m.body],
                                 ['It works. MARK-A'])

    def test_with_text_under_it_or_in_the_middle_it_is_still_held(self):
        part = 'PAIR-REQUEST {other}\nCheck it. MARK-R\n'
        wrong = (part + 'PAIR-NOTHING\nand one more thing', part + 'PAIR-NOTHING\n```\ncode\n```',
                 part + 'PAIR-NOTHING: all is well', part + 'PAIR-NOTHING\n---\nPAIR-NOTE\nAll is well.',
                 'PAIR-NOTHING\n---\nPAIR-NOTE\nAll is well.', 'PAIR-NOTHING\nPAIR-NOTHING')
        for shape in h.SHAPES:
            for reply in wrong:
                with self.subTest((shape, reply)):
                    team, out = self.ask(shape, reply)
                    self.assertEqual(len(team.held(out)), 1, out)

    def test_a_relay_on_earlier_rules_holds_it_as_before(self):
        for shape in h.SHAPES:
            with self.subTest(shape):
                team, out = self.ask(shape, 'PAIR-REQUEST {other}\nCheck it.\nPAIR-NOTHING', rules=8)
                self.assertEqual(len(team.held(out)), 1)


if __name__ == '__main__':
    unittest.main(verbosity=2)
