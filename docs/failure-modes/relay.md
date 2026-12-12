# The relay: what can go wrong

`agent-pair` passes work between visible agents in tmux panes, as a pair or as four agents. Each agent's hooks run the installed `agent-pair hook` and drop events into the relay folder (`~/.local/state/agent-pair/pairs/<id>/`). The relay process in the strip pane reads them, decides through the shape's policy, and types the next message into the receiver's pane. Its state is in `config.json`, `status.json`, `conversation.md`, `relay.log` and, for four agents, a SQLite journal. Rules: [standards/relay.md](../standards/relay.md).

Tests are named by file: `offline` is `tests/agents/test_offline.py` (the pair), `policy3` is `tests/agents/v3/test_policy.py`, `fake3` is `tests/agents/v3/test_four3_fake.py`, `safety` is `tests/agents/test_safety_gaps.py`.

## Shape and version

| ID | What can go wrong | How it would show | Caught by | Fallback | Status |
|---|---|---|---|---|---|
| R1 | A behaviour is built for one shape only | Only in use: one shape lacks a word, a wait rule or a note the other has | Review of the "Pair and four" plan section; a conformance suite and a shape check come with the relay-engine work | Build it for the other shape, or record the exception | gap: no automatic comparison yet |
| R2 | The two shapes drift into different words for the same thing (the pair's SEND and NOW against the four agents' REQUEST, REPLY and FYI), or the same word handled differently (STUCK) | Agents and docs learn two vocabularies; fixes land in one | Nothing yet; one word table with the shapes each word applies to comes with the relay-engine work | One word table for both shapes; old relays keep their words through their `rules`/`protocol` number | gap |
| R3 | An install replaces `agent-pair` while a relay runs, and hooks run the new rules against the old relay's state | Wrong routing or a pause mid-run, right after an install | `rules`/`protocol` numbers in the relay's files; the commit's `Relay-compatible:` line, read before installing; the installer itself does not look for running relays | Hold the install until no relay runs; roll back with `./install.sh --rollback last` | partial |
| R4 | A rule change silently changes a relay started under the old rules | An old relay behaves differently after an update | `protocol`/`rules` kept per relay; `test_four_fake.py` pins version 2 | Start a new relay for the new rules | covered |

## Reading what agents write

| ID | What can go wrong | How it would show | Caught by | Fallback | Status |
|---|---|---|---|---|---|
| R10 | A control word dressed by a small model (bold, heading, emoji, full stop, lower case, a code fence, a sign-off) is missed | The relay forwards "PAIR-DONE." as text, or waits for a word that came | `offline` `test_control_words_as_small_models_write_them`; `tests/agents/v3/test_words.py` with real replies | A bare word or a word alone gets a repair note at once | covered |
| R11 | A report sits above a wait line, so the wait swallows it | The other agent waits for a report that was written; deadlock until a check-in | `offline` `test_a_report_above_pair_wait_is_named_at_the_check_in`; `policy3` `test_a_report_above_a_wait_travels_as_progress` | Long text above a wait goes on as progress; the check-in names what was not sent | covered |
| R12 | An agent waits for the other agent with a wait word instead of reporting | Both agents idle; check-ins answered with more waiting | `offline` `test_waiting_on_the_other_side_is_read_from_the_wait_line`; `test_an_agent_that_keeps_waiting_with_nothing_running_is_brought_to_the_humans_attention` | A wait naming the other side is read as a report or a question; an alert after repeated empty waits | covered |
| R13 | A reply in addressed parts is malformed, or crosses a link that does not exist | A part sent to nobody, or to the wrong agent | `policy3` `test_no_link_to_the_coder_is_refused_with_the_way_round`, `test_after_three_notes_for_the_same_fault_the_relay_stops_correcting_at_once` | Nothing is sent; a repair note names the fault and the way round | covered |
| R14 | Work arrives as an FYI instead of a reply, so its request never closes | Requests open for hours; alarms about work that was done | `policy3` `test_the_auditor_accepts_work_the_coder_sent_as_fyi`, `test_who_may_accept` | The asker, or an agent above both, closes it with `PAIR-ACCEPT` | covered |
| R15 | An agent copies or invents a header (`[relay → coder, from orchestrator]`) | A duplicated or misleading header reaches the receiver | `offline` `test_a_copied_header_after_a_note_is_dropped` | The relay drops a copied leading header and adds its own | covered |
| R16 | A note that asks and answers itself ("Is it verified? Only half.") opens a question | The relay waits on the person for a question nobody asked | `offline` `test_a_question_the_note_answers_itself_is_not_one_for_the_human` | Only real questions open a question | covered |

## The person and the agents

| ID | What can go wrong | How it would show | Caught by | Fallback | Status |
|---|---|---|---|---|---|
| R20 | An answer meant for the person is forwarded to the other agent | The coder starts work from a chat; the person's words appear in another pane | `offline` `test_the_orchestrators_answers_to_the_human_stay_with_them`, `test_words_for_the_human_before_a_header_for_the_coder_stay_with_the_human` | Answers stay with the person unless the agent ends with `PAIR-SEND` | covered |
| R21 | A turn mixes the person's message with the relay's, and all of it goes on | Words for the person reach the coder | `offline` `test_a_reply_mixing_an_answer_to_the_human_with_the_relays_turn_is_held`; `policy3` `test_a_turn_mixed_with_the_humans_words_is_held_before_anything_is_read` | Held; the agent is asked to send the coder's part alone | covered |
| R22 | A private turn is quoted to another agent | Another agent sees what the person typed privately | `policy3` `test_a_private_turn_is_never_quoted_to_another_agent`, `test_what_the_human_types_to_an_agent_stays_private` | Private turns are recorded as private | covered |
| R23 | An agent's own tool messages (a background job finished, its own helper) are taken for the person | The strip says the person wrote; a question closes by itself | `offline` `test_a_message_from_an_agents_own_helper_is_not_the_human`, `test_the_agents_own_check_ins_are_not_the_human` | Automatic messages are recognised and treated as the agent's own | covered |
| R24 | Another agent started inside a member's pane speaks for that member | Work is credited to the wrong agent; a real report is filed as a chat | `tests/workspace/test_foreign_agent.py`; `offline` `test_another_agent_inside_a_members_pane_is_reported_once` | Ignored and reported once; the briefs forbid starting agents | covered |
| R25 | A question to the person goes unanswered all night | The relay sits on Clarification requested | `offline` `test_a_question_is_noted_once_reminded_and_answered` | After 15 minutes the orchestrator answers it itself and notes the choice; only deleting, spending and pushing wait | covered |

## Delivery, crashes and timing

| ID | What can go wrong | How it would show | Caught by | Fallback | Status |
|---|---|---|---|---|---|
| R30 | A hook event or a click is consumed before it is applied, and the relay crashes in between | A click that never took; a lost report | `safety` (all ten tests) | Archive only after applying; failed inputs go to `failed/`; a reopened relay names the clicks to give again | covered |
| R31 | A pair's message queued but not yet typed is lost when the relay process dies | A message that never arrives after a crash | nothing | Known and left open (`SUMMARY.md`) | gap |
| R32 | The same event is applied twice (a repeat after a crash) | A step sent twice; a route advanced twice | `policy3` `test_an_event_is_applied_once_and_an_answered_message_cannot_be_answered_again`; `safety` `test_with_four_agents_an_input_read_again_after_a_crash_is_applied_once` | The four-agent journal ignores duplicates | partial: the pair has no journal |
| R33 | An agent crashes or its session ends | The pane drops to a shell; nothing moves | `offline` `test_a_crash_restarts_the_agent_on_its_conversation` | Restarted on the same conversation, at most 3 times an hour, with 2 GiB free; then paused | covered |
| R34 | A vendor error or usage limit stops a turn the relay depends on | Error label; the work waits | `offline` `test_retry_schedule`, `test_your_message_takes_over_from_the_retry` | Retries on a schedule; sign-in, billing and model errors pause at once; the person's typing cancels a retry | covered |
| R35 | An agent sits idle, or busy on an unchanged screen | Stalled label | `offline` stall tests; `policy3` `test_a_silent_coder_goes_to_the_auditor_then_the_orchestrator_then_the_relay_stops` | A gentle note, then Esc and a note, then the lead decides; four agents: asked at 5 and 10 minutes, the lead at 15, the next level at 20 | covered |
| R36 | Alarms fire too often on short waits renewed before they fall due | A lead spends turns on "is it stuck?" | `policy3` `test_short_waits_renewed_before_they_fall_due_raise_no_alarm`, `test_two_real_wakes_and_an_hour_of_silence_alarm_the_auditor_once` | One alarm per request, after real wake-ups and an hour without progress | covered |
| R37 | A small model forgets the relay words after its conversation is compacted | Replies without words; silence | `offline` compaction tests; `policy3` `test_the_relay_line_is_short_for_big_models_and_long_for_small_ones` | The brief again after a compaction; a relay line on every message | covered |
| R38 | The relay cannot read a Codex member (wrong socket, no shared server after a reopen with `-c` options) | "did not take the message"; a pause | `offline` class `CodexOnItsOwn` | Read the Codex session file; the strip says when the shared server is unreachable | covered |
| R39 | A trivial reply ("ok", ".") ping-pongs between agents | Many rounds, no file changes | `offline` `test_a_loop_gets_a_note_then_a_pause`, `test_rounds_without_file_changes_get_a_note_then_a_pause` | A lone "." is never forwarded; a note, then a pause | covered |

## Ending and the PC

| ID | What can go wrong | How it would show | Caught by | Fallback | Status |
|---|---|---|---|---|---|
| R40 | The first relay to finish turns the PC off while another still works | Work lost overnight | `offline` shutdown tests (two pairs, jobs, quiet pair) | One PC-wide switch; the PC goes off only when every relay is done and no job is working; 15-minute countdown | covered |
| R41 | The person ends a relay and the PC powers off | The PC goes off after a manual End | `policy3` `test_the_humans_end_never_lets_the_pc_power_off` | Only the agents' own `PAIR-DONE` counts as done | covered |
| R42 | After `PAIR-DONE` the agents keep trying to use the relay | Agents write relay words to a relay that has stopped | `offline` `test_after_pair_done_nothing_is_forwarded` | Each running agent hears once that the relay is off | covered |
| R43 | A reopened relay resumes and nobody is told | Agents idle after a reboot | `offline` `test_the_first_resume_after_a_reopen_tells_both_agents`; `fake3` `test_a_reopened_relay_comes_back_paused_and_resume_tells_who_holds_what` | Reopened relays come back paused; the first Resume tells the lead, and the agent owing a report | covered |

## Tests of the relay

| ID | What can go wrong | How it would show | Caught by | Fallback | Status |
|---|---|---|---|---|---|
| R50 | A test runs the installed `agent-pair` instead of this checkout's | Tests pass against old code | `AGENT_PAIR_BIN` set by relay tests; runner `PATH` without the real `~/.local/bin` (to build) | Set the variable; the runner refuses the real home | partial |
| R51 | A test uses the live tmux socket | The owner's panes receive test keystrokes | Tests use their own sockets; runner default and a `tmux` stand-in refusing `-L workspace` (to build) | Stop the test; nothing to undo automatically | partial |
| R52 | A test forgets the power-off stand-in | The computer shuts down during a test run | Runner default `AGENT_PAIR_POWEROFF` stand-in (to build); `offline` and `test_four_fake.py` set their own | none: preventing it is the only defence | gap |
| R53 | A test leaves relays, tmux servers or dialogs running | Windows or notifications appear after the run | Leftover check in the runner (to build); `stop_leftovers()` in `test_menu_live.py` | Kill by the suite's `WORKBENCH_STAGE` marker | partial |
| R54 | The per-role reference files teach something the rules do not do | Agents misuse a word in every run | `tests/agents/v3/test_controls.py` | The files are generated by `v3/controls.py` into `~/.local/share/agent-pair/relay-controls/` (`AGENT_PAIR_CONTROLS` overrides it), never edited by hand | covered |
