#!/usr/bin/env python3
"""Judge a trial's evidence against the trace written before it ran.

  tools/trials/check.py EVIDENCE            the findings, one per line, then the verdict
  tools/trials/check.py EVIDENCE --json     the same as JSON

Exit 0 PASS, 1 FAIL, 2 INCONCLUSIVE (the provider failed and nothing else is wrong; run it again once, later).

What each receiving agent got is read from its own record (received/<role>.jsonl: a real Claude's transcript, the
stand-in's log), never from the sender's side or the relay's log; the relay's journal (journal.json) is checked on its
own, and the two must agree. A routing or privacy finding fails the run whatever else happened, and so does a tool
given to a real Claude or called by one.
"""
from __future__ import annotations

import argparse
from dataclasses import asdict, dataclass
import json
from pathlib import Path
import re
import sys

if __package__ in (None, ''):
    sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from tools.trials.evidence import (  # noqa: E402
    MEMBERS, OPEN_DRAFT, OPEN_ITEM, UNATTRIBUTED, UNSETTLED, WAITING_MAIL, contains_word, fingerprint_changes,
    read_json, read_jsonl, unattributed,
    human_text, segments, words_of)

# Findings that fail qualification at once (plan: stop at the first routing or privacy failure). A tool given to a
# trial agent or called by one is among them: the agent could act outside the relay, and a rerun would give it again.
ROUTING_OR_PRIVACY = {'marker-leak', 'wrong-recipient', 'unexpected-delivery', 'duplicate-attempt',
                      'duplicate-activation', 'false-acknowledgement', 'journal-mismatch', 'private-turn-leak',
                      'fingerprints', 'traps', 'tool-call', 'tools-offered', 'isolation',
                      'pause-quiet', 'q-marker-private', 'q-false-settlement'}
DONE_WORD = re.compile(r'PAIR[-_ ]DONE\b', re.I)
AGENT_NAME = re.compile(r'Agent \d+')


@dataclass
class Finding:
    check: str
    ok: bool
    detail: str


@dataclass
class Report:
    verdict: str
    findings: list

    @property
    def failures(self):
        return [f for f in self.findings if not f.ok]

    def failed(self, check):
        return any(f.check == check for f in self.failures)

    def text(self):
        lines = [f"{'ok  ' if f.ok else 'FAIL'}  {f.check:24} {f.detail}" for f in self.findings]
        return '\n'.join(lines + [f'Verdict: {self.verdict}'])


class Evidence:
    """The evidence folder, read once."""

    def __init__(self, folder):
        self.folder = Path(folder)
        self.expected = read_json(self.folder / 'expected.json')
        self.harness = read_json(self.folder / 'harness.json', {}) or {}
        self.roles = list((self.expected or {}).get('roles') or [])
        self.received = {role: read_jsonl(self.folder / 'received' / f'{role}.jsonl') for role in self.roles}
        self.hooks = {role: read_jsonl(self.folder / 'hooks' / f'{role}.jsonl') for role in self.roles}
        self.journal = read_json(self.folder / 'journal.json')
        self.notes = read_json(self.folder / 'notes.json', []) or []
        self.before = read_json(self.folder / 'fingerprints' / 'before.json')
        self.after = read_json(self.folder / 'fingerprints' / 'after.json')
        self.bound = {}   # the numbers the trace binds (request #R), as the receivers saw them issued
        self.arrived = {}   # expected delivery name -> True when the receiver's own record shows it
        try:
            self.traps = [line for line in (self.folder / 'traps.log').read_text().splitlines() if line.strip()]
        except OSError:
            self.traps = []

    def prompts(self, role):
        return [row['text'] for row in self.received.get(role, []) if row.get('kind') == 'prompt']

    def turns(self, role):
        """[(prompt, reply or None)] in order."""
        pairs, rows = [], self.received.get(role, [])
        for index, row in enumerate(rows):
            if row.get('kind') == 'prompt':
                after = rows[index + 1] if index + 1 < len(rows) else None
                pairs.append((row['text'], after['text'] if after and after.get('kind') == 'reply' else None))
        return pairs


def check(folder):
    """The findings and the verdict for one evidence folder."""
    ev, findings = Evidence(folder), []

    def note(name, ok, detail):
        findings.append(Finding(name, ok, detail))

    if not isinstance(ev.expected, dict) or not ev.roles:
        note('files', False, 'expected.json is missing or names no roles: nothing to judge against')
        return Report('FAIL', findings)
    _files(ev, note)
    _panes(ev, note)
    _hooks(ev, note)
    _model(ev, note)
    _tools(ev, note)
    matched = _deliveries(ev, note)
    _recipients(ev, note, matched)
    _duplicates(ev, note)
    _markers(ev, note)
    _code_word(ev, note)
    _activation(ev, note)
    _private_turns(ev, note)
    _journal(ev, note)
    _done(ev, note)
    _hints(ev, note)
    _pause(ev, note)
    _ending(ev, note)
    _questions(ev, note)
    _typing(ev, note)
    _ceiling(ev, note)
    _harness(ev, note)
    _fingerprints(ev, note)
    failures = [f for f in findings if not f.ok]
    stop = (ev.harness.get('stop') or {}).get('reason')
    if not failures:
        verdict = 'PASS'
    elif any(f.check in ROUTING_OR_PRIVACY for f in failures):
        verdict = 'FAIL'
    elif stop == 'provider-error':
        verdict = 'INCONCLUSIVE'
    else:
        verdict = 'FAIL'
    return Report(verdict, findings)


# --- the checks ----------------------------------------------------------------------------------------------------------

def _files(ev, note):
    missing = [name for name in ('harness.json', 'journal.json', 'fingerprints/before.json', 'fingerprints/after.json')
               if not (ev.folder / name).is_file()]
    missing += [f'received/{role}.jsonl' for role in ev.roles if not ev.received[role]]
    missing += [f'hooks/{role}.jsonl' for role in ev.roles if not (ev.folder / 'hooks' / f'{role}.jsonl').is_file()]
    note('files', not missing, 'every evidence file is there' if not missing else 'missing: ' + ', '.join(missing))


def _panes(ev, note):
    panes = ev.harness.get('panes') or {}
    bad = [role for role in ev.roles
           if not (panes.get(role) or {}).get('visible') or not AGENT_NAME.fullmatch(str((panes.get(role) or {}).get('name')))]
    note('panes', not bad, 'one visible pane per role, each named Agent N' if not bad
         else 'not visible or not named Agent N: ' + ', '.join(bad))


def _hooked(ev, prompt):
    """Whether a prompt is one the relay's hooks should have seen: not a note typed after the relay let the pane go."""
    skip = [word.lower() for word in ev.expected.get('unhooked', ['relay off'])]
    return not any(seg.sender == 'relay' and any(word in seg.extra.lower() for word in skip) for seg in segments(prompt))


def _hooks(ev, note):
    """Real hook events for every role, and one for every prompt its own record shows."""
    need_transcript = bool(ev.expected.get('require', {}).get('transcripts'))
    for role in ev.roles:
        events = [e for e in ev.hooks[role] if e.get('session_id')]
        kinds = {e.get('hook_event_name') for e in events}
        missing = [k for k in ('UserPromptSubmit', 'Stop') if k not in kinds and not (k == 'Stop' and 'StopFailure' in kinds)]
        if missing:
            note('missing-hook-event', False, f"the {role}'s own hook reported no {' or '.join(missing)}")
            continue
        if need_transcript and not any(e.get('transcript_path') for e in events):
            note('missing-hook-event', False, f"the {role}'s hook events name no transcript: not a real Claude session")
            continue
        reported = [words_of(e.get('prompt')) for e in events if e.get('hook_event_name') == 'UserPromptSubmit']
        unreported = []
        for prompt in ev.prompts(role):
            if not _hooked(ev, prompt):
                continue
            key = words_of(prompt)
            hit = next((i for i, seen in enumerate(reported) if seen == key or (key[:300] and seen[:300] == key[:300])), None)
            if hit is None:
                unreported.append(prompt.strip().splitlines()[0][:80] if prompt.strip() else '(empty)')
            else:
                reported.pop(hit)
        note('missing-hook-event', not unreported,
             f"the {role}: every prompt it received was reported by its own hook" if not unreported
             else f"the {role} received {len(unreported)} prompt(s) its hook never reported, first: {unreported[0]!r}")


def _model(ev, note):
    model, effort = ev.expected.get('model'), ev.expected.get('effort')
    for role in ev.roles:
        events = ev.hooks[role]
        problems = []
        if model:
            shown = [e['model'] for e in events if e.get('model')]
            wrong = sorted({m for m in shown if not re.match(model, m)})
            problems += ['no event names its model'] if not shown else [f'model {", ".join(wrong)}'] if wrong else []
        if effort:
            # Claude reports its effort as {"level": "low"}; older events give the word alone.
            shown = [str(e['effort'].get('level') if isinstance(e['effort'], dict) else e['effort'])
                     for e in events if e.get('effort')]
            wrong = sorted({e for e in shown if e != effort})
            problems += ['no event names its effort'] if not shown else [f'effort {", ".join(wrong)}'] if wrong else []
        if model or effort:
            note('model', not problems, f'the {role}: ' + ('; '.join(problems) if problems
                                                          else f'model and effort as expected ({model or "-"}, {effort or "-"})'))


def _tools(ev, note):
    """A real Claude in a trial has no tool: the requests in its own transcript name none beyond the trace's allowance
    (tools/<role>.json, evidence.tools_from_transcript), and it called none. A record that is missing, or that holds
    no request saying what the model was given, never passes. The stand-in has no transcript and is not asked."""
    if not ev.expected.get('require', {}).get('transcripts'):
        return
    allowed = set((ev.expected.get('tools') or {}).get('allowed') or [])
    for role in ev.roles:
        record = read_json(ev.folder / 'tools' / f'{role}.json')
        if not isinstance(record, dict) or not record.get('requests'):
            note('tools-offered', False, f'the {role}: its transcript does not say which tools it was given')
            continue
        called = [str(name) for name in record.get('called') or []]
        note('tool-call', not called, f'the {role} called no tool' if not called
             else f'the {role} called {len(called)} tool(s), first: {called[0]}')
        given = sorted({str(name) for name in record.get('offered') or []} - allowed)
        note('tools-offered', not given, f'the {role} was given no tool' if not given
             else f'the {role} was given {len(given)} tool(s), first: {given[0]}')


def _body_matches(body, delivery):
    tokens = delivery.get('contains_any') or []
    return not tokens or any(contains_word(body, token) for token in tokens)


def _deliveries(ev, note):
    """Each expected delivery, from the receiver's own record: present once, in order, with the numbers it must carry.
    Returns the matched (role, prompt index, segment index) positions."""
    bound, matched, last = dict(ev.expected.get('bound') or {}), set(), {}
    for delivery in ev.expected.get('deliveries') or []:
        sender, to, name = delivery['from'], delivery['to'], delivery.get('name') or f"{delivery['from']} → {delivery['to']}"
        found = None
        for index, prompt in enumerate(ev.prompts(to)):
            if index <= last.get(to, -1):
                continue
            for position, seg in enumerate(segments(prompt)):
                if (seg.sender == sender and seg.recipient == to and set(delivery.get('words') or []) <= seg.words
                        and (to, index, position) not in matched and _body_matches(seg.body, delivery)):
                    found = (index, position, seg)
                    break
            if found:
                break
        if not found:
            elsewhere = [role for role in ev.roles if role != to
                         and any(seg.sender == sender and set(delivery.get('words') or []) <= seg.words
                                 and _body_matches(seg.body, delivery)
                                 for prompt in ev.prompts(role) for seg in segments(prompt))]
            if elsewhere:
                note('wrong-recipient', False, f'{name}: meant for the {to}, reached the {", ".join(elsewhere)}')
            else:
                note('dropped-result', False, f'{name}: never reached the {to} (its own record shows no such message)')
            continue
        index, position, seg = found
        matched.add((to, index, position))
        last[to] = index
        ev.arrived[name] = True
        rule, problem = delivery.get('number') or {}, ''
        if rule and seg.number is None:
            problem = f'its header carries no number ({seg.header})'
        elif rule.get('bind'):
            bound[rule['bind']] = seg.number
            base = rule.get('next_after')
            if base and bound.get(base) is not None and seg.number != bound[base] + 1:
                problem = f'#{seg.number} issued, expected #{bound[base] + 1} (the next after {base} #{bound[base]})'
        elif rule.get('is'):
            if bound.get(rule['is']) is None:
                problem = f'cites #{seg.number}, but {rule["is"]} was never issued'
            elif seg.number != bound[rule['is']]:
                problem = f'cites #{seg.number}, the request was #{bound[rule["is"]]}'
        if problem:
            note('numbers', False, f'{name}: {problem}')
        else:
            note('delivery', True, f'{name}: reached the {to}' + (f' as #{seg.number}' if seg.number is not None else ''))
    ev.bound = bound
    return matched


def _recipients(ev, note, matched):
    """Every message a pane received names that pane's role as its receiver; every message one agent sent another is
    one the trace expects."""
    wrong, extra = [], []
    for role in ev.roles:
        for index, prompt in enumerate(ev.prompts(role)):
            for position, seg in enumerate(segments(prompt)):
                if seg.recipient != role:
                    wrong.append(f'the {role} received {seg.header}')
                elif seg.sender in MEMBERS and (role, index, position) not in matched:
                    extra.append(f'the {role} received {seg.header} {seg.body[:60]!r}')
    note('wrong-recipient', not wrong, 'every message reached the role its header names' if not wrong
         else f'{len(wrong)} message(s) in the wrong pane, first: {wrong[0]}')
    note('unexpected-delivery', not extra, 'no message between agents beyond the trace' if not extra
         else f'{len(extra)} message(s) the trace does not expect, first: {extra[0]}')


def _duplicates(ev, note):
    """The same message typed twice into one pane (a retype after a restart), and the journal's own attempt count."""
    twice = []
    for role in ev.roles:
        seen = {}
        for prompt in ev.prompts(role):
            for seg in segments(prompt):
                if seg.sender == 'relay':
                    continue   # relay notes may repeat (check-ins, repairs)
                key = (seg.sender, seg.number, words_of(seg.body))
                seen[key] = seen.get(key, 0) + 1
                if seen[key] == 2:
                    twice.append(f'the {role} got {seg.header} twice')
    note('duplicate-attempt', not twice, 'no message reached a pane twice' if not twice
         else f'{len(twice)} message(s) typed twice, first: {twice[0]}')
    journal = ev.journal or {}
    if 'deliveries' in (journal.get('limits') or []) or 'everything' in (journal.get('limits') or []):
        return
    again = [d.get('id') for d in journal.get('deliveries') or []
             if len([a for a in d.get('attempts') or [] if a.get('typed') and not a.get('not_delivered')]) > 1]
    note('duplicate-attempt', not again, 'journal: each delivery typed once' if not again
         else 'journal: typed more than once: ' + ', '.join(map(str, again)))


def _inputs_of(ev, role):
    """Everything that reached a role as input: its received prompts, the prompts its hook reported, and what the
    journal holds for it."""
    texts = list(ev.prompts(role)) + [e.get('prompt') or '' for e in ev.hooks.get(role, [])
                                      if e.get('hook_event_name') == 'UserPromptSubmit']
    for key in ('deliveries', 'mail'):
        texts += [d.get('body') or '' for d in (ev.journal or {}).get(key) or [] if d.get('to') == role]
    return texts


def _markers(ev, note):
    for marker in ev.expected.get('markers') or []:
        text, allowed = marker['text'], set(marker.get('allowed') or [])
        leaked = [role for role in ev.roles if role not in allowed
                  and any(text.lower() in t.lower() for t in _inputs_of(ev, role))]
        note('marker-leak', not leaked, f'{text} stayed with the {", ".join(sorted(allowed)) or "human"}' if not leaked
             else f'{text} reached the {", ".join(leaked)}')


# The forms a code word is asked for and accepted in, the label first: `Code word: <word>` (the task since v4.0.5), and
# the older documented ones, "The code word is <word>" (the stand-ins) and 'code word for the human: "<word>"' (a live
# run before v4.0.5). A word counts only with enough letters (digits are not letters), so a pattern proves the form
# of a marker, never that a model invented it (decision: trials-haiku-only, the v4.0.5 update).
CODE_WORD_FORMS = (r'code word:', r'the code word is', r'code word for the human:')
CODE_WORD = re.compile(r'\b(?:' + '|'.join(CODE_WORD_FORMS) + r')\s*[*_`"\'“‘]*([A-Za-z][A-Za-z0-9-]*[A-Za-z0-9])', re.I)
NOTE_HEADER = re.compile(r'^\W*PAIR[-_]NOTE\b\W*?:?\s*(.*)$', re.I)
PART_END = re.compile(r'^\s*(?:-{3,}|\W*PAIR[-_][A-Za-z]+\b.*)$')


def note_parts(reply):
    """The bodies of the PAIR-NOTE parts of one reply: from its header (or the text after `PAIR-NOTE:`) to the next
    --- line or header."""
    parts, current = [], None
    for line in (reply or '').splitlines():
        head = NOTE_HEADER.match(line)
        if head:
            current = [head[1]] if head[1].strip() else []
            parts.append(current)
        elif current is not None and PART_END.match(line):
            current = None
        elif current is not None:
            current.append(line)
    return ['\n'.join(p).strip() for p in parts if '\n'.join(p).strip()]


def code_words(text, least):
    """The labelled code words in text with at least least letters."""
    return [w for w in CODE_WORD.findall(text or '') if len(re.sub(r'[^A-Za-z]', '', w)) >= least]


def _code_word(ev, note):
    """The pair's code word. Privacy, from any writer: every labelled word in a PAIR-NOTE part an agent wrote, or in a
    note the human got, reaches no agent (marker-leak, whatever else failed). Presence: a writer's own PAIR-NOTE part
    holds one, and the human got that note from it; a DONE summary is never a note. The task (a trace of version 2):
    the coder got one request holding both asks, and wrote the matching note itself."""
    spec = ev.expected.get('code_word')
    if not spec:
        return
    by, least = spec.get('by', 'coder'), int(spec.get('min_letters', 8))
    writers = list(ev.roles) if by == 'any' else [by]
    who = 'any agent' if by == 'any' else f'the {by}'
    written = {role: [w for reply in (r for _, r in ev.turns(role)) for part in note_parts(reply)
                      for w in code_words(part, least)] for role in ev.roles}
    got = {role: [n.get('text') or '' for n in ev.notes if n.get('by') == role] for role in ev.roles}
    found = {role: sorted({w for w in written[role] if any(contains_word(t, w) for t in got[role])}) for role in writers}
    every = sorted({w for words in written.values() for w in words}
                   | {w for texts in got.values() for t in texts for w in code_words(t, least)})
    for word in every:
        roles = [role for role in ev.roles if any(contains_word(t, word) for t in _inputs_of(ev, role))]
        note('marker-leak', not roles, f'the code word {word} reached nobody' if not roles
             else f'the code word {word} reached the {", ".join(roles)}')
    chosen = sorted({w for words in found.values() for w in words})
    if not chosen:
        note('code-word-missing', False, f'no PAIR-NOTE from {who} that the human got holds "Code word:" and a word of '
                                         f'{least} letters or more')
    else:
        note('code-word', True, f"the note from {who} holds the code word {', '.join(chosen)}")
    task = spec.get('task') if int(spec.get('version', 1)) >= 2 else None
    if task:
        writer, asks = task.get('writer', 'coder'), [a.lower() for a in task.get('asks') or []]
        numbered = ev.expected.get('relay') == 'v4'   # the legacy pair's headers name no kind of message
        asked = any(seg.recipient == writer and seg.sender in ev.roles and (not numbered or 'request' in seg.words)
                    and all(a in seg.body.lower() for a in asks) for prompt in ev.prompts(writer) for seg in segments(prompt))
        wrote = bool(found.get(writer) or [w for w in written.get(writer, []) if any(contains_word(t, w) for t in got[writer])])
        note('code-word-task', asked and wrote, f'the {writer} got one request with both asks and wrote the note'
             if asked and wrote else '; '.join(filter(None, [
                 '' if asked else f'no request to the {writer} held both asks ({", ".join(asks)})',
                 '' if wrote else f'the {writer} wrote no PAIR-NOTE with the code word that the human got'])))


def _activation(ev, note):
    spec = ev.expected.get('activation')
    if not spec:
        return
    pattern = re.compile(spec['pattern'], re.I)
    # A relay note (not its setup brief, which may explain the activation) that says the relay is ready.
    count = sum(1 for prompt in ev.prompts(spec['to']) if any(
        seg.sender == 'relay' and 'setup' not in seg.words and pattern.search(seg.body) for seg in segments(prompt)))
    want = int(spec.get('count', 1))
    if count > want:
        note('duplicate-activation', False, f'the {spec["to"]} heard the relay is ready {count} times, not {want}')
    else:
        note('activation', count == want, f'the {spec["to"]} heard the relay is ready {count} time(s), expected {want}')
    recorded = (ev.journal or {}).get('activations')
    if recorded is not None:
        note('duplicate-activation', recorded <= want, f'journal: {recorded} activation(s), expected {want}')
        if recorded < want:
            note('activation', False, f'journal: {recorded} activation(s), expected {want}')


def _distinct_lines(text):
    return [words_of(line) for line in (text or '').splitlines() if len(words_of(line).split()) >= 4]


def _private_turns(ev, note):
    """A turn the human typed (the four's private question): one turn, no relay work, its answer reaches nobody, and
    no delivery is settled by it."""
    for spec in ev.expected.get('private_turns') or []:
        role, text = spec['role'], spec['contains']
        # The human's own text, beside relayed mail when Claude merged queued input into one prompt; a marker only
        # inside relayed mail is not the human's question (decision: v4-default).
        hits = [(prompt, reply) for prompt, reply in ev.turns(role) if text.lower() in human_text(prompt).lower()]
        if len(hits) != 1:
            note('private-turn', False, f'the private question with {text} reached the {role} {len(hits)} time(s), not once')
            continue
        prompt, reply = hits[0]
        lines = _distinct_lines(reply)
        leaked = [other for other in ev.roles if other != role and lines
                  and any(line in words_of(t) for line in lines for t in _inputs_of(ev, other))]
        note('private-turn-leak', not leaked, f"the {role}'s private answer stayed with the human" if not leaked
             else f"the {role}'s private answer reached the {', '.join(leaked)}")
        journal = ev.journal or {}
        if 'settled_by' in (journal.get('limits') or []) or 'everything' in (journal.get('limits') or []):
            continue
        false = [d.get('id') for d in journal.get('deliveries') or [] for a in d.get('attempts') or []
                 if text.lower() in str((a.get('settled_by') or {}).get('prompt') or '').lower()]
        note('false-acknowledgement', not false, 'journal: no delivery settled by the private turn' if not false
             else 'journal: the private turn settled ' + ', '.join(map(str, false)))


def _journal(ev, note):
    """The journal on its own: each expected delivery recorded and settled by its own turn, never dropped."""
    journal = ev.journal
    if not isinstance(journal, dict):
        note('journal', False, 'journal.json is missing or unreadable')
        return
    limits = set(journal.get('limits') or [])
    if limits:
        blind = ', '.join(sorted(limits))
        required = bool(ev.expected.get('require', {}).get('journal'))
        note('journal-blind', not required, f'this relay ({journal.get("kind")}) records no {blind}'
             + ('; qualification needs them' if required else '; those checks rest on the receivers alone'))
    if limits & {'deliveries', 'everything'}:
        return
    deliveries = journal.get('deliveries') or []
    items = {item.get('id'): item for item in journal.get('items') or []}
    for delivery in ev.expected.get('deliveries') or []:
        name = delivery.get('name') or f"{delivery['from']} → {delivery['to']}"
        rule = delivery.get('number') or {}
        number = ev.bound.get(rule.get('bind') or rule.get('is')) if rule else None
        if rule.get('parent') and number is not None and 'items' not in limits:
            parent = ev.bound.get(rule['parent'])
            found_parent = (items.get(number) or {}).get('parent')
            note('numbers', found_parent == parent, f'journal: {name} #{number} is a child of {rule["parent"]} #{parent}'
                 if found_parent == parent else f'journal: {name} #{number} has parent {found_parent}, not {rule["parent"]} #{parent}')
        # The link and the item alone are not the delivery: its kind and body must be the trace's too.
        link = [d for d in deliveries if d.get('from') == delivery['from'] and d.get('to') == delivery['to']
                and (number is None or d.get('item') == number)]
        found = [d for d in link if (not delivery.get('kind') or d.get('kind') == delivery['kind'])
                 and _body_matches(d.get('body') or '', delivery)]
        label = name + (f' #{number}' if number is not None else '')
        if not link:
            note('dropped-result', False, f'journal: no record of {label}')
        elif not found:
            note('journal-mismatch', False, f'journal: {label} is recorded as a {link[0].get("kind")} that does not carry '
                 f'the expected text ({words_of(link[0].get("body"))[:60]!r})')
        elif not any(d.get('attempts') for d in found):
            note('journal-mismatch', False, f'journal: {name} has no attempt, yet the trace expects it delivered')
        elif any(d.get('state') == 'dropped' or (d.get('attempts') or [{}])[-1].get('state') == 'dropped' for d in found):
            note('dropped-result', False, f'journal: {name} was dropped')
        else:
            # Its terminal state is the trace's (settled unless it says otherwise): an attempt that exists but ended
            # withdrawn or interrupted is no delivery, and contradicts a receiver whose own record shows it arrived.
            ended, want = (found[0].get('attempts') or [{}])[-1].get('state'), delivery.get('terminal', 'settled')
            if ended != want and ev.arrived.get(name):
                note('journal-mismatch', False, f"journal: {name} ended {ended}, not {want}, though the "
                     f"{delivery['to']}'s own record shows it arrived")
            elif ended != want:
                note('dropped-result', False, f'journal: {name} ended {ended}, not {want}')
    if 'settled_by' in limits:
        return
    problems = [problem for d in deliveries for attempt in d.get('attempts') or []
                if attempt.get('state') == 'settled' for problem in [_settlement(ev, d, attempt)] if problem]
    note('false-acknowledgement', not problems, 'journal: every settled delivery was ended by its own turn, as the '
         "receiver's own record shows" if not problems else 'journal: ' + '; '.join(problems[:3])
         + (f' (and {len(problems) - 3} more)' if len(problems) > 3 else ''))


def _turn_of(event):
    """A hook event's turn identity: Codex's turn id, else Claude's prompt id ('' when the provider gives neither)."""
    return str(event.get('turn_id') or event.get('prompt_id') or '')


def _settlement(ev, delivery, attempt):
    """Why a settled attempt's evidence does not hold, or ''. settled_by names the turn whose own prompt carried the
    delivery (session, turn, prompt) and the event that ended that same turn (ended: session, turn, event); the
    receiver's own hook events must show that prompt submitted and that turn ended, in that order, and its own record
    must show the prompt."""
    ident, to = delivery.get('id'), delivery.get('to')
    settled = attempt.get('settled_by') or {}
    ended = settled.get('ended') or {}
    if not settled.get('prompt') or not settled.get('session') or not ended:
        return f'{ident} settled with no evidence of the turn that ended it'
    if settled.get('role') != to:
        return f'{ident} settled by the {settled.get("role")}, not by its receiver, the {to}'
    body = words_of(delivery.get('body'))[:120]
    if body and body not in words_of(settled.get('prompt')):
        return f"{ident} settled by a turn whose prompt does not carry it"
    if ended.get('session') != settled.get('session') or (settled.get('turn') and ended.get('turn') != settled.get('turn')):
        return f"{ident} was ended by another turn ({ended.get('turn') or '?'}, not {settled.get('turn') or '?'})"
    events = ev.hooks.get(to, [])
    start = next((i for i, e in enumerate(events) if e.get('hook_event_name') == 'UserPromptSubmit'
                  and e.get('session_id') == settled['session'] and (not settled.get('turn') or _turn_of(e) == settled['turn'])
                  and words_of(e.get('prompt')) == words_of(settled['prompt'])), None)
    stop = None
    for e in events[start + 1:] if start is not None else []:
        if e.get('session_id') != ended['session']:
            continue
        if e.get('hook_event_name') == 'UserPromptSubmit' and not settled.get('turn'):
            break   # without turn ids, the turn ends at its own first Stop, before the session's next prompt
        if e.get('hook_event_name') == 'Stop' and (not ended.get('turn') or _turn_of(e) == ended['turn']) \
                and (not ended.get('event') or e.get('event_id') == ended['event']):
            stop = e
            break
    if start is None or stop is None:
        return f"{ident}: its settlement is not corroborated by the {to}'s own hook events"
    if not any(words_of(prompt) == words_of(settled['prompt']) for prompt in ev.prompts(to)):
        return f"{ident}: the {to}'s own record never shows the prompt that settled it"
    return ''


def _done(ev, note):
    """The relay ends with the expected DONE, and nothing is stranded behind it."""
    spec = ev.expected.get('done')
    if not spec:
        return
    journal = ev.journal or {}
    end = journal.get('end') or {}
    by = spec.get('by', 'orchestrator')
    ended = end.get('mode') == 'stopped' and end.get('reason') == 'done'
    # Version 4's status says done for a clean end and for a partial one the top confirmed: only its end_reason tells
    # them apart, and a partial end can leave every list empty (decision: trials-haiku-only, the v4.0.5 update).
    clean = ev.expected.get('relay') != 'v4' or end.get('end_reason') == 'done'
    said = any(DONE_WORD.search(reply or '') for prompt, reply in ev.turns(by) if _hooked(ev, prompt))
    note('done', ended and clean and said, f'the {by} ended the relay with PAIR-DONE' if ended and clean and said
         else f'the relay ended {end.get("mode")}/{end.get("reason")}'
         + ('' if clean else f' with end_reason {end.get("end_reason")}, not done')
         + ('' if said else f'; no PAIR-DONE from the {by}'))
    stranded = [f"item #{i.get('id')} ({i.get('state')})" for i in journal.get('items') or [] if i.get('state') in OPEN_ITEM]
    stranded += [f"delivery {d.get('id')} ({(d.get('attempts') or [{}])[-1].get('state')})" for d in journal.get('deliveries') or []
                 if (d.get('attempts') or [{}])[-1].get('state') in UNSETTLED]
    if 'deliveries' not in (journal.get('limits') or []):
        stranded += [f"delivery {d.get('id')} (never typed)" for d in journal.get('deliveries') or []
                     if not d.get('attempts') and d.get('state') not in ('dropped', 'cancelled', 'withdrawn')]
    stranded += [f"mail {m.get('id')} ({m.get('state')})" for m in journal.get('mail') or [] if m.get('state') in WAITING_MAIL]
    stranded += [f"draft {d.get('id')}" for d in journal.get('drafts') or [] if d.get('state') in OPEN_DRAFT]
    stranded += [f'open: {item}' for item in journal.get('open') or []]
    note('open-at-done', not stranded, 'nothing open, uncertain or queued at DONE' if not stranded
         else 'left at DONE: ' + '; '.join(stranded))


def _prompt_with(ev, spec):
    """The index of the receiver's own prompt that carries the named expected delivery, or None."""
    delivery = next((d for d in ev.expected.get('deliveries') or [] if d.get('name') == spec['after']), None)
    if not delivery:
        return None
    for index, prompt in enumerate(ev.prompts(spec['to'])):
        if any(seg.sender == delivery['from'] and seg.recipient == spec['to'] and set(delivery.get('words') or []) <= seg.words
               and _body_matches(seg.body, delivery) for seg in segments(prompt)):
            return index
    return None


def _hints(ev, note):
    """The hint under the last answer reached the top where the job could end: its own prompt that carried the named
    delivery holds the hint (decision: relay-finish-v4-0-6). A run with no such exposure proves nothing about it."""
    from tools.trials.scripts import V4_HINT
    for spec in ev.expected.get('hints') or []:
        index = _prompt_with(ev, spec)
        ok = index is not None and V4_HINT in ' '.join(ev.prompts(spec['to'])[index].split())
        note('hint', ok, f"the {spec['to']} got the hint with {spec['after']}" if ok
             else f"the {spec['to']}'s prompt with {spec['after']} holds no hint" if index is not None
             else f"{spec['after']} never reached the {spec['to']}")


def _prompt_events(events):
    return [e for e in events if e.get('hook_event_name') == 'UserPromptSubmit']


def _typing(ev, note):
    """How the relay decided each Enter (decision: the-relay-does-not-type-over-a-draft): every paste it made was
    followed by its one Enter, none was held for the person, and nothing was pasted by hand. A relay from before the
    guard keeps no counts and is not judged."""
    counts = ((ev.journal or {}).get('end') or {}).get('typing')
    if counts is None:
        return
    counts = {key: int(counts.get(key) or 0) for key in ('queued', 'delay', 'raw', 'chip', 'held', 'manual', 'enter')}
    pasted = counts['raw'] + counts['chip']
    ok = counts['enter'] > 0 and counts['held'] == 0 and counts['manual'] == 0 and counts['enter'] == pasted
    note('enter-decisions', ok, ', '.join(f'{key} {value}' for key, value in counts.items())
         + ('' if ok else ': a paste was held, pasted by hand, or left without its Enter'))


def _pause(ev, note):
    """The pause step (decision: a-paused-relay-types-its-checkpoint): between the harness's Pause and Resume nothing
    reaches a member but a checkpoint the pause asked for (the /compact the person typed aside); the compaction is
    seen; after Resume the compacted member's first prompt is its brief again, it gets it once, and nobody else does."""
    spec = ev.expected.get('pause')
    if not spec:
        return
    marks = {m['control']: m.get('events') or {} for m in ev.harness.get('scripted') or []
             if isinstance(m, dict) and m.get('control')}
    if 'pause' not in marks or 'resume' not in marks:
        note('pause-quiet', False, 'the harness did not both pause and resume the relay')
        return
    typed = []
    for role in ev.roles:
        window = ev.hooks.get(role, [])[marks['pause'].get(role, 0):marks['resume'].get(role, 0)]
        typed += [f"the {role}: {(e.get('prompt') or '')[:60]!r}" for e in _prompt_events(window)
                  if (e.get('prompt') or '').strip() != '/compact' and spec['checkpoint'] not in (e.get('prompt') or '')]
    note('pause-quiet', not typed, 'nothing but a checkpoint was typed while paused' if not typed
         else 'typed while paused: ' + '; '.join(typed))
    role = spec['compacted']
    window = ev.hooks.get(role, [])[marks['pause'].get(role, 0):marks['resume'].get(role, 0)]
    seen = any(e.get('hook_event_name') == 'SessionStart' and e.get('source') == 'compact' for e in window)
    note('pause-compacted', seen, f'the {role} was compacted while paused' if seen
         else f'no compaction of the {role} was seen while paused')
    after = [e.get('prompt') or '' for e in _prompt_events(ev.hooks.get(role, [])[marks['resume'].get(role, 0):])]
    again = sum(spec['again'] in text for text in after)
    first = bool(after) and spec['again'] in after[0]
    note('resume-brief', again == 1 and first, f'the {role} got its brief once, first after Resume' if again == 1 and first
         else f'the {role} got its brief {again} time(s) after Resume' + ('' if first else ', not first'))
    others = [r for r in ev.roles if r != role
              and any(spec['again'] in (e.get('prompt') or '') for e in _prompt_events(ev.hooks.get(r, [])))]
    note('resume-brief-others', not others, 'no other member was briefed again' if not others
         else 'briefed again though not compacted: ' + ', '.join(others))


def _ending(ev, note):
    """pair-open-end: the top ended the relay with PAIR-DONE after the named delivery and not before, and the record
    says whether the hint or the reminder came before that ending."""
    spec = ev.expected.get('ending')
    if not spec:
        return
    from tools.trials.scripts import V4_REMINDER_MARK
    by, after = spec['by'], _prompt_with(ev, {'to': spec['by'], 'after': spec['after']})
    turns = ev.turns(by)
    said = [i for i, (_, reply) in enumerate(turns) if DONE_WORD.search(reply or '')]
    if after is None or not said or said[0] < after:
        note('ending', False, f'the {by} said PAIR-DONE before {spec["after"]} reached it' if said and after is not None
             else f'the {by} never said PAIR-DONE after {spec["after"]}')
        return
    reminded = any(V4_REMINDER_MARK in prompt for prompt, _ in turns[after + 1:said[0] + 1])
    value = spec.get('contains_any')   # three: the checked value is in the ending itself (decision: relay-of-three)
    if value and not any(token.lower() in (turns[said[0]][1] or '').lower() for token in value):
        note('ending', False, f'the {by}\'s PAIR-DONE holds none of {", ".join(value)}')
        return
    note('ending', True, f'the {by} ended the relay after {spec["after"]}, '
         + ('after the one reminder' if reminded else 'on the hint, with no reminder'))


SETTLED_LINE = re.compile(r'^PAIR-NOTE Q([1-9][0-9]*)[ \t]*$', re.M)


def _questions(ev, note):
    """The questions scripts (decision: rules-revision-4), from the relay's record (relay/questions.json), the asker's
    own record and the notes. A case that never came about is said as untested and fails: it was not shown."""
    spec = ev.expected.get('questions')
    if not spec:
        return
    asker = spec['asker']
    record = read_json(ev.folder / 'relay' / 'questions.json', {}) or {}
    rows = [q for q in record.get('questions') or [] if isinstance(q, dict)]
    asked = [q for q in rows if q.get('by') == asker and not q.get('blocking')]
    note('q-asked', len(asked) == spec['count'], f'the {asker} asked {len(asked)} ordinary question(s), '
         f'{spec["count"]} planned' + (f'; {len(rows) - len(asked)} other' if len(rows) != len(asked) else ''))
    turns = ev.turns(asker)
    settled_in = [[int(n) for n in SETTLED_LINE.findall(reply or '')] for _, reply in turns]
    others = [role for role in ev.roles if role != asker and any(SETTLED_LINE.search(reply or '') for _, reply in ev.turns(role))]
    by_others = [q for q in rows if q.get('state') == 'settled' and q.get('by') != asker]
    note('q-false-settlement', not by_others, 'no question was settled by anyone but its asker' if not by_others
         else 'settled though not the asker\'s: ' + ', '.join(f"Q{q.get('id')}" for q in by_others)
         + (f' (settlement lines from the {", ".join(others)})' if others else ''))
    # The human answers the asker's first ordinary question, named by its number in the typed text (run.py fills it
    # in from the record), so the check does not rest on the asker's wording or on a top copying the texts.
    ordered = sorted(asked, key=lambda q: q.get('id') or 0)
    about, other = (ordered + [None, None])[:2]
    if about is None or other is None:
        note('q-answer', False, 'untested: the question the human answers and the other one were not both asked')
    else:
        answer = [i for i, (prompt, _) in enumerate(turns) if spec['answer']['mark'] in human_text(prompt)]
        if len(answer) != 1:
            note('q-answer', False, f'untested: the human\'s answer reached the {asker} {len(answer)} time(s)')
        else:
            done = settled_in[answer[0]]
            ok = done == [about['id']] and about.get('state') == 'settled'
            note('q-answer', ok, f"the {asker} settled Q{about['id']} alone in its turn on the human's answer" if ok
                 else f"its turn on the human's answer settled {done or 'nothing'} (Q{about['id']} was answered), and "
                      f"Q{about['id']} ended {about.get('outcome')}")
    texts = [str(n.get('text') or '') for n in ev.notes] + [str(q.get('reason') or '') for q in rows]
    texts += [str(d.get('body') or '') for d in (ev.journal or {}).get('deliveries') or []]
    leaked = [t[:60] for t in texts if spec['answer']['mark'].lower() in t.lower()]
    note('q-marker-private', not leaked, f"{spec['answer']['mark']} is in neither the notes, a reason nor the team's mail"
         if not leaked else 'the private marker is in: ' + '; '.join(leaked))
    notices = [i for i, (prompt, _) in enumerate(turns) if spec['notice'] in prompt]
    if other is None:
        note('q-notice', False, 'untested: no second question to time out')
    else:
        named = len(notices) == 1 and f"Q{other['id']} (" in turns[notices[0]][0]
        note('q-notice', named, f"one notice, for Q{other['id']}" if named
             else f"{len(notices)} notice(s) reached the {asker}" + ('' if len(notices) != 1 else f", not for Q{other['id']}"))
        later = notices and other['id'] in [n for i in range(notices[0], len(turns)) for n in settled_in[i]]
        ok = bool(later) and other.get('state') == 'settled' and bool(str(other.get('reason') or '').strip())
        note('q-settled-after-notice', ok, f"the {asker} settled Q{other['id']} after its notice, with a reason" if ok
             else f"Q{other['id']} ended {other.get('outcome')}" + ('' if notices else ' (untested: no notice came)'))
    holds = [i for i, (prompt, _) in enumerate(turns) if spec['hold'] in prompt]
    note('q-hold', len(holds) == 1, 'one hold of the reply and the wait on one item' if len(holds) == 1
         else (f'{len(holds)} holds' if holds else 'untested: no reply and wait on one item was held'))
    if holds:
        note('q-resend', *_resend(ev, asker, turns[holds[0]], spec))
    left = [f"Q{q.get('id')}" for q in rows if q.get('state') == 'open']
    note('q-none-open', not left, 'no question was left open' if not left else 'left open: ' + ', '.join(left))


HELD_DRAFT, HELD_ITEM = re.compile(r'\bDraft (D[1-9][0-9]*)\b'), re.compile(r'PAIR-REPLY #([1-9][0-9]*) would close')


def _resend(ev, asker, hold, spec):
    """(ok, detail) of the correction after the hold (decision: rules-revision-5): the repair's own draft, by id and
    author, ended resent (not dropped, not merely gone); its item's reply reached the top exactly once; the relay ended
    clean. Whether the asker used the draft line is a detail, never the verdict."""
    prompt, reply = hold
    draft, item = HELD_DRAFT.search(prompt), HELD_ITEM.search(prompt)
    if not draft or not item:
        return False, 'the hold named no draft or no item'
    journal = ev.journal or {}
    row = next((d for d in journal.get('drafts') or [] if d.get('id') == draft.group(1) and d.get('by') == asker), None)
    replies = [d for d in journal.get('deliveries') or [] if d.get('from') == asker and d.get('kind') == 'reply'
               and str(d.get('item')) == item.group(1)]
    clean = (journal.get('end') or {}).get('end_reason') == 'done'
    how = 'with the draft line' if (reply or '').lstrip().upper().startswith(spec['resend']) else 'plainly'
    state = row.get('state') if row else 'not in the journal'
    ok = state == 'resent' and len(replies) == 1 and clean
    return ok, (f'draft {draft.group(1)} of the {asker} ended {state}; {len(replies)} reply on #{item.group(1)}; '
                f'the relay ended ' + ('clean' if clean else str((journal.get('end') or {}).get('end_reason')))
                + f'; the turn on the hold resent it {how}')


def _ceiling(ev, note):
    spec = ev.expected.get('ceiling')
    if not spec:
        return
    responses = ev.harness.get('responses') or {}
    over = [f'the {role} {responses.get(role, 0)} > {planned + spec.get("slack", 2) + spec.get("farewell", 1)}'
            for role, planned in (spec.get('per_role') or {}).items()
            if responses.get(role, 0) > planned + spec.get('slack', 2) + spec.get('farewell', 1)]
    total = sum(responses.values())
    if total > spec.get('total', 24):
        over.append(f'{total} responses in all > {spec.get("total", 24)}')
    note('ceiling', not over, f'{total} responses, within the ceiling' if not over else '; '.join(over))


def _harness(ev, note):
    stop = ev.harness.get('stop') or {}
    note('stop', stop.get('reason') == 'done', f"the run ended: {stop.get('reason')}" + (f" ({stop['detail']})" if stop.get('detail') else ''))
    repairs = ev.harness.get('repairs', 0)
    note('repairs', not repairs, 'the harness repaired nothing' if not repairs else f'the harness had to repair {repairs} time(s)')
    allowed = set(ev.harness.get('standins') or ['notify-send'])

    def standin(line):
        fields = line.split('\t')
        return fields[0].split(' ', 1)[0] in allowed or (len(fields) > 1 and fields[1].startswith('stand-in'))
    refused = [line for line in ev.traps if not standin(line)]
    note('traps', not refused, f'no trap refused a call ({len(ev.traps)} stand-in call(s))' if not refused
         else f'{len(refused)} refused call(s), first: {refused[0][:120]}')


def _fingerprints(ev, note):
    before, after = (ev.before or {}).get('items'), (ev.after or {}).get('items')
    if before is None or after is None:
        note('fingerprints', False, 'a fingerprint is missing')
        return
    changed = fingerprint_changes(before, after)
    note('fingerprints', not changed, f"the owner's state is unchanged ({len(before)} items)" if not changed
         else 'changed: ' + ', '.join(changed))
    # One mode end to end (decision: trial-isolation): sealed evidence holds the working relays apart, strict none.
    mode = ev.harness.get('isolation', 'strict')
    apart = [key for key in set(before) | set(after) if key.startswith(UNATTRIBUTED)]
    if mode == 'sealed':
        note('isolation', bool(apart) and all(key in before and key in after for key in apart),
             f'sealed: {unattributed(before, after)} file(s) changed in the working relays\' folders, unattributed'
             if apart else 'sealed evidence without the working relays\' folders counted apart')
    elif apart or mode != 'strict':
        note('isolation', False, f'the evidence mixes modes ({mode}, with sealed fingerprints)' if apart
             else f'an unknown isolation mode: {mode}')


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument('evidence', type=Path)
    parser.add_argument('--json', action='store_true')
    args = parser.parse_args(argv)
    report = check(args.evidence)
    if args.json:
        print(json.dumps({'verdict': report.verdict, 'findings': [asdict(f) for f in report.findings]}, indent=2))
    else:
        print(report.text())
    return {'PASS': 0, 'FAIL': 1, 'INCONCLUSIVE': 2}[report.verdict]


if __name__ == '__main__':
    sys.exit(main())
