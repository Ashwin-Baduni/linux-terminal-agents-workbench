"""What runs in a fresh process for every event of a member's agent: the hook (agent-pair hook) that files the
event for the relay, hands over an urgent message, and adds a line to what the human types saying where the answer
goes (human_context); which relay a hook reports to, and another agent inside a member's pane."""
from __future__ import annotations

import contextlib
import json
import os
from pathlib import Path
import sys

from .. import system
from ..dispatch import policy_for
from ..models import ACTIVITY
from ..system import Late, SEP, heartbeat, read_json, saved_config, workspace, write_event
from .grammar import AUTOMATIC, RELAYED
from .pair_text import HUMAN_CONTEXT, RULES
from .settings import HOOK_ROLES, MEMBER_ROLES, ROLES, relay_shape

print = Late(system, 'print')
run = Late(system, 'run')
time = Late(system, 'time')


def hook_target():
    """The pair this agent's pane belongs to now. Pane options win over the launch environment,
    so an agent paired again reports to its new pair and never to one that has finished."""
    env_dir, env_role = os.environ.get('AGENT_PAIR_DIR'), os.environ.get('AGENT_PAIR_ROLE')
    socket_path, pane = os.environ.get('TMUX', '').split(',')[0], os.environ.get('TMUX_PANE')
    if socket_path and pane:
        result = run(['tmux', '-S', socket_path, 'display-message', '-p', '-t', pane,
                      '#{@pair_dir}' + SEP + '#{@pair_role}'], check=False)
        values = result.stdout.rstrip('\n').split(SEP)
        if result.returncode == 0 and len(values) == 2:
            if values[0] and values[1] in HOOK_ROLES:
                return values
            if values[0] and values[0] != env_dir:
                return None, None  # The pane now belongs to a different pair.
    # A just-launched agent can report before its pane is labelled; a finished pair hears nothing more.
    if env_dir and read_json(Path(env_dir) / 'status.json', {}).get('mode') == 'stopped':
        return None, None
    return env_dir, env_role


def foreign_caller():
    """The pid of the agent running this hook when it is not the pane's own agent (one it started inside the pane,
    which inherited TMUX_PANE), else None. Uses the Workspace's process checks; never blocks when unsure."""
    socket_path, pane = os.environ.get('TMUX', '').split(',')[0], os.environ.get('TMUX_PANE')
    if not socket_path or not pane:
        return None
    try:
        module = workspace()
        pane_pid = run(['tmux', '-S', socket_path, 'display-message', '-p', '-t', pane, '#{pane_pid}'],
                       check=False).stdout.strip()
        own = module.pane_agent_pid(pane_pid) if pane_pid.isdigit() else None
        mine = module.calling_agent_pid()
    except (OSError, ImportError, SyntaxError, AttributeError):
        return None
    return mine if own and mine and own != mine else None


def hook():
    """Turn-start/turn-end hook for both agents. Silent, and never blocks the agent."""
    try:
        data = json.load(sys.stdin)
    except ValueError:
        return
    if not isinstance(data, dict):
        return
    directory, role = hook_target()
    if not directory or role not in HOOK_ROLES:
        return
    config = saved_config(directory)
    try:
        if config is None:
            raise ValueError('the config cannot be read')
        policy = policy_for(config)
    except ValueError:
        # Rules this program does not run (a relay saved by a newer agent-pair), or a config that exists but cannot be
        # read (no permission, damaged): checked before anything is written, so its folder stays exactly as it was: no
        # event, heartbeat, urgent claim or foreign-agent mark (review finding 8). No config at all is a pair's.
        return
    stranger = foreign_caller()
    if stranger:
        # Another agent started inside a member's pane speaks for nobody (see foreign_agent()).
        marker = Path(directory) / f'foreign-{role}-{stranger}.json'
        if not marker.exists():
            with contextlib.suppress(OSError):
                marker.write_text(json.dumps({'pid': stranger, 'role': role, 'time': time.time(), 'command': ' '.join(
                    Path('/proc', str(stranger), 'cmdline').read_bytes().decode(errors='replace').split('\0'))[:400]}))
        return
    name = data.get('hook_event_name')
    if name in ACTIVITY:
        heartbeat(directory, role)
        # A message the orchestrator marked PAIR-NOW reaches the agent next to its tool result; never a
        # background helper's, whose context it would land in.
        if getattr(policy, 'OWNS_DELIVERY', False):
            hand_urgent(directory, role, name, data)
            return
        urgent = None if data.get('agent_id') else take_urgent(directory, role)
        if urgent:
            print(json.dumps({'hookSpecificOutput': {'hookEventName': name, 'additionalContext': urgent}}))
        return
    if data.get('agent_id'):
        return  # A background helper's own turn (or its error) is not the agent's.
    write_event(directory, role, {key: data.get(key) for key in EVENT_FIELDS if data.get(key) is not None})
    context = human_context(directory, role, data.get('prompt') or '') if name == 'UserPromptSubmit' else None
    if context:
        print(json.dumps({'hookSpecificOutput': {'hookEventName': name, 'additionalContext': context}}))


def human_context(directory, role, prompt):
    """The line added to a message the human typed to an agent of a running pair, saying where its answer goes; None
    for the relay's own messages, the agent's own notices, the task, and a message typed while a turn runs (whose
    answer may go either way)."""
    if role not in MEMBER_ROLES:
        return None
    text = prompt.strip()
    if not text or RELAYED.search(text[:400]) or AUTOMATIC.match(text):
        return None
    status = read_json(Path(directory) / 'status.json', {})
    if status.get('mode') not in ('running', 'paused', 'waiting') or not status.get(role + '_ready'):
        return None
    # Version 4 from revision 6: the task and an answer from the human reach a member under the relay's own envelope, so
    # they are not what someone typed to it (decision: rules-revision-6). Anchored at the start: quoting one is typing.
    if isinstance(status.get('v4_rules'), int) and status['v4_rules'] >= 6 and text.startswith(f'[human → {role} · '):
        return None
    if (status.get('sides') or {}).get(role) == 'working' or text in (status.get('crons') or {}).get(role, []):
        return None
    if not isinstance(status.get('rules'), int) or status['rules'] < RULES:
        return None  # A pair still run by an older relay sends the orchestrator's answers on: the line would be wrong.
    config = saved_config(directory)
    if config is None:
        return None  # A config that cannot be read: its rules are unknown.
    shape = relay_shape(config)
    try:
        policy = policy_for(config)
    except ValueError:
        return None  # Rules this program does not run: no line rather than a wrong one.
    if shape == 'four' or getattr(policy, 'OWNS_DELIVERY', False):
        # Private, unless it asks for a pause (PAIR-PAUSE); in the words of the relay's own version (version 3 says
        # how an addressed part still leaves; the version 2 line was used for both, audit finding 10). Version 4 has
        # one line for both shapes.
        return policy.human_line(role, text, status)
    if shape != 'pair' or role not in ROLES:
        return None  # Both shapes have a coder; these words are the pair's (Codex's review).
    if role == 'orchestrator' and not status.get('round'):
        return None
    return HUMAN_CONTEXT[role]


EVENT_FIELDS = ('hook_event_name', 'session_id', 'turn_id', 'prompt', 'last_assistant_message', 'model', 'transcript_path',
                'source', 'reason', 'error', 'error_details', 'background_tasks', 'session_crons', 'prompt_id', 'effort')


def take_urgent(directory, role):
    """The oldest urgent message waiting for this agent, claimed so that the relay never sends it as well."""
    folder = Path(directory) / 'urgent' / role
    for path in sorted(folder.glob('*.md')) if folder.is_dir() else []:
        taken = path.with_suffix('.read')
        try:
            path.rename(taken)  # Atomic: the relay claims an unread message the same way, so one of them wins.
        except OSError:
            continue
        write_event(directory, role, {'hook_event_name': 'UrgentRead', 'file': taken.name})
        return taken.read_text()
    return None


def hand_urgent(directory, role, name, data):
    """Version 4: the urgent message the relay offered to this agent's running turn, claimed atomically, handed over,
    and only then marked read. A hook stopped between the two leaves a claimed message with no read mark, which the
    relay reports as uncertain; marking it first could count a message as read that never reached the agent. Only a tool
    hook of the turn the offer is bound to may claim it (urgent_bound), and never a heartbeat, which hands nothing over."""
    if data.get('agent_id') or data.get('heartbeat'):
        return  # A helper's tool call (its context, not the agent's), or a heartbeat whose answer nobody reads.
    folder = Path(directory) / 'urgent' / role
    for path in sorted(folder.glob('*.md')) if folder.is_dir() else []:
        if not urgent_bound(path, data):
            continue
        taken = path.with_suffix('.read')
        try:
            path.rename(taken)
            text = taken.read_text()
        except OSError:
            continue
        print(json.dumps({'hookSpecificOutput': {'hookEventName': name, 'additionalContext': text}}), flush=True)
        write_event(directory, role, {'hook_event_name': 'UrgentRead', 'file': taken.name})
        return


def urgent_bound(path, data):
    """Whether a tool hook's event belongs to the turn a version 4 urgent offer is bound to (its <id>.json beside it):
    the same session, at least one id the offer names (turn id, prompt id) carried and matched by the event, and no id
    both carry that differs. An offer naming neither, or with no binding, is claimed by nobody: the relay then gives
    the message in the next delivery. The Workspace's hook has the same rule (wb_workspace.hooks)."""
    bound = read_json(path.with_suffix('.json'), None)
    if not isinstance(bound, dict) or str(bound.get('session') or '') != str(data.get('session_id') or ''):
        return False
    matched = False
    for key in ('turn_id', 'prompt_id'):
        mine, theirs = str(bound.get(key) or ''), str(data.get(key) or '')
        if mine and theirs:
            if mine != theirs:
                return False   # one contradiction is enough, whatever else matches
            matched = True
    return matched
