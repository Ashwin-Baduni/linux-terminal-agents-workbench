#!/usr/bin/env python3
"""Revision 11's texts for the orchestrator (decision: rules-revision-11), in the pair, the three and the four: only one
whose configured agent is exactly codex gets its own duty line, its own sentence on what the relay forwards, its own
words on notes in its first reference file and, after a compaction, one more line under its reminder. Every other text is the
same whatever agents fill the relay, but for their names in the list of members."""
import hashlib
import itertools
from pathlib import Path
import re
import shutil
import tempfile
import unittest
from unittest import mock

import runtime_harness as h

h.stage_or_rerun()
from wb_relay import release, selection  # noqa: E402
from wb_relay.protocol import controls, receipt, teaching, topology  # noqa: E402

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
# The brief's sentence on what the relay forwards, which every agent but a Codex lead keeps byte for byte.
COPIES = ('It copies the parts of your final reply to the agents they are addressed to, so you never call another agent '
          'yourself.')
# What a Codex lead reads under its reminder after a compaction; the pair names its one teammate.
AGAIN = {shape: ('Delegate substantial follow-ups. When a part finishes, give ' + who + ' the next ready step if that saves '
                 'time. Flag conflicts and blocked goals to the human immediately. Seek useful permitted alternatives. Save '
                 'important warnings and decisions once under PAIR-NOTE in your next final reply.')
         for shape, who in (('pair', 'the coder'), ('three', 'a free teammate'), ('four', 'a free teammate'))}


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
        team = h.Team(self, self.SHAPE, agents={top: lead}, rules=rules)
        team.pair.codex_server = self.refuse   # never this machine's own Codex server
        return team, top

    @staticmethod
    def refuse():
        raise OSError('no Codex server in this test')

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
                if agent == 'codex':   # since v4.4.9 one sentence differs, and nothing else
                    self.assertEqual((text.count(teaching.FORWARDS), text.count(COPIES)), (1, 0))
                    text = text.replace(teaching.FORWARDS, COPIES)
                self.assertEqual(hashlib.sha256(text.encode()).hexdigest()[:16], recorded)

    def test_only_a_codex_leads_duty_line_and_forwarding_sentence_differ_whatever_fills_the_relay(self):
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
                    self.assertEqual((expected.count(KEPT[self.SHAPE]), expected.count(COPIES)), (1, 1), chosen)
                    if agents[top] == 'codex':
                        expected = expected.replace(KEPT[self.SHAPE], codex).replace(COPIES, teaching.FORWARDS)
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
        """decision: a-codex-lead-is-told-where-notes-are-read"""
        for lead in ('codex', 'claude'):
            with self.subTest(lead):
                _, _, text = self.reminded(lead, selection.V4_RULES)
                if lead == 'codex':
                    self.assertIn(' ' + AGAIN[self.SHAPE] + ')', text)   # whole, and last in the reminder
                else:
                    self.assertNotIn('Delegate substantial follow-ups', text)

    def test_the_other_members_reminders_do_not_have_it_even_when_every_agent_is_codex(self):
        roles = h.ROLES[self.SHAPE]
        team = h.Team(self, self.SHAPE, agents=dict.fromkeys(roles, 'codex'), rules=selection.V4_RULES)
        team.pair.codex_server = self.refuse
        self.ready(team)
        topo, top = team.route.v4.topo, roles[0]
        self.take(team, top)
        for child in topo.children(top):   # delivered: compacted inside a turn, then the next message to it
            with self.subTest(delivered=child):
                team.reply(top, f'PAIR-REQUEST {child}\nCount the rows.')
                team.later(6)
                self.take(team, child)
                team.hook(child, 'SessionStart', source='compact')
                team.step()
                team.reply(child, 'Counted: 40.')
                team.later(6)
                self.take(team, top)
                team.reply(top, f'PAIR-REQUEST {child}\nCount them again.')
                team.later(6)
                text = latest(team, child)
                self.assertIn(f'(Relay reminder: you are the {child}', text)
                self.assertNotIn('Delegate substantial follow-ups', text)
                self.take(team, child)
                team.reply(child, 'Counted: 40 again.')
                team.later(6)
                self.take(team, top)
        for role in topo.order:   # the text itself: nothing but a Codex lead's reminder changes with the agent
            with self.subTest(role):
                plain = receipt.reminder(topo, role, [], [], '/c', small=True)
                added = f' {AGAIN[self.SHAPE]})' if role == top else ')'
                self.assertEqual(receipt.reminder(topo, role, [], [], '/c', small=True, agent='codex'), plain[:-1] + added)
                self.assertEqual(receipt.reminder(topo, role, [], [], '/c', small=True, agent='claude'), plain)

    def test_a_saved_relay_of_revision_10_keeps_its_texts(self):
        team, top, text = self.reminded('codex', 10)
        self.assertNotIn('Delegate substantial follow-ups', text)
        self.assertIn(KEPT[self.SHAPE], team.state.briefs[top])
        self.assertIn(KEPT[self.SHAPE], team.route.launch_brief(team.relay.config, top))
        self.assertNotIn(teaching.CODEX_TOP[self.SHAPE], team.state.briefs[top])
        self.assertIn(COPIES, team.state.briefs[top])

    def frozen(self, lead, rules=11, own=None):
        """The reference files a relay with this lead keeps; own: what the owner's shared first file of the lead says."""
        folder = Path(tempfile.mkdtemp(prefix='v4-frozen-'))
        self.addCleanup(shutil.rmtree, folder, ignore_errors=True)
        top = h.ROLES[self.SHAPE][0]
        config = {**self.config({r: lead if r == top else 'claude' for r in h.ROLES[self.SHAPE]}, rules),
                  'controls': str(folder / 'shared')}
        if own is not None:
            (folder / 'shared' / top).mkdir(parents=True)
            (folder / 'shared' / top / controls.FILES[0]).write_text(own)
        (folder / 'relay').mkdir()
        with mock.patch.object(release, 'pin', lambda: None):
            selection.freeze(folder / 'relay', config, self.SHAPE)
        found = Path(config['reference'])
        return {str(p.relative_to(found)): p.read_text() for p in found.rglob('*.md')}, top

    def test_a_codex_leads_first_file_has_its_own_words_on_notes_and_every_other_file_is_unchanged(self):
        """decision: a-codex-lead-is-told-where-notes-are-read"""
        topo = topology.get(self.SHAPE)
        shared = controls.files(topo)
        for lead, rules, said in (('claude', 11, False), ('codex', 11, True), ('codex', 10, False)):
            with self.subTest(lead, rules=rules):
                found, top = self.frozen(lead, rules)
                first = f'{top}/{controls.FILES[0]}'
                expected = dict(shared)
                if said:
                    self.assertEqual(shared[first].count(teaching.NOTED), 1)
                    expected[first] = shared[first].replace(teaching.NOTED, teaching.CODEX_NOTED)
                self.assertEqual(found, expected)
        self.assertEqual(controls.files(topo, 'claude'), shared)
        self.assertNotIn(teaching.CODEX_NOTED, ''.join(shared.values()))

    def test_the_owners_own_first_file_is_kept_and_a_codex_lead_gets_its_words_on_notes_after_it(self):
        for lead, expected in (('codex', f'# Mine\n\nKeep it short.\n\n{teaching.CODEX_NOTED}\n'),
                               ('claude', '# Mine\n\nKeep it short.\n')):
            with self.subTest(lead):
                found, top = self.frozen(lead, own='# Mine\n\nKeep it short.\n')
                self.assertEqual(found[f'{top}/{controls.FILES[0]}'], expected)


class PairLead(Lead, unittest.TestCase):
    SHAPE = 'pair'


class ThreeLead(Lead, unittest.TestCase):
    SHAPE = 'three'


class FourLead(Lead, unittest.TestCase):
    SHAPE = 'four'


if __name__ == '__main__':
    unittest.main(verbosity=2)
