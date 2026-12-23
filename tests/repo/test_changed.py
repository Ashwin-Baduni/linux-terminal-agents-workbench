#!/usr/bin/env python3
"""tools/ci/changed.py and tests/run.py --changed: the suites a change needs, chosen from the files it touches through
the component map (manifests/architecture.toml): the changed components' suites and those of every component that uses
them; every suite for a [run-everything] path or a file no component owns. The logic is tried on a small made-up map
first, then on the real one (each component, each run-everything path), then on a made-up git history, then through
the runner itself. Run: tests/run.py tooling (or run this file directly)."""
import contextlib
import io
import json
import os
import re
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest
from unittest import mock

TESTS = Path(__file__).resolve().parent.parent
REPO = TESTS.parent
sys.path.insert(0, str(TESTS))
sys.path.insert(0, str(REPO / 'tools/ci'))
import architecture  # noqa: E402
import changed  # noqa: E402
import run  # noqa: E402
import support  # noqa: E402

support.home()

# A made-up map: base <- mid <- top (each uses the one before; top also uses thin), alone uses nothing, leaf uses base
# but has no tests, bare uses nothing and has no tests, thin has none and is used by top. installer and repo have a
# suite each: the floor that runs for a component with no suite of its own.
MAP = '''
format = 1
[component.base]
paths = ["src/base/**"]
tests = ["tests/base/**"]
[component.mid]
paths = ["src/mid/**"]
tests = ["tests/mid/**"]
uses = { base = "import" }
[component.top]
paths = ["src/top/**", "src/top.py"]
tests = ["tests/top/**"]
uses = { mid = "cli", thin = "files" }
[component.alone]
paths = ["src/alone/**"]
tests = ["tests/alone/**"]
[component.leaf]
paths = ["src/leaf/**"]
uses = { base = "files" }
[component.bare]
paths = ["src/bare/**"]
[component.thin]
paths = ["src/thin/**"]
[component.installer]
paths = ["src/installer/**"]
tests = ["tests/installer/**"]
[component.repo]
paths = ["src/repo/**"]
tests = ["tests/repo/**"]
[run-everything]
paths = ["tests/run.py", "build/**"]
'''
SUITES = {'base': ['base/test_a.py'], 'mid': ['mid/test_b.py'], 'top': ['top/test_c.py'], 'alone': ['alone/test_d.py'],
          'both': ['base/test_e.py', 'alone/test_f.py'], 'installer': ['installer/test_g.py'],
          'repo': ['repo/test_h.py']}


def made_up_map():
    folder = Path(tempfile.mkdtemp(prefix='changed-map-'))
    (folder / 'manifests').mkdir()
    (folder / 'manifests/architecture.toml').write_text(MAP)
    try:
        return architecture.load(folder)
    finally:
        shutil.rmtree(folder, ignore_errors=True)


class MadeUpMap(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.arch = made_up_map()

    def chosen(self, *files):
        return changed.select(files, self.arch, SUITES)

    def test_a_change_reaches_the_suites_of_the_components_that_use_it(self):
        self.assertEqual(self.chosen('src/base/x.py').suites, ['base', 'mid', 'top', 'both'])
        self.assertEqual(self.chosen('src/mid/x.py').suites, ['mid', 'top'])
        self.assertEqual(self.chosen('src/top/x.py').suites, ['top'])
        self.assertEqual(self.chosen('src/top.py').suites, ['top'])
        self.assertEqual(self.chosen('src/alone/x.py').suites, ['alone', 'both'])

    def test_a_test_file_selects_what_its_component_does(self):
        self.assertEqual(self.chosen('tests/mid/test_b.py').suites, ['mid', 'top'])

    def test_several_files_choose_the_suites_of_each(self):
        self.assertEqual(self.chosen('src/top/x.py', 'src/alone/y.py').suites, ['top', 'alone', 'both'])
        self.assertEqual(self.chosen('src/top/x.py', 'src/top/y.py').suites, ['top'])

    def test_each_suite_says_why_it_was_chosen(self):
        chosen = self.chosen('src/base/x.py')
        self.assertEqual(chosen.why['base'], ['base (changed)'])
        self.assertEqual(chosen.why['mid'], ['mid (uses base)'])
        self.assertEqual(chosen.why['top'], ['top (uses mid)'])   # through mid, not base itself
        self.assertEqual(chosen.why['both'], ['base (changed)'])
        self.assertEqual(chosen.components, {'base': ['src/base/x.py']})

    def test_a_run_everything_path_chooses_every_suite_and_says_so(self):
        for path in ('tests/run.py', 'build/anything/at/all.txt'):
            chosen = self.chosen(path)
            self.assertTrue(chosen.everything, path)
            self.assertEqual(chosen.suites, list(SUITES), path)
            self.assertIn(path, ' '.join(chosen.notes))
            self.assertIn('run-everything', ' '.join(chosen.notes))
        # Mixed with an ordinary change, it still wins.
        self.assertTrue(self.chosen('src/alone/x.py', 'tests/run.py').everything)

    def test_a_file_no_component_owns_chooses_every_suite_and_says_so(self):
        chosen = self.chosen('src/nobody/x.py', 'src/alone/y.py')
        self.assertTrue(chosen.everything)
        self.assertEqual(chosen.suites, list(SUITES))
        self.assertIn('src/nobody/x.py belongs to no component', ' '.join(chosen.notes))
        self.assertNotIn('src/alone/y.py', ' '.join(chosen.notes))

    def test_a_component_with_no_suite_of_its_own_runs_the_floor_and_says_why(self):
        # The installer installs its files and repo checks the manifests; nothing else runs for it.
        for path, name in (('src/bare/x.py', 'bare'), ('src/leaf/x.py', 'leaf')):
            chosen = self.chosen(path)
            self.assertEqual(chosen.suites, ['installer', 'repo'], path)
            self.assertFalse(chosen.everything)
            self.assertIn(f'{name} has no suite of its own', ' '.join(chosen.notes))
            self.assertEqual(chosen.why['installer'],
                             [f'{name} has no suite of its own: the installer installs its files'])
            self.assertEqual(chosen.why['repo'], [f'{name} has no suite of its own: repo checks the manifests'])
        # A component with tests of its own is covered, floor or no floor: no note.
        self.assertEqual(self.chosen('src/alone/x.py').notes, [])
        self.assertEqual(self.chosen('src/base/x.py').notes, [])
        self.assertEqual(self.chosen('src/alone/x.py').suites, ['alone', 'both'])

    def test_the_floor_runs_beside_the_suites_of_what_uses_the_component(self):
        # thin has no suite, but top, which uses it, has one: top runs for the change, and so does the floor.
        chosen = self.chosen('src/thin/x.py')
        self.assertEqual(chosen.suites, ['top', 'installer', 'repo'])
        self.assertEqual(chosen.why['top'], ['top (uses thin)'])
        self.assertIn('thin has no suite of its own', ' '.join(chosen.notes))

    def test_the_floor_is_not_added_twice_or_for_a_component_that_has_suites(self):
        # Changing a component with no suite and one with suites together: each suite once, each reason kept.
        chosen = self.chosen('src/bare/x.py', 'src/repo/y.py')
        self.assertEqual(chosen.suites, ['installer', 'repo'])
        self.assertEqual(chosen.why['repo'],
                         ['repo (changed)', 'bare has no suite of its own: repo checks the manifests'])

    def test_without_the_floor_suites_in_the_table_the_component_is_named_and_nothing_runs(self):
        chosen = changed.select(['src/bare/x.py'], self.arch, {'base': SUITES['base']})
        self.assertEqual(chosen.suites, [])
        self.assertIn('no suite covers bare', ' '.join(chosen.notes))

    def test_the_report_says_why_the_floor_runs(self):
        lines = changed.report(self.chosen('src/bare/x.py'))
        self.assertIn('  bare has no suite of its own (src/bare/x.py): installer and repo run for it: the installer '
                      'installs its files, repo checks the manifests', lines)
        self.assertIn('  installer  bare has no suite of its own: the installer installs its files', lines)

    def test_no_change_chooses_nothing_and_has_nothing_to_say(self):
        chosen = self.chosen()
        self.assertEqual((chosen.suites, chosen.notes, chosen.everything), ([], [], False))
        self.assertEqual(changed.report(chosen), ['Changed: 0 file(s)', 'Chosen: no suite'])

    def test_the_report_names_the_files_the_suites_and_the_reasons(self):
        lines = changed.report(self.chosen('src/base/x.py'), 'origin/main')
        self.assertEqual(lines[0], 'Changed since origin/main: 1 file(s) in 1 component(s): base')
        self.assertIn('Chosen: 4 suite(s)', lines)
        self.assertIn('  top   top (uses mid)', lines)

    def test_the_report_of_a_run_everything_change_is_one_line_of_suites(self):
        lines = changed.report(self.chosen('tests/run.py'))
        self.assertEqual(lines[-1], 'Chosen: every suite (7): base, mid, top, alone, both, installer, repo')

    def test_a_long_list_of_files_is_shortened(self):
        chosen = self.chosen(*[f'src/nobody/{n}.py' for n in range(9)])
        self.assertIn('and 3 more', ' '.join(chosen.notes))


class TheRealMap(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.arch = architecture.load(REPO)
        cls.files = architecture.repository_files(REPO)

    def representative(self, component):
        """A file of the repository that this component owns (source before tests)."""
        owned = [path for path in self.files if self.arch.owners(path) == [component]]
        paths = self.arch.components[component].paths
        return next(path for path in owned if any(architecture.matches(p, path) for p in paths))

    def chosen(self, *files):
        """The reverse-dependency part of the selection (the wide one adds contracts, readers and narrow)."""
        return changed.reverse(files, self.arch, run.SUITES).suites

    def test_every_registered_script_belongs_to_one_component(self):
        # A script no component owns could never be chosen by a change to its own code.
        for name, scripts in run.SUITES.items():
            for script in scripts:
                self.assertEqual(len(self.arch.owners(f'tests/{script}')), 1, f'{name}: tests/{script}')

    def test_the_reach_of_a_change_is_the_architectures_dependents(self):
        for name in self.arch.components:
            self.assertEqual(set(changed.reach(self.arch, {name})), self.arch.dependents({name}), name)

    def test_a_change_in_each_component_chooses_its_suites_and_those_of_what_uses_it(self):
        # Worked out here with no help from changed.py: the suites with a script owned by the component or by anything
        # that uses it, over any kind of edge, transitively.
        for name in self.arch.components:
            path = self.representative(name)
            if any(architecture.matches(p, path) for p in self.arch.run_everything):
                continue   # the run-everything test below
            affected, pending = {name}, [name]
            while pending:
                used = pending.pop()
                for other in self.arch.components.values():
                    if used in other.uses and other.name not in affected:
                        affected.add(other.name)
                        pending.append(other.name)
            own = {self.arch.owners(f'tests/{script}')[0] for scripts in run.SUITES.values() for script in scripts}
            floor = {'installer', 'repo'} if name not in own else set()   # no suite of its own: the floor runs too
            expected = [suite for suite, scripts in run.SUITES.items()
                        if suite in floor
                        or any(self.arch.owners(f'tests/{script}')[0] in affected for script in scripts)]
            self.assertEqual(self.chosen(path), expected, f'{name}: {path}')

    def test_what_a_few_changes_choose(self):
        installer = self.chosen(self.representative('installer'))
        self.assertEqual(installer, ['installer'])
        relay = self.chosen(self.representative('relay'))
        self.assertLessEqual(
            {'relay', 'four', 'safety', 'conformance', 'legacy-split', 'opencode', 'workspace', 'menu'}, set(relay))
        self.assertTrue({'installer', 'memory', 'budget', 'palette'}.isdisjoint(relay), relay)
        # The views deck and the trial tools are built from the relay, so their suites run too.
        self.assertLessEqual({'views', 'qualification'}, set(relay))
        palette = self.chosen(self.representative('palette'))
        self.assertLessEqual({'palette', 'relay', 'workspace', 'memory', 'budget'}, set(palette))
        self.assertNotIn('installer', palette)
        self.assertIn('views', palette)   # the deck shows the colours
        docs = self.chosen('docs/standards/testing.md')
        self.assertLessEqual({'repo', 'standards', 'tooling', 'views'}, set(docs))
        self.assertTrue({'relay', 'workspace', 'installer'}.isdisjoint(docs), docs)

    def test_a_component_without_suites_runs_the_installer_and_repo(self):
        for name in ('terminal', 'gnome-look', 'clipboard'):
            chosen = changed.reverse([self.representative(name)], self.arch, run.SUITES)
            self.assertEqual(set(chosen.suites), {'installer', 'repo'}, name)
            self.assertEqual(chosen.suites, [suite for suite in run.SUITES if suite in ('installer', 'repo')], name)
            self.assertIn(f'{name} has no suite of its own', ' '.join(chosen.notes))

    def test_every_run_everything_path_chooses_every_suite(self):
        for pattern in self.arch.run_everything:
            path = pattern.replace('**', 'x').replace('*', 'x').replace('?', 'x')
            self.assertTrue(architecture.matches(pattern, path), pattern)
            chosen = changed.select([path], self.arch, run.SUITES)
            self.assertTrue(chosen.everything, pattern)
            self.assertEqual(chosen.suites, list(run.SUITES), pattern)

    def test_the_harness_and_the_map_are_run_everything_paths(self):
        for path in ('tests/run.py', 'tests/support.py', 'manifests/architecture.toml'):
            self.assertTrue(changed.select([path], self.arch, run.SUITES).everything, path)

    def test_a_new_file_no_component_owns_chooses_every_suite(self):
        chosen = changed.select(['payload/workspace/brand_new_thing.py'], self.arch, run.SUITES)
        self.assertTrue(chosen.everything)
        self.assertIn('belongs to no component', ' '.join(chosen.notes))


class TwoSelections(unittest.TestCase):
    """The narrow selection (--changed) and the wide one (--changed --wide) on the real map (decision:
    changed-two-selections)."""

    @classmethod
    def setUpClass(cls):
        cls.arch = architecture.load(REPO)
        cls.files = architecture.repository_files(REPO)

    def narrow(self, *files):
        return changed.narrow(files, self.arch, run.SUITES, REPO)

    def wide(self, *files):
        return changed.wide(files, self.arch, run.SUITES, REPO)

    def suite_of(self, script):
        return next(name for name, scripts in run.SUITES.items() if script in scripts)

    def test_every_direct_reader_runs_in_both_selections(self):
        cases = {
            'docs/relay-texts.md': ['relay/legacy_golden/test_texts_doc.py'],
            'scripts/build-relay-controls.py': ['agents/test_controls_projection.py',
                                                'memory/starter/test_starter_privacy.py', 'agents/test_opencode.py'],
            'templates/memory/relay-controls/v4/pair/coder/2-your-words.md': [
                'agents/test_controls_projection.py', 'memory/starter/test_starter_privacy.py', 'agents/test_opencode.py'],
            'payload/terminal/ghostty/themes/amoled-black': ['workspace/test_palette.py'],
            'payload/terminal/claude/themes/amoled.json': ['workspace/test_palette.py'],
            'payload/clipboard/clipboard-list@linux-terminal-agents-workbench/stylesheet.css': ['workspace/test_palette.py'],
            'payload/workspace/yazi-sidebar/init.lua': ['workspace/test_palette.py'],
            'payload/workspace/icons/workspace-agents.svg': ['workspace/test_palette.py'],
            'installer/generation.py': ['repo/test_repo.py'],
            'installer/fsops.py': ['repo/test_repo.py'],
        }
        for path, scripts in cases.items():
            self.assertIn(path, self.files, path)
            for script in scripts:
                for chosen in (self.narrow(path), self.wide(path)):
                    self.assertIn(self.suite_of(script), chosen.suites, (path, script))

    def test_the_views_deck_runs_for_every_file_it_is_built_from(self):
        inventory = changed.views_inventory(REPO)
        self.assertIn('installer/*.py', inventory)
        for path in ('installer/plan.py', 'payload/agents/bin/agent-budget', 'payload/terminal/ghostty/themes/amoled-black',
                     'payload/clipboard/clipboard-list@linux-terminal-agents-workbench/extension.js'):
            self.assertIn('views', self.narrow(path).suites, path)

    def test_the_narrow_choices_of_a_few_changes(self):
        self.assertEqual(self.narrow('README.md').suites, ['repo', 'standards'])
        self.assertEqual(self.narrow('tests/workspace/test_listbox.py').suites, ['repo', 'standards', 'palette'])
        self.assertEqual(self.narrow('payload/terminal/ghostty/config').suites, ['repo', 'standards', 'palette'])
        rule = set(self.narrow('payload/agents/lib/wb_relay/protocol/policy.py').suites)
        self.assertLessEqual({'protocol', 'relay-runtime', 'conformance', 'selection', 'legacy-split', 'safety',
                              'projection'}, rule)
        self.assertTrue({'qualification', 'relay', 'four', 'menu', 'workspace', 'installer'}.isdisjoint(rule), rule)
        self.assertIn('views', rule)   # the deck is built from the protocol: a direct reader

    def test_a_changed_suite_script_selects_its_own_suite(self):
        for name, scripts in run.SUITES.items():
            self.assertIn(name, self.narrow(f'tests/{scripts[0]}').suites, name)

    def test_repo_and_standards_always_run_and_are_no_match(self):
        chosen = self.narrow('tools/a_new_tool.py')    # the repo component owns it; no suite declares it
        self.assertLessEqual({'repo', 'standards'}, set(chosen.suites))
        self.assertIn('tools/a_new_tool.py', ' '.join(chosen.notes))
        self.assertEqual(set(chosen.suites), set(self.wide('tools/a_new_tool.py').suites))

    def test_wide_adds_the_contract_and_agreement_tests(self):
        chosen = self.wide('payload/terminal/ghostty/config')
        self.assertIn('palette', chosen.suites)
        self.assertTrue(any('agreement of terminal with palette' in why for why in chosen.why['palette']), chosen.why)
        self.assertIn('installer', chosen.suites)

    def test_the_inputs_table_is_honest(self):
        self.assertEqual(set(self.arch.inputs), set(run.SUITES), 'every suite declares its inputs, and only suites do')
        for suite, globs in self.arch.inputs.items():
            for glob in globs:
                self.assertTrue(any(architecture.matches(glob, path) for path in self.files), f'{suite}: {glob}')
        for glob, tests in self.arch.readers.items():
            self.assertTrue(any(architecture.matches(glob, path) for path in self.files), glob)
            for test in tests:
                self.assertIn(test, {f'tests/{s}' for scripts in run.SUITES.values() for s in scripts}, test)
        scripts = {f'tests/{s}' for listed in run.SUITES.values() for s in listed}
        for path in self.files:
            self.assertTrue(path in scripts
                            or any(architecture.matches(g, path) for globs in self.arch.inputs.values() for g in globs)
                            or any(architecture.matches(g, path) for g in self.arch.run_everything), path)

    def test_narrow_is_always_part_of_wide(self):
        for path in self.files:
            narrow, wide = set(self.narrow(path).suites), set(self.wide(path).suites)
            self.assertLessEqual(narrow, wide, path)
        several = ['README.md', 'payload/workspace/menu.py', 'docs/relay-texts.md', 'tools/trials/check.py']
        self.assertLessEqual(set(self.narrow(*several).suites), set(self.wide(*several).suites))

    def test_wide_contains_the_reverse_dependency_selection(self):
        for path in ('payload/agents/lib/wb_relay/protocol/policy.py', 'payload/workspace/menu.py', 'README.md',
                     'payload/terminal/ghostty/config'):
            self.assertLessEqual(set(changed.reverse([path], self.arch, run.SUITES).suites), set(self.wide(path).suites))

    def test_a_dry_run_says_what_wide_would_add(self):
        out = io.StringIO()
        with mock.patch.object(changed, 'changed_files', return_value=('0' * 40, ['README.md'])), \
                contextlib.redirect_stdout(out):
            selection = run.choose_changed('HEAD', False, False, True)
        self.assertEqual(selection.suites, ['repo', 'standards'])
        self.assertIn('--wide would add: ', out.getvalue())


class Git(unittest.TestCase):
    """changed_files() on a made-up history."""

    def setUp(self):
        self.repo = Path(tempfile.mkdtemp(prefix='changed-git-'))
        self.addCleanup(shutil.rmtree, self.repo, ignore_errors=True)
        self.git('init', '-q', '-b', 'main')
        for name in ('a.txt', 'b.txt', 'c.txt', 'd.txt', 'e.txt', 'm.txt'):
            (self.repo / name).write_text(name)
        (self.repo / '.gitignore').write_text('*.log\n')
        self.git('add', '-A')
        self.git('commit', '-q', '-m', 'base')
        self.base = self.git('rev-parse', 'HEAD').strip()

    def git(self, *args):
        identity = ['-c', 'user.name=Test', '-c', 'user.email=test@example.com']
        done = subprocess.run(['git', *identity, '-C', str(self.repo), *args], capture_output=True, text=True)
        self.assertEqual(done.returncode, 0, done.stderr)
        return done.stdout

    def test_every_kind_of_change_since_the_fork_is_listed_and_nothing_else(self):
        self.git('checkout', '-q', '-b', 'feature')
        (self.repo / 'a.txt').write_text('edited and committed')
        self.git('commit', '-q', '-am', 'on the branch')
        self.git('checkout', '-q', 'main')                  # main moves on after the fork: its changes do not count
        (self.repo / 'm.txt').write_text('changed on main')
        self.git('commit', '-q', '-am', 'main moves on')
        self.git('checkout', '-q', 'feature')
        (self.repo / 'b.txt').write_text('edited, not committed')
        self.git('rm', '-q', 'c.txt')                       # staged deletion
        (self.repo / 'd.txt').unlink()                      # deletion not staged
        self.git('mv', 'e.txt', 'f.txt')                    # a rename: both names count
        (self.repo / 'g.txt').write_text('new')             # new, not added
        (self.repo / 'h.log').write_text('ignored')         # ignored by git: never counts
        ancestor, files = changed.changed_files(self.repo, 'main')
        self.assertEqual(ancestor, self.base)
        self.assertEqual(files, ['a.txt', 'b.txt', 'c.txt', 'd.txt', 'e.txt', 'f.txt', 'g.txt'])

    def test_a_clean_checkout_on_the_base_has_no_changes(self):
        self.assertEqual(changed.changed_files(self.repo, 'main'), (self.base, []))

    def test_a_base_git_does_not_know_is_an_error_with_a_plain_message(self):
        with self.assertRaises(changed.ChangedError) as caught:
            changed.changed_files(self.repo, 'origin/main')
        self.assertTrue(str(caught.exception))


# --- a small release tests little (decision: a-small-release-tests-little) -------------------------------------------
# The paths four past releases changed, as git listed them against the release before (public, checked in here so the
# tests need no old git objects): two of them were mostly records and drawings, two changed the runner or the map.
RELEASES = {
    'v4.1.3': '''.agent_log.md README.md SUMMARY.md docs/decisions/README.md docs/decisions/plain-and-true-views.md
        docs/failure-modes/dialogs-and-palette.md docs/index.md docs/install.md docs/media/clipboard.svg docs/media/colours.svg
        docs/media/make_demos.py docs/media/workspace.svg docs/standards/colours-and-ui.md docs/verification.md
        docs/views/build.py docs/views/deck_explorer.py docs/views/index.html docs/views/views.json docs/workspace.md
        manifests/standards-allowlist.toml payload/agents/lib/wb_relay/pickers.py payload/agents/lib/wb_relay/release.py
        payload/workspace/dialog-theme/gtk-4.0/gtk.css payload/workspace/listbox.py payload/workspace/menu.py
        tests/relay/legacy_split/test_legacy_fixes.py tests/relay/legacy_split/traces/names.txt
        tests/relay/selection/test_views.py tests/views/browser_check.py tests/views/test_views.py
        tests/workspace/test_listbox.py tests/workspace/test_menu.py''',
    'v4.1.4': '''.agent_log.md SUMMARY.md docs/appearance.md docs/decisions/README.md docs/decisions/chosen-row-fill.md
        docs/index.md docs/media/make_demos.py docs/media/workspace.svg docs/media/workspaces.svg docs/verification.md
        docs/views/build.py docs/views/deck_explorer.py docs/views/index.html docs/views/views.json docs/workspace.md
        manifests/standards-allowlist.toml payload/agents/lib/wb_relay/release.py
        payload/workspace/dialog-theme/gtk-4.0/gtk.css tests/repo/test_repo.py tests/views/browser_check.py
        tests/views/test_views.py tests/workspace/test_listbox.py tests/workspace/test_palette.py''',
    'v4.1.5': '''.agent_log.md SUMMARY.md docs/decisions/README.md docs/decisions/jobs-in-a-measured-pool.md
        docs/failure-modes/installer.md docs/failure-modes/relay.md docs/index.md docs/install.md docs/maintenance.md
        docs/verification.md docs/views/build.py docs/views/index.html docs/views/views.json installer/engine.py
        installer/plan.py installer/transaction.py manifests/architecture.toml manifests/files.toml
        payload/agents/bin/agent-budget payload/agents/lib/wb_relay/release.py payload/agents/systemd/agentjobs.slice
        tests/agents/test_agent_budget.py tests/agents/test_agent_budget_pool.py tests/agents/test_budget_contract.py
        tests/installer/test_installer.py tests/run.py tests/support.py''',
    'v4.1.6': '''.agent_log.md SUMMARY.md docs/decisions/README.md docs/decisions/a-wall-per-job.md
        docs/decisions/jobs-in-a-measured-pool.md docs/failure-modes/relay.md docs/index.md docs/install.md
        docs/verification.md docs/views/build.py docs/views/index.html docs/views/views.json manifests/architecture.toml
        payload/agents/bin/agent-budget payload/agents/lib/wb_relay/release.py templates/memory/rules/heavy-and-long-jobs.md
        tests/agents/test_agent_budget.py tests/agents/test_agent_budget_pool.py tests/agents/test_agent_budget_walls.py
        tests/agents/test_budget_contract.py tests/memory/starter/public-sources.toml tests/run.py''',
}
LABEL_FILE = 'payload/agents/lib/wb_relay/release.py'
PROVED = {LABEL_FILE: {'path': LABEL_FILE}}   # what a proved label bump looks like to the selection
NEW_READERS = {'.agent_log.md': 'installer', LABEL_FILE: 'installer', 'docs/media/workspace.svg': 'menu',
               'manifests/standards-allowlist.toml': 'palette', 'docs/views/deck_v4.py': 'conformance'}


def without_the_new_rules(arch):
    """The map as it was before: no new readers, no direct list, no label rule."""
    readers = {glob: tests for glob, tests in arch.readers.items() if glob not in NEW_READERS}
    return architecture.Architecture(components=arch.components, exceptions=arch.exceptions,
                                     run_everything=arch.run_everything, raw=arch.raw, always=arch.always,
                                     readers=readers, inputs=arch.inputs)


class ASmallReleaseTestsLittle(unittest.TestCase):
    """The new readers, the direct list and both selections on the real map."""

    @classmethod
    def setUpClass(cls):
        cls.arch = architecture.load(REPO)
        cls.old = without_the_new_rules(cls.arch)
        cls.files = architecture.repository_files(REPO)

    def choose(self, mode, files, arch=None, proved=()):
        return set(getattr(changed, mode)(files, arch or self.arch, run.SUITES, REPO, proved).suites)

    def test_the_old_selection_left_each_new_reader_out_and_both_selections_now_run_it(self):
        for path, suite in NEW_READERS.items():
            self.assertIn(path, self.files, path)
            self.assertNotIn(suite, self.choose('narrow', [path], self.old), path)
            if path != LABEL_FILE:   # the label file's wide walk reached installer through other suites before
                self.assertNotIn(suite, self.choose('wide', [path], self.old), path)
            for mode in ('narrow', 'wide'):
                self.assertIn(suite, self.choose(mode, [path]), (mode, path))
                self.assertIn(suite, self.choose(mode, [path], proved=PROVED), (mode, path))

    def test_the_direct_list_and_the_label_rule_are_sound(self):
        exists = lambda path: (REPO / path).is_file()   # noqa: E731
        self.assertEqual(changed.direct_problems(self.arch, run.SUITES, self.files, exists), [])
        for path in self.arch.direct:
            self.assertFalse(any(architecture.matches(p, path) for p in self.arch.run_everything), path)
        self.assertNotIn('tests/relay/fake_screen.py', self.arch.direct)   # a shared helper keeps its broad reach
        self.assertEqual(self.arch.label['path'], LABEL_FILE)

    def test_a_listed_path_runs_its_readers_and_its_entry_and_is_never_walked(self):
        cases = {
            'docs/index.md': {'repo', 'standards'},
            'docs/decisions/chosen-row-fill.md': {'repo', 'standards'},
            '.agent_log.md': {'repo', 'standards', 'installer'},
            'docs/media/workspace.svg': {'repo', 'standards', 'menu'},
            'manifests/standards-allowlist.toml': {'repo', 'standards', 'palette'},
            'payload/workspace/dialog-theme/gtk-4.0/gtk.css': {'repo', 'standards', 'copy', 'workspace', 'palette', 'views'},
            'tests/workspace/test_palette.py': {'repo', 'standards', 'palette'},
            'tests/workspace/test_listbox.py': {'repo', 'standards', 'palette'},
            'docs/views/index.html': {'repo', 'standards', 'views'},
            'tests/repo/test_repo.py': {'repo', 'standards'},
        }
        for path, expected in cases.items():
            for mode in ('narrow', 'wide'):
                self.assertEqual(self.choose(mode, [path]), expected, (mode, path))
        # Before, the wide walk went on from the owner: a record reached tooling, views and qualification.
        self.assertLess({'repo', 'standards'}, self.choose('wide', ['docs/index.md'], self.old))

    def test_the_code_beside_a_listed_file_keeps_its_wider_reach(self):
        for code in ('payload/workspace/palette.py', 'payload/workspace/listbox.py'):
            ordinary = self.choose('wide', [code], self.old)
            self.assertGreater(len(ordinary), 3, code)
            for listed in ('tests/workspace/test_palette.py', 'tests/workspace/test_listbox.py',
                           'payload/workspace/dialog-theme/gtk-4.0/gtk.css'):
                self.assertLessEqual(ordinary, self.choose('wide', [listed, code]), (listed, code))
            self.assertLessEqual(self.choose('narrow', [code], self.old), self.choose('narrow', [code]), code)
        css = 'payload/workspace/dialog-theme/gtk-4.0/gtk.css'
        for forcing in ('tests/run.py', 'a-new-folder/unknown.txt'):
            chosen = changed.wide([css, forcing], self.arch, run.SUITES, REPO)
            self.assertTrue(chosen.everything, forcing)
            self.assertEqual(chosen.suites, list(run.SUITES))

    def test_a_mixed_change_is_the_union_in_suite_order_with_every_reason(self):
        files = ['docs/index.md', 'payload/workspace/menu.py', '.agent_log.md']
        for mode in ('narrow', 'wide'):
            chosen = getattr(changed, mode)(files, self.arch, run.SUITES, REPO)
            ordinary = getattr(changed, mode)(['payload/workspace/menu.py'], self.arch, run.SUITES, REPO)
            self.assertLessEqual(set(ordinary.suites) | {'installer'}, set(chosen.suites), mode)
            self.assertEqual(chosen.suites, [name for name in run.SUITES if name in chosen.suites])
            self.assertIn('.agent_log.md is on the direct list', chosen.why['installer'])
            self.assertEqual(chosen.changed, sorted(files))

    def test_narrow_stays_inside_wide_and_both_hold_what_they_held_for_ordinary_code(self):
        def listed(path):
            return path == LABEL_FILE or any(pattern == path or (pattern in changed.DIRECT_GLOBS
                                                                 and architecture.matches(pattern, path))
                                             for pattern in self.arch.direct)
        for path in self.files:
            if listed(path):
                continue
            self.assertEqual(self.choose('narrow', [path]) - {'conformance'},
                             self.choose('narrow', [path], self.old) - {'conformance'}, path)   # deck_v4.py's reader
            self.assertEqual(self.choose('wide', [path]) - {'installer', 'menu', 'palette', 'conformance'},
                             self.choose('wide', [path], self.old) - {'installer', 'menu', 'palette', 'conformance'}, path)
        for files in RELEASES.values():
            files = files.split()
            self.assertLessEqual(self.choose('narrow', files, proved=PROVED), self.choose('wide', files, proved=PROVED))

    def test_an_entry_that_is_not_sound_takes_the_ordinary_selection(self):
        broken = without_the_new_rules(self.arch)
        broken.direct = {'docs/index.md': ['no-such-suite'], 'docs/install.md': []}
        broken.label = {'path': LABEL_FILE, 'suites': ['installer', 'no-such-suite']}
        ordinary = self.choose('wide', ['docs/index.md'], self.old)
        self.assertEqual(self.choose('wide', ['docs/index.md'], broken), ordinary)
        self.assertEqual(self.choose('wide', [LABEL_FILE], broken, PROVED), self.choose('wide', [LABEL_FILE], self.old))
        found = changed.direct_problems(broken, run.SUITES, self.files, lambda p: (REPO / p).is_file())
        self.assertTrue(any('no-such-suite' in problem for problem in found), found)
        broken.direct = {'docs/**': [], 'tests/run.py': [], 'docs/nothing-here.md': [], 'docs/decisions/*.md': []}
        found = '\n'.join(changed.direct_problems(broken, run.SUITES, self.files, lambda p: (REPO / p).is_file()))
        for words in ('docs/**: a glob', 'tests/run.py: a run-everything path', 'docs/nothing-here.md: does not exist'):
            self.assertIn(words, found)
        self.assertNotIn('direct list: docs/decisions/*.md:', found)

    def test_what_the_four_past_releases_select_now(self):
        everything = set(run.SUITES)
        chosen = {name: self.choose('wide', files.split(), proved=PROVED) for name, files in RELEASES.items()}
        self.assertEqual(chosen['v4.1.4'], {'repo', 'standards', 'tooling', 'installer', 'copy', 'workspace', 'menu',
                                            'palette', 'views', 'qualification'})   # make_demos.py keeps its reach
        self.assertEqual(self.choose('narrow', RELEASES['v4.1.4'].split(), proved=PROVED),
                         {'repo', 'standards', 'installer', 'copy', 'workspace', 'menu', 'palette', 'views'})
        self.assertIn('installer', chosen['v4.1.3'])   # the label's reader, left out before
        self.assertEqual(chosen['v4.1.5'], everything)   # the runner and the map changed: every suite
        self.assertEqual(chosen['v4.1.6'], everything)
        unproved = self.choose('wide', RELEASES['v4.1.4'].split())
        self.assertGreater(len(unproved), len(chosen['v4.1.4']))   # without the proof the label walks the relay


class TheKnownHoles(unittest.TestCase):
    """Files a test loads, runs or looks for that its suite's inputs do not name: the narrow selection runs it."""
    HOLES = {
        'payload/workspace/menu.py': ('relay/runtime/test_box.py', 'relay/runtime/test_banner.py',
                                      'relay/runtime/test_revision4.py'),
        'payload/workspace/listbox.py': ('relay/selection/test_views.py', 'relay/selection/test_selection.py',
                                         'relay/legacy_split/test_legacy_fixes.py'),
        'payload/agents/lib/wb_relay/protocol/topology.py': ('workspace/test_menu.py',),
        'payload/workspace/workspace.py': ('installer/test_relay_pins.py',),
        'payload/workspace/lib/wb_workspace/hooks.py': ('installer/test_relay_pins.py',),
    }

    def test_each_changed_file_runs_the_suite_of_the_script_that_reads_it(self):
        arch = architecture.load(REPO)
        suite_of = changed.suite_of_script(run.SUITES)
        for path, scripts in self.HOLES.items():
            chosen = changed.narrow([path], arch, run.SUITES, REPO).suites
            for script in scripts:
                with self.subTest(path=path, script=script):
                    self.assertIn(suite_of[f'tests/{script}'], chosen)


class TheReadersCatchTheirInput(unittest.TestCase):
    """Each new reader fails for the right reason when only its input is wrong: a good control passes, then one
    mutated input fails the reader's own test. The readers are loaded and pointed at a scratch copy; the runner is
    never run inside its own test."""

    def setUp(self):
        self.scratch = Path(tempfile.mkdtemp(prefix='changed-readers-'))
        self.addCleanup(shutil.rmtree, self.scratch, ignore_errors=True)

    def load(self, script):
        import importlib.util
        spec = importlib.util.spec_from_file_location(f'reader_{Path(script).stem}', TESTS / script)
        module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(module)
        return module

    def outcome(self, case):
        """'pass', or the line of the traceback that names the error and its message."""
        result = unittest.TestResult()
        case.run(result)
        if result.wasSuccessful():
            return 'pass'
        lines = (result.failures + result.errors)[0][1].strip().splitlines()
        return next(line for line in reversed(lines) if re.match(r'\w+(Error|Exception): ', line))

    def copy(self, path, change=None):
        target = self.scratch / path
        target.parent.mkdir(parents=True, exist_ok=True)
        text = (REPO / path).read_text()
        target.write_text(change(text) if change else text)
        return target

    def test_the_newest_log_heading(self):
        pins = self.load('installer/test_relay_pins.py')
        sys.path.insert(0, str(REPO / 'payload/agents/lib'))   # the release module itself is this checkout's
        self.addCleanup(sys.path.remove, str(REPO / 'payload/agents/lib'))
        case = lambda: pins.TheStartWritesThePin('test_the_release_label_is_the_newest_release')   # noqa: E731
        self.copy('.agent_log.md')
        with mock.patch.object(pins, 'REPO', self.scratch):
            self.assertEqual(self.outcome(case()), 'pass')
            self.copy('.agent_log.md', lambda text: '## Official release v0.0.1 (2000-01-01)\n\n' + text)
            self.assertIn("'v0.0.1'", self.outcome(case()))

    def test_the_allowlists_chosen_fill_with_the_stylesheet_intact(self):
        palette_test = self.load('workspace/test_palette.py')
        name = next(n for n in dir(palette_test) if isinstance(getattr(palette_test, n), type)
                    and hasattr(getattr(palette_test, n), 'test_the_dialog_stylesheet_beyond_its_buttons'))
        case = lambda: getattr(palette_test, name)('test_the_dialog_stylesheet_beyond_its_buttons')   # noqa: E731
        path = 'manifests/standards-allowlist.toml'
        self.copy(path)
        with mock.patch.object(palette_test.support, 'REPO', self.scratch):
            self.assertEqual(self.outcome(case()), 'pass')
            self.copy(path, lambda text: re.sub(r'(columnview > listview > row:selected[^"]*background-color:\s*)#',
                                                r'\g<1>#0', text, count=1))
            self.assertIn('AssertionError', self.outcome(case()))

    def test_a_drawn_pairing_row(self):
        menu_test = self.load('workspace/test_menu.py')
        case = lambda: menu_test.DrawnMenu('test_the_drawn_pairing_rows_are_the_real_ones')   # noqa: E731
        drawn = self.copy('docs/media/workspace.svg')
        with mock.patch.object(menu_test.DrawnMenu, 'SVG', drawn):
            self.assertEqual(self.outcome(case()), 'pass')
            self.copy('docs/media/workspace.svg', lambda text: text.replace('Pair three agents', 'Pair 3 agents'))
            self.assertEqual(self.outcome(case()), 'ValueError: substring not found')   # a real row is not drawn


# --- the list proof (decision: a-longer-list-is-not-a-new-runner) ------------------------------------------------------
LIST_RUNNER = '''#!/usr/bin/env python3
"""A made-up runner."""
SUITES = {
    'code': ['code/test_a.py', 'code/test_f.py'],
    'other': ['other/test_b.py'],
    'repo': ['repo/test_c.py'],
    'tooling': ['tooling/test_d.py'],
}
SPLITS = {'code/test_a.py': 4}


def main():
    return 0
'''
LIST_MAP = '''format = 1
[component.harness]
paths = ["tests/run.py", "manifests/architecture.toml"]
[component.code]
paths = ["src/**"]
tests = ["tests/code/**"]
[component.other]
paths = ["other/**", "extra/**"]
tests = ["tests/other/**"]
[component.repo]
paths = ["docs/**"]
tests = ["tests/repo/**"]
[component.tooling]
paths = ["tools/**"]
tests = ["tests/tooling/**"]
[run-everything]
paths = ["tests/run.py", "manifests/architecture.toml"]
[selection]
always = ["repo"]
[selection.inputs]
code = ["src/**"]
other = ["other/**"]
[selection.readers]
"docs/x.md" = ["tests/code/test_a.py"]
'''


class TheListProof(unittest.TestCase):
    """changed.list_proof() on a made-up history, and what the narrow selection does with what it proves."""
    RUN, MAP = 'tests/run.py', 'manifests/architecture.toml'
    NEW = ("'other': ['other/test_b.py'],", "'other': ['other/test_b.py', 'other/test_e.py'],")

    def setUp(self):
        self.repo = Path(tempfile.mkdtemp(prefix='changed-lists-'))
        self.addCleanup(shutil.rmtree, self.repo, ignore_errors=True)
        self.git('init', '-q', '-b', 'main')
        for name, text in ((self.RUN, LIST_RUNNER), (self.MAP, LIST_MAP), ('extra/x.py', 'x'), ('docs/x.md', 'x')):
            (self.repo / name).parent.mkdir(parents=True, exist_ok=True)
            (self.repo / name).write_text(text)
        self.git('add', '-A')
        self.git('commit', '-q', '-m', 'base')
        self.base = self.git('rev-parse', 'HEAD').strip()

    git = Git.git

    def edit(self, path, old, new):
        text = (LIST_RUNNER if path == self.RUN else LIST_MAP)
        self.assertEqual(text.count(old), 1, old)
        (self.repo / path).write_text(text.replace(old, new))

    def suites(self):
        return changed._suites_table((self.repo / self.RUN).read_text())[1]

    def proof(self, path, base=None):
        return changed.list_proof(self.repo, base or self.base, path, self.suites())

    def test_a_new_script_in_a_suite_that_exists_is_proved(self):
        self.edit(self.RUN, *self.NEW)
        proof = changed.list_proof(self.repo, self.base, self.RUN, {})
        self.assertEqual(proof['grown'], {'other': ['other/test_e.py']})
        self.assertEqual(len(proof['base_blob']), 40)
        self.assertEqual(len(proof['tested_sha256']), 64)

    def test_anything_else_in_the_runner_is_not(self):
        cases = {
            'a removed script': ("'code/test_a.py', 'code/test_f.py'", "'code/test_a.py'"),
            'a reordered list': ("'code/test_a.py', 'code/test_f.py'", "'code/test_f.py', 'code/test_a.py'"),
            'a script in two suites': ("'repo': ['repo/test_c.py'],", "'repo': ['repo/test_c.py', 'other/test_b.py'],"),
            'a new suite': ("    'code':", "    'new': ['new/test_n.py'],\n    'code':"),
            'a new split': ("{'code/test_a.py': 4}", "{'code/test_a.py': 4, 'other/test_b.py': 2}"),
            'a changed function': ('return 0', 'return 1'),
            'two names for one table': ('SUITES = {', 'SPLITS = SUITES = {'),
            'the table bound again': ('def main', 'SUITES = {}\n\n\ndef main'),
            'a table that is not a literal': ("['repo/test_c.py']", "['repo/test_c.py'] + []"),
            'another interpreter': ('python3\n', 'python2\n'),
            'a comment alone': ('return 0', 'return 0  # as before'),
        }
        for what, (old, new) in cases.items():
            with self.subTest(what):
                self.edit(self.RUN, old, new)
                self.assertIsNone(changed.list_proof(self.repo, self.base, self.RUN, {}))

    def test_a_missing_base_a_mode_or_a_link_proves_nothing(self):
        self.edit(self.RUN, *self.NEW)
        self.assertIsNone(self.proof(self.RUN, '0' * 40))
        os.chmod(self.repo / self.RUN, 0o755)
        self.assertIsNone(self.proof(self.RUN))
        os.chmod(self.repo / self.RUN, 0o644)
        self.assertIsNotNone(self.proof(self.RUN))
        (self.repo / self.RUN).rename(self.repo / 'moved.py')
        (self.repo / self.RUN).symlink_to(self.repo / 'moved.py')
        self.assertIsNone(changed.list_proof(self.repo, self.base, self.RUN, {}))

    def test_new_entries_of_the_three_lists_of_the_map_are_proved(self):
        self.edit(self.RUN, *self.NEW)
        self.edit(self.MAP, 'other = ["other/**"]\n[selection.readers]\n"docs/x.md" = ["tests/code/test_a.py"]',
                  'other = ["other/**", "extra/**"]\n[selection.readers]\n'
                  '"docs/x.md" = ["tests/code/test_a.py", "tests/other/test_e.py"]')
        proof = self.proof(self.MAP)
        self.assertEqual(sorted(proof['grown']), ['other'])
        self.assertEqual(len(proof['grown']['other']), 2)

    def test_anything_else_in_the_map_is_not(self):
        cases = {
            'a new direct entry': ('[selection.readers]', '[selection.direct]\n"extra/x.py" = []\n[selection.readers]'),
            'a new owner path': ('paths = ["src/**"]', 'paths = ["src/**", "lib/**"]'),
            'a changed use': ('tests = ["tests/code/**"]', 'tests = ["tests/code/**"]\nuses = { other = "import" }'),
            'a key twice': ('code = ["src/**"]', 'code = ["src/**"]\ncode = ["src/**", "lib/**"]'),
            'a removed input': ('code = ["src/**"]\n', ''),
            'a suite that is not registered': ('code = ["src/**"]', 'code = ["src/**"]\nghost = ["lib/**"]'),
            'a reader that is no script': ('["tests/code/test_a.py"]', '["tests/code/test_a.py", "tests/code/x.py"]'),
            'what always runs': ('always = ["repo"]', 'always = ["repo", "code"]'),
        }
        for what, (old, new) in cases.items():
            with self.subTest(what):
                self.edit(self.MAP, old, new)
                self.assertIsNone(self.proof(self.MAP))

    def choose(self, mode, files, arch=None):
        arch = arch or architecture.load(self.repo)
        proved = changed.proofs(self.repo, self.base, files, arch, self.suites())
        chosen = getattr(changed, mode)(files, arch, self.suites(), self.repo, proved)
        return chosen, proved

    def test_the_narrow_selection_runs_what_grew_and_the_wide_one_everything(self):
        self.edit(self.RUN, *self.NEW)
        chosen, proved = self.choose('narrow', [self.RUN])
        self.assertFalse(chosen.everything)
        self.assertEqual(chosen.suites, ['other', 'repo', 'tooling'])
        self.assertEqual(sorted(proved), [self.RUN])
        said = changed.explain(chosen, architecture.load(self.repo), self.suites(), self.repo, proved)
        self.assertEqual(said['other'], {'paths': [self.RUN], 'rules': ['proved lists']})
        json.dumps(proved)   # it goes into the report
        self.assertTrue(self.choose('wide', [self.RUN])[0].everything)
        self.assertEqual(changed.proofs(self.repo, self.base, [self.RUN], architecture.load(self.repo)), {})

    def test_a_new_input_never_takes_a_suite_away_from_another_changed_file(self):
        self.edit(self.MAP, 'code = ["src/**"]', 'code = ["src/**", "extra/**"]')
        (self.repo / 'extra/x.py').write_text('changed')
        chosen, _ = self.choose('narrow', ['extra/x.py', self.MAP])
        self.assertFalse(chosen.everything)
        self.assertLessEqual({'code', 'other', 'repo', 'tooling'}, set(chosen.suites))
        alone, _ = self.choose('narrow', ['extra/x.py'])
        self.assertEqual(alone.suites, ['code', 'repo'])   # by the new map alone the suite of other would be gone

    def test_another_forced_path_still_forces_everything(self):
        self.edit(self.RUN, *self.NEW)
        chosen, _ = self.choose('narrow', [self.RUN, 'nowhere/new.txt'])
        self.assertTrue(chosen.everything)


class TheLabelProof(unittest.TestCase):
    """changed.label_proof() on a made-up history: only one canonical literal on the LABEL line may change."""
    BASE = ('"""The release."""\nPIN = 1\nLABEL = \'v4.1.8\'    # kept equal to the log\nSHARED = 1\n\n\n'
            'def info():\n    return {\'label\': LABEL}\n')
    PATH = 'lib/release.py'

    def setUp(self):
        self.repo = Path(tempfile.mkdtemp(prefix='changed-label-'))
        self.addCleanup(shutil.rmtree, self.repo, ignore_errors=True)
        self.git('init', '-q', '-b', 'main')
        self.write(self.BASE)
        (self.repo / 'other.txt').write_text('x')
        self.git('add', '-A')
        self.git('commit', '-q', '-m', 'base')
        self.base = self.git('rev-parse', 'HEAD').strip()

    def git(self, *args):
        identity = ['-c', 'user.name=Test', '-c', 'user.email=test@example.com']
        done = subprocess.run(['git', *identity, '-C', str(self.repo), *args], capture_output=True, text=True)
        self.assertEqual(done.returncode, 0, done.stderr)
        return done.stdout

    def write(self, text, path=None):
        target = self.repo / (path or self.PATH)
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(text)

    def proof(self):
        return changed.label_proof(self.repo, self.base, self.PATH)

    def bumped(self, text=None):
        return (text or self.BASE).replace("'v4.1.8'", "'v4.1.9'")

    def test_a_bump_of_the_literal_alone_is_proved_and_its_proof_names_what_was_tested(self):
        self.write(self.bumped())
        proof = self.proof()
        self.assertEqual((proof['from'], proof['to']), ('v4.1.8', 'v4.1.9'))
        self.assertEqual(proof['tested_sha256'], __import__('hashlib').sha256(self.bumped().encode()).hexdigest())
        self.git('add', '-A')
        self.assertIsNotNone(self.proof())   # staged or not, the file as it stands is what is judged

    def test_anything_more_than_the_literal_is_not_proved(self):
        cases = {
            'a comment': self.bumped().replace('# kept equal to the log', '# changed'),
            'a duplicate assignment': self.bumped() + "LABEL = 'v4.1.9'\n",
            'an augmented assignment': self.bumped() + "LABEL += ''\n",
            'a stray expression': self.bumped() + 'print(1)\n',
            'a stray expression on its line': self.bumped().replace("'v4.1.9'", "'v4.1.9'; PIN = 2"),
            'another constant': self.bumped().replace('PIN = 1', 'PIN = 2'),
            'not a version': self.BASE.replace("'v4.1.8'", "'v4.1.8-rc'"),
            'no change of the literal': self.BASE.replace('SHARED = 1', 'SHARED = 2'),
        }
        for what, text in cases.items():
            with self.subTest(what):
                self.write(text)
                self.assertIsNone(self.proof(), what)

    def test_a_missing_base_a_deletion_a_rename_a_mode_change_or_a_link_is_not_proved(self):
        self.assertIsNone(changed.label_proof(self.repo, self.base, 'lib/new.py'))   # no base blob
        (self.repo / self.PATH).unlink()
        self.assertIsNone(self.proof())                                               # deleted
        self.git('checkout', '-q', '--', self.PATH)
        self.git('mv', self.PATH, 'lib/renamed.py')                                    # both names of a rename
        self.write(self.bumped(), 'lib/renamed.py')
        self.assertIsNone(self.proof())
        self.assertIsNone(changed.label_proof(self.repo, self.base, 'lib/renamed.py'))
        self.git('mv', 'lib/renamed.py', self.PATH)
        self.write(self.bumped())
        os.chmod(self.repo / self.PATH, 0o755)
        self.assertIsNone(self.proof())                                               # its mode changed
        (self.repo / self.PATH).unlink()
        (self.repo / 'lib/target.py').write_text(self.bumped())
        os.symlink('target.py', self.repo / self.PATH)
        self.assertIsNone(self.proof())                                               # now a link

    def test_an_unstaged_change_over_a_staged_bump_is_not_proved(self):
        self.write(self.bumped())
        self.git('add', self.PATH)
        self.write(self.bumped() + '# more\n')
        self.assertIsNone(self.proof())

    def test_the_runner_takes_the_proof_from_the_same_base(self):
        self.write(self.bumped())
        arch = architecture.Architecture(components={}, exceptions=[], run_everything=[], raw={},
                                         label={'path': self.PATH, 'suites': ['installer']})
        self.assertEqual(set(changed.proofs(self.repo, self.base, [self.PATH], arch)), {self.PATH})
        self.assertEqual(changed.proofs(self.repo, self.base, ['other.txt'], arch), {})
        self.write(self.bumped() + 'print(1)\n')
        self.assertEqual(changed.proofs(self.repo, self.base, [self.PATH], arch), {})


class Runner(unittest.TestCase):
    """tests/run.py --changed, in this process, on suites that are real (the quick `repo` ones)."""

    def run_main(self, *options, files=None, error=None, suites=None):
        """(exit status, printed text, the names of the suites that ran) for run.main() with these options. files: what
        git would list as changed; error: a ChangedError instead. The suites' own standard error (unittest's report)
        goes to /dev/null, so this suite's log does not read as a second run."""
        out, ran = io.StringIO(), []
        self.ran = ran   # still there for a test that expects the run to be refused
        real = run.run_suite

        def watching(argv, *args, **kwargs):
            ran.append(Path(argv[-1]).name)
            return real(argv, *args, **kwargs)
        listing = mock.Mock(side_effect=error) if error else mock.Mock(return_value=('abc1234', files or []))
        saved = os.dup(2)
        self.addCleanup(os.close, saved)
        with contextlib.ExitStack() as stack:
            for patch in (mock.patch.object(sys, 'argv', ['run.py', *options]),
                          mock.patch.object(run, 'SUITES', suites or run.SUITES),
                          mock.patch.object(changed, 'changed_files', listing),
                          mock.patch.object(run, 'run_suite', watching),
                          contextlib.redirect_stdout(out)):
                stack.enter_context(patch)
            with open(os.devnull, 'w') as nowhere:
                os.dup2(nowhere.fileno(), 2)
                try:
                    code = run.main()
                finally:
                    os.dup2(saved, 2)
        return code, out.getvalue(), ran

    def test_a_dry_run_says_why_a_component_without_suites_runs_the_floor(self):
        code, printed, ran = self.run_main('--changed', '--wide', '--dry-run', files=['payload/terminal/starship.toml'])
        self.assertEqual((code, ran), (0, []))
        self.assertIn('terminal has no suite of its own', printed)
        self.assertIn('installer', printed)
        self.assertIn('the installer installs its files', printed)
        self.assertIn('repo checks the manifests', printed)

    def test_a_dry_run_says_what_it_would_run_and_runs_nothing(self):
        code, printed, ran = self.run_main('--changed', '--wide', '--dry-run', files=['tools/ci/public_check.py'])
        self.assertEqual((code, ran), (0, []))
        self.assertIn('Changed since origin/main (merge base abc1234): 1 file(s) in 1 component(s): repo', printed)
        for suite in ('repo', 'standards', 'tooling', 'views'):
            self.assertIn(f'  {suite}', printed)
        self.assertNotIn('Staged', printed)

    def test_only_the_chosen_suites_run(self):
        made_up = {'arch': ['repo/test_architecture.py'], 'workspace': ['workspace/test_open_path.py']}
        code, printed, ran = self.run_main('--changed=main', files=['docs/index.md'], suites=made_up)
        self.assertEqual(ran, ['test_architecture.py'])
        self.assertEqual(code, 0, printed)
        self.assertIn('=== arch:', printed)
        self.assertNotIn('=== workspace:', printed)

    def test_the_report_says_why_each_suite_ran(self):
        """decision: a-small-release-tests-little: per suite, the paths that put it there and the rule, with the base,
        the forcing paths and the component of each path, so a later reader can say why an expensive suite ran."""
        made_up = {'repo': ['repo/test_architecture.py'], 'standards': ['repo/test_boundaries.py']}
        report = Path(tempfile.mkdtemp(prefix='changed-report-')) / 'report.json'
        self.addCleanup(shutil.rmtree, report.parent, ignore_errors=True)
        self.run_main('--changed=main', '--report', str(report), files=['docs/index.md', 'tools/a_new_tool.py'],
                      suites=made_up)
        found = json.loads(report.read_text())['changed']
        self.assertEqual(found['base'], {'named': 'main', 'merge_base': 'abc1234'})
        self.assertEqual(found['forcing'], [])
        self.assertEqual(found['triggers']['repo']['paths'], ['docs/index.md', 'tools/a_new_tool.py'])
        self.assertEqual(found['triggers']['repo']['rules'], ['direct', 'normal'])   # docs/index.md is listed; the tool is not
        self.assertIn('docs/index.md', found['components']['repo'])
        self.assertIn('repo', found['why'])
        self.assertEqual(found['label_proof'], {})
        self.run_main('--changed=main', '--report', str(report), files=['tests/run.py', 'docs/index.md'], suites=made_up)
        found = json.loads(report.read_text())['changed']
        self.assertTrue(found['everything'])
        self.assertEqual(found['forcing'], ['tests/run.py'])
        self.assertEqual(found['triggers'], {name: {'paths': ['tests/run.py'], 'rules': ['forced']} for name in made_up})

    def test_a_change_the_map_cannot_place_runs_everything_and_says_so(self):
        made_up = {'arch': ['repo/test_architecture.py'], 'boundaries': ['repo/test_boundaries.py']}
        code, printed, ran = self.run_main('--changed', files=['tests/run.py'], suites=made_up)
        self.assertEqual(sorted(ran), ['test_architecture.py', 'test_boundaries.py'])
        self.assertIn('a run-everything path', printed)

    def test_when_git_cannot_say_what_changed_nothing_runs_and_the_run_fails(self):
        # A guess of "everything" would cost a quarter of an hour on a typo; naming a real commit is one more word.
        made_up = {'arch': ['repo/test_architecture.py']}
        messages = io.StringIO()
        with self.assertRaises(SystemExit) as stopped, contextlib.redirect_stderr(messages):
            self.run_main('--changed=nowhere', error=changed.ChangedError('unknown revision'), suites=made_up)
        self.assertEqual(stopped.exception.code, 2)
        self.assertIn('Cannot list the changes since nowhere: unknown revision', messages.getvalue())
        self.assertIn('--changed=BASE', messages.getvalue())

    def test_nothing_changed_runs_nothing_and_is_green(self):
        code, printed, ran = self.run_main('--changed', files=[], suites={'arch': ['repo/test_architecture.py']})
        self.assertEqual((code, ran), (0, []))
        self.assertIn('Chosen: no suite', printed)

    def test_except_leaves_suites_out_and_says_so(self):
        made_up = {'arch': ['repo/test_architecture.py'], 'boundaries': ['repo/test_boundaries.py']}
        code, printed, ran = self.run_main('--except', 'boundaries', suites=made_up)
        self.assertEqual((code, ran), (0, ['test_architecture.py']))
        self.assertIn('--except leaves out: boundaries', printed)
        self.assertNotIn('=== boundaries:', printed)

    def test_except_can_leave_out_one_script_of_a_suite(self):
        made_up = {'both': ['repo/test_architecture.py', 'repo/test_boundaries.py']}
        code, printed, ran = self.run_main('--except', 'repo/test_boundaries.py', suites=made_up)
        self.assertEqual((code, ran), (0, ['test_architecture.py']))
        self.assertIn('--except leaves out: repo/test_boundaries.py', printed)
        self.assertIn('=== both: repo/test_architecture.py', printed)
        self.assertNotIn('=== both: repo/test_boundaries.py', printed)

    def test_except_works_with_changed_and_quick_too(self):
        made_up = {'arch': ['repo/test_architecture.py'], 'boundaries': ['repo/test_boundaries.py']}
        code, printed, ran = self.run_main('--changed', '--dry-run', '--except', 'arch', files=['docs/index.md'],
                                           suites=made_up)
        self.assertEqual(code, 0)
        self.assertIn('--except leaves out: arch', printed)

    def test_except_cannot_name_an_unknown_suite_or_be_used_in_release_mode(self):
        made_up = {'arch': ['repo/test_architecture.py']}
        for options in (('--except', 'nowhere'), ('--require-all', '--except', 'arch')):
            with self.subTest(options), self.assertRaises(SystemExit), contextlib.redirect_stderr(io.StringIO()):
                self.run_main(*options, suites=made_up)

    def refused(self, *options, suites, files=None):
        """The message run.main() gives when it refuses these options (an exit status of 2), and nothing ran."""
        messages = io.StringIO()
        with self.assertRaises(SystemExit) as stopped, contextlib.redirect_stderr(messages):
            self.run_main(*options, suites=suites, files=files)
        self.assertEqual(stopped.exception.code, 2)
        self.assertEqual(self.ran, [])
        return messages.getvalue()

    def test_release_mode_refuses_a_run_that_leaves_suites_out(self):
        # --require-all says every suite ran. A selection that could be empty (--changed=HEAD on a clean tree chose
        # nothing, and the run was green for zero suites) or that leaves any suite out cannot say that.
        made_up = {'arch': ['repo/test_architecture.py'], 'boundaries': ['repo/test_boundaries.py'],
                   'relay': ['repo/test_run_cleanup.py']}
        said = self.refused('--require-all', '--changed=HEAD', suites=made_up, files=[])
        self.assertIn('release mode (--require-all) runs every suite', said)
        self.assertIn('--changed', said)
        self.assertIn('--changed', self.refused('--require-all', '--changed', '--dry-run', suites=made_up,
                                                files=['docs/index.md']))
        with mock.patch.object(run, 'SLOW', {'relay'}):
            said = self.refused('--require-all', '--quick', suites=made_up)
        self.assertIn('relay', said)
        said = self.refused('--require-all', 'arch', suites=made_up)
        self.assertIn('boundaries', said)
        self.assertIn('relay', said)

    def test_release_mode_runs_when_every_suite_is_named_or_none_is(self):
        made_up = {'arch': ['repo/test_architecture.py'], 'boundaries': ['repo/test_boundaries.py']}
        for options in (('--require-all',), ('--require-all', 'boundaries', 'arch')):
            with self.subTest(options):
                code, printed, ran = self.run_main(*options, suites=made_up)
                self.assertEqual((code, sorted(ran)), (0, ['test_architecture.py', 'test_boundaries.py']), printed)

    def test_naming_suites_as_well_is_refused(self):
        # The suite goes first: after --changed, a word is taken as the base to count changes from.
        with self.assertRaises(SystemExit), contextlib.redirect_stderr(io.StringIO()):
            self.run_main('repo', '--changed', files=['docs/index.md'])

    def test_a_dry_run_without_changed_is_refused(self):
        with self.assertRaises(SystemExit), contextlib.redirect_stderr(io.StringIO()):
            self.run_main('--dry-run')

    def test_quick_leaves_the_slow_suite_out_and_says_so(self):
        made_up = {'arch': ['repo/test_architecture.py'], 'relay': ['repo/test_boundaries.py']}
        with mock.patch.object(run, 'SLOW', {'relay'}):
            code, printed, ran = self.run_main('--changed', '--quick', '--dry-run', suites=made_up,
                                               files=['docs/index.md', 'tests/run.py'])
        self.assertIn('--quick leaves out the slow suite(s): relay', printed)
        self.assertEqual(ran, [])


if __name__ == '__main__':
    unittest.main(verbosity=2)
