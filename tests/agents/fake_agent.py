#!/usr/bin/env python3
"""A stand-in for the Claude or Codex TUI, so the relay can be tested without tokens.

It is launched with the same arguments agent-pair gives the real agents, finds the
hook command in them, reads keystrokes and bracketed pastes from its terminal, and on
Enter calls the hook exactly as the real agents do (UserPromptSubmit, then Stop).
Started with --settings it behaves like Claude Code; otherwise like Codex: Esc is reported
as Interrupt, and a failed turn calls no hook at all and shows a "■" line instead.

Behaviour comes from the FAKE_PLAN environment variable (JSON), or fake-plan.json in the agent's folder:
  orchestrator: list of replies, used in order (the last one repeats)
  coder:        reply template; {first_line} is the instruction's first line
  coder_script: reply templates used in order instead (the last one repeats)
  delay:        seconds to "think" before replying (default 0.3)
  ignore_first_enter: the first Enter is dropped, like a TUI that was still busy
  exit_after:   {role: n} exits after n replies
  no_files:     the coder changes no files
  no_stop:      {role: n} the nth reply never calls the Stop hook, like a turn cut short with Esc
  hang:         {role: [n, ...]} those replies freeze with a spinner until Esc, like a hung command
These count prompts received (1-based), failed ones included:
  fail:         {role: {n: error}} that prompt's turn stops on an API error (Claude Code's error name)
  work:         {role: {n: {"seconds": s, "spinner": bool}}} that turn calls tools for s seconds
                before replying, with a spinner that never changes, or with no spinner at all
  compact:      {role: [n, ...]} the conversation is compacted during that turn, as auto-compact does
  helpers:      {role: {n: seconds}} after that turn, background helpers (Claude subagents) keep calling
                tools for that long while the conversation waits at its prompt; their hook events carry
                agent_id, a transcript of their own, and end with a helper's API error
  background:   {role: {n: [task, ...]}} that turn's Stop lists these running background tasks (Claude)
  wake:         {role: {n: seconds}} that long after that turn, a <task-notification> starts a turn by itself,
                as a Claude does when its background work finishes
  cron:         {role: {n: {"seconds": s, "prompt": p}}} that turn's Stop lists a check-in it scheduled itself,
                which starts a turn with the plain prompt p after s seconds
  crash_after:  {role: n} the agent is killed after its nth reply, with no session end (a crash, the OOM killer)
  crash_in:     {role: n} the agent is killed in the middle of the turn of its nth prompt
Tool calls print the hook's output: a message slipped in next to a tool result is recorded as "context".
Started with --resume ID (Claude) or resume ... ID (Codex), it carries on that session and records "resumed".
Typed commands: /clear, /compact and /quit report the session events the real agents do.
"""
import json
import os
from pathlib import Path
import re
import signal
import subprocess
import sys
import termios
import threading
import time
import tty
import uuid

# A pair-launched agent knows its role from agent-pair; one that joins later is told by the test (FAKE_ROLE).
ROLE = os.environ.get('AGENT_PAIR_ROLE') or os.environ.get('FAKE_ROLE', 'coder')
PLAN = json.loads(os.environ.get('FAKE_PLAN', '{}'))
# Pairs sharing one tmux server share its environment, so a plan for one pair can come from its folder instead.
if os.path.isfile('fake-plan.json'):
    PLAN = json.loads(open('fake-plan.json').read())
CLAUDE = '--settings' in sys.argv
RESUMED = (sys.argv[sys.argv.index('--resume') + 1] if '--resume' in sys.argv else
           sys.argv[-1] if len(sys.argv) > 1 and sys.argv[1] == 'resume' else None)
SESSION = RESUMED or str(uuid.uuid4())
LOCK = threading.RLock()  # Turns the agent starts by itself must not run inside another turn.
RELAYED = re.compile(r'\[(orchestrator|coder|relay) → (orchestrator|coder)')
# What the real Codex shows for a failed turn, by Claude Code's error name.
CODEX_ERRORS = {'rate_limit': "You've hit your usage limit. Upgrade to Pro or try again at 3:05 AM.",
                'model_not_found': '{"type":"error","status":400,"error":{"type":"invalid_request_error","message":"The model is not supported."}}'}


def hook_command(args):
    if '--settings' in args:
        settings = json.loads(args[args.index('--settings') + 1])
        return settings['hooks']['Stop'][0]['hooks'][0]['command']
    for arg in args:
        match = re.match(r'hooks\.Stop=.*command=("(?:[^"\\]|\\.)*")', arg)
        if match:
            return json.loads(match.group(1))
    raise SystemExit('fake agent: no hook command in arguments')


HOOK = hook_command(sys.argv[1:])
LOG = Path(os.environ.get('FAKE_LOG') or os.environ.get('AGENT_PAIR_DIR', '.')) / f'fake-{ROLE}.jsonl'


def call_hook(event, **fields):
    payload = {'hook_event_name': event, 'session_id': SESSION, 'model': 'fake-' + ROLE, **fields}
    result = subprocess.run(HOOK, shell=True, input=json.dumps(payload), text=True, check=False, capture_output=True)
    try:
        context = json.loads(result.stdout)['hookSpecificOutput']['additionalContext']
    except (ValueError, KeyError, TypeError):
        return
    if not fields.get('agent_id'):
        record('context', context)


def record(kind, text):
    with LOG.open('a') as file:
        file.write(json.dumps({'kind': kind, 'text': text}) + '\n')


def run_helpers(seconds):
    """Background helpers at work, as a real Claude's subagents report themselves to its hooks."""
    record('helpers', 'start')
    helper = {'agent_id': 'helper-1', 'agent_type': 'general-purpose', 'transcript_path': '/tmp/fake-helper-transcript.jsonl'}
    deadline = time.monotonic() + seconds
    while time.monotonic() < deadline:
        call_hook('PreToolUse', tool_name='Bash', **helper)
        time.sleep(0.25)
        call_hook('PostToolUse', tool_name='Bash', **helper)
        time.sleep(0.25)
    call_hook('StopFailure', error='rate_limit', last_assistant_message='API Error: rate_limit', **helper)
    record('helpers', 'end')


def show(text):
    print('\r\n' + text.replace('\n', '\r\n') + '\r\n› ', end='', flush=True)


replies = work = received = 0


def planned(name):
    return PLAN.get(name, {}).get(ROLE, {}).get(str(received))


def reply_to(prompt):
    with LOCK:
        turn(prompt)


def later(seconds, prompt):
    """A turn the agent starts by itself: a finished background task, or a check-in it scheduled."""
    def start():
        time.sleep(seconds)
        print('\r\n' + prompt.splitlines()[0][:60] + '\r\n', end='', flush=True)
        reply_to(prompt)
    threading.Thread(target=start, daemon=True).start()


def turn(prompt):
    global replies, work, received
    received += 1
    record('prompt', prompt)
    call_hook('UserPromptSubmit', prompt=prompt)
    if replies + 1 in PLAN.get('hang', {}).get(ROLE, []):
        print('\r\n✻ Hanging… (1s · running a command)', end='', flush=True)
        while os.read(0, 1) != b'\x1b':
            pass  # Frozen until Esc, which ends the turn without a Stop hook, as both agents do.
        replies += 1
        record('reply', '(interrupted)')
        # The spinner line goes, as in the real agents; Codex says so with a "■" line and its Interrupt hook.
        print('\r\x1b[2K' + ('⎿ Interrupted' if CLAUDE else '■ Conversation interrupted - tell the model what to do '
                             'differently.') + '\r\n› ', end='', flush=True)
        if not CLAUDE:
            call_hook('Interrupt')
        return
    if PLAN.get('crash_in', {}).get(ROLE) == received and not RESUMED:
        os.kill(os.getpid(), signal.SIGKILL)
    if received in PLAN.get('compact', {}).get(ROLE, []):
        call_hook('SessionStart', source='compact')
    busy = planned('work')
    if busy:
        if busy.get('spinner'):
            print('\r\n✻ Running tests… (2m 10s · esc to interrupt)', end='', flush=True)  # Never changes.
        deadline = time.monotonic() + busy['seconds']
        while time.monotonic() < deadline:
            call_hook('PreToolUse', tool_name='Bash')
            time.sleep(0.5)
            call_hook('PostToolUse', tool_name='Bash')
            time.sleep(0.5)
        print('\r\x1b[2K', end='', flush=True)
    time.sleep(PLAN.get('delay', 0.3))
    error = planned('fail')
    if error:
        record('reply', '(error: ' + error + ')')
        if CLAUDE:
            text = f'API Error: {error}'
            show('● ' + text)
            call_hook('StopFailure', error=error, last_assistant_message=text)
        else:
            show('■ ' + CODEX_ERRORS.get(error, 'stream disconnected before completion: error sending request'))
        return
    # The relay's setup text: "[relay → coder · setup" (legacy) or "[relay → coder · Agent 2 · setup]" (version 4,
    # whose brackets name the pane too).
    if 'READY' in prompt and re.match(r'\[relay → \w+(?: · [^\]·\n]+)? · setup', prompt.lstrip()):
        answer = 'READY'
    elif ROLE == 'orchestrator':
        script = PLAN.get('orchestrator', ['Step 1: create a.txt', 'Step 2: create b.txt', 'All verified.\nPAIR-DONE'])
        answer = script[min(replies, len(script) - 1)]
    else:
        first = next((line for line in prompt.split('\n\n', 1)[-1].splitlines() if line.strip()), '')
        if not PLAN.get('no_files'):
            Path(f'coder-step-{replies + 1}.txt').write_text(first + '\n')
        script = PLAN.get('coder_script') or [PLAN.get('coder', 'Done: {first_line}. Tests pass.')]
        answer = script[min(work, len(script) - 1)].format(first_line=first)
        work += 1
    replies += 1
    show('● ' + answer)
    record('reply', answer)
    extra = {}
    if CLAUDE and planned('background'):
        extra['background_tasks'] = [{'id': f'task-{i}', 'type': 'subagent', 'status': 'running', 'description': task}
                                     for i, task in enumerate(planned('background'))]
    cron = planned('cron')
    if CLAUDE and cron:
        extra['session_crons'] = [{'id': 'cron-1', 'schedule': '* * * * *', 'recurring': False, 'prompt': cron['prompt']}]
    if PLAN.get('no_stop', {}).get(ROLE) != replies:
        call_hook('Stop', last_assistant_message=answer, **extra)
    if planned('wake'):
        later(planned('wake'), '<task-notification>\n<task-id>fake-task</task-id>\n<status>completed</status>\n'
                               '<summary>Background work finished</summary>\n</task-notification>')
    if cron:
        later(cron['seconds'], cron['prompt'])
    if PLAN.get('crash_after', {}).get(ROLE) == replies and not RESUMED:
        os.kill(os.getpid(), signal.SIGKILL)  # No session end: as a crash or the out-of-memory killer leaves it.
    helpers = planned('helpers')
    if helpers:
        print('\r\n✻ Waiting for 1 background agent to finish\r\n› ', end='', flush=True)
        threading.Thread(target=run_helpers, args=(helpers,), daemon=True).start()
    if PLAN.get('exit_after', {}).get(ROLE) == replies:
        raise SystemExit(0)


def command(name):
    """Slash commands start no turn: they report session events, as the real agents do."""
    global SESSION
    record('command', name)
    if name == '/clear':
        call_hook('SessionEnd', reason='clear')
        SESSION = str(uuid.uuid4())
        call_hook('SessionStart', source='clear')
        show('(conversation cleared)')
    elif name == '/compact':
        call_hook('SessionStart', source='compact')
        show('(conversation compacted)')
    elif name == '/quit':
        call_hook('SessionEnd', reason='prompt_input_exit' if CLAUDE else 'other')
        raise SystemExit(0)


class Screen:
    """The fake's input box, drawn like the client's at the foot of the screen (Claude: "❯" and a no-break space
    between two borders; Codex: "›" on a band of its own background, no borders, as in the frames saved from the real
    client), so the relay's guard on typing reads it as it reads the real one: a paste of
    three or more line breaks is a numbered label in Claude, one of more than 1,000 characters a label in Codex, others
    shown as typed; Enter empties it. The transcript scrolls above it."""

    def __init__(self, real):
        self.real, self.shown, self.chips, self.top = real, '', 0, None
        self.said, self.sized = '', None

    def size(self):
        try:
            found = os.get_terminal_size(self.real.fileno())
            return found.columns, found.lines
        except OSError:
            return 80, 24

    def write(self, text):
        width, height = self.size()
        foot = height - 2 - len(self.rows(width, height))   # the box's top border; the transcript scrolls above it
        self.said = (self.said + text)[-20000:]
        self.real.write(f'\x1b[1;{foot - 1}r\x1b[{foot - 1};1H' + text)
        self.draw()

    def flush(self):
        self.real.flush()

    def fileno(self):
        return self.real.fileno()

    def pasted(self, text):
        if CLAUDE and text.count('\n') >= 3:
            self.chips += 1
            self.shown += f"[Pasted text #{self.chips} +{text.count(chr(10))} lines]"
        elif not CLAUDE and len(text) > 1000:
            self.shown += f'[Pasted Content {len(text)} chars]'
        else:
            self.shown += text.replace('\t', '    ' if CLAUDE else ' ')
        self.draw()

    def typed(self, text):
        self.shown += text
        self.draw()

    def clear(self):
        self.shown = ''
        self.draw()

    def rows(self, width, height):
        if not CLAUDE:
            return self.folded(width - 3)[-max(1, height - 6):]
        room, rows = max(10, width - 2), []
        for line in self.shown.split('\n'):
            while len(line) > room:
                rows.append(line[:room])
                line = line[room:]
            rows.append(line)
        return rows[-max(1, height - 6):]   # a box taller than the pane loses its first rows, as Codex's does

    def folded(self, room):
        """The box's text as Codex lays it out: words on a row while they fit, and a blank row after a full one."""
        rows = []
        for line in self.shown.split('\n'):
            row = None
            for word in line.split(' '):
                if row is None:
                    row = word
                elif len(row) + 1 + len(word) <= room:
                    row += ' ' + word
                else:
                    rows.append(row)
                    row = word
                while len(row) > room:
                    rows.append(row[:room])
                    row = row[room:]
            rows.append(row)
            if len(row) == room:
                rows.append('')
        return rows

    def draw(self):
        width, height = self.size()
        rows = self.rows(width, height)
        mark = '❯\xa0' if CLAUDE else '› '
        first = height - 1 - len(rows)
        top, self.top = min(first - 1, self.top or first - 1), first - 1   # a box that shrank leaves no stale rows
        resized, self.sized = self.sized not in (None, (width, height)), (width, height)
        out = f'\x1b[1;{first - 2}r' + ''.join(f'\x1b[{row};1H\x1b[2K' for row in range(1 if resized else max(1, top),
                                                                                    height + 1))
        if resized:   # tmux moved the old rows: the screen is drawn whole again, as the clients do, or a box stays behind
            lines = self.said.split('\n')[-max(1, first - 2):]
            out += f'\x1b[{max(1, first - 1 - len(lines))};1H' + '\n'.join(lines)
        if CLAUDE:
            out += f'\x1b[{first - 1};1H' + '─' * width
            for i, row in enumerate(rows):
                out += f'\x1b[{first + i};1H' + (mark if i == 0 else '  ') + row
            out += f'\x1b[{height - 1};1H' + '─' * width + f'\x1b[{height};1H  ? for shortcuts'
        else:
            band, blank = '\x1b[48;2;30;30;30m', ' ' * width
            out += f'\x1b[{first - 1};1H{band}{blank}\x1b[0m'
            for i, row in enumerate(rows):
                pad = ' ' * max(0, width - 2 - len(row))
                if i == 0 and not self.shown:
                    row, pad = '\x1b[2mAsk Codex to do anything\x1b[22m', ' ' * max(0, width - 26)
                start = '\x1b[1m›\x1b[22m ' if i == 0 else '  '
                out += f'\x1b[{first + i};1H{band}{start}{row}{pad}\x1b[0m'
            out += f'\x1b[{height - 1};1H{band}{blank}\x1b[0m\x1b[{height};1H  a made-up model · ~/a-made-up-folder'
        out += f'\x1b[{height - 2};{3 + len(rows[-1])}H'
        self.real.write(out)
        self.real.flush()

    def leave(self):
        """On exit the box goes, as the clients' own input area does, so what the shell shows next is the shell's."""
        width, height = self.size()
        first = height - 1 - len(self.rows(width, height))
        self.real.write('\x1b[r' + ''.join(f'\x1b[{row};1H\x1b[2K' for row in range(first - 1, height + 1))
                        + f'\x1b[{first - 1};1H')
        self.real.flush()


def main():
    sys.stdout = screen = Screen(sys.stdout)
    # A pane split or resized after the start: the box is drawn again at the new foot, as the real clients do.
    signal.signal(signal.SIGWINCH, lambda *_: screen.write(''))
    initial = sys.argv[-1] if RELAYED.match(sys.argv[-1]) else ''
    print(f'fake {ROLE} agent ready\r\n› ', end='', flush=True)
    if RESUMED:
        record('resumed', RESUMED)
    call_hook('SessionStart', source='resume' if RESUMED else 'startup')
    if initial:
        reply_to(initial)
    old = termios.tcgetattr(0)
    tty.setraw(0)
    sys.stdout.write('\x1b[?2004h')  # Ask for bracketed paste, like the real TUIs.
    sys.stdout.flush()
    composer, pasting, buffer, enters, start = b'', False, b'', 0, 0
    try:
        while True:
            buffer += os.read(0, 65536)
            while buffer:
                if buffer.startswith(b'\x1b[200~'):
                    pasting, buffer, start = True, buffer[6:], len(composer)
                elif buffer.startswith(b'\x1b[201~'):
                    pasting, buffer = False, buffer[6:]
                    screen.pasted(composer[start:].decode('utf-8', 'replace'))
                elif buffer[:1] == b'\x1b' and len(buffer) < 6:
                    break  # Wait for the rest of a possible paste marker.
                elif buffer[:1] in (b'\r', b'\n') and pasting:
                    composer, buffer = composer + b'\n', buffer[1:]  # tmux pastes newlines as CR.
                elif buffer[:1] in (b'\r', b'\n'):
                    buffer = buffer[1:]
                    enters += 1
                    if PLAN.get('ignore_first_enter') and enters == 1:
                        continue
                    screen.clear()
                    if composer.strip():
                        # Without the line breaks the relay adds at a text's end to make it a label: no words of its own.
                        prompt, composer = composer.decode('utf-8', 'replace').rstrip('\n'), b''
                        if prompt.strip() in ('/clear', '/compact', '/quit'):
                            command(prompt.strip())
                        else:
                            reply_to(prompt)
                elif buffer[:1] == b'\x03':
                    return
                else:
                    composer, buffer = composer + buffer[:1], buffer[1:]
                    if not pasting:
                        screen.typed(composer[-1:].decode('utf-8', 'replace'))
    finally:
        screen.leave()
        termios.tcsetattr(0, termios.TCSADRAIN, old)


if __name__ == '__main__':
    main()
