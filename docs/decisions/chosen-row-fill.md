# The chosen row of a list dialog is marked by a clearer fill and rose words, with no bar

- Status: accepted
- Date: 2026-12-20
- Applies to: the chosen-row rule of `payload/workspace/dialog-theme/gtk-4.0/gtk.css` (the own dialog and zenity's lists); what depicts it: the views deck's replica and guided click (`docs/views/deck_explorer.py`, `docs/views/build.py`) and the README's drawn dialogs (`docs/media/make_demos.py`)
- Enforced by: `CopiesMeanTheSame.test_the_dialog_stylesheet_beyond_its_buttons` in `tests/workspace/test_palette.py` (against the pin in `manifests/standards-allowlist.toml`); `Listbox.test_a_photograph_shows_the_chosen_row_by_its_fill_and_rose_words_with_no_bar` in `tests/workspace/test_listbox.py`; `ChosenRowDrawings` in `tests/repo/test_repo.py`; `Deck.test_the_hover_and_selected_colours_are_the_palettes_rose` in `tests/views/test_views.py`; `tests/views/browser_check.py` in Firefox and Chromium

## Decision

In every list dialog, a lighter dark grey fill and rose plain words mark the chosen row. No bar and no added line mark it. `box-shadow` is written out as `none`, and outlines are left alone, so GTK's own keyboard focus ring still shows. Role words, times and ages keep their own colours in the chosen row. Every drawing or replica of such a dialog shows the same.

## Why

The chosen row used to carry a 3-pixel rose bar at its left edge, on a fill so close to the hover grey that the two were hard to tell apart (1.10 to 1). The owner was shown photographs of the real dialogs, with one thing changed per pair, and chose a clearer fill with no bar.

He chose from photographs, so the look is the photographs': the same rule, and the same focus ring after a key press. A ring around the row is the keyboard's focus, not the selection. The standard asks that the chosen item, the keyboard focus and the pointer can be told apart.

Measured against the new fill (sRGB relative luminance), the colours that stand in a chosen row are:

| Colour | Contrast |
|---|---|
| rose (plain words) | 6.93 to 1 |
| orchestrator | 7.07 to 1 |
| researcher | 10.59 to 1 |
| auditor | 8.82 to 1 |
| coder and older ages | 7.70 to 1 |
| recent ages | 9.65 to 1 |
| times | 6.82 to 1 |
| the grey of particulars | 5.03 to 1 |

All are above 4.5 to 1. The quieter grey would be 2.94 to 1, but it stands in no list cell. The fill against the hover grey is 1.31 to 1, a step between two surfaces.

## Options considered

- **Chosen:** the bar removed and a clearer fill. The fill and the words say which row Enter picks. The pointer's faint grey stays clearly lighter or darker than both.
- **Rejected:** the look before, a rose bar on the darker fill. The bar was the only strong mark, and the fill was hard to tell from the hover grey.
- **Rejected:** the bar removed and the darker fill kept. The chosen row and the row under the pointer then differ only in the colour of their words.
- **Rejected:** a thin rose line just inside the row. It reads as a focus ring, which GTK already draws for the keyboard.

## Consequences

- **Only the dialogs' list rows change.** In a dialog the pointer and the chosen row can be in different places, which is what the fill makes clear. The right-click menus have one active item, reached by the pointer or the keys. A drop-down gives chosen and hovered one style on purpose. The clipboard list moves its selection with the pointer and keeps its own bar. None of these was among the choices.
- **The palette file is not changed.** The fill is a pinned copy value in `manifests/standards-allowlist.toml`, because a change to the palette file stops an install while a relay runs.
- **The deck says a guided click on a dialog row in words.** During the hold, the note names the row ("Choosing …"); no outline is drawn, since an outline is the look rejected above. The first list, a tmux menu, still lights its row.
- **Zenity's lists** take the same rule from the same stylesheet: the fill, rose words, no bar.

## How to check

- The stylesheet test compares the rule with the allowlist pin. It fails on the bar and on a bar-free stylesheet with the old fill.
- The photograph test finds the chosen row as a band of the pinned fill on a virtual display. It finds no rose column at either inner margin, rose words and a role word in its colour, and no fill on the other row.
- The drawings test reads every dialog frame of both README drawings: 4 in `workspace.svg` and 5 in `workspaces.svg`.
- The browser check looks inside the guided hold and at the clicked row's fill under the pointer and after a key.
