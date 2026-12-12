#!/usr/bin/env python3
"""Roles come from one catalogue (payload/shared/roles.toml), and the palette's painters build their role words from it.

A role added to the catalogue, with its colour in the palette, is coloured by marks(), pango(), tmux(), ansi() and
terminal() with no other edit. Every role the relay knows (the pair and the four agents) is in the catalogue, and each
role has one colour, the same on every painter, the relay's strip painter included.
Run: tests/run.py palette (or run this file directly)."""
import html
import importlib.machinery
import importlib.util
import os
import shutil
import sys
import tempfile
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))
import support  # noqa: E402
from relay.legacy_split import relay_loader  # noqa: E402

HOME = support.home()   # the staged home, never the real one
WS = HOME / '.local/share/workspace'
SYNTHETIC = '#123abc'   # allow-colour: a made-up role's colour, written into a scratch copy of the palette only


def load(name, path):
    loader = importlib.machinery.SourceFileLoader(name, str(path))
    spec = importlib.util.spec_from_loader(name, loader)
    module = importlib.util.module_from_spec(spec)
    loader.exec_module(module)
    return module


palette = load('palette_under_test', WS / 'palette.py')


def escape(colour, bold=True):
    r, g, b = palette.rgb(colour)
    return f'\x1b[{"1;" if bold else ""}38;2;{r};{g};{b}m'


def painted(module, word, colour):
    """Which painters colour this word, exactly, in this colour: {painter: True/False}."""
    return {
        'marks': [(0, len(word), colour)] == module.marks(word),
        'pango': module.pango(word) == f'<span foreground="{colour}"><b>{html.escape(word, quote=False)}</b></span>',
        'tmux': module.tmux(word) == f'#[fg={colour}]{word}#[fg=default]',
        'ansi': module.ansi(word) == f'{escape(colour)}{word}\x1b[0m',
        'terminal': module.terminal(word) == f'{escape(colour)}{word}\x1b[0m',
    }


class Scratch(unittest.TestCase):
    """A scratch copy of the installed palette and its catalogue, to change without touching the staged home."""

    def setUp(self):
        self.folder = Path(tempfile.mkdtemp(prefix='role-paint-'))
        self.addCleanup(shutil.rmtree, self.folder, True)
        for name in ('palette.py', 'roles.toml'):
            shutil.copy(WS / name, self.folder / name)

    def add_colour(self, key, colour):
        """The one edit a new role needs outside the catalogue: its colour, a new entry in ROLE_COLOURS."""
        source = (self.folder / 'palette.py').read_text()
        changed = source.replace('ROLE_COLOURS = {\n', f"ROLE_COLOURS = {{\n    {key!r}: {colour!r},\n", 1)
        self.assertNotEqual(changed, source, 'ROLE_COLOURS = { not found in the palette')
        (self.folder / 'palette.py').write_text(changed)

    def add_role(self, entry):
        with open(self.folder / 'roles.toml', 'a') as file:
            file.write('\n[[role]]\n' + entry)

    def palette(self, name):
        return load(name, self.folder / 'palette.py')


class ANewRole(Scratch):
    def setUp(self):
        super().setUp()
        self.add_colour('planner', SYNTHETIC)
        self.add_role('id = "planner"\nname = "Planner"\ncolour = "planner"\naliases = ["planning lead"]\n')
        self.changed = self.palette('palette_with_a_planner')

    def test_every_painter_colours_it_with_no_other_edit(self):
        for word in ('Planner', 'planner', 'planners', "the planner's", 'PLANNING LEAD', 'planning leads'):
            shown = word.removeprefix('the ')
            found = painted(self.changed, shown, SYNTHETIC)
            self.assertEqual(found, dict.fromkeys(found, True), word)
        line = 'At 14:30 the planner asked the coder, and you answered the planning lead.'
        colours = [colour for _, _, colour in self.changed.marks(line)]
        self.assertEqual(colours, [palette.TIME, SYNTHETIC, palette.ROLES['coder'], palette.ROLES['you'], SYNTHETIC])
        self.assertEqual(self.changed.ROLES['planner'], SYNTHETIC)
        self.assertEqual(self.changed.role('Planning lead').id, 'planner')

    def test_the_relays_strip_paints_it_too(self):
        # The relay's strip painter takes its role words from the palette it loads (WORKSPACE_PALETTE), so the scratch
        # copy's new role is coloured on the strip with no edit to the relay. "Relay" stays white, as on its label.
        before = os.environ.get('WORKSPACE_PALETTE')
        os.environ['WORKSPACE_PALETTE'] = str(self.folder / 'palette.py')
        try:
            relay = relay_loader.load(HOME / '.local/bin/agent-pair', 'agent_pair_with_a_planner')
        finally:
            if before is None:
                del os.environ['WORKSPACE_PALETTE']
            else:
                os.environ['WORKSPACE_PALETTE'] = before
        line = relay.colour("Relay: the planner's question waits 20 minutes for you", relay.GREY)
        self.assertIn(escape(SYNTHETIC) + "planner's\x1b[0m", line)
        self.assertIn(escape(palette.TIME) + '20 minutes\x1b[0m', line)
        self.assertIn(escape(palette.ROLES['you']) + 'you\x1b[0m', line)
        self.assertIn(escape(palette.TEXT) + 'Relay\x1b[0m', line)
        self.assertNotIn(escape(palette.ROLES['you']) + 'you', relay.colour('waits for you', relay.GREY, you=False))
        self.assertEqual(relay.colour('the planner at 17:35', relay.GREY, names=False).count(escape(SYNTHETIC)), 0)

    def test_the_installed_palette_does_not_know_it(self):
        # The scratch copy alone learnt the role: the test reads what the copy built, not something always there.
        self.assertEqual(palette.marks('the planner'), [])
        self.assertIsNone(palette.role('planner'))

    def test_the_only_change_to_the_palette_is_its_colour(self):
        before = (WS / 'palette.py').read_text().splitlines()
        after = (self.folder / 'palette.py').read_text().splitlines()
        self.assertEqual([line for line in after if line not in before], [f"    'planner': {SYNTHETIC!r},"])


class AWrongCatalogue(Scratch):
    """A catalogue the palette cannot use stops the import with an ImportError: every program that loads the palette
    by path guards that load, and carries on as it does without a palette instead of crashing."""

    def test_a_role_without_a_colour(self):
        self.add_role('id = "planner"\nname = "Planner"\ncolour = "planner"\n')
        with self.assertRaisesRegex(ImportError, r'planner.*colour'):
            self.palette('palette_no_colour')

    def test_a_word_two_roles_claim(self):
        self.add_colour('planner', SYNTHETIC)
        self.add_role('id = "planner"\nname = "Planner"\ncolour = "planner"\naliases = ["Coder"]\n')
        with self.assertRaisesRegex(ImportError, r'coder'):
            self.palette('palette_word_twice')

    def test_no_catalogue(self):
        (self.folder / 'roles.toml').unlink()
        with self.assertRaisesRegex(ImportError, 'roles.toml'):
            self.palette('palette_no_catalogue')

    def test_broken_toml(self):
        (self.folder / 'roles.toml').write_text('[[role]\nid = ')
        with self.assertRaisesRegex(ImportError, 'roles.toml'):
            self.palette('palette_broken_catalogue')


class EveryRole(unittest.TestCase):
    def test_each_role_has_a_colour_of_its_own(self):
        colours = [role.colour for role in palette.CATALOGUE]
        self.assertEqual(len(set(colours)), len(colours), 'two roles share a colour')
        self.assertEqual(sorted(role.colour_key for role in palette.CATALOGUE), sorted(palette.ROLE_COLOURS),
                         'a colour in ROLE_COLOURS with no role, or a role whose colour is elsewhere')
        others = {palette.TIME, palette.DONE, palette.PROBLEM, palette.PAUSED, palette.READ, palette.TEXT, palette.SIDE,
                  palette.EDGE, palette.BACKGROUND}
        self.assertFalse(others & set(colours), 'a role colour that also means something else')
        self.assertEqual(palette.ROLES, {role.id: role.colour for role in palette.CATALOGUE})
        self.assertEqual([role.id for role in palette.CATALOGUE if role.person], ['you'])

    def test_every_word_of_every_role_on_every_painter(self):
        for role in palette.CATALOGUE:
            forms = {word for word in role.words} | {word.upper() for word in role.words} | {role.name}
            if not role.person:
                forms |= {word + 's' for word in role.words} | {word + "'s" for word in role.words}
            for word in sorted(forms):
                found = painted(palette, word, role.colour)
                self.assertEqual(found, dict.fromkeys(found, True), (role.id, word))

    def test_the_person_is_left_plain_where_you_is_an_agent(self):
        for word in next(role for role in palette.CATALOGUE if role.person).words:
            self.assertEqual(palette.marks(word, you=False), [], word)
            self.assertEqual(palette.pango(word, you=False), word)
        self.assertEqual(palette.marks('reply to your request #3'), [])

    def test_legacy_ids_resolve_but_are_never_painted(self):
        self.assertEqual(palette.role('top').id, 'orchestrator')
        self.assertEqual(palette.marks('the top of the list'), [])

    def test_a_pane_name_is_not_a_role(self):
        self.assertIsNone(palette.role('Agent 3'))
        self.assertEqual(palette.marks('Agent 3'), [])


def relay_roles():
    """Every role name the relay works with today: {where: names}. Fails when a roster is not found where it was, so a
    move of the relay's code shows here instead of leaving this test checking nothing."""
    relay = relay_loader.load(HOME / '.local/bin/agent-pair', 'agent_pair_roles')   # the program and its wb_relay package
    v3 = HOME / '.local/share/agent-pair/v3'
    sys.path.insert(0, str(v3))
    try:
        words, controls = load('v3_words_roles', v3 / 'words.py'), load('v3_controls_roles', v3 / 'controls.py')
    finally:
        sys.path.remove(str(v3))
    return relay, {
        'pair': relay.SHAPE_ORDER['pair'], 'four': relay.SHAPE_ORDER['four'], 'members': relay.MEMBER_ROLES,
        'hook roles': relay.HOOK_ROLES, 'four (v2)': relay.FOUR_ROLES, 'four (v2) legacy': tuple(relay.FOUR_LEGACY_ROLES),
        'four (v3) words': words.ROLES, 'four (v3) panes': tuple(controls.AGENT),
    }


class TheRelaysRoles(unittest.TestCase):
    def test_every_role_the_relay_knows_is_in_the_catalogue(self):
        _, rosters = relay_roles()
        self.assertEqual(set(rosters['pair']), {'orchestrator', 'coder'})
        self.assertEqual(set(rosters['four']), {'orchestrator', 'researcher', 'auditor', 'coder'})
        for where, names in rosters.items():
            for name in names:
                self.assertIsNotNone(palette.role(name), f'{where}: {name}')
        legacy = {name for names in rosters.values() for name in names} - set(palette.ROLES)
        self.assertEqual(legacy, {'top'})   # The only stored id that is not a role's id today.

    def test_the_relays_strip_paints_each_role_in_the_same_colour(self):
        # The strip (the relay's colour()) takes its role words from the palette's marks(): it agrees for every role
        # in the catalogue (a new role: ANewRole.test_the_relays_strip_paints_it_too).
        relay, _ = relay_roles()
        for role in palette.CATALOGUE:
            for word in role.words:
                r, g, b = palette.rgb(role.colour)
                self.assertIn(f'38;2;{r};{g};{b}m{word}', relay.colour(word, relay.WHITE), (role.id, word))
        self.assertEqual(relay.ROLE_HEX, palette.ROLES)


if __name__ == '__main__':
    unittest.main()
