"""The relay's code as a test sees it: one namespace over the agent-pair program and its wb_relay package.

agent-pair was one file, and tests read and replace its names on the module they load (pair.tmux = fake). Its code
moves into the package wb_relay (payload/agents/lib/wb_relay), and agent-pair becomes the program that starts it.
load() returns a Namespace over both:

  - reading a name gives it from the module that defines it (a def, a class, an assignment or an `import time`);
  - writing a name, directly or through mock.patch.object, sets it in that one module. The functions tests replace
    (the seams: tmux, run, notify, the clock and the rest) are defined once, and every other module calls them through
    wb_relay.system.Late, which looks the name up in the defining module at each call, so one replacement reaches
    every caller, as it did in the one file;
  - a name no module defines (one a module only imports) is read from the first module that has it, and cannot be
    written: nothing would read the new value.

Each load() imports the program and the package afresh, as loading the one file did, so environment variables a
test sets before it loads are read again and no replacement leaks from one test into the next.

  pair = relay_loader.load()              # the staged home's agent-pair
  pair.tmux = fake                        # every caller of tmux() now calls fake
  relay_loader.owner(pair, 'tmux')        # the module that defines it
"""
import ast
import importlib.machinery
import importlib.util
from pathlib import Path
import sys
import types

PACKAGE = 'wb_relay'
STAND_IN = 'Late'              # wb_relay.system.Late: a module binding the seam of another one


def _forget():
    """Drop the package's modules of an earlier load, so the next import reads the files and the environment again.
    The version-3 modules stay loaded, as they did when the one file was loaded again: a process imports them once."""
    for name in list(sys.modules):
        if name.split('.')[0] == PACKAGE:
            del sys.modules[name]


def _stand_in(value):
    """Whether an assigned value is a Late(...) stand-in for another module's name."""
    return isinstance(value, ast.Call) and (
        (isinstance(value.func, ast.Name) and value.func.id == STAND_IN)
        or (isinstance(value.func, ast.Attribute) and value.func.attr == STAND_IN))


def _bound(statements, imported):
    """The names top-level statements define, stand-ins excluded; names bound by `import x` go to imported."""
    found = set()
    for node in statements:
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
            found.add(node.name)
        elif isinstance(node, ast.Assign) and not _stand_in(node.value):
            for target in node.targets:
                found.update(n.id for n in ast.walk(target) if isinstance(n, ast.Name))
        elif isinstance(node, (ast.AnnAssign, ast.AugAssign)) and isinstance(node.target, ast.Name):
            found.add(node.target.id)
        elif isinstance(node, ast.Import):
            imported.update(alias.asname or alias.name.split('.')[0] for alias in node.names)
        elif isinstance(node, ast.If):
            if '__name__' not in ast.unparse(node.test):
                found |= _bound(node.body + node.orelse, imported)
        elif isinstance(node, ast.Try):
            found |= _bound(node.body + node.orelse + node.finalbody, imported)
            for handler in node.handlers:
                found |= _bound(handler.body, imported)
    return found


def defined(module):
    """(names a module's own top-level code defines, names it binds by importing a module)."""
    path = getattr(module, '__file__', None)
    if not path or not Path(path).is_file():
        return set(), set()
    imported = set()
    return _bound(ast.parse(Path(path).read_text()).body, imported), imported


class Namespace:
    """The relay's names over its modules (see the module notes). modules: the program first, then the package's
    modules in import order."""
    __slots__ = ('_modules', '_owners', '_program')

    def __init__(self, program, modules):
        owners, importers = {}, {}
        for module in modules:
            names, imported = defined(module)
            for name in names:
                if name in owners and owners[name] is not module:
                    raise RuntimeError(f'{name} is defined in both {owners[name].__name__} and {module.__name__}: a '
                                       'replacement would reach only one of them')
                owners[name] = module
            for name in imported:
                importers.setdefault(name, []).append(module)
        # A module that one module alone imports (the clock: wb_relay.system's `import time`) is that module's to
        # replace; one that several import (os, re) is nobody's.
        for name, found in importers.items():
            if name not in owners and len(found) == 1:
                owners[name] = found[0]
        object.__setattr__(self, '_modules', tuple(modules))
        object.__setattr__(self, '_owners', owners)
        object.__setattr__(self, '_program', program)

    @property
    def __dict__(self):
        """What mock.patch.object reads to tell a name the namespace has from one it would create."""
        return {name: getattr(module, name) for name, module in self._owners.items() if hasattr(module, name)}

    def __getattr__(self, name):
        module = self._owners.get(name)
        if module is not None:
            return getattr(module, name)
        for module in self._modules:
            if name in vars(module):
                return vars(module)[name]
        raise AttributeError(f'the relay has no name {name!r}')

    def __setattr__(self, name, value):
        module = self._owners.get(name)
        if module is None:
            if len(self._modules) > 1:
                raise AttributeError(f'no module of the relay defines {name!r}, so nothing would read a new value')
            module = self._program     # the one file: a name it does not define yet (print) becomes its own
        setattr(module, name, value)

    def __delattr__(self, name):
        module = self._owners.get(name) or (self._program if len(self._modules) == 1 else None)
        if module is None:
            raise AttributeError(f'no module of the relay defines {name!r}')
        delattr(module, name)

    def __dir__(self):
        return sorted(set(self._owners) | {name for module in self._modules for name in vars(module)})

    def __repr__(self):
        return f'<relay namespace over {", ".join(m.__name__ for m in self._modules)}>'


def owner(namespace, name):
    """The module that defines name, or None."""
    return object.__getattribute__(namespace, '_owners').get(name)


def modules(namespace):
    """The program and the package's modules the namespace reads."""
    return object.__getattribute__(namespace, '_modules')


def load(path, name='agent_pair'):
    """A fresh agent-pair from path (the staged home's), with its package, as one Namespace."""
    _forget()
    loader = importlib.machinery.SourceFileLoader(name, str(path))
    program = importlib.util.module_from_spec(importlib.util.spec_from_loader(name, loader))
    loader.exec_module(program)
    package = sorted((module for key, module in sys.modules.items()
                      if isinstance(module, types.ModuleType) and key.split('.')[0] == PACKAGE),
                     key=lambda module: module.__name__)
    names = Namespace(program, [program, *package])
    if 'read_frame' in dir(names):
        # Every in-process relay types to stand-in screens that take a paste as the client would (fake_screen); a
        # test reaches its screen as pair.read_frame.__self__ (decision: the-relay-does-not-type-over-a-draft).
        sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
        from fake_screen import FakeScreen
        FakeScreen().install(names)
    return names
