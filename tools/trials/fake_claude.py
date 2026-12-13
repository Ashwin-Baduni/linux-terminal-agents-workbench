#!/usr/bin/env python3
"""The claude command of a rehearsal or a pre-flight: the trial's own launch line, with the stand-in agent
(tests/agents/fake_agent.py) behind it instead of a model.

It takes Claude's options as the real command does. --settings may name a file (the trial's trial.json); the stand-in
reads a JSON string, so the file is read here. Before handing over, it records from inside the pane what that pane sees,
for the pre-flight: the arguments, the folder, the tmux socket and pane, the screen and agent variables it inherited,
and where each hook command's program and HOME lead (launch.json in FAKE_LOG). Then it becomes the stand-in, named
claude, so the relay and the Workspace see a Claude in the pane.
"""
import json
import os
from pathlib import Path
import shlex
import shutil
import sys

FAKE = Path(__file__).resolve().parents[2] / 'tests/agents/fake_agent.py'
SEEN = ('HOME', 'TMUX', 'TMUX_PANE', 'PATH', 'DISPLAY', 'WAYLAND_DISPLAY', 'XDG_RUNTIME_DIR', 'DBUS_SESSION_BUS_ADDRESS',
        'WORKSPACE_TMUX_SOCKET', 'CLAUDECODE', 'AGENT_PAIR_DIR', 'AGENT_PAIR_ROLE', 'FAKE_ROLE')


def hook_programs(settings):
    """Each hook command's environment prefix, program and where they lead: the program's real path, and for the
    Workspace's entry point the workspace.py and library generation its HOME selects."""
    found = []
    for event, groups in (settings.get('hooks') or {}).items():
        for group in groups:
            for hook in group.get('hooks') or []:
                words, env = shlex.split(hook.get('command') or ''), {}
                if words[:1] == ['env']:
                    words = words[1:]
                    while words and '=' in words[0] and not words[0].startswith(('/', '-')):
                        key, _, value = words.pop(0).partition('=')
                        env[key] = value
                program = words[0] if words else ''
                home = Path(env.get('HOME') or os.environ.get('HOME', ''))
                found.append({'event': event, 'env': env, 'program': program,
                              'resolved': os.path.realpath(shutil.which(program) or program) if program else '',
                              'workspace_py': os.path.realpath(home / '.local/share/workspace/workspace.py'),
                              'library': os.path.realpath(home / '.local/share/workbench/lib/current')})
    return found


def main():
    args = sys.argv[1:]
    settings = {}
    if '--settings' in args:
        at = args.index('--settings') + 1
        value = args[at]
        settings = json.loads(value if value.lstrip().startswith('{') else Path(value).read_text())
        args[at] = json.dumps(settings)
    log = Path(os.environ.get('FAKE_LOG') or '.')
    log.mkdir(parents=True, exist_ok=True)
    (log / 'launch.json').write_text(json.dumps({
        'argv': sys.argv[1:], 'cwd': os.getcwd(), 'env': {key: os.environ.get(key) for key in SEEN},
        'claude_code': sorted(key for key in os.environ if key.startswith('CLAUDE_CODE_')),
        'hooks': hook_programs(settings)}, indent=2) + '\n')
    if os.environ.get('FAKE_IMPORTS_DIALOG'):
        # As Claude does in a new project when the owner's CLAUDE.md imports a file from outside it: the start waits
        # for an answer, so no SessionStart comes until Enter keeps the default, "No".
        print('Allow external CLAUDE.md file imports?\n  ❯ No, disable external imports\n    Yes, allow external imports',
              flush=True)
        sys.stdin.readline()
        if os.environ['FAKE_IMPORTS_DIALOG'] == 'late':   # the first Enter came before the dialog listened: lost
            sys.stdin.readline()
        print('\x1b[2J\x1b[H', end='', flush=True)          # answered, the dialog leaves the screen
    os.execv(sys.executable, ['claude', str(FAKE), *args])


if __name__ == '__main__':
    main()
