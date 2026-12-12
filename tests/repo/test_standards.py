#!/usr/bin/env python3
"""The standards checks (scripts/check-colours.py, scripts/check-clock.py): each passes its own self-test, and this
checkout passes each one with the reviewed exceptions in manifests/standards-allowlist.toml."""
import os
from pathlib import Path
import subprocess
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import support  # noqa: E402

support.home()
REPO = support.REPO
CHECKS = ('check-colours.py', 'check-clock.py')


def run(script, *args):
    return subprocess.run([sys.executable, str(REPO / 'scripts' / script), *args], capture_output=True, text=True,
                          env=dict(os.environ, PYTHONDONTWRITEBYTECODE='1'))


class Standards(unittest.TestCase):
    def test_each_check_passes_its_own_self_test(self):
        for script in CHECKS:
            with self.subTest(script=script):
                result = run(script, '--self-test')
                self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
                self.assertIn('cases passed', result.stdout)

    def test_this_checkout_passes_each_check(self):
        for script in CHECKS:
            with self.subTest(script=script):
                result = run(script)
                self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
                self.assertTrue(result.stdout.rstrip().endswith(': clean'), result.stdout)


if __name__ == '__main__':
    unittest.main(verbosity=2)
