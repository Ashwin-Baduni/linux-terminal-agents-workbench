# A relay's notes and questions are read to their end, in one box each

- Status: accepted
- Date: 2026-12-23
- Applies to: `payload/workspace/menu.py` (`place_label`, `read_notes`, `notes_markup`, `reader`, `notes_box`, `became`, `questions_markup`, `questions_box`), `payload/workspace/listbox.py` (the `read` part), `payload/workspace/dialog-theme/gtk-4.0/gtk.css`
- Enforced by: `WholeQuestion` in `tests/workspace/test_listbox.py` (the real box on a virtual display); `test_notes_open_in_a_box_newest_first_with_who_and_when_in_colour` and `test_the_record_gives_questions_n_also_after_the_relay_stopped` in `tests/workspace/test_menu.py`

## Decision

Show every note and every question whole in the Workspace's own box, with **Close** as its only button. The box keeps its width, is at most three quarters of the screen high, and scrolls beyond that, with its heading and button in view. Say what became of each question in words and colour in its heading line. Name the workspace before the relay in both headings and in the answer box.

## Why

A relay's long notes pushed the buttons of the notes box off the screen: the words stood in a label, which cannot scroll. To avoid that, the box showed only about 30 lines and counted the rest, wrapped the text beforehand, and offered the notes file in a text editor for everything else. The person wants to read them in the box, not in a file, and to see at a glance which question was answered, which ran out of time and which still waits.

## Options considered

- **Chosen:** the part of the answer box that already holds a long question, given markup: it sizes itself, scrolls, and draws its bar only while it scrolls.
- **Rejected:** a row that opens the notes file (the person does not want the file); a cut with "older notes not shown" (201 long notes open in under 0.6 s, so no cut is needed); waiting for the redesign of all boxes (this fault is in the way today).

## Consequences

- Headings read `Workspace 3 · Relay 1 · Notes for you (10)`, the relay alone when the workspace cannot be read; a long one wraps. No folder line: the person remembers which relay they opened. The relay's own boxes follow in a later relay release.
- Every note is listed newest first with its date, time and writer, its blank lines and indentation as written. A file that is not a list of notes is shown as plain text in the same box. No editor is opened.
- A question reads `Waiting for you` (red), `Answered` (green), `Unanswered` (red), `Settled by the <role>` or `Left open when the relay ended`. A blocking one also says it could not go on without you.
- Red on `Unanswered` is an exception to "red only means needs you", set by the person.
- A question settled after its time ran out reads `Settled by the <role>`: `questions.json` does not say that it had timed out. A later rules revision that records it can show `Unanswered` and what the asker decided.
- The words can be selected and copied. Markdown marks are shown as written.
- Without the own box, zenity's text box shows the same words, scrolling, without colour.
- The relay's own older controls (`agent-pair action`) still open the notes file: they belong to the relay's release, not the Workspace's.

## How to check

The tests above. A reviewer opens a long note on a virtual display and reads its last line.
