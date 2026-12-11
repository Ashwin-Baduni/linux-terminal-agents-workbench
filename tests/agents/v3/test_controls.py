#!/usr/bin/env python3
"""The texts agents read (controls.py) must teach only what the rules do (2026-12-11: the coder's file said PAIR-FYI
closes a request like plain text does; it does not, and nine requests stayed open in the first real night)."""
import sys
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
import support  # noqa: E402
sys.path.insert(0, str(support.home() / '.local/share/agent-pair/v3'))   # the staged copy
sys.path.insert(0, str(HERE))
import controls  # noqa: E402
import policy  # noqa: E402
import words  # noqa: E402
from test_policy import Team  # noqa: E402


def typed(example):
    return example.split('```')[1].strip()


class Texts(unittest.TestCase):
    def test_every_worked_example_reads_without_a_fault(self):
        for role, cases in controls.EXAMPLES.items():
            for title, body in cases:
                reply = words.read_reply(typed(body))
                self.assertEqual(reply.faults, [], f'{role}: {title}')

    def test_the_false_sentence_is_gone_and_every_file_names_its_words(self):
        files = controls.files()
        text = '\n'.join(files.values())
        self.assertNotIn('plain text does the same', text)
        self.assertNotIn('Agent 4 | coder', text)
        for role in ('coder', 'researcher'):
            self.assertIn('PAIR-REPLY #41', files[f'{role}/2-your-words.md'])
            self.assertIn('an FYI leaves the request open', files[f'{role}/2-your-words.md'])
        for role in policy.ROLES:
            self.assertIn('PAIR-NOTHING', files[f'{role}/2-your-words.md'])

    def test_the_coders_example_does_what_its_text_says(self):
        # "PAIR-REPLY #41 ... --- PAIR-WAIT #43 35m": #41 closes, the wait is on #43.
        t = Team()
        t.plan()
        t.got('auditor')
        a = t.say('auditor', 'PAIR-REQUEST coder\nWrite the report')[0]['number']
        b = t.say('auditor', 'PAIR-REQUEST coder\nTrain T3')[0]['number']
        t.got('coder')
        example = typed(controls.EXAMPLES['coder'][1][1]).replace('#41', f'#{a}').replace('#43', f'#{b}')
        out = t.say('coder', example)
        self.assertEqual([(o['what'], o.get('kind'), o.get('request')) for o in out],
                         [('sent', 'reply', None), ('waiting', None, b)])
        self.assertNotIn((a, 'request', 'coder'), t.open())

    def test_briefs_use_the_live_pane_names(self):
        members = {'orchestrator': 'Agent 4 (Claude)', 'researcher': 'Agent 2 (Codex)', 'auditor': 'Agent 3 (Claude)',
                   'coder': 'Agent 1 (Claude)'}
        brief = controls.brief('coder', members, '/tmp/x')
        self.assertIn('[auditor · Agent 3 → coder · Agent 1 · request #41', brief)
        for role in policy.ROLES:
            self.assertIn('PAIR-NOTHING', controls.brief(role, members, '/tmp/x'))


if __name__ == '__main__':
    unittest.main()
