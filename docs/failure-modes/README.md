# Failure tables

Each part keeps a table of the ways it can fail: how each would show, what catches it, and what happens then. Its rows come from real incidents and from reading the code. An agent reads the table before changing the part, and adds a row when the change brings a new way to fail. A plan copies the relevant rows into its "What can go wrong" section, and adds its own.

| Part | Table |
|---|---|
| The relay | [relay.md](relay.md) |
| The Workspace | [workspace.md](workspace.md) |
| Dialogs and the palette | [dialogs-and-palette.md](dialogs-and-palette.md) |
| The installer | [installer.md](installer.md) |

## Template

```markdown
# <Part>: what can go wrong

<One paragraph: what the part does and where it keeps its state.>

| ID | What can go wrong | How it would show | Caught by | Fallback | Status |
|---|---|---|---|---|---|
| R1 | <the failure, one line> | <what a person or a log sees> | <test or check by name; "review"; "nothing"> | <what the code or the person does next> | covered / partial / gap |
```

- **ID**: the part's letter and a number. Never reuse a number; a row that no longer applies is marked `retired`, not deleted.
- **What can go wrong**: one failure, named by what happens rather than by its cause.
- **How it would show**: what a person sees, or which log or file shows it. "Nothing" is a valid answer, and a reason to add a check.
- **Caught by**: the test, check or guard that catches it before a person does. Name it so it can be found.
- **Fallback**: what the code does on its own (retry, pause, set aside, refuse), and what a person does if that fails.
- **Status**: `covered` when a test or guard catches it, `partial` when some of the cases are caught, `gap` when nothing does yet. A `gap` row names the plan or issue that will close it.

## Rules

- A change that adds a way to fail adds its row in the same commit. Review checks this ([process.md](../standards/process.md#a-complete-change)).
- A fixed incident gets a row, `covered`, naming the test that now fails on the old code.
- Rows are written without private details: no project names, relay ids, people or dates of private events.
