#!/usr/bin/env python3
"""The relay's state as plain data and back (state_io), for every topology: what dump gives is JSON, load gives the
same State, dump of that is the same data, and a relay restored from it does what the live one does on the next
events. Run: tests/run.py protocol, or this file directly."""
import json
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import protocol_harness as h  # noqa: E402

h.stage_or_rerun()
from wb_relay.protocol import ProtocolError, state_io  # noqa: E402


def busy_team(shape):
    """A team whose state holds something in every field: items, mail, deliveries of each kind, a draft, a question,
    waits and a retry, an incident, prefaces, a reminder owed, a note, loops and one-off notices."""
    team = h.Team(shape)
    topo = team.topo
    top, child = topo.top, topo.children(topo.top)[0]
    leaf = topo.leaves[-1]
    lead = topo.lead(leaf)
    team.got(top)
    team.say(top, f'PAIR-REQUEST {child}\nCheck the input. MARK-C\n---\nPAIR-NOTE\nI chose the sample. MARK-N')
    if lead != top:
        team.say(lead, f'PAIR-REQUEST {leaf}\nRun the export. MARK-R')
    team.got(leaf)
    team.say(leaf, 'Half done.\nPAIR-WAIT 20m')                      # a wait
    team.say(leaf, 'PAIR-FYI Agent 99\nDone. MARK-BAD')              # a held draft and its repair note
    team.say(top, 'PAIR-ASK\nShould archived rows count?')          # a question
    started = team.relay.next_delivery(leaf, team.now)
    team.relay.delivery_started(started.id, team.now)
    team.relay.turn_failed(leaf, team.now, 'rate_limit', delivery=started.id, retry_at=team.now + 300)  # a retry
    team.relay.compacted(child, team.now, mid_turn=True)            # a reminder owed
    team.later(31, busy={})                                         # the ladder: incidents and check-ins
    team.say(leaf, 'Still running.\nPAIR-WAIT 40m')                  # timers not due yet: a wait and a retry
    team.relay.turn_failed(child, team.now, 'rate_limit', retry_at=team.now + 900)
    team.state.loops.add(frozenset((top, child)))
    team.state.told.add(('uncertain', 7))
    return team


def round_trip(data):
    """dump's data as the journal would keep it: through JSON text."""
    return json.loads(json.dumps(data, sort_keys=True))


class Data(unittest.TestCase):
    def test_dump_is_json_and_load_gives_the_same_state(self):
        for shape in h.SHAPES:
            state = busy_team(shape).state
            data = state_io.dump(state)
            self.assertEqual(round_trip(data), data, shape)  # nothing JSON would change
            loaded = state_io.load(round_trip(data))
            self.assertEqual(loaded, state, shape)
            self.assertEqual(state_io.dump(loaded), data, shape)

    def test_every_field_of_the_state_is_in_the_data(self):
        state = busy_team('four').state
        data = state_io.dump(state)
        for name in ('items', 'messages', 'deliveries', 'drafts', 'questions', 'timers', 'incidents', 'talk', 'loops',
                     'told', 'notes', 'remind', 'ready', 'counters', 'members', 'briefs'):
            self.assertTrue(data[name], name)

    def test_the_brief_repeats_and_pauses_round_trip_and_older_data_loads_without_them(self):
        for shape in h.SHAPES:
            state = busy_team(shape).state
            role = h.topology.get(shape).order[-1]
            state.brief_tries[role], state.brief_paused = 1, {role}
            data = state_io.dump(state)
            self.assertEqual((data['brief_tries'], data['brief_paused']), ({role: 1}, [role]), shape)
            self.assertEqual(state_io.load(round_trip(data)), state, shape)
            older = {k: v for k, v in data.items() if k not in ('brief_tries', 'brief_paused')}
            loaded = state_io.load(round_trip(older))
            self.assertEqual((loaded.brief_tries, loaded.brief_paused), ({}, set()), shape)

    def test_data_of_another_format_or_protocol_is_refused(self):
        data = state_io.dump(h.Team('pair').state)
        for change in ({'format': 99}, {'protocol': 3}, {'messages': [{'id': 1, 'unknown': True}]}):
            with self.subTest(change=change), self.assertRaises(ProtocolError):
                state_io.load({**data, **change})


class Restore(unittest.TestCase):
    def steps(self, topo):
        """The next events, the same for the live relay and the restored one."""
        top, child, leaf = topo.top, topo.children(topo.top)[0], topo.leaves[-1]

        def deliver(relay, role, now):
            delivery = relay.next_delivery(role, now)
            if delivery is None:
                return None
            relay.delivery_started(delivery.id, now)
            return delivery

        return [lambda r, now: r.tick(now, {}),
                lambda r, now: [deliver(r, role, now) for role in topo.order],
                lambda r, now: r.turn_ended(child, 'PAIR-NOTHING', now, delivery=_running(r, child)),
                lambda r, now: r.turn_ended(leaf, 'Finished the export.', now, delivery=_running(r, leaf)),
                lambda r, now: r.human_typed(top, 'How is it going?', now, {}),
                lambda r, now: r.turn_ended(top, 'Fine.', now, origin='you'),
                lambda r, now: r.answer('Yes, count them.', now),
                lambda r, now: r.tick(now + 600, {})]

    def test_a_restored_relay_does_what_the_live_one_does_on_the_next_events(self):
        for shape in h.SHAPES:
            live = busy_team(shape).relay
            restored = h.Relay.restore(round_trip(state_io.dump(live.state)), live.folder)
            now = 3000.0
            for step in self.steps(live.topo):
                now += 60
                self.assertEqual(repr(step(restored, now)), repr(step(live, now)), shape)
                self.assertEqual(state_io.dump(restored.state), state_io.dump(live.state), shape)

    def test_restore_refuses_another_protocol_before_building_anything(self):
        data = state_io.dump(h.Team('four').state)
        with self.assertRaises(ProtocolError):
            h.Relay.restore({**data, 'protocol': 5}, h.FOLDER)


def _running(relay, role):
    """The delivery whose turn runs for this member, if any."""
    found = [d.id for d in relay.state.deliveries.values() if d.to == role and d.state == 'started']
    return found[-1] if found else None


if __name__ == '__main__':
    unittest.main(verbosity=2)
