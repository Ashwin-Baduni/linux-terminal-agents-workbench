#!/usr/bin/env python3
"""Every registered word has a handler, and its legal and illegal examples do what the registry says, for every role
of every topology that may use them. Run: tests/run.py protocol, or this file directly."""
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import protocol_harness as h  # noqa: E402

h.stage_or_rerun()
from wb_relay.protocol import requests  # noqa: E402

ROLE_ONLY = {'any': lambda t, r: True, 'top': lambda t, r: r == t.top, 'not-top': lambda t, r: r != t.top,
             'planner': lambda t, r: r == t.planner, 'not-planner': lambda t, r: r != t.planner,
             'not-plan-holder': lambda t, r: r != t.plan_holder, 'leads': lambda t, r: bool(t.children(r)),
             'human': lambda t, r: True}


def situation(shape, role, name):
    """(team, number, draft) with the situation set up for this role, or None when it cannot hold for it."""
    team = h.Team(shape)
    topo = team.topo
    if name in ROLE_ONLY:
        if not ROLE_ONLY[name](topo, role):
            return None
        if name == 'top':
            team.got(role)  # the top answers with the task in hand: DONE never ends with the task unread
        return team, 41, None
    if name == 'holds' and topo.lead(role):
        team.say(topo.lead(role), f'PAIR-REQUEST {role}\nDo the step. MARK-SIT')
        team.got(role)
    elif name == 'issued' and topo.children(role):
        team.say(role, f'PAIR-REQUEST {topo.children(role)[0]}\nDo the step. MARK-SIT')
        team.got(topo.children(role)[0])
    elif name == 'plan' and role == topo.plan_holder:
        team.say(topo.planner, 'PAIR-HANDOFF\nPlan: do the step and check it. MARK-SIT')
        team.got(role)
    elif name == 'drafts':
        team.say(role, 'PAIR-FYI Agent 99\nA reply the relay holds. MARK-SIT')
        return team, 41, team.relay.drafts()[-1]['id']
    elif name == 'top-drafts' and role == topo.top:
        team.got(role)
        team.say(role, 'PAIR-FYI Agent 99\nA reply the relay holds. MARK-SIT')
        return team, 41, team.relay.drafts()[-1]['id']
    elif name == 'loose' and topo.children(role):
        if role != topo.top:  # a hub's text with no header is a loose draft only on a turn a delivery started
            team.say(topo.lead(role), f'PAIR-REQUEST {role}\nDo the step. MARK-SIT')
        team.got(role)
        team.say(role, 'I read the input and I think the loader should take the December sample first, then the rest.')
        found = [d for d in team.relay.drafts() if 'no-header' in d['codes']]
        return (team, 41, found[-1]['id']) if found else None
    else:
        return None
    return team, team.item('MARK-SIT').number, None


def run(team, role, text, typed_by_human):
    if typed_by_human:
        return team.relay.human_typed(role, text, team.now, busy={})
    return team.say(role, text)


class Words(unittest.TestCase):
    def test_every_word_has_a_handler(self):
        for name, word in h.registry.WORDS.items():
            self.assertTrue(word.effect in requests.HANDLERS or word.effect == 'pause', name)
            self.assertIn(word.takes, ('receiver', 'number', 'number?', 'wait', 'drafts', ''), name)
            self.assertIn(word.who, ('any', 'top', 'planner', 'plan_holder', 'human'), name)
            self.assertTrue(word.legal and word.illegal, f'{name}: needs legal and illegal examples')
            for case in word.illegal:
                self.assertIn(case[2], h.registry.FAULTS, name)

    def test_every_example_does_what_the_registry_says(self):
        ran = {name: {'legal': 0, 'illegal': 0} for name in h.registry.WORDS}
        for shape in h.SHAPES:
            topo = h.topology.get(shape)
            for name, word in h.registry.WORDS.items():
                for role in topo.order:
                    for where, text in word.legal:
                        found = situation(shape, role, where)
                        filled = found and h.controls.fill(text, topo, role, found[1], found[2] or 'D3')
                        if not filled or (word.who not in ('any', 'human') and not topo.may_use(role, word.who)):
                            continue
                        with self.subTest(shape=shape, role=role, example=filled):
                            outcomes = run(found[0], role, filled, where == 'human')
                            self.assertFalse(found[0].held(outcomes), [o.detail for o in outcomes])
                            ran[name]['legal'] += 1
                    for where, text, code in word.illegal:
                        found = situation(shape, role, where)
                        filled = found and h.controls.fill(text, topo, role, found[1], found[2] or 'D3')
                        if not filled:
                            continue
                        with self.subTest(shape=shape, role=role, example=filled, code=code):
                            outcomes = run(found[0], role, filled, False)
                            self.assertTrue(found[0].held(outcomes), [o.what for o in outcomes])
                            self.assertIn(code, found[0].relay.drafts()[-1]['codes'])
                            ran[name]['illegal'] += 1
        self.assertEqual([n for n, c in ran.items() if not (c['legal'] and c['illegal'])], [], ran)

    def test_the_words_a_role_has_follow_its_place_in_the_topology(self):
        expect = {('pair', 'orchestrator'): {'STUCK', 'DONE'}, ('pair', 'coder'): set(),
                  ('four', 'orchestrator'): {'STUCK', 'DONE', 'HANDOFF'}, ('four', 'auditor'): {'RESULT'},
                  ('four', 'researcher'): set(), ('four', 'coder'): set(),
                  ('lead-worker-checker', 'lead'): {'STUCK', 'DONE', 'HANDOFF'},
                  ('lead-worker-checker', 'checker'): {'RESULT'}, ('lead-worker-checker', 'worker'): set()}
        common = {'REQUEST', 'REPLY', 'FYI', 'NOW', 'ACCEPT', 'CANCEL', 'NOTHING', 'NOTE', 'ASK', 'WAIT', 'DRAFT'}
        for (shape, role), extra in expect.items():
            words = {w.name for w in h.registry.usable(h.topology.get(shape), role)}
            self.assertEqual(words, common | extra, (shape, role))

    def test_a_retired_word_is_refused_with_the_word_to_use(self):
        team = h.Team('pair')
        team.got('orchestrator')
        outcomes = team.say('orchestrator', 'Please pass this on.\nPAIR-SEND')
        self.assertTrue(team.held(outcomes))
        self.assertIn('use PAIR-FYI coder', outcomes[0].detail)


if __name__ == '__main__':
    unittest.main(verbosity=2)
