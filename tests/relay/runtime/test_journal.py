#!/usr/bin/env python3
"""The version 4 journal on its own (amendment item 5): an input, its state and its attempts commit together; an
input applied again gets its committed outcome; a transaction that fails leaves nothing of itself; one relay process
at a time; a snapshot is never read with another encoding.

Run: python3 tests/relay/runtime/test_journal.py (a staged home is made for it), in under a second."""
from pathlib import Path
import shutil
import sqlite3
import tempfile
import unittest

import runtime_harness as h

h.stage_or_rerun()
h.load()
from wb_relay.runtime.journal import FILE, Busy, Journal, Unreadable  # noqa: E402

ATTEMPT = {'delivery': 3, 'role': 'coder', 'kind': 'mail', 'messages': [5, 6], 'digest': 'd1', 'text': 'typed text',
           'via': None, 'state': 'intent', 'at': 10.0, 'typed': None, 'session': None, 'turn': None}


class Journals(unittest.TestCase):
    def setUp(self):
        self.folder = Path(tempfile.mkdtemp(prefix='v4-journal-'))
        self.addCleanup(shutil.rmtree, self.folder, ignore_errors=True)

    def open(self, codec='codec/1'):
        journal = Journal(self.folder, codec)
        self.addCleanup(journal.close)
        return journal

    def test_an_input_its_state_and_its_attempts_commit_together(self):
        journal = self.open()
        self.assertIsNone(journal.last())
        journal.commit('event:a', 'prompt', 'coder', 10.0, {'prompt': 'hi'}, [{'what': 'sent'}], '{"s": 1}',
                       {'turns': {}}, [ATTEMPT])
        state, runtime, attempts = journal.last()
        self.assertEqual((state, runtime, attempts[3]['messages'], attempts[3]['state']),
                         ({'s': 1}, {'turns': {}}, [5, 6], 'intent'))
        self.assertEqual(journal.outcome('event:a'), [{'what': 'sent'}])
        self.assertIsNone(journal.outcome('event:b'))

    def test_an_input_applied_again_changes_nothing(self):
        journal = self.open()
        journal.commit('event:a', 'prompt', 'coder', 10.0, {}, [{'what': 'sent'}], '{"s": 1}', {})
        with self.assertRaises(sqlite3.IntegrityError):
            journal.commit('event:a', 'prompt', 'coder', 11.0, {}, [{'what': 'other'}], '{"s": 2}', {},
                           [dict(ATTEMPT, state='typed')])
        self.assertEqual(journal.last()[0], {'s': 1})
        self.assertEqual(journal.last()[2], {})
        self.assertEqual(journal.outcome('event:a'), [{'what': 'sent'}])
        self.assertEqual([row[1] for row in journal.inputs()], ['event:a'])

    def test_one_relay_process_at_a_time(self):
        first = self.open()
        with self.assertRaises(Busy):
            Journal(self.folder, 'codec/1')
        first.close()
        self.open()

    def test_a_snapshot_is_never_read_with_another_encoding(self):
        journal = self.open('codec/1')
        journal.commit('event:a', 'prompt', 'coder', 10.0, {}, [], '{}', {})
        journal.close()
        with self.assertRaises(Unreadable):
            self.open('codec/2').last()
        self.assertTrue((self.folder / FILE).exists())
        self.assertFalse((self.folder / 'journal.db').exists())   # never the version 3 journal's name


if __name__ == '__main__':
    unittest.main(verbosity=2)
