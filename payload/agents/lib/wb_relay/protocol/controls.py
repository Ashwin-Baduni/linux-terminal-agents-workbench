"""The texts an agent is given to keep: its brief when it joins, and the reference files it can read again. Both are
written from the topology and the registry, so every role of every shape gets them and none can teach a word the
rules do not have.

The brief is a short core, the same for every model (round 1, section 4): who is who, the role's duty, whom it can
reach, the one rule for writing a reply, one worked request and reply, how to stay quiet, that the human's talk is
private, and the path of the file with every word. The files hold the full vocabulary with legal and illegal
examples. Pure: rendering returns text; writing files is the runtime's."""
from . import notes, questions, registry, unattended
from .teaching import CHECKED, CHECKING, FORWARDS, GIVING, NOTED, beside, duty, noted_for, purpose, two_parts, \
    worked  # noqa: F401
from .types import MINUTE

FILES = ('1-who-you-are.md', '2-your-words.md', '3-examples.md', '4-when-the-relay-writes-to-you.md')
STAMP = 'Agent relay, version 4'


def fill(text, topo, role, number=41, draft='D3'):
    """An example for this role: its partners, lead and child in the placeholders; None when one cannot be filled."""
    partners, lead, children = topo.partners(role), topo.lead(role), topo.children(role)
    strangers = [r for r in topo.order if r != role and not topo.linked(role, r)]
    # {partners}: every partner, in prose only; a runnable example names one reachable receiver ({partner}).
    values = {'partner': partners[0], 'partners': ' or '.join(f'the {p}' for p in partners), 'lead': lead,
              'child': children[0] if children else None, 'self': role,
              'holder': topo.plan_holder, 'stranger': strangers[0] if strangers else None, 'number': number,
              'draft': draft, 'steps': 'gives the steps out' if topo.plan_holder and topo.children(topo.plan_holder)
              else 'does the work and checks it'}
    needed = [key for key in values if '{' + key + '}' in text]
    if any(values[key] is None for key in needed):
        return None
    return text.format(**{key: values[key] for key in needed})


def how(topo, role):
    if role in topo.leaves:
        return notes.leaf_rule(topo, role) + ' Put a line holding only --- before every further part.'
    return notes.hub_rule(topo, role) + ' Put a line holding only --- before every further part.'


# An OpenCode agent runs in a sandbox (see opencode-sandbox), so it cannot fetch, install or reach anything outside its
# folder. These notes teach both sides the one convention for that, as the legacy pair's brief did (pair_text.py
# SANDBOX_SELF and SANDBOX_OTHER): a line starting NEED: asks a linked agent with full access to do it. Only the
# mechanics differ here: whom the line goes to in a topology, the human when no linked agent can help, and the hosts
# the human allowed (opencode-sandbox's allowed-hosts).
SANDBOX_SELF = (
    'You run inside a sandbox. You can read and write only {folder} (the project folder). There is no sudo and no '
    'other folder, drive, browser or key, and the only network is HTTPS to your model and the hosts the human '
    'allowed. A blocked network step says "blocked by opencode-sandbox". A path outside this folder, or a link in it '
    'that points outside, is hidden, not missing, even though the error says "No such file": run `sandbox-info PATH` '
    'to check, and `sandbox-info` alone to see the limits and the links that point outside. Do not look for '
    'workarounds. When you need something outside, such as a file from elsewhere, a download or package install, a '
    'root command or another web host, do everything else you can first, then {ask}')
SANDBOX_ASK = {
    True: 'end your message to the {helper} with a line starting `NEED:` that says exactly what, why, and where in '
          'this folder to put it. The {helper} ({name}) has full access and will answer.',
    False: 'end your reply with a PAIR-NOTE whose text starts with `NEED:` and says exactly what, why, and where in '
           'this folder to put it. Every agent you can reach is sandboxed too, so the human answers.'}
SANDBOX_OTHER = (
    '{who} {runs} inside a sandbox: {each} sees only {folder}, with no sudo, drives, keys or browser, and {its} only '
    'network is {its} model gateway and the hosts the human allowed. A line starting `NEED:` in {its} message to you '
    'asks for something only you can do. Do it yourself (download, install, run a command) and put the result in '
    '{folder}, then tell {it} where; if you cannot or should not, say why. A file kept outside the folder may be there '
    'on purpose, because it is private or too big: do not copy it in just because it was asked for. Do the step that '
    'needs it yourself, or give a small harmless excerpt, or ask the human with PAIR-ASK. Never copy in anything '
    'private (keys, tokens, browser data, the memory folder): the folder\'s content goes to a third-party model. Never '
    'widen {its} network (`~/.config/opencode-sandbox/allowed-hosts`) unless the human said so; fetch things yourself '
    'instead. {Its} blocked requests are logged in `~/.local/state/opencode-sandbox/proxy.log`.')


def sandbox_note(topo, role, members, folder, sandboxed):
    """The note on sandboxed members for this role's brief, or ''. To a sandboxed role: its limits, and the NEED: line
    for the first linked role with full access (its lead first), or for the human when it has none. To a role with full
    access: how to answer the NEED: lines of the sandboxed roles linked to it."""
    partners = topo.partners(role)
    if role in sandboxed:
        helpers = [p for p in partners if p not in sandboxed]
        ask = SANDBOX_ASK[False]
        if helpers:
            ask = SANDBOX_ASK[True].format(helper=helpers[0], name=members[helpers[0]])
        return SANDBOX_SELF.format(folder=folder, ask=ask)
    asking = [p for p in partners if p in sandboxed]
    if not asking:
        return ''
    one = len(asking) == 1
    who = 'The ' + ' and the '.join(f'{p} ({members[p]})' for p in asking)
    return SANDBOX_OTHER.format(who=who, runs='runs' if one else 'run', each='it' if one else 'each', its='its' if one
                                else 'their', it='it' if one else 'them', Its='Its' if one else 'Their', folder=folder)


# Which choices a member settles itself and which wait for the human: the one line on how to work a brief carries,
# since it decides what reaches the human through the relay (rule 9's exception; decision: relay-texts-v4-0-8).
CHOICES = ('Within your task, technical choices are yours to settle: use the notes, a quick reversible test or advice '
           'from {partners}. Destructive, outward-facing or hard-to-undo actions wait for the human\'s approval.')
CHOICES_FILE = (
    'Within your task, a choice between technical options belongs to the agents: the project\'s notes and decision '
    'records, a quick test that can be undone, or a second view from {partners} through the relay can usually settle '
    'it. The relay is there to keep the job moving while the human is away, and a question that waits for them can '
    'hold it for hours.\n\n'
    'What only the human can give, and approval for anything destructive, outward-facing or hard to undo, stays with '
    'them. When the human writes to you directly, answer and ask directly. On a relay turn, if other work can '
    'continue, ask with PAIR-ASK and a question ending in `?`, and leave the affected action pending until it is '
    'approved: asking is not approval, and neither is a partner\'s agreement or a question nobody answered.')
CHOICES_TOP = ' If the whole job needs the human before it can go on, use PAIR-STUCK.'
CHOICES_WORKER = ' If you are blocked, ask the {lead} for help with PAIR-REQUEST {lead}.'


def choices(topo, role):
    """The reference file's section on choices, for this role: the top stops the relay with PAIR-STUCK, every other
    role asks its one lead."""
    return fill(CHOICES_FILE + (CHOICES_TOP if role == topo.top else CHOICES_WORKER), topo, role)


def brief(topo, role, members, folder, status_command, controls, agents=None, sandboxed=frozenset(), top_agent=''):
    """The text typed to a member when it joins. members: {role: pane name}; agents: {role: 'Claude'} or None;
    controls: the shape's reference folder, as the relay pinned it at start (<root>/v4/<shape>, the folder files()
    renders); the role's own files are in <controls>/<role>/. sandboxed: the roles whose agent runs in a sandbox
    (OpenCode); for them and the roles linked to them the brief adds sandbox_note(), and with none it adds nothing.
    top_agent: the top's configured agent; codex alone changes a text: in that role's brief, its duty line and the
    sentence on what the relay forwards."""
    team = '\n'.join(f'  - {members[r]}' + (f' ({agents[r]})' if agents else '') + f': {r}' + (' ← you' if r == role else '')
                     for r in topo.order)
    partners = topo.partners(role)
    reach = ' and the '.join(partners)
    words = ', '.join(f'PAIR-{w.name}' for w in registry.usable(topo, role))
    note = sandbox_note(topo, role, members, folder, sandboxed)
    forwards = FORWARDS if top_agent == 'codex' and role == topo.top else (
        'It copies the parts of your final reply to the agents they are addressed to, so you never call another agent '
        'yourself.')
    return (f'A relay connects {topo.count_word} agents working on one job in {folder}. {forwards}\n{team}\n\n'
            f'You are the {role.upper()}. {duty(topo, role, top_agent)} You can reach the {reach}.\n\n'
            f'{how(topo, role)}\n{worked(topo, role)}\n{two_parts(topo, role)}\n'
            f'Nothing to send: PAIR-NOTHING alone, no text under it. Your words: {words}.\n\n'
            # U1 and U2 (decision: relay-texts-v4-0-4): what a delivery holds, as the relay types it; one reachable
            # receiver in the example; a mention of a word in backticks, so the reader never takes it for a header.
            'Each relay message starts with a sender bracket. A delivery can end with an action hint. When the human '
            f'types to you, your answer stays with them. To share a part, use PAIR-FYI {partners[0]}. In prose, put '
            'control words in backticks.\n'
            f'{fill(CHOICES, topo, role)}\n'
            f'Every word, with examples: {controls}/{role}/2-your-words.md. `{status_command}` shows who '
            'holds what.\nUse PAIR-WAIT only for a job you started. Plan a check-in, avoid kill timeouts and make sure '
            'failures reach you. Never shut down the computer (others may be working) or start another agent (every '
            'agent must stay visible).' + (f'\n\n{note}' if note else '')
            + '\n\nReply READY.')


def handshake(topo, role):
    """The short text typed to a member whose full brief is its system prompt (a member the relay launched with
    brief() as its instructions): which role it holds, and the READY that joins the relay."""
    return (f'{STAMP}: you are the {role.upper()} in this relay of {topo.count_word} agents. Your brief is in your '
            'instructions; follow it, and never start another agent or shut down the computer. Reply READY.')


# --- the reference files ----------------------------------------------------------------------------------------------------
def who_you_are(topo, role):
    chain = ' → '.join(topo.levels(role)[2:])   # after its holder twice: the leads above it, then the human
    # What this size of relay is for comes after the duty, the same for every role of the shape; the test tree has none
    # (decision: relay-sizes-and-purpose).
    why = purpose(topo, role)
    lines = [f'# {role.capitalize()}: who you are in the relay', '', f'{STAMP}, a relay of {topo.count_word} agents: '
             + ', '.join(topo.order) + '.', '', duty(topo, role), '',
             *(['## What this relay is for', '', why, ''] if why else []),
             *(top_sections(topo) if role == topo.top else beside(topo, role)),
             'You can reach: ' + ', '.join(f'the {p}' for p in topo.partners(role)) + '. Anyone else is reached through them.',
             '', '## Who helps when something is stuck', '',
             f'When an item you hold does not move, the relay asks you twice, then: {chain}. It tells them the item, the '
             'time and what it saw, never your words to anyone else. Once it has told the human, the relay stops.', '',
             '## The human', '',
             'What the human types to you is private: your answer stays with them. Only parts you address on purpose '
             'leave such a turn.', '', '## Choices', '', choices(topo, role), '', '## What the relay does itself', '',
             # Every clause as the code behaves: the switch is the Workspace menu's row, the power-off waits for every
             # relay, a countdown and the save; the refusal is the Workspace's hook (decision: relay-power-off-guard).
             'The human decides whether the PC goes off, with the switch "Shut down the PC when relays finish". The '
             'relay then powers it off itself, once no relay is still working, after a countdown and the Workspace '
             'save. So a power-off, a restart, a suspend and that switch are never yours. A Claude agent in a Workspace '
             'pane has such a command refused while its relay runs; for every other agent the rule holds all the same. '
             'Agents are started by the human or the relay, in panes the human can see, so you start none.']
    return '\n'.join(lines) + '\n'


def top_sections(topo):
    """The sections of the top's own first file, for every agent (decision: rules-revision-11): how it gives work out,
    how it checks what arrives, and what to do before it ends. It asks the member that gives a view of its own, in the pair the only one."""
    children = topo.children(topo.top)
    asked = next((c for c in children if c != topo.plan_holder), children[0])
    check = 'an independent check' if topo.plan_holder else 'a check'
    giving = ('Give out work that is ready before starting a long step yourself. Assignments are queued when your final reply '
              'ends. Keep the decisions, integration and independent checks the task needs from you.')
    blocked = ('If a directive blocks an outcome the human expects, say so in your first reply, or in a PAIR-NOTE on a relay '
               'turn. Explain what is missing and what can still proceed. Keep every gate and approval in force. Never invent '
               'work to fill the time.')
    arrives = ['## Checking work as it arrives', '', CHECKING, '', CHECKED[topo.name], '', NOTED, ''] \
        if topo.name in CHECKED else []
    return ['## Giving out work', '', ' '.join(t for t in (giving, GIVING.get(topo.name)) if t), '', blocked, '',
            *arrives, '## Before you end', '',
            'Check what the human asked for and any conditions they gave for finishing. If they asked for sustained work and '
            'you may finish early, consider what useful work still fits their instructions. If unsure, ask the '
            f'{asked} for {check}. Use a check already returned if it covers this. If nothing useful remains, report what '
            'you checked and why you stopped.', '']


def your_words(topo, role):
    lines = [f'# Your words ({role})', '', how(topo, role), '']
    for word in registry.usable(topo, role):
        summary = fill(word.summary, topo, role) or word.summary.replace('{', '').replace('}', '')
        more = [text for who, text in word.more if registry.ROLE_NOTES[who](topo, role)]
        lines += [f'## PAIR-{word.name}', '', ' '.join([summary, *more]), '']
        examples = [fill(text, topo, role) for _, text in word.legal]
        for text in [t for t in examples if t]:
            lines += ['```', text, '```', '']
        wrong = [(fill(text, topo, role), code) for _, text, code in word.illegal]
        for text, code in [(t, c) for t, c in wrong if t]:
            lines += ['Not like this (the relay holds it):', '```', text, '```', registry.FAULTS[code], '']
    return '\n'.join(lines)


def examples(topo, role):
    lines = [f'# Examples ({role})', '', worked(topo, role), '']
    partner = topo.partners(role)[0]
    # The wait stands alone: text above it travels only from a member with nobody under it, as progress to its lead. A
    # role whose worked example gives #41 out waits on a number of its own (decision: relay-sizes-and-purpose).
    number = 40 if topo.children(role) else 41
    lines += ['Two parts in one reply, one for an agent and one for the human:', '```',
              f'PAIR-FYI {partner}\nThe input has 40 rows.\n---\nPAIR-NOTE\nI used the December sample.', '```', '',
              f'Suppose you hold #{number} and your own import is still running.', '```', f'PAIR-WAIT #{number} 40m',
              '```', 'For a quiet check-in, send the wait alone. Put any reason below it.'
              + ('' if topo.children(role) else f' Plain text above it can reach the {topo.lead(role)} as progress.'), '']
    return '\n'.join(lines)


def relay_writes(topo, role):
    lines = [f'# When the relay writes to you ({role})', '',
             'Each message starts with a bracket: [sender · pane → you · pane · what it is]. "request #41 · a reply is '
             'expected" opens work for you; "reply to your request #41" closes yours; "progress on #41" leaves it open.', '',
             'Several messages may come in one delivery, each under its own bracket. Repairs, urgent messages and '
             'recovery notes can come first.', '',
             '## The relay\'s own notes', '',
             '- **Your reply was held**: nothing of it was delivered. It is a draft with a number (D3). To resend it, put '
             'PAIR-DRAFT D3 alone on the first line, then a line holding only ---, then the complete corrected reply; '
             'PAIR-DRAFT D3 drop on a line of its own gives it up. An ID alone cannot mark a draft resent, and another success does not '
             'resolve it. A draft that had no header comes with the three lines that send it as it was. A reply or '
             'result held only because a wait named the item it closes is also settled when you send that reply '
             'again alone, with its number and the same words, and no wait.',
             '- **Check-in on #41**: you hold #41 and the relay sees no current activity for it; a job of yours may '
             'still run, so check before restarting work. Finish it, or PAIR-WAIT #41 with the time.',
             '- **About #41** after an error, after the human talked to you or after your conversation was cleared: '
             '#41 is still yours.',
             '- **Your PAIR-WAIT is over**: report, or wait again with the time the job still needs.',
             '- **Request #41 withdrawn**: stop, and say in one line what you had already changed.',
             '- **(Relay: ...)** under a message: a remark, such as an item someone accepted.',
             '- **Relay reminder** after your conversation was compacted: what you hold now and where your words are.',
             # The wait alarm's numbers, from the constants (unattended.py).
             f'- **A wait alarm on #41** (it has renewed its PAIR-WAIT), about an item you gave out: its holder '
             f'answered {unattended.ALARM_WAKES} or more wakes with another wait, and no new report reached you for '
             f'{int(unattended.ALARM_QUIET // MINUTE)} minutes or more. Check the job with its holder. The relay says '
             'this once per item.',
             # The ordinary question's timeout (questions.py; decision: rules-revision-4).
             f'- **Q2 had no answer after {int(questions.LIMIT // MINUTE)} minutes**: your PAIR-ASK timed out after '
             f'{int(questions.LIMIT // MINUTE)} minutes of running relay time. Continue within the permission you have. '
             'Record your choice or what you left pending with PAIR-NOTE Q2 alone on its line and a short reason below. '
             'A later answer still reaches you: follow it.']
    if role in topo.hubs:
        lines.append('- **About the worker** (an escalation): an item below you has not moved. It names the item, the '
                     'holder and the time. Ask for an update with PAIR-REQUEST to the holder, or to the agent between '
                     'you, and name the item in its text; withdraw it with PAIR-CANCEL only if you issued it; or raise '
                     'it.')
    if role == topo.top:  # only the top ends the relay (finish.py; decision: relay-finish-v4-0-6)
        lines.append('- **Before PAIR-DONE**: your PAIR-DONE was judged after the rest of your reply, which was applied; '
                     'what is still open is listed by ids and roles. Resolve it, or repeat PAIR-DONE in your reply to that '
                     'note to end with it unfinished; a bare PAIR-DONE keeps your summary. If the note says your ending '
                     'waits, nothing you send gives that up: you hear once when it clears.')
        lines.append('- **The PC waits for this relay**: the PC is set to shut down, and the work you gave out has all '
                     'closed. If the whole job is finished, end with PAIR-DONE; if work remains, continue it; if you need '
                     'the human, ask with PAIR-STUCK.')
    if role == topo.top:  # only the top may say PAIR-STUCK, so only it gets this notice (unattended.expire)
        lines.append(f'- **Your question #3 was not answered** while the PC was set to shut down '
                     f'({int(unattended.QUESTION_LIMIT // MINUTE)} minutes after you asked, or after the shutdown was '
                     'switched on if that came later). It gives no permission: go on only within the permission you '
                     'already have and record each assumption with PAIR-NOTE, or end with PAIR-DONE saying what is left. '
                     'A late answer still reaches you, headed "late answer to your question": follow it. PAIR-STUCK again '
                     'stops the relay as stuck, but only while this notice stands: a late answer, the shutdown switched '
                     'off, or any other valid reply from you ends it, and a later PAIR-STUCK is then a new question. '
                     'Typing in a pane leaves a relay question open; an explicit answer closes it.')
    return '\n'.join(lines) + '\n'


def files(topo, top_agent=''):
    """{path under v4/<shape>/: text} for every role of this topology, and its README. top_agent: as in brief(); a
    Codex top's first file says its own words on notes. The shared folder is written without them."""
    why = purpose(topo)
    out = {'README.md': f'# {STAMP}: the {topo.name} relay\n\n' + (f'{why}\n\n' if why else '') + 'One folder per role: '
                        + ', '.join(topo.order) + '. Read your own folder; the files are written from the relay\'s rules '
                        'and change only with them.\n'}
    for role in topo.order:
        for name, render in zip(FILES, (who_you_are, your_words, examples, relay_writes)):
            out[f'{role}/{name}'] = render(topo, role)
    out[f'{topo.top}/{FILES[0]}'] = noted_for(out[f'{topo.top}/{FILES[0]}'], top_agent)
    return out
