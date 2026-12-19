#!/usr/bin/env python3
"""The pre-flight, before any paid turn: the trial's exact launch line and hooks with stand-in agents, checked from
inside each pane. It costs nothing.

  tools/trials/preflight.py                         both shapes on the legacy relay (a pair; four agents on version 3)
  tools/trials/preflight.py --shape four --relay v4 once packages E and F2 are in the candidate
  tools/trials/preflight.py --claude-sessionstart   then one real Claude started and stopped before any prompt (its
                                                    SessionStart needs no model turn); run by the integration owner

Start it as run.py is started (agent-budget, no screen, outside tmux). For each shape it stages the candidate into a
run folder, opens one pane per role with the stand-in behind the trial's launch line (fake_claude.py records what the
pane sees), joins them without a task and ends the relay. It passes when, in every pane:
  - the launch line is the trial's own, with the owner's HOME for the agent and nothing of a screen, a session bus, an
    outer tmux or another agent in its environment;
  - the tmux socket is the run's, and every hook's program, HOME, socket, workspace.py and library generation lead to
    the candidate staged in <run>/home;
  - the agent's own SessionStart hook marked its pane, and the joined relay's setup brief came back as an event of the
    same role, in the relay folder inside <run>/home;
and the traps refused nothing and the owner's fingerprints did not change. Exit 0 when every check passes, 1 otherwise.

The probe reads Claude's own debug log: it must show the trial's hook and no hook of the owner's, and name no MCP
server (one Claude starts by itself, such as Claude in Chrome, would hand the trial's agents its tools).

With --claude-sessionstart, once the stand-ins passed, it writes the ticket a paid run needs (run.py --ticket): both
pre-flights passed, on one candidate (commit and changes), one stage digest, one claude program (path and digest) and
the trial's launch options. Each pre-flight's evidence/preflight.json records the same, and run.py checks both files.
"""
from __future__ import annotations

import argparse
import re
from pathlib import Path
import sys
import time

if __package__ in (None, ''):
    sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from tools.trials import scripts  # noqa: E402
from tools.trials.evidence import fingerprint_changes, read_json, read_jsonl, write_json  # noqa: E402
from tools.trials.run import (  # noqa: E402
    CLAUDE_ENV, SETTINGS, Session, claude_flags, common_options, finish_options, launch_options)
from tools.trials.sandbox import (  # noqa: E402
    Refused, account_identity, candidate_identity, executable_identity, project_settings, validate_project)

# The stand-ins only answer the setup brief (and, for four agents, the activation).
PLANS = {'orchestrator': ('orchestrator', {'orchestrator': ['READY', 'PAIR-NOTHING'], 'delay': 0.3}),
         'researcher': ('coder', {'coder_script': ['Nothing to report.'], 'no_files': True, 'delay': 0.3}),
         'auditor': ('orchestrator', {'orchestrator': ['READY', 'PAIR-NOTHING'], 'delay': 0.3}),
         'coder': ('coder', {'coder_script': ['Nothing to report.'], 'no_files': True, 'delay': 0.3})}


def is_setup_brief(role, text):
    """Whether a prompt opens with the relay's setup line for this role. Legacy: "[relay → coder · setup"; version 4
    names the pane too: "[relay → coder · Agent 2 · setup]" (R104)."""
    return re.match(r'\[relay → ' + re.escape(role) + r'( · [^·\]\n]+)? · setup\b', (text or '').lstrip()) is not None


class Preflight(Session):
    def __init__(self, args, shape):
        self.shape, self.checks = shape, []
        super().__init__(args, scripts.ROLES[shape], {role: PLANS[role] for role in scripts.ROLES[shape]})

    def note(self, name, ok, detail):
        self.checks.append({'check': name, 'ok': bool(ok), 'detail': detail})

    def inside(self, role):
        """What the pane saw, as the stand-in recorded it before it started."""
        launch = read_json(self.layout.agents / role / 'launch.json', {}) or {}
        env, problems = launch.get('env') or {}, []
        home, socket = self.layout.home.resolve(), self.layout.socket.resolve()
        if launch.get('argv') != claude_flags(self.layout.settings):
            problems.append(f"launch line {launch.get('argv')} is not the trial's")
        if env.get('HOME') != str(self.args.owner_home):
            problems.append(f"the agent's HOME is {env.get('HOME')}, not the owner's")
        tmux = str(env.get('TMUX') or '').split(',')[0]
        if not tmux or Path(tmux).resolve() != socket:
            problems.append(f'its tmux socket is {tmux or "none"}, not the run\'s')
        if env.get('TMUX_PANE') != self.panes.get(role):
            problems.append(f"it sits in pane {env.get('TMUX_PANE')}, not {self.panes.get(role)}")
        if env.get('DISPLAY') or env.get('WAYLAND_DISPLAY') != 'no-screen':
            problems.append(f"a screen is reachable (DISPLAY={env.get('DISPLAY')}, WAYLAND_DISPLAY={env.get('WAYLAND_DISPLAY')})")
        if env.get('XDG_RUNTIME_DIR') != str(self.layout.runtime) or \
                not str(env.get('DBUS_SESSION_BUS_ADDRESS') or '').startswith('unix:path=' + str(self.layout.runtime)):
            problems.append('the runtime folder or session bus is not the run\'s own')
        switches = set(launch.get('claude_code') or [])
        own = {key for key in CLAUDE_ENV if key.startswith('CLAUDE_CODE_')}
        if env.get('CLAUDECODE') or switches - own or env.get('AGENT_PAIR_DIR'):
            problems.append('it inherited another agent\'s session variables')
        if own - switches:
            problems.append("its environment lacks the trial's own " + ', '.join(sorted(own - switches)))
        hooks = launch.get('hooks') or []
        if not hooks:
            problems.append('it was given no hooks')
        for hook in hooks:
            where = f"the {hook['event']} hook"
            if hook['env'].get('HOME') != str(self.layout.home):
                problems.append(f"{where} runs with HOME={hook['env'].get('HOME')}")
            if hook['env'].get('WORKSPACE_TMUX_SOCKET') != str(self.layout.socket):
                problems.append(f"{where} names socket {hook['env'].get('WORKSPACE_TMUX_SOCKET')}")
            for key in ('resolved', 'workspace_py', 'library'):
                path = Path(hook.get(key) or '/')
                if not path.exists() or not path.resolve().is_relative_to(home):
                    problems.append(f'{where}: {key} {path} is not the candidate in the run\'s home')
        return problems

    def project_settings(self):
        """(refused project settings, instruction files) for this run's private project: validate_project's problems
        (links refused unread, hooks, a repository around it, settings other than the fixed ones)."""
        return validate_project(self.layout.project, self.args.owner_home)[1], \
            project_settings(self.layout.project, self.args.owner_home)[1]

    def joined(self):
        """Each role's setup brief, as its own stand-in logged it, is an event of that role in the run's relay folder."""
        problems = []
        if not self.relay.resolve().is_relative_to(self.layout.home.resolve()):
            return [f"the relay folder {self.relay} is outside the run's home"]
        events = self.events()
        for role in self.roles:
            kind = self.plans[role][0]
            briefs = [row['text'] for row in read_jsonl(self.layout.agents / role / f'fake-{kind}.jsonl')
                      if row.get('kind') == 'prompt' and is_setup_brief(role, row.get('text', ''))]
            if len(briefs) != 1:
                problems.append(f'the {role} pane received {len(briefs)} setup briefs for the {role}')
                continue
            reported = [e for e in events.get(role, []) if e.get('hook_event_name') == 'UserPromptSubmit'
                        and e.get('prompt') == briefs[0]]
            if len(reported) != 1:
                problems.append(f"the {role}'s brief came back as {len(reported)} events of the {role}")
            for other, found in events.items():
                if other != role and any(e.get('prompt') == briefs[0] for e in found):
                    problems.append(f"the {role}'s brief came back as an event of the {other}")
        return problems

    def run(self):
        try:
            self.prepare()
            refused, instructions = self.project_settings()   # right before the panes open in the private project
            self.note('project-settings', not refused, ("the private project holds the fixed project settings, none "
                                                        'linked, no repository around it'
                                                        if not refused else 'project settings refused: ' + '; '.join(refused))
                      + ('; instruction files for review: ' + ', '.join(instructions) if instructions else ''))
            up = self.open_panes()
            self.note('up', up, "every agent's own SessionStart hook marked its pane on the run's socket" if up
                      else f"not up: {self.stop}")
            for role in self.roles:
                problems = self.inside(role)
                self.note('inside', not problems, f'the {role}: ' + ('launch line, socket and every hook lead to the '
                                                                     'candidate in the run\'s home' if not problems
                                                                     else '; '.join(problems)))
            if up and self.join(''):
                deadline = time.monotonic() + self.args.up_seconds
                while time.monotonic() < deadline and not all(
                        self.responses(self.events()).get(role, 0) >= 1 for role in self.roles):
                    time.sleep(0.5)
                time.sleep(2)   # the four's orchestrator answers the activation too
                problems = self.joined()
                self.note('joined', not problems, 'each setup brief came back as an event of its own role, in the run\'s '
                          'relay folder' if not problems else '; '.join(problems))
            elif up:
                self.note('joined', False, f'join refused: {self.stop}')
            self.end()
        finally:
            after = self.close()
        refused = [line for line in _lines(self.layout.traps_log) if len(line.split('\t')) < 2
                   or not line.split('\t')[1].startswith('stand-in')]
        self.note('traps', not refused, 'no trap refused a call' if not refused else f'refused: {refused[0][:120]}')
        before = (read_json(self.layout.evidence / 'fingerprints' / 'before.json', {}) or {}).get('items')
        changed = fingerprint_changes(before or {}, after['items'])
        self.note('fingerprints', before is not None and not changed, "the owner's state is unchanged" if not changed
                  else 'changed: ' + ', '.join(changed))
        write_json(self.layout.evidence / 'preflight.json', {
            'shape': self.shape, 'relay': self.relay_kind, 'stage': self.stage, 'isolation': self.isolation,
            'candidate': candidate_identity(self.args.candidate), 'checks': self.checks})
        return all(c['ok'] for c in self.checks)


class SessionStartProbe(Session):
    """One real Claude on the trial's launch line, started and stopped before any prompt: its SessionStart hook must
    reach the run's socket through the trial's own hooks, and nothing of the owner's may run or change."""

    def flags(self, role):
        return [*claude_flags(self.layout.settings)[:-2], '--debug-file', str(self.layout.evidence / 'claude-debug.log'),
                *claude_flags(self.layout.settings)[-2:]]

    def run(self):
        up, refused, self.snapshot = False, [], None
        try:
            self.prepare()
            # Validated immediately before the real probe opens; a refused project never launches it, and the ticket is
            # issued from this snapshot, not from a second look afterwards.
            self.snapshot, refused = validate_project(self.layout.project, self.args.owner_home)
            if not refused:
                up = self.open_panes()
                self.capture('sessionstart')
                pane = self.panes[self.roles[0]]
                for _ in range(2):
                    self.tmux('send-keys', '-t', pane, 'C-c', check=False)
                    time.sleep(1)
        finally:
            after = self.close()
        before = read_json(self.layout.evidence / 'fingerprints' / 'before.json')
        self.checks = [{'check': 'project-settings', 'ok': not refused, 'detail': 'the private project holds the fixed '
                        'project settings, validated right before the probe opened' if not refused
                        else 'not launched: ' + '; '.join(refused)}]
        self.checks += probe_checks(up, self.stop, before, after, self.layout.evidence / 'claude-debug.log',
                                    str(self.layout.home / '.local/bin/workspace-control'),
                                    str(Path(self.args.owner_home) / '.local/bin/workspace-control'))
        write_json(self.layout.evidence / 'preflight.json', {
            'probe': 'claude-sessionstart', 'relay': self.relay_kind, 'stage': self.stage,
            'candidate': candidate_identity(self.args.candidate), 'claude': executable_identity(self.claude),
            'options': launch_options(SETTINGS), 'owner': account_identity(self.args.owner_home),
            'project': self.snapshot, 'isolation': self.isolation, 'checks': self.checks})
        for c in self.checks:
            print(f"{'ok  ' if c['ok'] else 'FAIL'}  {c['check']:14} {c['detail']}", flush=True)
        return all(c['ok'] for c in self.checks)


def _lines(path):
    try:
        return [line for line in Path(path).read_text(errors='replace').splitlines() if line.strip()]
    except OSError:
        return []


# A server Claude's debug log names: 'MCP server "claude-in-chrome": In-process Chrome MCP server started'.
MCP_SERVER = re.compile(r'MCP server "([^"\n]+)"')


def probe_checks(up, stop, before, after, debug_log, trial_hook, owner_hook):
    """The SessionStart probe's checks. Missing evidence never passes: no SessionStart, a missing fingerprint, and a
    debug log that is missing, unreadable, empty or silent about the trial's own hook (it would then prove nothing
    about which hooks ran) all fail, as does one that names the owner's hook. The same log must speak of MCP servers
    and name none: one named is one Claude started on the trial's launch line, and its tools would reach the trial's
    agents whatever --tools says."""
    checks = [{'check': 'sessionstart', 'ok': bool(up), 'detail': 'the trial hook marked the pane before any prompt'
               if up else f"no SessionStart on the run's socket: {stop} (a folder-trust dialog?)"}]
    if not isinstance(before, dict) or not isinstance(after, dict) or 'items' not in before or 'items' not in after:
        checks.append({'check': 'fingerprints', 'ok': False, 'detail': 'a fingerprint is missing'})
    else:
        changed = fingerprint_changes(before['items'], after['items'])
        checks.append({'check': 'fingerprints', 'ok': not changed, 'detail': 'unchanged' if not changed
                       else 'changed: ' + ', '.join(changed)})
    try:
        debug = Path(debug_log).read_text(errors='replace')
        unread = '' if debug.strip() else 'the debug log is empty'
    except OSError as error:
        debug, unread = '', f'the debug log cannot be read ({error.strerror or error})'
    problem = unread or (f"the debug log names the owner's hook {owner_hook}" if owner_hook in debug else
                         "the debug log does not show the trial's own hook ran, so it shows nothing about which hooks ran"
                         if trial_hook not in debug else '')
    checks.append({'check': 'user-hooks', 'ok': not problem, 'detail': problem or
                   "the debug log shows the trial's hook and no hook of the owner's"})
    servers = sorted(set(MCP_SERVER.findall(debug)))
    problem = unread or (f"the debug log names the MCP server(s) {', '.join(servers)}: the trial's agents would be "
                         'given their tools' if servers else
                         'the debug log says nothing about MCP servers, so it shows nothing about which ones started'
                         if 'MCP' not in debug else '')
    checks.append({'check': 'mcp-servers', 'ok': not problem, 'detail': problem or
                   'the debug log names no MCP server: Claude started none on this launch line'})
    return checks


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument('--shape', choices=('pair', 'three', 'four', 'both', 'all'), default='both')
    parser.add_argument('--claude-sessionstart', action='store_true',
                        help='after the stand-ins pass: one real Claude started and stopped before any prompt')
    common_options(parser)
    args = parser.parse_args(argv)
    try:
        return run_all(parser, args)
    except Refused as error:
        print(f'preflight.py: {error}', file=sys.stderr, flush=True)
        return 3


def run_all(parser, args):
    """Every stand-in pre-flight asked for, then (with --claude-sessionstart) the probe and its ticket."""
    args.agent = 'fake'
    passed, standins = True, []
    every = {'both': ('pair', 'four'), 'all': ('pair', 'three', 'four')}   # 'both': the two legacy shapes
    for shape in every.get(args.shape, (args.shape,)):
        shaped = finish_options(parser, argparse.Namespace(**vars(args)), ['preflight', shape])
        check = Preflight(shaped, shape)
        ok = check.run()
        for c in check.checks:
            print(f"{'ok  ' if c['ok'] else 'FAIL'}  {shape:4} {c['check']:16} {c['detail']}", flush=True)
        passed = passed and ok
        standins.append({'shape': shape, 'ok': ok, 'stage': check.stage,
                         'evidence': str(check.layout.evidence / 'preflight.json')})
    print('Pre-flight: ' + ('PASS' if passed else 'FAIL'), flush=True)
    if passed and args.claude_sessionstart:
        options = argparse.Namespace(**vars(args))
        options.agent = 'claude'
        options = finish_options(parser, options, ['probe', 'claude'])
        probe = SessionStartProbe(options, ['orchestrator'])
        passed = probe.run()
        print('SessionStart probe: ' + ('PASS' if passed else 'FAIL'), flush=True)
        ticket = write_ticket(probe, standins, passed)
        print(f"ticket ({ticket['verdict']}): {probe.layout.evidence / 'ticket.json'}", flush=True)
        passed = ticket['verdict'] == 'PASS'
    return 0 if passed else 1


def write_ticket(probe, standins, probe_passed):
    """The ticket a paid run checks (run.py gate): PASS only when every stand-in pre-flight and the probe passed on one
    stage digest and one candidate; it names the claude program and launch options the probe ran, the owner and account
    it ran for, and the project settings its agents' folder would load (a paid run must find the same, and no hooks)."""
    candidate = candidate_identity(probe.args.candidate)
    same = all(s['stage'] == probe.stage for s in standins) and all(
        (read_json(s['evidence'], {}) or {}).get('candidate') == candidate for s in standins) and all(
        (read_json(s['evidence'], {}) or {}).get('isolation', 'strict') == probe.isolation for s in standins)
    ticket = {'format': 1, 'verdict': 'PASS' if probe_passed and same and all(s['ok'] for s in standins) else 'FAIL',
              'written': time.strftime('%Y-%m-%d %H:%M:%S'), 'relay': probe.relay_kind, 'candidate': candidate,
              'isolation': probe.isolation,   # one mode end to end (decision: trial-isolation)
              'claude': executable_identity(probe.claude), 'options': launch_options(SETTINGS), 'stage': probe.stage,
              'owner': account_identity(probe.args.owner_home),
              'project': probe.snapshot,   # validated immediately before the probe opened
              'standin': [{'shape': s['shape'], 'evidence': s['evidence']} for s in standins],
              'probe': {'evidence': str(probe.layout.evidence / 'preflight.json')}}
    write_json(probe.layout.evidence / 'ticket.json', ticket)
    return ticket


if __name__ == '__main__':
    sys.exit(main())
