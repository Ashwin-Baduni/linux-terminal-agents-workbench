#!/usr/bin/env python3
"""Run one trial script on a private tmux socket, collect its evidence and judge it.

  tools/trials/run.py --script pair                       a rehearsal: stand-in agents, the legacy relay
  tools/trials/run.py --script four --relay v4            the same on version 4 (needs packages E and F2)
  tools/trials/run.py --script questions-three --relay v4 a question that is answered, one that times out, a reply
                                                          and a wait held (scripts.py; one per shape, version 4 only)
  tools/trials/run.py --script pair --agent claude --paid --ticket TICKET
                                                          a live trial: Claude Haiku 5.5 at low effort, every role; the
                                                          ticket from preflight.py --claude-sessionstart must hold for
                                                          this candidate, claude program, options and stage

Start it through the machine's budget, from a shell outside tmux, with no screen:
  env -u DISPLAY -u TMUX -u TMUX_PANE WAYLAND_DISPLAY=no-screen \\
      agent-budget run --agent t --ram 3 --threads 3 --what "trial rehearsal" -- tools/trials/run.py --script pair

What it does: stages the candidate (--candidate, this checkout by default) into <run>/home with its own installer;
starts a tmux server on <run>/tmux.sock from a clean environment (the run's HOME, no screen, no session bus, traps for
power-off, services, dialogs, notifications and agents first on PATH); opens one visible pane per role, named Agent N,
each running the trial's launch line; joins them with the candidate's `agent-pair join` (the relay never starts an
agent); types the human's turns; stops on DONE or on a stop rule (a pane 2 responses beyond its plan, more than the
run's ceiling in all (scripts.py), 10 quiet minutes (20 for the questions scripts, whose question must time out), a
dead pane), always through `agent-pair end`; collects the
evidence; takes the owner's
fingerprints before and after (read only); judges the evidence with check.py. Watch or type at any time with the
attach command it prints. Exit 0 PASS, 1 FAIL, 2 INCONCLUSIVE, 3 the harness itself could not run.
"""
from __future__ import annotations

import argparse
import json
import os
from pathlib import Path
import shlex
import shutil
import subprocess
import sys
import time

if __package__ in (None, ''):
    sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from tools.trials import sealed  # noqa: E402
from tools.trials import check, scripts  # noqa: E402
from tools.trials.evidence import (  # noqa: E402
    hooks_from_relay, journal_for, notes_from_markdown, read_json, received_from_fake_log,
    received_from_transcript, tools_from_transcript, write_json, write_jsonl)
from tools.trials.sandbox import (  # noqa: E402
    DESKTOP_TMUX, REAL_HOME, REPO, Layout, Refused, Tmux, account_identity, candidate_identity, check_run_home,
    clean_env, default_runs_root, destination_problem, executable_identity, fingerprint, read_regular, stage,
    stage_digest, stop_leftovers, trial_settings, validate_project, write_private_project, write_traps)

FAKE_CLAUDE = REPO / 'tools/trials/fake_claude.py'
MODEL, EFFORT = 'claude-haiku-5-5', 'low'
SETTINGS = '<settings>'   # the launch options as a ticket records them: the run's own trial.json in its place
# What each pre-flight must have checked, and passed, for a paid run to start.
STANDIN_CHECKS = {'up', 'project-settings', 'inside', 'joined', 'traps', 'fingerprints'}
# Each run's private project is new to Claude, so it asks once whether the owner's own CLAUDE.md may import files from
# outside the folder (the owner's memory index). The harness answers with that dialog's own default, "No": nothing is
# granted, and the owner's memory stays out of the trial agents. Any other dialog is left alone, and the run stops as
# agents-not-up.
NO_EXTERNAL_IMPORTS = ('Allow external CLAUDE.md file imports?', '❯ No, disable external imports')
PROBE_CHECKS = {'project-settings', 'sessionstart', 'fingerprints', 'user-hooks', 'mcp-servers'}
# What the trial sets in each agent's own environment, beside the owner's HOME: Claude Code's switch for its advisor
# tool. --tools "" does not remove that tool, and with it a trial agent could consult a larger model.
CLAUDE_ENV = {'CLAUDE_CODE_DISABLE_ADVISOR_TOOL': '1'}
TMUX_CONF = '''# The trial's own tmux server: nothing from an attaching client's environment reaches its panes, a watcher who
# detaches never closes it, a pane whose agent exits stays on screen, and every pane shows its name.
set -g update-environment ""
set -g destroy-unattached off
set -g remain-on-exit on
set -g history-limit 100000
set -g mouse on
set -g pane-border-status top
set -g pane-border-format " #{@name} #{@role_label} "
'''


def claude_flags(settings):
    """The trial's Claude options (claude --help): the smallest model at low effort; setting sources limited to the
    project, so the owner's user and local settings (their hooks, plugins and auto-memory folder) stay out; the trial's
    own hooks from --settings; no MCP servers but --mcp-config's (none); no Claude in Chrome, whose browser tools
    Claude Code adds by itself where the owner has it on by default, whatever --strict-mcp-config and --tools say;
    permission prompts denied, never asked; and no built-in tools at all (--tools "" last, as it takes a list)."""
    return ['--model', MODEL, '--effort', EFFORT, '--setting-sources', 'project', '--settings', str(settings),
            '--strict-mcp-config', '--no-chrome', '--permission-mode', 'dontAsk', '--tools', '']


def launch_options(settings):
    """The launch line as a ticket records it: what the trial sets in the agent's environment, then its options."""
    return [*(f'{key}={value}' for key, value in CLAUDE_ENV.items()), *claude_flags(settings)]


class Session:
    """A run folder: the staged candidate, the traps, a private tmux server, one visible pane per role on the trial's
    launch line, and the relay that joins them. The pre-flight (preflight.py) uses it as it is; Trial adds a script."""

    def __init__(self, args, roles, plans=None):
        self.args, self.roles, self.plans = args, list(roles), plans or {}
        self.agent, self.relay_kind, self.claude = args.agent, args.relay, args.claude
        problem = destination_problem(args.run_dir, args.owner_home)   # before any folder of the run is made
        if problem:
            raise Refused(problem)
        self.layout = Layout(args.run_dir).make()
        check_run_home(self.layout.home, args.owner_home)
        self.env = clean_env(self.layout)
        self.tmux = Tmux(self.layout, self.env)
        self.panes, self.relay, self.stop, self.stage = {}, None, None, None
        self.started = time.time()
        self.isolation, self.server = getattr(args, 'isolation', 'strict'), None
        if self.isolation == 'sealed':
            if not sealed.available():
                raise Refused('the sealed mode needs bubblewrap (bwrap); run with --isolation strict on a quiet machine')
            if args.agent == 'claude' and not (sealed.PROVED or os.environ.get('WORKBENCH_SEALED_STAGE_2')):
                raise Refused('the sealed mode is not switched on for real Claude: its second stage has not passed')
            problem = sealed.token_problem(args.owner_home) if args.agent == 'claude' else ''
            if problem:
                raise Refused(problem)

    # --- small helpers ---------------------------------------------------------------------------------------------
    def say(self, text):
        print(time.strftime('%H:%M:%S') + ' ' + text, flush=True)

    def halt(self, reason, detail=''):
        if self.stop is None:
            self.stop = {'reason': reason, 'detail': detail}
            self.say(f'stopping: {reason}' + (f' ({detail})' if detail else ''))
        return False

    def status(self):
        return read_json(self.relay / 'status.json', {}) if self.relay else {}

    def events(self):
        return hooks_from_relay(self.relay) if self.relay else {}

    @staticmethod
    def responses(events):
        return {role: sum(1 for e in found if e.get('hook_event_name') in ('Stop', 'StopFailure')) for role, found in events.items()}

    def dead(self):
        return [role for role, pane in self.panes.items() if self.tmux.option(pane, 'pane_dead') == '1']

    def idle(self, role):
        return self.tmux.option(self.panes[role], '@workspace_turn') in ('idle', '') and not self.waiting_events()

    def waiting_events(self):
        folder = self.relay / 'events' if self.relay else None
        return bool(folder and folder.is_dir() and any(folder.glob('*.json')))

    # --- before the run ----------------------------------------------------------------------------------------------
    def prepare(self, expected=None):
        layout = self.layout
        self.say(f'run folder {layout.run}')
        write_json(layout.evidence / 'fingerprints' / 'before.json',
                   fingerprint(self.args.owner_home, self.args.desktop_tmux, sealed=self.isolation == 'sealed'))
        write_traps(layout)
        stage(self.args.candidate, layout, self.env, self.say)
        trial_settings(self.args.candidate, layout)
        write_private_project(layout.project)   # the agents' folder, with its fixed project settings
        self.stage = stage_digest(layout.home)   # fresh, before any agent or relay runs in it
        if expected is not None:
            write_json(layout.evidence / 'expected.json', expected)
        (layout.run / 'tmux.conf').write_text(TMUX_CONF)

    def launch_line(self, role):
        """The pane's command: the trial's launch line, with the owner's HOME for Claude's sign-in only and the
        trial's own switches (CLAUDE_ENV)."""
        prefix = {'HOME': str(self.args.owner_home), **CLAUDE_ENV}
        if self.agent == 'claude':
            binary = self.claude
        else:
            kind, plan = self.plans[role]
            prefix.update(FAKE_ROLE=kind, FAKE_PLAN=json.dumps(plan), FAKE_LOG=str(self.layout.agents / role))
            if os.environ.get('FAKE_IMPORTS_DIALOG'):    # a test: the stand-in first shows Claude's imports dialog
                prefix['FAKE_IMPORTS_DIALOG'] = '1'
            binary = str(FAKE_CLAUDE)
        return 'exec ' + shlex.join(['env', *[f'{key}={value}' for key, value in prefix.items()], binary,
                                     *self.flags(role)])

    def flags(self, role):
        return claude_flags(self.layout.settings)

    def open_panes(self):
        """One pane per role in one window, named Agent N; True once each agent's own SessionStart hook reached the run's
        socket (the Workspace hook marks the pane as Claude's)."""
        tmux, layout = self.tmux, self.layout
        if self.isolation == 'sealed' and self.server is None:   # every process of the run starts inside the namespace
            shown = sealed.program_folders(self.env.get('PATH', ''), layout.run, self.args.owner_home)
            self.server = sealed.Server(layout, self.args.owner_home, self.claude if self.agent == 'claude' else None,
                                        self.env, shown=shown + (() if self.agent == 'claude' else (REPO,)))
            self.server.start(layout.run / 'tmux.conf')
        first = tmux('-f', str(layout.run / 'tmux.conf'), 'new-session', '-d', '-P', '-F', '#{pane_id}', '-s', 'trial',
                     '-n', 'Trial', '-x', '240', '-y', '60', '-c', str(layout.project), self.launch_line(self.roles[0]))
        self.panes[self.roles[0]] = first
        for role in self.roles[1:]:
            self.panes[role] = tmux('split-window', '-h', '-P', '-F', '#{pane_id}', '-t', first, '-c', str(layout.project),
                                    self.launch_line(role))
            tmux('select-layout', '-t', first, 'tiled')
        for number, role in enumerate(self.roles, 1):
            tmux('set-option', '-p', '-t', self.panes[role], '@name', f'Agent {number}')
        self.say('watch or type: ' + shlex.join(['tmux', '-S', str(layout.socket), 'attach']))
        deadline = time.monotonic() + self.args.up_seconds
        declined = {}   # pane: (Enters sent, when the next may go)
        while time.monotonic() < deadline:
            down = [role for role, pane in self.panes.items() if self.tmux.option(pane, '@workspace_agent') != 'claude']
            if not down:
                self.say("every agent is up; its own hook reached this run's socket")
                return True
            for role in down:
                pane = self.panes[role]
                sent, due = declined.get(pane, (0, 0.0))
                # An Enter typed while the dialog is still being drawn can be lost, so it goes again every two seconds
                # while the dialog stays on screen, five times at most; it stops once the agent is up.
                if sent < 5 and time.monotonic() >= due and all(
                        mark in (self.tmux('capture-pane', '-p', '-t', pane, check=False) or '') for mark in NO_EXTERNAL_IMPORTS):
                    self.tmux('send-keys', '-t', pane, 'Enter')
                    declined[pane] = (sent + 1, time.monotonic() + 2)
                    if not sent:
                        self.say(f"the {role}: external CLAUDE.md imports declined (the dialog's own default)")
            if self.dead():
                return self.halt('pane-dead', ', '.join(self.dead()))
            time.sleep(0.5)
        return self.halt('agents-not-up', 'no SessionStart through the trial hooks from: ' + ', '.join(down))

    def join(self, task):
        command = [str(self.layout.home / '.local/bin/agent-pair'), 'join']
        if scripts.SHAPE.get(getattr(self, 'script', ''), getattr(self, 'shape', '')) == 'three' \
                or getattr(self, 'shape', '') == 'three':
            command += ['--shape', 'three']   # always named, never guessed from the roles (decision: relay-of-three)
        for role in self.roles:
            command += [f'--{role}-pane', self.panes[role]]
        if task:
            command += ['--task', task]
        # Named both ways: version 4 is the default since release v4, so a legacy run must ask for legacy.
        command += ['--protocol', '4' if self.relay_kind == 'v4' else 'legacy']
        result = subprocess.run(command, env=self.env, cwd=self.layout.home, capture_output=True, text=True, timeout=60)
        if result.returncode or not result.stdout.strip():
            return self.halt('join-refused', (result.stderr or result.stdout).strip()[-300:])
        self.relay = Path(result.stdout.strip().splitlines()[-1])
        if not self.relay.resolve().is_relative_to(self.layout.home.resolve()):
            raise Refused(f"the relay folder {self.relay} is outside the run's home")
        self.say(f'joined: {self.relay}')
        return True

    # --- after the run ---------------------------------------------------------------------------------------------------
    def shutdown(self, on):
        """The PC-wide shutdown choice of the run's own home (its power-off is a trap): a script that runs a relay with
        it on (pair-open-end). Switched off again before the run ends (end())."""
        result = subprocess.run([str(self.layout.home / '.local/bin/agent-pair'), 'shutdown', 'on' if on else 'off'],
                                env=self.env, cwd=self.layout.home, capture_output=True, text=True, timeout=60)
        self.shutdown_on = on and not result.returncode
        self.say(f"agent-pair shutdown {'on' if on else 'off'}: exit {result.returncode}")
        return not result.returncode or self.halt('shutdown-refused', (result.stderr or result.stdout).strip()[-300:])

    def end(self):
        """Always through agent-pair end; then the farewells get a minute to be answered."""
        if getattr(self, 'shutdown_on', False):
            self.shutdown(False)   # never left on: the run's power-off would be reached after its countdown
        if not self.relay:
            return
        # A relay that stopped by itself tells each agent it is off (status 'farewell'); ending it sooner cuts that short.
        deadline = time.monotonic() + 60
        while time.monotonic() < deadline and self.status().get('mode') == 'stopped' and 'farewell' not in self.status():
            time.sleep(0.5)
        self.capture('before-end')
        result = subprocess.run([str(self.layout.home / '.local/bin/agent-pair'), 'end', str(self.relay)], env=self.env,
                                cwd=self.layout.home, capture_output=True, text=True, timeout=120)
        self.say(f'agent-pair end: exit {result.returncode}')
        # The farewells' answers: every pane idle for three seconds in a row (a turn may take a moment to start).
        deadline, calm = time.monotonic() + 60, 0
        time.sleep(2)
        while time.monotonic() < deadline and calm < 3:
            idle = all(self.tmux.option(pane, '@workspace_turn') in ('idle', '') for pane in self.panes.values())
            calm = calm + 1 if idle else 0
            time.sleep(1)

    def capture(self, suffix=''):
        folder = self.layout.evidence / 'panes'
        folder.mkdir(parents=True, exist_ok=True)
        config = read_json(self.relay / 'config.json', {}) if self.relay else {}
        targets = dict(self.panes, **({'relay': config['relay_pane']} if config.get('relay_pane') else {}))
        for role, pane in targets.items():
            text = self.tmux('capture-pane', '-p', '-J', '-S', '-', '-E', '-', '-t', pane, check=False)
            if text:
                (folder / (role + (f'-{suffix}' if suffix else '') + '.txt')).write_text(text + '\n')

    def close(self):
        """The server and everything the run started end; then the owner's state is fingerprinted again."""
        self.tmux.kill()
        if self.server:
            self.server.stop()
        left = stop_leftovers(self.layout.run)
        if left:
            self.say(f'stopped {len(left)} process(es) the run left behind')
        after = fingerprint(self.args.owner_home, self.args.desktop_tmux, since=self.started,
                            sealed=self.isolation == 'sealed')
        write_json(self.layout.evidence / 'fingerprints' / 'after.json', after)
        return after


class Trial(Session):
    """One run of one script, judged by check.py."""

    def __init__(self, args):
        self.script = args.script
        super().__init__(args, scripts.ROLES[args.script],
                         scripts.fake_plans(args.script, args.relay) if args.agent == 'fake' else {})
        self.planned = scripts.planned(self.script, self.relay_kind)
        self.scripted, self.provider_errors, self.refused_transcripts = [], [], {}

    def gate(self):
        """Before the first paid turn: the ticket from preflight.py must show both pre-flights (the stand-ins for this
        script's shape, and the SessionStart probe) passed on this candidate (commit and changes), this claude program
        (path and digest), these launch options and this stage, each read from its own evidence file. Missing or
        unreadable evidence refuses (Refused) and no pane opens."""
        ticket = read_json(self.args.ticket) if self.args.ticket else None
        if not isinstance(ticket, dict):
            raise Refused(f'the pre-flight ticket {self.args.ticket} cannot be read: a paid run needs both pre-flights '
                          'passed first (preflight.py --claude-sessionstart writes the ticket)')
        candidate, claude = candidate_identity(self.args.candidate), executable_identity(self.claude)
        options, problems = launch_options(SETTINGS), []
        owner = account_identity(self.args.owner_home)
        # The private project, validated right before the panes open in it: the snapshot must be the ticket's.
        project, refused = validate_project(self.layout.project, self.args.owner_home)
        if ticket.get('verdict') != 'PASS':
            problems.append('the pre-flight did not pass')
        for key, mine, what in (('candidate', candidate, 'another commit or other changes in the candidate'),
                                ('claude', claude, 'another claude program'), ('options', options, 'other launch options'),
                                ('stage', self.stage, 'another stage'), ('owner', owner, 'another owner home or account'),
                                ('project', project, 'other project settings for the agents\' folder')):
            if ticket.get(key) != mine:
                problems.append(f'the ticket names {what}')
        if refused:
            problems.append("the paid run's private project is not the validated one: " + '; '.join(refused))
        shape = scripts.SHAPE[self.script]
        standin = next((s for s in ticket.get('standin') or [] if isinstance(s, dict) and s.get('shape') == shape), None)
        probe = ticket.get('probe') if isinstance(ticket.get('probe'), dict) else None
        if not standin:
            problems.append(f'the ticket holds no stand-in pre-flight for the {self.script}')
        if not probe:
            problems.append('the ticket holds no SessionStart probe')
        for what, found, needed in (('stand-in pre-flight', standin, STANDIN_CHECKS), ('SessionStart probe', probe, PROBE_CHECKS)):
            if not found:
                continue
            data = read_json(found.get('evidence')) if found.get('evidence') else None
            if not isinstance(data, dict) or not isinstance(data.get('checks'), list):
                problems.append(f"the {what}'s evidence {found.get('evidence')} cannot be read")
                continue
            names = {c.get('check') for c in data['checks']}
            failed = sorted({c.get('check') for c in data['checks'] if not c.get('ok')} | (needed - names))
            if failed:
                problems.append(f'the {what} did not pass ({", ".join(map(str, failed))})')
            if data.get('stage') != self.stage:
                problems.append(f'the {what} ran on another stage')
            if data.get('candidate') != candidate:
                problems.append(f'the {what} ran on another commit or with other changes')
            if data.get('relay') != self.relay_kind:
                problems.append(f"the {what} ran the {data.get('relay')} relay, not the {self.relay_kind}")
            if what == 'SessionStart probe' and (data.get('claude') != claude or data.get('options') != options):
                problems.append('the SessionStart probe ran another claude program or other launch options')
            if what == 'SessionStart probe' and (data.get('owner') != owner or data.get('project') != project):
                problems.append('the SessionStart probe ran for another owner or with other project settings')
        if ticket.get('isolation', 'strict') != self.isolation:
            problems.append(f"the ticket was written in the {ticket.get('isolation', 'strict')} mode, not the "
                            f'{self.isolation} one')
        if self.isolation == 'strict':   # sealed: the owner's working relays run beside it (decision: trial-isolation)
            problems += self.owner_relays()
        if problems:
            raise Refused('a paid run needs both pre-flights passed on this candidate, claude program, launch options and '
                          'stage: ' + '; '.join(problems))
        self.say('the pre-flight ticket holds for this candidate, claude program, launch options and stage')

    def owner_relays(self):
        """A relay of the owner's that runs rewrites its status in the state the fingerprints cover: refuse a paid run."""
        from installer import relays
        try:
            found = relays.running(self.args.owner_home)
        except relays.Uncertain as error:
            return [f"whether a relay of the owner's runs cannot be told ({error})"]
        return [f"{len(found)} relay(s) of the owner's run: end them first"] if found else []

    def type_into(self, role, text):
        if not self.watch(lambda: self.idle(role), f'the {role} to be idle'):
            return False
        pane = self.panes[role]
        self.tmux('send-keys', '-t', pane, '-l', text)
        time.sleep(0.5)
        self.tmux('send-keys', '-t', pane, 'Enter')
        self.scripted.append({'at': time.strftime('%H:%M:%S'), 'role': role, 'text': text})
        self.say(f'typed to the {role}: {text[:70]}')
        return True

    def control(self, command):
        """Pause or Resume as the person does, through agent-pair in the run's home. The harness notes how many events
        each member had then, so the checker can judge what was typed in between (decision:
        a-paused-relay-types-its-checkpoint)."""
        events = {role: len(found) for role, found in self.events().items()}
        result = subprocess.run([str(self.layout.home / '.local/bin/agent-pair'), command, str(self.relay)],
                                env=self.env, cwd=self.layout.home, capture_output=True, text=True, timeout=30)
        self.scripted.append({'at': time.strftime('%H:%M:%S'), 'control': command, 'events': events})
        self.say(f'agent-pair {command}: exit {result.returncode}')
        return not result.returncode or self.halt('control-refused', (result.stderr or result.stdout).strip()[-300:])

    def compact(self, role):
        """Type /compact to a member, as the person does, and wait for its SessionStart with source compact."""
        def compactions():
            return sum(1 for e in self.events().get(role, []) if e.get('hook_event_name') == 'SessionStart'
                       and e.get('source') == 'compact')
        before = compactions()
        return self.type_into(role, '/compact') and self.watch(lambda: compactions() > before,
                                                                f'the {role} to be compacted')

    def record(self):
        """The questions in the relay's record (questions.json, revision 4), [] before there is one."""
        found = read_json(self.relay / 'questions.json', {}) if self.relay else {}
        return [q for q in (found or {}).get('questions') or [] if isinstance(q, dict)]

    def answered(self, role, mark):
        """Whether a prompt holding mark reached the role and a Stop of that role came after it."""
        seen = False
        for event in self.events().get(role, []):
            if event.get('hook_event_name') == 'UserPromptSubmit' and mark in (event.get('prompt') or ''):
                seen = True
            elif seen and event.get('hook_event_name') == 'Stop':
                return True
        return False

    def watch(self, until, what):
        """Poll until the condition holds, or a stop rule ends the run (False)."""
        quiet, deadline = self.args.quiet_minutes * 60, self.started + self.args.max_minutes * 60
        seen, changed = None, time.monotonic()
        while True:
            if self.stop:
                return False
            if until():
                return True
            events = self.events()
            count = sum(len(found) for found in events.values())
            if count != seen:
                seen, changed = count, time.monotonic()
            for event in (e for found in events.values() for e in found if e.get('hook_event_name') == 'StopFailure'):
                record = {'role': event.get('role'), 'error': event.get('error'), 'event': event.get('event_id')}
                if record not in self.provider_errors:
                    self.provider_errors.append(record)
            responses = self.responses(events)
            over = [f'the {role}: {responses.get(role, 0)} responses, plan {plan}' for role, plan in self.planned.items()
                    if responses.get(role, 0) > plan + scripts.SLACK]
            if over:
                return self.halt('ceiling', '; '.join(over))
            if sum(responses.values()) > scripts.run_ceiling(self.planned):
                return self.halt('ceiling', f'{sum(responses.values())} responses in all')
            if self.dead():
                return self.halt('pane-dead', ', '.join(self.dead()))
            status = self.status()
            if status.get('mode') == 'stopped' and what != 'the relay to stop':
                return self.halt('relay-stopped', f"{status.get('reason')} while waiting for {what}")
            if time.monotonic() - changed > quiet:
                return self.halt('provider-error' if self.provider_errors else 'quiet',
                                 f'no new event for {quiet / 60:g} minutes')
            if time.time() > deadline:
                return self.halt('provider-error' if self.provider_errors else 'timeout', f'{self.args.max_minutes:g} minutes')
            time.sleep(1)

    def run_steps(self):
        for step in scripts.steps(self.script, self.relay_kind):
            if step['do'] == 'join':
                ok = self.join(step['task'])
            elif step['do'] == 'type':
                ok = self.type_into(step['role'], self.filled(step))
            elif step['do'] == 'shutdown':
                ok = self.shutdown(step['on'])
            elif step['do'] == 'control':
                ok = self.control(step['command'])
            elif step['do'] == 'wait-mode':
                ok = self.watch(lambda s=step: self.status().get('mode') == s['mode'], f"the relay to be {step['mode']}")
            elif step['do'] == 'compact':
                ok = self.compact(step['role'])
            elif step['do'] == 'quiet':
                until = time.monotonic() + step['seconds']
                ok = self.watch(lambda u=until: time.monotonic() >= u, f"{step['seconds']} seconds of a paused relay")
            elif step['do'] == 'wait-record':   # the questions scripts: so many questions in the relay's record
                ok = self.watch(lambda s=step: len(self.record()) >= s['count'], f"{step['count']} questions asked")
            elif step['do'] == 'wait-answered':   # a prompt holding the mark reached the role, and that turn ended
                ok = self.watch(lambda s=step: self.answered(s['role'], s['mark']) and self.idle(s['role']),
                                f"the {step['role']}'s turn on {step['mark']!r}")
            elif step['do'] == 'wait-responses':
                ok = self.watch(lambda s=step: self.responses(self.events()).get(s['role'], 0) >= s['count']
                                and self.idle(s['role']), f"{step['count']} responses from the {step['role']}")
            else:
                ok = self.watch(lambda: self.status().get('mode') == 'stopped', 'the relay to stop')
                if ok:
                    reason = self.status().get('reason')
                    self.halt('done' if reason == 'done' else 'relay-stopped', '' if reason == 'done' else str(reason))
            if not ok:
                return

    def filled(self, step):
        """The text a step types. With 'first': the first ordinary question that role asked, by its number in the
        relay's record, stands for {question} (the questions scripts; decision: rules-revision-5)."""
        if 'first' not in step:
            return step['text']
        asked = sorted((q for q in self.record() if q.get('by') == step['first'] and not q.get('blocking')),
                       key=lambda q: q.get('id') or 0)
        return step['text'].replace('{question}', f"Q{asked[0]['id']}" if asked else 'the first one')

    def journal_view(self):
        """Version 4's journal as the candidate's own reader gives it (package E's journal_view), if it has one."""
        if self.relay_kind != 'v4' or not self.relay:
            return None
        code = ('import json, sys; sys.path.insert(0, sys.argv[1]); from wb_relay.runtime.journal import journal_view; '
                'print(json.dumps(journal_view(sys.argv[2])))')
        lib = self.layout.home / '.local/share/workbench/lib/current'
        result = subprocess.run([sys.executable, '-I', '-c', code, str(lib), str(self.relay)], env=self.env,
                                capture_output=True, text=True, timeout=60)
        try:
            return json.loads(result.stdout) if result.returncode == 0 else None
        except ValueError:
            return None

    def transcript_rows(self, role, events, pane_transcript):
        """(what the role received, '') from its transcript, copied into the evidence only once it is the trial
        session's own: the transcript the role's last hook event names, named for that event's session, the one the
        Workspace hook recorded on the role's pane, and holding no line of another session. ([], why) otherwise: nothing
        else of the owner's ~/.claude is read into the evidence."""
        named = [e for e in events if e.get('transcript_path') and e.get('session_id')]
        if not named:
            return [], 'no hook event names its transcript and session'
        path, session = Path(named[-1]['transcript_path']), named[-1]['session_id']
        if path.stem != session:
            return [], f'the transcript is not named for the session {session}'
        if str(path) != (pane_transcript or ''):
            return [], "the transcript is not the one the Workspace hook recorded on the pane"
        # One read of a regular file (never through a link); those same bytes are checked and copied. Sealed: the
        # file is read from the run's private folder, never from a host file of the same name.
        if self.isolation == 'sealed':
            path = sealed.private_transcript(path, self.layout.run, self.args.owner_home)
        try:
            data = read_regular(path)
        except OSError:
            data = None
        if data is None:
            return [], 'the transcript is not a regular file that can be read'
        sessions = set()
        for line in data.splitlines():
            try:
                row = json.loads(line)
            except ValueError:
                continue
            if isinstance(row, dict) and row.get('sessionId'):
                sessions.add(row['sessionId'])
        if session not in sessions:
            return [], f'no line of the transcript says it is the session {session}'
        if sessions - {session}:
            return [], 'the transcript holds lines of another session'
        copy = self.layout.evidence / 'transcripts' / f'{role}.jsonl'
        copy.parent.mkdir(parents=True, exist_ok=True)
        copy.write_bytes(data)
        # The tools that transcript says the agent was given and called: the checker fails a run that shows either.
        write_json(self.layout.evidence / 'tools' / f'{role}.json', tools_from_transcript(copy))
        return received_from_transcript(copy), ''

    def collect(self):
        ev, by_role = self.layout.evidence, self.events()
        self.capture()
        if self.relay and self.relay.is_dir():
            shutil.copytree(self.relay, ev / 'relay', dirs_exist_ok=True, symlinks=True)
        received = {}
        for role in self.roles:
            write_jsonl(ev / 'hooks' / f'{role}.jsonl', by_role.get(role, []))
            if self.agent == 'fake':
                rows = received_from_fake_log(self.layout.agents / role / f'fake-{self.plans[role][0]}.jsonl')
            else:
                rows, why = self.transcript_rows(role, by_role.get(role, []),
                                                 self.tmux.option(self.panes[role], '@workspace_transcript'))
                if why:
                    self.refused_transcripts[role] = why
                    self.say(f'the {role}\'s transcript was not copied: {why}')
            write_jsonl(ev / 'received' / f'{role}.jsonl', rows)
            received[role] = sum(1 for row in rows if row['kind'] == 'reply')
        notes = (self.relay / 'notes.md').read_text() if self.relay and (self.relay / 'notes.md').is_file() else ''
        write_json(ev / 'notes.json', notes_from_markdown(notes))
        journal = journal_for(self.relay, self.journal_view()) if self.relay else {'kind': 'none', 'limits': ['everything'],
                                                                                    'end': {}}
        write_json(ev / 'journal.json', journal)
        visible = set(self.tmux('list-panes', '-a', '-F', '#{pane_id}', check=False).split())
        write_json(ev / 'harness.json', {
            'format': 1, 'script': self.script, 'relay': self.relay_kind, 'agent': self.agent, 'run': str(self.layout.run),
            'isolation': self.isolation,
            'candidate': str(self.args.candidate), 'revision': _revision(self.args.candidate),
            'attach': shlex.join(['tmux', '-S', str(self.layout.socket), 'attach']),
            'launch': ('' if self.agent == 'claude' else 'stand-in: ') + self.launch_line(self.roles[0]),
            'panes': {role: {'pane': pane, 'name': self.tmux.option(pane, '@name'), 'visible': pane in visible}
                      for role, pane in self.panes.items()},
            'responses': received, 'stop': self.stop or {'reason': 'unknown'}, 'repairs': 0, 'standins': ['notify-send'],
            'scripted': self.scripted, 'provider_errors': self.provider_errors, 'relay_folder': str(self.relay or ''),
            'transcripts_refused': self.refused_transcripts,
            'started': time.strftime('%Y-%m-%d %H:%M:%S', time.localtime(self.started)),
            'ended': time.strftime('%Y-%m-%d %H:%M:%S')})

    def run(self):
        try:
            self.prepare(scripts.expected(self.script, self.relay_kind, self.agent))
            if self.agent == 'claude':
                self.gate()   # raises Refused before any pane opens
            if self.open_panes():
                self.run_steps()
            self.end()
            self.collect()
        finally:
            self.close()
        report = check.check(self.layout.evidence)
        write_json(self.layout.evidence / 'verdict.json', {'verdict': report.verdict,
                                                           'findings': [vars(f) for f in report.findings]})
        print(report.text(), flush=True)
        print('evidence: ' + str(self.layout.evidence), flush=True)
        return report


def _revision(candidate):
    result = subprocess.run(['git', '-C', str(candidate), 'rev-parse', 'HEAD'], capture_output=True, text=True, check=False)
    return result.stdout.strip() or None


def common_options(parser):
    """The options a trial and a pre-flight share."""
    parser.add_argument('--relay', choices=('legacy', 'v4'), default='legacy')
    parser.add_argument('--run', help="the run folder's name (default: what, script or shape, relay and the time)")
    parser.add_argument('--runs-root', type=Path, default=None, help='default: the private trial root '
                        '~/.local/state/workbench/trials, outside every folder OpenCode can bind')
    parser.add_argument('--candidate', type=Path, default=REPO, help='the checkout to stage (default: this one)')
    parser.add_argument('--owner-home', type=Path, default=REAL_HOME, help="whose state is fingerprinted, and the HOME a "
                        "real Claude signs in from (default: yours)")
    parser.add_argument('--desktop-tmux', type=Path, default=DESKTOP_TMUX, help='the desktop tmux folder to fingerprint')
    parser.add_argument('--claude', help='the claude program (default: the one on your PATH)')
    parser.add_argument('--up-seconds', type=float, default=None, help='how long the agents may take to start')
    parser.add_argument('--isolation', choices=sealed.ISOLATIONS, default='strict',
                        help='strict: a quiet machine, no relay of the owner\'s running (the default); sealed: the run in '
                             'its own namespace, beside the owner\'s working relays (decision: trial-isolation)')


def finish_options(parser, args, what):
    if args.agent == 'claude':
        args.claude = args.claude or shutil.which('claude')
        if not args.claude:
            parser.error('no claude program found; give --claude PATH')
        # Absolute, but not resolved: Claude's installer links `claude` to a file named for its version, and the relay
        # knows an agent by the name it was started as, so the pane must start it as `claude`.
        args.claude = str(Path(args.claude).absolute())
    if args.up_seconds is None:
        args.up_seconds = 180 if args.agent == 'claude' else 30
    root = args.runs_root or default_runs_root()
    name = args.run or '-'.join([*what, args.relay, time.strftime('%H%M%S')])
    args.run_dir = (root / f"v4-{time.strftime('%Y-%m-%d')}" / name).absolute()
    if args.run_dir.exists():
        parser.error(f'{args.run_dir} exists; earlier runs are kept: choose another --run')
    return args


def parse(argv=None):
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument('--script', choices=sorted(scripts.ROLES), required=True)
    parser.add_argument('--agent', choices=('fake', 'claude'), default='fake', help='stand-in agents (free) or Claude')
    parser.add_argument('--paid', action='store_true', help='needed with --agent claude: the run spends tokens')
    parser.add_argument('--ticket', type=Path, help='needed with --agent claude: the ticket preflight.py '
                        '--claude-sessionstart wrote when both pre-flights passed')
    parser.add_argument('--quiet-minutes', type=float, default=None,
                        help='10; the questions scripts 20, so a question can time out (decision: rules-revision-4)')
    parser.add_argument('--max-minutes', type=float, default=40)
    common_options(parser)
    args = parser.parse_args(argv)
    if args.quiet_minutes is None:
        args.quiet_minutes = scripts.QUESTIONS_QUIET if args.script in scripts.QUESTIONS else 10
    if args.agent == 'claude' and not args.paid:
        parser.error('--agent claude spends tokens: add --paid (after the pre-flight passed)')
    if args.agent == 'claude' and not args.ticket:
        parser.error('--agent claude needs --ticket: run preflight.py --claude-sessionstart first; its ticket ties the '
                     'paid run to the candidate, the claude program, the launch options and the stage it checked')
    return finish_options(parser, args, ['trial' if args.agent == 'claude' else 'rehearsal', args.script])


def main(argv=None):
    args = parse(argv)
    for key in ('DISPLAY', 'TMUX', 'TMUX_PANE'):
        if os.environ.get(key):
            print(f'run.py: {key} is set; it is left out of the run, which opens no window and no client.', flush=True)
    try:
        report = Trial(args).run()
    except (Refused, RuntimeError, OSError, subprocess.SubprocessError) as error:
        print(f'run.py: {error}', file=sys.stderr, flush=True)
        return 3
    return {'PASS': 0, 'FAIL': 1, 'INCONCLUSIVE': 2}[report.verdict]


if __name__ == '__main__':
    sys.exit(main())
