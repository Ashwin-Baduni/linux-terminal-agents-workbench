"""What another component may use of the Workspace: these seven names and nothing more. The relay names its new
agent panes, tells its own agent from a stranger in a pane, and reads Codex conversations through them.

- agent_name_lock(): a context manager holding the Workspace's naming lock (flock on agent-names.lock in the state
  folder) while a caller picks an "Agent N" and gives it to a pane.
- next_agent_name(target): the lowest free "Agent N" in the workspace of the pane target (every window counts);
  ValueError when tmux cannot answer for the pane (its server is gone).
- pane_agent_pid(pane_pid): the pane's own Claude or Codex, the shallowest under its shell or wrapper; None if none.
- calling_agent_pid(): the Claude or Codex running this process, the nearest among its ancestors; None if none.
- AppServer(): a read-only client for Codex's app server; OSError when no socket answers. request() refuses every
  method but initialize, thread/list and thread/turns/list (ValueError).
- open_session_files(pid): the Codex session files the process or its children have open, a set of Paths.
- open_session_file(pid): of those, the one written last, or None: the older single-file form a caller falls back to.

Importing this module reaches no dialog, palette, menu or monitor code (tests/workspace/package_api).
"""
from .appserver import AppServer
from .panes import agent_name_lock, next_agent_name
from .processes import calling_agent_pid, pane_agent_pid
from .session_files import open_session_file, open_session_files

__all__ = ['agent_name_lock', 'next_agent_name', 'pane_agent_pid', 'calling_agent_pid', 'AppServer',
           'open_session_files', 'open_session_file']
