"""How a version 4 relay's question reaches the person (Banners, part of Route4; decision: the-question-banner). As the
relay is set, the answer box opens by itself (box.py, the default), or one banner at a time shows the most pressing
open question, or the ten-second notice does (strip.py).

The banner is sent and withdrawn by a helper process of the relay's own (banner_helper.py), which alone talks to the
desktop. The relay reads the helper without waiting; a helper that cannot send says so once and is not started again,
and nothing else of the relay depends on it.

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
from ..legacy.grammar import question_line
from ..system import Late
from . import box

banner_process = Late(system, 'banner_process')
spawn = Late(system, 'spawn')
notify = Late(system, 'notify')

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

    def __init__(self, log=None):
        self.command = helper_command() if box.question_mode() == 'banner' else None
        self.log = log         # where the helper's error output goes
        self.process, self.buffer, self.shown, self.words = None, b'', None, ()
        self.seen = set()      # clicked, dismissed or gone: never offered again while this process runs
        self.broken = self.away = False

    @property
    def covers(self):
        return self.command is not None

    def start(self):
        try:
            self.process = banner_process(self.command, self.log)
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
        """The banner that should be up now (key None: none), shown again when its words change. Returns why the helper
        could not be started, or ''."""
        if self.broken or (key, title, body) == (self.shown, *self.words):
            return ''
        if self.shown not in (None, key):
            self.tell(op='close', key=self.shown)
            self.shown = None
        if key is None or self.away or self.broken:
            return ''
        if self.process is None:
            why = self.start()
            if why:
                return why
        if self.tell(op='show', key=key, title=title, body=body):
            self.shown, self.words = key, (title, body)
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
    def question_covered(self):
        """Whether an open question reaches the person some other way than the ten-second notice."""
        return self.banner.covers or self.opener.covers

    def banner_tick(self):
        """After the status is saved: the box that opens by itself; else the clicks heard, then the banner that should
        be up now."""
        self.clicked = [child for child in self.clicked if child.poll() is None]
        if self.opener.mode == 'box':
            self.box_tick()
            return
        sender = self.banner
        if not sender.covers:
            return
        clicks, why = sender.read()
        for key, token in clicks:
            self.open_answer(key, token)
        best, others = self.pressing(sender.seen)
        if best is None:
            sender.offer(None)
            sender.words = ()
        else:
            why = sender.offer(best.id, *banner_words(best, others, self.config.get('number'))) or why
        if why:
            self.say('No banner for questions on this desktop', 'problem', detail=why)

    def pressing(self, seen):
        """candidate() of this relay's open questions; none once it has stopped."""
        state = self.v4.state
        if self.status['mode'] == 'stopped' or state.life == 'stopped':
            return None, 0
        paused = state.life == 'paused' or self.status['mode'] == 'paused'
        return candidate(state.questions.values(), paused, seen)

    def box_tick(self):
        """The answer box for the most pressing open question, opened once, at a pause in his input and never while
        another answer box is in front of him."""
        opener = self.opener
        why = opener.collect()
        if why:
            self.no_box(why)
        if not opener.covers or opener.child is not None:
            return
        best, _ = self.pressing(opener.done)
        if best is None:
            opener.drop_reading()
            opener.waiting = None
            return
        opener.wait_for(best.id)
        if box.was_shown(self.relay_id(), best.id):
            opener.done.add(best.id)   # its box has been in front of him
        elif not box.screen_reachable():
            self.no_box('this relay has no screen to open it on')
        elif not (self.config.get('relay_pane') or os.environ.get('TMUX_PANE')):
            self.no_box('this relay has no strip to open it from')
        else:
            self.open_when_free(best.id)

    def open_when_free(self, key):
        """Opens the box once no other is in front of him and he has paused. A box for this question that is open or
        starting is waited for in silence; any other is named in the strip, once."""
        opener = self.opener
        try:
            own = box.lock_taken(box.question_file(self.relay_id(), key, 'lock'))
            other = not own and (box.lock_taken(box.OPENING_LOCK) or box.lock_taken(box.BOXES_LOCK))
        except OSError as error:
            self.no_box(f'its lock files cannot be used: {error.strerror}')
            return
        if own or other:
            opener.drop_reading()    # his input is read afresh once that box has gone
            if other and opener.behind != key:
                opener.behind = key
                self.say(f'Q{key} is waiting for another answer box to close')
        elif opener.quiet():
            self.open_answer(key, '', opened=True)

    def no_box(self, why):
        """The box cannot be opened here: said once, and every open question gets the ten-second notice it did not get,
        as do the questions after it."""
        self.opener.failed = True
        self.opener.drop_reading()
        self.say('The answer box does not open by itself here', 'problem', detail=why)
        for question in self.v4.state.questions.values():
            if question.state == 'open':
                wants = 'needs you' if question.blocking else 'has a question'
                notify(f'Agent relay — the {question.role} {wants}', question_line(question.text)[:300])

    def banner_close(self):
        self.banner.close()
        self.opener.drop_reading()

    def relay_id(self):
        return self.config.get('id') or self.dir.name

    def open_answer(self, key, token, opened=False):
        """The answer box for one question, started without waiting on this relay's tmux server: for a click on its
        banner, or by itself (opened). The box compares what it finds with what is sent along, so a start that has gone
        stale opens nothing."""
        question = self.v4.state.questions.get(key)
        strip = self.config.get('relay_pane') or os.environ.get('TMUX_PANE')
        if question is None or question.state != 'open' or not strip:
            return
        expected = {'dir': str(self.dir), 'relay': self.relay_id(), 'question': key, 'by': question.role,
                    'asked': question.asked, **({'opened': True} if opened else {})}
        env = dict(os.environ, WORKSPACE_TMUX_SOCKET=system.SOCKET, AGENT_PAIR_ANSWER=json.dumps(expected))
        env.pop('XDG_ACTIVATION_TOKEN', None)
        if token:
            env['XDG_ACTIVATION_TOKEN'] = token   # the desktop decides whether the box comes to the front
        control = os.environ.get('WORKSPACE_CONTROL') or system.HOME / '.local/bin/workspace-control'
        try:
            child = spawn([control, 'menu-do', strip, ',0,0', f'relay/answer/{key}'], env=env)
        except OSError as error:
            if opened:
                self.no_box(str(error.strerror))
            else:
                self.say('The answer box did not open', 'problem', detail=str(error.strerror))
            return
        if opened:
            self.opener.child = (key, child)
        else:
            self.clicked.append(child)
