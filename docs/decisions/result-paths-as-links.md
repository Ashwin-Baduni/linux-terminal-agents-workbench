# A result's path, in a reply, is a Markdown link whose text is the full path

- Status: accepted
- Date: 2026-12-16
- Applies to: `templates/memory/rules/showing-results.md`, the "Results:" line of the rules block (`templates/memory/managed-block.md` and `templates/memory/MEMORY.md`), `templates/memory/rules/README.md`; right-click Open in `payload/workspace/lib/wb_workspace/files.py` (decision: wrapped-path-open, the v4.0.7 update)
- Enforced by: `ResultLinks` in `tests/memory/starter/test_starter_content.py`; `FileAddress` in `tests/workspace/test_open_path.py`

## Decision

When an agent gives the person a file it made for them, its reply names the file by its full absolute path, on a line of its own, written as a Markdown link whose text is that path and whose address is `file://` followed by it: `[/srv/reports/summary.md](file:///srv/reports/summary.md)`.

- **In a reply only.** In a file, a commit message or a note the relay carries to the person, the plain path is written: nothing renders a link there.
- **Spaces.** Files and folders made for the person are named without spaces. For an existing path that has them, the link's text keeps the spaces and the address writes each as `%20`, and a `%` as `%25`.
- **The block line carries the whole example**, `[/full/path](file:///full/path)`, since an agent may read that line alone. It brings the rules block to 4,091 bytes of its 4,096.
- **Unchanged:** opening a finished result for the person, which agent of a relay opens it, and relative paths for other agents.

## Why

The owner chose this on 2026-12-14 after seeing the three forms in a Claude Code pane and a Codex pane. A plain path is coloured like the text around it, so nothing shows that it can be opened. Inline code is blue in Claude Code but green in Codex, and reads as code. The link is shown once, coloured as a link, in both, and right-click Open in the Workspace works on it.

Where a link is not rendered (a relay's conversation and log tabs, a file printed in a pane), it shows as `[/p](file:///p)`. Right-click Open reads the address half there too since this release.

## Options considered

- **Chosen:** the link, in a reply.
- **Rejected:** the plain path. It is not visibly clickable.
- **Rejected:** the path in inline code. Its colour differs between the two agents, and it reads as code, not as something to open.
- **Rejected:** telling agents to write plain paths wherever a link might show unrendered. One reply in a relay is shown rendered in its agent's pane and unrendered in the conversation tab, so no single form fits both; Open reads both halves instead.
- **Rejected:** the plan review's shorter block line ("put each full absolute path on its own line …"). It reached every path in a reply, while the rule is about a file made for the person, and it rewrote sentences that did not need to change.

## Consequences

If a later Claude Code or Codex shows a link's address beside its text, the person sees each path twice; the rule's reason is in its note, so the rule is changed then.

## How to check

`tests/run.py memory workspace`; read the "Results:" line of `templates/memory/managed-block.md`.
