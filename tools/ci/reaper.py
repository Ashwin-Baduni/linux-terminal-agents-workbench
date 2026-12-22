"""End the processes a test run started, and only those: the ones in a process group the runner created, and the ones
carrying the run's marker in their environment.

A suite runs in a session of its own (tests/run.py starts it with start_new_session), so its process group holds what
it started, unless a helper chose to leave it (setsid, a daemon whose parent has gone). The runner also puts a marker in
every suite's environment, MARKER=<a random id for this run>, and a helper that left its group still carries it, as an
exact entry of its environment. Nothing else is signalled. A process that merely names the run's scratch folder in its
command line or environment (a person following a test log from another terminal, a shell that changed into the
folder) is found by naming() so that it can be reported, never to be ended: the path proves where a process looks,
not who started it. Whatever hid from both on purpose (left the group and scrubbed its environment) is out of reach.

Reads /proc, so it works on Linux only; standard library only.
"""
from dataclasses import dataclass
import contextlib
import os
from pathlib import Path
import signal
import time

SHOWN = 130   # characters of a command line shown in a report
MARKER = 'WORKBENCH_TEST_RUN'   # the environment variable that says which run started a process


@dataclass(frozen=True)
class Proc:
    pid: int
    pgid: int
    state: str      # the one letter /proc shows: R, S, D, Z (zombie) ...
    started: int    # the start time in clock ticks since boot: with the pid, it says which process this is
    command: str    # the command line, arguments joined by spaces


@dataclass(frozen=True)
class Ended:
    proc: Proc
    how: str        # 'TERM' (it stopped when asked) or 'KILL' (it needed to be forced)


def read(pid):
    """The Proc for a pid, or None when it is gone, unreadable or a zombie (nothing left to end)."""
    try:
        stat = Path(f'/proc/{pid}/stat').read_text().rsplit(')', 1)[1].split()
        command = Path(f'/proc/{pid}/cmdline').read_bytes().replace(b'\0', b' ').decode(errors='replace').strip()
    except (OSError, IndexError):
        return None
    if stat[0] == 'Z':
        return None
    return Proc(int(pid), int(stat[2]), stat[0], int(stat[19]), command or '(exiting)')


def start_of(pid):
    """The start time of the process with this pid, a zombie's too, or None when there is none."""
    try:
        return int(Path(f'/proc/{pid}/stat').read_text().rsplit(')', 1)[1].split()[19])
    except (OSError, ValueError, IndexError):
        return None


def ours(groups):
    """The numbers of {pgid: its leader's start time} that may still be signalled: all but one whose leader is now
    another process, which was therefore handed out again. A leader that is gone says nothing: members may be left."""
    return {pgid for pgid, started in groups.items()
            if not (started and (now := start_of(pgid)) is not None and now != started)}


def everything():
    """Every readable process that is not a zombie."""
    found = (read(entry.name) for entry in Path('/proc').iterdir() if entry.name.isdigit())
    return [proc for proc in found if proc]


def ancestors():
    """This process and the processes above it: never ended, whatever they name."""
    pids, pid = {os.getpid()}, os.getpid()
    while pid > 1:
        try:
            pid = int(Path(f'/proc/{pid}/stat').read_text().rsplit(')', 1)[1].split()[1])
        except (OSError, ValueError, IndexError):
            break
        pids.add(pid)
    return pids


def members(pgids):
    """The processes in any of these process groups, except this one and those above it."""
    skip = ancestors()
    return [proc for proc in everything() if proc.pgid in pgids and proc.pid not in skip]


def marked(run_id):
    """The processes whose environment holds the entry MARKER=<run_id>, exactly (a longer id, or the text inside another
    value or in a command line, is not it), except this one and those above it: what this run started."""
    wanted, skip = f'{MARKER}={run_id}'.encode(), ancestors()
    found = []
    for proc in everything():
        if proc.pid in skip:
            continue
        try:
            if wanted in Path(f'/proc/{proc.pid}/environ').read_bytes().split(b'\0'):
                found.append(proc)
        except OSError:
            continue
    return found


def naming(folder):
    """The processes whose command line or environment holds the folder's path, except this one and those above it.
    For a report only: the path does not show that the run started them, so none of them is ever signalled."""
    wanted, skip = os.fsencode(str(folder)), ancestors()
    found = []
    for proc in everything():
        if proc.pid in skip:
            continue
        try:
            if wanted in Path(f'/proc/{proc.pid}/cmdline').read_bytes() or \
                    wanted in Path(f'/proc/{proc.pid}/environ').read_bytes():
                found.append(proc)
        except OSError:
            continue
    return found


def unique(*lists):
    """The processes in the lists, each once, ordered by pid."""
    return sorted({proc.pid: proc for found in lists for proc in found}.values(), key=lambda proc: proc.pid)


def shown(proc):
    """One line for a report: the pid and the command, the middle of a long command left out."""
    command, half = proc.command, SHOWN // 2 - 2
    if len(command) > SHOWN:
        command = command[:half] + ' ... ' + command[-half:]
    return f'pid {proc.pid}: {command}'


def still(proc):
    """Whether this very process (the same pid and start time) is still running."""
    now = read(proc.pid)
    return now is not None and now.started == proc.started


def end(found, groups=(), grace=5.0, hurry=lambda: False):
    """Stop these processes: TERM to each and to every process group in groups, a wait of up to grace seconds (none
    once hurry() says so), then KILL for what is still running. A process is signalled only while it is the one that
    was found (the pid alone could have been reused). Returns [Ended]: the processes that were running when asked."""
    own = ancestors()
    inside = members({pgid for pgid in groups if pgid > 1 and pgid != os.getpgrp()})
    pgids = {proc.pgid for proc in inside}   # an empty group is never signalled: its number could have been reused
    pending = unique([proc for proc in found if proc.pid not in own], inside)
    for pgid in pgids:
        with contextlib.suppress(OSError):
            os.killpg(pgid, signal.SIGTERM)
    for proc in pending:
        if proc.pgid not in pgids and still(proc):
            with contextlib.suppress(OSError):
                os.kill(proc.pid, signal.SIGTERM)
    deadline = time.monotonic() + grace
    while any(still(proc) for proc in pending) and time.monotonic() < deadline and not hurry():
        time.sleep(0.1)
    ended = []
    for proc in pending:
        if still(proc):
            with contextlib.suppress(OSError):
                os.kill(proc.pid, signal.SIGKILL)
            ended.append(Ended(proc, 'KILL'))
        else:
            ended.append(Ended(proc, 'TERM'))
    for pgid in pgids:   # a helper that forked after the first look
        if members({pgid}):
            with contextlib.suppress(OSError):
                os.killpg(pgid, signal.SIGKILL)
    return ended
