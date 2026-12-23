"""Which shipped files a test script read, from the access times of its staged home (decision: reads-are-observed).

An observation, to find reads the map of tests does not declare. It is no proof: it changes no choice and fails no run.
What it cannot see stays written by hand in the map: a file that is only looked for, a branch not taken, and what a
script reads in the checkout itself.

Before a script runs, every shipped file of the staged home gets an access time long past, so that the first read moves
it, however the file system keeps access times. After the script, a file whose time moved was read; one that was
replaced or removed is unknown. Standard library only; used by tests/run.py."""
import os
from pathlib import Path
import re

import architecture
import changed

OLD = 10**9                    # one second after 1970: older than any file here
LIB = Path('.local/share/workbench/lib')
WHOLE = 0.6                    # a script that read this share of the shipped files copied or hashed the tree
SHOWN = 7   # folders a run names before it counts the rest


def copied(repo):
    """The manifest's entries for the files the installer copies; links, seeds, merged settings and folders are left
    out."""
    from installer.manifest import load
    return [entry for entry in load(repo).entries
            if entry.source and entry.kind not in ('link', 'seed', 'seed-or-managed', 'merge', 'dir')]


def shipped(repo, home):
    """{path in the staged home: repository file} for the copied files; what the stage generates is left out."""
    from installer.generation import LibraryError, package_path
    try:
        current = os.readlink(Path(home) / LIB / 'current')
    except OSError:
        current = None
    found = {}
    for entry in copied(repo):
        if not entry.library:
            found[entry.target] = entry.source
        elif current:
            try:
                found[str(LIB / current / package_path(entry.target))] = entry.source
            except LibraryError:
                continue
    return found


def arm(home, paths):
    """Set the access time of each regular file among paths far back. {path: inode} of those armed."""
    armed = {}
    for name in paths:
        path = Path(home) / name
        try:
            if path.is_symlink() or not path.is_file():
                continue
            found = path.stat()
            os.utime(path, ns=(OLD, found.st_mtime_ns))
            armed[name] = found.st_ino
        except OSError:
            continue
    return armed


def since(home, armed):
    """(the paths read since arm(), the paths that cannot be told: replaced or gone)."""
    read, unknown = [], []
    for name, inode in armed.items():
        try:
            found = (Path(home) / name).stat()
        except OSError:
            unknown.append(name)
            continue
        if found.st_ino != inode:
            unknown.append(name)
        elif found.st_atime_ns != OLD:
            read.append(name)
    return sorted(read), sorted(unknown)


def moves(folder):
    """Whether a read moves an access time on the file system of folder."""
    sentinel = Path(folder) / '.reads-sentinel'
    try:
        sentinel.write_bytes(b'x')
        os.utime(sentinel, ns=(OLD, sentinel.stat().st_mtime_ns))
        sentinel.read_bytes()
        return sentinel.stat().st_atime_ns != OLD
    except OSError:
        return False
    finally:
        sentinel.unlink(missing_ok=True)


def limits(script_text, shared_home):
    """Why the observation of a script sees only part of what it reads, or []."""
    found = []
    if re.search(r'\bREPO\b|parents\[', script_text):
        found.append('it reads the checkout')
    if re.search(r'\bstage(d|_everything)?\(', script_text):
        found.append('it stages homes of its own')
    if shared_home:
        found.append('it ran in the shared home')
    return found


def watch(repo, home, script_path, shared_home, run):
    """run() with the staged home watched: (the repository files read, the unknown ones, what the observation is worth:
    'measured', 'partly measured: ...' or 'not measured: ...')."""
    if not moves(home):
        run()
        return [], [], 'not measured: a read does not move an access time here'
    sources = shipped(repo, home)
    armed = arm(home, sources)
    run()
    read, unknown = since(home, armed)
    try:
        why = limits(Path(script_path).read_text(errors='replace'), shared_home)
    except OSError:
        why = ['its own text could not be read']
    return (sorted({sources[name] for name in read}), sorted({sources[name] for name in unknown}),
            'partly measured: ' + ', '.join(why) if why else 'measured')


def gaps(results, arch, suites, repo):
    """What the reads of a run show that the map does not say: ({file: scripts} read by a script whose suite neither
    takes it as an input nor lists the script as its reader, {file: scripts} among those whose suite the narrow choice
    for that file would leave out, [scripts that read the whole tree])."""
    total = len({entry.source for entry in copied(repo)})
    declared = changed.readers(arch, repo)
    undeclared, left_out, whole, chosen = {}, {}, [], {}
    for result in results:
        if len(result.reads) > WHOLE * total:
            whole.append(result.script)
            continue
        test = f'tests/{result.script}'
        for path in result.reads:
            if (path == test or any(architecture.matches(glob, path) for glob in arch.inputs.get(result.suite, []))
                    or any(test in tests and architecture.matches(glob, path) for glob, tests in declared.items())):
                continue
            undeclared.setdefault(path, []).append(result.script)
            if path not in chosen:
                chosen[path] = set(changed.narrow([path], arch, suites, repo).suites)
            if result.suite not in chosen[path]:
                left_out.setdefault(path, []).append(result.script)
    return undeclared, left_out, whole


def report(results, found):
    """The few lines a run ends with, from what gaps() found: the files by folder; the report file names them all."""
    undeclared, left_out, whole = found
    worth = [result.observed.split(':')[0] for result in results if result.observed]
    lines = ['', 'Observed reads of shipped files (a finding aid; it changes no choice): '
             + ', '.join(f'{worth.count(kind)} script(s) {kind}'
                         for kind in ('measured', 'partly measured', 'not measured') if kind in worth),
             f'Read but not declared in the map: {len(undeclared)} file(s); the narrow choice for the file would leave '
             f'the reading script out for {len(left_out)} of them']
    folders = {}
    for path in undeclared:
        folders.setdefault(path.rpartition('/')[0] or '.', []).append(path)
    ordered = sorted(folders.items(), key=lambda item: (-len(item[1]), item[0]))
    lines += [f'  {folder}/: {len(paths)} file(s)' for folder, paths in ordered[:SHOWN]]
    if len(ordered) > SHOWN:
        lines.append(f'  {len(ordered) - SHOWN} more folder(s): {sum(len(paths) for _, paths in ordered[SHOWN:])} file(s)')
    if whole:
        lines.append(f'{len(whole)} script(s) read the whole tree and are not listed file by file')
    if undeclared or whole:
        lines.append('Every file and the scripts that read it are in the report (--report FILE, observed_gaps).')
    return lines


def listing(found):
    """What gaps() found, for the report file: every file with the scripts that read it."""
    undeclared, left_out, whole = found
    return {'undeclared': {path: sorted(undeclared[path]) for path in sorted(undeclared)},
            'left_out': {path: sorted(left_out[path]) for path in sorted(left_out)}, 'whole_tree': sorted(whole)}
