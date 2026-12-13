#!/usr/bin/env python3
"""Offline tests for agent-pair's OpenCode support: no tokens, no tmux. The sandbox tests need bubblewrap.

Run:  tests/run.py opencode        (or run this file directly)
"""
import importlib.machinery
import importlib.util
import json
import os
from pathlib import Path
import shutil
import sys
import tempfile
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import support  # noqa: E402
from relay.legacy_split import relay_loader  # noqa: E402

STAGE = support.home()
PAIR = STAGE / '.local/bin/agent-pair'
REAL_OPENCODE = STAGE / '.local/opt/opencode/node_modules/.bin/opencode'


def bwrap_problem():
    """Why no bubblewrap sandbox can run here, or None. Not installed; or installed but refused the user namespaces it
    needs, as in a container: asked once, with the plainest command there is."""
    import subprocess
    program = shutil.which('bwrap')
    if not program:
        return 'bubblewrap is not installed'
    try:
        done = subprocess.run([program, '--ro-bind', '/', '/', 'true'], capture_output=True, text=True, timeout=30)
    except (OSError, subprocess.TimeoutExpired) as error:
        return f'bubblewrap did not run ({error})'
    if done.returncode:
        lines = done.stderr.strip().splitlines()
        return ('bubblewrap cannot make a sandbox here (its user namespaces are refused, as in a container)'
                + (f': {lines[0]}' if lines else ''))
    return None


BWRAP_PROBLEM = bwrap_problem()


def private_folder(test):
    """A folder in the home that is on no public list."""
    folder = Path(tempfile.mkdtemp(prefix='private-project-', dir=STAGE))
    test.addCleanup(shutil.rmtree, folder, ignore_errors=True)
    return folder


def load():
    return relay_loader.load(PAIR, 'agent_pair_oc')


ap = load()


class Spec(unittest.TestCase):
    def test_parse_keeps_slash_in_model(self):
        spec = ap.parse_spec('opencode:opencode/deepseek-v4.1-flash-free')
        self.assertEqual(spec, {'agent': 'opencode', 'model': 'opencode/deepseek-v4.1-flash-free', 'effort': ''})

    def test_parse_effort_and_errors(self):
        self.assertEqual(ap.parse_spec('opencode:opencode/deepseek-v4-pro:high')['effort'], 'high')
        for bad in ('opencode', 'opencode:', 'gemini:x', 'opencode:a:b:c'):
            with self.assertRaises(ValueError):
                ap.parse_spec(bad)

    def test_describe_and_choices(self):
        spec = ap.parse_spec('opencode:opencode/deepseek-v4.1-flash-free')
        self.assertEqual(ap.describe(spec), 'OpenCode · DeepSeek V4.1 Flash (free)')
        self.assertIn(('opencode:opencode/deepseek-v4.1-flash-free', 'OpenCode · DeepSeek V4.1 Flash (free)'), ap.choices())

    def test_claude_and_codex_unchanged(self):
        self.assertEqual(ap.describe({'agent': 'claude', 'model': 'claude-opus-5-5', 'effort': ''}), 'Claude · Opus 5.5')


class Gate(unittest.TestCase):
    """Every folder is private unless the public list names it; OpenCode never runs in a private one."""

    def with_list(self, listed):
        directory = Path(tempfile.mkdtemp())
        note = directory / 'repo-visibility.md'
        note.write_text('**Public list (the only ones):**\n' + ''.join(f'- `{p}`\n' for p in listed) +
                        '\n**Private (everything else), including:** `~/private-project`\n')
        return note

    def check(self, listed, folder):
        old = ap.VISIBILITY_NOTE
        ap.VISIBILITY_NOTE = self.with_list(listed)
        try:
            return ap.publicly_listed(folder)
        finally:
            ap.VISIBILITY_NOTE = old

    def test_listed_folder_and_subfolder(self):
        folder = Path(tempfile.mkdtemp())
        (folder / 'sub').mkdir()
        self.assertTrue(self.check([str(folder)], folder))
        self.assertTrue(self.check([str(folder)], folder / 'sub'))

    def test_unlisted_and_private_are_refused(self):
        folder = Path(tempfile.mkdtemp())
        self.assertFalse(self.check([], folder))
        self.assertFalse(self.check([str(folder / 'other')], folder))
        self.assertFalse(self.check(['~/projects/public'], Path.home() / 'projects/private'))

    def test_lookalike_prefix_is_not_inside(self):
        folder = Path(tempfile.mkdtemp())
        sibling = Path(str(folder) + '-private')
        sibling.mkdir()
        self.assertFalse(self.check([str(folder)], sibling))

    def test_missing_list_means_nothing_is_public(self):
        old = ap.VISIBILITY_NOTE
        ap.VISIBILITY_NOTE = Path('/nonexistent/repo-visibility.md')
        try:
            self.assertFalse(ap.publicly_listed(tempfile.mkdtemp()))
        finally:
            ap.VISIBILITY_NOTE = old

    def test_sandbox_is_allowed(self):
        box = ap.OPENCODE_SANDBOX / 'unit-test-never-created'
        self.assertTrue(ap.publicly_listed(box))  # the folder need not exist; resolve() tolerates that

    def test_the_installed_list_starts_empty(self):
        self.assertEqual(ap.VISIBILITY_NOTE, STAGE / 'ai-memory/repo-visibility.md')
        self.assertTrue(ap.VISIBILITY_NOTE.is_file())
        self.assertEqual(ap.public_entries(), [])
        self.assertFalse(ap.publicly_listed(STAGE))
        self.assertFalse(ap.publicly_listed(private_folder(self)))

    def test_data_folder_marker_is_parsed_and_only_existing_folders_are_offered(self):
        directory = Path(tempfile.mkdtemp())
        note = directory / 'repo-visibility.md'
        real = directory / 'real data'
        real.mkdir()
        note.write_text('**Public list (x):**\n- `' + str(directory / 'repo') + '`\n- `' + str(real) + '` (data folder: read-only)\n'
                        '- `' + str(directory / 'gone') + '` (data folder: unmounted)\n\n**Private (everything else)**\n- `/x`\n')
        old = ap.VISIBILITY_NOTE
        ap.VISIBILITY_NOTE = note
        try:
            self.assertEqual([(p.name, d) for p, d in ap.public_entries()], [('repo', False), ('real data', True), ('gone', True)])
            self.assertEqual(ap.public_data_folders(), [real.resolve()])
            self.assertTrue(ap.publicly_listed(real / 'sub'))
            self.assertFalse(ap.publicly_listed(Path('/x')))
        finally:
            ap.VISIBILITY_NOTE = old


class Command(unittest.TestCase):
    def test_private_folder_is_refused_with_a_clear_message(self):
        spec = ap.parse_spec('opencode:opencode/deepseek-v4.1-flash-free')
        with self.assertRaises(ValueError) as caught:
            ap.agent_command(spec, 'coder', str(private_folder(self)), 'Claude', 'x')
        self.assertIn('public', str(caught.exception))

    def test_command_shape(self):
        spec = ap.parse_spec('opencode:opencode/deepseek-v4.1-flash-free:high')
        folder = ap.OPENCODE_SANDBOX
        args = ap.agent_command(spec, 'coder', str(folder), 'Claude · Haiku 5.5', 'hello', resume='ses_abc')
        self.assertEqual(args[0], 'env')
        settings = json.loads(next(a for a in args if a.startswith('OPENCODE_CONFIG_CONTENT=')).split('=', 1)[1])
        self.assertEqual(settings['plugin'], [ap.OPENCODE_PLUGIN.as_uri()])
        self.assertEqual(settings['share'], 'disabled')
        self.assertEqual(settings['permission']['external_directory'], 'allow')  # the sandbox is the boundary
        self.assertEqual(settings['permission']['question'], 'deny')  # the relay never answers a question
        self.assertTrue(Path(settings['instructions'][0]).read_text().startswith('A relay connects you'))
        self.assertIn('OPENCODE_DISABLE_CLAUDE_CODE=1', args)  # the private memory must never reach the gateway
        self.assertEqual(args[args.index('-m') + 1], 'opencode/deepseek-v4.1-flash-free')
        self.assertEqual(args[args.index('--variant') + 1], 'high')
        self.assertEqual(args[args.index('-s') + 1], 'ses_abc')
        self.assertEqual(args[-2:], ['--prompt', 'hello'])

    def test_plugin_file_exists(self):
        self.assertTrue(ap.OPENCODE_PLUGIN.is_file())


class Wrapper(unittest.TestCase):
    """~/.local/bin/opencode runs only in public folders; commands that send no code work anywhere."""
    WRAPPER = str(Path.home() / '.local/bin/opencode')

    def setUp(self):
        ap.OPENCODE_SANDBOX.mkdir(parents=True, exist_ok=True)

    def run_wrapper(self, folder, *args):
        import subprocess
        return subprocess.run([self.WRAPPER, *args], cwd=folder, capture_output=True, text=True, timeout=60)

    def test_private_folder_is_refused_before_anything_starts(self):
        result = self.run_wrapper(Path.home(), 'run', 'hi')
        self.assertEqual(result.returncode, 1)
        self.assertIn('not on the public list', result.stderr)

    def test_private_folder_given_as_the_project_argument_is_refused(self):
        result = self.run_wrapper(ap.OPENCODE_SANDBOX, str(private_folder(self)))
        self.assertEqual(result.returncode, 1)
        self.assertIn('not on the public list', result.stderr)

    def test_private_folder_given_with_dir_is_refused(self):
        result = self.run_wrapper(ap.OPENCODE_SANDBOX, 'run', '--dir', str(private_folder(self)), 'hi')
        self.assertEqual(result.returncode, 1)
        self.assertIn('not on the public list', result.stderr)

    @unittest.skipUnless(REAL_OPENCODE.exists(), 'OpenCode itself is not installed in this home')
    def test_version_works_anywhere(self):
        result = self.run_wrapper(Path.home(), '--version')
        self.assertEqual(result.returncode, 0)
        self.assertRegex(result.stdout.strip(), r'^\d+\.\d+\.\d+')

    @unittest.skipIf(REAL_OPENCODE.exists(), 'OpenCode itself is installed in this home')
    def test_without_opencode_the_wrapper_says_how_to_install_it(self):
        for folder, args in ((Path.home(), ('--version',)), (ap.OPENCODE_SANDBOX, ('run', 'hi'))):
            result = self.run_wrapper(folder, *args)
            self.assertEqual(result.returncode, 1)
            self.assertIn('npm install --prefix ~/.local/opt/opencode opencode-ai', result.stderr)

    def test_is_public_command(self):
        import subprocess
        pair = [str(PAIR), 'is-public']
        self.assertEqual(subprocess.run([*pair, str(private_folder(self))], capture_output=True).returncode, 1)
        self.assertEqual(subprocess.run([*pair, str(ap.OPENCODE_SANDBOX)], capture_output=True).returncode, 0)

    def test_the_wrapper_passes_the_public_dataset_folders_to_the_sandbox(self):
        text = Path(self.WRAPPER).read_text()
        self.assertIn('agent-pair" public-data', text)
        self.assertIn('--ro-roots "$datasets"', text)

    def test_the_wrapper_blocks_claude_files(self):
        text = Path(self.WRAPPER).read_text()
        self.assertIn('export OPENCODE_DISABLE_CLAUDE_CODE=1', text)


class Briefs(unittest.TestCase):
    """A sandboxed agent must know its limits and how to ask; its partner must know what a request means."""

    def test_sandboxed_coder_is_told_to_ask_with_need(self):
        brief = ap.role_brief('coder', 'opencode', '/work/x', 'Claude · Haiku 5.5')
        for word in ('sandbox', '/work/x', 'NEED:', 'Do not look for workarounds', 'has full access',
                     'hidden, not missing', 'sandbox-info PATH'):
            self.assertIn(word, brief)

    def test_orchestrator_is_told_what_a_need_means_and_the_limits(self):
        brief = ap.role_brief('orchestrator', 'claude', '/work/x', 'OpenCode · DeepSeek V4.1 Flash (free)')
        for word in ('sandbox', 'NEED:', 'something only you can do', 'Never copy in anything private',
                     'kept outside the folder may be there on purpose', 'PAIR-ASK',
                     'Never widen its network', 'allowed-hosts', 'proxy.log'):
            self.assertIn(word, brief)

    def test_two_sandboxed_agents_send_needs_to_the_human(self):
        brief = ap.role_brief('coder', 'opencode', '/work/x', 'OpenCode · DeepSeek V4.1 Flash (free)')
        self.assertIn('PAIR-NOTE:', brief)
        self.assertNotIn('has full access', brief)

    def test_pairs_without_opencode_keep_their_briefs_exactly(self):
        for role, agent, other in (('coder', 'claude', 'Codex · GPT'), ('orchestrator', 'codex', 'Claude · Opus 5.5')):
            self.assertEqual(ap.role_brief(role, agent, '/w', other),
                             ap.BRIEFS[role].format(other=other, folder='/w', status=ap.STATUS_COMMAND))

    def test_the_added_notes_stay_short(self):
        for text in (ap.SANDBOX_OTHER, ap.SANDBOX_SELF):
            self.assertLess(len(text.split()), 190)

    def test_a_joined_agent_gets_the_same_note(self):
        config = {'folder': '/w', 'roles': {'orchestrator': {'agent': 'claude', 'label': 'Claude', 'token': 't'},
                                            'coder': {'agent': 'opencode', 'label': 'OpenCode · DeepSeek', 'token': 'u'}}}
        self.assertIn('NEED:', ap.setup_text(config, 'orchestrator'))


def load_sandbox():
    loader = importlib.machinery.SourceFileLoader('opencode_sandbox', str(Path.home() / '.local/bin/opencode-sandbox'))
    spec = importlib.util.spec_from_loader('opencode_sandbox', loader)
    module = importlib.util.module_from_spec(spec)
    loader.exec_module(module)
    return module


box = load_sandbox()


@unittest.skipIf(BWRAP_PROBLEM, BWRAP_PROBLEM)
class Sandbox(unittest.TestCase):
    """The boundary itself: real bubblewrap, run as the model's shell would."""
    ROOT = str(ap.OPENCODE_SANDBOX)

    def inside(self, script, *, python=True, ro=''):
        import subprocess
        ap.OPENCODE_SANDBOX.mkdir(parents=True, exist_ok=True)
        command = ['/usr/bin/python3', '-c', script] if python else ['/bin/bash', '-c', script]
        return subprocess.run([str(Path.home() / '.local/bin/opencode-sandbox'), '--roots', self.ROOT, '--ro-roots', ro,
                               '--cwd', self.ROOT, '--', *command],
                              capture_output=True, text=True, timeout=90)

    def test_no_sudo(self):
        result = self.inside('sudo -n true; echo "exit=$?"', python=False)
        self.assertIn('exit=1', result.stdout)
        self.assertIn('no new privileges', result.stderr.lower())

    def test_nothing_private_is_visible(self):
        paths = ['.config/google-chrome', '.mozilla', '.ssh', '.claude', 'ai-memory', 'Desktop', '.gnupg', '.bashrc']
        uid = os.getuid()
        outside = ['/mnt', '/media', f'/run/user/{uid}', '/var/run/docker.sock', f'/tmp/tmux-{uid}', '/etc/shadow',
                   '/etc/sudoers.d']
        script = ('import os,sys\nh=os.path.expanduser("~")\n'
                  f'print([p for p in {paths!r} if os.path.exists(os.path.join(h,p))])\n'
                  f'print([p for p in {outside!r} if os.path.exists(p)])')
        self.assertEqual(self.inside(script).stdout.split('\n')[:2], ['[]', '[]'])

    def test_the_environment_is_cleared_of_secrets(self):
        import os
        old = os.environ.get('ANTHROPIC_API_KEY'), os.environ.get('SSH_AUTH_SOCK')
        os.environ['ANTHROPIC_API_KEY'], os.environ['SSH_AUTH_SOCK'] = 'sk-test-not-real', '/run/x'
        try:
            out = self.inside('env', python=False).stdout
        finally:
            for name, value in zip(('ANTHROPIC_API_KEY', 'SSH_AUTH_SOCK'), old):
                os.environ.pop(name, None) if value is None else os.environ.__setitem__(name, value)
        self.assertNotIn('sk-test-not-real', out)
        self.assertNotIn('SSH_AUTH_SOCK', out)
        self.assertIn('HTTPS_PROXY=http://127.0.0.1:18080', out)

    def test_no_direct_network_not_even_localhost_or_the_lan(self):
        script = ('import socket\nfor host,port in [("127.0.0.1",631),("127.0.0.1",46543),("10.0.0.1",80),("1.1.1.1",443)]:\n'
                  ' s=socket.socket(); s.settimeout(3)\n'
                  ' try: s.connect((host,port)); print("OPEN",host,port)\n'
                  ' except OSError: pass\n')
        self.assertEqual(self.inside(script).stdout.strip(), '')

    def test_only_the_project_folder_is_writable(self):
        script = ('import os\nfor p in ["/usr/x","/etc/x",os.path.expanduser("~/x"),"/x"]:\n'
                  ' try: open(p,"w").close(); print("WROTE",p)\n'
                  ' except OSError: pass\n'
                  f'open({self.ROOT!r}+"/.write-test","w").close(); os.remove({self.ROOT!r}+"/.write-test"); print("project ok")')
        out = self.inside(script).stdout
        self.assertIn('project ok', out)
        self.assertNotIn('WROTE /usr', out)
        self.assertNotIn('WROTE /etc', out)
        self.assertNotIn('WROTE /x', out)

    def project_with_a_link_outside(self):
        import os
        import shutil
        folder = Path(tempfile.mkdtemp(dir=self.ROOT))
        self.addCleanup(shutil.rmtree, folder, True)
        (folder / 'real.txt').write_text('x')
        os.symlink(str(Path.home() / 'outside-the-sandbox/data.csv'), folder / 'link.csv')
        return folder

    def test_sandbox_info_tells_hidden_from_missing(self):
        folder = self.project_with_a_link_outside()
        out = self.inside(f'sandbox-info {folder}/real.txt {folder}/missing.txt {folder}/link.csv /home/x/outside.txt',
                          python=False).stdout
        self.assertIn('real.txt: inside the project folder, so you can read and write it', out)
        self.assertIn('missing.txt: inside the project folder, and it really does not exist', out)
        self.assertIn('link.csv: a link in the project that points to', out)
        self.assertIn('OUTSIDE the sandbox', out)
        self.assertIn('/home/x/outside.txt: NOT ACCESSIBLE IN THE SANDBOX', out)
        self.assertEqual(out.count('NEED:'), 2)  # both hidden paths say how to ask

    def test_sandbox_info_alone_describes_the_limits_and_lists_links_pointing_outside(self):
        folder = self.project_with_a_link_outside()
        out = self.inside('sandbox-info', python=False).stdout
        for word in ('You are inside a sandbox', 'hidden, not missing', 'only HTTPS to opencode.ai', 'NEED:',
                     'Links in the project that point outside', str(folder / 'link.csv')):
            self.assertIn(word, out)

    def test_sandbox_info_reveals_nothing_about_whether_an_outside_path_exists(self):
        real, fake = str(Path.home() / '.bashrc'), str(Path.home() / 'no-such-thing-xyz')
        out = self.inside(f'sandbox-info {real}; sandbox-info {fake}', python=False).stdout.splitlines()
        self.assertEqual(out[0].replace(real, 'P'), out[1].replace(fake, 'P'))

    def test_the_plain_error_for_a_hidden_file_is_the_ordinary_one_which_is_why_the_command_exists(self):
        folder = self.project_with_a_link_outside()
        result = self.inside(f'cat {folder}/link.csv', python=False)
        self.assertIn('No such file or directory', result.stderr)

    def dataset_folder(self):
        import shutil
        folder = Path(tempfile.mkdtemp(prefix='ocsb-data-', dir=ap.OPENCODE_SANDBOX.parent))
        self.addCleanup(shutil.rmtree, folder, True)
        (folder / 'set with spaces').mkdir()
        (folder / 'set with spaces' / 'a.csv').write_text('1,2,3\n')
        return folder

    def test_a_public_dataset_folder_is_readable_but_never_writable(self):
        data = self.dataset_folder()
        out = self.inside(f'cat "{data}/set with spaces/a.csv"; touch "{data}/x" 2>&1; rm "{data}/set with spaces/a.csv" 2>&1',
                          python=False, ro=str(data)).stdout
        self.assertIn('1,2,3', out)
        self.assertEqual(out.count('Read-only file system'), 2)
        self.assertTrue((data / 'set with spaces' / 'a.csv').exists())  # nothing was deleted

    def test_a_link_into_a_dataset_folder_works_and_is_not_reported_as_outside(self):
        import os
        import shutil
        data = self.dataset_folder()
        project = Path(tempfile.mkdtemp(dir=self.ROOT))
        self.addCleanup(shutil.rmtree, project, True)
        os.symlink(str(data), project / 'data')
        out = self.inside(f'cat "{project}/data/set with spaces/a.csv"; sandbox-info "{project}/data"; sandbox-info',
                          python=False, ro=str(data)).stdout
        self.assertIn('1,2,3', out)
        self.assertIn('a public dataset folder: you can READ through it', out)
        self.assertNotIn(f'{project}/data ->', out)  # its own link is fine; other fixtures' links may be listed
        self.assertIn('Public dataset folders, readable but NOT writable', out)

    def test_a_path_in_a_dataset_folder_is_described_as_read_only_and_the_rest_stays_hidden(self):
        data = self.dataset_folder()
        # Beside the dataset folder; a test home under /tmp would make that the sandbox's own scratch space.
        rest = '/srv/other' if str(data).startswith('/tmp/') else f'{data.parent}/other'
        out = self.inside(f'sandbox-info "{data}/set with spaces/a.csv" "{rest}"', python=False, ro=str(data)).stdout
        self.assertIn('you can READ it but not change it', out)
        self.assertIn('NOT ACCESSIBLE IN THE SANDBOX', out)

    def test_only_the_dataset_folder_itself_is_visible_not_its_neighbours(self):
        data = self.dataset_folder()
        neighbour = data.parent / 'ocsb-neighbour-private'
        neighbour.mkdir()
        self.addCleanup(neighbour.rmdir)
        out = self.inside(f'ls "{data.parent}"', python=False, ro=str(data)).stdout.split()
        self.assertEqual(sorted(out), sorted([data.name, 'sandbox']))  # the project folder and the dataset, nothing else

    def test_a_dataset_folder_that_contains_the_project_does_not_hide_it(self):
        out = self.inside(f'touch "{self.ROOT}/.rw-check" && echo writable && rm "{self.ROOT}/.rw-check"', python=False,
                          ro=str(ap.OPENCODE_SANDBOX.parent)).stdout
        self.assertIn('writable', out)

    def test_a_projects_scratch_folder_is_empty_and_read_only_in_every_sandbox(self):
        scratch = Path(self.ROOT) / '.scratch'
        existed = scratch.exists()
        scratch.mkdir(exist_ok=True)
        private = scratch / f'private-{os.urandom(4).hex()}.txt'
        private.write_text('PRIVATE-EVIDENCE')
        self.addCleanup(private.unlink, True)
        if not existed:
            self.addCleanup(shutil.rmtree, scratch, True)
        script = ('import os\nbase=os.environ["OCSB_ROOTS"]+"/.scratch"\nprint(sorted(os.listdir(base)))\n'
                  'try: open(base+"/x","w")\nexcept OSError as error: print(error.errno)')
        result = self.inside(script)
        self.assertEqual(result.stdout.split('\n')[:2], ['[]', '30'], result.stderr)
        self.assertTrue(private.exists())                       # the host's folder is as it was
        probe = ('import os\np=os.environ["OCSB_ROOTS"]+"/.rw-probe"\nopen(p,"w").write("x")\nos.remove(p)\nprint("project writable")')
        self.assertEqual(self.inside(probe).stdout.strip(), 'project writable')

    def test_refuses_a_folder_outside_its_roots(self):
        import subprocess
        result = subprocess.run([str(Path.home() / '.local/bin/opencode-sandbox'), '--roots', self.ROOT, '--cwd', str(Path.home()), '--', '/bin/true'],
                                capture_output=True, text=True)
        self.assertNotEqual(result.returncode, 0)
        self.assertIn('not inside --roots', result.stderr)


def build_controls():
    """scripts/build-relay-controls.py of this checkout (render_session writes a session's public reference files)."""
    spec = importlib.util.spec_from_file_location('opencode_build_relay_controls',
                                                  support.REPO / 'scripts/build-relay-controls.py')
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


PUBLISHED = support.REPO / 'templates/memory/relay-controls/v4'
# A host program that stands in for `agent-pair hook`: it records what it was run with, in the relay folder, and answers.
STANDIN = f'''#!{sys.executable}
import json, os, sys
record = {{'argv': sys.argv[1:], 'role': os.environ.get('AGENT_PAIR_ROLE'), 'dir': os.environ.get('AGENT_PAIR_DIR'),
          'tmux': sorted(key for key in os.environ if key.startswith('TMUX')), 'stdin': sys.stdin.read()}}
with open(os.path.join(os.environ['AGENT_PAIR_DIR'], 'standin-record.jsonl'), 'a') as file:
    file.write(json.dumps(record) + '\\n')
print(json.dumps({{'hookSpecificOutput': {{'additionalContext': 'STANDIN-ANSWER'}}}}))
'''
# Inside a sandbox: every file reachable below / (but the system's own programs) that holds one of the words given.
FIND_WORDS = '''
import json, os, sys
words, found = sys.argv[1:], {}
skip = {'/usr', '/proc', '/dev', '/sys', '/bin', '/sbin', '/lib', '/lib64'}
for top, folders, names in os.walk('/', followlinks=False):
    folders[:] = [f for f in folders if os.path.join(top, f) not in skip]
    for name in names:
        path = os.path.join(top, name)
        if os.path.islink(path) or not os.path.isfile(path):
            continue
        try:
            data = open(path, 'rb').read(1 << 20)
        except OSError:
            continue
        for word in words:
            if word.encode() in data:
                found.setdefault(word, []).append(path)
print(json.dumps(found))
'''


class SealedSession(unittest.TestCase):
    """A relay of protocol 4 never has its folder in the sandbox. The session's public reference files are there,
    read-only, at the path the member's brief names; its hooks go through a socket whose role the host fixed."""
    ROOT = str(ap.OPENCODE_SANDBOX)
    ADVERTISED = STAGE / 'ai-memory/relay-controls/v4/pair'

    def setUp(self):
        import subprocess
        ap.OPENCODE_SANDBOX.mkdir(parents=True, exist_ok=True)
        self.run = subprocess.run
        self.scratch = Path(tempfile.mkdtemp(prefix='sealed-session-'))
        self.addCleanup(shutil.rmtree, self.scratch, True)
        self.standin = self.scratch / 'agent-pair-standin'
        self.standin.write_text(STANDIN)
        self.standin.chmod(0o755)
        self.words = {name: f'{name}-{os.urandom(6).hex()}' for name in ('journal', 'event', 'conversation', 'status')}

    def relay(self, protocol=4, controls=True, config=None, journal='journal-v4.db', shape='pair', name='relay'):
        """A relay folder as the relay leaves it, with a private word in each file a member must never read. journal:
        the name of its journal (a relay of an earlier protocol has no journal-v4.db)."""
        folder = self.scratch / name
        folder.mkdir()
        (folder / 'events').mkdir()
        (folder / 'events/1-orchestrator.json').write_text(json.dumps({'role': 'orchestrator', 'note': self.words['event']}))
        if journal:
            (folder / journal).write_text(self.words['journal'])
        (folder / 'conversation.md').write_text(self.words['conversation'])
        (folder / 'status.json').write_text(json.dumps({'mode': 'running', 'note': self.words['status']}))
        if config is None:
            config = {'shape': shape, 'order': ['orchestrator', 'coder'], 'folder': self.ROOT,
                      'controls': str(self.ADVERTISED), 'roles': {}}
            if protocol is not None:
                config['protocol'] = protocol
        (folder / 'config.json').write_text(json.dumps(config))
        if controls:
            build_controls().render_session('pair', folder / 'controls')
        return folder

    def inside(self, relay, script, *words, role='coder', command=None, roots=None, cwd=None, **env):
        args = command or ['/usr/bin/python3', '-c', script, *words]
        environment = dict(os.environ, AGENT_PAIR_DIR=str(relay), AGENT_PAIR_ROLE=role, AGENT_PAIR_BIN=str(self.standin), **env)
        result = self.run([str(Path.home() / '.local/bin/opencode-sandbox'), '--roots', roots or self.ROOT,
                           '--cwd', cwd or roots or self.ROOT, '--', *args],
                          capture_output=True, text=True, timeout=90, env=environment)
        # Where bubblewrap itself is refused, a test that needed a real sandbox skips. A launch the sandbox refuses on its
        # own account ("opencode-sandbox: ...") never reaches bubblewrap and is still tested.
        if BWRAP_PROBLEM and result.returncode and 'opencode-sandbox:' not in result.stderr:
            self.skipTest(BWRAP_PROBLEM)
        return result

    def test_the_advertised_reference_opens_and_matches_the_render(self):
        relay = self.relay()
        names = sorted(str(p.relative_to(PUBLISHED / 'pair')) for p in (PUBLISHED / 'pair').rglob('*') if p.is_file())
        self.assertEqual(len(names), 9)
        script = ('import json,sys\nbase=sys.argv[1]\n'
                  'print(json.dumps({n: open(base+"/"+n).read() for n in sys.argv[2:]}))')
        result = self.inside(relay, script, str(self.ADVERTISED), *names)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(json.loads(result.stdout), {n: (PUBLISHED / 'pair' / n).read_text() for n in names})

    def test_the_controls_cannot_be_written_removed_or_added_to(self):
        relay = self.relay()
        script = ('import os,sys\nbase=sys.argv[1]\nout=[]\n'
                  'for label,act in (("write",lambda: open(base+"/coder/2-your-words.md","a").write("x")),\n'
                  ' ("create",lambda: open(base+"/coder/new.md","w").close()),\n'
                  ' ("unlink",lambda: os.unlink(base+"/README.md")),\n'
                  ' ("mkdir",lambda: os.mkdir(base+"/more")),\n'
                  ' ("chmod",lambda: os.chmod(base+"/README.md",0o666)),\n'
                  ' ("rename",lambda: os.rename(base+"/README.md",base+"/gone.md"))):\n'
                  '  try: act(); out.append("DID "+label)\n'
                  '  except OSError as error: out.append(label+":"+str(error.errno))\n'
                  'print(" ".join(out))')
        result = self.inside(relay, script, str(self.ADVERTISED))
        # A file the relay made read-only says "permission denied" (13); everything else, "read-only file system" (30).
        self.assertRegex(result.stdout.strip(), r'^write:(13|30) create:30 unlink:30 mkdir:30 chmod:30 rename:30$', result.stderr)
        # The mount refuses on its own: with every file writable on the host, nothing changes inside either.
        for path in (relay / 'controls').rglob('*.md'):
            path.chmod(0o666)
        result = self.inside(relay, script, str(self.ADVERTISED))
        self.assertEqual(result.stdout.strip(), 'write:30 create:30 unlink:30 mkdir:30 chmod:30 rename:30', result.stderr)
        self.assertEqual((relay / 'controls/README.md').read_text(), (PUBLISHED / 'pair/README.md').read_text())
        self.assertEqual((relay / 'controls/coder/2-your-words.md').read_text(),
                         (PUBLISHED / 'pair/coder/2-your-words.md').read_text())
        self.assertEqual(sorted(p.name for p in (relay / 'controls').iterdir()), ['README.md', 'coder', 'orchestrator'])

    def test_the_journal_and_another_roles_events_are_not_in_the_sandbox_at_all(self):
        relay = self.relay()
        visible = Path(self.ROOT) / f'visible-{os.urandom(4).hex()}.txt'
        visible.write_text('PROJECT-' + self.words['journal'][-12:])
        self.addCleanup(visible.unlink, True)
        direct = ('import os,sys\nprint([p for p in sys.argv[1:] if os.path.exists(p)])\n'
                  'print(sorted(os.environ.get(k,"") for k in ("AGENT_PAIR_DIR",)))')
        paths = [str(relay / 'journal-v4.db'), str(relay / 'events'), str(relay / 'events/1-orchestrator.json'),
                 str(relay / 'conversation.md'), str(relay / 'config.json'), str(relay / 'status.json'), str(relay / 'controls')]
        result = self.inside(relay, direct, *paths)
        self.assertEqual(result.stdout.splitlines(), ['[]', "['']"], result.stderr)    # none exists; the folder is not named
        looked = [self.words['journal'], self.words['event'], self.words['conversation'], self.words['status'],
                  'PROJECT-' + self.words['journal'][-12:]]
        found = json.loads(self.inside(relay, FIND_WORDS, *looked).stdout)
        self.assertEqual(list(found), ['PROJECT-' + self.words['journal'][-12:]], found)   # the walk does find what is shown

    def test_a_synthetic_sibling_in_the_memory_folder_is_invisible(self):
        relay = self.relay()
        v4 = STAGE / 'ai-memory/relay-controls/v4'
        existed = v4.exists()
        (v4 / 'pair').mkdir(parents=True, exist_ok=True)
        if not existed:
            self.addCleanup(shutil.rmtree, v4, True)
        sibling = v4 / 'pair/SIBLING-NOTE.md'
        sibling.write_text(self.words['journal'])
        self.addCleanup(sibling.unlink, True)
        script = ('import json,os,sys\nbase=sys.argv[1]\n'
                  'print(json.dumps([sorted(os.listdir(base)), sorted(os.listdir(os.path.dirname(os.path.dirname(base)))),'
                  ' os.path.exists(os.path.expanduser("~/ai-memory/MEMORY.md")),'
                  ' sorted(os.listdir(os.path.expanduser("~/ai-memory")))]))')
        listing, above, memory_index, memory = json.loads(self.inside(relay, script, str(self.ADVERTISED)).stdout)
        self.assertEqual(listing, ['README.md', 'coder', 'orchestrator'])     # the session's copy, not the sibling
        self.assertEqual((above, memory_index, memory), (['v4'], False, ['relay-controls']))
        found = json.loads(self.inside(relay, FIND_WORDS, self.words['journal']).stdout)
        self.assertEqual(found, {})

    def test_a_hook_runs_on_the_host_as_the_role_the_launch_fixed(self):
        relay = self.relay()
        payload = json.dumps({'hook_event_name': 'Stop', 'last_assistant_message': 'done'})
        script = ('import os,subprocess,sys\nprint(os.environ["AGENT_PAIR_BIN"])\n'
                  'env=dict(os.environ, AGENT_PAIR_ROLE="orchestrator", AGENT_PAIR_DIR="/forged", TMUX="x,1,2", TMUX_PANE="%9")\n'
                  'out=subprocess.run([os.environ["AGENT_PAIR_BIN"],"hook"],input=sys.argv[1],capture_output=True,text=True,env=env)\n'
                  'print(out.returncode, out.stdout.strip())')
        result = self.inside(relay, script, payload, TMUX='must-not-pass,1,2', TMUX_PANE='%1')
        shim, answer = result.stdout.splitlines()
        self.assertEqual(shim, '/opt/sandbox/agent-pair-hook', result.stderr)
        self.assertEqual(json.loads(answer.split(' ', 1)[1]), {'hookSpecificOutput': {'additionalContext': 'STANDIN-ANSWER'}})
        records = [json.loads(line) for line in (relay / 'standin-record.jsonl').read_text().splitlines()]
        self.assertEqual(records, [{'argv': ['hook'], 'role': 'coder', 'dir': str(relay), 'tmux': [], 'stdin': payload}])

    def test_the_environment_inside_names_neither_the_relay_folder_nor_its_other_settings(self):
        relay = self.relay()
        result = self.inside(relay, '', command=['/usr/bin/env'], AGENT_PAIR_STATE='/somewhere/state', OPENCODE_X='kept')
        names = dict(line.split('=', 1) for line in result.stdout.splitlines())
        self.assertEqual(sorted(k for k in names if k.startswith('AGENT_PAIR_')), ['AGENT_PAIR_BIN', 'AGENT_PAIR_ROLE'])
        self.assertEqual((names['AGENT_PAIR_ROLE'], names['OPENCODE_X']), ('coder', 'kept'))
        self.assertEqual(names['OCSB_CONTROLS'], str(self.ADVERTISED))
        self.assertEqual(names['OCSB_ATTACHMENTS'], str(relay / 'attachments/coder'))
        self.assertNotIn(str(relay), '\n'.join(line for line in result.stdout.splitlines()
                                               if not line.startswith('OCSB_ATTACHMENTS=')))

    def test_sandbox_info_tells_the_reference_files_from_hidden_paths(self):
        relay = self.relay()
        result = self.inside(relay, '', command=['/bin/bash', '-c', f'sandbox-info {self.ADVERTISED}/coder/2-your-words.md '
                                                                    f'{self.ADVERTISED}/coder/none.md; sandbox-info'])
        lines = result.stdout.splitlines()
        self.assertIn("the relay's reference files for this session", lines[0])
        self.assertIn('READ them but not change them', lines[0])
        self.assertIn('really does not exist', lines[1])
        self.assertIn(f'  Reference files of this relay, readable but NOT writable: {self.ADVERTISED}', lines)

    def test_a_session_without_its_public_controls_does_not_start_and_is_not_bound_writable(self):
        relay = self.relay(controls=False)
        result = self.inside(relay, '', command=['/bin/true'])
        self.assertEqual(result.returncode, 1)
        self.assertIn('controls', result.stderr)
        self.assertIn(str(relay / 'controls'), result.stderr)

    def test_a_session_without_a_role_or_a_controls_path_does_not_start(self):
        relay = self.relay()
        result = self.inside(relay, '', command=['/bin/true'], role='')
        self.assertEqual(result.returncode, 1)
        self.assertIn('AGENT_PAIR_ROLE', result.stderr)
        relay_two = self.scratch / 'relay-two'
        shutil.copytree(relay, relay_two)
        config = json.loads((relay_two / 'config.json').read_text())
        del config['controls']
        (relay_two / 'config.json').write_text(json.dumps(config))
        result = self.inside(relay_two, '', command=['/bin/true'])
        self.assertEqual(result.returncode, 1)
        self.assertIn('controls', result.stderr)

    def test_a_controls_path_that_would_cover_the_system_or_the_project_is_refused(self):
        for bad in ('/usr/lib/python3', '/etc/ssl', '/run/ocsb', '/opt/sandbox/x', '/proc/1', 'relative/path',
                    self.ROOT, self.ROOT + '/inside', str(Path(self.ROOT).parent)):
            relay = self.scratch / f'relay-{abs(hash(bad))}'
            relay.mkdir()
            build_controls().render_session('pair', relay / 'controls')
            (relay / 'config.json').write_text(json.dumps({'shape': 'pair', 'protocol': 4, 'controls': bad}))
            result = self.inside(relay, '', command=['/bin/true'])
            with self.subTest(path=bad):
                self.assertEqual(result.returncode, 1, result.stdout)
                self.assertIn('cannot be shown', result.stderr)

    def test_a_damaged_config_beside_a_version_4_journal_is_still_sealed(self):
        relay = self.relay()
        (relay / 'config.json').write_text('{ not json')
        result = self.inside(relay, '', command=['/bin/true'])
        self.assertEqual(result.returncode, 1)         # sealed, and the config cannot say where its controls go
        self.assertIn('config', result.stderr)

    def test_earlier_protocols_keep_the_writable_folder_the_hook_and_the_plain_binary(self):
        for protocol, shape in ((None, 'pair'), (3, 'four'), (2, 'four'), (None, 'four'), ('3', 'four')):
            relay = self.relay(protocol=protocol, controls=False, journal='journal.db', shape=shape)
            script = ('import os,sys\nbase=sys.argv[1]\nopen(base+"/written-inside","w").write("x")\n'
                      'print(os.path.exists(base+"/journal.db"), os.environ.get("AGENT_PAIR_DIR")==base,'
                      ' os.environ.get("AGENT_PAIR_BIN"), os.path.exists("/opt/sandbox/agent-pair-hook"))')
            result = self.inside(relay, script, str(relay))
            with self.subTest(protocol=protocol, shape=shape):
                self.assertEqual(result.returncode, 0, result.stderr)
                self.assertEqual(result.stdout.split(), ['True', 'True', str(self.standin), 'False'])
                self.assertEqual((relay / 'written-inside').read_text(), 'x')
            shutil.rmtree(relay)

    def test_no_config_and_nothing_of_version_4_is_a_pair_of_an_earlier_relay(self):
        relay = self.relay(controls=False, journal=None)
        (relay / 'config.json').unlink()
        result = self.inside(relay, 'import os\nopen(os.environ["AGENT_PAIR_DIR"]+"/w","w").write("x")\nprint("ok")')
        self.assertEqual(result.stdout.strip(), 'ok', result.stderr)

    def test_the_sealed_command_never_names_the_relay_folder_except_as_the_copys_source(self):
        relay = self.relay()
        sealed = box.sealed_session({'AGENT_PAIR_DIR': str(relay), 'AGENT_PAIR_ROLE': 'coder'}, [Path(self.ROOT)], [])
        socket_dir = Path(tempfile.mkdtemp(dir=self.scratch))
        args = box.sandbox_command([Path(self.ROOT)], Path(self.ROOT), socket_dir, ['true'],
                                   {'AGENT_PAIR_DIR': str(relay)}, (), [], sealed)
        legacy = box.sandbox_command([Path(self.ROOT)], Path(self.ROOT), socket_dir, ['true'], {'AGENT_PAIR_DIR': str(relay)})
        self.assertEqual(args.count(str(relay / 'controls')), 1)
        # Of the relay folder only the copy of the public files and this role's attachment folder: bound at its own path
        # (twice) and named in the environment (once).
        self.assertEqual([a for a in args if str(relay) in a], [str(relay / 'controls')] + [str(relay / 'attachments/coder')] * 3)
        j = args.index(str(relay / 'attachments/coder'))
        self.assertEqual(args[j - 1:j + 2], ['--ro-bind', str(relay / 'attachments/coder'), str(relay / 'attachments/coder')])
        i = args.index(str(relay / 'controls'))
        self.assertEqual(args[i - 1:i + 2], ['--ro-bind', str(relay / 'controls'), str(self.ADVERTISED)])
        self.assertIn('/opt/sandbox/agent-pair-hook', args)
        triples = [legacy[k:k + 3] for k in range(len(legacy) - 2)]
        self.assertIn(['--bind', str(relay), str(relay)], triples)         # an earlier protocol: the folder, writable
        self.assertNotIn('/opt/sandbox/agent-pair-hook', legacy)

    # --- the seal never fails open ----------------------------------------------------------------------------------

    def test_the_sandbox_reads_a_saved_protocol_as_the_relay_does(self):
        # Sealed where the relay runs version 4, left alone where it runs an earlier protocol, and for every other
        # spelling (the relay refuses those) never the legacy bind: sealed, or refused.
        missing = object()
        values = [missing, None, 0, '', 2, 3, '2', '3', 4, '4', '04', '٤', 4.0, 5, '5', 99, 1, '1', 'abc', 'four', '4.0',
                  '-4', '²', True, False, 3.5, [4], {'a': 1}, -1]
        sealed_folder = self.relay(name='with-v4')
        plain_folder = self.relay(controls=False, journal='journal.db', name='plain')
        for shape in ('pair', 'four'):
            for value in values:
                config = {'shape': shape, 'order': ['orchestrator', 'coder'], 'folder': self.ROOT,
                          'controls': str(self.ADVERTISED), 'roles': {}}
                if value is not missing:
                    config['protocol'] = value
                try:
                    key = ap.protocol_of(config)
                    kind = ('sealed' if key in (('pair', 4), ('four', 4)) else
                            'legacy' if key in (('pair', None), ('four', 2), ('four', 3)) else 'unknown')
                except (ValueError, TypeError):
                    kind = 'unknown'            # the relay itself cannot read it
                results = {}
                for folder in (sealed_folder, plain_folder):
                    (folder / 'config.json').write_text(json.dumps(config))
                    try:
                        results[folder.name] = box.sealed_session({'AGENT_PAIR_DIR': str(folder), 'AGENT_PAIR_ROLE': 'coder'},
                                                                  [Path(self.ROOT)], [])
                    except SystemExit as refused:
                        results[folder.name] = refused
                with self.subTest(shape=shape, protocol=value, relay_reads=kind):
                    if kind == 'sealed':
                        self.assertIsInstance(results['with-v4'], box.Sealed)
                    elif kind == 'legacy':
                        self.assertIsNone(results['plain'])
                        self.assertIsInstance(results['with-v4'], SystemExit)    # version 4's files beside an earlier one
                    else:
                        self.assertIsNotNone(results['with-v4'])
                        self.assertIsNotNone(results['plain'])

    def test_a_protocol_written_as_a_string_gets_the_sealed_layout_not_the_writable_folder(self):
        for protocol in ('4', '04', 4.0, '5'):
            relay = self.relay(protocol=protocol)
            script = ('import os,sys\nprint(os.path.exists(sys.argv[1]+"/journal-v4.db"), os.environ.get("AGENT_PAIR_DIR"),'
                      ' os.environ.get("AGENT_PAIR_BIN"), os.path.exists(sys.argv[2]+"/README.md"))')
            result = self.inside(relay, script, str(relay), str(self.ADVERTISED))
            with self.subTest(protocol=protocol):
                self.assertEqual(result.stdout.split(), ['False', 'None', '/opt/sandbox/agent-pair-hook', 'True'], result.stderr)
                found = json.loads(self.inside(relay, FIND_WORDS, self.words['journal'], self.words['event']).stdout)
                self.assertEqual(found, {})
            shutil.rmtree(relay)

    def test_version_4_files_with_a_missing_or_dangling_config_refuse_the_launch(self):
        for artifact in ('journal-v4.db', 'controls', 'attachments'):
            for config in ('missing', 'dangling'):
                relay = self.scratch / f'bare-{artifact}-{config}'
                relay.mkdir()
                (relay / artifact).mkdir() if artifact != 'journal-v4.db' else (relay / artifact).write_text(self.words['journal'])
                if config == 'dangling':
                    (relay / 'config.json').symlink_to(self.scratch / 'nowhere.json')
                result = self.inside(relay, '', command=['/bin/true'])
                with self.subTest(artifact=artifact, config=config):
                    self.assertEqual(result.returncode, 1)
                    self.assertIn('config.json', result.stderr)
                    self.assertIn(artifact, result.stderr)

    def test_version_4_files_beside_an_earlier_protocol_or_a_protocol_nothing_runs_refuse_the_launch(self):
        for protocol in (None, 2, 3, '3', 'abc', [4], True, -1, '²', 1):
            relay = self.relay(protocol=protocol, name=f'odd-{abs(hash(repr(protocol)))}')
            result = self.inside(relay, '', command=['/bin/true'])
            with self.subTest(protocol=protocol):
                self.assertEqual(result.returncode, 1, result.stdout)
                self.assertIn('config.json', result.stderr)
                self.assertIn('protocol', result.stderr)

    def test_a_protocol_nothing_runs_refuses_even_without_version_4_files(self):
        for protocol in ('abc', [4], True, -1, '²', 1, 3.5):
            relay = self.relay(protocol=protocol, controls=False, journal=None, name=f'odd-{abs(hash(repr(protocol)))}')
            result = self.inside(relay, '', command=['/bin/true'])
            with self.subTest(protocol=protocol):
                self.assertEqual(result.returncode, 1, result.stdout)
                self.assertIn('protocol', result.stderr)

    # --- the hook bridge passes only what OpenCode has --------------------------------------------------------------

    def test_the_bridge_passes_only_the_fields_opencode_has_and_never_a_host_path(self):
        relay = self.relay()
        sent = {'hook_event_name': 'Stop', 'session_id': 's1', 'model': 'm1', 'last_assistant_message': 'done',
                'prompt': 'hello', 'source': 'startup', 'error': 'rate_limit', 'error_details': 'slow down',
                'prompt_id': 'p-9', 'turn_id': 't-9', 'heartbeat': False}
        extra = {'transcript_path': '/etc/hostname', 'agent_id': 'helper',
                 'reason': 'x', 'effort': 'high', 'background_tasks': [1], 'session_crons': ['c'], 'role': 'orchestrator',
                 'file': '/etc/hosts'}
        script = ('import os,subprocess,sys\nout=subprocess.run([os.environ["AGENT_PAIR_BIN"],"hook"],input=sys.argv[1],'
                  'capture_output=True,text=True)\nprint(out.returncode)')
        result = self.inside(relay, script, json.dumps({**sent, **extra}))
        self.assertEqual(result.stdout.strip(), '0', result.stderr)
        records = [json.loads(line) for line in (relay / 'standin-record.jsonl').read_text().splitlines()]
        self.assertEqual(len(records), 1)
        self.assertEqual(json.loads(records[0]['stdin']), sent)      # nothing of `extra` reached the host

    def test_an_event_the_plugin_never_sends_or_a_field_that_is_not_text_does_not_reach_the_host(self):
        self.assertEqual(sorted(box.OPENCODE_HOOK_EVENTS),
                         ['Interrupt', 'PostToolUse', 'SessionStart', 'Stop', 'StopFailure', 'UserPromptSubmit'])
        for name in ('Exited', 'UrgentRead', 'SubagentStop', 'PreToolUse', '', None, 7, ['Stop']):
            self.assertIsNone(box.bridge_event({'hook_event_name': name, 'prompt': 'x'}), name)
        self.assertIsNone(box.bridge_event({'prompt': 'no event name'}))
        kept = box.bridge_event({'hook_event_name': 'UserPromptSubmit', 'prompt': {'a': 1}, 'model': 5, 'session_id': 's',
                                 'last_assistant_message': ['x'], 'source': None, 'error': True})
        self.assertEqual(kept, {'hook_event_name': 'UserPromptSubmit', 'session_id': 's'})
        self.assertEqual(set(box.OPENCODE_HOOK_FIELDS), {'hook_event_name', 'session_id', 'prompt', 'last_assistant_message',
                                                         'model', 'source', 'error', 'error_details'})
        self.assertEqual((set(box.OPENCODE_HOOK_IDS), box.HOOK_ID_LIMIT, set(box.OPENCODE_HOOK_FLAGS)),
                         ({'turn_id', 'prompt_id'}, 200, {'heartbeat'}))

    def test_the_turn_ids_and_the_heartbeat_mark_pass_with_their_types_and_nothing_else_does(self):
        base = {'hook_event_name': 'PostToolUse', 'session_id': 's1'}
        passed = box.bridge_event({**base, 'turn_id': 't-1', 'prompt_id': 'p-1', 'heartbeat': True})
        self.assertEqual(passed, {**base, 'turn_id': 't-1', 'prompt_id': 'p-1', 'heartbeat': True})
        self.assertIs(box.bridge_event({**base, 'heartbeat': False})['heartbeat'], False)     # a mark that says "not one"
        longest = 'x' * box.HOOK_ID_LIMIT
        self.assertEqual(box.bridge_event({**base, 'turn_id': longest, 'prompt_id': longest}),
                         {**base, 'turn_id': longest, 'prompt_id': longest})
        for wrong in ({'turn_id': 7}, {'turn_id': ['t']}, {'turn_id': None}, {'turn_id': {'a': 1}}, {'turn_id': True},
                      {'prompt_id': 7.5}, {'prompt_id': ['p']}, {'prompt_id': False},
                      {'turn_id': 'x' * (box.HOOK_ID_LIMIT + 1)}, {'prompt_id': 'x' * 5000}, {'turn_id': ''},
                      {'heartbeat': 'true'}, {'heartbeat': 1}, {'heartbeat': 0}, {'heartbeat': None}, {'heartbeat': ['x']}):
            with self.subTest(wrong=repr(wrong)[:40]):
                self.assertEqual(box.bridge_event({**base, **wrong}), base)
        for locator in ({'transcript_path': '/etc/hostname'}, {'agent_id': 'helper'}, {'file': '/etc/hosts'}, {'role': 'x'}):
            self.assertEqual(box.bridge_event({**base, 'turn_id': 't', **locator}), {**base, 'turn_id': 't'})

    # --- long messages: a read-only folder for this role only ------------------------------------------------------

    def attachments(self, relay, **roles):
        """Attachment folders the way the relay leaves them: a long message per role, each file read-only."""
        for role, text in roles.items():
            folder = relay / 'attachments' / role
            folder.mkdir(parents=True)
            (folder / 'msg-1.md').write_text(text)
            (folder / 'msg-1.md').chmod(0o444)

    def test_a_marker_at_the_end_of_a_long_message_is_readable_by_its_recipient_only(self):
        relay = self.relay()
        end = f'END-OF-LONG-{os.urandom(5).hex()}'
        other = f'OTHER-ROLES-LONG-{os.urandom(5).hex()}'
        self.attachments(relay, coder='x' * 300_000 + end, orchestrator='y' * 1000 + other)
        script = ('import json,os,sys\nbase=sys.argv[1]\nout={}\n'
                  'out["end"]=open(base+"/attachments/coder/msg-1.md").read()[-len(sys.argv[2]):]\n'
                  'out["relay"]=sorted(os.listdir(base))\nout["attachments"]=sorted(os.listdir(base+"/attachments"))\n'
                  'out["other"]=os.path.exists(base+"/attachments/orchestrator")\n'
                  'out["private"]=[n for n in ("journal-v4.db","events","config.json","status.json","conversation.md","controls")'
                  ' if os.path.exists(base+"/"+n)]\nprint(json.dumps(out))')
        result = self.inside(relay, script, str(relay), end)
        self.assertEqual(json.loads(result.stdout), {'end': end, 'relay': ['attachments'], 'attachments': ['coder'],
                                                     'other': False, 'private': []}, result.stderr)
        found = json.loads(self.inside(relay, FIND_WORDS, other, self.words['journal'], self.words['event']).stdout)
        self.assertEqual(found, {})
        mine = json.loads(self.inside(relay, FIND_WORDS, end).stdout)
        self.assertEqual(list(mine), [end])
        theirs = json.loads(self.inside(relay, FIND_WORDS, other, role='orchestrator').stdout)
        self.assertEqual(list(theirs), [other])        # the orchestrator's sandbox reads its own, as the same rule

    def test_the_attachment_folder_is_read_only_and_follows_the_relay_while_the_sandbox_runs(self):
        import subprocess
        import time
        if BWRAP_PROBLEM:
            self.skipTest(BWRAP_PROBLEM)
        relay = self.relay()
        self.attachments(relay, coder='first')
        late = f'LATE-{os.urandom(5).hex()}'
        script = ('import os,sys,time\nbase=sys.argv[1]+"/attachments/coder"\nout=[]\n'
                  'for label,act in (("write",lambda: open(base+"/msg-1.md","a").write("x")),\n'
                  ' ("create",lambda: open(base+"/new.md","w").close()),\n'
                  ' ("unlink",lambda: os.unlink(base+"/msg-1.md")),\n'
                  ' ("mkdir",lambda: os.mkdir(base+"/more"))):\n'
                  '  try: act(); out.append("DID "+label)\n'
                  '  except OSError as error: out.append(label+":"+str(error.errno))\n'
                  'print(" ".join(out), flush=True)\n'
                  'for _ in range(100):\n'
                  '  if os.path.exists(base+"/msg-2.md"): print(open(base+"/msg-2.md").read()); break\n'
                  '  time.sleep(0.1)')
        for path in (relay / 'attachments/coder/msg-1.md',):
            path.chmod(0o666)       # the mount refuses on its own, whatever the file's mode
        environment = dict(os.environ, AGENT_PAIR_DIR=str(relay), AGENT_PAIR_ROLE='coder', AGENT_PAIR_BIN=str(self.standin))
        child = subprocess.Popen([str(Path.home() / '.local/bin/opencode-sandbox'), '--roots', self.ROOT, '--cwd', self.ROOT,
                                  '--', '/usr/bin/python3', '-c', script, str(relay)], stdout=subprocess.PIPE,
                                 stderr=subprocess.PIPE, text=True, env=environment)
        self.addCleanup(child.kill)
        deadline = time.monotonic() + 30
        while child.stdout.readline().strip() == '' and time.monotonic() < deadline:
            pass                    # the first line is out: the sandbox is up and has tried its writes
        (relay / 'attachments/coder/msg-2.md').write_text(late)
        out, err = child.communicate(timeout=60)
        self.assertIn(late, out, err)

    def test_the_attachment_folder_is_made_for_this_role_only_when_it_is_not_there_yet(self):
        relay = self.relay()
        self.assertFalse((relay / 'attachments').exists())
        result = self.inside(relay, 'import os,sys\nprint(sorted(os.listdir(sys.argv[1]+"/attachments")))', str(relay))
        self.assertEqual(result.stdout.strip(), "['coder']", result.stderr)
        self.assertEqual(sorted(p.name for p in (relay / 'attachments').iterdir()), ['coder'])
        self.assertEqual((relay / 'attachments/coder').stat().st_mode & 0o777, 0o700)

    def test_a_symlinked_attachment_folder_refuses_the_launch(self):
        relay = self.relay()
        elsewhere = self.scratch / 'elsewhere'
        elsewhere.mkdir()
        (relay / 'attachments').mkdir()
        (relay / 'attachments/coder').symlink_to(elsewhere)
        result = self.inside(relay, '', command=['/bin/true'])
        self.assertEqual(result.returncode, 1)
        self.assertIn('attachments', result.stderr)

    def test_sandbox_info_names_the_attachment_folder(self):
        relay = self.relay()
        self.attachments(relay, coder='long')
        folder = relay / 'attachments/coder'
        result = self.inside(relay, '', command=['/bin/bash', '-c', f'sandbox-info {folder}/msg-1.md; sandbox-info'])
        lines = result.stdout.splitlines()
        self.assertIn('long messages the relay left for you', lines[0])
        self.assertIn('READ them but not change them', lines[0])
        self.assertIn(f'  Long messages for you, readable but NOT writable: {folder}', lines)

    # --- the project's .scratch folder is empty in every sandbox ----------------------------------------------------

    def project(self, scratch=True):
        folder = self.scratch / 'project'
        folder.mkdir()
        (folder / 'visible.txt').write_text('visible')
        if scratch:
            (folder / '.scratch').mkdir()
            (folder / '.scratch/private-evidence.txt').write_text(self.words['status'])
            (folder / '.scratch/trials').mkdir()
            (folder / '.scratch/trials/run.md').write_text(self.words['event'])
        return folder

    def test_a_projects_scratch_folder_is_an_empty_read_only_folder_in_a_sealed_sandbox(self):
        project = self.project()
        relay = self.relay()
        script = ('import json,os,sys\nbase=sys.argv[1]+"/.scratch"\nout={"listing": sorted(os.listdir(base))}\n'
                  'for label,act in (("create",lambda: open(base+"/new","w").close()),\n'
                  ' ("mkdir",lambda: os.mkdir(base+"/d"))):\n'
                  '  try: act(); out[label]="DID"\n'
                  '  except OSError as error: out[label]=error.errno\n'
                  'out["visible"]=open(sys.argv[1]+"/visible.txt").read()\nprint(json.dumps(out))')
        result = self.inside(relay, script, str(project), roots=str(project))
        self.assertEqual(json.loads(result.stdout), {'listing': [], 'create': 30, 'mkdir': 30, 'visible': 'visible'}, result.stderr)
        found = json.loads(self.inside(relay, FIND_WORDS, self.words['status'], self.words['event'], roots=str(project)).stdout)
        self.assertEqual(found, {})
        self.assertEqual(sorted(p.name for p in (project / '.scratch').iterdir()), ['private-evidence.txt', 'trials'])  # host untouched

    def test_a_project_without_a_scratch_folder_is_left_exactly_as_it_is(self):
        project = self.project(scratch=False)
        relay = self.relay()
        result = self.inside(relay, 'import os,sys\nprint(os.path.exists(sys.argv[1]+"/.scratch"))', str(project), roots=str(project))
        self.assertEqual(result.stdout.strip(), 'False', result.stderr)
        self.assertEqual(sorted(p.name for p in project.iterdir()), ['visible.txt'])       # no folder made on the host

    def test_the_mask_adds_exactly_four_arguments_and_nothing_else_changes(self):
        project = self.project()
        socket_dir = Path(tempfile.mkdtemp(dir=self.scratch))
        masked = box.sandbox_command([project], project, socket_dir, ['true'], {})
        extra = ['--tmpfs', str(project / '.scratch'), '--remount-ro', str(project / '.scratch')]
        shutil.rmtree(project / '.scratch')
        base = box.sandbox_command([project], project, socket_dir, ['true'], {})       # the same, with no .scratch there
        at = next(i for i in range(len(masked)) if masked[i:i + 4] == extra)
        self.assertEqual(masked[:at] + masked[at + 4:], base)
        self.assertEqual(masked[at - 3:at], ['--bind', str(project), str(project)])    # straight after the project's bind

    def test_a_scratch_link_into_the_project_is_masked_where_it_leads_and_a_file_is_left_alone(self):
        def tmpfs_folders(args):
            return [args[i + 1] for i in range(len(args) - 1) if args[i] == '--tmpfs']

        project = self.project(scratch=False)
        socket_dir = Path(tempfile.mkdtemp(dir=self.scratch))
        base = tmpfs_folders(box.sandbox_command([project], project, socket_dir, ['true'], {}))
        (project / 'hidden-dir').mkdir()
        (project / '.scratch').symlink_to('hidden-dir')
        args = box.sandbox_command([project], project, socket_dir, ['true'], {})
        self.assertEqual(tmpfs_folders(args), base + [str(project / 'hidden-dir')])
        self.assertIn(['--remount-ro', str(project / 'hidden-dir')], [args[i:i + 2] for i in range(len(args) - 1)])
        (project / '.scratch').unlink()
        (project / '.scratch').write_text('a file, not a folder')
        self.assertEqual(tmpfs_folders(box.sandbox_command([project], project, socket_dir, ['true'], {})), base)
        (project / '.scratch').unlink()
        (project / '.scratch').symlink_to(self.scratch)          # a link that leads out of the project: dead in there
        self.assertEqual(tmpfs_folders(box.sandbox_command([project], project, socket_dir, ['true'], {})), base)


class HookServer(unittest.TestCase):
    """The host side of a sealed session's hook socket, with the real hook (a relay of an earlier protocol, whose
    folder the real program accepts, so the whole path can be seen once)."""

    def setUp(self):
        self.scratch = Path(tempfile.mkdtemp(prefix='hook-server-'))
        self.addCleanup(shutil.rmtree, self.scratch, True)
        self.relay = self.scratch / 'relay'
        self.relay.mkdir()
        self.socket = self.scratch / 'hook.sock'

    def serve(self, program=None, role='coder'):
        server = box.HookServer(self.socket, str(program or PAIR), str(self.relay), role)
        server.start()
        self.addCleanup(server.stop)
        return server

    def send(self, data):
        import socket
        client = socket.socket(socket.AF_UNIX)
        client.settimeout(30)
        client.connect(str(self.socket))
        client.sendall(data if isinstance(data, bytes) else data.encode())
        client.shutdown(socket.SHUT_WR)
        reply = b''
        while chunk := client.recv(65536):
            reply += chunk
        client.close()
        return reply

    def test_the_real_hook_files_the_event_under_the_fixed_role(self):
        self.serve()
        self.send(json.dumps({'hook_event_name': 'UserPromptSubmit', 'prompt': 'hello', 'session_id': 's1'}))
        events = sorted((self.relay / 'events').glob('*.json'))
        self.assertEqual(len(events), 1, list(self.relay.iterdir()))
        self.assertTrue(events[0].name.endswith('-coder.json'))
        self.assertEqual(json.loads(events[0].read_text())['role'], 'coder')

    def test_a_forged_role_in_the_payload_changes_nothing(self):
        self.serve()
        self.send(json.dumps({'hook_event_name': 'Stop', 'role': 'orchestrator', 'last_assistant_message': 'x'}))
        files = sorted(p.name for p in (self.relay / 'events').glob('*.json'))
        self.assertEqual(len(files), 1)
        self.assertTrue(files[0].endswith('-coder.json'), files)
        self.assertEqual(json.loads((self.relay / 'events' / files[0]).read_text())['role'], 'coder')

    def test_input_that_is_not_a_json_object_or_is_too_large_runs_nothing(self):
        self.serve()
        for data in (b'not json', b'[1, 2]', b'', b'{"hook_event_name": "Stop", "pad": "' + b'x' * (box.HOOK_LIMIT + 10) + b'"}'):
            self.assertEqual(self.send(data), b'')
        self.assertFalse((self.relay / 'events').exists())

    def test_a_program_that_hangs_is_cut_off_and_answers_nothing(self):
        slow = self.scratch / 'slow'
        slow.write_text(f'#!{sys.executable}\nimport time\ntime.sleep(60)\n')
        slow.chmod(0o755)
        old = box.HOOK_SECONDS
        box.HOOK_SECONDS = 1
        self.addCleanup(setattr, box, 'HOOK_SECONDS', old)
        self.serve(slow)
        self.assertEqual(self.send('{"hook_event_name": "Stop"}'), b'')

    def test_the_socket_is_private(self):
        self.serve()
        self.assertEqual(self.socket.stat().st_mode & 0o777, 0o600)

    def test_a_host_file_locator_in_the_payload_never_reaches_the_event(self):
        self.serve()
        locator = self.scratch / 'host-transcript.jsonl'
        locator.write_text('a file on the host the relay must never open for OpenCode\n')
        self.send(json.dumps({'hook_event_name': 'Stop', 'last_assistant_message': 'all done', 'transcript_path': str(locator),
                              'prompt_id': 'p-1', 'turn_id': 't-1', 'agent_id': 'helper', 'effort': 'high', 'reason': 'r',
                              'background_tasks': [1], 'session_crons': ['c']}))
        files = sorted((self.relay / 'events').glob('*.json'))
        self.assertEqual(len(files), 1)        # agent_id would have made the real hook ignore it: it was dropped first
        event = json.loads(files[0].read_text())
        # The turn and prompt ids are a member's own to give; the locator and the rest are not passed.
        self.assertEqual(sorted(event), ['hook_event_name', 'last_assistant_message', 'prompt_id', 'role', 'time', 'turn_id'])
        self.assertEqual((event['turn_id'], event['prompt_id']), ('t-1', 'p-1'))
        self.assertNotIn(str(locator), files[0].read_text())

    def test_a_heartbeat_hands_nothing_over_and_the_same_event_without_the_mark_does(self):
        # Version 4's own hook, end to end through the bridge: an urgent offer bound to session s1 and turn t1 is claimed
        # by a tool hook of that turn, and by no heartbeat (which nobody reads the answer of).
        (self.relay / 'config.json').write_text(json.dumps({'shape': 'pair', 'protocol': 4}))
        offered = self.relay / 'urgent/coder'
        offered.mkdir(parents=True)
        (offered / 'u1.md').write_text('URGENT-TEXT')
        (offered / 'u1.json').write_text(json.dumps({'session': 's1', 'turn_id': 't1'}))
        self.serve()
        tool = {'hook_event_name': 'PostToolUse', 'session_id': 's1', 'turn_id': 't1'}
        self.assertEqual(self.send(json.dumps({**tool, 'heartbeat': True})), b'')        # the mark reached the hook
        self.assertEqual(self.send(json.dumps({**tool, 'turn_id': 't2'})), b'')           # another turn's tool hook
        self.assertEqual(self.send(json.dumps({**tool, 'turn_id': 7})), b'')              # a turn id of the wrong type is gone
        self.assertTrue((offered / 'u1.md').exists())                                      # nobody claimed it
        # A string is not the mark: dropped by the bridge, the hook sees an ordinary tool hook of the offered turn, whose
        # turn id reached it with its type.
        reply = json.loads(self.send(json.dumps({**tool, 'heartbeat': 'true'})))
        self.assertEqual(reply['hookSpecificOutput']['additionalContext'], 'URGENT-TEXT')
        self.assertTrue((offered / 'u1.read').exists())
        self.assertFalse((offered / 'u1.md').exists())

    def test_events_only_the_relay_itself_writes_run_nothing(self):
        self.serve()
        for name in ('Exited', 'UrgentRead', 'SubagentStop'):
            self.assertEqual(self.send(json.dumps({'hook_event_name': name, 'returncode': 0, 'file': '/etc/hosts'})), b'')
        self.assertFalse((self.relay / 'events').exists())


class Proxy(unittest.TestCase):
    """The allow-list proxy, driven directly over its unix socket."""

    def ask(self, proxy_socket, request):
        import socket
        client = socket.socket(socket.AF_UNIX)
        client.settimeout(20)
        client.connect(str(proxy_socket))
        client.sendall(request.encode())
        reply = client.recv(2000).decode('latin-1')
        client.close()
        return reply.split('\r\n', 1)[0]

    def run_proxy(self, allowed):
        import shutil
        directory = Path(tempfile.mkdtemp(prefix='ocsb-test-'))
        self.addCleanup(shutil.rmtree, directory, True)
        proxy = box.Proxy(directory / 'p.sock', allowed)
        proxy.start()
        self.addCleanup(proxy.stop)
        return directory / 'p.sock'

    def test_allow_file_parsing_and_matching(self):
        path = Path(tempfile.mkdtemp()) / 'allowed'
        path.write_text('# comment\nopencode.ai  # trailing\n\nExample.COM.\n')
        names = box.allowed_hosts(path)
        self.assertEqual(names, ['opencode.ai', 'example.com'])
        self.assertTrue(box.host_allowed('models.opencode.ai', names))
        self.assertTrue(box.host_allowed('example.com', names))
        self.assertFalse(box.host_allowed('evilopencode.ai', names))
        self.assertFalse(box.host_allowed('opencode.ai.evil.com', names))

    def test_missing_allow_file_falls_back_to_the_default(self):
        self.assertEqual(box.allowed_hosts('/nonexistent/allowed'), box.DEFAULT_ALLOWED)

    def test_blocks_everything_not_listed_and_every_odd_request(self):
        sock = self.run_proxy(lambda: ['opencode.ai'])
        for request, code in (('CONNECT example.com:443 HTTP/1.1\r\n\r\n', '403'),
                              ('CONNECT 1.1.1.1:443 HTTP/1.1\r\n\r\n', '403'),
                              ('CONNECT [::1]:443 HTTP/1.1\r\n\r\n', '403'),
                              ('CONNECT opencode.ai:22 HTTP/1.1\r\n\r\n', '403'),
                              ('CONNECT opencode.ai:80 HTTP/1.1\r\n\r\n', '403'),
                              ('GET http://opencode.ai/ HTTP/1.1\r\n\r\n', '405')):
            self.assertIn(code, self.ask(sock, request), request)

    def test_a_name_that_points_at_a_private_address_is_refused(self):
        sock = self.run_proxy(lambda: ['localhost'])
        self.assertIn('403', self.ask(sock, 'CONNECT localhost:443 HTTP/1.1\r\n\r\n'))

    @unittest.skipUnless(os.environ.get('WORKBENCH_ONLINE'), 'connects to opencode.ai; set WORKBENCH_ONLINE=1')
    def test_the_allow_list_is_read_again_for_every_connection(self):
        listed = []
        sock = self.run_proxy(lambda: list(listed))
        self.assertIn('403', self.ask(sock, 'CONNECT opencode.ai:443 HTTP/1.1\r\n\r\n'))
        listed.append('opencode.ai')
        try:
            reply = self.ask(sock, 'CONNECT opencode.ai:443 HTTP/1.1\r\n\r\n')
        except OSError:
            self.skipTest('no network')
        if '502' in reply:
            self.skipTest('no network')
        self.assertIn('200', reply)


class Screens(unittest.TestCase):
    def test_busy_screen_words(self):
        for line in ('⬝⬝⬝■  esc interrupt', 'esc to interrupt', '✢ Scampering… (27m 59s)', '• Working (3s • esc to interrupt)'):
            self.assertTrue(ap.BUSY_SCREEN.search(line), line)
        self.assertFalse(ap.BUSY_SCREEN.search('tab agents  ctrl+p commands'))


if __name__ == '__main__':
    unittest.main(verbosity=1)
