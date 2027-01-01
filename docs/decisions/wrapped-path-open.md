# Right-click Open joins a path the pane wrapped, works the file out once when the menu opens, and opens that file

- Status: accepted
- Date: 2026-12-14
- Applies to: `payload/workspace/lib/wb_workspace/files.py` (`clicked_target`, `read_click`, `forget_click`), `payload/workspace/lib/wb_workspace/cli.py`, `payload/workspace/menu.py` (`open_label`), `payload/workspace/bin/open-path`, `payload/workspace/tmux/workspace.conf` (the right-click binding)
- Enforced by: `tests/workspace/test_open_path.py` (`WrappedPath`); `tests/workspace/test_menu_live.py` (`test_open_names_and_opens_a_path_the_pane_wrapped`); Workspace failure row for the wrapped path

## Decision

The right-click binding keeps the clicked row as well as the word, line and column. When the menu opens, the target is worked out once from the pane's lines around that row (as the pane shows them, also scrolled back): the clicked line, alone and joined with up to 3 lines above and below across lines that reach the pane's right edge, indents and gutters left out. Of every reference there that covers the click and exists, the longest wins. It is stored on the pane, and the Open row and `open-path` both use it.

## Why

An agent wraps a long path itself, and tmux gives only the clicked line, so Open never appeared for a wrapped path, or opened a folder that was only the path's beginning, or a bare file name that happened to exist in the pane's folder.

## Options considered

- **Chosen:** join only across lines that reach the edge, prefer the longest existing reference, decide once.
- **Rejected:** working the file out again when Open is clicked. The screen may have moved on, and the action would open something else than the row named.

## Consequences

A Workspace opened before this release keeps its old binding until it is reopened; Open then works on single lines as before.

## How to check

`tests/run.py workspace menu-live`.

## The v4.0.5 update: a new click forgets the last one

On the owner's machine a Workspace server kept the binding it loaded before v4.0.1, which neither keeps the row nor unsets the stored target. The first click's "no file" stayed on the pane, and Open was gone from every later right-click until the binding was loaded by hand.

- **The stored target is forgotten once per new click**: when the first list is opened from the binding (`workspace-control menu PANE CTX .`), before anything is read. Back to the first list, inside the menu's own steps, is no new click and keeps it. The binding's own unset stays.
- **Under the older binding** there is no clicked row, so only the one-line fallback works there: ordinary paths open, a wrapped one does not until the binding is loaded.
- **An install that changes `workspace.conf`** says once: "A running Workspace server keeps its mouse bindings until the configuration is reloaded or the server restarts." Nothing probes or reloads a server.
- **The live test was red since v4.0.1 for its own reason.** It closed the first menu with `q`, after which tmux took the next right-click as no new press: the pane's click options still held the first click, and no menu came. Its second click also landed on the first row, because the text it searched for was on both. The test now clicks a distinct text on each row, checks both rows, the stored target and the path the opener got for each click, and prints the binding, the click options, the rows and the first list's own error when a menu does not come.

Checked by `NewClick` in `tests/workspace/test_open_path.py`, `WorkspaceBindingNote` in `tests/installer/test_installer.py` and `test_open_names_and_opens_a_path_the_pane_wrapped` in `tests/workspace/test_menu_live.py`.

## The v4.0.7 update: Open reads a local `file://` address

Agents now write a result's path as a Markdown link (decision: result-paths-as-links). Where the link is not rendered (a relay's conversation and log tabs, a file printed in a pane) it shows as `[/p](file:///p)`. The Workspace's word separators split it at the brackets, so before this update a right-click on the text half opened the file and one on the address half gave no Open row; a bare `file://` address gave none either.

- **An address is recognised as a whole.** It starts at the `f` of `file://`, at the line's start or after a space, a quote or an opening bracket (the `(` of a Markdown destination included), so never inside `profile://` or another address. It ends at the first whitespace or at what closes the bracket or quote in front of it; the sentence's punctuation after it is left out.
- **Decoded exactly once**, after its bounds are found: `a%20b` names `a b`, `a%2520b` names `a%20b`, a `+` stays a `+`, and no line or column is read from it (`a%3A12` names the file `a:12`). A host (`file://server/…`), an invalid escape or a control character gives no file.
- **Wrapped:** the rows that reach the edge are joined with nothing between them first, since an address holds no space, so a complete joined address beats a fragment on one row; then with a space, for a row that ended at a word before the address. A piece of an address that stops at such a joining space is a fragment and is left out. The limit stays `JOIN_LINES`.
- **The exception to "the longest existing reference wins".** A click anywhere inside an address, its scheme included, gives the file it names, or nothing when that file does not exist: not the clicked word, not a shorter folder, not a name in the pane's folder, not a relative `file:/…` tree. An address names exactly one file. Rejected: treating the `/` after `file://` as one more path start, which in the plan review's probes opened `a.md today` for `file:///…/a.md today` and `long name` for a `longname` broken at the edge.
- **Everything outside an address is unchanged**: the link's text half, ordinary paths, paths with spaces and `:line:column`. `clicked_reference`, which only tests call, is left as it was; the binding and `read_click` did not change, so there is no new live test.
- **A known limit:** a bare address that ends within two columns of the pane's edge, with text on the next row, is joined with that text and gives no Open row. A link's `)` ends its address, so a link is not affected.

Checked by `FileAddress` in `tests/workspace/test_open_path.py`, beside the unchanged `WrappedPath` and `NewClick`.

## The v4.4.8 update: narrow panes, and names without their folder (2027-01-01)

With ten agents the panes are 20 to 52 columns wide, and agents break a long path after a `/` or `-`, well before the edge. One 75-character path so wrapped opened from no column at 26 or 35 columns. And most files agents named in their last replies were relative paths or bare names that do not exist under the pane's folder, which is the project's top.

**Joining rows.** A row goes on in the next when it reaches the edge, or when the next row's first word would not have fitted in the space left. Up to 12 rows each way (3 before), never across an empty row. Each break is read three ways: nothing between, a space between, and as the break itself suggests (nothing after `/`, `-`, `_` or a full row, else a space); a path may also start or end at any break.
- The whole first word is measured, not the piece up to a break mark, as first planned: programs differ in the marks they break after, and a piece a program would not have made looks as if it fitted (a wrapper breaking only after `/` and `-` lost the end of `…/report.final-v2.md`).
- So ordinary prose rows join too. That only proposes a reading: what is opened must exist, and the longest wins.
- A screen full of text is bounded: no stretch is tried past a folder that does not exist or with a name longer than a file may have.

**A name without its folder.** Only when nothing was found on the screen, and the word has a `/` inside or an extension: the git top folder of the pane's folder; then full paths in the pane's own conversation that end in `/` and the name; then the folders it names (a full path's folder, a command's working folder). The first step that gives something ends the search.
- The conversation is Claude's transcript, or Codex's session file by its thread. Its newest 128 MB are searched backwards for `/` and the name, and only what stands around a hit is read; for the folders it names, its newest 4 MB are read line by line. A folder in quotes or after `cd` is read whole, spaces included.
- The first version read 4 MB for both. On two working relays, whose conversations were 72 MB to 3.9 GB, it found 97 of 126 names from their replies; names used an hour before lay far behind. With the search and the quoted folders it found 119, none of the 97 lost, and of 35 files whose SHA-256 a reply stated, the first one offered had it in 34 (the other was edited after the reply).
- The whole step has 0.3 seconds. Out of time, it gives what it found only if the newest 4 MB were all searched, and else nothing: less than that is no answer. Nothing walks a folder tree.
- One file: Open names it with its folder. Several: Open says how many and leads to one list of full paths, newest mention first, whose Back is the first menu.
- A piece of a name broken over rows is not the name: where the screen's only find is such a piece (a `README.md` at the top of the project under `payload/agents/lib/README.md`), the conversation is asked for the whole name first, and the piece stays only if it gives nothing. This goes one step past "only when nothing was found".
- Rejected: searching the project or the other drives for the name (slow, and a guess among many).

**Stored form.** `[path, line, column]` as before, with `"found"` added for a looked-up name, or `{"several": [...]}`. The older form is still read, and a binding loaded before this release still works.

Checked by `NarrowPanes`, `NamesWithoutFolders` and `RealPanes` in `tests/workspace/test_open_path.py`, and the live menu tests in `tests/workspace/test_menu_live.py`.
