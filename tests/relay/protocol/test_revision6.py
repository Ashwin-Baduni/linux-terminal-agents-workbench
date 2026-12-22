"""Revision 6 of version 4's rules (decision: rules-revision-6), for the pair, the three and the four.

A part that names no number closes or reports work only once it was received; a part that names one is refused only while
the work was certainly never typed. Uniqueness is judged over everything held, receipt after it, so an unreceived item
never turns two candidates into one. Nothing lost is typed again. The line under what the person types says what that turn can do; PAIR-ASK with its question on
one line is held with the form to send; the reminder after a compaction names the member's own numbers. Older revisions
keep their behaviour (the saved samples in test_revisions.py)."""
import json
from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parent))
import protocol_harness as h  # noqa: E402

h.stage_or_rerun()
from wb_relay.protocol import Relay, recovery, state_io  # noqa: E402
from wb_relay.protocol.types import RULES  # noqa: E402
from wb_relay.runtime.status import Status  # noqa: E402

SHAPES = ('pair', 'three', 'four')
ANSWER = 'Counted: forty rows were kept and the totals match the source.'


def waiting(shape, rules=None, ask='Count the rows. MARK-R'):
    """The top asks its first child something that has not reached it yet: (team, top, holder, number)."""
    team = h.Team(shape, rules=rules)
    top = team.topo.top
    holder = team.topo.children(top)[0]
    team.got(top)
    team.say(top, f'PAIR-REQUEST {holder}\n{ask}\n---\nPAIR-WAIT #1 240m')
    return team, top, holder, team.item(ask.split()[-1]).number


def plan_waiting(shape, rules=None):
    team = h.Team(shape, rules=rules)
    top, holder = team.topo.top, team.topo.plan_holder
    team.got(top)
    team.say(top, 'PAIR-HANDOFF\nBuild the loader. MARK-P\n---\nPAIR-WAIT #1 240m')
    return team, top, holder, team.item('MARK-P').number


def plans():
    return [(shape, *plan_waiting(shape)) for shape in SHAPES if shape != 'pair']


def mine(team, sender, to):
    """Messages from one member to another, as (kind, about, body)."""
    return [(m.kind, m.about, m.body) for m in team.state.messages.values() if m.sender == sender and m.to == to]


def drafts(team, role):
    return [d for d in team.state.drafts.values() if d.role == role]


def noted(team, role):
    """The body of the last repair note queued for role."""
    return [m.body for m in team.state.messages.values() if m.to == role and m.kind == 'repair'][-1]


def original(team, number):
    return [m for m in team.state.messages.values() if m.about == number and m.kind in ('task', 'plan', 'request')]


def restated(team, number):
    return [m for m in team.state.messages.values() if m.about == number and m.kind == 'reconcile' and 'in full' in m.what]


def lose(team, role):
    """Type the next delivery to role and let no turn start with it: it is uncertain."""
    delivery = team.relay.next_delivery(role, team.now)
    team.relay.delivery_not_started(delivery.id, team.now)
    return delivery


class Explicit(unittest.TestCase):
    def test_a_numbered_reply_on_work_still_on_its_way_is_held_and_says_so(self):
        self.assertGreaterEqual(RULES, 6)
        for shape in SHAPES:
            with self.subTest(shape):
                team, top, holder, number = waiting(shape)
                out = team.say(holder, f'PAIR-REPLY #{number}\n{ANSWER}', origin='auto')
                self.assertTrue(team.held(out), out)
                self.assertEqual(team.state.items[number].state, 'open')
                self.assertEqual([k for k, _, _ in mine(team, holder, top) if k in ('reply', 'fyi')], [])
                note = noted(team, holder)
                self.assertIn(f'#{number} had not reached you: it is still on its way', note)
                self.assertIn(f'PAIR-FYI {top} with no number', note)
                self.assertNotIn('To resend', note)
                self.assertIn('MARK-R', team.got(holder))   # the note, then the work itself, in one delivery
                team.say(holder, f'PAIR-REPLY #{number}\n{ANSWER}')
                self.assertEqual(team.state.items[number].state, 'answered')
                self.assertEqual([d.state for d in drafts(team, holder)], ['resent'])

    def test_numbered_progress_on_unreceived_work_is_held(self):
        for shape in SHAPES:
            for word in ('FYI', 'NOW'):
                with self.subTest(shape, word=word):
                    team, top, holder, number = waiting(shape)
                    out = team.say(holder, f'PAIR-{word} {top} #{number}\nHalf done.', origin='auto')
                    self.assertTrue(team.held(out), out)
                    self.assertIsNone(team.state.items[number].report)

    def test_a_numbered_result_on_an_unreceived_plan_is_held(self):
        for shape, team, _top, holder, number in plans():
            with self.subTest(shape):
                out = team.say(holder, f'PAIR-RESULT #{number}\n{ANSWER}', origin='auto')
                self.assertTrue(team.held(out), out)
                self.assertEqual(team.state.items[number].state, 'open')

    def test_a_numbered_wait_on_unreceived_work_is_held(self):
        for shape in SHAPES:
            with self.subTest(shape):
                team, top, holder, number = waiting(shape)
                out = team.say(holder, f'PAIR-WAIT #{number} 20m', origin='auto')
                self.assertTrue(team.held(out), out)
                self.assertNotIn((holder, number), team.state.timers)

    def test_a_replaced_plan_that_never_arrived_takes_no_result_and_nor_does_its_successor(self):
        for shape, team, top, holder, number in plans():
            with self.subTest(shape):
                team.say(top, 'PAIR-HANDOFF\nBuild it again. MARK-P2', origin='auto')   # asked to confirm
                team.got(top)
                team.say(top, 'PAIR-HANDOFF\nBuild it again. MARK-P2')
                new = team.item('MARK-P2').number
                self.assertEqual(team.state.items[number].state, 'superseded')
                for target in (number, new):
                    out = team.say(holder, f'PAIR-RESULT #{target}\n{ANSWER}', origin='auto')
                    self.assertTrue(team.held(out), (target, out))
                self.assertEqual(team.state.items[new].state, 'open')

    def test_a_withdrawn_request_that_never_arrived_takes_no_late_report_a_received_one_does(self):
        for shape in SHAPES:
            for received in (False, True):
                with self.subTest(shape, received=received):
                    team, top, holder, number = waiting(shape)
                    if received:
                        team.got(holder)
                        team.say(holder, 'PAIR-NOTHING')
                    team.say(top, f'PAIR-CANCEL #{number}', origin='auto')
                    out = team.say(holder, f'PAIR-REPLY #{number}\n{ANSWER}', origin='auto')
                    self.assertEqual(bool(team.held(out)), not received, out)

    def test_the_issuers_correction_on_work_still_on_its_way_goes_through(self):
        for shape in SHAPES:
            with self.subTest(shape):
                team, top, holder, number = waiting(shape)
                out = team.say(top, f'PAIR-FYI {holder} #{number}\nUse the December data.', origin='auto')
                self.assertFalse(team.held(out), out)
                self.assertIn(('fyi', number, 'Use the December data.'), mine(team, top, holder))


class Implied(unittest.TestCase):
    def test_an_unnumbered_reply_or_result_never_closes_unreceived_work(self):
        for shape in SHAPES:
            with self.subTest(shape):
                team, top, holder, number = waiting(shape)
                out = team.say(holder, f'PAIR-REPLY\n{ANSWER}', origin='auto')
                self.assertTrue(team.held(out), out)
                self.assertEqual(team.state.items[number].state, 'open')
        for shape, team, _top, holder, number in plans():
            with self.subTest(shape, what='result'):
                out = team.say(holder, f'PAIR-RESULT\n{ANSWER}', origin='auto')
                self.assertTrue(team.held(out), out)
                self.assertEqual(team.state.items[number].state, 'open')

    def test_unnumbered_progress_goes_as_general_news(self):
        for shape in SHAPES:
            with self.subTest(shape):
                team, top, holder, number = waiting(shape)
                out = team.say(holder, f'PAIR-FYI {top}\nThe disk is nearly full.', origin='auto')
                self.assertFalse(team.held(out), out)
                self.assertIn(('fyi', None, 'The disk is nearly full.'), mine(team, holder, top))
                self.assertIsNone(team.state.items[number].report)

    def test_a_workers_plain_text_stays_local_when_all_it_holds_is_unseen(self):
        for shape in SHAPES:
            with self.subTest(shape):
                team, top, holder, number = waiting(shape)
                before = len(team.state.messages)
                team.say(holder, ANSWER, origin='auto')
                self.assertEqual(len(team.state.messages), before)
                self.assertEqual(team.state.items[number].state, 'open')

    def test_an_unnumbered_wait_is_for_its_own_job_and_covers_nothing_unseen(self):
        for shape in SHAPES:
            with self.subTest(shape):
                team, top, holder, number = waiting(shape)
                out = team.say(holder, 'PAIR-WAIT 20m\nMy build runs.', origin='auto')
                self.assertFalse(team.held(out), out)
                self.assertIn((holder, 0), team.state.timers)
                self.assertNotIn((holder, number), team.state.timers)
                self.assertFalse(recovery.covered(team.state, team.topo, team.state.items[number], {}))

    def test_two_candidates_stay_two_when_one_is_unseen(self):
        for shape in SHAPES:
            with self.subTest(shape):
                team, top, holder, first = waiting(shape)
                team.got(holder)
                team.say(holder, 'PAIR-NOTHING')
                team.say(top, f'PAIR-REQUEST {holder}\nA second count. MARK-S', origin='auto')
                second = team.item('MARK-S').number
                out = team.say(holder, f'PAIR-REPLY\n{ANSWER}', origin='auto')
                self.assertTrue(team.held(out), out)
                self.assertEqual([team.state.items[n].state for n in (first, second)], ['open', 'open'])
                note = noted(team, holder)
                self.assertIn(f'#{first}', note)
                self.assertNotIn(f'#{second}', note)

    def test_new_work_takes_no_unseen_parent_and_no_unrelated_one(self):
        team, top, holder, number = plan_waiting('four')
        below = team.topo.children(holder)[0]
        out = team.say(holder, f'PAIR-REQUEST {below}\nLook at the schema. MARK-C', origin='auto')
        self.assertFalse(team.held(out), out)
        self.assertIsNone(team.item('MARK-C').parent)
        team.got(holder)
        team.say(holder, f'PAIR-REQUEST {below}\nLook at it again. MARK-D')
        self.assertEqual(team.item('MARK-D').parent, number)

    def test_new_work_never_moves_from_a_closed_item_to_another(self):
        team = h.Team('four')
        top = team.topo.top
        auditor = team.topo.children(top)[1]
        below = team.topo.children(auditor)[0]
        team.got(top)
        team.say(top, f'PAIR-REQUEST {auditor}\nThe first check. MARK-1')
        team.got(auditor)
        team.say(auditor, 'PAIR-NOTHING')
        team.say(top, f'PAIR-REQUEST {auditor}\nThe second check. MARK-2', origin='auto')
        second = team.item('MARK-2').number
        team.got(auditor)
        team.say(top, f'PAIR-CANCEL #{second}', origin='auto')
        out = team.say(auditor, f'PAIR-REQUEST {below}\nLook at the schema. MARK-C')
        self.assertFalse(team.held(out), out)
        self.assertIsNone(team.item('MARK-C').parent)


class Receipt(unittest.TestCase):
    def test_a_clear_does_not_restate_work_that_is_still_on_its_way(self):
        for shape in SHAPES:
            with self.subTest(shape):
                team, top, holder, number = waiting(shape)
                team.relay.cleared(holder, team.now)
                self.assertEqual(restated(team, number), [])
                texts = []
                for reply in ('READY', 'PAIR-NOTHING', 'PAIR-NOTHING'):
                    text = team.got(holder)
                    if text:
                        texts.append(text)
                        team.say(holder, reply)
                self.assertEqual(sum(t.count('MARK-R') for t in texts), 1, texts)
                self.assertIsNotNone(team.state.items[number].delivered)

    def test_a_clear_restates_work_that_may_have_arrived_and_that_is_receipt(self):
        for shape in SHAPES:
            with self.subTest(shape):
                team, top, holder, number = waiting(shape)
                lose(team, holder)
                team.relay.cleared(holder, team.now)
                self.assertEqual(len(restated(team, number)), 1)
                team.got(holder)
                team.say(holder, 'READY')
                self.assertIsNone(team.state.items[number].delivered)   # the brief is not the work
                team.now += 60
                self.assertIn('MARK-R', team.got(holder))
                self.assertEqual(team.state.items[number].delivered, team.now)
                self.assertEqual([m.state for m in original(team, number)], ['dropped'])
                team.say(holder, f'PAIR-REPLY\n{ANSWER}')
                self.assertEqual(team.state.items[number].state, 'answered')

    def test_work_that_may_be_lost_is_never_typed_again_by_itself(self):
        for shape in SHAPES:
            with self.subTest(shape):
                team, top, holder, number = waiting(shape)
                lose(team, holder)
                team.say(holder, f'PAIR-REPLY\n{ANSWER}', origin='auto')
                texts = []
                for _ in range(4):
                    team.later(6, busy={})
                    text = team.got(holder)
                    if text:
                        texts.append(text)
                        team.say(holder, 'I am looking.')
                self.assertTrue(texts)                                  # the check-ins, as before revision 6
                self.assertNotIn('MARK-R', ' '.join(texts))
                self.assertIsNone(team.state.items[number].delivered)   # a check-in is no receipt
                self.assertEqual(restated(team, number), [])

    def test_once_typed_it_is_answered_and_waited_on_by_its_number(self):
        for shape in SHAPES:
            with self.subTest(shape):
                team, top, holder, number = waiting(shape)
                lose(team, holder)
                out = team.say(holder, f'PAIR-WAIT #{number} 20m', origin='auto')
                self.assertFalse(team.held(out), out)
                self.assertIn((holder, number), team.state.timers)
                out = team.say(holder, f'PAIR-REPLY #{number}\n{ANSWER}', origin='auto')
                self.assertFalse(team.held(out), out)
                self.assertEqual(team.state.items[number].state, 'answered')

    def test_once_typed_an_answer_that_names_none_is_held_with_its_number(self):
        for shape in SHAPES:
            with self.subTest(shape):
                team, top, holder, number = waiting(shape)
                lose(team, holder)
                out = team.say(holder, f'PAIR-REPLY\n{ANSWER}', origin='auto')
                self.assertTrue(team.held(out), out)
                note = noted(team, holder)
                for words in ('saw no turn start', f'name it: PAIR-REPLY #{number}', 'To resend D1'):
                    self.assertIn(words, note)
                team.got(holder)
                team.say(holder, f'PAIR-REPLY #{number}\n{ANSWER}')
                self.assertEqual(team.state.items[number].state, 'answered')
                self.assertEqual([d.state for d in drafts(team, holder)], ['resent'])

    def test_who_saw_restated_work_hears_of_its_end(self):
        for shape in SHAPES:
            with self.subTest(shape):
                team, top, holder, number = waiting(shape)
                lose(team, holder)
                team.relay.cleared(holder, team.now)
                for reply in ('READY', 'PAIR-NOTHING'):
                    team.got(holder)
                    team.say(holder, reply)
                team.say(top, f'PAIR-CANCEL #{number}', origin='auto')
                self.assertIn(f'Stop work on #{number}', team.got(holder))

    def test_a_task_that_may_not_have_arrived_is_neither_typed_again_nor_ended_over(self):
        for shape in SHAPES:
            with self.subTest(shape):
                team = h.Team(shape)
                top = team.topo.top
                lose(team, top)
                out = team.say(top, 'PAIR-DONE\nAll of it.', origin='auto')
                self.assertEqual(team.state.life, 'running', out)
                task = next(i for i in team.state.items.values() if i.kind == 'task')
                self.assertEqual(restated(team, task.number), [])

    def test_a_repair_beside_a_restatement_takes_no_unnumbered_correction(self):
        for shape in SHAPES:
            with self.subTest(shape):
                team, top, holder, number = waiting(shape)
                lose(team, holder)
                team.relay.cleared(holder, team.now)
                team.got(holder)
                team.say(holder, 'PAIR-REPLY #999\nCounted it.')   # held: a repair note waits beside the restatement
                text = team.got(holder)
                self.assertIn('MARK-R', text)
                self.assertIn('your reply was held', text)
                out = team.say(holder, 'PAIR-REPLY\nCounted it.')
                self.assertTrue(team.held(out), out)
                self.assertEqual(team.state.items[number].state, 'open')

    def test_a_held_draft_goes_with_its_work_only_when_that_was_its_one_purpose(self):
        for shape in SHAPES:
            for more in ('', '\n---\nPAIR-NOTE\nThe disk is nearly full.'):
                with self.subTest(shape, more=bool(more)):
                    team, top, holder, number = waiting(shape)
                    team.say(holder, f'PAIR-REPLY #{number}\n{ANSWER}{more}', origin='auto')
                    team.say(top, f'PAIR-CANCEL #{number}', origin='auto')
                    self.assertEqual([d.state for d in drafts(team, holder)], ['open' if more else 'dropped'])

    def test_receipt_survives_a_save_and_a_pause(self):
        for shape in SHAPES:
            with self.subTest(shape):
                team, top, holder, number = waiting(shape)
                team.got(holder)
                team.relay.pause('lunch', team.now, {})
                relay = Relay.restore(json.loads(json.dumps(state_io.dump(team.state))), team.relay.folder)
                team.relay, team.state = relay, relay.state
                team.relay.resume(team.now)
                self.assertIsNotNone(team.state.items[number].delivered)

    def test_a_private_turn_refuses_without_a_draft_and_asks_for_no_number(self):
        for shape in SHAPES:
            with self.subTest(shape):
                team, top, holder, number = waiting(shape)
                team.relay.human_typed(holder, 'How is it going?', team.now)
                out = team.say(holder, f'PAIR-REPLY #{number}\n{ANSWER}', origin='you')
                self.assertEqual(drafts(team, holder), [])
                said = ' '.join(o.detail for o in out if o.what == 'private')
                self.assertIn('had not reached', said)
                self.assertEqual(team.state.items[number].state, 'open')


class UnderWhatYouType(unittest.TestCase):
    """The line added to what the person types to a member (runtime status.human_line)."""

    def status(self, shape, **more):
        return {'shape': shape, 'v4_rules': 6, 'life': 'running', 'settle': {}, **more}

    def line(self, shape, role, rules=6, **more):
        return Status.human_line(role, 'How is it going?', {**self.status(shape, **more), 'v4_rules': rules})

    def test_it_says_what_the_turn_can_do_at_about_the_old_length(self):
        for shape in SHAPES:
            for role in h.topology.get(shape).order:
                with self.subTest(shape, role=role):
                    line, old = self.line(shape, role), self.line(shape, role, rules=5)
                    for words in ('ask them here', 'sets no wait', 'saves no ordinary note', 'PAIR-FYI '):
                        self.assertIn(words, line)
                    self.assertLess(len(line), len(old) + 40)
                    self.assertNotIn('To pass something on', line)
                    self.assertIn('To pass something on', old)

    def test_the_question_and_pause_hints_stay_apart(self):
        for shape in SHAPES:
            role = h.topology.get(shape).order[-1]
            with self.subTest(shape):
                asked = self.line(shape, role, settle={role: [3]})
                self.assertIn('put PAIR-NOTE Q3 on its own line', asked)
                paused = self.line(shape, role, life='paused')
                self.assertIn('nothing in your answer is passed on', paused)
                self.assertNotIn('PAIR-FYI', paused)
                self.assertIn('sets no wait', paused)

    def test_an_ignored_word_never_fails_its_neighbours_and_is_named_without_its_text(self):
        for shape in SHAPES:
            with self.subTest(shape):
                team, top, holder, number = waiting(shape)
                team.got(holder)
                team.relay.human_typed(holder, 'Tell them.', team.now)
                out = team.say(holder, f'PAIR-WAIT 20m\nSECRET-REASON\n---\nPAIR-NOTHING\n---\nPAIR-FYI {top}\nNews.',
                               origin='you')
                self.assertIn(('fyi', None, 'News.'), [(k, None, b) for k, _, b in mine(team, holder, top)])
                said = ' '.join(o.detail for o in out if o.what == 'private')
                self.assertIn('PAIR-WAIT', said)
                self.assertNotIn('SECRET-REASON', said)
                self.assertNotIn((holder, 0), team.state.timers)


class AskOnOneLine(unittest.TestCase):
    def test_it_is_held_with_the_form_to_send_and_the_corrected_form_retires_the_draft_once(self):
        for shape in SHAPES:
            for resend in ('PAIR-DRAFT D1\n---\nPAIR-ASK\nShould archived rows count?',
                           'PAIR-ASK\nShould archived rows count?'):
                with self.subTest(shape, resend=resend[:10]):
                    team, top, holder, number = waiting(shape)
                    team.got(holder)
                    out = team.say(holder, 'PAIR-ASK Should archived rows count?')
                    self.assertTrue(team.held(out), out)
                    self.assertEqual(team.state.questions, {})
                    self.assertIn('PAIR-DRAFT D1\n---\nPAIR-ASK\nShould archived rows count?', noted(team, holder))
                    team.got(holder)
                    team.say(holder, resend)
                    self.assertEqual([d.state for d in drafts(team, holder)], ['resent'])
                    self.assertEqual([q.text for q in team.state.questions.values()], ['Should archived rows count?'])

    def test_a_held_reply_with_more_than_the_question_is_never_shown_a_form_that_leaves_the_rest_out(self):
        for shape in SHAPES:
            with self.subTest(shape):
                team, top, holder, number = waiting(shape)
                team.got(holder)
                whole = f'PAIR-REPLY #{number}\n{ANSWER}\n---\nPAIR-ASK\nShould archived rows count?'
                out = team.say(holder, f'PAIR-REPLY #{number}\n{ANSWER}\n---\nPAIR-ASK Should archived rows count?')
                self.assertTrue(team.held(out), out)
                note = noted(team, holder)
                self.assertNotIn('Send it like this', note)
                self.assertIn('then the complete corrected reply', note)
                self.assertIn('Put PAIR-ASK alone on its line and the question under it.', note)
                team.got(holder)
                team.say(holder, f'PAIR-DRAFT D1\n---\n{whole}')
                self.assertEqual([d.state for d in drafts(team, holder)], ['resent'])
                self.assertEqual(team.state.items[number].state, 'answered')
                self.assertEqual([q.text for q in team.state.questions.values()], ['Should archived rows count?'])

    def test_only_a_header_at_the_start_or_after_a_separator_outside_quotes_and_fences(self):
        held = ('PAIR-ASK Is it Friday?', 'PAIR-NOTE\nOne.\n---\nPAIR-ASK Is it Friday?', '**PAIR-ASK** Is it Friday?')
        prose = ('I will use\nPAIR-ASK Is it Friday? later.', '> PAIR-ASK Is it Friday?', '```\nPAIR-ASK Is it Friday?\n```',
                 '`PAIR-ASK` Is it Friday?', '    PAIR-ASK Is it Friday?', 'The word PAIR-ASK asks a question.')
        for text in held:
            with self.subTest(text):
                reading = h.grammar.read(text, h.topology.get('pair'), 'coder', {}, 6)
                self.assertEqual([f.code for f in reading.faults], ['ask-line'])
        for text in prose:
            with self.subTest(text):
                reading = h.grammar.read(text, h.topology.get('pair'), 'coder', {}, 6)
                self.assertEqual(reading.faults, [])
        self.assertEqual(h.grammar.read(held[0], h.topology.get('pair'), 'coder', {}, 5).faults, [])

    def test_the_colon_form_asks_as_before(self):
        reading = h.grammar.read('PAIR-ASK: Is it Friday?', h.topology.get('pair'), 'coder', {}, 6)
        self.assertEqual(([p.word for p in reading.parts], reading.faults), (['ASK'], []))


class Reminder(unittest.TestCase):
    def test_it_names_the_members_own_numbers_with_the_word_that_closes_each(self):
        for shape in SHAPES:
            with self.subTest(shape):
                team, top, holder, number = waiting(shape)
                team.got(holder)
                team.say(holder, 'PAIR-NOTHING')
                team.relay.compacted(holder, team.now, True)
                team.say(top, f'PAIR-FYI {holder}\nA note.', origin='auto')
                text = team.got(holder)
                reminder = text[text.index('(Relay reminder'):]
                self.assertIn(f'PAIR-REPLY #{number}', reminder)
                self.assertNotIn('#41', reminder)

    def test_work_on_its_way_stands_apart_and_a_member_with_nothing_is_offered_no_word(self):
        for shape in SHAPES:
            with self.subTest(shape):
                team = h.Team(shape)
                top = team.topo.top
                holder = team.topo.children(top)[0]
                team.got(top)
                team.relay.compacted(holder, team.now, True)
                team.say(top, f'PAIR-FYI {holder}\nA note.', origin='auto')
                text = team.got(holder)
                reminder = text[text.index('(Relay reminder'):]
                self.assertNotIn('PAIR-REPLY #', reminder)
                self.assertNotIn('#41', reminder)


class Older(unittest.TestCase):
    def test_revision_5_closes_work_that_has_not_reached_its_holder_as_before(self):
        for shape in SHAPES:
            with self.subTest(shape):
                team, top, holder, number = waiting(shape, rules=5)
                team.say(holder, f'PAIR-REPLY #{number}\n{ANSWER}', origin='auto')
                self.assertEqual(team.state.items[number].state, 'answered')


if __name__ == '__main__':
    unittest.main(verbosity=2)
