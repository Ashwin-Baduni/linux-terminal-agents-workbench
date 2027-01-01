"""A file an agent named without its folder: looked for in the pane's git top folder and in the pane's own
conversation, never by walking a tree (decision: wrapped-path-open, the v4.4.8 update). Only existence is asked of the
files named; none is read."""
from __future__ import annotations

import json
import os
from pathlib import Path
import re
import time

SEARCH_BYTES = 128 * 1024 * 1024   # of the conversation's newest part, searched for the name itself
TAIL_BYTES = 4 * 1024 * 1024    # its newest part, read line by line for the folders it names
BLOCK_BYTES = 4 * 1024 * 1024   # searched at a time, newest first
SECONDS = 0.3                   # the menu waits no longer than this; past it there is no Open
CHOICES = 20                    # files one list offers, the newest mention first
FOLDERS = 300                   # folders of the conversation asked for a relative name
BEFORE = 400                    # characters before a name in which its full path may start
BEFORE_BYTES = 1600             # the same in the file's bytes, where a character may take four
STARTS = 8                      # the nearest places there that could start it

# What may stand before a path in a conversation's text.
BOUND = ' \t\n\r\'"`(<[{=:'
# A full or home path inside text, for the folders a conversation names.
PATHS = re.compile(r'(?:^|(?<=[\s\'"`(<\[{=:]))~?/[^\s\'"`<>()\[\]{}|,;*?]+')
# The same in quotes, read whole, so that a folder with a space in its path is one folder; and the argument of cd.
QUOTED = re.compile(r'(?<!\w)(["\'`])(~?/[^"\'`\n]{1,400}?)\1')
CD = re.compile(r'\bcd\s+(?:"(~?/[^"\n]{1,400})"|\'(~?/[^\'\n]{1,400})\'|(~?/(?:\\ |[^\s;&|"\'`)])+))')
ESCAPE = re.compile(r'\\(.)')     # a JSON escape in the file's bytes


def is_a_name(name):
    """Whether a word looks like a file or folder named without its full path: a "/" inside, or an extension."""
    if not name or '://' in name or name.startswith(('/', '~')) or len(name) > 1000:
        return False
    if any(len(part) > 255 for part in name.split('/')) or any(ord(c) < 32 for c in name):
        return False
    suffix = Path(name).suffix
    extension = 1 < len(suffix) <= 9 and suffix[1:].isalnum() and not suffix[1:].isdigit()
    return '/' in name.strip('/') or extension


def git_top(folder):
    path = Path(folder)
    return next((candidate for candidate in (path, *path.parents) if (candidate / '.git').exists()), None)


def _existing(path):
    try:
        return os.path.realpath(path) if os.path.exists(path) else None
    except (OSError, ValueError):
        return None


def _newest_lines(conversation):
    """The conversation's last TAIL_BYTES as lines, newest first; the line the cut went through is left out."""
    with open(conversation, 'rb') as file:
        size = file.seek(0, os.SEEK_END)
        start = max(0, size - TAIL_BYTES)
        file.seek(start)
        lines = file.read(TAIL_BYTES).split(b'\n')
    return reversed(lines[1:] if start else lines)


def _strings(value, key=''):
    """(key, text) of every string in a conversation's line, the later ones first. Codex keeps a call's arguments as
    JSON inside a string, so such a string is opened too."""
    if isinstance(value, str):
        if value.startswith('{"'):
            try:
                yield from _strings(json.loads(value), key)
                return
            except (ValueError, RecursionError):
                pass
        yield key, value
    elif isinstance(value, dict):
        for name, item in reversed(list(value.items())):
            yield from _strings(item, name)
    elif isinstance(value, list):
        for item in reversed(value):
            yield from _strings(item, key)


def _full_path(text, at, end):
    """The existing full or home path that ends with text[at:end] (a "/" and the name), the longest of those starting
    nearby, or None; also None where the name goes on after end (another file, or a folder on the way)."""
    after = text[end:end + 2]
    if after[:1].isalnum() or after[:1] in ('_', '-', '/') or (after[:1] == '.' and after[1:].isalnum()):
        return None
    low = max(0, at - BEFORE)
    low = max(low, text.rfind('\n', low, at) + 1)
    starts = [i for i in range(low, at + 1) if text[i] in '/~' and (i == 0 or text[i - 1] in BOUND)]
    for start in starts[-STARTS:]:
        found = _existing(os.path.expanduser(text[start:end]))
        if found:
            return found
    return None


def _unescaped(piece):
    """The bytes of a conversation's line around a mention as the text they stand for: JSON's escapes undone, twice
    where a Codex keeps a call's arguments as JSON inside a string."""
    text = piece.decode('utf-8', 'replace')
    for _ in range(2):
        text = ESCAPE.sub(lambda m: {'n': '\n', 't': '\t', 'r': '\r'}.get(m[1], m[1]), text)
    return text


def _full_mentions(name, conversation, deadline):
    """Existing files the conversation names by a full path that ends in "/" + name, newest mention first. Its last
    SEARCH_BYTES are searched for the name itself, block by block from the end, and only what stands around a hit is
    read, so hours of work are reached in the time. Out of time, what was found is given only when the newest
    TAIL_BYTES were all searched; less than that would not be an answer."""
    needle = '/' + name
    wanted = needle.encode()
    found, tried = {}, set()
    with open(conversation, 'rb') as file:
        size = end = file.seek(0, os.SEEK_END)
        low = max(0, size - SEARCH_BYTES)

        def late(searched_to):
            if time.monotonic() <= deadline:
                return False
            if size - searched_to < TAIL_BYTES:
                raise TimeoutError
            return True

        while end > low and len(found) < CHOICES:
            if late(end):
                break
            start = max(low, end - BLOCK_BYTES)
            lead = max(0, start - BEFORE_BYTES)
            file.seek(lead)
            block = file.read(end - lead + len(wanted) + 4)   # a name across two blocks is read whole
            hits, at = [], block.find(wanted, start - lead)
            while 0 <= at < end - lead:
                hits.append(at)
                at = block.find(wanted, at + 1)
            for at in reversed(hits):
                if late(lead + at) or len(found) >= CHOICES:
                    return list(found)
                piece = block[max(0, at - BEFORE_BYTES):at + len(wanted) + 4]
                if piece in tried:
                    continue
                tried.add(piece)
                text = _unescaped(piece)
                place = text.rfind(needle)
                path = _full_path(text, place, place + len(needle)) if place >= 0 else None
                if path:
                    found.setdefault(path, None)
            end = start
    return list(found)


def _folders_in(text):
    """The folders or paths a text names, the later ones first: a cd's argument, a quoted path whole, and every path
    up to a space."""
    named = [(m.start(), next(g for g in m.groups() if g).replace('\\ ', ' ')) for m in CD.finditer(text)]
    named += [(m.start(), m[2]) for m in QUOTED.finditer(text)]
    named += [(m.start(), m[0]) for m in PATHS.finditer(text)]
    return [value for _, value in sorted(named, key=lambda item: item[0], reverse=True)]


def _folder_mentions(name, conversation, deadline):
    """Existing files name in the folders the conversation names: a full path's folder (the path itself when it is one)
    and a command's working folder."""
    found, asked = {}, set()
    for line in _newest_lines(conversation):
        if time.monotonic() > deadline:
            raise TimeoutError
        if b'/' not in line:
            continue
        try:
            item = json.loads(line)
        except (ValueError, RecursionError):
            continue
        for key, text in _strings(item):
            if key in ('cwd', 'workdir') and text.startswith('/'):
                mentioned = [text]
            else:
                mentioned = _folders_in(text)
            for value in mentioned:
                value = re.sub(r'(?::\d+)*[.:!]*$', '', value)
                if value in asked or len(value) < 2:
                    continue
                if time.monotonic() > deadline:
                    raise TimeoutError
                if len(asked) >= FOLDERS or len(found) >= CHOICES:
                    return list(found)
                asked.add(value)
                folder = os.path.expanduser(value)
                if not os.path.isdir(folder):
                    folder = os.path.dirname(folder)
                path = _existing(os.path.join(folder, name))
                if path:
                    found.setdefault(path, None)
    return list(found)


def find_named(name, folder, conversation, deadline):
    """The files that answer to name, newest mention first, or []. conversation(): the pane's conversation file, or
    None. The first step that gives something ends the search: the git top folder of the pane's folder, full paths in
    the conversation, folders named in it. Past deadline (SECONDS after the click's lookup began) nothing is given: a
    part of the answer could look like one file where there are two."""
    top = git_top(folder)
    if top and top != Path(folder):
        path = _existing(os.path.join(top, name))
        if path:
            return [Path(path)]
    try:
        source = conversation()
        if not source or not os.path.isfile(source):   # a pipe would block the menu
            return []
        found = _full_mentions(name, source, deadline) or _folder_mentions(name, source, deadline)
    except (OSError, TimeoutError):
        return []
    return [Path(path) for path in found]
