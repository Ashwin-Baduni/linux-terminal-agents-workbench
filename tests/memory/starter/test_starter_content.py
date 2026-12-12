#!/usr/bin/env python3
"""The memory starter's shape: the managed block and the fresh index within their size budgets, the block identical in
both files between the agreed markers, the eleven rule notes well formed and all reachable from the block, and the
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
from installer import merges  # noqa: E402

REPO = support.REPO
TEMPLATES = REPO / 'templates/memory'
BEGIN = '<!-- BEGIN LINUX TERMINAL AGENTS WORKBENCH: memory rules -->'
END = '<!-- END LINUX TERMINAL AGENTS WORKBENCH: memory rules -->'
BLOCK_BUDGET = 4 * 1024
INDEX_BUDGET = 6 * 1024
RULES = ['heavy-and-long-jobs', 'keep-earlier-work', 'memory-scopes', 'one-command-at-a-time', 'plan-before-bigger-work',
         'private-by-default', 'project-files-stay-in-project', 'showing-results', 'times-from-the-clock',
         'visible-agents', 'workbench-development']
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
    def test_there_are_eleven_rules_and_a_readme(self):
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


if __name__ == '__main__':
    unittest.main()
