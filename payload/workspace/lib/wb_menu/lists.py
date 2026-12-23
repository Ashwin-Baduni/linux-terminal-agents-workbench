"""Every list of the menu and the rows each one offers. Part of the right-click menu; menu.py beside the Workspace
loads it (decision: the-menu-in-parts)."""
import time

from . import rows as _rows
from .system import DIRECTIONS
from .rows import COUNT_WORDS, LONG_NAME, SEP, SHAPES, agent_label, Menu, more, places, relay_label, Row
from .questions import open_questions, question_rows, record_rows
from .relays import resumable, retry_rows, typing_rows, waiting_lines
from .starting import role_menu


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
                                         Row('Codex', do='start/codex/default/default')], back='agents', verb='Start')
    if what in ('latest', 'choose'):
        mode = 'continue' if what == 'latest' else 'resume'
        return Menu('Resume latest' if what == 'latest' else 'Choose conversation',
                    [Row('Claude', do=f'{mode}/claude'), Row('Codex', do=f'{mode}/codex')], back='agents',
                    verb='Resume' if what == 'latest' else 'Choose')
    if what == 'goto':
        where = places(facts['all_agents'])
        rows = [Row(agent_label(a, where) + (f' · {a["window_name"]}' if a['window'] != facts['window'] else '')
                    + (' · working' if a.get('busy') else ''), do='goto/' + a['pane'])
                for a in facts['all_agents']]
        return Menu('Go to agent', rows, back='agents')
    if what == 'this':
        name = facts['name']
        where = places(facts['all_agents']).get(facts['pane'], '')
        long = len(name) > LONG_NAME
        who = 'this agent' if long else name
        about = [f'{where} · {name}' if where else name] if long or where else []
        if len(parts) == 1:
            return Menu(name, [Row(more('Interrupt turn'), go='agents/this/interrupt' if facts.get('busy') else None),
                               Row(more('Quit to shell'), go='agents/this/quit'),
                               Row('Rename', do='rename')], back='agents',
                        step='This agent' if long else name, facts=about)
        if parts[1] == 'interrupt':
            return Menu(f'Interrupt {name}?', [Row('Interrupt', do='interrupt')], back='agents/this', ask=True,
                        destructive=True, parents=['Agents'], step=f'Interrupt {who}?', facts=about)
        if parts[1] == 'quit':
            return Menu(f'Quit {name} to a shell?', [Row('Quit to shell', do='quit-agent')], back='agents/this',
                        ask=True, destructive=True, parents=['Agents'], step=f'Quit {who} to a shell?', facts=about,
                        kinds={'Quit to shell': 'go'})
    raise ValueError('Unknown menu: ' + path)


def pairing_menu(path, rest, facts):
    parts = rest.split('/') if rest else []
    if not parts:
        rows = []
        relay = facts.get('relay')
        if relay:
            rows += [Row(more(relay_label(relay) + ' controls'), go='relay'), SEP]
        rows += [Row(more('Pair two agents'), go='pairing/pair'),
                 Row(more('Pair three agents'), go='pairing/three'),
                 Row(more('Pair four agents'), go='pairing/four') if _rows.FOUR_AGENTS_ON else
                 Row('Pair four agents (being merged)'),
                 Row('New pair window', do='new-pair-window'),
                 SEP,
                 Row(more('When all relays finish'), go='power')]
        return Menu('Pairing agents', rows, back='.')
    if parts[0] in SHAPES:
        return role_menu(parts[0], parts[1:], facts)
    raise ValueError('Unknown menu: ' + path)


def power_menu(path, rest, facts):
    shown = {'back': 'resources' if rest == 'r' else 'pairing', 'ask': True, 'destructive': True,
             'parents': ['Resources' if rest == 'r' else 'Pairing agents']}
    if facts['power'].get('due'):
        at = time.strftime('%H:%M', time.localtime(facts['power']['due']))
        return Menu('When all relays finish', [Row('Cancel the shutdown', do='power/off')], leave='Close',
                    kinds={'Cancel the shutdown': 'go'}, facts=[f'The PC shuts down at {at}.'], **shown)
    # One decision: what stands now, and the one button that changes it.
    if facts['power'].get('on'):
        return Menu('When all relays finish', [Row('Keep PC on', do='power/off')], kinds={'Keep PC on': 'go'},
                    facts=['Now: the PC shuts down when they finish.'], **shown)
    return Menu('When all relays finish', [Row('Shut down the PC', do='power/on')], facts=['Now: the PC stays on.'],
                **shown)


def relay_menu(path, rest, facts):
    relay = facts.get('relay')
    if not relay:
        return Menu('Not in a relay', [], back='pairing', facts=['This pane is no longer in a relay.'])
    workspace = relay.get('workspace')   # which workspace, said first (gather reads it)
    title = ' · '.join(part for part in (workspace, relay_label(relay)) if part)
    above = [workspace] if workspace else []   # what stands before a question that itself names the relay
    status, four = relay.get('status') or {}, relay.get('shape') in ('three', 'four')
    every = COUNT_WORDS.get(relay.get('shape') or 'pair', 'all four')
    mode = status.get('mode', 'running')
    parts = rest.split('/') if rest else []
    if not parts:
        # What waits for the human comes first: its row only opens the box. Rows that act stay below Status, so the
        # row chosen as the step opens never does anything by itself.
        asked = question_rows(status, 'controls') if mode != 'stopped' else []
        rows = [*asked, Row('Status', do='relay/status')]
        info = '\n'.join(waiting_lines(status)) or None
        if resumable(status):
            rows.append(Row('Resume relay', do='relay/resume'))
        elif mode in ('running', 'waiting'):
            rows.append(Row('Pause relay', do='relay/pause'))
        rows += retry_rows(status)
        if mode != 'stopped':
            rows += typing_rows(status)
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
                                        Row('Relay log', do='relay/read/log')], back='relay', parents=[title],
                    step='Read')
    if what == 'choose':
        # The open questions, blocking first, each by its own number: the box opens on the one chosen.
        return Menu(title + ' · Questions for you', [
            Row(f"Q{q['id']} · from the {q['by']}" + (' · it cannot go on' if q['blocking'] else ''),
                do=f"relay/answer/{q['id']}") for q in open_questions(status)], back='.', parents=[title],
                    step='Questions for you', verb='Answer')
    if what == 'strip':
        where = relay.get('position', 'bottom')
        return Menu(title + ' · Position', [Row(side.title(), do='relay/strip/' + side)
                                            for side in ('top', 'bottom', 'left', 'right')], back='.', parents=[title],
                    step='Position', facts=[f'Now: {where}'])
    if what == 'skip':
        return Menu(title + ' · Skip', [Row('Skip report', do='relay/skip')], back='relay', ask=True, destructive=True,
                    parents=[title], step="Skip the coder's report?",
                    facts=[f'Round {status.get("open_round")}'])
    if what == 'end':
        if relay.get('joined'):
            label, step, about = 'Unpair', f'Unpair {relay_label(relay)}?', [f'{every.capitalize()} chats stay.']
        else:
            label, step, about = f'Stop {every} agents', f'End {relay_label(relay)}?', []
        return Menu(title + ' · End', [Row(label, do='relay/end')], back='relay', ask=True, destructive=True,
                    parents=above, step=step, facts=about)
    raise ValueError('Unknown menu: ' + path)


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
        now = next((w['label'] for w in facts['windows'] if w['id'] == facts['window']), '')
        return Menu('Switch window', [Row(w['label'], do='window/' + w['id']) for w in facts['windows']], back='view',
                    facts=[f'Now: {now}'] if now else [])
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
        return Menu('Quit this workspace?', [Row('Quit', do='quit')], back='workspace', ask=True, destructive=True,
                    parents=['Workspace'], facts=['It is saved.'], kinds={'Quit': 'go'})
    return Menu('Workspace', [Row('Open workspace', do='projects'), Row('New workspace', do='new-workspace'),
                              Row(more('Quit'), go='workspace/quit')], back='.')


def close_menu(path, rest, facts):
    relay, name = facts.get('relay'), facts['name']
    where = places(facts['all_agents']).get(facts['pane'], '')
    long = len(name) > LONG_NAME
    about = [f'{where} · {name}' if where else name] if long or where else []
    ask = {'back': '.', 'ask': True, 'destructive': True, 'parents': [],
           'step': 'Close this pane?' if long else f'Close {name}?'}
    if relay and relay.get('status', {}).get('mode') != 'stopped':
        label = relay_label(relay)
        return Menu(f'{name} is in {label}', [Row(more(label + ' controls'), go='relay'),
                                             Row('Close anyway', do='close')],
                    facts=[*about, f'It is in {label}.'], kinds={'Close anyway': 'go'}, **ask)
    return Menu(f'Close {name}?', [Row('Close pane', do='close')], facts=about, kinds={'Close pane': 'go'}, **ask)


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
