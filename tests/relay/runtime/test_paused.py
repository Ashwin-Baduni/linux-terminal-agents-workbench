#!/usr/bin/env python3
"""A paused relay types nothing but the checkpoint it asked for, through the real version 4 runtime (decision:
a-paused-relay-types-its-checkpoint), in every shape: compactions between turns while paused type nothing, however long
the pause; Resume types the brief once to each compacted member; a checkpoint asked for goes out alone, bare.
Run: tests/run.py relay-runtime, or this file directly."""
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import runtime_harness as rh  # noqa: E402

rh.stage_or_rerun()

SHAPES = tuple(rh.ROLES)


class Paused(unittest.TestCase):
    def control(self, team, command, name):
        team.relay.event_id = f'control:{name}.json'
        team.relay.apply_control(command, {})
        team.step()

    def idle_team(self, shape):
        """Every member ready, the top's task taken and answered with nothing: everyone is between turns."""
        team = rh.Team(self, shape)
        team.ready()
        team.take('orchestrator')
        team.reply('orchestrator', 'PAIR-NOTHING')
        team.later(1, steps=2)
        team.new()
        return team

    def test_compactions_while_paused_type_nothing_and_resume_types_one_brief_each(self):
        for shape in SHAPES:
            with self.subTest(shape=shape):
                team = self.idle_team(shape)
                self.control(team, 'pause', 'pause')
                self.assertEqual(team.status()['mode'], 'paused')
                keys = len(team.transport.keys)
                for role in team.roles:
                    team.hook(role, 'SessionStart', source='compact')
                    team.hook(role, 'SessionStart', source='compact')   # compacted again
                team.later(3600, steps=6)                                  # an hour of ticks while paused
                self.assertEqual((team.new(), len(team.transport.keys)), ([], keys))
                mark = len(team.transport.pasted)
                self.control(team, 'resume', 'resume')
                for role in team.roles:                         # each takes what it is given and replies READY
                    team.step(2)
                    team.take(role)
                    team.reply(role, 'READY')
                team.later(5, steps=3)
                after = team.transport.pasted[mark:]
                for role in team.roles:
                    briefs = [text for to, text in after if to == role and 'compacted' in text]
                    self.assertEqual(len(briefs), 1, (role, [text[:60] for to, text in after if to == role]))

    def test_a_checkpoint_asked_for_goes_out_alone_and_bare(self):
        for shape in SHAPES:
            with self.subTest(shape=shape):
                team = rh.Team(self, shape)
                team.ready()
                team.take('orchestrator')
                worker = {'four': 'researcher'}.get(shape, team.roles[-1])
                team.reply('orchestrator', f'PAIR-REQUEST {worker}\nCount the rows. MARK-R')
                team.step()
                self.assertEqual(team.item('MARK-R').holder, worker)
                team.take(worker)                              # the worker's turn runs when the pause comes
                team.new()
                self.control(team, 'pause', 'pause')
                team.hook('orchestrator', 'SessionStart', source='compact')
                team.reply(worker, 'Still counting.')          # its turn ends; the checkpoint is now due
                team.later(5, steps=3)
                fresh = team.new()
                self.assertEqual(len(fresh), 1, fresh)
                self.assertEqual(team.typed(worker)[-1], fresh[0])
                self.assertNotIn('(Relay:', fresh[0])
                self.assertNotIn('more wait for you', fresh[0])
                self.assertNotIn('[relay → ' + worker + '] Relay reminder', fresh[0])
                self.assertFalse([t for t in fresh if 'compacted' in t])   # the top's brief waits for Resume


if __name__ == '__main__':
    unittest.main(verbosity=2)
