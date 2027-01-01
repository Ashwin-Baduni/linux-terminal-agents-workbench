#!/usr/bin/env python3
"""The memory starter's shape: the managed block and the fresh index within their size budgets, the block identical in
both files between the agreed markers, the rule notes well formed and all reachable from the block, global
notes in global/ wherever the starter says where a note goes, a fresh install with its empty global/ folder, and the
index still usable by the staged ai-memory helper."""
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
import tempfile
import unittest

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parents[1]))
import support  # noqa: E402

HOME = support.home()
sys.path.insert(0, str(HERE))
import starter_checks as checks  # noqa: E402
from installer import memory_rules, merges  # noqa: E402

REPO = support.REPO
TEMPLATES = REPO / 'templates/memory'
BEGIN = '<!-- BEGIN LINUX TERMINAL AGENTS WORKBENCH: memory rules -->'
END = '<!-- END LINUX TERMINAL AGENTS WORKBENCH: memory rules -->'
BLOCK_BUDGET = 4608   # 4.5 KiB: it loads into every session (decision: memory-rules-block, the v4.0.8 update)
INDEX_BUDGET = 6 * 1024
RULES = ['choosing-between-options', 'debate-big-decisions', 'heavy-and-long-jobs', 'keep-earlier-work', 'live-tests-smallest-models',
         'memory-scopes', 'menu-and-dialog-design', 'one-command-at-a-time', 'plan-before-bigger-work',
         'private-by-default', 'project-files-stay-in-project', 'quick-test-over-research',
         'research-before-lasting-fixes', 'showing-results', 'times-from-the-clock', 'visible-agents',
         'workbench-development']
# The top level of ~/ai-memory: the structure only. Notes not tied to a project live in global/.
TOP_LEVEL = ['MEMORY.md', 'global', 'projects', 'repo-visibility.md', 'rules']
HELPER = (REPO / 'payload/memory/bin/ai-memory').read_text()
INTRO = re.search(r"^INTRO = '(.*)'$", HELPER, re.M).group(1)
PROJECT_LINE = re.compile(re.search(r"^LINE = re\.compile\(r'(.*)'\)$", HELPER, re.M).group(1))


def block():
    return (TEMPLATES / 'managed-block.md').read_text()


def index():
    return (TEMPLATES / 'MEMORY.md').read_text()


def between(text):
    """The text strictly between the marker lines (the same shape installer.merges._block writes)."""
    return text.split(BEGIN + '\n', 1)[1].split(END, 1)[0]


class Sizes(unittest.TestCase):
    def test_the_block_fits_its_budget(self):
        self.assertLessEqual(len(block().encode()), BLOCK_BUDGET)
        # the installer refuses a block over its own limit: the two are one number (a v4.0.8 gap, found in v4.1)
        self.assertEqual(memory_rules.MAX_BODY, BLOCK_BUDGET)

    def test_the_fresh_index_fits_its_budget(self):
        self.assertLessEqual(len(index().encode()), INDEX_BUDGET)


class Block(unittest.TestCase):
    def test_the_index_holds_the_block_byte_for_byte(self):
        self.assertEqual(between(index()), block())

    def test_the_block_file_holds_no_markers_and_one_final_newline(self):
        text = block()
        self.assertNotIn('<!--', text)
        self.assertTrue(text.endswith('\n') and not text.endswith('\n\n'))
        self.assertTrue(text.strip() and not text.startswith('\n'))

    def test_the_index_has_its_markers_once_near_the_top(self):
        lines = index().splitlines()
        self.assertTrue(lines[0].startswith('# '))
        self.assertEqual(lines.count(BEGIN), 1)
        self.assertEqual(lines.count(END), 1)
        self.assertLess(lines.index(BEGIN), 4)
        self.assertLess(lines.index(BEGIN), lines.index(END))
        self.assertLess(lines.index(END), lines.index('## Index'))
        self.assertLess(lines.index('## Index'), lines.index('## Projects'))

    def test_the_markers_are_not_the_codex_reference_markers(self):
        for marker in (BEGIN, END):
            self.assertNotIn(merges.MD_BEGIN, marker)
            self.assertNotIn(merges.MD_END, marker)
            self.assertNotIn(marker, merges.MD_BEGIN + merges.MD_END)

    def test_the_index_ends_with_an_empty_project_list(self):
        self.assertTrue(index().endswith('## Projects\n' + INTRO + '\n'))
        self.assertNotIn('- [', index().split('## Index', 1)[1])

    def test_no_line_of_the_block_reads_as_a_project(self):
        self.assertEqual([line for line in index().splitlines() if PROJECT_LINE.fullmatch(line)], [])

    def test_the_block_links_every_rule(self):
        for rule in RULES:
            self.assertIn(f'(rules/{rule}.md)', block(), rule)
        self.assertIn('(rules/README.md)', block())


class Rules(unittest.TestCase):
    def test_the_rules_folder_holds_every_rule_and_a_readme(self):
        names = sorted(p.name for p in (TEMPLATES / 'rules').iterdir())
        self.assertEqual(names, sorted([f'{rule}.md' for rule in RULES] + ['README.md']))

    def test_every_rule_is_a_well_formed_note(self):
        for rule in RULES:
            text = (TEMPLATES / 'rules' / f'{rule}.md').read_text()
            meta = checks.frontmatter(text)
            self.assertIsNotNone(meta, rule)
            self.assertEqual(meta['name'], rule)
            self.assertGreater(len(meta['description']), 20, rule)
            self.assertEqual(meta['metadata.type'], 'feedback', rule)
            body = text[checks.FRONTMATTER.match(text).end():]
            self.assertIn('**Why:**', body, rule)
            self.assertRegex(body, r'\*\*How to apply[^*]*:\*\*', rule)
            self.assertLess(body.index('**Why:**'), body.index('**How to apply'), rule)

    def test_the_readme_lists_every_rule(self):
        readme = (TEMPLATES / 'rules/README.md').read_text()
        for rule in RULES:
            self.assertIn(f'({rule}.md)', readme, rule)

    def test_the_resource_rule_names_no_machines_numbers(self):
        # Limits differ per machine and live in agent-budget itself; the rule only names when a job counts as heavy.
        text = (TEMPLATES / 'rules/heavy-and-long-jobs.md').read_text()
        self.assertIn('run `agent-budget` to see them', text)
        self.assertEqual(re.findall(r'\b\d+\s?GB\b', text), ['1 GB'])

    def test_the_resource_rule_covers_a_machine_without_agent_budget(self):
        # The memory component installs no agent-budget (the agents component does), and an install may hold the
        # memory alone; the rule loaded into every session must still say what to do there.
        text = (TEMPLATES / 'rules/heavy-and-long-jobs.md').read_text()
        self.assertIn('No `agent-budget` on this machine (`command -v agent-budget` prints nothing', text)
        self.assertIn("The workbench's `agents` component installs `agent-budget`.", text)
        self.assertIn('where it is not installed, check what is free and ask before a big job', block())

    def test_the_visibility_seed_is_a_well_formed_note(self):
        meta = checks.frontmatter((TEMPLATES / 'repo-visibility.md').read_text())
        self.assertEqual((meta['name'], meta['metadata.type']), ('repo-visibility', 'feedback'))


YAML_INDICATORS = tuple('[]{}&*!|>%@`\'#,?-')


def yaml_problem(value):
    """Why a frontmatter value is not a valid YAML scalar the way the notes write them (plain or double-quoted), or ''.
    The memory's own reader (starter_checks.frontmatter) splits at the first colon and would accept it."""
    if value.startswith('"'):
        inner = value[1:-1] if value.endswith('"') and len(value) > 1 else None
        if inner is None or '"' in inner.replace('\\"', ''):
            return 'a double-quoted value that is not closed once'
        return ''
    if value.startswith(YAML_INDICATORS):
        return f'a plain value that starts with {value[0]!r}'
    if ': ' in value or value.endswith(':') or ' #' in value:
        return 'a plain value holding ": " or " #" (quote it)'
    return ''


class FrontmatterIsYaml(unittest.TestCase):
    """Every rule note's frontmatter is valid YAML: agents and other tools read it as such, and an unquoted colon in a
    description broke it once (decision: relay-texts-v4-0-8)."""

    def test_every_rule_notes_frontmatter_values_are_valid_yaml(self):
        for rule in RULES:
            block = (TEMPLATES / 'rules' / f'{rule}.md').read_text().split('---\n')[1]
            for line in block.splitlines():
                key, _, value = line.strip().partition(':')
                problem = yaml_problem(value.strip()) if value.strip() else ''
                self.assertEqual(problem, '', f'{rule}: {key}')
            try:
                import yaml
            except ImportError:
                continue
            self.assertIsInstance(yaml.safe_load(block), dict, rule)

    def test_the_check_refuses_an_unquoted_colon(self):
        self.assertTrue(yaml_problem('How to choose: list the options'))
        self.assertEqual(yaml_problem('"How to choose: list the options"'), '')


class ChoosingBetweenOptions(unittest.TestCase):
    """Within the task a technical choice is the agents' to settle; what only the person can give, and approval for
    what is destructive, outward-facing or hard to undo, stays with them (decision: relay-texts-v4-0-8)."""

    def note(self):
        return (TEMPLATES / 'rules/choosing-between-options.md').read_text()

    def test_the_block_line_names_whose_choice_and_what_waits(self):
        line = next(line for line in block().splitlines() if 'choosing-between-options' in line)
        self.assertIn('within your task', line)
        self.assertIn('Wait for required approval', line)
        self.assertTrue(line.endswith('[rule](rules/choosing-between-options.md)'), line)

    def test_the_note_names_the_stops_what_stays_with_the_person_and_that_asking_is_not_approval(self):
        note = self.note()
        for text in ('"A or B?"', '"shall I run it?"', 'input only they can give', 'a decision they or the project\'s '
                     'rules reserved', 'approval for anything destructive, outward-facing or hard to undo',
                     'Asking is not approval'):
            self.assertIn(text, note)

    def test_the_note_holds_no_pressure_words(self):
        body = self.note().split('---\n', 2)[2]
        for word in ('must', 'never', 'always', 'important', 'MUST', 'NEVER'):
            self.assertNotRegex(body, rf'\b{word}\b')


class ResultLinks(unittest.TestCase):
    """A result's path, in a reply, is a Markdown link whose text is the full path (decision: result-paths-as-links):
    the block line carries the whole example, since an agent reads that line alone, and the note carries its own."""
    EXAMPLE = '`[/full/path](file:///full/path)`'

    def test_the_block_line_holds_the_whole_example_and_links_the_rule(self):
        line = next(line for line in block().splitlines() if line.startswith('- Results:'))
        self.assertIn(self.EXAMPLE, line)
        self.assertIn('in your reply', line)
        self.assertTrue(line.endswith('[rule](rules/showing-results.md)'), line)
        self.assertIn('Every file named to the person: its full absolute path at first mention', line)

    def test_the_note_asks_for_the_full_path_of_every_file_named(self):
        note = (TEMPLATES / 'rules/showing-results.md').read_text()
        self.assertIn('for every file you name to them', note)
        self.assertIn('in a reply, a note or a summary', note)

    def test_the_note_holds_its_example_and_the_plain_path_where_nothing_renders(self):
        note = (TEMPLATES / 'rules/showing-results.md').read_text()
        self.assertIn('`[/srv/reports/summary.md](file:///srv/reports/summary.md)`', note)
        self.assertIn('write the plain path', note)
        self.assertIn('`%20`', note)


class WithTheHelper(unittest.TestCase):
    """ai-memory link, run on the fresh index, adds its project line below the list and leaves the block whole."""

    def test_link_keeps_the_block(self):
        home = Path(tempfile.mkdtemp(prefix='starter-index-'))
        self.addCleanup(shutil.rmtree, home, ignore_errors=True)
        (home / 'ai-memory').mkdir()
        (home / 'ai-memory/MEMORY.md').write_text(index())
        folder = home / 'example-project'
        folder.mkdir()
        env = dict(os.environ, HOME=str(home), GIT_CONFIG_NOSYSTEM='1')
        env.pop('XDG_CONFIG_HOME', None)
        result = subprocess.run([str(HOME / '.local/bin/ai-memory'), 'link'], cwd=folder, env=env,
                                capture_output=True, text=True)
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        after = (home / 'ai-memory/MEMORY.md').read_text()
        self.assertEqual(between(after), block())
        self.assertEqual(after, index() + '- [example-project](projects/example-project/MEMORY.md) — `~/example-project`\n')


class GlobalNotes(unittest.TestCase):
    """Wherever the starter says where a note goes, a note not tied to a project goes in global/."""

    def test_the_block_names_the_top_level_and_the_global_index_line(self):
        text = block()
        for part in ('`MEMORY.md`', '`repo-visibility.md`', '`global/`', '`projects/`', '`rules/`', '`relay-controls/`'):
            self.assertIn(part, text)
        self.assertIn('`- [Title](global/file.md) — hook`', text)
        self.assertIn('`ai-memory tidy`', text)

    def test_the_memory_rule_puts_global_notes_in_global(self):
        text = (TEMPLATES / 'rules/memory-scopes.md').read_text()
        self.assertIn('`~/ai-memory/global/<note>.md`', text)
        self.assertIn('`- [Title](global/file.md) — hook`', text)
        self.assertIn('ai-memory tidy', text)

    def test_no_starter_text_sends_a_note_to_the_top_level(self):
        texts = {'managed-block.md': block(), 'README.md': (TEMPLATES / 'README.md').read_text()}
        texts.update({f'rules/{p.name}': p.read_text() for p in (TEMPLATES / 'rules').glob('*.md')})
        for name, text in texts.items():
            # The wording the starter used before global/ ("are top-level notes here", "is a top-level note").
            self.assertNotRegex(text, r'(?i)\b(?:is|as) a top-level note|are top-level notes here', name)
        for name in ('rules/README.md', 'rules/workbench-development.md', 'rules/memory-scopes.md'):
            self.assertIn('global/', texts[name], name)


class FreshInstall(unittest.TestCase):
    """A fresh install of the memory holds the structure only, with an empty global/ beside projects/."""

    def test_the_fresh_memory_has_its_structure_only(self):
        from installer.manifest import load
        from installer.stage import stage
        home = Path(tempfile.mkdtemp(prefix='starter-fresh-')) / 'home'
        self.addCleanup(shutil.rmtree, home.parent, ignore_errors=True)
        stage(home, ['memory'], manifest=load(REPO))
        memory = home / 'ai-memory'
        self.assertEqual(sorted(p.name for p in memory.iterdir()), TOP_LEVEL)
        # The one-line READMEs that show global/ and projects/ in templates/memory/ are never installed.
        self.assertEqual(list((memory / 'global').iterdir()), [])
        self.assertEqual(list((memory / 'projects').iterdir()), [])
        self.assertTrue((TEMPLATES / 'global/README.md').is_file())
        self.assertTrue((TEMPLATES / 'projects/README.md').is_file())
        env = dict(os.environ, HOME=str(home), GIT_CONFIG_NOSYSTEM='1')
        tool = str(home / '.local/bin/ai-memory')
        status = subprocess.run([tool, 'status'], env=env, capture_output=True, text=True)
        self.assertEqual(status.returncode, 0, status.stdout + status.stderr)
        self.assertNotIn('top level', status.stdout)
        tidy = subprocess.run([tool, 'tidy', '--dry-run'], env=env, capture_output=True, text=True)
        self.assertEqual(tidy.returncode, 0, tidy.stdout + tidy.stderr)
        self.assertIn('Nothing to tidy', tidy.stdout)


if __name__ == '__main__':
    unittest.main()
