"""The two names ~/.local/bin/agent-pair reads from this module: version 4 is the only rules this program runs
(decision: version-4-only), and the entry program is guarded while a relay runs, so it keeps importing them until a
release made with no relay running takes them out with the version 3 files (payload/agents/v3, shipped and
unused)."""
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
