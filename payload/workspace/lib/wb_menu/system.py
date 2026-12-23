"""What the menu stands on: the programs it calls, its paths, and the palette with its colours. Part of the right-click
menu; menu.py beside the Workspace loads it (decision: the-menu-in-parts)."""
import importlib.util
import os
import re
import subprocess
import sys
from pathlib import Path


HOME = Path.home()
PAIR_BIN = Path(os.environ.get('WORKSPACE_AGENT_PAIR', HOME / '.local/bin/agent-pair'))

# Only for four-agent relays started by agent-chain before it was merged into agent-pair (folders under chains/).
CHAIN_BIN = Path(os.environ.get('WORKSPACE_AGENT_CHAIN', HOME / '.local/bin/agent-chain'))

# The program the first list's rows run (a test points it at a copy).
CONTROL_BIN = Path(os.environ.get('WORKSPACE_CONTROL', HOME / '.local/bin/workspace-control'))
BUDGET_BIN = HOME / '.local/bin/agent-budget'
PAIR_STATE = Path(os.environ.get('AGENT_PAIR_STATE', HOME / '.local/state/agent-pair'))
SHELLS = {'bash', 'sh', 'zsh', 'fish', 'dash'}
VIEWERS = {'Directory', 'Preview', 'Logs', 'Changes', 'History', 'GPU'}
EFFORTS = ('low', 'medium', 'high', 'xhigh', 'max')


# The Workspace palette, as on the pane labels and the relay strip (a colour means one thing
# everywhere and is reused in every terminal-like view): who wrote it in its role's colour, a time in blue, the words
# to read in pure white; grey only for side remarks. The colours, and the roles' names from the role catalogue it
# reads, come from palette.py beside menu.py. Without it the menu shows its words plain: it keeps no copy of the
# colours (decision: role-catalogue).
def _load_palette():
    try:
        folder = sys.modules['wb_menu'].WORKSPACE   # set by menu.py: the Workspace's folder, where palette.py is
        spec = importlib.util.spec_from_file_location('menu_palette', folder / 'palette.py')
        module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(module)
        return module
    except (OSError, ImportError, AttributeError):
        return None


PALETTE = _load_palette()
if PALETTE:
    ROLE_COLOURS = {**PALETTE.ROLES, 'relay': PALETTE.TEXT}
    TIME_COLOUR, TEXT_COLOUR, SIDE_COLOUR = PALETTE.TIME, PALETTE.READ, PALETTE.SIDE
    PROBLEM_COLOUR, DONE_COLOUR = PALETTE.PROBLEM, PALETTE.DONE
else:
    ROLE_COLOURS, TIME_COLOUR, TEXT_COLOUR, SIDE_COLOUR, PROBLEM_COLOUR, DONE_COLOUR = {}, None, None, None, None, None
DIRECTIONS = ('left', 'right', 'up', 'down')


def coloured(markup, colour, bold=True):
    """Pango markup in a palette colour (bold unless told otherwise); as it is when there is no palette."""
    if not colour:
        return markup
    return f'<span foreground="{colour}">' + (f'<b>{markup}</b>' if bold else markup) + '</span>'


FIELDS = ['pane_id', 'pane_pid', 'pane_current_command', 'pane_current_path', 'pane_left', 'pane_top', 'pane_width',
          'pane_height', 'window_id', 'window_index', 'window_name', 'window_width', 'window_height',
          'window_zoomed_flag', 'session_id', 'session_path', '@name', '@pair_dir', '@pair_role', '@relay_no',
          '@relay_title', '@workspace_status', '@clicked', '@clicked_line', '@clicked_x', '@relay_record']


# --- actions ---------------------------------------------------------------------------------------------------------
def run_tool(args, **kwargs):
    result = subprocess.run([str(a) for a in args], capture_output=True, text=True, stdin=subprocess.DEVNULL, **kwargs)
    if result.returncode:
        said = (result.stderr or result.stdout).strip()
        # The program's name and the system's error number say nothing to a person.
        line = said.splitlines()[-1].removeprefix('agent-pair: ') if said else f'{Path(str(args[0])).name} failed'
        raise ValueError(re.sub(r'^\[Errno \d+\] ', '', line))
    return result.stdout
