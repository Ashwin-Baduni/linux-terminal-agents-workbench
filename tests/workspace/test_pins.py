#!/usr/bin/env python3
"""Seven closed workspaces in all and pins (decision: workspaces-kept-and-pinned): the counting rule, what an unpin
would forget, and two processes changing pins and records at once. Saved records are written straight into a throwaway
state folder, the open workspaces are stand-ins and tmux is a private socket with no server: nothing real is read.

Run: tests/run.py workspace (or run this file directly)."""
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import textwrap
import time
import unittest
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import support  # noqa: E402
sys.path.insert(0, str(Path(__file__).resolve().parent))
import workspace_loader  # noqa: E402

STAGE = support.home()   # the staged home, never the real one
WORKSPACE_PY = Path(os.environ.get('WORKSPACE_PY', STAGE / '.local/share/workspace/workspace.py'))

# A second process (a picker, or a monitor with its cache warm), driven over stdin one command a line.
HELPER = textwrap.dedent('''
    import json, sys
    sys.path.insert(0, sys.argv[1])
    import workspace_loader
    w = workspace_loader.load('helper', sys.argv[2])
    storage = sys.modules['wb_workspace.storage']
    open_sessions, windows = [], {}
    w.sessions = lambda: list(open_sessions)
    w.capture = lambda s: windows.get(s['@workspace_key'], [{'name': 'one', 'panes': []}])
    w.system_stopping = lambda: False
    w.number_workspaces = lambda live, now: None
    for line in sys.stdin:
        command = json.loads(line)
        if command[0] == 'open':
            open_sessions[:] = [{'session_id': '$%d' % n, 'session_name': 'x', 'session_path': folder,
                                 'session_attached': '0', 'session_created': '1', '@workspace_label': 'Workspace 1',
                                 '@workspace_key': key} for n, (key, folder) in enumerate(command[1])]
            out = 'ok'
        elif command[0] == 'windows':
            windows[command[1]] = command[2]
            out = 'ok'
        elif command[0] == 'save':
            w.save_records()
            out = 'ok'
        elif command[0] == 'pin':
            out = storage.change_pin(command[1], command[2])[0]
        print(json.dumps(out), flush=True)
''')


class Pins(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix='workspace-pins-'))
        self.addCleanup(shutil.rmtree, self.tmp, True)
        self.home = self.tmp / 'home'
        workspace_loader.link_library(self.home, STAGE)
        # The staged palette and dialog files, so the words are painted as on a real machine; no dialog is shown.
        (self.home / '.local/share/workspace').symlink_to(STAGE / '.local/share/workspace', target_is_directory=True)
        self.env = {key: value for key, value in os.environ.items() if key not in ('TMUX', 'TMUX_PANE')}
        self.env.update(HOME=str(self.home), WORKSPACE_TMUX_SOCKET=str(self.tmp / 'no-server'),
                        WORKSPACE_STATE_DIR=str(self.tmp / 'state'))
        patch = mock.patch.dict(os.environ, self.env, clear=True)
        patch.start()
        self.addCleanup(patch.stop)
        self.w = workspace_loader.load('workspace_pins', WORKSPACE_PY)
        self.storage = sys.modules['wb_workspace.storage']
        self.restore = sys.modules['wb_workspace.restore']
        self.open = []
        self.w.sessions = lambda: list(self.open)
        self.w.system_stopping = lambda: False
        self.w.number_workspaces = lambda live, now: None
        self.w.capture = lambda s: [{'name': 'one', 'panes': []}]
        self.folders = self.tmp / 'projects'

    # helpers
    def record(self, key, age, folder=None, closed=True, now=None):
        """A saved workspace closed age seconds ago (open: closed None, seen just now), its folder made unless given."""
        path = Path(folder) if folder else self.folders / key
        if not folder:
            path.mkdir(parents=True, exist_ok=True)
        now = now or time.time()
        data = {'key': key, 'folder': str(path), 'label': 'Workspace 1', 'windows': [{'name': 'one', 'panes': []}],
                'opened': now - age - 60, 'closed': now - age if closed else None, 'last_seen': now - age}
        self.w.atomic_json(self.w.saved_folder() / (key + '.json'), data)
        return key

    def closed(self, count, prefix='c', start=100):
        """count closed records, the first the newest, ages start, start + 10 ..."""
        return [self.record(f'{prefix}{n:02d}', start + 10 * n) for n in range(count)]

    def pin(self, *keys):
        self.storage.write_pins(set(keys) | (self.storage.read_pins()[0] or set()))

    def saved_keys(self):
        return {p.stem for p in self.w.saved_folder().glob('*.json')}

    def open_session(self, key, folder):
        self.open.append({'session_id': f'${len(self.open)}', 'session_name': 'x', 'session_path': str(folder),
                          'session_attached': '0', 'session_created': '1', '@workspace_label': 'Workspace 1',
                          '@workspace_key': key})

    def listed(self):
        rows, selections, pin = self.restore.workspace_list()
        return [row[0] for row in rows], pin

    # --- step 1: the counting rule -----------------------------------------------------------------------------------
    def test_the_counting_rule_table(self):
        """Closed records kept, by the one rule, for deletion and the list alike."""
        cases = []

        def case(name, build, expect_kept, expect_pinned):
            shutil.rmtree(self.tmp / 'state', ignore_errors=True)
            shutil.rmtree(self.folders, ignore_errors=True)
            self.open.clear()
            self.w._written.clear()
            build()
            self.w.save_records()
            kept = {key for key in self.saved_keys()
                    if (self.w.read_record(self.w.saved_folder() / (key + '.json')) or {}).get('closed')}
            pins = self.storage.read_pins()[0] or set()
            ids, _ = self.listed()
            shown = {i.split(':', 1)[1] for i in ids if i.startswith('saved:')}
            cases.append((name, len(kept), len(kept & pins), shown == kept))
            self.assertEqual((len(kept), len(kept & pins)), (expect_kept, expect_pinned), name)
            self.assertEqual(shown, kept, f'{name}: the list and the deletion count different records')
            return kept

        case('0 pins, 9 closed', lambda: self.closed(9), 7, 0)

        def two_old_pins():
            keys = self.closed(12)
            self.pin(keys[-1], keys[-2])
        kept = case('2 closed pins (the oldest two), 12 closed', two_old_pins, 7, 2)
        self.assertEqual(kept, {'c11', 'c10', 'c00', 'c01', 'c02', 'c03', 'c04'})

        def five_pins():
            keys = self.closed(12)
            self.pin(*keys[-5:])
        kept = case('5 closed pins, 12 closed', five_pins, 8, 5)
        self.assertEqual(kept - {f'c{n:02d}' for n in range(7, 12)}, {'c00', 'c01', 'c02'})

        def open_pinned():
            self.closed(9)
            self.record('live', 0, closed=False)
            self.open_session('live', self.folders / 'live')
            self.pin('live')
        case('1 open pinned, 9 closed', open_pinned, 7, 0)

        def pinned_open_closes():
            self.closed(7)
            self.record('live', 0, closed=False)
            self.pin('live')
        kept = case('a pinned open workspace closes beside 7 unpinned closed', pinned_open_closes, 7, 1)
        self.assertNotIn('c06', kept)     # the oldest unpinned is the one that goes
        self.assertIn('live', kept)
        for name, total, pinned, same in cases:
            print(f'PASS: {name}: {total} kept ({pinned} pinned, {total - pinned} others); list = deletion: {same}',
                  flush=True)

    def test_unreadable_pins_forget_nothing_and_keep_their_bytes(self):
        self.closed(12)
        broken = b'["c00", {broken'
        self.storage.pins_path().parent.mkdir(parents=True, exist_ok=True)
        self.storage.pins_path().write_bytes(broken)
        self.w.save_records()
        self.assertEqual(len(self.saved_keys()), 12)
        self.assertEqual(self.storage.pins_path().read_bytes(), broken)
        ids, pin = self.listed()
        self.assertEqual(len(ids), 12)                               # every accessible saved row
        self.assertEqual((pin['eligible'], pin['pinned']), (set(), set()))    # the button is switched off
        self.assertEqual(pin['problem'], 'the file of pinned workspaces is damaged')
        self.assertEqual(self.storage.change_pin('c00', True), ('unknown', []))
        self.assertEqual(self.storage.pins_path().read_bytes(), broken)
        for wrong in (b'{"c00": true}', b'["c00", 5]', b'["../x"]'):
            self.storage.pins_path().write_bytes(wrong)
            self.assertIsNone(self.storage.read_pins()[0], wrong)
        self.storage.pins_path().write_bytes(b'["c00"]')
        self.storage.pins_path().chmod(0)
        self.addCleanup(self.storage.pins_path().chmod, 0o600)
        if not os.access(self.storage.pins_path(), os.R_OK):
            self.assertEqual(self.storage.read_pins(), (None, 'the file of pinned workspaces cannot be read'))
            self.w.save_records()
            self.assertEqual(len(self.saved_keys()), 12)
        self.storage.pins_path().chmod(0o600)
        self.w.save_records()                                          # readable again: the rule applies
        self.assertEqual(len(self.saved_keys()), 7)
        self.assertIn('c00', self.saved_keys())
        print('PASS: unreadable or damaged pins forget nothing, keep their bytes and switch the button off; '
              'readable again, the rule applies', flush=True)

    def test_an_offline_folder_counts_and_is_hidden_after(self):
        keys = self.closed(8)
        away = self.folders / keys[2]
        shutil.rmtree(away)                                           # its drive is unplugged
        self.w.save_records()
        self.assertEqual(self.saved_keys(), set(keys[:7]))           # counted: the 8th is the one forgotten
        ids, _ = self.listed()
        self.assertEqual(ids, ['saved:' + key for key in keys[:7] if key != keys[2]])
        away.mkdir()
        ids, _ = self.listed()
        self.assertIn('saved:' + keys[2], ids)
        print('PASS: an offline folder still counts, and the list hides it only after ranking', flush=True)

    def test_equal_closing_times_answer_the_same_twice(self):
        now = time.time()
        for key in ('b', 'd', 'a', 'e', 'c', 'g', 'f', 'h', 'i'):
            self.record(key, 100, now=now)
        records = self.w.saved_workspaces()
        first = [r['key'] for r in self.storage.kept_closed(records, set(), set())]
        second = [r['key'] for r in self.storage.kept_closed(list(reversed(records)), set(), set())]
        self.assertEqual(first, second)
        self.assertEqual(first, list('abcdefg'))
        print('PASS: equal closing times are ranked by key, the same twice', flush=True)

    def test_the_rule_is_a_capacity_not_a_promise(self):
        keys = self.closed(9)
        self.w.save_records()                                          # c07 and c08 forgotten
        self.pin(keys[0])
        self.storage.change_pin(keys[0], False)
        self.assertFalse({keys[7], keys[8]} & self.saved_keys())       # nothing comes back
        print('PASS: a record once forgotten does not come back when a pin changes', flush=True)

    # --- step 2: what an unpin would forget --------------------------------------------------------------------------
    def stage_five_pins(self, newer_others=False):
        """Five closed pins (ages 100..140) and three unpinned (older, ages 200..220, or newer, 10..30)."""
        pins = [self.record(f'p{n}', 100 + 10 * n) for n in range(5)]
        others = [self.record(f'o{n}', (10 if newer_others else 200) + 10 * n) for n in range(3)]
        self.pin(*pins)
        self.w.save_records()
        self.assertEqual(self.saved_keys(), set(pins + others))
        return pins, others

    def test_unpinning_the_newest_pin_names_the_oldest_unpinned(self):
        pins, others = self.stage_five_pins()
        outcome, victims = self.storage.change_pin(pins[0], False)
        self.assertEqual((outcome, [r['key'] for r in victims]), ('ask', [others[-1]]))
        self.assertIn(pins[0], self.storage.read_pins()[0])          # nothing changed before the answer
        self.assertEqual(self.saved_keys(), set(pins + others))
        print('PASS: five pins to four, newest pin: the oldest unpinned would go and is named', flush=True)

    def test_unpinning_the_oldest_pin_names_itself_alone(self):
        pins, others = self.stage_five_pins(newer_others=True)
        outcome, victims = self.storage.change_pin(pins[-1], False)
        self.assertEqual((outcome, [r['key'] for r in victims]), ('ask', [pins[-1]]))
        question = self.restore.unpin_question(victims)
        self.assertEqual(self.w.PALETTE.plain(question) if self.w.PALETTE else question,
                         'This will forget the saved layout of the workspace for '
                         f'{self.w.home_path(str(self.folders / "p4"))}, last used 2 minutes ago.')
        self.assertNotIn('files', question)
        print('PASS: the oldest pin goes itself and is named alone, by its whole folder and its last use', flush=True)

    def test_four_pins_to_three_forgets_nothing_and_asks_nothing(self):
        pins = [self.record(f'p{n}', 100 + 10 * n) for n in range(4)]
        others = [self.record(f'o{n}', 200 + 10 * n) for n in range(3)]
        self.pin(*pins)
        self.w.save_records()
        with mock.patch.object(self.restore, 'ask', side_effect=AssertionError('asked')):
            self.restore.change_from_list('unpin', 'saved:' + pins[0], *self.listed_selections())
        self.assertNotIn(pins[0], self.storage.read_pins()[0])
        self.assertEqual(self.saved_keys(), set(pins + others))
        print('PASS: four pins to three: nothing goes and nothing is asked', flush=True)

    def listed_selections(self):
        _, selections, pin = self.restore.workspace_list()
        return selections, pin

    def test_an_offline_workspace_can_be_the_one_that_goes(self):
        pins, others = self.stage_five_pins()
        shutil.rmtree(self.folders / others[-1])
        outcome, victims = self.storage.change_pin(pins[0], False)
        self.assertEqual((outcome, [r['key'] for r in victims]), ('ask', [others[-1]]))
        self.assertIn(self.w.home_path(str(self.folders / others[-1])), self.restore.unpin_question(victims))
        print('PASS: an offline workspace can be the one that goes, and is named', flush=True)

    def test_yes_unpins_and_forgets_at_once_and_no_keeps_the_pin(self):
        pins, others = self.stage_five_pins()
        selections, pin = self.listed_selections()
        with mock.patch.object(self.restore, 'ask', return_value=False) as asked:
            self.assertEqual(self.restore.change_from_list('unpin', 'saved:' + pins[0], selections, pin), pins[0])
        self.assertEqual(asked.call_count, 1)
        self.assertEqual(asked.call_args.kwargs, {'yes': 'Unpin', 'no': 'Keep pinned', 'destructive': True,
                                                  'heading': f'Unpin {pins[0]}?'})
        self.assertIn(pins[0], self.storage.read_pins()[0])
        self.assertIn(others[-1], self.saved_keys())
        with mock.patch.object(self.restore, 'ask', return_value=True):
            self.restore.change_from_list('unpin', 'saved:' + pins[0], selections, pin)
        self.assertNotIn(pins[0], self.storage.read_pins()[0])
        self.assertNotIn(others[-1], self.saved_keys())               # the one named, in the same locked snapshot
        print('PASS: No keeps the pin; Yes unpins and forgets the one named', flush=True)

    def test_a_different_one_while_the_question_is_open_is_asked_again(self):
        pins, others = self.stage_five_pins()
        selections, pin = self.listed_selections()
        questions = []

        def answer(text, **_named):
            questions.append(text)
            if len(questions) == 1:                                    # meanwhile a newer workspace closes
                self.record('n0', 5)
            return True
        with mock.patch.object(self.restore, 'ask', side_effect=answer):
            self.restore.change_from_list('unpin', 'saved:' + pins[0], selections, pin)
        self.assertEqual(len(questions), 2)
        self.assertIn(self.w.home_path(str(self.folders / others[-1])), questions[0])
        self.assertIn(self.w.home_path(str(self.folders / others[-2])), questions[1])
        self.assertNotIn(pins[0], self.storage.read_pins()[0])
        self.assertNotIn(others[-2], self.saved_keys())               # the one agreed the second time
        self.w.save_records()
        self.assertEqual(self.saved_keys(), set(pins + others[:1] + ['n0']))
        print('PASS: when what would go changes while the question is open, it is asked again', flush=True)

    def test_a_stale_or_vanished_row_changes_nothing(self):
        pins, others = self.stage_five_pins()
        selections, pin = self.listed_selections()
        with mock.patch.object(self.restore, 'ask', side_effect=AssertionError('asked')):
            self.assertEqual(self.restore.change_from_list('pin', 'saved:' + pins[0], selections, pin), pins[0])
            self.assertIsNone(self.restore.change_from_list('unpin', 'saved:gone', selections, pin))
        self.assertEqual(self.storage.read_pins()[0], set(pins))
        (self.w.saved_folder() / (others[0] + '.json')).unlink()       # forgotten by another process meanwhile
        self.assertEqual(self.storage.change_pin(others[0], True), ('gone', []))
        self.assertEqual(self.storage.read_pins()[0], set(pins))
        self.w.capture = lambda s: []                                  # nothing captured yet, so nothing saved
        self.open_session('new', self.folders / 'o0')                  # an open one with no record yet
        _, selections, pin = self.restore.workspace_list()
        row = next(i for i, s in selections.items() if s['key'] == 'new')
        self.assertNotIn(row, pin['eligible'])
        print('PASS: a verb the list did not show, a vanished row or one still being saved changes nothing', flush=True)

    # --- step 3: two processes at once -------------------------------------------------------------------------------
    def helper(self):
        script = self.tmp / 'helper.py'
        script.write_text(HELPER)
        proc = subprocess.Popen([sys.executable, str(script), str(Path(__file__).resolve().parent), str(WORKSPACE_PY)],
                                env=dict(self.env), stdin=subprocess.PIPE, stdout=subprocess.PIPE, text=True)
        self.addCleanup(proc.stdout.close)
        self.addCleanup(proc.wait, 10)
        self.addCleanup(proc.stdin.close)

        def say(*command, answer=True):
            proc.stdin.write(json.dumps(command) + '\n')
            proc.stdin.flush()
            return json.loads(proc.stdout.readline()) if answer else None
        say.answer = lambda: json.loads(proc.stdout.readline())
        return say

    def test_a_pin_survives_a_warm_monitor_and_later_closures(self):
        target = self.record('target', 300)
        live_folder = self.folders / 'live'
        live_folder.mkdir(parents=True)
        self.closed(5)
        monitor = self.helper()
        monitor('open', [['live', str(live_folder)]])
        self.assertEqual(monitor('save'), 'ok')                        # its cache is warm with the open record
        self.assertIn(target, self.saved_keys())                       # still among the seven
        picker = self.helper()
        self.assertEqual(picker('pin', target, True), 'done')          # from a second process
        monitor('windows', 'live', [{'name': 'two', 'panes': []}])      # a changed capture: the open record is rewritten
        monitor('save')
        record = self.w.read_record(self.w.saved_folder() / 'live.json')
        self.assertEqual(record['windows'][0]['name'], 'two')
        for n in range(8):                                             # later closures that would age it out
            self.record(f'later{n}', 50 - n)
        monitor('save')
        self.assertIn(target, self.saved_keys())
        self.assertEqual(json.loads(self.storage.pins_path().read_text()), [target])
        self.open_session('live', live_folder)
        ids, pin = self.listed()
        self.assertIn('saved:' + target, ids)
        self.assertEqual(pin['pinned'], {'saved:' + target})
        self.assertEqual(len([i for i in ids if i.startswith('saved:')]), 7)
        print('PASS: a pin made by another process survives a warm monitor, a rewritten open record and later '
              'closures; both files and the next list agree', flush=True)

    def test_two_pickers_at_once(self):
        keys = self.closed(3)
        first, second = self.helper(), self.helper()
        first('open', [])                                              # both loaded and waiting
        second('open', [])
        first('pin', keys[0], True, answer=False)                      # sent together: the lock orders them
        second('pin', keys[1], True, answer=False)
        self.assertEqual([first.answer(), second.answer()], ['done', 'done'])
        self.assertEqual(json.loads(self.storage.pins_path().read_text()), sorted(keys[:2]))
        first('pin', keys[2], True, answer=False)
        second('pin', keys[2], True, answer=False)
        results = [first.answer(), second.answer()]
        self.assertEqual(sorted(results), ['done', 'same'])
        self.assertEqual(json.loads(self.storage.pins_path().read_text()), sorted(keys))
        print('PASS: two pickers on different keys keep both; on the same key one pins and the other finds it done',
              flush=True)


    # --- the picker, the question and zenity's second step (decisions 4, 6 and 9) --------------------------------------
    def test_the_picker_changes_a_pin_and_comes_back_on_the_same_workspace(self):
        keys = self.closed(3)
        shown = []

        def choose(title, rows, columns, extra, **kwargs):
            shown.append(kwargs)
            return ['pin:saved:' + keys[1], None][len(shown) - 1]
        with mock.patch.object(self.restore, 'choose', side_effect=choose):
            self.assertIsNone(self.restore.picker())
        self.assertEqual(self.storage.read_pins()[0], {keys[1]})
        self.assertEqual(shown[0]['list_max'], 468)
        self.assertEqual((shown[0]['pin']['select'], shown[1]['pin']['select']), (None, 'saved:' + keys[1]))
        self.assertEqual(shown[1]['pin']['pinned'], {'saved:' + keys[1]})
        print('PASS: Pin from the list pins by key, and the list comes back with that workspace chosen', flush=True)

    def test_zenity_has_a_second_step_with_back_and_cancel(self):
        keys = self.closed(3)
        self.pin(keys[0])
        calls = []
        answers = iter([self.restore.PIN_OR_UNPIN, 'Back', self.restore.PIN_OR_UNPIN, 'saved:' + keys[0], self.restore.PIN_OR_UNPIN, ''])

        def run(args, **kwargs):
            calls.append(args)
            return subprocess.CompletedProcess(args, 0 if args[1] == '--list' else 1, next(answers) + '\n', '')
        dialogs = sys.modules['wb_workspace.dialogs']
        with mock.patch.object(dialogs, 'own_dialog', return_value=None), mock.patch.object(dialogs, 'run', side_effect=run):
            self.assertIsNone(self.restore.picker())
        first = calls[0]
        self.assertIn('--extra-button=' + self.restore.PIN_OR_UNPIN, first)
        self.assertIn('Pinned · ' + keys[0], first)                   # the word, never a star or an emoji
        second = calls[1]
        self.assertEqual([a for a in second if a.startswith(('--title=', '--ok-label=', '--extra-button='))],
                         ['--title=' + self.restore.PIN_OR_UNPIN, '--ok-label=' + self.restore.PIN_OR_UNPIN, '--extra-button=Back'])
        self.assertIn('Choose a workspace here to pin or unpin it.', ' '.join(second))
        self.assertEqual(self.storage.read_pins()[0], set())          # chosen in the second step: unpinned
        self.assertEqual(len(calls), 6)                               # Cancel in the second step ends the picker
        print('PASS: zenity: a fixed Pin or unpin button, a second list with Back and Cancel, Pinned in words', flush=True)

    def test_zenity_grows_with_the_list_like_the_own_dialog(self):
        """Seven closed and the open ones are more than zenity's 470 px window held; a list_max lets it grow to 14 rows."""
        dialogs = sys.modules['wb_workspace.dialogs']
        heights = []

        def run(args, **kwargs):
            heights.append(next(int(a.split('=')[1]) for a in args if a.startswith('--height=')))
            return subprocess.CompletedProcess(args, 1, '', '')
        rows = [(f'saved:k{n}', f'w{n}', 'today', '~') for n in range(16)]
        with mock.patch.object(dialogs, 'own_dialog', return_value=None), mock.patch.object(dialogs, 'run', side_effect=run):
            for count, list_max in ((9, 468), (14, 468), (16, 468), (9, None), (3, None)):
                dialogs.choose('Workspaces', rows[:count], text='words', list_max=list_max)
        self.assertEqual(heights, [502, 667, 673, 470, 284])
        print('PASS: zenity\'s window grows with a list_max to 14 rows, and other lists keep their 470 px', flush=True)

    def test_an_answer_of_the_own_dialog_never_opens_zenity(self):
        dialogs = sys.modules['wb_workspace.dialogs']
        if not dialogs.PALETTE:
            self.skipTest('no palette in this home: the own dialog is never tried')
        pin = {'pinned': set(), 'eligible': {'a'}, 'select': None}
        with mock.patch.object(dialogs, 'run', side_effect=AssertionError('zenity')):
            for answer in ((1, ''), (1, 'New'), (1, 'pin:a')):
                with mock.patch.object(dialogs, 'own_dialog', return_value=answer):
                    self.assertEqual(dialogs.choose('W', [('a', 'A')], extra=('--extra-button=New',), pin=pin),
                                     answer[1] or None)
        print('PASS: Cancel, New and Pin from the own dialog are finished answers; zenity is not opened', flush=True)

    def test_the_question_counts_only_an_explicit_yes(self):
        dialogs = sys.modules['wb_workspace.dialogs']
        cases = [((0, ''), None, True), ((1, ''), None, False), (None, 0, True), (None, 1, False), (None, 5, False)]
        for own, zenity_code, expected in cases:
            with mock.patch.object(dialogs, 'own_dialog', return_value=own), \
                    mock.patch.object(dialogs, 'run', return_value=subprocess.CompletedProcess([], zenity_code, '', '')):
                if dialogs.PALETTE or own is None:
                    self.assertIs(dialogs.ask('Unpin x?'), expected, (own, zenity_code))
        print('PASS: Yes is exit code 0 with nothing printed; No, Esc, X and a failure keep the pin', flush=True)


if __name__ == '__main__':
    unittest.main()
