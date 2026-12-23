#!/usr/bin/env python3
"""The views deck (docs/views): it still matches the code, it publishes nothing of the machine that built it, its
builder cannot be driven outside its own stage, a safety problem fails the build, every surface of the inventory has a
slide or a recorded reason, every view names the code that produced it, and the page stays one self-contained file under
the publication limit.

Run: tests/run.py views (about two minutes: build.py --check rebuilds the tmux views, the relay texts, the version 4
runs, the menu explorer's record, the clipboard words and the installed memory in a scratch home of its own, once for
this checkout and once for a copy with six producers changed; no screen is used)."""
import base64
import hashlib
import html
from html.parser import HTMLParser
import io
import json
import os
from pathlib import Path
import re
import secrets
import shutil
import subprocess
import sys
import tempfile
import time
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import support  # noqa: E402

HOME = support.home()   # the staged home, never the real one
REPO = support.REPO
VIEWS = REPO / 'docs/views'
LIMIT = 1_000_000       # scripts/check-public.py rejects a larger tracked file
TIMEOUT = 900
STATE_LINE = re.compile(r'^VIEWS-BUILD-STATE: (\S+)$', re.M)
# The fixtures the System usage and Agent jobs tabs are built on (build.py FIXTURE): a sample machine.
FIXTURE_CPUS, FIXTURE_LOAD, FIXTURE_UPTIME = 4, '0.42 0.37 0.30', '3 days, 04:12:09'
FIXTURE_CLOCK = 'Thu Jan  1 21:46:00 2026'


def run_build(*args, repo=REPO, env=None, timeout=TIMEOUT):
    """build.py with these arguments. On a timeout the builder is killed before its own cleanup runs: the failure
    carries the report of build.py --cleanup STATE for the state file it announced (what still runs and what remains;
    the report stops and removes nothing) and how that report exited. A timed-out build is a failure either way."""
    env = env or {key: value for key, value in os.environ.items() if key not in ('DISPLAY', 'TMUX', 'TMUX_PANE')}
    builder = repo / 'docs/views/build.py'
    try:
        done = subprocess.run([sys.executable, str(builder), *args], env=env, capture_output=True, text=True,
                              timeout=timeout, stdin=subprocess.DEVNULL)
    except subprocess.TimeoutExpired as expired:
        said = expired.stdout or ''
        said = said.decode(errors='replace') if isinstance(said, bytes) else said
        cleanups = []
        for state in STATE_LINE.findall(said):
            try:
                cleaned = subprocess.run([sys.executable, str(builder), '--cleanup', state], env=env, capture_output=True,
                                         text=True, timeout=120, stdin=subprocess.DEVNULL)
                cleanups.append(f'cleanup report of {state}: exit {cleaned.returncode}:\n'
                                f'{(cleaned.stdout + cleaned.stderr).strip()[-2500:]}')
            except subprocess.TimeoutExpired:
                cleanups.append(f'cleanup report of {state}: did not finish in 120 s')
        raise AssertionError(f'build.py {" ".join(args)} took over {timeout} s. '
                             + ('\n'.join(cleanups) if cleanups else 'It announced no state file: nothing to report.')
                             + f'\nIts output:\n{said[-3000:]}') from expired
    return done.returncode, done.stdout + done.stderr


def process_identity(pid):
    """A running process as the builder records one: its pid, its start time (field 22 of /proc/<pid>/stat) and its
    command line."""
    stat = Path(f'/proc/{pid}/stat').read_text()
    start = int(stat[stat.rindex(')') + 2:].split()[19])
    cmdline = [os.fsdecode(part) for part in Path(f'/proc/{pid}/cmdline').read_bytes().split(b'\0')[:-1]]
    return {'pid': pid, 'start': start, 'cmdline': cmdline}


def started(args, name, **kw):
    """A process started with args, once its command line shows name first (after its exec)."""
    process = subprocess.Popen(args, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, **kw)
    deadline = time.monotonic() + 10
    while time.monotonic() < deadline:
        try:
            if process_identity(process.pid)['cmdline'][:1] == [name]:
                return process
        except (OSError, IndexError, ValueError):
            pass
        time.sleep(0.05)
    process.kill()
    process.wait()
    raise AssertionError(f'{args} never showed {name!r} as its command')


def ended_identity():
    """The identity a process had before it ended: a builder that is gone."""
    process = started(['sleep', '600'], 'sleep')
    identity = process_identity(process.pid)
    process.kill()
    process.wait()
    return identity


def stop_all(processes):
    for process in processes:
        if process.poll() is None:
            process.kill()
        process.wait()


def scratch_of_a_build(build=None):
    """A folder like a build's scratch folder: in the system temporary folder, named after its build id."""
    build = build or secrets.token_hex(8)
    return build, Path(tempfile.mkdtemp(prefix=f'views-{build}-', dir=support.scratch_root()))


def fake_stage(base):
    """A stage like a build's, for the helpers' refusals: a scratch folder named after a build id holding its record, a
    marked scratch home staged from this checkout, and the environment a helper of that build gets. Returns (build id,
    scratch, home, environment)."""
    build = secrets.token_hex(8)
    scratch = Path(tempfile.mkdtemp(prefix=f'views-{build}-'))
    home = scratch / 'home'
    home.mkdir()
    (home / '.workbench-stage.json').write_text(json.dumps({'repository': str(REPO)}))
    (scratch / 'tmux').mkdir()
    socket = f'views-{build[:6]}'
    (scratch / 'views-build.json').write_text(json.dumps({'format': 2, 'build': build, 'scratch': str(scratch),
                                                          'home': str(home), 'sockets': [socket], 'xvfb': None}))
    env = dict(base, HOME=str(home), WORKBENCH_STAGE=str(home), VIEWS_BUILD_SCRATCH=str(scratch), VIEWS_BUILD_ID=build,
               TMUX_TMPDIR=str(scratch / 'tmux'), WORKSPACE_TMUX_SOCKET=socket, XDG_RUNTIME_DIR=str(scratch))
    env.pop('WAYLAND_DISPLAY', None)
    return build, scratch, home, env


def interrupted_record(build, scratch, **values):
    return dict({'format': 2, 'build': build, 'scratch': str(scratch), 'home': str(scratch / 'home'),
                 'builder': ended_identity(), 'tmux_tmpdir': str(scratch / 'test-safety/tmux'),
                 'sockets': [f'views-{build[:6]}{end}' for end in ('', '-o', '-s')], 'xvfb': None}, **values)


def pre_text(page, label):
    """The words of the terminal capture shown with this label (its <pre aria-label=...>), tags removed."""
    found = re.search(r'<pre class="term[^"]*" role="[a-z]+" aria-label="' + re.escape(label) + r'"[^>]*>(.*?)</pre>', page,
                      re.S)
    if not found:
        raise AssertionError(f'no capture labelled {label!r} in the page')
    return html.unescape(re.sub(r'<[^>]+>', '', found[1]))


def menu_rows(whole, border):
    """The rows of the menu whose top border is border, read from a full capture: a row is text between two │ exactly
    as wide, in terminal cells, as the space inside the border (pane borders use │ too, never at that width)."""
    cells = load_build().cell_width
    inner = sum(map(cells, border)) - 2
    return [segment.strip() for line in whole.split('\n') for segment in line.split('│')[1:-1]
            if segment.strip() and sum(map(cells, segment)) == inner]


class LiveRows(HTMLParser):
    """The live rows of a captured menu (<span class="mr" ...>): each one's attributes and its words, inner spans and
    all."""

    def __init__(self):
        super().__init__()
        self.rows, self.depth = [], 0

    def handle_starttag(self, tag, attrs):
        attrs = dict(attrs)
        if self.depth:
            self.depth += tag == 'span'
        elif tag == 'span' and 'mr' in (attrs.get('class') or '').split():
            self.rows.append([attrs, ''])
            self.depth = 1

    def handle_endtag(self, tag):
        if self.depth and tag == 'span':
            self.depth -= 1

    def handle_data(self, data):
        if self.depth:
            self.rows[-1][1] += data


def live_rows(part):
    parser = LiveRows()
    parser.feed(part)
    return [(attrs, words.strip()) for attrs, words in parser.rows]


def slide_html(page, slide_id):
    found = re.search(r'<section class="slide[^"]*" id="' + re.escape(slide_id) + r'".*?</section>', page, re.S)
    if not found:
        raise AssertionError(f'no slide {slide_id!r}')
    return found[0]


class Deck(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.record = json.loads((VIEWS / 'views.json').read_text())
        cls.page = (VIEWS / 'index.html').read_text()

    def test_the_page_is_one_file_under_the_publication_limit(self):
        size = (VIEWS / 'index.html').stat().st_size
        self.assertLess(size, LIMIT)
        self.assertEqual(size, self.record['bytes'], 'views.json was written with a different page: rebuild both')

    def test_the_page_is_bound_to_its_record(self):
        """A same-size edit of the page is still a different page."""
        self.assertEqual(hashlib.sha256((VIEWS / 'index.html').read_bytes()).hexdigest(), self.record.get('html_sha256'))

    def test_the_page_loads_nothing_from_elsewhere(self):
        self.assertNotRegex(self.page, r'''(?:src|href)\s*=\s*["']?(?:https?:)?//''')
        self.assertNotIn('<link', self.page)
        self.assertNotIn('@import', self.page)

    def test_every_surface_has_a_slide_or_a_reason(self):
        slides = {slide['id'] for slide in self.record['slides']}
        self.assertGreaterEqual(len(self.record['inventory']), 40)
        for item in self.record['inventory']:
            with self.subTest(item=item['id']):
                self.assertTrue(item.get('slides') or item.get('excluded'), 'neither a slide nor a reason')
                self.assertEqual([s for s in item.get('slides', []) if s not in slides], [])

    def test_every_slide_is_in_the_page_and_every_view_names_its_producer_and_inputs(self):
        inputs = self.record.get('inputs', {})
        for slide in self.record['slides']:
            with self.subTest(slide=slide['id']):
                self.assertIn(f'id="{slide["id"]}"', self.page)
                for view in slide['views']:
                    found = self.record['views'].get(view)
                    self.assertIsNotNone(found, f'{view} is not in views.json')
                    self.assertIn(found['kind'], ('capture', 'rendered'))
                    self.assertTrue(found['producer'].strip())
                    self.assertTrue(found.get('inputs'), f'{view} names no input files')
                    self.assertEqual([g for g in found['inputs'] if g not in inputs], [])

    def test_the_owners_list_is_covered(self):
        """The views asked for: the terminal with one agent, the Workspace with 1 to 4 agents, the menus and dialogs, the
        relay of two, three and four (animated), the briefs, the chain and its words, the relay tabs, the memory folder,
        the clipboard and the colours."""
        slides = {slide['id'] for slide in self.record['slides']}
        for wanted in ('plain-terminal', 'workspace-1', 'workspace-2', 'workspace-3', 'workspace-4', 'right-click',
                       'explorer', 'pair-path', 'four-path', 'buttons', 'hover', 'select', 'relay-architecture',
                       'relay-sequence', 'default-protocol', 'pair-animated', 'four-animated', 'briefs-pair',
                       'briefs-four', 'chain', 'words', 'v4-pair-animated', 'v4-four-animated', 'v4-three-animated',
                       'v4-briefs',
                       'v4-briefs-four', 'v4-relay-line', 'v4-again', 'v4-start', 'v4-end', 'v4-chain-pair',
                       'v4-chain-four', 'v4-words', 'relay-folder', 'installed', 'relay-tabs', 'memory', 'clipboard',
                       'colours'):
            self.assertIn(wanted, slides)
        self.assertEqual(self.page.count('class="anim '), 5,
                         'the relay of two and of four, legacy and version 4, and the three of version 4, animated')
        for word in ('PAIR-REQUEST', 'PAIR-REPLY', 'PAIR-FYI', 'PAIR-WAIT', 'PAIR-NOTHING', 'PAIR-ACCEPT',
                     'PAIR-HANDOFF', 'PAIR-RESULT'):
            self.assertRegex(self.page, rf'<code>[^<]*{word}', f'{word} is not shown in use')

    def test_every_menu_is_cropped_large_enough_to_read(self):
        """A menu on a whole 160-column screen, shrunk into half a slide, cannot be read: each menu slide shows its
        captures cropped to the whole menu box and the text around it. The menu's title and every one of its rows,
        read from the full capture recorded in views.json, must be inside the crop."""
        for slide_id, views in (('plain-terminal', (('menu-solo', 'its right-click menu'), ('menu-solo-close', 'the Close step'))),
                                ('right-click', (('menu-first', 'the first list'),
                                                 ('menu-hover', 'the pointer on Pairing agents'))),
                                ('right-click-elsewhere', (('menu-directory', 'the Directory first list'),
                                                           ('menu-relay', 'the relay strip first list')))):
            part = slide_html(self.page, slide_id)
            for view, label in views:
                with self.subTest(slide=slide_id, view=view):
                    crop = pre_text(part, label)
                    lines = crop.split('\n')
                    self.assertLessEqual(max(map(len, lines)), 80, 'wider than a cropped menu')
                    self.assertLessEqual(len(lines), 32, 'taller than a cropped menu')
                    top, bottom = re.search(r'╭[^╮\n]*╮', crop), re.search(r'╰─*╯', crop)
                    self.assertTrue(top and bottom, 'the crop does not hold a whole menu box')
                    self.assertEqual(len(top[0]), len(bottom[0]), 'the top and bottom of the box differ in width')
                    whole = '\n'.join(self.record['facts']['views'][view]['labels'])
                    border = re.search(r'╭[^╮\n]*╮', whole)[0]
                    title = re.search(r'╭─+ (.+?) ─+╮', border)[1]
                    rows = menu_rows(whole, border)
                    self.assertGreaterEqual(len(rows), 2, f'no menu rows found in the full {view} capture')
                    for wanted in [title] + rows:
                        self.assertIn(wanted, crop)
                    self.assertRegex(part, r'<figure class="screen[^"]*\bzoom\b[^"]*">(?:(?!</figure>).)*aria-label="'
                                     + re.escape(label) + '"', re.S)

    def test_terminal_views_stay_readable_on_a_phone(self):
        """On a phone a whole screen scrolls sideways at a readable size instead of shrinking to specks, and a cropped
        menu gets a larger minimum."""
        phone = re.search(r'@media \(max-width:760px\)\{(.*?)\n@media print', self.page, re.S)[1]
        self.assertIn('.body>.screen .term{font-size:8px}', phone)
        self.assertIn('.screen.zoom .term,.cols2 .screen.zoom .term{font-size:max(10px,2.6vw)}', phone)
        self.assertRegex(self.page, r'\.screen\{[^}]*overflow:auto[^}]*max-width:100%')

    def test_the_relay_tabs_share_one_slide_each_tab_a_whole_panel(self):
        """The relay's four tabs are one slide: a strip of their tmux window names switches between their captures, one
        at a time, each at full width (two whole screens side by side are too small to read)."""
        part = slide_html(self.page, 'relay-tabs')
        tabs = re.findall(r'<button type="button" role="tab" id="tab-([a-z-]+)"[^>]*>([^<]+)</button>', part)
        self.assertEqual([cid for cid, _ in tabs], ['tab-log', 'tab-conversation', 'tab-usage', 'tab-jobs'])
        self.assertEqual([name for _, name in tabs], [window for _, window in load_build().TAB_WINDOWS])
        self.assertIn('role="tablist"', part)
        self.assertEqual(part.count('aria-selected="true"'), 1)
        self.assertEqual(len(re.findall(r'class="tabp on"', part)), 1)
        slide = next(s for s in self.record['slides'] if s['id'] == 'relay-tabs')
        for cid, label in (('tab-log', 'Relay log'), ('tab-conversation', 'Conversation'), ('tab-usage', 'System usage'),
                           ('tab-jobs', 'Agent jobs')):
            with self.subTest(tab=cid):
                panel = re.search(r'<div class="tabp[^"]*" role="tabpanel" id="tabp-' + cid + r'".*?</figure></div>', part,
                                  re.S)
                self.assertIsNotNone(panel, 'no panel')
                self.assertIn(f'aria-label="{label}"', panel[0])
                self.assertNotIn('class="cols2', panel[0])
                self.assertIn(cid, slide['views'])
                self.assertEqual(self.record['views'][cid]['kind'], 'capture')
        for gone in ('tab-log', 'tab-conversation', 'tab-usage', 'tab-jobs'):
            self.assertNotIn(gone, [s['id'] for s in self.record['slides']], 'a tab still has a slide of its own')

    def test_the_slide_count_is_the_pages_own(self):
        """The title slide's count, the sections of the page and views.json's slides agree, each slide once."""
        count = len(re.findall(r'<section class="slide', self.page))
        self.assertEqual(count, len(self.record['slides']))
        self.assertEqual(len({s['id'] for s in self.record['slides']}), count)
        self.assertIn(f'in {count} slides', self.page)

    def test_every_chapter_four_dialog_is_drawn_live(self):
        """Each photographed dialog of chapter 4 is drawn live beside its photograph, from a spec the page holds (a menu
        step: its place, a path the place has and a row of it; or a recorded dialog), with a Live / Photo switch and the
        stylesheet's hooks for a row under the pointer, the selected row and a button under the pointer. Each live view
        is in views.json as rendered, with its producer."""
        data = self.explorer()
        contexts = {c['id']: c for c in data['contexts']}
        css = ''.join(re.findall(r'<style>(.*?)</style>', self.page, re.S))
        for slide_id in ('buttons', 'hover', 'select', 'workspaces', 'needs-you', 'new-pair'):
            part = slide_html(self.page, slide_id)
            figures = re.findall(r'<figure class="dlg[^"]*".*?</figure>', part, re.S)
            self.assertGreaterEqual(len(figures), 2, slide_id)
            for figure in figures:
                with self.subTest(slide=slide_id, figure=figure[:90]):
                    self.assertRegex(figure, r'^<figure class="dlg live" data-live="')
                    ref = json.loads(html.unescape(re.search(r'data-live="([^"]+)"', figure)[1]))
                    if 's' in ref:
                        step = data['steps'][contexts[ref['s']]['paths'][ref['p']]]
                        self.assertLess(ref['i'], len(step['r']))
                        self.assertNotIn('f', step, 'a live step is a later step, not the first list')
                    else:
                        self.assertLess(ref['d'], len(data['dialogs']))
                    self.assertIn('data-v="live"', figure)
                    self.assertIn('data-v="photo"', figure)
                    self.assertRegex(figure, r'<div class="lv" tabindex="0" role="group"')
                    self.assertRegex(figure, r'<img (?:id="img-[^"]+" )?alt="[^"]+" width="\d+"')
            slide = next(s for s in self.record['slides'] if s['id'] == slide_id)
            live = [view for view in slide['views'] if view.startswith('live-')]
            self.assertTrue(live)
            for view in live:
                self.assertEqual(self.record['views'][view]['kind'], 'rendered')
                self.assertIn('recorded', self.record['views'][view]['producer'])
        for hook in ('.xd .xl .row:hover{', '.xd .xl .row.sel{', '.xd .xb button:hover{', '.js .dlg.live>img{display:none}',
                     '.js .dlg.live.photo>img{display:block}', '.js .dlg.live.photo .lv{display:none}'):
            self.assertIn(hook, css)
        self.assertIn("document.querySelectorAll('.dlg.live')", self.page)
        self.assertEqual(sorted(data['forms']),
                         ['new-pair-window', 'new-pair-window-coder', 'new-pair-window-task', 'question'])
        steps = [data['dialogs'][data['forms'][name]]
                 for name in ('new-pair-window', 'new-pair-window-coder', 'new-pair-window-task')]
        self.assertEqual([[label for label, _ in step['b']] for step in steps],
                         [['Cancel', 'Choose'], ['Back', 'Choose'], ['Back', 'Start pair']])
        self.assertEqual([len(step.get('r', [])) for step in steps], [2, 2, 0])
        question = data['dialogs'][data['forms']['question']]
        self.assertEqual([label for label, _ in question['b']], ['Keep the relay', 'Unpair'])

    def test_the_menu_slides_carry_live_rows_built_from_the_code(self):
        """The zoomed menus of chapters 1 and 3 are live: each row tmux drew is a row the code built, in order. A
        Workspace menu's rows are menu.py's first list for its explorer place, and a click opens the explorer at that
        row; a faint row is not live. The plain terminal's rows are agent-terminal.conf's display-menu rows, and a click
        says what the row runs."""
        data = self.explorer()
        contexts = {c['id']: c for c in data['contexts']}
        first, close = load_build().solo_menus()[:2]
        cases = (('plain-terminal', 'its right-click menu', first), ('plain-terminal', 'the Close step', close),
                 ('right-click', 'the first list', 'agent2'), ('right-click-elsewhere', 'the Directory first list', 'directory'),
                 ('right-click-elsewhere', 'the relay strip first list', 'strip4'))
        for slide_id, label, source in cases:
            with self.subTest(menu=label):
                part = slide_html(self.page, slide_id)
                pre = re.search(r'<pre class="term live" role="group" aria-label="' + re.escape(label)
                                + r'" tabindex="0">.*?</pre>', part, re.S)
                self.assertIsNotNone(pre, 'the menu is not live')
                rows = live_rows(pre[0])
                if isinstance(source, str):
                    built = [(i, row) for i, row in enumerate(data['steps'][contexts[source]['paths']['.']]['r'])
                             if row is not None]
                    self.assertEqual([words for _, words in rows],
                                     [html.unescape(re.sub(r'<[^>]+>', '', row[0])) for _, row in built])
                    for (attrs, words), (i, row) in zip(rows, built):
                        if row[3]:
                            self.assertIn('dim', attrs['class'].split())
                            self.assertNotIn('data-go', attrs)
                        else:
                            self.assertEqual(attrs.get('data-go'), f'{source} {i}', words)
                else:
                    built = [row for row in source['rows'] if row]
                    self.assertEqual(len(rows), len(built))
                    for (attrs, words), (name, key, _) in zip(rows, built):
                        self.assertTrue(words.startswith(name) and words.endswith(f'({key})'), words)
                        self.assertTrue(attrs.get('data-says'), words)
        self.assertIn("document.querySelectorAll('pre.term.live')", self.page)
        css = ''.join(re.findall(r'<style>(.*?)</style>', self.page, re.S))
        rose = support_palette_rose()
        self.assertRegex(css, r'\.term \.mr:not\(\.dim\):hover,\.term \.mr\.on\{background:[^;]+;color:' + re.escape(rose))

    def test_the_page_script_uses_nothing_firefox_lacks(self):
        """The deck is read in Firefox: its scripts use no API only Chromium-based browsers have, and no key code a
        browser may not send. tests/views/browser_check.py drives every click and key path in headless Firefox and
        Chromium; it needs Playwright, so it runs by hand after a build."""
        scripts = ''.join(re.findall(r'<script>(.*?)</script>', self.page, re.S))
        self.assertTrue(scripts)
        for api in (r'scrollIntoViewIfNeeded', r'userAgentData', r'\bwebkit[A-Z]\w*', r'document\.all\b', r'createShadowRoot',
                    r'\b(?:e|ev|event)\.path\b', r'\.keyCode\b', r'\.which\b', r'\.srcElement\b', r'showModalDialog'):
            with self.subTest(api=api):
                self.assertNotRegex(scripts, api)
        checker = (Path(__file__).resolve().parent / 'browser_check.py').read_text()
        for wanted in ("'firefox'", 'live_dialogs', 'live_menus', 'tabs', 'walks', 'deck_navigation', 'explorer'):
            self.assertIn(wanted, checker)

    # --- nothing of the build machine ---------------------------------------------------------------------------------
    def test_the_usage_and_jobs_tabs_show_the_fixture_machine_only(self):
        """Every meter, the load, the uptime and every clock in these tabs come from fixtures: if a live reading of the
        machine that built the page got through, the fixture values would not be there."""
        usage, jobs = pre_text(self.page, 'System usage'), pre_text(self.page, 'Agent jobs')
        meters = re.findall(r'^\s*(\d+)\[', usage, re.M)
        self.assertEqual(sorted(set(map(int, meters))), list(range(FIXTURE_CPUS)), 'CPU meters other than the fixture')
        if (os.cpu_count() or 0) != FIXTURE_CPUS:
            self.assertNotIn(f'{(os.cpu_count() or 1) - 1}[', usage, "this machine's CPU count")
        self.assertIn(f'Load average: {FIXTURE_LOAD}', usage)
        self.assertEqual(len(re.findall(r'Load average: ', usage)), 1)
        self.assertIn(f'Uptime: {FIXTURE_UPTIME}', usage)
        for text in (usage, jobs):
            for clock in re.findall(r'\b\d\d:\d\d:\d\d\b', text):
                self.assertIn(clock, (FIXTURE_CLOCK.split()[3], FIXTURE_UPTIME.split()[-1]), 'a live clock time')
        self.assertIn(FIXTURE_CLOCK, jobs)
        self.assertIn(f'agent-budget {FIXTURE_CLOCK.split()[3]}', jobs)

    # --- the slides say what the UI does ---------------------------------------------------------------------------
    def test_the_memory_slide_shows_the_installed_tree(self):
        """~/ai-memory as an installation leaves it: no template-only files, and global/ and projects/ empty."""
        cards = re.findall(r'<div class="card"><h3>(.*?)</h3>(.*?)</div>', slide_html(self.page, 'memory'), re.S)
        inside = {html.unescape(title): html.unescape(re.sub(r'<[^>]+>', ' ', body)) for title, body in cards
                  if html.unescape(title).startswith('~/ai-memory/')}
        listed = ' '.join(inside.values())
        for absent in ('CLAUDE.md', 'AGENTS-reference.md', 'managed-block.md', 'README.md'):
            self.assertNotIn(absent, ' '.join(inside.get(t, '') for t in ('~/ai-memory/', '~/ai-memory/global/',
                                                                            '~/ai-memory/projects/')))
        self.assertIn('MEMORY.md', listed)
        self.assertIn('repo-visibility.md', listed)
        for folder in ('global/', 'projects/'):
            self.assertIn('empty', inside[f'~/ai-memory/{folder}'])
        for folder in ('rules/', 'relay-controls/'):
            self.assertIn(f'~/ai-memory/{folder}', inside)
        tree = self.record['facts']['memory']['tree']
        self.assertIn('MEMORY.md', tree)
        self.assertIn('global/', tree)
        self.assertNotIn('managed-block.md', ' '.join(tree))

    def test_the_pair_slide_does_not_claim_every_reply_goes_to_the_other_agent(self):
        slide = html.unescape(re.sub(r'<[^>]+>', ' ', slide_html(self.page, 'pair-animated')))
        self.assertNotIn('every reply goes to the other agent', slide)
        self.assertRegex(slide, r'(?i)instruction')
        self.assertRegex(slide, r'(?i)report')

    def test_every_hovered_button_is_rose(self):
        """A picture captioned as a button under the pointer shows the palette's rose (all buttons are rose on hover)."""
        from PIL import Image
        rose = tuple(int(support_palette_rose()[i:i + 2], 16) for i in (1, 3, 5))
        shots = re.findall(r'<img (?:id="[^"]*" )?alt="([^"]*under the pointer[^"]*)"[^>]*src="data:image/png;base64,'
                           r'([^"]+)"', self.page)
        self.assertGreaterEqual(len(shots), 3)
        for alt, data in shots:
            with self.subTest(picture=alt):
                image = Image.open(io.BytesIO(base64.b64decode(data))).convert('RGB')
                # Only the answer buttons, the dialog's bottom strip: rose words in its text ("asks you") do not count.
                # A detail captioned as the button row is that strip already (build.py PHOTO_DETAIL).
                buttons = image if 'button row' in alt else image.crop((0, int(image.height * 0.8), image.width, image.height))
                raw = buttons.tobytes()
                close = sum(1 for i in range(0, len(raw), 3)
                            if sum((a - b) ** 2 for a, b in zip(raw[i:i + 3], rose)) < 40 ** 2)
                self.assertGreater(close, 40, f'{alt}: no rose button')

    # --- the menu explorer, the relay of version 4, the diagrams --------------------------------------------------------
    def explorer(self):
        found = re.search(r'<script type="application/json" id="xdata">(.*?)</script>', self.page, re.S)
        self.assertIsNotNone(found, 'the explorer data is not in the page')
        packed = json.loads(found[1].replace('<\\/', '</'))
        mark = '\u00a4'

        def unpacked(shared, value):   # the page's own unpacking (decision: views-deck-packing), written again here
            if isinstance(value, str):
                if value.startswith(mark):
                    cut = value.index(';')
                    return shared[int(value[1:cut])] + value[cut + 1:]
                return value
            if isinstance(value, list):
                return [unpacked(shared, item) for item in value]
            if isinstance(value, dict):
                return {key: unpacked(shared, item) for key, item in value.items()}
            return value
        return unpacked(unpacked(packed.get('R') or [], packed['S']), packed['D'])

    def test_the_explorer_data_holds_each_repeated_text_once(self):
        """Packing is lossless and earns its place: every shared text is used at least twice, and no text of the
        unpacked data still carries the mark."""
        found = re.search(r'<script type="application/json" id="xdata">(.*?)</script>', self.page, re.S)
        raw = found[1].replace('<\\/', '</')
        packed = json.loads(raw)
        # Two levels: the data refers to 'S', and the shared texts to 'R'.
        for level, refers in (('S', json.dumps(packed['D'], ensure_ascii=False)),
                              ('R', json.dumps(packed['S'], ensure_ascii=False))):
            for number, text in enumerate(packed.get(level) or []):
                with self.subTest(level=level, shared=text[:40]):
                    self.assertGreaterEqual(refers.count(f'\u00a4{number};'), 2)
        self.assertNotIn('\u00a4', json.dumps(self.explorer(), ensure_ascii=False))

    def test_every_explorer_path_has_a_target(self):
        """Every row of every step leads somewhere the page holds: a row that goes on names a step of its context, a
        row that acts names its recorded outcome, and every outcome, dialog and sentence it names is there. Every
        reachable menu step is in views.json's inventory with the clicks that reach it."""
        data = self.explorer()
        self.assertEqual(len(data['contexts']), 6)
        steps, dialogs, targets, words = data['steps'], data['dialogs'], data['targets'], data['words']
        for context in data['contexts']:
            with self.subTest(context=context['id']):
                self.assertIn('.', context['paths'])
                for path, index in context['paths'].items():
                    step = steps[index]
                    rows = [row for row in step['r'] if row is not None and not (step.get('f') and row[3])]
                    self.assertTrue(rows, f'{path}: a step with no row to click')
                    for row in rows:
                        go, action = row[1], row[2]
                        self.assertTrue(go or action, f'{path}: a row that leads nowhere')
                        if go:
                            self.assertIn(go, context['paths'], f'{path}: {go} is not a step of this context')
                        if action:
                            self.assertIn(action, context['targets'], f'{path}: {action} has no recorded outcome')
                    if not step.get('f'):
                        labels = [label for label, _ in step['b']]
                        self.assertTrue(labels, f'{path}: no buttons')
                        # one way out: Back on a box reached through another, else Cancel, never both
                        self.assertEqual('Back' in labels, step['k'] is not None, path)
                        self.assertFalse({'Cancel', 'Back'} <= set(labels), path)
                for action, index in context['targets'].items():
                    target = targets[index]
                    self.assertLess(target['x'], len(words))
                    self.assertTrue(all(0 <= d < len(dialogs) for d in target.get('d', [])), action)
                    self.assertTrue(target.get('d') or target.get('c') or target.get('w'), f'{action} shows nothing')
        menus = self.record['menus']
        self.assertEqual(len(menus), sum(len(c['paths']) for c in data['contexts']))
        for menu in menus:
            self.assertEqual(menu['clicks'][0], 'right-click')
            self.assertNotIn('(not reached from the first list)', menu['clicks'], menu)
        self.assertEqual(sorted(data['guides']), ['four', 'pair'])

    def test_destructive_rows_stop_at_their_record(self):
        """Close, quit and end are shown up to what they would run, recorded and never run: the outcome names the
        command or call, and no recorded call ran (the stand-in answers %99 for a new pane, which nothing real has)."""
        data = self.explorer()
        agent = next(c for c in data['contexts'] if c['id'] == 'agent4')
        member = next(c for c in data['contexts'] if c['id'] == 'member4')
        close = data['targets'][agent['targets']['close']]
        self.assertTrue(any('kill-pane' in call for call in close['w']), close)
        end = data['targets'][member['targets']['relay/end']]
        self.assertTrue(any(' end ' in command for command in end['c']), end)
        quit_ = data['targets'][agent['targets']['quit']]
        self.assertTrue(any('close_session' in call for call in quit_['w']), quit_)
        join = [data['targets'][i] for action, i in agent['targets'].items() if action.startswith('four-start/')]
        self.assertTrue(join and all(any(' join --task ' in c for c in t['c']) for t in join))
        self.assertTrue(any(action.startswith('pair-start/n~') for action in agent['targets']), 'no fresh agent')
        self.assertTrue(any(re.fullmatch(r'pair-start/%\d+/%\d+', action) for action in agent['targets']),
                        'no joining of running agents')

    def test_the_hover_and_selected_colours_are_the_palettes_rose(self):
        """In the replicas a first-list row under the pointer, the selected row of a dialog and a button under the
        pointer are the palette's rose (palette.ROLES['you']), as menu-selected-style and the dialog stylesheet make
        them; a dialog row under the pointer only greys."""
        rose = support_palette_rose()
        css = re.search(r'<style>(.*?)</style>', self.page, re.S)[1]
        self.assertRegex(css, r'\.xm \.row:not\(\.dim\):hover,\.xm \.row\.pulse\{background:[^;]+;color:'
                         + re.escape(rose) + ';')
        # The chosen row of a dialog (decision: chosen-row-fill): the stylesheet's own fill and rose, no bar; a guided
        # click on a dialog row draws no mark (the row is already the chosen one, and the note says it).
        sheet = (REPO / 'payload/workspace/dialog-theme/gtk-4.0/gtk.css').read_text()
        fill = re.search(r'columnview > listview > row:selected \{[^}]*background-color:\s*([^;\s]+)', sheet)[1]
        self.assertRegex(css, r'\.xd \.xl \.row\.sel\{background:' + re.escape(fill) + ';color:' + re.escape(rose)
                         + r'\}')
        self.assertNotRegex(css, r'\.xd[^{}]*\.row\.pulse')
        self.assertNotRegex(css, r'\.xd \.xl \.row[^{}]*\{[^}]*(box-shadow|outline)')
        self.assertRegex(css, r'\.xd \.xb button:hover\{background:[^;]+;border-color:' + re.escape(rose) + ';color:'
                         + re.escape(rose) + r'\}')
        hover = re.search(r'\.xd \.xl \.row:hover\{background:([^;}]+)\}', css)[1]
        self.assertNotEqual(hover.lower(), rose.lower())
        look = self.record['facts']['explorer']['look']
        self.assertEqual(look['menu']['sel_fg'], rose)
        self.assertEqual(look['dialog']['row_sel_fg'], rose)
        self.assertEqual(look['dialog']['row_sel_bg'], fill)
        self.assertNotIn('row_sel_bar', look['dialog'])
        self.assertEqual(look['dialog']['hover'], rose)

    def test_handoff_and_result_appear_only_in_the_four(self):
        """The pair's sample chain shows its numbered request and reply, a note, a wait, nothing, and one human reply
        that stays private; HANDOFF and RESULT appear only in the chain of four."""
        pair, four = slide_html(self.page, 'v4-chain-pair'), slide_html(self.page, 'v4-chain-four')
        for word in ('PAIR-HANDOFF', 'PAIR-RESULT'):
            self.assertNotIn(word, pair)
            self.assertIn(word, four)
        for word in ('PAIR-REQUEST', 'PAIR-REPLY', 'PAIR-NOTE', 'PAIR-WAIT', 'PAIR-NOTHING', 'PAIR-DONE'):
            self.assertIn(word, pair)
        self.assertIn('answers you', pair)
        self.assertRegex(pair, r'request #2 · a reply is expected')
        self.assertRegex(pair, r'reply to your request #2')

    def test_the_default_rules_are_read_from_the_code(self):
        """The deck says which rules a new relay runs as selection.DEFAULT_NEW has it: version 4 opt-in while it is
        legacy."""
        source = (REPO / 'payload/agents/lib/wb_relay/selection.py').read_text()
        default = re.search(r"^DEFAULT_NEW = '([^']+)'", source, re.M)[1]
        self.assertEqual(self.record['facts']['v4']['default'], default)
        slide = html.unescape(re.sub(r'<[^>]+>', ' ', slide_html(self.page, 'default-protocol')))
        kicker = next(s['kicker'] for s in self.record['slides'] if s['id'] == 'v4-pair-animated')
        if default == 'legacy':
            self.assertIn('opt-in', slide)
            self.assertIn('agent-pair protocol 4', slide)
            self.assertIn('opt-in', kicker)
        else:
            self.assertIn('the default', kicker)

    def test_the_diagrams_are_archify_renderings_of_their_sources(self):
        """Each diagram in the page is Archify's own SVG, recorded with the digest of the source it was rendered from;
        the sources and the steps file are inputs of --check."""
        import hashlib as hashing
        self.assertIn('docs/views/arch/*.json', load_build().INPUT_GROUPS['arch'])
        for name, source in (('relay-architecture', 'docs/views/arch/relay.architecture.json'),
                             ('request-sequence', 'docs/views/arch/request.sequence.json')):
            with self.subTest(diagram=name):
                record = self.record['arch'][name]
                self.assertEqual(record['source'], source)
                self.assertEqual(record['source_sha256'], hashing.sha256((REPO / source).read_bytes()).hexdigest())
                self.assertEqual(set(record['gates'].values()), {'pass'})
                self.assertIn(source, self.record['inputs']['arch'])
                self.assertIn(f'class="arch arch-{name}', self.page)
                self.assertIn(record['svg'], self.page)
        self.assertIn('docs/views/arch/steps.json', self.record['inputs']['arch'])

    def test_the_relay_folder_comes_from_a_run(self):
        slide = html.unescape(re.sub(r'<[^>]+>', ' ', slide_html(self.page, 'relay-folder')))
        for name in ('config.json', 'status.json', 'events/', 'journal-v4.db', 'controls/', 'notes.md',
                     'conversation.md', 'relay.log'):
            self.assertIn(name, slide)
        layout = html.unescape(re.sub(r'<[^>]+>', ' ', slide_html(self.page, 'installed')))
        for name in ('~/.local/share/workbench/lib/current', 'gen-<digest>', '~/.local/bin/agent-pair', '~/.config/tmux/',
                     '~/.local/state/agent-pair/'):
            self.assertIn(name, layout)

    # --- the builder itself ----------------------------------------------------------------------------------------
    def test_a_helper_refuses_to_run_outside_its_own_stage(self):
        """--inside runs code that loads the staged Workspace and relay: never with a real home, the live socket, a
        destination outside the stage or a screen it did not start."""
        base = {key: value for key, value in os.environ.items() if key not in ('DISPLAY', 'TMUX', 'TMUX_PANE')}
        code, said = run_build('--inside', 'titles', env=base)
        self.assertEqual(code, 2, said)
        self.assertIn('refusing', said)
        build, scratch, home, stage = fake_stage(base)
        socket = stage['WORKSPACE_TMUX_SOCKET']
        processes = []
        try:
            # A relay folder already there, its config a link to a file outside: a helper never writes into it.
            relays = home / '.local/state/agent-pair/pairs'
            taken = relays / 'pair-relay'
            taken.mkdir(parents=True)
            outside = scratch / 'outside.txt'
            outside.write_text('untouched\n')
            (taken / 'config.json').symlink_to(outside)
            # The question helper's display: two environment values that agree are not enough. The server must be the
            # one this build recorded (pid, start time, command line with the display and the build's own cookie file)
            # and hold the display's lock.
            auth = str(scratch / 'x/auth')
            on_screen = dict(stage, DISPLAY=':54321', WORKBENCH_VIRTUAL_DISPLAY=':54321', XAUTHORITY=auth)
            reused = started(['bash', '-c', 'exec -a Xvfb sleep 600'], 'Xvfb')
            mimic = started(['Xvfb', '-c', 'import time; time.sleep(600)', ':54321', '-auth', auth], 'Xvfb',
                            executable=sys.executable)
            processes += [reused, mimic]
            planned = {'display': ':54321', 'lock': '/tmp/.X54321-lock', 'auth': auth}
            was = process_identity(reused.pid)
            stale = {**planned, **was, 'start': was['start'] + 1, 'cmdline': ['Xvfb', ':54321', '-auth', auth]}
            lockless = {**planned, **process_identity(mimic.pid)}
            cases = [('titles', dict(stage, WORKSPACE_TMUX_SOCKET='workspace'), {}, None, 'socket'),
                     ('titles', dict(stage, HOME=str(support.REAL_HOME)), {}, None, 'home'),
                     ('titles', dict(stage, DISPLAY=':54321'), {}, None, 'display'),
                     ('titles', dict(stage, VIEWS_BUILD_ID='f' * 16), {}, None, 'stage'),
                     ('question', dict(stage, DISPLAY=':54321'), {}, None, 'display'),
                     ('question', on_screen, {}, None, 'display'),
                     ('question', on_screen, {}, stale, 'display'),
                     ('question', on_screen, {}, lockless, 'display'),
                     ('fixture', stage, {'dir': str(scratch / 'elsewhere')}, None, 'fixture'),
                     ('fixture', stage, {'dir': str(taken)}, None, 'fixture')]
            for task, env, spec, server, word in cases:
                (scratch / 'views-build.json').write_text(json.dumps({
                    'format': 2, 'build': build, 'scratch': str(scratch), 'home': str(home), 'sockets': [socket],
                    'xvfb': server}))
                with self.subTest(task=task, refusal=word, server=bool(server)):
                    done = subprocess.run([sys.executable, str(VIEWS / 'build.py'), '--inside', task], env=env,
                                          input=json.dumps(spec), capture_output=True, text=True, timeout=60)
                    self.assertEqual(done.returncode, 2, done.stdout + done.stderr)
                    self.assertIn('refusing', done.stderr)
                    self.assertIn(word, done.stderr)
            self.assertFalse((scratch / 'elsewhere').exists())
            self.assertEqual(outside.read_text(), 'untouched\n')
            self.assertEqual(sorted(p.name for p in taken.iterdir()), ['config.json'])
            for process in processes:
                self.assertIsNone(process.poll(), 'a helper signalled a process it did not start')
        finally:
            stop_all(processes)
            shutil.rmtree(scratch, ignore_errors=True)

    def test_a_fixture_is_never_made_through_a_link_in_the_relay_folder_path(self):
        """A staged ancestor of the relay folder that is a link (here ~/.local, leading outside): the fixture helper
        refuses before it makes anything, and nothing appears where the link leads."""
        base = {key: value for key, value in os.environ.items() if key not in ('DISPLAY', 'TMUX', 'TMUX_PANE')}
        build, scratch, home, stage = fake_stage(base)
        try:
            outside = scratch / 'outside'
            outside.mkdir()
            (home / '.local').symlink_to(outside)
            spec = {'dir': str(home / '.local/state/agent-pair/pairs/pair-relay')}
            done = subprocess.run([sys.executable, str(VIEWS / 'build.py'), '--inside', 'fixture'], env=stage,
                                  input=json.dumps(spec), capture_output=True, text=True, timeout=60)
            self.assertEqual(done.returncode, 2, done.stdout + done.stderr)
            self.assertIn('refusing', done.stderr)
            self.assertIn('fixture', done.stderr)
            self.assertEqual(list(outside.iterdir()), [], 'something was made through the link')
        finally:
            shutil.rmtree(scratch, ignore_errors=True)

    def test_fixture_files_are_created_exclusively(self):
        """The relay fixture opens its folder chain without following links (making missing folders through their
        parent's descriptor), makes its own folder new, and writes each file new (O_CREAT|O_EXCL|O_NOFOLLOW): a link
        in the chain, an existing file or a link in a file's place is an error, and a link's target is never written."""
        build = load_build()
        folder = Path(tempfile.mkdtemp(prefix='views-exclusive-'))
        try:
            target = folder / 'target.txt'
            target.write_text('untouched\n')
            elsewhere = folder / 'elsewhere'
            elsewhere.mkdir()
            (folder / 'a').mkdir()
            (folder / 'a/link').symlink_to(elsewhere)
            with self.assertRaises(OSError):
                build.open_chain(folder, ['a', 'link', 'b'])
            self.assertEqual(list(elsewhere.iterdir()), [], 'a folder was made through a link')
            chain = build.open_chain(folder, ['a', 'new', 'deeper'])
            try:
                self.assertTrue((folder / 'a/new/deeper').is_dir())
                descriptor = build.fresh_folder(chain, 'made')
                with self.assertRaises(FileExistsError):
                    build.fresh_folder(chain, 'made')
                os.symlink(str(folder), 'linked', dir_fd=chain)
                with self.assertRaises(FileExistsError):
                    build.fresh_folder(chain, 'linked')
            finally:
                os.close(chain)
            made = folder / 'a/new/deeper/made'
            try:
                build.write_new(descriptor, 'one.json', '{}\n')
                self.assertEqual((made / 'one.json').read_text(), '{}\n')
                self.assertEqual((made / 'one.json').stat().st_mode & 0o777, 0o600)
                with self.assertRaises(FileExistsError):
                    build.write_new(descriptor, 'one.json', 'again\n')
                (made / 'link.json').symlink_to(target)
                with self.assertRaises(FileExistsError):
                    build.write_new(descriptor, 'link.json', 'through the link\n')
            finally:
                os.close(descriptor)
            self.assertEqual(target.read_text(), 'untouched\n')
        finally:
            shutil.rmtree(folder, ignore_errors=True)

    def test_the_state_record_is_replaced_never_rewritten_in_place(self):
        """An interruption while the record is written leaves the previous record whole: a new record is written to a
        temporary file, flushed to disk, then renamed over the old one."""
        build = load_build()
        folder = Path(tempfile.mkdtemp(prefix='views-record-'))
        try:
            path = folder / 'views-build.json'
            build.write_record(path, {'step': 1})
            first = path.stat().st_ino
            build.write_record(path, {'step': 2})
            self.assertNotEqual(path.stat().st_ino, first, 'the record was rewritten in place')
            with self.assertRaises(TypeError):
                build.write_record(path, {'step': object()})
            self.assertEqual(json.loads(path.read_text()), {'step': 2})
            self.assertEqual(sorted(p.name for p in folder.iterdir()), ['views-build.json'])
        finally:
            shutil.rmtree(folder, ignore_errors=True)

    @unittest.skipUnless(shutil.which('Xvfb') and shutil.which('xdotool'), 'needs Xvfb and xdotool')
    def test_the_display_is_recorded_before_it_starts_and_owned_after(self):
        """The build records its display (number, lock file, cookie file) before it starts Xvfb, and Xvfb carries the
        build's id from its first moment, so an interrupted build's server is always found. Once it runs, the record
        names its pid, start time and command line, and only that server counts as the build's display."""
        build = load_build()
        wrapper_folder = Path(tempfile.mkdtemp(prefix='views-xvfb-'))
        wrapper = wrapper_folder / 'Xvfb'
        wrapper.write_text('#!/bin/sh\n# What the record says at the moment the server starts, then the real server.\n'
                           'cp "$VIEWS_BUILD_SCRATCH/views-build.json" "$VIEWS_BUILD_SCRATCH/seen-at-launch.json"\n'
                           'echo "$VIEWS_BUILD_ID" > "$VIEWS_BUILD_SCRATCH/id-at-launch"\n'
                           f'exec {shutil.which("Xvfb")} "$@"\n')
        wrapper.chmod(0o755)
        stage = None
        try:
            stage = build.Stage()
            stage.start_display(program=str(wrapper))
            seen = json.loads((stage.scratch / 'seen-at-launch.json').read_text())
            self.assertEqual((stage.scratch / 'id-at-launch').read_text().strip(), stage.build)
            planned = seen['xvfb']
            self.assertEqual(planned['display'], stage.display)
            self.assertEqual(planned['lock'], f'/tmp/.X{stage.display[1:]}-lock')
            self.assertEqual(planned['auth'], str(stage.scratch / 'x/auth'))
            self.assertIsNone(planned['pid'])
            record = json.loads(stage.state.read_text())
            server = record['xvfb']
            self.assertEqual(server['pid'], stage.xvfb.pid)
            self.assertEqual(process_identity(server['pid']), {k: server[k] for k in ('pid', 'start', 'cmdline')})
            self.assertIn('-auth', server['cmdline'])
            environ = {key: value for key, value in stage.env.items() if key != 'WAYLAND_DISPLAY'}
            environ.update(DISPLAY=stage.display, WORKBENCH_VIRTUAL_DISPLAY=stage.display, XAUTHORITY=server['auth'])
            self.assertIsNone(build.display_problem(stage.scratch, server, environ))
            self.assertIsNotNone(build.display_problem(stage.scratch, dict(server, start=server['start'] + 1), environ))
            self.assertIsNotNone(build.display_problem(stage.scratch, server, dict(environ, XAUTHORITY='/nowhere')))
            # The display's clients (the readiness probe, xdotool, ffmpeg) carry the build's markers: a client stalled
            # when the build is killed is listed by the build's own marker scan, which --cleanup reports.
            clients = stage.client_env()
            self.assertEqual(clients.get('VIEWS_BUILD_ID'), stage.build)
            self.assertEqual(clients.get('WORKBENCH_STAGE'), str(stage.home))
            self.assertEqual((clients['DISPLAY'], clients['XAUTHORITY']), (stage.display, server['auth']))
            stalled = started(['sleep', '600'], 'sleep', env=clients)
            try:
                self.assertIn(stalled.pid, [pid for pid, _ in build.marked(stage.build, stage.home)])
            finally:
                stop_all([stalled])
        finally:
            if stage:
                self.assertEqual(stage.close(), [])
                shutil.rmtree(stage.scratch, ignore_errors=True)
            shutil.rmtree(wrapper_folder, ignore_errors=True)

    def test_a_safety_problem_at_cleanup_fails_the_build_and_publishes_nothing(self):
        build = load_build()
        out = Path(tempfile.mkdtemp(prefix='views-publish-'))
        try:
            self.assertEqual(build.publish(out, '<html></html>', {'bytes': 13}, ['trapped: notify-send']), 1)
            self.assertEqual(sorted(p.name for p in out.iterdir()), [])
            self.assertEqual(build.publish(out, '<html></html>', {'bytes': 13}, []), 0)
            self.assertEqual(sorted(p.name for p in out.iterdir()), ['index.html', 'views.json'])
            record = json.loads((out / 'views.json').read_text())
            self.assertEqual(record['html_sha256'], hashlib.sha256(b'<html></html>').hexdigest())
        finally:
            shutil.rmtree(out, ignore_errors=True)

    def test_cleanup_reports_what_an_interrupted_build_left_and_touches_nothing(self):
        """build.py --cleanup STATE is a report: it names the recorded tmux socket, every process carrying the build id
        and the scratch folder, says what a person would stop and remove, exits non-zero, and signals and removes
        nothing."""
        build, scratch = scratch_of_a_build()
        tmux_dir = scratch / 'test-safety/tmux'
        tmux_dir.mkdir(mode=0o700, parents=True)
        env = {key: value for key, value in os.environ.items() if key not in ('DISPLAY', 'TMUX', 'TMUX_PANE')}
        env['TMUX_TMPDIR'] = str(tmux_dir)
        socket = f'views-{build[:6]}'
        processes = []
        try:
            subprocess.run(['tmux', '-L', socket, '-f', '/dev/null', 'new-session', '-d', 'sleep 600'], env=env, check=True,
                           capture_output=True, stdin=subprocess.DEVNULL)
            stray = started(['sleep', '600'], 'sleep', env=dict(env, VIEWS_BUILD_ID=build))
            processes.append(stray)
            state = scratch / 'views-build.json'
            state.write_text(json.dumps(interrupted_record(build, scratch, tmux_tmpdir=str(tmux_dir))))
            code, said = run_build('--cleanup', str(state))
            self.assertEqual(code, 1, said)
            self.assertIn('nothing is signalled or removed', said)
            self.assertRegex(said, rf'verified, present: tmux socket {socket}\b')
            self.assertRegex(said, rf'verified, running: pid {stray.pid}\b')
            self.assertRegex(said, rf'would stop[^\n]*pid {stray.pid}\b')
            self.assertRegex(said, r'would remove[^\n]*' + re.escape(str(scratch)))
            time.sleep(0.5)
            alive = subprocess.run(['tmux', '-L', socket, 'list-sessions'], env=env, capture_output=True)
            self.assertEqual(alive.returncode, 0, 'the report stopped the tmux server')
            self.assertIsNone(stray.poll(), 'the report signalled a process')
            self.assertTrue(state.exists(), 'the report removed the scratch folder')
        finally:
            subprocess.run(['tmux', '-L', socket, 'kill-server'], env=env, capture_output=True)
            stop_all(processes)
            shutil.rmtree(scratch, ignore_errors=True)

    def test_cleanup_reports_a_reused_pid_as_gone(self):
        """The recorded Xvfb pid now belongs to another process of the same name (another start time): the recorded
        server has ended, so the report lists it as gone, names the later process, and gives no advice to stop it."""
        build, scratch = scratch_of_a_build()
        processes = []
        try:
            reused = started(['bash', '-c', 'exec -a Xvfb sleep 600'], 'Xvfb')
            processes.append(reused)
            now = process_identity(reused.pid)
            server = {'display': ':54321', 'lock': '/tmp/.X54321-lock', 'auth': str(scratch / 'x/auth'),
                      'pid': reused.pid, 'start': now['start'] - 1, 'cmdline': now['cmdline']}
            state = scratch / 'views-build.json'
            state.write_text(json.dumps(interrupted_record(build, scratch, xvfb=server)))
            code, said = run_build('--cleanup', str(state))
            self.assertEqual(code, 1, said)   # its scratch folder remains
            self.assertRegex(said, rf'gone: Xvfb pid {reused.pid}: [^\n]*another process')
            self.assertNotRegex(said, rf'(running|would stop)[^\n]*\b{reused.pid}\b')
            time.sleep(0.5)
            self.assertIsNone(reused.poll(), 'a process the build did not start was signalled')
        finally:
            stop_all(processes)
            shutil.rmtree(scratch, ignore_errors=True)

    def test_cleanup_gives_no_stop_advice_for_a_zombie(self):
        """A recorded builder that has exited but not been collected (state Z) has ended: there is nothing to stop."""
        build, scratch = scratch_of_a_build()
        zombie = started(['sleep', '1'], 'sleep')
        try:
            builder = process_identity(zombie.pid)
            deadline = time.monotonic() + 10
            while time.monotonic() < deadline:   # never polled, so it stays a zombie until stop_all() collects it
                stat_line = Path(f'/proc/{zombie.pid}/stat').read_text()
                if stat_line[stat_line.rindex(')') + 2:].split()[0] == 'Z':
                    break
                time.sleep(0.05)
            else:
                self.fail('the process never became a zombie')
            state = scratch / 'views-build.json'
            state.write_text(json.dumps(interrupted_record(build, scratch, builder=builder)))
            code, said = run_build('--cleanup', str(state))
            self.assertEqual(code, 1, said)   # its scratch folder remains
            self.assertRegex(said, rf'gone: builder pid {zombie.pid}: [^\n]*nothing to stop')
            self.assertNotRegex(said, rf'(running|would stop|inspect)[^\n]*\b{zombie.pid}\b')
            self.assertRegex(said, r'would remove[^\n]*' + re.escape(str(scratch)))
        finally:
            stop_all([zombie])
            shutil.rmtree(scratch, ignore_errors=True)

    def test_cleanup_gives_no_removal_advice_while_something_cannot_be_inspected(self):
        """A tmux socket the report cannot look at (its folder denies access) is "could not inspect", never "gone", and
        while it is so the report advises removing nothing."""
        build, scratch = scratch_of_a_build()
        tmux_dir = scratch / 'test-safety/tmux'
        locked = tmux_dir / f'tmux-{os.getuid()}'
        locked.mkdir(mode=0o700, parents=True)
        try:
            locked.chmod(0)
            state = scratch / 'views-build.json'
            state.write_text(json.dumps(interrupted_record(build, scratch, tmux_tmpdir=str(tmux_dir))))
            code, said = run_build('--cleanup', str(state))
            self.assertEqual(code, 1, said)
            self.assertRegex(said, rf'could not inspect: tmux socket views-{build[:6]}\b')
            self.assertNotRegex(said, rf'gone: tmux socket views-{build[:6]}\b')
            self.assertNotIn('would remove', said)
            self.assertIn('no removal advice', said)
        finally:
            locked.chmod(0o700)
            shutil.rmtree(scratch, ignore_errors=True)

    def test_cleanup_calls_a_record_invalid_unless_it_is_its_own(self):
        """A record must be a readable regular file (a FIFO is refused at once, never waited on), live in the canonical
        scratch folder it names, be named after its own build id, and hold every field with its type (a builder with
        its pid, start time and command line; the sockets a list of names): otherwise the report says it is invalid,
        gives no advice and exits 2. A builder still running is reported. Nothing is ever removed."""
        first, mine = scratch_of_a_build()
        second, other = scratch_of_a_build()
        third, piped = scratch_of_a_build()
        copied = Path(tempfile.mkdtemp(prefix='views-copied-')) / 'views-build.json'
        try:
            record = interrupted_record(first, mine)
            unnamed = {key: value for key, value in record.items() if key != 'builder'}
            cases = [('another build\'s scratch', mine / 'views-build.json', interrupted_record(second, other), 2),
                     ('a scratch named after another build', other / 'views-build.json', interrupted_record(first, other), 2),
                     ('no builder named', mine / 'views-build.json', unnamed, 2),
                     ('a builder without its identity', mine / 'views-build.json', dict(record, builder={}), 2),
                     ('a builder without its start time', mine / 'views-build.json',
                      dict(record, builder={k: v for k, v in record['builder'].items() if k != 'start'}), 2),
                     ('sockets that are no list', mine / 'views-build.json', dict(record, sockets=None), 2),
                     ('sockets that are no names', mine / 'views-build.json', dict(record, sockets=[3]), 2),
                     ('a socket left out', mine / 'views-build.json', dict(record, sockets=record['sockets'][:2]), 2),
                     ('no sockets at all', mine / 'views-build.json', dict(record, sockets=[]), 2),
                     ('a socket named twice', mine / 'views-build.json',
                      dict(record, sockets=record['sockets'] + record['sockets'][:1]), 2),
                     ('no xvfb field', mine / 'views-build.json',
                      {key: value for key, value in record.items() if key != 'xvfb'}, 2),
                     ('an Xvfb pid without its identity', mine / 'views-build.json',
                      dict(record, xvfb={'display': ':54321', 'lock': '/tmp/.X54321-lock', 'auth': 'a', 'pid': 1}), 2),
                     ('outside its scratch folder', copied, record, 2),
                     ('not JSON', mine / 'views-build.json', None, 2),
                     ('a builder still running', mine / 'views-build.json',
                      dict(record, builder=process_identity(os.getpid())), 1)]
            for why, path, content, expected in cases:
                with self.subTest(why):
                    path.write_text('{"build": ' if content is None else json.dumps(content))
                    code, said = run_build('--cleanup', str(path), timeout=60)
                    self.assertEqual(code, expected, said)
                    if expected == 2:
                        self.assertIn('invalid', said)
                        self.assertNotIn('would', said, 'advice from an invalid record')
                        self.assertNotIn('Traceback', said)
                    else:
                        self.assertIn(f'verified, running: builder pid {os.getpid()}', said)
                    self.assertTrue(mine.exists() and other.exists(), said)
            os.mkfifo(piped / 'views-build.json')
            code, said = run_build('--cleanup', str(piped / 'views-build.json'), timeout=30)
            self.assertEqual(code, 2, said)
            self.assertIn('invalid', said)
        finally:
            for folder in (mine, other, piped, copied.parent):
                shutil.rmtree(folder, ignore_errors=True)

    def test_a_timed_out_build_reports_what_its_cleanup_did(self):
        """The suite's own timeout handler: the failure carries the cleanup report's real exit status and words."""
        fake = Path(tempfile.mkdtemp(prefix='views-timeout-'))
        try:
            (fake / 'docs/views').mkdir(parents=True)
            (fake / 'docs/views/build.py').write_text(
                'import sys, time\n'
                'if "--cleanup" in sys.argv:\n'
                '    print("cleanup could not stop everything")\n'
                '    sys.exit(3)\n'
                'print("VIEWS-BUILD-STATE: /nonexistent/views-build.json", flush=True)\n'
                'time.sleep(600)\n')
            with self.assertRaises(AssertionError) as caught:
                run_build('--check', repo=fake, timeout=3)
            message = str(caught.exception)
            self.assertIn('exit 3', message)
            self.assertIn('cleanup could not stop everything', message)
            self.assertNotIn('was cleaned up', message)
        finally:
            shutil.rmtree(fake, ignore_errors=True)

    # --- drift ---------------------------------------------------------------------------------------------------------
    def test_the_dialogs_record_the_display_code_among_their_inputs(self):
        """tests/support.py stages the home the dialogs open in and sets their environment: a change there marks the
        dialog pictures as stale."""
        self.assertIn('tests/support.py', load_build().INPUT_GROUPS['dialogs'])
        self.assertIn('tests/support.py', self.record['inputs']['dialogs'])

    def test_check_matches_the_code(self):
        """build.py --check: the page's digest, the inputs of every view, and the tmux views (labels, menu rows, colours),
        relay texts, clipboard words and installed memory, rebuilt from this checkout, equal what views.json recorded."""
        code, said = run_build('--check')
        self.assertEqual(code, 0, said[-4000:])
        self.assertRegex(said, r'views --check: 0 difference')
        self.assertNotIn('SAFETY:', said)

    def test_a_changed_producer_fails_check(self):
        """A copy of this checkout with five producers changed: a menu label, a palette colour, a relay text, the
        clipboard's search hint and the memory layout. --check names each."""
        scratch = Path(tempfile.mkdtemp(prefix='views-drift-'))
        copy = scratch / 'repo'
        try:
            shutil.copytree(REPO, copy, symlinks=True, ignore=shutil.ignore_patterns('.git', '.scratch', '.claude',
                                                                                     '__pycache__'))
            time_colour = re.search(r"^TIME = '(#[0-9a-f]{6})'", (copy / 'payload/workspace/palette.py').read_text(),
                                    re.M)[1]
            nudged = time_colour[:-1] + ('0' if time_colour[-1] != '0' else '1')   # one step off the palette's blue
            edits = [('payload/workspace/lib/wb_menu/lists.py', "Row('Copy everything', do='copy-all')",
                      "Row('Copy all the output', do='copy-all')"),
                     ('payload/workspace/palette.py', f"TIME = '{time_colour}'", f"TIME = '{nudged}'"),
                     ('payload/agents/lib/wb_relay/legacy/pair_text.py', 'Never message just to acknowledge',
                      'Never write just to acknowledge'),
                     ('payload/clipboard/clipboard-list@linux-terminal-agents-workbench/extension.js',
                      "hint_text: 'Type to search…'", "hint_text: 'Search your copies…'"),
                     ('docs/views/arch/relay.architecture.json', '"label": "Relay strip"', '"label": "The strip"')]
            for path, old, new in edits:
                text = (copy / path).read_text()
                self.assertIn(old, text, path)
                (copy / path).write_text(text.replace(old, new, 1))
            (copy / 'templates/memory/rules/zz-sample-rule.md').write_text('# A sample rule\n\nOnly in this copy.\n')
            code, said = run_build('--check', repo=copy)
            self.assertEqual(code, 1, said[-4000:])
            for fact in ('facts.menu', 'facts.views.menu-first', 'facts.palette', 'facts.texts.golden',
                         'facts.clipboard', 'facts.memory', 'facts.explorer', 'facts.arch'):
                self.assertIn(fact, said, f'{fact} not reported')
            self.assertRegex(said, r'arch: docs/views/arch/relay\.architecture\.json: changed since')
            for path in ('payload/workspace/lib/wb_menu/lists.py', 'payload/workspace/palette.py', 'pair_text.py', 'extension.js',
                         'zz-sample-rule.md', 'relay.architecture.json'):
                self.assertRegex(said, r'input changed: [^\n]*' + re.escape(path), f'{path} not reported as an input')
            self.assertNotIn('SAFETY:', said)
        finally:
            shutil.rmtree(scratch, ignore_errors=True)


def load_build():
    import importlib.util
    spec = importlib.util.spec_from_file_location('views_build', VIEWS / 'build.py')
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


class Walk(unittest.TestCase):
    """The four-agent walk's photographs show the route and the team the guide chooses, checked apart from the guide:
    the build's witness wrote down each spec the dialog program was given and what came back, and the task step's
    summary names the team the running example shows (decision: plain-and-true-views). New in v4.1.3: before it, one
    Down from the first row chose Pair three agents and four of the five photographs showed the three-agent route."""
    TITLES = ['Pairing agents', 'Orchestrator', 'Researcher', 'Auditor', 'Task']   # each box's heading, its way apart
    CHOSEN = ['Pair four agents', 'Agent 1 · Claude', 'Agent 2 · Codex', 'Agent 3 · Claude']
    TEAM = ['Orchestrator · Agent 1 · Claude', 'Researcher · Agent 2 · Codex', 'Auditor · Agent 3 · Claude',
            'Coder · Agent 4 · Codex']
    setUpClass = classmethod(Deck.setUpClass.__func__)
    explorer = Deck.explorer

    def test_each_photograph_is_the_window_its_step_names_and_the_row_the_guide_picks(self):
        captured = self.record.get('walks', {}).get('captured', {}).get('walk-four')
        self.assertIsNotNone(captured, 'the record holds no evidence of the walk')
        self.assertEqual([c['shot'] for c in captured], [f'walk-four-{n}' for n in range(1, 6)])
        self.assertEqual([c['title'] for c in captured], self.TITLES)
        self.assertEqual([c['window'] for c in captured], [*self.TITLES[:-1], 'Four agents · Task'])
        self.assertEqual([c.get('chosen') for c in captured[:4]], self.CHOSEN)
        self.assertEqual([c['keys'] for c in captured[:4]],
                         [['Down', 'Down', 'Return'], ['Return'], ['Return'], ['Return']])

    def test_the_task_step_names_the_team_of_the_running_example(self):
        captured = self.record['walks']['captured']['walk-four']
        self.assertEqual(captured[-1]['summary'], self.TEAM)
        expected = self.record['walks']['expected']
        self.assertEqual(expected['four'][-1]['summary'], self.TEAM)
        self.assertEqual(expected['pair'][-1]['summary'], ['Orchestrator · Agent 1 · Claude', 'Coder · Agent 2 · Codex'])

    def test_a_photograph_is_shown_only_on_its_own_path_and_for_its_own_team(self):
        data = self.explorer()
        four, pair = data['guides']['four'], data['guides']['pair']
        self.assertTrue(four['final'].startswith('four-start/') and pair['final'].startswith('pair-start/'))
        self.assertEqual(data['shots']['taskFor'], four['final'])
        self.assertEqual(four['shots'], [None] + [f'walk-four-{n}' for n in range(1, 6)])
        self.assertEqual([entry['pick'] for entry in four['walk'][1:]], [2, 0, 0, 0])
        script = self.page[self.page.index('function compare(kind, first)'):]
        script = script[:script.index('function draw()')]
        self.assertIn('G.walk[i].path===p', script)            # the stack must be the walk's own path
        self.assertIn('target===G.final', script)               # and its end the walk's own last row
        self.assertIn("kind==='task'&&target!==D.shots.taskFor", script)
        self.assertNotIn('stack.length-1, given', script)     # never by depth alone


def contrast(a, b):
    """The WCAG contrast ratio of two #rrggbb colours."""
    def lum(colour):
        rgb = [int(colour[i:i + 2], 16) / 255 for i in (1, 3, 5)]
        rgb = [c / 12.92 if c <= 0.03928 else ((c + 0.055) / 1.055) ** 2.4 for c in rgb]
        return 0.2126 * rgb[0] + 0.7152 * rgb[1] + 0.0722 * rgb[2]
    hi, lo = sorted((lum(a), lum(b)), reverse=True)
    return (hi + 0.05) / (lo + 0.05)


class Plain(unittest.TestCase):
    """The deck readable first, then plain (decision: plain-and-true-views). New in v4.1.3: role captions and table
    words were pale terminal colours on near-white, replies and deliveries were cut with no way to read them whole,
    quotes had a blue left edge, every slide rose into view, the chapter stood in capitals twice, and controls were
    fully round."""
    setUpClass = classmethod(Deck.setUpClass.__func__)

    def css(self):
        return '\n'.join(re.findall(r'<style>(.*?)</style>', self.page, re.S))

    def rule(self, selector):
        found = re.search(re.escape(selector) + r'\{([^}]*)\}', self.css())
        self.assertIsNotNone(found, selector)
        return found[1]

    def test_a_quoted_block_has_no_coloured_left_edge(self):
        self.assertNotIn('border-left', self.rule('.quote'))
        self.assertIn('background:none', self.rule('.card .quote'))   # one frame less inside a card

    def test_a_shown_slide_does_not_rise_into_view(self):
        self.assertNotIn('@keyframes rise', self.css())
        self.assertNotRegex(self.css(), r'\.slide\.on>\*\{animation')

    def test_the_chapter_is_said_once_in_ordinary_case(self):
        self.assertNotIn('uppercase', self.rule('.kicker'))
        self.assertNotIn('id="where"', self.page)
        for slide in re.findall(r'<section class="slide[^"]*".*?</section>', self.page, re.S):
            self.assertEqual(slide.count('class="kicker"'), 1)

    def test_controls_have_a_short_radius(self):
        for selector in ('.bar button', '.rtabs .tabs button', '.archsteps button',
                         '.xp .xtabs button,.xp .xctl button,.xp .xsidebtn', '.dlg.live .lp button'):
            with self.subTest(selector=selector):
                self.assertIn('border-radius:6px', self.rule(selector))

    def test_role_captions_and_table_words_reach_4_5_to_1(self):
        sys.path.insert(0, str(REPO / 'payload/workspace'))
        import palette
        ink = re.search(r'--ink:(#[0-9a-fA-F]{6})', self.page)[1]
        for name in ('card', 'paper'):   # captions and table words in ink on the light page
            self.assertGreaterEqual(contrast(ink, re.search(f'--{name}:(#[0-9a-fA-F]{{6}})', self.page)[1]), 4.5)
        painted = re.findall(r'\.(w-[a-z]+)\{color:(#[0-9a-fA-F]{6})\}', self.css())
        self.assertTrue(painted)
        for cls, colour in painted:
            with self.subTest(cls=cls):   # every painted colour is read on the terminal's black
                self.assertGreaterEqual(contrast(colour, palette.BACKGROUND), 4.5)
        self.assertGreaterEqual(contrast(palette.TEXT, palette.BACKGROUND), 4.5)
        self.assertIn(f'background:{palette.BACKGROUND}', self.rule('.rw'))
        self.assertIn(f'background:{palette.BACKGROUND}', self.rule('.dk'))
        captions = re.findall(r'<div class="who"[^>]*>(.*?)</div>', self.page)
        self.assertGreaterEqual(len(captions), 20)
        for caption in captions:
            with self.subTest(caption=caption[:60]):
                self.assertNotIn('style=', caption)
                bare = re.sub(r'<b class="rw w-[a-z]+">[^<]*</b>', '', caption)
                self.assertNotRegex(bare, r'class="w-', 'a coloured word on the light card')
        for table in re.findall(r'<table class="t[^"]*">.*?</table>', self.page, re.S):
            bare = re.sub(r'<span class="dk">.*?</span></td>', '</td>', table)
            bare = re.sub(r'<b class="rw w-[a-z]+">[^<]*</b>', '', bare)
            self.assertNotRegex(bare, r'class="w-|style="color', 'a coloured word on a light table')

    def test_every_message_can_be_read_to_its_last_line(self):
        anims = re.findall(r'(<details class="readall">.*?</details>)(<div class="anim [^"]*"[^>]*>)', self.page)
        self.assertEqual(len(anims), 5)
        self.assertEqual(len(anims), self.page.count('<div class="anim '))
        for pre in re.findall(r'<div class="msg">.*?<pre>(.*?)</pre>', self.page, re.S):
            self.assertFalse(pre.endswith('…'), pre[-80:])
        self.assertIn('max-height:none', self.rule('.readall[open]+.anim .msg pre'))
        self.assertIn('position:static', self.rule('.readall[open]+.anim .frame'))

    def test_a_terminal_picture_offers_readable_detail(self):
        self.assertIn("b.textContent='Read closer'", self.page)
        self.assertIn('font-size:11px!important', self.rule('.screen.near .term'))

    def test_a_touch_inside_a_picture_does_not_turn_the_slide(self):
        script = self.page[self.page.index("var x0=null"):]
        script = script[:script.index("window.addEventListener('hashchange'")]
        own = re.search(r"OWN='([^']*)'", script)[1].split(',')
        for kind in ('figure', 'img', 'svg', '.anim', '.arch', '.xp', '.screen'):
            self.assertIn(kind, own)
        self.assertIn("'touchcancel'", script)
        self.assertIn('e.touches.length>1', script)


class Crop(unittest.TestCase):
    def test_the_menu_box_is_found_by_its_rounded_corners(self):
        build = load_build()
        screen = 'pane ━━━ border\n  ╭─ Menu ─╮  \n  │ Row    │  \n  ╰────────╯  \n'
        self.assertEqual(build.menu_box(screen), (1, 2, 3, 11))
        self.assertIsNone(build.menu_box('━━ Agent 1 ━━\n│ no menu here │\n'))

    def test_the_menu_box_is_found_in_terminal_cells(self):
        """A wide character takes two cells and a combining accent none: rows with different text before the menu
        still put its border in one column."""
        build = load_build()
        wide, accent = '界', 'e' + chr(0x301)  # two cells; one cell (e and a combining acute)
        screen = f'{wide} ╭─ M ─╮\n{accent}  │ Row │\n   ╰─────╯\n'
        self.assertEqual(build.menu_box(screen), (0, 3, 2, 9))

    def test_menu_rows_are_measured_in_terminal_cells(self):
        """A row holding a wide character is as wide as the others on screen though it has fewer characters."""
        wide = '界'
        whole = '╭─ M ──────╮\n│ Open     │\n│ Open ' + wide + '. │\n╰──────────╯   │ pane │'   # 10 cells inside
        self.assertEqual(menu_rows(whole, '╭─ M ──────╮'), ['Open', 'Open ' + wide + '.'])

    def test_an_incomplete_menu_box_is_not_a_menu(self):
        build = load_build()
        self.assertIsNone(build.menu_box('╭─ M ───\n│ Row │\n╰─────╯\n'), 'no top-right corner')
        self.assertIsNone(build.menu_box('╭─ M ─╮\n│ Row │\n╰──────\n'), 'no bottom-right corner')
        self.assertIsNone(build.menu_box('╭─ M ─╮\n│ Row  \n╰─────╯\n'), 'a side missing between the corners')

    def test_a_crop_counts_terminal_cells(self):
        build = load_build()

        def text(out):
            return html.unescape(re.sub(r'<[^>]+>', '', out))
        self.assertEqual(text(build.term_html('ab界cd\nxxxxxxx', 'sample', crop=(0, 1, 1, 5))), 'b界c')
        self.assertEqual(text(build.term_html('ab界cd\nxxxxxxx', 'sample', crop=(0, 1, 3, 6))), ' cd',
                         'a wide character cut by the left edge leaves a space for its cell inside')
        accent = 'e' + chr(0x301)
        self.assertEqual(text(build.term_html(f'a{accent}bc', 'sample', crop=(0, 1, 1, 3))), f'{accent}b')

    def test_a_crop_keeps_the_rows_columns_and_colours_it_was_asked_for(self):
        build = load_build()
        bold, reset = '\x1b[1m', '\x1b[0m'  # a style, not a colour: the colours belong to the palette
        out = build.term_html(f'abc{bold}DEF{reset}ghi\nxxxxxxxxx\nzzzzzzzzz', 'sample', crop=(0, 2, 2, 6))
        self.assertEqual(html.unescape(re.sub(r'<[^>]+>', '', out)), 'cDEF\nxxxx')
        self.assertRegex(out, r'>c<span class=s\d+>DEF</span>\n', 'the bold run lost its style, or the plain c took one')


def support_palette_rose():
    return load_build().palette.ROLES['you']



# A probe run in its own Python: it first makes "now" follow time.time() (a stand-in for the real clock, which a test
# cannot move), then loads the build's sample-day shim when given one, with the menu code on its path. The fixture
# writes a note's day and a question's time at one moment and the menu reads them at another, as in a build that
# crosses midnight or a check run a day or a month after the build. Prints what the menu shows for each case.
SAMPLE_DAY_PROBE = """import json, os, sys, time
local, form = time.localtime, time.strftime
time.localtime = lambda secs=None: local(time.time() if secs is None else secs)
time.strftime = lambda fmt, t=None: form(fmt, local(time.time()) if t is None else t)
if len(sys.argv) > 2:
    exec(open(sys.argv[2]).read())
sys.path[:0] = [sys.argv[1], sys.argv[1] + '/lib']
import menu
real = time.time
base = time.mktime(local(real())[:3] + (23, 59, 30, 0, 0, -1))   # today 23:59:30
out = []
for write, read in ((0, 0), (0, 60), (0, 86400), (0, 31 * 86400), (86400, 86400 + 3600)):
    time.time = lambda: base + write
    day = time.strftime('%Y-%m-%d')
    asked = time.mktime(time.strptime(day + ' 21:42', '%Y-%m-%d %H:%M'))
    time.time = lambda: base + read
    _, _, when = menu.question_from({'status': {'question': {'asked': asked, 'by': 'auditor'}}, 'config': {}})
    out.append({'write': write, 'read': read, 'day': day, 'when': when})
print(json.dumps(out))
"""


class SampleDay(unittest.TestCase):
    """The deck is the same on any day it is built or checked (decision: plain-and-true-views): every Python program in
    the build's stage reads "today" as the build's sample day, at the real time of day, while time.time() stays real."""

    def probe(self, build, shim):
        with tempfile.TemporaryDirectory() as scratch:
            args = [sys.executable, '-c', SAMPLE_DAY_PROBE, str(REPO / 'payload/workspace')]
            if shim:
                (Path(scratch) / 'shim.py').write_text(build.SAMPLE_TODAY_SITE)
                args.append(str(Path(scratch) / 'shim.py'))
            env = {key: value for key, value in os.environ.items() if key not in ('DISPLAY', 'TMUX', 'TMUX_PANE')}
            env['VIEWS_SAMPLE_DAY'] = build.SAMPLE_DAY
            done = subprocess.run(args, env=env, capture_output=True, text=True, timeout=60)
        self.assertEqual(done.returncode, 0, done.stderr)
        return json.loads(done.stdout)

    def test_a_date_written_and_read_on_different_days_shows_the_same_a_minute_a_day_and_a_month_later(self):
        build = load_build()
        without = self.probe(build, shim=False)
        # The probe sees the fault: without the shim, a date read on another day than it was written shows that date.
        self.assertNotEqual({case['when'] for case in without}, {'21:42'}, without)
        for case in self.probe(build, shim=True):
            with self.subTest(case=case):
                self.assertEqual(case['day'], build.SAMPLE_DAY)
                self.assertEqual(case['when'], '21:42')        # never a date: written and read on the same sample day

    def test_the_shim_keeps_the_real_clock_for_waits_and_an_explicit_time(self):
        build = load_build()
        code = ('import time\nbefore = time.time()\nexec(open(__import__("sys").argv[1]).read())\n'
                'assert abs(time.time() - before) < 5\n'
                'assert time.strftime("%Y", time.localtime(0)) in ("1969", "1970")\n'
                'print(time.strftime("%Y-%m-%d"))')
        with tempfile.TemporaryDirectory() as scratch:
            (Path(scratch) / 'shim.py').write_text(build.SAMPLE_TODAY_SITE)
            env = dict(os.environ, VIEWS_SAMPLE_DAY=build.SAMPLE_DAY)
            done = subprocess.run([sys.executable, '-c', code, str(Path(scratch) / 'shim.py')], env=env,
                                  capture_output=True, text=True, timeout=60)
        self.assertEqual((done.returncode, done.stdout.strip()), (0, build.SAMPLE_DAY), done.stderr)

    def test_the_stage_gives_every_python_program_the_sample_day(self):
        source = (VIEWS / 'build.py').read_text()
        self.assertIn("(site / 'sitecustomize.py').write_text(SAMPLE_TODAY_SITE)", source)
        self.assertIn('PYTHONPATH=str(site), VIEWS_SAMPLE_DAY=SAMPLE_DAY', source)

if __name__ == '__main__':
    unittest.main(verbosity=2)
