"""A stand-in for the agents' screens, for tests that run the relay in this process (decision:
the-relay-does-not-type-over-a-draft). Each pane shows its client's input box as the real client draws it (Claude:
"❯" rows between two borders; Codex: "›" rows on a band of its own background, no borders, as in the frames saved
from the real client, runtime/frames/; OpenCode: a "┃" band) and takes the guard's writes as that client would:
a long paste becomes a label, Claude's numbered by its own count of pastes, a short one is shown as typed, Enter
empties the box. A test can type a draft, open copy mode, start dictation or put another program in the pane.

The rules it draws by are the ones measured on the real clients (step 1 of v4.1.8): Claude labels three or more line
breaks; Codex more than 1,000 characters; OpenCode three or more lines or more than 150 characters."""
from __future__ import annotations

import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, '..', '..', 'payload', 'agents', 'lib'))
from wb_relay.guard import SGR, Frame  # noqa: E402

WIDTH, HEIGHT = 160, 40
BORDER = '─' * WIDTH
BAND = '\x1b[48;2;30;30;30m'          # Codex's input band, as its saved frames have it
SUGGESTION = 'Ask Codex to do anything'


class FakeScreen:
    def __init__(self, width=WIDTH, height=HEIGHT):
        self.width, self.height = width, height
        self.panes = {}
        self.writes = []        # (pane, what): never the text
        self.on_read = None     # a test's hook: called with (pane, count) before each reading, to change the screen

    def pane(self, pane):
        return self.panes.setdefault(pane, {'shown': '', 'chips': 0, 'instance': f'{100 + len(self.panes)}:1',
                                            'mode': False, 'dictation': False, 'command': '', 'reads': 0,
                                            'dim': False, 'above': [], 'cursor': True})

    # --- what changes the screen -----------------------------------------------------------------------------------------
    def wrote(self, pane, what, text=''):
        self.writes.append((pane, what))
        if what == 'enter':
            self.pane(pane)['shown'] = ''
        elif what == 'paste':
            self.paste(pane, text)

    def paste(self, pane, text, client=None):
        state = self.pane(pane)
        client = client or state.get('client') or 'claude'
        if client == 'claude' and text.count('\n') >= 3:
            state['chips'] += 1
            state['shown'] += f"[Pasted text #{state['chips']} +{text.count(chr(10))} lines]"
        elif client == 'codex' and len(text) > 1000:
            state['shown'] += f'[Pasted Content {len(text)} chars]'
        elif client == 'opencode' and (text.strip().count('\n') >= 2 or len(text.strip()) > 150):
            state['shown'] += f"[Pasted ~{text.strip().count(chr(10)) + 1} lines] "
        else:
            state['shown'] += text.replace('\t', {'claude': '    ', 'codex': ' ', 'opencode': '  '}[client])

    def type(self, pane, text):
        """The person types into the box."""
        self.pane(pane)['shown'] += text

    def restart(self, pane):
        """A new client process in the pane: a new instance, its count of pastes from 1 again."""
        state = self.pane(pane)
        state.update(shown='', chips=0, instance=str(int(state['instance'].split(':')[0]) + 1000) + ':1')

    # --- what the guard reads ------------------------------------------------------------------------------------------
    def read_frame(self, tmux, pane, client):
        state = self.pane(pane)
        state['client'] = client
        state['reads'] += 1
        if self.on_read:
            changed = self.on_read(pane, state['reads'])
            if changed == 'torn':
                return None
        command = state['command'] or client
        if client == 'opencode':
            rows, cx, cy = self.band(state['shown'])
        elif client == 'codex':   # its voice strip and its attached images stand in the band, above the box
            above = state['above'] + (['voice  ▁▂▃▂▁'] if state['dictation'] else [])
            rows, cx, cy = self.codex(state['shown'], state['dim'], above)
        else:
            rows, cx, cy = self.bordered('❯\xa0', state['shown'], state['dim'])
        if state['dictation'] and client != 'codex':
            rows[-1] = '  listening…'
        return Frame(tuple(rows), self.width, self.height, cx, cy, mode=state['mode'], command=command,
                     instance=state['instance'], cursor=state['cursor'], sure=state.get('sure', True))

    def wrapped(self, text, room):
        rows = []
        for line in text.split('\n'):
            while len(line) > room:
                rows.append(line[:room])
                line = line[room:]
            rows.append(line)
        return rows

    def bordered(self, mark, shown, dim):
        # Claude's box grows to half the pane's rows less five, then scrolls its first rows out, the mark with them, and
        # says how many in its top border (measured on the real client at five pane sizes).
        rows = self.wrapped(shown, self.width - 2)
        hidden = max(0, len(rows) - max(1, self.height // 2 - 5))
        rows = rows[hidden:]
        screen = [''] * self.height
        top = self.height - 3 - len(rows)
        screen[top - 1] = f'─── ↑ {hidden} more '.ljust(self.width, '─') if hidden else '─' * self.width
        for i, row in enumerate(rows):
            screen[top + i] = (mark if i == 0 and not hidden else '  ') + row
        if dim and not shown:   # a fresh client's placeholder, or (a string) the prompt Claude suggests after a turn
            screen[top] = mark + '\x1b[2m' + (dim if isinstance(dim, str) else 'Try "a made-up example"') + '\x1b[0m'
        screen[top + len(rows)] = '─' * self.width
        screen[top + len(rows) + 1] = '  ? for shortcuts'
        return screen, min(2 + len(rows[-1]), self.width - 1), top + len(rows) - 1   # tmux keeps the cursor in the pane

    def folded(self, shown, room):
        """A text as Codex lays it out: words on a row while they fit, and a blank row after a line that fills one."""
        rows = []
        for line in shown.split('\n'):
            row = None
            for word in line.split(' '):
                if row is None:
                    row = word
                elif len(row) + 1 + len(word) <= room:
                    row += ' ' + word
                else:
                    rows.append(row)
                    row = word
                while len(row) > room:
                    rows.append(row[:room])
                    row = row[room:]
            rows.append(row)
            if len(row) == room:
                rows.append('')
        return rows

    def codex(self, shown, dim, above=()):
        # Codex's box grows to the pane's rows less eleven (15 of 26, measured), then scrolls and marks its first row.
        rows = self.folded(shown, self.width - 3)
        room = max(1, self.height - 11)
        if len(rows) > room:
            rows = rows[-room:]
            rows[0] = rows[0][:self.width - 5].ljust(self.width - 4) + '\x1b[2m↑\x1b[0m'
        screen = [''] * self.height
        top = self.height - 3 - len(rows)

        def filled(mark, text):   # a row of the band: the text, then the background to the pane's edge
            plain = SGR.sub('', text)
            return mark + text.replace('\x1b[0m', '\x1b[0m' + BAND) + ' ' * max(0, self.width - 2 - len(plain))
        screen[top - 1] = BAND + ' ' * self.width
        if above:
            screen[top - 2 - len(above)] = BAND + ' ' * self.width
            for i, label in enumerate(above):
                screen[top - 1 - len(above) + i] = filled('  ', label)
        for i, row in enumerate(rows):
            if i == 0 and not shown:
                row = '\x1b[2m' + (dim if isinstance(dim, str) and dim else SUGGESTION) + '\x1b[0m'
            screen[top + i] = filled('\x1b[1m›\x1b[0m' + BAND + ' ' if i == 0 else '  ', row)
        screen[top + len(rows)] = ' ' * self.width
        screen[top + len(rows) + 1] = '\x1b[49m  a made-up model · ~/a-made-up-folder'
        screen[top + len(rows) + 2] = '  ← a made-up line'
        return screen, 2 + (len(rows[-1]) if shown else 0), top + len(rows) - 1

    def band(self, shown):
        rows = self.wrapped(shown.rstrip(' ') if shown.endswith('] ') else shown, self.width - 30)
        screen = [''] * self.height
        column, top = 10, self.height - 8 - len(rows)
        screen[top] = ' ' * column + '┃'
        placeholder = not shown
        for i, row in enumerate(rows):
            text = '\x1b[38;5;8mAsk anything…\x1b[38;5;15m' if placeholder else row
            screen[top + 1 + i] = ' ' * column + '┃  ' + text
        screen[top + 1 + len(rows)] = ' ' * column + '┃'
        screen[top + 2 + len(rows)] = ' ' * column + '┃  Build · a made-up model'
        screen[top + 3 + len(rows)] = ' ' * column + '╹▀▀▀▀'
        trail = 1 if shown.endswith('] ') else 0
        cx = column + 3 + (0 if placeholder else len(rows[-1]) + trail)
        return screen, cx, top + len(rows)

    def install(self, pair):
        """Give the relay these screens: its readings and its writes go here."""
        pair.read_frame = self.read_frame
        pair.typing_wrote = self.wrote
        # The quiet interval is a wait on the relay's clock, which most tests stop: none, unless a test sets it.
        pair.EMPTY_SECONDS = 0
        return self
