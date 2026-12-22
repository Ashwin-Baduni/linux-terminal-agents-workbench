"""Revision 5 of version 4's rules (decision: rules-revision-5): a plain, exact correction of the simple reply-and-wait
conflict settles its held draft, and the refusal names the draft form first. Every shape: the pair's coder on a
request; in the three and the four the researcher on a request and the plan holder on a plan's result. Older revisions
keep their behaviour (the saved samples in test_revisions.py)."""
import json
from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parent))
import protocol_harness as h  # noqa: E402

h.stage_or_rerun()
from wb_relay.protocol import Relay, state_io  # noqa: E402
from wb_relay.protocol.types import RULES  # noqa: E402

SHAPES = ('pair', 'three', 'four')
SHORT, LONG = 'X', 'Five rows were kept; the merge dropped the duplicates and the totals match the source again.'


def request(shape, rules=None):
    """The top asks its first child something: (team, top, holder, number, word); the request is with its holder."""
    team = h.Team(shape, rules=rules)
    top = team.topo.top
    holder = team.topo.children(top)[0]
    team.got(top)
    team.say(top, f'PAIR-REQUEST {holder}\nCount the rows. MARK-R\n---\nPAIR-WAIT #1 240m')
    number = team.item('MARK-R').number
    team.got(holder)
    return team, top, holder, number, 'REPLY'


def plan(shape, rules=None):
    """The planner hands a plan to its holder: (team, top, holder, number, word); the plan is with its holder."""
    team = h.Team(shape, rules=rules)
    top, holder = team.topo.top, team.topo.plan_holder
    team.got(top)
    team.say(top, 'PAIR-HANDOFF\nBuild the loader. MARK-P\n---\nPAIR-WAIT #1 240m')
    number = team.item('MARK-P').number
    team.got(holder)
    return team, top, holder, number, 'RESULT'


def fixtures(rules=None):
    """Every holder this revision is tested on, per shape: (label, team, top, holder, number, word)."""
    for shape in SHAPES:
        yield (f'{shape} request', *request(shape, rules))
        if shape != 'pair':
            yield (f'{shape} plan', *plan(shape, rules))


def conflict(word, number, body, wait_first=False, reason='', explicit=True):
    closer = f'PAIR-{word}' + (f' #{number}' if explicit else '') + f'\n{body}'
    wait = f'PAIR-WAIT #{number} 20m' + (f'\n{reason}' if reason else '')
    return f'{wait}\n---\n{closer}' if wait_first else f'{closer}\n---\n{wait}'


def drafts(team, role):
    return [d for d in team.state.drafts.values() if d.role == role]


def got_by(team, role, body):
    """The messages from agents (not the relay) to role whose text is body."""
    return [m for m in team.state.messages.values() if m.to == role and m.sender in team.state.members and m.body.strip() == body]


def hold(team, holder, number, word, body, **how):
    """Send the conflicting reply; the draft held; the holder's turn on its repair note started. Returns the draft."""
    out = team.say(holder, conflict(word, number, body, **how))
    assert team.held(out), out
    draft = drafts(team, holder)[-1]
    assert draft.state == 'open'
    note = team.got(holder)
    assert note and draft.id in note, note
    return draft


def revived(team):
    relay = Relay.restore(json.loads(json.dumps(state_io.dump(team.relay.state))), team.relay.folder)
    team.relay, team.state = relay, relay.state
    return team


class Settles(unittest.TestCase):
    def test_a_plain_exact_correction_settles_the_simple_conflict_in_every_shape_both_orders_any_length(self):
        self.assertGreaterEqual(RULES, 5)
        for body in (SHORT, LONG):
            for wait_first in (False, True):
                for label, team, top, holder, number, word in fixtures():
                    with self.subTest(label, body=body[:5], wait_first=wait_first):
                        self.assertGreaterEqual(team.state.rules, 5)
                        draft = hold(team, holder, number, word, body, wait_first=wait_first)
                        self.assertEqual(draft.conflict, {'kind': word.lower(), 'item': number, 'body': body,
                                                          'simple': True})
                        out = team.say(holder, f'PAIR-{word} #{number}\n{body}')
                        self.assertEqual(draft.state, 'resent', out)
                        self.assertIn(('resolved', f'{draft.id} resent'), [(o.what, o.detail) for o in out])
                        self.assertEqual(team.state.items[number].state, 'answered')
                        self.assertEqual(len(got_by(team, top, body)), 1)

    def test_the_trimmed_ends_and_other_valid_parts_beside_it_do_not_matter(self):
        for label, team, top, holder, number, word in fixtures():
            with self.subTest(label):
                draft = hold(team, holder, number, word, LONG)
                lead = team.topo.lead(holder)
                out = team.say(holder, f'PAIR-{word} #{number}\n\n  {LONG}  \n\n---\nPAIR-FYI {lead}\nAlso: the log is saved.')
                self.assertEqual(draft.state, 'resent', out)
                self.assertEqual(len(got_by(team, top, LONG)), 1)

    def test_an_inferred_original_number_is_settled_by_a_numbered_correction_only(self):
        for label, team, _top, holder, number, word in fixtures():
            with self.subTest(label):
                draft = hold(team, holder, number, word, SHORT, explicit=False)
                self.assertEqual(draft.conflict['item'], number)
                self.assertTrue(draft.conflict['simple'])
                team.say(holder, f'PAIR-{word}\n{SHORT}')   # unnumbered: it answers, but settles nothing
                self.assertEqual(team.state.items[number].state, 'answered')
                self.assertEqual(draft.state, 'open')
        for label, team, _top, holder, number, word in fixtures():
            with self.subTest(label, numbered=True):
                draft = hold(team, holder, number, word, SHORT, explicit=False)
                team.say(holder, f'PAIR-{word} #{number}\n{SHORT}')
                self.assertEqual(draft.state, 'resent')

    def test_a_crash_and_reopen_between_hold_and_correction_and_a_clean_end(self):
        for label, team, top, holder, number, word in fixtures():
            with self.subTest(label):
                draft_id = hold(team, holder, number, word, LONG).id
                running = team.running.pop(holder)
                team = revived(team)
                team.running[holder] = running
                self.assertEqual(team.state.drafts[draft_id].conflict['simple'], True)
                team.say(holder, f'PAIR-{word} #{number}\n{LONG}')
                self.assertEqual(team.state.drafts[draft_id].state, 'resent')
                self.assertEqual(len(got_by(team, top, LONG)), 1)
                while team.got(top):
                    team.say(top, 'PAIR-NOTHING')
                team.got(top)
                team.say(top, 'PAIR-DONE\nThe rows are counted.')
                if team.got(top):   # a confirmation, if the relay asks for one
                    team.say(top, 'PAIR-DONE\nThe rows are counted.')
                self.assertEqual((team.state.life, team.state.end_reason), ('stopped', 'done'), label)


class StaysHeld(unittest.TestCase):
    def check_held(self, team, holder, draft, text):
        out = team.say(holder, text)
        self.assertEqual(team.state.drafts[draft.id].state, 'open', out)
        return out

    def test_a_wait_with_a_reason_is_not_simple(self):
        for label, team, _top, holder, number, word in fixtures():
            with self.subTest(label):
                draft = hold(team, holder, number, word, LONG, reason='The export still runs.')
                self.assertFalse(draft.conflict['simple'])
                self.check_held(team, holder, draft, f'PAIR-{word} #{number}\n{LONG}')

    def test_a_mixed_draft_stays_held_after_the_same_reply_and_its_other_part_is_not_sent(self):
        for label, team, _top, holder, number, word in fixtures():
            with self.subTest(label):
                lead = team.topo.lead(holder)
                text = conflict(word, number, LONG) + f'\n---\nPAIR-FYI {lead}\nThe mixed part. MARK-MIXED'
                self.assertTrue(team.held(team.say(holder, text)))
                draft = drafts(team, holder)[-1]
                self.assertFalse(draft.conflict['simple'])
                team.got(holder)
                self.check_held(team, holder, draft, f'PAIR-{word} #{number}\n{LONG}')
                self.assertEqual([m for m in team.state.messages.values() if 'MARK-MIXED' in m.body], [])

    def test_a_preamble_makes_it_not_simple(self):
        for label, team, _top, holder, number, word in fixtures():
            with self.subTest(label):
                self.assertTrue(team.held(team.say(holder, 'Here it is.\n' + conflict(word, number, LONG))))
                draft = drafts(team, holder)[-1]
                self.assertFalse(draft.conflict['simple'])

    def test_a_result_beside_a_new_request_is_refused_earlier_and_is_no_conflict_draft(self):
        for shape in ('three', 'four'):
            team, top, holder, number, word = plan(shape)
            below = team.topo.children(holder)
            if not below:
                continue   # the three's coder has nobody to ask
            out = team.say(holder, conflict(word, number, LONG) + f'\n---\nPAIR-REQUEST {below[0]}\nCheck it.')
            self.assertTrue(team.held(out))
            draft = drafts(team, holder)[-1]
            self.assertIn('result-with-request', draft.codes)
            self.assertIsNone(draft.conflict)

    def test_a_correction_that_differs_or_names_another_item_settles_nothing(self):
        for label, team, _top, holder, number, word in fixtures():
            with self.subTest(label, what='other words'):
                draft = hold(team, holder, number, word, LONG)
                self.check_held(team, holder, draft, f'PAIR-{word} #{number}\n{LONG} And more.')
                self.assertEqual(team.state.items[number].state, 'answered')
        for label, team, _top, holder, number, word in fixtures():
            with self.subTest(label, what='case'):
                draft = hold(team, holder, number, word, LONG)
                self.check_held(team, holder, draft, f'PAIR-{word} #{number}\n{LONG.upper()}')
        for shape in SHAPES:
            team, top, holder, number, word = request(shape)
            team.say(holder, 'PAIR-NOTHING')
            team.got(top)
            team.say(top, f'PAIR-REQUEST {holder}\nA second count. MARK-R2')
            other = team.item('MARK-R2').number
            team.got(holder)
            with self.subTest(shape, what='another item'):
                draft = hold(team, holder, number, word, SHORT)
                self.check_held(team, holder, draft, f'PAIR-REPLY #{other}\n{SHORT}')
                self.assertEqual(team.state.items[other].state, 'answered')
                self.assertEqual(team.state.items[number].state, 'open')

    def test_a_correction_held_itself_or_by_the_loop_check_settles_nothing(self):
        for label, team, _top, holder, number, word in fixtures():
            with self.subTest(label, what='held again'):
                draft = hold(team, holder, number, word, LONG)
                out = self.check_held(team, holder, draft, conflict(word, number, LONG))
                self.assertTrue(team.held(out))
        for shape in SHAPES:   # a reply the loop check holds: the third alike in each direction
            team, top, holder, number, word = request(shape)
            draft = hold(team, holder, number, word, LONG)
            team.state.talk[(holder, top)] = [LONG.lower()] * 2
            team.state.talk[(top, holder)] = [LONG.lower()] * 2
            with self.subTest(shape, what='loop'):
                self.check_held(team, holder, draft, f'PAIR-REPLY #{number}\n{LONG}')
                held = [m for m in team.state.messages.values() if m.body == LONG and m.state == 'held']
                self.assertEqual(len(held), 1)

    def test_a_draft_that_names_another_draft_is_not_simple(self):
        for label, team, _top, holder, number, word in fixtures():
            with self.subTest(label):
                first = hold(team, holder, number, word, LONG, reason='Still going.')
                text = f'PAIR-DRAFT {first.id}\n---\n' + conflict(word, number, LONG)
                self.assertTrue(team.held(team.say(holder, text)))
                second = drafts(team, holder)[-1]
                self.assertNotEqual(second.id, first.id)
                self.assertFalse(second.conflict['simple'])
                team.got(holder)
                self.check_held(team, holder, second, f'PAIR-{word} #{number}\n{LONG}')

    def test_two_repair_notes_in_one_turn_settle_nothing(self):
        for label, team, _top, holder, number, word in fixtures():
            with self.subTest(label):
                team.say(holder, conflict(word, number, SHORT))
                team.say(holder, conflict(word, number, LONG), origin='auto')
                first, second = drafts(team, holder)[-2:]
                note = team.got(holder)
                self.assertTrue(first.id in note and second.id in note, note)   # both notes start this one turn
                self.check_held(team, holder, first, f'PAIR-{word} #{number}\n{SHORT}')
                self.assertEqual(second.state, 'open')

    def test_a_turn_the_human_started_never_settles_it(self):
        for label, team, _top, holder, number, word in fixtures():
            with self.subTest(label):
                draft = hold(team, holder, number, word, SHORT)
                team.running.pop(holder)
                team.relay.human_typed(holder, 'Send it again.', team.now)
                team.say(holder, f'PAIR-{word} #{number}\n{SHORT}', origin='you')
                self.assertEqual(draft.state, 'open')

    def test_the_running_job_way_out_needs_the_draft_line(self):
        for label, team, _top, holder, number, word in fixtures():
            with self.subTest(label, way='wait alone'):
                draft = hold(team, holder, number, word, LONG)
                self.check_held(team, holder, draft, f'PAIR-WAIT #{number} 20m')
                self.assertEqual(team.state.items[number].state, 'open')
        for label, team, _top, holder, number, word in fixtures():
            with self.subTest(label, way='drop'):
                draft = hold(team, holder, number, word, LONG)
                team.say(holder, f'PAIR-DRAFT {draft.id} drop\n---\nPAIR-WAIT #{number} 20m')
                self.assertEqual(draft.state, 'dropped')
        for label, team, _top, holder, number, word in fixtures():
            with self.subTest(label, way='draft line'):
                draft = hold(team, holder, number, word, LONG)
                team.say(holder, f'PAIR-DRAFT {draft.id}\n---\nPAIR-WAIT #{number} 20m')
                self.assertEqual(draft.state, 'resent')
                self.assertEqual(team.state.items[number].state, 'open')

    def test_a_repair_beside_new_work_still_settles_by_the_exact_correction(self):
        for shape in SHAPES:
            team, top, holder, number, word = request(shape)
            draft_id = None
            out = team.say(holder, conflict(word, number, SHORT))
            self.assertTrue(team.held(out))
            draft_id = drafts(team, holder)[-1].id
            team.got(top)
            team.say(top, f'PAIR-REQUEST {holder}\nNew work. MARK-NEW')
            note = team.got(holder)
            with self.subTest(shape):
                self.assertIn(draft_id, note)
                self.assertIn('MARK-NEW', note)
                team.say(holder, f'PAIR-REPLY #{number}\n{SHORT}')
                self.assertEqual(team.state.drafts[draft_id].state, 'resent')
                self.assertEqual(team.item('MARK-NEW').state, 'open')


class Words(unittest.TestCase):
    def test_the_refusal_names_the_draft_form_first_then_the_ways_out_with_real_numbers(self):
        for label, team, _top, holder, number, word in fixtures():
            with self.subTest(label):
                text = conflict(word, number, LONG)
                team.say(holder, text)
                note = team.got(holder)
                draft = drafts(team, holder)[-1].id
                issuer = team.state.items[number].issuer
                what = 'answer' if word == 'REPLY' else 'result'
                closer = 'reply' if word == 'REPLY' else 'result'
                expected = (f'Start the correction with PAIR-DRAFT {draft} on its own line, then --- on its own line. '
                            f'Below that, keep the other intended parts. If finished, keep PAIR-{word} #{number} and '
                            f'its {what}, leaving out the wait. If the job is still running, keep PAIR-WAIT #{number} '
                            f'with its time and leave out the {closer}. For progress use PAIR-FYI {issuer} #{number}.')
                self.assertIn(expected, note)
                self.assertIn(f'To discard draft {draft}, send PAIR-DRAFT {draft} drop on a line of its own.', note)
                self.assertLess(note.index(f'PAIR-DRAFT {draft} on its own line'), note.index('If finished'))
                self.assertNotIn('To resend', note)
                self.assertNotIn('If finished, resend', note)

    def test_revision_4_keeps_its_words_and_its_fuzzy_test(self):
        for label, team, _top, holder, number, word in fixtures(rules=4):
            with self.subTest(label):
                team.say(holder, conflict(word, number, SHORT))
                note = team.got(holder)
                self.assertIn('To resend D1, put PAIR-DRAFT D1 alone on the first line', note)
                self.assertNotIn('Start the correction', note)
                draft = drafts(team, holder)[-1]
                self.assertIsNone(draft.conflict)
                team.say(holder, f'PAIR-{word} #{number}\n{SHORT}')
                self.assertEqual(draft.state, 'open')   # R201 under revision 4: a short plain resend is not seen


class Golden(unittest.TestCase):
    def test_the_golden_run_settles_the_simple_conflict_under_5_and_left_it_held_under_4(self):
        import golden
        saved = Path(__file__).resolve().parent / 'saved'
        for shape in SHAPES:
            with self.subTest(shape):
                final = golden.run(shape, 5)['final']
                last = final['drafts'][-1]
                self.assertEqual((last['codes'], last['state'], last['conflict']['simple']), (['wait-target'], 'resent', True))
                before = json.loads((saved / f'golden-r4-{shape}.json').read_text())['final']
                self.assertEqual((before['drafts'][-1]['state'], before['end_reason']), ('open', 'partial'))


class TheTrialReplayed(unittest.TestCase):
    """The three's small Haiku trial of v4.2.2 (R201): the researcher answered "five" with a wait on the same request,
    was refused, and resent "five" plainly. Under revision 5 the draft settles and the relay ends done."""

    def test_the_plain_five_after_the_refusal_ends_done(self):
        team, top, holder, number, word = request('three')
        team.say(holder, f'PAIR-REPLY #{number}\nfive\n---\nPAIR-WAIT #{number} 5m')
        team.got(holder)
        team.say(holder, f'PAIR-REPLY #{number}\nfive')
        self.assertEqual([d.state for d in team.state.drafts.values()], ['resent'])
        while team.got(top):
            team.say(top, 'PAIR-NOTHING')
        team.got(top)
        team.say(top, 'PAIR-DONE\nFive rows.')
        self.assertEqual((team.state.life, team.state.end_reason), ('stopped', 'done'))


if __name__ == '__main__':
    unittest.main(verbosity=2)
