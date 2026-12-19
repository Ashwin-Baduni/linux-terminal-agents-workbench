#!/usr/bin/env python3
"""The public relay reference files (templates/memory/relay-controls/, installed under ~/ai-memory/relay-controls/) are
exactly what the relay's own code produces: the four-agent version 3 files byte for byte what controls.py writes,
the pair's legacy brief what agent-pair's setup_text() types, and, for version 4, every shape's files byte for byte what
the protocol's controls.files() gives. A change to any generator fails here until scripts/build-relay-controls.py is
run and the new files are checked in, so every text change is deliberate. Version 4 adds the per-session copy that
render_session() writes for the OpenCode sandbox, and the installed references: each of the nine role positions gets its
files, an owner's edit stays, a reinstall changes nothing.

Runs this checkout's code only. The relay's writer is called with a scratch folder, never with its default."""
import importlib.util
import os
from pathlib import Path
import re
import shutil
import stat
import subprocess
import sys
import tempfile
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import support  # noqa: E402
from installer.engine import Options, Run, rollback  # noqa: E402
from installer.manifest import load as load_manifest, problems as manifest_problems  # noqa: E402

support.home()
REPO = support.REPO
OUT = REPO / 'templates/memory/relay-controls'
SCRIPT = REPO / 'scripts/build-relay-controls.py'
LIB = REPO / 'payload/agents/lib'
if str(LIB) not in sys.path:
    sys.path.insert(0, str(LIB))
from wb_relay.protocol import controls as protocol_controls, topology as protocol_topology  # noqa: E402

if not Path(protocol_controls.__file__).resolve().is_relative_to(LIB.resolve()):
    raise RuntimeError(f'the protocol came from {protocol_controls.__file__}, not this checkout')
SHAPES = ('pair', 'three', 'four')   # the production shapes of version 4 (decision: relay-of-three); the protocol's synthetic test topology has no files


def load(name, path):
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


build = load('build_relay_controls', SCRIPT)
words = load('projection_v3_words', REPO / 'payload/agents/v3/words.py')


def tree(folder):
    """{relative path: bytes} of every file below folder."""
    return {str(p.relative_to(folder)): p.read_bytes() for p in sorted(Path(folder).rglob('*')) if p.is_file()}


def scratch(test):
    folder = Path(tempfile.mkdtemp(prefix='controls-projection-'))
    test.addCleanup(shutil.rmtree, folder, ignore_errors=True)
    return folder


def run_script(*args, home=None):
    env = dict(os.environ, **({'HOME': str(home)} if home else {}))
    return subprocess.run([sys.executable, str(SCRIPT), *args], capture_output=True, text=True, env=env)


class Projection(unittest.TestCase):
    def test_a_fresh_render_equals_the_checked_in_files(self):
        rendered = build.render()
        # v3: an index, the relay's README and 16 role files; legacy: 2 briefs; v4: an index, then for the pair its
        # README and 8 role files, for the three theirs and 12, for the four agents theirs and 16.
        self.assertEqual(len(rendered), 20 + 1 + 9 + 13 + 17)
        self.assertEqual({name: text.encode() for name, text in rendered.items()}, tree(OUT))
        out = scratch(self) / 'out'
        result = run_script('--out', str(out))
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertEqual(tree(out), tree(OUT))
        check = run_script('--check')
        self.assertEqual(check.returncode, 0, check.stdout + check.stderr)

    def test_the_v3_files_are_what_the_relay_itself_writes(self):
        controls = build.load_controls()
        out = scratch(self) / 'written-by-the-relay'
        changed = controls.write(out)      # an explicit scratch folder: never the writer's default
        self.assertEqual(len(changed), 17)
        written = tree(out)
        published = {name.removeprefix('v3/four/'): data for name, data in tree(OUT).items()
                     if name.startswith('v3/four/')}
        self.assertEqual(written, published, 'the same files in the same layout as the relay writes them')

    def test_every_folder_and_file_a_readme_names_is_where_it_says(self):
        # A README's paths are relative to its own folder (once the relay's README sat a level above the role folders
        # it names). A bare file name in the relay's README is a file every role folder holds.
        readmes = sorted(OUT.rglob('README.md'))
        self.assertEqual([str(p.relative_to(OUT)) for p in readmes],
                         ['v3/README.md', 'v3/four/README.md', 'v4/README.md', 'v4/four/README.md', 'v4/pair/README.md',
                          'v4/three/README.md'])
        for readme in [p for p in readmes if 'v4' not in p.parts]:     # version 4's are checked in Version4
            named = re.findall(r'`([\w./-]+)`', readme.read_text())
            folders = [name for name in named if name.endswith('/')]
            paths = [name for name in named if name.endswith('.md') and '/' in name]
            bare = [name for name in named if name.endswith('.md') and '/' not in name]
            self.assertTrue(folders, readme)
            for folder in folders:
                self.assertTrue((readme.parent / folder).is_dir(), f'{readme.relative_to(OUT)}: {folder}')
                for file in bare:
                    self.assertTrue((readme.parent / folder / file).is_file(), f'{readme.relative_to(OUT)}: {file}')
            for path in paths:
                self.assertTrue((readme.parent / path).is_file(), f'{readme.relative_to(OUT)}: {path}')
        roles = re.findall(r'`([a-z]+)/`', (OUT / 'v3/four/README.md').read_text())
        self.assertEqual(sorted(roles), sorted(words.ROLES))
        self.assertEqual(sorted(re.findall(r'`four/([a-z]+)/`', (OUT / 'v3/README.md').read_text())), sorted(words.ROLES))

    def test_the_role_folders_are_the_relays_roles(self):
        controls = build.load_controls()
        pair = build.load_pair()
        four = {p.name for p in (OUT / 'v3/four').iterdir() if p.is_dir()}
        self.assertEqual(sorted(p.name for p in (OUT / 'v3/four').iterdir() if not p.is_dir()), ['README.md'])
        self.assertEqual(sorted(p.name for p in (OUT / 'v3').iterdir()), ['README.md', 'four'])
        self.assertEqual(four, set(words.ROLES))
        self.assertEqual(four, set(controls.AGENT))
        self.assertEqual(four, set(pair.SHAPE_ORDER['four']))
        self.assertEqual({p.name for p in (OUT / 'legacy/pair').iterdir()}, set(pair.SHAPE_ORDER['pair']))
        for role in four:
            self.assertEqual(sorted(p.name for p in (OUT / 'v3/four' / role).iterdir()),
                             ['1-who-you-are.md', '2-your-words.md', '3-examples.md',
                              '4-when-the-relay-writes-to-you.md'])
        for role in pair.ROLES:
            self.assertEqual([p.name for p in (OUT / 'legacy/pair' / role).iterdir()], ['1-brief.md'])
        self.assertEqual(sorted(p.name for p in OUT.iterdir()), ['legacy', 'v3', 'v4'])

    def test_the_legacy_brief_is_the_pairs_setup_text(self):
        pair = build.load_pair()
        pair.STATUS_COMMAND = build.SAMPLE_STATUS
        config = build.sample_config(pair)
        for role in pair.ROLES:
            text = (OUT / f'legacy/pair/{role}/1-brief.md').read_text()
            self.assertIn('(legacy)', text.splitlines()[0])
            typed = re.search(r'^```text\n(.*?)\n```$', text, re.S | re.M).group(1)
            self.assertEqual(typed, pair.setup_text(config, role))
            other = config['roles'][pair.PairPolicy.partner(role)]['label']
            self.assertIn(pair.role_brief(role, config['roles'][role]['agent'], build.SAMPLE_FOLDER, other), typed)

    def test_no_file_holds_a_home_folder(self):
        homes = {str(support.REAL_HOME), str(Path.home())}
        for name, data in tree(OUT).items():
            text = data.decode()
            for needle in ('/home/', '/Users/', '/root/', *homes):
                self.assertNotIn(needle, text, name)

    def test_the_render_does_not_depend_on_the_home_folder(self):
        root = scratch(self)
        for label in ('first-home', 'second-home'):
            home = root / label
            home.mkdir()
            result = run_script('--out', str(root / f'out-{label}'), home=home)
            self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
            self.assertEqual(tree(root / f'out-{label}'), tree(OUT), label)
            self.assertEqual(list(home.iterdir()), [], f'the render wrote into {label}')

    def test_a_changed_generator_is_caught(self):
        root = scratch(self)
        changed = root / 'controls.py'
        source = (REPO / 'payload/agents/v3/controls.py').read_text()
        self.assertIn('do not edit by hand', source)
        changed.write_text(source.replace('do not edit by hand', 'edit freely'))
        missing, differ, extra = build.differences(OUT, build.render(controls_path=changed))
        self.assertEqual((missing, extra), ([], []))
        self.assertEqual(len(differ), 17)

    def test_a_changed_protocol_text_is_caught_in_every_shape(self):
        lib = scratch(self) / 'lib'
        shutil.copytree(LIB, lib, ignore=shutil.ignore_patterns('__pycache__'))
        source = lib / 'wb_relay/protocol/controls.py'
        self.assertIn("STAMP = 'Agent relay, version 4'", source.read_text())
        source.write_text(source.read_text().replace("STAMP = 'Agent relay, version 4'", "STAMP = 'Agent relay, edited'"))
        missing, differ, extra = build.differences(OUT, build.render(lib=lib))
        self.assertEqual((missing, extra), ([], []))
        # The stamp is in each role's who-you-are file and in the heading of each shape's README.
        self.assertEqual(sorted(differ), sorted(
            [f'v4/{shape}/README.md' for shape in SHAPES] +
            [f'v4/{shape}/{role}/1-who-you-are.md' for shape in SHAPES for role in protocol_topology.get(shape).order]))

    def test_check_reports_a_changed_missing_or_extra_file(self):
        copy = scratch(self) / 'copy'
        shutil.copytree(OUT, copy)
        self.assertEqual(run_script('--check', '--out', str(copy)).returncode, 0)
        target = copy / 'v3/four/coder/2-your-words.md'
        target.write_text(target.read_text() + 'one more line\n')
        (copy / 'v3/four/coder/5-extra.md').write_text('stray\n')
        (copy / 'legacy/pair/coder/1-brief.md').unlink()
        result = run_script('--check', '--out', str(copy))
        self.assertEqual(result.returncode, 1)
        self.assertIn('differs: v3/four/coder/2-your-words.md', result.stdout)
        self.assertIn('extra: v3/four/coder/5-extra.md', result.stdout)
        self.assertIn('missing: legacy/pair/coder/1-brief.md', result.stdout)


def v4_tree():
    return {name.removeprefix('v4/'): data for name, data in tree(OUT).items() if name.startswith('v4/')}


def brief_names(shape, role, controls='/SENTINEL'):
    """The path a version 4 brief names for the role's words when it is given the shape's reference folder, controls
    (the folder the relay pins: <root>/v4/<shape>), or None."""
    topo = protocol_topology.get(shape)
    text = protocol_controls.brief(topo, role, protocol_topology.members(topo), '/work', 'agent-pair status', controls)
    named = re.search(r'(\S*2-your-words\.md)', text)
    return named.group(1) if named else None


class Version4(unittest.TestCase):
    """Both relay shapes' reference files for protocol version 4, rendered from controls.files(topology)."""

    def test_each_shape_folder_is_what_the_protocol_gives_for_its_topology(self):
        published = v4_tree()
        counts = {'pair': 9, 'three': 13, 'four': 17}     # a README, then four files for each role
        for shape in SHAPES:
            expected = {f'{shape}/{name}': text.encode()
                        for name, text in protocol_controls.files(protocol_topology.get(shape)).items()}
            found = {name: data for name, data in published.items() if name.startswith(f'{shape}/')}
            with self.subTest(shape=shape):
                self.assertEqual(found, expected)
                self.assertEqual(len(found), counts[shape])
        self.assertEqual(sorted(published), sorted(
            ['README.md', *[name for name in published if name.startswith(tuple(f'{shape}/' for shape in SHAPES))]]))

    def test_the_nine_role_positions_each_have_the_four_files(self):
        positions = [(shape, role) for shape in SHAPES for role in protocol_topology.get(shape).order]
        self.assertEqual(len(positions), 9)
        for shape, role in positions:
            folder = OUT / 'v4' / shape / role
            with self.subTest(shape=shape, role=role):
                self.assertEqual(sorted(p.name for p in folder.iterdir()), sorted(protocol_controls.FILES))
        for shape in SHAPES:
            self.assertEqual({p.name for p in (OUT / 'v4' / shape).iterdir() if p.is_dir()},
                             set(protocol_topology.get(shape).order))
            self.assertEqual([p.name for p in (OUT / 'v4' / shape).iterdir() if p.is_file()], ['README.md'])

    def test_the_production_shapes_are_the_relays_shapes_and_nothing_else_is_published(self):
        pair = build.load_pair()
        self.assertEqual(sorted(build.V4_SHAPES), sorted(SHAPES))
        for shape in SHAPES:
            self.assertEqual(tuple(pair.SHAPE_ORDER[shape]), protocol_topology.get(shape).order, shape)
        self.assertEqual(sorted(p.name for p in (OUT / 'v4').iterdir()), ['README.md', 'four', 'pair', 'three'])
        self.assertNotIn('lead-worker-checker', ' '.join(v4_tree()))

    def test_the_index_names_both_shapes_their_roles_and_where_they_are(self):
        text = (OUT / 'v4/README.md').read_text()
        self.assertIn('index rendered from', text.splitlines()[2])
        self.assertIn('do not edit by hand', text)
        for shape in SHAPES:
            self.assertTrue((OUT / 'v4' / shape).is_dir())
            roles = ', '.join(protocol_topology.get(shape).order)
            self.assertIn(f'| `{shape}/` | {roles} |', text)
        for name in protocol_controls.FILES:     # a bare file name is a file every role folder holds
            self.assertIn(f'`{name}`', text)
        older = re.findall(r'`(\.\./[\w./-]+/)`', text)      # the older relays' folders, beside this one
        self.assertEqual(older, ['../v3/', '../legacy/pair/'])
        for folder in older:
            self.assertTrue((OUT / 'v4' / folder).resolve().is_dir(), folder)

    def test_the_shape_readme_names_every_role_folder(self):
        for shape in SHAPES:
            text = (OUT / 'v4' / shape / 'README.md').read_text()
            roles = protocol_topology.get(shape).order
            self.assertIn('One folder per role: ' + ', '.join(roles), text)

    def test_the_file_a_brief_names_is_in_the_render(self):
        # Given the shape's folder, a brief names <folder>/<role>/2-your-words.md: a file of that folder in the render.
        for shape in SHAPES:
            for role in protocol_topology.get(shape).order:
                folder = str(OUT / 'v4' / shape)
                self.assertEqual(brief_names(shape, role, folder), f'{folder}/{role}/2-your-words.md', (shape, role))
                self.assertTrue(Path(brief_names(shape, role, folder)).is_file(), (shape, role))


class SessionCopy(unittest.TestCase):
    """render_session(shape, dest): the files one session shows its members, written before any member starts."""

    def test_it_writes_the_shape_folder_read_only_and_returns_every_file(self):
        for shape in SHAPES:
            dest = scratch(self) / 'controls'
            paths = build.render_session(shape, dest)
            published = {name.removeprefix(f'v4/{shape}/'): data for name, data in tree(OUT).items()
                         if name.startswith(f'v4/{shape}/')}
            self.assertEqual(tree(dest), published)
            self.assertEqual({str(p.relative_to(dest)) for p in paths}, set(published))
            for path in paths:
                self.assertEqual(stat.S_IMODE(path.stat().st_mode), 0o444, path)

    def test_writing_it_again_changes_nothing_and_a_stale_file_is_replaced(self):
        dest = scratch(self) / 'controls'
        paths = build.render_session('pair', dest)
        stamps = {p: p.stat().st_mtime_ns for p in paths}
        self.assertEqual(build.render_session('pair', dest), paths)
        self.assertEqual({p: p.stat().st_mtime_ns for p in paths}, stamps)     # untouched: no rewrite
        stale = dest / 'coder/2-your-words.md'
        stale.chmod(0o644)
        stale.write_text('an older session wrote this\n')
        stale.chmod(0o444)
        build.render_session('pair', dest)
        self.assertEqual(stale.read_text(), (OUT / 'v4/pair/coder/2-your-words.md').read_text())
        self.assertEqual(stat.S_IMODE(stale.stat().st_mode), 0o444)

    def test_a_wrong_mode_is_put_right(self):
        dest = scratch(self) / 'controls'
        build.render_session('pair', dest)
        loose = dest / 'README.md'
        loose.chmod(0o666)
        build.render_session('pair', dest)
        self.assertEqual(stat.S_IMODE(loose.stat().st_mode), 0o444)

    def test_an_unknown_shape_and_the_synthetic_topology_are_refused_and_write_nothing(self):
        for shape in ('lead-worker-checker', 'trio', ''):
            dest = scratch(self) / 'controls'
            with self.assertRaises(ValueError) as caught:
                build.render_session(shape, dest)
            self.assertIn('pair', str(caught.exception))
            self.assertFalse(dest.exists(), shape)

    def test_a_symlink_in_the_way_is_refused_never_followed(self):
        root = scratch(self)
        elsewhere = root / 'elsewhere'
        elsewhere.mkdir()
        dest = root / 'controls'
        dest.mkdir()
        (dest / 'coder').symlink_to(elsewhere)
        with self.assertRaises(ValueError):
            build.render_session('pair', dest)
        self.assertEqual(list(elsewhere.iterdir()), [])
        link = root / 'link'
        link.symlink_to(dest)
        with self.assertRaises(ValueError):
            build.render_session('pair', link)

    def test_the_copy_holds_no_home_folder_and_not_its_own_path(self):
        dest = scratch(self) / 'controls'
        build.render_session('four', dest)
        for name, data in tree(dest).items():
            for needle in ('/home/', '/Users/', '/root/', str(support.REAL_HOME), str(Path.home()), str(dest)):
                self.assertNotIn(needle, data.decode(), name)

    def test_the_writing_half_exists_once_in_the_relays_package(self):
        # The installed relay writes a session's files with wb_relay.session_files; the script uses the same module and
        # keeps no copy of its own. The module imports only os, stat, tempfile and pathlib.
        import ast
        script = ast.parse(SCRIPT.read_text())
        self.assertEqual([node.name for node in script.body if isinstance(node, ast.FunctionDef)
                          and node.name == 'write_session_files'], [], 'the script carries its own copy')
        module = ast.parse((LIB / 'wb_relay/session_files.py').read_text())
        imported = {alias.name for node in ast.walk(module) if isinstance(node, (ast.Import, ast.ImportFrom))
                    for alias in node.names} | {node.module for node in ast.walk(module)
                                                if isinstance(node, ast.ImportFrom) and node.module}
        self.assertLessEqual(imported, {'os', 'stat', 'tempfile', 'pathlib', 'Path'})
        dest = scratch(self) / 'controls'
        files = protocol_controls.files(protocol_topology.get('pair'))
        paths = build.session_files().write_session_files(files, dest)
        self.assertEqual(paths, build.render_session('pair', dest))
        self.assertEqual({str(p.relative_to(dest)): p.read_text() for p in paths}, files)

    def test_it_leaves_no_bytecode_beside_the_checkouts_sources(self):
        before = set(LIB.rglob('__pycache__'))
        build.render_session('four', scratch(self) / 'controls')
        self.assertEqual(set(LIB.rglob('__pycache__')), before)


# The manifest entry that installs version 4's files (manifests/files.toml needs this same entry). The tests below run
# it from a manifest of their own. seed-or-managed is what the rule notes use: installed when missing, updated while it
# is still what the installer wrote, otherwise the owner's, left exactly as it is and listed under "kept".
V4_TREE = '''
[[tree]]
component = "agents"
kind = "seed-or-managed"
source = "templates/memory/relay-controls"
target = "ai-memory/relay-controls"
include = ["v4/README.md", "v4/pair/*.md", "v4/three/*.md", "v4/four/*.md"]
live = false
'''
V4_NAMES = {f'v4/{name}' for name in v4_tree()}


class InstalledReferences(unittest.TestCase):
    """The reference files in a home: every role position gets its files, an owner's edit stays, a reinstall changes
    nothing. The installer runs against a scratch home, files only."""

    def setUp(self):
        root = scratch(self)
        self.repo, self.home = root / 'repo', root / 'home'
        (self.repo / 'manifests').mkdir(parents=True)
        shutil.copy(REPO / 'manifests/components.toml', self.repo / 'manifests/components.toml')
        (self.repo / 'manifests/files.toml').write_text('format = 1\n' + V4_TREE)
        shutil.copytree(OUT, self.repo / 'templates/memory/relay-controls')
        self.home.mkdir()
        self.references = self.home / 'ai-memory/relay-controls'

    def run_for(self, log):
        return Run(Options(home=self.home, real=False, components=['agents']), log=log.append, manifest=load_manifest(self.repo))

    def install(self):
        log = []
        self.run_for(log).install()
        return '\n'.join(log)

    def check(self):
        log = []
        self.run_for(log).check()
        return '\n'.join(log)

    def installed(self):
        return {str(p.relative_to(self.references)): p.read_bytes()
                for p in sorted(self.references.rglob('*')) if p.is_file()}

    def everything(self):
        """Every file in the home but the installer's own records: path -> (mode, modification time, bytes)."""
        found = {}
        for path in sorted(self.home.rglob('*')):
            relative = path.relative_to(self.home)
            if relative.parts[:3] == ('.local', 'state', 'workbench') or relative.parts[:3] == ('.local', 'state', 'ai-memory'):
                continue
            if path.is_file():
                info = path.stat()
                found[str(relative)] = (stat.S_IMODE(info.st_mode), info.st_mtime_ns, path.read_bytes())
        return found

    def test_the_entry_claims_every_version_4_file_and_nothing_else(self):
        manifest = load_manifest(self.repo)
        self.assertEqual({e.target.removeprefix('ai-memory/relay-controls/') for e in manifest.entries}, V4_NAMES)
        self.assertEqual([p for p in manifest_problems(manifest) if '/v4/' in p], [])

    def test_all_nine_role_positions_get_their_reference_and_the_brief_finds_it(self):
        self.install()
        found = self.installed()
        self.assertEqual(set(found), V4_NAMES)
        self.assertEqual(len(found), 40)
        for shape in SHAPES:
            topo = protocol_topology.get(shape)
            for name, text in protocol_controls.files(topo).items():
                self.assertEqual(found[f'v4/{shape}/{name}'], text.encode(), (shape, name))
            for role in topo.order:
                named = brief_names(shape, role, str(self.references / 'v4' / shape))     # what a relay pins and names
                self.assertEqual(named, str(self.references / 'v4' / shape / role / '2-your-words.md'), (shape, role))
                self.assertTrue(Path(named).is_file(), (shape, role))
        for path in self.references.rglob('*.md'):
            self.assertEqual(stat.S_IMODE(path.stat().st_mode), 0o644, path)   # the owner can edit them

    def test_a_populated_home_keeps_an_owner_edited_reference_byte_for_byte(self):
        memory = self.home / 'ai-memory'
        (memory / 'global').mkdir(parents=True)
        (memory / 'MEMORY.md').write_text('# My memory\n\n## Index\n- [Fact](global/fact.md) — one\n')
        (memory / 'global/fact.md').write_text('mine\n')
        edited = self.references / 'v4/pair/coder/2-your-words.md'
        edited.parent.mkdir(parents=True)
        edited.write_bytes('my own words for the coder\r\n'.encode())
        edited.chmod(0o600)
        notes = {p: p.read_bytes() for p in (memory / 'MEMORY.md', memory / 'global/fact.md')}
        log = self.install()
        self.assertEqual(edited.read_bytes(), 'my own words for the coder\r\n'.encode())
        self.assertEqual(stat.S_IMODE(edited.stat().st_mode), 0o600)
        self.assertEqual({p: p.read_bytes() for p in notes}, notes)
        self.assertEqual(set(self.installed()), V4_NAMES)        # the other 39 are there
        path = '~/ai-memory/relay-controls/v4/pair/coder/2-your-words.md'
        self.assertIn(f'kept           {path} (not installed by the workbench; it stays yours', log)
        self.assertIn(f'kept           {path}', self.check())            # --check says so too

    def test_an_edit_made_after_installing_stays_while_the_other_files_follow_the_repository(self):
        self.install()
        edited = self.references / 'v4/four/auditor/2-your-words.md'
        edited.write_text('my edit\n')
        for name in ('four/auditor', 'four/coder'):
            (self.repo / 'templates/memory/relay-controls/v4' / name / '2-your-words.md').write_text('a newer text\n')
        log = self.install()
        self.assertEqual(edited.read_text(), 'my edit\n')
        self.assertEqual((self.references / 'v4/four/coder/2-your-words.md').read_text(), 'a newer text\n')
        self.assertIn('kept           ~/ai-memory/relay-controls/v4/four/auditor/2-your-words.md (changed since it was '
                      'installed; it stays yours', log)
        self.assertNotIn('v4/four/coder/2-your-words.md (changed', log)

    def test_a_reinstall_changes_zero_files(self):
        self.install()
        before = self.everything()
        self.assertTrue(any(name.startswith('ai-memory/relay-controls/v4/') for name in before))
        log = self.install()
        self.assertIn('everything is already in place', log)
        self.assertEqual(self.everything(), before)     # the same files, modes, bytes and modification times
        self.assertIn('everything is already in place', self.check())

    def test_a_rollback_takes_out_what_the_install_added_and_not_the_owners_file(self):
        edited = self.references / 'v4/pair/orchestrator/1-who-you-are.md'
        edited.parent.mkdir(parents=True)
        edited.write_text('mine\n')
        self.install()
        self.assertEqual(len(self.installed()), 40)
        rollback(Options(home=self.home, real=False), 'last', log=lambda *_: None)
        self.assertEqual(self.installed(), {'v4/pair/orchestrator/1-who-you-are.md': b'mine\n'})


if __name__ == '__main__':
    unittest.main()
