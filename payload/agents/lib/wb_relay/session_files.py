"""A version 4 session's own copy of its public reference files, written read-only into its relay folder.

write_session_files is the writing half of scripts/build-relay-controls.py's render_session, kept here because that
script is not installed: the relay calls it with the installed protocol's files before any member starts (the
OpenCode sandbox mounts <relay>/controls read-only at the path the members' briefs name). One copy: the script imports
it from this package."""
import os
from pathlib import Path
import stat
import tempfile

SESSION_MODE = 0o444


def write_session_files(files, dest):
    """The writing half of render_session, on its own: files is {path below dest: text}, as controls.files(topology)
    gives it. It needs nothing of this script (only os, stat, tempfile and pathlib), so the relay's own code can carry
    a copy of it and call it with the installed protocol's files."""
    dest = Path(dest)
    paths = [dest / name for name in sorted(files)]
    for step in [dest, *{path.parent for path in paths}, *paths]:     # all of them before the first write
        if step.is_symlink():
            raise ValueError(f'{step} is a symlink; give the session\'s own folder, or remove it by hand first')
    for path in paths:
        text = files[str(path.relative_to(dest))]
        same = path.is_file() and path.read_text() == text and stat.S_IMODE(path.stat().st_mode) == SESSION_MODE
        if not same:
            path.parent.mkdir(parents=True, exist_ok=True)
            with tempfile.NamedTemporaryFile('w', dir=path.parent, prefix='.', delete=False) as file:
                file.write(text)
            os.chmod(file.name, SESSION_MODE)
            os.replace(file.name, path)       # atomic: a reader never sees half a file
    return paths
