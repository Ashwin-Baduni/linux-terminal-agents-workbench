"""A relay's questions and notes, and the two readers that show them. Part of the right-click menu; menu.py beside the
Workspace loads it (decision: the-menu-in-parts)."""
import contextlib
import re
import time
from pathlib import Path

from .system import DONE_COLOUR, PROBLEM_COLOUR, TEXT_COLOUR, coloured
from .rows import role_name, Row
from .facts import place_label
from .boxes import headed, read_words, reader


def open_questions(status):
    """The relay's open questions as the status lists them, each with its own number (a version 4 relay, four agents
    under version 3): [{'id', 'by', 'text', 'blocking', 'asked'}], blocking first, then by number. [] for a relay whose
    questions have no numbers (a pair under the older rules, four agents under version 2): it keeps its one manual
    answer (question_text)."""
    found = []
    for question in status.get('questions') or []:
        number = question.get('id') if isinstance(question, dict) else None
        if isinstance(number, int) and not isinstance(number, bool) and str(question.get('text') or ''):
            found.append({'id': number, 'by': str(question.get('by') or 'orchestrator'), 'text': str(question['text']),
                          'blocking': bool(question.get('blocking')), 'asked': question.get('asked')})
    return sorted(found, key=lambda q: (not q['blocking'], q['id']))


def question_rows(status, where):
    """The row that opens the answer box, with the real count: one question opens it on that question's number;
    several open a step to choose among them; a relay whose questions have no numbers keeps its one manual answer."""
    found = open_questions(status)
    if len(found) > 1:
        return [Row(f'Questions for you ({len(found)})', go='relay/choose')]
    if found:
        q = found[0]
        label = (f"Question for you (1) · from the {q['by']}" if where == 'master'
                 else f"Answer the {q['by']}'s question")
        return [Row(label, do=f"relay/answer/{q['id']}")]
    if question_text(status):
        by = str((status.get('question') or {}).get('by') or 'orchestrator') if isinstance(status.get('question'), dict) \
            else 'orchestrator'
        return [Row(f'Question for you (1) · from the {by}' if where == 'master' else f"Answer the {by}'s question",
                    do='relay/answer')]
    return []


def record_rows(relay):
    """Questions (n), beside Notes: every question the relay was asked and how it ended, from its record (revision 4
    of version 4's rules, also after the relay stopped). None for a relay without a record."""
    count = relay.get('record_count')
    return [Row(f'Questions ({count})', do='relay/questions')] if count else []


def question_text(status):
    """The relay's open question for the human: {"text": ...} (the shared contract); a plain string from an
    agent-chain relay before the merge."""
    question = status.get('question')
    if isinstance(question, dict):
        return str(question.get('text') or '')
    return str(question or '')


def question_id(status):
    """The id of the question the status shows ({"id": N}, which a four-agent relay of version 3 gives), or None
    when it names none (a pair, four agents under version 2, agent-chain). 0 is an id."""
    question = status.get('question')
    found = question.get('id') if isinstance(question, dict) else None
    return found if isinstance(found, int) and not isinstance(found, bool) else None


def question_from(relay, question=None):
    """Who asked the relay's open question (or the one given): (role, pane name, 'HH:MM' or ''). The status names the
    member in 'by'; without it the orchestrator asked (the only member that could, before 2026-12-10)."""
    question = question if question is not None else (relay.get('status') or {}).get('question')
    question = question if isinstance(question, dict) else {}
    role = str(question.get('by') or 'orchestrator')
    name = (((relay.get('config') or {}).get('roles') or {}).get(role) or {}).get('name') or ''
    return role, name, when_words(question.get('asked'))


NOTE_LINE = re.compile(r'- (\d{4}-\d{2}-\d{2}) (\d{2}:\d{2}) · ([^:\n]+): ?(.*)')


def read_notes(path):
    """A relay's notes for the human, oldest first: [{'day', 'time', 'who', 'text'}]. agent-pair writes each as
    '- 2026-12-10 13:46 · Auditor: text', a note's further lines indented under it."""
    notes = []
    try:
        lines = Path(path).read_text(errors='replace').split('\n')
    except OSError:
        return notes
    for line in lines:
        match = NOTE_LINE.fullmatch(line)
        if match:
            notes.append({'day': match[1], 'time': match[2], 'who': match[3].strip(), 'text': match[4]})
        elif notes:   # the writer's own lines, blank ones and indentation kept: the two spaces in front taken off
            notes[-1]['text'] += '\n' + line.removeprefix('  ')
        elif line.strip():
            notes.append({'day': '', 'time': '', 'who': '', 'text': line})
    for note in notes:
        note['text'] = note['text'].rstrip()
    return notes


def notes_markup(ws, relay, notes):
    """Every note as a dialog's text, newest first: the date and time, who wrote it in its role's colour, then the note
    as it was written (in the text file one had to read carefully for who said what and when)."""
    roles = (relay.get('config') or {}).get('roles') or {}
    blocks = []
    for note in reversed(notes):
        role = note['who'].lower()
        name = (roles.get(role) or {}).get('name') or ''
        who = note['who'] + (' · ' + name if name else '')
        when = note['time']
        if note['day']:
            with contextlib.suppress(ValueError):
                when = time.strftime('%d %b', time.strptime(note['day'], '%Y-%m-%d')) + ' ' + note['time']
        head = headed(ws, when, role, who)
        blocks.append((head + '\n' if head else '') + read_words(ws, note['text']))
    return '\n\n'.join(blocks)


def notes_box(ws, relay):
    path = Path(relay['dir']) / 'notes.md'
    notes = read_notes(path)
    if any(note['day'] for note in notes):
        reader(ws, place_label(ws, relay) + f' · Notes for you ({len(notes)})', notes_markup(ws, relay, notes))
        return
    try:   # nothing in it reads as a note: the words as they are
        text = path.read_text(errors='replace').rstrip()
    except OSError:
        text = 'The notes file cannot be read.'
    reader(ws, place_label(ws, relay) + ' · Notes for you', read_words(ws, text))


def record_capable(relay):
    """Whether the relay runs revision 4 of version 4's rules or later (its status says so): only it has a record and
    checks an answer's question as it applies."""
    rules = (relay.get('status') or {}).get('v4_rules')
    return isinstance(rules, int) and not isinstance(rules, bool) and rules >= 4


def when_words(stamp):
    """'HH:MM' today, 'DD Mon HH:MM' before; '' for no time."""
    if not isinstance(stamp, (int, float)) or isinstance(stamp, bool):
        return ''
    day = time.strftime('%Y-%m-%d', time.localtime(stamp))
    return time.strftime('%H:%M' if day == time.strftime('%Y-%m-%d') else '%d %b %H:%M', time.localtime(stamp))


def became(outcome, role):
    """What became of a question, for its heading line: (words, colour). Red where it waits for the human and, by the
    human's own wish, where its time ran out unanswered (decision: notes-and-questions-are-read-whole). An outcome
    this Workspace does not know is shown as recorded."""
    return {'open': ('Waiting for you', PROBLEM_COLOUR), 'answered': ('Answered', DONE_COLOUR),
            'timed out': ('Unanswered', PROBLEM_COLOUR), 'settled by its asker': (f'Settled by the {role}', TEXT_COLOUR),
            'left open at the end': ('Left open when the relay ended', TEXT_COLOUR)}.get(outcome, (outcome, TEXT_COLOUR))


def questions_markup(ws, relay):
    """The whole record as a dialog's text, newest first: when it was asked, who asked (its role's colour), its number
    and what became of it in words and colour, the question as written, and what followed: its asker's reason when it
    settled it, or that it went on by itself when the time ran out."""
    roles = (relay.get('config') or {}).get('roles') or {}
    blocks = []
    for question in reversed(relay.get('record') or []):
        role, text = str(question.get('by') or ''), str(question.get('text') or '')
        outcome = str(question.get('outcome') or '')
        asker = role or 'asker'
        after = []
        # Settled after its time ran out: still unanswered, then what its asker did (decision: rules-revision-7).
        unanswered = outcome == 'settled by its asker' and question.get('unanswered') is True
        if outcome == 'timed out':
            after.append(f'The {asker} was told to go on by itself.')
        if question.get('reason'):
            after.append((f'The {asker} decided: ' if unanswered else 'Reason: ') + str(question['reason']))
        name = (roles.get(role) or {}).get('name') or ''
        head = headed(ws, when_words(question.get('asked')), role, role_name(role) + (' · ' + name if name else ''))
        said, colour = became('timed out' if unanswered else outcome, asker)
        state = coloured(ws.markup(f"Q{question.get('id')} · "), TEXT_COLOUR) + coloured(ws.markup(said), colour)
        if question.get('blocking'):
            state += coloured(ws.markup(' · it could not go on without you'),
                              PROBLEM_COLOUR if outcome == 'open' else TEXT_COLOUR)
        blocks.append(head + '   ' + state + '\n' + read_words(ws, '\n\n'.join([text, *after])))
    return '\n\n'.join(blocks)


def questions_box(ws, relay):
    """Every question the relay was asked and how it ended, from its record; read only (decision: rules-revision-4)."""
    reader(ws, place_label(ws, relay) + f" · Questions ({len(relay.get('record') or [])})", questions_markup(ws, relay))
