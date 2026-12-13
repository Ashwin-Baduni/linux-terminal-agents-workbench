#!/usr/bin/env python3
"""A version 4 session's reference files: wb_relay.session_files.write_session_files and selection.project_controls,
which a start calls before any member starts. Every file read-only, the render of the shape exactly, nothing rewritten
that is already right, a stale file replaced in one step, no write through a symlink, no files for a shape version 4
does not serve. In process, through the relay's own code from the staged home. Run: the selection suite (milliseconds)."""
import os
from pathlib import Path
import shutil
import stat
import sys
import tempfile
import unittest

HERE = Path(__file__).resolve().parent
TESTS = HERE.parents[1]
for path in (TESTS, TESTS / 'relay/legacy_split'):
    if str(path) not in sys.path:
        sys.path.insert(0, str(path))
import support  # noqa: E402
import relay_loader  # noqa: E402

HOME = support.home()   # the staged home, never the real one
PAIR = HOME / '.local/bin/agent-pair'


class SessionFiles(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix='relay-session-files-'))
        self.addCleanup(shutil.rmtree, self.tmp, ignore_errors=True)
        self.pair = relay_loader.load(PAIR, 'agent_pair_session_files')
        from wb_relay import session_files, selection
        from wb_relay.protocol import controls, topology
        self.write, self.project = session_files.write_session_files, selection.project_controls
        self.render = {shape: controls.files(topology.get(shape)) for shape in ('pair', 'four')}

    def tree(self, folder):
        return {str(p.relative_to(folder)): (p.read_text(), stat.S_IMODE(p.stat().st_mode), p.stat().st_ino)
                for p in sorted(folder.rglob('*')) if p.is_file()}

    def test_every_file_of_the_shape_read_only_and_nothing_else(self):
        for shape in ('pair', 'four'):
            with self.subTest(shape=shape):
                directory = self.tmp / shape
                folder = self.project(directory, shape)
                self.assertEqual(folder, directory / 'controls')
                found = self.tree(folder)
                self.assertEqual(set(found), set(self.render[shape]))
                for name, (text, mode, _) in found.items():
                    self.assertEqual((text, mode), (self.render[shape][name], 0o444), name)
                self.assertEqual([p.name for p in folder.rglob('.*')], [])     # no temporary file left behind

    def test_a_second_write_touches_nothing_and_a_stale_file_is_replaced_in_one_step(self):
        folder = self.project(self.tmp / 'relay', 'pair')
        before = self.tree(folder)
        self.project(self.tmp / 'relay', 'pair')
        self.assertEqual(self.tree(folder), before)                          # same text, mode and file: untouched
        stale = folder / 'coder/2-your-words.md'
        stale.chmod(0o644)
        stale.write_text('words of an older relay\n')
        (folder / 'README.md').chmod(0o644)                                  # right text, wrong mode
        (folder / 'orchestrator/3-examples.md').chmod(0o644)
        (folder / 'orchestrator/3-examples.md').unlink()                     # missing
        self.project(self.tmp / 'relay', 'pair')
        after = self.tree(folder)
        self.assertEqual({name: (text, mode) for name, (text, mode, _) in after.items()},
                         {name: (text, 0o444) for name, text in self.render['pair'].items()})
        self.assertNotEqual(after['coder/2-your-words.md'][2], before['coder/2-your-words.md'][2])   # a new file, renamed in
        self.assertEqual(after['coder/1-who-you-are.md'], before['coder/1-who-you-are.md'])

    def test_a_symlink_anywhere_is_refused_before_the_first_write(self):
        outside = self.tmp / 'outside'
        outside.mkdir()
        cases = {'the folder': lambda d: (d / 'controls').symlink_to(outside),
                 'a role folder': lambda d: ((d / 'controls').mkdir(parents=True), (d / 'controls/coder').symlink_to(outside)),
                 'a file': lambda d: ((d / 'controls/coder').mkdir(parents=True),
                                      (d / 'controls/coder/2-your-words.md').symlink_to(outside / 'x.md'))}
        for name, make in cases.items():
            with self.subTest(name):
                directory = self.tmp / name.replace(' ', '-')
                directory.mkdir()
                make(directory)
                with self.assertRaisesRegex(ValueError, 'symlink'):
                    self.project(directory, 'pair')
                self.assertEqual(list(outside.iterdir()), [])                  # nothing written through it
                written = [p for p in (directory / 'controls').rglob('*') if p.is_file() and not p.is_symlink()] \
                    if not (directory / 'controls').is_symlink() else []
                self.assertEqual(written, [])                                  # nothing written at all

    def test_a_shape_version_4_does_not_serve_is_refused(self):
        for shape in ('lead-worker-checker', 'six', ''):
            with self.subTest(shape=shape):
                with self.assertRaises(ValueError):
                    self.project(self.tmp / 'relay', shape)
        self.assertFalse((self.tmp / 'relay').exists())

    def test_the_writer_takes_any_files(self):
        dest = self.tmp / 'dest'
        paths = self.write({'b/two.md': 'two\n', 'one.md': 'one\n'}, dest)
        self.assertEqual(paths, [dest / 'b/two.md', dest / 'one.md'])
        self.assertEqual(sorted(os.listdir(dest)), ['b', 'one.md'])


if __name__ == '__main__':
    unittest.main(verbosity=2)
