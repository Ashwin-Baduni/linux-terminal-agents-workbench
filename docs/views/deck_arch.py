"""The relay's Archify diagrams for the views deck (docs/views/arch): native Archify sources, rendered by Archify's own
`finalize` (validate, deliver, the strict provenance check and its headless browser check), and the diagram itself
taken out of the rendered page for the deck.

  docs/views/arch/relay.architecture.json   the parts of a version 4 relay and what passes between them
  docs/views/arch/request.sequence.json     one request, from the orchestrator's reply to the coder's answer
  docs/views/arch/steps.json                 the deck's steps through each: the whole first, then each part lit

`build.py --arch` renders both with the pinned Archify (ARCHIFY_VERSION; the folder ARCHIFY names, else Archify's
usual skill folder) in the build's scratch folder, with no screen: Archify's browser check runs its own headless
browser. From each rendered page it keeps the diagram's SVG and the stylesheet rules Archify's own SVG export keeps
(rules for svg, :root, the themes and its semantic classes), scoped to the diagram and set to the light theme, and
records them in views.json with the source's digest. An ordinary build reuses that record and needs neither node nor
a browser; it refuses when a source changed since it was rendered, and so does --check (decision:
views-deck-generated)."""
import hashlib
import html
import json
import os
from pathlib import Path
import re
import subprocess

ARCHIFY_VERSION = '3.2.0'
SOURCES = {'relay-architecture': ('architecture', 'docs/views/arch/relay.architecture.json'),
           'request-sequence': ('sequence', 'docs/views/arch/request.sequence.json')}
STEPS = 'docs/views/arch/steps.json'
# The rules Archify's own SVG export keeps from its page (serializeSvg's hostStyle): svg, :root, the theme and preset
# blocks and its semantic classes (component, text, arrow and marker classes).
KEPT = re.compile(r'(^|,)\s*(svg|:root|\[data-theme|\[data-preset|\.c-|\.t-|\.a-|\.m-)')
DROPPED_ATTRIBUTES = re.compile(r'\s(?:on[a-z]+|data-guide-action|data-detail|data-detail-anchor|data-passport|'
                                r'data-composition-[a-z-]+|data-reader-[a-z-]+|aria-labelledby)="[^"]*"')


def digest(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def archify_home():
    return Path(os.environ.get('ARCHIFY') or Path.home() / '.claude/skills/archify')


def archify_version(home):
    return json.loads((home / 'package.json').read_text()).get('version')


def rules(css):
    """Top-level rules of a stylesheet: [(prelude, body)]; an @media or @supports block is skipped whole."""
    css, found, at = re.sub(r'/\*.*?\*/', '', css, flags=re.S), [], 0
    while True:
        start = css.find('{', at)
        if start < 0:
            return found
        prelude, depth, end = css[at:start].strip(), 1, start + 1
        while end < len(css) and depth:
            depth += {'{': 1, '}': -1}.get(css[end], 0)
            end += 1
        found.append((prelude, css[start + 1:end - 1]))
        at = end


def scoped(prelude, scope):
    """A selector list scoped to the diagram: :root and the theme and preset attributes name the diagram's own box,
    everything else lies inside it."""
    out = []
    for selector in (part.strip() for part in prelude.split(',')):
        if selector.startswith(':root'):
            out.append(scope + selector[5:])
        elif selector.startswith('html'):
            out.append(scope + selector[4:])
        elif selector.startswith(('[data-theme', '[data-preset')):
            out.append(scope + selector)
        else:
            out.append(f'{scope} {selector}')
    return ', '.join(out)


def extract(page, scope):
    """(css, svg) of one rendered Archify page: its diagram's SVG without scripts, handlers or viewer-only attributes,
    and the stylesheet rules its SVG export keeps, scoped to `scope` and pruned to the classes the SVG uses."""
    start = page.find('<svg viewBox="0 0')
    if start < 0:
        raise RuntimeError('no diagram in the rendered Archify page')
    svg = page[start:page.find('</svg>', start) + len('</svg>')]
    inner = ''.join(re.findall(r'<style[^>]*>(.*?)</style>', svg, re.S))
    svg = re.sub(r'<style[^>]*>.*?</style>', '', svg, flags=re.S)
    svg = re.sub(r'<script[^>]*>.*?</script>', '', svg, flags=re.S)
    svg = DROPPED_ATTRIBUTES.sub('', svg)
    svg = re.sub(r'\n\s+', '\n', svg)
    used = set(word for found in re.findall(r'class="([^"]+)"', svg) for word in found.split())
    sheets = [body for name, body in re.findall(r'<style(?: id="([^"]*)")?>(.*?)</style>', page[:start], re.S)
              if name != 'archify-fonts']
    kept, frames = [], {}
    for prelude, body in rules('\n'.join(sheets) + '\n' + inner):
        if prelude.startswith('@keyframes archify-'):
            frames[prelude.split()[1]] = f'{prelude}{{{body}}}'
            continue
        if prelude.startswith('@') or not (KEPT.search(prelude) or prelude.startswith('svg[data-node-ui]')):
            continue
        # The deck shows the classic look in the light theme: rules for the other looks, the dark theme (beyond the
        # default variables) and the viewer's own buttons (#ids) never apply to it.
        if re.search(r'data-preset="(?!classic)', prelude) or '#' in prelude \
                or ('data-theme="dark"' in prelude and not prelude.startswith(':root')):
            continue
        classes = set(re.findall(r'\.([A-Za-z][\w-]*)', prelude))
        if classes and not classes & used:
            continue
        kept.append(f'{scoped(prelude, scope)}{{{body.strip()}}}')
    named = ' '.join(kept)
    kept += [rule for name, rule in frames.items() if name in named]
    css = re.sub(r'\s+', ' ', '\n'.join(kept))
    css = re.sub(r'\s*([{};,>])\s*', r'\1', css)
    return css, svg


def render(repo, scratch, environment):
    """Render every source with Archify's finalize in scratch (no screen) and extract its diagram: {name: record}."""
    home = archify_home()
    version = archify_version(home)
    if version != ARCHIFY_VERSION:
        raise RuntimeError(f'Archify {version} at {home} is not the pinned {ARCHIFY_VERSION}: install that version or '
                           'name its folder in ARCHIFY')
    out = {}
    for name, (kind, source) in SOURCES.items():
        folder = Path(scratch) / 'arch' / name
        folder.mkdir(parents=True)
        page = folder / f'{name}.html'
        done = subprocess.run(['node', str(home / 'bin/archify.mjs'), 'finalize', kind, str(repo / source), str(page),
                               '--repo-root', str(repo), '--quality', 'showcase', '--json'], cwd=folder,
                              env=environment, capture_output=True, text=True, timeout=600, stdin=subprocess.DEVNULL)
        said = done.stdout[done.stdout.find('{'):] if '{' in done.stdout else '{}'
        receipt = json.loads(said)
        if done.returncode or receipt.get('status') != 'pass':
            raise RuntimeError(f'Archify finalize of {source} did not pass: {(done.stdout + done.stderr)[-1500:]}')
        css, svg = extract(page.read_text(), f'.arch-{name}')
        out[name] = {'source': source, 'source_sha256': digest(repo / source), 'archify': version, 'kind': kind,
                     'gates': receipt.get('gates'), 'css': css, 'svg': svg}
    return out


def stale(repo, assets):
    """Every source whose digest differs from the one its recorded picture was rendered from."""
    found = []
    for name, (_, source) in SOURCES.items():
        record = (assets or {}).get(name)
        if not record:
            found.append(f'{source}: never rendered (run build.py --arch)')
        elif record.get('source_sha256') != digest(repo / source):
            found.append(f'{source}: changed since its picture was rendered (run build.py --arch)')
    return found


def facts(repo):
    """What --check compares for the diagrams: each source's digest and the steps file's."""
    return {name: digest(repo / source) for name, (_, source) in SOURCES.items()} | {'steps': digest(repo / STEPS)}


def node_labels(repo, name):
    """{id: label} of a source's components or participants, for the steps' words."""
    data = json.loads((repo / SOURCES[name][1]).read_text())
    return {item['id']: item['label'] for item in data.get('components', data.get('participants', []))}


def esc(text):
    return html.escape(str(text))
