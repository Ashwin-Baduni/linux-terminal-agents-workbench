#!/usr/bin/env python3
"""docs/relay-texts.md shows the texts the golden files hold, which test_legacy_golden.py keeps equal to the code:
together they mean the page cannot drift from what the relay really types."""
import subprocess
import sys
import unittest
from pathlib import Path

REPO = Path(__file__).resolve().parents[3]
BUILD = REPO / 'scripts/build-relay-texts-doc.py'


class TheTextsPage(unittest.TestCase):
    def test_the_page_matches_the_golden_texts(self):
        result = subprocess.run([sys.executable, str(BUILD), '--check'], capture_output=True, text=True)
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)

    def test_every_golden_file_is_on_the_page(self):
        page = (REPO / 'docs/relay-texts.md').read_text()
        for golden in sorted((REPO / 'tests/relay/legacy_golden/golden').glob('*.txt')):
            first = next(line for line in golden.read_text().splitlines() if line and not line.startswith('### '))
            self.assertIn(first, page, golden.name)


if __name__ == '__main__':
    unittest.main(verbosity=2)
