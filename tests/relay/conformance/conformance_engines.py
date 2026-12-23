"""The engines a scenario runs against, behind one interface (Engine). Today: the legacy runtime, once per shape (the
pair's PairPolicy and the four-agent FourRoute3 with its v3 journal), driven in-process. A new engine (v4) plugs in
by subclassing Engine and adding an instance to engines().

The legacy adapter drives the real runtime class (Relay in agent-pair, from the staged home) through the same entry
points its hooks use: prompt() when a turn starts, reply() when it ends, failed(), session_start(), the controls, and
the timers and delivery of one loop step. Nothing reaches tmux, a screen, a process or the power button: tmux is a
transport stand-in that records what is typed into each pane, the clock is fake, and every other way out raises.
The screen watchdog (stall detection) is not driven: a running turn runs until the scenario ends it."""
import atexit
import importlib
import json
import os
import re
import shutil
import sys
import tempfile
import time as real_time
import uuid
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


def legacy_modules():
    """(agent-pair, {'words', 'policy', 'controls'}) from the staged home, loaded once per process. Its state, job
    claims and reference files go to a scratch folder; the program path in its texts is the neutral one."""
    if 'ap' in _LOADED:
        return _LOADED['ap'], _LOADED['v3']
    home = support.home()
    folder = scratch()
    for name in KNOBS:
        os.environ.pop(name, None)
    os.environ.update(AGENT_PAIR_BIN=NEUTRAL_BIN, AGENT_PAIR_STATE=str(folder / 'state'),
                      AGENT_PAIR_CLAIMS=str(folder / 'claims'), AGENT_PAIR_CONTROLS=str(folder / 'relay-controls'),
                      AGENT_PAIR_V3=str(home / '.local/share/agent-pair/v3'))
    # Read and replaced where each name is defined, in agent-pair or its package (relay_loader).
    ap = relay_loader.load(home / '.local/bin/agent-pair', 'agent_pair_conformance')
    for name in ('tmux', 'run', 'spawn', 'dialog', 'own_dialog', 'option', 'set_shutdown', 'set_shutdown_due', 'pane_info',
                 'window_panes', 'screen_print', 'process_table', 'attach'):
        setattr(ap, name, _refuse(name))
    ap.notify = lambda *args, **kwargs: None
    ap.print = lambda *args, **kwargs: None
    ap.shutdown_plan = lambda: {'on': False}
    ap.folder_state = lambda folder: 'unchanged'  # git is not run: the project folder never changes in a scenario
    v3 = {name: ap.four3(name) for name in ('words', 'policy', 'controls')}
    staged = (home / '.local/share/agent-pair/v3').resolve()
    for name, module in v3.items():
        if Path(module.__file__).resolve().parent != staged:
            raise RuntimeError(f'conformance: v3 {name} came from {module.__file__}, not the staged home')
    _LOADED.update(ap=ap, v3=v3)
    return ap, v3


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
    (None: it can). legacy: today's code, for which a scenario's legacy_observed checks also run. shapes and reads:
    the topologies it runs and, per topology, the vocabularies of agent text it reads (conformance_format.VOCABULARIES)."""
    name = ''
    legacy = False
    reads = {}

    def skip_reason(self, scenario):
        if scenario.shape not in self.reads:
            return f'{self.name} does not run the {scenario.shape} shape'
        if scenario.vocabulary not in self.reads[scenario.shape]:
            return f'{self.name} reads {" or ".join(self.reads[scenario.shape])} words for the {scenario.shape}, ' \
                   f'not {scenario.vocabulary} ones'
        return None

    def run(self, scenario):
        raise NotImplementedError


# --- the legacy runtime ----------------------------------------------------------------------------------------------

DEFAULT_NAMES = {'pair': ('orchestrator', 'coder'), 'four': ('orchestrator', 'researcher', 'auditor', 'coder')}
FOUR_KIND = {'request': 'work', 'plan': 'work', 'reply': 'work', 'result': 'work', 'fyi': 'work', 'cancel': 'work',
             'task': 'task', 'probe': 'check-in', 'wake': 'check-in', 'lead': 'escalation', 'alarm': 'escalation',
             'repair': 'repair', 'answer': 'answer', 'info': 'notice', 'away': 'notice', 'resume': 'notice',
             'checkpoint-ask': 'notice', 'confirm-result': 'notice', 'confirm-handoff': 'notice', 'confirm-done': 'notice',
             'farewell': 'notice'}
PAIR_KIND = {'instruction': 'work', 'report': 'work', 'update': 'work', 'note': 'notice', 'answer': 'answer'}
PAIR_SENDER = {'instruction': 'orchestrator', 'report': 'coder', 'update': 'coder', 'answer': 'human'}
AUTOMATIC_NOTICE = '<task-notification>A background job finished.</task-notification>'


def nudge_kind(text):
    """A runtime note's neutral kind, read from the runtime's own wording."""
    if text.startswith('(Relay note: your last turn stopped on an error'):
        return 'retry'
    if text.startswith('(Relay check-in'):
        return 'check-in'
    if text.startswith('(Relay reminder'):
        return 'reminder'
    return 'notice'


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


class LegacyRuntime(Engine):
    """Today's relay: the runtime class Relay with PairPolicy (shape 'pair') or FourRoute3 and the v3 journal (shape
    'four', protocol 3), loaded from the staged home."""
    legacy = True

    def __init__(self, shape):
        self.shape = shape
        self.name = {'pair': 'legacy-pair', 'four': 'legacy-four-v3'}[shape]
        self.reads = {'pair': {'pair': ('plain',)}, 'four': {'four': ('addressed',)}}[shape]

    # --- building the relay --------------------------------------------------------------------------------------------
    def config(self, scenario, folder, relay_id):
        ap = self.ap
        roles = DEFAULT_NAMES[self.shape]
        names = dict(scenario.names or ())
        models = dict(scenario.models or ())
        config = {'id': relay_id, 'shape': self.shape, 'order': list(roles), 'folder': str(folder), 'task': scenario.task,
                  'joined': True, 'shutdown': False, 'session': '$0', 'roles': {}, 'setup': {},
                  'panes': {role: f'%{i}' for i, role in enumerate(roles, 1)}}
        if self.shape == 'four':
            config['protocol'] = scenario.protocol or 3
        for i, role in enumerate(roles, 1):
            name = names.get(role, f'Agent {i}')
            config['roles'][role] = {'agent': 'claude', 'model': models.get(role, ''), 'effort': '', 'label': 'Claude · ' + name,
                                     'name': name, 'attached': True, 'token': f'{relay_id}:{role}', 'old_name': name,
                                     'handshake': self.shape == 'pair' and role == 'orchestrator' and not scenario.task,
                                     'hooked': True}
        for role in roles:
            try:
                config['setup'][role] = ap.setup_text(config, role, config['task'] if self.shape == 'pair' else '')
            except ValueError:   # rules this program refuses to run: a saved relay's own briefs are never typed
                break
        return config

    def start(self, scenario):
        self.ap, self.v3 = legacy_modules()
        ap = self.ap
        self.clock = FakeClock()
        relay_id = '20260101-000000-' + uuid.uuid4().hex[:6]
        base = scratch() / relay_id
        folder = base / 'project'
        directory = base / 'relay'
        folder.mkdir(parents=True)
        (directory / 'events').mkdir(parents=True)
        self.obs = fmt.Observation(self.name)
        self.label = 'start'
        self.obs.times['start'] = 0.0
        config = self.config(scenario, folder, relay_id)
        (directory / 'config.json').write_text(json.dumps(config))
        self.transport = Transport(config['panes'])
        ap.tmux = self.transport.tmux
        ap.time = self.clock
        self.held = set()  # roles whose pane looks busy: the runtime selects mail for them but types nothing
        ap.screen_busy = lambda pane: self.transport.roles.get(pane) in self.held
        ap.notify = lambda title, body='': self.obs.alerts.append({'label': self.label, 'at': self.now(), 'title': title, 'body': body})
        journal = self.v3['policy'].Relay4
        self.v3['policy'].Relay4 = lambda path, members=None, now=None, readonly=False: journal(
            path, members, now=self.clock.time, readonly=readonly)
        try:
            self.relay = ap.Relay(directory)
        except ValueError as error:
            self.obs.refused = str(error)
            return False
        finally:
            self.v3['policy'].Relay4 = journal
        relay = self.relay
        self.journal = getattr(relay.policy, 'journal', None)
        relay.side = {role: 'idle' for role in relay.members}  # Joined agents at their prompt, ready for the brief.
        said = relay.say

        def say(text, tone='', detail='', message='', for_you=False):
            self.obs.strip.append({'label': self.label, 'at': self.now(), 'text': text, 'tone': tone, 'detail': detail})
            self.pair_outcome(text, tone, detail)
            return said(text, tone, detail, message, for_you)
        relay.say = say
        noted = relay.note

        def note(role, notes):
            for text in notes:
                self.obs.notes.append({'label': self.label, 'role': role, 'text': text})
            return noted(role, notes)
        relay.note = note
        if self.journal is not None:
            told = relay.policy.tell

            def tell(role, outcomes, text, origin='relay'):
                for outcome in outcomes:
                    self.obs.outcomes.append({'label': self.label, 'role': role, 'what': outcome['what'],
                                              'why': str(outcome.get('why') or outcome.get('held') or '')})
                return told(role, outcomes, text, origin)
            relay.policy.tell = tell
        self.modes = {role: 'takes' for role in relay.members}
        self.modes.update(dict(scenario.agents))
        self.seen_pending = {}
        self.by_id = {}          # engine id -> deliveries
        self.rounds = {}         # pair: round -> instruction text
        return True

    def now(self):
        return self.clock.time() - START

    # --- what the pair says, read as outcomes ----------------------------------------------------------------------------
    PAIR_LINES = (('Held the orchestrator', 'held'), ('answered you', 'private'), ('asks you a question', 'question'),
                  ('is waiting', 'waiting'), ('Finished', 'done'), ('cannot go on without you', 'stuck'),
                  ('waits for the coder', 'waiting'), ('Holding the orchestrator', 'held'))

    def pair_outcome(self, text, tone, detail):
        if self.shape != 'pair':
            return
        for start, what in self.PAIR_LINES:
            if start in text:
                role = 'coder' if text.startswith('The coder') else 'orchestrator'
                self.obs.outcomes.append({'label': self.label, 'role': role, 'what': what, 'why': detail})
                return

    # --- one loop step without hook files or controls --------------------------------------------------------------------
    def pump(self):
        relay = self.relay
        for _ in range(60):
            if relay.status['mode'] == 'stopped':
                break
            relay.retries()
            relay.restarts()
            relay.policy.early_timers()
            relay.foreign_check()
            relay.checkins()
            relay.policy.late_timers()
            relay.deliver()
            relay.pause_reminder()
            relay.sync_shutdown()
            relay.away()
            relay.stuck_check()
            relay.save()
            if not self.take_deliveries():
                break

    def take_deliveries(self):
        """Register what deliver() typed, then let each receiver behave as its mode says. True when anything moved."""
        relay, moved = self.relay, False
        for role, pending in list(relay.pending.items()):
            if self.seen_pending.get(role) is pending:
                continue
            self.seen_pending[role] = pending
            moved = True
            self.record(role, pending)
            mode = self.modes.get(role, 'takes')
            if mode == 'unreachable':
                continue
            self.start_turn(role)
            if mode.startswith('auto:'):
                relay.reply(role, mode[5:])
            elif mode.startswith('fails:'):
                relay.failed(role, mode[6:])
        return moved

    def record(self, role, pending):
        item, text = pending['item'], pending['text']
        kind, sender, engine_id = item['kind'], 'relay', None
        if kind == 'setup':
            neutral = 'brief'
        elif kind == 'nudge':
            neutral = nudge_kind(item['text'])
        elif kind == 'message':
            message = self.journal.message(item['id'])
            neutral, sender, engine_id = FOUR_KIND.get(message['kind'], 'notice'), message['sender'], item['id']
            # The ladder's rungs: its check-ins (probe) and its notes to a lead that the holder has not moved (lead
            # notes about a message that started no turn are not rungs).
            if message['kind'] == 'probe' or (message['kind'] == 'lead' and 'has not moved on' in message['body']):
                self.obs.rungs.append({'label': self.label, 'item': message['request'], 'to': role, 'text': text})
        else:
            neutral, sender = PAIR_KIND.get(kind, 'notice'), PAIR_SENDER.get(kind, 'relay')
            if kind == 'instruction':
                engine_id = ('round', item.get('round'))
                self.rounds.setdefault(item.get('round'), item['text'])
        delivery = fmt.Delivery(len(self.obs.deliveries) + 1, role, text, sender, neutral, self.label, self.now(),
                                holds_named=self.holds_named(text), engine_id=engine_id)
        self.obs.deliveries.append(delivery)
        self.by_id.setdefault(engine_id, []).append(delivery)

    def holds_named(self, text):
        """The work numbers the relay's reminder in this text says the receiver holds; None without one."""
        if self.shape == 'four':
            found = re.search(r'You hold: ([^.)]*)', text)
            return tuple(int(n) for n in re.findall(r'#(\d+)', found[1])) if found else None
        found = re.findall(r'your report on round (\d+)', text)
        return tuple(int(n) for n in found) if found else None

    def start_turn(self, role):
        relay = self.relay
        pending = relay.pending.get(role)
        if pending is None:
            return
        relay.prompt(role, pending['text'])
        for delivery in reversed(self.obs.deliveries):
            if delivery.to == role:
                delivery.confirmed = True
                break

    # --- events --------------------------------------------------------------------------------------------------------
    def fill(self, text):
        """An agent naming a request by number: '{#MARK-A}' -> '#12', from the engine's work items now."""
        if text is None or '{#' not in text:
            return text
        self.observe_work()
        filled = self.obs.resolve(text)
        if '#?' in filled:
            raise ScenarioError(f'{self.label}: no work item holds the marker in {text!r}')
        return filled

    def apply(self, event):
        relay = self.relay
        if isinstance(event, (fmt.Reply, fmt.OwnTurn)):
            role = event.role
            if isinstance(event, fmt.OwnTurn):
                if relay.side[role] == 'working' or role in relay.pending:
                    raise ScenarioError(f'{self.label}: the {role} is busy; its own turn cannot start')
                relay.prompt(role, AUTOMATIC_NOTICE)
                if event.text is None:
                    return
            elif role in relay.pending:
                self.start_turn(role)
            if relay.side[role] != 'working':
                raise ScenarioError(f'{self.label}: the {role} has no running turn to end')
            relay.reply(role, self.fill(event.text))
        elif isinstance(event, fmt.Human):
            relay.save()
            self.obs.hidden.append({'label': self.label, 'role': event.role,
                                    'line': self.ap.human_context(relay.dir, event.role, event.typed)})
            relay.prompt(event.role, event.typed, {})
            if event.reply is not None:
                relay.reply(event.role, self.fill(event.reply))
        elif isinstance(event, fmt.Fail):
            if relay.side[event.role] != 'working':
                raise ScenarioError(f'{self.label}: the {event.role} has no running turn to fail')
            relay.failed(event.role, event.error)
        elif isinstance(event, fmt.Compact):
            relay.session_start(event.role, 'compact')
        elif isinstance(event, fmt.Tick):
            for _ in range(int(round(event.minutes * 2))):
                self.clock.advance(30)
                self.pump()
        elif isinstance(event, fmt.Answer):
            data = {'text': event.text}
            if self.journal is not None and event.question:
                if event.question.startswith('id:'):
                    data['question'] = int(event.question[3:])
                else:
                    found = [q['id'] for q in self.journal.rows('SELECT * FROM questions ORDER BY id') if event.question in q['text']]
                    data['question'] = found[0] if found else None
            relay.event_id = f'control:{self.label}'
            relay.apply_control('answer', data)
        elif isinstance(event, fmt.Behave) and event.mode == 'held':
            self.held.add(event.role)
        elif isinstance(event, fmt.Behave):
            self.held.discard(event.role)
            self.modes[event.role] = event.mode
        else:
            raise ScenarioError(f'unknown event {event!r}')

    # --- after each event: who answered what ----------------------------------------------------------------------------
    def snapshot(self):
        if self.journal is not None:
            return {row['id']: row['state'] for row in self.journal.rows('SELECT id, state FROM messages')}
        return {'open_round': self.relay.status.get('open_round')}

    def settle(self, before):
        after = self.snapshot()
        if self.journal is not None:
            for message_id, state in after.items():
                if state == 'done' and before.get(message_id) != 'done':
                    for delivery in self.by_id.get(message_id, []):
                        delivery.settled_by = delivery.settled_by or self.label
        else:
            old, new = before.get('open_round'), after.get('open_round')
            if old and new != old:
                for delivery in self.by_id.get(('round', old), []):
                    delivery.settled_by = delivery.settled_by or self.label

    def note_selected(self):
        """Today's runtime selects ahead: a member's next message sits in its queue before it is typed."""
        self.obs.selects_ahead = True
        for role in self.relay.members:
            for item in self.relay.queue[role]:
                if item['kind'] not in ('setup', 'nudge'):
                    self.obs.selected.append({'label': self.label, 'role': role, 'text': item['text']})

    # --- the run ---------------------------------------------------------------------------------------------------------
    def run(self, scenario):
        if not self.start(scenario):
            self.obs.labels = list(scenario.labels)
            return self.obs
        self.pump()
        if scenario.ready:
            self.answer_briefs()
        for index, event in enumerate(scenario.events):
            self.label = scenario.label_of(index)
            self.obs.labels.append(self.label)
            self.obs.times[self.label] = self.now()
            before = self.snapshot()
            self.apply(event)
            self.pump()
            self.settle(before)
            self.note_selected()
        self.observe()
        if self.journal is not None:
            self.journal.db.close()
        # The privacy checks read deliveries: every text typed into a pane must be one of them.
        typed = [(d.to, d.text) for d in self.obs.deliveries]
        if words(typed) != words(self.transport.pasted):
            raise ScenarioError(f'{len(self.transport.pasted)} texts were pasted, {len(typed)} recorded as deliveries')
        return self.obs

    def answer_briefs(self):
        """Each member that still owes its READY answers its brief with it (a pair's orchestrator given the task in its
        brief answers with its first instruction instead, so the scenario's first reply is that)."""
        relay = self.relay
        for role in relay.members:
            if not relay.status.get(role + '_ready') and relay.side.get(role) == 'working':
                relay.reply(role, 'READY')
                self.pump()

    def observe_work(self):
        relay, obs = self.relay, self.obs
        if self.journal is not None:
            obs.work = [{'number': r['id'], 'kind': r['kind'], 'issuer': r['issuer'], 'holder': r['holder'],
                         'state': r['state'], 'body': r['body']} for r in self.journal.rows('SELECT * FROM requests ORDER BY id')]
        else:
            open_round = relay.status.get('open_round')
            obs.work = [{'number': n, 'kind': 'round', 'issuer': 'orchestrator', 'holder': 'coder',
                         'state': 'open' if n == open_round else 'closed', 'body': text} for n, text in sorted(self.rounds.items())]

    def observe(self):
        relay, obs = self.relay, self.obs
        self.observe_work()
        if self.journal is not None:
            obs.questions = [{'id': q['id'], 'role': q['role'], 'text': q['text'], 'state': q['state'], 'answer': q['answer']}
                             for q in self.journal.rows('SELECT * FROM questions ORDER BY id')]
            obs.life = {'setup': 'running'}.get(self.journal.get('life'), self.journal.get('life'))
        else:
            question = relay.status.get('question')
            obs.questions = [{'id': 1, 'role': 'orchestrator', 'text': question['text'], 'state': 'open', 'answer': None}] if question else []
            obs.life = relay.status['mode']
        obs.drafts = self.drafts()

    def drafts(self):
        """The held replies the engine keeps as unresolved, read from the engine itself: a policy or journal with
        drafts(state='open') -> [{'role', 'text'}] answers; one without it keeps no such state (None). Never filled in
        here, so a legacy engine that gains the state is judged by it."""
        for owner in (self.journal, self.relay.policy):
            reader = getattr(owner, 'drafts', None)
            if callable(reader):
                return [{'role': d['role'], 'text': d['text']} for d in reader(state='open')]
        return None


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
    installed, and the same wb_relay package the legacy engine's program imports. Looked up at each call, not kept:
    loading the legacy program drops the package's modules (relay_loader), and a fault planted in a module (BrokenV4)
    must reach the modules the run uses."""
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
    legacy = False

    def __init__(self, shape):
        self.shape, self.name = shape, f'v4-{shape}'
        self.reads = {shape: ('addressed',)}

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
    """Every engine the suite runs: today's (one per shape), version 4 behind the stand-in runtime (one per topology
    it runs), then the engines of RUNTIME_ENGINES (its engines() list), when that file exists. An error in that file
    fails the suite: it is imported, never skipped."""
    found = [LegacyRuntime('pair'), LegacyRuntime('four'), V4Runtime('pair'), V4Runtime('four'),
             V4Runtime('lead-worker-checker')]
    if RUNTIME_ENGINES.exists():
        found += importlib.import_module(RUNTIME_ENGINES.stem).engines()
    return found
