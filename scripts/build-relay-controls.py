#!/usr/bin/env python3
"""Render the public relay reference files from the relay's own code into templates/memory/relay-controls/, where they
sit beside the rest of what ~/ai-memory gets (templates/memory/ mirrors the installed memory).

  scripts/build-relay-controls.py              rewrite the checked-in files
  scripts/build-relay-controls.py --check      exit 1 when a checked-in file differs, is missing or is extra
  scripts/build-relay-controls.py --out DIR    render into another, empty or absent folder

What it renders (installed under ~/ai-memory/relay-controls/):
  v3/four/README.md, v3/four/<role>/*.md
                                      the four-agent relay, version 3: controls.files() of payload/agents/v3/controls.py,
                                      byte for byte the files that relay writes for itself, in the same layout (the
                                      README beside the role folders it names)
  v3/README.md                        a short index of version 3, with paths relative to it
  legacy/pair/<role>/1-brief.md       the two-agent relay's brief: setup_text() of payload/agents/bin/agent-pair with
                                       sample values, labelled legacy

Both programs are loaded from this checkout, never from an installed copy. Nothing is written outside the output
folder: the relay's own writer (controls.write) is never called, and no bytecode cache is left beside the sources.
A file the render no longer produces is reported, never deleted.
"""
import argparse
import ast
import contextlib
import importlib.machinery
import importlib.util
import os
from pathlib import Path
import sys

REPO = Path(__file__).resolve().parent.parent
OUT = REPO / 'templates/memory/relay-controls'
CONTROLS = REPO / 'payload/agents/v3/controls.py'
PAIR = REPO / 'payload/agents/bin/agent-pair'
LIB = REPO / 'payload/agents/lib'
PALETTE = REPO / 'payload/workspace/palette.py'

# Sample values for what differs from relay to relay. Portable forms only: the rendered files are public, so they
# never carry the home folder of the machine that built them.
SAMPLE_FOLDER = '~/projects/example-project'
SAMPLE_STATUS = '~/.local/bin/agent-pair status'
SAMPLE_LABELS = {'orchestrator': ('claude', 'Claude · Agent 1'), 'coder': ('codex', 'Codex · Agent 2')}
SAMPLE_TOKEN = '<relay id>'
SAMPLE_TASK = '<the task>'
PAIR_STAMP = ("Two-agent relay (pair), legacy brief · rendered from agent-pair's setup_text() by "
              'scripts/build-relay-controls.py · do not edit by hand')
INDEX_STAMP = 'Relay, version 3 · index rendered from v3/controls.py by scripts/build-relay-controls.py · do not edit by hand'


def v3_index(controls):
    """v3/README.md: where the version 3 files are, every path relative to this file."""
    rows = [f'| {role.title()} | `four/{role}/` |' for role in controls.AGENT]
    return '\n'.join([
        '# Relay controls, version 3', '', INDEX_STAMP, '',
        "The four-agent relay's reference files for version 3 are in `four/`. Its own README, `four/README.md`, says "
        'what each file holds. Each role has a folder of its own, and an agent opens only its own:', '',
        '| Role | Folder |', '|---|---|', *rows, '',
        'The two-agent relay has no reference folder of its own: its brief, word for word, is in `../legacy/pair/`.',
    ]) + '\n'


@contextlib.contextmanager
def environment(**values):
    """os.environ with values set, restored afterwards."""
    old = {name: os.environ.get(name) for name in values}
    os.environ.update(values)
    try:
        yield
    finally:
        for name, value in old.items():
            if value is None:
                os.environ.pop(name, None)
            else:
                os.environ[name] = value


def load(name, path):
    """A module from a source file (agent-pair has no .py suffix), without writing a bytecode cache beside it."""
    loader = importlib.machinery.SourceFileLoader(name, str(path))
    module = importlib.util.module_from_spec(importlib.util.spec_from_loader(name, loader))
    before = sys.dont_write_bytecode
    sys.dont_write_bytecode = True
    try:
        loader.exec_module(module)
    finally:
        sys.dont_write_bytecode = before
    return module


def load_controls(path=CONTROLS):
    return load('workbench_build_v3_controls', path)


class Relay:
    """agent-pair's names over the program and its package's modules: a name is read from the module that defines it,
    and set there (STATUS_COMMAND is read by the brief in its own module)."""

    def __init__(self, modules):
        owners = {}
        for module in modules:
            for node in ast.parse(Path(module.__file__).read_text()).body:
                targets = [node.name] if isinstance(node, (ast.FunctionDef, ast.ClassDef)) else [
                    n.id for t in getattr(node, 'targets', []) for n in ast.walk(t) if isinstance(n, ast.Name)]
                for name in targets:
                    owners.setdefault(name, module)
        object.__setattr__(self, '_owners', owners)

    def __getattr__(self, name):
        try:
            return getattr(self._owners[name], name)
        except KeyError:
            raise AttributeError(name) from None

    def __setattr__(self, name, value):
        setattr(self._owners[name], name, value)


def load_pair(path=PAIR):
    """agent-pair and its relay package, both from this checkout (payload/agents/lib/wb_relay, never an installed
    copy: the package is imported from here first, so the program's own bootstrap finds it loaded), reading the palette
    from this checkout."""
    for name in [name for name in sys.modules if name.split('.')[0] == 'wb_relay']:
        del sys.modules[name]
    before = sys.dont_write_bytecode
    with environment(WORKSPACE_PALETTE=str(PALETTE), AGENT_PAIR_V3=str(Path(CONTROLS).parent)):
        sys.path.insert(0, str(LIB))
        sys.dont_write_bytecode = True      # no bytecode cache beside the checkout's sources
        try:
            importlib.import_module('wb_relay')
            program = load('workbench_build_agent_pair', path)
        finally:
            sys.path.remove(str(LIB))
            sys.dont_write_bytecode = before
    package = [module for name, module in sorted(sys.modules.items()) if name.split('.')[0] == 'wb_relay']
    if any(not Path(module.__file__).resolve().is_relative_to(LIB) for module in package):
        raise SystemExit('the relay package was not loaded from this checkout')
    return Relay([program, *package])


def sample_config(pair):
    roles = {role: {'agent': agent, 'label': label, 'token': f'{SAMPLE_TOKEN}:{role}'}
             for role, (agent, label) in SAMPLE_LABELS.items()}
    return {'shape': 'pair', 'order': list(pair.ROLES), 'folder': SAMPLE_FOLDER, 'roles': roles}


def fence(text):
    """A code fence longer than any run of backticks in text."""
    longest, run = 0, 0
    for char in text:
        run = run + 1 if char == '`' else 0
        longest = max(longest, run)
    return '`' * max(3, longest + 1)


def fenced(text):
    mark = fence(text)
    return f'{mark}text\n{text}\n{mark}'


def pair_brief(pair, role):
    """The legacy pair brief for one role: setup_text() as typed, and the endings it can have."""
    config = sample_config(pair)
    pair.STATUS_COMMAND = SAMPLE_STATUS     # the relay writes the full path of its own program here
    joined = pair.setup_text(config, role)
    partner = config['roles'][pair.PairPolicy.partner(role)]['label']
    endings = [('When the agent joins (as above)', pair.SETUP_END[role].strip())]
    if role == 'orchestrator':
        endings.append(('When the human gave the task while pairing',
                        pair.SETUP_END['orchestrator-task'].format(task=SAMPLE_TASK).strip()))
    endings.append(("After the agent's conversation was compacted, when the relay types the brief again",
                    pair.SETUP_AGAIN[role].strip()))
    lines = [f"# {role.title()}: the two-agent relay's brief (legacy)", '', PAIR_STAMP, '',
             f'This is the brief the two-agent relay gives the {role} today, word for word. The pair has no reference '
             'folder of its own: this brief is everything it is told about the relay. Newer relay versions keep their '
             'reference files in folders of their own beside this one.', '',
             'Sample values stand where the text differs from relay to relay: the folder '
             f'(`{SAMPLE_FOLDER}`), the partner (`{partner}`) and the relay\'s setup token (`{SAMPLE_TOKEN}`). Where '
             'this shows `~/.local/bin/agent-pair`, the relay writes the full path of its own program. A pair with an '
             'OpenCode agent adds a paragraph about its sandbox, not shown here.', '',
             '## What the relay types into a running agent\'s chat', '',
             fenced(joined), '',
             'An agent the relay starts itself gets the same brief, from "A relay connects you" down to its last rule, '
             'as its system prompt.', '',
             '## How the brief ends', '']
    for title, text in endings:
        lines += [f'{title}:', '', fenced(text), '']
    return '\n'.join(lines).rstrip('\n') + '\n'


def render(controls_path=CONTROLS, pair_path=PAIR):
    """{path relative to the output folder: text} of every reference file."""
    controls = load_controls(controls_path)
    out = {}
    for name, text in controls.files().items():
        out[f'v3/four/{name}'] = text      # the README too: its folder names are relative to the role folders
    out['v3/README.md'] = v3_index(controls)
    pair = load_pair(pair_path)
    for role in pair.ROLES:
        out[f'legacy/pair/{role}/1-brief.md'] = pair_brief(pair, role)
    return dict(sorted(out.items()))


def existing(folder):
    folder = Path(folder)
    if not folder.exists():
        return {}
    return {str(p.relative_to(folder)): p for p in sorted(folder.rglob('*')) if p.is_file() or p.is_symlink()}


def differences(folder, wanted):
    """(missing, changed, extra) relative paths of folder against the wanted files."""
    have = existing(folder)
    missing = [name for name in wanted if name not in have]
    changed = [name for name in wanted if name in have and (have[name].is_symlink() or have[name].read_text() != wanted[name])]
    extra = [name for name in have if name not in wanted]
    return missing, changed, extra


def write(folder, wanted):
    """Write the files that differ; returns the relative paths written."""
    written = []
    for name, text in wanted.items():
        path = Path(folder) / name
        if path.is_symlink():
            raise SystemExit(f'{path} is a symlink; remove it by hand first.')
        if not path.exists() or path.read_text() != text:
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(text)
            written.append(name)
    return written


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument('--check', action='store_true', help='compare only; exit 1 on any difference')
    parser.add_argument('--out', type=Path, default=OUT, help='output folder (default: templates/memory/relay-controls)')
    args = parser.parse_args()
    wanted = render()
    missing, changed, extra = differences(args.out, wanted)
    if args.check:
        for label, names in (('missing', missing), ('differs', changed), ('extra', extra)):
            for name in names:
                print(f'{label}: {name}')
        print(f'{len(wanted)} files: ' + ('up to date' if not (missing or changed or extra) else 'run scripts/build-relay-controls.py'))
        return 1 if missing or changed or extra else 0
    written = write(args.out, wanted)
    print(f'{len(wanted)} files, {len(written)} written into {args.out}')
    for name in extra:
        print(f'extra (not rendered any more; remove it by hand if it should go): {name}')
    return 1 if extra else 0


if __name__ == '__main__':
    sys.exit(main())
