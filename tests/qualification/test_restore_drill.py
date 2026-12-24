#!/usr/bin/env python3
"""The restore drill (tools/trials/restore_drill.py) in a staged scratch home with stand-in agents on a private socket:
an older release installed, a pair, four agents on version 2 and four on version 3 saved, the checkout installed over
it, every session reopened as plain chats on its conversations (the checkout no longer runs those rules), the upgrade
rolled back and every session reopened again.
The version-4 steps skip, saying why, until the candidate carries package E's runtime and F2's --protocol 4.

Run: tests/run.py qualification (or this file directly). About a minute.
"""
import json
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))
import support  # noqa: E402

support.home()   # a direct run stages a home and runs again inside it
sys.path.insert(0, str(support.REPO))
from tools.trials import restore_drill, sandbox  # noqa: E402

TOOL = support.REPO / 'tools/trials/restore_drill.py'
V4, WHY = restore_drill.v4_available(support.REPO)
# The release before this checkout's: an upgrade from it changes installed files, so there is something to roll back.
OLD = 'v3.0.3'


class Drill(unittest.TestCase):
    """The whole drill, once (--with-v4), then what each part of it showed."""

    @classmethod
    def setUpClass(cls):
        cls.root = Path(tempfile.mkdtemp(prefix='q'))
        cls.addClassCleanup(shutil.rmtree, cls.root, ignore_errors=True)
        (cls.root / 'owner').mkdir()   # a made-up owner with no public list: the drill never reads the real home
        cls.result = subprocess.run([sys.executable, str(TOOL), '--old', OLD, '--runs-root', str(cls.root), '--run', 'd',
                                     '--owner-home', str(cls.root / 'owner'), '--with-v4'], capture_output=True, text=True,
                                    timeout=1200)
        cls.run_dir = next(cls.root.glob('v4-*/d'))
        cls.addClassCleanup(sandbox.stop_leftovers, cls.run_dir)
        cls.checks = {c['check']: c for c in json.loads((cls.run_dir / 'drill.json').read_text())['checks']}

    def output(self):
        return self.result.stdout[-4000:] + self.result.stderr[-2000:]

    def test_the_drill_passes_and_leaves_nothing_running(self):
        self.assertEqual(self.result.returncode, 0, self.output())
        self.assertEqual([name for name, c in self.checks.items() if not c['ok']], [], self.output())
        self.assertEqual(sandbox.leftovers(self.run_dir), [])

    def test_the_old_sessions_reopen_after_an_upgrade_and_a_rollback(self):
        for name in ('pair', 'four2', 'four3'):
            for step in ('started', 'saved', 'reopened', 'reopened-old'):
                self.assertTrue(self.checks[f'{name}-{step}']['ok'], f'{name}-{step}')
        self.assertIn('plain chats', self.checks['pair-reopened']['detail'])
        self.assertIn('the reason said once', self.checks['four3-reopened']['detail'])
        self.assertIn('nothing more said', self.checks['four3-reopened-old']['detail'])
        self.assertFalse(self.checks['rollback']['skipped'], 'the upgrade from the older release changed nothing to roll back')
        self.assertEqual(self.checks['rollback']['detail'], 'the old files are back')
        if not V4:
            self.assertTrue(self.checks['v4']['skipped'])
            self.assertIn("package E's Route4 runtime", self.checks['v4']['detail'])

    @unittest.skipUnless(V4, WHY)
    def test_version_4_work_crashed_after_intent_survives_a_rollback_and_is_never_retyped(self):
        for name in ('v4-crashed-after-intent', 'v4-rollback', 'v4-refused-by-old', 'v4-folder-unchanged', 'v4-reopened',
                     'v4-uncertain-after-resume', 'v4-one-submission', 'v4-other-work-delivered'):
            self.assertIn(name, self.checks, self.output())
            self.assertTrue(self.checks[name]['ok'], f'{name}: {self.checks[name]["detail"]}')
        self.assertIn('Nothing was changed', self.checks['v4-refused-by-old']['detail'])


class CurrentUncertainty(unittest.TestCase):
    """After Resume, the original delivery is judged by its id in the journal as it is now (Codex, round 2): any state
    but settled, or a warning once written to the log, used to count as visibly uncertain."""

    def view(self, *deliveries):
        return {'deliveries': [{'id': ident, 'to': 'coder', 'body': 'Double 17.', 'attempts': attempts}
                               for ident, attempts in deliveries]}

    def test_only_one_attempt_uncertain_now_under_its_own_id_counts(self):
        judge = restore_drill.still_uncertain
        self.assertTrue(judge(self.view(('m3', [{'state': 'uncertain'}])), 'm3')[0])
        for what, view in (('withdrawn', self.view(('m3', [{'state': 'withdrawn'}]))),
                           ('interrupted', self.view(('m3', [{'state': 'interrupted'}]))),
                           ('settled', self.view(('m3', [{'state': 'settled'}]))),
                           ('retyped', self.view(('m3', [{'state': 'uncertain'}, {'state': 'uncertain'}]))),
                           ('another delivery uncertain, this one settled',
                            self.view(('m3', [{'state': 'settled'}]), ('m9', [{'state': 'uncertain'}]))),
                           ('gone from the journal', self.view(('m9', [{'state': 'uncertain'}])))):
            with self.subTest(what):
                ok, why = judge(view, 'm3')
                self.assertFalse(ok, what)
                self.assertTrue(why)


class OldRefusal(unittest.TestCase):
    """The older agent-pair's own refusal of a protocol it does not run, read from each older release's source."""

    def test_the_refusal_is_the_older_releases_own_words(self):
        for release in ('v3.0.3', 'v3.0.4'):
            commit = restore_drill.release_commit(support.REPO, release)
            source = subprocess.run(['git', '-C', str(support.REPO), 'show', f'{commit}:payload/agents/lib/wb_relay/dispatch.py'],
                                    capture_output=True, text=True, check=True).stdout
            message = ("This relay was started under rules this agent-pair does not run (pair, protocol 4), perhaps by a "
                       "newer version. Nothing was changed; update agent-pair to open it.")
            self.assertIn("does not run ({shape}, protocol {protocol})", source)
            self.assertTrue(restore_drill.old_refusal('agent-pair: ' + message), release)
        for other in ('agent-pair: Not a pair folder: /x', 'Traceback (most recent call last):', ''):
            self.assertFalse(restore_drill.old_refusal(other), other)

    def test_a_release_is_found_by_its_name(self):
        commit = restore_drill.release_commit(support.REPO, OLD)
        subject = subprocess.run(['git', '-C', str(support.REPO), 'log', '-n', '1', '--format=%s', commit],
                                 capture_output=True, text=True, check=True).stdout.strip()
        self.assertEqual(subject, f'Official release {OLD}')
        with self.assertRaises(ValueError):
            restore_drill.release_commit(support.REPO, 'v0.0.0-none')


if __name__ == '__main__':
    unittest.main()
