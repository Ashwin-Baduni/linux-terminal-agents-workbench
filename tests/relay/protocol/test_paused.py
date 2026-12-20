#!/usr/bin/env python3
"""A paused relay types nothing but the checkpoint it asked for (decision: a-paused-relay-types-its-checkpoint), in
every shape, driven by hand with a fake clock: the checkpoint goes out bare; a brief queued by a compaction, a clear or
before the pause waits in the saved state and is typed once on Resume, with what the member then holds; repeated
compactions and clears merge; Resume then Pause again carries no resume remark beside the order to stop.
Run: tests/run.py protocol, or this file directly."""
import json
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import protocol_harness as h  # noqa: E402

h.stage_or_rerun()
from wb_relay.protocol import mail, notes, state_io  # noqa: E402


def team_with_work(shape):
    """The top has given its first child one request (MARK-W); that turn has ended, so everyone is between turns."""
    team = h.Team(shape)
    top = team.topo.top
    child = team.topo.children(top)[0]
    team.got(top)
    team.say(top, f'PAIR-REQUEST {child}\nLook at the loader. MARK-W')
    team.got(child)
    team.say(child, 'PAIR-NOTHING')
    return team, top, child


def nothing_typed(team):
    """Every member's next delivery, while paused: the ones that would be typed (none is started)."""
    out = {}
    for role in team.topo.order:
        found = team.relay.next_delivery(role, team.now, False)
        if found is not None:
            out[role] = found
    return out


def queued(team, role, kind=None):
    return [m for m in team.state.messages.values() if m.to == role and m.state == 'queued' and (kind is None or m.kind == kind)]


def reopened(team):
    relay = h.Relay.restore(json.loads(json.dumps(state_io.dump(team.relay.state))), team.relay.folder)
    team.relay, team.state = relay, relay.state
    return team


class Paused(unittest.TestCase):
    def test_no_checkpoint_due_types_nothing(self):
        for shape in h.SHAPES:
            team, top, child = team_with_work(shape)
            out = team.relay.pause('a test pause', team.now, {})
            self.assertEqual(out[0].detail, 'nobody was in a turn', shape)
            for role in team.topo.order:
                team.relay.compacted(role, team.now, mid_turn=False)   # every member compacted between turns
            self.assertEqual(nothing_typed(team), {}, shape)
            team.later(30, busy={})
            self.assertEqual(nothing_typed(team), {}, shape)

    def test_a_checkpoint_goes_out_bare_and_alone(self):
        for shape in h.SHAPES:
            team, top, child = team_with_work(shape)
            team.relay.compacted(child, team.now, mid_turn=True)      # a reminder is owed to the child
            team.state.prefaces.setdefault(child, []).append('a remark that rides on the next delivery')
            team.relay.pause('a test pause', team.now, {child: True})
            team.relay.compacted(top, team.now, mid_turn=False)       # a brief for the top waits
            typed = nothing_typed(team)
            self.assertEqual(list(typed), [child], shape)
            delivery = typed[child]
            message = team.state.messages[delivery.messages[0]]
            self.assertEqual(message.kind, 'checkpoint', shape)
            self.assertEqual(delivery.text, notes.bracket(team.state, message) + '\n\n' + message.body, shape)
            self.assertEqual((delivery.prefaces, delivery.reminder), ((), False), shape)
            team.relay.delivery_started(delivery.id, team.now)
            team.relay.turn_ended(child, 'Done: nothing runs. Resume from the loader.', team.now, origin='relay',
                                  delivery=delivery.id)
            self.assertEqual(team.state.pause['in'], [child], shape)
            self.assertIn(child, team.state.remind, shape)            # still owed, for after Resume
            self.assertIn('a remark that rides on the next delivery', team.state.prefaces[child], shape)

    def test_repeated_compaction_gives_one_brief_on_resume(self):
        for shape in h.SHAPES:
            team, top, child = team_with_work(shape)
            team.relay.pause('a test pause', team.now, {})
            for _ in range(3):
                team.relay.compacted(child, team.now, mid_turn=False)
            self.assertEqual(len(queued(team, child, 'brief')), 1, shape)
            self.assertEqual(nothing_typed(team), {}, shape)
            team.relay.resume(team.now)
            first = team.got(child)
            number = team.item('MARK-W').number
            self.assertIn(notes.AGAIN, first, shape)
            self.assertIn(f'(You hold: #{number}.)', first, shape)     # what it holds when it is typed
            team.say(child, 'READY')
            self.assertEqual(queued(team, child, 'brief'), [], shape)

    def test_a_double_clear_gives_one_brief_and_one_restatement(self):
        for shape in h.SHAPES:
            team, top, child = team_with_work(shape)
            team.relay.pause('a test pause', team.now, {})
            team.relay.cleared(child, team.now)
            team.relay.compacted(child, team.now, mid_turn=False)
            team.relay.cleared(child, team.now)
            self.assertEqual([m.kind for m in queued(team, child)], ['brief', 'reconcile'], shape)
            self.assertEqual(nothing_typed(team), {}, shape)
            team.relay.resume(team.now)
            self.assertIn(notes.CLEARED, team.got(child), shape)

    def test_a_brief_queued_just_before_the_pause_waits(self):
        for shape in h.SHAPES:
            team, top, child = team_with_work(shape)
            team.relay.compacted(child, team.now, mid_turn=False)
            team.relay.pause('a test pause', team.now, {})
            self.assertEqual(nothing_typed(team), {}, shape)
            team.relay.resume(team.now)
            self.assertIn(notes.AGAIN, team.got(child), shape)

    def test_resume_then_pause_again_says_nothing_of_the_resume(self):
        for shape in h.SHAPES:
            team, top, child = team_with_work(shape)
            team.relay.pause('first pause', team.now, {})
            team.relay.resume(team.now)                    # the child holds work: it is owed one resume remark
            team.relay.pause('second pause', team.now, {child: True})
            delivery = nothing_typed(team)[child]
            self.assertNotIn(notes.RESUMED, delivery.text, shape)
            self.assertNotIn('(Relay:', delivery.text, shape)
            self.assertEqual(len(delivery.messages), 1, shape)

    def test_the_saved_state_keeps_the_deferred_brief(self):
        for shape in h.SHAPES:
            team, top, child = team_with_work(shape)
            team.relay.pause('a test pause', team.now, {})
            team.relay.compacted(child, team.now, mid_turn=False)
            reopened(team)
            self.assertEqual(nothing_typed(team), {}, shape)
            team.relay.resume(team.now)
            self.assertIn(notes.AGAIN, team.got(child), shape)

    def test_the_person_typing_to_a_paused_member_starts_nothing_else(self):
        for shape in h.SHAPES:
            team, top, child = team_with_work(shape)
            team.relay.pause('a test pause', team.now, {})
            team.relay.compacted(child, team.now, mid_turn=False)
            team.relay.human_typed(child, 'a made-up question from the person', team.now)
            team.relay.turn_ended(child, 'a made-up answer', team.now, origin='auto')
            self.assertEqual(nothing_typed(team), {}, shape)

    def test_a_late_stop_while_paused_types_nothing(self):
        for shape in h.SHAPES:
            team, top, child = team_with_work(shape)
            mail.queue(team.state, top, 'relay', 'fyi', 'A made-up note for the top.', team.now)
            team.got(top)                                   # a relay turn runs when the pause comes
            running = team.running.pop(top)
            team.relay.pause('a test pause', team.now, {top: True})
            team.relay.turn_ended(top, 'PAIR-NOTHING', team.now + 5, origin='relay', delivery=running.id)
            typed = nothing_typed(team)
            self.assertEqual(list(typed), [top], shape)
            self.assertEqual(team.state.messages[typed[top].messages[0]].kind, 'checkpoint', shape)

    def test_a_member_still_being_set_up_gets_its_brief(self):
        for shape in h.SHAPES:
            relay = h.Relay(shape, None, folder=f'{h.FOLDER}/v4/{shape}')
            relay.setup({role: f'brief for the {role}' for role in relay.topo.order}, 'Build the loader.', 0.0)
            relay.pause('a test pause during setup', 0.0, {})
            first = relay.topo.order[0]
            delivery = relay.next_delivery(first, 0.0, False)
            self.assertIsNotNone(delivery, shape)
            self.assertEqual(relay.state.messages[delivery.messages[0]].kind, 'brief', shape)


if __name__ == '__main__':
    unittest.main(verbosity=2)
