#!/usr/bin/env python3
"""The relay's four-agent policy (FourPolicy in agent-pair), without agents or tmux.
Run: tests/run.py four (under a second for this file; or run it directly).

The first 18 tests cover the routing rules; a reply names the message it answers. The rest cover the bugs a review
by Codex reproduced, and the contract the policy shares with the pair."""
import itertools
import os
from pathlib import Path
import sqlite3
import subprocess
import sys
import tempfile
import unittest

import types

# Since 2026-12-09 (integration) the four-agent core lives inside agent-pair, its names prefixed FOUR_; this test sees
# it under its old module names. AGENT_PAIR_UNDER_TEST picks the file (default: the integration copy beside tests/).
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import support  # noqa: E402
from relay.legacy_split import relay_loader  # noqa: E402

MODULE = Path(os.environ.get('AGENT_PAIR_UNDER_TEST', support.home() / '.local/bin/agent-pair'))
_pair = relay_loader.load(MODULE, 'agent_pair_four')
policy = types.SimpleNamespace(FourPolicy=_pair.FourPolicy, ROLES=_pair.FOUR_ROLES, DUPLICATE=_pair.FOUR_DUPLICATE,
                               CRASH_POINTS=_pair.FOUR_CRASH_POINTS, REVIEW_AFTER=_pair.FOUR_REVIEW_AFTER)

MEMBERS = {'orchestrator': 'Agent 4', 'researcher': 'Agent 3', 'auditor': 'Agent 2', 'coder': 'Agent 1'}


class Clock:
    def __init__(self):
        self.t = 1_000_000.0

    def __call__(self):
        return self.t


class Boom(Exception):
    pass


class PolicyTest(unittest.TestCase):
    def setUp(self):
        self.clock = Clock()
        self.c = self.journal(':memory:', MEMBERS)
        self.ids = itertools.count(1)

    def journal(self, path, members=None):
        """A policy on a journal, closed when the test ends."""
        opened = policy.FourPolicy(path, members, now=self.clock)
        self.addCleanup(opened.db.close)
        return opened

    def event(self):
        return f'event-{next(self.ids)}'

    def delivered(self, role):
        """Type the next message to an agent as the runtime would (ready -> started), or None."""
        message = self.c.next_message(role)
        if message:
            self.c.mark(message['id'], 'started')
        return message

    def answering(self, role):
        """What a turn of this agent answers: the message it was given, else the next one the runtime would type."""
        message = self.c.in_flight(role) or self.delivered(role)
        return message['id'] if message else None

    def turn(self, role, text, answering='auto', event=None):
        """An agent's turn ended (the relay's message started it)."""
        if answering == 'auto':
            answering = self.answering(role)
        return self.c.reply(event or self.event(), role, answering, text)

    def tick(self, on=False):
        return self.c.tick(now_shutdown_on=on)

    def dump(self, db=None):
        return list((db or self.c.db).iterdump())

    def research(self):
        self.assertEqual(self.c.start('Find why crowds are missed, then fix it.'), 'task to orchestrator')
        self.assertEqual(self.delivered('orchestrator')['kind'], 'task')
        self.assertEqual(self.turn('orchestrator', 'Researcher: where do the misses come from?'), 'to researcher')
        message = self.delivered('researcher')
        self.assertTrue(message['text'].startswith('[orchestrator · Agent 4 → researcher]'))
        self.assertEqual(self.turn('researcher', 'From the box limit of 32.'), 'to orchestrator')
        self.assertTrue(self.delivered('orchestrator')['text'].startswith('[researcher · Agent 3 → orchestrator]'))

    # --- the 18 tests of test_chain_state.py ---------------------------------------------------------------
    def test_a_whole_cycle_and_every_message_names_its_sender(self):
        self.research()
        self.assertEqual(self.turn('orchestrator', 'Plan:\n1. raise the limit to 64\n2. re-run the test\n**PAIR-HANDOFF**'),
                         'plan v1 to auditor')
        plan = self.delivered('auditor')
        self.assertTrue(plan['text'].startswith('[orchestrator · Agent 4 → auditor · plan v1]'))
        self.assertIn('raise the limit to 64', plan['text'])
        self.assertNotIn('PAIR-HANDOFF', plan['text'])
        self.assertIsNone(self.c.next_message('researcher'))  # Nothing wakes the researcher during execution.
        self.assertEqual(self.turn('auditor', 'Step 1: set the limit to 64 in config.yaml.'), 'step to coder')
        self.assertTrue(self.delivered('coder')['text'].startswith('[auditor · Agent 2 → coder]'))
        self.assertEqual(self.turn('coder', 'Done, config.yaml now says 64.'), 'report to auditor')
        self.assertTrue(self.delivered('auditor')['text'].startswith('[coder · Agent 1 → auditor]'))
        self.assertEqual(self.turn('auditor', 'Both steps checked; 62 of 100 found now.\nPAIR-DONE'),
                         'result to orchestrator')
        result = self.delivered('orchestrator')
        self.assertTrue(result['text'].startswith('[auditor · Agent 2 → orchestrator · result of plan v1]'))
        self.assertEqual(self.c.get('phase'), 'audit')
        self.assertEqual(self.turn('orchestrator', 'Researcher, check the 62: is it real?'), 'to researcher')
        self.assertEqual(self.turn('researcher', 'It is real.'), 'to orchestrator')
        self.assertEqual(self.turn('orchestrator', 'Good.\nPAIR-DONE'), 'done')
        self.assertEqual(self.c.get('phase'), 'done')

    def test_a_blocker_goes_to_the_orchestrator_and_its_decision_comes_back_down(self):
        self.research()
        self.turn('orchestrator', 'Plan: raise the limit.\nPAIR-HANDOFF')
        self.delivered('auditor')  # The plan.
        self.assertEqual(self.turn('auditor', 'Which config, node or server?\nPAIR-BLOCKED'), 'blocker to orchestrator')
        blocker = self.delivered('orchestrator')
        self.assertTrue(blocker['text'].startswith('[auditor · Agent 2 → orchestrator · needs your decision]'))
        self.assertEqual(self.turn('orchestrator', 'Which config does the node read?\nPAIR-CONSULT'), 'to researcher')
        self.assertEqual(self.turn('researcher', 'The node reads node.yaml.'), 'to orchestrator')
        self.assertEqual(self.turn('orchestrator', 'Use node.yaml.'), 'decision to auditor')
        decision = self.delivered('auditor')
        self.assertTrue(decision['text'].startswith('[orchestrator · Agent 4 → auditor · decision]'))
        self.assertEqual(self.c.get('phase'), 'execution')
        # A lower role's ASK or STUCK is a blocker for the orchestrator too, never a question for the human at night.
        self.assertEqual(self.turn('auditor', 'I cannot reach the server.\nPAIR-STUCK'), 'blocker to orchestrator')

    def test_words_from_the_wrong_role_or_phase_move_nothing(self):
        self.research()
        self.turn('orchestrator', 'Researcher, sketch the fix?')
        self.assertEqual(self.turn('researcher', 'Here is a plan.\nPAIR-HANDOFF'), 'to orchestrator')  # Not its word.
        self.assertEqual(self.c.get('phase'), 'research')
        self.turn('orchestrator', 'Plan: raise the limit.\nPAIR-HANDOFF')
        self.turn('auditor', 'Step 1: raise the limit to 64.')
        self.assertEqual(self.turn('coder', 'All finished.\nPAIR-DONE'), 'report to auditor')  # A report, not the end.
        self.assertEqual(self.c.get('phase'), 'execution')
        self.assertEqual(self.turn('orchestrator', 'Another plan.\nPAIR-HANDOFF'), 'ignored: not its turn')
        self.assertEqual(self.c.get('version'), 1)

    def test_a_quoted_or_mentioned_word_has_no_authority(self):
        self.research()
        self.assertEqual(self.turn('orchestrator', 'When you finish, write PAIR-DONE on the last line.'), 'to researcher')
        self.assertEqual(self.turn('researcher', 'Noted.'), 'to orchestrator')
        self.assertEqual(self.turn('orchestrator', 'The auditor ends with:\n> PAIR-DONE'), 'to researcher')
        self.assertEqual(self.c.get('phase'), 'research')

    def test_an_empty_hand_off_asks_for_the_plan(self):
        self.research()
        self.assertEqual(self.turn('orchestrator', 'PAIR-HANDOFF'), 'empty hand-off')
        self.assertEqual(self.c.get('phase'), 'research')
        self.assertIn('needs the plan above it', self.delivered('orchestrator')['text'])

    def test_a_copied_header_and_notes(self):
        self.research()
        self.turn('orchestrator', '[orchestrator · Agent 4 → researcher]\n\nCheck the cap.\nPAIR-NOTE: limit is 32 today')
        message = self.delivered('researcher')
        self.assertEqual(message['text'].count('[orchestrator · Agent 4 → researcher]'), 1)
        self.assertNotIn('PAIR-NOTE', message['text'])
        self.assertEqual(self.c.notes(), ['limit is 32 today'])

    def pause_at_step_one(self):
        self.research()
        self.turn('orchestrator', 'Plan: build temp.py with tests.\nPAIR-HANDOFF')
        self.delivered('auditor')
        self.turn('auditor', 'Step 1: write temp.py and test_temp.py, then run the tests.')
        self.delivered('coder')
        self.assertEqual(self.c.human_typed(self.event(), 'coder', 'Pause after this step.\nPAIR-PAUSE'), 'paused')
        self.assertEqual(self.c.human_turn_ended(self.event(), 'coder', 'Implemented: temp.py and test_temp.py; '
                                                 '8 tests pass. Nothing is running.'), 'checkpoint')
        self.delivered('auditor')

    def test_a_control_word_alone_passes_nothing_on_and_the_sender_is_told(self):
        """Live run 2026-12-10 02:46 (Codex Luna orchestrator): its reply to the task was only "PAIR-CONSULT"; the relay
        passed an empty message to the researcher."""
        self.c.start('Build temp.py with tests.')
        self.delivered('orchestrator')
        self.assertEqual(self.turn('orchestrator', 'PAIR-CONSULT'), 'empty message: told')
        self.assertIsNone(self.c.next_message('researcher'))
        note = self.delivered('orchestrator')['text']
        self.assertIn('only a control word', note)
        self.assertIn('it goes to the researcher (it has not seen the task: include what it needs)', note)
        self.assertEqual(self.turn('orchestrator', 'Researcher: agree the edge cases for temp.py with me.'),
                         'to researcher')
        self.assertIn('agree the edge cases', self.delivered('researcher')['text'])

    def test_a_negated_running_job_in_a_checkpoint_is_not_a_wait(self):
        """Live run 2026-12-10 02:27 (Codex Luna auditor), word for word: held as a job wait, the paused relay never
        got its last checkpoint and Resume sent nothing."""
        self.pause_at_step_one()
        checkpoint = ('Checkpoint, paused at the human\'s request. Step 1 is checked: temp.py and test_temp.py exist and '
                      '8 tests pass. No process is running and no further work was started. Resume by rerunning the '
                      'test command, then send step 2.\nPAIR-WAIT')
        self.assertEqual(self.turn('auditor', checkpoint), 'checkpoint')
        self.assertTrue(self.delivered('orchestrator')['text'].startswith('[auditor · Agent 2 → orchestrator · checkpoint'))
        self.assertFalse(_pair.four_own_work_runs('No process is running and no further work was started.'))
        self.assertTrue(_pair.four_own_work_runs('Training started; about 10 minutes left.'))
        # Live run 02:49, word for word: the "no" is far before "started", in the same sentence.
        self.assertFalse(_pair.four_own_work_runs('Step 1 is checked, and no test file creation, full unittest run, or '
                                                  'final file audit was started.'))
        self.assertTrue(_pair.four_own_work_runs('No errors so far. The full test run is still going.'))

    def test_resume_after_a_checkpoint_held_for_a_job_still_reaches_the_lead(self):
        self.pause_at_step_one()
        self.assertEqual(self.turn('auditor', 'The benchmark is still running in the background.\nPAIR-WAIT 30m'),
                         'waiting for its job before the checkpoint')
        self.assertEqual(self.c.resume(self.event()), 'resumed: the auditor carries on')
        self.assertNotIn('auditor', self.c.get('waits') or {})
        note = self.delivered('auditor')
        self.assertEqual(note['kind'], 'resume')
        self.assertIn('the pause is lifted', note['text'])

    def test_pause_after_current_jobs_passes_a_checkpoint_up_and_resume_leaves_work_owed(self):
        """The human tells the coder to pause once its shell work ends; it goes coder -> auditor ->
        orchestrator. Then Resume, with no step put in by hand (Codex's review: before, nobody owed work after it)."""
        self.research()
        self.turn('orchestrator', 'Plan: train 3 epochs.\nPAIR-HANDOFF')
        self.delivered('auditor')
        self.turn('auditor', 'Step 1: start the training.')
        self.delivered('coder')
        self.assertEqual(self.c.human_typed(self.event(), 'coder',
                                            'When the run ends, pause: I am going to Windows.\nPAIR-PAUSE'), 'paused')
        self.assertEqual(self.c.human_turn_ended(self.event(), 'coder',
                                                 'Checkpoint: epoch 3 of 3 done, weights in runs/x. Resume: evaluate.'),
                         'checkpoint')
        checkpoint = self.delivered('auditor')
        self.assertTrue(checkpoint['text'].startswith('[coder · Agent 1 → auditor · checkpoint, paused by the human]'))
        # The pause instruction travels inside the checkpoint (one turn, not two: a second message got a second reply).
        self.assertIn('Finish only what is already running', checkpoint['text'])
        self.assertIn('your reply goes to the orchestrator', checkpoint['text'])
        self.assertIsNone(self.c.next_message('auditor'))
        self.assertEqual(self.turn('auditor', 'Checked: weights are there. Paused at step 2.'), 'checkpoint')
        self.assertTrue(self.delivered('orchestrator')['text'].startswith('[auditor · Agent 2 → orchestrator · checkpoint'))
        self.assertEqual(self.turn('orchestrator', 'Understood, waiting for the human.'), 'paused')
        self.assertEqual(self.c.status_view()['mode'], 'paused')
        self.assertEqual(self.c.outbox('ready'), [])
        self.assertIsNone(self.c.get('owes'))
        # Resume: exactly one ready message, to the phase's lead (the auditor in execution, which drives the coder),
        # telling it the pause is lifted. Live reopen test 2026-12-10: sent to the coder instead, the auditor never
        # heard the pause was lifted and the two bounced "we stay paused" every few seconds.
        self.assertEqual(self.c.resume(self.event()), 'resumed: the auditor carries on')
        ready = self.c.outbox('ready')
        self.assertEqual([(m['to'], m['kind']) for m in ready], [('auditor', 'resume')])
        self.assertIn('the pause is lifted', ready[0]['text'])
        self.assertIn('Carry on from your checkpoint', ready[0]['text'])
        self.assertIn('Your next reply goes to the coder.', ready[0]['text'])
        self.assertEqual(self.c.get('owes'), 'auditor')
        self.assertEqual(self.delivered('auditor')['kind'], 'resume')
        self.assertEqual(self.turn('auditor', 'The pause is lifted. Step 2: evaluate.'), 'step to coder')

    def test_typing_to_an_agent_is_private(self):
        self.research()
        self.assertEqual(self.c.human_typed(self.event(), 'researcher', 'what do you think of option B?'), 'private')
        self.assertEqual(self.c.human_turn_ended(self.event(), 'researcher', 'Option B is slower.'), 'private')
        self.assertEqual(self.c.outbox('ready'), [])
        self.assertEqual(self.c.get('owes'), 'orchestrator')

    def test_a_stuck_orchestrator_decides_alone_after_30_minutes_when_the_pc_shuts_down(self):
        self.research()
        self.assertEqual(self.turn('orchestrator', 'I need the server password.\nPAIR-STUCK'), 'stuck')
        self.assertIsNone(self.tick(on=True))
        self.clock.t += 29 * 60
        self.assertIsNone(self.tick(on=True))
        self.clock.t += 2 * 60
        self.assertEqual(self.tick(on=True), 'told the orchestrator the human is away')
        self.assertIn('Decide yourself', self.delivered('orchestrator')['text'])
        self.assertIsNone(self.tick(on=True))  # Once.
        # With the shutdown off it simply waits for the human.
        other = self.journal(':memory:', MEMBERS)
        other.start('x')
        task = other.next_message('orchestrator')
        other.mark(task['id'], 'started')
        other.reply('e1', 'orchestrator', task['id'], 'Need a password.\nPAIR-STUCK')
        self.clock.t += 5 * 3600
        self.assertIsNone(other.tick(now_shutdown_on=False))
        other.human_answered('e2', 'It is in Bitwarden.')
        self.assertIn("the human's answer", other.next_message('orchestrator')['text'])
        self.assertEqual(other.get('owes'), 'orchestrator')

    def test_a_long_loop_is_reviewed_by_the_orchestrator(self):
        self.research()
        self.turn('orchestrator', 'Plan: fix the flaky test.\nPAIR-HANDOFF')
        for n in range(policy.REVIEW_AFTER):
            self.assertEqual(self.turn('auditor', f'Try fix {n}.'), 'step to coder')
            self.turn('coder', 'Still flaky.')
        self.assertEqual(self.turn('auditor', 'Try yet another fix.'), 'review by orchestrator')
        self.assertEqual(self.c.get('phase'), 'decision')
        self.assertEqual(self.turn('orchestrator', 'Stop fixing; mark it skipped and move on.'), 'decision to auditor')

    # The live test of 2026-12-09 (four Claude Haiku 5.5, low effort): the orchestrator's first reply, word for word.
    HAIKU_TOP = ('Consulting the researcher on the edge cases before writing any code.\n\nPAIR-CONSULT\n\nResearcher, '
                 'please agree the edge cases for `temp.py` with me before I write it. Proposed spec:\n\n'
                 '- `to_celsius(f)`: `(f - 32) * 5 / 9`\n- `to_fahrenheit(c)`: `c * 9 / 5 + 32`\n'
                 '- Absolute zero: raise `ValueError` if the input is below absolute zero.\n\n'
                 'Reply with agreed changes, or "agreed" if none.\n\nPAIR-WAIT 20m')

    def test_the_live_haiku_reply_consult_mid_message_and_wait_reaches_the_researcher(self):
        self.c.start('Build temp.py with tests.')
        self.delivered('orchestrator')
        self.assertEqual(self.turn('orchestrator', self.HAIKU_TOP), 'to researcher')
        text = self.delivered('researcher')['text']
        self.assertTrue(text.startswith('[orchestrator · Agent 4 → researcher]'))
        self.assertIn('Proposed spec', text)
        self.assertNotIn('PAIR-', text)
        self.assertEqual(self.c.get('owes'), 'researcher')
        self.assertEqual(self.turn('researcher', 'Agreed, add a test at exactly -459.67.'), 'to orchestrator')
        self.assertIsNone(self.tick())  # No check-in for a wait that was really a message.

    def test_a_wait_under_a_message_for_the_partner_is_delivered_in_every_role(self):
        self.research()
        self.turn('orchestrator', 'Plan: raise the limit.\nPAIR-HANDOFF')
        self.delivered('auditor')
        self.assertEqual(self.turn('auditor', 'Coder, set the limit to 64 in config.yaml and run the test.\n'
                                              'PAIR-WAIT'), 'step to coder')
        self.assertEqual(self.turn('coder', 'Auditor: done, config.yaml says 64 and the test passes now.\n'
                                            'PAIR-WAIT 5m'), 'report to auditor')
        self.assertEqual(self.turn('auditor', 'Plan cannot go on: the config is read-only for us.\nPAIR-BLOCKED'),
                         'blocker to orchestrator')
        # In a decision, an orchestrator that waits under a message to the researcher is consulting it.
        self.assertEqual(self.turn('orchestrator', 'Researcher, is there a writable copy of config.yaml anywhere?\n'
                                                   'PAIR-WAIT'), 'to researcher')
        self.assertEqual(self.turn('researcher', 'Yes: config.local.yaml overrides it.'), 'to orchestrator')
        self.assertEqual(self.turn('orchestrator', 'Use config.local.yaml.\n\nPAIR-CONSULT\n'), 'to researcher')

    def test_the_live_codex_researcher_answer_with_a_bare_wait_reaches_the_orchestrator(self):
        self.c.start('Build temp.py with tests.')
        self.delivered('orchestrator')
        self.turn('orchestrator', 'To researcher (Agent 3): do you agree with ValueError below absolute zero?')
        self.delivered('researcher')
        answer = ('I agree: raise `ValueError` below absolute zero rather than clamp. Keep `nan` passing through '
                  'unchanged; Python comparisons with `nan` are false, so it naturally bypasses the check. `-inf` '
                  'should be rejected and `+inf` should pass.\n\nPAIR-WAIT')
        self.assertEqual(self.turn('researcher', answer), 'to orchestrator')
        text = self.delivered('orchestrator')['text']
        self.assertIn('I agree', text)
        self.assertNotIn('PAIR-WAIT', text)
        self.assertEqual(self.c.get('waits') or {}, {})
        # In a decision, an orchestrator's message with a wait goes to the auditor unless it names the researcher.
        self.turn('orchestrator', 'Plan: write temp.py.\nPAIR-HANDOFF')
        self.turn('auditor', 'Which file name do we use for the tests?\nPAIR-BLOCKED')
        self.assertEqual(self.turn('orchestrator', 'Use test_temp.py next to temp.py, with plain unittest only.\n'
                                                   'PAIR-WAIT'), 'decision to auditor')

    def test_a_control_word_on_the_first_line_counts_and_is_removed(self):
        """Live run 5 (four Codex GPT-5.6-Luna, low): the orchestrator opened its plan with PAIR-HANDOFF."""
        self.research()
        plan = ('PAIR-HANDOFF\n\nReview this implementation plan before it goes to the coder. Build `temp.py` with '
                '`to_celsius(f)` and `to_fahrenheit(c)`.\n\n- Do not round.')
        self.assertEqual(self.turn('orchestrator', plan), 'plan v1 to auditor')
        text = self.delivered('auditor')['text']
        self.assertTrue(text.startswith('[orchestrator · Agent 4 → auditor · plan v1]\n\nReview this'))
        self.assertNotIn('PAIR-', text)
        self.turn('auditor', 'Plan cannot go on.\nPAIR-BLOCKED')
        self.delivered('orchestrator')
        self.turn('orchestrator', 'Go ahead with plan v1 as written.')  # The decision.
        self.delivered('auditor')
        # Both ends: one hand-off, and neither word reaches the auditor.
        self.turn('auditor', 'Done.\nPAIR-DONE')
        self.delivered('orchestrator')
        self.assertEqual(self.turn('orchestrator', 'PAIR-HANDOFF\n\nPlan two: add a README.\n\nPAIR-HANDOFF'),
                         'plan v2 to auditor')
        self.assertNotIn('PAIR-', self.delivered('auditor')['text'])
        # A reply that is only a wait names no job: the relay answers it at once, the first time (live run
        # 2026-12-10 01:23: a Luna orchestrator lost 45 minutes to bare waits and 15-minute check-ins).
        self.assertEqual(self.turn('auditor', 'PAIR-WAIT'), 'bare wait: told')
        note = self.delivered('auditor')['text']
        self.assertIn('nothing above it', note)
        self.assertIn('it goes to the coder', note)
        self.assertEqual(self.turn('auditor', 'PAIR-WAIT'), 'waiting')  # A second bare wait: the normal check-in.

    def test_run_6_the_task_names_its_route_check_ins_say_where_replies_go_and_a_bare_hand_off_is_refused(self):
        """Live run 6 (four Codex GPT-5.6-Luna, low): a headerless task answered with PAIR-WAIT twice, then
        PAIR-HANDOFF alone twice."""
        self.c.start('Build temp.py with tests.')
        task = self.delivered('orchestrator')['text']
        self.assertTrue(task.startswith('[the human → orchestrator · the task]\n\nBuild temp.py'))
        self.assertIn('your reply goes to the researcher', task)
        self.assertEqual(self.turn('orchestrator', 'PAIR-WAIT'), 'bare wait: told')
        note = self.delivered('orchestrator')['text']
        self.assertIn('it goes to the researcher (it has not seen the task: include what it needs)', note)
        self.assertEqual(self.turn('orchestrator', 'PAIR-WAIT'), 'waiting')  # Again: the normal check-in follows.
        self.clock.t += 16 * 60
        self.tick()
        self.assertIn('Your next reply goes to the researcher.', self.delivered('orchestrator')['text'])
        self.turn('orchestrator', 'Researcher: please agree the edge cases for temp.py with me.')
        self.turn('researcher', 'No rounding; raise below absolute zero.')
        self.delivered('orchestrator')
        for bare in ('PAIR-HANDOFF', 'As above.\nPAIR-HANDOFF'):
            self.assertEqual(self.turn('orchestrator', bare), 'empty hand-off')
            self.assertIn('write the whole plan out in full', self.delivered('orchestrator')['text'])
        self.assertEqual(self.turn('orchestrator', 'Plan: build temp.py, no rounding.\nPAIR-HANDOFF'), 'plan v1 to auditor')

    def test_a_result_without_any_coder_step_says_so(self):
        """Live run 3: the orchestrator wrote the code itself, handed it on as a plan, and the auditor passed it."""
        self.research()
        self.turn('orchestrator', 'The files are written and all 16 tests pass. Please audit.\nPAIR-HANDOFF')
        self.delivered('auditor')
        self.assertEqual(self.turn('auditor', 'The audit passes.\nPAIR-DONE'), 'result to orchestrator (no coder step)')
        self.assertIn('· the coder took no step in this plan]', self.delivered('orchestrator')['text'])

    def test_a_bare_wait_gets_a_check_in_when_due(self):
        self.research()
        self.turn('orchestrator', 'Plan: train 3 epochs.\nPAIR-HANDOFF')
        self.delivered('auditor')
        self.turn('auditor', 'Step 1: start the training.')
        self.delivered('coder')
        self.assertEqual(self.turn('coder', 'Training started, about 10 minutes.\nPAIR-WAIT 10m'), 'waiting')
        self.assertEqual(self.c.get('owes'), 'coder')
        self.assertIsNone(self.c.next_message('auditor'))
        self.clock.t += 9 * 60
        self.assertIsNone(self.tick())
        self.clock.t += 2 * 60
        self.assertEqual(self.tick(), 'check-in for coder')
        self.assertIn('Check-in', self.delivered('coder')['text'])
        self.assertIsNone(self.tick())  # Once.
        self.assertEqual(self.turn('coder', 'Epoch 3 of 3 done, loss 0.21.'), 'report to auditor')
        # No time given: 15 minutes; a huge time is capped at 45; the agent's own turn before it is due (its job's
        # notice woke it) is its report and cancels the check-in.
        self.turn('auditor', 'Step 2: evaluate.')
        self.assertEqual(self.turn('coder', 'Evaluating.\nPAIR-WAIT'), 'waiting')
        self.assertEqual(self.turn('coder', 'Evaluation: 62 of 100.', answering=None), 'report to auditor')
        self.clock.t += 3600
        self.assertIsNone(self.tick())
        self.turn('auditor', 'Step 3: full run.')
        self.turn('coder', 'Full run started.\nPAIR-WAIT 6h')
        self.clock.t += 44 * 60
        self.assertIsNone(self.tick())
        self.clock.t += 2 * 60
        self.assertEqual(self.tick(), 'check-in for coder')

    def test_the_journal_survives_a_restart_and_events_count_once(self):
        folder = Path(tempfile.mkdtemp())
        path = folder / 'journal.db'
        first = policy.FourPolicy(path, MEMBERS, now=self.clock)
        first.start('Task.')
        task = first.next_message('orchestrator')
        self.assertEqual(first.reply('stop-1', 'orchestrator', task['id'], 'Plan A: retry once.\nPAIR-HANDOFF'),
                         'plan v1 to auditor')
        self.assertEqual(first.reply('stop-1', 'orchestrator', task['id'], 'Plan A: retry once.\nPAIR-HANDOFF'),
                         policy.DUPLICATE)
        message = first.next_message('auditor')
        first.mark(message['id'], 'attempted')
        first.db.close()
        again = policy.FourPolicy(path, now=self.clock)  # A new process: members and state come from the journal.
        self.assertEqual((again.get('phase'), again.get('version')), ('execution', 1))
        self.assertEqual([m['status'] for m in again.outbox() if m['to'] == 'auditor'], ['attempted'])
        self.assertEqual(again.reply('stop-1', 'orchestrator', task['id'], 'x'), policy.DUPLICATE)
        # And the restarted relay finishes the exchange: the typed message is what the auditor's turn answers.
        self.assertEqual(again.in_flight('auditor')['id'], message['id'])
        self.assertEqual(again.reply('stop-2', 'auditor', message['id'], 'Step 1: retry once.'), 'step to coder')
        again.db.close()

    # --- turn ownership (Codex's review, 2026-12-09) -------------------------------------------------------
    def test_a_repeated_or_late_reply_advances_the_route_once(self):
        """Codex's check: a second orchestrator reply queued a second message while the researcher owed the first."""
        self.c.start('Task.')
        task = self.delivered('orchestrator')
        self.assertEqual(self.c.reply('s1', 'orchestrator', task['id'], 'Researcher: what limits us?'), 'to researcher')
        # The same reply again under a new event id (a watcher replaying the turn), and a later second reply.
        self.assertEqual(self.c.reply('s1-replayed', 'orchestrator', task['id'], 'Researcher: what limits us?'),
                         'ignored: already answered')
        self.assertEqual(self.c.reply('s2', 'orchestrator', task['id'], 'Also: plan now.\nPAIR-HANDOFF'),
                         'ignored: already answered')
        self.assertEqual(self.c.reply('s1', 'orchestrator', task['id'], 'anything'), policy.DUPLICATE)
        self.assertEqual([(m['to'], m['kind']) for m in self.c.outbox('ready')], [('researcher', 'message')])
        self.assertEqual((self.c.get('owes'), self.c.get('phase'), self.c.get('version')), ('researcher', 'research', 0))
        # A late reply to an answered message from the other side moves nothing either.
        question = self.delivered('researcher')
        self.assertEqual(self.c.reply('s3', 'researcher', question['id'], 'The cap of 32.'), 'to orchestrator')
        self.assertEqual(self.c.reply('s4', 'researcher', question['id'], 'The cap of 32, I said.'),
                         'ignored: already answered')
        self.assertEqual(len(self.c.outbox('ready')), 1)
        log = [r[0] for r in self.c.db.execute('SELECT kind FROM log')]
        self.assertEqual(log.count('repeated reply'), 3)  # Recorded, not routed.

    def test_a_wait_from_an_agent_that_does_not_own_the_turn_changes_nothing(self):
        """Codex's check: during execution a bare PAIR-WAIT from the researcher took the turn from the auditor."""
        self.research()
        old = self.c.outbox()[-2]  # The orchestrator's question to the researcher, answered in research().
        self.turn('orchestrator', 'Plan: raise the limit.\nPAIR-HANDOFF')
        self.delivered('auditor')
        before = self.dump()
        for answering in (old['id'], None):
            self.assertEqual(self.c.reply(self.event(), 'researcher', answering, 'PAIR-WAIT'),
                             'ignored: already answered' if answering else 'ignored: not its turn')
        self.assertEqual(self.c.get('owes'), 'auditor')
        self.assertEqual(self.c.get('waits') or {}, {})
        # A reply naming a message that went to someone else, or none at all, moves nothing.
        plan = self.c.in_flight('auditor')
        self.assertEqual(self.c.reply(self.event(), 'coder', plan['id'], 'Done.'), 'ignored: answers no relay message')
        self.assertEqual(self.c.reply(self.event(), 'coder', 999, 'Done.'), 'ignored: answers no relay message')
        self.assertEqual([line for line in self.dump() if 'INSERT INTO "outbox"' in line or 'INSERT INTO "state"' in line],
                         [line for line in before if 'INSERT INTO "outbox"' in line or 'INSERT INTO "state"' in line])
        self.assertEqual(self.turn('auditor', 'Step 1: raise it to 64.'), 'step to coder')  # The owner still can.

    def test_a_late_reply_to_a_message_of_an_older_plan_moves_nothing(self):
        self.research()
        self.turn('orchestrator', 'Plan: raise the limit.\nPAIR-HANDOFF')
        plan_one = self.delivered('auditor')
        self.assertEqual(self.c.turn_failed(self.event(), 'auditor', 'failed (rate limit)'), 'told the orchestrator')
        note = self.delivered('orchestrator')
        self.assertIn('your reply goes to the auditor', note['text'])
        self.assertEqual(self.turn('orchestrator', 'New plan: lower the threshold instead.\nPAIR-HANDOFF'),
                         'plan v2 to auditor')
        self.assertEqual(self.c.reply(self.event(), 'auditor', plan_one['id'], 'Step 1 for plan one.'),
                         'ignored: not its turn')
        self.assertEqual(self.c.outbox('ready')[-1]['kind'], 'plan')
        self.assertEqual(self.turn('auditor', 'Step 1: lower the threshold to 0.3.'), 'step to coder')

    def test_setup_acknowledgements_count_once_and_start_the_task(self):
        c = self.c
        c.setup({role: f'[relay → {role} · setup]\n\nReply READY.' for role in policy.ROLES}, task='Build temp.py.')
        self.assertEqual(c.start('Build temp.py.'), 'waiting for the agents to be ready')
        briefs = {role: c.next_message(role) for role in policy.ROLES}
        self.assertIsNone(c.get('owes'))  # A brief hands nobody the turn.
        for role in ('coder', 'auditor', 'researcher'):
            self.assertEqual(c.reply(self.event(), role, briefs[role]['id'], 'READY'), 'ready')
        self.assertEqual(c.reply(self.event(), 'coder', briefs['coder']['id'], 'READY'), 'ignored: already answered')
        self.assertEqual(c.outbox('ready')[-1]['kind'], 'setup')
        self.assertEqual(c.reply(self.event(), 'orchestrator', briefs['orchestrator']['id'], 'READY'),
                         'all ready: task to orchestrator')
        self.assertEqual([(m['to'], m['kind']) for m in c.outbox('ready')], [('orchestrator', 'task')])
        self.assertEqual(c.start('Build temp.py.'), 'already started')
        view = c.status_view()
        self.assertTrue(all(view[role + '_ready'] for role in policy.ROLES))

    def test_a_reply_mixed_with_the_humans_words_is_held_and_asked_again(self):
        self.research()
        self.assertEqual(self.c.reply(self.event(), 'orchestrator', self.answering('orchestrator'),
                                      'Researcher, check X. Also, to the human: yes, lunch at 1.', mixed=True), 'held')
        note = self.delivered('orchestrator')
        self.assertIn('Send the part meant for the relay again', note['text'])
        self.assertEqual(self.c.outbox('ready'), [])
        self.assertEqual(self.turn('orchestrator', 'Researcher, check X.'), 'to researcher')

    # --- one transaction per event (Codex's review, 2026-12-09) --------------------------------------------
    def test_a_failure_at_any_point_of_an_event_leaves_the_journal_unchanged_and_a_retry_applies_once(self):
        for point in policy.CRASH_POINTS:
            with self.subTest(point=point):
                self.setUp()
                self.research()
                answering = self.answering('orchestrator')
                before = self.dump()

                def crash(where, point=point):
                    if where == point:
                        raise Boom(point)
                self.c.crash_at = crash
                with self.assertRaises(Boom):
                    self.c.reply('stop-7', 'orchestrator', answering, 'Plan: raise the limit.\nPAIR-HANDOFF')
                self.assertFalse(self.c.db.in_transaction)
                self.assertEqual(self.dump(), before, point)
                self.c.crash_at = None
                self.assertEqual(self.c.reply('stop-7', 'orchestrator', answering,
                                              'Plan: raise the limit.\nPAIR-HANDOFF'), 'plan v1 to auditor')
                after = self.dump()
                self.assertEqual(self.c.reply('stop-7', 'orchestrator', answering, 'Plan: raise the limit.\nPAIR-HANDOFF'),
                                 policy.DUPLICATE)
                self.assertEqual(self.dump(), after)
                self.assertEqual(len([m for m in self.c.outbox() if m['kind'] == 'plan']), 1)
                self.assertEqual((self.c.get('version'), self.c.get('owes')), (1, 'auditor'))

    def test_controls_and_ticks_are_whole_too(self):
        self.research()
        self.turn('orchestrator', 'I need the server password.\nPAIR-STUCK')
        before = self.dump()
        self.c.crash_at = lambda where: (_ for _ in ()).throw(Boom()) if where == 'message queued' else None
        with self.assertRaises(Boom):
            self.c.human_answered('answer-1', 'It is in Bitwarden.')
        self.assertEqual(self.dump(), before)
        self.c.crash_at = None
        self.assertEqual(self.c.human_answered('answer-1', 'It is in Bitwarden.'), 'answer to orchestrator')
        self.assertEqual(self.c.human_answered('answer-1', 'It is in Bitwarden.'), policy.DUPLICATE)
        self.assertEqual(len([m for m in self.c.outbox() if m['kind'] == 'answer']), 1)

    # -I drops PYTHONDONTWRITEBYTECODE, so the child says it itself: a bytecode cache beside the staged agent-pair
    # (~/.local/bin/__pycache__) broke the repo suite's checks of that folder when it ran after this one.
    CHILD = ('import os, sys\n'
             'sys.dont_write_bytecode = True\n'
             'sys.path.insert(0, sys.argv[5])\n'
             'import relay_loader\n'
             'm = relay_loader.load(sys.argv[1], "agent_pair_four")\n'
             'p = m.FourPolicy(sys.argv[2], now=lambda: 2_000_000.0)\n'
             'p.crash_at = lambda where: os._exit(17) if where == sys.argv[4] else None\n'
             'p.reply("stop-9", "orchestrator", int(sys.argv[3]), "Plan: raise the limit.\\nPAIR-HANDOFF")\n')

    def test_a_process_killed_mid_event_leaves_the_journal_unchanged(self):
        """A real crash (the process dies with the transaction open), not an exception: SQLite rolls it back."""
        for point in ('reply accepted', 'message queued', 'before commit'):
            with self.subTest(point=point):
                path = Path(tempfile.mkdtemp()) / 'journal.db'
                first = policy.FourPolicy(path, MEMBERS, now=self.clock)
                first.start('Task.')
                task = first.next_message('orchestrator')
                first.mark(task['id'], 'started')
                before = self.dump(first.db)
                first.db.close()
                # -B: -I ignores PYTHONDONTWRITEBYTECODE, and a cache written beside the staged agent-pair would make
                # the repository's staged-file checks fail when they run after this suite.
                child = subprocess.run([sys.executable, '-I', '-B', '-c', self.CHILD, str(MODULE), str(path),
                                        str(task['id']), point, str(Path(relay_loader.__file__).parent)],
                                       capture_output=True, text=True, timeout=30)
                self.assertEqual(child.returncode, 17, child.stderr)
                again = policy.FourPolicy(path, now=self.clock)
                self.assertEqual(self.dump(again.db), before)
                self.assertEqual(again.reply('stop-9', 'orchestrator', task['id'], 'Plan: raise the limit.\nPAIR-HANDOFF'),
                                 'plan v1 to auditor')
                self.assertEqual(again.reply('stop-9', 'orchestrator', task['id'], 'Plan again.\nPAIR-HANDOFF'),
                                 policy.DUPLICATE)
                self.assertEqual(len(again.outbox('ready')), 1)
                again.db.close()

    # --- pause and resume ----------------------------------------------------------------------------------
    def test_while_paused_the_agent_at_work_finishes_and_its_message_waits_for_resume(self):
        self.research()
        self.turn('orchestrator', 'Plan: raise the limit.\nPAIR-HANDOFF')
        self.delivered('auditor')  # The auditor is at work on the plan.
        self.assertEqual(self.c.pause(self.event(), 'dinner'), 'paused')  # Its running turn's reply is the checkpoint.
        self.assertEqual(self.c.get('paused')['checkpoint_from'], 'auditor')
        self.assertIsNone(self.c.next_message('auditor'))  # No pause note on top of its running turn.
        self.assertEqual(self.turn('auditor', 'Read the plan; step 1 will be the config change.'), 'checkpoint')
        checkpoint = self.delivered('orchestrator')
        self.assertIn('your reply stays with the human', checkpoint['text'])
        self.assertEqual(self.turn('orchestrator', 'Noted.'), 'paused')
        self.assertEqual(self.c.resume(self.event()), 'resumed: the auditor carries on')
        self.assertEqual([(m['to'], m['kind']) for m in self.c.outbox('ready')], [('auditor', 'resume')])
        # The other way: the human pauses the coder while the auditor is at work; the auditor's step is kept and
        # goes out only after Resume.
        self.turn('auditor', 'Step 1: change the config.')
        self.delivered('coder')
        self.turn('coder', 'Changed.')
        self.delivered('auditor')
        self.assertEqual(self.c.human_typed(self.event(), 'researcher', 'Pause please.\nPAIR-PAUSE'), 'paused')
        self.assertEqual(self.turn('auditor', 'Step 2: run the test.'), 'step to coder (waits for Resume)')
        self.assertIsNone(self.c.next_message('coder'))
        self.assertEqual(self.c.resume(self.event()), 'resumed')  # A message is ready: no extra note.
        self.assertEqual(self.c.next_message('coder')['kind'], 'step')

    def test_pause_from_the_controls_reaches_an_agent_waiting_on_its_own_job(self):
        self.research()
        self.turn('orchestrator', 'Plan: train 3 epochs.\nPAIR-HANDOFF')
        self.turn('auditor', 'Step 1: train 3 epochs.')
        self.assertEqual(self.turn('coder', 'Training started.\nPAIR-WAIT 30m'), 'waiting')
        self.assertEqual(self.c.pause(self.event(), 'going to Windows'), 'paused')
        note = self.delivered('coder')
        self.assertEqual(note['kind'], 'pause')
        self.assertIn('Your checkpoint goes to the auditor.', note['text'])
        self.assertEqual(self.turn('coder', 'Epoch 2 of 3 still running.\nPAIR-WAIT 10m'),
                         'waiting for its job before the checkpoint')
        self.clock.t += 11 * 60
        self.assertEqual(self.tick(), 'check-in for coder')
        self.assertIn('write your checkpoint', self.delivered('coder')['text'])
        self.assertEqual(self.turn('coder', 'Done: weights in runs/x. Resume: evaluate.'), 'checkpoint')
        self.assertEqual(self.c.next_message('auditor')['kind'], 'checkpoint')

    # --- the shutdown switch, the end, and the status -------------------------------------------------------
    def test_the_stuck_rule_follows_the_pc_wide_shutdown_switch_from_the_runtime(self):
        self.research()
        self.turn('orchestrator', 'I need the server password.\nPAIR-STUCK')
        self.assertEqual(self.c.status_view()['mode'], 'waiting')
        self.clock.t += 2 * 3600
        self.assertIsNone(self.tick(on=False))  # Shutdown off: wait for the human however long.
        self.assertIsNone(self.tick(on=True))   # Switched on now (the human is at the PC): the 30 minutes start now.
        self.clock.t += 29 * 60
        self.assertIsNone(self.tick(on=True))
        self.assertIsNone(self.tick(on=False))  # Off again, then on: counting starts over.
        self.assertIsNone(self.tick(on=True))
        self.clock.t += 29 * 60
        self.assertIsNone(self.tick(on=True))
        self.clock.t += 2 * 60
        self.assertEqual(self.tick(on=True), 'told the orchestrator the human is away')
        self.assertEqual([m['kind'] for m in self.c.outbox('ready')], ['away'])
        with self.assertRaises(TypeError):
            self.c.tick()  # The runtime must always say what the switch is.

    def test_manual_end_is_not_the_agents_done(self):
        self.research()
        self.assertEqual(self.c.finish('ended in the controls', by='human', event_id='end-1'), 'ended by the human')
        self.assertEqual((self.c.get('end_reason'), self.c.power_off_allowed()), ('by you', False))
        view = self.c.status_view()
        self.assertEqual((view['mode'], view['reason']), ('stopped', 'by you'))
        self.assertIsNone(self.c.next_message('orchestrator'))
        self.assertEqual(self.turn('orchestrator', 'All done.\nPAIR-DONE'), 'relay finished')
        self.assertFalse(self.c.power_off_allowed())  # A PAIR-DONE after End does not change why it ended.
        other = self.journal(':memory:', MEMBERS)
        other.start('x')
        task = other.next_message('orchestrator')
        self.assertEqual(other.reply('d1', 'orchestrator', task['id'], 'Nothing to do.\nPAIR-DONE'), 'done')
        self.assertEqual((other.get('end_reason'), other.power_off_allowed()), ('done', True))
        self.assertEqual(other.status_view()['reason'], 'done')
        self.assertEqual(other.finish(by='human'), 'relay finished')
        self.assertTrue(other.power_off_allowed())

    def test_the_status_view_has_the_contract_keys(self):
        view = self.c.status_view()
        for key in ('mode', 'reason', 'question', 'notes', 'phase', 'version', 'owes', 'paused'):
            self.assertIn(key, view)
        self.assertNotIn('shutdown', view)  # The runtime's.
        self.research()
        self.turn('orchestrator', 'Which GPU may I use?\nPAIR-NOTE: assuming the 3090\nPAIR-ASK')
        view = self.c.status_view()
        self.assertEqual((view['mode'], view['reason'], view['notes'], view['owes']),
                         ('running', '', 1, 'orchestrator'))
        self.assertEqual(view['question']['text'], 'Which GPU may I use?')
        self.c.human_answered(self.event(), 'The 3090.')
        self.assertIsNone(self.c.status_view()['question'])
        self.c.pause(self.event(), 'tea')
        self.assertEqual((self.c.status_view()['mode'], self.c.status_view()['reason']), ('paused', 'by you'))

    # --- older journals ------------------------------------------------------------------------------------
    def legacy_journal(self):
        """A journal as chain_state.py wrote it before 2026-12-09's rename: the lead is 'top'."""
        path = Path(tempfile.mkdtemp()) / 'journal.db'
        db = sqlite3.connect(str(path), isolation_level=None)
        db.executescript('''
            CREATE TABLE state (key TEXT PRIMARY KEY, value TEXT);
            CREATE TABLE outbox (id INTEGER PRIMARY KEY, to_role TEXT, sender TEXT, kind TEXT, text TEXT, status TEXT,
                created REAL, changed REAL);
            CREATE TABLE inbox (event_id TEXT PRIMARY KEY, seen REAL);
            CREATE TABLE log (id INTEGER PRIMARY KEY, at REAL, kind TEXT, role TEXT, text TEXT);''')
        state = {'members': {'top': 'Agent 4', 'researcher': 'Agent 3', 'auditor': 'Agent 2', 'coder': 'Agent 1'},
                 'phase': 'research', 'version': 0, 'exchanges': 0, 'owes': 'top',
                 'paused': None, 'stuck_since': None, 'shutdown': False, 'waits': {'top': 2e6}}
        for key, value in state.items():
            db.execute('INSERT INTO state VALUES (?, ?)', (key, __import__('json').dumps(value)))
        db.execute("INSERT INTO outbox (to_role, sender, kind, text, status, created, changed) VALUES "
                   "('researcher', 'top', 'message', 'q', 'accepted', 1, 1)")
        db.execute("INSERT INTO outbox (to_role, sender, kind, text, status, created, changed) VALUES "
                   "('top', 'researcher', 'message', '[researcher · Agent 3 → top orchestrator]\n\nThe cap.', "
                   "'ready', 1, 1)")
        db.execute("INSERT INTO log (at, kind, role, text) VALUES (1, 'task', 'top', 'Task.')")
        db.close()
        return path

    def test_an_older_journal_that_says_top_is_read_as_orchestrator(self):
        path = self.legacy_journal()
        look = policy.FourPolicy(path, readonly=True)  # The menu or a hook looking: nothing is rewritten.
        view = look.status_view()
        self.assertEqual((view['owes'], view['waits']), ('orchestrator', {'orchestrator': 2e6}))
        self.assertEqual(look.get('members')['orchestrator'], 'Agent 4')
        look.db.close()
        raw = sqlite3.connect(str(path))
        self.assertEqual(raw.execute("SELECT COUNT(*) FROM outbox WHERE to_role = 'top'").fetchone()[0], 1)
        raw.close()
        c = policy.FourPolicy(path, now=self.clock)  # The relay opening it: brought up to date once.
        self.assertEqual(c.get('owes'), 'orchestrator')
        self.assertIsNone(c.get('shutdown'))
        message = c.next_message('orchestrator')
        self.assertEqual(message['sender'], 'researcher')
        c.mark(message['id'], 'started')
        self.assertEqual(c.reply('e1', 'orchestrator', message['id'], 'Plan: raise the cap.\nPAIR-HANDOFF'),
                         'plan v1 to auditor')
        self.assertEqual(c.db.execute("SELECT COUNT(*) FROM outbox WHERE to_role = 'top' OR sender = 'top'").fetchone()[0], 0)
        self.assertEqual(c.db.execute("SELECT COUNT(*) FROM log WHERE role = 'top'").fetchone()[0], 0)
        c.db.close()
        self.assertEqual(self.journal(path).get('version'), 1)  # Opening again changes nothing.

    def test_old_member_keys_given_by_a_runtime_are_read_as_orchestrator(self):
        c = self.journal(':memory:', {'top': 'Agent 4', 'researcher': 'Agent 3', 'auditor': 'Agent 2',
                                      'coder': 'Agent 1'})
        self.assertEqual(c.get('members')['orchestrator'], 'Agent 4')
        self.assertEqual(c.human_typed('h1', 'top', 'hello'), 'private')


if __name__ == '__main__':
    unittest.main(verbosity=2)
