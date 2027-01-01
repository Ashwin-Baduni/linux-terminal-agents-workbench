#!/usr/bin/env python3
"""Write docs/relay-texts.md: every text the relay types into an agent's chat, word for word, for two, three and four
agents.

The texts come from relays of the pair and the four run through the real runtime (docs/views/deck_v4.py: the relay
process's Relay with Route4 and its journal, a tmux stand-in that records what is typed, a clock that moves only when
told), the same runs the views deck shows; the line added to what the human types comes from the protocol itself
(wb_relay.protocol Relay.human_line). The runs need a staged home: outside one, this script stages one and runs again
inside it (tests/support.py), as the suites do.

So this page cannot drift from the code without tests/relay/conformance/test_texts_doc.py failing.

  python3 scripts/build-relay-texts-doc.py           # write the page
  python3 scripts/build-relay-texts-doc.py --check   # exit 1 when the page differs from what the code renders"""
import re
import sys
import tempfile
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
PAGE = REPO / 'docs/relay-texts.md'
ROLES = ('orchestrator', 'researcher', 'auditor', 'coder')
for folder in (REPO / 'tests', REPO / 'docs/views'):
    if str(folder) not in sys.path:
        sys.path.insert(0, str(folder))
import deck_v4  # noqa: E402  the version 4 runs, shared with the views deck


def block(text):
    fence = '`' * max(4, 1 + max((len(run) for run in text.split() if set(run) == {'`'}), default=0))
    return f'{fence}text\n{text}\n{fence}\n'


def folded(summary, text):
    words = len(text.split())
    return f'<details>\n<summary>{summary} ({words} words)</summary>\n\n{block(text)}\n</details>\n'


# --- the runs --------------------------------------------------------------------------------------------------------

def v4_model():
    """The runs (deck_v4.runs) in this staged home, and the protocol's line for what the human types, per shape and
    role."""
    import support
    support.home()   # outside a staged home: stage one, run this script in it, and exit with its result
    with tempfile.TemporaryDirectory(prefix='relay-texts-') as scratch:
        runs = deck_v4.runs(REPO, scratch)
    from wb_relay.protocol import Relay
    human = {shape: {role: Relay(shape).human_line(role) for role in Relay(shape).topo.order}
             for shape in ('pair', 'three', 'four')}
    return runs, human


def pastes(log, role=None, mark=''):
    return [e['text'] for e in log if e['kind'] == 'paste' and (role is None or e['to'] == role) and mark in e['text']]


def kinds(log):
    """[(what the message is, its receiver, the whole delivery)] for the first delivery of each kind after the briefs."""
    found, seen, started = [], set(), False
    for e in log:
        if e['kind'] != 'paste':
            continue
        started = started or '· the task #' in e['text']
        head = e['text'].split('\n', 1)[0]
        if not started or 'relay off]' in head or '\n[relay → ' not in e['text']:
            continue
        what = re.sub(r'#\d+', '#n', head.split(' · ', 3)[-1].rstrip(']') if head.count(' · ') >= 2 else head)
        if what not in seen:
            seen.add(what)
            found.append((what, e['to'], e['text']))
    return found


def three_brief(role):
    """The relay of three's brief for a joined member, rendered by the protocol with the sample values the reference
    files use (decision: relay-of-three)."""
    from wb_relay.protocol import controls, topology
    topo = topology.get('three')
    members = {r: f'Agent {i}' for i, r in enumerate(topo.order, 1)}
    return controls.brief(topo, role, members, '~/projects/example-project', '~/.local/bin/agent-pair status',
                          '~/ai-memory/relay-controls/v4/three')


def v4_section(runs, human):
    pair, four = runs['pair']['log'], runs['four']['log']
    out = ['\n## Version 4, every shape\n\n',
           'A saved relay keeps the rules it started with. Every shape runs one engine with one set of words; the '
           'texts below were typed by the real runtime in two sample runs, a pair and four agents (the replies in them '
           'are samples), and the three\'s briefs are rendered from the protocol with the same sample values. Their tasks: "' + deck_v4.PAIR_TASK + '" and "' + deck_v4.FOUR_TASK + '"\n\n',
           'The two sample runs keep their original rules. From revision 10 a wake for an item names its '
           'number, a queued update says if the item has since closed, and an unreadable wait time is held with '
           'a length to send. The lines for a turn the human starts use the current rules.\n\n',
           '### At the start\n\n',
           'An agent already running when it is paired gets its whole brief typed into its chat, under its relay token. '
           'An agent the relay starts has the brief as its system prompt, and only a short handshake is typed. Each '
           'answers READY; an agent that answers anything else is asked again. Once all are READY the orchestrator gets '
           'the task, or, started without one, hears that the relay is ready.\n\n']
    out += [folded(f'Pair: the {role}, joined', pastes(pair, role)[0]) for role in ('orchestrator', 'coder')]
    out += [folded(f'Four agents: the {role}, joined', pastes(four, role)[0]) for role in ROLES]
    out += [folded(f'Three agents: the {role}, joined (rendered from the protocol with sample names; no sample run)',
                   three_brief(role)) for role in ('orchestrator', 'researcher', 'coder')]
    launched = runs['launched']
    out += [folded('Pair: the coder, started by the relay (typed)', pastes(launched['log'], 'coder')[0]),
            folded('Pair: the coder, started by the relay (its system prompt)', launched['system_prompt']),
            folded('Not READY: asked again', pastes(pair, 'coder', 'reply READY]')[0]),
            folded('Pair: the task, once all are READY', pastes(pair, 'orchestrator', '· the task #')[0]),
            folded('Four agents: the task, once all are READY', pastes(four, 'orchestrator', '· the task #')[0]),
            folded('Started without a task, once all are READY',
                   pastes(runs['activation']['log'], 'orchestrator', 'the relay is ready]')[0]),
            '\n### With every message\n\n',
            'Every message starts with a bracket naming who sent it, to whom, and what it is. A delivery can hold '
            'several messages, and it can end with one `[relay → role]` line suggesting a next step; the setup and a '
            'notice that stands alone have none. Small models get the longer line, as here; big models a shorter one, '
            'which can still be several sentences. One delivery of each kind from the two runs:\n\n']
    out += [folded(f'{what} (to the {role})', text) for what, role, text in kinds(pair + four)]
    out += ['\n### After a compaction\n\n',
            'Between turns the stored setup is typed again, with what the agent holds. During a turn the next delivery '
            'carries a reminder instead.\n\n',
            folded('Between turns: the orchestrator\'s brief again', pastes(pair, 'orchestrator', 'this is the brief again')[0]),
            folded('Inside a turn: the coder\'s next message, with the reminder', pastes(four, 'coder', '(Relay reminder:')[0]),
            '\n### When the human types to an agent\n\n',
            'When the human types into a ready agent\'s pane between relay turns, its hook adds this line, unseen by the '
            'human:\n\n']
    out += [folded(f'{shape.title()}: to the {role}', text) for shape, lines in human.items() for role, text in lines.items()]
    questions = runs['questions']
    from wb_relay.protocol import ledger
    out += ['\n### Questions (revision 4: relays started from v4.2.2)\n\n',
            'An ordinary question (PAIR-ASK) waits 10 minutes of the relay\'s running time for an answer (15 under '
            'relays started before v4.3.4); a pause does not count. Then it times out and its asker hears it once. The asker can settle its own question with '
            'PAIR-NOTE and its number alone on a line, and the reason below; the reason goes to the notes for the '
            'human. A reply and a wait on the same item are held, with what to send instead. From a third sample run, '
            'a pair under revision 4 (its replies are samples too). Its task: "' + deck_v4.QUESTIONS_TASK + '"\n\n',
            folded('An answer to the coder\'s question', pastes(questions['log'], 'coder', 'answer to your question]')[0]),
            folded('The coder\'s other question timed out', pastes(questions['log'], 'coder', 'your question Q')[0]),
            folded('A reply and a wait on the same request, held', pastes(questions['log'], 'coder', 'your reply was held]')[0]),
            'When the human types to a member with open questions, the line its hook adds says how to settle one; '
            'while the relay is paused it says only that nothing is passed on:\n\n',
            folded('One open question', ledger.human_hint([2], False)),
            folded('Several open questions', ledger.human_hint([2, 5], False)),
            folded('While the relay is paused', ledger.human_hint([2], True)),
            folded('The notes for the human (notes.md of this run)', questions['files'].get('notes.md', '')),
            folded('The record of every question (questions.json of this run)', questions['files'].get('questions.json', ''))]
    correction = runs['correction']
    out += ['\n### A reply and a wait, corrected (revision 5: relays started from v4.2.4)\n\n',
            'The note on a reply held with a wait on the item it closes starts with the draft line, then gives the two '
            'ways out with their numbers. Sending the same reply again, with its number, the same words and no wait, '
            'also settles the draft. From a fourth sample run, a pair under revision 5. Its task: "'
            + deck_v4.CORRECTION_TASK + '"\n\n',
            folded('A reply and a wait on the same request, held', pastes(correction['log'], 'coder', 'your reply was held]')[0]),
            folded('The notes for the human (notes.md of this run): the plain reply settled the draft, and the relay '
                   'ended done', correction['files'].get('notes.md', ''))]
    out += revision_7()
    out += revision_11()
    out += ['\n### At the end\n\n',
            'PAIR-DONE ends the relay, after a confirmation when work is still open: its summary and every PAIR-NOTE go '
            'to the notes for the human, and every agent is told the relay is off.\n\n',
            folded('To the orchestrator, which ended it', pastes(pair, 'orchestrator', 'relay off]')[0]),
            folded('To every other agent', pastes(pair, 'coder', 'relay off]')[0]),
            folded('The notes for the human (notes.md of the pair)', runs['pair']['files'].get('notes.md', ''))]
    return out


def revision_7():
    """Revision 7's own texts, from a pair run through the pure protocol with a clock of its own."""
    from wb_relay.protocol import Relay, notes
    relay, running = Relay('pair', folder='/home/you/ai-memory/relay-controls/v4/pair'), {}

    def got(role, now=0.0, **more):
        delivery = relay.next_delivery(role, now, **more)
        relay.delivery_started(delivery.id, now)
        running[role] = delivery.id
        return delivery.text

    def say(role, text, now=0.0):
        delivery = running.pop(role, None)
        relay.turn_ended(role, text, now, origin='relay' if delivery else 'auto', delivery=delivery)

    relay.setup({role: f'brief for the {role}' for role in ('orchestrator', 'coder')}, 'Build the loader.', 0.0)
    for role in ('orchestrator', 'coder'):
        got(role)
        say(role, 'READY')
    got('orchestrator')
    say('orchestrator', 'PAIR-REQUEST coder\nAdd the loader.\n---\nPAIR-ASK\nWhich month should it read?')
    got('coder')
    say('orchestrator', 'PAIR-FYI coder #2\nRead the March file.', 30.0)
    relay.answer('March.', 750.0, question=1)
    hinted = got('orchestrator', 750.0, behind={'coder': 0.0})
    say('orchestrator', 'PAIR-NOTHING', 760.0)
    say('coder', 'PAIR-FYI #2\nThe loader reads the file.', 900.0)
    held = next(m.body for m in relay.state.messages.values() if m.kind == 'repair')
    return ['\n### Mail that waits, and a header written wrong (revision 7: relays started from v4.3.4)\n\n',
            'A sender whose ordinary messages have waited more than five minutes behind one running turn hears so on '
            'the action line of a delivery it gets anyway. A line that reads like a header the relay cannot take, where '
            'a part can start, holds the whole reply, and the note gives the form to send. A second plan that needs '
            'confirming says that nothing else in that reply went out.\n\n',
            folded('An answer, with how long the orchestrator\'s own message has waited', hinted),
            folded('A header without its receiver, held', held),
            folded('A second plan, to confirm', notes.confirm_handoff(3, 7))]


def revision_11():
    """Revision 11's own texts, from a pair started without a task and run through the pure protocol with a clock of its own,
    and the lines only a Codex orchestrator gets."""
    from wb_relay.protocol import Relay, teaching
    relay, running = Relay('pair', folder='/home/you/ai-memory/relay-controls/v4/pair'), {}
    relay.lead_agent = 'codex'

    def got(role, now):
        relay.tick(now, {})
        delivery = relay.next_delivery(role, now)
        relay.delivery_started(delivery.id, now)
        running[role] = delivery.id
        return delivery.text

    def say(role, text, now):
        delivery = running.pop(role, None)
        relay.turn_ended(role, text, now, origin='relay' if delivery else 'auto', delivery=delivery)

    relay.setup({role: f'brief for the {role}' for role in ('orchestrator', 'coder')}, '', 0.0)
    for role in ('orchestrator', 'coder'):
        got(role, 0.0)
        say(role, 'READY', 0.0)
    got('orchestrator', 0.0)
    say('orchestrator', 'PAIR-REQUEST coder\nAdd the loader.', 1.0)
    got('coder', 2.0)
    say('coder', 'PAIR-REPLY #1\nAdded, and its test passes.', 3.0)
    relay.compacted('orchestrator', 4.0, mid_turn=True)
    final = got('orchestrator', 5.0)
    relay.turn_failed('orchestrator', 6.0, 'usageLimitExceeded', delivery=running.pop('orchestrator'), retry_at=300.0)
    back = got('orchestrator', 400.0)
    say('orchestrator', 'PAIR-FYI coder\nKeep the file names.', 401.0)
    got('coder', 402.0)
    say('coder', 'PAIR-FYI orchestrator\nThe sample has 40 rows.', 403.0)
    relay.delivery_not_started(relay.next_delivery('orchestrator', 404.0).id, 405.0)
    say('orchestrator', 'PAIR-DONE\nThe loader is built and checked.', 500.0)
    got('orchestrator', 501.0)
    say('orchestrator', 'PAIR-NOTE\nOne message may not have arrived.', 502.0)
    for now in (503.0, 900.0):
        relay.tick(now, {})
    asked = got('orchestrator', 901.0)
    shapes = (('pair', 'For a pair'), ('three', 'For three agents'), ('four', 'For four agents'))
    return ['\n### Revision 11: relays started from v4.4.7\n\n',
            'An orchestrator whose configured agent is Codex gets its own duty line in its brief, in place of the one the '
            'other agents get, and one more line under the reminder after a compaction. From v4.4.9 its brief also says in '
            'words of its own what the relay forwards, and the first file its relay keeps for it has its own words on notes; '
            'a relay with an OpenCode member keeps the shared files, without them. The examples below are from a pair whose '
            'orchestrator is a Codex; nothing else differs by agent.\n\n',
            *[folded(f'{what}: a Codex orchestrator\'s duty line', teaching.CODEX_TOP[shape]) for shape, what in shapes],
            folded('From v4.4.9: what a Codex orchestrator\'s brief says the relay forwards', teaching.FORWARDS),
            folded('From v4.4.9: the paragraph in a Codex orchestrator\'s first file', teaching.CODEX_NOTED),
            folded('A final result, with the reminder after a compaction under it', final),
            folded('From v4.5.0: the line under that reminder in the three and the four', teaching.CODEX_AGAIN['three']),
            folded('Back from an error: what reached the stopped turn, and who has no open work', back),
            folded('An ending left undecided, asked about once more after five quiet minutes', asked)]


def page(runs, human):
    out = ['# What the relay types into each agent\n',
           'The relay passes the relevant part of one agent\'s reply to another, as a person copying and pasting would. '
           'Besides those messages it types texts of its own. These are examples from sample runs, word for word: a '
           'delivery can contain several messages, its optional last line suggests a next step, and some models get a '
           'shorter version of that line.\n',
           '- **For a pair:** an orchestrator and a coder.\n',
           '- **For three agents:** an orchestrator, a researcher and a coder.\n',
           '- **For four agents:** an orchestrator, a researcher, an auditor and a coder.\n\n',
           'The page is generated by `scripts/build-relay-texts-doc.py` from sample relays run through the real '
           'runtime. A test fails when the page differs, so a change to a text shows up here with the next build. The '
           'texts use sample values:\n',
           '- the project folder `/home/you/project`;\n',
           '- the relay id `20260101-000000-sample`;\n',
           '- panes `Agent 1` to `Agent 4`.\n\n',
           'Request numbers such as `#41` are examples. Long texts are folded: click a line to open it.\n']
    out += v4_section(runs, human)
    return ''.join(out)


def main():
    runs, human = v4_model()
    text = page(runs, human)
    if '--check' in sys.argv[1:]:
        current = PAGE.read_text() if PAGE.exists() else ''
        if current != text:
            print(f'{PAGE.relative_to(REPO)} differs from what the code renders: run scripts/build-relay-texts-doc.py')
            return 1
        print(f'{PAGE.relative_to(REPO)} is up to date')
        return 0
    PAGE.write_text(text)
    print(f'wrote {PAGE.relative_to(REPO)} ({len(text.split())} words)')
    return 0


if __name__ == '__main__':
    sys.exit(main())
