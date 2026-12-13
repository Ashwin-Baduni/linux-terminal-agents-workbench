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
from dataclasses import dataclass, field
from pathlib import Path
import subprocess
import sys

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import architecture  # noqa: E402

DEFAULT_BASE = 'origin/main'
VIEWS_BUILDER = 'docs/views/build.py'   # its INPUT_GROUPS: the files the deck is built from, read by tests/views
VIEWS_TEST = 'tests/views/test_views.py'
SHOWN_FILES = 6   # files named in one line of the report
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


def narrow(changed, arch, suites, repo=architecture.REPO):
    """The narrow Selection (see the module notes)."""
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


def wide(changed, arch, suites, repo=architecture.REPO):
    """The wide Selection: the reverse-dependency selection, the contract and agreement tests of the changed
    components, the direct readers, and everything narrow selects."""
    selection = _wide_core(changed, arch, suites, repo)
    if selection.everything:
        return selection
    _merge(selection, narrow(changed, arch, suites, repo))
    selection.notes = [note for note in selection.notes if not note.startswith('the wide set:')]
    return _ordered(selection, suites)


select = wide   # the release run's selection; tests/run.py --changed without --wide uses narrow()
