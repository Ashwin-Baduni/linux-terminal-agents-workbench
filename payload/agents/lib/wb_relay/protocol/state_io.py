"""The relay's state as plain data and back, for the runtime to keep (its journal snapshots).

dump(state) returns only what JSON holds: dicts with string keys, lists, strings, numbers, booleans and None. Sets
become sorted lists, tuples lists, and dicts keyed by numbers or by tuples become lists of [key, value] pairs (records
keyed by their own id become plain lists). load(data) returns a State equal to the one dumped, so dump(load(d)) == d.

The data carries its format and the protocol it follows. load refuses a format it does not know, a protocol this
program does not run and a record it cannot read, with ProtocolError, before it builds anything: an older program
never runs a newer relay's state under other rules. A relay under revision 2 of version 4's rules is saved in format 2,
which a program from before that revision refuses (it reads format 1 only); a relay under revision 1 keeps format 1, and
its data names no revision, as before (decision: relay-finish-v4-0-6). Data an older program wrote loads with every field a newer one
added at its default (a record's missing field, a counter, a top-level field), so a saved relay keeps working after an
upgrade; the other way round is refused. Pure: nothing here reads or writes a file."""
from dataclasses import asdict, fields

from .types import (COUNTERS, KNOWN_PROTOCOLS, KNOWN_RULES, PROTOCOL, Delivery, Draft, Incident, Item, Message,
                    ProtocolError, Question, State, Timer)

FORMAT = 1
FORMATS = {1: 1, 2: 2, 3: 3, 4: 4, 5: 5, 6: 6, 7: 7, 8: 8, 9: 9, 10: 10, 11: 11, 12: 12, 13: 13}   # the format each revision of the rules is saved in
# State fields that hold records keyed by one of their own fields: (field, record class, that field).
RECORDS = (('items', Item, 'number'), ('messages', Message, 'id'), ('deliveries', Delivery, 'id'),
           ('drafts', Draft, 'id'), ('questions', Question, 'id'), ('incidents', Incident, 'item'))
# Record fields that are tuples (a list in the data).
TUPLES = {Delivery: ('messages', 'prefaces', 'holds'), Draft: ('codes',), Message: ('returns',)}
SETS = ('ready', 'remind', 'brief_paused')
# Record fields revisions 4, 5 and 11 added (decisions: rules-revision-4, rules-revision-5, rules-revision-11), left out of the data while they
# hold their default, so a relay under an older revision dumps byte for byte as it did before they existed, and load
# gives them their default.
LATER = {Question: ('limit', 'used', 'since', 'seen', 'closed', 'reason', 'notice_id'), Message: ('question', 'returns'),
         Draft: ('conflict', 'waits_on')}


def _row(record):
    row = _plain(asdict(record))
    defaults = {f.name: f.default for f in fields(record)}
    for name in LATER.get(type(record), ()):
        if row[name] == defaults[name]:
            del row[name]
    return row
PAIRED = ('timers', 'talk')   # dicts keyed by a tuple: (role, item or 'retry'), (sender, receiver)


def _plain(value):
    """value with every tuple a list, recursively; dicts copied."""
    if isinstance(value, (tuple, list)):
        return [_plain(v) for v in value]
    if isinstance(value, dict):
        return {k: _plain(v) for k, v in value.items()}
    return value


def _order(value):
    """A sort key for keys of mixed types (a role and a number, or a word and a number)."""
    return [(type(v).__name__, str(v)) for v in (value if isinstance(value, (tuple, list, frozenset)) else [value])]


def dump(state):
    """The state as JSON-ready data (see the module notes)."""
    data = {'format': FORMATS[state.rules], 'protocol': PROTOCOL}
    records = {name for name, _, _ in RECORDS}
    for field in fields(State):
        value = getattr(state, field.name)
        if (field.name == 'rules' and value == 1) or (field.name in ('finish', 'quiet') and value is None) \
                or (field.name == 'reminded' and value == 0) or (field.name in ('failures', 'resumes', 'returns', 'out') and not value):
            continue   # as data from before they existed: a revision 1 relay dumps as it always did
        if field.name in records:
            data[field.name] = [_row(r) for _, r in sorted(value.items(), key=lambda kv: _order(kv[0]))]
        elif field.name in SETS:
            data[field.name] = sorted(value)
        elif field.name in PAIRED:
            data[field.name] = [[list(k), _plain(asdict(v) if field.name == 'timers' else v)]
                                for k, v in sorted(value.items(), key=lambda kv: _order(kv[0]))]
        elif field.name == 'failures':
            data[field.name] = {role: _plain(value[role]) for role in sorted(value)}
        elif field.name == 'told':
            data[field.name] = [list(t) for t in sorted(value, key=_order)]
        elif field.name == 'loops':
            data[field.name] = sorted((sorted(link) for link in value), key=_order)
        else:
            data[field.name] = _plain(value)
    return data


def _record(cls, row):
    """One record from its data, its tuples restored; ProtocolError for a field the class does not have."""
    names = {f.name for f in fields(cls)}
    if not isinstance(row, dict) or set(row) - names:
        raise ProtocolError(f'relay state: a {cls.__name__.lower()} this program cannot read: {sorted(set(row) - names)}')
    row = dict(row)
    for name in TUPLES.get(cls, ()):
        if row.get(name) is not None:
            row[name] = tuple(row[name])
    return cls(**row)


def load(data):
    """The State dumped as data. ProtocolError for an unknown format or protocol, or a record it cannot read."""
    if not isinstance(data, dict) or data.get('format') not in FORMATS.values():
        raise ProtocolError(f'relay state format {data.get("format") if isinstance(data, dict) else None!r} is not '
                            f'known to this program (it reads formats {sorted(FORMATS.values())}); update the program')
    rules = data.get('rules', 1)
    if rules not in KNOWN_RULES or FORMATS[rules] != data['format']:
        raise ProtocolError(f'relay state: revision {rules!r} of the rules in format {data["format"]} is not one this '
                            'program runs; update the program')
    if data.get('protocol') not in KNOWN_PROTOCOLS:
        raise ProtocolError(f'relay protocol {data.get("protocol")!r} is not known to this program (it knows '
                            f'{KNOWN_PROTOCOLS}); unpair the relay or update the program')
    state = State(data['topology'], dict(data['members']))
    for name, cls, key in RECORDS:
        rows = [_record(cls, row) for row in data.get(name, ())]
        setattr(state, name, {getattr(r, key): r for r in rows})
    for name in SETS:
        setattr(state, name, set(data.get(name, ())))
    state.timers = {tuple(k): _record(Timer, v) for k, v in data.get('timers', ())}
    state.talk = {tuple(k): list(v) for k, v in data.get('talk', ())}
    state.told = {tuple(t) for t in data.get('told', ())}
    state.loops = {frozenset(link) for link in data.get('loops', ())}
    state.notes = [tuple(n) for n in data.get('notes', ())]
    state.repairs = {role: tuple(v) for role, v in data.get('repairs', {}).items()}
    state.prefaces = {role: list(v) for role, v in data.get('prefaces', {}).items()}
    state.counters = {**COUNTERS, **dict(data.get('counters') or {})}  # a counter newer than the data starts at 0
    for name in ('briefs', 'brief_tries'):  # data from before brief_tries existed keeps the default
        if name in data:
            setattr(state, name, dict(data[name]))
    done = {name for name, _, _ in RECORDS} | set(SETS) | set(PAIRED) | {
        'topology', 'members', 'told', 'loops', 'notes', 'repairs', 'prefaces', 'counters', 'briefs', 'brief_tries'}
    for field in fields(State):  # every other field (life, task, end_reason, pause, shutdown, ...): as dumped
        if field.name not in done and field.name in data:
            setattr(state, field.name, _plain(data[field.name]))
    return state
