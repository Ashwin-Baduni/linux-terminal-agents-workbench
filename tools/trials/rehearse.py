#!/usr/bin/env python3
"""The free rehearsal before the live trials: the pre-flight, then both scripts through the harness with stand-in
agents behind the trial's launch line, each judged by the checker. One line per run at the end.

  tools/trials/rehearse.py                    the legacy relay (a pair; four agents on version 3)
  tools/trials/rehearse.py --relay v4         version 4, once packages E and F2 are in the candidate
  tools/trials/rehearse.py --scripts pair     one script only

Start it as run.py is started (agent-budget, no screen, outside tmux). Every run keeps its own folder under the runs
root. Exit 0 when the pre-flight and every rehearsal pass, 1 otherwise. A routing or privacy fault here is the code's:
stop before any paid turn.
"""
from __future__ import annotations

import argparse
from pathlib import Path
import subprocess
import sys

HERE = Path(__file__).resolve().parent


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument('--relay', choices=('legacy', 'v4'), default='legacy')
    parser.add_argument('--scripts', choices=('pair', 'four', 'both'), default='both')
    parser.add_argument('--runs-root', type=Path)
    parser.add_argument('--owner-home', type=Path)
    parser.add_argument('--desktop-tmux', type=Path)
    parser.add_argument('--candidate', type=Path)
    args = parser.parse_args(argv)
    shared = ['--relay', args.relay]
    for flag, value in (('--runs-root', args.runs_root), ('--owner-home', args.owner_home),
                        ('--desktop-tmux', args.desktop_tmux), ('--candidate', args.candidate)):
        if value:
            shared += [flag, str(value)]
    chosen = ('pair', 'four') if args.scripts == 'both' else (args.scripts,)
    results = []
    code = subprocess.run([sys.executable, str(HERE / 'preflight.py'), '--shape', args.scripts, *shared]).returncode
    results.append(('pre-flight', {0: 'PASS'}.get(code, 'FAIL')))
    if code == 0:
        for script in chosen:
            code = subprocess.run([sys.executable, str(HERE / 'run.py'), '--script', script, *shared]).returncode
            results.append((f'rehearsal {script}', {0: 'PASS', 1: 'FAIL', 2: 'INCONCLUSIVE'}.get(code, 'ERROR')))
    print('\nRehearsal (' + args.relay + ' relay):', flush=True)
    for what, verdict in results:
        print(f'  {verdict:12} {what}', flush=True)
    return 0 if all(verdict == 'PASS' for _, verdict in results) else 1


if __name__ == '__main__':
    sys.exit(main())
