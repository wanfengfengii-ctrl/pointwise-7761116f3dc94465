from dataclasses import dataclass

from draft.text import validate_text
from release.freeze import FrozenRevision
from screen.history import ScreenHistory
from screen.install import read_installed_program
from screen.playback import PlaybackStore, apply_correction_plan
from screen.receipts import ScreenReceiptStore
from storage import Problem, identifier


@dataclass(frozen=True, slots=True)
class CorrectionOutcome:
    decision: str
    cue: str
    issue: str
    installation: int
    original_frozen: str
    new_frozen: str
    text: str
    prefix_sequences: tuple[int, ...]
    cursor: dict

    def to_dict(self):
        return {
            'decision': self.decision, 'cue': self.cue, 'issue': self.issue,
            'installation': self.installation, 'original_frozen': self.original_frozen,
            'new_frozen': self.new_frozen, 'text': self.text,
            'prefix_sequences': list(self.prefix_sequences), 'cursor': self.cursor,
        }


def classify_prefix(displayed, revision):
    actual = tuple((row.fragment, row.text) for row in displayed)
    expected = tuple((fragment.fragment, fragment.text) for fragment in revision.fragments[:len(actual)])
    return actual == expected


def record_correction(db, data):
    command = {key: identifier(data.get(key)) for key in ('session', 'cue', 'operation', 'issue')}
    text = validate_text(data.get('text'))
    installation = data.get('installation')
    if type(installation) is not int or installation < 1:
        raise Problem(400, 'invalid_installation')
    revision = FrozenRevision.from_dict(data.get('revision'))
    command.update(installation=installation, text=text, revision=revision.to_dict())
    session, cue, operation = command['session'], command['cue'], command['operation']
    receipts = ScreenReceiptStore(db)
    existing = receipts.get(session, operation)
    if existing is not None:
        return existing.check('correction', command)
    try:
        installed = read_installed_program(db, session)
        if not installed.matches(command['issue'], installation):
            raise Problem(409, 'stale_installation')
        if revision.cue != cue:
            raise Problem(409, 'wrong_revision_cue')
        store = PlaybackStore(db)
        playback = store.get(installed, cue)
        if playback.generation:
            raise Problem(409, 'cue_already_corrected')
        prefix = ScreenHistory(db).read_cue_prefix(session, cue, installation)
        if not prefix:
            raise Problem(409, 'cue_not_started')
    except Problem as error:
        return receipts.record('correction', command, error=error.code)
    compatible = classify_prefix(prefix, revision)
    updated = apply_correction_plan(playback, revision, compatible, operation, text)
    store.save(installed, cue, updated)
    result = CorrectionOutcome(
        'splice' if compatible else 'supplement', cue, command['issue'], installation,
        playback.revision.frozen, revision.frozen, text,
        tuple(row.sequence for row in prefix), updated.cursor(),
    )
    return receipts.record('correction', command, details=result.to_dict())
