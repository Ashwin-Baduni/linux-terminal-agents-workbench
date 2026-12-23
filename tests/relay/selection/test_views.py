#!/usr/bin/env python3
"""What a person reads about a version 4 relay: `agent-pair status` and the relay's border show a version 4 pair
without rounds (the phase words its rules give, as for four agents), a legacy pair keeps its rounds, and skip is
refused for a relay whose rules have no reports to skip. The menu's boxes are tested in workspace/test_menu.py.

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
    NUMBERED_QUESTIONS = True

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

    def test_a_legacy_pair_keeps_its_rounds(self):
        lines = self.pair.status_text(self.folder('pair', None)).split('\n')
        self.assertEqual(lines[1], 'Relay: running, round 3.')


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

    def test_a_legacy_pair_still_counts_rounds(self):
        self.assertEqual(self.pair.relay_label({'mode': 'running', 'round': 2, **self.ready})[0], 'Active')
        self.assertEqual(self.pair.relay_label({'mode': 'running', 'round': 0, **self.ready})[0], 'Ready')


class Skip(Views):
    """Skip is refused for a relay whose rules have no reports to skip."""

    def skip(self, directory, *words):
        saved = sys.argv
        sys.argv = ['agent-pair', *words]
        self.addCleanup(setattr, sys, 'argv', saved)
        import contextlib
        import io
        err = io.StringIO()
        with contextlib.redirect_stderr(err):
            code = self.pair.main()
        return code, err.getvalue(), sorted((directory / 'control').glob('*.json'))

    def test_skip_is_refused_for_a_relay_with_no_reports_to_skip(self):
        for shape in ('pair', 'four'):
            directory = self.folder(shape, 4)
            for words in (('skip', str(directory)), ('control', str(directory), 'skip')):
                with self.subTest((shape, words)):
                    code, said, queued = self.skip(directory, *words)
                    self.assertEqual((code, queued), (1, []))
                    self.assertIn('no reports to skip', said)

    def test_skip_still_reaches_a_pair_under_the_older_rules(self):
        directory = self.folder('pair', None)
        code, said, queued = self.skip(directory, 'skip', str(directory))
        self.assertEqual((code, len(queued)), (0, 1), said)


if __name__ == '__main__':
    unittest.main(verbosity=2)
