"""The Workspace's right-click menu (redesigned 2026-12-09).

The rule: a short first list whose rows say at once where they lead;
every next step narrows down and decides ONE thing; you always know where you are and can go Back; choices already
made drop out; nothing is cut off.

How it works: `workspace-control menu PANE CTX PATH` shows the menu at PATH ('.' is the first list); CTX is
"client,x,y", the client and the screen position of the right-click. Only the first list is a tmux menu at the
pointer (display-menu -O -M, started without waiting: one from outside tmux blocks until it closes); every step after
it is a dialog in the middle of the screen, all in one process (submenus beside the list
moved with the layout and vanished when the mouse moved). PATH holds the choices so far (pane ids, roles, agent
kinds; safe tokens only); `workspace-control menu-do PANE CTX PATH` runs an action.
"""
import importlib.util
import json
import contextlib
import fcntl
import os
from pathlib import Path
import re
import shlex
import subprocess
import tempfile
import textwrap
import time

HOME = Path.home()
PAIR_BIN = Path(os.environ.get('WORKSPACE_AGENT_PAIR', HOME / '.local/bin/agent-pair'))
# Only for four-agent relays started by agent-chain before it was merged into agent-pair (folders under chains/).
CHAIN_BIN = Path(os.environ.get('WORKSPACE_AGENT_CHAIN', HOME / '.local/bin/agent-chain'))
# The program the first list's rows run (a test points it at a copy).
CONTROL_BIN = Path(os.environ.get('WORKSPACE_CONTROL', HOME / '.local/bin/workspace-control'))
BUDGET_BIN = HOME / '.local/bin/agent-budget'
PAIR_STATE = Path(os.environ.get('AGENT_PAIR_STATE', HOME / '.local/state/agent-pair'))
SHELLS = {'bash', 'sh', 'zsh', 'fish', 'dash'}
VIEWERS = {'Directory', 'Preview', 'Logs', 'Changes', 'History', 'GPU'}
EFFORTS = ('low', 'medium', 'high', 'xhigh', 'max')
MORE = ''  # No mark on rows that lead on (a half-arrow '›' read as clutter).
SAFE = re.compile(r'[A-Za-z0-9%@~._:/+,-]*')


# The Workspace palette, as on the pane labels and the relay strip (a colour means one thing
# everywhere and is reused in every terminal-like view): who wrote it in its role's colour, a time in blue, the words
# to read in pure white; grey only for side remarks. The colours, and the roles' names from the role catalogue it
# reads, come from palette.py beside this file. Without it the menu shows its words plain: it keeps no copy of the
# colours (decision: role-catalogue).
def _load_palette():
    try:
        spec = importlib.util.spec_from_file_location('menu_palette', Path(__file__).with_name('palette.py'))
        module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(module)
        return module
    except (OSError, ImportError, AttributeError):
        return None


PALETTE = _load_palette()
if PALETTE:
    ROLE_COLOURS = {**PALETTE.ROLES, 'relay': PALETTE.TEXT}
    TIME_COLOUR, TEXT_COLOUR, SIDE_COLOUR = PALETTE.TIME, PALETTE.READ, PALETTE.SIDE
    PROBLEM_COLOUR = PALETTE.PROBLEM
else:
    ROLE_COLOURS, TIME_COLOUR, TEXT_COLOUR, SIDE_COLOUR, PROBLEM_COLOUR = {}, None, None, None, None


def role_name(role):
    """How a label names a role: its name in the role catalogue; without the palette, the id with a capital."""
    found = PALETTE.role(role) if PALETTE else None
    return found.name if found else str(role).capitalize()


# One relay, two routes: a pair, or four agents. The lead is the
# Orchestrator in both; the roles go top of the hierarchy first.
PAIR_ROLES = tuple((role, role_name(role)) for role in ('orchestrator', 'coder'))
THREE_ROLES = tuple((role, role_name(role)) for role in ('orchestrator', 'researcher', 'coder'))
FOUR_ROLES = tuple((role, role_name(role)) for role in ('orchestrator', 'researcher', 'auditor', 'coder'))
# The shapes a person can start, in the relay's order (wb_relay.protocol.topology.STARTABLE; the Workspace cannot import
# the relay, and tests/workspace/test_menu.py keeps the two equal; decision: relay-of-three).
SHAPES = {'pair': (PAIR_ROLES, 'Pair'), 'three': (THREE_ROLES, 'Three agents'), 'four': (FOUR_ROLES, 'Four agents')}
COUNT_WORDS = {'pair': 'both', 'three': 'all three', 'four': 'all four'}
# Pair four agents: False dims the row (it stayed dimmed until agent-pair ran four-agent relays).
FOUR_AGENTS_ON = True  # Switched on 2026-12-10 after every gate and live run passed.
DIRECTIONS = ('left', 'right', 'up', 'down')


class Row:
    def __init__(self, label, go=None, do=None, dim=False):
        self.label, self.go, self.do, self.dim = label, go, do, dim or (go is None and do is None)

    def __repr__(self):
        return f'Row({self.label!r}, go={self.go!r}, do={self.do!r}, dim={self.dim})'


SEP = None


class Menu:
    """A step: its title, rows and Back; info is a line about the step that is not a choice (a relay's release)."""

    def __init__(self, title, rows, back=None, info=None):
        self.title, self.rows, self.back, self.info = title, list(rows), back, info

    def all_rows(self):
        """The rows as drawn: Back (below a line) on every menu but the first."""
        return self.rows + ([SEP, Row('Back', go=self.back)] if self.back is not None else [])


def more(label):
    return label + MORE


def parent(path):
    return '.' if '/' not in path else path.rsplit('/', 1)[0]


def agent_title(agent):
    return {'claude': 'Claude', 'codex': 'Codex'}.get(agent, agent.title())


def agent_label(a):
    return f'{a["name"]} · {agent_title(a["agent"])}'


# --- the menus (pure: facts in, Menu out; unit-tested in tests/test_menu.py) -----------------------------------------
def build(path, facts):
    path = path or '.'
    head, _, rest = path.partition('/')
    if path == '.':
        return master(facts)
    builder = {'agents': agents_menu, 'pairing': pairing_menu, 'relay': relay_menu, 'power': power_menu,
               'split': split_menu, 'view': view_menu, 'output': output_menu, 'files': files_menu,
               'resources': resources_menu, 'workspace': workspace_menu, 'close': close_menu,
               'others': others_menu}.get(head)
    if builder is None:
        raise ValueError('Unknown menu: ' + path)
    return builder(path, rest, facts)


def pc_row(facts):
    """The PC row, always in the same place, saying what a click does now."""
    power = facts['power']
    if power.get('due'):
        return Row('Cancel PC shutdown (' + time.strftime('%H:%M', time.localtime(power['due'])) + ')', do='power/off')
    if power.get('on'):
        return Row('Keep PC on when relays finish', do='power/off')
    return Row('Shut down the PC when relays finish', do='power/on')


def resumable(status):
    """Whether Resume has something to do: the relay says so in its status; a status written before it did says it by
    its mode (paused, or waiting for the human)."""
    return bool(status.get('resumable', status.get('mode') in ('paused', 'waiting')))


def retry_rows(status):
    """Try again, beside Pause, while a turn that stopped on an error waits for it (its members in the label); Resume
    already does it in a paused relay. The same control as Resume (decision: relay-comes-back-v4-0-9)."""
    members = status.get('retry') or []
    if not members or resumable(status) or status.get('mode') == 'stopped':
        return []
    return [Row('Try again: ' + ', '.join(members), do='relay/resume')]


def relay_master(facts):
    """Right-click on a relay strip: only relay things, all in this one list: a question or
    notes for you when there are some (with how many), Pause or Resume, Position, Relay log, Conversation, the PC row
    in the same place in every state, and Unpair or End. No Open, Paste, Copy everything, Status or other groups."""
    relay = facts['relay']
    status = relay.get('status') or {}
    mode = status.get('mode', 'running')
    rows = []
    if mode != 'stopped':
        rows += question_rows(status, 'master')
    rows += record_rows(relay)
    if relay.get('notes'):
        count = relay.get('notes_count') or 0
        rows.append(Row(f'Notes for you ({count})' if count else 'Notes for you', do='relay/read/notes'))
    if rows:
        rows.append(SEP)
    if resumable(status):
        rows.append(Row('Resume relay', do='relay/resume'))
    elif mode in ('running', 'waiting'):
        rows.append(Row('Pause relay', do='relay/pause'))
    rows += retry_rows(status)
    # A stopped strip read through its record link (decision: rules-revision-4) only reads: it is never moved.
    rows += [] if relay.get('record_only') else [Row('Position', go='relay/strip')]
    rows += [Row('Relay log', do='relay/read/log'), Row('Conversation', do='relay/read/conversation'), SEP,
             pc_row(facts), SEP]
    if mode == 'stopped':
        rows.append(Row('Close relay strip', do='relay/close-strip'))
    elif relay.get('joined'):
        rows.append(Row('Unpair relay', do='relay/end'))  # The agents keep running as plain chats: no confirm.
    else:
        rows.append(Row('End relay', go='relay/end'))  # Stops the agents: asks first.
    return Menu(relay_label(relay), rows)


def others_menu(path, rest, facts):
    """Everything a relay strip's first list leaves out, as a dialog step."""
    return Menu('Others', [Row('Agents', go='agents'), Row('Pairing agents', go='pairing'), Row('Split', go='split'),
                           Row('Window view', go='view'), Row('Output', go='output'), Row('Files', go='files'),
                           Row('Resources', go='resources'), Row('Workspace', go='workspace')], back='.')


def master(facts):
    kind = facts['kind']
    if kind == 'relay' and facts.get('relay'):
        return relay_master(facts)
    opening = facts.get('open') or ''
    rows = [Row('Open ' + opening if opening else 'Open', do='open' if opening else None),
            Row('Paste', do='paste', dim=kind in ('directory', 'viewer', 'relay')),
            Row('Copy everything', do='copy-all'),
            SEP,
            Row(more('Agents'), go='agents'),
            Row(more('Pairing agents'), go='pairing'),
            Row(more('Split'), go='split'),
            Row(more('Window view'), go='view'),
            Row(more('Output'), go='output'),
            Row(more('Files'), go='files'),
            Row(more('Resources'), go='resources'),
            Row(more('Workspace'), go='workspace'),
            SEP]
    if facts['power'].get('due'):
        rows.append(Row('Cancel PC shutdown', do='power/off'))
    rows.append(Row('Close pane', go='close'))
    return Menu(facts['name'], rows)


def agents_menu(path, rest, facts):
    parts = rest.split('/') if rest else []
    if not parts:
        this = facts['kind'] == 'agent'
        return Menu('Agents', [Row(more('New conversation'), go='agents/new'),
                               Row(more('Resume latest'), go='agents/latest'),
                               Row(more('Choose conversation'), go='agents/choose'),
                               Row(more('Go to agent'), go='agents/goto' if facts['all_agents'] else None),
                               Row(more('This agent'), go='agents/this' if this else None)], back='.')
    what = parts[0]
    if what == 'new':
        # Claude or Codex only: no model or effort step ("/model" does that in the agent).
        return Menu('New conversation', [Row('Claude', do='start/claude/default/default'),
                                         Row('Codex', do='start/codex/default/default')], back='agents')
    if what in ('latest', 'choose'):
        mode = 'continue' if what == 'latest' else 'resume'
        return Menu('Resume latest' if what == 'latest' else 'Choose conversation',
                    [Row('Claude', do=f'{mode}/claude'), Row('Codex', do=f'{mode}/codex')], back='agents')
    if what == 'goto':
        rows = [Row(agent_label(a) + (f' · {a["window_name"]}' if a['window'] != facts['window'] else '')
                    + (' · working' if a.get('busy') else ''), do='goto/' + a['pane'])
                for a in facts['all_agents']]
        return Menu('Go to agent', rows, back='agents')
    if what == 'this':
        name = facts['name']
        if len(parts) == 1:
            return Menu(name, [Row(more('Interrupt turn'), go='agents/this/interrupt' if facts.get('busy') else None),
                               Row(more('Quit to shell'), go='agents/this/quit'),
                               Row('Rename', do='rename')], back='agents')
        if parts[1] == 'interrupt':
            return Menu(f'Interrupt {name}?', [Row('Interrupt', do='interrupt')], back='agents/this')
        if parts[1] == 'quit':
            return Menu(f'Quit {name} to a shell?', [Row('Quit to shell', do='quit-agent')], back='agents/this')
    raise ValueError('Unknown menu: ' + path)


def relay_label(relay):
    """'Relay 2': every relay, a pair or four agents, by its number (no number known: 'Relay')."""
    return f'Relay {relay.get("number") or ""}'.strip()


def pairing_menu(path, rest, facts):
    parts = rest.split('/') if rest else []
    if not parts:
        rows = []
        relay = facts.get('relay')
        if relay:
            rows += [Row(more(relay_label(relay) + ' controls'), go='relay'), SEP]
        rows += [Row(more('Pair two agents'), go='pairing/pair'),
                 Row(more('Pair three agents'), go='pairing/three'),
                 Row(more('Pair four agents'), go='pairing/four') if FOUR_AGENTS_ON else
                 Row('Pair four agents (being merged)'),
                 Row('New pair window', do='new-pair-window'),
                 SEP,
                 Row(more('When all relays finish'), go='power')]
        return Menu('Pairing agents', rows, back='.')
    if parts[0] in SHAPES:
        return role_menu(parts[0], parts[1:], facts)
    raise ValueError('Unknown menu: ' + path)


def complete(token):
    return token.startswith('%') or (token.startswith('n~') and len(token.split('~')) == 4)


def token_label(token, facts):
    if token.startswith('%'):
        found = next((a for a in facts['free'] if a['pane'] == token), None)
        return agent_label(found) if found else token
    parts = token.split('~')
    return 'new ' + agent_title(parts[1]) if len(parts) > 1 else 'new agent'


def role_menu(kind, tokens, facts):
    """One role at a time: Orchestrator, then Coder (a pair); Orchestrator, Researcher, Auditor, Coder (four agents).
    Agents already chosen drop out; with four, the last role is not asked when one agent is left."""
    roles, name = SHAPES[kind]
    base = f'pairing/{kind}'
    here = '/'.join([base, *tokens])
    back = parent(here) if tokens else 'pairing'
    chosen = [t for t in tokens if complete(t)]
    partial = tokens[-1] if tokens and not complete(tokens[-1]) else None
    role_key, role_title = roles[len(chosen)]
    if partial:  # A new agent for this role: Claude or Codex, nothing else (/model does the rest).
        prefix = '/'.join([base, *tokens[:-1]])
        rows = []
        for agent in ('claude', 'codex'):
            token = f'n~{agent}~default~default'
            rows.append(next_step(kind, roles, chosen + [token], prefix + '/' + token, facts, agent_title(agent)))
        return Menu(f'{name} · New {role_title.lower()}', rows, back=prefix)
    taken = {t for t in chosen if t.startswith('%')}
    candidates = [a for a in facts['free'] if a['pane'] not in taken]
    rows = [next_step(kind, roles, chosen + [a['pane']], here + '/' + a['pane'], facts, agent_label(a))
            for a in candidates]
    left = len(roles) - len(chosen)
    if kind == 'pair':
        rows.append(Row(more('New agent'), go=here + '/n'))
    elif len(candidates) < left:
        needed = {'three': 'three', 'four': 'four'}[kind]
        rows = [Row(f'{len(facts["free"])} free agents; {needed} are needed'), Row(more('Start an agent'), go='agents/new')]
    return Menu(f'{name} · {role_title}', rows, back=back)


def next_step(kind, roles, chosen, path, facts, label):
    """The row for choosing this: the next role's menu, or the final action when every role has an agent."""
    if kind in ('three', 'four') and len(chosen) == len(roles) - 1:
        rest = [a['pane'] for a in facts['free'] if a['pane'] not in chosen]
        if len(rest) == 1:  # The last role takes the last agent without asking.
            return Row(label, do=f'{kind}-start/' + '/'.join(chosen + rest))
    if len(chosen) == len(roles):
        return Row(label, do=f'{kind}-start/' + '/'.join(chosen))
    return Row(more(label), go=path)


def power_menu(path, rest, facts):
    on = bool(facts['power'].get('on'))
    rows = [Row(('✓ ' if not on else '  ') + 'Keep PC on', do='power/off'),
            Row(('✓ ' if on else '  ') + 'Shut down the PC', do='power/on')]
    if facts['power'].get('due'):
        rows = [Row('Cancel the shutdown at ' + time.strftime('%H:%M', time.localtime(facts['power']['due'])),
                    do='power/off')]
    return Menu('When all relays finish', rows, back='resources' if rest == 'r' else 'pairing')


MAIL_WORDS = {'reply': ('reply', 'replies'), 'answer': ('answer', 'answers'), 'request': ('request', 'requests'),
              'result': ('result', 'results'), 'task': ('task', 'tasks'), 'plan': ('plan', 'plans'),
              'fyi': ('note', 'notes'), 'cancel': ('withdrawal', 'withdrawals')}


TYPING_WORDS = {'waiting': "Clear or send the {role}'s input: the relay waits to type",
                'held': "Check the {role}'s input: the relay did not press Enter",
                'uncertain': "Check the {role}'s input: Enter may not have reached it"}


def typing_lines(status):
    """Why typing to a member waits or is held (decision: the-relay-does-not-type-over-a-draft), action first, shown
    whatever the mail count: "Check the coder's input: the relay did not press Enter · the label changed"."""
    lines = []
    for role, entry in (status.get('typing') or {}).items():
        words = TYPING_WORDS.get(entry.get('state')) if isinstance(entry, dict) else None
        if words:
            lines.append(words.format(role=role) + (f" · {entry['reason']}" if entry.get('reason') else ''))
    return lines


def typing_rows(status):
    """The two ways out by hand, each bound to what the menu shows: Paste once for a wait before any write, I
    discarded the paste for a held one."""
    rows = []
    for role, entry in (status.get('typing') or {}).items():
        bound = str(entry.get('bound') or '') if isinstance(entry, dict) else ''
        if entry.get('state') == 'waiting' and bound.startswith('mail:'):
            rows.append(Row(f"Paste once into the {role}'s input for me to check",
                            do=f'relay/paste-once/{role}/{bound}'))
        elif entry.get('state') == 'held' and bound.startswith('held:'):
            rows.append(Row(f"I discarded the paste in the {role}'s input", do=f'relay/discarded/{role}/{bound}'))
    return rows


def waiting_lines(status):
    """The mail that waits, one line per member (decision: mail-that-waits-is-shown): "1 reply waiting for the
    orchestrator · turn in progress". Counts and the reason only, never the text; an older relay writes no such field.
    Typing that waits or is held comes first (typing_lines)."""
    lines = typing_lines(status)
    for role, count in (status.get('mail_waiting') or {}).items():
        if not isinstance(count, dict):
            continue
        queued, attempted, kinds = int(count.get('queued') or 0), int(count.get('attempted') or 0), count.get('kinds') or {}
        if queued:
            kind = next(iter(kinds)) if len(kinds) == 1 else None
            one, many = MAIL_WORDS.get(kind, ('message', 'messages'))
            lines.append(f"{queued} {one if queued == 1 else many} waiting for the {role} · {count.get('why') or 'waiting'}")
        if attempted:
            lines.append(f"{attempted} message{'s' if attempted != 1 else ''} typed to the {role}, its turn not started yet")
    return lines


def relay_menu(path, rest, facts):
    relay = facts.get('relay')
    if not relay:
        return Menu('Not in a relay', [Row('This pane is not in a relay')], back='pairing')
    title = relay_label(relay)
    status, four = relay.get('status') or {}, relay.get('shape') in ('three', 'four')
    every = COUNT_WORDS.get(relay.get('shape') or 'pair', 'all four')
    mode = status.get('mode', 'running')
    parts = rest.split('/') if rest else []
    if not parts:
        rows = [Row('Status', do='relay/status')]
        # The release it keeps running on (decision: relays-keep-their-release) is said about the step, never offered
        # as a row that cannot be chosen (decision: plain-and-true-views).
        info = '\n'.join(([f"On release {status['release']}"] if status.get('release') else []) + waiting_lines(status)) or None
        if resumable(status):
            rows.append(Row('Resume relay', do='relay/resume'))
        elif mode in ('running', 'waiting'):
            rows.append(Row('Pause relay', do='relay/pause'))
        rows += retry_rows(status)
        if mode != 'stopped':
            rows += typing_rows(status)
        if mode != 'stopped':
            rows += question_rows(status, 'controls')
        # Skip only for a pair's outstanding coder report (Codex's review: four agents have no rounds to skip).
        if not four and status.get('ball') == 'coder' and status.get('open_round'):
            rows.append(Row(more('Skip coder report'), go='relay/skip'))
        rows += [Row(more('Read'), go='relay/read'), Row(more('Strip'), go='relay/strip')]
        if mode == 'stopped':
            rows.append(Row('Close relay strip', do='relay/close-strip'))
        else:
            rows.append(Row(more('End'), go='relay/end'))
        return Menu(title, rows, back='pairing', info=info)
    what = parts[0]
    if what == 'read':
        return Menu(title + ' · Read', [Row('Conversation', do='relay/read/conversation'),
                                        Row('Notes for you', do='relay/read/notes' if relay.get('notes') else None),
                                        *record_rows(relay),
                                        Row('Relay log', do='relay/read/log')], back='relay')
    if what == 'choose':
        # The open questions, blocking first, each by its own number: the box opens on the one chosen.
        return Menu(title + ' · Questions for you', [
            Row(f"Q{q['id']} · from the {q['by']}" + (' · it cannot go on' if q['blocking'] else ''),
                do=f"relay/answer/{q['id']}") for q in open_questions(status)], back='.')
    if what == 'strip':
        where = relay.get('position', 'bottom')
        return Menu(title + ' · Position', [Row(('✓ ' if where == side else '  ') + side.title(), do='relay/strip/' + side)
                                            for side in ('top', 'bottom', 'left', 'right')], back='.')
    if what == 'skip':
        return Menu(title + ' · Skip', [Row(f'Skip the report of round {status.get("open_round")}', do='relay/skip')],
                    back='relay')
    if what == 'end':
        if relay.get('joined'):
            label = f'Unpair ({every} chats stay)'
        else:
            label = f'Stop {every} agents'
        return Menu(title + ' · End', [Row(label, do='relay/end')], back='relay')
    raise ValueError('Unknown menu: ' + path)


def open_questions(status):
    """The relay's open questions as the status lists them, each with its own number (a version 4 relay, four agents
    under version 3): [{'id', 'by', 'text', 'blocking', 'asked'}], blocking first, then by number. [] for a relay whose
    questions have no numbers (a pair under the older rules, four agents under version 2): it keeps its one manual
    answer (question_text)."""
    found = []
    for question in status.get('questions') or []:
        number = question.get('id') if isinstance(question, dict) else None
        if isinstance(number, int) and not isinstance(number, bool) and str(question.get('text') or ''):
            found.append({'id': number, 'by': str(question.get('by') or 'orchestrator'), 'text': str(question['text']),
                          'blocking': bool(question.get('blocking')), 'asked': question.get('asked')})
    return sorted(found, key=lambda q: (not q['blocking'], q['id']))


def question_rows(status, where):
    """The row that opens the answer box, with the real count: one question opens it on that question's number;
    several open a step to choose among them; a relay whose questions have no numbers keeps its one manual answer."""
    found = open_questions(status)
    if len(found) > 1:
        return [Row(f'Questions for you ({len(found)})', go='relay/choose')]
    if found:
        q = found[0]
        label = (f"Question for you (1) · from the {q['by']}" if where == 'master'
                 else f"Answer the {q['by']}'s question")
        return [Row(label, do=f"relay/answer/{q['id']}")]
    if question_text(status):
        by = str((status.get('question') or {}).get('by') or 'orchestrator') if isinstance(status.get('question'), dict) \
            else 'orchestrator'
        return [Row(f'Question for you (1) · from the {by}' if where == 'master' else f"Answer the {by}'s question",
                    do='relay/answer')]
    return []


def record_rows(relay):
    """Questions (n), beside Notes: every question the relay was asked and how it ended, from its record (revision 4
    of version 4's rules, also after the relay stopped). None for a relay without a record."""
    count = relay.get('record_count')
    return [Row(f'Questions ({count})', do='relay/questions')] if count else []


def question_text(status):
    """The relay's open question for the human: {"text": ...} (the shared contract); a plain string from an
    agent-chain relay before the merge."""
    question = status.get('question')
    if isinstance(question, dict):
        return str(question.get('text') or '')
    return str(question or '')


def question_id(status):
    """The id of the question the status shows ({"id": N}, which a four-agent relay of version 3 gives), or None
    when it names none (a pair, four agents under version 2, agent-chain). 0 is an id."""
    question = status.get('question')
    found = question.get('id') if isinstance(question, dict) else None
    return found if isinstance(found, int) and not isinstance(found, bool) else None


def coloured(markup, colour, bold=True):
    """Pango markup in a palette colour (bold unless told otherwise); as it is when there is no palette."""
    if not colour:
        return markup
    return f'<span foreground="{colour}">' + (f'<b>{markup}</b>' if bold else markup) + '</span>'


def tmux_label(text):
    """A tmux menu row or title: role words, mentions of the human and times in their colours (tmux 3.6 reads
    #[fg=...] in a menu row; tested 2026-12-12)."""
    return PALETTE.tmux(text) if PALETTE else tmux_text(text)


# A question a zenity label can show whole: its label cannot scroll (decision: plain-and-true-views).
LABEL_CHARS, LABEL_LINES = 1500, 24


def form(ws, title, text, fields, ok, width=640, height=420, question=None, watch=None, opened=False, heading=None):
    """A form (a task, an answer) in the Workspace's own dialog, its heading in colour; zenity --forms if that cannot
    run. question: plain text shown whole above the fields (an agent's question), never cut. watch: the question the
    own dialog watches while it is open (listbox.py); zenity cannot. opened: the box opens by itself, so it is the own
    dialog's or none (NotShown). Returns the typed text,
    or None when cancelled, or when the question could not be shown whole: no answer is collected to a question that
    was not read."""
    own = getattr(ws, 'own_dialog', None)
    if own and PALETTE:
        # A question's form (heading given) has no label over its one field, which starts at about four lines.
        shape = [{'multiline': True, 'height': 92, 'name': label} if heading else
                 {'label': PALETTE.pango(label), 'multiline': True} for label in fields]
        found = own({'title': heading or PALETTE.pango(title), 'window_title': title, 'text': text, 'fields': shape,
                     'ok': ok, 'width': width, 'height': height, **({'question': question} if question else {}),
                     **({'watch': watch} if watch else {}),
                     **({'opened': True} if opened else {})})
        if found is not None:
            return found[1] if found[0] == 0 else None
    if opened:
        raise NotShown
    if heading:                 # zenity shows the same words in the same order
        text = heading + '\n' + text
    if question:
        shown = wrapped(question)
        if len(question) <= LABEL_CHARS and shown.count('\n') < LABEL_LINES:
            text += '\n\n' + words(ws, shown)
        else:
            # Too long for zenity's label: the whole question first, as text that scrolls, then the answer box.
            read = ws.run(['zenity', '--text-info', '--title=' + title, f'--width={width}', '--height=520',
                           '--ok-label=Answer it'], check=False, env=ws.themed(), input=question)
            if read.returncode != 0:
                return None
            text += '\n\n' + words(ws, 'Your answer to the question you just read.')
    args = ['zenity', '--forms', '--title=' + title, f'--width={width}', '--text=' + text]
    args += ['--add-multiline-entry=' + (' ' if heading else label) for label in fields] + ['--ok-label=' + ok]
    result = ws.run(args, check=False, env=ws.themed())
    return result.stdout.rstrip('\n') if result.returncode == 0 else None


def headed(ws, when, role, who, said=''):
    """One heading line, the same in every box: the time (blue), who (its role's colour, bold), then what it did, in
    red: the box exists because something needs the human ("asks you", "cannot go on without you"; red = needs
    you in the palette)."""
    line = coloured(ws.markup(when), TIME_COLOUR) + '   ' if when else ''
    if who:
        line += coloured(ws.markup(who), ROLE_COLOURS.get(role, TEXT_COLOUR))
    if said:
        line += ' ' + coloured(ws.markup(said), PROBLEM_COLOUR)
    return line


def words(ws, text):
    """The words to read, in pure white, line by line: the Workspace's markup() turns every control character,
    line breaks too, into a space, which put a wrapped question back on one line as wide as the screen (seen on a
    photograph of the real box, 2026-12-10; the tests' stand-in markup had hidden it)."""
    return '\n'.join(coloured(ws.markup(line), TEXT_COLOUR, bold=False) if line.strip() else ''
                     for line in text.split('\n'))


def question_from(relay, question=None):
    """Who asked the relay's open question (or the one given): (role, pane name, 'HH:MM' or ''). The status names the
    member in 'by'; without it the orchestrator asked (the only member that could, before 2026-12-10)."""
    question = question if question is not None else (relay.get('status') or {}).get('question')
    question = question if isinstance(question, dict) else {}
    role = str(question.get('by') or 'orchestrator')
    name = (((relay.get('config') or {}).get('roles') or {}).get(role) or {}).get('name') or ''
    return role, name, when_words(question.get('asked'))


def wrapped(text, width=88):
    """Text for a dialog, wrapped line by line: zenity's form never wraps its label, so one long paragraph made the
    answer box as wide as the screen (fixed in agent-pair 2026-12-08, missed here 2026-12-09). Lists keep their lines."""
    lines = [textwrap.fill(' '.join(line.split()), width, subsequent_indent='  ' if line.lstrip()[:2] in ('- ', '* ') else '')
             if line.strip() else '' for line in text.strip().splitlines()]
    return '\n'.join(lines)


def split_menu(path, rest, facts):
    return Menu('Split', [Row(d.title(), do='split/' + d) for d in DIRECTIONS], back='.')


def view_menu(path, rest, facts):
    parts = rest.split('/') if rest else []
    if not parts:
        many = facts['window_panes'] > 1
        return Menu('Window view', [
            Row('Restore size' if facts['zoomed'] else 'Enlarge pane', do='zoom' if many or facts['zoomed'] else None),
            Row('Equalize panes', do='equalize' if many else None),
            Row(more('Arrange'), go='view/arrange' if facts['work_panes'] > 1 else None),
            Row(more('Move pane'), go='view/move' if any(facts['neighbours'].values()) else None),
            Row('Go to Directory' if facts['directory_open'] else 'Show Directory', do='directory'),
            Row(more('Switch window'), go='view/windows' if len(facts['windows']) > 1 else None)], back='.')
    if parts[0] == 'arrange':
        return Menu('Arrange', [Row('Columns', do='arrange/columns'), Row('Rows', do='arrange/rows'),
                                Row('Grid', do='arrange/grid')], back='view')
    if parts[0] == 'move':
        return Menu('Move pane', [Row(d.title(), do='move/' + d if facts['neighbours'].get(d) else None)
                                  for d in DIRECTIONS], back='view')
    if parts[0] == 'windows':
        return Menu('Switch window', [Row(('✓ ' if w['id'] == facts['window'] else '  ') + w['label'],
                                          do='window/' + w['id']) for w in facts['windows']], back='view')
    raise ValueError('Unknown menu: ' + path)


def output_menu(path, rest, facts):
    return Menu('Output', [Row('Read in Text Editor', do='output'), Row('Search output', do='search-output'),
                           Row('Save output', do='export-output'),
                           Row('Command history', do='history' if facts['kind'] == 'shell' else None)], back='.')


def files_menu(path, rest, facts):
    if rest == 'git':
        return Menu('Git', [Row('Review changes', do='review'), Row('New working folder', do='worktree')], back='files')
    return Menu('Files', [Row('Find file', do='find'), Row('Search inside files', do='search'),
                          Row(more('Git'), go='files/git' if facts['git'] else None),
                          Row('Follow a log', do='follow-log'), Row('Open folder in Files', do='open-folder')], back='.')


def resources_menu(path, rest, facts):
    return Menu('Resources', [Row('System usage', do='usage'), Row('Agent jobs', do='jobs'),
                              Row(more('When all relays finish'), go='power/r')], back='.')


def workspace_menu(path, rest, facts):
    if rest == 'quit':
        return Menu('Quit this workspace?', [Row('Quit (it is saved)', do='quit')], back='workspace')
    return Menu('Workspace', [Row('Open workspace', do='projects'), Row('New workspace', do='new-workspace'),
                              Row(more('Quit'), go='workspace/quit')], back='.')


def close_menu(path, rest, facts):
    relay, name = facts.get('relay'), facts['name']
    if relay and relay.get('status', {}).get('mode') != 'stopped':
        label = relay_label(relay)
        return Menu(f'{name} is in {label}', [Row(more(label + ' controls'), go='relay'),
                                             Row('Close it anyway', do='close')], back='.')
    return Menu(f'Close {name}?', [Row('Close it', do='close')], back='.')


def paths(facts, start='.', seen=None):
    """Every menu path reachable from start (for the tests)."""
    seen = set() if seen is None else seen
    if start in seen:
        return seen
    seen.add(start)
    for row in build(start, facts).all_rows():
        if row is not SEP and row.go and not row.dim:
            paths(facts, row.go, seen)
    return seen


# --- facts about the click -------------------------------------------------------------------------------------------
def read_json(path, default=None):
    try:
        return json.loads(Path(path).read_text())
    except (OSError, ValueError):
        return default


def detect_agent(ws, info):
    command = info.get('pane_current_command', '')
    if command in ('claude', 'codex'):
        return command
    if command in SHELLS or not info.get('pane_pid'):
        return ''
    todo, visited = [info['pane_pid']], 0
    while todo and visited < 60:
        pid, visited = todo.pop(), visited + 1
        try:
            name = Path(os.fsdecode(Path('/proc', pid, 'cmdline').read_bytes().split(b'\0')[0])).name
            if name in ('claude', 'codex'):
                return name
            for task in Path('/proc', pid, 'task').iterdir():
                todo += (task / 'children').read_text().split()
        except OSError:
            continue
    return ws.private_agent(info['pane_pid']) or ''


FIELDS = ['pane_id', 'pane_pid', 'pane_current_command', 'pane_current_path', 'pane_left', 'pane_top', 'pane_width',
          'pane_height', 'window_id', 'window_index', 'window_name', 'window_width', 'window_height',
          'window_zoomed_flag', 'session_id', 'session_path', '@name', '@pair_dir', '@pair_role', '@relay_no',
          '@relay_title', '@workspace_status', '@clicked', '@clicked_line', '@clicked_x', '@relay_record']


def relay_facts(directory):
    """The clicked pane's relay, read from its folder (the pane's @pair_dir): its shape from config 'shape' ('pair'
    when missing), its status as the shared contract has it. A folder under chains/ is a four-agent relay started by
    agent-chain before the merge (legacy: its controls stay agent-chain's); its status is translated here."""
    directory = Path(directory)
    config = read_json(directory / 'config.json', {}) or {}
    status = dict(read_json(directory / 'status.json', {}) or {})
    legacy = directory.parent.name == 'chains'
    shape = 'four' if legacy else config.get('shape') or 'pair'
    joined = config.get('joined')
    if legacy:
        joined = True  # agent-chain only joined four running agents.
        if status.get('paused') and status.get('mode', 'running') == 'running':
            status['mode'] = 'paused'
    count = status.get('notes') if isinstance(status.get('notes'), int) and not isinstance(status.get('notes'), bool) \
        else 0
    if not count and (directory / 'notes.md').exists():
        try:
            count = sum(1 for line in (directory / 'notes.md').read_text().splitlines() if line.startswith('- '))
        except OSError:
            count = 0
    notes = count or bool(status.get('notes')) or (directory / 'notes.md').exists()
    record = read_json(directory / 'questions.json', {}) or {}   # revision 4's record (wb_relay runtime/record.py)
    asked = record.get('questions') if isinstance(record, dict) and isinstance(record.get('questions'), list) else []
    return {'notes_count': count, 'dir': str(directory), 'shape': shape, 'legacy': legacy, 'status': status, 'config': config,
            'joined': joined, 'number': config.get('number'), 'position': config.get('relay_position', 'bottom'),
            'notes': notes, 'record': [q for q in asked if isinstance(q, dict)], 'record_count': len(asked)}


def record_link(me):
    """A stopped relay's strip: its read-only link to the relay's folder (@relay_record, set when a revision 4 relay
    stops; decision: rules-revision-4), trusted only when that folder names this very pane as its strip. The relay it
    gives reads only (record_only): stopped whatever its status says, never answered, paused or revived."""
    folder = me.get('@relay_record') or ''
    if not folder or me.get('@pair_dir'):
        return None
    config = read_json(Path(folder) / 'config.json', {}) or {}
    if not isinstance(config, dict) or config.get('relay_pane') != me['pane_id']:
        return None
    relay = relay_facts(folder)
    relay['status'] = {**relay['status'], 'mode': 'stopped', 'question': None, 'questions': [], 'resumable': False,
                       'retry': []}
    relay['record_only'] = True
    return relay


def gather(ws, pane_id, models=True):
    rows = ws.records('list-panes', FIELDS, '-s', '-t', pane_id)
    me = next((r for r in rows if r['pane_id'] == pane_id), None)
    if me is None:
        raise ValueError('This pane has closed.')
    window = [r for r in rows if r['window_id'] == me['window_id']]
    for r in rows:
        r['agent'] = detect_agent(ws, r) if r['@name'] not in VIEWERS and not r['@relay_title'] else ''
    name = me['@name'] or me['pane_current_command']
    if me['@relay_title'] or (me['@pair_dir'] and me['@name'] == 'Relay'):
        kind = 'relay'
    elif me['@name'] == 'Directory':
        kind = 'directory'
    elif me['@name'] in VIEWERS:
        kind = 'viewer'
    elif me['agent']:
        kind = 'agent'
    else:
        kind = 'shell'
    busy_words = ('Working', 'Starting', 'Active')
    all_agents = [{'pane': r['pane_id'], 'name': r['@name'] or r['pane_id'], 'agent': r['agent'],
                   'window': r['window_id'], 'window_name': r['window_name'], 'in_relay': bool(r['@pair_dir']),
                   'busy': r['@workspace_status'].startswith(busy_words)} for r in rows if r['agent']]
    # Free for pairing: agents in this window that are in no relay.
    free = [a for a in all_agents if a['window'] == me['window_id'] and not a['in_relay']]
    special = lambda r: r['@name'] in ('Directory', 'Relay') or r['@relay_title']  # noqa: E731
    windows, seen = [], set()
    for r in rows:
        if r['window_id'] not in seen:
            seen.add(r['window_id'])
            count = sum(1 for p in rows if p['window_id'] == r['window_id'] and p['agent'])
            windows.append({'id': r['window_id'], 'label': f'{r["window_index"]} · {r["window_name"] or "window"}'
                            + (f' · {count} agent{"s" if count != 1 else ""}' if count else '')})
    plan = read_json(PAIR_STATE / 'shutdown.json', {}) or {}
    boot = boot_time()
    on = bool(plan.get('on')) and (plan.get('since') or 0) >= boot
    relay = relay_facts(me['@pair_dir']) if me['@pair_dir'] else record_link(me)
    if relay and not relay['number']:
        relay['number'] = me['@relay_no'] or ''
    facts = {'pane': pane_id, 'name': name, 'kind': kind, 'agent': me['agent'], 'command': me['pane_current_command'],
             'busy': me['@workspace_status'].startswith(busy_words), 'cwd': me['pane_current_path'],
             'root': me['session_path'], 'window': me['window_id'], 'session': me['session_id'],
             'zoomed': me['window_zoomed_flag'] == '1', 'window_panes': len(window),
             'work_panes': sum(1 for r in window if not special(r)), 'free': free, 'all_agents': all_agents,
             'windows': windows, 'relay': relay, 'power': {'on': on, 'due': plan.get('due') if on else None},
             'directory_open': any(r['@name'] == 'Directory' for r in window),
             'neighbours': neighbours(me, [r for r in window if not special(r)]),
             'git': git_root(me['pane_current_path']) is not None, 'me': me}
    facts['open'] = open_label(ws, me) if kind in ('agent', 'shell', 'viewer', 'directory') else ''
    if models:
        try:
            facts['models'] = model_lists()
        except ValueError as problem:
            # Said in the step (dialogs()); empty lists, never a list of the menu's own that looks like the relay's.
            facts['models'] = {'claude': [], 'codex': [], 'error': str(problem)}
    return facts


def boot_time():
    try:
        for line in Path('/proc/stat').read_text().splitlines():
            if line.startswith('btime '):
                return float(line.split()[1])
    except OSError:
        pass
    return 0.0


def git_root(folder):
    path = Path(folder or '/')
    for candidate in (path, *path.parents):
        if (candidate / '.git').exists():
            return candidate
    return None


def neighbours(me, others):
    """Which sides of the pane have another working pane (Move pane swaps with it)."""
    left, top = int(me['pane_left']), int(me['pane_top'])
    right, bottom = left + int(me['pane_width']), top + int(me['pane_height'])
    found = {d: None for d in DIRECTIONS}
    for o in others:
        if o['pane_id'] == me['pane_id']:
            continue
        ol, ot = int(o['pane_left']), int(o['pane_top'])
        orr, ob = ol + int(o['pane_width']), ot + int(o['pane_height'])
        across = min(bottom, ob) - max(top, ot)  # Rows shared (left/right neighbours).
        along = min(right, orr) - max(left, ol)   # Columns shared (up/down neighbours).
        if orr + 1 == left and across > 0:
            found['left'] = found['left'] or o['pane_id']
        elif ol == right + 1 and across > 0:
            found['right'] = found['right'] or o['pane_id']
        elif ob + 1 == top and along > 0:
            found['up'] = found['up'] or o['pane_id']
        elif ot == bottom + 1 and along > 0:
            found['down'] = found['down'] or o['pane_id']
    return found


def open_label(ws, me):
    """The Open row's file: the target worked out once when the menu opened (ws.read_click, stored on the pane), so
    the row names exactly what bin/open-path opens, a path the pane wrapped onto two lines included."""
    if not (me.get('@clicked') or '').strip():
        return ''
    try:
        found = ws.read_click(me['pane_id'])
    except (OSError, ValueError):
        return ''
    if not found or not found[0].exists():
        return ''
    path = found[0]
    name = path.name or str(path)
    return name if len(name) <= 30 else name[:14] + '…' + name[-15:]


def model_lists():
    """The relay's model choices, from its own command: `agent-pair models --json` prints {"claude": [...],
    "codex": [...]}. Raises ValueError saying why when it cannot run or gives something else; there is no list of
    the menu's own to fall back on, since a plausible one would hide that the relay could not be read."""
    command = [str(PAIR_BIN), 'models', '--json']
    try:
        done = subprocess.run(command, capture_output=True, text=True, stdin=subprocess.DEVNULL, timeout=15)
    except (OSError, subprocess.SubprocessError) as problem:
        raise ValueError(f'Model lists unavailable: {PAIR_BIN.name} could not run ({problem})') from None
    said = (done.stderr or done.stdout).strip().splitlines()
    if done.returncode:
        raise ValueError(f'Model lists unavailable: {PAIR_BIN.name} models --json failed'
                         + (f': {said[-1]}' if said else f' (exit {done.returncode})'))
    try:
        found = json.loads(done.stdout)
        lists = {agent: found[agent] for agent in ('claude', 'codex')}
    except (ValueError, KeyError, TypeError):
        lists = None
    if lists is None or not all(isinstance(value, list) for value in lists.values()):
        raise ValueError(f'Model lists unavailable: {PAIR_BIN.name} models --json printed something that is not a model list')
    return lists


# --- drawing ---------------------------------------------------------------------------------------------------------
def tmux_text(text):
    return str(text).replace('#', '##')


def item_command(kind, pane, ctx, path):
    for value in (pane, ctx, path):
        if not SAFE.fullmatch(value):
            raise ValueError('Unsafe menu token: ' + value)
    return f"run-shell -b '{CONTROL_BIN} {kind} {pane} {ctx} {path}'"


def size(menu):
    rows = menu.all_rows()
    width = max([len(menu.title) + 4] + [len(r.label) + 4 for r in rows if r is not SEP])
    return width, len(rows) + 2


def needs_models(path):
    return path.startswith('agents/new') or '/n' in path


def show(ws, pane_id, ctx, path):
    """The first list as a tmux menu at the click; every step after it in one centred dialog (tmux submenus
    beside the first one moved with the window layout and vanished when the mouse moved; a dialog in the middle
    of the screen keeps its place)."""
    if path != '.':
        return dialogs(ws, pane_id, ctx, path)
    facts = gather(ws, pane_id, models=False)
    facts['models'] = {'claude': [], 'codex': []}
    menu = build(path, facts)
    client, x, y = (ctx.split(',') + ['', '0', '0'])[:3]
    found = ws.tmux('display-message', '-p', '-c', client, '#{client_width},#{client_height}', check=False).stdout.strip()
    try:
        cw, ch = (int(v) for v in found.split(','))
    except ValueError:
        cw, ch = 200, 60
    width, height = size(menu)
    if height > ch or width > cw:
        return dialogs(ws, pane_id, ctx, path)
    left = max(0, min(int(x), cw - width))
    top = max(0, min(int(y), ch - height))
    # tmux reads a number given to -y as the line below the menu's bottom border (tested 2026-12-09). -O: the right
    # button's release (on the title line) does not close it; -M: it takes clicks though tmux did not open it on a
    # mouse event; '--': a dimmed first row starts with '-', which tmux would read as an option.
    args = ['display-menu', '-O', '-M', '-c', client, '-t', pane_id, '-x', str(left), '-y', str(top + height),
            '-T', '#[align=centre] ' + tmux_label(menu.title) + ' ', '--']
    for row in menu.all_rows():
        if row is SEP:
            args.append('')
            continue
        label = tmux_text(row.label) if row.dim else tmux_label(row.label)  # A dimmed row stays all dim.
        if row.dim:
            args += ['-' + label, '', '']
        elif row.go:
            args += [label, '', item_command('menu', pane_id, ctx, row.go)]
        else:
            args += [label, '', item_command('menu-do', pane_id, ctx, row.do)]
    selector = ['-S', ws.SOCKET] if '/' in ws.SOCKET else ['-L', ws.SOCKET]
    # Not waited for: a display-menu started from outside tmux returns only when the menu closes.
    subprocess.Popen(['tmux', *selector, *args], stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                     stderr=subprocess.DEVNULL, start_new_session=True)


def dialogs(ws, pane_id, ctx, path):
    """Every step in a dialog in the middle of the screen, one after another in this one process: the steps so far
    on top (where you came from), the choices, Choose and Back. Back on the first step brings back the first list."""
    trail = []
    while True:
        facts = gather(ws, pane_id, models=needs_models(path))
        facts.setdefault('models', {'claude': [], 'codex': []})
        menu = build(path, facts)
        rows = [r for r in menu.rows if r is not SEP]
        usable = {str(i): r for i, r in enumerate(rows) if not r.dim}
        unavailable = [r.label for r in rows if r.dim]
        # The steps so far, like a folder path, from the menu's own trail: none at the first step, whose title says it
        # already (decision: plain-and-true-views).
        text = ws.markup(' / '.join(trail + [menu.title])) if trail else ''
        if menu.info:
            text += ('\n' if text else '') + (ws.markup_lines if hasattr(ws, 'markup_lines') else ws.markup)(menu.info)
        if unavailable:
            text += ('\n' if text else '') + ws.grey('Not here: ' + ', '.join(unavailable))
        if facts['models'].get('error'):
            text += ('\n' if text else '') + ws.markup(facts['models']['error'])
        extra = () if path == '.' else ('--extra-button=Back',)
        chosen = ws.choose(menu.title, [(key, row.label) for key, row in usable.items()], extra=extra,
                           ok_label='Choose', text=text, width=520)
        if chosen is None:
            return
        if chosen == 'Back':
            if menu.back in (None, '.'):
                return show(ws, pane_id, ctx, '.')
            path = menu.back
            if trail:
                trail.pop()
            continue
        row = usable.get(chosen)
        if row is None:
            return
        if row.go:
            trail.append(menu.title)
            path = row.go
            continue
        return do(ws, pane_id, ctx, row.do)


# --- actions ---------------------------------------------------------------------------------------------------------
def run_tool(args, **kwargs):
    result = subprocess.run([str(a) for a in args], capture_output=True, text=True, stdin=subprocess.DEVNULL, **kwargs)
    if result.returncode:
        raise ValueError((result.stderr or result.stdout).strip().splitlines()[-1] if (result.stderr or result.stdout).strip()
                         else f'{Path(str(args[0])).name} failed')
    return result.stdout


def place_agent(ws, facts, command):
    """An agent starts in the clicked pane when it is an idle shell (Codex's review: it used to pick any idle shell in
    the window), else in a new pane beside it."""
    me = facts['me']
    if facts['kind'] == 'shell' and ws.shell_idle(int(me['pane_pid'])):
        ws.tmux('respawn-pane', '-k', '-t', facts['pane'], '-c', facts['cwd'], shlex.join(map(str, command)))
        target = facts['pane']
    else:
        target = ws.new_agent_pane(facts['pane'], command)
    ws.option(target, 'allow-passthrough', 'on')
    ws.tmux('select-pane', '-t', target)


TASK_HINT = 'Leave it empty to give instructions as you go.'


def task_box(ws, title, text, required):
    """The task, typed in a box; None = cancelled, '' = no task (only where it is optional)."""
    while True:
        shown = ws.markup_lines(text) if hasattr(ws, 'markup_lines') else ws.markup(text)  # The roles, one a line.
        if not required and hasattr(ws, 'grey'):
            # A relay meant to stay open starts best with no task: no item at the top to check in on or to end. First,
            # under the title: the views deck shares a common start across its many task boxes, never a common end.
            shown = ws.grey(TASK_HINT) + '\n' + shown
        task = form(ws, title, shown, ['Task' + ('' if required else ' (optional)')], 'Start', height=380)
        if task is None:
            return None
        task = task.strip()
        if task or not required:
            return task
        ws.info('Four agents need their task: write what they should do.')


def split(ws, facts, direction):
    with ws.agent_name_lock():
        name = ws.next_agent_name(facts['pane'])
        args = ['split-window', '-P', '-F', '#{pane_id}', '-t', facts['pane'], '-c', facts['cwd'],
                '-h' if direction in ('left', 'right') else '-v']
        if direction in ('left', 'up'):
            args.append('-b')
        identifier = ws.tmux(*args).stdout.strip()
        ws.option(identifier, '@name', name)
    ws.option(identifier, 'allow-passthrough', 'on')
    ws.tmux('select-pane', '-t', identifier)


def arrange(ws, facts, how):
    """Columns, rows, grid or equal sizes for the working panes; the Directory column and relay strips are set
    aside first and put back along the full height / width (tmux's own layouts would make them equal columns)."""
    rows = ws.records('list-panes', FIELDS, '-t', facts['window'])
    specials = [r for r in rows if r['@name'] in ('Directory', 'Relay') or r['@relay_title']]
    work = [r for r in rows if r not in specials]
    if not work:
        return
    zoomed = ws.tmux('display-message', '-p', '-t', facts['pane'], '#{window_zoomed_flag}').stdout.strip() == '1'
    if zoomed:
        ws.tmux('resize-pane', '-Z', '-t', facts['pane'])
    parked = []
    for r in specials:
        ws.tmux('break-pane', '-d', '-s', r['pane_id'])
        parked.append(r)
    anchor = work[0]['pane_id']
    if how == 'equal':
        for r in work:
            ws.tmux('select-layout', '-E', '-t', r['pane_id'], check=False)
    else:
        ws.tmux('select-layout', '-t', anchor, {'columns': 'even-horizontal', 'rows': 'even-vertical',
                                               'grid': 'tiled'}[how])
    for r in parked:
        if r['@name'] == 'Directory':
            ws.tmux('join-pane', '-d', '-h', '-b', '-f', '-l', '24%', '-s', r['pane_id'], '-t', anchor)
        else:
            ws.tmux('join-pane', '-d', '-v', '-f', '-l', '3', '-s', r['pane_id'], '-t', anchor)
    ws.tmux('select-pane', '-t', facts['pane'], check=False)


NOTE_LINE = re.compile(r'- (\d{4}-\d{2}-\d{2}) (\d{2}:\d{2}) · ([^:\n]+): ?(.*)')


def read_notes(path):
    """A relay's notes for the human, oldest first: [{'day', 'time', 'who', 'text'}]. agent-pair writes each as
    '- 2026-12-10 13:46 · Auditor: text', a note's further lines indented under it."""
    notes = []
    try:
        lines = Path(path).read_text().splitlines()
    except OSError:
        return notes
    for line in lines:
        match = NOTE_LINE.fullmatch(line)
        if match:
            notes.append({'day': match[1], 'time': match[2], 'who': match[3].strip(), 'text': match[4]})
        elif line.strip() and notes:
            notes[-1]['text'] += '\n' + line.strip()
        elif line.strip():
            notes.append({'day': '', 'time': '', 'who': '', 'text': line.strip()})
    return notes


def notes_markup(ws, relay, notes, budget=30):
    """The notes as a dialog's text, newest first: the time in grey, who wrote it in its role's colour, then the note
    (in the text file one had to read carefully for who said what and when). Only as many as
    fit the box (budget, in lines); the rest are in the file. Returns (markup, lines)."""
    roles = (relay.get('config') or {}).get('roles') or {}
    today = time.strftime('%Y-%m-%d')
    blocks, used = [], 0
    for note in reversed(notes):
        body = wrapped(note['text'])
        lines = body.count('\n') + 3
        if blocks and used + lines > budget:
            break
        role = note['who'].lower()
        name = (roles.get(role) or {}).get('name') or ''
        who = note['who'] + (' · ' + name if name else '')
        when = note['time']
        if note['day'] and note['day'] != today:
            with contextlib.suppress(ValueError):
                when = time.strftime('%d %b', time.strptime(note['day'], '%Y-%m-%d')) + ' ' + note['time']
        head = headed(ws, when, role, who)
        blocks.append((head + '\n' if head else '') + words(ws, body))
        used += lines
    older = len(notes) - len(blocks)
    if older:
        blocks.append(coloured(f'{older} older note{"s" if older != 1 else ""} in the notes file.', SIDE_COLOUR, bold=False))
        used += 2
    return '\n\n'.join(blocks), used


def notes_box(ws, relay):
    path = Path(relay['dir']) / 'notes.md'
    notes = read_notes(path)
    if not notes:
        ws.spawn(['gnome-text-editor', path])  # Nothing this box can read: the file itself.
        return
    text, lines = notes_markup(ws, relay, notes)
    own = getattr(ws, 'own_dialog', None)
    if own and PALETTE:
        title = relay_label(relay) + f' · Notes for you ({len(notes)})'
        found = own({'title': PALETTE.pango(title), 'window_title': title, 'text': text,
                     'rows': [['file', 'Open the notes file']], 'ok': 'Open', 'cancel': 'Close', 'width': 700,
                     'height': min(900, 190 + 21 * lines)})
        if found is not None:
            if found == (0, 'file'):
                ws.spawn(['gnome-text-editor', path])
            return
    result = ws.run(['zenity', '--list', '--title=' + relay_label(relay) + f' · Notes for you ({len(notes)})',
                     '--width=700', f'--height={min(900, 190 + 21 * lines)}', '--text=' + text, '--column=ID',
                     '--column=Action', '--hide-column=1', '--print-column=1', '--hide-header', '--ok-label=Open',
                     '--cancel-label=Close', 'file', 'Open the notes file'], check=False, env=ws.themed())
    if result.returncode == 0 and result.stdout.strip() == 'file':
        ws.spawn(['gnome-text-editor', path])


def record_capable(relay):
    """Whether the relay runs revision 4 of version 4's rules or later (its status says so): only it has a record and
    checks an answer's question as it applies."""
    rules = (relay.get('status') or {}).get('v4_rules')
    return isinstance(rules, int) and not isinstance(rules, bool) and rules >= 4


def when_words(stamp):
    """'HH:MM' today, 'DD Mon HH:MM' before; '' for no time."""
    if not isinstance(stamp, (int, float)) or isinstance(stamp, bool):
        return ''
    day = time.strftime('%Y-%m-%d', time.localtime(stamp))
    return time.strftime('%H:%M' if day == time.strftime('%Y-%m-%d') else '%d %b %H:%M', time.localtime(stamp))


def questions_markup(ws, relay, budget=30):
    """The record as a dialog's text, newest first: when it was asked, who asked (its role's colour), its number and
    how it ended (red while it still waits for the human), the whole question, and its asker's reason when it settled
    it. Only as many as fit (budget, in lines); the rest are counted. Returns (markup, lines)."""
    roles = (relay.get('config') or {}).get('roles') or {}
    blocks, used = [], 0
    for question in reversed(relay.get('record') or []):
        role, text = str(question.get('by') or ''), str(question.get('text') or '')
        reason = question.get('reason')
        body = wrapped(text) + ('\n\nReason: ' + wrapped(str(reason)) if reason else '')
        lines = body.count('\n') + 3
        if blocks and used + lines > budget:
            break
        name = (roles.get(role) or {}).get('name') or ''
        outcome = str(question.get('outcome') or '')
        head = headed(ws, when_words(question.get('asked')), role, role_name(role) + (' · ' + name if name else ''))
        state = f"Q{question.get('id')}" + (' · it could not go on without you' if question.get('blocking') else '') \
            + f' · {outcome}'
        waiting = outcome == 'open'
        blocks.append(head + '   ' + coloured(ws.markup(state), PROBLEM_COLOUR if waiting else SIDE_COLOUR, bold=waiting)
                      + '\n' + words(ws, body))
        used += lines
    older = len(relay.get('record') or []) - len(blocks)
    if older:
        blocks.append(coloured(f'{older} older question{"s" if older != 1 else ""} not shown.', SIDE_COLOUR, bold=False))
        used += 2
    return '\n\n'.join(blocks), used


def questions_box(ws, relay):
    """Every question the relay was asked and how it ended, from its record; read only (decision: rules-revision-4)."""
    count = len(relay.get('record') or [])
    title = relay_label(relay) + f' · Questions ({count})'
    text, lines = questions_markup(ws, relay)
    own = getattr(ws, 'own_dialog', None)
    if own and PALETTE:
        found = own({'title': PALETTE.pango(title), 'window_title': title, 'text': text, 'ok': 'Close', 'cancel': None,
                     'width': 700, 'height': min(900, 150 + 21 * lines)})
        if found is not None:
            return
    plain = '\n\n'.join(f"Q{q.get('id')} · {q.get('by')} · {q.get('outcome')}\n{q.get('text')}"
                         + (f"\nReason: {q.get('reason')}" if q.get('reason') else '')
                         for q in reversed(relay.get('record') or []))
    ws.dialog('info', title, plain, '--width=700')


# --- the answer box (decision: the-question-banner) -----------------------------------------------------------------
# A relay whose status lists this capability publishes its id and checks an answer's question as it applies: its box
# watches that question, and a click on its banner is bound to it. The status decides, never a rules number.
WATCHED = 'watched-questions'
CLICKED = 'AGENT_PAIR_ANSWER'   # what a click on a banner carries: the relay and the question it showed


def watched(relay):
    found = (relay.get('status') or {}).get('capabilities')
    return isinstance(found, list) and WATCHED in found and not relay.get('legacy')


def click_identity():
    """What the click that started this process carries, taken out of the environment; None for a right-click."""
    raw = os.environ.pop(CLICKED, '')
    try:
        found = json.loads(raw) if raw else None
        if not found:
            return None
        return {**{key: found[key] for key in ('dir', 'relay', 'question', 'by', 'asked')},
                **({'opened': True} if found.get('opened') else {})}
    except (ValueError, KeyError, TypeError):
        return {}   # a click whose identity cannot be read matches nothing


def still_open(relay, number, by, asked):
    """That question as the relay's status lists it now, or None: answered, settled, timed out, or the relay ended."""
    status = relay.get('status') or {}
    if status.get('mode') == 'stopped' or status.get('life') == 'stopped':
        return None
    return next((q for q in open_questions(status)
                 if (q['id'], q['by'], q['asked']) == (number, by, asked)), None)


def stale(expected, relay):
    """Why the click no longer matches what is there, or '' when it does."""
    if not expected:
        return 'it could not be read'
    if not relay or relay.get('record_only') or not watched(relay):
        return 'that pane is not in this relay any more'
    if Path(relay['dir']) != Path(expected['dir']) or relay['status'].get('relay_id') != expected['relay']:
        return 'that pane belongs to another relay now'
    if still_open(relay, expected['question'], expected['by'], expected['asked']) is None:
        return f"Q{expected['question']} is no longer open"
    return ''


# What a box the relay opened by itself ends with when it was not shown (wb_relay/runtime/box.py reads them).
BOX_BUSY, BOX_UNSHOWN = 4, 3


class NotShown(Exception):
    """The Workspace's own dialog cannot show a box that opens by itself; zenity is never opened by a relay."""


def note_stale(expected, why):
    """A stale click opens nothing, not even a message; the relay's log says why."""
    if expected:
        what = 'The answer box did not open by itself' if expected.get('opened') else 'A click on a banner opened nothing'
        relay_log(expected.get('dir'), f'{what}: {why}')


def relay_log(directory, words):
    folder = Path(str(directory or ''))
    if not (directory and (folder / 'relay.log').is_file()):
        return
    with contextlib.suppress(OSError), open(folder / 'relay.log', 'a') as log:
        log.write(f"{time.strftime('%H:%M:%S')}  {words}.\n")


def relay_writes(directory):
    """Whether the relay wrote its status lately, as a running one does several times a second."""
    with contextlib.suppress(OSError):
        return time.time() - (Path(directory) / 'status.json').stat().st_mtime <= 10
    return False


def held_back(relay, expected):
    """A paused relay opens no box by itself for a question that can wait: it opens after Resume."""
    status = relay.get('status') or {}
    if not (status.get('paused') or 'paused' in (status.get('mode'), status.get('life'))):
        return False
    question = still_open(relay, expected['question'], expected['by'], expected['asked'])
    return not (question or {}).get('blocking')


def lock_folder():
    return Path(os.environ.get('XDG_RUNTIME_DIR') or tempfile.gettempdir()) / f'agent-relay-{os.getuid()}'


def question_file(relay_id, number, kind):
    return lock_folder() / ('answer-' + re.sub(r'[^A-Za-z0-9_-]', '_', str(relay_id)) + f'-q{number}.{kind}')


def answer_box_locks(opened):
    """The desktop's two lock files of answer boxes, the same as wb_relay/runtime/box.py's. Every box holds the first,
    shared. A box that opens by itself also holds the second, alone, and starts only if no box holds the first. Returns
    the handles to close, or None: a box that would open by itself must wait. Where the locks cannot be used, a box the
    person opens goes without them and one that would open by itself is not shown (NotShown)."""
    held = []
    try:
        lock_folder().mkdir(mode=0o700, parents=True, exist_ok=True)
        boxes = open(lock_folder() / 'answer-box.lock', 'a')
        held.append(boxes)
        if opened:
            opening = open(lock_folder() / 'answer-opening.lock', 'a')
            held.append(opening)
            fcntl.flock(opening, fcntl.LOCK_EX | fcntl.LOCK_NB)
            fcntl.flock(boxes, fcntl.LOCK_EX | fcntl.LOCK_NB)
        fcntl.flock(boxes, fcntl.LOCK_SH)
        return held
    except OSError as error:
        for handle in held:
            handle.close()
        if not opened:
            return []
        if isinstance(error, BlockingIOError):
            return None      # another box holds one of them
        raise NotShown from error


def answer_lock(relay_id, number):
    """One answer box per question, whichever way it was opened: an exclusive lock held from the lookup until the answer
    is queued. None: another box holds it. True: the lock cannot be used here, so a box the person opens goes without.
    The same path as `agent-pair action` takes (wb_relay/pickers.py)."""
    try:
        lock_folder().mkdir(mode=0o700, parents=True, exist_ok=True)
        handle = open(question_file(relay_id, number, 'lock'), 'a')
    except OSError:
        return True
    try:
        fcntl.flock(handle, fcntl.LOCK_EX | fcntl.LOCK_NB)
    except OSError as error:
        handle.close()
        return None if isinstance(error, BlockingIOError) else True
    return handle


def mark_shown(relay_id, number):
    """This question's box has been in front of the person: the relay opens none by itself for it."""
    with contextlib.suppress(OSError):
        lock_folder().mkdir(mode=0o700, parents=True, exist_ok=True)
        question_file(relay_id, number, 'shown').touch()


def answer_click(ws, pane_id, expected, number):
    """Answer on a banner, or the box a relay opens by itself: the box for exactly that question of exactly that relay,
    or nothing at all. Returns what a self-opened box ends with: 0, BOX_BUSY or BOX_UNSHOWN."""
    try:
        relay = gather(ws, pane_id, models=False).get('relay')
        why = stale(expected, relay)
        if why:
            note_stale(expected, why)
            return 0
        return answer_question(ws, relay, ['answer', str(expected['question'])], expected) or 0
    except NotShown:
        note_stale(expected, 'the Workspace could not show its box')
        return BOX_UNSHOWN
    except (ValueError, OSError, subprocess.SubprocessError) as exc:
        note_stale(expected, str(exc) or f'question {number} could not be shown')
        return BOX_UNSHOWN


def answer_question(ws, relay, parts, expected=None):
    """The answer box for the relay's question: parts[1] its number, else the one question the status shows. expected:
    the identity a click carried, compared before opening, under the lock and before sending."""
    directory, legacy = relay['dir'], relay.get('legacy')
    asked = question_id(relay['status'])
    number = parts[1] if len(parts) > 1 else None if asked is None else str(asked)
    opened = bool(expected and expected.get('opened'))
    boxes = answer_box_locks(opened)
    if boxes is None:
        return BOX_BUSY      # another answer box is in front of him: the relay tries again later
    lock = None
    try:
        if number is not None:
            key = relay['status'].get('relay_id') or (relay.get('config') or {}).get('id') or Path(directory).name
            lock = answer_lock(key, number)
            if opened and lock is True:
                raise NotShown
            if lock is None:
                if opened:
                    return BOX_BUSY      # a box for it is open or starting: this one showed nothing
                if expected is not None:
                    note_stale(expected, f'the answer box for Q{number} is already open')
                else:
                    ws.dialog('info', relay_label(relay), f'The answer box for Q{number} is already open.')
                return
        if watched(relay):   # read again under the lock: another box may just have answered it
            relay = {**relay, **relay_facts(directory), 'number': relay.get('number')}
            if expected is not None and stale(expected, relay):
                note_stale(expected, stale(expected, relay))
                return
            if opened and held_back(relay, expected):
                return BOX_BUSY
        answer_shown(ws, relay, parts, expected, legacy)
    finally:
        for held in (lock, *boxes):
            if hasattr(held, 'close'):
                held.close()


def where_lines(ws, relay):
    """Which relay a question comes from: 'Relay 2 · Workspace 3' (the relay alone when its workspace cannot be read),
    then the folder it works in, the home written as ~."""
    config = relay.get('config') or {}
    pane = config.get('relay_pane') or next(iter((config.get('panes') or {}).values()), None)
    label = ''
    tmux = getattr(ws, 'tmux', None)
    if tmux and pane:
        with contextlib.suppress(ValueError, OSError, subprocess.SubprocessError):
            label = str(tmux('display-message', '-p', '-t', pane, '#{@workspace_label}', check=False).stdout).strip()
    lines = [relay_label(relay) + (' · ' + label if label else '')]
    folder = str(config.get('folder') or '')
    if folder:
        home = str(HOME)
        lines.append('~' + folder[len(home):] if folder == home or folder.startswith(home + '/') else folder)
    return lines


def answer_shown(ws, relay, parts, expected, legacy):
    directory = relay['dir']
    question = question_text(relay['status'])
    # The question shown, by its id: if it expires while the box is open, the answer still goes to the agent that
    # asked it, never to another asker or the orchestrator.
    asked = question_id(relay['status'])
    role, name, when = question_from(relay)
    stuck = relay['status'].get('mode') == 'waiting' and 'need' in str(relay['status'].get('reason') or '')
    chosen = next((q for q in open_questions(relay['status']) if q['id'] == asked), None)
    opened = bool(expected and expected.get('opened'))
    if len(parts) > 1:
        # The question chosen by its number, looked up in the whole list as the status has it now; gone: nothing is
        # asked and nothing sent (fail closed). Its own blocking flag heads the box.
        chosen = next((q for q in open_questions(relay['status']) if str(q['id']) == parts[1]), None)
        if chosen is None:
            if opened:
                return       # nobody asked for this box: no message about a question that has gone
            ws.dialog('info', relay_label(relay), f'Question Q{parts[1]} is no longer open: it was answered, settled '
                      'or timed out, or the relay ended. Nothing was sent.')
            return
        question, asked, stuck = chosen['text'], chosen['id'], chosen['blocking']
        role, name, when = question_from(relay, chosen)
    who = role_name(role) + (' · ' + name if name else '')
    # The top line is the same heading as a note: time, who, then what it did. A relay that waits for him says so.
    # Under it, which relay of which workspace, and its folder: several boxes are told apart by these.
    heading = headed(ws, when, role, who, 'cannot go on without you' if stuck else 'asks you')
    title = relay_label(relay) + (f' · The {role} needs you' if stuck else f' · The {role} asks')
    head = '\n'.join(coloured(ws.markup(line), SIDE_COLOUR, bold=False) for line in where_lines(ws, relay))
    watch = None
    if watched(relay) and chosen is not None:
        watch = {'status': str(Path(directory) / 'status.json'), 'record': str(Path(directory) / 'questions.json'),
                 'relay': relay['status'].get('relay_id'), 'question': chosen['id'], 'by': chosen['by'],
                 'asked': chosen['asked']}
    # The whole question, never cut: a part that scrolls in the own dialog, or read first in zenity's fallback.
    answer = (form(ws, title, head, ['Your answer'], 'Send answer', question=question, watch=watch,
                   opened=opened, heading=heading) or '').strip()

    def ended(how):
        """What was seen of a box that opened by itself, in the relay's log; never the answer."""
        if opened:
            relay_log(directory, f'The answer box for Q{asked} opened by itself; {how}')

    if watch and relay_writes(directory):   # closed by the person, not by a relay that stopped under it
        mark_shown(watch['relay'], watch['question'])
    if not answer:
        fresh = {**relay, **relay_facts(directory), 'number': relay.get('number')} if opened else relay
        ended('its question had gone' if opened and stale(expected, fresh) else
              'it was closed without an answer' if relay_writes(directory) else 'its relay had stopped')
        return
    if legacy:
        run_tool([CHAIN_BIN, 'answer', directory, answer])
        return
    if watch:   # a fresh read: the box was open for a while
        fresh = {**relay, **relay_facts(directory), 'number': relay.get('number')}
        why = stale(expected, fresh) if expected is not None else ''
        if why or still_open(fresh, chosen['id'], chosen['by'], chosen['asked']) is None:
            ended('its question had gone, and nothing was submitted')
            keep_words(ws, relay, asked, answer, f'Q{asked} is no longer open.', opened)
            return
    with tempfile.NamedTemporaryFile('w', suffix='.txt', delete=False) as file:
        file.write(answer)
    try:
        # Revision 4 checks again as the answer applies that the question is still open: an ordinary Send
        # never becomes a late answer (decision: rules-revision-4); older relays' commands lack the option.
        expect = ['--expect-open'] if asked is not None and record_capable(relay) else []
        run_tool([PAIR_BIN, 'control', directory, 'answer', '--text-file', file.name]
                 + (['--question', str(asked)] if asked is not None else []) + expect)
        ended('an answer was submitted')
    except ValueError as exc:
        if not watch:
            raise
        ended('the relay did not take the answer')
        keep_words(ws, relay, asked, answer, f'The relay did not take it: {exc}.', opened)
    finally:
        os.unlink(file.name)


def keep_words(ws, relay, number, answer, why, opened=False):
    """An answer that was not submitted is shown again, to be kept: nothing is sent again by itself."""
    title = relay_label(relay) + f' · Q{number}: not submitted'
    said = f'{why} Your answer was not submitted. Select it and copy it if you want to keep it.'
    own = getattr(ws, 'own_dialog', None)
    if own and PALETTE:
        found = own({'title': PALETTE.pango(title), 'window_title': title, 'text': PALETTE.pango(said), 'ok': 'Close',
                     'cancel': None, 'fields': [{'label': PALETTE.pango('Your answer'), 'multiline': True,
                                                 'text': answer}], 'width': 640, 'height': 320})
        if found is not None:
            return
    if opened:
        return
    ws.run(['zenity', '--text-info', '--title=' + title, '--width=640', '--height=420', '--ok-label=Close'],
           check=False, env=ws.themed(), input=f'{said}\n\n{answer}')


def relay_action(ws, facts, what):
    relay = facts['relay']
    if not relay:
        raise ValueError('This pane is not in a relay any more.')
    if relay.get('record_only') and what.split('/')[0] not in ('read', 'questions', 'close-strip'):
        raise ValueError('This relay has stopped: its strip only shows what it recorded.')
    # The same agent-pair commands for a pair and four agents (the shared contract); a relay started by agent-chain
    # before the merge (legacy) is still run by agent-chain, so its controls go there.
    directory, legacy = relay['dir'], relay.get('legacy')
    tool = CHAIN_BIN if legacy else PAIR_BIN
    parts = what.split('/')
    if parts[0] == 'status':
        text = run_tool([tool, 'status', directory])
        ws.dialog('info', relay_label(relay) + ' · Status', text.strip(), '--width=560')
    elif parts[0] in ('pause', 'resume'):
        run_tool([tool, parts[0], directory])
    elif parts[0] in ('paste-once', 'discarded') and len(parts) == 3 and not legacy:
        run_tool([PAIR_BIN, 'control', directory, parts[0], '--role', parts[1], '--bound', parts[2]])
    elif parts[0] == 'skip':
        run_tool([PAIR_BIN, 'skip', directory])
    elif parts[0] == 'answer':
        answer_question(ws, relay, parts)
    elif parts[0] == 'read' and parts[1] == 'notes':
        notes_box(ws, relay)
    elif parts[0] == 'questions':   # before the generic read branch: the record has its own box
        questions_box(ws, relay)
    elif parts[0] == 'read' and facts.get('pane') and not legacy:
        # In colours, as a tab of this workspace; the text editor showed them plain.
        ws.relay_view(facts['pane'], directory, parts[1], relay.get('number'))
    elif parts[0] == 'read':
        name = {'conversation': 'conversation.md', 'log': 'relay.log'}[parts[1]]
        ws.spawn(['gnome-text-editor', Path(directory) / name])
    elif parts[0] == 'strip':
        run_tool([PAIR_BIN, 'move-relay', directory, parts[1]])
    elif parts[0] == 'end':
        run_tool([tool, 'end', directory])
    elif parts[0] == 'close-strip':
        strip = relay['config'].get('relay_pane')
        if strip:
            ws.tmux('kill-pane', '-t', strip, check=False)


def start_relay(ws, facts, kind, tokens):
    """agent-pair join for every shape, one --ROLE-pane (or --ROLE agent:model:effort) per role:
        agent-pair join --task T --orchestrator-pane P --coder-pane P
        agent-pair join --task T --shape three --orchestrator-pane P --researcher-pane P --coder-pane P
        agent-pair join --task T --orchestrator-pane P --researcher-pane P --auditor-pane P --coder-pane P
    Three and four agents are always running panes (the steps offer no new agent). The task is optional for both shapes:
    Cancel starts nothing, a blank task joins with --task '' (the relay activates the lead once every member is
    READY), and a typed task is passed on."""
    roles, name = SHAPES[kind]
    lines = [f'{title}: {token_label(t, facts)}' for (_, title), t in zip(roles, tokens)]
    task = task_box(ws, name + ' · Task', '\n'.join(lines), required=False)
    if task is None:
        return
    args = [PAIR_BIN, 'join', '--task', task] + (['--shape', 'three'] if kind == 'three' else [])
    for (role, _), token in zip(roles, tokens):
        if token.startswith('%'):
            args += ['--' + role + '-pane', token]
        else:
            _, agent, model, effort = token.split('~')
            if model == 'default':
                args += ['--' + role, agent]  # Its own default model (agent-pair accepts 'claude' / 'codex' alone).
            else:
                args += ['--' + role, f'{agent}:{model}' + ('' if effort == 'default' else ':' + effort)]
    run_tool(args)


def do(ws, pane_id, ctx, path):
    expected = click_identity()
    if expected is not None and path.startswith('relay/answer/'):
        code = answer_click(ws, pane_id, expected, path.rsplit('/', 1)[1])
        if expected.get('opened') and code:
            raise SystemExit(code)     # the relay reads why its box was not shown
        return
    facts = gather(ws, pane_id, models=False)
    facts['models'] = {'claude': [], 'codex': []}
    head, _, rest = path.partition('/')
    pane = facts['pane']
    plain = {'paste', 'copy-all', 'output', 'search-output', 'export-output', 'history', 'find', 'search', 'review',
             'worktree', 'directory', 'projects'}
    if head in plain:
        ws.action(pane, head)
    elif head == 'open':
        ws.spawn([HOME / '.local/bin/open-path', pane])
    elif head == 'start':
        agent, model, effort = rest.split('/')
        command = [ws.SELF, 'run-agent', agent, 'new']
        command += ['--model', model] if model != 'default' else []
        command += ['--effort', effort] if effort != 'default' else []
        place_agent(ws, facts, command)
    elif head in ('continue', 'resume'):
        place_agent(ws, facts, [ws.SELF, 'run-agent', rest, head])
    elif head == 'goto':
        ws.tmux('select-window', '-t', rest)
        ws.tmux('select-pane', '-t', rest)
    elif head == 'interrupt':
        ws.tmux('send-keys', '-t', pane, 'Escape')
    elif head == 'quit-agent':
        ws.tmux('respawn-pane', '-k', '-t', pane, '-c', facts['cwd'], '/bin/bash -l')
        ws.option(pane, '@workspace_agent', '')
        ws.option(pane, '@workspace_status', '')
    elif head == 'rename':
        name = ws.dialog('entry', 'Rename', 'New name for this pane:', '--entry-text=' + facts['name'])
        if name and name.strip():
            ws.option(pane, '@name', name.strip()[:40])
    elif head == 'new-pair-window':
        run_tool([PAIR_BIN, 'new-pair-window', pane])
    elif head == 'power':
        run_tool([PAIR_BIN, 'shutdown', rest])
    elif head in ('pair-start', 'three-start', 'four-start'):
        start_relay(ws, facts, head.split('-')[0], rest.split('/'))
    elif head == 'relay':
        relay_action(ws, facts, rest)
    elif head == 'split':
        split(ws, facts, rest)
    elif head == 'zoom':
        ws.tmux('resize-pane', '-Z', '-t', pane)
    elif head == 'equalize':
        arrange(ws, facts, 'equal')
    elif head == 'arrange':
        arrange(ws, facts, rest)
    elif head == 'move':
        target = facts['neighbours'].get(rest)
        if target:
            ws.tmux('swap-pane', '-s', pane, '-t', target)
            ws.tmux('select-pane', '-t', pane)
    elif head == 'window':
        ws.tmux('select-window', '-t', rest)
    elif head == 'follow-log':
        ws.layout(pane, 'logs')
    elif head == 'open-folder':
        ws.spawn(['xdg-open', git_root(facts['cwd']) or facts['root'] or facts['cwd']])
    elif head == 'usage':
        # A tab of this workspace (its own window opened on top of the agents and had to be
        # closed to get back). The tab strip shows while a workspace has more than one tab; a click switches.
        ws.resources(pane, 'usage')
    elif head == 'jobs':
        ws.resources(pane, 'jobs')
    elif head == 'new-workspace':
        folder = ws.new_folder()
        if folder:
            env = {k: v for k, v in os.environ.items() if k not in ('TMUX', 'TMUX_PANE')}
            ws.spawn(ws.workspace_args({'folder': folder, 'new': True}), env=env)
    elif head == 'quit':
        ws.close_session(facts['session'])
    elif head == 'close':
        ws.tmux('kill-pane', '-t', pane)
    else:
        raise ValueError('Unknown menu action: ' + path)
