import json
from dataclasses import asdict, dataclass

from storage import Problem, canonical


@dataclass(frozen=True, slots=True)
class ScreenReceipt:
    kind: str
    command: dict
    outcome: dict

    def to_dict(self):
        return asdict(self)

    def check(self, kind, command):
        if self.kind != kind or self.command != command:
            raise Problem(409, 'operation_mismatch')
        return self


class ScreenReceiptStore:
    schema = '''
        CREATE TABLE IF NOT EXISTS screen_receipts (
            session TEXT NOT NULL,
            operation TEXT NOT NULL,
            receipt TEXT NOT NULL,
            PRIMARY KEY (session, operation)
        )
    '''

    def __init__(self, db):
        self.db = db

    def get(self, session, operation):
        row = self.db.execute(
            'SELECT receipt FROM screen_receipts WHERE session = ? AND operation = ?', (session, operation)
        ).fetchone()
        return None if row is None else ScreenReceipt(**json.loads(row['receipt']))

    def record(self, kind, command, *, details=None, error=None, sequence=None):
        session, operation = command['session'], command['operation']
        outcome = {'session': session, 'operation': operation, 'kind': kind}
        if error is not None:
            outcome.update(status='rejected', error=error)
        else:
            outcome.update(details or {})
            outcome.update(status='applied', first={
                'session': session, 'operation': operation, 'kind': kind, 'sequence': sequence,
            })
        receipt = ScreenReceipt(kind, command, outcome)
        self.db.execute(
            'INSERT INTO screen_receipts VALUES (?, ?, ?)',
            (session, operation, canonical(receipt.to_dict())),
        )
        return receipt
