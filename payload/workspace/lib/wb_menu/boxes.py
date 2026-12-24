"""The Workspace's boxes: a form, a reader, a heading, a message. Part of the right-click menu; menu.py beside the
Workspace loads it (decision: the-menu-in-parts)."""
import html
import json
import re
import textwrap

from . import marks, system as _system
from .system import PROBLEM_COLOUR, ROLE_COLOURS, TEXT_COLOUR, TIME_COLOUR, coloured
from .facts import place_label


# A question a zenity label can show whole: its label cannot scroll (decision: plain-and-true-views).
LABEL_CHARS, LABEL_LINES = 1500, 24


def form(ws, title, text, fields, ok, width=640, height=420, question=None, watch=None, opened=False, heading=None):
    """A form (a task, an answer) in the Workspace's own dialog, its heading in colour; zenity --forms if that cannot
    run. question: plain text shown whole above the fields (an agent's question), never cut. watch: the question the
    own dialog watches while it is open (listbox.py); zenity cannot. opened: the box opens by itself, so it is the own
    dialog's or none (NotShown). Returns the typed text,
    or None when cancelled, or when the question could not be shown whole: no answer is collected to a question that
    was not read."""
    own = getattr(ws, 'own_dialog', None)
    if own and _system.PALETTE:
        # A question's form (heading given) has no label over its one field, which starts at about four lines.
        shape = [{'multiline': True, 'height': 92, 'name': label} if heading else
                 {'label': _system.PALETTE.pango(label), 'multiline': True} for label in fields]
        found = own({'title': heading or _system.PALETTE.pango(title), 'window_title': title, 'text': text, 'fields': shape,
                     'ok': ok, 'width': width, 'height': height, **({'question': question} if question else {}),
                     **({'watch': watch} if watch else {}),
                     **({'opened': True} if opened else {}),
                     **({'question_markup': read_words(ws, question)} if question else {})})
        if found is not None:
            return found[1] if found[0] == 0 else None
    if opened:
        raise NotShown
    if heading:                 # zenity shows the same words in the same order
        text = heading + '\n' + text
    if question:
        question = marks.plain(question)   # zenity reads no markup for these: the words without their marks
        shown = wrapped(question)
        if len(question) <= LABEL_CHARS and shown.count('\n') < LABEL_LINES:
            text += '\n\n' + words(ws, shown)
        else:
            # Too long for zenity's label: the whole question first, as text that scrolls, then the answer box.
            read = ws.run(['zenity', '--text-info', '--title=' + title, f'--width={width}', '--height=520',
                           '--ok-label=Answer it'], check=False, env=ws.themed(), input=question)
            if read.returncode != 0:
                return None
            text += '\n\n' + words(ws, 'Your answer to the question you just read.')
    args = ['zenity', '--forms', '--title=' + title, f'--width={width}', '--text=' + text]
    args += ['--add-multiline-entry=' + (' ' if heading else label) for label in fields] + ['--ok-label=' + ok]
    result = ws.run(args, check=False, env=ws.themed())
    return result.stdout.rstrip('\n') if result.returncode == 0 else None


def headed(ws, when, role, who, said=''):
    """One heading line, the same in every box: the time (blue), who (its role's colour, bold), then what it did, in
    red: the box exists because something needs the human ("asks you", "cannot go on without you"; red = needs
    you in the palette)."""
    line = coloured(ws.markup(when), TIME_COLOUR) + '   ' if when else ''
    if who:
        line += coloured(ws.markup(who), ROLE_COLOURS.get(role, TEXT_COLOUR))
    if said:
        line += ' ' + coloured(ws.markup(said), PROBLEM_COLOUR)
    return line


def words(ws, text):
    """The words to read, in pure white, line by line: the Workspace's markup() turns every control character,
    line breaks too, into a space, which put a wrapped question back on one line as wide as the screen (seen on a
    photograph of the real box, 2026-12-10; the tests' stand-in markup had hidden it)."""
    return '\n'.join(coloured(ws.markup(line.expandtabs(4)), TEXT_COLOUR, bold=False) if line.strip() else ''
                     for line in text.split('\n'))


def read_words(ws, text):
    """words() for what an agent wrote to be read, its notes and questions: the marks it uses are shown as what they
    mean (marks.py; decision: notes-without-marks). Never for the person's own words, which stay letter for letter.
    Bold words lose their marks and no more: the boxes' text is bold already, and a heavier weight looks the same."""
    shown = []
    for lead, pieces in marks.lines(text):
        line = ws.markup(lead.expandtabs(4)) if lead else ''
        for said, _, code in pieces:
            part = ws.markup(said.expandtabs(4))
            line += f'<tt>{part}</tt>' if code else part
        shown.append(coloured(line, TEXT_COLOUR, bold=False) if lead or line.strip() else '')
    return '\n'.join(shown)


def wrapped(text, width=88):
    """Text for a dialog, wrapped line by line: zenity's form never wraps its label, so one long paragraph made the
    answer box as wide as the screen (fixed in agent-pair 2026-12-08, missed here 2026-12-09). Lists keep their lines."""
    lines = [textwrap.fill(' '.join(line.split()), width, subsequent_indent='  ' if line.lstrip()[:2] in ('- ', '* ') else '')
             if line.strip() else '' for line in text.strip().splitlines()]
    return '\n'.join(lines)


def read_answer(found):
    """What the own dialog's structured result says; anything unreadable is a Cancel."""
    try:
        answer = json.loads(found[1]) if found[1] else {}
    except ValueError:
        answer = {}
    return answer if isinstance(answer, dict) and 'action' in answer else {'action': 'cancel'}


def reader(ws, title, markup):
    """A box only to be read, with Close: as tall as its words up to three quarters of the screen, then it scrolls, its
    heading and button in view (decision: notes-and-questions-are-read-whole). zenity's text box, which scrolls too,
    where the own dialog cannot run."""
    own = getattr(ws, 'own_dialog', None)
    if own and _system.PALETTE and own({'title': _system.PALETTE.pango(title), 'window_title': title, 'read': markup, 'ok': 'Close',
                                'cancel': None, 'width': 700}) is not None:
        return
    ws.run(['zenity', '--text-info', '--title=' + title, '--width=700', '--height=600', '--ok-label=Close'],
           check=False, env=ws.themed(), input=html.unescape(re.sub(r'<[^>]*>', '', markup)))


class NotShown(Exception):
    """The Workspace's own dialog cannot show a box that opens by itself; zenity is never opened by a relay."""


def told(ws, relay, happened, facts):
    """A message with only Close: what happened, once."""
    title = place_label(ws, relay) + ' · ' + happened
    own = getattr(ws, 'own_dialog', None)
    if own and _system.PALETTE:
        if own({'heading': title, 'window_title': title, 'facts': facts, 'ok': 'Close', 'cancel': None,
                'kinds': {'Close': 'hold'}, 'width': 520}) is not None:
            return
    ws.dialog('info', place_label(ws, relay), '\n'.join([title, *facts]))
