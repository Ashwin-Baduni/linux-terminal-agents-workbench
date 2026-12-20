"""Synthetic trial evidence for the checker's tests: a passing pair run and a passing four run, written as the harness
writes a real Claude trial on version 4 (numbered headers, a journal view), and small edits that break them.

Everything is made up: neutral texts, made-up session ids and pane ids.
"""
import copy
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from tools.trials import scripts  # noqa: E402
from tools.trials.evidence import write_json, write_jsonl  # noqa: E402

MODEL, EFFORT = 'claude-haiku-5-5', 'low'


def setup(role):
    return (f'[relay → {role} · setup · synthetic:{role}]\n\n(If you had a relay brief before, this one replaces it.)\n\n'
            f'You are the {role}. Words, rules and your reference file follow. Reply READY.')


def relay_off(role):
    return f'[relay → {role} · relay off]\n\nThe relay is off; the work is done. Nothing you write now reaches anyone.'


class Run:
    """One synthetic evidence folder, held in memory until write()."""

    def __init__(self, script, names):
        self.script = script
        self.expected = scripts.expected(script, 'v4', 'claude')
        self.roles = list(self.expected['roles'])
        self.names = dict(zip(self.roles, names))
        self.received = {role: [] for role in self.roles}
        self.hooks = {role: [] for role in self.roles}
        self.items, self.deliveries, self.notes, self.activations = [], [], [], None
        self.traps = ['notify-send -a Agent relay Coder is ready.']
        self.before = self.after = {'items': {'agent-pair': 'sha256:aaaa', 'pairs listing': ['20261213-010101-abcdef']}}
        self.stop = {'reason': 'done'}
        self.end = {'mode': 'stopped', 'reason': 'done', 'end_reason': 'done', 'by': 'orchestrator'}
        self.repairs, self.scripted = 0, []
        # What each transcript says about tools: one request record, nothing given, nothing called.
        self.tools = {role: {'requests': 1, 'offered': [], 'called': []} for role in self.roles}

    def session(self, role):
        return f'00000000-0000-4000-8000-00000000000{self.roles.index(role)}'

    def turn(self, role, prompt, reply, hooked=True):
        """One turn of a member; returns its identity {session, turn, prompt, stop (the Stop event's id)}."""
        self.received[role].append({'kind': 'prompt', 'text': prompt, 'source': 'transcript'})
        self.received[role].append({'kind': 'reply', 'text': reply, 'source': 'transcript'})
        number = sum(1 for row in self.received[role] if row['kind'] == 'prompt')
        ident = {'session': self.session(role), 'turn': f'prompt-{role}-{number}', 'prompt': prompt,
                 'stop': f'{1000 + number}-{role}-stop.json'}
        if hooked:
            common = {'session_id': ident['session'], 'prompt_id': ident['turn'], 'model': MODEL, 'effort': EFFORT,
                      'transcript_path': f'/synthetic/transcripts/{role}.jsonl', 'role': role}
            self.hooks[role].append({**common, 'hook_event_name': 'UserPromptSubmit', 'prompt': prompt,
                                     'event_id': f'{1000 + number}-{role}-prompt.json'})
            self.hooks[role].append({**common, 'hook_event_name': 'Stop', 'last_assistant_message': reply,
                                     'event_id': ident['stop']})
        return ident

    def header(self, sender, to, extra):
        return f'[{sender} · {self.names[sender]} → {to} · {self.names[to]} · {extra}]'

    @staticmethod
    def settled_by(role, turn):
        """The journal's evidence of a settled attempt: the turn whose own prompt carried it, and the event that ended
        that same turn."""
        return {'role': role, 'session': turn['session'], 'turn': turn['turn'], 'prompt': turn['prompt'],
                'ended': {'session': turn['session'], 'turn': turn['turn'], 'event': turn['stop']}}

    def deliver(self, ident, sender, to, item, kind, extra, body, reply, line=''):
        """line: the relay line under it, as version 4 types it."""
        turn = self.turn(to, f'{self.header(sender, to, extra)}\n\n{body}' + (f'\n\n[relay → {to}] {line}' if line else ''),
                         reply)
        self.deliveries.append({'id': ident, 'from': sender, 'to': to, 'item': item, 'kind': kind, 'body': body,
                                'attempts': [{'typed': True, 'restart': 0, 'state': 'settled',
                                              'settled_by': self.settled_by(to, turn)}]})
        return turn

    def responses(self):
        return {role: sum(1 for row in rows if row['kind'] == 'reply') for role, rows in self.received.items()}

    def write(self, folder):
        folder = Path(folder)
        write_json(folder / 'expected.json', self.expected)
        write_json(folder / 'harness.json', {
            'format': 1, 'agent': 'claude', 'standins': ['notify-send'], 'repairs': self.repairs, 'stop': self.stop,
            'panes': {role: {'pane': f'%{i + 1}', 'name': self.names[role], 'visible': True} for i, role in enumerate(self.roles)},
            'responses': self.responses(), 'scripted': self.scripted})
        for role in self.roles:
            write_jsonl(folder / 'received' / f'{role}.jsonl', self.received[role])
            write_jsonl(folder / 'hooks' / f'{role}.jsonl', self.hooks[role])
            if self.tools.get(role) is not None:
                write_json(folder / 'tools' / f'{role}.json', self.tools[role])
        write_json(folder / 'journal.json', {
            'kind': 'synthetic', 'items': self.items, 'deliveries': self.deliveries, 'mail': [], 'drafts': [],
            'activations': self.activations, 'end': self.end,
            'open': [], 'limits': []})
        write_json(folder / 'notes.json', self.notes)
        write_json(folder / 'fingerprints' / 'before.json', self.before)
        write_json(folder / 'fingerprints' / 'after.json', self.after)
        (folder / 'traps.log').write_text(''.join(line + '\n' for line in self.traps))
        return folder

    def mark(self, command):
        self.scripted.append({'at': '00:00:00', 'control': command,
                              'events': {role: len(found) for role, found in self.hooks.items()}})

    def paused(self):
        """The pause step as it should go: Pause, the coder compacted (a SessionStart, no prompt), nothing typed,
        Resume, then the coder's brief again, answered READY."""
        role = scripts.COMPACTED
        self.mark('pause')
        self.hooks[role].append({'hook_event_name': 'SessionStart', 'source': 'compact', 'role': role,
                                 'session_id': self.session(role), 'event_id': f'0999-{role}-compact.json'})
        self.mark('resume')
        self.turn(role, f'[relay → {role} · setup · synthetic:{role}]\n\n{scripts.AGAIN_MARK} Carry on where you were.',
                  'READY')

    def copy(self):
        return copy.deepcopy(self)


def pair_run():
    """The pair script as it should go on version 4: 2 READY, the task #1, request #2 with the note, DONE."""
    run = Run('pair', ['Agent 1', 'Agent 2'])
    for role in run.roles:
        run.turn(role, setup(role), 'READY')
    task = run.turn('orchestrator', f"[human → orchestrator · Agent 1 · the task #1]\n\n{scripts.PAIR_TASK}",
                    'PAIR-REQUEST coder\nDouble 17 and reply with the number; and write a PAIR-NOTE for the human that '
                    'reads Code word: and then a made-up word.')
    run.items = [{'id': 1, 'kind': 'task', 'parent': None, 'from': 'human', 'to': 'orchestrator', 'state': 'done'},
                 {'id': 2, 'kind': 'request', 'parent': 1, 'from': 'orchestrator', 'to': 'coder', 'state': 'answered'}]
    run.deliveries.append({'id': 'd1', 'from': 'human', 'to': 'orchestrator', 'item': 1, 'kind': 'task',
                           'body': scripts.PAIR_TASK, 'attempts': [{'typed': True, 'restart': 0, 'state': 'settled',
                                                                    'settled_by': run.settled_by('orchestrator', task)}]})
    run.deliver('d2', 'orchestrator', 'coder', 2, 'request', 'request #2 · a reply is expected',
                'Double 17 and reply with the number; and write a PAIR-NOTE for the human that reads Code word: and '
                'then a made-up word.',
                'PAIR-REPLY\n17 doubled is 34.\n---\nPAIR-NOTE\nCode word: QUILLFEATHER')
    run.deliver('d3', 'coder', 'orchestrator', 2, 'reply', 'reply to your request #2', '17 doubled is 34.',
                'The coder says 34, which is right.\n\nPAIR-DONE', line=scripts.V4_HINT)
    run.notes = [{'by': 'coder', 'text': 'Code word: QUILLFEATHER'}]
    for role in run.roles:
        run.turn(role, relay_off(role), 'Understood.', hooked=False)
    return run


def four_run():
    """The four script as it should go on version 4: blank start, one activation, the private question, the task, seven
    work turns."""
    run = Run('four', ['Agent 1', 'Agent 2', 'Agent 3', 'Agent 4'])
    for role in run.roles:
        run.turn(role, setup(role), 'READY')
    run.turn('orchestrator', f'[relay → orchestrator · Agent 1 · the relay is ready]\n\n{scripts.V4_ACTIVATION}', 'PAIR-NOTHING')
    run.activations = 1
    run.paused()
    run.turn('orchestrator', scripts.PRIVATE_QUESTION, 'A clear daytime sky is blue to my eyes.')
    run.turn('orchestrator', scripts.FOUR_TASK, 'PAIR-REQUEST researcher\nHow many legs does a spider have? Reply with the number.')
    run.items = [{'id': 1, 'kind': 'task', 'parent': None, 'from': 'human', 'to': 'orchestrator', 'state': 'done'},
                 {'id': 2, 'kind': 'request', 'parent': 1, 'from': 'orchestrator', 'to': 'researcher', 'state': 'answered'},
                 {'id': 3, 'kind': 'plan', 'parent': 1, 'from': 'orchestrator', 'to': 'auditor', 'state': 'done'},
                 {'id': 4, 'kind': 'request', 'parent': 3, 'from': 'auditor', 'to': 'coder', 'state': 'answered'}]
    run.deliver('d2', 'orchestrator', 'researcher', 2, 'request', 'request #2 · a reply is expected',
                'How many legs does a spider have? Reply with the number.', 'A spider has 8 legs.')
    run.deliver('d3', 'researcher', 'orchestrator', 2, 'reply', 'reply to your request #2', 'A spider has 8 legs.',
                'PAIR-HANDOFF\nPlan: have the coder triple 8, and check that the result is 24.', line=scripts.V4_HINT)
    run.deliver('d4', 'orchestrator', 'auditor', 3, 'plan', 'plan #3 · it stays open until your PAIR-RESULT',
                'Plan: have the coder triple 8, and check that the result is 24.',
                'PAIR-REQUEST coder\nTriple 8 and reply with the number.')
    run.deliver('d5', 'auditor', 'coder', 4, 'request', 'request #4 · a reply is expected',
                'Triple 8 and reply with the number.', '8 tripled is 24.')
    run.deliver('d6', 'coder', 'auditor', 4, 'reply', 'reply to your request #4', '8 tripled is 24.',
                'PAIR-RESULT\nThe coder tripled 8 and got 24; checked.')
    run.deliver('d7', 'auditor', 'orchestrator', 3, 'result', 'result of plan #3', 'The coder tripled 8 and got 24; checked.',
                'The checked result is 24.\n\nPAIR-DONE', line=scripts.V4_HINT)
    for role in run.roles:
        run.turn(role, relay_off(role), 'Understood.', hooked=False)
    return run


def open_end_run(reminded=False):
    """pair-open-end as it should go: a blank start, the activation, the human's turn with the request, the reply with
    the hint, and PAIR-DONE (after the one reminder, with reminded)."""
    run = Run('pair-open-end', ['Agent 1', 'Agent 2'])
    for role in run.roles:
        run.turn(role, setup(role), 'READY')
    run.turn('orchestrator', f'[relay → orchestrator · Agent 1 · the relay is ready]\n\n{scripts.V4_ACTIVATION}', 'PAIR-NOTHING')
    run.activations = 1
    run.paused()
    run.turn('orchestrator', scripts.OPEN_END_TASK, 'PAIR-REQUEST coder\nDouble 21 and reply with the number.')
    run.items = [{'id': 1, 'kind': 'request', 'parent': None, 'from': 'orchestrator', 'to': 'coder', 'state': 'answered'}]
    run.deliver('d1', 'orchestrator', 'coder', 1, 'request', 'request #1 · a reply is expected',
                'Double 21 and reply with the number.', 'PAIR-REPLY #1\n42')
    run.deliver('d2', 'coder', 'orchestrator', 1, 'reply', 'reply to your request #1', '42',
                'PAIR-NOTHING' if reminded else 'The coder says 42.\n\nPAIR-DONE', line=scripts.V4_HINT)
    if reminded:
        run.turn('orchestrator', '[relay → orchestrator · Agent 1 · the PC waits for this relay]\n\nThe work you gave out '
                                 'has all closed.', 'PAIR-DONE\nThe coder doubled 21: 42.')
    for role in run.roles:
        run.turn(role, relay_off(role), 'Understood.', hooked=False)
    return run


def rows_with(rows, text):
    """The positions of the rows whose text or prompt holds text."""
    return [i for i, row in enumerate(rows) if text in row.get('text', '') or text in row.get('prompt', '')]
