#!/usr/bin/env python3
"""One entry point for the repository's own checks, the same locally (git hooks) and in CI.

  tools/ci/checks.py              run every check; exit 1 when one fails
  tools/ci/checks.py --list       name the checks
  tools/ci/checks.py NAME ...     run only the named checks

Checks (standard library only, a few seconds in total):
  architecture  manifests/architecture.toml: every file in exactly one code component, shipped files in their bundle
  manifest      manifests/files.toml and components.toml: installer.manifest.problems()
  boundaries    the edges between code components (tools/ci/check_boundaries.py)

A new check registers in CHECKS below: a function that prints what it found and returns True when it passed.
"""
import argparse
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


CHECKS = {'architecture': check_architecture, 'manifest': check_manifest, 'boundaries': check_boundary}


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
