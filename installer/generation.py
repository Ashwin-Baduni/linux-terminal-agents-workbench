"""Library generations: the Python packages entry files import, installed as one complete, checked set.

A manifest entry with `library = true` names its file by where it would sit, lib/<package>/..., under
~/.local/share/workbench/lib, and is installed into a generation folder, lib/gen-<id>/<package>/..., instead. A
generation holds every package: the ones this installation ships, from the checkout, and the ones it leaves alone,
carried over from the generation in use. <id> comes from the content, so the same files make the same generation and
an installation that changes no library makes none.

The new generation is written beside the one in use and checked (every file there with the content written, every
module compiling, in this process, so no bytecode is written beside it); only then does lib/current switch to it, a
new link renamed over the old one. Entry files start with a bootstrap that resolves lib/current once per process, so a
launcher, hook or service uses one generation from its first import to its last. The generation in use before stays,
for a rollback and for processes still running on it; older ones are removed after the next switch.

decision: library-generations
"""
import hashlib
import os
from pathlib import PurePosixPath
import re

from .fsops import relative, sha

LIB = PurePosixPath('.local/share/workbench/lib')
CURRENT = LIB / 'current'
NAME = re.compile(r'gen-[0-9a-f]{16}')
CACHE = '__pycache__'


class LibraryError(ValueError):
    """A library file or generation the installer cannot use as it stands."""


def package_path(target):
    """'wb_workspace/api.py' for a library entry's target, .local/share/workbench/lib/wb_workspace/api.py. Refuses
    (LibraryError) a target outside a package folder there."""
    path = PurePosixPath(target)
    rel = path.relative_to(LIB) if path.is_relative_to(LIB) else None
    if rel is None or len(rel.parts) < 2 or rel.parts[0] == CURRENT.name or NAME.fullmatch(rel.parts[0]):
        raise LibraryError(f'{target}: a library file goes into a package folder in {LIB}/<package>/')
    return str(rel)


def name_for(files):
    """The generation's folder name for {relative path: (bytes, mode)}: the same files, the same name."""
    digest = hashlib.sha256()
    for rel in sorted(files):
        data, mode = files[rel]
        digest.update(f'{rel}\0{mode:o}\0{sha(data)}\n'.encode())
    return 'gen-' + digest.hexdigest()[:16]


def active(home):
    """The generation lib/current points to, or None before the first one. Refuses (LibraryError) anything else
    standing there: the installer replaces only a link it made."""
    state = home.state(CURRENT)
    if state.kind == 'absent':
        return None
    if state.kind == 'symlink':
        if NAME.fullmatch(state.link or '') and not os.path.lexists(home.path(LIB / state.link)):
            return state.link           # a generation that is gone: nothing there to keep
        # Every spelling resolved all the way, as the launcher's bootstrap does (./gen-..., an absolute path, a
        # generation-named link to another generation): it must end at a real generation folder in this lib/.
        target = os.path.realpath(home.path(CURRENT))
        if os.path.dirname(target) == os.path.realpath(home.path(LIB)) and NAME.fullmatch(os.path.basename(target)) \
                and os.path.isdir(target):
            return os.path.basename(target)
    raise LibraryError(f'~/{CURRENT} points somewhere the installer cannot match to a library generation of this '
                       'home; point it at one by name (gen-...) or move it away, then run this again.')


def read(home, name):
    """{relative path: (bytes, mode)} of the files in generation name. Bytecode caches are not part of it."""
    root = home.path(LIB / name)
    if root.is_symlink() or not root.is_dir() or not root.resolve().is_relative_to(home.root):
        return {}
    found = {}
    for folder, dirs, files in os.walk(root):
        dirs[:] = [d for d in dirs if d != CACHE and not os.path.islink(os.path.join(folder, d))]
        for file in files:
            rel = os.path.relpath(os.path.join(folder, file), root)
            state = home.state(LIB / name / rel)
            if state.kind == 'file' and not file.endswith('.pyc'):
                found[rel] = (home.read(LIB / name / rel), state.mode)
    return found


def wanted(home, entries, render):
    """(files, current, in use) for installing the library entries: every package they ship (render(entry) gives
    its bytes), and every other package the generation in use holds, carried over unchanged."""
    current = active(home)
    in_use = read(home, current) if current else {}
    files, shipped = {}, set()
    for entry in entries:
        rel = package_path(entry.target)
        shipped.add(rel.split('/', 1)[0])
        files[rel] = (render(entry), entry.mode)
    files.update({rel: value for rel, value in in_use.items() if rel.split('/', 1)[0] not in shipped})
    return files, current, in_use


def compile_all(files, where):
    """Refuses (LibraryError) the first module in files that does not compile. compile() runs in this process and
    writes no bytecode."""
    for rel, (data, _) in sorted(files.items()):
        if rel.endswith('.py'):
            try:
                compile(data, f'{where}/{rel}', 'exec', dont_inherit=True)
            except (SyntaxError, ValueError) as error:
                raise LibraryError(f'{where}/{rel} does not compile ({error}); nothing was switched.') from error


def check(home, record):
    """Right before lib/current switches (record: the switch step's 'library'): every file of the generation is
    there with the content written, and every module compiles. Refuses (LibraryError) otherwise."""
    name, files = record['generation'], {}
    for rel, digest in record['files'].items():
        state = home.state(LIB / name / rel)
        if state.kind != 'file' or state.sha256 != digest:
            raise LibraryError(f'~/{LIB / name / rel} is missing or not what was written; current was not switched.')
        files[rel] = (home.read(LIB / name / rel), state.mode)
    compile_all(files, f'~/{LIB / name}')


def complete(home, name, digests):
    """True when generation name still holds every file with the recorded content."""
    for rel, digest in digests.items():
        state = home.state(LIB / name / rel)
        if state.kind != 'file' or state.sha256 != digest:
            return False
    return True


def inside_generation(path):
    """True for a home path in a generation folder, lib/gen-<id> or below it."""
    parts = PurePosixPath(path).parts
    lib = LIB.parts
    return len(parts) > len(lib) and parts[:len(lib)] == lib and bool(NAME.fullmatch(parts[len(lib)]))


def in_use(home, path):
    """True when the home path is inside the generation lib/current points to (or is that folder): a rollback
    never removes it, whatever else it was told to keep. Refuses (LibraryError) when current points somewhere it
    cannot place: then no generation file may go."""
    current = active(home)
    folder = LIB / current if current else None
    return folder is not None and (path == str(folder) or str(path).startswith(f'{folder}/'))


def remove(home, rel):
    """Remove the folder rel and everything in it, never following a symlink inside it; True when it is gone."""
    root = home.path(rel)
    if home.state(rel).kind != 'dir' or not root.resolve().is_relative_to(home.root):
        return False
    for folder, dirs, files in os.walk(root, topdown=False):
        for name in files + [d for d in dirs if os.path.islink(os.path.join(folder, d))]:
            home.remove(relative(home.root, os.path.join(folder, name)))
        home.remove(relative(home.root, folder))
    return home.state(rel).kind == 'absent'


def generations(home):
    folder = home.path(LIB)
    return sorted(p.name for p in folder.iterdir() if NAME.fullmatch(p.name)) if folder.is_dir() else []


def published(journal, home):
    """The generations this transaction published: a finished step switched lib/current to it, or the step it was on
    when it stopped did, and lib/current names that generation now. Read before a rollback changes anything, since the
    journal records a step before it is made. A published generation is never removed or rewritten by any undo,
    rollback, --keep-changed or cleanup, since a relay may have started on it and pinned it (decision:
    relays-keep-their-release); prune is gone for the same reason."""
    journal = journal or {}
    steps, done = journal.get('steps', []), set(journal.get('done', []))
    finished = journal.get('status') == 'complete' or journal.get('applied') == 'complete'
    in_flight = len(done) if not finished and len(done) < len(steps) else None
    try:
        now = active(home)
    except (LibraryError, OSError):
        now = None
    names = set()
    for number, step in enumerate(steps):
        name = str(step.get('path')) == str(CURRENT) and (step.get('after') or {}).get('link')
        if name and (finished or number in done or (number == in_flight and name == now)):
            names.add(name)
    return names


def in_published(path, names):
    """True when the home path is inside one of these generations."""
    return inside_generation(path) and PurePosixPath(path).parts[len(LIB.parts)] in names


def tidy(home):
    """After a rollback: remove the generations it emptied of their files, with what Python cached while using
    them. A generation still holding files stays."""
    try:
        current = active(home)
    except LibraryError:
        return []
    return [name for name in generations(home) if name != current and not read(home, name)
            and remove(home, LIB / name)]
