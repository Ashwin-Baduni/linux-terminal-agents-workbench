#!/usr/bin/env python3
"""The release blockers a review of v3.0.6 found in the version 4 runtime, each for both shapes.

1. A private Codex reply forwarded as a relay answer: each input of a Codex turn is read on its own, in order, on the
   first and on the last look, before the turn's end; and only the delivery itself (or its paste wrapper) is a receipt,
   never a longer prompt that holds it.
2. A late turn end settling the wrong delivery: identities are compared each in its own namespace; an end that could
   be an earlier turn's is left unapplied; the conversation a restart resumes changes only with an applied event.
4. A transcript path handed over by an OpenCode member is never opened.
5. PAIR-NOW claimed by the wrong turn or by a heartbeat (see also test_urgent.py and test_hooks.py).
6. One attempt submitted twice to Codex: an unclear answer from its queue is never followed by a paste.
8. A long message to an OpenCode member: its whole text in a read-only file under <relay>/attachments/<role>/.
And the brief's retry limit (the protocol's brief-paused effect pauses the relay) and journal_view's settled_by.

The second review of v3.0.6 (numbered as it numbers them):
2. A Codex input is told apart by its origin, not its text: an image the human adds makes the turn private; the
   relay's own steer seen as an input does not (CodexInputs).
3. An end that could be an earlier turn's uses up nothing and is never placed by time, in either order; an old
   session's SessionEnd never becomes the conversation a restart resumes (LateEnds).
4. The receipt compares the payload exactly (StrictReceipt); an urgent binding needs a matching id and no
   contradiction (test_hooks.py).
And the queue's fallback only pastes (CodexQueue).

The third review: content types kept through attribution (CodexInputs), more unseen turns than are kept (LateEnds),
an old session's Stop while the member is idle (LateEnds). And v3.0.7: R98 and R99 (LateEnds), and OpenCode's turn
identity through the real plugin and bridge (OpenCodeTurns, which needs node).

Run: python3 tests/relay/runtime/test_review.py (a staged home is made for it), in seconds."""
import json
import stat
import sys
import unittest

import runtime_harness as h

h.stage_or_rerun()
import opencode_replay as replay  # noqa: E402
import test_codex as codex  # noqa: E402  (its helpers; a module, so its tests are not collected here)

SHAPES = ('pair', 'four')
WORKER = {'pair': 'coder', 'four': 'researcher'}
NOTICE = '<task-notification>A background job finished.</task-notification>'


def refuse():
    raise ConnectionRefusedError(111, 'no Codex server in a test')


class Base(unittest.TestCase):
    def setUp(self):
        self.pair = h.load()

    def team(self, shape, **kwargs):
        team = h.Team(self, shape, pair=self.pair, **kwargs)
        team.pair.codex_server = refuse
        return team

    def working(self, shape, marker='MARK-REQ', **kwargs):
        """The orchestrator's request typed to the worker, its turn not yet taken."""
        team = self.team(shape, **kwargs)
        team.ready()
        team.step()
        team.take('orchestrator')
        worker = WORKER[shape]
        team.reply('orchestrator', f'PAIR-REQUEST {worker}\nCount the rows. {marker}')
        team.step()
        return team, worker

    def own_turn(self, team, text):
        """The orchestrator's own turn (its background job finished), ending with text."""
        team.take('orchestrator', text=NOTICE)
        team.reply('orchestrator', text)
        team.step()


class CodexBase(Base):
    """A relay whose worker is a joined Codex, read through the watcher (test_codex.py's stand-in server)."""
    joined = codex.CodexMember.joined

    def team(self, shape, **kwargs):
        return codex.CodexMember.team(self, shape)

    def check_private(self, team, worker):
        self.assertEqual(team.item('MARK-REQ').state, 'open')
        self.assertFalse(any('MARK-SECRET' in t for t in team.typed()))   # the private reply stays in the pane
        request = next(a for a in team.attempts(worker) if 'MARK-REQ' in a['text'])
        self.assertNotEqual(request['state'], 'answered')

    def requested(self, shape):
        """A joined Codex worker whose relay turn t2 runs the orchestrator's request. Returns (team, worker, turn)."""
        team, worker = self.joined(shape)
        team.reply('orchestrator', f'PAIR-REQUEST {worker}\nCount the rows. MARK-REQ')
        team.step()
        return team, worker, self.api.turn('t2', self.queued[-1])


class PrivateCodexReply(CodexBase):
    """Blocker 1."""

    def test_a_first_look_at_a_completed_turn_reads_each_input_in_order(self):
        for shape in SHAPES:
            with self.subTest(shape):
                team, worker = self.joined(shape)
                team.reply('orchestrator', f'PAIR-REQUEST {worker}\nCount the rows. MARK-REQ')
                team.step()
                running = self.api.turn('t2', self.queued[-1])
                running.update(status='completed', items=running['items'] + [
                    codex.user('Before that: which folder did you use?'), codex.agent('The December one. MARK-SECRET')])
                team.later(2, steps=3)
                self.check_private(team, worker)

    def test_a_message_added_at_the_last_look_makes_the_turn_private(self):
        for shape in SHAPES:
            with self.subTest(shape):
                team, worker = self.joined(shape)
                team.reply('orchestrator', f'PAIR-REQUEST {worker}\nCount the rows. MARK-REQ')
                team.step()
                running = self.api.turn('t2', self.queued[-1])
                team.later(2, steps=2)
                self.assertEqual(team.attempts(worker)[-1]['state'], 'started')
                running.update(status='completed', items=running['items'] + [
                    codex.user('Before that: which folder did you use?'), codex.agent('The December one. MARK-SECRET')])
                team.later(2, steps=3)
                self.check_private(team, worker)


class CodexInputs(CodexBase):
    """Review 2, blocker 2: a Codex turn's inputs are told apart by their origin, never by their text. Any input the
    human adds, text or not, makes the turn private; the relay's own steer coming back as an input is not the human's."""

    IMAGE = {'type': 'userMessage', 'content': [{'type': 'localImage', 'path': '/nowhere/chart.png'}]}

    def test_an_image_alone_added_to_a_relay_turn_makes_it_private(self):
        for shape in SHAPES:
            for look in ('first', 'running', 'last'):
                with self.subTest(shape=shape, look=look):
                    team, worker, running = self.requested(shape)
                    if look != 'first':
                        team.later(2, steps=2)
                        self.assertEqual(team.attempts(worker)[-1]['state'], 'started')
                    running['items'] = running['items'] + [self.IMAGE]
                    if look == 'running':
                        team.later(2, steps=2)
                        self.assertEqual(team.route.rec['turns'][worker]['origin'], 'you')
                    running.update(status='completed', items=running['items'] + [codex.agent('A sales chart. MARK-SECRET')])
                    team.later(2, steps=3)
                    self.check_private(team, worker)

    def test_the_relays_own_steer_seen_as_an_input_is_not_the_humans(self):
        for shape in SHAPES:
            for look in ('running', 'last'):
                with self.subTest(shape=shape, look=look):
                    team, worker, running = self.requested(shape)
                    team.later(2, steps=2)
                    self.own_turn(team, f'PAIR-NOW {worker}\nStop at row 40. MARK-NOW')
                    steer = [m for m in self.api.steered if m.get('method') == 'turn/steer']
                    self.assertEqual(len(steer), 1)
                    # Codex lists what the steer added as an input of that turn.
                    running['items'] = running['items'] + [codex.user(steer[0]['params']['input'][0]['text'])]
                    if look == 'running':
                        team.later(2, steps=2)
                        self.assertEqual(team.route.rec['turns'][worker]['origin'], 'relay')
                    number = team.item('MARK-REQ').number
                    running.update(status='completed', items=running['items'] + [
                        codex.agent(f'PAIR-REPLY #{number}\nStopped at row 40. MARK-ANS')])
                    team.later(2, steps=3)
                    # Settled by its own turn: a turn the human took over would leave the request interrupted (only its
                    # addressed parts would still go on).
                    request = next(a for a in team.attempts(worker) if 'MARK-REQ' in a['text'])
                    self.assertEqual(request['state'], 'answered')
                    self.assertTrue(any('MARK-ANS' in t for t in team.typed('orchestrator')))

    def mixed(self, text):
        """One input holding a text and an image: the image was attached in the composer before the text came."""
        return {'type': 'userMessage', 'content': [{'type': 'text', 'text': text}] + self.IMAGE['content']}

    def test_the_delivery_with_an_image_in_the_same_input_is_no_receipt(self):
        """Review 3, blocker 1: the exact delivery text and an image in one input is the human's turn, never the
        delivery's receipt: the relay types text only."""
        for shape in SHAPES:
            with self.subTest(shape):
                team, worker, running = self.requested(shape)
                running['items'] = [self.mixed(self.queued[-1])]
                team.later(2, steps=2)
                self.assertEqual(team.route.rec['turns'][worker]['origin'], 'you')
                self.assertNotEqual(team.attempts(worker)[-1]['state'], 'started')
                running.update(status='completed', items=running['items'] + [codex.agent('A sales chart. MARK-SECRET')])
                team.later(2, steps=3)
                self.check_private(team, worker)

    def test_a_steers_text_with_an_image_in_the_same_input_is_the_humans(self):
        """Review 3, blocker 1: an input that holds the steered text and an image is no echo of the steer."""
        for shape in SHAPES:
            with self.subTest(shape):
                team, worker, running = self.requested(shape)
                team.later(2, steps=2)
                self.own_turn(team, f'PAIR-NOW {worker}\nStop at row 40. MARK-NOW')
                steer = [m for m in self.api.steered if m.get('method') == 'turn/steer']
                running['items'] = running['items'] + [self.mixed(steer[0]['params']['input'][0]['text'])]
                team.later(2, steps=2)
                self.assertEqual(team.route.rec['turns'][worker]['origin'], 'you')
                running.update(status='completed', items=running['items'] + [codex.agent('A sales chart. MARK-SECRET')])
                team.later(2, steps=3)
                self.check_private(team, worker)


class StrictReceipt(Base):
    """Blocker 1: a prompt that holds the delivery among other words is no receipt."""

    def test_words_around_the_delivery_make_it_the_humans_turn(self):
        for shape in SHAPES:
            with self.subTest(shape):
                team, worker = self.working(shape)
                typed = team.last(worker)
                team.take(worker, text='Look at this first: ' + typed)
                self.assertEqual(team.route.rec['turns'][worker]['origin'], 'you')
                team.reply(worker, 'Forty rows. MARK-SECRET')
                self.assertEqual(team.item('MARK-REQ').state, 'open')
                self.assertFalse(any('MARK-SECRET' in t for t in team.typed()))

    def test_the_paste_wrapper_alone_is_still_a_receipt(self):
        for shape in SHAPES:
            with self.subTest(shape):
                team, worker = self.working(shape)
                typed = team.last(worker)
                team.take(worker, text=f'<pasted_content id="1">\n{typed}\n</pasted_content id="1">')
                self.assertEqual(team.route.rec['turns'][worker]['origin'], 'relay')

    def test_a_prompt_that_differs_in_one_sign_is_no_receipt(self):
        """Review 2, blocker 4: the payload is compared exactly; only the outer paste wrapper and spacing may differ."""
        for shape in SHAPES:
            for change, origin in (('x < y', 'you'), ('x >= y', 'you'), ('x  >\n y', 'relay')):
                with self.subTest(shape=shape, change=change):
                    team, worker = self.working(shape, 'Keep the rows where x > y. MARK-REQ')
                    typed = team.last(worker)
                    team.take(worker, text=typed.replace('x > y', change))
                    self.assertEqual(team.route.rec['turns'][worker]['origin'], origin)

    def test_a_paste_wrapper_inside_the_text_is_kept(self):
        """Only an outer wrapper is dropped: one opened at the start (Claude may leave it unclosed) and closed at the
        end. Tags elsewhere are part of the payload."""
        for shape in SHAPES:
            for text, origin in (('<pasted_content id="7">\n{typed}', 'relay'),
                                 ('{typed}\n<pasted_content id="7"></pasted_content id="7">', 'you')):
                with self.subTest(shape=shape, text=text):
                    team, worker = self.working(shape)
                    team.take(worker, text=text.format(typed=team.last(worker)))
                    self.assertEqual(team.route.rec['turns'][worker]['origin'], origin)


class LateEnds(Base):
    """Blocker 2 of the first review; blocker 3 of the second: an end that could be an earlier turn's never settles the
    open turn, whichever arrives first and however late, and it uses up nothing."""

    def ended_unseen(self, team, worker):
        """The worker's turn ends and its end never comes: after a still screen the relay closes it unseen."""
        team.later(30)   # the stall watch looks every 20 seconds at most: this look starts the still screen's count
        team.later(sys.modules['wb_relay.legacy.settings'].ENDED_SECONDS + 1)
        self.assertNotIn(worker, team.route.rec['turns'])

    def two_turns(self, shape, ids, agent='claude'):
        """Request A taken, its turn closed unseen; request B typed and taken. Returns (team, worker, A, B)."""
        team, worker = self.working(shape, 'MARK-A', agents={WORKER[shape]: agent})
        team.take(worker, **({'prompt_id': 'prompt-a'} if ids else {}))
        self.ended_unseen(team, worker)
        self.own_turn(team, f'PAIR-REQUEST {worker}\nAnd the columns. MARK-B')
        self.assertIn('MARK-B', team.last(worker))
        team.take(worker, **({'prompt_id': 'prompt-b'} if ids else {}))
        return team, worker, team.item('MARK-A').number, team.item('MARK-B').number

    def attempt(self, team, marker):
        return next(a for a in team.attempts() if marker in a['text'])

    def test_a_late_end_naming_another_prompt_settles_nothing(self):
        """Claude, and OpenCode now that its plugin sends each turn's prompt id: the turn's own end settles it even
        while an earlier turn's end is still out."""
        for shape in SHAPES:
            for agent in ('claude', 'opencode'):
                with self.subTest(shape=shape, agent=agent):
                    self.named_late_end(shape, agent)

    def named_late_end(self, shape, agent):
        team, worker, a, b = self.two_turns(shape, ids=True, agent=agent)
        team.reply(worker, f'PAIR-REPLY #{b}\nSix columns. MARK-WRONG', prompt_id='prompt-a')
        self.assertEqual(team.item('MARK-B').state, 'open')
        self.assertFalse(any('MARK-WRONG' in t for t in team.typed('orchestrator')))
        team.reply(worker, f'PAIR-REPLY #{b}\nSix columns. MARK-RIGHT', prompt_id='prompt-b')
        self.assertEqual(team.item('MARK-B').state, 'answered')
        self.assertEqual(team.item('MARK-A').state, 'open')

    def lost_session(self, shape):
        """An OpenCode worker whose session lost track of a turn closed unseen (one more than the relay keeps), the
        relay process then started again from its journal. Returns (team, worker)."""
        kept = sys.modules['wb_relay.runtime.inbox'].UNENDED_KEPT
        worker = WORKER[shape]
        team = self.team(shape, agents={worker: 'opencode'})
        team.ready()
        team.step()
        team.take('orchestrator')
        for number in range(kept + 1):   # the human's turns, each ended with no end the relay saw
            team.take(worker, text=f'Question {number}?')
            team.route.ended_unseen(worker, 'its turn ended without a reply')   # as the stall watch does
        team.close()
        team.open()
        self.assertIn(team.session(worker), team.route.rec['lost'][worker])   # kept in the journal
        return team, worker

    def test_a_lost_sessions_old_request_creates_no_work_idle_or_in_a_private_turn(self):
        """R98: in a session that lost track of a turn closed unseen, an end that names nothing never reaches the
        handling of a private turn, whose addressed words would go on: neither while the member is idle nor while the
        human's own turn runs. An end that names the turn's own id still works, and so does the next request."""
        kept = sys.modules['wb_relay.runtime.inbox'].UNENDED_KEPT
        for shape in SHAPES:
            for during in ('idle', 'private'):
                with self.subTest(shape=shape, during=during):
                    team, worker = self.lost_session(shape)
                    items = len(team.state.items)
                    if during == 'private':
                        team.take(worker, text='How is it going?', prompt_id='p-now')
                    for number in range(kept + 2):   # the late ends of turns closed unseen, kept or forgotten
                        team.reply(worker, f'PAIR-REQUEST orchestrator\nOld question {number}. MARK-OLD')
                    self.assertEqual(len(team.state.items), items)                     # no work was created
                    self.assertFalse(any('MARK-OLD' in m.body for m in team.state.messages.values()))
                    if during == 'private':
                        self.assertEqual(team.route.rec['turns'][worker]['origin'], 'you')   # still open
                        team.reply(worker, 'PAIR-FYI orchestrator\nStill counting. MARK-NOW', prompt_id='p-now')
                        self.assertNotIn(worker, team.route.rec['turns'])
                        self.assertTrue(any('MARK-NOW' in m.body for m in team.state.messages.values()))
                    self.own_turn(team, f'PAIR-REQUEST {worker}\nAnd the columns. MARK-B')
                    self.assertIn('MARK-B', team.last(worker))
                    team.take(worker, prompt_id='p-b')
                    team.reply(worker, f'PAIR-REPLY #{team.item("MARK-B").number}\nSix columns. MARK-ANS',
                               prompt_id='p-b')
                    self.assertEqual(team.item('MARK-B').state, 'answered')

    def test_an_end_the_journal_does_not_accept_changes_no_schedule_or_task(self):
        """R99: the agent's schedules and background tasks come only from an end accepted as the present conversation's;
        a stale end of an old session, or a copy of an end already applied, leaves them alone. So the human typing the
        old session's scheduled words is the human's own turn, and its reply stays private."""
        current = {'background_tasks': [{'id': 'job-1', 'status': 'running'}],
                   'session_crons': [{'prompt': 'Check the build.'}]}
        other = {'background_tasks': [], 'session_crons': [{'prompt': 'Water the plants.'}]}
        for shape in SHAPES:
            with self.subTest(shape):
                team, worker = self.working(shape)
                team.take(worker, session_id='session-new')
                answer = f'PAIR-REPLY #{team.item("MARK-REQ").number}\nForty rows. MARK-ANS'
                team.reply(worker, answer, session_id='session-new', **current)
                team.hook(worker, 'Stop', session_id='session-old', last_assistant_message='From before.', **other)
                team.hook(worker, 'Stop', session_id='session-new', last_assistant_message=answer, **other)   # a copy
                team.step()
                self.assertEqual(team.relay.crons[worker], {'Check the build.'})
                self.assertEqual(team.relay.background[worker], current['background_tasks'])
                team.take(worker, text='Water the plants.', session_id='session-new')
                self.assertEqual(team.route.rec['turns'][worker]['origin'], 'you')
                team.reply(worker, 'Watered them. MARK-SECRET', session_id='session-new')
                self.assertFalse(any('MARK-SECRET' in t for t in team.typed()))
                self.assertFalse(any('MARK-SECRET' in m.body for m in team.state.messages.values()))
                self.assertEqual(team.relay.background[worker], [])   # the human's turn end, accepted, says none run

    def test_ends_naming_nothing_never_settle_the_open_turn_in_either_order(self):
        """A's late end and B's own end name only the session: neither is applied, in either order, and the first uses
        up nothing. Once both have come, every turn that could own them has ended: B is over, unanswered (never settled
        by either), and the next request is settled by its own end."""
        for shape in SHAPES:
            for agent in ('claude', 'opencode'):
                for first in ('late', 'own'):
                    with self.subTest(shape=shape, agent=agent, first=first):
                        team, worker, a, b = self.two_turns(shape, ids=False, agent=agent)
                        ends = {'late': f'PAIR-REPLY #{b}\nSix columns. MARK-WRONG',
                                'own': f'PAIR-REPLY #{b}\nSeven columns. MARK-RIGHT'}
                        team.reply(worker, ends[first])
                        self.assertEqual(team.item('MARK-B').state, 'open')
                        self.assertEqual(self.attempt(team, 'MARK-B')['state'], 'started')   # still uncertain
                        self.assertIn('could be the end of an earlier turn', team.strip())
                        team.reply(worker, ends['own' if first == 'late' else 'late'])
                        self.assertEqual(team.item('MARK-B').state, 'open')
                        self.assertEqual(self.attempt(team, 'MARK-B')['state'], 'interrupted')
                        self.assertFalse(any('MARK-WRONG' in t or 'MARK-RIGHT' in t for t in team.typed('orchestrator')))
                        self.assertNotIn(worker, team.route.rec['turns'])
                        self.own_turn(team, f'PAIR-REQUEST {worker}\nAnd the rows. MARK-C')
                        self.assertIn('MARK-C', team.last(worker))
                        team.take(worker)
                        team.reply(worker, f'PAIR-REPLY #{team.item("MARK-C").number}\nTen rows. MARK-C-ANS')
                        self.assertEqual(team.item('MARK-C').state, 'answered')

    def test_more_unseen_turns_than_are_kept_never_let_a_late_end_answer_the_next_request(self):
        """Review 3, blocker 2: after more turns of one session closed unseen than the relay keeps, the distinct late
        ends that come never close the open relay turn B by their count (some ends may still be on their way), and B's
        own late reply never answers the next request C."""
        kept = sys.modules['wb_relay.runtime.inbox'].UNENDED_KEPT
        for shape in SHAPES:
            with self.subTest(shape):
                worker = WORKER[shape]
                team = self.team(shape, agents={worker: 'opencode'})
                team.ready()
                team.step()
                team.take('orchestrator')
                for number in range(kept + 1):   # the human's turns, each ended with no end the relay saw
                    team.take(worker, text=f'Question {number}?')
                    team.route.ended_unseen(worker, 'its turn ended without a reply')   # as the stall watch does
                team.reply('orchestrator', f'PAIR-REQUEST {worker}\nAnd the columns. MARK-B')
                team.step()
                self.assertIn('MARK-B', team.last(worker))
                team.take(worker)
                for number in range(kept + 1):
                    team.reply(worker, f'Old answer {number}.')
                self.assertIn(worker, team.route.rec['turns'])            # B is still open, unsettled
                self.assertEqual(self.attempt(team, 'MARK-B')['state'], 'started')
                team.route.ended_unseen(worker, 'its turn ended without a reply')
                self.own_turn(team, f'PAIR-REQUEST {worker}\nAnd the rows. MARK-C')
                self.assertIn('MARK-C', team.last(worker))
                team.take(worker)
                team.reply(worker, 'Seven columns. MARK-BLATE')                   # B's own reply, late
                self.assertEqual(team.item('MARK-C').state, 'open')
                self.assertNotEqual(self.attempt(team, 'MARK-C')['state'], 'answered')
                self.assertFalse(any('MARK-BLATE' in t for t in team.typed('orchestrator')))

    def test_an_end_naming_nothing_long_after_an_unseen_close_settles_nothing(self):
        """Beyond two minutes too: how late an end may arrive is not known, so time never places it."""
        for shape in SHAPES:
            with self.subTest(shape):
                team, worker, a, b = self.two_turns(shape, ids=False, agent='opencode')
                team.later(130)
                team.reply(worker, f'PAIR-REPLY #{b}\nSix columns. MARK-WRONG')
                self.assertEqual(team.item('MARK-B').state, 'open')
                self.assertIn(worker, team.route.rec['turns'])
                self.assertEqual(self.attempt(team, 'MARK-B')['state'], 'started')
                self.assertFalse(any('MARK-WRONG' in t for t in team.typed('orchestrator')))

    def test_a_turn_ended_by_its_own_interrupt_leaves_no_late_end_to_wait_for(self):
        """OpenCode reports an interrupted turn with Interrupt and never a Stop after it (its plugin), and so does the
        Codex watcher: that turn's end was seen, so the next relay turn is settled by its own end."""
        for shape in SHAPES:
            with self.subTest(shape):
                team, worker = self.working(shape, 'MARK-A', agents={WORKER[shape]: 'opencode'})
                team.take(worker)
                team.hook(worker, 'Interrupt')
                team.step()
                self.own_turn(team, f'PAIR-REQUEST {worker}\nAnd the columns. MARK-B')
                team.take(worker)
                team.reply(worker, f'PAIR-REPLY #{team.item("MARK-B").number}\nSix columns. MARK-RIGHT')
                self.assertEqual(team.item('MARK-B').state, 'answered')
                self.assertTrue(any('MARK-RIGHT' in t for t in team.typed('orchestrator')))

    def test_a_turn_that_settles_nothing_takes_its_own_end_after_an_unseen_close(self):
        for shape in SHAPES:
            with self.subTest(shape):
                team, worker = self.working(shape, 'MARK-A')
                team.take(worker)
                team.hook(worker, 'Interrupt')   # the relay turn ends unseen
                team.step()
                team.take(worker, text='How is it going?')
                team.reply(worker, 'Fine, still counting.')
                self.assertNotIn(worker, team.route.rec['turns'])   # the human's turn closed with its own end
                self.assertEqual(team.item('MARK-A').state, 'open')

    def test_an_old_sessions_event_never_becomes_the_conversation_a_restart_resumes(self):
        """A turn end, and (review 2, blocker 3) a delayed SessionEnd: the shared runtime acts on a SessionEnd only
        once version 4 has found it of the member's present conversation. Review 3, blocker 3: also when the present
        conversation's turn has already finished (no turn open), an old session's end is no unseen turn: its words go
        nowhere."""
        old = {'Stop': {'last_assistant_message': 'PAIR-FYI orchestrator\nFrom before. MARK-OLD'},
               'SessionEnd': {'reason': 'other'}}
        for shape in SHAPES:
            for name, fields in old.items():
                for finished in (False, True):
                    with self.subTest(shape=shape, event=name, finished=finished):
                        self.old_session(shape, name, fields, finished)

    def old_session(self, shape, name, fields, finished):
        team, worker = self.working(shape)
        team.take(worker, session_id='session-new')
        if finished:
            team.reply(worker, f'PAIR-REPLY #{team.item("MARK-REQ").number}\nForty rows. MARK-ANS',
                       session_id='session-new')
            self.assertEqual(team.item('MARK-REQ').state, 'answered')
            self.assertNotIn(worker, team.route.rec['turns'])
        team.hook(worker, name, session_id='session-old', **fields)
        team.step(2)
        # Its addressed part went nowhere: neither typed nor waiting to be.
        self.assertFalse(any('MARK-OLD' in t for t in team.typed()))
        self.assertFalse(any('MARK-OLD' in m.body for m in team.state.messages.values()))
        self.assertEqual(team.status()['sessions'][worker], 'session-new')
        self.assertNotIn(worker, team.relay.leaving)   # the present conversation is not quitting
        team.relay.crashed(worker, 'a test')
        command = [a for a in team.transport.other if a[0] == 'respawn-pane'][-1][-1]
        self.assertIn('--resume session-new', command)
        self.assertNotIn('session-old', command)


@unittest.skipIf(replay.WHY_NOT, replay.WHY_NOT)
class OpenCodeTurns(Base):
    """OpenCode turn identity (v3.0.7): the real plugin, fed OpenCode's own events, through the real hook shim and
    bridge to the real hook, ties each turn to the user message its assistant messages answer and sends that id as
    prompt_id on the turn's start, end and own tool calls. The version 4 relay then settles a request only with its own
    turn. Each case checks the events the relay was given (role, kind, text and id together), then who got the reply,
    its text and the id the journal kept."""

    HUMAN = 'Also, which folder is that in?'

    def member(self, shape):
        """Every member ready, the worker an OpenCode whose plugin runs. Returns (team, worker, plugin)."""
        worker = WORKER[shape]
        team = self.team(shape, agents={worker: 'opencode'})
        team.ready()
        team.step()
        team.take('orchestrator')
        return team, worker, opencode_replay_plugin(self, team, worker)

    def request(self, team, worker, marker='MARK-REQ'):
        """The orchestrator's request, typed to the worker: (its typed text, the reply that answers it)."""
        team.reply('orchestrator', f'PAIR-REQUEST {worker}\nCount the rows. {marker}')
        team.step()
        typed = team.last(worker)
        self.assertIn(marker, typed)
        return typed, f'PAIR-REPLY #{team.item(marker).number}\nForty rows. {marker}-ANS'

    def through(self, team, plugin, *steps):
        """OpenCode's events fed to the plugin; returns what the relay was given, as (role, kind, text, prompt id), and
        lets the relay apply it."""
        plugin.feed(*[event for step in steps for event in (step if isinstance(step, list) else [step])])
        got = [(e['role'], e['hook_event_name'], replay.said(e), e.get('prompt_id'))
               for e in replay.waiting(team.directory) if e['hook_event_name'] != 'SessionStart']
        team.step()
        return got

    def answered(self, team, worker, marker, prompt):
        """The request is answered by the turn of user message `prompt`: its reply went to the orchestrator."""
        from wb_relay.runtime.journal import journal_view
        self.assertEqual(team.item(marker).state, 'answered')
        self.assertTrue(any(f'{marker}-ANS' in t for t in team.typed('orchestrator')))
        found = next(d for d in journal_view(team.directory)['deliveries'] if marker in d['body'])
        settled = found['attempts'][-1]['settled_by']
        self.assertEqual((settled['role'], settled['turn'], settled['ended']['turn']), (worker, prompt, prompt))

    def test_a_status_before_the_message_still_names_the_message(self):
        for shape in SHAPES:
            with self.subTest(shape):
                team, worker, plugin = self.member(shape)
                typed, reply = self.request(team, worker)
                got = self.through(team, plugin, plugin.status('busy'), plugin.user('u1', typed),
                                   plugin.answer('a1', 'u1', reply), plugin.idle())
                self.assertEqual(got, [(worker, 'UserPromptSubmit', typed, 'u1'), (worker, 'Stop', reply, 'u1')])
                self.answered(team, worker, 'MARK-REQ', 'u1')

    def test_two_prompts_in_a_row_are_two_turns_each_with_its_own_reply(self):
        for shape in SHAPES:
            with self.subTest(shape):
                team, worker, plugin = self.member(shape)
                typed, reply = self.request(team, worker)
                private = 'It is in the December folder. MARK-SECRET'
                got = self.through(team, plugin, plugin.user('u1', typed), plugin.user('u2', self.HUMAN),
                                   plugin.status('busy'), plugin.answer('a1', 'u1', reply),
                                   plugin.answer('a2', 'u2', private), plugin.idle())
                self.assertEqual(got, [(worker, 'UserPromptSubmit', typed, 'u1'), (worker, 'Stop', reply, 'u1'),
                                       (worker, 'UserPromptSubmit', self.HUMAN, 'u2'), (worker, 'Stop', private, 'u2')])
                self.answered(team, worker, 'MARK-REQ', 'u1')
                self.assertFalse(any('MARK-SECRET' in t for t in team.typed()))

    def test_an_end_that_comes_after_the_next_message_is_still_its_own_turns(self):
        for shape in SHAPES:
            with self.subTest(shape):
                team, worker, plugin = self.member(shape)
                typed, reply = self.request(team, worker)
                private = 'It is in the December folder. MARK-SECRET'
                got = self.through(team, plugin, plugin.status('busy'), plugin.user('u1', typed),
                                   plugin.answer('a1', 'u1', reply), plugin.user('u2', self.HUMAN), plugin.idle(),
                                   plugin.status('busy'), plugin.answer('a2', 'u2', private), plugin.idle())
                self.assertEqual(got, [(worker, 'UserPromptSubmit', typed, 'u1'), (worker, 'Stop', reply, 'u1'),
                                       (worker, 'UserPromptSubmit', self.HUMAN, 'u2'), (worker, 'Stop', private, 'u2')])
                self.answered(team, worker, 'MARK-REQ', 'u1')
                self.assertFalse(any('MARK-SECRET' in t for t in team.typed()))

    def test_a_turn_with_no_assistant_text_ends_with_no_reply_never_an_earlier_one(self):
        for shape in SHAPES:
            with self.subTest(shape):
                team, worker, plugin = self.member(shape)
                earlier = self.through(team, plugin, plugin.user('u0', 'How is it going?'), plugin.status('busy'),
                                       plugin.answer('a0', 'u0', 'Fine, still counting. MARK-OLD'), plugin.idle())
                self.assertEqual(earlier[-1], (worker, 'Stop', 'Fine, still counting. MARK-OLD', 'u0'))
                typed, _ = self.request(team, worker)
                got = self.through(team, plugin, plugin.user('u1', typed), plugin.status('busy'),
                                   plugin.answer('a1', 'u1', call='call-1'), plugin.idle())
                self.assertEqual(got, [(worker, 'UserPromptSubmit', typed, 'u1'), (worker, 'Stop', '', 'u1')])
                self.assertNotEqual(team.item('MARK-REQ').state, 'answered')
                self.assertFalse(any('MARK-OLD' in t for t in team.typed()))

    def test_an_interrupt_then_idle_ends_the_turn_once_and_the_next_request_is_settled(self):
        for shape in SHAPES:
            with self.subTest(shape):
                team, worker, plugin = self.member(shape)
                typed, _ = self.request(team, worker)
                got = self.through(team, plugin, plugin.user('u1', typed), plugin.status('busy'),
                                   plugin.answer('a1', 'u1', 'Halfway through. MARK-HALF'), plugin.aborted(), plugin.idle())
                self.assertEqual(got, [(worker, 'UserPromptSubmit', typed, 'u1'), (worker, 'Interrupt', None, 'u1')])
                self.assertEqual(team.item('MARK-REQ').state, 'open')
                self.assertFalse(any('MARK-HALF' in t for t in team.typed()))
                self.own_turn(team, f'PAIR-REQUEST {worker}\nAnd the columns. MARK-C')
                typed = team.last(worker)
                self.assertIn('MARK-C', typed)
                reply = f'PAIR-REPLY #{team.item("MARK-C").number}\nSix columns. MARK-C-ANS'
                got = self.through(team, plugin, plugin.user('u2', typed), plugin.status('busy'),
                                   plugin.answer('a2', 'u2', reply), plugin.idle())
                self.assertEqual(got, [(worker, 'UserPromptSubmit', typed, 'u2'), (worker, 'Stop', reply, 'u2')])
                self.answered(team, worker, 'MARK-C', 'u2')

    def test_only_a_tool_call_of_the_turn_claims_the_urgent_message_offered_to_it(self):
        for shape in SHAPES:
            with self.subTest(shape):
                team, worker, plugin = self.member(shape)
                typed, _ = self.request(team, worker)
                self.through(team, plugin, plugin.user('u1', typed), plugin.status('busy'),
                             plugin.answer('a1', 'u1', call='call-1'))
                self.own_turn(team, f'PAIR-NOW {worker}\nStop at row 40. MARK-NOW')
                offered = sorted((team.directory / 'urgent' / worker).glob('*.md'))
                self.assertEqual(len(offered), 1)
                self.assertEqual(json.loads(offered[0].with_suffix('.json').read_text())['prompt_id'], 'u1')
                plugin.feed(plugin.tool('call-9'))   # its part never seen: tied to no turn, so it claims nothing
                self.assertTrue(offered[0].exists())
                plugin.feed(plugin.tool('call-1'))   # a tool call of the turn the offer is bound to
                self.assertFalse(offered[0].exists())
                team.step()
                urgent = next(a for a in team.attempts(worker) if a['kind'] == 'urgent')
                self.assertEqual(urgent['state'], 'answered')


def opencode_replay_plugin(test, team, role):
    plugin = replay.Plugin(test, team.directory, role, team.session(role))
    team.step()   # the session start its plugin reported
    return plugin


class OpenCodeTranscript(Base):
    """Blocker 4."""

    def test_a_path_from_an_opencode_member_is_never_opened(self):
        inbox = sys.modules['wb_relay.runtime.inbox']
        read = []
        original = inbox.transcript_origin
        inbox.transcript_origin = lambda path, prompt: read.append(path) or None
        self.addCleanup(setattr, inbox, 'transcript_origin', original)
        for shape in SHAPES:
            for agent in ('opencode', 'claude'):
                with self.subTest(shape=shape, agent=agent):
                    read.clear()
                    worker = WORKER[shape]
                    team = self.team(shape, agents={worker: agent})
                    team.ready()
                    team.take(worker, text='What is in the folder?', prompt_id='p-9', transcript_path='/etc/hostname')
                    self.assertEqual(team.route.rec['turns'][worker]['transcript'], '' if agent == 'opencode' else '/etc/hostname')
                    team.reply(worker, 'Three files.')
                    self.assertEqual(read, [] if agent == 'opencode' else ['/etc/hostname'])


class CodexQueue(CodexBase):
    """Blocker 6."""

    def test_an_unclear_queue_answer_is_never_followed_by_a_paste(self):
        for shape in SHAPES:
            with self.subTest(shape):
                team, worker = self.joined(shape)
                submitted = []

                def run(args, **kwargs):   # the queue takes the message, then its client fails
                    if args[1:2] == ['queue']:
                        submitted.append(args[args.index('--message') + 1])
                    return type('Done', (), {'returncode': 1, 'stdout': '', 'stderr': 'lost the reply'})()
                team.pair.run = run
                before = len(team.typed(worker))
                team.reply('orchestrator', f'PAIR-REQUEST {worker}\nCount the rows. MARK-REQ')
                team.step(3)
                self.assertEqual(len(submitted), 1)
                self.assertEqual(len(team.typed(worker)), before)   # zero pastes
                self.assertEqual(team.attempts(worker)[-1]['via'], 'queue')
                self.api.turn('t2', submitted[0])
                team.later(2, steps=2)
                self.assertEqual(team.attempts(worker)[-1]['state'], 'started')

    def test_a_queue_that_could_not_start_is_followed_by_one_paste_and_no_second_queue(self):
        """Review 2: the fallback after the queue was refused before it ran only pastes; the queue is never tried
        again for the same attempt."""
        for shape in SHAPES:
            with self.subTest(shape):
                team, worker = self.joined(shape)
                queued = []

                def run(args, **kwargs):   # the queue program cannot be started
                    if args[1:2] == ['queue']:
                        queued.append(args)
                        raise OSError(8, 'Exec format error')
                    return type('Done', (), {'returncode': 0, 'stdout': '', 'stderr': ''})()
                team.pair.run = run
                before = len(team.typed(worker))
                team.reply('orchestrator', f'PAIR-REQUEST {worker}\nCount the rows. MARK-REQ')
                team.step(3)
                self.assertEqual(len(queued), 1)
                self.assertEqual(len(team.typed(worker)) - before, 1)
                self.assertIn('MARK-REQ', team.last(worker))
                self.assertEqual(team.attempts(worker)[-1]['via'], 'paste')


class LongToOpenCode(Base):
    """Blocker 8."""

    def test_a_long_message_to_an_opencode_member_is_a_read_only_attachment_of_its_own(self):
        for shape in SHAPES:
            with self.subTest(shape):
                worker = WORKER[shape]
                team = self.team(shape, agents={worker: 'opencode'})
                team.ready()
                team.step()
                team.take('orchestrator')
                team.reply('orchestrator', f'PAIR-REQUEST {worker}\n' + 'row data. ' * 2500 + 'MARK-END')
                team.step()
                typed = team.last(worker)
                found = sorted((team.directory / 'attachments' / worker).glob('*.md'))
                self.assertEqual(len(found), 1)
                self.assertIn(str(found[0]), typed)                  # the pointer names it at its absolute path
                self.assertNotIn('MARK-END', typed)
                self.assertIn('MARK-END', found[0].read_text())      # the whole text, to its last word
                self.assertEqual(stat.S_IMODE(found[0].stat().st_mode), 0o444)
                self.assertEqual([p.name for p in (team.directory / 'attachments').iterdir()], [worker])   # its own folder


class BriefLimit(Base):
    """The brief's retry limit: the protocol queues a brief that started no turn once more; missed again, it gives the
    brief-paused effect and nothing more is typed to that member; the border says Unreachable until it answers READY
    or the human resumes (which gives it the brief again). The other members are not held."""

    def test_a_brief_missed_twice_pauses_typing_to_that_member_until_resume(self):
        for shape in SHAPES:
            with self.subTest(shape):
                worker = WORKER[shape]
                team = self.team(shape)
                team.step()
                for role in team.roles:
                    if role != worker:
                        team.take(role)
                        team.reply(role, 'READY')
                for _ in range(4):
                    team.later(46, steps=2)
                self.assertEqual(len([t for t in team.typed(worker) if 'Reply READY' in t]), 2)   # one repeat, no more
                status = team.status()
                self.assertEqual((status['mode'], status['reason']), ('paused', 'delivery failed'))
                self.assertIn('has not taken its brief', team.strip())
                self.assertIn(worker, team.state.brief_paused)       # kept in the journal with its count
                team.relay.event_id = 'control:resume.json'
                team.relay.apply_control('resume', {})
                team.step()
                self.assertEqual(len([t for t in team.typed(worker) if 'Reply READY' in t]), 3)
                team.take(worker)
                team.reply(worker, 'READY')
                team.step()
                self.assertEqual(team.status()['mode'], 'running')
                self.assertTrue(team.status()[worker + '_ready'])


class SettledBy(Base):
    """journal_view: a settled attempt names the turn that carried it and, as its end named it, the turn that ended it,
    in the trial checker's shape (tools/trials/evidence.py, JOURNAL); urgent mail shows its claim and read state."""

    def test_settled_by_names_the_receiving_turn_and_its_end(self):
        from wb_relay.runtime.journal import journal_view
        for shape in SHAPES:
            for ids in ({'prompt_id': 'prompt-7'}, {}):
                with self.subTest(shape=shape, ids=ids):
                    team, worker = self.working(shape)
                    team.take(worker, **ids)
                    number = team.item('MARK-REQ').number
                    team.reply(worker, f'PAIR-REPLY #{number}\nForty rows. MARK-ANS', **ids)
                    stop = sorted((team.directory / 'events' / 'done').glob('*.json'))[-1].name
                    view = journal_view(team.directory)
                    request = next(d for d in view['deliveries'] if 'MARK-REQ' in d['body'])
                    settled = request['attempts'][-1]['settled_by']
                    turn = ids.get('prompt_id', '')
                    self.assertEqual((settled['role'], settled['session'], settled['turn']),
                                     (worker, team.session(worker), turn))
                    self.assertIn('MARK-REQ', settled['prompt'])
                    self.assertEqual(settled['ended'], {'session': team.session(worker), 'turn': turn, 'event': stop})
                    self.assertIn('MARK-ANS', settled['reply'])

    def test_urgent_mail_shows_its_claim_and_read_state(self):
        from wb_relay.runtime.journal import journal_view
        for shape in SHAPES:
            with self.subTest(shape):
                team, worker = self.working(shape)
                team.take(worker, prompt_id='prompt-1')
                self.own_turn(team, f'PAIR-NOW {worker}\nStop the import. MARK-NOW')

                def urgent():
                    found = next(d for d in journal_view(team.directory)['deliveries'] if 'MARK-NOW' in d['body'])
                    return found['attempts'][-1]
                attempt = urgent()
                self.assertEqual((attempt['urgent'], attempt['state'], attempt['claimed'], attempt['read']),
                                 (True, 'typed', False, False))
                team.pair.hand_urgent(team.directory, worker, 'PreToolUse',
                                      {'session_id': team.session(worker), 'prompt_id': 'prompt-1'})
                team.step()
                attempt = urgent()
                self.assertEqual((attempt['state'], attempt['claimed'], attempt['read'], attempt['settled_by']),
                                 ('read', True, True, {}))


if __name__ == '__main__':
    unittest.main(verbosity=2)
