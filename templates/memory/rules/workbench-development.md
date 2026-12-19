---
name: workbench-development
description: The terminal, Workspace, relay, palette, agent-budget, ai-memory helper and these memory rules are changed only in the workbench checkout and installed from it; relay changes reach both relay shapes; no window on the person's screen that nobody asked for
metadata:
  type: feedback
---

The workbench checkout (the folder `./install.sh` was run from) is the only source of the terminal setup, the Workspace, the relay (`agent-pair`), the palette and dialogs, `agent-budget`, the `ai-memory` helper, and the memory's `rules/` and `relay-controls/`. Change them there, test them, and install them with `./install.sh`. Never edit an installed copy under `~/.local`, `~/.config` or `~/ai-memory/rules/`.

**Why:** when the same code lives in several places, every change has to be carried over by hand and the copies drift apart. An installed copy edited by hand is replaced or reported by the next install, and the change is lost or stuck.

**How to apply:**
- Read the checkout's `AGENTS.md` before changing anything: it names the standard and the checks for each part.
- Run the tests for what changed in a scratch home (`tests/run.py <suite>`). `./install.sh --check` shows what an install would change, including any installed file that was edited by hand.
- The relay is one relay with three shapes, the two-agent pair, the three agents and the four agents. A change to its behaviour (words, waits, alarms, prompts, robustness, controls, colours) is designed, built and tested for every shape in the same change, unless it truly cannot apply to one; name such an exception in the plan.
- While a relay runs, install only changes that are compatible with it, or wait until none runs.
- While working on the workbench, never open a window on the person's screen that nobody asked for (a test, a scripted run, a menu, a dialog, the relay's pickers): run those with no display, as the checkout's `AGENTS.md` shows. Opening a finished result for the person who asked to see it (`xdg-open` on a page, picture or document) is allowed and expected.
- A rule here that should hold for everyone is changed in the checkout (`templates/memory/rules/`). A personal rule is a note in `~/ai-memory/global/`.
