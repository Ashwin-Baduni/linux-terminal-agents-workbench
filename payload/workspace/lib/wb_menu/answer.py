"""The answer box: its locks, the click that opens it, and the sending of the answer. Part of the right-click menu;
menu.py beside the Workspace loads it (decision: the-menu-in-parts)."""
import contextlib
import fcntl
import json
import os
import re
import subprocess
import tempfile
from pathlib import Path

from . import system as _system
from . import facts as _facts
from . import boxes as _boxes
from .system import CHAIN_BIN, HOME, SIDE_COLOUR, coloured
from .rows import role_name
from .facts import place_label, relay_facts, relay_log, relay_writes
from .boxes import headed, NotShown, told, words
from .questions import open_questions, question_from, question_id, question_text, record_capable


# --- the answer box (decision: the-question-banner) -----------------------------------------------------------------
# A relay whose status lists this capability publishes its id and checks an answer's question as it applies: its box
# watches that question, and a click on its banner is bound to it. The status decides, never a rules number.
WATCHED = 'watched-questions'
CLICKED = 'AGENT_PAIR_ANSWER'   # what a click on a banner carries: the relay and the question it showed


def watched(relay):
    found = (relay.get('status') or {}).get('capabilities')
    return isinstance(found, list) and WATCHED in found and not relay.get('legacy')


def click_identity():
    """What the click that started this process carries, taken out of the environment; None for a right-click."""
    raw = os.environ.pop(CLICKED, '')
    try:
        found = json.loads(raw) if raw else None
        if not found:
            return None
        return {**{key: found[key] for key in ('dir', 'relay', 'question', 'by', 'asked')},
                **({'opened': True} if found.get('opened') else {})}
    except (ValueError, KeyError, TypeError):
        return {}   # a click whose identity cannot be read matches nothing


def still_open(relay, number, by, asked):
    """That question as the relay's status lists it now, or None: answered, settled, timed out, or the relay ended."""
    status = relay.get('status') or {}
    if status.get('mode') == 'stopped' or status.get('life') == 'stopped':
        return None
    return next((q for q in open_questions(status)
                 if (q['id'], q['by'], q['asked']) == (number, by, asked)), None)


def stale(expected, relay):
    """Why the click no longer matches what is there, or '' when it does."""
    if not expected:
        return 'it could not be read'
    if not relay or relay.get('record_only') or not watched(relay):
        return 'that pane is not in this relay any more'
    if Path(relay['dir']) != Path(expected['dir']) or relay['status'].get('relay_id') != expected['relay']:
        return 'that pane belongs to another relay now'
    if still_open(relay, expected['question'], expected['by'], expected['asked']) is None:
        return f"Q{expected['question']} is no longer open"
    return ''


# What a box the relay opened by itself ends with when it was not shown (wb_relay/runtime/box.py reads them).
BOX_BUSY, BOX_UNSHOWN = 4, 3


def note_stale(expected, why):
    """A stale click opens nothing, not even a message; the relay's log says why."""
    if expected:
        what = 'The answer box did not open by itself' if expected.get('opened') else 'A click on a banner opened nothing'
        relay_log(expected.get('dir'), f'{what}: {why}')


def held_back(relay, expected):
    """A paused relay opens no box by itself for a question that can wait: it opens after Resume."""
    status = relay.get('status') or {}
    if not (status.get('paused') or 'paused' in (status.get('mode'), status.get('life'))):
        return False
    question = still_open(relay, expected['question'], expected['by'], expected['asked'])
    return not (question or {}).get('blocking')


def lock_folder():
    return Path(os.environ.get('XDG_RUNTIME_DIR') or tempfile.gettempdir()) / f'agent-relay-{os.getuid()}'


def question_file(relay_id, number, kind):
    return lock_folder() / ('answer-' + re.sub(r'[^A-Za-z0-9_-]', '_', str(relay_id)) + f'-q{number}.{kind}')


def answer_box_locks(opened):
    """The desktop's two lock files of answer boxes, the same as wb_relay/runtime/box.py's. Every box holds the first,
    shared. A box that opens by itself also holds the second, alone, and starts only if no box holds the first. Returns
    the handles to close, or None: a box that would open by itself must wait. Where the locks cannot be used, a box the
    person opens goes without them and one that would open by itself is not shown (NotShown)."""
    held = []
    try:
        lock_folder().mkdir(mode=0o700, parents=True, exist_ok=True)
        boxes = open(lock_folder() / 'answer-box.lock', 'a')
        held.append(boxes)
        if opened:
            opening = open(lock_folder() / 'answer-opening.lock', 'a')
            held.append(opening)
            fcntl.flock(opening, fcntl.LOCK_EX | fcntl.LOCK_NB)
            fcntl.flock(boxes, fcntl.LOCK_EX | fcntl.LOCK_NB)
        fcntl.flock(boxes, fcntl.LOCK_SH)
        return held
    except OSError as error:
        for handle in held:
            handle.close()
        if not opened:
            return []
        if isinstance(error, BlockingIOError):
            return None      # another box holds one of them
        raise NotShown from error


def answer_lock(relay_id, number):
    """One answer box per question, whichever way it was opened: an exclusive lock held from the lookup until the answer
    is queued. None: another box holds it. True: the lock cannot be used here, so a box the person opens goes without.
    The same path as `agent-pair action` takes (wb_relay/pickers.py)."""
    try:
        lock_folder().mkdir(mode=0o700, parents=True, exist_ok=True)
        handle = open(question_file(relay_id, number, 'lock'), 'a')
    except OSError:
        return True
    try:
        fcntl.flock(handle, fcntl.LOCK_EX | fcntl.LOCK_NB)
    except OSError as error:
        handle.close()
        return None if isinstance(error, BlockingIOError) else True
    return handle


def mark_shown(relay_id, number):
    """This question's box has been in front of the person: the relay opens none by itself for it."""
    with contextlib.suppress(OSError):
        lock_folder().mkdir(mode=0o700, parents=True, exist_ok=True)
        question_file(relay_id, number, 'shown').touch()


def answer_click(ws, pane_id, expected, number):
    """Answer on a banner, or the box a relay opens by itself: the box for exactly that question of exactly that relay,
    or nothing at all. Returns what a self-opened box ends with: 0, BOX_BUSY or BOX_UNSHOWN."""
    try:
        relay = _facts.gather(ws, pane_id, models=False).get('relay')
        why = stale(expected, relay)
        if why:
            note_stale(expected, why)
            return 0
        return answer_question(ws, relay, ['answer', str(expected['question'])], expected) or 0
    except NotShown:
        note_stale(expected, 'the Workspace could not show its box')
        return BOX_UNSHOWN
    except (ValueError, OSError, subprocess.SubprocessError) as exc:
        note_stale(expected, str(exc) or f'question {number} could not be shown')
        return BOX_UNSHOWN


def answer_question(ws, relay, parts, expected=None):
    """The answer box for the relay's question: parts[1] its number, else the one question the status shows. expected:
    the identity a click carried, compared before opening, under the lock and before sending."""
    directory, legacy = relay['dir'], relay.get('legacy')
    asked = question_id(relay['status'])
    number = parts[1] if len(parts) > 1 else None if asked is None else str(asked)
    opened = bool(expected and expected.get('opened'))
    boxes = answer_box_locks(opened)
    if boxes is None:
        return BOX_BUSY      # another answer box is in front of him: the relay tries again later
    lock = None
    try:
        if number is not None:
            key = relay['status'].get('relay_id') or (relay.get('config') or {}).get('id') or Path(directory).name
            lock = answer_lock(key, number)
            if opened and lock is True:
                raise NotShown
            if lock is None:
                if opened:
                    return BOX_BUSY      # a box for it is open or starting: this one showed nothing
                if expected is not None:
                    note_stale(expected, f'the answer box for Q{number} is already open')
                else:
                    told(ws, relay, f'Q{number} is already open', origin(ws, relay))
                return
        if watched(relay):   # read again under the lock: another box may just have answered it
            relay = {**relay, **relay_facts(directory), 'number': relay.get('number')}
            if expected is not None and stale(expected, relay):
                note_stale(expected, stale(expected, relay))
                return
            if opened and held_back(relay, expected):
                return BOX_BUSY
        answer_shown(ws, relay, parts, expected, legacy)
    finally:
        for held in (lock, *boxes):
            if hasattr(held, 'close'):
                held.close()


def where_lines(ws, relay):
    """Which relay a question comes from (place_label), then the folder it works in, the home written as ~."""
    lines = [place_label(ws, relay)]
    folder = str((relay.get('config') or {}).get('folder') or '')
    if folder:
        home = str(HOME)
        lines.append('~' + folder[len(home):] if folder == home or folder.startswith(home + '/') else folder)
    return lines


def answer_shown(ws, relay, parts, expected, legacy):
    directory = relay['dir']
    question = question_text(relay['status'])
    # The question shown, by its id: if it expires while the box is open, the answer still goes to the agent that
    # asked it, never to another asker or the orchestrator.
    asked = question_id(relay['status'])
    role, name, when = question_from(relay)
    stuck = relay['status'].get('mode') == 'waiting' and 'need' in str(relay['status'].get('reason') or '')
    chosen = next((q for q in open_questions(relay['status']) if q['id'] == asked), None)
    opened = bool(expected and expected.get('opened'))
    if len(parts) > 1:
        # The question chosen by its number, looked up in the whole list as the status has it now; gone: nothing is
        # asked and nothing sent (fail closed). Its own blocking flag heads the box.
        chosen = next((q for q in open_questions(relay['status']) if str(q['id']) == parts[1]), None)
        if chosen is None:
            if opened:
                return       # nobody asked for this box: no message about a question that has gone
            say_gone(ws, relay, parts[1])
            return
        question, asked, stuck = chosen['text'], chosen['id'], chosen['blocking']
        role, name, when = question_from(relay, chosen)
    who = role_name(role) + (' · ' + name if name else '')
    # The top line is the same heading as a note: time, who, then what it did. A relay that waits for him says so.
    # Under it, which relay of which workspace, and its folder: several boxes are told apart by these.
    heading = headed(ws, when, role, who, 'cannot go on without you' if stuck else 'asks you')
    title = place_label(ws, relay) + (f' · The {role} needs you' if stuck else f' · The {role} asks')
    head = '\n'.join(coloured(ws.markup(line), SIDE_COLOUR, bold=False) for line in where_lines(ws, relay))
    watch = None
    if watched(relay) and chosen is not None:
        watch = {'status': str(Path(directory) / 'status.json'), 'record': str(Path(directory) / 'questions.json'),
                 'relay': relay['status'].get('relay_id'), 'question': chosen['id'], 'by': chosen['by'],
                 'asked': chosen['asked']}
    # The whole question, never cut: a part that scrolls in the own dialog, or read first in zenity's fallback.
    answer = (_boxes.form(ws, title, head, ['Your answer'], 'Send answer', question=question, watch=watch,
                   opened=opened, heading=heading) or '').strip()

    def ended(how):
        """What was seen of a box that opened by itself, in the relay's log; never the answer."""
        if opened:
            relay_log(directory, f'The answer box for Q{asked} opened by itself; {how}')

    if watch and relay_writes(directory):   # closed by the person, not by a relay that stopped under it
        mark_shown(watch['relay'], watch['question'])
    if not answer:
        fresh = {**relay, **relay_facts(directory), 'number': relay.get('number')} if opened else relay
        ended('its question had gone' if opened and stale(expected, fresh) else
              'it was closed without an answer' if relay_writes(directory) else 'its relay had stopped')
        return
    if legacy:
        _system.run_tool([CHAIN_BIN, 'answer', directory, answer])
        return
    if watch:   # a fresh read: the box was open for a while
        fresh = {**relay, **relay_facts(directory), 'number': relay.get('number')}
        why = stale(expected, fresh) if expected is not None else ''
        if why or still_open(fresh, chosen['id'], chosen['by'], chosen['asked']) is None:
            ended('its question had gone, and nothing was submitted')
            keep_words(ws, relay, asked, answer, why or f'Q{asked} is no longer open', opened)
            return
    with tempfile.NamedTemporaryFile('w', suffix='.txt', delete=False) as file:
        file.write(answer)
    try:
        # Revision 4 checks again as the answer applies that the question is still open: an ordinary Send
        # never becomes a late answer (decision: rules-revision-4); older relays' commands lack the option.
        expect = ['--expect-open'] if asked is not None and record_capable(relay) else []
        _system.run_tool([_system.PAIR_BIN, 'control', directory, 'answer', '--text-file', file.name]
                 + (['--question', str(asked)] if asked is not None else []) + expect)
        ended('an answer was submitted')
    except ValueError as exc:
        if not watch:
            raise
        ended('the relay did not take the answer')
        keep_words(ws, relay, asked, answer, str(exc), opened)
    finally:
        os.unlink(file.name)


def origin(ws, relay):
    """The folder a relay works in, for a box whose heading already names its workspace and number."""
    return where_lines(ws, relay)[1:]


def say_gone(ws, relay, number):
    """A question chosen that the relay no longer lists. "Closed" only where its status can say so."""
    if not relay.get('status'):
        told(ws, relay, f'Q{number} could not be checked', ['Nothing was sent.', *origin(ws, relay)])
        return
    outcome = next((str(q.get('outcome')) for q in relay.get('record') or []
                    if str(q.get('id')) == str(number) and q.get('outcome') not in (None, '', 'open')), '')
    told(ws, relay, f'Q{number} closed',
         [*([f'Outcome: {outcome}.'] if outcome else []), 'Nothing was sent.', *origin(ws, relay)])


def keep_words(ws, relay, number, answer, why, opened=False):
    """An answer that was not submitted is shown to be kept: read-only, with no way to send it from here."""
    reason = str(why).strip().removeprefix('agent-pair: ').rstrip('.')
    closed = reason.startswith((f'Q{number} is no longer open', f'Q{number} is not open'))
    label = place_label(ws, relay)
    heading = f'{label} · Q{number} closed' if closed else f'{label} · Answer to Q{number} not submitted'
    folder, said = origin(ws, relay), 'Your answer was not sent.' if closed else reason + '.'
    warning = 'Closing discards this draft.'
    own = getattr(ws, 'own_dialog', None)
    if own and _system.PALETTE:
        # The reader of the notes, the draft in a field's frame: the person's own words, apart from the box's.
        found = own({'title': _system.PALETTE.pango(heading), 'window_title': heading,
                     'text': '\n'.join(coloured(ws.markup(line), SIDE_COLOUR, bold=False) for line in folder),
                     'facts': [said], 'read': words(ws, answer), 'framed': True, 'warning': warning, 'ok': 'Close',
                     'cancel': None, 'kinds': {'Close': 'hold'}, 'width': 700})
        if found is not None:
            return
    if opened:
        return
    ws.run(['zenity', '--text-info', '--title=' + heading, '--width=700', '--height=600', '--ok-label=Close'],
           check=False, env=ws.themed(), input='\n'.join([*folder, said]) + '\n\n' + answer + '\n\n' + warning)
