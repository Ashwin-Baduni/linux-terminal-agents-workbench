#!/usr/bin/env python3
"""The boundary check (tools/ci/check_boundaries.py): on a small made-up repository it finds each kind of wrong edge,
and on this checkout it finds no failure (every known wrong edge is an [[exception]] in manifests/architecture.toml).

Reads files only (no staged home is needed). Run: tests/run.py repo, or this file directly."""
from pathlib import Path
import sys
import tempfile
import textwrap
import unittest

REPO = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(REPO))
sys.path.insert(0, str(REPO / 'tools/ci'))
import architecture  # noqa: E402
import check_boundaries  # noqa: E402
from installer.manifest import load as load_manifest  # noqa: E402

COMPONENTS = '''
format = 1
default = ["base", "app", "top"]
[supported]
os = "ubuntu"
[component.base]
requires = []
[component.app]
requires = []
[component.top]
requires = []
'''
FILES = '''
format = 1
[[file]]
component = "base"
source = "payload/base/colours.py"
target = ".local/share/base/colours.py"
[[file]]
component = "app"
source = "payload/app/app.py"
target = ".local/share/app/app.py"
[[file]]
component = "app"
source = "payload/app/bin/app"
target = ".local/bin/app"
[[file]]
component = "top"
source = "payload/top/bin/top"
target = ".local/bin/top"
'''
ARCHITECTURE = '''
format = 1
[component.colours]
install = "base"
layer = 0
paths = ["payload/base/**"]
tests = []
modules = ["payload/base/colours.py"]
uses = {}
[component.app]
install = "app"
layer = 1
paths = ["payload/app/**"]
tests = []
uses = { colours = "import" }
[component.top]
install = "top"
layer = 2
paths = ["payload/top/**"]
tests = []
uses = { app = "cli" }
contracts = { app = "tests/x.py" }
[component.tools]
install = ""
paths = ["installer/**", "manifests/**", "tests/**"]
tests = []
uses = {}
'''
SOURCES = {name: textwrap.dedent(text).lstrip('\n') for name, text in {
    'payload/base/colours.py': '''
        """The colours. (A docstring that names ~/.local/bin/top is not an edge.)"""
        # Nor is a comment naming ~/.local/bin/app.
        BLUE = 1
        ''',
    'payload/app/app.py': '''
        import importlib.util
        from pathlib import Path


        def colours():
            path = Path.home() / '.local/share/base/colours.py'
            spec = importlib.util.spec_from_file_location('colours', path)
            return spec
        ''',
    'payload/app/bin/app': '''
        #!/usr/bin/python3
        print('app')
        ''',
    'payload/top/bin/top': '''
        #!/usr/bin/python3
        import subprocess
        from pathlib import Path
        subprocess.run([str(Path.home() / '.local/bin/app')])
        ''',
    'installer/__init__.py': '',
}.items()}


class Fixture:
    """A made-up repository in a temporary folder; write() adds or replaces a file before check()."""

    def __init__(self):
        self.folder = tempfile.TemporaryDirectory(prefix='boundaries-')
        self.root = Path(self.folder.name)
        self.write('manifests/components.toml', COMPONENTS)
        self.write('manifests/files.toml', FILES)
        self.write('manifests/architecture.toml', ARCHITECTURE)
        for name, text in SOURCES.items():
            self.write(name, text)

    def write(self, name, text):
        path = self.root / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text)

    def check(self):
        files = sorted(str(p.relative_to(self.root)) for p in self.root.rglob('*') if p.is_file())
        verdicts, findings = check_boundaries.check(self.root, files=files, arch=architecture.load(self.root),
                                                    manifest=load_manifest(self.root))
        self.verdicts, self.findings = verdicts, findings
        return ([f'{e.source}->{e.target} ({e.kind}): {why}' for level, e, why in verdicts if level == 'FAIL']
                + [f.text for f in findings if f.level == 'FAIL'])

    def warnings(self):
        return [f.text for f in self.findings if f.level == 'WARN']

    def close(self):
        self.folder.cleanup()


class MadeUpRepository(unittest.TestCase):
    def setUp(self):
        self.fixture = Fixture()
        self.addCleanup(self.fixture.close)

    def test_the_clean_fixture_passes_and_sees_its_two_edges(self):
        self.assertEqual(self.fixture.check(), [])
        seen = {(e.source, e.target, e.kind) for _, e, _ in self.fixture.verdicts}
        self.assertEqual(seen, {('app', 'colours', 'import'), ('top', 'app', 'cli')})

    def test_docstrings_and_comments_are_not_edges(self):
        self.fixture.check()
        self.assertFalse([e for _, e, _ in self.fixture.verdicts if e.source == 'colours'])

    def test_an_undeclared_command_fails(self):
        self.fixture.write('payload/app/app.py', SOURCES['payload/app/app.py'] + "\nTOP = '~/.local/bin/top'\n")
        self.assertEqual(self.fixture.check(), ['app->top (cli): undeclared cli edge (add it to component app uses)'])

    def test_a_forbidden_import_upward_fails(self):
        self.fixture.write('payload/base/colours.py', 'import importlib.util\n'
                           "SPEC = importlib.util.spec_from_file_location('app', '/home/x/.local/share/app/app.py')\n")
        self.assertEqual(self.fixture.check(), [
            'colours->app (import): undeclared import edge (add it to component colours uses); imports from layer 1 '
            "into layer 0 (only lower layers); loads payload/app/app.py, which is not one of app's public modules"])

    def test_a_declared_import_of_a_private_file_fails_until_it_is_an_exception(self):
        self.fixture.write('manifests/architecture.toml', ARCHITECTURE.replace('uses = { app = "cli" }',
                                                                              'uses = { app = "cli+import" }'))
        self.fixture.write('payload/top/bin/top', SOURCES['payload/top/bin/top'] + (
            "import runpy\nrunpy.run_path(str(Path.home() / '.local/share/app/app.py'))\n"))
        self.assertEqual(self.fixture.check(), [
            "top->app (import): loads payload/app/app.py, which is not one of app's public modules"])
        self.fixture.write('manifests/architecture.toml', ARCHITECTURE.replace('uses = { app = "cli" }', 'uses = { app = "cli+import" }')
                           + '[[exception]]\nid = "X1"\nfrom = "top"\nto = "app"\nkind = "import"\nwhere = "payload/top/"\n'
                           'reason = "a test"\nuntil = "never"\n')
        self.assertEqual(self.fixture.check(), [])
        self.assertEqual([why for level, _, why in self.fixture.verdicts if level == 'EXCEPTED'], ['X1: a test'])

    def test_payload_importing_test_code_fails(self):
        self.fixture.write('payload/app/app.py', 'import support\n')
        self.assertIn('payload/app/app.py:1: payload imports support (installer, scripts and tests are never imported by '
                      'the payload)', self.fixture.check())

    def test_the_installer_importing_payload_fails(self):
        self.fixture.write('installer/plan.py', 'import colours\n')
        self.assertIn('installer/plan.py:1: the installer imports payload module colours (it reads the payload as data '
                      'only)', self.fixture.check())

    def test_a_command_no_component_ships_fails(self):
        self.fixture.write('payload/app/app.py', "GONE = '~/.local/bin/retired-tool'\n")
        self.assertIn('app->retired-tool (cli): names .local/bin/retired-tool, which no component ships', self.fixture.check())

    def test_a_sys_path_change_outside_a_program_fails(self):
        self.fixture.write('payload/app/app.py', "import sys\nsys.path.insert(0, '/home/x/.local/share/base')\n")
        self.assertIn('payload/app/app.py:2: sys.path is changed in a file that is not a program', self.fixture.check())

    def test_a_declared_edge_the_code_no_longer_shows_is_a_warning(self):
        self.fixture.write('payload/top/bin/top', "#!/usr/bin/python3\nprint('nothing')\n")
        self.assertEqual(self.fixture.check(), [])
        self.assertIn('top declares a cli edge to app that the code does not show (stale, or not visible to a static scan)',
                      self.fixture.warnings())


class Packages(unittest.TestCase):
    """Imports of the two library packages (wb_relay, wb_workspace) are edges like any other: each probe adds one line
    to a copy of this checkout and must fail; the relay's import of the Workspace's public api stays allowed."""
    PROBES = {
        'the Workspace package imports the relay package': ('payload/workspace/lib/wb_workspace/hooks.py',
                                                            'from wb_relay import system as relay_system\n'),
        'the Workspace package imports a relay module inside a function': (
            'payload/workspace/lib/wb_workspace/hooks.py', 'def _probe():\n    import wb_relay.protocol.policy\n'),
        'the Workspace imports the relay command line': ('payload/workspace/lib/wb_workspace/hooks.py', 'import wb_relay.cli\n'),
        'the palette imports the Workspace package': ('payload/workspace/palette.py', 'import wb_workspace.api\n'),
        'the relay imports a private Workspace module': ('payload/agents/lib/wb_relay/panes.py',
                                                         'from wb_workspace import restore\n'),
        'the relay imports Workspace storage': ('payload/agents/lib/wb_relay/system.py', 'from wb_workspace import storage\n'),
        'agent-budget imports the relay package': ('payload/agents/bin/agent-budget', 'import wb_relay\n'),
        'the installer imports the relay runtime': ('installer/engine.py', 'import wb_relay.runtime\n'),
        'control: the palette imports menu.py by name': ('payload/workspace/palette.py', 'import menu\n'),
        'control: the palette names the relay state folder': ('payload/workspace/palette.py',
                                                              "X = '~/.local/state/agent-pair/status.json'\n"),
    }

    @classmethod
    def setUpClass(cls):
        import shutil
        cls.folder = tempfile.TemporaryDirectory(prefix='boundaries-copy-')
        cls.root = Path(cls.folder.name)
        cls.files = architecture.repository_files(REPO)
        for name in cls.files:
            if (REPO / name).is_file():
                (cls.root / name).parent.mkdir(parents=True, exist_ok=True)
                shutil.copy2(REPO / name, cls.root / name)
        cls.arch, cls.manifest = architecture.load(cls.root), load_manifest(cls.root)

    @classmethod
    def tearDownClass(cls):
        cls.folder.cleanup()

    def failures(self):
        verdicts, findings = check_boundaries.check(self.root, files=self.files, arch=self.arch, manifest=self.manifest)
        return ([f'{e.source}->{e.target} ({e.kind}) at {e.where}: {why}' for level, e, why in verdicts if level == 'FAIL']
                + [f.text for f in findings if f.level == 'FAIL']), [f.text for f in findings if f.level == 'WARN']

    def test_every_probe_fails_and_the_copy_is_clean_without_one(self):
        clean, warnings = self.failures()
        self.assertEqual(clean, [])
        self.assertFalse([w for w in warnings if 'relay declares a import edge to workspace' in w], warnings)
        for what, (name, line) in self.PROBES.items():
            with self.subTest(what):
                path = self.root / name
                before = path.read_text()
                try:
                    path.write_text(before + '\n' + line)
                    found, _ = self.failures()
                finally:
                    path.write_text(before)
                self.assertTrue(found, what)

    def test_the_relay_may_import_the_workspaces_public_api(self):
        verdicts, _ = check_boundaries.check(self.root, files=self.files, arch=self.arch, manifest=self.manifest)
        allowed = [(level, why) for level, e, why in verdicts
                   if (e.source, e.target, e.kind) == ('relay', 'workspace', 'import')]
        self.assertTrue(allowed)
        self.assertEqual({level for level, _ in allowed}, {'ok'}, allowed)


class ThisCheckout(unittest.TestCase):
    def test_no_failures(self):
        verdicts, findings = check_boundaries.check(REPO)
        failures = [f'{e.source}->{e.target} ({e.kind}) at {e.where}: {why}' for level, e, why in verdicts if level == 'FAIL']
        failures += [f.text for f in findings if f.level == 'FAIL']
        self.assertEqual(failures, [], '\n' + '\n'.join(failures))

    def test_the_known_wrong_edges_are_found_where_the_plan_says(self):
        verdicts, _ = check_boundaries.check(REPO)
        excepted = {(why.split(':')[0], e.where.split(':')[0]) for level, e, why in verdicts if level == 'EXCEPTED'}
        # W1 (the menu loading agent-pair by path for its model lists) is gone: it runs `agent-pair models --json`.
        # W2 (the relay loading workspace.py by path) is gone: it imports wb_workspace.api.
        self.assertEqual(excepted, {('W7', 'payload/workspace/lib/wb_menu/system.py')})


if __name__ == '__main__':
    unittest.main(verbosity=2)
