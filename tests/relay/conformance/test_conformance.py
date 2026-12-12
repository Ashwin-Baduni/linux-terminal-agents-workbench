#!/usr/bin/env python3
"""The relay conformance suite: hand-written scenarios (conformance_scenarios.py) run against every engine
(conformance_engines.py), each compared with its expected outcome by the checks in conformance_format.py.

For today's engines a scenario with a known fault runs its expected checks as an expected failure, and its
legacy_observed checks as an ordinary test: the suite is green today and says so when an engine starts doing the
right thing. A scenario no engine can run is skipped with its reason, never left out.

Run: tests/run.py conformance, python3 tests/relay/conformance/test_conformance.py, or from the checkout
  python3 -m unittest discover -s tests/relay -t .
Show what an engine did in one scenario (deliveries, outcomes, work, strip):
  python3 tests/relay/conformance/test_conformance.py --show NAME"""
import ast
import copy
import re
import sys
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent
for path in (HERE, HERE.parents[1]):
    if str(path) not in sys.path:
        sys.path.insert(0, str(path))
import conformance_engines as engines_module  # noqa: E402

engines_module.stage_or_rerun()  # Outside a staged home: stage one and run again inside it, before relay code loads.
import conformance_format as fmt  # noqa: E402
import conformance_scenarios as data  # noqa: E402

ENGINES = engines_module.engines()
_SEEN = {}


def observe(engine, scenario):
    """The engine's observation of one scenario, run once per process (both kinds of test read it)."""
    key = (engine.name, scenario.name)
    if key not in _SEEN:
        try:
            _SEEN[key] = engine.run(scenario)
        except Exception as error:  # noqa: BLE001  A broken scenario fails both of its tests, with the cause.
            _SEEN[key] = error
    if isinstance(_SEEN[key], Exception):
        raise _SEEN[key]
    return _SEEN[key]


def runners(scenario):
    return [engine for engine in ENGINES if engine.skip_reason(scenario) is None]


def describe(problems, obs):
    return '\n  '.join(problems) + f'\n  (engine {obs.engine}; run with --show to see every delivery)'


class Scenarios(unittest.TestCase):
    """One test per scenario and engine for the expected outcome, and one for what today's engine was seen to do."""


def _expected(engine, scenario):
    def test(self):
        obs = observe(engine, scenario)
        problems = fmt.run_checks(scenario.expected, obs)
        if problems:
            self.fail(describe(problems, obs))
    test.__doc__ = f'{scenario.title} [{scenario.finding}]'
    return unittest.expectedFailure(test) if engine.legacy and scenario.known_fault else test


def _observed(engine, scenario):
    def test(self):
        obs = observe(engine, scenario)
        problems = fmt.run_checks(scenario.legacy_observed, obs)
        if problems:
            self.fail(describe(problems, obs))
    test.__doc__ = f'What {engine.name} does today: {scenario.known_fault}'
    return test


def _history(engine, scenario):
    def test(self):
        obs = observe(engine, scenario)
        problems = fmt.run_checks(scenario.history, obs)
        if problems:
            self.fail(describe(problems, obs))
    test.__doc__ = f'A sequence {engine.name} was seen to produce, kept as a fixture (not a contract): {scenario.title}'
    return test


def _no_engine(scenario):
    reasons = '; '.join(engine.skip_reason(scenario) for engine in ENGINES)

    def test(self):
        self.skipTest(f'{data.NO_ENGINE_YET} ({reasons})')
    test.__doc__ = scenario.title
    return test


for _scenario in data.SCENARIOS:
    _found = runners(_scenario)
    if not _found:
        setattr(Scenarios, f'test_{_scenario.name}__no_engine', _no_engine(_scenario))
    for _engine in _found:
        _base = f'test_{_scenario.name}__{_engine.name.replace("-", "_")}'
        setattr(Scenarios, _base + '__expected', _expected(_engine, _scenario))
        if _engine.legacy and _scenario.known_fault:
            setattr(Scenarios, _base + '__legacy_observed', _observed(_engine, _scenario))
        if _engine.legacy and _scenario.history:
            setattr(Scenarios, _base + '__history', _history(_engine, _scenario))


# --- the oracle is not self-confirming ------------------------------------------------------------------------------

class SwappedRecipients(engines_module.Engine):
    """A test double: another engine with every delivery's receiver swapped between two roles."""

    def __init__(self, inner, one, other):
        self.inner, self.one, self.other = inner, one, other
        self.name, self.legacy = inner.name + f'-swapped-{one}-{other}', inner.legacy

    def skip_reason(self, scenario):
        return self.inner.skip_reason(scenario)

    def run(self, scenario):
        obs = copy.deepcopy(observe(self.inner, scenario))
        for delivery in obs.deliveries:
            delivery.to = {self.one: self.other, self.other: self.one}.get(delivery.to, delivery.to)
        return obs


class ChangedBody(engines_module.Engine):
    """A test double: another engine whose deliveries lose one word on the way."""

    def __init__(self, inner, word):
        self.inner, self.word, self.name, self.legacy = inner, word, inner.name + '-changed-body', inner.legacy

    def skip_reason(self, scenario):
        return self.inner.skip_reason(scenario)

    def run(self, scenario):
        obs = copy.deepcopy(observe(self.inner, scenario))
        for delivery in obs.deliveries:
            delivery.text = delivery.text.replace(self.word, 'ALPHA')
        return obs


class KeepsCancelledSelection(engines_module.LegacyRuntime):
    """A real fault planted in today's runtime: it keeps a message it selected for an agent even after the message was
    withdrawn, and types it once the agent is free (its queue no longer drops what the journal dropped)."""

    def __init__(self):
        super().__init__('four')
        self.name = 'legacy-four-v3-keeps-cancelled'

    def run(self, scenario):
        ap, _ = engines_module.legacy_modules()
        real = ap.FourRoute3.feed

        def feed(route):
            for role in route.members:
                if any(item.get('id') for item in route.queue[role]) or (route.pending.get(role) or {}).get('item', {}).get('id'):
                    continue
                message = route.journal.next_message(role)
                if message:
                    route.queue[role].append({'kind': 'message', 'id': message['id'], 'four_kind': message['kind'],
                                              'sender': message['sender'], 'text': message['body']})
        ap.FourRoute3.feed = feed
        try:
            return super().run(scenario)
        finally:
            ap.FourRoute3.feed = real


def scenario(name):
    return next(s for s in data.SCENARIOS if s.name == name)


def checks_of(case):
    return tuple(case.expected) + tuple(case.legacy_observed or ()) + tuple(case.history or ())


def engine(name):
    return next(e for e in ENGINES if e.name == name)


class Oracle(unittest.TestCase):
    """The checks catch a wrong engine: a double that sends a message to the wrong agent, or changes its words, fails
    the cheapest scenario of each shape."""

    def cheapest(self):
        return [('pair_one_request_one_edge', 'legacy-pair', 'orchestrator', 'coder'),
                ('four_one_request_one_edge', 'legacy-four-v3', 'auditor', 'coder')]

    def test_the_cheapest_scenarios_pass_on_the_real_engines(self):
        for name, engine_name, _, _ in self.cheapest():
            obs = observe(engine(engine_name), scenario(name))
            self.assertEqual(fmt.run_checks(scenario(name).expected, obs), [], name)

    def test_a_swapped_recipient_fails_the_cheapest_scenarios(self):
        for name, engine_name, one, other in self.cheapest():
            double = SwappedRecipients(engine(engine_name), one, other)
            problems = fmt.run_checks(scenario(name).expected, double.run(scenario(name)))
            self.assertTrue(problems, f'{name}: the oracle passed an engine that delivers to the wrong agent')
            self.assertTrue(any('MARK-1' in p and other in p for p in problems), problems)

    def test_a_changed_body_fails_the_cheapest_scenarios(self):
        for name, engine_name, _, _ in self.cheapest():
            double = ChangedBody(engine(engine_name), 'alpha.txt')
            problems = fmt.run_checks(scenario(name).expected, double.run(scenario(name)))
            self.assertTrue(problems, f'{name}: the oracle passed an engine that changes the body')

    def test_a_runtime_that_types_a_cancelled_selection_fails_the_cancel_case(self):
        case = scenario('four_cancel_of_a_selected_start')
        problems = fmt.run_checks(case.expected, KeepsCancelledSelection().run(case))
        self.assertTrue(any('MARK-JB' in p for p in problems), problems)

    def test_a_forbidden_quote_in_any_single_rung_fails_the_ladder_cases(self):
        """Each ladder case: with every rung reduced to facts the rung check passes; adding a forbidden marker, or a
        marker allowed only to another recipient, to any one rung fails it."""
        tested = 0
        for case in data.SCENARIOS:
            for check in [c for c in case.expected if isinstance(c, fmt.Rungs)]:
                for real in runners(case):
                    clean = copy.deepcopy(observe(real, case))
                    number = clean.number(check.about)
                    for rung in clean.rungs:
                        if rung['item'] == number:
                            rung['text'] = f'#{number} is with its holder and has not moved.'
                    self.assertEqual(check.check(clean), [], (case.name, real.name))
                    count = sum(1 for r in clean.rungs if r['item'] == number)
                    for index in range(count):
                        rung = [r for r in clean.rungs if r['item'] == number][index]
                        quotes = [check.forbidden[0]] + [m for role, markers in check.allowed if role != rung['to']
                                                         for m in markers]
                        for marker in quotes:
                            broken = copy.deepcopy(clean)
                            [r for r in broken.rungs if r['item'] == number][index]['text'] += f' "{marker}"'
                            self.assertTrue(check.check(broken), (case.name, real.name, index, marker))
                    tested += 1
        self.assertTrue(tested, 'no ladder case ran')

    def test_every_scenario_expecting_a_receipt_notices_a_swapped_recipient(self):
        """For each scenario that expects some agent to get something: swapping that agent with one of the others
        fails the checks that pass on today's engine (expected, or legacy_observed for a known fault)."""
        insensitive = []
        for case in data.SCENARIOS:
            for real in runners(case):
                checks = case.legacy_observed if real.legacy and case.known_fault else case.expected
                receivers = {c.to for c in checks if isinstance(c, fmt.Got)}
                if not receivers:
                    continue
                roles = data.TOPOLOGIES[case.shape]['roles']
                caught = any(fmt.run_checks(checks, SwappedRecipients(real, to, other).run(case))
                             for to in receivers for other in roles if other != to)
                if not caught:
                    insensitive.append((case.name, real.name))
        self.assertEqual(insensitive, [])


class Checks(unittest.TestCase):
    """The checks themselves, on observations written by hand: each passes the right thing and refuses a near miss."""

    def observation(self, **fields):
        obs = fmt.Observation('by hand', labels=['ask', 'human', 'silence'], times={'start': 0, 'ask': 0, 'human': 60,
                                                                                   'silence': 120})
        obs.work = [{'number': 4, 'kind': 'request', 'issuer': 'auditor', 'holder': 'orchestrator', 'state': 'open',
                     'body': 'Which data? MARK-FAILED'},
                    {'number': 7, 'kind': 'request', 'issuer': 'auditor', 'holder': 'coder', 'state': 'open',
                     'body': 'Export. MARK-X'}]
        for key, value in fields.items():
            setattr(obs, key, value)
        return obs

    def test_an_unrelated_alert_is_not_the_escalation_of_the_incident(self):
        check = fmt.Escalated(after='human', minutes=30, about='MARK-FAILED', holder='orchestrator')
        unrelated = self.observation(
            alerts=[{'label': 'silence', 'at': 300, 'title': 'Agent relay: the coder hit a usage limit', 'body': '#7'}],
            strip=[{'label': 'silence', 'at': 300, 'text': 'The coder stopped on an error', 'tone': 'problem',
                    'detail': 'the orchestrator is told; #7'}],
            deliveries=[fmt.Delivery(1, 'auditor', 'The orchestrator holds #7.', 'relay', 'escalation', 'silence', 300)])
        self.assertTrue(check.check(unrelated))
        self.assertEqual(fmt.Escalated(after='human', minutes=30, about='MARK-FAILED', holder='orchestrator',
                                       happened=False).check(unrelated), [])
        early = self.observation(alerts=[{'label': 'ask', 'at': 0, 'title': 'the orchestrator: #4 is stuck', 'body': ''}])
        self.assertTrue(check.check(early))
        late = self.observation(alerts=[{'label': 'silence', 'at': 60 + 31 * 60, 'title': 'the orchestrator: #4', 'body': ''}])
        self.assertTrue(check.check(late))
        right = self.observation(alerts=[{'label': 'silence', 'at': 600, 'title': 'Agent relay: #4 is stuck',
                                          'body': 'The orchestrator has not taken a message for 15 minutes.'}])
        self.assertEqual(check.check(right), [])
        other_item = self.observation(alerts=[{'label': 'silence', 'at': 600, 'title': '#41 is stuck', 'body': 'orchestrator'}])
        self.assertTrue(check.check(other_item))

    def test_drafts_are_read_from_the_engine_and_must_match_exactly(self):
        check = fmt.Drafts('coder', unresolved=('MARK-DA',))
        self.assertTrue(check.check(self.observation(drafts=None)))
        self.assertEqual(fmt.NoDraftState().check(self.observation(drafts=None)), [])
        self.assertTrue(fmt.NoDraftState().check(self.observation(drafts=[])))
        self.assertEqual(check.check(self.observation(drafts=[{'role': 'coder', 'text': 'x MARK-DA'}])), [])
        both = self.observation(drafts=[{'role': 'coder', 'text': 'x MARK-DA'}, {'role': 'coder', 'text': 'y MARK-DB'}])
        self.assertTrue(check.check(both))
        self.assertTrue(check.check(self.observation(drafts=[])))
        two = fmt.Drafts('coder', unresolved=('MARK-DA', 'MARK-DB'))
        self.assertEqual(two.check(both), [])
        # One draft holding both markers, and another holding neither: not one to one.
        merged = self.observation(drafts=[{'role': 'coder', 'text': 'MARK-DA MARK-DB'},
                                          {'role': 'coder', 'text': 'unrelated'}])
        self.assertTrue(two.check(merged))
        fixed = self.observation(drafts=[{'role': 'coder', 'text': 'MARK-DA'}, {'role': 'coder', 'text': 'MARK-DB-FIXED'}])
        self.assertTrue(two.check(fixed))

    def test_an_escalation_to_an_agent_counts_only_once_it_reached_it(self):
        check = fmt.Escalated(after='human', minutes=30, about='MARK-FAILED', holder='orchestrator', to='auditor')
        text = 'The orchestrator holds #4 and has not moved.'
        unreachable = self.observation(deliveries=[fmt.Delivery(1, 'auditor', text, 'relay', 'escalation', 'silence', 600)])
        self.assertTrue(check.check(unreachable))
        reached = self.observation(deliveries=[fmt.Delivery(1, 'auditor', text, 'relay', 'escalation', 'silence', 600,
                                                            confirmed=True)])
        self.assertEqual(check.check(reached), [])

    def test_selected_and_exactly(self):
        typed = fmt.Delivery(1, 'coder', 'Start B MARK-JB', 'auditor', 'work', 'ask', 0, confirmed=True)
        ahead = self.observation(selects_ahead=True, selected=[{'label': 'ask', 'role': 'coder', 'text': 'Start B MARK-JB'}])
        self.assertEqual(fmt.Selected('coder', 'MARK-JB', at='ask').check(ahead), [])
        self.assertTrue(fmt.Selected('coder', 'MARK-JB', at='ask').check(self.observation(selects_ahead=True)))
        self.assertTrue(fmt.Selected('coder', 'MARK-JB', at='ask').check(self.observation(deliveries=[typed])))
        self.assertEqual(fmt.Selected('coder', 'MARK-JB', at='ask').check(self.observation()), [])
        c = fmt.Delivery(2, 'coder', 'Start run C. MARK-JC', 'auditor', 'work', 'silence', 9, confirmed=True)
        u = fmt.Delivery(3, 'coder', 'The disk is fine. MARK-U', 'auditor', 'fyi', 'silence', 9, confirmed=True)
        extra = fmt.Delivery(4, 'coder', 'something else', 'auditor', 'work', 'silence', 9, confirmed=True)
        exactly = fmt.Exactly('coder', ('MARK-JC', 'MARK-U'), after='human')
        self.assertEqual(exactly.check(self.observation(deliveries=[c, u])), [])
        self.assertTrue(exactly.check(self.observation(deliveries=[c, u, extra])))
        self.assertTrue(exactly.check(self.observation(deliveries=[c, c, u])))
        self.assertTrue(exactly.check(self.observation(deliveries=[c])))
        # The start and the FYI merged into one message: one record for two messages fails.
        merged = fmt.Delivery(5, 'coder', 'Start run C. MARK-JC The disk is fine. MARK-U', 'auditor', 'work', 'silence', 9,
                              confirmed=True)
        self.assertTrue(exactly.check(self.observation(deliveries=[merged])))

    def test_count_refuses_a_lost_or_doubled_message(self):
        one = fmt.Delivery(1, 'coder', 'a MARK-U', 'auditor', 'work', 'ask', 0, confirmed=True)
        two = fmt.Delivery(2, 'coder', 'again MARK-U', 'auditor', 'work', 'ask', 0, confirmed=True)
        check = fmt.Count('coder', 'MARK-U')
        self.assertEqual(check.check(self.observation(deliveries=[one])), [])
        self.assertTrue(check.check(self.observation(deliveries=[one, two])))
        self.assertTrue(check.check(self.observation(deliveries=[])))

    def test_deliveries_counts_what_was_typed_in_its_window(self):
        before = fmt.Delivery(1, 'orchestrator', 'brief', 'relay', 'brief', 'start', 0, confirmed=True)
        notice = fmt.Delivery(2, 'orchestrator', 'The relay is ready.', 'relay', 'notice', 'human', 60, confirmed=True)
        again = fmt.Delivery(3, 'orchestrator', 'The relay is ready.', 'relay', 'notice', 'silence', 120)
        once = fmt.Deliveries('orchestrator', 1, after='ask', by='human')
        self.assertEqual(once.check(self.observation(deliveries=[before, notice])), [])
        self.assertTrue(once.check(self.observation(deliveries=[before])))                  # lost
        doubled = fmt.Delivery(4, 'orchestrator', 'The relay is ready.', 'relay', 'notice', 'human', 60)
        self.assertTrue(once.check(self.observation(deliveries=[notice, doubled])))         # typed twice
        # Typed but never started a turn still counts: a repeat is a repeat.
        self.assertTrue(fmt.Deliveries('orchestrator', 0, after='human').check(self.observation(deliveries=[again])))
        self.assertEqual(fmt.Deliveries('orchestrator', 0, after='human').check(self.observation(deliveries=[notice])), [])
        self.assertEqual(fmt.Deliveries('orchestrator', 0, kind='work').check(self.observation(deliveries=[notice])), [])
        self.assertEqual(fmt.Deliveries('coder', 0).check(self.observation(deliveries=[notice])), [])


# --- the format itself ----------------------------------------------------------------------------------------------

class Format(unittest.TestCase):
    def test_names_are_unique_and_each_scenario_names_a_known_topology_and_vocabulary(self):
        names = [s.name for s in data.SCENARIOS]
        self.assertEqual(len(names), len(set(names)))
        for case in data.SCENARIOS:
            self.assertIn(case.shape, data.TOPOLOGIES, case.name)
            self.assertIn(case.vocabulary, fmt.VOCABULARIES, case.name)
            self.assertRegex(case.name, r'^[a-z0-9_]+$')
            for event in case.events:
                self.assertIsInstance(event, fmt.EVENTS, case.name)
            for check in checks_of(case):
                self.assertIsInstance(check, fmt.CHECKS, case.name)

    def test_a_known_fault_records_what_today_does_and_only_then(self):
        for case in data.SCENARIOS:
            self.assertEqual(bool(case.known_fault), bool(case.legacy_observed), case.name)
            if case.known_fault or case.history:
                self.assertTrue(any(e.legacy for e in runners(case)), f'{case.name}: no legacy engine runs it')

    def test_only_the_deferred_cases_have_no_engine(self):
        """A case no engine runs is skipped; only those pinned in DEFERRED may be. Any other case without an engine
        (a changed shape or vocabulary, a removed adapter) fails here, so it cannot drop out unnoticed."""
        self.assertEqual({case.name for case in data.SCENARIOS if not runners(case)}, data.DEFERRED)

    def test_every_label_a_check_names_is_an_event_of_its_scenario(self):
        for case in data.SCENARIOS:
            labels = set(case.labels) | {'start'}
            self.assertEqual(len(case.labels), len(set(case.labels)), f'{case.name}: duplicate labels')
            for check in checks_of(case):
                for field in ('after', 'by', 'label'):
                    value = getattr(check, field, None)
                    if isinstance(value, str):
                        self.assertIn(value, labels, f'{case.name}: {check}')
                for value in getattr(check, 'labels', ()) or ():
                    self.assertIn(value, labels, f'{case.name}: {check}')

    def test_every_role_a_scenario_names_is_in_its_topology(self):
        for case in data.SCENARIOS:
            roles = set(data.TOPOLOGIES[case.shape]['roles'])
            for item in tuple(case.events) + checks_of(case):
                for field in ('role', 'to', 'holder'):
                    value = getattr(item, field, None)
                    if value is not None and not (isinstance(item, fmt.Escalated) and value == 'human'):
                        self.assertIn(value, roles, f'{case.name}: {item}')

    def test_expected_outcomes_are_written_by_hand_not_computed_from_relay_code(self):
        tree = ast.parse((HERE / 'conformance_scenarios.py').read_text())
        imported = {alias.name for node in ast.walk(tree) if isinstance(node, ast.Import) for alias in node.names}
        imported |= {node.module for node in ast.walk(tree) if isinstance(node, ast.ImportFrom)}
        self.assertEqual(imported, {'conformance_format'})

    def test_every_audit_finding_has_a_case_or_a_named_exclusion(self):
        self.assertEqual({f'audit {n}' for n in range(1, 13)} - set(data.FINDINGS), set())
        names = {s.name for s in data.SCENARIOS}
        for finding, cases in data.FINDINGS.items():
            if isinstance(cases, str):
                self.assertTrue(cases.startswith('not relay behaviour'), finding)
                continue
            self.assertTrue(cases, finding)
            self.assertEqual(set(cases) - names, set(), finding)
        for case in data.SCENARIOS:
            if case.finding != 'basic':
                self.assertTrue(any(case.name in (cases if not isinstance(cases, str) else ())
                                    for cases in data.FINDINGS.values()), f'{case.name} is in no finding')


def show(name):
    case = scenario(name)
    for real in ENGINES:
        reason = real.skip_reason(case)
        print(f'=== {case.name} on {real.name}' + (f': skipped ({reason})' if reason else ''))
        if reason:
            continue
        obs = observe(real, case)
        print('labels:', obs.labels, 'life:', obs.life, 'refused:', obs.refused)
        for d in obs.deliveries:
            print(f'--- delivery {d.seq} during {d.label} at {d.at / 60:.1f} min: {d.sender} -> {d.to} ({d.kind}) '
                  f'confirmed={d.confirmed} settled_by={d.settled_by} holds_named={d.holds_named}')
            print(re.sub(r'(?m)^', '    ', d.text if d.kind != 'brief' else d.text[:200] + ' …'))
        for row in obs.outcomes:
            print('outcome', row)
        for row in obs.work:
            print('work', row)
        for row in obs.questions:
            print('question', row)
        for row in obs.notes + obs.hidden:
            print('note/hidden', row)
        for row in obs.strip:
            print(f"strip {row['label']} {row['at'] / 60:.1f} min [{row['tone']}] {row['text']} · {row['detail']}")
        for row in obs.alerts:
            print('alert', row)
        problems = fmt.run_checks(case.expected, obs)
        print('expected:', 'pass' if not problems else '\n  ' + '\n  '.join(problems))
        if case.legacy_observed and real.legacy:
            problems = fmt.run_checks(case.legacy_observed, obs)
            print('legacy_observed:', 'pass' if not problems else '\n  ' + '\n  '.join(problems))


if __name__ == '__main__':
    if '--show' in sys.argv:
        show(sys.argv[sys.argv.index('--show') + 1])
        sys.exit(0)
    unittest.main(verbosity=2)
