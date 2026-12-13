#!/usr/bin/env python3
"""Differential traces of the relay: what it prints, writes and names, recorded from the staged home, so a move of its
code from agent-pair into the wb_relay package is shown to change nothing (round 2, D1: "Proof for each move").

  python3 tests/relay/legacy_split/traces.py           # say which trace files differ from what the code does now
  python3 tests/relay/legacy_split/traces.py --write   # record them (a deliberate change, read the diff)

The traces (one file each, in traces/):
  cli-help.txt     agent-pair --help and every subcommand's --help: text and exit code, run as a program
  cli-runs.txt     the commands that print or write without a screen or tmux: status (pair, four v2, four v3, --json),
                   view log/conversation, models, shutdown, is-public, public-data, control, human-context, colours,
                   and the hook for each shape: what it prints and the event files it leaves; an error's message
  setup-texts.txt  the briefs: setup_text for a pair (joined, launched, OpenCode), four v2 and four v3, again after a
                   compaction; launch_brief; the policy chosen per shape and protocol
  names.txt        every name agent-pair had in one file, through tests/relay/legacy_split/relay_loader.py: the source of
                   each function and class (a hash), the value of each constant, after the palette override

Programs run with the suite's environment (tests/support.py), without DISPLAY or WAYLAND_DISPLAY so an error is
printed and never shown in a dialog, a scratch state folder, and the staged home written as $HOME. Times of day
are written as HH:MM."""
import hashlib
import inspect
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
import tempfile
import types

HERE = Path(__file__).resolve().parent
TESTS = HERE.parents[1]
for path in (TESTS, HERE):
    if str(path) not in sys.path:
        sys.path.insert(0, str(path))
import support  # noqa: E402
import relay_loader  # noqa: E402

TRACES = HERE / 'traces'
NAMES_BASELINE = TRACES / 'names.txt'
FOLDER = '/home/you/project'
RELAY_ID = '20260101-000000-sample'
TASK = 'Build the loader: read data/input.csv and write data/output.json.'
PAIR = ('orchestrator', 'coder')
FOUR = ('orchestrator', 'researcher', 'auditor', 'coder')
CLOCK = re.compile(r'(?<!\d)\d\d:\d\d(?::\d\d)?(?!\d)')
NS = re.compile(r'(?<!\d)\d{16,20}(?!\d)')
ESCAPE = re.compile(r'\x1b\[[0-9;]*m')


class Scrub:
    """Writes the run's own paths and times in neutral form."""

    def __init__(self, **paths):
        self.paths = sorted(((str(v), f'${k}') for k, v in paths.items()), key=lambda kv: -len(kv[0]))

    def __call__(self, text):
        text = str(text)
        for value, name in self.paths:
            text = text.replace(value, name)
        return NS.sub('<ns>', CLOCK.sub('HH:MM', text))


def program_env(home, state):
    env = dict(os.environ)
    for key in ('DISPLAY', 'WAYLAND_DISPLAY', 'TMUX', 'TMUX_PANE', 'AGENT_PAIR_DIR', 'AGENT_PAIR_ROLE', 'NO_COLOR'):
        env.pop(key, None)
    env.update(HOME=str(home), AGENT_PAIR_STATE=str(state / 'state'), AGENT_PAIR_CLAIMS=str(state / 'claims'),
               AGENT_PAIR_CONTROLS=str(state / 'relay-controls'), AGENT_PAIR_BIN=str(home / '.local/bin/agent-pair'))
    return env


def plain(text):
    """Text with its colour escapes taken out, and a hash of the exact escapes when it had any: a trace file holds no
    colour literal (the colour check reads tests too), yet any change of colour still shows."""
    if '\x1b[' not in text:
        return text
    return f'(colours {hashlib.sha256(text.encode()).hexdigest()[:16]})\n' + ESCAPE.sub('', text)


def run(program, args, env, scrub, stdin=''):
    result = subprocess.run([sys.executable, str(program), *args], input=stdin, capture_output=True, text=True,
                            env=env, timeout=60, cwd=env['HOME'])
    return (scrub(f'$ agent-pair {" ".join(args)}') + (f'  <<< {stdin!r}' if stdin else '') + f'\nexit {result.returncode}\n'
            + (f'--- stdout\n{plain(scrub(result.stdout))}' if result.stdout else '')
            + (f'--- stderr\n{plain(scrub(result.stderr))}' if result.stderr else '') + '\n')


def subcommands(program, env):
    """The subcommand names, from the program's own --help."""
    text = subprocess.run([sys.executable, str(program), '--help'], capture_output=True, text=True, env=env,
                          timeout=60).stdout
    found = re.search(r'\{([^}]*)\}', text)
    return found[1].split(',') if found else []


def roles_config(shape, roles, protocol=None, task=TASK):
    config = {'id': RELAY_ID, 'shape': shape, 'order': list(roles), 'folder': FOLDER, 'task': task, 'joined': True,
              'setup': {}, 'number': 2,
              'roles': {role: {'agent': 'claude' if i % 2 else 'codex', 'model': '', 'effort': '',
                               'label': f'{"Claude" if i % 2 else "Codex"} · Agent {i}', 'name': f'Agent {i}',
                               'attached': True, 'token': f'{RELAY_ID}:{role}', 'handshake': False}
                        for i, role in enumerate(roles, 1)}}
    if protocol is not None:
        config['protocol'] = protocol
    return config


def fixtures(root, home):
    """Relay folders the commands read: a pair, four v2 and four v3, each with a log and a conversation."""
    made = {}
    for name, config in (('pair', roles_config('pair', PAIR)), ('four2', roles_config('four', FOUR, 2)),
                         ('four3', roles_config('four', FOUR, 3)), ('four9', roles_config('four', FOUR, 9))):
        folder = root / 'pairs' / name
        (folder / 'events').mkdir(parents=True)
        config['folder'] = str(home / 'project')
        (folder / 'config.json').write_text(json.dumps(config))
        status = {'mode': 'running', 'rules': 2, 'round': 2, 'sides': {}, 'crons': {}, 'shape': config['shape'],
                  'phase': 'execution', 'ball': 'coder', 'open_round': 2,
                  **{f'{role}_ready': True for role in config['order']}}
        (folder / 'status.json').write_text(json.dumps(status))
        (folder / 'relay.log').write_text('10:01  Coder is ready.\n10:02  Orchestrator → Coder · round 1 · 40 chars\n'
                                          '10:05  Note for you from the orchestrator · The tests pass.\n')
        (folder / 'conversation.md').write_text('### 10:02:01 · Orchestrator → Coder (round 1)\n\n'
                                                '[orchestrator → coder]\n\nWrite the loader.\n\n'
                                                '### 10:04:00 · Coder → Orchestrator\n\nDone; the tests pass.\nPAIR-WAIT\n')
        made[name] = folder
    return made


def cli_help(program, env, scrub):
    out = [run(program, ['--help'], env, scrub)]
    for name in subcommands(program, env):
        out.append(run(program, [name, '--help'], env, scrub))
    return ''.join(out)


def events_of(folder, scrub):
    rows = []
    for path in sorted((folder / 'events').glob('*.json')):
        data = json.loads(path.read_text())
        data.pop('time', None)
        rows.append('  event ' + scrub(json.dumps(data, sort_keys=True)))
        path.unlink()
    return ''.join(row + '\n' for row in rows)


def cli_runs(program, env, scrub, home, folders):
    out = []
    for args in (['models'], ['colours'], ['shutdown'], ['public-data'], ['is-public', str(home / 'project')],
                 ['status'], ['status', str(folders['pair'])], ['status', '--json', str(folders['pair'])],
                 ['status', str(folders['four2'])], ['status', str(folders['four3'])], ['status', str(folders['four9'])],
                 ['view', str(folders['pair']), 'log'], ['view', str(folders['pair']), 'conversation'],
                 ['view', str(folders['four3']), 'log']):
        out.append(run(program, args, env, scrub))
    control = folders['pair'] / 'control'
    out.append(run(program, ['control', str(folders['pair']), 'pause'], env, scrub))
    out += ['  control ' + json.dumps(json.loads(p.read_text()), sort_keys=True) + '\n' for p in sorted(control.glob('*.json'))]
    shutil.rmtree(control, ignore_errors=True)
    for name in ('pair', 'four2', 'four3', 'four9'):
        for role in (PAIR if name == 'pair' else FOUR):
            out.append(run(program, ['human-context', str(folders[name]), role], env, scrub, stdin='How is it going?'))
            hooked = dict(env, AGENT_PAIR_DIR=str(folders[name]), AGENT_PAIR_ROLE=role)
            for event in ({'hook_event_name': 'UserPromptSubmit', 'prompt': 'How is it going?', 'session_id': 's-1'},
                          {'hook_event_name': 'Stop', 'last_assistant_message': 'Done.\nPAIR-DONE', 'session_id': 's-1'}):
                out.append(run(program, ['hook'], hooked, scrub, stdin=json.dumps(event)))
                out.append(events_of(folders[name], scrub))
        urgent = folders[name] / 'urgent' / 'coder'
        urgent.mkdir(parents=True)
        (urgent / '1.md').write_text('[orchestrator → coder] Stop the import.')
        hooked = dict(env, AGENT_PAIR_DIR=str(folders[name]), AGENT_PAIR_ROLE='coder')
        out.append(run(program, ['hook'], hooked, scrub, stdin=json.dumps({'hook_event_name': 'PostToolUse'})))
        out.append(events_of(folders[name], scrub))
        shutil.rmtree(folders[name] / 'urgent')
    return ''.join(out)


def setup_texts(pair, scrub):
    rows = []
    for task in (TASK, ''):
        config = roles_config('pair', PAIR, task=task)
        for role in PAIR:
            rows.append((f'pair joined · {role} · task={bool(task)}', pair.setup_text(config, role, task)))
            rows.append((f'pair joined · {role} · again', pair.setup_text(config, role, extra='(held)', again=True)))
    for own, other in (('claude', 'Codex · GPT'), ('opencode', 'Claude · Opus'), ('claude', 'OpenCode · DeepSeek'),
                       ('opencode', 'OpenCode · GLM')):
        for role in PAIR:
            rows.append((f'role_brief · {role} · {own} with {other}', pair.role_brief(role, own, FOLDER, other)))
    for protocol in (2, 3, 9, None):   # 9: rules this program does not run (4 is version 4 since v3.0.6)
        config = roles_config('four', FOUR, protocol)
        try:
            policy = pair.policy_for(config)
        except ValueError as refused:   # rules this program does not run
            rows.append((f'policy_for four protocol={protocol}', f'refused: {refused}'))
            continue
        rows.append((f'policy_for four protocol={protocol}', policy.__name__))
        for role in FOUR:
            rows.append((f'four protocol={protocol} · {role}', pair.setup_text(config, role)))
            rows.append((f'four protocol={protocol} · {role} · again', pair.setup_text(config, role, extra='', again=True)))
            rows.append((f'four protocol={protocol} · {role} · launch_brief', str(policy.launch_brief(config, role))))
    pair_config = roles_config('pair', PAIR)
    rows.append(('policy_for pair', pair.policy_for(pair_config).__name__))
    rows.append(('policy_for no shape', pair.policy_for({}).__name__))
    for role in PAIR:
        rows.append((f'pair launch_brief · {role}', str(pair.policy_for(pair_config).launch_brief(pair_config, role))))
    return ''.join(f'### {title}\n{scrub(text)}\n\n' for title, text in rows)


def describe(value, scrub, depth=0):
    """A stable description of a value: functions and classes by their source, constants by their value."""
    if isinstance(value, types.ModuleType):
        return f'module {value.__name__.split(".")[-1]}'
    if inspect.isfunction(value):
        return 'def ' + hashlib.sha256(inspect.getsource(value).encode()).hexdigest()[:16]
    if inspect.isclass(value):
        if value.__module__ in ('builtins',) or value.__module__.split('.')[0] in sys.stdlib_module_names:
            return f'class {value.__module__}.{value.__qualname__}'
        own = []
        for key, item in sorted(vars(value).items()):
            if key in ('__dict__', '__weakref__', '__module__', '__qualname__', '__firstlineno__',
                       '__static_attributes__'):
                continue
            if isinstance(item, (staticmethod, classmethod)):
                item = item.__func__
            if isinstance(item, property):
                item = item.fget
            own.append(f'{key}={describe(item, scrub, depth + 1)}' if depth < 2 else key)
        return f'class {value.__name__}(' + ','.join(b.__name__ for b in value.__bases__) + ') ' + \
            hashlib.sha256('\n'.join(own).encode()).hexdigest()[:16]
    if isinstance(value, re.Pattern):
        return f're.compile({value.pattern!r}, {int(value.flags)})'
    if isinstance(value, Path):
        return 'Path(' + scrub(value) + ')'
    if isinstance(value, (set, frozenset)):
        return '{' + ', '.join(sorted(describe(v, scrub, depth + 1) for v in value)) + '}'
    if isinstance(value, dict):
        return '{' + ', '.join(f'{describe(k, scrub, depth + 1)}: {describe(v, scrub, depth + 1)}' for k, v in value.items()) + '}'
    if isinstance(value, (list, tuple)):
        inner = ', '.join(describe(v, scrub, depth + 1) for v in value)
        return f'[{inner}]' if isinstance(value, list) else f'({inner})'
    if callable(value) and not isinstance(value, type):
        return 'callable ' + type(value).__name__
    return scrub(repr(value))


def baseline_names():
    """The names the one-file agent-pair had: the first column of the recorded names.txt."""
    if not NAMES_BASELINE.exists():
        return None
    return [line.split(' ', 1)[0] for line in NAMES_BASELINE.read_text().splitlines() if line and not line.startswith('#')]


def names(pair, scrub):
    wanted = baseline_names()
    if wanted is None:   # first record: every name the program itself has, as one file
        program = relay_loader.modules(pair)[0]
        wanted = sorted(name for name, value in vars(program).items()
                        if not name.startswith('__') and not (isinstance(value, types.ModuleType) and name != 'time'))
    rows = ['# name and description; written by tests/relay/legacy_split/traces.py --write']
    for name in wanted:
        try:
            value = getattr(pair, name)
        except AttributeError:
            rows.append(f'{name} MISSING')
            continue
        rows.append(f'{name} {describe(value, scrub)}')
    return '\n'.join(rows) + '\n'


def render():
    home = support.home()
    program = home / '.local/bin/agent-pair'
    scratch = Path(tempfile.mkdtemp(prefix='relay-traces-'))
    try:
        state = scratch / 'state-root'
        (home / 'project').mkdir(exist_ok=True)
        scrub = Scrub(HOME=home, SCRATCH=scratch, PYTHON=sys.executable,
                      SOCKET=os.environ.get('WORKSPACE_TMUX_SOCKET', 'workspace'))
        env = program_env(home, state)
        folders = fixtures(scratch, home)
        out = {'cli-help.txt': cli_help(program, env, scrub), 'cli-runs.txt': cli_runs(program, env, scrub, home, folders)}
        saved = {key: os.environ.get(key) for key in ('AGENT_PAIR_STATE', 'AGENT_PAIR_CLAIMS', 'AGENT_PAIR_CONTROLS',
                                                      'AGENT_PAIR_BIN')}
        os.environ.update({key: env[key] for key in saved})
        try:
            pair = relay_loader.load(program, 'agent_pair_traces')
            out['setup-texts.txt'] = setup_texts(pair, scrub)
            out['names.txt'] = names(pair, scrub)
        finally:
            for key, value in saved.items():
                if value is None:
                    os.environ.pop(key, None)
                else:
                    os.environ[key] = value
        return out
    finally:
        shutil.rmtree(scratch, ignore_errors=True)


def differences(rendered):
    found = []
    existing = {path.name for path in TRACES.glob('*.txt')}
    for name in sorted(set(rendered) | existing):
        if name not in existing:
            found.append((name, 'not recorded'))
        elif name not in rendered:
            found.append((name, 'no longer rendered'))
        elif (TRACES / name).read_text() != rendered[name]:
            found.append((name, 'differs'))
    return found


def main():
    rendered = render()
    if '--write' in sys.argv:
        TRACES.mkdir(exist_ok=True)
        for name, text in rendered.items():
            (TRACES / name).write_text(text)
        print(f'wrote {len(rendered)} trace files to {TRACES}')
        return 0
    found = differences(rendered)
    for name, problem in found:
        print(f'{name}: {problem}')
    return 1 if found else 0


if __name__ == '__main__':
    sys.exit(main())
