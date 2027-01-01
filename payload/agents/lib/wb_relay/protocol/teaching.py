"""What each role is taught to do, from the tree: its duty line, what its size of relay is for, one worked request and
reply, and two parts in one reply. controls.py puts them into the brief and the reference files. Pure.

A shape whose roles differ from what the shared lines say keeps its own duty lines as data (DUTIES): the relay of
three's coder holds plans with nobody under it, and a researcher gives an independent view rather than builds
(decisions: relay-of-three, relay-sizes-and-purpose). Every other role gets the shared line, written from the tree; the
pair's two lines are unchanged since v4.0.3. All are measured with the rest of the brief against the limits in
tests/relay/protocol/test_controls.py."""

from .topology import ASKED


# Duty lines as data beside the tree, for a shape whose roles differ from what the shared rules below say, one per role
# in the shape's order; None takes the shared line. Each says what the role owes the others in its size of relay
# (decision: relay-sizes-and-purpose). Only topology.py names a role (test_only_the_topology_names_a_role), so these
# follow its order instead.
TOP = ("You own the job and its plan. Seek the researcher's independent view before settling an open choice. Give the "
       '{holder} the whole plan and checks together under PAIR-HANDOFF. Check the result against the task. When '
       'complete, end with PAIR-DONE.')
RESEARCH = ('Give the orchestrator your independent view. When a quick, safe test within your task would settle a claim, '
            'run it and report the method and result. Propose long or consequential tests first. Explain your recommendation '
            'and any uncertainty. Anything the coder needs goes through the orchestrator.')
# The plan holder that may also build: small work beside its main job, with the limits in the same line.
HOLDER = ("You hold the orchestrator's plan. Send the coder the main build first, in as few requests as it can handle "
          'reliably. Split for size or dependencies. Build an independent part only while the coder is busy and review is '
          "not delayed. Check the coder's work. Have the coder or orchestrator check any deliverable you build. Resolve "
          'routine fixes together. Save routine updates for the result. Flag risks, blockers and decisions early. Return '
          'the checked result with PAIR-RESULT.')
DUTIES = {'three': (TOP, RESEARCH,
                    # the coder: it holds the plan with nobody under it (decision: relay-of-three)
                    'Divide the plan into steps yourself. Build, test and fix the work. Return the checked result with '
                    'PAIR-RESULT #42, including changes, checks and gaps. Progress leaves the plan open. Save routine '
                    'updates for the result. Flag risks, blockers and decisions early. Answer a request with PAIR-REPLY '
                    '#41.'),
          'four': (TOP, RESEARCH, HOLDER, None)}

# What a role may do beside its main job, as a section of its own first file: (heading, paragraphs), by shape in the
# shape's role order like DUTIES; None adds nothing (decision: relay-sizes-and-purpose).
TESTING = ('Testing a claim', (
    'Choose the smallest fair test that could change your answer. Use a separate sample or copy. Say what you tested, '
    'what happened and what the test cannot establish. Respect the task\'s limits and every approval. If the existing '
    'evidence settles the question, use it. If a larger test is needed, tell the orchestrator what it would decide and '
    'what it would cost.',))
BESIDE = ('Working alongside the coder', (
    'The coder owns the main build. Your first duty is to check it. Good work to keep includes independent tests, a '
    'separate tool or a part with agreed inputs and outputs. There is no fixed share: when the parts depend on each other '
    'or need the same files, give the coder all of it. When the coder is free, give it the next ready part before you '
    'build one yourself.',
    'Your request leaves when your turn ends. Send ready work promptly. Use later turns for your part, or start a ready '
    'background job without delaying the coder. A reply waits while you work, so keep your turns short when the coder may '
    'need a decision.',
    'Agree who writes each file and output. Ask the coder to check your deliverable alongside related work, or name it '
    'for the orchestrator\'s final check. Preserve any independent checks the plan requires.'))
SECTIONS = {'three': (None, TESTING, None), 'four': (None, TESTING, BESIDE, None)}

# Under rules revision 11 a top whose configured agent is exactly codex gets one of these as its duty line instead, by
# shape: Codex leads built beside their team (decision: relay-sizes-and-purpose). Every other agent keeps the lines
# above. Its first reference file has CODEX_NOTED where the others have NOTED.
CODEX_TOP = {
    'pair': ('You plan and judge. Give the coder the build, tests and follow-up fixes under PAIR-REQUEST coder. Tell the '
             'human immediately if instructions conflict or block their goal. Delegate the most useful work still allowed. '
             'Check the whole task before PAIR-DONE.'),
    'three': ('Consult the researcher on open choices. Give the coder the build, tests and follow-up fixes via PAIR-HANDOFF. '
              'Tell the human immediately if instructions conflict or block their goal. Delegate the most useful work still '
              'allowed. Check the whole task before PAIR-DONE.'),
    'four': ('Consult the researcher on open choices. Delegate builds, tests and follow-up fixes through the auditor via '
             'PAIR-HANDOFF. Tell the human immediately if instructions conflict or block their goal. Delegate the most useful '
             'work still allowed. Check the whole task before PAIR-DONE.')}
# What such a top also hears under its reminder after a compaction, which names no duty and did not say where notes are
# read (receipt.reminder; decision: a-codex-lead-is-told-where-notes-are-read). The pair has one teammate and names it.
_AGAIN = ('Delegate substantial follow-ups. When a part finishes, give {} the next ready step if that saves time. Flag '
          'conflicts and blocked goals to the human immediately. Seek useful permitted alternatives. Save important warnings '
          'and decisions once under PAIR-NOTE in your next final reply.')
CODEX_AGAIN = {'pair': _AGAIN.format('the coder'), 'three': _AGAIN.format('a free teammate'),
               'four': _AGAIN.format('a free teammate')}
# The line of "Giving out work" that differs by shape, in the top's first reference file (decision: rules-revision-11).
GIVING = {'pair': 'Give the coder substantial changes and their tests in a request.',
          'three': 'Ask the researcher about open choices. Give the coder the whole build and its checks in a plan.',
          'four': 'Ask the researcher about open choices. Give the auditor the whole plan and its checks. The auditor works '
                  'through the build and fixes with the coder.'}

# The top's section on finished work, in its first reference file and never its brief, whose words are at the limit: the
# shared paragraph, one line by shape, and where a warning is kept.
CHECKING = ('Before committing to an important next step, check the finished result it depends on. Look at the actual '
            'output or try one example that could expose a mistake. Decide whether the test represents the real task. Use a '
            'turn you already have and let unrelated work continue. A result already supported by good independent evidence '
            'rarely needs another check.')
CHECKED = {'pair': 'Ask the coder for missing evidence or a correction, then judge the result yourself.',
           'three': 'Ask the researcher for an independent check when a remaining doubt could change the plan and the '
                    'researcher is available.',
           'four': 'Leave routine checks and fixes with the auditor. Ask the researcher about an independent question that '
                   'could change the plan.'}
NOTED = 'Put important warnings and decisions in a final PAIR-NOTE so the human can find them in Notes later.'
# A Codex lead writes most of its notes in progress messages, which the relay does not read: it hears so in its brief and,
# in the place of NOTED, here (decision: a-codex-lead-is-told-where-notes-are-read).
FORWARDS = ('It forwards only addressed parts of your final reply. Put important warnings and decisions there under '
            'PAIR-NOTE. Never call another agent yourself.')
CODEX_NOTED = ('Use plain progress updates. The human may miss a direct alert. Save important warnings and decisions once '
               'under `PAIR-NOTE` in your next final reply, even if you sent an alert. Leave sensitive details out.')


def noted_for(text, agent):
    """A top's first reference file for the agent it is configured to run: a Codex's says where a note is read, in the
    place of NOTED. A file of the owner's own that has no such line gets it at the end."""
    if agent != 'codex' or CODEX_NOTED in text:
        return text
    if NOTED in text:
        return text.replace(NOTED, CODEX_NOTED, 1)
    return text.rstrip('\n') + f'\n\n{CODEX_NOTED}\n'

# What each size of relay is for, in every role's first reference file and the shape's README; a shape not listed (the
# test tree) says nothing. No model names and no prices (decision: relay-sizes-and-purpose).
JUDGES = 'The orchestrator plans and judges'
VIEW = ", and takes the researcher's independent view before it settles an open choice. "
PURPOSE = {
    'pair': f'{JUDGES}. The coder takes a piece of work in a request and returns what changed and how it was checked.',
    'three': f'{JUDGES}{VIEW}The coder takes the whole plan, divides it, builds and checks it, and returns one result.',
    'four': f'{JUDGES}{VIEW}The auditor holds the plan: it gives the coder work in requests it can do reliably, checks '
            'it and settles routine fixes with the coder, so that the orchestrator hears what needs its judgement.'}
# For the plan holder under the top: a progress message can cost the top a turn; one with someone under it also checks
# before asking again.
COSTS = ('A progress message can start another turn for the orchestrator. Group routine news with your result. Send a '
         'change of direction, a risk or an update someone asked for when it matters.')
OWED = 'If someone still owes you work, check whether they have an open request before asking again.'


def purpose(topo, role=None):
    """What this size of relay is for, and for its plan holder what its progress costs; '' for a shape not listed."""
    if topo.name not in PURPOSE:
        return ''
    text = PURPOSE[topo.name]
    if role and role == topo.plan_holder:
        text += ' ' + COSTS + (' ' + OWED if topo.children(role) else '')
    return text


def beside(topo, role):
    """The lines of this role's section on what it may do beside its main job, or none."""
    given = SECTIONS.get(topo.name, ())
    found = given[topo.order.index(role)] if given else None
    if not found:
        return []
    heading, paragraphs = found
    return [f'## {heading}', '', *(line for paragraph in paragraphs for line in (paragraph, ''))]


def duty(topo, role, agent=''):
    """agent: the one the relay's top is configured to run, '' where that makes no difference (a reference file)."""
    if agent == 'codex' and role == topo.top and topo.name in CODEX_TOP:
        return CODEX_TOP[topo.name]
    children, lead = topo.children(role), topo.lead(role)
    given = DUTIES.get(topo.name, ())
    if given and given[topo.order.index(role)]:
        return given[topo.order.index(role)].format(holder=topo.plan_holder)
    them = ' and the '.join(children)
    if role == topo.top:
        text = (f'You own the job: you plan it, give work to the {them}, check what comes back, and end the relay with '
                'PAIR-DONE when the whole job is done and checked.')
        if topo.planner == role:
            text += f' A plan for the {topo.plan_holder} goes under PAIR-HANDOFF.'
        return text
    if role == topo.plan_holder:
        # Work in as few requests as can be done reliably, split for size or dependency, the finished work checked: a
        # check after every step cost a full turn of a second model per step, and is still not asked (decisions:
        # relay-texts-v4-0-3, relay-sizes-and-purpose). The pair has no plan holder.
        return (f"You hold the {lead}'s plan. Group work into as few requests as the {them} can handle reliably. Split "
                'for size or dependencies. Resolve routine fixes together. Save routine updates for the result. Flag '
                'risks, blockers and decisions early. Check the finished work against the plan and return it with '
                'PAIR-RESULT.')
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
    under = f'the question "{ask}"' if role in ASKED else 'a step'
    text = (f'For example, the {lead} writes "PAIR-REQUEST {role}" with {under} under it; you get it as request #41 and '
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
        'PAIR-REPLY #41\n  ' + (ASKED[role][1] if role in ASKED else 'Created alpha.txt.')
    return f'Two parts need a line holding only --- between them:\n  {first}\n  ---\n  PAIR-NOTE\n  The sample is from December.'
