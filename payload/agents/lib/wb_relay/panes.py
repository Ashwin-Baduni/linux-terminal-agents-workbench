"""The relay's panes in tmux: what a pane shows about its agent (pane_info, running_agent, busy), where the Relay strip
goes and how its pane is numbered and titled, the names Agent 1, Agent 2 ..., a question on an agent's screen that
a brief must not answer, giving joined panes back, and the control files a click leaves for a relay."""
from __future__ import annotations

import os
from pathlib import Path
import re
import subprocess

from . import system
from .shared.settings import RELAY_LINES, relay_members
from .system import Late, SEP, STATE, atomic_json, read_json, workspace
from .views import relay_title

option = Late(system, 'option')
time = Late(system, 'time')
tmux = Late(system, 'tmux')


SHELLS = {'bash', 'zsh', 'fish', 'sh', 'dash'}
# A pane waiting on the human (a permission prompt or a question box) is busy too: a paste would land in it.
ASKING = {'Permission required', 'Clarification requested', 'Needs input'}
BUSY = {'Working', 'Starting'} | ASKING
PANE_FIELDS = ('pane_id', 'pane_pid', 'pane_current_command', 'pane_current_path', 'pane_title', 'window_id',
               'session_id', '@name', '@workspace_status', '@pair_dir', '@workspace_agent', '@workspace_turn',
               '@workspace_turn_at')
# A turn Claude's hooks reported but its screen does not show counts this long: the spinner can take a
# moment to appear, while an interrupted turn (Esc) never reports its end.
TURN_FRESH = float(os.environ.get('AGENT_PAIR_TURN_FRESH', 20))


# --- what a pane shows, where the Relay strip goes ---------------------------

def pane_info(pane_id):
    result = tmux('display-message', '-p', '-t', pane_id, SEP.join('#{' + f + '}' for f in PANE_FIELDS), check=False)
    values = result.stdout.rstrip('\n').split(SEP) if result.returncode == 0 else []
    return dict(zip(PANE_FIELDS, values + [''] * (len(PANE_FIELDS) - len(values))))


def window_panes(window):
    result = tmux('list-panes', '-t', window, '-F', SEP.join('#{' + f + '}' for f in PANE_FIELDS), check=False)
    return [dict(zip(PANE_FIELDS, line.split(SEP))) for line in result.stdout.splitlines()]


def free_number():
    """The lowest number no open workspace's label shows, as workspace-control numbers them: a Pair window and
    the Workspaces never share one, so Alt-Tab tells them apart."""
    labels = tmux('list-sessions', '-F', '#{@workspace_label}', check=False).stdout.splitlines()
    used = {int(m[1]) for m in (re.search(r'(\d+)$', label) for label in labels) if m}
    number = 1
    while number in used:
        number += 1
    return number


RELAY_POSITIONS = ('top', 'bottom', 'left', 'right')


def relay_split(position, beside, directory_pane):
    """Where the Relay strip goes: a full-width strip along the top or the bottom, or a full-height column on the
    left (above Directory when it is open) or the right. Top and right added 2026-12-10."""
    if position == 'bottom':
        return ['-v', '-f', '-l', str(RELAY_LINES), '-t', beside]
    if position == 'top':
        return ['-v', '-b', '-f', '-l', str(RELAY_LINES), '-t', beside]
    if position == 'right':
        return ['-h', '-f', '-l', '24%', '-t', beside]
    if directory_pane:
        return ['-v', '-b', '-l', '65%', '-t', directory_pane]
    return ['-h', '-b', '-f', '-l', '24%', '-t', beside]


def name_agent(pane):
    """Give a pane the Workspace's next "Agent N" name (a new coder used to show up as "Claude · Haiku
    5.5 · low" in its label and in the strip title; agents are only ever Agent 1, Agent 2...). Returns the name."""
    try:
        module = workspace()
        with module.agent_name_lock():
            name = module.next_agent_name(pane)
            option(pane, '@name', name)
        return name
    except (OSError, ImportError, AttributeError, ValueError, subprocess.SubprocessError):
        session = tmux('display-message', '-p', '-t', pane, '#{session_id}', check=False).stdout.strip()
        used = {int(m[1]) for line in tmux('list-panes', '-s', '-t', session, '-F', '#{@name}', check=False).stdout.split('\n')
                if (m := re.fullmatch(r'Agent (\d+)', line.strip()))}
        name = 'Agent ' + str(min(set(range(1, len(used) + 2)) - used))
        option(pane, '@name', name)
        return name


def place_relay(window, beside, folder, command, position):
    """The Relay strip in its position (relay_split)."""
    directory_pane = next((p['pane_id'] for p in window_panes(window) if p['@name'] == 'Directory'), None)
    return tmux('split-window', *relay_split(position, beside, directory_pane), '-P', '-F', '#{pane_id}', '-c', folder,
                command).stdout.strip()


def move_relay(directory, position):
    config = read_json(directory / 'config.json', {})
    # A chain (agent-chain, 2026-12-09) has its top orchestrator where a pair has its orchestrator.
    relay = config.get('relay_pane')
    beside = config.get('panes', {}).get('orchestrator') or (config.get('members', {}).get('top') or {}).get('pane')
    info = pane_info(relay)
    if not info['pane_id']:
        raise ValueError('The relay pane has closed.')
    directory_pane = next((p['pane_id'] for p in window_panes(info['window_id']) if p['@name'] == 'Directory'), None)
    if position not in RELAY_POSITIONS:
        raise ValueError('The strip goes top, bottom, left or right, not ' + str(position))
    tmux('move-pane', *relay_split(position, beside, directory_pane), '-s', relay)
    config['relay_position'] = position
    atomic_json(directory / 'config.json', config)
    last = read_json(STATE / 'last.json', {})
    atomic_json(STATE / 'last.json', {**last, 'relay_position': position})


def relay_position():
    return read_json(STATE / 'last.json', {}).get('relay_position', 'bottom')


def running_agent(info):
    """'claude' or 'codex' when one runs in the pane, also under the Agents… menu's small Python wrapper."""
    command = info.get('pane_current_command')
    if command in ('claude', 'codex'):
        return command
    if command in SHELLS or not info.get('pane_pid'):
        return ''
    todo, visited = [info['pane_pid']], 0
    while todo and visited < 60:
        pid, visited = todo.pop(), visited + 1
        try:
            name = Path(os.fsdecode(Path('/proc', pid, 'cmdline').read_bytes().split(b'\0')[0])).name
            if name in ('claude', 'codex'):
                return name
            for task in Path('/proc', pid, 'task').iterdir():
                todo += (task / 'children').read_text().split()
        except OSError:
            continue
    return ''


def busy(info):
    """Whether the agent's conversation is in a turn, from its pane; screen_busy() reads the screen."""
    title = info.get('pane_title') or ' '
    if '\u2800' <= title[0] <= '\u28ff':  # Codex spins a braille title.
        return True
    status = info.get('@workspace_status')
    if info.get('@workspace_agent') != 'claude' and info.get('pane_current_command') != 'claude':
        return status in BUSY
    # Claude's background helpers report their tool calls through the same hooks, so its pane reads
    # Working while the conversation itself waits at the prompt. Only the conversation's own turn counts
    # (the workspace hook keeps it apart), and a dialog waiting for an answer.
    try:
        fresh = time.time() - float(info.get('@workspace_turn_at') or 0) < TURN_FRESH
    except ValueError:
        fresh = False
    return status in ASKING | {'Starting'} or (info.get('@workspace_turn') == 'working' and fresh)


def shell_idle(pid):
    try:
        return not Path(f'/proc/{pid}/task/{pid}/children').read_text().strip()
    except OSError:
        return False


def new_agent_pane(window, beside, folder, command):
    """An idle shell pane in the window takes the new agent; otherwise it opens beside the running one."""
    for p in window_panes(window):
        if (p['pane_current_command'] in SHELLS and p['@name'] not in ('Directory', 'Relay') and not p['@pair_dir']
                and shell_idle(p['pane_pid'])):
            tmux('respawn-pane', '-k', '-t', p['pane_id'], '-c', folder, command)
            return p['pane_id']
    return tmux('split-window', '-h', '-P', '-F', '#{pane_id}', '-t', beside, '-c', folder, command).stdout.strip()


# Live run 4 of the four-agent relay: both Codex panes opened on "Update available … enter continue · esc
# skip"; Claude asks "Do you trust the files in this folder?" in a new folder. A brief pasted there answers the question
# instead, so no relay (a pair or four agents, Codex's review) briefs a pane that shows one.
SCREEN_QUESTION = re.compile(r'Enter to confirm · Esc to cancel|enter continue · esc skip|Update available|'
                             r'Yes, I trust this folder|Do you trust the files', re.I)


def on_screen_question(pane):
    """The question an agent's screen is showing (its last lines), or ''."""
    lines = [line.strip() for line in tmux('capture-pane', '-p', '-t', pane, check=False).stdout.splitlines()
             if line.strip()]
    found = SCREEN_QUESTION.search('\n'.join(lines[-14:]))
    return found[0] if found else ''


def relay_number(window, directory):
    """The lowest relay number not used by another live pair in this window (Relay 1, Relay 2)."""
    used = set()
    for p in window_panes(window):
        if p.get('@pair_dir') and p['@pair_dir'] != str(directory):
            number = tmux('show-option', '-p', '-v', '-t', p['pane_id'], '@relay_no', check=False).stdout.strip()
            if number.isdigit():
                used.add(int(number))
    return min(set(range(1, len(used) + 2)) - used)


def label_pair(directory, config):
    """Number the pair in its window and title its relay strip: "Relay 2 · Agent 2 → Agent 1" (two pairs in
    one window must be told apart). The number is kept in the pair's config, so a reopened pair keeps it."""
    panes, relay = config.get('panes') or {}, config.get('relay_pane')
    if not panes or not relay:
        return config
    window = tmux('display-message', '-p', '-t', relay, '#{window_id}', check=False).stdout.strip()
    number = config.get('number') or (relay_number(window, directory) if window else 1)
    config['number'] = number
    names = {role: tmux('display-message', '-p', '-t', pane, '#{@name}', check=False).stdout.strip() or role.title()
             for role, pane in panes.items()}
    for pane in [*panes.values(), relay]:
        option(pane, '@relay_no', number)
    option(relay, '@relay_title', relay_title(number, [(role, names.get(role, '?')) for role in relay_members(config)]))
    atomic_json(directory / 'config.json', config)
    return config


def release(directory, config, keep_relay=False):
    """Give joined panes back: original names and no pair options. The agents keep running."""
    for role, pane in config.get('panes', {}).items():
        if tmux('display-message', '-p', '-t', pane, '#{@pair_dir}', check=False).stdout.strip() != str(directory):
            continue
        for name in ('@pair_dir', '@pair_role', '@role_label', '@relay_no'):
            tmux('set-option', '-p', '-u', '-t', pane, name, check=False)
        if config['roles'][role].get('attached'):
            old = config['roles'][role].get('old_name')
            tmux('set-option', '-p', *(['-t', pane, '@name', old] if old else ['-u', '-t', pane, '@name']), check=False)
        else:
            option(pane, '@name', config['roles'][role]['label'])  # A launched agent keeps a plain name for the next pairing.
    if config.get('relay_pane') and not keep_relay:
        tmux('set-option', '-p', '-u', '-t', config['relay_pane'], '@pair_dir', check=False)


# --- which relay a pane belongs to, and its control files ------------------

def pair_of(pane_id):
    value = tmux('show-option', '-p', '-v', '-t', pane_id, '@pair_dir', check=False).stdout.strip()
    return Path(value) if value and (Path(value) / 'config.json').is_file() else None


def send_control(directory, command, **fields):
    """A control for the relay in this folder. A folder that holds none is refused and nothing is written: a relay's id
    given for its folder once exited 0, reached no relay and left a stray folder."""
    if not (directory / 'config.json').is_file():
        raise ValueError(f"No relay is in {directory}: give the relay's folder.")
    atomic_json(directory / 'control' / f'{time.time_ns()}.json', {'command': command, **fields})


def window_pair(pane_id):
    window = tmux('display-message', '-p', '-t', pane_id, '#{window_id}').stdout.strip()
    for row in tmux('list-panes', '-t', window, '-F', '#{pane_id}').stdout.split():
        found = pair_of(row)
        if found:
            return found
    return None
