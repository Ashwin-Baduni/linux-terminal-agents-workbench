#!/usr/bin/env python3
"""The import-boundary check: the edges between code components the payload really has, against
manifests/architecture.toml (plan section 1.4 and 6.3). Static, standard library only.

  tools/ci/check_boundaries.py            print the report; exit 1 when anything fails
  tools/ci/check_boundaries.py --edges    also list every edge found, declared ones too

What it reads:
  Python files in payload/ (a .py name or a python shebang): import statements, loads by path
    (spec_from_file_location, SourceFileLoader, runpy.run_path; string literals in their arguments, also through a
    variable assigned in the same function or at the top), sys.path changes, and every other string literal that names
    an installed path (~/.local/bin/x, ~/.local/share/..., ~/.config/..., ~/.claude/..., ~/.codex/..., ~/ai-memory/...).
    Docstrings are skipped; comments are not in the syntax tree.
  Other text files in payload/ (shell, tmux, systemd, desktop, JavaScript, Lua, TOML, JSON): the same installed-path
    literals, comment lines skipped.
  installer/*.py: import statements only (the installer must never import the payload).

The library packages (library = true in manifests/files.toml: wb_relay, wb_workspace, wb_menu) are importable names of
their components: `import wb_x...` and `from wb_x... import ...`, at module level or inside a function, is an import
edge to the module file it names, checked like any other import (declared, a lower layer, one of the target's public
modules). Imports inside a package's own component are not edges.

An installed path is mapped to a component through manifests/files.toml (target -> source -> component) or a
component's `state` list. A folder resolves only when everything installed under it belongs to one component.

Edge kinds: import (an import or a load by path), cli (a command in ~/.local/bin, or a Python file run as a program),
files (any other installed file, folder or state path).

Rules (fail):
  1. an edge that is neither declared in `uses` (with its kind) nor an [[exception]];
  2. an import or load by path that points to the same or a higher layer, or to a file that is not one of the target
     component's `modules` (its public modules), unless excepted;
  3. payload importing installer, scripts or test code; installer importing payload modules;
  4. an installed path under ~/.local/bin that no component ships, unless excepted;
  5. a sys.path change in a file that is not a program, or to a folder of another component it may not import.
Warnings (the map may be stale): a declared kind never seen (copy edges are never visible), an exception that matched
nothing, a declared cli/files edge with no contract test named.
"""
import argparse
import ast
from collections import defaultdict
from dataclasses import dataclass
from pathlib import Path, PurePosixPath
import re
import sys

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import architecture  # noqa: E402

LOADERS = {'spec_from_file_location': 1, 'SourceFileLoader': 1, 'run_path': 0}  # name -> index of the path argument
HOME_PATH = re.compile(r'(?<![\w.-])(?:\.local/(?:bin|share|state|lib)|\.config|\.claude|\.codex|ai-memory)'
                       r'(?:/[\w.@+-]+)*')
FORBIDDEN_FROM_PAYLOAD = {'installer', 'scripts', 'tests', 'support', 'public_scan'}
COMMENT = {'#': ('.sh', '.conf', '.toml', '.desktop', '.service', '.timer', '.list', '.yml', '.yaml', '.ini', ''),
           '//': ('.js',), '--': ('.lua',)}


@dataclass(frozen=True)
class Edge:
    source: str
    target: str
    kind: str
    where: str          # path:line
    detail: str         # what was found (the literal or the module)
    file: str = ''      # the target repository file, when one file is meant


@dataclass
class Finding:
    level: str          # FAIL, WARN, INFO
    text: str


class Map:
    """Installed paths -> components, from files.toml and the architecture map."""

    def __init__(self, repo, arch, manifest):
        self.repo, self.arch = repo, arch
        self.target_of, self.source_of = {}, {}
        for entry in manifest.entries:
            if entry.source:
                self.target_of.setdefault(entry.source, entry.target)
                self.source_of[entry.target] = entry.source
        self.state = [(state, c.name) for c in arch.components.values() for state in c.state]
        # Python modules a payload file can import by name: installed .py files, by stem.
        self.modules = {}
        for target, source in self.source_of.items():
            if target.endswith('.py'):
                self.modules.setdefault(PurePosixPath(target).stem, source)
        # Library packages: {top-level name: the repository folder of the package}.
        inits = {PurePosixPath(e.source).parent for e in manifest.entries
                 if getattr(e, 'library', False) and e.source and e.source.endswith('/__init__.py')}
        self.packages = {folder.name: str(folder) for folder in inits if folder.parent not in inits}
        self.sources = set(self.source_of.values()) | {e.source for e in manifest.entries if e.source}

    def package_file(self, module, names=()):
        """The repository file an import of a library package names: `module` (dotted), or with names (from module
        import names) each name as a submodule where one exists. [] when module is no library package."""
        parts = module.split('.')
        root = self.packages.get(parts[0])
        if root is None:
            return []

        def file_of(dotted):
            base = '/'.join([root, *dotted])
            for candidate in (base + '.py', base + '/__init__.py'):
                if candidate in self.sources:
                    return candidate
            return None
        found = [file_of(parts[1:] + [name]) for name in names]
        if names and all(found):
            return found
        for depth in range(len(parts) - 1, -1, -1):   # the deepest module that exists (a name may be an attribute)
            hit = file_of(parts[1:depth + 1])
            if hit:
                return [hit]
        return [root + '/__init__.py']

    def component(self, source):
        return self.arch.component_of(source)

    def resolve(self, candidate):
        """(components, target file or None, is_command) for a path under the home, or (set(), None, False)."""
        path = candidate.strip().rstrip('/.,;:)')
        if path in self.source_of:
            source = self.source_of[path]
            return {self.component(source)}, source, path.startswith('.local/bin/') or path.endswith('.py')
        for state, name in self.state:
            if path == state or path.startswith(state + '/'):
                return {name}, None, False
        below = {self.component(source) for target, source in self.source_of.items() if target.startswith(path + '/')}
        below |= {name for state, name in self.state if state.startswith(path + '/')}
        if len(below) == 1:
            return below, None, False
        return set(), None, path.startswith('.local/bin/')

    def sibling(self, source, name):
        """The repository file installed beside `source` under the name `name`, or None."""
        target = self.target_of.get(source)
        if not target or '/' in name:
            return None
        return self.source_of.get(str(PurePosixPath(target).parent / name))


def payload_files(repo, files):
    python, text = [], []
    for name in files:
        if not name.startswith('payload/'):
            continue
        path = repo / name
        try:
            head = path.read_bytes()[:200]
        except OSError:
            continue
        if b'\0' in head or name.endswith(('.svg', '.css')):
            continue
        if name.endswith('.py') or (head.startswith(b'#!') and b'python' in head.split(b'\n', 1)[0]):
            python.append(name)
        else:
            text.append(name)
    return python, text


def docstrings(tree):
    found = set()
    for node in ast.walk(tree):
        if isinstance(node, (ast.Module, ast.ClassDef, ast.FunctionDef, ast.AsyncFunctionDef)) and node.body:
            first = node.body[0]
            if isinstance(first, ast.Expr) and isinstance(first.value, ast.Constant) and isinstance(first.value.value, str):
                found.add(id(first.value))
    return found


def call_name(node):
    func = node.func
    return func.attr if isinstance(func, ast.Attribute) else func.id if isinstance(func, ast.Name) else ''


_ASSIGNED = {}


def assigned(scope):
    """{name: [assigned values]} for the plain assignments inside a function or module (cached per node)."""
    if id(scope) not in _ASSIGNED:
        found = defaultdict(list)
        for node in ast.walk(scope):
            if isinstance(node, ast.Assign):
                for target in node.targets:
                    if isinstance(target, ast.Name):
                        found[target.id].append(node.value)
        _ASSIGNED[id(scope)] = (scope, found)  # the node is kept so its id is never reused while cached
    return _ASSIGNED[id(scope)][1]


def strings_in(node, scopes, seen=None):
    """String constants inside an expression, following names to their assignments in the given scopes."""
    seen = set() if seen is None else seen
    found = []
    for child in ast.walk(node):
        if isinstance(child, ast.Constant) and isinstance(child.value, str):
            found.append(child)
        elif isinstance(child, ast.Name) and child.id not in seen:
            seen.add(child.id)
            for scope in scopes:
                values = assigned(scope).get(child.id)
                if values:
                    for value in values:
                        found += strings_in(value, scopes, seen)
                    break
    return found


def uses_file_name(node):
    return any(isinstance(n, ast.Name) and n.id == '__file__' for n in ast.walk(node))


class Scanner:
    def __init__(self, repo, arch, manifest, files):
        self.repo, self.arch = repo, arch
        self.map = Map(repo, arch, manifest)
        self.files = files
        self.edges, self.findings, self.syspath = [], [], []

    def add(self, source_file, line, components, kind, detail, target_file=None):
        source = self.map.component(source_file)
        for target in components:
            if target and target != source:
                self.edges.append(Edge(source, target, kind, f'{source_file}:{line}', detail, target_file or ''))

    def literal(self, source_file, line, text):
        """Installed paths named in one string."""
        for match in HOME_PATH.finditer(text):
            components, target, command = self.map.resolve(match[0])
            if components:
                self.add(source_file, line, components, 'cli' if command else 'files', match[0], target)
            elif command:
                name = PurePosixPath(match[0]).name
                self.edges.append(Edge(self.map.component(source_file), name, 'cli', f'{source_file}:{line}', match[0]))

    def python(self, name):
        tree = ast.parse((self.repo / name).read_text(), name)
        skip = docstrings(tree)
        parents = {id(child): node for node in ast.walk(tree) for child in ast.iter_child_nodes(node)}
        program = (self.repo / name).read_bytes().startswith(b'#!') or any(
            isinstance(n, ast.If) and isinstance(n.test, ast.Compare) and isinstance(n.test.left, ast.Name)
            and n.test.left.id == '__name__' for n in tree.body)

        def scopes(node):
            found, current = [], parents.get(id(node))
            while current is not None:
                if isinstance(current, (ast.FunctionDef, ast.AsyncFunctionDef)):
                    found.append(current)
                current = parents.get(id(current))
            return found + [tree]

        own = self.map.component(name)
        for node in ast.walk(tree):
            if isinstance(node, (ast.Import, ast.ImportFrom)):
                if isinstance(node, ast.ImportFrom) and node.level:
                    continue
                for module in ([a.name for a in node.names] if isinstance(node, ast.Import) else [node.module or '']):
                    top = module.split('.')[0]
                    if top in FORBIDDEN_FROM_PAYLOAD:
                        self.findings.append(Finding('FAIL', f'{name}:{node.lineno}: payload imports {module} '
                                                     '(installer, scripts and tests are never imported by the payload)'))
                    elif top in self.map.packages:
                        names = [a.name for a in node.names] if isinstance(node, ast.ImportFrom) else []
                        for target in self.map.package_file(module, names):
                            self.add(name, node.lineno, {self.map.component(target)}, 'import', f'import {module}', target)
                    elif top in self.map.modules and top not in sys.stdlib_module_names:
                        source = self.map.modules[top]
                        self.add(name, node.lineno, {self.map.component(source)}, 'import', f'import {module}', source)
            elif isinstance(node, ast.Call) and call_name(node) in LOADERS:
                index = LOADERS[call_name(node)]
                args = node.args[index:] + [k.value for k in node.keywords]
                for arg in args:
                    for constant in strings_in(arg, scopes(node)):
                        skip.add(id(constant))
                        target = self.map.sibling(name, constant.value)
                        if target:
                            self.add(name, node.lineno, {self.map.component(target)}, 'import', constant.value, target)
                            continue
                        for match in HOME_PATH.finditer(constant.value):
                            components, target, _ = self.map.resolve(match[0])
                            self.add(name, node.lineno, components, 'import', match[0], target)
            elif isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute) and node.func.attr in ('insert', 'append') \
                    and isinstance(node.func.value, ast.Attribute) and node.func.value.attr == 'path' \
                    and isinstance(node.func.value.value, ast.Name) and node.func.value.value.id == 'sys':
                folders = set()
                for arg in node.args:
                    if uses_file_name(arg):
                        folders.add(own)
                    for constant in strings_in(arg, scopes(node)):
                        skip.add(id(constant))
                        for match in HOME_PATH.finditer(constant.value):
                            folders |= self.map.resolve(match[0])[0] or self.ambiguous(match[0])
                self.syspath.append((name, node.lineno, program, folders))
        for node in ast.walk(tree):
            if isinstance(node, ast.Constant) and isinstance(node.value, str) and id(node) not in skip:
                target = self.map.sibling(name, node.value) if node.value.endswith('.py') else None
                if target:
                    self.add(name, node.lineno, {self.map.component(target)}, 'cli', node.value, target)
                else:
                    self.literal(name, node.lineno, node.value)

    def ambiguous(self, path):
        """Every component installing something under a folder (for sys.path folders shared by several)."""
        return {self.map.component(s) for t, s in self.map.source_of.items() if t.startswith(path.rstrip('/') + '/')}

    def text(self, name):
        suffix = PurePosixPath(name).suffix
        marker = next((m for m, suffixes in COMMENT.items() if suffix in suffixes), None)
        if suffix == '.json':
            marker = None
        for number, line in enumerate((self.repo / name).read_text(errors='replace').splitlines(), 1):
            if marker and line.lstrip().startswith(marker):
                continue
            self.literal(name, number, line)

    def installer(self, name):
        tree = ast.parse((self.repo / name).read_text(), name)
        for node in ast.walk(tree):
            if isinstance(node, (ast.Import, ast.ImportFrom)) and not getattr(node, 'level', 0):
                for module in ([a.name for a in node.names] if isinstance(node, ast.Import) else [node.module or '']):
                    top = module.split('.')[0]
                    if (top in self.map.modules or top in self.map.packages) and top not in sys.stdlib_module_names:
                        self.findings.append(Finding('FAIL', f'{name}:{node.lineno}: the installer imports payload '
                                                     f'module {module} (it reads the payload as data only)'))
            elif isinstance(node, ast.Call) and call_name(node) in LOADERS:
                self.findings.append(Finding('FAIL', f'{name}:{node.lineno}: the installer loads code by path'))

    def run(self):
        python, text = payload_files(self.repo, self.files)
        for name in python:
            self.python(name)
        for name in text:
            self.text(name)
        for name in self.files:
            if name.startswith('installer/') and name.endswith('.py'):
                self.installer(name)
        return self


def excepted(arch, edge):
    for exception in arch.exceptions:
        if exception.record_only:
            continue
        if (exception.source, exception.target, exception.kind) == (edge.source, edge.target, edge.kind) \
                and (not exception.where or edge.where.startswith(exception.where)):
            return exception
    return None


def judge(scan):
    """Findings for every edge, plus the stale-map warnings."""
    arch, findings = scan.arch, list(scan.findings)
    verdicts, used_exceptions, seen = [], set(), defaultdict(set)
    for edge in sorted(set(scan.edges), key=lambda e: (e.source, e.target, e.kind, e.where)):
        source = arch.components.get(edge.source)
        target = arch.components.get(edge.target)
        problems = []
        if target is None:
            problems.append(f'names {edge.detail}, which no component ships')
        else:
            seen[(edge.source, edge.target)].add(edge.kind)
            if edge.kind not in source.uses.get(edge.target, set()):
                problems.append(f'undeclared {edge.kind} edge (add it to component {edge.source} uses)')
            if edge.kind == 'import':
                if source.layer is None or target.layer is None or target.layer >= source.layer:
                    problems.append(f'imports from layer {target.layer} into layer {source.layer} (only lower layers)')
                if edge.file and edge.file not in target.modules:
                    problems.append(f'loads {edge.file}, which is not one of {edge.target}\'s public modules')
        exception = excepted(arch, edge) if problems else None
        if exception:
            used_exceptions.add(exception.id)
            verdicts.append(('EXCEPTED', edge, f'{exception.id}: {exception.reason}'))
        elif problems:
            verdicts.append(('FAIL', edge, '; '.join(problems)))
        else:
            verdicts.append(('ok', edge, 'declared'))
    for name, line, program, folders in scan.syspath:
        own = arch.component_of(name)
        allowed = {own} | {other for other, kinds in arch.components[own].uses.items() if 'import' in kinds}
        if not program:
            findings.append(Finding('FAIL', f'{name}:{line}: sys.path is changed in a file that is not a program'))
        elif not folders:
            findings.append(Finding('WARN', f'{name}:{line}: sys.path is changed to a folder the check cannot name'))
        elif not folders & allowed:
            findings.append(Finding('FAIL', f'{name}:{line}: sys.path points at {", ".join(sorted(folders))}, '
                                    f'which {own} may not import'))
        else:
            findings.append(Finding('INFO', f'{name}:{line}: sys.path change in a program, to a folder of '
                                    f'{", ".join(sorted(folders & allowed))}'))
    for component in arch.components.values():
        for other, kinds in sorted(component.uses.items()):
            for kind in sorted(kinds - {'copy'} - seen.get((component.name, other), set())):
                findings.append(Finding('WARN', f'{component.name} declares a {kind} edge to {other} that the code does '
                                        'not show (stale, or not visible to a static scan)'))
            for kind in sorted(kinds & {'cli', 'files'}):
                if other not in component.contracts:
                    findings.append(Finding('WARN', f'{component.name} -> {other} ({kind}) has no contract test named'))
                    break
    for exception in arch.exceptions:
        if not exception.record_only and exception.id not in used_exceptions:
            findings.append(Finding('WARN', f'exception {exception.id} matched nothing: remove it if its edge is gone'))
    return verdicts, findings


def check(repo=architecture.REPO, files=None, arch=None, manifest=None):
    """(verdicts, findings) for a repository."""
    arch = arch or architecture.load(repo)
    if manifest is None:
        _, manifest = architecture.shipped(repo)
    files = architecture.repository_files(repo) if files is None else files
    return judge(Scanner(Path(repo), arch, manifest, files).run())


def report(verdicts, findings, edges=False, out=sys.stdout):
    failures = [v for v in verdicts if v[0] == 'FAIL'] + [('FAIL', None, f.text) for f in findings if f.level == 'FAIL']
    groups = defaultdict(list)
    for level, edge, why in verdicts:
        groups[(edge.source, edge.target, edge.kind, level, why)].append(edge.where)
    print('Boundary check: edges between code components (manifests/architecture.toml)', file=out)
    for (source, target, kind, level, why), places in sorted(groups.items()):
        if level == 'ok' and not edges:
            continue
        shown = ', '.join(places[:4]) + (f' and {len(places) - 4} more' if len(places) > 4 else '')
        print(f'  {level:<8} {source} -> {target} ({kind}): {why}\n           at {shown}', file=out)
    if not edges:
        declared = sorted({(s, t, k) for (s, t, k, level, _) in groups if level == 'ok'})
        print(f'  ok       {len(declared)} declared edges: ' + ', '.join(f'{s}->{t} ({k})' for s, t, k in declared), file=out)
    for finding in findings:
        if finding.level != 'INFO' or edges:
            print(f'  {finding.level:<8} {finding.text}', file=out)
    counts = defaultdict(int)
    for level, *_ in verdicts:
        counts[level] += 1
    for finding in findings:
        counts[finding.level] += 1
    print(f'{len(failures)} failure(s); {counts["EXCEPTED"]} excepted, {counts["ok"]} declared, '
          f'{counts["WARN"]} warning(s)', file=out)
    return 1 if failures else 0


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument('--edges', action='store_true', help='list every edge found, declared ones too')
    parser.add_argument('--repo', type=Path, default=architecture.REPO, help=argparse.SUPPRESS)
    args = parser.parse_args()
    verdicts, findings = check(args.repo)
    return report(verdicts, findings, args.edges)


if __name__ == '__main__':
    sys.exit(main())
