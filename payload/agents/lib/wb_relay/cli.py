"""Pair two agents in one tmux window: an orchestrator directs and checks, a coder edits.

Either side may be Claude or Codex with any model, so Astra + Luna or Fable + Opus
pair as well as mixed vendors. Each agent's own turn-end hook drops its final reply
into the pair folder; the Relay pane pastes it into the other agent's terminal.
Nothing is screen-scraped and the human can type into either agent at any time.
"""
from __future__ import annotations

import argparse
import json
import os
from pathlib import Path
import subprocess
import sys

from . import lifecycle
from . import pickers
from . import release
from . import shutdown
from . import system
from .dispatch import policy_for
from .legacy.grammar import clock
from .legacy.hooks import hook, hook_target, human_context
from .legacy.four3_route import question_number
from .legacy.runtime import Relay
from .legacy.settings import MEMBER_ROLES, ROLES, SHAPE_ORDER, relay_members, relay_shape
from .lifecycle import create, end, join, join_four, revive, run_agent
from .models import CLAUDE_MODELS, VISIBILITY_NOTE, choices, codex_models, parse_spec, public_data_folders, public_root
from .panes import RELAY_POSITIONS, move_relay, send_control
from .pickers import action, markup, start_dialog, start_from_pane
from .selection import CHOICES, choice_line, is_v4, set_setting, tell_once
from .system import HOME, Late, read_json
from .views import WHITE, colour, strip_lines, view

attach = Late(lifecycle, 'attach')
dialog = Late(pickers, 'dialog')
option = Late(system, 'option')
print = Late(system, 'print')
set_shutdown = Late(shutdown, 'set_shutdown')
shutdown_plan = Late(shutdown, 'shutdown_plan')
tmux = Late(system, 'tmux')


def question_argument(text):
    """--question N: a whole number the journal can hold (a SQLite integer); anything else is refused here."""
    number = int(text)
    if question_number(number) is None:
        raise argparse.ArgumentTypeError(f'{text}: no question has a number beyond the journal\'s integers')
    return number


def name_tab(directory, what):
    """The tab the menu opens for a relay's log or conversation (view --follow) is named as its heading, "Relay 2 ·
    Relay log", not "python3": the Workspace names no such pane. Only a pane without a name: an agent's own pane
    (Agent 3) that runs the view keeps its name."""
    pane = os.environ.get('TMUX_PANE')
    if not pane or tmux('show-option', '-p', '-v', '-t', pane, '@name', check=False).stdout.strip():
        return
    config = read_json(Path(directory) / 'config.json', {}) or {}
    name = f"Relay {config.get('number')}" if config.get('number') else 'Relay'
    option(pane, '@name', f"{name} · {'Relay log' if what == 'log' else 'Conversation'}")


# --- the command line (its help text is the module's docstring, as agent-pair's was) ---

def status_text(directory, me=None):
    """The relay's state in a few lines, for the agents (agent-pair status in their pane) and the human."""
    status, config = read_json(directory / 'status.json', {}), read_json(directory / 'config.json', {})
    folder = str(config.get('folder', '?')).replace(str(HOME), '~')
    mode, reason, round_ = status.get('mode', 'running'), status.get('reason', ''), status.get('round', 0)
    policy = policy_for(config)
    if relay_shape(config) in ('three', 'four'):
        lines = [f"Relay of {relay_shape(config)} agents {config.get('id', directory.name)} in {folder}" + (f'; you are the {me}.' if me else '.'),
                 f"Relay: {mode}{' (' + reason + ')' if reason else ''}, {policy.phase_words(status)}."]
    elif is_v4(config):   # A version 4 pair has numbered requests, no rounds: its phase as its rules word it.
        lines = [f"Agent pair {config.get('id', directory.name)} in {folder}" + (f'; you are the {me}.' if me else '.'),
                 f"Relay: {mode}{' (' + reason + ')' if reason else ''}, {policy.phase_words(status)}."]
    else:
        lines = [f"Agent pair {config.get('id', directory.name)} in {folder}" + (f'; you are the {me}.' if me else '.'),
                 f"Relay: {mode}{' (' + reason + ')' if reason else ''}, round {round_}."]
    if release.label(config):   # the release it runs on, kept while newer ones are installed (relays-keep-their-release)
        lines[1] = lines[1][:-1] + f', on release {release.label(config)}.'
    for role in relay_members(config):  # Each member's line, in the relay's order, as its policy reads its state.
        name = role.title() + (' (you)' if role == me else '')
        lines.append(f'{name}: {policy.member_state(role, status)}.')
    return '\n'.join(lines + policy.status_notes(status))


PROTOCOL_HELP = ('The rules this new relay runs: 4 (relay protocol version 4) or legacy. Default: AGENT_PAIR_PROTOCOL, '
                 "then the PC-wide `agent-pair protocol`, then this agent-pair's own default (`agent-pair protocol` "
                 'prints which applies)')


def told_once(directory):
    """A new pair under version 4, started from a terminal: the pair's new words, once (standard error, so standard
    output still carries only the relay folder)."""
    config = read_json(Path(directory) / 'config.json', {}) or {}
    if relay_shape(config) == 'pair' and is_v4(config):
        tell_once(sys.stderr)


def refuse_skip(directory):
    """Skip is a control of the older pair's rounds only: for any other relay it is refused before anything is queued."""
    if not getattr(policy_for(read_json(Path(directory) / 'config.json', {}) or {}), 'SKIPS', False):
        raise ValueError("This relay has no reports to skip: skip belongs to a pair under the older rules. "
                         'Nothing was sent.')


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = parser.add_subparsers(dest='command')
    starting = sub.add_parser('start', help='Start a pair (no options: open the clickable form)')
    starting.add_argument('--folder', default=os.getcwd())
    starting.add_argument('--orchestrator', help='codex:gpt-6-astra[:effort], claude:claude-fable-5-2[:effort] or opencode:opencode/deepseek-v4.1-flash-free')
    starting.add_argument('--coder', help='Same format as --orchestrator')
    starting.add_argument('--task', default='')
    starting.add_argument('--task-file')
    starting.add_argument('--detached', action='store_true', help='Print the pair folder instead of attaching')
    starting.add_argument('--shutdown-when-done', action='store_true', help='Shut the PC down 15 minutes after PAIR-DONE')
    starting.add_argument('--protocol', choices=CHOICES, help=PROTOCOL_HELP)
    joining = sub.add_parser('join', help='Pair agents already running in tmux panes (prints the relay folder); four '
                             'agents: all four --ROLE-pane options, and --task if the orchestrator has none yet')
    joining.add_argument('--shape', choices=('pair', 'three', 'four'),
                         help='The relay of two (pair), three (orchestrator, researcher, coder; version 4) or four. '
                              'Without it: four when a researcher or an auditor pane is given, else a pair')
    joining.add_argument('--orchestrator-pane')
    joining.add_argument('--researcher-pane', help='Three or four agents: the researcher')
    joining.add_argument('--auditor-pane', help='Four agents: the auditor')
    joining.add_argument('--coder-pane')
    joining.add_argument('--orchestrator', help='Start a new orchestrator instead (agent:model[:effort])')
    joining.add_argument('--coder', help='Start a new coder instead (agent:model[:effort])')
    joining.add_argument('--task', default='')
    joining.add_argument('--shutdown-when-done', action='store_true', help='Shut the PC down 15 minutes after PAIR-DONE')
    joining.add_argument('--protocol', choices=CHOICES, help=PROTOCOL_HELP)
    for name in ('pause', 'resume', 'skip', 'stop', 'end', 'cancel-shutdown'):
        control = sub.add_parser(name, help=name.replace('-', ' ').capitalize() + ' (a pair)')
        control.add_argument('pair', type=Path)
    powering = sub.add_parser('shutdown', help='PC-wide: shut down once every pair and chain is done (on), or keep the '
                              'PC on (off; also cancels a running countdown). No argument: print the setting')
    powering.add_argument('setting', nargs='?', choices=('on', 'off'))
    choosing = sub.add_parser('protocol', help='PC-wide: the rules new pairs and four-agent relays start under, 4 (relay '
                              'protocol version 4) or legacy; saved relays keep theirs. No argument: print it')
    choosing.add_argument('setting', nargs='?', choices=CHOICES)
    controlling = sub.add_parser('control', help='Send a control to a pair (the right-click menu uses this)')
    controlling.add_argument('pair', type=Path)
    controlling.add_argument('name', choices=('pause', 'resume', 'skip', 'answer', 'paste-once', 'discarded'))
    controlling.add_argument('--role', help='For paste-once and discarded: the member whose input box it is')
    controlling.add_argument('--bound', help='For paste-once and discarded: what the menu showed (the mail ids waiting, '
                             'or the held delivery), so a click on changed work does nothing')
    controlling.add_argument('--text-file', help='The answer, for answer')
    controlling.add_argument('--question', type=question_argument, metavar='N',
                             help="For answer (four agents on version 3, either shape on version 4): the number of the "
                                  "question you were shown (status --json: question.id). The answer then goes only to that "
                                  "question's asker, or to nobody when there is no question N. Without it, the first open "
                                  "question's asker gets it. Refused for a relay whose questions have no numbers")
    controlling.add_argument('--expect-open', action='store_true',
                             help='For answer with --question, on a relay under revision 4 of version 4\'s rules: send it '
                                  'only if that question is still open when the relay applies it (a question that timed '
                                  'out meanwhile gets no late answer by accident; your words stay in the conversation)')
    showing = sub.add_parser('status', help="The relay's state; inside an agent's pane, its own pair")
    showing.add_argument('pair', type=Path, nargs='?')
    showing.add_argument('--json', action='store_true')
    moving = sub.add_parser('move-relay', help='Put the relay pane in the left column or along the bottom')
    moving.add_argument('pair', type=Path)
    moving.add_argument('position', choices=RELAY_POSITIONS)
    for name in ('relay', 'run-agent'):
        inner = sub.add_parser(name)
        if name == 'run-agent':
            inner.add_argument('--role', choices=MEMBER_ROLES, required=True)
            inner.add_argument('--resume')
        inner.add_argument('pair', type=Path)
    reviving = sub.add_parser('revive', help='Bring back a relay in reopened panes, paused (used by the Workspace): a '
                              'pair with --orchestrator/--coder, any relay with one --member ROLE=PANE per member')
    reviving.add_argument('pair', type=Path)
    for role in MEMBER_ROLES:  # A pair's flags (unchanged since 2026-10-30); four agents add the other two.
        reviving.add_argument('--' + role, metavar='PANE')
        reviving.add_argument('--' + role + '-session', default='', metavar='ID')
    reviving.add_argument('--member', action='append', default=[], metavar='ROLE=PANE',
                          help='A member of the relay and its new pane (one per member, any shape)')
    reviving.add_argument('--member-session', action='append', default=[], metavar='ROLE=ID',
                          help="A member's conversation to carry on")
    reviving.add_argument('--relay', required=True, metavar='PANE')
    menu = sub.add_parser('action')
    menu.add_argument('pane')
    window = sub.add_parser('new-pair-window', help='The form for a new pair in a new window of this workspace')
    window.add_argument('pane')
    sub.add_parser('hook')
    telling = sub.add_parser('human-context', help="The line added to the human's message (the prompt on stdin); the "
                             "Workspace's hook asks it for a joined Claude")
    telling.add_argument('pair')
    telling.add_argument('role')
    listing = sub.add_parser('models', help='List the agent:model choices')
    listing.add_argument('--json', action='store_true', help='Claude\'s and Codex\'s model lists as JSON: '
                         '{"claude": [[model, name], ...], "codex": [...]} (the Workspace menu reads this)')
    sub.add_parser('colours', help='Show a sample of the relay strip in its colours')
    viewing = sub.add_parser('view', help='The relay log or the conversation in colours (the menu opens it as a tab)')
    viewing.add_argument('pair')
    viewing.add_argument('what', choices=['log', 'conversation'])
    viewing.add_argument('--follow', action='store_true')
    public = sub.add_parser('is-public', help='Exit 0 when a folder is on the public list (the OpenCode wrapper asks this)')
    public.add_argument('folder', nargs='?', default=os.getcwd())
    sub.add_parser('public-data', help='Print the public dataset folders (one per line); the OpenCode wrapper mounts them read-only')
    args = parser.parse_args()
    try:
        if args.command == 'public-data':
            for path in public_data_folders():
                print(path)
            return 0
        if args.command == 'is-public':
            root = public_root(args.folder)
            if root:
                print(root)  # the sandbox opens exactly this folder
                return
            sys.exit(f'{args.folder} is not on the public list in {VISIBILITY_NOTE}, so OpenCode (a third-party model '
                     'gateway) will not run here. Add the folder to that list if it really is public.')
        if args.command == 'hook':
            hook()
        elif args.command == 'human-context':
            context = human_context(args.pair, args.role, sys.stdin.read()) if args.role in MEMBER_ROLES else None
            if context:
                print(context)
        elif args.command == 'relay':
            Relay(args.pair).loop()
        elif args.command == 'run-agent':
            run_agent(args.pair, args.role, args.resume)
        elif args.command == 'action':
            action(args.pane)
        elif args.command == 'new-pair-window':
            start_from_pane(args.pane)
        elif args.command == 'colours':
            sample = [('Coder is ready.', '', '', ''), ('You messaged the orchestrator.', '', '', ''),
                      ('The PC shuts down once every pair is done', 'shutdown', 'on for every pair; a 15-minute warning first, which you can cancel', ''),
                      ('Orchestrator → Coder', '', 'round 1 · 3,238 chars', 'Claude, proceed with the agreed desktop prototype…'),
                      ('Coder → Orchestrator', '', 'round 2 · 610 chars', 'Final render delivered to research/…/delivery/. Every check passes…'),
                      ('The coder answered you', '', 'that reply stays with you', ''),
                      ("Holding the orchestrator's message", '', 'the coder is still on round 2; it goes back to the orchestrator with that report', ''),
                      ('The orchestrator is waiting for 1 hour', '', 'helper "Research round-2 craft topics", helper "Art lead: '
                       'v3.1 character fixes"; the relay checks in at 02:23 unless it carries on first', ''),
                      ('The coder is waiting for 20 minutes', '', 'shell "Watch the panel until it exits or logs a failure"; '
                       'the relay checks in at 01:45 unless it carries on first', ''),
                      ('Note for you from the orchestrator', '', '', "The art lead's redraws are in. I picked the warmer palette."),
                      ('The orchestrator asks you a question', 'problem', '', 'Should the reel keep the price card at the end?'),
                      ('Relay → Coder', '', 'note', '(Relay note: your last turn ended without a report. Carry on…)'),
                      ('Paused', 'paused', 'checkpoint queued for the coder', ''),
                      ('Resumed', 'done', 'recovery queued for the auditor', ''),
                      ('✓ Finished: the orchestrator ended the relay with PAIR-DONE.', 'done', '', ''),
                      ('The PC shuts down at 05:12', 'shutdown', 'to keep it on: Keep the PC on in the notification, or right-click → Pairing agents → Relay controls', '')]
            sample[9:9] = [('Researcher → Orchestrator', '', 'reply to your request #3', 'Per site is safer; the auditor can check it.'),
                           ('Auditor → Coder', '', 'request #5 · a reply is expected', 'Train T3; the coder waits 40 minutes.')]
            for text, tone, detail, message in sample:
                for_you = text.startswith(('Note for you', 'The orchestrator asks you'))
                print('\n'.join(strip_lines(text, tone, detail, message, for_you=for_you)))
        elif args.command == 'view':
            if args.follow:
                name_tab(args.pair, args.what)
            view(args.pair, args.what, args.follow)
        elif args.command == 'models' and args.json:
            print(json.dumps({'claude': CLAUDE_MODELS, 'codex': codex_models()}, ensure_ascii=False))
        elif args.command == 'models':
            for spec, label in choices():
                print(f'{spec:32} {label}')
        elif args.command in ('pause', 'resume', 'skip', 'stop'):
            if args.command == 'skip':
                refuse_skip(args.pair)
            send_control(args.pair, args.command)
        elif args.command == 'shutdown':
            if args.setting:
                # Every relay reads the plan each second: a countdown in progress stops at once when it goes off.
                set_shutdown(args.setting == 'on', by='menu', reason='by you')
            plan = shutdown_plan()
            print('on' + (f' (shuts down at {clock(plan["due"])})' if plan.get('due') else '') if plan['on'] else 'off')
        elif args.command == 'protocol':
            if args.setting:
                set_setting(args.setting)
            print(choice_line())
            if args.setting == '4':
                tell_once(sys.stdout)   # The pair's new words, once, to a person at a terminal.
        elif args.command == 'control':
            text = Path(args.text_file).read_text().strip() if args.text_file else ''
            if args.name == 'answer' and not text:
                raise ValueError('An answer needs --text-file with the text.')
            if args.question is not None and args.name != 'answer':
                raise ValueError('--question goes with answer only.')
            if args.expect_open and args.question is None:
                raise ValueError('--expect-open goes with answer --question N only.')
            if args.name == 'skip':
                refuse_skip(args.pair)
            if args.question is not None and not policy_for(read_json(Path(args.pair) / 'config.json', {})).NUMBERED_QUESTIONS:
                # A pair's or a version 2 four's adapter would drop the number and give the answer to the orchestrator.
                raise ValueError("This relay's questions have no numbers (a pair, or four agents on version 2): "
                                 'send the answer without --question.')
            if args.name in ('paste-once', 'discarded') and not (args.role and args.bound):
                raise ValueError(f'{args.name} needs --role and --bound.')
            send_control(args.pair, args.name, **({'text': text} if text else {}),
                         **({'question': args.question} if args.question is not None else {}),
                         **({'expect': 'open'} if args.expect_open else {}),
                         **({'role': args.role, 'bound': args.bound} if args.role else {}))
        elif args.command == 'cancel-shutdown':
            send_control(args.pair, 'shutdown-cancel')
        elif args.command == 'status':
            directory, role = (args.pair, None) if args.pair else hook_target()
            if not directory or not (Path(directory) / 'status.json').is_file():
                raise ValueError('Not in an agent pair: give the pair folder.')
            text = json.dumps(read_json(Path(directory) / 'status.json', {}), indent=2) if args.json else status_text(Path(directory), role)
            if not args.json and sys.stdout.isatty() and not os.environ.get('NO_COLOR'):
                text = '\n'.join(colour(line, WHITE) for line in text.split('\n'))
            print(text)
        elif args.command == 'end':
            end(args.pair)
        elif args.command == 'revive':
            panes = {role: getattr(args, role) for role in MEMBER_ROLES if getattr(args, role) is not None}
            sessions = {role: getattr(args, role + '_session') for role in MEMBER_ROLES if getattr(args, role + '_session')}
            for flag, given, into in (('--member', args.member, panes), ('--member-session', args.member_session, sessions)):
                for value in given:
                    role, _, found = value.partition('=')
                    if role not in MEMBER_ROLES or not found:
                        raise ValueError(f'{flag} takes ROLE=VALUE with ROLE one of {", ".join(MEMBER_ROLES)}, not {value}')
                    if role in into and into[role] != found:
                        raise ValueError(f'Two different values for the {role}: {into[role]} and {found}')
                    into[role] = found
            revive(args.pair, panes, args.relay, sessions)
        elif args.command == 'move-relay':
            move_relay(args.pair, args.position)
        elif args.command == 'join' and args.shape == 'three':
            # Three agents (decision: relay-of-three): always named, never guessed from the roles; running panes only.
            if args.orchestrator or args.coder or args.auditor_pane:
                raise ValueError('Three agents join as three running panes: give --orchestrator-pane, --researcher-pane '
                                 'and --coder-pane (no auditor, and no new agent: starting one is not built yet).')
            panes = {role: getattr(args, role + '_pane') for role in SHAPE_ORDER['three']}
            print(join_four(panes, args.task, shutdown=True if args.shutdown_when_done else None, protocol=args.protocol,
                            shape='three'))
        elif args.command == 'join' and (args.shape == 'four' or args.researcher_pane or args.auditor_pane):
            # Four agents: the same relay with a longer route; they always join as running panes.
            if args.orchestrator or args.coder:
                raise ValueError('Four agents join as four running panes: give --orchestrator-pane, --researcher-pane, '
                                 '--auditor-pane and --coder-pane, not a new agent.')
            panes = {role: getattr(args, role + '_pane') for role in SHAPE_ORDER['four']}
            print(join_four(panes, args.task, shutdown=True if args.shutdown_when_done else None, protocol=args.protocol))
        elif args.command == 'join':
            sides = {}
            for role in ROLES:
                pane, spec = getattr(args, role + '_pane'), getattr(args, role)
                if bool(pane) == bool(spec):
                    raise ValueError(f'Give either --{role}-pane or --{role}.')
                sides[role] = {'pane': pane} if pane else {'spec': parse_spec(spec)}
            directory = join(sides, args.task, shutdown=True if args.shutdown_when_done else None, protocol=args.protocol)
            print(directory)
            told_once(directory)
        else:
            options = args if args.command == 'start' else None
            if options and options.orchestrator and options.coder:
                task = Path(options.task_file).read_text() if options.task_file else options.task
                chosen = {'orchestrator': parse_spec(options.orchestrator), 'coder': parse_spec(options.coder),
                          'task': task, 'shutdown': True if options.shutdown_when_done else None}
                folder = options.folder
            else:
                folder = options.folder if options else os.getcwd()
                chosen = start_dialog(str(Path(folder).resolve()))
                if not chosen:
                    return 0
            directory, session = create(folder, chosen['orchestrator'], chosen['coder'], chosen['task'],
                                        shutdown=chosen['shutdown'], protocol=options.protocol if options else None)
            told_once(directory)
            if options and options.detached:
                print(directory)
            else:
                attach(session)
    except (ValueError, OSError, subprocess.SubprocessError, NotImplementedError) as exc:
        if args.command in ('hook', 'human-context'):
            return 0
        # Always printed: a caller whose screen variables lead nowhere (a sandbox, a test, a trial) would otherwise lose
        # the reason in a dialog that cannot open. A person at a screen also gets the dialog.
        print('agent-pair: ' + str(exc), file=sys.stderr)
        if not sys.stdin.isatty() and (os.environ.get('DISPLAY') or os.environ.get('WAYLAND_DISPLAY')):
            dialog('--error', '--title=Agent pair', '--text=' + markup(str(exc)))
        return 1
    return 0
