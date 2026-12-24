"""What the relay shows a person in a terminal: the strip's colours (from the Workspace palette when it is installed,
the fallback values otherwise), paint, colour and strip_lines, the Relay label's word and colour, the relay
title of a pane border, and the relay log and conversation views the menu opens as tabs."""
from __future__ import annotations

import os
from pathlib import Path
import re
import shutil

from . import system
from .shared.settings import ROLES
from .system import Late, read_json

print = Late(system, 'print')
time = Late(system, 'time')


# The Workspace palette (shared with the pane labels in workspace.conf and the window title), all
# bold on the pure-black terminal. A colour always means one thing. State: working blue, finished
# green, needs you red, ready grey. Who: orchestrator purple, coder light coral, you rose.
# Everything else is white; the message being passed on is grey.
WHITE, GREY = (228, 228, 228), (150, 152, 168)
# A four-agent relay adds the researcher (bright teal) and the auditor (bright gold), a little brighter than
# the pair colours. The same colours are in workspace.conf's pane labels.
ROLE_COLOURS = {'orchestrator': (203, 166, 247), 'coder': (255, 168, 145), 'you': (255, 145, 200),
                'researcher': (108, 243, 220), 'auditor': (245, 196, 81)}
ROLE_HEX = {role: '#%02x%02x%02x' % rgb for role, rgb in ROLE_COLOURS.items()}
DIM = (108, 112, 134)  # A passed-on message: the quietest text in the strip.
AMBER = (249, 226, 175)  # Anything about the shutdown, as on the Relay label's ⏻ flag.
# Paused has a colour (Finished had green and Stuck red, but Paused was plain white).
PAUSED = AMBER  # The same pale amber as the PC-off flag (chosen over orange).
TONES = {'': WHITE, 'quiet': GREY, 'problem': (255, 85, 85), 'done': (166, 227, 161), 'shutdown': AMBER,
         'paused': PAUSED}
# Inside the strip blue always means a time: each line's clock, a wait's length, a check-in time.
# The pane labels use the same blue for Working and Round N, which never appears inside the strip.
BLUE = (137, 180, 250)
FOR_YOU = (255, 255, 255)  # Words the human is meant to read (a note, a question): pure white, never grey.
TIMES = re.compile(r'\b\d{1,2}:\d{2}(?::\d{2})?\b|\b\d+(?:\.\d+)?[ -]?(?:seconds?|minutes?|hours?)\b')
# The relay's own name, as its label shows it: white whatever the line's tone. Every other name (the roles and the
# human) is the palette's to find, from the role catalogue (decision: role-catalogue).
RELAY_WORD = re.compile(r'\bRelay\b')
# Red inside a line of the normal colour: a question nobody answered in time, as the Questions list shows it.
UNANSWERED = re.compile(r'\bUnanswered\b')


def _palette():
    """The Workspace's one palette (~/.local/share/workspace/palette.py, 2026-12-12); None when it is not installed,
    and then the colours written above stand."""
    import importlib.util
    path = Path(os.environ.get('WORKSPACE_PALETTE', Path.home() / '.local/share/workspace/palette.py'))
    try:
        spec = importlib.util.spec_from_file_location('workspace_palette', path)
        module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(module)
        return module
    except (OSError, ImportError, AttributeError):
        return None


PALETTE = _palette()
if PALETTE:
    ROLE_COLOURS = {role: PALETTE.rgb(colour) for role, colour in PALETTE.ROLES.items()}
    ROLE_HEX = dict(PALETTE.ROLES)
    WHITE, GREY, BLUE, FOR_YOU = (PALETTE.rgb(PALETTE.TEXT), PALETTE.rgb(PALETTE.SIDE), PALETTE.rgb(PALETTE.TIME),
                                  PALETTE.rgb(PALETTE.READ))
    AMBER = PAUSED = PALETTE.rgb(PALETTE.PAUSED)
    TONES = {'': WHITE, 'quiet': GREY, 'problem': PALETTE.rgb(PALETTE.PROBLEM), 'done': PALETTE.rgb(PALETTE.DONE),
             'shutdown': AMBER, 'paused': PAUSED}
    TIMES = PALETTE.TIMES  # One idea of a time everywhere (also "40m", "2 days"), 2026-12-12.


def paint(text, rgb, bold=True):
    return f'\x1b[{"1;" if bold else ""}38;2;{rgb[0]};{rgb[1]};{rgb[2]}m{text}\x1b[0m' if text else ''


def colour(text, base, names=True, bold=True, you=True, alarm=False):
    """The sentence in its tone's colour, every mention of an agent or the human in theirs, and times in blue.
    you=False: words one agent wrote to another, where "you" is that agent, not the human (left in the base colour).
    alarm: the relay's own words about an event, where Unanswered is red.
    The names are the palette's marks(); without a palette only the times and the word Relay stand out."""
    marks = [(start, end, PALETTE.rgb(hex_)) for start, end, hex_ in PALETTE.marks(text, you)] if names and PALETTE else []
    if names:
        marks += [(m.start(), m.end(), WHITE) for m in RELAY_WORD.finditer(text)
                  if not any(start <= m.start() < end for start, end, _ in marks)]
    if alarm:
        marks += [(m.start(), m.end(), TONES['problem']) for m in UNANSWERED.finditer(text)]
    marks += [(m.start(), m.end(), BLUE) for m in TIMES.finditer(text)
              if not any(start <= m.start() < end for start, end, _ in marks)]
    parts, last = [], 0
    for start, end, rgb in sorted(marks):
        parts.append(paint(text[last:start], base, bold))
        parts.append(paint(text[start:end], rgb, bold))
        last = end
    parts.append(paint(text[last:], base, bold))
    return ''.join(parts)


def strip_lines(text, tone='', detail='', message='', columns=None, for_you=False, moment=None):
    """A relay strip line: the clock in blue, what is happening in white (or its tone), then after a dot the
    particulars in grey (times in blue), then a passed-on message in dark grey, its words never coloured. Words
    meant for the human to read (a note, a question: for_you) are white instead."""
    stamp = time.strftime('%H:%M', moment) if moment else time.strftime('%H:%M')
    columns = columns or shutil.get_terminal_size().columns
    ordered = ((' '.join(message.split()), True), (detail, False)) if for_you else ((detail, False), (' '.join(message.split()), True))
    parts = [(part, plain) for part, plain in ordered if part]  # Words for the human come first, so they are not cut.
    room = columns - len(stamp) - len(text) - 3 if columns >= 100 else max(20, columns - 9)
    tail = ''
    for part, plain in parts:
        if room <= 4:
            break
        shown = part if len(part) <= room - 3 else part[:max(room - 4, 0)] + '…'
        tail += paint(' · ', WHITE) + (colour(shown, FOR_YOU if for_you else DIM, you=for_you) if plain else colour(shown, GREY))
        room -= len(shown) + 3
    line = paint(stamp, BLUE) + '  ' + colour(text, TONES[tone], alarm=True)
    if columns >= 100:
        return [line + tail]  # The wide bottom strip: the action and its particulars share one line.
    return [line] + (['     ' + tail] if tail else [])


# The pane label colours (workspace.conf), for the same words in dialogs.
LABEL_COLOURS = {'paused': '#f9e2af', 'blue': '#89b4fa', 'green': '#a6e3a1', 'red': '#ff5555', 'grey': '#9698a8', 'amber': '#f9e2af',
                 'white': '#e4e4e4', 'orchestrator': '#cba6f7', 'coder': '#ffa891'}


def relay_label(status, members=ROLES):
    """The Relay pane's state word, as its border shows it, and its colour. members: the relay's roles, each of which
    must be ready before it says Ready."""
    mode, reason, round_ = status.get('mode', 'running'), status.get('reason', ''), status.get('round', 0)
    if status.get('shape') == 'four' or status.get('protocol') == 4:
        round_ = status.get('phase') not in (None, 'setup', 'done')  # Four agents and version 4 have phases, not rounds.
    if mode == 'running' and status.get('question'):
        text = 'Clarification requested'
    elif mode == 'running' and round_:
        text = 'Active'  # The relay at work, blue like Working; the round count lives in the strip.
    elif mode == 'running':
        text = 'Ready' if all(status.get(role + '_ready') for role in members) else 'Starting'
    elif mode == 'waiting':
        # A loop, no progress, nothing after check-ins or a stall twice: Stalled. PAIR-STUCK: Stuck.
        text = {'done': 'Finished', 'needs you': 'Stuck', 'error': 'Error'}.get(reason, 'Stalled')
    elif mode == 'paused':
        text = 'Unreachable' if reason == 'delivery failed' else 'Paused'
    else:
        text = {'by you': 'Stopped', 'done': 'Finished', 'parked': 'Stuck'}.get(reason, 'Error')
    colour = ('blue' if text in ('Active', 'Starting') else 'green' if text == 'Finished' else
              'paused' if text == 'Paused' else 'grey' if text in ('Ready', 'Stopped') else 'red')
    return text, colour


def relay_title(number, members):
    """ "Relay 2 · Agent 2 → Agent 1", each agent's name in its role's colour, from the top of the hierarchy down
   ; the pane border draws the #[fg=…] styles. members: [(role, name)] in order."""
    names = (f'#[fg={ROLE_HEX.get(role, "#e4e4e4")}]{name}#[fg=#e4e4e4]' for role, name in members)
    return f'Relay {number} · ' + ' → '.join(names)


def plain_title(title):
    """A relay title without its colour styles, for dialogs and tests."""
    return re.sub(r'#\[[^\]]*\]', '', title)


# --- the relay log and the conversation, in colours ------------------------

LOG_STAMP = re.compile(r'(\d\d:\d\d)(?::\d\d)?  (.*)')
LOG_FOR_YOU = re.compile(r'Note for you|asks you|cannot go on without you|needs you')
LOG_TONES = (('problem', re.compile(r'asks you|cannot go on|did not take|stalled|stuck|Parked|problem|failed|crash', re.I)),
             ('done', re.compile(r'^✓|^Resumed')), ('paused', re.compile(r'^Paused|Paused by')),
             ('shutdown', re.compile(r'shuts? down|PC ')))
TALK_DATE = re.compile(r'## \d{4}-\d\d-\d\d')
TALK_HEAD = re.compile(r'### (\d\d:\d\d)(?::\d\d)? · (.*)')


def log_row(row):
    """A plain relay.log line in the palette, for a relay that began before the coloured copy existed: the clock
    blue, agents in their colours, particulars grey, words for the human white."""
    match = LOG_STAMP.fullmatch(row)
    if not match:
        return paint(row, GREY)
    text, _, rest = match[2].partition(' · ')
    tone = next((name for name, pattern in LOG_TONES if pattern.search(text)), '')
    line = paint(match[1], BLUE) + '  ' + colour(text, TONES[tone], alarm=True)
    if rest:
        line += paint(' · ', WHITE) + (colour(rest, FOR_YOU) if LOG_FOR_YOU.search(text) else colour(rest, GREY))
    return line


def talk_row(row):
    """A conversation.md line in the palette: a heading's clock blue and its agents in their colours, a control
    word's line bold, the words themselves white."""
    if TALK_DATE.fullmatch(row):
        return '\n' + paint(row[3:], GREY)   # a new day (decision: relay-comes-back-v4-0-9)
    match = TALK_HEAD.fullmatch(row)
    if match:
        return '\n' + paint(match[1], BLUE) + '  ' + colour(match[2], WHITE)
    if re.match(r'\s*\[(?:relay|orchestrator|researcher|auditor|coder|human)\b[^\]]*\]\s*$', row):
        return colour(row, GREY)  # The bracket the relay put on top of a message.
    if re.match(r'\s*(?:PAIR[-_ ][A-Z]+\b|READY\b|---\s*$)', row):
        return colour(row, WHITE)
    return colour(row, FOR_YOU, bold=False, you=False)  # Words between agents: their "you" is an agent.


def view(directory, what, follow=False):
    """The relay log or the conversation, printed in the Workspace palette (the same colours
    in every terminal-like view): times blue, each agent in its colour, words to read white. follow: keep printing
    what is added, for the tab the menu opens."""
    directory = Path(directory)
    config = read_json(directory / 'config.json', {}) or {}
    name = f"Relay {config.get('number')}" if config.get('number') else 'Relay'
    if what == 'log':
        path = directory / 'relay.ansi'
        render = (lambda row: row)
        if not path.exists():
            path, render = directory / 'relay.log', log_row
    else:
        path, render = directory / 'conversation.md', talk_row
    print(paint(f'{name} · {"Relay log" if what == "log" else "Conversation"}', WHITE) + paint(
        '  ·  scroll with the mouse wheel' + (' · Ctrl+C closes this tab' if follow else ''), GREY), flush=True)
    if not path.exists():
        print(paint('Nothing yet.', GREY), flush=True)
        if not follow:
            return
    while not path.exists():
        time.sleep(1)
    blank = False
    with path.open() as file:
        while True:
            row = file.readline()
            if row.endswith('\n'):
                if not row.strip():
                    if not blank and what != 'log':
                        print(flush=True)
                    blank = True
                    continue
                shown = render(row.rstrip('\n'))
                print(shown.lstrip('\n') if blank else shown, flush=True)  # One empty line between parts, never two.
                blank = False
            elif not follow:
                if row:
                    print(render(row), flush=True)
                return
            else:
                if row:
                    file.seek(file.tell() - len(row.encode()))  # A line still being written: read it again whole.
                time.sleep(0.5)
