#!/usr/bin/env python3
"""The memory rules: one managed block in ~/ai-memory/MEMORY.md and the rule notes in ~/ai-memory/rules.

The strategy tests work on strings. Every other test installs the fixture manifest in
tests/installer/fixtures/memory_rules (copied, so a test can change a template) into a scratch home
with this checkout's installer, so the tests run whether or not the repository's own manifest lists
these entries yet. The lock tests run this checkout's `ai-memory` helper against the same scratch home.
"""
import fcntl
import json
import os
from pathlib import Path
import re
import shutil
import stat
import subprocess
import sys
import tempfile
import threading
import time
import unittest
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import support  # noqa: E402
from installer import engine, memory_rules, merges, transaction  # noqa: E402
from installer import manifest as manifest_module  # noqa: E402
from installer.engine import Options, Refused, Run, rollback  # noqa: E402
from installer.fsops import Unsafe  # noqa: E402
from installer.manifest import ManifestError, load, problems  # noqa: E402
from installer.stage import stage  # noqa: E402

support.home()
REPO = support.REPO
FIXTURE = Path(__file__).resolve().parent / 'fixtures/memory_rules'
AI_MEMORY = REPO / 'payload/memory/bin/ai-memory'
INDEX = 'ai-memory/MEMORY.md'
NOTE = 'ai-memory/rules/one-command-at-a-time.md'
LOCK = '.local/state/ai-memory/index.lock'
BEGIN, END = memory_rules.BEGIN, memory_rules.END
INTRO = 'Private memory for one folder each, in `projects/<name>/`. `ai-memory status` checks the links.'
HEAD = '# My memory\n\nShared by my agents.\nA second line of the same paragraph.\n'
POPULATED = (HEAD + '\n**My own rules:**\n- Be brief.\n\n## Index\n- [Fact](fact.md) — something\n\n'
             '## Projects\n' + INTRO + '\n')
PROJECT_LINE = '- [proj](projects/proj/MEMORY.md) — `~/work/proj`'


def snapshot(home):
    """Everything in a home except the installer's records and the memory index lock: path -> (kind, mode, bytes)."""
    found = {}
    for path in sorted(Path(home).rglob('*')):
        rel = str(path.relative_to(home))
        if rel.startswith(('.local/state/workbench', '.local/state/ai-memory')) or rel in ('.local', '.local/state'):
            continue
        info = path.lstat()
        if stat.S_ISLNK(info.st_mode):
            found[rel] = ('link', None, os.readlink(path))
        elif stat.S_ISDIR(info.st_mode):
            found[rel] = ('dir', None, None)
        else:
            found[rel] = ('file', stat.S_IMODE(info.st_mode), path.read_bytes())
    return found


def block(body):
    return f'{BEGIN}\n{body.rstrip(chr(10))}\n{END}\n'


# --- the strategy, on strings -----------------------------------------------------------------------------------------

class Strategy(unittest.TestCase):
    body = 'Rule one.\n- Rule two.\n'

    def merge(self, text):
        return memory_rules.merge(text, self.body)

    def test_registered_with_the_other_strategies(self):
        self.assertIn('memory-rules-block', manifest_module.STRATEGIES)
        strategy = merges.STRATEGIES['memory-rules-block']
        self.assertEqual(strategy(POPULATED, self.body), self.merge(POPULATED))
        with self.assertRaises(merges.MergeError):
            strategy(block(self.body) * 2, self.body)

    def test_a_missing_or_empty_file_gets_the_block(self):
        for text in (None, ''):
            with self.subTest(text=text):
                self.assertEqual(self.merge(text), block(self.body))
        self.assertEqual(self.merge('\n\n'), block(self.body) + '\n\n')     # even blank lines stay

    def test_inserted_after_the_first_heading_and_its_paragraph(self):
        self.assertEqual(self.merge(POPULATED), HEAD + '\n' + block(self.body) + POPULATED[len(HEAD):])

    def test_a_heading_followed_by_a_heading_gets_the_block_between(self):
        text = '# My memory\n\n## Index\n- [Fact](fact.md) — something\n'
        self.assertEqual(self.merge(text), '# My memory\n\n' + block(self.body) + '\n## Index\n- [Fact](fact.md) — something\n')

    def test_without_a_leading_heading_the_block_goes_first(self):
        text = 'Some notes first.\n\n# A later heading\nmore\n'
        self.assertEqual(self.merge(text), block(self.body) + '\n' + text)

    def test_a_code_fence_after_the_heading_is_not_split(self):
        text = '# Memory\n\n```sh\nls\n\npwd\n```\n'
        self.assertEqual(self.merge(text), '# Memory\n\n' + block(self.body) + '\n```sh\nls\n\npwd\n```\n')

    def test_a_code_fence_right_under_the_intro_paragraph_is_not_split(self):
        text = (FIXTURE / 'indexes/fence-after-intro.md').read_text()
        head = '# My memory\n\nShared by my agents. An example follows right under this line:\n'
        merged = self.merge(text)
        self.assertEqual(merged, head + '\n' + block(self.body) + '\n' + text[len(head):])
        self.assertEqual(merged[:merged.index(BEGIN)].count('```') % 2, 0)       # not inside the fence

    def test_a_file_without_a_final_newline(self):
        self.assertEqual(self.merge('# Memory'), '# Memory\n\n' + block(self.body))
        self.assertEqual(self.merge('# Memory\n\nIntro'), '# Memory\n\nIntro\n\n' + block(self.body))

    def test_a_present_block_gets_the_new_body_only(self):
        old = block('An earlier rule.')
        text = '# Memory\n\nIntro.\n\n' + old + '\n## Index\n- [Fact](fact.md) — something\n'
        self.assertEqual(self.merge(text), text.replace(old, block(self.body)))
        at_end = '# Memory\n\n' + old.rstrip('\n')          # the block ends the file, without a newline
        self.assertEqual(self.merge(at_end), '# Memory\n\n' + block(self.body).rstrip('\n'))

    def test_merging_twice_changes_nothing(self):
        for text in (None, '', '# Memory', POPULATED, 'notes\n', '# Memory\n\n' + block('old').rstrip('\n')):
            once = self.merge(text)
            with self.subTest(text=text):
                self.assertEqual(self.merge(once), once)

    def test_damaged_markers_are_refused(self):
        whole = block(self.body)
        cases = {
            'two blocks': '# Memory\n\n' + whole + '\n' + whole,
            'a begin marker only': f'# Memory\n{BEGIN}\nrule\n',
            'an end marker only': f'# Memory\nrule\n{END}\n',
            'the end before the begin': f'{END}\nrule\n{BEGIN}\n',
            'two begin markers': f'{BEGIN}\n{BEGIN}\nrule\n{END}\n',
            'a marker inside a line': f'See {BEGIN} here\nrule\n{END}\n',
        }
        for name, text in cases.items():
            with self.subTest(name), self.assertRaises(memory_rules.MarkerError) as caught:
                self.merge(text)
            self.assertIn('by hand', str(caught.exception))

    def test_a_body_with_a_marker_or_over_the_budget_is_refused(self):
        for body in (f'rule\n{END}\nmore\n', f'{BEGIN}\n', 'x' * (memory_rules.MAX_BODY + 1)):
            with self.subTest(body=body[:40]), self.assertRaises(memory_rules.MarkerError):
                memory_rules.merge(POPULATED, body)
        self.assertEqual(memory_rules.MAX_BODY, 4608)   # the starter test keeps it equal to BLOCK_BUDGET

    def test_undo_takes_an_inserted_block_out_and_keeps_later_edits(self):
        merged = memory_rules.apply(POPULATED, self.body)
        later = merged.text.replace('- Be brief.\n', '- Be brief.\n- Be kind.\n') + '- [New](new.md) — later\n'
        self.assertEqual(memory_rules.undo(later, merged.record()),
                         POPULATED.replace('- Be brief.\n', '- Be brief.\n- Be kind.\n') + '- [New](new.md) — later\n')

    def test_undo_puts_back_the_earlier_body(self):
        before = '# Memory\n\nIntro.\n\n' + block('An earlier rule.') + '\n## Index\n'
        merged = memory_rules.apply(before, self.body)
        self.assertEqual(memory_rules.undo(merged.text + '- [New](new.md) — later\n', merged.record()),
                         before + '- [New](new.md) — later\n')

    def test_undo_refuses_a_block_changed_since(self):
        merged = memory_rules.apply(POPULATED, self.body)
        for later in (merged.text.replace('Rule two.', 'Rule two, mostly.'), POPULATED, merged.text + merged.after):
            with self.subTest(later=later[-60:]), self.assertRaises(memory_rules.Conflict):
                memory_rules.undo(later, merged.record())


# --- installing the fixture manifest into a scratch home --------------------------------------------------------------

class Fixture(unittest.TestCase):
    def setUp(self):
        self.root = Path(tempfile.mkdtemp(prefix='workbench-memory-rules-'))
        self.addCleanup(shutil.rmtree, self.root, ignore_errors=True)
        self.repo = self.root / 'repo'
        shutil.copytree(FIXTURE, self.repo)
        self.home = self.root / 'home'
        self.home.mkdir()

    def run_for(self, log, components=None):
        return Run(Options(home=self.home, real=False, components=components), log=log.append, manifest=load(self.repo))

    def install(self, components=None):
        log = []
        self.run_for(log, components).install()
        return '\n'.join(log)

    def check(self):
        log = []
        self.run_for(log).check()
        return '\n'.join(log)

    def rollback(self, keep_changed=False):
        log = []
        rollback(Options(home=self.home, real=False), 'last', log=log.append, keep_changed=keep_changed)
        return '\n'.join(log)

    def write(self, rel, text):
        path = self.home / rel
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text)
        return path

    def read(self, rel):
        return (self.home / rel).read_text()

    def template(self, rel):
        return (self.repo / 'templates/memory' / rel).read_text()

    def change_template(self, rel, text):
        (self.repo / 'templates/memory' / rel).write_text(text)

    def body(self):
        return self.template('managed-block.md')

    def backups(self):
        folder = self.home / '.local/state/workbench/backups'
        return sorted(folder.iterdir()) if folder.is_dir() else []

    def journal(self):
        return json.loads((self.backups()[-1] / 'journal.json').read_text())

    def assertLinksResolve(self, rel):
        """Every relative Markdown link in the note at rel reaches a file or folder that exists."""
        folder = (self.home / rel).parent
        for target in re.findall(r'\]\(([^)\s]+)\)', self.read(rel)):
            if '://' not in target:
                self.assertTrue((folder / target.split('#')[0]).exists(), f'{rel} links to a missing {target}')

    def populate(self):
        self.write(INDEX, POPULATED)
        self.write('ai-memory/fact.md', 'a fact\n')
        self.write('ai-memory/projects/work/MEMORY.md', '- [Note](note.md) — n\n')

    def merged_populated(self):
        return HEAD + '\n' + block(self.body()) + POPULATED[len(HEAD):]


class Index(Fixture):
    def test_a_fresh_home_gets_the_starter_in_one_change(self):
        self.install()
        self.assertEqual(self.read(INDEX), self.template('MEMORY.md'))
        steps = [step for step in self.journal()['steps'] if step['path'] == INDEX]
        self.assertEqual(len(steps), 1)
        self.assertEqual(steps[0]['why'], 'create')
        self.assertEqual(steps[0]['block']['after'], block(self.body()))      # the receipt a later check reads
        installed = snapshot(self.home)
        self.assertIn('nothing was changed', self.install())
        self.assertEqual(snapshot(self.home), installed)
        self.assertEqual(len(self.backups()), 1)

    def test_a_populated_index_gains_the_block_and_nothing_else_changes(self):
        self.populate()
        before = snapshot(self.home)
        out = self.check()
        self.assertIn(f'add rules block ~/{INDEX}', out)
        self.assertNotIn(f'kept           ~/{INDEX}', out)
        self.assertEqual(snapshot(self.home), before)
        self.assertFalse((self.home / '.local').exists())       # a check takes no lock and writes nothing
        self.install()
        index = self.read(INDEX)
        self.assertEqual(index, self.merged_populated())
        self.assertTrue(index.startswith(HEAD) and index.endswith(POPULATED[len(HEAD):]))
        after = snapshot(self.home)
        for path, value in before.items():
            if path != INDEX:
                self.assertEqual(after[path], value, path)
        installed = snapshot(self.home)
        self.assertIn('nothing was changed', self.install())
        self.assertEqual(snapshot(self.home), installed)

    def test_a_present_block_gets_only_its_body_replaced(self):
        old = block('An earlier rule.')
        text = '# Memory\n\nIntro.\n\n' + old + '\n## Index\n- [Fact](fact.md) — something\n'
        self.write(INDEX, text)
        self.assertIn(f'update rules block ~/{INDEX}', self.check())
        self.install()
        self.assertEqual(self.read(INDEX), text.replace(old, block(self.body())))
        self.assertIn('nothing was changed', self.install())

    def test_an_index_with_a_code_fence_under_its_intro_gets_the_block_before_the_fence(self):
        text = (FIXTURE / 'indexes/fence-after-intro.md').read_text()
        self.write(INDEX, text)
        self.install()
        index = self.read(INDEX)
        self.assertEqual(index, memory_rules.merge(text, self.body()))
        self.assertLess(index.index(END), index.index('```sh'))
        self.assertIn('nothing was changed', self.install())

    def test_an_outdated_block_is_updated_without_a_hand_edit_note(self):
        self.install()
        self.change_template('managed-block.md', 'Fixture rules, second version.\n')
        out = self.check()
        self.assertIn(f'update rules block ~/{INDEX}', out)
        self.assertNotIn('by hand', out)
        self.install()
        self.assertIn(block('Fixture rules, second version.'), self.read(INDEX))

    def test_a_hand_edited_block_is_reported_then_replaced_with_a_backup(self):
        self.install()
        installed = self.read(INDEX)
        edited = installed.replace('One shell action per command.', 'One shell action per command, mostly.')
        self.assertNotEqual(edited, installed)
        self.write(INDEX, edited)
        out = self.check()
        self.assertIn(f'replace hand-edited rules block ~/{INDEX}', out)
        self.assertIn('changed by hand', out)
        self.assertEqual(self.read(INDEX), edited)
        self.install()
        self.assertEqual(self.read(INDEX), installed)
        step = next(step for step in self.journal()['steps'] if step['path'] == INDEX)
        self.assertEqual((self.backups()[-1] / 'files' / step['before']['sha256']).read_text(), edited)
        self.rollback()
        self.assertEqual(self.read(INDEX), edited)

    def test_damaged_markers_refuse_the_file_and_change_nothing(self):
        whole = block(self.body())
        cases = {'two blocks': '# Memory\n\n' + whole + '\n' + whole,
                 'a begin marker only': f'# Memory\n\n{BEGIN}\nrule\n',
                 'the end before the begin': f'# Memory\n\n{END}\nrule\n{BEGIN}\n'}
        for name, text in cases.items():
            with self.subTest(name):
                self.write(INDEX, text)
                before = snapshot(self.home)
                with self.assertRaises(Refused) as refused:
                    self.check()
                self.assertIn(f'{self.home.resolve()}/{INDEX}', str(refused.exception))
                self.assertIn('by hand', str(refused.exception))
                with self.assertRaises(Refused):
                    self.install()
                self.assertEqual(snapshot(self.home), before)
                self.assertEqual(self.backups(), [])

    def test_a_symlinked_index_is_refused(self):
        self.write('notes/MEMORY.md', POPULATED)
        (self.home / 'ai-memory').mkdir()
        (self.home / INDEX).symlink_to('../notes/MEMORY.md')
        with self.assertRaises(Refused) as refused:
            self.check()
        self.assertIn('symlink', str(refused.exception))
        self.assertEqual(self.read('notes/MEMORY.md'), POPULATED)

    def test_a_memory_only_install_needs_no_optional_component(self):
        log = []
        run = self.run_for(log, ['memory'])
        self.assertEqual(run.chosen, ['memory'])
        run.install()
        self.assertEqual(self.read('ai-memory/repo-visibility.md'), self.template('repo-visibility.md'))
        self.assertFalse((self.home / '.config').exists())


class Rollback(Fixture):
    def test_rollback_restores_the_exact_index(self):
        self.populate()
        before = snapshot(self.home)
        self.install()
        self.rollback()
        self.assertEqual(snapshot(self.home), before)

    def test_rollback_takes_the_block_out_and_keeps_a_later_edit_outside_it(self):
        self.populate()
        self.install()
        self.write(INDEX, self.read(INDEX) + '- [New](new.md) — written after installing\n')
        out = self.rollback()
        self.assertEqual(self.read(INDEX), POPULATED + '- [New](new.md) — written after installing\n')
        self.assertIn(f'~/{INDEX} (changed since installing: only the memory rules block was rolled back', out)

    def test_rollback_puts_back_an_earlier_block_and_keeps_a_later_edit(self):
        earlier = '# Memory\n\nIntro.\n\n' + block('An earlier rule.') + '\n## Index\n'
        self.write(INDEX, earlier)
        self.install()
        self.write(INDEX, self.read(INDEX).replace('Intro.', 'Intro, edited later.'))
        self.rollback()
        self.assertEqual(self.read(INDEX), earlier.replace('Intro.', 'Intro, edited later.'))

    def test_rollback_refuses_a_later_edit_inside_the_block(self):
        self.populate()
        self.install()
        edited = self.read(INDEX).replace('One shell action per command.', 'Mine now.')
        self.write(INDEX, edited)
        with self.assertRaises(transaction.RollbackRefused) as refused:
            self.rollback()
        self.assertIn(f'~/{INDEX} changed after installation', str(refused.exception))
        self.assertEqual(self.read(INDEX), edited)
        out = self.rollback(keep_changed=True)
        self.assertIn('(kept)', out)
        self.assertEqual(self.read(INDEX), edited)
        self.assertLinksResolve(INDEX)      # the kept block's rule notes stay with it

    def test_a_fresh_index_with_an_edit_inside_its_block_keeps_what_the_block_links_to(self):
        # The edited index stays whole, as documented; the rule notes its block links to stay with it, so no
        # kept line points at nothing. What it does not link to goes as usual.
        self.install()
        edited = self.read(INDEX).replace('One shell action per command.', 'One shell action per command, then look.')
        self.assertNotEqual(edited, self.read(INDEX))
        self.write(INDEX, edited)
        out = self.rollback()
        self.assertEqual(self.read(INDEX), edited)
        self.assertLinksResolve(INDEX)
        for rel in ('ai-memory/rules/one-command-at-a-time.md', 'ai-memory/rules/times-from-the-clock.md'):
            self.assertEqual(self.read(rel), self.template(rel.removeprefix('ai-memory/')))
            self.assertIn(f'~/{rel} (~/{INDEX} still links to it, so it stays)', out)
        self.assertFalse((self.home / 'ai-memory/rules/README.md').exists())
        self.assertFalse((self.home / 'ai-memory/repo-visibility.md').exists())
        self.assertEqual(self.journal()['status'], 'rolled-back')

    def test_a_fresh_index_whose_block_is_edited_after_the_rollback_planned_stops_before_its_notes(self):
        self.install()
        original, edited = transaction.restore, {}

        def block_edited_meanwhile(*args, **kwargs):
            edited['text'] = self.read(INDEX).replace('One shell action per command.', 'Mine now.')
            self.write(INDEX, edited['text'])
            return original(*args, **kwargs)

        with mock.patch.object(transaction, 'restore', block_edited_meanwhile), \
                self.assertRaises(transaction.RollbackIncomplete):
            self.rollback()
        self.assertEqual(self.read(INDEX), edited['text'])
        self.assertLinksResolve(INDEX)      # the index is checked first, so nothing it links to was removed
        self.rollback()
        self.assertEqual(self.read(INDEX), edited['text'])
        self.assertLinksResolve(INDEX)
        self.assertEqual(self.journal()['status'], 'rolled-back')

    def test_an_owner_link_to_a_later_installs_file_keeps_it_when_that_install_is_rolled_back(self):
        # The later installation leaves the index alone (its block already matches), so its journal has no index
        # step; the rollback must still read the index that stays.
        self.install()
        self.install(components=['relay'])
        self.assertNotIn(INDEX, [step['path'] for step in self.journal()['steps']])
        line = '- [Relay reference](relay-controls/v3/README.md)\n'
        self.write(INDEX, self.read(INDEX) + line)
        out = self.rollback()
        self.assertTrue(self.read(INDEX).endswith(line))                                  # the owner's line
        self.assertEqual(self.read('ai-memory/relay-controls/v3/README.md'),              # its target opens
                         (self.repo / 'templates/relay/README.md').read_text())
        self.assertFalse((self.home / 'ai-memory/relay-controls/v3/words.md').exists())   # the rest goes
        self.assertLinksResolve(INDEX)
        self.assertIn(f'~/ai-memory/relay-controls/v3/README.md (~/{INDEX} still links to it, so it stays)', out)

    def two_installs_and_a_link(self):
        """Memory, then the relay component; the owner links its README from the index."""
        self.install()
        self.install(components=['relay'])
        self.write(INDEX, self.read(INDEX) + '- [Relay reference](relay-controls/v3/README.md)\n')

    def test_a_file_edited_while_the_index_is_read_for_links_stops_the_rollback(self):
        self.two_installs_and_a_link()
        words, original = 'ai-memory/relay-controls/v3/words.md', transaction._linked_from

        def edited_meanwhile(home, indexes, path):
            found = original(home, indexes, path)
            if path == words:
                self.write(words, 'edited during the link check\n')
            return found

        with mock.patch.object(transaction, '_linked_from', edited_meanwhile), \
                self.assertRaises(transaction.RollbackIncomplete):
            self.rollback()
        self.assertEqual(self.read(words), 'edited during the link check\n')
        self.assertTrue((self.home / 'ai-memory/relay-controls/v3/README.md').is_file())

    def memory_kept_outside(self):
        """Memory, then the optional component (a file outside ~/ai-memory); then ~/ai-memory moves to a folder
        outside the home and a symlink takes its place, as for a memory kept on another drive. Returns that folder."""
        self.install()
        self.install(components=['opencode'])
        outside = self.root / 'other-drive/ai-memory'
        outside.parent.mkdir()
        shutil.move(self.home / 'ai-memory', outside)
        (self.home / 'ai-memory').symlink_to(outside)
        return outside

    def rollback_in_a_process(self):
        """The rollback in a process of its own, with a time limit: one that hangs fails the test instead of it."""
        script = (f'import sys\nsys.path.insert(0, {str(REPO)!r})\nfrom pathlib import Path\n'
                  'from installer.engine import Options, rollback\nfrom installer.transaction import RollbackIncomplete\n'
                  f'try:\n    rollback(Options(home=Path({str(self.home)!r}), real=False), "last", log=lambda *a: None)\n'
                  'except RollbackIncomplete as error:\n    print(error)\n    sys.exit(3)\n')
        return subprocess.run([sys.executable, '-c', script], capture_output=True, text=True, timeout=60)

    def test_an_index_outside_the_home_that_cannot_be_searched_stops_the_removal(self):
        outside = self.memory_kept_outside()
        hosts = '.config/opencode-sandbox/allowed-hosts'
        outside.chmod(0o000)                    # the folder holding the index can no longer be searched
        self.addCleanup(outside.chmod, 0o755)
        with self.assertRaises(transaction.RollbackIncomplete) as stopped:
            self.rollback()
        self.assertIn(f'~/{INDEX} cannot be read', str(stopped.exception))
        self.assertTrue((self.home / hosts).is_file())
        outside.chmod(0o755)
        self.rollback()                         # searchable again: the retry finishes
        self.assertFalse((self.home / hosts).exists())
        self.assertEqual(self.journal()['status'], 'rolled-back')

    def test_a_fifo_where_the_index_should_be_stops_the_removal_and_never_hangs(self):
        outside = self.memory_kept_outside()
        (outside / 'MEMORY.md').unlink()
        os.mkfifo(outside / 'MEMORY.md')        # nothing ever writes to it: reading it would wait forever
        result = self.rollback_in_a_process()
        self.assertEqual(result.returncode, 3, result.stdout + result.stderr)
        self.assertIn('not a regular file', result.stdout)
        self.assertTrue((self.home / '.config/opencode-sandbox/allowed-hosts').is_file())

    def test_an_index_symlinked_to_a_fifo_in_the_home_never_hangs(self):
        self.install()
        self.install(components=['opencode'])
        (self.home / INDEX).unlink()
        os.mkfifo(self.home / 'a-fifo')
        (self.home / INDEX).symlink_to('../a-fifo')
        result = self.rollback_in_a_process()
        self.assertEqual(result.returncode, 3, result.stdout + result.stderr)
        self.assertIn('not a regular file', result.stdout)

    def test_an_index_that_cannot_be_read_stops_the_removal_of_what_it_may_link_to(self):
        self.two_installs_and_a_link()
        index = self.home / INDEX
        index.chmod(0o000)
        self.addCleanup(index.chmod, 0o644)
        with self.assertRaises(transaction.RollbackIncomplete) as stopped:
            self.rollback()
        self.assertIn(f'~/{INDEX}', str(stopped.exception))
        readme = 'ai-memory/relay-controls/v3/README.md'
        self.assertEqual(self.read(readme), (self.repo / 'templates/relay/README.md').read_text())
        index.chmod(0o644)
        out = self.rollback()                   # readable again: the retry finishes and still keeps the target
        self.assertIn(f'~/{readme} (~/{INDEX} still links to it, so it stays)', out)
        self.assertTrue((self.home / readme).is_file())
        self.assertFalse((self.home / 'ai-memory/relay-controls/v3/words.md').exists())
        self.assertEqual(self.journal()['status'], 'rolled-back')

    def test_a_fresh_index_given_a_link_before_the_restore_keeps_its_target(self):
        # Planned as a removal of the whole index; the line written before the restore starts turns it into a
        # region rollback, and the rule note the new line links to must stay with it.
        self.install()
        line = '- [My copy of a rule](rules/times-from-the-clock.md)\n'
        self.rollback_written_meanwhile(INDEX, line)
        index = self.read(INDEX)
        self.assertTrue(index.endswith(line))                                             # the owner's line
        self.assertNotIn(BEGIN, index)
        self.assertEqual(self.read('ai-memory/rules/times-from-the-clock.md'),            # its target opens
                         self.template('rules/times-from-the-clock.md'))
        for gone in ('ai-memory/rules/one-command-at-a-time.md', 'ai-memory/rules/README.md'):
            self.assertFalse((self.home / gone).exists(), gone)                           # the rest goes
        self.assertLinksResolve(INDEX)
        self.assertEqual(self.journal()['status'], 'rolled-back')

    def test_a_rollback_stopped_after_the_block_was_put_back_finishes_next_time(self):
        self.populate()
        self.install()
        self.write(INDEX, self.read(INDEX) + '- [New](new.md) — written after installing\n')
        script = ROLLBACK_INTERRUPT.format(repo=str(REPO), index=INDEX, home=str(self.home))
        result = subprocess.run([sys.executable, '-c', script], capture_output=True, text=True, timeout=120)
        self.assertEqual(result.returncode, 9, result.stderr)
        self.assertEqual(self.journal()['status'], 'rolling-back')
        self.assertEqual(self.read(INDEX), POPULATED + '- [New](new.md) — written after installing\n')
        self.rollback()
        self.assertEqual(self.journal()['status'], 'rolled-back')
        self.assertEqual(self.read(INDEX), POPULATED + '- [New](new.md) — written after installing\n')
        self.assertFalse((self.home / 'ai-memory/rules').exists())

    def rollback_written_meanwhile(self, rel, line):
        """Roll back, with line added to rel after the rollback worked out what to restore and before it restores
        anything: nothing was edited before that, so the rollback planned a whole-file restore or removal."""
        original = transaction.restore

        def written_meanwhile(*args, **kwargs):
            self.write(rel, self.read(rel) + line)
            return original(*args, **kwargs)

        with mock.patch.object(transaction, 'restore', written_meanwhile):
            return self.rollback()

    def test_a_populated_index_written_after_the_rollback_planned_keeps_the_line(self):
        self.populate()
        self.install()
        out = self.rollback_written_meanwhile(INDEX, '- [New](new.md) — written meanwhile\n')
        self.assertEqual(self.read(INDEX), POPULATED + '- [New](new.md) — written meanwhile\n')
        self.assertIn('only the memory rules block was rolled back', out)
        self.assertEqual(self.journal()['status'], 'rolled-back')

    def test_a_fresh_index_written_after_the_rollback_planned_keeps_the_line(self):
        self.install()
        self.write('ai-memory/mine.md', 'mine\n')
        self.rollback_written_meanwhile(INDEX, '- [Mine](mine.md) — written meanwhile\n')
        self.assertEqual(self.read(INDEX), self.template('MEMORY.md').replace(block(self.body()) + '\n', '')
                         + '- [Mine](mine.md) — written meanwhile\n')
        self.assertFalse((self.home / 'ai-memory/rules').exists())
        self.assertLinksResolve(INDEX)
        self.assertEqual(self.journal()['status'], 'rolled-back')

    def test_a_note_written_after_the_rollback_planned_stops_it_and_stays(self):
        self.install()
        with self.assertRaises(transaction.RollbackIncomplete):
            self.rollback_written_meanwhile(NOTE, 'written meanwhile\n')
        self.assertTrue(self.read(NOTE).endswith('written meanwhile\n'))
        out = self.rollback()
        self.assertIn(f'~/{NOTE} (changed since installing; it stays)', out)
        self.assertTrue(self.read(NOTE).endswith('written meanwhile\n'))
        self.assertEqual(self.journal()['status'], 'rolled-back')

    def test_an_index_written_before_and_after_the_rollback_planned_keeps_both_lines(self):
        # The region was worked out from the first edit; the second makes the rollback work it out again.
        self.populate()
        self.install()
        self.write(INDEX, self.read(INDEX) + '- [New](new.md) — later\n')
        self.rollback_written_meanwhile(INDEX, '- [Other](other.md) — meanwhile\n')
        self.assertEqual(self.read(INDEX), POPULATED + '- [New](new.md) — later\n- [Other](other.md) — meanwhile\n')
        self.assertEqual(self.journal()['status'], 'rolled-back')

    def test_an_index_whose_block_is_edited_after_the_rollback_planned_stops_it(self):
        self.populate()
        self.install()
        original, edited = transaction.restore, {}

        def block_edited_meanwhile(*args, **kwargs):
            edited['text'] = self.read(INDEX).replace('One shell action per command.', 'Mine now.')
            self.write(INDEX, edited['text'])
            return original(*args, **kwargs)

        with mock.patch.object(transaction, 'restore', block_edited_meanwhile), \
                self.assertRaises(transaction.RollbackIncomplete):
            self.rollback()
        self.assertEqual(self.read(INDEX), edited['text'])

    def test_a_fresh_index_written_to_since_keeps_the_note_and_loses_the_block(self):
        # The rollback removes the rule notes the block links to, so the block goes too; the note stays.
        self.install()
        self.write('ai-memory/mine.md', 'mine\n')
        self.write(INDEX, self.read(INDEX) + '- [Mine](mine.md) — written after installing\n')
        out = self.rollback()
        self.assertIn(f'~/{INDEX} (changed since installing: only the memory rules block was rolled back', out)
        starter = self.template('MEMORY.md')
        self.assertEqual(self.read(INDEX), starter.replace(block(self.body()) + '\n', '')
                         + '- [Mine](mine.md) — written after installing\n')
        self.assertFalse((self.home / 'ai-memory/rules').exists())
        self.assertLinksResolve(INDEX)
        self.install()          # a later install brings the block and its notes back; the note stays
        self.assertIn(block(self.body()), self.read(INDEX))
        self.assertIn('- [Mine](mine.md) — written after installing\n', self.read(INDEX))
        self.assertLinksResolve(INDEX)


INTERRUPT = '''
import os, sys
sys.path.insert(0, {repo!r})
from pathlib import Path
from installer import transaction
from installer.engine import Options, Run
from installer.manifest import load
original = transaction.Transaction._do
def stop(self, step):
    if step.get('path') == {index!r} and {before!r}:
        os._exit(9)     # killed with the journal written, before the index is replaced
    original(self, step)
    if step.get('path') == {index!r}:
        os._exit(9)     # killed after the index was replaced, before the journal recorded it
transaction.Transaction._do = stop
Run(Options(home=Path({home!r}), real=False), log=lambda *a: None, manifest=load(Path({fixture!r}))).install()
'''


ROLLBACK_INTERRUPT = '''
import os, sys
sys.path.insert(0, {repo!r})
from pathlib import Path
from installer import transaction
from installer.engine import Options, rollback
original = transaction.restore
def stop_after_the_index(*args, progress=None, **kwargs):
    def tracked(item):
        progress(item)
        if item == '~/' + {index!r}:
            os._exit(9)     # killed right after the block region was put back
    return original(*args, progress=tracked, **kwargs)
transaction.restore = stop_after_the_index
rollback(Options(home=Path({home!r}), real=False), 'last', log=lambda *a: None)
'''


class Interrupted(Fixture):
    def interrupt(self, before):
        script = INTERRUPT.format(repo=str(REPO), index=INDEX, before=before, home=str(self.home), fixture=str(self.repo))
        result = subprocess.run([sys.executable, '-c', script], capture_output=True, text=True, timeout=120)
        self.assertEqual(result.returncode, 9, result.stderr)

    def recover(self, before):
        with self.assertRaises(Refused) as refused:
            self.install()
        self.assertIn('did not finish', str(refused.exception))
        self.rollback()
        self.assertEqual(snapshot(self.home), before)
        self.install()
        self.assertEqual(self.read(INDEX), self.merged_populated())

    def test_killed_before_the_index_is_replaced(self):
        self.populate()
        before = snapshot(self.home)
        self.interrupt(before=True)
        self.assertEqual(self.read(INDEX), POPULATED)
        self.recover(before)

    def test_an_index_changed_right_before_its_replacement_stops_the_install(self):
        # A program that ignores the lock writes the index after the plan: the check right before the
        # replacement finds it, nothing of the installation stays, and the program's text is kept.
        self.populate()
        before = snapshot(self.home)
        original = transaction.Transaction._do

        def edit_first(self_, step):
            if step.get('path') == INDEX:
                self.write(INDEX, POPULATED + '- [Late](late.md) — written meanwhile\n')
            original(self_, step)

        with mock.patch.object(transaction.Transaction, '_do', edit_first), self.assertRaises(Unsafe) as stopped:
            self.install()
        self.assertIn('changed after it was backed up', str(stopped.exception))
        self.assertEqual(self.journal()['status'], 'rolled-back')
        after = snapshot(self.home)
        self.assertEqual(after.pop(INDEX)[2], (POPULATED + '- [Late](late.md) — written meanwhile\n').encode())
        self.assertEqual(after, {path: value for path, value in before.items() if path != INDEX})

    def test_a_line_written_after_the_merge_read_is_never_overwritten(self):
        # An editor or agent that does not take the lock adds a line right after the installer read the index
        # for its merge. The merge was worked out from the older text, so the install must stop, not back up the
        # newer file and replace it with the older merge.
        self.populate()
        original, lines = memory_rules.apply, []

        def apply_then_write(existing, body):
            merged = original(existing, body)
            if existing is not None:
                lines.append(f'- [Late {len(lines)}](late.md) — written after the read\n')
                self.write(INDEX, self.read(INDEX) + lines[-1])
            return merged

        with mock.patch.object(memory_rules, 'apply', apply_then_write), self.assertRaises(Unsafe) as stopped:
            self.install()
        self.assertIn('changed while the installer was planning', str(stopped.exception))
        self.assertEqual(self.read(INDEX), POPULATED + ''.join(lines))
        self.assertFalse((self.home / 'ai-memory/rules').exists())
        self.install()
        self.assertEqual(self.read(INDEX), self.merged_populated() + ''.join(lines))

    def test_killed_after_the_index_was_replaced(self):
        self.populate()
        before = snapshot(self.home)
        self.interrupt(before=False)
        self.assertEqual(self.read(INDEX), self.merged_populated())
        self.recover(before)


# --- the index lock `ai-memory link` takes ---------------------------------------------------------------------------

class Locking(Fixture):
    def hold_index(self):
        """Hold the index lock the way `ai-memory link` does while it works; returns the open file."""
        path = self.home / LOCK
        path.parent.mkdir(parents=True, exist_ok=True)
        handle = path.open('a')
        fcntl.flock(handle, fcntl.LOCK_EX)
        self.addCleanup(handle.close)
        return handle

    def index_held(self):
        path = self.home / LOCK
        if not path.exists():
            return False
        with path.open('a') as other:
            try:
                fcntl.flock(other, fcntl.LOCK_EX | fcntl.LOCK_NB)
            except BlockingIOError:
                return True
            fcntl.flock(other, fcntl.LOCK_UN)
            return False

    def in_thread(self, work):
        errors = []

        def target():
            try:
                work()
            except BaseException as error:  # reported by the test that started it
                errors.append(error)
        worker = threading.Thread(target=target)
        worker.start()
        self.addCleanup(worker.join, 60)
        return worker, errors

    def link(self, folder):
        process = subprocess.Popen([sys.executable, str(AI_MEMORY), 'link', 'proj', '--dir', str(folder)],
                                   env=support.environment(self.home), stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                                   text=True)
        self.addCleanup(lambda: process.poll() is None and process.kill())
        return process

    def test_ai_memory_link_waits_while_the_block_is_merged(self):
        self.populate()
        folder = self.home / 'work/proj'
        folder.mkdir(parents=True)
        original, seen = transaction.Transaction._do, {}

        def replace_index(self_, step):
            if step.get('path') == INDEX and 'link' not in seen:
                seen['link'] = self.link(folder)
                time.sleep(1.5)         # far longer than a link takes when nothing holds the lock
                seen['waiting'] = seen['link'].poll() is None
                seen['index'] = self.read(INDEX)
            original(self_, step)

        with mock.patch.object(transaction.Transaction, '_do', replace_index):
            self.install()
        out, err = seen['link'].communicate(timeout=60)
        self.assertEqual(seen['link'].returncode, 0, out + err)
        self.assertTrue(seen['waiting'], 'ai-memory link did not wait for the index lock')
        self.assertEqual(seen['index'], POPULATED)
        index = self.read(INDEX)
        self.assertEqual(index.count(BEGIN), 1)
        self.assertIn(block(self.body()), index)
        self.assertIn(PROJECT_LINE, index.splitlines())
        self.assertIn('nothing was changed', self.install())

    def test_the_merge_waits_while_ai_memory_holds_the_index(self):
        self.populate()
        handle = self.hold_index()
        log = []
        worker, errors = self.in_thread(lambda: self.run_for(log).install())
        time.sleep(1.5)
        self.assertTrue(worker.is_alive(), 'the installation did not wait for the index lock')
        self.assertEqual(self.read(INDEX), POPULATED)
        self.write(INDEX, POPULATED + PROJECT_LINE + '\n')       # what the helper writes while it holds the lock
        handle.close()
        worker.join(60)
        self.assertFalse(worker.is_alive())
        self.assertEqual(errors, [])
        self.assertIn('Waiting for', '\n'.join(log))
        index = self.read(INDEX)
        self.assertIn(block(self.body()), index)
        self.assertIn(PROJECT_LINE, index.splitlines())

    def test_a_busy_index_stops_the_install_after_the_wait(self):
        self.populate()
        self.hold_index()
        before = snapshot(self.home)
        with mock.patch.dict(os.environ, {memory_rules.WAIT_VARIABLE: '0.3'}), \
                self.assertRaises(memory_rules.IndexBusy) as busy:
            self.install()
        self.assertIn('nothing was changed', str(busy.exception))
        self.assertEqual(snapshot(self.home), before)
        self.assertEqual(self.backups(), [])

    def test_a_busy_index_after_packages_and_a_vendor_install_names_them(self):
        self.populate()
        self.hold_index()
        cli = self.home / '.local/bin/claude'

        def vendor_install(run):
            cli.parent.mkdir(parents=True, exist_ok=True)     # what a vendor installer leaves in the home
            cli.write_text('#!/bin/sh\necho 9.9.9\n')
            cli.chmod(0o755)
            return {'claude': {'path': str(cli), 'version': '9.9.9', 'installed': True, 'release': 'latest',
                               'installer': 'https://example.org/install.sh'}}

        with mock.patch.object(Run, 'install_agents', vendor_install), \
                mock.patch.object(Run, 'missing', lambda run: (['ripgrep'], [{'name': 'yazi', 'classic': True}])), \
                mock.patch.object(engine.packages, 'install_apt', lambda names, log: None), \
                mock.patch.object(engine.packages, 'install_snaps', lambda snaps, log: None), \
                mock.patch.dict(os.environ, {memory_rules.WAIT_VARIABLE: '0.3'}), \
                self.assertRaises(memory_rules.IndexBusy) as busy:
            self.install()
        message = str(busy.exception)
        self.assertNotIn('nothing was changed', message.lower())
        for done in ('ripgrep', 'yazi', f'claude 9.9.9 at {cli}'):
            self.assertIn(done, message)
        self.assertEqual(self.read(INDEX), POPULATED)
        self.assertEqual(self.backups(), [])

    def test_a_busy_index_stops_a_rollback_with_nothing_restored(self):
        self.populate()
        self.install()
        self.hold_index()
        with mock.patch.dict(os.environ, {memory_rules.WAIT_VARIABLE: '0.3'}), \
                self.assertRaises(memory_rules.IndexBusy) as busy:
            self.rollback()
        self.assertIn('nothing was changed', str(busy.exception))
        self.assertEqual(self.read(INDEX), self.merged_populated())

    def test_install_and_rollback_take_the_index_lock_before_their_own(self):
        self.populate()
        held, real = [], engine.install_lock

        def recording(home):
            held.append(self.index_held())
            return real(home)

        with mock.patch.object(engine, 'install_lock', recording):
            self.install()
            self.rollback()
        # Packages and agent CLIs come first, without the memory's lock; the file transaction and the rollback
        # hold it before they take the installer's own.
        self.assertEqual(held, [False, True, True])

    def test_rollback_waits_while_ai_memory_holds_the_index(self):
        self.populate()
        self.install()
        handle = self.hold_index()
        worker, errors = self.in_thread(lambda: rollback(Options(home=self.home, real=False), 'last', log=lambda *a: None))
        time.sleep(1.5)
        self.assertTrue(worker.is_alive(), 'the rollback did not wait for the index lock')
        self.assertIn(BEGIN, self.read(INDEX))
        handle.close()
        worker.join(60)
        self.assertEqual(errors, [])
        self.assertEqual(self.read(INDEX), POPULATED)

    def test_no_lock_when_the_memory_is_not_changed(self):
        self.install()
        self.hold_index()
        with mock.patch.dict(os.environ, {memory_rules.WAIT_VARIABLE: '0.3'}):
            self.assertIn('nothing was changed', self.install())


# --- the rule notes --------------------------------------------------------------------------------------------------

class RuleNotes(Fixture):
    def test_missing_notes_are_installed(self):
        self.install()
        for name in ('README.md', 'one-command-at-a-time.md', 'times-from-the-clock.md'):
            self.assertEqual(self.read(f'ai-memory/rules/{name}'), self.template(f'rules/{name}'), name)
            self.assertEqual(stat.S_IMODE((self.home / 'ai-memory/rules' / name).stat().st_mode), 0o644)

    def test_notes_as_installed_follow_the_repository(self):
        self.install()
        first = self.read(NOTE)
        self.change_template('rules/one-command-at-a-time.md', first + 'A second paragraph.\n')
        self.assertIn(f'update         ~/{NOTE}', self.check())
        self.install()
        self.assertEqual(self.read(NOTE), first + 'A second paragraph.\n')
        self.rollback()
        self.assertEqual(self.read(NOTE), first)

    def test_a_note_you_changed_stays_and_is_reported(self):
        self.install()
        self.write(NOTE, 'my own version\n')
        self.change_template('rules/one-command-at-a-time.md', 'a newer version\n')
        out = self.check()
        self.assertIn(f'kept           ~/{NOTE} (changed since it was installed', out)
        self.assertNotIn(f'update         ~/{NOTE}', out)
        self.install()
        self.assertEqual(self.read(NOTE), 'my own version\n')

    def test_a_note_that_was_there_first_stays_until_adopted(self):
        self.write(NOTE, 'my own rule\n')
        self.assertIn(f'kept           ~/{NOTE} (not installed by the workbench', self.check())
        self.install()
        self.assertEqual(self.read(NOTE), 'my own rule\n')
        (self.home / NOTE).rename(self.home / 'ai-memory/my-own-rule.md')      # adopting: move yours away
        self.install()
        self.assertEqual(self.read(NOTE), self.template('rules/one-command-at-a-time.md'))
        self.change_template('rules/one-command-at-a-time.md', 'a newer version\n')
        self.install()
        self.assertEqual(self.read(NOTE), 'a newer version\n')
        self.assertEqual(self.read('ai-memory/my-own-rule.md'), 'my own rule\n')

    def test_an_identical_note_needs_nothing(self):
        self.write(NOTE, self.template('rules/one-command-at-a-time.md'))
        out = self.check()
        self.assertNotIn(NOTE, out)

    def test_rollback_keeps_a_note_changed_after_installing(self):
        self.install()
        self.write(NOTE, 'changed after installing\n')
        out = self.rollback()
        self.assertIn(f'~/{NOTE} (changed since installing; it stays)', out)
        self.assertEqual(self.read(NOTE), 'changed after installing\n')
        self.assertFalse((self.home / 'ai-memory/rules/README.md').exists())


class Staging(Fixture):
    """The staging helper the suites use (installer.stage), laying the fixture out again in the same scratch home."""

    def test_staging_again_keeps_an_edited_rule_note(self):
        manifest = load(self.repo)
        stage(self.home, manifest=manifest)
        self.assertEqual(self.read(NOTE), self.template('rules/one-command-at-a-time.md'))
        self.write(NOTE, 'my own version\n')
        (self.home / 'ai-memory/rules/README.md').unlink()
        stage(self.home, manifest=manifest)
        self.assertEqual(self.read(NOTE), 'my own version\n')
        self.assertEqual(self.read('ai-memory/rules/README.md'), self.template('rules/README.md'))


# --- the manifest ----------------------------------------------------------------------------------------------------

class ManifestRules(unittest.TestCase):
    def setUp(self):
        self.root = Path(tempfile.mkdtemp(prefix='workbench-memory-manifest-'))
        self.addCleanup(shutil.rmtree, self.root, ignore_errors=True)
        self.repo = self.root / 'repo'
        shutil.copytree(FIXTURE, self.repo)

    def edit(self, old, new):
        path = self.repo / 'manifests/files.toml'
        text = path.read_text()
        self.assertIn(old, text)
        path.write_text(text.replace(old, new, 1))

    def test_the_fixture_manifest_is_sound(self):
        self.assertEqual(problems(load(FIXTURE)), [])

    def test_tree_entries_take_the_managed_kind(self):
        notes = [entry for entry in load(FIXTURE).entries if entry.target.startswith('ai-memory/rules/')]
        self.assertEqual(len(notes), 3)
        self.assertEqual({entry.kind for entry in notes}, {'seed-or-managed'})

    def test_a_tree_holds_files_or_managed_notes_only(self):
        self.edit('kind = "seed-or-managed"', 'kind = "merge"')
        with self.assertRaises(ManifestError):
            load(self.repo)

    def test_a_seed_shares_its_target_with_the_memory_rules_merge_only(self):
        self.edit('strategy = "memory-rules-block"', 'strategy = "claude-import"')
        self.assertTrue(any('ai-memory/MEMORY.md' in problem for problem in problems(load(self.repo))))

    @unittest.skipUnless(any(entry.strategy == 'memory-rules-block' for entry in load().entries),
                         "the repository's manifest does not merge the memory rules yet")
    def test_the_repository_starter_already_holds_the_block_it_merges(self):
        manifest = load()
        merge = next(entry for entry in manifest.entries if entry.strategy == 'memory-rules-block')
        seed = next(entry for entry in manifest.entries if entry.kind == 'seed' and entry.target == merge.target)
        starter = (REPO / seed.source).read_text()
        self.assertEqual(memory_rules.merge(starter, (REPO / merge.source).read_text()), starter)


if __name__ == '__main__':
    unittest.main(verbosity=2)
