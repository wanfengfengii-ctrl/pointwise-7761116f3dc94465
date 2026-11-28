import json
from dataclasses import dataclass

from storage import Problem, canonical


@dataclass(frozen=True, slots=True)
class DeskRequest:
    session: str
    operation: str
    kind: str
    params: dict
    command: dict
    result: dict | None

    @classmethod
    def from_row(cls, row):
        return cls(
            row['session'], row['operation'], row['kind'], json.loads(row['params']),
            json.loads(row['command']), None if row['result'] is None else json.loads(row['result']),
        )

    def check_params(self, kind, params):
        if self.kind != kind or self.params != params:
            raise Problem(409, 'operation_mismatch')

    def status(self):
        if self.result is not None:
            return self.result
        return {'status': 'pending', 'session': self.session, 'operation': self.operation, 'kind': self.kind}


class DeskRequestStore:
    schema = '''
        CREATE TABLE IF NOT EXISTS desk_requests (
            session TEXT NOT NULL,
            operation TEXT NOT NULL,
            kind TEXT NOT NULL,
            params TEXT NOT NULL,
            command TEXT NOT NULL,
            result TEXT,
            PRIMARY KEY (session, operation)
        )
    '''

    def __init__(self, db):
        self.db = db

    def bind(self, session, operation, kind, params, command):
        existing = self.get(session, operation)
        if existing is not None:
            existing.check_params(kind, params)
            return existing
        self.db.execute(
            'INSERT INTO desk_requests VALUES (?, ?, ?, ?, ?, NULL)',
            (session, operation, kind, canonical(params), canonical(command)),
        )
        return DeskRequest(session, operation, kind, params, command, None)

    def get(self, session, operation):
        row = self.db.execute(
            'SELECT * FROM desk_requests WHERE session = ? AND operation = ?', (session, operation)
        ).fetchone()
        return None if row is None else DeskRequest.from_row(row)

    def record_result(self, request, outcome):
        self.db.execute(
            '''UPDATE desk_requests SET result = ?
               WHERE session = ? AND operation = ? AND result IS NULL''',
            (canonical(outcome), request.session, request.operation),
        )
        return self.get(request.session, request.operation).result

    def list_pending(self, session):
        rows = self.db.execute(
            'SELECT * FROM desk_requests WHERE session = ? AND result IS NULL ORDER BY operation',
            (session,),
        )
        return [DeskRequest.from_row(row) for row in rows]
