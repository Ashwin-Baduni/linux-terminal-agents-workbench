# What a test reads is observed, not declared by it

- Status: accepted
- Date: 2026-12-23
- Applies to: `tools/ci/reads.py`, `tests/run.py` (each script's `reads`, `reads_unknown` and `observed` in the report, and the lists a run ends with)
- Enforced by: `tests/repo/test_reads.py`

## Decision

1. **Before a script runs, every shipped file of its staged home gets an access time long past;** the files whose time moved while it ran were read. A replaced or removed file is unknown. Where a read does not move an access time, the script is `not measured`.
2. **A script that reads the checkout, stages homes of its own or shared its home is `partly measured`:** the observation does not see all it reads.
3. **A run ends with the count of shipped files a script read that the map does not declare for its suite,** grouped by folder on a few lines, and how many of them the narrow choice would leave the script out for. The report file names every one with the scripts that read it. A script that read most of the tree (a copy or a hash) is only counted.
4. **Loading a file is not testing it.** A test that starts a program loads the whole library behind it and checks a small part; such a read is no reason to select the script. The wide gate before a release runs what the narrow choice leaves out.
5. **It is a finding aid.** It changes no choice and no run fails because of it. What it cannot see (a file only looked for, a branch not taken, a read in the checkout) stays written by hand in the map.

## Why

The map of what each suite reads was written by hand and had holes that two releases ran into. Four were known and are now declared. The first full run listed 108 shipped files read without a declaration, far more than is worth mapping blindly: most are a whole library imported by a program a test starts, and declaring them all would make the narrow choice nearly the wide one.

## Options considered

- **Chosen:** access times of the staged home, reset before each script.
- **Rejected:** choosing tests from the observed reads. A branch not taken and a file only looked for are never seen.
- **Rejected:** line coverage, and a Python audit hook: neither sees what another program reads.

## Consequences

- A gate's report names, per script, what was seen read. Deciding which of the listed files belong in the map is a separate, reviewed step.
