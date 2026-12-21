"""The one colour palette of the Workspace, the relay and the terminal: wherever a role word or a time shows, it
is coloured.

A colour means one thing everywhere. This module is the only place the colours are written down for programs:
menu.py, workspace.py, listbox.py and agent-pair read them from here, and tests check that the hand-written copies
(the tmux pane labels in ~/.config/tmux/workspace.conf, the terminal theme, the dialog stylesheet) agree.

Who the roles are (their ids, names and spellings) is written once, in the role catalogue roles.toml (beside this file
once installed; payload/shared/roles.toml in the repository). The painters build their role words from it, so a role
added there, with its colour in ROLE_COLOURS, is coloured everywhere with no other edit.

Three painters colour every role word (orchestrator, researcher, auditor, coder; plural and possessive too), every
mention of the human (you, your) and every clock time or length of time, each for its target:
    pango(text)  dialogs (GTK markup)    tmux(text)  menus and labels (#[fg=...])    ansi(text)  a terminal
Each escapes the text for its target first, so a stray '<' or '#' never breaks the line."""
from dataclasses import dataclass
import html
from pathlib import Path
import re
import sys
import tomllib

# --- the palette: meaning -> colour -----------------------------------------------------------------------------------
TIME = '#89b4fa'          # a clock time, a wait's length (in pane labels the same blue is Working)
# One colour per role, under the colour key its catalogue entry names (roles.toml). A new role gets its colour here
# first: a colour no other meaning has, not close in hue to one.
ROLE_COLOURS = {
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
TERMINAL = {0: EDGE, 1: PROBLEM, 2: DONE, 3: PAUSED, 4: TIME, 5: ROLE_COLOURS['orchestrator'],
            6: ROLE_COLOURS['researcher'], 7: TEXT, 8: SIDE, 9: ROLE_COLOURS['coder'], 10: '#bdebb9',
            11: ROLE_COLOURS['auditor'], 12: '#a6c7fb', 13: ROLE_COLOURS['you'], 14: '#afeae0', 15: READ}


ACTIVE = TIME             # "Active" / "Working": the same blue in the pane labels and the Workspaces list
# Ages in the Workspaces list: under a day green, a day or more coral, the whole phrase in one colour. Coral is the coder's
# colour, free in a list where no role names show; a clock time (17:35) stays blue everywhere.
AGE_TODAY = DONE
AGE_OLDER = ROLE_COLOURS['coder']
# A pinned workspace's star in the Workspaces list: the auditor's gold, free there by the same rule as AGE_OLDER
# (decision: workspaces-kept-and-pinned).
PINNED = ROLE_COLOURS['auditor']

# Dialog buttons by what they do: a faint edge of this colour at rest, all rose on hover.
# The first word of the label decides; anything else is the action the box offers (Open, Choose, Start, Send...).
# Pin and Unpin (the Workspaces list's fourth button) take the orchestrator's purple, free there by the same rule.
BUTTON_COLOURS = {'go': TIME, 'yes': DONE, 'hold': PAUSED, 'plain': None, 'pin': ROLE_COLOURS['orchestrator']}
_BUTTON_WORDS = {'yes': ('new', 'create', 'yes', 'ok'), 'hold': ('cancel', 'no', 'close', 'keep'),
                 'plain': ('back', 'other'), 'pin': ('pin', 'unpin')}


def button_kind(label):
    """'go' (blue), 'yes' (green), 'hold' (amber: leaves things as they are, never red, which means needs you), 'pin'
    (purple: Pin and Unpin) or 'plain', for a dialog button's label."""
    first = (str(label).replace('_', '').split() or [''])[0].lower()
    return next((kind for kind, words in _BUTTON_WORDS.items() if first in words), 'go')


def rgb(colour):
    return tuple(int(colour[i:i + 2], 16) for i in (1, 3, 5))


# --- the roles: the catalogue roles.toml (decision: role-catalogue) ------------------------------------------------------
class CatalogueError(ImportError):
    """roles.toml is missing or wrong. An ImportError, so every program that loads this module by path, and guards that
    load (menu.py, workspace.py, agent-pair, agent-budget, ai-memory), carries on as it does without a palette."""


@dataclass(frozen=True)
class Role:
    id: str            # stable: relay configs, journals and pane options store it
    name: str          # how a label shows it
    colour_key: str    # its key in ROLE_COLOURS
    colour: str        # the colour itself
    words: tuple       # every spelling coloured as this role: the id, the name, the aliases (first spelling kept)
    legacy: tuple      # ids older relay folders stored; resolved by role(), never coloured
    person: bool       # the person at the screen ("you"): left plain where "you" is an agent
    exceptions: tuple  # phrases that start with one of its words but do not mean it ("your request")


def catalogue_path():
    """roles.toml beside this file (installed), else in this checkout's payload/shared."""
    here = Path(__file__).parent
    for path in (here / 'roles.toml', Path(__file__).resolve().parent.parent / 'shared' / 'roles.toml'):
        if path.is_file():
            return path
    raise CatalogueError(f'the role catalogue roles.toml is missing beside {Path(__file__).name} (in {here})')


def load_roles(path=None, colours=None):
    """The catalogue's roles, in its order, each checked: a role without a colour, or a word two roles claim, would
    paint a person's words wrongly everywhere, so it stops the import instead (CatalogueError)."""
    path, colours = Path(path or catalogue_path()), ROLE_COLOURS if colours is None else colours
    try:
        data = tomllib.loads(path.read_text(encoding='utf-8'))
    except (OSError, UnicodeDecodeError, tomllib.TOMLDecodeError) as error:
        raise CatalogueError(f'the role catalogue {path.name} cannot be read: {error}') from error
    if data.get('format') != 1:
        raise CatalogueError(f'{path.name}: format = 1 expected, found {data.get("format")!r}')
    roles, owner = [], {}
    for number, entry in enumerate(data.get('role', []), 1):
        where = f'{path.name} role #{number}'
        if not all(isinstance(entry.get(key), str) and entry[key].strip() for key in ('id', 'name', 'colour')):
            raise CatalogueError(f'{where}: needs id, name and colour')
        if not re.fullmatch(r'[a-z][a-z0-9_-]*', entry['id']):
            raise CatalogueError(f'{where}: id {entry["id"]!r} must be lower-case letters, digits, - and _')
        if entry['colour'] not in colours:
            raise CatalogueError(f'{where} ({entry["id"]}): its colour {entry["colour"]!r} is not in ROLE_COLOURS; '
                                 'add the colour to the palette first')
        lists = {key: entry.get(key, []) for key in ('aliases', 'legacy', 'except')}
        if not all(isinstance(value, list) and all(isinstance(item, str) and item.strip() for item in value)
                   for value in lists.values()) or not isinstance(entry.get('person', False), bool):
            raise CatalogueError(f'{where} ({entry["id"]}): aliases, legacy and except are lists of words, person is '
                                 'true or false')
        words = []
        for word in (entry['id'], entry['name'], *lists['aliases']):
            if word.lower() not in (seen.lower() for seen in words):
                words.append(word)
        for word in [*words, *lists['legacy']]:
            if owner.setdefault(word.lower(), entry['id']) != entry['id']:
                raise CatalogueError(f'{where}: {word.lower()!r} belongs to {owner[word.lower()]} already')
        for phrase in lists['except']:
            if not any(phrase.lower().startswith(word.lower() + ' ') for word in words):
                raise CatalogueError(f'{where}: except {phrase!r} does not start with one of its words')
        roles.append(Role(entry['id'], entry['name'], entry['colour'], colours[entry['colour']], tuple(words),
                          tuple(lists['legacy']), entry.get('person', False), tuple(lists['except'])))
    if not roles:
        raise CatalogueError(f'{path.name}: no [[role]]')
    return tuple(roles)


def role_words(roles):
    """The matcher of every role's words, built from the catalogue (no word list written by hand), and which role
    each of its groups is: (regex, {group: Role}). A role's words also in the plural and possessive; the person's only
    as listed. Longer spellings are tried first, so "your" is never read as "you" and a two-word alias wins."""
    def spaced(words):  # Any run of spaces between the words of a phrase.
        return r'\s+'.join(re.escape(part) for part in words.split())

    alternatives = []
    for role in roles:
        for word in role.words:
            rest = [phrase[len(word):] for phrase in role.exceptions if phrase.lower().startswith(word.lower() + ' ')]
            pattern = spaced(word) + ('' if role.person else 's?')
            alternatives.append((len(word), pattern + ''.join(rf'(?!\s+{spaced(part)})' for part in rest), role))
    alternatives.sort(key=lambda item: -item[0])
    groups = {f'w{number}': role for number, (_, _, role) in enumerate(alternatives)}
    body = '|'.join(f'(?P<w{number}>{pattern})' for number, (_, pattern, _) in enumerate(alternatives))
    return re.compile(rf"\b(?:{body})(?:'s)?\b", re.I), groups


CATALOGUE = load_roles()
ROLES = {role.id: role.colour for role in CATALOGUE}   # role id -> its colour, the person ('you') included
_BY_WORD = {word.lower(): role for role in CATALOGUE for word in (*role.words, *role.legacy)}


def role(word):
    """The catalogue's Role for an id, a name, an alias or an old stored id, in any case; None for anything else (a pane
    name such as "Agent 3" is not a role)."""
    return _BY_WORD.get(str(word).strip().lower())


# --- what gets coloured -----------------------------------------------------------------------------------------------
# Role words from the catalogue, in any case, plural or possessive: "Orchestrator", "the coder's", "auditors". The
# human: you, your, yours, human (also "You" at the start of a line). A clock time (14:30) or a length of time
# (20 minutes, 1.5 hours, 30m).
WORDS, _WORD_ROLES = role_words(CATALOGUE)
TIMES = re.compile(r'\b\d{1,2}:\d{2}(?::\d{2})?\b|\b\d+(?:\.\d+)?[ -]?(?:seconds?|minutes?|hours?|days?)\b|\b\d+(?:\.\d+)?[hm]\b')


def marks(text, you=True):
    """The spans to colour: [(start, end, colour)], role words first, then times outside them."""
    found = []
    for match in WORDS.finditer(text):
        who = _WORD_ROLES[match.lastgroup]
        if who.person and not you:
            continue
        found.append((match.start(), match.end(), who.colour))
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
