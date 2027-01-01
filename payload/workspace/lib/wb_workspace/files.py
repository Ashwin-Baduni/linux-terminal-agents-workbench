"""Files from a pane: open a clicked path (spaces too), find and search, Git review and working folders,
previews and saved output."""
from __future__ import annotations

import json
import os
from pathlib import Path
import re
import shlex
import subprocess
import tempfile
import time
from urllib.parse import unquote_to_bytes

from .system import home_path, option, run, SELF, spawn, STATE, tmux
from .panes import new_pane, pane, panes
from .dialogs import BACK, choose, dialog, info, pick_folder
from .storage import remember
from .transcripts import output_text
from . import named
from .named import find_named, is_a_name
from .session_files import codex_session, open_session_file


def open_file(path, line=None, column=None):
    path = Path(path).resolve()
    if not path.exists():
        raise ValueError('File not found: ' + str(path))
    if line and path.is_file():
        spawn(['gnome-text-editor', path, f'+{line}:{column or 1}'])
    else:
        spawn(['xdg-open', path])


def parse_reference(word, folder):
    value, line, column = bare_reference(word)
    return Path(folder, os.path.expanduser(value)).resolve(), line, column


def bare_reference(word):
    """(name, line, column) of a word as shown: quotes, brackets and the sentence's punctuation left out."""
    value = word.strip()
    line = column = None
    previous = None
    while previous != value:
        previous = value
        value = value.strip('`\'"()[]<>{}').rstrip('.,;!?')
        match = re.search(r':(\d+)(?::(\d+))?:?$', value)
        if match:
            line = int(match[1])
            column = int(match[2]) if match[2] else None
            value = value[:match.start()]
        value = value.rstrip(':')
    return value, line, column


def clicked_reference(word, text_line, x, folder):
    """The file a right-click points at, also when its path has spaces. tmux gives only the space-separated word
    under the mouse, so a path like `~/Project notes/REPORT.md` was split and never opened. The word alone is tried first, as
    before; otherwise every stretch of the clicked line that covers the word, starts like a path and ends at a word
    boundary is tried, longest first, and the first that exists wins."""
    first = parse_reference(word, folder)
    if first[0].exists() or not text_line or not word:
        return first
    spots = [m.start() for m in re.finditer(re.escape(word), text_line)]
    if not spots:
        return first
    try:
        click = int(x)
    except (TypeError, ValueError):
        click = spots[0]
    at = min(spots, key=lambda s: abs(s + len(word) / 2 - click))
    end_of_word = at + len(word)
    # A path starts at /, ~ or ./ after a space, a quote or a bracket (or at the line start).
    starts = [i for i in range(0, at + 1) if text_line[i] in '/~.' and (i == 0 or text_line[i - 1] in ' \t\'"`(<[{')]
    ends = [j for j in range(end_of_word, len(text_line) + 1)
            if j == len(text_line) or text_line[j] in ' \t\'"`)>]}']
    found = []
    for i in starts:
        for j in ends:
            if j - i > 4096:
                break
            path, line, column = parse_reference(text_line[i:j], folder)
            if path.exists():
                found.append((j - i, (path, line, column)))
    return max(found, key=lambda f: f[0])[1] if found else first


# Characters a pane draws beside text: box edges, Claude's reply mark, quote bars. They are not part of a path.
GUTTER = set('│┃┆┊▏▎▍╎║⎿') | {chr(c) for c in range(0x2500, 0x2580)}
JOIN_LINES = 12  # lines joined above and below the clicked one, at most (150 characters in 20 columns take eight)
EDGE_SLACK = 2   # a wrapped line may stop this many columns short of the edge (an agent's own right margin)
# What ends a name clicked without its folder: a space, or one of the Workspace's word separators.
NAME_END = ' \t\'"`()[]{}<>,;|'


def _content(raw):
    """(start column, text, end column) of one pane line without its indent and gutters on either side."""
    start = 0
    while start < len(raw) and (raw[start].isspace() or raw[start] in GUTTER):
        start += 1
    end = len(raw.rstrip())
    while end > start and (raw[end - 1] in GUTTER or raw[end - 1].isspace()):
        end -= 1
    return start, raw[start:end], len(raw.rstrip())


def _reaches_edge(raw, width):
    """Whether a pane line runs on into the next: its text (inside a right gutter, if it has one) reaches the edge."""
    start, text, last = _content(raw)
    if not text:
        return False
    stripped = raw.rstrip()
    if stripped and stripped[-1] in GUTTER:  # a box: its text runs to the box's own edge
        return start + len(text) >= len(stripped) - 1 - EDGE_SLACK
    return last >= width - EDGE_SLACK


def _runs_on(raw, following, width):
    """Whether a pane line may go on in the next: it reaches the edge, or the next line's first word would not have
    fitted in the space left (an agent breaks a long path after a "/" or "-", often well before the edge). The whole
    word, not the piece up to such a mark: programs differ in the marks they break after, and a piece they would not
    have made looks as if it fitted. A wrong join finds nothing, since only what exists is opened."""
    start, text, _ = _content(raw)
    after = _content(following)[1]
    if not text or not after:
        return False
    if _reaches_edge(raw, width):
        return True
    stripped = raw.rstrip()
    edge = len(stripped) - 1 if stripped[-1] in GUTTER else width
    return len(after.split()[0]) + EDGE_SLACK >= edge - (start + len(text))


def _joined(lines, row, width):
    """(first, last): the rows that read as one with lines[row], JOIN_LINES each way at most."""
    first = last = row
    while first > max(0, row - JOIN_LINES) and _runs_on(lines[first - 1], lines[first], width):
        first -= 1
    while last < min(len(lines) - 1, row + JOIN_LINES) and _runs_on(lines[last], lines[last + 1], width):
        last += 1
    return first, last


def _glued(upper, lower, upper_raw, width):
    """Whether two rows read with nothing between: the upper one ends inside a path, or was cut at the edge. Anywhere
    else the break stands for a space."""
    return upper[-1] in '/-_' or _reaches_edge(upper_raw, width) or (lower[0] in '/._' and '/' in upper.split()[-1])


def _read_rows(lines, first, last, width, glue=None):
    """(text, offsets, bodies) of lines[first..last] read as one: indents and gutters left out, glue between the rows,
    or (None) what each break itself reads as."""
    bodies = [_content(line)[1] for line in lines[first:last + 1]]
    text, offsets = '', []
    for k, body in enumerate(bodies):
        if k:
            text += glue if glue is not None else '' if _glued(bodies[k - 1], body, lines[first + k - 1], width) else ' '
        offsets.append(len(text))
        text += body
    return text, offsets, bodies


def _stretches(text, click, folder, breaks=()):
    """Existing references in text whose stretch covers the column click: (length, (path, line, column)). breaks: the
    places where a row of the pane began or ended, where a path may start or end whatever stands beside it."""
    if not 0 <= click < len(text):
        return []
    word_start = click
    while word_start > 0 and not text[word_start - 1].isspace():
        word_start -= 1
    bound = ' \t\'"`(<[{'
    starts = sorted({word_start} | {i for i in breaks if i <= click} | {i for i in range(0, click + 1)
                                                                       if text[i] in '/~.' and (i == 0 or text[i - 1] in bound)})
    ends = sorted({j for j in breaks if j > click} | {j for j in range(click + 1, len(text) + 1)
                                                      if j == len(text) or text[j] in ' \t\'"`)>]}'})
    found = []
    for i in starts:
        asked = -1
        for j in ends:
            cut = text.rfind('/', i, j)
            # No longer stretch can exist past a folder that does not, or with a name longer than a file may have: a
            # screen full of text is then asked about far less.
            if j - i > 4096 or j - max(cut, i) > 280:
                break
            if cut > i and cut != asked:
                asked = cut
                parent = text[i:cut].lstrip(' \t\'"`([<{')
                if parent and '..' not in parent and not os.path.isdir(os.path.join(folder, os.path.expanduser(parent))):
                    break
            path, line, column = parse_reference(text[i:j], folder)
            if text[i:j].strip() and path.exists():
                found.append((j - i, (path, line, column)))
    return found


# A local file:// address (decision: wrapped-path-open, the v4.0.7 update): the destination of a Markdown link an agent
# wrote, shown unrendered in a relay tab or a printed file, or a bare address.
ADDRESS_AFTER = ' \t\'"`(<[{'
CLOSER = {'(': ')', '[': ']', '{': '}', '<': '>', '"': '"', "'": "'", '`': '`'}
OPENER = {')': '(', ']': '[', '}': '{', '>': '<'}


def _addresses(text):
    """The file:// addresses in text, as (start, end, stop, file). One starts at the f of file://, at the text's start
    or after a space, a quote or an opening bracket (so never inside profile:// or inside another address), and runs to
    the first whitespace or to what closes the quote or bracket in front of it (stop). The sentence's punctuation and
    an unmatched closing bracket after it are left out (end). file is what it names, decoded once, or None."""
    found = []
    for match in re.finditer('file://', text):
        start = match.start()
        if start and text[start - 1] not in ADDRESS_AFTER:
            continue
        closer = CLOSER.get(text[start - 1]) if start else None
        stop = match.end()
        while stop < len(text) and not text[stop].isspace() and text[stop] != closer:
            stop += 1
        end = stop
        while end > match.end() and _trailing(text, start, end):
            end -= 1
        found.append((start, end, stop, _address_file(text[match.end():end])))
    return found


def _trailing(text, start, end):
    """Whether the last character of text[start:end] belongs to the sentence, not the address: punctuation, a quote, or
    a closing bracket the address did not open."""
    last = text[end - 1]
    if last in '.,;:!?"\'`':
        return True
    return last in OPENER and text.count(OPENER[last], start, end) < text.count(last, start, end)


def _address_file(rest):
    """The file an address names, from what follows file://: its path with each %XX decoded once (a + stays a +, and
    no :line:column is read from it), or None for a host (file://server/...), an invalid escape or a control character."""
    if not rest.startswith('/') or re.search('%(?![0-9A-Fa-f]{2})', rest):
        return None
    try:
        name = unquote_to_bytes(rest).decode()
    except UnicodeDecodeError:
        return None
    return None if any(ord(c) < 32 or ord(c) == 127 for c in name) else Path(name)


def _existing(path):
    try:
        return path.resolve() if path.exists() else None
    except (OSError, RuntimeError, ValueError):
        return None


def _address_target(lines, row, x, first, last):
    """For a click inside a file:// address: [(file, None, None)] when the file it names exists, else [None]; nothing
    else is tried for that click, since an address names exactly one file. [] for a click outside every address.
    Rows joined with the clicked one are read with nothing between them first (an address holds no space, so a
    complete joined address beats a fragment), then with a space (a row that ended at a word before an address); a
    piece of an address that stops at such a joining space is a fragment and is left out."""
    if first == last:
        readings = [(lines[row], x, set())]
    else:
        parts = [_content(line)[1] for line in lines[first:last + 1]]
        start = _content(lines[row])[0]
        if not start <= x < start + len(parts[row - first]):
            return []
        readings = []
        for glue in ('', ' '):
            ends = [sum(len(t) + len(glue) for t in parts[:k + 1]) - len(glue) for k in range(len(parts))]
            joints = set(ends[:-1]) if glue else set()
            before = ends[row - first] - len(parts[row - first])
            readings.append((glue.join(parts), before + x - start, joints))
    covered = False
    for text, click, joints in readings:
        for begin, end, stop, file in _addresses(text):
            if begin <= click < end and not (stop == end and stop in joints):
                covered = True
                found = _existing(file) if file else None
                if found:
                    return [(found, None, None)]
    return [None] if covered else []


def clicked_target(word, lines, row, x, width, folder):
    """The file a right-click points at, from the pane's lines around the clicked one (lines[row] is it, x its column):
    the clicked word alone, any stretch of the clicked line that covers the click (a path with spaces), or the same in
    the clicked line joined with up to JOIN_LINES lines above and below, across lines that run on (an agent wraps a
    long path itself; tmux gives only the clicked line). Indents and gutters are left out. The longest
    reference that exists wins, so a wrapped path beats a folder that is only its beginning and a bare name that also
    exists in the pane's folder. The exception: a click inside a local file:// address gives the file it names or
    nothing (decision: wrapped-path-open, the v4.0.7 update). (path, line, column), or None when nothing there exists."""
    first = last = row
    if 0 <= row < len(lines):
        first, last = _joined(lines, row, width)
        address = _address_target(lines, row, x, first, last)
        if address:
            return address[0]
    found = []
    if word:
        path, line, column = parse_reference(word, folder)
        if path.exists():
            found.append((len(word.strip()), (path, line, column)))
    if 0 <= row < len(lines):
        found += _stretches(lines[row], x, folder)
        if first != last:
            start, body, _ = _content(lines[row])
            at = min(max(x - start, 0), max(len(body) - 1, 0))
            for glue in ('', ' ', None):  # a path broken at the edge, wrapped at spaces inside it, or both
                text, offsets, bodies = _read_rows(lines, first, last, width, glue)
                breaks = {edge for offset, part in zip(offsets, bodies) for edge in (offset, offset + len(part))}
                found += _stretches(text, offsets[row - first] + at, folder, breaks)
    return max(found, key=lambda f: f[0])[1] if found else None


def _names_at(lines, row, x, width):
    """(readings, wrapped) of the word at column x of lines[row], read across the rows it is broken over; ([], False)
    when no word is there. readings: the whole word first; where it was joined only because a row was full, also the
    part the click is on (a word that ended exactly at the edge). wrapped: longer than what the clicked row shows."""
    first, last = _joined(lines, row, width)
    text, offsets, bodies = _read_rows(lines, first, last, width)
    start, body, _ = _content(lines[row])
    if not start <= x < start + len(body):
        return [], False
    at = offsets[row - first] + x - start
    if text[at] in NAME_END:
        return [], False
    left, right = at, at
    while left > 0 and text[left - 1] not in NAME_END:
        left -= 1
    while right < len(text) and text[right] not in NAME_END:
        right += 1
    readings = [text[left:right]]
    for offset, above in zip(offsets[1:], bodies):
        if left < offset < right and above[-1] not in '/-_':
            upper, lower = text[left:offset], text[offset:right]
            if at < offset and is_a_name(bare_reference(upper)[0]):
                readings.append(upper)
            elif at >= offset and '/' not in upper:
                readings.append(lower)
    wrapped = left < offsets[row - first] or right > offsets[row - first] + len(body)
    return [bare_reference(reading) for reading in readings], wrapped


def clicked_targets(word, lines, row, x, width, folder, conversation):
    """(choices, looked up): the files a right-click offers, each (path, line, column). What clicked_target finds on the
    screen; where it finds nothing, or only a piece of a longer name broken over rows, a name without its folder is
    looked for in the git top folder and in conversation() (named.find_named), and may answer with several files,
    newest mention first. A click inside a file:// address is never looked for: it names exactly one file."""
    found = clicked_target(word, lines, row, x, width, folder)
    on_screen = [found] if found else []
    if not 0 <= row < len(lines) or _address_target(lines, row, x, *_joined(lines, row, width)):
        return on_screen, False
    readings, wrapped = _names_at(lines, row, x, width)
    readings = [(name[2:] if name.startswith('./') else name, line, column) for name, line, column in readings]
    if found and (not wrapped or any(str(found[0]).endswith('/' + name) for name, _, _ in readings)):
        return on_screen, False
    deadline = time.monotonic() + named.SECONDS      # one limit for the whole step
    for name, line, column in readings:
        paths = find_named(name, folder, conversation, deadline) if is_a_name(name) else []
        if paths:
            return [(path, line, column) for path in paths], True
    return on_screen, False


def pane_conversation(target):
    """The conversation file of the agent in a pane, or None: Claude's transcript from its hook, Codex's session file
    by its thread, or the one its process has open."""
    fields = ('@workspace_agent', '@workspace_transcript', '@workspace_thread', 'pane_pid')
    result = tmux('display-message', '-p', '-t', target, '\x1f'.join('#{' + f + '}' for f in fields), check=False)
    values = result.stdout.rstrip('\n').split('\x1f') if result.returncode == 0 else []
    if len(values) != len(fields):
        return None
    agent, transcript, thread, pid = values
    if transcript and agent != 'codex':
        return transcript
    return codex_session(thread) or (open_session_file(pid) if agent == 'codex' and pid.isdigit() else None)


def read_click(target):
    """The one file a right-click's target is, (path, line, column); None for none, and for several (read_target)."""
    choices = read_target(target)[0]
    return choices[0] if len(choices) == 1 else None


def read_target(target):
    """(choices, looked up) for the right-click's target in a pane, worked out once when the menu opens (decision:
    wrapped-path-open): the clicked word, row and column the binding kept, and the pane's lines around that row as they
    are now (a pane scrolled back is read where it shows). Stored on the pane as @clicked_target, so the Open row and
    bin/open-path name and open the same files even when the screen has moved on."""
    fields = ('@clicked', '@clicked_line', '@clicked_x', '@clicked_y', 'pane_width', 'scroll_position', 'history_size',
              'pane_current_path', '@clicked_target')
    result = tmux('display-message', '-p', '-t', target, '\x1f'.join('#{' + f + '}' for f in fields), check=False)
    values = dict(zip(fields, result.stdout.rstrip('\n').split('\x1f'))) if result.returncode == 0 else {}
    if values.get('@clicked_target'):
        return stored_choices(values['@clicked_target'])
    word, folder = (values.get('@clicked') or '').strip(), values.get('pane_current_path') or ''
    x = int(values['@clicked_x']) if (values.get('@clicked_x') or '').isdigit() else 0
    try:
        width = int(values.get('pane_width') or 0)
        y = int(values['@clicked_y'])   # missing in a Workspace opened before the binding kept it: the line alone
        shown = y - int(values.get('scroll_position') or 0)   # the clicked row in capture-pane's numbering
        first = max(shown - JOIN_LINES, -int(values.get('history_size') or 0))
        captured = tmux('capture-pane', '-p', '-t', target, '-S', str(first), '-E', str(shown + JOIN_LINES), check=False)
        lines, row = captured.stdout.split('\n'), shown - first
    except (KeyError, ValueError):
        lines, row, width = [values.get('@clicked_line') or ''], 0, 0
    choices, looked = (clicked_targets(word, lines, row, x, width, folder, lambda: pane_conversation(target))
                       if folder else ([], False))
    rows = [[str(path), line, column] for path, line, column in choices]
    if not rows:
        stored = '-'
    elif len(rows) > 1:
        stored = json.dumps({'several': rows})
    else:
        stored = json.dumps(rows[0] + (['found'] if looked else []))
    option(target, '@clicked_target', stored)
    return choices, looked


def forget_click(target):
    """A new right-click: the target an earlier click stored on the pane is forgotten, so read_click works it out again.
    The binding unsets it too, but a Workspace server keeps the binding it loaded: under one from before the binding
    did, the first click's "no file" stuck on the pane and Open was gone (decision: wrapped-path-open, the v4.0.5
    update). Back to the first list is not a new click and keeps it."""
    tmux('set-option', '-pu', '-t', target, '@clicked_target', check=False)


def stored_target(value):
    """The one target read_target stored: (Path, line, column), or None for none, several or anything unreadable."""
    choices = stored_choices(value)[0]
    return choices[0] if len(choices) == 1 else None


def stored_choices(value):
    """(choices, looked up) as read_target stored them: '-', [path, line, column] (the form every release reads), that
    with "found" for a name looked up, or {"several": [...]}. ([], False) for anything unreadable."""
    try:
        data = json.loads(value)
        several = isinstance(data, dict)
        rows = data['several'] if several else [data[:3]]
        looked = several or data[3:] == ['found']
        return [(Path(path), line, column) for path, line, column in rows], looked
    except (TypeError, ValueError, KeyError):
        return [], False


def open_choice(target):
    """Several files answer to the clicked name: one list of their full paths, the newest mention first, never a
    silent choice. True when its Back was pressed."""
    choices = [choice for choice in read_target(target)[0] if choice[0].exists()]
    if not choices:
        raise ValueError('Those files are gone.')
    picked = choose(f'Open {choices[0][0].name}', [(str(i), str(path)) for i, (path, _, _) in enumerate(choices)],
                    ('File',), back=True)
    if picked is BACK:
        return True
    if picked is not None:
        open_file(*choices[int(picked)])


# The most a search shows; one more is asked for, so that a cut list is only called cut when there is more.
MATCHES_SHOWN, MATCHES_A_FILE, FILES_SHOWN = 300, 30, 500


def search_failed(result):
    said = (result.stderr or '').strip().splitlines()
    return ValueError('The search did not finish' + (': ' + said[0] if said else '.'))


def find_file(target, content=False, back=False):
    """Search the project and open what is chosen. back: the field is a later step; True when its Back was pressed."""
    root = Path(pane(target)['root'])
    title = 'Search inside files' if content else 'Find a file'
    typed = ''
    while True:
        query = dialog('entry', title, title, '--ok-label=Search', *(['--entry-text=' + typed] if typed else []),
                       *(['--back'] if back else []))
        if query is BACK:
            return True
        if not query:
            return
        if search_once(root, query, content) is not BACK:
            return
        typed = query   # back to the field, with what was typed


def search_once(root, query, content):
    """One search and its results; BACK when the results' Back was pressed."""
    notes = []
    if content:
        result = run(['rg', '--json', '--fixed-strings', f'--max-count={MATCHES_A_FILE + 1}', '--', query, '.'],
                     cwd=root, check=False)
        matches, in_file, file_cut = [], {}, False
        for raw in result.stdout.splitlines():
            item = json.loads(raw)
            if item['type'] == 'match':
                data = item['data']
                name = data['path'].get('text')
                if name:
                    in_file[name] = in_file.get(name, 0) + 1
                    if in_file[name] > MATCHES_A_FILE:
                        file_cut = True
                        continue
                    line = data['line_number']
                    matches.append((str(len(matches)), name, str(line), data['lines'].get('text', '').strip()))
                    if len(matches) > MATCHES_SHOWN:
                        break
        # rg: 1 is no matches; 2 and more is an error, which may still come with matches.
        if result.returncode not in (0, 1):
            if not matches:
                raise search_failed(result)
            notes.append('Some files could not be searched.')
        if len(matches) > MATCHES_SHOWN:
            notes.append(f'Only the first {MATCHES_SHOWN} matches are shown.')
            del matches[MATCHES_SHOWN:]
        if file_cut:
            notes.append(f'Only the first {MATCHES_A_FILE} matches in a file are shown.')
        full = {entry[0]: [f'{entry[1]} · line {entry[2]}', entry[3]] for entry in matches}
        selected = choose(f'“{query}”', matches, ('File', 'Line', 'Text'), facts=notes, full=full,
                          back=True, parents=['Search inside files']) if matches else None
        if selected is BACK:
            return selected
        if selected is not None:
            entry = matches[int(selected)]
            open_file(root / entry[1], int(entry[2]))
    else:
        result = run(['fdfind', '--type', 'f', '--hidden', '--exclude', '.git', '--fixed-strings',
                      '--', query, '.'], cwd=root, check=False)
        files = result.stdout.splitlines()
        if result.returncode:
            if not files:
                raise search_failed(result)
            notes.append('Some folders could not be searched.')
        if len(files) > FILES_SHOWN:
            notes.append(f'Only the first {FILES_SHOWN} files are shown.')
            del files[FILES_SHOWN:]
        selected = choose(f'“{query}”', [(str(i), file) for i, file in enumerate(files)], facts=notes,
                          back=True, parents=['Find a file']) if files else None
        if selected is BACK:
            return selected
        if selected is not None:
            open_file(root / files[int(selected)])
    if not (matches if content else files):
        info('No matches in this project.')


def git_root(target):
    folder = pane(target)['root']
    result = run(['git', '-C', folder, 'rev-parse', '--show-toplevel'], check=False)
    if result.returncode:
        raise ValueError('This workspace is not a Git repository.')
    return Path(result.stdout.strip())


def review(target):
    spawn(['meld', git_root(target)])


def worktree(target, back=False):
    root = git_root(target)
    branch = dialog('entry', 'Separate working folder', 'Name for the new branch', '--ok-label=Create',
                    '--fact=In ' + home_path(str(root)), *(['--back'] if back else []))
    if branch is BACK:
        return True
    if not branch:
        return
    result = run(['git', 'check-ref-format', '--branch', branch], check=False)
    if result.returncode or branch in ('main', 'master'):
        raise ValueError('Choose a valid new feature branch name.')
    base = pick_folder('Choose the parent folder for the separate checkout')
    if not base:
        return
    destination = Path(base) / (root.name + '-' + branch.replace('/', '-'))
    if destination.exists():
        raise ValueError('That folder already exists: ' + str(destination))
    result = run(['git', '-C', root, 'worktree', 'add', '-b', branch, destination], check=False)
    if result.returncode:
        raise ValueError(result.stderr.strip())
    remember(destination)
    spawn(['xdg-terminal-exec', '--dir=' + str(destination), str(SELF), 'open', destination])


def preview(target, path):
    source = pane(target)
    existing = next((p for p in panes(source['window']) if p['@name'] == 'Preview'), None)
    command = shlex.join([str(SELF), 'render-preview', str(path)])
    if existing:
        tmux('respawn-pane', '-k', '-t', existing['pane_id'], command)
        option(existing['pane_id'], '@workspace_command', json.dumps([str(SELF), 'render-preview', str(path)]))
    else:
        new_pane(target, 'Preview', [SELF, 'render-preview', path], percent=40)


def render_preview(path):
    path = Path(path)
    if not path.is_file():
        raise ValueError('Choose a text or Markdown file to preview.')
    command = ['glow', '-s', 'dark', '-w', '80', str(path)] if path.suffix == '.md' else \
              ['batcat', '--color=always', '--style=numbers', '--paging=never', '--', str(path)]
    result = run(command, check=False)
    STATE.mkdir(parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile(mode='w', dir=STATE, suffix='.preview') as file:
        file.write(result.stdout or result.stderr)
        file.flush()
        subprocess.run(['less', '-R', '--mouse', '--wheel-lines=1', file.name])


def pane_output(target, action, back=False):
    text = output_text(target)
    if action == 'export':
        result = run(['zenity', '--file-selection', '--save', '--confirm-overwrite',
                      '--title=Save agent output', '--filename=agent-output.txt'], check=False)
        if result.returncode == 0:
            Path(result.stdout.strip()).write_text(text)
        return
    STATE.mkdir(parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile(mode='w', prefix='agent-output-', suffix='.txt', dir=STATE, delete=False) as file:
        file.write(text)
        path = Path(file.name)
    if action == 'search':
        typed = ''
        while True:
            query = dialog('entry', 'Search this pane’s output', 'Search this pane’s output', '--ok-label=Search',
                           *(['--entry-text=' + typed] if typed else []), *(['--back'] if back else []))
            if query is None or query is BACK:
                path.unlink()
                return True if query is BACK else None
            matches = [(str(i), str(i + 1), line) for i, line in enumerate(text.splitlines())
                       if query.casefold() in line.casefold()]
            selected = choose(f'“{query}”', matches[:MATCHES_SHOWN], ('Line', 'Text'), back=True,
                              parents=['Search this pane’s output'],
                              facts=[f'Only the first {MATCHES_SHOWN} matches are shown.']
                              if len(matches) > MATCHES_SHOWN else ()) if matches else None
            if selected is not BACK:
                break
            typed = query
        if selected is None:
            if not matches:
                info('No matches in this pane’s output.')
            path.unlink()
            return
        open_file(path, int(selected) + 1)
    else:
        open_file(path)
