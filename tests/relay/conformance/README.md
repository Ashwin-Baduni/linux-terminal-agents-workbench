# Relay conformance: an independent oracle

The relay carries parts of one visible agent's reply to another, as a person copy-pasting between independent agents
would. This suite says, case by case, what a correct relay does: who receives what, which work opens and closes, what
is held and why, what stays private. Every expected outcome is written by hand from the design and the audit, never
computed from the relay code it judges. Each case then runs against every engine that can run it.

The engines are the legacy relay, once per shape: the pair (`PairPolicy`) and the four agents (`FourRoute3` with the
version-3 journal); and the version-4 protocol (`wb_relay.protocol`) behind a stand-in runtime, once per topology:
the pair, the four and the synthetic `lead-worker-checker`. The real version-4 runtime's adapters join from
`engines_runtime.py` when that file exists; any other engine plugs in by adding one adapter (below).

## Files

| File | What it holds |
|---|---|
| `conformance_format.py` | The format: events, the `Observation` an engine returns, the checks, `Scenario`, the vocabularies |
| `conformance_scenarios.py` | The cases, the topologies as data, and `FINDINGS` (which case covers which audit finding) |
| `conformance_engines.py` | The adapter interface `Engine`, the legacy adapter, the version-4 stand-in runtime (`V4Runtime`), the shared loader of the relay code |
| `engines_runtime.py` | When it exists: `engines()`, the real version-4 runtime's adapters, added to the list (an error in it fails the suite) |
| `test_conformance.py` | Runs every case on every engine; the oracle and format guards |
| `../legacy_golden/` | The exact texts today's relay types, rendered from its code with neutral values |

## Running

```
tests/run.py conformance                                     # with the legacy golden texts
python3 tests/relay/conformance/test_conformance.py          # this file alone
python3 -m unittest discover -s tests/relay -t .             # everything under tests/relay
python3 tests/relay/conformance/test_conformance.py --show four_ladder_quotes_only_addressed_parts
```

A run outside a staged home stages one (`tests/support.py`) and runs again inside it. Everything is in process with a
fake clock: no tmux, no agents, no screen; the whole suite takes under a second.

`--show NAME` prints what each engine did in one case: every delivery with its sender, receiver, kind, the event it
happened in, whether a turn started with it and which turn was taken as its answer; the outcomes, work items, strip
lines and notifications; and which checks pass.

## The format

A case is a `Scenario`:

- `name`, `shape` (a topology: `pair`, `four`, or the synthetic `lead-worker-checker`), `title` (one sentence: the
  correct behaviour), `finding` (`audit 6`, `small: question id`, `fault: ...`, or `basic`).
- `events`: what happens, in order. Each may carry a `label` that checks refer to.
  - `Reply(role, text)`: the agent's running turn ends with this text. The turn is the one the relay's latest
    delivery started.
  - `OwnTurn(role, text)`: the agent's own tool starts a turn (a background job finished); `text=None` keeps it running.
  - `Human(role, typed, reply)`: the human types in the pane; with `reply` that turn ends with it.
  - `Fail(role, error)`: the running turn stops on an API error (`rate_limit` by default).
  - `Compact(role)`: the conversation is compacted (between turns when idle, mid-turn when working).
  - `Tick(minutes)`: time passes on the fake clock; timers, check-ins and deliveries run every half minute.
  - `Answer(text, question)`: the human answers through the controls; `question` is a marker in its text or `id:<n>`.
  - `Behave(role, mode)`: how the agent treats deliveries from now on: `takes` (default, a delivery starts its turn),
    `unreachable` (never starts a turn), `auto:<text>` (answers each delivery at once), `fails:<error>`, `held` (its
    pane looks busy: the runtime may select mail for it, but types nothing until another mode).
- `expected`: the checks for the correct outcome.
- `legacy_observed` and `known_fault`: only when today's engine does something else (see below).
- `history`: a sequence today's engine was seen to produce, kept as a regression fixture for the legacy engines only.
  It is labelled as history in the case's title and is no contract for any engine; `expected` still holds what every
  engine must do (for example, that two messages each arrive intact, whatever their order).
- Optional: `task`, `names` (pane names per role, default Agent 1..n in order), `models`, `protocol`, `ready`
  (default: every member answers its brief with READY first), `agents` (starting modes), `words` (the vocabulary).

Agents write made-up markers (`MARK-REQ`, `MARK-PRE`). Checks look for markers, not for the relay's wording:

| Check | Passes when |
|---|---|
| `Got(to, has, lacks, line, kind, sender, after, by)` | some delivery that started a turn of `to` matches |
| `NeverGot(markers, to, kind, after)` | no text typed into a pane holds a marker (typed counts, even if no turn started) |
| `NoDelivery(to, kind, sender, after)` | nothing of that kind or sender was typed to `to` |
| `FirstOf(to, first, then, first_kind, then_kind)` | the first reaches `to` no later than the other |
| `Count(to, marker, times)` | the marker reaches `to` in exactly that many deliveries (nothing lost or doubled) |
| `Deliveries(to, times, kind, sender, after, by)` | exactly that many texts were typed to `to` in the window (a turn started or not): for what the relay itself must say once, whose words carry no marker; one typing of several messages counts once |
| `Exactly(to, markers, after)` | after the event, what reached `to` was exactly one delivery per marker, each holding its own marker and no other: nothing else, and no two messages merged into one |
| `Selected(to, marker, at)` | just after the event, that message waited for `to` untyped; on an engine that selects mail ahead of typing (`selects_ahead`), it had been selected |
| `Rungs(about, sequence, forbidden, allowed)` | the quiet ladder for the item asked these recipients in this order, and no rung's text quotes a forbidden marker or one allowed only to another recipient; a rung of facts alone passes |
| `Settled(marker, by)`, `NotSettledBy(marker, labels)` | which turn was taken as the answer to the delivery holding the marker |
| `Outcome(label, what, role, why_has)`, `NoOutcome` | the engine reported `held`, `private`, `quiet`, ... during that event |
| `Work(marker, state)` | the work item whose body holds the marker is `open` or `closed` |
| `Hidden(label, has, lacks)` | the line the hook adds to what the human typed |
| `ReminderHolds(to, items, marker, kind, after)` | a reminder in that delivery names exactly these work items as held |
| `Escalated(after, minutes, about, holder, to, happened)` | within the time, the destination (`human`: a notification or problem line; a role: an escalation) was told of that item by number and its holder by role; an unrelated alert does not count |
| `Drafts(role, unresolved)`, `NoDraftState()` | the held replies the engine itself keeps unresolved match these markers one to one; the engine keeps none |
| `QuestionAnswer`, `Refused`, `Life` | the saved answer, refusal to open, the end state |

Drafts are read from the engine's own state (a `drafts(state='open')` method on its policy or journal); an adapter
never fills them in. An engine without that state shows `None`, which `Drafts` refuses.

Windows: `after='x'` means strictly after event `x`; `by='x'` means during `x` or before. `'start'` is the setup
before the first event. `{#MARK-A}` in a check, or in an agent's text, stands for the engine's number of the work
item whose body holds `MARK-A`.

Delivery kinds are neutral: `brief`, `task`, `work`, `answer`, `check-in`, `escalation`, `repair`, `retry`,
`reminder`, `notice`. Each adapter maps its own kinds to these.

One typing may carry several messages, each under its own bracket (version 4 batches the mail waiting for an agent).
The adapter records them as the delivery's `blocks` (sender, kind, text). A check given a kind or a sender reads only
the messages of that kind and sender, so a relay note typed first does not hide the work typed under it; `Exactly`
counts each message as its own record.

Vocabularies: `plain` is today's pair (plain text goes to the other agent; PAIR-SEND:, PAIR-WAIT ...); `addressed` is
today's four, and what version 4 teaches both shapes. The version-4 engines read the `addressed` cases of their
topology: every four case, the pair cases written in addressed words (`pair_addressed_*`) and the
`lead-worker-checker` cases. A case no engine reads is skipped with that reason, never left out, and only the cases
pinned in `DEFERRED` (none today) may have no engine; any other case without one fails the suite.

## Known faults

Where today's code differs from the correct outcome, the case records both:

- `expected`: the correct outcome from the audit. Against a legacy engine it runs as an expected failure, so the suite
  is green today. When an engine starts doing the right thing, unittest reports an unexpected success and the suite
  fails: move the case on (drop `known_fault` and `legacy_observed` once the legacy reader is fixed).
- `legacy_observed`: what today's code was seen to do, found by running it (`--show`). It runs as an ordinary test,
  so a change in today's behaviour is noticed too, and a broken case cannot pass as a known fault.
- `known_fault`: one sentence on why, naming the code.

## Adding a case

1. Write `expected` from the source (the audit, a decision record, a project rule), with markers. Do not run the
   code first. Keep every word synthetic: no events, timings or numbers taken from a real run.
2. Run `--show NAME`. If a check fails because the scenario is wrong (a reply with no running turn, a window that
   misses the event), fix the scenario, not the expectation.
3. If today's engine really behaves otherwise, add `known_fault` and `legacy_observed` checks that describe what it
   did, and check that `--show` agrees.
4. Add the case to `FINDINGS` unless it is `basic`. A behaviour of both shapes gets a case per shape.

The `Oracle` tests guard the suite itself: an engine double that swaps a recipient, or changes a body, must fail the
cheapest case of each shape, and every case that expects a receipt must notice a swapped recipient. A runtime with a
planted fault (it types a selection that was withdrawn) must fail the cancel case, a version 4 with a planted fault
(every request goes to the wrong member) must fail the cheapest case of each topology, and in every ladder case a
single forbidden quote added to any one rung must fail it while rungs of facts alone pass.

An adapter reports the ladder's rungs (`obs.rungs`: item, recipient, text) and, if its engine selects mail ahead of
typing, what it had selected after each event (`obs.selects_ahead`, `obs.selected`).

## A new engine

Subclass `Engine` in `conformance_engines.py` and add an instance to `engines()` (the real version-4 runtime lists
its own in `engines_runtime.py`):

```python
class NextEngine(Engine):
    name, legacy = 'next-pair', False
    reads = {'pair': ('addressed',), 'lead-worker-checker': ('addressed',)}

    def run(self, scenario):
        obs = Observation(self.name)
        ...  # build a relay for scenario.shape, apply scenario.events in order (labels from scenario.label_of(i)),
        ...  # record every typed text as a Delivery, fill outcomes, work, questions, hidden lines, drafts and life
        return obs
```

The adapter owns the mapping from its own events and kinds to the neutral ones, `settled_by` (which turn it took as
the answer to each delivery), `holds_named` (what a reminder says the receiver holds) and `drafts` (held replies it
keeps as unresolved). Known faults apply only to legacy engines; a new engine must pass `expected` outright.

## The legacy golden texts

`../legacy_golden/golden/` holds the exact texts today's relay types: the pair's briefs (orchestrator with and without
the task, coder, again after a compaction), the four's version-3 briefs and re-briefs per role, the compaction
reminders, the four's relay line under each kind of message (small and big models), the pair's message framing and
the hook's line on what the human types. `golden_render.py` renders them from the code with neutral values (folder
`/home/you/project`, relay id `20260101-000000-sample`, panes Agent 1..4). They pin today's texts as they are,
faults included. A text change updates them
deliberately: `python3 tests/relay/legacy_golden/golden_render.py --write`, then read the diff.

## What the legacy adapter drives, and what it does not

It builds the real runtime (`Relay` from the staged `agent-pair`) for a joined relay of Claude panes and calls the
entry points the hooks call (`prompt`, `reply`, `failed`, `session_start`, the controls) and the timers and delivery of
one loop step. tmux is a stand-in that records what is pasted into which pane; every other way out (processes,
dialogs, notifications, power) is refused. Not driven: the screen watchdog (a running turn runs until the case ends
it), hook and control files, the Codex watcher, crash restarts, and turns where the human's message was folded into
a relay turn (those need a transcript).

## What the version-4 engine drives, and what it does not

`V4Runtime` builds `wb_relay.protocol.Relay` from the staged home's relay library (the same package the legacy
adapter's program imports) and stands in for the runtime in memory: it types a member's next delivery when the member
is free, starts its turn as the agent's mode says, reports turn ends, failures with their retry times, compactions,
the human's words and the time. A delivery that starts no turn within 45 seconds is reported as not started; for five
minutes after the human typed to an agent, that agent counts as busy. The human's input is always taken: it starts the
human's own turn, and the protocol decides what that means for a delivery in flight (a relay turn that had started is
interrupted, never settled by the human's turn; a typed delivery whose turn never started stays uncertain). Not
driven: panes, hooks, the journal and crash restarts (the real runtime's adapters cover those).

The `RoundTrip` tests keep the protocol's state honest for a journal: every version-4 end state survives
`state_io.dump`, JSON and `load` unchanged, and an engine that reopens the relay with `Relay.restore` from its own
dump after every event observes exactly what the live one does.
