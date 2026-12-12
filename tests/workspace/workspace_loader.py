"""Load the Workspace's entry file (workspace.py) for a test: a fresh module each time, whose names a test can read
and replace as one namespace, as it could while the Workspace was a single file.

The code lives in the package wb_workspace (payload/workspace/lib), and workspace.py re-exports its names. A test
that replaced a name on the module it loaded (w.STATE = ..., mock.patch.object(w, 'choose', ...)) would change only
the entry's copy, while the package's functions kept reading their own. The module load() returns passes each such
write on: the name is set in the entry and in every package module whose binding of that name is the same object as
before the write (the module that defines it and every module that imported it by name). Reads are the entry's own
names, and SOCKET, which the entry reads live from wb_workspace.system.

Each load() imports the package afresh, so environment variables a test sets before loading are read again, as
when every load ran the whole single file. Test code only; the payload never imports it.
"""
import importlib.machinery
import importlib.util
import os
from pathlib import Path
import sys
import types

PACKAGE = 'wb_workspace'
LIBRARY = '.local/share/workbench/lib'   # where the installer puts the package, under the home
_MISSING = object()


class _Flat(types.ModuleType):
    """An entry module whose attribute writes reach the package modules it imported."""

    def __setattr__(self, name, value):
        old = getattr(self, name, _MISSING)
        if old is not _MISSING:
            for module in _PACKAGES.get(id(self), ()):
                if module.__dict__.get(name, _MISSING) is old:
                    setattr(module, name, value)
        if name in self.__dict__ or old is _MISSING or not any(
                name in module.__dict__ for module in _PACKAGES.get(id(self), ())):
            super().__setattr__(name, value)

    def __delattr__(self, name):
        if name in self.__dict__:
            super().__delattr__(name)


_PACKAGES = {}   # id(entry module) -> the package modules it imported


def load(name, path):
    """The entry file at path, loaded as a new module called name (see the notes at the top)."""
    for loaded in [key for key in sys.modules if key == PACKAGE or key.startswith(PACKAGE + '.')]:
        del sys.modules[loaded]
    loader = importlib.machinery.SourceFileLoader(name, str(path))
    spec = importlib.util.spec_from_loader(name, loader)
    module = importlib.util.module_from_spec(spec)
    loader.exec_module(module)
    _PACKAGES[id(module)] = [m for key, m in sys.modules.items() if key == PACKAGE or key.startswith(PACKAGE + '.')]
    module.__class__ = _Flat
    return module


def link_library(home, staged=None):
    """Give a throwaway home the staged home's library folder, as an installed home has it: workspace.py finds the
    package under the home it runs with. staged defaults to the HOME the suite runs in."""
    staged = Path(staged or os.environ['HOME'])
    target = Path(home) / LIBRARY
    target.parent.mkdir(parents=True, exist_ok=True)
    if not target.exists() and not target.is_symlink():
        target.symlink_to(staged / LIBRARY, target_is_directory=True)
    return target
