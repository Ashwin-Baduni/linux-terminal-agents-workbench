#!/usr/bin/env python3
"""Version 3's modules load under a qualified name (agent_pair_v3.policy, .words, .controls) and never as bare names
on sys.path (round 2, D1, trap 1): a bare `policy` imported by a test or another program, or a decoy policy.py first
on sys.path, never stands in for the relay's, and the relay's never stands in for them, whichever comes first in one
interpreter."""
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

HERE = Path(__file__).resolve().parent
for path in (HERE.parents[1], HERE):
    if str(path) not in sys.path:
        sys.path.insert(0, str(path))
import support  # noqa: E402

HOME = support.home()
PAIR = HOME / '.local/bin/agent-pair'
V3 = HOME / '.local/share/agent-pair/v3'
LOADER = HERE / 'relay_loader.py'

# The two ways in one interpreter: the bare import a test or an old script does (the v3 folder on sys.path), and the
# relay's own four3(). A decoy policy.py and words.py sit first on sys.path all along.
SCRIPT = '''
import json, sys
order, loader, pair, v3, decoys = sys.argv[1:6]
sys.path.insert(0, decoys)
sys.path.insert(0, loader.rsplit('/', 1)[0])
import relay_loader

def bare():
    sys.path.insert(1, v3)
    import policy, words, controls
    return {'policy': policy, 'words': words, 'controls': controls}

def relay():
    ns = relay_loader.load(pair, 'agent_pair_v3_test')
    return {name: ns.four3(name) for name in ('policy', 'words', 'controls')}

first, second = (bare, relay) if order == 'bare-first' else (relay, bare)
a, b = first(), second()
qualified, plain = (b, a) if order == 'bare-first' else (a, b)
print(json.dumps({
    'qualified': {k: [m.__name__, m.__file__] for k, m in qualified.items()},
    'plain': {k: [m.__name__, m.__file__] for k, m in plain.items()},
    'policy_words': qualified['policy'].words.__name__,
    'v3_on_path': sum(1 for p in sys.path if p == v3),
    'same': [k for k in qualified if qualified[k] is plain[k]],
}))
'''


class Qualified(unittest.TestCase):
    def run_order(self, order):
        decoys = Path(tempfile.mkdtemp(prefix='v3-decoys-'))
        self.addCleanup(__import__('shutil').rmtree, decoys, ignore_errors=True)
        for name in ('policy', 'words', 'controls'):
            (decoys / f'{name}.py').write_text('raise ImportError("a decoy was imported")\n')
        env = {k: v for k, v in os.environ.items() if k not in ('TMUX', 'TMUX_PANE')}
        env['AGENT_PAIR_V3'] = str(V3)
        result = subprocess.run([sys.executable, '-c', SCRIPT, order, str(LOADER), str(PAIR), str(V3), str(decoys)],
                                capture_output=True, text=True, timeout=60, env=env)
        self.assertEqual(result.returncode, 0, result.stderr)
        return json.loads(result.stdout.splitlines()[-1])

    def check(self, found):
        for name in ('policy', 'words', 'controls'):
            self.assertEqual(found['qualified'][name], [f'agent_pair_v3.{name}', str(V3 / f'{name}.py')])
            self.assertEqual(found['plain'][name], [name, str(V3 / f'{name}.py')])
        self.assertEqual(found['policy_words'], 'agent_pair_v3.words')   # its own words, not the bare one
        self.assertEqual(found['v3_on_path'], 1)                          # only the bare import put it there
        self.assertEqual(found['same'], [])

    def test_bare_imports_first_then_the_relay(self):
        self.check(self.run_order('bare-first'))

    def test_the_relay_first_then_bare_imports(self):
        self.check(self.run_order('relay-first'))


if __name__ == '__main__':
    unittest.main(verbosity=2)
