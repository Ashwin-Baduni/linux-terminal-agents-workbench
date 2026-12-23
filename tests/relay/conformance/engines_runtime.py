"""The real version-4 runtime as conformance engines, one per shape: engines() returns them, and
conformance_engines.engines() adds them to every run (this file's presence makes them required).

Each run builds the shared runtime (Relay from the staged agent-pair) on a relay folder saved with protocol 4, so the
policy is Route4 with its journal, exactly as a hook-started relay process gets it. tmux is the conformance transport
stand-in that records what is typed into each pane; the agents are its hooks' events, applied through the relay's own
entry point (Relay.handle) and its loop step: a delivery is received when the agent's next prompt carries the typed
text, a reply is that turn's end in the same session. The clock is fake; nothing reaches a screen or a process."""
import json
import sys
import uuid

import conformance_engines as ce
import conformance_format as fmt

AUTOMATIC_NOTICE = ce.AUTOMATIC_NOTICE


def runtime_modules():
    """The staged agent-pair (shared with the legacy engines) with ('pair', 4) and ('four', 4) mapped to Route4 in this
    process, as the shipped dispatch table maps them once integrated."""
    ap, _ = ce.legacy_modules()
    dispatch = sys.modules['wb_relay.dispatch']
    from wb_relay.runtime.adapter import Route4
    dispatch.POLICIES[('pair', 4)] = dispatch.POLICIES[('four', 4)] = Route4
    return ap


class RuntimeEngine(ce.Engine):
    """Route4 over the shared runtime, for one shape."""
    legacy = False

    def __init__(self, shape):
        self.shape, self.name = shape, f'v4-runtime-{shape}'
        self.reads = {shape: ('addressed',)}

    # --- building the relay --------------------------------------------------------------------------------------------
    def start(self, scenario):
        ap = self.ap = runtime_modules()
        self.clock = ce.FakeClock()
        roles = ce.DEFAULT_NAMES[self.shape]
        relay_id = '20260101-000000-' + uuid.uuid4().hex[:6]
        base = ce.scratch() / relay_id
        directory = base / 'relay'
        (directory / 'events' / 'done').mkdir(parents=True)
        (base / 'project').mkdir()
        names, models = dict(scenario.names or ()), dict(scenario.models or ())
        config = {'id': relay_id, 'shape': self.shape, 'protocol': scenario.protocol or 4, 'order': list(roles),
                  'folder': str(base / 'project'), 'task': scenario.task, 'joined': True, 'shutdown': False,
                  'session': '$0', 'roles': {}, 'setup': {}, 'panes': {role: f'%{i}' for i, role in enumerate(roles, 1)},
                  'controls': str(base / 'relay-controls' / 'v4' / self.shape)}
        for i, role in enumerate(roles, 1):
            name = names.get(role, f'Agent {i}')
            config['roles'][role] = {'agent': 'claude', 'model': models.get(role, ''), 'effort': '',
                                     'label': 'Claude · ' + name, 'name': name, 'attached': True,
                                     'token': f'{relay_id}:{role}', 'old_name': name, 'handshake': False, 'hooked': True}
        (directory / 'config.json').write_text(json.dumps(config))
        self.transport = ce.Transport(config['panes'])
        self.held = set()
        ap.tmux, ap.time = self.transport.tmux, self.clock
        ap.screen_busy = lambda pane: self.transport.roles.get(pane) in self.held
        ap.screen_print = lambda pane: 'still'
        ap.screen_error = lambda pane: ''
        ap.option = lambda *args, **kwargs: None
        ap.pane_info = lambda pane: {'pane_current_command': 'claude', 'pane_id': pane, '@name': '', 'pane_title': ''}
        ap.running_agent = lambda info: 'claude'
        ap.notify = lambda title, body='': self.obs.alerts.append({'label': self.label, 'at': self.now(), 'title': title,
                                                                   'body': body})
        try:
            self.relay = ap.Relay(directory)
        except ValueError as error:
            self.obs.refused = str(error)
            return False
        relay, route = self.relay, self.relay.strategy
        self.route = route
        said, applied = relay.say, route.apply

        def say(text, tone='', detail='', message='', for_you=False):
            self.obs.strip.append({'label': self.label, 'at': self.now(), 'text': text, 'tone': tone, 'detail': detail})
            return said(text, tone, detail, message, for_you)

        def apply(*args, **kwargs):
            outcome, now = applied(*args, **kwargs)
            for effect in outcome if now else ():
                self.obs.outcomes.append({'label': self.label, 'role': effect['role'], 'what': effect['what'],
                                          'why': effect['detail']})
                if effect['what'] == 'alert' and effect.get('item') and 'has not moved' in effect['detail']:
                    self.obs.rungs.append({'label': self.label, 'item': effect['item'], 'to': 'human', 'text': effect['detail']})
            return outcome, now
        relay.say, route.apply = say, apply
        self.modes = {role: 'takes' for role in relay.members}
        self.modes.update(dict(scenario.agents))
        self.recorded, self.rows = 0, {}
        return True

    def now(self):
        return self.clock.time() - ce.START

    # --- the agents' hooks -----------------------------------------------------------------------------------------------
    def hook(self, role, name, **fields):
        self.clock.ns += 1000   # each hook event at its own moment, as real ones are
        self.relay.handle({'hook_event_name': name, 'role': role, 'session_id': f'session-{role}',
                           'time': self.clock.time() + self.clock.ns / 1e9, **fields})

    def running(self, role):
        return role in self.route.rec['turns']

    def start_turn(self, role, text):
        self.hook(role, 'UserPromptSubmit', prompt=text)

    # --- the loop ------------------------------------------------------------------------------------------------------
    def pump(self):
        relay = self.relay
        for _ in range(60):
            if relay.status['mode'] == 'stopped':
                break
            relay.step(relay.dir / 'events', relay.dir / 'events' / 'done')
            if not self.take_deliveries():
                break

    def take_deliveries(self):
        """Record what was typed since the last look, then let each receiver behave as its mode says."""
        fresh = self.transport.pasted[self.recorded:]
        self.recorded = len(self.transport.pasted)
        for role, text in fresh:
            self.record(role, text)
            mode = self.modes.get(role, 'takes')
            if mode == 'unreachable' or self.running(role):
                continue
            self.start_turn(role, text)
            if mode.startswith('auto:'):
                self.hook(role, 'Stop', last_assistant_message=mode[5:])
            elif mode.startswith('fails:'):
                self.hook(role, 'StopFailure', error=mode[6:])
        return bool(fresh)

    def record(self, role, text):
        st = self.route.v4.state
        attempt = next((a for _, a in sorted(self.route.attempts.items(), reverse=True)
                        if a['role'] == role and a['text'] == text), None)
        delivery = st.deliveries.get(attempt['delivery']) if attempt else None
        messages = [st.messages[i] for i in delivery.messages] if delivery else []
        notes = sys.modules['wb_relay.protocol.notes']
        blocks = tuple((m.sender, ce.V4_KIND.get(m.kind, 'notice'), notes.bracket(st, m) + '\n\n' + m.body) for m in messages)
        first = next((b for b in blocks if b[0] != 'relay'), blocks[0] if blocks else ('relay', 'notice', text))
        row = fmt.Delivery(len(self.obs.deliveries) + 1, role, text, first[0], blocks[0][1] if blocks else 'notice',
                           self.label, self.now(), holds_named=delivery.holds if delivery else None,
                           engine_id=delivery.id if delivery else None, blocks=blocks if len(blocks) > 1 else ())
        self.obs.deliveries.append(row)
        if delivery:
            self.rows[delivery.id] = row
        for message, (_, _, block) in zip(messages, blocks):
            item = st.items.get(message.about) if message.about else None
            about_holder = bool(item) and message.kind == 'escalation' and message.what == f'about the {item.holder}'
            if item and (message.kind == 'check-in' or about_holder):
                self.obs.rungs.append({'label': self.label, 'item': item.number, 'to': role, 'text': block})

    def states(self):
        return {d.id: d.state for d in self.route.v4.state.deliveries.values()}

    def settle(self, before):
        for delivery, state in self.states().items():
            row = self.rows.get(delivery)
            if row is None:
                continue
            if state in ('started', 'answered', 'received'):
                row.confirmed = True
            if state == 'answered' and before.get(delivery) != 'answered':
                row.settled_by = row.settled_by or self.label

    # --- events --------------------------------------------------------------------------------------------------------
    def fill(self, text):
        if text is None or '{#' not in text:
            return text
        self.observe()
        filled = self.obs.resolve(text)
        if '#?' in filled:
            raise ce.ScenarioError(f'{self.label}: no work item holds the marker in {text!r}')
        return filled

    def apply(self, event):
        relay, role = self.relay, getattr(event, 'role', None)
        if isinstance(event, fmt.Reply):
            if not self.running(role):
                waiting = [a for _, a in sorted(self.route.attempts.items()) if a['role'] == role and a['state'] == 'typed']
                if not waiting:
                    raise ce.ScenarioError(f'{self.label}: the {role} has no running turn to end')
                self.start_turn(role, waiting[0]['text'])
            self.hook(role, 'Stop', last_assistant_message=self.fill(event.text) or '')
        elif isinstance(event, fmt.OwnTurn):
            if self.running(role):
                raise ce.ScenarioError(f'{self.label}: the {role} is busy; its own turn cannot start')
            self.start_turn(role, AUTOMATIC_NOTICE)
            if event.text is not None:
                self.hook(role, 'Stop', last_assistant_message=self.fill(event.text))
        elif isinstance(event, fmt.Human):
            relay.save()
            self.obs.hidden.append({'label': self.label, 'role': role,
                                    'line': self.ap.human_context(relay.dir, role, event.typed)})
            self.start_turn(role, event.typed)
            if event.reply is not None:
                self.hook(role, 'Stop', last_assistant_message=self.fill(event.reply))
        elif isinstance(event, fmt.Fail):
            if not self.running(role):
                raise ce.ScenarioError(f'{self.label}: the {role} has no running turn to fail')
            self.hook(role, 'StopFailure', error=event.error)
        elif isinstance(event, fmt.Compact):
            self.hook(role, 'SessionStart', source='compact')
        elif isinstance(event, fmt.Tick):
            for _ in range(int(round(event.minutes * 2))):
                self.clock.advance(30)
                self.pump()
        elif isinstance(event, fmt.Answer):
            data = {'text': event.text}
            if event.question and event.question.startswith('id:'):
                data['question'] = int(event.question[3:])
            elif event.question:
                found = [q.id for q in self.route.v4.state.questions.values() if event.question in q.text]
                data['question'] = found[0] if found else None
            relay.event_id = f'control:{self.label}'
            relay.apply_control('answer', data)
        elif isinstance(event, fmt.Behave) and event.mode == 'held':
            self.held.add(role)
        elif isinstance(event, fmt.Behave):
            self.held.discard(role)
            self.modes[role] = event.mode
        else:
            raise ce.ScenarioError(f'unknown event {event!r}')

    # --- the run -------------------------------------------------------------------------------------------------------
    def run(self, scenario):
        self.obs, self.label = fmt.Observation(self.name, times={'start': 0.0}), 'start'
        if not self.start(scenario):
            self.obs.labels = list(scenario.labels)
            return self.obs
        try:
            before = self.states()
            self.pump()
            if scenario.ready:
                for role in self.relay.members:
                    turn = self.route.rec['turns'].get(role)
                    if turn and turn['origin'] == 'relay':
                        self.hook(role, 'Stop', last_assistant_message='READY')
                        self.pump()
            self.settle(before)
            for index, event in enumerate(scenario.events):
                self.label = scenario.label_of(index)
                self.obs.labels.append(self.label)
                self.obs.times[self.label] = self.now()
                before = self.states()
                self.apply(event)
                self.pump()
                self.settle(before)
            self.observe()
        finally:
            self.route.journal.close()
        typed = [(d.to, d.text) for d in self.obs.deliveries]
        if ce.words(typed) != ce.words(self.transport.pasted):
            raise ce.ScenarioError(f'{len(self.transport.pasted)} texts were pasted, {len(typed)} recorded as deliveries')
        return self.obs

    def observe(self):
        st, obs = self.route.v4.state, self.obs
        obs.work = [{'number': i.number, 'kind': i.kind, 'issuer': i.issuer, 'holder': i.holder, 'state': i.state,
                     'body': i.body} for i in sorted(st.items.values(), key=lambda i: i.number)]
        obs.questions = [{'id': q.id, 'role': q.role, 'text': q.text, 'state': q.state, 'answer': q.answer}
                         for q in st.questions.values()]
        obs.notes = [{'label': '', 'role': role, 'text': text} for _, role, _, text in st.notes]
        obs.drafts = [{'role': d['role'], 'text': d['text']} for d in self.route.v4.drafts(state='open')]
        obs.life = {'setup': 'running'}.get(st.life, st.life)


def engines():
    return [RuntimeEngine('pair'), RuntimeEngine('four')]
