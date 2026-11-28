import json
from dataclasses import dataclass

from storage import canonical, fingerprint


@dataclass(frozen=True, slots=True)
class CloseoutBundle:
    number: str
    ledger: dict
    first: dict

    def to_dict(self):
        return {'number': self.number, 'ledger': self.ledger, 'first': self.first}


class CloseoutStore:
    schema = '''
        CREATE TABLE IF NOT EXISTS closeouts (
            session TEXT PRIMARY KEY,
            number TEXT NOT NULL UNIQUE,
            bundle TEXT NOT NULL
        )
    '''

    def __init__(self, db):
        self.db = db

    def get_by_session(self, session):
        row = self.db.execute('SELECT bundle FROM closeouts WHERE session = ?', (session,)).fetchone()
        return None if row is None else CloseoutBundle(**json.loads(row['bundle']))

    def get_by_number(self, number):
        row = self.db.execute('SELECT bundle FROM closeouts WHERE number = ?', (number,)).fetchone()
        return None if row is None else CloseoutBundle(**json.loads(row['bundle']))

    def save(self, bundle):
        self.db.execute(
            'INSERT INTO closeouts VALUES (?, ?, ?)',
            (bundle.ledger['session'], bundle.number, canonical(bundle.to_dict())),
        )


def seal_session(db, ledger, operation):
    store = CloseoutStore(db)
    previous = store.get_by_session(ledger.session)
    if previous is not None:
        return previous
    number = 'H-' + fingerprint({'session': ledger.session})
    first = {'session': ledger.session, 'operation': operation, 'number': number}
    bundle = CloseoutBundle(number, ledger.to_dict(), first)
    store.save(bundle)
    return bundle
