"""The relay's side of the guard on typing (decision: the-relay-does-not-type-over-a-draft). Every route that types into
a member's pane goes through Relay.guarded(): the relay watches the member's input box once per loop step until it has
stayed empty for the quiet interval (so waiting for one member never blocks the others), types through the guard,
keeps the highest paste-label number it saw per client process, reads a veto from input waiting to be applied, and
says why a member is waited for. Best effort: what the guard cannot see is listed in wb_relay.guard."""
from __future__ import annotations

import uuid

from .. import guard as typing_guard
from .. import system
from ..system import Held, Late, NotTyped, read_json

time = Late(system, 'time')
tmux = Late(system, 'tmux')

TYPING_NOTICE = 20     # seconds of one continuous wait for a member's box before the strip says so, once
CHIP_MARKS_KEPT = 24   # client processes whose paste-label mark is kept
VETO_CONTROLS = {'pause', 'stop', 'paste-once', 'discarded'}


class TypedBox:
    def typing_client(self, role):
        """The member's agent program: what its input box looks like."""
        return ((self.config.get('roles') or {}).get(role) or {}).get('agent') or 'claude'

    def typing_guard(self):
        return typing_guard.Guard(tmux, read=lambda *args: typing_guard.read_frame(*args), sleep=time.sleep,
                                  clock=time.monotonic, quiet=0.0)

    # --- before anything is written ------------------------------------------------------------------------------------
    def box_ready(self, role):
        """One check of the member's input box: True once it was seen empty and unchanged for the quiet interval. The
        reason it is not yet is kept for the status and, after TYPING_NOTICE seconds of one wait, said once."""
        watch = self.__dict__.setdefault('box_seen', {})
        key, _, reason = self.typing_guard().look(self.panes[role], self.typing_client(role))
        now = time.monotonic()
        if reason:
            if role in watch or (self.status.get('typing') or {}).get(role, {}).get('state') != 'waiting':
                self.typing_count('delay')   # a wait with no write begins
            watch.pop(role, None)
            self.typing_waits(role, reason)
            return False
        seen = watch.get(role)
        if not seen or seen[0] != key:
            seen = watch[role] = (key, now)
        return now - seen[1] >= typing_guard.EMPTY_SECONDS

    def typing_waits(self, role, reason, state='waiting'):
        """A member's typing waits (before a paste: 'waiting'), is held (after a possible paste: 'held'), or is uncertain
        (after a doubtful Enter: 'uncertain'); kept in the status whatever the mail count."""
        table = self.status.setdefault('typing', {})
        now = time.time()
        found = table.get(role) or {}
        since = found.get('since') if found.get('state') == state else now
        table[role] = {'state': state, 'reason': reason, 'since': since}
        said = self.__dict__.setdefault('typing_said', set())
        if state == 'waiting' and now - since >= TYPING_NOTICE and role not in said:
            said.add(role)
            self.say(f"Clear or send the {role}'s input: the relay waits to type its message.", detail=reason)

    def typing_count(self, what):
        """How typing went, counted for the trials' report (never a text): queued (nothing written), delay (a wait
        for the box began), raw or chip (how the paste showed), held (pasted, no Enter), manual (a click by the
        person), enter."""
        counts = self.status.setdefault('typing_counts', {})
        counts[what] = counts.get(what, 0) + 1

    def typing_clear(self, role):
        (self.status.get('typing') or {}).pop(role, None)
        self.__dict__.setdefault('typing_said', set()).discard(role)
        self.__dict__.setdefault('box_seen', {}).pop(role, None)

    def told_held(self, role, reason):
        self.typing_waits(role, reason, 'held')
        self.say(f"Check the {role}'s input. The relay did not press Enter and won't paste again.", 'problem',
                 detail=reason)

    # --- the veto: input waiting to be applied --------------------------------------------------------------------------
    def write_veto(self, role):
        """Why the relay must not write now, or '': a click that stops typing waits to be applied, or an event of this
        member (a prompt, a restart) has come in and is not applied yet. While saying farewell the relay applies no events,
        so only those that came in after it began count (events_from)."""
        since = self.__dict__.get('events_from') or 0
        folder = self.dir / 'control'
        for path in sorted(folder.glob('*.json')) if folder.is_dir() else []:
            data = read_json(path)
            if not isinstance(data, dict) or data.get('command') in VETO_CONTROLS:
                return 'a click of yours came in'
        for path in sorted((self.dir / 'events').glob('*.json')):
            try:
                if since and path.stat().st_mtime < since:
                    continue
            except OSError:
                continue   # applied and removed meanwhile
            data = read_json(path)
            if not isinstance(data, dict) or data.get('role') in (role, None, ''):
                return f'the {role} did something meanwhile'
        return ''

    # --- the paste-label marks -----------------------------------------------------------------------------------------
    def chip_mark(self, instance):
        mark = (self.status.get('chip_marks') or {}).get(instance)
        return None if mark is None else int(mark)

    def keep_chip_mark(self, instance, number):
        """The highest label number the relay saw for its own paste in this client process, saved before Enter and
        never lowered (decision: the-relay-does-not-type-over-a-draft)."""
        if not instance or not number:
            return
        marks = self.status.setdefault('chip_marks', {})
        marks[instance] = max(int(marks.pop(instance, 0)), int(number))   # re-inserted: the newest last
        while len(marks) > CHIP_MARKS_KEPT:
            marks.pop(next(iter(marks)))
        self.save()

    # --- typing ----------------------------------------------------------------------------------------------------------
    def guarded(self, role, text, before_paste=lambda: None, before_enter=lambda: None):
        """Type text into the member's pane under the guard: 'paste' once Enter was pressed after the expected paste.
        NotTyped: nothing was written. Held: a paste may be in the box and Enter was not pressed."""
        watched = (self.__dict__.setdefault('box_seen', {}).pop(role, None) or (None,))[0]

        def entering(instance, number):
            self.keep_chip_mark(instance, number)
            before_enter()

        outcome = self.typing_guard().type(
            self.panes[role], self.typing_client(role), text, veto=lambda: self.write_veto(role),
            mark=self.chip_mark, before_paste=lambda instance: before_paste(), before_enter=entering,
            buffer='pair-' + uuid.uuid4().hex, watched=watched)
        self.typing_count({'queued': 'queued', 'held': 'held', 'entered': 'enter'}[outcome.kind])
        if outcome.kind != 'queued':
            self.typing_count('chip' if outcome.shown == 'chip' else 'raw')
        if outcome.kind == 'queued':
            self.typing_waits(role, outcome.reason)
            raise NotTyped(outcome.reason, outcome.unsupported)
        if outcome.kind == 'held':
            self.keep_chip_mark(outcome.instance, outcome.number)
            raise Held(outcome)
        self.typing_clear(role)
        if outcome.uncertain:
            self.typing_waits(role, outcome.reason, 'uncertain')
        return 'paste'

    def paste_for_check(self, role, text):
        """The person's "Paste once for me to check": the text pasted once, bracketed, into a pane whose client is known
        and takes keys from no other pane; Enter is never pressed. NotTyped when even that is not safe."""
        client, pane = self.typing_client(role), self.panes[role]
        frame = typing_guard.read_frame(tmux, pane, client)
        reason = typing_guard.unsafe(frame, client) if client in typing_guard.KNOWN else 'the relay does not know this program'
        if reason:
            raise NotTyped(reason)
        buffer = 'pair-' + uuid.uuid4().hex
        tmux('load-buffer', '-b', buffer, '-', input=text)
        tmux('paste-buffer', '-p', '-d', '-b', buffer, '-t', pane)
        typing_guard.typing_wrote(pane, 'paste', text)
        return 'paste'
