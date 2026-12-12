#!/usr/bin/env python3
"""The relay still does what its differential traces recorded (traces.py): the same help, output, files, briefs and
names, whichever module its code now lives in. A deliberate change re-records them (traces.py --write) in the same
commit, and the diff shows what changed."""
from pathlib import Path
import sys
import unittest

HERE = Path(__file__).resolve().parent
for path in (HERE.parents[1], HERE):
    if str(path) not in sys.path:
        sys.path.insert(0, str(path))
import support  # noqa: E402

support.home()
import traces  # noqa: E402


class Traces(unittest.TestCase):
    def test_the_relay_does_what_its_traces_recorded(self):
        rendered = traces.render()
        found = traces.differences(rendered)
        detail = []
        for name, problem in found:
            if problem == 'differs':
                old = (traces.TRACES / name).read_text().splitlines()
                new = rendered[name].splitlines()
                first = next((i for i, (a, b) in enumerate(zip(old, new)) if a != b), min(len(old), len(new)))
                detail.append(f'{name}: line {first + 1}\n  recorded: {old[first] if first < len(old) else "(end)"}\n'
                              f'  now:      {new[first] if first < len(new) else "(end)"}')
            else:
                detail.append(f'{name}: {problem}')
        self.assertEqual(found, [], '\n' + '\n'.join(detail))

    def test_every_name_of_the_one_file_is_still_there(self):
        missing = [line for line in (traces.TRACES / 'names.txt').read_text().splitlines() if line.endswith(' MISSING')]
        self.assertEqual(missing, [])


if __name__ == '__main__':
    unittest.main(verbosity=2)
