#!/usr/bin/env python3
"""tools/ci/reads.py: which shipped files a test script read, from the access times of its staged home
(decision: reads-are-observed). Run: tests/run.py tooling (or run this file directly)."""
import dataclasses
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
from types import SimpleNamespace
import unittest
from unittest import mock

TESTS = Path(__file__).resolve().parent.parent
REPO = TESTS.parent
sys.path.insert(0, str(TESTS))
sys.path.insert(0, str(REPO / 'tools/ci'))
sys.path.insert(0, str(REPO))
import architecture  # noqa: E402
import reads  # noqa: E402
import run  # noqa: E402
import support  # noqa: E402

support.home()


class Watching(unittest.TestCase):

    def setUp(self):
        self.home = Path(tempfile.mkdtemp(prefix='reads-'))
        self.addCleanup(shutil.rmtree, self.home, ignore_errors=True)
        for name in ('own', 'child', 'untouched', 'replaced'):
            (self.home / name).write_text(name)
        (self.home / 'link').symlink_to('own')

    def test_a_read_of_its_own_and_one_through_a_child_are_seen(self):
        if not reads.moves(self.home):
            self.skipTest('a read does not move an access time on this file system')
        armed = reads.arm(self.home, ['own', 'child', 'untouched', 'replaced', 'link', 'missing'])
        self.assertEqual(sorted(armed), ['child', 'own', 'replaced', 'untouched'])
        (self.home / 'own').read_text()
        subprocess.run([sys.executable, '-c', 'import sys; open(sys.argv[1]).read()', str(self.home / 'child')],
                       check=True)
        (self.home / 'new').write_text('another file takes the name')
        (self.home / 'new').replace(self.home / 'replaced')
        self.assertEqual(reads.since(self.home, armed), (['child', 'own'], ['replaced']))

    def test_where_access_times_do_not_move_nothing_is_claimed(self):
        ran = []
        with mock.patch.object(reads.Path, 'read_bytes', lambda path: b''):
            found = reads.watch(REPO, self.home, __file__, False, lambda: ran.append(True))
        self.assertEqual(ran, [True])   # the script still runs
        self.assertEqual(found, ([], [], 'not measured: a read does not move an access time here'))

    def test_what_limits_an_observation(self):
        self.assertEqual(reads.limits('import os\n', False), [])
        self.assertEqual(reads.limits('x = REPO / "a"\nstage(home)\n', True),
                         ['it reads the checkout', 'it stages homes of its own', 'it ran in the shared home'])


class Gaps(unittest.TestCase):
    PATH, SCRIPT = 'payload/workspace/palette.py', 'workspace/test_palette.py'

    def result(self, found):
        return SimpleNamespace(suite='palette', script=self.SCRIPT, reads=found, observed='measured')

    def test_a_declared_read_is_no_gap_and_one_the_map_lost_is(self):
        arch = architecture.load(REPO)
        self.assertEqual(reads.gaps([self.result([self.PATH])], arch, run.SUITES, REPO), ({}, {}, []))
        inputs = dict(arch.inputs, palette=[glob for glob in arch.inputs['palette'] if glob != self.PATH])
        lost = dataclasses.replace(arch, inputs=inputs)
        undeclared, left_out, whole = reads.gaps([self.result([self.PATH])], lost, run.SUITES, REPO)
        self.assertEqual(undeclared, {self.PATH: [self.SCRIPT]})
        self.assertEqual(left_out, {self.PATH: [self.SCRIPT]})
        results = [self.result([self.PATH])]
        said = '\n'.join(reads.report(results, (undeclared, left_out, whole)))
        self.assertIn('1 script(s) measured', said)
        self.assertIn('  payload/workspace/: 1 file(s)', said)
        self.assertNotIn(self.PATH, said)   # the file is named in the report file, not on the screen
        self.assertEqual(reads.listing((undeclared, left_out, whole))['undeclared'], {self.PATH: [self.SCRIPT]})

    def test_many_folders_are_counted_not_named(self):
        found = ({f'payload/f{n}/x.py': ['s.py'] for n in range(20)}, {}, [])
        said = reads.report([], found)
        self.assertLess(len(said), 14)
        self.assertIn(f'  {20 - reads.SHOWN} more folder(s): {20 - reads.SHOWN} file(s)', said)

    def test_a_script_that_reads_the_tree_is_one_line(self):
        arch = architecture.load(REPO)
        everything = sorted({entry.source for entry in reads.copied(REPO)})
        undeclared, left_out, whole = reads.gaps([self.result(everything)], arch, run.SUITES, REPO)
        self.assertEqual((undeclared, left_out, whole), ({}, {}, [self.SCRIPT]))


class InTheRunner(unittest.TestCase):

    def test_the_parts_of_a_split_script_are_one_observation(self):
        parts = []
        for number, (found, worth) in enumerate(((['b', 'a'], 'measured'), (['c'], 'partly measured: it reads the checkout'))):
            unit = SimpleNamespace(label=f'x {number}', tests=['t'], started=0.0, ended=1.0, phase='pool')
            parts.append((unit, run.Result('tooling', 'x.py', exit=0, reads=found, observed=worth, found=1, started=1)))
        merged = run.merge('tooling', 'x.py', parts, 2)
        self.assertEqual(merged.reads, ['a', 'b', 'c'])
        self.assertEqual(merged.observed, 'partly measured: it reads the checkout')


if __name__ == '__main__':
    unittest.main(verbosity=2)
