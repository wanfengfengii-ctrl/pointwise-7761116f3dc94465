import json

from storage import Problem, canonical


class InstallationLedger:
    schema = '''
        CREATE TABLE IF NOT EXISTS confirmed_installations (
            session TEXT PRIMARY KEY,
            receipt TEXT NOT NULL
        )
    '''

    def __init__(self, db):
        self.db = db

    def record_confirmed(self, program, receipt):
        installation = receipt.get('installation')
        if type(installation) is not int or installation < 1:
            raise Problem(502, 'invalid_installation_receipt')
        expected = {**program.to_dict(), 'installation': installation}
        if receipt != expected:
            raise Problem(502, 'invalid_installation_receipt')
        current = self.get_confirmed(program.session)
        if current and current['installation'] >= installation:
            if current['installation'] == installation and current != receipt:
                raise Problem(502, 'inconsistent_installation_receipt')
            return current
        self.db.execute(
            '''INSERT INTO confirmed_installations VALUES (?, ?)
               ON CONFLICT(session) DO UPDATE SET receipt = excluded.receipt''',
            (program.session, canonical(receipt)),
        )
        return receipt

    def get_confirmed(self, session):
        row = self.db.execute(
            'SELECT receipt FROM confirmed_installations WHERE session = ?', (session,)
        ).fetchone()
        return None if row is None else json.loads(row['receipt'])
