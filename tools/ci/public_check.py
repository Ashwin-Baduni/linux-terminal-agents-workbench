#!/usr/bin/env python3
"""scripts/check-public.py, as the CI workflow runs it. Same arguments, same checks (secrets, email addresses, UUIDs,
real home folders, forbidden files, commit identities, the generic patterns), no private patterns file. Two
differences, both narrow and both printed:

  - On a hosted runner (GITHUB_ACTIONS=true) the patterns built from the machine's own account are left out, the user
    name and the home folder. The runner is a throwaway machine whose account is a common word ("runner", "root"),
    and the repository's own text uses those words ("the test runner"), so the check would flag clean files. The
    machine's host name and git identity stay in.
  - The findings in KNOWN_FINDINGS are left out, and counted in the summary line. Each is one commit made before the
    no-reply identity was in use: published history stays as it is, and a check that fails on it forever is no check.
    A finding is matched by its commit and kind only, so the same fault in any other commit still fails.

Anywhere else, with nothing in KNOWN_FINDINGS to match, this is exactly scripts/check-public.py.

  tools/ci/public_check.py --history
"""
import importlib.util
import os
from pathlib import Path
import sys

REPO = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(REPO / 'scripts'))
sys.path.insert(0, str(REPO))
import public_scan  # noqa: E402

ACCOUNT_PATTERNS = ('this user name', 'this home folder')   # keys of public_scan.machine_patterns()
# The start of a finding's text, without the private part of it (the address), and why it is left out.
KNOWN_FINDINGS = {
    'commit 3b113f3baa author: email address ':
        'a merge made on GitHub before the no-reply identity was set up; it is in the published history',
}


def load_check():
    """scripts/check-public.py as a module (its file name has a dash)."""
    spec = importlib.util.spec_from_file_location('check_public', REPO / 'scripts/check-public.py')
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def without_known(check):
    """check(...) -> (findings, summary), with the KNOWN_FINDINGS taken out of the findings and counted in the summary."""
    def filtered(*args, **kwargs):
        findings, summary = check(*args, **kwargs)
        kept = [finding for finding in findings if not any(finding.startswith(start) for start in KNOWN_FINDINGS)]
        left_out = len(findings) - len(kept)
        return kept, summary + (f' ({left_out} known finding(s) left out)' if left_out else '')
    return filtered


def main():
    if os.environ.get('GITHUB_ACTIONS') == 'true':
        real = public_scan.machine_patterns
        public_scan.machine_patterns = lambda: {kind: pattern for kind, pattern in real().items()
                                                if kind not in ACCOUNT_PATTERNS}
    module = load_check()
    module.check = without_known(module.check)
    return module.main()


if __name__ == '__main__':
    sys.exit(main())
