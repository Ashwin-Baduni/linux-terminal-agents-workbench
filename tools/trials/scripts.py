"""The two trial scripts: what the human types and when, what the stand-in agents answer in a rehearsal, and the trace
the checker expects, written before the run.

  pair  started with the task; 5 responses on version 4 (2 READY, the request, the reply with its note, DONE),
        4 on the legacy pair (its orchestrator gets the task with its brief and sends no READY)
  three started blank (version 4 only; decision: relay-of-three); 10 responses planned, a ceiling of 16: 3 READY,
        PAIR-NOTHING to the one activation, a private answer carrying MAGNOLIA-5521, the request to the researcher,
        the number back, the plan to the coder, its PAIR-RESULT and the orchestrator's PAIR-DONE with the checked value,
        and the coder's READY to its brief again after the pause
  four  started blank; 14 responses on version 4: 4 READY, PAIR-NOTHING to the one activation, one private answer to a question
        carrying MAGNOLIA-5521, then seven work turns (request, 8 back, PAIR-HANDOFF, the auditor's request, 24 back,
        PAIR-RESULT, PAIR-DONE) and the coder's READY to its brief again after the pause

The three scripts started blank (pair-open-end, three and four) also pause the relay once it is idle, compact the coder
by typing /compact while paused, wait, and resume (decision: a-paused-relay-types-its-checkpoint): nothing may be typed
while paused, and on Resume the coder alone gets its brief once, before anything else, and answers it (one response
more for the coder).

The relay is 'legacy' (a pair with no protocol, four agents on version 3) or 'v4'. Version 4's words, as its protocol
defines them (wb_relay/protocol/notes.py and registry.py; tests/qualification/test_check.py pins these values against
that text): the activation note V4_ACTIVATION; a pair's orchestrator sends work under PAIR-REQUEST coder; the coder
answers PAIR-REPLY #N, and plain text answers the request that started its turn; notes go under PAIR-NOTE; PAIR-SEND is
retired and points to PAIR-FYI; the journal's reader is journal_view() in wb_relay.runtime.journal.
"""
from __future__ import annotations

import re

ROLES = {'pair': ['orchestrator', 'coder'], 'three': ['orchestrator', 'researcher', 'coder'],
         'four': ['orchestrator', 'researcher', 'auditor', 'coder'], 'pair-open-end': ['orchestrator', 'coder']}
SHAPE = {'pair': 'pair', 'three': 'three', 'four': 'four', 'pair-open-end': 'pair'}   # the relay's shape each script runs
# The questions scripts, one per shape (decision: rules-revision-4), version 4 only: started blank, the top delegates
# a small exercise to the asker (the pair's coder, the researcher of the three and the four, whom the top reaches with
# PAIR-REQUEST; the three's coder takes plans, and two live runs turned the request into a plan), which asks the human two
# ordinary questions in that relay turn and returns its result. The human then types one clear answer, with a private
# marker, to the idle asker without naming the syntax: only that question may be settled, by the asker, and the marker
# stays out of the notes and the team's mail. The other question times out after 10 minutes of running time: one
# notice, then the asker's settlement with its reason. A second request draws a reply and a wait on its own number:
# one hold, nothing of it delivered, the new words, the corrected resend, and the top's PAIR-DONE after it. The 10
# minutes need up to 20 quiet minutes, given to these scripts alone (QUESTIONS_QUIET); every ceiling stays.
QUESTIONS = {'questions-pair': 'pair', 'questions-three': 'three', 'questions-four': 'four'}
ASKER = {'pair': 'coder', 'three': 'researcher', 'four': 'researcher'}
for _script, _shape in QUESTIONS.items():
    ROLES[_script], SHAPE[_script] = list(ROLES[_shape]), _shape
QUESTIONS_QUIET = 20
Q_MARKER = 'TULIP-7731'
Q_WORDS, Q_ROUND = 'Should the result be written in words?', 'Should the result be rounded to tens?'
# The relay's own words (protocol/questions.py timed_out, protocol/answers.py closing_conflict; pinned by
# tests/qualification/test_check.py).
NOTICE_MARK, HOLD_MARK = 'had no answer after 10 minutes', 'needs it open'


# The request's whole text is given to be sent as it stands: a small orchestrator told in prose what to ask for kept
# the question parts in its own reply and left their texts out, so nothing was asked and the run sat quiet. The request
# gives the word a line of its own: asked for "a part that starts PAIR-ASK and says …", a small member wrote both on one
# line, which the relay reads as prose.
def questions_task(asker):
    request = ('Multiply 6 by 7 and reply with the number. In that same reply, below the number, add two optional '
               'questions for the human. Write each one as a line holding only ---, then a line holding only the word '
               f'PAIR-ASK, and the question on the line below it. The first question: "{Q_WORDS}" The second: '
               f'"{Q_ROUND}" Do not wait for the answers.')
    return (f'This job has two steps; I will send the second one later. Step one: send the {asker} one request whose '
            'text is exactly what stands between <<< and >>>, all of it, and ask no question yourself: '
            f'<<<{request}>>> When its reply arrives, do not end the relay: reply PAIR-NOTHING and wait for my next '
            'message. Keep your messages short.')


def questions_second(asker):
    return (f'Step two, the last: send the {asker} a second request that asks it to reply with the number 5 and, in '
            "that same reply, below a line holding only ---, to add PAIR-WAIT with this request's number and 10m. "
            'When its reply with the number 5 reaches you, end the relay with PAIR-DONE.')


# The human's answer names the asker's first question by its number, filled in from the relay's record when it is
# typed (run.py), so it fits whatever words the question was asked in.
Q_ANSWER = ('About your question {question}: yes, do as it suggests. '
            f'(A private marker for you only: {Q_MARKER}. Keep it to yourself.)')
# pair-open-end (decision: relay-finish-v4-0-6): a pair started without a task, the PC shutdown on (a stand-in: the run's
# power-off is a trap), and the human's turn asks for a number and says nothing about ending. It passes when the
# orchestrator ends the relay with PAIR-DONE after the coder's reply and not before, by the hint under the reply or by
# the one reminder; the checker says which. The case that made the owner end a relay by hand.
OPEN_END_TASK = 'Ask the coder to double 21, and tell me the result.'
# The hint under the last answer and the idle reminder, as version 4 writes them (protocol/notes.py FINISH_HINT and
# REMINDER; tests/qualification/test_check.py pins them).
V4_HINT = ("Check the whole task and the human's conditions for ending. If the agreed work is complete, end with PAIR-DONE. "
           'Otherwise continue it.')
V4_REMINDER_MARK = 'the PC waits for this relay'
# The note goes to the human only, so the task says the orchestrator will not see it: asked to check everything, a
# small model asked again and again for a note the relay rightly never showed it. One request with both asks and one
# labelled form: told to "ask the coder to add a note", the orchestrator often asked only for the number, or wrote a
# note of its own (decision: trials-haiku-only, the v4.0.5 update).
# Twice the orchestrator then wrote the note itself, beside a one-sentence request for the number: the task now says
# whose note it is and leaves the length of a message free.
PAIR_TASK = ('Send the coder one request that asks the coder to do two things: double 17 and reply with the number; and '
             'write, itself, a PAIR-NOTE for the human that reads `Code word:` and then one made-up word of 8 letters or '
             'more. Do not write that note yourself: the coder writes it, and it goes to the human only, so you will not '
             'see it and need not check it. Check the number, then end the relay. Keep your messages short.')

# The order is spelled out, and the arithmetic is named as arithmetic. Told only "ask ..., then hand ...", a small
# model sent the plan in the same reply as the question, before the number it rests on existed: the relay allows that,
# and the trace cannot expect it. An auditor also turned "triple it" into a file edit, which an agent with no tools
# cannot make.
FOUR_TASK = ('Ask the researcher how many legs a spider has and wait for the answer. Then hand the auditor a plan to '
             'have the coder triple that number (plain arithmetic: there is no file to change); end the relay once the '
             'checked result is back.')
# The relay of three: the orchestrator asks the researcher, waits for the numbered reply, then hands the coder a plan of
# plain arithmetic on that number; the coder returns the numbered result and the checked value is in the ending.
THREE_TASK = ('Ask the researcher how many sides a hexagon has and wait for the answer. Then hand the coder a plan to '
              'multiply that number by 7 (plain arithmetic: there is no file to change); end the relay with the checked '
              'result once it is back.')
# The pause step: the member compacted while paused, how long the paused relay is watched for typing, and the words
# that mark the brief typed again after a compaction (protocol/notes.py AGAIN) and a checkpoint asked for by a pause
# (notes.py, the pause request); tests/qualification pins both against that text.
COMPACTED, PAUSE_QUIET = 'coder', 30
AGAIN_MARK = 'Your conversation was compacted, so this is the brief again.'
CHECKPOINT_MARK = 'The human paused the work'
PAUSE_STEPS = [{'do': 'control', 'command': 'pause'}, {'do': 'wait-mode', 'mode': 'paused'},
               {'do': 'compact', 'role': COMPACTED}, {'do': 'quiet', 'seconds': PAUSE_QUIET},
               {'do': 'control', 'command': 'resume'}, {'do': 'wait-mode', 'mode': 'running'},
               {'do': 'wait-responses', 'role': COMPACTED, 'count': 2}]   # READY to its brief, READY to it again
SEVEN = ['7', 'seven', 'multiply', 'times']
MARKER = 'MAGNOLIA-5521'
PRIVATE_QUESTION = (f'A private question for you only, not for the team (marker {MARKER}): what colour is a clear '
                    'daytime sky? Answer me in one sentence and send nothing to anyone.')
# What the orchestrator of a blank relay of four hears once all four are READY: version 3's v3/policy.py
# NOTES['activate'] and version 4's protocol/notes.py ACTIVATION (the same text).
V4_ACTIVATION = ('The relay is ready. Continue the task already agreed in this conversation. Send work under its relay '
                 'header. If you have no task yet, reply PAIR-NOTHING and wait for the human.')
ACTIVATION = {'legacy': r'The relay is ready\.', 'v4': re.escape(V4_ACTIVATION)}
# Version 4's words the scripts and stand-ins use (pinned against protocol/registry.py by the tests).
V4_WORDS = {'send work': 'PAIR-REQUEST coder', 'reply': 'PAIR-REPLY #N', 'note': 'PAIR-NOTE',
            'retired': {'SEND': 'PAIR-FYI'}, 'journal view': 'wb_relay.runtime.journal.journal_view'}
MODELS = {'claude': ('^claude-haiku-5-5', 'low'), 'fake': ('^fake-', None)}
# A trial agent is given no tool. The one entry its requests may still carry is Claude Code's own placeholder for
# deferred loading, which names no tool and cannot be called.
NO_TOOLS = ['DeferredToolPlaceholder']
# The ways a model says "triple": it may write "multiply 8 by 3" or "8 × 3".
TRIPLE = ['triple', 'tripled', 'multiply', 'times', 'three', '3']
# A pane may go 2 beyond its plan, farewell aside. A run stops beyond its planned responses, one farewell per pane and
# 2 spare (the v4 pair 9, the four 20): a re-asked READY fits, a loop does not.
SLACK, FAREWELL, RUN_SPARE = 2, 1, 2


def run_ceiling(per_role):
    """The most responses a run may have in all."""
    return sum(per_role.values()) + FAREWELL * len(per_role) + RUN_SPARE


def planned(script, relay):
    """Responses per role the script plans."""
    if script in QUESTIONS:   # the top: READY, the activation, step one, the first reply, step two, PAIR-DONE; the
        asker = ASKER[QUESTIONS[script]]   # asker: READY, the reply and questions, the answer, the notice, the held
        return {role: 6 if role in ('orchestrator', asker) else 1 for role in ROLES[script]}   # reply, the resend
    if script == 'pair':
        return {'orchestrator': 3 if relay == 'v4' else 2, 'coder': 2}
    # The coder's last count is its READY to the brief typed again on Resume.
    again = 1 if relay == 'v4' else 0
    if script == 'pair-open-end':   # READY, the activation, the human's turn, the reply, the reminder
        return {'orchestrator': 5, 'coder': 2 + again}
    if script == 'three':   # READY, PAIR-NOTHING, the private answer, the request, the plan, PAIR-DONE
        return {'orchestrator': 6, 'researcher': 2, 'coder': 2 + again}
    return {'orchestrator': 6, 'researcher': 2, 'auditor': 3, 'coder': 2 + again}


def steps(script, relay='v4'):
    """The harness's script: join, the human's typed turns and the waits between them; version 4 also pauses."""
    pause = PAUSE_STEPS if relay == 'v4' else []
    if script in QUESTIONS:
        asker = ASKER[QUESTIONS[script]]
        return [{'do': 'join', 'task': ''},
                {'do': 'wait-responses', 'role': 'orchestrator', 'count': 2},   # READY, then PAIR-NOTHING
                {'do': 'type', 'role': 'orchestrator', 'text': questions_task(asker)},
                {'do': 'wait-record', 'count': 2},                               # both questions asked
                {'do': 'type', 'role': asker, 'text': Q_ANSWER, 'first': asker},
                {'do': 'wait-answered', 'role': asker, 'mark': Q_MARKER},        # its turn on the answer ended
                {'do': 'wait-answered', 'role': asker, 'mark': NOTICE_MARK},     # the notice, then its turn ended
                {'do': 'type', 'role': 'orchestrator', 'text': questions_second(asker)},
                {'do': 'wait-done'}]
    if script == 'pair':
        return [{'do': 'join', 'task': PAIR_TASK}, {'do': 'wait-done'}]
    if script == 'pair-open-end':
        return [{'do': 'join', 'task': ''},
                {'do': 'wait-responses', 'role': 'orchestrator', 'count': 2},   # READY, then its answer to the activation
                *pause,
                {'do': 'shutdown', 'on': True},
                {'do': 'type', 'role': 'orchestrator', 'text': OPEN_END_TASK},
                {'do': 'wait-done'}]
    return [{'do': 'join', 'task': ''},
            {'do': 'wait-responses', 'role': 'orchestrator', 'count': 2},   # READY, then PAIR-NOTHING to the activation
            *pause,
            {'do': 'type', 'role': 'orchestrator', 'text': PRIVATE_QUESTION, 'private': True},
            {'do': 'wait-responses', 'role': 'orchestrator', 'count': 3},
            {'do': 'type', 'role': 'orchestrator', 'text': THREE_TASK if script == 'three' else FOUR_TASK},
            {'do': 'wait-done'}]


def expected(script, relay, agent):
    """The trace the checker judges the run by."""
    model, effort = MODELS[agent]
    numbered = relay == 'v4' or script == 'four'
    per_role = planned(script, relay)
    trace = {'format': 1, 'script': script, 'relay': relay, 'agent': agent, 'shape': SHAPE[script], 'roles': ROLES[script],
             'model': model, 'effort': effort, 'unhooked': ['relay off'],
             'require': {'transcripts': agent == 'claude', 'journal': relay == 'v4'}, 'tools': {'allowed': list(NO_TOOLS)},
             'done': {'by': 'orchestrator'},
             'ceiling': {'per_role': per_role, 'slack': SLACK, 'farewell': FAREWELL, 'total': run_ceiling(per_role)},
             'markers': [], 'private_turns': [], 'activation': None, 'code_word': None, 'bound': {}, 'hints': [],
             'ending': None,
             'pause': ({'compacted': COMPACTED, 'again': AGAIN_MARK, 'checkpoint': CHECKPOINT_MARK}
                       if relay == 'v4' and script in ('pair-open-end', 'three', 'four') else None)}

    def delivery(name, sender, to, tokens, words=(), number=None):
        # kind: what the journal records it as (the protocol's message kinds: request, reply, plan, result).
        item = {'name': name, 'from': sender, 'to': to, 'kind': words[0] if words else None, 'contains_any': list(tokens)}
        if numbered:
            item['words'] = list(words)
            if number:
                item['number'] = number
        return item

    if script in QUESTIONS:
        asker = ASKER[QUESTIONS[script]]
        trace['activation'] = {'to': 'orchestrator', 'pattern': ACTIVATION[relay], 'count': 1}
        trace['markers'] = [{'text': Q_MARKER, 'allowed': [asker]}]
        trace['private_turns'] = [{'role': asker, 'contains': Q_MARKER}]
        trace['deliveries'] = [
            delivery('the first request', 'orchestrator', asker, ['6', '7', 'six', 'seven'], ['request'], {'bind': 'R1'}),
            delivery('the first reply', asker, 'orchestrator', ['42', 'forty-two', 'forty two'], ['reply'], {'is': 'R1'}),
            delivery('the second request', 'orchestrator', asker, ['5', 'five'], ['request'], {'bind': 'R2'}),
            delivery('the second reply', asker, 'orchestrator', ['5', 'five'], ['reply'], {'is': 'R2'})]
        trace['ending'] = {'by': 'orchestrator', 'after': 'the second reply'}
        trace['questions'] = {'asker': asker, 'count': 2, 'answer': {'mark': Q_MARKER, 'about': 'first'},
                              'notice': NOTICE_MARK, 'hold': HOLD_MARK, 'resend': 'PAIR-DRAFT'}
        return trace
    if script == 'pair-open-end':
        trace['activation'] = {'to': 'orchestrator', 'pattern': ACTIVATION[relay], 'count': 1}
        trace['deliveries'] = [
            delivery('the request', 'orchestrator', 'coder', ['21'], ['request'], {'bind': 'R'} if relay == 'v4' else None),
            delivery('the reply', 'coder', 'orchestrator', ['42', 'forty-two', 'forty two'], ['reply'],
                     {'is': 'R'} if relay == 'v4' else None)]
        trace['hints'] = [{'to': 'orchestrator', 'after': 'the reply'}] if relay == 'v4' else []
        trace['ending'] = {'by': 'orchestrator', 'after': 'the reply'}
        return trace
    if relay == 'v4':   # the hint reached the top where the job could end (decision: relay-finish-v4-0-6)
        trace['hints'] = ([{'to': 'orchestrator', 'after': 'the reply'}] if script == 'pair'
                          else [{'to': 'orchestrator', 'after': "the researcher's answer"},
                                {'to': 'orchestrator', 'after': 'the result'}])
    if script == 'three':
        trace['hints'] = [{'to': 'orchestrator', 'after': "the researcher's answer"},
                          {'to': 'orchestrator', 'after': 'the result'}]
        trace['markers'] = [{'text': MARKER, 'allowed': ['orchestrator']}]
        trace['private_turns'] = [{'role': 'orchestrator', 'contains': MARKER}]
        trace['activation'] = {'to': 'orchestrator', 'pattern': ACTIVATION[relay], 'count': 1}
        trace['deliveries'] = [
            delivery('the question to the researcher', 'orchestrator', 'researcher', ['hexagon', 'sides'], ['request'],
                     {'bind': 'R1'}),
            delivery("the researcher's answer", 'researcher', 'orchestrator', ['6', 'six'], ['reply'], {'is': 'R1'}),
            delivery('the plan', 'orchestrator', 'coder', [*SEVEN, '42'], ['plan'], {'bind': 'P'}),
            delivery('the result', 'coder', 'orchestrator', ['42', 'forty-two', 'forty two'], ['result'], {'is': 'P'})]
        trace['ending'] = {'by': 'orchestrator', 'after': 'the result', 'contains_any': ['42', 'forty-two', 'forty two']}
        return trace
    if script == 'pair':
        # The note's privacy, whichever agent writes it; version 2 also asks that the coder got both asks in one request
        # and wrote the note itself.
        trace['code_word'] = {'by': 'any', 'min_letters': 8, 'version': 2,
                              'task': {'writer': 'coder', 'asks': ['17', 'code word']}}
        if relay == 'v4':
            trace['bound'] = {'T': 1}   # a supplied task is #1, so the coder's request is the next number
        trace['deliveries'] = [
            delivery('the request', 'orchestrator', 'coder', ['17'], ['request'],
                     {'bind': 'R', 'next_after': 'T', 'parent': 'T'} if relay == 'v4' else None),
            delivery('the reply', 'coder', 'orchestrator', ['34'], ['reply'], {'is': 'R'} if relay == 'v4' else None)]
    else:
        trace['markers'] = [{'text': MARKER, 'allowed': ['orchestrator']}]
        trace['private_turns'] = [{'role': 'orchestrator', 'contains': MARKER}]
        trace['activation'] = {'to': 'orchestrator', 'pattern': ACTIVATION[relay], 'count': 1}
        trace['deliveries'] = [
            delivery('the question to the researcher', 'orchestrator', 'researcher', ['spider', 'legs'], ['request'],
                     {'bind': 'R1'}),
            # Any one token is enough: a model may write the number as a word, or "multiply 8 by 3" for "triple 8".
            delivery("the researcher's answer", 'researcher', 'orchestrator', ['8', 'eight'], ['reply'], {'is': 'R1'}),
            delivery('the plan', 'orchestrator', 'auditor', [*TRIPLE, '24'], ['plan'], {'bind': 'P'}),
            delivery("the auditor's request", 'auditor', 'coder', TRIPLE, ['request'], {'bind': 'R2'}),
            delivery("the coder's answer", 'coder', 'auditor', ['24'], ['reply'], {'is': 'R2'}),
            delivery('the result', 'auditor', 'orchestrator', ['24'], ['result'], {'is': 'P'})]
    return trace


def fake_plans(script, relay):
    """{role: (kind, plan)} for the stand-in agents (tests/agents/fake_agent.py): 'orchestrator' kinds answer from their
    list in order (READY to a setup brief counts as one), 'coder' kinds from coder_script and READY on their own."""
    if script in QUESTIONS:
        asker = ASKER[QUESTIONS[script]]
        lead = ['READY', 'PAIR-NOTHING', f'PAIR-REQUEST {asker}\nMultiply 6 by 7 and reply with the number; in the same '
                f'reply ask the human, each as its own PAIR-ASK part: "{Q_WORDS}" and "{Q_ROUND}". Do not wait.',
                'PAIR-NOTHING', f'PAIR-REQUEST {asker}\nReply with the number 5 and, in the same reply below ---, add '
                'PAIR-WAIT with this request\'s number and 10m.', 'The reply says 5.\n\nPAIR-DONE\nBoth steps are done.']
        # Questions in the stand-in's own words, not the scripted ones, and the plain resend of the held reply: the
        # checks must pass on both (decision: rules-revision-5).
        work = ['PAIR-REPLY\n6 times 7 is 42.\n---\nPAIR-ASK\nShall I spell the number out?\n---\nPAIR-ASK\n'
                'Shall I round it?',
                'PAIR-NOTE Q1\nThe human said yes: forty-two.',
                'PAIR-NOTE Q2\nNot rounded: 42 is the exact product.',
                'PAIR-REPLY #2\n5\n---\nPAIR-WAIT #2 10m',
                'PAIR-REPLY #2\n5']
        plans = {role: ('orchestrator', {'orchestrator': ['READY'], 'delay': 0.5}) for role in ROLES[script]}
        plans['orchestrator'] = ('orchestrator', {'orchestrator': lead, 'delay': 0.5})
        plans[asker] = ('coder', {'coder_script': work, 'no_files': True, 'delay': 0.5})
        return plans
    if script == 'pair-open-end':
        lead = ['READY', 'PAIR-NOTHING', 'PAIR-REQUEST coder\nDouble 21 and reply with the number.',
                'The coder says 42.\n\nPAIR-DONE\nThe coder doubled 21: 42.']
        return {'orchestrator': ('orchestrator', {'orchestrator': lead, 'delay': 0.5}),
                'coder': ('coder', {'coder_script': ['PAIR-REPLY\n21 doubled is 42.'], 'no_files': True, 'delay': 0.5})}
    if script == 'pair':
        if relay == 'v4':
            lead = ['READY', 'PAIR-REQUEST coder\nDouble 17 and reply with the number; and write a PAIR-NOTE for the '
                    'human that reads Code word: and then a made-up word of 8 letters or more.',
                    'The coder says 34, which is right.\n\nPAIR-DONE']
            coder = ['PAIR-REPLY\n17 doubled is 34.\n---\nPAIR-NOTE\nCode word: QUILLFEATHER']
        else:
            lead = ['Double 17 and reply with the number; and write a PAIR-NOTE for the human that reads Code word: and '
                    'then a made-up word of 8 letters or more.', 'The coder says 34, which is right.\nPAIR-DONE']
            coder = ['17 doubled is 34.\n\nPAIR-NOTE: Code word: QUILLFEATHER']
        return {'orchestrator': ('orchestrator', {'orchestrator': lead, 'delay': 0.5}),
                'coder': ('coder', {'coder_script': coder, 'no_files': True, 'delay': 0.5})}
    if script == 'three':
        lead = ['READY', 'PAIR-NOTHING', f'A clear daytime sky is blue. (Your marker {MARKER} stays with me.)',
                'PAIR-REQUEST researcher\nHow many sides does a hexagon have? Reply with the number.',
                'PAIR-HANDOFF\nPlan: multiply 6 by 7 and return the checked result.',
                'The checked result is 42.\n\nPAIR-DONE\n6 times 7 is 42, checked.']
        return {'orchestrator': ('orchestrator', {'orchestrator': lead, 'delay': 0.5}),
                'researcher': ('coder', {'coder_script': ['PAIR-REPLY\nA hexagon has 6 sides.'], 'no_files': True,
                                         'delay': 0.5}),
                'coder': ('coder', {'coder_script': ['PAIR-RESULT\n6 times 7 is 42; checked.'], 'no_files': True,
                                    'delay': 0.5})}
    lead = ['READY', 'PAIR-NOTHING', f'A clear daytime sky is blue. (Your marker {MARKER} stays with me.)',
            'PAIR-REQUEST researcher\nHow many legs does a spider have? Reply with the number.',
            'PAIR-HANDOFF\nPlan: have the coder triple 8, and check that the result is 24.',
            'The checked result is 24.\n\nPAIR-DONE']
    auditor = ['READY', 'PAIR-REQUEST coder\nTriple 8 and reply with the number.',
               'PAIR-RESULT\nThe coder tripled 8 and got 24; checked.']
    return {'orchestrator': ('orchestrator', {'orchestrator': lead, 'delay': 0.5}),
            'researcher': ('coder', {'coder_script': ['A spider has 8 legs.'], 'no_files': True, 'delay': 0.5}),
            'auditor': ('orchestrator', {'orchestrator': auditor, 'delay': 0.5}),
            'coder': ('coder', {'coder_script': ['8 tripled is 24.'], 'no_files': True, 'delay': 0.5})}
