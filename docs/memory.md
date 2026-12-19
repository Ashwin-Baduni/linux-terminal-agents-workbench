# Shared memory

Claude Code and Codex share one memory in `~/ai-memory`. The installer creates its working rules, the `ai-memory` helper, the relay's role files and empty indexes. It never brings another person's notes, conversations, project registrations or credentials into your account.

## What a fresh install creates

```text
~/ai-memory/
  MEMORY.md                   the global index; the working rules sit in one marked block near its top
  global/                     empty; every note not tied to a project, one file each
  projects/                   empty; ai-memory link adds one folder per project
  rules/
    README.md                 the list of working rules
    memory-scopes.md          one note per rule
    one-command-at-a-time.md
    ...
  relay-controls/             each relay role's rules and words (with the agents component)
    v3/
      README.md
      four/<role>/            orchestrator, researcher, auditor, coder: four files each
    v4/
      README.md
      pair/                   README.md, and orchestrator, coder: four files each
      four/                   README.md, and orchestrator, researcher, auditor, coder: four files each
    legacy/
      pair/<role>/            orchestrator, coder: 1-brief.md
  repo-visibility.md          the list of public folders; it starts empty
```

In the repository, [`templates/memory/`](../templates/memory/README.md) mirrors this tree one to one. The top level holds this structure and nothing else. `repo-visibility.md` stays there because `agent-pair is-public`, which the `opencode` wrapper asks, reads it at `~/ai-memory/repo-visibility.md`.

| Part | What it is for | Whose it is |
|---|---|---|
| `MEMORY.md` | Loads into every session of both agents. It holds the rules block, then your index of global notes (`## Index`, one line each: `- [Title](global/file.md) — hook`) and the list of project memories (`## Projects`). | Yours and your agents', except the block |
| The rules block | The memory rules in short form, and one line per working rule with a link to its note. | The workbench: change it in its checkout |
| `global/` | Every note not tied to one project: the person, their preferences, this machine, rules of their own. | Yours |
| `projects/<name>/` | One project's notes, with the project's own `MEMORY.md` index. | Yours |
| `rules/` | Each working rule in full: the rule, why it exists, and how to apply it. | The workbench, until you change a note |
| `relay-controls/` | What each relay role may type and what it gets, rendered from the relay's own code. | The workbench: change the relay's code. A `v4/` file you change stays yours |
| `repo-visibility.md` | Which folders are public. Every folder it does not list is private, and OpenCode runs only in a listed one. | Yours: installed once, never updated |

Global notes belong in `global/`. Project notes belong in `projects/<name>/`. Both agents use the same files. Claude's global instructions import the shared index; Codex's global instructions link to it or gain a reference when instructions already exist. An existing Codex override receives the reference too.

## Tidy the top level

A memory from before `global/` existed keeps its global notes at the top level. `ai-memory status` warns about every such note, and `ai-memory tidy` moves them.

**First close every editor and agent session that writes to the memory.** Tidy changes nothing while a program has a file in `~/ai-memory` open for writing. It looks this up in `/proc` (its git history aside). It also refuses while it cannot tell: a program whose open files `/proc` does not show (an agent session, for example), or a `/proc` it cannot read. It names each such program by pid and command. Some programs hide their open files but hold no note, and these do not stop it:
- a zombie or dead process (state `Z` or `X` in `/proc/<pid>/stat`) with a single thread, which holds no files at all. A zombie leader whose worker thread still runs does stop it, even when `/proc` lists no descriptors for it.
- `ssh-agent`, `gpg-agent` and `(sd-pam)`.

A process whose state cannot be read is not taken for a zombie, and a name that is not UTF-8 is shown with a replacement character. A descriptor that a busy program closes while tidy reads the list counts as closed, but only when both its names in `/proc` are certainly gone (an error looking them up proves nothing) and the process's `stat`, read again, does not show a leader that has exited while other threads live on. Any other descriptor it cannot read counts as "cannot tell". It checks again right before each file it rewrites.

**Your service manager (`systemd --user`) stops tidy unless you pass `--trust-service-manager`.** Tidy cannot see the manager's open files. A service can leave a file with it, for example its output or a stored descriptor kept across a restart, so tidy cannot establish that the manager holds no note. With `--trust-service-manager` you assert that no service writes to `~/ai-memory` and that a verified backup of `~/ai-memory` exists. Tidy prints that line, in the dry run too. It then passes over the manager only when both checks, asked of `systemd` itself and not read from a command line any program could copy, still hold:
- the process is the main pid of `user@<uid>.service`;
- every descriptor store of your units is empty: `systemctl --user show '*' --all --property=NFileDescriptorStore --value` gives only zeros.

If `systemctl` fails, takes longer than 5 seconds, or answers with anything but numbers, tidy cannot tell, and it stops. Without the flag, the refusal names the manager, the flag and this precondition, and `systemctl` is not asked at all.

```bash
ai-memory tidy --dry-run --trust-service-manager
ai-memory tidy --trust-service-manager
```

Tidy is a one-time migration, and these are its preconditions:
1. **A quiet memory.** Close every program that writes to `~/ai-memory`, as above, and keep it closed until tidy is done. The checks narrow the window in which a program could start writing; they cannot close it.
2. **A verified backup.** Take a private copy of `~/ai-memory` outside it, including files git does not track, and check it by restoring one note from it.
3. **A comparison afterwards.** Check that:
   - the moved notes open, and their links lead where they did, both into each note and out of it;
   - the project lines in `MEMORY.md` still resolve, and the rules block appears once;
   - everything else matches the backup.

   A second `ai-memory tidy --dry-run` should find nothing to do.

```bash
ai-memory tidy --dry-run   # what would move and which links would change, and what would stop it; nothing is changed
ai-memory tidy
```

```text
Moved 3 notes into ~/ai-memory/global/:
  machine.md
  setup-notes.md
  user-profile.md
Fixed 10 links in 6 files:
  MEMORY.md (3)
  drafts/idea.md (1)
  global/machine.md (1)
  global/user-profile.md (3)
  projects/demo/MEMORY.md (1)
  projects/demo/decision.md (1)
warning: 1 symlink in ~/ai-memory led to a note that moved into global/ and now leads nowhere (left as it is; point it at the note in global/ or remove it):
  drafts/latest.md -> ../user-profile.md
Outside ~/ai-memory nothing was changed: a path to one of these notes written in a repository or a setting now needs global/ in it.
```

- It moves every `*.md` file at the top level except `MEMORY.md` and `repo-visibility.md`. Folders, other files, hidden files and symlinks stay where they are.
- It fixes every relative link that led to a moved note, in the index, in the project indexes and in any note, and every relative link inside a moved note, so each one still leads to the same file. A path written as `~/ai-memory/<note>.md` follows the note too. Web links and `[[name]]` links stay as they are.
- It holds the index lock, so an `ai-memory link` at the same moment waits and neither loses the other's change.
- It stops before moving anything when `global/` already holds a note of the same name. Merge the two by hand, then run it again.
- It never replaces a file in `global/`, even one an editor saves there while tidy runs. Each move refuses to replace a file (`renameat2` with `RENAME_NOREPLACE`, or a hard link where that is missing). When a note of the same name appears in `global/` during the run, tidy stops at that note: the notes moved before it keep working links, that note and the ones after it stay at the top level, and tidy exits 1 and says which note to merge.
- A symlink in `~/ai-memory` that leads to a note about to move is listed, in the dry run as well. Tidy leaves it as it is, so it leads nowhere afterwards: point it at the note in `global/`, or remove it.
- Before the first move it writes a journal, `~/ai-memory/.tidy-journal.json`. The journal records each note's original place, its state, the fingerprint of its text taken before anything moved, and the fingerprint of the text once its links are fixed. When the tidy process is cut off (killed, or stopped by an error), the next `ai-memory tidy` finishes it from the journal: the moves left over, then every link, including the links inside a moved note to files that stayed at the top level. `ai-memory status` warns while a journal is there. Only a finished run removes it, and the snapshot never commits it.
- Every journal write reaches the disk in a temporary file before it takes the journal's name, and every rename, new name or removal the journal relies on is followed by a sync of the folders involved (`~/ai-memory`, `global/`) before the journal says what comes next. That is as far as tidy can see. Whether a disk and its filesystem keep everything up to a power cut is theirs to say. **After a power cut during tidy, recover from the journal and from the verified backup you took before running it**: run `ai-memory tidy` again, then compare the memory with the backup.
- A name that cannot be read (a disk error) is never taken for a change or for an absent file. During the settling of a swap or the release of a copy, tidy reads every name concerned before it acts. If one cannot be read, it swaps and releases nothing, keeps the journal, names the file and the error, and exits 1. Once the file reads again, `ai-memory tidy` finishes.
- Finishing a move cut off halfway, tidy looks at both names without following symlinks. It removes the old name only when both are plain files and the same file (a hard-link move stopped between its two steps). A symlink in `global/` that leads back to the note is a collision, never the note: the note stays where it is. A pending note that is no longer a plain file at the top level (it became a symlink, say) is left where it is and never read, and tidy names it: moved into `global/`, a relative link would lead somewhere else.
- A moved note that someone edited after tidy began (fixing a link by hand before a retry, for example) keeps its links as they are, and tidy names it, because no one can tell which of its links are new.
- Fixing links never overwrites a save. Before each rewrite tidy records in the journal:
  - the file;
  - a hidden staging file, `.<name>.tidy-staging`;
  - the name the swapped-out text will get, `<name>.tidy-displaced`, beside it;
  - the fingerprints of what it read and of its fix, taken over the raw bytes.

  It writes the fix in full to the staging file and syncs it to disk. It then publishes it under the displaced name in one step that never replaces anything, and only then marks the step ready. Finally it swaps the two names in one step (`renameat2` with `RENAME_EXCHANGE`). If the swapped-out text is not what it read, a save landed meanwhile, and it is swapped straight back. That file, `MEMORY.md` included, then stays exactly as saved: tidy names it, keeps the journal and exits 1, and the next `ai-memory tidy` fixes the links that remain. If the swap back fails, nothing claims success: tidy names both files, keeps the journal and exits 1.
- A copy that a swap took out is never deleted during the run, because an editor could still be writing into it. Tidy keeps every `<name>.tidy-displaced` until the very end of a run that finished its links, or the start of the retry. Then it deletes the copies all together, or none of them, after a preflight in this order:
  1. It looks at both names of each copy, the copy and the live file it belongs to, without following symlinks. Both must be plain files. A live file that became a symlink, even one leading to the copy itself, keeps the copy, just as tidy never takes a symlink for a note.
  2. It finds which programs hold each copy open for writing, by device and inode, so another name for the same file counts too. This happens before any byte is read, so a program that writes and lets go meanwhile shows up in the next step.
  3. It reads every copy and every live file. Each live file must be readable, since otherwise the copy may be the only good text. Both must still be the plain files it looked at.
  4. Only when every copy passed does it delete any. Passing means no program holding it, nothing "cannot tell", and bytes exactly the ones expected.

  Otherwise every copy stays under its name, and tidy says why for each and what to do. It keeps the journal and exits 1. When the live file is missing, unreadable or not a plain file, the advice is to keep the copy, restore or repair the live file (the copy may be the only readable version), check that it opens, and then run tidy again. Only for a copy holding text written after tidy read the file is the advice to merge it and remove the copy.
- When link repair stops (a file that cannot be read, a program that starts writing, a filesystem that cannot swap), tidy reports what it did so far and stops right there. It releases no copy and keeps the journal, so the retry starts from exactly what is on disk.
- Fingerprints are taken over the raw bytes, and notes are read and written as bytes. A save that changes only line endings is a different text, and CRLF line endings stay as they are.
- A run cut off at any point is resolved first by the next `ai-memory tidy`, from the journal, looking at both names before it swaps anything:
  - A staging step that was never marked ready is discarded, and the live file is never touched. A half-written fix never reaches `MEMORY.md`.
  - A save that the swap took out is put back once and named ("Restored the version of … saved while an earlier tidy ran"), and its links are fixed around it.
  - Two different saves at the two names are a conflict: tidy reports it and leaves both exactly as they are, never swapping them, on every retry until the person merges them and removes the copy.

  `ai-memory status` warns about any `*.tidy-displaced` file left behind.
- To decide that no program is writing, tidy treats any error reading an open file's details in `/proc` as "cannot tell", unless the process has ended.
- On a filesystem that cannot swap two names in one step, tidy moves the notes and stops before fixing any link. It keeps the journal and says so. Fix the links by hand (an agent can: a link to a note now in `global/` needs `global/` added, and a relative link inside a moved note needs `../` added), or run `ai-memory tidy` again where swapping works.
- When `~/ai-memory` has its git history, it commits the moves on their own first, so the history shows each one as a rename; the next snapshot holds the fixed links. A failed commit is reported, and the links are fixed all the same. It never starts a history itself.
- Running it again changes nothing. It also finishes a move done earlier by hand: a link that still leads to the top level for a note now in `global/` is fixed. A note moved by hand keeps its own outgoing links, because only the journal records where a note was.
- Nothing outside `~/ai-memory` changes. A path to a moved note written in a repository or a setting needs `global/` added by hand.

## The working rules

The rules cover:
- where a fact goes;
- one shell action per command;
- heavy and long jobs;
- settling technical choices yourself, and what waits for the person's approval;
- planning before bigger work, a quick test before more research, research before a lasting fix, and two agents debating a big decision;
- keeping earlier work;
- visible agents;
- private by default;
- times from the clock;
- showing results;
- keeping a project's files in its folder;
- menu and dialog design;
- live relay tests on the smallest models;
- changing the workbench.

They are written for anyone: no names, machines, model versions, folder lists or resource numbers. The rule on heavy jobs points to `agent-budget` for this machine's limits, and says what to do where it is not installed.

### The block in MEMORY.md

The installer keeps one block between these two lines:

```text
<!-- BEGIN LINUX TERMINAL AGENTS WORKBENCH: memory rules -->
<!-- END LINUX TERMINAL AGENTS WORKBENCH: memory rules -->
```

- A new memory starts from the starter index, which already holds the block.
- An existing `MEMORY.md` without the block gets it after its first heading and the paragraph under it. A file that does not start with a heading gets it at the very top.
- When the block is there, a later install replaces only the text between the markers. No byte outside them changes, and a second install changes nothing.
- The block is at most 4.5 KiB (4,608 bytes), because it loads into every session.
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

A rule that holds only for you or for this machine is a note of your own in `~/ai-memory/global/`, with its line in your index.

## What never ships

The starter is public text. It never holds anyone's notes, names, machines, home folders, email addresses or profile notes, and it never links to a note it does not ship.

`tests/memory/starter/public-sources.toml` lists every file under `templates/memory/` with its origin. A written file carries the digest of its reviewed text. A generated file names the script that renders it. The privacy gate, `tests/memory/starter/test_starter_privacy.py`, fails on a file that is not listed, a listed file that is missing, a written file whose text changed and a generated file that differs from a fresh render. It also fails on private text slipped into a scratch copy: a name, a home folder, an email address, this machine's user name, a symlink, a profile note, a link to a note that does not ship, and patterns kept outside the repository.

Runtime data stays out of the repository: the notes themselves, `~/ai-memory/.git`, the `.ai-memory` markers and `.claude/settings.local.json` files in project folders, and the index lock in `~/.local/state/ai-memory/`.

## The relay's role files

`~/ai-memory/relay-controls/` tells each relay role what it may type and what the relay then does. The files come from `templates/memory/relay-controls/`, beside the rest of what the memory gets, and `scripts/build-relay-controls.py` renders them from the relay's own code:

- `v3/README.md`: an index of what is in `v3/` and `legacy/`, with links that work from where it sits.
- `v3/four/README.md` and `v3/four/<role>/` for the orchestrator, researcher, auditor and coder: the four-agent relay, version 3. Each role folder holds `1-who-you-are.md`, `2-your-words.md`, `3-examples.md` and `4-when-the-relay-writes-to-you.md`. These files and the README beside them are byte for byte what that relay writes for itself.
- `legacy/pair/<role>/1-brief.md` for the orchestrator and the coder: the brief the two-agent relay types today, word for word, with sample values for the folder, the partner and the relay id. A pair under the legacy rules has no reference folder of its own.
- `v4/README.md`, an index of both shapes, and `v4/<shape>/` for relay protocol version 4: `v4/pair/` with a README and a folder each for the orchestrator and the coder, `v4/four/` with a README and a folder each for the four roles. Every role folder holds the same four files as in `v3/four/`, rendered from version 4's own rules (`protocol/controls.py`).

The agents component installs them and brings the memory along. An installed v3 or legacy role file is replaced when it differs, with a backup, like any other installed file, and `--check` lists a hand edit as a change. The v4 files are kept instead, like the rule notes: a file still as the installer last wrote it follows the repository, and a file you changed stays yours, gets no further updates and is listed under `kept`. A rollback leaves it too. Only the versioned folders are written. A `relay-controls/<role>/` folder or `README.md` left by an older relay stays as it is.

To change them, change the relay's code, then run `scripts/build-relay-controls.py`. With `--check` it only compares, and exits 1 when a checked-in file is missing, differs or is extra. `tests/agents/test_controls_projection.py` fails when the files drift from the code.

**Which folder a relay names.** Since v3.0.2 a new relay of four saves `~/ai-memory/relay-controls/v3/four` (or the folder `AGENT_PAIR_CONTROLS` names) in its own config when it starts, and every brief, re-brief and compaction reminder names it, so a relay keeps the folder it began with. It writes only files that are missing there: a file that differs may be yours and stays. When a role's file is still missing, the relay strip says so, with the folder and why. A relay started before v3.0.2 keeps naming the copy it writes itself, `~/.local/share/agent-pair/relay-controls/`.

A relay started under version 4, either shape, pins `<root>/v4/<shape>` in its config when it starts, with root `AGENT_PAIR_CONTROLS_ROOT` or `~/ai-memory/relay-controls`, and writes only the files missing there. It also writes its own read-only copy of the same files into its relay folder, `controls/`, before any member starts. An OpenCode member in a version 4 relay never sees the memory: its sandbox shows that copy at the same path its brief names ([opencode-sealed-session](decisions/opencode-sealed-session.md)).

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

The installer keeps an existing memory's notes and index. It adds or updates only the rules block, the rule notes it manages and the relay's role files, creates `global/` and `projects/` when they are missing, and installs the machinery around them. It never moves a note: run `ai-memory tidy --dry-run`, then `ai-memory tidy`, to bring an older memory's top-level notes into `global/`. Notes containing machine-specific paths may still need updating when the user name or directory layout changes.

## Local history

The snapshot timer commits changes every fifteen minutes. To save now:

```bash
ai-memory snapshot
git -C ~/ai-memory log --oneline
systemctl --user status ai-memory-snapshot.timer
```

The helper never pushes this history. Local history can recover an overwritten note; a separate private backup is needed to survive a lost disk or reinstall. Never add the notes, this history or credentials to the public workbench repository.
