"""The one colour palette of the Workspace, the relay and the terminal: wherever a role word or a time shows, it
is coloured.

A colour means one thing everywhere. This module is the only place the colours are written down for programs:
menu.py, workspace.py, listbox.py and agent-pair read them from here, and tests check that the hand-written copies
(the tmux pane labels in ~/.config/tmux/workspace.conf, the terminal theme, the dialog stylesheet) agree.

Three painters colour every role word (orchestrator, researcher, auditor, coder; plural and possessive too), every
mention of the human (you, your) and every clock time or length of time, each for its target:
    pango(text)  dialogs (GTK markup)    tmux(text)  menus and labels (#[fg=...])    ansi(text)  a terminal
Each escapes the text for its target first, so a stray '<' or '#' never breaks the line."""
import html
import re
import sys

# --- the palette: meaning -> colour -----------------------------------------------------------------------------------
TIME = '#89b4fa'          # a clock time, a wait's length (in pane labels the same blue is Working)
ROLES = {
    'orchestrator': '#cba6f7',  # purple
    'researcher': '#6cf3dc',    # teal
    'auditor': '#f5c451',       # gold
    'coder': '#ffa891',         # light coral
    'you': '#ff91c8',           # rose: the human
}
DONE = '#a6e3a1'          # finished
PROBLEM = '#ff5555'       # needs you, a problem
PAUSED = '#f9e2af'        # paused, the PC shutdown
READ = '#ffffff'          # words the human is meant to read
TEXT = '#e4e4e4'          # ordinary text
SIDE = '#9698a8'          # side remarks only
EDGE = '#2f2f2f'          # faint edges
BACKGROUND = '#000000'

# The terminal's 16 colours (the Ghostty theme amoled-black), each slot carrying a palette meaning so every program
# that prints in colour speaks the same language: red problem, green finished, yellow paused, blue time, magenta
# orchestrator, cyan researcher; bright red coder, bright yellow auditor, bright magenta you.
TERMINAL = {0: EDGE, 1: PROBLEM, 2: DONE, 3: PAUSED, 4: TIME, 5: ROLES['orchestrator'], 6: ROLES['researcher'], 7: TEXT,
            8: SIDE, 9: ROLES['coder'], 10: '#bdebb9', 11: ROLES['auditor'], 12: '#a6c7fb', 13: ROLES['you'],
            14: '#afeae0', 15: READ}


ACTIVE = TIME             # "Active" / "Working": the same blue in the pane labels and the Workspaces list
# Ages in the Workspaces list: under a day green, a day or more coral, the whole phrase in one colour. Coral is the coder's
# colour, free in a list where no role names show; a clock time (17:35) stays blue everywhere.
AGE_TODAY = DONE
AGE_OLDER = ROLES['coder']

# Dialog buttons by what they do: a faint edge of this colour at rest, all rose on hover.
# The first word of the label decides; anything else is the action the box offers (Open, Choose, Start, Send...).
BUTTON_COLOURS = {'go': TIME, 'yes': DONE, 'hold': PAUSED, 'plain': None}
_BUTTON_WORDS = {'yes': ('new', 'create', 'yes', 'ok'), 'hold': ('cancel', 'no', 'close', 'keep'),
                 'plain': ('back', 'other')}


def button_kind(label):
    """'go' (blue), 'yes' (green), 'hold' (amber: leaves things as they are, never red, which means needs you) or
    'plain', for a dialog button's label."""
    first = (str(label).replace('_', '').split() or [''])[0].lower()
    return next((kind for kind, words in _BUTTON_WORDS.items() if first in words), 'go')


def rgb(colour):
    return tuple(int(colour[i:i + 2], 16) for i in (1, 3, 5))


# --- what gets coloured -----------------------------------------------------------------------------------------------
# Role words in any case, plural or possessive: "Orchestrator", "the coder's", "auditors". The human: you, your,
# yours (also "You" at the start of a line). A clock time (14:30) or a length of time (20 minutes, 1.5 hours, 30m).
WORDS = re.compile(r"\b(?:(?P<orchestrator>orchestrators?)|(?P<researcher>researchers?)|(?P<auditor>auditors?)"
                   r"|(?P<coder>coders?)|(?P<you>you|your(?! request)|yours))(?:'s)?\b", re.I)
TIMES = re.compile(r'\b\d{1,2}:\d{2}(?::\d{2})?\b|\b\d+(?:\.\d+)?[ -]?(?:seconds?|minutes?|hours?|days?)\b|\b\d+(?:\.\d+)?[hm]\b')


def marks(text, you=True):
    """The spans to colour: [(start, end, colour)], role words first, then times outside them."""
    found = []
    for match in WORDS.finditer(text):
        role = match.lastgroup
        if role == 'you' and not you:
            continue
        found.append((match.start(), match.end(), ROLES[role]))
    for match in TIMES.finditer(text):
        if not any(start <= match.start() < end for start, end, _ in found):
            found.append((match.start(), match.end(), TIME))
    return sorted(found)


def _paint(text, escape, wrap, base=None, you=True):
    out, last = [], 0
    for start, end, colour in marks(text, you):
        out.append(wrap(escape(text[last:start]), base) if base else escape(text[last:start]))
        out.append(wrap(escape(text[start:end]), colour))
        last = end
    out.append(wrap(escape(text[last:]), base) if base else escape(text[last:]))
    return ''.join(out)


def _clean(text):
    return re.sub(r'[\x00-\x08\x0b-\x1f\x7f]', ' ', str(text))


def pango(text, base=None, you=True, bold=True):
    """GTK markup for a dialog's heading, text or row. base: the colour of the rest of the text (None: the theme's)."""
    def wrap(part, colour):
        if not part:
            return ''
        inner = f'<b>{part}</b>' if bold and colour != base else part
        return f'<span foreground="{colour}">{inner}</span>'
    return _paint(_clean(text), lambda part: html.escape(part, quote=False), wrap, base, you)


def tmux(text, base=None, you=True):
    """A tmux format for a menu row or a label: '#' doubled, each coloured word between #[fg=...] and back."""
    reset = f'#[fg={base}]' if base else '#[fg=default]'

    def wrap(part, colour):
        return f'#[fg={colour}]{part}{reset}' if part else ''
    return _paint(_clean(text).replace('\n', ' '), lambda part: part.replace('#', '##'), wrap, None, you)


def ansi(text, base=None, you=True, bold=True):
    """Terminal colour codes (24-bit), for programs printing to a terminal; never for files or pipes."""
    def code(colour):
        r, g, b = rgb(colour)
        return f'\x1b[{"1;" if bold else ""}38;2;{r};{g};{b}m'

    def wrap(part, colour):
        return f'{code(colour)}{part}\x1b[0m' if part else ''
    return _paint(str(text), lambda part: part, wrap, base, you)


# Status words in command-line tools: what worked green, what is held back amber, what failed or needs you red
# ("not listed", "not linked": ai-memory status; a bare lowercase "not" stays plain, it is in ordinary sentences).
STATUS = re.compile(r'\b(?:(?P<done>OK|ok|fits|Finished|finished|done|passed|running)|(?P<paused>CAUTION|warning|Paused|paused)'
                    r'|(?P<problem>STOP|NOT|failed|FAILED|error|cannot|MISSING|refused|missing|not listed|not linked))\b')


def terminal(text, base=None):
    """A line a command-line tool prints for a person: role words, the human, times and status words in colour."""
    out, last = [], 0
    spans = marks(text)
    for match in STATUS.finditer(text):
        if not any(start <= match.start() < end for start, end, _ in spans):
            spans.append((match.start(), match.end(), {'done': DONE, 'paused': PAUSED, 'problem': PROBLEM}[match.lastgroup]))
    for start, end, colour in sorted(spans):
        out.append(ansi(text[last:start], base, you=False) if base else text[last:start])
        out.append(ansi(text[start:end], colour))
        last = end
    out.append(ansi(text[last:], base, you=False) if base else text[last:])
    return ''.join(out)


def wanted(stream):
    """Whether to colour what goes to this stream: a terminal a person reads (an agent's captured output stays
    plain), unless NO_COLOR is set; CLICOLOR_FORCE=1 forces it (the Agent jobs tab runs a tool under `watch --color`)."""
    import os
    if os.environ.get('NO_COLOR'):
        return False
    if os.environ.get('CLICOLOR_FORCE', '0') not in ('', '0'):
        return True
    try:
        return stream.isatty()
    except (AttributeError, ValueError):
        return False


def plain(text):
    """The text with every colour code and markup removed (for tests and for widths)."""
    text = re.sub(r'\x1b\[[0-9;]*m', '', str(text))
    text = re.sub(r'#\[[^\]]*\]', '', text).replace('##', '#')
    return html.unescape(re.sub(r'<[^>]+>', '', text))


if __name__ == '__main__' and sys.argv[1:] == ['--paint']:  # For shell tools: `... | palette.py --paint`.
    for line in sys.stdin:
        sys.stdout.write(terminal(line) if wanted(sys.stdout) else line)
        sys.stdout.flush()
elif __name__ == '__main__':  # A sample of every meaning, in this terminal.
    for name, colour in [('time 14:30', TIME)] + [(role, c) for role, c in ROLES.items()] + [
            ('finished', DONE), ('needs you', PROBLEM), ('paused', PAUSED), ('read this', READ), ('side remark', SIDE)]:
        print(ansi(name, base=colour) if name not in ROLES else ansi(name))
    print(ansi('The coder answered the auditor at 14:32; the orchestrator waits 20 minutes for you.'))
