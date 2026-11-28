import json
from dataclasses import dataclass, replace

from release.freeze import FrozenRevision
from storage import canonical


@dataclass(frozen=True, slots=True)
class CuePlayback:
    revision: FrozenRevision
    position: int = 0
    generation: int = 0
    supplement: dict | None = None

    def cursor(self):
        return {
            'frozen': self.revision.frozen, 'position': self.position,
            'generation': self.generation, 'supplement': self.supplement,
        }

    def advance(self):
        return replace(self, position=self.position + 1)


class PlaybackStore:
    schema = '''
        CREATE TABLE IF NOT EXISTS screen_playback (
            session TEXT NOT NULL,
            installation INTEGER NOT NULL,
            cue TEXT NOT NULL,
            playback TEXT NOT NULL,
            PRIMARY KEY (session, installation, cue)
        )
    '''

    def __init__(self, db):
        self.db = db

    def get(self, installed, cue):
        row = self.db.execute(
            'SELECT playback FROM screen_playback WHERE session = ? AND installation = ? AND cue = ?',
            (installed.package.program.session, installed.installation, cue),
        ).fetchone()
        if row is None:
            return CuePlayback(installed.revision_for(cue))
        data = json.loads(row['playback'])
        return CuePlayback(
            FrozenRevision.from_dict(data['revision']), data['position'],
            data['generation'], data['supplement'],
        )

    def save(self, installed, cue, playback):
        data = {**playback.cursor(), 'revision': playback.revision.to_dict()}
        self.db.execute(
            '''INSERT INTO screen_playback VALUES (?, ?, ?, ?)
               ON CONFLICT(session, installation, cue) DO UPDATE SET playback = excluded.playback''',
            (installed.package.program.session, installed.installation, cue, canonical(data)),
        )


def next_display_candidate(playback):
    fragments = playback.revision.fragments
    if playback.position < len(fragments):
        fragment = fragments[playback.position]
        return {'kind': 'fragment', 'fragment': fragment.fragment, 'text': fragment.text, 'correction': None}
    supplement = playback.supplement
    if playback.position == len(fragments) and supplement is not None:
        return {
            'kind': 'supplement', 'fragment': supplement['operation'],
            'text': supplement['text'], 'correction': supplement['operation'],
        }
    return None


def apply_correction_plan(playback, target, compatible, operation, text):
    generation = playback.generation + 1
    if compatible:
        return CuePlayback(target, playback.position, generation)
    supplement = {'operation': operation, 'text': text}
    return replace(playback, generation=generation, supplement=supplement)
