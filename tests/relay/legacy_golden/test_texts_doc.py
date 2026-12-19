#!/usr/bin/env python3
"""docs/relay-texts.md shows the texts the relay really types: the legacy ones the golden files hold (which
test_legacy_golden.py keeps equal to the code) and the version 4 ones its generator takes from relays run through the
real runtime. The page must equal what the generator renders now, so it cannot drift from the code."""
import subprocess
import sys
import unittest
from pathlib import Path

REPO = Path(__file__).resolve().parents[3]
BUILD = REPO / 'scripts/build-relay-texts-doc.py'
LIB = REPO / 'payload/agents/lib'


class TheTextsPage(unittest.TestCase):
    def test_the_page_matches_what_the_generator_renders(self):
        result = subprocess.run([sys.executable, str(BUILD), '--check'], capture_output=True, text=True, timeout=600)
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)

    def test_every_golden_file_is_on_the_page(self):
        page = (REPO / 'docs/relay-texts.md').read_text()
        for golden in sorted((REPO / 'tests/relay/legacy_golden/golden').glob('*.txt')):
            first = next(line for line in golden.read_text().splitlines() if line and not line.startswith('### '))
            self.assertIn(first, page, golden.name)

    def test_the_version_4_texts_are_the_protocols_own(self):
        """The handshake, the READY reminder, the activation, the brief again and each role's line for what the human
        types, as the protocol writes them (wb_relay.protocol, pure), are on the page, for every shape."""
        if str(LIB) not in sys.path:
            sys.path.insert(0, str(LIB))
        from wb_relay.protocol import Relay, controls, notes, topology
        page = (REPO / 'docs/relay-texts.md').read_text()
        self.assertIn('## Version 4, every shape', page)
        self.assertNotIn('both shapes', page)
        for text in (controls.handshake(topology.get('pair'), 'coder'), notes.NOT_READY, notes.ACTIVATION, notes.AGAIN):
            self.assertIn(text, page)
        for shape in ('pair', 'three', 'four'):
            topo = topology.get(shape)
            for role in topo.order:
                with self.subTest(shape=shape, role=role):
                    self.assertIn(Relay(shape).human_line(role), page)
                    self.assertIn(f'You are the {role.upper()}.', page)


if __name__ == '__main__':
    unittest.main(verbosity=2)
