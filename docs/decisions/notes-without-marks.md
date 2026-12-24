# Notes and questions are read without their Markdown marks

- Status: accepted
- Date: 2026-12-24
- Applies to: `payload/workspace/lib/wb_menu/marks.py`, `boxes.py` (`read_words`), `questions.py`, `payload/workspace/listbox.py`; `wb_relay/system.py` (`unmarked`)
- Enforced by: `tests/workspace/wb_menu/test_marks.py`; `MarksOnTheStrip` in `tests/relay/runtime/test_shared.py`; the box tests in `tests/workspace/test_menu.py` and `test_listbox.py`

## Decision

The notes box, the questions box and the question in the answer box show what the marks mean: `**words**` as the words alone, `` `words` `` in the monospace face, a line that starts with `- ` as a bullet with its wrapped rows under its text, and `[text](target)` as the text, followed by the target only when it says more. The strip and the desktop notices drop `**` and change nothing else. A mark is read only when it is whole on one line, and nothing in a fenced block is touched. Files, what is sent to agents and a draft the person can copy stay as written.

## Why

Agents write notes and questions in Markdown, so the person read the marks: hundreds of pairs of asterisks and over a thousand dashes in a few weeks of real notes.

## Options considered

- **Chosen:** one small reader of those four marks, in the menu's package, which the relay imports for the strip.
- **Rejected:** a Markdown library. It would be a new dependency, and it rewrites what only looks like a mark.
- **Rejected:** asking the agents to write without marks. It would change what every agent is told, and they would not all do it.
- **Rejected:** a heavier or coloured cut for bold words. The boxes' text is bold already, weight 900 gave the same
  pixels as 700 on a photograph, and a colour here would be a new meaning.
- **Rejected:** showing single `*` and `_` as emphasis. File patterns, names and arithmetic use them.

## Consequences

- The menu's package gains an eleventh module, `marks`, before `boxes` in the order that
  [the-menu-in-parts](the-menu-in-parts.md) set.
- What is selected and copied in a reader is what is shown, without the marks.
- A bold pair that opens on one line and closes on another stays as written.
- Headings and tables are shown as written.

## How to check

`tests/run.py menu relay-runtime palette`, and the notes, questions and answer boxes photographed with made-up text that has each mark.
