"""What each role is taught to do, from the tree: its duty line, one worked request and reply, and two parts in one
reply. controls.py puts them into the brief and the reference files. Pure.

A shape whose roles differ from what the shared lines say keeps its own duty lines as data (DUTIES): the relay of
three's coder holds plans with nobody under it, and its researcher investigates rather than builds (decision:
relay-of-three). Every other role of every shape gets the shared line, written from the tree. The three's lines are
measured with the rest of the brief against the limits in tests/relay/protocol/test_controls.py."""

from .topology import ASKED


# Duty lines as data beside the tree, for a shape whose roles differ from what the shared rules below say (decision:
# relay-of-three), one per role in the shape's order. A shape not listed gets the shared lines. Only topology.py names
# a role (test_only_the_topology_names_a_role), so these follow its order instead.
DUTIES = {'three': (
    # the orchestrator
    'You own the job. Ask the researcher for evidence and the coder for changes. Work that should stay open until '
    'checked goes to the coder as a plan, under PAIR-HANDOFF. End the relay with PAIR-DONE once the whole job is done '
    'and checked against the task.',
    # the researcher
    'Investigate what the orchestrator asks. Report the evidence, what is uncertain and what you recommend. Anything '
    'the coder needs goes through the orchestrator.',
    # the coder
    'Implement and test the work the orchestrator gives you, and report what you changed and how you checked it. For a '
    'request, reply with PAIR-REPLY #41. For a plan, check the work and return PAIR-RESULT #42. Progress leaves the '
    'plan open.')}


def duty(topo, role):
    children, lead = topo.children(role), topo.lead(role)
    if topo.name in DUTIES:
        return DUTIES[topo.name][topo.order.index(role)]
    them = ' and the '.join(children)
    if role == topo.top:
        text = (f'You own the job: you plan it, give work to the {them}, check what comes back, and end the relay with '
                'PAIR-DONE when the whole job is done and checked.')
        if topo.planner == role:
            text += f' A plan for the {topo.plan_holder} goes under PAIR-HANDOFF.'
        return text
    if role == topo.plan_holder:
        # Work in as few requests as the plan allows, the finished work checked: a check after every step cost a full
        # turn of a second model per step. Four only: the pair has no plan holder (decision: relay-texts-v4-0-3).
        return (f'You hold the plans the {lead} hands you: give the {them} the plan\'s work in as few requests as it '
                'allows, splitting only where a later step depends on what an earlier one finds, check the finished '
                'work against what the plan expects, and return the checked plan with PAIR-RESULT.')
    if children:
        return f'You lead the {them}: give work and check it, and report to the {lead}.'
    return f'You do the work the {lead} gives you and report what you did and how you checked it.'


# What a member is asked to create in the examples when topology.ASKED holds nothing for its role.
MADE = ('Create alpha.txt and show its content.', 'Created alpha.txt; cat shows hello.')


def worked(topo, role):
    """One request and its reply, from this role's side. The planner also sees its plan go out under PAIR-HANDOFF and
    come back under PAIR-RESULT: with a request as its only example, a small model sent its plan as a request
    (decision: v4-default). A plan holder with nobody under it sees both its request and its plan (relay-of-three)."""
    child, lead = (topo.children(role) or [None])[0], topo.lead(role)
    if role == topo.planner:
        asked = next((c for c in topo.children(role) if c != topo.plan_holder), None)
        text = (f'For example, you write:\n  PAIR-REQUEST {asked}\n  {ASKED.get(asked, MADE)[0]}\nIt arrives as '
                f'request #41 and is answered with PAIR-REPLY #41. ') if asked else ''
        return text + (f'A plan goes under PAIR-HANDOFF, never PAIR-REQUEST:\n  PAIR-HANDOFF\n  Plan: build the loader, '
                       f'then check it on the sample.\nThe {topo.plan_holder} gets it as plan #42; its checked result '
                       'comes back as "result of plan #42".')
    if child:
        return (f'For example, you write:\n  PAIR-REQUEST {child}\n  {ASKED.get(child, MADE)[0]}\nThe {child} '
                f'gets it as request #41 and answers:\n  PAIR-REPLY #41\n  {ASKED.get(child, MADE)[1]}')
    ask, answer = ASKED.get(role, MADE)
    text = (f'For example, the {lead} writes "PAIR-REQUEST {role}" with a step under it; you get it as request #41 and '
            f'answer:\n  PAIR-REPLY #41\n  {answer}')
    if role == topo.plan_holder:
        text += ('\nA plan arrives as plan #42: do it, check it, and return:\n  PAIR-RESULT #42\n  Built the loader; '
                 'its test passes on the sample.')
    return text


def two_parts(topo, role):
    """Two parts in one reply, from this role's side: small models wrote a note straight under their reply, and the
    relay held it (decision: v4-default). The first child is asked what its role does (relay-of-three)."""
    child = (topo.children(role) or [None])[0]
    first = f'PAIR-REQUEST {child}\n  {ASKED[child][0] if child in ASKED else "Run the tests."}' if child else \
        'PAIR-REPLY #41\n  ' + ('1,204 rows.' if role in ASKED else 'Created alpha.txt.')
    return f'Two parts need a line holding only --- between them:\n  {first}\n  ---\n  PAIR-NOTE\n  The sample is from December.'
