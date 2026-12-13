#!/usr/bin/env python3
"""Route4 as the menu, the hooks, the command line and a sandbox see it, for both shapes: the status contract, the
reference files where the briefs name them, the session's sealed copy of them, and a member the relay launched.

Run: python3 tests/relay/runtime/test_route4.py (a staged home is made for it), in seconds."""
import json
import stat
import unittest

import runtime_harness as h

h.stage_or_rerun()

SHAPES = ('pair', 'four')
WORKER = {'pair': 'coder', 'four': 'researcher'}
CONTRACT = ('shape', 'protocol', 'order', 'question', 'questions', 'notes', 'holds', 'open', 'paused', 'life',
            'end_reason', 'check_ins', 'phase', 'owes')


class Route4(unittest.TestCase):
    def setUp(self):
        self.pair = h.load()

    def team(self, shape, **kwargs):
        team = h.Team(self, shape, pair=self.pair, **kwargs)
        team.pair.codex_server = self.refuse
        return team

    @staticmethod
    def refuse():
        raise ConnectionRefusedError(111, 'no Codex server in a test')

    def test_the_status_holds_what_the_menu_and_hooks_read(self):
        for shape in SHAPES:
            with self.subTest(shape):
                team = self.team(shape)
                team.ready()
                team.step()
                team.take('orchestrator')
                team.reply('orchestrator', 'PAIR-ASK\nWhich sample, the December one?')
                status = team.status()
                for key in CONTRACT + tuple(role + '_ready' for role in team.roles):
                    self.assertIn(key, status)
                self.assertEqual((status['protocol'], status['shape'], status['order'], status['phase']),
                                 (4, shape, list(team.roles), 'running'))
                question = status['question']
                self.assertEqual((question['by'], set(question)), ('orchestrator', {'id', 'by', 'text', 'asked', 'blocking'}))
                self.assertEqual(status['owes'], 'orchestrator')
                route = type(team.route)
                self.assertTrue(route.NUMBERED_QUESTIONS)
                self.assertIn('Which sample', '\n'.join(route.status_notes(status)))
                self.assertEqual(route.control_rows(status)[0][0], 'answer')
                self.assertEqual(route.member_state('orchestrator', status), 'holds the task #1')
                team.relay.event_id = 'control:1.json'
                team.relay.apply_control('answer', {'text': 'The December one.', 'question': question['id']})
                team.step()
                self.assertIn('The December one.', team.last('orchestrator'))

    def test_the_reference_files_are_written_where_missing_and_an_owners_file_is_kept(self):
        for shape in SHAPES:
            with self.subTest(shape):
                from wb_relay.protocol import controls, topology
                team = self.team(shape)
                folder = team.route.reference
                rendered = controls.files(topology.get(shape))
                self.assertEqual({str(p.relative_to(folder)) for p in folder.rglob('*.md')}, set(rendered))
                owned = folder / team.roles[0] / '3-examples.md'
                owned.write_text('My own notes.\n')
                team.close()
                team.open()
                self.assertEqual(owned.read_text(), 'My own notes.\n')
                self.assertEqual(team.route.controls_problem, '')
                brief = team.typed()[0] if team.typed() else type(team.route).launch_brief(json.loads(
                    (team.directory / 'config.json').read_text()), team.roles[0])
                self.assertIn(f'{folder}/{team.roles[0]}/2-your-words.md', brief)

    def test_the_session_keeps_a_sealed_copy_of_its_reference_files(self):
        for shape in SHAPES:
            with self.subTest(shape):
                from wb_relay.protocol import controls, topology
                team = self.team(shape)
                sealed = team.directory / 'controls'
                rendered = controls.files(topology.get(shape))
                found = {str(p.relative_to(sealed)): p for p in sealed.rglob('*.md')}
                self.assertEqual(set(found), set(rendered))
                for name, path in found.items():
                    self.assertEqual(path.read_text(), rendered[name])
                    self.assertEqual(stat.S_IMODE(path.stat().st_mode), 0o444)
                with self.assertRaises(PermissionError):
                    found['README.md'].write_text('changed')
                team.close()
                team.open()
                self.assertEqual(team.route.sealed_problem, '')
                self.assertEqual(found['README.md'].read_text(), rendered['README.md'])

    def test_a_member_the_relay_launched_gets_the_short_brief_once_it_is_up(self):
        for shape in SHAPES:
            with self.subTest(shape):
                team = self.team(shape)
                worker = WORKER[shape]
                team.close()
                config = json.loads((team.directory / 'config.json').read_text())
                config['roles'][worker]['attached'] = False
                (team.directory / 'config.json').write_text(json.dumps(config))
                for name in ('status.json', 'journal-v4.db'):
                    (team.directory / name).unlink(missing_ok=True)
                team.open()
                team.step()
                self.assertIsNone(team.last(worker))   # its session has not started yet
                team.hook(worker, 'SessionStart', source='startup')
                team.step()
                self.assertIn('Your brief is in your instructions', team.last(worker))
                self.assertNotIn('Every word, with examples', team.last(worker))
                system = type(team.route).launch_brief(config, worker)
                self.assertIn('Every word, with examples', system)


if __name__ == '__main__':
    unittest.main(verbosity=2)
