"""Revision 7 of version 4's rules (decision: rules-revision-7), for the pair, the three and the four.

An ordinary question waits ten minutes; one settled after that still counts as unanswered; a relay that ends names each
question never answered in the human's notes, once; a member being typed ordinary mail hears, in one past-tense
sentence, that its own mail has waited more than five minutes behind one running turn; and a header written wrong,
where a part can start, holds the reply instead of passing as prose. Older revisions keep their behaviour (the saved
samples in test_revisions.py)."""
import json
from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parent))
import protocol_harness as h  # noqa: E402

h.stage_or_rerun()
from wb_relay.protocol import Relay, footer, grammar, ledger, mail, questions, state_io, topology  # noqa: E402

SHAPES = ('pair', 'three', 'four')
ASKED = 'Should archived rows count as well?'
NEVER = f'Question #1, never answered: {ASKED}'


def asking(shape, rules=None):
    """The top gives its first child a request; the child asks an ordinary question and waits on the request. Returns
    (team, top, worker, request number); every turn has ended."""
    team = h.Team(shape, rules=rules)
    top = team.topo.top
    worker = team.topo.children(top)[0]
    team.got(top)
    team.say(top, f'PAIR-REQUEST {worker}\nRun the export. MARK-Q\n---\nPAIR-WAIT #1 240m')
    number = team.item('MARK-Q').number
    team.got(worker)
    team.say(worker, f'PAIR-ASK\n{ASKED}\n---\nPAIR-WAIT #{number} 240m\nThe export runs.')
    return team, top, worker, number


def notice(team, role):
    return next((m.body for m in team.state.messages.values() if m.to == role and m.question is not None), None)


def lines(state, ended=False):
    return [(key, role, text) for key, role, text in ledger.owed_notes(state, ended)]


class TenMinutes(unittest.TestCase):
    def test_it_times_out_at_ten_minutes_and_not_a_second_before(self):
        for shape in SHAPES:
            with self.subTest(shape):
                team, top, worker, number = asking(shape)
                team.later(9, busy={})
                team.later(59 / 60, busy={})
                self.assertEqual(team.state.questions[1].state, 'open')
                team.later(1 / 60, busy={})
                self.assertEqual(team.state.questions[1].state, 'expired')
                self.assertIn('had no answer after 10 minutes', notice(team, worker))

    def test_a_pause_and_a_reopening_do_not_count(self):
        for shape in SHAPES:
            for revived in (True, False):
                with self.subTest((shape, revived)):
                    team, top, worker, number = asking(shape)
                    for _ in range(4):
                        team.later(1, busy={})                  # a checkpoint each minute: the last at four
                    team.relay.pause('lunch', team.now, {})
                    team.later(60, busy={})
                    team.relay.resume(team.now)
                    team.later(2, busy={})
                    team.later(0.1, busy={})
                    team.now += 3600                            # the process was down
                    data = json.loads(json.dumps(state_io.dump(team.relay.state)))
                    relay = Relay.restore(data, team.relay.folder)
                    team.relay, team.state = relay, relay.state
                    relay.reopened(team.now, revived)
                    if revived:
                        relay.pause('closed', team.now, {})
                        relay.resume(team.now)
                    waited = questions.waited(team.state.questions[1], team.now)
                    self.assertTrue(360 <= waited <= 366, waited)
                    team.later((600 - waited - 1) / 60, busy={})
                    self.assertEqual(team.state.questions[1].state, 'open')
                    team.later(2 / 60, busy={})
                    self.assertEqual(team.state.questions[1].state, 'expired')

    def test_a_blocking_question_never_times_out_into_a_guess(self):
        for shape in SHAPES:
            with self.subTest(shape):
                team = h.Team(shape)
                team.got(team.topo.top)
                team.say(team.topo.top, 'PAIR-STUCK\nThe key is missing.')
                team.later(120, busy={})
                self.assertEqual((team.state.questions[1].state, team.state.questions[1].limit), ('open', None))

    def test_a_fresh_top_has_its_second_check_in_with_the_timeout_and_stops_at_fifteen(self):
        """The ladder runs before the clock: a top that asked and then did nothing is checked on at five minutes and
        again at ten, as the question times out; with still nothing done the relay stops at fifteen."""
        for shape in SHAPES:
            with self.subTest(shape):
                team = h.Team(shape)
                top = team.topo.top
                team.got(top)
                team.say(top, f'PAIR-ASK\n{ASKED}')
                seen = []
                for minute in range(1, 17):
                    out = team.later(1, busy={})
                    seen += [(minute, o.what) for o in out if o.what in ('check-in', 'timed out', 'stopped')]
                    if team.state.life != 'running':
                        break
                    if team.got(top):
                        team.say(top, 'PAIR-NOTHING')
                start = seen[0][0] - 5                          # the first tick opens the incident
                self.assertEqual([(m - start, what) for m, what in seen],
                                 [(5, 'check-in'), (10 - start, 'timed out'), (10, 'check-in'), (15, 'stopped')]
                                 if start else [(5, 'check-in'), (10, 'check-in'), (10, 'timed out'), (15, 'stopped')])
                self.assertEqual((team.state.life, team.state.end_reason), ('stopped', 'stuck'))
                self.assertEqual([text for key, _, text in lines(team.state) if key == 'Q1:never answered'], [NEVER])

    def test_a_last_rung_due_as_the_question_expires_stops_the_relay_and_the_question_is_still_told(self):
        for shape in SHAPES:
            with self.subTest(shape):
                team = h.Team(shape)
                top = team.topo.top
                team.got(top)
                team.say(top, 'PAIR-NOTHING')
                team.later(0, busy={})                          # the incident opens now
                team.later(5, busy={})                          # first check-in
                team.got(top)
                team.say(top, f'PAIR-ASK\n{ASKED}')             # ten minutes from the last rung
                team.later(5, busy={})                          # second check-in
                team.got(top)
                team.say(top, 'PAIR-NOTHING')
                out = team.later(5, busy={})
                self.assertIn('stopped', [o.what for o in out])
                self.assertNotIn('timed out', [o.what for o in out])
                self.assertEqual(team.state.questions[1].state, 'open')
                self.assertEqual(ledger.record(team.state)[0]['outcome'], 'left open at the end')
                self.assertEqual([text for key, _, text in lines(team.state) if key == 'Q1:never answered'], [NEVER])


class StillUnanswered(unittest.TestCase):
    def row(self, team):
        return ledger.record(team.state)[0]

    def test_settled_after_its_time_it_stays_unanswered_and_settled_before_it_does_not(self):
        for shape in SHAPES:
            for minutes, flagged in ((11, True), (1, False)):
                with self.subTest((shape, minutes)):
                    team, top, worker, number = asking(shape)
                    team.later(minutes, busy={})
                    team.relay.turn_ended(worker, 'PAIR-NOTE Q1\nI counted them.', team.now, origin='auto')
                    row = self.row(team)
                    self.assertEqual((row['outcome'], row.get('unanswered', False), row['reason']),
                                     ('settled by its asker', flagged, 'I counted them.'))

    def test_a_late_answer_before_the_settlement_wins(self):
        for shape in SHAPES:
            with self.subTest(shape):
                team, top, worker, number = asking(shape)
                team.later(11, busy={})
                team.relay.answer('Count them.', team.now, question=1)
                self.assertEqual(self.row(team)['outcome'], 'answered')
                self.assertNotIn('unanswered', self.row(team))

    def test_after_the_settlement_a_numbered_answer_is_refused(self):
        for shape in SHAPES:
            with self.subTest(shape):
                team, top, worker, number = asking(shape)
                team.later(11, busy={})
                team.relay.turn_ended(worker, 'PAIR-NOTE Q1\nI counted them.', team.now, origin='auto')
                out = team.relay.answer('Count them.', team.now, question=1)
                self.assertEqual(out[0].what, 'refused')
                self.assertEqual(self.row(team)['outcome'], 'settled by its asker')

    def test_an_older_relay_records_no_such_thing(self):
        for shape in SHAPES:
            with self.subTest(shape):
                team, top, worker, number = asking(shape, rules=6)
                team.later(16, busy={})
                team.relay.turn_ended(worker, 'PAIR-NOTE Q1\nI counted them.', team.now, origin='auto')
                self.assertNotIn('unanswered', self.row(team))


class ToldAtTheEnd(unittest.TestCase):
    def ends(self):
        """(name, the call that ends a relay) for each way the protocol itself knows."""
        def by_hand(team):
            team.relay.finish(team.now)

        def done(team):                             # with work open the top is told, and says it again: partial
            for _ in range(3):
                team.got(team.topo.top)
                team.say(team.topo.top, 'PAIR-DONE\nAll checked.')
                if team.state.life == 'stopped':
                    return

        def stuck(team):
            mail.stop(team.state, 'stuck', team.now)
        return (('by hand', by_hand), ('done', done), ('stuck', stuck))

    def test_each_open_or_timed_out_question_is_named_once(self):
        for shape in SHAPES:
            for name, end in self.ends():
                for asked, late in ((1, False), (2, True)):
                    with self.subTest((shape, name, asked, late)):
                        team, top, worker, number = asking(shape)
                        if late:
                            team.later(11, busy={})
                        if asked == 2:
                            team.relay.turn_ended(worker, 'PAIR-ASK\nAnd the deleted ones?', team.now, origin='auto')
                        self.assertEqual(lines(team.state), [])   # nothing is owed while it runs
                        end(team)
                        self.assertEqual(team.state.life, 'stopped')
                        found = [key for key, _, _ in lines(team.state)]
                        self.assertEqual(found, [f'Q{n}:never answered' for n in range(1, asked + 1)])
                        self.assertEqual(lines(team.state)[0], ('Q1:never answered', worker, NEVER))

    def test_an_answered_or_settled_question_is_not_named_and_an_older_relay_names_none(self):
        for shape in SHAPES:
            with self.subTest(shape):
                team, top, worker, number = asking(shape)
                team.relay.answer('Yes.', team.now, question=1)
                team.relay.finish(team.now)
                self.assertEqual(lines(team.state), [])
                team, top, worker, number = asking(shape, rules=6)
                team.relay.finish(team.now)
                self.assertEqual(lines(team.state, ended=True), [])

    def test_a_blocking_question_of_a_relay_stopped_as_stuck_is_not_named_twice(self):
        for shape in SHAPES:
            with self.subTest(shape):
                team = h.Team(shape)
                team.got(team.topo.top)
                team.say(team.topo.top, 'PAIR-STUCK\nThe key is missing.')
                mail.stop(team.state, 'stuck', team.now)
                self.assertEqual([key for key, _, _ in lines(team.state)], ['Q1:never answered'])


class SendersHint(unittest.TestCase):
    """The top has mail waiting behind its worker's running turn, and is typed something else: the human's answer."""

    def waiting(self, shape, rules=None):
        team = h.Team(shape, rules=rules)
        top = team.topo.top
        worker = team.topo.children(top)[0]
        team.got(top)
        team.say(top, f'PAIR-REQUEST {worker}\nRun the export. MARK-Q\n---\nPAIR-WAIT #1 240m')
        number = team.item('MARK-Q').number
        team.got(worker)                                        # its long turn starts at time 0
        team.relay.turn_ended(top, f'PAIR-ASK\n{ASKED}', team.now, origin='auto')
        return team, top, worker, number

    def note(self, team, top, worker, number, at, extra=''):
        team.now = at
        team.relay.turn_ended(top, f'PAIR-FYI {worker} #{number}{extra}\nUse the March file, note {at}.', at,
                              origin='auto')

    def typed(self, team, top, behind, at):
        team.now = at
        team.relay.answer('Yes, count them.', at, question=1)
        return team.relay.next_delivery(top, at, False, behind).text

    def test_past_five_minutes_one_sentence_says_how_many_and_how_long(self):
        for shape in SHAPES:
            with self.subTest(shape):
                team, top, worker, number = self.waiting(shape)
                for at in (60, 120, 180):
                    self.note(team, top, worker, number, at)
                text = self.typed(team, top, {worker: 0.0}, 60 + 12 * 60)
                said = (f' Three of your messages were still queued for the {worker} when this was prepared. '
                        'The oldest had waited 12 minutes.')
                self.assertTrue(text.endswith("Use the human's answer to continue." + said), text[-260:])
                self.assertEqual(text.count('still queued'), 1)
                self.assertEqual([m.state for m in team.state.messages.values() if m.to == worker and m.sender == top
                                  and m.kind == 'fyi'], ['queued'] * 3)

    def test_one_message_reads_as_one_and_five_minutes_is_not_yet_long(self):
        for shape in SHAPES:
            for waited, said in ((300, ''), (301, ' One of your messages was still queued for the {} when this was '
                                                'prepared. It had waited 5 minutes.')):
                with self.subTest((shape, waited)):
                    team, top, worker, number = self.waiting(shape)
                    self.note(team, top, worker, number, 60)
                    text = self.typed(team, top, {worker: 0.0}, 60 + waited)
                    self.assertTrue(text.endswith("Use the human's answer to continue." + said.format(worker)), text[-260:])

    def test_the_wait_counts_from_the_start_of_the_turn_the_runtime_is_certain_of(self):
        for shape in SHAPES:
            with self.subTest(shape):
                team, top, worker, number = self.waiting(shape)
                self.note(team, top, worker, number, 60)
                self.assertNotIn('still queued', self.typed(team, top, {worker: 900.0}, 1000))

    def test_no_certain_turn_no_urgent_mail_no_older_relay_no_hint(self):
        for shape in SHAPES:
            for behind, urgent, rules in (({}, '', None), (None, '', None), ('worker', ' now', None), ('worker', '', 6)):
                with self.subTest((shape, behind, urgent, rules)):
                    team, top, worker, number = self.waiting(shape, rules=rules)
                    if urgent:
                        team.now = 60
                        team.relay.turn_ended(top, f'PAIR-NOW {worker}\nStop using the April file.', 60, origin='auto')
                    else:
                        self.note(team, top, worker, number, 60)
                    found = {worker: 0.0} if behind == 'worker' else behind
                    self.assertNotIn('still queued', self.typed(team, top, found, 1000))

    def test_closed_work_and_a_later_remark_are_not_counted_and_a_bare_notice_carries_nothing(self):
        for shape in SHAPES:
            with self.subTest(shape):
                team, top, worker, number = self.waiting(shape)
                team.now = 60
                team.relay.turn_ended(top, f'PAIR-REQUEST {worker}\nAnd the log. MARK-LATER', 60, origin='auto')
                later = team.item('MARK-LATER').number
                team.relay.turn_ended(top, f'PAIR-CANCEL #{later}', 90, origin='auto')
                sent = [m for m in team.state.messages.values() if m.sender == top and m.to == worker
                        and m.state == 'queued' and m.kind != 'cancel']
                self.assertNotIn('still queued', self.typed(team, top, {worker: 0.0}, 1000) if not sent else '')
                batch = [mail.queue(team.state, top, 'relay', 'notice', 'A note.', 1000)]
                self.assertEqual(footer.still_queued(team.state, top, batch, {worker: 0.0}, 1000), '')

    def test_it_adds_no_message_and_changes_nothing_saved_but_the_delivery(self):
        for shape in SHAPES:
            with self.subTest(shape):
                told = []
                for behind in ({}, 'worker'):
                    team, top, worker, number = self.waiting(shape)
                    self.note(team, top, worker, number, 60)
                    self.typed(team, top, {worker: 0.0} if behind else {}, 1000)
                    data = state_io.dump(team.state)
                    for delivery in data['deliveries']:
                        delivery.pop('text', None) if isinstance(delivery, dict) else None
                    told.append(json.dumps(data, sort_keys=True).replace(' One of your messages was still queued for the '
                                f'{worker} when this was prepared. It had waited 15 minutes.', ''))
                self.assertEqual(told[0], told[1])


def sent(team, sender=None):
    """(kind, to, body) of every message the members wrote, oldest first."""
    return [(m.kind, m.to, m.body) for m in sorted(team.state.messages.values(), key=lambda m: m.id)
            if m.sender in team.state.members and (sender is None or m.sender == sender)]


def held(team, role):
    return [d for d in team.state.drafts.values() if d.role == role and d.state == 'open']


def repair(team, role):
    return next(m.body for m in reversed(sorted(team.state.messages.values(), key=lambda m: m.id))
                if m.to == role and m.kind == 'repair')


def requested(shape, rules=None):
    """The top has given its first child a request, which the child is working on: (team, top, child, number)."""
    team = h.Team(shape, rules=rules)
    top = team.topo.top
    child = team.topo.children(top)[0]
    team.got(top)
    team.say(top, f'PAIR-REQUEST {child}\nRun the export. MARK-Q\n---\nPAIR-WAIT #1 240m')
    team.got(child)
    return team, top, child, team.item('MARK-Q').number


def planned(shape, rules=None):
    """The planner has handed the plan holder a plan it is working on: (team, planner, holder, number)."""
    team = h.Team(shape, rules=rules)
    top, holder = team.topo.top, team.topo.plan_holder
    team.got(top)
    team.say(top, 'PAIR-HANDOFF\nBuild the loader. MARK-P\n---\nPAIR-WAIT #1 240m')
    team.got(holder)
    return team, top, holder, team.item('MARK-P').number


# What real relays wrote and lost, and what else reads the same way.
WRONG = ('PAIR-FYI #2', 'PAIR-ASK orchestrator #18', 'PAIR-NOTE him', 'PAIR-DONE all', 'PAIR-NOW coder please',
         'PAIR-FYI coder #3 please check', 'PAIR-FYI coder please check the log again now', 'PAIR-HANDOFF #12',
         'PAIR-NOTE for orchestrator', 'PAIR-NOTHING more today')
PROSE = ('PAIR-FYI is the word for that.', 'PAIR-NOTE is about the whole run.', 'The word PAIR-FYI #2 is wrong.',
         '> PAIR-FYI #2', '`PAIR-FYI #2`', '    PAIR-FYI #2', '```\nPAIR-FYI #2\n```', 'pair-fyi #2', 'PAIR-FYIs matter')


class HeaderWrittenWrong(unittest.TestCase):
    def codes(self, text, shape='four', author='coder', rules=7):
        shaped = topology.get(shape)
        return [f.code for f in grammar.read(text, shaped, author, topology.members(shaped), rules).faults]

    def test_it_is_a_fault_first_and_after_a_separator_in_every_shape(self):
        for shape in SHAPES:
            for line in WRONG:
                for text in (f'{line}\nThe count is forty.', f'PAIR-NOTE\nAll read.\n---\n{line}\nThe count is forty.',
                             f'Here is where I am.\n\n***\n\n{line}', f'PAIR-NOTHING\n{line}'):
                    with self.subTest((shape, text)):
                        self.assertTrue({'header-rest', 'missing-receiver', 'unknown-receiver'} & set(self.codes(text, shape)))

    def test_prose_quotes_and_an_older_relay_are_as_before(self):
        for shape in SHAPES:
            for line in PROSE:
                with self.subTest((shape, line)):
                    self.assertNotIn('header-rest', self.codes(f'PAIR-NOTE\nRead.\n---\n{line}\nMore.', shape))
            for rules in (1, 2, 3, 4, 5, 6):
                for line in WRONG[:3]:
                    with self.subTest((shape, rules, line)):
                        self.assertNotIn('header-rest', self.codes(f'{line}\nThe count is forty.', shape, rules=rules))
            with self.subTest((shape, 'no separator: the text of the part above it, as ever')):
                reading = grammar.read('PAIR-NOTE\nRead.\nPAIR-FYI #2', topology.get(shape), 'coder', {}, 7)
                self.assertEqual((reading.faults, reading.parts[0].body), ([], 'Read.\nPAIR-FYI #2'))

    def test_nothing_goes_out_to_the_wrong_reader_and_the_corrected_reply_goes_once(self):
        for shape in SHAPES:
            with self.subTest(shape):
                team, top, child, number = requested(shape)
                team.say(child, f'PAIR-REPLY #{number}\nForty rows.\n---\nPAIR-NOTE orchestrator\nOnly for them. MARK-X')
                self.assertEqual(sent(team, child), [])
                self.assertEqual(len(held(team, child)), 1)
                self.assertIn('PAIR-NOTE has words after it', repair(team, child))
                team.got(child)
                team.say(child, f'PAIR-DRAFT {held(team, child)[0].id}\n---\nPAIR-REPLY #{number}\nForty rows.\n---\n'
                                'PAIR-NOTE\nOnly for you. MARK-X')
                self.assertEqual(sent(team, child), [('reply', top, 'Forty rows.')])
                self.assertEqual(held(team, child), [])

    def test_the_note_gives_the_form_to_send(self):
        for shape in SHAPES:
            with self.subTest(shape):
                team, top, child, number = requested(shape)
                team.say(child, f'PAIR-FYI #{number}\nHalf done.\n---\nPAIR-WAIT #{number} 40m')
                self.assertEqual(sent(team, child), [])
                self.assertIn(f'Send it as PAIR-FYI {top} #{number} alone on its line', repair(team, child))
                team, top, child, number = requested(shape)
                team.say(child, 'PAIR-ASK orchestrator #18\nWhich file?')
                note = repair(team, child)
                self.assertIn('To ask the human, put PAIR-ASK alone', note)
                self.assertIn('PAIR-REQUEST orchestrator', note)
                self.assertEqual(team.state.questions, {})

    def test_the_member_it_goes_to_anyway_may_be_named_on_a_reply(self):
        for shape in SHAPES:
            for named in ('{}', 'to the {}', '{} #{n}', '#{n} {}', 'the {} #{n}'):
                with self.subTest((shape, named)):
                    team, top, child, number = requested(shape)
                    header = 'PAIR-REPLY ' + named.format(top, n=number)
                    team.say(child, f'{header}\nForty rows.')
                    self.assertEqual((sent(team, child), held(team, child)), ([('reply', top, 'Forty rows.')], []))
            with self.subTest((shape, 'pane name, with the body after a colon')):
                team, top, child, number = requested(shape)
                team.say(child, f'PAIR-REPLY {team.state.members[top]}: forty rows')
                self.assertEqual(sent(team, child), [('reply', top, 'forty rows')])

    def test_the_member_it_goes_to_anyway_may_be_named_on_a_handoff_and_its_result(self):
        for shape in ('three', 'four'):
            with self.subTest(shape):
                team = h.Team(shape)
                top, holder = team.topo.top, team.topo.plan_holder
                team.got(top)
                team.say(top, f'PAIR-HANDOFF {holder}\nBuild the loader. MARK-P')
                self.assertEqual(sent(team, top), [('plan', holder, 'Build the loader. MARK-P')])
                number = team.item('MARK-P').number
                team.got(holder)
                team.say(holder, f'PAIR-RESULT {top} #{number}\nBuilt and checked.')
                self.assertEqual(sent(team, holder), [('result', top, 'Built and checked.')])

    def test_another_member_named_is_a_fault_and_nothing_moves(self):
        for shape in SHAPES:
            with self.subTest((shape, 'reply')):
                team, top, child, number = requested(shape)
                team.say(child, f'PAIR-REPLY {child} #{number}\nForty rows.')
                self.assertEqual(sent(team, child), [])
                self.assertIn(f'PAIR-REPLY names the {child}, and it goes to the {top}', repair(team, child))
                self.assertIn(f'Send it as PAIR-REPLY #{number} alone', repair(team, child))
        for shape in ('three', 'four'):
            with self.subTest((shape, 'handoff')):
                team = h.Team(shape)
                top = team.topo.top
                team.got(top)
                team.say(top, 'PAIR-HANDOFF researcher\nBuild the loader.')
                self.assertEqual(sent(team, top), [])
                self.assertIn('PAIR-HANDOFF names the researcher', repair(team, top))
                team.got(top)
                team.say(top, 'PAIR-RESULT orchestrator\nBuilt.')       # no plan held, and not the top's word
                self.assertEqual(sent(team, top), [])

    def test_a_name_never_chooses_an_item(self):
        for shape in SHAPES:
            for header in ('PAIR-REPLY {}', 'PAIR-REPLY {} #999'):
                with self.subTest((shape, header)):
                    team, top, child, number = requested(shape)
                    team.relay.turn_ended(top, f'PAIR-REQUEST {child}\nAnd the log. MARK-2', team.now, origin='auto')
                    team.say(child, 'PAIR-NOTHING')
                    team.relay.turn_ended(child, header.format(top) + '\nForty rows.', team.now, origin='auto')
                    self.assertEqual([k for k, _, _ in sent(team, child)], [])

    def test_a_confirmation_says_that_no_part_went_out(self):
        for shape in ('three', 'four'):
            for rules in (6, 7):
                with self.subTest((shape, rules)):
                    team, top, holder, number = planned(shape, rules=rules)
                    team.relay.turn_ended(top, 'PAIR-HANDOFF\nAnother plan.\n---\nPAIR-NOTE\nMARK-N', team.now,
                                          origin='auto')
                    note = next(m.body for m in team.state.messages.values() if m.kind == 'confirm-handoff')
                    self.assertEqual('No part of that reply was sent: repeat every part you still want.' in note, rules == 7)
                    self.assertNotIn('MARK-N', json.dumps([n[3] for n in team.state.notes]))

    def test_in_a_turn_the_human_started_nothing_is_held_and_the_strip_names_no_words(self):
        for shape in SHAPES:
            with self.subTest(shape):
                team, top, child, number = requested(shape)
                out = team.relay.turn_ended(top, 'PAIR-FYI #2\nSecret words.', team.now, origin='you')
                self.assertEqual(held(team, top), [])
                said = ' '.join(o.detail for o in out)
                self.assertIn('its parts for the team were not valid', said)
                self.assertNotIn('Secret', said)


if __name__ == '__main__':
    unittest.main(verbosity=2)
