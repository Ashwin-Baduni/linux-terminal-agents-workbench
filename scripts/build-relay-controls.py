#!/usr/bin/env python3
"""Render the public relay reference files from the relay's own code into templates/memory/relay-controls/, where they
sit beside the rest of what ~/ai-memory gets (templates/memory/ mirrors the installed memory).

  scripts/build-relay-controls.py              rewrite the checked-in files
  scripts/build-relay-controls.py --check      exit 1 when a checked-in file differs, is missing or is extra
  scripts/build-relay-controls.py --out DIR    render into another, empty or absent folder

What it renders (installed under ~/ai-memory/relay-controls/):
  v4/README.md                        a short index of the folders, with paths relative to it
  v4/<shape>/README.md, v4/<shape>/<role>/*.md
                                      the relay protocol, version 4, for every shape (pair, three, four): controls.files(topology)
                                      of wb_relay.protocol, byte for byte the files a session shows its members

Everything is loaded from this checkout, never from an installed copy. Nothing is written outside the output
folder: the relay's own writer (controls.write) is never called, and no bytecode cache is left beside the sources.
A file the render no longer produces is reported, never deleted.

render_session(shape, dest) is the same version 4 render for one session: the public files of one shape, written
read-only into a folder of that session, before any member starts (the OpenCode sandbox shows that folder, read-only,
at the path the member's brief names; see payload/opencode/bin/opencode-sandbox).
"""
import argparse
import importlib
import importlib.util
from pathlib import Path
import sys

REPO = Path(__file__).resolve().parent.parent
OUT = REPO / 'templates/memory/relay-controls'
LIB = REPO / 'payload/agents/lib'
# The shapes version 4 serves. The protocol also knows a synthetic topology for its own tests; it has no reference files.
V4_SHAPES = ('pair', 'three', 'four')

V4_INDEX_STAMP = ('Relay, version 4 · index rendered from protocol/controls.py by scripts/build-relay-controls.py · '
                  'do not edit by hand')


def v4_index(protocol, topology):
    """v4/README.md: where the version 4 files are, every path relative to this file."""
    rows = [f'| The {topology.get(shape).count_word}-agent relay | `{shape}/` | {", ".join(topology.get(shape).order)} |'
            for shape in V4_SHAPES]
    names = [f'`{name}`' for name in protocol.FILES]
    return '\n'.join([
        '# Relay controls, version 4', '', V4_INDEX_STAMP, '',
        'Each relay shape keeps its reference files for version 4 in a folder of its own. Each shape\'s README says '
        'what that size of relay is for and what its folder holds. Each role has a folder of its own, and an agent '
        'opens only its own:', '',
        '| Shape | Folder | Roles |', '|---|---|---|', *rows, '',
        f'Every role folder holds the same four files: {", ".join(names[:-1])} and {names[-1]}.', '',
        'A relay of Claude and Codex members started under v4.1.1 or later reads its own copy of these files, frozen in '
        'its relay folder when it starts, so a later install does not change what it reads. A relay with an OpenCode '
        'member reads the read-only copy its sandbox mounts.',
    ]) + '\n'


def load_protocol(lib=LIB):
    """(controls, topology): the protocol's own modules, from lib (this checkout unless a test points elsewhere), without
    writing a bytecode cache beside them. The protocol is pure: importing it reads nothing outside lib."""
    lib = Path(lib).resolve()
    for name in [name for name in sys.modules if name.split('.')[0] == 'wb_relay']:
        del sys.modules[name]
    before = sys.dont_write_bytecode
    sys.path.insert(0, str(lib))
    sys.dont_write_bytecode = True
    try:
        controls = importlib.import_module('wb_relay.protocol.controls')
        topology = importlib.import_module('wb_relay.protocol.topology')
    finally:
        sys.path.remove(str(lib))
        sys.dont_write_bytecode = before
    for module in (controls, topology):
        if not Path(module.__file__).resolve().is_relative_to(lib):
            raise SystemExit(f'the protocol was not loaded from {lib}')
    return controls, topology


def render(lib=LIB):
    """{path relative to the output folder: text} of every reference file."""
    protocol, topology = load_protocol(lib)
    out = {}
    for shape in V4_SHAPES:
        for name, text in protocol.files(topology.get(shape)).items():
            out[f'v4/{shape}/{name}'] = text
    out['v4/README.md'] = v4_index(protocol, topology)
    return dict(sorted(out.items()))


def render_session(shape, dest, lib=LIB):
    """Write the public reference files of one version 4 session into dest and return the path of every file there,
    sorted. dest becomes the shape's folder: README.md, then <role>/<file>, the same files as v4/<shape>/ above, every
    file mode 0444 (read-only), written before any member starts so that it is there when a sandbox is built.

    A file already there with the same text and mode is not touched; one that differs is replaced (the copy belongs
    to its session, so an older session's text never stays). Nothing is followed through a symbolic link, and nothing
    is written for a shape this version does not serve. Runs this checkout's protocol unless lib says otherwise."""
    if shape not in V4_SHAPES:
        raise ValueError(f'no reference files for the shape {shape!r}; version 4 serves ' + ', '.join(V4_SHAPES))
    protocol, topology = load_protocol(lib)
    return session_files(lib).write_session_files(protocol.files(topology.get(shape)), dest)


def session_files(lib=LIB):
    """wb_relay.session_files from lib, loaded by its path without a bytecode cache. The relay writes a session's files
    with the same module before any member starts, so the writing code exists once (it imports nothing of the
    package: only os, stat, tempfile and pathlib)."""
    path = Path(lib) / 'wb_relay' / 'session_files.py'
    spec = importlib.util.spec_from_file_location('wb_relay_session_files', path)
    module = importlib.util.module_from_spec(spec)
    before = sys.dont_write_bytecode
    sys.dont_write_bytecode = True
    try:
        spec.loader.exec_module(module)
    finally:
        sys.dont_write_bytecode = before
    return module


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
