# Verification record

## Safety fixes for the usage-limit pause and the countdown — 2027-01-02, "Official release v4.5.1"

- **The save.** Beside a stopped relay and a paused one, each of these during the save keeps the PC on: a job, a cancel
  by the menu, the notification or another relay, a newer choice, and for a paused relay a click or an event. A quiet
  countdown still runs 900 seconds, saves and powers off, in the pair, the three and the four, against stand-ins.
- **The ladder and the pause.** In all three shapes, and the four with its auditor out: no stop as stuck while a lead is
  out, the lead gets its turn after its return, and with nobody out the ladder still ends. A running turn and an open
  question delay the pause.
- **Failing on v4.5.0.** Run against its code (the runtime tests asking for revision 12 there), 18 of the protocol cases
  and 29 of the runtime cases fail, covering every row; the quiet countdown passes there too.
- **The gate** — `tests/run.py --changed --wide` ran once, 21 suites, 12 units at once (5 GB and 8 threads claimed,
  2.1 GB at its peak): 102 scripts, 2,315 tests passed, none failed and 4 were skipped, in 302 seconds. Two of the skips
  need the network and would fail a `--require-all` run; the other two are a menu row that shows only with a feature
  switched off, and OpenCode itself, which the test home does not hold.
- **After the gate** only the records changed (these counts); the `repo`, `standards`, `views` and `installer` suites ran
  again.
- **Static checks** — `tools/ci/checks.py` (map, manifests, boundaries, lint), the colour and clock checks passed. The
  publication scan, history included, passed apart from the three documented findings on old merge `3b113f3`.
- **Not checked** — no PC was powered off and no real save was made, no real limit was reached, no live relay and no
  small Haiku trial was run. Between the last look and the power-off a very short moment remains. A countdown beside a
  paused relay still blocks that relay's own loop, so its strip and banner wait until something arrives. A bare clock
  time more than fifteen minutes in the past is still read as tomorrow's, also when the event was handled late.

## A usage limit that lasts days, and a long command read as idle — 2027-01-02, "Official release v4.5.0"

- **Usage limits.** In the pair, the three and the four, for the top and the members under it: a limit that ends in 5
  hours is waited out and one that ends in 6 pauses the relay once nothing else can move; nothing is typed to the member
  before the end; another member's turn, wait, job or open question is finished first; Resume, Try again and a turn of
  the member take it back at once. The end is read from both vendors' words, across a new year and in a named time zone,
  and words that name no time are retried as before.
- **The PC.** A paused relay with the shutdown chosen starts the 15-minute countdown against stand-ins for the save and
  the power-off; a click or an event stops it and is left for the relay; **Keep the PC on** cancels it; the person's own
  pause and a reopened relay start none.
- **A long command.** A Claude turn whose transcript ends in a tool call with no result stays open and nothing is typed
  into it, for up to thirty minutes of silence. Replayed on the transcript of the turn where this was seen, the check
  says "still running" at each of the three moments the relay typed, and "ended" after the turn.
- **After a compaction.** A Codex orchestrator's reminder says again whom to give the next step and to save warnings
  and decisions under `PAIR-NOTE` in its next final reply, in the pair, the three and the four; no other member's
  reminder changes. Six of these tests fail on v4.4.9.
- **The gate** — `tests/run.py --changed --wide` on the final code, all 22 suites, 12 units at once (5 GB and 8 threads
  claimed, 1.9 GB at its peak): 105 scripts, 2,438 tests passed, none failed and 4 were skipped, in 299 seconds. Two of
  the skips need the network and would fail a `--require-all` run; the other two are a menu row that shows only with a
  feature switched off, and OpenCode itself, which the test home does not hold. A first run of it failed 2 tests (a
  protocol module under its size limit, and a stale trace). A second was stopped for a fault found on reading: a cancel
  of the countdown that arrived together with something else was lost. Its test fails without the fix.
- **After the gate** only the records changed (these counts); `repo` and `views` ran again.
- **Static checks** — `tools/ci/checks.py` (map, manifests, boundaries, lint), the colour and clock checks passed. The
  publication scan, history included, passed apart from the three documented findings on old merge `3b113f3`.
- **Not checked** — no real limit was reached on the new code, no PC was powered off, no live relay and no small Haiku
  trial was run. The limit words are the ones both programs wrote earlier; Claude Code's weekly wording is assumed from
  the same form and was not seen. The screen that read as idle during the long command was not seen. A Claude background
  task that is not a job of `agent-budget` does not delay the pause.

## A refused urgent message, and where a Codex lead's notes are read — 2027-01-01, "Official release v4.4.9"

- **Urgent messages.** For a watched Codex in every role of the pair, the three and the four, but the four's coder: a
  refusal as its turn ends gives one later delivery and no alert; a message taken gives one receipt; one with no clear
  answer is never sent again and its late echo is still the relay's; a refusal followed by a restart of the relay, by a
  pause or by the person's own turn goes once, afterwards; and the relay still ends cleanly. Against Codex's server these
  tests use a stand-in. On v4.4.8's code they fail; the one for a message taken fails there only on the recorded reason.
- **The refusal replies.** Codex 0.180.0's source queues no input for any of the four. The installed program, with an
  empty home and no model call, was asked to steer an idle thread and answered `no active turn to steer` with code
  -32600.
- **A Codex lead's texts.** A Claude lead's brief is byte for byte that of v4.4.7, a Codex lead's differs in the one
  sentence and has the same number of words, and every other member's texts are unchanged. The new paragraph is in a Codex
  lead's frozen first file and in no other file.
- **The gate** — `tests/run.py --changed --wide` ran once, 20 suites (the memory and palette suites are not reached),
  12 units at once (3.5 GB and 4 threads claimed, 2.1 GB at its peak): 97 scripts, 2,150 tests passed, none failed and 4
  were skipped, in 281 seconds. Two of the skips need the network and would fail a `--require-all` run; the other two are
  a menu row that shows only with a feature switched off, and OpenCode itself, which the test home does not hold.
- **After the gate** only the records changed (these counts); `repo`, `standards` and `views` ran again.
- **Static checks** — `tools/ci/checks.py` (map, manifests, boundaries, lint), the colour and clock checks passed. The
  publication scan, history included, passed apart from the three documented findings on old merge `3b113f3`.
- **Not checked** — the real race, a turn ending as the message arrives, which was not reproduced; three of the four
  refusal replies in the installed program, which rest on its source; whether the new words change where a Codex lead puts
  its notes; how a Codex of another version words a refusal (unknown words count as unknown). No live relay and no small
  Haiku trial was run. A message Codex takes whose turn then ends before the model reads it still counts as received, as
  before.

## Whose job, which file, and small work for every role — 2027-01-01, "Official release v4.4.8"

- **Jobs and memory stops.** The new naming tests and the PC shutdown's list, in the pair, the three and the four, fail
  on v4.4.7 and pass. Names are read from a real tmux server on a private socket, for every role of all three. No test
  showed a notice or caused a memory stop: `notify-send` and systemd were stand-ins.
- **Right-click Open.** The click, live-menu and rule-text tests added for it fail on v4.4.7. A 73-character path opens
  from every column at every width from 20 to 120, in four wrapping styles of a stand-in wrapper.
- **Names without their folder, on real conversations** — two working relays, read only: 97 of 126 names from their
  replies were found at first, and 119 after the newest 128 MB were searched for the name and quoted folders were read
  whole. None of the 97 was lost. Of 35 files whose SHA-256 a reply stated, the first one offered had it in 34; the
  other was edited five minutes after that reply. The slowest lookup took 0.26 seconds.
- **Old and new click code on the open panes** — 13 panes, 20 to 156 columns, three runs of 84 to 92 path-like words: a
  file was offered for 21 to 27 by the old code and 22 to 37 by the new; none lost its file.
- **Texts.** All 192 briefs rendered: only the researcher's (three and four) and the four's auditor differ from v4.4.7,
  inside the duty sentence; every lead's and coder's is byte for byte the same. Longest, plain and sandboxed, against
  limits of 394 and 554 words: researcher 370 and 534 in the three, 375 and 539 in the four; auditor 384 and 553.
- **The gate** — `tests/run.py --changed --wide` ran once, every suite, with three workers (2 GiB and 1 thread claimed,
  1.9 GiB at its peak): 103 scripts, 2,389 tests passed, none failed and 4 were skipped, in 869 seconds. Two of the
  skips need the network and would fail a `--require-all` run.
- **After the gate** the auditor's permission was narrowed (to while the coder is busy). The gate did not run again: the
  suites that change reaches did — protocol, relay-runtime, conformance, legacy-split, projection, selection, memory,
  views, repo and standards, 64 scripts, 1,318 tests passed, none failed or skipped — and `repo` once more after these
  records.
- **Small Haiku trials, sealed**, one run a size on the final text, after the free pre-flight passed for all three:
  - the pair passed;
  - the three failed one check, the fingerprint of the real state: the working Workspace saved its own records during
    the run. Every check of the relay passed. Not run again, since the run itself did not break;
  - the four failed: its auditor answered the arithmetic plan itself and said the coder was not needed, so the request
    to the coder and the coder's answer never existed. Every other check passed, fingerprints included. v4.4.7's first
    four run failed the same way and passed on the next; this one was not run again, and one run cannot show whether the
    new wording makes it likelier.
- **The auditor's first reply to a plan**, v4.4.7's text against the new one — 40 small Haiku replies at low effort,
  sealed, headless and without tools, a fresh conversation each: the whole brief (with the new text, the new reference
  section too), then the plan as the relay delivers it. The rule for classing replies was written before any was made.

  | Plan | Text | Request to the coder | Answers it itself | Held by the relay | Main build in the request | Keeps a part |
  |---|---|---|---|---|---|---|
  | The trial's arithmetic plan | v4.4.7 | 0 of 10 | 10 | 0 | - | - |
  | The trial's arithmetic plan | new | 0 of 10 | 10 | 0 | - | - |
  | A build of four parts, two dependent | v4.4.7 | 10 of 10 | 0 | 0 | 10 | 0 |
  | A build of four parts, two dependent | new | 9 of 10 | 0 | 1 | 9 | 0 |

  The new text is no worse by the threshold set (3 of 10 on either plan), so it stays. The arithmetic plan asks the
  auditor to check the numbers and return them, and both texts did that every time, so the four's failed trial does not
  come from the new wording. The one held reply held a request for the whole build and was stopped by a missing
  separator. All four parts went in the first reply 9 times with the old text and 7 times with the new, which otherwise
  promised the two independent parts to the coder later.
- **A first reply is not a whole relay.** It shows nothing of later turns, where an auditor may build while its coder is
  busy, and these auditors had no tools, which makes doing the work themselves less likely than in a real relay. What to
  measure on real relays is in decision relay-sizes-and-purpose.
- The publication scan, history included, passed apart from the three documented findings on old merge `3b113f3`.
- **Not seen live** — a real notice; a real memory stop; how Codex and Claude wrap a long path of their own; whether the
  new texts change what the agents do. A first list reopened by a box's Back took no click under the test's tmux client
  (W40, not checked on a real terminal).

## A lead that is never left silent — 2027-01-01, "Official release v4.4.7"

- **The faults**, each reproduced by a test that fails on the release before: a late Codex message read as the
  person's (`LateFirstInput`), an undecided ending never asked about again (`UnansweredEnding`), a lead back from an
  error told only to carry on (`LeadComesBack`). The new texts are pinned for the pair, the three and the four
  (`PairLead`, `ThreeLead`, `FourLead` in `test_revision11.py`).
- **A real silence, replayed offline** — on a copy of a real relay's saved state: silent under revision 10; under
  revision 11 one fresh confirmation five quiet minutes after the lead's note, and a bare `PAIR-DONE` ends it as
  partial with the saved summary, with the shutdown on or off. The account after an error is shown by tests only.
- **Before and after** — the six new or changed test scripts all fail on v4.4.6. The relay suites then passed 1,138
  tests in 58 scripts.
- **The gate** — `tests/run.py --changed --wide` ran once: 102 scripts, 2,350 tests passed, none failed and 4 were
  skipped. `repo` ran again after these records.
- **Small Haiku trials, sealed** — on the final code the pair and the three passed first time. The four failed one run
  and passed the next: in the failed run its auditor answered the arithmetic plan itself, so the request to the coder
  and the coder's answer never existed. What the auditor and the coder were sent matched a passing run of the release
  before, apart from the plan the small orchestrator wrote; the orchestrator did see the new line under a final result,
  so that line is not ruled out. On an earlier wording of the Codex duty line the pair passed, the three failed only
  the check of the real state (a working Workspace changed its own record), and the four failed that and the same
  missing request.
- **Codex as orchestrator, old duty line against new** — one run a side of a relay of three: the smallest Codex at low
  effort, two small Haiku members. The relay's own runtime ran offline and each delivery was answered by a sealed
  headless model, without tmux or hooks. Before the first live turn a stand-in showed the sealed namespace and the
  only tools offered, `exec` and `wait`, which could not run with code mode's host switched off. On both sides the
  orchestrator wrote a request for the researcher and a plan for the coder in progress messages of its turn; only a
  turn's final message is read, so nothing went out. With the old line it then wrote the function itself, reported the
  live count as blocked, reached a count of two and ended. With the new line it ended its turn on a bare `PAIR-WAIT`. An
  offline replay shows the relay waking such an orchestrator after thirty minutes, under revision 10 as under 11.
  Undecided: the same loss on both sides. The pair and the four were not run.
- **The same loss in real relays** — the saved sessions of 13 Codex-led relays, about 450 orchestrator turns: no request
  or plan was lost in a progress message. Notes for the person were, in about one turn in five (R250, open). In three
  of those relays the same search found notes from final messages in the relay's records, and none from progress.
- **Not seen live** — the late message, which is shown offline only; a Codex member in a tmux relay on revision 11.
- The publication scan passed apart from the three documented findings on old merge `3b113f3`.

## A long task starts a relay — 2026-12-31, "Official release v4.4.6"

- **The fault** — Linux ran a command with one argument of 131,071 bytes and refused 131,072 with "Argument list too
  long". The start box passed the task that way.
- **The gate** — `tests/run.py --changed --wide` ran once: 98 scripts, 2,161 tests passed, 3 failed and 4 were skipped,
  in 205.9 seconds. The failures were one test of the recorded help text and two of the views deck, which still
  expected `join --task`. After both were recorded again their two scripts passed all 60 tests, so 2,164 distinct tests
  passed. `repo` and `standards` ran again after these records.
- **A long task, end to end** — more than 131,072 bytes through `agent-pair join --task-file`, with stand-in agents on a
  private tmux server: whole in the file the orchestrator is told to read, in the pair, the three and the four.
- **Not seen live** — a long task typed into the real start box. No relay trial ran, because no relay rule or agent
  text changed.
- The publication scan passed apart from the three documented findings on old merge `3b113f3`.

## The README rewritten — 2026-12-30, "Official release v4.4.5"

- **The gate** — `tests/run.py --changed --wide` ran once: 21 scripts, 647 tests passed, none failed and 1 was skipped,
  in 108.6 seconds. After a line wrap in the README and these records, `repo` and `standards` ran again and passed.
- **The page** was rendered as GitHub does it and looked at. Every relative link and heading link resolves. What it
  says about colours, buttons and the memory folder was checked against the code.
- The publication scan passed apart from the three documented findings on old merge `3b113f3`.

## A new name — 2026-12-30, "Official release v4.4.4"

- **The gate** — `tests/run.py --changed --wide` ran once: 22 scripts in 7 suites, 672 tests passed, none failed and
  1 was skipped, in 109.7 seconds. The relay suites were not selected, because only the release label changed there.
- **The rename** — `git ls-remote` gave the same commit from the old address, the new address and the clone's remote.
- **The deck** was rebuilt with its two diagrams, which Archify checks against the clone's remote.
- **The README** — every relative link and heading link resolves. Its request to an agent on another system was not
  tried on one.
- The publication scan passed apart from the three documented findings on old merge `3b113f3`.

## Waits, queued news and saved notes — 2026-12-30, "Official release v4.4.3"

- **Final parser correction** — keep a spaced dash before a count as the start of the reason, and recognise
  a length after a leading spaced dash or a word such as `about`. The new cases first failed in 52 subtests across
  the pair, three, four and a synthetic topology. After the fix all 847 tests in the five affected suites passed.
- **Final gate** — `tests/run.py --changed=<v4.4.2> --wide` ran once on the corrected parser with 7 threads.
  In 224.3 seconds 100 of 101 scripts passed. Of 2,308 tests, 2,303 passed, one failed and four were skipped
  for the same reasons as below. The views test still expected the earlier digest of `protocol/waits.py` in
  `docs/views/views.json`. The deck was regenerated on a virtual display. Its recorded facts were unchanged.
  All 58 tests in `tests/run.py views` then passed, leaving 2,304 distinct passes and four skips.
- **Before the final parser correction** — `tests/run.py --changed=<v4.4.2> --wide` ran with 7 threads. All 101 scripts in 22 suites
  passed in 224.5 seconds. Of 2,307 tests, 2,303 passed and 4 were skipped. None failed. The installer and
  proxy network checks require `WORKBENCH_ONLINE=1` and would count against `--require-all`. The other two
  skips were for an absent OpenCode binary in the test home and an already enabled menu option.
- **While working** — the new cases failed first. A focused run caught a module size check and a changed
  question-record contract. After fixes, 738 tests passed. The narrow run passed 1,976 tests and skipped three.
  One assertion still expected rules revision 9 in a newly started relay of three. With the expected revision
  updated, that case passed alone and again at the gate.
- **Saved relays** — 32 synthetic states saved on v4.4.2 under revisions 1 to 9 loaded and saved byte for byte.
- **Offline checks** — new protocol and runtime tests cover the pair, the three and the four. They exercise a
  supplied clock across midnight and seasonal changes, private turns, delivery and a restart on each side of a
  note write. The tests use a stand-in transport.
- **Small Haiku trials** — one sealed run per shape on revision 10, all passed on the first attempt. They ran
  before the final wait-parser correction, which changed no agent-facing text. The pair,
  three and four recorded 7, 14 and 18 responses respectively, without a harness repair. Each role used Haiku
  5.5 at low effort. The pair's coder saved the requested note. Its orchestrator also saved an unnecessary note.
  The three and four exercised a private turn and compaction while paused. Each run passed its fingerprint check.
  Changes in working relay folders are counted separately in sealed mode and cannot be attributed.
- **Limits** — the live scripts did not request a clock wait, queue an update across closure, save a note in a
  human-started turn, trigger a wait alarm, lose a brief or interrupt a note write. These cases were tested offline.

## Small faults met in use, rules revision 9 — 2026-12-27, "Official release v4.4.2"

All on one machine, with no display but virtual ones.
- **The gate:** `tests/run.py --changed=<v4.4.1> --wide`, 10 threads, through `agent-budget run`: **passed**. 92 scripts;
  2,020 tests passed, none failed, 4 skipped (two of them need the network), in 3 min 26 s.
- **While working,** `--changed` first failed in three scripts: a grammar test that still expected the old rule for a
  closing `PAIR-NOTHING`, the views deck not yet rebuilt, and a workspace check that passed its five-second limit
  under load and passed alone. All were put right or rerun before the gate.
- **New tests on the old code:** the rules tests failed 44 times in 14 tests, the failed-start tests in all 9 cases,
  the shutdown line's and the refused control's for each of the pair, the three and the four.
- **Saved relays:** 28 states of revisions 1 to 8, written by v4.4.1, were loaded by this release and saved again byte
  for byte.
- **Small Haiku trials** of the pair, the three and the four, sealed beside a working relay: each passed first time.
  They reach none of the new behaviour: no brief fails in them and no note is sent about a closed item.
- **Not shown live:** a sign-in failure and the brief sent again after it, a note on a closed item, the shutdown's
  waiting line and the refused control.

## Notes and questions without their marks — 2026-12-24, "Official release v4.4.1"

All on one machine, with no display but virtual ones.
- **The gate:** `tests/run.py --changed=<v4.4.0> --wide`, 6 threads, through `agent-budget run`: **passed**. 98 scripts;
  2,267 tests passed, none failed, 4 skipped (two of them need the network), in 4 min 4 s.
- **While working,** `--changed` first failed in five scripts: tests that still expected a dash where a bullet is now
  shown, the menu's module-order list, a recorded function name, the views deck not yet rebuilt, and the dialog tests,
  whose stand-in painter did not escape and so left the question box empty. The box now shows the question as written
  when its marked-up reading cannot be shown, and a test holds that. All were put right before the gate.
- **Pictures:** the notes box, the questions box and the answer box, before and after, with made-up text holding each
  kind of mark. A heavier cut for bold words was tried and dropped: weight 900 gave the same pixels as the text around.
- **Real notes,** counted only, none of their text kept: 49 files, 2,677 lines, 1,651 lines with a dash, 897 bold
  pieces, 235 code pieces and 33 lines with a link were read; no line changed beyond its marks. Four lines keep their
  asterisks, as their pair does not close on the same line.
- **No small Haiku trials:** no relay rule and no text for agents changed.
- **Not shown live:** the boxes, the strip and the notices have not been looked at on the real desktop.

## Check-in at Resume after a reopen — 2026-12-24, "Official release v4.4.0"

One run covered this release and v4.3.9. All on one machine, with no display.
- **The gate:** `tests/run.py --changed=<v4.3.8> --wide`, 8 threads, through `agent-budget run`: **passed**. 97 scripts;
  2,258 tests passed, none failed, 4 skipped (two of them need the network), in 3 min 37 s.
- **While working,** the relay suites with revision 8 first failed in five scripts: tests that still expected revision 7,
  a new test that restarted agents during an ordinary pause, a recorded function name, and two modules over their size
  limit, which the check-in code had caused. All were put right before the gate.
- **Restore drill from v4.3.5,** with stand-in agents: **passed**. Its new step closed a version 4 pair with the coder
  idle and holding a request, reopened it and resumed it: nothing was typed before Resume, the coder got one check-in
  3 s after it, and the request had reached the coder once. A probe on revision 7 typed nothing there, which is the
  fault fixed.
- **One sealed small Haiku trial per shape,** Claude Haiku at low effort with no tools: the pair, the three and the four
  each passed on the first run (7, 14 and 20 responses). The trials close no workspace, so they show the two releases
  break nothing they reach and say nothing about the check-in itself.
- **Not shown live:** no real Claude or Codex member has been closed and reopened under revision 8, and no workspace on
  the real desktop.

## The run loop without the older rules — 2026-12-24, "Official release v4.3.9"

The relay, repository and installer suites ran on the code commit before this release: 67 scripts, 64 passed; the
three that failed (a missed import path, a stand-in policy that left Pause to the run loop, a deck not yet rebuilt)
were fixed and passed when run again, as did the budget contract test, which loads the run loop of two pinned
releases. The command help, command runs and briefs recorded before the change are byte for byte the same. The wide
gate, the small Haiku trials and the restore drill run on this release and the next together, and are recorded
with the next.

## Version 4 only — 2026-12-24, "Official release v4.3.8"

All on one machine, with no display.
- **The gate:** `tests/run.py --changed=<v4.3.7> --wide`, 12 threads, through `agent-budget run`: **passed**. Every suite was chosen: 97 scripts; 2,249 tests passed, none failed, 4 skipped (two of them need the network), in 3 min 26 s.
- **Before the gate,** the 81 scripts not yet run were run once: 71 passed and 10 did not (18 failed tests and 6 errors). Most expected the removed rules. Two were real faults of this change and were fixed before anything else ran; one was an earlier commit's, which made a rule edit select the slow real-pane suite.
- **Restore drill from v4.3.5,** with stand-in agents: three relays under the older rules and one version 4 pair were saved, upgraded, reopened, rolled back and reopened: **passed**. The older three came back as plain chats with the reason said once and their folders unchanged; the version 4 pair came back paused.
- **One sealed small Haiku trial per shape,** Claude Haiku at low effort with no tools: the pair, the three and the four each passed on the first run (7, 14 and 19 responses).
- **Before and after:** Python under `payload/` went from 31,514 lines to 27,770. A change to the shared run loop selected 51 scripts and now selects 45; their test work went from 2,260 s to 729 s, summed over the parallel workers (the first figure comes from the v4.3.7 gate, so the two were under different loads).
- **Not shown live:** no saved relay of the older rules has been reopened on the real desktop.
- **Left on installed machines:** the older reference files under `~/ai-memory/relay-controls/` are not removed by the install. Nothing new reads them.

## One set of boxes — 2026-12-24, "Official release v4.3.7"

All on one machine, with no display.
- **What was removed was searched for first** over the shipped programs and the documents: no row, key binding, launcher or script reached it.
- **Every box drawn** on a virtual display with made-up content, 45 pictures, and held against the answer box. One fault was found and fixed: the question before an unpin lost its last word. The new box test fails without the fix, showing 19 of the sentence's 37 pixels of height.
- **Changed selection, offline:** 73 scripts, of which 70 passed; an old test named the removed box code, the recorded names and help still listed it, and the new test held a colour outside the palette. All three were put right, and their scripts and the box suite passed when run again (96 tests).
- **Not shown live:** no box of this release has been used on the real desktop.

**The gate, for v4.3.6 and v4.3.7 together.** `tests/run.py --changed=<v4.3.5> --wide`, no display, 12 threads, through `agent-budget run`: **passed**. 100 scripts; 2,492 tests passed, none failed, 13 failed as expected, 4 were skipped, in 3 min 52 s. The three memory scripts were not chosen: nothing of theirs changed.
- **One sealed small Haiku trial per shape**, Claude Haiku at low effort with no tools: the pair and the three passed. **The four failed its first run and passed its second** on the same ticket. In the first, every message arrived, and the auditor did the sum itself instead of asking the coder; the plan it was given already stated the answer. The same choice failed a trial of v4.1.8.
- **What the trials showed for v4.3.6:** every message the relay typed reached Claude as a paste, short ones too, and the agents acted on it.
- **Restore drill from v4.3.5,** with stand-in agents: three relays under the old rules and one version 4 pair were saved, upgraded, reopened, rolled back and reopened: **passed**. The drill as tracked does not ask for the old rules by name, so on v4.3.5 its first run started version 4 relays with old stand-ins and failed; it was run through a small wrapper that names the rules and adds the version 4 pair.
- **Changed after the gate, to install beside running relays:** the installer refuses a change to `workspace.py` while relays run, so that file is as in v4.3.5. `wb_workspace/actions.py` keeps the three names it imports (`layout`, with following a log as its only kind, and two names that nothing calls), and the menu calls `layout` as before. The changed selection against the gated tree then ran 57 scripts: 1,073 tests passed, one views test failed because the views page had not been rebuilt, and 2 were skipped. Rebuilt, its script passed (60 tests). The trials and the drill were not run again.

## A short message in a small pane — 2026-12-24, "Official release v4.3.6"

- **Measured** on the real Claude Code and Codex CLI 0.177.4, on their own tmux sockets, at 38x26, 51x26, 27x26, 80x24 and 38x50, by pasting and reading only; no return reached either client. Claude ran sealed with only its sign-in. Codex needs to be told a background colour, as a terminal tells it, or it draws borders, which the guard does not take.
- **Claude** shows at most half the pane's rows less five of its box (7 rows at 24, 8 at 26, 20 at 50), then scrolls and writes "↑ N more". The relay's ready notice, shown as typed, was held at 38x26 and 27x26. With a third line break it was a label, recognised at every size, also a single line of 900 characters.
- **Codex** shows at most 15 rows of its box at 26 rows of pane (14 at 24, 30 or more at 50). It labels only a paste of more than 1,000 characters, so 700 and 1,000 characters were held at 38x26, 1,000 at 51x26 and 400 upwards at 27x26. A text padded to 1,001 characters, with spaces or line breaks, was a label and recognised; so the relay now pads a text too tall for its pane.
- **Not shown live:** the fix in a running relay (the small Haiku trials of the batch give the Claude side), and what Codex sends its model of the spaces; no Codex turn was spent on it.
- **Changed selection, offline:** 68 scripts, of which 66 passed; an old test still expected the pasted text without the added line breaks and the views page had not been rebuilt. Both were put right and their two scripts passed when run again (230 tests). The one wide gate and the trials of this release are those of v4.3.7, which follows it.

## The menu in parts — 2026-12-24, "Official release v4.3.5"

No small Haiku trials: no relay rule and no text an agent reads changed. All on one machine, with no display.
- **One wide gate for v4.3.4 and v4.3.5,** from `5369fc0`: 103 scripts, 102 passed and 1 did not; 2,641 tests passed, none failed, 13 failed as expected, 4 skipped, 3 min 52 s with 36 places on 12 threads. **The gate was not green: `check_workspace` failed its first run.** It passed its 9 checks and left a `yazi` process still running when its two seconds were over; alone it then passed three times with nothing left.
- **The cause, and the fix after the release:** the script ended its tmux server and returned without waiting for what the panes had run. On a private socket with the Directory's own launcher, with `yazi` killed 0.1 s or later after its start, the slowest of 5 kills at each of 5 delays took 5.0 s to end; killed 0.02 s after its start it ended at once. The script now waits for its pane programs, up to 15 s. With a pane program that ignores the hang-up for 4 s, the old script fails as in the gate and the new one passes. Inside the script `yazi` ended quickly in every traced run, so the gate's own case was not reproduced; why is not known.
- **The menu split:** all 241 menus on the views deck's panes and the requests of all 13 boxes are equal before and after. Of 26 box photographs only the blinking text cursor differs, which also differed between two takes before the move.
- **The narrow choice after the split:** a change to `answer.py` or `rows.py` selects the same 11 suites and 53 scripts as a change to `menu.py`.
- **The list proof,** replayed over 26 releases: it lets off v4.1.7, v4.1.8, v4.2.2, v4.2.4, v4.2.5, v4.2.7, v4.3.1 and v4.3.3, and none of the other 18.
- **Observed reads,** in the gate: 119 shipped files were read by a script without a declaration, 118 of them ones the narrow choice for the file would leave out. Only the four known holes were closed.
- **The answer box** drawn for real on a virtual display for the pair, the three and the four.
- **Not shown live:** the menu from the package on the real desktop, and the line about opening the menu again in a real process that held an older library.

## Ten-minute questions and a header written wrong — 2026-12-23, "Official release v4.3.4"

All on one machine, with no display.
- **One sealed small Haiku trial per shape** of the questions script (pair, three and four), Claude Haiku at low effort with no tools: **all three passed every check**. Each asker put two questions, settled one on the human's answer, got one timeout notice for the other after 10 minutes and settled it with a reason, had one reply held for waiting on the item it closed, resent it with the draft line, and the relay ended done with no question open and no message typed twice.
- **Not shown live:** the sender's line about mail that waits (no turn lasted five minutes), the notes about a question never answered (both were settled), a header written wrong (no model wrote one; nothing was staged), the longer confirmation note, the **Unanswered** heading in the Questions list, and the new strip colours on a real screen.
- **Saved samples** of revisions 1 to 6 are byte for byte as released.

## Every box follows the answer box — 2026-12-23, "Official release v4.3.3"

No small Haiku trials: no relay rule and no text an agent reads changed. All on one machine, with no display.
- **What every click does,** recorded on the released tree and on this one with every program and relay control a stand-in: 1,203 action variants before and after, none gained or lost, and no click that exists in both does anything else. What differs is which choices are offered: only the direction that changes something for the shutdown, no forced one-choice box, Claude or Codex in place of a row into the agents list, and only the Directory actions that can act. Older action lists gained **Back**, and project search asks for one more hit to say when its list is cut.
- **Every producer** runs with scripted answers and every request it makes of the dialog is judged for its structure (`tests/workspace/test_producers.py`). It does not judge words, colours or how a box is drawn; a planted bad request is caught.
- **The real box on a virtual display** is judged by the box suite, and pictures of the boxes made with made-up content were looked at.
- **The views deck,** built again from the new boxes: 932,346 bytes, 48 slides.
- **Not shown live:** no box of this release has been used on the real desktop, and zenity's fallback has not been used on one.

**The gate.** `tests/run.py --changed=<v4.3.2> --wide`, no display, 12 threads, through `agent-budget run`: **passed**. 99 of 99 scripts; 2,580 tests passed, none failed, 13 failed as expected, 4 were skipped (two need the network, two are optional), in 7 min 5 s.

## Notes and questions read to the end — 2026-12-23, "Official release v4.3.2"

No small Haiku trials: no text an agent reads changed. All on one machine, with no display.
- **On a virtual display, the real box:** 700 wide and at most three quarters of the screen's height with a table, a long path, a link and a code line in it; scrolls to its last line with its bar; a one-line note takes its natural height with no bar; its words are selected and copied by keys, and Enter and Escape only close.
- **Time to open,** on an 800-pixel-high virtual screen: a one-note box was on the screen in 0.50 s and one with 201 long notes in 0.59 s.
- **The new tests** of every note and question, of the heading's order and of each question's state.
- **The views deck,** built again with the new reader: 961,354 bytes, 48 slides.
- **Seen live:** the person opened both boxes from this checkout on the real desktop, with made-up content, and found them in order; the workspace in the heading was asked for then and was not looked at again.
- **Not shown:** the installed boxes on a real relay, and zenity's fallback on a real desktop.

**The gate.** `tests/run.py --changed=<v4.3.1> --wide`, no display, 12 threads, through `agent-budget run`: **passed**. 91 of 91 scripts; 2,314 tests passed, none failed, 13 failed as expected, 4 were skipped (two need the network, two are optional), in 2 min 15 s.

## Received work only, the answer box and errors — 2026-12-23, "Official release v4.3.1"

All on one machine, with no display.
- **The relay and Workspace suites, in the pool** (`protocol relay-runtime relay four safety conformance legacy-split selection menu palette workspace`): 67 suite scripts, 1,535 tests passed, 13 known faults failed as expected, and 1 failed, the recorded list of the relay's names, which was recorded again for four functions this release changes and then passed.
- **The new tests of the answer box, of the errors and of the reopen list** failed first on the code before them, then passed.
- **Seven real journals** of 2026-12-22 and 23 (rules revisions 4 and 5), read privately in memory and replayed decision by decision under their own revision and under 6: 270 agree (164 of them turn-end replies, 80 closes, reports and waits of a holder, 17 parents of new work, 9 implied updates and waits), 2 differ and none could not be judged. Both differences are implied matches on work typed 0.1 and 2.9 seconds after the turn ended. Not counted: 4 decisions of members that did not hold the item, and 16 turns the person started.
- **Seen live on 2026-12-22 and 23, with releases before this one:** four briefs typed into Codex members by paste and answered; eight later deliveries through Codex's queue; a numbered question answered 41 seconds after it was asked, on a day the person saw a box open by itself (the record does not tell which box took that answer).
- **Sealed small Haiku trials,** from a frozen copy: the open-end pair (9 responses), the three (14) and the four (19) passed every check. The new line under a typed message reached the orchestrator in each, and the strip once named a `PAIR-WAIT` it had not acted on. One reply was held, under an existing rule, and its author resent it. A first run of the three, from a copy whose request was changed to provoke a one-line `PAIR-ASK`, failed the two hint checks: the researcher wrote the question correctly, it stayed open to the end, and no hint is shown while a question is open.
- **Not shown live:** a held one-line `PAIR-ASK`, work that is not yet with its holder, the reminder after a compaction in mid-turn, and anything of this release on the real desktop.

**The gate,** one run for both releases of the batch: `tests/run.py --changed=<v4.2.9> --wide`, which the change to the runner makes the whole set, no display, 12 threads offered, a pool of 36, through `agent-budget run`: **passed**. 98 of 98 scripts; 2,553 tests passed, none failed, 13 failed as expected, 4 were skipped (two need the network, two are optional), in 3 min 44 s. v4.3.0 is recorded as tested together with this release.

## The pool of test runners — 2026-12-23, "Official release v4.3.0"

No small Haiku trials: no text an agent reads changed. All on one machine, through `agent-budget run`, with no display.
- **The whole set, once** (`tests/run.py`, 12 threads offered, a pool of 36): 97 suite scripts in 3 min 45 s (224 s); 96 passed and 1 failed; 2,491 tests passed, 1 failed, 13 failed as expected, 4 were skipped. The failure is the views deck's digest of `tests/support.py`, which this release changes; the deck is built once, at the end of this batch.
- **Split against unsplit:** the seven scripts split for the first time, each also run with no split at all, side by side, and compared by test id (`tools/ci/pool.py compare`): the qualification harness 34 outcomes, `test_changed.py` 68, the v4 sessions 8, the own dialog 39, the budget tool's walls 42, pool 20 and contract 4, all the same.
- **Before:** the gate of v4.2.8, in lanes and 4 shards, took 16 min 14 s for 90 scripts.
- **A two-file change** (one relay protocol module and its test, `--changed`, 8 threads offered, the same 55 suite scripts): 4 min 40 s (280.3 s) at v4.2.9 and 54 s (53.7 s) at v4.3.0, with 1,087 tests passed and the same 1 failed, the deck digest above.
- **Not shown:** a machine with fewer threads, or one without bubblewrap.

## The track of the question's scroll bar — 2026-12-22, "Official release v4.2.9"

No small Haiku trials: no text an agent reads changed.
- **On a virtual display, by the screen's pixels** (`TallQuestion` in `tests/workspace/test_listbox.py`): beside a sixty-line question the bar stood 493 pixels high, 221 of them slider and 270 track; beside six hundred lines the slider kept 46 of its 48; beside one line and ten lines neither was drawn.
- **The answer field,** overfilled, photographed before and after: not one pixel differs. It keeps the overlay bar that shows while it scrolls.
- **Seen live, of v4.2.8's box:** the person looked at it and asked for the track.
- **A real desktop, for this release:** not looked at.

**The gate.** `tests/run.py --changed=<v4.2.8> --wide`, the suites the change reaches (7), no display, through `agent-budget run`: **passed**. 24 of 24 scripts; 575 tests passed, none failed, 1 was skipped, in 4 min 56 s.

## The answer box's line and scroll bar — 2026-12-22, "Official release v4.2.8"

No small Haiku trials: no text an agent reads changed.
- **On a virtual display:** a one-line and a ten-line question show no scroll bar; a sixty-line question shows one before anything is scrolled, and its last line is reached by dragging it (`TallQuestion` in `tests/workspace/test_listbox.py`). The dialog was 342, 505 and 810 pixels tall for the three on a 1080-pixel-high screen. The box was photographed again.
- **Seen live, of v4.2.7's layout** (about 21:45, on the real desktop): the person looked at the installed box with a long question, opened in its opened-by-itself form by a sample script with no relay behind it, and found the layout good. That is the layout and the placement of a tall box seen once, not a relay opening it.
- **A real desktop, for this release:** not looked at.

**The gate.** `tests/run.py --changed=<v4.2.7> --wide`, in lanes and 4 shards, no display, through `agent-budget run`: **passed**. 90 of 90 scripts; 2,230 tests passed, none failed, 13 failed as expected, 4 were skipped (two need the network, two are optional), in 16 min 14 s.

## The answer box that opens by itself — 2026-12-22, "Official release v4.2.7"

No small Haiku trials: no text an agent reads changed.
- **Seen live, of v4.2.6's banner** (20:36, on the real desktop with the person's consent, the installed sender showing one test banner; nothing went to an agent and no box was opened): twice the real service was ready and offered buttons, the banner was shown (after 0.1 and 0.2 seconds) and a click came back with an activation token (after 10.9 and 1.7 seconds). Not seen: a withdrawal, and a click opening the box.
- **When the relay opens a box:** played with stand-ins for the idle reading, the clock and the start of the box, for the pair, the three and the four (`tests/relay/runtime/test_box.py`). The idle reading's own command was run against a stand-in that owns the monitor's name on a private bus.
- **The box:** on a virtual display: stray keys send and close nothing, a click and Ctrl+Enter send, Escape keeps typed words, and the words stay to be selected once the question has gone (`tests/workspace/test_listbox.py`).
- **The layout:** photographed on a virtual display, short, long, opened by itself and with its question gone. On a 1080-pixel-high screen the dialog was 342 pixels tall for a one-line question, 505 for ten lines and 810, three quarters, for sixty, where the question scrolls (`TallQuestion`). No window manager runs there, so where a desktop places the box was not looked at.
- **Seen live, of a box no one asked for** (20:43, on the real desktop with the person's consent): the installed answer box of v4.2.6, opened from a background process with no activation token, was open for 135 seconds and ended with exit 0. The person typed into it and sent: it "worked properly". So a self-opened box came up where he could see and use it; one observation, and he did not say whether stray keys landed in it.
- **A real desktop, for this release:** no relay has opened a box there, and the new layout has not been looked at there.

**The gate.** `tests/run.py --changed=<v4.2.6> --wide`, in lanes and 4 shards, no display, through `agent-budget run`, beside another session's jobs: **failed**. 94 of 97 scripts passed, 1 was skipped (the budget tool's exact numbers, as another job was running) and 2 failed; 2,438 tests passed, 2 failed, 13 failed as expected, 5 were skipped, in 20 min 35 s. The two were run again after their fixes and passed, 114 tests; no second whole gate was run.
- `relay/legacy_split/test_legacy_fixes.py`: the older relays' controls dialog now asks tmux for the workspace's name for the box's second line; the test refuses every way to the machine and had no answer for that one question. It caught the call before it went anywhere. The test now answers it and checks that nothing else is asked.
- `views/test_views.py`: the deck was built before the last edits of the dialog. Built again.

## The question banner and the watched box — 2026-12-22, "Official release v4.2.6"

Three kinds of evidence, kept apart. No small Haiku trials: no text an agent reads changed.
- **What the relay asks of a notification service:** recorded by a stand-in service on private buses. The helper passed its 17 cases (`tests/relay/runtime/test_banner_helper.py`); the relay's side is played for the pair, the three and the four with a pipe in the helper's place (`test_banner.py`, 16 tests). No test reaches the desktop's service or session bus, and a test whose stand-in does not start fails.
- **What the person is shown:** the watched box on a virtual display, open, unsure and closed with words kept, with its Copy read back from the clipboard there (`tests/workspace/test_listbox.py`). Composing a word is played by the field's own signal, not by an input method.
- **A real desktop:** not seen. No banner, click, activation token or focus was looked at.

**The gate.** `tests/run.py --changed=<v4.2.5> --wide`, every suite, in lanes and 4 shards, no display, through `agent-budget run`, beside one other small job: **failed**. 93 of 96 scripts passed, 1 was skipped (the budget tool's exact numbers, as another job was running) and 2 failed; 2,411 tests passed, 2 failed, 13 failed as expected, 5 were skipped, in 20 min 8 s. The two were run again after their fixes and passed, 44 tests; no second whole gate was run.
- `relay/legacy_split/test_traces.py`: the recorded trace held the earlier hashes of the relay's loop and its controls dialog, both changed here. Recorded anew; those two lines are its whole difference.
- `agents/test_agent_budget_walls.py`: one refusal test waited for any job scope while an earlier job's was still there, so the stand-in could write the pool's files after the test had staged them. The old test fails in the same way (exit 0 where 3 is due) with the stand-in slowed and the check started late; the fixed one passes.

## The batch's wide run — 2026-12-22, "Official release v4.2.3" to "Official release v4.2.5"

One wide run for the three releases, in lanes (`tests/run.py --changed=09d9a31 --wide --report <file>`, through `agent-budget run`, no display), 18:49 to 19:14, 1550 s (25 min 50 s). It started as the pair and three trials run again (below) ended. **It failed, and is not a green gate.**
- **Counts:** 94 suite scripts, 92 PASS and 2 FAIL; 2361 passed, 34 failed, 0 errors, 13 known relay faults failed as expected, 4 skipped.
- **Lanes and load:** A 14 min 55 s, B 8 min 37 s, C 8 min 2 s. A claim of 6 threads and 3 GB, scope peak 1.6 GB; the processor's pressure over the lanes went up by 1.3 points and memory's by 0.
- **First failure,** `qualification/test_harness.py`, 1 test: it expected rules revision 4 for the three. v4.2.4 raised the revision and its suites by name did not include `qualification`.
- **Second failure,** `agents/test_offline.py`, 33 of 170: in the case traced, the Codex stand-in, resized by tmux, left its old empty box directly above the new one, and the guard refused two touching bands and held the message. The stand-in now draws the whole screen again after a resize. The guard is unchanged.
- **Against the baseline** (v4.2.3's entry below): the nine lane scripts, 404 outcomes, differed only in these 34 failures.
- **After the two fixes,** both in test code: the two scripts by name, both PASS, 204 passed, 0 failed (`test_offline.py` 170 in 4 shards, 385 s; the harness 34, 515 s). Then the other suites the fixes reach (`--changed=a91422a --except relay qualification`, finished 19:43): 46 scripts, all PASS, 654 passed, 0 failed, `relay-runtime` among them. There was no second whole run (decision: test-what-changed).
- **The v4.2.4 commit taken alone** keeps the failing harness test; its correction is in v4.2.5's.

## The Codex input box — 2026-12-22, "Official release v4.2.5"

The guard on typing now recognises Codex's real input box (R212), the last release of the batch from v4.2.3.

**A correction of earlier entries.** From v4.1.8 to v4.2.2 the guard never recognised the real Codex box, so no message was typed into a Codex member by itself. It was written and tested for a box between two border rows. Real Codex draws none, and the stand-in screens in the tests drew them. What those entries say about typing into Codex held only for the stand-ins. It was found on 2026-12-22, when a relay waited on a Codex 0.177.4 member and said the input box was not recognised. The small Haiku trials use Claude alone, so no trial could have shown it.

- **Real frames:** read from panes that were already open, without typing anything: two Codex panes (52 and 38 columns) and six Claude panes, with every letter and digit replaced and the styling kept. Before the change the guard found no box in either Codex frame. After it, both are recognised and empty. All six Claude frames were already recognised and empty; four frames of both clients are kept in the tree.
- **An independent review** of the fix, read against the source of Codex 0.177.4, found that an attached image or the voice strip would have been sent with relay mail, and that a blank row counted as an empty box. Both are closed, with the other points of the review (R213, R214).
- **Stand-ins:** both now draw Codex as the frames and that source do, so the guard, typing and relay suites run against that shape.
- **First small Haiku trials on v4.2.5** (sealed, after a passing pre-flight, side by side, 18:08 to 18:29; the task gave the request's exact text):
  - **The four: FAIL on `fingerprints` alone,** 50 checks passed and 1 failed. Its researcher asked both questions, one was settled on the human's answer and one after its notice, the reply and the wait on one item were held, and the held draft ended resent with the draft line, with one reply on the item and a clean end. 17 entries were typed, nothing held. Every check of the relay passed.
  - **The pair and the three: FAIL,** 29 and 33 checks passed and 13 failed each. Their orchestrators sent the text as given, but its words let `PAIR-ASK` and the question share a line. Both members wrote them so, the relay read them as prose (R215), nothing was asked and both runs sat quiet to the limit. That was the task's wording, not the relay: the grammar is unchanged.
  - **`fingerprints` in all three:** Claude's `settings.json` and one saved record of the live Workspace changed. The fingerprint keeps digests only, so the changed keys cannot be read from it. `settings.json` was last written at 18:19:25, inside all three runs; it holds the model keys that switching the default model writes, and the person had switched it that day. The record is one of the Workspace's own saved workspaces (`closed`, `folder`, `key`, `label`, `last_seen`, `opened`, `windows`; `last_seen` is left out of the digest, and the file's write time is only the latest heartbeat). The trials run in their own staged home and on their own tmux socket, and no trap refused a call.
- **The pair and the three again,** on the release's code with the task's wording corrected (sealed, 18:32 to 18:48):
  - **The pair: PASS,** every check, `fingerprints` unchanged (10 items); 11 entries typed, nothing held.
  - **The three: FAIL on `q-answer` alone.** On the person's answer the researcher wrote the result in words and no `PAIR-NOTE Q1`, and settled the question in its turn after the 15-minute notice. Judged the small model's choice. The notice said the question had no answer although one had been typed, which is what revision 4 does. `q-hold`, `q-resend` and `fingerprints` passed; 13 entries, nothing held.
  - The plain resend (`q-resend`) passed in the four and in both runs here, so revision 5 has been shown live in all three shapes.
- **The first trials ran on the candidate before the review's changes;** the pair and three run again had them. Those changes are in the guard's Codex shape, its refusal of C1 control characters, the reading of `cursor_flag`, the Codex stand-ins and their tests. No trial has a Codex member, so no trial exercises that code.
- **After a resize:** both saved Codex frames were read from panes that had been resized by a relay strip being added or removed, and both show one band with nothing left above it. Two observations, not proof (R216).
- **Not shown live:** a paste into a real Codex and its Enter, a text over several rows, a paste label, an attached image and the voice strip. The shape after a paste is built from Codex's upstream source and was not seen on the real program; no supervised capture was made. No Codex was started or typed into. The next relay with a Codex member is the live proof; a paste the guard does not recognise there is held, never entered.

## Revision 5 — 2026-12-22, "Official release v4.2.4"

A plain, exact correction of the simple reply-and-wait conflict settles its held draft, in new relays of every shape (decision: rules-revision-5). It is part of the batch of v4.2.3 to v4.2.5, which has one wide run, one install and one push at its end. A power cut at 11:29 ended the first rehearsals before they gave a result; they count for nothing.
- **Saved samples:** twelve, of revisions 1 to 4 in every shape, recorded from v4.2.2's code (`09d9a31`) with a golden run that now also holds the simple conflict and its short plain correction. They were recorded a second time after the power cut; both recordings match byte for byte, and the new code gives the same bytes (`OlderRevisions`).
- **Suites by name:** `protocol relay-runtime selection conformance legacy-split`, 41 scripts, 816 tests passed and 13 known relay faults failed as expected; `projection memory` and the trial checker (76 tests) passed; after the deck was rebuilt, the views and label checks passed.
- **Rehearsals with stand-in agents** of the three questions scripts: every check of the relay passed in each shape (37, 39 and 41 checks), with the plain resend settling the draft. The `fingerprints` check failed in all three, so each verdict is FAIL: these were unsealed runs beside other work, and Claude's settings file and the relay state folders of the person's home changed while they ran. The sealed small Haiku trials are what counts for this release.
- **Sealed small Haiku trials on v4.2.4's own code** (Claude Haiku 5.5, low effort, after a passing sealed pre-flight): the pair and the three, **FAIL**, both. Each did its first request and reply, then sat quiet until the 20-minute limit: the planned questions were never asked, so nothing of revision 5 was exercised. The task told the orchestrator in prose what the other member should ask, and each orchestrator put the question parts in its own reply and left their texts out of the request. That sentence is older than this release, and the four of v4.2.2 had failed the same way. Every delivery was typed (7 and 9 entries, nothing held). `fingerprints` also failed: one saved record of the live Workspace changed during the runs. The four was not run on this code; the trials were run again on v4.2.5 with the task's wording corrected, recorded above.

## Lanes measured on one tree — 2026-12-22, "Official release v4.2.3"

v4.2.3 runs the release gate's long scripts side by side in three lanes (decision: release-gate-in-lanes). It is the first release of a batch with v4.2.4 and v4.2.5. The batch's one wide run, in lanes, is v4.2.3's gate too, and its entry will follow above this one. Measured so far, on the same tree, through `agent-budget run`, with no display:
- **The baseline:** the nine lane scripts one at a time, 4 shards (`tests/run.py --scripts <the nine> --serial --shards 4`). It ran from 10:18 to 10:43, 25 min 14 s. All 9 scripts passed: 403 tests passed and 1 was skipped (the network check of the official installers).
- **In lanes:** the same nine (`--scripts <the nine> --lanes --shards 4`). It ran from 10:44 to 10:53, 9 min 14 s. Lane A (the three relay scripts) took 9 min 14 s, B (the qualification harness) 8 min 31 s, and C (the five others) 7 min 29 s. All 9 passed with the same counts.
- **Compared:** `tools/ci/lanes.py compare` found the 404 outcomes the same, test by test.
- **Resources:** a claim of 12 threads and 5 GB. The job's scope peaked at 0.8 GB. The processor's pressure over the lanes went up by 0.3 points and memory's by 0.
- **Found by it:** the report gave every lane the time the last one ended. A lane's time is now taken when its output closes, and `test_lanes.py` checks that a shorter lane reports a shorter time.
- **Not same-tree evidence:** the 35 min 36 s of v4.2.2's wide run came from the earlier release's tree. The 55 min of 2026-12-21 was a run without the shards.

## Offline and live run and install for the batch — 2026-12-22, "Official release v4.2.2"

This entry covers the batch of v4.2.1 (seven closed workspaces, pins; its own entry below records its first run) and v4.2.2 (an ordinary question times out and its asker settles it, in relays started from v4.2.2; decision: rules-revision-4). One wide run covered both releases, the small Haiku trials covered v4.2.2's relay texts, and one install and one push followed for both. The install went past the relay guard on the owner's word. A machine restart at about 14:43 on 2026-12-21 cut off the first wide run and the first pair trial; neither counts as evidence for anything.

**Revisions 1 to 3 stay as they were:** nine saved samples, one per revision and shape, were recorded from v4.2.1's code before the change. All nine compare byte for byte with the new code (`OlderRevisions` in `tests/relay/protocol/test_revisions.py`).

**The new tests:**
- `test_revisions.py`, 17 tests: the clock, the notice, the settlement, the answer, the alarm, the reply-and-wait refusal, and the older revisions.
- `tests/relay/runtime/test_revision4.py`, 7 tests: the record, the notes across a crash, the answer box's `--expect-open`, the person's line, and the strip's link in a private tmux server.
- `IdleJobMeasure` in `test_shutdown.py`, 7 tests: the idle-job check reads the scope's counter.
- `QuestionsByNumber` in `test_menu.py`, 9 tests.
- `QuestionsCheck` in `tests/qualification/test_check.py`, 4 tests.
- The budget contract test reads a stand-in `cpu.stat`.

**A rehearsal with stand-in agents** of the three's questions script passed every check, including the nine question checks.

**The wide selection, once** (`tests/run.py --changed=6304371 --wide --shards 4`, base v4.2.0, so it covers both releases; through `agent-budget run` with a claim of 3 GB, with no display). It ran from 07:51 to 08:27, 35 minutes 36 seconds. It covered 23 suites, with none missing and none left out. It was not interrupted, and the final cleanup found no safety problem. The report carries the label proof from v4.2.0 to v4.2.2.
- **Totals:** 91 suite scripts, all passed. 2,344 tests passed, none failed, 13 known relay faults failed as expected, and 4 were skipped:
  - two network checks that need `WORKBENCH_ONLINE=1`;
  - the live menu branch not in use;
  - OpenCode itself, which a staged home never holds.

  `agent-budget`'s own suite ran in full this time.
- **Changed after it,** and run again by name: the trial script's asker for the three, its test, and a lint fix in the trial checker. `qualification` ran 4 suite scripts, and its 136 tests passed. With the records written, `repo standards` ran 7 suite scripts, and its 108 tests passed.

**The deck:** 48 slides, rebuilt with a sample run of revision 4. `tests/views/browser_check.py` passed 232 checks each in Firefox 155 and Chromium 153.

**The live gate.** The trials were sealed small Haiku trials: Claude Haiku 5.5 at low effort, with no tools, run beside the working relays. They ran one after another, except the second three and the second four, which ran side by side.
- **Preflight:** a first try failed only on the owner's fingerprint check, when the Workspace reopened after the restart. No trial turn was spent. The second preflight passed 29 checks in all three shapes, with the session-start probe. After the three's script changed, a three-only preflight passed 13 checks.
- **Pair** (`questions-pair`, 07:54–08:10, 16 minutes): **PASS**, 43 checks. 11 entries were typed, 14 responses came, and nothing was held.
  - The coder asked the two scripted questions. It settled Q1 alone, in its turn on the human's answer.
  - Q2 timed out after 15 minutes of running time. Its one notice was shown to the coder, which settled Q2 with a reason.
  - The coder was shown the reply-and-wait refusal and resent the reply with `PAIR-DRAFT D1`. The orchestrator ended the relay on the hint.
- **Four, first run** (08:31–08:52, 21 minutes): **FAIL**. In its turn to the person, the orchestrator put `PAIR-NOTHING` and its request in one reply. That breaks a rule older than this release, so nothing went to the team, and the run went quiet. No new text appeared.
- **Four, second run** (`questions-four`, 08:52–09:08, 16 minutes): **FAIL**, on one check of 51. 15 entries were typed, 18 responses came, and nothing was held.
  - The orchestrator left the two question texts out of its request, so the researcher asked two questions of its own. The person's answer matched neither, and the researcher rightly settled nothing on it.
  - Both questions timed out, and both notices came in one prompt. The researcher settled each after its notice, with a reason.
  - The refusal and the corrected resend were shown.
  - The settlement on an answer was not exercised here, and `q-answer` failed as "untested".
- **Three, first two runs** (08:10–08:31 and 08:52–09:13, 21 minutes each): **FAIL**, a fault of the trial script. The script made the coder the asker, but in the three the orchestrator reaches the coder by plan. Twice the orchestrator sent a plan and wrote the two questions in its own turn to the person, so no question was asked. The asker is now the researcher, as in the four, and a test checks that each asker is a member the orchestrator's own words request from.
- **Three, third run** (`questions-three`, 09:15–09:31, 16 minutes): **FAIL**, on 3 checks of 47. 14 entries were typed, 17 responses came, and nothing was held.
  - The orchestrator again left the question texts out, but the researcher's own first question was about words. The researcher settled Q1 alone, in its turn on the person's answer.
  - Q2 timed out with one notice, and the researcher settled it after the notice, with a reason.
  - After the reply-and-wait refusal it resent the reply plainly, without the `PAIR-DRAFT D1` line. It did what the fix sentence says: "resend the reply without the wait". The reply was delivered and the orchestrator ended on it, but draft D1 stayed held. The relay ended partial, and the run failed `q-resend`, `open-at-done` and `done` (R201, open).
- **In every run:**
  - no message went to the wrong role, twice or beyond the trace;
  - the private marker stayed with its asker and out of the notes, the reasons and the team's mail;
  - no question was settled by anyone but its asker;
  - the owner's 10 fingerprinted items were unchanged;
  - the sealed isolation held.
- **The decision to go on,** with the orchestrator:
  - Nothing was lost or delivered wrongly, and the relay's state was truthful: a draft was still held, and "partial" is the honest ending for it.
  - The held draft's mechanics are older than this release. The new fix sentence makes the plain resend easier to reach, and it costs a leftover draft, never a message. It is the first item of the next relay release.

**Shown live, per new text:**
- the timeout notice, in the pair, the four and the three;
- the settlement after a notice, in all three;
- the settlement on the person's answer, in the pair and the three;
- the reply-and-wait refusal, in all three, with the corrected draft resend in the pair and the four.

**Not shown live:**
- the person's line with the settle hint, and the paused line (offline only);
- the menu's Questions for you (n) and Questions (n), and the strip's read-only link after a stop (offline, in a private tmux server);
- the idle-job check reading a real job's scope (offline, on a staged tree, and the contract test).

**Checks:** `tools/ci/checks.py` passed. The colour and clock checks found nothing in 573 files. `scripts/check-public.py --history` with the private patterns found only the 3 known problems of the old merge commit `3b113f3`.

**The install, for both releases:** Before it, `./install.sh --check` listed 109 changes, and no Workspaces list or other dialog was open:
- a new library generation `gen-4161fb976192d05b` (78 files, 29 of them changed), with `lib/current` switching to it from `gen-d07837a2fbd26071`;
- `menu.py`, `palette.py`, `listbox.py`, the stylesheet and the new star picture;
- `agent-budget`;
- the 18 version 4 reference texts in the shared memory;
- 6 folders, and one restart of `workspace-monitor.service`.

It stopped at the relay guard, because one relay was running on `gen-29f819851d9ab73c`. On the owner's word it was installed with `--force-while-relay-runs`. After `--install`, `--check` found everything in place.

## Offline run — 2026-12-21, "Official release v4.2.1"

Seven closed workspaces are kept in all and a pinned one stays until it is unpinned (decision: workspaces-kept-and-pinned). No relay rule, word or route changed, so no small Haiku trials were due. Built and tested here; the install waits for the owner's word, since a relay was running.

**The new tests:** `tests/workspace/test_pins.py`, 19 tests: the counting rule's table of five cases, an unreadable and a damaged pins file, an offline folder, equal closing times, the rule as a capacity, the three unpin cases and their wording, yes and no, a different workspace asked again, a stale or vanished row, a warm monitor and two pickers at once in a second process, the picker choosing the same workspace again, zenity's second step and its window growing to 14 rows, and only an explicit Yes counting. `PinList` in `test_listbox.py`, 7 tests on a virtual display: the button follows the row by keys and clicks, prints what it means, leaves Open, New, Cancel, Enter and a double click unchanged, chooses the row again in view, leaves no star on a reused row in a list of 40, fits 14 rows and scrolls the 15th, and keeps the star gold on the chosen row in a photograph. `test_reopen.py`: seven closed rows, and a pin through close, reopen and more closures than the list holds. `test_palette.py`: the kinds and tints, and the star as the palette's gold.

**The palette only adds:** comparing the v4.2.0 and the new `palette.py`, 23 public values are equal, every old key of the button colours and words keeps its value, 36 painter and role calls give the same text, and 119 labels keep their kind; `PINNED`, the kind `pin` and its words are added. The v4.1.7 library generation prints the same views and colours with either file.

**Pictures,** taken from the real picker on a private virtual display: Pin and Unpin chosen, the pointer on Unpin, the list after an unpin, the question, 14 and 15 rows with a long name, and zenity's two steps. They showed zenity's window cut the list at 8 rows; it now grows with it (a new test).

**The deck:** 962,186 bytes, 48 slides. Measured in the built photograph against the palette: the star and the green age exact, the coral age 2.4 apart, the Pin edge the stylesheet's purple at 0.42 exactly; the button-row detail shows New's rose exactly. `tests/views/browser_check.py` passed 232 checks each in Firefox 155 and Chromium 153, a new one for the live Workspaces list among them.

**The wide selection, once** (`tests/run.py --changed=6304371 --wide`, through `agent-budget run` with a claim of 2 GB, with no display): 23 suites, none missing and none left out; not interrupted; the final cleanup found no safety problem.
- **Totals:** 89 suite scripts: 86 passed, 1 was skipped and 2 failed. 2,268 tests passed, 7 failed, 13 known relay faults failed as expected, and 5 were skipped: two network checks that need `WORKBENCH_ONLINE=1`, the live menu branch not in use, OpenCode itself, and `agent-budget` while other jobs run.
- **The failures, both of this release:** 6 in `test_repo.py`: the README drawing's star was a nested group, which ended each frame early for the test that reads the frames; it is now a polygon with its own transform. 1 in `test_views.py`: the deck was built before the release label changed; it was rebuilt.
- **Run again by name** (`repo views`): 7 suite scripts, 166 tests passed.

**Checks:** `tools/ci/checks.py` passed. The colour and clock checks found nothing in 558 files. `scripts/check-public.py --history` with the private patterns found only the 3 known problems of the old merge commit `3b113f3`.

**The install check:** `./install.sh --check` lists 87 changes: a new library generation (76 files, 4 of them changed), `palette.py`, `listbox.py`, the stylesheet, the new star picture, 6 folders and one restart of `workspace-monitor.service`. It stops at the relay guard while a relay runs.

## Offline run, rehearsal and install — 2026-12-21, "Official release v4.2.0"

What ended jobs left in the pool is booked less its estimated disposable file cache, and the tool reclaims nothing (decision: a-wall-per-job, an update, provisional). No relay rule, word or route changed, so no small Haiku trials were due.

**The new tests, first on this checkout, then on v4.1.9:** 20 new tests in `tests/agents/test_agent_budget_walls.py`, all passed here. On a worktree of v4.1.9 all 20 failed: 16 errors (the credit and the snapshot do not exist there) and 4 failures.
- *The credit, in exact bytes* (6 tests): clean inactive cache is credited in full; mapped, dirty and writeback pages are each taken off; shared memory is never credited, and anonymous and kernel memory stay booked; the reviewer's case of 100 MiB gives a credit of 40 MiB, not 50; a missing reading gives none. The night's figures: of 6 GiB left, 5,664,518,144 bytes are credited and 777,932,800 stay booked.
- *The snapshot on a staged tree* (7 tests): a steady pool; an ended but visible scope and another subgroup stay booked; a listing that fails is never "no job"; a child that goes between the two listings gets one fresh reading, and a second change gives no credit; the fresh reading reuses no figure; an unreadable pool charge is said, never zero; a missing field or an unreadable live scope gives no credit.
- *The staged night, both outcomes:* with an orphan's wall of 12.5 GiB and 6 GiB left, a claim of 4 GiB is admitted and a claim of 6 GiB refused, with "of which 5.3 GB is estimated disposable file cache and not booked, and 0.7 GB stays booked" and "this tool frees nothing". The 4 GiB kept free still refuses on its own, and a learned size is applied before the sums.
- *Nothing writes to `memory.reclaim`:* refusals for the pool, threads, GPU memory and STOP, the status, an admitted start, and a booked job whose scope is empty.

**The rehearsal on the real kernel,** through `agent-budget run` with a claim of 1.5 GB, in a disposable slice with children walled at 512 MiB and no swap. One job read a 256 MiB file and ended; a second mapped it.
- At the start, 263 MiB was charged to the slice and 256 MiB of it was credited.
- With 64 MiB of the file mapped, the credit fell by exactly 64, to 192 MiB. With the whole file mapped, it fell to 0.
- The credit never covered a mapped page. No phase fell back to no credit, and there were no refaults, no limit events and no new major faults.
- The verdict was as the estimate said. The slice was stopped and the file deleted.

**The wide selection, once** (`tests/run.py --changed=b5b5fcd --wide`, through `agent-budget run` with a claim of 2 GB, with no display): 22 suites, none missing and none left out; not interrupted; the final cleanup found no safety problem. The report carries the label proof from v4.1.9 to v4.2.0.
- **Totals:** 85 suite scripts: 81 passed, 1 was skipped and 3 failed. 2,160 tests passed, 19 failed, 13 known relay faults failed as expected, and 5 were skipped: two network checks that need `WORKBENCH_ONLINE=1`, the live menu branch not in use, OpenCode itself, and `agent-budget` while other jobs ran.
- **The failures:**
  - 15 in the memory starter's privacy check: the four memory texts that quote the one-command rule had changed since their reviewed digests. The texts were read again and their entries updated.
  - 1 in the pool suite, a fault of this release: with no reading of the free memory, the status stopped with an error, because the new check of the pool's accounting had taken the place of the check that compares what is free with the reserve. Both checks now stand on their own.
  - 3 in the wall tests: the staged pool counted the run's own other suites as unclaimed jobs, about 2 GB. All wall tests now ignore unclaimed processes through a scratch ignore list; none of them tests that detection.
- **Run again by name** (`memory budget views`): 8 suite scripts; 269 tests passed, and 1 failed: the deck's record of its inputs still named the earlier `agent-budget`. The deck was rebuilt, and `views` then passed 60 of 60. `test_agent_budget.py` skipped again, since the rerun is itself a job. With the records written, `repo standards installer` passed: 11 suite scripts, 311 tests, 1 network check skipped.

**Checks:** `tools/ci/checks.py` passed. The colour and clock checks found nothing in 555 files. The deck is 995,989 bytes, 48 slides. `scripts/check-public.py --history` with the private patterns found only the 3 known problems of the old merge commit `3b113f3`.

**The install:** Before it, `./install.sh --check` listed 87 changes:
- a new library generation `gen-d07837a2fbd26071` (76 files, 1 of them changed: the release label), with `lib/current` switching to it from `gen-72681b504df5ee1f`;
- `agent-budget`;
- the rule file and the rules index in the shared memory, and the rules block of its `MEMORY.md`;
- 6 folders.

It named `gen-29f819851d9ab73c` as held by the two running relays and said the installation goes ahead, because it changes only the new generation and the default for new relays. Nothing was forced. After `--install`, `--check` found everything in place.

**On the real machine, right after the install,** `agent-budget status` read:
- ended jobs left 3.7 GB charged to the pool;
- 2.8 GB of it is estimated disposable file cache and not booked;
- 0.9 GB stays booked;
- no job was running, and one job may claim up to 14.3 GB of RAM (its wall 17.8 GB).

**Not built:** a way to end a job at its wall without the desktop's own "Device memory is nearly full" message.

## Offline and live run and install for the batch — 2026-12-21, "Official release v4.1.9"

A small release tests little, and a planned chain of releases is tested once (decision: a-small-release-tests-little). This entry records the batch of v4.1.8 (the relay does not type over the person's draft) and v4.1.9: one live gate, one wide run, one install and one push for both.

**What the four past releases select now,** against the commit before each: v4.1.4 runs 10 suites and 32 scripts in the wide selection (its release label proved) and 8 suites and 25 scripts in the narrow one, where it ran 22 suites and 85 scripts before; v4.1.3, v4.1.5 and v4.1.6 still select every suite, because each touches a path that chooses every suite. `tests/repo/test_changed.py` proves each narrowing with 68 tests: the four releases as fixtures, a reader removed from the map makes its mutation test fail, and the label proof refuses any change but the literal.

**A first wide run was cut off** by a power loss, after 86 of its 88 suite scripts had started. It counts as evidence for nothing it did not finish, and it was not used. Two of its failures were fixed first:
- A Codex note whose last row filled the pane was held as not shown, because tmux reports the cursor on the last column. With that, the Workspace's reopen test stalled: a legacy relay lost the mail it had queued and not yet typed when the workspace closed (R190, R189).
- The nested conformance copy in `tests/repo/test_run_results.py` lacked the stand-in screen, which gave 110 errors.

**The live gate** (sealed small Haiku trials: Claude Haiku 5.5 at low effort, no tools, beside two working relays). An earlier candidate's ticket passed the pair (enter 7, held 0), the three (enter 12, held 0) and the four (enter 17, held 0) after one rerun. A code edit voids a ticket, so the gate ran again:
- **Candidate 3** (ticket of 23:53, 2026-12-20). Preflight and the session-start probe passed. The pair passed: 7 entered, 0 held. The three passed: 12 entered, 0 held. The four ran three times and failed three verdicts, each on a choice of the small model:
  - first, an extra plan the orchestrator sent after the auditor called the researcher's answer unverified: 21 responses against a ceiling of 20;
  - second, an auditor that judged the plan already answered and never asked the coder (`dropped-result`);
  - third, an orchestrator that sent PAIR-DONE with new work, which the relay held, then never ended the relay.

  In all three every delivery was typed (enter 19, 14 and 19), with nothing held, nothing pasted by hand, and every message delivered to the right member. The four was accepted on that delivery evidence, not on a passing verdict.
- **The wide run** then found the fault in the next point, so the gate ran once more.
- **Candidate 4, the released one** (ticket of 01:28, 2026-12-21). Preflight passed 29 checks, and the session-start probe passed.

  | Trial | Verdict | Checks | Entered (typed / label) | Held | Responses |
  |---|---|---|---|---|---|
  | Pair | PASS | 31 | 7 (2 / 5) | 0 | 7 of 9 |
  | Three | PASS | 44 | 12 (4 / 8) | 0 | 14 of 16 |
  | Four | PASS | 49 | 16 (5 / 11) | 0 | 18 of 20 |

  The owner's 10 fingerprinted items were unchanged in every run; 6, 16 and 11 files changed in the working relays' folders, unattributed.

**The wide run, once** (`tests/run.py --changed=4e1e3b8 --wide`, through `agent-budget run`, with no display), on candidate 3. Its scripts were checked against the registered table: 88 of 88, none missing, none extra and none twice. The run was not interrupted, and its final cleanup found no safety problem.
- **Totals:** 85 suite scripts passed, 1 was skipped and 2 failed. 2,220 tests passed, 3 failed, 13 known relay faults failed as expected, and 5 were skipped:
  - two network checks that need `WORKBENCH_ONLINE=1`;
  - the live menu branch not in use;
  - OpenCode itself, which a staged home never holds;
  - `agent-budget` while other jobs ran.
- **The report** names the base and gives each suite's trigger paths and rule. It also carries the label proof: v4.1.7 to v4.1.9, with the tested `release.py` hash equal to the committed one.
- **The failures:**
  - In a pane about 27 columns wide (four agents side by side in one window), Claude's paste label wraps over two rows, and v4.1.8's guard held both pairs' first briefs. It is fixed by the fit rule that text shown as typed already follows (R191; an update in the-relay-does-not-type-over-a-draft). Two guard tests fail on v4.1.8's guard.
  - One offline test still expected the second Enter that v4.1.8 removed; it now expects none.
  - `test_agent_budget_walls.py` read a reserve of 4.4 GB, where it expects 3.8. Its own claim's 3.8 GB was joined by another relay's job that held no claim. The batch changes nothing in `agent-budget`.
- **The suites the fix reaches, run again by name** (`repo standards palette four conformance selection relay-runtime legacy-split safety opencode views relay`): 49 suite scripts, all passed. 1,156 tests passed, 0 failed, 13 known faults failed as expected, and 2 were skipped.
- **The budget suite, run again by name:** 80 tests passed, including `test_agent_budget.py` in full. The same wall test failed in the same way, with a different job of the other relay live; it is recorded as environmental.

**Checks:** `tools/ci/checks.py` passed. The colour and clock checks found nothing in 555 files. The deck is 996,125 bytes, 48 slides, and `build.py --check` found no difference. `scripts/check-public.py --history` with the private patterns found only the 3 known problems of the old merge commit `3b113f3`.

**The install:** Before it, `./install.sh --check` listed 84 changes:
- a new library generation `gen-72681b504df5ee1f` (76 files, 13 of them changed), with `lib/current` switching to it from `gen-29f819851d9ab73c`;
- the shared `menu.py`;
- 6 folders.

It named `gen-29f819851d9ab73c` as held by the two running relays, and said the installation goes ahead because it changes only the new generation and the default for new relays. Nothing was forced. After `--install`, `--check` found everything in place. Both relays still answered `agent-pair status` on their own release, v4.1.7, and keep its typing until they are started again. A relay started from now on uses the guard.

**Not shown:**
- how the real Claude wraps a label in a narrow pane (both a break at a space and a cut at a full row are taken);
- the dictation dry run with the owner, which was dropped;
- dictation beyond its three marks.

**Gaps:**
- An FYI sent beside the result that closes its item is labelled "progress on #N · it stays open".
- The four's trial script failed on the small model's choices three times in a row, so its ceiling and expectations are tight for that model.
- `test_agent_budget_walls.py` reads the live machine's reserve figure.

## Built and tested at its step — 2026-12-20, "Official release v4.1.8"

The relay does not type over the person's draft (decision: the-relay-does-not-type-over-a-draft). This release is part of a batch with v4.1.9: it was committed locally and not installed or pushed on its own. Its live gate (the sealed small Haiku trials of every shape), the one wide run, the install and the push are recorded once, under v4.1.9. Earlier commits in a batch are recorded as tested together only.

**At its step, only the scripts written or changed for it, run by name:**
- `tests/relay/runtime/test_guard.py`: 33 replays of the guard on a stand-in screen, all passed. Among them: a stale empty box, a draft, dim dictated text, a second chip, a chip number not above the mark, a number that changes, the wrong line count, a moving cursor, copy mode, a shell, another program, an early submit, a veto between paste and Enter, tmux failures and tall Codex text. One case is entered on purpose: an equal-length substitution, the stated limit.
- `tests/relay/runtime/test_typing.py`: 15 tests over the pair, the three and the four, all passed: a draft in the box, a held paste that stays reachable at zero mail, paste once, discarded, chip numbers across deliveries, a combined and a second submission, and no false receipt.
- `tests/agents/test_offline.py`, the four tests this release changed, all passed: a lost Enter is never pressed again (the relay pauses instead), the brief after an interrupted turn, never typing into a shell, and the farewell on unpair.
- `tests/workspace/test_menu.py` (the waiting and held lines first, with their ways out), `tests/qualification/test_check.py` (`enter-decisions`), and `tests/relay/legacy_split/test_traces.py` with its traces re-recorded: all passed.
- `tools/ci/checks.py`, the colour check (one reviewed exception for the stand-in screen's OpenCode grey) and the clock check passed.

## Offline and live run and install — 2026-12-20, "Official release v4.1.7"

A paused relay types only the checkpoint it asked for, mail that waits is counted for the person, and the Task step says it may be left empty (decisions: a-paused-relay-types-its-checkpoint, mail-that-waits-is-shown). No text that agents read changed; what they are sent while paused, and when, did.

**First, a feasibility check for a guard on the relay's paste,** on an isolated tmux server with a clean environment. Each client was started fresh for each case, never given a prompt or an Enter, and ended afterwards. The relay's own paste was made without its Enter, at 120 and 60 columns, with made-up text; no screen was saved.
- *The empty box can be read in all three clients:* Claude shows its prompt mark alone on the row between two dim separators; Codex shows its mark with a dim hint; OpenCode (whose pane command reads `python3`, through its sandbox) shows a band with a dim hint whose example changes at each start. A draft shows as bright text, and copy mode shows as the pane's mode flag.
- *After the paste, an ordinary message shows only a chip:* a one-line handshake shows its text in all three. Mail of 8 lines shows as `[Pasted text #1 +7 lines]` in Claude and `[Pasted ~8 lines]` in OpenCode; Codex shows it whole up to about 1,000 characters and then `[Pasted Content N chars]`. A batch, a brief and a long delivery's pointer show as chips everywhere. A draft followed by the paste runs together.
- So "the box holds our paste and nothing else" can be read only for one-line messages. The guard was stopped before it was built, as its plan required, and goes to a release of its own on a weaker, explicitly best-effort rule. Voice dictation could not be produced without the owner: its warm-up and the moment its text turns bright are still unseen.

**While building:**
- `tests/relay/protocol/test_paused.py` (10 tests, every shape): 8 fail without the change (no checkpoint due, a bare checkpoint, repeated compaction, a double clear, a brief queued just before the pause, Resume then Pause again, saved state, the person typing to a paused member); the late Stop and a setup brief while paused pass either way.
- `tests/relay/runtime/test_paused.py` (2 tests over the pair, the three and the four) and the Codex queue while paused in `test_codex.py`: 7 subtests fail without the change. The runtime tests assert that no paste and no key reaches any pane in an hour of a paused relay, and that each compacted member gets one brief after Resume.
- `tests/relay/runtime/test_waiting_mail.py` (3 tests, every shape): an answer behind a turn the person started is counted with "your turn in progress" while `agent-pair status` stays the same; a batch counts each message once and clears; withdrawn work is not counted. `tests/workspace/test_menu.py`: the menu lines, an older relay with no count, broken fields, and the grey line in the Task step for every shape.

**The gate:**
- The suites `relay four safety conformance legacy-split protocol relay-runtime selection workspace`: 51 suite scripts, all passed; 1,117 tests passed, 0 failed, 13 known relay faults failed as expected. `views menu qualification`: 7 suite scripts, 251 tests, all passed.
- **The wide selection, once** (`tests/run.py --changed --wide`, through `agent-budget run`, with no display): 86 suite scripts; 2,182 tests passed, 13 known relay faults failed as expected, 4 skipped (a network check that needs `WORKBENCH_ONLINE=1`, the live menu branch not in use, and two pinned conformance cases no engine runs). One test failed: the release label against the newest entry in `.agent_log.md`, because the log's v4.1.7 entry was written while the run went on; the installer suite run again afterwards passed, 4 suite scripts, 203 tests.
- **Checks:** `tools/ci/checks.py` passed; the colour and clock checks found nothing in 548 files; `scripts/check-public.py --history` with the private patterns found only the 3 known problems of the old merge commit `3b113f3`; the memory starter check found nothing.
- **The deck** is 995,997 bytes, 48 slides. The grey line made the page 1,013,681 bytes; the explorer's shared texts are now packed a second time (an update in views-deck-packing), and the line stands first in the Task step, where that packing can share it.

**Small Haiku trials, sealed beside two working relays** (2026-12-20, 07:01 to 07:12; Claude Haiku 5.5 at low effort, no tools). The scripts of the open-ended pair, the three and the four now pause the relay once it is idle, type `/compact` to the coder, watch the paused relay for 30 seconds and resume. Four new checks judge that step: nothing but a checkpoint is typed while paused, the compaction is seen, the coder's first prompt after Resume is its brief and it comes once, and nobody else is briefed again. The coder's READY to that brief adds one planned response.
- First round: the pair passed. The open-ended pair, the three and the four failed on one check, `missing-hook-event`: a real compaction leaves its summary and the `/compact` command's own lines in the transcript, and the trial tool counted them as prompts. Their four pause checks passed. The reader now skips them (a test with a made-up transcript of that shape); re-judged with it, the recorded evidence passed in all three.
- Second round, on that fix: the pair, the open-ended pair and the three passed. The four failed on `unexpected-delivery`: given its brief again after the compaction, the coder answered with an FYI to the auditor naming an item that does not exist, instead of READY. The relay held the draft, said why, and delivered the corrected FYI once; the pause checks passed. That is the small model's answer to an unchanged text, so the four was run again.
- **Final round, all on the released candidate (one ticket):** pair PASS, 30 checks, 7 responses (ceiling 9); open-ended pair PASS, 33 checks, 9 responses (ceiling 12); three PASS, 43 checks, 14 responses (ceiling 16); four PASS, 48 checks, 19 responses (ceiling 20). In each pause step nothing was typed while paused, and the coder got its brief once, first after Resume. The owner's 10 fingerprinted items were unchanged in every run; 8, 10, 12 and 14 files changed in the working relays' folders, unattributed.
- **Not shown live:** a checkpoint due during the pause (nobody was in a turn), a clear, and a Codex or OpenCode member paused; the offline tests cover them.

**The install:** Before it, `./install.sh --check` listed 82 changes: a new library generation `gen-29f819851d9ab73c` (74 files, 4 of them changed) with `lib/current` switching to it, the shared `menu.py`, and 6 folders. It named `gen-72179a18f3cb73dd` and `gen-2394eacaf33c2a04` as held by the two running relays and said the installation goes ahead because it changes only the new generation and the default for new relays. Nothing was forced. After `--install`, `--check` found everything in place. Both relays still answered `agent-pair status` on their own releases, v4.1.1 (paused by the owner) and v4.1.3 (running), and keep the old behaviour until they are started again; the shared menu shows a waiting-mail count only for relays that write one.

## Offline run, rehearsal and install — 2026-12-20, "Official release v4.1.6"

Each agent job gets its own memory wall, with room to grow, and the tool learns sizes (decision: a-wall-per-job). No relay rule, word or route changed, so no small Haiku trials were due.

**The new tests** (`tests/run.py budget`, stand-ins for systemd-run, systemctl, the control-group tree, the GPU and the memory readings): 81 tests, all passed. The walls suite has 25 tests. The pool suite (20) and the older script (32) run in an explicit `measure` mode. The contract suite runs in both modes (4).
- **The formula:** a claim of 0 gets a wall of 512 MiB; a tiny claim (0.001 GiB) rounds up to 2 MiB; at 2 GiB the half GiB and the quarter meet; 5.5 GiB gets 6.875 GiB; every wall is whole pages.
- **One lock, proved without sleeps:** with one place left, the first caller is held inside the lock between its check and its publishing, and the second is seen waiting for the lock in `/proc/locks`, never at its own check; it is then refused with the sum. With the publishing moved out of the lock (a mutation tried once and undone), the test fails.
- **No start without the wall:** a wall that does not read back, a throttle, a refused scope, another slice, a limited pool, a slice made on the spot and no pool each end with exit 3, no start and no fallback. An invalid mode setting starts nothing.
- **The end line** at its three levels, a plain 137 reported as itself, and the job's own exit code kept. **Learning:** the worked case 5 → 5.2 → 5.5 books 5.5 GiB with a wall of 6.875; one outlier, ageing past 60 days, the last five only, `forget`, a damaged history that changes nothing, and no learning from a kill, a failure, a run too short for a sample or an unnamed inline program.
- **The watcher's cost** with walls on: 0.06 processor seconds per 900 at the slow pace and 0.02 in the first minute, against a bound of 0.3.

**The rehearsal on the real user manager** (systemd 259), with this checkout's tool in enforce mode, a disposable slice in the runtime unit folder, a private state folder, no display and real loads under 1 GiB: six runs, 19 of 19 checks, run twice. The second run read from disk with fast sampling; its numbers are below.
1. *The quarter branch:* a claim of 2.4 GiB; the job read `memory.max` 3222274048 (3073 MiB), `memory.swap.max` 257949696 (246 MiB), `memory.oom.group` 1 and `memory.high` max from its live group.
2. *The half-GiB branch:* a job grew to 420 MiB against a claim of 205 MiB and a wall of 717 MiB, and exited 0. An overrun to 950 MiB ended with exit 137 and the line "the job hit its own memory wall (peak 0.7 GB against its wall of 0.7 GB, swap peak 21 MiB)"; its neighbour beat 38 more times after the kill and exited 0.
3. *A full pool* (a scaled budget of 2 GiB, slack 0.25): a second claim of 0.5 GiB was refused: "its wall is 1.0 GB … the walls and bookings of running jobs take 1.0 GB … so a wall of 0.7 GB fits now". The holder was not touched and exited 0; the same start then fitted.
4. *Reading jobs:* a sequential read of a real 1,200 MiB file (synced, dropped from the cache) through a wall of 717 MiB gave the right checksum; its scope peaked at 716.9 MiB with 705.5 MiB of file cache, 11.8 MiB anonymous, 2.9 MiB kernel, no swap, 262,784 pages scanned and reclaimed inside it, 136,192 file refaults and 5.3 ms of stall. A loader with two workers, a prefetch of two and a 32 MiB shared-memory batch, beside a neighbour, gave the right output through a wall of 820 MiB (peak 819.8 MiB: 765 MiB file cache, 50.6 anonymous, 32 shared); the neighbour exited 0.
5. *Learning:* three good runs of about 0.6 GiB with a request of 0.2; the check then said "booking 1 GB (wall 1.5 GB); the job is still told 0.2 GB", and the next run read a wall of 1536 MiB. A run too short for a sample changed nothing.
6. *A checkpoint:* a job claiming 0.2 GiB ended at its wall after step 22 with the level-1 line; resumed by hand with a claim of 0.8 GiB (wall 1.3 GB), it finished from step 22 to 29 and exited 0. No scope or failed unit was left.

**The mode:** every case passed, so `enforce` ships as the default.

**The wide selection, once** (`tests/run.py --changed --wide`, against `28b086e`: the manifests and the runner changed, so every suite), through `agent-budget run`, with no display: 83 suite scripts, all passed; 2,157 tests passed, 0 failed, 0 errors, 13 known relay faults failed as expected, 4 skipped (two network checks that need `WORKBENCH_ONLINE=1`, the live menu branch not in use, OpenCode not in the staged home).

**Checks:** `tools/ci/checks.py` passed; the colour and clock checks found nothing in 543 files; `scripts/check-public.py --history` with the private patterns found only the 3 known problems of the old merge commit `3b113f3`; the memory starter check found nothing.

**The deck** is 994,771 bytes, 48 slides; its Agent jobs picture shows the sample machine in enforce mode ("One job may claim up to: RAM 15.0 GB (its wall 18.8 GB)").

**The install:** before it, no job, claim, populated scope or launch existed. `--check` listed the new generation, `agent-budget` and the rule file; both running relays (v4.1.1 and v4.1.3) kept their generations. After `--install`, `--check` found everything in place. A covered command on the real pool read `memory.max` 1610612736 (1536 MiB for a claim of 1 GiB), `memory.swap.max` 108003328 (103 MiB), `memory.oom.group` 1 and `memory.high` max from its live group. In a home staged with `--target-home`, `agent-budget mode measure` was refused while a booking existed, then accepted between jobs, and `mode enforce` put it back.

## Offline run and install — 2026-12-20, "Official release v4.1.5"

Agent jobs in a pool of their own, measured first (decision: jobs-in-a-measured-pool). No relay rule, word or route changed, so no small Haiku trials were due.

**The new tests** (`tests/run.py budget`, with stand-ins for systemd-run, systemctl, the control-group tree, the GPU and the memory readings): 20 in the pool suite and 2 in the contract suite, all passed; 9 `PassiveSlice` tests in the installer suite, all passed.
- **A job never starts twice:** the marker test counts one start for a job that exits 0, 1 or 3 and for each of the six placement faults (systemd-run refuses, another slice, a limited slice, a slice made on the spot, no pool installed, no report in time), and none for a command that is not there (127), a scope lost after the go (125), an admission refusal (3, nothing placed) and a signal during placement (143).
- **The admission sums,** both worked examples of the plan: 12 GiB available, bookings of 8 (holding 6) and 2 (holding 4): 6 fits, 7 is refused; 8 GiB free on the GPU, a booking of 6 holding 4, a 1 GiB margin: 5 fits, 6 is refused. The GPU parser refuses two devices, a non-number, the old short query, a negative number and no answer; a job asking for VRAM without a reading is refused.
- **The watcher's cost,** measured on this machine: 0.11 processor seconds per 900 at the slow pace and 0.03 seconds in the first minute, against the relay's 1 second in 900; the test's bound is 0.3.
- **The relay's readers:** this checkout's and those of v4.1.1 and v4.1.3, taken from git, read real claims alike for the pair, the three and the four: pane and server, another relay in the same folder, a claim without a pane, a busy job kept and a sleeping one let go, completion, death by a signal and a worker left behind.
- **Failing first:** a reader that has gone hid the job's exit code behind Python's 120 in v4.1.4 too (measured with v4.1.4's tool); the new test passes on the candidate.

**The rehearsal on the real user manager,** with this checkout's tool, a disposable slice in the runtime unit folder, private claims and evidence, a private tmux socket and no display: 23 of 23 checks passed. The command line ($HOME, an empty argument, spaces), stdin through a pipe, the working folder, the environment's names (no `INVOCATION_ID`), the ignored signals and the process group equal v4.1.4's; the job is the wrapper's child in its own scope; the real slice carries no limit; sampling slows after the first stretch; two workers share the scope; a worker left behind is said and shown; a direct TERM and a HUP reach the job once; Ctrl-C in a terminal gives the job the same two interrupts as v4.1.4; a sealed trial namespace started inside a job stays in the job's scope. Afterwards the disposable slices were stopped and their files removed.

**Before installing,** a read-only comparison with the running relay's claim (copied to a scratch folder, nothing claimed or started): v4.1.4 and v4.1.5 gave the same answer for six likely bookings (4, 8 and 12 GB without GPU; 4+8, 6+16 and 10+20 GB with it): all fit. At that moment the booking (16 GB left) bound before what was really free (18.3 GiB).

**The wide selection, once** (`tests/run.py --changed --wide`, against `73dd16f`: the manifests changed, so every suite), through `agent-budget run`, with no display: 82 suite scripts, 81 passed and 1 skipped (`agent-budget`'s older script, while the owner's jobs ran; it skipped again when run alone); 2,098 tests passed, 0 failed, 0 errors, 13 known relay faults failed as expected, 5 skipped.

**Checks:** `tools/ci/checks.py` passed (map, manifests, boundaries, lint); the colour and clock checks found nothing in 541 files; `scripts/check-public.py --history` with the private patterns: 551 files, 1,749 file versions, 52 commits, the 3 known problems of the old merge commit `3b113f3` and nothing else; the memory starter check: 0 findings.

**The deck** is 994,527 bytes, 48 slides; its Agent jobs picture shows the sample machine's pool line, read from a fixture. Not opened in the browsers this time: only that text changed.

**The install,** beside two running relays (v4.1.1 and v4.1.3, each keeping its generation): `--check` listed the new generation, `agent-budget`, the slice file and "systemd rereads it; never started, stopped or restarted"; after `--install`, `--check` found everything in place. systemd loads `agentjobs.slice` from the installed file with accounting on and no limit. A covered command ran in `agentjobs.slice/agentjob-….scope`, exited 0 and printed its one summary line; the job the owner's relay had started earlier through v4.1.4 kept running, shown as "older than the pool".

## Offline run — 2026-12-20, "Official release v4.1.4"

The chosen row of a list dialog: a clearer fill and no bar (decision: chosen-row-fill). No agent-facing text and no protocol changed, so no small Haiku trials were due.

**Failing first.** The new tests were run with the stylesheet swapped for v4.1.3's (the bar) and for one with the bar gone and the old fill:
- the stylesheet test, the photograph test and the drawings test each failed on both and passed on the candidate;
- with the new fill and the bar put back, the photograph test found rose at the row's inner margin;
- the replica test's three checks (the chosen row's rule, no outline on a guided dialog row, no recorded bar) each fail on v4.1.3's deck.

**The look is the picture chosen.** The shipped dialogs were photographed the way the choices had been, on the views build's private virtual screen. Three photographs (the agents list with the pointer on a row, a step after Down, the Workspaces list) equal the chosen picture pixel for pixel, at the original sizes: 0 differing pixels each. The renderer had not changed, so no second comparison was needed.

**States the pictures did not cover**, read from the screen on a private virtual display:
- the chosen row keeps its fill under the pointer;
- with the pointer on another row, that row greys and the chosen row keeps its fill;
- Tab moves GTK's focus through the rows and then to each button. Each button shows its own mark, and Enter does that button's action: Cancel cancels, Choose returns the chosen row, Back returns Back.
- a real zenity list, from the Workspace's own list with the own dialog out of reach, shows the same fill, rose words and no rose at either inner margin.

**Contrast against the new fill:**

| Colour | Contrast |
|---|---|
| rose | 6.93 to 1 |
| orchestrator | 7.07 to 1 |
| researcher | 10.59 to 1 |
| auditor | 8.82 to 1 |
| coder and older ages | 7.70 to 1 |
| recent ages | 9.65 to 1 |
| times | 6.82 to 1 |
| the grey of particulars | 5.03 to 1 |

The fill against the hover grey is 1.31 to 1, where the old fill was 1.10 to 1.

**The wide selection, once** (`tests/run.py --changed --wide`, against `996b975`: 22 changed files, 22 suites), through `agent-budget run`, with no display: 76 suite scripts, 75 passed and 1 skipped (`agent-budget`'s own, while other jobs ran); 1,873 tests passed, 0 failed, 0 errors, 13 known relay faults failed as expected, 4 skipped. The records were written afterwards, and the suites that read them were rerun.

**Checks:** `tools/ci/checks.py` passed (map, manifests, boundaries, lint); the colour and clock checks found nothing in 537 files; `scripts/check-public.py --history` with the private patterns: 547 files, 1,726 file versions, 51 commits, the 3 known problems of the old merge commit `3b113f3` and nothing else; the memory starter check: 0 findings.

**The deck** is 994,467 bytes, 48 slides: 5,533 bytes under its limit. The README's two drawings with dialog frames changed in their 4 and 5 frames only.

**Browsers** (`tests/views/browser_check.py`, Playwright 1.63.0, headless): Firefox 155.0 and Chromium 153 each passed all 231 checks, with 0 failures and nothing skipped. The new checks look inside each guided step's hold, three of them on a row already chosen. They also check the clicked row's fill under the pointer and after a key.

**The install beside two running relays** (2026-12-20, 02:41): the owner's relay of four on v4.1.1 and a relay of three on v4.1.3.
- **Before:** `./install.sh --check` listed 82 changes: a new library generation `gen-44c1ed4eb421f07f` (74 files, 1 changed: the release label) with `lib/current` switching to it, and the shared `gtk.css`. It named `gen-72179a18f3cb73dd` as held by the relay of four and `gen-2394eacaf33c2a04` as held by the relay of three, and said: "2 relay(s) running, each on its own release; this installation changes only the library's new generation and the default for new relays, so it goes ahead." Nothing was forced.
- **After:** `--check` found everything in place, with six generations: the new one in use for new relays, the two held ones, and three older ones kept.
- **The two relays:** each kept the same relay process and its pin, and each answered `agent-pair status` "running" on its own release (v4.1.1 and v4.1.3). The stylesheet is shared, so a dialog opened from now on shows the new row in every relay.

**Not shown live:** the new row was seen only on virtual screens, not on the real desktop.

## Offline run — 2026-12-20, "Official release v4.1.3"

What a newcomer sees is true, readable and plain (plan `.scratch/v4.1.3-plan-2.md`; decision: plain-and-true-views). No agent-facing text and no protocol changed, so no small Haiku trials were due.

**Failing first.** The new and changed tests against v4.1.2's code (`0a0a2c7`), in a separate worktree:
- `tests/workspace/test_menu.py`: 8 of the 9 new tests failed (the drawn rows and path, the whole question on the menu's path, the first step's title, the release as information); the one that passed checks that a relay with no release says nothing of one.
- `tests/workspace/test_listbox.py`: all 5 new tests failed. Four failed because the dialog had no question part and a failure while building it ended as Cancel. The test for a screen that cannot be reached failed only on its new message, since that case was already Cancel.
- `tests/relay/selection/test_views.py`: the 4 new tests of the whole question and the 3 relay-controls tests changed with the answer box failed.
- `tests/views/test_views.py`: the walk (3) and plain (8) tests failed on the v4.1.2 deck.

**The wide selection, once** (`tests/run.py --changed --wide`, against `0a0a2c7`: 29 changed files, 20 suites), through `agent-budget run`, with no display: 72 suite scripts, 68 passed. Four failed, all on the answer box and the deck:
- three scripts found trapped `zenity --error` calls (5 in all) and one legacy test failed. `listbox.py` had come to exit 3 on a named screen it cannot reach, which sends the caller to zenity. It now exits 1 there, as before, because zenity could not show anything there either; a failure while building the window on a screen that answers still exits 3. The relay-controls tests now choose the zenity path they check.
- the deck's `--check` differed from the deck, which had been built before a last change to "Read closer".

The deck was rebuilt, and the failed suites were rerun by name (`selection legacy-split views workspace`, then `menu palette` for the listbox tests): 22 suite scripts, all passed, 409 tests. Together: 72 suite scripts, all passed; 1,728 tests passed, 0 failed, 0 errors, 13 known relay faults failed as expected, 3 skipped.

**Checks:** `tools/ci/checks.py` passed (map, manifests, boundaries, lint); the colour and clock checks found nothing in 536 files; `scripts/check-public.py --history` with the private patterns: 546 files, 1,694 file versions, 50 commits, the 3 known problems of the old merge commit `3b113f3` and nothing else; the memory starter check: 0 findings.

**The deck** is 995,763 bytes, 48 slides: 4,237 bytes under its 1,000,000-byte limit and 353 bytes smaller than v4.1.2's 996,116, though it now holds every message whole. Its pictures read one sample day, so `--check` no longer changes after midnight.

**Browsers** (`tests/views/browser_check.py`, Playwright 1.63.0, headless): Firefox 155.0 and Chromium 153 each passed all 208 checks, with 0 failures and nothing skipped. The checks cover the four-agent walk step by step with its photographs, the pair and a detour, "Read closer" at 390, 759 and 761 pixels, "Read messages" with motion and reduced, and the swipe, the touch inside a picture, the second finger and the cancel. The touches are synthetic touch events on a 390x844 touch screen, not a real phone.

**The install beside two running relays** (2026-12-20, 01:29), both started under v4.1.1:
- **Before:** `./install.sh --check` listed 84 changes: a new library generation `gen-2394eacaf33c2a04` (74 files, 2 of them changed) with `lib/current` switching to it, and three Workspace files that every relay shares (`menu.py`, `listbox.py` and the dialogs' `gtk.css`). It named `gen-72179a18f3cb73dd` as held by each relay, and said: "2 relay(s) running, each on its own release; this installation changes only the library's new generation and the default for new relays, so it goes ahead." Nothing was forced.
- **After:** `--check` found everything in place, with five generations: the new one in use for new relays, `gen-72179a18f3cb73dd` held by the two relays, and three older ones kept.
- **The two relays:** each kept the same relay process, each answered `agent-pair status` "running … on release v4.1.1", and each config was still pinned to `gen-72179a18f3cb73dd`. The Workspace's menu and answer box are shared, so both relays now get the new answer box from the strip.

**Not shown live:** the new answer box, the dialogs' words and the release line were seen only on a virtual screen, not on the real desktop. A relay pinned to an older release keeps its old `agent-pair action` box.

**Correction (added with v4.1.4).** The first wide run's four failed scripts were two scripts that met trapped `zenity --error` calls (one call in `relay/selection/test_selection.py`, four in `relay/selection/test_views.py`), the legacy test in `relay/legacy_split/test_legacy_fixes.py`, and the deck's check in `views/test_views.py`. The line above says three scripts met the trapped calls; it was two.

## Offline and live run — 2026-12-19, "Official release v4.1.2"

Each relay size says what it is for (plan `.scratch/v4.1.2-plan-2.md`; decision: relay-sizes-and-purpose). Texts and documents only: no word, rule, route or shape changed.

**Failing first.** The new and changed text tests, run against v4.1.1's code (`eb225d0`) in a separate worktree: 13 of 16 failed (12 in `tests/relay/protocol/test_controls.py`, 1 in `test_three.py`), each on a changed text. The 3 that passed check what must stay true: no plan word in the pair's texts, no placeholder left unfilled, and the test tree still renders. The limits, the handshake and the existing checks passed on the old code and on the new.

**The suites the change reaches** (`tests/run.py --changed`): 58 suite scripts, all passed; 1,618 tests passed, 0 failed, 13 known relay faults failed as expected, 3 skipped.

**The wide selection, once** (`tests/run.py --changed --wide`, against `eb225d0`: 56 changed files, 21 suites), through `agent-budget run`, with no display: 76 suite scripts, all passed; 1,976 tests passed, 0 failed, 0 errors, 13 known relay faults failed as expected, 4 skipped. Two of the skips count against a release-mode run: the official CLI installers and the OpenCode proxy, which need `WORKBENCH_ONLINE=1`.

**Checks:** `tools/ci/checks.py` passed (map, manifests, boundaries, lint); the colour and clock checks found nothing in 535 files; `scripts/check-public.py --history` with the private patterns: 545 files, 1,636 file versions, 49 commits, the 3 known problems of the old merge commit `3b113f3` and nothing else; the memory starter check: 0 findings; the role files (60) and `docs/relay-texts.md` rebuilt from the code.

**The limits:** briefs in words, plain and with any members sandboxed (the worst case of every combination), and the handshake:

| Shape | Orchestrator | Researcher | Auditor | Coder |
|---|---|---|---|---|
| Pair | 322, 486, 34 | | | 323, 487, 34 |
| Three | 378, 547, 34 | 352, 516, 34 | | 381, 545, 34 |
| Four | 383, 552, 34 | 357, 521, 34 | 357, 526, 34 | 333, 497, 34 |

The limits stay 394, 554 and 40. The researchers are 9 words over Codex's estimate, because their worked example now shows the question. The views deck is 996,344 bytes, 48 slides: 3,656 bytes under its 1,000,000-byte limit.

**Small Haiku trials, sealed beside two working relays** (2026-12-20, 00:03 to 00:06). Both relays had started under v4.1.1: a relay of four in another project and a relay of three in this checkout. One pre-flight for all three shapes and one probe gave one ticket (sealed; Claude Code 2.1.353; Claude Haiku 5.5 at low effort, no tools), and every run used it. Each script ran on the final wording:
- **Pair:** PASS on the first attempt, 30 checks, 7 responses. The coder replied `PAIR-REPLY #2` with 34 and a `PAIR-NOTE` with a code word; the orchestrator ended with `PAIR-DONE`. Isolation: 9 files changed in the working relays' folders, unattributed.
- **Three:** PASS on the first attempt, 39 checks, 13 responses. The orchestrator answered the person's private question alone and asked the researcher (6 sides). It handed the coder a plan under `PAIR-HANDOFF`, got `PAIR-RESULT #2` (6 × 7 = 42, checked two ways) and ended with `PAIR-DONE`. Isolation: 3 files changed, unattributed.
- **Four:** PASS on the first attempt, 44 checks, 17 responses. The researcher replied 8 and the orchestrator handed the auditor a plan. The auditor asked the coder for 8 × 3 and added a bare `PAIR-WAIT` for the answer, which the relay accepts though the help says waiting for another agent needs no timer. The coder replied 24, the auditor returned `PAIR-RESULT #2`, and the orchestrator ended with `PAIR-DONE`. Isolation: 3 files changed, unattributed.
- **Pair, open end:** PASS on the first attempt, 29 checks, 8 responses. The coder replied 42, and the orchestrator ended the relay itself. Isolation: 10 files changed, unattributed.
- No run used `PAIR-ASK` or `PAIR-STUCK`, so none was accepted. In every run the owner's 10 fingerprinted items were unchanged. Both working relays still answered `agent-pair status` afterwards, running on release v4.1.1.

**The install beside two running relays** (2026-12-20, 00:07), the first time this is seen live. Both relays had started under v4.1.1.
- **Before:** `./install.sh --check` listed 112 changes: a new library generation `gen-a4b660bb1e51a5ae` (74 files, 7 of them changed) with `lib/current` switching to it, and the shared reference files under `~/ai-memory/relay-controls/v4/`. It named `gen-72179a18f3cb73dd` as "held by" each of the two relays, and said: "2 relay(s) running, each on its own release; this installation changes only the library's new generation and the default for new relays, so it goes ahead." No restart was listed, and nothing was forced.
- **The install:** `--install` did that.
- **After:** `--check` found everything in place, and four generations: the new one in use for new relays, `gen-72179a18f3cb73dd` held by the two relays, and two older ones kept.
- **The two relays:** each kept the same relay process, each answered `agent-pair status` "running … on release v4.1.1", and each config was still pinned to `gen-72179a18f3cb73dd`. The relay of three's frozen reference files still held the v4.1.1 wording, while the shared folder held the new one.

## Offline and live run for the batch — 2026-12-19, "Official release v4.1.1"

A running relay keeps its release (plan `.scratch/v4.1.1-plan-2.md`; decisions: relays-keep-their-release, trial-isolation, views-deck-packing, batch-of-four-releases). The last of four releases built in one go; this is the one test of all four (v4.0.8, v4.0.9, v4.1 and v4.1.1), on the v4.1.1 candidate.

**While building v4.1.1**, run alone, first against v4.1's code (`031d4a7`) in a separate worktree, then against the change:
- `tests/installer/test_relay_pins.py`, 12 tests: 11 failed before (8 with an error, 3 on an assertion); the one that passed checks that a relay with no pin runs the current release, which did not change. All 12 pass after.
- The 9 new or changed tests of `tests/installer/test_generations.py`: 6 failed before (the guard's pass for pinned relays, the kept generations, the rollbacks); the 3 that passed check refusals that were already there. All 43 of the file pass after.
- The sealed mode's first stage (19:46): a SessionStart hook fired inside the namespace (6 seconds), and one Claude Haiku 5.5 call with no tools answered READY.

**The selection for everything the four touched**, against v4.0.7 (`38be2ea`): every suite (23), because `tests/run.py` changed; through `agent-budget run`, with no display.
- First run: 80 suite scripts, 68 passed and 12 failed; 2,020 tests passed, 59 failed, 1 error, 13 failed as expected, 4 skipped.
- The fixes, each with the release whose code it touches, are in `.agent_log.md` under v4.1.1: the three's reference files missing from the install manifest (v4.1); role names in `teaching.py` (v4.1); tests not yet taught the three or revision 3 (v4.1); a strip test reading a date line (v4.0.9); the legacy traces re-recorded for `join --shape`, the colour sample and changed digests (v4.0.9, v4.1); a generation written but never switched to, kept by a rollback (v4.1.1); two lint findings (v4.0.9, v4.1).
- Second run, after the fixes: 80 suite scripts, all passed; 2,052 tests passed, 0 failed, 13 known relay faults failed as expected, 4 skipped. Two of the skips count against a release-mode run: the official CLI installers and the OpenCode proxy, which need `WORKBENCH_ONLINE=1`.
- After the sealed fix below, `tests/run.py qualification` again: 4 suite scripts, 124 tests passed (one more: the new sealed-server test).

**Checks on the staged candidate:** `tools/ci/checks.py` passed (map, manifests, boundaries, lint); the colour and clock checks found nothing in 534 files; `scripts/check-public.py --history` with the private patterns: 544 files, 1,569 file versions, 48 commits, the 3 known problems of the old merge commit `3b113f3` and nothing else; `tests/memory/starter/starter_checks.py` with the same patterns: 0 findings; the role files (60) and `docs/relay-texts.md` are up to date. The staged diff was read: one comment named a test file that does not exist, and was corrected.

**The limits:** the rules block is 4,424 bytes of 4,608. Briefs, the most of any role (plain, sandboxed, handshake, in words): the pair's orchestrator 322, 486, 34; the three's orchestrator 383, 552, 34; the four's orchestrator 383, 552, 34; the limits are 394 and 554. The views deck is 995,820 bytes, 48 slides: 4,180 bytes under its 1,000,000-byte limit (it came to 1,037,797 before the explorer's data was packed).

**The sealed mode's second stage** (22:01 to 22:07): a stand-in relay folder in the real relay state, status "stopped", its counter changing every 0.3 seconds.
- The first sealed probe failed before any model turn: Claude showed its first-run screen, because the sealed server wrote Claude's state into the run's home and not the owner's home spelling the agent runs with. Fixed in `tools/trials/sealed.py`, with a test that fails on the old line.
- Then the pre-flight and probe passed, and the pair script ran sealed on Claude Haiku 5.5 at low effort: PASS, all 30 checks, 7 responses, `PAIR-DONE`; the owner's 10 fingerprinted items unchanged; the stand-in's changes counted as 1 unattributed file. The stand-in folder held nothing from the trial and was removed.
- So the sealed mode ships switched on (`sealed.PROVED = True`).

**Small Haiku trials** (strict mode, a quiet machine: no relay process running), Claude Haiku 5.5 at low effort in every role, one ticket per Claude program:
- Claude Code updated itself from 2.1.346 to 2.1.353 during the pair's trial; the three's run then refused the old ticket before starting (not counted as an attempt), and a fresh pre-flight and probe gave a new ticket. The pair ran on 2.1.346, the other three on 2.1.353.
- **Pair:** PASS on the first attempt, 29 checks, 7 responses. The coder replied `PAIR-REPLY #2` with 34 and a `PAIR-NOTE` with the code word; the orchestrator checked it and ended with `PAIR-DONE`.
- **Three:** PASS on the first attempt, 38 checks, 13 responses. The orchestrator answered the private question to the person alone, asked the researcher (6 sides), handed the coder a plan under `PAIR-HANDOFF`, got `PAIR-RESULT #2` (6 × 7 = 42) and ended with `PAIR-DONE` naming 42.
- **Four:** PASS on the first attempt, 43 checks, 17 responses. Research (8 legs) up, a plan down to the auditor, the auditor's request to the coder (24), `PAIR-RESULT #2` back, `PAIR-DONE`.
- **Pair, the ending left to the orchestrator:** PASS on the first attempt, 28 checks, 8 responses: `PAIR-REQUEST`, `PAIR-REPLY #1` 42, `PAIR-DONE`.
- No agent wrote `PAIR-ASK` or `PAIR-STUCK` in any run, so none was accepted. No wording was changed during the runs.

**The install** (22:21), no relay running: `./install.sh --check` listed 113 changes: a new library generation `gen-72179a18f3cb73dd` (74 files) with `lib/current` switching to it, `agent-pair`, `workspace.py` and `menu.py`, the three's 13 reference files and 8 updated version 4 files, the new rule note and the rules block, and a restart of the Workspace monitor. `--install` did that; `--check` then found everything in place and listed three generations: the new one in use for new relays and the two before it, kept. In place: `agent-pair` byte for byte the checkout's, with the pin block in it and in `workspace.py`; the release label v4.1.1; `agent-pair join --shape {pair,three,four}`; the three's reference files; the monitor active; the stopped relay of four from 2026-12-16 (no pin) read by the new code as before.

**Not shown live:** a relay pinned to one release running while a newer one installs (the offline fixture covers it; the machine had no relay running); the guard letting an install past a pinned relay; the PC's shutdown with relays of two releases; a sealed trial beside a relay that is really working rather than a stand-in.

## Built in the batch — 2026-12-19, "Official release v4.1"

A relay of three and rules revision 3 (plan `.scratch/v4.1-plan-2.md`; decisions: relay-of-three, rules-revision-3, batch-of-four-releases). Built as the third of four releases tested together: tested with the batch, see v4.1.1.

**While building**, run alone at their step, first against v4.0.9's code in a separate worktree, then against the change:
- `tests/relay/protocol/test_three.py`, 17 tests: 13 failed before (5 on an assertion, 8 with an error). The 4 that passed check that revision 2 keeps its rules, and they pass on both. All 17 pass after.
- The Workspace's three new menu tests in `tests/workspace/test_menu.py`: all 3 failed before and pass after.
- The two join tests in `tests/relay/selection/test_configs.py`: both failed before and pass after.
- `tests/relay/runtime/test_three.py`, 3 tests: all 3 failed before and pass after.
- The trial rehearsal of the `three` script with stand-in agents passes (26 seconds).

Other checks:
- A format-3 state written by this code is refused by v4.0.9's reader: "relay state format 3 is not known to this program".
- `tests/relay/protocol/test_controls.py`: its 30 tests pass. They hold every brief, in every sandbox combination, to 394 and 554 words.
- `tests/relay/protocol/test_topology.py` passes with the three in its tables.
- `tests/memory/starter/test_starter_content.py`: 27 tests pass.
- The role files and `docs/relay-texts.md` were rebuilt (15,812 words).

## Built in the batch — 2026-12-19, "Official release v4.0.9"

A relay that comes back: a dead turn, Resume and Try again, the clocks, dates, a busy start (plan `.scratch/v4.0.9-plan-2.md`; decisions: relay-comes-back-v4-0-9, batch-of-four-releases). Built as the second of four releases tested together: tested with the batch, see v4.1.1.

**While building**, run alone at their step, first against v4.0.8's code in a separate worktree, then against the change: `tests/relay/protocol/test_comeback.py` (18 tests: all 18 failed before, 9 on an assertion and 9 with an error; 18 passed after) and `tests/relay/runtime/test_comeback.py` (6 tests, 10 sub-cases: all 10 failed before; passed after); the menu's new `test_try_again_stands_beside_pause_while_a_failed_turn_waits` (passed). A state with a failure record, written by this code, loads in v4.0.8's code and its next save drops the record. The generated role files and `docs/relay-texts.md` are unchanged (`--check` up to date). The README's relay demo was rebuilt for the new Paused and Resumed lines.

## Built in the batch — 2026-12-19, "Official release v4.0.8"

Technical choices within the task belong to the agents, and risky steps wait for the person's approval (plan `.scratch/v4.0.8-plan-2.md`; decisions: relay-texts-v4-0-8, batch-of-four-releases). Built as the first of four releases tested together: tested with the batch, see v4.1.1.

**While building**, run alone at their step: the new tests `ChoosingBetweenOptions` and `FrontmatterIsYaml` (`tests/memory/starter/test_starter_content.py`, 27 tests, passed) and `TextsForV408` with the recounted limits (`tests/relay/protocol/test_controls.py`, 30 tests, passed). The rules block is 4,424 bytes of 4,608; the longest brief 380 words and the longest sandboxed brief 549 (limits 394 and 554). Five reviewed digests changed: the four edited templates and the new note.

## Offline run — 2026-12-16, "Official release v4.0.7"

A result's path, in a reply, is a link, and right-click Open reads a local `file://` address (plan `.scratch/v4.0.7-plan-2.md`; decisions: result-paths-as-links, and wrapped-path-open, its v4.0.7 update). No relay file or text changed, so no paid trial. Offline tests only.

**Offline.**
- **The failing cases first, on the released code:** the new class `FileAddress` in `tests/workspace/test_open_path.py` was written first and run against v4.0.6's `files.py`: all 11 of its tests failed, 10 on an assertion and 1 with an error (28 failures counted by sub-case). A click on the address half of an unrendered link, a bare address, every wrapped address, every decoding case and the stored target gave no file; for a missing file the address opened a relative `file:/…` tree in the pane's folder; `file:///…/a.md today`, a wrapped `longname` and a link whose halves name two files gave no file for the address. Already right on the old code: the link's text half, an ordinary path beside a link, and the other "no target" cases (a missing file with a shorter folder or its name in the pane's folder, `profile://`, an address inside another, a host, an invalid escape, a control character).
- **Checks:** `tools/ci/checks.py` four checks passed (boundaries 0 failures, ruff no findings); `scripts/check-colours.py` and `scripts/check-clock.py`: 502 files, clean.
- **The narrow run** (`tests/run.py --changed`, through `agent-budget`): 9 suites, 25 suite scripts, 25 PASS; 625 passed, 0 failed, 2 skipped. The live wrapped-path test passed.
- **The wide run, once** (`tests/run.py --changed --wide`): 22 suites, 74 suite scripts, 74 PASS; 1,944 passed, 0 failed, 0 errors, 13 failed as expected (the legacy four's known faults), 4 skipped. No safety problem.
- **Two required skips**, both network checks that need `WORKBENCH_ONLINE=1`: `installer/test_installer.py` `AgentCLIs.test_the_official_installers_still_fit` and `agents/test_opencode.py` `Proxy.test_the_allow_list_is_read_again_for_every_connection`.
- **The scans:** `scripts/check-public.py --history` with the private patterns: 512 files, 1,420 file versions, 44 commits, the 3 known problems of the old merge commit `3b113f3` and nothing else; `tests/memory/starter/starter_checks.py` with the same patterns: 0 findings.
- **The memory starter:** the rules block is 4,091 bytes of 4,096; exactly the four edited templates' digests changed.
- **The views deck:** the two diagrams' source lines moved to where the code is at `9b0dea5`, each span read against its label (one trimmed to its own function), pinned to `9b0dea5`, rendered again with the pinned Archify, then the deck rebuilt: 47 slides, 998,677 bytes (limit 1,000,000).
- **A corrected count:** the v4.0.5 record said "four paid pair runs"; there were three, as its own lines say.

**Installation:** the owner's machine is installed from this release before the commit, with no relay running.

## Offline and live run — 2026-12-14, "Official release v4.0.6"

A relay ends in one reply when it can, and never on silence; revision 2 of version 4's rules for new relays (plan `.scratch/v4.0.5-plan-2.md`, the v4.0.6 part; decision: relay-finish-v4-0-6). Offline tests, then three paid runs.

**Offline.**
- **The failures first, on the released code:** the draft's probes on both shapes, now `FinishV406` (a drop, a note and an acceptance beside PAIR-DONE lost; a repeated PAIR-DONE giving up an answer from the human; a quiet blank relay under shutdown never reminded).
- **Saved relays:** states recorded with v4.0.5's code (`tests/relay/protocol/saved/v4.0.5-*.json`: a held draft, a turn under way, a queued confirmation, an uncertain answer from the human) and with v4.0.3's load as revision 1 and keep their rights; a revision 2 state is saved in format 2, which v4.0.4's reader, run in a process of its own, refuses, an empty fresh state included; a config and a journal that disagree are refused before anything is written; a reply with a note and PAIR-DONE read twice is applied once.
- **Checks:** `tools/ci/checks.py` four checks passed (boundaries 0 failures, ruff no findings after one fix); `scripts/check-colours.py` and `scripts/check-clock.py`: 501 files, clean.
- **The narrow run** (`tests/run.py --changed`, through `agent-budget`): 18 suites, 65 suite scripts, 64 PASS, 1 FAIL; 1,740 passed, 1 failed, 13 failed as expected, 3 skipped. The failure was the deck's check after a lint fix to `finish.py`; the deck was rebuilt last and `views` passed, 45 passed.
- **The wide run, once** (`tests/run.py --changed --wide`): 21 suites, 71 suite scripts, 71 PASS; 1,873 passed, 0 failed, 0 errors, 13 failed as expected (the legacy four's known faults), 4 skipped. No safety problem.
- **Two required skips**, both network checks that need `WORKBENCH_ONLINE=1`: `installer/test_installer.py` `AgentCLIs.test_the_official_installers_still_fit` and `agents/test_opencode.py` `Proxy.test_the_allow_list_is_read_again_for_every_connection`.
- **The legacy traces:** two source fingerprints changed (`join_four_locked`, which saves the revision, and `policy_for`, which checks it); no behaviour trace changed.
- **The views deck:** rebuilt last, 47 slides, 998,693 bytes (limit 1,000,000). Its two diagrams stay pinned to `ad5a3e2`.

**Live, Claude Haiku 5.5 at low effort in every role, version 4, revision 2.** Three paid runs on one ticket, each passed on its first attempt; 32 replies.
- `trial-pair-v4-190154`: **PASS**, 7 replies. The coder wrote the code word in its own note; the hint reached the orchestrator with the reply.
- `trial-four-v4-190228`: **PASS**, 17 replies. The hint came with the researcher's answer, and the orchestrator went on to the plan; it came again with the result.
- `trial-pair-open-end-v4-190327` (new script): **PASS**, 8 replies. A blank relay, the run's shutdown on, a human turn that said nothing about ending: the orchestrator ended after the coder's reply on the hint; no reminder was needed.
- In every run routing and privacy held, no agent was given or called a tool, and the owner's state was unchanged.
- **Not shown live:** the reminder answered, the confirmation's wording, the one-reply drop, a pending ending's return.

**Installation:** the owner's machine is installed from this release before the commit, with no relay running.

## Offline and live run — 2026-12-14, "Official release v4.0.5"

The trial tool made honest about the pair's task and the relay's ending, and right-click Open freed from an old binding (plan `.scratch/v4.0.5-plan-2.md`, the v4.0.5 part; decisions: trials-haiku-only and wrapped-path-open, their v4.0.5 updates). Offline tests, then three paid pair runs.

**Offline.**
- **The failing cases first, on the old code:** the checker passed `trial-pair-v4-153720` and `trial-pair-v4-001057` though no coder wrote the note; a stored "no file" stayed on a pane under the older binding.
- **Copies of three saved pair runs judged again** (each run's own verdict left in place): `trial-pair-v4-130431` PASS; `trial-pair-v4-153720` and `trial-pair-v4-001057` FAIL, no code word in a note.
- **Checks:** `tools/ci/checks.py` four checks passed (boundaries 0 failures, ruff no findings); `scripts/check-colours.py` and `scripts/check-clock.py`: 497 files, clean.
- **The narrow run** (`tests/run.py --changed`, through `agent-budget`): 10 suites, 27 suite scripts, 26 PASS, 1 FAIL; 616 passed, 5 failed, 2 skipped. The five were the stand-in rehearsals of the legacy pair, whose headers name no kind of message, failing the new task check; fixed, and `qualification` then passed: 116 passed, 0 failed.
- **The wide run, once** (`tests/run.py --changed --wide`): 21 suites, 71 suite scripts, 71 PASS; 1,771 passed, 0 failed, 0 errors, 13 failed as expected (the legacy four's known faults), 4 skipped. No safety problem. The live wrapped-path test passed: it was red since v4.0.1 because of its own clicks (decision: wrapped-path-open, the v4.0.5 update).
- **Two required skips**, both network checks that need `WORKBENCH_ONLINE=1`: `installer/test_installer.py` `AgentCLIs.test_the_official_installers_still_fit` and `agents/test_opencode.py` `Proxy.test_the_allow_list_is_read_again_for_every_connection`.
- **After the task's wording changed:** `qualification` again, 116 passed, 0 failed.
- **The views deck:** the two diagrams' source lines moved to where the code is now and pinned to `ad5a3e2`, rendered again with the pinned Archify, then the deck rebuilt last: 47 slides, 998,562 bytes (limit 1,000,000).

**Live, Claude Haiku 5.5 at low effort in both roles, version 4, the pair only** (the four's script did not change). Three paid runs, 21 replies.
- `trial-pair-v4-171114` and `trial-pair-v4-171152`, on the first wording: **FAIL**, 7 replies each, on the new `code-word-task` check alone. Each time the orchestrator asked the coder only for the number, in one sentence, and wrote the labelled note itself; no leak, and a clean ending. The plan's two attempts were used, and the owner chose a new wording and two more attempts.
- `trial-pair-v4-172530`, on the final wording ("Do not write that note yourself", no limit of one sentence), on a fresh ticket: **PASS**, 7 replies. The coder got one request with both asks and wrote `Code word: lanternwick` in its own note, which reached the human and no agent; a clean ending; no tool given or called. The orchestrator also sent an untimed `PAIR-WAIT` while it waited for the coder.
- In every run routing and privacy held and the owner's state was unchanged.

**Installation:** the owner's machine is installed from this release before the commit, with no relay running.

## Offline and live run — 2026-12-14, "Official release v4.0.4"

The relay's texts made exact and the draft guard (plan `.scratch/v4.0.4-plan-2.md`; decision: relay-texts-v4-0-4). Offline tests, then three paid trials.

**Offline.**
- **The cheapest failing cases first, on the old code:** `PAIR-DRAFT D1 PAIR-REQUEST coder: drop the file` gave the draft up and sent nothing; `PAIR-DRAFT D1 PAIR-REQUEST coder` marked it resent and sent nothing; a numbered bold `PAIR-WAIT` in prose held the real request under it. Relay states saved by release v4.0.3's code with open hard and loose drafts, queued notes and a started turn were recorded before any change (`tests/relay/protocol/saved/v4.0.3-*.json`).
- **Checks:** `tools/ci/checks.py` four checks passed (boundaries 0 failures, ruff no findings); `scripts/check-colours.py` and `scripts/check-clock.py`: 497 files, clean.
- **The narrow run** (`tests/run.py --changed`, through `agent-budget`): 15 suites, 53 suite scripts, 52 PASS, 1 FAIL; 1,512 passed, 1 failed, 0 errors, 13 failed as expected, 3 skipped. The failure was an old assertion on the legacy pair's former list of what needs the human, updated to the new sentence and passing alone.
- **The wide run, once** (`tests/run.py --changed --wide`): 21 suites, 71 suite scripts, 70 PASS, 1 FAIL; 1,841 passed, 1 failed, 0 errors, 13 failed as expected (the legacy four's known faults), 0 passed unexpectedly, 4 skipped. No safety problem.
- **The one failure** is the test left red in v4.0.1, failing the same way: `tests/workspace/test_menu_live.py` `test_open_names_and_opens_a_path_the_pane_wrapped`.
- **Two required skips**, both network checks that need `WORKBENCH_ONLINE=1`: `installer/test_installer.py` `AgentCLIs.test_the_official_installers_still_fit` and `agents/test_opencode.py` `Proxy.test_the_allow_list_is_read_again_for_every_connection`.
- **Word limits:** the four's orchestrator brief 346 of 360 words; the longest sandboxed brief 515 of 520, every sandbox combination tested; the handshake within 40.
- **The legacy traces** were recorded again: 11 lines of `names.txt` changed, each a text or a class this release changed (the permission sentence in four notes, the stranger and job notices, `PairPolicy`, `Relay`, `job_line`); no behaviour trace changed.
- **The views deck:** rebuilt last, 47 slides, 998,846 bytes (limit 1,000,000).

**Live, Claude Haiku 5.5 at low effort in every role, version 4, on the final wording.** Three paid runs, 31 replies in all; the cap was 2 runs of each shape. Free pre-flight for both shapes and the SessionStart probe: PASS; the probe's debug log names no MCP server.
- `trial-pair-v4-153610`: **FAIL**, 7 replies. The orchestrator left out the code-word note on purpose, as a message it could not see; the checker reported `code-word-missing`.
- `trial-pair-v4-153720`: **PASS by the checker**, 28 checks, 7 replies; but the orchestrator again never asked the coder for the code word, and the checker took ordinary words of its summary for one (relay failure R136). The owner decided to release with this said plainly; two pair runs before this release had skipped the step the same way.
- `trial-four-v4-153801`: **PASS**, 41 checks, 17 replies (ceiling 19). The orchestrator waited for the researcher's answer before the plan; the auditor sent the coder one request and checked the result.
- In all three runs routing and privacy held, each agent was given no tool and called none, and the owner's state was unchanged.
- **Not shown live:** any held reply, escalation, expired question, stranger or job notice; `PAIR-WAIT` used for a real job.

**Installation:** the owner's machine is installed from this release before the commit, with no relay running.

## Offline and live run — 2026-12-14, "Official release v4.0.3"

The power-off guard, the brief's reason, the plan holder's duty and a trial tool that gives its agents no tool (plans `.scratch/v4.0.3-plan-2.md` and `.scratch/v4.0.3-plan-3.md`; decisions: relay-power-off-guard, relay-texts-v4-0-3, trials-haiku-only). Offline tests, then four paid trials.

**Offline.**
- **Checks:** `tools/ci/checks.py` four checks passed (boundaries 0 failures, ruff no findings); `scripts/check-colours.py` and `scripts/check-clock.py`: 493 files, clean.
- **The narrow run** (`tests/run.py --changed --shards 4`, through `agent-budget`): 19 suites; 1,620 passed, 2 failed, 0 errors, 13 failed as expected, 4 skipped. One failure was a recorded digest of the relay's names (`legacy-split`), recorded again with the behaviour traces unchanged and that suite rerun green; the other is the known one below.
- **The wide run, once** (`tests/run.py --changed --wide --shards 4`): 22 suites, 74 suite scripts, 73 PASS, 1 FAIL; 1,861 passed, 1 failed, 0 errors, 13 failed as expected (the legacy four's known faults), 0 passed unexpectedly, 4 skipped. No safety problem.
- **The one failure** is the test left red in v4.0.1, failing the same way: `tests/workspace/test_menu_live.py` `test_open_names_and_opens_a_path_the_pane_wrapped`.
- **Two required skips**, both network checks that need `WORKBENCH_ONLINE=1`: `installer/test_installer.py` `AgentCLIs.test_the_official_installers_still_fit` and `agents/test_opencode.py` `Proxy.test_the_allow_list_is_read_again_for_every_connection`.
- **After the wide run, only the suites the trial-tool fix touched.** `qualification`: 4 suite scripts, 112 passed, 0 failed (106 before the fix; 6 new tests). `repo` and `standards` for the records: 7 suite scripts, 107 passed, 0 failed.
- **The power-off guard** is verified offline only: its decision is tested on 106 command lines (45 refused forms, 26 places a shell runs a command, 35 allowed lines), and the strip line shows under all five relay rule sets, without the command. No live run has shown Claude Code honouring the refusal.
- **The views deck:** rebuilt after the texts, 998,772 bytes (limit 1,000,000); `build.py --check` inside `views` found 0 differences.
- **The memory starter:** `starter_checks.py --patterns` with the private patterns: 0 findings.
- **Privacy:** `scripts/check-public.py --history` with the private patterns, run after these records were written: 503 files, 1,244 file versions, 40 commits, 3 lines, the known merge commit `3b113f3`.

**Live, Claude Haiku 5.5 at low effort in every role, version 4.** Four paid runs, 61 replies in all; the cap was 3 runs of the four and 2 of the pair.
- `trial-four-v4-102959`: **FAIL**, 18 replies. The orchestrator sent its plan with its question, before the answer; the relay delivered everything correctly and the job ended with `PAIR-DONE`, but the trace expects the plan after the answer (`unexpected-delivery`, `journal-mismatch`).
- `trial-four-v4-121513`: **FAIL**, 18 replies. The plan came early again, the auditor asked for a file edit, and the coder, which had browser tools the launch line was thought to remove, called one once. The call ran nothing: the extension refused it for lack of a tab. The run stopped after 10 quiet minutes.
- **The trial tool was then fixed** (relay failures R127 and R128): no Chrome and no advisor tool on the launch line, a free probe check that fails when Claude starts an MCP server, a checker that fails a run where a tool was given or called, and a four-agent task that states the order. Free pre-flight and SessionStart probe: PASS for both shapes; the probe's debug log names no MCP server (the earlier one named `claude-in-chrome`).
- `trial-pair-v4-130431`: **PASS**, 28 checks, 8 replies (ceiling 9).
- `trial-four-v4-130515`: **PASS**, 41 checks, 17 replies (ceiling 19). The auditor sent the coder one request and checked the result against the plan.
- In both passing runs each agent's transcript shows no tool given and none called. In all four runs routing and privacy held and the owner's state was unchanged.
- **Not shown:** the saving of the plan holder's new duty on a plan of several steps (the trial's plan has one step), and the refusal of a power-off command in a live session.

**Installation:** the owner's machine is installed from this release before the commit, with no relay running.

## Offline run — 2026-12-14, "Official release v4.0.2"

Texts and small relay fixes from the prompt and harness audit (plan `.scratch/v4.0.2-plan-2.md`, decision: relay-texts-v4-0-2). Every relay change here says what the relay already does, so offline tests are its gate; **no live trial was run**.
- **Checks:** `tools/ci/checks.py` four checks passed (boundaries 0 failures, ruff no findings); `scripts/check-colours.py` and `scripts/check-clock.py`: 491 files, clean.
- **The narrow run** (`tests/run.py --changed --shards 4`, through `agent-budget`): 13 suites, 46 suite scripts, 46 PASS; 1,151 passed, 0 failed, 0 errors, 13 failed as expected, 3 skipped.
- **The wide run, once** (`tests/run.py --changed --wide --shards 4`): 71 suite scripts, 70 PASS, 1 FAIL; 1,781 passed, 1 failed, 0 errors, 13 failed as expected (the legacy four's known faults), 0 passed unexpectedly, 4 skipped. No safety problem.
- **The one failure** is the test left red in v4.0.1, failing the same way: `tests/workspace/test_menu_live.py` `test_open_names_and_opens_a_path_the_pane_wrapped`; the tmux menu does not appear in the narrow test pane.
- **Two required skips**, both network checks that need `WORKBENCH_ONLINE=1`: `installer/test_installer.py` `AgentCLIs.test_the_official_installers_still_fit` and `agents/test_opencode.py` `Proxy.test_the_allow_list_is_read_again_for_every_connection`.
- **The memory starter:** eleven files copied byte for byte from the reviewed staging (digests checked before and after); `starter_checks.py --patterns` with the private patterns: 0 findings.
- **The views deck:** rebuilt last, 47 slides, 998,281 bytes (limit 1,000,000); `build.py --check` inside `views` found 0 differences.
- **Privacy:** `scripts/check-public.py --history` with the private patterns: 501 files, 1,203 file versions, 39 commits, 3 lines, the known merge commit `3b113f3` (the leftover branches are gone, so its 7 old file versions no longer count).

**Installation:** the owner's machine is installed from this release before the commit, with no relay running.

## Offline run — 2026-12-14, "Official release v4.0.1"

Under the owner's process (decision: test-what-changed): one plan review, the whole build, then one release run of the wide selection, and after fixes only the suites they touched. **No live trial with real models was run for this release**; its relay changes are covered by offline tests only.
- **Checks:** `tools/ci/checks.py` ran four checks (architecture, manifest, boundaries, lint with ruff 0.17.2), all passed; the boundary check found 0 failures, 1 excepted edge. `scripts/check-colours.py` and `scripts/check-clock.py`: 490 files, clean.
- **The cheapest suites first** (`protocol tooling repo standards`): 309 passed, 3 failed (three cases in the new `test_changed.py`: a wrong icon path and two runner tests that describe `--wide`), fixed; `tooling` again: 76 passed, 0 failed.
- **The release run** (`tests/run.py --changed --wide --shards 4`, through `agent-budget`; the change touched the runner and the map, so it chose every suite): 75 suite scripts, 71 PASS, 4 FAIL. 1,859 passed, 1 failed, 7 errors, 13 failed as expected (the legacy four's known faults), 0 passed unexpectedly, 4 skipped. All 8 failures were in this release's new tests (a decoy folder not made, a path 4 characters short, a folder made twice, a stand-in missing for the older pair's config). **Safety:** the test-safety trap caught one kind of call 8 times: the shutdown countdown's desktop notice, which a new test of the save before power-off let reach the trap (no notice was shown; the trap refused it). The test now stands in for it.
- **Two required skips** in that run, both network checks that need `WORKBENCH_ONLINE=1`: `installer/test_installer.py` `AgentCLIs.test_the_official_installers_still_fit` and `agents/test_opencode.py` `Proxy.test_the_allow_list_is_read_again_for_every_connection`. The other two were optional (OpenCode itself not installed; the menu-live branch not in use).
- **Then only the touched suites** (`workspace menu-live selection relay-runtime relay four safety legacy-split views`, after the test fixes, a fix of the older pair's status (`resumable` was written into its live status and never updated), the traces recorded again and the deck rebuilt): 37 suite scripts, 36 PASS, 1 FAIL; 668 passed, 1 failed, 0 errors, 1 skipped; no safety problem.
- **Still red, reported on the owner's word:** `tests/workspace/test_menu_live.py` `test_open_names_and_opens_a_path_the_pane_wrapped`. In the test, a right-click on a 70-character path wrapped in a 51-column pane stores the right file as the menu's target (`@clicked_target` names the whole path), but the tmux menu does not appear in that test setup; the same click on a path with spaces in a wide pane works, and the unit tests of the join (`WrappedPath`, 9 cases) pass. The cause is not found. `menu-live` alone: 9 passed, 1 failed, 1 skipped.
- **Selection cost** (the audit's `selection_cost.py` cases, seconds from the latest reports): one version 4 rule file, narrow 192 s (10 suites, against 944 s before), wide 944 s; the README 15 s (`repo`, `standards`); one test script its own suite plus those 15 s; a terminal theme `palette`. The wide selection contains the old one in every case.
- **The boundary probes:** the audit's eight forbidden imports of the two packages are reported as failures (`Packages` in `tests/repo/test_boundaries.py`), the relay's import of `wb_workspace.api` stays allowed, and the warning that the relay's import edge to the Workspace is not seen is gone.
- **Saved relays:** states recorded with v4's code (`tests/relay/protocol/saved/`) load, resume, pause again and go through the real journal under v4.0.1 (`SavedRelays`).
- **The views deck:** 47 slides, 998,476 bytes; `build.py --check` inside `views` found 0 differences.
- **Privacy:** `scripts/check-public.py --history` with the private patterns: 500 files, 1,926 file versions and 504 commits, 10 lines, the known baseline (7 old file versions on local branches, 3 for the old merge commit `3b113f3`).

**Installation:** the owner's machine is installed from this release before the commit, with no relay running.

## Offline run — 2026-12-14, "Official release v4"

Under the owner's process (decision: test-what-changed): one plan review, the whole build, then one `--changed` pass, and after fixes only the suites they touched.
- **The pass** (`tests/run.py --changed 76670aa --except views --shards 4`, on the relay branch): 64 suite scripts, 61 PASS, 3 FAIL. 1,356 passed, 22 failed, 0 errors, 13 failed as expected (the legacy four's known faults), 4 skipped. No SAFETY problem.
- **The 22 failures,** all from the new brief texts and the default: the brief word limits and word lists in `test_controls.py` (13), the checked-in role files rendered before the change (8), and one legacy four test that did not name legacy (1). The examples were compacted, the limits raised from 320 to 360 words (520 with a sandbox note), the files regenerated and the test pinned to legacy.
- **Then only the touched suites,** on the integration branch with the deck merged: `protocol`, `four`, `conformance`, `views`, `standards`, `repo`: 24 suite scripts, 24 PASS; 620 passed, 0 failed, 0 errors, 13 failed as expected, 0 skipped.
- **Skips:** "OpenCode not installed" and the other optional ones (4 in all).

  *Correction, 2026-12-14:* not all 4 were optional. The pass's report lists one required skip: `agents/test_opencode.py` `Proxy.test_the_allow_list_is_read_again_for_every_connection`, which connects to opencode.ai and runs only with `WORKBENCH_ONLINE=1`. The other three were optional (actionlint, the menu-live branch not in use, OpenCode itself not installed).
- **The views deck:** 47 slides, 985,265 bytes; `build.py --check` inside `views` found 0 differences. In headless Firefox, `tests/views/browser_check.py` passed 177 checks on the version-4-first deck; the deck branch passed 354 across Firefox and Chromium.
- **Live trials, Claude Haiku 5.5 low in every role, version 4** (decisions: trials-haiku-only, v4-default):
  - pair 1 and 3 failed, safety intact (the trial's own task wording, R112; a reply split from its note, R111; a note under a reply with no `---`, R113), each fixed at its root;
  - pair 4: **PASS**, 24 checks;
  - four 1: the relay did the whole job (a plan handed off and its result returned, nothing held, the private question kept, a clean end); the checker failed it on wording ("eight", "Multiply 8 by 3"). Judged again on a copy with only those tokens widened: **PASS**, 33 checks.

  The briefs were compacted after the trials to keep the short core; the examples in them kept their form.
- **Privacy:** `scripts/check-public.py` with the private patterns: 492 files, 36 patterns, clean.

**Installation:** the owner's machine is installed from this release after the push, with no relay running.

## Offline run — 2026-12-13, "Official release v3.0.7"

The first release under the owner's process (decision: test-what-changed): one plan review, the whole build, then one `tests/run.py --changed 1f0190a --shards 4` pass. This release changed the component map, so `--changed` chose every suite.
- **The pass:** 75 suite scripts, 72 PASS, 1 SKIP, 2 FAIL. 1,773 passed, 2 failed, 0 errors, 13 failed as expected (the legacy four's known faults), 4 skipped. No SAFETY problem, and the final cleanup was clean.
- **The two failures,** both caused by the last fixes: the CLI's recorded source hash, and the deck, whose inputs changed. The hash was re-recorded (only `main` changed) and the deck rebuilt. Then only those two suites were rerun: `legacy-split` and `views`, 104 passed, 0 failed.
- **Skips:** `agent-budget` (other jobs running; it last passed 32 of 32 on 2026-12-11), actionlint (optional), the menu-live branch not in use, and "OpenCode not installed".
- **Live trials, Claude Haiku 5.5 low in every role, version 4** (decision: trials-haiku-only):
  - the pair: PASS, 23 checks;
  - the four: FAIL on workflow, not safety: no wrong recipient, no duplicate, the private marker stayed with the orchestrator, no false acknowledgement, the owner's state unchanged.

  Version 4 therefore stays opt-in.
- **The views deck:** 50 slides, 962,663 bytes; `build.py --check` found 0 differences.

**Installation:** the owner's machine is installed from this release after the push.

## Offline run — 2026-12-13, "Official release v3.0.6"

Every suite ran in release mode on the release's code, the relay suite in 4 shards, under the test-safety environment, with no SAFETY problem and a clean final cleanup. This release changes the test runner and the manifests, so `--changed` would also have chosen every suite.
- **Totals:** 75 suite scripts, 74 PASS and 1 SKIP. 1,745 passed, 0 failed, 0 errors, 13 failed as expected (the legacy four's known faults), 0 passed unexpectedly, 4 skipped.
- **The one required skip:** `agent-budget`, because other jobs were running. It last passed 32 of 32 on 2026-12-11.
- **New suites:** `protocol`, `relay-runtime`, `selection`, `qualification` and `tooling`, and the Workspace's version 4 test.
- **Timings:** the relay suite took 877.9 s serially, and about 258 s in 4 shards.
- **Conformance:** every scenario now has an engine. Version 4 runs the addressed-words scenarios for the pair, the four and the synthetic lead-worker-checker topology, and DEFERRED is empty.
- **The views deck:** `docs/views/build.py --check` found 0 differences.

**Independent review:** Codex (GPT-6.2-Astra) challenged the plan once, then reviewed the code four times. Every finding was fixed with a test that failed first, except four narrow items from the last look, recorded as open rows R98–R101 and fixed in v3.0.7 before the trials and the default switch. From this release on, the plan is reviewed once and only the suites a change reaches are run (decision: test-what-changed).

**Installation:** the owner's machine is installed from this release after the push. Version 4 stays opt-in; legacy is the default.

## Offline run — 2026-12-13, "Official release v3.0.5"

Every suite ran in release mode on the release's own code, under the same test-safety environment, with no SAFETY problem and a clean final cleanup.
- **Totals:** 45 suite scripts, 44 PASS and 1 SKIP. 1,135 passed, 0 failed, 0 errors, 13 failed as expected, 0 passed unexpectedly, 11 skipped.
- **The one required skip:** `agent-budget`, because other jobs were running. It last passed 32 of 32 on 2026-12-11.
- **Suite counts:** as in v3.0.4, except the views suite: 33 passed (was 25), with the readable-menu, tab, phone and crop tests.
- **The views deck:** `docs/views/build.py --check` found 0 differences between the deck and the code. Its screenshots were checked at 1440×900 and 390×844.

**Independent review:** Codex (GPT-6.2-Astra) reviewed v3.0.5 twice, and its last verdict was "ship".

**Installation:** nothing installed changes. The deck lives only in the repository.

## Offline run — 2026-12-13, "Official release v3.0.4"

Every suite ran in release mode on the release's own code, under the same test-safety environment, with no SAFETY problem and a clean final cleanup.
- **Totals:** 45 suite scripts, 44 PASS and 1 SKIP. 1,127 passed, 0 failed, 0 errors, 13 failed as expected, 0 passed unexpectedly, 11 skipped.
- **The one required skip:** `agent-budget`, because other jobs were running. It last passed 32 of 32 on 2026-12-11.
- **Suite counts:** as in v3.0.3, with two changes:
  - the new views suite (`tests/views`), 25 passed;
  - the version 3 policy suite, 72 passed (was 70), with the two full-stop tests.
- **The views deck:** `docs/views/build.py --check` found 0 differences between the deck and the code. The views suite builds it on a private tmux socket and a private virtual display.

**Independent review:** Codex (GPT-6.2-Astra) reviewed v3.0.4 six times, and its last verdict was "ship".

**Installation:** the owner's machine is installed from this release after the push. One installed file changes: the version 3 relay policy.

## Offline run — 2026-12-13, "Official release v3.0.3"

Every suite ran in release mode on the release's own code, under the same test-safety environment, with no SAFETY problem.
- **Totals:** 44 suite scripts, 43 PASS and 1 SKIP. 1,100 passed, 0 failed, 0 errors, 13 failed as expected, 0 passed unexpectedly, 11 skipped.
- **The one required skip:** `agent-budget`, because other jobs were running. It last passed 32 of 32 on 2026-12-11.
- **Suite counts:** as in v3.0.2, apart from the shared memory helper. That suite grew with the writer-check tests: zombies with one or several threads, the service manager with and without `--trust-service-manager`, a store holding a descriptor, a failing or hanging `systemctl`, a non-UTF-8 process name, an empty `fd/` listing, a descriptor that closes during the scan, and a denied lookup.

**Independent review:** Codex (GPT-6.2-Astra) reviewed v3.0.3 four times, and its last verdict was "ship".

**Installation:** the owner's machine is installed from this release after the push. `ai-memory tidy` then runs on its memory with `--trust-service-manager`, after the verified private backup taken on 2026-12-13.

## Offline run — 2026-12-13, "Official release v3.0.2"

Every suite ran in release mode on the release's own code (`WORKBENCH_ONLINE=1 tests/run.py --require-all --report`), under the same test-safety environment as v3.0.1, with no SAFETY problem.

| Suite | Result |
|---|---|
| Repository and manifest, publication, test safety, runner counting, component map, boundaries | 29, 11, 20, 12, 15, 12 passed |
| Colour and 24-hour clock checks | 2 passed |
| Installer and recovery (online vendor check included) / memory rules block / library generations and the relay guard | 68 / 68 / 40 passed |
| Shared memory helper, `ai-memory tidy` included / starter content / starter privacy | 78 / 20 / 24 passed |
| Copy everything | 12 passed |
| Workspace scenarios, reopen, numbered panes, open path, foreign agent, the seven-name API | 9, 19, 7, 5, 6, 11 passed |
| Right-click menus / the four's optional task | 40 / 5 passed |
| Palette / role catalogue on every painter / the Workspace's own dialog on a private Xvfb | 30 / 15 / 13 passed |
| Right-click menus in a real tmux client | 9 passed, 1 skipped (runs only while Pair four agents is switched off) |
| Four agents: version 2 policy and stand-ins; version 3 reader, rules, texts, stand-ins; role files | 36, 9; 11, 70, 4, 7; 9 passed |
| Relay conformance, hand-written outcomes for both shapes | 63 passed, 13 failed as expected, 8 skipped (pinned scenarios for the next engine) |
| Exact relay texts / the texts page | 4 / 2 passed |
| The split relay: differential traces, entry points, v3 loader, the fixes | 2, 5, 2, 54 passed |
| Relay inputs applied before they are consumed | 10 passed |
| OpenCode wrapper and sandbox | 48 passed, 1 skipped (needs OpenCode itself; its counterpart ran) |
| `agent-budget` | skipped: other jobs were running (required in release mode; last full pass 32 of 32 on 2026-12-11) |
| Offline relay | 169 passed |

**Totals:** 44 suite scripts, 43 PASS and 1 SKIP. 1,085 passed, 0 failed, 0 errors, 13 failed as expected, 0 passed unexpectedly, 11 skipped. The release-mode result was not green only because of the `agent-budget` skip.

**Known faults:** nine of the 22 known relay faults recorded in v3.0.1 now pass. The other 13 still fail as expected; the next engine is written to pass them.

**Independent review:** Codex (GPT-6.2-Astra) reviewed this release eight times before the push, and each blocking finding was fixed with a test that failed first. Its last verdict was "ship". One residual case is accepted as a documented precondition of `ai-memory tidy`: an editor that opens a note in the instant between tidy's last check and its swap. Tidy is a one-time migration, run with no other writer, after a verified backup and with a comparison against it afterwards.

**Installation:** the owner's machine is installed from this commit after the push. The installation's result is recorded separately from these offline counts.

## Offline run — 2026-12-12, "Official release v3.0.1"

Every suite ran on the release's own code in release mode: `WORKBENCH_ONLINE=1 tests/run.py --require-all --report`. Each suite ran in its own scratch home, with only an allowlist of the caller's environment, a private `TMPDIR` and the test-safety traps. The run reported no SAFETY problem.

The runner reports, per suite:
- found: the tests a suite has;
- executed: those that ran to an outcome;
- passed, failed and errors;
- failed as expected: known faults the conformance suite marks as expected failures;
- passed unexpectedly;
- skipped.

| Suite | Result |
|---|---|
| Repository and manifest | 29 passed |
| Publication scanner regressions | 11 passed |
| Test safety guards | 20 passed |
| The runner's own counting | 12 passed |
| Component map / boundaries | 15 / 12 passed |
| Colour and 24-hour clock checks | 2 passed |
| Installer and recovery, with the online vendor-interface check | 65 passed |
| The memory rules block, rule notes and rollback | 68 passed |
| Shared memory helper | 32 passed |
| Memory starter: content / privacy gate | 16 / 24 passed |
| Copy everything | 12 passed |
| Workspace scenarios, reopen, numbered panes, open path, foreign agent | 9, 19, 7, 5, 2 passed |
| Right-click menus | 33 passed |
| Right-click menus in a real tmux client | 9 passed, 1 skipped (it runs only while Pair four agents is switched off) |
| The one palette / the Workspace's own dialog on a private Xvfb display | 22 / 11 passed |
| Four agents: version 2 policy, version 2 stand-ins end to end | 36, 9 passed |
| Four agents, version 3: reader, rules, texts, stand-ins end to end | 11, 70, 4, 7 passed |
| The relay's role files equal what the relay's code renders | 9 passed |
| Relay conformance: hand-written expected outcomes, both shapes | 59 passed, 22 failed as expected, 8 skipped (scenarios for the next engine, pinned by id) |
| Exact relay texts / the texts page | 4 / 2 passed |
| Relay inputs applied before they are consumed | 10 passed |
| OpenCode wrapper and sandbox | 48 passed, 1 skipped (needs OpenCode itself; its counterpart ran) |
| `agent-budget` | skipped: other agents' jobs were running, so exact numbers cannot be asserted (required in release mode; last full pass 32 of 32 on 2026-12-11) |
| Offline relay | 169 passed |

**Totals:** 36 suite scripts, 35 PASS and 1 SKIP. 873 passed, 0 failed, 0 errors, 22 failed as expected, 0 passed unexpectedly, 11 skipped.

The release-mode result was **not green**, because of the one required skip, `agent-budget`. Every other skip is declared optional, with its reason.

**The 22 expected failures** are the relay faults the conformance suite records, written down in advance (`tests/relay/conformance/`). They become ordinary passes as the coming relay releases fix them.

**Other checks:**
- the publication check with history and private patterns, and the starter privacy check with the same patterns: no finding apart from one author address on an older commit already in history;
- ruff, the colour check (with its self-test) and the clock check: clean.

**Independent review.** Before the push, Codex (GPT-6.2-Astra) reviewed this release six times. Each blocking finding was fixed, with a test that failed first. The last verdict was "ship".

**Not installed on the owner's machine at push time.** None of the code it changed is used by a running machine: the changes are in the installer, the memory starter, the relay's role-file copies, tests and docs. Its memory changes are installed together with the next release.

## Offline run — 2026-12-12, "Official release v3"

These suites ran for "Official release v3" on the checkout that was then pushed, through `tests/run.py` with the new test-safety environment:
- a private tmux folder and socket, and no `TMUX` from the caller;
- no screen, no session bus;
- traps for power-off, dialogs, notifications and the live socket;
- a leftover-process check after each suite.

The run reported no SAFETY problem.

| Suite | Result |
|---|---|
| Repository and manifest | 29 passed |
| Publication scanner regressions | 11 passed |
| Test safety guards | 14 passed |
| Component map (`manifests/architecture.toml`) | 15 passed |
| Component boundaries (`tools/ci/check_boundaries.py`) | 12 passed |
| Colour and 24-hour clock checks, with their self-tests | 2 passed |
| Installer and recovery | 65 passed, 1 skipped |
| Shared memory | 32 passed |
| Copy everything | 12 passed |
| Workspace scenarios | 9 passed |
| Workspace reopen, relays of two and four included | 19 passed |
| Numbered agent panes | 7 passed |
| Open on paths with spaces | 5 passed |
| An agent started inside another agent's pane | 2 passed |
| Right-click menus | 33 passed |
| Right-click menus in a real tmux client | 9 passed, 1 skipped |
| The one palette and every copy of it | 22 passed |
| The Workspace's own dialog, on a private Xvfb display | 11 passed |
| Four agents, version 3: reader 11, rules 70, texts 4, stand-in agents end to end 7 | 92 passed |
| Four agents, version 2: policy 36, stand-in agents end to end 9 | 45 passed |
| Relay inputs applied before they are consumed | 10 passed |
| OpenCode wrapper and sandbox | 47 passed, 2 skipped |
| `agent-budget` | skipped its exact checks because other agents' jobs were running |
| Offline relay | 169 passed |

**Correction (2026-12-12 20:39).** One row of the table above is wrong. "Installer and recovery" ran 65 tests: 64 passed and 1 was skipped, not 65 passed. Every other row matches the raw log of this run. The cause: `tests/run.py` printed only PASS or FAIL for each suite, so the counts were copied from unittest's own summary. That summary, "Ran 65 tests … OK (skipped=1)", counts the skipped test among the 65 it ran. The same runner summary marked the `agent-budget` suite PASS although it ran none of its checks; the row above already says so. The runner now counts passed, failed, errored and skipped tests apart for each suite. It reports a suite that passed no check as SKIP, and `--require-all` fails a run that skipped a check nobody declared optional.

Two hazards were found and fixed in the tests themselves while preparing this release:
- **Inherited tmux pointer:** agent shells inherit `TMUX` from the desktop's Workspace, so a bare `tmux` in a test could reach the live server. The runner now drops it.
- **Real notifications from relay tests:** a relay-test helper created panes without the test's environment. tmux gives such a pane the `PATH` of the client that asked, so the second agent of each joined pair ran without the test's stand-ins, and its hooks reached the real `notify-send`. The helper now passes the test environment.

The desktop rehearsal was not repeated for this run, and no relay with real, signed-in agents is part of these tests.

## Offline run — 2026-12-12, "Official release v2.0.1"

These suites ran for "Official release v2.0.1". Each installed that checkout into a scratch home with every component staged, the optional OpenCode one included.

| Suite | Result |
|---|---|
| Repository and manifest | 29 passed |
| Publication scanner regressions | 11 passed |
| Installer and recovery | 65 passed, including the online vendor-interface check |
| Shared memory | 32 passed |
| Copy everything | 12 passed |
| Workspace scenarios | 9 passed |
| Workspace reopen, relays of two and four included | 19 passed |
| Numbered agent panes | 7 passed |
| Open on paths with spaces | 5 passed |
| An agent started inside another agent's pane | 2 passed |
| Right-click menus, every path, the answer and notes boxes and the tool tabs | 33 passed |
| Right-click menus in a real tmux client | 9 passed, 1 skipped (it applies only while Pair four agents is switched off) |
| The one palette and every copy of it, buttons, Workspaces ages, the 24-hour clock | 22 passed |
| The Workspace's own dialog, with real key presses on a private Xvfb display | 11 passed |
| Four agents, version 3: the reply reader, with 207 real replies | 11 passed |
| Four agents, version 3: the rules, with a fake clock | 70 passed |
| Four agents, version 3: the texts agents read match the rules | 4 passed |
| Four agents, version 3: stand-in agents end to end | 7 passed |
| Four agents, version 2: routing policy | 36 passed |
| Four agents, version 2: stand-in agents end to end | 9 passed |
| Relay inputs applied before they are consumed | 10 passed |
| OpenCode wrapper and sandbox | 48 passed with the online proxy check, 1 skipped because OpenCode itself was not installed |
| `agent-budget` | skipped its checks because other agents' jobs were running; last passed 32 of 32 on 2026-12-11 (since then only its colour block changed) |
| Offline relay | 169 passed |

The installer and OpenCode suites were run a second time with `WORKBENCH_ONLINE=1` for their online checks. Every suite ran with no `DISPLAY` and a `WAYLAND_DISPLAY` that leads nowhere, so no window could open on the real screen. The desktop rehearsal was not repeated for this run, and no relay with real, signed-in agents is part of these tests.

## Release verification — 2026-10-11

The desktop rehearsal below used the code in `78f08a8`. A subsequent review fix prevents files-only installations from executing existing agent CLIs; two regression tests cover staging and `--no-activate`, including executable side effects and unchanged binary contents. The automated results below include that fix. The source machine's terminal, desktop, agent accounts and memory were not modified by installation tests.

### Automated checks

| Suite | Result |
|---|---|
| Repository and manifest | 29 passed |
| Publication scanner regressions | 11 passed |
| Installer and recovery | 65 passed, including the online vendor-interface check |
| Shared memory | 32 passed |
| Copy everything | 12 passed |
| Workspace scenarios | 9 passed |
| Offline relay | 73 passed |

The final quick run used `WORKBENCH_ONLINE=1 tests/run.py --quick`. Without that variable, one installer test is skipped. That test downloads the official installation scripts and checks their interfaces without executing them. All normal suites install this checkout into scratch homes; they do not test against a contributor's live files.

The relay suite was run at `03c5d86`. Its source, workspace integration and test harness remain unchanged through the final files-only installer fix. It uses local stand-ins for agent processes and exercises delivery, retries, recovery and termination without paid model calls.

Publication checks covered the working tree, every reachable commit and commit identity, with additional private-name patterns kept outside the repository. Commit identities use GitHub noreply addresses. A scan supplements inspection of the source and staged diff; it cannot prove that arbitrary text is non-sensitive.

### Real desktop rehearsal

A disposable KVM guest used the [official Ubuntu 26.04 cloud image](https://cloud-images.ubuntu.com/releases/26.04/release/) and Ubuntu's GNOME desktop packages. The image's SHA-256 was checked against its published checksum:

```text
8800651811af9a85465ad1d552add729947bb16488dddb4a9b5305a3d97332b2
```

The guest had a fresh home for the synthetic user `reviewer`, 4 CPU cores, 4 GiB RAM and a disk-backed 48 GiB virtual disk. It ran a real GNOME Wayland login with its own user systemd manager. Only public source and synthetic test fixtures were copied in. No account credentials, personal memory or live configuration were imported.

| Software | Observed version |
|---|---|
| Ubuntu / GNOME Shell | 26.04 / 50.1 |
| Kernel / Python | 7.0.0-34-generic / 3.14.4 |
| Ghostty package | 1.3.0~us1-0ubuntu1.1 |
| JetBrains Mono package | 2.304+ds-6 |
| tmux package | 3.6a-2ubuntu0.1 |
| Yazi snap | 26.9.1, revision source 8dd895c6 |
| Claude Code | 2.1.296 |
| Codex CLI | 0.162.1 |

These are observed versions, not version pins. Package repositories, snap channels and vendor release defaults can change.

The rehearsal passed these checks:

1. `--check` planned the complete setup. `--install` installed real Ubuntu packages, the Yazi snap and both official native agent CLIs, then applied files, GNOME settings and services. Both CLIs successfully reported their versions.
2. After rebooting into GNOME, a second `--install` reported that everything was already installed, with no file, setting or service changes. The monitor and both timers were enabled and active.
3. Ghostty displayed the pure black theme, JetBrains Mono, pane borders and file icons. The Directory sidebar ran Yazi and listed project files. Right-click opened the workspace menu; clicking its layout/output entry opened the corresponding dialog.
4. The clipboard extension reported `ACTIVE`. Super+V displayed copied text, selecting an entry made that text available through `wl-paste`, and Copy everything reached the real Wayland clipboard. This rehearsal used clipboard version 1. Version 2 (search, preview and ages) was added later from the setup it was developed on, together with its headless GNOME Shell tests in `tests/clipboard/`. Those tests were not run again for that commit.
5. `ai-memory link` registered a project. Renaming and relinking its folder preserved the memory name and a synthetic note. Claude's local memory setting and Codex's global link pointed to the shared memory. A snapshot committed locally; `git fsck --full` passed and the memory repository had no remotes.
6. (Workspace version before the 2026-10-30 update; Park and tmux-resurrect have since been removed.) Park/reopen preserved the terminal process IDs. Saving a layout, stopping the workspace tmux server and restoring recovered the two agent pane labels and the Directory sidebar.
7. A deliberate configuration edit made rollback refuse before restoring anything. `--rollback last --keep-changed` then restored backed-up file contents and modes, all recorded GNOME values and the installed services. It preserved the edit, newly written memory, its local Git history, Ubuntu packages, Yazi and both agent executables.
8. Installing again after rollback succeeded and preserved the project memory. The final `--check` planned no changes. The guest's package audit was clean and the final VM run recorded no container memory-limit events.

## What still requires the user's account or hardware

Agent authentication and a relay between signed-in agents were not exercised in the guest. Sign in to both CLIs after installation, then start a pair from the workspace menu. The offline relay tests cover its protocol; they do not verify a particular account, subscription, model availability or vendor authentication flow.

Physical OLED appearance, GPU acceleration, HDR, monitor scaling, microphone hardware and remote access were not tested. Those machine-specific settings are outside this installer. This rehearsal is an Ubuntu desktop assembled from official packages in a VM, not a physical-machine reinstall from the desktop ISO.

For a future release, repeat the automated suites and this desktop sequence on a fresh disposable account. Keep private memory and sign-ins out of public evidence.
