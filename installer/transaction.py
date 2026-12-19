"""Apply a plan as a journaled transaction, and roll one back.

Before anything changes, the journal records each step's previous state (with a copy of
every file it replaces), the state it will leave, and which steps are done. A failure
undoes the finished steps at once. An interruption leaves the journal behind: the next
run refuses to continue until `--rollback` has restored it.
"""
import contextlib
from dataclasses import dataclass, field
from datetime import datetime, timezone
import fcntl
import json
import os
from pathlib import Path, PurePosixPath
import stat
import subprocess

from . import generation, memory_rules
from .fsops import Home, State, Unsafe, sha

STATE_DIR = PurePosixPath('.local/state/workbench')
BACKUPS = STATE_DIR / 'backups'
FORMAT = 1


class RollbackRefused(ValueError):
    def __init__(self, problems):
        super().__init__('Nothing was restored:\n' + '\n'.join('  ' + p for p in problems))
        self.problems = problems


class Interrupted(RuntimeError):
    pass


class RollbackIncomplete(RuntimeError):
    """A rollback stopped partway; its journal records what was restored, and it can be run again."""
    def __init__(self, folder, restored, error):
        super().__init__(f'The rollback stopped partway ({error}). Restored so far: '
                         + (', '.join(restored) if restored else 'nothing')
                         + f'. Fix the cause, then run ./install.sh --rollback {folder} again; '
                         'it continues from where it stopped.')
        self.restored = restored


# Journals in these states leave the home between two known states; nothing new may start.
UNFINISHED = ('applying', 'failed', 'rolling-back', 'rollback-failed')


@contextlib.contextmanager
def install_lock(home):
    """One installer or rollback at a time for a home."""
    home.mkdir(STATE_DIR)
    fd, leaf = home.locate(STATE_DIR / 'install.lock', create=True)
    try:
        handle = os.open(leaf, os.O_RDWR | os.O_CREAT | os.O_NOFOLLOW | os.O_CLOEXEC, 0o600, dir_fd=fd)
    finally:
        os.close(fd)
    try:
        try:
            fcntl.flock(handle, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            raise Interrupted('Another installation or rollback is running for this home.') from None
        yield
    finally:
        os.close(handle)


def journals(home):
    """(folder, journal) for every recorded transaction, oldest first."""
    folder = home.root / BACKUPS
    found = []
    if folder.is_dir() and not folder.is_symlink():
        for path in sorted(folder.iterdir()):
            try:
                found.append((path, json.loads((path / 'journal.json').read_text())))
            except (OSError, ValueError):
                continue
    return found


def unfinished(home):
    return [(path, journal) for path, journal in journals(home) if journal.get('status') in UNFINISHED]


class Transaction:
    def __init__(self, home, plan, desktop=None, meta=None):
        self.home = home
        self.plan = plan
        self.desktop = desktop
        self.meta = meta or {}
        stamp = datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%S%fZ')
        self.folder = BACKUPS / stamp
        self.journal = None

    def _save(self):
        self.home.write(self.folder / 'journal.json', (json.dumps(self.journal, indent=2) + '\n').encode(), 0o600)

    def prepare(self, gsettings=(), units=()):
        steps = []
        for change in self.plan.changes:
            before = change.before
            step = {'type': 'path', 'path': change.path, 'before': before.as_dict(), 'after': change.after.as_dict(),
                    'why': change.why, 'keep_if_changed': change.keep_if_changed}
            if change.block:
                step['block'] = change.block        # the memory rules region: a receipt, and a region rollback
            if change.library:
                step['library'] = change.library    # the generation checked before the switch, and the one before
            if before.kind == 'file':
                data = self.home.read(change.path)
                if sha(data) != before.sha256:
                    raise Unsafe(f'~/{change.path} changed while the installer was planning; run it again.')
                blob = self.folder / 'files' / before.sha256
                self.home.write(blob, data, 0o600)
                step['blob'] = str(blob)
            steps.append(step)
        for item in gsettings:
            steps.append({'type': 'gsetting', **item})
        for item in units:
            steps.append({'type': 'unit', **item})
        self.journal = {'format': FORMAT, 'created': datetime.now(timezone.utc).isoformat(),
                        'home': str(self.home.root), 'status': 'prepared', 'steps': steps, 'done': [],
                        **self.meta}
        self._save()
        return self.home.root / self.folder

    def apply(self, after_step=None):
        """Run every step; on any failure undo what was done, record the outcome and re-raise."""
        self.journal['status'] = 'applying'
        self._save()
        try:
            for number, step in enumerate(self.journal['steps']):
                self._do(step)
                self.journal['done'].append(number)
                self._save()
                if after_step:
                    after_step(number, step)
            # A passive unit file (a slice) is never enabled or started: systemd only rereads it. Without a desktop
            # session (a staging folder, --no-activate) nothing is asked of systemd.
            if self.desktop is not None and any(step['type'] == 'path' and passive_unit(step['path'])
                                                for step in self.journal['steps']):
                self.desktop.reload()
        except BaseException as error:
            self.journal['error'] = f'{type(error).__name__}: {error}'
            recovery = {}
            try:
                outcome = restore(self.home, self.journal, self.desktop, automatic=True)
                recovery = {'restored': outcome.restored, 'kept': outcome.left, 'problems': outcome.problems}
                self.journal['status'] = 'failed' if outcome.problems else 'rolled-back'
            except BaseException as second:
                recovery['undo_error'] = f'{type(second).__name__}: {second}'
                self.journal['status'] = 'failed'
            self.journal['recovery'] = recovery
            self._save()
            raise
        self.journal['status'] = 'complete'
        self._save()

    def _do(self, step):
        if step['type'] == 'path':
            change = next(c for c in self.plan.changes if c.path == step['path'])
            current = self.home.state(change.path)
            if current != change.before:
                raise Unsafe(f'~/{change.path} changed after it was backed up; nothing more was changed.')
            if change.kind == 'dir':
                self.home.mkdir(change.path, change.mode)
            elif change.kind == 'symlink':
                if change.library:              # lib/current switches only to a complete generation that compiles
                    generation.check(self.home, change.library)
                self.home.symlink(change.path, change.link)
            else:
                self.home.write(change.path, change.data, change.mode)
        elif step['type'] == 'gsetting':
            self.desktop.set_value(step['schema'], step['key'], step['after'])
        elif step['type'] == 'unit':
            self.desktop.set_unit(step['unit'], step['after'])


def _blob(home, step):
    data = home.read(step['blob'])
    if sha(data) != step['before']['sha256']:
        raise Unsafe(f'the backup of ~/{step["path"]} is damaged ({step["blob"]}).')
    return data


RUNNING = ('active', 'activating', 'reloading')
UNIT_FOLDER = '.config/systemd/user/'


def passive_unit(path):
    """A unit file the installer only places and announces to systemd with a reload: a slice, which jobs start in
    themselves and which must never be stopped or restarted under them (decision: jobs-in-a-measured-pool)."""
    return str(path).startswith(UNIT_FOLDER) and str(path).endswith('.slice')


@dataclass
class Recovery:
    """What undoing a transaction would do, and what stands in its way."""
    paths: list = field(default_factory=list)       # path steps to restore, last change first
    settings: list = field(default_factory=list)    # GNOME settings to set back
    units: list = field(default_factory=list)       # {unit, stop, disable, restart}
    problems: list = field(default_factory=list)    # changes made since, which a rollback would overwrite
    # What makes the rollback impossible whatever is kept: --keep-changed does not waive these.
    blockers: list = field(default_factory=list)
    left: list = field(default_factory=list)        # things deliberately left as they are
    restored: list = field(default_factory=list)

    def items(self):
        return [f'~/{s["path"]}' for s in self.paths] + [f'{s["schema"]} {s["key"]}' for s in self.settings] + \
            [a['unit'] for a in self.units]


def _path(home, step, partial, plan):
    try:
        current = home.state(step['path'])
    except Unsafe as error:
        plan.problems.append(f'~/{step["path"]}: {error}')
        return
    before, after = State.from_dict(step['before']), State.from_dict(step['after'])
    if current == before:
        return
    if current == after or (after.kind == 'dir' and current.kind == 'dir'):
        library = step.get('library') or {}
        if library.get('previous') and not generation.complete(home, library['previous'], library['previous_files']):
            # Not a change made since, which --keep-changed may keep: going on would leave current on the
            # generation in use while removing its files.
            plan.blockers.append(f'~/{step["path"]}: the library generation it pointed to before, '
                                 f'{library["previous"]}, is no longer kept (an installation keeps the one in use and '
                                 'the one before it), so this rollback cannot switch back to it')
            return
        if 'blob' in step:
            try:
                _blob(home, step)
            except (OSError, Unsafe) as error:
                plan.problems.append(f'~/{step["path"]}: {error}')
                return
        plan.paths.append(step)
    elif _block_region(home, step, current, plan):
        return
    elif step.get('keep_if_changed'):
        plan.left.append(f'~/{step["path"]} (changed since installing; it stays)')
    elif partial:
        plan.left.append(f'~/{step["path"]} (not changed by the interrupted step; left as it is)')
    else:
        plan.problems.append(f'~/{step["path"]} changed after installation')


def _block_region(home, step, current, plan):
    """An index the installation wrote the memory rules block into (merged, or created whole), written to since:
    roll back only the block region, so what was added outside it stays and no line is left linking to the rule
    notes the rollback removes (installer/memory_rules.py). False when the block itself changed since, or for a
    journal from before such records."""
    if 'before' not in step.get('block', {}) or step['before'].get('kind') not in ('file', 'absent') \
            or current.kind != 'file':
        return False
    try:
        data = home.read(step['path'])
        now = data.decode('utf-8')
        if memory_rules.undone(now, step['block']):        # an earlier rollback attempt already put it back
            return True
        region = memory_rules.undo(now, step['block']).encode('utf-8')
    except (OSError, ValueError):
        return False
    # restore() writes the region only while the file still holds exactly the text it was worked out from.
    read = State('file', mode=current.mode, sha256=sha(data))
    plan.paths.append({**step, 'region': region, 'current': read.as_dict()})
    plan.left.append(f'~/{step["path"]} (changed since installing: only the memory rules block was rolled back; '
                     'everything else in it stays as it is now)')
    return True


def _still_expected(home, step, plan):
    """step, after its path is checked again right before it is restored or removed: still exactly what the
    rollback was worked out from. A memory index written to since then gets its block region worked out again
    from the new text (None: nothing is left to roll back); anything else changed since stops the rollback
    (Unsafe) and stays as it is, for the next attempt to see."""
    for _ in range(3):
        now = home.state(step['path'])
        expected = State.from_dict(step['current'] if 'region' in step else step['after'])
        if now == expected or (expected.kind == 'dir' and now.kind == 'dir'):
            return step
        again = Recovery()
        if not _block_region(home, {k: v for k, v in step.items() if k not in ('region', 'current')}, now, again):
            break
        plan.left += [item for item in again.left if item not in plan.left]
        if not again.paths:
            return None
        step = again.paths[0]
    raise Unsafe(f'~/{step["path"]} changed while it was being rolled back, so it was left as it is; '
                 'run the rollback again.')


def _indexes(journal):
    """The memory indexes a rollback must not leave with a broken link: the shared index, whether or not this
    installation changed it, and any other index it wrote the rules block into."""
    return sorted({memory_rules.INDEX} | {step['path'] for step in journal.get('steps', [])
                                          if step.get('type') == 'path' and 'block' in step})


def _index_text(path):
    """The text of the index at path (absolute), or None when there is none. Only reads, so it follows symlinks, the
    index's own or a folder's on the way, even one leading outside the home. Absence is only "no such file": a
    folder that cannot be searched raises, like any other error. The file is opened without blocking and read only
    when the opened descriptor is a regular file, so a FIFO or a device there raises instead of hanging."""
    try:
        os.lstat(path)
    except FileNotFoundError:
        return None
    handle = os.open(path, os.O_RDONLY | os.O_NONBLOCK | os.O_CLOEXEC)
    try:
        if not stat.S_ISREG(os.fstat(handle).st_mode):
            raise OSError('it is not a regular file')
        chunks = []
        while chunk := os.read(handle, 1 << 16):
            chunks.append(chunk)
    finally:
        os.close(handle)
    return b''.join(chunks).decode('utf-8')


def _linked_from(home, indexes, path):
    """The index that, as it stands on disk now, links to path; None when none does. Called right before path is
    removed, after every index has had its own rollback step, so it reads the index that actually stays. Only a
    missing index has no links: one that is there but cannot be read stops the rollback (Unsafe), so nothing it may
    link to is removed and the rollback can be run again once it can be read."""
    for index in indexes:
        try:
            text = _index_text(home.root / index)
            if text is None:
                continue
        except (OSError, ValueError) as error:
            raise Unsafe(f'~/{index} cannot be read ({error}), so the rollback cannot tell whether it links to '
                         f'~/{path}; that file was left as it is. Make the index readable, then run the rollback '
                         'again.') from error
        if path in memory_rules.link_targets(index, text):
            return index
    return None


def _setting(desktop, step, plan):
    name = f'GNOME setting {step["schema"]} {step["key"]}'
    current = desktop.get_value(step['schema'], step['key'])
    if current is None:
        plan.left.append(f'{name} (no longer on this desktop)')
    elif desktop.same(current, step['before']):
        return
    elif desktop.same(current, step['after']):
        plan.settings.append(step)
    else:
        plan.problems.append(f'{name} changed after installation (now {current})')


def _unit(desktop, step, plan, partial=False, intended=False):
    """intended: an earlier rollback attempt of this journal set out to bring this service back."""
    unit, before, after = step['unit'], step['before'], step['after']
    current = desktop.unit_state(unit)
    action = {'unit': unit, 'stop': False, 'disable': False, 'restart': False,
              'start': False, 'enable_runtime': False}
    if current['enabled'] != before['enabled']:
        if current['enabled'] == after['enabled']:
            action['disable'] = True
            action['enable_runtime'] = before['enabled'] == 'enabled-runtime'
        elif current['enabled'] != after['enabled']:
            plan.problems.append(f'service {unit} changed after installation (now {current["enabled"]})')
            return
    if before['active'] not in RUNNING:
        action['stop'] = current['active'] in RUNNING
    elif after.get('restart'):
        if current['active'] in RUNNING:
            action['restart'] = True
        elif partial or intended:
            # The installation's own restart, or an earlier rollback's, left it stopped.
            action['start'] = True
        else:
            plan.left.append(f'service {unit} (stopped since installing; left stopped)')
    if any(action[key] for key in ('stop', 'disable', 'restart', 'start', 'enable_runtime')):
        plan.units.append(action)


def pending_services(journal):
    """Services an unfinished earlier rollback attempt meant to restart or start."""
    if journal.get('status') not in ('rolling-back', 'rollback-failed'):
        return set()
    return {unit for attempt in journal.get('rollbacks', []) for unit in attempt.get('services', [])}


def preflight(home, journal, desktop):
    """Work out a rollback without changing anything."""
    plan = Recovery()
    intended = pending_services(journal)
    done = journal.get('done', [])
    numbers = list(done)
    # An interrupted or failed run may have finished part or all of the step it was on.
    finished = journal.get('status') == 'complete' or journal.get('applied') == 'complete'
    in_flight = len(done) if not finished and len(done) < len(journal['steps']) else None
    if in_flight is not None:
        numbers.append(in_flight)
    for number in reversed(numbers):
        step = journal['steps'][number]
        if step['type'] == 'path':
            _path(home, step, number == in_flight, plan)
        elif desktop is None:
            plan.problems.append(f'{step.get("schema") or step.get("unit")}: needs the desktop session it was installed in')
        elif step['type'] == 'gsetting':
            _setting(desktop, step, plan)
        elif step['type'] == 'unit':
            _unit(desktop, step, plan, number == in_flight, step['unit'] in intended)
    # Before any library file goes, the generation in use must be known; a lib/current the installer cannot place
    # could be the one the launchers use, and --keep-changed does not waive that.
    if any(generation.inside_generation(step['path']) and step['before'].get('kind') == 'absent'
           for step in plan.paths):
        try:
            generation.active(home)
        except generation.LibraryError as error:
            plan.blockers.append(f'{error} This rollback would remove library files, so nothing was restored.')
    return plan


def restore(home, journal, desktop, automatic=False, keep_changed=False, progress=None, plan=None):
    """Undo a transaction: services stop first, then files and settings return, then services restart.

    Refuses (RollbackRefused) when something changed after installation, unless keep_changed
    leaves those changes in place; an automatic recovery after a failure also leaves them and
    reports them as problems. progress(item) is called after each item is restored or each service
    stopped or disabled. plan is a Recovery already worked out by preflight().
    """
    plan = plan or preflight(home, journal, desktop)
    kept = generation.published(journal, home)   # before anything changes lib/current back
    if plan.blockers:                            # before anything changes, whatever is kept or automatic
        raise RollbackRefused(plan.blockers)
    if plan.problems and not (automatic or keep_changed):
        raise RollbackRefused(plan.problems)
    if keep_changed:
        plan.left += [problem + ' (kept)' for problem in plan.problems]
        plan.problems = []
    # Memory indexes first: each is checked and rolled back before anything else, so a stop there has removed
    # nothing yet, and every later removal can ask the index that actually stays whether it still links there.
    plan.paths.sort(key=lambda step: 'block' not in step)
    indexes = _indexes(journal)
    for action in plan.units:                     # with their current unit files still in place
        if action['stop']:
            desktop.command('systemctl', '--user', 'stop', action['unit'], check=True)
            plan.restored.append(f'stopped {action["unit"]}')
            progress and progress(plan.restored[-1])
        if action['disable']:
            desktop.command('systemctl', '--user', 'disable', action['unit'], check=True)
            plan.restored.append(f'disabled {action["unit"]}')
            progress and progress(plan.restored[-1])
    for step in plan.paths:
        step = _still_expected(home, step, plan)
        if step is None:
            continue
        before = State.from_dict(step['before'])
        if 'region' in step:                      # also for an index the installation created: it stays
            home.write(step['path'], step['region'], State.from_dict(step['current']).mode)
        elif before.kind == 'absent':
            in_use = False
            if generation.inside_generation(step['path']):   # only a library file asks which generation is in use
                try:
                    in_use = generation.in_use(home, step['path'])
                except generation.LibraryError as error:     # current changed meanwhile to something unplaceable
                    raise Unsafe(f'{error} ~/{step["path"]} was left as it is; run the rollback again.') from error
            if in_use:
                plan.left.append(f'~/{step["path"]} (part of the library generation in use, so it stays)')
                continue
            if generation.in_published(step['path'], kept):
                continue   # a published generation stays whole: a relay may run on it (relays-keep-their-release)
            index = None if 'block' in step else _linked_from(home, indexes, step['path'])
            if index:
                plan.left.append(f'~/{step["path"]} (~/{index} still links to it, so it stays)')
                continue
            # Reading the indexes took a moment: the whole state is checked once more, right before the removal.
            now, after = home.state(step['path']), State.from_dict(step['after'])
            if now != after and not (now.kind == 'dir' and after.kind == 'dir'):
                raise Unsafe(f'~/{step["path"]} changed while it was being rolled back, so it was left as it is; '
                             'run the rollback again.')
            if now.kind == 'dir':
                if not home.remove(step['path']):
                    plan.left.append(f'~/{step["path"]}/ (not empty)')
                    continue
            else:
                home.remove(step['path'])
        elif before.kind == 'file':
            home.write(step['path'], _blob(home, step), before.mode)
        elif before.kind == 'symlink':
            home.symlink(step['path'], before.link)
        plan.restored.append(f'~/{step["path"]}')
        progress and progress(plan.restored[-1])
    for step in plan.settings:
        desktop.set_value(step['schema'], step['key'], step['before'])
        plan.restored.append(f'{step["schema"]} {step["key"]}')
        progress and progress(plan.restored[-1])
    if not plan.units and desktop is not None and any(passive_unit(item[2:]) for item in plan.restored
                                                      if item.startswith('~/')):
        try:                                      # a restored slice file: systemd rereads it, nothing is restarted
            desktop.reload(force=True)
        except (OSError, subprocess.CalledProcessError) as error:
            message = ('systemd was not told to reread the restored slice file (' + str(error) + '); run: '
                       'systemctl --user daemon-reload')
            (plan.problems if automatic else plan.left).append(message)
    if plan.units:
        desktop.reload(force=True)                # read the restored unit files
        for action in plan.units:
            if action['enable_runtime']:
                desktop.command('systemctl', '--user', 'enable', '--runtime', action['unit'], check=True)
            if action['start']:
                desktop.command('systemctl', '--user', 'start', action['unit'], check=True)
            if action['restart']:
                desktop.command('systemctl', '--user', 'try-restart', action['unit'], check=True)
            plan.restored.append(action['unit'])
            progress and progress(plan.restored[-1])
    return plan


def load_journal(home, folder):
    """(relative folder, journal) for a backup folder of this home."""
    folder = Path(folder).expanduser().absolute()
    rel = folder.resolve().relative_to(home.root) if folder.resolve().is_relative_to(home.root) else None
    if rel is None or PurePosixPath(rel).parent != BACKUPS:
        raise RollbackRefused([f'{folder} is not a backup folder of {home.root}'])
    try:
        journal = json.loads(home.read(rel / 'journal.json'))
    except (OSError, ValueError) as error:
        raise RollbackRefused([f'{folder}: no readable journal ({error})']) from error
    if journal.get('home') != str(home.root):
        raise RollbackRefused([f'{folder} belongs to {journal.get("home")}'])
    return rel, journal


def rollback(home, folder, desktop=None, keep_changed=False):
    """Restore one recorded transaction after checking that nothing conflicts; returns the Recovery."""
    rel, journal = load_journal(home, folder)
    if journal.get('status') == 'rolled-back':
        return Recovery(left=['this installation was already rolled back'])

    def save():
        home.write(rel / 'journal.json', (json.dumps(journal, indent=2) + '\n').encode(), 0o600)

    previous = journal.get('status')
    # The installation's own outcome stays readable after the status moves on.
    if previous in ('complete', 'applying', 'failed'):
        journal['applied'] = previous
    attempt = {'started': datetime.now(timezone.utc).isoformat(), 'restored': [], 'keep_changed': keep_changed}
    journal.setdefault('rollbacks', []).append(attempt)
    try:
        # Decided before anything changes: a refusal leaves the journal as it was, and the services this
        # attempt will bring back are recorded, so a retry restarts those and no service the user stopped.
        plan = preflight(home, journal, desktop)
        if plan.blockers or (plan.problems and not keep_changed):
            journal['rollbacks'].pop()
            raise RollbackRefused(plan.blockers + (plan.problems if not keep_changed else []))
        attempt['services'] = [a['unit'] for a in plan.units if a['restart'] or a['start']]
        journal['status'] = 'rolling-back'
        save()

        def progress(item):
            attempt['restored'].append(item)
            save()

        outcome = restore(home, journal, desktop, keep_changed=keep_changed, progress=progress, plan=plan)
    except RollbackRefused:
        if journal.get('status') == 'rolling-back':     # something changed after the check; nothing was restored
            journal['status'] = previous
            journal['rollbacks'].pop()
            save()
        raise
    except BaseException as error:
        journal['status'] = 'rollback-failed'
        attempt['error'] = f'{type(error).__name__}: {error}'
        save()
        raise RollbackIncomplete(home.root / rel, attempt['restored'], attempt['error']) from error
    journal['status'] = 'rolled-back'
    journal['rolled_back'] = datetime.now(timezone.utc).isoformat()
    attempt['kept'] = outcome.left
    journal['rollback'] = {'restored': outcome.restored, 'kept': outcome.left}
    save()
    return outcome


def latest(home):
    found = [path for path, journal in journals(home) if journal.get('status') in UNFINISHED + ('complete',)]
    if not found:
        raise RollbackRefused(['there is no installation to roll back'])
    return found[-1]


__all__ = ['Home', 'Transaction', 'rollback', 'latest', 'unfinished', 'install_lock', 'RollbackRefused', 'Interrupted',
           'RollbackIncomplete']
