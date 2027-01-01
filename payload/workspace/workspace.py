#!/usr/bin/env python3
"""Mouse-driven Ghostty/tmux workspace controls; no user paths run through a shell."""
from __future__ import annotations

# The package wb_workspace holds the code; this file is the entry point every caller uses. Its imports
# come after the library folder is found, and re-export the names the single file had.
# ruff: noqa: E402, F401

import os as _os
import sys as _sys


# --- The relay pin (decision: relays-keep-their-release). This block is the same in payload/agents/bin/agent-pair and
# payload/workspace/workspace.py (tests/installer/test_relay_pins.py keeps it so): standard library only, run before
# any import of the library, so a relay started under one release keeps running that release's code. ---
def _library(argv, environ, scan):
    """(the library folder to import from, a problem or ''). The generation a version 4 relay's config pins, when the
    command is about that relay; else lib/current. scan: any argument that is a relay folder names the relay (agent-pair);
    otherwise only a hook's pane does (the Workspace). A pin that cannot be honoured gives the problem, never the
    current release in its place: the caller refuses, or writes nothing for that relay."""
    import json as _json
    import re as _re
    import subprocess as _subprocess
    lib = _os.path.expanduser('~/.local/share/workbench/lib')
    current = _os.path.join(lib, 'current')
    default = _os.path.realpath(current) if _os.path.lexists(current) else lib
    command, folder = (argv[1] if len(argv) > 1 else ''), ''
    # agent-pair's commands about one relay folder, named on the command line (cli.py; the test checks the parser)
    named = ('relay', 'run-agent', 'revive', 'human-context', 'status', 'control', 'move-relay', 'view', 'pause',
             'resume', 'skip', 'stop', 'end', 'cancel-shutdown')
    for arg in (argv[2:] if scan and command in named else ()):
        if not arg.startswith('-') and _os.path.isfile(_os.path.join(arg, 'config.json')):
            folder = arg
            break
    if not folder and command in (('hook', 'status', 'action') if scan else ('hook',)):
        socket, pane = environ.get('TMUX', '').split(',')[0], environ.get('TMUX_PANE', '')
        if socket and pane:   # the pane's relay first, then the launch environment
            try:
                folder = _subprocess.run(['tmux', '-S', socket, 'display-message', '-p', '-t', pane, '#{@pair_dir}'],
                                         capture_output=True, text=True, timeout=5).stdout.strip()
            except (OSError, _subprocess.SubprocessError):
                folder = ''
        folder = folder or environ.get('AGENT_PAIR_DIR', '')
    if not folder:
        return default, ''
    try:
        with open(_os.path.join(folder, 'config.json'), encoding='utf-8') as file:
            record = _json.load(file).get('release')
    except (OSError, ValueError, AttributeError):
        return default, ''
    if not isinstance(record, dict):
        return default, ''   # a relay saved before pins, or a legacy one: the current release, as before
    if not isinstance(record.get('pin'), int) or record['pin'] > 1:
        return default, f'the relay in {folder} has a release record this program cannot read'
    name = record.get('generation') or ''
    if not name:
        return default, ''   # started from a checkout (a test or a scripted run): it follows lib/current
    path = _os.path.join(lib, str(name))
    if _re.fullmatch(r'gen-[0-9a-f]{16}', str(name)) and _os.path.isdir(path) and not _os.path.islink(path):
        return path, ''
    return default, (f"the relay in {folder} runs on release {record.get('label') or '?'} (library {name}), which "
                     'is not installed here')
# --- end of the relay pin block ---


# A hook of a pane in a relay runs that relay's release (a joined Claude's second entrance); every other command, and a
# hook whose relay's release is missing, the current one. The problem tells hooks.forward_to_pair to write nothing.
_FOLDER, _PROBLEM = _library(_sys.argv, _os.environ, scan=False)
if _PROBLEM:
    _os.environ['WB_RELAY_PIN_PROBLEM'] = _PROBLEM
_sys.path.insert(0, _FOLDER)

import argparse
import base64
import contextlib
import fcntl
import hashlib
import html
import importlib.util
import json
import os
from pathlib import Path
import re
import shlex
import shutil
import socket
import struct
import subprocess
import sys
import tempfile
import time
import uuid

# Every name of the single file, for the programs and tests that load this one: the menu (it gets this module
# as `ws`), open-path and the relay. SOCKET is read from wb_workspace.system at call time (__getattr__ below).
from wb_workspace import system
from wb_workspace.system import (
    atomic_json, CLAUDE_HOME, clean, CODEX_HOME, CONFIG, HOME, home_path, LISTBOX, option, private_agent,
    private_sockets, records, run, SELF, SEP, server, spawn, STATE, THEME, tmux, YA)
from wb_workspace.appserver import AppServer, CODEX_DAEMON_DIR
from wb_workspace.session_files import (
    claude_transcript, codex_session, CODEX_SESSIONS, conversation_of, open_session_file, open_session_files,
    SESSION_ID)
from wb_workspace.processes import (
    agent_process, AGENTS, calling_agent_pid, EFFORT_LEVELS, foreign_agent, launch_options, MODEL, note_foreign,
    PAIR_ROLES, pane_agent_pid, process_name, shell_idle)
from wb_workspace.panes import (
    agent_name_lock, ASKING, free_label, label_number, new_agent_pane, new_pane, next_agent_name, notify,
    number_workspaces, pane, panes, refresh_titles, sessions, set_status, TITLE_STATES, TOOL_PANES, tool_window,
    TOOL_WINDOWS, workspace_label)
from wb_workspace.dialogs import (
    _load_palette, active_label, ago, choose, Coloured, dialog, error, grey, info, last_used, markup, markup_lines,
    own_dialog, PALETTE, pick_folder, themed)
from wb_workspace.layout import grow, LAYOUT_CELL, LAYOUT_ID, layout_text, leaves, parse_layout, prune
from wb_workspace.storage import (
    _written, capture, catalog, describe_pane, legacy_relay, member_agent, PAIR_ORDER, pair_part, PLACEHOLDER,
    read_record, RECENT, relay_members, remember, save_records, saved_folder, saved_workspaces, snapshot,
    starting_agent, system_stopping, VIEWERS)
from wb_workspace.restore import (
    build, close_session, closed_row, ensure_session, HINT, new_folder, open_workspace, parent, picker,
    restore_workspace, revive_pair, run_command, tell_relay_not_back, workspace_args, workspace_entries)
from wb_workspace.transcripts import (
    claude_conversation, claude_prompt, CLAUDE_TOOLS, codex_conversation, codex_entries, copy_everything,
    extract_item, HIDDEN_TOOLS, IMAGE_FILE, IMAGE_PATH, output_text, render_conversation, tidy, tool_line)
from wb_workspace.files import (
    clicked_reference, clicked_target, find_file, git_root, open_choice, open_file, pane_output, parse_reference,
    preview, read_click, read_target, render_preview, review, stored_target, worktree)
from wb_workspace.monitor import codex_title_name, monitor, monitor_once, monitor_pane, runs_codex, status_for_thread
from wb_workspace.hooks import forward_to_pair, hook, PAIR_EVENTS, shell_done, shell_start, take_urgent, TURN
from wb_workspace.actions import (
    action, layout, relay_view, reset_layout, resources, run_agent, show_history, sidebar, start_agent)
from wb_workspace.cli import main as _main


def __getattr__(name):
    """SOCKET, read from wb_workspace.system at call time: server() there points it at another server for a while."""
    if name == 'SOCKET':
        return system.SOCKET
    raise AttributeError(f'module {__name__!r} has no attribute {name!r}')


def __dir__():
    return sorted([*globals(), 'SOCKET'])


def _load_menu():
    """The right-click menu, the file beside this one; it gets this module as `ws`."""
    sys.path.insert(0, str(Path(__file__).resolve().parent))
    import menu
    return menu


def main():
    return _main(sys.modules[__name__], _load_menu)


if __name__ == '__main__':
    sys.exit(main())
