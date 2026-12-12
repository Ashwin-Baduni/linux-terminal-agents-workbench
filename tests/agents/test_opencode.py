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

STAGE = support.home()
PAIR = STAGE / '.local/bin/agent-pair'
REAL_OPENCODE = STAGE / '.local/opt/opencode/node_modules/.bin/opencode'


def private_folder(test):
    """A folder in the home that is on no public list."""
    folder = Path(tempfile.mkdtemp(prefix='private-project-', dir=STAGE))
    test.addCleanup(shutil.rmtree, folder, ignore_errors=True)
    return folder


def load():
    loader = importlib.machinery.SourceFileLoader('agent_pair_oc', str(PAIR))
    spec = importlib.util.spec_from_loader('agent_pair_oc', loader)
    module = importlib.util.module_from_spec(spec)
    loader.exec_module(module)
    return module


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


@unittest.skipUnless(shutil.which('bwrap'), 'bubblewrap is not installed')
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

    def test_refuses_a_folder_outside_its_roots(self):
        import subprocess
        result = subprocess.run([str(Path.home() / '.local/bin/opencode-sandbox'), '--roots', self.ROOT, '--cwd', str(Path.home()), '--', '/bin/true'],
                                capture_output=True, text=True)
        self.assertNotEqual(result.returncode, 0)
        self.assertIn('not inside --roots', result.stderr)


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
