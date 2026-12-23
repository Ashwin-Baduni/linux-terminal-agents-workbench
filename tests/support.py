"""The staged home every suite tests: the repository's files, installed into a scratch folder.

Suites call home() at import. Under tests/run.py it returns the staged home the runner
made (HOME points at it). Run directly, it stages a fresh home, runs the same command
again inside it, and exits with that result. A suite never falls back to the code
installed in the real home.

Safety at run time. The suites run on a desktop where a real Workspace, real agents and a
relay that may power the PC off are running. environment() gives every suite (the runner's
and a direct run's) an environment that cannot reach them by mistake:
  - HOME is the staged home, never the real one nor a folder inside it (check_home() raises LiveHome);
    the scratch folder holding it goes in scratch_root() (/tmp first), never the caller's TMPDIR, and
    TMPDIR is a private folder in that scratch folder;
  - tmux: TMUX and TMUX_PANE (an agent's shell inside the Workspace carries the live server's)
    are dropped, TMUX_TMPDIR is a private folder, and WORKSPACE_TMUX_SOCKET is
    workbench-tests-<pid>; the live socket name 'workspace' raises LiveSocket in check_socket()
    and home(); the tmux trap refuses it and any server in the desktop's tmux or runtime folder,
    also through a TMUX a test passes on, so a bare `tmux` meets only the run's own empty socket;
  - no screen: DISPLAY is dropped, WAYLAND_DISPLAY names no socket, XDG_RUNTIME_DIR is a private
    folder (GTK's fallback finds no desktop socket there) and the session bus address names no
    bus; a test that needs a screen uses virtual_display();
  - an allowlist: of the caller's variables only those in INHERITED pass (who runs, the terminal
    type, the temporary folder, proxies, thread caps, WORKBENCH_ONLINE); every override the payload
    or Python reads (AGENT_PAIR_*, WORKSPACE_*, PYTHONPATH, the agents' and XDG folders, ...) is
    dropped, so every application folder follows HOME into the staged home; LANG is C.UTF-8;
  - the relay: AGENT_PAIR_POWEROFF is the poweroff trap and AGENT_PAIR_SAVE_COMMAND is `true`;
  - PATH: the traps, the staged ~/.local/bin, the inherited PATH without any folder in the real
    home, then links to the tools in TOOLS_FROM_HOME that only the real home's folders hold;
  - the traps (TRAPS, plus tmux) record each call in trapped.log, one line per call, and fail; a
    read-only use runs the real program. A test that needs one of them puts its own stand-in first
    on PATH, as before.
After each suite, check_after() reports what the traps recorded and the processes still running
with this home's WORKBENCH_STAGE marker, which it lists and then stops by pid.

Results. tests/run.py starts each suite script through a bootstrap that calls record_results()
first, so a unittest suite's counts (passed and skipped apart) reach the runner.
"""
import contextlib
from dataclasses import dataclass
import json
import os
from pathlib import Path
import pwd
import select
import shlex
import shutil
import signal
import subprocess
import sys
import tempfile
import time

REPO = Path(__file__).resolve().parent.parent
if str(REPO) not in sys.path:
    sys.path.insert(0, str(REPO))

from installer.manifest import load  # noqa: E402
from installer.stage import MARKER, stage  # noqa: E402

REAL_HOME = Path(pwd.getpwuid(os.getuid()).pw_dir).resolve()
LIVE_SOCKET = 'workspace'                         # the Workspace's own tmux server
LIVE_TMUX_DIR = f'/tmp/tmux-{os.getuid()}'        # where tmux keeps the desktop's servers
LIVE_RUNTIME_DIR = f'/run/user/{os.getuid()}'     # the desktop's Wayland socket, session bus, agent-terminal servers
# The only variables a suite inherits from the caller. Everything else is dropped: an override the payload reads
# (AGENT_PAIR_*, WORKSPACE_*, AGENT_BUDGET_*, OCSB_*, CLAUDE_*/CODEX_* folders, XDG_*_HOME), one Python reads
# (PYTHONPATH, PYTHONHOME, PYTHONSTARTUP) or a key to the desktop (SSH_AUTH_SOCK, XAUTHORITY, a session bus) could
# lead a suite to the host's files, modules or programs instead of this checkout's. Application folders are left
# unset, so each follows HOME into the staged home.
INHERITED = (
    'USER', 'LOGNAME', 'TERM', 'TZ',             # who runs, the terminal type, the clock's zone
    # The online checks (WORKBENCH_ONLINE) reach the network as the caller does.
    'http_proxy', 'https_proxy', 'no_proxy', 'all_proxy', 'HTTP_PROXY', 'HTTPS_PROXY', 'NO_PROXY', 'ALL_PROXY',
    'SSL_CERT_FILE', 'SSL_CERT_DIR',
    # The thread caps `agent-budget run` sets for the job the run was started as.
    'OMP_NUM_THREADS', 'MKL_NUM_THREADS', 'OPENBLAS_NUM_THREADS', 'NUMEXPR_NUM_THREADS', 'VECLIB_MAXIMUM_THREADS',
    'RAYON_NUM_THREADS',
    'SHELL', 'TERMINFO', 'TERMINFO_DIRS',        # programs and terminal descriptions: kept only outside the real home
    'WORKBENCH_ONLINE',                          # switches the tests themselves define
)
OUTSIDE_THE_REAL_HOME_ONLY = ('SHELL', 'TERMINFO', 'TERMINFO_DIRS')
# Set by environment() itself, whatever the caller had.
SET_HERE = ('HOME', 'WORKBENCH_STAGE', 'WORKBENCH_NESTED', 'LANG', 'PYTHONDONTWRITEBYTECODE', 'GIT_CONFIG_NOSYSTEM',
            'PATH', 'TMPDIR',
            'TMUX_TMPDIR', 'WORKSPACE_TMUX_SOCKET', 'AGENT_PAIR_POWEROFF', 'AGENT_PAIR_SAVE_COMMAND', 'WAYLAND_DISPLAY',
            'AGENT_PAIR_BANNER',
            'XDG_RUNTIME_DIR', 'DBUS_SESSION_BUS_ADDRESS')
# Where a run's scratch folder may go: the system's own temporary folders, never one the caller names (TMPDIR, TEMP,
# TMP could lead into a home folder) and never one inside the real home.
SCRATCH_ROOTS = ('/tmp', '/var/tmp', '/usr/tmp')
LOCALE = 'C.UTF-8'   # one locale for every run, whatever the caller's LANG and LC_* say
# Variables known to point a suite at the live machine. None is in INHERITED; the list stays as the record of what an
# agent's shell on the desktop carries, and test_test_safety.py checks each is dropped.
INHERITED_LIVE = ('TMUX', 'TMUX_PANE', 'AGENT_PAIR_DIR', 'AGENT_PAIR_ROLE', 'AGENT_PAIR_STATE', 'AGENT_PAIR_CLAIMS',
                  'AGENT_PAIR_BIN', 'AGENT_PAIR_CLAUDE_BIN', 'AGENT_PAIR_CODEX_BIN', 'AGENT_PAIR_OPENCODE_BIN',
                  'WORKSPACE_STATE_DIR', 'WORKSPACE_AGENT_PAIR', 'WORKSPACE_AGENT_CHAIN', 'WORKSPACE_CONTROL',
                  'AGENT_BUDGET_HOME', 'CODEX_APP_SERVER_SOCKET', 'WORKBENCH_VIRTUAL_DISPLAY')
# tests/run.py names a file here for each suite; the suite's unittest counts go to it (see record_results()).
RESULTS = 'WORKBENCH_RESULTS'
# Developer tools a suite may run that live only in the real home's PATH folders (uv supplies pyte to menu-live).
TOOLS_FROM_HOME = ('uv',)
# Programs a test must never reach: name -> (what it would do, first words that run the real program instead).
TRAPS = {
    'poweroff': ('power the PC off', ()),
    'reboot': ('restart the PC', ()),
    'halt': ('halt the PC', ()),
    'shutdown': ('shut the PC down', ()),
    'systemctl': ('change services or power the PC off',
                  ('', 'is-system-running', 'is-active', 'is-enabled', 'is-failed', 'status', 'show', 'cat',
                   'list-units', 'list-unit-files', 'list-timers', 'list-sockets', 'list-jobs', 'list-dependencies',
                   'get-default', 'show-environment')),
    'loginctl': ('end sessions or power the PC off', ()),
    'systemd-run': ('start a program in a scope or service of the real service manager', ()),
    'sudo': ('run anything as root', ()),
    'pkexec': ('run anything as root', ()),
    'apt': ('change packages', ('list', 'show', 'policy', 'search', 'depends', 'rdepends')),
    'apt-get': ('change packages', ()),
    'snap': ('change snaps', ('list', 'info', 'version', 'find', 'connections', 'services', 'changes', 'known')),
    'gsettings': ('change the desktop settings', ('get', 'list-schemas', 'list-relocatable-schemas', 'list-keys',
                                                  'list-children', 'list-recursively', 'range', 'describe', 'writable')),
    'dconf': ('change the desktop settings', ('read', 'list', 'dump')),
    'notify-send': ('show notifications on the desktop', ()),
    'xdg-open': ('open files or pages on the desktop', ()),
    'xdg-terminal-exec': ('open terminal windows on the desktop', ()),
    'zenity': ("open dialogs on the desktop (only on a virtual_display() of the test's own)", ()),
    'claude': ('start a real agent', ()),
    'codex': ('start a real agent', ()),
}
SAFETY_FOLDER = 'test-safety'       # next to the staged home: traps, tools, private runtime and tmux folders
TRAPS_MARK = '.workbench-traps'     # marks a traps folder, so a nested environment() never takes a trap for the real one
_DISPLAY_KEYS = ('DISPLAY', 'WAYLAND_DISPLAY', 'XDG_RUNTIME_DIR', 'GDK_BACKEND', 'WORKBENCH_VIRTUAL_DISPLAY')


class LiveHome(RuntimeError):
    """A suite would run with the real home as HOME."""


class LiveSocket(RuntimeError):
    """A test asked for the live Workspace's tmux socket."""


def stage_everything(home):
    """Stage every component, the optional ones too, so each suite finds the files it tests."""
    return stage(home, list(load(REPO).components))


def check_home(home):
    """home, unless it is the real home, a folder holding it or a folder inside it: then LiveHome."""
    resolved = Path(home).resolve()
    if REAL_HOME.is_relative_to(resolved) or resolved.is_relative_to(REAL_HOME):
        raise LiveHome(f'{home} is the real home, holds it or lies inside it; the suites run in a staged scratch home.')
    return home


def scratch_root():
    """The folder a run's scratch folder goes in: the first of SCRATCH_ROOTS that is a writable folder outside the
    real home. The caller's TMPDIR is not consulted."""
    for root in map(Path, SCRATCH_ROOTS):
        try:
            if root.is_dir() and os.access(root, os.W_OK | os.X_OK) and not _in_real_home(root) \
                    and not REAL_HOME.is_relative_to(root.resolve()):
                return root
        except OSError:
            continue
    raise LiveHome('No system temporary folder outside the real home (' + ', '.join(SCRATCH_ROOTS) + ') is writable.')


def check_socket(name):
    """name, unless it is the live Workspace's tmux socket (the name 'workspace', or a path into the desktop's tmux
    folder): then LiveSocket."""
    path = os.path.normpath(os.path.abspath(name)) if '/' in name else ''
    if name == LIVE_SOCKET or path.startswith(LIVE_TMUX_DIR + '/'):
        raise LiveSocket(f'{name!r} is the live Workspace tmux socket; a test uses a socket of its own.')
    return name


def environment(home):
    """The environment for a suite running inside a staged home (see the notes at the top). Makes the traps and the
    private folders in <scratch>/test-safety, next to the home, on first use."""
    home = Path(home)
    check_home(home)
    safety = home.parent / SAFETY_FOLDER
    runtime = _private_folder(safety / 'runtime')
    traps, path = _traps_and_path(home, safety, os.environ.get('PATH', os.defpath))
    env = {key: value for key, value in os.environ.items()
           if key in INHERITED and (key not in OUTSIDE_THE_REAL_HOME_ONLY or not any(
               _in_real_home(entry) for entry in value.split(os.pathsep) if entry))}
    env.update(HOME=str(home), WORKBENCH_STAGE=str(home), LANG=LOCALE, PYTHONDONTWRITEBYTECODE='1', GIT_CONFIG_NOSYSTEM='1',
               WORKBENCH_NESTED='1',   # a runner started inside a suite opens no pool of its parent's size (tests/run.py)
               # The suites' temporary files stay in the run: a private folder next to the home (a short path, as unix
               # sockets made under it have a length limit), removed with the run's scratch folder.
               PATH=path, TMPDIR=str(_private_folder(home.parent / 'tmp')), TMUX_TMPDIR=str(_private_folder(safety / 'tmux')),
               WORKSPACE_TMUX_SOCKET=check_socket(f'workbench-tests-{os.getpid()}'),
               AGENT_PAIR_POWEROFF=str(traps / 'poweroff'), AGENT_PAIR_SAVE_COMMAND='true',
               AGENT_PAIR_BANNER='none',   # no relay of a test starts the banner sender (test_banner.py names its own)
               # No window from a test may reach the real screen. Without DISPLAY and WAYLAND_DISPLAY, GTK still falls
               # back to wayland-0 in XDG_RUNTIME_DIR, so WAYLAND_DISPLAY names one that does not exist and the runtime
               # folder is private; tools that hand a window to a running app over the session bus find no bus.
               WAYLAND_DISPLAY='workbench-tests-no-screen', XDG_RUNTIME_DIR=str(runtime),
               DBUS_SESSION_BUS_ADDRESS='unix:path=' + str(runtime / 'no-session-bus'))
    return env


def home():
    staged = os.environ.get('WORKBENCH_STAGE')
    if not staged:
        scratch = Path(tempfile.mkdtemp(prefix='workbench-test-', dir=scratch_root()))
        try:
            stage_everything(scratch / 'home')
            # The same interpreter by its path: the suite's PATH holds no folder of the real home.
            code = subprocess.run([sys.executable, *sys.orig_argv[1:]], env=environment(scratch / 'home')).returncode
            problems = check_after(scratch / 'home', say=lambda line: print(line, flush=True))
            for problem in problems:
                print('SAFETY: ' + problem, flush=True)
            code = code or (1 if problems else 0)
        finally:
            shutil.rmtree(scratch, ignore_errors=True)
        sys.exit(code)
    # A stage to reuse: refused first if it is, holds or lies inside the real home. The staging helper allows a folder
    # inside the real home, so a correctly marked stage there would pass every check below.
    staged = Path(check_home(staged))
    try:
        marker = json.loads((staged / MARKER).read_text())
    except (OSError, ValueError):
        sys.exit(f'{staged} is not a staged home; run the suites through tests/run.py.')
    if Path.home() != staged:
        sys.exit(f'HOME must be the staged home {staged}, not {Path.home()}.')
    if Path(marker['repository']) != REPO:
        sys.exit(f'{staged} was staged from {marker["repository"]}, not this checkout.')
    check_socket(os.environ.get('WORKSPACE_TMUX_SOCKET', LIVE_SOCKET))   # unset means the live one
    return staged


def load_menu(path, name='menu'):
    """The right-click menu: menu.py at path, loaded fresh with its package wb_menu, so a test that replaces a name in
    one of its modules reaches no other loading. The package is the one beside path (a checkout); without one, the
    staged home's installed library."""
    import importlib.util
    library = Path(path).resolve().parent / 'lib'
    if not (library / 'wb_menu').is_dir():
        library = Path(home()) / '.local/share/workbench/lib/current'
    for loaded in [n for n in sys.modules if n == 'wb_menu' or n.startswith('wb_menu.')]:
        del sys.modules[loaded]
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    sys.path.insert(0, str(library))
    try:
        spec.loader.exec_module(module)
    finally:
        sys.path.remove(str(library))
    return module


# --- the counts a suite hands the runner -----------------------------------------------------------------------------

_recording = []


def record_results(path):
    """Make this process's outermost unittest run append its counts to path, one JSON line, for tests/run.py (whose
    bootstrap calls this before it runs a suite script): the tests found, started and executed, how many passed,
    failed and errored, each skipped test with its reason, and each expected failure and unexpected success by name.
    unittest's own summary counts skipped tests among those it ran
    ("Ran 65 tests ... OK (skipped=1)"), which once had 64 passes published as 65. A unittest run nested inside a
    test is not recorded. Without a path, nothing changes."""
    import unittest
    if not path or _recording:
        return
    _recording.append(path)
    original, depth = unittest.TextTestRunner.run, [0]

    def run(runner, test):
        passed, begun, make = [], [], runner._makeResult

        def counting():
            result = make()
            add, start = result.addSuccess, result.startTest

            def success(case):
                passed.append(case)
                add(case)

            def started(case):
                begun.append(_test_name(case))
                start(case)
            result.addSuccess, result.startTest = success, started
            return result

        found = test.countTestCases()
        depth[0] += 1
        runner._makeResult = counting
        try:
            result = original(runner, test)
        finally:
            depth[0] -= 1
            runner._makeResult = make
        if depth[0] == 0:
            # started: unittest's testsRun, every test begun, skipped ones included. executed: those that reached an
            # outcome other than a skip (a skipped subtest, or a class skipped in setUpClass, is not a whole test).
            whole_skips = sum(1 for case, _ in result.skipped
                              if isinstance(case, unittest.TestCase) and not hasattr(case, 'test_case'))
            line = {'found': found, 'started': result.testsRun, 'executed': max(0, result.testsRun - whole_skips),
                    'passed': len(passed), 'failed': len(result.failures), 'errors': len(result.errors),
                    'skipped': [[_test_name(case), reason] for case, reason in result.skipped],
                    'expected_failures': [_test_name(case) for case, _ in result.expectedFailures],
                    'unexpected_successes': [_test_name(case) for case in result.unexpectedSuccesses],
                    # Names and outcomes (decision: a-pool-of-test-runners): every test begun, and one entry per
                    # outcome, a subtest's and a class's or module's as what they are.
                    'begun': begun,
                    'tests': [_outcome(case, 'passed') for case in passed]
                    + [_outcome(case, 'failed') for case, _ in result.failures]
                    + [_outcome(case, 'error') for case, _ in result.errors]
                    + [_outcome(case, 'failed as expected') for case, _ in result.expectedFailures]
                    + [_outcome(case, 'passed unexpectedly') for case in result.unexpectedSuccesses]
                    + [_outcome(case, 'skipped', reason=reason) for case, reason in result.skipped]}
            with open(path, 'a') as file:
                file.write(json.dumps(line) + '\n')
        return result

    unittest.TextTestRunner.run = run


def _test_name(case):
    """Class.test for a test in the suite's own script, the full id otherwise; a subtest counts as its test."""
    return getattr(case, 'test_case', case).id().removeprefix('__main__.')


def _outcome(case, outcome, **more):
    """One outcome for the record: {'id', 'outcome'}, with 'subtest' for a subtest's own outcome and 'level' ('class'
    or 'module') for one unittest gives a setUpClass, setUpModule or their tear-downs, which is no single test."""
    import unittest
    entry = {'id': _test_name(case), 'outcome': outcome}
    if hasattr(case, 'test_case'):
        entry['subtest'] = case._subDescription()
    elif not isinstance(case, unittest.TestCase):
        entry['level'] = 'module' if 'Module' in entry['id'].split(' ', 1)[0] else 'class'
    return {**entry, **more}


# --- after a suite: what the traps recorded, what is still running --------------------------------------------------

def take_trap_calls(home):
    """The calls the traps recorded since the last look. The log is moved aside (kept in the scratch folder)."""
    log = Path(home).parent / SAFETY_FOLDER / 'trapped.log'
    seen = log.with_name(f'trapped-{time.time_ns()}.log')
    try:
        log.rename(seen)
    except FileNotFoundError:
        return []
    return seen.read_text(errors='replace').splitlines()


def leftovers(home):
    """Processes still running with this staged home's marker (WORKBENCH_STAGE) in their environment, except this
    process and its parents: [(pid, command line)]."""
    marker = b'WORKBENCH_STAGE=' + os.fsencode(str(home))
    mine = _ancestors()
    found = []
    for entry in Path('/proc').iterdir():
        if not entry.name.isdigit() or int(entry.name) in mine:
            continue
        try:
            if marker in (entry / 'environ').read_bytes().split(b'\0'):
                command = (entry / 'cmdline').read_bytes().replace(b'\0', b' ').decode(errors='replace').strip()
                found.append((int(entry.name), command or '(exiting)'))
        except OSError:
            continue
    return sorted(found)


def stop(pids, home, grace=5.0):
    """End leftover processes by pid: TERM, then KILL for any still running after grace seconds. A pid is signalled
    only while it still carries this home's marker, since a pid can be reused. Returns the pids that needed KILL."""
    def still(pid):
        return any(found == pid for found, _ in leftovers(home))

    for pid in pids:
        if still(pid):
            with contextlib.suppress(OSError):
                os.kill(pid, signal.SIGTERM)
    deadline = time.monotonic() + grace
    while time.monotonic() < deadline and any(still(pid) for pid in pids):
        time.sleep(0.2)
    killed = [pid for pid in pids if still(pid)]
    for pid in killed:
        with contextlib.suppress(OSError):
            os.kill(pid, signal.SIGKILL)
    return killed


def check_after(home, wait=2.0, say=print):
    """After a suite: the processes it left running (listed through say, then stopped by pid) and the calls its traps
    recorded. Returns the problems, one line each; empty when the suite left nothing behind."""
    left = leftovers(home)
    deadline = time.monotonic() + wait
    while left and time.monotonic() < deadline:   # a helper may be in its last moment
        time.sleep(0.2)
        left = leftovers(home)
    if left:
        say('Left running by this suite (stopping them by pid):')
        for pid, command in left:
            say(f'  pid {pid}: {command}')
        killed = stop([pid for pid, _ in left], home)
        if killed:
            say('  needed KILL: ' + ' '.join(map(str, killed)))
    problems = [f'left running: pid {pid}: {command}' for pid, command in left]
    return problems + ['trapped call: ' + line for line in take_trap_calls(home)]


# --- a screen of the test's own ----------------------------------------------------------------------------------------

@dataclass(frozen=True)
class Display:
    name: str       # ':N', the value of DISPLAY
    runtime: Path   # the private XDG_RUNTIME_DIR


@contextlib.contextmanager
def virtual_display(screen='1280x800x24'):
    """A virtual X display of the test's own: Xvfb on a free display number, never the live screen. Inside the block,
    DISPLAY names it, WAYLAND_DISPLAY is unset, XDG_RUNTIME_DIR is a private folder, GDK_BACKEND is x11 and
    WORKBENCH_VIRTUAL_DISPLAY marks it (the zenity trap lets dialogs open there only). After it, os.environ is as it
    was and Xvfb has stopped. Yields a Display. Needs Xvfb: skip a test with shutil.which('Xvfb')."""
    runtime = Path(tempfile.mkdtemp(prefix='workbench-display-'))
    saved = {key: os.environ.get(key) for key in _DISPLAY_KEYS}
    server = None
    try:
        server, name = _start_xvfb(screen, runtime)
        os.environ.update(DISPLAY=name, XDG_RUNTIME_DIR=str(runtime), GDK_BACKEND='x11', WORKBENCH_VIRTUAL_DISPLAY=name)
        os.environ.pop('WAYLAND_DISPLAY', None)
        yield Display(name, runtime)
    finally:
        for key, value in saved.items():
            if value is None:
                os.environ.pop(key, None)
            else:
                os.environ[key] = value
        if server:
            _end(server)
        shutil.rmtree(runtime, ignore_errors=True)


def _start_xvfb(screen, runtime, first=100, last=1000, timeout=10.0):
    """Start Xvfb on the first free display number from first (the zenity trap counts on 100 and up, far from the
    desktop's own); -displayfd says when it accepts clients."""
    env = {k: v for k, v in os.environ.items() if k not in ('DISPLAY', 'WAYLAND_DISPLAY')}
    env['XDG_RUNTIME_DIR'] = str(runtime)
    for number in range(first, last):
        if Path(f'/tmp/.X{number}-lock').exists() or Path(f'/tmp/.X11-unix/X{number}').exists():
            continue
        read_end, write_end = os.pipe()
        try:
            server = subprocess.Popen(['Xvfb', f':{number}', '-screen', '0', screen, '-nolisten', 'tcp',
                                       '-displayfd', str(write_end)], pass_fds=(write_end,), env=env,
                                      stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        finally:
            os.close(write_end)
        said, deadline = b'', time.monotonic() + timeout
        try:
            while b'\n' not in said and time.monotonic() < deadline:
                if select.select([read_end], [], [], max(0.0, deadline - time.monotonic()))[0]:
                    chunk = os.read(read_end, 64)
                    if not chunk:
                        break   # Xvfb ended: the number was taken after all
                    said += chunk
        finally:
            os.close(read_end)
        if said.strip() == str(number).encode():
            return server, f':{number}'
        _end(server)
    raise RuntimeError(f'No free X display number from :{first} to :{last - 1}.')


def _end(process):
    process.terminate()
    try:
        process.wait(timeout=5)
    except subprocess.TimeoutExpired:
        process.kill()
        process.wait(timeout=5)


# --- the PATH and the traps ------------------------------------------------------------------------------------------

def _private_folder(path):
    path.mkdir(mode=0o700, parents=True, exist_ok=True)
    path.chmod(0o700)
    return path


def _ancestors():
    pids, pid = {os.getpid()}, os.getpid()
    while pid > 1:
        try:
            pid = int((Path('/proc') / str(pid) / 'stat').read_text().rsplit(')', 1)[1].split()[1])
        except (OSError, ValueError, IndexError):
            break
        pids.add(pid)
    return pids


def _in_real_home(entry):
    try:
        return Path(entry).resolve().is_relative_to(REAL_HOME)
    except (OSError, RuntimeError):
        return True


def _traps_and_path(home, safety, inherited):
    """Write the traps and the tool links (only files that changed), and the PATH: traps, the staged ~/.local/bin,
    the inherited folders outside the real home and outside any traps folder, then the tool links."""
    entries = [e for e in dict.fromkeys(inherited.split(os.pathsep)) if e and os.path.isabs(e)]
    system = os.pathsep.join(e for e in entries if not _in_real_home(e) and not Path(e, TRAPS_MARK).exists())
    traps, tools = safety / 'traps', safety / 'tools'
    traps.mkdir(parents=True, exist_ok=True)
    tools.mkdir(parents=True, exist_ok=True)
    log = shlex.quote(str(safety / 'trapped.log'))
    _write(traps / TRAPS_MARK, 'Traps for the test suites (tests/support.py); never a real program.\n', 0o644)
    for name, (why, passes) in TRAPS.items():
        real = shutil.which(name, path=system)
        _write(traps / name, _trap(name, why, log, real, passes if real else ()), 0o755)
    real_tmux = shutil.which('tmux', path=system)
    if real_tmux:
        _write(traps / 'tmux', _tmux_trap(log, real_tmux), 0o755)
    for name in TOOLS_FROM_HOME:
        found = shutil.which(name, path=os.pathsep.join(e for e in entries if _in_real_home(e)))
        if found and not shutil.which(name, path=system) and not (tools / name).is_symlink():
            (tools / name).symlink_to(found)
    return traps, os.pathsep.join([str(traps), str(home / '.local/bin'), system, str(tools)])


def _write(path, text, mode):
    """Replace path in one step, and only when it changed (a running shell reads its script as it goes)."""
    if path.is_file() and path.read_text() == text:
        return
    temporary = path.with_name(path.name + '.new')
    temporary.write_text(text)
    temporary.chmod(mode)
    temporary.replace(path)


def _head(name, log):
    return f'''#!/bin/sh
# A trap from tests/support.py: a test may not reach the machine or its screen through {name}.
# A test that needs {name} puts a stand-in of its own first on PATH.
trapped() {{
    why=$1
    shift
    # One call, one line: newlines and tabs in the arguments or the caller's command line become spaces.
    # The caller's PATH and test state folder say why a test's own stand-in was not found first.
    printf '%s\\t%s\\t%s\\t%s\\tPATH=%s\\tstate=%s\\n' "$(printf '%s' "{name} $*" | tr '\\n\\t' '  ')" "$why" "$PWD" \\
        "$(tr '\\0\\n\\t' '   ' < /proc/$PPID/cmdline 2>/dev/null)" "$PATH" "${{AGENT_PAIR_STATE:-}}" >> {log}
    echo "workbench tests: {name} refused: a test may not $why (recorded in "{log}")" >&2
    exit 1
}}
'''


def _trap(name, why, log, real, passes):
    text = _head(name, log)
    if name == 'zenity' and real:
        # Dialogs open only on a display of the test's own (virtual_display(): :100 and up), never with the desktop's
        # runtime folder.
        text += f'''if [ -n "$WORKBENCH_VIRTUAL_DISPLAY" ] && [ "$DISPLAY" = "$WORKBENCH_VIRTUAL_DISPLAY" ] && [ -z "$WAYLAND_DISPLAY" ]; then
    case $DISPLAY:${{XDG_RUNTIME_DIR:-{LIVE_RUNTIME_DIR}}} in
        :[0-9]:*|:[0-9][0-9]:*|*:{shlex.quote(LIVE_RUNTIME_DIR)}|*:{shlex.quote(LIVE_RUNTIME_DIR)}/*) ;;
        *) exec {shlex.quote(real)} "$@" ;;
    esac
fi
'''
    if passes:
        words = '|'.join('""' if word == '' else shlex.quote(word) for word in passes)
        text += f'''verb=
for arg in "$@"; do
    case $arg in -*) ;; *) verb=$arg; break ;; esac
done
case $verb in
    {words}) exec {shlex.quote(real)} "$@" ;;
esac
'''
    return text + f'trapped {shlex.quote(why)} "$@"\n'


def _tmux_trap(log, real):
    """tmux, except for the live Workspace's socket name and any server in the desktop's tmux or runtime folder: named,
    through a TMUX passed on from the desktop, or as the default socket when TMUX_TMPDIR is not the private one. (A
    bare call under environment() meets only the run's own empty default socket; Yazi makes one in its pane.)"""
    live = '|'.join(f'{shlex.quote(folder)}/*' for folder in (LIVE_TMUX_DIR, LIVE_RUNTIME_DIR))
    return _head('tmux', log) + f'''name=
socket=
skip=
for arg in "$@"; do
    if [ -n "$skip" ]; then
        case $skip in -L) name=$arg ;; -S) socket=$arg ;; esac
        skip=
        continue
    fi
    case $arg in
        -L|-S|-f|-c|-T) skip=$arg ;;
        -L?*) name=${{arg#-L}} ;;
        -S?*) socket=${{arg#-S}} ;;
        --) break ;;
        -*) ;;
        *) break ;;
    esac
done
if [ "$name" = {LIVE_SOCKET} ]; then
    trapped "use the live Workspace tmux socket name ({LIVE_SOCKET})" "$@"
fi
if [ -z "$socket" ]; then
    if [ -z "$name" ] && [ -n "$TMUX" ]; then
        socket=${{TMUX%%,*}}
    else
        socket=${{TMUX_TMPDIR:-/tmp}}/tmux-{os.getuid()}/${{name:-default}}
    fi
fi
case $socket in /*) ;; *) socket=$PWD/$socket ;; esac
case $socket in
    {live}) trapped "reach a tmux server of the desktop ($socket)" "$@" ;;
esac
exec {shlex.quote(real)} "$@"
'''
