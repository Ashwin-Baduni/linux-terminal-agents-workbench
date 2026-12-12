"""What the agents' hooks and the shell report: pane states, and a joined Claude's turns passed to its relay."""
from __future__ import annotations

import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import time

from . import system
from .system import HOME, option, private_sockets, SEP, server, tmux
from .processes import foreign_agent, KNOWN_RELAYS, note_foreign, PAIR_ROLES, relay_rules
from .panes import set_status


def hook():
    """Claude events update only the matching workspace or private-tab pane; never alter prompts."""
    try:
        event = json.load(sys.stdin)
        target = os.environ.get('TMUX_PANE')
        if not target or not os.environ.get('TMUX'):
            return
        socket_name = os.environ['TMUX'].split(',')[0]
        expected = tmux('display-message', '-p', '#{socket_path}', check=False).stdout.strip()
        private = socket_name != expected
        if private and socket_name not in private_sockets():
            return
        with server(socket_name if private else system.SOCKET):
            stranger = foreign_agent(target)
            if stranger:
                # Another agent started inside this pane (it inherited TMUX_PANE): it must not label the pane or
                # speak for it to a pair. Checked before anything is changed.
                note_foreign(target, stranger)
                return
            option(target, '@workspace_agent', 'claude')
            # A background helper (subagent) reports its tool calls through these same hooks, marked
            # with agent_id. They keep the pane's label honest (work is going on) but say nothing about
            # the conversation itself: whether it is mid-turn, which transcript it writes, or what a pair sees.
            helper = bool(event.get('agent_id'))
            if event.get('transcript_path') and not helper:
                option(target, '@workspace_transcript', event['transcript_path'])
            name = event.get('hook_event_name')
            turn = None if helper or (name == 'SessionStart' and event.get('source') == 'compact') else TURN.get(name)
            if turn:
                # The conversation's own turn, for an agent pair deciding whether it may type in this pane.
                option(target, '@workspace_turn', turn)
                option(target, '@workspace_turn_at', f'{time.time():.1f}')
            mapping = {'SessionStart': 'Ready', 'UserPromptSubmit': 'Working', 'PreToolUse': 'Working',
                       'PermissionRequest': 'Permission required', 'Stop': 'Finished', 'StopFailure': 'Error', 'SessionEnd': 'Ready'}
            state = mapping.get(name)
            if name == 'Notification' and event.get('notification_type') == 'permission_prompt':
                state = 'Permission required'
            elif name == 'Notification' and event.get('notification_type') == 'elicitation_dialog':
                state = 'Clarification requested'
            if state:
                # Ordinary tabs keep their previous behavior: no desktop notifications.
                set_status(target, state, attention=not private)
            forward_to_pair(target, event)
    except (OSError, ValueError, subprocess.SubprocessError):
        pass


PAIR_EVENTS = ('UserPromptSubmit', 'Stop', 'StopFailure', 'SessionStart', 'SessionEnd')
# Whether Claude's conversation itself is in a turn. An interrupted turn (Esc) sends no Stop, so readers
# also look at @workspace_turn_at: a turn they cannot see on screen counts only while it is fresh.
TURN = {'UserPromptSubmit': 'working', 'PreToolUse': 'working', 'PermissionRequest': 'working',
        'Stop': 'idle', 'StopFailure': 'idle', 'SessionStart': 'idle', 'SessionEnd': 'idle'}


def forward_to_pair(target, event):
    """A Claude that joined an agent pair after it started reports its turns to the pair's relay:
    turn start and end, a failed turn, a cleared or compacted conversation, quitting, and each tool
    call as a heartbeat (a file the relay reads, not an event)."""
    name = event.get('hook_event_name')
    if os.environ.get('AGENT_PAIR_DIR') or name not in PAIR_EVENTS + ('PreToolUse',):
        return  # Agents launched by agent-pair report through their own hook.
    if event.get('agent_id') and name != 'PreToolUse':
        return  # A background helper's turn is not the agent's own; its tool calls still count as signs of life.
    values = tmux('display-message', '-p', '-t', target, '#{@pair_dir}' + SEP + '#{@pair_role}',
                  check=False).stdout.rstrip('\n').split(SEP)
    if len(values) != 2 or values[1] not in PAIR_ROLES or not Path(values[0], 'events').is_dir():
        return
    if relay_rules(values[0]) not in KNOWN_RELAYS:
        return  # Checked before anything is written: no heartbeat, claim, event or human-context for unknown rules.
    if name == 'PreToolUse':
        Path(values[0], 'heartbeat-' + values[1]).touch()
        # A message the orchestrator marked PAIR-NOW reaches Claude next to this tool call; never a helper's.
        urgent = None if event.get('agent_id') else take_urgent(values[0], values[1])
        if urgent:
            print(json.dumps({'hookSpecificOutput': {'hookEventName': 'PreToolUse', 'additionalContext': urgent}}))
        return
    # Its background work and own check-ins tell the relay that it will wake by itself, and which plain-text
    # prompts are its scheduled check-ins rather than the human typing.
    fields = ('hook_event_name', 'session_id', 'prompt', 'last_assistant_message', 'model', 'transcript_path',
              'source', 'reason', 'error', 'error_details', 'background_tasks', 'session_crons', 'prompt_id', 'effort')
    data = {key: event[key] for key in fields if event.get(key) is not None}
    data.update(role=values[1], time=time.time())
    events = Path(values[0], 'events')
    with tempfile.NamedTemporaryFile(mode='w', dir=events, prefix='.', delete=False) as file:
        json.dump(data, file, ensure_ascii=False)
        temp = Path(file.name)
    temp.replace(events / f'{time.time_ns()}-{values[1]}.json')
    if name == 'UserPromptSubmit' and event.get('prompt'):
        # What the human types carries a line saying where the agent's answer goes (agent-pair decides).
        try:
            context = subprocess.run([os.environ.get('WORKSPACE_AGENT_PAIR', str(HOME / '.local/bin/agent-pair')),
                                      'human-context', values[0], values[1]], input=event['prompt'], text=True,
                                     capture_output=True, timeout=5).stdout.strip()
        except (OSError, subprocess.SubprocessError):
            context = ''
        if context:
            print(json.dumps({'hookSpecificOutput': {'hookEventName': 'UserPromptSubmit', 'additionalContext': context}}))


def take_urgent(directory, role):
    """The pair's oldest unread urgent message for this agent, claimed so the relay never sends it as well
    (agent-pair claims one the same way)."""
    folder = Path(directory, 'urgent', role)
    for path in sorted(folder.glob('*.md')) if folder.is_dir() else []:
        taken = path.with_suffix('.read')
        try:
            path.rename(taken)
        except OSError:
            continue
        events = Path(directory, 'events')
        with tempfile.NamedTemporaryFile(mode='w', dir=events, prefix='.', delete=False) as file:
            json.dump({'hook_event_name': 'UrgentRead', 'file': taken.name, 'role': role, 'time': time.time()}, file)
            temp = Path(file.name)
        temp.replace(events / f'{time.time_ns()}-{role}.json')
        return taken.read_text()
    return None


def shell_start(target):
    if os.environ.get('TMUX', '').split(',')[0] != tmux('display-message', '-p', '#{socket_path}', check=False).stdout.strip():
        return
    option(target, '@workspace_started', str(time.time()))
    set_status(target, 'Working')


def shell_done(target, code):
    if os.environ.get('TMUX', '').split(',')[0] != tmux('display-message', '-p', '#{socket_path}', check=False).stdout.strip():
        return
    value = tmux('show-option', '-p', '-v', '-t', target, '@workspace_started', check=False).stdout.strip()
    elapsed = time.time() - float(value) if value else 0
    option(target, '@workspace_started', '')
    set_status(target, ('Error' if code else 'Finished') if elapsed >= 10 else 'Ready', attention=elapsed >= 10)
