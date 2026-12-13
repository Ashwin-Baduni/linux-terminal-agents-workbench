# Decision records

One file per decision: what was decided, why, what was rejected, and how it is checked. Records replace the reasons that used to sit in code comments and private notes, so an agent starting a task can find them, and so can a reviewer checking one.

## When to write one

- A change chooses between options, and someone could later ask "why not the other one?"
- The owner sets a rule or a preference: a colour, a timing, a label, a behaviour.
- A rule in a standard needs its reason kept.

There is no need for one when only one option is reasonable, or for a bug fix that restores intended behaviour; the test covers that.

## How

1. Copy [_template.md](_template.md) to `docs/decisions/<slug>.md`. The slug is two to five lowercase words naming the subject (`one-palette`, `twenty-four-hour-clock`). Records carry no numbers, so agents working in parallel cannot pick the same one.
2. Keep it to one screen. Long evidence stays in the plan that produced the decision; the record keeps the conclusion and the rejected options.
3. Add a row to the table below, in its group. Review checks that every record has a row and every row has a record.
4. In the code that follows the decision, add a comment `decision: <slug>`. Review checks that the record exists.
5. Changing a decision means a new record. Set the old one's status to `superseded by <new slug>` and leave it in place.

## Records

### Repository and process

| Record | Decision | Status |
|---|---|---|
| [single-source](single-source.md) | This repository is the only source; machines are installed from it. | accepted |

### The installer and the memory

| Record | Decision | Status |
|---|---|---|
| [memory-rules-block](memory-rules-block.md) | The working rules live in one managed block of `~/ai-memory/MEMORY.md` and one note each in `~/ai-memory/rules/`; everything else in the memory is its owner's. | accepted |
| [installer-index-lock-order](installer-index-lock-order.md) | The installer takes the index lock `ai-memory link` takes, before its own, and installs packages before files. | accepted |
| [library-generations](library-generations.md) | The relay's and the Workspace's packages are installed as whole generations under `~/.local/share/workbench/lib/`, switched in through `lib/current`; services restart on what they read, and nothing a running relay reads is changed without `--force-while-relay-runs`. | accepted |

### The relay

| Record | Decision | Status |
|---|---|---|
| [one-relay-two-shapes](one-relay-two-shapes.md) | One relay for two or four agents; every change reaches both shapes. | accepted |
| [relay-controls-in-memory](relay-controls-in-memory.md) | Each role's reference files are rendered from the relay's code into versioned folders under `~/ai-memory/relay-controls/`; unversioned folders are never written. | accepted |

### Colours and UI

| Record | Decision | Status |
|---|---|---|
| [one-palette](one-palette.md) | One palette defines every colour; every word is painted by meaning. | accepted |
| [role-catalogue](role-catalogue.md) | One role catalogue (`payload/shared/roles.toml`) names every role; the palette builds its role words from it. | accepted |
| [views-deck-generated](views-deck-generated.md) | The views deck (`docs/views`) is captured or rendered from the code, never drawn; `build.py --check` fails when it differs. | accepted |

### The Workspace

| Record | Decision | Status |
|---|---|---|

### Testing

| Record | Decision | Status |
|---|---|---|
