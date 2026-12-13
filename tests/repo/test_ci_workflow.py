#!/usr/bin/env python3
"""The CI workflow (.github/workflows/ci.yml) and tools/ci/public_check.py. The workflow is parsed and its structure
checked here, because it can only be run for real on GitHub: it holds no secret and no third-party action, runs on
push and pull request with a read-only token, installs the tools the suites look for (read from the tests' own
shutil.which calls, so a new tool forces a decision), runs the repository checks and the quick suites, and names only
files that exist. actionlint is run as well where it is installed. The publication wrapper is tried on a made-up
repository. Run: tests/run.py tooling (or run this file directly)."""
import contextlib
import io
import os
from pathlib import Path
import pwd
import re
import shutil
import subprocess
import sys
import tempfile
import unittest
from unittest import mock

TESTS = Path(__file__).resolve().parent.parent
REPO = TESTS.parent
sys.path.insert(0, str(TESTS))
sys.path.insert(0, str(REPO / 'tools/ci'))
import public_check  # noqa: E402
import support  # noqa: E402

support.home()

try:
    import yaml
except ImportError:   # python3-yaml; the workflow installs it, so CI always checks the structure
    yaml = None

WORKFLOW = REPO / '.github/workflows/ci.yml'
# Every program a test looks for with shutil.which, and what the CI image does about it: the package that provides
# it, or why it is left out. A program not listed here fails the test below, so a new one is decided when it is added.
TOOLS = {
    'tmux': 'tmux',
    'Xvfb': 'xvfb',
    'xdotool': 'xdotool',
    'desktop-file-validate': 'desktop-file-utils',
    'glib-compile-schemas': 'libglib2.0-bin',
    # The sandbox tests need user namespaces, which a container refuses. GTK pulls the program in, and a test that finds
    # it but is refused fails, so the workflow moves it aside and those tests skip.
    'bwrap': None,
    'ghostty': None,      # the terminal itself; its test skips
    'ffmpeg': None,       # only photographs a virtual display for a person to look at; its test skips
    'node': 'nodejs',     # runs the real OpenCode plugin in the relay's replay tests
    'tr': None,           # coreutils, always there; the trap tests link it into their own PATH
    'uv': None,           # supplies pyte to the menu-live suite; python3-pyte does the same
    'actionlint': None,   # an extra check of the workflow itself (below), not something CI needs
    'no-such-tool-for-workbench-tests': None,   # made up by tests/repo/test_run_results.py
}
# Installed because the checks and suites run on them, not because a test looks for them with shutil.which.
BASE = {
    'ca-certificates': 'HTTPS for the checkout',
    'git': 'the checkout, and every check that reads the history or lists the files',
    'python3': 'everything',
    'python3-pyte': 'reads the screen of a real tmux client (the menu-live suite)',
    'python3-yaml': 'reads this workflow (below)',
    'python3-gi': 'listbox.py, the Workspace dialogs',
    'gir1.2-gtk-4.0': 'listbox.py',
    'gir1.2-adw-1': 'listbox.py',
    'libgl1-mesa-dri': 'GTK 4 on a virtual display (a software renderer)',
    'glow': 'the Workspace Markdown preview',
    'less': 'the Workspace preview pane (a container image has no pager)',
    'systemd': 'its systemctl: the Workspace and ai-memory ask it read-only questions, which the traps pass on to a '
               'real one and otherwise refuse and record as a safety problem',
    'ripgrep': 'the Workspace file search',
    'fd-find': 'the Workspace file search',
    'fzf': 'the Workspace file search',
    'bat': 'the Workspace file preview',
    'zenity': 'the dialogs the Workspace opens (on a virtual display, through its trap)',
}
USER = 'runuser -u ci -- env HOME="$CI_HOME" '   # how a step runs a command as the unprivileged user


def workflow():
    return yaml.safe_load(WORKFLOW.read_text())


def steps():
    return workflow()['jobs']['checks']['steps']


def commands():
    """Every line the workflow runs, with shell line continuations joined."""
    lines = []
    for step in steps():
        if 'run' in step:
            lines += step['run'].replace('\\\n', ' ').splitlines()
    return [' '.join(line.split()) for line in lines if line.strip()]


def installed():
    """The packages named by the workflow's apt-get install line."""
    line = next(command for command in commands() if command.startswith('apt-get install'))
    return {word for word in line.split()[2:] if not word.startswith('-')} - {'yes'}


@unittest.skipIf(yaml is None, 'PyYAML (python3-yaml) is not installed; CI installs it and checks the workflow there')
class Workflow(unittest.TestCase):
    def test_it_is_a_workflow_with_one_job_of_named_steps(self):
        document = workflow()
        # YAML reads the key `on` as true.
        self.assertEqual(set(document), {'name', True, 'permissions', 'concurrency', 'jobs'})
        self.assertEqual(list(document['jobs']), ['checks'])
        for step in steps():
            self.assertIn('name', step)
            self.assertEqual(len({'run', 'uses'} & set(step)), 1, step)

    def test_it_runs_on_push_and_pull_request_with_a_read_only_token(self):
        document = workflow()
        self.assertEqual(set(document[True]), {'push', 'pull_request'})
        self.assertEqual(document['permissions'], {'contents': 'read'})
        self.assertNotIn('permissions', document['jobs']['checks'])   # no job asks for more than the top level gives

    def test_it_holds_no_secret_and_trusts_no_code_it_did_not_check_out(self):
        text = WORKFLOW.read_text()
        for word in ('secrets.', 'GITHUB_TOKEN', 'pull_request_target', 'workflow_run', 'workflow_dispatch',
                     'self-hosted', 'curl', 'wget', 'sudo'):
            self.assertNotIn(word, text, word)
        for line in text.splitlines():
            if line.strip().startswith('#'):
                continue
            self.assertNotRegex(line, r'ghp_|github_pat_|-----BEGIN', line)

    def test_only_the_platforms_own_actions_run_each_pinned_to_a_commit_with_its_tag_in_a_comment(self):
        used = [step['uses'] for step in steps() if 'uses' in step]
        self.assertTrue(used)
        for reference in used:
            # A tag can be moved to other code; a full commit id cannot.
            self.assertRegex(reference, r'^actions/[a-z-]+@[0-9a-f]{40}$', reference)
        lines = [line for line in WORKFLOW.read_text().splitlines() if line.strip().startswith('uses:')]
        self.assertEqual(len(lines), len(used))
        for line in lines:
            self.assertRegex(line, r'@[0-9a-f]{40}\s+# v\d+\.\d+\.\d+\b', f'the tag goes in a comment: {line}')
        for step in steps():
            if step.get('uses', '').startswith('actions/checkout'):
                self.assertEqual(step['with']['fetch-depth'], 0, 'the publication check reads every commit')
                self.assertIs(step['with']['persist-credentials'], False)

    def test_it_runs_the_checks_and_the_quick_suites(self):
        lines = commands()
        for wanted in ('python3 tools/ci/checks.py', 'python3 scripts/check-colours.py',
                       'python3 scripts/check-clock.py', 'python3 tools/ci/public_check.py --history'):
            self.assertIn(USER + wanted, lines)
        suites = [line for line in lines if 'tests/run.py' in line]
        self.assertEqual(len(suites), 1, suites)
        self.assertTrue(suites[0].startswith(USER + 'python3 tests/run.py'), suites[0])
        self.assertIn('--quick', suites[0])
        # The views deck's check needs a working bubblewrap; one workspace check reads Yazi's screen (a snap).
        self.assertTrue(suites[0].endswith('--except views workspace/check_workspace.py'), suites[0])
        self.assertNotIn('--changed', suites[0])   # a pushed commit is checked whole
        self.assertFalse([line for line in lines if '--patterns' in line], 'no private patterns file in CI')

    def test_the_checks_and_suites_run_as_an_unprivileged_user_and_only_the_setup_as_root(self):
        # Some tests make a file unreadable and expect to be refused; root is never refused.
        as_user = [line for line in commands() if line.startswith(USER)]
        as_root = [line for line in commands() if not line.startswith(USER)]
        self.assertEqual(len(as_user), 5, as_user)
        self.assertEqual([line.split()[0] for line in as_root],
                         ['apt-get', 'apt-get', 'useradd', 'dpkg-divert', 'echo', 'chown'])
        # The account's home is looked up, never written: the repository's checks flag a home folder named in a file.
        echo = next(line for line in as_root if line.startswith('echo'))
        self.assertIn('CI_HOME=$(getent passwd ci | cut -d: -f6)', echo)
        self.assertIn('>> "$GITHUB_ENV"', echo)
        useradd = next(line for line in as_root if line.startswith('useradd'))
        self.assertIn('--uid 1001 ci', useradd)
        self.assertIn('--shell /bin/bash', useradd)   # tmux starts a pane through the account's shell
        self.assertIn('dpkg-divert --local --rename --add /usr/bin/bwrap', as_root)   # see TOOLS['bwrap']
        self.assertIn('chown -R ci "$GITHUB_WORKSPACE"', as_root)

    def test_every_file_it_runs_exists(self):
        named = {word for line in commands() for word in line.split()
                 if re.match(r'(tools|scripts|tests)/[\w./-]+$', word)}
        self.assertTrue(named)
        for path in named:
            self.assertTrue((REPO / path).is_file(), path)

    def test_it_installs_what_the_tests_look_for(self):
        sought = set()
        for path in TESTS.rglob('*.py'):
            sought |= set(re.findall(r'shutil\.which\(\s*[\'"]([^\'"]+)[\'"]', path.read_text()))
        self.assertEqual(sorted(sought - set(TOOLS)), [],
                         'decide each new program: add it to TOOLS, with its package or why not')
        self.assertEqual(sorted(set(TOOLS) - sought), [], 'no test looks for these any more: remove them from TOOLS')
        packages = installed()
        for tool, package in TOOLS.items():
            if package:
                self.assertIn(package, packages, f'{tool} is looked for by a test, so CI installs {package}')
        self.assertEqual(sorted(packages - set(BASE) - {p for p in TOOLS.values() if p}), [], 'a package nothing needs')
        self.assertEqual(sorted(set(BASE) - packages), [], 'a package BASE says is installed is not')

    def test_the_image_is_the_release_the_project_supports(self):
        self.assertEqual(workflow()['jobs']['checks']['container'], 'ubuntu:26.04')

    @unittest.skipUnless(shutil.which('actionlint'), 'actionlint is not installed')
    def test_actionlint_finds_nothing(self):
        done = subprocess.run(['actionlint', str(WORKFLOW)], capture_output=True, text=True)
        self.assertEqual(done.returncode, 0, done.stdout + done.stderr)


class PublicCheck(unittest.TestCase):
    """tools/ci/public_check.py is scripts/check-public.py, except that a hosted runner's own account is not a
    private name."""

    def setUp(self):
        self.account = pwd.getpwuid(os.getuid()).pw_name
        self.repo = Path(tempfile.mkdtemp(prefix='public-check-'))
        self.addCleanup(shutil.rmtree, self.repo, ignore_errors=True)
        subprocess.run(['git', '-C', str(self.repo), 'init', '-q', '-b', 'main'], check=True)

    def commit(self, name, text):
        (self.repo / name).write_text(text)
        subprocess.run(['git', '-C', str(self.repo), 'add', name], check=True)

    def check(self, script, hosted):
        env = {key: value for key, value in os.environ.items() if key != 'GITHUB_ACTIONS'}
        if hosted:
            env['GITHUB_ACTIONS'] = 'true'
        done = subprocess.run([sys.executable, str(REPO / script), '--repo', str(self.repo)], env=env,
                              capture_output=True, text=True)
        return done.returncode, done.stdout

    def test_the_account_name_is_a_private_name_except_on_a_hosted_runner(self):
        if len(self.account) < 3:
            self.skipTest('the check only looks for account names of three letters or more')
        self.commit('notes.txt', f'the {self.account} words, as a runner might read them\n')
        code, printed = self.check('scripts/check-public.py', hosted=False)
        self.assertEqual(code, 1, printed)
        self.assertIn('this user name', printed)
        # The same file, on a hosted runner: the original still says so, the wrapper does not.
        self.assertEqual(self.check('scripts/check-public.py', hosted=True)[0], 1)
        code, printed = self.check('tools/ci/public_check.py', hosted=True)
        self.assertEqual(code, 0, printed)
        self.assertIn('clean', printed)
        # Anywhere else the wrapper is the original.
        code, printed = self.check('tools/ci/public_check.py', hosted=False)
        self.assertEqual(code, 1, printed)
        self.assertIn('this user name', printed)

    def commit_as(self, email, text):
        """A commit whose author has this address and whose committer has a no-reply one; returns its id."""
        self.commit('record.txt', text)
        env = dict(os.environ, GIT_COMMITTER_NAME='Committer', GIT_COMMITTER_EMAIL='committer@users.noreply.github.com')
        subprocess.run(['git', '-C', str(self.repo), 'commit', '-q', '-m', text, f'--author=Past Author <{email}>'],
                       env=env, check=True)
        return subprocess.run(['git', '-C', str(self.repo), 'rev-parse', 'HEAD'], capture_output=True, text=True,
                              check=True).stdout.strip()

    def run_wrapper(self, known):
        out = io.StringIO()
        with mock.patch.object(public_check, 'KNOWN_FINDINGS', known), \
                mock.patch.object(sys, 'argv', ['public_check.py', '--repo', str(self.repo), '--history']), \
                contextlib.redirect_stdout(out):
            code = public_check.main()
        return code, out.getvalue()

    def test_a_known_finding_is_left_out_and_counted_and_the_same_fault_elsewhere_is_not(self):
        address = 'person' + '@' + 'company.example'
        first, second = self.commit_as(address, 'one'), self.commit_as(address, 'two')
        # Nothing known: both commits are findings, as in scripts/check-public.py.
        code, printed = self.run_wrapper({})
        self.assertEqual(code, 1)
        for sha in (first, second):
            self.assertIn(f'commit {sha[:10]} author: email address', printed)
        # One known: the other still fails the check.
        code, printed = self.run_wrapper({f'commit {first[:10]} author: email address ': 'made up'})
        self.assertEqual(code, 1, printed)
        self.assertNotIn(f'commit {first[:10]} author', printed)
        self.assertIn(f'commit {second[:10]} author: email address', printed)
        self.assertIn('1 known finding(s) left out', printed)
        # Both known: clean, and the summary says how many were left out.
        both = {f'commit {sha[:10]} author: email address ': 'made up' for sha in (first, second)}
        code, printed = self.run_wrapper(both)
        self.assertEqual(code, 0, printed)
        self.assertIn('2 known finding(s) left out): clean', printed)

    def test_the_known_findings_are_named_by_commit_and_kind_and_never_hold_an_address(self):
        self.assertTrue(public_check.KNOWN_FINDINGS)
        for start, why in public_check.KNOWN_FINDINGS.items():
            self.assertRegex(start, r'^commit [0-9a-f]{10} author: email address $')
            self.assertTrue(why)

    def test_a_hosted_runner_still_finds_what_does_not_belong_in_a_public_repository(self):
        # Built from pieces, so this file is not itself a finding.
        key = 'AKIA' + 'A' * 16
        email = 'person' + '@' + 'company.example'
        home = '/home' + '/someone-else/work'
        self.commit('leaks.txt', f'{key}\n{email}\n{home}\n')
        code, printed = self.check('tools/ci/public_check.py', hosted=True)
        self.assertEqual(code, 1, printed)
        for kind in ('AWS access key', 'email address', 'a real home folder'):
            self.assertIn(kind, printed)


if __name__ == '__main__':
    unittest.main(verbosity=2)
