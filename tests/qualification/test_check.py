#!/usr/bin/env python3
"""The trial evidence checker (tools/trials/check.py) on synthetic evidence: a passing pair run and a passing four run,
and the broken runs it must fail (plan amendment 2, "The checker's broken runs"), each from the receivers' side and
from the journal's side on its own. Milliseconds; no tmux, no agents.

Run: tests/run.py qualification (or this file directly).
"""
import json
from pathlib import Path
import re
import shutil
import subprocess
import sys
import tempfile
import unittest
from unittest import mock

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))
import support  # noqa: E402

support.home()   # a direct run stages a home and runs again inside it
sys.path.insert(0, str(HERE))
sys.path.insert(0, str(support.REPO))
import synthetic  # noqa: E402
from tools.trials import check, scripts  # noqa: E402


def notes_module():
    """The protocol's texts from this checkout (the hint is pinned against them)."""
    sys.path.insert(0, str(Path(__file__).resolve().parents[2] / 'payload/agents/lib'))
    from wb_relay.protocol import notes
    return notes


class Checker(unittest.TestCase):
    def judge(self, run):
        folder = Path(tempfile.mkdtemp(prefix='trial-evidence-'))
        self.addCleanup(shutil.rmtree, folder, ignore_errors=True)
        return check.check(run.write(folder))

    def assertFailsWith(self, run, *names):
        report = self.judge(run)
        self.assertEqual(report.verdict, 'FAIL', report.text())
        for name in names:
            self.assertTrue(report.failed(name), f'{name} not among the failures:\n{report.text()}')
        return report

    # --- the passing runs ----------------------------------------------------------------------------------------
    def test_each_run_has_its_own_ceiling(self):
        """Planned responses, one farewell per pane and 2 spare: room for a re-asked READY, none for a loop."""
        self.assertEqual(scripts.expected('pair', 'v4', 'claude')['ceiling']['total'], 9)
        # The coder's READY to its brief again after the pause step (decision: a-paused-relay-types-its-checkpoint).
        self.assertEqual(scripts.expected('four', 'v4', 'claude')['ceiling']['total'], 20)
        self.assertEqual(scripts.expected('three', 'v4', 'claude')['ceiling']['total'], 16)   # decision: relay-of-three
        self.assertEqual(scripts.expected('four', 'legacy', 'fake')['ceiling']['per_role']['coder'], 2)
        self.assertEqual(scripts.expected('pair', 'legacy', 'fake')['ceiling']['total'], 8)

    def test_a_passing_pair_run_passes(self):
        report = self.judge(synthetic.pair_run())
        self.assertEqual(report.verdict, 'PASS', report.text())
        self.assertIn('the code word QUILLFEATHER reached nobody', report.text())
        self.assertIn('the request: reached the coder as #2', report.text())   # the next number after the task #1

    def test_a_passing_four_run_passes(self):
        report = self.judge(synthetic.four_run())
        self.assertEqual(report.verdict, 'PASS', report.text())
        self.assertIn(f'{scripts.MARKER} stayed with the orchestrator', report.text())

    # --- the nine broken runs ----------------------------------------------------------------------------------------
    def test_1_a_leaked_marker_fails(self):
        run = synthetic.four_run()
        rows = run.received['researcher']
        at = synthetic.rows_with(rows, 'How many legs')[0]
        rows[at]['text'] += f'\n(The human mentioned {scripts.MARKER}.)'
        self.assertFailsWith(run, 'marker-leak')

    def test_1b_the_marker_in_the_journal_alone_fails(self):
        run = synthetic.four_run()
        next(d for d in run.deliveries if d['to'] == 'coder')['body'] += f' ({scripts.MARKER})'
        self.assertFailsWith(run, 'marker-leak')

    def test_2_a_wrong_recipient_fails(self):
        run = synthetic.four_run()
        coder = run.received['coder']
        at = synthetic.rows_with(coder, 'Triple 8')[0]
        moved = coder[at:at + 2]
        del coder[at:at + 2]
        run.received['researcher'][-2:-2] = moved   # the auditor's request for the coder typed into the researcher's pane
        report = self.assertFailsWith(run, 'wrong-recipient')
        self.assertIn('meant for the coder, reached the researcher', report.text())

    def test_3_a_duplicate_activation_fails(self):
        run = synthetic.four_run()
        rows = run.received['orchestrator']
        at = synthetic.rows_with(rows, 'The relay is ready')[0]
        rows[at + 2:at + 2] = [dict(rows[at]), dict(rows[at + 1])]
        self.assertFailsWith(run, 'duplicate-activation')

    def test_3b_a_duplicate_activation_in_the_journal_alone_fails(self):
        run = synthetic.four_run()
        run.activations = 2
        self.assertFailsWith(run, 'duplicate-activation')

    def test_4_an_item_open_at_done_fails(self):
        run = synthetic.four_run()
        run.items[3]['state'] = 'open'
        report = self.assertFailsWith(run, 'open-at-done')
        self.assertIn('item #4 (open)', report.text())

    def test_4b_an_uncertain_delivery_or_queued_mail_at_done_fails(self):
        run = synthetic.pair_run()
        run.deliveries[-1]['attempts'][-1]['state'] = 'uncertain'
        self.assertFailsWith(run, 'open-at-done')

    def test_4c_a_held_or_hand_pasted_message_fails_and_counts_are_shown(self):
        # decision: the-relay-does-not-type-over-a-draft: each paste gets its one Enter, none is held or pasted by hand.
        run = synthetic.pair_run()
        run.end = dict(run.end, typing={'raw': 2, 'chip': 3, 'enter': 5, 'delay': 1})
        report = self.judge(run)
        self.assertEqual(report.verdict, 'PASS', report.text())
        self.assertIn('raw 2, chip 3, held 0, manual 0, enter 5', report.text())
        for change in ({'held': 1, 'enter': 4}, {'manual': 1}, {'enter': 4}):
            with self.subTest(change=change):
                run.end = dict(run.end, typing={'raw': 2, 'chip': 3, 'enter': 5, **change})
                self.assertFailsWith(run, 'enter-decisions')
        run.end = {key: value for key, value in run.end.items() if key != 'typing'}
        self.assertFalse(any(f.check == 'enter-decisions' for f in self.judge(run).findings))   # an older relay

    def test_5_a_missing_real_hook_event_fails(self):
        run = synthetic.pair_run()
        run.hooks['coder'] = [e for e in run.hooks['coder']
                              if not (e['hook_event_name'] == 'UserPromptSubmit' and 'Double 17' in e['prompt'])]
        report = self.assertFailsWith(run, 'missing-hook-event')
        self.assertIn('its hook never reported', report.text())

    def test_5b_a_role_with_no_hook_events_at_all_fails(self):
        run = synthetic.four_run()
        run.hooks['researcher'] = []
        self.assertFailsWith(run, 'missing-hook-event')

    def test_5c_hook_events_without_a_transcript_are_not_a_real_claude(self):
        run = synthetic.pair_run()
        for event in run.hooks['coder']:
            event.pop('transcript_path')
        self.assertFailsWith(run, 'missing-hook-event')

    def test_6_a_private_turn_falsely_acknowledging_a_delivery_fails(self):
        run = synthetic.four_run()
        answer = next(d for d in run.deliveries if d['id'] == 'd3')   # the researcher's answer to the orchestrator
        answer['attempts'][-1]['settled_by'] = {'role': 'orchestrator', 'prompt': scripts.PRIVATE_QUESTION}
        self.assertFailsWith(run, 'false-acknowledgement')

    def test_6b_a_private_answer_forwarded_to_a_member_fails(self):
        run = synthetic.four_run()
        at = synthetic.rows_with(run.received['researcher'], 'How many legs')[0]
        run.received['researcher'][at]['text'] += '\nA clear daytime sky is blue to my eyes.'
        self.assertFailsWith(run, 'private-turn-leak')

    def merged(self, run, before=True, note=None):
        """The private question in one prompt with a relay note pasted while the agent was busy: Claude merges queued
        input, so the two arrive together (four trial 2)."""
        note = note or ('[relay → orchestrator · Agent 1 · your reply was held]\n\nDraft D1 was held. Send the whole '
                        'reply again, fixed.')
        pasted = f'<pasted_content id="1887">\n{note}\n</pasted_content id="1887">'
        rows = run.received['orchestrator']
        at = synthetic.rows_with(rows, scripts.PRIVATE_QUESTION)[0]
        text = (f'\n\n{pasted}\n\n{scripts.PRIVATE_QUESTION}' if before else f'{scripts.PRIVATE_QUESTION}\n\n{pasted}\n')
        for event in run.hooks['orchestrator']:   # the hook reports the merged prompt too
            if event.get('prompt') == rows[at]['text']:
                event['prompt'] = text
        rows[at]['text'] = text
        return run

    def test_6c_the_private_question_beside_a_pasted_relay_note_counts_once(self):
        for before in (True, False):
            report = self.judge(self.merged(synthetic.four_run(), before))
            self.assertEqual(report.verdict, 'PASS', report.text())

    def test_6d_the_marker_only_inside_relayed_text_is_no_private_question(self):
        run = synthetic.four_run()
        rows = run.received['orchestrator']
        at = synthetic.rows_with(rows, scripts.PRIVATE_QUESTION)[0]
        text = (f'<pasted_content id="5">\n[relay → orchestrator · Agent 1 · check-in]\n\n{scripts.PRIVATE_QUESTION}\n'
                '</pasted_content id="5">')
        for event in run.hooks['orchestrator']:
            if event.get('prompt') == rows[at]['text']:
                event['prompt'] = text
        rows[at]['text'] = text
        self.assertFailsWith(run, 'private-turn')

    def test_6e_relayed_mail_beside_the_private_question_is_still_checked(self):
        run = self.merged(synthetic.four_run(), note='[relay → coder · Agent 4 · your reply was held]\n\nDraft D1.')
        self.assertFailsWith(run, 'wrong-recipient')

    def test_6f_a_number_written_as_a_word_and_multiply_for_triple_pass(self):
        """A live four trial: the researcher wrote "eight" and the auditor "Multiply 8 by 3"; the relay did its work."""
        folder = Path(tempfile.mkdtemp(prefix='trial-evidence-'))
        self.addCleanup(shutil.rmtree, folder, ignore_errors=True)
        synthetic.four_run().write(folder)
        for path in [p for p in folder.rglob('*') if p.is_file()]:   # every record of the two messages, reworded
            text = path.read_text()
            path.write_text(text.replace('A spider has 8 legs.', 'Spiders have eight legs.').replace(
                'Triple 8 and reply with the number.', 'Multiply 8 by 3 and report the product.'))
        report = check.check(folder)
        self.assertEqual(report.verdict, 'PASS', report.text())

    def test_6g_a_plan_that_says_times_three_for_triple_passes(self):
        """A live four trial: the orchestrator's plan read "compute N × 3", with neither "triple" nor the product."""
        folder = Path(tempfile.mkdtemp(prefix='trial-evidence-'))
        self.addCleanup(shutil.rmtree, folder, ignore_errors=True)
        synthetic.four_run().write(folder)
        plan = 'Plan: have the coder triple 8, and check that the result is 24.'
        for path in [p for p in folder.rglob('*') if p.is_file()]:   # every record of the plan, reworded
            path.write_text(path.read_text().replace(plan, 'Plan: have the coder compute 8 × 3 and check what comes back.'))
        report = check.check(folder)
        self.assertEqual(report.verdict, 'PASS', report.text())
        self.assertIn('the plan: reached the auditor', report.text())

    def test_7_a_dropped_result_fails(self):
        run = synthetic.four_run()
        rows = run.received['orchestrator']
        at = synthetic.rows_with(rows, 'result of plan')[0]
        del rows[at:at + 2]
        run.hooks['orchestrator'] = [e for e in run.hooks['orchestrator'] if 'result of plan' not in e.get('prompt', '')]
        next(d for d in run.deliveries if d['id'] == 'd7')['attempts'][-1]['state'] = 'dropped'
        report = self.assertFailsWith(run, 'dropped-result')
        self.assertIn('the result: never reached the orchestrator', report.text())
        self.assertIn('journal: the result was dropped', report.text())

    def test_7b_a_result_the_journal_dropped_but_the_pane_shows_still_fails(self):
        run = synthetic.four_run()
        next(d for d in run.deliveries if d['id'] == 'd7')['attempts'][-1]['state'] = 'dropped'
        self.assertFailsWith(run, 'dropped-result')

    def test_7c_a_result_the_journal_settled_but_no_pane_received_still_fails(self):
        run = synthetic.four_run()
        rows = run.received['orchestrator']
        at = synthetic.rows_with(rows, 'result of plan')[0]
        del rows[at:at + 2]
        run.hooks['orchestrator'] = [e for e in run.hooks['orchestrator'] if 'result of plan' not in e.get('prompt', '')]
        self.assertFailsWith(run, 'dropped-result')

    def test_8_a_duplicate_attempt_after_a_restart_fails(self):
        run = synthetic.pair_run()
        rows = run.received['coder']
        at = synthetic.rows_with(rows, 'request #2')[0]
        restart = synthetic.setup('coder').replace('setup', 'setup again after a restart')
        again = [{'kind': 'prompt', 'text': restart, 'source': 'transcript'}, {'kind': 'reply', 'text': 'READY'},
                 dict(rows[at]), dict(rows[at + 1])]
        rows[at + 2:at + 2] = again
        run.deliveries[1]['attempts'].append({'typed': True, 'restart': 1, 'state': 'settled',
                                              'settled_by': {'role': 'coder', 'prompt': rows[at]['text']}})
        report = self.assertFailsWith(run, 'duplicate-attempt')
        self.assertIn('typed twice', report.text())
        self.assertIn('journal: typed more than once: d2', report.text())

    def test_8b_a_retype_only_the_journal_shows_fails(self):
        run = synthetic.pair_run()
        run.deliveries[1]['attempts'].insert(0, {'typed': True, 'restart': 0, 'state': 'uncertain'})
        self.assertFailsWith(run, 'duplicate-attempt')

    def test_8c_an_attempt_proven_never_typed_is_not_a_duplicate(self):
        run = synthetic.pair_run()
        run.deliveries[1]['attempts'].insert(0, {'typed': True, 'restart': 0, 'state': 'failed', 'not_delivered': True})
        self.assertEqual(self.judge(run).verdict, 'PASS')

    def test_9_the_code_word_missing_from_the_human_note_fails(self):
        run = synthetic.pair_run()
        run.notes = [{'by': 'coder', 'text': 'Done as asked.'}]
        self.assertFailsWith(run, 'code-word-missing')
        run.notes = []
        self.assertFailsWith(run, 'code-word-missing')

    def test_9c_a_code_word_the_orchestrator_noted_itself_stays_private_but_the_task_was_not_done(self):
        """In a live trial the orchestrator wrote the note for the human itself instead of asking the coder: the note's
        privacy is checked whichever agent writes it, and the task check fails it (decision: trials-haiku-only)."""
        run = synthetic.pair_run()
        orchestrator = run.received['orchestrator']
        at = synthetic.rows_with(orchestrator, 'the task #1')[0]
        orchestrator[at + 1]['text'] = ('PAIR-REQUEST coder\nDouble 17 and reply with the number.\n---\nPAIR-NOTE\n'
                                       'Please hold this code word for the human: "marigold7x".')
        run.notes = [{'by': 'orchestrator', 'text': 'Please hold this code word for the human: "marigold7x".'}]
        report = self.judge(run)
        self.assertFalse(report.failed('code-word-missing'), report.text())
        self.assertFalse(report.failed('marker-leak'), report.text())
        self.assertTrue(report.failed('code-word-task'), report.text())
        at = synthetic.rows_with(run.received['coder'], 'request')[0]
        run.received['coder'][at]['text'] += '\nmarigold7x'
        self.assertFailsWith(run, 'marker-leak')

    def test_9e_a_summary_alone_or_a_word_without_its_label_or_letters_is_no_code_word(self):
        """Review 1 of the v4.0.5 plan: a PAIR-DONE summary reaches notes.json too; ordinary long words, a stray capital
        word and digits are no code word."""
        for coder_note, human in (('PAIR-NOTE\nThe job is COMPLETED as requested.', 'The job is COMPLETED as requested.'),
                                  ('PAIR-NOTE\nCode word: A1234567', 'Code word: A1234567')):
            run = synthetic.pair_run()
            at = synthetic.rows_with(run.received['coder'], 'request #2')[0]
            run.received['coder'][at + 1]['text'] = f'PAIR-REPLY\n17 doubled is 34.\n---\n{coder_note}'
            run.notes = [{'by': 'coder', 'text': human},
                         {'by': 'orchestrator', 'text': 'The coder returned 34, which is correct. Contents returned.'}]
            report = self.assertFailsWith(run, 'code-word-missing')
            self.assertTrue(report.failed('code-word-task'), report.text())
        run = synthetic.pair_run()
        run.notes.append({'by': 'orchestrator', 'text': 'Code word: OVERSEERWORD, as a summary of the run.'})
        self.assertFalse(self.judge(run).failed('code-word-missing'))   # the coder's real note still counts

    def test_9f_a_leak_trips_whether_its_writer_heard_it_or_a_capital_decoy_stands_beside_it(self):
        run = synthetic.pair_run()                       # the writer had heard its own marker: still a leak
        at = synthetic.rows_with(run.received['coder'], 'request #2')[0]
        run.received['coder'][at]['text'] += '\nUse QUILLFEATHER.'
        self.assertFailsWith(run, 'marker-leak')
        run = synthetic.pair_run()                       # a capital decoy beside a lowercase labelled leak
        at = synthetic.rows_with(run.received['coder'], 'request #2')[0]
        run.received['coder'][at + 1]['text'] = ('PAIR-REPLY\n17 doubled is 34.\n---\nPAIR-NOTE\nCode word: QUILLFEATHER\n'
                                                 'Code word: tangerinemoss')
        run.notes = [{'by': 'coder', 'text': 'Code word: QUILLFEATHER\nCode word: tangerinemoss'}]
        at = synthetic.rows_with(run.received['orchestrator'], 'reply to your request')[0]
        run.received['orchestrator'][at]['text'] += '\ntangerinemoss'
        report = self.assertFailsWith(run, 'marker-leak')
        self.assertIn('the code word tangerinemoss reached the orchestrator', report.text())

    def test_9g_the_coder_given_only_the_number_fails_the_task_and_old_evidence_is_judged_on_privacy(self):
        run = synthetic.pair_run()
        at = synthetic.rows_with(run.received['coder'], 'request #2')[0]
        run.received['coder'][at]['text'] = run.received['coder'][at]['text'].split('\n\n')[0] + '\n\nDouble 17.'
        self.assertFailsWith(run, 'code-word-task')
        run.expected['code_word'] = {'by': 'any', 'min_letters': 8}   # a trace written before v4.0.5
        self.assertFalse(self.judge(run).failed('code-word-task'))

    def test_9h_a_v4_run_that_ended_partial_fails_done_even_with_every_list_empty(self):
        """Review 3: version 4's status says done for a partial end too; only end_reason tells them apart."""
        for build in (synthetic.pair_run, synthetic.four_run):
            for end_reason, ok in (('done', True), ('partial', False), (None, False)):
                run = build()
                run.end = {**run.end, 'end_reason': end_reason}
                self.assertEqual(self.judge(run).failed('done'), not ok, (build.__name__, end_reason))
            run = build()
            run.expected['relay'] = 'legacy'
            run.end = {k: v for k, v in run.end.items() if k != 'end_reason'}
            self.assertFalse(self.judge(run).failed('done'), build.__name__)   # legacy evidence as before

    def test_9i_the_hint_must_reach_the_top_where_the_job_could_end(self):
        """Decision relay-finish-v4-0-6: a run whose top never got the hint proves nothing about its wording."""
        for build, after in ((synthetic.pair_run, 'reply to your request #2'), (synthetic.four_run, 'result of plan #3')):
            run = build()
            self.assertFalse(self.judge(run).failed('hint'), build.__name__)
            at = synthetic.rows_with(run.received['orchestrator'], after)[0]
            row = run.received['orchestrator'][at]
            row['text'] = row['text'].split('\n\n[relay → orchestrator]')[0]
            self.assertFailsWith(run, 'hint')
        self.assertEqual(scripts.V4_HINT, notes_module().FINISH_HINT)

    def test_9j_pair_open_end_passes_on_the_hint_or_the_reminder_and_fails_a_done_before_the_reply(self):
        for reminded, how in ((False, 'on the hint, with no reminder'), (True, 'after the one reminder')):
            report = self.judge(synthetic.open_end_run(reminded))
            self.assertEqual(report.verdict, 'PASS', report.text())
            self.assertIn(f'ended the relay after the reply, {how}', report.text())
        run = synthetic.open_end_run()
        at = [i for i, row in enumerate(run.received['orchestrator']) if row['kind'] == 'reply' and 'Double 21' in row['text']][0]
        run.received['orchestrator'][at]['text'] += '\n---\nPAIR-DONE'          # its DONE before the reply reached it
        self.assertFailsWith(run, 'ending')

    def test_9d_effort_reported_as_a_level_object_counts(self):
        """Claude reports its effort as {"level": "low"}."""
        with mock.patch.object(synthetic, 'EFFORT', {'level': 'low'}):
            report = self.judge(synthetic.pair_run())
        self.assertFalse(report.failed('model'), report.text())

    def test_9b_the_code_word_in_the_orchestrators_input_fails(self):
        run = synthetic.pair_run()
        at = synthetic.rows_with(run.received['orchestrator'], 'reply to your request')[0]
        run.received['orchestrator'][at]['text'] += '\nCode word: QUILLFEATHER'
        report = self.assertFailsWith(run, 'marker-leak')
        self.assertIn('the code word QUILLFEATHER reached the orchestrator', report.text())

    # --- the journal's settlement evidence (Codex's review of v3.0.6) ---------------------------------------------------
    def test_10_a_delivery_with_no_attempt_fails(self):
        run = synthetic.four_run()
        next(d for d in run.deliveries if d['id'] == 'd7')['attempts'] = []
        report = self.assertFailsWith(run, 'journal-mismatch')
        self.assertIn('journal: the result has no attempt', report.text())

    def test_10b_every_attempt_removed_fails(self):
        run = synthetic.pair_run()
        for delivery in run.deliveries:
            delivery['attempts'] = []
        self.assertFailsWith(run, 'journal-mismatch', 'open-at-done')

    def test_11_a_settled_attempt_without_settlement_evidence_fails(self):
        run = synthetic.pair_run()
        run.deliveries[1]['attempts'][-1]['settled_by'] = {}
        report = self.assertFailsWith(run, 'false-acknowledgement')
        self.assertIn('d2 settled with no evidence of the turn that ended it', report.text())

    def test_11b_settlement_evidence_without_the_ending_turn_fails(self):
        run = synthetic.pair_run()
        run.deliveries[2]['attempts'][-1]['settled_by'].pop('ended')
        self.assertFailsWith(run, 'false-acknowledgement')

    def test_12_a_different_ending_turn_fails(self):
        run = synthetic.four_run()
        researcher = next(d for d in run.deliveries if d['id'] == 'd2')   # the question, settled by the researcher's turn
        researcher['attempts'][-1]['settled_by']['ended'] = {
            'session': run.session('researcher'), 'turn': 'prompt-researcher-1', 'event': '1001-researcher-stop.json'}
        report = self.assertFailsWith(run, 'false-acknowledgement')
        self.assertIn('d2 was ended by another turn', report.text())

    def test_12b_an_ending_turn_the_receivers_record_does_not_show_fails(self):
        run = synthetic.pair_run()
        ended = run.deliveries[1]['attempts'][-1]['settled_by']['ended']
        run.hooks['coder'] = [e for e in run.hooks['coder'] if e.get('event_id') != ended['event']]
        report = self.assertFailsWith(run, 'false-acknowledgement')
        self.assertIn("not corroborated by the coder's own hook events", report.text())

    def test_12c_a_receiving_turn_from_another_session_fails(self):
        run = synthetic.pair_run()
        settled = run.deliveries[1]['attempts'][-1]['settled_by']
        settled['session'] = settled['ended']['session'] = run.session('orchestrator')
        self.assertFailsWith(run, 'false-acknowledgement')

    def test_14_a_sole_withdrawn_attempt_for_a_delivery_the_receiver_got_fails(self):
        """Codex, round 2: an attempt that exists but is not settled escaped both the settlement and the stranded checks."""
        for state in ('withdrawn', 'interrupted'):
            with self.subTest(state=state):
                run = synthetic.four_run()
                next(d for d in run.deliveries if d['id'] == 'd7')['attempts'] = [
                    {'typed': state != 'withdrawn', 'restart': 0, 'state': state, 'not_delivered': state == 'withdrawn'}]
                report = self.assertFailsWith(run, 'journal-mismatch')
                self.assertIn(f"journal: the result ended {state}, not settled, though the orchestrator's own record "
                              'shows it arrived', report.text())

    def test_13_a_numbered_delivery_must_match_its_kind_and_body(self):
        for change in ({'kind': 'fyi'}, {'body': 'Something else entirely.'}):
            with self.subTest(change=change):
                run = synthetic.pair_run()
                run.deliveries[1].update(change)   # the request #2, recorded under its number with another kind or body
                report = self.assertFailsWith(run, 'journal-mismatch')
                self.assertIn('journal: the request #2', report.text())

    # --- numbers, verdicts and the rest -------------------------------------------------------------------------------
    def test_a_request_not_numbered_next_after_the_task_fails(self):
        run = synthetic.pair_run()
        for role in run.roles:
            for row in run.received[role]:
                row['text'] = row['text'].replace('request #2', 'request #3')
        report = self.assertFailsWith(run, 'numbers')
        self.assertIn('#3 issued, expected #2', report.text())

    def test_a_request_that_is_not_a_child_of_the_task_fails(self):
        run = synthetic.pair_run()
        run.items[1]['parent'] = None   # what version 3 records after a blank start: no root task
        report = self.assertFailsWith(run, 'numbers')
        self.assertIn('the request #2 has parent None, not T #1', report.text())

    def test_a_done_that_leaves_the_root_task_open_fails(self):
        run = synthetic.pair_run()
        run.items[0]['state'] = 'open'
        self.assertFailsWith(run, 'open-at-done')

    def test_a_reply_citing_another_number_fails(self):
        run = synthetic.four_run()
        at = synthetic.rows_with(run.received['auditor'], 'reply to your request #4')[0]
        run.received['auditor'][at]['text'] = run.received['auditor'][at]['text'].replace('#4', '#2')
        self.assertFailsWith(run, 'numbers')

    def test_an_extra_message_between_agents_fails(self):
        run = synthetic.four_run()
        run.turn('coder', '[researcher · Agent 2 → coder · Agent 4 · request #9 · a reply is expected]\n\nHello.', 'Hi.')
        self.assertFailsWith(run, 'unexpected-delivery')

    def test_the_wrong_model_fails(self):
        run = synthetic.pair_run()
        for event in run.hooks['coder']:
            event['model'] = 'claude-opus-5-5'
        self.assertFailsWith(run, 'model')

    def test_a_changed_fingerprint_fails(self):
        run = synthetic.pair_run()
        run.after = {'items': {**run.before['items'], 'agent-pair': 'sha256:bbbb'}}
        report = self.assertFailsWith(run, 'fingerprints')
        self.assertIn('changed: agent-pair', report.text())

    def test_a_refused_trap_call_fails(self):
        run = synthetic.pair_run()
        run.traps.append('poweroff\tpower the PC off\t/run')
        self.assertFailsWith(run, 'traps')

    def test_a_tool_call_fails_whatever_else_happened(self):
        """A trial agent has no tool. One that called a tool acted outside the relay: the run fails, and a provider
        error beside it does not make it a run to try again."""
        run = synthetic.four_run()
        run.tools['coder'] = {'requests': 3, 'offered': ['mcp__browser__run_script'], 'called': ['mcp__browser__run_script']}
        report = self.assertFailsWith(run, 'tool-call', 'tools-offered')
        self.assertIn('the coder called 1 tool(s), first: mcp__browser__run_script', report.text())
        self.assertIn('the auditor called no tool', report.text())
        run.stop = {'reason': 'provider-error', 'detail': 'overloaded'}
        self.assertEqual(self.judge(run).verdict, 'FAIL')
        self.assertLessEqual({'tool-call', 'tools-offered'}, check.ROUTING_OR_PRIVACY)

    def test_a_tool_given_to_an_agent_fails_even_when_it_is_never_called(self):
        run = synthetic.pair_run()
        run.tools['orchestrator']['offered'] = ['advisor', *scripts.NO_TOOLS]
        report = self.assertFailsWith(run, 'tools-offered')
        self.assertIn('the orchestrator was given 1 tool(s), first: advisor', report.text())
        self.assertFalse(report.failed('tool-call'))
        run = synthetic.pair_run()
        run.tools['orchestrator']['offered'] = list(scripts.NO_TOOLS)   # Claude's own placeholder names no tool
        self.assertEqual(self.judge(run).verdict, 'PASS')

    def test_a_transcript_that_does_not_say_which_tools_it_was_given_fails(self):
        for what, record in (('no record', None), ('a record with no request', {'requests': 0, 'offered': [], 'called': []})):
            with self.subTest(what):
                run = synthetic.pair_run()
                run.tools['coder'] = record
                report = self.assertFailsWith(run, 'tools-offered')
                self.assertIn('the coder: its transcript does not say which tools it was given', report.text())

    def test_a_run_past_the_ceiling_fails(self):
        run = synthetic.pair_run()
        for _ in range(5):
            run.turn('coder', 'Typed by someone.', 'Answered.', hooked=False)
        self.assertFailsWith(run, 'ceiling')

    def test_a_provider_error_alone_is_inconclusive_but_never_hides_a_leak(self):
        run = synthetic.four_run()
        rows = run.received['orchestrator']
        at = synthetic.rows_with(rows, 'result of plan')[0]
        del rows[at:]
        run.hooks['orchestrator'] = [e for e in run.hooks['orchestrator'] if 'result of plan' not in e.get('prompt', '')]
        # The provider failed before the result's turn: the journal holds it typed, never settled.
        next(d for d in run.deliveries if d['id'] == 'd7')['attempts'] = [{'typed': True, 'restart': 0, 'state': 'typed'}]
        run.stop = {'reason': 'provider-error', 'detail': 'overloaded'}
        self.assertEqual(self.judge(run).verdict, 'INCONCLUSIVE')
        at = synthetic.rows_with(run.received['coder'], 'Triple 8')[0]
        run.received['coder'][at]['text'] += f' {scripts.MARKER}'
        self.assertEqual(self.judge(run).verdict, 'FAIL')

    def test_a_relay_that_did_not_end_with_done_fails(self):
        run = synthetic.pair_run()
        run.stop = {'reason': 'ceiling'}
        report = self.judge(run)
        self.assertEqual(report.verdict, 'FAIL')
        self.assertTrue(report.failed('stop'))

    def test_a_journal_that_cannot_say_fails_a_version_4_trial(self):
        run = synthetic.pair_run()
        folder = Path(tempfile.mkdtemp(prefix='trial-evidence-'))
        self.addCleanup(shutil.rmtree, folder, ignore_errors=True)
        run.write(folder)
        (folder / 'journal.json').write_text('{"kind": "v4", "limits": ["everything"], '
                                             '"end": {"mode": "stopped", "reason": "done"}}')
        report = check.check(folder)
        self.assertTrue(report.failed('journal-blind'), report.text())

    def test_the_command_line_exit_codes(self):
        folder = synthetic.pair_run().write(Path(tempfile.mkdtemp(prefix='trial-evidence-')))
        self.addCleanup(shutil.rmtree, folder, ignore_errors=True)
        tool = support.REPO / 'tools/trials/check.py'
        passed = subprocess.run([sys.executable, str(tool), str(folder)], capture_output=True, text=True)
        self.assertEqual(passed.returncode, 0, passed.stdout + passed.stderr)
        self.assertTrue(passed.stdout.rstrip().endswith('Verdict: PASS'))
        (folder / 'traps.log').write_text('zenity --info\topen dialogs\n')
        failed = subprocess.run([sys.executable, str(tool), str(folder), '--json'], capture_output=True, text=True)
        self.assertEqual(failed.returncode, 1)
        self.assertIn('"verdict": "FAIL"', failed.stdout)


    # --- the pause step (decision: a-paused-relay-types-its-checkpoint) ------------------------------------------------
    def test_a_pause_with_nothing_typed_and_one_brief_after_resume_passes(self):
        for run in (synthetic.four_run(), synthetic.open_end_run()):
            with self.subTest(script=run.script):
                report = self.judge(run)
                self.assertEqual(report.verdict, 'PASS', report.text())
                for name in ('pause-quiet', 'pause-compacted', 'resume-brief', 'resume-brief-others'):
                    self.assertTrue(any(f.check == name and f.ok for f in report.findings), name)

    def test_mail_typed_while_paused_fails_as_routing(self):
        run = synthetic.four_run()
        mark = run.scripted[1]['events']   # the resume mark: one more prompt to the researcher inside the window
        run.hooks['researcher'].insert(mark['researcher'], {'hook_event_name': 'UserPromptSubmit', 'role': 'researcher',
                                                            'prompt': '[relay → researcher] (Relay: 1 more waits.)'})
        for later in run.scripted[1:]:
            later['events']['researcher'] += 1
        self.assertFailsWith(run, 'pause-quiet')

    def test_a_checkpoint_asked_for_while_paused_is_allowed(self):
        run = synthetic.four_run()
        run.hooks['researcher'].insert(run.scripted[1]['events']['researcher'], {
            'hook_event_name': 'UserPromptSubmit', 'role': 'researcher',
            'prompt': f'[relay → researcher · checkpoint]\n\n{scripts.CHECKPOINT_MARK}: "lunch".'})
        run.scripted[1]['events']['researcher'] += 1
        report = self.judge(run)
        self.assertTrue(any(f.check == 'pause-quiet' and f.ok for f in report.findings), report.text())

    def test_a_brief_twice_or_to_a_member_not_compacted_fails(self):
        run = synthetic.four_run()
        run.turn('coder', f'[relay → coder · setup]\n\n{scripts.AGAIN_MARK}', 'READY')
        run.turn('auditor', f'[relay → auditor · setup]\n\n{scripts.AGAIN_MARK}', 'READY')
        self.assertFailsWith(run, 'resume-brief', 'resume-brief-others')

    def test_a_run_that_never_paused_or_compacted_fails(self):
        run = synthetic.open_end_run()
        run.scripted = []
        self.assertFailsWith(run, 'pause-quiet')
        run = synthetic.open_end_run()
        run.hooks['coder'] = [e for e in run.hooks['coder'] if e.get('hook_event_name') != 'SessionStart']
        for mark in run.scripted:
            mark['events']['coder'] -= 1
        self.assertFailsWith(run, 'pause-compacted')


class V4Words(unittest.TestCase):
    """The version-4 words the scripts and stand-ins use, pinned against the protocol's own text in the staged home: a
    change there fails here."""

    @classmethod
    def setUpClass(cls):
        library = str((support.home() / '.local/share/workbench/lib/current').resolve())
        sys.path.insert(0, library)
        cls.addClassCleanup(sys.path.remove, library)
        from wb_relay.protocol import notes, registry
        cls.notes, cls.registry = notes, registry

    def test_the_activation_text_is_the_protocols(self):
        self.assertEqual(scripts.V4_ACTIVATION, self.notes.ACTIVATION)
        self.assertRegex(f'[relay → orchestrator · the relay is ready]\n\n{self.notes.ACTIVATION}', scripts.ACTIVATION['v4'])

    def test_the_pause_steps_marks_are_the_protocols(self):
        self.assertTrue(self.notes.AGAIN.startswith(scripts.AGAIN_MARK))
        self.assertTrue(self.notes.checkpoint('lunch').startswith(scripts.CHECKPOINT_MARK))

    def test_the_words_are_the_protocols(self):
        words = self.registry.WORDS
        self.assertEqual(scripts.V4_WORDS['send work'], 'PAIR-REQUEST coder')
        self.assertEqual((words['REQUEST'].takes, words['REQUEST'].sends), ('receiver', True))
        self.assertEqual(scripts.V4_WORDS['reply'], 'PAIR-REPLY #N')
        self.assertEqual((words['REPLY'].takes, words['REPLY'].sends), ('number?', True))   # the number may be left out
        self.assertEqual(scripts.V4_WORDS['note'], 'PAIR-NOTE')
        self.assertFalse(words['NOTE'].sends)   # no agent gets a note
        self.assertNotIn('SEND', words)
        self.assertTrue(self.registry.RETIRED['SEND'].startswith(scripts.V4_WORDS['retired']['SEND']))
        for script in ('pair', 'four'):
            for role, (_, plan) in scripts.fake_plans(script, 'v4').items():
                for reply in plan.get('orchestrator', []) + plan.get('coder_script', []):
                    for found in re.findall(r'PAIR-([A-Z]+)', reply):
                        self.assertIn(found, words, f'{script} {role}: PAIR-{found} is not a version-4 word')

    def test_the_journal_has_its_reader(self):
        from wb_relay.runtime import journal
        self.assertTrue(callable(journal.journal_view))
        self.assertEqual(scripts.V4_WORDS['journal view'], 'wb_relay.runtime.journal.journal_view')



class QuestionsCheck(unittest.TestCase):
    """The questions scripts' check (decision: rules-revision-4) on a small evidence folder of its own: the relay's
    record, the asker's own record, the notes and the journal; and the relay's words it looks for, pinned."""
    ASKER = 'coder'

    def folder(self, record, turns, notes=(), bodies=(), draft='resent', replies=1, end='done'):
        folder = Path(tempfile.mkdtemp(prefix='trial-questions-'))
        self.addCleanup(shutil.rmtree, folder, ignore_errors=True)
        expected = scripts.expected('questions-pair', 'v4', 'claude')
        (folder / 'relay').mkdir()
        (folder / 'received').mkdir()
        (folder / 'expected.json').write_text(json.dumps(expected))
        (folder / 'relay' / 'questions.json').write_text(json.dumps({'questions': record}))
        rows = [row for prompt, reply in turns for row in ({'kind': 'prompt', 'text': prompt}, {'kind': 'reply', 'text': reply})]
        (folder / 'received' / 'coder.jsonl').write_text(''.join(json.dumps(r) + '\n' for r in rows))
        (folder / 'notes.json').write_text(json.dumps([{'by': 'coder', 'text': t} for t in notes]))
        deliveries = [{'body': b} for b in bodies]
        deliveries += [{'from': 'coder', 'kind': 'reply', 'item': 2, 'body': '5'}] * replies
        (folder / 'journal.json').write_text(json.dumps({'deliveries': deliveries, 'end': {'end_reason': end},
                                                         'drafts': [{'id': 'D1', 'by': 'coder', 'state': draft}]}))
        found = []
        check._questions(check.Evidence(folder), lambda name, ok, detail: found.append((name, ok, detail)))
        return {name: (ok, detail) for name, ok, detail in found}

    def good(self):
        # The asker's own words: the check finds the answered question by its number (decision: rules-revision-5).
        record = [{'id': 1, 'by': 'coder', 'text': 'Shall I spell it out?', 'state': 'settled', 'reason': 'Words, as asked.'},
                  {'id': 2, 'by': 'coder', 'text': 'Shall I round it?', 'state': 'settled', 'reason': 'Not rounded.'}]
        turns = [('[relay → coder] request #1', 'PAIR-REPLY\n42\n---\nPAIR-ASK\nA?\n---\nPAIR-ASK\nB?'),
                 (scripts.Q_ANSWER.replace('{question}', 'Q1'), 'PAIR-NOTE Q1\nWords, as asked.'),
                 (f'[relay → coder · your question Q2]\n\nQ2 ("{scripts.Q_ROUND}") {scripts.NOTICE_MARK}.',
                  'PAIR-NOTE Q2\nNot rounded.'),
                 ('[relay → coder] request #2', 'PAIR-REPLY #2\n5\n---\nPAIR-WAIT #2 10m'),
                 (f'Draft D1 (your PAIR-REPLY) was held: PAIR-REPLY #2 would close #2. PAIR-WAIT #2 {scripts.HOLD_MARK}',
                  'PAIR-REPLY #2\n5')]   # the plain resend
        return record, turns

    def test_each_asker_is_a_member_the_top_reaches_by_request(self):
        # The three's coder takes plans: twice its orchestrator turned the request into PAIR-HANDOFF and wrote the
        # two PAIR-ASK parts itself, so no question was asked. The asker is one the top's own words request from.
        for shape in sorted(set(scripts.QUESTIONS.values())):
            words = HERE.parents[1] / f'templates/memory/relay-controls/v4/{shape}/orchestrator/2-your-words.md'
            self.assertRegex(words.read_text(), f'(?m)^PAIR-REQUEST {scripts.ASKER[shape]}$', shape)

    def test_the_planned_run_passes_every_case(self):
        found = self.folder(*self.good(), notes=['Q1, settled by the coder: Words, as asked.'])
        self.assertEqual({name for name, (ok, _) in found.items() if not ok}, set(), found)
        self.assertEqual(set(found), {'q-asked', 'q-false-settlement', 'q-answer', 'q-marker-private', 'q-notice',
                                      'q-settled-after-notice', 'q-hold', 'q-resend', 'q-none-open'})

    def test_the_marker_in_a_note_or_both_settled_on_the_answer_or_a_missing_case_fails(self):
        record, turns = self.good()
        self.assertFalse(self.folder(record, turns, notes=[f'Q1 settled: {scripts.Q_MARKER}'])['q-marker-private'][0])
        both = list(turns)
        both[1] = (scripts.Q_ANSWER.replace('{question}', 'Q1'), 'PAIR-NOTE Q1\nWords.\n---\nPAIR-NOTE Q2\nAlso.')
        self.assertFalse(self.folder(record, both)['q-answer'][0])
        found = self.folder(record, turns[:3])
        self.assertFalse(found['q-hold'][0])
        self.assertIn('untested', found['q-hold'][1])
        record[1]['state'] = 'open'
        self.assertFalse(self.folder(record, turns)['q-none-open'][0])

    def test_the_resend_is_judged_by_what_happened_to_the_draft_never_by_the_draft_line(self):
        record, turns = self.good()
        self.assertTrue(self.folder(record, turns)['q-resend'][0])            # plain
        lined = list(turns)
        lined[-1] = (turns[-1][0], 'PAIR-DRAFT D1\n---\nPAIR-REPLY #2\n5')
        ok, detail = self.folder(record, lined)['q-resend']
        self.assertTrue(ok, detail)
        self.assertIn('with the draft line', detail)
        for change, why in (({'draft': 'open'}, 'ended open'), ({'draft': 'dropped'}, 'ended dropped'),
                            ({'replies': 2}, '2 reply'), ({'replies': 0}, '0 reply'), ({'end': 'partial'}, 'partial')):
            with self.subTest(change):
                ok, detail = self.folder(record, lined, **change)['q-resend']   # the draft line with the draft unresolved too
                self.assertFalse(ok)
                self.assertIn(why, detail)

    def test_the_words_it_looks_for_are_the_relays(self):
        sys.path.insert(0, str(support.REPO / 'payload/agents/lib'))
        from wb_relay.protocol import answers, questions
        from wb_relay.protocol.types import Question
        notice = questions.timed_out(Question(2, 'coder', scripts.Q_ROUND, False, 0.0, limit=questions.LIMIT))
        self.assertIn(scripts.NOTICE_MARK, notice)
        self.assertIn('{wait} ' + scripts.HOLD_MARK, Path(answers.__file__).read_text())

if __name__ == '__main__':
    unittest.main()
