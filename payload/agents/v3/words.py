#!/usr/bin/env python3
"""Four-agent relay, version 3: the words, and the reader that cuts one reply into its addressed parts.

This module knows only text: which lines are headers, where a part begins and ends, what is malformed. Who may send
what to whom, and what a part does, is the policy's (policy.py).

A part is a header on its own line with ordinary text under it, or `HEADER: short text` on one line. A line holding
only --- stands before every further part. Quoted (>), fenced (```) and inline-code lines are never headers. A line
that looks like a header inside a part, with no --- before it, is a fault: the whole reply is held."""
import re
from dataclasses import dataclass, field

ROLES = ('orchestrator', 'researcher', 'auditor', 'coder')
# word -> who may use it ('all' or a role), whether it names a receiver, a request number, or a time
WORDS = {
    'REQUEST': {'who': 'all', 'takes': 'role'},      # + an optional shortest runtime: PAIR-REQUEST coder 40m
    'REPLY': {'who': 'all', 'takes': 'number?'},
    'FYI': {'who': 'all', 'takes': 'role'},          # + an optional request number: PAIR-FYI auditor #43
    'ACCEPT': {'who': 'all', 'takes': 'number'},     # 2026-12-11: checked and accepted; closes another's request
    'NOTHING': {'who': 'all', 'takes': None},        # 2026-12-11: this reply is for nobody
    'HANDOFF': {'who': 'orchestrator', 'takes': None},
    'RESULT': {'who': 'auditor', 'takes': 'number?'},
    'CANCEL': {'who': 'all', 'takes': 'number'},
    'NOTE': {'who': 'all', 'takes': None},
    'ASK': {'who': 'all', 'takes': None},
    'STUCK': {'who': 'orchestrator', 'takes': None},
    'WAIT': {'who': 'all', 'takes': 'time?'},        # + an optional request number first: PAIR-WAIT #43 35m
    'DONE': {'who': 'orchestrator', 'takes': None},
}
RETIRED = {'TO': 'PAIR-REQUEST or PAIR-FYI', 'BLOCKED': 'PAIR-REQUEST orchestrator', 'CONSULT': 'PAIR-REQUEST researcher',
           'SEND': 'PAIR-REQUEST or PAIR-FYI', 'NOW': 'PAIR-REQUEST or PAIR-FYI'}
SENDING = ('REQUEST', 'REPLY', 'FYI', 'HANDOFF', 'RESULT')

HEADER = re.compile(r'PAIR[-_ ]?([A-Za-z]+)\b[ \t]*(.*)$', re.I)
DRESS = re.compile(r'^(?:[#>*_\s]|[-•]\s|\d+[.)]\s)*')  # A heading mark, bold, a list mark in front of the word.
ROLE = re.compile(r'[:\-–—\s]*(?:to\s+)?(?:the\s+)?(orchestrator|researcher|auditor|coder|agent\s*([1-9]))\b'
                  r'\s*(?:[·,]?\s*\(?agent\s*[1-9]\)?)?\s*(?:\((?:orchestrator|researcher|auditor|coder)\))?[.)\]]*', re.I)
NUMBER = re.compile(r'[:\-–—\s]*(?:to\s+|for\s+)?\(?(?:request\s+|plan\s+)?#?(\d+)\)?[.]*', re.I)
SPAN = re.compile(r'[:\s]*((?:\d+(?:\.\d+)?\s*(?:hours?|hrs?|h|minutes?|mins?|m|seconds?|secs?|s)\b\s*)+|until\s+\d{1,2}[:.]\d{2}|\d{1,2}:\d{2})', re.I)
RULE = re.compile(r'(?:-{3,}|\*{3,}|_{3,}|—{2,})')


@dataclass
class Part:
    word: str            # 'REQUEST', 'NOTE', …
    arg: object = None   # a role, a request number, a wait's words; '?' when a receiver is missing
    body: str = ''
    line: int = 0        # 1-based line of its header, for the repair note
    number: int = None   # FYI and WAIT: the request it is about (#43), when written
    span: str = None     # REQUEST: the shortest runtime the sender expects (40m), when written


@dataclass
class Reply:
    preamble: str = ''                         # text above the first header: it reaches nobody (a leaf's is its report)
    parts: list = field(default_factory=list)
    faults: list = field(default_factory=list)  # boundary and spelling faults; one fault holds the whole reply

    @property
    def sends(self):
        return [part for part in self.parts if part.word in SENDING]


def header_of(line, names=None):
    """(word, arg, inline text) when the line is a header, ('?', word, None) for a PAIR- word this relay does not have,
    None for ordinary text. names: {'agent 3': 'auditor'} for pane names."""
    bare = line.strip()
    if not bare or bare.startswith('>') or bare.startswith('`') or line.startswith('    ') or line.startswith('\t'):
        return None
    core = DRESS.sub('', bare)
    core = re.sub(r'^(PAIR[-_ ]?[A-Za-z]+)[*_`]+', r'\1 ', core)   # **PAIR-NOTE** text
    match = HEADER.match(core)
    if not match:
        return None
    word, rest = match[1].upper(), match[2].strip().strip('*_`').strip()
    rest = re.sub(r'^:\s*[*_`]+\s*', ': ', rest)  # **PAIR-NOTE:** text
    if word not in WORDS:
        # A PAIR- word that is not ours stands as a header only when it is alone or followed by a colon.
        return ('?', word, None, {}) if (not rest or rest.startswith(':') or ROLE.fullmatch(rest)) else None
    takes, arg, extra = WORDS[word]['takes'], None, {}
    if word == 'WAIT':
        found = re.match(r'\s*(?:for\s+|on\s+)?(?:request\s+)?#(\d+)\b[.,]?', rest, re.I)  # Before any colon only.
        if found:
            extra['number'], rest = int(found[1]), rest[found.end():].strip()
    if takes == 'role':
        found = ROLE.match(rest)
        if not found:
            return (word, '?', '', {}) if (not rest or rest in (':', '.')) else None
        named = found[1].lower()
        arg = (names or {}).get(re.sub(r'\s+', ' ', named), None) if named.startswith('agent') else named
        if arg is None:
            arg = {'1': 'orchestrator', '2': 'researcher', '3': 'auditor', '4': 'coder'}.get(found[2] or '', '?')
        rest = rest[found.end():].strip()
        again = ROLE.match(rest.lstrip(',&+ ').removeprefix('and ').lstrip()) if rest[:1] in (',', '&', '+') or rest.lower().startswith('and ') else None
        if again:
            return (word, '??', '', {})  # Two receivers on one header.
        # An optional number or runtime stands before any colon: after the colon starts the text
        # (Codex, 2026-12-11: "PAIR-FYI auditor: #7 is still running" had been read as plain text).
        if word == 'FYI' and not rest.startswith(':'):
            found = re.match(r'\s*(?:about\s+|on\s+|for\s+)?(?:request\s+)?#(\d+)\b[.,]?', rest, re.I)
            if found:
                extra['number'], rest = int(found[1]), rest[found.end():].strip()
        elif word == 'REQUEST' and not rest.startswith(':'):
            found = SPAN.match(rest)
            if found and not found[1].lower().startswith('until') and ':' not in found[1]:
                extra['span'], rest = found[1].strip(), rest[found.end():].strip()
    elif takes in ('number', 'number?'):
        found = NUMBER.match(rest) if rest and not rest.startswith(':') or re.match(r':\s*#?\d+\s*$', rest) else None
        if found and found.end() > 0:
            arg, rest = int(found[1]), rest[found.end():].strip()
    elif takes == 'time?':
        found = SPAN.match(rest)
        if found:
            arg, rest = found[1].strip(), rest[found.end():].strip()
        if rest and not rest.startswith(':'):
            rest = ': ' + rest.lstrip('.,;-–— ')  # "PAIR-WAIT 20m the tests are running": the rest is its reason.
    rest = rest.rstrip()
    if rest in ('.', '!', '…'):
        rest = ''
    if rest.startswith(':'):
        return (word, arg, rest[1:].strip(), extra)
    if rest:
        return None  # Words after it without a colon: a sentence about the word, not a header.
    return (word, arg, '', extra)


def read_reply(text, names=None):
    """One reply as its preamble, parts and faults. Nothing here knows roles or requests."""
    reply = Reply()
    preamble, current, after_rule, fenced = [], None, False, False
    for number, line in enumerate(str(text).replace('\r\n', '\n').replace('\r', '\n').split('\n'), 1):
        bare = line.strip()
        if bare.startswith('```') or bare.startswith('~~~'):
            fenced = not fenced
            head = None
        elif fenced:
            head = None
        elif RULE.fullmatch(bare):
            after_rule = True
            continue
        else:
            head = header_of(line, names)
        if head is not None:
            word, arg, inline, extra = head
            if word == '?':
                hint = RETIRED.get(arg)
                reply.faults.append(f'line {number}: PAIR-{arg} is not a word of this relay' + (f'; use {hint}' if hint else ''))
                word, arg, inline = 'UNKNOWN', arg, ''
            elif current is not None and not after_rule:
                reply.faults.append(f'line {number}: PAIR-{word} stands inside the text of the part above it with no --- line '
                                    'before it. A new part needs a line with only --- above its header; a line that only '
                                    'mentions a control word goes after ">" or inside a code fence')
            if arg == '?':
                reply.faults.append(f'line {number}: PAIR-{word} needs its receiver on the same line, for example PAIR-{word} {{partner}}')  # The policy names a real partner.
            if arg == '??':
                reply.faults.append(f'line {number}: one part goes to one receiver; write a part for each')
            current = Part(word, None if arg in ('?', '??') else arg, inline, number, extra.get('number'), extra.get('span'))
            reply.parts.append(current)
            after_rule = False
            continue
        if not bare and after_rule:
            continue  # Blank lines between --- and the next header.
        if after_rule and current is not None:
            current.body += ('\n' if current.body else '') + '---'  # A rule inside the text, not a boundary.
        after_rule = False
        if current is None:
            preamble.append(line)
        else:
            current.body += ('\n' if current.body or not bare else '') + line if current.body or bare else ''
    reply.preamble = '\n'.join(preamble).strip()
    for part in reply.parts:
        part.body = part.body.strip('\n').rstrip()
    # The old habit: a summary, then PAIR-DONE alone on the last line.
    if len(reply.parts) == 1 and reply.parts[0].word == 'DONE' and not reply.parts[0].body and reply.preamble:
        reply.parts[0].body, reply.preamble = reply.preamble, ''
    return reply


def words_in(text):
    return len(re.findall(r'[^\W_]+', text or ''))


def seconds_of(span, now=None):
    """A wait's length in seconds from '20m', '1h 30m', '90 s', 'until 14:30' or '14:30'; None when it has none."""
    import time as clock
    if not span:
        return None
    at = re.search(r'(\d{1,2})[:.](\d{2})', span)
    if at and not re.search(r'\d\s*(?:h|m|s)', span, re.I):
        now = clock.time() if now is None else now
        local = clock.localtime(now)
        target = clock.mktime(local[:3] + (int(at[1]) % 24, int(at[2]) % 60, 0) + local[6:])
        return int(target - now) % 86400 or 86400
    total = 0.0
    for amount, unit in re.findall(r'(\d+(?:\.\d+)?)\s*(hours?|hrs?|h|minutes?|mins?|m|seconds?|secs?|s)\b', span, re.I):
        total += float(amount) * {'h': 3600, 'm': 60, 's': 1}[unit[0].lower()]
    return int(total) or None
