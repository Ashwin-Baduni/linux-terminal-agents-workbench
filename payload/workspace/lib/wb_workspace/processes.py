"""Which process in a pane is its agent, and which agent runs a hook: read from /proc. And which shell command line
would power the PC off, restart, suspend it, log the person out or switch the relay's PC shutdown on (power_action)."""
from __future__ import annotations

import contextlib
import json
import os
from pathlib import Path
import re
import time

from .system import SEP, tmux


AGENTS = ('claude', 'codex')
# A pane's role in a relay of two agents (a pair) or four; 'top' is the lead of a four-agent relay started by the
# separate agent-chain before it was merged into agent-pair, read as 'orchestrator'.
PAIR_ROLES = ('orchestrator', 'coder', 'top', 'researcher', 'auditor')
# The relay rules whose folders the Workspace's hooks may write into: (shape, protocol), as agent-pair's dispatch keys
# them (wb_relay.dispatch.POLICIES; the Workspace cannot import the relay, and tests/workspace/test_foreign_agent.py
# keeps the two equal). A folder saved under other rules, by a newer agent-pair, gets nothing from these hooks. Version 4
# runs both shapes (a pair and four agents): a joined Claude in either reports its turns through these hooks.
KNOWN_RELAYS = {('pair', 4), ('three', 4), ('four', 4)}   # as wb_relay.dispatch's table (decision: version-4-only)


def relay_rules(directory):
    """(shape, protocol) of a relay folder's saved config, read as agent-pair's dispatch reads it: no config.json is a
    pair, a four-agent config without a protocol ran version 2. None when the config cannot be read as an object,
    a link to a file that is gone included (as wb_relay.system.saved_config takes it)."""
    path = Path(directory, 'config.json')
    try:
        config = json.loads(path.read_text())
    except FileNotFoundError:
        try:
            path.lstat()   # The entry itself, never followed: a link whose target is gone is there, and unreadable.
        except FileNotFoundError:
            config = {}
        except OSError:
            return None
        else:
            return None
    except (OSError, ValueError):
        return None
    if not isinstance(config, dict):
        return None
    shape, protocol = config.get('shape') or 'pair', config.get('protocol')
    if shape == 'four' and protocol in (None, 0, ''):
        protocol = 2
    if isinstance(protocol, str) and protocol.isdigit():
        protocol = int(protocol)
    return shape, protocol


MODEL = re.compile(r'[\w.:\[\]-]{1,80}')
EFFORT_LEVELS = {'minimal', 'low', 'medium', 'high', 'xhigh', 'max', 'ultra'}


def agent_process(pid):
    """The Claude or Codex running in a pane, under a wrapper or a shell: (its name, its arguments)."""
    todo, seen = [str(pid)], 0
    while todo and seen < 80:
        current, seen = todo.pop(0), seen + 1
        with contextlib.suppress(OSError):
            argv = [os.fsdecode(a) for a in Path('/proc', current, 'cmdline').read_bytes().split(b'\0')[:-1]]
            if argv and Path(argv[0]).name in AGENTS:
                return Path(argv[0]).name, argv
            for task in Path('/proc', current, 'task').iterdir():
                todo += (task / 'children').read_text().split()
    return '', []


def process_name(pid):
    with contextlib.suppress(OSError, IndexError):
        argv0 = Path('/proc', str(pid), 'cmdline').read_bytes().split(b'\0')[0]
        return Path(os.fsdecode(argv0)).name
    return ''


def pane_agent_pid(pane_pid):
    """The pane's own agent: the shallowest Claude or Codex process under the pane's shell or wrapper."""
    todo, seen = [str(pane_pid)], 0
    while todo and seen < 80:
        current, seen = todo.pop(0), seen + 1
        if process_name(current) in AGENTS:
            return int(current)
        with contextlib.suppress(OSError):
            for task in Path('/proc', current, 'task').iterdir():
                todo += (task / 'children').read_text().split()
    return None


def calling_agent_pid():
    """The Claude or Codex that runs this hook: the nearest agent among this process's ancestors."""
    pid = os.getppid()
    for _ in range(40):
        if pid <= 1:
            return None
        if process_name(pid) in AGENTS:
            return pid
        try:
            pid = int(Path('/proc', str(pid), 'stat').read_text().rsplit(')', 1)[1].split()[1])
        except (OSError, ValueError, IndexError):
            return None
    return None


def foreign_agent(target):
    """The pid of an agent reporting through this pane that is not the pane's own agent, else None.

    Seen in a real pair: the coder (Codex) started `ghostty -e claude --model opus` from inside its pane. That
    Claude inherited the pane's TMUX_PANE, so its hooks labelled the pane and reported to the pair as the coder: its
    start-up prompt was logged as the human writing to the coder, the real coder's report was filed as an answer to
    the human, and 14 of its progress lines reached the orchestrator as the coder's. Only the pane's own agent (the
    shallowest one under the pane) may speak for it; when either side cannot be found, nothing is blocked."""
    pane_pid = tmux('display-message', '-p', '-t', target, '#{pane_pid}', check=False).stdout.strip()
    own = pane_agent_pid(pane_pid) if pane_pid.isdigit() else None
    mine = calling_agent_pid()
    return mine if own and mine and own != mine else None


def note_foreign(target, pid):
    """Tell the pane's pair (if any) once per process that a foreign agent tried to speak for its member."""
    values = tmux('display-message', '-p', '-t', target, '#{@pair_dir}' + SEP + '#{@pair_role}',
                  check=False).stdout.rstrip('\n').split(SEP)
    if len(values) != 2 or values[1] not in PAIR_ROLES or not Path(values[0], 'events').is_dir():
        return
    if relay_rules(values[0]) not in KNOWN_RELAYS:
        return  # A folder under rules the Workspace does not know is left as it is.
    marker = Path(values[0], f'foreign-{values[1]}-{pid}.json')
    if not marker.exists():
        with contextlib.suppress(OSError):
            marker.write_text(json.dumps({'pid': pid, 'role': values[1], 'time': time.time(),
                                          'command': ' '.join(Path('/proc', str(pid), 'cmdline').read_bytes()
                                                              .decode(errors='replace').split('\0'))[:400]}))


def launch_options(argv):
    """The model and effort an agent was started with, from its command line ('' when it used the defaults)."""
    model = effort = ''
    for index, arg in enumerate(argv[1:], 1):
        following = argv[index + 1] if index + 1 < len(argv) else ''
        if arg in ('--model', '-m'):
            model = following
        elif arg.startswith('--model='):
            model = arg.split('=', 1)[1]
        elif arg == '--effort':
            effort = following
        elif arg.startswith('--effort='):
            effort = arg.split('=', 1)[1]
        elif arg in ('-c', '--config'):
            key, _, value = following.partition('=')
            value = value.strip().strip('"\'')
            if key.strip() == 'model_reasoning_effort':
                effort = value
            elif key.strip() == 'model':
                model = value
    return model if MODEL.fullmatch(model) else '', effort if effort in EFFORT_LEVELS else ''


def shell_idle(pid):
    try:
        children = Path(f'/proc/{pid}/task/{pid}/children').read_text().strip()
        return not children
    except OSError:
        return False


# --- the power-off guard's decision (decision: relay-power-off-guard) -------------------------------------------------
# A relay member must never power the PC off, restart or suspend it, log the person out or switch the relay's own PC
# shutdown on: other agents may still be working, and the relay powers the PC off itself once the person switched that
# on. The Workspace's hook before a tool call refuses such a shell command (hooks.refuse_power_off). This reads the
# command line the way a shell would split it, enough to catch a forgetful agent; it is never a sandbox. A script, a
# variable holding the command, eval, xargs, a heredoc fed to a shell, a timer or ssh to this machine are not seen.
POWER_ACTIONS = {'power-off': 'power off the PC', 'restart': 'restart the PC', 'suspend': 'suspend the PC',
                 'log-out': 'log you out', 'shutdown-on': 'switch on the PC shutdown'}


class Unsplittable(ValueError):
    """A command line a shell would not accept as it is (an open quote): it runs nothing, so nothing is refused."""


def power_action(line, depth=0):
    """The key in POWER_ACTIONS of what this shell command line would do to the PC, or None. A line that cannot be split
    is None: the shell would refuse it too."""
    if depth > 8:
        return None
    try:
        commands, inner = split_shell(line)
    except Unsplittable:
        return None
    for words in commands:
        action = command_action(words, depth)
        if action:
            return action
    for text in inner:   # $(…) and `…` outside single quotes run as commands of their own
        action = power_action(text, depth + 1)
        if action:
            return action
    return None


SEPARATORS = ';|&()\n'


def split_shell(line):
    """(commands, substitutions): the simple commands of a line, each a list of its words with quotes removed, and the
    text of every command substitution outside single quotes. Comments and heredoc bodies are dropped."""
    commands, words, inner, heredocs = [], [], [], []
    word, started, i, n = '', False, 0, len(line)

    def end_word():
        nonlocal word, started
        if started:
            words.append(word)
        word, started = '', False

    def end_command():
        nonlocal words
        end_word()
        if words:
            commands.append(words)
        words = []

    while i < n:
        c = line[i]
        if c in ' \t':
            end_word()
        elif c == '\\':
            if i + 1 < n and line[i + 1] != '\n':
                word, started = word + line[i + 1], True
            i += 1
        elif c == "'":
            close = line.find("'", i + 1)
            if close < 0:
                raise Unsplittable(line)
            word, started, i = word + line[i + 1:close], True, close
        elif c == '"':
            i, text = double_quoted(line, i + 1, inner)
            word, started = word + text, True
        elif c == '`':
            close = closing_backtick(line, i + 1)
            inner.append(line[i + 1:close])
            word, started, i = word + '\0', True, close
        elif c == '$' and line.startswith('$(', i):
            close = closing_paren(line, i + 2)
            inner.append(line[i + 2:close])
            word, started, i = word + '\0', True, close
        elif c == '#' and not started:
            close = line.find('\n', i)
            i = (n if close < 0 else close) - 1
        elif c == '<' and line.startswith('<<', i) and not line.startswith('<<<', i):
            end_word()
            i = heredoc_marker(line, i + 2, heredocs)
            continue
        elif c == '&' and (word.endswith(('>', '<')) or line.startswith('&>', i)):
            word, started = word + c, True   # a redirection such as 2>&1 or &>file, not a separator
        elif c in SEPARATORS:
            end_command()
            if c == '\n' and heredocs:
                i = skip_heredocs(line, i + 1, heredocs)
                continue
        else:
            word, started = word + c, True
        i += 1
    end_command()
    return commands, inner


def double_quoted(line, i, inner):
    """(index of the closing quote, the text) of a double-quoted part starting at i; its substitutions go to inner."""
    text, n = '', len(line)
    while i < n:
        c = line[i]
        if c == '"':
            return i, text
        if c == '\\' and i + 1 < n:
            text, i = text + line[i + 1], i + 2
            continue
        if c == '`':
            close = closing_backtick(line, i + 1)
            inner.append(line[i + 1:close])
            text, i = text + '\0', close + 1
            continue
        if line.startswith('$(', i):
            close = closing_paren(line, i + 2)
            inner.append(line[i + 2:close])
            text, i = text + '\0', close + 1
            continue
        text, i = text + c, i + 1
    raise Unsplittable(line)


def closing_backtick(line, i):
    while i < len(line):
        if line[i] == '\\':
            i += 2
            continue
        if line[i] == '`':
            return i
        i += 1
    raise Unsplittable(line)


def closing_paren(line, i):
    """The index of the ')' closing a $( that opened just before i, skipping quoted parts and nested parentheses."""
    depth = 1
    while i < len(line):
        c = line[i]
        if c == '\\':
            i += 2
            continue
        if c == "'":
            close = line.find("'", i + 1)
            if close < 0:
                raise Unsplittable(line)
            i = close
        elif c == '"':
            i, _ = double_quoted(line, i + 1, [])
        elif c == '(':
            depth += 1
        elif c == ')':
            depth -= 1
            if depth == 0:
                return i
        i += 1
    raise Unsplittable(line)


def heredoc_marker(line, i, heredocs):
    """Read the delimiter after << (or <<-) into heredocs; the index after it."""
    strip = line.startswith('-', i)
    i += strip
    while i < len(line) and line[i] in ' \t':
        i += 1
    start = i
    while i < len(line) and line[i] not in ' \t\n;|&<>()':
        i += 1
    marker = line[start:i].replace("'", '').replace('"', '').replace('\\', '')
    if marker:
        heredocs.append((marker, strip))
    return i


def skip_heredocs(line, i, heredocs):
    """The index after the bodies of the heredocs opened on the line that just ended (each up to its delimiter)."""
    while heredocs:
        marker, strip = heredocs.pop(0)
        while i < len(line):
            end = line.find('\n', i)
            end = len(line) if end < 0 else end
            body = line[i:end]
            i = end + 1
            if (body.lstrip('\t') if strip else body) == marker:
                break
    return min(i, len(line))


KEYWORDS = {'if', 'then', 'else', 'elif', 'do', 'while', 'until', '!', '{', '}'}
ASSIGNMENT = re.compile(r'[A-Za-z_][A-Za-z0-9_]*=')
# The programs that run the command after their own options, and their options that take a value.
WRAPPERS = {'sudo': {'-u', '-g', '-C', '-D', '-h', '-p', '-r', '-t', '-T', '-U', '-R', '--user', '--group',
                     '--close-from', '--chdir', '--host', '--prompt', '--role', '--type', '--command-timeout',
                     '--other-user', '--chroot'},
            'doas': {'-u', '-C'}, 'env': {'-u', '-C', '--unset', '--chdir', '-S', '--split-string'}, 'nohup': set(),
            'exec': {'-a'}, 'time': {'-f', '-o', '--format', '--output'}, 'command': set(),
            'nice': {'-n', '--adjustment'}, 'setsid': set(), 'timeout': {'-s', '-k', '--signal', '--kill-after'}}
SHELLS = {'sh', 'bash', 'dash', 'zsh'}
SYSTEM_FOLDERS = {'/bin', '/sbin', '/usr/bin', '/usr/sbin', '/usr/local/bin', '/usr/local/sbin'}
SYSTEMCTL = {'poweroff': 'power-off', 'halt': 'power-off', 'reboot': 'restart', 'kexec': 'restart',
             'soft-reboot': 'restart', 'suspend': 'suspend', 'hibernate': 'suspend', 'hybrid-sleep': 'suspend',
             'suspend-then-hibernate': 'suspend'}
LOGINCTL = {**SYSTEMCTL, 'terminate-user': 'log-out', 'terminate-session': 'log-out', 'kill-user': 'log-out',
            'kill-session': 'log-out'}
TARGETS = {'poweroff.target': 'power-off', 'halt.target': 'power-off', 'reboot.target': 'restart',
           'kexec.target': 'restart', 'soft-reboot.target': 'restart', 'suspend.target': 'suspend',
           'hibernate.target': 'suspend', 'hybrid-sleep.target': 'suspend', 'suspend-then-hibernate.target': 'suspend'}
LOGIN1 = re.compile(r'\b(PowerOff|Halt|Reboot|Suspend|Hibernate|HybridSleep|SuspendThenHibernate|TerminateUser|'
                    r'TerminateSession|KillUser|KillSession)\b')
LOGIN1_ACTIONS = {'PowerOff': 'power-off', 'Halt': 'power-off', 'Reboot': 'restart', 'Suspend': 'suspend',
                  'Hibernate': 'suspend', 'HybridSleep': 'suspend', 'SuspendThenHibernate': 'suspend'}
# systemctl's and loginctl's options that take a value, so the verb is the first word after them.
CTL_VALUES = {'-t', '-p', '-P', '-s', '-n', '-o', '-H', '-M', '--type', '--property', '--signal', '--lines', '--output',
              '--host', '--machine', '--root', '--when', '--kill-whom', '--state', '--what'}


def command_name(word):
    """The program a command word runs, for the guard: a bare name; a path only in a system folder; agent-pair under
    any path. '' for anything else (./shutdown is a program of the project)."""
    if '/' not in word:
        return word
    path = Path(word)
    if path.name == 'agent-pair':
        return 'agent-pair'
    return path.name if word.startswith('/') and str(path.parent) in SYSTEM_FOLDERS else ''


def command_action(words, depth):
    """What one simple command would do to the PC (a POWER_ACTIONS key), or None."""
    i = 0
    while i < len(words):
        word = words[i]
        name = command_name(word)
        if word in KEYWORDS or ASSIGNMENT.match(word) or re.match(r'\d*[<>]', word):
            i += 1 + (word in ('>', '<', '>>', '2>'))   # a redirection on its own takes the next word
            continue
        if name == 'command' and any(w in ('-v', '-V') for w in words[i + 1:i + 3]):
            return None   # it describes the command, runs nothing
        if name in WRAPPERS:
            i = after_options(words, i + 1, WRAPPERS[name])
            if name == 'timeout' and i < len(words):
                i += 1   # the duration
            continue
        return program_action(name, words[i + 1:], depth)
    return None


def after_options(words, i, valued):
    """The index of the first word after a wrapper's options (the ones in valued take the next word)."""
    while i < len(words) and words[i].startswith('-') and words[i] != '-':
        word = words[i]
        i += 1
        if word == '--':
            break
        if word in valued:
            i += 1
    return i


def program_action(name, args, depth):
    if '--help' in args:
        return None
    if name in SHELLS:
        for index, arg in enumerate(args):
            if not arg.startswith('-') or arg == '--':
                break
            if not arg.startswith('--') and 'c' in arg[1:]:
                rest = [a for a in args[index + 1:] if not a.startswith('-')]
                return power_action(rest[0], depth + 1) if rest else None
        return None
    if name == 'shutdown':
        if any(a in ('-c', '--show', '-k') for a in args):
            return None
        return 'restart' if any(a in ('-r', '--reboot') for a in args) else 'power-off'
    if name in ('poweroff', 'halt'):
        return 'restart' if '--reboot' in args else 'power-off'
    if name == 'reboot':
        return 'power-off' if any(a in ('-p', '--poweroff') for a in args) else 'restart'
    if name in ('systemctl', 'loginctl'):
        verbs = ctl_words(args)
        if not verbs:
            return None
        if name == 'systemctl' and verbs[0] in ('start', 'isolate'):
            return next((TARGETS[v] for v in verbs[1:] if v in TARGETS), None)
        return (SYSTEMCTL if name == 'systemctl' else LOGINCTL).get(verbs[0])
    if name in ('init', 'telinit'):
        return {'0': 'power-off', '6': 'restart'}.get(args[0] if args else '')
    if name == 'gnome-session-quit':
        if '--power-off' in args:
            return 'power-off'
        return 'restart' if '--reboot' in args else 'log-out'
    if name in ('busctl', 'dbus-send', 'gdbus'):
        joined = ' '.join(args)
        found = LOGIN1.search(joined) if 'org.freedesktop.login1' in joined else None
        return LOGIN1_ACTIONS.get(found.group(1), 'log-out') if found else None
    if name == 'agent-pair':
        if any(len(a) > 3 and '--shutdown-when-done'.startswith(a) for a in args):
            return 'shutdown-on'
        verbs = [a for a in args if not a.startswith('-')]
        return 'shutdown-on' if verbs[:2] == ['shutdown', 'on'] else None
    return None


def ctl_words(args):
    """systemctl's or loginctl's words after its options: the verb first."""
    words, i = [], 0
    while i < len(args):
        arg = args[i]
        i += 1
        if arg.startswith('-'):
            if arg in CTL_VALUES:
                i += 1
            continue
        words.append(arg)
    return words
