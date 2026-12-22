#!/usr/bin/env python3
"""The Workspace's list dialog: zenity's list, but its heading, its text and its ROWS read colour markup, so a role word
in a row is shown in its role colour (zenity 4.2 shows markup in a row as raw <span> tags).

Built from the same widget zenity uses (Adw.MessageDialog with a column view under the text), so the Workspace dialog
stylesheet (dialog-theme/gtk-4.0/gtk.css, picked up through XDG_CONFIG_HOME) styles it the same way, and it behaves the
same: the first row is chosen at the start, Enter or a double-click picks a row, Esc or closing cancels; buttons are
Cancel, the main one, then any extra ones (Back), each coloured by what it does (see Buttons below). Like zenity it
prints the chosen row's id (or the label of an extra button) and exits 0 for a row, 1 for Cancel or an extra button.

Input: one JSON object on stdin:
  {"title": markup, "text": markup, "rows": [[id, cell markup, ...], ...], "ok": "Choose", "cancel": "Cancel",
   "extra": ["Back"], "width": 520, "height": 300}
A form instead of a list (zenity --forms): "fields": [{"label": markup, "multiline": true, "text": ""}, ...] and
"separator"; it prints the values joined by the separator and exits 0 on the main button. A field with no label has
none; a multiline one is "height" pixels tall (120 by default).
"question": plain text above the fields, shown whole: read-only, wrapped by word and by character, its lines and
indentation kept and markup never read. The dialog is as tall as the question needs, up to three quarters of the
screen; only beyond that does the question scroll in a part of its own ("question_height" bounds that part instead).
The heading and the buttons stay in view, and the focus and the printed value stay with the fields (decision:
plain-and-true-views).
"read": markup to be read and nothing else (the relay's notes and questions; decision: notes-and-questions-are-read-whole),
in a part that is sized and scrolls like the question's: read-only, its lines kept and wrapped by word and by
character, so no long word widens the dialog. It takes the keyboard, so it scrolls by keys and its words can be
selected and copied.
A message (zenity --info, --error, --question): neither "rows" nor "fields"; the main button exits 0, Cancel 1.
"cancel": null leaves out the Cancel button (a message with only OK).
"list_max": the list's own height in pixels before it scrolls (560 by default).
"watch" (a form only; decision: the-question-banner): {"status": the relay's status file, "record": its questions
file, "relay": its id, "question": the number, "by": who asked, "asked": when}. The dialog rereads them every half
second. While it cannot be sure the question is open (a file unreadable, another relay's, not rewritten lately) it is
"checking": the main button is off. A status not rewritten lately counts as the relay stopped only when the process it
names ("writer": boot id, process id, start time) is confirmed dead. Once the question is no longer open, an untouched
form closes as Cancel; one with
words in it stays, says what happened, turns the main button off for good, keeps the words to select but not to edit,
and offers Close. Nothing is sent or copied by itself.
"opened" (a form only): nobody asked for this window, the relay opened it, so a stray key must do nothing. There is no
default button and no button takes the keyboard; the main one is pressed by a click or by Ctrl+Enter; Escape closes
it only while it is untouched. On a screen that cannot be reached it exits 3 (not shown), never 1 (cancelled).
"pin_action" (the Workspaces list only; decision: workspaces-kept-and-pinned): {"extra": the index in "extra" of the
button that reads Pin or Unpin by the chosen row, "pinned": [row ids], "eligible": [row ids], "select": a row id or
null}. The button follows the chosen row, by mouse and by keys, is switched off on a row that is not eligible, and
prints "pin:<row id>" or "unpin:<row id>" with exit 1; each pinned row shows the star pinned-star.svg (beside this file)
in a 16 x 16 slot in front of its first cell, the slot kept empty on the others. "select" is chosen and scrolled to at
the start. A spec without "pin_action" behaves and prints exactly as before.

Buttons: each gets the class tint-go / tint-yes / tint-hold / tint-plain from its label
(palette.button_kind: Open blue, New and OK green, Cancel amber, Back plain), a faint edge in the stylesheet, and rose
on hover. The window has the class "own", so the stylesheet can tell it from zenity's.
"""
import json
import os
import sys
import time
import warnings

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
try:
    import palette  # The one palette, beside this file: which colour each button's edge takes.
except ImportError:
    palette = None

warnings.filterwarnings('ignore', category=DeprecationWarning)  # Adw.MessageDialog: zenity 4.2 is built on it too.
try:
    import gi
    gi.require_version('Gtk', '4.0')
    gi.require_version('Adw', '1')
    gi.require_version('Gdk', '4.0')
    gi.require_version('Pango', '1.0')
    from gi.repository import Adw, Gdk, Gio, GLib, GObject, Gtk, Pango
except (ImportError, ValueError) as exc:  # No GTK 4 for Python: exit 3, and the caller shows zenity instead.
    print(f'listbox: {exc}', file=sys.stderr)
    sys.exit(3)


FRESH_SECONDS = 10.0   # a running relay rewrites its status several times a second
CHECKING = 'Checking whether the question is still open'
STOPPED = 'The relay has stopped.'
BOOT_ID = '/proc/sys/kernel/random/boot_id'


def read_object(path):
    try:
        with open(path) as file:
            found = json.load(file)
    except (OSError, ValueError):
        return None
    return found if isinstance(found, dict) else None


def outcome(watch):
    """What became of the watched question, from the relay's record when it says, else that it is no longer open."""
    record = read_object(watch.get('record')) or {}
    if record.get('relay') == watch.get('relay') and isinstance(record.get('questions'), list):
        for entry in record['questions']:
            if isinstance(entry, dict) and (entry.get('id'), entry.get('asked')) == (watch.get('question'),
                                                                                  watch.get('asked')):
                found = entry.get('outcome')
                if isinstance(found, str) and found != 'open':
                    return f"Q{watch.get('question')} was closed while this box was open: {found}."
    return f"Q{watch.get('question')} is no longer open."


def writer_dead(writer):
    """True only when the process that wrote the status is confirmed gone: another boot, no such process, one that has
    ended, or its id now another's. Words missing, a refused look or a failed read leave it unknown (False)."""
    try:
        boot, pid, start = str(writer['boot']), int(writer['pid']), int(writer['start'])
        with open(BOOT_ID) as file:
            booted = file.read().strip()
    except (KeyError, TypeError, ValueError, OSError):
        return False
    if not boot or not booted or pid <= 0:
        return False
    if boot != booted:
        return True
    try:
        with open(f'/proc/{pid}/stat') as file:
            fields = file.read().rsplit(')', 1)[1].split()
        return fields[0] in ('Z', 'X', 'x') or int(fields[19]) != start
    except (FileNotFoundError, ProcessLookupError):
        return True
    except (OSError, ValueError, IndexError):
        return False


def missing(path):
    try:
        os.stat(path)
    except FileNotFoundError:
        return True
    except (OSError, TypeError):
        return False
    return False


def watch_state(watch, now):
    """('open' | 'checking' | 'gone', the words for gone). Gone only on evidence: a status of this relay that no longer
    lists the question, or says the relay has stopped (its last word, however old), or one gone stale or missing whose
    writer is confirmed dead. Anything unsure is checking. The writer last named is kept in watch."""
    status = read_object(watch.get('status'))
    if status is None:
        dead = missing(watch.get('status')) and writer_dead(watch.get('writer'))
        return ('gone', STOPPED) if dead else ('checking', '')
    if status.get('relay_id') != watch.get('relay'):
        return 'checking', ''
    if status.get('mode') == 'stopped' or status.get('life') == 'stopped':
        return 'gone', STOPPED
    watch['writer'] = status.get('writer')   # a revived relay names itself; while revive writes, nobody is named
    try:
        age = now - os.stat(watch['status']).st_mtime
    except (OSError, KeyError):
        return 'checking', ''
    if age > FRESH_SECONDS and writer_dead(status.get('writer')):
        return 'gone', STOPPED
    asked = status.get('questions')
    if status.get('mode') == 'restored' or age > FRESH_SECONDS or not isinstance(asked, list) \
            or not all(isinstance(q, dict) and isinstance(q.get('id'), int) for q in asked):
        return 'checking', ''
    wanted = (watch.get('question'), watch.get('by'), watch.get('asked'))
    if any((q['id'], str(q.get('by') or 'orchestrator'), q.get('asked')) == wanted for q in asked):
        return 'open', ''
    return 'gone', outcome(watch)


def side_words(text):
    if palette:
        return palette.pango(text, base=palette.SIDE, bold=False)
    return GLib.markup_escape_text(text)


def field_words(widget):
    if isinstance(widget, Gtk.TextView):
        buffer = widget.get_buffer()
        return buffer.get_text(buffer.get_start_iter(), buffer.get_end_iter(), False)
    return widget.get_text()


def guard_keys(dialog, fields, composing):
    """The keys of a box that opened by itself (see the module notes)."""
    def pressed(_controller, key, _code, state):
        if key == Gdk.KEY_Escape:
            return bool(composing[0] or any(field_words(field) for field in fields))   # True: the key goes nowhere
        if key in (Gdk.KEY_Return, Gdk.KEY_KP_Enter) and state & Gdk.ModifierType.CONTROL_MASK:
            if not composing[0] and dialog.get_response_enabled('ok'):
                dialog.response('ok')
            return True
        return False

    keys = Gtk.EventControllerKey(propagation_phase=Gtk.PropagationPhase.CAPTURE)
    keys.connect('key-pressed', pressed)
    dialog.add_controller(keys)
    for button in buttons(dialog):
        button.set_focusable(False)


def watching(dialog, box, fields, composing, watch):
    """Follow the watched question while the form is open (see the module notes)."""
    note = Gtk.Label(xalign=0, wrap=True, use_markup=True, visible=False)
    box.append(note)
    seen = [None]

    def look():
        state, words = watch_state(watch, time.time())
        more = state != 'gone'
        if state == 'gone' and not field_words(fields[0]) and not composing[0]:
            report(state, words, closing=True)
            dialog.response('cancel')
            return GLib.SOURCE_REMOVE
        dialog.set_response_enabled('ok', state == 'open')
        if state == 'gone':
            dialog.set_response_label('cancel', 'Close')
            more = bool(composing[0])     # a word still being composed is let finish before the field is closed to it
            fields[0].set_editable(more)
        said = CHECKING if state == 'checking' else words + ' Your words were not sent.' if state == 'gone' else ''
        note.set_markup(side_words(said))
        note.set_visible(bool(said))
        report(state, said)
        return GLib.SOURCE_CONTINUE if more else GLib.SOURCE_REMOVE

    def report(state, said, closing=False):
        found = {'state': state, 'note': said, 'closing': closing,
                 'ok': not closing and dialog.get_response_enabled('ok'),
                 'cancel': dialog.get_response_label('cancel'), 'editable': fields[0].get_editable()}
        if found != seen[0] and os.environ.get('LISTBOX_REPORT'):   # for the tests
            print('watch: ' + json.dumps(found), file=sys.stderr, flush=True)
        seen[0] = found

    if look() == GLib.SOURCE_CONTINUE:
        GLib.timeout_add(500, look)


class Item(GObject.Object):
    def __init__(self, key, cells):
        super().__init__()
        self.key, self.cells = key, cells


def buttons(widget):
    """Every button inside a widget (the dialog's answer buttons live in its response area)."""
    child = widget.get_first_child()
    while child is not None:
        if isinstance(child, Gtk.Button):
            yield child
        yield from buttons(child)
        child = child.get_next_sibling()


def tint(dialog, labels):
    """Give each answer button its kind's class; returns {label: kind} for the ones found."""
    found = {}
    for button in buttons(dialog):
        label = button.get_label()
        if palette and label in labels:
            kind = palette.button_kind(label)
            button.add_css_class('tint-' + kind)
            found[label] = kind
    return found


def row_colours(view):
    """The text colour GTK computed for each drawn row's labels, as [(selected, '#rrggbb')]: what the stylesheet gives
    the plain words of a row (a role word keeps its own colour from its markup). For the tests (LISTBOX_REPORT)."""
    found = []

    def walk(widget, row, selected):
        row = row or widget.get_css_name() == 'row'
        selected = selected or bool(widget.get_state_flags() & Gtk.StateFlags.SELECTED)
        if row and isinstance(widget, Gtk.Label):
            colour = widget.get_color()
            found.append((selected, '#%02x%02x%02x' % tuple(round(part * 255) for part in
                                                            (colour.red, colour.green, colour.blue))))
        child = widget.get_first_child()
        while child is not None:
            walk(child, row, selected)
            child = child.get_next_sibling()
    walk(view, False, False)
    return found


def question_room(dialog, scroll, spec):
    """How tall the question's part may grow before it scrolls: what keeps the whole dialog within three quarters of
    the screen (of the lowest one, as the window's screen is not known yet)."""
    if spec.get('question_height'):
        return int(spec['question_height'])
    monitors = Gdk.Display.get_default().get_monitors()
    screen = min((monitors.get_item(n).get_geometry().height for n in range(monitors.get_n_items())), default=800)
    width = int(spec.get('width', 520))
    rest = dialog.measure(Gtk.Orientation.VERTICAL, width)[1] - scroll.measure(Gtk.Orientation.VERTICAL, -1)[1]
    return max(120, screen * 3 // 4 - rest)


# What the theme's padding and borders leave around the question, left and right together: the width its words wrap to
# before the dialog is on the screen.
QUESTION_SIDES = 58


def fit_question(scroll, asked, words, room, width, marked=False):
    """Make the question's part as tall as its words wrapped to this width, up to room. A text view does not know its
    wrapped height until it has a width, so left to itself the dialog stays a few lines tall under any question.
    marked: the words are markup (bold ones are wider, and can wrap a line earlier)."""
    layout = asked.create_pango_layout(words)
    if marked:
        layout.set_markup(words)
    layout.set_width(width * Pango.SCALE)
    layout.set_wrap(Pango.WrapMode.WORD_CHAR)
    margins = asked.get_top_margin() + asked.get_bottom_margin()
    tall = layout.get_pixel_size()[1] + margins + 2   # 2: the thin border
    # No scrollbar where all of it fits: an automatic one keeps room for itself, an empty band under a one-line
    # question. EXTERNAL still scrolls by wheel should the sum be a line short.
    scroll.set_policy(Gtk.PolicyType.NEVER, Gtk.PolicyType.EXTERNAL if tall <= room else Gtk.PolicyType.AUTOMATIC)
    scroll.set_min_content_height(min(room, tall))


def fit_again_when_shown(scroll, asked, words, room, marked=False):
    """The same once more with the width the words really got, at the first frame that has one."""
    def measure(*_args):
        width = asked.get_width()
        if width <= 0:
            return True   # not laid out yet: ask again at the next frame
        fit_question(scroll, asked, words, room, width, marked)
        return False
    asked.add_tick_callback(measure)


def question_report(dialog, asked, fields):
    """For the tests (LISTBOX_REPORT), when the dialog closes: the question's whole text, whether its part scrolls,
    whether a scroll bar stands beside it, whether its last line is in view now, where the focus is, and the window's
    height."""
    buffer = asked.get_buffer()
    scroll = asked.get_parent()
    adjustment = scroll.get_vadjustment() if scroll else None
    end = buffer.get_end_iter()
    last, seen = asked.get_iter_location(end), asked.get_visible_rect()
    return {'text': buffer.get_text(buffer.get_start_iter(), end, False),
            'scrolls': bool(adjustment and adjustment.get_upper() > adjustment.get_page_size() + 1),
            'bar': bool(scroll and scroll.get_vscrollbar().get_mapped() and not scroll.get_overlay_scrolling()),
            'last_line_in_view': seen.y <= last.y and last.y + last.height <= seen.y + seen.height + 1,
            'focus_on_answer': bool(fields) and fields[0].has_focus(), 'height': dialog.get_height(),
            'field_named': bool(fields) and Gtk.test_accessible_has_property(fields[0], Gtk.AccessibleProperty.LABEL)}


STAR = os.path.join(os.path.dirname(os.path.abspath(__file__)), 'pinned-star.svg')


def star_paintable():
    """The pinned star, one paintable shared by every row: a picture in its own colours (not a symbolic icon), so it
    keeps its gold on the chosen row and under the pointer. Drawn at 64 px and shown at 16, sharp at any scale. A star
    that cannot be loaded stops the dialog (exit 3): the caller then shows zenity, whose rows say Pinned in words,
    rather than a list that silently shows no pin."""
    gi.require_version('GdkPixbuf', '2.0')
    from gi.repository import GdkPixbuf
    return Gdk.Texture.new_for_pixbuf(GdkPixbuf.Pixbuf.new_from_file_at_size(STAR, 64, 64))


def drawn_rows(view):
    """For the tests (LISTBOX_REPORT): each row widget of the list, top to bottom, as [first label's text, starred,
    selected, y in the list's own coordinates]: GTK reuses row widgets while a list scrolls, so this is what is drawn,
    not what the store holds."""
    found = []

    def walk(widget, row):
        if widget.get_css_name() == 'row' and row is None:
            row = {'text': None, 'starred': False, 'selected': bool(widget.get_state_flags() & Gtk.StateFlags.SELECTED),
                   'y': widget.compute_point(view, Graphene.Point()).out_point.y if Graphene else 0}
            found.append(row)
        if row is not None:
            if isinstance(widget, Gtk.Image) and widget.get_paintable() is not None:
                row['starred'] = True
            if isinstance(widget, Gtk.Label) and row['text'] is None:
                row['text'] = widget.get_text()
        child = widget.get_first_child()
        while child is not None:
            walk(child, row)
            child = child.get_next_sibling()
    walk(view, None)
    return [[r['text'], r['starred'], r['selected'], round(r['y'])]
            for r in sorted(found, key=lambda r: r['y']) if r['text'] is not None]


try:
    gi.require_version('Graphene', '1.0')
    from gi.repository import Graphene
except (ImportError, ValueError):
    Graphene = None


def run(spec):
    outcome = {'code': 1, 'printed': ''}
    app = Adw.Application(application_id=None, flags=Gio.ApplicationFlags.NON_UNIQUE)

    def activate(app):
        Adw.StyleManager.get_default().set_color_scheme(Adw.ColorScheme.FORCE_DARK)
        dialog = Adw.MessageDialog(heading=spec.get('title', ''), heading_use_markup=True)
        dialog.set_application(app)
        dialog.add_css_class('own')
        dialog.set_title(spec.get('window_title') or 'Workspace')  # The window list's name: plain words.
        message = 'rows' not in spec and 'fields' not in spec
        reading = spec.get('read')
        shown = spec.get('question') or reading   # what stands in the part that grows and then scrolls
        dialog.set_default_size(int(spec.get('width', 440 if message else 520)),
                                -1 if shown else int(spec.get('height', -1 if message else 300)))
        rows = spec.get('rows', [])
        pin = spec.get('pin_action') if 'rows' in spec else None
        pinned = set(map(str, pin.get('pinned', []))) if pin is not None else set()
        eligible = set(map(str, pin.get('eligible', []))) if pin is not None else set()
        box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=12)
        # The words above the list or fields sit left, like zenity's (not centred like a message's body).
        if spec.get('text'):
            words = Gtk.Label(xalign=0, wrap=True, use_markup=True, wrap_mode=Pango.WrapMode.WORD_CHAR)
            words.set_markup(spec['text'])
            if message:
                words.add_css_class('message-words')  # The sentence itself, white (above a list: grey explanation).
            box.append(words)
        asked = scroll = None
        if shown:
            # The whole question an agent asked, or all there is to read, never cut: a label cannot scroll, so a long
            # one pushed the answer and the buttons off the screen or had to be cut (decision: plain-and-true-views).
            asked = Gtk.TextView(editable=False, cursor_visible=False, focusable=bool(reading),
                                 wrap_mode=Gtk.WrapMode.WORD_CHAR, top_margin=2, bottom_margin=2)
            asked.add_css_class('question')
            buffer = asked.get_buffer()
            if reading:
                buffer.insert_markup(buffer.get_start_iter(), str(reading), -1)
                buffer.place_cursor(buffer.get_start_iter())   # keys start at the top, not where the words ended
            else:
                buffer.set_text(str(shown))   # plain text: no markup is read
            # No overlay bar: where the question scrolls, its bar is drawn all the time and says there is more.
            scroll = Gtk.ScrolledWindow(child=asked, hscrollbar_policy=Gtk.PolicyType.NEVER,
                                        propagate_natural_height=True, overlay_scrolling=False)
            box.append(scroll)
        fields, selection, view = [], None, None
        composing = ['']   # what an input method is putting together: typing has begun though the field looks empty
        if 'fields' in spec:
            # A form: zenity --forms with typing boxes (a task, an answer), its heading and text in colour too.
            for field in spec['fields']:
                if field.get('label'):
                    name = Gtk.Label(xalign=0, use_markup=True)
                    name.set_markup(field['label'])
                    name.add_css_class('field-name')
                    box.append(name)
                if field.get('multiline'):
                    view_ = Gtk.TextView(wrap_mode=Gtk.WrapMode.WORD_CHAR, accepts_tab=False, top_margin=8,
                                         bottom_margin=8, left_margin=10, right_margin=10)
                    view_.get_buffer().set_text(field.get('text', ''))
                    view_.connect('preedit-changed', lambda _view, text: composing.__setitem__(0, text))
                    holder = Gtk.ScrolledWindow(child=view_, hscrollbar_policy=Gtk.PolicyType.NEVER,
                                                min_content_height=int(field.get('height', 120)))
                    box.append(holder)
                    fields.append(view_)
                else:
                    entry = Gtk.Entry(text=field.get('text', ''), activates_default=True)
                    box.append(entry)
                    fields.append(entry)
                if field.get('name'):   # not shown: what a screen reader calls a field that has no label over it
                    fields[-1].update_property([Gtk.AccessibleProperty.LABEL], [field['name']])
        elif message:
            pass  # Only the words and the buttons.
        else:
            store = Gio.ListStore(item_type=Item)
            for row in rows:
                store.append(Item(str(row[0]), [str(cell) for cell in row[1:]]))
            selection = Gtk.SingleSelection(model=store, autoselect=True)
            view = Gtk.ColumnView(model=selection, show_column_separators=False, show_row_separators=False,
                                  single_click_activate=False, reorderable=False)
            columns = max((len(row) - 1 for row in rows), default=1)
            star = star_paintable() if pin is not None else None
            for index in range(columns):
                factory = Gtk.SignalListItemFactory()

                def setup(_factory, item, index=index):
                    label = Gtk.Label(xalign=0, use_markup=True, ellipsize=3)  # 3: end, like a long zenity row.
                    if pin is not None and index == 0:
                        # A 16 x 16 slot in front of the first cell, kept empty on an unpinned row so names line up.
                        slot = Gtk.Image(pixel_size=16, valign=Gtk.Align.CENTER)
                        slot.set_size_request(16, 16)
                        holder = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
                        label.set_hexpand(True)
                        holder.append(slot)
                        holder.append(label)
                        item.set_child(holder)
                    else:
                        item.set_child(label)

                def bind(_factory, item, index=index):
                    cells = item.get_item().cells
                    child = item.get_child()
                    if pin is not None and index == 0:
                        # Both states on every bind: GTK reuses a row's widgets for another row while the list scrolls.
                        slot, child = child.get_first_child(), child.get_last_child()
                        starred = item.get_item().key in pinned
                        slot.set_from_paintable(star if starred else None)
                        slot.update_property([Gtk.AccessibleProperty.DESCRIPTION], ['Pinned' if starred else ''])
                    child.set_markup(cells[index] if index < len(cells) else '')
                factory.connect('setup', setup)
                factory.connect('bind', bind)
                column = Gtk.ColumnViewColumn(title='', factory=factory)
                column.set_expand(index == columns - 1)
                view.append_column(column)
            # As tall as its rows, up to a screenful; longer lists scroll (photographs, 2026-12-12: a fixed height cut
            # off the last row of one list and left an empty block under another).
            # Every row is 33 px in the dialog theme (7 px padding twice and a bold line, measured on the photographs);
            # GTK's own estimate for rows it has not drawn yet came out one row short.
            tall = min(33 * max(len(rows), 1) + 6, int(spec.get('list_max', 560)))
            scroller = Gtk.ScrolledWindow(vexpand=True, hexpand=True, child=view, hscrollbar_policy=Gtk.PolicyType.NEVER,
                                          min_content_height=tall, max_content_height=tall)
            box.append(scroller)
        dialog.set_extra_child(box)
        cancel = spec.get('cancel', 'Cancel')
        if cancel is not None:
            dialog.add_response('cancel', cancel)
        dialog.add_response('ok', spec.get('ok', 'OK'))
        for number, label in enumerate(spec.get('extra', [])):
            dialog.add_response(f'extra{number}', label)
        opened = bool(spec.get('opened') and fields)
        if not opened:
            dialog.set_default_response('ok')
        dialog.set_close_response('cancel' if cancel is not None else 'ok')
        labels = [label for label in [cancel, spec.get('ok', 'OK'), *spec.get('extra', [])] if label is not None]
        tinted = tint(dialog, labels)
        if os.environ.get('LISTBOX_REPORT'):  # For the tests: which class each button got.
            print('buttons: ' + json.dumps({label: tinted.get(label, '-') for label in labels}), file=sys.stderr, flush=True)
        pin_response = f'extra{int(pin["extra"])}' if pin is not None and selection is not None else None

        def pin_report():
            """For the tests: the button's words, whether it can be clicked, and its colour class as drawn now."""
            label = dialog.get_response_label(pin_response)
            classes = next((sorted(c for c in b.get_css_classes() if c.startswith('tint-'))
                            for b in buttons(dialog) if b.get_label() == label), None)
            return {'label': label, 'enabled': dialog.get_response_enabled(pin_response), 'classes': classes}

        def follow(*_args):
            # The one button follows the chosen row: its words changed in place (the response, and so its colour
            # class, is registered once), switched off where nothing can be pinned.
            chosen = selection.get_selected_item()
            dialog.set_response_label(pin_response, 'Unpin' if chosen is not None and chosen.key in pinned else 'Pin')
            dialog.set_response_enabled(pin_response, chosen is not None and chosen.key in eligible)
            if os.environ.get('LISTBOX_REPORT'):
                print('pin: ' + json.dumps(pin_report()), file=sys.stderr, flush=True)

        start_at = None
        if pin_response is not None:
            start_at = next((n for n, row in enumerate(rows) if str(row[0]) == str(pin.get('select'))), None)
            if start_at is not None:
                selection.set_selected(start_at)
            selection.connect('notify::selected', follow)
            follow()

        def finish(response):
            if os.environ.get('LISTBOX_REPORT') and asked is not None:  # For the tests: what of the question was shown.
                print('question: ' + json.dumps(question_report(dialog, asked, fields)), file=sys.stderr, flush=True)
            if os.environ.get('LISTBOX_REPORT') and pin_response is not None:  # For the tests: the stars as drawn.
                print('stars: ' + json.dumps(drawn_rows(view)), file=sys.stderr, flush=True)
            if pin_response is not None and response == pin_response:
                chosen = selection.get_selected_item()
                if chosen is None or chosen.key not in eligible:
                    return
                # Made at click time from the chosen row and the pin state the dialog was given.
                outcome.update(code=1, printed=('unpin:' if chosen.key in pinned else 'pin:') + chosen.key)
                app.quit()
                return
            if response == 'ok' and fields:
                values = [field_words(widget) for widget in fields]
                outcome.update(code=0, printed=spec.get('separator', '|').join(values), always=True)
            elif response == 'ok' and message:
                outcome.update(code=0)
            elif response == 'ok':
                chosen = selection.get_selected_item()
                if chosen is None:
                    return
                outcome.update(code=0, printed=chosen.key)
            elif response.startswith('extra'):
                outcome.update(code=1, printed=spec['extra'][int(response[5:])])
            app.quit()

        if scroll is not None:
            room = question_room(dialog, scroll, spec)
            scroll.set_max_content_height(room)
            # Before the window is shown: it is placed by the size it has then, and one that grows afterwards may
            # hang off the bottom of the screen.
            fit_question(scroll, asked, str(shown), room, int(spec.get('width', 520)) - QUESTION_SIDES, bool(reading))
        dialog.connect('response', lambda _d, response: finish(response))
        if view is not None:
            view.connect('activate', lambda _v, position: (selection.set_selected(position), dialog.response('ok')))
        dialog.present()
        if scroll is not None:
            fit_again_when_shown(scroll, asked, str(shown), room, bool(reading))
        if opened:
            guard_keys(dialog, fields, composing)
        if spec.get('watch') and fields:
            watching(dialog, box, fields, composing, spec['watch'])
        if fields or view is not None:
            (fields[0] if fields else view).grab_focus()
        elif reading:
            asked.grab_focus()
        if start_at is not None:   # The row chosen again after a pin changed: in view, and where the arrow keys start.
            view.scroll_to(start_at, None, Gtk.ListScrollFlags.FOCUS | Gtk.ListScrollFlags.SELECT, None)
        if os.environ.get('LISTBOX_REPORT') and view is not None:  # For the tests: each drawn row's text colour.
            tries = iter(range(40))

            def report():
                colours = row_colours(view)
                if any(selected for selected, _ in colours) or next(tries, None) is None:
                    print('rows: ' + json.dumps(colours), file=sys.stderr, flush=True)
                    if pin_response is not None and Graphene:   # where the list is drawn, for clicks on its rows
                        point = view.compute_point(dialog, Graphene.Point())
                        print('list_at: ' + json.dumps([round(point.out_point.x), round(point.out_point.y)]),
                              file=sys.stderr, flush=True)
                    return GLib.SOURCE_REMOVE
                return GLib.SOURCE_CONTINUE  # The rows are drawn a frame or two after the window maps.
            GLib.timeout_add(50, report)

    def start(app):
        # A failure while building the window would otherwise end as exit 1, which callers read as Cancel; exit 3
        # instead, so the caller shows zenity and an answer is not lost to a dialog that never appeared.
        try:
            activate(app)
        except Exception as exc:  # noqa: BLE001
            print(f'listbox: {type(exc).__name__}: {exc}', file=sys.stderr)
            outcome.update(code=3, printed='', always=False)
            app.quit()

    app.connect('activate', start)
    app.run([sys.argv[0]])
    return outcome


def main():
    spec = json.load(sys.stdin)
    if not (os.environ.get('DISPLAY') or os.environ.get('WAYLAND_DISPLAY')) or not Gtk.init_check():
        # Only a screen named in the environment: with none, GTK quietly falls back to the desktop's own Wayland socket,
        # and on 2026-12-12 sixteen dialogs from a test run without a display opened on the real screen and waited
        # there. Exit 3 at once instead; the caller then uses zenity (or a test's stand-in).
        print('listbox: no display named', file=sys.stderr)
        sys.exit(3)
    if Gdk.Display.get_default() is None:
        # A screen named that cannot be reached (init_check() can still say yes): zenity could not show anything there
        # either, so nothing is shown and nothing is collected, as Cancel. A box that opens by itself says instead that
        # it was not shown (3): "Cancel" would mean the person had closed it. A failure while building the window on a
        # screen that answers exits 3 too (start() in run()), so the caller falls back to zenity.
        print('listbox: the display named cannot be reached', file=sys.stderr)
        sys.exit(3 if spec.get('opened') else 1)
    try:
        outcome = run(spec)
    except Exception as exc:  # noqa: BLE001 - any failure: exit 3, and the caller shows zenity instead.
        print(f'listbox: {type(exc).__name__}: {exc}', file=sys.stderr)
        sys.exit(3)
    if outcome['printed'] or outcome.get('always'):
        print(outcome['printed'])
    sys.exit(outcome['code'])


if __name__ == '__main__':
    main()
