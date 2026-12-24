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
from .processes import foreign_agent, KNOWN_RELAYS, note_foreign, PAIR_ROLES, power_action, relay_rules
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
            # A relay member's command to power the PC off is refused for every Claude whose hook fires in the pane: its
            # own agent, a helper, and an agent started inside it (so before the stranger's early return).
            refused = refuse_power_off(target, event)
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
            if not refused:
                forward_to_pair(target, event)   # a refused call claims no urgent message: one object per hook run
    except (OSError, ValueError, subprocess.SubprocessError):
        pass


# The event that tells a relay one of its members had a command refused, and the words the agent reads. The relay reads
# the same name and fields (wb_relay.shared.pair_text REFUSED_EVENT; tests/relay/runtime/test_hooks.py keeps them equal).
REFUSED_EVENT = 'PowerCommandRefused'
REFUSAL = ('Not run: this pane is in a relay, and a relay member never powers off, restarts or suspends the PC, logs '
           'the human out, or switches the PC shutdown on. Other agents may still be working. The human decides it with '
           '"Shut down the PC when relays finish"; the relay then powers the PC off itself, once no relay is still '
           'working and the Workspace is saved. If the human asked you for it, tell them that switch does it.')


def refuse_power_off(target, event):
    """Refuse a shell command of a relay member's that would power the PC off, restart or suspend it, log the person
    out or switch the relay's PC shutdown on (decision: relay-power-off-guard). True when refused. The command is
    decided first, so an ordinary tool call reads nothing more; an error while deciding or reading the relay lets the
    call through, as every hook here does. The refusal is printed before the relay is told, so an error while telling
    it changes nothing. A guard against a forgetful agent, never a sandbox (processes.power_action says what it
    misses)."""
    try:
        if event.get('hook_event_name') != 'PreToolUse' or event.get('tool_name') != 'Bash':
            return False
        command = (event.get('tool_input') or {}).get('command')
        action = power_action(command) if isinstance(command, str) else None
        directory, role = relay_member(target) if action else (None, '')
    except Exception:   # a broken guard must not stop every tool call of a night's relay
        return False
    if not directory:
        return False
    print(json.dumps({'hookSpecificOutput': {'hookEventName': 'PreToolUse', 'permissionDecision': 'deny',
                                             'permissionDecisionReason': REFUSAL}}), flush=True)
    if role:
        try:
            report_refusal(directory, role, action)
        except Exception:   # the refusal already stands
            pass
    return True


def relay_member(target):
    """(folder, role) of the running relay whose member runs in this pane, else (None, ''). The pane's @pair_dir wins
    over the launch environment's AGENT_PAIR_DIR, as the relay's own hook_target() reads it: an agent started for an
    earlier relay now in a pane of another belongs to the pane's. The role is the pane's, or the environment's when it
    names the same folder; '' when unknown (the call is still refused, and the relay is not told)."""
    values = tmux('display-message', '-p', '-t', target, '#{@pair_dir}' + SEP + '#{@pair_role}',
                  check=False).stdout.rstrip('\n').split(SEP)
    pane_dir, pane_role = values if len(values) == 2 else ('', '')
    env_dir, env_role = os.environ.get('AGENT_PAIR_DIR') or '', os.environ.get('AGENT_PAIR_ROLE') or ''
    directory = pane_dir or env_dir
    role = pane_role if pane_dir and pane_role else env_role if env_dir == directory else ''
    if not directory or not running_relay(directory):
        return None, ''
    return directory, role if role in PAIR_ROLES else ''


def running_relay(directory):
    """Whether a relay folder is a relay that runs: there, under rules these hooks know, and not stopped. A folder with
    no status.json yet is a relay still starting. Read only: a folder under unknown rules stays as it was."""
    folder = Path(directory)
    if not folder.is_dir() or relay_rules(folder) not in KNOWN_RELAYS:
        return False
    try:
        status = json.loads((folder / 'status.json').read_text())
    except FileNotFoundError:
        return True
    return isinstance(status, dict) and status.get('mode') != 'stopped'


def report_refusal(directory, role, action):
    """One event in the relay's input folder: the role and the action's key (processes.POWER_ACTIONS), never the command.
    Written atomically, under a name no second refusal shares (the time and this process)."""
    events = Path(directory, 'events')
    with tempfile.NamedTemporaryFile(mode='w', dir=events, prefix='.', delete=False) as file:
        json.dump({'hook_event_name': REFUSED_EVENT, 'role': role, 'action': action, 'time': time.time()}, file)
        temp = Path(file.name)
    temp.replace(events / f'{time.time_ns()}-{role}-{os.getpid()}.json')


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
    if os.environ.get('WB_RELAY_PIN_PROBLEM'):
        return  # its relay's release is not installed: nothing is written for it (decision: relays-keep-their-release)
    if event.get('agent_id') and name != 'PreToolUse':
        return  # A background helper's turn is not the agent's own; its tool calls still count as signs of life.
    values = tmux('display-message', '-p', '-t', target, '#{@pair_dir}' + SEP + '#{@pair_role}',
                  check=False).stdout.rstrip('\n').split(SEP)
    if len(values) != 2 or values[1] not in PAIR_ROLES or not Path(values[0], 'events').is_dir():
        return
    rules = relay_rules(values[0])
    if rules not in KNOWN_RELAYS:
        return  # Checked before anything is written: no heartbeat, claim, event or human-context for unknown rules.
    if name == 'PreToolUse':
        Path(values[0], 'heartbeat-' + values[1]).touch()
        # A message the orchestrator marked PAIR-NOW reaches Claude next to this tool call; never a helper's.
        if event.get('agent_id'):
            return
        if rules[1] == 4:
            # Version 4: only a tool call of the turn the offer is bound to claims it; handed over first, marked read
            # after, so a hook stopped between leaves the message uncertain (claimed, no read mark) rather than counted
            # as read without reaching Claude.
            taken = claim_urgent(values[0], values[1], event)
            if taken:
                print(json.dumps({'hookSpecificOutput': {'hookEventName': 'PreToolUse',
                                                         'additionalContext': taken.read_text()}}), flush=True)
                mark_read(values[0], values[1], taken.name)
            return
        urgent = take_urgent(values[0], values[1])
        if urgent:
            print(json.dumps({'hookSpecificOutput': {'hookEventName': 'PreToolUse', 'additionalContext': urgent}}))
        return
    # Its background work and own check-ins tell the relay that it will wake by itself, and which plain-text
    # prompts are its scheduled check-ins rather than the human typing. The session, prompt and turn ids say which
    # turn an event belongs to: a version 4 relay settles a delivery only on the turn its prompt carried.
    fields = ('hook_event_name', 'session_id', 'turn_id', 'prompt', 'last_assistant_message', 'model', 'transcript_path',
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
    taken = claim_urgent(directory, role)
    if taken is None:
        return None
    mark_read(directory, role, taken.name)
    return taken.read_text()


def claim_urgent(directory, role, event=None):
    """The pair's oldest unread urgent message for this agent (its claimed file), claimed by an atomic rename: the
    relay takes an unread one back the same way, so exactly one of them wins. None when there is none. event: a version
    4 tool call, which claims only an offer bound to its own turn (urgent_bound)."""
    folder = Path(directory, 'urgent', role)
    for path in sorted(folder.glob('*.md')) if folder.is_dir() else []:
        if event is not None and not urgent_bound(path, event):
            continue
        taken = path.with_suffix('.read')
        try:
            path.rename(taken)
        except OSError:
            continue
        return taken
    return None


def urgent_bound(path, event):
    """Whether a tool call belongs to the turn a version 4 urgent offer is bound to (its <id>.json beside it): the same
    session, at least one id the offer names (turn id, prompt id) carried and matched by the call, and no id both carry
    that differs. A heartbeat, an offer naming neither or one without its binding is claimed by nobody. The relay's own
    hook reads the same file the same way (wb_relay.shared.hooks)."""
    if event.get('heartbeat'):
        return False
    try:
        bound = json.loads(path.with_suffix('.json').read_text())
    except (OSError, ValueError):
        return False
    if not isinstance(bound, dict) or str(bound.get('session') or '') != str(event.get('session_id') or ''):
        return False
    matched = False
    for key in ('turn_id', 'prompt_id'):
        mine, theirs = str(bound.get(key) or ''), str(event.get(key) or '')
        if mine and theirs:
            if mine != theirs:
                return False   # one contradiction is enough, whatever else matches
            matched = True
    return matched


def mark_read(directory, role, name):
    """The event that tells the relay a claimed urgent message was handed to the agent."""
    events = Path(directory, 'events')
    with tempfile.NamedTemporaryFile(mode='w', dir=events, prefix='.', delete=False) as file:
        json.dump({'hook_event_name': 'UrgentRead', 'file': name, 'role': role, 'time': time.time()}, file)
        temp = Path(file.name)
    temp.replace(events / f'{time.time_ns()}-{role}.json')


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
