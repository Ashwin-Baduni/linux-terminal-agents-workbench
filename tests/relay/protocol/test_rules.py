#!/usr/bin/env python3
"""The rules of version 4 that hold for every topology, driven by hand with a fake clock: no guessed receiver, no
forwarding by length, no implicit replacement, dispatch, settlement, recovery and D4; and the package's own shape:
pure modules within their size. Run: tests/run.py protocol, or this file directly."""
import ast
import json
import re
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import protocol_harness as h  # noqa: E402

h.stage_or_rerun()
from wb_relay.protocol import footer  # noqa: E402
# (shape, lead, leaf): one link with a lead that hands work to a leaf, in every topology.
EDGES = (('pair', 'orchestrator', 'coder'), ('four', 'auditor', 'coder'), ('lead-worker-checker', 'checker', 'worker'))
WORDS_100 = ' '.join(f'word{n}' for n in range(100))


def team_at(shape, lead, leaf, rules=None):
    """A team whose lead has just given the leaf one request (MARK-R) and the leaf has it."""
    team = h.Team(shape, rules=rules)
    team.say(lead, f'PAIR-REQUEST {leaf}\nRun the export. MARK-R')
    team.got(leaf)
    return team


class Receivers(unittest.TestCase):
    def test_an_unknown_pane_name_sends_nothing_anywhere(self):
        names = {'orchestrator': 'Agent 5', 'researcher': 'Agent 6', 'auditor': 'Agent 7', 'coder': 'Agent 8'}
        team = h.Team('four', names=names)
        team.got('orchestrator')
        outcomes = team.say('orchestrator', 'PAIR-REQUEST Agent 2\nCheck the sizes. MARK-G')
        self.assertTrue(team.held(outcomes))
        self.assertFalse([m for m in team.state.messages.values() if 'MARK-G' in m.body])


class Length(unittest.TestCase):
    def test_a_leads_text_with_no_header_is_never_forwarded_whatever_its_length(self):
        for shape, lead, leaf in EDGES:
            for size, text in (('short', 'Thanks, noted.'), ('long', WORDS_100), ('very long', WORDS_100 * 30)):
                team = team_at(shape, lead, leaf)
                team.say(leaf, 'Done. MARK-DONE')
                team.got(lead)
                before = len(team.state.messages)
                outcomes = team.say(lead, text)
                sent = [m for m in list(team.state.messages.values())[before:] if m.sender == lead]
                self.assertEqual(sent, [], (shape, size))
                self.assertEqual(outcomes[0].what, 'quiet', (shape, size))

    def test_the_twelve_word_threshold_changes_only_the_repair_prompt(self):
        for shape, lead, leaf in EDGES:
            seen = {}
            for count in (12, 13):
                team = team_at(shape, lead, leaf)
                team.say(leaf, 'Done. MARK-DONE')
                team.got(lead)
                before = len(team.state.messages)
                outcomes = team.say(lead, ' '.join(f'word{n}' for n in range(count)))
                state = team.state
                seen[count] = ([o.what for o in outcomes],
                               [(m.to, m.sender, m.kind) for m in list(state.messages.values())[before:]],
                               {i.number: i.state for i in state.items.values()},
                               {d.id: d.state for d in state.deliveries.values()},
                               {key: t.due for key, t in state.timers.items()}, state.life)
            self.assertEqual(seen[12][1], [], shape)                           # nothing for anyone
            self.assertEqual(seen[13][1], [(lead, 'relay', 'repair')], shape)  # only the prompt, to the author
            self.assertEqual(seen[12][:1] + seen[12][2:], seen[13][:1] + seen[13][2:], shape)

    def test_a_leafs_text_above_a_wait_goes_as_progress_whatever_its_length(self):
        for shape, lead, leaf in EDGES:
            kinds = set()
            for text in ('Half done.', WORDS_100 * 10):
                team = team_at(shape, lead, leaf)
                team.say(leaf, f'{text}\nPAIR-WAIT 20m')
                kinds |= {(m.kind, m.what) for m in team.state.messages.values() if m.sender == leaf}
            self.assertEqual(len(kinds), 1, (shape, kinds))
            self.assertTrue(next(iter(kinds))[1].startswith('progress on'), kinds)


class Replacement(unittest.TestCase):
    def test_two_requests_on_one_link_are_two_items_and_both_arrive(self):
        for shape, lead, leaf in EDGES:
            team = h.Team(shape)
            team.say(lead, f'PAIR-REQUEST {leaf}\nJob one. MARK-1\n---\nPAIR-REQUEST {leaf}\nJob two. MARK-2')
            first = team.got(leaf)
            self.assertIn('MARK-1', first)
            self.assertNotIn('MARK-2', first)  # one reply-expecting message per delivery
            team.say(leaf, 'Job one done.')
            self.assertIn('MARK-2', team.got(leaf))
            self.assertEqual([i.state for i in (team.item('MARK-1'), team.item('MARK-2'))], ['answered', 'open'])

    def test_a_new_plan_over_an_open_one_needs_its_planners_confirmation(self):
        for shape in ('four', 'lead-worker-checker'):
            team = h.Team(shape)
            planner, holder = team.topo.planner, team.topo.plan_holder
            team.say(planner, 'PAIR-HANDOFF\nPlan one: build it. MARK-P1')
            outcomes = team.say(planner, 'PAIR-HANDOFF\nPlan two: build it again. MARK-P2')
            self.assertEqual((outcomes[0].what, team.item('MARK-P1').state), ('held', 'open'))
            self.assertIn('before PAIR-HANDOFF', team.got(planner))
            team.say(planner, 'PAIR-HANDOFF\nPlan two: build it again. MARK-P2')
            self.assertEqual((team.item('MARK-P1').state, team.item('MARK-P2').holder), ('superseded', holder))


class Dispatch(unittest.TestCase):
    def test_a_repair_goes_before_mail_already_waiting_in_one_batch(self):
        for shape, lead, leaf in EDGES:
            team = team_at(shape, lead, leaf)
            team.say(lead, f'PAIR-FYI {leaf}\nThe deadline is Friday. MARK-ORD')
            team.say(leaf, 'PAIR-FYI Agent 99\nDone. MARK-BAD')
            text = team.got(leaf)
            self.assertLess(text.index('your reply was held'), text.index('MARK-ORD'), shape)
            self.assertNotIn('MARK-BAD', text)

    def test_a_request_withdrawn_before_it_was_typed_is_never_typed(self):
        for shape, lead, leaf in EDGES:
            team = team_at(shape, lead, leaf)
            team.say(lead, f'PAIR-REQUEST {leaf}\nStart B. MARK-B')
            team.say(lead, f"PAIR-CANCEL #{team.item('MARK-B').number}")
            team.say(leaf, 'Export done.')
            self.assertIsNone(team.got(leaf), shape)
            self.assertEqual(team.item('MARK-B').state, 'withdrawn')

    def test_a_batch_is_bounded(self):
        team = team_at('pair', 'orchestrator', 'coder')
        for n in range(10):
            team.say('orchestrator', f'PAIR-FYI coder\nNews {n}. MARK-N{n}')
        team.say('coder', 'PAIR-NOTHING')
        text = team.got('coder')
        self.assertEqual(len(re.findall(r'MARK-N\d', text)), 6)
        self.assertIn('4 more wait for you', text)


class Settlement(unittest.TestCase):
    def test_a_turn_settles_only_the_delivery_that_started_it(self):
        for shape, lead, leaf in EDGES:
            team = team_at(shape, lead, leaf)
            started = team.running.pop(leaf)
            team.relay.turn_failed(leaf, team.now, 'rate_limit', delivery=started.id, retry_at=team.now + 300)
            team.say(leaf, 'Back from my own errand.', origin='you')
            team.relay.compacted(leaf, team.now, mid_turn=False)
            team.got(leaf)
            team.say(leaf, 'Ready again, and here is some talk.')
            self.assertEqual(team.state.deliveries[started.id].state, 'interrupted', shape)
            self.assertEqual(team.item('MARK-R').state, 'open', shape)

    def test_after_the_humans_turn_the_interrupted_item_is_raised_with_the_next_mail(self):
        for shape, lead, leaf in EDGES:
            team = team_at(shape, lead, leaf)
            started = team.running.pop(leaf)
            team.relay.turn_failed(leaf, team.now, 'rate_limit', delivery=started.id, retry_at=team.now + 300)
            team.say(leaf, 'Plenty of disk.', origin='you')
            self.assertIsNone(team.got(leaf))  # alone, the note waits a quiet minute
            team.say(lead, f'PAIR-FYI {leaf}\nThe window opens at five. MARK-B')
            text = team.got(leaf)
            number = team.item('MARK-R').number
            self.assertIn(f'#{number} is still yours', text)
            self.assertIn('MARK-B', text)


class HumanTurns(unittest.TestCase):
    """The human typing to an agent starts the human's own turn: only parts the agent addresses on purpose, and the
    top's PAIR-DONE, leave it, and a relay turn it interrupts is never settled by it."""

    def test_the_tops_done_in_a_reply_to_the_human_ends_the_relay_and_the_rest_stays_private(self):
        for shape in h.SHAPES:
            team = h.Team(shape)
            top = team.topo.top
            team.got(top)
            team.running.pop(top)  # its turn runs with the task when the human types
            team.relay.human_typed(top, 'End the relay, I am rebooting. MARK-ASKED', team.now, {})
            outcomes = team.say(top, 'Ending it now. MARK-PRIVATE\n---\nPAIR-DONE\nWe stop for a reboot.', origin='you')
            self.assertIn('done', [o.what for o in outcomes], shape)
            self.assertEqual((team.state.life, team.state.end_reason), ('stopped', 'done'), shape)
            self.assertFalse([m for m in team.state.messages.values() if 'MARK-PRIVATE' in m.body], shape)

    def test_another_roles_done_on_a_human_turn_ends_nothing(self):
        for shape, lead, leaf in EDGES:
            team = team_at(shape, lead, leaf)
            team.running.pop(leaf)
            outcomes = team.say(leaf, 'Stopping. MARK-PRIVATE\n---\nPAIR-DONE', origin='you')
            private = next(o for o in outcomes if o.what == 'private')
            self.assertEqual(team.state.life, 'running', shape)
            self.assertIn('PAIR-DONE is the', private.detail)

    def test_a_relay_turn_the_human_interrupts_is_never_settled_by_the_humans_turn(self):
        for shape, lead, leaf in EDGES:
            team = team_at(shape, lead, leaf)
            started = team.running.pop(leaf)  # its turn runs with the request when the human types
            team.relay.human_typed(leaf, 'How much disk is free? MARK-ASKED', team.now, {})
            team.say(leaf, 'Plenty is free. MARK-PRIVATE', origin='you')
            self.assertEqual(team.state.deliveries[started.id].state, 'interrupted', shape)
            self.assertEqual(team.item('MARK-R').state, 'open', shape)
            team.later(2, busy={})
            text = team.got(leaf)  # the item is raised by number once the human's turn is over
            number = team.item('MARK-R').number
            self.assertIn(f'#{number} is still yours', text)
            self.assertIn('the human wrote to you', text)
            self.assertNotIn('MARK-PRIVATE', text)

    def test_a_typed_delivery_whose_turn_never_started_stays_uncertain_when_the_human_types(self):
        for shape, lead, leaf in EDGES:
            team = team_at(shape, lead, leaf)
            team.say(leaf, 'Done. MARK-DONE')
            typed = team.relay.next_delivery(lead, team.now)  # typed to the lead; no turn of its own started with it
            team.relay.human_typed(lead, 'Status? MARK-ASKED', team.now, {})
            team.say(lead, 'All fine. MARK-PRIVATE', origin='you')
            self.assertEqual(team.state.deliveries[typed.id].state, 'uncertain', shape)
            self.assertIsNone(team.relay.next_delivery(lead, team.now), shape)  # never typed again

    def test_a_private_turn_carrying_a_stale_delivery_id_settles_nothing(self):
        for shape, lead, leaf in EDGES:
            team = team_at(shape, lead, leaf)
            started = team.running.pop(leaf)
            team.relay.turn_ended(leaf, 'Here is the answer. MARK-PRIVATE', team.now, origin='you', delivery=started.id)
            self.assertNotEqual(team.state.deliveries[started.id].state, 'answered', shape)
            self.assertEqual(team.item('MARK-R').state, 'open', shape)
            self.assertFalse([m for m in team.state.messages.values() if 'MARK-PRIVATE' in m.body], shape)


def briefed(shape, task='Build the loader. MARK-TASK'):
    """(relay, {role: its running brief delivery}): every member has its brief and none has answered yet."""
    relay = h.Relay(shape, folder=f'{h.FOLDER}/v4/{shape}')
    relay.setup({role: f'brief for the {role}' for role in relay.topo.order}, task, 0.0)
    running = {}
    for role in relay.topo.order:
        running[role] = relay.next_delivery(role, 0.0)
        relay.delivery_started(running[role].id, 0.0)
    return relay, running


class Setup(unittest.TestCase):
    def test_an_ordinary_sentence_in_place_of_ready_is_not_ready(self):
        for shape in h.SHAPES:
            relay, running = briefed(shape)
            last = relay.topo.order[-1]
            for role in relay.topo.order[:-1]:
                relay.turn_ended(role, 'READY', 1.0, delivery=running[role].id)
            outcomes = relay.turn_ended(last, 'I have read the brief and will start on the loader now.', 1.0,
                                        delivery=running[last].id)
            self.assertEqual((relay.state.life, last in relay.state.ready), ('setup', False), shape)
            self.assertIn('not ready', [o.what for o in outcomes])
            self.assertFalse([m for m in relay.state.messages.values() if m.kind == 'task'], shape)
            again = relay.next_delivery(last, 2.0)  # asked for READY once more; that READY counts
            self.assertIn('Reply READY', again.text)
            relay.delivery_started(again.id, 2.0)
            relay.turn_ended(last, 'READY', 3.0, delivery=again.id)
            self.assertEqual(relay.state.life, 'running', shape)
            self.assertTrue([m for m in relay.state.messages.values() if m.kind == 'task'], shape)

    def test_ready_with_a_remark_after_it_is_ready(self):
        for shape in h.SHAPES:
            relay, running = briefed(shape)
            for role in relay.topo.order:
                relay.turn_ended(role, '**READY.** I have read the brief.', 1.0, delivery=running[role].id)
            self.assertEqual(relay.state.life, 'running', shape)

    def test_ready_alone_under_a_relay_header_is_ready(self):
        """A small model answered the brief with "PAIR-REPLY #41" then "READY" in a live trial, three times in a row:
        READY alone under one relay header joins. Anything more under the header is still not READY."""
        for shape in h.SHAPES:
            relay, running = briefed(shape)
            for role in relay.topo.order:
                relay.turn_ended(role, 'PAIR-REPLY #41\nREADY', 1.0, delivery=running[role].id)
            self.assertEqual(relay.state.life, 'running', shape)
            relay, running = briefed(shape)
            last = relay.topo.order[-1]
            outcomes = relay.turn_ended(last, 'PAIR-REPLY #41\nReady to start on the loader now.', 1.0,
                                        delivery=running[last].id)
            self.assertIn('not ready', [o.what for o in outcomes], shape)


class Closure(unittest.TestCase):
    def test_a_supplied_task_is_item_one_and_the_tops_first_request_is_its_child(self):
        for shape in h.SHAPES:
            team = h.Team(shape)
            top, child = team.topo.top, team.topo.children(team.topo.top)[0]
            self.assertIn('the task #1', team.got(top))
            team.say(top, f'PAIR-REQUEST {child}\nCheck the input. MARK-C')
            self.assertEqual((team.item('MARK-C').number, team.item('MARK-C').parent), (2, 1), shape)

    def test_a_successful_done_completes_the_root_task(self):
        for shape in h.SHAPES:
            team = h.Team(shape)
            top = team.topo.top
            team.got(top)
            team.say(top, 'PAIR-DONE\nAll of it is checked.')
            self.assertEqual((team.state.end_reason, team.state.items[1].state), ('done', 'answered'), shape)

    def test_a_queued_reply_never_disappears_behind_done(self):
        for shape, lead, leaf in EDGES:
            team = h.Team(shape)
            top = team.topo.top
            team.got(top)                 # the top reads its task (from the human: no ending gives that up unread)
            if lead == top:
                team.say(lead, f'PAIR-REQUEST {leaf}\nRun the export. MARK-R')
            else:
                team.say(top, 'PAIR-NOTHING')
                team.say(lead, f'PAIR-REQUEST {leaf}\nRun the export. MARK-R')
            team.got(leaf)
            team.say(leaf, 'Done: 40 rows. MARK-REPLY')  # closes the request; the reply waits for the lead
            team.running.pop(top, None)
            outcomes = team.say(top, 'PAIR-DONE\nAll of it is checked.')
            self.assertEqual((outcomes[0].what, team.state.life), ('ending asked', 'running'), shape)
            if lead == top:  # the lead reads the reply before the question; then DONE ends it all
                text = team.got(top)
                self.assertLess(text.index('MARK-REPLY'), text.index('before PAIR-DONE'), shape)
                team.say(top, 'PAIR-DONE\nAll of it is checked.')
                self.assertEqual(team.state.end_reason, 'done', shape)
            else:  # DONE again ends with the reply unread: the human's notes say so
                self.assertIn('Not read yet', team.got(top))
                team.say(top, 'PAIR-DONE\nEnd it anyway.')
                self.assertEqual(team.state.end_reason, 'partial', shape)
                left = [text for _, _, kind, text in team.state.notes if kind == 'left open']
                self.assertTrue(left and f'reply on #{team.item("MARK-R").number}' in left[0], (shape, left))
                self.assertNotIn('MARK-REPLY', left[0])


class Cleared(unittest.TestCase):
    """The member's conversation was cleared: it remembers nothing of the relay."""

    def test_a_cleared_member_gets_its_brief_and_then_what_it_holds_and_its_running_turn_is_not_settled(self):
        for shape, lead, leaf in EDGES:
            team = team_at(shape, lead, leaf)
            started = team.running.pop(leaf)
            outcomes = team.relay.cleared(leaf, team.now)
            self.assertIn('cleared', [o.what for o in outcomes], shape)
            self.assertEqual(team.state.deliveries[started.id].state, 'interrupted', shape)
            brief = team.got(leaf)
            self.assertIn(f'brief for the {leaf}', brief)
            self.assertIn('cleared', brief)
            team.say(leaf, 'READY')
            restated = team.got(leaf)
            number = team.item('MARK-R').number
            self.assertIn(f'#{number}', restated, shape)
            self.assertIn('Run the export. MARK-R', restated, shape)  # its own request, so it can carry on
            self.assertEqual(team.item('MARK-R').state, 'open', shape)

    def test_a_delivery_typed_but_never_started_before_the_clear_stays_uncertain(self):
        for shape, lead, leaf in EDGES:
            team = team_at(shape, lead, leaf)
            team.say(leaf, 'Done. MARK-DONE')
            typed = team.relay.next_delivery(lead, team.now)
            team.relay.cleared(lead, team.now)
            self.assertEqual(team.state.deliveries[typed.id].state, 'uncertain', shape)

    def test_a_clear_before_ready_gives_the_brief_again_and_its_ready_joins(self):
        for shape in h.SHAPES:
            relay, running = briefed(shape)
            first = relay.topo.order[0]
            relay.cleared(first, 1.0)
            again = relay.next_delivery(first, 2.0)
            relay.delivery_started(again.id, 2.0)
            relay.turn_ended(first, 'READY', 3.0, delivery=again.id)
            self.assertIn(first, relay.state.ready, shape)


class Urgent(unittest.TestCase):
    """PAIR-NOW, one rule for every topology: typed into a turn only when that turn is positively a relay turn with a
    single claimed attempt; otherwise it goes first in the next delivery."""

    def test_now_is_typed_into_a_running_relay_turn_once(self):
        for shape, lead, leaf in EDGES:
            team = team_at(shape, lead, leaf)
            team.say(lead, f'PAIR-NOW {leaf}\nStop: the source folder is wrong. MARK-NOW')
            urgent = team.relay.next_urgent(leaf, team.now)
            self.assertIn('MARK-NOW', urgent.text, shape)
            self.assertIsNone(team.relay.next_urgent(leaf, team.now), shape)  # one claimed attempt at a time
            team.relay.urgent_taken(urgent.id, team.now)
            team.say(leaf, 'Stopped; the export is done from the right folder.')
            self.assertEqual(team.item('MARK-R').state, 'answered', shape)  # the turn settles its own delivery
            later = team.got(leaf) or ''
            self.assertNotIn('MARK-NOW', later, shape)  # never typed twice

    def test_now_waits_for_the_next_delivery_when_the_turn_is_not_a_relay_turn(self):
        for shape, lead, leaf in EDGES:
            team = team_at(shape, lead, leaf)
            team.say(leaf, 'Done. MARK-DONE')  # no relay turn runs for it now
            team.say(lead, f'PAIR-FYI {leaf}\nThe deadline is Friday. MARK-ORD')
            team.say(lead, f'PAIR-NOW {leaf}\nUse the new folder. MARK-NOW')
            self.assertIsNone(team.relay.next_urgent(leaf, team.now), shape)
            text = team.got(leaf)
            self.assertLess(text.index('MARK-NOW'), text.index('MARK-ORD'), shape)  # first in line

    def test_now_is_not_typed_into_a_turn_whose_start_is_unsure(self):
        for shape, lead, leaf in EDGES:
            team = h.Team(shape)
            team.say(lead, f'PAIR-REQUEST {leaf}\nRun the export. MARK-R')
            team.relay.next_delivery(leaf, team.now)  # typed; no turn seen to start with it
            team.say(lead, f'PAIR-NOW {leaf}\nUse the new folder. MARK-NOW')
            self.assertIsNone(team.relay.next_urgent(leaf, team.now), shape)

    def test_an_urgent_delivery_never_read_stays_uncertain_and_is_not_typed_again(self):
        for shape, lead, leaf in EDGES:
            team = team_at(shape, lead, leaf)
            team.say(lead, f'PAIR-NOW {leaf}\nUse the new folder. MARK-NOW')
            urgent = team.relay.next_urgent(leaf, team.now)
            team.say(leaf, 'Export done.')  # the turn ended before the urgent text was read
            self.assertEqual(team.state.deliveries[urgent.id].state, 'uncertain', shape)
            self.assertNotIn('MARK-NOW', team.got(leaf) or '', shape)


def reopened(relay):
    """The relay as a runtime would reopen it: its state through state_io and JSON text, then Relay.restore."""
    from wb_relay.protocol import state_io
    return h.Relay.restore(json.loads(json.dumps(state_io.dump(relay.state))), relay.folder)


class RuntimeMoves(unittest.TestCase):
    """The runtime's moves on the protocol's state, as Relay methods: interrupted, withdrawn, brief_again. Each is
    checked for what it does, for when it does nothing, through a state_io round trip, and on the next event."""

    def same_next(self, team, steps, shape):
        """The live relay and one reopened from its state give the same effects and state on the next events."""
        from wb_relay.protocol import state_io
        live, again = team.relay, reopened(team.relay)
        self.assertEqual(state_io.dump(again.state), state_io.dump(live.state), shape)
        for step in steps:
            team.now += 60
            self.assertEqual(repr(step(again, team.now)), repr(step(live, team.now)), shape)
            self.assertEqual(state_io.dump(again.state), state_io.dump(live.state), shape)

    def test_interrupted_never_settles_the_delivery_and_frees_the_inbox(self):
        for shape, lead, leaf in EDGES:
            team = team_at(shape, lead, leaf)
            host = team.running.pop(leaf)
            team.say(lead, f'PAIR-NOW {leaf}\nUse the new folder. MARK-NOW')
            urgent = team.relay.next_urgent(leaf, team.now)
            outcomes = team.relay.interrupted(host.id, team.now, 'the relay pressed Esc')
            self.assertEqual([o.what for o in outcomes], ['uncertain', 'interrupted'], shape)
            delivery = team.state.deliveries[host.id]
            self.assertEqual((delivery.state, delivery.why), ('interrupted', 'the relay pressed Esc'), shape)
            self.assertEqual(team.state.deliveries[urgent.id].state, 'uncertain', shape)
            team.relay.turn_ended(leaf, 'Export done.', team.now, delivery=host.id)  # a late end settles nothing
            self.assertEqual((delivery.state, team.item('MARK-R').state), ('interrupted', 'open'), shape)
            team.say(lead, f'PAIR-FYI {leaf}\nThe deadline is Friday. MARK-ORD')
            self.same_next(team, [lambda r, now: r.next_delivery(leaf, now), lambda r, now: r.tick(now, {})], shape)
            text = team.state.deliveries[max(team.state.deliveries)].text
            self.assertIn('MARK-ORD', text, shape)  # the inbox is free; the request and the NOW are not typed again
            self.assertNotIn('MARK-NOW', text, shape)
            self.assertNotIn('Run the export. MARK-R', text, shape)

    def test_interrupted_does_nothing_to_a_delivery_that_is_not_started(self):
        for shape, lead, leaf in EDGES:
            team = team_at(shape, lead, leaf)
            team.say(leaf, 'Done. MARK-DONE')
            typed = team.relay.next_delivery(lead, team.now)
            answered = next(d for d in team.state.deliveries.values() if d.state == 'answered' and d.to == leaf)
            for delivery_id in (typed.id, answered.id, 999):
                self.assertEqual(team.relay.interrupted(delivery_id, team.now, 'Esc'), [], shape)
            self.assertEqual((typed.state, answered.state), ('attempted', 'answered'), shape)

    def test_withdrawn_queues_the_messages_again_first_in_line(self):
        for shape, lead, leaf in EDGES:
            team = team_at(shape, lead, leaf)
            team.say(leaf, 'Done: 40 rows. MARK-REPLY')
            typed = team.relay.next_delivery(lead, team.now)
            outcomes = team.relay.withdrawn(typed.id)
            self.assertEqual([o.what for o in outcomes], ['withdrawn'], shape)
            self.assertNotIn(typed.id, team.state.deliveries, shape)
            team.say(leaf, f'PAIR-FYI {lead}\nAlso: the index is rebuilt. MARK-LATER')
            self.same_next(team, [lambda r, now: r.next_delivery(lead, now)], shape)
            text = team.state.deliveries[max(team.state.deliveries)].text
            self.assertLess(text.index('MARK-REPLY'), text.index('MARK-LATER'), shape)

    def test_withdrawn_does_nothing_to_a_delivery_that_was_not_only_typed(self):
        for shape, lead, leaf in EDGES:
            team = team_at(shape, lead, leaf)
            started = team.running[leaf]
            for delivery_id in (started.id, 999):
                self.assertEqual(team.relay.withdrawn(delivery_id), [], shape)
            self.assertEqual(team.state.deliveries[started.id].state, 'started', shape)

    def test_a_withdrawn_check_in_is_not_counted_as_typed(self):
        for shape, lead, leaf in EDGES:
            team = team_at(shape, lead, leaf)
            team.say(leaf, f"PAIR-FYI {lead} #{team.item('MARK-R').number}\nHalf done.")
            team.later(5, busy={team.topo.top: True})
            team.later(5, busy={team.topo.top: True})
            check_in = team.relay.next_delivery(leaf, team.now)
            incident = team.state.incidents[team.item('MARK-R').number]
            self.assertEqual(incident.attempts, 1, shape)
            team.relay.withdrawn(check_in.id)
            self.assertEqual(incident.attempts, 0, shape)
            self.assertIn('Check-in on', team.relay.next_delivery(leaf, team.now).text, shape)

    def test_brief_again_queues_one_brief_that_is_setup_never_work(self):
        for shape, lead, leaf in EDGES:
            team = team_at(shape, lead, leaf)
            team.say(leaf, 'Done. MARK-DONE')
            self.assertEqual(team.relay.brief_again(leaf, team.now), [], shape)
            team.relay.brief_again(leaf, team.now)  # one already waits: nothing more
            briefs = [m for m in team.state.messages.values()
                      if m.to == leaf and m.kind == 'brief' and m.state == 'queued']
            self.assertEqual(len(briefs), 1, shape)
            items = {i.number: i.state for i in team.state.items.values()}
            self.same_next(team, [lambda r, now: r.next_delivery(leaf, now)], shape)
            delivery = team.state.deliveries[max(team.state.deliveries)]
            self.assertIn(f'brief for the {leaf}', delivery.text, shape)
            team.relay.delivery_started(delivery.id, team.now)
            outcomes = team.relay.turn_ended(leaf, 'READY', team.now, delivery=delivery.id)
            self.assertEqual([o.what for o in outcomes], ['quiet'], shape)
            self.assertEqual({i.number: i.state for i in team.state.items.values()}, items, shape)

    def test_brief_again_does_nothing_after_the_end_or_for_a_member_without_a_brief(self):
        for shape in h.SHAPES:
            team = h.Team(shape)
            role = team.topo.order[-1]
            team.relay.brief_again('nobody', team.now)
            team.relay.finish(team.now)
            team.relay.brief_again(role, team.now)
            self.assertFalse([m for m in team.state.messages.values() if m.kind == 'brief' and m.state == 'queued'],
                             shape)

    def missed(self, relay, role, now):
        """The member's waiting brief is typed and starts no turn; the runtime asks for it once more."""
        delivery = relay.next_delivery(role, now)
        self.assertIn('brief', relay.state.messages[delivery.messages[0]].kind)
        relay.delivery_not_started(delivery.id, now)
        return relay.brief_again(role, now)

    def test_a_brief_missed_after_its_one_repeat_pauses_typing_to_the_member(self):
        # Revision 2's promise that a later READY rejoins; revision 3 joins only the brief's own turn (decision:
        # rules-revision-3; test_three.py ReadyJoinsOnlyItsOwnTurn).
        for shape, lead, leaf in EDGES:
            team = team_at(shape, lead, leaf, rules=2)
            team.say(leaf, 'Done. MARK-DONE')
            team.relay.compacted(leaf, team.now, mid_turn=False)  # the brief comes again
            self.assertEqual(self.missed(team.relay, leaf, team.now), [], shape)  # the one repeat
            outcomes = self.missed(team.relay, leaf, team.now)
            self.assertEqual([(o.what, o.role, o.tone) for o in outcomes], [('brief-paused', leaf, 'problem')], shape)
            self.assertFalse([m for m in team.state.messages.values()
                              if m.to == leaf and m.kind == 'brief' and m.state == 'queued'], shape)
            self.assertEqual(team.relay.brief_again(leaf, team.now), [], shape)  # said once
            team.say(lead, f'PAIR-FYI {leaf}\nThe deadline is Friday. MARK-ORD')
            self.same_next(team, [lambda r, now: r.next_delivery(leaf, now)], shape)
            self.assertNotIn('MARK-ORD', team.state.deliveries[max(team.state.deliveries)].text, shape)  # nothing typed
            team.relay.turn_ended(leaf, 'READY', team.now, origin='auto')  # it answers READY after all
            self.assertIn('MARK-ORD', team.got(leaf), shape)

    def test_the_human_writing_to_a_paused_member_briefs_it_again(self):
        for shape, lead, leaf in EDGES:
            team = team_at(shape, lead, leaf)
            team.say(leaf, 'Done. MARK-DONE')
            team.relay.compacted(leaf, team.now, mid_turn=False)
            self.missed(team.relay, leaf, team.now)
            self.missed(team.relay, leaf, team.now)
            team.relay.human_typed(leaf, 'Are you there?', team.now, {})
            team.say(leaf, 'Yes.', origin='you')
            self.assertEqual(self.missed(team.relay, leaf, team.now), [], shape)  # typed again; a repeat allowed again
            self.assertIn(f'brief for the {leaf}', team.got(leaf), shape)

    def test_the_repeat_count_survives_a_reopen_and_starts_over_when_a_brief_arrives(self):
        for shape, lead, leaf in EDGES:
            team = team_at(shape, lead, leaf)
            team.say(leaf, 'Done. MARK-DONE')
            team.relay.compacted(leaf, team.now, mid_turn=False)
            self.missed(team.relay, leaf, team.now)
            again = reopened(team.relay)
            self.assertEqual([o.what for o in self.missed(again, leaf, team.now)], ['brief-paused'], shape)
            again.turn_ended(lead, f'PAIR-FYI {leaf}\nThe deadline is Friday.', team.now, origin='auto')
            self.assertEqual(reopened(again).next_delivery(leaf, team.now), None, shape)  # the pause survives too
            fresh = team_at(shape, lead, leaf)  # a brief that starts a turn ends the handshake: the count starts over
            fresh.say(leaf, 'Done.')
            fresh.relay.compacted(leaf, fresh.now, mid_turn=False)
            self.missed(fresh.relay, leaf, fresh.now)
            fresh.got(leaf)
            fresh.say(leaf, 'READY')
            fresh.relay.compacted(leaf, fresh.now, mid_turn=False)
            self.assertEqual(self.missed(fresh.relay, leaf, fresh.now), [], shape)

    def test_a_member_paused_before_ready_joins_with_its_own_ready(self):
        for shape in h.SHAPES:   # revision 2, as above (decision: rules-revision-3)
            relay = h.Relay(shape, folder=f'{h.FOLDER}/v4/{shape}', rules=2)
            relay.setup({role: f'brief for the {role}' for role in relay.topo.order}, 'Task. MARK-T', 0.0)
            first = relay.topo.order[0]
            self.missed(relay, first, 1.0)
            self.assertEqual([o.what for o in self.missed(relay, first, 2.0)], ['brief-paused'], shape)
            relay.turn_ended(first, 'READY', 3.0, origin='auto')
            self.assertIn(first, relay.state.ready, shape)

    def test_a_brief_again_before_ready_lets_its_ready_join(self):
        for shape in h.SHAPES:
            relay, running = briefed(shape)
            first = relay.topo.order[0]
            relay.interrupted(running[first].id, 1.0, 'the relay pressed Esc')
            relay.brief_again(first, 1.0)
            again = reopened(relay).next_delivery(first, 2.0)  # the reopened relay types it too
            delivery = relay.next_delivery(first, 2.0)
            self.assertEqual(delivery.text, again.text, shape)
            relay.delivery_started(delivery.id, 2.0)
            relay.turn_ended(first, 'READY', 3.0, delivery=delivery.id)
            self.assertIn(first, relay.state.ready, shape)



# --- the ending (release v4.0.6; decision relay-finish-v4-0-6) ------------------------------------------------------
def ended(team):
    return team.state.life, team.state.end_reason


def kept(team, kind):
    return [text for _, _, k, text in team.state.notes if k == kind]


def asked_to_end(team, role, queued=False):
    return [m for m in team.state.messages.values() if m.to == role and m.what == 'before PAIR-DONE'
            and m.state not in (('dropped', 'received', 'answered') if queued else ('dropped',))]


class FinishV406(unittest.TestCase):
    """Pair and four: PAIR-DONE is judged after the rest of the reply; what still matters is saved once and only the
    ending waits; mail from the human and a blocking question are never given up; a pending ending comes back once."""

    def started(self, shape, rules=None):
        team = h.Team(shape, rules=rules)
        top = team.topo.top
        team.got(top)
        return team, top, team.topo.children(top)[0]

    def test_drop_the_last_draft_note_and_end_in_one_reply_in_either_order(self):
        for rules in (1, 2):
            for shape in BOTH:
                for order in ('drop first', 'done first'):
                    team, top, child = self.started(shape, rules)
                    team.say(top, f'PAIR-FYI {child} #999\nUse the December rows. MARK-HELD')   # D1
                    parts = ['PAIR-DRAFT D1 drop', 'PAIR-NOTE\nI checked the totals. MARK-N',
                             'PAIR-DONE\nThe totals match. MARK-S']
                    team.say(top, '\n---\n'.join(parts if order == 'drop first' else parts[::-1]))
                    with self.subTest(rules=rules, shape=shape, order=order):
                        self.assertEqual(ended(team), ('stopped', 'done'))
                        self.assertEqual(team.state.drafts['D1'].state, 'dropped')
                        self.assertEqual(kept(team, 'note'), ['I checked the totals. MARK-N'])
                        self.assertEqual(kept(team, 'summary'), ['The totals match. MARK-S'])
                        self.assertEqual(asked_to_end(team, top), [])

    def test_a_note_beside_done_is_saved_once_and_the_first_summary_is_carried(self):
        for rules in (1, 2):
            for shape in BOTH:
                for second, summary in (('PAIR-DONE', 'First. MARK-S1'), ('PAIR-DONE\nSecond. MARK-S2', 'Second. MARK-S2')):
                    team, top, child = self.started(shape, rules)
                    team.say(top, 'PAIR-NOTHING')
                    team.say(team.topo.leaves[-1], 'PAIR-FYI Agent 99\nHeld. MARK-HELD')      # another author's draft
                    outcomes = team.say(top, 'PAIR-NOTE\nFor the human. MARK-N\n---\nPAIR-DONE\nFirst. MARK-S1')
                    with self.subTest(rules=rules, shape=shape, second=second):
                        self.assertEqual([o.what for o in outcomes], ['note', 'ending asked'])
                        text = team.got(top)
                        self.assertIn('From your reply: your note saved; only the ending waits.', text)
                        self.assertIn('Held, never sent: draft D1 of the', text)
                        team.say(top, second)
                        self.assertEqual(ended(team), ('stopped', 'partial'))
                        self.assertEqual((kept(team, 'note'), kept(team, 'summary')), (['For the human. MARK-N'], [summary]))

    def test_accepting_the_last_request_beside_done_ends_clean(self):
        for rules in (1, 2):
            for shape in BOTH:
                team, top, child = self.started(shape, rules)
                team.say(top, f'PAIR-REQUEST {child}\nCount the rows. MARK-R')
                number = team.item('MARK-R').number
                team.got(child)
                team.say(child, f'PAIR-FYI {top} #{number}\nAll 40 rows are counted.')
                team.got(top)
                team.say(top, f'PAIR-ACCEPT #{number}\nChecked: 40.\n---\nPAIR-DONE\nAll checked.')
                self.assertEqual(ended(team), ('stopped', 'done'), (rules, shape))
                self.assertEqual(team.item('MARK-R').state, 'accepted', (rules, shape))

    def test_a_withdrawal_never_typed_is_given_up_and_one_seen_waits_for_its_holder(self):
        for shape in BOTH:
            team, top, child = self.started(shape)
            team.say(top, f'PAIR-REQUEST {child}\nCount the rows. MARK-R')
            number = team.item('MARK-R').number
            team.say(top, f'PAIR-CANCEL #{number}\n---\nPAIR-DONE\nNothing more to do.')
            self.assertEqual(ended(team), ('stopped', 'done'), shape)
            team, top, child = self.started(shape)
            team.say(top, f'PAIR-REQUEST {child}\nCount the rows. MARK-R')
            number = team.item('MARK-R').number
            team.got(child)                                              # the holder works on it
            outcomes = team.say(top, f'PAIR-CANCEL #{number}\n---\nPAIR-DONE\nNothing more to do.')
            self.assertEqual((outcomes[-1].what, team.state.life), ('ending asked', 'running'), shape)
            stop = [m for m in team.state.messages.values() if m.kind == 'cancel' and m.about == number]
            self.assertEqual([m.state for m in stop], ['queued'], shape)  # the stop notice is never dropped silently
            self.assertIn('Under way: ', team.got(top), shape)
            team.say(top, 'PAIR-DONE')                                   # leaving earlier: partial, by its decision
            self.assertEqual(ended(team), ('stopped', 'partial'), shape)

    def answered(self, shape, rules=None):
        """The top asked its child for work; the child asked the human and is busy, so the answer waits for it."""
        team, top, child = self.started(shape, rules)
        team.say(top, f'PAIR-REQUEST {child}\nCount the rows. MARK-R')
        team.got(child)
        team.say(child, 'PAIR-ASK\nShould archived rows count? MARK-Q')
        question = next(q.id for q in team.state.questions.values() if 'MARK-Q' in q.text)
        team.relay.answer('Yes, count them. MARK-ANS', team.now, question)
        return team, top, child

    def test_mail_from_the_human_is_never_given_up_and_the_ending_returns_once_when_it_clears(self):
        for shape in BOTH:
            team, top, child = self.answered(shape)
            outcomes = team.say(top, 'PAIR-DONE\nAll counted. MARK-S')
            self.assertEqual((outcomes[-1].what, team.state.life), ('ending waits', 'running'), shape)
            text = team.got(top)
            self.assertIn('Your PAIR-DONE waits for this, which no confirmation gives up: Not read yet: answer from the '
                          f'human for the {child}.', text, shape)
            outcomes = team.say(top, 'PAIR-DONE\nAll counted. MARK-S')           # again: told once while blocked
            self.assertEqual(([o.what for o in outcomes], len(asked_to_end(team, top, queued=True))), (['ending waits'], 0),
                             shape)
            self.assertEqual(team.state.life, 'running', shape)
            self.assertEqual(minutes(team, 3), [], shape)                          # still blocked: nothing comes
            self.assertIn('MARK-ANS', team.got(child), shape)
            team.say(child, 'PAIR-NOTHING')
            returns = [o.what for o in minutes(team, 6) if o.what == 'ending can go on']
            self.assertEqual(returns, ['ending can go on'], shape)                 # once (the ladder goes on)
            text = team.got(top)
            self.assertIn('What your PAIR-DONE waited for has cleared.', text, shape)
            team.say(top, 'PAIR-DONE')
            self.assertEqual(ended(team), ('stopped', 'partial'), shape)           # #R is still open, its decision
            self.assertEqual(kept(team, 'summary'), ['All counted. MARK-S'], shape)

    def test_newer_work_from_the_top_cancels_a_pending_ending(self):
        for shape in BOTH:
            team, top, child = self.answered(shape)
            team.say(top, 'PAIR-DONE\nAll counted.')
            team.got(top)
            team.say(top, f'PAIR-FYI {child}\nAlso the archive. MARK-MORE\n---\nPAIR-REQUEST {child}\nAnd the totals.')
            self.assertIsNone(team.state.finish, shape)
            team.got(child)
            team.say(child, 'PAIR-NOTHING')
            self.assertEqual(minutes(team, 3), [], shape)

    def test_an_answer_that_may_not_have_arrived_is_shown_to_the_person_once_and_never_typed_again(self):
        for shape in BOTH:
            team, top, child = self.answered(shape)
            team.say(child, 'PAIR-NOTHING')                                        # its turn ends
            delivery = team.relay.next_delivery(child, team.now)
            team.relay.delivery_not_started(delivery.id, team.now)               # typed, started no turn
            team.say(top, 'PAIR-DONE\nAll counted.')
            alerts = [o for o in minutes(team, 5) if o.what == 'alert']
            self.assertEqual(len(alerts), 1, shape)
            self.assertIn('End the relay yourself', alerts[0].detail, shape)
            self.assertEqual(team.state.life, 'running', shape)
            typed = [d for d in team.state.deliveries.values() if d.to == child]
            self.assertEqual(sum(1 for d in typed for m in d.messages if team.state.messages[m].kind == 'answer'), 1)

    def test_only_companions_and_one_action_per_id_come_with_done_under_revision_2(self):
        for shape in BOTH:
            for extra in ('PAIR-WAIT 20m\nMy build.', 'PAIR-ASK\nWhy?', 'PAIR-STUCK\nNo key.', 'PAIR-DONE\nTwice.',
                          'PAIR-DRAFT D1'):
                team, top, child = self.started(shape)
                team.say(top, f'PAIR-FYI {child} #999\nHeld. MARK-HELD')               # D1
                outcomes = team.say(top, f'{extra}\n---\nPAIR-DONE\nAll done.')
                with self.subTest(shape=shape, extra=extra):
                    self.assertTrue(team.held(outcomes))
                    self.assertEqual((team.state.life, team.state.timers, len(team.state.questions)), ('running', {}, 0))
            team, top, child = self.started(shape)
            team.say(top, f'PAIR-REQUEST {child}\nCount. MARK-R')
            number = team.item('MARK-R').number
            outcomes = team.say(top, f'PAIR-ACCEPT #{number}\nOK.\n---\nPAIR-CANCEL #{number}\n---\nPAIR-DONE\nEnd.')
            self.assertTrue(team.held(outcomes), shape)
            self.assertEqual(team.item('MARK-R').state, 'open', shape)
            team, top, child = self.started(shape, rules=1)                          # revision 1 as before
            team.say(top, 'PAIR-WAIT 20m\nMy build.\n---\nPAIR-DONE\nAll done.')
            self.assertEqual(team.state.life, 'stopped', shape)

    def test_a_confirmation_counts_only_on_its_own_delivery_for_what_it_listed(self):
        for shape in BOTH:
            team, top, child = self.started(shape)
            team.say(top, 'PAIR-NOTHING')
            leaf = team.topo.leaves[-1]
            team.say(leaf, 'PAIR-FYI Agent 99\nHeld. MARK-H1')                        # D1
            team.say(top, 'PAIR-DONE\nAll done.')
            team.say(top, 'PAIR-DONE')                     # its own turn, not the confirmation's: a fresh list
            self.assertEqual((team.state.life, len(asked_to_end(team, top, queued=True))), ('running', 1), shape)
            team.got(top)
            team.say(leaf, 'PAIR-FYI Agent 99\nHeld too. MARK-H2')                    # D2: new since the list
            team.say(top, 'PAIR-DONE')
            self.assertEqual(team.state.life, 'running', shape)
            self.assertIn('draft D2', team.got(top), shape)
            team.relay.human_typed(top, 'Are you done?', team.now)
            self.assertEqual(team.state.life, 'running', shape)
            team.say(top, 'PAIR-DONE', origin='you')                                   # a private turn never confirms
            self.assertEqual(team.state.life, 'running', shape)

    def test_a_summary_that_matches_never_resolves_another_draft(self):
        for shape in BOTH:
            team, top, child = self.started(shape)
            team.say(top, f'PAIR-FYI {child} #999\nThe table has 40 rows.')            # D1
            team.got(top)                                                             # its note on D1
            team.say(top, 'PAIR-DONE\nThe table has 40 rows.')
            self.assertEqual((team.state.drafts['D1'].state, team.state.life), ('open', 'running'), shape)

    def test_the_final_hint_names_the_whole_task_and_an_older_relay_keeps_its_own(self):
        """decision: rules-revision-11."""
        for shape in ('pair', 'three', 'four'):
            for rules, said in ((10, 'Check the result. If the whole job is finished, end the relay with PAIR-DONE. '
                                     'Otherwise continue the work.'),
                                (11, "Check the whole task and the human's conditions for ending. If the agreed work is "
                                     'complete, end with PAIR-DONE. Otherwise continue it.')):
                with self.subTest(shape, rules=rules):
                    team, top, child = self.started(shape, rules)
                    team.say(top, f'PAIR-REQUEST {child}\nCount. MARK-R')
                    team.got(child)
                    team.say(child, 'Counted: 40.')
                    self.assertEqual(team.got(top).split(f'[relay → {top}] ')[-1], said)

    def test_the_hint_under_the_last_answer_and_only_when_nothing_else_stops_a_clean_end(self):
        for shape in BOTH:
            for big in (True, False):
                team, top, child = self.started(shape)
                team.say(top, f'PAIR-REQUEST {child}\nCount. MARK-R')
                team.got(child)
                team.say(child, 'Counted: 40.')
                line = team.got(top, big=big).split(f'[relay → {top}] ')[-1]
                self.assertEqual(line, h.notes.FINISH_HINT, (shape, big))
            team, top, child = self.started(shape)
            team.say(top, f'PAIR-FYI {child} #999\nHeld.\n---\nPAIR-REQUEST {child}\nCount.')   # held: D1
            team.got(top)                                                             # its note on D1
            team.say(top, f'PAIR-REQUEST {child}\nCount. MARK-R')
            team.got(child)
            team.say(child, 'Counted: 40.')
            line = team.got(top).split(f'[relay → {top}] ')[-1]
            self.assertIn('Your draft D1 is still held.', line, shape)
            self.assertIn('\nPAIR-DRAFT D1 drop\n---\nPAIR-DONE', line, shape)
            self.assertNotIn('PAIR-NOTHING', line, shape)
            for blocker in ('draft', 'question'):
                team, top, child = self.started(shape)
                team.say(top, f'PAIR-REQUEST {child}\nCount. MARK-R')
                team.got(child)
                if blocker == 'draft':
                    team.say(team.topo.leaves[-1], 'PAIR-FYI Agent 99\nHeld.')       # another author's draft
                team.say(child, 'Counted: 40.' if blocker == 'draft' else 'PAIR-ASK\nArchived too?\n---\nPAIR-REPLY\n40.')
                text = team.got(top)
                self.assertNotIn(h.notes.FINISH_HINT, text, (shape, blocker))
        team, top, child = self.started('four')                                       # another branch is open
        team.say(top, 'PAIR-REQUEST researcher\nLegs? MARK-R\n---\nPAIR-HANDOFF\nPlan: triple it.')
        team.got('researcher')
        team.say('researcher', '8.')
        self.assertNotIn(h.notes.FINISH_HINT, team.got(top))

    def test_a_revision_2_relay_is_saved_in_a_format_the_v404_reader_refuses(self):
        import subprocess
        import tempfile
        from wb_relay.protocol import state_io
        old = Path(tempfile.mkdtemp(prefix='v404-reader-'))
        self.addCleanup(__import__('shutil').rmtree, old, ignore_errors=True)
        archive = subprocess.run(['git', '-C', str(h.LIB.parents[2]), 'archive', 'ad5a3e2', 'payload/agents/lib/wb_relay/protocol'],
                                 capture_output=True, check=True).stdout
        subprocess.run(['tar', '-x', '-C', str(old)], input=archive, check=True)
        reader = ('import json, sys; sys.path.insert(0, sys.argv[1]); from wb_relay.protocol import state_io; '
                  'assert sys.argv[1] in state_io.__file__; data = json.load(sys.stdin); '
                  'print(json.dumps(state_io.dump(state_io.load(data))))')

        def old_load(data):
            return subprocess.run([sys.executable, '-I', '-c', reader, str(old / 'payload/agents/lib')], input=json.dumps(data),
                                  capture_output=True, text=True)
        for shape in BOTH:
            fresh = h.Relay(shape, folder='/x', rules=2)                            # no setup at all
            team, _, _ = self.started(shape, 2)          # revision 2: new relays save revision 3 since v4.1
            for state in (fresh.state, team.state):
                data = json.loads(json.dumps(state_io.dump(state)))
                self.assertEqual((data['format'], data['rules']), (2, 2), shape)
                refused = old_load(data)
                self.assertNotEqual(refused.returncode, 0, shape)
                self.assertIn('relay state format 2 is not known to this program', refused.stderr, shape)
            one = json.loads(json.dumps(state_io.dump(h.Team(shape, rules=1).state)))
            self.assertEqual((one['format'], 'rules' in one, 'finish' in one), (1, False, False), shape)
            read = old_load(one)
            self.assertEqual((read.returncode, json.loads(read.stdout or 'null')), (0, one), shape)   # revision 1 as before
        from wb_relay.protocol import ProtocolError
        data = state_io.dump(h.Team('pair', rules=2).state)
        # A revision that does not match its format, or one this program does not run (revision 4 is known since
        # v4.2.2, saved in format 4; revision 5 since v4.2.4, in format 5; revision 6 since v4.3.1, in format 6; revision 7
        # since v4.3.4, in format 7; revision 8 in format 8, 9 in format 9, 10 in format 10, 11 in format 11, 12 in format 12 and 13 in format 13).
        for change in ({'rules': 1}, {'rules': 3}, {'rules': 4}, {'rules': 5}, {'rules': 14, 'format': 14}, {'format': 1}):
            with self.assertRaises(ProtocolError, msg=change):
                state_io.load({**data, **change})


class IdleReminder(unittest.TestCase):
    """The PC shutdown on, a relay started without a task: once the work the top gave out has all closed and five quiet
    minutes passed, the top gets one note per group of that work; never before its first work, never with the switch
    off, never for a relay with a task, and never a way to stay silent (decision: relay-finish-v4-0-6)."""

    def blank(self, shape, on=True):
        team = h.Team(shape, task='')
        top = team.topo.top
        team.got(top)                                   # the activation
        team.say(top, 'PAIR-NOTHING')
        if on:
            team.relay.shutdown_switch(True, team.now, team.now)
        return team, top, team.topo.children(top)[0]

    def work(self, team, top, child, marker='MARK-R'):
        team.relay.human_typed(top, 'Ask for the count.', team.now)
        team.say(top, f'PAIR-REQUEST {child}\nCount the rows. {marker}', origin='you')
        team.got(child)
        team.say(child, 'Counted: 40.')
        team.got(top)
        team.say(top, 'PAIR-NOTHING')

    def reminders(self, outcomes):
        return [o for o in outcomes if o.what == 'reminded']

    def test_none_before_the_first_work_none_with_the_switch_off_and_one_after_five_quiet_minutes(self):
        for shape in BOTH:
            team, top, child = self.blank(shape)
            self.assertEqual(self.reminders(minutes(team, 480)), [], shape)        # eight hours, no work given yet
            self.work(team, top, child)
            self.assertEqual(self.reminders(minutes(team, 5)), [], shape)          # the quiet starts at the first tick
            got = self.reminders(minutes(team, 1))
            self.assertEqual(len(got), 1, shape)
            text = team.got(top)
            self.assertIn(h.notes.REMINDER, text, shape)
            self.assertNotIn('PAIR-NOTHING', text, shape)
            team.say(top, 'PAIR-NOTHING')
            self.assertEqual(self.reminders(minutes(team, 480)), [], shape)        # once for that group
            self.work(team, top, child, 'MARK-R2')                                 # a new group: one more
            self.assertEqual(len(self.reminders(minutes(team, 7))), 1, shape)
            team, top, child = self.blank(shape, on=False)
            self.work(team, top, child)
            self.assertEqual(self.reminders(minutes(team, 480)), [], shape)        # switch off: never
            team.relay.shutdown_switch(True, team.now, team.now)                  # switched on later: counted from it
            self.assertEqual(self.reminders(minutes(team, 5)), [], shape)
            self.assertEqual(len(self.reminders(minutes(team, 2))), 1, shape)
            team = h.Team(shape)                                                   # a relay with a task: never
            team.relay.shutdown_switch(True, team.now, team.now)
            team.got(team.topo.top)
            team.say(team.topo.top, f'PAIR-REQUEST {team.topo.children(team.topo.top)[0]}\nCount.')
            self.assertEqual([o for o in minutes(team, 60) if o.what == 'reminded'], [], shape)

    def test_activity_restarts_the_quiet_and_a_reminder_no_longer_due_is_dropped_at_typing(self):
        for shape in BOTH:
            team, top, child = self.blank(shape)
            self.work(team, top, child)
            minutes(team, 4)
            self.assertEqual(self.reminders(minutes(team, 3, busy={child: True})), [], shape)   # busy: quiet restarts
            self.assertEqual(self.reminders(minutes(team, 5)), [], shape)
            self.assertEqual(len(self.reminders(minutes(team, 1))), 1, shape)
            team.relay.shutdown_switch(False, None, team.now)                       # off before it was typed
            self.assertIsNone(team.got(top), shape)
            self.assertEqual([m.state for m in team.state.messages.values() if m.kind == 'reminder'], ['dropped'], shape)

    def test_the_reminder_is_saved_once_per_group_across_a_reload(self):
        from wb_relay.protocol import state_io
        for shape in BOTH:
            team, top, child = self.blank(shape)
            self.work(team, top, child)
            minutes(team, 7)
            again = h.Relay.restore(json.loads(json.dumps(state_io.dump(team.state))), f'{h.FOLDER}/v4/{shape}')
            self.assertEqual(again.state.reminded, team.state.reminded, shape)
            self.assertEqual([o for t in range(1, 60) for o in again.tick(team.now + t * 60, {}) if o.what == 'reminded'],
                             [], shape)


class UnansweredEnding(unittest.TestCase):
    """The top asked to end, was asked to confirm and answered without deciding: after five quiet minutes it is asked
    once more, with the PC shutdown on or off; and mail between agents that may not have arrived no longer silences the
    idle reminder (decision: rules-revision-11)."""

    SHAPES = ('pair', 'three', 'four')

    def blank(self, shape, **kwargs):
        team = h.Team(shape, task='', **kwargs)
        top = team.topo.top
        team.got(top)                                   # the activation
        team.say(top, 'PAIR-NOTHING')
        return team, top, team.topo.children(top)[0]

    def lose(self, team, role):
        """What is next in line for role is typed and starts no turn."""
        delivery = team.relay.next_delivery(role, team.now)
        team.relay.delivery_not_started(delivery.id, team.now)

    def closed_work(self, team, top, child, lost=True):
        """The top gave out one request and has its answer; lost: a report on it never reached the top."""
        team.relay.human_typed(top, 'Ask for the count.', team.now)
        team.say(top, f'PAIR-REQUEST {child}\nCount the rows.', origin='you')
        team.got(child)
        team.say(child, f'PAIR-FYI {top} #1\nPartway.')
        if lost:
            self.lose(team, top)
        else:
            team.got(top)
            team.say(top, 'PAIR-NOTHING')
        team.say(child, 'PAIR-REPLY #1\nSix.')
        team.got(top)

    def unanswered(self, shape, on=False, **kwargs):
        """An ending asked for, confirmed once and answered with a note only."""
        team, top, child = self.blank(shape, **kwargs)
        if on:
            team.relay.shutdown_switch(True, team.now, team.now)
        self.closed_work(team, top, child)
        team.say(top, 'PAIR-DONE\nResult ready. MARK-SUM')
        team.got(top)                                   # its confirmation
        team.say(top, 'PAIR-NOTE\nChecked it.')
        self.assertEqual(team.state.life, 'running', shape)
        return team, top, child

    def asked(self, outcomes):
        return [o for o in outcomes if o.what == 'ending asked again']

    def test_one_fresh_confirmation_after_five_quiet_minutes_and_a_bare_done_ends_it(self):
        for shape in self.SHAPES:
            for on in (False, True):
                with self.subTest(shape, on=on):
                    team, top, _ = self.unanswered(shape, on)
                    self.assertEqual(self.asked(minutes(team, 5)), [])     # the quiet starts at the first tick
                    self.assertEqual(len(self.asked(minutes(team, 1))), 1)
                    text = team.got(top)
                    self.assertIn('before PAIR-DONE', text)
                    self.assertIn('May not have arrived: fyi on #1', text)
                    self.assertNotIn('Not read yet', text)
                    team.say(top, 'PAIR-DONE')
                    self.assertEqual((team.state.life, team.state.end_reason), ('stopped', 'partial'))
                    self.assertIn('Result ready. MARK-SUM', [t for _, _, k, t in team.state.notes if k == 'summary'])

    def test_once_only_also_across_a_reload(self):
        from wb_relay.protocol import state_io
        for shape in self.SHAPES:
            with self.subTest(shape):
                team, top, _ = self.unanswered(shape)
                self.assertEqual(len(self.asked(minutes(team, 7))), 1)
                team.got(top)
                team.say(top, 'PAIR-NOTE\nStill looking.')
                self.assertEqual(self.asked(minutes(team, 480)), [])
                again = h.Relay.restore(json.loads(json.dumps(state_io.dump(team.state))), f'{h.FOLDER}/v4/{shape}')
                self.assertEqual(self.asked([o for t in range(1, 60) for o in again.tick(team.now + t * 60, {})]), [])
                self.assertEqual(again.state.life, 'running')

    def test_new_work_a_pause_and_a_busy_member_hold_it_back(self):
        for shape in self.SHAPES:
            with self.subTest(shape):
                team, top, child = self.unanswered(shape)
                minutes(team, 4)
                self.assertEqual(self.asked(minutes(team, 30, busy={child: True})), [])
                team.relay.pause('lunch', team.now, {})
                self.assertEqual(self.asked(minutes(team, 30)), [])
                team.relay.resume(team.now)
                self.assertEqual(len(self.asked(minutes(team, 7))), 1)
                team, top, child = self.unanswered(shape)
                team.relay.human_typed(top, 'One more count.', team.now)
                team.say(top, f'PAIR-REQUEST {child}\nCount the columns.', origin='you')   # newer work
                self.assertIsNone(team.state.finish)
                team.got(child)
                team.say(child, 'PAIR-REPLY #2\nNine.')
                team.got(top)
                team.say(top, 'PAIR-NOTHING')
                self.assertEqual(self.asked(minutes(team, 60)), [])

    def test_mail_from_the_human_holds_it_also_when_it_may_not_have_arrived(self):
        for shape in self.SHAPES:
            with self.subTest(shape):
                team, top, _ = self.unanswered(shape)
                team.relay.answer('Use the second file.', team.now)
                self.assertEqual(self.asked(minutes(team, 30)), [])
                self.lose(team, top)
                self.assertEqual(self.asked(minutes(team, 30)), [])

    def test_one_queued_and_no_longer_due_is_dropped_and_comes_when_it_is_quiet_again(self):
        for shape in self.SHAPES:
            with self.subTest(shape):
                team, top, child = self.unanswered(shape)
                self.assertEqual(len(self.asked(minutes(team, 7))), 1)
                team.say(child, f'PAIR-FYI {top}\nOne more thing.')        # mail arrives before it is typed
                text = team.got(top)
                self.assertIn('One more thing.', text)
                self.assertNotIn('before PAIR-DONE', text)
                team.say(top, 'PAIR-NOTHING')
                self.assertEqual(len(self.asked(minutes(team, 7))), 1)
                self.assertIn('before PAIR-DONE', team.got(top))

    def test_the_blockers_are_worked_out_again(self):
        for shape in self.SHAPES:
            with self.subTest(shape):
                team, top, child = self.unanswered(shape)
                team.say(child, f'PAIR-FYI {top} #1\nA late correction.')   # a second report that gets lost
                self.lose(team, top)
                self.assertEqual(len(self.asked(minutes(team, 7))), 1)
                text = team.got(top)
                self.assertEqual(text.count('fyi on #1'), 2)
                team.say(top, 'PAIR-DONE')
                self.assertEqual(team.state.end_reason, 'partial')

    def test_with_nothing_left_it_says_so_and_a_bare_done_ends_clean(self):
        for shape in self.SHAPES:
            with self.subTest(shape):
                team, top, child = self.blank(shape)
                self.closed_work(team, top, child, lost=False)
                team.say(child, 'PAIR-NOTHING\nleft over')                  # a held draft, the only thing in the way
                team.say(top, 'PAIR-DONE\nResult ready.')
                self.assertIsNotNone(team.state.finish)
                team.got(top)
                team.say(top, 'PAIR-NOTHING')
                team.got(child)
                team.say(child, 'PAIR-DRAFT D1 drop')
                self.assertEqual(len(self.asked(minutes(team, 7))), 1)
                self.assertIn('Nothing stands in the way of ending now.', team.got(top))
                team.say(top, 'PAIR-DONE')
                self.assertEqual((team.state.end_reason, team.state.life), ('done', 'stopped'))

    def test_a_confirmation_whose_turn_stopped_on_an_error_is_asked_again(self):
        for shape in self.SHAPES:
            with self.subTest(shape):
                team, top, child = self.blank(shape)
                self.closed_work(team, top, child)
                team.say(top, 'PAIR-DONE\nResult ready.')
                team.got(top)
                delivery = team.running.pop(top)
                team.relay.turn_failed(top, team.now, 'usageLimitExceeded', delivery=delivery.id, retry_at=team.now + 60)
                self.assertEqual(self.asked(minutes(team, 2)), [])
                team.got(top)                                              # the retry
                team.say(top, 'PAIR-NOTHING')
                self.assertEqual(len(self.asked(minutes(team, 7))), 1)

    def test_the_reminder_still_comes_past_mail_that_may_not_have_arrived(self):
        for shape in self.SHAPES:
            with self.subTest(shape, case='between agents'):
                team, top, child = self.blank(shape)
                team.relay.shutdown_switch(True, team.now, team.now)
                self.closed_work(team, top, child)
                team.say(top, 'PAIR-NOTHING')
                self.assertEqual(len([o for o in minutes(team, 7) if o.what == 'reminded']), 1)
                text = team.got(top)
                self.assertIn(h.notes.REMINDER, text)
                self.assertIn('May not have arrived: fyi on #1', text)
            with self.subTest(shape, case='a lost brief, then a good one'):
                team, top, child = self.blank(shape)
                team.relay.shutdown_switch(True, team.now, team.now)
                team.relay.compacted(top, team.now, mid_turn=False)
                self.lose(team, top)
                team.relay.brief_again(top, team.now)
                team.got(top)
                team.say(top, 'READY')
                self.closed_work(team, top, child, lost=False)
                team.say(top, 'PAIR-NOTHING')
                self.assertEqual(len([o for o in minutes(team, 7) if o.what == 'reminded']), 1)
            with self.subTest(shape, case='from the human'):
                team, top, child = self.blank(shape)
                team.relay.shutdown_switch(True, team.now, team.now)
                self.closed_work(team, top, child, lost=False)
                team.say(top, 'PAIR-NOTHING')
                team.relay.answer('Use the second file.', team.now)
                self.lose(team, top)
                self.assertEqual([o for o in minutes(team, 60) if o.what == 'reminded'], [])

    def test_a_relay_of_revision_10_stays_silent(self):
        for shape in self.SHAPES:
            with self.subTest(shape):
                team, top, _ = self.unanswered(shape, on=True, rules=10)
                self.assertEqual([o for o in minutes(team, 480) if o.what in ('ending asked again', 'reminded')], [])
                self.assertEqual(team.state.life, 'running')


class SavedBeforeV406(unittest.TestCase):
    """Relays saved by v4.0.5 and v4.0.3 keep revision 1: a queued old confirmation still gives the top its partial end,
    an unread or uncertain answer from the human included (decision: relay-protocol-4), and the loss fixes reach them."""

    def load(self, name, shape):
        data = json.loads((Path(__file__).resolve().parent / 'saved' / f'{name}-{shape}.json').read_text())
        return h.Relay.restore(data, f'{h.FOLDER}/v4/{shape}'), data

    def test_an_old_confirmation_ends_partial_as_it_promised_and_the_state_loads_as_saved(self):
        from wb_relay.protocol import state_io
        for shape in BOTH:
            relay, data = self.load('v4.0.5', shape)
            st, top = relay.state, relay.topo.top
            self.assertEqual((st.rules, state_io.dump(st)), (1, data), shape)
            delivery = relay.next_delivery(top, 500.0)
            self.assertIn('before PAIR-DONE', delivery.text, shape)
            relay.delivery_started(delivery.id, 500.0)
            relay.turn_ended(top, 'PAIR-NOTE\nLeft for later. MARK-N\n---\nPAIR-DONE', 510.0, delivery=delivery.id)
            self.assertEqual((st.life, st.end_reason), ('stopped', 'partial'), shape)
            self.assertIn('Left for later. MARK-N', [t for _, _, k, t in st.notes if k == 'note'], shape)
            self.assertEqual(relay.power_off_allowed(), True, shape)

    def test_a_v403_relays_draft_drops_beside_done_are_applied_though_the_ending_waits(self):
        for shape in BOTH:
            relay, _ = self.load('v4.0.3', shape)
            st, top = relay.state, relay.topo.top
            hub = 'orchestrator' if shape == 'pair' else 'auditor'
            started = next(d for d in st.deliveries.values() if d.state == 'started')
            number = next(st.messages[m].about for m in started.messages)
            relay.turn_ended(started.to, f'PAIR-REPLY #{number}\nThe answer is 8.', 100.0, delivery=started.id)
            if hub != top:
                relay.turn_ended(hub, 'PAIR-DRAFT D1 drop', 105.0)
            outcomes = relay.turn_ended(top, ('PAIR-DRAFT D1 D2 drop' if hub == top else 'PAIR-DRAFT D2 drop')
                                        + '\n---\nPAIR-DONE\nAll done.', 110.0)
            # The drops are applied though the ending waits: an answer is still unread, and in the four a plan is open.
            self.assertEqual(([d.state for d in st.drafts.values()], outcomes[-1].what, st.life),
                             (['dropped', 'dropped'], 'ending asked', 'running'), shape)


class DraftsAtDone(unittest.TestCase):
    """Pair and four: a held draft at PAIR-DONE. The top is asked first and told the draft's id and author, never its
    words; only the author resends or drops it, then DONE ends clean; DONE again with it held ends partial and the
    notes name it (decision: v4-default)."""

    def held(self, shape):
        team = h.Team(shape)
        top, author = team.topo.top, team.topo.leaves[-1]
        team.got(top)  # the task: the top's DONE ends that turn
        team.say(author, 'PAIR-NOTHING\nnothing more from me MARK-DRAFT')
        drafts = [d.id for d in team.state.drafts.values() if d.state == 'open']
        self.assertEqual(len(drafts), 1, shape)
        return team, top, author, drafts[0]

    def test_done_with_a_held_draft_asks_first_and_ends_partial_if_sent_again(self):
        for shape in h.SHAPES:
            team, top, author, draft = self.held(shape)
            outcomes = team.say(top, 'PAIR-DONE\nAll of it is checked.')
            self.assertEqual((outcomes[0].what, team.state.life), ('ending asked', 'running'), shape)
            asked = team.got(top)
            self.assertIn(f'draft {draft} of the {author}', asked, shape)
            self.assertNotIn('MARK-DRAFT', asked, shape)
            team.say(top, 'PAIR-DONE\nEnd it anyway.')
            self.assertEqual(team.state.end_reason, 'partial', shape)
            left = next(text for _, _, kind, text in team.state.notes if kind == 'left open')
            self.assertIn(f'drafts not sent: {draft} of the {author}', left, shape)
            self.assertNotIn('MARK-DRAFT', left, shape)

    def test_a_draft_its_author_dropped_lets_done_end_clean(self):
        for shape in h.SHAPES:
            team, top, author, draft = self.held(shape)
            team.got(author)  # the note about its held reply
            team.say(author, f'PAIR-DRAFT {draft} drop')
            self.assertEqual(team.state.drafts[draft].state, 'dropped', shape)
            team.say(top, 'PAIR-DONE\nAll of it is checked.')
            self.assertEqual(team.state.end_reason, 'done', shape)


    def test_a_short_reply_split_from_the_note_it_held_resolves_the_draft(self):
        """A live pair trial: the coder wrote its note under its reply with no --- between; fixed, the reply was just
        "34", too short to match on its own, so the draft stayed open although its words were sent."""
        for shape, lead, leaf in EDGES:
            team = team_at(shape, lead, leaf)
            number = team.item('MARK-R').number
            team.say(leaf, f'PAIR-REPLY #{number}\n34\n\nPAIR-NOTE\nCode word: marigoldfalcon')
            draft = next(d.id for d in team.state.drafts.values() if d.state == 'open')
            team.got(leaf)  # the note about its held reply
            team.say(leaf, f'PAIR-REPLY #{number}\n34\n---\nPAIR-NOTE\nCode word: marigoldfalcon')
            self.assertEqual(team.state.drafts[draft].state, 'resent', shape)

class TwoPartsExample(unittest.TestCase):
    def test_every_briefs_two_part_example_reads_as_two_parts_with_no_fault(self):
        """The brief's example of two parts, as written, is two parts: small models copy it (decision: v4-default)."""
        for shape in h.SHAPES:
            topo = h.topology.TOPOLOGIES[shape]
            members = {role: f'Agent {n}' for n, role in enumerate(topo.order, 1)}
            for role in topo.order:
                example = h.controls.two_parts(topo, role)
                self.assertIn(example, h.controls.brief(topo, role, members, '/p', 'agent-pair status', '/c'))
                text = '\n'.join(line[2:] for line in example.split('\n')[1:])
                reading = h.grammar.read(text, topo, role, members)
                self.assertEqual(([p.word for p in reading.parts], reading.faults), (
                    [('REQUEST' if topo.children(role) else 'REPLY'), 'NOTE'], []), (shape, role))

class PlannerExample(unittest.TestCase):
    """The planner's worked example in its brief, fed to the relay as written: its PAIR-HANDOFF opens a plan the plan
    holder holds, and the holder's PAIR-RESULT closes it. A request in its place was what a small model copied."""

    def test_the_planners_example_opens_a_plan_that_its_result_closes(self):
        for shape in [s for s in h.SHAPES if h.topology.TOPOLOGIES[s].planner]:
            team = h.Team(shape)
            planner, holder = team.topo.planner, team.topo.plan_holder
            example = h.controls.worked(team.topo, planner)
            parts = dict((head.split()[0], f'{head}\n{body}') for head, body in
                         re.findall(r'(?m)^  (PAIR-[A-Z]+[^\n]*)\n  ([^\n]+)', example))
            self.assertEqual(parts['PAIR-HANDOFF'].split('\n')[0], 'PAIR-HANDOFF', shape)   # the relay names the holder
            team.got(planner)
            team.say(planner, parts['PAIR-HANDOFF'] + ' MARK-PLAN')
            plan = team.item('MARK-PLAN')
            self.assertEqual((plan.kind, plan.holder), ('plan', holder), shape)
            self.assertIn(f'plan #{plan.number}', team.got(holder), shape)
            self.assertIn('"result of plan #42"', example, shape)   # what the planner will see come back
            team.say(holder, f'PAIR-RESULT #{plan.number}\nChecked: the loader reads all 40 rows.')
            self.assertIn(f'result of plan #{plan.number}', team.got(planner), shape)
            self.assertNotEqual(team.state.items[plan.number].state, 'open', shape)
            self.assertNotIn('PAIR-REQUEST ' + holder, example, shape)

class AnswerBeforeDone(unittest.TestCase):
    """The human's numbered answer is queued to a member whose turn runs, so it waits; the top says DONE just then."""

    def answered(self, shape, rules=None):
        team = h.Team(shape, rules=rules)
        top, asker = team.topo.top, team.topo.leaves[-1]
        team.got(top)  # the task: the top's DONE ends that turn
        team.say(asker, 'PAIR-ASK\nShould archived rows count? MARK-Q')
        question = next(q.id for q in team.state.questions.values() if 'MARK-Q' in q.text)
        self.assertEqual([o.what for o in team.relay.answer('Yes, count them. MARK-ANS', team.now, question)],
                         ['answer'], shape)
        return team, top, asker

    def test_done_while_a_human_answer_is_unread_asks_first_and_never_drops_it(self):
        """Revision 1's documented right: a repeated PAIR-DONE may give up an unread answer from the human (decision:
        relay-protocol-4). Under revision 2 it cannot (FinishV406)."""
        for shape in h.SHAPES:
            team, top, asker = self.answered(shape, rules=1)
            outcomes = team.say(top, 'PAIR-DONE\nAll of it is checked.')
            self.assertEqual((outcomes[0].what, team.state.life), ('ending asked', 'running'), shape)
            self.assertIn(f'Not read yet: answer from the human for the {asker}', team.got(top), shape)
            team.say(top, 'PAIR-DONE\nEnd it anyway.')  # the explicit decision to end partial
            self.assertEqual(team.state.end_reason, 'partial', shape)
            left = next(text for _, _, kind, text in team.state.notes if kind == 'left open')
            self.assertIn(f'never read: answer from the human for the {asker}', left, shape)
            self.assertNotIn('MARK-ANS', left, shape)

    def test_done_after_the_answer_was_delivered_ends_cleanly(self):
        for shape in h.SHAPES:
            team, top, asker = self.answered(shape)
            self.assertIn('MARK-ANS', team.got(asker), shape)
            team.say(asker, 'PAIR-NOTHING')
            team.say(top, 'PAIR-DONE\nAll of it is checked.')
            self.assertEqual(team.state.end_reason, 'done', shape)

    def looping(self, team, lead, leaf, first):
        """The leaf and its lead trade the same FYIs until the loop check holds the leaf's third, unread."""
        back = f'PAIR-FYI {leaf}\nKeep going. MARK-K'
        team.say(leaf, first)
        for _ in range(2):
            team.got(lead)
            team.say(lead, back)
            team.got(leaf)
            team.say(leaf, first)
        held = [m for m in team.state.messages.values() if m.state == 'held']
        self.assertEqual([(m.sender, m.to, m.kind) for m in held], [(leaf, lead, 'fyi')])
        return held[0]

    def test_a_held_unnumbered_fyi_as_the_only_unread_mail_is_asked_about_before_done(self):
        for shape, lead, leaf in EDGES:
            team = h.Team(shape)
            top = team.topo.top
            team.got(top)
            team.say(top, 'PAIR-NOTHING')
            held = self.looping(team, lead, leaf, f'PAIR-FYI {lead}\nThe disk is full. MARK-H')
            self.assertIsNone(held.about, shape)  # no item stands for it
            outcomes = team.say(top, 'PAIR-DONE\nAll of it is checked.')
            self.assertEqual((outcomes[0].what, team.state.life), ('ending asked', 'running'), shape)
            self.assertIn(f'Not read yet: fyi from the {leaf} for the {lead}', team.got(top), shape)
            team.say(top, 'PAIR-DONE\nEnd it anyway.')
            self.assertEqual(team.state.end_reason, 'partial', shape)
            left = next(text for _, _, kind, text in team.state.notes if kind == 'left open')
            self.assertIn(f'never read: fyi from the {leaf} for the {lead}', left, shape)
            self.assertNotIn('MARK-H', left, shape)

    def test_held_mail_an_open_item_covers_is_named_once_as_that_item(self):
        for shape, lead, leaf in EDGES:
            team = team_at(shape, lead, leaf)
            number = team.item('MARK-R').number
            held = self.looping(team, lead, leaf, f'PAIR-FYI {lead} #{number}\nHalf done. MARK-P')
            self.assertEqual(held.about, number, shape)
            top = team.topo.top
            team.got(top)   # its task from the human: under revision 2 no ending gives that up unread
            team.say(top, 'PAIR-DONE\nAll of it is checked.')
            asked = team.got(top)
            self.assertIn(f'Still open: #{number}', asked, shape)
            self.assertNotIn(f'fyi on #{number}', asked, shape)
            team.say(top, 'PAIR-DONE\nEnd it anyway.')
            left = next(text for _, _, kind, text in team.state.notes if kind == 'left open')
            self.assertIn(f'#{number} with the {leaf}', left, shape)
            self.assertNotIn(f'fyi on #{number}', left, shape)

    def test_done_while_any_agents_mail_is_unread_asks_first(self):
        for shape, lead, leaf in EDGES:
            team = h.Team(shape)
            top = team.topo.top
            team.got(top)
            team.say(leaf, f'PAIR-FYI {lead}\nThe disk is nearly full. MARK-FYI')  # waits for the lead
            outcomes = team.say(top, 'PAIR-DONE\nAll of it is checked.')
            self.assertEqual((outcomes[0].what, team.state.life), ('ending asked', 'running'), shape)


class Recovery(unittest.TestCase):
    def test_a_draft_stays_unresolved_until_its_own_resend(self):
        team = team_at('four', 'auditor', 'coder')
        team.say('coder', 'PAIR-FYI orchestrator\nDone. MARK-DA')
        team.got('coder')
        team.say('coder', 'PAIR-FYI auditor #999\nRows: 40. MARK-DB')
        self.assertEqual([d['text'][-7:] for d in team.relay.drafts()], ['MARK-DA', 'MARK-DB'])
        team.got('coder')
        team.say('coder', 'PAIR-NOTHING')  # a quiet answer to the note gives nothing up
        self.assertEqual(len(team.relay.drafts()), 2)
        team.say('coder', 'PAIR-DRAFT D1 drop')
        self.assertEqual([d['id'] for d in team.relay.drafts()], ['D2'])

    def test_an_unrelated_send_in_reply_to_the_note_leaves_the_draft_open(self):
        for shape, lead, leaf in EDGES:
            team = team_at(shape, lead, leaf)
            team.say(leaf, f'PAIR-FYI {lead} #999\nThe table has 40 rows. MARK-DB')  # held: D1
            self.assertIn('Draft D1', team.got(leaf))
            team.say(leaf, f'PAIR-FYI {lead}\nThe build is green. MARK-OTHER')  # sent, but not D1 corrected
            self.assertEqual([d['id'] for d in team.relay.drafts()], ['D1'], shape)

    def test_the_corrected_reply_to_the_note_resends_its_draft(self):
        for shape, lead, leaf in EDGES:
            team = team_at(shape, lead, leaf)
            team.say(leaf, f'PAIR-FYI {lead} #999\nThe table has 40 rows. MARK-DB')
            team.got(leaf)
            team.say(leaf, f'PAIR-FYI {lead}\nThe table has 40 rows. MARK-DB-FIXED')
            self.assertEqual(team.relay.drafts(), [], shape)
            self.assertEqual([d['id'] for d in team.relay.drafts('resent')], ['D1'], shape)

    def test_the_ladder_quotes_only_a_confirmed_part_to_that_reader_on_that_item(self):
        for shape, lead, leaf in EDGES:
            team = team_at(shape, lead, leaf)
            number = team.item('MARK-R').number
            team.say(leaf, f'MARK-PRE aloud.\n\nPAIR-FYI {lead} #{number}\nHalf done. MARK-OK\n---\nPAIR-NOTE\nMARK-NOTE')
            team.got(lead)
            team.say(lead, 'PAIR-NOTHING')
            for _ in range(8):  # the leaf's pane takes nothing; everyone else answers each note with nothing to send
                team.later(5, busy={team.topo.top: True})  # the top works on the task: only the leaf's item stalls
                for role in team.topo.order:
                    if role == leaf:
                        delivery = team.relay.next_delivery(leaf, team.now)
                        if delivery:
                            team.relay.delivery_not_started(delivery.id, team.now)
                    elif team.got(role):
                        team.say(role, 'PAIR-NOTHING')
            escalations = [m for m in team.state.messages.values() if m.kind == 'escalation']
            self.assertTrue(escalations, shape)
            for message in escalations:
                self.assertNotIn('MARK-PRE', message.body)
                self.assertNotIn('MARK-NOTE', message.body)
                if message.to != lead:
                    self.assertNotIn('MARK-OK', message.body, shape)
            self.assertIn('2 check-ins were typed to it; 0 started a turn.', escalations[0].body, shape)

    def quiet_holder(self, shape, lead, leaf, typed):
        """A team whose leaf holds a request and goes quiet: the runtime types its check-ins (typed) or nothing at
        all to it, and they start no turn; everyone else answers each note with nothing to send, and the top works on
        the task (only the leaf's item stalls)."""
        team = team_at(shape, lead, leaf)
        number = team.item('MARK-R').number
        team.say(leaf, f'PAIR-FYI {lead} #{number}\nHalf done. MARK-OK')
        team.got(lead)
        team.say(lead, 'PAIR-NOTHING')
        outcomes = []
        for _ in range(8):
            outcomes += team.later(5, busy={team.topo.top: True})
            for role in team.topo.order:
                if role != leaf and team.got(role):
                    team.say(role, 'PAIR-NOTHING')
                elif role == leaf and typed:
                    delivery = team.relay.next_delivery(leaf, team.now)
                    if delivery:
                        team.relay.delivery_not_started(delivery.id, team.now)
        return team, outcomes

    def test_an_escalation_never_counts_check_ins_that_were_not_typed(self):
        for shape, lead, leaf in EDGES:
            team, _ = self.quiet_holder(shape, lead, leaf, typed=False)
            escalations = [m.body for m in team.state.messages.values() if m.kind == 'escalation']
            self.assertTrue(escalations, shape)
            self.assertFalse([text for text in escalations if 'typed to it' in text], shape)

    def test_the_last_rung_stops_the_relay_as_stuck_with_what_is_left_in_the_notes_first(self):
        for shape, lead, leaf in EDGES:
            team, outcomes = self.quiet_holder(shape, lead, leaf, typed=True)
            number = team.item('MARK-R').number
            self.assertEqual((team.state.life, team.state.end_reason), ('stopped', 'stuck'), shape)
            self.assertTrue(team.relay.power_off_allowed())  # the runtime's own shutdown opt-in still decides
            kinds = [kind for _, _, kind, _ in team.state.notes]
            self.assertLess(kinds.index('left open'), kinds.index('summary'), shape)
            left = next(text for _, _, kind, text in team.state.notes if kind == 'left open')
            self.assertIn(f'#{number} with the {leaf}', left)
            alerts = [o for o in outcomes if o.what == 'alert']
            self.assertEqual(len(alerts), 1, shape)
            for text in [left] + [o.detail for o in outcomes]:  # facts only: no agent's words at any rung
                self.assertNotIn('MARK-OK', text)
                self.assertNotIn('Half done', text)


# --- held replies (release v4.0.4; decision relay-texts-v4-0-4) -----------------------------------------------------
LOOSE = 'I looked at the input and I think the loader should read the December sample first and then the rest. MARK-LOOSE'


def open_drafts(team):
    return sorted(d.id for d in team.state.drafts.values() if d.state == 'open')


def mail(team, role, marker):
    """What an agent or the human sent this role that holds marker."""
    return [m for m in team.state.messages.values() if m.to == role and m.sender != 'relay' and marker in m.body]


def loose_at(shape):
    """A team whose top answered its task with text under no header: the loose draft D1, its note waiting."""
    team = h.Team(shape)
    top = team.topo.top
    team.got(top)
    team.say(top, LOOSE)
    return team, top, team.topo.children(top)[0], 'D1'


def hard_at(shape, lead, leaf):
    """A team whose leaf holds a request and answered with an FYI on an item that does not exist: the draft D1."""
    team = team_at(shape, lead, leaf)
    team.say(leaf, f'PAIR-FYI {lead} #999\nThe table has 40 rows. MARK-DB')
    return team, 'D1'


class HeldDrafts(unittest.TestCase):
    """Pair and four: an ID line holds its ids and an explicit drop, nothing more; an ID with nothing to resend is held
    under the same draft; the forms the note teaches resend or drop (review 2 to 4 of the v4.0.4 plan)."""

    def test_more_on_the_id_line_is_held_and_the_draft_stays_with_nothing_sent(self):
        for shape in BOTH:
            team, top, child, draft = loose_at(shape)
            team.got(top)
            for line in (f'PAIR-DRAFT {draft} PAIR-REQUEST {child}: drop the file', f'PAIR-DRAFT {draft} PAIR-REQUEST {child}',
                         f'PAIR-DRAFT {draft} do not drop'):
                outcomes = team.say(top, line)
                self.assertTrue(team.held(outcomes), (shape, line))
                self.assertEqual((open_drafts(team), len(team.state.drafts)), ([draft], 1), (shape, line))
                self.assertEqual(mail(team, child, 'MARK-LOOSE'), [], (shape, line))
                note = team.got(top)
                self.assertIn(f'Draft {draft} is still held', note, (shape, line))
                self.assertIn(f'PAIR-DRAFT {draft}\n---\nPAIR-REQUEST {child}\n', note, (shape, line))

    def test_an_id_alone_is_held_under_the_same_draft_and_the_three_note_cap_holds(self):
        for shape, lead, leaf in EDGES:
            team, draft = hard_at(shape, lead, leaf)
            for _ in range(4):
                team.got(leaf)
                self.assertTrue(team.held(team.say(leaf, f'PAIR-DRAFT {draft}')), shape)
                self.assertEqual((open_drafts(team), len(team.state.drafts)), ([draft], 1), shape)
            empty = [n for n in repairs(team, leaf) if 'still needs its reply' in n]
            self.assertEqual(len(empty), 3, shape)
            self.assertIn(h.notes.LAST_REPAIR, empty[-1], shape)
            self.assertIn('an ID alone cannot mark a draft resent', empty[0], shape)
            self.assertEqual(mail(team, lead, 'MARK-DB'), [], shape)

    def test_the_forms_the_note_teaches_resend_or_drop_and_reach_the_receiver(self):
        for shape, lead, leaf in EDGES:
            team, draft = hard_at(shape, lead, leaf)
            team.say(leaf, f'PAIR-DRAFT {draft}\n---\nPAIR-FYI {lead}\nThe table has 40 rows. MARK-FIX')
            self.assertEqual((open_drafts(team), team.state.drafts[draft].state), ([], 'resent'), shape)
            self.assertEqual(len(mail(team, lead, 'MARK-FIX')), 1, shape)
            team, draft = hard_at(shape, lead, leaf)
            team.say(leaf, f'PAIR-FYI {lead} #998\nThe second count. MARK-DB2')    # D2
            team.say(leaf, 'PAIR-DRAFT D1 D2\n---\nPAIR-FYI ' + lead + '\nBoth counts. MARK-BOTH')
            self.assertEqual([d.state for d in team.state.drafts.values()], ['resent', 'resent'], shape)
            for line in ('PAIR-DRAFT D1 drop', 'PAIR-DRAFT D1, D2 drop', 'PAIR-DRAFT D1 and D2: drop.'):
                team, draft = hard_at(shape, lead, leaf)
                team.say(leaf, f'PAIR-FYI {lead} #998\nThe second count. MARK-DB2')
                team.say(leaf, line)
                dropped = sorted(d.id for d in team.state.drafts.values() if d.state == 'dropped')
                self.assertEqual(dropped, ['D1'] if line == 'PAIR-DRAFT D1 drop' else ['D1', 'D2'], (shape, line))
                self.assertEqual(mail(team, lead, 'MARK-DB'), [], (shape, line))
        for shape in BOTH:
            for reply in ('PAIR-DRAFT D1\n---\nPAIR-REQUEST {child}', 'PAIR-DRAFT D1\nPAIR-REQUEST {child}'):
                team, top, child, draft = loose_at(shape)
                team.got(top)
                team.say(top, reply.format(child=child))   # the note's three lines, and the two lines it taught before
                self.assertEqual(team.state.drafts[draft].state, 'resent', (shape, reply))
                self.assertEqual([m.kind for m in mail(team, child, 'MARK-LOOSE')], ['request'], (shape, reply))

    def test_a_hard_and_a_loose_draft_in_one_batch_then_a_clean_done(self):
        for shape in BOTH:
            team, top, child, loose = loose_at(shape)
            team.say(top, f'PAIR-FYI {child} #999\nUse the December rows. MARK-HARD')   # its own turn: D2
            batch = team.got(top)
            self.assertIn('draft D1: it had no header', batch, shape)
            self.assertIn('Draft D2', batch, shape)
            team.say(top, f'PAIR-DRAFT D1\n---\nPAIR-REQUEST {child}')
            self.assertEqual(open_drafts(team), ['D2'], shape)        # one note each in the batch: only D1 named
            self.assertTrue(team.held(team.say(top, 'PAIR-DRAFT D2')), shape)
            self.assertEqual((open_drafts(team), len(team.state.drafts)), (['D2'], 2), shape)
            team.say(top, 'PAIR-DRAFT D2 drop')
            self.assertEqual(open_drafts(team), [], shape)
            number = team.item('MARK-LOOSE').number
            team.got(child)
            team.say(child, f'PAIR-REPLY #{number}\nDone.')
            team.got(top)
            team.say(top, 'PAIR-DONE\nAll of it is checked.')
            self.assertEqual(team.state.end_reason, 'done', shape)
            self.assertEqual(mail(team, child, 'MARK-HARD'), [], shape)

    def test_on_a_human_turn_an_empty_draft_line_stays_private_and_gets_no_note(self):
        for shape, lead, leaf in EDGES:
            team, draft = hard_at(shape, lead, leaf)
            before = len(repairs(team, leaf))
            team.relay.human_typed(leaf, 'Is the draft sent?', team.now)
            outcomes = team.say(leaf, f'PAIR-DRAFT {draft}', origin='you')
            self.assertEqual(outcomes[0].what, 'private', shape)
            self.assertIn('still needs its reply', outcomes[0].detail, shape)
            self.assertEqual((len(repairs(team, leaf)), open_drafts(team), len(team.state.drafts)),
                             (before, [draft], 1), shape)

    def test_the_resend_on_matching_words_is_as_before(self):
        """The reply to a note that carries the draft's words resolves it, as release v4 did; the texts promise only
        that an ID alone cannot (review 4: a change to this matching is separate). An unrelated note resolves nothing."""
        for shape, lead, leaf in EDGES:
            team, draft = hard_at(shape, lead, leaf)
            team.got(leaf)
            team.say(leaf, 'PAIR-NOTE\nThe weather is fine today.')
            self.assertEqual(open_drafts(team), [draft], shape)
            team.got(leaf)                                            # nothing is typed: the note was read
            team.say(leaf, 'PAIR-WAIT 20m\nThe table has 40 rows. MARK-DB')  # its own turn: no note in it
            self.assertEqual(open_drafts(team), [draft], shape)
            team, draft = hard_at(shape, lead, leaf)
            team.got(leaf)
            team.say(leaf, 'PAIR-WAIT 20m\nThe table has 40 rows. MARK-DB')  # in reply to the note, its words
            self.assertEqual((team.state.drafts[draft].state, mail(team, lead, 'MARK-DB')), ('resent', []), shape)


# --- when nobody is there (release v4.0.1; decisions question-under-shutdown, wait-alarm-v4, explicit-answers-v4) ----
BOTH = ('pair', 'four')


def stuck_team(shape, task='Build the loader. MARK-TASK'):
    """A team whose top holds the task and has said PAIR-STUCK (question #1); the shutdown is off."""
    team = h.Team(shape, task=task)
    top = team.topo.top
    team.got(top)
    team.say(top, 'PAIR-STUCK\nWhich database should the loader write to? MARK-Q')
    return team


def minutes(team, count, busy=None):
    """count one-minute ticks; every effect they gave."""
    out = []
    for _ in range(count):
        out += team.later(1, busy=busy if busy is not None else {})
    return out


class QuestionUnderShutdown(unittest.TestCase):
    def test_with_the_shutdown_on_the_question_expires_once_and_a_second_stuck_stops_the_relay(self):
        for shape in BOTH:
            team = stuck_team(shape)
            top = team.topo.top
            team.relay.shutdown_switch(True, team.now, team.now)
            self.assertEqual([o.what for o in minutes(team, 29)], [], shape)
            outcomes = minutes(team, 2)
            self.assertEqual([o.what for o in outcomes], ['expired'], shape)
            self.assertEqual(team.state.questions[1].state, 'expired', shape)
            note = team.got(top)
            self.assertIn('Your question #1 ("Which database should the loader write to? MARK-Q") was not answered within '
                          '30 minutes', note, shape)
            self.assertIn('Go on only within the permission you already have', note, shape)
            self.assertNotIn('safest', note, shape)
            self.assertIn('PAIR-DONE', note, shape)              # the top may end; it holds the task
            self.assertEqual(minutes(team, 60), [], shape)       # told once, nothing more
            outcomes = team.say(top, 'PAIR-STUCK\nI still cannot choose. MARK-AGAIN')
            self.assertEqual([o.what for o in outcomes], ['stopped'], shape)
            self.assertEqual((team.state.life, team.state.end_reason), ('stopped', 'stuck'), shape)
            self.assertTrue(team.relay.power_off_allowed(), shape)
            notes = [(kind, text) for _, _, kind, text in team.state.notes]
            self.assertIn(('question', 'Question #1, never answered: Which database should the loader write to? MARK-Q'),
                          notes, shape)
            self.assertTrue(any(kind == 'left open' and '#1' in text for kind, text in notes), shape)

    def test_with_the_shutdown_off_the_question_waits_with_no_effect_at_all(self):
        for shape in BOTH:
            team = stuck_team(shape)
            self.assertEqual(minutes(team, 300), [], shape)
            self.assertEqual((team.state.life, team.state.questions[1].state), ('running', 'open'), shape)

    def test_a_late_answer_by_its_number_still_reaches_the_asker_and_ends_the_notice(self):
        for shape in BOTH:
            team = stuck_team(shape)
            top = team.topo.top
            team.relay.shutdown_switch(True, team.now, team.now)
            minutes(team, 31)
            outcomes = team.relay.answer('Use the archive database.', team.now, question=1)
            self.assertEqual([(o.what, o.role) for o in outcomes], [('answer', top)], shape)
            self.assertIn('Use the archive database.', team.got(top), shape)
            outcomes = team.say(top, 'PAIR-STUCK\nA new problem: the disk is full. MARK-NEW')
            self.assertEqual([o.what for o in outcomes], ['stuck'], shape)   # an ordinary new question
            self.assertEqual(team.state.life, 'running', shape)

    def test_switching_the_shutdown_off_and_on_restarts_the_count_and_ends_the_notice(self):
        for shape in BOTH:
            team = stuck_team(shape)
            top = team.topo.top
            team.relay.shutdown_switch(True, team.now, team.now)
            minutes(team, 20)
            team.relay.shutdown_switch(False, None, team.now)
            minutes(team, 20)
            team.relay.shutdown_switch(True, team.now, team.now)               # a new shutdown period
            self.assertEqual([o.what for o in minutes(team, 29)], [], shape)
            self.assertEqual([o.what for o in minutes(team, 2)], ['expired'], shape)
            team.got(top)
            team.relay.shutdown_switch(False, None, team.now)                  # off: the notice ends
            outcomes = team.say(top, 'PAIR-STUCK\nStill no database. MARK-OFF')
            self.assertEqual([o.what for o in outcomes], ['stuck'], shape)
            self.assertEqual(team.state.life, 'running', shape)

    def test_a_queued_notice_read_beside_a_later_answer_or_after_the_switch_went_off_stops_nothing(self):
        """The notice waits in the queue while the answer comes or the switch goes off: it is typed as written (its
        stop is conditional on the notice standing), the answer is headed as late, and PAIR-STUCK is a new question."""
        for shape in BOTH:
            for after in ('answer', 'off'):
                team = stuck_team(shape)
                top = team.topo.top
                team.relay.shutdown_switch(True, team.now, team.now)
                minutes(team, 31, busy={top: True})                         # the top is busy: the notice waits
                if after == 'answer':
                    team.relay.answer('Use the archive database.', team.now, question=1)
                else:
                    team.relay.shutdown_switch(False, None, team.now)
                text = team.got(top)
                self.assertIn('was not answered within 30 minutes', text, (shape, after))
                self.assertIn('While this notice stands, PAIR-STUCK again stops the relay as stuck.', text, (shape, after))
                if after == 'answer':
                    self.assertIn('late answer to your question]', text, shape)
                    self.assertIn('Use the archive database.', text, shape)
                outcomes = team.say(top, 'PAIR-STUCK\nStill unsure. MARK-AFTER')
                self.assertEqual(([o.what for o in outcomes], team.state.life), (['stuck'], 'running'), (shape, after))

    def test_the_confirmation_before_done_says_what_repeating_it_does(self):
        for shape in BOTH:
            team = h.Team(shape)
            top, child = team.topo.top, team.topo.children(team.topo.top)[0]
            team.got(top)
            team.say(top, f'PAIR-REQUEST {child}\nCheck the input. MARK-C')
            team.say(top, 'PAIR-DONE\nAll of it is checked.')
            text = team.got(top)
            self.assertIn('To end anyway, repeat PAIR-DONE in this reply. Anything still outstanding makes the finish '
                          'partial.', text, shape)
            team.say(top, 'PAIR-DONE\nEnd it.')
            self.assertEqual(team.state.end_reason, 'partial', shape)

    def test_any_other_valid_reply_ends_the_notice(self):
        for shape in BOTH:
            team = stuck_team(shape)
            top = team.topo.top
            team.relay.shutdown_switch(True, team.now, team.now)
            minutes(team, 31)
            team.got(top)
            team.say(top, 'PAIR-NOTE\nI took the archive database, the safest choice.')
            outcomes = team.say(top, 'PAIR-STUCK\nThe archive is read-only. MARK-RO')
            self.assertEqual([o.what for o in outcomes], ['stuck'], shape)
            self.assertEqual(team.state.life, 'running', shape)

    def test_a_stalled_helper_never_stops_the_relay_before_the_question_expires(self):
        for shape in BOTH:
            team = h.Team(shape)
            top = team.topo.top
            child = team.topo.children(top)[0]
            team.got(top)
            team.say(top, f'PAIR-REQUEST {child}\nCheck the input. MARK-C')
            team.got(child)
            team.say(child, 'PAIR-NOTHING')                                    # it holds #2 and does nothing
            team.say(top, 'PAIR-STUCK\nWhich database? MARK-Q')
            team.relay.shutdown_switch(True, team.now, team.now)
            outcomes = minutes(team, 29)
            self.assertIn('check-in', [o.what for o in outcomes], shape)       # the lower rungs still happen
            self.assertEqual(team.state.life, 'running', shape)
            self.assertEqual([o.what for o in minutes(team, 2)][:1], ['expired'], shape)
            self.assertEqual(team.state.life, 'running', shape)                # its rung starts again
            minutes(team, 5)
            self.assertEqual((team.state.life, team.state.end_reason), ('stopped', 'stuck'), shape)

    def test_a_relay_with_no_task_and_no_question_waits_for_ever(self):
        for shape in BOTH:
            team = h.Team(shape, task='')
            team.got(team.topo.top)
            team.say(team.topo.top, 'PAIR-NOTHING')
            team.relay.shutdown_switch(True, team.now, team.now)
            self.assertEqual(minutes(team, 600), [], shape)
            self.assertEqual(team.state.life, 'running', shape)


def waiting_team(shape):
    """A team whose leaf holds a request (MARK-R) from its lead and has its first PAIR-WAIT running."""
    lead, leaf = {'pair': ('orchestrator', 'coder'), 'four': ('auditor', 'coder')}[shape]
    team = h.Team(shape)
    if lead != team.topo.top:
        team.got(team.topo.top)
        team.say(team.topo.top, 'PAIR-HANDOFF\nPlan: run the export. MARK-P')
        team.got(lead)
    else:
        team.got(lead)
    team.say(lead, f'PAIR-REQUEST {leaf}\nRun the export. MARK-R')
    team.got(leaf)
    team.say(leaf, 'PAIR-WAIT 30m\nThe export runs.')
    return team, lead, leaf


def renew(team, leaf, text='PAIR-WAIT 30m\nThe export runs.'):
    """Wait for the wake-up, take it, and answer with text; the effects of that turn."""
    for _ in range(40):
        team.later(1, busy={})
        if team.got(leaf) is not None:
            return team.say(leaf, text)
    raise AssertionError('no wake-up came')


def read(team, role):
    """The role takes what waits for it and answers with nothing to send."""
    if team.got(role) is not None:
        team.say(role, 'PAIR-NOTHING')


class WaitAlarm(unittest.TestCase):
    def told(self, team, lead):
        return [m for m in team.state.messages.values() if m.to == lead and m.kind == 'escalation' and 'renewed' in m.body]

    def test_ten_renewals_over_five_hours_tell_the_lead_exactly_once(self):
        for shape in BOTH:
            team, lead, leaf = waiting_team(shape)
            for _ in range(10):
                renew(team, leaf)
            found = self.told(team, lead)
            self.assertEqual(len(found), 1, shape)
            self.assertIn(f'#{team.item("MARK-R").number}', found[0].body, shape)

    def test_no_alarm_before_two_wake_ups_and_none_for_a_wait_renewed_early(self):
        for shape in BOTH:
            team, lead, leaf = waiting_team(shape)
            team.say(leaf, 'PAIR-WAIT 30m\nThe export runs.')     # renewed on its own turn, before any wake-up
            team.say(leaf, 'PAIR-WAIT 30m\nThe export runs.')
            self.assertEqual(team.item('MARK-R').wakes, 0, shape)
            renew(team, leaf)
            self.assertEqual((team.item('MARK-R').wakes, self.told(team, lead)), (1, []), shape)

    def test_two_wait_parts_answering_one_wake_up_count_once(self):
        for shape in BOTH:
            team, lead, leaf = waiting_team(shape)
            renew(team, leaf, 'PAIR-WAIT #%d 30m\nThe export runs.\n---\nPAIR-WAIT 30m\nStill.'
                  % team.item('MARK-R').number)
            self.assertEqual(team.item('MARK-R').wakes, 1, shape)

    def test_a_new_report_resets_the_count_and_the_alarm_never_comes_twice(self):
        for shape in BOTH:
            team, lead, leaf = waiting_team(shape)
            renew(team, leaf, 'Rows 1 to 100 exported.\nPAIR-WAIT 30m')   # a report: new words
            read(team, lead)                                                 # it reached the lead
            self.assertEqual(team.item('MARK-R').wakes, 0, shape)
            renew(team, leaf, 'Rows 1 to 100 exported.\nPAIR-WAIT 30m')   # the same words again: no reset
            read(team, lead)
            self.assertEqual(team.item('MARK-R').wakes, 1, shape)
            for _ in range(4):
                renew(team, leaf, 'Rows 1 to 100 exported.\nPAIR-WAIT 30m')
                read(team, lead)
            self.assertEqual(len(self.told(team, lead)), 1, shape)
            renew(team, leaf, 'Rows 1 to 900 exported.\nPAIR-WAIT 30m')   # new again
            read(team, lead)
            for _ in range(4):
                renew(team, leaf, 'Rows 1 to 900 exported.\nPAIR-WAIT 30m')
                read(team, lead)
            self.assertEqual(len(self.told(team, lead)), 1, shape)          # once in the item's life

    def test_the_counts_survive_a_reload_of_the_saved_state(self):
        from wb_relay.protocol import state_io
        for shape in BOTH:
            team, lead, leaf = waiting_team(shape)
            renew(team, leaf)
            again = reopened(team.relay)
            item = next(i for i in again.state.items.values() if 'MARK-R' in i.body)
            self.assertEqual((item.wakes, item.woke, item.alarmed), (1, team.item('MARK-R').woke, False), shape)
            self.assertEqual(state_io.dump(again.state), state_io.dump(team.state), shape)


class LateCheckpoint(unittest.TestCase):
    def paused(self, shape):
        team, lead, leaf = waiting_team(shape)
        team.relay.pause('stop for the night', team.now, {leaf: True})
        team.got(leaf)
        return team, leaf

    def test_a_checkpoint_after_resume_is_kept_as_a_note(self):
        for shape in BOTH:
            team, leaf = self.paused(shape)
            team.relay.resume(team.now)
            outcomes = team.say(leaf, 'Done: half the rows. Running: nothing. Resume: rerun the export. MARK-CP')
            self.assertEqual([o.what for o in outcomes], ['late checkpoint'], shape)
            self.assertIn('MARK-CP', team.state.notes[-1][3], shape)
            self.assertEqual(team.state.life, 'running', shape)

    def test_a_checkpoint_for_an_earlier_pause_never_counts_for_the_next_one(self):
        for shape in BOTH:
            team, leaf = self.paused(shape)
            team.relay.resume(team.now)
            team.relay.pause('again', team.now, {leaf: True})
            outcomes = team.say(leaf, 'The first pause\'s checkpoint. MARK-CP1')
            self.assertEqual([o.what for o in outcomes], ['late checkpoint'], shape)
            self.assertEqual(team.state.pause['in'], [], shape)
            team.got(leaf)                                         # the second pause's own request
            outcomes = team.say(leaf, 'The second checkpoint. MARK-CP2')
            self.assertEqual(([o.what for o in outcomes], team.state.pause['in']), (['checkpoint'], [leaf]), shape)


class TypedControls(unittest.TestCase):
    def test_pause_as_the_first_or_the_last_line_with_and_without_a_reason(self):
        cases = (('PAIR-PAUSE', None), ('PAIR-PAUSE: lunch', 'lunch'), ('Going out for lunch.\nPAIR-PAUSE', 'Going out for lunch.'),
                 ('PAIR-PAUSE\nback at two', 'back at two'))
        for shape in BOTH:
            for text, reason in cases:
                team = h.Team(shape)
                role = team.topo.leaves[-1]
                outcomes = team.relay.human_typed(role, text, team.now)
                self.assertEqual(team.state.life, 'paused', (shape, text))
                expected = reason or f"paused from the {role}'s pane"
                self.assertEqual(team.state.pause['reason'], expected, (shape, text))
                self.assertIn('paused', [o.what for o in outcomes], (shape, text))

    def test_pause_in_the_middle_of_a_message_pauses_nothing(self):
        self.assertIsNone(h.grammar.pause_reason('Please do not PAIR-PAUSE yet.\nCarry on.'))
        self.assertIsNone(h.grammar.pause_reason('Carry on.'))
        self.assertEqual(h.grammar.pause_reason('pair_pause.'), '')

    def test_typing_to_a_member_with_a_question_leaves_it_open_and_says_where_to_answer_once(self):
        for shape in BOTH:
            team = h.Team(shape)
            top = team.topo.top
            team.got(top)
            team.say(top, 'PAIR-ASK\nThe December sample?')
            first = team.relay.human_typed(top, 'Yes, the December one.', team.now)
            self.assertEqual([o.what for o in first], ['question open'], shape)
            team.relay.turn_ended(top, 'Understood.', team.now, origin='you')
            self.assertEqual(team.state.questions[1].state, 'open', shape)
            self.assertEqual([o.what for o in team.relay.human_typed(top, 'And thanks.', team.now)], [], shape)

    def test_a_note_with_a_question_mark_stays_a_note(self):
        for shape in BOTH:
            team = h.Team(shape)
            top = team.topo.top
            team.got(top)
            outcomes = team.say(top, 'PAIR-NOTE\nI used the December sample; was that right?')
            self.assertEqual([o.what for o in outcomes], ['note'], shape)
            self.assertEqual(team.state.questions, {}, shape)

    def test_the_status_says_when_there_is_something_to_resume(self):
        for shape in BOTH:
            team = stuck_team(shape)
            self.assertFalse(team.relay.status()['resumable'], shape)          # waiting on a question: nothing to resume
            team.relay.pause('lunch', team.now, {})
            self.assertTrue(team.relay.status()['resumable'], shape)
            team.relay.resume(team.now)
            team.relay.finish(team.now)
            self.assertFalse(team.relay.status()['resumable'], shape)


class SavedRelays(unittest.TestCase):
    """A7: a relay saved by release v4 (recorded with that code in saved/) loads, resumes, pauses again and goes through
    the real journal."""

    def load(self, shape):
        data = json.loads((Path(__file__).resolve().parent / 'saved' / f'v4-{shape}.json').read_text())
        return h.Relay.restore(data, f'{h.FOLDER}/v4/{shape}'), data

    def test_a_v4_relay_loads_with_every_new_field_at_its_default(self):
        for shape in BOTH:
            relay, data = self.load(shape)
            st = relay.state
            self.assertEqual((st.life, st.shutdown, st.counters['pause']), ('paused', None, 0), shape)
            self.assertEqual({k: v for k, v in st.counters.items() if k != 'pause'}, data['counters'], shape)
            self.assertTrue(all(i.wakes == 0 and not i.alarmed for i in st.items.values()), shape)
            self.assertTrue(all(not q.notice for q in st.questions.values()), shape)
            self.assertEqual(len(st.timers), 1, shape)

    def test_from_the_loaded_state_resume_pause_again_and_the_old_checkpoint_is_a_note(self):
        from wb_relay.protocol import state_io
        for shape in BOTH:
            relay, _ = self.load(shape)
            leaf = next(d.to for d in relay.state.deliveries.values() if d.state == 'started')
            delivery = next(d.id for d in relay.state.deliveries.values() if d.state == 'started')
            self.assertEqual([o.what for o in relay.turn_ended(leaf, 'Checkpoint. MARK-OLD', 200.0, delivery=delivery)],
                             ['late checkpoint'], shape)                 # its request names no pause: one that is over
            self.assertEqual([o.what for o in relay.resume(210.0)], ['resumed'], shape)
            self.assertEqual([o.what for o in relay.pause('again', 220.0, {leaf: True})], ['paused'], shape)
            self.assertEqual(relay.state.pause['number'], 1, shape)
            again = h.Relay.restore(json.loads(json.dumps(state_io.dump(relay.state))), f'{h.FOLDER}/v4/{shape}')
            self.assertEqual(state_io.dump(again.state), state_io.dump(relay.state), shape)

    def test_the_loaded_state_goes_through_the_real_journal(self):
        import tempfile
        from wb_relay.protocol import state_io
        from wb_relay.runtime import protocol_api
        from wb_relay.runtime.journal import Journal
        for shape in BOTH:
            relay, _ = self.load(shape)
            relay.resume(300.0)
            folder = Path(tempfile.mkdtemp(prefix='v4-saved-journal-'))
            self.addCleanup(__import__('shutil').rmtree, folder, ignore_errors=True)
            journal = Journal(folder, protocol_api.CODEC)
            try:
                journal.commit('k1', 'resume', None, 300.0, {}, [], json.dumps(state_io.dump(relay.state), sort_keys=True),
                               {'turns': {}}, [])
                state, _, _ = journal.last()
                back = protocol_api.restore(state, f'{h.FOLDER}/v4/{shape}')
                self.assertEqual(state_io.dump(back.state), state_io.dump(relay.state), shape)
            finally:
                journal.close()


class TextAboveNothing(unittest.TestCase):
    """Pair and four: text above PAIR-NOTHING keeps the routing release v4 gave it; only the advice changed (U3 and the
    fault's sentence; decision: relay-texts-v4-0-4)."""

    def test_a_leaf_bound_to_its_request_answers_it_and_with_a_request_of_its_own_open_updates_it(self):
        for shape, lead, leaf in EDGES:
            team = team_at(shape, lead, leaf)
            number = team.item('MARK-R').number
            team.say(leaf, 'Exported 40 rows. MARK-ABOVE\nPAIR-NOTHING')
            self.assertEqual([(m.kind, m.about) for m in mail(team, lead, 'MARK-ABOVE')], [('reply', number)], shape)
            self.assertEqual(team.item('MARK-R').state, 'answered', shape)
            team = team_at(shape, lead, leaf)
            number = team.item('MARK-R').number
            team.say(leaf, f'PAIR-REQUEST {lead}\nWhich month? MARK-ASKED\n---\nPAIR-WAIT #{number} 1m\nIt runs.')
            team.later(2, busy={})
            self.assertIn('your PAIR-WAIT is over', team.got(leaf), shape)      # a wake on #number binds the turn
            team.say(leaf, 'Still exporting. MARK-ABOVE\nPAIR-NOTHING')
            self.assertEqual([(m.kind, m.what) for m in mail(team, lead, 'MARK-ABOVE')],
                             [('fyi', f'update on #{number} · it stays open')], shape)
            self.assertEqual(team.item('MARK-R').state, 'open', shape)

    def test_an_unbound_leaf_reports_to_a_lead_it_owes_and_otherwise_keeps_its_text(self):
        for shape, lead, leaf in EDGES:
            team = team_at(shape, lead, leaf)
            team.say(leaf, 'PAIR-WAIT 20m\nMy build runs.')                 # the turn on the request ends
            team.say(leaf, 'Half of it is exported. MARK-ABOVE\nPAIR-NOTHING')   # its own turn: it owes its lead
            self.assertEqual([(m.kind, m.what) for m in mail(team, lead, 'MARK-ABOVE')],
                             [('fyi', f'progress on #{team.item("MARK-R").number} · it stays open')], shape)
            team = h.Team(shape)
            team.say(leaf, 'Nothing is owed to anyone. MARK-ABOVE\nPAIR-NOTHING')
            self.assertEqual([m for m in team.state.messages.values() if 'MARK-ABOVE' in m.body], [], shape)

    def test_a_hub_a_human_turn_and_nothing_alone_send_nothing(self):
        for shape, lead, leaf in EDGES:
            team = team_at(shape, lead, leaf)
            team.say(lead, 'I will wait for the export. MARK-ABOVE\nPAIR-NOTHING')
            team.relay.human_typed(leaf, 'How is it going?', team.now)
            team.say(leaf, 'Fine, exporting. MARK-ABOVE\nPAIR-NOTHING', origin='you')
            self.assertEqual([m for m in team.state.messages.values() if 'MARK-ABOVE' in m.body], [], shape)
            team = team_at(shape, lead, leaf)
            outcomes = team.say(leaf, 'PAIR-NOTHING')
            self.assertEqual(([o.what for o in outcomes], team.item('MARK-R').state), (['quiet'], 'open'), shape)
            self.assertEqual([m for m in team.state.messages.values() if m.to == lead and m.sender == leaf], [], shape)

class LegalMoves(unittest.TestCase):
    """Every shape: a relay line under an escalation, an FYI or a loop note names only moves the relay accepts from its
    reader (decision: relay-texts-v4-0-4)."""

    def moves(self, topo, role, text):
        """(word, receiver or number) of each PAIR- move the text suggests."""
        return re.findall(r'PAIR-([A-Z]+)(?: ([a-z]+|#\d+))?', text)

    def test_an_escalation_names_a_linked_receiver_and_cancels_only_the_issuers_own_item(self):
        from wb_relay.protocol.types import Item
        for shape in h.SHAPES:
            topo = h.topology.get(shape)
            for reader in topo.hubs:
                for holder in [r for r in topo.order if topo.above(reader, r)]:
                    for issuer in {reader, topo.lead(holder)} | ({'human'} if holder == topo.top else set()):
                        for kind in ('request', 'task'):
                            item = Item(41, kind, issuer, holder, 'x')
                            text = footer.escalate(topo, reader, item)
                            with self.subTest(shape=shape, reader=reader, holder=holder, issuer=issuer, kind=kind):
                                for word, target in self.moves(topo, reader, text):
                                    if word == 'REQUEST':
                                        self.assertTrue(topo.linked(reader, target), text)
                                    if word == 'CANCEL':
                                        self.assertEqual((issuer, kind), (reader, 'request'), text)
                                self.assertIn('#41', text)
                                self.assertNotIn('PAIR-REQUEST ' + holder + ' #', text)   # the number goes in the text
                                if not topo.linked(reader, holder):
                                    self.assertIn(f'the {topo.path(reader, holder)} can reach the {holder}', text)

    def test_an_escalation_about_a_closed_item_suggests_nothing(self):
        from wb_relay.protocol.types import Message
        team = team_at('four', 'auditor', 'coder')
        item = team.item('MARK-R')
        item.state = 'answered'
        message = Message(99, 'orchestrator', 'relay', 'escalation', 'x', about=item.number)
        self.assertEqual(footer.footer(team.state, team.topo, 'orchestrator', [message], False, lambda r: []), '')

    def test_a_suggested_update_request_reads_and_reaches_the_agent_it_names(self):
        for shape, lead, leaf in EDGES:
            team = team_at(shape, lead, leaf)
            top = team.topo.top
            item = team.item('MARK-R')
            line = footer.escalate(team.topo, top, item)
            to = re.search(r'PAIR-REQUEST ([a-z]+)', line)[1]
            team.say(top, f'PAIR-REQUEST {to}\nAn update on #{item.number}, please. MARK-UPDATE')
            self.assertEqual([m.to for m in mail(team, to, 'MARK-UPDATE')], [to], shape)

    def test_the_fyi_line_offers_accept_only_with_nothing_open_below(self):
        for shape, lead, leaf in EDGES:
            team = team_at(shape, lead, leaf)
            number = team.item('MARK-R').number
            team.say(leaf, f'PAIR-REQUEST {lead}\nWhich month? MARK-CHILD')
            team.got(lead)
            team.say(lead, 'PAIR-NOTHING')                                   # the child request stays open
            team.say(leaf, f'PAIR-FYI {lead} #{number}\nHalf done.')
            text = team.got(lead)
            self.assertIn(f'progress on #{number}', text, shape)
            self.assertNotIn('PAIR-ACCEPT', text, shape)
            child = team.item('MARK-CHILD').number
            team.say(lead, f'PAIR-REPLY #{child}\nDecember.')
            team.got(leaf)
            team.say(leaf, f'PAIR-FYI {lead} #{number}\nAll rows are in. MARK-LATER')
            self.assertIn(f'PAIR-ACCEPT #{number}', team.got(lead), shape)
            team.say(lead, f'PAIR-ACCEPT #{number}\nChecked: 40 rows.')
            self.assertEqual(team.item('MARK-R').state, 'accepted', shape)

    def test_a_loop_note_names_whom_the_top_instructs_and_the_humans_alarm_keeps_its_step(self):
        for shape in h.SHAPES:
            topo = h.topology.get(shape)
            for a, b in [(r, topo.lead(r)) for r in topo.order[1:] if topo.lead(r) != topo.top]:
                text = h.notes.loop(a, b, 3, [41], next(r for r in (a, b) if topo.linked(topo.top, r)))
                self.assertIn(f'Give the {b} the next step for both agents.', text, shape)
        self.assertIn('Tell them what to do next.', h.notes.loop('orchestrator', 'coder', 3, [41]))


class HeadersInProse(unittest.TestCase):
    """Pair and four: a control word in prose is safe in backticks; real headers with list or bold marks stay headers;
    receivers and timers are what the reader made of each (review 5 of the v4.0.4 plan)."""

    def run_case(self, shape, text):
        team = h.Team(shape)
        top = team.topo.top
        child = team.topo.children(top)[0]
        team.got(top)
        outcomes = team.say(top, text.format(child=child))
        sent = [(m.to, m.kind) for m in team.state.messages.values() if m.sender == top and m.kind == 'request']
        timers = sorted(t.role for t in team.state.timers.values())
        return bool(team.held(outcomes)), sent, timers, child, top

    def test_each_case_reaches_whom_it_names_and_starts_only_the_timer_it_names(self):
        cases = {
            '6. **PAIR-WAIT** is for your own job.\nPAIR-REQUEST {child}\nFind N.': 'held',
            '6. **`PAIR-WAIT`** is for your own job.\nPAIR-REQUEST {child}\nFind N.': 'request',
            '**PAIR-REQUEST {child}**\nFind N.': 'request',
            '1. PAIR-REQUEST {child}\nFind N.': 'request',
            'For example:\n```\nPAIR-WAIT 20m\n```\nPAIR-REQUEST {child}\nFind N.': 'request',
            'PAIR-REQUEST {child}\nFind N.\nPAIR-NOTE\nFor the human.': 'held',
            'PAIR-REQUEST {child}\nFind N.\nPAIR-WAIT 20m': 'request and timer',
        }
        for shape in BOTH:
            for text, expect in cases.items():
                held, sent, timers, child, top = self.run_case(shape, text)
                with self.subTest(shape=shape, text=text):
                    self.assertEqual(held, expect == 'held')
                    self.assertEqual(sent, [] if held else [(child, 'request')])
                    self.assertEqual(timers, [top] if expect == 'request and timer' else [])

    def test_the_fault_on_a_header_in_a_part_teaches_the_rule_and_the_backticks(self):
        team = h.Team('four')
        team.got('orchestrator')
        team.say('orchestrator', '6. **PAIR-WAIT** is for your own job.\nPAIR-REQUEST researcher\nFind N.')
        note = team.got('orchestrator')
        self.assertIn('For a new part, put --- alone above its header. For prose, put the control word in backticks.',
                      note)


class Estimates(unittest.TestCase):
    """The relay line under a timed request shows the estimate apart from the example wait, which stays within one
    wait's limits (review 10 of the v4.0.4 plan); the WAIT entry states those limits and the default as the code has
    them."""

    def line(self, span):
        team = h.Team('pair')
        team.say('orchestrator', f'PAIR-REQUEST coder {span}'.strip() + '\nRun the export. MARK-R')
        return team.got('coder').split('[relay → coder] ')[-1]

    def test_estimates_read_as_said_and_the_example_stays_within_a_wait(self):
        for span, shown, example in (('30s', 'expects under a minute', '1m'), ('1m', 'expects at least 1 minute', '1m'),
                                     ('90s', 'expects at least 1 minute', '2m'), ('1.5h', 'at least 90 minutes', '90m'),
                                     ('300m', 'expects at least 300 minutes', '240m')):
            line = self.line(span)
            self.assertIn(shown, line, span)
            self.assertIn(f'PAIR-WAIT #2 {example} with the time it needs', line, span)
        self.assertNotIn('expects', self.line(''))

    def test_the_wait_entry_states_the_limits_and_the_default_the_code_has(self):
        from wb_relay.protocol import requests
        summary = h.registry.WORDS['WAIT'].summary
        self.assertIn(f'A wait lasts {int(requests.WAIT_MIN // 60)} to {int(requests.WAIT_MAX // 60)} minutes', summary)
        self.assertIn(f'the item estimate or {int(requests.WAIT_DEFAULT // 60)} minutes', summary)
        self.assertIn('Waiting for another agent needs no timer', summary)

    def test_a_reason_that_ends_its_sentence_gets_no_second_full_stop(self):
        for reason, typed in (('The import runs.', 'The import runs.'), ('Is it done?', 'Is it done?'),
                              ('Big run!', 'Big run!'), ('the import runs', 'the import runs.')):
            team = h.Team('pair')
            team.say('coder', f'PAIR-WAIT 1m\n{reason}')
            team.later(2, busy={})
            self.assertIn(f'Your PAIR-WAIT is over: {typed}\n', team.got('coder') + '\n', reason)


class SavedWithDrafts(unittest.TestCase):
    """A relay saved by release v4.0.3 (recorded with that code in saved/, before the draft guard) with a loose and a
    hard draft whose notes wait and a turn under way: its notes are typed as they were stored, never rewritten; the
    turn ends as it would have; the forms that worked before still resend or drop, and an ID alone is held under its
    own draft (decision: relay-texts-v4-0-4; review 3 of the v4.0.4 plan)."""
    HUB = {'pair': 'orchestrator', 'four': 'auditor'}

    def load(self, shape):
        data = json.loads((Path(__file__).resolve().parent / 'saved' / f'v4.0.3-{shape}.json').read_text())
        return h.Relay.restore(data, f'{h.FOLDER}/v4/{shape}'), data

    def turn(self, relay, role, text, now):
        delivery = relay.next_delivery(role, now)
        if delivery:
            relay.delivery_started(delivery.id, now)
        return relay.turn_ended(role, text, now, delivery=delivery.id if delivery else None), delivery

    def test_the_saved_relay_goes_on_with_its_drafts_under_the_new_guard(self):
        from wb_relay.protocol import state_io
        for shape in BOTH:
            relay, data = self.load(shape)
            st, hub, top = relay.state, self.HUB[shape], relay.topo.top
            stored = {m.id: m.body for m in st.messages.values() if m.kind == 'repair'}
            self.assertEqual(state_io.dump(st), data, shape)                    # it loads as it was saved
            started = next(d for d in st.deliveries.values() if d.state == 'started')
            number = next(m.about for m in st.messages.values() if m.id in started.messages)
            relay.turn_ended(started.to, f'PAIR-REPLY #{number}\nThe answer is 8. MARK-ANSWER', 100.0,
                             delivery=started.id)
            self.assertEqual([m.kind for m in st.messages.values() if 'MARK-ANSWER' in m.body], ['reply'], shape)
            child = relay.topo.children(hub)[0]
            outcomes, delivery = self.turn(relay, hub, f'PAIR-DRAFT D1\nPAIR-REQUEST {child}', 110.0)
            if hub == top:                                                    # both notes came in one delivery
                self.assertTrue(all(body in delivery.text for body in stored.values()), shape)
            else:
                self.assertIn(stored[min(stored)], delivery.text, shape)        # typed as it was stored
            self.assertEqual(st.drafts['D1'].state, 'resent', shape)
            self.assertEqual([m.kind for m in st.messages.values() if m.to == child and 'MARK-LOOSE' in m.body],
                             ['request'], shape)
            self.assertTrue([o for o in self.turn(relay, top, 'PAIR-DRAFT D2', 120.0)[0] if o.what == 'held'], shape)
            self.assertEqual(([d.id for d in st.drafts.values() if d.state == 'open'], len(st.drafts)), (['D2'], 2),
                             shape)
            self.turn(relay, top, 'PAIR-DRAFT D2 drop', 130.0)
            self.assertEqual([d.state for d in st.drafts.values()], ['resent', 'dropped'], shape)
            self.assertEqual([m.to for m in st.messages.values() if 'MARK-HARD' in m.body], [], shape)

    def test_a_saved_hard_draft_resends_with_its_id_above_the_fixed_reply(self):
        for shape in BOTH:
            relay, _ = self.load(shape)
            st, top = relay.state, relay.topo.top
            child = relay.topo.children(top)[0]
            self.turn(relay, top, f'PAIR-DRAFT D2\n---\nPAIR-FYI {child}\nUse the December rows. MARK-FIXED', 100.0)
            self.assertEqual(st.drafts['D2'].state, 'resent', shape)
            self.assertEqual([m.kind for m in st.messages.values() if m.to == child and 'MARK-FIXED' in m.body],
                             ['fyi'], shape)


def spaced(length, end=''):
    """Text of exactly length characters once runs of spaces and line breaks are joined, with such runs in it."""
    head = length - 10 - len(end)
    return 'e' * head + '   \n  ' + 'f' * 9 + end


class CutText(unittest.TestCase):
    """Cut text ends in a visible mark (notes.cut): the evidence of an acceptance (200) and the question quoted above
    the human's answer (300). Lengths count after runs of spaces and line breaks are joined."""

    def test_evidence_at_or_under_the_limit_arrives_whole_and_longer_is_cut_to_the_limit_with_the_mark(self):
        for shape, lead, leaf in EDGES[:2]:
            for length in (199, 200, 201):
                team = team_at(shape, lead, leaf)
                number = team.item('MARK-R').number
                team.say(lead, f'PAIR-ACCEPT #{number}\n' + spaced(length))
                note = team.state.prefaces[leaf][-1]
                shown = note.split(': ', 1)[1]
                self.assertEqual(len(shown), min(length, 200), (shape, length))
                self.assertEqual(shown.endswith('…'), length > 200, (shape, length))
                if length <= 200:
                    self.assertEqual(shown, ' '.join(spaced(length).split()), (shape, length))

    def test_the_question_above_an_answer_is_cut_with_the_mark_and_the_answer_never(self):
        answer = 'Use the archive. ' * 40
        for shape in ('pair', 'four'):
            for length in (299, 300, 301):
                team = h.Team(shape)
                top = team.topo.top
                team.got(top)
                team.say(top, 'PAIR-ASK\n' + spaced(length, '?'))
                team.relay.answer(answer, team.now)
                body = next(m.body for m in team.state.messages.values() if m.kind == 'answer')
                quoted, rest = body.split('"\n\n', 1)
                quoted = quoted.removeprefix('Your question was: "')
                self.assertEqual(len(quoted), min(length, 300), (shape, length))
                self.assertEqual(quoted.endswith('…'), length > 300, (shape, length))
                self.assertEqual(rest, answer, (shape, length))


def repairs(team, role):
    return [m.body for m in team.state.messages.values() if m.kind == 'repair' and m.to == role]


class LastRepairNote(unittest.TestCase):
    """The third note in a row on the same fault says it is the last; the fourth hold queues none and stays a draft."""
    BAD = 'PAIR-FYI Agent 99\nThe counts. MARK-BAD'       # unknown-receiver
    OTHER = 'PAIR-BOGUS\nThe counts.'                     # unknown-word

    def test_only_the_third_note_says_it_is_the_last_and_the_fourth_hold_is_silent_but_held(self):
        for shape in ('pair', 'four'):
            team = h.Team(shape)
            role = team.topo.leaves[-1]
            for _ in range(4):
                team.say(role, self.BAD)
            notes = repairs(team, role)
            self.assertEqual(len(notes), 3, shape)
            self.assertEqual([h.notes.LAST_REPAIR in n for n in notes], [False, False, True], shape)
            fourth = team.relay.drafts()[-1]
            self.assertEqual(len(team.relay.drafts()), 4, shape)
            outcomes = team.say(role, f'PAIR-DRAFT {fourth["id"]} drop')
            self.assertEqual([o.what for o in outcomes], ['resolved'], shape)

    def test_a_different_fault_or_a_valid_reply_starts_the_count_again(self):
        for shape in ('pair', 'four'):
            team = h.Team(shape)
            role = team.topo.leaves[-1]
            team.say(role, self.BAD)
            team.say(role, self.BAD)
            team.say(role, self.OTHER)                              # another first fault: a first note
            self.assertNotIn(h.notes.LAST_REPAIR, repairs(team, role)[-1], shape)
            team.say(role, self.BAD)
            team.say(role, 'PAIR-NOTHING')                         # a valid reply
            team.say(role, self.BAD)
            team.say(role, self.BAD)
            self.assertNotIn(h.notes.LAST_REPAIR, repairs(team, role)[-1], shape)   # the second after the reset
            team.say(role, self.BAD)
            self.assertIn(h.notes.LAST_REPAIR, repairs(team, role)[-1], shape)

    def test_each_role_has_a_count_of_its_own(self):
        for shape in ('pair', 'four'):
            team = h.Team(shape)
            top, leaf = team.topo.top, team.topo.leaves[-1]
            team.say(top, self.BAD)
            team.say(top, self.BAD)
            team.say(leaf, self.BAD)
            self.assertNotIn(h.notes.LAST_REPAIR, repairs(team, leaf)[-1], shape)
            team.say(top, self.BAD)
            self.assertIn(h.notes.LAST_REPAIR, repairs(team, top)[-1], shape)


class Package(unittest.TestCase):
    def modules(self):
        return [p for p in sorted(h.PROTOCOL.glob('*.py')) if p.name != '__init__.py']

    def test_the_modules_are_pure(self):
        allowed = {'re', 'dataclasses', 'difflib'}
        for path in self.modules() + [h.PROTOCOL / '__init__.py']:
            tree = ast.parse(path.read_text())
            for node in ast.walk(tree):
                if isinstance(node, ast.Import):
                    self.assertLessEqual({a.name.split('.')[0] for a in node.names}, allowed, path.name)
                elif isinstance(node, ast.ImportFrom) and node.level == 0:
                    self.assertIn(node.module.split('.')[0], allowed, path.name)

    def test_only_the_topology_names_a_role(self):
        roles = {'orchestrator', 'researcher', 'auditor', 'coder'}
        for path in self.modules():
            if path.name == 'topology.py':
                continue
            literals = {n.value for n in ast.walk(ast.parse(path.read_text())) if isinstance(n, ast.Constant)}
            self.assertEqual(literals & roles, set(), path.name)

    def test_every_module_keeps_its_size(self):
        for path in self.modules():
            lines = len(path.read_text().splitlines())
            self.assertTrue(80 <= lines <= 300, f'{path.name}: {lines} lines')


if __name__ == '__main__':
    unittest.main(verbosity=2)
