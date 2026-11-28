from dataclasses import dataclass

from release.freeze import FrozenRevision
from release.program import IssuedProgram
from storage import Problem


@dataclass(frozen=True, slots=True)
class ProgramPackage:
    program: IssuedProgram
    revisions: tuple[FrozenRevision, ...]

    def to_dict(self):
        return {
            'manifest': self.program.to_dict(),
            'revisions': [revision.to_dict() for revision in self.revisions],
        }


def build_package(program, frozen_store):
    snapshots = tuple(frozen_store.get(frozen) for _, frozen in program.entries)
    return ProgramPackage(program, snapshots)


def validate_package(session, data):
    if not isinstance(data, dict) or not isinstance(data.get('revisions'), list):
        raise Problem(400, 'invalid_package')
    program = IssuedProgram.from_dict(data.get('manifest'))
    if program.session != session:
        raise Problem(409, 'wrong_session')
    revisions = tuple(FrozenRevision.from_dict(item) for item in data['revisions'])
    if tuple((item.cue, item.frozen) for item in revisions) != program.entries:
        raise Problem(400, 'incomplete_package')
    return ProgramPackage(program, revisions)
