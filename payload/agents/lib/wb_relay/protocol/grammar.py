"""Reading one reply: its preamble, its addressed parts and its faults. Only text; who may do what is the policy's.

A part is a header on its own line (the word, then what it takes, then text under it, or `HEADER: short text`). A line
holding only --- stands before every further part. A header is an explicit spelling: PAIR, a hyphen or underscore, a
word. Upper-case PAIR with any word is read as a header (an unknown word gets an exact fault); lower or mixed case
only with a registered word; a space never ("Pair map" is a heading in prose). Quoted (>), fenced and indented lines
are never headers. The tolerance rules, as the audit changed them:
  R1  a PAIR-WAIT on the last line of the reply starts its own part without --- (no other word, no other line);
  R2  a PAIR-NOTE line inside someone's part is a fault like any header (it would change who reads that text);
  R3  a lone bare PAIR-ASK, PAIR-STUCK or PAIR-DONE takes the text above it as its body;
  R4  a receiver may be left out only by an author with exactly one partner;
  R5  late reports keep their number (the requests module);
  R6  nothing is forwarded or held for its length (the leaf rule ignores length; see requests).
From revision 7 a header written wrong, where a part can start, is no longer prose (unreadable). From revision 9 a
bare PAIR-NOTHING as the last line under a part is dropped (closing_nothing).
A pane name resolves only through the relay's own members: "Agent 2" is a receiver only when a member has that name."""
import re

from . import questions, waits
from .registry import RETIRED, WORDS
from .topology import ROLE_WORDS
from .types import RULES, Fault, Part, Reading

EXPLICIT = re.compile(r'(PAIR|pair|Pair)[-_]([A-Za-z]+)(?![\w-])(.*)$')
DRESS = re.compile(r'^(?:[#*_\s]|[-•+]\s|\d+[.)]\s)*')
RULE = re.compile(r'(?:-{3,}|\*{3,}|_{3,}|—{2,})')
FENCE = re.compile(r'(?:```|~~~)')
RECEIVER = re.compile(r'(?:to\s+)?(?:the\s+)?(agent\s*\d+|[A-Za-z]+)(?![\w-])', re.I)
SPAN = re.compile(r'((?:\d+(?:\.\d+)?\s*(?:hours?|hrs?|h|minutes?|mins?|m|seconds?|secs?|s)\b\s*)+)', re.I)
ITEM = re.compile(r'(?:for\s+|on\s+|about\s+)?(?:request\s+|plan\s+)?#\s*(\d+)\b[.,]?', re.I)
BARE_NUMBER = re.compile(r'#?\s*(\d+)\b[.,]?')
DRAFT_LINE = re.compile(r'[:\s]*D\d+(?:\s*(?:,|and\b|&|\+)?\s*D\d+)*(?:\s*[:,;–—-]?\s*(?P<drop>drop))?\s*[.!]?\s*', re.I)
ALONE = ('ASK', 'STUCK', 'DONE')
ASK_LINE = re.compile(r'PAIR[-_]ASK[*_`]*[ \t]+(?![:\s])(.+)$')


def fold(name):
    return ' '.join(str(name).lower().split())


def undressed(bare):
    """The line without its list or emphasis dressing, as a header is matched."""
    return re.sub(r'^((?:PAIR|pair|Pair)[-_][A-Za-z]+)[*_`]+', r'\1 ', DRESS.sub('', bare))


def header(line, number, topology, author, names, rules=RULES):
    """A Part, a Fault (a header that is wrong), or None (ordinary text). rules: the revision of version 4's rules
    (from 4, PAIR-NOTE Q1 alone on its line settles a question, and what reads like such a number after PAIR-NOTE is
    refused: questions.header)."""
    bare = line.strip()
    if not bare or bare.startswith('>') or bare.startswith('`') or line.startswith(('    ', '\t')):
        return None
    found = EXPLICIT.match(undressed(bare))
    if not found:
        return None
    spelled, name = found[1], found[2].upper()
    rest = re.sub(r'^:\s*[*_`]+\s*', ': ', found[3].strip().strip('*_`').strip())
    if name not in WORDS:
        if (spelled != 'PAIR' and name not in RETIRED) or (rest and not rest.startswith(':')):
            return None  # "pair-programming", or a sentence about a word: prose
        if name in RETIRED:
            partners = topology.partners(author)
            instead = RETIRED[name].format(partner=partners[0], lead=topology.lead(author) or partners[0])
            return Fault('retired-word', number, f'line {number}: PAIR-{name} is retired; use {instead}')
        return Fault('unknown-word', number, f'line {number}: PAIR-{name} is not a word of this relay')
    part, takes = Part(name, line=number), WORDS[name].takes
    if name == 'NOTE' and rules >= questions.REVISION and rest and not rest.startswith(':'):
        part.question, near = questions.header(bare, rest)
        if near:
            return Fault('settle-header', number, f'line {number}: {near}')
        if part.question is not None:
            return part
    if takes == 'receiver':
        rest = receiver(part, rest, number, topology, author, names)
        if isinstance(rest, Fault) or rest is None:
            return rest
    elif takes in ('number', 'number?'):
        found = BARE_NUMBER.match(rest) if rest and not rest.startswith(':') else None
        if found:
            part.number, rest = int(found[1]), rest[found.end():].strip()
    elif takes == 'wait':
        found = ITEM.match(rest)
        if found:
            part.number, rest = int(found[1]), rest[found.end():].strip()
        if rules >= 10:
            rest = waits.parse(part, rest, SPAN)
        else:
            found = SPAN.match(rest)
            if found:
                part.span, rest = found[1].strip(), rest[found.end():].strip()
        if rest and not rest.startswith(':'):
            rest = ': ' + rest.lstrip('.,;-–— ')  # "PAIR-WAIT 20m the tests run": the rest is its reason
    elif takes == 'drafts':
        ids = re.findall(r'\bD(\d+)\b', rest)
        if not ids:
            return None
        # The ID line holds its ids and an explicit drop, nothing more: "drop" found anywhere in it once gave up a
        # draft whose line also held a header (decision: relay-texts-v4-0-4).
        line = DRAFT_LINE.fullmatch(rest)
        part.drafts, part.drop = tuple(f'D{i}' for i in ids), bool(line and line['drop'])
        part.extra, rest = ('' if line else rest), ''
    if rest in ('.', '!', '…'):
        rest = ''
    if rest.startswith(':'):
        part.body = rest[1:].strip()
    elif rest:
        return None  # words after it without a colon: a sentence about the word
    return part


def one_line_ask(line, number):
    """Revision 6 (decision: rules-revision-6): PAIR-ASK with its question on the same line, where a header would stand,
    as a Fault; None for anything else. It is held with the form to send, never asked by guess."""
    bare = line.strip()
    if bare.startswith(('>', '`')) or line.startswith(('    ', '\t')):
        return None
    found = ASK_LINE.match(DRESS.sub('', bare))
    if not found:
        return None
    asked = found[1].strip().strip('*_`').strip()
    if '?' not in asked:
        return None
    return Fault('ask-line', number, f'line {number}: PAIR-ASK has its question on the same line', question=asked)


def unreadable(line, number, topology, author, names):
    """Revision 7 (decision: rules-revision-7): a line header() took for prose that stands where a part starts and
    begins with upper-case PAIR and a word, so a header written wrong. A Part when all that is extra is a member's name
    on HANDOFF, RESULT or REPLY (the policy takes it only if the part goes there anyway); a Fault when it is one to
    three words, or a receiver or number stands in it; None for prose."""
    bare = line.strip()
    if bare.startswith(('>', '`')) or line.startswith(('    ', '\t')):
        return None
    found = EXPLICIT.match(undressed(bare))
    if not found or found[1] != 'PAIR' or found[2].upper() not in WORDS:
        return None
    name, rest = found[2].upper(), found[3].strip().strip('*_`').strip().rstrip('.!…')
    if not rest or rest.startswith(':'):
        return None
    left, named, item = rest, None, None
    for _ in range(2):  # a receiver and a number, in either order
        numbered, match = ITEM.match(left), RECEIVER.match(left)
        role = match and (names.get(fold(match[1])) or (fold(match[1]) if fold(match[1]) in topology.order else None))
        if numbered and item is None:
            item, left = int(numbered[1]), left[numbered.end():].strip()
        elif role and named is None:
            named, left = role, left[match.end():].strip()
    if named and (not left or left.startswith(':')) and name in ('HANDOFF', 'RESULT', 'REPLY') \
            and (item is None or name != 'HANDOFF'):
        return Part(name, line=number, number=item, named=named, body=left[1:].strip())
    if named is None and item is None and len(rest.split()) > 3:
        return None
    return Fault('header-rest', number, f'line {number}: PAIR-{name} has words after it that the relay cannot read',
                 header=(name, named, item))


def receiver(part, rest, number, topology, author, names):
    """Fill part.to from the text after a word that takes a receiver; returns what is left, a Fault, or None (prose)."""
    word = f'PAIR-{part.word}'
    partners = topology.partners(author)
    if not rest or rest.startswith(':'):
        if len(partners) == 1:  # R4: one partner, one possible receiver
            part.to, part.inferred = partners[0], True
            return rest
        return Fault('missing-receiver', number, f'line {number}: {word} needs its receiver on the same line, for example '
                                                 f'{word} {partners[0]}')
    found = RECEIVER.match(rest)
    if not found:
        return None
    token, after = fold(found[1]), rest[found.end():].strip()
    role = names.get(token) or (token if token in topology.order else None)
    if role is None:
        if after and not after.startswith(':') and token not in ROLE_WORDS and not token.startswith('agent'):
            return None  # "PAIR-FYI is the word for that": prose
        if token in ROLE_WORDS:
            return Fault('no-such-role', number, f'line {number}: this relay has no {token}; its agents are the '
                                                 + ', the '.join(topology.order))
        return Fault('unknown-receiver', number, f'line {number}: no agent of this relay is called "{found[1]}"; name '
                                                 'the receiver by its role or its pane name')
    second = re.match(r'(?:,|&|\+|and\b)\s*(?:the\s+)?(agent\s*\d+|[A-Za-z]+)', after, re.I)
    if second and (fold(second[1]) in names or fold(second[1]) in ROLE_WORDS):
        return Fault('two-receivers', number, f'line {number}: one part goes to one receiver; write a part for each')
    part.to = role
    if part.word == 'REQUEST' and not after.startswith(':'):
        span = SPAN.match(after)
        if span:
            part.span, after = span[1].strip(), after[span.end():].strip()
    elif part.word in ('FYI', 'NOW') and not after.startswith(':'):
        item = ITEM.match(after)
        if item:
            part.number, after = int(item[1]), after[item.end():].strip()
    return after


def closing_nothing(head, parts, below):
    """Whether head is a bare PAIR-NOTHING that ends a reply of real parts: it says nothing more than they do (revision
    9, decision: rules-revision-9). With anything under it, or with no part above it, it is read as before."""
    return (isinstance(head, Part) and head.word == 'NOTHING' and not head.body and not any(line.strip() for line in below)
            and any(part.word != 'NOTHING' for part in parts))


def read(text, topology, author, members, rules=RULES):
    """One reply as its preamble, parts and faults. members: {role: pane name}; rules: the relay's revision."""
    names = {fold(name): role for role, name in members.items()}
    lines = str(text).replace('\r\n', '\n').replace('\r', '\n').split('\n')
    last, fenced = None, False
    for index, line in enumerate(lines, 1):
        if FENCE.match(line.strip()):
            fenced = not fenced
        elif line.strip() and not fenced:
            last = index
    # A closing sign-off is invisible to R1 too. Count only a truly bare last line outside a fence.
    if rules >= 10 and last and not any(line.strip() for line in lines[last:]):
        end = header(lines[last - 1], last, topology, author, names, rules)
        if isinstance(end, Part) and end.word == 'NOTHING' and not end.body:
            last = next((i for i in range(last - 1, 0, -1)
                         if lines[i - 1].strip() and not RULE.fullmatch(lines[i - 1].strip())), None)
    reading, preamble, current, after_rule, fenced = Reading(), [], None, False, False
    for index, line in enumerate(lines, 1):
        bare, head = line.strip(), None
        if FENCE.match(bare):
            fenced = not fenced
        elif not fenced and RULE.fullmatch(bare):
            after_rule = True
            continue
        elif not fenced:
            head = header(line, index, topology, author, names, rules)
            first = current is None and not any(text.strip() for text in preamble)
            if head is None and rules >= 6 and (after_rule or first):
                head = one_line_ask(line, index)
            # Where a part can start: first, after a separator, or right after a part that takes no text.
            bodiless = current is not None and current.word in WORDS and WORDS[current.word].body == 'none'
            if head is None and rules >= 7 and (after_rule or first or bodiless and not current.body):
                head = unreadable(line, index, topology, author, names)
        if head is not None:
            if rules >= 9 and closing_nothing(head, reading.parts, lines[index:]):
                break
            ends = current is not None and WORDS.get(current.word) is not None and WORDS[current.word].body == 'none'
            r1 = isinstance(head, Part) and head.word == 'WAIT' and index == last
            if current is not None and not after_rule and not ends and not r1:
                label = f'PAIR-{head.word}' if isinstance(head, Part) else 'a header'
                reading.faults.append(Fault('header-inside-part', index, f'line {index}: {label} stands inside the part '
                                            'above it with no --- line before it'))
            if isinstance(head, Fault):
                reading.faults.append(head)
                head = Part('?', line=index)  # still a boundary: the text under it is not the part above's
            else:
                reading.parts.append(head)
            current, after_rule = head, False
            continue
        if not bare and after_rule:
            continue
        if after_rule and current is not None:
            current.body += ('\n' if current.body else '') + '---'
        after_rule = False
        if current is None:
            preamble.append(line)
        elif current.body or bare:
            current.body += ('\n' if current.body else '') + line
    reading.preamble = '\n'.join(preamble).strip()
    for part in reading.parts:
        part.body = part.body.strip('\n').rstrip()
    only = reading.parts[0] if len(reading.parts) == 1 else None
    if only and only.word in ALONE and not only.body and reading.preamble:  # R3
        only.body, reading.preamble = reading.preamble, ''
    return reading


def words_in(text):
    return len(re.findall(r'[^\W_]+', text or ''))


def seconds(span):
    """A time's length in seconds from '20m', '90 s', '2h', or hours and minutes written together; None without one."""
    total = 0.0
    for amount, unit in re.findall(r'(\d+(?:\.\d+)?)\s*(hours?|hrs?|h|minutes?|mins?|m|seconds?|secs?|s)\b', span or '', re.I):
        total += float(amount) * {'h': 3600, 'm': 60, 's': 1}[unit[0].lower()]
    return total or None


PAUSE_FIRST = re.compile(r'\s*PAIR[-_]PAUSE\b[.:!]?\s*(.*)', re.I | re.S)
PAUSE_LAST = re.compile(r'\s*PAIR[-_]PAUSE[.!]?\s*', re.I)


def pause_reason(text):
    """What the human typed to a member asks for a pause: PAIR-PAUSE as its first line (the text after it is the
    reason) or as its last line alone (the text before it is). The reason, '' when none was given; None when the text
    asks for no pause. The one reading of it, for the protocol and the line the runtime adds to the human's text."""
    text = (text or '').strip()
    first = PAUSE_FIRST.fullmatch(text)
    if first:
        return first[1].strip()
    lines = text.splitlines()
    if lines and PAUSE_LAST.fullmatch(lines[-1]):
        return '\n'.join(lines[:-1]).strip()
    return None
