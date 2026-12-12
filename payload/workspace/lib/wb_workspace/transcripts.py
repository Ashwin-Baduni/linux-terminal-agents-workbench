"""An agent's conversation as text: Claude's transcript, Codex's session or server, or the pane itself, for Copy
everything and the output views."""
from __future__ import annotations

import contextlib
import json
from pathlib import Path
import re
import shlex
import subprocess
import time

from .system import home_path, private_agent, tmux
from .appserver import AppServer
from .session_files import CODEX_SESSIONS, open_session_file
from .panes import panes


def extract_item(item):
    kind = item.get('type', '')
    if kind == 'userMessage':
        text = '\n'.join(block.get('text', '') for block in item.get('content', []) if block.get('type') == 'text')
    elif kind == 'agentMessage':
        text = item.get('text', '')
    elif kind == 'commandExecution':
        text = item.get('command', '') + '\n' + (item.get('aggregatedOutput') or '')
    else:
        return ''
    return kind + '\n' + text + '\n\n'


def output_text(target):
    details = next(p for p in panes() if p['pane_id'] == target)
    if details['@workspace_thread']:
        try:
            api = AppServer()
            turns, cursor = [], None
            try:
                for _ in range(100):
                    args = {'threadId': details['@workspace_thread'], 'limit': 100, 'itemsView': 'full'}
                    if cursor:
                        args['cursor'] = cursor
                    result = api.request('thread/turns/list', args)
                    turns += result['data']
                    cursor = result.get('nextCursor')
                    if not cursor:
                        break
                if turns:
                    turns.sort(key=lambda turn: turn.get('startedAt') or 0)
                    return ''.join(extract_item(item) for turn in turns for item in turn.get('items', []))
            finally:
                api.close()
        except (OSError, KeyError, ValueError):
            pass
    transcript = details['@workspace_transcript']
    if transcript and Path(transcript).is_file():
        pieces = []
        with Path(transcript).open() as file:
            for line in file:
                try:
                    message = json.loads(line)
                    if message.get('type') in ('user', 'assistant'):
                        content = message.get('message', {}).get('content', [])
                        text = content if isinstance(content, str) else '\n'.join(c.get('text', '') for c in content if c.get('type') == 'text')
                        if text:
                            pieces.append(message['type'] + '\n' + text + '\n\n')
                except ValueError:
                    continue
        if pieces:
            return ''.join(pieces)
    return tmux('capture-pane', '-p', '-t', target, '-S', '-').stdout


CLAUDE_TOOLS = {'Bash': ('ran', 'command'), 'Read': ('read', 'file_path'), 'Edit': ('edited', 'file_path'),
                'MultiEdit': ('edited', 'file_path'), 'Write': ('wrote', 'file_path'),
                'NotebookEdit': ('edited', 'notebook_path'), 'Grep': ('searched for', 'pattern'),
                'Glob': ('looked for', 'pattern'), 'WebFetch': ('fetched', 'url'),
                'WebSearch': ('searched the web for', 'query'), 'Agent': ('asked an agent to', 'description'),
                'Task': ('asked an agent to', 'description'), 'Skill': ('used the skill', 'skill'),
                'Monitor': ('watched', 'description'), 'TaskStop': ('stopped a background task', '')}
# The agent's own plumbing, not work worth reading about.
HIDDEN_TOOLS = {'ToolSearch'}
# Pasted into Claude Code, a path to an existing image can turn into an attached image and break
# the surrounding lines apart, so tool lines name images by file name only.
IMAGE_FILE = re.compile(r'\.(?:png|jpe?g|gif|webp|bmp|tiff?|heic|avif|svg)$', re.IGNORECASE)
IMAGE_PATH = re.compile(r'(?<![\w.~/-])(?:~|\.{0,2})?/(?:[^\s\'"`/]+/)*([^\s\'"`/]+\.(?:png|jpe?g|gif|webp|bmp|tiff?|heic|avif|svg))\b',
                        re.IGNORECASE)


def tidy(text):
    """Trailing spaces and blank lines at either end removed."""
    lines = [line.rstrip() for line in text.splitlines()]
    while lines and not lines[-1]:
        lines.pop()
    while lines and not lines[0]:
        lines.pop(0)
    return '\n'.join(lines)


def tool_line(verb, detail=''):
    """One line for something the agent did: '  • ran: npm test'."""
    detail = next((line.strip() for line in str(detail or '').splitlines() if line.strip()), '')
    detail = IMAGE_PATH.sub(r'\1', home_path(detail))
    if len(detail) > 160:
        detail = detail[:159] + '…'
    return '  • ' + verb + (': ' + detail if detail else '')


def claude_prompt(text):
    """What the person typed, without Claude Code's wrappers; '' for Claude's own messages."""
    text = re.sub(r'<system-reminder>.*?</system-reminder>', '', text, flags=re.S)
    if re.match(r'\s*<(task-notification|local-command-stdout|local-command-stderr)>', text):
        return ''
    command = re.search(r'<command-name>(.*?)</command-name>', text, re.S)
    if command:
        arguments = re.search(r'<command-args>(.*?)</command-args>', text, re.S)
        return (command[1].strip() + ' ' + (arguments[1].strip() if arguments else '')).strip()
    shell = re.search(r'<bash-input>(.*?)</bash-input>', text, re.S)
    if shell:
        return '! ' + shell[1].strip()
    text = re.sub(r'</?(pasted_content|bash-stdout|bash-stderr)\b[^>]*>', '', text)
    return text.strip()


def claude_conversation(path):
    """[speaker, [text, ...]] entries from a Claude Code transcript, in order."""
    entries, queued, typed = [], [], []

    def add(speaker, text):
        if not text:
            return
        if entries and entries[-1][0] == speaker:
            entries[-1][1].append(text)
        else:
            entries.append([speaker, [text]])

    with Path(path).open(errors='replace') as file:
        for line in file:
            try:
                message = json.loads(line)
            except ValueError:
                continue
            if not isinstance(message, dict) or message.get('isSidechain'):
                continue
            kind = message.get('type')
            if kind == 'system' and message.get('subtype') == 'compact_boundary':
                add('', '(The conversation was compacted here.)')
            elif kind == 'attachment':
                # A message typed while Claude was busy reaches it mid-turn as an attachment.
                item = message.get('attachment') or {}
                if item.get('type') == 'queued_command' and (item.get('origin') or {}).get('kind') == 'human' \
                        and isinstance(item.get('prompt'), str):
                    text = claude_prompt(item['prompt'])
                    if text in typed:
                        typed.remove(text)
                    elif text:
                        queued.append(text)
                        add('You', text)
            elif kind == 'user' and not (message.get('isMeta') or message.get('isCompactSummary')
                                         or message.get('isVisibleInTranscriptOnly')):
                content = message.get('message', {}).get('content')
                blocks = [{'type': 'text', 'text': content}] if isinstance(content, str) else content or []
                parts = [claude_prompt(b.get('text', '')) if b.get('type') == 'text' else
                         '[image]' if b.get('type') == 'image' else '' for b in blocks if isinstance(b, dict)]
                text = '\n'.join(part for part in parts if part)
                if text in queued:
                    queued.remove(text)
                elif text:
                    typed.append(text)
                    add('You', text)
            elif kind == 'assistant':
                for block in message.get('message', {}).get('content') or []:
                    if not isinstance(block, dict):
                        continue
                    if block.get('type') == 'text' and block.get('text', '').strip():
                        add('Claude', block['text'].strip())
                    elif block.get('type') == 'tool_use' and block.get('name') not in HIDDEN_TOOLS:
                        verb, field = CLAUDE_TOOLS.get(block.get('name'), (block.get('name', 'tool'), ''))
                        detail = (block.get('input') or {}).get(field, '') if field else ''
                        if block.get('name') == 'Read' and IMAGE_FILE.search(str(detail)):
                            verb, detail = 'viewed image', Path(str(detail)).name
                        add('Claude', tool_line(verb, detail))
    return entries


def codex_entries(items):
    """[speaker, [text, ...]] entries from Codex conversation items: the Codex server's
    (userMessage, agentMessage, …) or a saved session file's (UserMessage, AgentMessage, …)."""
    entries = []

    def add(speaker, text):
        if text:
            if entries and entries[-1][0] == speaker:
                entries[-1][1].append(text)
            else:
                entries.append([speaker, [text]])

    def texts(content):
        return '\n'.join(block.get('text', '') if block.get('type', '').lower() == 'text' else '[image]'
                         for block in content or [] if isinstance(block, dict)).strip()

    for item in items:
        kind = str(item.get('type', '')).lower()
        if kind == 'usermessage':
            add('You', texts(item.get('content')))
        elif kind == 'agentmessage':
            add('Codex', (item.get('text') or texts(item.get('content'))).strip())
        elif kind == 'commandexecution':
            command = item.get('command', '')
            actions = item.get('commandActions') or []
            if actions and actions[0].get('command'):
                command = actions[0]['command']
            elif isinstance(command, list):
                command = command[2] if len(command) > 2 and command[1] in ('-lc', '-c') else shlex.join(command)
            add('Codex', tool_line('ran', command))
        elif kind == 'filechange':
            changes = item.get('changes') or []
            paths = list(changes) if isinstance(changes, dict) else [c.get('path', '') for c in changes]
            add('Codex', tool_line('edited', ', '.join(home_path(p) for p in paths if p)))
        elif kind == 'websearch':
            add('Codex', tool_line('searched the web for', item.get('query', '')))
        elif kind == 'imageview':
            add('Codex', tool_line('viewed image', Path(item['path']).name if item.get('path') else ''))
        elif kind == 'contextcompaction':
            add('', '(The conversation was compacted here.)')
    return entries


def codex_conversation(details):
    """Entries from the pane's Codex conversation: its saved session file, else the Codex server."""
    thread = details['@workspace_thread']
    files = sorted(CODEX_SESSIONS.glob(f'*/*/*/rollout-*-{thread}.jsonl')) if thread else []
    session = files[-1] if files else open_session_file(details['pane_pid'])
    if session and session.is_file():
        items = []
        with session.open(errors='replace') as file:
            for line in file:
                with contextlib.suppress(ValueError, AttributeError):
                    record = json.loads(line)
                    payload = record.get('payload') or {}
                    if record.get('type') == 'event_msg' and payload.get('type') == 'item_completed':
                        items.append(payload.get('item') or {})
        if items:
            return codex_entries(items)
    if thread:
        with contextlib.suppress(OSError, KeyError, ValueError):
            api = AppServer()
            try:
                turns, cursor = [], None
                for _ in range(100):
                    arguments = {'threadId': thread, 'limit': 100, 'itemsView': 'full'}
                    if cursor:
                        arguments['cursor'] = cursor
                    result = api.request('thread/turns/list', arguments)
                    turns += result['data']
                    cursor = result.get('nextCursor')
                    if not cursor:
                        break
            finally:
                api.close()
            turns.sort(key=lambda turn: turn.get('startedAt') or 0)
            return codex_entries([item for turn in turns for item in turn.get('items', [])])
    return []


def render_conversation(agent, folder, entries):
    lines = [f'Conversation with {agent} in {home_path(folder)} '
             f'(copied {time.strftime("%Y-%m-%d %H:%M")})']
    for speaker, parts in entries:
        lines.append('')
        if speaker:
            lines.append(speaker + ':')
        # A step repeated back to back (the same file read four times) is one line with a count.
        folded = []
        for part in parts:
            if folded and part.startswith('  • ') and folded[-1][0] == part:
                folded[-1][1] += 1
            else:
                folded.append([part, 1])
        for index, (part, times) in enumerate(folded):
            if times > 1:
                part += f' (×{times})'
            if index and not part.startswith('  • '):
                lines.append('')
            lines.append(part)
    return '\n'.join(lines) + '\n'


def copy_everything(target):
    """Right-click → Copy everything: an agent's whole conversation, or a terminal's whole history."""
    details = next((p for p in panes() if p['pane_id'] == target), None)
    if details is None:
        raise ValueError('This pane has closed.')
    agent = details['pane_current_command'] if details['pane_current_command'] in ('claude', 'codex') else \
        private_agent(details['pane_pid'])
    text, note = '', ''
    if agent in ('claude', 'codex'):
        name = agent.title()
        entries = []
        if agent == 'claude' and details['@workspace_transcript'] and Path(details['@workspace_transcript']).is_file():
            entries = claude_conversation(details['@workspace_transcript'])
        elif agent == 'codex':
            entries = codex_conversation(details)
        if entries:
            text = render_conversation(name, details['pane_current_path'], entries)
            messages = sum(1 for speaker, _ in entries if speaker)
            note = f'Copied the whole conversation with {name} ({messages} messages). Paste with Ctrl+V.'
        else:
            note = f'Copied what is on screen: {name}’s full conversation was not found. Paste with Ctrl+V.'
    if not text:
        # Joined lines, so wrapped commands and output paste as they were typed and printed.
        text = tidy(tmux('capture-pane', '-p', '-J', '-t', target, '-S', '-', '-E', '-').stdout)
        if text:
            text += '\n'
            note = note or f'Copied everything in this terminal ({text.count(chr(10))} lines). Paste with Ctrl+V.'
    if not text:
        tmux('display-message', '-d', '3000', '-t', target, 'Nothing to copy yet.', check=False)
        return
    subprocess.run(['wl-copy'], input=text, text=True, check=False, timeout=15,
                   stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    tmux('display-message', '-d', '4000', '-t', target, note, check=False)
