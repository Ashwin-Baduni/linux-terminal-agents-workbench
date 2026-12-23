"""The guard on typing: the relay pastes into an agent's input box only when the box was seen empty, and presses Enter
only when the box then shows exactly the paste it expected (decision: the-relay-does-not-type-over-a-draft).

It is best effort, and says so. What it reads is the screen, twice, around each write; what it cannot see it cannot
catch. Not caught:
  - a different paste of the same size that replaces the relay's before the first check after the paste;
  - a key pressed between the last check and Enter;
  - a change that leaves the screen as it was between two checks ("no change observed" is not "no change");
  - a space lost where a row wraps, or a space at the end of a row;
  - the client switched for another in the last instant;
  - bracketed paste itself: tmux sends the paste brackets only when the client asked for them, and that the three
    supported clients ask for them was measured on their current versions, not read at each paste (tmux shows no
    such flag).

Three outcomes, and nothing in between:
  queued   nothing was written to the pane: the message stays queued, with the reason;
  held     a paste may be in the box and Enter was not pressed: the relay will not paste again, and the person checks;
  entered  Enter was pressed after the expected paste was seen; the turn that carries it is still the receipt.

The text is pasted with tmux's bracketed paste (paste-buffer -p): line breaks arrive inside the brackets, so the
paste cannot submit by itself. What each client shows for a paste was pinned on the real clients from the exact text
sent: a long paste becomes a label ("chip") with a count, a short one is shown as typed."""
from __future__ import annotations

from dataclasses import dataclass, field
import os
from pathlib import Path
import re
import subprocess
import time as _time
import unicodedata

from .panes import SHELLS

EMPTY_SECONDS = 2.0        # seconds: the box is seen empty and unchanged this long before a paste (an extra veto, not a proof)
CHANGE_SECONDS = 6.0       # seconds: how long the relay looks for the expected change after a paste
CHECK_EVERY = 0.25        # seconds between two checks
CLIENTS = ('claude', 'codex', 'opencode')

SGR = re.compile(r'\x1b\[([0-9;:]*)m')
BORDER = re.compile(r'.*─{8,}.*')   # a border row; Claude writes '↑ N more' into it when rows are hidden
HIDDEN = re.compile(r'[↑↓]\s*\d+\s*more')
DICTATION = re.compile(r'listening|recording|transcrib', re.I)

INTERPRETERS = ('python', 'node', 'bun')   # a client run as a script: its file has the client's name
FIELDS = ('pane_width', 'pane_height', 'cursor_x', 'cursor_y', 'pane_in_mode', 'synchronize-panes',
          'pane_current_command', 'pane_pid', 'pane_dead', 'alternate_on', 'cursor_flag')


class Unsupported(ValueError):
    """The text cannot be checked on this client: it stays queued."""


# --- what is on the screen -------------------------------------------------------------------------------------------

@dataclass(frozen=True)
class Frame:
    """One reading of a pane: its rows (styled and plain), cursor and geometry, and what runs in it. Read between two
    readings of the pane's fields; a capture whose fields changed meanwhile is torn and never used."""
    styled: tuple
    width: int
    height: int
    cx: int
    cy: int
    mode: bool = False
    synced: bool = False
    command: str = ''
    instance: str = ''
    dead: bool = False
    cursor: bool = True   # the client shows its cursor; a hidden one says nothing about where typing goes
    sure: bool = True     # tmux said plainly that it does (cursor_flag is exactly 1); Codex's box is read only then

    @property
    def plain(self):
        return tuple(SGR.sub('', row).replace('\xa0', ' ').rstrip() for row in self.styled)

    def place(self):
        return (self.width, self.height, self.command, self.instance, self.mode, self.synced, self.dead)


def cells(styled):
    """(character, dim, foreground) for each character of a styled row; dim is SGR 2, foreground the last 38;… code."""
    out, dim, fg, at = [], False, '', 0
    for found in SGR.finditer(styled + '\x1b[m'):
        for ch in styled[at:found.start()]:
            out.append((ch, dim, fg))
        at = found.end()
        codes = found.group(1).replace(':', ';').split(';') if found.group(1) else ['0']
        i = 0
        while i < len(codes):
            code = codes[i]
            if code in ('0', ''):
                dim, fg = False, ''
            elif code == '2':
                dim = True
            elif code == '22':
                dim = False
            elif code == '39':
                fg = ''
            elif code == '38' and i + 2 < len(codes) and codes[i + 1] == '5':
                fg, i = '5;' + codes[i + 2], i + 2
            elif code == '38' and i + 4 < len(codes) and codes[i + 1] == '2':
                fg, i = '2;' + ';'.join(codes[i + 2:i + 5]), i + 4
            elif code in ('48',) and i + 1 < len(codes):
                i += 2 if codes[i + 1] == '5' else 4
            elif len(code) == 2 and code[0] == '3' and code[1] in '01234567':
                fg = code
            i += 1
    return out


def backgrounds(rows):
    """The background of every character, row by row ('' for the screen's own). tmux writes a style only where it
    changes, also from one row to the next, so the rows are read as one stream."""
    out, fill = [], ''
    for row in rows:
        line, at = [], 0
        for found in SGR.finditer(row):
            line += [fill] * (found.start() - at)
            at = found.end()
            codes = found.group(1).replace(':', ';').split(';')
            i = 0
            while i < len(codes):
                code = codes[i]
                if code in ('', '0', '49'):
                    fill = ''
                elif code in ('38', '48', '58') and i + 1 < len(codes):   # a colour in several parts
                    size = 2 if codes[i + 1] == '5' else 4
                    if code == '48':
                        fill = ';'.join(codes[i + 1:i + 1 + size])
                    i += size
                elif code.isdigit() and (40 <= int(code) <= 47 or 100 <= int(code) <= 107):
                    fill = code
                i += 1
        out.append(line + [fill] * (len(row) - at))
    return out


def width_of(text):
    return sum(2 if unicodedata.east_asian_width(ch) in 'WF' else 0 if unicodedata.combining(ch) else 1 for ch in text)


def instance_of(pane_pid, client):
    """The client process running in the pane, as 'pid:start' (its process id and start time, so a reused id is a
    different instance), found from the pane's process down; '' when it cannot be read."""
    todo, seen = [str(pane_pid)], 0
    while todo and seen < 60:
        pid, seen = todo.pop(), seen + 1
        try:
            argv = [Path(os.fsdecode(part)).name for part in Path('/proc', pid, 'cmdline').read_bytes().split(b'\0')[:2]]
            if argv[0] == client or (argv[0].startswith(INTERPRETERS) and argv[1:] == [client]):
                stat = Path('/proc', pid, 'stat').read_text()
                return f'{pid}:{stat.rsplit(")", 1)[1].split()[19]}'
            for task in Path('/proc', pid, 'task').iterdir():
                todo += (task / 'children').read_text().split()
        except (OSError, IndexError):
            continue
    return ''


def read_frame(tmux, pane, client):
    """A Frame of the pane, or None when it could not be read whole (torn: the fields changed during the capture)."""
    form = '\t'.join('#{' + name + '}' for name in FIELDS)
    try:
        before = tmux('display-message', '-p', '-t', pane, form).stdout.rstrip('\n')
        rows = tmux('capture-pane', '-p', '-e', '-N', '-t', pane).stdout.split('\n')
        after = tmux('display-message', '-p', '-t', pane, form).stdout.rstrip('\n')
    except (subprocess.CalledProcessError, OSError):
        return None
    if before != after:
        return None
    values = dict(zip(FIELDS, before.split('\t')))
    try:
        width, height = int(values['pane_width']), int(values['pane_height'])
        cx, cy = int(values['cursor_x']), int(values['cursor_y'])
    except (KeyError, ValueError):
        return None
    rows = (rows + [''] * height)[:height]
    return Frame(tuple(rows), width, height, cx, cy, mode=values.get('pane_in_mode') == '1',
                 synced=values.get('synchronize-panes') == '1', command=values.get('pane_current_command', ''),
                 instance=instance_of(values.get('pane_pid', ''), client), dead=values.get('pane_dead') == '1',
                 cursor=values.get('cursor_flag') != '0', sure=values.get('cursor_flag') == '1')


# --- each client's input box -----------------------------------------------------------------------------------------

@dataclass(frozen=True)
class Box:
    """The input region: its content rows (without the client's own marks), where its first row is on the screen, the
    column its content starts at, and the styled rows."""
    rows: tuple
    top: int
    left: int
    styled: tuple


@dataclass(frozen=True)
class Expect:
    kind: str            # 'raw' or 'chip'
    text: str = ''       # raw: the text as the client shows it (tabs widened)
    label: str = ''      # chip: the exact label; Claude's number is the one free part, written {n}
    trail: int = 0       # chip: spaces the client adds after the label


def _bordered(frame, mark):
    """Claude's box: the last row that starts with the mark, between two border rows."""
    plain = frame.plain
    starts = [i for i, row in enumerate(plain) if row.startswith(mark) or row == mark.rstrip()]
    if not starts:
        return None
    top = starts[-1]
    if top == 0 or not BORDER.fullmatch(plain[top - 1].strip() or 'x'):
        return None
    end = next((i for i in range(top + 1, len(plain)) if BORDER.fullmatch(plain[i].strip() or 'x')), None)
    if end is None:
        return None
    rows = [plain[top][len(mark):]]
    for row in plain[top + 1:end]:
        if row and not row.startswith('  '):
            return None
        rows.append(row[2:])
    return Box(tuple(rows), top, len(mark), frame.styled[top:end])


def _banded(frame, mark):
    """Codex's box, which has no borders: a band of one background across the pane, made of one blank row, the row
    that starts with the mark, any continuation rows and a blank row. It is the band that holds the cursor; nothing
    under it is read (there Codex shows the folder and the title, which hold anything). A band that goes on above the
    one blank row is not the plain box: there Codex draws attached images and the voice strip, which a message would
    be sent with."""
    plain, fills = frame.plain, backgrounds(frame.styled)
    top = next((i for i in range(min(frame.cy, len(plain) - 1), -1, -1)
                if plain[i].startswith(mark) or plain[i] == mark.rstrip()), None)
    if top is None or top < 2 or not fills[top]:   # no such row, or too near the screen's top to see what is above
        return None
    colour = fills[top][0]

    def banded(i):
        return set(fills[i]) == {colour} and width_of(SGR.sub('', frame.styled[i])) >= frame.width

    if not colour or plain[top - 1] or not banded(top - 1) or not banded(top) or colour in fills[top - 2]:
        return None
    end = next((i for i in range(top + 1, len(plain)) if not banded(i)), len(plain))
    if end - top < 2 or plain[end - 1] or not frame.cy < end - 1:
        return None
    rows = [plain[top][len(mark):]]
    for row in plain[top + 1:end - 1]:
        if row and not row.startswith('  '):
            return None
        rows.append(row[2:])
    return Box(tuple(rows), top, len(mark), frame.styled[top:end - 1])


class Client:
    name = ''
    tab = ' '

    def box(self, frame):
        raise NotImplementedError

    def unseen(self, frame):
        """Why box() found none, for the person."""
        return 'the input box was not recognised'

    def composed(self, text, frame):
        """What the relay pastes for this text into the pane of this frame (the one whose box was seen empty): the text
        itself, unless the client needs it in another shape to show it in a form that can be checked there."""
        return text

    def empty(self, frame, box):
        raise NotImplementedError

    def expect(self, text):
        raise NotImplementedError

    def shown(self, text):
        return text.replace('\t', self.tab)

    def dictating(self, frame, box):
        """Whether the box's own border or the rows under it (the client's footer) show that dictation is on."""
        return any(DICTATION.search(row) for row in frame.plain[max(0, box.top - 1):box.top]
                   + frame.plain[box.top + len(box.rows):])

    def hiding(self, frame, box):
        """Whether the box's borders say some of its rows are not shown ('↑ 3 more')."""
        return any(HIDDEN.search(row) for row in (frame.plain[max(0, box.top - 1)],
                                                  frame.plain[min(len(frame.plain) - 1, box.top + len(box.rows))]))

    def waits(self, frame, box):
        """Why this box may not be pasted into, or ''."""
        return '' if self.empty(frame, box) else 'the input box is not empty'

    def chip_number(self, frame, box, expect):
        """The chip's number when the box holds exactly the expected chip and the cursor after it; None otherwise. In a
        narrow pane the client wraps the label over rows: it then fits them as a text shown as typed does (fits())."""
        numbered = '{n}' in expect.label
        # The number is the only free part. A wrap takes out a space or nothing (a full row), so the rows put end to end
        # keep the number's digits together: each run of digits there is a candidate, and fits() judges the whole label.
        candidates = re.findall(r'[1-9][0-9]*', ''.join(box.rows)) if numbered else ['']
        for number in dict.fromkeys(candidates):
            if not fits(box.rows, expect.label.replace('{n}', number), frame.width - box.left):
                continue
            last = len(box.rows) - 1
            after = min(box.left + width_of(box.rows[last]) + expect.trail, frame.width - 1)   # pending wrap, as raw_shown
            if (frame.cy, frame.cx) != (box.top + last, after):
                return None
            return int(number) if numbered else 0
        return None

    def raw_shown(self, frame, box, expect):
        """Whether the box shows exactly the text, wrapped by the client, with the cursor after its last character."""
        if not fits(box.rows, expect.text, frame.width - box.left):
            return False
        last = len(box.rows) - 1
        # A last row filled to the pane's edge leaves the cursor on the last column (a terminal's pending wrap): tmux
        # reports it there, one short of "after the last character".
        after = min(box.left + width_of(box.rows[last]), frame.width - 1)
        return (frame.cy, frame.cx) == (box.top + last, after)


def fits(rows, text, width):
    """The rows are the text, split only where the client wraps: each break takes one line break or one space of the
    text, or (a row filled to the width) nothing. Nothing else is trimmed or skipped."""
    def rest(i, at):
        row = rows[i]
        if text[at:at + len(row)] != row:
            return False
        at += len(row)
        if i == len(rows) - 1:
            return at == len(text)
        if at < len(text) and text[at] in ' \n' and rest(i + 1, at + 1):
            return True
        return width_of(row) >= width - 2 and rest(i + 1, at)
    return bool(rows) and rest(0, 0)


def laid_out(text, width):
    """How Codex draws the text in a box `width` cells wide: (rows, the cursor's column from where the text starts),
    or None where that cannot be known. A word goes on the row while it fits, and the space at a break hangs off it; a
    line that fills its last row exactly gets a blank row for the cursor; a line break starts a new row. A word wider
    than the box, and spaces hanging past it, are not predicted."""
    rows, row = [], ''
    for line in text.split('\n'):
        row = ''
        for word in re.findall(r'[^ ]* *', line):   # each word with the spaces after it
            if width_of(word.rstrip(' ')) > width:
                return None
            if row and width_of((row + word).rstrip(' ')) > width:
                rows.append(row.rstrip(' '))
                row = ''
            row += word
        if width_of(row) > width:
            return None
        rows.append(row.rstrip(' '))
        if width_of(row) == width:
            rows.append('')
            row = ''
    return rows, width_of(row)


class Claude(Client):
    """Claude Code: '❯' and a no-break space, continuation rows indented two, between two border rows. A paste of three
    or more line breaks becomes '[Pasted text #N +L lines]', N the client process's own count of chipped pastes
    (pastes by anyone, kept or deleted; never reset but by a new process), L the line breaks sent. One line of more
    than 800 characters becomes a label with no count, which the relay cannot check. A box grows to about half the pane's
    rows and then scrolls its first rows out ('↑ 3 more'), the mark with them, so a text shown as typed cannot be checked
    in a low or narrow pane: the relay gives every text three line breaks, and so always gets a label
    (decision: the-relay-does-not-type-over-a-draft). A fresh client in a folder with
    no history shows a dim 'Try "…"' placeholder in the empty box, and after a turn Claude may show a dim suggested
    prompt there. Either counts as empty only in that exact form: one row, every visible character dim, the cursor
    before it at the start of the row, and no dictation mark (look() checks those first). Dictated words are dim too
    until they are kept; what tells them apart is the "listening…" label and bright text before them."""
    name, tab = 'claude', '    '

    def box(self, frame):
        return _bordered(frame, '❯ ')

    def unseen(self, frame):
        # A draft taller than the box takes the mark with its first rows; the border still says so.
        if any(BORDER.fullmatch(row.strip()) and HIDDEN.search(row) for row in frame.plain):
            return 'some rows of the input box are hidden'
        return super().unseen(frame)

    def composed(self, text, frame):
        return text + '\n' * max(0, 3 - text.count('\n'))

    def empty(self, frame, box):
        if len(box.rows) != 1 or (frame.cy, frame.cx) != (box.top, box.left):
            return False
        if not box.rows[0].strip():
            return True
        # The placeholder ('Try "…"') or a suggested prompt: dim from end to end, the cursor before it.
        shown = [c for c in cells(box.styled[0])[box.left:] if not c[0].isspace()]
        return bool(shown) and all(dim for _, dim, _ in shown)

    def expect(self, text):
        breaks = text.count('\n')
        if breaks >= 3:
            return Expect('chip', label=f'[Pasted text #{{n}} +{breaks} lines]')
        if len(text) > 800:
            raise Unsupported('a long text with few line breaks: Claude shows it as a label with no count')
        return Expect('raw', text=self.shown(text))


class Codex(Client):
    """Codex: '›' and a space, continuation rows indented two, on a band of its own background with no borders
    (_banded); the text is three cells narrower than the pane and is drawn by laid_out. An empty box shows the main
    chat's dim hint, and only that hint, word for word, counts as empty: a blank row, another hint (the side chat's,
    or a later release's) or a disabled box never does. A paste of more than 1,000 characters becomes
    '[Pasted Content N chars]'. A tall text scrolls its first rows out of the box and cannot be seen whole, so in a
    pane too low for it the relay adds spaces up to the label's size (decision: the-relay-does-not-type-over-a-draft).
    Not supported, and so never typed into: the '»' prompt, a terminal that draws real borders, very short layouts
    and shell mode."""
    name, tab = 'codex', ' '
    HINT = 'Ask Codex to do anything'
    TYPED = 1000   # characters: a longer paste becomes a label
    TALL = 12      # a text of more rows than the pane's less this may scroll (seen: 15 rows of 26, 14 of 24)

    def box(self, frame):
        return _banded(frame, '› ')

    def hinted(self, frame, box):
        """One row, the cursor shown at its start, "›" not dim, and nothing after it but dim text: an empty box with a
        hint in it, whatever the hint says."""
        if len(box.rows) != 1 or not (frame.cursor and frame.sure) or (frame.cy, frame.cx) != (box.top, box.left):
            return False
        mark, *rest = cells(box.styled[0])
        shown = [c for c in rest if not c[0].isspace()]
        return mark[:2] == ('›', False) and bool(shown) and all(dim for _, dim, _ in shown)

    def empty(self, frame, box):
        return self.hinted(frame, box) and box.rows[0] == self.HINT

    def waits(self, frame, box):
        if self.hinted(frame, box) and box.rows[0] != self.HINT:
            return "Codex's empty-box text is not the one this release knows"
        return super().waits(frame, box)

    def dictating(self, frame, box):
        """Codex draws its voice strip in the band above the box, which _banded refuses; a word in place of the hint
        is not the hint. Under the box is the footer, with a title a person or a model wrote, so it is not read."""
        return False

    def hiding(self, frame, box):
        """A dim ↑ or ↓ at a row's end is Codex's scroll mark: there is more above or below what the box shows."""
        for row in box.styled:
            shown = [c for c in cells(row) if not c[0].isspace()]
            if shown and shown[-1][0] in '↑↓' and shown[-1][1]:
                return True
        return False

    def drawn(self, frame, box, text):
        """Whether the box shows the text exactly as Codex lays it out, the cursor shown after it."""
        found = laid_out(text, frame.width - box.left - 1)
        if not found or not (frame.cursor and frame.sure):
            return False
        rows, column = found
        return (list(box.rows) == [row.replace('\xa0', ' ').rstrip() for row in rows]
                and (frame.cy, frame.cx) == (box.top + len(rows) - 1, box.left + column))

    def raw_shown(self, frame, box, expect):
        return self.drawn(frame, box, expect.text)

    def chip_number(self, frame, box, expect):
        """0 when the box holds exactly the expected label: Codex numbers none, and the " #2" it adds to a second
        pending paste of the same length is not this one."""
        return 0 if self.drawn(frame, box, expect.label) else None

    def composed(self, text, frame):
        if len(text) > self.TYPED:
            return text
        found = laid_out(self.shown(text), frame.width - len('› ') - 1)   # as drawn() lays it out
        if found and len(found[0]) <= frame.height - self.TALL:
            return text
        return text + ' ' * (self.TYPED + 1 - len(text))   # blanks a turn's receipt does not count

    def expect(self, text):
        if len(text) > self.TYPED:
            return Expect('chip', label=f'[Pasted Content {len(text)} chars]')
        return Expect('raw', text=self.shown(text))


class OpenCode(Client):
    """OpenCode: a band of rows marked '┃' at one column; the input rows sit between the band's first (blank) row and
    the blank row above its status row. An empty box shows a grey placeholder. A paste of three or more lines, or of
    more than 150 UTF-16 units, becomes '[Pasted ~L lines] ' (one space after), L the lines of the trimmed text."""
    name, tab = 'opencode', '  '
    GREY = '5;8'

    def box(self, frame):
        plain = frame.plain
        marked = [i for i, row in enumerate(plain) if row.lstrip().startswith('┃')]
        if not marked:
            return None
        bottom = marked[-1]
        column = plain[bottom].index('┃')
        top = bottom
        while top - 1 >= 0 and plain[top - 1][column:column + 1] == '┃':
            top -= 1
        band = [row[column + 1:] for row in plain[top:bottom + 1]]
        if len(band) < 4 or band[0].strip() or band[-2].strip():
            return None
        rows = []
        for row in band[1:-2]:
            if row[:2].strip():
                return None
            rows.append(row[2:].rstrip())
        return Box(tuple(rows), top + 1, column + 3, frame.styled[top + 1:bottom - 1])

    def empty(self, frame, box):
        if len(box.rows) != 1 or (frame.cy, frame.cx) != (box.top, box.left):
            return False
        shown = [c for c in cells(box.styled[0]) if not c[0].isspace()][1:]   # after the band's own mark
        return all(fg == self.GREY for _, _, fg in shown)

    def expect(self, text):
        trimmed = text.strip()
        lines = trimmed.count('\n') + 1
        if lines >= 3 or len(trimmed.encode('utf-16-le')) // 2 > 150:
            return Expect('chip', label=f'[Pasted ~{lines} lines]', trail=1)
        return Expect('raw', text=self.shown(text))


KNOWN = {'claude': Claude(), 'codex': Codex(), 'opencode': OpenCode()}


def refuse(client, text):
    """Unsupported for a client the relay does not know, and for a text that could end the paste early or that carries
    control characters: neither is ever pasted."""
    if client not in KNOWN:
        raise Unsupported(f'the relay cannot check what {client or "this program"} shows')
    if any((ord(ch) < 0x20 and ch not in '\n\t') or 0x7f <= ord(ch) <= 0x9f for ch in text):   # C0, DEL and C1
        raise Unsupported('the text holds control characters')


def expectation(client, text):
    """What the client will show for exactly this text, or Unsupported."""
    refuse(client, text)
    return KNOWN[client].expect(text)


def unsafe(frame, client):
    """Why the pane may not be pasted into now, or '' (the box itself is checked apart)."""
    if frame is None:
        return 'the screen could not be read whole'
    if frame.dead or frame.command in SHELLS | {''}:
        return 'the agent is not running'
    if frame.mode:
        return 'the pane is scrolled back or selecting'
    if frame.synced:
        return 'the pane takes keys from other panes'
    if not frame.instance:
        return f'the {client} program in the pane could not be identified'
    return ''


# --- the guarded paste -------------------------------------------------------------------------------------------------

def typing_wrote(pane, what, text=''):
    """Told of each write the guard made ('paste' with its text, 'enter'): nothing in the relay; a test's stand-in
    screen replaces it (with read_frame) to show the pane as a client would."""



@dataclass
class Outcome:
    kind: str                    # 'queued', 'held' or 'entered'
    reason: str = ''
    instance: str = ''
    number: int | None = None    # the chip's number, when the client numbers its chips
    uncertain: bool = False      # entered: tmux failed while pressing Enter, so it may not have arrived
    unsupported: bool = False    # queued: the client shows this text in a way the relay cannot check
    shown: str = ''              # how the client was expected to show it: 'raw' or 'chip'
    checks: list = field(default_factory=list)   # what was seen, as words only: never the screen


class Guard:
    """Types one text into one pane under the rule. tmux: a function like system.tmux (check=True raises);
    read: Frame reader (tests give a fake screen); veto: () -> a reason or '' (a Pause, a Stop, new input);
    mark: (instance) -> the highest chip number the relay saw for its own paste there, or None;
    before_paste(instance) and before_enter(instance, number): the caller saves what it needs before each write."""

    def __init__(self, tmux, read=read_frame, sleep=_time.sleep, clock=_time.monotonic, quiet=EMPTY_SECONDS, settle=CHANGE_SECONDS, step=CHECK_EVERY):
        self.tmux, self.read, self.sleep, self.clock = tmux, read, sleep, clock
        self.quiet, self.settle, self.step = quiet, settle, step

    def type(self, pane, client, text, veto=lambda: '', mark=lambda instance: None,
             before_paste=lambda instance: None, before_enter=lambda instance, number: None, buffer='pair-guard',
             watched=None):
        try:
            refuse(client, text)
        except Unsupported as why:
            return Outcome('queued', str(why), unsupported=True)
        shape = KNOWN[client]
        seen, reason = self.empty_box(pane, client, shape, watched)
        if reason:
            return Outcome('queued', reason)
        text = shape.composed(text, seen)
        try:
            expect = expectation(client, text)
        except Unsupported as why:
            return Outcome('queued', str(why), unsupported=True)
        reason = veto()
        if reason:
            return Outcome('queued', reason)
        instance = seen.instance
        try:
            self.tmux('load-buffer', '-b', buffer, '-', input=text)
        except (subprocess.CalledProcessError, OSError):
            return Outcome('queued', 'tmux did not take the text', instance)
        before_paste(instance)
        try:
            self.tmux('paste-buffer', '-p', '-d', '-b', buffer, '-t', pane)
        except (subprocess.CalledProcessError, OSError):
            return Outcome('held', 'tmux failed during the paste', instance)
        typing_wrote(pane, 'paste', text)
        number, reason = self.changed(pane, client, shape, expect, instance, mark(instance))
        if reason:
            return Outcome('held', reason, instance, number, shown=expect.kind)
        reason = veto()
        if reason:
            return Outcome('held', reason, instance, number, shown=expect.kind)
        before_enter(instance, number)
        try:
            self.tmux('send-keys', '-t', pane, 'Enter')
        except (subprocess.CalledProcessError, OSError):
            return Outcome('entered', 'tmux failed while pressing Enter', instance, number, uncertain=True,
                           shown=expect.kind)
        typing_wrote(pane, 'enter')
        return Outcome('entered', '', instance, number, shown=expect.kind)

    def look(self, pane, client):
        """One check of the box before a paste: (what was seen, as a comparable key, and the frame; or the reason the
        box is not ready). The relay calls it once per loop step, so the quiet interval never blocks other members."""
        if client not in KNOWN:
            return None, None, f'the relay cannot check what {client or "this program"} shows'
        shape = KNOWN[client]
        frame = self.read(self.tmux, pane, client)
        reason = unsafe(frame, client)
        if reason:
            return None, frame, reason
        box = shape.box(frame)
        if box is None:
            return None, frame, shape.unseen(frame)
        if shape.dictating(frame, box):
            return None, frame, 'dictation is on'
        if shape.hiding(frame, box):
            return None, frame, 'some rows of the input box are hidden'
        reason = shape.waits(frame, box)
        if reason:
            return None, frame, reason
        return (frame.place(), box.rows, frame.cx, frame.cy), frame, ''

    def empty_box(self, pane, client, shape, watched=None):
        """The box seen empty in every check over the quiet interval, two at least, the last one now, and the same as
        the relay watched before (watched); the frame or the reason it was not."""
        first, count, needed = watched, 0, max(2, int(self.quiet / self.step + 0.999) + 1)
        while True:   # counted, never timed: a stopped clock cannot hold the relay here
            key, frame, reason = self.look(pane, client)
            if reason:
                return None, reason
            if first is None:
                first = key
            elif key != first:
                return None, 'the input box changed'
            count += 1
            if count >= needed:
                return frame, ''
            self.sleep(self.step)

    def changed(self, pane, client, shape, expect, instance, mark):
        """After the paste: two agreeing checks that show exactly the expected change, nothing vetoed between. Returns
        (chip number or None, reason or '')."""
        latched, agreed, last = None, 0, None
        for _ in range(max(2, int(self.settle / self.step + 0.999))):   # counted, never timed
            self.sleep(self.step)
            frame = self.read(self.tmux, pane, client)
            if frame is not None and frame.instance != instance:
                return latched, 'another program is in the pane now'
            reason = unsafe(frame, client) if frame is not None else ''
            if reason and frame is not None:
                return latched, reason
            box = shape.box(frame) if frame is not None else None
            ok = False
            if box is not None and shape.dictating(frame, box):
                return latched, 'dictation is on'
            if box is not None and shape.hiding(frame, box):
                return latched, 'some rows of the input box are hidden'
            if box is not None and expect.kind == 'chip':
                number = shape.chip_number(frame, box, expect)
                if number is not None:
                    if latched is None:
                        if client == 'claude' and mark is not None and number <= mark:
                            return number, f'the label shows #{number}, not a new paste'
                        latched = number
                    elif number != latched:
                        return latched, 'the label changed'
                    ok = True
                elif latched is not None:
                    return latched, 'the label changed or went away'
            elif box is not None:
                ok = shape.raw_shown(frame, box, expect)
                if not ok and last is not None:
                    return latched, 'the input box changed after the paste'
            if not ok:
                agreed, last = 0, None
                continue
            key = (frame.place(), box.rows, frame.cx, frame.cy)
            agreed = agreed + 1 if key == last or last is None else 1
            last = key
            if agreed >= 2:
                return latched, ''
        return latched, 'the input box did not show exactly the message'
