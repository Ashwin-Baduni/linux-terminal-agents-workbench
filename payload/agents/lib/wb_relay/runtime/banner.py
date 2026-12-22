"""The question banner of a version 4 relay (Banners, part of Route4; decision: the-question-banner): one banner at a
time for the relay's most pressing open question, sent and withdrawn by a helper process of the relay's own
(banner_helper.py), which alone talks to the desktop. The relay reads the helper without waiting; a helper that cannot
send says so once and is not started again, and nothing else of the relay depends on it.

The banner shows no word of the question: it stays on screen, also over a full-screen window. Answer, or a click on
it, opens the answer box for exactly that question of exactly this relay: the identity goes with the click and the box
compares it with what it finds (decision: the-question-banner)."""
from __future__ import annotations

import json
import os
from pathlib import Path
import shlex
import subprocess
import sys

from .. import system
from ..system import Late

banner_process = Late(system, 'banner_process')
spawn = Late(system, 'spawn')

HELPER = Path(__file__).resolve().parent.parent / 'banner_helper.py'
# What the status says this release can do: the answer box may watch a question of this relay and bind a click to it.
CAPABILITY = 'watched-questions'
CLOSING_SECONDS = 2   # how long a stopping relay waits for its banner to go before it carries on


def helper_command():
    """The command that sends banners. AGENT_PAIR_BANNER names another, or 'none': no banner, and a question keeps the
    ten-second notice (the tests and the trials set it, so no relay of theirs reaches a desktop)."""
    named = os.environ.get('AGENT_PAIR_BANNER')
    if named == 'none':
        return None
    return shlex.split(named) if named else [sys.executable, str(HELPER)]


def candidate(questions, paused, seen):
    """(the question to show or None, how many others are open): a blocking one first, else the oldest; never one the
    person has clicked or dismissed; while the relay is paused only a blocking one."""
    waiting = [q for q in questions if q.state == 'open']
    offered = [q for q in waiting if q.id not in seen and (q.blocking or not paused)]
    if not offered:
        return None, 0
    return min(offered, key=lambda q: (not q.blocking, q.asked, q.id)), len(waiting) - 1


def banner_words(question, others, number):
    """The banner's title and body: who and which, never what was asked."""
    title = f'Agent relay — the {question.role} ' + ('needs you' if question.blocking else 'asks you')
    body = f'Relay {number} · Q{question.id}' if number else f'Q{question.id}'
    return title, body + (f' and {others} more' if others else '') + '. Answer shows the question.'


class Sender:
    """The relay's side of the helper: what is shown, what the person has already seen, and why nothing more is."""

    def __init__(self):
        self.command = helper_command()
        self.process, self.buffer, self.shown = None, b'', None
        self.seen = set()      # clicked, dismissed or gone: never offered again while this process runs
        self.broken = self.away = False

    @property
    def covers(self):
        return self.command is not None

    def start(self):
        try:
            self.process = banner_process(self.command)
            for stream in (self.process.stdin, self.process.stdout):
                os.set_blocking(stream.fileno(), False)
        except OSError as error:
            self.broken = True
            return f'it could not be started ({error.strerror})'
        return ''

    def tell(self, **message):
        try:
            os.write(self.process.stdin.fileno(), (json.dumps(message) + '\n').encode())
            return True
        except (OSError, ValueError):
            self.broken, self.shown = True, None
            return False

    def read(self):
        """What the helper has said since the last call: (clicks as [(key, token)], why nothing more is shown or '')."""
        if self.process is None or self.broken:
            return [], ''
        try:
            while chunk := os.read(self.process.stdout.fileno(), 65536):
                self.buffer += chunk
            ended = True
        except BlockingIOError:
            ended = False
        except OSError:
            ended = True
        clicks, why = [], ''
        *lines, self.buffer = self.buffer.split(b'\n')
        for line in lines:
            try:
                message = json.loads(line)
                event, key = message['ev'], message.get('key')
            except (ValueError, KeyError, TypeError):
                continue
            if event == 'unavailable':
                self.broken, self.shown, why = True, None, str(message.get('why') or '')
            elif event == 'gone':
                self.away, self.shown = True, None
            elif event == 'back':
                self.away = False
            elif event in ('clicked', 'dismissed', 'closed', 'failed'):
                self.seen.add(key)
                if key == self.shown:
                    self.shown = None
                if event == 'clicked':
                    clicks.append((key, str(message.get('token') or '')))
        if ended and not self.broken:
            self.broken, self.shown, why = True, None, 'the sender stopped'
        return clicks, why

    def offer(self, key, title='', body=''):
        """The banner that should be up now (key None: none). Returns why the helper could not be started, or ''."""
        if self.broken or key == self.shown:
            return ''
        if self.shown is not None:
            self.tell(op='close', key=self.shown)
            self.shown = None
        if key is None or self.away or self.broken:
            return ''
        if self.process is None:
            why = self.start()
            if why:
                return why
        if self.tell(op='show', key=key, title=title, body=body):
            self.shown = key
        return ''

    def close(self):
        """The relay stops: the helper withdraws what is up and ends at the end of its input."""
        process, self.process, self.shown = self.process, None, None
        if process is None:
            return
        for stream in (process.stdin, process.stdout):
            try:
                stream.close()
            except OSError:
                pass
        try:
            process.wait(timeout=CLOSING_SECONDS)
        except subprocess.TimeoutExpired:
            pass   # it ends itself once the service has answered


class Banners:
    def banner_tick(self):
        """After the status is saved: the clicks heard, then the banner that should be up now."""
        sender = self.banner
        if not sender.covers:
            return
        self.clicked = [child for child in self.clicked if child.poll() is None]
        clicks, why = sender.read()
        for key, token in clicks:
            self.open_answer(key, token)
        state = self.v4.state
        best, others = None, 0
        if self.status['mode'] != 'stopped' and state.life != 'stopped':
            paused = state.life == 'paused' or self.status['mode'] == 'paused'
            best, others = candidate(state.questions.values(), paused, sender.seen)
        if best is None:
            sender.offer(None)
        else:
            why = sender.offer(best.id, *banner_words(best, others, self.config.get('number'))) or why
        if why:
            self.say('No banner for questions on this desktop', 'problem', detail=why)

    def banner_close(self):
        self.banner.close()

    def relay_id(self):
        return self.config.get('id') or self.dir.name

    def open_answer(self, key, token):
        """The answer box for the question the banner showed, started without waiting on this relay's tmux server. The
        box compares what it finds with what is sent along, so a click that has gone stale opens nothing."""
        question = self.v4.state.questions.get(key)
        strip = self.config.get('relay_pane') or os.environ.get('TMUX_PANE')
        if question is None or question.state != 'open' or not strip:
            return
        expected = {'dir': str(self.dir), 'relay': self.relay_id(), 'question': key, 'by': question.role,
                    'asked': question.asked}
        env = dict(os.environ, WORKSPACE_TMUX_SOCKET=system.SOCKET, AGENT_PAIR_ANSWER=json.dumps(expected))
        env.pop('XDG_ACTIVATION_TOKEN', None)
        if token:
            env['XDG_ACTIVATION_TOKEN'] = token   # the desktop decides whether the box comes to the front
        control = os.environ.get('WORKSPACE_CONTROL') or system.HOME / '.local/bin/workspace-control'
        try:
            self.clicked.append(spawn([control, 'menu-do', strip, ',0,0', f'relay/answer/{key}'], env=env))
        except OSError as error:
            self.say('The answer box did not open', 'problem', detail=str(error.strerror))
