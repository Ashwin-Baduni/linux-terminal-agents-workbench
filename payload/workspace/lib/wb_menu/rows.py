"""A step's rows and the names on them: menus, agents, places, roles and relays. Part of the right-click menu; menu.py
beside the Workspace loads it (decision: the-menu-in-parts)."""
import re

from . import system as _system


MORE = ''  # No mark on rows that lead on (a half-arrow '›' read as clutter).
SAFE = re.compile(r'[A-Za-z0-9%@~._:/+,-]*')


def role_name(role):
    """How a label names a role: its name in the role catalogue; without the palette, the id with a capital."""
    found = _system.PALETTE.role(role) if _system.PALETTE else None
    return found.name if found else str(role).capitalize()


# One relay, two routes: a pair, or four agents. The lead is the
# Orchestrator in both; the roles go top of the hierarchy first.
PAIR_ROLES = tuple((role, role_name(role)) for role in ('orchestrator', 'coder'))
THREE_ROLES = tuple((role, role_name(role)) for role in ('orchestrator', 'researcher', 'coder'))
FOUR_ROLES = tuple((role, role_name(role)) for role in ('orchestrator', 'researcher', 'auditor', 'coder'))

# The shapes a person can start, in the relay's order (wb_relay.protocol.topology.STARTABLE; the Workspace cannot import
# the relay, and tests/workspace/test_menu.py keeps the two equal; decision: relay-of-three).
SHAPES = {'pair': (PAIR_ROLES, 'Pair'), 'three': (THREE_ROLES, 'Three agents'), 'four': (FOUR_ROLES, 'Four agents')}
COUNT_WORDS = {'pair': 'both', 'three': 'all three', 'four': 'all four'}

# Pair four agents: False dims the row (it stayed dimmed until agent-pair ran four-agent relays).
FOUR_AGENTS_ON = True  # Switched on 2026-12-10 after every gate and live run passed.


class Row:
    def __init__(self, label, go=None, do=None, dim=False):
        self.label, self.go, self.do, self.dim = label, go, do, dim or (go is None and do is None)

    def __repr__(self):
        return f'Row({self.label!r}, go={self.go!r}, do={self.do!r}, dim={self.dim})'


SEP = None


class Menu:
    """A step: its title, rows and Back. What the dialog shows of it (decision: every-box-follows-the-answer-box):
    step, the last part of its heading (the title by default); parents, the parts before it (None: the steps it was
    reached through); facts, what the person cannot see otherwise, one a line; info, lines about a relay that are not
    choices (its release and what waits); verb, the button that takes the chosen row; ask, the rows are buttons, not a
    list: a decision; destructive, no button is the default; kinds, a button's colour kind where its first word would
    mislead; leave, the button that leaves."""

    def __init__(self, title, rows, back=None, info=None, *, step=None, parents=None, facts=(), verb='Choose',
                 ask=False, destructive=False, kinds=None, leave='Cancel'):
        self.title, self.rows, self.back, self.info = title, list(rows), back, info
        self.step, self.parents, self.facts, self.verb = step or title, parents, list(facts), verb
        self.ask, self.destructive, self.kinds, self.leave = ask, destructive, dict(kinds or {}), leave

    def all_rows(self):
        """The rows as drawn: Back (below a line) on every menu but the first."""
        return self.rows + ([SEP, Row('Back', go=self.back)] if self.back is not None else [])


def more(label):
    return label + MORE


def parent(path):
    return '.' if '/' not in path else path.rsplit('/', 1)[0]


def agent_title(agent):
    return {'claude': 'Claude', 'codex': 'Codex'}.get(agent, agent.title())


def agent_label(a, places=None):
    place = (places or {}).get(a.get('pane'), '')
    return f'{place} · {a["name"]} · {agent_title(a["agent"])}' if place else f'{a["name"]} · {agent_title(a["agent"])}'


LONG_NAME = 24   # a name longer than this leaves a heading for a line of its own


def where_words(index, values, words):
    """'left', 'middle', 'right' (or 'column 4') for where a value stands among the distinct ones; '' when alone."""
    ordered = sorted(set(values))
    if len(ordered) == 1:
        return ''
    number = ordered.index(values[index])
    if len(ordered) == 2:
        return words[0] if number == 0 else words[2]
    return words[number] if len(ordered) == 3 else f'{words[3]} {number + 1}'


def places(agents):
    """Where on the screen each agent sits, for those whose name does not tell them apart ({pane: 'top left'}): two
    with one name, or with long names that begin alike and would be cut alike. Worked out over every candidate, before
    any is taken away, so a choice is called the same at every step (decision: every-box-follows-the-answer-box)."""
    def begins(agent):
        return agent['name'][:LONG_NAME].casefold()
    shown = [begins(a) for a in agents]
    alike = [a for a in agents if shown.count(begins(a)) > 1]
    found = {}
    several = len({a['window'] for a in alike}) > 1
    for agent in alike:
        same = [a for a in agents if a['window'] == agent['window'] and a.get('at')]
        if not agent.get('at'):
            continue
        number = next(n for n, a in enumerate(same) if a['pane'] == agent['pane'])
        lefts = [a['at'][1] for a in same]
        column = [a for a in same if a['at'][1] == agent['at'][1]]
        across = where_words(number, lefts, ('left', 'middle', 'right', 'column'))
        down = where_words(next(n for n, a in enumerate(column) if a['pane'] == agent['pane']),
                           [a['at'][2] for a in column], ('top', 'middle', 'bottom', 'row'))
        words = ' '.join(part for part in (down, across) if part)
        if several:
            words = ', '.join(part for part in (f'window {agent["at"][0]}', words) if part)
        found[agent['pane']] = words[:1].upper() + words[1:]
    return found


def relay_label(relay):
    """'Relay 2': every relay, a pair or four agents, by its number (no number known: 'Relay')."""
    return f'Relay {relay.get("number") or ""}'.strip()


def complete(token):
    return token.startswith('%') or (token.startswith('n~') and len(token.split('~')) == 4)


def token_label(token, facts):
    if token.startswith('%'):
        found = next((a for a in facts['free'] if a['pane'] == token), None)
        return agent_label(found, places(facts['free'])) if found else 'an agent that has gone'
    parts = token.split('~')
    return 'new ' + agent_title(parts[1]) if len(parts) > 1 else 'new agent'
