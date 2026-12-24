"""Which provider turn a hook event belongs to, and which delivery started it.

A delivery is received only when a turn's own prompt is its exact typed text (positive identity): every character the
same, in order, with only the spacing and Claude Code's outer paste wrapper allowed to differ. An empty prompt, a
longer prompt that holds it among other words, a prompt that differs in one sign, or a turn end whose start was never
seen establishes nothing.

A turn is the provider's. Each identity it gives is compared in its own namespace: the session with the session, the
turn id (Codex) with the turn id, the prompt id (Claude, in newer versions) with the prompt id. A turn end that
disagrees with the open turn on any identity both carry is not its end. When the open turn is a relay delivery's, one
that agrees only on the session is ambiguous while any earlier turn of that session closed unseen may still send its
late end, however long ago it closed (how late an end can arrive is not known): it is left unapplied, never guessed,
so it cannot settle the delivery, and it uses up nothing, since it could be the open turn's own.

Duplicates are found by what the event is, never by its file name: the input's identity is its role, kind, session,
turn or prompt id, the hook's own time and a digest of its content (so the same file read again after a crash is
applied once), and a copy of an event with a fresh file name and time (two hook settings firing for one event) is
recognised by the turn it repeats: a prompt for the turn already open, an end for the turn already closed."""
from __future__ import annotations

import hashlib
import json
import re

from ..shared.grammar import AUTOMATIC

CLOSED_KEPT = 8        # turn ends remembered per member, to recognise a repeated one
NAMES = ('turn_id', 'prompt_id')
# Claude Code's paste wrapper, as it may surround a pasted prompt: an opening tag at the very start (sometimes left
# unclosed) and, only then, its closing tag at the very end.
OPENING = re.compile(r'\A\s*<pasted_content\b[^>]*>')
CLOSING = re.compile(r'</pasted_content\b[^>]*>\s*\Z')


def digest(text):
    return hashlib.sha256(' '.join(str(text or '').split()).encode()).hexdigest()[:24]


def payload(text):
    """A prompt as it was typed: the outer paste wrapper dropped and the spacing made one space; every other character
    kept, in order."""
    text = str(text or '')
    unwrapped = OPENING.sub('', text, count=1)
    if unwrapped != text:
        unwrapped = CLOSING.sub('', unwrapped, count=1)
    return ' '.join(unwrapped.split())


def carries(prompt, typed):
    """Whether a turn's prompt is the typed text itself: the same characters in the same order, with nothing before or
    after them (the outer paste wrapper and spacing aside). A prompt that holds the text among other words, or differs
    from it in one sign, is no receipt."""
    return bool(typed and typed.strip()) and payload(typed) == payload(prompt)


def holds(prompt, typed):
    """Whether a turn's prompt holds the whole typed text among other words: the person's draft and the relay's paste
    submitted together. Read only to say so; never a receipt (decision: the-relay-does-not-type-over-a-draft)."""
    whole, part = payload(prompt), payload(typed)
    return bool(part) and part in whole and whole != part


def identities(event):
    """The event's identities, each in its own namespace ('' when the provider gives none)."""
    return {'session': str(event.get('session_id') or ''), 'turn_id': str(event.get('turn_id') or ''),
            'prompt_id': str(event.get('prompt_id') or '')}


def agree(record, event):
    """Whether the event can be the record's: the same session, and the same turn id and prompt id wherever both name
    one."""
    found = identities(event)
    if found['session'] != record.get('session', ''):
        return False
    return all(not (record.get(name) and found[name]) or record[name] == found[name] for name in NAMES)


def decisive(record, event):
    """Whether a turn id or a prompt id ties the event to the record (beyond the session)."""
    found = identities(event)
    return any(record.get(name) and found[name] for name in NAMES)


def turn_name(event):
    """The provider's own name for the turn, or '' when it gives none."""
    return str(event.get('turn_id') or event.get('prompt_id') or '')


def content(event):
    name = event.get('hook_event_name')
    if name == 'UserPromptSubmit':
        return event.get('prompt') or ''
    if name == 'UserPromptAdded':   # each input of a turn is its own, an image with no text too
        return f"{event.get('input')}|{event.get('prompt') or ''}"
    if name == 'Stop':
        return event.get('last_assistant_message') or ''
    if name == 'StopFailure':
        return f"{event.get('error')}|{event.get('error_details') or ''}"
    return json.dumps({k: event.get(k) for k in ('source', 'reason', 'file', 'returncode')}, sort_keys=True)


def identity(role, event):
    """The input's identity in the journal. With a provider turn name it is exact; without one, the hook's own time and
    the content's digest stand for the occurrence."""
    name, turn = event.get('hook_event_name'), turn_name(event)
    session = event.get('session_id') or ''
    if turn and name in ('UserPromptSubmit', 'Stop', 'StopFailure', 'Interrupt'):
        return f'event:{role}:{name}:{session}:{turn}'
    return f'event:{role}:{name}:{session}:{turn}:{event.get("time")}:{digest(content(event))}'


def opened(event, origin, delivery, seq, now, transcript=True):
    """The record of a turn that has just started. transcript: whether the provider's transcript path may be kept (a
    Claude's own file on the host; never a path another provider hands over)."""
    found = identities(event)
    return {**found, 'turn': turn_name(event), 'digest': digest(event.get('prompt')), 'prompt': event.get('prompt') or '',
            'origin': origin, 'delivery': delivery, 'seq': seq, 'at': now,
            'transcript': (event.get('transcript_path') or '') if transcript else ''}


def repeats_open(turn, event):
    """Whether a prompt is a copy of the one that opened this turn."""
    if not agree(turn, event):
        return False
    if decisive(turn, event):
        return True
    return digest(event.get('prompt')) == turn['digest']


def rivals(turn, unended):
    """The earlier turns of the open turn's session, closed unseen, whose late end may still come: an end that names
    only the session could be any of theirs."""
    return [old for old in unended if old['session'] == turn['session']]


def belongs(turn, event, unended=(), lost=()):
    """'yes' when a turn end, failure or interrupt is this open turn's; 'no' when an identity both carry disagrees;
    'ambiguous' when the open turn is a relay delivery's, only the session ties them, and an earlier turn of that
    session closed unseen may still send its end (it could be this one, and must not settle the delivery), however long
    ago that was: one still kept in unended, or any at all in a session in lost (more turns closed unseen than were
    kept). A turn that settles nothing (the human's, the agent's own) takes such an end as its own, except in a session
    in lost: there a forgotten turn's late end could carry addressed words, which a private turn would pass on, so only
    an end that names the turn's own id is its own."""
    if not agree(turn, event):
        return 'no'
    if decisive(turn, event):
        return 'yes'
    if turn['session'] in lost:
        return 'ambiguous'
    if turn.get('delivery') is None:
        return 'yes'
    return 'ambiguous' if rivals(turn, unended) else 'yes'


def unattributed(event):
    """Whether an end names no turn and no prompt: only its session ties it to anything."""
    return not any(identities(event)[name] for name in NAMES)


def owner(unended, event):
    """The earlier turn closed unseen that this late end is, when nothing else open could own it: one its identities
    name, else, when it names no turn or prompt, the oldest of its session. None when there is none."""
    named = [old for old in unended if agree(old, event) and decisive(old, event)]
    if named:
        return named[0]
    if any(identities(event)[name] for name in NAMES):
        return None
    return next((old for old in unended if old['session'] == identities(event)['session']), None)


def unplaced(turn, event, unended, lost=()):
    """An ambiguous end (belongs) is counted on the open turn, each distinct one once (a copy from a second hook
    setting has the same kind and content). The open turn ends at most once and so does each rival: once more distinct
    ends have come than there are rivals, every one of them has ended, the open turn's end among them, but which one
    is not known. Then the rivals are done with (removed from unended) and True is returned: the open turn is over,
    never settled. Until then False: it stays open and unsettled. In a session in lost the rivals are not all known
    (some were not kept), so no count ever closes the open turn there."""
    seen = turn.setdefault('unplaced', [])
    mark = f"{event.get('hook_event_name')}:{digest(content(event))}"
    if mark not in seen:
        seen.append(mark)
    found = rivals(turn, unended)
    if turn['session'] in lost or len(seen) <= len(found):
        return False
    for old in found:
        unended.remove(old)
    return True


def closing(turn, event):
    """What is kept of a closed turn, to recognise its end arriving again."""
    found = identities(event)
    base = {name: (turn or {}).get(name) or found[name] for name in ('session', 'turn_id', 'prompt_id')}
    return {**base, 'turn': turn['turn'] if turn else turn_name(event), 'digest': digest(content(event)),
            'kind': event.get('hook_event_name')}


def repeats_closed(closed, event):
    """Whether a turn end repeats one already applied: the same kind, every identity both carry the same, and the same
    content when no turn or prompt id ties them."""
    for old in closed:
        if old['kind'] != event.get('hook_event_name') or not agree(old, event):
            continue
        if decisive(old, event) or old['digest'] == digest(content(event)):
            return True
    return False


def remember(closed, record, kept=CLOSED_KEPT):
    closed.append(record)
    del closed[:-kept]


def automatic(text, crons):
    """A prompt the agent's own tool sent itself: a notice, or a check-in its last turn end listed."""
    stripped = (text or '').strip()
    return bool(AUTOMATIC.match(text or '')) or bool(stripped and stripped in crons)
