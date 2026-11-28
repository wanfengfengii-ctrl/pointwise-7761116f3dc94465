import json

from desk.requests import DeskRequestStore
from release.freeze import FrozenRevisionStore
from release.installations import InstallationLedger
from storage import Problem, canonical


class LeadQueue:
    schema = '''
        CREATE TABLE IF NOT EXISTS lead_positions (
            session TEXT NOT NULL,
            installation INTEGER NOT NULL,
            cue TEXT NOT NULL,
            cursor TEXT NOT NULL,
            PRIMARY KEY (session, installation, cue)
        )
    '''

    def __init__(self, db):
        self.db = db

    def location(self, session, cue):
        confirmed = InstallationLedger(self.db).get_confirmed(session)
        if confirmed is None:
            raise Problem(404, 'installation_not_confirmed')
        for entry in confirmed['entries']:
            if entry['cue'] == cue:
                return confirmed, entry['frozen']
        raise Problem(404, 'cue_not_installed')

    def _cursor(self, session, installation, cue):
        row = self.db.execute(
            'SELECT cursor FROM lead_positions WHERE session = ? AND installation = ? AND cue = ?',
            (session, installation, cue),
        ).fetchone()
        return None if row is None else json.loads(row['cursor'])

    def next_fragment(self, session, cue, operation):
        confirmed, initial = self.location(session, cue)
        installation = confirmed['installation']
        for pending in DeskRequestStore(self.db).list_pending(session):
            if pending.kind == 'correction' and pending.command['installation'] == installation:
                if pending.params['cue'] == cue:
                    raise Problem(409, 'correction_pending')
        cursor = self._cursor(session, installation, cue)
        if cursor is None:
            cursor = {'frozen': initial, 'position': 0, 'generation': 0, 'supplement': None}
        frozen = FrozenRevisionStore(self.db).get(cursor['frozen'])
        position = cursor['position']
        kind = 'fragment'
        if position < len(frozen.fragments):
            fragment = frozen.fragments[position].fragment
        elif position == len(frozen.fragments) and cursor['supplement'] is not None:
            fragment = cursor['supplement']['operation']
            kind = 'supplement'
        else:
            raise Problem(409, 'cue_finished')
        return {
            'session': session, 'operation': operation, 'cue': cue,
            'issue': confirmed['issue'], 'installation': installation,
            'frozen': frozen.frozen, 'generation': cursor['generation'],
            'position': position, 'kind': kind, 'fragment': fragment,
        }

    def accept_display(self, outcome):
        display = outcome['display']
        self._accept(display['session'], display['installation'], display['cue'], outcome['cursor'])

    def accept_correction(self, outcome):
        self._accept(outcome['session'], outcome['installation'], outcome['cue'], outcome['cursor'])

    def _accept(self, session, installation, cue, cursor):
        current = self._cursor(session, installation, cue)
        if current is not None:
            incoming = (cursor['generation'], cursor['position'])
            observed = (current['generation'], current['position'])
            if incoming <= observed:
                return
        self.db.execute(
            '''INSERT INTO lead_positions VALUES (?, ?, ?, ?)
               ON CONFLICT(session, installation, cue) DO UPDATE SET cursor = excluded.cursor''',
            (session, installation, cue, canonical(cursor)),
        )
