import json
from dataclasses import dataclass

from draft.revisions import RevisionStore
from release.freeze import FrozenRevisionStore
from storage import Problem, canonical, fingerprint, identifier


@dataclass(frozen=True, slots=True)
class IssuedProgram:
    session: str
    issue: str
    entries: tuple[tuple[str, str], ...]

    @classmethod
    def create(cls, session, entries):
        entries = tuple(entries)
        if not entries or len({cue for cue, _ in entries}) != len(entries):
            raise Problem(400, 'invalid_program_entries')
        issue = 'P-' + fingerprint({'session': session, 'entries': entries})
        return cls(session, issue, entries)

    @classmethod
    def from_dict(cls, data):
        if not isinstance(data, dict) or not isinstance(data.get('entries'), list):
            raise Problem(400, 'invalid_manifest')
        entries = []
        for entry in data['entries']:
            if not isinstance(entry, dict):
                raise Problem(400, 'invalid_manifest_entry')
            entries.append((identifier(entry.get('cue')), identifier(entry.get('frozen'))))
        program = cls.create(identifier(data.get('session')), entries)
        if program.to_dict() != data:
            raise Problem(400, 'invalid_manifest')
        return program

    def to_dict(self):
        return {
            'session': self.session,
            'issue': self.issue,
            'entries': [{'cue': cue, 'frozen': frozen} for cue, frozen in self.entries],
        }


class ProgramStore:
    schema = '''
        CREATE TABLE IF NOT EXISTS programs (
            issue TEXT PRIMARY KEY,
            manifest TEXT NOT NULL
        )
    '''

    def __init__(self, db):
        self.db = db

    def issue(self, session, entries):
        session = identifier(session)
        if not isinstance(entries, list) or not entries:
            raise Problem(400, 'invalid_program_entries')
        references = []
        for entry in entries:
            if not isinstance(entry, dict):
                raise Problem(400, 'invalid_program_entries')
            references.append((identifier(entry.get('cue')), identifier(entry.get('revision'))))
        if len({cue for cue, _ in references}) != len(references):
            raise Problem(400, 'duplicate_cue')
        drafts = RevisionStore(self.db)
        for cue, revision in references:
            drafts.get(cue, revision)
        frozen = FrozenRevisionStore(self.db)
        program = IssuedProgram.create(
            session, ((cue, frozen.freeze(cue, revision).frozen) for cue, revision in references)
        )
        self.db.execute(
            'INSERT INTO programs VALUES (?, ?) ON CONFLICT(issue) DO NOTHING',
            (program.issue, canonical(program.to_dict())),
        )
        return program

    def get(self, issue):
        row = self.db.execute('SELECT manifest FROM programs WHERE issue = ?', (issue,)).fetchone()
        if row is None:
            raise Problem(404, 'issue_not_found')
        return IssuedProgram.from_dict(json.loads(row['manifest']))
