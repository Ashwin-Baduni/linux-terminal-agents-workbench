#!/usr/bin/env python3
"""Version 3 of the four-agent relay end to end, with stand-in agents: four panes on a private tmux server, the real
relay process, its strip, status and controls. Run (a few minutes): tests/run.py four, or this file directly."""
import json
import sys
import time
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))   # tests/agents: the version-2 harness
import test_four_fake as base  # noqa: E402  The harness of the version-2 tests: private tmux, fakes, notify, power-off.


class Four3WithFakes(base.FourWithFakes):
    def setUp(self):
        super().setUp()
        self.env['AGENT_PAIR_FOUR_PROTOCOL'] = '3'

    def journal(self, sql):
        import sqlite3
        db = sqlite3.connect(f'file:{self.relay / "journal.db"}?mode=ro', uri=True)
        try:
            return db.execute(sql).fetchall()
        finally:
            db.close()

    def test_one_whole_job_request_plan_step_result_done(self):
        top = {'orchestrator': ['READY', 'PAIR-REQUEST researcher\nWhere are people missed?',
                                'PAIR-HANDOFF\nPlan: raise the box limit to 64. Check that it is set.',
                                'The result is verified.\n\nPAIR-DONE']}
        auditor = {'orchestrator': ['READY', 'PAIR-REQUEST coder\nStep 1: set max_boxes to 64 in config.yaml.',
                                    'PAIR-RESULT\nChecked: 64 is set.']}
        self.four(top, auditor)
        status = self.wait_for(lambda s: s.get('mode') == 'stopped', timeout=120, what='the relay to finish')
        self.assertEqual((status['reason'], status['end_reason'], status['version'], status['protocol']), ('done', 'done', 3, 3))
        researcher = ' '.join(self.prompts('researcher', 'coder'))
        coder = ' '.join(self.prompts('coder', 'coder'))
        auditor_heard = ' '.join(self.prompts('auditor', 'orchestrator'))
        top_heard = ' '.join(self.prompts('top', 'orchestrator'))
        # Every message names its sender, its receiver and what it is; nobody hears what is not theirs.
        self.assertRegex(researcher, r'\[orchestrator · Agent 4 → researcher · Agent 3 · request #\d+ · a reply is expected\]')
        self.assertIn('Where are people missed?', researcher)
        self.assertNotIn('max_boxes', researcher)
        self.assertRegex(coder, r'\[auditor · Agent 2 → coder · Agent 1 · request #\d+ · a reply is expected\]')
        self.assertNotIn('Where are people missed?', coder)
        self.assertRegex(auditor_heard, r'plan #\d+ · it stays open until your PAIR-RESULT')
        self.assertRegex(auditor_heard, r'\[coder · Agent 1 → auditor · Agent 2 · reply to your request #\d+\]')
        self.assertRegex(top_heard, r'\[human → orchestrator · Agent 4 · the task #\d+\]')
        self.assertRegex(top_heard, r'\[auditor · Agent 2 → orchestrator · Agent 4 · result of plan #\d+\]')
        # The brief names the agent's own reference folder: for a new relay, the installed one in the memory folder.
        self.assertIn('ai-memory/relay-controls/v3/four/coder/2-your-words.md', coder)
        self.assertEqual(self.journal("SELECT COUNT(*) FROM requests WHERE state = 'open'")[0][0], 0)
        talk = (self.relay / 'conversation.md').read_text()
        self.assertRegex(talk, r'Auditor → Coder · request #\d+')
        self.assertRegex(talk, r'Coder → Auditor · reply to #\d+')
        self.assertTrue((self.relay / 'relay.ansi').exists())

    def test_two_parts_in_one_reply_start_two_agents_at_once(self):
        top = {'orchestrator': ['READY', 'PAIR-REQUEST researcher\nA long research question.\n---\nPAIR-HANDOFF\nPlan: write '
                                'notes.txt. Check that it exists.', 'Noted.', 'All of it is in.\n\nPAIR-DONE']}
        auditor = {'orchestrator': ['READY', 'PAIR-REQUEST coder\nWrite notes.txt.', 'PAIR-RESULT\nnotes.txt exists.']}
        self.four(top, auditor, researcher={'delay': 4})
        # While the researcher is still thinking, the plan has already reached the auditor and the coder has its step.
        self.wait_for(lambda s: 'Write notes.txt' in ' '.join(self.prompts('coder', 'coder')), 60, 'the coder to get its step')
        self.wait_for(lambda s: s.get('mode') == 'stopped', timeout=120, what='the relay to finish')
        self.assertEqual(self.status()['end_reason'], 'done')

    def test_no_link_to_the_coder_is_refused_and_repaired_through_the_auditor(self):
        top = {'orchestrator': ['READY', 'PAIR-REQUEST coder\nSay hello.', 'PAIR-REQUEST auditor\nPlease pass this to the coder: say hello.',
                                'Everyone said hello.\n\nPAIR-DONE']}
        auditor = {'orchestrator': ['READY', 'PAIR-REQUEST coder\nSay hello.', 'PAIR-REPLY\nThe coder said hello.']}
        self.four(top, auditor)
        self.wait_for(lambda s: s.get('mode') == 'stopped', timeout=120, what='the relay to finish')
        top_heard = ' '.join(self.prompts('top', 'orchestrator'))
        self.assertIn('you have no link to the coder', top_heard)
        self.assertIn("was not sent", self.log())
        coder = ' '.join(self.prompts('coder', 'coder'))
        self.assertIn('[auditor · Agent 2 → coder · Agent 1', coder)
        self.assertNotIn('[orchestrator', coder.replace('relay brief', ''))

    def test_when_even_the_orchestrator_cannot_go_on_the_relay_stops_and_the_pc_goes_off(self):
        """The orchestrator is the last backup; then stop, and with shutdown on, power off."""
        self.env['AGENT_PAIR_TIME_SCALE'] = '0.01'   # A ladder step is 3 seconds here.
        self.cli('shutdown', 'on')
        top = {'orchestrator': ['READY', 'PAIR-HANDOFF\nPlan: build it. Check it.', 'Hmm.']}
        auditor = {'orchestrator': ['READY', 'Thinking about it.']}
        self.four(top, auditor, task='A small task.')
        status = self.wait_for(lambda s: s.get('mode') == 'stopped', timeout=120, what='the relay to stop')
        self.assertEqual((status['reason'], status['end_reason']), ('needs you', 'stuck'))
        log = self.log()
        self.assertIn('Checking in on the auditor', log)
        self.assertIn('The orchestrator is told: the auditor has not moved', log)
        self.assertIn('Open when it stopped', (self.relay / 'notes.md').read_text())
        deadline = time.monotonic() + 60
        while time.monotonic() < deadline and not self.powered():
            time.sleep(0.5)
        self.assertEqual(self.powered(), 1, 'the PC was not switched off:\n' + self.log())
        self.assertEqual(self.cli('shutdown').stdout.strip(), 'off')

    def test_a_question_from_the_auditor_and_the_answer_goes_back_to_it(self):
        top = {'orchestrator': ['READY', 'PAIR-HANDOFF\nPlan: build it. Check it.', 'Good.\n\nPAIR-DONE']}
        auditor = {'orchestrator': ['READY', 'PAIR-ASK\nMay the coder delete the old cache?\n---\nPAIR-NOTE\nThe tests are slow.',
                                    'PAIR-RESULT\nBuilt and checked with your answer.']}
        self.four(top, auditor)
        status = self.wait_for(lambda s: (s.get('question') or {}).get('text'), 60, 'the question')
        self.assertEqual((status['question']['by'], status['question']['blocking']), ('auditor', False))
        notes = (self.relay / 'notes.md').read_text()
        self.assertRegex(notes, r'- \d{4}-\d\d-\d\d \d\d:\d\d · Auditor: The tests are slow\.')
        answer = self.tmp / 'answer.txt'
        answer.write_text('Yes, delete it.')
        self.cli('control', self.relay, 'answer', '--text-file', answer)
        self.wait_for(lambda s: s.get('mode') == 'stopped', timeout=120, what='the relay to finish')
        heard = ' '.join(self.prompts('auditor', 'orchestrator'))
        self.assertIn('[human → auditor · Agent 2 · answer to your question]', heard)
        self.assertIn('Yes, delete it.', heard)
        self.assertNotIn('Yes, delete it.', ' '.join(self.prompts('top', 'orchestrator')))


    def test_pause_keeps_mail_back_takes_a_checkpoint_and_resume_finishes_the_job(self):
        top = {'orchestrator': ['READY', 'PAIR-HANDOFF\nPlan: create a.txt with hello. Check it.', 'Nothing to send.',
                                'Verified.\n\nPAIR-DONE']}
        auditor = {'orchestrator': ['READY', 'PAIR-REQUEST coder\nStep 1: create a.txt with hello.',
                                    'Checkpoint: step 1 is written, not yet with the coder.', 'Nothing to send.',
                                    'PAIR-RESULT\nAll checked.'], 'delay': 5}   # The pause lands in its first turn.
        self.four(top, auditor)
        deadline = time.monotonic() + 60
        while time.monotonic() < deadline and not any('plan #' in p for p in self.prompts('auditor', 'orchestrator')):
            time.sleep(0.2)
        self.cli('pause', self.relay)
        status = self.wait_for(lambda s: s.get('mode') == 'paused' and 'auditor' in ((s.get('paused') or {}).get('in') or []),
                               60, 'the pause and the auditor\'s checkpoint')
        self.assertEqual(status['paused']['asked'], ['auditor'])
        time.sleep(3)
        self.assertFalse(any('Step 1' in p for p in self.prompts('coder', 'coder')), 'work went out while paused')
        self.assertIn('every checkpoint is in', self.cli('status', self.relay).stdout)
        self.cli('resume', self.relay)
        status = self.wait_for(lambda s: s.get('mode') == 'stopped', 120, 'the relay to finish after Resume')
        self.assertEqual(status['end_reason'], 'done')
        self.assertTrue(any('Step 1' in p for p in self.prompts('coder', 'coder')))
        auditor_heard = ' '.join(self.prompts('auditor', 'orchestrator'))
        self.assertIn('paused the work', auditor_heard)
        self.assertIn('The human lifted the pause', auditor_heard)
        self.assertIn('Your checkpoint: Checkpoint: step 1 is written', auditor_heard)
        self.assertIn('Checkpoint of the auditor', ' '.join(self.prompts('top', 'orchestrator')))

    def test_a_reopened_relay_comes_back_paused_and_resume_tells_who_holds_what(self):
        top = {'orchestrator': ['READY', 'PAIR-REQUEST researcher\nCheck the logs.', 'PAIR-WAIT 30m\nThinking it over.']}
        self.four(top, {'orchestrator': ['READY']})
        status = self.wait_for(lambda s: 'orchestrator' in (s.get('check_ins') or {}) and len(s.get('sessions') or {}) == 4,
                               90, 'the orchestrator waiting on its own job, four sessions known')
        sessions = status['sessions']
        (self.project / 'fake-plan.json').write_text(json.dumps({
            'orchestrator': ['PAIR-REQUEST researcher\nCheck the logs once more.', 'Verified.\n\nPAIR-DONE'],
            'coder_script': ['Done: {first_line}']}))
        self.tmux('kill-session', '-t', 'work')  # The window closes (the PC went off).
        time.sleep(1.5)
        panes = self.window(*['bash --norc --noprofile'] * 5)
        args = ['revive', self.relay, '--relay', panes[4]]
        for role, pane in zip(base.ORDER, panes):
            args += ['--member', f'{role}={pane}']
        for role in base.ORDER:
            args += ['--member-session', f'{role}={sessions[role]}']
        self.cli(*args)
        self.wait_for(lambda s: s.get('mode') == 'paused', 30, 'the paused relay')
        deadline = time.monotonic() + 30
        while time.monotonic() < deadline and 'Back after the workspace closed' not in self.log():
            time.sleep(0.3)
        time.sleep(2)
        self.cli('resume', self.relay)
        status = self.wait_for(lambda s: s.get('mode') == 'stopped', 120, 'the reopened relay to finish')
        self.assertEqual((status['end_reason'], status['version']), ('done', 3))
        top_heard = ' '.join(e['text'] for e in self.heard(self.relay / 'fake-orchestrator.jsonl') if e['kind'] == 'prompt')
        self.assertIn('The workspace was closed in between', top_heard)
        self.assertIn('You hold: the task #', top_heard)
        self.assertEqual(self.status().get('check_ins'), {})   # Its timer died with the old window.

for name in dir(base.FourWithFakes):
    if name.startswith('test_') and name not in Four3WithFakes.__dict__:
        setattr(Four3WithFakes, name, None)  # The version-2 tests run in their own file.


if __name__ == '__main__':
    # Test names given (a shard of the runner): only those; none: the whole class.
    unittest.main(argv=[sys.argv[0]] + (sys.argv[1:] or ['Four3WithFakes']))
