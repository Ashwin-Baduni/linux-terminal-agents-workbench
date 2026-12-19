#!/usr/bin/env python3
"""The shapes (topology.py): every derived table checked against one written here by hand, broken shapes refused
before use, and the protocol number checked before any state exists. Run: tests/run.py protocol, or this directly."""
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import protocol_harness as h  # noqa: E402

h.stage_or_rerun()
from wb_relay.protocol import ProtocolError  # noqa: E402
from wb_relay.protocol.topology import Topology  # noqa: E402

# Written by hand from the design: who reaches whom, and who is asked, in order, about a stalled item.
PARTNERS = {'pair': {'orchestrator': ('coder',), 'coder': ('orchestrator',)},
            'three': {'orchestrator': ('researcher', 'coder'), 'researcher': ('orchestrator',),
                      'coder': ('orchestrator',)},
            'four': {'orchestrator': ('researcher', 'auditor'), 'researcher': ('orchestrator',),
                     'auditor': ('orchestrator', 'coder'), 'coder': ('auditor',)},
            'lead-worker-checker': {'lead': ('checker',), 'checker': ('lead', 'worker'), 'worker': ('checker',)}}
LADDER = {('pair', 'coder'): ('coder', 'coder', 'orchestrator', 'human'),
          ('pair', 'orchestrator'): ('orchestrator', 'orchestrator', 'human'),
          ('three', 'researcher'): ('researcher', 'researcher', 'orchestrator', 'human'),
          ('three', 'coder'): ('coder', 'coder', 'orchestrator', 'human'),
          ('three', 'orchestrator'): ('orchestrator', 'orchestrator', 'human'),
          ('four', 'coder'): ('coder', 'coder', 'auditor', 'orchestrator', 'human'),
          ('four', 'researcher'): ('researcher', 'researcher', 'orchestrator', 'human'),
          ('lead-worker-checker', 'worker'): ('worker', 'worker', 'checker', 'lead', 'human')}
HUBS = {'pair': ('orchestrator',), 'three': ('orchestrator',), 'four': ('orchestrator', 'auditor'), 'lead-worker-checker': ('lead', 'checker')}


class Shapes(unittest.TestCase):
    def test_partners_hubs_and_ladders_match_the_tables(self):
        for shape, table in PARTNERS.items():
            topo = h.topology.get(shape)
            self.assertEqual({role: topo.partners(role) for role in topo.order}, table, shape)
            self.assertEqual(topo.hubs, HUBS[shape], shape)
        for (shape, role), chain in LADDER.items():
            self.assertEqual(h.topology.get(shape).levels(role), chain, (shape, role))

    def test_the_way_round_a_missing_link(self):
        four = h.topology.get('four')
        self.assertEqual((four.path('orchestrator', 'coder'), four.path('coder', 'orchestrator'),
                          four.path('researcher', 'coder')), ('auditor', 'auditor', 'orchestrator'))

    def test_who_may_accept(self):
        four = h.topology.get('four')
        self.assertTrue(four.may_accept('auditor', 'auditor', 'coder'))        # the issuer
        self.assertTrue(four.may_accept('orchestrator', 'auditor', 'coder'))   # above both
        self.assertFalse(four.may_accept('researcher', 'auditor', 'coder'))
        self.assertFalse(four.may_accept('coder', 'auditor', 'coder'))

    def test_broken_shapes_are_refused(self):
        broken = {
            'a cycle': Topology('x', ('a', 'b', 'c'), (('b', 'c'), ('c', 'b'))),
            'a role without a lead': Topology('x', ('a', 'b', 'c'), (('b', 'a'),)),
            'a lead outside the shape': Topology('x', ('a', 'b'), (('b', 'z'),)),
            'the same role twice': Topology('x', ('a', 'a'), (('a', 'a'),)),
            'a planner with no plan holder': Topology('x', ('a', 'b'), (('b', 'a'),), planner='a'),
            'an unlinked planner': Topology('x', ('a', 'b', 'c'), (('b', 'a'), ('c', 'b')), planner='a', plan_holder='c'),
            'a role called human': Topology('x', ('a', 'human'), (('human', 'a'),)),
            'one role only': Topology('x', ('a',), ()),
        }
        for why, topo in broken.items():
            with self.assertRaises(ProtocolError, msg=why):
                topo.validate()
        with self.assertRaises(ProtocolError):
            h.topology.get('three-in-a-row')

    def test_members_need_distinct_names_for_their_own_roles(self):
        four = h.topology.get('four')
        self.assertEqual(h.topology.members(four)['coder'], 'Agent 4')
        with self.assertRaises(ProtocolError):
            h.topology.members(four, {'coder': 'Agent 1'})  # the orchestrator's default name
        with self.assertRaises(ProtocolError):
            h.topology.members(four, {'worker': 'Agent 9'})

    def test_an_unknown_protocol_is_refused_before_any_state_exists(self):
        with self.assertRaises(ProtocolError) as refused:
            h.Relay('four', protocol=7)
        self.assertIn('protocol 7', str(refused.exception))
        with self.assertRaises(ProtocolError):
            h.Relay('five')


if __name__ == '__main__':
    unittest.main(verbosity=2)
