"""The relay's shapes as data: its members top first, who leads whom, and which roles plan and hold plans.

Everything the protocol needs about a shape is derived from that: the links (each role with its lead), the hubs (roles
that lead someone) and leaves, who a role can reach, who may accept work, and who is asked, in order, when a holder
goes quiet. No other module names a role. A topology is validated before it is used."""
from dataclasses import dataclass

from .types import ProtocolError

HUMAN = 'human'


@dataclass(frozen=True)
class Topology:
    name: str
    order: tuple                 # roles, the top first
    lead_of: tuple               # ((role, its lead), ...): every role but the top has one
    planner: str = None          # the role that hands plans (PAIR-HANDOFF); None: this shape has no plans
    plan_holder: str = None      # the role that holds plans and returns their result (PAIR-RESULT)
    count_word: str = ''         # 'two', 'four', ... for the texts

    @property
    def top(self):
        return self.order[0]

    def lead(self, role):
        return dict(self.lead_of).get(role)

    def children(self, role):
        return tuple(r for r in self.order if self.lead(r) == role)

    def partners(self, role):
        """Who the role can reach: its lead first, then the roles it leads, in order."""
        lead = self.lead(role)
        return ((lead,) if lead else ()) + self.children(role)

    def linked(self, a, b):
        return a != b and b in self.partners(a)

    @property
    def hubs(self):
        return tuple(r for r in self.order if self.children(r))

    @property
    def leaves(self):
        return tuple(r for r in self.order if not self.children(r))

    def above(self, a, b):
        """Whether a stands above b in the chain of leads."""
        while self.lead(b):
            b = self.lead(b)
            if b == a:
                return True
        return False

    def may_accept(self, role, issuer, holder):
        """The issuer of an item, or a role above both its issuer and its holder."""
        return role == issuer or (self.above(role, issuer) and self.above(role, holder))

    def levels(self, holder):
        """Who is asked about a stalled item, step by step: the holder twice, each lead above it once, then the
        human."""
        chain, role = [holder, holder], holder
        while self.lead(role):
            role = self.lead(role)
            chain.append(role)
        return tuple(chain) + (HUMAN,)

    def path(self, a, b):
        """The role that passes a message from a to b when they are not linked: the next one on the way."""
        if self.above(a, b):
            return next(child for child in self.children(a) if child == b or self.above(child, b))
        return self.lead(a)

    def may_use(self, role, who):
        """Whether the role has a word whose 'who' is this ('any', 'top', 'planner', 'plan_holder', 'human')."""
        return {'any': True, 'top': role == self.top, 'planner': role == self.planner,
                'plan_holder': role == self.plan_holder, HUMAN: False}[who]

    def validate(self):
        roles, leads = self.order, dict(self.lead_of)
        if len(roles) < 2 or len(set(roles)) != len(roles) or HUMAN in roles:
            raise ProtocolError(f'topology {self.name}: needs two or more distinct roles, none called {HUMAN!r}')
        if set(leads) != set(roles[1:]) or any(lead not in roles for lead in leads.values()):
            raise ProtocolError(f'topology {self.name}: every role but the top {roles[0]} needs one lead among its roles')
        for role in roles[1:]:
            seen, step = {role}, role
            while step in leads:
                step = leads[step]
                if step in seen:
                    raise ProtocolError(f'topology {self.name}: the leads of {role} go round in a circle')
                seen.add(step)
            if step != roles[0]:
                raise ProtocolError(f'topology {self.name}: {role} does not lead up to the top')
        if bool(self.planner) != bool(self.plan_holder):
            raise ProtocolError(f'topology {self.name}: a planner needs a plan holder and the other way round')
        if self.planner and not self.linked(self.planner, self.plan_holder):
            raise ProtocolError(f'topology {self.name}: the planner and the plan holder must be linked')
        return self


TOPOLOGIES = {
    'pair': Topology('pair', ('orchestrator', 'coder'), (('coder', 'orchestrator'),), count_word='two'),
    # A star: the orchestrator plans and hands plans to the coder, which holds them with nobody under it (decision:
    # relay-of-three). The researcher and the coder never write to each other.
    'three': Topology('three', ('orchestrator', 'researcher', 'coder'),
                      (('researcher', 'orchestrator'), ('coder', 'orchestrator')),
                      planner='orchestrator', plan_holder='coder', count_word='three'),
    'four': Topology('four', ('orchestrator', 'researcher', 'auditor', 'coder'),
                     (('researcher', 'orchestrator'), ('auditor', 'orchestrator'), ('coder', 'auditor')),
                     planner='orchestrator', plan_holder='auditor', count_word='four'),
    # A renamed tree with no role in common with the others: it shows code that hard-codes a role or a pane order.
    'lead-worker-checker': Topology('lead-worker-checker', ('lead', 'checker', 'worker'),
                                    (('checker', 'lead'), ('worker', 'checker')),
                                    planner='lead', plan_holder='checker', count_word='three'),
}
# The shapes a person can start, in the order the menus show them; the test tree above is never startable. The Workspace
# keeps its own copy across the import boundary, and a test compares the two (decision: relay-of-three).
STARTABLE = ('pair', 'three', 'four')
ROLE_WORDS = frozenset(role for topology in TOPOLOGIES.values() for role in topology.order)
# What a member is asked in the worked examples of its brief, by role (teaching.py): a researcher is asked something to
# weigh and creates no file (decisions: relay-of-three, relay-sizes-and-purpose). A role not listed creates a file.
ASKED = {'researcher': ('Which import keeps duplicate rows? Check both.', 'Append kept both rows. Merge kept one.')}


def get(name):
    """The validated topology called name."""
    if name not in TOPOLOGIES:
        raise ProtocolError(f'unknown topology {name!r}; known: {", ".join(TOPOLOGIES)}')
    return TOPOLOGIES[name].validate()


def members(topology, names=None):
    """{role: pane name}: the names given, else Agent 1..n in order. Every role needs one, and no two may share it."""
    found = {role: (names or {}).get(role) or f'Agent {i}' for i, role in enumerate(topology.order, 1)}
    extra = set(names or {}) - set(topology.order)
    if extra:
        raise ProtocolError(f'{", ".join(sorted(extra))}: not a role of the {topology.name} relay')
    folded = [' '.join(str(name).lower().split()) for name in found.values()]
    if len(set(folded)) != len(folded):
        raise ProtocolError('two members share a pane name: ' + ', '.join(found.values()))
    return found
