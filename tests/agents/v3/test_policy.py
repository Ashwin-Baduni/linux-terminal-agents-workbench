#!/usr/bin/env python3
"""Tests for the version-3 rules (policy.py), with a fake clock and no agents.
Run: tests/run.py four (or run this file directly). Each test is a row of the design's failure tables."""
import sys
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
import support  # noqa: E402
sys.path.insert(0, str(support.home() / '.local/share/agent-pair/v3'))   # the staged copy
import policy  # noqa: E402

MIN = 60


class Team:
    """A relay with a fake clock. say(role, text) ends that agent's turn on the message it was given."""

    def __init__(self, task='Build the loader.', started=True):
        self.clock = [1_800_000_000.0]
        self.relay = policy.Relay4(':memory:', now=lambda: self.clock[0])
        self.events = 0
        self.relay.setup({role: f'brief for the {role}' for role in policy.ROLES}, task=task)
        if started:
            for role in policy.ROLES:
                self.say(role, 'READY')

    def key(self):
        self.events += 1
        return f'e{self.events}'

    def give(self, role):
        """Type the agent its next message, if it is free; returns the message its turn now answers."""
        flying = self.relay.in_flight(role)
        if flying:
            return flying
        message = self.relay.next_message(role)
        if message:
            self.relay.mark(message['id'], 'typed')
            self.relay.mark(message['id'], 'started')
        return message

    def say(self, role, text, origin='relay', mixed=False):
        message = self.give(role) if origin == 'relay' else None
        return self.relay.turn_ended(self.key(), role, origin, text, answering=message['id'] if message else None, mixed=mixed)

    def got(self, role):
        """What is typed to the agent next, as text; None when nothing waits."""
        message = self.give(role)
        if not message:
            return None
        line = self.relay.footer(message['id'])  # The runtime adds the relay's line the same way.
        return self.relay.compose(message['id']) + (f'\n\n[relay → {role}] ' + line if line else '')

    def later(self, seconds, busy=None):
        self.clock[0] += seconds
        return self.relay.tick(busy or {})

    def open(self):
        return [(r['number'], r['kind'], r['holder']) for r in self.relay.status_view()['open']]

    def plan(self, text='Plan: 1. the coder creates alpha.txt 2. the coder creates beta.txt. Check both.'):
        """The orchestrator has the task and hands a plan to the auditor; returns the plan's number."""
        out = self.say('orchestrator', 'PAIR-HANDOFF\n' + text)
        return out[0]['number']


def whats(outcomes):
    return [o['what'] for o in outcomes]


class Words(unittest.TestCase):
    def test_the_failed_run_now_ends(self):
        # 2026-12-10 13:45: the auditor's answer went to the coder, 20 "holding" messages, PAIR-ASK swallowed a part, and
        # PAIR-DONE was dropped as "not its turn".
        t = Team('Say hello to everyone in rounds.')
        self.assertIn('[human → orchestrator · Agent 1 · the task #', t.got('orchestrator'))
        out = t.say('orchestrator', 'PAIR-REQUEST researcher\nRound 1: say hi.')
        self.assertEqual((out[0]['to'], out[0]['kind']), ('researcher', 'request'))
        self.assertIn('a reply is expected', t.got('researcher'))
        t.say('researcher', 'Round 1: hi, researcher here')
        self.assertIn('reply to your request', t.got('orchestrator'))
        plan = t.plan('Round 3: confirm that this reached you. Then pass "Round 4: hello" to the coder and report.')
        self.assertIn(f'plan #{plan} · it stays open until your PAIR-RESULT', t.got('auditor'))
        # Round 3: the auditor confirms. It reaches the orchestrator, never the coder, and the plan stays open.
        out = t.say('auditor', 'PAIR-REPLY\nRound 3: auditor heard the orchestrator')
        self.assertEqual((out[0]['to'], out[0]['kind']), ('orchestrator', 'fyi'))
        self.assertIsNone(t.relay.next_message('coder'))
        self.assertIn((plan, 'plan', 'auditor'), t.open())
        self.assertIn(f'update on plan #{plan} · the plan stays open', t.got('orchestrator'))
        self.assertEqual(whats(t.say('orchestrator', 'Good.')), ['quiet'])  # Nobody has to answer an answer.
        # The auditor has nothing in flight, so its next step comes from an own turn after a check-in or at once here.
        t.relay.note_to('auditor', 'probe', 'Are you OK?', request=plan)
        out = t.say('auditor', 'PAIR-REQUEST coder\nRound 4: coder heard the orchestrator. Answer "coder here".')
        step = out[0]['number']
        self.assertIn(f'[auditor · Agent 3 → coder · Agent 4 · request #{step} · a reply is expected]', t.got('coder'))
        out = t.say('coder', 'coder here')
        self.assertEqual((out[0]['to'], out[0]['kind'], out[0]['closes']), ('auditor', 'reply', step))
        self.assertIn(f'reply to your request #{step}', t.got('auditor'))
        out = t.say('auditor', 'PAIR-RESULT\nAll four rounds answered.')
        self.assertEqual(out[0]['closes'], plan)
        self.assertIn(f'result of plan #{plan}', t.got('orchestrator'))
        out = t.say('orchestrator', 'All four agents answered.\n\nPAIR-DONE')
        self.assertEqual((out[0]['what'], out[0]['partial']), ('done', False))
        self.assertTrue(t.relay.power_off_allowed())
        self.assertEqual(t.relay.status_view()['mode'], 'stopped')

    def test_no_link_to_the_coder_is_refused_with_the_way_round(self):
        t = Team()
        t.got('orchestrator')
        out = t.say('orchestrator', 'PAIR-REQUEST coder\nRound 4: say hello.')
        self.assertEqual(whats(out), ['held'])
        self.assertIn('give it to the auditor', out[0]['why'])
        self.assertIsNone(t.relay.next_message('coder'))
        self.assertIn('Nothing was sent', t.got('orchestrator'))

    def test_one_reply_three_receivers(self):
        t = Team()
        t.plan()
        t.got('auditor')
        out = t.say('auditor', 'PAIR-REQUEST coder\nCreate alpha.txt MARK-ALPHA\n---\nPAIR-REQUEST orchestrator\nPer site or per '
                               'stream? MARK-LIMIT\n---\nPAIR-NOTE\nPart two waits on a decision MARK-NOTE')
        self.assertEqual([(o['what'], o.get('to')) for o in out], [('sent', 'coder'), ('sent', 'orchestrator'), ('note', None)])
        coder, top = t.got('coder'), t.got('orchestrator')
        self.assertIn('MARK-ALPHA', coder)
        self.assertNotIn('MARK-LIMIT', coder)
        self.assertNotIn('MARK-NOTE', coder)
        self.assertIn('MARK-LIMIT', top)
        self.assertNotIn('MARK-ALPHA', top)
        note = t.relay.notes()[-1]
        self.assertEqual((note['role'], note['kind'], note['at']), ('auditor', 'note', t.clock[0]))
        self.assertIn('MARK-NOTE', note['text'])
        kinds = {(kind, holder) for _, kind, holder in t.open()}
        self.assertEqual(kinds, {('task', 'orchestrator'), ('plan', 'auditor'), ('request', 'coder'), ('request', 'orchestrator')})

    def test_a_hub_stays_quiet_with_a_few_words_and_is_asked_about_more(self):
        t = Team()
        t.plan()
        t.got('auditor')
        t.say('auditor', 'PAIR-REQUEST coder\nstep one')
        t.relay.note_to('auditor', 'info', 'Carry on.')
        self.assertEqual(whats(t.say('auditor', 'Nothing to send.')), ['quiet'])
        t.relay.note_to('auditor', 'info', 'Carry on.')
        long = 'The coder should now create beta.txt and report the path when it is done, checking the content with cat as before.'
        out = t.say('auditor', long)
        self.assertEqual((whats(out), out[0]['told']), (['held'], True))
        self.assertIn('had no header', t.got('auditor'))
        out = t.say('auditor', 'PAIR-REQUEST coder')  # A bare header sends the kept text.
        self.assertEqual((out[0]['to'], out[0]['text']), ('coder', long))

    def test_the_same_headerless_text_twice_is_kept_as_a_note_for_the_human(self):
        t = Team()
        t.plan()
        t.got('auditor')
        t.say('auditor', 'PAIR-REQUEST coder\nstep one')
        t.relay.note_to('auditor', 'info', 'Carry on.')
        text = 'MARK-N1 the hold loop is over\nMARK-N2 the old brief said: "end with PAIR-DONE"\nMARK-N3 no files changed, all is well'
        t.say('auditor', text)
        out = t.say('auditor', text)
        self.assertEqual((out[0]['what'], out[0]['kept']), ('note', 'sent twice with no header'))
        self.assertEqual((t.relay.notes()[-1]['kind'], t.relay.notes()[-1]['role']), ('no header', 'auditor'))
        self.assertEqual(t.relay.status_view()['mode'], 'running')  # The quoted PAIR-DONE ended nothing.

    def test_two_questions_and_a_reply_closes_only_the_one_it_names(self):
        t = Team()
        t.plan()
        t.got('auditor')
        first = t.say('auditor', 'PAIR-REQUEST orchestrator\nWhich dataset?')[0]['number']
        t.relay.note_to('auditor', 'info', 'x')
        second = t.say('auditor', 'PAIR-REQUEST orchestrator\nWhich threshold?')[0]['number']
        t.got('orchestrator')            # the dataset question
        t.say('orchestrator', 'Thinking.')
        t.got('orchestrator')            # the threshold question starts this turn
        out = t.say('orchestrator', 'PAIR-REPLY\n0.75')
        self.assertEqual(out[0]['closes'], second)
        numbers = [n for n, _, _ in t.open()]
        self.assertIn(first, numbers)
        self.assertNotIn(second, numbers)
        # With no message naming one, a bare reply is ambiguous: nothing is sent and the two are listed.
        third = None
        t.relay.note_to('auditor', 'info', 'x')
        third = t.say('auditor', 'PAIR-REQUEST orchestrator\nWhich seed?')[0]['number']
        t.got('orchestrator')
        t.say('orchestrator', 'Later.')
        t.relay.note_to('orchestrator', 'info', 'x')
        out = t.say('orchestrator', 'PAIR-REPLY\nUse the December set.')
        self.assertEqual(whats(out), ['held'])
        self.assertIn(f'#{first}', out[0]['why'])
        self.assertIn(f'#{third}', out[0]['why'])
        out = t.say('orchestrator', f'PAIR-REPLY #{first}\nUse the December set.')
        self.assertEqual(out[0]['closes'], first)

    def test_a_bare_reply_to_a_plan_never_goes_to_the_coder(self):
        # Codex, round 4: plan #12 arrives while the coder's question is open; "PAIR-REPLY: confirmed" went to the coder.
        t = Team()
        plan = t.plan()
        t.got('auditor')
        t.say('auditor', 'PAIR-REQUEST coder\nstep one')[0]['number']
        t.got('coder')
        question = t.say('coder', 'PAIR-REQUEST auditor\nWhich folder?')[0]['number']
        t.say('orchestrator', 'PAIR-FYI auditor\nConfirm you are on it.', origin='auto')
        t.got('auditor')  # the coder's question
        t.say('auditor', 'One moment.')
        t.got('auditor')  # the orchestrator's FYI
        out = t.say('auditor', 'PAIR-REPLY\nConfirmed.')
        self.assertEqual(whats(out), ['held'])  # A plan and a question are open and this turn names neither.
        out = t.say('auditor', f'PAIR-REPLY #{plan}\nConfirmed.')
        self.assertEqual((out[0]['to'], out[0]['kind']), ('orchestrator', 'fyi'))
        self.assertIn((question, 'request', 'auditor'), t.open())
        self.assertIn((plan, 'plan', 'auditor'), t.open())

    def test_a_leaf_asks_without_closing_its_step_and_reports_in_plain_text(self):
        t = Team()
        t.plan()
        t.got('auditor')
        step = t.say('auditor', 'PAIR-REQUEST coder\nCreate alpha.txt')[0]['number']
        t.got('coder')
        question = t.say('coder', 'PAIR-REQUEST auditor\nWhich folder: /proj or /proj/data?')[0]['number']
        self.assertIn((step, 'request', 'coder'), t.open())
        self.assertIn(f'request #{question}', t.got('auditor'))
        out = t.say('auditor', 'PAIR-REPLY\nUse /proj/data.')
        self.assertEqual(out[0]['closes'], question)
        self.assertIn(f'reply to your request #{question}', t.got('coder'))
        out = t.say('coder', 'Created /proj/data/alpha.txt. cat shows: hello')
        self.assertEqual((out[0]['kind'], out[0]['closes']), ('reply', step))

    def test_an_fyi_opens_nothing_and_a_leafs_answer_to_it_closes_nothing(self):
        t = Team()
        t.plan()
        t.got('auditor')
        step = t.say('auditor', 'PAIR-REQUEST coder\nCreate alpha.txt\n---\nPAIR-FYI coder\nUse tabs, not spaces.')[0]['number']
        self.assertEqual(len([o for o in t.open() if o[2] == 'coder']), 1)
        t.got('coder')
        t.say('coder', 'PAIR-WAIT 10m\nthe build is running')
        self.assertIn('FYI · no reply expected', t.got('coder'))
        out = t.say('coder', 'Noted, tabs.')
        self.assertEqual((out[0]['to'], out[0]['kind']), ('auditor', 'fyi'))
        self.assertIn((step, 'request', 'coder'), t.open())

    def test_a_report_above_a_wait_travels_as_progress(self):
        # 2026-12-10, Luna: a real report sat behind a PAIR-WAIT for 45 minutes.
        t = Team()
        t.plan()
        t.got('auditor')
        step = t.say('auditor', 'PAIR-REQUEST coder\nRun the suite')[0]['number']
        t.got('coder')
        out = t.say('coder', 'Started the suite; the first 40 tests pass.\nPAIR-WAIT 20m')
        self.assertEqual([(o['what'], o.get('kind')) for o in out], [('sent', 'fyi'), ('waiting', None)])
        self.assertIn(f'progress on #{step} · still working', t.got('auditor'))
        self.assertIn((step, 'request', 'coder'), t.open())
        self.assertEqual(t.later(19 * MIN), [])
        self.assertEqual(t.later(1 * MIN), [{'what': 'wake', 'role': 'coder', 'requests': [step]}])
        self.assertIn('your PAIR-WAIT is over', t.got('coder'))
        out = t.say('coder', 'All 212 tests pass.')
        self.assertEqual((out[0]['kind'], out[0]['closes']), ('reply', step))

    def test_only_the_result_closes_a_plan_and_wrong_role_words_send_nothing(self):
        t = Team()
        plan = t.plan()
        t.got('auditor')
        for text, clue in (('All done.\nPAIR-DONE', 'PAIR-RESULT'), ('PAIR-HANDOFF\nA new plan for someone', "orchestrator's word"),
                           ('PAIR-STUCK\nI need the key', 'PAIR-REQUEST orchestrator')):
            out = t.say('auditor', text)
            self.assertEqual(whats(out), ['held'], text)
            self.assertIn(clue, out[0]['why'])
            self.assertEqual(t.relay.status_view()['mode'], 'running')
        self.assertIn((plan, 'plan', 'auditor'), t.open())
        out = t.say('auditor', 'PAIR-RESULT\nBoth files exist.')
        self.assertEqual(out[0]['closes'], plan)
        t.relay.note_to('auditor', 'info', 'x')
        out = t.say('auditor', 'PAIR-RESULT\nAgain.')
        self.assertIn('you hold no open plan', out[0]['why'])

    def test_after_three_notes_for_the_same_fault_the_relay_stops_correcting_at_once(self):
        t = Team()
        t.plan()
        t.got('auditor')
        told = [t.say('auditor', 'PAIR-TO coder\nstep')[0]['told'] for _ in range(4)]
        self.assertEqual(told, [True, True, True, False])
        self.assertTrue(t.say('auditor', 'PAIR-REQUEST researcher\nhi')[0]['told'])   # A different fault is told again.

    def test_a_reply_while_work_below_is_open_is_an_update_and_the_request_stays_open(self):
        # Live run h1, 2026-12-10: the auditor answered "sent; I will relay its answer" and closed the request early.
        t = Team()
        t.got('orchestrator')
        ask = t.say('orchestrator', 'PAIR-REQUEST auditor\nGet a hi from the coder and relay it to me.')[0]['number']
        t.got('auditor')
        out = t.say('auditor', 'PAIR-REQUEST coder\nSay hi.\n---\nPAIR-REPLY\nSent; I will relay its answer once it arrives.')
        self.assertEqual([(o['to'], o['kind']) for o in out], [('coder', 'request'), ('orchestrator', 'fyi')])
        self.assertIn((ask, 'request', 'auditor'), t.open())
        self.assertIn(f'update on #{ask} · it stays open', t.got('orchestrator'))
        t.got('coder')
        t.say('coder', "hi, I'm the coder")
        t.got('auditor')
        out = t.say('auditor', "PAIR-REPLY\nThe coder answered: hi, I'm the coder")
        self.assertEqual((out[0]['kind'], out[0]['closes']), ('reply', ask))

    def test_an_ask_with_no_question_in_it_is_kept_as_a_note(self):
        # Live run h1: Haiku sent "Round one is under way ..." as PAIR-ASK three times.
        t = Team()
        t.got('orchestrator')
        out = t.say('orchestrator', 'PAIR-ASK\nRound one is under way with the researcher.')
        self.assertEqual(whats(out), ['note'])
        self.assertIsNone(t.relay.status_view()['question'])
        t.relay.note_to('orchestrator', 'info', 'x')
        self.assertEqual(whats(t.say('orchestrator', 'PAIR-ASK\nShould I also greet the auditor?')), ['question'])

    def test_a_second_hand_off_is_confirmed_once_and_then_replaces_the_plan(self):
        t = Team()
        t.plan()
        t.got('auditor')
        step = t.say('auditor', 'PAIR-REQUEST coder\nstep one')[0]['number']   # still queued for the coder
        t.relay.note_to('orchestrator', 'info', 'x')
        out = t.say('orchestrator', 'PAIR-HANDOFF\nDid the coder run the blind set? Also use the December sample.')
        self.assertEqual(whats(out), ['held'])
        self.assertIn('still open', t.got('orchestrator'))
        out = t.say('orchestrator', 'PAIR-HANDOFF\nA whole new plan: build gamma.txt instead.')
        new = out[0]['number']
        self.assertEqual([o for o in t.open() if o[1] == 'plan'], [(new, 'plan', 'auditor')])
        self.assertNotIn(step, [n for n, _, _ in t.open()])
        self.assertIsNone(t.relay.next_message('coder'))  # The old plan's waiting step was dropped.

    def test_a_withdrawn_request_is_never_seen_if_it_was_still_waiting(self):
        t = Team()
        t.plan()
        t.got('auditor')
        first = t.say('auditor', 'PAIR-REQUEST coder\nModify A')[0]['number']
        t.relay.note_to('auditor', 'info', 'x')
        out = t.say('auditor', f'PAIR-CANCEL #{first}\n---\nPAIR-REQUEST coder\nModify B')
        self.assertEqual((out[0]['what'], out[0]['seen']), ('cancelled', False))
        self.assertIn('Modify B', t.got('coder'))
        second = out[1]['number']
        t.relay.note_to('auditor', 'info', 'x')
        out = t.say('auditor', f'PAIR-CANCEL #{second}')
        self.assertEqual(out[0]['seen'], True)
        t.say('coder', 'I had changed one line of B.')
        self.assertIn(f'request #{second} withdrawn', t.got('coder'))


class Liveness(unittest.TestCase):
    def stuck_coder(self):
        t = Team()
        t.plan()
        t.got('auditor')
        step = t.say('auditor', 'PAIR-REQUEST coder\nCreate alpha.txt')[0]['number']
        t.got('coder')
        t.say('coder', '')  # Its turn ended with nothing: it holds the step and is idle.
        return t, step

    def test_the_first_check_in_comes_after_five_minutes_and_a_leafs_plain_answer_is_its_report(self):
        t, step = self.stuck_coder()
        self.assertEqual(t.later(1), [])                       # the stall is first seen
        self.assertEqual(t.later(5 * MIN - 2), [])             # 4:59 after: nothing yet (slow networks get their time)
        out = t.later(2)
        self.assertEqual((out[0]['what'], out[0]['role'], out[0]['stage']), ('check-in', 'coder', 1))
        text = t.got('coder')
        self.assertIn(f'[relay → coder · Agent 4 · check-in on #{step}]', text)
        self.assertIn('Are you OK on', text)
        out = t.say('coder', 'It is done: alpha.txt exists.')
        self.assertEqual((out[0]['kind'], out[0]['closes']), ('reply', step))
        self.assertEqual(t.later(30 * MIN, busy={'auditor': True}), [])

    def test_a_silent_coder_goes_to_the_auditor_then_the_orchestrator_then_the_relay_stops(self):
        t, step = self.stuck_coder()
        t.later(1)
        seen = []
        for _ in range(5):
            out = t.later(5 * MIN)
            seen.append((out[0]['what'], out[0].get('role'), out[0].get('lead')))
            for role in policy.ROLES:   # every note is shown, and each agent ends its turn with a few idle words
                while t.relay.next_message(role):
                    t.give(role)
                    t.relay.turn_ended(t.key(), role, 'relay', '' if role == 'coder' else 'Noted.', answering=t.relay.in_flight(role)['id'])
        self.assertEqual(seen, [('check-in', 'coder', None), ('check-in', 'coder', None), ('lead told', 'coder', 'auditor'),
                                ('lead told', 'coder', 'orchestrator'), ('stopped', None, None)])
        view = t.relay.status_view()
        self.assertEqual((view['mode'], view['reason'], view['end_reason']), ('stopped', 'needs you', 'stuck'))
        self.assertTrue(t.relay.power_off_allowed())            # Then the PC may go off.
        self.assertEqual(t.relay.notes()[-1]['kind'], 'stopped')
        self.assertIn(f'#{step}', t.relay.notes()[-1]['text'])

    def test_nobody_is_asked_while_the_work_is_moving(self):
        t = Team()
        t.plan()
        t.got('auditor')
        t.say('auditor', 'PAIR-REQUEST coder\nA long step')
        t.got('coder')
        for _ in range(12):  # an hour of honest work
            self.assertEqual(t.later(5 * MIN, busy={'coder': True}), [])
        self.assertEqual(t.relay.rows("SELECT * FROM messages WHERE kind IN ('probe', 'lead')"), [])

    def test_a_healthy_job_does_not_hide_a_different_stalled_question(self):
        # Codex, round 2, case 6: the orchestrator is "live through the researcher" while the auditor's question sits.
        t = Team()
        t.got('orchestrator')
        t.say('orchestrator', 'PAIR-REQUEST researcher\nA 40-minute research job\n---\nPAIR-HANDOFF\nPlan: build it. Check it.')
        t.got('researcher')
        t.got('auditor')
        question = t.say('auditor', 'PAIR-REQUEST orchestrator\nPer site or per stream?')[0]['number']
        t.got('orchestrator')
        t.say('orchestrator', 'I will think about it.')
        busy = {'researcher': True}
        t.later(1, busy)
        out = t.later(5 * MIN, busy)
        self.assertEqual((out[0]['what'], out[0]['role'], out[0]['number']), ('check-in', 'orchestrator', question))

    def test_the_orchestrator_is_the_last_backup(self):
        t = Team()
        t.got('orchestrator')
        t.say('orchestrator', 'Let me think.')
        t.later(1)
        steps = []
        for _ in range(3):
            out = t.later(5 * MIN)
            steps.append(out[0]['what'])
            while t.relay.next_message('orchestrator'):
                t.say('orchestrator', 'Hmm.')
        self.assertEqual(steps, ['check-in', 'check-in', 'stopped'])

    def test_a_turn_restarts_the_five_minutes_but_the_ladder_keeps_its_place(self):
        t, step = self.stuck_coder()
        t.later(1)
        self.assertEqual(t.later(5 * MIN)[0]['stage'], 1)      # first check-in
        t.got('coder')
        t.say('coder', 'PAIR-WAIT 10m\nthe build is running')  # a real job of its own: nobody is asked meanwhile
        self.assertEqual(t.later(9 * MIN), [])
        self.assertEqual(whats(t.later(1 * MIN)), ['wake'])
        t.got('coder')
        t.say('coder', '')                                     # it wakes and again says nothing
        self.assertEqual(t.later(4 * MIN), [])                 # the five minutes start again...
        out = t.later(1 * MIN + 1)
        self.assertEqual((out[0]['what'], out[0]['stage']), ('check-in', 2))   # ...but this is the second check-in.

    def test_a_researcher_or_auditor_goes_straight_to_the_orchestrator(self):
        for role, how in (('researcher', 'PAIR-REQUEST researcher\nA research job'), ('auditor', 'PAIR-HANDOFF\nPlan: build it. Check it.')):
            t = Team()
            t.got('orchestrator')
            t.say('orchestrator', how)
            t.got(role)
            t.say(role, '' if role == 'researcher' else 'Hmm.')
            t.later(1)
            seen = []
            for _ in range(4):
                out = t.later(5 * MIN)
                seen.append((out[0]['what'], out[0].get('lead')))
                for other in policy.ROLES:
                    while t.relay.next_message(other):
                        t.give(other)
                        t.relay.turn_ended(t.key(), other, 'relay', '' if other == role else 'Noted.', answering=t.relay.in_flight(other)['id'])
            self.assertEqual(seen, [('check-in', None), ('check-in', None), ('lead told', 'orchestrator'), ('stopped', None)], role)

    def test_mail_on_its_way_counts_as_movement(self):
        t = Team()
        t.plan()
        t.later(1)
        self.assertEqual(t.later(60 * MIN), [])    # The plan sits in the auditor's queue (its pane is busy): nobody is asked.
        self.assertEqual(t.relay.rows("SELECT * FROM incidents WHERE holder = 'auditor'"), [])

    def test_a_loop_is_held_and_the_orchestrator_is_told(self):
        t = Team()
        t.plan()
        t.got('auditor')
        outs = []
        for _ in range(4):
            outs.append(t.say('auditor', 'PAIR-REQUEST coder\nHold for the orchestrator.' if not outs else 'PAIR-FYI coder\nHold for the orchestrator.'))
            t.got('coder')
            t.say('coder', 'Holding, as asked.')
            t.got('auditor')
        self.assertTrue(any(o[0].get('held') for o in outs))
        notes = t.relay.rows("SELECT * FROM messages WHERE kind = 'lead' AND to_role = 'orchestrator'")
        self.assertEqual(len(notes), 1)
        self.assertIn('near-identical', notes[0]['body'])


class Human(unittest.TestCase):
    def test_a_question_names_who_asked_and_its_answer_goes_back_to_that_agent(self):
        t = Team()
        t.plan()
        t.got('auditor')
        t.say('auditor', 'PAIR-REQUEST coder\nstep')
        t.got('coder')
        out = t.say('coder', 'PAIR-ASK\nMay I delete the old cache folder?\n---\nPAIR-NOTE\nThe tests are slow.')
        self.assertEqual(whats(out), ['question', 'note'])
        view = t.relay.status_view()
        self.assertEqual((view['question']['by'], view['question']['blocking'], view['mode']), ('coder', False, 'running'))
        self.assertEqual(t.relay.human_answered(t.key(), 'Yes, delete it.'), 'coder')
        text = t.got('coder')
        self.assertIn('[human → coder · Agent 4 · answer to your question]', text)
        self.assertIn('May I delete the old cache folder?', text)
        self.assertIsNone(t.relay.status_view()['question'])

    def test_only_the_orchestrator_can_stop_the_work_for_the_human(self):
        t = Team()
        t.got('orchestrator')
        out = t.say('orchestrator', 'PAIR-STUCK\nI need the API key before anything else can run.')
        self.assertEqual(whats(out), ['stuck'])
        view = t.relay.status_view()
        self.assertEqual((view['mode'], view['reason'], view['question']['by']), ('waiting', 'needs you', 'orchestrator'))
        self.assertEqual(t.later(60 * MIN), [])                 # It waits for the human: nobody is asked.
        self.assertEqual(whats(t.relay.tick({}, shutdown_on=True)), [])
        t.clock[0] += 29 * MIN
        self.assertEqual(t.relay.tick({}, shutdown_on=True), [])
        t.clock[0] += 1 * MIN
        self.assertEqual(whats(t.relay.tick({}, shutdown_on=True)), ['away'])   # 30 minutes after the PC was set to shut down.
        self.assertIn('Decide yourself', t.got('orchestrator'))

    def test_what_the_human_types_to_an_agent_stays_private(self):
        t = Team()
        t.plan()
        t.got('auditor')
        self.assertEqual(t.relay.human_typed(t.key(), 'auditor', 'How is it going?'), 'private')
        out = t.say('auditor', 'It is going well; the coder has step one.\n\nPAIR-DONE', origin='you')
        # Not the auditor's word to end the relay; it hears once that the word reached only the human.
        self.assertEqual(whats(out), ['private', 'told'])
        self.assertEqual(t.relay.status_view()['mode'], 'running')
        notes = t.relay.rows("SELECT body FROM messages WHERE to_role = 'auditor' AND kind = 'info'")
        self.assertEqual(len(notes), 1)
        self.assertIn('PAIR-DONE in it reached only the human', notes[0]['body'])
        out = t.say('auditor', 'I will pass it on.\n\nPAIR-FYI orchestrator\nThe human wants the December sample.', origin='you')
        self.assertEqual([(o['what'], o.get('to')) for o in out], [('private', None), ('sent', 'orchestrator')])

    def test_a_turn_mixed_with_the_humans_words_is_held_before_anything_is_read(self):
        t = Team()
        t.plan()
        t.got('auditor')
        out = t.say('auditor', 'PAIR-NOTE\nsecret for the human\n---\nPAIR-REQUEST coder\nstep', mixed=True)
        self.assertEqual(whats(out), ['held'])
        self.assertEqual([n for n in t.relay.notes() if 'secret' in n['text']], [])
        self.assertIsNone(t.relay.next_message('coder'))

    def test_pause_asks_each_busy_agent_and_resume_gives_everything_back(self):
        t = Team()
        t.got('orchestrator')
        t.say('orchestrator', 'PAIR-REQUEST researcher\nA long job\n---\nPAIR-HANDOFF\nPlan: build it. Check it.')
        t.got('researcher')
        t.got('auditor')
        t.say('auditor', 'PAIR-REQUEST coder\nstep one')
        t.got('coder')
        self.assertEqual(t.relay.pause(t.key(), 'going to Windows', busy={'coder': True, 'researcher': True}), 'paused')
        self.assertEqual(t.relay.status_view()['mode'], 'paused')
        t.say('coder', 'alpha.txt is written.')                     # its running turn ends: the report is kept, not typed
        self.assertIsNone(t.relay.next_message('auditor'))
        self.assertIn('paused the work', t.got('coder'))
        self.assertEqual(t.say('coder', 'Done: alpha.txt. Nothing running.')[0]['missing'], ['researcher'])
        self.assertEqual(t.later(60 * MIN), [])                       # No check-ins while paused.
        self.assertTrue(t.relay.resume(t.key(), reopened=True).startswith('resumed'))
        auditor = t.got('auditor')
        self.assertIn('reply to your request', auditor)               # The coder's report, held during the pause, arrives...
        self.assertIn('The human lifted the pause', auditor)          # ...and carries the pause's end: no extra message,
        self.assertIn('Checkpoint of the coder', auditor)             # so a small model has one thing to answer, not three.
        t.say('auditor', 'Noted.')
        self.assertIsNone(t.relay.next_message('auditor'))
        self.assertIsNone(t.relay.next_message('coder'))              # The coder holds nothing: it is not written to.
        top = t.relay.rows("SELECT body FROM messages WHERE to_role = 'orchestrator' AND kind = 'resume'")[0]['body']
        self.assertIn('The researcher gave no checkpoint', top)
        self.assertIn('background jobs', top)

    def test_done_with_open_work_is_asked_once_then_ends_as_partial(self):
        t = Team()
        plan = t.plan()
        t.relay.note_to('orchestrator', 'info', 'x')
        out = t.say('orchestrator', 'PAIR-DONE\nGood enough.')
        self.assertEqual(whats(out), ['held'])
        self.assertIn(f'plan #{plan} with the auditor', t.got('orchestrator'))
        out = t.say('orchestrator', 'PAIR-DONE\nGood enough; the plan stays unfinished.')
        self.assertEqual((out[0]['what'], out[0]['partial']), ('done', True))
        self.assertEqual(t.relay.get('end_reason'), 'partial')

    def test_the_humans_end_never_lets_the_pc_power_off(self):
        t = Team()
        t.plan()
        self.assertEqual(t.relay.finish(event_id=t.key()), 'stopped')
        self.assertFalse(t.relay.power_off_allowed())
        self.assertEqual(whats(t.say('auditor', 'PAIR-RESULT\nx')), ['ignored'])


class Delivery(unittest.TestCase):
    def test_one_message_per_turn_in_order_and_everyone_can_work_at_once(self):
        t = Team()
        t.got('orchestrator')
        t.say('orchestrator', 'PAIR-REQUEST researcher\nresearch\n---\nPAIR-HANDOFF\nPlan: build it. Check it.')
        self.assertTrue(t.relay.next_message('researcher') and t.relay.next_message('auditor'))  # Both at once.
        t.got('researcher')
        t.got('auditor')
        t.say('auditor', 'PAIR-REQUEST coder\nstep\n---\nPAIR-REQUEST orchestrator\nquestion one')
        t.say('researcher', 'findings')
        first = t.got('orchestrator')
        self.assertIn('question one', first)
        self.assertIn('also queued for you: 1 more, from the researcher', first)
        self.assertIsNone(t.relay.next_message('orchestrator'))       # One at a time.
        t.say('orchestrator', 'PAIR-REPLY\nanswer one')
        self.assertIn('findings', t.got('orchestrator'))

    def test_an_event_is_applied_once_and_an_answered_message_cannot_be_answered_again(self):
        t = Team()
        t.got('orchestrator')
        message = t.relay.in_flight('orchestrator')
        first = t.relay.turn_ended('same', 'orchestrator', 'relay', 'PAIR-HANDOFF\nPlan: build it. Check it.', answering=message['id'])
        again = t.relay.turn_ended('same', 'orchestrator', 'relay', 'PAIR-HANDOFF\nPlan: build it. Check it.', answering=message['id'])
        other = t.relay.turn_ended('other', 'orchestrator', 'relay', 'PAIR-HANDOFF\nPlan: build it. Check it.', answering=message['id'])
        self.assertEqual((first[0]['what'], again[0]['why'], other[0]['why']), ('sent', policy.DUPLICATE, 'answers no open relay message'))
        self.assertEqual(len(t.relay.rows("SELECT * FROM requests WHERE kind = 'plan'")), 1)

    def test_a_message_that_started_no_turn_is_never_typed_again(self):
        t = Team()
        t.plan()
        t.got('auditor')
        t.say('auditor', 'PAIR-REQUEST coder\nstep')[0]['number']
        message = t.relay.next_message('coder')
        t.relay.mark(message['id'], 'typed')
        self.assertEqual(t.relay.delivery_unsure(message['id'], event_id=t.key()), 'told the auditor')
        self.assertIsNone(t.relay.next_message('coder'))
        self.assertIn('did not start a turn', t.got('auditor'))
        self.assertEqual(t.relay.turn_failed(t.key(), 'coder', 'crashed'), 'told the auditor')

    def test_the_status_names_who_holds_what(self):
        t = Team()
        plan = t.plan()
        view = t.relay.status_view()
        self.assertEqual((view['shape'], view['version'], view['mode']), ('four', 3, 'running'))
        self.assertEqual(view['holds']['auditor'], [f'plan #{plan}'])
        self.assertTrue(view['coder_ready'])
        self.assertEqual(view['holds']['orchestrator'][0][:8], 'the task')

    def test_a_leafs_own_turn_with_nothing_owed_stays_in_its_chat(self):
        t = Team()
        self.assertEqual(whats(t.say('coder', 'A background task finished.', origin='auto')), ['quiet'])
        self.assertIsNone(t.relay.next_message('auditor'))


class NightFixes(unittest.TestCase):
    """2026-12-11: the fixes after the first real night of a relay of four."""

    def step(self, t, text='PAIR-REQUEST coder\nRun the suite'):
        out = t.say('auditor', text)
        number = [o for o in out if o.get('kind') == 'request'][0]['number']
        return number

    def setup_coder(self, text='PAIR-REQUEST coder\nRun the suite'):
        t = Team()
        plan = t.plan()
        t.got('auditor')
        number = self.step(t, text)
        t.got('coder')
        return t, plan, number

    def test_short_waits_renewed_before_they_fall_due_raise_no_alarm(self):
        # The night: #43 got PAIR-WAIT 10m, 10m, 5m within six minutes and the auditor was alarmed before the first ran out.
        t, plan, number = self.setup_coder()
        for _ in range(3):
            out = t.say('coder', 'Training runs.\nPAIR-WAIT 10m') if _ == 0 else t.relay.turn_ended(t.key(), 'coder', 'auto', 'PAIR-WAIT 10m')
            self.assertNotIn('lead told', out[-1])
            t.later(3 * MIN)
        self.assertEqual([m for m in t.relay.rows("SELECT * FROM messages WHERE kind = 'alarm'")], [])

    def test_two_real_wakes_and_an_hour_of_silence_alarm_the_auditor_once(self):
        t, plan, number = self.setup_coder()
        t.say('coder', 'PAIR-WAIT 30m')
        told = []
        for _ in range(5):
            t.later(30 * MIN)
            t.got('coder')
            out = t.say('coder', 'PAIR-WAIT 30m')
            told += [o['lead told'] for o in out if o.get('lead told')]
        self.assertEqual(told, ['auditor'])
        alarm = t.got('auditor')
        self.assertIn(f'renewed 2 checks on #{number}', alarm)
        self.assertIn('If it is healthy, write PAIR-NOTHING', alarm)

    def test_a_progress_report_on_the_request_starts_the_alarm_clock_again(self):
        t, plan, number = self.setup_coder()
        t.say('coder', 'PAIR-WAIT 30m')
        for _ in range(4):
            t.later(30 * MIN)
            t.got('coder')
            out = t.say('coder', f'PAIR-FYI auditor #{number}\nEpoch {_} done, loss falling.\n---\nPAIR-WAIT 30m')
            self.assertFalse([o for o in out if o.get('lead told')])
            t.got('auditor')
            t.say('auditor', 'PAIR-NOTHING')

    def test_pair_nothing_is_a_quiet_turn_with_no_repair_note(self):
        t, plan, number = self.setup_coder()
        texts = ['T3 is training, T2\'s scoring is running, and C4 runs beside them. The coder is working.\nPAIR-NOTHING',
                 'PAIR-NOTHING']
        for text in texts:
            t.relay.note_to('auditor', 'info', 'a note')
            t.got('auditor')
            self.assertEqual(whats(t.say('auditor', text)), ['quiet'])
            self.assertIsNone(t.relay.next_message('auditor'))
        out = t.say('coder', 'PAIR-NOTHING\n---\nPAIR-FYI auditor\nhello')
        self.assertEqual(whats(out), ['held'])
        self.assertIn('Use PAIR-NOTHING alone', out[0]['why'])

    def test_a_long_header_less_hub_reply_still_gets_its_repair_note(self):
        t, plan, number = self.setup_coder()
        t.relay.note_to('auditor', 'info', 'a note')
        t.got('auditor')
        out = t.say('auditor', 'Coder, please run the R4 rows now on the three sets and then the C1 table after that, thanks.')
        self.assertEqual(out[0]['why'], 'no header: nobody received it')
        self.assertIn('If it was for nobody, write PAIR-NOTHING', t.got('auditor'))

    def test_the_auditor_accepts_work_the_coder_sent_as_fyi(self):
        t, plan, number = self.setup_coder()
        out = t.say('coder', 'PAIR-FYI auditor\nThe report is written: REPORT.md, 26 lines.')
        self.assertEqual(out[0]['what'], 'sent')
        seen = t.got('auditor')
        self.assertIn(f'progress on #{number}', seen)
        self.assertIn(f'If you checked the finished work, use PAIR-ACCEPT #{number}', seen)
        out = t.say('auditor', f'PAIR-ACCEPT #{number}\nRead REPORT.md; the numbers match the tables.')
        self.assertEqual(whats(out), ['accepted'])
        self.assertNotIn((number, 'request', 'coder'), t.open())
        t.relay.note_to('coder', 'info', 'next')
        self.assertIn(f'The auditor accepted #{number}: Read REPORT.md', t.got('coder'))

    def test_who_may_accept(self):
        t, plan, number = self.setup_coder()
        for role, ok in (('coder', False), ('researcher', False), ('orchestrator', True)):
            t.relay.note_to(role, 'info', 'x')
            t.got(role)
            out = t.say(role, f'PAIR-ACCEPT #{number}\nChecked the files.')
            self.assertEqual(whats(out), ['accepted'] if ok else ['held'], role)
        t2, plan2, number2 = self.setup_coder()
        out = t2.say('coder', f'PAIR-ACCEPT #{plan2}\nDone.')
        self.assertEqual(whats(out), ['held'])
        t2.relay.note_to('auditor', 'info', 'x')
        t2.got('auditor')
        self.assertEqual(whats(t2.say('auditor', f'PAIR-ACCEPT #{number2}')), ['held'])  # It must say what it checked.

    def test_a_plan_with_open_requests_is_confirmed_then_closes_them_and_done_goes_through(self):
        # The night: nine requests answered with PAIR-FYI stayed open; PAIR-DONE was refused and the end was 'partial'.
        t = Team()
        plan = t.plan()
        t.got('auditor')
        numbers = []
        for i in range(3):
            numbers.append(self.step(t, f'PAIR-REQUEST coder\nStep {i}'))
            t.got('coder')
            t.say('coder', f'PAIR-FYI auditor\nStep {i} is done.\n---\nPAIR-WAIT 30m')
            t.got('auditor')
        out = t.say('auditor', f'PAIR-RESULT #{plan}\nAll three steps are done and checked.\n---\nPAIR-NOTE\nThe night went fine.')
        self.assertEqual(whats(out), ['held'])
        ask = t.got('auditor')
        for n in numbers:
            self.assertIn(f'#{n} with the coder', ask)
        self.assertEqual([n['text'] for n in t.relay.notes()], [])  # Nothing of the held reply was done yet.
        out = t.say('auditor', f'PAIR-RESULT #{plan}')
        self.assertIn('sent', whats(out))
        self.assertEqual([o for o in t.open() if o[1] != 'task'], [])
        result = t.got('orchestrator')
        self.assertIn('All three steps are done and checked.', result)
        self.assertIn('The auditor accepted ' + ', '.join('#%d' % n for n in sorted(numbers)) + f' with plan #{plan}', result)
        self.assertEqual([n['text'] for n in t.relay.notes()], ['The night went fine.'])
        out = t.say('orchestrator', 'PAIR-DONE\nAll done.')
        self.assertEqual(whats(out), ['done'])
        self.assertEqual(t.relay.get('end_reason'), 'done')

    def test_the_open_work_list_never_doubles_a_full_stop(self):
        # An open request whose text ends in a full stop was listed as "... suite.. Check each item".
        t = Team()
        plan = t.plan()
        t.got('auditor')
        self.step(t, 'PAIR-REQUEST coder\nRun the full suite.')
        t.got('coder')
        t.say('coder', 'PAIR-FYI auditor\nIt runs.\n---\nPAIR-WAIT 30m')
        t.got('auditor')
        t.say('auditor', f'PAIR-RESULT #{plan}\nDone.')
        ask = t.got('auditor')
        self.assertIn('Run the full suite. Check each item', ask)
        self.assertNotIn('..', ask)

    def test_the_open_work_list_keeps_the_quoted_work_whole(self):
        # A request ending in "cd .." keeps both dots; the note only leaves out its own stop after it.
        t = Team()
        plan = t.plan()
        t.got('auditor')
        self.step(t, 'PAIR-REQUEST coder\nGo up one folder: cd ..')
        t.got('coder')
        t.say('coder', 'PAIR-FYI auditor\nOn it.\n---\nPAIR-WAIT 30m')
        t.got('auditor')
        t.say('auditor', f'PAIR-RESULT #{plan}\nDone.')
        ask = t.got('auditor')
        self.assertIn('Go up one folder: cd .. Check each item', ask)
        self.assertNotIn('cd ... ', ask)

    def test_anything_but_the_bare_result_drops_the_saved_one(self):
        t, plan, number = self.setup_coder()
        t.say('coder', 'PAIR-FYI auditor\nhalf done\n---\nPAIR-WAIT 30m')
        t.got('auditor')
        t.say('auditor', f'PAIR-RESULT #{plan}\nDone.')
        t.got('auditor')
        out = t.say('auditor', 'PAIR-REQUEST coder\nFinish the second half first.')
        self.assertEqual(whats(out), ['sent'])
        self.assertIn((plan, 'plan', 'auditor'), t.open())

    def test_a_wrong_plan_number_is_refused(self):
        t, plan, number = self.setup_coder()
        t.say('coder', 'Done: all pass.')
        t.got('auditor')
        out = t.say('auditor', 'PAIR-RESULT #99999\nAll done.')
        self.assertEqual(whats(out), ['held'])
        self.assertIn('not a plan you hold', out[0]['why'])
        self.assertIn((plan, 'plan', 'auditor'), t.open())

    def test_a_result_cannot_come_with_new_work(self):
        t, plan, number = self.setup_coder()
        t.say('coder', 'Done: all pass.')
        t.got('auditor')
        out = t.say('auditor', f'PAIR-RESULT #{plan}\nDone.\n---\nPAIR-REQUEST coder\nAnd one more thing.')
        self.assertEqual(whats(out), ['held'])

    def test_reply_to_one_request_and_wait_on_the_other(self):
        t = Team()
        t.plan()
        t.got('auditor')
        a = self.step(t, 'PAIR-REQUEST coder\nWrite the report')
        b = self.step(t, 'PAIR-REQUEST coder\nTrain T3')
        t.got('coder')
        out = t.say('coder', f'PAIR-REPLY #{a}\nThe report is written.\n---\nPAIR-WAIT 35m')
        waiting = [o for o in out if o['what'] == 'waiting'][0]
        self.assertEqual(waiting['request'], b)
        self.assertEqual([r['request'] for r in t.relay.rows('SELECT * FROM timers')], [b])

    def test_a_wait_with_several_requests_and_nothing_to_bind_it_asks_for_the_number(self):
        t = Team()
        t.plan()
        t.got('auditor')
        a = self.step(t, 'PAIR-REQUEST coder\nOne')
        b = self.step(t, 'PAIR-REQUEST coder\nTwo')
        out = t.relay.turn_ended(t.key(), 'coder', 'auto', 'PAIR-WAIT 20m')
        self.assertEqual(whats(out), ['held'])
        self.assertIn(f'PAIR-WAIT #{b} 35m', out[0]['why'])
        out = t.relay.turn_ended(t.key(), 'coder', 'auto', f'PAIR-WAIT #{a} 20m')
        self.assertEqual(out[0]['request'], a)

    def test_the_leads_estimate_reaches_the_coder_and_sets_a_bare_wait(self):
        t = Team()
        t.plan()
        t.got('auditor')
        number = self.step(t, 'PAIR-REQUEST coder 40m\nTrain T3 on seed 2.')
        message = t.give('coder')
        line = t.relay.footer(message['id'])
        self.assertIn('expects this to take at least 40 minutes', line)
        self.assertIn(f'PAIR-WAIT #{number} 40m', line)
        out = t.say('coder', 'Started: epoch 1 of 8.\nPAIR-WAIT')
        self.assertAlmostEqual(out[-1]['due'] - t.clock[0], 40 * MIN)
        out = t.relay.turn_ended(t.key(), 'coder', 'auto', f'PAIR-WAIT #{number} 5m')
        self.assertAlmostEqual(out[-1]['due'] - t.clock[0], 5 * MIN)  # An explicit wait is never stretched.

    def test_a_bare_wait_is_thirty_minutes(self):
        t, plan, number = self.setup_coder()
        out = t.say('coder', 'Started.\nPAIR-WAIT')
        self.assertAlmostEqual(out[-1]['due'] - t.clock[0], 30 * MIN)

    def test_a_plain_answer_with_work_open_below_it_stays_open(self):
        t, plan, number = self.setup_coder()
        t.say('coder', 'PAIR-REQUEST auditor\nWhich seed?')
        t.got('auditor')
        t.relay.turn_ended(t.key(), 'coder', 'auto', 'The report is written.')
        self.assertIn((number, 'request', 'coder'), t.open())

    def test_the_missing_receiver_note_names_a_real_partner(self):
        t, plan, number = self.setup_coder()
        out = t.say('coder', 'PAIR-FYI\nprogress')
        self.assertIn('for example PAIR-FYI auditor', out[0]['why'])
        self.assertNotIn('PAIR-FYI coder', out[0]['why'])

    def test_the_relay_line_is_short_for_big_models_and_long_for_small_ones(self):
        t = Team()
        t.plan()
        t.got('auditor')
        number = self.step(t)
        message = t.give('coder')
        big, small = t.relay.footer(message['id'], big=True), t.relay.footer(message['id'])
        self.assertEqual(big, f'When finished, answer under PAIR-REPLY #{number}.')
        self.assertIn('Plain text above a PAIR-WAIT is only progress', small)

    def test_an_old_journal_keeps_its_timers(self):
        import os
        import sqlite3
        import tempfile
        path = os.path.join(tempfile.mkdtemp(), 'journal.db')
        db = sqlite3.connect(path)
        db.execute('CREATE TABLE timers (role TEXT PRIMARY KEY, due REAL, request INTEGER, reason TEXT, renewals INTEGER, since REAL)')
        db.execute('CREATE TABLE requests (id INTEGER PRIMARY KEY, kind TEXT, issuer TEXT, holder TEXT, parent INTEGER, body TEXT, '
                   'state TEXT, opened REAL, closed REAL)')
        db.execute("INSERT INTO timers VALUES ('coder', 123.0, 7, 'r', 2, 100.0)")
        db.commit()
        db.close()
        relay = policy.Relay4(path)
        self.assertEqual(relay.rows('SELECT role, request, due FROM timers'), [{'role': 'coder', 'request': 7, 'due': 123.0}])
        self.assertIn('estimate', [c[1] for c in relay.db.execute('PRAGMA table_info(requests)')])


def until(t, role, text, limit=10):
    """Read the agent's queue until a message holds text; earlier ones are answered with PAIR-NOTHING."""
    for _ in range(limit):
        got = t.got(role)
        if got is None or text in got:
            return got
        t.say(role, 'PAIR-NOTHING')
    return None


class ReviewFixes(unittest.TestCase):
    """What a review of the build by Codex found, 2026-12-11."""

    def coder_with(self, *steps):
        t = Team()
        plan = t.plan()
        t.got('auditor')
        numbers = [t.say('auditor', f'PAIR-REQUEST coder\n{step}')[0]['number'] for step in steps]
        return t, plan, numbers

    def test_accepting_work_that_was_answered_meanwhile_does_nothing(self):
        # Live run n2: the coder's PAIR-REPLY #5 crossed the auditor's PAIR-ACCEPT #5; the accept had been refused.
        t, plan, (a,) = self.coder_with('Run it')
        t.got('coder')
        t.say('coder', 'Done.')
        t.got('auditor')
        self.assertEqual(whats(t.say('auditor', f'PAIR-ACCEPT #{a}\nChecked the file.')), ['quiet'])
        self.assertIsNone(t.relay.next_message('auditor'))

    def test_a_private_turn_is_never_quoted_to_another_agent(self):
        t, plan, (a,) = self.coder_with('Run it')
        t.got('coder')
        t.say('coder', 'private human-only sentence', origin='you')
        for _ in range(5):
            t.later(5 * MIN)
            if t.relay.next_message('coder'):
                t.got('coder')
                t.say('coder', 'ok')
        notes = ' '.join(m['body'] for m in t.relay.rows("SELECT * FROM messages WHERE to_role != 'coder'"))
        self.assertNotIn('private human-only sentence', notes)

    def test_a_bare_result_with_no_saved_draft_changes_nothing(self):
        t, plan, (a,) = self.coder_with('Run it')
        t.relay.note_to('auditor', 'info', 'x')
        t.got('auditor')
        for _ in range(2):
            out = t.say('auditor', f'PAIR-RESULT #{plan}')
            self.assertEqual(whats(out), ['held'])
        self.assertIn((a, 'request', 'coder'), t.open())
        self.assertIn((plan, 'plan', 'auditor'), t.open())

    def test_the_newest_draft_is_the_one_sent_and_only_the_numbered_confirmation_releases_it(self):
        t, plan, (a,) = self.coder_with('Run it')
        t.relay.note_to('auditor', 'info', 'x')
        t.got('auditor')
        t.say('auditor', f'PAIR-RESULT #{plan}\nOld draft.')
        t.relay.note_to('auditor', 'info', 'y')
        t.got('auditor')  # The first list; it answers with a corrected result instead.
        t.say('auditor', f'PAIR-RESULT #{plan}\nCorrected draft.')
        t.got('auditor')
        t.say('auditor', 'Still running. Do not close this.\nPAIR-RESULT')
        self.assertIn((plan, 'plan', 'auditor'), t.open())
        t.relay.note_to('auditor', 'info', 'z')
        t.got('auditor')
        t.say('auditor', f'PAIR-RESULT #{plan}\nCorrected draft.')
        t.got('auditor')
        t.say('auditor', f'PAIR-RESULT #{plan}')
        result = t.got('orchestrator')
        self.assertIn('Corrected draft.', result)
        self.assertNotIn('Old draft.', result)

    def test_a_blocker_the_auditor_cannot_accept_keeps_the_draft_until_it_clears(self):
        t, plan, (a,) = self.coder_with('Run it')
        t.got('coder')
        t.say('coder', 'Done.')  # #a closes.
        t.got('auditor')
        ask = t.say('auditor', 'PAIR-REQUEST orchestrator\nWhich limit?')[0]['number']
        t.got('orchestrator')
        deep = t.say('orchestrator', 'PAIR-REQUEST researcher\nSecond opinion on the limit?')[0]['number']
        t.relay.note_to('auditor', 'info', 'x')
        t.got('auditor')
        t.say('auditor', f'PAIR-RESULT #{plan}\nAll done.')
        t.got('auditor')
        out = t.say('auditor', f'PAIR-RESULT #{plan}')
        self.assertEqual(whats(out), ['held'])
        self.assertIn(f'#{deep}', out[0]['why'])
        self.assertIn((plan, 'plan', 'auditor'), t.open())
        t.got('researcher')
        t.say('researcher', 'Ten is safer.')
        t.got('orchestrator')
        t.say('orchestrator', f'PAIR-REPLY #{ask}\nUse ten.')
        while t.relay.next_message('auditor'):
            t.got('auditor')
            t.say('auditor', 'PAIR-NOTHING')
        out = t.say('auditor', f'PAIR-RESULT #{plan}', origin='auto')
        self.assertIn('sent', whats(out))
        self.assertIn('All done.', until(t, 'orchestrator', 'All done.'))

    def test_open_work_below_a_withdrawn_child_still_counts(self):
        t, plan, (a,) = self.coder_with('Run it')
        t.got('coder')
        deep = t.say('coder', 'PAIR-REQUEST auditor\nWhich seed?')[0]['number']
        t.relay.close_request(a, 'withdrawn')
        self.assertEqual([r['id'] for r in t.relay.open_below(plan)], [deep])

    def test_an_answer_to_work_accepted_meanwhile_never_closes_another_request(self):
        t, plan, (a, b) = self.coder_with('Write the report', 'Train T3')
        t.got('coder')  # It works on a.
        t.relay.note_to('auditor', 'info', 'x')
        t.got('auditor')
        t.say('auditor', f'PAIR-ACCEPT #{a}\nI read the report already.')
        out = t.say('coder', 'The report is written.')
        self.assertEqual(out[0]['kind'], 'fyi')
        self.assertIn((b, 'request', 'coder'), t.open())

    def test_work_accepted_before_it_was_typed_is_not_typed(self):
        t, plan, (a, b) = self.coder_with('Write the report', 'Train T3')
        t.relay.note_to('auditor', 'info', 'x')
        t.got('auditor')
        t.say('auditor', f'PAIR-ACCEPT #{b}\nNot needed any more.')
        self.assertIn('Write the report', t.got('coder'))
        t.say('coder', 'Done.')
        self.assertIsNone(t.relay.next_message('coder'))

    def test_a_colon_after_the_receiver_starts_the_text(self):
        t, plan, (a,) = self.coder_with('Run it')
        t.got('coder')
        out = t.say('coder', f'PAIR-FYI auditor: #{a} is still running')
        self.assertEqual(out[0]['kind'], 'fyi')
        self.assertIn((a, 'request', 'coder'), t.open())

    def test_the_alarm_clock_starts_when_the_work_is_delivered(self):
        t, plan, (a, b) = self.coder_with('First', 'Second')
        t.got('coder')
        t.later(70 * MIN, busy={'coder': True})  # It works on the first for over an hour.
        t.say('coder', 'First done.')
        t.got('coder')  # Now the second arrives.
        t.say('coder', 'Started.\nPAIR-WAIT 1m')
        told = []
        for _ in range(3):
            t.later(1 * MIN)
            t.got('coder')
            told += [o for o in t.say('coder', 'PAIR-WAIT 1m') if o.get('lead told')]
        self.assertEqual(told, [])

    def test_a_wake_for_its_own_job_survives_the_request_closing(self):
        t, plan, (a,) = self.coder_with('Run it')
        t.got('coder')
        t.say('coder', 'Started.\nPAIR-WAIT #%d 10m' % a)
        t.relay.turn_ended(t.key(), 'coder', 'auto', 'My own cache rebuild runs.\nPAIR-WAIT 10m') if False else None
        t.relay.db.execute("INSERT INTO timers (role, request, due, reason, renewals, since) VALUES ('coder', 0, ?, 'own', 0, ?)",
                           (t.clock[0] + 10 * MIN, t.clock[0]))
        t.later(10 * MIN)
        t.relay.close_request(a, 'accepted')
        self.assertIsNotNone(t.relay.next_message('coder'))

    def test_pair_nothing_takes_no_text_under_it(self):
        t, plan, (a,) = self.coder_with('Run it')
        t.relay.note_to('auditor', 'info', 'x')
        t.got('auditor')
        out = t.say('auditor', 'PAIR-NOTHING\nThe job is fine.')
        self.assertEqual(whats(out), ['held'])

    def test_status_shows_who_accepted_what(self):
        t, plan, (a,) = self.coder_with('Run it')
        t.relay.note_to('auditor', 'info', 'x')
        t.got('auditor')
        t.say('auditor', f'PAIR-ACCEPT #{a}\nChecked the file.')
        self.assertEqual(t.relay.status_view()['accepted'],
                         [{'number': a, 'by': 'auditor', 'evidence': 'Checked the file.', 'holder': 'coder'}])

    def test_the_night_replayed_eight_and_one_requests_under_two_plans(self):
        # The first real night: eight requests under plan #32 and one under #147, all answered with PAIR-FYI and a wait.
        t = Team()
        for count in (8, 1):
            plan = t.plan(f'Plan: {count} steps for the coder.') if count == 8 else None
            if plan is None:
                t.say('orchestrator', 'PAIR-HANDOFF\nPlan: one more face step.') if False else None
                t.relay.note_to('orchestrator', 'info', 'next')
                until(t, 'orchestrator', 'next')
                plan = t.say('orchestrator', 'PAIR-HANDOFF\nPlan: one more face step for the coder.')[0]['number']
            t.got('auditor')
            for i in range(count):
                t.say('auditor', f'PAIR-REQUEST coder\nStep {i}')
                t.got('coder')
                t.say('coder', f'PAIR-FYI auditor\nStep {i} written.\n---\nPAIR-WAIT 30m')
                t.got('auditor')
            alarms = t.relay.rows("SELECT * FROM messages WHERE kind = 'alarm'")
            self.assertEqual(alarms, [])
            t.say('auditor', f'PAIR-RESULT #{plan}\nAll {count} steps checked.')
            t.got('auditor')
            t.say('auditor', f'PAIR-RESULT #{plan}')
            self.assertIn(f'All {count} steps checked.', until(t, 'orchestrator', f'All {count} steps checked.'))
        self.assertEqual([o for o in t.open() if o[1] != 'task'], [])
        self.assertEqual(whats(t.say('orchestrator', 'PAIR-DONE\nAll done.')), ['done'])
        self.assertEqual(t.relay.get('end_reason'), 'done')


if __name__ == '__main__':
    unittest.main()
