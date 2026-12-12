#!/usr/bin/env python3
"""The exact texts today's relay types into an agent's chat, rendered from its own code with neutral sample values:
the briefs (pair and four, first and again after a compaction), the compaction reminders, the four's relay line at the
end of each message, the pair's message framing, and the line the hook adds to what the human types.

Neutral values: the project folder /home/you/project, the program /home/you/.local/bin/agent-pair, the reference
files under /home/you/ai-memory/relay-controls/v3/four (the folder a relay of four started now saves in its config and
names), relay id 20260101-000000-sample, panes Agent 1..4.

  python3 tests/relay/legacy_golden/golden_render.py           # say which golden files differ from the code
  python3 tests/relay/legacy_golden/golden_render.py --write   # write the golden files (a deliberate text change)

Never opens a window and never reaches tmux: the relay code is loaded by the conformance suite's loader, which
replaces every way out with a refusal."""
import json
import sys
import tempfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
CONFORMANCE = HERE.parent / 'conformance'
for path in (CONFORMANCE, HERE.parents[1]):
    if str(path) not in sys.path:
        sys.path.insert(0, str(path))
import support  # noqa: E402

GOLDEN = HERE / 'golden'
FOLDER = '/home/you/project'
RELAY_ID = '20260101-000000-sample'
CONTROLS = '/home/you/ai-memory/relay-controls/v3/four'
TASK = 'Build the loader: read data/input.csv and write data/output.json.'
PAIR = ('orchestrator', 'coder')
FOUR = ('orchestrator', 'researcher', 'auditor', 'coder')
SMALL, BIG = 'claude-haiku-5-5', 'claude-opus-5-5'


def pair_config(task):
    return {'id': RELAY_ID, 'shape': 'pair', 'order': list(PAIR), 'folder': FOLDER, 'task': task, 'joined': True,
            'roles': {role: {'agent': 'claude', 'model': '', 'effort': '', 'label': f'Claude · Agent {i}', 'attached': True,
                             'token': f'{RELAY_ID}:{role}', 'handshake': role == 'orchestrator' and not task}
                      for i, role in enumerate(PAIR, 1)}, 'setup': {}}


def four_config():
    return {'id': RELAY_ID, 'shape': 'four', 'protocol': 3, 'order': list(FOUR), 'folder': FOLDER, 'task': TASK,
            'controls': CONTROLS, 'joined': True, 'roles': {role: {'agent': 'claude', 'model': '', 'effort': '', 'label': f'Claude · Agent {i}',
                                             'name': f'Agent {i}', 'attached': True, 'token': f'{RELAY_ID}:{role}',
                                             'handshake': False} for i, role in enumerate(FOUR, 1)}, 'setup': {}}


class Holder:
    """What a policy reads of the runtime for these texts: its status, and nothing that acts."""

    def __init__(self, status):
        self.status, self.dir = status, Path(tempfile.gettempdir())


def sections(rows):
    """One file of several texts: '### title' above each, verbatim below."""
    return ''.join(f'### {title}\n{text}\n\n' for title, text in rows)


def render():
    """{file name: text} for every golden file."""
    import conformance_engines
    ap, v3 = conformance_engines.legacy_modules()
    controls, policy = v3['controls'], v3['policy']
    saved = controls.CONTROLS
    controls.CONTROLS = Path(CONTROLS)
    try:
        return _render(ap, policy)
    finally:
        controls.CONTROLS = saved


def _render(ap, policy):
    out = {}
    # --- the pair's briefs: a joined orchestrator with and without the task, the coder, and again after a compaction
    for task, suffix in ((TASK, 'task'), ('', 'no-task')):
        config = pair_config(task)
        out[f'pair-orchestrator-brief-{suffix}.txt'] = ap.setup_text(config, 'orchestrator', task)
        out[f'pair-coder-brief-{suffix}.txt'] = ap.setup_text(config, 'coder', task)
    pair = ap.PairPolicy.__new__(ap.PairPolicy)
    pair.relay = Holder({'waits': {}, 'open_round': 3, 'round': 3})
    config = pair_config(TASK)
    for role in PAIR:
        out[f'pair-{role}-rebrief.txt'] = ap.setup_text(config, role, extra=pair.reminders_for(role), again=True)
    # --- the four's briefs (version 3), first and again after a compaction
    config = four_config()
    # The coder holds #3 when its conversation is compacted; the others hold nothing.
    holds = type('Route', (), {'items': lambda self, r: '#3', 'owing': lambda self, r: r == 'coder'})()
    for role in FOUR:
        out[f'four3-{role}-brief.txt'] = ap.setup_text(config, role)
        out[f'four3-{role}-rebrief.txt'] = ap.setup_text(config, role, extra=ap.FourRoute3.reminders_for(holds, role),
                                                         again=True)
    # --- the compaction reminder, sent with the next message after a mid-turn compaction
    rows = [(f'pair · {role}', pair.relay_note('remind', role)) for role in PAIR]
    for role in FOUR:
        for model, size in ((SMALL, 'small model'), (BIG, 'big model')):
            route = type('Route', (), {'items': lambda self, r: '#3', 'big': lambda self, r, m=model: policy.is_big(m),
                                       'config': four_config()})()
            rows.append((f'four3 · {role} · {size}', ap.FourRoute3.relay_note(route, 'remind', role)))
    out['compaction-reminders.txt'] = sections(rows)
    # --- the four's relay line at the end of each message, from the journal's own footer()
    out['four3-footers.txt'] = sections(four_footers(policy))
    # --- the pair's framing of a message (it adds no relay line under it)
    holder = Holder({'reminders': {}, 'held_notes': [], 'footnotes': []})
    pair.relay = holder
    instruction = {'kind': 'instruction', 'round': 2, 'text': 'Add a --dry-run flag to backup.sh and one test.'}
    report = {'kind': 'report', 'round': 2, 'text': 'Added --dry-run and one test; the suite passed.'}
    rows = [('instruction', pair.compose('coder', dict(instruction))),
            ('instruction while the coder waits', pair.compose('coder', dict(instruction, extra='while you wait'))),
            ('report', pair.compose('orchestrator', dict(report))),
            ('update', pair.compose('orchestrator', {'kind': 'update', 'round': 2, 'text': 'The suite is halfway.'})),
            ('answer', pair.compose('orchestrator', {'kind': 'answer', 'text': 'Yes, skip the cache folder.'}))]
    holder.status.update(held_notes=['Also skip the cache folder.'], footnotes=[ap.REMINDER])
    rows.append(('report with a held message and a footnote', pair.compose('orchestrator', dict(report))))
    holder.status.update(held_notes=[], footnotes=[], reminders={'coder': ap.REMIND['coder']})
    rows.append(('instruction after a mid-turn compaction', pair.compose('coder', dict(instruction))))
    out['pair-messages.txt'] = sections(rows)
    # --- the line the hook adds to what the human types (the hook's own function, as an installed hook runs it)
    rows = []
    with tempfile.TemporaryDirectory(prefix='relay-golden-') as scratch:
        for shape, roles, config in (('pair', PAIR, pair_config(TASK)), ('four3', FOUR, four_config())):
            for role in roles:
                folder = Path(scratch) / f'{shape}-{role}'
                folder.mkdir()
                (folder / 'config.json').write_text(json.dumps(config))
                (folder / 'status.json').write_text(json.dumps({'mode': 'running', f'{role}_ready': True, 'sides': {},
                                                                'crons': {}, 'rules': ap.RULES, 'round': 2}))
                rows.append((f'{shape} · {role}', str(ap.human_context(folder, role, 'How is it going?'))))
    out['hook-human-context.txt'] = sections(rows)
    return out


def four_footers(policy):
    """Each kind of message the journal composes, with its relay line, for a small and a big model."""
    clock = [1_800_000_000.0]
    journal = policy.Relay4(':memory:', {role: f'Agent {i}' for i, role in enumerate(FOUR, 1)}, now=lambda: clock[0])
    events = iter(range(1, 1000))

    def turn(role, text):
        message = journal.in_flight(role) or journal.next_message(role)
        if message:
            journal.mark(message['id'], 'typed')
            journal.mark(message['id'], 'started')
        return journal.turn_ended(f'e{next(events)}', role, 'relay', text, answering=message['id'] if message else None)

    def line(message_id, big):
        return journal.footer(message_id, big=big)

    def sent(outcomes, kind):
        return next(o['number'] for o in outcomes if o.get('what') == 'sent' and o.get('kind') == kind)

    rows = []

    def add(title, message_id):
        for big, size in ((False, 'small model'), (True, 'big model')):
            rows.append((f'{title} · {size}', f'[relay → {journal.message(message_id)["to_role"]}] ' + line(message_id, big)))

    journal.setup({}, task=TASK)
    for role in FOUR:
        journal.agent_ready(role)
    task = journal.next_message('orchestrator')['id']
    add('task', task)
    plan = sent(turn('orchestrator', 'PAIR-HANDOFF\nPlan: the coder builds the loader. Check the output.'), 'plan')
    add('plan', plan)
    step = sent(turn('auditor', 'PAIR-REQUEST coder\nWrite the loader.'), 'request')
    add('request', step)
    journal.note_to('auditor', 'info', 'Carry on.')
    long_step = sent(turn('auditor', 'PAIR-REQUEST coder 40m\nRun the full import.'), 'request')
    add('request with a shortest runtime', long_step)
    progress = sent(turn('coder', 'PAIR-FYI auditor\nThe loader reads the file; writing the output next.'), 'fyi')
    add('FYI the reader may accept', progress)
    plain = journal.send('researcher', 'orchestrator', 'fyi', 'For your notes.', what='FYI · no reply expected')
    add('FYI', plain)
    turn('auditor', 'PAIR-NOTHING')
    reply = sent(turn('coder', 'PAIR-REPLY #%d\nThe loader is written.' % step), 'reply')
    add('reply', reply)
    turn('coder', 'PAIR-WAIT #%d 5m\nThe import runs.' % long_step)
    clock[0] += 6 * 60
    journal.tick({})
    wake = journal.next_message('coder')['id']
    add('wake with work held', wake)
    own = journal.send('researcher', 'relay', 'wake', policy.NOTES['wake'], what='your PAIR-WAIT is over')
    add('wake for its own job', own)
    result = journal.send('orchestrator', 'auditor', 'result', 'The loader works.', what=f'result of plan #{plan}', request=plan)
    add('result', result)
    accepted = journal.send('orchestrator', 'auditor', 'result', 'The loader works.', what=f'result of plan #{plan}',
                            request=plan, ask={'accepted': [step, long_step]})
    add('result that accepted open work', accepted)
    journal.db.execute("INSERT INTO questions (at, role, text, blocking, state) VALUES (?, 'auditor', 'Which file?', 0, 'open')",
                       (clock[0],))
    journal.human_answered('answer', 'data/input.csv')
    answer = journal.rows("SELECT id FROM messages WHERE kind = 'answer'")[-1]['id']
    add('the human\'s answer', answer)
    journal.db.close()
    return rows


def differences(rendered):
    """[(file, problem)] between the rendered texts and the golden folder."""
    found = []
    existing = {path.name for path in GOLDEN.glob('*.txt')}
    for name in sorted(set(rendered) | existing):
        if name not in existing:
            found.append((name, 'no golden file'))
        elif name not in rendered:
            found.append((name, 'the code no longer renders it'))
        elif (GOLDEN / name).read_text() != rendered[name]:
            found.append((name, 'differs'))
    return found


def main():
    support.home()
    rendered = render()
    if '--write' in sys.argv:
        GOLDEN.mkdir(exist_ok=True)
        for name, text in rendered.items():
            (GOLDEN / name).write_text(text)
        for path in GOLDEN.glob('*.txt'):
            if path.name not in rendered:
                print(f'{path.name} is no longer rendered; remove it by hand if that is meant')
        print(f'wrote {len(rendered)} golden files to {GOLDEN}')
        return 0
    found = differences(rendered)
    for name, problem in found:
        print(f'{name}: {problem}')
    return 1 if found else 0


if __name__ == '__main__':
    sys.exit(main())
