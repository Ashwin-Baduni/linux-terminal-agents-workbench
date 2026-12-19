#!/usr/bin/env python3
"""How each way of starting a relay writes its config.json, in process: the relay's own code from the staged home
(relay_loader), with tmux, pane lookups and agent naming answered by stand-ins, so nothing reaches tmux, a screen or
the PC. A legacy start must keep writing the bytes it wrote before version 4 could be chosen; legacy-configs.json
holds them, recorded from the code before that change.

  python3 tests/relay/selection/config_harness.py --record   record the legacy configs (a deliberate change only)
"""
import contextlib
import json
import os
from pathlib import Path
import shutil
import sys
import tempfile

HERE = Path(__file__).resolve().parent
TESTS = HERE.parents[1]
for path in (TESTS, TESTS / 'relay/legacy_split'):
    if str(path) not in sys.path:
        sys.path.insert(0, str(path))
import support  # noqa: E402
import relay_loader  # noqa: E402

HOME = support.home()   # the staged home, never the real one
PAIR = HOME / '.local/bin/agent-pair'
GOLDEN = HERE / 'legacy-configs.json'
TASK = 'Build the loader: read data/input.csv and write data/output.json.'
FOUR = ('orchestrator', 'researcher', 'auditor', 'coder')
THREE = ('orchestrator', 'researcher', 'coder')
# The environment a start reads: every override of a choice cleared, so the code's own defaults decide.
CLEARED = ('AGENT_PAIR_PROTOCOL', 'AGENT_PAIR_CONTROLS', 'AGENT_PAIR_CONTROLS_ROOT', 'AGENT_PAIR_FOUR_PROTOCOL',
           'AGENT_PAIR_V3', 'TMUX', 'TMUX_PANE', 'AGENT_PAIR_DIR', 'AGENT_PAIR_ROLE')


class Done:
    def __init__(self, stdout=''):
        self.stdout, self.stderr, self.returncode = stdout, '', 0


class Machine:
    """tmux, the panes and the Workspace's agent names as a relay start sees them. Each tmux call is recorded with
    whether the relay folder's controls/ existed at that moment (a member must never start before it)."""

    def __init__(self, scratch, agents):
        self.scratch, self.calls, self.options, self.next_pane, self.names = scratch, [], {}, 10, 5
        self.info, self.opened = {}, []   # opened: the panes tmux made for this start
        for i, (pane, agent) in enumerate(agents.items(), 1):
            self.info[pane] = {'pane_id': pane, 'pane_pid': '', '@name': f'Agent {i}', '@pair_dir': '', 'window_id': '@1',
                               'session_id': '$1', 'pane_current_path': str(scratch / 'project'),
                               'pane_current_command': agent, 'pane_title': '', '@workspace_status': '',
                               '@workspace_agent': '', '@workspace_turn': '', '@workspace_turn_at': ''}

    def projections(self):
        return sorted(str(p.relative_to(self.scratch)) for p in (self.scratch / 'state/pairs').glob('*/controls'))

    def tmux(self, *args, check=True, **kwargs):
        self.calls.append((args, self.projections()))
        if args[0] == '-f':   # tmux -f CONFIG new-session ...
            args = args[2:]
        if args[0] in getattr(self, 'fail_on', ()):
            raise OSError(f'tmux {args[0]} failed')
        if args[0] in ('new-session', 'new-window', 'split-window') and '-P' in args:
            self.next_pane += 1
            self.opened.append(f'%{self.next_pane}')
            return Done(f'%{self.next_pane}')
        if args[0] == 'display-message':
            fmt = args[-1]
            if fmt == '#{@pair_dir}':   # the relay a pane belongs to, as the start set it (release reads it)
                return Done(self.options.get(args[args.index('-t') + 1], {}).get('@pair_dir', ''))
            return Done({'#{session_id}': '$1', '#{window_id}': '@1'}.get(fmt, ''))
        return Done()

    def unset(self):
        """The (pane, option) pairs tmux was told to unset."""
        return [(args[args.index('-t') + 1], args[-1]) for args, _ in self.calls if args[:3] == ('set-option', '-p', '-u')]

    def pane_info(self, pane):
        return self.info.get(pane) or {key: '' for key in next(iter(self.info.values()))}

    def option(self, target, name, value):
        self.options.setdefault(target, {})[name] = str(value)

    @contextlib.contextmanager
    def agent_name_lock(self):
        yield

    def next_agent_name(self, pane):
        self.names += 1
        return f'Agent {self.names}'

    def killed(self):
        return [args[args.index('-t') + 1] for args, _ in self.calls if args[0] == 'kill-pane']

    def launched(self):
        """The panes whose first command was an agent the relay starts (run-agent), and what existed then."""
        return [(args, seen) for args, seen in self.calls if any('run-agent' in str(a) for a in args)]


def load(test, scratch, env=None):
    """A fresh relay over the staged home, its folders in scratch; env: more variables for this load."""
    values = {'AGENT_PAIR_STATE': scratch / 'state', 'AGENT_PAIR_CLAIMS': scratch / 'claims',
              'AGENT_PAIR_BIN': PAIR, 'AGENT_PAIR_CLAUDE_BIN': scratch / 'bin/claude',
              'AGENT_PAIR_CODEX_BIN': scratch / 'bin/codex', **(env or {})}
    saved = {key: os.environ.get(key) for key in (*values, *CLEARED)}

    def restore():
        for key, value in saved.items():
            if value is None:
                os.environ.pop(key, None)
            else:
                os.environ[key] = value
    for key in CLEARED:
        os.environ.pop(key, None)
    os.environ.update({key: str(value) for key, value in values.items()})
    if test is not None:
        test.addCleanup(restore)
    (scratch / 'project').mkdir(parents=True, exist_ok=True)
    return relay_loader.load(PAIR, 'agent_pair_selection'), restore


def wire(pair, machine):
    """Every way out to the machine through the stand-ins; anything else that would reach it is refused."""
    def refuse(*args, **kwargs):
        raise AssertionError(f'reached the machine: {args!r:.120}')
    for name in ('run', 'spawn', 'notify', 'dialog', 'own_dialog', 'set_shutdown', 'set_shutdown_due'):
        setattr(pair, name, refuse)
    pair.tmux, pair.pane_info, pair.option = machine.tmux, machine.pane_info, machine.option
    pair.window_panes = lambda window: list(machine.info.values())
    pair.WORKSPACE = machine   # the Workspace's agent names (wb_relay.system.workspace() returns it)


# The legacy starts recorded in legacy-configs.json: (name, what to start).
CASES = (
    ('four, with a task', ('join_four', TASK)),
    ('four, no task', ('join_four', '')),
    ('pair joined, with a task', ('join', {'orchestrator': 'codex', 'coder': 'claude'}, TASK)),
    ('pair joined, no task', ('join', {'orchestrator': 'claude', 'coder': 'codex'}, '')),
    ('pair, a new coder started, with a task', ('join', {'orchestrator': 'codex', 'coder': 'claude:claude-haiku-5-5:low'}, TASK)),
    ('pair, a new orchestrator started, no task', ('join', {'orchestrator': 'codex', 'coder': 'claude'}, '', 'orchestrator')),
    ('pair window, with a task', ('create', 'codex:gpt-6-astra', 'claude:claude-opus-5-5', TASK)),
    ('pair window, no task', ('create', 'claude', 'codex:gpt-6-astra:high', '')),
)


def start(pair, scratch, case, seen=None, unnamed=(), shells=(), fail_on=(), **options):
    """Run one start; returns (relay folder, the Machine it saw). seen: a list the Machine is added to before the start
    runs (for a start that raises). unnamed: running agents' panes without a name yet. shells: idle shell panes already
    in the window ({pane id: name}). fail_on: tmux commands that fail (select-pane, ...). options go to the start
    function (protocol=...)."""
    kind = case[0]
    if kind == 'join_four':
        agents = {f'%{i}': ('claude', 'codex')[i % 2] for i in range(1, 5)}
    elif kind == 'join_three':
        agents = {f'%{i}': ('claude', 'codex')[i % 2] for i in range(1, 4)}
    elif kind == 'join':
        launched = case[3] if len(case) > 3 else None
        attached = {role: agent for role, agent in case[1].items() if ':' not in agent and role != launched}
        agents = {f'%{i}': agent for i, agent in enumerate(attached.values(), 1)}
    else:
        agents = {'%1': 'claude'}
    machine = Machine(scratch, agents)
    for pane in unnamed:
        machine.info[pane]['@name'] = ''
    for pane, name in dict(shells).items():
        machine.info[pane] = {**next(iter(machine.info.values())), 'pane_id': pane, 'pane_pid': '', '@name': name,
                              'pane_current_command': 'bash', 'pane_current_path': str(scratch / 'shell')}
    machine.fail_on = set(fail_on)
    wire(pair, machine)
    if seen is not None:
        seen.append(machine)
    if kind == 'join_four':
        panes = dict(zip(FOUR, ('%1', '%2', '%3', '%4')))
        return Path(pair.join_four_locked(panes, case[1], **options)), machine
    if kind == 'join_three':   # decision: relay-of-three; version 4 only
        panes = dict(zip(THREE, ('%1', '%2', '%3')))
        return Path(pair.join_four_locked(panes, case[1], shape='three', **options)), machine
    if kind == 'join':
        panes = dict(zip(attached, (f'%{i}' for i in range(1, 9))))
        sides = {role: {'pane': panes[role]} if role in panes else {'spec': pair.parse_spec(case[1][role])}
                 for role in ('orchestrator', 'coder')}
        return Path(pair.join_locked(sides, case[2], **options)), machine
    directory, _ = pair.create(scratch / 'project', pair.parse_spec(case[1]), pair.parse_spec(case[2]), case[3], **options)
    return Path(directory), machine


def scrubbed(text, directory, scratch):
    """The config's text with what differs from run to run written as placeholders."""
    config = json.loads(text)
    for value, name in ((config['id'], '<id>'), (str(scratch), '<scratch>'), (str(HOME), '$HOME'),
                        (sys.executable, '<python>')):
        text = text.replace(value, name)
    return text


def record():
    found = {}
    for name, case in CASES:
        scratch = Path(tempfile.mkdtemp(prefix='relay-selection-'))
        try:
            pair, restore = load(None, scratch)
            try:
                directory, _ = start(pair, scratch, case)
                found[name] = scrubbed((directory / 'config.json').read_text(), directory, scratch)
            finally:
                restore()
        finally:
            shutil.rmtree(scratch, ignore_errors=True)
    GOLDEN.write_text(json.dumps(found, indent=1, ensure_ascii=False) + '\n')
    print(f'recorded {len(found)} legacy configs in {GOLDEN.relative_to(support.REPO)}')


if __name__ == '__main__' and sys.argv[1:] == ['--record']:
    record()
