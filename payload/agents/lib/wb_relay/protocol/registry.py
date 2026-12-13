"""Every word of the relay, once: its spelling, what follows it, who may use it, what it does, and examples that are
legal and illegal. The grammar reads words from here, the policy dispatches on `effect`, and the briefs, footers and
reference files are written from here, so a word cannot exist in one place and not another.

Examples use placeholders filled per role and topology: {partner} {lead} {child} {holder} (the plan holder) {self}
{stranger} (a member the role has no link to), {number} (a work item in the example's situation) and {draft}. A situation says what must hold for
the example: 'any', 'holds' (the role holds {number} from its lead), 'issued' (it gave {number} to a child), 'plan'
(it holds plan {number}), 'drafts' (it has the held draft {draft}), 'top', 'planner', 'not-top', 'not-planner',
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


WORDS = {w.name: w for w in (
    Word('REQUEST', 'receiver', 'any', 'request', 'required', True,
         'work or an answer you need from {partner}; it opens a numbered request that {partner} answers. Where the work '
         'takes long, the shortest time it takes goes after the receiver, for example 40m.',
         (('any', 'PAIR-REQUEST {partner}\nCheck the sizes of the two input files.'),
          # A long job is handed down: only a role with someone below it sees the timed example.
          ('leads', 'PAIR-REQUEST {child} 40m\nRun the full import and report the counts.')),
         (('any', 'PAIR-REQUEST {partner}', 'empty-part'), ('any', 'PAIR-REQUEST Agent 99\nCheck it.', 'unknown-receiver'),
          ('any', 'PAIR-REQUEST {self}\nCheck it.', 'that-is-you'), ('any', 'PAIR-REQUEST {stranger}\nCheck it.', 'no-link'))),
    Word('REPLY', 'number?', 'any', 'reply', 'required', True,
         'the answer to request {number} you hold; it closes the request and reaches whoever asked.',
         (('holds', 'PAIR-REPLY #{number}\nDone: the file is there and holds 40 rows.'),),
         (('any', 'PAIR-REPLY #999\nDone.', 'reply-target'), ('holds', 'PAIR-REPLY #{number}', 'empty-part'))),
    Word('FYI', 'receiver', 'any', 'fyi', 'required', True,
         'information for {partner}; nothing opens or closes. With a number it is progress on, or a correction to, '
         'that item: PAIR-FYI {partner} #41.',
         (('any', 'PAIR-FYI {partner}\nThe disk has plenty of room.'), ('holds', 'PAIR-FYI {lead} #{number}\nHalf done.'),
          ('issued', 'PAIR-FYI {child} #{number}\nUse the December data instead.')),
         (('any', 'PAIR-FYI {partner} #999\nHalf done.', 'fyi-target'), ('any', 'PAIR-FYI {partner}', 'empty-part'))),
    Word('NOW', 'receiver', 'any', 'fyi', 'required', True,
         'an FYI {partner} should read at once: typed into the relay work it is doing when the relay can be sure of '
         'that turn, otherwise first in its next message.',
         (('any', 'PAIR-NOW {partner}\nStop the import: the source folder is wrong.'),),
         (('any', 'PAIR-NOW {partner}', 'empty-part'),)),
    Word('ACCEPT', 'number', 'any', 'accept', 'required', False,
         'work you asked for arrived without PAIR-REPLY and you checked it; one line under it says what you checked. '
         'It closes the request.',
         (('issued', 'PAIR-ACCEPT #{number}\nChecked: the file is there.'),),
         (('issued', 'PAIR-ACCEPT #{number}', 'empty-part'), ('any', 'PAIR-ACCEPT #999\nChecked.', 'accept-target'))),
    Word('CANCEL', 'number', 'any', 'cancel', 'optional', False,
         'withdraw a request you made. Only that request is withdrawn; its holder is told if it already has it.',
         (('issued', 'PAIR-CANCEL #{number}'),),
         (('any', 'PAIR-CANCEL #999', 'cancel-target'),)),
    Word('NOTHING', '', 'any', 'nothing', 'none', False,
         'this turn is for nobody: there is nothing to send.',
         (('any', 'PAIR-NOTHING'),),
         (('any', 'PAIR-NOTHING\nnothing more from me', 'nothing-with-text'),
          ('any', 'PAIR-NOTHING\n---\nPAIR-NOTE\nAll is well.', 'nothing-with-parts'))),
    Word('NOTE', '', 'any', 'note', 'required', False,
         'something the human should read later; no agent gets it.',
         (('any', 'PAIR-NOTE\nI chose the December data.'), ('any', 'PAIR-NOTE: I chose the December data.')),
         (('any', 'PAIR-NOTE', 'empty-part'),)),
    Word('ASK', '', 'any', 'ask', 'required', False,
         'a real question for the human, with a question mark; you carry on meanwhile.',
         (('any', 'PAIR-ASK\nShould archived rows count as well?'),),
         (('any', 'PAIR-ASK', 'empty-part'),)),
    Word('STUCK', '', 'top', 'stuck', 'required', False,
         'the job cannot go on without the human; say what is pending. The relay waits for the answer; if the PC is set '
         'to shut down and no answer comes in time, the relay tells you once what you can do then.',
         (('top', 'PAIR-STUCK\nThe access key is missing; nothing can go on without it.'),),
         (('not-top', 'PAIR-STUCK\nI cannot go on.', 'not-your-word'), ('top', 'PAIR-STUCK', 'empty-part'))),
    Word('WAIT', 'wait', 'any', 'wait', 'optional', False,
         'a job you started yourself is still running: give the item and the time the job needs, PAIR-WAIT #41 40m. '
         'Never use it to wait for another agent; a message for you still arrives at once.',
         (('holds', 'PAIR-WAIT #{number} 40m\nThe import is running.'), ('any', 'PAIR-WAIT 20m\nMy own build is running.')),
         (('holds', 'PAIR-WAIT #999 20m', 'wait-target'),)),
    Word('DONE', '', 'top', 'done', 'optional', False,
         'the whole job is finished and checked; the relay stops.',
         (('top', 'PAIR-DONE\nAll of it is checked.'),),
         (('not-top', 'PAIR-DONE', 'not-your-word'),)),
    Word('HANDOFF', '', 'planner', 'handoff', 'required', True,
         'a plan for the {holder}: it holds the plan, gives the steps out and returns the checked result.',
         (('planner', 'PAIR-HANDOFF\nPlan: build the loader, then check it on the sample.'),),
         (('not-planner', 'PAIR-HANDOFF\nPlan: build the loader.', 'not-your-word'), ('planner', 'PAIR-HANDOFF', 'empty-part'))),
    Word('RESULT', 'number?', 'plan_holder', 'result', 'required', True,
         'the checked result of plan {number}; it closes the plan once nothing below it is open.',
         (('plan', 'PAIR-RESULT #{number}\nChecked: every step is in.'),),
         (('not-plan-holder', 'PAIR-RESULT\nDone.', 'not-your-word'), ('plan', 'PAIR-RESULT #999\nDone.', 'result-target'))),
    Word('DRAFT', 'drafts', 'any', 'draft', 'none', False,
         'a reply the relay held: put PAIR-DRAFT {draft} on the first line of the fixed reply, or PAIR-DRAFT {draft} drop '
         'to give it up. The fixed reply to the relay\'s note about a draft resends it too; any other reply leaves it '
         'held.',
         (('drafts', 'PAIR-DRAFT {draft} drop'),),
         (('any', 'PAIR-DRAFT D999 drop', 'draft-target'),)),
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
    'header-inside-part': 'Put a line holding only --- above every header but the first.',
    'missing-receiver': 'Name the receiver on the same line as the word.',
    'two-receivers': 'One part goes to one receiver: write a part for each.',
    'unknown-receiver': 'Name the receiver by its role or its pane name.',
    'no-such-role': 'This relay has no such role.',
    'that-is-you': 'That is you: name another agent.',
    'no-link': 'You have no link to that agent: send it to the one who passes it on.',
    'not-your-word': 'That word is not yours.',
    'empty-part': 'Put the text under the header.',
    'nothing-with-text': 'PAIR-NOTHING takes no text: put a remark above it, or send the text under its header.',
    'nothing-with-parts': 'Use PAIR-NOTHING alone, or leave it out and send the parts.',
    'reply-target': 'Name a request you hold: PAIR-REPLY #number.',
    'fyi-target': 'Name an item you hold from that agent, or gave it, or leave the number out.',
    'accept-target': 'Name an open request you asked for, or one below you, with nothing open under it.',
    'cancel-target': 'Name a request you made that is still open.',
    'result-target': 'Name the plan you hold.',
    'result-with-request': 'Send the request first, and the result once that work is back.',
    'plan-open-work': 'Accept, answer or cancel the open work below the plan first.',
    'done-with-work': 'PAIR-DONE ends the relay: it cannot come with new work.',
    'wait-target': 'Name an item you hold, or leave the number out for a job of your own.',
    'draft-target': 'Name a draft of yours the relay still holds.',
}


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
