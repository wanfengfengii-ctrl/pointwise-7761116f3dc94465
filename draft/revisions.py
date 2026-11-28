import json
from dataclasses import dataclass

from draft.fragments import parse_fragments
from draft.proof import Proof, build_proof
from storage import Problem, canonical, identifier


@dataclass(frozen=True, slots=True)
class Revision:
    cue: str
    revision: str
    proof: Proof

    def to_dict(self):
        return {'cue': self.cue, 'revision': self.revision, 'fragments': self.proof.to_list()}


class RevisionStore:
    schema = '''
        CREATE TABLE IF NOT EXISTS revisions (
            cue TEXT NOT NULL,
            revision TEXT NOT NULL,
            proof TEXT NOT NULL,
            PRIMARY KEY (cue, revision)
        )
    '''

    def __init__(self, db):
        self.db = db

    def save(self, cue, revision, fragments):
        cue, revision = identifier(cue), identifier(revision)
        proof = build_proof(parse_fragments(fragments))
        self.db.execute(
            '''INSERT INTO revisions VALUES (?, ?, ?)
               ON CONFLICT(cue, revision) DO UPDATE SET proof = excluded.proof''',
            (cue, revision, canonical(proof.to_list())),
        )
        return Revision(cue, revision, proof)

    def get(self, cue, revision):
        row = self.db.execute(
            'SELECT proof FROM revisions WHERE cue = ? AND revision = ?', (cue, revision)
        ).fetchone()
        if row is None:
            raise Problem(404, 'revision_not_found')
        proof = Proof(parse_fragments(json.loads(row['proof'])))
        return Revision(cue, revision, proof)
