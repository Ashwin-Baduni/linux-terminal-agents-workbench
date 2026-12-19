#!/usr/bin/env python3
"""The relay of three through the real version 4 runtime (decision: relay-of-three): the members join, the orchestrator
asks the researcher for a number and hands the coder a plan on it, the coder's progress leaves the plan open and its
result closes it, the orchestrator ends the relay; a message to the sibling is held and never typed; the status names
the shape and its three members. Run: tests/run.py relay, or this file directly."""
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import runtime_harness as rh  # noqa: E402

rh.stage_or_rerun()


class ThreeRuns(unittest.TestCase):
    def team(self):
        team = rh.Team(self, 'three')
        team.ready()
        team.take('orchestrator')          # its turn with the task
        return team

    def test_a_job_through_the_researcher_and_a_plan_to_the_coder(self):
        team = self.team()
        self.assertEqual(team.status()['mode'], 'running')
        self.assertEqual(team.state.rules, 3)
        team.reply('orchestrator', 'PAIR-REQUEST researcher\nHow many sides has a hexagon? MARK-Q')
        team.take('researcher')
        asked = team.item('MARK-Q')
        team.reply('researcher', f'PAIR-REPLY #{asked.number}\n6 sides.')
        self.assertNotEqual(team.item('MARK-Q').state, 'open')
        team.take('orchestrator')
        team.reply('orchestrator', 'PAIR-HANDOFF\nPlan: multiply 6 by 7 and check it. MARK-P')
        team.take('coder')
        plan = team.item('MARK-P')
        self.assertEqual((plan.kind, plan.holder), ('plan', 'coder'))
        team.reply('coder', 'Working on it: the product is computed, the check runs next.')
        self.assertEqual(team.item('MARK-P').state, 'open')      # progress leaves the plan open
        team.take('orchestrator')
        team.reply('orchestrator', 'PAIR-NOTHING')
        team.take('coder')
        team.reply('coder', f'PAIR-RESULT #{plan.number}\n42, checked twice.')
        self.assertNotEqual(team.item('MARK-P').state, 'open')
        team.take('orchestrator')
        team.reply('orchestrator', 'PAIR-DONE\nThe answer is 42.')
        self.assertEqual(team.status()['mode'], 'stopped')
        self.assertIn('42', team.strip())

    def test_a_message_to_the_sibling_is_held_and_never_typed(self):
        team = self.team()
        team.reply('orchestrator', 'PAIR-REQUEST researcher\nFind the sample. MARK-F')
        team.take('researcher')
        team.new()
        team.reply('researcher', 'PAIR-REQUEST coder\nPlease load it. MARK-SIB')
        self.assertFalse([t for t in team.typed('coder') if 'MARK-SIB' in t])
        self.assertTrue([t for t in team.new('researcher') if 'no link to the coder' in t])

    def test_the_status_names_the_shape_and_its_members(self):
        team = self.team()
        status = team.status()
        self.assertEqual(status.get('shape'), 'three')
        self.assertEqual(set(team.state.ready), {'orchestrator', 'researcher', 'coder'})


if __name__ == '__main__':
    unittest.main()
