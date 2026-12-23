"""Choose the test suites a change needs (tests/run.py --changed): two selections (decision: changed-two-selections).

Narrow (tests/run.py --changed), for the working loop: a suite runs when a changed file matches one of its declared
inputs ([selection.inputs] of manifests/architecture.toml), is read directly by one of its tests ([selection.readers],
and the views deck's own inventory), or is one of its scripts. The [selection] always suites (repo, standards) run
too, but do not count as a match: a changed file that matches nothing selects the wide set for it, and the notes name
the file.

Wide (tests/run.py --changed --wide), once before a release: the union of the reverse-dependency selection below, the
suites of the contract and agreement tests of the changed components, the direct readers, and everything narrow
selects. The reverse-dependency selection: the files changed since a base commit, the code components that own them,
those components' suites, and the suites of every component that uses one of them, over every kind of edge and
transitively. Standard library only.

The direct list (decision: a-small-release-tests-little), in both selections: a file listed under [selection.direct],
and the release label when label_proof() shows that its literal is all that changed, runs repo and standards, the
suites that declare it an input (not for the label) or own it as a script, its direct readers and the suites its entry
names; it is never walked through the components that use it. Every other path is selected as above, and a mixed change
takes the union. explain() says, per suite, which paths chose it and by which rule.

The list proof (decision: a-longer-list-is-not-a-new-runner), in the narrow selection only: tests/run.py or the map,
when list_proof() shows that nothing but new entries of their test lists differs from the base, runs repo,
standards, tooling and the suites whose lists grew instead of everything. Every other path takes the union of its
choice under the base's map and under the new one, so a new entry never takes a suite away. The wide selection does
not use it.

Everything is chosen, and the result says why, when
  - a changed file matches a [run-everything] path (the runner, the staging, the manifests: a change there can alter any
    suite), or
  - a changed file belongs to no component (the map does not know it, so nothing can be ruled out).
A changed component that owns no suite (terminal, gnome-look and clipboard today) also runs the floor, FLOOR below: the
installer installs its files and repo checks the manifests, and nothing else tests it. The notes say so. Where the table
has no floor suite, such a component that no suite covers (nothing that uses it has tests either) is named in the
notes, and the selection runs nothing for it.

Used by tests/run.py --changed [BASE] [--wide] (with --dry-run it only prints the choice).
"""
import ast
import copy
from dataclasses import dataclass, field
import functools
import hashlib
import json
from pathlib import Path
import re
import subprocess
import sys
import tomllib

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import architecture  # noqa: E402

DEFAULT_BASE = 'origin/main'
VIEWS_BUILDER = 'docs/views/build.py'   # its INPUT_GROUPS: the files the deck is built from, read by tests/views
VIEWS_TEST = 'tests/views/test_views.py'
SHOWN_FILES = 6   # files named in one line of the report
DIRECT_GLOBS = ('docs/decisions/*.md',)   # the one glob the direct list may hold (decision: a-small-release-tests-little)
# The release label's line, in its canonical form: the literal and an optional comment, nothing else.
LABEL_LINE = re.compile(r"^LABEL = '(v\d+\.\d+\.\d+)'(  +#[^\n]*)?$", re.M)
RUNNER = 'tests/run.py'
LIST_FLOOR = 'tooling'   # beside the suites that always run, for a proved list: the runner's and selector's tests
# The suites that run for a component with no suite of its own, and what each is there for.
FLOOR = {'installer': 'the installer installs its files', 'repo': 'repo checks the manifests'}


class ChangedError(RuntimeError):
    """The changed files could not be listed; the message says why in plain words."""


@dataclass
class Selection:
    changed: list                                  # the files looked at
    suites: list                                   # the suites chosen, in the table's order
    everything: bool = False                       # every suite was chosen because of a note below
    why: dict = field(default_factory=dict)        # suite -> what put it there: ['menu (uses palette)']
    notes: list = field(default_factory=list)      # sentences that explain the choice, or the lack of one
    components: dict = field(default_factory=dict) # changed component -> its changed files
    triggers: dict = field(default_factory=dict)   # suite -> {'paths': [...], 'rules': [...]}: explain()
    forcing: list = field(default_factory=list)    # the run-everything paths among the changes
    proved: dict = field(default_factory=dict)     # path -> its proof (label_proof(), list_proof())
    base: dict = field(default_factory=dict)       # {'named': the base asked for, 'merge_base': the commit counted from}


def git(repo, *args):
    done = subprocess.run(['git', '-C', str(repo), *args], capture_output=True, text=True)
    if done.returncode:
        raise ChangedError((done.stderr.strip() or f'git {" ".join(args)} failed').splitlines()[0])
    return done.stdout


def changed_files(repo=architecture.REPO, base=DEFAULT_BASE):
    """(the commit the changes are counted from, the changed paths). A path counts when it differs from the merge
    base of base and HEAD: committed since then, staged or edited, deleted (and both names of a rename), or new and
    not ignored by git. Raises ChangedError when git cannot say (base is not a commit here, or the history shares no
    ancestor)."""
    git(repo, 'rev-parse', '--verify', '--quiet', f'{base}^{{commit}}')
    ancestor = git(repo, 'merge-base', base, 'HEAD').strip()
    tracked = git(repo, 'diff', '--name-only', '--no-renames', '-z', ancestor).split('\0')
    new = git(repo, 'ls-files', '--others', '--exclude-standard', '-z').split('\0')
    return ancestor, sorted({name for name in tracked + new if name})


def reach(arch, names):
    """{component: how the change reaches it}: the named components, then each that uses one already reached."""
    found = {name: 'changed' for name in names}
    pending = sorted(names)
    while pending:
        name = pending.pop(0)
        for other in arch.components.values():
            if name in other.uses and other.name not in found:
                found[other.name] = f'uses {name}'
                pending.append(other.name)
    return found


def suites_owned(arch, suites):
    """{suite: the components that own its scripts}. A script is a path under tests/; one the map does not know has
    no owner."""
    return {name: {owner for script in scripts for owner in arch.owners(f'tests/{script}')}
            for name, scripts in suites.items()}


def listed(files):
    more = f' and {len(files) - SHOWN_FILES} more' if len(files) > SHOWN_FILES else ''
    return ', '.join(files[:SHOWN_FILES]) + more


def reverse(changed, arch, suites):
    """The reverse-dependency Selection for a list of changed repository paths. suites: {name: [script paths
    relative to tests/]}."""
    files = sorted(set(changed))
    selection = Selection(changed=files, suites=[])
    owned = suites_owned(arch, suites)
    forcing = [path for path in files if any(architecture.matches(pattern, path) for pattern in arch.run_everything)]
    unmapped = [path for path in files if not arch.owners(path)]
    if forcing:
        selection.notes.append(f'every suite: {listed(forcing)} can change any suite (a run-everything path)')
    if unmapped:
        selection.notes.append(f'every suite: {listed(unmapped)} belongs to no component, so nothing can be ruled out')
    selection.forcing = forcing
    if forcing or unmapped:
        selection.everything = True
        selection.suites = list(suites)
        selection.why = {name: ['every suite'] for name in suites}
        return selection
    for path in files:
        for owner in arch.owners(path):
            selection.components.setdefault(owner, []).append(path)
    reached = reach(arch, set(selection.components))
    with_suites = set().union(*owned.values()) if owned else set()
    bare = [name for name in sorted(selection.components) if name not in with_suites]   # no suite of their own
    floor = [name for name in FLOOR if name in suites]
    for name in suites:
        reasons = [f'{owner} ({reached[owner]})' for owner in sorted(owned[name] & set(reached))]
        if name in floor:
            reasons += [f'{component} has no suite of its own: {FLOOR[name]}' for component in bare]
        if reasons:
            selection.suites.append(name)
            selection.why[name] = reasons
    for name in bare:
        if floor:
            selection.notes.append(f'{name} has no suite of its own ({listed(selection.components[name])}): '
                                   f'{" and ".join(floor)} run for it: {", ".join(FLOOR[suite] for suite in floor)}')
        elif not set(reach(arch, {name})) & with_suites:
            selection.notes.append(f'no suite covers {name} ({listed(selection.components[name])}): it has no tests '
                                   'that tests/run.py runs, and nothing that uses it has any')
    return selection


def report(selection, base=None):
    """The lines that say what was chosen and why."""
    where = f' since {base}' if base else ''
    lines = [f'Changed{where}: {len(selection.changed)} file(s)'
             + (f' in {len(selection.components)} component(s): {", ".join(sorted(selection.components))}'
                if selection.components else '')]
    lines += [f'  {note}' for note in selection.notes]
    if selection.everything:
        lines.append(f'Chosen: every suite ({len(selection.suites)}): {", ".join(selection.suites)}')
    elif selection.suites:
        width = max(map(len, selection.suites))
        lines.append(f'Chosen: {len(selection.suites)} suite(s)')
        lines += [f'  {name:<{width}}  {"; ".join(selection.why[name])}' for name in selection.suites]
    else:
        lines.append('Chosen: no suite')
    return lines


# --- readers, inputs, and the two selections ---------------------------------------------------------------------------
def views_inventory(repo=architecture.REPO):
    """The globs of the files the views deck is built from (INPUT_GROUPS in docs/views/build.py, read without running
    it); [] when the builder is missing or holds no such table."""
    try:
        tree = ast.parse((Path(repo) / VIEWS_BUILDER).read_text())
    except (OSError, SyntaxError):
        return []
    for node in tree.body:
        if isinstance(node, ast.Assign) and any(getattr(t, 'id', None) == 'INPUT_GROUPS' for t in node.targets):
            groups = ast.literal_eval(node.value)
            return sorted({glob for globs in groups.values() for glob in globs})
    return []


def readers(arch, repo=architecture.REPO):
    """{glob: [test files]}: the map's direct readers plus the views deck's inventory."""
    found = {glob: list(tests) for glob, tests in arch.readers.items()}
    if arch.inputs or arch.readers:   # a map that declares a selection also has the deck's inventory
        for glob in views_inventory(repo):
            found.setdefault(glob, [])
            if VIEWS_TEST not in found[glob]:
                found[glob].append(VIEWS_TEST)
    return found


def suite_of_script(suites):
    return {f'tests/{script}': name for name, scripts in suites.items() for script in scripts}


def _add(selection, suite, reason):
    reasons = selection.why.setdefault(suite, [])
    if reason not in reasons:
        reasons.append(reason)


def _ordered(selection, suites):
    selection.suites = [name for name in suites if name in selection.why]
    return selection


def _merge(into, other):
    for name in other.suites:
        for reason in other.why.get(name, []):
            _add(into, name, reason)
    into.notes += [note for note in other.notes if note not in into.notes]
    for name, files in other.components.items():
        into.components.setdefault(name, [])
        into.components[name] += [f for f in files if f not in into.components[name]]
    into.everything = into.everything or other.everything


def direct(changed, arch, suites, repo=architecture.REPO):
    """{suite: reasons} of the readers of the changed files ([selection.readers] and the deck's inventory)."""
    scripts, found = suite_of_script(suites), {}
    for glob, tests in readers(arch, repo).items():
        for path in changed:
            if architecture.matches(glob, path):
                for test in tests:
                    if test in scripts:
                        found.setdefault(scripts[test], []).append(f'{test} reads {path}')
    return found


def _wide_core(changed, arch, suites, repo):
    """The reverse-dependency selection, plus the contract and agreement tests of the changed components and the
    direct readers."""
    selection = reverse(changed, arch, suites)
    if selection.everything:
        return selection
    scripts, touched = suite_of_script(suites), set(selection.components)
    for component in arch.components.values():
        for kind, tests in (('contract', component.contracts), ('agreement', component.agreements)):
            for other, test in tests.items():
                if (component.name in touched or other in touched) and test in scripts:
                    _add(selection, scripts[test], f'{test} ({kind} of {component.name} with {other})')
    for suite, reasons in direct(selection.changed, arch, suites, repo).items():
        for reason in reasons:
            _add(selection, suite, reason)
    return _ordered(selection, suites)


def _narrow(changed, arch, suites, repo=architecture.REPO):
    """The ordinary narrow Selection (see the module notes)."""
    files = sorted(set(changed))
    forcing = [path for path in files if any(architecture.matches(pattern, path) for pattern in arch.run_everything)]
    if forcing or not files:
        return reverse(files, arch, suites)
    selection = Selection(changed=files, suites=[])
    scripts, unmatched = suite_of_script(suites), []
    reading = direct(files, arch, suites, repo)
    always = [name for name in arch.always if name in suites]
    for path in files:
        hits = {}
        for name, globs in arch.inputs.items():
            if name in suites and name not in always and any(architecture.matches(glob, path) for glob in globs):
                hits.setdefault(name, f'{path} is one of its inputs')
        if path in scripts:
            hits.setdefault(scripts[path], f'its own script {path} changed')
        for name, reasons in reading.items():
            for reason in reasons:
                if reason.endswith(f' reads {path}'):
                    hits.setdefault(name, reason)
        matched_always = [name for name in always if any(architecture.matches(glob, path)
                                                          for glob in arch.inputs.get(name, []))]
        if not hits and not matched_always:
            unmatched.append(path)
        for name, reason in hits.items():
            _add(selection, name, reason)
        for name in matched_always:
            _add(selection, name, f'{path} is one of its inputs')
        for owner in arch.owners(path):
            selection.components.setdefault(owner, []).append(path)
    for name in always:
        _add(selection, name, 'it always runs')
    if unmatched:
        selection.notes.append(f'the wide set: {listed(unmatched)} matches no suite\'s inputs')
        _merge(selection, _wide_core(unmatched, arch, suites, repo))
    return _ordered(selection, suites)


def _wide(changed, arch, suites, repo=architecture.REPO):
    """The ordinary wide Selection: the reverse-dependency selection, the contract and agreement tests of the changed
    components, the direct readers, and everything narrow selects."""
    selection = _wide_core(changed, arch, suites, repo)
    if selection.everything:
        return selection
    _merge(selection, _narrow(changed, arch, suites, repo))
    selection.notes = [note for note in selection.notes if not note.startswith('the wide set:')]
    return _ordered(selection, suites)


# --- the direct list and the proved label (decision: a-small-release-tests-little) -----------------------------------
def direct_problems(arch, suites, files, exists):
    """Everything wrong with [selection.direct] and [selection.label]; empty when both are sound. files: every
    repository file; exists: whether a repository path is a file."""
    found = []
    for path, added in arch.direct.items():
        where = f'direct list: {path}'
        if any(ch in path for ch in '*?['):
            if path not in DIRECT_GLOBS:
                found.append(f'{where}: a glob; the list holds exact paths (and only {", ".join(DIRECT_GLOBS)})')
            elif not any(architecture.matches(path, name) for name in files):
                found.append(f'{where}: matches no file')
        elif not exists(path):
            found.append(f'{where}: does not exist')
        elif not arch.owners(path):
            found.append(f'{where}: belongs to no component')
        if any(architecture.matches(pattern, path) for pattern in arch.run_everything):
            found.append(f'{where}: a run-everything path cannot be on the direct list')
        if not isinstance(added, list) or any(name not in suites for name in added):
            found.append(f'{where}: names a suite that is not registered ({added})')
    if arch.label:
        path, added = arch.label.get('path', ''), arch.label.get('suites')
        if not path or not exists(path):
            found.append(f'label: {path or "(no path)"} does not exist')
        if path in arch.direct:
            found.append(f'label: {path} is on the direct list as well')
        if not isinstance(added, list) or any(name not in suites for name in added):
            found.append(f'label: names a suite that is not registered ({added})')
    return found


def _entry(arch, suites, path, proved):
    """(the rule, the suites a direct-list path adds), or None when the path takes the ordinary selection: it is not
    on the list, its label is not proved, or its entry names a suite that is not registered."""
    if arch.label and path == arch.label.get('path'):
        added = arch.label.get('suites')
        if path in proved and isinstance(added, list) and all(name in suites for name in added):
            return 'proved label', list(added)
        return None
    for pattern, added in arch.direct.items():
        exact = pattern == path
        if exact or (pattern in DIRECT_GLOBS and architecture.matches(pattern, path)):
            if isinstance(added, list) and all(name in suites for name in added):
                return 'direct', list(added)
            return None
    return None


def _direct_floor(path, arch, suites, repo, rule='direct'):
    """{suite: reason}: what reads a direct-list path in any selection: repo and standards, the suites that declare it
    an input, its own suite if it is a registered script, and its direct readers. A proved label skips the inputs:
    the relay's broad globs declare the whole library, and a changed literal is read only by its readers."""
    found = {name: 'it always runs' for name in arch.always if name in suites}
    for name, globs in arch.inputs.items() if rule == 'direct' else ():
        if name in suites and any(architecture.matches(glob, path) for glob in globs):
            found[name] = f'{path} is one of its inputs'
    scripts = suite_of_script(suites)
    if path in scripts:
        found[scripts[path]] = f'its own script {path} changed'
    for name, reasons in direct([path], arch, suites, repo).items():
        found.setdefault(name, reasons[0])
    return found


def _split(files, arch, suites, proved, repo=architecture.REPO):
    """({path: (rule, suites added)} for the direct-list paths, [the ordinary paths]); None when a run-everything path
    or a file no component owns is among the changes: those are checked first and choose every suite."""
    if any(any(architecture.matches(pattern, path) for pattern in arch.run_everything) for path in files):
        return None
    if any(not arch.owners(path) for path in files):
        return None
    listed_paths = {}
    for path in files:
        entry = _entry(arch, suites, path, proved)
        # A path on the list that nothing would run for (a table without repo and standards) is not shown safe: it
        # takes the ordinary selection.
        if entry and (entry[1] or _direct_floor(path, arch, suites, repo, entry[0])):
            listed_paths[path] = entry
    return listed_paths, [path for path in files if path not in listed_paths]


def _with_direct(files, ordinary_selection, listed_paths, arch, suites, repo):
    selection = ordinary_selection
    for path, (rule, added) in listed_paths.items():
        for name, reason in _direct_floor(path, arch, suites, repo, rule).items():
            _add(selection, name, reason)
        for name in added:
            _add(selection, name, f'{path} is on the direct list' if rule == 'direct'
                 else f'{path}: only its release label changed, proved against the base')
        for owner in arch.owners(path):
            selection.components.setdefault(owner, [])
            if path not in selection.components[owner]:
                selection.components[owner].append(path)
    selection.changed = files
    return _ordered(selection, suites)


def _choose(ordinary, changed, arch, suites, repo, proved, lists=False):
    """The Selection of the changed files. With lists (the narrow selection), a path whose list proof is in proved is not
    walked as the runner or the map: it chooses what grew, and a proved map makes every other path take both maps."""
    files = sorted(set(changed))
    grown = {path: proof for path, proof in dict(proved).items() if 'grown' in proof} if lists else {}
    if not grown:
        return _plain(ordinary, files, arch, suites, repo, proved)
    rest = [path for path in files if path not in grown]
    selection = _plain(ordinary, rest, arch, suites, repo, proved) if rest else Selection(changed=[], suites=[])
    table = grown.get(architecture.MANIFEST)
    if table and rest:
        old, there = _at_base(str(repo), table['base'], table['base_blob'])
        before = [path for path in rest if path in there or old.owners(path)]   # a new file has no old choice
        if before:
            other = _plain(ordinary, before, old, suites, repo, proved)
            _merge(selection, other)
            selection.forcing += [path for path in other.forcing if path not in selection.forcing]
    for path in (path for path in files if path in grown):
        for name, reason in _direct_floor(path, arch, suites, repo).items():
            _add(selection, name, reason)
        if LIST_FLOOR in suites:
            _add(selection, LIST_FLOOR, f"{path}: only its lists grew; the runner's and the selector's tests")
        for name, what in grown[path]['grown'].items():
            if name in suites:
                _add(selection, name, f'{path}: its list grew ({"; ".join(what)})')
        for owner in arch.owners(path):
            selection.components.setdefault(owner, []).append(path)
        selection.notes.append(f'{path}: only its test lists grew, proved against the base')
    selection.changed = files
    return _ordered(selection, suites)


def _plain(ordinary, files, arch, suites, repo, proved):
    """The Selection without the list proof: the direct list and the proved label beside the ordinary selection."""
    parts = _split(files, arch, suites, proved, repo) if files else None
    if parts is None:
        return ordinary(files, arch, suites, repo)
    listed_paths, rest = parts
    selection = ordinary(rest, arch, suites, repo) if rest else Selection(changed=[], suites=[])
    return _with_direct(files, selection, listed_paths, arch, suites, repo)


def narrow(changed, arch, suites, repo=architecture.REPO, proved=()):
    """The narrow Selection (see the module notes). A direct-list path, or the label file when proved (a path in
    proved), runs what reads it and the suites its entry adds; the other paths take the ordinary narrow selection."""
    return _choose(_narrow, changed, arch, suites, repo, proved, lists=True)


def wide(changed, arch, suites, repo=architecture.REPO, proved=()):
    """The wide Selection: for the ordinary paths the reverse-dependency selection, the contract and agreement tests
    of the changed components, the direct readers, and everything narrow selects; a direct-list path is never walked
    through the components that use it, and adds what reads it and the suites its entry names."""
    return _choose(_wide, changed, arch, suites, repo, proved)


select = wide   # the release run's selection; tests/run.py --changed without --wide uses narrow()


def raw(changed, arch, suites, repo=architecture.REPO):
    """The suites the declared inputs, the direct readers and the changed scripts alone would choose, with no forced
    path, no suite that always runs and no fallback: recorded beside a wide run, never acted on (shadow)."""
    files, scripts = sorted(set(changed)), suite_of_script(suites)
    found = set(direct(files, arch, suites, repo))
    for path in files:
        found |= {name for name, globs in arch.inputs.items()
                  if name in suites and any(architecture.matches(glob, path) for glob in globs)}
        if path in scripts:
            found.add(scripts[path])
    return [name for name in suites if name in found]


def explain(selection, arch, suites, repo=architecture.REPO, proved=(), wide_mode=False):
    """{suite: {'paths': the changed paths that put it there, 'rules': how}} for the report. A path triggers a suite
    when the selection of that path alone holds it (both selections are unions over paths). Rules: 'forced' (a
    run-everything path or a file no component owns), 'always' (repo and standards), 'direct', 'proved label',
    'proved lists', 'normal'."""
    choose, found = wide if wide_mode else narrow, {}
    if selection.everything:
        cause = selection.forcing or [path for path in selection.changed if not arch.owners(path)]
        return {name: {'paths': list(cause), 'rules': ['forced']} for name in selection.suites}
    for path in selection.changed:
        alone = choose([path], arch, suites, repo, proved)
        parts = _split([path], arch, suites, proved, repo)
        entry = parts[0].get(path) if parts else None
        if not wide_mode and 'grown' in dict(proved).get(path, {}):
            entry = ('proved lists', [])
        for name in alone.suites:
            slot = found.setdefault(name, {'paths': [], 'rules': []})
            rule = ('always' if name in arch.always and alone.why.get(name) == ['it always runs']
                    else entry[0] if entry else 'normal')
            slot['paths'].append(path)
            if rule not in slot['rules']:
                slot['rules'].append(rule)
    return {name: found[name] for name in selection.suites if name in found}


def _old_and_new(repo, ancestor, path):
    """(the base's mode, its blob, the base's bytes, the tested bytes) of a file that is a regular file in both, with
    the same mode; None otherwise: a missing base, a new or deleted file, a link or a mode change proves nothing."""
    try:
        listed = git(repo, 'ls-tree', ancestor, '--', path).split()
    except ChangedError:
        return None
    if len(listed) < 4 or listed[0] not in ('100644', '100755') or listed[1] != 'blob':
        return None
    working = Path(repo) / path
    if working.is_symlink() or not working.is_file() or bool(working.stat().st_mode & 0o111) != (listed[0] == '100755'):
        return None
    try:
        before = subprocess.run(['git', '-C', str(repo), 'cat-file', 'blob', listed[2]], capture_output=True,
                                check=True).stdout
        return listed[0], listed[2], before, working.read_bytes()
    except (OSError, subprocess.CalledProcessError):
        return None


def label_proof(repo, ancestor, path):
    """The proof that the release label is all that changed in path since ancestor, as a dict for the report, or None.
    Proof: a regular file in both, with the same mode; one canonical LABEL line (LABEL_LINE) in each, with no other
    assignment to LABEL; and the texts byte-identical once the base's literal is replaced by the new one. A missing
    base, a deletion, a symlink, a mode change, a comment, a duplicate or a stray expression leaves it unproved."""
    both = _old_and_new(repo, ancestor, path)
    if not both or both[0] != '100644':
        return None
    _, blob, before, after = both
    try:
        old_text, new_text = before.decode(), after.decode()
    except UnicodeDecodeError:
        return None
    found = []
    for text in (old_text, new_text):
        lines = LABEL_LINE.findall(text)
        assigned = re.findall(r'(?m)^\s*LABEL\s*[:+\-*/|&]?=|\bLABEL\s*:=|\bglobal\s+LABEL\b', text)
        if len(lines) != 1 or len(assigned) != 1:
            return None
        found.append(lines[0])
    (old, old_comment), (new, new_comment) = found
    if old == new or old_comment != new_comment:
        return None
    if old_text.replace(f"LABEL = '{old}'", f"LABEL = '{new}'", 1) != new_text:
        return None
    return {'path': path, 'from': old, 'to': new, 'base_blob': blob,
            'tested_sha256': hashlib.sha256(after).hexdigest()}


# --- the list proof (decision: a-longer-list-is-not-a-new-runner) ------------------------------------------------------
def _added(old, new):
    """What new holds beyond old, when new is old with entries added: strings, none twice, the old ones in their old
    order; None otherwise."""
    if not isinstance(old, list) or not isinstance(new, list) or not all(isinstance(x, str) for x in old + new):
        return None
    had = set(old)
    if len(set(new)) != len(new) or [x for x in new if x in had] != old:
        return None
    return [x for x in new if x not in had]


def _suites_table(source):
    """(the runner's code with the value of SUITES taken out, {suite: [scripts]}) when SUITES is one plain assignment of
    a literal table of lists, bound nowhere else; None otherwise."""
    tree = ast.parse(source)
    assigned = [node for node in tree.body if isinstance(node, ast.Assign)
                and any(isinstance(target, ast.Name) and target.id == 'SUITES' for target in node.targets)]
    bound = [node for node in ast.walk(tree)
             if isinstance(node, ast.Name) and node.id == 'SUITES' and not isinstance(node.ctx, ast.Load)]
    if len(assigned) != 1 or len(assigned[0].targets) != 1 or len(bound) != 1:
        return None
    value, table = assigned[0].value, {}
    if not isinstance(value, ast.Dict):
        return None
    for key, listed in zip(value.keys, value.values):
        if not isinstance(key, ast.Constant) or not isinstance(key.value, str) or key.value in table:
            return None
        if not isinstance(listed, ast.List) or not all(isinstance(item, ast.Constant) and isinstance(item.value, str)
                                                       for item in listed.elts):
            return None
        table[key.value] = [item.value for item in listed.elts]
    assigned[0].value = ast.Constant(None)
    return ast.dump(tree), table


def _runner_growth(before, after):
    """{suite: [new scripts]} when the runner differs from the base only by new script names in suites it had; None
    otherwise. The first two lines, where an interpreter or an encoding is named, must be the same."""
    old, new = _suites_table(before), _suites_table(after)
    if old is None or new is None or old[0] != new[0] or list(old[1]) != list(new[1]):
        return None
    if before.split('\n', 2)[:2] != after.split('\n', 2)[:2]:
        return None
    scripts = [script for listed in new[1].values() for script in listed]
    if len(set(scripts)) != len(scripts):
        return None
    grown = {}
    for suite, listed in new[1].items():
        added = _added(old[1][suite], listed)
        if added is None:
            return None
        if added:
            grown[suite] = added
    return grown


def _map_growth(before, after, suites):
    """{suite: [what grew]} when the map differs from the base only by new entries in components' tests, in
    [selection.inputs] and in [selection.readers]; None otherwise. suites: the runner's table as tested."""
    old, new = tomllib.loads(before), tomllib.loads(after)

    def rest(table):
        kept = copy.deepcopy(table)
        for body in kept.get('component', {}).values():
            body.pop('tests', None)
        for section in ('inputs', 'readers'):
            kept.get('selection', {}).pop(section, None)
        return json.dumps(kept, sort_keys=True, default=repr)

    if rest(old) != rest(new):
        return None
    scripts, grown = suite_of_script(suites), {}
    for name, body in new.get('component', {}).items():
        added = _added(old['component'][name].get('tests', []), body.get('tests', []))
        if added is None:
            return None
        for glob in added:
            for script, suite in scripts.items():
                if architecture.matches(glob, script):
                    grown.setdefault(suite, []).append(f'component {name} has the test {script}')
    for section in ('inputs', 'readers'):
        was, now = (table.get('selection', {}).get(section, {}) for table in (old, new))
        if not set(was) <= set(now):
            return None
        for key, listed in now.items():
            added = _added(was.get(key, []), listed)
            if added is None or (section == 'inputs' and key not in suites):
                return None
            if section == 'inputs':
                if added:
                    grown.setdefault(key, []).append(f'new input {", ".join(added)}')
                continue
            for test in added:
                if test not in scripts:
                    return None
                grown.setdefault(scripts[test], []).append(f'{test} reads {key}')
    return grown


def list_proof(repo, ancestor, path, suites):
    """The proof that only test lists grew in the runner or the map since ancestor, as a dict for the report, or None.
    A file that cannot be parsed, or anything else that differs, leaves it unproved."""
    if path not in (RUNNER, architecture.MANIFEST):
        return None
    both = _old_and_new(repo, ancestor, path)
    if not both:
        return None
    _, blob, before, after = both
    try:
        texts = before.decode(), after.decode()
        grown = _runner_growth(*texts) if path == RUNNER else _map_growth(*texts, suites)
    except (SyntaxError, ValueError, KeyError, TypeError, AttributeError):
        return None
    if not grown:
        return None
    return {'path': path, 'grown': grown, 'base': ancestor, 'base_blob': blob,
            'tested_sha256': hashlib.sha256(after).hexdigest()}


@functools.lru_cache(maxsize=4)
def _at_base(repo, ancestor, blob):
    """(the map as it was at ancestor, the files that were there)."""
    there = frozenset(git(repo, 'ls-tree', '-r', '--name-only', '-z', ancestor).split('\0'))
    return architecture.parse(git(repo, 'cat-file', 'blob', blob)), there


def proofs(repo, ancestor, files, arch, suites=None):
    """{path: proof} for what the diff against ancestor proves: the release label file (label_proof()) and, with the
    runner's suites, the runner and the map (list_proof())."""
    found = {}
    label = (arch.label or {}).get('path')
    if label and label in files:
        found[label] = label_proof(repo, ancestor, label)
    for path in (RUNNER, architecture.MANIFEST) if suites else ():
        if path in files:
            found[path] = list_proof(repo, ancestor, path, suites)
    return {path: proof for path, proof in found.items() if proof}
