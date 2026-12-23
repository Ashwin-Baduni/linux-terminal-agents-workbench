# The relay does not type over the person's draft

- Status: accepted
- Date: 2026-12-20
- Follows: [mail-that-waits-is-shown](mail-that-waits-is-shown.md), [relays-keep-their-release](relays-keep-their-release.md)
- Applies to: `payload/agents/lib/wb_relay/guard.py`, `payload/agents/lib/wb_relay/legacy/typed_box.py`, every route that types (`legacy/runtime.py` `send`, `deliver`, `farewell`; `runtime/delivery.py` `deliver_to`, `paste`, `by_hand`), `runtime/inbox.py` (`classify`, `second_submit`), `protocol/moves.py` (`combined`), `payload/workspace/menu.py` (`typing_lines`, `typing_rows`)
- Enforced by: `tests/relay/runtime/test_guard.py`, `tests/relay/runtime/test_frames.py`, `tests/relay/runtime/test_typing.py`, `tests/agents/test_offline.py`, `tests/workspace/test_menu.py`, review

## Decision

The relay pastes into an agent's input box only when it has seen that box empty, and presses Enter only when the box then shows exactly the paste it expected. **This is best effort:** the relay reads the screen, and what the screen does not show it cannot catch. The list of what is not caught is below and in the guard's own notes.

Every route that types goes through one guard with three outcomes:

- **Nothing written.** The box was not seen empty, or the text cannot be checked on this client. The message stays queued, the status says why, and after 20 seconds of one wait the strip says once, action first: "Clear or send the coder's input: the relay waits to type its message."
- **Pasted, Enter not pressed (held).** The paste may be in the box, but the relay could not confirm it. Enter is not pressed, nothing is pasted again, there is no "sent" line and no time-out, and a restart of the relay keeps the hold. The strip says: "Check the coder's input. The relay did not press Enter and won't paste again."
- **Enter pressed.** The receipt is still the turn whose prompt carries the delivery's exact words. A paste label on the screen is never a receipt.

Enter is allowed only when all four of these hold:

1. **The paste is safe to make.**
   - The client is one the relay knows: Claude Code, Codex or OpenCode. Its program in the pane is identified by its process id and start time.
   - The pane is not scrolled back, and it takes keys from no other pane.
   - The text holds no control character that could end the paste early.
   - tmux sends the paste in brackets, so a line break inside it cannot submit.
2. **The box was seen empty.** The relay checks it once per loop step. It must stay empty and unchanged for a quiet interval of 2 seconds, then pass two more agreeing checks just before the paste. The quiet interval is an extra veto, not a proof.
   - Each check reads the pane's fields before and after the capture. A torn reading is never used.
   - The whole input box must be recognised.
   - None of these may show: a dictation mark, a "↑ N more" in the box's border, or dim text other than the fresh Claude's exact `Try "…"` placeholder.
3. **The box changed to exactly what was expected,** in two agreeing checks after the paste. There are two possible renderings:
   - **The whole text, shown as typed.** It is wrapped only where the client wraps, with the cursor after it.
   - **One paste label in the client's exact form.** It sits where the empty cursor was, with the expected count and the client's own trailing space, and nothing else is in the box.
     - Claude: `[Pasted text #N +L lines]`.
     - Codex: `[Pasted Content N chars]`.
     - OpenCode: `[Pasted ~L lines] `.
   - Claude's number counts every paste in the client process, the person's too, and only a new process resets it. The relay keeps the highest number it saw per process. That mark is saved before Enter, also for a paste that was then held, and it is never lowered.
     - A later delivery's label must show a greater number. Numbers may skip.
     - Within one delivery, the first number seen is latched and must stay the same up to Enter.
     - A process with no mark yet may show any positive number.
4. **Nothing vetoed in between.** A click that stops typing, such as Pause, Stop or a way out by hand, or an event of that agent that has not yet been applied, is read before each write.

**The way out by hand,** in the relay's controls menu:

- **"Paste once into the coder's input for me to check"** exists only while mail waits with nothing written. It pastes once, never presses Enter, and holds.
- **"I discarded the paste in the coder's input"** takes a held paste as not delivered. That is ordinary uncertainty, never a retry.
- Each click is bound to the work the menu showed, and does nothing once that work has changed.

**The prompt that holds more than the relay's paste:**

- **A combined submission.** If the person sends their own words together with the relay's whole paste, that is an observation, not a receipt. The delivery is uncertain, no lead is told, nothing is typed again, and the strip says so once.
- **A second Claude submission.** A second submission under the open turn's own prompt id with other words is the person's addition, kept once, and the turn becomes theirs. A task notification is never such an addition.

**Other changes:**

- The pair's older loop no longer presses Enter a second time after 12 seconds.
- The farewell is typed only into a box seen empty. An agent whose box was not empty is left out of those told. Once the relay stops it applies no more events, so for the farewell only an event that came in after the farewell began stops the typing; an older one, such as the end of a turn just before the stop, does not.
- The relay counts how it decided each write (`typing_counts` in its status: queued, delay, raw, chip, held, manual, enter). The small Haiku trials judge them as `enter-decisions`: every paste got its one Enter, none was held, and nothing was pasted by hand.

## Not caught

- A different paste of the same size that replaces the relay's before the first check after the paste. Claude hides the words, so a different paste with the same line count can still be taken for the relay's if it replaces it before the first check. The turn it starts is not a receipt, because its words are not the delivery's.
- A key pressed between the last check and Enter.
- A change that leaves the screen as it was between two checks. "No change observed" is not "no change".
- A space lost where a row wraps, or a space at the end of a row.
- The client switched for another in the last instant.
- Bracketed paste itself. tmux sends the brackets only when the client asks for them, and tmux shows no such flag. That the three clients ask for them was measured on their current versions, not read at each paste.
- **Dictation is covered only as far as three marks:** dim text in the box, the "listening…" label, and "↑ N more" in the box's border. Two moments were not tested: the moment before "listening…" appears, and the moment the dim text turns bright. The dry run with the owner was not held.

## Why

The relay typed its message and pressed Enter whatever was in the box, and pressed Enter again 12 seconds later. A draft the person was typing or dictating could be sent with the relay's text, or sent alone.

## Options considered

- **Chosen:** the screen read around each write, three outcomes, never Enter after a doubt.
- **Rejected:** clearing the box before pasting, because it would destroy the person's draft.
- **Rejected:** accepting a label by its count alone, or any number on Claude's label. The count alone lets a person's equal paste through, and accepting any number is a wildcard.
- **Rejected:** "exactly the next number" on Claude's label. It catches two more sequences, but every paste by the person would hold the next delivery for them to release by hand.
- **Rejected:** turning Claude's prompt suggestions off in the agents' settings. Those settings are under the relay's own guard. A suggestion is dim text, and dim text vetoes unless it is the fresh placeholder's exact form.
- **Rejected:** loosening how a turn's prompt proves a delivery, and any change to what agents read.

A relay started before this release keeps its own release and its old typing (decision: relays-keep-their-release).

## Update (2026-12-20, with v4.1.9): Claude's suggested prompt

In the small Haiku trial of the four, Claude showed a dim suggested prompt in the orchestrator's empty box after a turn, and the relay waited ten minutes on it as on a draft. A suggestion now counts as empty in its exact form only: one row, every visible character dim, the cursor before it at the start of the row, no dictation mark and no "↑ N more", and the quiet interval passed. The fresh client's `Try "…"` placeholder is one case of that form. Dictated words are dim too, but they follow the "listening…" label and bright text, which still veto. Suggestions stay on in the agents' settings. The styling was read from the placeholder; a suggestion itself was seen only as plain text in the trial's pane record, so if Claude drew one differently the relay would wait on it again and say so.

## Update (2026-12-21, with v4.1.9): a label in a narrow pane, and a full last row

The wide run found two more ways the guard held a correct paste. In a pane about 27 columns wide, as when four agents sit side by side in one window, Claude's label wraps over two rows, and the guard took a label only on one row. A label now counts when its rows are exactly the label, split where the client wraps, by the same rule a text shown as typed follows (`fits()`), with the cursor after it. Claude's number is still the one free part and is still checked against the mark. How the real Claude wraps a label was not measured, so both a break at a space and a cut at a full row are taken; anything else is held, as before. Second, when the last row of a paste fills the pane to its edge, tmux reports the cursor on the last column, not one past it (a pending wrap), and that now counts as after the last character, for a text and a label alike. The same run showed that one offline test still expected the second Enter that this decision removed; the test now expects none.

## Update (2026-12-22, with v4.2.5): Codex's box has no borders

The guard looked for Codex's box between two border rows, as Claude draws its own. Real Codex draws no border: its box is a band of one background across the pane (a blank row, the row with "›", any continuation rows, a blank row), with the folder and the title under it. So from v4.1.8 the guard never recognised it, and no message was typed into a Codex member. The tests passed because their stand-in screen had been drawn from a description, with borders (R212).

An independent review of the fix against the source of Codex 0.177.4 then showed that the band alone was not enough: an attached image or the voice strip sits in the same band above an ordinary empty prompt, so relay mail would have been sent with it. These are the rules.

- **Recognised:** the full-width band that holds the cursor, with exactly one blank row of the band above the row that starts "› " and nothing of the band above that. An attached image, the voice strip or a box cut at the screen's top is not the plain box, so nothing is pasted, and if it appears after the paste, Enter is not pressed.
- **Empty:** only the main chat's own hint, "Ask Codex to do anything", dim, with "›" not dim and the cursor shown at the start of the row. A blank row, spaces, the side chat's hint, an unknown hint and a disabled box are refused. Another hint gives its own reason ("Codex's empty-box text is not the one this release knows"), so a later change of Codex's wording does not read as a busy pane. A dim ↑ or ↓ at a row's end, Codex's scroll mark, counts as hidden rows.
- **After the paste:** Codex's own layout is expected, row for row and cursor included: the text is three cells narrower than the pane, a word goes on the row while it fits, a line that fills its last row gets a blank row for the cursor, and a label has nothing after it. What cannot be predicted (a word wider than the box, spaces hanging past it) is held, and so is any other layout. A text with C1 control characters is never pasted, on any client.
- **Voice and dictation:** the voice strip is refused as above. The footer under the box is not read: it holds the folder and a title a person or a model wrote. Speech typed in from outside Codex cannot be seen before it lands.
- **Not supported, and never typed into:** the "»" prompt, a terminal that draws real borders around the box, very short layouts and shell mode.
- **Not caught:** as for Claude's label, a different paste of the same length gives the same Codex label.
- **Shown live:** only the empty box, on two real panes, one wide and one narrow. A short text, a wrapped text and a label were not captured: their layout comes from Codex's source and is not yet seen. (Seen with v4.3.6, below.)

Claude's box was checked on six real panes, four of whose frames are kept, and is unchanged. No OpenCode pane was there to check.

## Update (2026-12-24, with v4.3.6): a short message arrives in a small pane

A relay of four held a 231-character notice that had arrived whole. Measured on the real Claude Code, at five pane sizes, pasting and reading only:

- Claude's box grows to about half the pane's rows less five (8 rows in a pane 26 high, 7 in one 24 high), then scrolls its first rows out and writes "↑ N more" in its top border. The row with "❯" goes with them, so the guard finds no box.
- The notice, two line breaks and so shown as typed, was held at 38x26 and 27x26. With a third line break it was a label, and was recognised at every size.

So the relay gives every text for Claude at least three line breaks, added at its end: it is always a label, which is checked whole (count, number and cursor) in a pane of any size. The turn's receipt ignores spacing, so nothing else changes. One line of more than 800 characters, which Claude labels with no count, now gets a counted label too and is typed. "Paste once for me to check" still pastes the text as it is, for the person reads it. **Codex** grows its box to more rows (15 in a pane 26 high, 14 in one 24 high, 30 or more in one 50 high) and then scrolls it too, marking its first row. It labels only a paste of more than 1,000 characters, so texts of some 400 to 1,000 characters were held in a low or narrow pane. So when Codex's own layout of a text takes more rows than the pane's height less 12, or cannot be predicted, the relay adds spaces at its end up to 1,001 characters, and the text is a label. The pane is the one whose box was just seen empty. A text that fits, and one above 1,000 characters, is pasted as it is. A receipt ignores blanks, whether Codex keeps the spaces or trims them. **Not seen live:** what Codex sends its model of the spaces; at 38 columns they would be some 27 blank rows.

Options for Codex: padding every text (simpler, but up to 1,000 blanks on each) and padding with line breaks (hundreds of blank rows if kept) were set aside; accepting a box that shows only its end was too, for the check would be looser.

A draft taller than the box takes the mark with it, too: the guard then says that some rows of the box are hidden, where it said the box was not recognised.

**Known effect:** Claude shows a pasted label's text to its model marked as pasted content, so a short relay note now arrives marked that way, as longer messages always have.
