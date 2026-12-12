"""tmux layout strings as trees: read one, drop panes from it, and write it back with tmux's checksum."""
from __future__ import annotations

import re


LAYOUT_CELL = re.compile(r'(\d+)x(\d+),(\d+),(\d+)')
LAYOUT_ID = re.compile(r',(\d+)(?![\dx])')


def parse_layout(text):
    """A tmux layout string as a tree: a pane is {w, h, x, y, id}; a split has kind ('{' side by side,
    '[' stacked) and cells instead of an id."""
    body = text.split(',', 1)[1] if ',' in text else ''
    position = 0

    def cell():
        nonlocal position
        match = LAYOUT_CELL.match(body, position)
        if not match:
            raise ValueError('Unreadable layout: ' + text)
        node = dict(zip('whxy', map(int, match.groups())))
        position = match.end()
        if body[position:position + 1] in ('{', '['):
            node['kind'], node['cells'] = body[position], []
            while True:
                position += 1  # Past the opening bracket, then past each comma.
                node['cells'].append(cell())
                if body[position:position + 1] != ',':
                    break
            if body[position:position + 1] != ('}' if node['kind'] == '{' else ']'):
                raise ValueError('Unreadable layout: ' + text)
            position += 1
        else:
            match = LAYOUT_ID.match(body, position)
            if not match:
                raise ValueError('Unreadable layout: ' + text)
            node['id'] = int(match[1])
            position = match.end()
        return node

    root = cell()
    if position != len(body):
        raise ValueError('Unreadable layout: ' + text)
    return root


def leaves(node):
    return [node] if 'cells' not in node else [leaf for cell in node['cells'] for leaf in leaves(cell)]


def grow(node, axis, amount):
    """Lengthen a cell along w or h; inside it, the last column (or row) along that way takes the change."""
    node[axis] += amount
    if 'cells' in node:
        along = (node['kind'] == '{') == (axis == 'w')
        for cell in node['cells'][-1:] if along else node['cells']:
            grow(cell, axis, amount)


def prune(node, drop):
    """The layout without the panes whose ids are in drop, each one's room going to its neighbour."""
    if 'cells' not in node:
        return None if node['id'] in drop else node
    axis = 'w' if node['kind'] == '{' else 'h'
    kept, spare = [], 0
    for original in node['cells']:
        cell = prune(original, drop)
        if cell is None:
            if kept:
                grow(kept[-1], axis, original[axis] + 1)
            else:
                spare += original[axis] + 1
        else:
            if spare:
                grow(cell, axis, spare)
                spare = 0
            kept.append(cell)
    if not kept:
        return None
    if len(kept) == 1:
        only = kept[0]
        grow(only, 'w', node['w'] - only['w'])
        grow(only, 'h', node['h'] - only['h'])
        return only
    cells = []
    for cell in kept:  # Splits the same way nested in each other read as one.
        cells += cell['cells'] if cell.get('kind') == node['kind'] else [cell]
    return {'w': node['w'], 'h': node['h'], 'x': node['x'], 'y': node['y'], 'kind': node['kind'], 'cells': cells}


def layout_text(node):
    """The tree as a tmux layout string, positions worked out again, with tmux's checksum."""
    def place(n, x, y):
        n['x'], n['y'] = x, y
        for cell in n.get('cells', []):
            place(cell, x, y)
            if n['kind'] == '{':
                x += cell['w'] + 1
            else:
                y += cell['h'] + 1

    def text(n):
        head = f"{n['w']}x{n['h']},{n['x']},{n['y']}"
        if 'cells' not in n:
            return head + ',' + str(n['id'])
        return head + n['kind'] + ','.join(text(c) for c in n['cells']) + ('}' if n['kind'] == '{' else ']')

    place(node, 0, 0)
    body = text(node)
    checksum = 0
    for byte in body.encode():
        checksum = ((checksum >> 1) + ((checksum & 1) << 15) + byte) & 0xFFFF
    return f'{checksum:04x},{body}'
