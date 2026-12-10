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
           f'<line x1="250" y1="62" x2="625" y2="62" stroke="#ffffff" stroke-width="3"/>',
           f'<line x1="625" y1="62" x2="1000" y2="62" stroke="{EDGE}"/>',
           f'<line x1="250" y1="266" x2="1000" y2="266" stroke="{EDGE}"/>',
           label(16, 67, [('Directory', WHITE)]),
           mono(16, 93, [('~/projects/demo-site', WHITE)])]
    for row, (name, colour) in enumerate([('src/', BLUE), ('docs/', BLUE), ('tests/', BLUE), ('index.html', WHITE),
                                          ('package.json', WHITE), ('README.md', WHITE), ('styles.css', WHITE)]):
        out.append(mono(18, 130 + 26 * row, [(name, colour)]))
    for x, w, text, colour in ((16, 44, '↑ Up', GREEN), (80, 84, '⋯ Actions', ROSE), (172, 68, '✕ Close', RED)):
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


def dialog(title, trail, rows, chosen):
    """One step in the middle of the screen: the steps so far on top, the choices, Cancel, Back and Choose."""
    x, y, w = 250, 78, 500
    list_h = 36 * len(rows)
    h = 150 + list_h
    out = [f'<rect x="0" y="37" width="1000" height="432" fill="#000000" fill-opacity="0.55"/>',
           f'<rect x="{x}.5" y="{y}.5" width="{w}" height="{h}" rx="16" fill="#000000" stroke="{EDGE}"/>',
           sans(x + w / 2, y + 34, title, size=15, anchor='middle'),
           sans(x + 24, y + 62, trail, colour=GREY),
           f'<rect x="{x + 24}.5" y="{y + 78}.5" width="{w - 48}" height="{list_h}" rx="10" fill="none" '
           f'stroke="{EDGE}"/>']
    for number, text in enumerate(rows):
        top = y + 80 + 36 * number
        if text == chosen:
            out.append(f'<rect x="{x + 26}" y="{top}" width="{w - 52}" height="32" fill="#1c1c1c"/>'
                       f'<rect x="{x + 26}" y="{top}" width="3" height="32" fill="{ROSE}"/>')
        out.append(sans(x + 40, top + 21, text, colour=ROSE if text == chosen else WHITE, size=14))
    bottom = y + 96 + list_h
    button = (w - 48 - 20) / 3
    for number, (text, main) in enumerate((('Cancel', False), ('Back', False), ('Choose', True))):
        left = x + 24 + number * (button + 10)
        out.append(f'<rect x="{left:.1f}" y="{bottom}" width="{button:.1f}" height="36" rx="10" fill="#0e0e0e" '
                   f'stroke="{ROSE if main else EDGE}"/>'
                   + sans(round(left + button / 2, 1), bottom + 23, text, colour=ROSE if main else WHITE, size=14,
                          anchor='middle'))
    return '\n'.join(out)


def workspace_svg():
    ready = {n: [(' — ', WHITE), ('Ready', GREY)] for n in (2, 3, 4)}
    labels = {1: [(' — ', WHITE), ('Working', BLUE)], **ready}
    base = workspace_base(labels)
    agents = ['Agent 1 · Claude', 'Agent 2 · Codex', 'Agent 3 · Claude', 'Agent 4 · Codex']
    four = 'Pairing agents / Four agents · '
    frames = [
        (2.4, ''),
        (1.3, first_list('Open src/app.js')),
        (1.0, first_list('Agents')),
        (1.6, first_list('Pairing agents')),
        (2.4, dialog('Pairing agents', 'Pairing agents',
                     ['Pair two agents', 'Pair four agents', 'New pair window', 'When all relays finish'],
                     'Pair four agents')),
        (2.4, dialog('Four agents · Orchestrator', four + 'Orchestrator', agents, 'Agent 1 · Claude')),
        (2.4, dialog('Four agents · Researcher', four + 'Orchestrator / Four agents · Researcher', agents[1:],
                     'Agent 2 · Codex')),
        (3.2, dialog('Four agents · Auditor', four + 'Researcher / Four agents · Auditor', agents[2:],
                     'Agent 3 · Claude')),
    ]
    title = 'The workspace: right-click for the first list, then one choice per step in a dialog'
    svg = animate(frames, 1000, 470, title, poster=3)
    return svg.replace('<g class="f0">', base + '\n<g class="f0">', 1)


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
             (f'{kind} · {size} chars', GREY), (' · ', WHITE), (shown, DARK)]]


def said(time, text, colour=WHITE, detail=None, wrap=False):
    first = [(time, BLUE), ('  ', WHITE), (text, colour)]
    if detail and not wrap:
        return [first + [(' · ', WHITE), (detail, GREY)]]
    return [first] + ([[('     ', WHITE), (' · ', WHITE), (detail, GREY)]] if detail else [])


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
        strip += [(' · ', WHITE), (flag, AMBER)]
    out.append(label(16, 287, strip))
    for row, spans in enumerate(lines[-7:]):
        out.append(mono(16, 316 + 22 * row, spans))
    return '\n'.join(out)


def relay_svg():
    static = '\n'.join([f'<line x1="0" y1="36" x2="1000" y2="36" stroke="{EDGE}"/>',
                        f'<line x1="0" y1="62" x2="1000" y2="62" stroke="{EDGE}"/>',
                        f'<line x1="0" y1="172" x2="1000" y2="172" stroke="{EDGE}"/>',
                        f'<line x1="500" y1="62" x2="500" y2="282" stroke="{EDGE}"/>',
                        f'<line x1="0" y1="282" x2="1000" y2="282" stroke="#ffffff" stroke-width="3"/>'])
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
         said('22:40', 'Paused by you', AMBER, 'checkpoint asked from the coder'),
         relay_state='Paused', flag='⏻ PC off when done')
    step(2.4, {'orchestrator': 'Finished', 'researcher': 'Finished', 'auditor': 'Finished', 'coder': 'Working'},
         said('22:52', 'Resumed.'), flag='⏻ PC off when done')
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
       ('Researcher', ROLE['researcher'], 'the researcher, in a relay of four'),
       ('Auditor', ROLE['auditor'], 'the auditor, in a relay of four'),
       ('You', ROSE, 'you, the selected row and the main button'),
       ('Working · time', BLUE, 'running with nothing needed, and every time'),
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
        out.append(sans(x + 48, y + 32, meaning, colour=GREY, weight=400))
    rows = (len(KEY) + 1) // 2
    return frame_svg(900, 30 + 58 * rows, 'The colour key: one meaning for each colour', '', '\n'.join(out))


if __name__ == '__main__':
    for name, build in (('workspace.svg', workspace_svg), ('relay.svg', relay_svg), ('colours.svg', colours_svg)):
        (HERE / name).write_text(build())
        print('wrote', HERE / name)
