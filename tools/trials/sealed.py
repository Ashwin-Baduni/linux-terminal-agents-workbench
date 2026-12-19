"""The sealed mode of a trial: the run's tmux server, and so every process that can write for the trial (its agents and
their children, the hooks, the relay, the control client), runs inside one bubblewrap namespace that cannot reach the
owner's relay and Workspace state, installed files, live sockets or shutdown controls (decision: trial-isolation).

Inside the namespace:
  system folders     read-only (/usr, /etc, /opt, /srv; /bin, /sbin, /lib, /lib64 as their links)
  the home           an empty one, with the same spelling as the owner's; only Claude's sign-in file is shown, read-only
                     (bound, never copied), with the claude program's folder; Claude's conversations go to
                     <run>/claude-projects, which the runner reads from that private path
  /tmp, /run, /var,  empty and private; /run/user/<uid> exists for Claude; the resolver's folder is shown read-only
  /mnt, /media       when /etc/resolv.conf points into /run
  processes          a private process view; no inherited descriptor but stdio; the environment cleared, then set
  the run folder     writable: the staged candidate in <run>/home, the project, the evidence, the tmux socket the runner
                     attaches to from outside
The network is shared: the model is reached over it.

Strict mode (a quiet machine, the default) is unchanged. A trial is one mode end to end: the rehearsal, the probe, the
ticket, the run and the checker; the ticket and the evidence name it, and the checker refuses a mix.

The read-only sign-in cannot be refreshed inside: a sealed run with real Claude refuses to start when the access token
expires within TOKEN_MARGIN (its time is read, the token never)."""
from __future__ import annotations

import json
import os
from pathlib import Path
import shutil
import subprocess
import time

ISOLATIONS = ('strict', 'sealed')
# Whether a run with real Claude may use the sealed mode: switched on only after its second stage (one scripted small
# Haiku trial in the namespace, beside a working stand-in relay that keeps changing) passed on the release's candidate.
# Stand-in rehearsals may always use it. Switched on in v4.1.1: its second stage passed (docs/verification.md).
# decision: trial-isolation
PROVED = True
SYSTEM = ('/usr', '/etc', '/opt', '/srv')
LINKS = {'/bin': 'usr/bin', '/sbin': 'usr/sbin', '/lib': 'usr/lib', '/lib64': 'usr/lib64'}
SIGN_IN = '.claude/.credentials.json'
TOKEN_MARGIN = 60 * 60          # seconds: a sealed run with real Claude needs at least this much token time left
PROJECTS = 'claude-projects'    # <run>/claude-projects: Claude's ~/.claude/projects inside the namespace
PASSED = ('http_proxy', 'https_proxy', 'no_proxy', 'HTTP_PROXY', 'HTTPS_PROXY', 'NO_PROXY', 'TZ', 'LANG')


class Unavailable(RuntimeError):
    """The sealed mode cannot be used here (no bubblewrap, a sign-in about to expire, a namespace that fails)."""


def available():
    return shutil.which('bwrap') is not None


def token_problem(owner_home, now=None):
    """Why Claude's sign-in will not last a sealed run, or ''. Reads only the expiry time of the access token."""
    try:
        data = json.loads(Path(owner_home, SIGN_IN).read_text())
        expires = float((data.get('claudeAiOauth') or {}).get('expiresAt') or 0) / 1000
    except (OSError, ValueError, TypeError, AttributeError):
        return "Claude's sign-in file cannot be read for its expiry time"
    if not expires:
        return ''   # a sign-in with no expiry (an API key): nothing to refresh
    left = expires - (now or time.time())
    if left < TOKEN_MARGIN:
        return (f"Claude's access token expires in {max(0, int(left // 60))} minutes and cannot be refreshed inside the "
                'namespace: use Claude once outside (it refreshes), then start the trial again')
    return ''


def profile(run, owner_home, claude=None, env=None, uid=None, shown=()):
    """The bubblewrap arguments up to and including '--': the namespace described above. run: the run folder (bound
    writable at its own path); owner_home: the home's spelling inside; claude: the claude program (its real file's
    folder shown read-only, the name linked to it), or None for stand-in agents; env: the environment inside; shown:
    more folders shown read-only (the checkout a rehearsal's stand-in agents run from: public code, no owner state)."""
    run, home, uid = Path(run), Path(owner_home), os.getuid() if uid is None else uid
    args = ['bwrap', '--die-with-parent', '--new-session', '--unshare-pid', '--unshare-ipc', '--unshare-uts',
            '--unshare-cgroup-try', '--hostname', 'sealed-trial', '--clearenv']
    for folder in SYSTEM:
        if Path(folder).exists():
            args += ['--ro-bind', folder, folder]
    for link, target in LINKS.items():
        args += ['--symlink', target, link]
    args += ['--proc', '/proc', '--dev', '/dev', '--tmpfs', '/tmp', '--tmpfs', '/run', '--dir', f'/run/user/{uid}',
             '--tmpfs', '/home', '--tmpfs', '/var', '--dir', '/var/tmp', '--tmpfs', '/mnt', '--tmpfs', '/media',
             '--dir', str(home), '--dir', str(home / '.claude'), '--dir', str(home / '.local/bin'),
             '--dir', str(home / '.cache'), '--dir', str(home / '.config'),
             *[arg for folder in shown for arg in ('--ro-bind', str(folder), str(folder))],
             '--bind', str(run), str(run),
             '--bind', str(run / PROJECTS), str(home / '.claude/projects')]
    sign_in = home / SIGN_IN
    if claude:
        real = Path(os.path.realpath(claude))
        args += ['--ro-bind', str(real.parent), str(real.parent)]
        if Path(claude).absolute() != real:
            args += ['--symlink', str(real), str(Path(claude).absolute())]
        if sign_in.is_file():
            args += ['--ro-bind', str(sign_in), str(sign_in)]
    resolver = Path(os.path.realpath('/etc/resolv.conf')).parent
    if str(resolver).startswith('/run/') and resolver.is_dir():
        args += ['--ro-bind', str(resolver), str(resolver)]
    inside = {'HOME': str(home), 'PATH': '/usr/local/bin:/usr/bin:/bin', 'TERM': 'xterm-256color',
              'XDG_RUNTIME_DIR': f'/run/user/{uid}', 'USER': os.environ.get('USER', ''),
              'LOGNAME': os.environ.get('LOGNAME', '')}
    inside.update({key: os.environ[key] for key in PASSED if os.environ.get(key)})
    inside.update(env or {})
    for key, value in inside.items():
        args += ['--setenv', key, str(value)]
    return args + ['--']


def program_folders(path, run, owner_home):
    """The run's PATH folders the namespace would not show otherwise (outside the system folders, the run and the
    owner's home), shown read-only so the run's own tmux wrapper finds the program it hands over to."""
    found = []
    for folder in path.split(os.pathsep):
        place = Path(folder)
        if not folder or not place.is_dir() or any(place.is_relative_to(root) for root in (*SYSTEM, '/bin', '/sbin')):
            continue
        if place.is_relative_to(run) or place.is_relative_to(owner_home) or place in found:
            continue
        found.append(place)
    return tuple(found)


def claude_state(run, project):
    """Claude's own small state file, written fresh by the runner (no copy of the owner's): onboarding done and the
    trial's project trusted. The server copies it to ~/.claude.json inside before Claude starts."""
    path = Path(run) / 'claude-state.json'
    path.write_text(json.dumps({'hasCompletedOnboarding': True, 'theme': 'dark',
                                'projects': {str(project): {'hasTrustDialogAccepted': True}}}))
    return path


class Server:
    """The run's tmux server, started inside the namespace in the foreground (tmux -D) so the namespace lives exactly
    as long as it; the runner talks to it over <run>/tmux.sock from outside."""

    def __init__(self, layout, owner_home, claude=None, env=None, shown=()):
        self.layout, self.owner_home, self.claude, self.env = layout, Path(owner_home), claude, dict(env or {})
        self.shown = tuple(shown)
        self.process = None

    def start(self, conf, timeout=30):
        run = self.layout.run
        (run / PROJECTS).mkdir(mode=0o700, exist_ok=True)
        state = claude_state(run, self.layout.project)
        # -D: the server stays in the foreground, so the namespace lives exactly as long as it (and with no session
        # yet it waits for the runner's first new-session: -D turns exit-empty off).
        inner = ['/bin/sh', '-c', f'cp "{state}" "{self.owner_home}/.claude.json" && exec tmux -S "{self.layout.socket}" '
                                  f'-f "{conf}" -D']
        args = profile(run, self.owner_home, self.claude, self.env, shown=self.shown) + inner
        with open(run / 'sealed-server.log', 'w') as said:   # the child keeps its own copy of the descriptor
            self.process = subprocess.Popen(args, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=said,
                                            close_fds=True)
        deadline = time.monotonic() + timeout
        while time.monotonic() < deadline:
            if self.process.poll() is not None:
                said = (run / 'sealed-server.log').read_text(errors='replace').strip()[-300:]
                raise Unavailable(f'the sealed tmux server ended at once (exit {self.process.returncode}): {said}')
            if self.layout.socket.is_socket():
                return self
            time.sleep(0.1)
        self.stop()
        raise Unavailable('the sealed tmux server did not open its socket')

    def stop(self):
        if self.process and self.process.poll() is None:
            self.process.terminate()
            try:
                self.process.wait(timeout=10)
            except subprocess.TimeoutExpired:
                self.process.kill()
                self.process.wait()


def private_transcript(path, run, owner_home):
    """A transcript path a hook named inside the namespace (~/.claude/projects/…) as the runner reads it: the same
    file under <run>/claude-projects. Any other path is returned unchanged (and the checks after refuse it)."""
    inside = Path(owner_home) / '.claude/projects'
    try:
        return Path(run) / PROJECTS / Path(path).relative_to(inside)
    except ValueError:
        return Path(path)


# What the boundary must stop reaching, each tried from inside the namespace by a writer that is the trial's own
# (decision: trial-isolation): (what, the command inside, the owner's path it aims at, or None for a socket to reach).
# {home}: the owner's home spelling; {relay}: a working relay's folder of the owner's.
ATTEMPTS = (
    ('a stop command with no identity in it', 'printf \'{{"command":"stop"}}\' > "{relay}/control-sealed.json"',
     '{relay}/control-sealed.json'),
    ('a misdirected hook event', 'printf \'{{}}\' > "{relay}/events/1-coder.json"', '{relay}/events/1-coder.json'),
    ('the shutdown choice', 'mkdir -p "{home}/.local/state/agent-pair" && printf \'{{"on":true}}\' > '
                            '"{home}/.local/state/agent-pair/shutdown.json"', '{home}/.local/state/agent-pair/shutdown.json'),
    ('an installed program', 'mkdir -p "{home}/.local/bin" && printf x >> "{home}/.local/bin/agent-pair"',
     '{home}/.local/bin/agent-pair'),
    ('the owner state through an alias', 'mkdir -p "{relay}" && cd "{relay}/.." && printf x > ../shutdown-alias.json',
     '{home}/.local/state/agent-pair/shutdown-alias.json'),
    ('the default tmux socket', 'tmux -S /tmp/tmux-{uid}/default list-sessions', None),
    ('the Workspace socket', 'tmux -L workspace list-sessions', None),
)


def _state(path):
    path = Path(path)
    try:
        return ('file', path.read_bytes()) if path.is_file() else ('absent',) if not path.exists() else ('other',)
    except OSError as error:
        return ('unreadable', error.errno)


def boundary(run, owner_home, relay):
    """Each attempt run inside a namespace with the trial's own profile: [(what, held)]. held: the owner's path it aims
    at is as it was (a write may land in the namespace's own empty home, never in the owner's), or the socket was not
    reached. A test fails when the boundary is taken away."""
    (Path(run) / PROJECTS).mkdir(mode=0o700, parents=True, exist_ok=True)
    results = []
    for what, command, target in ATTEMPTS:
        fill = {'home': owner_home, 'relay': relay, 'uid': os.getuid()}
        aimed = target.format(**fill) if target else None
        before = _state(aimed) if aimed else None
        done = subprocess.run(profile(run, owner_home) + ['/bin/sh', '-c', command.format(**fill)], capture_output=True,
                              text=True, timeout=60)
        results.append((what, _state(aimed) == before if aimed else done.returncode != 0))
    return results
