#!/usr/bin/env python3
"""The menu in parts (decision: the-menu-in-parts): the order of its modules, the names a test replaces, and what a
process says when its library is from before the package. The boundary check does not look inside a component."""
import ast
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
import support  # noqa: E402

PACKAGE = support.REPO / 'payload/workspace/lib/wb_menu'
ORDER = ('system', 'rows', 'facts', 'marks', 'boxes', 'questions', 'answer', 'relays', 'starting', 'lists', 'front')
# The names tests, the views deck and the box tool put their own in place of.
REPLACED = {'run_tool', 'gather', 'form', 'task_box', 'answer_click', 'model_lists', 'PAIR_BIN', 'PALETTE',
            'FOUR_AGENTS_ON'}


def imports_of_siblings(module):
    """(line, the sibling, the names taken from it) for every relative import of a module, at any depth."""
    tree = ast.parse((PACKAGE / f'{module}.py').read_text())
    for node in ast.walk(tree):
        if isinstance(node, ast.ImportFrom) and node.level:
            if node.module:   # from .facts import gather
                yield node.lineno, node.module, [a.name for a in node.names]
            else:             # from . import facts as _facts
                for alias in node.names:
                    yield node.lineno, alias.name, []


class ThePackage(unittest.TestCase):
    def test_every_module_has_its_place_in_the_order(self):
        self.assertEqual(sorted(p.stem for p in PACKAGE.glob('*.py')), sorted(['__init__', *ORDER]))
        self.assertEqual((PACKAGE / '__init__.py').read_text(), '')

    def test_a_module_uses_only_those_before_it(self):
        for index, module in enumerate(ORDER):
            for line, sibling, _ in imports_of_siblings(module):
                self.assertIn(sibling, ORDER[:index], f'{module}.py:{line} imports {sibling}')

    def test_a_replaced_name_is_reached_through_its_module(self):
        for module in ORDER:
            for line, sibling, names in imports_of_siblings(module):
                self.assertEqual(REPLACED & set(names), set(), f'{module}.py:{line} copies it from {sibling}')

    def test_an_older_library_gives_one_plain_line(self):
        """A process that chose its library just before an installation reads the new menu.py beside the Workspace."""
        with tempfile.TemporaryDirectory(prefix='menu-old-library-') as folder:
            folder = Path(folder)
            shutil.copy(support.REPO / 'payload/workspace/menu.py', folder / 'menu.py')
            old = folder / 'gen-before'
            (old / 'wb_workspace').mkdir(parents=True)
            (old / 'wb_workspace' / '__init__.py').write_text('')
            code = f'import sys\nsys.path[:0] = [{str(old)!r}, {str(folder)!r}]\nimport menu\n'
            done = subprocess.run([sys.executable, '-I', '-B', '-c', code], capture_output=True, text=True, timeout=30)
        self.assertEqual((done.returncode, done.stdout, done.stderr),
                         (1, '', 'The Workspace was just updated: open the menu again.\n'))


if __name__ == '__main__':
    unittest.main()
