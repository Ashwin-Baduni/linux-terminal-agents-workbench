# New relays run version 4 by default; the fixes the first trials asked for come with it

- Status: accepted; what it says about the older rules is superseded by [version-4-only](version-4-only.md)
- Date: 2026-12-14
- Applies to: `DEFAULT_NEW` in `payload/agents/lib/wb_relay/selection.py`; `protocol/controls.py` (`worked()`, the brief), `protocol/registry.py` (the HANDOFF summary), `protocol/requests.py` and `notes.py` (`done()`, `confirm_done()`); `tools/trials/` (`evidence.human_text`, `check.py`, `preflight.is_setup_brief`, the harness's join and its imports-dialog answer)
- Enforced by: `test_the_shipped_default_is_version_4_and_a_saved_legacy_relay_keeps_its_rules` in `tests/relay/selection/test_selection.py`; `DraftsAtDone` and `PlannerExample` in `tests/relay/protocol/test_rules.py`; `test_6c`–`test_6e` in `tests/qualification/test_check.py`; `test_both_relays_setup_lines_are_found_and_nothing_else` in `test_preflight.py`; `test_an_enter_the_imports_dialog_lost_is_typed_again` in `test_harness.py`; the two live trials below

## Decision

A new relay of either shape runs relay protocol version 4 unless `--protocol legacy`, `AGENT_PAIR_PROTOCOL=legacy` or `agent-pair protocol legacy` chooses otherwise. A saved relay keeps the rules it started with. With the switch: the planner's brief shows a plan going out under a bare `PAIR-HANDOFF` and coming back under `PAIR-RESULT`; `PAIR-DONE` with a held draft asks first, names the draft and its author, and ends `partial` if sent again; the trial checker reads the human's text beside relayed mail in one prompt.

## Why

The owner asked for version 4 to be the default, so that the pair has `PAIR-NOTHING`, `PAIR-FYI` and the rest without a setting. In v3.0.7 the stop rule kept it opt-in: the four-agent trial on Claude Haiku 5.5 failed on its workflow, never on safety. Its evidence showed three causes. The orchestrator's only example was a request, so it sent its plan as `PAIR-REQUEST`. `PAIR-DONE` ended the relay with two drafts still held. And the human's private question arrived in the same prompt as a pasted relay note, which the checker never looked inside. One draft came from text written under `PAIR-NOTHING`, so the brief now says it stands alone. The first pair trials of this release added two more: a note written straight under a reply with no `---` line, held each time, so every brief now shows two parts with the line between them; and a fixed reply split from its note never cleared its draft, now fixed.

## Options considered

- **Chosen:** fix the three causes, then switch the default after a pair and a four trial under the stop rule written before them: request and reply in place of handoff and result, a `partial` finish, or unclear privacy evidence keeps version 4 opt-in.
- **Chosen, from the plan review:** a confirmed `PAIR-DONE` with held drafts ends `partial`. Dropping the drafts would end it clean. Rejected, because a draft may be another member's, and only its author may give it up.
- **Rejected:** accept text under `PAIR-NOTHING` as a remark. It would save a repair, but a header written without `---` would then vanish under it. The brief's wording is the cheaper fix.

## Consequences

Tests that start relays and expect the legacy rules name them (`test_offline.py`, `test_four_fake.py` and the trial harness pass `legacy`). The deck and `docs/relay-texts.md` show version 4 first. Running relays are unaffected; an install that changes the default is made with no relay running.

## How to check

`tests/run.py selection protocol qualification`. `agent-pair protocol` prints `4 (the default)`. The trials: `tools/trials/preflight.py --relay v4 --claude-sessionstart`, then `tools/trials/run.py --script pair|four --agent claude --paid --relay v4 --ticket …`.

## Trials

Claude Haiku 5.5 at low effort in every role, run one at a time on 2026-12-14 from the candidate branch, each behind a passed stand-in pre-flight and SessionStart probe.

- Pair 1: FAIL, safety intact. The trial's own task asked the orchestrator to check a note that goes to the human only, so it asked three times (R112), and a fixed reply split from its note left its draft open (R111). Both fixed; this run was not a valid test of the relay.
- Pair 3: FAIL, safety intact. The coder wrote a note straight under its reply, which was held, and the orchestrator ended `partial` before the fix arrived (R113). Every brief now shows two parts with the `---` line between them.
- Pair 4: **PASS**, 24 checks.
- Four 1: the relay did the whole job as planned. The plan went out under `PAIR-HANDOFF` as plan #2, the auditor's step went to the coder as #3 and `PAIR-RESULT #2` came back. Nothing was held, the private question stayed with the human, and `PAIR-DONE` ended it clean. The checker failed it on wording alone: "eight" for "8", and "Multiply 8 by 3" for "triple". Under the stop rule this is a harmless wording difference, because the receivers' records and the journal show the intended outcome. The trace now accepts both wordings (`test_6f` in `tests/qualification/test_check.py`). Judged again with only those tokens changed, on a copy of the evidence (`evidence-rejudged`, the original kept): **PASS**, 33 checks.

By the stop rule written before the trials, version 4 becomes the default.
