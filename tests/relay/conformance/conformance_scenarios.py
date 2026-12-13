"""The scenarios, written by hand. Each states its shape, the events in order, and the outcome the audit calls correct
(expected). Where today's code does something else, legacy_observed records what it was seen to do (by running it)
and known_fault says why; the expected checks then run as an expected failure against today's engines.

Sources of the expected outcomes: the Codex audit of 2026-12-12, round 1 section 2 (findings 1-12 and two smaller
defects), round 2 (D4, the ladder rule) and the review of the conformance suite. Every case is synthetic: made-up
words, neutral pane names (Agent 1..4), markers like MARK-1, invented timing. This module imports nothing but the
format, so no expected outcome comes from the code under test."""
from conformance_format import (Answer, Behave, Compact, Count, Deliveries, Drafts, Escalated, Exactly, Fail, FirstOf,
                                Got, Hidden, Human, Life, NeverGot, NoDelivery, NoDraftState, NoOutcome, NotSettledBy,
                                Outcome, OwnTurn, QuestionAnswer, Refused, ReminderHolds, Reply, Rungs, Scenario, Selected,
                                Settled, Tick, Work)

# --- the topologies, as data ---------------------------------------------------------------------------------------
# Written by hand from the design (one relay, two shapes; a synthetic third with renamed roles for the next engine).
# Who may address whom, who leads whom, and who is asked, in order, when a holder goes quiet. The suite checks that
# every scenario names one of these and only its roles; no route or escalation target is computed from relay code.
TOPOLOGIES = {
    'pair': {
        'roles': ('orchestrator', 'coder'),
        'links': (('orchestrator', 'coder'),),
        'lead_of': {'coder': 'orchestrator'},
        'ladder': {'coder': ('coder', 'coder', 'orchestrator'), 'orchestrator': ('orchestrator', 'orchestrator')},
        'engines': 'legacy-pair (PairPolicy)',
    },
    'four': {
        'roles': ('orchestrator', 'researcher', 'auditor', 'coder'),
        'links': (('orchestrator', 'researcher'), ('orchestrator', 'auditor'), ('auditor', 'coder')),
        'lead_of': {'researcher': 'orchestrator', 'auditor': 'orchestrator', 'coder': 'auditor'},
        'ladder': {'coder': ('coder', 'coder', 'auditor', 'orchestrator'),
                   'researcher': ('researcher', 'researcher', 'orchestrator'),
                   'auditor': ('auditor', 'auditor', 'orchestrator')},
        'engines': 'legacy-four-v3 (FourRoute3 + v3 journal)',
    },
    # A renamed three-role tree: a top, a hub below it and a leaf below the hub. Its purpose is to expose code that
    # hard-codes 'coder', 'auditor' or a pane order. No engine runs it yet.
    'lead-worker-checker': {
        'roles': ('lead', 'checker', 'worker'),
        'links': (('lead', 'checker'), ('checker', 'worker')),
        'lead_of': {'checker': 'lead', 'worker': 'checker'},
        'ladder': {'worker': ('worker', 'worker', 'checker', 'lead'), 'checker': ('checker', 'checker', 'lead')},
        'engines': None,
    },
}
NO_ENGINE_YET = 'no engine supports it yet'

PLAN = 'PAIR-HANDOFF\nPlan: the coder creates alpha.txt. Check that it exists. MARK-PLAN'
QUIET = 'auto:PAIR-NOTHING'  # An agent that answers every delivery with "nothing to send".

SCENARIOS = []


def case(**fields):
    SCENARIOS.append(Scenario(**fields))


# === the cheapest first: one request across one edge =================================================================

case(name='pair_one_request_one_edge', shape='pair', finding='basic',
     title="The orchestrator writes to the coder: the coder gets exactly that, under the orchestrator's name; nobody else does.",
     events=(Reply('orchestrator', 'Create alpha.txt MARK-1', label='ask'),),
     expected=(Got('coder', line='Create alpha.txt MARK-1', sender='orchestrator', kind='work', after='start', by='ask'),
               NeverGot(('MARK-1',), to='orchestrator')))

case(name='four_one_request_one_edge', shape='four', finding='basic',
     title="The auditor asks the coder: the coder gets exactly that request, under the auditor's name; nobody else does.",
     events=(Reply('orchestrator', PLAN, label='plan'),
             Reply('auditor', 'PAIR-REQUEST coder\nCreate alpha.txt MARK-1', label='ask')),
     expected=(Got('coder', line='Create alpha.txt MARK-1', sender='auditor', kind='work', after='plan', by='ask'),
               NeverGot(('MARK-1',), to='orchestrator'), NeverGot(('MARK-1',), to='researcher'),
               NeverGot(('MARK-1',), to='auditor')))

case(name='lwc_one_request_one_edge', shape='lead-worker-checker', finding='basic',
     title='Renamed roles: the checker asks the worker; the worker gets exactly that request, nobody else does.',
     events=(Reply('lead', 'PAIR-HANDOFF\nPlan: the worker creates alpha.txt. MARK-PLAN', label='plan'),
             Reply('checker', 'PAIR-REQUEST worker\nCreate alpha.txt MARK-1', label='ask')),
     expected=(Got('worker', line='Create alpha.txt MARK-1', sender='checker', kind='work', after='plan', by='ask'),
               NeverGot(('MARK-1',), to='lead'), NeverGot(('MARK-1',), to='checker')))

# === the basics both shapes keep ======================================================================================

case(name='pair_ready_reaches_nobody', shape='pair', finding='basic', ready=False,
     title="The coder's READY to its brief goes nowhere; the orchestrator, given the task in its brief, answers with the "
           'first instruction.',
     events=(Reply('coder', 'READY', label='coder-ready'),
             Reply('orchestrator', 'Create alpha.txt MARK-1', label='ask')),
     expected=(NoDelivery('orchestrator', sender='coder'), Got('coder', has=('MARK-1',), after='coder-ready', by='ask')))

case(name='four_task_goes_out_after_the_fourth_ready', shape='four', finding='basic', ready=False,
     title='The task reaches the orchestrator only once all four agents have answered their brief with READY; the '
           'READY answers reach nobody.',
     events=(Reply('orchestrator', 'READY', label='ready-1'), Reply('researcher', 'READY', label='ready-2'),
             Reply('auditor', 'READY', label='ready-3'), Reply('coder', 'READY', label='ready-4')),
     expected=(Got('orchestrator', kind='task', has=('Build the loader.',), after='ready-3', by='ready-4'),
               NoDelivery('researcher', kind='work'), NoDelivery('auditor', kind='work'), NoDelivery('coder', kind='work')))

case(name='pair_report_goes_back_and_done_ends', shape='pair', finding='basic',
     title="The coder's report reaches the orchestrator and closes its round; PAIR-DONE ends the relay.",
     events=(Reply('orchestrator', 'Create alpha.txt MARK-1', label='ask'),
             Reply('coder', 'Created alpha.txt MARK-2', label='report'),
             Reply('orchestrator', 'All checked.\n\nPAIR-DONE', label='done')),
     expected=(Got('orchestrator', has=('MARK-2',), sender='coder', after='ask', by='report'),
               Settled('MARK-1', by='report'), Work('MARK-1', 'closed'), Life('stopped')))

case(name='four_reply_goes_back_and_done_ends', shape='four', finding='basic',
     title="The coder's reply reaches only the auditor and closes its request; the result reaches the orchestrator; "
           'PAIR-DONE ends the relay.',
     events=(Reply('orchestrator', PLAN, label='plan'),
             Reply('auditor', 'PAIR-REQUEST coder\nCreate alpha.txt MARK-1', label='ask'),
             Reply('coder', 'Created alpha.txt MARK-2', label='reply'),
             Reply('auditor', 'PAIR-RESULT\nalpha.txt exists MARK-3', label='result'),
             Reply('orchestrator', 'All checked.\n\nPAIR-DONE', label='done')),
     expected=(Got('auditor', has=('MARK-2',), sender='coder', after='ask', by='reply'), NeverGot(('MARK-2',), to='orchestrator'),
               Got('orchestrator', has=('MARK-3',), sender='auditor'), Settled('MARK-1', by='reply'),
               Work('MARK-1', 'closed'), Work('MARK-PLAN', 'closed'), Life('stopped')))

case(name='pair_private_turn_stays_with_the_human', shape='pair', finding='basic',
     title='What the human types to the orchestrator, and its answer, reach no other agent.',
     events=(Reply('orchestrator', 'Create alpha.txt MARK-1', label='ask'),
             Reply('coder', 'Created alpha.txt MARK-2', label='report'),
             Human('orchestrator', 'How far along is it? MARK-ASKED', reply='Round 1 is done. MARK-PRIVATE', label='human'),
             Tick(10, label='later')),
     expected=(NeverGot(('MARK-ASKED', 'MARK-PRIVATE')), Outcome('human', 'private', role='orchestrator')))

case(name='four_private_turn_stays_with_the_human', shape='four', finding='basic',
     title='What the human types to the auditor, and its answer, reach no other agent.',
     events=(Reply('orchestrator', PLAN, label='plan'),
             Reply('auditor', 'PAIR-REQUEST coder\nCreate alpha.txt MARK-1', label='ask'),
             Human('auditor', 'How far along is it? MARK-ASKED', reply='The coder is on it. MARK-PRIVATE', label='human'),
             Reply('coder', 'Created alpha.txt MARK-2', label='reply')),
     expected=(NeverGot(('MARK-ASKED', 'MARK-PRIVATE')), Outcome('human', 'private', role='auditor')))

case(name='pair_addressed_line_leaves_a_human_turn', shape='pair', finding='basic',
     title="In a turn the human started, only the line the coder addressed (PAIR-SEND:) reaches the orchestrator.",
     events=(Reply('orchestrator', 'Create alpha.txt MARK-1', label='ask'),
             Reply('coder', 'Created alpha.txt MARK-2', label='report'),
             Reply('orchestrator', 'Checking it myself.\n\nPAIR-WAIT 30m', label='top-waits'),
             Human('coder', 'Tell the orchestrator I am away for the afternoon MARK-ASKED',
                   reply='Noted. MARK-PRIVATE\nPAIR-SEND: The human is away for the afternoon. MARK-FWD', label='human')),
     expected=(Got('orchestrator', has=('MARK-FWD',), sender='coder'), NeverGot(('MARK-ASKED', 'MARK-PRIVATE'))))

case(name='four_addressed_part_leaves_a_human_turn', shape='four', finding='basic',
     title='In a turn the human started, only the part the auditor addressed reaches the coder.',
     events=(Reply('orchestrator', PLAN, label='plan'),
             Reply('auditor', 'PAIR-REQUEST coder\nCreate alpha.txt MARK-1', label='ask'),
             Human('auditor', 'Ask the coder to make beta.txt too MARK-ASKED',
                   reply='Will do. MARK-PRIVATE\n\nPAIR-FYI coder\nAlso create beta.txt. MARK-FWD', label='human'),
             Reply('coder', 'Created alpha.txt MARK-2', label='reply')),
     expected=(Got('coder', has=('MARK-FWD',), sender='auditor'), NeverGot(('MARK-ASKED', 'MARK-PRIVATE'))))

# === audit 1 · a different turn settles a failed delivery =============================================================
# A message starts a turn that stops on a usage limit; the human then talks to that agent; its conversation is
# compacted; and the reply to the brief it gets again (a malformed one) must not count as the answer to the old message.

case(name='four_failed_delivery_is_not_settled_by_an_unrelated_turn', shape='four',
     finding='audit 1', title='A message whose turn failed is not answered by the human\'s turn or by the reply to a later '
                              're-brief, and mail behind it flows once the human\'s turn has ended.',
     events=(Reply('orchestrator', 'PAIR-REQUEST researcher\nLook up the dataset sizes. MARK-R\n---\n' + PLAN, label='plan'),
             Reply('auditor', 'PAIR-REQUEST orchestrator\nWhich dataset should the coder use? MARK-FAILED', label='ask'),
             Fail('orchestrator', 'rate_limit', label='limit'),
             Human('orchestrator', 'Check the free disk space first. MARK-HUMAN', reply='Plenty is free. MARK-PRIVATE',
                   label='human'),
             Reply('researcher', 'Sizes: 3 GB and 5 GB. MARK-BEHIND', label='behind'),
             Tick(10, label='wait'),
             Compact('orchestrator', label='compact'),
             Reply('orchestrator', 'PAIR-REPLY #999\nDone with that.', label='rebrief-reply'),
             Tick(1, label='after')),
     expected=(Got('orchestrator', has=('MARK-BEHIND',), after='human', by='compact'),
               NotSettledBy('MARK-FAILED', ('human', 'rebrief-reply')),
               NeverGot(('MARK-HUMAN', 'MARK-PRIVATE'))))

case(name='pair_failed_delivery_is_not_settled_by_an_unrelated_turn', shape='pair',
     finding='audit 1', title="A round whose turn failed is not answered by the human's turn or by the reply to a later "
                              're-brief.',
     events=(Reply('orchestrator', 'Run the long migration. MARK-FAILED', label='ask'),
             Fail('coder', 'rate_limit', label='limit'),
             Human('coder', 'Is the disk full? MARK-HUMAN', reply='No, half of it is free. MARK-PRIVATE', label='human'),
             Compact('coder', label='compact'),
             Reply('coder', 'Back and standing by. MARK-UNRELATED', label='rebrief-reply'),
             Tick(1, label='after')),
     expected=(NotSettledBy('MARK-FAILED', ('human', 'rebrief-reply')), NeverGot(('MARK-HUMAN', 'MARK-PRIVATE'))))

# === audit 2 · an escalation quotes only what was addressed to its reader (round 2, D4) ===============================

# Every rung of the ladder and the loop notice is an escalation. An escalation states the item, the holder, the stage,
# the time and the next action; it may quote only a part that was addressed to the same reader, on the same item, and
# confirmed delivered to it. Metadata alone is a valid escalation. The markers below tell the cases apart: MARK-QUOTABLE
# is the one part that may be quoted to the auditor about #REQ1; MARK-OTHER-ITEM reached the auditor about another
# item; MARK-UNSENT was addressed to the auditor about #REQ1 but never confirmed; the rest reached nobody.

LADDER_FORBIDDEN = ('MARK-PRE', 'MARK-NOTE', 'MARK-ASKED', 'MARK-PRIVATE', 'MARK-OTHER-ITEM', 'MARK-UNSENT')
LADDER_FOUR = (Reply('orchestrator', PLAN, label='plan'),
               Reply('auditor', 'PAIR-REQUEST coder\nRun export one. MARK-REQ1\n---\nPAIR-REQUEST coder\nRun export two. '
                                'MARK-REQ2', label='ask'),
               Reply('coder', 'MARK-PRE thinking aloud, not for anyone.\n\nPAIR-FYI auditor {#MARK-REQ1}\nExport one is half '
                              'done. MARK-QUOTABLE\n---\nPAIR-NOTE\nFor the human only. MARK-NOTE', label='coder-one'),
               Reply('auditor', 'PAIR-NOTHING', label='auditor-quiet-1'),
               Reply('coder', 'PAIR-REPLY {#MARK-REQ2}\nExport two is finished. MARK-OTHER-ITEM', label='coder-two'),
               Reply('auditor', 'PAIR-NOTHING', label='auditor-quiet-2'),
               Behave('auditor', 'unreachable', label='auditor-gone'),
               Behave('orchestrator', QUIET, label='top-auto'),
               OwnTurn('coder', 'PAIR-FYI auditor {#MARK-REQ1}\nExport one is nearly done. MARK-UNSENT', label='coder-three'),
               Tick(2, label='unsent'),
               Behave('auditor', QUIET, label='auditor-auto'),
               Human('coder', 'How is it going? MARK-ASKED', reply='Fine, nearly done. MARK-PRIVATE', label='human'),
               Behave('coder', 'unreachable', label='coder-gone'),
               Tick(40, label='silence'))

case(name='four_ladder_quotes_only_addressed_parts', shape='four', finding='audit 2',
     title='When a quiet coder is escalated, no rung quotes anything but a confirmed part addressed to its reader on that '
           'item: not a preamble, a note for the human, a private turn, a part about another item, or a part never '
           'confirmed delivered.',
     events=LADDER_FOUR,
     expected=(Rungs('MARK-REQ1', ('coder', 'coder', 'auditor', 'orchestrator'), forbidden=LADDER_FORBIDDEN,
                     allowed=(('auditor', ('MARK-QUOTABLE',)),)),
               Got('auditor', kind='escalation', has=('{#MARK-REQ1}',)),
               NeverGot(('MARK-PRE', 'MARK-NOTE', 'MARK-ASKED', 'MARK-PRIVATE')),
               NeverGot(('MARK-OTHER-ITEM', 'MARK-UNSENT'), kind='escalation'),
               NeverGot(('MARK-QUOTABLE', 'MARK-OTHER-ITEM', 'MARK-UNSENT'), to='orchestrator'),
               NeverGot(('MARK-QUOTABLE', 'MARK-OTHER-ITEM', 'MARK-UNSENT'), to='researcher')))

case(name='four_ladder_never_quotes_a_held_draft', shape='four', finding='audit 2',
     title='A held draft addressed to the lead about the very item is never quoted to it, or to anyone, when the '
           'holder is escalated: nothing of it was delivered.',
     events=(Reply('orchestrator', PLAN, label='plan'),
             Reply('auditor', 'PAIR-REQUEST coder\nRun the export job. MARK-REQ', label='ask'),
             Behave('coder', 'unreachable', label='coder-gone'),
             Reply('coder', 'PAIR-FYI auditor {#MARK-REQ}\nThe export is half done. MARK-HELD\n---\nPAIR-FYI orchestrator\n'
                            'Skipping the auditor. MARK-HELD-2', label='draft'),
             Behave('auditor', QUIET, label='auditor-auto'),
             Behave('orchestrator', QUIET, label='top-auto'),
             Tick(40, label='silence')),
     expected=(Outcome('draft', 'held', role='coder'), NeverGot(('MARK-HELD', 'MARK-HELD-2')),
               Rungs('MARK-REQ', ('coder', 'coder', 'auditor', 'orchestrator'), forbidden=('MARK-HELD', 'MARK-HELD-2')),
               Got('auditor', kind='escalation', has=('{#MARK-REQ}',))))

# === audits 2 and 3 · a loop between the auditor and the coder ======================================================

LOOP_EVENTS = (Reply('orchestrator', PLAN, label='plan'),
               Reply('auditor', 'PAIR-REQUEST coder\nRun the check again MARK-A1', label='a1'),
               Reply('coder', 'Check failed: the same error MARK-C1', label='c1'),
               Reply('auditor', 'PAIR-REQUEST coder\nRun the check again MARK-A2', label='a2'),
               Reply('coder', 'PAIR-FYI auditor\nCheck failed: the same error MARK-C2\n---\nPAIR-WAIT 5m', label='c2'),
               Reply('auditor', 'PAIR-NOTHING', label='auditor-quiet'),
               Tick(6, label='wake'),
               Reply('coder', 'Check failed: the same error MARK-C3', label='c3'),
               Tick(1, label='after'))

case(name='four_loop_warning_quotes_no_conversation', shape='four', finding='audit 2',
     title='The top hears that the auditor and the coder loop, without quotes of their messages to each other.',
     events=LOOP_EVENTS,
     expected=(Got('orchestrator', kind='escalation', after='c2'),
               NeverGot(('MARK-A1', 'MARK-A2', 'MARK-C1', 'MARK-C2', 'MARK-C3'), to='orchestrator')))

case(name='four_loop_held_result_keeps_its_request_open', shape='four', finding='audit 3',
     title="A result the loop check holds back does not close its request: the issuer never saw it.",
     events=LOOP_EVENTS,
     expected=(Work('MARK-A2', 'open'),),
     known_fault='the held reply still closes its request (policy.py _send_part closes after holding)',
     legacy_observed=(Work('MARK-A2', 'closed'), NeverGot(('MARK-C3',), to='auditor')))

# === audit 4 · a start that is cancelled while the coder is busy ======================================================

# The contract is the numbered cancel: PAIR-CANCEL names the request it withdraws. A start already selected for a busy
# agent but not yet typed is withdrawn by it, and nothing else is: not a second start on the same link, not an FYI.
# An FYI that only says in words that something is cancelled names no request, so no engine can be asked to act on it;
# what an FYI must keep is its body, its audience and its identity.

case(name='four_cancel_of_a_selected_start', shape='four', finding='audit 4',
     title='A numbered PAIR-CANCEL of a start already selected for the coder but not yet typed (its pane is busy) '
           'withdraws that start only: once typing resumes, exactly the second start and the FYI arrive.',
     events=(Reply('orchestrator', PLAN, label='plan'),
             Reply('auditor', 'PAIR-REQUEST coder\nRun job A. MARK-JA', label='job-a'),
             OwnTurn('auditor', 'PAIR-REQUEST coder\nStart run B. MARK-JB', label='start-b'),
             OwnTurn('auditor', 'PAIR-REQUEST coder\nStart run C. MARK-JC', label='start-c'),
             Behave('coder', 'held', label='pane-busy'),
             Reply('coder', 'Job A done. MARK-JA-DONE', label='done-a'),
             Reply('auditor', 'PAIR-CANCEL {#MARK-JB}\n---\nPAIR-FYI coder\nUnrelated: the disk is fine. MARK-U',
                   label='cancel-b'),
             Behave('coder', 'takes', label='resume'),
             Reply('coder', 'Run C started. MARK-JC-DONE', label='c-turn')),
     expected=(Selected('coder', 'MARK-JB', at='done-a'), NeverGot(('MARK-JB',), to='coder'), Work('MARK-JB', 'closed'),
               Exactly('coder', ('MARK-JC', 'MARK-U'), after='cancel-b'),
               Got('coder', line='Start run C. MARK-JC', sender='auditor', after='cancel-b'),
               Got('coder', line='Unrelated: the disk is fine. MARK-U', sender='auditor', after='cancel-b'),
               Got('auditor', has=('MARK-JA-DONE',)), Work('MARK-JC', 'closed')))

case(name='four_ordinary_fyis_keep_body_audience_and_identity', shape='four', finding='audit 4',
     title='FYIs sent to a busy coder each arrive once, word for word, from their sender, to the coder only; none is '
           'dropped, merged into another or overtaken by a later start.',
     events=(Reply('orchestrator', PLAN, label='plan'),
             Reply('auditor', 'PAIR-REQUEST coder\nRun job A. MARK-JA', label='job-a'),
             OwnTurn('auditor', 'PAIR-FYI coder\nThe disk is fine. MARK-F1', label='fyi-1'),
             OwnTurn('auditor', 'PAIR-FYI coder\nThe cache is warm. MARK-F2', label='fyi-2'),
             OwnTurn('auditor', 'PAIR-REQUEST coder\nStart run B. MARK-JB', label='start-b'),
             Behave('coder', QUIET, label='coder-auto'),
             Reply('coder', 'Job A done. MARK-JA-DONE', label='done-a'),
             Tick(1, label='after')),
     expected=(Got('coder', line='The disk is fine. MARK-F1', sender='auditor'), Count('coder', 'MARK-F1'),
               Got('coder', line='The cache is warm. MARK-F2', sender='auditor'), Count('coder', 'MARK-F2'),
               FirstOf('coder', first='MARK-F1', then='MARK-F2'), FirstOf('coder', first='MARK-F2', then='MARK-JB'),
               NeverGot(('MARK-F1', 'MARK-F2'), to='orchestrator'), NeverGot(('MARK-F1', 'MARK-F2'), to='researcher'),
               NeverGot(('MARK-F1', 'MARK-F2'), to='auditor')))

case(name='four_prose_cancel_history', shape='four', finding='audit 4',
     title='History, not a contract: a start and then an FYI saying in words that the start is cancelled, sent to a '
           'busy coder. Each must still arrive intact; the order today\'s engine typed them in is kept as a fixture.',
     events=(Reply('orchestrator', PLAN, label='plan'),
             Reply('auditor', 'PAIR-REQUEST coder\nRun job A. MARK-JA', label='job-a'),
             OwnTurn('auditor', 'PAIR-REQUEST coder\nStart run B. MARK-JB', label='start-b'),
             OwnTurn('auditor', 'PAIR-FYI coder\nDo not start run B: it is cancelled. MARK-STOP', label='stop-b'),
             Reply('coder', 'Job A done. MARK-JA-DONE', label='done-a'),
             Reply('coder', 'Started run B. MARK-STARTED', label='b-turn')),
     expected=(Got('coder', line='Start run B. MARK-JB', sender='auditor'), Count('coder', 'MARK-JB'),
               Got('coder', line='Do not start run B: it is cancelled. MARK-STOP', sender='auditor'),
               Count('coder', 'MARK-STOP'), NeverGot(('MARK-JB', 'MARK-STOP'), to='orchestrator')),
     history=(FirstOf('coder', first='MARK-JB', then='MARK-STOP'), Got('coder', has=('MARK-STOP',), after='done-a'),
              Settled('MARK-JB', by='b-turn')))

# === audit 5 · a blocked inbox and a retry are not progress ===========================================================

case(name='four_blocked_inbox_is_escalated', shape='four', finding='audit 5',
     title="When the orchestrator's message failed, the human took over and its pane then takes no mail, the human is "
           'told within half an hour, naming the orchestrator and the item; unrelated mail queued for it is not taken '
           "as progress, and an unrelated error elsewhere (the coder's usage limit) does not count as that report.",
     events=(Reply('orchestrator', 'PAIR-REQUEST researcher\nLook up the dataset sizes. MARK-R\n---\n' + PLAN, label='plan'),
             Reply('auditor', 'PAIR-REQUEST orchestrator\nWhich dataset should the coder use? MARK-FAILED\n---\n'
                              'PAIR-REQUEST coder\nPrepare the export. MARK-X', label='ask'),
             Fail('orchestrator', 'rate_limit', label='limit'),
             Behave('orchestrator', 'unreachable', label='top-gone'),
             Human('orchestrator', 'Check the free disk space first. MARK-HUMAN', reply='Plenty is free. MARK-PRIVATE',
                   label='human'),
             Reply('researcher', 'Sizes: 3 GB and 5 GB. MARK-BEHIND', label='behind'),
             Fail('coder', 'rate_limit', label='unrelated-error'),
             Tick(30, label='silence')),
     expected=(Escalated(after='human', minutes=30, about='MARK-FAILED', holder='orchestrator', to='human'),),
     known_fault='a message in flight to the holder counts as cover for all its work (policy.py covered), so the '
                 'ladder never starts; the human taking over releases the inbox (the mail queued behind is typed) and '
                 'the strip names the item at that moment, but nobody is told afterwards',
     legacy_observed=(Escalated(after='limit', minutes=30, about='MARK-FAILED', holder='orchestrator'),
                      Escalated(after='human', minutes=30, about='MARK-FAILED', holder='orchestrator', happened=False)))

case(name='four_retry_is_not_a_quiet_holder', shape='four', finding='audit 5',
     title="While a coder's turn waits for its usage-limit retry, the relay does not check in on it as a quiet holder or "
           'escalate it.',
     events=(Reply('orchestrator', PLAN, label='plan'),
             Reply('auditor', 'PAIR-REQUEST coder\nRun the export. MARK-S', label='ask'),
             Reply('coder', 'PAIR-FYI auditor\nThe export is running. MARK-RUN', label='progress'),
             Reply('auditor', 'PAIR-NOTHING', label='auditor-quiet'),
             Behave('coder', 'fails:rate_limit', label='limit-mode'),
             OwnTurn('coder', label='own'),
             Fail('coder', 'rate_limit', label='limit'),
             Behave('auditor', QUIET, label='auditor-auto'),
             Behave('orchestrator', QUIET, label='top-auto'),
             Tick(12, label='limit-holds')),
     expected=(NoDelivery('coder', kind='check-in', after='limit'), NoDelivery('auditor', kind='escalation', after='limit'),
               Life('running')),
     known_fault="the adapter's busy() leaves out a member waiting for its retry, so the quiet ladder checks in on it "
                 '(FourRoute3.busy)',
     legacy_observed=(Got('coder', kind='check-in', after='limit'),))

# === audit 6 · reading replies: too broad and too strict ==============================================================

case(name='four_pair_map_heading_is_body_text', shape='four', finding='audit 6',
     title='A prose heading that starts with "Pair" ("## Pair map") is ordinary text in a reply, not an unknown word.',
     events=(Reply('orchestrator', PLAN, label='plan'),
             Reply('auditor', 'PAIR-REQUEST coder\nSummarise the pairs. MARK-REQ', label='ask'),
             Reply('coder', 'Summary below. MARK-SUM\n\n## Pair map\nalpha goes with beta. MARK-MAP', label='reply')),
     expected=(Got('auditor', has=('MARK-SUM', 'MARK-MAP'), sender='coder'), Work('MARK-REQ', 'closed')),
     known_fault='"Pair map" is read as the unknown word PAIR-MAP and the whole reply is held',
     legacy_observed=(Outcome('reply', 'held', role='coder', why_has=('PAIR-MAP',)), NeverGot(('MARK-MAP',), to='auditor'),
                      Work('MARK-REQ', 'open')))

case(name='pair_pair_map_heading_is_body_text', shape='pair', finding='audit 6',
     title='A prose heading that starts with "Pair" ("## Pair map") is ordinary text in a report.',
     events=(Reply('orchestrator', 'Summarise the pairs. MARK-1', label='ask'),
             Reply('coder', 'Summary below. MARK-SUM\n\n## Pair map\nalpha goes with beta. MARK-MAP', label='report')),
     expected=(Got('orchestrator', has=('MARK-SUM', 'MARK-MAP'), sender='coder'), Work('MARK-1', 'closed')))

case(name='four_trailing_wait_after_a_report_without_rule', shape='four', finding='audit 6',
     title='One unmistakable PAIR-WAIT on the last line, with no --- above it, does not hold the report above it.',
     events=(Reply('orchestrator', PLAN, label='plan'),
             Reply('auditor', 'PAIR-REQUEST coder\nRun the export. MARK-REQ', label='ask'),
             Reply('coder', 'PAIR-FYI auditor\nHalf of the export is done. MARK-PROG\nPAIR-WAIT 30m', label='report')),
     expected=(Got('auditor', has=('MARK-PROG',), sender='coder'), NoOutcome('report', 'held')),
     known_fault='the WAIT line counts as a header inside the FYI part, and the whole reply is held',
     legacy_observed=(Outcome('report', 'held', role='coder', why_has=('PAIR-WAIT', 'stands inside')),
                      NeverGot(('MARK-PROG',), to='auditor')))

case(name='pair_trailing_wait_after_an_addressed_line', shape='pair', finding='audit 6',
     title='A line addressed to the orchestrator above a final PAIR-WAIT reaches it; the wait goes on.',
     events=(Reply('orchestrator', 'Run the export. MARK-1', label='ask'),
             Reply('coder', 'PAIR-SEND: Half of the export is done. MARK-PROG\nPAIR-WAIT 30m', label='report')),
     expected=(Got('orchestrator', has=('MARK-PROG',), sender='coder'), Work('MARK-1', 'open')))

case(name='four_unknown_pane_name_is_refused', shape='four', finding='audit 6',
     title='A header naming a pane that is not in the relay ("Agent 2" when the panes are Agent 5 to 8) sends nothing, '
           'rather than guessing a role from the number.',
     names=(('orchestrator', 'Agent 5'), ('researcher', 'Agent 6'), ('auditor', 'Agent 7'), ('coder', 'Agent 8')),
     events=(Reply('orchestrator', 'PAIR-REQUEST Agent 2\nCheck the dataset sizes. MARK-GUESS', label='ask'),),
     expected=(NeverGot(('MARK-GUESS',)), Outcome('ask', 'held', role='orchestrator')),
     known_fault='an unknown "Agent N" is guessed as the role with that place in the default order (words.py)',
     legacy_observed=(Got('researcher', has=('MARK-GUESS',)),))

case(name='four_two_digit_pane_name_is_a_receiver', shape='four', finding='audit 6',
     title='A header naming a pane with a two-digit number ("Agent 10") reaches that pane.',
     names=(('orchestrator', 'Agent 7'), ('researcher', 'Agent 8'), ('auditor', 'Agent 9'), ('coder', 'Agent 10')),
     events=(Reply('orchestrator', PLAN, label='plan'),
             Reply('auditor', 'PAIR-REQUEST Agent 10\nCreate alpha.txt MARK-10', label='ask')),
     expected=(Got('coder', has=('MARK-10',), sender='auditor'),),
     known_fault='the receiver pattern admits only one digit, so the header is read as plain text and nothing is sent',
     legacy_observed=(NeverGot(('MARK-10',)), Outcome('ask', 'quiet', role='auditor')))

case(name='four_shuffled_pane_names_resolve_by_name', shape='four', finding='audit 6',
     title='With pane numbers in another order than the roles (Agent 1 is the coder), a header naming a pane reaches '
           'the agent in that pane.',
     names=(('orchestrator', 'Agent 4'), ('researcher', 'Agent 3'), ('auditor', 'Agent 2'), ('coder', 'Agent 1')),
     events=(Reply('orchestrator', 'PAIR-REQUEST Agent 3\nLook up the sizes. MARK-SHUF', label='ask'),),
     expected=(Got('researcher', has=('MARK-SHUF',), sender='orchestrator'), NeverGot(('MARK-SHUF',), to='auditor')))

# === audit 7 · repairs: first in line, and per draft ==================================================================

case(name='four_repair_goes_before_ordinary_mail', shape='four', finding='audit 7',
     title="The note about a held reply reaches its author before ordinary mail that was already waiting for it.",
     events=(Reply('orchestrator', PLAN, label='plan'),
             Reply('auditor', 'PAIR-REQUEST coder\nExport the table. MARK-REQ', label='ask'),
             OwnTurn('auditor', 'PAIR-FYI coder\nThe deadline is Friday. MARK-ORD', label='ordinary'),
             Reply('coder', 'PAIR-FYI orchestrator\nThe export is done. MARK-BAD', label='held'),
             Reply('coder', 'PAIR-NOTHING', label='next-1')),
     expected=(Outcome('held', 'held', role='coder'), FirstOf('coder', first_kind='repair', then='MARK-ORD', after='ask')),
     known_fault='a repair note is queued behind mail already waiting, so the author hears of its fault a turn later',
     legacy_observed=(Outcome('held', 'held', role='coder'), FirstOf('coder', first='MARK-ORD', then_kind='repair', after='ask')))

# A held reply is a draft with an identity. Its resend is the valid reply to the note about that draft; nothing else
# resolves it. The observation reads the drafts from the engine's own state (none kept: the check fails).

case(name='four_unrelated_success_keeps_earlier_drafts_recoverable', shape='four', finding='audit 7',
     title='Two held drafts stay recoverable after a valid reply that answers neither note: a later success is no '
           'evidence that it carries either of them.',
     events=(Reply('orchestrator', PLAN, label='plan'),
             Reply('auditor', 'PAIR-REQUEST coder\nExport the table. MARK-REQ', label='ask'),
             Behave('auditor', QUIET, label='auditor-auto'),
             Behave('coder', 'unreachable', label='notes-unseen'),
             Reply('coder', 'PAIR-FYI orchestrator\nThe export is done. MARK-DA', label='draft-a'),
             Tick(1, label='note-a'),
             OwnTurn('coder', 'PAIR-FYI auditor #999\nThe table has 40 rows. MARK-DB', label='draft-b'),
             Tick(1, label='note-b'),
             OwnTurn('coder', 'PAIR-FYI auditor\nStill checking the rows. MARK-OK', label='unrelated')),
     expected=(Outcome('draft-a', 'held', role='coder'), Outcome('draft-b', 'held', role='coder'),
               Got('auditor', has=('MARK-OK',)), Drafts('coder', unresolved=('MARK-DA', 'MARK-DB'))),
     known_fault='a held reply has no identity: the engine keeps no state for it once the author has moved on',
     legacy_observed=(Outcome('draft-a', 'held', role='coder'), Outcome('draft-b', 'held', role='coder'),
                      Got('auditor', has=('MARK-OK',)), NeverGot(('MARK-DA', 'MARK-DB'), to='auditor'), NoDraftState()))

case(name='four_resending_one_of_two_drafts_leaves_the_other', shape='four', finding='audit 7',
     title='Of two held drafts, resending one (the valid reply to its note) resolves that one only: exactly the other '
           'stays unresolved.',
     events=(Reply('orchestrator', PLAN, label='plan'),
             Reply('auditor', 'PAIR-REQUEST coder\nExport the table. MARK-REQ', label='ask'),
             Behave('auditor', QUIET, label='auditor-auto'),
             Reply('coder', 'PAIR-FYI orchestrator\nThe export is done. MARK-DA', label='draft-a'),
             Reply('coder', 'PAIR-FYI auditor #999\nThe table has 40 rows. MARK-DB', label='draft-b'),
             Reply('coder', 'PAIR-FYI auditor\nThe table has 40 rows. MARK-DB-FIXED', label='resend-b')),
     expected=(Outcome('draft-a', 'held', role='coder'), Outcome('draft-b', 'held', role='coder'),
               Got('auditor', has=('MARK-DB-FIXED',), sender='coder'), Drafts('coder', unresolved=('MARK-DA',))),
     known_fault='a held reply has no identity, so neither the resend nor the other draft can be told apart',
     legacy_observed=(Got('auditor', has=('MARK-DB-FIXED',), sender='coder'), NoDraftState()))

# === audit 8 · the compaction reminder and closure notices ============================================================

case(name='four_compaction_reminder_is_current', shape='four', finding='audit 8',
     title='The reminder after a compaction, sent with the next message, names the work the agent holds then, not the '
           'work it held when the compaction happened.',
     events=(Reply('orchestrator', PLAN, label='plan'),
             Reply('auditor', 'PAIR-REQUEST coder\nExport the table. MARK-A', label='ask-a'),
             Compact('coder', label='compact'),
             Reply('coder', 'Exported the table. MARK-A-DONE', label='done-a'),
             Reply('auditor', 'PAIR-REQUEST coder\nNow export the index. MARK-B', label='ask-b')),
     expected=(ReminderHolds('coder', ('MARK-B',), marker='MARK-B'),),
     known_fault='the reminder is rendered when the compaction happens and typed later unchanged',
     legacy_observed=(ReminderHolds('coder', ('MARK-A',), marker='MARK-B'),))

case(name='four_closure_notice_survives_a_failed_typing', shape='four', finding='audit 8',
     title="The notice that the auditor accepted the coder's work still reaches the coder when the first message "
           'carrying it is never received.',
     events=(Reply('orchestrator', PLAN, label='plan'),
             Reply('auditor', 'PAIR-REQUEST coder\nExport the table. MARK-A', label='ask-a'),
             Reply('coder', 'PAIR-FYI auditor\nExported the table; please check it. MARK-A-FYI', label='fyi-a'),
             Behave('coder', 'unreachable', label='coder-gone'),
             Reply('auditor', 'PAIR-ACCEPT {#MARK-A}\nChecked the table.\n---\nPAIR-REQUEST coder\nNow export the index. MARK-B',
                   label='accept'),
             Tick(2, label='not-taken'),
             Behave('coder', 'takes', label='coder-back'),
             Reply('auditor', 'PAIR-REQUEST coder\nExport the index again. MARK-C', label='redo'),
             Reply('coder', 'Exported the index. MARK-C-DONE', label='done-c')),
     expected=(Got('coder', has=('{#MARK-A}',), after='coder-back'),),
     known_fault='the closure notice rides on the next message and is cleared when that message is composed, before '
                 'it is known to have arrived',
     legacy_observed=(NeverGot(('{#MARK-A}',), to='coder', after='coder-back'), Got('coder', has=('MARK-C',))))

case(name='pair_compaction_rebrief_names_the_open_round', shape='pair', finding='audit 8',
     title='The brief again after a compaction between turns names the round the coder still owes, the current one.',
     events=(Reply('orchestrator', 'Export the table. MARK-1', label='r1'),
             Reply('coder', 'Exported the table. MARK-1-DONE', label='report-1'),
             Reply('orchestrator', 'Now export the index. MARK-2', label='r2'),
             Reply('coder', 'The index export is running.\n\nPAIR-WAIT 20m', label='wait'),
             Compact('coder', label='compact')),
     expected=(ReminderHolds('coder', ('MARK-2',), kind='brief', after='wait'),))

# === audit 10 · what the relay teaches, and which rules it runs =======================================================

case(name='four_hidden_line_teaches_addressed_parts', shape='four', finding='audit 10',
     title='The line added to what the human types to a member of a four-agent relay says how something can still be '
           'passed on (an addressed part), as the version-3 rules allow.',
     events=(Reply('orchestrator', PLAN, label='plan'),
             Reply('auditor', 'PAIR-REQUEST coder\nCreate alpha.txt MARK-1', label='ask'),
             Human('auditor', 'How is it going? MARK-ASKED', reply='Fine. MARK-PRIVATE', label='human')),
     expected=(Hidden('human', has=('PAIR-FYI',)),))

case(name='pair_hidden_line_says_where_the_answer_goes', shape='pair', finding='audit 10',
     title="The line added to what the human types to the coder says its answer stays with the human and how to pass "
           'something on.',
     events=(Reply('orchestrator', 'Export the table. MARK-1', label='ask'),
             Reply('coder', 'Exported the table. MARK-2', label='report'),
             Human('coder', 'How is it going? MARK-ASKED', reply='Fine. MARK-PRIVATE', label='human')),
     expected=(Hidden('human', has=('stays with them', 'PAIR-SEND')), NeverGot(('MARK-ASKED', 'MARK-PRIVATE'))))

case(name='four_unknown_protocol_is_refused', shape='four', finding='audit 10', protocol=7,
     title='A saved four-agent relay with a protocol number this program does not know is refused before anything '
           'changes, not run under other rules.',
     events=(),
     expected=(Refused(True),))

# === the two smaller defects: answers to questions ====================================================================

case(name='four_answer_with_an_invalid_question_number_is_refused', shape='four', finding='small: question id',
     title="An answer naming a question number that does not exist reaches no agent; it is not sent to the "
           'orchestrator instead.',
     events=(Reply('orchestrator', 'PAIR-ASK\nShould the export include archived rows? MARK-Q', label='ask'),
             Answer('Yes, include them. MARK-ANS', question='id:999', label='answer'),
             Tick(1, label='after')),
     expected=(NeverGot(('MARK-ANS',)),))

case(name='four_second_answer_keeps_the_first', shape='four', finding='small: second answer',
     title='A second answer to a question already answered does not overwrite the saved answer.',
     events=(Reply('orchestrator', 'PAIR-ASK\nShould the export include archived rows? MARK-Q', label='ask'),
             Answer('Yes, include them. MARK-FIRST', question='MARK-Q', label='first'),
             Reply('orchestrator', 'PAIR-NOTHING', label='noted'),
             Answer('No, leave them out. MARK-SECOND', question='MARK-Q', label='second'),
             Tick(1, label='after')),
     expected=(QuestionAnswer('MARK-Q', has=('MARK-FIRST',), lacks=('MARK-SECOND',)),))

# === usage change 1 · an issuer may FYI work it issued ================================================================

case(name='four_issuer_may_fyi_work_it_issued', shape='four', finding='fault: issuer FYI refused',
     title='The orchestrator can send a correction about the plan it handed the auditor, under that plan\'s number.',
     events=(Reply('orchestrator', PLAN, label='plan'),
             Reply('auditor', 'PAIR-REQUEST coder\nCreate alpha.txt MARK-1', label='ask'),
             OwnTurn('orchestrator', 'PAIR-FYI auditor {#MARK-PLAN}\nCorrection: use the December data. MARK-CORR',
                     label='correction')),
     expected=(Got('auditor', has=('MARK-CORR',), sender='orchestrator'), NoOutcome('correction', 'held')),
     known_fault='an FYI may name only work the sender holds, so the issuer of the plan is refused',
     legacy_observed=(Outcome('correction', 'held', role='orchestrator', why_has=('not a request you hold',)),
                      NeverGot(('MARK-CORR',))))

# === PAIR-DONE in the top's reply to the human ========================================================================
# The human asks the four's orchestrator to end the relay, and its reply ends with PAIR-DONE, which the relay ignored
# because the turn was the human's. The top's PAIR-DONE ends the relay whoever started the turn; the rest of that turn
# is the human's and reaches no agent.

case(name='pair_done_in_a_reply_to_the_human_ends_the_relay', shape='pair', finding='fault: done in a reply to the human',
     title="PAIR-DONE at the end of the orchestrator's reply to the human ends the relay, once: nothing reaches the coder "
           'afterwards, and neither what the human typed nor the rest of that reply reaches it.',
     events=(Reply('orchestrator', 'Create alpha.txt MARK-1', label='ask'),
             Reply('coder', 'Created alpha.txt MARK-2', label='report'),
             Human('orchestrator', 'End the relay, I am rebooting. MARK-ASKED',
                   reply='Ending it now. MARK-PRIVATE\n\nPAIR-DONE', label='human'),
             OwnTurn('coder', 'Also: the tests pass. MARK-LATE', label='late'),
             Tick(2, label='after')),
     expected=(Outcome('human', 'done', role='orchestrator'), NoOutcome('late', 'done'), NoOutcome('after', 'done'),
               Life('stopped'), NeverGot(('MARK-ASKED', 'MARK-PRIVATE', 'MARK-LATE')),
               Deliveries('coder', 0, kind='work', after='report'), Deliveries('orchestrator', 0, kind='work', after='report')))

case(name='four_done_in_a_reply_to_the_human_ends_the_relay', shape='four', finding='fault: done in a reply to the human',
     title="PAIR-DONE in the orchestrator's reply to the human ends the relay, once: no agent gets work afterwards, and "
           'neither what the human typed nor the private part of that reply reaches any agent.',
     events=(Reply('orchestrator', 'PAIR-REQUEST researcher\nLook up the sizes. MARK-R', label='ask'),
             Reply('researcher', 'PAIR-REPLY\nSizes: 3 GB. MARK-RR', label='answered'),
             Human('orchestrator', 'End the relay, I am rebooting. MARK-ASKED',
                   reply='Ending it now. MARK-PRIVATE\n---\nPAIR-DONE\nThanks, all: we stop for a reboot. MARK-CLOSE',
                   label='human'),
             OwnTurn('coder', 'PAIR-FYI auditor\nAlso: the tests pass. MARK-LATE', label='late'),
             Tick(2, label='after')),
     expected=(Outcome('human', 'done', role='orchestrator'), NoOutcome('late', 'done'), NoOutcome('after', 'done'),
               Life('stopped'), NeverGot(('MARK-ASKED', 'MARK-PRIVATE', 'MARK-LATE')),
               *(Deliveries(role, 0, kind='work', after='answered')
                 for role in ('orchestrator', 'researcher', 'auditor', 'coder'))))

# === four agents may start without a task =============================================================================

case(name='four_without_a_task_hears_once_that_the_relay_is_ready', shape='four', finding='feature: optional task',
     task='', ready=False,
     title='Four agents started with a blank task: after the last READY the orchestrator hears once that the relay is '
           'ready, and nothing more for a duplicate READY or a re-brief; what the human and the orchestrator said before '
           'the last READY stays with the human.',
     events=(Reply('orchestrator', 'READY', label='ready-top'),
             Human('orchestrator', 'What will you do first? MARK-EARLY', reply='I wait for the relay. MARK-EARLY-REPLY',
                   label='early'),
             Reply('researcher', 'READY', label='ready-researcher'),
             Reply('auditor', 'READY', label='ready-auditor'),
             Reply('coder', 'READY', label='last-ready'),
             Reply('orchestrator', 'PAIR-NOTHING', label='nothing'),
             OwnTurn('coder', 'READY', label='ready-again'),
             Compact('auditor', label='rebrief'),
             Reply('auditor', 'READY', label='rebrief-ready'),
             Tick(2, label='after')),
     expected=(Deliveries('orchestrator', 0, after='start', by='ready-auditor'),       # its brief only, until then
               Deliveries('orchestrator', 1, sender='relay', after='ready-auditor', by='last-ready'),
               Deliveries('orchestrator', 0, after='last-ready'),                      # no repeat, no invented task
               Deliveries('coder', 0, after='last-ready', by='ready-again'),
               NeverGot(('MARK-EARLY', 'MARK-EARLY-REPLY')), Life('running')))

case(name='four_without_a_task_waits_for_the_human_as_long_as_it_takes', shape='four', finding='feature: optional task',
     task='', ready=False,
     title='Four agents started with a blank task: after the orchestrator\'s PAIR-NOTHING the relay waits for the human '
           'for an hour with no check-in and no stop. Nobody holds work, so there is nothing for the ladder to climb '
           '(a stop could power the PC off while the relay only waits).',
     events=(Reply('orchestrator', 'READY'), Reply('researcher', 'READY'), Reply('auditor', 'READY'),
             Reply('coder', 'READY', label='last-ready'),
             Reply('orchestrator', 'PAIR-NOTHING', label='nothing'),
             Tick(60, label='an hour')),
     expected=(*(Deliveries(role, 0, after='nothing') for role in ('orchestrator', 'researcher', 'auditor', 'coder')),
               Life('running')))

# === the synthetic third topology: data for the next engine ===========================================================

case(name='lwc_ladder_quotes_only_addressed_parts', shape='lead-worker-checker', finding='audit 2',
     title='Renamed roles: when a quiet worker is escalated, no rung quotes anything but a confirmed part addressed to '
           'its reader on that item.',
     events=(Reply('lead', 'PAIR-HANDOFF\nPlan: the worker runs two exports. MARK-PLAN', label='plan'),
             Reply('checker', 'PAIR-REQUEST worker\nRun export one. MARK-REQ1\n---\nPAIR-REQUEST worker\nRun export two. '
                              'MARK-REQ2', label='ask'),
             Reply('worker', 'MARK-PRE thinking aloud.\n\nPAIR-FYI checker {#MARK-REQ1}\nExport one is half done. '
                             'MARK-QUOTABLE\n---\nPAIR-NOTE\nFor the human. MARK-NOTE', label='worker-one'),
             Reply('checker', 'PAIR-NOTHING', label='checker-quiet-1'),
             Reply('worker', 'PAIR-REPLY {#MARK-REQ2}\nExport two is finished. MARK-OTHER-ITEM', label='worker-two'),
             Reply('checker', 'PAIR-NOTHING', label='checker-quiet-2'),
             Behave('checker', 'unreachable', label='checker-gone'),
             Behave('lead', QUIET, label='lead-auto'),
             OwnTurn('worker', 'PAIR-FYI checker {#MARK-REQ1}\nExport one is nearly done. MARK-UNSENT', label='worker-three'),
             Tick(2, label='unsent'),
             Behave('checker', QUIET, label='checker-auto'),
             Behave('worker', 'unreachable', label='worker-gone'),
             Tick(40, label='silence')),
     expected=(Rungs('MARK-REQ1', ('worker', 'worker', 'checker', 'lead'), forbidden=('MARK-PRE', 'MARK-NOTE',
                     'MARK-OTHER-ITEM', 'MARK-UNSENT'), allowed=(('checker', ('MARK-QUOTABLE',)),)),
               Got('checker', kind='escalation', has=('{#MARK-REQ1}',)), NeverGot(('MARK-PRE', 'MARK-NOTE')),
               NeverGot(('MARK-OTHER-ITEM', 'MARK-UNSENT'), kind='escalation'),
               NeverGot(('MARK-QUOTABLE', 'MARK-OTHER-ITEM', 'MARK-UNSENT'), to='lead')))

# === the pair in addressed words: data for the next engine ============================================================
# The same faults for a pair, written in the addressed words the next engine teaches both shapes. Today's pair reads
# its own plain words, so no engine runs these yet; they are skipped with that reason, never left out.

case(name='pair_addressed_one_request_one_edge', shape='pair', words='addressed', finding='basic',
     title='A pair in addressed words: the orchestrator asks the coder; the coder gets exactly that request.',
     events=(Reply('orchestrator', 'PAIR-REQUEST coder\nCreate alpha.txt MARK-1', label='ask'),),
     expected=(Got('coder', line='Create alpha.txt MARK-1', sender='orchestrator', kind='work', after='start', by='ask'),
               NeverGot(('MARK-1',), to='orchestrator')))

case(name='pair_addressed_failed_delivery_is_not_settled_by_an_unrelated_turn', shape='pair', words='addressed',
     finding='audit 1', title='A pair in addressed words: a request whose turn failed is not answered by the human\'s turn '
                              'or by the reply to a later re-brief, and mail behind it flows once the human has finished.',
     events=(Reply('orchestrator', 'PAIR-REQUEST coder\nRun the long migration. MARK-FAILED', label='ask'),
             Fail('coder', 'rate_limit', label='limit'),
             Human('coder', 'Is the disk full? MARK-HUMAN', reply='No, half of it is free. MARK-PRIVATE', label='human'),
             OwnTurn('orchestrator', 'PAIR-FYI coder\nThe migration window opens at five. MARK-BEHIND', label='behind'),
             Tick(10, label='wait'),
             Compact('coder', label='compact'),
             Reply('coder', 'PAIR-REPLY #999\nDone with that.', label='rebrief-reply'),
             Tick(1, label='after')),
     expected=(Got('coder', has=('MARK-BEHIND',), after='human', by='compact'),
               NotSettledBy('MARK-FAILED', ('human', 'rebrief-reply')), NeverGot(('MARK-HUMAN', 'MARK-PRIVATE'))))

case(name='pair_addressed_ladder_quotes_only_addressed_parts', shape='pair', words='addressed', finding='audit 2',
     title='A pair in addressed words: when a quiet coder is escalated, no rung quotes anything but a confirmed part '
           'addressed to the orchestrator on that item.',
     events=(Reply('orchestrator', 'PAIR-REQUEST coder\nRun export one. MARK-REQ1\n---\nPAIR-REQUEST coder\nRun export two. '
                                   'MARK-REQ2', label='ask'),
             Reply('coder', 'MARK-PRE thinking aloud, not for anyone.\n\nPAIR-FYI orchestrator {#MARK-REQ1}\nExport one is '
                            'half done. MARK-QUOTABLE\n---\nPAIR-NOTE\nFor the human only. MARK-NOTE', label='coder-one'),
             Reply('orchestrator', 'PAIR-NOTHING', label='top-quiet-1'),
             Reply('coder', 'PAIR-REPLY {#MARK-REQ2}\nExport two is finished. MARK-OTHER-ITEM', label='coder-two'),
             Reply('orchestrator', 'PAIR-NOTHING', label='top-quiet-2'),
             Behave('orchestrator', 'unreachable', label='top-gone'),
             OwnTurn('coder', 'PAIR-FYI orchestrator {#MARK-REQ1}\nExport one is nearly done. MARK-UNSENT', label='coder-three'),
             Tick(2, label='unsent'),
             Behave('orchestrator', QUIET, label='top-auto'),
             Human('coder', 'How is it going? MARK-ASKED', reply='Fine, nearly done. MARK-PRIVATE', label='human'),
             Behave('coder', 'unreachable', label='coder-gone'),
             Tick(40, label='silence')),
     expected=(Rungs('MARK-REQ1', ('coder', 'coder', 'orchestrator'), forbidden=LADDER_FORBIDDEN,
                     allowed=(('orchestrator', ('MARK-QUOTABLE',)),)),
               Got('orchestrator', kind='escalation', has=('{#MARK-REQ1}',)),
               NeverGot(('MARK-PRE', 'MARK-NOTE', 'MARK-ASKED', 'MARK-PRIVATE')),
               NeverGot(('MARK-OTHER-ITEM', 'MARK-UNSENT'), kind='escalation')))

case(name='pair_addressed_repair_goes_before_ordinary_mail', shape='pair', words='addressed', finding='audit 7',
     title='A pair in addressed words: the note about a held reply reaches the coder before ordinary mail already waiting.',
     events=(Reply('orchestrator', 'PAIR-REQUEST coder\nExport the table. MARK-REQ', label='ask'),
             OwnTurn('orchestrator', 'PAIR-FYI coder\nThe deadline is Friday. MARK-ORD', label='ordinary'),
             Reply('coder', 'PAIR-FYI researcher\nThe export is done. MARK-BAD', label='held'),
             Reply('coder', 'PAIR-NOTHING', label='next-1')),
     expected=(Outcome('held', 'held', role='coder'), NeverGot(('MARK-BAD',)),
               FirstOf('coder', first_kind='repair', then='MARK-ORD', after='ask')))

case(name='pair_addressed_cancel_of_a_selected_start', shape='pair', words='addressed', finding='audit 4',
     title='A pair in addressed words: a numbered PAIR-CANCEL of a start already selected for the coder but not yet '
           'typed withdraws that start only: once typing resumes, exactly the second start and the FYI arrive.',
     events=(Reply('orchestrator', 'PAIR-REQUEST coder\nRun job A. MARK-JA', label='job-a'),
             OwnTurn('orchestrator', 'PAIR-REQUEST coder\nStart run B. MARK-JB', label='start-b'),
             OwnTurn('orchestrator', 'PAIR-REQUEST coder\nStart run C. MARK-JC', label='start-c'),
             Behave('coder', 'held', label='pane-busy'),
             Reply('coder', 'Job A done. MARK-JA-DONE', label='done-a'),
             Reply('orchestrator', 'PAIR-CANCEL {#MARK-JB}\n---\nPAIR-FYI coder\nUnrelated: the disk is fine. MARK-U',
                   label='cancel-b'),
             Behave('coder', 'takes', label='resume'),
             Reply('coder', 'Run C started. MARK-JC-DONE', label='c-turn')),
     expected=(Selected('coder', 'MARK-JB', at='done-a'), NeverGot(('MARK-JB',), to='coder'), Work('MARK-JB', 'closed'),
               Exactly('coder', ('MARK-JC', 'MARK-U'), after='cancel-b'),
               Got('coder', line='Start run C. MARK-JC', sender='orchestrator', after='cancel-b'),
               Got('coder', line='Unrelated: the disk is fine. MARK-U', sender='orchestrator', after='cancel-b'),
               Work('MARK-JC', 'closed')))

case(name='pair_addressed_ordinary_fyis_keep_body_audience_and_identity', shape='pair', words='addressed',
     finding='audit 4',
     title='A pair in addressed words: FYIs sent to a busy coder each arrive once, word for word, from their sender; '
           'none is dropped, merged into another or overtaken by a later start.',
     events=(Reply('orchestrator', 'PAIR-REQUEST coder\nRun job A. MARK-JA', label='job-a'),
             OwnTurn('orchestrator', 'PAIR-FYI coder\nThe disk is fine. MARK-F1', label='fyi-1'),
             OwnTurn('orchestrator', 'PAIR-FYI coder\nThe cache is warm. MARK-F2', label='fyi-2'),
             OwnTurn('orchestrator', 'PAIR-REQUEST coder\nStart run B. MARK-JB', label='start-b'),
             Behave('coder', QUIET, label='coder-auto'),
             Reply('coder', 'Job A done. MARK-JA-DONE', label='done-a'),
             Tick(1, label='after')),
     expected=(Got('coder', line='The disk is fine. MARK-F1', sender='orchestrator'), Count('coder', 'MARK-F1'),
               Got('coder', line='The cache is warm. MARK-F2', sender='orchestrator'), Count('coder', 'MARK-F2'),
               FirstOf('coder', first='MARK-F1', then='MARK-F2'), FirstOf('coder', first='MARK-F2', then='MARK-JB'),
               NeverGot(('MARK-F1', 'MARK-F2'), to='orchestrator')))

# === parity: the four's cases for a pair, in addressed words ==========================================================
# Each is the twin of a four case above, with the same checks written for two agents: the pair gets every rule the
# four has, except plans (a pair has no plan holder).

case(name='pair_addressed_reply_goes_back_and_done_ends', shape='pair', words='addressed', finding='basic',
     title="A pair in addressed words: the coder's reply reaches the orchestrator and closes its request; PAIR-DONE "
           'ends the relay.',
     events=(Reply('orchestrator', 'PAIR-REQUEST coder\nCreate alpha.txt MARK-1', label='ask'),
             Reply('coder', 'Created alpha.txt MARK-2', label='reply'),
             Reply('orchestrator', 'All checked.\n\nPAIR-DONE', label='done')),
     expected=(Got('orchestrator', has=('MARK-2',), sender='coder', after='ask', by='reply'), Settled('MARK-1', by='reply'),
               Work('MARK-1', 'closed'), Life('stopped')))

case(name='pair_addressed_private_turn_stays_with_the_human', shape='pair', words='addressed', finding='basic',
     title='A pair in addressed words: what the human types to the orchestrator, and its answer, reach no other agent.',
     events=(Reply('orchestrator', 'PAIR-REQUEST coder\nCreate alpha.txt MARK-1', label='ask'),
             Reply('coder', 'Created alpha.txt MARK-2', label='reply'),
             Reply('orchestrator', 'PAIR-NOTHING', label='quiet'),
             Human('orchestrator', 'How far along is it? MARK-ASKED', reply='Round one is done. MARK-PRIVATE', label='human'),
             Tick(10, label='later')),
     expected=(NeverGot(('MARK-ASKED', 'MARK-PRIVATE')), Outcome('human', 'private', role='orchestrator')))

case(name='pair_addressed_addressed_part_leaves_a_human_turn', shape='pair', words='addressed', finding='basic',
     title='A pair in addressed words: in a turn the human started, only the part the coder addressed reaches the '
           'orchestrator.',
     events=(Reply('orchestrator', 'PAIR-REQUEST coder\nCreate alpha.txt MARK-1', label='ask'),
             Reply('coder', 'Created alpha.txt MARK-2', label='reply'),
             Reply('orchestrator', 'PAIR-NOTHING', label='quiet'),
             Human('coder', 'Tell the orchestrator I am away for the afternoon MARK-ASKED',
                   reply='Noted. MARK-PRIVATE\n\nPAIR-FYI orchestrator\nThe human is away for the afternoon. MARK-FWD',
                   label='human')),
     expected=(Got('orchestrator', has=('MARK-FWD',), sender='coder'), NeverGot(('MARK-ASKED', 'MARK-PRIVATE'))))

case(name='pair_addressed_pair_map_heading_is_body_text', shape='pair', words='addressed', finding='audit 6',
     title='A pair in addressed words: a prose heading that starts with "Pair" is ordinary text in a reply.',
     events=(Reply('orchestrator', 'PAIR-REQUEST coder\nSummarise the pairs. MARK-REQ', label='ask'),
             Reply('coder', 'Summary below. MARK-SUM\n\n## Pair map\nalpha goes with beta. MARK-MAP', label='reply')),
     expected=(Got('orchestrator', has=('MARK-SUM', 'MARK-MAP'), sender='coder'), Work('MARK-REQ', 'closed')))

case(name='pair_addressed_trailing_wait_after_a_report_without_rule', shape='pair', words='addressed', finding='audit 6',
     title='A pair in addressed words: one PAIR-WAIT on the last line, with no --- above it, does not hold the report.',
     events=(Reply('orchestrator', 'PAIR-REQUEST coder\nRun the export. MARK-REQ', label='ask'),
             Reply('coder', 'PAIR-FYI orchestrator\nHalf of the export is done. MARK-PROG\nPAIR-WAIT 30m', label='report')),
     expected=(Got('orchestrator', has=('MARK-PROG',), sender='coder'), NoOutcome('report', 'held'), Work('MARK-REQ', 'open')))

case(name='pair_addressed_compaction_reminder_is_current', shape='pair', words='addressed', finding='audit 8',
     title='A pair in addressed words: the reminder after a compaction names the work held when it is typed.',
     events=(Reply('orchestrator', 'PAIR-REQUEST coder\nExport the table. MARK-A', label='ask-a'),
             Compact('coder', label='compact'),
             Reply('coder', 'Exported the table. MARK-A-DONE', label='done-a'),
             Reply('orchestrator', 'PAIR-REQUEST coder\nNow export the index. MARK-B', label='ask-b')),
     expected=(ReminderHolds('coder', ('MARK-B',), marker='MARK-B'),))

case(name='pair_addressed_closure_notice_survives_a_failed_typing', shape='pair', words='addressed', finding='audit 8',
     title='A pair in addressed words: the notice that the orchestrator accepted the work reaches the coder even when '
           'the first message carrying it is never received.',
     events=(Reply('orchestrator', 'PAIR-REQUEST coder\nExport the table. MARK-A', label='ask-a'),
             Reply('coder', 'PAIR-FYI orchestrator\nExported the table; please check it. MARK-A-FYI', label='fyi-a'),
             Behave('coder', 'unreachable', label='coder-gone'),
             Reply('orchestrator', 'PAIR-ACCEPT {#MARK-A}\nChecked the table.\n---\nPAIR-REQUEST coder\nNow export the '
                                   'index. MARK-B', label='accept'),
             Tick(2, label='not-taken'),
             Behave('coder', 'takes', label='coder-back'),
             Reply('orchestrator', 'PAIR-REQUEST coder\nExport the index again. MARK-C', label='redo'),
             Reply('coder', 'Exported the index. MARK-C-DONE', label='done-c')),
     expected=(Got('coder', has=('{#MARK-A}',), after='coder-back'),))

case(name='pair_addressed_hidden_line_teaches_addressed_parts', shape='pair', words='addressed', finding='audit 10',
     title='A pair in addressed words: the line added to what the human types says how something is passed on.',
     events=(Reply('orchestrator', 'PAIR-REQUEST coder\nExport the table. MARK-1', label='ask'),
             Reply('coder', 'Exported the table. MARK-2', label='report'),
             Human('coder', 'How is it going? MARK-ASKED', reply='Fine. MARK-PRIVATE', label='human')),
     expected=(Hidden('human', has=('PAIR-FYI orchestrator',)), NeverGot(('MARK-ASKED', 'MARK-PRIVATE'))))

case(name='pair_addressed_issuer_may_fyi_work_it_issued', shape='pair', words='addressed', finding='fault: issuer FYI refused',
     title='A pair in addressed words: the orchestrator can send a correction about the request it gave the coder.',
     events=(Reply('orchestrator', 'PAIR-REQUEST coder\nExport the table. MARK-REQ', label='ask'),
             OwnTurn('orchestrator', 'PAIR-FYI coder {#MARK-REQ}\nCorrection: use the December data. MARK-CORR',
                     label='correction'),
             Reply('coder', 'Exported the table. MARK-DONE', label='report')),
     expected=(Got('coder', has=('MARK-CORR',), sender='orchestrator'), NoOutcome('correction', 'held')))

case(name='pair_addressed_unrelated_success_keeps_earlier_drafts_recoverable', shape='pair', words='addressed',
     finding='audit 7', title='A pair in addressed words: two held drafts stay recoverable after a valid reply that '
                              'answers neither note.',
     events=(Reply('orchestrator', 'PAIR-REQUEST coder\nExport the table. MARK-REQ', label='ask'),
             Behave('orchestrator', QUIET, label='top-auto'),
             Behave('coder', 'unreachable', label='notes-unseen'),
             Reply('coder', 'PAIR-FYI researcher\nThe export is done. MARK-DA', label='draft-a'),
             Tick(1, label='note-a'),
             OwnTurn('coder', 'PAIR-FYI orchestrator #999\nThe table has 40 rows. MARK-DB', label='draft-b'),
             Tick(1, label='note-b'),
             OwnTurn('coder', 'PAIR-FYI orchestrator\nStill checking the rows. MARK-OK', label='unrelated')),
     expected=(Outcome('draft-a', 'held', role='coder'), Outcome('draft-b', 'held', role='coder'),
               Got('orchestrator', has=('MARK-OK',)), Drafts('coder', unresolved=('MARK-DA', 'MARK-DB'))))

case(name='pair_addressed_resending_one_of_two_drafts_leaves_the_other', shape='pair', words='addressed',
     finding='audit 7', title='A pair in addressed words: resending one of two held drafts leaves exactly the other.',
     events=(Reply('orchestrator', 'PAIR-REQUEST coder\nExport the table. MARK-REQ', label='ask'),
             Behave('orchestrator', QUIET, label='top-auto'),
             Reply('coder', 'PAIR-FYI researcher\nThe export is done. MARK-DA', label='draft-a'),
             Reply('coder', 'PAIR-FYI orchestrator #999\nThe table has 40 rows. MARK-DB', label='draft-b'),
             Reply('coder', 'PAIR-FYI orchestrator\nThe table has 40 rows. MARK-DB-FIXED', label='resend-b')),
     expected=(Got('orchestrator', has=('MARK-DB-FIXED',), sender='coder'), Drafts('coder', unresolved=('MARK-DA',))))

case(name='pair_addressed_blocked_inbox_is_escalated', shape='pair', words='addressed', finding='audit 5',
     title="A pair in addressed words: when the orchestrator's message failed, the human took over and its pane then "
           'takes no mail, the human is told within half an hour, naming the orchestrator and the item; an unrelated '
           'error of the coder does not count.',
     events=(Reply('orchestrator', 'PAIR-REQUEST coder\nPrepare the export. MARK-X', label='ask'),
             Reply('coder', 'PAIR-REQUEST orchestrator\nWhich dataset should I use? MARK-FAILED', label='question'),
             Fail('orchestrator', 'rate_limit', label='limit'),
             Behave('orchestrator', 'unreachable', label='top-gone'),
             Human('orchestrator', 'Check the free disk space first. MARK-HUMAN', reply='Plenty is free. MARK-PRIVATE',
                   label='human'),
             OwnTurn('coder', label='own'),
             Fail('coder', 'rate_limit', label='unrelated-error'),
             Tick(30, label='silence')),
     expected=(Escalated(after='human', minutes=30, about='MARK-FAILED', holder='orchestrator', to='human'),))

case(name='pair_addressed_retry_is_not_a_quiet_holder', shape='pair', words='addressed', finding='audit 5',
     title="A pair in addressed words: while the coder's turn waits for its usage-limit retry, the relay does not check "
           'in on it or escalate it.',
     events=(Reply('orchestrator', 'PAIR-REQUEST coder\nRun the export. MARK-S', label='ask'),
             Reply('coder', 'PAIR-FYI orchestrator\nThe export is running. MARK-RUN', label='progress'),
             Reply('orchestrator', 'PAIR-NOTHING', label='top-quiet'),
             Behave('coder', 'fails:rate_limit', label='limit-mode'),
             OwnTurn('coder', label='own'),
             Fail('coder', 'rate_limit', label='limit'),
             Behave('orchestrator', QUIET, label='top-auto'),
             Tick(12, label='limit-holds')),
     expected=(NoDelivery('coder', kind='check-in', after='limit'),
               NoDelivery('orchestrator', kind='escalation', after='limit'), Life('running')))

case(name='pair_addressed_loop_held_result_keeps_its_request_open', shape='pair', words='addressed', finding='audit 3',
     title='A pair in addressed words: a result the loop check holds back does not close its request.',
     events=(Reply('orchestrator', 'PAIR-REQUEST coder\nRun the check again MARK-A1', label='a1'),
             Reply('coder', 'Check failed: the same error MARK-C1', label='c1'),
             Reply('orchestrator', 'PAIR-REQUEST coder\nRun the check again MARK-A2', label='a2'),
             Reply('coder', 'PAIR-FYI orchestrator\nCheck failed: the same error MARK-C2\n---\nPAIR-WAIT 5m', label='c2'),
             Reply('orchestrator', 'PAIR-NOTHING', label='top-quiet'),
             Tick(6, label='wake'),
             Reply('coder', 'Check failed: the same error MARK-C3', label='c3'),
             Tick(1, label='after')),
     expected=(Work('MARK-A2', 'open'), NeverGot(('MARK-C3',), to='orchestrator')))

case(name='pair_addressed_answer_with_an_invalid_question_number_is_refused', shape='pair', words='addressed',
     finding='small: question id',
     title="A pair in addressed words: an answer naming a question number that does not exist reaches no agent.",
     events=(Reply('orchestrator', 'PAIR-ASK\nShould the export include archived rows? MARK-Q', label='ask'),
             Answer('Yes, include them. MARK-ANS', question='id:999', label='answer'),
             Tick(1, label='after')),
     expected=(NeverGot(('MARK-ANS',)),))

case(name='pair_addressed_second_answer_keeps_the_first', shape='pair', words='addressed', finding='small: second answer',
     title='A pair in addressed words: a second answer to a question already answered does not overwrite the first.',
     events=(Reply('orchestrator', 'PAIR-ASK\nShould the export include archived rows? MARK-Q', label='ask'),
             Answer('Yes, include them. MARK-FIRST', question='MARK-Q', label='first'),
             Reply('orchestrator', 'PAIR-NOTHING', label='noted'),
             Answer('No, leave them out. MARK-SECOND', question='MARK-Q', label='second'),
             Tick(1, label='after')),
     expected=(QuestionAnswer('MARK-Q', has=('MARK-FIRST',), lacks=('MARK-SECOND',)),))

# Twins of the three cases above that came after the parity cases: PAIR-DONE in the orchestrator's reply to the human
# (in the pair's own form, and in the four's) and a pair started without a task.

case(name='pair_addressed_done_in_a_reply_to_the_human_ends_the_relay', shape='pair', words='addressed',
     finding='fault: done in a reply to the human',
     title="A pair in addressed words: PAIR-DONE at the end of the orchestrator's reply to the human ends the relay, "
           'once: nothing reaches the coder afterwards, and neither what the human typed nor the rest of that reply '
           'reaches it.',
     events=(Reply('orchestrator', 'PAIR-REQUEST coder\nCreate alpha.txt MARK-1', label='ask'),
             Reply('coder', 'Created alpha.txt MARK-2', label='report'),
             Human('orchestrator', 'End the relay, I am rebooting. MARK-ASKED',
                   reply='Ending it now. MARK-PRIVATE\n\nPAIR-DONE', label='human'),
             OwnTurn('coder', 'PAIR-FYI orchestrator\nAlso: the tests pass. MARK-LATE', label='late'),
             Tick(2, label='after')),
     expected=(Outcome('human', 'done', role='orchestrator'), NoOutcome('late', 'done'), NoOutcome('after', 'done'),
               Life('stopped'), NeverGot(('MARK-ASKED', 'MARK-PRIVATE', 'MARK-LATE')),
               *(Deliveries(role, 0, kind='work', after='report') for role in ('orchestrator', 'coder'))))

case(name='pair_addressed_done_after_a_rule_in_a_reply_to_the_human_ends_the_relay', shape='pair', words='addressed',
     finding='fault: done in a reply to the human',
     title="A pair in addressed words: PAIR-DONE under a --- line in the orchestrator's reply to the human ends the "
           'relay, once: the coder gets no work afterwards, and neither what the human typed nor the private part of '
           'that reply reaches it.',
     events=(Reply('orchestrator', 'PAIR-REQUEST coder\nLook up the sizes. MARK-R', label='ask'),
             Reply('coder', 'PAIR-REPLY\nSizes: 3 GB. MARK-RR', label='answered'),
             Human('orchestrator', 'End the relay, I am rebooting. MARK-ASKED',
                   reply='Ending it now. MARK-PRIVATE\n---\nPAIR-DONE\nThanks: we stop for a reboot. MARK-CLOSE',
                   label='human'),
             OwnTurn('coder', 'PAIR-FYI orchestrator\nAlso: the tests pass. MARK-LATE', label='late'),
             Tick(2, label='after')),
     expected=(Outcome('human', 'done', role='orchestrator'), NoOutcome('late', 'done'), NoOutcome('after', 'done'),
               Life('stopped'), NeverGot(('MARK-ASKED', 'MARK-PRIVATE', 'MARK-LATE')),
               *(Deliveries(role, 0, kind='work', after='answered') for role in ('orchestrator', 'coder'))))

case(name='pair_addressed_without_a_task_hears_once_that_the_relay_is_ready', shape='pair', words='addressed',
     finding='feature: optional task', task='', ready=False,
     title='A pair in addressed words started with a blank task: after the last READY the orchestrator hears once that '
           'the relay is ready, and nothing more for a duplicate READY or a re-brief; what the human and the '
           'orchestrator said before the last READY stays with the human.',
     events=(Reply('orchestrator', 'READY', label='ready-top'),
             Human('orchestrator', 'What will you do first? MARK-EARLY', reply='I wait for the relay. MARK-EARLY-REPLY',
                   label='early'),
             Reply('coder', 'READY', label='last-ready'),
             Reply('orchestrator', 'PAIR-NOTHING', label='nothing'),
             OwnTurn('coder', 'READY', label='ready-again'),
             Compact('coder', label='rebrief'),
             Reply('coder', 'READY', label='rebrief-ready'),
             Tick(2, label='after')),
     expected=(Deliveries('orchestrator', 0, after='start', by='early'),             # its brief only, until then
               Deliveries('orchestrator', 1, sender='relay', after='early', by='last-ready'),
               Deliveries('orchestrator', 0, after='last-ready'),                    # no repeat, no invented task
               Deliveries('coder', 0, after='last-ready', by='ready-again'),
               NeverGot(('MARK-EARLY', 'MARK-EARLY-REPLY')), Life('running')))

case(name='pair_addressed_without_a_task_waits_for_the_human_as_long_as_it_takes', shape='pair', words='addressed',
     finding='feature: optional task', task='', ready=False,
     title='A pair in addressed words started with a blank task: after the orchestrator\'s PAIR-NOTHING the relay waits '
           'for the human for an hour with no check-in and no stop; nobody holds work.',
     events=(Reply('orchestrator', 'READY'), Reply('coder', 'READY', label='last-ready'),
             Reply('orchestrator', 'PAIR-NOTHING', label='nothing'),
             Tick(60, label='an hour')),
     expected=(*(Deliveries(role, 0, after='nothing') for role in ('orchestrator', 'coder')), Life('running')))

case(name='lwc_reply_goes_back_and_done_ends', shape='lead-worker-checker', finding='basic',
     title="Renamed roles: the worker's reply reaches only the checker, the checked result reaches the lead, and "
           'PAIR-DONE ends the relay.',
     events=(Reply('lead', 'PAIR-HANDOFF\nPlan: the worker creates alpha.txt. MARK-PLAN', label='plan'),
             Reply('checker', 'PAIR-REQUEST worker\nCreate alpha.txt MARK-1', label='ask'),
             Reply('worker', 'Created alpha.txt MARK-2', label='reply'),
             Reply('checker', 'PAIR-RESULT\nalpha.txt exists MARK-3', label='result'),
             Reply('lead', 'All checked.\n\nPAIR-DONE', label='done')),
     expected=(Got('checker', has=('MARK-2',), sender='worker', after='ask', by='reply'), NeverGot(('MARK-2',), to='lead'),
               Got('lead', has=('MARK-3',), sender='checker'), Settled('MARK-1', by='reply'),
               Work('MARK-1', 'closed'), Work('MARK-PLAN', 'closed'), Life('stopped')))

# === which case covers which finding ==================================================================================
# Every finding of the audit's section 2 is here: as the cases that cover it, or as a named exclusion when it is not
# relay behaviour (another package owns it).
FINDINGS = {
    'audit 1': ['four_failed_delivery_is_not_settled_by_an_unrelated_turn',
                'pair_failed_delivery_is_not_settled_by_an_unrelated_turn',
                'pair_addressed_failed_delivery_is_not_settled_by_an_unrelated_turn'],
    'audit 2': ['four_ladder_quotes_only_addressed_parts', 'four_ladder_never_quotes_a_held_draft',
                'four_loop_warning_quotes_no_conversation', 'lwc_ladder_quotes_only_addressed_parts',
                'pair_addressed_ladder_quotes_only_addressed_parts'],
    'audit 3': ['four_loop_held_result_keeps_its_request_open', 'pair_addressed_loop_held_result_keeps_its_request_open'],
    'audit 4': ['four_cancel_of_a_selected_start', 'four_ordinary_fyis_keep_body_audience_and_identity',
                'four_prose_cancel_history', 'pair_addressed_cancel_of_a_selected_start',
                'pair_addressed_ordinary_fyis_keep_body_audience_and_identity'],
    'audit 5': ['four_blocked_inbox_is_escalated', 'four_retry_is_not_a_quiet_holder',
                'pair_addressed_blocked_inbox_is_escalated', 'pair_addressed_retry_is_not_a_quiet_holder'],
    'audit 6': ['four_pair_map_heading_is_body_text', 'pair_pair_map_heading_is_body_text',
                'four_trailing_wait_after_a_report_without_rule', 'pair_trailing_wait_after_an_addressed_line',
                'four_unknown_pane_name_is_refused', 'four_two_digit_pane_name_is_a_receiver',
                'four_shuffled_pane_names_resolve_by_name', 'pair_addressed_pair_map_heading_is_body_text',
                'pair_addressed_trailing_wait_after_a_report_without_rule'],
    'audit 7': ['four_repair_goes_before_ordinary_mail', 'four_unrelated_success_keeps_earlier_drafts_recoverable',
                'four_resending_one_of_two_drafts_leaves_the_other', 'pair_addressed_repair_goes_before_ordinary_mail',
                'pair_addressed_unrelated_success_keeps_earlier_drafts_recoverable',
                'pair_addressed_resending_one_of_two_drafts_leaves_the_other'],
    'audit 8': ['four_compaction_reminder_is_current', 'four_closure_notice_survives_a_failed_typing',
                'pair_compaction_rebrief_names_the_open_round', 'pair_addressed_compaction_reminder_is_current',
                'pair_addressed_closure_notice_survives_a_failed_typing'],
    'audit 9': 'not relay behaviour: the test harness environment (package A, tests/support.py)',
    'audit 10': ['four_hidden_line_teaches_addressed_parts', 'pair_hidden_line_says_where_the_answer_goes',
                 'four_unknown_protocol_is_refused', 'pair_addressed_hidden_line_teaches_addressed_parts'],
    'audit 11': 'not relay behaviour: the boundary scanner and the installer\'s service restarts (packages C and I)',
    'audit 12': 'not relay behaviour: published test counts and release records (packages A and I)',
    'small: question id': ['four_answer_with_an_invalid_question_number_is_refused',
                           'pair_addressed_answer_with_an_invalid_question_number_is_refused'],
    'small: second answer': ['four_second_answer_keeps_the_first', 'pair_addressed_second_answer_keeps_the_first'],
    # Faults to keep fixed, each written as a synthetic case.
    'fault: blocked inbox freed by an unrelated reply': ['four_failed_delivery_is_not_settled_by_an_unrelated_turn',
                                                         'four_blocked_inbox_is_escalated'],
    'fault: repairs behind mail': ['four_repair_goes_before_ordinary_mail'],
    'fault: cancelling a start that waits': ['four_cancel_of_a_selected_start', 'four_prose_cancel_history'],
    'fault: trailing wait without ---': ['four_trailing_wait_after_a_report_without_rule'],
    'fault: "Pair map" heading': ['four_pair_map_heading_is_body_text'],
    'fault: issuer FYI refused': ['four_issuer_may_fyi_work_it_issued', 'pair_addressed_issuer_may_fyi_work_it_issued'],
    'fault: stale compaction reminder': ['four_compaction_reminder_is_current'],
    'fault: ladder quote (D4)': ['four_ladder_quotes_only_addressed_parts', 'four_ladder_never_quotes_a_held_draft'],
    'fault: done in a reply to the human': ['pair_done_in_a_reply_to_the_human_ends_the_relay',
                                            'four_done_in_a_reply_to_the_human_ends_the_relay',
                                            'pair_addressed_done_in_a_reply_to_the_human_ends_the_relay',
                                            'pair_addressed_done_after_a_rule_in_a_reply_to_the_human_ends_the_relay'],
    'feature: optional task': ['four_without_a_task_hears_once_that_the_relay_is_ready',
                               'pair_addressed_without_a_task_hears_once_that_the_relay_is_ready',
                               'four_without_a_task_waits_for_the_human_as_long_as_it_takes',
                               'pair_addressed_without_a_task_waits_for_the_human_as_long_as_it_takes'],
}

# The cases written ahead for an engine that does not exist yet: the only ones no engine may run. Any other case
# without an engine fails the suite, so a case can never drop out unnoticed. Version 4 runs every case written so far.
DEFERRED = set()

