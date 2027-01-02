"""What the version 4 runtime tests share: the staged agent-pair with the version 4 adapter registered for this
process, and a Team that runs one relay of either shape in-process.

The relay is the real runtime (Relay) with Route4 and its journal, in a scratch folder. tmux is a stand-in that
records what is typed into each pane; hook events are written as event files and applied by the relay's own step;
the clock is fake and moves only when told. Nothing reaches a screen, a process, the desktop or the power button."""
import json
import os
from pathlib import Path
import shutil
import sys
import tempfile
import time as real_time
import uuid

HERE = Path(__file__).resolve().parent
TESTS = HERE.parents[1]
for path in (TESTS, HERE):
    if str(path) not in sys.path:
        sys.path.insert(0, str(path))
import support  # noqa: E402
from relay.fake_screen import FakeScreen  # noqa: E402
from relay.legacy_split import relay_loader  # noqa: E402

START = 1_800_000_000.0
ROLES = {'pair': ('orchestrator', 'coder'), 'three': ('orchestrator', 'researcher', 'coder'), 'four': ('orchestrator', 'researcher', 'auditor', 'coder')}


def stage_or_rerun():
    """The staged home; run outside one, support.home() stages it and runs this command again inside it."""
    try:
        return support.home()
    except SystemExit as done:
        sys.stdout.flush()
        sys.stderr.flush()
        os._exit(done.code if isinstance(done.code, int) else 1)


def ending(plan):
    """The stand-in for shutdown.end_shutdown over a switch held in the dict plan."""
    def end(since, by='', reason=''):
        if not plan['on'] or plan.get('since') != since:
            return False
        plan.update(on=False, reason=reason, due=None)
        return True
    return end


def load(name='agent_pair_v4_runtime'):
    """A fresh agent-pair from the staged home, with ('pair', 4), ('three', 4) and ('four', 4) mapped to Route4 in this process (the
    shipped dispatch table gains them at integration)."""
    home = support.home()
    pair = relay_loader.load(home / '.local/bin/agent-pair', name)
    dispatch = sys.modules['wb_relay.dispatch']
    from wb_relay.runtime.adapter import Route4
    dispatch.POLICIES[('pair', 4)] = dispatch.POLICIES[('three', 4)] = dispatch.POLICIES[('four', 4)] = Route4
    return pair


class Clock:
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

    def strftime(self, fmt, when=None):
        return real_time.strftime(fmt, real_time.gmtime(self.wall) if when is None else when)

    def sleep(self, seconds):
        pass

    def advance(self, seconds):
        self.wall += seconds
        self.mono += seconds


class Transport:
    """tmux as far as the relay uses it: pastes are recorded per pane, keys too; nothing runs."""

    def __init__(self, panes):
        self.roles = {pane: role for role, pane in panes.items()}
        self.buffers, self.pasted, self.keys, self.other = {}, [], [], []
        self.fail_paste = None   # an exception to raise on the next paste

    def tmux(self, *args, check=True, **kwargs):
        out = ''
        if args[0] == 'load-buffer':
            self.buffers[args[args.index('-b') + 1]] = kwargs.get('input', '')
        elif args[0] == 'paste-buffer':
            if self.fail_paste:
                failure, self.fail_paste = self.fail_paste, None
                raise failure
            buffer, pane = args[args.index('-b') + 1], args[args.index('-t') + 1]
            self.pasted.append((self.roles.get(pane, pane), self.buffers.pop(buffer, '')))
        elif args[0] == 'send-keys':
            self.keys.append((self.roles.get(args[args.index('-t') + 1]), args[-1]))
        elif args[0] == 'display-message':
            out = 'claude' if '#{pane_current_command}' in args else args[args.index('-t') + 1] if '-t' in args else ''
        else:
            self.other.append(args)   # e.g. respawn-pane after a crash: recorded, never run
        return type('Done', (), {'stdout': out, 'stderr': '', 'returncode': 0})()


class Team:
    """One version 4 relay of a shape, joined agents in panes %1..%n. hook() writes an event file as a member's hook
    does; step() runs one loop step of the relay (its own step: controls, events, timers, delivery, status)."""

    def __init__(self, test, shape='pair', task='Build the loader.', agents=None, pair=None, folder=None, rules=None,
                 size=None):
        """rules: the revision of version 4's rules its config names; None: the revision its tests were written for
        (2 for the pair and the four, 3 for the three), every newer case naming 4 itself. size: each pane's (width,
        height)."""
        self.test, self.shape, self.roles = test, shape, ROLES[shape]
        self.rules = rules
        self.agents = {role: (agents or {}).get(role, 'claude') for role in self.roles}
        if folder is None:
            folder = Path(tempfile.mkdtemp(prefix='v4-runtime-'))
            test.addCleanup(shutil.rmtree, folder, ignore_errors=True)
        self.base = Path(folder)
        self.clock = Clock()
        self.busy = set()          # panes whose screen shows a running turn
        self.notified = []
        for key, value in {'AGENT_PAIR_STATE': self.base / 'state', 'AGENT_PAIR_CLAIMS': self.base / 'claims'}.items():
            os.environ[key] = str(value)
        self.pair = pair or load()
        self.screen = FakeScreen(*size or ()).install(self.pair)   # fresh screens for each team, kept across a relay restart
        self.directory = self.base / 'relay'
        if not (self.directory / 'config.json').exists():
            self.write_config(task)
        self.open()

    def write_config(self, task):
        rid = '20260101-000000-' + uuid.uuid4().hex[:6]
        (self.directory / 'events' / 'done').mkdir(parents=True)   # the relay's loop() makes it; step() does not
        (self.base / 'project').mkdir(exist_ok=True)
        # the pair and the four run here under revision 2, as their tests were written; the three exists only from 3
        rules = self.rules or (3 if self.shape == 'three' else 2)
        config = {'id': rid, 'shape': self.shape, 'protocol': 4, 'v4_rules': rules, 'order': list(self.roles),
                  'folder': str(self.base / 'project'),
                  'task': task, 'joined': True, 'shutdown': False, 'session': '$0', 'roles': {}, 'setup': {},
                  'panes': {role: f'%{i}' for i, role in enumerate(self.roles, 1)},
                  'controls': str(self.base / 'relay-controls' / 'v4' / self.shape)}
        for i, role in enumerate(self.roles, 1):
            agent = self.agents[role]
            config['roles'][role] = {'agent': agent, 'model': '', 'effort': '', 'label': f'{agent.title()} · Agent {i}',
                                     'name': f'Agent {i}', 'attached': True, 'token': f'{rid}:{role}', 'old_name': '',
                                     'handshake': False, 'hooked': agent == 'claude'}
        (self.directory / 'config.json').write_text(json.dumps(config))

    def open(self, revived=False):
        """The relay process starting (again) on its folder; revived: as the Workspace reopens it after its window
        closed (status 'restored', agents restarted)."""
        pair = self.pair
        if revived:
            status = json.loads((self.directory / 'status.json').read_text())
            status.update(mode='paused', reason='by you', restored=self.clock.time())
            (self.directory / 'status.json').write_text(json.dumps(status))
        config = json.loads((self.directory / 'config.json').read_text())
        before = getattr(self, 'transport', None)
        self.transport = Transport(config['panes'])
        if before is not None:
            self.transport.pasted = before.pasted   # what reached the panes before the relay process started again
        pair.tmux = self.transport.tmux
        pair.time = self.clock
        pair.screen_busy = lambda pane: self.transport.roles.get(pane) in self.busy
        pair.screen_print = lambda pane: 'still'
        pair.screen_error = lambda pane: ''
        pair.notify = lambda title, body='': self.notified.append((title, body))
        pair.print = lambda *args, **kwargs: None
        pair.option = lambda *args, **kwargs: None
        pair.shutdown_plan = lambda: {'on': False}
        pair.pane_info = lambda pane: {'pane_current_command': 'claude', 'pane_id': pane, '@name': '', 'pane_title': ''}
        pair.running_agent = lambda info: 'claude'
        pair.memory_available = lambda: None   # a crash restart never waits on this machine's memory in a test
        self.relay = pair.Relay(self.directory)
        self.route = self.relay.strategy
        self.test.addCleanup(self.route.journal.close)
        self.seen = len(self.transport.pasted) if before is None else self.seen

    def close(self):
        """The relay process ending (a crash, or the window closing): its journal lock goes with it."""
        self.route.journal.close()

    # --- the loop -------------------------------------------------------------------------------------------------------
    def step(self, times=1):
        for _ in range(times):
            self.relay.step(self.directory / 'events', self.directory / 'events' / 'done')

    def later(self, seconds, steps=1):
        self.clock.advance(seconds)
        self.step(steps)

    # --- what reached the panes -------------------------------------------------------------------------------------------
    def typed(self, role=None):
        found = [text for to, text in self.transport.pasted if role is None or to == role]
        return found

    def last(self, role):
        found = self.typed(role)
        return found[-1] if found else None

    def new(self, role=None):
        """What was typed since the last call (any pane, or one)."""
        fresh = self.transport.pasted[self.seen:]
        self.seen = len(self.transport.pasted)
        return [text for to, text in fresh if role is None or to == role]

    # --- the agents ---------------------------------------------------------------------------------------------------------
    def session(self, role):
        return f'session-{role}'

    def hook(self, role, name, **fields):
        """An event as the member's hook writes it (a fresh file name each time)."""
        data = {'hook_event_name': name, 'session_id': self.session(role), **fields}
        self.clock.advance(0.01)   # two real hook events never share their moment
        self.pair.write_event(self.directory, role, data)

    def take(self, role, text=None, **fields):
        """The member's turn starts with what was last typed to it (or text)."""
        self.hook(role, 'UserPromptSubmit', prompt=self.last(role) if text is None else text, **fields)
        self.step()

    def reply(self, role, text, **fields):
        self.hook(role, 'Stop', last_assistant_message=text, **fields)
        self.step()

    def ready(self):
        """Every member takes its brief and answers READY."""
        self.step()
        for role in self.roles:
            self.take(role)
            self.reply(role, 'READY')

    # --- what the relay holds ---------------------------------------------------------------------------------------------
    @property
    def state(self):
        return self.route.v4.state

    def item(self, marker):
        return next(i for i in self.state.items.values() if marker in i.body)

    def attempts(self, role=None):
        return [a for _, a in sorted(self.route.attempts.items()) if role is None or a['role'] == role]

    def strip(self):
        return (self.directory / 'relay.log').read_text() if (self.directory / 'relay.log').exists() else ''

    def status(self):
        return json.loads((self.directory / 'status.json').read_text())
