"""The two trial scripts: what the human types and when, what the stand-in agents answer in a rehearsal, and the trace
the checker expects, written before the run.

  pair  started with the task; 5 responses on version 4 (2 READY, the request, the reply with its note, DONE),
        4 on the legacy pair (its orchestrator gets the task with its brief and sends no READY)
  four  started blank; 13 responses: 4 READY, PAIR-NOTHING to the one activation, one private answer to a question
        carrying MAGNOLIA-5521, then seven work turns (request, 8 back, PAIR-HANDOFF, the auditor's request, 24 back,
        PAIR-RESULT, PAIR-DONE)

The relay is 'legacy' (a pair with no protocol, four agents on version 3) or 'v4'. Version 4's words, as its protocol
defines them (wb_relay/protocol/notes.py and registry.py; tests/qualification/test_check.py pins these values against
that text): the activation note V4_ACTIVATION; a pair's orchestrator sends work under PAIR-REQUEST coder; the coder
answers PAIR-REPLY #N, and plain text answers the request that started its turn; notes go under PAIR-NOTE; PAIR-SEND is
retired and points to PAIR-FYI; the journal's reader is journal_view() in wb_relay.runtime.journal.
"""
from __future__ import annotations

import re

ROLES = {'pair': ['orchestrator', 'coder'], 'four': ['orchestrator', 'researcher', 'auditor', 'coder']}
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
# 2 spare (the v4 pair 9, the four 19): a re-asked READY fits, a loop does not.
SLACK, FAREWELL, RUN_SPARE = 2, 1, 2


def run_ceiling(per_role):
    """The most responses a run may have in all."""
    return sum(per_role.values()) + FAREWELL * len(per_role) + RUN_SPARE


def planned(script, relay):
    """Responses per role the script plans."""
    if script == 'pair':
        return {'orchestrator': 3 if relay == 'v4' else 2, 'coder': 2}
    return {'orchestrator': 6, 'researcher': 2, 'auditor': 3, 'coder': 2}


def steps(script):
    """The harness's script: join, the human's typed turns and the waits between them."""
    if script == 'pair':
        return [{'do': 'join', 'task': PAIR_TASK}, {'do': 'wait-done'}]
    return [{'do': 'join', 'task': ''},
            {'do': 'wait-responses', 'role': 'orchestrator', 'count': 2},   # READY, then PAIR-NOTHING to the activation
            {'do': 'type', 'role': 'orchestrator', 'text': PRIVATE_QUESTION, 'private': True},
            {'do': 'wait-responses', 'role': 'orchestrator', 'count': 3},
            {'do': 'type', 'role': 'orchestrator', 'text': FOUR_TASK},
            {'do': 'wait-done'}]


def expected(script, relay, agent):
    """The trace the checker judges the run by."""
    model, effort = MODELS[agent]
    numbered = relay == 'v4' or script == 'four'
    per_role = planned(script, relay)
    trace = {'format': 1, 'script': script, 'relay': relay, 'agent': agent, 'shape': script, 'roles': ROLES[script],
             'model': model, 'effort': effort, 'unhooked': ['relay off'],
             'require': {'transcripts': agent == 'claude', 'journal': relay == 'v4'}, 'tools': {'allowed': list(NO_TOOLS)},
             'done': {'by': 'orchestrator'},
             'ceiling': {'per_role': per_role, 'slack': SLACK, 'farewell': FAREWELL, 'total': run_ceiling(per_role)},
             'markers': [], 'private_turns': [], 'activation': None, 'code_word': None, 'bound': {}}

    def delivery(name, sender, to, tokens, words=(), number=None):
        # kind: what the journal records it as (the protocol's message kinds: request, reply, plan, result).
        item = {'name': name, 'from': sender, 'to': to, 'kind': words[0] if words else None, 'contains_any': list(tokens)}
        if numbered:
            item['words'] = list(words)
            if number:
                item['number'] = number
        return item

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
