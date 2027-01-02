#!/usr/bin/env python3
"""The relay of three and revision 3 of version 4's rules (decisions: relay-of-three, rules-revision-3).

The three: an orchestrator with a researcher and a coder under it, no line between the two; its words, its duty lines and
examples, its ladder, its plan held by a member with nobody under it. Revision 3, for new relays of every shape: an
answer that names no item is about the item that started the turn, so a late answer to a withdrawn request never answers
its replacement; a held draft's correction beside new work names its item; READY joins a member only as the end of the
turn its brief started. Relays saved under revision 2 keep their rules. Run: tests/run.py protocol, or this file."""
import json
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import protocol_harness as h  # noqa: E402

h.stage_or_rerun()
from wb_relay.protocol import ProtocolError, Relay, controls, registry, state_io, topology  # noqa: E402

# (shape, lead, leaf): one edge per real shape, the three's two edges both
EDGES = (('pair', 'orchestrator', 'coder'), ('three', 'orchestrator', 'researcher'),
         ('three', 'orchestrator', 'coder'), ('four', 'auditor', 'coder'))
REAL = ('pair', 'three', 'four')


def names(topo, role):
    return ['PAIR-' + w.name for w in registry.usable(topo, role)]


def brief(topo, role):
    return controls.brief(topo, role, topology.members(topo), '/home/you/project', 'agent-pair status',
                          f'{h.FOLDER}/v4/{topo.name}', {r: 'Claude' for r in topo.order})


def mail_to(team, role, marker):
    return [m for m in team.state.messages.values() if m.to == role and marker in m.body]


def asked(team, lead, leaf, marker):
    """The lead, in a turn, gives the leaf one request; the leaf's turn with it starts."""
    team.got(lead)
    team.say(lead, f'PAIR-REQUEST {leaf}\nCount the rows. {marker}')
    team.got(leaf)
    return team.item(marker)


def reopened(relay):
    return Relay.restore(json.loads(json.dumps(state_io.dump(relay.state))), relay.folder)


class TheTree(unittest.TestCase):
    def test_three_is_a_star_with_the_coder_holding_plans(self):
        topo = topology.get('three')
        self.assertEqual(topo.order, ('orchestrator', 'researcher', 'coder'))
        self.assertEqual(topo.children('orchestrator'), ('researcher', 'coder'))
        self.assertEqual((topo.lead('researcher'), topo.lead('coder')), ('orchestrator', 'orchestrator'))
        self.assertEqual((topo.planner, topo.plan_holder, topo.count_word), ('orchestrator', 'coder', 'three'))
        self.assertEqual(topology.STARTABLE, ('pair', 'three', 'four'))
        self.assertNotIn('lead-worker-checker', topology.STARTABLE)    # the test tree is never startable

    def test_each_member_gets_the_words_of_its_place(self):
        topo = topology.get('three')
        counts = {role: len(registry.usable(topo, role)) for role in topo.order}
        self.assertEqual(counts, {'orchestrator': 14, 'researcher': 11, 'coder': 12})
        self.assertIn('PAIR-RESULT', names(topo, 'coder'))
        self.assertNotIn('PAIR-RESULT', names(topo, 'researcher'))
        self.assertIn('PAIR-HANDOFF', names(topo, 'orchestrator'))

    def test_a_message_to_the_sibling_is_held_with_the_way_round(self):
        for sender, other in (('researcher', 'coder'), ('coder', 'researcher')):
            team = h.Team('three')
            team.got('orchestrator')
            out = team.say(sender, f'PAIR-REQUEST {other}\nPlease check the loader. MARK-SIB')
            self.assertTrue(team.held(out), sender)
            self.assertEqual(mail_to(team, other, 'MARK-SIB'), [], sender)
            note = team.got(sender)
            self.assertIn(f'you have no link to the {other}', note, sender)
            self.assertIn('orchestrator', note, sender)

    def test_the_duty_lines_and_examples_fit_each_member(self):
        topo = topology.get('three')
        texts = {role: ' '.join(brief(topo, role).split()) for role in topo.order}
        # What each owes the others in a relay of three (decision: relay-sizes-and-purpose): the plan is the normal way
        # work reaches the coder, the researcher gives an independent view.
        duties = {
            'orchestrator': "You own the job and its plan. Seek the researcher's independent view before settling an "
                            'open choice. Give the coder the whole plan and checks together under PAIR-HANDOFF. Check the '
                            'result against the task. When complete, end with PAIR-DONE.',
            'researcher': 'Give the orchestrator your independent view. When a quick, safe test within your task would '
                          'settle a claim, run it and report the method and result. Propose long or consequential tests '
                          'first. Explain your recommendation and any uncertainty. Anything the coder needs goes through '
                          'the orchestrator.',
            'coder': 'Divide the plan into steps yourself. Build, test and fix the work. Return the checked result with '
                     'PAIR-RESULT #42, including changes, checks and gaps. Progress leaves the plan open. Save routine '
                     'updates for the result. Flag risks, blockers and decisions early. Answer a request with PAIR-REPLY '
                     '#41.'}
        for role, text in duties.items():
            self.assertEqual(controls.duty(topo, role), text, role)
            self.assertIn(text, texts[role], role)
        self.assertIn('Which import keeps duplicate rows? Check both.', texts['orchestrator'])
        self.assertNotIn('Ask the researcher for evidence', texts['orchestrator'])
        self.assertNotIn('pass it on to', texts['coder'])        # nobody under the coder: no giving the work on
        pair = topology.get('pair')                              # the pair keeps its own words
        self.assertNotIn("Seek the researcher's", brief(pair, pair.top))

    def test_the_ladder_goes_to_the_holder_twice_then_up(self):
        topo = topology.get('three')    # the stalled-item ladder; test_topology checks every shape's
        self.assertEqual(topo.levels('researcher'), ('researcher', 'researcher', 'orchestrator', 'human'))
        self.assertEqual(topo.levels('coder'), ('coder', 'coder', 'orchestrator', 'human'))
        self.assertEqual(topo.levels('orchestrator'), ('orchestrator', 'orchestrator', 'human'))


class PlanWithNobodyUnder(unittest.TestCase):
    def handed(self):
        team = h.Team('three')
        team.got('orchestrator')
        team.say('orchestrator', 'PAIR-HANDOFF\nPlan: add the check and run the tests. MARK-P')
        team.got('coder')
        return team, team.item('MARK-P')

    def test_plain_text_on_the_plan_is_progress_and_leaves_it_open(self):
        team, plan = self.handed()
        self.assertEqual(plan.kind, 'plan')
        team.say('coder', 'Halfway: the check is written, the tests run next. MARK-PROG')
        self.assertEqual(plan.state, 'open')
        self.assertEqual(len(mail_to(team, 'orchestrator', 'MARK-PROG')), 1)
        team.got('coder')
        team.say('coder', f'PAIR-RESULT #{plan.number}\nDone; 12 tests pass. MARK-RES')
        self.assertNotEqual(plan.state, 'open')

    def test_the_four_coder_and_the_pair_keep_their_rules(self):
        team = h.Team('pair')
        item = asked(team, 'orchestrator', 'coder', 'MARK-PR')
        team.say('coder', 'Done: 40 rows.')                       # a plain answer to a request still answers it
        self.assertNotEqual(item.state, 'open')


class StaleAnswers(unittest.TestCase):
    """The review's replays: a request withdrawn and replaced while the member works on it."""

    def replaced(self, shape, lead, leaf, rules=None):
        team = h.Team(shape, rules=rules)
        first = asked(team, lead, leaf, 'MARK-1')
        team.say(lead, f'PAIR-CANCEL #{first.number}\n---\nPAIR-REQUEST {leaf}\nCount the columns instead. MARK-2')
        second = team.item('MARK-2')
        out = team.say(leaf, 'PAIR-REPLY\n1,204 rows. MARK-ANS')
        return team, first, second, out

    def test_a_late_answer_never_answers_the_replacement(self):
        for rules in (3, 4):   # revision 3's rule, kept by revision 4
            for shape, lead, leaf in EDGES:
                team, first, second, _ = self.replaced(shape, lead, leaf, rules=rules)
                self.assertEqual(second.state, 'open', (shape, leaf, rules))
                self.assertEqual(team.state.rules, rules, shape)

    def test_revision_2_keeps_its_rule(self):
        for shape, lead, leaf in EDGES[:1] + EDGES[3:]:
            team, first, second, _ = self.replaced(shape, lead, leaf, rules=2)
            self.assertNotEqual(second.state, 'open', shape)       # the old rule: the only open item is answered

    def test_a_numbered_answer_still_answers_the_new_item(self):
        for shape, lead, leaf in EDGES:
            team = h.Team(shape)
            first = asked(team, lead, leaf, 'MARK-1')
            team.say(lead, f'PAIR-CANCEL #{first.number}\n---\nPAIR-REQUEST {leaf}\nCount the columns. MARK-2')
            second = team.item('MARK-2')
            team.say(leaf, 'PAIR-NOTHING')
            team.got(leaf)   # revision 6: work is answered once it has arrived
            team.say(leaf, f'PAIR-REPLY #{second.number}\n12 columns.')
            self.assertNotEqual(second.state, 'open', (shape, leaf))

    def test_a_wait_on_a_withdrawn_item_asks_for_a_number(self):
        for shape, lead, leaf in EDGES:
            team = h.Team(shape)
            first = asked(team, lead, leaf, 'MARK-1')
            team.say(lead, f'PAIR-CANCEL #{first.number}\n---\nPAIR-REQUEST {leaf}\nCount the columns. MARK-2')
            out = team.say(leaf, 'PAIR-WAIT 20\nStill counting.')
            self.assertTrue(team.held(out), (shape, leaf))
            note = team.got(leaf)
            self.assertIn('name the item you wait on', note, (shape, leaf))


class DraftCorrection(unittest.TestCase):
    def test_a_correction_beside_new_work_names_its_item(self):
        for shape, lead, leaf in EDGES:
            team = h.Team(shape)
            first = asked(team, lead, leaf, 'MARK-1')
            team.say(leaf, f'PAIR-FYI {lead} #999\nThe table has 40 rows. MARK-DB')       # held: draft D1
            team.got(lead)
            team.say(lead, f'PAIR-REQUEST {leaf}\nNow count the columns. MARK-2')
            second = team.item('MARK-2')
            text = team.got(leaf)
            self.assertIn('MARK-2', text, (shape, leaf))
            out = team.say(leaf, 'PAIR-DRAFT D1\n---\nPAIR-REPLY\nThe table has 40 rows.')
            self.assertTrue(team.held(out), (shape, leaf))
            self.assertEqual((first.state, second.state), ('open', 'open'), (shape, leaf))
            note = team.got(leaf)
            self.assertIn('must name its item', note, (shape, leaf))
            team.say(leaf, f'PAIR-DRAFT D1\n---\nPAIR-REPLY #{first.number}\nThe table has 40 rows.')
            self.assertEqual((first.state != 'open', second.state), (True, 'open'), (shape, leaf))


class ReadyJoinsOnlyItsOwnTurn(unittest.TestCase):
    def silent(self, shape, rules=None):
        relay = Relay(shape, None, folder=f'{h.FOLDER}/v4/{shape}', **({'rules': rules} if rules else {}))
        relay.setup({r: f'brief for the {r}' for r in relay.topo.order}, 'Build it.', 0.0)
        leaf = relay.topo.order[-1]
        now = 0.0
        for _ in range(6):
            delivery = relay.next_delivery(leaf, now, False)
            if delivery is None:
                break
            relay.delivery_started(delivery.id, now)
            relay.turn_ended(leaf, 'Hello, what is this?', now, delivery=delivery.id)
            now += 1
        return relay, leaf, now

    def test_a_late_ready_does_not_join_and_resume_sends_the_brief_again(self):
        for shape in REAL:
            relay, leaf, now = self.silent(shape)
            self.assertIn(leaf, relay.state.brief_paused, shape)
            relay.turn_ended(leaf, 'READY', now, origin='auto')      # an old turn's end: no receipt of the brief
            self.assertNotIn(leaf, relay.state.ready, shape)
            self.assertTrue(relay.status()['resumable'], shape)
            relay.brief_again(leaf, now, human=True)                  # what the runtime's Resume does with it
            delivery = relay.next_delivery(leaf, now, False)
            self.assertIsNotNone(delivery, shape)
            self.assertIn('brief for the', delivery.text, shape)
            relay.delivery_started(delivery.id, now)
            relay.turn_ended(leaf, 'READY', now, delivery=delivery.id)
            self.assertIn(leaf, relay.state.ready, shape)

    def test_revision_2_lets_a_late_ready_rejoin(self):
        for shape in ('pair', 'four'):
            relay, leaf, now = self.silent(shape, rules=2)
            relay.state.brief_paused.add(leaf)                       # its brief repeats were used up
            relay.turn_ended(leaf, 'READY', now, origin='auto')
            self.assertIn(leaf, relay.state.ready, shape)


class SavedRevisions(unittest.TestCase):
    def test_a_new_relay_saves_format_11_a_revision_3_one_format_3_and_an_old_reader_refuses_them(self):
        for shape in REAL:
            for rules in (3, 4, 5, 6, 7, 8, 9, 10, 11, 12, None):   # None: a new relay (decision: a-limit-with-a-known-end)
                saved = state_io.dump(h.Team(shape, rules=rules).state)
                self.assertEqual(saved.get('rules'), rules or 13, shape)
                self.assertEqual(saved['format'], rules or 13, shape)
            older = dict(saved, format=99)
            with self.assertRaisesRegex(ProtocolError, 'format 99 is not known'):
                state_io.load(older)

    def test_relays_saved_under_1_and_2_keep_their_rules_after_reopening(self):
        for shape in ('pair', 'four'):
            for rules in (1, 2):
                team = h.Team(shape, rules=rules)
                again = reopened(team.relay)
                self.assertEqual(again.state.rules, rules, (shape, rules))
                self.assertLess(state_io.dump(again.state)['format'], 3, (shape, rules))

    def test_the_three_comes_back_from_a_save(self):
        team = h.Team('three')
        asked(team, 'orchestrator', 'coder', 'MARK-S')
        again = reopened(team.relay)
        self.assertEqual(again.topo.name, 'three')
        self.assertEqual([i.holder for i in again.state.items.values() if i.state == 'open' and i.kind == 'request'],
                         ['coder'])


if __name__ == '__main__':
    unittest.main()
