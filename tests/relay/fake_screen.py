"""A stand-in for the agents' screens, for tests that run the relay in this process (decision:
the-relay-does-not-type-over-a-draft). Each pane shows its client's input box as the real client draws it (Claude:
"❯" rows between two borders; Codex: "›"; OpenCode: a "┃" band) and takes the guard's writes as that client would:
a long paste becomes a label, Claude's numbered by its own count of pastes, a short one is shown as typed, Enter
empties the box. A test can type a draft, open copy mode, start dictation or put another program in the pane.

The rules it draws by are the ones measured on the real clients (step 1 of v4.1.8): Claude labels three or more line
breaks; Codex more than 1,000 characters; OpenCode three or more lines or more than 150 characters."""
from __future__ import annotations

import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, '..', '..', 'payload', 'agents', 'lib'))
from wb_relay.guard import Frame  # noqa: E402

WIDTH, HEIGHT = 160, 40
BORDER = '─' * WIDTH


class FakeScreen:
    def __init__(self, width=WIDTH, height=HEIGHT):
        self.width, self.height = width, height
        self.panes = {}
        self.writes = []        # (pane, what): never the text
        self.on_read = None     # a test's hook: called with (pane, count) before each reading, to change the screen

    def pane(self, pane):
        return self.panes.setdefault(pane, {'shown': '', 'chips': 0, 'instance': f'{100 + len(self.panes)}:1',
                                            'mode': False, 'dictation': False, 'command': '', 'reads': 0,
                                            'dim': False})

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
        else:
            rows, cx, cy = self.bordered('❯\xa0' if client == 'claude' else '› ', state['shown'], state['dim'])
        if state['dictation']:
            rows[-1] = '  listening…'
        return Frame(tuple(rows), self.width, self.height, cx, cy, mode=state['mode'], command=command,
                     instance=state['instance'])

    def wrapped(self, text, room):
        rows = []
        for line in text.split('\n'):
            while len(line) > room:
                rows.append(line[:room])
                line = line[room:]
            rows.append(line)
        return rows

    def bordered(self, mark, shown, dim):
        rows = self.wrapped(shown, self.width - 2)[-(self.height - 5):]   # a box taller than the pane loses its top
        screen = [''] * self.height
        top = self.height - 3 - len(rows)
        screen[top - 1] = BORDER
        for i, row in enumerate(rows):
            screen[top + i] = (mark if i == 0 else '  ') + row
        if dim and not shown:   # a fresh client's placeholder, or (a string) the prompt Claude suggests after a turn
            screen[top] = mark + '\x1b[2m' + (dim if isinstance(dim, str) else 'Try "a made-up example"') + '\x1b[0m'
        screen[top + len(rows)] = BORDER
        screen[top + len(rows) + 1] = '  ? for shortcuts'
        return screen, min(2 + len(rows[-1]), self.width - 1), top + len(rows) - 1   # tmux keeps the cursor in the pane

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
