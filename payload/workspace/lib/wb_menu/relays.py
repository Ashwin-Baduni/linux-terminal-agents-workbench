"""A relay's controls: what waits, what is typed, and what a row does to it. Part of the right-click menu; menu.py
beside the Workspace loads it (decision: the-menu-in-parts)."""
from pathlib import Path

from . import system as _system
from .system import CHAIN_BIN, SIDE_COLOUR, coloured
from .rows import Row
from .facts import place_label
from .boxes import reader, words
from .questions import notes_box, questions_box
from .answer import answer_question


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


def relay_action(ws, facts, what):
    relay = facts['relay']
    if not relay:
        raise ValueError('This pane is not in a relay any more.')
    if relay.get('record_only') and what.split('/')[0] not in ('read', 'questions', 'close-strip'):
        raise ValueError('This relay has stopped: its strip only shows what it recorded.')
    # The same agent-pair commands for a pair and four agents (the shared contract); a relay started by agent-chain
    # before the merge (legacy) is still run by agent-chain, so its controls go there.
    directory, legacy = relay['dir'], relay.get('legacy')
    tool = CHAIN_BIN if legacy else _system.PAIR_BIN
    parts = what.split('/')
    if parts[0] == 'status':
        text = _system.run_tool([tool, 'status', directory]).strip()
        shown = words(ws, text)
        release = (relay.get('status') or {}).get('release')
        if release:   # the release it keeps running on (decision: relays-keep-their-release): last, and quiet
            shown += '\n\n' + coloured(ws.markup(f'On release {release}'), SIDE_COLOUR, bold=False)
        reader(ws, place_label(ws, relay) + ' · Status', shown)
    elif parts[0] in ('pause', 'resume'):
        _system.run_tool([tool, parts[0], directory])
    elif parts[0] in ('paste-once', 'discarded') and len(parts) == 3 and not legacy:
        _system.run_tool([_system.PAIR_BIN, 'control', directory, parts[0], '--role', parts[1], '--bound', parts[2]])
    elif parts[0] == 'skip':
        _system.run_tool([_system.PAIR_BIN, 'skip', directory])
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
        _system.run_tool([_system.PAIR_BIN, 'move-relay', directory, parts[1]])
    elif parts[0] == 'end':
        _system.run_tool([tool, 'end', directory])
    elif parts[0] == 'close-strip':
        strip = relay['config'].get('relay_pane')
        if strip:
            ws.tmux('kill-pane', '-t', strip, check=False)
