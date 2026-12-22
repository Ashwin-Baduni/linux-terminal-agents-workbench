# Working on this repository

This repository is the only source of an Ubuntu terminal setup, a mouse-driven tmux Workspace and an agent relay. Machines are installed from it with `./install.sh`; nothing is edited where it is installed. Most changes are made by coding agents, so each rule below says how it is checked; "review" means an agent or person checks it by reading, because no script does yet. Private notes, credentials, conversations and installed runtime state stay outside the repository.

[docs/index.md](docs/index.md) maps every document. Before you change a part, read its standard and its failure table:

| You touch | Read first |
|---|---|
| The relay: `payload/agents/`, relay code in `payload/workspace/` | [standards/relay.md](docs/standards/relay.md), [failure-modes/relay.md](docs/failure-modes/relay.md) |
| Anything a person sees: menus, dialogs, the strip, labels, terminal output, themes | [standards/colours-and-ui.md](docs/standards/colours-and-ui.md), [failure-modes/dialogs-and-palette.md](docs/failure-modes/dialogs-and-palette.md) |
| The Workspace: `payload/workspace/` | [failure-modes/workspace.md](docs/failure-modes/workspace.md) |
| Tests: `tests/` | [standards/testing.md](docs/standards/testing.md) |
| The installer and `manifests/` | [install.md](docs/install.md), [failure-modes/installer.md](docs/failure-modes/installer.md) |
| Any code | [standards/coding.md](docs/standards/coding.md) |
| A plan, a commit, a release, an install onto a machine | [standards/process.md](docs/standards/process.md) |
| A choice between options, or a rule the owner sets | [decisions/README.md](docs/decisions/README.md) |

## Rules

Each rule has an ID that checks, reviews and commit notes use.

- **S1 One source.** Change code only in this checkout. Never edit installed copies under `~/.local` or `~/.config`. Checked by `./install.sh --check`, which lists every installed file that differs from this checkout.
- **S2 Every relay shape.** A change to relay behaviour reaches the two-agent pair, the three agents and the four agents in the same change, with tests for each. An exception is named in a decision record and marked in its test. Checked by review of the plan's "Pair, three and four" section and of the tests.
- **S3 One palette.** Write no colour outside `payload/workspace/palette.py`. A file that cannot import it is a declared copy in `manifests/standards-allowlist.toml`. New meaning, new palette entry first. One colour, one meaning. Checked by `scripts/check-colours.py`, `tests/run.py palette` and review.
- **S4 Paint, never hand-colour.** Show text to a person through the palette's painters (`pango()`, `tmux()`, `ansi()`/`terminal()`), so role words, "you" and times are coloured everywhere. Checked by `scripts/check-colours.py` (it finds literals, not a painter that was never called), a test per new surface, and review.
- **S5 24-hour clock.** Every time is shown as `17:35` or `17:35:08`: no `%I %l %p %r %X %c`, no am/pm, no "o'clock", no `1h05m`. Checked by `scripts/check-clock.py`.
- **S6 Tests never reach the real desktop.** A test opens windows only on a virtual display it started. It uses a scratch home, its own tmux socket (never `workspace` or the default one), its own relay state and stand-ins for power-off, save, `systemctl`, `gsettings` and notifications. It runs this checkout's code, never the installed copy, and ends every process it started. Checked by `tests/support.py` (a staged home, no `DISPLAY`, a `WAYLAND_DISPLAY` that leads nowhere) and review.
- **S7 Nothing private.** Keep out owner, client, project and machine names, home paths, personal emails, conversation or relay ids, and reasons that name a person. Run `scripts/check-public.py --history`, with private patterns kept outside the repository, and read the diff.
- **S8 One change is complete.** Ship together: the code, a test that fails without it, the user docs (`docs/`, `SUMMARY.md`, README demos), a failure-table row for any new way to fail, and a decision record when a choice was made. Comments say what and why. They never say who or when, and link a record as `decision: <slug>`. Checked by review against [the checklist](docs/standards/process.md#a-complete-change).
- **S9 Plan before bigger work.** Anything bigger than a quick fix starts from a plan, scaled to the cost of the work, that says what each step is expected to give, what can go wrong and how it would show, the fallback, the cheapest test first and when to stop. A few lines do for an hour's change; relay changes and releases use the full template. A planning agent stops at the plan; executors follow it. A second agent reviews the plan once, before building; its changes are adopted, then the work is built and only the tests the change reaches run (`tests/run.py --changed`). Code is not sent back for review round after review round (decision: test-what-changed). Template: [standards/process.md](docs/standards/process.md#plans). Checked by review.
- **S10 Handed-over files are frozen.** Never edit a plan, brief or note another agent may be working from. Write `<name>-2.md` and say what it adds. Checked by review.
- **S11 Times come from the clock.** Run `date` before you write a time into a log, plan, record or report. Checked by review.
- **S12 Releases.** Name pushes to `main` `Official release vX.Y.Z`: the last release plus one in the last number, which stops at 9: after it the middle number goes up and the last starts again at 0 (v4.1.9, then v4.2.0). A bigger jump happens only on the owner's word. Add no co-author or "generated with" lines. Each release updates `.agent_log.md`, `SUMMARY.md` and `docs/verification.md` with real counts. Checked by review; `scripts/check-public.py --history` checks commit identities.
- **S13 Installing onto a machine.** Install only from this checkout, after its tests pass. Run `./install.sh --check` for the components you will install, read the plan, then run `--install`, then commit and push what you installed. Install a change that is not relay-compatible only when no relay is running; a version 4 relay from v4.1.1 on keeps its own release, so a library-only install goes ahead past it (decision: relays-keep-their-release). Never install onto the real home to test; use `--target-home`. Checked by review.
- **S14 Visible agents only.** Nothing keeps an agent running without a window. Relay agents never start other agents or terminals, and panes are named `Agent N`. Checked by the Workspace and relay suites and review.
- **S15 Keep earlier work.** Never overwrite or delete an earlier plan, record or result. A new direction is a new file, and a replaced decision is marked `superseded`. Checked by review.
- **S16 No window nobody asked for.** An agent never opens a window on the real screen that nobody asked for: a test, a scripted run, a Workspace menu or dialog, relay controls or a relay picker, zenity, a GTK program. Run those with `DISPLAY` unset and `WAYLAND_DISPLAY` naming no socket (`env -u DISPLAY WAYLAND_DISPLAY=no-screen <command>`), or on a virtual display you started. Unsetting `WAYLAND_DISPLAY` is not enough: GTK then falls back to the desktop's own socket. Opening a finished result for the person who asked to see it (`xdg-open` on a page, picture or document) is allowed and expected. Checked by review.

Working on a shared machine: run one shell action per command, with no loops or nested commands, also when it only reads. Never chain a delete, and give it a literal path you have just listed. More in [process.md](docs/standards/process.md#working-on-a-shared-machine).

## Commands

```bash
tests/run.py --quick                  # every suite but the slow relay one, in a scratch home
tests/run.py relay four safety conformance legacy-split   # when relay behaviour changes
tests/run.py --changed                # while working: the suites whose inputs the change touches (decision: changed-two-selections)
tests/run.py --changed --wide --report <file>   # before a release, once: the wide selection, in lanes and 4 shards; never full runs over and over (decision: test-what-changed)
scripts/check-colours.py              # S3, S4 (--self-test checks the check itself)
scripts/check-clock.py                # S5
scripts/check-public.py --history --patterns <private file outside the repo>   # S7
tools/ci/checks.py                    # the map, the manifests, the import boundaries and lint (pinned ruff, through uvx)
./install.sh --check                  # what an install would change; S1 drift
```

Keep installation instructions and `SUMMARY.md` true to verified behaviour, and say clearly which results come from offline tests and which from a real desktop. Read `manifests/components.toml` and `manifests/files.toml` before changing the installed layout. Account for every shipped file, third-party licences included. When transaction code changes, journal before mutating and exercise failure recovery.
