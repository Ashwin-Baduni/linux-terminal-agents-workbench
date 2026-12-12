# Shared memory

Claude Code and Codex share one memory in `~/ai-memory`. The installer creates its working rules, the `ai-memory` helper, the relay's role files and empty indexes. It never brings another person's notes, conversations, project registrations or credentials into your account.

## What a fresh install creates

```text
~/ai-memory/
  MEMORY.md                   the global index; the working rules sit in one marked block near its top
  rules/
    README.md                 the list of working rules
    memory-scopes.md          one note per rule, eleven in all
    one-command-at-a-time.md
    ...
  repo-visibility.md          the list of public folders; it starts empty
  relay-controls/             each relay role's rules and words (with the agents component)
    v3/
      README.md
      four/<role>/            orchestrator, researcher, auditor, coder: four files each
    legacy/
      pair/<role>/            orchestrator, coder: 1-brief.md
  projects/                   empty; ai-memory link adds one folder per project
```

| Part | What it is for | Whose it is |
|---|---|---|
| `MEMORY.md` | Loads into every session of both agents. It holds the rules block, then your index of global notes (`## Index`) and the list of project memories (`## Projects`). | Yours and your agents', except the block |
| The rules block | The memory rules in short form, and one line per working rule with a link to its note. | The workbench: change it in its checkout |
| `rules/` | Each working rule in full: the rule, why it exists, and how to apply it. | The workbench, until you change a note |
| `repo-visibility.md` | Which folders are public. Every folder it does not list is private, and OpenCode runs only in a listed one. | Yours: installed once, never updated |
| `relay-controls/` | What each relay role may type and what it gets, rendered from the relay's own code. | The workbench: change the relay's code |
| `projects/<name>/` | One project's notes. | Yours |

Global facts belong at the top level. Project facts belong in `projects/<name>/`. Both agents use the same files. Claude's global instructions import the shared index; Codex's global instructions link to it or gain a reference when instructions already exist. An existing Codex override receives the reference too.

## The working rules

The eleven rules cover where a fact goes, one shell action per command, heavy and long jobs, planning before bigger work, keeping earlier work, visible agents, private by default, times from the clock, showing results, keeping a project's files in its folder, and changing the workbench. They are written for anyone: no names, machines, folder lists or resource numbers. The rule on heavy jobs points to `agent-budget` for this machine's limits.

### The block in MEMORY.md

The installer keeps one block between these two lines:

```text
<!-- BEGIN LINUX TERMINAL AGENTS WORKBENCH: memory rules -->
<!-- END LINUX TERMINAL AGENTS WORKBENCH: memory rules -->
```

- A new memory starts from the starter index, which already holds the block.
- An existing `MEMORY.md` without the block gets it after its first heading and the paragraph under it. A file that does not start with a heading gets it at the very top.
- When the block is there, a later install replaces only the text between the markers. No byte outside them changes, and a second install changes nothing.
- The block is at most 4 KiB, because it loads into every session.
- Text you edit inside the markers does not stay. `./install.sh --check` says the block was changed by hand, and `--install` puts the repository's text back and keeps your version in the backup. Put your own rules outside the markers.
- Damaged markers stop the installer: a second block, one marker without the other, the END line before the BEGIN line, or a marker that shares its line with other text. `--check` and `--install` both name the file and change nothing. Leave one BEGIN line and one END line, in that order, and run the installer again.
- A `MEMORY.md` that is a symlink is refused too. Put the file it points to in its place.

Where a note of your own and a rule disagree, yours wins on this machine. The block says so to every agent.

### The rule notes

The notes in `~/ai-memory/rules/` follow the repository while you leave them alone:

- A missing note is installed.
- A note that is still exactly what the installer last wrote is updated when the repository's version changes.
- A note you changed stays yours. It gets no further updates, and `--check` lists it under `kept` as changed since it was installed.
- A note that was there before the workbench, under a name the workbench ships, stays too. `--check` lists it as not installed by the workbench. To take the workbench's version, move yours away and install again.

The installer tells its own writing apart through the journals in `~/.local/state/workbench/backups/`. Without them, every note that differs counts as yours, and a block changed by hand is still replaced, but without the note that says so.

## Changing a rule

A rule for every machine changes in the workbench checkout, never in `~/ai-memory`:

1. Edit the note in `templates/memory/rules/`. When its short form changes, change its line in `templates/memory/managed-block.md` and in `templates/memory/MEMORY.md` too. The two must stay identical between the markers.
2. Keep it generic: no names of people, companies, projects or machines, no home paths, no dates of incidents, no folder lists.
3. Update the file's digest in `tests/memory/starter/public-sources.toml` (`python3 tests/memory/starter/starter_checks.py --entries` prints the current one). Then run `python3 tests/memory/starter/test_starter_content.py` and `python3 tests/memory/starter/test_starter_privacy.py`.
4. Read the plan with `./install.sh --check --only memory`, then install with `./install.sh --install --only memory`.

A rule that holds only for you or for this machine is a top-level note of your own in `~/ai-memory`, with its line in your index.

## What never ships

The starter is public text. It never holds anyone's notes, names, machines, home folders, email addresses or profile notes, and it never links to a note it does not ship.

`tests/memory/starter/public-sources.toml` lists every file under `templates/memory/` and `payload/agents/relay-controls/` with its origin. A written file carries the digest of its reviewed text. A generated file names the script that renders it. The privacy gate, `tests/memory/starter/test_starter_privacy.py`, fails on a file that is not listed, a listed file that is missing, a written file whose text changed and a generated file that differs from a fresh render. It also fails on private text slipped into a scratch copy: a name, a home folder, an email address, this machine's user name, a symlink, a profile note, a link to a note that does not ship, and patterns kept outside the repository.

Runtime data stays out of the repository: the notes themselves, `~/ai-memory/.git`, the `.ai-memory` markers and `.claude/settings.local.json` files in project folders, and the index lock in `~/.local/state/ai-memory/`.

## The relay's role files

`~/ai-memory/relay-controls/` tells each relay role what it may type and what the relay then does. The files come from `payload/agents/relay-controls/`, which `scripts/build-relay-controls.py` renders from the relay's own code:

- `v3/README.md`: an index of what is in `v3/` and `legacy/`, with links that work from where it sits.
- `v3/four/README.md` and `v3/four/<role>/` for the orchestrator, researcher, auditor and coder: the four-agent relay, version 3. Each role folder holds `1-who-you-are.md`, `2-your-words.md`, `3-examples.md` and `4-when-the-relay-writes-to-you.md`. These files and the README beside them are byte for byte what that relay writes for itself.
- `legacy/pair/<role>/1-brief.md` for the orchestrator and the coder: the brief the two-agent relay types today, word for word, with sample values for the folder, the partner and the relay id. The pair has no reference folder of its own.

The agents component installs them and brings the memory along. An installed role file is replaced when it differs, with a backup, like any other installed file, and `--check` lists a hand edit as a change. Only the versioned folders are written. A `relay-controls/<role>/` folder or `README.md` left by an older relay stays as it is.

To change them, change the relay's code, then run `scripts/build-relay-controls.py`. With `--check` it only compares, and exits 1 when a checked-in file is missing, differs or is extra. `tests/agents/test_controls_projection.py` fails when the files drift from the code.

**Known limit:** a relay started today still writes its role files to `~/.local/share/agent-pair/relay-controls/` (or the folder `AGENT_PAIR_CONTROLS` names) and points its agents there. The copies in `~/ai-memory/relay-controls/v3/four/` hold the same text, but no running relay names them yet. The next release moves new relays to the installed folder, with each relay session pinned to the version it started with.

## Memory from an earlier install

An earlier install's `MEMORY.md` is not migrated. Its heading and first paragraph stay, the block goes right after them, and the rest follows unchanged. The earlier starter carried the memory rules as plain text, so they may now appear twice: once in the block and once below it. Trim the old copy below the block when you like, and never edit inside the markers.

## Connect a project

From the project's top folder:

```bash
ai-memory link example-project
ai-memory where
```

```text
~/ai-memory/projects/
  example-project/
    MEMORY.md                 this project's index, created by ai-memory link
```

The helper writes a one-line `.ai-memory` marker naming the project memory and configures Claude's local `autoMemoryDirectory`. These machine-specific files are ignored by Git. Codex follows the shared rules: find the marker in the current folder or its ancestors, read that project's index, and read the relevant notes before relying on them.

`ai-memory link` adds the project's line to `MEMORY.md` while it holds a lock on the index. The installer takes the same lock before it changes anything in `~/ai-memory`, so the two take turns and neither loses the other's lines. Agents and editors that write `MEMORY.md` directly take no lock. The installer and a rollback check the index again right before they replace it, and stop or work around a change they find there, but a write in the last moment before the replacement can still be lost ([install.md](install.md#the-memory-index-lock)).

The name in `.ai-memory` is stable. Renaming or moving the project folder leaves its notes in the same place. Run `ai-memory link` in the moved folder to refresh its registered location, then use `ai-memory status` to check the links. A second copy of a project should have its own memory name unless you are deliberately reconnecting the moved original.

You can tell a new agent to look for a project under `~/ai-memory/projects/`. It need not recover the old working-directory path to find the notes.

## Reinstalling Linux

Back up `~/ai-memory` privately, including its local `.git` directory if you want its history. Restore it into your new home. Reinstall this workbench, then run `ai-memory link example-project` in each restored or recloned project folder. A fresh clone does not contain the ignored marker or local Claude settings.

The installer keeps an existing memory's notes and index. It adds or updates only the rules block, the rule notes it manages and the relay's role files, and installs the machinery around them. Notes containing machine-specific paths may still need updating when the user name or directory layout changes.

## Local history

The snapshot timer commits changes every fifteen minutes. To save now:

```bash
ai-memory snapshot
git -C ~/ai-memory log --oneline
systemctl --user status ai-memory-snapshot.timer
```

The helper never pushes this history. Local history can recover an overwritten note; a separate private backup is needed to survive a lost disk or reinstall. Never add the notes, this history or credentials to the public workbench repository.
