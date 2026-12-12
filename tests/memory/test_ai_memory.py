#!/usr/bin/env python3
"""Tests for the staged ai-memory helper, each run against a fresh temporary home folder."""
import contextlib
import ctypes
import errno
import fcntl
import hashlib
import importlib.machinery
import io
import importlib.util
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
import tempfile
import time
import unittest
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import support  # noqa: E402

SCRIPT = support.home() / '.local/bin/ai-memory'
GLOBAL_INDEX = '''# Global memory

Rules here.

## Index
- [User profile](user-profile.md) — who
- [Machine](machine.md) — what
'''


SYSTEMCTL_STAND_IN = '''#!/bin/sh
here=$(dirname "$0")
printf '%s\\n' "$*" >> "$here/calls"
[ -e "$here/fail" ] && { echo "Failed to connect to bus" >&2; exit 1; }
[ -e "$here/slow" ] && { sleep 30 & echo $! > "$here/sleep-pid"; wait; }
case "$*" in
    *MainPID*) cat "$here/main-pid" ;;
    *NFileDescriptorStore*) cat "$here/stores" ;;
    *) exit 2 ;;
esac
'''


class Base(unittest.TestCase):
    def setUp(self):
        self.home = Path(tempfile.mkdtemp(prefix='aimem-'))
        self.addCleanup(shutil.rmtree, self.home)
        self.memory = self.home / 'ai-memory'
        self.memory.mkdir()
        (self.memory / 'MEMORY.md').write_text(GLOBAL_INDEX)
        (self.memory / 'user-profile.md').write_text('profile\n')
        # Tidy refuses while any program writes to the memory, or might: it reads the process table first. The tests
        # give it a stand-in table (empty unless a test adds a process), so programs running on the machine do not
        # decide them; one test reads the real /proc.
        self.proc = self.home / 'proc-stand-in'
        self.proc.mkdir()
        # And a stand-in systemctl (tidy asks it about the user's service manager): the real one is never needed.
        # It answers from files beside it: main-pid, stores; with a file 'fail' it fails, with 'slow' it hangs.
        self.systemctl = self.home / 'systemctl-stand-in'
        self.systemctl.mkdir()
        (self.systemctl / 'main-pid').write_text('1\n')
        (self.systemctl / 'stores').write_text('0\n')
        (self.systemctl / 'systemctl').write_text(SYSTEMCTL_STAND_IN)
        (self.systemctl / 'systemctl').chmod(0o755)
        self.env = {**os.environ, 'HOME': str(self.home), 'GIT_CONFIG_NOSYSTEM': '1', 'AI_MEMORY_PROC': str(self.proc),
                    'AI_MEMORY_SYSTEMCTL': str(self.systemctl / 'systemctl')}
        self.env.pop('XDG_CONFIG_HOME', None)
        self.env.pop('GIT_CONFIG_GLOBAL', None)

    def fake_process(self, pid, command, files=(), hidden=False, state='S', argv=None, stat_unreadable=False, threads=1):
        """A process in the stand-in table: its command (str, or bytes for a name that is not UTF-8), and each (path,
        open flags) it holds; hidden: its open files cannot be listed (a program that keeps them from /proc, or a
        zombie); state and threads: its state letter and thread count (field 20) in /proc/<pid>/stat; argv: its command
        line (default: the command alone)."""
        folder = self.proc / str(pid)
        (folder / 'fd').mkdir(parents=True)
        (folder / 'fdinfo').mkdir()
        name = command if isinstance(command, bytes) else command.encode()
        (folder / 'comm').write_bytes(name + b'\n')
        (folder / 'stat').write_bytes(b'%d (%s) %s 1 %d %d 0 -1 4194560 0 0 0 0 0 0 0 0 20 0 %d 0\n'
                                      % (pid, name, state.encode(), pid, pid, threads))
        (folder / 'cmdline').write_bytes(b''.join(arg + b'\0' for arg in (argv or [name])))
        if stat_unreadable:
            (folder / 'stat').chmod(0)
            self.addCleanup(lambda: (folder / 'stat').exists() and (folder / 'stat').chmod(0o644))
        for number, (path, flags) in enumerate(files, 3):
            (folder / 'fd' / str(number)).symlink_to(os.path.realpath(path))
            (folder / 'fdinfo' / str(number)).write_text(f'pos:\t0\nflags:\t0{flags:o}\nmnt_id:\t21\n')
        if hidden:
            (folder / 'fd').chmod(0)
            self.addCleanup(lambda: (folder / 'fd').exists() and (folder / 'fd').chmod(0o755))   # unless removed
        return folder

    def run_tool(self, *args, cwd=None, ok=True):
        result = subprocess.run([str(SCRIPT), *args], cwd=cwd or self.home, env=self.env,
                                capture_output=True, text=True)
        if ok is not None:
            self.assertEqual(result.returncode == 0, ok, result.stdout + result.stderr)
        return result

    def folder(self, *parts):
        path = self.home.joinpath(*parts)
        path.mkdir(parents=True, exist_ok=True)
        return path

    def index(self):
        return (self.memory / 'MEMORY.md').read_text()

    def project_lines(self):
        return [line for line in self.index().splitlines() if line.startswith('- [') and '(projects/' in line]

    def git(self, folder, *args):
        return subprocess.run(['git', '-C', str(folder), *args], env=self.env, capture_output=True, text=True)

    def claude_memory(self, folder):
        return self.home / '.claude/projects' / re.sub(r'[^A-Za-z0-9]', '-', str(folder)) / 'memory'

    def scatter(self):
        """A memory from before global/: notes at the top level, linked from the index, from each other, from a
        project's index and notes, from a draft folder; a managed rule and the public list that stay where they are."""
        for name, text in SCATTERED.items():
            path = self.memory / name
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(text)

    def tree(self):
        """{relative path: bytes} of every file in the memory except its git history."""
        return {str(p.relative_to(self.memory)): p.read_bytes() for p in sorted(self.memory.rglob('*'))
                if p.is_file() and '.git' not in p.relative_to(self.memory).parts}

    def run_inside(self, *args, patch=None):
        """Run the staged helper in this process, with HOME at this test's home, after patch(tool) has replaced one of
        its steps. Returns (what ended it: an exit code, a die() message or the exception that escaped; stdout)."""
        loader = importlib.machinery.SourceFileLoader('ai_memory_inside', str(SCRIPT))
        out = io.StringIO()
        with mock.patch.dict(os.environ, self.env, clear=True):
            tool = importlib.util.module_from_spec(importlib.util.spec_from_loader(loader.name, loader))
            loader.exec_module(tool)  # Reads HOME now, so it uses this test's home.
            if patch:
                patch(tool)
            with mock.patch.object(sys, 'argv', ['ai-memory', *args]), contextlib.redirect_stdout(out):
                try:
                    tool.main()
                except SystemExit as end:
                    result = end.code
                except Exception as error:   # what escaped, for the test to inspect
                    result = error
        return result, out.getvalue()


SCATTERED = {
    'MEMORY.md': '# Global memory\n\nRules here.\n\n## Index\n'
                 '- [User profile](user-profile.md) — who\n'
                 '- [Machine](machine.md) — what\n'
                 '- [Setup](./setup-notes.md#disks) — where things are\n'
                 '- [Public folders](repo-visibility.md) — which folders are public\n'
                 '- [Gone](missing-note.md) — a note deleted long ago\n'
                 '\n## Projects\n'
                 'Private memory for one folder each, in `projects/<name>/`. `ai-memory status` checks the links.\n'
                 '- [demo](projects/demo/MEMORY.md) — `~/demo`\n',
    'user-profile.md': '---\nname: user-profile\ndescription: who\nmetadata:\n  type: user\n---\n'
                       'Works on [the demo](projects/demo/MEMORY.md); see [[machine]] and [the machine](machine.md "its notes").\n'
                       'Public folders: [list](repo-visibility.md). Rule: [one command](rules/one-command-at-a-time.md).\n'
                       'A page: [docs](https://example.com/page.md).\n',
    'machine.md': 'The person is described in ~/ai-memory/user-profile.md; see also [setup](setup-notes.md).\n',
    'setup-notes.md': 'disks\n',
    'repo-visibility.md': '**Public list:**\n\n**Private:** every folder not listed above.\n',
    'notes.txt': 'not a note: left where it is\n',
    'projects/demo/MEMORY.md': '- [Decision](decision.md) — why\n- [Who](../../user-profile.md) — the person\n',
    'projects/demo/decision.md': 'See [the machine](../../machine.md).\n',
    'rules/one-command-at-a-time.md': 'See [the list](../repo-visibility.md).\n',
    'drafts/idea.md': 'Ask [the person](../user-profile.md) first.\n',
}
TIDIED = {
    'MEMORY.md': SCATTERED['MEMORY.md'].replace('](user-profile.md)', '](global/user-profile.md)')
                                       .replace('](machine.md)', '](global/machine.md)')
                                       .replace('](./setup-notes.md#disks)', '](global/setup-notes.md#disks)'),
    'global/user-profile.md': SCATTERED['user-profile.md'].replace('](projects/', '](../projects/')
                                                          .replace('](repo-visibility.md)', '](../repo-visibility.md)')
                                                          .replace('](rules/', '](../rules/'),
    'global/machine.md': SCATTERED['machine.md'].replace('~/ai-memory/user-profile.md', '~/ai-memory/global/user-profile.md'),
    'global/setup-notes.md': SCATTERED['setup-notes.md'],
    'repo-visibility.md': SCATTERED['repo-visibility.md'],
    'notes.txt': SCATTERED['notes.txt'],
    'projects/demo/MEMORY.md': SCATTERED['projects/demo/MEMORY.md'].replace('../../user-profile.md',
                                                                            '../../global/user-profile.md'),
    'projects/demo/decision.md': SCATTERED['projects/demo/decision.md'].replace('../../machine.md',
                                                                                '../../global/machine.md'),
    'rules/one-command-at-a-time.md': SCATTERED['rules/one-command-at-a-time.md'],
    'drafts/idea.md': SCATTERED['drafts/idea.md'].replace('../user-profile.md', '../global/user-profile.md'),
}


def no_replace_missing(tool):
    """Make the loaded helper's renameat2 behave as on a filesystem without RENAME_NOREPLACE (moves fall back to a
    hard link) that can still swap two names (RENAME_EXCHANGE)."""
    real = tool.renameat2()

    def renameat2():
        def call(first_dir, first, second_dir, second, flags):
            if flags == tool.RENAME_NOREPLACE:
                ctypes.set_errno(errno.EINVAL)
                return -1
            return real(first_dir, first, second_dir, second, flags)
        return call
    tool.renameat2 = renameat2


def no_exchange(tool):
    """Make the loaded helper's renameat2 behave as on a filesystem that cannot swap two names (no RENAME_EXCHANGE)."""
    real = tool.renameat2()

    def renameat2():
        def call(first_dir, first, second_dir, second, flags):
            if flags == tool.RENAME_EXCHANGE:
                ctypes.set_errno(errno.EINVAL)
                return -1
            return real(first_dir, first, second_dir, second, flags)
        return call
    tool.renameat2 = renameat2


class Tidy(Base):
    """ai-memory tidy: every top-level note except MEMORY.md and repo-visibility.md moves into global/, and every
    relative link to a moved note, or from one, still leads to the same file."""

    def setUp(self):
        super().setUp()
        (self.memory / 'user-profile.md').unlink()
        self.scatter()

    def test_moves_the_notes_and_fixes_every_link(self):
        out = self.run_tool('tidy').stdout
        self.assertEqual(self.tree(), {name: text.encode() for name, text in TIDIED.items()})
        self.assertIn('Moved 3 notes into ~/ai-memory/global/', out)
        for name in ('machine.md', 'setup-notes.md', 'user-profile.md'):
            self.assertIn(f'  {name}', out)
        self.assertIn('Fixed 10 links in 6 files', out)
        self.assertIn('  MEMORY.md (3)', out)
        self.assertNotIn('rules/', out.split('Fixed', 1)[1].split('Outside', 1)[0])

    def test_dry_run_shows_the_plan_and_changes_nothing(self):
        before = self.tree()
        out = self.run_tool('tidy', '--dry-run').stdout
        self.assertEqual(self.tree(), before)
        self.assertFalse((self.memory / 'global').exists())
        self.assertIn('Would move 3 notes into ~/ai-memory/global/', out)
        self.assertIn('Would fix 10 links in 6 files', out)
        self.assertIn('Nothing was changed (--dry-run).', out)

    def test_a_second_run_changes_nothing(self):
        self.run_tool('tidy')
        tidied = self.tree()
        out = self.run_tool('tidy').stdout
        self.assertEqual(self.tree(), tidied)
        self.assertIn('Nothing to tidy', out)

    def test_a_name_in_both_places_stops_before_anything_moves(self):
        (self.memory / 'global').mkdir()
        (self.memory / 'global/machine.md').write_text('another machine note\n')
        before = self.tree()
        result = self.run_tool('tidy', ok=False)
        self.assertIn('machine.md', result.stderr)
        self.assertIn('Nothing was moved', result.stderr)
        self.assertEqual(self.tree(), before)

    def test_an_earlier_move_is_finished(self):
        # A note already in global/ that links still point to at the top level (moved by hand, or a run cut off).
        (self.memory / 'global').mkdir()
        (self.memory / 'setup-notes.md').rename(self.memory / 'global/setup-notes.md')
        self.run_tool('tidy')
        self.assertEqual(self.tree(), {name: text.encode() for name, text in TIDIED.items()})

    def test_folders_and_other_files_stay(self):
        self.run_tool('tidy')
        self.assertTrue((self.memory / 'drafts').is_dir())
        self.assertTrue((self.memory / 'notes.txt').is_file())
        self.assertEqual(sorted(p.name for p in self.memory.iterdir()),
                         ['MEMORY.md', 'drafts', 'global', 'notes.txt', 'projects', 'repo-visibility.md', 'rules'])

    def test_status_warns_about_top_level_notes_until_tidy(self):
        before = self.run_tool('status', ok=None).stdout
        self.assertIn('warning: 3 notes at the top level of ~/ai-memory (machine.md, setup-notes.md, user-profile.md)',
                      before)
        self.assertIn('run ai-memory tidy', before)
        self.run_tool('tidy')
        self.assertNotIn('top level', self.run_tool('status', ok=None).stdout)

    def test_the_history_records_the_moves_as_pure_renames(self):
        # Short notes whose links change would look like one note deleted and another added; tidy commits the moves
        # first, so each one is a rename, and the next snapshot holds the fixed links.
        self.run_tool('snapshot')
        self.run_tool('tidy')
        self.assertEqual(self.git(self.memory, 'log', '-1', '--format=%s').stdout.strip(),
                         'ai-memory tidy: moved 3 notes into global/')
        changes = self.git(self.memory, 'show', '--name-status', '-M', '--format=', 'HEAD').stdout.splitlines()
        self.assertEqual(sorted(changes), ['R100\tmachine.md\tglobal/machine.md',
                                           'R100\tsetup-notes.md\tglobal/setup-notes.md',
                                           'R100\tuser-profile.md\tglobal/user-profile.md'])
        self.run_tool('snapshot')
        edited = self.git(self.memory, 'show', '--name-status', '--format=', 'HEAD').stdout.splitlines()
        self.assertEqual(sorted(edited), ['M\tMEMORY.md', 'M\tdrafts/idea.md', 'M\tglobal/machine.md',
                                          'M\tglobal/user-profile.md', 'M\tprojects/demo/MEMORY.md',
                                          'M\tprojects/demo/decision.md'])

    def test_tidy_starts_no_history(self):
        self.run_tool('tidy')
        self.assertFalse((self.memory / '.git').exists())

    def test_a_note_that_appears_in_global_meanwhile_is_never_replaced(self):
        # An editor saves global/setup-notes.md after tidy checked the names and before it moves that note. The
        # editor's file stays; tidy stops at that note, keeps the links of the note it already moved working, and
        # says what happened. Both ways of moving are tried: renameat2 without replacing, and link + unlink.
        editor = 'written by an editor while tidy ran\n'
        for fallback in (False, True):
            with self.subTest(link_fallback=fallback):
                shutil.rmtree(self.memory)
                self.memory.mkdir()
                self.scatter()

                def patch(tool):
                    original = tool.move_note

                    def move_note(source, target):
                        if Path(target).name == 'setup-notes.md':
                            Path(target).write_text(editor)
                        return original(source, target)
                    tool.move_note = move_note
                    if fallback:
                        no_replace_missing(tool)

                result, out = self.run_inside('tidy', patch=patch)
                self.assertIsInstance(result, str, out)
                self.assertIn('setup-notes.md', result)
                self.assertIn('stopped there', result)
                self.assertEqual((self.memory / 'global/setup-notes.md').read_text(), editor)
                self.assertEqual((self.memory / 'setup-notes.md').read_text(), SCATTERED['setup-notes.md'])
                self.assertEqual((self.memory / 'user-profile.md').read_text(),
                                 SCATTERED['user-profile.md'].replace('](machine.md "', '](global/machine.md "'))
                self.assertEqual((self.memory / 'global/machine.md').read_text(),
                                 SCATTERED['machine.md'].replace('](setup-notes.md)', '](../setup-notes.md)'))
                self.assertIn('- [Machine](global/machine.md) — what', self.index())
                self.assertIn('- [Setup](./setup-notes.md#disks) — where things are', self.index())
                self.assertEqual((self.memory / 'projects/demo/decision.md').read_text(),
                                 'See [the machine](../../global/machine.md).\n')
                self.assertFalse((self.memory / '.tidy-journal.json').exists())
                self.assertIn('Moved 1 note into ~/ai-memory/global/', out)

    def test_an_interruption_after_the_moves_is_finished_by_the_next_run(self):
        # The power goes after the notes moved and before any link was fixed. The next run finishes from the journal:
        # the outgoing links of a moved note (to repo-visibility.md, which stays at the top) are fixed too.
        def patch(tool):
            def power_cut(*args, **kwargs):
                raise RuntimeError('power cut')
            tool.fix_links = power_cut

        result, _ = self.run_inside('tidy', patch=patch)
        self.assertIsInstance(result, RuntimeError)
        self.assertTrue((self.memory / '.tidy-journal.json').is_file())
        self.assertIn('](repo-visibility.md)', (self.memory / 'global/user-profile.md').read_text())
        self.assertIn('stopped before it was done', self.run_tool('status', ok=None).stdout)
        out = self.run_tool('tidy').stdout
        self.assertIn('Finishing an earlier ai-memory tidy', out)
        self.assertEqual(self.tree(), {name: text.encode() for name, text in TIDIED.items()})
        self.assertIn('Nothing to tidy', self.run_tool('tidy').stdout)

    def test_an_interruption_between_two_moves_is_finished_by_the_next_run(self):
        def patch(tool):
            original = tool.move_note

            def move_note(source, target):
                if Path(source).name == 'setup-notes.md':
                    raise RuntimeError('power cut')
                return original(source, target)
            tool.move_note = move_note

        result, _ = self.run_inside('tidy', patch=patch)
        self.assertIsInstance(result, RuntimeError)
        self.assertTrue((self.memory / 'global/machine.md').exists())
        self.assertTrue((self.memory / 'setup-notes.md').exists())
        self.run_tool('tidy')
        self.assertEqual(self.tree(), {name: text.encode() for name, text in TIDIED.items()})

    def test_a_failed_commit_between_the_phases_still_fixes_every_link(self):
        self.run_tool('snapshot')

        def patch(tool):
            def failing(title):
                raise SystemExit('ai-memory: git commit failed: the disk is full')
            tool.record = failing

        result, out = self.run_inside('tidy', patch=patch)
        self.assertIn(result, (0, None), out)
        self.assertIn('git commit failed: the disk is full', out)
        self.assertEqual(self.tree(), {name: text.encode() for name, text in TIDIED.items()})

    def test_the_journal_never_enters_the_history(self):
        self.run_tool('snapshot')

        def patch(tool):
            def power_cut(*args, **kwargs):
                raise RuntimeError('power cut')
            tool.fix_links = power_cut

        self.run_inside('tidy', patch=patch)
        self.assertTrue((self.memory / '.tidy-journal.json').is_file())
        self.run_tool('snapshot')
        files = self.git(self.memory, 'ls-files').stdout.split()
        self.assertNotIn('.tidy-journal.json', files)
        self.assertIn('global/user-profile.md', files)

    def test_symlinks_to_a_moving_note_are_reported_and_left_alone(self):
        (self.memory / 'drafts/latest.md').symlink_to('../user-profile.md')
        (self.memory / 'profile-link.md').symlink_to('user-profile.md')
        plan = self.run_tool('tidy', '--dry-run').stdout
        out = self.run_tool('tidy').stdout
        for text in (plan, out):
            self.assertIn('symlink', text)
            self.assertIn('  drafts/latest.md -> ../user-profile.md', text)
            self.assertIn('  profile-link.md -> user-profile.md', text)
        self.assertEqual(os.readlink(self.memory / 'drafts/latest.md'), '../user-profile.md')
        self.assertEqual(os.readlink(self.memory / 'profile-link.md'), 'user-profile.md')
        self.assertTrue((self.memory / 'global/user-profile.md').is_file())

    def test_a_symlink_in_global_back_to_a_pending_note_never_deletes_it(self):
        # An interrupted run left machine.md pending; global/machine.md is now a symlink back to it. Followed, the two
        # names look like one file (an interrupted hard-link move), and the original would be unlinked.
        original = (self.memory / 'machine.md').read_bytes()
        (self.memory / 'global').mkdir()
        (self.memory / 'global/machine.md').symlink_to('../machine.md')
        (self.memory / '.tidy-journal.json').write_text(json.dumps({'version': 2, 'moves': [
            {'name': 'machine.md', 'state': 'pending', 'before': hashlib.sha256(original).hexdigest()}]}))
        result = self.run_tool('tidy', ok=False)
        self.assertEqual((self.memory / 'machine.md').read_bytes(), original)
        self.assertTrue((self.memory / 'global/machine.md').is_symlink())
        self.assertIn('machine.md', result.stderr)

    def test_a_note_fixed_by_hand_between_the_move_and_the_retry_keeps_its_links(self):
        # The run stops right after the moves. The person corrects the moved note's link to the public list by hand,
        # then runs tidy again. The note's text is no longer the one it was moved with, so it is left as it is.
        def patch(tool):
            original = tool.move_notes

            def move_then_stop(journal):
                original(journal)
                raise RuntimeError('power cut')
            tool.move_notes = move_then_stop

        result, _ = self.run_inside('tidy', patch=patch)
        self.assertIsInstance(result, RuntimeError)
        note = self.memory / 'global/user-profile.md'
        corrected = note.read_text().replace('](repo-visibility.md)', '](../repo-visibility.md)')
        note.write_text(corrected)
        out = self.run_tool('tidy').stdout
        self.assertEqual(note.read_text(), corrected)
        self.assertNotIn('../../repo-visibility.md', note.read_text())
        self.assertIn('check them by hand', out)
        self.assertIn('  global/user-profile.md', out)
        self.assertEqual((self.memory / 'MEMORY.md').read_text(), TIDIED['MEMORY.md'])

    def test_a_line_saved_during_link_repair_keeps_its_bytes(self):
        # An editor saves MEMORY.md (a new line of the person's) after tidy read it and before tidy replaces it. The
        # person's file stays exactly as saved, tidy names it, and the next run fixes its links around the new line.
        # Ordering: tidy reads MEMORY.md and computes the fix; the save lands (closed again: no writer is holding it);
        # then tidy swaps its fix in, finds the displaced text is not what it read, and swaps the save straight back.
        line = '- [Owner note](global/owner-note.md) — saved while tidy ran\n'
        for atomic in (True, False):
            with self.subTest(atomic_save=atomic):
                shutil.rmtree(self.memory)
                self.memory.mkdir()
                self.scatter()
                saved = SCATTERED['MEMORY.md'] + line

                def patch(tool, atomic=atomic):
                    original, done = tool.relink, []

                    def relink(text, old_folder, new_folder, relocated):
                        result = original(text, old_folder, new_folder, relocated)
                        if '## Index' in text and (tool.GLOBAL / 'user-profile.md').exists() and not done:
                            done.append(True)
                            index = tool.ROOT / 'MEMORY.md'
                            if atomic:
                                (tool.ROOT / '.editor-save').write_text(saved)
                                os.replace(tool.ROOT / '.editor-save', index)
                            else:
                                with index.open('w') as file:
                                    file.write(saved)
                        return result
                    tool.relink = relink

                result, out = self.run_inside('tidy', patch=patch)
                self.assertIsInstance(result, str, out)
                self.assertIn('MEMORY.md', result)
                self.assertEqual((self.memory / 'MEMORY.md').read_text(), saved)
                self.assertTrue((self.memory / '.tidy-journal.json').exists())
                self.assertEqual([p.name for p in self.memory.glob('*.tidy-displaced')], [])
                self.run_tool('tidy')
                self.assertEqual((self.memory / 'MEMORY.md').read_text(), TIDIED['MEMORY.md'] + line)
                self.assertFalse((self.memory / '.tidy-journal.json').exists())
                self.assertEqual([p.name for p in self.memory.rglob('*.tidy-displaced')], [])

    def test_an_interruption_right_after_the_first_exchange_restores_the_owners_save(self):
        # The decisive ordering: the person's save lands just before tidy's first swap, the swap succeeds (MEMORY.md
        # now holds tidy's fix, the person's save sits under the journalled name MEMORY.md.tidy-displaced), and the
        # process dies before it compares. The retry finds the journalled swap first, puts the person's save back
        # and names it, then fixes the links around it.
        line = '- [Owner note](global/owner-note.md) — saved just before the swap\n'
        saved = SCATTERED['MEMORY.md'] + line

        def patch(tool):
            real = tool.exchange

            def exchange(first, second):
                if Path(second).name == 'MEMORY.md' and Path(second).parent == tool.ROOT:
                    Path(second).write_text(saved)
                    swapped = real(first, second)
                    raise RuntimeError(f'power cut right after the swap (swapped: {swapped})')
                return real(first, second)
            tool.exchange = exchange

        result, _ = self.run_inside('tidy', patch=patch)
        self.assertIsInstance(result, RuntimeError)
        self.assertIn('swapped: True', str(result))
        self.assertEqual((self.memory / 'MEMORY.md.tidy-displaced').read_text(), saved)
        journal = json.loads((self.memory / '.tidy-journal.json').read_text())
        self.assertEqual(journal['exchange']['aside'], 'MEMORY.md.tidy-displaced')
        out = self.run_tool('tidy').stdout
        restored = [text for text in out.splitlines() if text.startswith('Restored')]
        self.assertEqual(len(restored), 1, out)
        self.assertIn('MEMORY.md', restored[0])
        self.assertEqual((self.memory / 'MEMORY.md').read_text(), TIDIED['MEMORY.md'] + line)
        self.assertFalse((self.memory / 'MEMORY.md.tidy-displaced').exists())
        self.assertFalse((self.memory / '.tidy-journal.json').exists())

    def test_a_failed_swap_back_is_an_unresolved_conflict(self):
        # Ordering: the save lands before the swap; the swap succeeds; the comparison finds the person's text; the
        # swap back fails. Nothing may claim success: the journal stays, both files are named, tidy exits 1.
        line = '- [Owner note](global/owner-note.md) — saved before the swap\n'
        saved = SCATTERED['MEMORY.md'] + line

        def patch(tool):
            real, calls = tool.exchange, []

            def exchange(first, second):
                if Path(second).name == 'MEMORY.md' and Path(second).parent == tool.ROOT:
                    calls.append(second)
                    if len(calls) == 1:
                        Path(second).write_text(saved)
                        return real(first, second)
                    raise OSError(errno.EIO, 'swap back failed')
                return real(first, second)
            tool.exchange = exchange

        result, out = self.run_inside('tidy', patch=patch)
        self.assertIsInstance(result, str, out)
        self.assertIn('MEMORY.md.tidy-displaced', result)
        self.assertIn('MEMORY.md', result)
        self.assertTrue((self.memory / '.tidy-journal.json').exists())
        self.assertEqual((self.memory / 'MEMORY.md.tidy-displaced').read_text(), saved)
        # The retry resolves it: the person's save goes back in place, then the links are fixed around it.
        self.run_tool('tidy')
        self.assertEqual((self.memory / 'MEMORY.md').read_text(), TIDIED['MEMORY.md'] + line)
        self.assertFalse((self.memory / 'MEMORY.md.tidy-displaced').exists())

    def test_without_exchange_tidy_moves_the_notes_and_stops_before_any_link_repair(self):
        result, out = self.run_inside('tidy', patch=no_exchange)
        self.assertIsInstance(result, str, out)
        self.assertIn('swap', result)
        self.assertIn('by hand', result)
        self.assertTrue((self.memory / 'global/user-profile.md').exists())
        self.assertEqual((self.memory / 'MEMORY.md').read_text(), SCATTERED['MEMORY.md'])
        self.assertEqual((self.memory / 'global/user-profile.md').read_text(), SCATTERED['user-profile.md'])
        self.assertTrue((self.memory / '.tidy-journal.json').exists())
        self.assertEqual([p.name for p in self.memory.rglob('*.tidy-displaced')], [])
        # On a filesystem that can swap, the next run finishes the links.
        self.run_tool('tidy')
        self.assertEqual(self.tree(), {name: text.encode() for name, text in TIDIED.items()})

    def test_a_pending_note_that_became_a_symlink_is_left_where_it_is(self):
        # An interrupted run left machine.md pending; before the retry it became a relative symlink (global/ has no
        # machine.md). Moved into global/, the link would lead nowhere; it is refused and never read.
        (self.memory / 'machine.md').unlink()
        (self.memory / 'machine.md').symlink_to('setup-notes.md')
        (self.memory / 'global').mkdir()
        (self.memory / '.tidy-journal.json').write_text(json.dumps({'version': 2, 'moves': [
            {'name': 'machine.md', 'state': 'pending', 'before': 'f' * 64}]}))
        result = self.run_tool('tidy', ok=False)
        self.assertTrue((self.memory / 'machine.md').is_symlink())
        self.assertEqual(os.readlink(self.memory / 'machine.md'), 'setup-notes.md')
        self.assertFalse(os.path.lexists(self.memory / 'global/machine.md'))
        self.assertIn('machine.md', result.stderr)
        self.assertIn('no longer a plain file', result.stderr)

    def leftovers(self):
        return sorted(str(p.relative_to(self.memory)) for p in self.memory.rglob('*')
                      if 'tidy-displaced' in p.name or 'tidy-staging' in p.name)

    def test_a_late_writer_on_the_original_keeps_its_bytes_under_a_name(self):
        # Ordering: the last scan before the swap finds no writer; an editor then opens the original MEMORY.md for
        # appending; tidy swaps (the original inode is now MEMORY.md.tidy-displaced) and settles; the editor writes and
        # flushes into that inode. Its bytes must survive under a name, and tidy must say so.
        line = '- [Late](global/late.md) — written after tidy read the index\n'
        held = []

        def patch(tool):
            real_exchange, real_settle = tool.exchange, tool.settle

            def exchange(first, second):
                if Path(second) == tool.ROOT / 'MEMORY.md' and not held:
                    held.append(open(second, 'a'))
                return real_exchange(first, second)

            def settle(journal):
                outcome = real_settle(journal)
                if held and not held[0].closed:
                    held[0].write(line)
                    held[0].flush()
                    held[0].close()
                return outcome
            tool.exchange, tool.settle = exchange, settle

        result, out = self.run_inside('tidy', patch=patch)
        self.assertIsInstance(result, str, out)
        self.assertIn('MEMORY.md.tidy-displaced', result)
        self.assertEqual((self.memory / 'MEMORY.md.tidy-displaced').read_text(), SCATTERED['MEMORY.md'] + line)
        self.assertEqual((self.memory / 'MEMORY.md').read_text(), TIDIED['MEMORY.md'])
        self.assertTrue((self.memory / '.tidy-journal.json').exists())

    def test_a_program_holding_a_displaced_copy_keeps_it(self):
        # Ordering: every file is repaired; then a program opens the displaced copy of MEMORY.md for writing (through
        # another name for the same file, so only its inode gives it away). At the end tidy may not delete that copy.
        def patch(tool):
            real_settle = tool.settle

            def settle(journal):
                name = journal['exchange']['file']
                outcome = real_settle(journal)
                if name == 'projects/demo/decision.md':
                    os.link(tool.ROOT / 'MEMORY.md.tidy-displaced', self.home / 'held-copy')
                    self.fake_process(4949, 'editor', [(self.home / 'held-copy', os.O_WRONLY | os.O_APPEND)])
                return outcome
            tool.settle = settle

        result, out = self.run_inside('tidy', patch=patch)
        self.assertIsInstance(result, str, out)
        self.assertIn('pid 4949 (editor)', result)
        self.assertIn('MEMORY.md.tidy-displaced', result)
        self.assertEqual((self.memory / 'MEMORY.md.tidy-displaced').read_text(), SCATTERED['MEMORY.md'])
        self.assertTrue((self.memory / '.tidy-journal.json').exists())
        shutil.rmtree(self.proc / '4949')
        (self.home / 'held-copy').unlink()
        self.run_tool('tidy')
        self.assertEqual(self.tree(), {name: text.encode() for name, text in TIDIED.items()})
        self.assertEqual(self.leftovers(), [])

    def test_an_interruption_while_staging_leaves_the_index_in_place(self):
        # Ordering: the swap is journalled; tidy starts writing its fix for MEMORY.md and dies halfway. The retry must
        # never put the half-written file at MEMORY.md.
        def patch(tool):
            def create(path, data, mode):
                if 'MEMORY.md' in Path(path).name and 'tidy' in Path(path).name and Path(path).parent == tool.ROOT:
                    half = data[:len(data) // 2]
                    with open(path, 'xb' if isinstance(half, bytes) else 'x') as file:
                        file.write(half)
                    raise RuntimeError('power cut while staging')
                return real(path, data, mode)
            real = tool.create
            tool.create = create

        result, _ = self.run_inside('tidy', patch=patch)
        self.assertIsInstance(result, RuntimeError)
        self.assertEqual((self.memory / 'MEMORY.md').read_text(), SCATTERED['MEMORY.md'])
        self.run_tool('tidy', ok=None)
        self.assertEqual((self.memory / 'MEMORY.md').read_text(), TIDIED['MEMORY.md'])
        self.assertEqual(self.leftovers(), [])

    def test_an_interruption_after_staging_but_before_ready_leaves_the_index_in_place(self):
        def patch(tool):
            real = tool.move_note

            def move_note(source, target):
                real(source, target)
                if Path(target).name == 'MEMORY.md.tidy-displaced':
                    raise RuntimeError('power cut after the fix was published')
            tool.move_note = move_note

        result, _ = self.run_inside('tidy', patch=patch)
        self.assertIsInstance(result, RuntimeError)
        self.assertEqual((self.memory / 'MEMORY.md').read_text(), SCATTERED['MEMORY.md'])
        self.run_tool('tidy')
        self.assertEqual((self.memory / 'MEMORY.md').read_text(), TIDIED['MEMORY.md'])
        self.assertEqual(self.leftovers(), [])

    def test_two_saves_at_both_names_are_reported_and_never_swapped(self):
        # A swap is journalled; MEMORY.md holds one save, MEMORY.md.tidy-displaced another, neither tidy's fix nor what
        # it read. Each retry reports the conflict and leaves both exactly as they are; nothing is swapped back and forth.
        first, second = SCATTERED['MEMORY.md'] + 'first save\n', SCATTERED['MEMORY.md'] + 'second save\n'
        (self.memory / 'MEMORY.md').write_text(first)
        (self.memory / 'MEMORY.md.tidy-displaced').write_text(second)
        sha = lambda text: hashlib.sha256(text.encode()).hexdigest()  # noqa: E731
        (self.memory / '.tidy-journal.json').write_text(json.dumps({'version': 4, 'moves': [], 'exchange': {
            'file': 'MEMORY.md', 'aside': 'MEMORY.md.tidy-displaced', 'staging': '.MEMORY.md.tidy-staging',
            'read': sha(SCATTERED['MEMORY.md']), 'text': sha('tidy fix'), 'state': 'ready'}}))
        for attempt in (1, 2):
            result = self.run_tool('tidy', ok=False)
            self.assertIn('MEMORY.md.tidy-displaced', result.stderr, attempt)
            self.assertEqual((self.memory / 'MEMORY.md').read_text(), first, attempt)
            self.assertEqual((self.memory / 'MEMORY.md.tidy-displaced').read_text(), second, attempt)

    def unreadable(self, name):
        """Reading the file called name in the memory fails with EIO (as a failing disk would), every other read works."""
        target, original = self.memory / name, Path.read_bytes

        def read_bytes(path):
            if Path(path) == target:
                raise OSError(errno.EIO, os.strerror(errno.EIO), str(path))
            return original(path)
        return mock.patch.object(Path, 'read_bytes', read_bytes)

    def inodes(self, *names):
        return [os.lstat(self.memory / name).st_ino for name in names]

    def test_a_read_error_while_settling_a_swap_changes_neither_name(self):
        # Ordering: the swap of MEMORY.md happens and the run dies before settling it. On the retry one of the two names
        # cannot be read. A failed read is not a save: nothing is swapped or released, the journal stays, tidy says
        # which file and why, and once the file can be read again the retry finishes.
        for side in ('MEMORY.md.tidy-displaced', 'MEMORY.md'):
            with self.subTest(unreadable=side):
                shutil.rmtree(self.memory)
                self.memory.mkdir()
                self.scatter()

                def patch(tool):
                    real = tool.exchange

                    def exchange(first, second):
                        swapped = real(first, second)
                        if Path(second) == tool.ROOT / 'MEMORY.md':
                            raise RuntimeError('power cut right after the swap')
                        return swapped
                    tool.exchange = exchange

                result, _ = self.run_inside('tidy', patch=patch)
                self.assertIsInstance(result, RuntimeError)
                names = ('MEMORY.md', 'MEMORY.md.tidy-displaced')
                before = self.inodes(*names)
                with self.unreadable(side):
                    result, out = self.run_inside('tidy')
                self.assertIsInstance(result, str, out)
                self.assertIn(side, result)
                self.assertIn(os.strerror(errno.EIO), result)
                self.assertEqual(self.inodes(*names), before)
                self.assertTrue((self.memory / '.tidy-journal.json').exists())
                self.run_tool('tidy')
                self.assertEqual(self.tree(), {name: text.encode() for name, text in TIDIED.items()})
                self.assertEqual(self.leftovers(), [])

    def settled_then_cut(self):
        """Run tidy until the swap of MEMORY.md is settled (its copy journalled for release), then cut it off."""
        def patch(tool):
            real = tool.settle

            def settle(journal):
                outcome = real(journal)
                if (tool.ROOT / 'MEMORY.md.tidy-displaced').exists():
                    raise RuntimeError('power cut after settling')
                return outcome
            tool.settle = settle

        result, _ = self.run_inside('tidy', patch=patch)
        self.assertIsInstance(result, RuntimeError)

    def test_a_read_error_while_releasing_a_copy_releases_nothing(self):
        # Ordering: the swap of MEMORY.md is settled and the run dies. On the retry one side cannot be read: the copy, or
        # the live MEMORY.md it belongs to (then the copy may be the only readable text). Nothing is deleted, both names
        # keep their inodes, the journal stays, and once the file reads again the retry finishes.
        for side in ('MEMORY.md.tidy-displaced', 'MEMORY.md'):
            with self.subTest(unreadable=side):
                shutil.rmtree(self.memory)
                self.memory.mkdir()
                self.scatter()
                self.settled_then_cut()
                before = self.inodes('MEMORY.md', 'MEMORY.md.tidy-displaced')
                with self.unreadable(side):
                    result, out = self.run_inside('tidy')
                self.assertIsInstance(result, str, out)
                self.assertIn(side, result)
                self.assertIn(os.strerror(errno.EIO), result)
                self.assertEqual(self.inodes('MEMORY.md', 'MEMORY.md.tidy-displaced'), before)
                self.assertTrue((self.memory / '.tidy-journal.json').exists())
                if side == 'MEMORY.md':   # the copy may be the only readable text: keep it, repair the live file
                    self.assertIn('Keep ~/ai-memory/MEMORY.md.tidy-displaced', result)
                    self.assertIn('restore or repair MEMORY.md', result)
                    self.assertNotIn('remove the copy', result)
                self.run_tool('tidy')
                self.assertEqual(self.tree(), {name: text.encode() for name, text in TIDIED.items()})
                self.assertEqual(self.leftovers(), [])

    def test_a_live_file_turned_symlink_to_its_copy_keeps_the_copy(self):
        # Ordering: the swap of MEMORY.md is settled and the run dies. To read the index meanwhile, the person makes
        # MEMORY.md a symlink to MEMORY.md.tidy-displaced. The retry must not read through the link and delete the copy
        # it leads to: the copy stays, the index still opens, the journal stays, and the advice is to repair the index.
        self.settled_then_cut()
        index, aside = self.memory / 'MEMORY.md', self.memory / 'MEMORY.md.tidy-displaced'
        index.unlink()
        index.symlink_to('MEMORY.md.tidy-displaced')
        result = self.run_tool('tidy', ok=False)
        self.assertEqual(aside.read_text(), SCATTERED['MEMORY.md'])
        self.assertTrue(index.is_symlink())
        self.assertEqual(index.read_text(), SCATTERED['MEMORY.md'])
        self.assertTrue((self.memory / '.tidy-journal.json').exists())
        self.assertIn('MEMORY.md is no longer a plain file', result.stderr)
        self.assertIn('Keep ~/ai-memory/MEMORY.md.tidy-displaced', result.stderr)
        self.assertNotIn('remove the copy', result.stderr)

    def test_a_read_error_during_link_repair_stops_before_any_cleanup(self):
        # Ordering: MEMORY.md is repaired (its copy journalled); reading the next note to repair, drafts/idea.md, fails.
        # The stop reaches the caller before any copy is released: MEMORY.md's copy and the journal stay until the
        # retry, which finishes once the note reads again.
        failing, original = set(), Path.read_bytes

        def read_bytes(path):
            if Path(path) in failing:
                raise OSError(errno.EIO, os.strerror(errno.EIO), str(path))
            return original(path)

        def patch(tool):
            real = tool.repair

            def repair(path, read, text, journal):
                outcome = real(path, read, text, journal)
                if Path(path) == tool.ROOT / 'MEMORY.md':
                    failing.add(tool.ROOT / 'drafts/idea.md')
                return outcome
            tool.repair = repair

        with mock.patch.object(Path, 'read_bytes', read_bytes):
            result, out = self.run_inside('tidy', patch=patch)
        self.assertIsInstance(result, str, out)
        self.assertIn('drafts/idea.md', result)
        self.assertIn(os.strerror(errno.EIO), result)
        self.assertEqual((self.memory / 'MEMORY.md.tidy-displaced').read_text(), SCATTERED['MEMORY.md'])
        self.assertEqual((self.memory / 'MEMORY.md').read_text(), TIDIED['MEMORY.md'])
        self.assertTrue((self.memory / '.tidy-journal.json').exists())
        self.run_tool('tidy')
        self.assertEqual(self.tree(), {name: text.encode() for name, text in TIDIED.items()})
        self.assertEqual(self.leftovers(), [])

    def test_a_writer_that_lets_go_during_release_keeps_its_bytes(self):
        # Ordering: on the retry, a program already holds the copy MEMORY.md.tidy-displaced open for writing (through
        # another name, so only its inode gives it away). While release reads the copy, the program writes, flushes and
        # closes. Whatever release looked at first, the changed bytes must survive under the copy's name.
        self.settled_then_cut()
        aside = self.memory / 'MEMORY.md.tidy-displaced'
        os.link(aside, self.home / 'held-copy')
        self.fake_process(5050, 'editor', [(self.home / 'held-copy', os.O_WRONLY | os.O_APPEND)])
        late = '- [Late](global/late.md) — flushed during release\n'

        def patch(tool):
            real, done = tool.look, []

            def look(path):
                result = real(path)
                if Path(path) == aside and not done:   # the program writes, flushes and closes right now
                    done.append(True)
                    with open(self.home / 'held-copy', 'a') as file:
                        file.write(late)
                    shutil.rmtree(self.proc / '5050')
                return result
            tool.look = look

        result, out = self.run_inside('tidy', patch=patch)
        self.assertIsInstance(result, str, out)
        self.assertIn('MEMORY.md.tidy-displaced', result)
        self.assertEqual(aside.read_text(), SCATTERED['MEMORY.md'] + late)
        self.assertTrue((self.memory / '.tidy-journal.json').exists())

    def test_every_change_the_journal_relies_on_reaches_the_disk_before_the_next_journal_write(self):
        # The order a power cut would test: the journal is synced; a move, a swap, a published fix or a removed copy is
        # followed by a sync of the folders it touched before the journal says the next thing.
        events = []

        def patch(tool):
            def logged(name, function, folders):
                def wrapper(*args):
                    events.append((name, folders(*args)))   # before the call: its own syncs happen inside it
                    return function(*args)
                return wrapper
            real_sync, real_save = tool.sync_folder, tool.save_journal
            tool.sync_folder = lambda folder: (events.append(('sync', {Path(folder)})), real_sync(folder))[1]
            tool.save_journal = lambda journal: (events.append(('journal', set())), real_save(journal))[1]
            tool.move_note = logged('move', tool.move_note, lambda source, target: {Path(source).parent,
                                                                                     Path(target).parent})
            tool.exchange = logged('swap', tool.exchange, lambda first, second: {Path(second).parent})

        result, out = self.run_inside('tidy', patch=patch)
        self.assertIn(result, (0, None), out)
        pending = set()
        for kind, folders in events:
            if kind in ('move', 'swap'):
                pending |= folders
            elif kind == 'sync':
                pending -= folders
            elif kind == 'journal':
                self.assertEqual(pending, set(), f'the journal was written before {pending} reached the disk')
        self.assertIn(('move', {self.memory, self.memory / 'global'}), events)

    def test_a_journal_write_reaches_the_disk_before_it_replaces_the_old_one(self):
        # write(): the new text is synced in its temporary file, then renamed over the old one, then the folder is
        # synced; a power cut leaves the old journal or the new one, never an empty one.
        steps = []
        real_fsync, real_replace = os.fsync, os.replace

        def patch(tool):
            def sync_folder(folder):
                steps.append('sync folder')
            tool.sync_folder = sync_folder

        with mock.patch.object(os, 'fsync', lambda fd: (steps.append('fsync file'), real_fsync(fd))[1]), \
                mock.patch.object(os, 'replace', lambda a, b: (steps.append('rename'), real_replace(a, b))[1]):
            def journal_only(tool):
                patch(tool)
                tool.write(tool.JOURNAL, '{}\n')   # then a harmless status runs, which writes nothing
            self.run_inside('status', patch=journal_only)
        self.assertEqual(steps, ['fsync file', 'rename', 'sync folder'])

    def test_a_save_that_only_changes_line_endings_is_kept_byte_for_byte(self):
        # Ordering: tidy reads MEMORY.md; a save rewrites it with CRLF line endings and nothing else; tidy swaps. Read
        # as text the two look the same; as bytes they are not, so the save goes back in place, byte for byte.
        crlf = SCATTERED['MEMORY.md'].replace('\n', '\r\n').encode()

        def patch(tool):
            real, done = tool.exchange, []

            def exchange(first, second):
                if Path(second) == tool.ROOT / 'MEMORY.md' and not done:
                    done.append(True)
                    (tool.ROOT / '.editor-save').write_bytes(crlf)
                    os.replace(tool.ROOT / '.editor-save', second)
                return real(first, second)
            tool.exchange = exchange

        result, out = self.run_inside('tidy', patch=patch)
        self.assertIsInstance(result, str, out)
        self.assertEqual((self.memory / 'MEMORY.md').read_bytes(), crlf)
        self.run_tool('tidy')
        self.assertEqual((self.memory / 'MEMORY.md').read_bytes(), TIDIED['MEMORY.md'].replace('\n', '\r\n').encode())
        self.assertEqual(self.leftovers(), [])


class Writers(Base):
    """Tidy changes nothing while a program has a file in the memory open for writing, or while it cannot tell."""

    def setUp(self):
        super().setUp()
        (self.memory / 'user-profile.md').unlink()
        self.scatter()
        self.before = self.tree()

    def assertRefused(self, result, *named):
        self.assertNotEqual(result.returncode, 0, result.stdout)
        for text in named:
            self.assertIn(text, result.stderr)
        self.assertIn('Close editors and agent sessions', result.stderr)
        self.assertEqual(self.tree(), self.before)
        self.assertFalse((self.memory / 'global').exists())

    def test_a_program_writing_a_note_stops_tidy_before_anything_changes(self):
        self.fake_process(4242, 'editor', [(self.memory / 'MEMORY.md', os.O_WRONLY)])
        self.assertRefused(self.run_tool('tidy', ok=False), 'pid 4242 (editor)', 'MEMORY.md')
        self.fake_process(4343, 'editor', [(self.memory / 'machine.md', os.O_RDWR)])
        self.assertRefused(self.run_tool('tidy', ok=False), 'pid 4343 (editor)')

    def test_a_program_reading_or_writing_elsewhere_does_not(self):
        (self.home / 'elsewhere.md').write_text('elsewhere\n')
        (self.memory / '.git').mkdir()
        (self.memory / '.git/index').write_text('not really an index\n')
        self.fake_process(4242, 'viewer', [(self.memory / 'MEMORY.md', os.O_RDONLY)])
        self.fake_process(4343, 'editor', [(self.home / 'elsewhere.md', os.O_WRONLY)])
        self.fake_process(4444, 'git', [(self.memory / '.git' / 'index', os.O_WRONLY)])
        self.run_tool('tidy')
        self.assertEqual(self.tree(), {name: text.encode() for name, text in TIDIED.items()})   # tree() skips .git

    def test_a_descriptor_closed_while_tidy_reads_the_list_is_closed(self):
        # A busy program closes a descriptor between the listing and the read: its entry is gone from /proc, both
        # names. That is a closed file, not "cannot tell" (on a desktop this happened in about one scan in five).
        folder = self.fake_process(4949, 'gnome-shell', [(self.home / 'elsewhere', os.O_RDONLY)])
        (self.home / 'elsewhere').write_text('x\n')

        real = os.readlink

        def readlink(path, *args, **kwargs):
            if Path(path) == folder / 'fd' / '3' and (folder / 'fd' / '3').is_symlink():
                (folder / 'fd' / '3').unlink()           # closed right now
                (folder / 'fdinfo' / '3').unlink()
            return real(path, *args, **kwargs)

        with mock.patch.object(os, 'readlink', readlink):
            result, out = self.run_inside('tidy')
        self.assertIn(result, (0, None), out)
        self.assertEqual(self.tree(), {name: text.encode() for name, text in TIDIED.items()})

    def test_a_leader_that_exits_after_the_listing_is_not_a_close(self):
        # Ordering: tidy lists fd/ (one descriptor); the leader then exits while a worker thread lives on: the leader's
        # entries vanish and its stat says Z with two threads. The vanished names are not a close: cannot tell.
        folder = self.fake_process(4951, 'codex', [(self.home / 'elsewhere', os.O_RDONLY)])
        (self.home / 'elsewhere').write_text('x\n')
        real = os.readlink

        def readlink(path, *args, **kwargs):
            if Path(path) == folder / 'fd' / '3' and (folder / 'fd' / '3').is_symlink():
                (folder / 'fd' / '3').unlink()
                (folder / 'fdinfo' / '3').unlink()
                (folder / 'stat').write_bytes(b'4951 (codex) Z 1 4951 4951 0 -1 4194560 0 0 0 0 0 0 0 0 20 0 2 0\n')
            return real(path, *args, **kwargs)

        with mock.patch.object(os, 'readlink', readlink):
            result, out = self.run_inside('tidy')
        self.assertIsInstance(result, str, out)
        self.assertIn('pid 4951 (codex)', result)
        self.assertIn('cannot see', result)
        self.assertEqual(self.tree(), self.before)

    def test_a_vanished_descriptor_that_cannot_be_looked_up_is_not_a_close(self):
        # The descriptor's link reads as gone, but looking up its name is refused: an error is not an absent name.
        folder = self.fake_process(4952, 'editor', [(self.home / 'elsewhere', os.O_RDONLY)])
        (self.home / 'elsewhere').write_text('x\n')
        real_readlink, real_lstat = os.readlink, os.lstat

        def readlink(path, *args, **kwargs):
            if Path(path) == folder / 'fd' / '3':
                raise FileNotFoundError(errno.ENOENT, os.strerror(errno.ENOENT), str(path))
            return real_readlink(path, *args, **kwargs)

        def lstat(path, *args, **kwargs):
            if Path(path) in (folder / 'fd' / '3', folder / 'fdinfo' / '3'):
                raise PermissionError(errno.EACCES, os.strerror(errno.EACCES), str(path))
            return real_lstat(path, *args, **kwargs)

        with mock.patch.object(os, 'readlink', readlink), mock.patch.object(os, 'lstat', lstat):
            result, out = self.run_inside('tidy')
        self.assertIsInstance(result, str, out)
        self.assertIn('pid 4952 (editor)', result)
        self.assertEqual(self.tree(), self.before)

    def test_an_unreadable_descriptor_means_cannot_tell(self):
        # A descriptor that is listed but whose details cannot be read is not taken for a closed one.
        folder = self.fake_process(4848, 'editor', [(self.memory / 'MEMORY.md', os.O_RDONLY)])
        (folder / 'fdinfo' / '3').unlink()
        self.assertRefused(self.run_tool('tidy', ok=False), 'pid 4848 (editor)', 'cannot see')

    def test_a_program_whose_files_cannot_be_seen_stops_tidy(self):
        self.fake_process(4545, 'codex', hidden=True)
        self.assertRefused(self.run_tool('tidy', ok=False), 'pid 4545 (codex)', 'cannot see')

    def test_known_helpers_that_hide_their_files_do_not(self):
        self.fake_process(4646, 'ssh-agent', hidden=True)
        self.run_tool('tidy')
        self.assertEqual(self.tree(), {name: text.encode() for name, text in TIDIED.items()})

    def test_a_single_threaded_zombie_whose_files_cannot_be_listed_does_not_stop_tidy(self):
        # A zombie (Z) or dead (X) process with one thread holds no files, though /proc will not list its descriptors.
        # The state and the thread count come from one read of stat, after the last ')': a command may hold spaces
        # and parentheses, even a fake state of its own.
        self.fake_process(6001, 'codex', hidden=True, state='Z')
        self.fake_process(6002, 'x) R (y', hidden=True, state='Z')
        self.fake_process(6003, 'worker', hidden=True, state='X')
        self.run_tool('tidy')
        self.assertEqual(self.tree(), {name: text.encode() for name, text in TIDIED.items()})

    def test_a_zombie_leader_with_a_live_thread_stops_tidy(self):
        # The main thread is a zombie, but a worker thread still runs and may hold a note open.
        self.fake_process(6011, 'codex', hidden=True, state='Z', threads=2)
        self.assertRefused(self.run_tool('tidy', ok=False), 'pid 6011 (codex)', 'cannot see')

    def manager(self, pid, stores='0\n\n0\n'):
        """The stand-in systemctl says pid is the main pid of user@<uid>.service and gives these descriptor stores."""
        (self.systemctl / 'main-pid').write_text(f'{pid}\n')
        (self.systemctl / 'stores').write_text(stores)

    def test_the_service_manager_without_the_flag_stops_tidy_and_says_how(self):
        # systemd can keep a service's descriptor (stdout, a store) across a restart, so tidy cannot establish that the
        # manager is quiet: without --trust-service-manager it is "cannot tell" like any process it cannot see, and
        # systemctl is not even asked. The refusal names the flag and what the person then asserts.
        self.fake_process(6100, 'systemd', hidden=True, argv=[b'/usr/lib/systemd/systemd', b'--user'])
        self.manager(6100)
        for args in (['tidy'], ['tidy', '--dry-run']):
            with self.subTest(args=args):
                result = self.run_tool(*args, ok=None)
                said = result.stdout + result.stderr
                self.assertIn('pid 6100 (systemd)', said)
                self.assertIn('--trust-service-manager', said)
                self.assertIn('no service writes to ~/ai-memory', said)
                self.assertIn('verified backup', said)
                self.assertEqual(self.tree(), self.before)
        self.assertNotEqual(self.run_tool('tidy', ok=None).returncode, 0)
        self.assertFalse((self.systemctl / 'calls').exists(), 'systemctl was asked without the flag')

    def test_the_verified_service_manager_with_empty_stores_does_not_stop_tidy_with_the_flag(self):
        # With the flag, passed over only when systemctl confirms this is the user's manager (MainPID of
        # user@<uid>.service) and every descriptor store is empty; tidy names the precondition the person asserts.
        self.fake_process(6101, 'systemd', hidden=True, argv=[b'/usr/lib/systemd/systemd', b'--user'])
        self.manager(6101)
        plan = self.run_tool('tidy', '--dry-run', '--trust-service-manager').stdout
        out = self.run_tool('tidy', '--trust-service-manager').stdout
        for said in (plan, out):
            precondition = [line for line in said.splitlines() if '--trust-service-manager' in line]
            self.assertEqual(len(precondition), 1, said)
            self.assertIn('no service writes to ~/ai-memory', precondition[0])
            self.assertIn('verified backup', precondition[0])
        self.assertEqual(self.tree(), {name: text.encode() for name, text in TIDIED.items()})
        calls = (self.systemctl / 'calls').read_text().splitlines()
        self.assertIn(f'show user@{os.getuid()}.service --property=MainPID --value', calls)
        self.assertIn('--user show * --all --property=NFileDescriptorStore --value', calls)

    def test_the_service_manager_holding_a_descriptor_store_stops_tidy(self):
        self.fake_process(6102, 'systemd', hidden=True, argv=[b'/usr/lib/systemd/systemd', b'--user'])
        self.manager(6102, stores='0\n\n1\n0\n')
        self.assertRefused(self.run_tool('tidy', '--trust-service-manager', ok=False), 'pid 6102 (systemd',
                           'descriptor store')

    def test_a_systemd_that_is_not_the_verified_manager_stops_tidy(self):
        # Even with the flag, whatever its command line says (the exact manager's, one from another folder, an empty
        # extra argument).
        for number, argv in enumerate([[b'/usr/lib/systemd/systemd', b'--user'], [b'/tmp/x/systemd', b'--user'],
                                       [b'/usr/lib/systemd/systemd', b'--user', b'']], 6111):
            with self.subTest(argv=argv):
                folder = self.fake_process(number, 'systemd', hidden=True, argv=argv)
                self.manager(999)
                self.assertRefused(self.run_tool('tidy', '--trust-service-manager', ok=False), f'pid {number} (systemd')
                (folder / 'fd').chmod(0o755)
                shutil.rmtree(folder)

    def test_an_empty_descriptor_list_is_checked_for_a_live_thread(self):
        # Linux may list no descriptors for a zombie leader whose worker thread still holds files open. An empty
        # list is accepted only after stat: Z or X with more than one thread cannot be told.
        folder = self.fake_process(6151, 'codex', state='Z', threads=2)
        self.assertRefused(self.run_tool('tidy', ok=False), 'pid 6151 (codex)', 'cannot see')
        shutil.rmtree(folder)
        self.fake_process(6152, 'codex', state='Z', threads=1)
        self.fake_process(6153, 'daemon', state='S', threads=3)
        self.run_tool('tidy')
        self.assertEqual(self.tree(), {name: text.encode() for name, text in TIDIED.items()})

    def test_systemctl_that_cannot_answer_means_cannot_tell(self):
        cases = {'fails': ('fail', None), 'no number for the pid': (None, ('abc\n', '0\n')),
                 'a store that is not a number': (None, ('6121\n', '0\nzero\n')), 'no store at all': (None, ('6121\n', '\n\n'))}
        self.fake_process(6121, 'systemd', hidden=True, argv=[b'/usr/lib/systemd/systemd', b'--user'])
        for case, (flag, answers) in cases.items():
            with self.subTest(case):
                for leftover in ('fail', 'slow'):
                    (self.systemctl / leftover).unlink(missing_ok=True)
                if flag:
                    (self.systemctl / flag).write_text('')
                    self.manager(6121)
                else:
                    (self.systemctl / 'main-pid').write_text(answers[0])
                    (self.systemctl / 'stores').write_text(answers[1])
                self.assertRefused(self.run_tool('tidy', '--trust-service-manager', ok=False), 'pid 6121 (systemd')

    def test_systemctl_that_hangs_means_cannot_tell(self):
        # It is given up on after the limit, and everything it started is ended with it (the runner fails a suite
        # that leaves a process behind; the stand-in's hang is a child of its shell).
        self.fake_process(6131, 'systemd', hidden=True, argv=[b'/usr/lib/systemd/systemd', b'--user'])
        self.manager(6131)
        (self.systemctl / 'slow').write_text('')

        def patch(tool):
            tool.SYSTEMCTL_TIMEOUT = 0.5   # the real limit is 5 seconds

        result, out = self.run_inside('tidy', '--trust-service-manager', patch=patch)
        self.assertIsInstance(result, str, out)
        self.assertIn('pid 6131 (systemd', result)
        self.assertEqual(self.tree(), self.before)
        sleeper = int((self.systemctl / 'sleep-pid').read_text())
        deadline = time.monotonic() + 5
        while Path(f'/proc/{sleeper}').exists() and time.monotonic() < deadline:   # reaped by init, at its pace
            time.sleep(0.05)
        self.assertFalse(Path(f'/proc/{sleeper}').exists(), 'the hanging systemctl left a process behind')

    def test_a_process_name_that_is_not_utf8_is_shown_not_fatal(self):
        # The name is decoded with replacement, for the message only; the state is read from the raw bytes.
        folder = self.fake_process(6141, b'ed\xffit', hidden=True)
        self.assertRefused(self.run_tool('tidy', ok=False), 'pid 6141 (ed�it)')
        (folder / 'fd').chmod(0o755)
        shutil.rmtree(folder)
        self.fake_process(6142, b'\xff\xfe', hidden=True, state='Z')
        self.run_tool('tidy')
        self.assertEqual(self.tree(), {name: text.encode() for name, text in TIDIED.items()})

    def test_other_processes_whose_files_cannot_be_seen_still_stop_tidy(self):
        cases = {
            'systemd without --user': ('systemd', [b'/usr/lib/systemd/systemd']),
            'systemd --system': ('systemd', [b'/usr/lib/systemd/systemd', b'--system']),
            'systemd --user with more': ('systemd', [b'/usr/lib/systemd/systemd', b'--user', b'--unit=x']),
            'a program called like it': ('fake-systemd', [b'/tmp/fake-systemd', b'--user']),
            'a running agent': ('codex', None),
        }
        for number, (case, (command, argv)) in enumerate(cases.items(), 6201):
            with self.subTest(case):
                folder = self.fake_process(number, command, hidden=True, argv=argv)
                self.assertRefused(self.run_tool('tidy', ok=False), f'pid {number} ({command})', 'cannot see')
                (folder / 'fd').chmod(0o755)
                shutil.rmtree(folder)

    def test_an_unreadable_stat_file_means_cannot_tell(self):
        # Without its state, a process whose files cannot be listed is not taken for a zombie.
        self.fake_process(6301, 'codex', hidden=True, state='Z', stat_unreadable=True)
        self.assertRefused(self.run_tool('tidy', ok=False), 'pid 6301 (codex)', 'cannot see')

    def test_an_unreadable_process_table_means_cannot_tell(self):
        self.env['AI_MEMORY_PROC'] = str(self.home / 'no-such-proc')
        self.assertRefused(self.run_tool('tidy', ok=False), 'cannot tell')

    def test_the_dry_run_names_what_would_stop_tidy(self):
        self.fake_process(4242, 'editor', [(self.memory / 'MEMORY.md', os.O_WRONLY)])
        out = self.run_tool('tidy', '--dry-run').stdout
        self.assertIn('pid 4242 (editor)', out)
        self.assertEqual(self.tree(), self.before)

    def test_a_writer_that_appears_before_a_rewrite_stops_it(self):
        # Ordering: the check before the moves passes; the notes move; the editor opens MEMORY.md for writing; the
        # check right before the rewrite finds it. MEMORY.md is not touched, the journal stays, the retry finishes.
        def patch(tool):
            original, done = tool.relink, []

            def relink(text, old_folder, new_folder, relocated):
                if '## Index' in text and (tool.GLOBAL / 'user-profile.md').exists() and not done:
                    done.append(True)
                    self.fake_process(4747, 'editor', [(self.memory / 'MEMORY.md', os.O_WRONLY)])
                return original(text, old_folder, new_folder, relocated)
            tool.relink = relink

        result, out = self.run_inside('tidy', patch=patch)
        self.assertIsInstance(result, str, out)
        self.assertIn('pid 4747 (editor)', result)
        self.assertEqual((self.memory / 'MEMORY.md').read_text(), SCATTERED['MEMORY.md'])
        self.assertTrue((self.memory / '.tidy-journal.json').exists())
        shutil.rmtree(self.proc / '4747')
        self.run_tool('tidy')
        self.assertEqual(self.tree(), {name: text.encode() for name, text in TIDIED.items()})

    def test_a_real_process_holding_a_note_open_for_writing(self):
        # The real /proc, a real program: a child process keeps MEMORY.md open for appending while tidy runs.
        child = subprocess.Popen([sys.executable, '-c', 'import sys; f = open(sys.argv[1], "a"); print("open", flush=True); '
                                  'sys.stdin.read()', str(self.memory / 'MEMORY.md')],
                                 stdin=subprocess.PIPE, stdout=subprocess.PIPE, text=True)
        self.addCleanup(child.wait, 10)
        self.addCleanup(child.stdin.close)
        self.assertEqual(child.stdout.readline().strip(), 'open')
        env = dict(self.env)
        del env['AI_MEMORY_PROC']
        result = subprocess.run([str(SCRIPT), 'tidy'], cwd=self.home, env=env, capture_output=True, text=True)
        self.assertNotEqual(result.returncode, 0, result.stdout)
        self.assertIn(f'pid {child.pid} (', result.stderr)
        self.assertEqual(self.tree(), self.before)


class Link(Base):
    def test_plain_folder(self):
        folder = self.folder('Desktop', 'ClientResearch')
        out = self.run_tool('link', cwd=folder).stdout
        self.assertIn('Project memory: ~/ai-memory/projects/client-research', out)
        self.assertEqual((folder / '.ai-memory').read_text(), '~/ai-memory/projects/client-research\n')
        self.assertEqual(json.loads((folder / '.claude/settings.local.json').read_text()),
                         {'autoMemoryDirectory': '~/ai-memory/projects/client-research'})
        self.assertEqual((self.memory / 'projects/client-research/MEMORY.md').read_text(), '')
        ignore = (self.home / '.config/git/ignore').read_text().splitlines()
        self.assertIn('.ai-memory', ignore)
        self.assertIn('**/.claude/settings.local.json', ignore)
        # The global index keeps its rules and Index, and gains a Projects section at the end.
        text = self.index()
        self.assertTrue(text.startswith(GLOBAL_INDEX.rstrip('\n')))
        self.assertTrue(text.endswith('## Projects\nPrivate memory for one folder each, in `projects/<name>/`. '
                                      '`ai-memory status` checks the links.\n'
                                      '- [client-research](projects/client-research/MEMORY.md) — `~/Desktop/ClientResearch`\n'))

    def test_second_run_changes_nothing(self):
        folder = self.folder('proj')
        self.run_tool('link', '--about', 'a test project', cwd=folder)
        before = {p: p.read_bytes() for p in self.home.rglob('*') if p.is_file()}
        out = self.run_tool('link', cwd=folder).stdout
        after = {p: p.read_bytes() for p in self.home.rglob('*') if p.is_file()}
        self.assertEqual(before, after)
        self.assertNotIn('listed under', out)
        self.assertNotIn('autoMemoryDirectory', out)

    def test_moves_claude_notes_in(self):
        folder = self.folder('Desktop', 'website-refresh')
        old = self.claude_memory(folder)
        old.mkdir(parents=True)
        (old / 'MEMORY.md').write_text('- [A](a.md) — first\n- [B](b.md) — second\n')
        (old / 'a.md').write_text('note a\n')
        (old / 'b.md').write_text('note b\n')
        out = self.run_tool('link', cwd=folder).stdout
        self.assertIn('moved in 2 notes', out)
        target = self.memory / 'projects/website-refresh'
        self.assertEqual((target / 'a.md').read_text(), 'note a\n')
        self.assertEqual((target / 'MEMORY.md').read_text(), '- [A](a.md) — first\n- [B](b.md) — second\n')
        self.assertFalse(old.exists())
        self.assertTrue(old.parent.exists())  # Claude's session history next to it is untouched.

    def test_conflicting_note_stops_before_moving(self):
        folder = self.folder('p')
        old = self.claude_memory(folder)
        old.mkdir(parents=True)
        (old / 'a.md').write_text('claude version\n')
        (old / 'b.md').write_text('b\n')
        target = self.memory / 'projects/p'
        target.mkdir(parents=True)
        (target / 'a.md').write_text('different\n')
        err = self.run_tool('link', cwd=folder, ok=False).stderr
        self.assertIn('differs', err)
        self.assertTrue((old / 'a.md').exists() and (old / 'b.md').exists())
        self.assertFalse((target / 'b.md').exists())
        self.assertFalse((folder / '.ai-memory').exists())

    def test_identical_note_is_merged(self):
        folder = self.folder('p')
        old = self.claude_memory(folder)
        old.mkdir(parents=True)
        (old / 'a.md').write_text('same\n')
        (old / 'MEMORY.md').write_text('- [A](a.md) — a\n')
        target = self.memory / 'projects/p'
        target.mkdir(parents=True)
        (target / 'a.md').write_text('same\n')
        (target / 'MEMORY.md').write_text('- [A](a.md) — a\n- [C](c.md) — c\n')
        self.run_tool('link', cwd=folder)
        self.assertEqual((target / 'MEMORY.md').read_text(), '- [A](a.md) — a\n- [C](c.md) — c\n')
        self.assertFalse(old.exists())

    def test_existing_settings_are_kept(self):
        folder = self.folder('p')
        (folder / '.claude').mkdir()
        (folder / '.claude/settings.local.json').write_text('{"permissions": {"allow": ["Bash(ls)"]}}')
        out = self.run_tool('link', cwd=folder).stdout
        self.assertIn('autoMemoryDirectory', out)
        self.assertEqual(json.loads((folder / '.claude/settings.local.json').read_text()),
                         {'permissions': {'allow': ['Bash(ls)']}, 'autoMemoryDirectory': '~/ai-memory/projects/p'})

    def test_broken_settings_stop_everything(self):
        folder = self.folder('p')
        old = self.claude_memory(folder)
        old.mkdir(parents=True)
        (old / 'a.md').write_text('a\n')
        (folder / '.claude').mkdir()
        (folder / '.claude/settings.local.json').write_text('{oops')
        err = self.run_tool('link', cwd=folder, ok=False).stderr
        self.assertIn('not valid JSON', err)
        self.assertTrue((old / 'a.md').exists())
        self.assertFalse((folder / '.ai-memory').exists())
        self.assertFalse((self.memory / 'projects/p').exists())
        self.assertEqual(self.project_lines(), [])

    def test_names(self):
        folder = self.folder('My Cool_Project.v2')
        self.assertIn('projects/my-cool-project-v2', self.run_tool('link', cwd=folder).stdout)
        folder = self.folder('Example-Tools-Repo')
        self.assertIn('projects/workbench', self.run_tool('link', 'workbench', cwd=folder).stdout)
        self.assertIn('not a usable name', self.run_tool('link', 'Bad Name', '--dir', str(self.folder('x')), ok=False).stderr)

    def test_refuses_home_and_memory_folder(self):
        self.assertIn('global', self.run_tool('link', cwd=self.home, ok=False).stderr)
        self.assertIn('global', self.run_tool('link', '--dir', str(self.memory), ok=False).stderr)
        self.assertIn('global', self.run_tool('link', '--dir', '/', ok=False).stderr)

    def test_rename_keeps_memory(self):
        folder = self.folder('Desktop', 'old-name')
        self.run_tool('link', 'proj', '--about', 'keeps this', cwd=folder)
        (self.memory / 'projects/proj/note.md').write_text('a fact\n')
        moved = self.home / 'Desktop' / 'new name'
        folder.rename(moved)
        # The marker moved with the folder, so both agents still find the memory...
        self.assertEqual(self.run_tool('where', cwd=moved).stdout.strip(), str(self.memory / 'projects/proj'))
        # ...and status points out the stale path in the index.
        result = self.run_tool('status', ok=False)
        self.assertIn('folder not found', result.stdout)
        out = self.run_tool('link', cwd=moved).stdout
        self.assertIn('listed under', out)
        self.assertEqual(self.project_lines(), ['- [proj](projects/proj/MEMORY.md) — `~/Desktop/new name` · keeps this'])
        self.assertIn('ok', self.run_tool('status').stdout)
        self.assertEqual((self.memory / 'projects/proj/note.md').read_text(), 'a fact\n')

    def test_relink_after_marker_lost(self):
        """After a reinstall the memory is restored but the folder's marker is gone."""
        folder = self.folder('p')
        self.run_tool('link', cwd=folder)
        (folder / '.ai-memory').unlink()
        shutil.rmtree(folder / '.claude')
        self.assertIn('no .ai-memory marker', self.run_tool('status', ok=False).stdout)
        self.run_tool('link', 'p', cwd=folder)
        self.assertIn('ok', self.run_tool('status').stdout)

    def test_name_already_taken(self):
        self.run_tool('link', 'shared', cwd=self.folder('a'))
        err = self.run_tool('link', 'shared', cwd=self.folder('b'), ok=False).stderr
        self.assertIn('already belongs to ~/a', err)
        self.assertFalse((self.home / 'b/.ai-memory').exists())

    def test_folder_already_linked_to_another_name(self):
        folder = self.folder('a')
        self.run_tool('link', 'one', cwd=folder)
        self.assertIn('already uses the project memory "one"', self.run_tool('link', 'two', cwd=folder, ok=False).stderr)

    def test_nested(self):
        parent = self.folder('umbrella')
        child = self.folder('umbrella', 'repo', 'src')
        self.run_tool('link', cwd=parent)
        self.assertEqual(self.run_tool('where', cwd=child).stdout.strip(), str(self.memory / 'projects/umbrella'))
        err = self.run_tool('link', cwd=child, ok=False).stderr
        self.assertIn('already gives this folder its memory ("umbrella")', err)
        self.run_tool('link', '--nested', cwd=child)
        self.assertEqual(self.run_tool('where', cwd=child).stdout.strip(), str(self.memory / 'projects/src'))

    def test_where_outside_any_project(self):
        result = self.run_tool('where', cwd=self.folder('nothing'), ok=False)
        self.assertEqual((result.returncode, result.stdout), (1, ''))

    def test_projects_sorted_and_index_untouched(self):
        for name in ('beta', 'alpha', 'gamma'):
            self.run_tool('link', cwd=self.folder(name))
        self.assertEqual([l.split(']')[0][3:] for l in self.project_lines()], ['alpha', 'beta', 'gamma'])
        self.assertTrue(self.index().startswith(GLOBAL_INDEX))

    def test_projects_section_followed_by_another_section(self):
        (self.memory / 'MEMORY.md').write_text(GLOBAL_INDEX + '\n## Projects\nintro\n- [m](projects/m/MEMORY.md) — `~/m`\n\n## Later\ntext\n')
        self.run_tool('link', cwd=self.folder('z'))
        self.run_tool('link', cwd=self.folder('a'))
        self.assertTrue(self.index().endswith('## Projects\nintro\n- [a](projects/a/MEMORY.md) — `~/a`\n'
                                              '- [m](projects/m/MEMORY.md) — `~/m`\n- [z](projects/z/MEMORY.md) — `~/z`\n'
                                              '\n## Later\ntext\n'))


class Git(Base):
    def repo(self, *parts):
        folder = self.folder(*parts)
        self.git(folder, 'init', '-q')
        return folder

    def untracked(self, folder):
        return self.git(folder, 'status', '--porcelain', '--untracked-files=all').stdout

    def test_repo_ignores_marker_and_settings(self):
        folder = self.repo('repo')
        (folder / 'README.md').write_text('hi\n')
        out = self.run_tool('link', cwd=folder).stdout
        self.assertNotIn('warning', out)
        self.assertEqual(self.untracked(folder), '?? README.md\n')

    def test_project_inside_a_repo(self):
        top = self.repo('mono')
        folder = self.folder('mono', 'apps', 'web')
        self.run_tool('link', cwd=folder)
        self.assertEqual(self.untracked(top), '')

    def test_respects_configured_excludes_file(self):
        config = self.home / '.gitconfig'
        config.write_text('[core]\n\texcludesfile = ~/my-ignore\n')
        folder = self.repo('repo')
        self.run_tool('link', cwd=folder)
        self.assertIn('.ai-memory', (self.home / 'my-ignore').read_text())
        self.assertFalse((self.home / '.config/git/ignore').exists())
        self.assertEqual(self.untracked(folder), '')

    def test_repository_level_excludes_setting(self):
        folder = self.repo('repo')
        self.git(folder, 'config', 'core.excludesFile', str(self.home / 'elsewhere'))
        out = self.run_tool('link', cwd=folder).stdout
        self.assertNotIn('warning', out)
        self.assertIn('/.ai-memory', (folder / '.git/info/exclude').read_text())
        self.assertEqual(self.untracked(folder), '')

    def test_gitignore_unignores(self):
        folder = self.repo('repo')
        (folder / '.gitignore').write_text('!.ai-memory\n')
        out = self.run_tool('link', cwd=folder).stdout
        self.assertIn("warning: .ai-memory is not ignored here", out)

    def test_already_committed(self):
        folder = self.repo('repo')
        (folder / '.ai-memory').write_text('~/ai-memory/projects/repo\n')
        self.git(folder, 'add', '-f', '.ai-memory')
        out = self.run_tool('link', cwd=folder).stdout
        self.assertIn('already committed', out)


class Snapshot(Base):
    def log(self):
        return self.git(self.memory, 'log', '--format=%an|%s%n%b').stdout

    def test_first_snapshot_creates_history(self):
        self.run_tool('snapshot')
        self.assertTrue((self.memory / '.git').is_dir())
        log = self.log()
        self.assertIn('ai-memory|Snapshot ', log)
        self.assertIn('A\tMEMORY.md', log)
        self.assertIn('A\tuser-profile.md', log)

    def test_nothing_changed_no_commit(self):
        self.run_tool('snapshot')
        self.run_tool('snapshot')
        self.assertEqual(self.git(self.memory, 'rev-list', '--count', 'HEAD').stdout.strip(), '1')

    def test_change_and_delete_are_recorded_and_restorable(self):
        self.run_tool('snapshot')
        (self.memory / 'user-profile.md').unlink()
        (self.memory / 'MEMORY.md').write_text('changed\n')
        project = self.memory / 'projects/p'
        project.mkdir(parents=True)
        (project / 'n.md').write_text('n\n')
        self.run_tool('snapshot')
        last = self.git(self.memory, 'log', '-1', '--format=%b').stdout
        self.assertIn('D\tuser-profile.md', last)
        self.assertIn('M\tMEMORY.md', last)
        self.assertIn('A\tprojects/p/n.md', last)
        self.git(self.memory, 'checkout', 'HEAD~1', '--', 'user-profile.md')
        self.assertEqual((self.memory / 'user-profile.md').read_text(), 'profile\n')

    def test_uses_own_identity_when_set(self):
        (self.home / '.gitconfig').write_text('[user]\n\tname = Someone\n\temail = s@example.com\n')
        self.run_tool('snapshot')
        self.assertIn('Someone|Snapshot', self.log())

    def test_busy_repository_is_skipped(self):
        self.run_tool('snapshot')
        (self.memory / 'x.md').write_text('x\n')
        (self.memory / '.git/index.lock').write_text('')
        self.run_tool('snapshot')
        (self.memory / '.git/index.lock').unlink()
        self.assertEqual(self.git(self.memory, 'rev-list', '--count', 'HEAD').stdout.strip(), '1')
        self.run_tool('snapshot')
        self.assertEqual(self.git(self.memory, 'rev-list', '--count', 'HEAD').stdout.strip(), '2')

    def test_status_lists_unlinked_claude_notes(self):
        folder = self.folder('q')
        old = self.claude_memory(folder)
        old.mkdir(parents=True)
        (old / 'MEMORY.md').write_text('')
        (old / 'a.md').write_text('a\n')
        empty = self.claude_memory(self.home)
        empty.mkdir(parents=True)
        (empty / 'MEMORY.md').write_text('')
        out = self.run_tool('status').stdout
        self.assertIn('not linked yet: ~/.claude/projects/-', out)
        self.assertIn('(1 Claude note)', out)
        self.assertEqual(out.count('not linked yet'), 1)


class Concurrency(Base):
    """Agents link folders at the same moment; the global index must keep every project."""

    def names(self):
        return sorted(line.split(']')[0][3:] for line in self.project_lines())

    def waiting_for_lock(self, pid):
        """True once the process is queued on a file lock (Linux lists waiters with ->)."""
        return any('->' in fields and str(pid) in fields
                   for fields in map(str.split, Path('/proc/locks').read_text().splitlines()))

    def race(self, first_args, second_args, second_cwd, pause_before='MEMORY.md', step='write'):
        """Run a command in this process and pause it just before its step (by default write()) writes the file named
        pause_before (by default the global index, after the command has read it). A second command starts in that
        pause and runs until it finishes (the old race) or queues behind the first. Returns the second run's
        (returncode, stdout, stderr)."""
        loader = importlib.machinery.SourceFileLoader('ai_memory_under_test', str(SCRIPT))
        other = []
        with mock.patch.dict(os.environ, self.env, clear=True):
            tool = importlib.util.module_from_spec(importlib.util.spec_from_loader(loader.name, loader))
            loader.exec_module(tool)  # Reads HOME now, so it uses this test's home.
            original = getattr(tool, step)

            def paused(path, *rest):
                if Path(path).name == pause_before and not other:
                    other.append(subprocess.Popen([str(SCRIPT), *second_args], cwd=second_cwd, env=self.env,
                                                  stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True))
                    deadline = time.monotonic() + 30
                    while other[0].poll() is None and not self.waiting_for_lock(other[0].pid):
                        self.assertLess(time.monotonic(), deadline, 'The second command neither finished nor waited.')
                        time.sleep(0.01)
                return original(path, *rest)

            setattr(tool, step, paused)
            with mock.patch.object(sys, 'argv', ['ai-memory', *first_args]), \
                    contextlib.redirect_stdout(io.StringIO()), self.assertRaises(SystemExit) as finished:
                tool.main()
        self.assertEqual(finished.exception.code, 0)
        out, err = other[0].communicate(timeout=30)
        return other[0].returncode, out, err

    def test_link_waits_while_another_updates_the_index(self):
        """Two folders linked at once both stay listed."""
        first, second = self.folder('first'), self.folder('second')
        code, out, err = self.race(['link', '--dir', str(first)], ['link'], second)
        self.assertEqual(code, 0, out + err)
        self.assertEqual(self.names(), ['first', 'second'])
        self.assertIn('ok', self.run_tool('status').stdout)

    def test_same_folder_linked_twice_at_once(self):
        """The second link of one folder sees the first one's marker, so the folder keeps one memory."""
        folder = self.folder('shared')
        # Pause the first link after it checked the folder but before it writes the folder's marker.
        code, out, err = self.race(['link', 'one', '--dir', str(folder)], ['link', 'two'], folder,
                                   pause_before='.ai-memory')
        self.assertNotEqual(code, 0, out)
        self.assertIn('already uses the project memory "one"', err)
        self.assertEqual(self.names(), ['one'])
        self.assertEqual((folder / '.ai-memory').read_text(), '~/ai-memory/projects/one\n')
        self.assertFalse((self.memory / 'projects/two').exists())

    def test_link_waits_while_tidy_rewrites_the_index(self):
        """A link that starts while tidy rewrites the index queues behind it: both the fixed links and the new
        project line survive."""
        (self.memory / 'user-profile.md').unlink()
        self.scatter()
        code, out, err = self.race(['tidy'], ['link'], self.folder('newcomer'), step='repair')
        self.assertEqual(code, 0, out + err)
        index = self.index()
        self.assertIn('- [User profile](global/user-profile.md) — who', index)
        self.assertEqual(self.names(), ['demo', 'newcomer'])
        self.assertEqual(index, TIDIED['MEMORY.md'].replace(
            '- [demo](projects/demo/MEMORY.md) — `~/demo`\n',
            '- [demo](projects/demo/MEMORY.md) — `~/demo`\n- [newcomer](projects/newcomer/MEMORY.md) — `~/newcomer`\n'))

    def test_tidy_waits_for_the_index_lock(self):
        lock = self.home / '.local/state/ai-memory/index.lock'
        lock.parent.mkdir(parents=True)
        with lock.open('a') as handle:
            fcntl.flock(handle, fcntl.LOCK_EX)
            run = subprocess.Popen([str(SCRIPT), 'tidy'], cwd=self.home, env=self.env, stdout=subprocess.PIPE,
                                   stderr=subprocess.PIPE, text=True)
            deadline = time.monotonic() + 30
            while not self.waiting_for_lock(run.pid):
                self.assertIsNone(run.poll(), 'tidy finished without waiting for the index lock')
                self.assertLess(time.monotonic(), deadline, 'tidy neither finished nor waited')
                time.sleep(0.01)
            self.assertTrue((self.memory / 'user-profile.md').exists(), 'tidy moved a note before it had the lock')
        out, err = run.communicate(timeout=30)
        self.assertEqual(run.returncode, 0, out + err)
        self.assertTrue((self.memory / 'global/user-profile.md').exists())

    def test_many_links_at_once(self):
        folders = [self.folder(f'project-{n}') for n in range(8)]
        runs = [subprocess.Popen([str(SCRIPT), 'link'], cwd=folder, env=self.env, stdout=subprocess.PIPE,
                                 stderr=subprocess.PIPE, text=True) for folder in folders]
        for run in runs:
            out, err = run.communicate(timeout=60)
            self.assertEqual(run.returncode, 0, out + err)
        self.assertEqual(self.names(), sorted(folder.name for folder in folders))


if __name__ == '__main__':
    unittest.main(verbosity=2)
