"""Relays of version 4, every shape, run through the real runtime for the views deck (build.py --inside v4).

Each run is the relay process's own Relay with Route4 and its journal, on a relay folder in the build's stage: joined
members in panes %1..%n, the tmux stand-in of tests/relay/runtime/runtime_harness.py recording what is typed into each
pane, hook events written as the members' hooks write them, and a clock that moves only when told. The replies are
synthetic (modelled on real runs); every text the relay types, every strip line, every note and every file of the relay
folder is the runtime's own. The folder of each run is shown under the sample home /home/you, so nothing of the stage
reaches the page.

Runs:
  pair       a pair at work: the READY reminder, the task, a numbered request, progress and a PAIR-WAIT, PAIR-NOTHING,
             one human turn that stays private, the wake, the reply with a note, a compaction between turns, PAIR-DONE
             and the relay-off notes
  four       four agents: research up, a plan down (PAIR-HANDOFF), the auditor driving the coder, a compaction in the
             middle of a turn, PAIR-ACCEPT, PAIR-RESULT, a question the human answers, PAIR-DONE
  three      the relay of three: a question to the researcher, a plan to the coder, its PAIR-RESULT, PAIR-DONE
  launched   a pair whose coder the relay started: the handshake against the joined orchestrator's whole brief
  activation a pair started without a task: what the orchestrator hears once every member is READY"""
from contextlib import suppress
import json
import os
from pathlib import Path
import re
import sys

SAMPLE_HOME = '/home/you'
RELAY_ID = '20260101-000000-sample'
EVENING = 1767301200.0   # 2026-01-01 21:00:00 UTC: the clock of every run (the strip shows UTC)
PAIR_TASK = 'Add a CSV export to the reports page, with a test for each column.'
FOUR_TASK = 'Add a CSV and a PDF export to the reports page.'
THREE_TASK = 'Add a PDF export to the reports page.'
ANSWER = 'Yes, keep the header on every page.'
ROLES = {'pair': ('orchestrator', 'coder'), 'three': ('orchestrator', 'researcher', 'coder'),
         'four': ('orchestrator', 'researcher', 'auditor', 'coder')}

# The pair at work: (minute after 21:00, what happens, the member, its words). A member takes what is typed to it at
# once (its turn starts); 'reply' ends that turn with these words. 'human': the human types into the member's pane and
# the member answers (a private turn). 'compact': the member's conversation is compacted (inside its running turn, or
# between turns). 'answer': the human answers the open question from the relay controls. 'at': only the clock moves.
PAIR_SCRIPT = [
    (0, 'reply', 'orchestrator', 'READY'),
    (0, 'reply', 'coder', 'Hello! What should I work on?'),
    (0, 'reply', 'coder', 'READY'),
    (1, 'reply', 'orchestrator', 'PAIR-REQUEST coder 15m\nAdd the CSV export to the reports page, with a test for each '
                                 'column, then run the tests.'),
    (6, 'reply', 'coder', 'PAIR-FYI orchestrator #2\nThe export writes all six columns; the full test run has started.'
                          '\n---\nPAIR-WAIT #2 12m'),
    (6, 'reply', 'orchestrator', 'Noted: I will wait for the result.\nPAIR-NOTHING'),
    (9, 'human', 'coder', ('Does the export quote a comma inside a field?',
                           'Yes: a field with a comma or a quote is wrapped in double quotes, as the CSV standard asks.')),
    (18, 'at', None, None),
    (18, 'compact', 'orchestrator', None),
    (18, 'reply', 'orchestrator', 'READY'),
    (19, 'reply', 'coder', 'PAIR-REPLY #2\nThe CSV export is in: six columns, and all six column tests pass.\n---\n'
                           'PAIR-NOTE\nDates are written as 2026-01-01, so a spreadsheet sorts them correctly.'),
    (20, 'reply', 'orchestrator', 'PAIR-DONE\nThe CSV export is in and checked: six columns, each with its test.'),
]
# Revision 4's questions (decision: rules-revision-4): two ordinary questions, one answered and one that times out and
# is settled by its asker, then a reply and a wait on the same request, held, and its corrected resend.
QUESTIONS_TASK = 'Compare the row counts of the two exports.'
QUESTIONS_SCRIPT = [
    (0, 'reply', 'orchestrator', 'READY'),
    (0, 'reply', 'coder', 'READY'),
    (1, 'reply', 'orchestrator', 'PAIR-REQUEST coder 30m\nCount the rows of the two exports and compare them.'),
    (3, 'reply', 'coder', 'PAIR-ASK\nShould archived rows count as well?\n---\nPAIR-ASK\nShould the test data be left '
                          'out?\n---\nPAIR-WAIT #2 30m'),
    (10, 'answer', None, 'Yes, count the archived rows.'),
    (10, 'reply', 'coder', 'Archived rows are counted now.\n---\nPAIR-WAIT #2 30m'),
    (11, 'reply', 'orchestrator', 'Noted.\nPAIR-NOTHING'),
    (18, 'reply', 'coder', 'PAIR-NOTE Q2\nI left the test data out: neither export contains it.\n---\nPAIR-WAIT #2 10m'),
    (28, 'reply', 'coder', 'PAIR-REPLY #2\nBoth exports have 40 rows.\n---\nPAIR-WAIT #2 10m'),
    (29, 'reply', 'coder', 'PAIR-DRAFT D1\n---\nPAIR-REPLY #2\nBoth exports have 40 rows.'),
    (30, 'reply', 'orchestrator', 'PAIR-DONE\nBoth exports are checked: 40 rows each.'),
]
# Revision 5 (decision: rules-revision-5): a reply and a wait on the same request, held; the plain, exact reply again
# settles the draft, and the relay ends done.
CORRECTION_TASK = 'Count the rows of the export.'
CORRECTION_SCRIPT = [
    (0, 'reply', 'orchestrator', 'READY'),
    (0, 'reply', 'coder', 'READY'),
    (1, 'reply', 'orchestrator', 'PAIR-REQUEST coder 30m\nCount the rows of the export.'),
    (5, 'reply', 'coder', 'PAIR-REPLY #2\nfive\n---\nPAIR-WAIT #2 10m'),
    (6, 'reply', 'coder', 'PAIR-REPLY #2\nfive'),
    (7, 'reply', 'orchestrator', 'PAIR-DONE\nThe export has five rows.'),
]
FOUR_SCRIPT = [
    *[(0, 'reply', role, 'READY') for role in ROLES['four']],
    (4, 'reply', 'orchestrator', 'PAIR-REQUEST researcher\nWhich PDF library fits what the reports page already uses? '
                                 'Compare the two the project could load.'),
    (8, 'reply', 'researcher', 'PAIR-FYI orchestrator #2\nOne library checked: it draws tables but no page breaks. '
                               'Trying the second now.\n---\nPAIR-WAIT #2 10m'),
    (8, 'reply', 'orchestrator', 'Noted.\nPAIR-NOTHING'),
    (18, 'at', None, None),
    (19, 'reply', 'researcher', 'PAIR-FYI orchestrator #2\nUse the library already in the project: it covers tables and '
                                'page breaks, so nothing new is installed.'),
    (21, 'reply', 'orchestrator', 'PAIR-ACCEPT #2\nChecked: the library is already listed in package.json.\n---\n'
                                  'PAIR-HANDOFF\nPlan: 1. CSV export with a test for each column. 2. PDF export with the '
                                  'library already in the project. Check each against the reports page.'),
    (23, 'reply', 'auditor', 'PAIR-REQUEST coder 20m\nStep 1: add the CSV export and a test for each column, then run '
                             'the full suite.'),
    (26, 'compact', 'coder', None),
    (27, 'reply', 'coder', 'PAIR-WAIT #4 20m\nThe export is written; the full suite takes a while.'),
    (47, 'at', None, None),
    (48, 'reply', 'coder', 'PAIR-REPLY #4\nThe CSV export is in and all six column tests pass.'),
    (50, 'reply', 'auditor', 'PAIR-RESULT #3\nStep 1 is done and checked: the CSV matches the reports page, column by '
                             'column. Step 2 (the PDF) comes in a new plan.'),
    (52, 'reply', 'orchestrator', 'PAIR-ASK\nShould the PDF export keep the page header on every page?'),
    (54, 'answer', None, ANSWER),
    (55, 'reply', 'orchestrator', 'PAIR-DONE\nThe CSV export is in and checked; the PDF export follows in the next relay.'),
]

THREE_SCRIPT = [   # the relay of three (decision: relay-of-three): the coder holds the plan and returns it with PAIR-RESULT
    *[(0, 'reply', role, 'READY') for role in ROLES['three']],
    (3, 'reply', 'orchestrator', 'PAIR-REQUEST researcher\nWhich PDF library does the project already load?'),
    (7, 'reply', 'researcher', 'PAIR-REPLY #2\nThe one in package.json draws tables and page breaks; nothing new is needed.'),
    (9, 'reply', 'orchestrator', 'PAIR-HANDOFF\nPlan: PDF export with the library already in the project, a test for the '
                                 'page breaks, checked against the reports page.'),
    (20, 'reply', 'coder', 'PAIR-RESULT #3\nThe PDF export is in; the page-break test passes and the pages match the '
                           'reports page.'),
    (22, 'reply', 'orchestrator', 'PAIR-DONE\nThe PDF export is in and checked.'),
]


class Cleanups:
    """What the harness's Team asks of a test case: somewhere to put what it closes at the end."""

    def __init__(self):
        self.calls = []

    def addCleanup(self, function, *args, **kwargs):
        self.calls.append((function, args, kwargs))

    def run(self):
        for function, args, kwargs in reversed(self.calls):
            with suppress(Exception):
                function(*args, **kwargs)


def refuse_codex():
    raise ConnectionRefusedError(111, 'no Codex server in the views deck')


class Run:
    """One relay of a shape in its own folder under base, through the harness's Team (the real runtime)."""

    def __init__(self, h, pair, base, shape, task, launched=(), rules=None):
        self.h, self.base, self.shape, self.roles = h, base, shape, ROLES[shape]
        state = base / '.local/state/agent-pair'
        self.directory = state / 'pairs' / RELAY_ID
        (self.directory / 'events' / 'done').mkdir(parents=True)
        (base / 'project').mkdir(parents=True)
        self.controls = base / 'ai-memory/relay-controls/v4' / shape
        config = {'id': RELAY_ID, 'shape': shape, 'protocol': 4, 'order': list(self.roles), 'folder': str(base / 'project'),
                  'task': task, 'joined': True, 'shutdown': False, 'session': '$0', 'roles': {}, 'setup': {},
                  'panes': {role: f'%{i}' for i, role in enumerate(self.roles, 1)}, 'controls': str(self.controls)}
        if rules:   # the sample runs above keep the rules they were made with; a newer revision is its own run
            config['v4_rules'] = rules
        for i, role in enumerate(self.roles, 1):
            config['roles'][role] = {'agent': 'claude', 'model': '', 'effort': '', 'label': f'Claude · Agent {i}',
                                     'name': f'Agent {i}', 'attached': role not in launched, 'token': f'{RELAY_ID}:{role}',
                                     'old_name': '', 'handshake': False, 'hooked': True}
        (self.directory / 'config.json').write_text(json.dumps(config))
        self.config = config
        os.environ.update(AGENT_PAIR_STATE=str(state), AGENT_PAIR_CLAIMS=str(base / '.local/state/agent-claims'))
        h.START = EVENING   # the harness's clock starts at the sample evening
        self.cleanups = Cleanups()
        team = h.Team.__new__(h.Team)
        team.test, team.shape, team.roles, team.agents = self.cleanups, shape, self.roles, {r: 'claude' for r in self.roles}
        team.base, team.clock, team.busy, team.notified = base, h.Clock(), set(), []
        team.pair, team.directory = pair, self.directory
        pair.codex_server = refuse_codex
        team.open()
        self.team, self.log, self.seen, self.lines = team, [], 0, 0
        self.minute = 0

    # --- what happened, in order -------------------------------------------------------------------------------------
    def plain(self, text):
        return str(text).replace(str(self.base), SAMPLE_HOME)

    def hhmm(self):
        return self.team.clock.strftime('%H:%M')

    def collect(self):
        """What was typed and written on the strip since the last look, in order: pastes, then strip lines."""
        pasted = self.team.transport.pasted   # the line breaks the relay adds to make a label are no words of its own
        for role, text in pasted[self.seen:]:
            self.log.append({'kind': 'paste', 'at': self.hhmm(), 'to': role, 'text': self.plain(text.rstrip('\n'))})
        self.seen = len(pasted)
        ansi = self.directory / 'relay.ansi'
        lines = ansi.read_text().splitlines() if ansi.exists() else []
        for line in lines[self.lines:]:
            self.log.append({'kind': 'strip', 'at': self.hhmm(), 'line': self.plain(line)})
        self.lines = len(lines)

    def step(self):
        """One loop step of the relay; a member that was typed a message takes it at once (its turn starts), as an
        agent does."""
        before = len(self.team.transport.pasted)
        self.team.step()
        self.collect()
        if self.team.status().get('mode') == 'stopped':
            return
        for role, _ in self.team.transport.pasted[before:]:
            if role not in self.team.busy:
                self.team.take(role)
                self.team.busy.add(role)   # its pane shows a running turn
                self.collect()

    def at(self, minute):
        if minute > self.minute:
            self.team.clock.advance((minute - self.minute) * 60)
            self.minute = minute
        self.step()

    def end(self, role, text, origin='relay'):
        """The member's running turn ends with these words."""
        if role not in self.team.busy:
            raise RuntimeError(f'deck_v4: the {role} has no running turn at {self.hhmm()} for: {text[:60]!r}')
        self.team.busy.discard(role)
        self.log.append({'kind': 'turn', 'at': self.hhmm(), 'role': role, 'reply': text, 'origin': origin,
                         'words': re.findall(r'^(PAIR-[A-Z]+)', text, re.M)})
        self.team.hook(role, 'Stop', last_assistant_message=text)
        self.step()

    def play(self, script):
        for minute, what, role, value in script:
            self.at(minute)
            if what == 'reply':
                self.end(role, value)
            elif what == 'human':
                if role in self.team.busy:
                    raise RuntimeError(f'deck_v4: the human types to the {role}, which is in a turn')
                prompt, reply = value
                self.log.append({'kind': 'human', 'at': self.hhmm(), 'role': role, 'text': prompt})
                self.team.hook(role, 'UserPromptSubmit', prompt=prompt)
                self.team.busy.add(role)
                self.team.step()
                self.collect()
                self.end(role, reply, origin='you')
            elif what == 'compact':
                self.log.append({'kind': 'compact', 'at': self.hhmm(), 'role': role,
                                 'mid_turn': role in self.team.busy})
                self.team.hook(role, 'SessionStart', source='compact')
                self.step()
            elif what == 'answer':
                question = (self.team.status().get('question') or {}).get('id')
                self.log.append({'kind': 'answer', 'at': self.hhmm(), 'text': value})
                self.team.pair.send_control(self.directory, 'answer', text=value, question=question)
                self.step()
        self.step()
        if self.team.busy and self.team.status().get('mode') != 'stopped':
            raise RuntimeError(f'deck_v4: turns still running at the end: {sorted(self.team.busy)}')

    def farewell(self):
        """The relay has stopped: the note each member gets that the relay is off (the runtime's loop sends it)."""
        self.team.relay.farewell()
        self.collect()

    # --- the relay folder --------------------------------------------------------------------------------------------
    def tree(self):
        """The relay folder as the run left it: [(path relative to it, kind, count)], event files folded into one line
        per folder (their names are time stamps)."""
        found, folded = [], {}
        for path in sorted(self.directory.rglob('*')):
            rel = str(path.relative_to(self.directory))
            if path.is_file() and path.parent.name in ('done', 'events', 'control', 'failed', 'unapplied') \
                    and path.suffix == '.json':
                key = str(path.parent.relative_to(self.directory)) + '/'
                folded[key] = folded.get(key, 0) + 1
                continue
            found.append((rel + ('/' if path.is_dir() else ''), 'folder' if path.is_dir() else 'file', 0))
        return [(rel, kind, folded.get(rel, 0)) for rel, kind, _ in found]

    def files(self, *names):
        return {name: self.plain((self.directory / name).read_text()) for name in names
                if (self.directory / name).is_file()}

    def close(self):
        self.cleanups.run()


def runs(repo, scratch):
    """Every run, as JSON-ready data. Called inside the build's stage, with this checkout staged as its home."""
    sys.path.insert(0, str(repo / 'tests/relay/runtime'))
    os.environ['AGENT_PAIR_BIN'] = SAMPLE_HOME + '/.local/bin/agent-pair'   # the program's path in the texts
    import runtime_harness as h
    pair = h.load('agent_pair_views_v4')
    base = Path(scratch) / 'v4'
    out = {}

    run = Run(h, pair, base / 'pair', 'pair', PAIR_TASK)
    try:
        run.play(PAIR_SCRIPT)
        run.farewell()
        out['pair'] = {'log': run.log, 'tree': run.tree(), 'files': run.files('notes.md', 'status.json', 'config.json'),
                       'controls': run.plain(run.controls)}
    finally:
        run.close()

    run = Run(h, pair, base / 'four', 'four', FOUR_TASK)
    try:
        run.play(FOUR_SCRIPT)
        run.farewell()
        out['four'] = {'log': run.log, 'tree': run.tree(), 'files': run.files('notes.md', 'status.json', 'config.json'),
                       'controls': run.plain(run.controls)}
    finally:
        run.close()

    run = Run(h, pair, base / 'three', 'three', THREE_TASK)
    try:
        run.play(THREE_SCRIPT)
        run.farewell()
        out['three'] = {'log': run.log}
    finally:
        run.close()

    run = Run(h, pair, base / 'launched', 'pair', PAIR_TASK, launched=('coder',))
    try:
        run.step()
        run.team.hook('coder', 'SessionStart', source='startup')
        run.step()
        out['launched'] = {'log': run.log,
                           'system_prompt': run.plain(type(run.team.route).launch_brief(run.config, 'coder'))}
    finally:
        run.close()

    run = Run(h, pair, base / 'activation', 'pair', '')
    try:
        run.play([(0, 'reply', 'orchestrator', 'READY'), (0, 'reply', 'coder', 'READY'),
                  (1, 'reply', 'orchestrator', 'PAIR-NOTHING')])
        out['activation'] = {'log': run.log}
    finally:
        run.close()
    run = Run(h, pair, base / 'questions', 'pair', QUESTIONS_TASK, rules=4)
    try:
        run.play(QUESTIONS_SCRIPT)
        run.farewell()
        out['questions'] = {'log': run.log, 'files': run.files('notes.md', 'questions.json')}
    finally:
        run.close()
    run = Run(h, pair, base / 'correction', 'pair', CORRECTION_TASK, rules=5)
    try:
        run.play(CORRECTION_SCRIPT)
        run.farewell()
        out['correction'] = {'log': run.log, 'files': run.files('notes.md')}
    finally:
        run.close()
    from wb_relay import selection
    out['default'] = {'word': selection.DEFAULT_NEW, 'example': list(selection.PAIR_EXAMPLE)}
    return out
