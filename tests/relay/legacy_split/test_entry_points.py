#!/usr/bin/env python3
"""What other programs get from agent-pair while its code moves into the wb_relay package (round 2, D1, trap 2): the
Workspace menu's model lists must be the relay's own, never the menu's quiet fallback; scripts that load the program
by path still read the names they use; and the version-3 modules load under a qualified name, whichever order the
old and the new ways of importing them come in."""
import json
import os
from pathlib import Path
import runpy
import shutil
import subprocess
import sys
import tempfile
import unittest

HERE = Path(__file__).resolve().parent
for path in (HERE.parents[1], HERE):
    if str(path) not in sys.path:
        sys.path.insert(0, str(path))
import support  # noqa: E402
import relay_loader  # noqa: E402

HOME = support.home()
PAIR = HOME / '.local/bin/agent-pair'
MENU = HOME / '.local/share/workspace/menu.py'
MODEL = {'slug': 'test-only-model-7', 'display_name': 'Test only model 7', 'visibility': 'list', 'priority': 1}


def scratch(test):
    folder = Path(tempfile.mkdtemp(prefix='relay-entry-'))
    test.addCleanup(__import__('shutil').rmtree, folder, ignore_errors=True)
    return folder


def child(test, code, **env):
    """Run Python code in a fresh process with the suite's environment: what a hook or another program sees."""
    result = subprocess.run([sys.executable, '-c', code], capture_output=True, text=True, timeout=60,
                            env=dict(os.environ, **env), cwd=scratch(test))
    test.assertEqual(result.returncode, 0, result.stderr)
    return json.loads(result.stdout.splitlines()[-1])


class TheMenu(unittest.TestCase):
    def test_the_menus_model_lists_are_the_relays_own(self):
        codex = scratch(self) / 'codex'
        codex.mkdir()
        (codex / 'models_cache.json').write_text(json.dumps({'models': [MODEL]}))
        code = ('import importlib.util, json, sys\n'
                f'sys.path.insert(0, {str(HOME / ".local/share/workbench/lib/current")!r})   # as workspace.py does\n'
                f'spec = importlib.util.spec_from_file_location("menu_under_test", {str(MENU)!r})\n'
                'menu = importlib.util.module_from_spec(spec)\n'
                'spec.loader.exec_module(menu)\n'
                'print(json.dumps(menu.model_lists()))\n')
        lists = child(self, code, CODEX_HOME=str(codex))
        relay = relay_loader.load(PAIR, 'agent_pair_entry')
        self.assertEqual(lists['codex'], [[MODEL['slug'], MODEL['display_name']]])
        self.assertEqual(lists['claude'], [list(row) for row in relay.CLAUDE_MODELS])


class ModelsJson(unittest.TestCase):
    def test_models_json_gives_both_lists_as_the_relay_has_them(self):
        """What the menu asks instead of loading agent-pair by path: read only, exactly the relay's two lists."""
        codex = scratch(self) / 'codex'
        codex.mkdir()
        (codex / 'models_cache.json').write_text(json.dumps({'models': [MODEL]}))
        env = {k: v for k, v in os.environ.items() if k not in ('TMUX', 'TMUX_PANE', 'DISPLAY', 'WAYLAND_DISPLAY')}
        result = subprocess.run([sys.executable, str(PAIR), 'models', '--json'], capture_output=True, text=True,
                                timeout=60, env=dict(env, CODEX_HOME=str(codex)), cwd=scratch(self))
        self.assertEqual((result.returncode, result.stderr), (0, ''))
        relay = relay_loader.load(PAIR, 'agent_pair_models')
        self.assertEqual(json.loads(result.stdout), {'claude': [list(row) for row in relay.CLAUDE_MODELS],
                                                     'codex': [[MODEL['slug'], MODEL['display_name']]]})


class ByPath(unittest.TestCase):
    def test_a_program_that_runs_agent_pair_by_path_reads_the_names_it_uses(self):
        names = runpy.run_path(str(PAIR))
        for name in ('CLAUDE_MODELS', 'codex_models', 'four3', 'FOUR_PROTOCOL'):
            self.assertIn(name, names)
        self.assertEqual(names['FOUR_PROTOCOL'], 3)

    def test_the_hook_runs_in_a_fresh_process(self):
        result = subprocess.run([sys.executable, str(PAIR), 'hook'], input='{}', capture_output=True, text=True,
                                timeout=60, env={k: v for k, v in os.environ.items() if k not in ('TMUX', 'TMUX_PANE')})
        self.assertEqual((result.returncode, result.stdout, result.stderr), (0, '', ''))


class OneGeneration(unittest.TestCase):
    """Review finding 7: a relay process takes the Workspace's names from the library generation its launcher chose,
    even when an install switches lib/current before the relay first needs them. A home of its own holds two
    generations (copies of the staged one) and the installed Workspace entry file, which resolves lib/current itself."""

    def test_the_workspace_comes_from_the_generation_the_relay_started_with(self):
        home = scratch(self) / 'home'
        lib = home / '.local/share/workbench/lib'
        staged = Path(os.path.realpath(HOME / '.local/share/workbench/lib/current'))
        for name in ('gen-a', 'gen-b'):
            for package in ('wb_relay', 'wb_workspace'):
                shutil.copytree(staged / package, lib / name / package, ignore=shutil.ignore_patterns('__pycache__'))
        (lib / 'current').symlink_to('gen-a')
        shutil.copytree(HOME / '.local/share/workspace', home / '.local/share/workspace',
                        ignore=shutil.ignore_patterns('__pycache__'))
        current = lib / 'current'
        code = ('import importlib.machinery, importlib.util, json, os, sys\n'
                f'loader = importlib.machinery.SourceFileLoader("agent_pair_launcher", {str(PAIR)!r})\n'
                'loader.exec_module(importlib.util.module_from_spec(importlib.util.spec_from_loader(loader.name, loader)))\n'
                # the launcher's bootstrap, then its imports
                f'os.symlink("gen-b", {str(current) + ".new"!r})\n'
                f'os.replace({str(current) + ".new"!r}, {str(current)!r})\n'            # an install switches
                'from wb_relay import system\n'
                'before = "wb_workspace" in sys.modules\n'
                'module = system.workspace()\n'                                         # the first Workspace call
                'names = ["agent_name_lock", "next_agent_name", "pane_agent_pid", "calling_agent_pid", "AppServer",\n'
                '         "open_session_files", "open_session_file"]\n'
                'print(json.dumps({"before": before, "relay": system.__file__, "missing": [n for n in names\n'
                '                  if not hasattr(module, n)], "workspace": sys.modules["wb_workspace"].__file__}))\n')
        env = {k: v for k, v in os.environ.items() if k not in ('TMUX', 'TMUX_PANE', 'DISPLAY', 'AGENT_PAIR_WORKSPACE_PY')}
        result = subprocess.run([sys.executable, '-c', code], capture_output=True, text=True, timeout=60,
                                env=dict(env, HOME=str(home), WAYLAND_DISPLAY='no-screen'), cwd=scratch(self))
        self.assertEqual(result.returncode, 0, result.stderr)
        found = json.loads(result.stdout.splitlines()[-1])
        first = str(Path(os.path.realpath(lib / 'gen-a')))
        self.assertFalse(found['before'])                         # nothing of the Workspace was loaded before
        self.assertTrue(found['relay'].startswith(first + os.sep), found['relay'])
        self.assertTrue(found['workspace'].startswith(first + os.sep), found['workspace'])
        self.assertEqual(found['missing'], [])


if __name__ == '__main__':
    unittest.main(verbosity=2)
