"""Choose the test suites a change needs (tests/run.py --changed): the files changed since a base commit, the code
components that own them (manifests/architecture.toml), those components' suites, and the suites of every component that
uses one of them, over every kind of edge and transitively. Standard library only.

Everything is chosen, and the result says why, when
  - a changed file matches a [run-everything] path (the runner, the staging, the manifests: a change there can alter any
    suite), or
  - a changed file belongs to no component (the map does not know it, so nothing can be ruled out).
A changed component that owns no suite (terminal, gnome-look and clipboard today) also runs the floor, FLOOR below: the
installer installs its files and repo checks the manifests, and nothing else tests it. The notes say so. Where the table
has no floor suite, such a component that no suite covers (nothing that uses it has tests either) is named in the
notes, and the selection runs nothing for it.

Used by tests/run.py --changed [BASE] (with --dry-run it only prints the choice).
"""
from dataclasses import dataclass, field
from pathlib import Path
import subprocess
import sys

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import architecture  # noqa: E402

DEFAULT_BASE = 'origin/main'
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


def select(changed, arch, suites):
    """The Selection for a list of changed repository paths. suites: {name: [script paths relative to tests/]}."""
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
