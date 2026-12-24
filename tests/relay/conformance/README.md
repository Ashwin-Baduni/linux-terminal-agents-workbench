# Relay conformance: an independent oracle

The relay carries parts of one visible agent's reply to another, as a person copy-pasting between independent agents
would. This suite says, case by case, what a correct relay does: who receives what, which work opens and closes, what
is held and why, what stays private. Every expected outcome is written by hand from the design and the audit, never
computed from the relay code it judges. Each case then runs against every engine that can run it.

The engines are the version 4 protocol (`wb_relay.protocol`) behind a stand-in runtime, once per topology: the pair,
the four and the synthetic `lead-worker-checker`. The real runtime's adapters join from `engines_runtime.py` when that
file exists; any other engine plugs in by adding one adapter (below).

## Files

| File | What it holds |
|---|---|
| `conformance_format.py` | The format: events, the `Observation` an engine returns, the checks, `Scenario` |
| `conformance_scenarios.py` | The cases, the topologies as data, and `FINDINGS` (which case covers which audit finding) |
| `conformance_engines.py` | The adapter interface `Engine`, the stand-in runtime (`V4Runtime`), the shared loader of the relay program |
| `engines_runtime.py` | When it exists: `engines()`, the real version-4 runtime's adapters, added to the list (an error in it fails the suite) |
| `test_conformance.py` | Runs every case on every engine; the oracle and format guards |
| `test_texts_doc.py` | `docs/relay-texts.md` equals what its generator renders from the code now |

## Running

```
tests/run.py conformance                                     # with the relay texts page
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
    pane looks busy: nothing is typed for it until another mode).
- `expected`: the checks for the correct outcome.
- Optional: `task`, `names` (pane names per role, default Agent 1..n in order), `models`, `protocol`, `ready`
  (default: every member answers its brief with READY first), `agents` (starting modes).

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
| `NotTyped(to, marker, at)` | just after the event, that message had not been typed to `to` |
| `Rungs(about, sequence, forbidden, allowed)` | the quiet ladder for the item asked these recipients in this order, and no rung's text quotes a forbidden marker or one allowed only to another recipient; a rung of facts alone passes |
| `Settled(marker, by)`, `NotSettledBy(marker, labels)` | which turn was taken as the answer to the delivery holding the marker |
| `Outcome(label, what, role, why_has)`, `NoOutcome` | the engine reported `held`, `private`, `quiet`, ... during that event |
| `Work(marker, state)` | the work item whose body holds the marker is `open` or `closed` |
| `Hidden(label, has, lacks)` | the line the hook adds to what the human typed |
| `ReminderHolds(to, items, marker, kind, after)` | a reminder in that delivery names exactly these work items as held |
| `Escalated(after, minutes, about, holder, to, happened)` | within the time, the destination (`human`: a notification or problem line; a role: an escalation) was told of that item by number and its holder by role; an unrelated alert does not count |
| `Drafts(role, unresolved)` | the held replies the engine itself keeps unresolved match these markers one to one |
| `QuestionAnswer`, `Refused`, `Life` | the saved answer, refusal to open, the end state |

Drafts are read from the engine's own state (its `drafts(state='open')`); an adapter never fills them in.

Windows: `after='x'` means strictly after event `x`; `by='x'` means during `x` or before. `'start'` is the setup
before the first event. `{#MARK-A}` in a check, or in an agent's text, stands for the engine's number of the work
item whose body holds `MARK-A`.

Delivery kinds are neutral: `brief`, `task`, `work`, `answer`, `check-in`, `escalation`, `repair`, `retry`,
`reminder`, `notice`. Each adapter maps its own kinds to these.

One typing may carry several messages, each under its own bracket (version 4 batches the mail waiting for an agent).
The adapter records them as the delivery's `blocks` (sender, kind, text). A check given a kind or a sender reads only
the messages of that kind and sender, so a relay note typed first does not hide the work typed under it; `Exactly`
counts each message as its own record.

Agents write version 4's words: one part per receiver under `PAIR-REQUEST`, `PAIR-REPLY`, `PAIR-FYI` and the other
headers, with `---` between parts. A case no engine runs is skipped with that reason, never left out, and only the
cases pinned in `DEFERRED` (none today) may have no engine; any other case without one fails the suite.

## Adding a case

1. Write `expected` from the source (the audit, a decision record, a project rule), with markers. Do not run the
   code first. Keep every word synthetic: no events, timings or numbers taken from a real run.
2. Run `--show NAME`. If a check fails because the scenario is wrong (a reply with no running turn, a window that
   misses the event), fix the scenario, not the expectation.
3. If the relay really behaves otherwise, that is a fault to fix, in this change.
4. Add the case to `FINDINGS` unless it is `basic`. A behaviour of both shapes gets a case per shape.

The `Oracle` tests guard the suite itself: an engine double that swaps a recipient, or changes a body, must fail the
cheapest case of each shape, and every case that expects a receipt must notice a swapped recipient. A version 4 with a
planted fault (a withdrawal is lost) must fail the cancel case, one with another (every request goes to the wrong
member) must fail the cheapest case of each topology, and in every ladder case a
single forbidden quote added to any one rung must fail it while rungs of facts alone pass.

An adapter reports the ladder's rungs (`obs.rungs`: item, recipient, text).

## A new engine

Subclass `Engine` in `conformance_engines.py` and add an instance to `engines()` (the real version-4 runtime lists
its own in `engines_runtime.py`):

```python
class NextEngine(Engine):
    name = 'next-pair'
    shapes = ('pair', 'lead-worker-checker')

    def run(self, scenario):
        obs = Observation(self.name)
        ...  # build a relay for scenario.shape, apply scenario.events in order (labels from scenario.label_of(i)),
        ...  # record every typed text as a Delivery, fill outcomes, work, questions, hidden lines, drafts and life
        return obs
```

The adapter owns the mapping from its own events and kinds to the neutral ones, `settled_by` (which turn it took as
the answer to each delivery), `holds_named` (what a reminder says the receiver holds) and `drafts` (held replies it
keeps as unresolved).

## What the version-4 engine drives, and what it does not

`V4Runtime` builds `wb_relay.protocol.Relay` from the staged home's relay library (the same package the relay
program imports) and stands in for the runtime in memory: it types a member's next delivery when the member
is free, starts its turn as the agent's mode says, reports turn ends, failures with their retry times, compactions,
the human's words and the time. A delivery that starts no turn within 45 seconds is reported as not started; for five
minutes after the human typed to an agent, that agent counts as busy. The human's input is always taken: it starts the
human's own turn, and the protocol decides what that means for a delivery in flight (a relay turn that had started is
interrupted, never settled by the human's turn; a typed delivery whose turn never started stays uncertain). Not
driven: panes, hooks, the journal and crash restarts (the real runtime's adapters cover those).

The `RoundTrip` tests keep the protocol's state honest for a journal: every version-4 end state survives
`state_io.dump`, JSON and `load` unchanged, and an engine that reopens the relay with `Relay.restore` from its own
dump after every event observes exactly what the live one does.
