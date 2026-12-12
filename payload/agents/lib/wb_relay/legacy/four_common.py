"""What both four-agent versions (2 and 3) and the runtime share: the four roles in order, the old name of the lead,
who a paused member's checkpoint goes up to, who a role's plain reply goes to, and the farewell."""
from __future__ import annotations

from .settings import LEAD


FOUR_ROLES = ('orchestrator', 'researcher', 'auditor', 'coder')
# The lead was 'top' inside chain_state.py until 2026-12-09; journals written then still say so.
FOUR_LEGACY_ROLES = {'top': 'orchestrator'}
FOUR_TITLES = {role: role for role in FOUR_ROLES}
# While paused, a checkpoint goes one step up: coder -> auditor -> orchestrator; the orchestrator's stays in the log.
FOUR_UP = {'coder': 'auditor', 'auditor': LEAD, 'researcher': LEAD}
FOUR_FAREWELL = ('{head}\n\nThe relay is off: {why}. It is disconnected until further notice. If the relay is started '
                 'again, you will get a new brief.')
FOUR_PARTNER = {'orchestrator': 'researcher', 'researcher': 'orchestrator', 'auditor': 'coder', 'coder': 'auditor'}
