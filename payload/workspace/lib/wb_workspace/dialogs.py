"""The Workspace's dialogs: its own list and form dialog (listbox.py) in the palette's colours, zenity when that
cannot run, and the words they show."""
from __future__ import annotations

import contextlib
import html
import importlib.util
import json
import os
from pathlib import Path
import subprocess
import sys
import time

from .system import clean, HOME, LISTBOX, run, THEME


def _load_palette():
    try:
        spec = importlib.util.spec_from_file_location('workspace_palette', HOME / '.local/share/workspace/palette.py')
        module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(module)
        return module
    except (OSError, ImportError, AttributeError):
        return None


PALETTE = _load_palette()


def themed():
    """The environment for a zenity dialog in the Workspace look. GTK reads a user stylesheet from its config
    folder, so the dialogs get a folder of their own that borrows the real settings, fonts and dconf."""
    if not (THEME / 'gtk-4.0/gtk.css').is_file():
        return None
    config = Path(os.environ.get('XDG_CONFIG_HOME') or HOME / '.config')
    for name in ('dconf', 'glib-2.0', 'fontconfig'):
        link = THEME / name
        if not link.is_symlink() and (config / name).exists() and config != THEME:
            with contextlib.suppress(OSError):
                link.symlink_to(config / name)
    return dict(os.environ, XDG_CONFIG_HOME=str(THEME))


def markup(text):
    """Plain words for a dialog's text (Pango markup), every role word, mention of the human and time in its palette
    colour (wherever the word is, it is coloured)."""
    if PALETTE:
        return PALETTE.pango(clean(text))
    return html.escape(clean(text), quote=False)


def grey(text):
    """A side remark: grey, its role words and times still in their colours."""
    if PALETTE:
        return PALETTE.pango(clean(text), base=PALETTE.SIDE, bold=False)
    return '<span foreground="#9698a8">' + markup(text) + '</span>'


class Coloured(str):
    """A list cell coloured by its own rule: the str is its plain words (zenity and the tests see those), .markup its
    GTK markup, which choose() shows as it is."""

    def __new__(cls, words, markup_text):
        cell = super().__new__(cls, words)
        cell.markup = markup_text
        return cell


def last_used(moment):
    """The Workspaces list's "Last used" cell for a closed workspace: its age green under a
    day, coral from "1 day ago" on (dates too). An open one shows active_label() instead."""
    words = ago(moment)
    if not PALETTE:
        return words
    colour = PALETTE.AGE_TODAY if time.time() - moment < 86400 else PALETTE.AGE_OLDER
    return Coloured(words, f'<span foreground="{colour}">{html.escape(words, quote=False)}</span>')


def active_label(label):
    """'Active · Workspace 2' with "Active" in blue: the blue of Active and Working in the pane labels."""
    words = 'Active · ' + clean(label)
    if not PALETTE:
        return words
    return Coloured(words, f'<span foreground="{PALETTE.ACTIVE}">Active</span> · ' + html.escape(clean(label), quote=False))


def own_dialog(spec):
    """The Workspace's own list or form dialog (listbox.py). Returns (exit code, printed text), or None when it cannot
    run here (no GTK 4 for Python), so the caller falls back to zenity."""
    if not LISTBOX.is_file():
        return None
    try:
        result = subprocess.run([sys.executable, str(LISTBOX)], input=json.dumps(spec), text=True, capture_output=True,
                                env=themed(), check=False)
    except OSError:
        return None
    if result.returncode not in (0, 1):
        return None  # It could not start (exit 3): zenity shows the same thing without colour.
    return result.returncode, result.stdout.rstrip('\n')


def markup_lines(text):
    """Like markup(), but keeping the text's own lines (markup() turns a line break into a space, which had put the
    relay status box and the pairing summary on one line; found in Codex's inventory, 2026-12-12)."""
    return '\n'.join(markup(line) for line in str(text).split('\n'))


def dialog(kind, title, text='', *extra):
    """A message (info, error) or a typing box (entry), in the Workspace's own dialog so its buttons carry their
    colours like every other box; zenity when that cannot run."""
    options = dict(option[2:].split('=', 1) for option in extra if option.startswith('--') and '=' in option)
    if PALETTE and kind in ('info', 'error', 'entry') and set(options) <= {'entry-text', 'width'}:
        spec = {'title': '', 'window_title': title, 'text': markup_lines(text) if kind != 'entry' else '',
                'ok': 'OK', 'cancel': 'Cancel' if kind == 'entry' else None}
        if kind == 'entry':
            spec['fields'] = [{'label': markup(text), 'text': options.get('entry-text', '')}]
            spec['height'] = -1  # As tall as the box needs (a list's default left an empty block under it).
        if 'width' in options:
            spec['width'] = int(options['width'])
        found = own_dialog(spec)
        if found is not None:
            return found[1] if found[0] == 0 else None
    # Message dialogs read markup; an entry's prompt is shown as it is.
    shown = clean(text) if kind == 'entry' else markup_lines(text)
    result = run(['zenity', '--' + kind, '--title=' + title, '--text=' + shown, *extra], check=False, env=themed())
    return result.stdout.rstrip('\n') if result.returncode == 0 else None


PIN_OR_UNPIN = 'Pin or unpin'   # zenity's fixed button, which opens a second list (decision: workspaces-kept-and-pinned)


def choose(title, rows, columns=('Action',), extra=(), ok_label='Open', text='', width=850, list_max=None, pin=None):
    """A list to pick from; text (markup) goes above it. Short lists get a short dialog. The heading and every row show
    role words and times in their colours (the Workspace's own dialog); zenity, without colour, if that cannot run.
    list_max: the list's own height in pixels before it scrolls (the own dialog's default otherwise).
    pin (the Workspaces list only): {'pinned': row ids, 'eligible': row ids, 'select': a row id or None}. The own
    dialog then has one more button, Pin or Unpin by the chosen row, a star on each pinned row, and prints
    'pin:<row id>' or 'unpin:<row id>' for that button; zenity has the fixed button PIN_OR_UNPIN and the word Pinned."""
    # A list_max lets the window grow with it (zenity has no list height of its own: its window sets it).
    height = min(470 if not list_max else 185 + int(list_max), 150 + 33 * max(len(rows), 3) + (35 if text else 0))
    pinned = set(pin['pinned']) if pin else set()
    if PALETTE:
        buttons = [option.split('=', 1)[1] for option in extra if option.startswith('--extra-button=')]
        spec = {'title': PALETTE.pango(clean(title)), 'window_title': clean(title), 'text': text,
                'rows': [[clean(row[0])] + [value.markup if isinstance(value, Coloured) else PALETTE.pango(clean(value))
                                            for value in row[1:]] for row in rows],
                'ok': ok_label, 'extra': buttons, 'width': width, 'height': height}
        if list_max:
            spec['list_max'] = int(list_max)
        if pin:
            ids = [clean(row[0]) for row in rows]
            first = pin.get('select') if pin.get('select') in ids else (ids[0] if ids else None)
            spec['extra'] = buttons + ['Unpin' if first in pinned else 'Pin']
            spec['pin_action'] = {'extra': len(buttons), 'pinned': [i for i in ids if i in pinned],
                                  'eligible': [i for i in ids if i in set(pin['eligible'])], 'select': first}
        found = own_dialog(spec)
        if found is not None:
            return found[1] or None
    # Without words of its own, zenity says "Select items from the list below."; a one-pixel line says nothing.
    if pin and pin['eligible']:
        extra = (*extra, '--extra-button=' + PIN_OR_UNPIN)
    if list_max:
        height += 20                                  # zenity's frame is taller than the own dialog's
    args = ['zenity', '--list', '--title=' + title, f'--width={width}', f'--height={height}',
            '--text=' + (text or '<span size="1">\u200c</span>'), '--column=ID', *['--column=' + c for c in columns],
            '--hide-column=1', '--print-column=1', '--hide-header', '--ok-label=' + ok_label, *extra]
    for row in rows:
        values = [clean(value) for value in row]
        if clean(row[0]) in pinned and len(values) > 1:
            values[1] = 'Pinned · ' + values[1]       # zenity cannot draw the star: the word says it
        args.extend(values)
    result = run(args, check=False, env=themed())
    # Zenity also prints the label of a clicked extra button.
    return result.stdout.rstrip('\n') or None


def ask(text, yes='Yes', no='No', title='Workspace', width=640):
    """A question with two buttons, in the Workspace's own dialog (zenity's question when that cannot run). text is
    markup, its words already painted. True only for an explicit yes: exit code 0, whatever was printed (a yes prints
    nothing); No, Esc, the window's X or a dialog that could not be shown all answer no."""
    if PALETTE:
        found = own_dialog({'title': '', 'window_title': title, 'text': text, 'ok': yes, 'cancel': no, 'width': width})
        if found is not None:
            return found[0] == 0
    result = run(['zenity', '--question', '--title=' + title, '--text=' + text, '--ok-label=' + yes,
                  '--cancel-label=' + no, f'--width={width}'], check=False, env=themed())
    return result.returncode == 0


def info(text):
    dialog('info', 'Workspace', text)


def error(text):
    dialog('error', 'Workspace', text)


def pick_folder(title='Choose a workspace folder'):
    result = run(['zenity', '--file-selection', '--directory', '--title=' + title], check=False)
    return result.stdout.strip() if result.returncode == 0 else None


def ago(moment):
    """How long since a workspace was last open: '1 minute ago' … '23 hours ago',
    '1 day ago' … '7 days ago', then the date."""
    seconds = max(0, time.time() - moment)
    for size, unit, limit in ((60, 'minute', 60), (3600, 'hour', 24), (86400, 'day', 8)):
        count = max(1, int(seconds // size))
        if seconds < size * limit:
            return f"{count} {unit}{'s' if count != 1 else ''} ago"
    then = time.localtime(moment)
    return time.strftime('%-d %B' if then.tm_year == time.localtime().tm_year else '%-d %B %Y', then)
