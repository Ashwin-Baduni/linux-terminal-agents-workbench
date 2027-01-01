#!/usr/bin/env python3
"""Revision 11's texts for the orchestrator (decision: rules-revision-11), in the pair, the three and the four: only one
whose configured agent is exactly codex gets its own duty line and, after a compaction, one more line under its
reminder. Every other text is the same whatever agents fill the relay, but for their names in the list of members."""
import hashlib
import itertools
import re
import unittest
from unittest import mock

import runtime_harness as h

h.stage_or_rerun()
from wb_relay import selection  # noqa: E402
from wb_relay.protocol import teaching  # noqa: E402

# The orchestrator's duty line of v4.4.6, which every agent but Codex keeps byte for byte.
KEPT = {'pair': 'You own the job: you plan it, give work to the coder, check what comes back, and end the relay with PAIR-DONE '
                'when the whole job is done and checked.',
        'three': "You own the job and its plan. Seek the researcher's independent view before settling an open choice. Give "
                 'the coder the whole plan and checks together under PAIR-HANDOFF. Check the result against the task. When '
                 'complete, end with PAIR-DONE.',
        'four': "You own the job and its plan. Seek the researcher's independent view before settling an open choice. Give "
                'the auditor the whole plan and checks together under PAIR-HANDOFF. Check the result against the task. When '
                'complete, end with PAIR-DONE.'}
AGENTS = ('claude', 'codex', 'opencode', 'gemini')
AGAIN = 'Delegate substantial follow-ups. Flag conflicts and blocked goals to the human immediately.'


# The leads' briefs as v4.4.7 rendered them (sha256, first 16 characters), with the status command fixed. A Codex lead
# of four is at the sandboxed limit, so v4.4.8's words for a lead went into its reference file; a deliberate change of a
# lead's brief records new ones.
V447 = {'pair': {'claude': 'c3b04420960867f1', 'codex': 'aca0d5e60e7a36f5'},
        'three': {'claude': '1f09f13762f76127', 'codex': '47f78bd9d1d24b40'},
        'four': {'claude': 'b10b0e9647d45724', 'codex': 'd13b6dc4a9d7fcc7'}}


def latest(team, role):
    """The text of the newest delivery to role: a Codex gets its mail queued, not pasted."""
    return max((d for d in team.state.deliveries.values() if d.to == role), key=lambda d: d.id).text


class Lead:
    """The tests of one size; the three classes below name it."""
    SHAPE = None

    def config(self, agents, rules=11, attached=True):
        roles = h.ROLES[self.SHAPE]
        return {'shape': self.SHAPE, 'v4_rules': rules, 'folder': '/home/you/project', 'controls': '/home/you/controls',
                'roles': {r: {'agent': agents[r], 'name': f'Agent {i}', 'label': f'Agent {i}', 'attached': attached,
                              'token': f'sample:{r}'} for i, r in enumerate(roles, 1)}}

    def team(self, lead, rules=selection.V4_RULES):
        top = h.ROLES[self.SHAPE][0]
        return h.Team(self, self.SHAPE, agents={top: lead}, rules=rules), top

    def take(self, team, role):
        team.take(role, latest(team, role))

    def ready(self, team):
        team.step()
        for role in team.roles:
            self.take(team, role)
            team.reply(role, 'READY')

    def test_the_leads_brief_is_byte_for_byte_that_of_v4_4_7(self):
        roles = h.ROLES[self.SHAPE]
        for agent, recorded in V447[self.SHAPE].items():
            agents = {**dict.fromkeys(roles, 'claude'), roles[0]: agent}
            with self.subTest(agent), mock.patch.object(selection, 'STATUS_COMMAND', 'agent-pair status'):
                text = selection.v4_brief(self.config(agents), roles[0])
                self.assertEqual(hashlib.sha256(text.encode()).hexdigest()[:16], recorded)

    def test_only_a_codex_leads_duty_line_differs_whatever_fills_the_relay(self):
        roles = h.ROLES[self.SHAPE]
        top, codex = roles[0], teaching.CODEX_TOP[self.SHAPE]

        def briefs(agents):
            config = self.config(agents)
            return {r: re.sub(r'\((Claude|Codex|OpenCode|Gemini)\):', '(agent):', selection.v4_brief(config, r))
                    for r in roles}

        plain = {}
        for chosen in itertools.product(AGENTS, repeat=len(roles)):
            agents = dict(zip(roles, chosen))
            sandboxed = frozenset(r for r in roles if agents[r] == 'opencode')
            if sandboxed not in plain:
                plain[sandboxed] = briefs({r: 'opencode' if r in sandboxed else 'claude' for r in roles})
            found = briefs(agents)
            for role in roles:
                expected = plain[sandboxed][role]
                if role == top:
                    self.assertEqual(expected.count(KEPT[self.SHAPE]), 1, chosen)
                    if agents[top] == 'codex':
                        expected = expected.replace(KEPT[self.SHAPE], codex)
                self.assertEqual(found[role], expected, (chosen, role))
                self.assertLessEqual(len(found[role].split()), 554 if sandboxed else 394, (chosen, role))

    def test_a_joined_codex_lead_gets_it_at_the_start_after_a_clear_and_after_a_restart(self):
        team, top = self.team('codex')
        self.ready(team)
        self.assertIn(teaching.CODEX_TOP[self.SHAPE], team.state.briefs[top])
        self.assertNotIn(KEPT[self.SHAPE], team.state.briefs[top])
        team.hook(top, 'SessionStart', source='clear')
        team.step()
        brief = [m for m in team.state.messages.values() if m.to == top and m.kind == 'brief'][-1]
        self.assertIn(teaching.CODEX_TOP[self.SHAPE], brief.body)
        team.close()
        team.open()
        self.assertIn(teaching.CODEX_TOP[self.SHAPE], team.state.briefs[top])
        self.assertIn(teaching.CODEX_TOP[self.SHAPE], team.route.launch_brief(team.relay.config, top))
        self.assertEqual(team.route.v4.lead_agent, 'codex')

    def test_a_launched_codex_lead_has_it_in_its_system_prompt_also_at_a_restart(self):
        top = h.ROLES[self.SHAPE][0]
        for lead, said in (('codex', teaching.CODEX_TOP[self.SHAPE]), ('claude', KEPT[self.SHAPE])):
            with self.subTest(lead):
                config = self.config({r: lead if r == top else 'claude' for r in h.ROLES[self.SHAPE]}, attached=False)
                self.assertIn(said, selection.v4_launch_brief(config, top))        # the start and a restart after a crash
                self.assertNotIn(said, selection.v4_setup_text(config, top))       # the handshake typed to it

    def reminded(self, lead, rules):
        """The delivery after the lead's conversation was compacted inside a turn."""
        team, top = self.team(lead, rules)
        child = team.route.v4.topo.children(top)[0]
        self.ready(team)
        self.take(team, top)
        team.hook(top, 'SessionStart', source='compact')
        team.step()
        team.close()
        team.open()
        team.reply(top, f'PAIR-REQUEST {child}\nCount the rows.')
        team.later(6)
        self.take(team, child)
        team.reply(child, 'Counted: 40.')
        team.later(6)
        text = latest(team, top)
        self.assertIn('(Relay reminder: you are the orchestrator', text, (lead, rules))
        return team, top, text

    def test_the_reminder_after_a_compaction_says_it_to_a_codex_lead_only(self):
        for lead in ('codex', 'claude'):
            with self.subTest(lead):
                _, _, text = self.reminded(lead, selection.V4_RULES)
                self.assertEqual(AGAIN in text, lead == 'codex')

    def test_a_saved_relay_of_revision_10_keeps_its_texts(self):
        team, top, text = self.reminded('codex', 10)
        self.assertNotIn(AGAIN, text)
        self.assertIn(KEPT[self.SHAPE], team.state.briefs[top])
        self.assertIn(KEPT[self.SHAPE], team.route.launch_brief(team.relay.config, top))
        self.assertNotIn(teaching.CODEX_TOP[self.SHAPE], team.state.briefs[top])


class PairLead(Lead, unittest.TestCase):
    SHAPE = 'pair'


class ThreeLead(Lead, unittest.TestCase):
    SHAPE = 'three'


class FourLead(Lead, unittest.TestCase):
    SHAPE = 'four'


if __name__ == '__main__':
    unittest.main(verbosity=2)
