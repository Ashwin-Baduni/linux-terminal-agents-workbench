"""The memory rules block in ~/ai-memory/MEMORY.md, and the lock `ai-memory link` holds on that index.

The block is the installer's: one marked region near the start of the index, its body taken from the
manifest's source (templates/memory/managed-block.md). Everything outside the markers belongs to the person
and their agents; the merge never changes a byte there. A rollback of an index written to since puts back
only the block region, so notes and project lines added after the installation stay.

`ai-memory link` rewrites the same index under a flock on ~/.local/state/ai-memory/index.lock. An
installation or rollback that changes anything under ~/ai-memory takes that same lock first, then the
installer's own, and holds both from reading the index until the replacement is renamed into place. A link
waits meanwhile; the installer waits for a running link up to WORKBENCH_INDEX_LOCK_WAIT seconds (default 60),
then stops before changing any file (IndexBusy; an installation names the packages and agent CLIs it had
already installed).

decision: memory-rules-block; decision: installer-index-lock-order
"""
import contextlib
from dataclasses import dataclass
import fcntl
import os
from pathlib import PurePosixPath
import re
import time

ROOT = 'ai-memory'
INDEX = ROOT + '/MEMORY.md'         # the shared index, as a home path
STRATEGY = 'memory-rules-block'
BEGIN = '<!-- BEGIN LINUX TERMINAL AGENTS WORKBENCH: memory rules -->'
END = '<!-- END LINUX TERMINAL AGENTS WORKBENCH: memory rules -->'
MAX_BODY = 4608                     # bytes; the block loads into every agent session (decision: memory-rules-block;
                                    # tests/memory/starter/test_starter_content.py keeps BLOCK_BUDGET equal)
LOCK = PurePosixPath('.local/state/ai-memory/index.lock')      # the file payload/memory/bin/ai-memory locks
WAIT_VARIABLE = 'WORKBENCH_INDEX_LOCK_WAIT'
WAIT = 60.0
HEADING = re.compile(r'#{1,6}(?:[ \t]|$)')
FENCE = re.compile(r'\s*(?:```|~~~)')
REPAIR = 'repair it by hand (one BEGIN and one END marker line, in that order), then run the installer again'


class MarkerError(ValueError):
    """The index's markers are damaged, or the block text cannot go between them."""


class Conflict(ValueError):
    """The block is no longer what an installation wrote, so a rollback cannot put back its region alone."""


class IndexBusy(RuntimeError):
    """Another program held the memory index lock for longer than the installer waits. held: what happened, for
    a caller that had already done something before it asked for the lock to say so instead."""

    def __init__(self, held, outcome='so nothing was changed. Run this again when it has finished.'):
        super().__init__(f'{held}, {outcome}')
        self.held = held


def block(body):
    """The whole managed block for body, each marker on a line of its own. Refuses a body that holds a marker
    or is over MAX_BODY bytes."""
    if BEGIN in body or END in body:
        raise MarkerError('the memory rules text itself holds a block marker; remove it from the template.')
    size = len(body.encode())
    if size > MAX_BODY:
        raise MarkerError(f'the memory rules text is {size} bytes, over its {MAX_BODY}-byte budget; shorten the template.')
    text = body.rstrip('\n')
    return f'{BEGIN}\n{text}\n{END}\n'


def _lines(text):
    """(start, end, line) for each line, split at newlines only; end includes the newline."""
    start = 0
    while start < len(text):
        stop = text.find('\n', start)
        end = len(text) if stop < 0 else stop + 1
        yield start, end, text[start:end]
        start = end


def find_block(text):
    """(start, end) of the block, both marker lines included, or None when the text has no marker at all.
    Refuses (MarkerError) a marker that appears twice, alone, after its partner or inside a line of other text."""
    found = {BEGIN: [], END: []}
    for start, end, line in _lines(text):
        for marker, spans in found.items():
            if marker in line:
                if line.strip() != marker:
                    raise MarkerError(f'a memory rules marker shares its line with other text; {REPAIR}.')
                spans.append((start, end))
    begins, ends = found[BEGIN], found[END]
    if not begins and not ends:
        return None
    if len(begins) > 1 or len(ends) > 1:
        raise MarkerError(f'the memory rules block appears more than once; {REPAIR}.')
    if not begins or not ends:
        raise MarkerError(f'the memory rules block has only one of its two markers; {REPAIR}.')
    if ends[0][0] < begins[0][0]:
        raise MarkerError(f'the memory rules block ends before it begins; {REPAIR}.')
    return begins[0][0], ends[0][1]


def insertion_point(text):
    """Where a missing block goes: after a leading heading and the paragraph right under it (a code block there
    is left whole), or at the very top when the text does not start with a heading."""
    rows = list(_lines(text))
    first = next((i for i, row in enumerate(rows) if row[2].strip()), None)
    if first is None or not HEADING.match(rows[first][2]):
        return 0
    point, i = rows[first][1], first + 1
    while i < len(rows) and not rows[i][2].strip():
        i += 1
    # The paragraph ends at a blank line, a heading or an opening code fence: a blank line or a heading inside
    # the code would otherwise end it there, and the block would land inside the fence.
    while i < len(rows) and rows[i][2].strip() and not HEADING.match(rows[i][2]) and not FENCE.match(rows[i][2]):
        point, i = rows[i][1], i + 1
    return point


@dataclass
class Merged:
    text: str
    before: str | None          # the block region the text had; None when it had none
    after: str                  # the block region it has now
    inserted: tuple = ()        # (blank line before, blank line after) added around a new block

    def record(self):
        """What a rollback needs to put the region back (kept in the journal step)."""
        return {'before': self.before, 'after': self.after, 'inserted': list(self.inserted)}


def apply(existing, body):
    """existing (None: no file) with the block set to body: its region replaced when present, otherwise
    inserted near the start. Every byte outside the block stays; a second run returns the same text."""
    wanted = block(body)
    if not existing:
        return Merged(wanted, None, wanted, ('', ''))
    span = find_block(existing)
    if span:
        start, end = span
        old = existing[start:end]
        new = wanted if old.endswith('\n') else wanted[:-1]       # a block that ends the file keeps no newline
        return Merged(existing[:start] + new + existing[end:], old, new)
    point = insertion_point(existing)
    head, tail = existing[:point], existing[point:]
    before = '' if not head or head.endswith('\n\n') else '\n' if head.endswith('\n') else '\n\n'
    after = '' if not tail or tail.startswith('\n') else '\n'
    return Merged(head + before + wanted + after + tail, None, wanted, (before, after))


def merge(existing, body):
    """The merge strategy memory-rules-block: the text apply() returns."""
    return apply(existing, body).text


def created(text):
    """The record for the block a new index comes with (its whole text is written by the installation): a
    rollback of that index, written to since, takes the block out with the blank line after it and keeps the
    rest, so no line is left linking to the rule notes the rollback removes."""
    start, end = find_block(text)
    after = '\n' if text[end:].startswith('\n') and (start == 0 or text[:start].endswith('\n\n')) else ''
    return {'before': None, 'after': text[start:end], 'inserted': ['', after]}


def _installed_region(current, record):
    """(start, end) of the block in current, refusing (Conflict) when it is not the block the record wrote."""
    try:
        span = find_block(current)
    except MarkerError as error:
        raise Conflict(str(error)) from error
    if span is None:
        raise Conflict('the memory rules block is gone')
    if current[span[0]:span[1]].rstrip('\n') != record['after'].rstrip('\n'):
        raise Conflict('the memory rules block changed since it was installed')
    return span


def undo(current, record):
    """current with the block region an installation wrote put back as it was before (record: Merged.record());
    every other byte stays. Refuses (Conflict) when the block is no longer exactly as installed."""
    start, end = _installed_region(current, record)
    if record['before'] is not None:
        newline = '\n' if current[start:end].endswith('\n') else ''
        return current[:start] + record['before'].rstrip('\n') + newline + current[end:]
    before, after = record.get('inserted') or ('', '')
    if current[:start].endswith(before) and current[end:].startswith(after):
        return current[:start - len(before)] + current[end + len(after):]
    return current[:start] + current[end:]


def undone(current, record):
    """True when current already has the block region as it was before the installation (a rollback that
    stopped after putting it back)."""
    try:
        span = find_block(current)
    except MarkerError:
        return False
    if record['before'] is None:
        return span is None
    return span is not None and current[span[0]:span[1]].rstrip('\n') == record['before'].rstrip('\n')


LINK = re.compile(r'\]\(\s*<?([^)\s>]+)>?(?:\s+"[^"]*")?\s*\)')


def link_targets(index, text):
    """The home paths that the relative Markdown links in text reach, read from the folder of the note at index
    (a home path). Web, mail and absolute links, and links leaving the home, are not included."""
    folder, found = PurePosixPath(index).parent, set()
    for target in LINK.findall(text):
        target = target.split('#', 1)[0]
        if not target or ':' in target or target.startswith(('/', '~')):
            continue
        path = os.path.normpath(str(folder / target))
        if path != '..' and not path.startswith('../'):
            found.add(path)
    return found


def under_memory(path):
    return path == ROOT or str(path).startswith(ROOT + '/')


def touches_memory(paths):
    """True when any of these home paths is in the shared memory, which `ai-memory link` also writes."""
    return any(under_memory(path) for path in paths)


def journal_touches_memory(journal):
    return touches_memory(step['path'] for step in journal.get('steps', []) if step.get('type') == 'path')


def receipts(journals):
    """{path: the step that last wrote it}, from the completed installations among journals (oldest first).
    A rolled-back or failed installation is no receipt: its files went back to what they were before."""
    found = {}
    for _, journal in journals:
        if journal.get('status') != 'complete':
            continue
        for step in journal.get('steps', []):
            if step.get('type') == 'path' and step.get('after', {}).get('kind') == 'file':
                found[step['path']] = step
    return found


def lock_wait():
    try:
        return float(os.environ.get(WAIT_VARIABLE) or WAIT)
    except ValueError:
        return WAIT


@contextlib.contextmanager
def index_lock(home, log=None):
    """Hold the lock `ai-memory link` takes on the index: the same file and the same flock, in home (an
    fsops.Home). Waits for a running ai-memory command up to lock_wait() seconds, then refuses (IndexBusy).
    The lock file stays: removing a file others may be waiting on would let two of them in at once."""
    fd, leaf = home.locate(LOCK, create=True)
    try:
        handle = os.open(leaf, os.O_RDWR | os.O_CREAT | os.O_NOFOLLOW | os.O_CLOEXEC, 0o600, dir_fd=fd)
    finally:
        os.close(fd)
    try:
        wait = lock_wait()
        deadline, told = time.monotonic() + wait, False
        while True:
            try:
                fcntl.flock(handle, fcntl.LOCK_EX | fcntl.LOCK_NB)
                break
            except BlockingIOError:
                if time.monotonic() >= deadline:
                    raise IndexBusy(f'~/{LOCK} was still held by another program (an ai-memory command) after '
                                    f'{wait:g} seconds') from None
                if log and not told:
                    log('Waiting for an ai-memory command to finish with ~/ai-memory/MEMORY.md.')
                    told = True
                time.sleep(0.05)
        yield
    finally:
        os.close(handle)
