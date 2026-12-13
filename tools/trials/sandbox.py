"""A run's folder and the walls around it: the layout, the staged candidate, the clean environment, the traps, the
private tmux server, the owner's fingerprints (read only) and the processes a run leaves behind.

The relay, its hooks, the Workspace code, the controls and the tmux server all live in <run>/home. Only a real Claude
process runs with the owner's HOME (its sign-in lives there); its hooks are run with HOME=<run>/home and the run's own
socket, so every event takes the candidate's production path.
"""
from __future__ import annotations

from dataclasses import dataclass
import hashlib
import json
import os
from pathlib import Path
import pwd
import re
import shlex
import shutil
import signal
import stat
import subprocess
import sys
import time

REPO = Path(__file__).resolve().parents[2]
if str(REPO) not in sys.path:
    sys.path.insert(0, str(REPO))
from tools.trials.evidence import fingerprint_changes as _fingerprint_changes  # noqa: E402
REAL_HOME = Path(pwd.getpwuid(os.getuid()).pw_dir).resolve()
LIVE_SOCKET = 'workspace'
DESKTOP_TMUX = Path(f'/tmp/tmux-{os.getuid()}')
DESKTOP_RUNTIME = Path(f'/run/user/{os.getuid()}')
MARKER = 'WORKBENCH_TRIAL'           # in every process a run starts, so its leftovers can be found and stopped
COMPONENTS = 'agents,workspace,memory'
# Caller variables a run keeps: who runs, the terminal, the clock's zone, proxies, the thread caps agent-budget sets,
# and the test runner's marker (tests/support.py), so a run started by a test is among that test's leftovers too.
INHERITED = ('USER', 'LOGNAME', 'TERM', 'TZ', 'http_proxy', 'https_proxy', 'no_proxy', 'all_proxy', 'HTTP_PROXY',
             'HTTPS_PROXY', 'NO_PROXY', 'ALL_PROXY', 'SSL_CERT_FILE', 'SSL_CERT_DIR', 'OMP_NUM_THREADS', 'MKL_NUM_THREADS',
             'OPENBLAS_NUM_THREADS', 'NUMEXPR_NUM_THREADS', 'RAYON_NUM_THREADS', 'AGENT_BUDGET_CLAIM', 'WORKBENCH_STAGE')
# Programs a run must never reach, and stand-ins that only record. name -> (what it would do, stand-in answer or None)
REFUSED = {'poweroff': 'power the PC off', 'reboot': 'restart the PC', 'halt': 'halt the PC', 'shutdown': 'shut the PC down',
           'loginctl': 'end sessions or power the PC off', 'sudo': 'run anything as root', 'pkexec': 'run anything as root',
           'gsettings': 'change the desktop settings', 'dconf': 'change the desktop settings',
           'xdg-open': 'open files or pages on the desktop', 'xdg-terminal-exec': 'open a terminal window',
           'zenity': 'open a dialog on the desktop', 'ghostty': 'open a terminal window',
           'claude': 'start an agent (the relay never starts one)', 'codex': 'start an agent (the relay never starts one)'}
STANDINS = {'notify-send': 'show a notification on the desktop'}
SYSTEMCTL_READ = ('is-system-running',)   # the Workspace asks it before saving; answered "running", recorded as a stand-in


def git_common_root(repo=REPO):
    """The main checkout of this repository (a worktree's runs go to the main checkout's .scratch)."""
    result = subprocess.run(['git', '-C', str(repo), 'rev-parse', '--path-format=absolute', '--git-common-dir'],
                            capture_output=True, text=True, check=False)
    common = Path(result.stdout.strip()) if result.returncode == 0 and result.stdout.strip() else None
    return common.parent if common and common.name == '.git' else Path(repo)


def default_runs_root():
    return git_common_root() / '.scratch' / 'trials'


@dataclass(frozen=True)
class Layout:
    """Where everything of one run lives."""
    run: Path

    @property
    def home(self):
        return self.run / 'home'

    @property
    def project(self):
        return self.run / 'project'

    @property
    def bin(self):
        return self.run / 'bin'

    @property
    def evidence(self):
        return self.run / 'evidence'

    @property
    def agents(self):
        return self.run / 'agents'

    @property
    def runtime(self):
        return self.run / 'runtime'

    @property
    def socket(self):
        return self.run / 'tmux.sock'

    @property
    def tmux_tmp(self):
        return self.run / 'tmux-tmp'

    @property
    def settings(self):
        return self.run / 'trial.json'

    @property
    def traps_log(self):
        return self.evidence / 'traps.log'

    def make(self):
        for path in (self.project, self.bin, self.evidence, self.agents):
            path.mkdir(parents=True, exist_ok=True)
        self.home.mkdir(parents=True, exist_ok=True)
        for path in (self.runtime, self.tmux_tmp):
            path.mkdir(mode=0o700, parents=True, exist_ok=True)
            path.chmod(0o700)
        return self


class Refused(RuntimeError):
    """The run would reach something it must not: the Workspace socket, the default server, the owner's home."""


def check_socket(path):
    """An absolute socket of the run's own, never the Workspace's or one in the desktop's tmux or runtime folders."""
    path = Path(path)
    if not path.is_absolute() or path.name == LIVE_SOCKET or path.parent in (DESKTOP_TMUX, DESKTOP_RUNTIME) \
            or path.resolve().is_relative_to(DESKTOP_TMUX) or path.resolve().is_relative_to(DESKTOP_RUNTIME):
        raise Refused(f'{path}: a run uses an absolute socket of its own, never the Workspace one or a desktop server')
    if len(str(path)) > 100:
        raise Refused(f'{path}: too long for a unix socket; choose a shorter --runs-root')
    return path


OPENCODE_SANDBOX = 'opencode-sandbox'


def _work_tree(path):
    """The top of the git work tree holding path (or its nearest existing folder), or None."""
    existing = next((p for p in [Path(path), *Path(path).parents] if p.is_dir()), None)
    if existing is None:
        return None
    result = subprocess.run(['git', '-C', str(existing), 'rev-parse', '--show-toplevel'], capture_output=True, text=True,
                            check=False)
    return Path(result.stdout.strip()) if result.returncode == 0 and result.stdout.strip() else None


def opencode_sandboxes():
    """[(pid, start time as seconds since the epoch)] of this user's running opencode-sandbox processes: the sandbox's
    own program stays alive as the parent of its bubblewrap."""
    try:
        boot = next(float(line.split()[1]) for line in Path('/proc/stat').read_text().splitlines()
                    if line.startswith('btime '))
    except (OSError, StopIteration, ValueError):
        return []
    tick, found = os.sysconf('SC_CLK_TCK'), []
    for entry in Path('/proc').iterdir():
        if not entry.name.isdigit():
            continue
        try:
            if entry.stat().st_uid != os.getuid():
                continue
            argv = [os.fsdecode(a) for a in (entry / 'cmdline').read_bytes().split(b'\0') if a]
            if not any(Path(arg).name == OPENCODE_SANDBOX for arg in argv[:2]):
                continue
            ticks = int((entry / 'stat').read_text().rsplit(')', 1)[1].split()[19])
        except (OSError, ValueError, IndexError):
            continue
        found.append((int(entry.name), boot + ticks / tick))
    return found


def evidence_problem(run_dir, processes=None):
    """Why a run's evidence may not be written at run_dir, or ''. Inside a project, evidence goes only under the
    project root's own .scratch: the OpenCode sandbox masks <project root>/.scratch and nothing deeper, and only when
    the folder is there as the sandbox starts. So that .scratch must exist already (it is never made here), and no
    opencode-sandbox process may run at all while a run writes evidence: a sandbox of the previous release masked no
    .scratch, and one started before the folder was there keeps seeing it through its project bind. processes:
    [(pid, start time)], by default the running ones (opencode_sandboxes)."""
    run_dir = Path(run_dir).absolute()
    project = _work_tree(run_dir)
    if project is None:
        return ''
    scratch = project / '.scratch'
    if not run_dir.is_relative_to(scratch):
        return (f'{run_dir} lies in the project {project} outside its .scratch: the OpenCode sandbox masks only the '
                f"project root's own .scratch (never a nested one such as subdir/.scratch), so runs go only under {scratch}")
    if not scratch.is_dir():
        return (f'{scratch} does not exist yet. The OpenCode sandbox masks a project\'s .scratch only when it is there '
                'as the sandbox starts, so evidence in a .scratch made now could be visible to a sandbox already running. '
                f'Make {scratch}, end every OpenCode session, then run again.')
    running = sorted(pid for pid, _ in (opencode_sandboxes() if processes is None else processes))
    if running:
        return (f"OpenCode sandbox process{'es' if len(running) > 1 else ''} {', '.join(map(str, running))} "
                f"{'are' if len(running) > 1 else 'is'} running. While any runs, no evidence is written, whatever its "
                'age: a sandbox of the previous release masked no .scratch at all, and one started before '
                f'{scratch} existed keeps seeing it through its project bind. End every OpenCode session, then run again.')
    return ''


def check_run_home(home, owner_home):
    home, owner = Path(home).resolve(), Path(owner_home).resolve()
    if home == owner or owner.is_relative_to(home):
        raise Refused(f'{home} is the owner\'s home or holds it; a run stages its own home')
    return home


# --- staging the candidate --------------------------------------------------------------------------------------------

def stage(candidate, layout, env, log):
    """Install the candidate's agents, workspace and memory components into <run>/home with its own installer (files
    only: --target-home never activates anything). Returns the installer's output."""
    check_run_home(layout.home, REAL_HOME)
    result = subprocess.run([str(Path(candidate) / 'install.sh'), '--install', '--target-home', str(layout.home),
                             '--only', COMPONENTS], env=env, capture_output=True, text=True, timeout=300, check=False)
    log(f'staged {candidate} into {layout.home} (exit {result.returncode})')
    if result.returncode:
        raise RuntimeError('staging failed:\n' + result.stdout[-2000:] + result.stderr[-2000:])
    return result.stdout


def stage_digest(home):
    """The staged candidate as one digest: every file and link under home except its state folder (installer journals
    and backups carry times; the relay's state is written there), each read with the home's own path replaced, so two
    stagings of one candidate agree and any other staging differs."""
    home = Path(home)
    marker, hashed = str(home).encode(), hashlib.sha256()
    for folder, folders, files in os.walk(home, followlinks=False):
        relative = Path(folder).relative_to(home)
        if relative.parts[:2] == ('.local', 'state'):
            folders[:] = []
            continue
        folders.sort()
        for name in sorted(files) + sorted(f for f in folders if Path(folder, f).is_symlink()):
            path = Path(folder, name)
            data = b'link:' + os.fsencode(os.readlink(path)) if path.is_symlink() else path.read_bytes()
            hashed.update(os.fsencode(str(relative / name)) + b'\0' + hashlib.sha256(data.replace(marker, b'<HOME>')).digest())
    return hashed.hexdigest()


def candidate_identity(candidate):
    """The candidate checkout: its commit and a digest of what differs from it (changed, staged and untracked files)."""
    def git(*args):
        return subprocess.run(['git', '-C', str(candidate), *args], capture_output=True, check=False).stdout
    changes = hashlib.sha256(git('status', '--porcelain=v1', '-z') + b'\0' + git('diff', 'HEAD', '--binary')
                             + b'\0' + git('ls-files', '--others', '--exclude-standard', '-z')).hexdigest()
    return {'commit': git('rev-parse', 'HEAD').decode().strip(), 'changes': changes}


def account_identity(owner_home):
    """Whose run it is: the owner's home (a real Claude signs in from it) and the account running the harness."""
    uid = os.getuid()
    return {'home': str(Path(owner_home).resolve()), 'uid': uid, 'user': pwd.getpwuid(uid).pw_name}


def project_settings(project, owner_home):
    """(refused project settings, instruction files) for a run's agents' folder. --setting-sources project still loads
    project settings: a .claude/settings.json in the folder or at the top of the git repository holding it would add
    hooks of its own. Refused: a settings.json or settings.local.json that is a symbolic link (what it leads to can
    change unseen), one that is not a regular file or cannot be read, and a settings.json holding hooks or that is not
    JSON (it cannot be shown to hold none). The owner's home is no project root here (its .claude/settings.json is the
    user settings, which that option leaves out). CLAUDE.md files in the folder and above it are listed for review."""
    project, problems = Path(project), []
    for folder in _settings_roots(project, owner_home)[0]:
        for name in SETTINGS_FILES:
            path = folder / '.claude' / name
            kind, data = _settings_bytes(path)
            if kind == 'link':
                problems.append(f'{path} is a symbolic link: refused, as what it leads to can change unseen')
            elif kind not in (None, 'absent'):
                problems.append(f'{path} {kind}')
            elif data is not None and name == 'settings.json':
                try:
                    settings = json.loads(data)
                except ValueError:
                    problems.append(f'{path} is not JSON, so it cannot be shown to hold no hooks')
                    continue
                if isinstance(settings, dict) and settings.get('hooks'):
                    problems.append(f'{path} holds hooks')
    instructions = [str(folder / name) for folder in [project, *project.parents]
                    for name in ('CLAUDE.md', 'CLAUDE.local.md') if (folder / name).is_file()]
    return problems, instructions


SETTINGS_FILES = ('settings.json', 'settings.local.json')


def _settings_roots(project, owner_home):
    """([the agents' folder, the top of the repository holding it], that top), the owner's home left out."""
    project = Path(project)
    top = _work_tree(project)
    owner = Path(owner_home).resolve()
    roots = [project] + ([top] if top and top != project else [])
    return [folder for folder in roots if folder.resolve() != owner], top


def _settings_bytes(path):
    """(None, the bytes) for a regular file read once; else (what it is, None): 'absent', 'link', 'is not a regular
    file', 'cannot be read'."""
    try:
        info = path.lstat()
    except FileNotFoundError:
        return 'absent', None
    except OSError:
        return 'cannot be read', None
    if stat.S_ISLNK(info.st_mode):
        return 'link', None
    if not stat.S_ISREG(info.st_mode):
        return 'is not a regular file', None
    try:
        data = read_regular(path, info)
    except OSError:
        return 'cannot be read', None
    return (None, data) if data is not None else ('cannot be read', None)


def project_identity(project, owner_home):
    """The project settings a Claude started in a run's agents' folder would load: the repository holding the folder,
    and for each settings file that counts (settings.json and settings.local.json, in the folder and at the top of the
    repository) a digest of the bytes in effect: any edit at all changes it, hooks or not, and a link's target too."""
    project = Path(project)
    roots, top = _settings_roots(project, owner_home)
    settings = {}
    for label, folder in zip(('agents folder', 'repository'), roots):
        for name in SETTINGS_FILES:
            path = folder / '.claude' / name
            kind, data = _settings_bytes(path)
            if kind == 'link':
                try:
                    data = read_regular(os.path.realpath(path))
                except OSError:
                    data = None
                kind = 'link to ' + ('sha256:' + hashlib.sha256(data).hexdigest() if data is not None else 'nothing readable')
            settings[f'{label} {name}'] = 'sha256:' + hashlib.sha256(data).hexdigest() if kind is None else kind
    return {'repository': str(top) if top else None, 'settings': settings}


def executable_identity(path):
    """A program as a paid run is tied to it: its real path and a digest of its bytes."""
    real = Path(path).resolve()
    hashed = hashlib.sha256()
    with real.open('rb') as file:
        for block in iter(lambda: file.read(1 << 20), b''):
            hashed.update(block)
    return {'path': str(real), 'sha256': hashed.hexdigest()}


def trial_settings(candidate, layout):
    """trial.json: only the candidate's own Claude hooks, rendered for <run>/home, each run with the run's HOME and
    socket, and auto-memory off."""
    source = json.loads((Path(candidate) / 'payload/agents/claude-settings.json').read_text())
    prefix = shlex.join(['env', f'HOME={layout.home}', f'WORKSPACE_TMUX_SOCKET={layout.socket}'])
    hooks = {}
    for event, groups in (source.get('hooks') or {}).items():
        hooks[event] = []
        for group in groups:
            rendered = []
            for hook in group.get('hooks') or []:
                command = hook['command'].replace('@HOME@', str(layout.home))
                rendered.append({**hook, 'command': prefix + ' ' + command})
            hooks[event].append({**{k: v for k, v in group.items() if k != 'hooks'}, 'hooks': rendered})
    data = {'hooks': hooks, 'autoMemoryEnabled': False}
    layout.settings.write_text(json.dumps(data, indent=2) + '\n')
    return data


# --- the environment and the traps ---------------------------------------------------------------------------------------

def system_path(caller_path, layout, exclude=()):
    """The caller's PATH without folders in the owner's home, the caller's home or the run's own bin."""
    keep = []
    for entry in dict.fromkeys((caller_path or os.defpath).split(os.pathsep)):
        if not entry or not os.path.isabs(entry):
            continue
        try:
            resolved = Path(entry).resolve()
        except OSError:
            continue
        if resolved.is_relative_to(REAL_HOME) or any(resolved.is_relative_to(Path(x).resolve()) for x in exclude) \
                or resolved == layout.bin.resolve():
            continue
        keep.append(entry)
    return keep


def clean_env(layout, extra=None):
    """The environment of the run's tmux server and everything it starts: the run's home and socket, no screen, no
    session bus, no inherited tmux, agent or Workspace pointers, the traps first on PATH."""
    caller_home = os.environ.get('HOME', '')
    env = {key: os.environ[key] for key in INHERITED if key in os.environ}
    env.setdefault('TERM', 'xterm-256color')
    path = [str(layout.bin), str(layout.home / '.local/bin'),
            *system_path(os.environ.get('PATH'), layout, exclude=[caller_home] if caller_home else [])]
    env.update(HOME=str(layout.home), LANG='C.UTF-8', PATH=os.pathsep.join(path), PYTHONDONTWRITEBYTECODE='1',
               WORKSPACE_TMUX_SOCKET=str(check_socket(layout.socket)), TMUX_TMPDIR=str(layout.tmux_tmp),
               AGENT_PAIR_POWEROFF=str(layout.bin / 'poweroff'), AGENT_PAIR_SAVE_COMMAND='true',
               WAYLAND_DISPLAY='no-screen', XDG_RUNTIME_DIR=str(layout.runtime),
               DBUS_SESSION_BUS_ADDRESS='unix:path=' + str(layout.runtime / 'no-session-bus'), **{MARKER: str(layout.run)})
    env.update(extra or {})
    return env


def _trap_head(name, log):
    return f'''#!/bin/sh
# A trap of the trial harness (tools/trials/sandbox.py): a run may not reach the machine or its screen through {name}.
record() {{
    printf '%s\\t%s\\t%s\\t%s\\n' "$(printf '%s' "{name} $2" | tr '\\n\\t' '  ')" "$1" "$PWD" \\
        "$(tr '\\0\\n\\t' '   ' < /proc/$PPID/cmdline 2>/dev/null)" >> {shlex.quote(str(log))}
}}
'''


def write_traps(layout, real_tmux=None):
    """The traps in <run>/bin: each refused call or stand-in is recorded in the evidence's traps.log."""
    log = layout.traps_log
    log.parent.mkdir(parents=True, exist_ok=True)
    for name, why in REFUSED.items():
        _write(layout.bin / name, _trap_head(name, log) + f'record {shlex.quote(why)} "$*"\n'
               f'echo "trial: {name} refused: a run may not {why}" >&2\nexit 1\n')
    for name, why in STANDINS.items():
        _write(layout.bin / name, _trap_head(name, log) + f'record {shlex.quote("stand-in: " + why)} "$*"\nexit 0\n')
    reads = '|'.join(SYSTEMCTL_READ)
    _write(layout.bin / 'systemctl', _trap_head('systemctl', log) + f'''for arg in "$@"; do
    case $arg in -*) ;; {reads}) record "stand-in: asked whether the system runs" "$*"; echo running; exit 0 ;; *) break ;; esac
done
record "change services or power the PC off" "$*"
echo "trial: systemctl refused" >&2
exit 1
''')
    real_tmux = real_tmux or shutil.which('tmux', path=os.pathsep.join(system_path(os.environ.get('PATH'), layout)))
    if real_tmux:
        live = '|'.join(f'{shlex.quote(str(folder))}/*' for folder in (DESKTOP_TMUX, DESKTOP_RUNTIME))
        _write(layout.bin / 'tmux', _trap_head('tmux', log) + f'''name=
socket=
skip=
for arg in "$@"; do
    if [ -n "$skip" ]; then
        case $skip in -L) name=$arg ;; -S) socket=$arg ;; esac
        skip=
        continue
    fi
    case $arg in -L|-S|-f|-c|-T) skip=$arg ;; -L?*) name=${{arg#-L}} ;; -S?*) socket=${{arg#-S}} ;; --) break ;; -*) ;; *) break ;; esac
done
if [ "$name" = {LIVE_SOCKET} ]; then record "use the Workspace's tmux socket" "$*"; exit 1; fi
if [ -z "$socket" ]; then
    if [ -z "$name" ] && [ -n "$TMUX" ]; then socket=${{TMUX%%,*}}; else socket=${{TMUX_TMPDIR:-/tmp}}/tmux-$(id -u)/${{name:-default}}; fi
fi
case $socket in {live}) record "reach a tmux server of the desktop ($socket)" "$*"; exit 1 ;; esac
exec {shlex.quote(real_tmux)} "$@"
''')
    return log


def _write(path, text, mode=0o755):
    path.write_text(text)
    path.chmod(mode)


# --- the private tmux server ----------------------------------------------------------------------------------------------

class Tmux:
    """The run's own tmux server on <run>/tmux.sock."""

    def __init__(self, layout, env):
        self.socket, self.env = check_socket(layout.socket), env

    def __call__(self, *args, check=True):
        result = subprocess.run(['tmux', '-S', str(self.socket), *map(str, args)], env=self.env, capture_output=True,
                                text=True, check=False, timeout=30)
        if check and result.returncode:
            raise RuntimeError(f'tmux {" ".join(map(str, args))}: {result.stderr.strip()}')
        return result.stdout.rstrip('\n')

    def option(self, pane, name):
        return self('display-message', '-p', '-t', pane, '#{' + name + '}', check=False)

    def alive(self):
        return subprocess.run(['tmux', '-S', str(self.socket), 'list-sessions'], env=self.env, capture_output=True,
                              check=False, timeout=30).returncode == 0

    def kill(self):
        if self.socket.exists():
            subprocess.run(['tmux', '-S', str(self.socket), 'kill-server'], env=self.env, capture_output=True,
                           check=False, timeout=30)


# --- the owner's fingerprints (read only) --------------------------------------------------------------------------------

FILES = ('.local/bin/agent-pair', '.local/bin/workspace-control', '.local/share/workspace/workspace.py',
         '.claude/settings.json')
LINKS = ('.local/share/workbench/lib/current',)
# Generation names are digests of their files: nothing private.
LISTINGS = ('.local/share/workbench/lib',)
# The owner's relay and Workspace state, file by file and inside every folder: each file's path digest, size,
# modification time and, for a small file, a digest of its content (the shutdown choice and last.json included). Only
# digests are stored: relay ids, workspace keys and contents never reach the evidence. Not ~/.local/state/agent-claims:
# every agent-budget job on the machine (this run's own claim too) adds and removes a file there; the run's relay reads
# the claims of <run>/home.
TREES = ('.local/state/agent-pair', '.local/state/workspace')
SMALL = 1 << 20   # bytes: content digests for files up to this size
# A saved workspace record (wb_workspace.storage): the owner's Workspace monitor rewrites an open workspace's record
# every minute with nothing new but last_seen, its heartbeat. Such a record is fingerprinted by its content without
# last_seen (size and time left out); every other change to it (closed, windows, folder, label) still shows.
RECORD = re.compile(r'workspaces/[0-9a-f]{32}\.json')


def name_digest(text):
    """A path or name as the evidence keeps it: the first 16 hex digits of its SHA-256."""
    return hashlib.sha256(str(text).encode()).hexdigest()[:16]


SPECIAL = {stat.S_IFIFO: 'fifo', stat.S_IFSOCK: 'socket', stat.S_IFCHR: 'device', stat.S_IFBLK: 'device'}


def read_regular(path, expected=None):
    """The bytes of a regular file, read once through one descriptor: opened without following a link and without
    blocking, then checked to be a regular file (and, given an lstat result, the same file). None when it is not."""
    fd = os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK | os.O_CLOEXEC)
    try:
        info = os.fstat(fd)
        if not stat.S_ISREG(info.st_mode) or (expected is not None and (info.st_dev, info.st_ino) !=
                                               (expected.st_dev, expected.st_ino)):
            return None
        chunks = []
        while chunk := os.read(fd, 1 << 16):
            chunks.append(chunk)
        return b''.join(chunks)
    finally:
        os.close(fd)


def _record_digest(relative, data):
    """The digest of a saved workspace record without its heartbeat, or None for any other file."""
    if not RECORD.fullmatch(str(relative)):
        return None
    try:
        record = json.loads(data)
    except ValueError:
        return None
    if not isinstance(record, dict) or 'windows' not in record:
        return None
    record.pop('last_seen', None)
    return 'record:' + hashlib.sha256(json.dumps(record, sort_keys=True).encode()).hexdigest()


def _tree(root):
    """{path digest: [size, mtime_ns, content digest or None]} for every regular file under root, ['folder'] for every
    folder (a new empty relay folder counts), links not followed (['link', digest of its target]), and any other entry
    by its type only (['fifo'], ['socket'], ['device']): a FIFO is never opened, as opening one with no writer blocks
    for ever. Only a file lstat shows regular, and still regular and the same once opened, is read. 'absent' when root
    is not there."""
    if not root.is_dir():
        return 'absent' if not root.exists() else 'not a folder'
    found = {}
    for folder, folders, files in os.walk(root, followlinks=False):
        folders.sort()
        for name in folders:
            if not Path(folder, name).is_symlink():
                found[name_digest(Path(folder, name).relative_to(root))] = ['folder']
        for name in sorted(files) + [f for f in folders if Path(folder, f).is_symlink()]:
            path = Path(folder, name)
            key = name_digest(path.relative_to(root))
            try:
                info = path.lstat()
                if stat.S_ISLNK(info.st_mode):
                    found[key] = ['link', name_digest(os.readlink(path))]
                    continue
                if not stat.S_ISREG(info.st_mode):
                    found[key] = [SPECIAL.get(stat.S_IFMT(info.st_mode), 'special')]
                    continue
                content = None
                if info.st_size <= SMALL:
                    data = read_regular(path, info)
                    if data is None:
                        found[key] = ['changed while read']
                        continue
                    record = _record_digest(path.relative_to(root), data)
                    if record:
                        found[key] = [None, None, record]
                        continue
                    content = hashlib.sha256(data).hexdigest()
                found[key] = [info.st_size, info.st_mtime_ns, content]
            except OSError as error:
                found[key] = ['unreadable', error.errno]
    return found


fingerprint_changes = _fingerprint_changes   # the checker's reading of two fingerprints (evidence.py)
file_tree = _tree   # a folder's files and folders at every depth, as digests (the restore drill compares relay folders)


def _digest(path):
    try:
        if path.is_symlink():
            return 'link:' + os.readlink(path)
        if not path.is_file():
            return 'absent' if not path.exists() else 'not a file'
        hashed = hashlib.sha256()
        with path.open('rb') as file:
            for block in iter(lambda: file.read(1 << 16), b''):
                hashed.update(block)
        return 'sha256:' + hashed.hexdigest()
    except OSError as error:
        return f'unreadable: {error.strerror}'


def _listing(path):
    try:
        return sorted(entry.name for entry in os.scandir(path))
    except FileNotFoundError:
        return 'absent'
    except OSError as error:
        return f'unreadable: {error.strerror}'


def fingerprint(owner_home, desktop_tmux=DESKTOP_TMUX, since=None):
    """The owner's state as stat and hash only (read only, nothing printed): the installed relay and Workspace entry
    points, the library generation, Claude's user settings, the relay and Workspace state folders file by file (TREES:
    the PC-wide shutdown choice is in there), and the desktop's tmux sockets. A relay of the owner's that runs during a
    trial rewrites its status, so it changes them: run a trial with none running. With since (a time), 'review' holds the
    path digests of the files under ~/ai-memory changed after it: other agents write there too, so they are for a person
    to read, never compared."""
    home = Path(owner_home)
    items = {}
    for rel in FILES:
        items['file ~/' + rel] = _digest(home / rel)
    for rel in LINKS:
        path = home / rel
        items['link ~/' + rel] = os.readlink(path) if path.is_symlink() else 'absent' if not path.exists() else 'not a link'
    for rel in LISTINGS:
        items['listing ~/' + rel] = _listing(home / rel)
    for rel in TREES:
        items['tree ~/' + rel] = _tree(home / rel)
    items['listing desktop tmux folder'] = _listing(desktop_tmux)
    data = {'taken': time.time(), 'items': items}
    if since is not None:
        changed = []
        memory = home / 'ai-memory'
        for root, folders, files in os.walk(memory) if memory.is_dir() else []:
            folders[:] = [f for f in folders if f != '.git']
            for name in files:
                path = Path(root, name)
                try:
                    if path.lstat().st_mtime > since:
                        changed.append(name_digest(path.relative_to(home)))
                except OSError:
                    continue
        data['review'] = {'ai-memory files changed during the run (path digests)': sorted(changed)}
    return data


# --- what a run leaves behind ---------------------------------------------------------------------------------------------

def leftovers(run):
    """Processes still carrying this run's marker in their environment, except this process and its parents."""
    marker = f'{MARKER}={run}'.encode()
    mine, pid = {os.getpid()}, os.getpid()
    while pid > 1:
        try:
            pid = int(Path(f'/proc/{pid}/stat').read_text().rsplit(')', 1)[1].split()[1])
        except (OSError, ValueError, IndexError):
            break
        mine.add(pid)
    found = []
    for entry in Path('/proc').iterdir():
        if not entry.name.isdigit() or int(entry.name) in mine:
            continue
        try:
            if marker in (entry / 'environ').read_bytes().split(b'\0'):
                found.append((int(entry.name), (entry / 'cmdline').read_bytes().replace(b'\0', b' ').decode(errors='replace')))
        except OSError:
            continue
    return found


def stop_leftovers(run, grace=5.0):
    """TERM, then KILL after grace, for each process still carrying the run's marker. Returns what was found."""
    found = leftovers(run)
    for pid, _ in found:
        try:
            os.kill(pid, signal.SIGTERM)
        except OSError:
            pass
    deadline = time.monotonic() + grace
    while time.monotonic() < deadline and leftovers(run):
        time.sleep(0.2)
    for pid, _ in leftovers(run):
        try:
            os.kill(pid, signal.SIGKILL)
        except OSError:
            pass
    return found
