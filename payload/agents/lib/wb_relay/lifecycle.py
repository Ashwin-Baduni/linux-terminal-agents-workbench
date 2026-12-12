"""A relay's life outside its own process: starting a pair in a new window (create), pairing agents already running
(join, join_four), ending it (end), bringing it back paused when the Workspace reopens (revive), attaching to its
window, and the run-agent wrapper each launched member runs in."""
from __future__ import annotations

import fcntl
import os
from pathlib import Path
import shlex
import subprocess
import sys
import uuid

from . import panes
from . import shutdown
from . import system
from .dispatch import policy_for, setup_text
from .legacy.four3_route import FOUR_PROTOCOL, NEW_CONTROLS
from .legacy.grammar import header
from .legacy.pair_policy import PairPolicy
from .legacy.pair_text import AWAY_NOTE, HANDSHAKE, NEW_ORCHESTRATOR
from .legacy.settings import LEAD, ROLES, SHAPE_ORDER, relay_members
from .models import agent_command, describe
from .panes import free_number, label_pair, name_agent, new_agent_pane, on_screen_question, place_relay, relay_position, release, send_control
from .system import BIN, CONFIG, Late, SOCKET, STATE, atomic_json, conversation, read_json, write_event

option = Late(system, 'option')
pane_info = Late(panes, 'pane_info')
running_agent = Late(panes, 'running_agent')
set_shutdown = Late(shutdown, 'set_shutdown')
shutdown_plan = Late(shutdown, 'shutdown_plan')
spawn = Late(system, 'spawn')
time = Late(system, 'time')
tmux = Late(system, 'tmux')
window_panes = Late(panes, 'window_panes')


# --- starting a pair -------------------------------------------------------

def create(folder, orchestrator, coder, task='', session=None, shutdown=None):
    """Write the pair folder and open its window; returns (pair folder, session id). shutdown: True or False sets the
    PC-wide shutdown for every pair, None leaves it as it is."""
    folder = str(Path(folder).resolve(strict=True))
    if not Path(folder).is_dir() or any(c in folder for c in '\n\r\x1f'):
        raise ValueError('Choose a folder with a single-line path.')
    identifier = time.strftime('%Y%m%d-%H%M%S-') + uuid.uuid4().hex[:6]
    directory = STATE / 'pairs' / identifier
    (directory / 'events').mkdir(parents=True)
    specs = {'orchestrator': orchestrator, 'coder': coder}
    task = task.strip()
    prompts = {'orchestrator': header('relay', 'orchestrator', 'task from the human') + '\n\n' + task if task else '',
               'coder': HANDSHAKE}
    if shutdown is not None:
        set_shutdown(shutdown, by=identifier, reason='chosen when starting a pair')
    # shape and order: the relay's members come from its config; a config without them is a pair too.
    config = {'id': identifier, 'shape': 'pair', 'order': list(ROLES), 'folder': folder, 'task': task, 'roles': {},
              'shutdown': shutdown_plan()['on']}
    for role in ROLES:
        other = PairPolicy.partner(role)
        config['roles'][role] = {**specs[role], 'label': describe(specs[role]),
                                 'command': agent_command(specs[role], role, folder, describe(specs[other]), prompts[role])}
    atomic_json(directory / 'config.json', config)
    if task:
        conversation(directory, 'You → Orchestrator (task)', task)

    def command(*args):
        return shlex.join([sys.executable, str(BIN), *args, str(directory)])

    if session:
        orchestrator_pane = tmux('new-window', '-P', '-F', '#{pane_id}', '-t', session + ':', '-n', 'Pair',
                                 '-c', folder, command('run-agent', '--role', 'orchestrator')).stdout.strip()
    else:
        name = 'pair-' + identifier
        orchestrator_pane = tmux('-f', CONFIG, 'new-session', '-d', '-P', '-F', '#{pane_id}', '-s', name, '-n', 'Pair',
                                 '-c', folder, '-x', '200', '-y', '50', command('run-agent', '--role', 'orchestrator')).stdout.strip()
        session = tmux('display-message', '-p', '-t', orchestrator_pane, '#{session_id}').stdout.strip()
        tmux('set-option', '-t', session, '@workspace_path', folder)
        tmux('set-option', '-t', session, '@workspace_label', 'Pair ' + str(free_number()))
    coder_pane = tmux('split-window', '-h', '-P', '-F', '#{pane_id}', '-t', orchestrator_pane, '-c', folder,
                      command('run-agent', '--role', 'coder')).stdout.strip()
    config['panes'] = {'orchestrator': orchestrator_pane, 'coder': coder_pane}
    config['session'] = session
    atomic_json(directory / 'config.json', config)
    window = tmux('display-message', '-p', '-t', orchestrator_pane, '#{window_id}').stdout.strip()
    config['relay_position'] = relay_position()
    relay_pane = place_relay(window, orchestrator_pane, folder, command('relay'), config['relay_position'])
    for role, identifier_ in config['panes'].items():
        name_agent(identifier_)
        option(identifier_, '@role_label', role.title())  # The pane label shows the role in its colour.
        option(identifier_, 'allow-passthrough', 'on')
    option(relay_pane, '@name', 'Relay')
    for identifier_ in (orchestrator_pane, coder_pane, relay_pane):
        option(identifier_, '@pair_dir', directory)
    config['relay_pane'] = relay_pane
    atomic_json(directory / 'config.json', config)
    label_pair(directory, config)
    tmux('select-pane', '-t', orchestrator_pane)
    return directory, session


# --- pairing agents that are already running ---------------------------------

def join(sides, task='', shutdown=None):
    """Pair agents already running in one window, one pairing at a time (two dialogs open at once could
    both see the same free agent and pair it twice); the panes are checked again inside the lock."""
    STATE.mkdir(parents=True, exist_ok=True)
    with (STATE / 'join.lock').open('a') as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        return join_locked(sides, task, shutdown)


def join_four(panes, task, shutdown=None):
    """Four agents already running in one window become one relay (orchestrator, researcher, auditor, coder), under
    the same pairing lock as a pair."""
    STATE.mkdir(parents=True, exist_ok=True)
    with (STATE / 'join.lock').open('a') as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        return join_four_locked(panes, task, shutdown)


def join_four_locked(panes, task, shutdown=None):
    """The four-agent relay: one window, four running agents (Claude or Codex), their conversations carried over; each
    gets the relay brief as its first message and the task goes to the orchestrator once all four replied READY.
    panes: {role: pane id} for every role. Returns the relay folder (STATE/pairs/<id>, config shape 'four')."""
    order = SHAPE_ORDER['four']
    task = (task or '').strip()
    policy_for({'shape': 'four', 'protocol': FOUR_PROTOCOL})  # A new relay runs only rules this program has.
    if set(panes) != set(order) or not all(panes.values()):
        raise ValueError('Four agents need one running pane each: orchestrator, researcher, auditor and coder.')
    if not task and FOUR_PROTOCOL == 2:
        raise ValueError('Four agents need a task (--task).')  # Version 3 may start without one (the owner's request).
    if len(set(panes.values())) != len(order):
        raise ValueError('Choose four different agents.')
    infos = {role: pane_info(panes[role]) for role in order}
    for role in order:
        info = infos[role]
        name = info['@name'] or info['pane_id'] or panes[role]
        if not info['pane_id']:
            raise ValueError(f'{panes[role]} is not an open pane.')
        if not running_agent(info):
            raise ValueError(name + ' is not running Claude or Codex.')
        if info['@pair_dir']:
            raise ValueError(name + ' is already in a relay.')
        question = on_screen_question(panes[role])
        if question:
            raise ValueError(f'{name} is showing a question ("{question}"). Answer it in that pane first: the brief '
                             'would be typed into it.')
    if len({info['window_id'] for info in infos.values()}) != 1:
        raise ValueError('The four agents must be in one window.')
    lead = infos[LEAD]
    folder, window, session = lead['pane_current_path'], lead['window_id'], lead['session_id']
    identifier = time.strftime('%Y%m%d-%H%M%S-') + uuid.uuid4().hex[:6]
    directory = STATE / 'pairs' / identifier
    (directory / 'events').mkdir(parents=True)
    if shutdown is not None:
        set_shutdown(shutdown, by=identifier, reason='chosen when starting four agents')
    config = {'id': identifier, 'shape': 'four', 'protocol': FOUR_PROTOCOL, 'order': list(order), 'folder': folder, 'task': task,
              'joined': True, 'shutdown': shutdown_plan()['on'], 'session': session, 'roles': {}, 'setup': {}}
    if FOUR_PROTOCOL == 3:
        config['controls'] = str(NEW_CONTROLS)  # The folder its briefs name, for the life of the relay.
    for role in order:
        agent, name = running_agent(infos[role]), infos[role]['@name'] or infos[role]['pane_id']
        config['roles'][role] = {'agent': agent, 'model': '', 'effort': '', 'label': agent.title() + ' · ' + name,
                                 'name': name, 'attached': True, 'token': identifier + ':' + role,
                                 'old_name': infos[role]['@name'], 'handshake': False,
                                 'hooked': bool(tmux('show-option', '-p', '-v', '-t', panes[role], '@pair_launched',
                                                     check=False).stdout.strip())}
    for role in order:
        config['setup'][role] = setup_text(config, role)
    config['panes'] = dict(panes)
    atomic_json(directory / 'config.json', config)
    relay_pane = None
    try:
        # Options go on before the relay starts, so Claude's workspace hook already forwards the first turn.
        for role in order:
            option(panes[role], '@pair_dir', directory)
            option(panes[role], '@pair_role', role)
            option(panes[role], '@role_label', role.title())  # The pane label shows the role in its colour.
            if not infos[role]['@name']:
                name_agent(panes[role])
        config['relay_position'] = relay_position()
        relay_pane = place_relay(window, panes[LEAD], folder,
                                 shlex.join([sys.executable, str(BIN), 'relay', str(directory)]), config['relay_position'])
        option(relay_pane, '@name', 'Relay')
        option(relay_pane, '@pair_dir', directory)
        config['relay_pane'] = relay_pane
        atomic_json(directory / 'config.json', config)
        label_pair(directory, config)
    except Exception:
        # Half set up: give back only this relay's own panes and options (Codex's review), then say why.
        release(directory, config)
        if relay_pane:
            tmux('kill-pane', '-t', relay_pane, check=False)
        raise
    if task:
        conversation(directory, 'You → Orchestrator (task)', task)
    tmux('select-pane', '-t', panes[LEAD])
    return directory


def join_locked(sides, task='', shutdown=None):
    """Pair agents already running in one window; their conversations carry over. shutdown as for create().

    sides maps each role to {'pane': id} for a running agent or {'spec': spec} to start a new one.
    """
    attached = {role: side['pane'] for role, side in sides.items() if 'pane' in side}
    if not attached:
        raise ValueError('Choose at least one running agent.')
    if len(set(attached.values())) < len(attached):
        raise ValueError('Choose two different agents.')
    infos = {role: pane_info(pane) for role, pane in attached.items()}
    for info in infos.values():
        if not running_agent(info):
            raise ValueError((info['@name'] or info['pane_id'] or 'That pane') + ' is not running Claude or Codex.')
        if info['@pair_dir']:
            raise ValueError((info['@name'] or info['pane_id']) + ' is already in a pair.')
        question = on_screen_question(info['pane_id'])  # Shared with four agents (Codex's review, 2026-12-09).
        if question:
            raise ValueError(f'{info["@name"] or info["pane_id"]} is showing a question ("{question}"). Answer it in '
                             'that pane first: the brief would be typed into it.')
    first = next(iter(infos.values()))
    folder, window, session = first['pane_current_path'], first['window_id'], first['session_id']
    identifier = time.strftime('%Y%m%d-%H%M%S-') + uuid.uuid4().hex[:6]
    directory = STATE / 'pairs' / identifier
    (directory / 'events').mkdir(parents=True)
    task = task.strip()
    labels = {role: running_agent(infos[role]).title() + ' · ' + (infos[role]['@name'] or infos[role]['pane_id'])
              if role in infos else describe(sides[role]['spec']) for role in ROLES}
    if shutdown is not None:
        set_shutdown(shutdown, by=identifier, reason='chosen when pairing')
    config = {'id': identifier, 'shape': 'pair', 'order': list(ROLES), 'folder': folder, 'task': task, 'joined': True,
              'shutdown': shutdown_plan()['on'], 'session': session, 'roles': {}, 'setup': {}}
    for role in ROLES:
        other = PairPolicy.partner(role)
        if role in infos:
            config['roles'][role] = {'agent': running_agent(infos[role]), 'model': '', 'effort': '', 'label': labels[role],
                                     'attached': True, 'token': identifier + ':' + role, 'old_name': infos[role]['@name'],
                                     'handshake': role == 'orchestrator' and not task,
                                     # One a pair launched before reports through agent-pair's own hook.
                                     'hooked': bool(tmux('show-option', '-p', '-v', '-t', attached[role],
                                                         '@pair_launched', check=False).stdout.strip())}
        else:
            spec = sides[role]['spec']
            if role == 'coder':
                prompt = HANDSHAKE
            elif task:
                prompt = header('relay', 'orchestrator', 'setup') + ' The task: ' + task
            else:
                prompt = NEW_ORCHESTRATOR
            config['roles'][role] = {**spec, 'label': labels[role], 'attached': False,
                                     'handshake': role == 'orchestrator' and not task,
                                     'command': agent_command(spec, role, folder, labels[other], prompt)}
    for role in infos:
        config['setup'][role] = setup_text(config, role, task)
    atomic_json(directory / 'config.json', config)

    def command(*args):
        return shlex.join([sys.executable, str(BIN), *args, str(directory)])

    panes = dict(attached)
    for role in ROLES:
        if role not in panes:
            panes[role] = new_agent_pane(window, next(iter(attached.values())), folder, command('run-agent', '--role', role))
    config['panes'] = panes
    atomic_json(directory / 'config.json', config)
    # Options go on before the relay starts, so Claude's workspace hook already forwards the first turn.
    for role, pane in panes.items():
        option(pane, '@pair_dir', directory)
        option(pane, '@role_label', role.title())  # The pane label shows the role in its colour.
        if config['roles'][role]['attached']:
            option(pane, '@pair_role', role)
            if not config['roles'][role]['old_name']:
                name_agent(pane)
        else:
            name_agent(pane)
            option(pane, 'allow-passthrough', 'on')
    config['relay_position'] = relay_position()
    relay_pane = place_relay(window, panes['orchestrator'], folder, command('relay'), config['relay_position'])
    option(relay_pane, '@name', 'Relay')
    option(relay_pane, '@pair_dir', directory)
    config['relay_pane'] = relay_pane
    atomic_json(directory / 'config.json', config)
    label_pair(directory, config)
    if task:
        conversation(directory, 'You → Orchestrator (task)', task)
    tmux('select-pane', '-t', panes['orchestrator'])
    return directory


def end(directory):
    """Stop the relay. A joined pair leaves its agents where they were; a pair window closes."""
    config = read_json(directory / 'config.json', {})
    running = read_json(directory / 'status.json', {}).get('mode') != 'stopped'
    send_control(directory, 'stop')
    if config.get('joined'):
        relay = config.get('relay_pane')
        if running and relay and tmux('display-message', '-p', '-t', relay, '#{pane_id}', check=False).stdout.strip():
            # The relay tells both agents it is off before its pane goes (a few seconds; at most half a minute).
            deadline = time.monotonic() + 30
            while 'farewell' not in read_json(directory / 'status.json', {}) and time.monotonic() < deadline:
                time.sleep(0.3)
        release(directory, config)
        if config.get('relay_pane'):
            tmux('kill-pane', '-t', config['relay_pane'], check=False)
    else:
        window = tmux('display-message', '-p', '-t', config.get('panes', {}).get(LEAD, ''), '#{window_id}',
                      check=False).stdout.strip()
        own = set((config.get('panes') or {}).values()) | ({config['relay_pane']} if config.get('relay_pane') else set())
        others = [p for p in window_panes(window) if p['pane_id'] not in own] if window else []
        if others:
            # Another pair or other panes share the window: close only this pair's own panes.
            for pane in own:
                tmux('kill-pane', '-t', pane, check=False)
        elif window:
            tmux('kill-window', '-t', window, check=False)


def revive(directory, panes, relay, sessions=None):
    """A pair whose workspace closed (its window's X, or the PC going off) comes back when the Workspace reopens
    it: each agent in its new pane on its own conversation, with the pair's hooks and brief, and the relay where
    it left off but paused, so nothing goes out until the human resumes it. The shutdown follows the PC-wide choice
    once the relay runs (a choice made before the PC last started is void). panes: one per member of the relay, no
    more and no fewer (a relay of four must never come back with two)."""
    directory = Path(directory)
    config, status = read_json(directory / 'config.json'), read_json(directory / 'status.json', {})
    if not config or set(panes) != set(relay_members(config)):
        raise ValueError('Not a pair folder: ' + str(directory))
    if status.get('mode') == 'stopped':
        raise ValueError('That pair has finished.')
    policy_for(config)  # Rules this program does not run: refused here, before anything is moved or restarted.
    old = config.get('relay_pane')
    if old and tmux('display-message', '-p', '-t', old, '#{@pair_dir}', check=False).stdout.strip() == str(directory):
        raise ValueError('That pair is still running in another window.')  # Never two relays on one pair.
    # What the closed window's agents and relay wrote as they were stopped is not news to the new relay: it comes back
    # paused and every agent is told what it holds. But inputs the old relay never applied are not filed with the
    # applied ones any more: they are kept apart, and the new relay says how many, and which of your
    # clicks never took, so nothing is lost without a trace.
    events = directory / 'events'
    (events / 'done').mkdir(parents=True, exist_ok=True)
    waiting = {'events': 0, 'controls': []}
    for path in events.glob('*.json'):
        (events / 'unapplied').mkdir(exist_ok=True)
        path.replace(events / 'unapplied' / path.name)
        waiting['events'] += 1
    for path in (directory / 'control').glob('*.json'):
        (directory / 'control' / 'unapplied').mkdir(exist_ok=True)
        waiting['controls'].append(str((read_json(path, {}) or {}).get('command') or 'unknown'))
        path.replace(directory / 'control' / 'unapplied' / path.name)
    known = {**(sessions or {}), **{role: s for role, s in (status.get('sessions') or {}).items() if s}}
    status.update(mode='paused', reason='by you', shutdown=False, restored=time.time(), sessions=known)
    if waiting['events'] or waiting['controls']:
        status['unapplied'] = waiting
    for key in ('shutdown_due', 'alerted', 'paused_at'):
        status.pop(key, None)
    status['footnotes'] = [note for note in status.get('footnotes', []) if note != AWAY_NOTE]
    for role in relay_members(config):
        if config['roles'][role].get('attached'):
            config['roles'][role]['hooked'] = True  # Started by run-agent now, so it reports through the pair's hook.
    session = tmux('display-message', '-p', '-t', relay, '#{session_id}').stdout.strip()
    config.update(panes=dict(panes), relay_pane=relay, session=session)
    atomic_json(directory / 'config.json', config)
    atomic_json(directory / 'status.json', status)
    for role, pane in panes.items():
        option(pane, '@pair_dir', directory)
        option(pane, '@role_label', role.title())
        option(pane, 'allow-passthrough', 'on')
        resume = ['--resume', known[role]] if known.get(role) else []
        tmux('respawn-pane', '-k', '-t', pane, '-c', config['folder'],
             shlex.join([sys.executable, str(BIN), 'run-agent', '--role', role, *resume, str(directory)]))
    option(relay, '@name', 'Relay')
    option(relay, '@pair_dir', directory)
    saved = read_json(directory / 'config.json', {}) or {}
    if saved.get('relay_pane') == relay and saved.get('panes'):
        label_pair(directory, saved)  # A reopened pair keeps its number and strip title.
    tmux('respawn-pane', '-k', '-t', relay, '-c', config['folder'], shlex.join([sys.executable, str(BIN), 'relay', str(directory)]))
    return directory


def attach(session):
    inside = os.environ.get('TMUX', '')
    expected = tmux('display-message', '-p', '#{socket_path}', check=False).stdout.strip()
    if inside and inside.split(',')[0] == expected:
        tmux('switch-client', '-t', session)
        return
    selector = ['-S', SOCKET] if '/' in SOCKET else ['-L', SOCKET]
    args = ['tmux', *selector, 'attach-session', '-t', session]
    if sys.stdout.isatty() and not inside:
        os.execvp('tmux', args)
    env = {key: value for key, value in os.environ.items() if key not in ('TMUX', 'TMUX_PANE')}
    spawn(['xdg-terminal-exec', *args], env=env)


# --- inside the agent panes ------------------------------------------------

def run_agent(directory, role, resume=None):
    config = read_json(directory / 'config.json')
    command = config['roles'][role].get('command')
    if resume:
        # A restart after a crash: the same conversation, with the pair's hooks and brief. A joined agent's own
        # launch options are unknown, so it gets its default model.
        policy = policy_for(config)
        spec, other = config['roles'][role], policy.partner(role)
        if spec.get('attached'):
            spec = {'agent': spec['agent'], 'model': '', 'effort': ''}
        command = agent_command(spec, role, config['folder'], config['roles'][other]['label'], '', resume=resume,
                                brief=policy.launch_brief(config, role))
    # A pair started from inside another agent's shell must not inherit that session's identity or effort.
    inherited = {key: value for key, value in os.environ.items()
                 if not (key.startswith(('CLAUDE_CODE_', 'CODEX_')) and key != 'CODEX_HOME')
                 and key not in ('CLAUDECODE', 'CLAUDE_PID', 'CLAUDE_EFFORT', 'AI_AGENT')}
    env = dict(inherited, AGENT_PAIR_DIR=str(directory), AGENT_PAIR_ROLE=role)
    target = os.environ.get('TMUX_PANE')
    if target:
        option(target, '@workspace_agent', config['roles'][role]['agent'])
        option(target, '@pair_launched', '1')
    code = None
    try:
        code = subprocess.run(command, env=env, check=False).returncode
    finally:
        # The exit code tells a crash (or the out-of-memory killer) from the agent being quit.
        write_event(directory, role, {'hook_event_name': 'Exited', 'returncode': code})
        if target:
            tmux('set-option', '-p', '-u', '-t', target, '@pair_launched', check=False)
        os.execvp('/bin/bash', ['/bin/bash', '-l'])
