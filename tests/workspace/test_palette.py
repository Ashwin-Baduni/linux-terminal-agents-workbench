#!/usr/bin/env python3
"""The one palette (palette.py) and everything that must agree with it: the colours are the same everywhere.
Run: tests/run.py palette (or run this file directly)."""
import importlib.machinery
import importlib.util
import json
import os
import re
import stat
import sys
import tempfile
import tomllib
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))
import support  # noqa: E402
from relay.legacy_split import relay_loader  # noqa: E402

HOME = support.home()   # the staged home, never the real one
WS = HOME / '.local/share/workspace'
sys.path.insert(0, str(WS))
import palette  # noqa: E402
sys.path.insert(0, str(HERE))
import workspace_loader  # noqa: E402


def load(name, path):
    loader = importlib.machinery.SourceFileLoader(name, str(path))
    spec = importlib.util.spec_from_loader(name, loader)
    module = importlib.util.module_from_spec(spec)
    loader.exec_module(module)
    return module


class Painters(unittest.TestCase):
    def test_every_role_word_in_any_form_is_coloured(self):
        for word, role in (('Orchestrator', 'orchestrator'), ("the coder's", 'coder'), ('auditors', 'auditor'),
                           ('RESEARCHER', 'researcher'), ('you', 'you'), ('Your', 'you')):
            self.assertIn(palette.ROLES[role], palette.pango(word), word)
            self.assertIn(palette.ROLES[role], palette.tmux(word), word)

    def test_times_are_blue(self):
        for text in ('at 14:30', 'at 14:30:05', 'a 15-minute warning', 'waits 20 minutes', 'PAIR-WAIT 40m', '1.5 hours'):
            self.assertIn(palette.TIME, palette.pango(text), text)

    def test_an_agents_own_request_is_not_the_human(self):
        self.assertNotIn(palette.ROLES['you'], palette.pango('reply to your request #3'))

    def test_each_painter_escapes_for_its_target(self):
        self.assertEqual(palette.pango('a < b & c'), 'a &lt; b &amp; c')
        self.assertEqual(palette.tmux('issue #3'), 'issue ##3')
        tricky = 'Ask the coder <b>#5</b> & the auditor at 09:15'
        self.assertEqual(palette.plain(palette.pango(tricky)), tricky)
        self.assertEqual(re.sub(r'#\[[^\]]*\]', '', palette.tmux(tricky)).replace('##', '#'), tricky)
        self.assertEqual(re.sub(r'\x1b\[[0-9;]*m', '', palette.ansi(tricky)), tricky)  # A terminal shows < as it is.

    def test_a_tmux_row_returns_to_its_own_style_after_a_word(self):
        # After a coloured word the row goes back to its own colour: white, or rose on the row under the pointer.
        self.assertEqual(palette.tmux('Ask the orchestrator'), 'Ask the #[fg=#cba6f7]orchestrator#[fg=default]')

    def test_status_words_in_a_tool_line(self):
        line = palette.terminal('verdict: STOP · CAUTION · fits · does NOT fit')
        for colour in (palette.PROBLEM, palette.PAUSED, palette.DONE):
            r, g, b = palette.rgb(colour)
            self.assertIn(f'38;2;{r};{g};{b}m', line)
        # ai-memory status: "ok" green, "not listed" red; a plain "not" in a sentence stays as it is.
        red, green = ('38;2;{};{};{}m'.format(*palette.rgb(c)) for c in (palette.PROBLEM, palette.DONE))
        self.assertIn(green + 'ok', palette.terminal('notes  (30 notes)  ~/projects/notes  ok'))
        self.assertIn(red + 'not listed', palette.terminal('-  not listed in ~/ai-memory/MEMORY.md'))
        self.assertNotIn(red, palette.terminal('it is not here'))
        self.assertIn('38;2;{};{};{}m13:02:17'.format(*palette.rgb(palette.TIME)),
                      palette.terminal('agent-budget 13:02:17   verdict: OK'))

    def test_no_colour_for_a_pipe_or_with_no_color(self):
        class Pipe:
            def isatty(self):
                return False

        class Tty:
            def isatty(self):
                return True
        saved = {k: os.environ.pop(k, None) for k in ('NO_COLOR', 'CLICOLOR_FORCE')}
        try:
            self.assertFalse(palette.wanted(Pipe()))
            self.assertTrue(palette.wanted(Tty()))
            os.environ['NO_COLOR'] = '1'
            self.assertFalse(palette.wanted(Tty()))
            del os.environ['NO_COLOR']
            os.environ['CLICOLOR_FORCE'] = '1'
            self.assertTrue(palette.wanted(Pipe()))
        finally:
            os.environ.pop('CLICOLOR_FORCE', None)
            for key, value in saved.items():
                if value is not None:
                    os.environ[key] = value


class Agreement(unittest.TestCase):
    """The places that cannot import palette.py hold copies; they must say the same."""

    def test_the_pane_labels_use_the_role_colours(self):
        # Every role in the catalogue (roles.toml) has its label's colour: a branch of its own by name, or the last
        # branch, which takes whatever label is left. A role added to the catalogue fails here until tmux knows it.
        conf = (HOME / '.config/tmux/workspace.conf').read_text()
        line = next(l for l in conf.splitlines() if l.startswith('set -g pane-border-format'))
        branches = dict(re.findall(r'#\{==:#\{@role_label\},([^}]+)\},#\[fg=(#[0-9a-f]{6})\]', line))
        last = re.search(r',#\[fg=(#[0-9a-f]{6})\]\}+#\{@role_label\}', line)[1]
        roles = [role for role in palette.CATALOGUE if not role.person]
        named = {role.name: role.colour for role in roles if role.name in branches}
        self.assertEqual(branches, named, 'a label branch for a name the catalogue does not have, or in another colour')
        left = [role for role in roles if role.name not in branches]
        self.assertEqual([(role.id, role.colour) for role in left], [(left[0].id, last)] if left else [],
                         'more than one role falls to the last branch, or it has another colour')

    def test_the_terminal_theme_is_the_palette(self):
        theme = (HOME / '.config/ghostty/themes/amoled-black').read_text()
        slots = dict(re.findall(r'^palette = (\d+)=(#[0-9a-f]{6})$', theme, re.M))
        self.assertEqual({int(k): v for k, v in slots.items()}, palette.TERMINAL)

    def test_the_relay_takes_its_colours_from_the_palette(self):
        relay = relay_loader.load(HOME / '.local/bin/agent-pair', 'agent_pair_under_test')
        self.assertEqual(relay.ROLE_HEX, palette.ROLES)
        self.assertEqual(relay.BLUE, palette.rgb(palette.TIME))
        self.assertEqual(relay.TONES['problem'], palette.rgb(palette.PROBLEM))
        self.assertEqual(relay.TIMES.pattern, palette.TIMES.pattern)  # One idea of a time (2026-12-12).
        self.assertIn('38;2;{};{};{}m40m'.format(*palette.rgb(palette.TIME)), relay.colour('PAIR-WAIT 40m', relay.WHITE))

    def test_the_menu_takes_its_colours_from_the_palette(self):
        menu = support.load_menu(WS / 'menu.py', 'menu_under_test')
        self.assertEqual({k: v for k, v in menu.ROLE_COLOURS.items() if k != 'relay'}, palette.ROLES)
        self.assertEqual(menu.TIME_COLOUR, palette.TIME)
        self.assertIn('#[fg=#6cf3dc]Researcher', menu.tmux_label('Researcher · Agent 2'))

    def test_a_box_that_needs_him_says_so_in_red(self):
        menu = support.load_menu(WS / 'menu.py', 'menu_under_test')

        class Ws:
            markup = staticmethod(palette.pango)
        head = menu.headed(Ws, '14:32', 'auditor', 'Auditor · Agent 3', 'cannot go on without you')
        self.assertIn(f'<span foreground="{palette.TIME}"><b>14:32</b></span>', head)
        self.assertIn(f'<span foreground="{palette.ROLES["auditor"]}">', head)
        self.assertIn(f'<span foreground="{palette.PROBLEM}"><b>cannot go on without ', head)
        self.assertIn(palette.ROLES['you'], head.rsplit('without', 1)[1])  # "you" keeps the human's rose.


# The terminal's 16 colour slots by name (tmux, micro): palette.TERMINAL gives each its colour.
SLOTS = {name: number for number, name in enumerate(('black', 'red', 'green', 'yellow', 'blue', 'magenta', 'cyan', 'white'))}
SLOTS.update({'bright' + name: number + 8 for name, number in list(SLOTS.items())})


def css_rules(text):
    """{selector: {property: value}} of a stylesheet, comments dropped, each selector of a group on its own."""
    rules = {}
    for selectors, body in re.findall(r'([^{}]+)\{([^}]*)\}', re.sub(r'/\*.*?\*/', '', text, flags=re.S)):
        declarations = dict((key.strip(), value.strip()) for key, value in
                            (part.split(':', 1) for part in body.split(';') if ':' in part))
        for selector in selectors.split(','):
            rules.setdefault(' '.join(selector.split()), {}).update(declarations)
    return rules


def pinned_chosen_row():
    """The chosen row's rule as manifests/standards-allowlist.toml pins it: the value the stylesheet's fill is checked
    against, kept apart from the stylesheet so a test never carries a colour of its own (decision: chosen-row-fill)."""
    allow = tomllib.loads((support.REPO / 'manifests/standards-allowlist.toml').read_text())
    entry = next(e for e in allow['colour'] if e['path'] == 'payload/workspace/dialog-theme/gtk-4.0/gtk.css')
    line = next(l for l in entry['allow'] if l.startswith('columnview > listview > row:selected'))
    return css_rules(line)['columnview > listview > row:selected']


def tmux_style(value):
    return dict(part.split('=', 1) for part in value.split(',') if '=' in part)


class CopiesMeanTheSame(unittest.TestCase):
    """Each declared copy (manifests/standards-allowlist.toml, kind "copy") holds the palette's colour for each meaning
    it shows: a palette value in the wrong place passes the colour check, but not these."""

    def test_the_pane_labels_show_states_in_their_colours(self):
        conf = (HOME / '.config/tmux/workspace.conf').read_text()
        line = next(l for l in conf.splitlines() if l.startswith('set -g pane-border-format'))
        working = re.search(r'#\{m/r:\^\(Working\|[^)]*\),#\{@workspace_status\}\},#\[fg=(#[0-9a-f]{6})\]', line)[1]
        finished = re.search(r'#\{==:#\{@workspace_status\},Finished\},#\[fg=(#[0-9a-f]{6})\]', line)[1]
        needs = re.search(r'#\{m/r:\^\(Needs input\|[^)]*\)\$,#\{@workspace_status\}\},#\[fg=(#[0-9a-f]{6})\]', line)[1]
        paused, rest = re.search(r'#\{==:#\{@workspace_status\},Paused\},#\[fg=(#[0-9a-f]{6})\],#\[fg=(#[0-9a-f]{6})\]',
                                 line).groups()
        flag = re.search(r'#\{@pair_flag\},#\[fg=(#[0-9a-f]{6})\]#\{\?#\{@pair_flag_lit\}', line)[1]
        self.assertEqual((working, finished, needs, paused, rest, flag),
                         (palette.ACTIVE, palette.DONE, palette.PROBLEM, palette.PAUSED, palette.SIDE, palette.PAUSED))
        borders = dict(re.findall(r"^set -g (pane(?:-active)?-border-style) '([^']*)'", conf, re.M))
        self.assertEqual(tmux_style(borders['pane-border-style'])['fg'], palette.EDGE)
        self.assertEqual(tmux_style(borders['pane-active-border-style'])['fg'], palette.READ)

    def test_both_tmux_configs_draw_the_menus_alike(self):
        # The right-click menus: white words on black, the row under the pointer rose, the border in the grey slot.
        for name in ('workspace.conf', 'agent-terminal.conf'):
            conf = (HOME / '.config/tmux' / name).read_text()
            styles = {key: tmux_style(value) for key, value in
                      re.findall(r"^set -g (menu(?:-selected|-border)?-style) '([^']*)'", conf, re.M)}
            self.assertEqual(styles['menu-style'], {'bg': palette.BACKGROUND, 'fg': palette.READ}, name)
            self.assertEqual(styles['menu-selected-style']['fg'], palette.ROLES['you'], name)
            self.assertEqual(palette.TERMINAL[SLOTS[styles['menu-border-style']['fg']]], palette.SIDE, name)
            notice = tmux_style(re.search(r"^set -g message-style '([^']*)'", conf, re.M)[1])
            self.assertEqual(notice, {'bg': palette.BACKGROUND, 'fg': palette.TEXT}, name)

    def test_the_dialog_stylesheet_beyond_its_buttons(self):
        rules = css_rules((WS / 'dialog-theme/gtk-4.0/gtk.css').read_text())
        root, window = rules[':root'], rules['window.messagedialog']
        self.assertEqual((root['--accent-color'], root['--accent-bg-color'], root['--destructive-color'],
                          root['--border-color'], root['--window-bg-color'], root['--window-fg-color']),
                         (palette.ROLES['you'], palette.ROLES['you'], palette.PROBLEM, palette.EDGE, palette.BACKGROUND,
                          palette.TEXT))
        self.assertEqual((window['background-color'], window['color']), (palette.BACKGROUND, palette.TEXT))
        # The chosen row (decision: chosen-row-fill): the pinned clearer fill and rose words; no bar, and box-shadow
        # written out as none so no shadow of the theme underneath comes through. Outlines, the keyboard's own focus
        # ring, are left alone.
        chosen = rules['columnview > listview > row:selected']
        self.assertEqual(chosen['color'], palette.ROLES['you'])
        self.assertEqual(chosen.get('box-shadow'), 'none')
        self.assertEqual(chosen['background-color'], pinned_chosen_row()['background-color'])
        self.assertEqual(chosen, pinned_chosen_row())
        self.assertNotIn('outline', chosen)
        self.assertNotEqual(chosen['background-color'].lower(),
                            rules['columnview > listview > row:hover']['background-color'].lower())
        rows = {selector: rule for selector, rule in rules.items() if 'columnview > listview > row' in selector}
        self.assertEqual({selector: rule['box-shadow'] for selector, rule in rows.items()
                          if rule.get('box-shadow', 'none') != 'none'}, {})   # no bar on any dialog list row
        self.assertEqual(rules['columnview > listview > row']['color'], palette.TEXT)
        self.assertEqual(rules['window.messagedialog .message-area box > label']['color'], palette.SIDE)  # Explanations.
        # The scroll bar that stays: a track in the edge grey, its slider in the side grey, long enough to be taken.
        stays = 'window.messagedialog scrollbar.vertical:not(.overlay-indicator) > range > trough'
        self.assertEqual((rules[stays]['background-color'], rules[stays + ' > slider']['background-color']),
                         (palette.EDGE, palette.SIDE))
        self.assertEqual(rules[stays + ' > slider']['min-height'], '48px')

    def test_the_clipboard_list(self):
        css = (HOME / '.local/share/gnome-shell/extensions/clipboard-list@linux-terminal-agents-workbench/'
                      'stylesheet.css').read_text()
        rules = css_rules(css)
        colour = {selector: rules[selector].get('color') for selector in rules}
        self.assertEqual(rules['.clipboard-list-dialog']['background-color'], palette.BACKGROUND)
        self.assertEqual(rules['.clipboard-list-item:selected .clipboard-list-bar']['background-color'], palette.ROLES['you'])
        self.assertEqual((colour['.clipboard-list-item:selected .clipboard-list-text'], colour['.clipboard-list-text'],
                          colour['.clipboard-list-size'], colour['.clipboard-list-close']),
                         (palette.ROLES['you'], palette.TEXT, palette.SIDE, palette.PROBLEM))
        # Ages: the last 15 minutes green, the last hour blue, older coral (the Workspaces list's older ages).
        self.assertEqual((colour['.clipboard-list-age.fresh'], colour['.clipboard-list-age.recent'],
                          colour['.clipboard-list-age.older']), (palette.DONE, palette.TIME, palette.AGE_OLDER))
        # The kind of copy is in the orchestrator's purple: a second meaning, recorded as an open question (P3).
        self.assertEqual(colour['.clipboard-list-kind'], palette.ROLES['orchestrator'])

    def test_the_prompt(self):
        import tomllib
        prompt = tomllib.loads((HOME / '.config/starship.toml').read_text())

        def colour(style):
            return re.search(r'#[0-9a-f]{6}', style)[0]
        self.assertEqual((colour(prompt['character']['success_symbol']), colour(prompt['character']['error_symbol'])),
                         (palette.DONE, palette.PROBLEM))
        self.assertEqual((colour(prompt['time']['style']), colour(prompt['cmd_duration']['style'])),
                         (palette.TIME, palette.TIME))
        self.assertEqual((colour(prompt['username']['style_user']), colour(prompt['username']['style_root'])),
                         (palette.ROLES['you'], palette.PROBLEM))
        for part in ('directory', 'git_branch', 'hostname'):
            self.assertEqual(colour(prompt[part]['style']), palette.TEXT, part)

    def test_the_editor_scheme_uses_the_slots_by_meaning(self):
        links = dict(re.findall(r'^color-link (\S+) "([^"]*)"', (HOME / '.config/micro/colorschemes/amoled.micro')
                                .read_text(), re.M))

        def slot(name):
            return palette.TERMINAL[SLOTS[links[name].split()[-1].split(',')[0]]]
        for name, meaning in (('error', palette.PROBLEM), ('error-message', palette.PROBLEM),
                              ('gutter-error', palette.PROBLEM), ('diff-deleted', palette.PROBLEM),
                              ('gutter-warning', palette.PAUSED), ('diff-added', palette.DONE),
                              ('comment', palette.SIDE), ('default', palette.READ)):
            self.assertEqual(slot(name), meaning, name)

    def test_the_file_managers_buttons(self):
        # The Directory's buttons: Up green, Actions rose, Close amber. The plain Yazi's buttons carry no meaning, so
        # they hold no meaning colour.
        sidebar = (HOME / '.config/yazi-sidebar/init.lua').read_text()
        buttons = dict(re.findall(r'label = "[^"]*?(\w+) ", action = "\w+", colour = "(#[0-9a-f]{6})"', sidebar))
        # Close leaves things as they are: the palette's colour for such a button (amber, as on the dialogs' Close),
        # never red, which means needs you.
        self.assertEqual(buttons, {'Up': palette.DONE, 'Actions': palette.ROLES['you'],
                                   'Close': palette.BUTTON_COLOURS[palette.button_kind('Close')]})
        self.assertEqual(buttons['Close'], palette.PAUSED)
        plain = (HOME / '.config/yazi/init.lua').read_text()
        meanings = {palette.TIME, palette.DONE, palette.PROBLEM, palette.PAUSED, *palette.ROLES.values()}
        self.assertFalse(meanings & set(re.findall(r'#[0-9a-f]{6}', plain)))

    def test_the_dock_icon_draws_the_pair_in_their_colours(self):
        svg = (HOME / '.local/share/icons/hicolor/scalable/apps/workspace-agents.svg').read_text()
        prompts = re.findall(r'<path d="M8 9l3 3l-3 3M13 15l3 0"[^>]*stroke="(#[0-9a-f]{6})"', svg)
        dots = re.findall(r'<circle [^>]*fill="(#[0-9a-f]{6})"', svg)
        pair = [palette.ROLES['orchestrator'], palette.ROLES['coder']]
        self.assertEqual((prompts, dots), (pair, pair))
        self.assertIn(f'stroke="{palette.TEXT}"', svg)   # The message passing between them.

    def test_the_pinned_star_is_the_palettes_gold(self):
        # The star of a pinned workspace, beside the dialog that shows it (decision: workspaces-kept-and-pinned): one
        # polygon, filled and edged in palette.PINNED, round-joined, the sample's five points with wide inner corners.
        svg = (HOME / '.local/share/workspace/pinned-star.svg').read_text()
        self.assertEqual(set(re.findall(r'#[0-9a-fA-F]{6}', svg)), {palette.PINNED})
        shape = re.search(r'<polygon points="([^"]+)" fill="(#\w+)" stroke="(#\w+)" stroke-width="([\d.]+)" '
                          r'stroke-linejoin="round"/>', svg)
        self.assertIsNotNone(shape, svg)
        points = [tuple(map(float, p.split(','))) for p in shape[1].split()]
        radii = [((x - 8) ** 2 + (y - 8.6) ** 2) ** 0.5 for x, y in points]
        self.assertEqual(len(points), 10)
        self.assertEqual({round(r, 1) for r in radii[0::2]}, {6.2})          # the tips
        self.assertEqual({round(r, 1) for r in radii[1::2]}, {3.9})          # the wide inner corners
        self.assertEqual((shape[2], shape[3], shape[4]), (palette.PINNED, palette.PINNED, '3.4'))
        self.assertIn('viewBox="0 0 16 16"', svg)


class TwentyFourHourClock(unittest.TestCase):
    """Times only on the 24-hour clock, everywhere ("17:35", no other format)."""

    def test_terminals_and_the_desktop_use_a_24_hour_time_locale(self):
        # The installer merges this block into ~/.bashrc; staging writes files only, so read the block itself.
        bashrc = (support.REPO / 'payload/terminal/shell/bashrc.sh').read_text()
        session = (HOME / '.config/environment.d/50-time-24h.conf').read_text()
        shell = re.search(r'^export LC_TIME=(\S+)$', bashrc, re.M)[1]
        desktop = re.search(r'^LC_TIME=(\S+)$', session, re.M)[1]
        self.assertEqual(shell, desktop)
        import subprocess
        fmt = subprocess.run(['locale', 't_fmt', 'd_t_fmt'], capture_output=True, text=True,
                             env=dict(os.environ, LC_ALL='', LC_TIME=shell)).stdout
        self.assertIn('%H', fmt)
        for twelve in ('%I', '%p', '%r', '%l'):
            self.assertNotIn(twelve, fmt)

    def test_the_prompt_clock_is_24_hour(self):
        toml = (HOME / '.config/starship.toml').read_text()
        self.assertIn('time_format = "%H:%M"', toml)
        self.assertNotIn('use_12hr = true', toml)

    def test_claudes_theme_uses_the_meaning_colours(self):
        overrides = json.loads((HOME / '.claude/themes/amoled.json').read_text())['overrides']
        self.assertEqual((overrides['success'], overrides['error'], overrides['warning'], overrides['briefLabelYou']),
                         (palette.DONE, palette.PROBLEM, palette.PAUSED, palette.ROLES['you']))


class Lists(unittest.TestCase):
    """workspace.choose() shows rows in colour through the own dialog, and falls back to zenity when it cannot run."""

    def fake(self, code, printed=''):
        folder = Path(tempfile.mkdtemp())
        seen = folder / 'spec.json'
        script = folder / 'listbox.py'
        script.write_text(f'import sys\nopen({str(seen)!r}, "w").write(sys.stdin.read())\n'
                          f'print({printed!r}) if {printed!r} else None\nsys.exit({code})\n')
        script.chmod(script.stat().st_mode | stat.S_IEXEC)
        return script, seen

    def workspace(self, listbox):
        os.environ['WORKSPACE_LISTBOX'] = str(listbox)
        try:
            return workspace_loader.load('workspace_under_test', WS / 'workspace.py')
        finally:
            del os.environ['WORKSPACE_LISTBOX']

    def test_rows_reach_the_own_dialog_in_colour(self):
        script, seen = self.fake(0, 'b')
        ws = self.workspace(script)
        chosen = ws.choose('Four agents · Researcher', [('a', 'Agent 2 · Codex'), ('b', "Answer the orchestrator's question")],
                           extra=('--extra-button=Back',), ok_label='Choose')
        self.assertEqual(chosen, 'b')
        spec = json.loads(seen.read_text())
        self.assertIn(palette.ROLES['researcher'], spec['title'])
        self.assertIn(palette.ROLES['orchestrator'], spec['rows'][1][1])
        self.assertEqual((spec['ok'], spec['extra']), ('Choose', ['Back']))

    def test_when_the_own_dialog_cannot_run_zenity_is_used(self):
        script, _ = self.fake(3)
        ws = self.workspace(script)
        calls = []
        ws.run = lambda args, **kw: (calls.append(args), type('R', (), {'stdout': 'x\n', 'returncode': 0})())[1]
        self.assertEqual(ws.choose('Pick', [('x', 'Row')]), 'x')
        self.assertEqual(calls[0][0], 'zenity')

    def test_notes_and_typing_boxes_use_the_own_dialog_too(self):
        # 2026-12-12: so their buttons carry their colours like every other box; zenity when it cannot run.
        script, seen = self.fake(0)
        ws = self.workspace(script)
        self.assertEqual(ws.dialog('info', 'Workspace', 'Saved at 17:35.'), '')
        spec = json.loads(seen.read_text())
        self.assertEqual((spec['ok'], spec['cancel'], 'rows' in spec, 'fields' in spec), ('OK', None, False, False))
        self.assertEqual(spec['facts'], ['Saved at 17:35.'])   # plain: the renderer paints it, the time in blue
        script, seen = self.fake(0, 'notes.md')
        ws = self.workspace(script)
        self.assertEqual(ws.dialog('entry', 'Rename', 'New name:', '--entry-text=old.md'), 'notes.md')
        spec = json.loads(seen.read_text())
        self.assertEqual((spec['cancel'], spec['fields'][0]['text']), ('Cancel', 'old.md'))
        script, _ = self.fake(3)
        ws = self.workspace(script)
        calls = []
        ws.run = lambda args, **kw: (calls.append(args), type('R', (), {'stdout': '', 'returncode': 0})())[1]
        ws.dialog('error', 'Workspace', 'It failed.')
        self.assertEqual(calls[0][:2], ['zenity', '--error'])

    def test_the_relays_question_uses_the_own_dialog(self):
        script, seen = self.fake(0)
        os.environ['WORKSPACE_LISTBOX'] = str(script)
        try:
            relay = relay_loader.load(HOME / '.local/bin/agent-pair', 'agent_pair_question')
            self.assertEqual(relay.dialog('--question', '--width=440', '--title=Unpair', '--text=End this relay?',
                                          '--ok-label=Unpair', '--cancel-label=Keep the relay'), '')
        finally:
            del os.environ['WORKSPACE_LISTBOX']
        spec = json.loads(seen.read_text())
        self.assertEqual((spec['ok'], spec['cancel'], spec['window_title'], spec['text']),
                         ('Unpair', 'Keep the relay', 'Unpair', 'End this relay?'))


class ButtonsAndAges(unittest.TestCase):
    """Buttons by what they do (a faint edge, rose on hover); ages in the Workspaces list."""

    def test_each_label_has_its_kind(self):
        kinds = {label: palette.button_kind(label) for label in (
            'Open', 'Choose', 'Start', 'Send answer', 'Pair', 'Unpair', 'Stop both agents', 'New', 'Create', 'OK',
            'Yes', 'Cancel', 'No', 'Close', 'Keep the relay', 'Back', 'Other folder', 'Pin', 'Unpin', 'Pin or unpin')}
        self.assertEqual({k for k, v in kinds.items() if v == 'go'},
                         {'Open', 'Choose', 'Start', 'Send answer', 'Pair', 'Unpair', 'Stop both agents'})
        self.assertEqual({k for k, v in kinds.items() if v == 'yes'}, {'New', 'Create', 'OK', 'Yes'})
        self.assertEqual({k for k, v in kinds.items() if v == 'hold'}, {'Cancel', 'No', 'Close', 'Keep the relay'})
        self.assertEqual({k for k, v in kinds.items() if v == 'plain'}, {'Back', 'Other folder'})
        self.assertEqual({k for k, v in kinds.items() if v == 'pin'}, {'Pin', 'Unpin', 'Pin or unpin'})
        self.assertEqual(palette.BUTTON_COLOURS['hold'], palette.PAUSED)  # Amber, never red (red = needs you).
        # Purple for Pin and Unpin: the orchestrator's, free in the Workspaces list (decision: workspaces-kept-and-pinned).
        self.assertEqual(palette.BUTTON_COLOURS['pin'], palette.ROLES['orchestrator'])
        self.assertEqual(palette.PINNED, palette.ROLES['auditor'])

    def test_the_stylesheet_tints_at_rest_and_turns_rose_on_hover(self):
        css = (WS / 'dialog-theme/gtk-4.0/gtk.css').read_text()
        rules = [line for line in css.splitlines() if line.startswith('window.messagedialog .response-area > button')]
        tints = {kind: next(l for l in rules if f'button.tint-{kind} ' in l) for kind in ('go', 'yes', 'hold', 'pin')}
        for kind, rule in tints.items():
            self.assertIn(f'alpha({palette.BUTTON_COLOURS[kind]}, ', rule)
        hover = next(i for i, l in enumerate(rules) if 'button:hover' in l)
        self.assertIn(f'color: {palette.ROLES["you"]}', rules[hover])
        self.assertIn(f'border-color: {palette.ROLES["you"]}', rules[hover])
        # Same weight for every rule, so the order decides: hover after every edge rule.
        self.assertGreater(hover, max(rules.index(rule) for rule in tints.values()))
        self.assertFalse(any(palette.ROLES['you'] in l for l in rules if ':hover' not in l))  # No rose at rest.
        self.assertIn('label.message-words { color: #e4e4e4; }', css)  # A note's words are white.

    def test_the_workspaces_list_colours_active_and_ages(self):
        ws = workspace_loader.load('workspace_ages', WS / 'workspace.py')
        now = __import__('time').time()
        active = ws.active_label('Workspace 2')
        self.assertEqual(active, 'Active · Workspace 2')  # Plain words for zenity and the tests.
        self.assertIn(f'<span foreground="{palette.TIME}">Active</span>', active.markup)
        for seconds, colour in ((600, palette.DONE), (23 * 3600, palette.DONE), (86400 + 60, palette.ROLES['coder']),
                                (20 * 86400, palette.ROLES['coder'])):
            self.assertIn(colour, ws.last_used(now - seconds).markup, seconds)
        self.assertNotIn(palette.TIME, ws.last_used(now - 3600).markup)  # An age is not a clock time.


if __name__ == '__main__':
    unittest.main()
