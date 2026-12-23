"""The record of a version 4 relay's questions (Record, part of Route4), under revision 4 of its rules (decision:
rules-revision-4): questions.json beside the relay's files, and the lines about questions owed to the human's notes.

questions.json holds every question the relay was asked, with its outcome, projected from the committed state
(protocol ledger.record): written atomically and read-only (0444) whenever that projection changes, and again at
the end, so it is right after a restart without being kept anywhere else. The Workspace's Questions row reads it, also
after the relay has stopped, through the strip's read-only link to this folder (decision: rules-revision-4).

The lines owed to notes.md (a settlement's reason, a blocking question never answered when the relay stopped as stuck)
are reconciled by a stable key (and, from revision 7,
every question left when the relay ends): a key the runtime record does not list is written unless notes.md already holds its
line (a crash after the write and before the record), then listed. A crash between the state's commit and the write
therefore neither loses a line nor writes one twice."""
from __future__ import annotations

import json
import os

from .. import system
from ..protocol import ledger, questions
from ..system import Late

option = Late(system, 'option')

RECORD = ledger.RECORD_FILE


class Record:
    closing_relay = False   # set by last_look: the relay is closing, whatever the protocol's state says

    def publish_questions(self):
        """questions.json and the owed notes, from the state as last committed; nothing for revisions 1 to 3."""
        st = self.v4.state
        if not questions.applies(st):
            return
        data = {'relay': self.config.get('id') or self.dir.name, 'rules': st.rules, 'life': 'stopped' if self.closing_relay else st.life,
                'end_reason': st.end_reason, 'questions': ledger.record(st, self.closing_relay)}
        if data != getattr(self, 'record_shown', None):
            self.write_record(data)
            self.record_shown = data
        self.reconcile_notes()

    def last_look(self):
        """The relay process is ending, however it ended. A closed pane, a crashed or departed agent stops the runtime
        without the protocol knowing, so from revision 7 the record and the notes are brought up to date once more, as
        ended (decision: rules-revision-7)."""
        if self.v4.state.rules >= questions.TOLD:
            self.closing_relay = True
            self.publish_questions()

    def record_link(self):
        """At the end, revision 4: the strip pane keeps the folder as @relay_record, beside the live @pair_dir that
        release removes; the menu trusts it only while the folder's config names this pane as its strip."""
        strip = self.config.get('relay_pane') or os.environ.get('TMUX_PANE')
        if strip and questions.applies(self.v4.state):
            option(strip, '@relay_record', str(self.dir))

    def write_record(self, data):
        path, temporary = self.dir / RECORD, self.dir / f'.{RECORD}.{os.getpid()}'
        try:
            temporary.write_text(json.dumps(data, indent=1, ensure_ascii=False) + '\n')
            os.chmod(temporary, 0o444)
            os.replace(temporary, path)
        except OSError:
            temporary.unlink(missing_ok=True)

    def reconcile_notes(self):
        done = set(self.rec.get('question_notes') or ())
        owed = [entry for entry in ledger.owed_notes(self.v4.state, self.closing_relay) if entry[0] not in done]
        if not owed:
            return
        try:
            written = (self.dir / 'notes.md').read_text()
        except OSError:
            written = ''
        for key, role, text in owed:
            if f" · {role.title()}: {text.replace(chr(10), chr(10) + '  ')}\n" not in written:
                self.note(role, [text])
            done.add(key)
        self.rec['question_notes'] = sorted(done)   # saved with the next commit; notes.md guards until then
