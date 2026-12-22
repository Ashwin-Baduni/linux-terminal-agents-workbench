"""Which rules a new relay runs, and what a version 4 start writes.

A saved relay keeps the rules it was started with: dispatch reads them from its config, and nothing here changes
that. Only a new session chooses, from the first of: --protocol on start and join; the environment variable
AGENT_PAIR_PROTOCOL; the PC-wide setting `agent-pair protocol 4|legacy` writes (protocol.json in the relay's state
folder); DEFAULT_NEW, version 4 since release v4. "legacy" is what a new relay of that shape ran before version 4: a
pair names no protocol and four agents run FOUR_PROTOCOL, so a legacy config gains no key. decision: v4-selection,
v4-default

For a version 4 relay this module also gives what its start writes: the folder its briefs name (pinned in its
config), each member's brief and first message, the read-only copy of the reference files its members see (written
before any member starts), and the one-time example of a pair's new words. The protocol's modules are imported only
by these, so a legacy start or hook never loads them."""
from __future__ import annotations

import os
from pathlib import Path

from . import system
from .dispatch import protocol_of
from .legacy.four3_route import FOUR_PROTOCOL
from .legacy.pair_text import STATUS_COMMAND
from .session_files import write_session_files
from .system import Late, atomic_json, read_json
from .views import PALETTE

print = Late(system, 'print')

V4 = 4
# The revision of version 4's rules a relay started now follows, saved in its config before setup as v4_rules (a
# config with none ran revision 1; decision: relay-finish-v4-0-6).
V4_RULES = 4   # revision 4 since v4.2.2 (decision: rules-revision-4)
V4_SHAPES = ('pair', 'three', 'four')
CHOICES = ('4', 'legacy')           # what --protocol, AGENT_PAIR_PROTOCOL and the setting take
DEFAULT_NEW = '4'                   # the rules of a new session when nothing else chooses (decision: v4-default)
PROTOCOL_ENV = 'AGENT_PAIR_PROTOCOL'
CONTROLS_ROOT_ENV = 'AGENT_PAIR_CONTROLS_ROOT'
SETTING_FILE = 'protocol.json'      # {"new": "4" or "legacy"}: written by `agent-pair protocol` only
SHOWN_FILE = 'pair-words.shown'     # made once a person has seen the pair's new words (its own file: see tell_once)
AGENT_NAMES = {'claude': 'Claude', 'codex': 'Codex', 'opencode': 'OpenCode'}
# The first lines a running member gets: its token lets the relay find a joined Codex's conversation, as in every
# relay's setup text.
TOKEN_LINE = '(Relay {token}. If you had a relay brief before, this one replaces it.)\n\n'


# --- which rules a new session runs ---------------------------------------------------------------------------------

def setting_path():
    return Path(system.STATE) / SETTING_FILE


def _checked(word, where):
    if word not in CHOICES:
        raise ValueError(f'{where}: {word!r} is not a relay protocol; use 4 or legacy.')
    return word


def setting():
    """The PC-wide choice for new sessions, '4' or 'legacy', or None when none was made: no protocol.json, or one that
    names no choice. A file that is there but cannot be read as a choice (damaged, a link to a file that is gone, a
    folder, a choice that is not a word) is refused: a choice once saved never silently becomes the default."""
    path = setting_path()
    try:
        path.lstat()   # the entry itself, never followed: a link whose target is gone is there, and unreadable
    except FileNotFoundError:
        return None
    except OSError:
        data = None
    else:
        data = read_json(path)
    if not isinstance(data, dict) or ('new' in data and not isinstance(data['new'], str)):
        raise ValueError(f'{path} cannot be read. Set it again: agent-pair protocol 4 (or legacy).')
    return _checked(data['new'], str(path)) if 'new' in data else None


def set_setting(word):
    """Save the PC-wide choice for new sessions (saved relays keep their rules), replacing whatever the file held. It
    is this file's only writer, so no other update can put an older choice back."""
    atomic_json(setting_path(), {'new': _checked(word, 'agent-pair protocol')})


def chosen(requested=None):
    """(word, where it came from) for a new session: requested (--protocol), then AGENT_PAIR_PROTOCOL (empty counts as
    unset), then the PC-wide setting, then DEFAULT_NEW. A word that is not 4 or legacy is refused wherever it is."""
    if requested is not None:
        return _checked(requested, '--protocol'), '--protocol'
    if os.environ.get(PROTOCOL_ENV):
        return _checked(os.environ[PROTOCOL_ENV], PROTOCOL_ENV), PROTOCOL_ENV
    saved = setting()
    if saved is not None:
        return saved, 'set for this PC'
    return _checked(DEFAULT_NEW, 'DEFAULT_NEW'), 'the default'


def new_protocol(shape, requested=None):
    """The protocol a new relay of this shape saves in its config: 4, or legacy (None for a pair, FOUR_PROTOCOL for
    four agents)."""
    if shape not in ('pair', 'four'):
        raise ValueError('Unknown relay shape: ' + str(shape))
    word, _ = chosen(requested)
    if word == '4':
        return V4
    return FOUR_PROTOCOL if shape == 'four' else None


def choice_line():
    """What `agent-pair protocol` prints: the word first (for scripts), then where it comes from."""
    word, where = chosen()
    rules = 'relay protocol version 4' if word == '4' else 'the rules they had before version 4'
    where = {PROTOCOL_ENV: f'{PROTOCOL_ENV} in this environment'}.get(where, where)
    return f'{word} ({where}): new pairs and four-agent relays start under {rules}; saved relays keep their rules'


def is_v4(config):
    """Whether a saved relay runs version 4."""
    return protocol_of(config)[1] == V4


# --- what a version 4 start writes --------------------------------------------------------------------------------

def v4_controls(shape):
    """The folder of a version 4 relay's reference files, <root>/v4/<shape>, with root AGENT_PAIR_CONTROLS_ROOT or
    ~/ai-memory/relay-controls. Resolved when the relay starts and saved in its config (config['controls']), so its
    agents are told one folder for its whole life."""
    root = os.environ.get(CONTROLS_ROOT_ENV) or system.HOME / 'ai-memory/relay-controls'
    return (Path(root).expanduser() / 'v4' / shape).resolve()


def _protocol():
    from .protocol import controls, topology
    return controls, topology


def route4():
    """The version 4 runtime's adapter (wb_relay.runtime.adapter.Route4), or None where this program has none."""
    try:
        from .runtime.adapter import Route4
    except ImportError:
        return None
    return Route4


def v4_brief(config, role):
    """A member's whole version 4 brief, from its relay's config: who is who (pane names), its duty and words, and the
    reference folder the config pinned."""
    controls, topology = _protocol()
    topo, roles = topology.get(config['shape']), config['roles']
    members = {r: roles[r].get('name') or roles[r]['label'] for r in topo.order}
    agents = {r: AGENT_NAMES.get(roles[r]['agent'], str(roles[r]['agent']).title()) for r in topo.order}
    # An OpenCode member runs in its sandbox: it and the roles linked to it are told about NEED: lines.
    sandboxed = frozenset(r for r in topo.order if str(roles[r]['agent']).split(':')[0] == 'opencode')
    # A relay's own frozen copy, when it has one (freeze); else the folder its start pinned (relays-keep-their-release)
    folder = config.get('reference') or config['controls']
    return controls.brief(topo, role, members, config['folder'], STATUS_COMMAND, folder, agents, sandboxed)


def v4_launch_brief(config, role):
    """The brief as a member's system prompt (one the relay starts or restarts): the runtime adapter's, or the same
    rendering where the adapter is missing."""
    route = route4()
    return route.launch_brief(config, role) if route else v4_brief(config, role)


def v4_handshake(config, role):
    """What the relay types first to a member it started, whose whole brief is already its system prompt."""
    controls, topology = _protocol()
    return controls.handshake(topology.get(config['shape']), role)


def freeze(directory, config, shape):
    """A version 4 relay's release and reference files, settled once, before any member, hook or strip runs (decision:
    relays-keep-their-release): config gains the release pin, and, when every member reads plain files from the host,
    its own copy of the reference files in <relay>/reference/, read once from the shared folder (the owner's edits
    kept, a missing file filled from this release), named by every brief, retry, reminder, restart and reopen. A
    later install changes the shared folder, never this copy. Returns config."""
    from . import release
    config['release'] = release.pin()
    if not release.keep_reference(config):
        return config
    controls, topology = _protocol()
    shared, texts = Path(config['controls']), {}
    for name, text in controls.files(topology.get(shape)).items():
        source = shared / name
        try:
            texts[name] = source.read_text() if source.is_file() and not source.is_symlink() else text
        except (OSError, UnicodeDecodeError):
            texts[name] = text
    folder = Path(directory) / 'reference'
    write_session_files(texts, folder)
    config['reference'] = str(folder)
    return config


def project_controls(directory, shape):
    """The public reference files of a version 4 relay of this shape, written read-only into <relay>/controls/ before
    any member starts: an OpenCode member's sandbox mounts that folder, read-only, at config['controls'] (the folder
    its brief names) and refuses to start without it, and a pair starts its members before its relay pane. A file
    already right is left alone and a stale one replaced in one step; a symlink anywhere is refused before the first
    write (session_files). Returns the folder."""
    if shape not in V4_SHAPES:
        raise ValueError(f'no reference files for the shape {shape!r}; version 4 serves ' + ', '.join(V4_SHAPES))
    controls, topology = _protocol()
    folder = Path(directory) / 'controls'
    write_session_files(controls.files(topology.get(shape)), folder)
    return folder


def v4_setup_text(config, role):
    """The first message the relay types to a member: to one already running, its token line and the whole brief; to
    one the relay started, the short handshake."""
    spec = config['roles'][role]
    if spec.get('attached'):
        return TOKEN_LINE.format(token=spec['token']) + v4_launch_brief(config, role)
    return v4_handshake(config, role)


# --- the pair's new words, shown once ---------------------------------------------------------------------------

PAIR_EXAMPLE = (
    'New pairs run relay protocol version 4, and their words change. One exchange, before and now:',
    "  Before: the orchestrator's reply went to the coder as it was:",
    '      Add a test for the parser.',
    '  Now: the orchestrator puts work for the coder under its header,',
    '      PAIR-REQUEST coder',
    '      Add a test for the parser.',
    '  and the coder answers it by its number:',
    '      PAIR-REPLY #41',
    '      Added the test; it passes.',
    '  PAIR-SEND is retired: a reply to you stays with you; to pass something on, put it under PAIR-FYI coder.',
    'Saved pairs keep their words.')


def tell_once(stream):
    """The pair's before-and-after example, once per PC, to a person at a terminal, in the palette's colours. Nothing
    goes to a pipe or a file, and that does not count as shown. Returns whether it was shown.

    "Shown" is a file of its own, made before the example is printed and only if it was not there (O_EXCL): two
    commands at once show it once, and the choice in protocol.json is never read or written here, so an
    `agent-pair protocol` that lands meanwhile keeps its word."""
    try:
        if not stream.isatty():
            return False
        Path(system.STATE).mkdir(parents=True, exist_ok=True)
        os.close(os.open(Path(system.STATE) / SHOWN_FILE, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o644))
    except (AttributeError, ValueError, OSError):   # not a terminal we can tell, already shown, or no state folder
        return False
    paint = PALETTE and PALETTE.wanted(stream)
    for line in PAIR_EXAMPLE:
        print(PALETTE.terminal(line) if paint else line, file=stream)
    return True
