#!/usr/bin/env python3
"""The public memory starter holds nothing private, and the checks that say so are a real gate.

The gate is provenance (starter_checks.py): every starter file is on the public source list, a written file matches the
digest of its reviewed text, a generated file matches a fresh render of public code. The tests below inject synthetic
private material into a scratch copy (a lowercase name, a home folder, an email address, a stray file, a symlink, a
link to a note that does not ship, a profile note, this machine's own user name) and require each to fail. A
capitalised-word list only flags words for review: the lowercase name shows why it cannot be the gate.

What this suite does not cover: the caller's own private patterns. The suite runs in an isolated environment and never
reads a patterns file of the caller's; a release runs `starter_checks.py --patterns <file>` for that (see
templates/memory/README.md). The pattern test below only shows that --patterns reaches the check, with a made-up file.

The visibility rule: an agent adds a folder to repo-visibility.md only after an explicit yes. The tests run the
relay's own public-list reader (agent-pair's public_entries) on the shipped list after each answer."""
import os
from pathlib import Path
import pwd
import re
import shutil
import subprocess
import sys
import tempfile
import tomllib
import unittest

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parents[1]))
import support  # noqa: E402

support.home()
sys.path.insert(0, str(HERE))
import starter_checks as checks  # noqa: E402
from relay.legacy_split import relay_loader  # noqa: E402

REPO = support.REPO
RENDERED = checks.render()
RULE = 'templates/memory/rules/visible-agents.md'
GENERATED = 'templates/memory/relay-controls/v4/four/coder/2-your-words.md'


class Repository(unittest.TestCase):
    def test_the_starter_has_no_findings(self):
        self.assertEqual(checks.check(REPO, rendered=RENDERED), [])

    def test_the_source_list_is_exactly_the_starter(self):
        files, findings = checks.walk(REPO)
        self.assertEqual(findings, [])
        listed = checks.load_sources()
        self.assertEqual(sorted(listed), files)
        generated = sorted(path for path, entry in listed.items() if entry['origin'] == 'generated')
        self.assertEqual(generated, sorted(RENDERED))
        self.assertEqual(len(generated), 40)  # the index, then pair 9, three 13, four 17

    def test_flagged_words_are_shown_for_review_only(self):
        for path in checks.walk(REPO)[0]:
            words = checks.capitalised((REPO / path).read_text())
            if words:
                print(f'review (not a verdict): {path}: ' + ', '.join(words), file=sys.stderr)


class Injected(unittest.TestCase):
    """A scratch copy of the starter with one synthetic private thing added; the check must fail on it."""

    def setUp(self):
        self.root = Path(tempfile.mkdtemp(prefix='starter-privacy-'))
        self.addCleanup(shutil.rmtree, self.root, ignore_errors=True)
        for top in checks.ROOTS:
            shutil.copytree(REPO / top, self.root / top, symlinks=True)
        self.sources = self.root / 'public-sources.toml'
        shutil.copy(checks.SOURCES, self.sources)
        self.assertEqual(self.findings(), [], 'the untouched copy must pass')

    def findings(self):
        return checks.check(self.root, sources=self.sources, rendered=RENDERED)

    def append(self, path, text, reviewed=False):
        """Add text to a starter file; reviewed=True also updates its digest, as a careless review would, so only the
        content checks can catch it."""
        file = self.root / path
        file.write_text(file.read_text() + text)
        if reviewed:
            listed = tomllib.loads(self.sources.read_text())
            old = next(entry['sha256'] for entry in listed['source'] if entry['path'] == path)
            self.sources.write_text(self.sources.read_text().replace(old, checks.sha256(file.read_bytes())))

    def assertFound(self, pattern, findings=None):
        findings = self.findings() if findings is None else findings
        self.assertTrue(any(re.search(pattern, finding) for finding in findings), findings)

    def test_a_lowercase_name_in_a_written_rule(self):
        line = '\n- Before pushing, ask jdoe from the night shift.\n'
        self.append(RULE, line)
        self.assertFound(re.escape(RULE) + r': changed since its text was reviewed')
        self.assertEqual(checks.capitalised(line), [], 'the review flag cannot see a lowercase name')

    def test_a_lowercase_name_in_a_generated_file(self):
        self.append(GENERATED, '\nask jdoe first\n')
        self.assertFound(re.escape(GENERATED) + r': differs from a fresh render of public code')

    def test_a_home_folder(self):
        self.append(RULE, '\nNotes live in /home/someone/notes.\n', reviewed=True)
        self.assertFound(re.escape(RULE) + r':\d+: a home folder')

    def test_this_machines_home_folder(self):
        self.append(RULE, f'\nNotes live in {Path.home()}/notes.\n', reviewed=True)
        self.assertFound(re.escape(RULE) + r':\d+: a home folder')

    def test_a_mac_home_folder(self):
        self.append(RULE, '\nNotes live in /Users/someone/notes.\n', reviewed=True)
        self.assertFound(re.escape(RULE) + r':\d+: a home folder')

    def test_an_email_address(self):
        self.append(RULE, '\nWrite to someone@example.com.\n', reviewed=True)
        self.assertFound(re.escape(RULE) + r':\d+: an email address')

    def test_this_machines_user_name(self):
        name = pwd.getpwuid(os.getuid()).pw_name
        if len(name) < 3:
            self.skipTest('a user name this short is not a pattern of public_scan')
        self.append(RULE, f'\nThe owner is {name}.\n', reviewed=True)
        self.assertFound(re.escape(RULE) + r':\d+: this user name')

    def test_a_stray_file(self):
        (self.root / 'templates/memory/rules/night-shift.md').write_text('---\nname: night-shift\n---\nprivate\n')
        self.assertFound(r'templates/memory/rules/night-shift\.md: not on the public source list')

    def test_a_symlink(self):
        (self.root / 'templates/memory/rules/linked.md').symlink_to('../repo-visibility.md')
        (self.root / 'templates/memory/relay-controls/elsewhere').symlink_to(self.root)
        found = self.findings()
        self.assertFound(r'templates/memory/rules/linked\.md: a symlink', found)
        self.assertFound(r'templates/memory/relay-controls/elsewhere: a symlink', found)

    def test_a_link_to_a_note_that_does_not_ship(self):
        self.append(RULE, '\nSee [[user-profile]] and [the machine](../machine.md).\n', reviewed=True)
        found = self.findings()
        self.assertFound(re.escape(RULE) + r': links to \[\[user-profile\]\]', found)
        self.assertFound(re.escape(RULE) + r': links to \.\./machine\.md', found)

    def test_a_profile_note(self):
        file = self.root / RULE
        file.write_text(file.read_text().replace('type: feedback', 'type: user'))
        self.append(RULE, '', reviewed=True)
        self.assertFound(re.escape(RULE) + r": a note of type 'user'")

    def test_a_listed_file_that_is_missing(self):
        (self.root / RULE).unlink()
        self.assertFound(re.escape(RULE) + r': listed, but missing')

    def test_a_patterns_file_given_explicitly_reaches_the_check(self):
        # A made-up patterns file, given as an argument. The caller's real patterns are never seen by the suite.
        patterns = self.root / 'made-up-patterns.txt'
        patterns.write_text('# made up for this test\nnight[- ]shift\n')
        self.append(RULE, '\nthe night shift decides\n', reviewed=True)
        self.assertEqual(self.findings(), [], 'without --patterns the made-up name is not a finding')
        found = checks.check(self.root, sources=self.sources, rendered=RENDERED, pattern_files=[patterns])
        self.assertFound(re.escape(RULE) + r':\d+: private pattern made-up-patterns\.txt:2', found)


class PatternsOption(unittest.TestCase):
    """starter_checks.py --patterns, as a release runs it (here with made-up files only)."""

    def run_check(self, *args):
        return subprocess.run([sys.executable, str(HERE / 'starter_checks.py'), *args], capture_output=True, text=True)

    def patterns(self, text):
        folder = Path(tempfile.mkdtemp(prefix='starter-patterns-'))
        self.addCleanup(shutil.rmtree, folder, ignore_errors=True)
        (folder / 'patterns.txt').write_text(text)
        return folder / 'patterns.txt'

    def test_a_pattern_that_matches_the_starter_fails_it(self):
        result = self.run_check('--patterns', str(self.patterns('# made up\nagent-budget run\n')))
        self.assertEqual(result.returncode, 1, result.stdout + result.stderr)
        self.assertIn('private pattern patterns.txt:2', result.stdout)

    def test_a_pattern_that_matches_nothing_passes_and_is_named(self):
        file = self.patterns('# made up\nno-such-name-anywhere-[0-9]{9}\n')
        result = self.run_check('--patterns', str(file))
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertIn(f'private patterns files: {file}', result.stdout)

    def test_a_missing_patterns_file_is_an_error(self):
        result = self.run_check('--patterns', str(Path(tempfile.gettempdir()) / 'no-such-patterns-file.txt'))
        self.assertEqual(result.returncode, 2)


LIST_HEADING = '**Public list:**'


def answered(listing, folder, answer):
    """repo-visibility.md after the person's answer, as the rule says: a list line only after an explicit yes; on a
    no or an unclear answer the list stays as it was."""
    if answer != 'yes':
        return listing
    return listing.replace(LIST_HEADING + '\n', LIST_HEADING + '\n' + f'- `{folder}`\n', 1)


class VisibilityRule(unittest.TestCase):
    """The rule's decision for each answer, run through the relay's own reader of the public list (public_entries in
    agent-pair, loaded from the home staged from this checkout)."""

    SEED = (REPO / 'templates/memory/repo-visibility.md').read_text()

    @classmethod
    def setUpClass(cls):
        cls.pair = relay_loader.load(support.home() / '.local/bin/agent-pair', 'agent_pair_starter')

    def setUp(self):
        folder = Path(tempfile.mkdtemp(prefix='starter-visibility-'))
        self.addCleanup(shutil.rmtree, folder, ignore_errors=True)
        self.pair.VISIBILITY_NOTE = folder / 'repo-visibility.md'

    def listed_after(self, text):
        self.pair.VISIBILITY_NOTE.write_text(text)
        return [path for path, _ in self.pair.public_entries()]

    def test_the_texts_state_the_decision(self):
        rule = (REPO / 'templates/memory/rules/private-by-default.md').read_text()
        self.assertIn('Add it to the list only after an explicit yes', rule)
        self.assertIn('On a no, or when the answer is unclear, leave it off the list', rule)
        self.assertIn('not even marked as private', rule)
        self.assertIn('add it below only after an explicit yes', self.SEED)
        self.assertIn('Never add a private or undecided folder, not even marked as private', self.SEED)
        block = (REPO / 'templates/memory/managed-block.md').read_text()
        self.assertIn('add a folder there only after an explicit yes, never one that is private or undecided', block)

    def test_the_shipped_list_is_empty_and_its_prose_opens_no_list(self):
        self.assertEqual(self.listed_after(self.SEED), [])
        start = self.SEED.index('**Public list')
        self.assertTrue(self.SEED[start:].startswith(LIST_HEADING + '\n'), 'the first "**Public list" is the heading')
        self.assertLess(start, self.SEED.index('**Private'))

    def test_a_yes_lists_the_folder(self):
        folder = '~/projects/open-repo'
        self.assertEqual(self.listed_after(answered(self.SEED, folder, 'yes')),
                         [Path(os.path.expanduser(folder)).resolve()])
        self.assertTrue(self.pair.publicly_listed(os.path.expanduser(folder)))

    def test_a_no_or_an_unclear_answer_lists_nothing(self):
        folder = '~/projects/closed-repo'
        for answer in ('no', 'unclear'):
            self.assertEqual(self.listed_after(answered(self.SEED, folder, answer)), [], answer)
            self.assertFalse(self.pair.publicly_listed(os.path.expanduser(folder)), answer)

    def test_a_private_folder_written_into_the_list_would_count_as_public(self):
        # Why the rule keeps private folders off the list: the reader takes every path line in the public list as
        # public, whatever the line says after the path.
        folder = '~/projects/closed-repo'
        for note in (' private', ' (private: do not use)', ' — the person said no'):
            text = self.SEED.replace(LIST_HEADING + '\n', LIST_HEADING + '\n' + f'- `{folder}`{note}\n', 1)
            self.assertEqual(self.listed_after(text), [Path(os.path.expanduser(folder)).resolve()], note)


if __name__ == '__main__':
    unittest.main()
