#!/usr/bin/env python3
"""scripts/check-public.py with the known findings of published history left out. Same arguments, same checks
(secrets, email addresses, UUIDs, real home folders, forbidden files, commit identities, the generic patterns). One
difference, printed: the findings in KNOWN_FINDINGS are left out, and counted in the summary line. Each is one commit
made before the no-reply identity was in use: published history stays as it is, and a check that fails on it forever
is no check. A finding is matched by its commit and kind only, so the same fault in any other commit still fails.
With nothing in KNOWN_FINDINGS to match, this is exactly scripts/check-public.py. Run by hand before a release
(decision: checks-run-locally).

  tools/ci/public_check.py --history [--patterns FILE]
"""
import importlib.util
from pathlib import Path
import sys

REPO = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(REPO / 'scripts'))
sys.path.insert(0, str(REPO))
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
    module = load_check()
    module.check = without_known(module.check)
    return module.main()


if __name__ == '__main__':
    sys.exit(main())
