#!/usr/bin/env python3
"""The restore drill: install, save, upgrade, reopen and roll back in a staged scratch home, with stand-in agents on a
private tmux socket. Nothing of the owner's is read or written; it needs no window and no tokens.

  tools/trials/restore_drill.py                         old = v3.0.4, candidate = this checkout
  tools/trials/restore_drill.py --old v3.0.3            any release name, git revision or checkout folder
  tools/trials/restore_drill.py --with-v4               also the version-4 steps (skipped, with the reason, until the
                                                        candidate has package E's runtime and F2's --protocol)

Steps, each a check:
  1. install the old version into <drill>/home (its own installer, --target-home);
  2. start a pair, four agents on version 2 and four on version 3 under the rules from before version 4 (and, when the
     old version runs version 4, a version-4 pair), each in a Workspace session of its own, joined by agent-pair join
     from running stand-ins, and let each reach a resting state with every member's conversation known; save the
     Workspace (workspace-control snapshot), close the sessions (the window's X) and save again;
  3. upgrade: install the candidate (a candidate that installs the same files changes nothing, and has nothing to roll
     back);
  4. reopen each saved session (the Workspace's restore_workspace): each relay comes back paused, every member resumed
     on its own conversation. A candidate that no longer runs the old rules brings those members back as plain chats,
     says so once, naming the reason, and leaves the relay folder as it was; a version-4 pair still comes back paused;
  5. close, roll back the upgrade (--rollback last), check the old files are back, reopen again: the same, except that
     a relay already given back as plain chats stays plain chats, with nothing more to say;
  6. (--with-v4, from an old version without version 4) a version-4 pair whose relay is killed after its request's
     attempt is journalled and typed, and before its receipt is seen (the coder's hook holds the prompt back); roll
     back: the older agent-pair refuses it in its own words ("does not run (pair, protocol 4) ... Nothing was changed") and every file and folder of the relay,
     at every depth, stays as it was; reinstall the candidate, reopen, Resume, deliver unrelated work to the coder, and
     check the original request stays one attempt, visibly uncertain (journal view and strip), typed exactly once;
  7. (--with-v4, a candidate under rules revision 8 or later) a version-4 pair closed while its coder is idle and holds
     the request: reopened, nothing is typed before Resume; at Resume the coder gets its check-in at once, once, and
     the request is not sent again.
Exit 0 when every check passes (a skipped step says why), 1 otherwise.
"""
from __future__ import annotations

import argparse
import contextlib
import hashlib
import io
import json
import os
from pathlib import Path
import re
import shlex
import signal
import sqlite3
import subprocess
import sys
import tarfile
import time
import uuid

if __package__ in (None, ''):
    sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from tools.trials.evidence import fingerprint_changes, hooks_from_relay, read_json, read_jsonl, write_json  # noqa: E402
from tools.trials.sandbox import (  # noqa: E402
    COMPONENTS, REAL_HOME, REPO, Layout, Refused, Tmux, clean_env, default_runs_root, destination_problem, file_tree,
    leftovers, stop_leftovers, write_traps)

FAKE = REPO / 'tests/agents/fake_agent.py'
DRILL_CONF = '''set -g update-environment ""
set -g destroy-unattached off
set -g history-limit 20000
'''
FOUR = ['orchestrator', 'researcher', 'auditor', 'coder']
# Each saved relay: its shape, its four-agent protocol, the task, the stand-ins' plans (role -> kind, plan) and the
# responses each role gives before the relay rests (the orchestrator waits on its own work, every conversation known).
RELAYS = {   # the rules from before version 4
    'pair': {'roles': ['orchestrator', 'coder'], 'protocol': None, 'task': 'Check the logs and report.',
             'plans': {'orchestrator': ('orchestrator', {'orchestrator': ['Step 1: check the logs.',
                                                                          'Thinking it over.\nPAIR-WAIT 30m']}),
                       'coder': ('coder', {'coder': 'Done: {first_line}', 'no_files': True})},
             'rest': {'orchestrator': 2, 'coder': 2}},
    'four2': {'roles': FOUR, 'protocol': 2, 'task': 'Find and fix the misses.',
              'plans': {'orchestrator': ('orchestrator', {'orchestrator': ['READY', 'Researcher: check the logs.',
                                                                           'Thinking it over.\nPAIR-WAIT 30m']}),
                        'researcher': ('coder', {'no_files': True}), 'auditor': ('orchestrator', {'orchestrator': ['READY']}),
                        'coder': ('coder', {'no_files': True})},
              'rest': {'orchestrator': 3, 'researcher': 2, 'auditor': 1, 'coder': 1}},
    'four3': {'roles': FOUR, 'protocol': 3, 'task': 'Find and fix the misses.',
              'plans': {'orchestrator': ('orchestrator', {'orchestrator': ['READY', 'PAIR-REQUEST researcher\nCheck the logs.',
                                                                           'PAIR-WAIT 30m\nThinking it over.']}),
                        'researcher': ('coder', {'no_files': True}), 'auditor': ('orchestrator', {'orchestrator': ['READY']}),
                        'coder': ('coder', {'no_files': True})},
              'rest': {'orchestrator': 3, 'researcher': 2, 'auditor': 1, 'coder': 1}},
}
V4_PAIR = {'roles': ['orchestrator', 'coder'], 'protocol': None, 'task': 'Double 17.',
           'plans': {'orchestrator': ('orchestrator', {'orchestrator': ['READY', 'PAIR-REQUEST coder\nDouble 17.',
                                                                        'PAIR-NOTHING']}),
                     'coder': ('coder', {'coder_script': ['34'], 'no_files': True})},
           'rest': {'orchestrator': 2, 'coder': 1}}
V4_NEEDS = ('payload/agents/lib/wb_relay/runtime/adapter.py', 'payload/agents/lib/wb_relay/selection.py')
V4_REQUEST, V4_OTHER = 'Double 17.', 'Say hello.'
# The older agent-pair's own refusal of a relay saved under rules it does not run (wb_relay/dispatch.py UnknownProtocol,
# the same in v3.0.3 and v3.0.4).
OLD_REFUSAL = re.compile(r'does not run \(pair, protocol 4\).*Nothing was changed', re.S)
# The coder's hook in the crash step: its prompt for the request is reported only once the release file exists (at most
# two minutes), so the relay can be killed after typing the request and before seeing it received.
SLOW_HOOK = '''#!/usr/bin/env python3
import os, subprocess, sys, time
data = sys.stdin.read()
if '"UserPromptSubmit"' in data and {marker!r} in data:
    deadline = time.monotonic() + 120
    while not os.path.exists({release!r}) and time.monotonic() < deadline:
        time.sleep(0.2)
done = subprocess.run([{hook!r}, 'hook'], input=data, text=True, capture_output=True)
sys.stdout.write(done.stdout)
'''


def old_refusal(text):
    """Whether an older agent-pair's error is its refusal of protocol 4 (and nothing else)."""
    return bool(OLD_REFUSAL.search(text or ''))


def still_uncertain(view, delivery_id):
    """(True, '') when the delivery with this id is, in the journal view as it is now, one attempt in state uncertain;
    else (False, why). By id: another delivery's state or a warning once written to the log says nothing about it."""
    found = [d for d in (view or {}).get('deliveries') or [] if d.get('id') == delivery_id]
    if len(found) != 1:
        return False, f'the journal holds {len(found)} delivery with the id {delivery_id}'
    attempts = found[0].get('attempts') or []
    states = [a.get('state') for a in attempts]
    if states != ['uncertain']:
        return False, f'{delivery_id} has the attempt states {states}, not one uncertain attempt'
    return True, ''


def v4_available(candidate):
    """(True, '') when the candidate carries version 4's runtime and selection, else (False, why)."""
    missing = [rel for rel in V4_NEEDS if not (Path(candidate) / rel).is_file()]
    return (not missing, '' if not missing else 'version 4 is not in the candidate yet (no ' + ', '.join(missing)
            + "): it needs package E's Route4 runtime and package F2's --protocol 4")


def v4_rules(tree):
    """The rules revision this version gives a new version-4 relay (0: it has none)."""
    path = Path(tree) / 'payload/agents/lib/wb_relay/selection.py'
    found = re.search(r'^V4_RULES = (\d+)', path.read_text(), re.M) if path.is_file() else None
    return int(found.group(1)) if found else 0


def has_version_4(tree):
    """Whether this version knows version 4, and so whether its join must be told which rules to use."""
    return (Path(tree) / 'payload/agents/lib/wb_relay/selection.py').is_file()


def drops_old_rules(tree):
    """Whether this version no longer runs the rules from before version 4 (decision: version-4-only)."""
    return 'BEFORE_VERSION_4' in _text(Path(tree) / 'payload/agents/lib/wb_relay/dispatch.py')


def release_commit(repo, name):
    """The commit of a release by its name (v3.0.4: the commit 'Official release v3.0.4'), or a git revision."""
    found = subprocess.run(['git', '-C', str(repo), 'log', '--format=%H', '--fixed-strings',
                            f'--grep=Official release {name}', 'HEAD'], capture_output=True, text=True, check=False)
    for commit in found.stdout.split():
        subject = subprocess.run(['git', '-C', str(repo), 'log', '-n', '1', '--format=%s', commit], capture_output=True,
                                 text=True, check=False).stdout.strip()
        if subject == f'Official release {name}':
            return commit
    rev = subprocess.run(['git', '-C', str(repo), 'rev-parse', '--verify', f'{name}^{{commit}}'], capture_output=True,
                         text=True, check=False)
    if rev.returncode:
        raise ValueError(f'{name}: no such release, revision or folder')
    return rev.stdout.strip()


def tree_for(spec, into):
    """A checkout to install from: a folder as it is, or a release or revision of this repository unpacked into into."""
    if Path(spec).is_dir():
        return Path(spec).resolve()
    commit = release_commit(REPO, spec)
    archive = subprocess.run(['git', '-C', str(REPO), 'archive', '--format=tar', commit], capture_output=True, check=True)
    into.mkdir(parents=True)
    with tarfile.open(fileobj=io.BytesIO(archive.stdout)) as tar:
        tar.extractall(into, filter='data')
    return into


def digest(path):
    try:
        return 'link:' + str(path.readlink()) if path.is_symlink() else hashlib.sha256(path.read_bytes()).hexdigest()
    except OSError:
        return 'absent'


class Drill:
    def __init__(self, args):
        self.args = args
        problem = destination_problem(args.run_dir, args.owner_home)   # before any folder of the drill is made
        if problem:
            raise Refused(problem)
        self.layout = Layout(args.run_dir).make()
        bin_ = self.layout.bin
        self.env = clean_env(self.layout, extra={'AGENT_PAIR_CLAUDE_BIN': str(bin_ / 'claude'),
                                                 'AGENT_PAIR_CODEX_BIN': str(bin_ / 'codex')})
        self.tmux = Tmux(self.layout, self.env)
        self.checks, self.relays, self.old_files = [], {}, {}

    def say(self, text):
        print(time.strftime('%H:%M:%S') + ' ' + text, flush=True)

    def note(self, name, ok, detail, skipped=False):
        self.checks.append({'check': name, 'ok': bool(ok), 'detail': detail, 'skipped': skipped})
        self.say(f"{'skip' if skipped else 'ok  ' if ok else 'FAIL'}  {name:22} {detail}")
        return ok

    def wait(self, condition, seconds):
        deadline = time.monotonic() + seconds
        while time.monotonic() < deadline:
            if condition():
                return True
            time.sleep(0.3)
        return bool(condition())

    # --- the home ----------------------------------------------------------------------------------------------------
    def bin(self):
        """Traps first on PATH; claude and codex are the stand-in, so the relay's restarts and plain chats start it. The
        stand-in reports through the hooks on its command line; a plain chat has none there, so it only notes how it
        was started and stays."""
        write_traps(self.layout)
        for name in ('claude', 'codex'):
            path = self.layout.bin / name
            path.write_text(f'#!/bin/bash\ncase "$*" in *--settings*|*hooks.Stop=*)\n'
                            f'  exec -a {name} {shlex.quote(sys.executable)} {shlex.quote(str(FAKE))} "$@" ;;\nesac\n'
                            f'printf "%s\\n" "$*" >> {shlex.quote(str(self.plain_chats()))}\n'
                            f'exec -a {name} {shlex.quote(sys.executable)} -c "import signal; signal.pause()" "$@"\n')
            path.chmod(0o755)

    def plain_chats(self):
        return self.layout.run / 'plain-chats.log'

    def install(self, tree, what):
        result = subprocess.run([str(Path(tree) / 'install.sh'), '--install', '--target-home', str(self.layout.home),
                                 '--only', COMPONENTS], env=self.env, capture_output=True, text=True, timeout=300)
        changed = 'Everything is already installed; nothing was changed.' not in result.stdout
        self.note(what, result.returncode == 0, (('installed' if changed else 'nothing to change') + f' from {tree}')
                  if result.returncode == 0 else (result.stdout + result.stderr).strip()[-300:])
        return result.returncode == 0, changed

    def installed(self):
        home = self.layout.home
        return {rel: digest(home / rel) for rel in ('.local/bin/agent-pair', '.local/bin/workspace-control',
                                                    '.local/share/workbench/lib/current',
                                                    '.local/share/agent-pair/v3/policy.py')}

    # --- relays in Workspace sessions --------------------------------------------------------------------------------
    def agent_command(self, kind, plan, log, hook=None):
        hook = hook or f'{self.layout.home}/.local/bin/workspace-control hook'
        hooks = {event: [{'hooks': [{'type': 'command', 'command': hook}]}]
                 for event in ('SessionStart', 'UserPromptSubmit', 'PreToolUse', 'Stop', 'StopFailure', 'SessionEnd')}
        return 'exec ' + shlex.join(['env', f'FAKE_ROLE={kind}', f'FAKE_LOG={log}', f'FAKE_PLAN={json.dumps(plan)}',
                                     str(self.layout.bin / 'claude'), '--settings', json.dumps({'hooks': hooks})])

    def start_relay(self, name, spec, protocol_flag=None):
        project = self.layout.run / f'project-{name}'
        project.mkdir(exist_ok=True)
        roles, panes = spec['roles'], {}
        for role in roles:
            kind, plan = spec['plans'][role]
            log = self.layout.agents / name / role
            log.mkdir(parents=True, exist_ok=True)
            command = self.agent_command(kind, plan, log, (spec.get('hooks') or {}).get(role))
            if not panes:
                panes[role] = self.tmux('new-session', '-d', '-P', '-F', '#{pane_id}', '-s', f'work-{name}', '-c',
                                        str(project), '-x', '240', '-y', '60', command)
            else:
                panes[role] = self.tmux('split-window', '-h', '-P', '-F', '#{pane_id}', '-t', panes[roles[0]], '-c',
                                        str(project), command)
                self.tmux('select-layout', '-t', panes[roles[0]], 'tiled')
        session = self.tmux('display-message', '-p', '-t', panes[roles[0]], '#{session_id}')
        key = uuid.uuid4().hex
        for option, value in (('@workspace_key', key), ('@workspace_path', str(project)),
                              ('@workspace_label', f'Workspace {len(self.relays) + 1}')):
            self.tmux('set-option', '-t', session, option, value)
        for number, role in enumerate(roles, 1):
            self.tmux('set-option', '-p', '-t', panes[role], '@name', f'Agent {number}')
        if not self.wait(lambda: all(self.tmux.option(p, '@workspace_agent') == 'claude' for p in panes.values()), 30):
            return self.note(f'{name}-started', False, 'the stand-ins never reported through the Workspace hook')
        command = [str(self.layout.home / '.local/bin/agent-pair'), 'join', '--task', spec['task']]
        for role in roles:
            command += [f'--{role}-pane', panes[role]]
        command += protocol_flag or []
        env = dict(self.env, **({'AGENT_PAIR_FOUR_PROTOCOL': str(spec['protocol'])} if spec['protocol'] else {}))
        result = subprocess.run(command, env=env, cwd=self.layout.home, capture_output=True, text=True, timeout=60)
        if result.returncode:
            return self.note(f'{name}-started', False, 'join refused: ' + (result.stderr or result.stdout).strip()[-200:])
        folder = Path(result.stdout.strip().splitlines()[-1])
        self.relays[name] = {'roles': roles, 'key': key, 'session': session, 'folder': folder, 'project': project}

        def resting():
            status = read_json(folder / 'status.json', {}) or {}
            stops = {role: sum(1 for e in found if e.get('hook_event_name') == 'Stop')
                     for role, found in hooks_from_relay(folder).items()}
            return len(status.get('sessions') or {}) == len(roles) and all(
                stops.get(role, 0) >= count for role, count in spec['rest'].items())
        rested = self.wait(resting, 90)
        time.sleep(2)
        status = read_json(folder / 'status.json', {}) or {}
        self.relays[name]['sessions'] = dict(status.get('sessions') or {})
        # A real Claude keeps a transcript of its conversation, and a plain chat is resumed only where there is one (a
        # relay's revive does not look): the stand-ins write none, so the drill does.
        transcripts = self.layout.home / '.claude/projects/-drill'
        transcripts.mkdir(parents=True, exist_ok=True)
        for conversation in self.relays[name]['sessions'].values():
            (transcripts / f'{conversation}.jsonl').write_text('{}\n')
        config = read_json(folder / 'config.json', {}) or {}
        return self.note(f'{name}-started', rested and status.get('mode') == 'running',
                         f"{config.get('shape', 'pair')} protocol {config.get('protocol')}, every conversation known, "
                         f"resting" if rested else f'never rested: {json.dumps(status)[:300]}')

    def snapshot(self):
        result = subprocess.run([str(self.layout.home / '.local/bin/workspace-control'), 'snapshot'], env=self.env,
                                capture_output=True, text=True, timeout=60)
        return result.returncode == 0

    def record(self, name):
        return self.record_of(self.relays[name])

    def record_of(self, relay):
        return read_json(self.layout.home / '.local/state/workspace/workspaces' / (relay['key'] + '.json'), {}) or {}

    def save(self):
        ok = self.snapshot()
        for name, relay in self.relays.items():
            items = [item for window in self.record(name).get('windows') or [] for item in window.get('panes') or []]
            saved = {item.get('role') or item['kind'] for item in items if item.get('pair') == str(relay['folder'])}
            conversations = {item['role']: item.get('conversation') for item in items if item.get('role')}
            self.note(f'{name}-saved', ok and saved == {*relay['roles'], 'relay'} and conversations == relay['sessions'],
                      'the relay strip and every member saved on its conversation' if saved == {*relay['roles'], 'relay'}
                      else f'saved: {sorted(saved)}')

    def close(self, what):
        for relay in self.relays.values():
            self.tmux('kill-session', '-t', relay['session'], check=False)
        gone = self.wait(lambda: not any('agent-pair relay' in command for _, command in self.own_processes()), 30)
        ok = self.snapshot() and all(self.record(name).get('closed') for name in self.relays)
        self.note(what, ok and gone, 'every session closed and saved as closed, every relay process ended' if ok and gone
                  else f'closed records: {[bool(self.record(n).get("closed")) for n in self.relays]}; relays gone: {gone}')

    def own_processes(self):
        return leftovers(self.layout.run)

    def reopen(self, what, plain=()):
        """Open every saved workspace again. A relay named in plain must come back as plain chats, the others paused."""
        code = ('import sys; sys.path.insert(0, sys.argv[1]); from wb_workspace import restore; '
                'restore.tell_relay_not_back = lambda lost: [print("NOT-BACK " + restore.relay_not_back(*item)) '
                'for item in lost]; print(restore.restore_workspace(sys.argv[2]))')
        lib = str((self.layout.home / '.local/share/workbench/lib/current').resolve())
        for name, relay in self.relays.items():
            if name in plain:
                self.reopen_plain(f'{name}-{what}', relay, [sys.executable, '-c', code, lib, relay['key']])
                continue
            before = {role: self.resumed(relay, role) for role in relay['roles']}
            result = subprocess.run([sys.executable, '-c', code, lib, relay['key']], env=self.env, capture_output=True,
                                    text=True, timeout=120)
            if result.returncode:
                self.note(f'{name}-{what}', False, 'restore failed: ' + (result.stderr or result.stdout).strip()[-300:])
                continue
            relay['session'] = result.stdout.strip().splitlines()[-1]
            folder = relay['folder']
            paused = self.wait(lambda f=folder: (read_json(f / 'status.json', {}) or {}).get('mode') == 'paused'
                               and (read_json(f / 'status.json', {}) or {}).get('reason') == 'by you', 30)
            resumed = self.wait(lambda r=relay, b=before: all(self.resumed(r, role) > b[role] for role in r['roles']), 30)
            back = self.wait(lambda f=folder: 'Back after the workspace closed' in _text(f / 'relay.log'), 20)
            self.note(f'{name}-{what}', paused and resumed and back,
                      'back paused, every member resumed on its own conversation' if paused and resumed and back
                      else f'paused {paused}, resumed {resumed}, relay note {back}')

    def reopen_plain(self, check, relay, command):
        """A relay under rules the installed version no longer runs: every member back on its own conversation, none
        paired, the reason said once (nothing is left to say when the saved workspace already holds plain chats), the
        relay's folder as it was, and the workspace saved as plain chats from then on."""
        folder = relay['folder']
        holds_pair = lambda: any(item.get('pair') for window in self.record_of(relay).get('windows') or []
                                 for item in window.get('panes') or [])

        def resumed():
            lines = _text(self.plain_chats()).splitlines()
            return [sum(f"--resume {relay['sessions'].get(r)}" in line for line in lines) for r in relay['roles']]
        before, files, paired = resumed(), file_tree(folder), holds_pair()
        result = subprocess.run(command, env=self.env, capture_output=True, text=True, timeout=120)
        if result.returncode:
            return self.note(check, False, 'restore failed: ' + (result.stderr or result.stdout).strip()[-300:])
        lines = result.stdout.strip().splitlines()
        relay['session'] = lines[-1]
        said = [line for line in lines if line.startswith('NOT-BACK ')]
        back = self.wait(lambda: all(now > old for now, old in zip(resumed(), before)), 30)
        roles = self.tmux('list-panes', '-s', '-t', relay['session'], '-F', '#{@pair_dir}').split() \
            if back else ['unknown']
        told = len(said) == 1 and 'before version 4' in said[0] if paired else not said
        kept = not fingerprint_changes({'relay': files}, {'relay': file_tree(folder)})
        saved = self.snapshot() and not holds_pair()   # as the Workspace's monitor saves an open workspace
        ok = back and not roles and told and kept and saved
        return self.note(check, ok, ('back as plain chats, every member resumed on its own conversation, '
                                     + ('the reason said once' if paired else 'nothing more said')
                                     + ', the relay folder as it was') if ok
                         else f'resumed {back}, paired {bool(roles)}, said {said}, folder unchanged {kept}, saved plain {saved}')

    def resumed(self, relay, role):
        """How many times the stand-in of this role was started again on its own conversation."""
        return sum(1 for row in read_jsonl(relay['folder'] / f'fake-{role}.jsonl')
                   if row.get('kind') == 'resumed' and row.get('text') == relay['sessions'].get(role))

    def rollback(self, candidate, old_files, name='rollback'):
        result = subprocess.run([str(Path(candidate) / 'install.sh'), '--rollback', 'last', '--target-home',
                                 str(self.layout.home)], env=self.env, capture_output=True, text=True, timeout=300)
        back = self.installed() == old_files
        return self.note(name, result.returncode == 0 and back, 'the old files are back'
                         if result.returncode == 0 and back else (result.stdout + result.stderr).strip()[-300:]
                         or f'files differ: {self.installed()}')

    # --- version 4 ---------------------------------------------------------------------------------------------------
    def v4_steps(self, old_tree, candidate):
        """Version-4 work crashed after its attempt's durable intent and before its receipt was seen; the older relay
        refuses it in its own words and leaves every file of its folder as it was; the candidate brings it back, and
        after Resume unrelated work still moves while the original stays visibly uncertain, typed exactly once."""
        release, slow = self.layout.run / 'release-coder-hook', self.layout.bin / 'slow-hook'
        slow.write_text(SLOW_HOOK.format(marker=V4_REQUEST, release=str(release),
                                         hook=str(self.layout.home / '.local/bin/workspace-control')))
        slow.chmod(0o755)
        spec = {'roles': ['orchestrator', 'coder'], 'protocol': None, 'task': 'Double 17.',
                'plans': {'orchestrator': ('orchestrator', {'orchestrator': ['READY', f'PAIR-REQUEST coder\n{V4_REQUEST}',
                                                                             'PAIR-NOTHING']}),
                          'coder': ('coder', {'coder_script': ['34'], 'no_files': True})},
                'hooks': {'coder': str(slow)}, 'rest': {'orchestrator': 2, 'coder': 1}}
        self.relays.clear()
        if not self.start_relay('v4', spec, ['--protocol', '4']):
            return
        relay = self.relays['v4']
        folder, first_log = relay['folder'], self.layout.agents / 'v4' / 'coder' / 'fake-coder.jsonl'
        # Typed (the coder logged the prompt) and journalled, but its receipt held back by the coder's slow hook.
        caught = self.wait(lambda: self.submissions([first_log]) == 1
                           and self.attempt_state(folder, V4_REQUEST) in ('intent', 'typed'), 60)
        state = self.attempt_state(folder, V4_REQUEST)
        self.save()   # while the strip runs, so the saved session holds the relay to bring back
        killed = self.kill_relay(folder) if caught else False
        # The original delivery's id, read from the journal the crash left: after Resume it is judged by this id.
        crashed = [d for d in (self.journal_view(folder) or {}).get('deliveries') or []
                   if d.get('to') == 'coder' and V4_REQUEST in (d.get('body') or '')]
        relay['original'] = crashed[0].get('id') if len(crashed) == 1 else None
        self.note('v4-crashed-after-intent', caught and killed and relay['original'] is not None,
                  f"the relay was killed with the request's attempt journalled (state {state}) and in the coder's "
                  f"pane, its receipt not yet seen (delivery {relay['original']})" if caught and killed
                  else f'never caught between intent and receipt (attempt {state}, submissions '
                       f'{self.submissions([first_log])})')
        self.close('v4-closed-after-the-crash')
        release.touch()
        self.settle()
        before = file_tree(folder)
        self.rollback(candidate, self.old_files, 'v4-rollback')
        refused, said = self.refuse_with_old(relay)
        self.note('v4-refused-by-old', refused, f'the older agent-pair refused it in its own words: {said}' if refused
                  else f'the older agent-pair did not refuse it as an unknown protocol: {said[:300]!r}')
        changes = fingerprint_changes({'the relay folder': before}, {'the relay folder': file_tree(folder)})
        self.note('v4-folder-unchanged', not changes, 'every file and folder of the version-4 relay, at every depth, is '
                  'as it was' if not changes else 'changed: ' + ', '.join(changes))
        self.install(candidate, 'v4-reinstall')
        # The reopened stand-ins read their plans from the project folder: unrelated work for the coder, then nothing.
        (relay['project'] / 'fake-plan.json').write_text(json.dumps({
            'orchestrator': [f'PAIR-REQUEST coder\n{V4_OTHER}', 'PAIR-NOTHING'], 'coder_script': ['Hello.']}))
        self.reopen('reopened')     # reopen() names its check after each relay: here 'v4-reopened'
        self.resume_with_other_work(relay)

    def resume_with_other_work(self, relay):
        folder, logs = relay['folder'], [self.layout.agents / 'v4' / 'coder' / 'fake-coder.jsonl',
                                         relay['folder'] / 'fake-coder.jsonl']
        pair = str(self.layout.home / '.local/bin/agent-pair')
        subprocess.run([pair, 'resume', str(folder)], env=self.env, capture_output=True, text=True, timeout=60)
        self.wait(lambda: (read_json(folder / 'status.json', {}) or {}).get('mode') == 'running', 30)
        if not self.wait(lambda: self.submissions(logs, V4_OTHER) >= 1, 10):
            pane = (read_json(folder / 'config.json', {}) or {}).get('panes', {}).get('orchestrator')
            self.tmux('send-keys', '-t', pane, '-l', 'Please also ask the coder to say hello.', check=False)
            time.sleep(0.5)
            self.tmux('send-keys', '-t', pane, 'Enter', check=False)
        other = self.wait(lambda: self.submissions(logs, V4_OTHER) >= 1, 60)
        time.sleep(3)
        self.note('v4-other-work-delivered', other, 'after Resume, unrelated work for the coder reached it' if other
                  else 'unrelated work never reached the coder while the original stayed uncertain')
        uncertain, why = still_uncertain(self.journal_view(folder), relay.get('original'))
        shown = 'A message to the coder may not have arrived' in _text(folder / 'relay.log')
        self.note('v4-uncertain-after-resume', uncertain and shown, f"the original request ({relay.get('original')}) is "
                  'now, by its id, one attempt still uncertain, and the strip said it may not have arrived'
                  if uncertain and shown else why or 'the strip never said it may not have arrived')
        count = self.submissions(logs)
        self.note('v4-one-submission', count == 1, 'the original request reached the coder exactly once' if count == 1
                  else f'the original request reached the coder {count} times')
        subprocess.run([pair, 'end', str(folder)], env=self.env, capture_output=True, text=True, timeout=120)
        self.close('v4-closed-at-the-end')

    def v4_checkin(self):
        """A version-4 pair closed with its coder idle and holding the request, reopened and resumed: the coder is
        checked in at once, long before the five quiet minutes of the ordinary ladder, and once."""
        spec = dict(V4_PAIR, plans={'orchestrator': V4_PAIR['plans']['orchestrator'],
                                    'coder': ('coder', {'coder_script': ['PAIR-NOTHING'], 'no_files': True})},
                    rest={'orchestrator': 2, 'coder': 2})
        self.relays.clear()
        if not self.start_relay('checkin', spec, ['--protocol', '4']):
            return
        relay = self.relays['checkin']
        folder = relay['folder']
        logs = [self.layout.agents / 'checkin' / 'coder' / 'fake-coder.jsonl', folder / 'fake-coder.jsonl']

        def check_ins():
            return sum(1 for log in logs for row in read_jsonl(log)
                       if row.get('kind') == 'prompt' and 'Check-in on #' in (row.get('text') or ''))
        self.save()
        self.close('checkin-closed')
        # The reopened stand-ins read their plans from the project folder.
        (relay['project'] / 'fake-plan.json').write_text(json.dumps({'orchestrator': ['PAIR-NOTHING'],
                                                                     'coder_script': ['PAIR-NOTHING']}))
        self.reopen('reopened')
        time.sleep(3)
        early = check_ins()
        subprocess.run([str(self.layout.home / '.local/bin/agent-pair'), 'resume', str(folder)], env=self.env,
                       capture_output=True, text=True, timeout=60)
        started = time.monotonic()
        came = self.wait(lambda: check_ins() >= 1, 60)
        took = int(time.monotonic() - started)
        time.sleep(5)
        count, sent = check_ins(), self.submissions(logs)
        ok = early == 0 and came and count == 1 and sent == 1
        self.note('checkin-after-resume', ok, f'the coder, idle and holding the request, got one check-in {took} s after '
                  'Resume, nothing before it, and the request had reached it once' if ok
                  else f'before Resume {early}, after it {count} check-in(s), the request typed {sent} time(s)')
        subprocess.run([str(self.layout.home / '.local/bin/agent-pair'), 'end', str(folder)], env=self.env,
                       capture_output=True, text=True, timeout=120)
        self.close('checkin-closed-at-the-end')

    def submissions(self, logs, text=V4_REQUEST):
        """How many prompts the coder's stand-ins received that carry text as a message, not as a relay note."""
        return sum(1 for log in logs for row in read_jsonl(log) if row.get('kind') == 'prompt'
                   and text in (row.get('text') or '') and not (row.get('text') or '').lstrip().startswith('[relay →'))

    @staticmethod
    def attempt_state(folder, text, role='coder'):
        """The state of the journalled attempt to role that carries text as mail (read only; a brief that quotes the
        task is not it), or None."""
        path = folder / 'journal-v4.db'
        if not path.is_file():
            return None
        try:
            db = sqlite3.connect(f'file:{path}?mode=ro', uri=True, timeout=5)
            try:
                rows = db.execute('SELECT role, kind, state, text FROM attempts ORDER BY delivery').fetchall()
            finally:
                db.close()
        except sqlite3.Error:
            return None
        return next((state for to, kind, state, typed in rows if to == role and kind != 'brief' and text in (typed or '')),
                    None)

    def kill_relay(self, folder):
        """A crash: the relay process of this folder killed at once (SIGKILL), with no chance to write anything."""
        found = [pid for pid, command in self.own_processes() if 'agent-pair relay' in command and str(folder) in command]
        for pid in found:
            os.kill(pid, signal.SIGKILL)
        return bool(found) and self.wait(lambda: not any(pid == p for p, _ in self.own_processes() for pid in found), 10)

    def settle(self):
        """Every process of the drill but its tmux server and the session holding it ends (a released hook finishes)."""
        def others():
            return [pid for pid, command in self.own_processes()
                    if not command.startswith('tmux') and 'sleep 100000' not in command]
        if not self.wait(lambda: not others(), 30):
            for pid in others():
                with contextlib.suppress(OSError):
                    os.kill(pid, signal.SIGTERM)
            self.wait(lambda: not others(), 10)

    def journal_view(self, folder):
        """Version 4's journal as the installed candidate's own reader gives it."""
        code = ('import json, sys; sys.path.insert(0, sys.argv[1]); from wb_relay.runtime.journal import journal_view; '
                'print(json.dumps(journal_view(sys.argv[2])))')
        lib = str((self.layout.home / '.local/share/workbench/lib/current').resolve())
        result = subprocess.run([sys.executable, '-I', '-c', code, lib, str(folder)], env=self.env, capture_output=True,
                                text=True, timeout=60)
        try:
            return json.loads(result.stdout) if result.returncode == 0 else None
        except ValueError:
            return None

    def refuse_with_old(self, relay):
        """The older agent-pair, asked to show and to revive the version-4 relay, refuses both in its own words (its
        dispatch runs no protocol 4: 'does not run (pair, protocol 4) ... Nothing was changed'). Asked directly, so the
        saved Workspace record keeps the relay for the candidate to bring back. (refused, what it said). Asked with no
        screen variable at all: agent-pair prints its error then, where with one set it opens an error dialog (which
        the traps refuse); the runtime folder stays the drill's own, so no desktop socket can be found either."""
        pair = str(self.layout.home / '.local/bin/agent-pair')
        env = {key: value for key, value in self.env.items() if key not in ('DISPLAY', 'WAYLAND_DISPLAY')}
        status = subprocess.run([pair, 'status', str(relay['folder'])], env=env, capture_output=True, text=True,
                                timeout=60)
        shells = [self.tmux('new-session', '-d', '-P', '-F', '#{pane_id}', '-s', 'old-v4', 'sleep 100000')]
        shells += [self.tmux('split-window', '-P', '-F', '#{pane_id}', '-t', shells[0], 'sleep 100000')
                   for _ in relay['roles']]
        command = [pair, 'revive', str(relay['folder']), '--relay', shells[0]]
        for role, pane in zip(relay['roles'], shells[1:]):
            command += [f'--{role}', pane, f'--{role}-session', relay['sessions'].get(role, '')]
        revive = subprocess.run(command, env=env, capture_output=True, text=True, timeout=60)
        self.tmux('kill-session', '-t', 'old-v4', check=False)
        said = (status.stderr or status.stdout).strip()
        refused = all(result.returncode != 0 and old_refusal(result.stderr) for result in (status, revive))
        return refused, said if refused else f'status: {said}; revive: {(revive.stderr or revive.stdout).strip()}'

    # --- the whole drill -----------------------------------------------------------------------------------------------
    def run(self):
        candidate = Path(self.args.candidate).resolve()
        try:
            old_tree = tree_for(self.args.old, self.layout.run / 'old-tree')
            self.bin()
            ok, _ = self.install(old_tree, 'install-old')
            if not ok:
                return self.finish()
            self.old_files = self.installed()
            (self.layout.run / 'tmux.conf').write_text(DRILL_CONF)
            self.tmux('-f', str(self.layout.run / 'tmux.conf'), 'new-session', '-d', '-s', 'drill', '-c',
                      str(self.layout.run), 'sleep 100000')
            old_has_v4, drops = has_version_4(old_tree), drops_old_rules(candidate)
            for name, spec in RELAYS.items():
                self.start_relay(name, spec, ['--protocol', 'legacy'] if old_has_v4 else None)
            if old_has_v4:
                self.start_relay('v4pair', V4_PAIR, ['--protocol', '4'])
            plain = tuple(RELAYS) if drops else ()
            if not all(c['ok'] for c in self.checks):
                return self.finish()
            self.save()
            self.close('closed')
            ok, changed = self.install(candidate, 'upgrade')
            if not ok:
                return self.finish()
            self.reopen('reopened', plain)
            self.close('closed-again')
            if changed:
                self.rollback(candidate, self.old_files)
            else:
                self.note('rollback', True, 'nothing to roll back: the candidate installs the same files as the old version',
                          skipped=True)
            self.reopen('reopened-old', plain)
            self.close('closed-at-the-end')
            available, why = v4_available(candidate)
            if self.args.with_v4 and old_has_v4:
                self.note('v4', True, 'the old version runs version 4 itself; its saved version-4 pair was reopened above',
                          skipped=True)
            elif self.args.with_v4 and available:
                self.install(candidate, 'v4-install')
                self.v4_steps(old_tree, candidate)
            else:
                self.note('v4', True, why if self.args.with_v4 else 'not asked for (--with-v4)', skipped=True)
            if self.args.with_v4 and v4_rules(candidate) >= 8:
                self.install(candidate, 'checkin-install')
                self.v4_checkin()
            else:
                self.note('checkin-after-resume', True, 'the candidate has no rules revision 8' if self.args.with_v4
                          else 'not asked for (--with-v4)', skipped=True)
        finally:
            self.tmux.kill()
            stop_leftovers(self.layout.run)
        return self.finish()

    def finish(self):
        lines = [line for line in _text(self.layout.traps_log).splitlines() if line.strip()]
        refused = [line for line in lines if len(line.split('\t')) < 2 or not line.split('\t')[1].startswith('stand-in')]
        self.note('traps', not refused, f'no trap refused a call ({len(lines)} stand-in call(s))' if not refused
                  else f'{len(refused)} refused, first: {refused[0][:120]}')
        write_json(self.layout.run / 'drill.json', {'checks': self.checks})
        passed = all(c['ok'] for c in self.checks)
        print('Restore drill: ' + ('PASS' if passed else 'FAIL') + f' ({self.layout.run})', flush=True)
        return passed


def _text(path):
    try:
        return Path(path).read_text(errors='replace')
    except OSError:
        return ''


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument('--old', default='v3.0.4', help='the version installed first: a release name, a git revision or '
                        'a checkout folder (default v3.0.4)')
    parser.add_argument('--candidate', type=Path, default=REPO, help='the version upgraded to (default: this checkout)')
    parser.add_argument('--runs-root', type=Path, default=None, help='default: the private trial root '
                        '~/.local/state/workbench/trials, outside every folder OpenCode can bind')
    parser.add_argument('--owner-home', type=Path, default=REAL_HOME, help="whose public list says which folders "
                        'OpenCode binds (default: yours)')
    parser.add_argument('--run', help="the drill folder's name (default: restore and the time)")
    parser.add_argument('--with-v4', action='store_true', help='also the version-4 steps, once the candidate has them')
    args = parser.parse_args(argv)
    root = args.runs_root or default_runs_root()
    args.run_dir = (root / f"v4-{time.strftime('%Y-%m-%d')}" / (args.run or 'restore-' + time.strftime('%H%M%S'))).absolute()
    if args.run_dir.exists():
        parser.error(f'{args.run_dir} exists; earlier runs are kept: choose another --run')
    try:
        return 0 if Drill(args).run() else 1
    except (Refused, ValueError, RuntimeError, OSError, subprocess.SubprocessError) as error:
        print(f'restore_drill.py: {error}', file=sys.stderr, flush=True)
        return 3


if __name__ == '__main__':
    sys.exit(main())
