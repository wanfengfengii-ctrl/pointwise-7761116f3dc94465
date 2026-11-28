from dataclasses import asdict, dataclass

from screen.history import ScreenHistory
from screen.install import read_installed_program
from screen.playback import PlaybackStore, next_display_candidate
from screen.receipts import ScreenReceiptStore
from storage import Problem, identifier


@dataclass(frozen=True, slots=True)
class DisplayCommand:
    session: str
    operation: str
    cue: str
    issue: str
    installation: int
    frozen: str
    generation: int
    position: int
    kind: str
    fragment: str

    @classmethod
    def parse(cls, data):
        words = ('session', 'operation', 'cue', 'issue', 'frozen', 'kind', 'fragment')
        fields = {key: identifier(data.get(key)) for key in words}
        for key, floor in (('installation', 1), ('generation', 0), ('position', 0)):
            value = data.get(key)
            if type(value) is not int or value < floor:
                raise Problem(400, 'invalid_display_position')
            fields[key] = value
        if fields['kind'] not in {'fragment', 'supplement'}:
            raise Problem(400, 'invalid_display_kind')
        return cls(**fields)


def present_next(db, command):
    raw = asdict(command)
    receipts = ScreenReceiptStore(db)
    existing = receipts.get(command.session, command.operation)
    if existing is not None:
        return existing.check('display', raw)
    try:
        installed = read_installed_program(db, command.session)
        if not installed.matches(command.issue, command.installation):
            raise Problem(409, 'stale_installation')
        playback = PlaybackStore(db).get(installed, command.cue)
        candidate = next_display_candidate(playback)
        if (
            candidate is None
            or command.generation != playback.generation
            or command.position != playback.position
            or command.frozen != playback.revision.frozen
            or command.kind != candidate['kind']
            or command.fragment != candidate['fragment']
        ):
            raise Problem(409, 'stale_display')
    except Problem as error:
        return receipts.record('display', raw, error=error.code)
    record = ScreenHistory(db).append_display(command, candidate)
    advanced = playback.advance()
    PlaybackStore(db).save(installed, command.cue, advanced)
    return receipts.record(
        'display', raw, details={'display': record.to_dict(), 'cursor': advanced.cursor()},
        sequence=record.sequence,
    )
