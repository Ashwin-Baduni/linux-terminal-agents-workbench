#!/usr/bin/env python3
"""Draw the README's animated demos: workspace.svg (the right-click menu), relay.svg (four agents in one relay)
and colours.svg (the colour key).

  python3 docs/media/make_demos.py

Each animated demo is a list of frames, shown one after another with CSS steps, so GitHub's image view plays it
without scripts. The labels and strip lines are copied from the code: the menu rows from
payload/workspace/menu.py, the strip lines and colours from payload/agents/bin/agent-pair (`agent-pair colours`
prints a sample) and the pane labels from payload/workspace/tmux/workspace.conf. Change them here when those change.
"""
from html import escape
from pathlib import Path
import re

HERE = Path(__file__).resolve().parent
MONO = "'JetBrains Mono', 'DejaVu Sans Mono', Menlo, Consolas, monospace"
SANS = "Ubuntu, Cantarell, 'Noto Sans', 'Segoe UI', system-ui, sans-serif"
CHAR = 7.8  # JetBrains Mono at 13 px: the advance of one character.

WHITE, GREY, DARK, EDGE = '#e4e4e4', '#9698a8', '#6c7086', '#2f2f2f'
BLUE, GREEN, RED, AMBER, ROSE = '#89b4fa', '#a6e3a1', '#ff5555', '#f9e2af', '#ff91c8'
ROLE = {'orchestrator': '#cba6f7', 'researcher': '#6cf3dc', 'auditor': '#f5c451', 'coder': '#ffa891', 'you': ROSE}
STATE = {'Working': BLUE, 'Active': BLUE, 'Starting': BLUE, 'Finished': GREEN, 'Ready': GREY, 'Paused': AMBER,
         'Needs you': RED}
DOT = {'Working': '🔵 Working', 'Finished': '🟢 Finished', 'Ready': '⚪ Ready', 'Paused': '🟡 Paused'}


def mono(x, y, spans, size=13, anchor=None, cls=None):
    """A line of monospace text from (text, colour) spans."""
    inner = ''.join(f'<tspan fill="{c}">{escape(t)}</tspan>' for t, c in spans)
    extra = (f' text-anchor="{anchor}"' if anchor else '') + (f' class="{cls}"' if cls else '')
    return f'<text x="{x}" y="{y}" font-family="{MONO}" font-size="{size}"{extra}>{inner}</text>'


def sans(x, y, text, colour=WHITE, size=13, anchor=None, weight=None):
    extra = (f' text-anchor="{anchor}"' if anchor else '') + (f' style="font-weight:{weight}"' if weight else '')
    return (f'<text x="{x}" y="{y}" font-family="{SANS}" font-size="{size}" fill="{colour}"{extra}>'
            f'{escape(text)}</text>')


def width(spans, size=13):
    return sum(len(t) for t, _ in spans) * CHAR * size / 13


# The palette on every word, as payload/workspace/palette.py paints it: role words in any form, "you" (not "your
# request"), and times or wait lengths in blue. you=False where "you" is one agent to another (a passed-on message).
WORD = re.compile(r"\b(?P<role>(?:orchestrator|researcher|auditor|coder)(?:s|'s|s')?)\b"
                  r"|\b(?P<you>you(?:rs?)?)\b(?! request)"
                  r"|\b(?P<time>\d{1,2}:\d{2}(?::\d{2})?|\d+(?:\.\d+)?[ -]?(?:seconds?|minutes?|hours?|days?)|\d+[hm])\b",
                  re.I)


def paint(text, base, you=True):
    """[(text, colour)] for one string: each role word, "you" and time in its colour, the rest in base."""
    spans, at = [], 0
    for match in WORD.finditer(text):
        if match['you'] and not you:
            continue
        if match['role']:
            colour = next(c for r, c in ROLE.items() if match['role'].lower().startswith(r))
        else:
            colour = ROSE if match['you'] else BLUE
        spans += [(text[at:match.start()], base), (match.group(), colour)]
        at = match.end()
    return [(t, c) for t, c in spans + [(text[at:], base)] if t]


def sans_spans(x, y, spans, size=13, anchor=None):
    inner = ''.join(f'<tspan fill="{c}">{escape(t)}</tspan>' for t, c in spans)
    extra = f' text-anchor="{anchor}"' if anchor else ''
    return f'<text x="{x}" y="{y}" font-family="{SANS}" font-size="{size}"{extra}>{inner}</text>'


def label(x, y, spans):
    """A pane label sitting on its border line, as tmux draws it (black behind the words)."""
    return (f'<rect x="{x - 6}" y="{y - 19}" width="{width(spans) + 12:.0f}" height="20" fill="#000000"/>'
            + mono(x, y, spans))


def animate(frames, total_width, total_height, title, poster):
    """frames: [(seconds, svg)]; poster: the frame shown when motion is reduced."""
    total = sum(seconds for seconds, _ in frames)
    css, groups, start = [], [], 0.0
    for number, (seconds, body) in enumerate(frames):
        a, b = 100 * start / total, 100 * (start + seconds) / total
        if number == 0:
            steps = f'0%{{opacity:1}}{b:.3f}%{{opacity:0}}100%{{opacity:0}}'
        elif number == len(frames) - 1:
            steps = f'0%{{opacity:0}}{a:.3f}%{{opacity:1}}100%{{opacity:1}}'
        else:
            steps = f'0%{{opacity:0}}{a:.3f}%{{opacity:1}}{b:.3f}%{{opacity:0}}100%{{opacity:0}}'
        css.append(f'@keyframes f{number}{{{steps}}}\n.f{number}{{opacity:0;animation:f{number} {total:.1f}s '
                   f'steps(1,end) infinite}}')
        groups.append(f'<g class="f{number}">{body}</g>')
        start += seconds
    css.append('@media (prefers-reduced-motion: reduce){*{animation:none!important}'
               f'.f{poster}{{opacity:1!important}}}}')
    return frame_svg(total_width, total_height, title, '\n'.join(css), '\n'.join(groups))


def frame_svg(w, h, title, css, body, static=''):
    return (f'<svg xmlns="http://www.w3.org/2000/svg" width="{w}" height="{h}" viewBox="0 0 {w} {h}" '
            f'xml:space="preserve" role="img" aria-label="{escape(title)}">\n<title>{escape(title)}</title>\n'
            f'<style>\ntext{{font-weight:700;white-space:pre}}\n{css}\n</style>\n'
            f'<rect x="0.5" y="0.5" width="{w - 1}" height="{h - 1}" rx="12" fill="#000000" stroke="{EDGE}"/>\n'
            f'{static}{body}\n</svg>\n')


# --- workspace.svg: the right-click menu, then one decision per step in a centred dialog ---------------------------
FIRST_LIST = [('Open src/app.js', True), ('Paste', True), ('Copy everything', True), None,
              ('Agents', True), ('Pairing agents', True), ('Split', True), ('Window view', True), ('Output', True),
              ('Files', True), ('Resources', True), ('Workspace', True), None, ('Close pane', True)]


def workspace_base(labels):
    """Directory on the left and four agent panes; labels: {agent number: [(text, colour)] after its name}."""
    out = [sans(500, 24, 'Workspace 1 — ~/projects/demo-site — 🔵 Working · ⚪ Ready · ⚪ Ready · ⚪ Ready',
                anchor='middle'),
           f'<line x1="0" y1="36" x2="1000" y2="36" stroke="{EDGE}"/>',
           f'<line x1="250" y1="62" x2="250" y2="469" stroke="{EDGE}"/>',
           f'<line x1="625" y1="62" x2="625" y2="469" stroke="{EDGE}"/>',
           f'<line x1="0" y1="62" x2="250" y2="62" stroke="{EDGE}"/>',
           '<line x1="250" y1="62" x2="625" y2="62" stroke="#ffffff" stroke-width="3"/>',
           f'<line x1="625" y1="62" x2="1000" y2="62" stroke="{EDGE}"/>',
           f'<line x1="250" y1="266" x2="1000" y2="266" stroke="{EDGE}"/>',
           label(16, 67, [('Directory', WHITE)]),
           mono(16, 93, [('~/projects/demo-site', WHITE)])]
    for row, (name, colour) in enumerate([('src/', BLUE), ('docs/', BLUE), ('tests/', BLUE), ('index.html', WHITE),
                                          ('package.json', WHITE), ('README.md', WHITE), ('styles.css', WHITE)]):
        out.append(mono(18, 130 + 26 * row, [(name, colour)]))
    for x, w, text, colour in ((16, 44, '↑ Up', GREEN), (80, 84, '⋯ Actions', ROSE), (172, 68, '✕ Close', AMBER)):
        out.append(f'<rect x="{x}" y="436" width="{w}" height="20" fill="#1c1c1c"/>'
                   f'<text x="{x + 6}" y="451" font-family="{MONO}" font-size="12" fill="{colour}">{text}</text>')
    places = {1: (266, 67), 2: (641, 67), 3: (266, 271), 4: (641, 271)}
    for number, (x, y) in places.items():
        out.append(label(x, y, [(f'Agent {number}', WHITE), *labels[number]]))
    out.append(mono(266, 102, [('✻ Updating the header…', WHITE), (' (esc to interrupt)', GREY)]))
    out.append(mono(266, 126, [('  ⎿ edited src/app.js', GREY)]))
    for x, y in ((641, 102), (266, 306), (641, 306)):
        out.append(mono(x, y, [('›', GREY)]))
    return '\n'.join(out)


def first_list(hover):
    """The first list as tmux draws it at the pointer: the pane's name on top, rows, separators."""
    x, y, w = 330, 84, 250
    rows, top = [], y + 46
    for item in FIRST_LIST:
        if item is None:
            rows.append(f'<line x1="{x + 8}" y1="{top - 6}" x2="{x + w - 8}" y2="{top - 6}" stroke="{EDGE}"/>')
            top += 10
            continue
        text, _ = item
        lit = text == hover
        if lit:
            rows.append(f'<rect x="{x + 4}" y="{top - 15}" width="{w - 8}" height="20" rx="4" fill="#1c1c1c"/>')
        rows.append(mono(x + 14, top, [(text, ROSE if lit else WHITE)]))
        top += 22
    height = top - y - 6
    return (f'<rect x="{x}" y="{y}" width="{w}" height="{height}" rx="10" fill="#000000" stroke="{GREY}"/>'
            + mono(x + w / 2, y + 20, [('Agent 1', WHITE)], anchor='middle') + ''.join(rows))


SANS_CHAR = 7.0   # Ubuntu at 13 px: a generous width of one character, so a wrapped line never runs past the box


def trail_lines(trail, width):
    """The steps so far, wrapped at their own ' / ' so each line fits width pixels."""
    lines = []
    for part in trail.split(' / ') if trail else []:
        joined = f'{lines[-1]} / {part}' if lines else part
        if lines and len(joined) * SANS_CHAR <= width:
            lines[-1] = joined
        else:
            if lines:
                lines[-1] += ' /'
            lines.append(part)
    return lines


def dialog(title, trail, rows, chosen):
    """One step in the middle of the screen, as menu.dialogs() shows it: the steps so far on top (none at the first
    step, whose title says it), wrapped inside the box; the choices; Cancel, Choose and Back."""
    x, y, w = 250, 78, 500
    lines = trail_lines(trail, w - 48)
    top = y + 50 + (22 * len(lines) + 6 if lines else 0)   # the list, below the title and the lines of the path
    list_h = 36 * len(rows)
    h = top - y + list_h + 72
    out = ['<rect x="0" y="37" width="1000" height="432" fill="#000000" fill-opacity="0.55"/>',
           f'<rect x="{x}.5" y="{y}.5" width="{w}" height="{h}" rx="16" fill="#000000" stroke="{EDGE}"/>',
           sans_spans(x + w / 2, y + 34, paint(title, WHITE), size=15, anchor='middle')]
    out += [sans_spans(x + 24, y + 62 + 22 * n, paint(line, GREY)) for n, line in enumerate(lines)]
    out.append(f'<rect x="{x + 24}.5" y="{top}.5" width="{w - 48}" height="{list_h}" rx="10" fill="none" '
               f'stroke="{EDGE}"/>')
    for number, text in enumerate(rows):
        row = top + 2 + 36 * number
        if text == chosen:
            # The chosen row: the stylesheet's clearer fill, no bar (decision: chosen-row-fill).
            out.append(f'<rect x="{x + 26}" y="{row}" width="{w - 52}" height="32" fill="#2a2a2a"/>')
        out.append(sans(x + 40, row + 21, text, colour=ROSE if text == chosen else WHITE, size=14))
    out.append(buttons(x + 24, top + 18 + list_h, w - 48, ('Cancel', 'Choose', 'Back')))
    return '\n'.join(out)


# Dialog buttons by what they do (palette.button_kind and the dialog stylesheet): dark, white words, a faint edge in
# the colour of what they do: amber holds back (Cancel, No, Close, Keep), green says yes (New, Create, OK, Yes), plain
# goes back (Back, Other), blue is the action the box offers. Rose only under the pointer, which these pictures omit.
# Purple (the orchestrator's) edges Pin and Unpin in the Workspaces list, where no role names show.
BUTTON_EDGE = {'hold': AMBER, 'yes': GREEN, 'plain': None, 'go': BLUE, 'pin': ROLE['orchestrator']}
BUTTON_WORDS = {'hold': ('cancel', 'no', 'close', 'keep'), 'yes': ('new', 'create', 'yes', 'ok'), 'plain': ('back', 'other'),
                'pin': ('pin', 'unpin')}


def buttons(left, top, span, labels):
    """A dialog's answer buttons in the order the Workspace's own dialog places them: Cancel, the main one, extras."""
    out, size = [], (span - 10 * (len(labels) - 1)) / len(labels)
    for number, text in enumerate(labels):
        kind = next((k for k, words in BUTTON_WORDS.items() if text.lower().split()[0] in words), 'go')
        edge = BUTTON_EDGE[kind]
        stroke = f'stroke="{edge}" stroke-opacity="0.42"' if edge else f'stroke="{EDGE}"'
        x = left + number * (size + 10)
        out.append(f'<rect x="{x:.1f}" y="{top}" width="{size:.1f}" height="36" rx="10" fill="#0e0e0e" {stroke}/>'
                   + sans(round(x + size / 2, 1), top + 23, text, size=14, anchor='middle'))
    return ''.join(out)


def workspace_svg():
    ready = {n: [(' — ', WHITE), ('Ready', GREY)] for n in (2, 3, 4)}
    labels = {1: [(' — ', WHITE), ('Working', BLUE)], **ready}
    base = workspace_base(labels)
    agents = ['Agent 1 · Claude', 'Agent 2 · Codex', 'Agent 3 · Claude', 'Agent 4 · Codex']
    # The rows and paths of the real menu (menu.pairing_menu(), role_menu(), dialogs()) in the same situation.
    steps = ['Pairing agents', 'Four agents · Orchestrator', 'Four agents · Researcher', 'Four agents · Auditor']
    frames = [
        (2.4, ''),
        (1.3, first_list('Open src/app.js')),
        (1.0, first_list('Agents')),
        (1.6, first_list('Pairing agents')),
        (2.4, dialog(steps[0], '', ['Pair two agents', 'Pair three agents', 'Pair four agents', 'New pair window',
                                    'When all relays finish'], 'Pair four agents')),
        (2.4, dialog(steps[1], ' / '.join(steps[:2]), agents, 'Agent 1 · Claude')),
        (2.4, dialog(steps[2], ' / '.join(steps[:3]), agents[1:], 'Agent 2 · Codex')),
        (3.2, dialog(steps[3], ' / '.join(steps[:4]), agents[2:], 'Agent 3 · Claude')),
    ]
    title = 'The workspace: right-click for the first list, then one choice per step in a dialog'
    svg = animate(frames, 1000, 470, title, poster=3)
    return svg.replace('<g class="f0">', base + '\n<g class="f0">', 1)


# --- workspaces.svg: the Workspaces list ---------------------------------------------------------------------------
# restore.workspace_list(): open ones first ("Active" blue, the window's number white), then the closed ones the
# counting rule keeps, by age, the whole age in one colour: green under a day, coral from "1 day ago" on, dates too
# (last_used, active_label). A pinned row has the shipped star in front of its name; the fourth button reads Unpin on
# it and Pin on the others (decision: workspaces-kept-and-pinned).
WORKSPACES = [(True, 'demo-site', [('Active', BLUE), (' · Workspace 2', WHITE)], '~/projects'),
              (False, 'notes', [('Active', BLUE), (' · Workspace 1', WHITE)], '~/projects'),
              (False, 'demo-site', [('2 hours ago', GREEN)], '~/projects'),
              (True, 'dotfiles', [('1 day ago', ROLE['coder'])], '~'),
              (False, 'recipes-app', [('25 October', ROLE['coder'])], '~/projects')]
HINT = ('Open brings a workspace back as you left it: the same panes, agents and conversations.',
        'Closing its window saves it. A starred workspace is pinned: it stays until you unpin it.')
# The star as shipped: the polygon and stroke of payload/workspace/pinned-star.svg, one shape for both.
STAR_SVG = (HERE.parents[1] / 'payload/workspace/pinned-star.svg').read_text()
STAR = re.search(r'<polygon\b[^>]*/>', STAR_SVG).group(0)


def star(left, top):
    """The pinned star in its 16 x 16 slot, its top left corner at (left, top); a transform on the polygon itself, as a
    nested group would end a frame's group early for anything that reads the frames."""
    return STAR.replace('<polygon', f'<polygon transform="translate({left} {top})"', 1)


def workspaces_frame(selected):
    out = [sans(380, 36, 'Workspaces', size=15, anchor='middle')]
    for number, line in enumerate(HINT):
        out.append(sans_spans(24, 62 + 18 * number, paint(line, GREY)))
    out.append(f'<rect x="24.5" y="98.5" width="711" height="180" rx="10" fill="none" stroke="{EDGE}"/>')
    for number, (pinned, name, last, folder) in enumerate(WORKSPACES):
        top = 100 + 36 * number
        lit = number == selected
        if lit:
            # The chosen row: the stylesheet's clearer fill, no bar (decision: chosen-row-fill).
            out.append(f'<rect x="26" y="{top}" width="708" height="32" fill="#2a2a2a"/>')
        plain = ROSE if lit else WHITE  # A selected row's plain words turn rose; coloured cells keep their colour.
        if pinned:
            out.append(star(40, top + 8))   # gold on the chosen row too
        out.append(sans(64, top + 21, name, colour=plain, size=14))
        out.append(sans_spans(330, top + 21, [(t, plain if c == WHITE else c) for t, c in last], size=14))
        out.append(sans(560, top + 21, folder, colour=plain, size=14))
    out.append(buttons(24, 302, 712, ('Cancel', 'Open', 'New', 'Unpin' if WORKSPACES[selected][0] else 'Pin')))
    return '\n'.join(out)


def workspaces_svg():
    frames = [(2.0, workspaces_frame(number)) for number in range(len(WORKSPACES))]
    title = 'The Workspaces list: open workspaces, then the last seven closed, a gold star on each pinned one, each age in one colour'
    return animate(frames, 760, 360, title, poster=0).replace('rx="12"', 'rx="16"', 1)


# --- relay.svg: four agents in one relay ---------------------------------------------------------------------------
MEMBERS = [('orchestrator', 1), ('researcher', 2), ('auditor', 3), ('coder', 4)]
WORK = {'orchestrator': '✻ Planning the exports…', 'researcher': '✻ Comparing export libraries…',
        'auditor': '✻ Reviewing plan v1…', 'coder': '✻ Adding the CSV export…'}


def who(name):
    return [(name, ROLE.get(name.lower(), WHITE))]


def passed(time, sender, receiver, kind, size, message):
    """A message the relay passed on: who → whom · what · size · its first words."""
    room = 120 - len(f'{time}  {sender} → {receiver} · {kind} · {size} chars · ')
    shown = message if len(message) <= room else message[:room - 1] + '…'
    return [[(time, BLUE), ('  ', WHITE), *who(sender), (' → ', WHITE), *who(receiver), (' · ', WHITE),
             *paint(f'{kind} · {size} chars', GREY), (' · ', WHITE), *paint(shown, DARK, you=False)]]


def said(time, text, colour=WHITE, detail=None, wrap=False):
    first = [(time, BLUE), ('  ', WHITE), *paint(text, colour)]
    if detail and not wrap:
        return [first + [(' · ', WHITE), *paint(detail, GREY)]]
    return [first] + ([[('     ', WHITE), (' · ', WHITE), *paint(detail, GREY)]] if detail else [])


def relay_frame(states, relay_state, flag, lines):
    title = 'Workspace 1 — ~/projects/demo-site — ' + ' · '.join(DOT[states[role]] for role, _ in MEMBERS)
    out = [sans(500, 24, title, anchor='middle')]
    places = {'orchestrator': (16, 67), 'researcher': (516, 67), 'auditor': (16, 177), 'coder': (516, 177)}
    for role, number in MEMBERS:
        x, y = places[role]
        state = states[role]
        out.append(label(x, y, [(f'{role.title()} 1', ROLE[role]), (f' · Agent {number}', WHITE), (' — ', WHITE),
                                (state, STATE[state])]))
        out.append(mono(x, y + 35, [(WORK[role], WHITE), (' (esc to interrupt)', GREY)] if state == 'Working'
                        else [('›', GREY)]))
    strip = [('Relay 1 · ', WHITE)]
    for number, (role, agent) in enumerate(MEMBERS):
        strip += ([(' → ', WHITE)] if number else []) + [(f'Agent {agent}', ROLE[role])]
    strip += [(' — ', WHITE), (relay_state, STATE[relay_state])]
    if flag:
        strip += [(' · ', WHITE), *paint(flag, AMBER)]  # Its clock time blue, like every time.
    out.append(label(16, 287, strip))
    for row, spans in enumerate(lines[-7:]):
        out.append(mono(16, 316 + 22 * row, spans))
    return '\n'.join(out)


def relay_svg():
    static = '\n'.join([f'<line x1="0" y1="36" x2="1000" y2="36" stroke="{EDGE}"/>',
                        f'<line x1="0" y1="62" x2="1000" y2="62" stroke="{EDGE}"/>',
                        f'<line x1="0" y1="172" x2="1000" y2="172" stroke="{EDGE}"/>',
                        f'<line x1="500" y1="62" x2="500" y2="282" stroke="{EDGE}"/>',
                        '<line x1="0" y1="282" x2="1000" y2="282" stroke="#ffffff" stroke-width="3"/>'])
    ready = {role: 'Ready' for role, _ in MEMBERS}
    lines = said('21:00', 'All four are ready: the task goes to the orchestrator.')
    frames = [(2.6, relay_frame(ready, 'Ready', '', lines))]

    def step(seconds, states, new, relay_state='Active', flag=''):
        lines.extend(new)
        frames.append((seconds, relay_frame({**ready, **states}, relay_state, flag, list(lines))))

    # Version 3 of the four-agent rules: what the strip names is the message's kind ('the task', 'request', 'plan')
    # or the policy's own words for it ('reply to your request #12', 'result of plan #14').
    step(2.6, {'orchestrator': 'Working'},
         passed('21:00', 'You', 'Orchestrator', 'the task', '412', 'Add a CSV and a PDF export to the reports page.'))
    step(2.6, {'orchestrator': 'Finished', 'researcher': 'Working'},
         passed('21:04', 'Orchestrator', 'Researcher', 'request', '1,206',
                'Which export formats do people ask for, and which PDF library fits what we already use?'))
    step(2.6, {'orchestrator': 'Working', 'researcher': 'Finished'},
         passed('21:19', 'Researcher', 'Orchestrator', 'reply to your request #12', '2,318',
                'CSV first, then PDF. The PDF library already in the project covers tables and page breaks.'))
    step(2.6, {'orchestrator': 'Finished', 'researcher': 'Finished', 'auditor': 'Working'},
         passed('21:31', 'Orchestrator', 'Auditor', 'plan', '3,140',
                'Three steps, each with its own test. Step 1 is the CSV export.'))
    step(2.6, {'orchestrator': 'Finished', 'researcher': 'Finished', 'auditor': 'Finished', 'coder': 'Working'},
         passed('21:33', 'Auditor', 'Coder', 'request', '702', 'Step 1: add the CSV export and a test for each column.')
         + said('21:35', 'The PC shuts down once every pair is done', AMBER,
                'on for every pair; a 15-minute warning first, which you can cancel'),
         flag='⏻ PC off when done')
    step(3.0, {'orchestrator': 'Finished', 'researcher': 'Finished', 'auditor': 'Finished', 'coder': 'Working'},
         said('22:40', 'Paused', AMBER, 'checkpoint queued for the coder'),
         relay_state='Paused', flag='⏻ PC off when done')
    step(2.4, {'orchestrator': 'Finished', 'researcher': 'Finished', 'auditor': 'Finished', 'coder': 'Working'},
         said('22:52', 'Resumed', GREEN, 'no messages queued'), flag='⏻ PC off when done')
    step(2.6, {'orchestrator': 'Working', 'researcher': 'Finished', 'auditor': 'Finished', 'coder': 'Finished'},
         passed('02:10', 'Auditor', 'Orchestrator', 'result of plan #14', '2,060',
                'All three steps pass review; both exports match the reports page.'), flag='⏻ PC off when done')
    step(5.0, {'orchestrator': 'Finished', 'researcher': 'Finished', 'auditor': 'Finished', 'coder': 'Finished'},
         said('02:14', '✓ Finished: the orchestrator ended the relay with PAIR-DONE.', GREEN)
         + said('02:14', 'The PC shuts down at 02:29', AMBER,
                'to keep it on: Keep the PC on in the notification, or right-click → Pairing agents → Relay controls',
                wrap=True),
         relay_state='Finished', flag='⏻ PC off at 02:29')
    title = 'Four agents in one relay: orchestrator, researcher, auditor and coder, with the relay strip below'
    svg = animate(frames, 1000, 480, title, poster=5)
    return svg.replace('<g class="f0">', static + '\n<g class="f0">', 1)


# --- colours.svg: the colour key -----------------------------------------------------------------------------------
KEY = [('Orchestrator', ROLE['orchestrator'], 'the orchestrating agent, wherever it is named'),
       ('Coder', ROLE['coder'], 'the coding agent, and copies older than an hour'),
       ('Researcher', ROLE['researcher'], 'the researcher, in a relay of three or four'),
       ('Auditor', ROLE['auditor'], 'the auditor, in a relay of four'),
       ('You', ROSE, 'you, the chosen row, and a button under the pointer'),
       ('Working · time', BLUE, 'running with nothing needed, every time, and a blue edge on Open, Choose and Send '
                                'at rest'),
       ('Finished', GREEN, 'done, and copies from the last 15 minutes'),
       ('Needs you', RED, 'says what it waits on you for'),
       ('Shutdown · Paused', AMBER, 'turning the PC off, and a paused relay'),
       ('White', WHITE, 'what is happening, and names'),
       ('Grey', GREY, 'the particulars, and Ready'),
       ('Dark grey', DARK, 'the message passed on, and hints')]


def colours_svg():
    out = []
    for number, (name, colour, meaning) in enumerate(KEY):
        x, y = 24 + 440 * (number % 2), 26 + 58 * (number // 2)
        out.append(f'<rect x="{x}" y="{y}" width="34" height="34" rx="6" fill="{colour}"/>')
        out.append(f'<text x="{x + 48}" y="{y + 15}" font-family="{MONO}" font-size="14" fill="{colour}">'
                   f'{escape(name)}<tspan fill="{DARK}" font-weight="400" font-size="12">  {colour}</tspan></text>')
        lines = ['']
        for word in meaning.split():   # a meaning longer than its column wraps to a second line
            joined = f'{lines[-1]} {word}'.strip()
            if lines[-1] and len(joined) * SANS_CHAR > 400:
                lines.append(word)
            else:
                lines[-1] = joined
        for n, line in enumerate(lines):
            out.append(sans(x + 48, y + 32 + 14 * n, line, colour=GREY, weight=400))
    rows = (len(KEY) + 1) // 2
    return frame_svg(900, 30 + 58 * rows, 'The colour key: one meaning for each colour', '', '\n'.join(out))


if __name__ == '__main__':
    for name, build in (('workspace.svg', workspace_svg), ('workspaces.svg', workspaces_svg), ('relay.svg', relay_svg),
                        ('colours.svg', colours_svg)):
        (HERE / name).write_text(build())
        print('wrote', HERE / name)
