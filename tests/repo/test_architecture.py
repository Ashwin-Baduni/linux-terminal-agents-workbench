#!/usr/bin/env python3
"""manifests/architecture.toml against the repository: every file in exactly one code component, every shipped file in
its component's install bundle, every name and test file it mentions real. Also the glob matcher the map is read with.

Reads this checkout's files only (no staged home is needed). Run: tests/run.py repo, or this file directly."""
from pathlib import Path
import sys
import unittest

REPO = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(REPO / 'tools/ci'))
import architecture  # noqa: E402


class Globs(unittest.TestCase):
    def test_a_star_stays_inside_a_folder(self):
        self.assertTrue(architecture.matches('docs/*.md', 'docs/install.md'))
        self.assertFalse(architecture.matches('docs/*.md', 'docs/media/x.md'))
        self.assertTrue(architecture.matches('*.md', 'README.md'))
        self.assertTrue(architecture.matches('*.md', '.agent_log.md'))
        self.assertFalse(architecture.matches('*.md', 'docs/install.md'))

    def test_two_stars_cross_folders(self):
        self.assertTrue(architecture.matches('payload/terminal/**', 'payload/terminal/ghostty/themes/amoled-black'))
        self.assertTrue(architecture.matches('payload/terminal/**', 'payload/terminal/starship.toml'))
        self.assertFalse(architecture.matches('payload/terminal/**', 'payload/terminal'))
        self.assertFalse(architecture.matches('payload/terminal/**', 'payload/terminalx/a'))
        self.assertTrue(architecture.matches('**/README.md', 'README.md'))
        self.assertTrue(architecture.matches('**/README.md', 'tests/agents/README.md'))
        self.assertTrue(architecture.matches('tests/**/test_*.py', 'tests/test_a.py'))
        self.assertTrue(architecture.matches('tests/**/test_*.py', 'tests/relay/unit/test_a.py'))
        self.assertFalse(architecture.matches('tests/**/test_*.py', 'tests/relay/unit/helper.py'))

    def test_a_question_mark_is_one_character_inside_a_folder(self):
        self.assertTrue(architecture.matches('a/b?.py', 'a/b1.py'))
        self.assertFalse(architecture.matches('a/b?.py', 'a/b12.py'))
        self.assertFalse(architecture.matches('a?b', 'a/b'))

    def test_everything_else_matches_itself(self):
        name = 'payload/workspace/nautilus/Open Workspace Here'
        self.assertTrue(architecture.matches(name, name))
        self.assertTrue(architecture.matches('payload/clipboard/clipboard-list@x/**', 'payload/clipboard/clipboard-list@x/a.js'))
        self.assertTrue(architecture.matches('a+b(c)[d].py', 'a+b(c)[d].py'))
        self.assertFalse(architecture.matches('a.py', 'axpy'))
        self.assertFalse(architecture.matches('a.py', 'a.py.bak'))
        self.assertFalse(architecture.matches('a.py', 'x/a.py'))

    def test_a_glob_is_a_relative_path(self):
        for bad in ('', '/etc/x', 'docs/'):
            with self.assertRaises(ValueError):
                architecture.glob_regex(bad)


def broken(changes):
    """The real map with {(component, field): value} changed, for the tests that show a problem is caught."""
    arch = architecture.load(REPO)
    for (name, field), value in changes.items():
        setattr(arch.components[name], field, value)
    return arch


class Problems(unittest.TestCase):
    """The checks themselves catch what they should (deliberately broken inputs)."""

    @classmethod
    def setUpClass(cls):
        cls.files = architecture.repository_files(REPO)
        cls.shipped, cls.manifest = architecture.shipped(REPO)

    def problems(self, arch, files=None, shipped=None):
        return architecture.problems(arch, self.files if files is None else files,
                                     self.shipped if shipped is None else shipped, set(self.manifest.components),
                                     lambda path: (REPO / path).is_file())

    def test_a_file_outside_every_component_is_reported(self):
        found = self.problems(architecture.load(REPO), files=self.files + ['payload/workspace/stray.py'])
        self.assertIn("payload/workspace/stray.py: in no component (add it to a component's paths or tests)", found)

    def test_a_file_in_two_components_is_reported(self):
        arch = broken({('menu', 'paths'): ['payload/workspace/menu.py', 'payload/workspace/palette.py']})
        self.assertIn('payload/workspace/palette.py: in more than one component (palette, menu)', self.problems(arch))

    def test_a_shipped_file_in_another_bundles_component_is_reported(self):
        arch = broken({('palette', 'install'): 'terminal'})
        self.assertIn('payload/workspace/palette.py: installed by workspace, but its component palette says terminal',
                      self.problems(arch))

    def test_unknown_names_and_missing_tests_are_reported(self):
        arch = broken({('budget', 'uses'): {'palette': {'import'}, 'nowhere': {'cli'}},
                         ('budget', 'contracts'): {'palette': 'tests/no_such_test.py'}})
        found = self.problems(arch)
        self.assertIn('component budget: names unknown component "nowhere"', found)
        self.assertIn('component budget: test file tests/no_such_test.py does not exist', found)
        self.assertIn('component budget: a contract test for palette, but no cli or files edge to it', found)

    def test_a_copy_needs_an_agreement_test(self):
        arch = broken({('terminal', 'agreements'): {}})
        self.assertIn('component terminal: copies palette but names no agreement test', self.problems(arch))

    def test_a_misspelt_path_is_reported(self):
        arch = broken({('palette', 'paths'): ['payload/workspace/pallete.py']})
        found = self.problems(arch)
        self.assertIn('component palette: payload/workspace/pallete.py does not exist', found)
        self.assertIn('payload/workspace/palette.py: in no component (add it to a component\'s paths or tests)', found)


class TheRepository(unittest.TestCase):
    def test_the_map_is_sound(self):
        files = architecture.repository_files(REPO)
        shipped, manifest = architecture.shipped(REPO)
        self.assertGreater(len(files), 100)
        found = architecture.problems(architecture.load(REPO), files, shipped, set(manifest.components),
                                      lambda path: (REPO / path).is_file())
        self.assertEqual(found, [], '\n' + '\n'.join(found))

    def test_every_install_bundle_has_a_code_component(self):
        arch = architecture.load(REPO)
        _, manifest = architecture.shipped(REPO)
        self.assertEqual(set(manifest.components), {c.install for c in arch.components.values() if c.install})

    def test_the_harness_and_the_map_select_everything(self):
        arch = architecture.load(REPO)
        for path in ('tests/run.py', 'manifests/architecture.toml', 'pyproject.toml', 'manifests/files.toml'):
            self.assertTrue(any(architecture.matches(p, path) for p in arch.run_everything), path)

    def test_dependents_follow_every_edge_kind(self):
        arch = architecture.load(REPO)
        self.assertLessEqual({'palette', 'dialogs', 'terminal', 'budget', 'memory', 'menu', 'workspace', 'relay'},
                             arch.dependents({'palette'}))
        self.assertIn('opencode', arch.dependents({'relay'}))
        self.assertEqual(arch.dependents({'gnome-look'}), {'gnome-look'})


if __name__ == '__main__':
    unittest.main(verbosity=2)
