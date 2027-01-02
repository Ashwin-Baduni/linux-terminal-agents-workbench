"""What a relay's start writes: the folder its briefs name (pinned in its config), each member's brief and first
message, the release and reference files it keeps, and the read-only copy of those files its members see (written before
any member starts). A saved relay keeps the rules it was started with: dispatch reads them from its config, and nothing
here changes that. Version 4 is the only rules a new relay runs (decision: version-4-only)."""
from __future__ import annotations

import os
from pathlib import Path

from . import system
from .dispatch import protocol_of
from .shared.pair_text import STATUS_COMMAND
from .session_files import write_session_files

V4 = 4
# The revision of version 4's rules a relay started now follows, saved in its config before setup as v4_rules (a
# config with none ran revision 1; decision: relay-finish-v4-0-6).
V4_RULES = 13   # decision: a-limit-with-a-known-end
V4_SHAPES = ('pair', 'three', 'four')
CHOICES = ('4',)                    # what --protocol takes; kept so that a command which names it still runs
CONTROLS_ROOT_ENV = 'AGENT_PAIR_CONTROLS_ROOT'
AGENT_NAMES = {'claude': 'Claude', 'codex': 'Codex', 'opencode': 'OpenCode'}
# The first lines a running member gets: its token lets the relay find a joined Codex's conversation, as in every
# relay's setup text.
TOKEN_LINE = '(Relay {token}. If you had a relay brief before, this one replaces it.)\n\n'


# --- the rules of a new session -------------------------------------------------------------------------------------

def new_protocol(shape, requested=None):
    """The protocol a new relay of this shape saves in its config: 4. requested (--protocol) may name it; any other
    word is refused before anything is written."""
    if shape not in V4_SHAPES:
        raise ValueError('Unknown relay shape: ' + str(shape))
    if requested is not None and requested not in CHOICES:
        raise ValueError(f'--protocol: {requested!r} is not a relay protocol this agent-pair runs; use 4 or leave it out.')
    return V4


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
    return controls.brief(topo, role, members, config['folder'], STATUS_COMMAND, folder, agents, sandboxed,
                          top_agent(config, topo))


def top_agent(config, topo):
    """The top's configured agent, fixed at the relay's start, for the texts that differ by it; '' for a relay under
    older rules, which keeps its texts."""
    if (config.get('v4_rules') or 1) < 11:
        return ''
    return str(((config.get('roles') or {}).get(topo.top) or {}).get('agent') or '')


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
    topo = topology.get(shape)
    shared, texts = Path(config['controls']), {}
    for name, text in controls.files(topo).items():
        source = shared / name
        try:
            texts[name] = source.read_text() if source.is_file() and not source.is_symlink() else text
        except (OSError, UnicodeDecodeError):
            texts[name] = text
    first = f'{topo.top}/{controls.FILES[0]}'   # the shared file serves any lead; this copy is this relay's lead's own
    texts[first] = controls.noted_for(texts[first], top_agent(config, topo))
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
