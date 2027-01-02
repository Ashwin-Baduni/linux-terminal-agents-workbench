"""The PC-wide shutdown every relay shares: one choice for every relay (on or off, and its countdown), void after the
PC restarts; and what still keeps the PC on: jobs started through agent-budget that are working, and four-agent
chains of the old agent-chain that still run."""
from __future__ import annotations

import contextlib
import os
from pathlib import Path
import re

from . import system
from .system import HOME, Late, STATE, atomic_json, read_json

process_table = Late(system, 'process_table')
time = Late(system, 'time')


CLAIMS = Path(os.environ.get('AGENT_PAIR_CLAIMS', HOME / '.local/state/agent-claims'))
# Where agent-budget says how each job it watches runs (runs/active/<wrapper pid>.json, beside the claims) and the pool
# its scopes live in: the same names and overrides as agent-budget's (decision: jobs-in-a-measured-pool).
RUNS = Path(os.environ.get('AGENT_PAIR_BUDGET_RUNS', CLAIMS.parent / 'agent-budget-runs'))
CGROUP_ROOT = Path(os.environ.get('AGENT_BUDGET_CGROUP_ROOT', '/sys/fs/cgroup'))
SLICE = os.environ.get('AGENT_BUDGET_SLICE', 'agentjobs.slice')
RUN_ID = re.compile(r'[0-9a-f]{12}')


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


def end_shutdown(since, by='', reason=''):
    """Switch off the shutdown chosen at `since`, and only that one: False, and nothing written, when it was switched off
    or chosen again meanwhile."""
    with shutdown_lock():
        plan = shutdown_plan()
        if not plan['on'] or plan.get('since') != since:
            return False
        atomic_json(STATE / 'shutdown.json', {'on': False, 'since': time.time(), 'by': by, 'reason': reason, 'due': None})
        return True


def set_shutdown_due(due):
    """The countdown of a shutdown that is still on (None: no countdown)."""
    with shutdown_lock():
        plan = shutdown_plan()
        if plan['on'] and plan.get('due') != due:
            atomic_json(STATE / 'shutdown.json', {**plan, 'due': due})


def job_scope(pid, start):
    """How the processor time of the job whose wrapper is pid (started at start) is measured: ('scope', microseconds,
    unit) from its own scope's cpu.stat, children that exited included; ('unreadable', None, unit) for a job agent-budget
    placed in the pool whose counter cannot be read; None without that evidence (an older, manual or outside job).
    The record must name this very process (pid and start) and the pool, the unit must be the one agent-budget derives
    from its run id, and the counter is read only beneath the jobs slice of this user, never the slice's own."""
    record = read_json(RUNS / 'active' / f'{pid}.json', None)
    if not isinstance(record, dict) or record.get('pid') != pid or record.get('start') != start \
            or record.get('placement') != 'pool':
        return None
    run, unit = record.get('run'), record.get('unit')
    if not isinstance(run, str) or not RUN_ID.fullmatch(run) or unit != f'agentjob-{run}.scope':
        return None
    uid = os.getuid()
    pool = CGROUP_ROOT / f'user.slice/user-{uid}.slice/user@{uid}.service' / SLICE
    try:
        found = (pool / unit / 'cpu.stat').resolve(strict=True)
        if found.parent.parent != pool.resolve(strict=True) or found.parent.name != unit:
            return 'unreadable', None, unit
        with open(found) as file:
            for line in file:
                key, _, value = line.partition(' ')
                if key == 'usage_usec' and value.strip().isdigit():
                    return 'scope', int(value), unit
    except OSError:
        pass
    return 'unreadable', None, unit


def budget_jobs(table=None):
    """The jobs started through agent-budget whose process still runs: its claim plus 'ticks', the processor time its
    whole process tree has used so far, and how the idle check measures it: 'source' 'scope' (its scope's 'usage' in
    microseconds, the tree never added), 'unreadable' (a pool job whose counter cannot be read) or 'tree' ('usage' the
    ticks), with the scope's 'unit' (job_scope)."""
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
        scope = job_scope(pid, claim.get('start'))
        source, usage, unit = scope if scope else ('tree', ticks, None)
        jobs.append({**claim, 'pid': pid, 'ticks': ticks, 'source': source, 'usage': usage, 'unit': unit})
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
    # The pane agent-budget read at launch, e.g. "Workspace 1 · Agent 3 (coder)"; else the name the agent typed.
    who = ' '.join(str(job.get('label') or job.get('agent') or '').split())[:90]
    return f"\"{what}\" (PID {job['pid']}" + (f", started {started}" if started else '') + (
        f" by {who}" if who else '') + ')'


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
