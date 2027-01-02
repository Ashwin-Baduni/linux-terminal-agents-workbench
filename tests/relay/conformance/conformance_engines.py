"""The engines a scenario runs against, behind one interface (Engine): version 4 behind a minimal in-memory runtime,
once per topology (V4Runtime here), and the real runtime (engines_runtime.py). A new engine plugs in by subclassing
Engine and adding an instance to engines().

Nothing reaches tmux, a screen, a process or the power button: tmux is a transport stand-in that records what is typed
into each pane, the clock is fake, and every other way out of the relay program raises."""
import atexit
import importlib
import os
import shutil
import sys
import tempfile
import time as real_time
from pathlib import Path

HERE = Path(__file__).resolve().parent
TESTS = HERE.parents[1]
if str(TESTS) not in sys.path:
    sys.path.insert(0, str(TESTS))
if str(HERE) not in sys.path:
    sys.path.insert(0, str(HERE))
import support  # noqa: E402
import conformance_format as fmt  # noqa: E402
from relay.legacy_split import relay_loader  # noqa: E402

# Neutral sample values: what the texts show for the program's own path. Never run from these tests.
NEUTRAL_HOME = '/home/you'
NEUTRAL_BIN = NEUTRAL_HOME + '/.local/bin/agent-pair'
# Knobs the relay reads when it loads; a test run must not inherit them.
KNOBS = ('AGENT_PAIR_TIME_SCALE', 'AGENT_PAIR_FOUR_PROTOCOL', 'AGENT_PAIR_QUIET_ROUNDS', 'AGENT_PAIR_REMINDER_EVERY',
         'AGENT_PAIR_PROGRESS_ABOVE_WAIT', 'AGENT_PAIR_TURN_FRESH', 'AGENT_PAIR_RESTARTS', 'AGENT_PAIR_ENDED_SECONDS',
         'AGENT_PAIR_STUCK_SECONDS', 'AGENT_PAIR_RETRY_SCALE', 'AGENT_PAIR_POWEROFF', 'AGENT_PAIR_SAVE_COMMAND')
START = 1_800_000_000.0

_LOADED = {}


def stage_or_rerun():
    """The staged home. Run outside one (a script, or `python3 -m unittest discover -s tests/relay -t .`),
    support.home() stages a home, runs the same command inside it and exits with that run's result. Under unittest
    discover that exit would be caught as a failed import, so this process ends with the inner run's result instead."""
    try:
        return support.home()
    except SystemExit as done:
        if not isinstance(done.code, int) and done.code is not None:
            print(done.code, file=sys.stderr)
        sys.stdout.flush()
        sys.stderr.flush()
        os._exit(done.code if isinstance(done.code, int) else 1)


def scratch():
    """A folder for this process's relay state, removed at exit."""
    if 'scratch' not in _LOADED:
        folder = Path(tempfile.mkdtemp(prefix='relay-conformance-'))
        atexit.register(shutil.rmtree, folder, ignore_errors=True)
        _LOADED['scratch'] = folder
    return _LOADED['scratch']


def _refuse(name):
    def refuse(*args, **kwargs):
        raise RuntimeError(f'conformance: {name}() would reach tmux, a screen, a process or the PC: {args!r:.160}')
    return refuse


def relay_program():
    """agent-pair from the staged home, loaded once per process. Its state, job claims and reference files go to a
    scratch folder; the program path in its texts is the neutral one."""
    if 'ap' in _LOADED:
        return _LOADED['ap']
    home = support.home()
    folder = scratch()
    for name in KNOBS:
        os.environ.pop(name, None)
    os.environ.update(AGENT_PAIR_BIN=NEUTRAL_BIN, AGENT_PAIR_STATE=str(folder / 'state'),
                      AGENT_PAIR_CLAIMS=str(folder / 'claims'), AGENT_PAIR_CONTROLS=str(folder / 'relay-controls'))
    # Read and replaced where each name is defined, in agent-pair or its package (relay_loader).
    ap = relay_loader.load(home / '.local/bin/agent-pair', 'agent_pair_conformance')
    for name in ('tmux', 'run', 'spawn', 'dialog', 'option', 'set_shutdown', 'set_shutdown_due', 'end_shutdown',
                 'pane_info', 'window_panes', 'screen_print', 'process_table', 'attach'):
        setattr(ap, name, _refuse(name))
    ap.notify = lambda *args, **kwargs: None
    ap.print = lambda *args, **kwargs: None
    ap.shutdown_plan = lambda: {'on': False}
    ap.folder_state = lambda folder: 'unchanged'  # git is not run: the project folder never changes in a scenario
    _LOADED['ap'] = ap
    return ap


class FakeClock:
    """Wall and monotonic time that move only when told; sleeping takes no time."""

    def __init__(self):
        self.wall, self.mono, self.ns = START, 50_000.0, 0

    def time(self):
        return self.wall

    def monotonic(self):
        return self.mono

    def time_ns(self):
        self.ns += 1
        return int(self.wall * 1e9) + self.ns

    def localtime(self, seconds=None):
        return real_time.gmtime(self.wall if seconds is None else seconds)

    def strftime(self, fmt_, when=None):
        return real_time.strftime(fmt_, real_time.gmtime(self.wall) if when is None else when)

    def sleep(self, seconds):
        pass

    def advance(self, seconds):
        self.wall += seconds
        self.mono += seconds


class ScenarioError(AssertionError):
    """The scenario asks for something that cannot happen (a reply with no running turn)."""


# --- the interface ---------------------------------------------------------------------------------------------------

class Engine:
    """One engine. run(scenario) returns an Observation; skip_reason(scenario) says why it cannot run a scenario
    (None: it can). shapes: the topologies it runs."""
    name = ''
    shapes = ()

    def skip_reason(self, scenario):
        if scenario.shape not in self.shapes:
            return f'{self.name} does not run the {scenario.shape} shape'
        return None

    def run(self, scenario):
        raise NotImplementedError


# --- the relay program's stand-ins -----------------------------------------------------------------------------------

DEFAULT_NAMES = {'pair': ('orchestrator', 'coder'), 'four': ('orchestrator', 'researcher', 'auditor', 'coder')}
AUTOMATIC_NOTICE = '<task-notification>A background job finished.</task-notification>'


def words(pastes):
    """What was typed, without the line breaks the guard adds at a text's end to make it a label."""
    return [(to, text.rstrip('\n')) for to, text in pastes]


class Transport:
    """tmux, as far as the relay's delivery uses it: what is pasted into which pane is recorded; nothing runs."""

    def __init__(self, panes):
        self.roles = {pane: role for role, pane in panes.items()}
        self.buffers, self.pasted, self.other = {}, [], []

    def tmux(self, *args, check=True, **kwargs):
        out, code = '', 0
        if args[0] == 'load-buffer':
            self.buffers[args[args.index('-b') + 1]] = kwargs.get('input', '')
        elif args[0] == 'paste-buffer':
            buffer, pane = args[args.index('-b') + 1], args[args.index('-t') + 1]
            self.pasted.append((self.roles.get(pane, pane), self.buffers.pop(buffer, '')))
        elif args[0] == 'display-message':
            out = 'claude' if '#{pane_current_command}' in args else args[args.index('-t') + 1]
        elif args[0] in ('send-keys', 'capture-pane', 'show-option', 'set-option', 'select-pane'):
            pass
        else:
            self.other.append(args)  # e.g. respawn-pane after a crash: recorded, never run
        return type('Done', (), {'stdout': out, 'stderr': '', 'returncode': code})()


# --- version 4 ------------------------------------------------------------------------------------------------------------

V4_KIND = {'brief': 'brief', 'task': 'task', 'request': 'work', 'plan': 'work', 'reply': 'work', 'result': 'work',
           'fyi': 'work', 'cancel': 'work', 'answer': 'answer', 'check-in': 'check-in', 'wake': 'check-in',
           'escalation': 'escalation', 'repair': 'repair', 'retry': 'retry'}
RETRY = {'rate_limit': (300, 900, 1800, 3600), 'transient': (60, 180, 600)}
NOT_STARTED = 45   # seconds after typing with no turn start: the delivery started no turn
HUMAN_QUIET = 300  # seconds after the human last wrote to an agent before the relay treats it as free of them
V4_CONTROLS = NEUTRAL_HOME + '/ai-memory/relay-controls/v4'  # a v4 relay pins <this>/<shape> at start


def v4_protocol():
    """(wb_relay.protocol, its controls, its notes) from the staged home's relay library: this checkout's code as it is
    installed, and the same wb_relay package the relay program imports. Looked up at each call, not kept: loading that
    program drops the package's modules (relay_loader), and a fault planted in a module (BrokenV4) must reach the
    modules the run uses."""
    folder = support.home() / '.local/share/workbench/lib'
    current = folder / 'current'
    lib = Path(os.path.realpath(current) if os.path.lexists(current) else folder)   # as agent-pair resolves it
    if str(lib) not in sys.path:
        sys.path.insert(0, str(lib))
    protocol = importlib.import_module('wb_relay.protocol')
    if not Path(protocol.__file__).resolve().is_relative_to(lib.resolve()):
        raise RuntimeError(f'conformance: wb_relay came from {protocol.__file__}, not the staged home')
    controls, notes = (importlib.import_module(f'wb_relay.protocol.{name}') for name in ('controls', 'notes'))
    return protocol, controls, notes


class V4Runtime(Engine):
    """The version-4 protocol (payload/agents/lib/wb_relay/protocol) behind a minimal in-memory runtime: it types each
    member's next delivery when the member is free, starts its turn (or not, as the agent behaves), reports turn ends,
    failures, compactions, the human's words and the time. Package E's real runtime binds the same calls to panes."""

    def __init__(self, shape):
        self.shape, self.name, self.shapes = shape, f'v4-{shape}', (shape,)

    def run(self, scenario):
        protocol, controls, notes = v4_protocol()
        self.notes, self.now, self.label = notes, 0.0, 'start'
        obs = self.obs = fmt.Observation(self.name, times={'start': 0.0})
        names, folder = dict(scenario.names or ()), f'{V4_CONTROLS}/{scenario.shape}'
        try:
            relay = self.relay = protocol.Relay(scenario.shape, names or None, scenario.protocol or protocol.PROTOCOL,
                                                folder=folder)
        except protocol.ProtocolError as error:
            obs.refused, obs.labels = str(error), list(scenario.labels)
            return obs
        st, topo = relay.state, relay.topo
        self.models = dict(scenario.models or ())
        briefs = {role: controls.brief(topo, role, st.members, NEUTRAL_HOME + '/project', NEUTRAL_BIN + ' status', folder)
                  for role in topo.order}
        self.record(relay.setup(briefs, scenario.task, 0.0))
        self.working = {role: None for role in topo.order}  # None, a delivery id, 'you' or 'auto'
        self.held = set()  # panes that look busy: nothing is selected or typed for them (v4 selects only when typing)
        self.modes = {role: 'takes' for role in topo.order}
        self.modes.update(dict(scenario.agents))
        self.attempted, self.heard, self.failures, self.seen = {}, {}, {}, {}
        self.pump()
        if scenario.ready:
            for role in topo.order:
                if isinstance(self.working[role], int):
                    self.end(role, 'READY')
                    self.pump()
        for index, event in enumerate(scenario.events):
            self.label = scenario.label_of(index)
            obs.labels.append(self.label)
            obs.times[self.label] = self.now
            self.apply(event)
            self.pump()
        self.observe()
        return obs

    # --- the stand-in runtime --------------------------------------------------------------------------------------------
    def busy(self):
        return {role: self.working[role] is not None or self.now - self.heard.get(role, -1e9) < HUMAN_QUIET
                for role in self.relay.topo.order}

    def pump(self):
        relay = self.relay
        for _ in range(60):
            moved = False
            self.record(relay.tick(self.now, self.busy()))
            for delivery, at in list(self.attempted.items()):
                if self.now - at >= NOT_STARTED:
                    del self.attempted[delivery]
                    self.record(relay.delivery_not_started(delivery, self.now))
                    moved = True
            for role in relay.topo.order:
                if self.working[role] is not None or role in self.held \
                        or any(relay.state.deliveries[d].to == role for d in self.attempted):
                    continue
                delivery = relay.next_delivery(role, self.now, big=self.notes.is_big(self.models.get(role)))
                if delivery is None:
                    continue
                moved = True
                self.typed(delivery)
                mode = self.modes[role]
                if mode == 'unreachable':
                    self.attempted[delivery.id] = self.now
                    continue
                self.start(role, delivery.id)
                if mode.startswith('auto:'):
                    self.end(role, mode[5:])
                elif mode.startswith('fails:'):
                    self.fail(role, mode[6:])
            if not moved:
                break

    def typed(self, delivery):
        st = self.relay.state
        messages = [st.messages[i] for i in delivery.messages]
        blocks = tuple((m.sender, V4_KIND.get(m.kind, 'notice'), self.notes.bracket(st, m) + '\n\n' + m.body) for m in messages)
        first = next((b for b in blocks if b[0] != 'relay'), blocks[0])
        row = fmt.Delivery(len(self.obs.deliveries) + 1, delivery.to, delivery.text, first[0], blocks[0][1], self.label,
                           self.now, holds_named=delivery.holds, engine_id=delivery.id, blocks=blocks if len(blocks) > 1 else ())
        self.obs.deliveries.append(row)
        self.seen[delivery.id] = row
        for message, (_, _, text) in zip(messages, blocks):
            item = st.items.get(message.about) if message.about else None
            # The ladder's rungs: its check-ins, and its notes to a lead about the item's holder (a loop notice is about
            # two agents, a note about a message that started no turn names no item).
            if item and (message.kind == 'check-in' or (message.kind == 'escalation' and message.what == f'about the {item.holder}')):
                self.obs.rungs.append({'label': self.label, 'item': item.number, 'to': delivery.to, 'text': text})

    def start(self, role, delivery):
        self.attempted.pop(delivery, None)
        self.relay.delivery_started(delivery, self.now)
        self.seen[delivery].confirmed = True
        self.working[role] = delivery

    def end(self, role, text):
        running = self.working[role]
        origin = running if running in ('you', 'auto') else 'relay'
        delivery = running if isinstance(running, int) else None
        self.working[role] = None
        self.record(self.relay.turn_ended(role, text, self.now, origin=origin, delivery=delivery))
        if delivery is not None and self.relay.state.deliveries[delivery].state == 'answered':
            self.seen[delivery].settled_by = self.label
        self.failures.pop(role, None)

    def fail(self, role, error):
        running = self.working[role]
        count = self.failures[role] = self.failures.get(role, 0) + 1
        waits = RETRY.get(error, ())
        retry_at = self.now + waits[min(count, len(waits)) - 1] if waits else None
        self.working[role] = None
        self.record(self.relay.turn_failed(role, self.now, error, delivery=running if isinstance(running, int) else None,
                                           retry_at=retry_at))

    def apply(self, event):
        relay, role = self.relay, getattr(event, 'role', None)
        if isinstance(event, fmt.Reply):
            if self.working[role] is None:
                waiting = [d for d in self.attempted if relay.state.deliveries[d].to == role]
                if not waiting:
                    raise ScenarioError(f'{self.label}: the {role} has no running turn to end')
                self.start(role, waiting[0])
            self.end(role, event.text and self.fill(event.text))
        elif isinstance(event, fmt.OwnTurn):
            if self.working[role] is not None:
                raise ScenarioError(f'{self.label}: the {role} is busy; its own turn cannot start')
            self.working[role] = 'auto'
            if event.text is not None:
                self.end(role, self.fill(event.text))
        elif isinstance(event, fmt.Human):
            # The human's input is always taken. It starts the human's own turn: a relay turn still running is over
            # without its answer, and a typed delivery whose turn never started stays unsure (the protocol decides).
            self.obs.hidden.append({'label': self.label, 'role': role, 'line': relay.human_line(role)})
            self.record(relay.human_typed(role, event.typed, self.now, self.busy()))
            for delivery in [d for d in self.attempted if relay.state.deliveries[d].state != 'attempted']:
                del self.attempted[delivery]
            self.heard[role], self.working[role] = self.now, 'you'
            if event.reply is not None:
                self.end(role, self.fill(event.reply))
        elif isinstance(event, fmt.Fail):
            if self.working[role] is None:
                raise ScenarioError(f'{self.label}: the {role} has no running turn to fail')
            self.fail(role, event.error)
        elif isinstance(event, fmt.Compact):
            self.record(relay.compacted(role, self.now, mid_turn=self.working[role] is not None))
        elif isinstance(event, fmt.Tick):
            for _ in range(int(round(event.minutes * 2))):
                self.now += 30
                self.pump()
        elif isinstance(event, fmt.Answer):
            question = None
            if event.question and event.question.startswith('id:'):
                question = int(event.question[3:])
            elif event.question:
                question = next((q.id for q in relay.state.questions.values() if event.question in q.text), None)
            self.record(relay.answer(event.text, self.now, question))
        elif isinstance(event, fmt.Behave) and event.mode == 'held':
            self.held.add(role)
        elif isinstance(event, fmt.Behave):
            self.held.discard(role)
            self.modes[role] = event.mode
        else:
            raise ScenarioError(f'unknown event {event!r}')

    def fill(self, text):
        if '{#' not in text:
            return text
        self.observe()
        filled = self.obs.resolve(text)
        if '#?' in filled:
            raise ScenarioError(f'{self.label}: no work item holds the marker in {text!r}')
        return filled

    def record(self, effects):
        for effect in effects or ():
            row = {'label': self.label, 'role': effect.role, 'what': effect.what, 'why': effect.detail}
            self.obs.outcomes.append(row)
            if effect.what == 'alert':
                self.obs.alerts.append({'label': self.label, 'at': self.now, 'title': 'Agent relay', 'body': effect.detail})
                if effect.item and 'has not moved' in effect.detail:  # the ladder's last rung: the human
                    self.obs.rungs.append({'label': self.label, 'item': effect.item, 'to': 'human', 'text': effect.detail})
            if effect.tone == 'problem' or effect.what == 'alert':
                self.obs.strip.append({'label': self.label, 'at': self.now, 'text': f'{effect.what}: the {effect.role}',
                                       'tone': 'problem', 'detail': effect.detail})

    def observe(self):
        st, obs = self.relay.state, self.obs
        obs.work = [{'number': i.number, 'kind': i.kind, 'issuer': i.issuer, 'holder': i.holder, 'state': i.state,
                     'body': i.body} for i in sorted(st.items.values(), key=lambda i: i.number)]
        obs.questions = [{'id': q.id, 'role': q.role, 'text': q.text, 'state': q.state, 'answer': q.answer}
                         for q in st.questions.values()]
        obs.notes = [{'label': '', 'role': role, 'text': text} for _, role, _, text in st.notes]
        obs.drafts = [{'role': d['role'], 'text': d['text']} for d in self.relay.drafts(state='open')]
        obs.life = {'setup': 'running'}.get(st.life, st.life)


RUNTIME_ENGINES = HERE / 'engines_runtime.py'   # the real version-4 runtime's adapters, when that file exists


def engines():
    """Every engine the suite runs: version 4 behind the stand-in runtime (one per topology it runs), then the engines of RUNTIME_ENGINES (its engines() list), when that file exists. An error in that file
    fails the suite: it is imported, never skipped."""
    found = [V4Runtime('pair'), V4Runtime('four'), V4Runtime('lead-worker-checker')]
    if RUNTIME_ENGINES.exists():
        found += importlib.import_module(RUNTIME_ENGINES.stem).engines()
    return found
