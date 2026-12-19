"""Check, install and roll back: the steps behind ./install.sh.

Locks: an installation or rollback that changes anything under ~/ai-memory first takes the lock
`ai-memory link` holds on the memory index, then the installer's own (memory_rules.index_lock, then
transaction.install_lock), so a link never interleaves with reading, merging, journaling and replacing
the index. Packages and agent CLIs install before that, under the installer's lock alone.
decision: installer-index-lock-order
"""
import contextlib
from dataclasses import dataclass, field
from datetime import datetime, timezone
from fnmatch import fnmatchcase
import json
import os
from pathlib import Path, PurePosixPath
import pwd
import re
import shutil

from . import generation, memory_rules, packages, preflight, relays
from .desktop import Desktop, extensions_with_schema, refresh_caches
from .fsops import Home, Unsafe
from .manifest import load
from .plan import UNIT_FOLDER, Context, PlanError, build, describe, masked_note, passive_unit
from .stage import SAFE_HOME
from .transaction import (STATE_DIR, Interrupted, RollbackRefused, Transaction, install_lock, journals, latest,
                          load_journal, rollback as undo, unfinished)

SAFE_VALUE = re.compile(r'/[A-Za-z0-9_./+-]+')


class Refused(RuntimeError):
    """The installer stopped before changing anything."""


@dataclass
class Options:
    home: Path
    real: bool                          # the home is the account's own home
    components: list | None = None
    agent_policy: str | None = None
    versions: dict = field(default_factory=dict)
    packages: bool = False              # install missing Ubuntu packages and snaps
    agents: bool = False                # install missing agent CLIs
    desktop: bool = False               # GNOME settings, user units and caches
    force_relay: bool = False           # change what a running relay reads anyway (--force-while-relay-runs)


def account_home():
    return Path(pwd.getpwuid(os.getuid()).pw_dir).resolve()


def resolve_values(home, real):
    """Placeholder values for the target user, never another account's paths."""
    claude = packages.find('claude', home, real) or str(home / '.local/bin/claude')
    ghostty = (shutil.which('ghostty') if real else None) or '/usr/bin/ghostty'
    values = {'HOME': str(home), 'CLAUDE_BIN': claude, 'GHOSTTY_BIN': ghostty}
    for name, value in values.items():
        if not SAFE_VALUE.fullmatch(value):
            raise Refused(f'{name} resolves to {value!r}, which cannot be written unquoted into desktop entries.')
    return values


def desktop_operations(manifest, chosen, home):
    operations = []
    for name in chosen:
        component = manifest.components[name]
        if 'gsettings' in component:
            data = json.loads((manifest.repo / component['gsettings']).read_text())
            for op in ('set', 'add', 'remove'):
                operations += [(op, *row) for row in data.get(op, [])]
        if 'extension' in component:
            uuid, schema = component['extension'], component['settings-schema']
            others = extensions_with_schema(home, schema, uuid)
            if others:
                operations.append(('remove', 'org.gnome.shell', 'enabled-extensions', others))
            operations.append(('remove', 'org.gnome.shell', 'disabled-extensions', [uuid]))
    return operations


def restarts(manifest, chosen, changed):
    """The services to restart because a file their program reads changed: restart-on in components.toml, matched
    against changed (home paths, library files by their lib/<package>/... path)."""
    return {unit for name in chosen for unit, patterns in manifest.components[name].get('restart-on', {}).items()
            if any(fnmatchcase(path, pattern) for path in changed for pattern in patterns)}


def relay_guard(patterns, paths, home, options, log, doing):
    """Refuse (Refused) to change, while a relay runs, a file it, its hooks or the Workspace monitor read (patterns:
    relay-guard in components.toml), naming each relay and how to proceed. --force-while-relay-runs warns instead.
    Returns the relays found when going ahead."""
    touched = sorted(path for path in paths if any(fnmatchcase(path, pattern) for pattern in patterns))
    if not touched:
        return []
    shown = ', '.join('~/' + path for path in touched[:3]) + (f' and {len(touched) - 3} more' if len(touched) > 3 else '')
    try:
        found = relays.running(home)
    except relays.Uncertain as error:
        unknown = (f'the installer cannot tell whether a relay is running ({error}), and this {doing} changes files a '
                   f'running relay, its hooks or the Workspace monitor read ({shown})')
        if options.force_relay:
            log(f'Warning: {unknown}; going ahead (--force-while-relay-runs).')
            return [unknown]
        raise Refused(unknown[0].upper() + unknown[1:] + '. Make it readable and run this again, or add '
                      '--force-while-relay-runs to go ahead anyway.') from error
    if not found:
        return []
    library = all(PurePosixPath(path).is_relative_to(generation.LIB) for path in touched)
    held = {relays.pinned(relay, home) for relay in found}
    rewrites = any(PurePosixPath(path).is_relative_to(generation.LIB / name) for path in touched for name in held if name)
    if library and None not in held and not rewrites:
        # Only a new generation and the default link change, and every running relay is pinned to a generation that
        # stays: each keeps running its own release (decision: relays-keep-their-release).
        log(f"{len(found)} relay(s) running, each on its own release; this {doing} changes only the library's new "
            'generation and the default for new relays, so it goes ahead.')
        return []
    running = '\n'.join(relays.described(found, home))
    if options.force_relay:
        log(f'Warning: {doing} goes ahead while a relay runs (--force-while-relay-runs), changing {shown}:\n{running}\n'
            'That relay may fail at its next hook or reply; end it and start it again if it does.')
        return found
    raise Refused(f'A relay is running, and this {doing} changes files it, its hooks or the Workspace monitor read '
                  f'({shown}):\n{running}\nEnd it first, then run this again. To go ahead anyway, add '
                  '--force-while-relay-runs; the relay may then fail at its next hook or reply.')


def kept_generations(home):
    """One line per library generation on disk, with the one in use and the running relays that hold each: the list
    informs; nothing is deleted from it (decision: relays-keep-their-release)."""
    try:
        names, current = generation.generations(Home(home)), generation.active(Home(home))
    except (generation.LibraryError, OSError):
        return []
    try:
        found = relays.running(home)
    except relays.Uncertain:
        found = []
    holders = {}
    for relay in found:
        holders.setdefault(relays.pinned(relay, home), []).append(relay)
    lines = []
    for name in names:
        notes = (['in use for new relays'] if name == current else []) + [
            f'held by the relay in {relay.project or relay.folder}' for relay in holders.get(name, [])]
        lines.append(f'  generation     ~/{generation.LIB}/{name}' + (f' ({"; ".join(notes)})' if notes else ' (kept)'))
    return lines


def installed(manifest, home, name):
    """True when component name is installed in home: every file it installs (seeds and libraries aside) is in
    place, or a completed installation listed it and at least one of those files is still there."""
    files = [entry.target for entry in manifest.entries
             if entry.component == name and entry.kind == 'file' and not entry.library]
    present = [target for target in files if home.state(target).kind == 'file']
    if files and len(present) == len(files):
        return True
    return bool(present) and any(journal.get('status') == 'complete' and name in journal.get('components', [])
                                 for _, journal in journals(home))


def followers(manifest, home, chosen):
    """[(component, the chosen one it follows)] for components installed in home that are upgraded with one of
    chosen (upgrade-with in components.toml) but not chosen themselves."""
    found = []
    for name, component in manifest.components.items():
        leaders = [leader for leader in component.get('upgrade-with', []) if leader in chosen]
        if name not in chosen and leaders and installed(manifest, home, name):
            found.append((name, leaders[0]))
    return found


def units_for(manifest, chosen):
    return [unit for name in chosen for unit in manifest.components[name].get('units', [])]


class Run:
    """One check or installation."""

    def __init__(self, options, log=print, desktop=None, manifest=None):
        self.options = options
        self.log = log
        self.manifest = manifest or load()
        if not SAFE_HOME.fullmatch(str(Path(options.home).resolve())):
            raise Refused(f'{options.home}: use a home path without spaces or shell metacharacters.')
        if not options.real and account_home().is_relative_to(Path(options.home).resolve()):
            raise Refused(f'{options.home} is your own home or contains it; staging needs a separate folder.')
        self.home = Home(options.home)
        self.chosen = self.manifest.closure(options.components or self.manifest.default)
        # A component installed here that is upgraded with a chosen one comes along (OpenCode with the relay).
        self.followers = followers(self.manifest, self.home, self.chosen)
        if self.followers:
            self.chosen = self.manifest.closure(self.chosen + [name for name, _ in self.followers])
        self.desktop = desktop or (Desktop() if options.desktop else None)
        self.agents = packages.agents_from(self.manifest.components['agents'], options.versions) \
            if 'agents' in self.chosen else []

    # --- facts ---------------------------------------------------------------
    def platform_problems(self):
        return preflight.problems(self.manifest.supported, preflight.facts()) if self.options.real else []

    def wanted_packages(self):
        apt, snaps = [], []
        for name in self.chosen:
            apt += self.manifest.components[name].get('apt', [])
            snaps += self.manifest.components[name].get('snap', [])
        return apt, snaps

    def missing(self):
        if not self.options.packages:
            return [], []
        apt, snaps = self.wanted_packages()
        return packages.missing_apt(apt), packages.missing_snaps(snaps, self.home.root, self.options.real)

    def missing_agents(self):
        if not self.options.agents:
            return []
        return [agent for agent in self.agents if not packages.find(agent.name, self.home.root, self.options.real)]

    def masked_units(self):
        """Units the files would install that systemd reports as masked (also runtime masks), asked
        read-only on a real installation or when activating; a staging folder has no systemd to ask."""
        if not (self.desktop or self.options.real):
            return {}
        desktop = self.desktop or Desktop()
        found = {}
        for entry in self.manifest.select(self.chosen):
            if entry.target.startswith(UNIT_FOLDER) and entry.source:
                name = PurePosixPath(entry.target).name
                state = desktop.unit_state(name)['enabled']
                if state.startswith('masked'):
                    found[name] = state
        return found

    def plan(self):
        values = resolve_values(self.home.root, self.options.real)
        context = Context(home=self.home, values=values, real=self.options.real, env=dict(os.environ),
                          agent_policy=self.options.agent_policy, masked=self.masked_units())
        following = [f'{name} is installed here, so it is upgraded with {leader}' for name, leader in self.followers]
        try:
            plan = build(self.manifest, context, self.chosen)
        except (PlanError, Unsafe) as error:
            # Planned before anything changes: a follower that cannot be upgraded stops the whole installation.
            raise Refused(str(error) + ''.join(f'\n({line}; nothing was changed.)' for line in following)) from error
        plan.notes[0:0] = [line + '.' for line in following]
        return plan

    def desktop_steps(self, plan):
        if not self.desktop:
            return [], [], []
        settings, skipped = self.desktop.plan_settings(desktop_operations(self.manifest, self.chosen, self.home.root))
        changed = plan.changed()
        names = [name for name in units_for(self.manifest, self.chosen) if name not in plan.masked]
        restart = {name for name in names if f'.config/systemd/user/{name}' in changed or
                   (name.endswith('.timer') and f'.config/systemd/user/{name[:-6]}.service' in changed)}
        restart |= restarts(self.manifest, self.chosen, changed) & set(names)
        units = self.desktop.plan_units(names, restart)
        for name in self.desktop.masked:
            plan.notes.append(masked_note(name, 'systemd reports it as masked'))
        return settings, units, skipped

    # --- check ---------------------------------------------------------------
    def check(self):
        log = self.log
        log(f'Target: {self.home.root}' + ('' if self.options.real else ' (a staging folder: files only)'))
        log('Components: ' + ', '.join(self.chosen))
        problems = self.platform_problems()
        for path, _journal in unfinished(self.home):
            log(f'An earlier installation or rollback did not finish: ./install.sh --rollback {path}')
        apt, snaps = self.missing()
        if apt:
            log('Ubuntu packages to install: ' + ' '.join(apt))
        if snaps:
            log('Snaps to install: ' + ', '.join(s['name'] for s in snaps))
        for agent in self.missing_agents():
            log(f'{agent.name}: would download {agent.installer} and run it for release "{agent.version}"')
        for agent in self.agents:
            found = packages.find(agent.name, self.home.root, self.options.real)
            if found:
                log(f'{agent.name}: keeping {found}')
        plan = self.plan()
        settings, units, skipped = self.desktop_steps(plan)
        self.report_plan(plan, settings, units, skipped)
        try:
            relay_guard(self.manifest.relay_guard, plan.changed(), self.home.root, self.options, log, 'installation')
        except Refused as refused:
            log(f'\n--install would stop here. {refused}')
        if problems:
            log('\nThis system is not the tested target, so --install would stop here:')
            for reason in problems:
                log('  ' + reason)
            return 2
        log('\nNothing was changed. Run with --install to apply this.')
        return 0

    def report_plan(self, plan, settings, units, skipped):
        log = self.log
        if plan.changes:
            log(f'\nFiles ({len(plan.changes)} changes):')
            for line in describe(plan):
                log(line)
        else:
            log('\nFiles: everything is already in place.')
        for path, reason in plan.kept:
            log(f'  kept           ~/{path} ({reason})')
        for line in kept_generations(self.home.root):
            log(line)
        for step in settings:
            log(f'  GNOME          {step["schema"]} {step["key"]}: {step["before"]} → {step["after"]}')
        for name in skipped:
            log(f'  GNOME          {name}: not on this desktop, skipped')
        for step in units:
            log(f'  service        {step["unit"]}: ' + ('restart' if step['after'].get('restart') else 'enable and start'))
        for change in plan.changes:
            if passive_unit(change.path) and self.desktop:
                log(f'  service        {PurePosixPath(change.path).name}: systemd rereads it; never started, stopped '
                    'or restarted')
        for note in plan.notes:
            log('  note: ' + note)

    # --- install -------------------------------------------------------------
    def install(self):
        log = self.log
        problems = self.platform_problems()
        if problems:
            raise Refused('This system is not the tested target, so nothing was changed:\n'
                          + '\n'.join('  ' + p for p in problems))
        with install_lock(self.home):
            self.refuse_unfinished()
            # Settle every file change first: a broken setting, an unsafe symlink or a running relay whose files
            # would change stops the installation before any package or agent CLI is installed.
            first = self.plan()
            warned = relay_guard(self.manifest.relay_guard, first.changed(), self.home.root, self.options, log,
                                 'installation')
            memory = memory_rules.touches_memory(c.path for c in first.changes)
            apt, snaps = self.missing()
            packages.install_apt(apt, log)
            packages.install_snaps(snaps, log)
            versions = self.install_agents()
        while True:
            with contextlib.ExitStack() as locks:
                # The memory index lock first, then the installer's own, the order a rollback uses too.
                if memory:
                    try:
                        locks.enter_context(memory_rules.index_lock(self.home, log))
                    except memory_rules.IndexBusy as busy:
                        self.stopped_after_packages(busy, apt, snaps, versions)
                        raise
                locks.enter_context(install_lock(self.home))
                self.refuse_unfinished()
                plan = self.plan()        # again, now that the agent CLIs' paths are known
                if memory or not memory_rules.touches_memory(c.path for c in plan.changes):
                    # Once more right before the changes: a relay may have started meanwhile.
                    relay_guard(self.manifest.relay_guard, plan.changed(), self.home.root, self.options,
                                (lambda *_: None) if warned else log, 'installation')
                    return self.transact(plan, apt, snaps, versions)
            memory = True                 # ~/ai-memory changed since the first plan: plan again with its lock held

    @staticmethod
    def stopped_after_packages(busy, apt, snaps, versions):
        """The memory index stayed busy after the package step: raise IndexBusy naming what that step had already
        installed (it stays), rather than saying nothing was changed. Returns when it had installed nothing."""
        done = [f'Ubuntu packages {" ".join(apt)}'] if apt else []
        done += [f'snaps {", ".join(snap["name"] for snap in snaps)}'] if snaps else []
        done += [f'{name} ' + (f'{info["version"]} ' if info.get('version') else '') + f'at {info["path"]}'
                 for name, info in versions.items() if info.get('installed')]
        if done:
            raise memory_rules.IndexBusy(busy.held, 'so no file was changed. These were already installed and stay: '
                                         + '; '.join(done) + '. Run the installer again when that command has '
                                         'finished.') from None

    def refuse_unfinished(self):
        stuck = unfinished(self.home)
        if stuck:
            raise Refused('An earlier installation or rollback did not finish. Restore it first with\n'
                          f'  ./install.sh --rollback {stuck[-1][0]}')

    def transact(self, plan, apt, snaps, versions):
        """Journal and apply the file plan with the desktop steps, under the locks install() holds."""
        log = self.log
        settings, units, skipped = self.desktop_steps(plan)
        self.report_plan(plan, settings, units, skipped)
        if not (plan.changes or settings or units):
            installed = apt or snaps or any(info['installed'] for info in versions.values())
            log('\nFiles and settings were already in place.' if installed
                else '\nEverything is already installed; nothing was changed.')
            self.final_notes(plan, None, versions)
            return 0
        meta = {'components': self.chosen, 'agent_policy': self.options.agent_policy, 'agents': versions,
                'packages_installed': apt + [s['name'] for s in snaps],
                'relay_guard': self.manifest.relay_guard}       # what a rollback of it must not change under a relay
        transaction = Transaction(self.home, plan, self.desktop, meta)
        folder = transaction.prepare(settings, units)
        try:
            transaction.apply()
        except BaseException:
            generation.tidy(self.home)
            self.report_failure(transaction.journal, folder)
            raise
        if self.options.desktop:
            for cache in refresh_caches(self.home.root, None, {c.path for c in plan.changes}):
                log(f'Refreshed the {cache}.')
        # Every published generation stays: a relay started on one keeps running it (decision:
        # relays-keep-their-release). --check lists them with the relays that hold each.
        log(f'\nInstalled. Backup and journal: {folder}')
        self.final_notes(plan, folder, versions)
        return 0

    def report_failure(self, journal, folder):
        recovery = journal.get('recovery', {})
        log = self.log
        if journal.get('status') == 'rolled-back':
            log(f'\nThe installation failed ({journal.get("error")}); everything it had changed was put back.')
            for item in recovery.get('kept', []):
                log('  left in place: ' + item)
        else:
            log(f'\nThe installation failed ({journal.get("error")}) and could not undo everything.')
            for problem in recovery.get('problems', []):
                log('  not undone: ' + problem)
            if recovery.get('undo_error'):
                log('  the undo itself failed: ' + recovery['undo_error'])
            log('Changes made by you or another program were kept. Review them, then run\n'
                f'  ./install.sh --rollback {folder}\n'
                'Add --keep-changed to keep those changes and restore everything else.')
        log(f'Details: {folder}/journal.json')

    def install_agents(self):
        versions = {}
        for agent in self.agents:
            found = packages.find(agent.name, self.home.root, self.options.real)
            if not found and self.options.agents:
                self.home.mkdir(STATE_DIR / 'downloads', 0o700)
                downloads = self.home.root / STATE_DIR / 'downloads'
                self.log(f'Installing {agent.name} with its official installer ({agent.docs}):')
                found, version = packages.install_agent(agent, self.home.root, downloads, self.log)
                versions[agent.name] = {'path': found, 'version': version, 'installed': True,
                                        'release': agent.version, 'installer': agent.installer}
            elif found:
                # Files-only modes may locate a CLI for rendered paths, but must never run it.
                version = packages.version_of(found) if self.options.agents else None
                versions[agent.name] = {'path': found, 'version': version, 'installed': False}
        return versions

    def record(self, versions):
        """Keep what this installation used and found in ~/.local/state/workbench/installed.json."""
        record = {'installed': datetime.now(timezone.utc).isoformat(), 'components': self.chosen,
                  'agent_policy': self.options.agent_policy, 'agents': versions}
        self.home.write(STATE_DIR / 'installed.json', (json.dumps(record, indent=2) + '\n').encode(), 0o600)

    def final_notes(self, plan, folder, versions):
        log = self.log
        if self.options.real:
            self.record(versions)
        changed = {c.path for c in plan.changes}
        for name, info in versions.items():
            version = info['version'] or 'present; not run (files only)'
            log(f'{name}: {version} at {info["path"]}' + (' (installed now)' if info['installed'] else ''))
        notes = []
        if not self.options.real:
            notes.append(f'Staged into {self.home.root}; nothing else on this system was changed.')
        elif '.bashrc' in changed or '.inputrc' in changed:
            notes.append('Open a new terminal window: the shell setup loads in new shells only.')
        if self.options.real and '.config/tmux/workspace.conf' in changed:
            # tmux reads its configuration when its server starts; reopening a Workspace can reuse the server
            # (decision: wrapped-path-open, the v4.0.5 update). Said only; nothing probes or reloads a server.
            notes.append('A running Workspace server keeps its mouse bindings until the configuration is reloaded or the '
                         'server restarts.')
        if self.options.real and any('gnome-shell/extensions' in p for p in changed):
            notes.append('Log out and back in once: GNOME loads a newly installed extension (Super+V) at login.')
        if self.options.real and 'agents' in self.chosen:
            notes.append('Sign in to each agent yourself: run `claude`, then `codex`, once each.')
        if not self.options.desktop and self.options.real:
            notes.append('--no-activate: packages, GNOME settings and services were left alone.')
        if self.options.desktop:
            session = self.desktop.session_environment()
            for name in ('CODEX_HOME', 'CLAUDE_CONFIG_DIR'):
                if os.environ.get(name) and session.get(name) != os.environ[name]:
                    notes.append(f'{name} is set in this terminal but not for the whole desktop session, so the '
                                 'workspace, its menus and the monitor would use the default folder. Set it in '
                                 '~/.config/environment.d/ and log in again (see docs/install.md).')
        for note in notes:
            log('• ' + note)
        if folder:
            log(f'To undo the file and settings changes: ./install.sh --rollback {folder}')
            log('A rollback does not remove installed packages, agent CLIs or sign-ins, and it keeps '
                'memory notes you have written since.')


def rollback(options, folder, log=print, desktop=None, keep_changed=False):
    home = Home(options.home)

    def chosen():
        target = latest(home) if folder in ('last', 'latest') else Path(folder).expanduser().absolute()
        return target, load_journal(home, target)[1]

    target, journal = chosen()          # read only, to know which locks it needs
    with contextlib.ExitStack() as locks:
        # The memory index lock first (when the backup changed ~/ai-memory), then the installer's own.
        if memory_rules.journal_touches_memory(journal):
            locks.enter_context(memory_rules.index_lock(home, log))
        locks.enter_context(install_lock(home))
        again, journal = chosen()
        if again != target:
            raise Interrupted(f'Another installation finished while this rollback waited, so "{folder}" now means '
                              f'{again}; nothing was restored. Run the rollback again.')
        needs_desktop = any(step['type'] != 'path' for step in journal.get('steps', []))
        if needs_desktop and not desktop:
            if not options.real:
                raise Refused('This backup also changed GNOME settings and services; roll it back from that account.')
            desktop = Desktop()
        # A journal from before the guard has no patterns of its own: this checkout's are used.
        patterns = journal['relay_guard'] if 'relay_guard' in journal else load().relay_guard
        relay_guard(patterns, [step['path'] for step in journal.get('steps', []) if step.get('type') == 'path'],
                    home.root, options, log, 'rollback')
        outcome = undo(home, target, desktop, keep_changed=keep_changed)
        generation.tidy(home)           # a generation the rollback emptied goes, with what Python cached in it
        log(f'Rolled back {target}: {len(outcome.restored)} item(s) restored.')
        for item in outcome.left:
            log('  left in place: ' + item)
        log('Installed packages, agent CLIs, sign-ins and memory notes written since are not part of a rollback.')
        return 0


__all__ = ['Options', 'Run', 'Refused', 'RollbackRefused', 'rollback']
