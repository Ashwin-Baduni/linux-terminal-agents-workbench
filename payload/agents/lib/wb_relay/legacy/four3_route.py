"""What is left of version 3's routing once version 4 is the only rules (decision: version-4-only): the two names
~/.local/bin/agent-pair reads from this module, and the check that a number can be a question's. The entry program is
guarded while a relay runs, so it keeps importing them until a release made with no relay running takes them out with
the version 3 files (payload/agents/v3, shipped and unused)."""
from __future__ import annotations

import importlib
import importlib.machinery
import importlib.util
import os
from pathlib import Path
import sys

from ..system import HOME

FOUR_PROTOCOL = 3
V3_HOME = Path(os.environ.get('AGENT_PAIR_V3', HOME / '.local/share/agent-pair/v3'))
V3_PACKAGE = 'agent_pair_v3'

# The numbers a question can have: the journal's ids are SQLite integers (signed 64-bit). A number outside them names no
# question, and is refused before any lookup (sqlite3 raises OverflowError for it).
QUESTION_NUMBERS = range(-(1 << 63), 1 << 63)


def question_number(value):
    """value when it can be a question's number (a whole number the journal can look up), else None."""
    return value if type(value) is int and value in QUESTION_NUMBERS else None


def four3(name='policy'):
    """One of version 3's modules (policy, words, controls), loaded on first use. They load as agent_pair_v3.<name> from
    V3_HOME, never as bare names on sys.path, where another module called policy could stand in for them or they for
    it."""
    package = sys.modules.get(V3_PACKAGE)
    if package is None:
        spec = importlib.machinery.ModuleSpec(V3_PACKAGE, None, is_package=True)
        spec.submodule_search_locations = [str(V3_HOME)]
        package = importlib.util.module_from_spec(spec)
        sys.modules[V3_PACKAGE] = package
    return importlib.import_module(f'{V3_PACKAGE}.{name}')
