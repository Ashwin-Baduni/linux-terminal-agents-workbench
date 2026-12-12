import os as _os
import sys as _sys
_LIB = _os.path.expanduser('~/.local/share/workbench/lib')
_CURRENT = _os.path.join(_LIB, 'current')
_sys.path.insert(0, _os.path.realpath(_CURRENT) if _os.path.lexists(_CURRENT) else _LIB)

from wb_workspace import api  # noqa: E402

ENTRY = 1
print(api.VERSION)
