#!/usr/bin/env python3
"""Run the test suites against this checkout, installed into a scratch home.

  tests/run.py               every suite
  tests/run.py --quick       every suite except the relay (which takes several minutes)
  tests/run.py memory repo   only the named suites
  tests/run.py --keep        leave the scratch folder for inspection

The runner stages every component, the optional ones too, into a new folder under the
system temporary directory and runs each suite with HOME pointing there, so nothing
reads or changes the real home. The suites need tmux, git, bash and Python 3.11+; the
workspace check also needs Yazi, and the OpenCode sandbox tests bubblewrap. The menu-live
suite right-clicks in a real tmux client and reads its screen with pyte, which uv supplies;
without uv or pyte it is reported as skipped.

Each suite gets support.environment(): a private tmux folder and socket, no screen, traps for
power-off, dialogs, notifications and the like, and a PATH without the real home's folders
(see tests/support.py). After each suite, a process it left running or a call one of its traps
recorded fails it; the processes are listed, then stopped by pid.
"""
import argparse
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import time

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import support  # noqa: E402

SUITES = {
    'repo': ['repo/test_repo.py', 'repo/test_publication.py', 'repo/test_test_safety.py', 'repo/test_architecture.py',
             'repo/test_boundaries.py'],
    'standards': ['repo/test_standards.py'],
    'installer': ['installer/test_installer.py'],
    'memory': ['memory/test_ai_memory.py'],
    'copy': ['workspace/test_copy_everything.py'],
    'workspace': ['workspace/check_workspace.py', 'workspace/test_reopen.py', 'workspace/test_agent_names.py',
                  'workspace/test_open_path.py', 'workspace/test_foreign_agent.py'],
    'menu': ['workspace/test_menu.py'],
    'palette': ['workspace/test_palette.py', 'workspace/test_listbox.py'],
    'menu-live': ['workspace/test_menu_live.py'],
    'four': ['agents/test_four_policy.py', 'agents/test_four_fake.py',
             'agents/v3/test_words.py', 'agents/v3/test_policy.py', 'agents/v3/test_controls.py',
             'agents/v3/test_four3_fake.py'],
    'safety': ['agents/test_safety_gaps.py'],
    'opencode': ['agents/test_opencode.py'],
    'budget': ['agents/test_agent_budget.py'],
    'relay': ['agents/test_offline.py'],
}
SLOW = {'relay'}
# Scripts that need pyte (a terminal emulator) to read a real tmux client's screen.
NEEDS_PYTE = {'workspace/test_menu_live.py'}


def command(script, env):
    """How to run a script: with uv supplying pyte where it is needed, else plain Python; None when pyte is missing."""
    if script not in NEEDS_PYTE:
        return [sys.executable, str(HERE / script)]
    uv = shutil.which('uv', path=env['PATH'])
    if uv:
        return [uv, 'run', '--quiet', '--no-project', '--with', 'pyte', 'python', str(HERE / script)]
    try:
        import pyte  # noqa: F401
    except ImportError:
        return None
    return [sys.executable, str(HERE / script)]


def main():
    if sys.version_info < (3, 11):
        sys.exit('The tests need Python 3.11 or newer.')
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument('suites', nargs='*', metavar='SUITE', help='any of: ' + ', '.join(SUITES))
    parser.add_argument('--quick', action='store_true', help='skip the slow relay suite')
    parser.add_argument('--keep', action='store_true', help='keep the scratch folder')
    args = parser.parse_args()
    unknown = [name for name in args.suites if name not in SUITES]
    if unknown:
        parser.error('unknown suite(s): ' + ', '.join(unknown))
    chosen = args.suites or [name for name in SUITES if not (args.quick and name in SLOW)]
    scratch = Path(tempfile.mkdtemp(prefix='workbench-tests-'))
    home = scratch / 'home'
    results = []
    env = None
    try:
        try:
            support.check_home(home)
        except support.LiveHome as error:
            sys.exit(f'Refusing to run: {error}')
        written = support.stage_everything(home)
        print(f'Staged {len(written)} files into {home}', flush=True)
        env = support.environment(home)
        print(f'Test safety: tmux socket {env["WORKSPACE_TMUX_SOCKET"]} in {env["TMUX_TMPDIR"]}; '
              f'traps in {Path(env["AGENT_PAIR_POWEROFF"]).parent}; no screen', flush=True)
        for name in chosen:
            for script in SUITES[name]:
                print(f'\n=== {name}: {script}', flush=True)
                started = time.monotonic()
                argv = command(script, env)
                if argv is None:
                    print('SKIP: needs uv or the pyte module', flush=True)
                    results.append((name, script, None, 0.0, []))
                    continue
                code = subprocess.run(argv, cwd=scratch, env=env).returncode
                seconds = time.monotonic() - started
                problems = support.check_after(home)
                for problem in problems:
                    print('SAFETY: ' + problem, flush=True)
                results.append((name, script, code, seconds, problems))
    finally:
        if env is not None:   # an interrupted run: what it left running is stopped too
            for problem in support.check_after(home, wait=0):
                print('SAFETY: ' + problem, flush=True)
        if args.keep:
            print(f'\nScratch folder kept: {scratch}')
        else:
            shutil.rmtree(scratch, ignore_errors=True)
    print('\nSummary')
    for name, script, code, seconds, problems in results:
        verdict = 'SKIP' if code is None else 'PASS' if code == 0 and not problems else 'FAIL'
        note = f'; {len(problems)} safety problem(s), listed above' if problems else ''
        print(f'  {verdict}  {name:<10} {script}  ({seconds:.1f} s{note})')
    return 1 if any(code or problems for *_, code, _, problems in results) else 0


if __name__ == '__main__':
    sys.exit(main())
