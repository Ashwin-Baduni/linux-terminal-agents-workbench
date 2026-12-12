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

from .system import option, run, SELF, spawn, STATE, tmux
from .panes import new_pane, pane, panes
from .dialogs import choose, dialog, info, pick_folder
from .storage import remember
from .transcripts import output_text


def open_file(path, line=None, column=None):
    path = Path(path).resolve()
    if not path.exists():
        raise ValueError('File not found: ' + str(path))
    if line and path.is_file():
        spawn(['gnome-text-editor', path, f'+{line}:{column or 1}'])
    else:
        spawn(['xdg-open', path])


def parse_reference(word, folder):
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
    return Path(folder, os.path.expanduser(value)).resolve(), line, column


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


def find_file(target, content=False):
    root = Path(pane(target)['root'])
    query = dialog('entry', 'Search project' if content else 'Find file',
                   'Text to find:' if content else 'Part of the file name:')
    if not query:
        return
    if content:
        result = run(['rg', '--json', '--fixed-strings', '--max-count=30', '--', query, '.'],
                     cwd=root, check=False)
        matches = []
        for raw in result.stdout.splitlines():
            item = json.loads(raw)
            if item['type'] == 'match':
                data = item['data']
                name = data['path'].get('text')
                if name:
                    line = data['line_number']
                    matches.append((str(len(matches)), name, str(line), data['lines'].get('text', '').strip()))
                    if len(matches) >= 300:
                        break
        selected = choose('Search results', matches, ('File', 'Line', 'Text')) if matches else None
        if selected is not None:
            entry = matches[int(selected)]
            open_file(root / entry[1], int(entry[2]))
    else:
        result = run(['fdfind', '--type', 'f', '--hidden', '--exclude', '.git', '--fixed-strings',
                      '--', query, '.'], cwd=root, check=False)
        files = result.stdout.splitlines()[:500]
        selected = choose('Files', [(str(i), file) for i, file in enumerate(files)]) if files else None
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


def worktree(target):
    root = git_root(target)
    branch = dialog('entry', 'Separate working folder', 'Name for the new branch:')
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


def pane_output(target, action):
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
        query = dialog('entry', 'Search agent output', 'Text to find:')
        if query is None:
            path.unlink()
            return
        matches = [(str(i), str(i + 1), line) for i, line in enumerate(text.splitlines()) if query.casefold() in line.casefold()]
        selected = choose('Matching output', matches[:300], ('Line', 'Text')) if matches else None
        if selected is None:
            if not matches:
                info('No matches in this agent’s output.')
            path.unlink()
            return
        open_file(path, int(selected) + 1)
    else:
        open_file(path)
