"""The few Markdown marks agents write in notes and questions, read for the boxes and for the relay's strip and notices
(decision: notes-without-marks).

A mark is read only when it is recognised whole on one line: **words**, `words`, [text](target) and a line that starts
with "- ". Every other character stays as written, and so does everything in a fenced block. Nothing here changes a file
or what an agent is sent."""
import re
from urllib.parse import unquote

# A code span does not open against a word (don`t), a link not against a word or "!" (row[0](x), an image).
ATOM = re.compile(r'(?<![\w`])`(?!`)(?P<code>[^`]*[^`\s][^`]*)`(?!`)'
                  r'|(?<![\w!\]])\[(?P<label>[^\[\]]+)\]\((?P<target>[^()\s]+)\)')
STARS = re.compile(r'(?<!\*)\*\*(?!\*)')
BULLET = re.compile(r'^(\s*)-[ \t]+(?=\S)')
RULE = re.compile(r'^\s*(-[ \t]*){3,}$')
FENCE = re.compile(r'^\s*(```|~~~)')
SCHEME = re.compile(r'^(file|https?)://')


def _bold(line, taken):
    """The (opening, closing) places of the ** pairs outside the spans taken. An opening one stands before a word and
    not against one; a closing one after a word and not before one; neither beside a slash, so kwargs, powers and file
    patterns stay as written."""
    pairs, opened = [], None
    for found in STARS.finditer(line):
        at = found.start()
        if any(start <= at < end for start, end in taken):
            continue
        before, after = line[at - 1:at], line[at + 2:at + 3]
        if opened is not None and at > opened + 2 and not before.isspace() and before not in '/\\' \
                and not (after.isalnum() or (after and after in '_/')):
            pairs.append((opened, at))
            opened = None
        elif after and not after.isspace() and after != '/' and not (before.isalnum() or (before and before in '_\\/')):
            opened = at
    return pairs


def _adds(label, target):
    """Whether a link's target says something its text does not."""
    said = SCHEME.sub('', label.strip().strip('`')).rstrip('/')
    return SCHEME.sub('', unquote(target)).rstrip('/') != said


def pieces(line):
    """One line as [(words, bold, code)], its marks gone."""
    atoms = {found.start(): found for found in ATOM.finditer(line)}
    pairs = _bold(line, [found.span() for found in atoms.values()])
    stars = {at for pair in pairs for at in pair}
    out, run, bold, at = [], '', False, 0
    while at < len(line):
        if at not in stars and at not in atoms:
            run, at = run + line[at], at + 1
            continue
        if run:
            out.append((run, bold, False))
            run = ''
        if at in stars:
            bold, at = not bold, at + 2
            continue
        found = atoms[at]
        if found['code'] is not None:
            out.append((found['code'], bold, True))
        else:
            out += [(words, bold or heavy, code) for words, heavy, code in pieces(found['label'])]
            if _adds(found['label'], found['target']):
                out.append((f" ({found['target']})", bold, False))
        at = found.end()
    if run:
        out.append((run, bold, False))
    return out


def _lines(text):
    """(line, fenced) for each line of text: a fence's own lines count as fenced."""
    fenced = False
    for line in text.split('\n'):
        edge = bool(FENCE.match(line))
        yield line, fenced or edge
        fenced ^= edge


def lines(text):
    """Text for a box, line by line: (lead, pieces). lead is a bullet with its indentation, or ''."""
    for line, fenced in _lines(text):
        if fenced:
            yield '', [(line, False, False)] if line else []
            continue
        bullet = None if RULE.match(line) else BULLET.match(line)
        yield (bullet[1] + '• ', pieces(line[bullet.end():])) if bullet else ('', pieces(line))


def plain(text):
    """Text as a box shows it, for a box that reads no markup."""
    return '\n'.join(lead + ''.join(words for words, _, _ in found) for lead, found in lines(text))


def unbold(text):
    """Text with its ** pairs dropped and nothing else changed: the strip, its previews and a notice."""
    out = []
    for line, fenced in _lines(text):
        if not fenced:
            code = [found.span() for found in ATOM.finditer(line) if found['code'] is not None]
            for opened, closed in reversed(_bold(line, code)):
                line = line[:opened] + line[opened + 2:closed] + line[closed + 2:]
        out.append(line)
    return '\n'.join(out)
