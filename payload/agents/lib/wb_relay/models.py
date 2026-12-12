"""The agents and models a relay can start: the model lists (Claude's, Codex's from its cache, OpenCode's), parsing
and naming an agent:model[:effort] choice, the command line that starts an agent with the relay's hooks and brief,
and the public-folder list OpenCode needs before it may run."""
from __future__ import annotations

import hashlib
import json
import os
from pathlib import Path
import re

from .legacy.pair_text import role_brief
from .system import BIN, HOME, HOOK, STATE, binary, read_json


EFFORTS = ('low', 'medium', 'high', 'xhigh', 'max')
# OpenCode reaches many models through its Zen gateway, which is a third party: its agents only
# ever run in public folders (see publicly_listed). The model names are what `opencode models` prints.
OPENCODE_MODELS = [('opencode/deepseek-v4.1-flash-free', 'DeepSeek V4.1 Flash (free)'),
                   ('opencode/mimo-v2.6-flash-free', 'MiMo V2.6 Flash (free)'),
                   ('opencode/glm-5.3-flash-free', 'GLM 5.3 Flash (free)'),
                   ('opencode/longcat-2.5-free', 'LongCat 2.5 (free)'),
                   ('opencode/deepseek-v4.1-flash', 'DeepSeek V4.1 Flash'),
                   ('opencode/deepseek-v4-pro', 'DeepSeek V4 Pro')]
OPENCODE_PLUGIN = HOME / '.local/share/agent-pair/opencode-plugin/agent-pair.js'
VISIBILITY_NOTE = HOME / 'ai-memory/repo-visibility.md'
# Scratch folders for tests: toy code only, so OpenCode may work there.
OPENCODE_SANDBOX = HOME / '.local/share/agent-pair/tests/sandbox'
CLAUDE_MODELS = [('claude-fable-5-2', 'Fable 5.2'), ('claude-opus-5-5', 'Opus 5.5'),
                 ('claude-sonnet-5-5', 'Sonnet 5.5'), ('claude-haiku-5-5', 'Haiku 5.5')]


# --- agents and models -----------------------------------------------------

def codex_models():
    data = read_json(Path(os.environ.get('CODEX_HOME') or HOME / '.codex').expanduser() / 'models_cache.json', {})
    models = data.get('models', []) if isinstance(data, dict) else []
    listed = sorted((m for m in models if m.get('visibility') == 'list' and m.get('slug')),
                    key=lambda m: m.get('priority', 99))
    return [(m['slug'], m.get('display_name') or m['slug']) for m in listed] or [('gpt-6-astra', 'GPT-6-Astra')]


def choices():
    """(spec, label) for every agent/model the picker offers."""
    rows = [('codex:' + slug, 'Codex · ' + name) for slug, name in codex_models()]
    rows += [('claude:' + slug, 'Claude · ' + name) for slug, name in CLAUDE_MODELS]
    rows += [('opencode:' + slug, 'OpenCode · ' + name) for slug, name in OPENCODE_MODELS]
    return rows


def parse_spec(text):
    """'codex:gpt-6-astra:high' -> {'agent', 'model', 'effort'}; effort is optional."""
    parts = text.split(':')
    if parts[0] in ('claude', 'codex') and len(parts) == 1:
        return {'agent': parts[0], 'model': '', 'effort': ''}  # Its own default model; /model changes it.
    if parts[0] not in ('claude', 'codex', 'opencode') or len(parts) not in (2, 3) or not parts[1]:
        raise ValueError('Agent must look like codex:gpt-6-astra, claude:claude-opus-5-5[:effort] or opencode:opencode/deepseek-v4.1-flash-free, not ' + text)
    effort = parts[2] if len(parts) == 3 and parts[2] not in ('', 'default') else ''
    if effort and effort not in EFFORTS + ('ultra',):
        raise ValueError('Unknown effort ' + effort)
    return {'agent': parts[0], 'model': parts[1], 'effort': effort}


def describe(spec):
    if not spec.get('model'):
        return {'opencode': 'OpenCode'}.get(spec['agent'], spec['agent'].title())
    names = dict({'codex': codex_models, 'opencode': lambda: OPENCODE_MODELS}.get(spec['agent'], lambda: CLAUDE_MODELS)())
    text = {'opencode': 'OpenCode'}.get(spec['agent'], spec['agent'].title()) + ' · ' + names.get(spec['model'], spec['model'])
    return text + (' · ' + spec['effort'] if spec['effort'] else '')


# Turn start and end, a turn that failed or was interrupted, a conversation cleared or compacted, the agent
# quitting, and tool calls as a heartbeat. Codex reports no failed turn: its screen says why it stopped.
CLAUDE_HOOKS = ('UserPromptSubmit', 'Stop', 'StopFailure', 'SessionStart', 'SessionEnd', 'PostToolUse', 'PostToolUseFailure')
CODEX_HOOKS = ('UserPromptSubmit', 'Stop', 'Interrupt', 'SessionStart', 'SessionEnd', 'PostToolUse')
ACTIVITY = ('PreToolUse', 'PostToolUse', 'PostToolUseFailure')


def public_entries():
    """(folder, is_data) for each folder on the public list in ~/ai-memory/repo-visibility.md. A line that says
    'data folder' marks a dataset folder: public, and mounted read-only in every OpenCode sandbox."""
    try:
        text = VISIBILITY_NOTE.read_text()
    except OSError:
        return []  # No list, no public folders.
    section = text.split('**Public list', 1)[-1].split('**Private', 1)[0] if '**Public list' in text else ''
    return [(Path(os.path.expanduser(path)).resolve(), 'data folder' in rest)
            for path, rest in re.findall(r'^- `([^`]+)`(.*)$', section, re.M)]


def public_root(folder):
    """The listed public folder that contains folder (or is it); None when folder is private, which is every
    folder not on the list."""
    folder = Path(folder).resolve()
    if folder == OPENCODE_SANDBOX.resolve() or OPENCODE_SANDBOX.resolve() in folder.parents:
        return OPENCODE_SANDBOX.resolve()
    return next((path for path, _ in public_entries() if folder == path or path in folder.parents), None)


def public_data_folders():
    """The public dataset folders that exist right now (a drive may not be mounted)."""
    return [path for path, is_data in public_entries() if is_data and path.is_dir()]


def publicly_listed(folder):
    """Whether folder is on the public list (every other folder is private)."""
    return public_root(folder) is not None


def opencode_command(spec, brief, folder, prompt, resume):
    """OpenCode with the relay plugin and the brief, through session-only config (never its global config)."""
    if not publicly_listed(folder):
        raise ValueError('OpenCode sends your prompts and code to a third-party model gateway, so it only runs in public '
                         'folders, and ' + str(folder) + ' is not on the public list in ' + str(VISIBILITY_NOTE) +
                         '. Ask the human to add it to that list first, or use Claude or Codex here.')
    briefs = STATE / 'briefs'
    briefs.mkdir(parents=True, exist_ok=True)
    brief_file = briefs / (hashlib.sha1(brief.encode()).hexdigest()[:12] + '.md')
    brief_file.write_text(brief)
    # Unattended: the relay never answers a permission prompt, so nothing may ask. The sandbox is the boundary (outside
    # paths do not exist there, datasets are read-only mounts), so OpenCode's own outside-folder rule is allowed: denying
    # it would only stop the agent reading the public datasets. Sharing off; the global Claude files are never read.
    config = {'plugin': [OPENCODE_PLUGIN.as_uri()], 'instructions': [str(brief_file)], 'share': 'disabled',
              'autoupdate': False, 'permission': {'edit': 'allow', 'bash': 'allow', 'webfetch': 'allow',
                                                  'external_directory': 'allow', 'question': 'deny'}}
    args = ['env', 'OPENCODE_CONFIG_CONTENT=' + json.dumps(config), 'OPENCODE_DISABLE_CLAUDE_CODE=1',
            'AGENT_PAIR_BIN=' + str(BIN), binary('opencode'), '-m', spec['model']]
    if spec.get('effort'):
        args += ['--variant', spec['effort']]
    if resume:
        args += ['-s', resume]
    return args + (['--prompt', prompt] if prompt else [])


def agent_command(spec, role, folder, other, prompt, resume=None, brief=None):
    """The agent with the pair's hooks and brief; resume carries on an earlier conversation (a restart). brief: the
    relay's own when its shape has one (four agents), else the pair brief for the role."""
    brief = brief or role_brief(role, spec['agent'], folder, other)
    if spec['agent'] == 'opencode':
        return opencode_command(spec, brief, folder, prompt, resume)
    if spec['agent'] == 'claude':
        hooks = {event: [{'hooks': [{'type': 'command', 'command': HOOK}]}] for event in CLAUDE_HOOKS}
        args = [binary('claude'), *(['--model', spec['model']] if spec.get('model') else []),
                '--settings', json.dumps({'hooks': hooks}), '--append-system-prompt', brief]
        if spec.get('effort'):
            args += ['--effort', spec['effort']]
        if resume:
            args += ['--resume', resume]
    else:
        # JSON strings are valid TOML basic strings, so json.dumps quotes -c values safely.
        hook = '[{hooks=[{type="command",command=' + json.dumps(HOOK) + '}]}]'
        # Never an update prompt at start: the relay's Enter could answer it.
        args = [binary('codex'), *(['resume'] if resume else []), *(['-m', spec['model']] if spec.get('model') else []),
                '-c', 'check_for_update_on_startup=false']
        for event in CODEX_HOOKS:
            args += ['-c', f'hooks.{event}=' + hook]
        args += ['-c', 'developer_instructions=' + json.dumps(brief, ensure_ascii=False)]
        if spec.get('effort'):
            args += ['-c', 'model_reasoning_effort=' + json.dumps(spec['effort'])]
        if resume:
            args.append(resume)
    return args + ([prompt] if prompt else [])
