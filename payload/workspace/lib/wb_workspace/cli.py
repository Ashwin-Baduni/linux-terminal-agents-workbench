"""Mouse-driven Ghostty/tmux workspace controls; no user paths run through a shell."""
# The docstring above is the program's own: `workspace-control --help` shows it (argparse reads __doc__).
from __future__ import annotations

import argparse
from pathlib import Path
import subprocess
import sys

from .appserver import AppServer
from .system import home_path
from .dialogs import dialog, error
from .storage import snapshot
from .restore import open_workspace
from .files import forget_click, render_preview
from .monitor import monitor, monitor_once
from .hooks import hook, shell_done, shell_start
from .actions import action, run_agent, show_history, sidebar


def plain_error(exc):
    """A failure in plain words for a box: no error number, no command line."""
    if isinstance(exc, OSError) and exc.strerror:
        return exc.strerror + (f': {home_path(str(exc.filename))}' if exc.filename else '')
    if isinstance(exc, subprocess.CalledProcessError):
        said = str(exc.stderr or '').strip().splitlines()
        program = Path(str(exc.cmd if isinstance(exc.cmd, str) else exc.cmd[0])).name
        return said[-1] if said else program + ' did not finish.'
    return str(exc)


def main(entry, load_menu):
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest='command', required=True)
    opening = sub.add_parser('open')
    opening.add_argument('folder', nargs='?')
    opening.add_argument('--pick', action='store_true')
    opening_mode = opening.add_mutually_exclusive_group()
    opening_mode.add_argument('--new', action='store_true')
    opening_mode.add_argument('--session')
    opening_mode.add_argument('--restore', metavar='KEY', help='Reopen a closed workspace')
    sub.add_parser('monitor')
    sub.add_parser('snapshot')
    sub.add_parser('hook')
    status = sub.add_parser('status-once')
    status.add_argument('--offline', action='store_true')
    acting = sub.add_parser('action')
    acting.add_argument('pane')
    acting.add_argument('name')
    runner = sub.add_parser('run-agent')
    runner.add_argument('agent', choices=('claude', 'codex'))
    runner.add_argument('mode', choices=('new', 'resume', 'continue'))
    runner.add_argument('--id', default='', help='The conversation to resume')
    runner.add_argument('--model', default='')
    runner.add_argument('--effort', default='')
    runner.add_argument('--keep-name', action='store_true')
    runner.add_argument('--quiet', action='store_true', help='No Codex update prompt (a reopened workspace)')
    bar = sub.add_parser('sidebar')
    for field in ('folder', 'selected', 'pane', 'instance'):
        bar.add_argument(field)
    renderer = sub.add_parser('render-preview')
    renderer.add_argument('path')
    starting = sub.add_parser('shell-start')
    starting.add_argument('pane')
    ending = sub.add_parser('shell-done')
    ending.add_argument('pane')
    ending.add_argument('code', type=int)
    telling = sub.add_parser('tell')   # one message box, for a caller that must not wait for its button
    telling.add_argument('text')
    history = sub.add_parser('show-history')
    history.add_argument('pane')
    for name in ('menu', 'menu-do'):  # The right-click menu (menu.py, 2026-12-09).
        menu_parser = sub.add_parser(name)
        menu_parser.add_argument('pane')
        menu_parser.add_argument('ctx', help='client,x,y of the right-click')
        menu_parser.add_argument('path', nargs='?', default='.')
    args = parser.parse_args()
    try:
        if args.command == 'open':
            open_workspace(args.folder, args.pick, args.new, args.session, args.restore)
        elif args.command == 'action':
            action(args.pane, args.name)
        elif args.command == 'run-agent':
            run_agent(args.agent, args.mode, args.id, args.model, args.effort, args.keep_name, args.quiet)
        elif args.command == 'sidebar':
            sidebar(args.folder, args.selected, args.pane, args.instance)
        elif args.command == 'render-preview':
            render_preview(args.path)
        elif args.command == 'shell-start':
            shell_start(args.pane)
        elif args.command == 'shell-done':
            shell_done(args.pane, args.code)
        elif args.command == 'tell':
            dialog('info', 'Workspace', args.text)
        elif args.command == 'show-history':
            show_history(args.pane)
        elif args.command in ('menu', 'menu-do'):
            menu = load_menu()
            if args.command == 'menu' and args.path == '.':
                forget_click(args.pane)   # only the binding opens the first list from here: a new click
            (menu.show if args.command == 'menu' else menu.do)(entry, args.pane, args.ctx, args.path)
        elif args.command == 'status-once':
            api = None if args.offline else AppServer()
            try:
                monitor_once(api)
            finally:
                if api:
                    api.close()
        else:
            {'monitor': monitor, 'snapshot': snapshot, 'hook': hook}[args.command]()
    except (ValueError, OSError, subprocess.SubprocessError) as exc:
        if args.command in ('hook', 'monitor', 'snapshot', 'shell-start', 'shell-done'):
            print(str(exc), file=sys.stderr)
        else:
            error(plain_error(exc))
        return 1
    return 0
