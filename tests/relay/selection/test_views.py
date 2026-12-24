#!/usr/bin/env python3
"""What a person reads about a version 4 relay: `agent-pair status` and the relay's border show a version 4 pair
without rounds (the phase words its rules give, as for four agents). The menu's boxes are tested in
workspace/test_menu.py.

In process, through the relay's own code from the staged home. Dispatch's version 4 rules are a stand-in here, with
recognisable words, so the test sees which text each view uses whatever runtime adapter the program has. No window.
Run: the selection suite (milliseconds)."""
import json
import os
from pathlib import Path
import shutil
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
QUESTION = {'id': 2, 'by': 'coder', 'text': 'Should archived rows count as well?', 'asked': 1797000000.0}


class StandInRules:
    """The CLI and menu half of a version 4 policy, with words a test can find."""
    @staticmethod
    def phase_words(status):
        return 'PHASE-WORDS'

    @staticmethod
    def member_state(role, status):
        return f'STATE-OF-{role}'

    @staticmethod
    def status_notes(status):
        return ['NOTE-LINE']

class Views(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix='relay-views-'))
        self.addCleanup(shutil.rmtree, self.tmp, ignore_errors=True)
        saved = os.environ.get('AGENT_PAIR_STATE')
        os.environ['AGENT_PAIR_STATE'] = str(self.tmp / 'state')
        self.addCleanup(lambda: os.environ.pop('AGENT_PAIR_STATE') if saved is None else os.environ.update(AGENT_PAIR_STATE=saved))
        self.pair = relay_loader.load(PAIR, 'agent_pair_views')
        for shape in ('pair', 'four'):
            self.pair.POLICIES[(shape, 4)] = StandInRules

    def folder(self, shape, protocol, question=QUESTION):
        order = ['orchestrator', 'coder'] if shape == 'pair' else ['orchestrator', 'researcher', 'auditor', 'coder']
        config = {'id': f'relay-{shape}-{protocol}', 'shape': shape, 'order': order, 'folder': '/srv/project', 'joined': True,
                  'roles': {role: {'agent': 'claude', 'label': f'Claude · Agent {i}', 'name': f'Agent {i}'}
                            for i, role in enumerate(order, 1)}}
        if protocol is not None:
            config['protocol'] = protocol
        directory = self.tmp / config['id']
        directory.mkdir()
        (directory / 'config.json').write_text(json.dumps(config))
        status = {'mode': 'running', 'round': 3, 'question': question, **{f'{role}_ready': True for role in order}}
        (directory / 'status.json').write_text(json.dumps(status))
        return directory


class Status(Views):
    def test_a_version_4_pair_reads_without_rounds(self):
        text = self.pair.status_text(self.folder('pair', 4), 'coder')
        lines = text.split('\n')
        self.assertEqual(lines[:2], ['Agent pair relay-pair-4 in /srv/project; you are the coder.', 'Relay: running, PHASE-WORDS.'])
        self.assertEqual(lines[2:], ['Orchestrator: STATE-OF-orchestrator.', 'Coder (you): STATE-OF-coder.', 'NOTE-LINE'])
        self.assertNotIn('round', text)



class Border(Views):
    """The relay pane's border word: a version 4 pair at work is Active from its phase, as four agents are; it has no
    rounds to count."""
    ready = {'orchestrator_ready': True, 'coder_ready': True}

    def test_a_version_4_pair_at_work_is_active(self):
        status = {'mode': 'running', 'shape': 'pair', 'protocol': 4, 'phase': 'work', **self.ready}
        self.assertEqual(self.pair.relay_label(status)[0], 'Active')

    def test_a_version_4_pair_setting_up_is_not(self):
        status = {'mode': 'running', 'shape': 'pair', 'protocol': 4, 'phase': 'setup', **self.ready}
        self.assertEqual(self.pair.relay_label(status)[0], 'Ready')



if __name__ == '__main__':
    unittest.main(verbosity=2)
