"""Every word of the relay, once: its spelling, what follows it, who may use it, what it does, and examples that are
legal and illegal. The grammar reads words from here, the policy dispatches on `effect`, and the briefs, footers and
reference files are written from here, so a word cannot exist in one place and not another.

Examples use placeholders filled per role and topology: {partner} {lead} {child} {holder} (the plan holder) {self}
{stranger} (a member the role has no link to), {number} (a work item in the example's situation) and {draft}. A situation says what must hold for
the example: 'any', 'holds' (the role holds {number} from its lead), 'issued' (it gave {number} to a child), 'plan'
(it holds plan {number}), 'drafts' (it has the held draft {draft}), 'loose' (its held draft {draft} is text with no
header, which only a role that leads someone can have), 'top-drafts' (the top, with the held draft {draft} and nothing else
open), 'top', 'planner', 'not-top', 'not-planner',
'not-plan-holder', 'leads' (it has someone below it, to give work to), 'human' (typed by the human, not written by an
agent)."""
from dataclasses import dataclass


@dataclass(frozen=True)
class Word:
    name: str
    takes: str        # what follows the word: 'receiver', 'number', 'number?', 'wait', 'drafts' or '' (nothing)
    who: str          # 'any', 'top', 'planner', 'plan_holder', 'human'
    effect: str       # the handler that carries it out
    body: str         # 'required', 'optional' or 'none'
    sends: bool       # it carries text to another agent
    summary: str      # one line for the reference file: when to use it
    legal: tuple      # (situation, text)
    illegal: tuple    # (situation, text, fault code)
    # When an item stays open or closes, beside the word, for the roles it concerns: (who, text), who as in
    # ROLE_NOTES (decision: relay-texts-v4-0-4).
    more: tuple = ()


WORDS = {w.name: w for w in (
    Word('REQUEST', 'receiver', 'any', 'request', 'required', True,
         'work or an answer you need from {partners}; it opens a numbered request that its receiver answers. Where the '
         'work takes long, the shortest time it takes goes after the receiver, for example 40m.',
         (('any', 'PAIR-REQUEST {partner}\nCheck the sizes of the two input files.'),
          # A long job is handed down: only a role with someone below it sees the timed example. Its first child can
          # be a researcher, so the job is one to weigh as well as to run (decision: relay-sizes-and-purpose).
          ('leads', 'PAIR-REQUEST {child} 40m\nCompare both imports on the full data and report the counts.')),
         (('any', 'PAIR-REQUEST {partner}', 'empty-part'), ('any', 'PAIR-REQUEST Agent 99\nCheck it.', 'unknown-receiver'),
          ('any', 'PAIR-REQUEST {self}\nCheck it.', 'that-is-you'), ('any', 'PAIR-REQUEST {stranger}\nCheck it.', 'no-link'))),
    Word('REPLY', 'number?', 'any', 'reply', 'required', True,
         'the answer to request #{number} you hold; it closes the request and reaches whoever asked. Send the checked '
         'answer when the request is finished. If your own job for #{number} is still running, use PAIR-WAIT '
         '#{number} 40m instead, with the time it needs.',
         (('holds', 'PAIR-REPLY #{number}\nDone: the file is there and holds 40 rows.'),),
         (('any', 'PAIR-REPLY #999\nDone.', 'reply-target'), ('holds', 'PAIR-REPLY #{number}', 'empty-part')),
         (('any', 'A request you hold stays open while a request you gave out under it is open: your reply is then '
                  'an update.'),
          ('any', 'A reply on a closed request is a late report.'),
          ('plan_holder', 'A reply on a plan is an update; close the plan with PAIR-RESULT.'))),
    Word('FYI', 'receiver', 'any', 'fyi', 'required', True,
         'information for {partners}; nothing opens or closes. With a number it is progress on, or a correction to, '
         'that item: PAIR-FYI {partner} #41. Use the number of an item between you and the receiver, or leave it out '
         'for general information. Need separate work or an answer back? Use PAIR-REQUEST. For a correction to an '
         'open item, use its number.',
         (('any', 'PAIR-FYI {partner}\nThe disk has plenty of room.'),
          ('holds', 'PAIR-FYI {lead} #{number}\nThe input changed. The old count no longer applies.'),
          ('issued', 'PAIR-FYI {child} #{number}\nUse the December data instead.')),
         (('any', 'PAIR-FYI {partner} #999\nThe input changed. The old count no longer applies.', 'fyi-target'),
          ('any', 'PAIR-FYI {partner}', 'empty-part')),
         # Work that needs an answer back stays visible as a request; a plan is corrected on its own number
         # (decision: relay-sizes-and-purpose).
         (('planner', 'Give the whole plan with PAIR-HANDOFF. While it is open, send corrections on its number. A '
                      'confirmed replacement withdraws its open steps.'),)),
    Word('NOW', 'receiver', 'any', 'fyi', 'required', True,
         'an FYI its receiver should read at once: typed into the relay work it is doing when the relay can be sure of '
         'that turn, otherwise first in its next message.',
         (('any', 'PAIR-NOW {partner}\nStop the import: the source folder is wrong.'),),
         (('any', 'PAIR-NOW {partner}', 'empty-part'),)),
    Word('ACCEPT', 'number', 'any', 'accept', 'required', False,
         'work you asked for arrived without PAIR-REPLY and you checked it; one line under it says what you checked. '
         'It closes the request.',
         (('issued', 'PAIR-ACCEPT #{number}\nChecked: the file is there.'),),
         (('issued', 'PAIR-ACCEPT #{number}', 'empty-part'), ('any', 'PAIR-ACCEPT #999\nChecked.', 'accept-target')),
         (('any', 'You can accept an open request you issued once nothing below it is open.'),
          ('above', 'You can also accept one between two agents below you.'))),
    Word('CANCEL', 'number', 'any', 'cancel', 'optional', False,
         'withdraw a request you made. Only that request is withdrawn; its holder is told if it already has it.',
         (('issued', 'PAIR-CANCEL #{number}'),),
         (('any', 'PAIR-CANCEL #999', 'cancel-target'),),
         (('any', 'Requests given out under it stay open.'),
          ('planner', 'A plan you handed off can be withdrawn this way too; a new PAIR-HANDOFF instead replaces it and '
                      'drops its steps still waiting.'))),
    Word('NOTHING', '', 'any', 'nothing', 'none', False,
         'this turn is for nobody: there is nothing to send.',
         (('any', 'PAIR-NOTHING'),),
         (('any', 'PAIR-NOTHING\nnothing more from me', 'nothing-with-text'),
          ('any', 'PAIR-NOTHING\n---\nPAIR-NOTE\nAll is well.', 'nothing-with-parts'))),
    Word('NOTE', '', 'any', 'note', 'required', False,
         'a note for the human, including in a turn they started while the relay is running. No agent gets it. '
         'To settle your own open question, put PAIR-NOTE '
         'and its number alone on a line, like PAIR-NOTE Q2, with a short reason below: your choice, or what you left '
         'pending. Only the asker settles its question, and only while it is open.',
         (('any', 'PAIR-NOTE\nI chose the December data.'), ('any', 'PAIR-NOTE: I chose the December data.')),
         (('any', 'PAIR-NOTE', 'empty-part'), ('any', 'PAIR-NOTE Q 2\nI chose the December data.', 'settle-header'))),
    Word('ASK', '', 'any', 'ask', 'required', False,
         'a real question for the human, with a question mark; you carry on meanwhile. It gets a number (Q2). '
         'Without an answer it times out after 10 minutes of running time, and you hear it once.',
         (('any', 'PAIR-ASK\nShould archived rows count as well?'),),
         (('any', 'PAIR-ASK', 'empty-part'),)),
    Word('STUCK', '', 'top', 'stuck', 'required', False,
         'the job cannot go on without the human; say what is pending. The relay waits for the answer; if the PC is set '
         'to shut down and no answer comes in time, the relay tells you once what you can do then.',
         (('top', 'PAIR-STUCK\nThe access key is missing; nothing can go on without it.'),),
         (('not-top', 'PAIR-STUCK\nI cannot go on.', 'not-your-word'), ('top', 'PAIR-STUCK', 'empty-part'))),
    Word('WAIT', 'wait', 'any', 'wait', 'optional', False,
         'a job you started yourself is still running: give the item and a duration, PAIR-WAIT #41 40m, '
         'or a local clock time within four hours, PAIR-WAIT #41 16:20. A time missed by up to ten minutes '
         'gets a one-minute wait. '
         'A wait by itself sends no progress message. It leaves the item you hold open and sets your next check. New '
         'mail can arrive sooner. A wait lasts 1 to 240 minutes. Without a time, the relay uses the item estimate or 30 minutes. Waiting for '
         'another agent needs no timer: end your turn once your request is sent; its answer arrives at once.',
         (('holds', 'PAIR-WAIT #{number} 40m\nThe import is running.'), ('any', 'PAIR-WAIT 20m\nMy own build is running.')),
         (('holds', 'PAIR-WAIT #999 20m', 'wait-target'),)),
    Word('DONE', '', 'top', 'done', 'optional', False,
         'the whole job is finished and checked; the relay stops.',
         (('top', 'PAIR-DONE\nAll of it is checked.'),
          # A draft of the top's own that is obsolete is dropped and the relay ended in one reply (relay-finish-v4-0-6).
          ('top-drafts', 'PAIR-DRAFT {draft} drop\n---\nPAIR-DONE\nAll of it is checked.')),
         (('not-top', 'PAIR-DONE', 'not-your-word'),),
         (('any', 'Beside it a reply may drop your own drafts, accept, cancel and note: those are applied first, and '
                  'the ending is judged after them. When the relay lists work still open, resolve it, or repeat '
                  'PAIR-DONE to end with it unfinished. If the list says the ending waits, nothing you send gives that '
                  'up: you hear once when it clears.'),)),
    Word('HANDOFF', '', 'planner', 'handoff', 'required', True,
         'a plan for the {holder}: it holds the plan, {steps} and returns the checked result.',
         (('planner', 'PAIR-HANDOFF\nPlan: build the loader, then check it on the sample.'),),
         (('not-planner', 'PAIR-HANDOFF\nPlan: build the loader.', 'not-your-word'), ('planner', 'PAIR-HANDOFF', 'empty-part')),
         (('any', 'A second plan while one is open needs your confirmation before it replaces it.'),)),
    Word('RESULT', 'number?', 'plan_holder', 'result', 'required', True,
         'the checked result of plan #{number}; it closes the plan once nothing below it is open.',
         (('plan', 'PAIR-RESULT #{number}\nChecked: every step is in.'),),
         (('not-plan-holder', 'PAIR-RESULT\nDone.', 'not-your-word'), ('plan', 'PAIR-RESULT #999\nDone.', 'result-target'))),
    Word('DRAFT', 'drafts', 'any', 'draft', 'none', False,
         'a reply the relay held. To resend it, put PAIR-DRAFT {draft} alone on the first line, then a line holding '
         'only ---, then the complete corrected reply. PAIR-DRAFT {draft} drop on a line of its own gives it up. An ID alone cannot '
         'mark a draft resent.',
         (('drafts', 'PAIR-DRAFT {draft}\n---\nPAIR-FYI {partner}\nThe disk has plenty of room.'),
          ('drafts', 'PAIR-DRAFT {draft} drop'),
          # A hub's text with no header is sent as it was under a bare header (requests._fill_loose_drafts).
          ('loose', 'PAIR-DRAFT {draft}\n---\nPAIR-REQUEST {child}')),
         (('any', 'PAIR-DRAFT D999 drop', 'draft-target'), ('drafts', 'PAIR-DRAFT {draft}', 'draft-empty'),
          ('drafts', 'PAIR-DRAFT {draft} PAIR-FYI {partner}', 'draft-line'))),
    Word('PAUSE', '', 'human', 'pause', 'optional', False,
         'typed by the human into any pane: the work pauses after what is running, and each busy agent writes a '
         'checkpoint.',
         (('human', 'PAIR-PAUSE the disk is nearly full'),),
         (('any', 'PAIR-PAUSE\nLet us stop.', 'not-your-word'),)),
)}
# Words of earlier relays: refused, with the word to use instead.
RETIRED = {'SEND': 'PAIR-FYI {partner}', 'TO': 'PAIR-REQUEST or PAIR-FYI with the receiver',
           'BLOCKED': 'PAIR-REQUEST {lead}', 'CONSULT': 'PAIR-REQUEST {partner}'}
SENDING = tuple(name for name, word in WORDS.items() if word.sends)
DISPLAY = ('REQUEST', 'REPLY', 'FYI', 'NOW', 'ACCEPT', 'CANCEL', 'NOTHING', 'NOTE', 'ASK', 'STUCK', 'WAIT', 'DONE',
           'HANDOFF', 'RESULT', 'DRAFT')

# Every way a reply can be held, and what fixes it. The repair note gives the author the line and this sentence.
FAULTS = {
    'unknown-word': 'There is no such word; your words are listed in your reference file.',
    'retired-word': 'That word is retired.',
    'header-inside-part': 'For a new part, put --- alone above its header. For prose, put the control word in backticks.',
    'missing-receiver': 'Name the receiver on the same line as the word.',
    'two-receivers': 'One part goes to one receiver: write a part for each.',
    'unknown-receiver': 'Name the receiver by its role or its pane name.',
    'no-such-role': 'This relay has no such role.',
    'that-is-you': 'That is you: name another agent.',
    'no-link': 'You have no link to that agent: send it to the one who passes it on.',
    'not-your-word': 'That word is not yours.',
    'empty-part': 'Put the text under the header.',
    'nothing-with-text': ('To send nothing, write only PAIR-NOTHING. Leave no text above or below it. For a progress '
                          'report, use PAIR-FYI with the receiver and item number.'),
    'nothing-with-parts': 'Use PAIR-NOTHING alone, or leave it out and send the parts.',
    'reply-target': 'Name a request you hold: PAIR-REPLY #number.',
    'fyi-target': 'Name an item you hold from that agent, or gave it, or leave the number out.',
    'accept-target': 'Name an open request you asked for, or one below you, with nothing open under it.',
    'cancel-target': 'Name an open item you issued.',
    'result-target': 'Name the plan you hold.',
    'result-with-request': 'Send the request first, and the result once that work is back.',
    'plan-open-work': 'Accept, answer or cancel the open work below the plan first.',
    'done-with-work': 'PAIR-DONE ends the relay: it cannot come with new work.',
    'wait-time': 'Give a length or a local clock time within four hours.',
    'wait-target': 'Name an item you hold, or leave the number out for a job of your own.',
    'draft-target': 'Name a draft of yours the relay still holds.',
    'draft-with-text': 'Keep the draft ID on its own line. Put --- and the corrected header on the next two lines.',
    'draft-line': 'Keep the draft ID on its own line. Put --- and the corrected header on the next two lines.',
    'draft-empty': 'Put --- and the corrected reply under the draft ID, or give the draft up with drop.',
    'done-alone': 'Beside PAIR-DONE a reply may hold only draft drops, PAIR-ACCEPT, PAIR-CANCEL and PAIR-NOTE.',
    'one-action': 'Act on each item and draft once in a reply.',
    'repair-number': 'Name the item the corrected answer is for, or drop the draft.',
    # Revision 4 (questions.py; decision: rules-revision-4).
    'settle-header': 'To settle your question, put PAIR-NOTE Q1 alone on its line, with its number, and the reason below.',
    'settle-target': 'Settle only your own question, while it is open or timed out; a blocking one waits for the human.',
    'settle-twice': 'Settle each question once in a reply.',
    # Revision 6 (receipt.py, grammar.py; decision: rules-revision-6).
    'not-received': 'That work had not reached you.',
    'ask-line': 'Put PAIR-ASK alone on its line and the question under it.',
    # Revision 7 (grammar.unreadable, answers.wrong_name; decision: rules-revision-7).
    'header-rest': 'Put the header alone on its line, with the text under it.',
    'wrong-name': 'Send that header without a name.',
}


# Who a word's closing note is for: any role that has the word, the planner, the plan holder, a role that leads
# someone, a role with someone two steps below it.
ROLE_NOTES = {'any': lambda topo, role: True, 'planner': lambda topo, role: role == topo.planner,
              'plan_holder': lambda topo, role: role == topo.plan_holder,
              'leads': lambda topo, role: bool(topo.children(role)),
              'above': lambda topo, role: any(topo.children(child) for child in topo.children(role))}


def word(name):
    return WORDS.get(name)


def usable(topology, role):
    """The words this role may write, in display order."""
    return [WORDS[name] for name in DISPLAY if topology.may_use(role, WORDS[name].who)]


def hint(topology, role, name):
    """Why a word is not the role's, and what to write instead."""
    found = WORDS[name]
    if found.who == 'human':
        return 'PAIR-PAUSE is for the human to type'
    if found.who in ('planner', 'plan_holder') and not topology.planner:
        lead_work = topology.children(role)
        return (f'a relay of {topology.count_word} has no plans: give work with PAIR-REQUEST {lead_work[0]}' if lead_work
                else 'a relay of {0} has no plans: report with PAIR-REPLY'.format(topology.count_word))
    owner = {'top': topology.top, 'planner': topology.planner, 'plan_holder': topology.plan_holder}[found.who]
    instead = {'DONE': 'report with PAIR-REPLY', 'STUCK': f'ask with PAIR-REQUEST {topology.lead(role) or "the human"}',
               'HANDOFF': 'give work with PAIR-REQUEST', 'RESULT': 'answer with PAIR-REPLY'}[name]
    return f"PAIR-{name} is the {owner}'s word; {instead}"
