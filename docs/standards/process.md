# Process

How work moves from an idea to the machine: plans, a complete change, commits and releases, installing, publication. Decision: [single-source](../decisions/single-source.md).

## The flow

1. **Plan** anything bigger than a quick fix (below). A quick fix touches one part, needs no choice between options, and its test is obvious.
2. **Change** the code here, in this checkout, with its tests, docs and records (see "A complete change").
3. **Test** what changed in a scratch home: the suites in [testing.md](testing.md#what-to-run), plus the colour and clock checks.
4. **Install onto the machine** when the change should run there (see "Installing onto a machine").
5. **Commit and push** as a release (see "Commits and releases").

## Plans

A plan is a file, written before the work, that lets the agents who carry it out continue and change course by its own rules. A planning agent writes it and stops; an orchestrator and a coder carry it out and do not redesign it. The owner's approval of a plan is not an order for the planning agent to start.

A full plan has these sections. Relay changes and releases use all of them, and review fails such a plan without them. A change of an hour or two needs only a short plan that answers the same questions: what each step should give, what can go wrong and the turn for it, the cheapest test, and when to stop and ask.

```markdown
# <What this plan does> (plan, <date from `date`>)

## Goal and scope        what is in, what is out, which rules and decisions apply
## What exists now       files, tests and behaviour, read from the code, not from memory
## Steps                 for each: what is done, the expected result (a number where there is one),
                         the cheapest test that shows it, and the stop rule
## Pair, three and four  (relay work only) what each shape gets, and the tests for each
## What can go wrong     | what | how it would show | caught before the cost is spent? | the turn |
## Decisions             choices made, with the rejected options (each becomes a decision record)
## Docs touched          which docs, tables and demos change
## When to stop and ask  the few cases where the executors ask instead of deciding
```

- Run the cheapest test that can decide first. Every long job gets an early look and a rule that can stop it.
- Hunt failures on purpose: give the code broken inputs and check that it fails gracefully.
- Trace a fault to the step that causes it by changing one thing at a time.
- Record wins and dead ends alike. Afterwards, compare the forecast with the result and say plainly what was not proven.
- Plans that hold private context stay outside the repository. What they decided goes into decision records.

## Handed-over files are frozen

Once another agent may be working from a plan, brief or note, never edit it. Write the next one as `<name>-2.md`, `<name>-3.md` and so on. It starts with what it adds and the commit it follows. A note that changed while another agent was working from it left that agent unable to tell what was new.

## Keep earlier work

Earlier plans, records, results and logs are never overwritten or deleted. A new direction is a new file. A decision that changes gets a new record, and the old one is marked `superseded by <slug>`.

## A complete change

One commit holds all of it. Review checks it with this list.

- [ ] **Code**, in this checkout only.
- [ ] **A test that fails without the change**, run against the old code.
- [ ] **Relay changes:** every shape (pair, three, four), or a named exception ([relay.md](relay.md)). Note whether the change is relay-compatible.
- [ ] **User docs:** `docs/` for what a person sees or does, `SUMMARY.md` "Known and left open" for limits, README demos (`docs/media/make_demos.py`) when a picture shows it.
- [ ] **A failure-table row** for every new way to fail ([failure-modes/README.md](../failure-modes/README.md)).
- [ ] **A decision record** for every choice between options and every rule the owner set ([decisions/README.md](../decisions/README.md)), linked from the code as `decision: <slug>`.
- [ ] **Manifests:** a new installed file is in `manifests/files.toml`; a new package or service in `manifests/components.toml`; third-party material in `manifests/third-party.toml` with its licence.
- [ ] **Checks pass:** tests, `tools/ci/checks.py` (lint included), `scripts/check-colours.py`, `scripts/check-clock.py`, `scripts/check-public.py`.

## Commits and releases

- Commits go to `main` once checks pass; this repository has one maintainer, so it needs no review branch.
- A pushed commit is named **`Official release vX.Y.Z`**. Take the last release from `git log` and add one to the last number. The last number stops at 9: after it, the middle number goes up and the last starts again at 0, so v4.1.9 is followed by v4.2.0. A bigger jump (v3) is made only on the owner's word.
- The commit body lists what changed by part, and for relay changes `Shapes: both` or `Shapes: four only (decision: <slug>)` and `Relay-compatible: yes|no`.
- No `Co-Authored-By`, no "Generated with" line, no other attribution. The author is the repository's GitHub no-reply identity.
- Each release adds an entry to `.agent_log.md`, refreshes `SUMMARY.md`, and puts the real counts from the test log at the top of `docs/verification.md`.
- Before pushing, once: `tests/run.py --changed --wide --report <file>`, `tools/ci/checks.py` (the map, the manifests, the import boundaries and lint), `scripts/check-colours.py`, `scripts/check-clock.py`, and `scripts/check-public.py --history --patterns <file outside the repository>`; then read the staged diff. A pattern scan cannot recognise every secret. Nothing runs on GitHub (decision: checks-run-locally).
- **A planned batch of releases.** For a planned batch with one install and push, run each change's failing example at its step, then run wide once against the commit before the batch, covering every change in the final candidate, and record earlier commits as tested together only. An intermediate install or push ends the batch and requires its own gate. A check the batch needs stays due even where an intermediate edit was reverted: the selection compares end points only (decision: [a-small-release-tests-little](../decisions/a-small-release-tests-little.md)). While a batch is built, a change to the runner, the selector or the map makes every `--changed` run a full one: run the failing examples and the selector's own tests by name instead.
- When the release label was narrowed by its proof, check that the committed `release.py` is the file the run tested: the report's `label_proof` gives its hash.
- **One expensive pass for a batch.** Use focused examples while working. A change of look is shown to the owner from the checkout, through the product's own code, before the gate. Then write the label, the log heading and the documents, build the views deck once, and run the gate.

## Installing onto a machine

The machine runs what this checkout installs; nothing is edited where it is installed.

1. Install from this checkout once its tests pass, with nothing in it you do not mean to install (`git status`).
2. `./install.sh --check`, with the same `--only` list you will install: read the plan. Expect only the files the change touched, and no package, setting or service you did not intend.
3. **Is a relay running?** A version 4 relay started under v4.1.1 or later runs its own release to the end (decision: relays-keep-their-release), so an install that changes only the library goes ahead past it. Any other relay, or a change to an entry program, the rules, the hook settings or what relays share, still meets the old risk: hooks run the newly installed code against a relay that started with the old. Install a change marked `Relay-compatible: no` only when no such relay is running. The installer checks this itself: it refuses to change what a running relay reads, and says which relay; `--force-while-relay-runs` overrides it, for a change that is relay-compatible.
4. `./install.sh --install`, with the same list. It prints the backup folder, and `./install.sh --rollback last` undoes the install.
5. `./install.sh --check` again, with the same list: it should report nothing to do. Anything else is drift; find its cause before going on.
6. Commit and push what you installed (see "Commits and releases"), so the machine runs a revision anyone can find.

Never install onto the real home as a test. Tests use `--target-home` or the runner's scratch home.

## Publication

The repository is public. Private notes, private scan patterns, plans with private context, and scratch work stay outside it: in a folder outside the checkout, or in `.scratch/`, which `.gitignore` leaves out for every clone (as it does `.claude/worktrees/`). See S7 in [AGENTS.md](../../AGENTS.md) and [maintenance.md](../maintenance.md).

## Working on a shared machine

- Run one shell action per command, with no loops or nested commands, also when it only reads. Give a delete its own command, with a literal path you have just listed.
- Open no window on the real display that nobody asked for (S16 in [AGENTS.md](../../AGENTS.md)): run tests, scripted runs, menus, dialogs and relay pickers with `DISPLAY` unset and `WAYLAND_DISPLAY` pointing at a name with no socket, or on a virtual display you started. Opening a finished result for the person who asked to see it (`xdg-open` on a page, picture or document) is allowed and expected. Run no tmux command against the socket `workspace`, which holds the person's live sessions; trials use a socket of their own.
- Write times from `date`, never from memory or estimate. Where the time is already past, write "about" and its source.
- Background work gets a check-in and a way to wake you on failure, not a timer that kills it.
- Start jobs that are heavy on memory, the GPU or threads through the machine's resource budget where one exists.
