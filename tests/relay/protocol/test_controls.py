#!/usr/bin/env python3
"""The texts of version 4 for every role of every topology: briefs (short cores, the same for every model), the
relay line under a delivery, the reminder after a compaction, the hidden line on the human's words, and the reference
files. Run: tests/run.py protocol, or this file directly."""
import re
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import protocol_harness as h  # noqa: E402

h.stage_or_rerun()
# A brief is the one text every member is sure to read, so it stays a short core: the legacy four-agent briefs ran to
# 620-775 words and buried the rules. Each limit is the longest brief, counted with these fixtures over every shape,
# role and sandbox combination, plus the headroom it had (14 and 5 words), raised only on purpose (decision:
# relay-texts-v4-0-8).
BRIEF_WORDS = 394
SANDBOXED_WORDS = 554  # the core and the sandbox note together


def brief(shape, role, **options):
    """The brief, given the shape's reference folder (<root>/v4/<shape>), as the relay pins it at start."""
    topo = h.topology.get(shape)
    members = h.topology.members(topo)
    return topo, h.controls.brief(topo, role, members, '/home/you/project', '/home/you/.local/bin/agent-pair status',
                                  f'{h.FOLDER}/v4/{shape}', {r: 'Claude' for r in topo.order}, **options)


def every_role():
    for shape in h.SHAPES:
        for role in h.topology.get(shape).order:
            yield shape, role


class Briefs(unittest.TestCase):
    def test_each_brief_is_a_short_core_naming_its_own_pane(self):
        for shape, role in every_role():
            topo, text = brief(shape, role)
            name = h.topology.members(topo)[role]
            with self.subTest(shape=shape, role=role):
                self.assertLessEqual(len(text.split()), BRIEF_WORDS)
                self.assertIn(f'{name} (Claude): {role} ← you', text)
                self.assertIn(f'{h.FOLDER}/v4/{shape}/{role}/2-your-words.md', text)
                self.assertEqual(text.count('/v4/'), 1, 'the shape folder is named once, never a folder below it twice')
                self.assertIn('PAIR-NOTHING', text)
                self.assertIn('your answer stays with them', text)
                self.assertTrue(text.endswith('Reply READY.'))

    def test_a_brief_names_only_words_its_role_has(self):
        for shape, role in every_role():
            topo, text = brief(shape, role)
            usable = {w.name for w in h.registry.usable(topo, role)}
            named = set(re.findall(r'PAIR-([A-Z]+)', text))
            self.assertLessEqual(named, usable, (shape, role))

    def test_the_handshake_is_short_names_the_role_and_asks_for_ready(self):
        """The text typed to a member whose full brief is its system prompt."""
        for shape, role in every_role():
            topo = h.topology.get(shape)
            text = h.controls.handshake(topo, role)
            with self.subTest(shape=shape, role=role):
                self.assertLessEqual(len(text.split()), 40)
                self.assertIn(f'the {role.upper()}', text)
                self.assertIn(topo.count_word, text)
                self.assertTrue(text.endswith('Reply READY.'))
                usable = {w.name for w in h.registry.usable(topo, role)}
                self.assertLessEqual(set(re.findall(r'PAIR-([A-Z]+)', text)), usable)

    def test_the_worked_example_in_a_brief_reads_without_fault(self):
        for shape, role in every_role():
            topo, text = brief(shape, role)
            blocks = re.findall(r'((?:\n  PAIR-[^\n]*)(?:\n  [^\n]*)*)', text)
            self.assertTrue(blocks, (shape, role))
            for block in blocks:  # the receiver it names is a partner of this role, and PAIR-REPLY names none
                reply = '\n'.join(line[2:] for line in block.strip('\n').splitlines())
                reading = h.grammar.read(reply, topo, role, h.topology.members(topo))
                parts = 1 + reply.count('\n---\n')   # the two-part example is two parts, the others one
                self.assertEqual((reading.faults, len(reading.parts)), ([], parts), (shape, role, reply))


class Sandboxed(unittest.TestCase):
    """A member that runs sandboxed (an OpenCode agent) asks for what lies outside its folder with a NEED: line; the
    members linked to it learn to answer one. The notes follow the legacy pair's (pair_text.SANDBOX_SELF, _OTHER)."""

    def test_by_default_no_brief_mentions_a_sandbox_and_none_changes(self):
        for shape, role in every_role():
            _, text = brief(shape, role)
            self.assertEqual(brief(shape, role, sandboxed=frozenset())[1], text, (shape, role))
            self.assertNotIn('sandbox', text.lower(), (shape, role))

    def test_a_sandboxed_member_learns_its_limits_and_whom_it_asks(self):
        for shape, role in every_role():
            topo, text = brief(shape, role, sandboxed=frozenset({role}))
            helper = topo.partners(role)[0]
            pane = h.topology.members(topo)[helper]
            with self.subTest(shape=shape, role=role):
                self.assertIn('You run inside a sandbox. You can read and write only /home/you/project', text)
                self.assertIn(f'end your message to the {helper} with a line starting `NEED:`', text)
                self.assertIn(f'The {helper} ({pane}) has full access and will answer.', text)
                self.assertTrue(text.endswith('Reply READY.'))
                self.assertLessEqual(len(text.split()), SANDBOXED_WORDS)

    def test_the_members_linked_to_a_sandboxed_one_learn_to_answer_its_need_lines(self):
        for shape, role in every_role():
            topo = h.topology.get(shape)
            pane = h.topology.members(topo)[role]
            for other in topo.order:
                if other == role:
                    continue
                _, text = brief(shape, other, sandboxed=frozenset({role}))
                with self.subTest(shape=shape, sandboxed=role, reader=other):
                    if topo.linked(other, role):
                        self.assertIn(f'The {role} ({pane}) runs inside a sandbox', text)
                        self.assertIn('A line starting `NEED:`', text)
                        self.assertIn('say why', text)
                        self.assertLessEqual(len(text.split()), SANDBOXED_WORDS)
                    else:
                        self.assertNotIn('sandbox', text.lower())

    def test_with_every_partner_sandboxed_the_need_line_goes_to_the_human(self):
        for shape in h.SHAPES:
            topo = h.topology.get(shape)
            everyone = frozenset(topo.order)
            for role in topo.order:
                _, text = brief(shape, role, sandboxed=everyone)
                self.assertIn('PAIR-NOTE', text, (shape, role))
                self.assertIn('the human answers', text, (shape, role))
                self.assertNotIn('runs inside a sandbox', text, (shape, role))  # nobody here can help another

    def test_two_sandboxed_partners_are_named_in_one_note(self):
        _, text = brief('four', 'orchestrator', sandboxed=frozenset({'researcher', 'auditor'}))
        self.assertIn('The researcher (Agent 2) and the auditor (Agent 3) run inside a sandbox', text)
        self.assertEqual(text.count('inside a sandbox'), 1)

    def test_a_sandboxed_brief_names_only_words_its_role_has(self):
        for shape, role in every_role():
            topo = h.topology.get(shape)
            usable = {w.name for w in h.registry.usable(topo, role)}
            for sandboxed in (frozenset({role}), frozenset(topo.partners(role)), frozenset(topo.order)):
                _, text = brief(shape, role, sandboxed=sandboxed)
                self.assertLessEqual(set(re.findall(r'PAIR-([A-Z]+)', text)), usable, (shape, role, sandboxed))


class Lines(unittest.TestCase):
    def test_the_relay_line_says_what_closes_the_item_short_for_big_models(self):
        for shape in h.SHAPES:
            topo = h.topology.get(shape)
            lead, leaf = topo.lead(topo.leaves[-1]), topo.leaves[-1]
            for big in (True, False):
                team = h.Team(shape)
                team.say(lead, f'PAIR-REQUEST {leaf}\nRun the export. MARK-R')
                text = team.got(leaf, big=big)
                number = team.item('MARK-R').number
                line = text.split(f'[relay → {leaf}] ')[-1]
                self.assertTrue(line.startswith(f'Finished #{number}? Put PAIR-REPLY #{number} on its own line'), line)
                # No routine progress is invited under a request (decision: relay-sizes-and-purpose); the question hint
                # stays in the long form only.
                self.assertNotIn('Progress for', line, (shape, big))
                self.assertEqual(f'Need an answer first? PAIR-REQUEST {lead}.' in line, not big, (shape, big))

    def test_the_reminder_after_a_compaction_names_what_is_held_when_it_is_typed(self):
        for shape in h.SHAPES:
            topo = h.topology.get(shape)
            leaf = topo.leaves[-1]
            lead = topo.lead(leaf)
            team = h.Team(shape)
            team.say(lead, f'PAIR-REQUEST {leaf}\nJob A. MARK-A')
            team.got(leaf)
            team.relay.compacted(leaf, team.now, mid_turn=True)
            team.say(leaf, 'Job A done.')
            team.say(lead, f'PAIR-REQUEST {leaf}\nJob B. MARK-B')
            text = team.got(leaf)
            self.assertIn(f"You hold: #{team.item('MARK-B').number}.", text, shape)
            self.assertIn(f'{h.FOLDER}/v4/{shape}/{leaf}', text)

    def test_the_hidden_line_says_how_something_is_passed_on(self):
        for shape, role in every_role():
            topo = h.topology.get(shape)
            line = h.notes.human_line(topo, role)
            self.assertIn('Your answer stays with them', line)
            self.assertIn(f'PAIR-FYI {topo.partners(role)[0]}', line, (shape, role))


class Files(unittest.TestCase):
    def test_every_role_of_every_topology_has_its_four_files(self):
        for shape in h.SHAPES:
            topo = h.topology.get(shape)
            files = h.controls.files(topo)
            self.assertEqual(set(files), {'README.md'} | {f'{r}/{n}' for r in topo.order for n in h.controls.FILES})

    def test_the_legal_examples_in_the_files_read_without_fault_and_the_illegal_ones_are_marked(self):
        for shape, role in every_role():
            topo = h.topology.get(shape)
            text = h.controls.files(topo)[f'{role}/2-your-words.md']
            for wrong, example in re.findall(r'(Not like this[^\n]*\n)?```\n(.*?)\n```', text, re.S):
                if wrong or 'PAIR-PAUSE' in example:
                    continue
                reading = h.grammar.read(example, topo, role, h.topology.members(topo))
                self.assertEqual(reading.faults, [], (shape, role, example))



class TextsForV401(unittest.TestCase):
    """The reference files say what release v4.0.1's relay already does (decision: relay-texts-v4-0-2)."""

    def test_the_notice_nobody_answered_is_in_the_top_roles_file_only_with_the_limits_minutes(self):
        from wb_relay.protocol import unattended
        minutes = f'{int(unattended.QUESTION_LIMIT // 60)} minutes after you asked'
        for shape in ('pair', 'four'):
            topo = h.topology.get(shape)
            files = h.controls.files(topo)
            for role in topo.order:
                text = files[f'{role}/4-when-the-relay-writes-to-you.md']
                if role == topo.top:
                    self.assertIn('**Your question #3 was not answered**', text, (shape, role))
                    self.assertIn(minutes, text, (shape, role))
                    self.assertIn('PAIR-DONE', text, (shape, role))
                else:
                    self.assertNotIn('was not answered', text, (shape, role))

    def test_a_timed_request_is_shown_only_to_a_role_with_someone_below_it(self):
        for shape in ('pair', 'four'):
            topo = h.topology.get(shape)
            files = h.controls.files(topo)
            for role in topo.order:
                text = files[f'{role}/2-your-words.md']
                timed = re.findall(r'PAIR-REQUEST (\S+) \d+m', text)
                children = topo.children(role)
                if children:
                    self.assertIn(f'PAIR-REQUEST {children[0]} 40m', text, (shape, role))
                    self.assertEqual(set(timed) - set(children), set(), (shape, role))
                else:
                    self.assertEqual(timed, [], (shape, role))
                self.assertIn('Where the work takes long, the shortest time it takes goes after the receiver', text)

    def test_the_stuck_summary_says_the_relay_waits_and_tells_once(self):
        for shape in ('pair', 'four'):
            topo = h.topology.get(shape)
            text = h.controls.files(topo)[f'{topo.top}/2-your-words.md']
            self.assertIn('the relay tells you once what you can do then', text, shape)



class TextsForV403(unittest.TestCase):
    """Release v4.0.3: the brief gives the reason for its one prohibition once, the plan holder checks finished work,
    and every role's first file says what the relay does itself about power-off (decision: relay-texts-v4-0-3)."""

    OLD = ('You never start or call another agent yourself.', 'Never shut down the computer or start another agent.')
    NEW = ('to the agents they are addressed to, so you never call another agent yourself.',
           'Never shut down the computer (others may be working) or start another agent (every agent must stay visible).')

    def test_every_brief_has_the_two_new_sentences_and_neither_old_one(self):
        for shape, role in every_role():
            for options in ({}, {'sandboxed': frozenset({role})}):
                topo, text = brief(shape, role, **options)
                flat = ' '.join(text.split())
                with self.subTest(shape=shape, role=role, **options):
                    for sentence in self.NEW:
                        self.assertEqual(flat.count(sentence), 1)
                    for sentence in self.OLD:
                        self.assertNotIn(sentence, flat)
                    self.assertLessEqual(len(text.split()), SANDBOXED_WORDS if options else BRIEF_WORDS)

    def test_the_handshake_is_unchanged(self):
        for shape, role in every_role():
            topo = h.topology.get(shape)
            self.assertEqual(h.controls.handshake(topo, role),
                             f'Agent relay, version 4: you are the {role.upper()} in this relay of {topo.count_word} '
                             'agents. Your brief is in your instructions; follow it, and never start another agent or '
                             'shut down the computer. Reply READY.')

    def test_the_pairs_duties_stay_and_the_fours_say_what_each_owes(self):
        """The pair's two lines stay byte for byte, a named exception to S2; the four's orchestrator, researcher and
        auditor say what each owes the others in its size of relay (decision: relay-sizes-and-purpose). The auditor
        splits for size or dependency and is never told to check after every step (relay-texts-v4-0-3)."""
        duty = ("You hold the orchestrator's plan. Send the coder the main build first, in as few requests as it can "
                'handle reliably. Split for size or dependencies. Build an independent part only while the coder is busy '
                "and review is not delayed. Check the coder's work. Have the coder or orchestrator check any deliverable you build. "
                'Resolve routine fixes together. Save routine updates for the result. Flag risks, blockers and decisions '
                'early. Return the checked result with PAIR-RESULT.')
        others = {('pair', 'orchestrator'): 'You own the job: you plan it, give work to the coder, check what comes back, '
                  'and end the relay with PAIR-DONE when the whole job is done and checked.',
                  ('pair', 'coder'): 'You do the work the orchestrator gives you and report what you did and how you '
                  'checked it.',
                  ('four', 'orchestrator'): "You own the job and its plan. Seek the researcher's independent view before "
                  'settling an open choice. Give the auditor the whole plan and checks together under PAIR-HANDOFF. Check '
                  'the result against the task. When complete, end with PAIR-DONE.',
                  ('four', 'researcher'): 'Give the orchestrator your independent view. When a quick, safe test within your '
                  'task would settle a claim, run it and report the method and result. Propose long or consequential tests '
                  'first. Explain your recommendation and any uncertainty. Anything the coder needs goes through the '
                  'orchestrator.',
                  ('four', 'coder'): 'You do the work the auditor gives you and report what you did and how you checked '
                  'it.',
                  ('four', 'auditor'): duty}
        self.assertIsNone(h.topology.get('pair').plan_holder)
        self.assertEqual(h.topology.get('four').plan_holder, 'auditor')
        for (shape, role), text in others.items():
            topo = h.topology.get(shape)
            with self.subTest(shape=shape, role=role):
                self.assertEqual(h.controls.duty(topo, role), text)
                self.assertIn(text, ' '.join(brief(shape, role)[1].split()))
                self.assertIn(text, h.controls.files(topo)[f'{role}/1-who-you-are.md'])
                self.assertNotIn('one at a time', h.controls.files(topo)[f'{role}/1-who-you-are.md'])
                self.assertNotIn('after every step', h.controls.files(topo)[f'{role}/1-who-you-are.md'])
                self.assertNotIn('splitting only where', text)

    def test_the_tops_first_file_says_how_to_give_work_out_and_what_to_do_before_it_ends(self):
        """Each shape's top, in its own reference file, whatever its agent: one line of its shape, and whom to ask before
        ending early (decision: rules-revision-11). Neither section is in a brief, which has a word limit."""
        shaped = {'pair': 'Give the coder substantial changes and their tests in a request.',
                  'three': 'Ask the researcher about open choices. Give the coder the whole build and its checks in a plan.',
                  'four': 'Ask the researcher about open choices. Give the auditor the whole plan and its checks.'}
        ask = {'pair': 'ask the coder for a check.', 'three': 'ask the researcher for an independent check.',
               'four': 'ask the researcher for an independent check.'}
        for shape, role in every_role():
            if shape not in ask:
                continue
            topo = h.topology.get(shape)
            text = h.controls.files(topo)[f'{role}/1-who-you-are.md']
            with self.subTest(shape=shape, role=role):
                for said in ('## Giving out work', 'Never invent work to fill the time.', '## Before you end',
                             shaped[shape], ask[shape]):
                    self.assertEqual(said in text, role == topo.top, said)
                self.assertNotIn('Before you end', brief(shape, role)[1])

    def test_small_work_beside_the_main_job_is_said_where_each_role_keeps_it(self):
        """Release v4.4.8: the researcher may run a quick test, the four's auditor may build an independent part, the top
        checks what arrives and keeps warnings in Notes. The coder and a lead's brief hear none of it (decision:
        relay-sizes-and-purpose)."""
        checked = {'pair': 'Ask the coder for missing evidence or a correction, then judge the result yourself.',
                   'three': 'Ask the researcher for an independent check when a remaining doubt could change the plan and '
                            'the researcher is available.',
                   'four': 'Leave routine checks and fixes with the auditor. Ask the researcher about an independent '
                           'question that could change the plan.'}
        may = {('three', 'researcher'): ('## Testing a claim', 'Choose the smallest fair test that could change your answer.',
                                         'If a larger test is needed, tell the orchestrator what it would decide'),
               ('four', 'researcher'): ('## Testing a claim', 'Use a separate sample or copy.'),
               ('four', 'auditor'): ('## Working alongside the coder', 'The coder owns the main build. Your first duty is '
                                     'to check it.', 'Your request leaves when your turn ends.',
                                     'When the coder is free, give it the next ready part before you build one yourself.',
                                     'Preserve any independent checks the plan requires.')}
        headings = ('## Testing a claim', '## Working alongside the coder', '## Checking work as it arrives')
        for shape, role in every_role():
            if shape not in checked:
                continue
            topo = h.topology.get(shape)
            text = h.controls.files(topo)[f'{role}/1-who-you-are.md']
            expect = may.get((shape, role), ())
            if role == topo.top:
                expect = ('## Checking work as it arrives', 'check the finished result it depends on', checked[shape],
                          'Put important warnings and decisions in a final PAIR-NOTE')
                self.assertLess(text.index('## Giving out work'), text.index('## Checking work'))
                self.assertLess(text.index('## Checking work'), text.index('## Before you end'))
            with self.subTest(shape=shape, role=role):
                for said in expect:
                    self.assertEqual(text.count(said), 1, said)
                for heading in headings:
                    self.assertEqual(heading in text, heading in expect, heading)
                self.assertNotIn('##', brief(shape, role)[1])

    def test_every_roles_first_file_says_what_the_relay_does_itself(self):
        for shape, role in every_role():
            text = h.controls.files(h.topology.get(shape))[f'{role}/1-who-you-are.md']
            with self.subTest(shape=shape, role=role):
                self.assertEqual(text.count('## What the relay does itself'), 1)
                self.assertIn('"Shut down the PC when relays finish"', text)
                self.assertIn('once no relay is still working, after a countdown and the Workspace save', text)
                self.assertIn('A Claude agent in a Workspace pane has such a command refused while its relay runs', text)
                self.assertIn('so you start none', text)



class TextsForV408(unittest.TestCase):
    """Release v4.0.8: within its task a member settles technical choices itself; what is destructive, outward-facing
    or hard to undo waits for the human's approval, and asking is not approval (decision: relay-texts-v4-0-8)."""
    LINE = ('Within your task, technical choices are yours to settle: use the notes, a quick reversible test or advice '
            'from {partners}. Destructive, outward-facing or hard-to-undo actions wait for the human\'s approval.')

    def partners(self, topo, role):
        return ' or '.join(f'the {p}' for p in topo.partners(role))

    def test_every_brief_holds_the_line_once_with_its_own_partners_on_a_line_of_its_own(self):
        for shape, role in every_role():
            topo = h.topology.get(shape)
            for options in ({}, {'sandboxed': frozenset({role})}):
                _, text = brief(shape, role, **options)
                line = self.LINE.format(partners=self.partners(topo, role))
                with self.subTest(shape=shape, role=role, **options):
                    self.assertEqual(text.split('\n').count(line), 1)
                    self.assertNotIn('{', text)
                    self.assertNotIn("('", text)          # a tuple printed as it is
                    self.assertLessEqual(len(text.split()), SANDBOXED_WORDS if options else BRIEF_WORDS)

    def test_every_roles_first_file_has_the_choices_section(self):
        for shape, role in every_role():
            topo = h.topology.get(shape)
            text = h.controls.files(topo)[f'{role}/1-who-you-are.md']
            usable = {w.name for w in h.registry.usable(topo, role)}
            with self.subTest(shape=shape, role=role):
                self.assertEqual(text.count('## Choices'), 1)
                self.assertLess(text.index('## The human'), text.index('## Choices'))
                self.assertIn(f'a second view from {self.partners(topo, role)} through the relay', text)
                self.assertIn('asking is not approval', text)
                self.assertNotIn('{', text)
                self.assertLessEqual(set(re.findall(r'PAIR-([A-Z]+)', text)), usable)
                if role == topo.top:
                    self.assertIn('If the whole job needs the human before it can go on, use PAIR-STUCK.', text)
                else:
                    lead = topo.lead(role)
                    self.assertIn(f'If you are blocked, ask the {lead} for help with PAIR-REQUEST {lead}.', text)
                    self.assertNotIn('PAIR-STUCK', text)
                    self.assertIn(lead, topo.partners(role))


class TextsForV404(unittest.TestCase):
    """Release v4.0.4: the brief says what a delivery holds and how to mention a word (U1), keeps PAIR-WAIT for the
    agent's own job (U2) and tells a worker what plain text does (U3); the reference files say what the program does
    (decision: relay-texts-v4-0-4)."""
    U1 = ('Each relay message starts with a sender bracket. A delivery can end with an action hint. When the human types '
          'to you, your answer stays with them. To share a part, use PAIR-FYI {partner}. In prose, put control words in '
          'backticks.')
    U2 = 'Use PAIR-WAIT only for a job you started. Plan a check-in, avoid kill timeouts and make sure failures reach you.'
    U3 = 'Plain text can answer the request that started your turn, even above PAIR-NOTHING.'

    def test_every_brief_has_u1_and_u2_once_and_every_sandbox_combination_fits(self):
        import itertools
        for shape, role in every_role():
            topo = h.topology.get(shape)
            for size in range(len(topo.order) + 1):
                for sandboxed in itertools.combinations(topo.order, size):
                    _, text = brief(shape, role, sandboxed=frozenset(sandboxed))
                    flat = ' '.join(text.split())
                    with self.subTest(shape=shape, role=role, sandboxed=sandboxed):
                        self.assertEqual(flat.count(self.U1.format(partner=topo.partners(role)[0])), 1)
                        self.assertEqual(flat.count(self.U2), 1)
                        self.assertNotIn('ends with a line from the relay', flat)
                        self.assertLessEqual(len(text.split()), SANDBOXED_WORDS if sandboxed else BRIEF_WORDS)

    def test_a_worker_reads_u3_in_its_brief_its_files_and_its_reminder_and_no_promise_that_nothing_is_lost(self):
        for shape, role in every_role():
            topo = h.topology.get(shape)
            texts = [brief(shape, role)[1], h.controls.files(topo)[f'{role}/2-your-words.md'],
                     h.notes.reminder(topo, role, [41], '/c', small=True)]
            for text in texts:
                self.assertEqual(self.U3 in ' '.join(text.split()), role in topo.leaves, (shape, role))
                self.assertNotIn('ever lost', text)
                self.assertNotIn('put a remark above it', text)

    def test_the_helper_chain_starts_after_the_holder_and_the_top_reaches_the_human(self):
        for shape, role in every_role():
            topo = h.topology.get(shape)
            text = h.controls.files(topo)[f'{role}/1-who-you-are.md']
            chain = ' → '.join(topo.levels(role)[2:])
            self.assertIn(f'the relay asks you twice, then: {chain}.', text, (shape, role))
            if role == topo.top:
                self.assertIn('then: human.', text)
            self.assertNotIn(f'then: {role}', text)

    def test_file_four_says_what_comes_first_what_a_check_in_and_an_alarm_mean_and_how_to_resend(self):
        from wb_relay.protocol import unattended
        for shape, role in every_role():
            text = ' '.join(h.controls.files(h.topology.get(shape))[f'{role}/4-when-the-relay-writes-to-you.md'].split())
            with self.subTest(shape=shape, role=role):
                self.assertIn('Repairs, urgent messages and recovery notes can come first.', text)
                self.assertNotIn('in the order they were sent', text)
                self.assertIn('the relay sees no current activity for it', text)
                self.assertIn(f'answered {unattended.ALARM_WAKES} or more wakes with another wait, and no new report '
                              f'reached you for {int(unattended.ALARM_QUIET // 60)} minutes or more', text)
                self.assertIn('put PAIR-DRAFT D3 alone on the first line, then a line holding only ---, then the complete '
                              'corrected reply', text)
                self.assertIn('An ID alone cannot mark a draft resent', text)
                self.assertNotIn('Your fixed reply to that note resends it', text)

    def test_a_words_closing_note_reaches_only_the_roles_it_concerns(self):
        only = {'A reply on a plan is an update': lambda t, r: r == t.plan_holder,
                'A plan you handed off can be withdrawn': lambda t, r: r == t.planner,
                'A second plan while one is open needs your confirmation': lambda t, r: r == t.planner,
                'You can also accept one between two agents below you':
                    lambda t, r: any(t.children(c) for c in t.children(r)),
                'When the relay lists work still open': lambda t, r: r == t.top,
                'Requests given out under it stay open.': lambda t, r: True,
                'A reply on a closed request is a late report.': lambda t, r: True}
        for shape, role in every_role():
            topo = h.topology.get(shape)
            text = h.controls.files(topo)[f'{role}/2-your-words.md']
            for sentence, who in only.items():
                self.assertEqual(sentence in text, who(topo, role), (shape, role, sentence))

    def test_prose_names_every_partner_with_its_article_and_every_example_one_receiver(self):
        for shape, role in every_role():
            topo = h.topology.get(shape)
            members = h.topology.members(topo)
            files = h.controls.files(topo)
            words = files[f'{role}/2-your-words.md']
            partners = ' or '.join(f'the {p}' for p in topo.partners(role))
            self.assertIn(f'work or an answer you need from {partners};', words, (shape, role))
            self.assertIn(f'information for {partners};', words, (shape, role))
            self.assertNotRegex(words, r'(?:from|for|request|plan) (?:\d|' + '|'.join(topo.order) + r')\b')
            for name in ('2-your-words.md', '3-examples.md'):
                for wrong, example in re.findall(r'(Not like this[^\n]*\n)?```\n(.*?)\n```', files[f'{role}/{name}'], re.S):
                    if wrong or 'PAIR-PAUSE' in example:
                        continue
                    reading = h.grammar.read(example, topo, role, members)
                    with self.subTest(shape=shape, role=role, example=example):
                        self.assertEqual(reading.faults, [])
                        for part in reading.parts:
                            self.assertTrue(part.to is None or topo.linked(role, part.to))


def section(text, word):
    """One word's section of a 2-your-words.md, from its heading to the next."""
    return text.split(f'## PAIR-{word}\n', 1)[1].split('\n## ', 1)[0]


class TextsForV412(unittest.TestCase):
    """Release v4.1.2: each size of relay says what it is for, each role what it owes the others in it, and a worker
    can tell from its brief which move keeps its work open and which closes it. Texts only: no word, rule or route
    changes (decision: relay-sizes-and-purpose)."""
    PURPOSE = '## What this relay is for'
    WAITING = 'Plain text above it can reach the {lead} as progress.'
    MODELS = ('claude', 'codex', 'haiku', 'sonnet', 'opus', 'fable', 'gpt', 'opencode', '$', 'price', 'cost')

    def everything(self, shape):
        """Every text a member of this shape keeps: its brief and its reference files."""
        topo = h.topology.get(shape)
        return [brief(shape, role)[1] for role in topo.order] + list(h.controls.files(topo).values())

    def test_both_researchers_are_asked_for_an_independent_view(self):
        for shape in ('three', 'four'):
            text = h.controls.duty(h.topology.get(shape), 'researcher')
            self.assertTrue(text.startswith('Give the orchestrator your independent view.'), shape)
            self.assertIn('Anything the coder needs goes through the orchestrator.', text, shape)

    def test_the_auditor_may_split_for_size_and_is_never_told_to_check_every_step(self):
        text = h.controls.duty(h.topology.get('four'), 'auditor')
        self.assertIn('Split for size or dependencies.', text)
        for old in ('splitting only where', 'after every step', 'each step'):
            self.assertNotIn(old, text)

    def test_a_workers_brief_file_and_reminder_name_the_wait_for_a_job_still_running(self):
        for shape, role in every_role():
            topo = h.topology.get(shape)
            texts = [brief(shape, role)[1], h.controls.files(topo)[f'{role}/2-your-words.md'],
                     h.notes.reminder(topo, role, [41], '/c', small=True)]
            for text in texts:
                flat = ' '.join(text.split())
                with self.subTest(shape=shape, role=role):
                    self.assertEqual('Own job still running? Use PAIR-WAIT #41 instead.' in flat, role in topo.leaves)
                    self.assertNotIn('Progress: PAIR-FYI', flat)
                    if role in topo.leaves:
                        self.assertIn(f'News the {topo.lead(role)} needs before your result: PAIR-FYI '
                                      f'{topo.lead(role)} #41.', flat)

    def test_no_example_says_half_done(self):
        for shape in h.SHAPES:
            for text in self.everything(shape):
                self.assertNotIn('Half done', text, shape)
        words = h.controls.files(h.topology.get('pair'))['coder/2-your-words.md']
        self.assertIn('The input changed. The old count no longer applies.', words)
        self.assertIn('PAIR-FYI orchestrator #999\nThe input changed. The old count no longer applies.', words)

    def test_the_wait_example_stands_alone_and_only_a_member_with_nobody_under_it_hears_text_above_it_travels(self):
        for shape, role in every_role():
            topo = h.topology.get(shape)
            text = h.controls.files(topo)[f'{role}/3-examples.md']
            waits = re.findall(r'```\n(PAIR-WAIT #(\d+) 40m)\n```', text)
            with self.subTest(shape=shape, role=role):
                self.assertEqual(len(waits), 1, text)
                number = waits[0][1]
                self.assertIn(f'Suppose you hold #{number} and your own import is still running.', text)
                self.assertIn('For a quiet check-in, send the wait alone. Put any reason below it.', text)
                self.assertNotIn('The import is running.\nPAIR-WAIT', text)
                lead = topo.lead(role)
                self.assertEqual(lead is not None and self.WAITING.format(lead=lead) in text, role in topo.leaves)
                self.assertNotIn('can reach', text.replace(self.WAITING.format(lead=lead), '') if lead else text)
                if topo.children(role):   # its worked example gives #41 to someone else
                    self.assertNotEqual(number, '41')

    def test_the_fyi_help_points_to_a_request_and_only_the_planner_hears_about_its_plan(self):
        for shape, role in every_role():
            topo = h.topology.get(shape)
            fyi = ' '.join(section(h.controls.files(topo)[f'{role}/2-your-words.md'], 'FYI').split())
            with self.subTest(shape=shape, role=role):
                self.assertIn('Need separate work or an answer back? Use PAIR-REQUEST. For a correction to an open '
                              'item, use its number.', fyi)
                self.assertNotIn('nothing opens or closes', fyi.split('```')[0].split('Need separate')[1])
                planner = ('Give the whole plan with PAIR-HANDOFF. While it is open, send corrections on its number. '
                           'A confirmed replacement withdraws its open steps.')
                self.assertEqual(planner in fyi, role == topo.planner)

    def test_reply_and_wait_are_alternatives_and_a_wait_promises_no_silence(self):
        for shape, role in every_role():
            topo = h.topology.get(shape)
            words = h.controls.files(topo)[f'{role}/2-your-words.md']
            reply, wait = (' '.join(section(words, w).split()) for w in ('REPLY', 'WAIT'))
            with self.subTest(shape=shape, role=role):
                self.assertIn('Send the checked answer when the request is finished. If your own job for #41 is still '
                              'running, use PAIR-WAIT #41 40m instead, with the time it needs.', reply)
                self.assertIn('A reply on a closed request is a late report.', reply)   # the exceptions stay
                self.assertIn('A wait by itself sends no progress message. It leaves the item you hold open and sets '
                              'your next check. New mail can arrive sooner.', wait)
                self.assertNotIn('nobody is told', wait)

    def test_no_pair_text_mentions_a_plan(self):
        for text in self.everything('pair'):
            # The pair has no plans: only the verb may appear, in its duty line, its purpose and "Plan a check-in".
            for verb in ('Plan a check-in', 'you plan it', 'orchestrator plans and judges'):
                text = text.replace(verb, '')
            found = re.findall(r'\bplans?\b', text, re.I)
            self.assertEqual(found, [], text[:80])

    def test_no_placeholder_is_left_unfilled_in_any_shape_or_the_test_tree(self):
        for shape in h.topology.TOPOLOGIES:
            topo = h.topology.get(shape)
            for role in topo.order:
                texts = [brief(shape, role)[1], h.notes.reminder(topo, role, [41], '/c', small=True)]
                texts += list(h.controls.files(topo).values())
                for text in texts:
                    with self.subTest(shape=shape, role=role):
                        self.assertNotIn('{', text)
                        self.assertNotIn('None', text)

    def test_each_shape_says_what_it_is_for_after_the_duty_and_the_test_tree_says_nothing(self):
        for shape in h.topology.STARTABLE:
            topo = h.topology.get(shape)
            files = h.controls.files(topo)
            parts = {}
            for role in topo.order:
                text = files[f'{role}/1-who-you-are.md']
                with self.subTest(shape=shape, role=role):
                    self.assertEqual(text.count(self.PURPOSE), 1)
                    self.assertLess(text.index(h.controls.duty(topo, role)), text.index(self.PURPOSE))
                    self.assertLess(text.index(self.PURPOSE), text.index('You can reach:'))
                    part = text.split(self.PURPOSE + '\n\n', 1)[1].split('\n\n', 1)[0]
                    parts[role] = part
                    for name in self.MODELS:
                        self.assertNotIn(name, part.lower())
            first = parts[topo.order[0]]
            self.assertTrue(all(part.startswith(first) for part in parts.values()), shape)  # the same for every role
            self.assertIn(first, files['README.md'], shape)
        tree = h.topology.get('lead-worker-checker')
        for text in h.controls.files(tree).values():
            self.assertNotIn(self.PURPOSE, text)
        self.assertEqual(h.controls.files(tree)['README.md'].count('\n\n'), 1)

    def test_the_plan_holder_under_the_orchestrator_hears_what_a_progress_message_costs(self):
        cost = ('A progress message can start another turn for the orchestrator. Group routine news with your result. '
                'Send a change of direction, a risk or an update someone asked for when it matters.')
        owes = 'If someone still owes you work, check whether they have an open request before asking again.'
        for shape, role in every_role():
            text = ' '.join(h.controls.files(h.topology.get(shape))[f'{role}/1-who-you-are.md'].split())
            holder = (shape, role) in (('three', 'coder'), ('four', 'auditor'))
            with self.subTest(shape=shape, role=role):
                self.assertEqual(cost in text, holder)
                self.assertEqual(owes in text, (shape, role) == ('four', 'auditor'))

    def test_the_researcher_is_asked_something_to_weigh_everywhere_it_is_shown(self):
        for shape in ('three', 'four'):
            topo = h.topology.get(shape)
            files = h.controls.files(topo)
            for text in (brief(shape, 'orchestrator')[1], brief(shape, 'researcher')[1],
                         files['researcher/3-examples.md'], files['orchestrator/3-examples.md']):
                flat = ' '.join(text.split())
                with self.subTest(shape=shape):
                    self.assertNotIn('rows in the sample', flat)
                    self.assertNotIn('1,204', flat)
                    self.assertTrue('Which import keeps duplicate rows? Check both.' in flat
                                    or 'Append kept both rows. Merge kept one.' in flat, flat[:120])
            self.assertIn('"Which import keeps duplicate rows? Check both."', brief(shape, 'researcher')[1])
            self.assertNotIn('with a step under it', brief(shape, 'researcher')[1])
            # The timed example asks for no import run from whoever is the orchestrator's first child.
            self.assertNotIn('Run the full import', files['orchestrator/2-your-words.md'])

    def test_the_test_tree_of_three_roles_still_renders_every_file(self):
        tree = h.topology.get('lead-worker-checker')
        files = h.controls.files(tree)
        self.assertEqual(set(files), {'README.md'} | {f'{r}/{n}' for r in tree.order for n in h.controls.FILES})


if __name__ == '__main__':
    unittest.main(verbosity=2)
