#!/usr/bin/env python3
"""Today's relay still types exactly the texts in golden/: the briefs, the compaction reminders, the four's relay
line on each message, the pair's message framing and the hook's line on what the human types, rendered from the code
with neutral sample values (golden_render.py).

A text change must update the golden files deliberately:
  python3 tests/relay/legacy_golden/golden_render.py --write
then read the diff of golden/ before committing it.

Run: tests/run.py conformance, python3 tests/relay/legacy_golden/test_legacy_golden.py, or from the checkout
  python3 -m unittest discover -s tests/relay -t ."""
import difflib
import re
import sys
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent
for path in (HERE, HERE.parent / 'conformance', HERE.parents[1]):
    if str(path) not in sys.path:
        sys.path.insert(0, str(path))
import conformance_engines  # noqa: E402

conformance_engines.stage_or_rerun()  # Outside a staged home: stage one and run again inside it, before relay code loads.
import golden_render  # noqa: E402

UPDATE = 'python3 tests/relay/legacy_golden/golden_render.py --write'


class Golden(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.rendered = golden_render.render()

    def test_every_text_is_rendered_exactly_as_its_golden_file(self):
        for name, problem in golden_render.differences(self.rendered):
            with self.subTest(file=name):
                if problem != 'differs':
                    self.fail(f'{name}: {problem}. If the change is meant: {UPDATE}')
                diff = ''.join(difflib.unified_diff((golden_render.GOLDEN / name).read_text().splitlines(True),
                                                    self.rendered[name].splitlines(True), f'golden/{name}', 'the code'))
                self.fail(f'{name} differs from the code:\n{diff}\nIf the change is meant: {UPDATE}')

    def test_the_set_of_texts_is_the_one_asked_for(self):
        names = set(self.rendered)
        for role in ('orchestrator', 'coder'):
            self.assertTrue({f'pair-{role}-brief-task.txt', f'pair-{role}-brief-no-task.txt', f'pair-{role}-rebrief.txt'} <= names)
        for role in ('orchestrator', 'researcher', 'auditor', 'coder'):
            self.assertTrue({f'four3-{role}-brief.txt', f'four3-{role}-rebrief.txt'} <= names)
        self.assertTrue({'compaction-reminders.txt', 'four3-footers.txt', 'pair-messages.txt', 'hook-human-context.txt'} <= names)

    def test_the_texts_hold_only_the_neutral_sample_values(self):
        for name, text in self.rendered.items():
            with self.subTest(file=name):
                for path in re.findall(r'/(?:home|tmp|run|mnt|var)/[^\s`"\')]*', text):
                    self.assertTrue(path.startswith('/home/you/'), f'{name}: {path}')
                self.assertNotIn(str(Path.home()), text)
                for relay_id in re.findall(r'\b\d{8}-\d{6}-\w+', text):
                    self.assertEqual(relay_id, golden_render.RELAY_ID, name)

    def test_the_pair_coder_brief_is_the_same_with_or_without_a_task(self):
        self.assertEqual(self.rendered['pair-coder-brief-task.txt'], self.rendered['pair-coder-brief-no-task.txt'])


if __name__ == '__main__':
    unittest.main(verbosity=2)
