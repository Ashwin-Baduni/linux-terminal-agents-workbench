#!/usr/bin/env python3
"""Tests for the version-3 reply reader (words.py). Run: tests/run.py four (or run this file directly)"""
import json
import sys
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
import support  # noqa: E402
sys.path.insert(0, str(support.home() / '.local/share/agent-pair/v3'))   # the staged copy
import words  # noqa: E402


def parts(text, **kwargs):
    reply = words.read_reply(text, **kwargs)
    return [(p.word, p.arg, p.body) for p in reply.parts], reply


class Reader(unittest.TestCase):
    def test_every_reply_of_the_measured_test_reads_as_recorded(self):
        # 207 real replies of Haiku 5.5 low and GPT-5.6-Luna low (a measured test of 2026-12-10), with the parse
        # that the measured test scored. A change in the reader that alters any of them must be deliberate.
        fixtures = json.loads((HERE / 'fixtures-bakeoff.json').read_text())
        self.assertGreaterEqual(len(fixtures), 200)
        for fixture in fixtures:
            reply = words.read_reply(fixture['text'])
            self.assertEqual([[p.word, p.arg, p.body] for p in reply.parts], fixture['parts'], fixture['from'])
            self.assertEqual(reply.preamble, fixture['preamble'], fixture['from'])
            self.assertEqual(len(reply.faults), fixture['faults'], fixture['from'])

    def test_a_header_line_then_its_text_or_a_one_line_form(self):
        self.assertEqual(parts('PAIR-REQUEST coder\nCreate alpha.txt.\nReport the path.')[0],
                         [('REQUEST', 'coder', 'Create alpha.txt.\nReport the path.')])
        self.assertEqual(parts('PAIR-REQUEST coder: Create alpha.txt.')[0], [('REQUEST', 'coder', 'Create alpha.txt.')])
        self.assertEqual(parts('PAIR-FYI auditor\n\nUse the December sample.\n')[0], [('FYI', 'auditor', 'Use the December sample.')])

    def test_three_parts_need_a_rule_before_each_further_header(self):
        text = 'PAIR-REQUEST coder\nstep\n---\nPAIR-REQUEST orchestrator\nquestion?\n\n---\n\nPAIR-NOTE\nnote'
        got, reply = parts(text)
        self.assertEqual(got, [('REQUEST', 'coder', 'step'), ('REQUEST', 'orchestrator', 'question?'), ('NOTE', None, 'note')])
        self.assertEqual(reply.faults, [])
        got, reply = parts('PAIR-REQUEST coder\nstep\n\nPAIR-REQUEST orchestrator\nquestion?')
        self.assertEqual(len(reply.faults), 1)  # The second header stands inside the first part.
        self.assertIn('---', reply.faults[0])

    def test_a_rule_inside_a_text_stays_text(self):
        got, reply = parts('PAIR-HANDOFF\nPlan\n\n---\n\nSecond half of the plan')
        self.assertEqual(got, [('HANDOFF', None, 'Plan\n\n---\nSecond half of the plan')])
        self.assertEqual(reply.faults, [])

    def test_small_models_dress_their_headers(self):
        for text in ('**PAIR-REQUEST coder**\nx', '## PAIR-REQUEST coder\nx', 'PAIR-REQUEST: coder\nx', 'PAIR-REQUEST to the coder\nx',
                     'pair-request Coder\nx', 'PAIR_REQUEST coder\nx', 'PAIR-REQUEST coder (Agent 4)\nx', 'PAIR-REQUEST Agent 4\nx',
                     'PAIR-REQUEST coder.\nx', '- PAIR-REQUEST coder\nx', 'PAIR-REQUEST coder · Agent 4\nx'):
            self.assertEqual(parts(text)[0], [('REQUEST', 'coder', 'x')], text)
        self.assertEqual(parts('PAIR-REQUEST Agent 2\nx', names={'agent 2': 'coder'})[0], [('REQUEST', 'coder', 'x')])
        self.assertEqual(parts('PAIR-REPLY to #32: yes')[0], [('REPLY', 32, 'yes')])
        self.assertEqual(parts('PAIR-REPLY (#32)\nyes')[0], [('REPLY', 32, 'yes')])
        self.assertEqual(parts('PAIR-REPLY\nyes')[0], [('REPLY', None, 'yes')])
        self.assertEqual(parts('PAIR-RESULT #12\ndone')[0], [('RESULT', 12, 'done')])
        self.assertEqual(parts('PAIR-CANCEL #41')[0], [('CANCEL', 41, '')])
        self.assertEqual(parts('**PAIR-NOTE** remember this')[0], [])  # Words after it without a colon: prose.
        self.assertEqual(parts('**PAIR-NOTE:** remember this')[0], [('NOTE', None, 'remember this')])

    def test_a_sentence_about_a_word_is_not_a_header(self):
        for text in ('PAIR-DONE when the work is complete', 'Use PAIR-REQUEST coder to ask the coder.',
                     'PAIR-REQUEST coder is how you ask', '> PAIR-REQUEST coder', '`PAIR-DONE`', '    PAIR-DONE',
                     '```\nPAIR-REQUEST researcher\nCheck it\n```', 'MARK-N2 the old brief said: "end with PAIR-DONE"'):
            got, reply = parts(text)
            self.assertEqual(got, [], text)
            self.assertEqual(reply.faults, [], text)

    def test_a_quoted_control_inside_a_plan_does_not_split_it(self):
        plan = 'PAIR-HANDOFF\nPlan line 1\n> PAIR-REQUEST researcher\nCheck the hold-loop example.\nEnd of plan'
        got, reply = parts(plan)
        self.assertEqual([p[0] for p in got], ['HANDOFF'])
        self.assertIn('End of plan', got[0][2])
        raw, reply = parts('PAIR-HANDOFF\nPlan line 1\nPAIR-REQUEST researcher\nCheck the hold-loop example.\nEnd of plan')
        self.assertEqual(len(reply.faults), 1)  # Unquoted: the reply is held, never split.

    def test_words_of_other_relays_and_misspellings_are_faults_never_guesses(self):
        for text, hint in (('PAIR-TO coder\nx', 'PAIR-REQUEST or PAIR-FYI'), ('PAIR-BLOCKED\nx', 'PAIR-REQUEST orchestrator'),
                           ('PAIR-CONSULT\nx', 'PAIR-REQUEST researcher'), ('PAIR-RESULTS\nx', None)):
            got, reply = parts(text)
            self.assertEqual(got[0][0], 'UNKNOWN', text)
            self.assertEqual(len(reply.faults), 1, text)
            if hint:
                self.assertIn(hint, reply.faults[0])
        self.assertEqual(len(parts('PAIR-REQUEST\nx')[1].faults), 1)  # No receiver.
        self.assertEqual(len(parts('PAIR-REQUEST coder and auditor\nx')[1].faults), 1)  # Two receivers.
        self.assertEqual(parts('PAIR-TO-DO list for today')[0], [])  # Not a control at all.

    def test_text_above_the_first_header_is_the_preamble(self):
        got, reply = parts('I checked part one.\n\nPAIR-REQUEST coder\nstep')
        self.assertEqual((reply.preamble, got), ('I checked part one.', [('REQUEST', 'coder', 'step')]))
        got, reply = parts('Both files are built.\nNothing is open.\n\nPAIR-DONE')
        self.assertEqual((reply.preamble, got), ('', [('DONE', None, 'Both files are built.\nNothing is open.')]))
        self.assertEqual(words.read_reply('Nothing to send.').parts, [])
        self.assertEqual(words.read_reply('').preamble, '')

    def test_a_wait_names_its_time_and_its_reason(self):
        self.assertEqual(parts('PAIR-WAIT 20m')[0], [('WAIT', '20m', '')])
        self.assertEqual(parts('PAIR-WAIT 20m the tests are running')[0], [('WAIT', '20m', 'the tests are running')])
        self.assertEqual(parts('Started the suite.\nPAIR-WAIT 1h 30m: the suite')[0], [('WAIT', '1h 30m', 'the suite')])
        self.assertEqual(parts('PAIR-WAIT')[0], [('WAIT', None, '')])
        self.assertEqual((words.seconds_of('20m'), words.seconds_of('1h 30m'), words.seconds_of('90 s'), words.seconds_of(None)),
                         (1200, 5400, 90, None))
        self.assertEqual(words.seconds_of('until 14:30', now=__import__('time').mktime((2026, 12, 10, 14, 0, 0, 0, 0, -1))), 1800)

    def test_a_multi_line_note_stays_whole(self):
        # The old reader took only the note's first line; the second leaked into the message for the coder (Codex, round 1).
        got, _ = parts('PAIR-NOTE\nline one\nline two with a secret\n---\nPAIR-REQUEST coder\nstep')
        self.assertEqual(got, [('NOTE', None, 'line one\nline two with a secret'), ('REQUEST', 'coder', 'step')])


if __name__ == '__main__':
    unittest.main()
