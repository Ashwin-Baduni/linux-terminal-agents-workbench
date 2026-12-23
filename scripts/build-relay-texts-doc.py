#!/usr/bin/env python3
"""Write docs/relay-texts.md: every text the relay types into an agent's chat, word for word, for two, three and four
agents, under the legacy rules and under version 4.

  - The legacy texts come from tests/relay/legacy_golden/golden/, which test_legacy_golden.py keeps equal to what the
    relay's own code renders (neutral sample values).
  - The version 4 texts come from relays of the pair and the four run through the real runtime (docs/views/deck_v4.py: the relay
    process's Relay with Route4 and its journal, a tmux stand-in that records what is typed, a clock that moves only when
    told), the same runs the views deck shows; the line added to what the human types comes from the protocol itself
    (wb_relay.protocol Relay.human_line). The runs need a staged home: outside one, this script stages one and runs
    again inside it (tests/support.py), as the suites do.

So this page cannot drift from the code without test_texts_doc.py failing.

  python3 scripts/build-relay-texts-doc.py           # write the page
  python3 scripts/build-relay-texts-doc.py --check   # exit 1 when the page differs from what the code renders"""
import re
import sys
import tempfile
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
GOLDEN = REPO / 'tests/relay/legacy_golden/golden'
PAGE = REPO / 'docs/relay-texts.md'
ROLES = ('orchestrator', 'researcher', 'auditor', 'coder')
for folder in (REPO / 'tests', REPO / 'docs/views'):
    if str(folder) not in sys.path:
        sys.path.insert(0, str(folder))
import deck_v4  # noqa: E402  the version 4 runs, shared with the views deck


def read(name):
    return (GOLDEN / name).read_text()


def sections(name):
    """'### title' above each text in a golden file of several texts -> [(title, text)]."""
    found = []
    for chunk in read(name).split('### ')[1:]:
        title, _, text = chunk.partition('\n')
        found.append((title.strip(), text.strip('\n')))
    return found


def block(text):
    fence = '`' * max(4, 1 + max((len(run) for run in text.split() if set(run) == {'`'}), default=0))
    return f'{fence}text\n{text}\n{fence}\n'


def folded(summary, text):
    words = len(text.split())
    return f'<details>\n<summary>{summary} ({words} words)</summary>\n\n{block(text)}\n</details>\n'


# --- version 4: the runs ------------------------------------------------------------------------------------------------

def v4_model():
    """The version 4 runs (deck_v4.runs) in this staged home, the default rules for a new relay, and the protocol's line
    for what the human types, per shape and role."""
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
    default = runs['default']['word']
    out = ['\n## Version 4, every shape\n\n',
           ('New relays run version 4 by default. ' if default == '4' else
            'Version 4 is opt-in: new relays run it after `agent-pair protocol 4` (or `--protocol 4` on start or join, '
            'or `AGENT_PAIR_PROTOCOL=4`); `agent-pair protocol legacy` switches back. ')
           + 'A saved relay keeps the rules it started with. Every shape runs one engine with one set of words; the '
           'texts below were typed by the real runtime in two sample runs, a pair and four agents (the replies in them '
           'are samples), and the three\'s briefs are rendered from the protocol with the same sample values. Their tasks: "' + deck_v4.PAIR_TASK + '" and "' + deck_v4.FOUR_TASK + '"\n\n',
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
            'a pair under the newest rules (its replies are samples too). Its task: "' + deck_v4.QUESTIONS_TASK + '"\n\n',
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


def page(runs, human):
    default = runs['default']['word']
    out = ['# What the relay types into each agent\n',
           'The relay passes the relevant part of one agent\'s reply to another, as a person copying and pasting would. '
           'Besides those messages it types texts of its own. These are examples from sample runs, word for word: a '
           'delivery can contain several messages, its optional last line suggests a next step, and some models get a '
           'shorter version of that line.\n',
           '- **For a pair:** an orchestrator and a coder.\n',
           '- **For three agents:** an orchestrator, a researcher and a coder, under version 4 only.\n',
           '- **For four agents:** an orchestrator, a researcher, an auditor and a coder.\n',
           '- **Under version 4** (every shape on one engine) and **under the legacy rules** (the pair\'s, and version 3 '
           'for four agents). New relays start under ' + ('version 4' if default == '4' else 'the legacy rules')
           + '; `agent-pair protocol 4` or `agent-pair protocol legacy` chooses for this PC.\n\n',
           'The page is generated by `scripts/build-relay-texts-doc.py`. The legacy texts come from '
           '`tests/relay/legacy_golden/golden/`, which a test renders from the relay\'s own code; the version 4 texts '
           'come from sample relays run through the real runtime. A test fails when the page differs, so a change to a '
           'text shows up here with the next build. The texts use sample values:\n',
           '- the project folder `/home/you/project`;\n',
           '- the relay id `20260101-000000-sample`;\n',
           '- panes `Agent 1` to `Agent 4`;\n',
           '- for the legacy texts, this task: "Build the loader: read data/input.csv and write data/output.json."\n\n',
           'Request numbers such as `#41` are examples. Long texts are folded: click a line to open it.\n']
    out += v4_section(runs, human)
    out += ['\n## A pair (legacy rules)\n\n',
            '### At the start\n\n',
            'Each agent gets its brief as its first message. An agent the relay starts itself gets the same text as its '
            'system prompt. The coder answers READY. When the start box held a task, the task ends the orchestrator\'s '
            'brief, and its reply goes to the coder as the first instruction. Otherwise the orchestrator answers READY and '
            'the human gives it the task directly.\n\n',
            folded('Orchestrator, with a task typed in the start box', read('pair-orchestrator-brief-task.txt')),
            folded('Orchestrator, with no task typed', read('pair-orchestrator-brief-no-task.txt')),
            folded('Coder, with a task typed', read('pair-coder-brief-task.txt')),
            folded('Coder, with no task typed', read('pair-coder-brief-no-task.txt')),
            '\n### With every message\n\n',
            'A pair\'s message carries a header naming who wrote it and who gets it, with no relay line under it. The '
            'relay\'s own notes arrive as separate `[relay → role]` messages.\n\n']
    out += [folded(title[:1].upper() + title[1:], text) for title, text in sections('pair-messages.txt')]
    out += ['\n### After a compaction\n\n',
            'An agent compacted in the middle of a turn gets a short reminder under its next message. An agent compacted '
            'between turns gets its whole brief again.\n\n']
    out += [folded(f'Reminder for the {title.split(" · ")[1]}', text)
            for title, text in sections('compaction-reminders.txt') if title.startswith('pair')]
    out += [folded('The orchestrator\'s brief again', read('pair-orchestrator-rebrief.txt')),
            folded('The coder\'s brief again', read('pair-coder-rebrief.txt')),
            '\n### When the human types to an agent\n\n',
            'When the human types into a ready agent\'s pane between relay turns, its hook adds this line, unseen by the '
            'human:\n\n']
    out += [folded(f'To the {title.split(" · ")[1]}', text)
            for title, text in sections('hook-human-context.txt') if title.startswith('pair')]
    out += ['\n## Four agents (version 3, legacy rules)\n\n',
            '### At the start\n\n',
            'Each agent gets its brief and answers READY. Once all four have answered, the task arrives at the '
            'orchestrator as its own message. When the relay was started without a task, the orchestrator\'s brief '
            'says the relay will tell it when everyone is ready, and after the last READY it hears once: "The relay is '
            'ready. Continue the task already agreed in this conversation. Send work under its relay header. If you '
            'have no task yet, reply PAIR-NOTHING and wait for the human." Each brief points to that role\'s reference '
            'files. A version 3 relay names the copies the installer keeps in '
            '`~/ai-memory/relay-controls/v3/four/<role>/` (or the folder `AGENT_PAIR_CONTROLS` names), saved in its '
            'config, as the briefs below show. A relay started before v3.0.2 keeps naming '
            '`~/.local/share/agent-pair/relay-controls/<role>/`, which it writes itself.\n\n']
    out += [folded(f'{role.title()}', read(f'four3-{role}-brief.txt')) for role in ROLES]
    out += ['\n### With every message\n\n',
            'Every message starts with a bracket naming both agents, what the message is and its number, for example '
            '`[auditor · Agent 3 → coder · Agent 4 · request #41 · a reply is expected]`. It ends with one '
            '`[relay → role]` line saying what closes it. Small models get the longer form; big models get the short '
            'one.\n\n']
    out += [folded(f'The relay line: {title}', text) for title, text in sections('four3-footers.txt')]
    out += ['\n### After a compaction\n\n',
            'An agent compacted in the middle of a turn gets a reminder under its next message. It names the requests '
            'the agent holds, worked out at the moment of the compaction. An agent compacted between turns gets its '
            'whole brief again.\n\n']
    out += [folded(f'Reminder for the {" · ".join(title.split(" · ")[1:])}', text)
            for title, text in sections('compaction-reminders.txt') if title.startswith('four3')]
    out += [folded(f'The {role}\'s brief again', read(f'four3-{role}-rebrief.txt')) for role in ROLES]
    out += ['\n### When the human types to an agent\n\n',
            'Four agents under version 3 get the same hidden line as a relay of four on version 2. It does not mention '
            'the addressed parts of version 3; version 4 gives each role a line of its own (above).\n\n']
    out += [folded(f'To the {title.split(" · ")[1]}', text)
            for title, text in sections('hook-human-context.txt') if title.startswith('four3')]
    out += ['\n## Legacy and version 4\n\n',
            'Under the legacy rules the two shapes differ: the four agents have numbered requests and replies '
            '(`PAIR-REQUEST`, `PAIR-REPLY`, `PAIR-FYI`, `PAIR-ACCEPT`, `PAIR-NOTHING`, `PAIR-CANCEL`), a relay line on '
            'every message, reference files and current reminders, none of which the legacy pair has; the pair has '
            '`PAIR-NOW` and `PAIR-SEND`. Version 4 runs every shape on one engine with one set of words: the pair gains '
            'the numbered requests, the relay line and the reference files, `PAIR-SEND` is retired, and `PAIR-HANDOFF` '
            'and `PAIR-RESULT` belong to the three and the four, where the coder of three and the auditor of four hold '
            'the plans.\n']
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
