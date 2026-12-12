#!/usr/bin/env python3
"""Checks for the public memory starter: every file this repository ships into ~/ai-memory, all of them under
templates/memory/ (which mirrors the installed memory; its relay-controls/ is rendered from the relay's code).

The gate is provenance. Every file under ROOTS must be on the public source list, public-sources.toml, beside this
file: a written file with the digest of its reviewed text, a generated file equal to a fresh render of public code
(scripts/build-relay-controls.py). So no text reaches the starter without a reviewed entry, whatever it says. On top
of that every file is checked for symlinks, home folders, email addresses, profile notes, links to notes that do not
ship, and the names of the machine running the check (its home, user, host and git identity).

Private patterns (names of people, companies, projects) are kept in a file outside the repository and given with
--patterns, as for scripts/check-public.py. The test suites never see that file: they run in an isolated environment,
so a release runs this check with --patterns itself, beside check-public.py --history --patterns.

capitalised() only flags words for a person to read. It passes or fails nothing: a private name can be lowercase or
begin a sentence, and ordinary terms are capitalised too.

  python3 tests/memory/starter/starter_checks.py                     the findings (exit 1 when there are any) and flags
  python3 tests/memory/starter/starter_checks.py --patterns FILE     also the private patterns in FILE (one regular
                                                                      expression per line, # for comments; repeatable)
  python3 tests/memory/starter/starter_checks.py --entries           a source entry for every starter file, with the
                                                                      current digest of each written one, for review
"""
import argparse
import hashlib
import importlib.util
import os
from pathlib import Path, PurePosixPath
import posixpath
import re
import sys
import tomllib

REPO = Path(__file__).resolve().parents[3]
ROOTS = ('templates/memory',)
SOURCES = Path(__file__).with_name('public-sources.toml')
GENERATOR = 'scripts/build-relay-controls.py'
GENERATED_ROOT = 'templates/memory/relay-controls'
NOTE_TYPES = ('feedback', 'reference')   # never 'user': a profile of a person does not ship

sys.path.insert(0, str(REPO / 'scripts'))
import public_scan  # noqa: E402

HOME_FOLDERS = re.compile(r'/home/|/Users/|/root/|[A-Za-z]:\\Users\\')
LINK = re.compile(r'\[[^\]\n]*\]\(([^)\s]+)\)')
WIKI = re.compile(r'\[\[([^\]\n]+)\]\]')
FENCED = re.compile(r'^(`{3,}|~{3,})[^\n]*\n.*?^\1[ \t]*$', re.S | re.M)
INLINE = re.compile(r'(`+)(?:(?!\1).)+?\1', re.S)
FRONTMATTER = re.compile(r'\A---\n(.*?)\n---\n', re.S)
# Words that may stand capitalised mid-sentence without a second look. Anything else is printed for review only.
ORDINARY = {
    'Claude', 'Code', 'Codex', 'OpenCode', 'Workspace', 'GitHub', 'Git', 'Linux', 'Ubuntu', 'GNOME', 'Python',
    'Markdown', 'HTML', 'JSON', 'TOML', 'RAM', 'GPU', 'CPU', 'MB', 'GB', 'KiB', 'README', 'AGENTS', 'CLAUDE', 'MEMORY',
    'READY', 'CAUTION', 'STOP', 'OK', 'FYI', 'Agent', 'Relay', 'Orchestrator', 'Researcher', 'Auditor', 'Coder', 'Why',
    'How', 'Plan', 'Check', 'Created', 'Training', 'Use', 'Per', 'Source', 'T3', 'December', 'Open', 'Both', 'Started',
    'The', 'Nothing', 'Every', 'Read', 'Train', 'Give', 'Create', 'Report', 'Which', 'Do', 'Is', 'All', 'Finish',
    'Finished', 'Still', 'Your', 'You', 'Links', 'Global', 'Project', 'Memory', 'Working', 'Results', 'Heavy',
}


def load_build(repo=REPO):
    spec = importlib.util.spec_from_file_location('starter_build_relay_controls', Path(repo) / GENERATOR)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def render():
    """{repository path: text} of every generated starter file, rendered from this checkout's public code."""
    return {f'{GENERATED_ROOT}/{name}': text for name, text in load_build().render().items()}


def load_sources(path=SOURCES):
    return {entry['path']: entry for entry in tomllib.loads(Path(path).read_text()).get('source', [])}


def walk(root):
    """(regular files, findings) under ROOTS in root: relative paths; a symlink or special file is a finding."""
    files, findings = [], []
    for top in ROOTS:
        base = Path(root) / top
        if base.is_symlink():
            findings.append(f'{top}: a symlink; the starter ships plain files only')
            continue
        for folder, dirs, names in os.walk(base, followlinks=False):
            for name in sorted(dirs + names):
                path = Path(folder) / name
                relative = path.relative_to(root).as_posix()
                if path.is_symlink():
                    findings.append(f'{relative}: a symlink; the starter ships plain files only')
                elif name in names and not path.is_file():
                    findings.append(f'{relative}: not a regular file')
                elif name in names:
                    files.append(relative)
    return sorted(files), findings


def installed_name(path):
    """Where a starter file lands, relative to the home (None: not inside the memory)."""
    if path.startswith(GENERATED_ROOT + '/'):
        return 'ai-memory/relay-controls/' + path.removeprefix(GENERATED_ROOT + '/')
    rest = path.removeprefix('templates/memory/')
    if rest == 'managed-block.md':
        return 'ai-memory/MEMORY.md'           # merged into the index between its markers
    if rest in ('MEMORY.md', 'repo-visibility.md') or rest.startswith('rules/'):
        return 'ai-memory/' + rest
    # README.md here, the one-line READMEs that show global/ and projects/ on GitHub (the installer creates those
    # folders empty), and the sources of the CLAUDE.md and AGENTS.md merges.
    return None


def strip_code(text):
    return INLINE.sub('', FENCED.sub('', text))


def frontmatter(text):
    """{key: value} of a note's frontmatter (the simple form the memory uses), or None."""
    match = FRONTMATTER.match(text)
    if not match:
        return None
    found, parent = {}, ''
    for line in match.group(1).splitlines():
        key, _, value = line.strip().partition(':')
        if line.startswith((' ', '\t')):
            found[f'{parent}.{key}'] = value.strip()
        else:
            parent = key
            found[key] = value.strip()
    return found


def sha256(data):
    return hashlib.sha256(data).hexdigest()


def private_patterns(machine=True, pattern_files=()):
    """{label: regular expression}: this machine's names, and the private patterns of the files given (read with the
    same reader as scripts/check-public.py --patterns)."""
    found = dict(public_scan.machine_patterns()) if machine else {}
    if pattern_files:
        found.update({label: pattern for label, pattern in public_scan.patterns(pattern_files).items()
                      if label.startswith('private pattern ')})
    return found


def check(root=REPO, sources=SOURCES, rendered=None, machine=True, pattern_files=()):
    """Every finding for the starter in root; [] means it may be published. pattern_files: private pattern files kept
    outside the repository (none inside the test suites)."""
    root = Path(root)
    files, findings = walk(root)
    listed = load_sources(sources)
    rendered = render() if rendered is None else rendered
    for path in files:
        if path not in listed:
            findings.append(f'{path}: not on the public source list ({SOURCES.name}); add an entry once its text '
                            'has been reviewed')
    for path, entry in listed.items():
        file = root / path
        if not path.startswith(tuple(top + '/' for top in ROOTS)):
            findings.append(f'{path}: listed, but outside the starter folders')
        elif not file.is_file() or file.is_symlink():
            findings.append(f'{path}: listed, but missing')
        elif entry.get('origin') == 'written':
            digest = sha256(file.read_bytes())
            if digest != entry.get('sha256'):
                findings.append(f'{path}: changed since its text was reviewed (sha256 {digest}); update its entry '
                                'after review')
        elif entry.get('origin') == 'generated':
            if entry.get('generator') != GENERATOR or not path.startswith(GENERATED_ROOT + '/'):
                findings.append(f'{path}: generated files come from {GENERATOR} into {GENERATED_ROOT}/ only')
            elif path not in rendered:
                findings.append(f'{path}: listed as generated, but {GENERATOR} does not render it')
            elif file.read_text() != rendered[path]:
                findings.append(f'{path}: differs from a fresh render of public code; run {GENERATOR}')
        else:
            findings.append(f'{path}: origin must be "written" or "generated"')
    patterns = private_patterns(machine, pattern_files)
    homes = {str(Path.home()), str(Path(os.path.expanduser('~')).resolve())}
    shipped = {installed_name(path): path for path in files if installed_name(path)}
    names = set()
    for target, path in shipped.items():
        if target.endswith('.md'):
            meta = frontmatter((root / path).read_text(errors='replace'))
            names.add(PurePosixPath(target).stem)
            if meta and meta.get('name'):
                names.add(meta['name'])
    for path in files:
        try:
            text = (root / path).read_text()
        except UnicodeDecodeError:
            findings.append(f'{path}: not UTF-8 text')
            continue
        findings += content_findings(path, text, patterns, homes, shipped, names, root)
    return findings


def content_findings(path, text, patterns, homes, shipped, names, root):
    findings = []
    for number, line in enumerate(text.splitlines(), 1):
        where = f'{path}:{number}'
        if HOME_FOLDERS.search(line) or any(home in line for home in homes):
            findings.append(f'{where}: a home folder; write the portable ~/ form')
        for match in public_scan.EMAIL.finditer(line):
            findings.append(f'{where}: an email address ({match.group(0)})')
        for kind, pattern in patterns.items():
            if re.search(pattern, line):
                findings.append(f'{where}: {kind}')
    meta = frontmatter(text)
    if meta and meta.get('metadata.type') not in NOTE_TYPES:
        findings.append(f'{path}: a note of type {meta.get("metadata.type")!r}; the starter ships '
                        + ' and '.join(NOTE_TYPES) + ' notes only')
    prose = strip_code(text)
    target = installed_name(path)
    for link in LINK.findall(prose):
        if re.match(r'[a-z][a-z0-9+.-]*:', link) or link.startswith('#'):
            continue                                        # a web address or an anchor in the same file
        link = link.split('#', 1)[0]
        if target:
            resolved = posixpath.normpath(posixpath.join(posixpath.dirname(target), link))
            if resolved not in shipped and not any(name.startswith(resolved + '/') for name in shipped):
                findings.append(f'{path}: links to {link}, which the starter does not ship')
        elif not (root / posixpath.dirname(path) / link).exists():
            findings.append(f'{path}: links to {link}, which does not exist')
    for name in WIKI.findall(prose):
        if name.strip() not in names:
            findings.append(f'{path}: links to [[{name}]], which the starter does not ship')
    return findings


def capitalised(text):
    """Capitalised words inside sentences that are not on the ordinary list: for a person to read, never a verdict."""
    flagged = set()
    for cell in (cell for line in strip_code(text).splitlines() for cell in line.split('|')):   # a table cell starts anew
        for match in re.finditer(r'\b[A-Z][A-Za-z0-9]*[a-z][A-Za-z0-9]*\b', cell):
            before = re.sub(r'[\s*_#>(\[\-"“]+$', '', cell[:match.start()])
            if before and not before.endswith(('.', '!', '?', ':', ';')) and match.group(0) not in ORDINARY:
                flagged.add(match.group(0))
    return sorted(flagged)


def entries(root=REPO):
    """The public source list for the starter as it stands, for a reviewer to compare with the checked-in one."""
    files, _ = walk(root)
    lines = []
    for path in files:
        lines += ['[[source]]', f'path = "{path}"']
        if path.startswith(GENERATED_ROOT + '/'):
            lines += ['origin = "generated"', f'generator = "{GENERATOR}"']
        else:
            lines += ['origin = "written"', f'sha256 = "{sha256((Path(root) / path).read_bytes())}"']
        lines.append('')
    return '\n'.join(lines)


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument('--entries', action='store_true', help='print a source entry for every starter file')
    parser.add_argument('--patterns', type=Path, action='append', default=[],
                        help='a private patterns file kept outside the repository (repeatable)')
    args = parser.parse_args()
    if args.entries:
        print(entries(), end='')
        return 0
    for file in args.patterns:
        if not file.is_file():
            parser.error(f'{file}: no such patterns file')
    findings = check(pattern_files=args.patterns)
    for finding in findings:
        print(finding)
    for path in walk(REPO)[0]:
        words = capitalised((REPO / path).read_text(errors='replace'))
        if words:
            print(f'review (not a verdict): {path}: ' + ', '.join(words))
    used = ', '.join(str(file) for file in args.patterns) or 'none given'
    print(f'{len(findings)} finding(s); private patterns files: {used}')
    return 1 if findings else 0


if __name__ == '__main__':
    sys.exit(main())
