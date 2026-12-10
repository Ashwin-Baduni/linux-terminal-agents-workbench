#!/usr/bin/env python3
"""Four-agent relay, version 3: what each agent is told. One table feeds both the brief the relay types into an
agent's chat (brief()) and the reference files an agent can read again when it has forgotten a rule (write():
$AGENT_PAIR_CONTROLS/<role>/, by default ~/.local/share/agent-pair/relay-controls/<role>/: small models forget
which word to use in a long task; one folder per role so an agent opens only its own). So the brief and the files
cannot disagree. The relay writes them when a version-3 relay starts.
Run: python3 controls.py [OUT_FOLDER] to write the files."""
import os
import sys
from pathlib import Path

AGENT = {'orchestrator': 'Agent 1', 'researcher': 'Agent 2', 'auditor': 'Agent 3', 'coder': 'Agent 4'}
LEAD = {'coder': 'auditor', 'researcher': 'orchestrator', 'auditor': 'orchestrator'}
SENDER = {'coder': 'auditor', 'researcher': 'orchestrator', 'auditor': 'orchestrator', 'orchestrator': 'auditor'}  # Who mostly writes to it.
PARTNERS = {'orchestrator': ['researcher', 'auditor'], 'researcher': ['orchestrator'], 'auditor': ['orchestrator', 'coder'],
            'coder': ['auditor']}
STAMP = 'Four-agent relay, version 3 · written by the relay (v3/controls.py) · do not edit by hand'
# Where the reference files go: a setting, so it can be any folder the agents may read.
CONTROLS = Path(os.environ.get('AGENT_PAIR_CONTROLS') or Path.home() / '.local/share/agent-pair/relay-controls')

DUTY = {
    'orchestrator': 'You own the job. You plan it (with the researcher when you want a second opinion), give the auditor a '
                    'plan, answer its questions, judge its result, and end the relay with PAIR-DONE (a note for the human does not end '
                    'it). You never write code and you never '
                    'reach the coder directly: anything for the coder goes to the auditor, who passes it on. You are also '
                    'the last backup: when an agent below you is stuck and its lead cannot solve it, the relay comes to you.',
    'researcher': 'You research and check for the orchestrator, your only partner. You answer what it asks.',
    'auditor': 'You run the orchestrator\'s plan with the coder: one small, exact step at a time, checking each report. '
               'You never write code. When the coder is stuck the relay tells you first.',
    'coder': 'You do the steps the auditor gives you and report what you did and how you checked it. The auditor is your '
             'only partner.',
}


def bracket(sender, to, what):
    start = 'relay' if sender == 'relay' else 'human' if sender == 'human' else f'{sender} · {AGENT[sender]}'
    return f'[{start} → {to} · {AGENT[to]} · {what}]'


def block(typed, receiver, header, body, note):
    got = (header + '\n\n' + body) if header else body
    return ('You type:\n\n```\n' + typed + '\n```\n\n' + receiver + ':\n\n```\n' + got + '\n```\n\n' + note + '\n')


# word -> (who may use it, when, what the relay does)
WORDS = {
    'PAIR-REQUEST': ('everyone', 'You need work or an answer from a direct partner.',
                     'It gets a number (#41) and stays on the relay\'s list until that partner answers. You may go quiet: '
                     'no timer, no waiting word. The relay brings the answer to you.'),
    'PAIR-REPLY': ('whoever was asked', 'You answer a request you were given (its bracket says "request #41"). Send it when '
                                        'you have the answer, not to say that you have started.',
                   'The answer goes to whoever asked and the request closes. Nobody owes an acknowledgement. Write the '
                   'number (PAIR-REPLY #41) only when you hold more than one request. A plan is never closed by PAIR-REPLY, and '
                   'a reply sent while you still wait for work you asked for under that request is delivered as an update: the '
                   'request stays open.'),
    'PAIR-FYI': ('everyone', 'You only inform a direct partner: a correction, a go-ahead, a confirmation, progress.',
                 'It is delivered. Nothing opens and nothing closes; no reply is expected.'),
    'PAIR-HANDOFF': ('orchestrator', 'You give the auditor a complete plan to run with the coder.',
                     'The plan gets a number and stays open until the auditor sends PAIR-RESULT. A second PAIR-HANDOFF while '
                     'a plan is open replaces it; the relay asks you once to confirm.'),
    'PAIR-RESULT': ('auditor', 'The plan is done and you have checked it. This part is its result.',
                    'The result goes to the orchestrator and the plan closes. Only PAIR-RESULT closes a plan.'),
    'PAIR-CANCEL': ('whoever asked', 'You withdraw a request you made (PAIR-CANCEL #41).',
                    'If it was not delivered yet, your partner never sees it. Otherwise your partner is told to stop and say '
                    'what it already did.'),
    'PAIR-NOTE': ('everyone', 'The human should read this later. You carry on.',
                  'Saved with the time and your name. No agent sees it.'),
    'PAIR-ASK': ('everyone', 'A real question for the human (it ends with a question mark) that does not stop you. You carry '
                             'on. For status or a remark use PAIR-NOTE.',
                 'Saved with the time and your name. The human\'s answer comes back to you. The human may be away for hours: '
                 'if you cannot go on without the answer, ask your lead instead.'),
    'PAIR-STUCK': ('orchestrator', 'The job cannot go on without the human.',
                   'The work waits for the human. If the PC is set to shut down, you are asked after 30 minutes to decide '
                   'alone.'),
    'PAIR-WAIT': ('everyone', 'A command or job that YOU started is still running (PAIR-WAIT 20m).',
                  'Nobody gets anything. The relay wakes you at that time to check your job. Never use it to wait for '
                  'another agent.'),
    'PAIR-DONE': ('orchestrator', 'The whole job is finished and checked.',
                  'The relay ends. If a plan or a request is still open the relay lists it and asks once.'),
}
ROLE_WORDS = {
    'orchestrator': ['PAIR-REQUEST', 'PAIR-HANDOFF', 'PAIR-REPLY', 'PAIR-FYI', 'PAIR-CANCEL', 'PAIR-ASK', 'PAIR-STUCK',
                     'PAIR-DONE', 'PAIR-NOTE', 'PAIR-WAIT'],
    'auditor': ['PAIR-REQUEST', 'PAIR-RESULT', 'PAIR-REPLY', 'PAIR-FYI', 'PAIR-CANCEL', 'PAIR-ASK', 'PAIR-NOTE', 'PAIR-WAIT'],
    'researcher': ['PAIR-REQUEST', 'PAIR-CANCEL', 'PAIR-ASK', 'PAIR-NOTE', 'PAIR-WAIT'],
    'coder': ['PAIR-REQUEST', 'PAIR-CANCEL', 'PAIR-ASK', 'PAIR-NOTE', 'PAIR-WAIT'],
}

EXAMPLES = {
    'orchestrator': [
        ('Give the auditor a plan',
         block('PAIR-HANDOFF\nPlan: 1. the coder creates alpha.txt\n2. the coder creates beta.txt\nCheck each file, then send me the result.',
               'The auditor gets', bracket('orchestrator', 'auditor', 'plan #12 · it stays open until your PAIR-RESULT'),
               'Plan: 1. the coder creates alpha.txt\n2. the coder creates beta.txt\nCheck each file, then send me the result.',
               'You may now go quiet. The result comes back headed "result of plan #12".')),
        ('Ask the researcher for a second opinion while the auditor and coder keep working',
         block('PAIR-REQUEST researcher\nIs a rate limit per site or per stream safer here? Give me the reason.',
               'The researcher gets', bracket('orchestrator', 'researcher', 'request #43 · a reply is expected'),
               'Is a rate limit per site or per stream safer here? Give me the reason.',
               'Nobody is stopped. Its answer arrives headed "reply to your request #43".')),
        ('Answer one of two questions from the auditor',
         block('PAIR-REPLY #32\nThe threshold is 0.75.',
               'The auditor gets', bracket('orchestrator', 'auditor', 'reply to your request #32'),
               'The threshold is 0.75.',
               '#32 closes. Its other question, #31, stays open and is still yours to answer.')),
        ('Tell the auditor something that needs no answer',
         block('PAIR-FYI auditor\nUse the December sample from now on.',
               'The auditor gets', bracket('orchestrator', 'auditor', 'FYI · no reply expected'),
               'Use the December sample from now on.', 'Nothing opens or closes.')),
        ('Get a message to the coder',
         block('PAIR-REQUEST auditor\nPlease give the coder this step: run the loader on the three samples.',
               'The auditor gets', bracket('orchestrator', 'auditor', 'request #44 · a reply is expected'),
               'Please give the coder this step: run the loader on the three samples.',
               'You have no link to the coder. PAIR-REQUEST coder is refused; the auditor passes things on.')),
        ('Two parts in one reply',
         block('PAIR-REPLY #32\nThe threshold is 0.75.\n---\nPAIR-NOTE\nI chose 0.75 because the night frames are noisy.',
               'The auditor gets only the first part; the note is saved for the human', '', '(two separate deliveries)',
               'A line with only --- stands before every further part.')),
        ('Finish',
         block('PAIR-DONE\nBoth files are built and checked. Nothing is open.',
               'Every agent gets', '[relay → auditor · Agent 3]', 'The relay is off: the orchestrator ended it with PAIR-DONE.',
               'The human gets your summary.')),
    ],
    'auditor': [
        ('Give the coder one step',
         block('PAIR-REQUEST coder\nCreate alpha.txt with the text "hello".\nReport the path and what cat shows.',
               'The coder gets', bracket('auditor', 'coder', 'request #41 · a reply is expected'),
               'Create alpha.txt with the text "hello".\nReport the path and what cat shows.',
               'You may go quiet. Its report arrives headed "reply to your request #41".')),
        ('One reply, three receivers',
         block('PAIR-REQUEST coder\nCreate alpha.txt with the text "hello".\n---\nPAIR-REQUEST orchestrator\nIs the rate limit per site or per stream?\n---\nPAIR-NOTE\nPart two waits on a decision.',
               'The coder gets only the first part, the orchestrator only the second, the human the note', '',
               '(three separate deliveries, each under its own bracket)',
               'A line with only --- stands before every further part.')),
        ('Confirm that a plan arrived, without closing it',
         block('PAIR-FYI orchestrator\nPlan received. Starting with step 1.',
               'The orchestrator gets', bracket('auditor', 'orchestrator', 'FYI · no reply expected'),
               'Plan received. Starting with step 1.',
               'The plan stays open. (PAIR-REPLY under a plan is also delivered and also leaves the plan open.)')),
        ('Return the finished plan',
         block('PAIR-RESULT\nBoth files exist. I checked each with cat.\nOpen point: none.',
               'The orchestrator gets', bracket('auditor', 'orchestrator', 'result of plan #12'),
               'Both files exist. I checked each with cat.\nOpen point: none.',
               'Plan #12 closes. Only PAIR-RESULT does that.')),
        ('Answer a question the coder asked',
         block('PAIR-REPLY #42\nUse /proj/data.',
               'The coder gets', bracket('auditor', 'coder', 'reply to your request #42'),
               'Use /proj/data.', '#42 closes; the coder carries on with its step.')),
        ('Nothing to say right now',
         block('Nothing to send.',
               'Nobody gets anything', '', '(no delivery)',
               'Text with no header reaches nobody. Keep it to a few words: a longer header-less reply makes the relay ask '
               'whether you forgot the header.')),
    ],
    'coder': [
        ('Report a finished step',
         block('Created /proj/alpha.txt.\ncat shows: hello',
               'The auditor gets', bracket('coder', 'auditor', 'reply to your request #41'),
               'Created /proj/alpha.txt.\ncat shows: hello',
               'Plain text is your report. No word is needed. #41 closes.')),
        ('Ask the auditor something you need in order to finish',
         block('PAIR-REQUEST auditor\nWhich folder: /proj or /proj/data?',
               'The auditor gets', bracket('coder', 'auditor', 'request #42 · a reply is expected'),
               'Which folder: /proj or /proj/data?',
               'Your step #41 stays open. The answer arrives headed "reply to your request #42".')),
        ('A long job of your own is running',
         block('Started the test suite in the background.\nPAIR-WAIT 20m',
               'The auditor gets your first line as progress; in 20 minutes the relay writes to you',
               bracket('relay', 'coder', 'your PAIR-WAIT is over'),
               'Check your job. Report, or PAIR-WAIT again while it still runs.',
               'Never use PAIR-WAIT to wait for the auditor: just report, and its next message comes to you.')),
        ('Tell the human something',
         block('Created /proj/alpha.txt.\n---\nPAIR-NOTE\nThe tests are slow: four minutes a run.',
               'The auditor gets the report; the note is saved for the human', '', '(two separate deliveries)',
               'A line with only --- stands before every further part.')),
    ],
    'researcher': [
        ('Answer the orchestrator',
         block('Per site is safer: one busy stream cannot starve the others. Source: the vendor guide, section 4.',
               'The orchestrator gets', bracket('researcher', 'orchestrator', 'reply to your request #43'),
               'Per site is safer: one busy stream cannot starve the others. Source: the vendor guide, section 4.',
               'Plain text is your answer. No word is needed. #43 closes.')),
        ('Ask the orchestrator something you need in order to finish',
         block('PAIR-REQUEST orchestrator\nDo you mean the limit in the loader or in the uploader?',
               'The orchestrator gets', bracket('researcher', 'orchestrator', 'request #44 · a reply is expected'),
               'Do you mean the limit in the loader or in the uploader?',
               'Your job #43 stays open. The answer arrives headed "reply to your request #44".')),
        ('A long job of your own is running',
         block('The download is running; first findings: the limit is documented per site.\nPAIR-WAIT 30m',
               'The orchestrator gets your first line as progress; in 30 minutes the relay writes to you',
               bracket('relay', 'researcher', 'your PAIR-WAIT is over'),
               'Check your job. Report, or PAIR-WAIT again while it still runs.',
               'Never use PAIR-WAIT to wait for the orchestrator.')),
    ],
}


def who_you_are(role):
    partners = PARTNERS[role]
    lines = [f'# {role.title()}: who you are in the relay', '', STAMP, '',
             'A relay connects four agents working on one job. It copies the parts of your final reply to the right agent; '
             'you never start or call another agent yourself.', '',
             '| Pane | Role |', '|---|---|'] + [f'| {AGENT[r]} | {r}' + (' (you)' if r == role else '') + ' |' for r in AGENT] + [
             '', 'Links: orchestrator ↔ researcher, orchestrator ↔ auditor, auditor ↔ coder. No other link exists.', '',
             f'**You can reach:** {" and ".join("the " + p for p in partners)}.' + (
                 '' if role in ('orchestrator',) else f' Everything else goes through the {LEAD[role]}.'), '',
             DUTY[role], '',
             '## Who helps when something is stuck', '',
             'The relay asks a quiet agent after 5 minutes and again after 10. At 15 minutes it tells that agent\'s lead '
             '(coder → auditor, researcher → orchestrator, auditor → orchestrator). At 20 minutes the next level up. The '
             'orchestrator is the last backup; if it cannot solve it either, the relay stops and leaves a note for the human '
             '(and the PC powers off if the human switched that on). No agent ever shuts the computer down itself.',
             '', '## The human', '',
             'The human can type into your pane at any time. That talk is private: your plain answer stays with them. To '
             'pass something on, put it under a header.', '',
             'Other files in this folder: `2-your-words.md`, `3-examples.md`, `4-when-the-relay-writes-to-you.md`.']
    return '\n'.join(lines) + '\n'


def your_words(role):
    leaf = role in ('coder', 'researcher')
    lines = [f'# {role.title()}: the words you may use', '', STAMP, '']
    if leaf:
        lines += [f'**Most of the time you need no word.** Your plain text goes to the {LEAD[role]} as your answer to the '
                  'request you were given.', '']
    else:
        lines += ['**Every part of your reply needs a header.** Text under no header reaches nobody: that is how you stay '
                  'quiet (a few words such as "Nothing to send." are enough).', '']
    lines += ['A part is a header on its own line with the text under it (or `HEADER: short text` on one line). Put a line '
              'with only `---` before every further part. Headers inside quotes or code fences do not count.', '',
              '| Word | Use it when | The relay then |', '|---|---|---|']
    for word in ROLE_WORDS[role]:
        who, when, then = WORDS[word]
        name = word
        if word == 'PAIR-REQUEST' and leaf:
            when = f'You need an answer from the {LEAD[role]} before you can finish. Your own step stays open.'
        if word in ('PAIR-REQUEST', 'PAIR-FYI'):
            name = ' / '.join(f'{word} {p}' for p in PARTNERS[role])
        elif word == 'PAIR-WAIT':
            name = 'PAIR-WAIT 20m'
        elif word == 'PAIR-CANCEL':
            name = 'PAIR-CANCEL #41'
        lines.append(f'| `{name}` | {when} | {then} |')
    others = [w for w, (who, _, _) in WORDS.items() if w not in ROLE_WORDS[role] and who in ('orchestrator', 'auditor')]
    lines += ['', '**Not your words:** ' + ', '.join(f'`{w}`' for w in others) + '. If you write one, nothing is sent and the '
              'relay tells you which words are yours.', '']
    if leaf:
        lines += [f'`PAIR-REPLY` and `PAIR-FYI {LEAD[role]}` also work for you, but plain text does the same.', '']
    lines += [
              '## Waiting', '',
              'Waiting for another agent needs no word and no timer. Send your part and end your turn; the relay brings the '
              'answer and watches that the other agent is working. `PAIR-WAIT` is only for a job you started yourself.']
    return '\n'.join(lines) + '\n'


def examples(role):
    lines = [f'# {role.title()}: examples', '', STAMP, '',
             'Left out of each example: your own thinking. Only the end of your turn is shown, exactly as typed, and what '
             'the relay then types into the other chat.', '']
    for title, body in EXAMPLES[role]:
        lines += ['## ' + title, '', body]
    return '\n'.join(lines) + '\n'


def relay_writes(role):
    partners = ' or '.join(PARTNERS[role])
    lines = [f'# {role.title()}: when the relay writes to you', '', STAMP, '',
             'Every message you get starts with a bracket. Read it left to right:', '',
             '```', bracket(SENDER[role], role, 'request #41 · a reply is expected'), '```', '',
             f'- `{SENDER[role]} · {AGENT[SENDER[role]]}` who sent it', f'- `→ {role} · {AGENT[role]}` who gets it: you, and only you',
             '- `request #41` what it is, and its number on the relay\'s list',
             '- `a reply is expected` what the sender now waits for', '',
             '| The bracket says | It means | What you do |', '|---|---|---|',
             '| `request #41 · a reply is expected` | Someone needs work or an answer from you. | Do it and answer' + (
                 ' in plain text.' if role in ('coder', 'researcher') else ' with `PAIR-REPLY`.') + ' |',
             '| `reply to your request #41` | The answer to something you asked. | Use it. You owe nothing back. |',
             '| `FYI · no reply expected` | Information only. | Use it. A short quiet turn is fine. |']
    if role == 'auditor':
        lines.append('| `plan #12 · it stays open until your PAIR-RESULT` | A plan to run with the coder. | Give the coder steps; '
                     'when all is done and checked, send `PAIR-RESULT`. |')
    if role == 'orchestrator':
        lines.append('| `result of plan #12` | The auditor finished the plan. | Judge it; hand off the next plan or end with '
                     '`PAIR-DONE`. |')
    lines += ['| `[human → … · answer to your question]` | The human answered your `PAIR-ASK`. | Carry on with it. |',
              '| `[relay → …]` | The relay itself, never another agent. | See below. |', '',
              '## What the relay says, and the way out', '',
              '| The relay writes | Why | Do this |', '|---|---|---|',
              '| "Nothing was sent: …" | Your reply had a fault (no such link, a word that is not yours, an empty part). | Fix '
              'that one thing and send the whole reply again. |',
              '| "Your last reply had no header, so nobody received it." | ' + (
                  'You wrote more than a few words under no header.' if role in ('orchestrator', 'auditor') else
                  'Your reply could not be matched to a request.') + f' | Send it again under its header ({partners}), or reply with '
              'only the header to send your last text as it is. If it was for nobody, answer with one word. |',
              '| "Are you OK on #41? You hold it and nothing is running." | You have been quiet for 5 minutes with open work. | '
              'Answer the request, ask for what you need (`PAIR-REQUEST`), or `PAIR-WAIT 20m` if a job of your own is running. '
              '"Still working" does not count as progress. |',
              '| "also queued for you: 1 from the auditor" | More messages wait behind this one. | Nothing: they come one at a '
              'time. |',
              '| "The human paused the work." | A pause. | Write the short checkpoint it asks for and start nothing new. |', '',
              '## Mistakes small models make here', '',
              '- Closing a plan by accident: only `PAIR-RESULT` closes a plan.' if role == 'auditor' else
              '- Sending a question as a new plan: a question for the auditor is `PAIR-REQUEST auditor`, not `PAIR-HANDOFF`.'
              if role == 'orchestrator' else '- Using `PAIR-WAIT` to wait for your lead: just report.',
              '- Writing a note for the human without `PAIR-NOTE` above it.',
              '- Putting text above the first header: it reaches nobody.',
              '- Forgetting the `---` line between two parts.']
    return '\n'.join(lines) + '\n'


README = f"""# Relay controls: what each agent may type, and what it gets

{STAMP}

For the four-agent relay (orchestrator, researcher, auditor, coder). The relay's brief tells each agent its role and
points to its folder here, so an agent that has forgotten a rule in a long job can read it again. An agent opens only
its own folder:

| Role | Folder |
|---|---|
| Orchestrator | `orchestrator/` |
| Researcher | `researcher/` |
| Auditor | `auditor/` |
| Coder | `coder/` |

Each folder holds the same four files:

1. `1-who-you-are.md` · your role, who you can reach, who helps when something is stuck
2. `2-your-words.md` · the words you may use, each with when to use it and what the relay then does
3. `3-examples.md` · what you type and what the other agent gets, case by case
4. `4-when-the-relay-writes-to-you.md` · how to read the bracket on a message, what the relay's notes mean, common mistakes

These rules are version 3 of the four-agent relay. They apply to a relay whose brief names this folder; a two-agent
relay, or an older four-agent relay, follows its own brief.
"""


def files():
    """{relative path: text} of the whole reference folder."""
    out = {'README.md': README}
    for role in AGENT:
        out[f'{role}/1-who-you-are.md'] = who_you_are(role)
        out[f'{role}/2-your-words.md'] = your_words(role)
        out[f'{role}/3-examples.md'] = examples(role)
        out[f'{role}/4-when-the-relay-writes-to-you.md'] = relay_writes(role)
    return out


def write(out=None):
    """Write the reference folder; returns the paths that changed."""
    out = Path(out or CONTROLS)
    changed = []
    for name, text in files().items():
        path = out / name
        if not path.exists() or path.read_text() != text:
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(text)
            changed.append(str(path))
    return changed


def brief(role, members, folder, status_command='agent-pair status', controls=None):
    """The brief the relay types into an agent's chat when it joins: who is who, its role, its words, how to read a
    message, and where to look a rule up again. members: {role: 'Agent 3 (Claude)'}."""
    controls = Path(controls or CONTROLS)
    leaf = role in ('coder', 'researcher')
    team = '\n'.join(f'  - {members.get(r, AGENT[r])}: {r}' + (' ← you' if r == role else '') for r in AGENT)
    rows = []
    for word in ROLE_WORDS[role]:
        _, when, _ = WORDS[word]
        name = word
        if word == 'PAIR-REQUEST' and leaf:
            when = f'You need an answer from the {LEAD[role]} before you can finish; your own step stays open.'
        if word in ('PAIR-REQUEST', 'PAIR-FYI'):
            name = ' / '.join(f'{word} {p}' for p in PARTNERS[role])
        elif word == 'PAIR-WAIT':
            name = 'PAIR-WAIT 20m'
        elif word == 'PAIR-CANCEL':
            name = 'PAIR-CANCEL #41'
        rows.append(f'  {name}: {when}')
    if leaf:
        how = (f'Report in plain text: your reply goes to the {LEAD[role]} as your answer to the request you were given; no '
               'word is needed. These exist for the other cases, each as a header on its own line with its text under it:')
    else:
        how = ('Every part of your reply needs a header on its own line, with its text under it (or `HEADER: short text` on '
               'one line). Put a line holding only --- before every further part. One reply may hold parts for different '
               'receivers; each part goes only to its receiver. Text under no header reaches nobody: to stay quiet, write a '
               'few words such as "Nothing to send." Your headers:')
    example = EXAMPLES[role][1 if role == 'auditor' else 0][1].split('```')[1].strip()
    return (f'A relay connects four agents working on one job in {folder}. It copies the parts of your final reply to the '
            'right agent. You never start or call another agent yourself, and your own messaging tools do not reach the '
            f'others.\n{team}\n'
            'Links: orchestrator ↔ researcher, orchestrator ↔ auditor, auditor ↔ coder. No other link exists: the '
            'orchestrator reaches the coder only through the auditor.\n\n'
            f'You are the {role.upper()}. {DUTY[role]}\n\n{how}\n' + '\n'.join(rows) + '\n\n'
            'Example of the end of a turn:\n' + example + '\n\n'
            'Every message you get starts with a bracket that says who sent it, to whom, and what it is, for example '
            f'{bracket(SENDER[role], role, "request #41 · a reply is expected")}. The number is that request on the '
            "relay's list. A bracket starting [relay is the relay itself; a message with no bracket is the human, and your "
            'answer to them stays with them.\n'
            'Waiting for another agent needs no word and no timer: send your part and end your turn; the relay brings the '
            'answer and watches that the other agent is working. PAIR-WAIT is only for a job you started yourself.\n'
            f'If you forget a rule, read {controls}/{role}/2-your-words.md (examples and what the relay\'s notes mean are '
            f'in the same folder). `{status_command}` shows who holds what.\n'
            'Background work: plan a check-in rather than a timeout that kills it, make sure failures reach you, restart '
            'only clear stalls. Never shut down the computer or start another agent.')


if __name__ == '__main__':
    print('changed:', write(sys.argv[1] if len(sys.argv) > 1 else None) or 'nothing')
