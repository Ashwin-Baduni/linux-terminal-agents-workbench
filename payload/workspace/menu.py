"""The Workspace's right-click menu (redesigned 2026-12-09).

The rule: a short first list whose rows say at once where they lead;
every next step narrows down and decides ONE thing; you always know where you are and can go Back; choices already
made drop out; nothing is cut off.

How it works: `workspace-control menu PANE CTX PATH` shows the menu at PATH ('.' is the first list); CTX is
"client,x,y", the client and the screen position of the right-click. Only the first list is a tmux menu at the
pointer (display-menu -O -M, started without waiting: one from outside tmux blocks until it closes); every step after
it is a dialog in the middle of the screen, all in one process (submenus beside the list
moved with the layout and vanished when the mouse moved). PATH holds the choices so far (pane ids, roles, agent
kinds; safe tokens only); `workspace-control menu-do PANE CTX PATH` runs an action.

This file is what every caller loads. The menu itself is the package wb_menu in the installed library,
one module a subject, lowest first: system, rows, facts, marks, boxes, questions,
answer, relays, starting, lists, front. A module uses only those before it. The names are passed on here; to
replace one (a test, the deck), replace it in the module that holds it (decision: the-menu-in-parts).
"""
# ruff: noqa: F401 - every name of the menu is passed on to its callers
from pathlib import Path

try:
    import wb_menu

    wb_menu.WORKSPACE = Path(__file__).resolve().parent   # palette.py is read from here
    from wb_menu import system, rows, facts, boxes, questions, answer, relays, starting, lists, front
except ModuleNotFoundError as error:
    if not str(error.name).startswith('wb_menu'):
        raise
    # A process that chose its library just before an installation: the next one has the new one.
    raise SystemExit('The Workspace was just updated: open the menu again.') from None

from wb_menu.system import (HOME, PAIR_BIN, CHAIN_BIN, CONTROL_BIN, BUDGET_BIN, PAIR_STATE, SHELLS, VIEWERS, EFFORTS,
    _load_palette, PALETTE, DIRECTIONS, coloured, FIELDS, run_tool, DONE_COLOUR, PROBLEM_COLOUR, ROLE_COLOURS,
    SIDE_COLOUR, TEXT_COLOUR, TIME_COLOUR)
from wb_menu.rows import (MORE, SAFE, role_name, PAIR_ROLES, THREE_ROLES, FOUR_ROLES, SHAPES, COUNT_WORDS,
    FOUR_AGENTS_ON, Row, SEP, Menu, more, parent, agent_title, agent_label, LONG_NAME, where_words, places,
    relay_label, complete, token_label)
from wb_menu.facts import (read_json, detect_agent, relay_facts, record_link, place_of, gather, boot_time, git_root,
    neighbours, open_label, model_lists, still_holds, relay_log, relay_writes, workspace_label, place_label)
from wb_menu.boxes import (LABEL_CHARS, LABEL_LINES, form, headed, words, wrapped, read_answer, reader, NotShown,
    told)
from wb_menu.questions import (open_questions, question_rows, record_rows, question_text, question_id, question_from,
    NOTE_LINE, read_notes, notes_markup, notes_box, record_capable, when_words, became, questions_markup,
    questions_box)
from wb_menu.answer import (WATCHED, CLICKED, watched, click_identity, still_open, stale, BOX_BUSY, BOX_UNSHOWN,
    note_stale, held_back, lock_folder, question_file, answer_box_locks, answer_lock, mark_shown, answer_click,
    answer_question, where_lines, answer_shown, origin, say_gone, keep_words)
from wb_menu.relays import (resumable, retry_rows, MAIL_WORDS, TYPING_WORDS, typing_lines, typing_rows, waiting_lines,
    relay_action)
from wb_menu.starting import (role_menu, next_step, place_agent, TASK_NAME, task_box, split, arrange, start_relay)
from wb_menu.lists import (build, pc_row, relay_master, others_menu, master, agents_menu, pairing_menu, power_menu,
    relay_menu, split_menu, view_menu, output_menu, files_menu, resources_menu, workspace_menu, close_menu, paths)
from wb_menu.front import (tmux_label, tmux_text, item_command, size, needs_models, show, Walk, draw, dialogs, do)
