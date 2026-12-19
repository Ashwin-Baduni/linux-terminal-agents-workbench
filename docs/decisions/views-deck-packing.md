# The views deck writes each repeated text of its menu explorer once

- Status: accepted
- Date: 2026-12-19
- Applies to: `docs/views/deck_explorer.py` (`pack`, `unpack`, the page script), `docs/views/build.py` (`Deck.page`, the publication scan)
- Enforced by: `test_the_explorer_data_holds_each_repeated_text_once` and `explorer()` in `tests/views/test_views.py`; `pack()` itself refuses data it cannot give back

## Decision

The explorer's data in the page (`<script id="xdata">`) holds each string that is used more than once, or its start up to a space, once in a list `S`. Each use becomes `¤`, its index, `;` and the rest of the string. The page's script and `unpack()` turn it back; `pack()` checks that the result equals the data it was given, and refuses a string that starts with `¤`. Dict keys are left alone. The build's publication scan reads the page and the unpacked data, so a name split at a space is still seen.

## Why

The deck must stay under 1,000,000 bytes, the limit `scripts/check-public.py` sets for a tracked file. The relay of three added a fourth pairing walk to the explorer: 24 ways to choose three agents in order, each with its pickers, its task box and its command (+28 KB), and its slide (+11 KB). The page came to 1,037,797 bytes. The same texts repeat across those walks (titles, the sample task, the role pickers). Packing saves about 42,500 bytes: the page is 995,820 bytes.

## Options considered

- **Chosen: shared strings and shared starts, plain text.** Lossless; every word stays readable in the page, for the public scan and for anyone reading the file.
- **Rejected: compressing the data (gzip and base64, unpacked by the browser).** Far smaller, but the page would hold text no scan can read.
- **Rejected: fewer pairing walks for the three.** Loses clickable paths.
- **Rejected: recompressing the pictures.** They are already palette PNGs; recompressing them saved 181 bytes.

## Consequences

The deck has 4,180 bytes to spare. The next slide or menu path that adds more needs a new saving first; the next candidates are the explorer's inline colour spans (about 6,000 bytes as classes) and the commands of the pairing walks, which differ only in their pane numbers.
