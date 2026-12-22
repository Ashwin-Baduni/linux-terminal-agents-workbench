"""Which release this relay program is, and the pin a version 4 relay saves when it starts (decision:
relays-keep-their-release).

A relay started under one release keeps running that release's library while newer ones are installed. Its config
gains, before any member, hook or strip runs:

    "release": {"pin": 1, "label": "v4.1.1", "generation": "gen-0123456789abcdef", "shared": 1}

pin         the format of this record; a reader that meets a higher one refuses the relay rather than guess
label       the release, shown on the strip, in `agent-pair status` and in the relay controls
generation  the library folder under ~/.local/share/workbench/lib/ this process was loaded from, or '' when it runs
            from a checkout (tests, a scripted run): such a relay follows lib/current, as before pins
shared      the version of what every relay shares with the others and with the Workspace (the status fields the
            Workspace reads, the shutdown decision); a release that changes it says so and waits for a quiet machine

The entry programs (payload/agents/bin/agent-pair, payload/workspace/workspace.py) read the pin before any import and
put that generation on the path; this module is only what the library itself knows. The installer keeps every
published generation, so a pin keeps pointing at a whole one."""
from __future__ import annotations

import re
from pathlib import Path

LABEL = 'v4.3.0'    # tests/installer/test_relay_pins.py keeps it equal to the newest "Official release" in .agent_log.md
PIN = 1
SHARED = 1
NAME = re.compile(r'gen-[0-9a-f]{16}')


def generation(here=None):
    """The library generation this code was loaded from (lib/gen-<id>/wb_relay/release.py), or '' outside one."""
    package = Path(here or __file__).resolve().parent
    name = package.parent.name
    return name if NAME.fullmatch(name) else ''


def pin():
    """The record a version 4 relay saves in its config at its start."""
    return {'pin': PIN, 'label': LABEL, 'generation': generation(), 'shared': SHARED}


def label(config):
    """The release a relay's config names, or '' for a relay saved before pins (or a legacy one)."""
    record = (config or {}).get('release')
    return str(record.get('label') or '') if isinstance(record, dict) else ''


def problem(config, lib):
    """Why this relay's pin cannot be honoured by the library root lib, or '' (also for a relay with no pin). The
    entry programs hold the same rule, written out before any import; this one is for the status and the tests."""
    record = (config or {}).get('release')
    if not isinstance(record, dict):
        return ''
    if not isinstance(record.get('pin'), int) or record['pin'] > PIN:
        return f"its release record has a pin format this program does not read ({record.get('pin')!r})"
    name = record.get('generation') or ''
    if not name:
        return ''
    path = Path(lib) / name
    if not NAME.fullmatch(str(name)) or path.is_symlink() or not path.is_dir():
        return f"it runs on release {record.get('label') or '?'} (library {name}), which is not installed here"
    return ''


def keep_reference(config):
    """True when this relay gets its own frozen copy of the reference files: every member reads plain files from the
    host. A relay with a sandboxed (OpenCode) member keeps the one shipped copy its sandbox mounts (selection)."""
    return not any(str(spec.get('agent', '')).split(':')[0] == 'opencode' for spec in (config.get('roles') or {}).values())
