#!/usr/bin/env python3
"""Reading a reply (grammar.py): explicit spellings only, the tolerance rules as round 1 changed them, receivers
resolved from the relay's own members and never guessed. Run: tests/run.py protocol, or this file directly."""
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import protocol_harness as h  # noqa: E402

h.stage_or_rerun()
FOUR = h.topology.get('four')
PAIR = h.topology.get('pair')
MEMBERS = h.topology.members(FOUR)


def read(text, author='auditor', topo=FOUR, members=None):
    return h.grammar.read(text, topo, author, members or h.topology.members(topo))


def codes(reading):
    return [f.code for f in reading.faults]


class Spelling(unittest.TestCase):
    def test_a_prose_heading_that_starts_with_pair_is_text(self):
        for heading in ('## Pair map', 'Pair map', '**Pair counts**', 'pair programming went well', 'Pair-map of the run'):
            reading = read(f'Summary.\n\n{heading}\nalpha goes with beta.', author='coder')
            self.assertEqual((reading.parts, reading.faults), ([], []), heading)
            self.assertIn(heading, reading.preamble)

    def test_an_explicit_unknown_word_gets_an_exact_fault(self):
        reading = read('PAIR-MAP\nalpha goes with beta.')
        self.assertEqual(codes(reading), ['unknown-word'])
        self.assertIn('PAIR-MAP is not a word', reading.faults[0].detail)

    def test_a_sentence_about_a_word_is_text(self):
        reading = read('I will use PAIR-REPLY once it is done.\nPAIR-REPLY is the word for that.', author='coder')
        self.assertEqual((reading.parts, reading.faults), ([], []))

    def test_dressed_and_lower_case_known_words_are_read(self):
        for line in ('**PAIR-REQUEST coder**', '## PAIR-REQUEST coder', 'pair-request coder', '- PAIR_REQUEST coder'):
            reading = read(f'{line}\nCreate alpha.txt.')
            self.assertEqual([(p.word, p.to) for p in reading.parts], [('REQUEST', 'coder')], line)

    def test_quoted_fenced_and_indented_lines_are_never_headers(self):
        text = ('Here is how:\n> PAIR-REQUEST coder\n```\nPAIR-DONE\n````\n    PAIR-FYI coder\n\nPAIR-NOTE\nThat is all.')
        reading = read(text)
        self.assertEqual([p.word for p in reading.parts], ['NOTE'])
        self.assertEqual(reading.faults, [])


class Boundaries(unittest.TestCase):
    def test_a_header_inside_a_part_needs_a_rule(self):
        reading = read('PAIR-FYI auditor\nHalf done.\nPAIR-NOTE\nFor the human.', author='coder')
        self.assertEqual(codes(reading), ['header-inside-part'])
        reading = read('PAIR-FYI auditor\nHalf done.\n---\nPAIR-NOTE\nFor the human.', author='coder')
        self.assertEqual((codes(reading), [p.word for p in reading.parts]), ([], ['FYI', 'NOTE']))

    def test_r1_only_a_wait_on_the_last_line_needs_no_rule(self):
        reading = read('PAIR-FYI auditor #3\nHalf done.\nPAIR-WAIT #3 30m', author='coder')
        self.assertEqual((codes(reading), [p.word for p in reading.parts]), ([], ['FYI', 'WAIT']))
        for tail in ('PAIR-DONE', 'PAIR-NOTHING\nbut one thing', 'PAIR-WAIT 30m\nthe import runs'):
            reading = read(f'PAIR-FYI auditor #3\nHalf done.\n{tail}', author='coder')
            self.assertEqual(codes(reading)[:1], ['header-inside-part'], tail)
        # A bare PAIR-NOTHING that closes the reply is dropped since revision 9 (test_revision9); before it, a fault.
        closing = 'PAIR-FYI auditor #3\nHalf done.\nPAIR-NOTHING'
        reading = read(closing, author='coder')
        self.assertEqual((codes(reading), [p.word for p in reading.parts]), ([], ['FYI']))
        older = h.grammar.read(closing, FOUR, 'coder', MEMBERS, rules=8)
        self.assertEqual(codes(older)[:1], ['header-inside-part'])

    def test_r2_a_note_line_inside_someone_elses_part_is_a_fault(self):
        reading = read('PAIR-REQUEST coder\nStep one.\nPAIR-NOTE: I chose the sample.')
        self.assertEqual(codes(reading), ['header-inside-part'])

    def test_r3_a_lone_bare_ask_stuck_or_done_takes_the_text_above(self):
        for word in ('ASK', 'STUCK', 'DONE'):
            reading = read(f'Should archived rows count?\n\nPAIR-{word}', author='orchestrator')
            self.assertEqual((reading.parts[0].word, reading.parts[0].body, reading.preamble),
                             (word, 'Should archived rows count?', ''), word)

    def test_a_rule_followed_by_text_stays_in_the_part(self):
        reading = read('PAIR-REQUEST coder\nStep one.\n---\nStep two, still for the coder.')
        self.assertEqual(reading.parts[0].body, 'Step one.\n---\nStep two, still for the coder.')


class Receivers(unittest.TestCase):
    def test_r4_a_receiver_may_be_left_out_only_with_one_partner(self):
        reading = read('PAIR-FYI\nHalf done.', author='coder')  # the coder of four reaches only the auditor
        self.assertEqual([(p.to, p.inferred) for p in reading.parts], [('auditor', True)])
        reading = read('PAIR-REQUEST: check the sizes.', author='auditor')  # the auditor has two partners
        self.assertEqual(codes(reading), ['missing-receiver'])
        reading = read('PAIR-REQUEST\nCheck it.', author='orchestrator', topo=PAIR)
        self.assertEqual([p.to for p in reading.parts], ['coder'])

    def test_a_pane_name_resolves_only_through_the_members(self):
        shuffled = {'orchestrator': 'Agent 4', 'researcher': 'Agent 3', 'auditor': 'Agent 2', 'coder': 'Agent 1'}
        reading = read('PAIR-REQUEST Agent 3\nLook it up.', author='orchestrator', members=shuffled)
        self.assertEqual([p.to for p in reading.parts], ['researcher'])
        far = {role: f'Agent {n}' for role, n in zip(FOUR.order, (5, 6, 7, 8))}
        reading = read('PAIR-REQUEST Agent 2\nLook it up.', author='orchestrator', members=far)
        self.assertEqual((reading.parts, codes(reading)), ([], ['unknown-receiver']))  # never guessed from the number

    def test_a_two_digit_pane_name_is_a_receiver(self):
        names = {role: f'Agent {n}' for role, n in zip(FOUR.order, (7, 8, 9, 10))}
        reading = read('PAIR-REQUEST Agent 10\nCreate alpha.txt.', members=names)
        self.assertEqual([p.to for p in reading.parts], ['coder'])

    def test_a_role_of_another_shape_is_named_as_missing(self):
        reading = read('PAIR-FYI researcher\nDone.', author='coder', topo=PAIR)
        self.assertEqual(codes(reading), ['no-such-role'])
        self.assertIn('this relay has no researcher', reading.faults[0].detail)

    def test_two_receivers_on_one_header_are_a_fault(self):
        reading = read('PAIR-FYI researcher, auditor\nNews for both.', author='orchestrator')
        self.assertEqual(codes(reading), ['two-receivers'])

    def test_numbers_spans_and_drafts_are_read(self):
        reading = read('PAIR-REQUEST coder 40m\nRun the import.\n---\nPAIR-FYI orchestrator #3\nHalf.\n---\n'
                       'PAIR-WAIT #3 1 hour 30 min: the import runs\n---\nPAIR-DRAFT D2 D4 drop', author='auditor')
        self.assertEqual([(p.word, p.to, p.number, p.span) for p in reading.parts],
                         [('REQUEST', 'coder', None, '40m'), ('FYI', 'orchestrator', 3, None),
                          ('WAIT', None, 3, '1 hour 30 min'), ('DRAFT', None, None, None)])
        self.assertEqual((reading.parts[3].drafts, reading.parts[3].drop), (('D2', 'D4'), True))
        self.assertEqual(h.grammar.seconds('1 hour 30 min'), 5400)
        self.assertEqual(h.grammar.seconds('1h 30m'), 5400)  # allow-12-hour: an agent may write a length this way


if __name__ == '__main__':
    unittest.main(verbosity=2)
