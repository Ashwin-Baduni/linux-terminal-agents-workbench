"""Running agent relays of a home, for the installer's guard: it does not change what a relay reads while it runs.

A relay runs as a process started as `<python> <...>/agent-pair relay <folder>`, its state folder holding
config.json and status.json. The relays are found from those processes, wherever their folders are: a relay
started with another AGENT_PAIR_STATE than the installer's is found too. A relay belongs to this home when its
folder is inside it or its process runs with this HOME. It counts as running when its status.json does not say
"stopped". How old status.json is decides nothing: an idle relay may not have saved it for a long time, and one that
just died may have saved it a moment ago.

Whatever cannot be inspected (/proc itself, a process of this user, a relay folder) makes the answer "cannot tell"
(Uncertain), never "no relay".
"""
from dataclasses import dataclass
import json
import os
from pathlib import Path
import re

PROC = '/proc'
LAUNCHER = 'agent-pair'
PYTHON = re.compile(r'python[0-9.]*')       # the interpreter a relay runs under: python3, python3.11, ...
# Interpreter options that take a value (python3 --help): short ones, attached or next, and the long one, after "="
# or next. Python's -c and -m take one too, but then no script runs.
VALUE_OPTIONS = 'WX'
LONG_VALUE_OPTIONS = ('--check-hash-based-pycs',)


class Uncertain(RuntimeError):
    """Whether a relay is running could not be told."""


@dataclass(frozen=True)
class Relay:
    folder: Path            # its state folder
    pid: int                # its relay process
    project: str | None     # the folder its agents work in (config.json)


def relay_operand(argv):
    """The folder a relay command line runs a relay for, or None for any other command. The launcher must stand
    where it runs (argv[0], or the script after a python interpreter and its options) with the subcommand relay
    right after it: a program only shown those words, such as a file viewer, is not a relay."""
    start = 0
    if argv and PYTHON.fullmatch(os.path.basename(argv[0])):
        start = _script_index(argv)
        if start is None:
            return None
    if len(argv) > start + 2 and os.path.basename(argv[start]) == LAUNCHER and argv[start + 1] == 'relay':
        return argv[start + 2]
    return None


def _script_index(argv):
    """Where the script stands after a python interpreter and its options, read as Python reads them; None when
    no script runs (a command with -c, a module with -m, the program from standard input with a bare -)."""
    index = 1
    while index < len(argv) and argv[index].startswith('-'):
        option = argv[index]
        index += 1
        if option == '--':
            break
        if option == '-':
            return None
        if option.startswith('--'):
            if option in LONG_VALUE_OPTIONS:    # its value is the next argument; --option=value is one
                index += 1
            continue
        for position, letter in enumerate(option[1:], 1):    # a cluster of short options, such as -BX
            if letter in 'cm':
                return None
            if letter in VALUE_OPTIONS:
                index += 0 if position < len(option) - 1 else 1     # attached (-Xdev) or the next argument
                break
    return index


def _relay_folders(base, argv):
    """The folder this process runs a relay for (a relative one read from its working folder), as a list."""
    folder = relay_operand(argv)
    if folder is None:
        return []
    if not os.path.isabs(folder):
        folder = os.path.join(os.readlink(os.path.join(base, 'cwd')), folder)
    return [os.path.realpath(folder)]


def _home_of(base):
    for entry in Path(base, 'environ').read_bytes().split(b'\0'):
        if entry.startswith(b'HOME='):
            return os.path.realpath(os.fsdecode(entry[5:]))
    return None


def _status(folder):
    """status.json's mode, or None while there is none; Uncertain when it cannot be read."""
    try:
        data = json.loads(Path(folder, 'status.json').read_text())
    except FileNotFoundError:
        return None
    except ValueError:
        return None                         # being rewritten, or damaged: not "stopped", so it counts
    except OSError as error:
        raise Uncertain(f'{folder}/status.json cannot be read ({error})') from error
    return data.get('mode') if isinstance(data, dict) else None


def _project(folder):
    try:
        data = json.loads(Path(folder, 'config.json').read_text())
    except (OSError, ValueError):
        return None
    return data.get('folder') if isinstance(data, dict) else None


def running(home):
    """The relays of this home that are running. Refuses (Uncertain) when that cannot be told."""
    home, found = os.path.realpath(home), []
    try:
        names = os.listdir(PROC)
    except OSError as error:
        raise Uncertain(f'{PROC} cannot be listed ({error})') from error
    for name in names:
        if not name.isdigit():
            continue
        base = os.path.join(PROC, name)
        try:
            if os.stat(base).st_uid != os.getuid():
                continue
            argv = [os.fsdecode(part) for part in Path(base, 'cmdline').read_bytes().split(b'\0') if part]
            folders = _relay_folders(base, argv)
            ours = [folder for folder in folders if folder == home or folder.startswith(home + '/')]
            if folders and not ours and _home_of(base) == home:
                ours = folders
        except (FileNotFoundError, ProcessLookupError):
            continue                        # it ended meanwhile
        except OSError as error:
            raise Uncertain(f'process {name} cannot be inspected ({error})') from error
        for folder in ours:
            if _status(folder) != 'stopped':
                found.append(Relay(Path(folder), int(name), _project(folder)))
    return found


def described(found, home):
    """One line per running relay, its folders written from the home (~/...)."""
    home = str(home)

    def tilde(path):
        path = str(path)
        return '~' + path[len(home):] if path == home or path.startswith(home + '/') else path

    return [f'  the relay in {tilde(relay.project) if relay.project else "a folder it does not name"} '
            f'(process {relay.pid}); end it with: agent-pair end {tilde(relay.folder)}' for relay in found]


def pinned(relay, home):
    """The library generation a running relay is pinned to (its config's release record), when that generation is a
    whole folder under the home's library; else None (a legacy relay, one saved before pins, or one started from a
    checkout). decision: relays-keep-their-release"""
    try:
        record = json.loads(Path(relay.folder, 'config.json').read_text()).get('release')
    except (OSError, ValueError, AttributeError):
        return None
    name = record.get('generation') if isinstance(record, dict) else None
    folder = Path(home, '.local/share/workbench/lib', str(name or ''))
    if not name or not re.fullmatch(r'gen-[0-9a-f]{16}', str(name)) or folder.is_symlink() or not folder.is_dir():
        return None
    return str(name)

