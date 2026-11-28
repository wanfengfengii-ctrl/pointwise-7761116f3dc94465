import json
from dataclasses import asdict, dataclass

from storage import canonical


@dataclass(frozen=True, slots=True)
class DisplayRecord:
    session: str
    sequence: int
    issue: str
    installation: int
    cue: str
    kind: str
    fragment: str
    text: str
    frozen: str
    operation: str
    correction: str | None

    def to_dict(self):
        return asdict(self)


class ScreenHistory:
    schema = '''
        CREATE TABLE IF NOT EXISTS screen_displays (
            session TEXT NOT NULL,
            sequence INTEGER NOT NULL,
            installation INTEGER NOT NULL,
            cue TEXT NOT NULL,
            kind TEXT NOT NULL,
            operation TEXT NOT NULL,
            record TEXT NOT NULL,
            PRIMARY KEY (session, sequence),
            UNIQUE (session, operation)
        )
    '''

    def __init__(self, db):
        self.db = db

    @staticmethod
    def _decode(row):
        return None if row is None else DisplayRecord(**json.loads(row['record']))

    def append_display(self, command, candidate):
        sequence = self.db.execute(
            'SELECT COALESCE(MAX(sequence), 0) + 1 FROM screen_displays WHERE session = ?',
            (command.session,),
        ).fetchone()[0]
        record = DisplayRecord(
            command.session, sequence, command.issue, command.installation, command.cue,
            candidate['kind'], candidate['fragment'], candidate['text'], command.frozen,
            command.operation, candidate['correction'],
        )
        self.db.execute(
            'INSERT INTO screen_displays VALUES (?, ?, ?, ?, ?, ?, ?)',
            (record.session, sequence, record.installation, record.cue, record.kind,
             record.operation, canonical(record.to_dict())),
        )
        return record

    def read_current(self, session):
        return self._decode(self.db.execute(
            'SELECT record FROM screen_displays WHERE session = ? ORDER BY sequence DESC LIMIT 1',
            (session,),
        ).fetchone())

    def read_by_sequence(self, session, sequence):
        return self._decode(self.db.execute(
            'SELECT record FROM screen_displays WHERE session = ? AND sequence = ?', (session, sequence)
        ).fetchone())

    def read_by_operation(self, session, operation):
        return self._decode(self.db.execute(
            'SELECT record FROM screen_displays WHERE session = ? AND operation = ?', (session, operation)
        ).fetchone())

    def read_cue_prefix(self, session, cue, installation):
        rows = self.db.execute(
            '''SELECT record FROM screen_displays
               WHERE session = ? AND cue = ? AND installation = ? AND kind = 'fragment'
               ORDER BY sequence''',
            (session, cue, installation),
        )
        return tuple(self._decode(row) for row in rows)

    def read_session(self, session):
        rows = self.db.execute(
            'SELECT record FROM screen_displays WHERE session = ? ORDER BY sequence', (session,)
        )
        return tuple(self._decode(row) for row in rows)
