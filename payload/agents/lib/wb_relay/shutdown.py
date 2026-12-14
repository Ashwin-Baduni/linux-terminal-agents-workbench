"""The PC-wide shutdown every relay shares: one choice for every relay (on or off, and its countdown), void after the
PC restarts; and what still keeps the PC on: jobs started through agent-budget that are working, and four-agent
chains of the old agent-chain that still run."""
from __future__ import annotations

import contextlib
import os
from pathlib import Path

from . import system
from .system import HOME, Late, STATE, atomic_json, read_json

process_table = Late(system, 'process_table')
time = Late(system, 'time')


CLAIMS = Path(os.environ.get('AGENT_PAIR_CLAIMS', HOME / '.local/state/agent-claims'))


# --- the PC-wide shutdown --------------------------------------------------
# One choice for every pair: switched on or off in any pair, it is on or off in all of
# them, and a new pair starts with it. The PC goes off once every pair is done and nothing else is working. A choice
# made before the PC last started is void, so the morning's pairs never inherit last night's.

def boot_time():
    try:
        with open('/proc/stat') as file:
            for line in file:
                if line.startswith('btime'):
                    return int(line.split()[1])
    except (OSError, ValueError):
        pass
    return 0


def shutdown_plan():
    """{'on', 'since', 'by', 'due', 'reason'}: whether the PC shuts down when every pair is done, and when its countdown
    ends if one is running."""
    data = read_json(STATE / 'shutdown.json', {}) or {}
    if not isinstance(data, dict) or not data.get('on') or (data.get('since') or 0) < boot_time():
        return {'on': False, 'due': None, 'reason': (data.get('reason') if isinstance(data, dict) else '') or ''}
    return {'due': None, 'reason': '', **data}


@contextlib.contextmanager
def shutdown_lock():
    import fcntl
    STATE.mkdir(parents=True, exist_ok=True)
    with open(STATE / 'shutdown.lock', 'a') as file:
        fcntl.flock(file, fcntl.LOCK_EX)
        try:
            yield
        finally:
            fcntl.flock(file, fcntl.LOCK_UN)


def set_shutdown(on, by='', reason=''):
    """Switch the PC-wide shutdown on or off for every pair."""
    with shutdown_lock():
        atomic_json(STATE / 'shutdown.json', {'on': bool(on), 'since': time.time(), 'by': by, 'reason': reason, 'due': None})


def set_shutdown_due(due):
    """The countdown of a shutdown that is still on (None: no countdown)."""
    with shutdown_lock():
        plan = shutdown_plan()
        if plan['on'] and plan.get('due') != due:
            atomic_json(STATE / 'shutdown.json', {**plan, 'due': due})


def budget_jobs(table=None):
    """The jobs started through agent-budget whose process still runs: its claim plus 'ticks', the processor time its
    whole process tree has used so far."""
    table = process_table() if table is None else table
    children = {}
    for pid, (parent, _, _) in table.items():
        children.setdefault(parent, []).append(pid)
    jobs = []
    for path in sorted(CLAIMS.glob('*.claim')) if CLAIMS.is_dir() else []:
        claim = read_json(path, {}) or {}
        try:
            pid = int(claim['pid'])
        except (KeyError, TypeError, ValueError):
            continue
        if pid not in table or (claim.get('start') and table[pid][1] != claim['start']):
            continue  # Gone, or a new process with its old number.
        ticks, todo = 0, [pid]
        while todo:
            current = todo.pop()
            ticks += table.get(current, (0, 0, 0))[2]
            todo += children.get(current, [])
        jobs.append({**claim, 'pid': pid, 'ticks': ticks})
    return jobs


def job_ids(jobs, panes):
    """Jobs as an agent may read of them: the PID of each started from a member's pane, with that member's role, and
    only a count of those matched by the folder alone; never a command or a description, which can hold another
    process's words. panes: {role: pane id}. The human's own lines keep job_line() (decision: relay-texts-v4-0-4)."""
    roles = {pane: role for role, pane in (panes or {}).items()}
    own = [f"PID {job['pid']} from the {roles[job['pane']]}'s pane" for job in jobs if job.get('pane') in roles]
    rest = len(jobs) - len(own)
    if rest:
        own.append(f'{rest} {"more " if own else ""}in this folder whose owner is unknown, which '
                   + ('is' if rest == 1 else 'are') + ' the human\'s to judge')
    return '; '.join(own)


def job_line(job):
    """A job for the human: its description or command, PID, start and agent."""
    what = ' '.join(str(job.get('what') or job.get('cmd') or 'a job').split())[:90]
    started = str(job.get('started') or '')[11:16]
    return f"\"{what}\" (PID {job['pid']}" + (f", started {started}" if started else '') + (
        f" by {job['agent']}" if job.get('agent') else '') + ')'


def running_chains(exclude=None):
    """Four-agent chains (agent-chain) still working, for the PC shutdown: a live chain saves its status.json twice a
    second, so one not saved for five minutes is gone. Before 2026-12-09 the shutdown counted pairs only (Codex's
    review of the right-click menu)."""
    found = []
    for folder in sorted((STATE / 'chains').glob('*')):
        if exclude is not None and folder == Path(exclude):
            continue
        status, config = read_json(folder / 'status.json', {}) or {}, read_json(folder / 'config.json', {}) or {}
        try:
            fresh = time.time() - (folder / 'status.json').stat().st_mtime < 300
        except OSError:
            fresh = False
        if fresh and status.get('mode') == 'running':
            found.append('the chain in ' + str(config.get('folder', '?')).replace(str(HOME), '~'))
    return found
