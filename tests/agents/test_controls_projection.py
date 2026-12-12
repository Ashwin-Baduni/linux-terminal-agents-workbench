#!/usr/bin/env python3
"""The public relay reference files (templates/memory/relay-controls/, installed under ~/ai-memory/relay-controls/) are
exactly what the relay's own code produces: the four-agent version 3 files byte for byte what controls.py writes,
the pair's legacy brief what agent-pair's setup_text() types. A change to either generator fails here until
scripts/build-relay-controls.py is run and the new files are checked in, so every text change is deliberate.

Runs this checkout's code only. The relay's writer is called with a scratch folder, never with its default."""
import importlib.util
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
import tempfile
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import support  # noqa: E402

support.home()
REPO = support.REPO
OUT = REPO / 'templates/memory/relay-controls'
SCRIPT = REPO / 'scripts/build-relay-controls.py'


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
        self.assertEqual(len(rendered), 20)   # v3: an index, the relay's README and 16 role files; legacy: 2 briefs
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
        self.assertEqual([str(p.relative_to(OUT)) for p in readmes], ['v3/README.md', 'v3/four/README.md'])
        for readme in readmes:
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
        self.assertEqual(sorted(p.name for p in OUT.iterdir()), ['legacy', 'v3'])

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


if __name__ == '__main__':
    unittest.main()
