import json
from dataclasses import dataclass

from draft.fragments import parse_fragments
from draft.proof import build_proof
from draft.revisions import Revision, RevisionStore
from storage import Problem, canonical, fingerprint, identifier


@dataclass(frozen=True, slots=True)
class FrozenRevision:
    frozen: str
    source: Revision

    @classmethod
    def from_source(cls, source):
        return cls('R-' + fingerprint(source.to_dict()), source)

    @classmethod
    def from_dict(cls, data):
        if not isinstance(data, dict):
            raise Problem(400, 'invalid_frozen_revision')
        proof = build_proof(parse_fragments(data.get('fragments')))
        source = Revision(identifier(data.get('cue')), identifier(data.get('revision')), proof)
        frozen = cls.from_source(source)
        if frozen.to_dict() != data:
            raise Problem(400, 'invalid_frozen_revision')
        return frozen

    @property
    def cue(self):
        return self.source.cue

    @property
    def fragments(self):
        return self.source.proof.fragments

    def to_dict(self):
        return {'frozen': self.frozen, **self.source.to_dict()}


class FrozenRevisionStore:
    schema = '''
        CREATE TABLE IF NOT EXISTS frozen_revisions (
            frozen TEXT PRIMARY KEY,
            snapshot TEXT NOT NULL
        )
    '''

    def __init__(self, db):
        self.db = db

    def freeze(self, cue, revision):
        frozen = FrozenRevision.from_source(RevisionStore(self.db).get(cue, revision))
        self.db.execute(
            'INSERT INTO frozen_revisions VALUES (?, ?) ON CONFLICT(frozen) DO NOTHING',
            (frozen.frozen, canonical(frozen.to_dict())),
        )
        return frozen

    def get(self, frozen):
        row = self.db.execute(
            'SELECT snapshot FROM frozen_revisions WHERE frozen = ?', (frozen,)
        ).fetchone()
        if row is None:
            raise Problem(404, 'frozen_revision_not_found')
        return FrozenRevision.from_dict(json.loads(row['snapshot']))
