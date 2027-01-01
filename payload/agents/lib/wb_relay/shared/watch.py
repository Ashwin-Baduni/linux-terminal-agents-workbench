"""The relay's watcher of a joined Codex (CodexWatch): Codex started without the relay's hooks reports its turns
through its shared app server or, on its own, through its session file; the watcher turns those into the same
events the hooks write."""
from __future__ import annotations

import json
import re

from .. import system
from ..system import Late, conversation, heartbeat, screen_error, workspace, write_event
from .grammar import RELAYED, error_name

codex_server = Late(system, 'codex_server')
time = Late(system, 'time')
tmux = Late(system, 'tmux')


# --- watching a joined Codex ------------------------------------------------

THREAD_ID = re.compile(r'[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}')
# The lines of a Codex session file that tell how its turns go; any other line is skipped unread.
SESSION_MARKS = (b'"task_started"', b'"item_completed"', b'"task_complete"', b'"turn_aborted"')
SESSION_ITEM = {'type': 'item'}  # A step of a turn the relay only counts, as a sign of life.
# The error replies that prove Codex did not take a steer: its core declines with each before it queues the input. The
# code alone proves nothing (one failure after queueing answers with it too), so the words must match whole; any other
# error is unknown (decision: a-refused-urgent-message-is-sent-again).
STEER_REFUSED = -32600
STEER_REFUSALS = (('no-active-turn', re.compile(r'no active turn to steer')),
                  ('turn-changed', re.compile(r'expected active turn id `[^`]*` but found `[^`]*`')),
                  ('review-turn', re.compile(r'cannot steer a review turn')),
                  ('compact-turn', re.compile(r'cannot steer a compact turn')))


def refusal(error):
    """The short reason a steer's error reply proves the text was not taken, or '' when it proves nothing."""
    if not isinstance(error, dict) or error.get('code') != STEER_REFUSED:
        return ''
    said = str(error.get('message') or '')
    return next((why for why, pattern in STEER_REFUSALS if pattern.fullmatch(said)), '')


def turn_text(turn, kind):
    items = [item for item in turn.get('items', []) if item.get('type') == kind]
    if kind == 'userMessage':
        return '\n'.join(part.get('text', '') for item in items for part in item.get('content', []) if part.get('type') == 'text')
    final = [item for item in items if item.get('phase') == 'final_answer'] or items
    return final[-1].get('text', '') if final else ''


class CodexWatch:
    """Turn events for a joined Codex: it was not started with the pair hooks. A Codex on its own (started with -c
    options, as a reopened workspace starts it) writes its session file itself, and the relay reads that file:
    Codex's shared server may not even be running then (after a restart), and it showed such a Codex's
    running turn as interrupted. Any other Codex keeps its conversation on the shared server."""
    def __init__(self, relay, role):
        self.relay, self.role = relay, role
        self.token = relay.config['roles'][role]['token']
        found = relay.status.setdefault('threads', {}).get(role) or {}
        self.api, self.thread, self.seen, self.start = None, found.get('id'), {}, found.get('start', 0)
        self.next, self.since, self.warned = 0, None, False
        self.failing, self.unreachable_warned = None, False  # Since when Codex's shared server has not answered.
        self.items, self.compactions = {}, set()
        self.active = None  # The turn in progress, which an urgent message can join.
        self.files = {}  # Session files read so far: path → how far, and the turns found.
        self.unread = {}  # Turn id → when it was first seen without its message.
        self.said = {}  # Turn id → how many of its messages the relay has seen.
        self.steered = {}  # Turn id → the texts the relay's own steer added to it, each to be seen once as an input.

    @staticmethod
    def inputs(turn):
        """Each input of the turn, in order, as (its text, how many of its parts are not text): '' for an input with no
        text (an image alone), so every input counts whatever it holds, and an image beside a text is never lost."""
        return [('\n'.join(part.get('text', '') for part in item.get('content', []) if part.get('type') == 'text'),
                 sum(1 for part in item.get('content', []) if part.get('type') != 'text'))
                for item in turn.get('items', []) if item.get('type') == 'userMessage']

    @classmethod
    def user_messages(cls, turn):
        return [text for text, _ in cls.inputs(turn)]

    def poll(self):
        if not self.relay.setup_sent[self.role] or time.monotonic() < self.next:
            return
        self.next = time.monotonic() + 1.0
        self.since = self.since or time.time()
        if self.poll_file():
            self.failing, self.unreachable_warned = None, False
            return
        try:
            if self.api is None:
                self.api = codex_server()
            if not self.thread:
                self.find()
            if not self.thread:
                if not self.warned and time.time() - self.since > 30:
                    self.warned = True
                    self.relay.say(f"Cannot find the {self.role}'s Codex conversation on Codex's shared server, so its "
                                   'replies cannot be relayed. Check that the brief reached its pane.', 'problem')
                return
            turns = self.api.request('thread/turns/list', {'threadId': self.thread, 'limit': 4, 'itemsView': 'full'})['data']
            self.failing, self.unreachable_warned = None, False
            self.consider(sorted(turns, key=lambda t: t.get('startedAt') or 0))
        except (OSError, ImportError, ValueError, KeyError):  # ImportError: the Workspace is not installed.
            if self.api:
                self.api.close()
            self.api = None
            self.failing = self.failing or time.time()
            if not self.unreachable_warned and time.time() - self.failing > 30:
                self.unreachable_warned = True  # It used to fail silently.
                self.relay.say(f"Cannot reach Codex's shared server, so the {self.role}'s replies cannot be read. "
                               'Any Codex started from Agents… starts it; the relay carries on once it answers.', 'problem')

    def consider(self, ordered):
        """Tell the relay what changed in the newest turns, oldest first: one started, moved on, was compacted, ended."""
        for turn in ordered:
            if (turn.get('startedAt') or 0) < self.start:
                continue  # Older than the pair: the human's own conversation.
            state, status, reply = self.seen.get(turn['id']), turn.get('status'), turn.get('reply')
            if state is None:
                given = self.user_messages(turn)
                if status == 'inProgress' and not given:   # an input with no text (an image) is one too
                    # Its message is written just after it starts: tell the relay what it was given. The shared server
                    # too lists the turn before its message (scans of real pairs: three of the human's messages, one an
                    # overnight script of 8,768 characters, were logged as empty); after 15 seconds it goes without.
                    first = self.unread.setdefault(turn['id'], time.monotonic())
                    if turn.get('file') or time.monotonic() - first < 15:
                        continue
                self.unread.pop(turn['id'], None)
                # Each input on its own, in order, before the turn's end: the first starts the turn, every other was
                # added to it (a turn first seen complete holds them all), so a delivery is never read off a prompt
                # that also holds the human's words.
                given = self.inputs(turn)
                text, others = given[0] if given else ('', 0)
                # attachments: parts that are not text (an image), which the relay never types: no receipt then. empty:
                # no input is listed yet; the first may still come, added to this turn (decision: rules-revision-11).
                self.event('UserPromptSubmit', turn['id'], prompt=text,
                           **({'attachments': others} if given else {'empty': True}))
                for index, (text, others) in enumerate(given[1:], 1):
                    self.added(turn, text, index, others)
                self.said[turn['id']] = len(self.user_messages(turn))
                state = 'started'
            else:
                # The human added to a running turn (Codex takes it in at once): logged, as nothing else records it.
                # What a turn's last look adds is read too, before its end below.
                given = self.inputs(turn)
                for index in range(self.said.get(turn['id'], len(given)), len(given)):
                    text, others = given[index]
                    self.added(turn, text, index, others)
                self.said[turn['id']] = len(given)
            items = turn.get('items', [])
            for item in items:
                if item.get('type') == 'contextCompaction' and item.get('id') not in self.compactions:
                    self.compactions.add(item.get('id'))
                    self.event('SessionStart', turn['id'], source='compact')  # As Claude Code reports a compacted conversation.
            if status == 'inProgress':
                self.active = turn['id']
            elif self.active == turn['id']:
                self.active = None
            if status == 'inProgress' and len(items) != self.items.get(turn['id']):
                self.items[turn['id']] = len(items)
                heartbeat(self.relay.dir, self.role)  # New items: the turn is moving.
            if status != 'inProgress' and state != 'stopped':
                if status == 'interrupted':
                    self.event('Interrupt', turn['id'])
                elif status == 'failed':
                    error = turn.get('error') or {}
                    info = error.get('codexErrorInfo')
                    name = info if isinstance(info, str) else next(iter(info), 'unknown') if isinstance(info, dict) else 'unknown'
                    self.event('StopFailure', turn['id'], error=name, error_details=error.get('message') or '')
                else:
                    error = screen_error(self.relay.panes[self.role]) if reply == '' else ''
                    if error:  # Ended with no reply and an error on screen: a failed turn of a Codex on its own.
                        self.event('StopFailure', turn['id'], error=error_name(error), error_details=error)
                    else:
                        self.event('Stop', turn['id'], last_assistant_message=reply or turn_text(turn, 'agentMessage'))
                state = 'stopped'
                self.items.pop(turn['id'], None)
                self.steered.pop(turn['id'], None)
            self.seen[turn['id']] = state

    def own_files(self):
        """The session files this pane's Codex has open itself: it runs on its own. None open: it uses the shared server."""
        pane = (getattr(self.relay, 'panes', None) or {}).get(self.role)
        if not pane:
            return set()
        try:
            module = workspace()
        except (OSError, ImportError, SyntaxError):
            return set()
        pid = tmux('display-message', '-p', '-t', pane, '#{pane_pid}', check=False).stdout.strip()
        if not pid.isdigit():
            return set()
        if hasattr(module, 'open_session_files'):
            return set(module.open_session_files(pid))
        found = module.open_session_file(pid)  # An older workspace controller.
        return {found} if found else set()

    def poll_file(self):
        """Read the conversation from the session file of a Codex on its own; False when its pane has none open."""
        files = self.own_files()
        if not files:
            return False
        if self.thread:
            files = [path for path in files if self.thread in path.name]
            if not files:
                return False  # It moved to another conversation: leave it to the shared server, as before.
        for path in sorted(files, key=lambda path: path.name):
            turns = self.read(path)
            if not self.thread:
                mine = [turn for turn in turns.values() if self.token in turn_text(turn, 'userMessage')]
                ids = THREAD_ID.findall(path.name)
                if not (mine and ids):
                    continue
                self.thread, self.start = ids[-1], min(turn['startedAt'] for turn in mine)
                self.relay.status.setdefault('threads', {})[self.role] = {'id': self.thread, 'start': self.start}
                self.files = {path: self.files[path]}
            self.consider(sorted(turns.values(), key=lambda turn: turn['startedAt'])[-4:])
            return True
        if not self.warned and time.time() - self.since > 30:
            self.warned = True
            self.relay.say(f"Cannot find the {self.role}'s Codex conversation, so its replies cannot be relayed. "
                           'Check that the brief reached its pane.', 'problem')
        return True

    def read(self, path):
        """The turns in a Codex session file, read on from where the last poll stopped, in the shape the shared
        server gives them. A line still being written waits for the next poll."""
        known = self.files.setdefault(path, {'offset': 0, 'turns': {}})
        try:
            with path.open('rb') as file:
                file.seek(known['offset'])
                data = file.read()
        except OSError:
            return known['turns']
        complete = data.rfind(b'\n') + 1
        known['offset'] += complete
        turns = known['turns']
        for line in data[:complete].splitlines():
            if b'"event_msg"' not in line or not any(mark in line for mark in SESSION_MARKS):
                continue
            try:
                payload = json.loads(line).get('payload') or {}
            except ValueError:
                continue
            kind, turn_id = payload.get('type'), payload.get('turn_id')
            if not turn_id or kind not in ('task_started', 'item_completed', 'task_complete', 'turn_aborted'):
                continue
            turn = turns.setdefault(turn_id, {'id': turn_id, 'startedAt': 0, 'status': 'inProgress', 'items': [],
                                              'file': True})
            if kind == 'task_started':
                turn['startedAt'] = payload.get('started_at') or 0
            elif kind == 'item_completed':
                item = payload.get('item') or {}
                if item.get('type') == 'UserMessage':
                    turn['items'].append({'type': 'userMessage', 'content': item.get('content') or []})
                elif item.get('type') == 'ContextCompaction':
                    turn['items'].append({'type': 'contextCompaction', 'id': item.get('id')})
                else:
                    turn['items'].append(SESSION_ITEM)
            elif kind == 'task_complete':
                turn['status'], turn['reply'] = 'completed', payload.get('last_agent_message') or ''
            else:
                turn['status'] = 'interrupted'
        for old in sorted(turns.values(), key=lambda turn: turn['startedAt'])[:-8]:
            del turns[old['id']]  # Only the newest turns matter.
        return turns

    def added(self, turn, text, index, others=0):
        """An input added to a turn after its first (index: its place among the turn's inputs; others: how many of its
        parts are not text). The relay's own steer coming back is the relay's: text alone, as the steer sent it. Any
        other is the human's: logged (nothing else records it), and the relay hears of every one, text or not (an
        image alone too), as that turn's reply is no longer the relay's alone."""
        if not others and self.echo(turn['id'], text):
            return
        if text.strip() and not RELAYED.search(text[:400]):
            conversation(self.relay.dir, f'You → {self.role.title()} (added to its running turn)', text)
            self.relay.say(f'You added a message to the {self.role}\'s running turn.')
        self.event('UserPromptAdded', turn['id'], prompt=text, input=index, attachments=others)

    def echo(self, turn, text):
        """Whether an input is a text the relay's own steer added to this turn (PAIR-NOW), used up once seen: by its
        origin, not by how it reads, so the human's words are never taken for it unless they are that exact text."""
        sent = self.steered.get(turn) or []
        found = next((s for s in sent if ' '.join(s.split()) == ' '.join(text.split())), None)
        if found is None:
            return False
        sent.remove(found)
        return True

    def event(self, name, turn=None, **fields):
        """A hook-like event for the relay, carrying the Codex turn it belongs to (turn_id), so a turn's end settles
        only the turn it ends, and the conversation (session_id), which the relay binds turns to."""
        if turn is not None:
            fields['turn_id'] = turn
            if self.thread:
                fields['session_id'] = self.thread
        write_event(self.relay.dir, self.role, {'hook_event_name': name, **fields})

    def steer(self, text):
        """Add a message to the running turn (Codex reads it at its next step). Returns (outcome, reason): 'taken';
        'refused' when it is proven that Codex does not have the text, because nothing was sent or its own reply says
        so; else 'unknown', which may have arrived."""
        if not (self.api and self.thread and self.active):
            return 'refused', 'not-sent'
        # Kept before it is sent: Codex lists a steer it took as an input of that turn, and an answer lost in a timeout
        # may follow one it took. Only a refusal takes it back.
        sent = self.steered.setdefault(self.active, [])
        sent.append(text)
        try:
            self.api.counter += 1
            identifier = self.api.counter
            self.api.send({'id': identifier, 'method': 'turn/steer', 'params': {
                'threadId': self.thread, 'expectedTurnId': self.active, 'input': [{'type': 'text', 'text': text}]}})
            deadline = time.monotonic() + 5
            while time.monotonic() < deadline:
                result = self.api.receive()
                if result.get('id') != identifier or 'method' in result:
                    continue  # a notice, or a request of the server's own that happens to carry the number
                if 'error' in result:
                    why = refusal(result['error'])
                    if not why:
                        return 'unknown', 'other-error'
                    sent.remove(text)
                    return 'refused', why
                return ('taken', '') if 'result' in result else ('unknown', 'blank-reply')
        except (OSError, ValueError, AttributeError):
            return 'unknown', 'lost-connection'
        return 'unknown', 'no-reply'

    def find(self):
        """The conversation whose turns include this side's setup message."""
        threads = self.api.request('thread/list', {'limit': 15, 'sortKey': 'updated_at', 'useStateDbOnly': True,
                                                   'sourceKinds': ['cli', 'vscode', 'appServer']})['data']
        for thread in threads:
            if (thread.get('updatedAt') or 0) < self.since - 120:
                continue
            turns = self.api.request('thread/turns/list', {'threadId': thread['id'], 'limit': 10, 'itemsView': 'full'})['data']
            mine = [t for t in turns if self.token in turn_text(t, 'userMessage')]
            if mine:
                self.thread = thread['id']
                self.start = min(t.get('startedAt') or 0 for t in mine)
                self.relay.status['threads'][self.role] = {'id': self.thread, 'start': self.start}
                return
