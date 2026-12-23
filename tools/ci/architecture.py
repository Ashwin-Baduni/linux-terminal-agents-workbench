"""Read manifests/architecture.toml: the code components, the files each owns, and what each may use.

Used by tests/repo/test_architecture.py, tools/ci/check_boundaries.py and tools/ci/changed.py (tests/run.py --changed).
Standard library only.

Globs (paths, tests, run-everything):
  *    any run of characters inside one folder (never '/')
  ?    one character inside a folder
  **   any run of characters across folders; 'a/**' is everything below a, '**/x' is x in any folder (also the top)
Everything else matches itself (no character classes, no braces).
"""
from dataclasses import dataclass, field
import functools
import os
from pathlib import Path
import re
import subprocess
import tomllib

REPO = Path(__file__).resolve().parents[2]
MANIFEST = 'manifests/architecture.toml'
KINDS = ('import', 'cli', 'files', 'copy')
WILDCARD = re.compile(r'[*?]')


@functools.lru_cache(maxsize=None)
def glob_regex(pattern):
    """The compiled regular expression for one glob (see the module docstring)."""
    if not pattern or pattern.startswith('/') or pattern.endswith('/'):
        raise ValueError(f'a glob is a repository path without a leading or trailing slash: {pattern!r}')
    out, i = [], 0
    while i < len(pattern):
        if pattern.startswith('**/', i):
            out.append('(?:.*/)?')
            i += 3
        elif pattern.startswith('**', i):
            out.append('.*')
            i += 2
        elif pattern[i] == '*':
            out.append('[^/]*')
            i += 1
        elif pattern[i] == '?':
            out.append('[^/]')
            i += 1
        else:
            out.append(re.escape(pattern[i]))
            i += 1
    return re.compile(''.join(out) + r'\Z', re.S)


def matches(pattern, path):
    return glob_regex(pattern).match(path) is not None


@dataclass
class Component:
    name: str
    install: str            # the install bundle (components.toml) whose files these are; '' when nothing is installed
    layer: int | None       # None for components that are not installed
    paths: list
    tests: list
    uses: dict              # other component -> set of kinds
    public: list = field(default_factory=list)
    modules: list = field(default_factory=list)       # repository files others may import or load by path
    state: list = field(default_factory=list)         # runtime paths under the home this component owns
    shipped_by: dict = field(default_factory=dict)    # repository file -> the bundle that installs it instead
    contracts: dict = field(default_factory=dict)     # other component -> test file proving the cli/files contract
    agreements: dict = field(default_factory=dict)    # other component -> test file proving a hand-written copy agrees

    def owns(self, path):
        return any(matches(p, path) for p in self.paths + self.tests)


@dataclass
class Exception_:
    id: str
    source: str
    target: str
    kind: str
    where: str
    reason: str
    until: str
    record_only: bool = False


@dataclass
class Architecture:
    components: dict
    exceptions: list
    run_everything: list
    raw: dict
    always: list = field(default_factory=list)     # [selection] always: suites every narrow selection runs
    readers: dict = field(default_factory=dict)    # [selection.readers]: glob -> test files that read it directly
    inputs: dict = field(default_factory=dict)     # [selection.inputs]: suite -> globs of what it loads and runs
    direct: dict = field(default_factory=dict)     # [selection.direct]: path -> suites added; no reverse walk
    label: dict = field(default_factory=dict)      # [selection.label]: {path, suites} for a proved label bump

    def owners(self, path):
        """Every component whose paths or tests match a repository path (exactly one when the map is sound)."""
        return [c.name for c in self.components.values() if c.owns(path)]

    def component_of(self, path):
        found = self.owners(path)
        return found[0] if len(found) == 1 else None

    def dependents(self, names):
        """The named components and every component that uses one of them, over all edge kinds, transitively."""
        found, pending = set(names), list(names)
        while pending:
            name = pending.pop()
            for other in self.components.values():
                if name in other.uses and other.name not in found:
                    found.add(other.name)
                    pending.append(other.name)
        return found


def kinds_of(value, where):
    kinds = {kind.strip() for kind in str(value).split('+')}
    unknown = kinds - set(KINDS)
    if unknown:
        raise ValueError(f'{where}: unknown kind(s) {", ".join(sorted(unknown))}; kinds are {", ".join(KINDS)}')
    return kinds


def load(repo=REPO):
    return parse((Path(repo) / MANIFEST).read_text())


def parse(text):
    """The map a manifest's text holds."""
    raw = tomllib.loads(text)
    if raw.get('format') != 1:
        raise ValueError(f'{MANIFEST}: format 1 expected')
    components = {}
    for name, body in raw.get('component', {}).items():
        components[name] = Component(
            name=name, install=body.get('install', ''), layer=body.get('layer'), paths=list(body.get('paths', [])),
            tests=list(body.get('tests', [])),
            uses={other: kinds_of(kind, f'component {name} uses {other}') for other, kind in body.get('uses', {}).items()},
            public=list(body.get('public', [])), modules=list(body.get('modules', [])), state=list(body.get('state', [])),
            shipped_by=dict(body.get('shipped_by', {})), contracts=dict(body.get('contracts', {})),
            agreements=dict(body.get('agreements', {})))
    exceptions = [Exception_(id=e.get('id', ''), source=e.get('from', ''), target=e.get('to', ''), kind=e.get('kind', ''),
                             where=e.get('where', ''), reason=e.get('reason', ''), until=e.get('until', ''),
                             record_only=bool(e.get('record_only', False)))
                  for e in raw.get('exception', [])]
    chosen = raw.get('selection', {})
    return Architecture(components=components, exceptions=exceptions,
                        run_everything=list(raw.get('run-everything', {}).get('paths', [])), raw=raw,
                        always=list(chosen.get('always', [])),
                        readers={glob: list(tests) for glob, tests in chosen.get('readers', {}).items()},
                        inputs={suite: list(globs) for suite, globs in chosen.get('inputs', {}).items()},
                        direct={path: list(suites) for path, suites in chosen.get('direct', {}).items()},
                        label=dict(chosen.get('label', {})))


def shipped(repo=REPO):
    """{repository file: install bundle} for every file the installer ships: files.toml sources (trees expanded) and the
    gsettings and preset files components.toml names."""
    import sys
    if str(repo) not in sys.path:
        sys.path.insert(0, str(repo))
    from installer.manifest import load as load_manifest
    manifest = load_manifest(repo)
    found = {}
    for entry in manifest.entries:
        if entry.source:
            found.setdefault(entry.source, set()).add(entry.component)
    for name, component in manifest.components.items():
        for reference in [component.get('gsettings'), *component.get('presets', {}).values()]:
            if reference:
                found.setdefault(reference, set()).add(name)
    return found, manifest


def problems(arch, files, shipped_files, bundles, exists):
    """Everything wrong with the map; empty when it is sound.

    files          every repository file (repository_files())
    shipped_files  {file: set of bundles that install it} (shipped())
    bundles        the install bundles' names (components.toml)
    exists         a function telling whether a repository path is a file
    """
    found = []
    names = set(arch.components)
    for component in arch.components.values():
        where = f'component {component.name}'
        if component.install and component.install not in bundles:
            found.append(f'{where}: install bundle "{component.install}" is not in components.toml')
        if component.install and not isinstance(component.layer, int):
            found.append(f'{where}: an installed component needs a layer (an integer)')
        if not component.install and component.layer is not None:
            found.append(f'{where}: a component that installs nothing has no layer')
        if not component.paths:
            found.append(f'{where}: owns no paths')
        for pattern in component.paths + component.tests:
            try:
                glob_regex(pattern)
            except ValueError as error:
                found.append(f'{where}: {error}')
                continue
            if not WILDCARD.search(pattern) and not exists(pattern):
                found.append(f'{where}: {pattern} does not exist')
        for other in list(component.uses) + list(component.contracts) + list(component.agreements):
            if other not in names:
                found.append(f'{where}: names unknown component "{other}"')
            elif other == component.name:
                found.append(f'{where}: names itself as a dependency')
        for other in component.contracts:
            if other in component.uses and not component.uses[other] & {'cli', 'files'}:
                found.append(f'{where}: a contract test for {other}, but no cli or files edge to it')
        for other in component.agreements:
            if 'copy' not in component.uses.get(other, set()):
                found.append(f'{where}: an agreement test for {other}, but no copy edge to it')
        for other, kinds in component.uses.items():
            if 'copy' in kinds and other not in component.agreements:
                found.append(f'{where}: copies {other} but names no agreement test')
        for test in [*component.contracts.values(), *component.agreements.values()]:
            if not exists(test):
                found.append(f'{where}: test file {test} does not exist')
        for module in component.modules:
            if not component.owns(module):
                found.append(f'{where}: public module {module} is not one of its own files')
            elif not exists(module):
                found.append(f'{where}: public module {module} does not exist')
        for path, bundle in component.shipped_by.items():
            if not component.owns(path):
                found.append(f'{where}: shipped_by names {path}, which is not one of its files')
            if bundle not in bundles:
                found.append(f'{where}: shipped_by names unknown bundle "{bundle}"')
    for exception in arch.exceptions:
        where = f'exception {exception.id or "(no id)"}'
        if not exception.id or not exception.reason or not exception.until:
            found.append(f'{where}: needs an id, a reason and an until')
        if exception.kind not in KINDS:
            found.append(f'{where}: unknown kind "{exception.kind}"')
        if exception.source not in names:
            found.append(f'{where}: unknown component "{exception.source}"')
    for pattern in arch.run_everything:
        try:
            glob_regex(pattern)
        except ValueError as error:
            found.append(f'run-everything: {error}')
    for path in files:
        owners = arch.owners(path)
        if not owners:
            found.append(f'{path}: in no component (add it to a component\'s paths or tests)')
        elif len(owners) > 1:
            found.append(f'{path}: in more than one component ({", ".join(owners)})')
    for path, installed_by in sorted(shipped_files.items()):
        owner = arch.component_of(path)
        if owner is None:
            continue  # reported above
        component = arch.components[owner]
        expected = {component.shipped_by.get(path, component.install)}
        if installed_by != expected:
            found.append(f'{path}: installed by {", ".join(sorted(installed_by))}, but its component {owner} says '
                         f'{", ".join(sorted(expected)) or "nothing is installed"}')
    return found


def repository_files(repo=REPO):
    """Every file of the repository that is tracked or would be added by `git add -A` (untracked, not ignored).
    Entries git reports as folders (a nested repository) are left out. Without git: a walk of the folder that skips
    .git, .scratch and __pycache__."""
    repo = Path(repo)
    try:
        listed = subprocess.run(['git', '-C', str(repo), 'ls-files', '-z', '--cached', '--others', '--exclude-standard'],
                                capture_output=True, check=True).stdout.decode()
        names = sorted({name for name in listed.split('\0') if name and not name.endswith('/')})
        return [name for name in names if (repo / name).is_file() or (repo / name).is_symlink()]
    except (OSError, subprocess.CalledProcessError):
        found = []
        for root, dirs, files in os.walk(repo):
            dirs[:] = [d for d in dirs if d not in ('.git', '.scratch', '__pycache__')]
            found += [str((Path(root) / f).relative_to(repo)) for f in files]
        return sorted(found)
