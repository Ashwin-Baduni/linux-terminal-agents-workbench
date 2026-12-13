#!/usr/bin/env python3
"""One entry point for the repository's own checks, run by hand before a release (decision: checks-run-locally).

  tools/ci/checks.py              run every check; exit 1 when one fails
  tools/ci/checks.py --list       name the checks
  tools/ci/checks.py NAME ...     run only the named checks

Checks (a few seconds in total; the first three standard library only):
  architecture  manifests/architecture.toml: every file in exactly one code component, shipped files in their bundle
  manifest      manifests/files.toml and components.toml: installer.manifest.problems()
  boundaries    the edges between code components (tools/ci/check_boundaries.py)
  lint          the linter pinned in pyproject.toml (ruff), through uvx or a ruff of that version on the PATH; where
                neither is there it says that lint did not run and fails, so a release cannot skip it silently

A new check registers in CHECKS below: a function that prints what it found and returns True when it passed.
"""
import argparse
import re
import shutil
import subprocess
import sys
import time

from pathlib import Path

HERE = Path(__file__).resolve().parent
REPO = HERE.parents[1]
sys.path.insert(0, str(HERE))
sys.path.insert(0, str(REPO))
import architecture  # noqa: E402
import check_boundaries  # noqa: E402


def check_architecture():
    files = architecture.repository_files(REPO)
    shipped, manifest = architecture.shipped(REPO)
    found = architecture.problems(architecture.load(REPO), files, shipped, set(manifest.components),
                                  lambda path: (REPO / path).is_file())
    for line in found:
        print('  ' + line)
    print(f'  {len(files)} files, {len(found)} problem(s)')
    return not found


def check_manifest():
    from installer.manifest import load, problems
    found = problems(load(REPO))
    for line in found:
        print('  ' + line)
    print(f'  {len(found)} problem(s)')
    return not found


def check_boundary():
    verdicts, findings = check_boundaries.check(REPO)
    return check_boundaries.report(verdicts, findings) == 0


def pinned_ruff():
    """The ruff version pyproject.toml pins (its comment names `uvx ruff@X check`), or None."""
    found = re.search(r'ruff@(\d+(?:\.\d+)+)', (REPO / 'pyproject.toml').read_text())
    return found[1] if found else None


def lint_command(version):
    """How to run that ruff: uvx, else a ruff of exactly that version on the PATH; None when neither is there."""
    if shutil.which('uvx'):
        return ['uvx', f'ruff@{version}']
    ruff = shutil.which('ruff')
    if ruff:
        shown = subprocess.run([ruff, '--version'], capture_output=True, text=True).stdout.split()
        if shown[-1:] == [version]:
            return [ruff]
    return None


def check_lint():
    version = pinned_ruff()
    command = lint_command(version) if version else None
    if command is None:
        print('  lint did NOT run: ' + ('pyproject.toml pins no ruff version' if not version else
                                        f'neither uvx nor ruff {version} is on the PATH; install uv, then run this again'))
        return False
    done = subprocess.run([*command, 'check', '--quiet', str(REPO)], cwd=REPO, capture_output=True, text=True)
    for line in (done.stdout + done.stderr).strip().splitlines():
        print('  ' + line)
    print(f'  ruff {version}: ' + ('no findings' if done.returncode == 0 else 'findings above'))
    return done.returncode == 0


CHECKS = {'architecture': check_architecture, 'manifest': check_manifest, 'boundaries': check_boundary,
          'lint': check_lint}


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument('checks', nargs='*', metavar='CHECK', help='any of: ' + ', '.join(CHECKS))
    parser.add_argument('--list', action='store_true', help='name the checks and stop')
    args = parser.parse_args()
    if args.list:
        print('\n'.join(CHECKS))
        return 0
    unknown = [name for name in args.checks if name not in CHECKS]
    if unknown:
        parser.error('unknown check(s): ' + ', '.join(unknown))
    failed = []
    for name in args.checks or CHECKS:
        started = time.monotonic()
        print(f'== {name}', flush=True)
        passed = CHECKS[name]()
        print(f'   {"passed" if passed else "FAILED"} in {time.monotonic() - started:.1f} s', flush=True)
        if not passed:
            failed.append(name)
    print('All checks passed.' if not failed else 'Failed: ' + ', '.join(failed))
    return 1 if failed else 0


if __name__ == '__main__':
    sys.exit(main())
