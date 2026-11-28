import json
from dataclasses import dataclass

from release.package import ProgramPackage, validate_package
from storage import Problem, canonical


@dataclass(frozen=True, slots=True)
class InstalledProgram:
    installation: int
    package: ProgramPackage

    def receipt(self):
        return {**self.package.program.to_dict(), 'installation': self.installation}

    def revision_for(self, cue):
        for revision in self.package.revisions:
            if revision.cue == cue:
                return revision
        raise Problem(404, 'cue_not_installed')

    def matches(self, issue, installation):
        return self.package.program.issue == issue and self.installation == installation


class ScreenInstallStore:
    schema = '''
        CREATE TABLE IF NOT EXISTS screen_installations (
            session TEXT PRIMARY KEY,
            installation INTEGER NOT NULL,
            package TEXT NOT NULL
        )
    '''

    def __init__(self, db):
        self.db = db

    def get(self, session):
        row = self.db.execute(
            'SELECT installation, package FROM screen_installations WHERE session = ?', (session,)
        ).fetchone()
        if row is None:
            return None
        return InstalledProgram(row['installation'], validate_package(session, json.loads(row['package'])))

    def save(self, session, installed):
        self.db.execute(
            '''INSERT INTO screen_installations VALUES (?, ?, ?)
               ON CONFLICT(session) DO UPDATE SET installation = excluded.installation,
                                                   package = excluded.package''',
            (session, installed.installation, canonical(installed.package.to_dict())),
        )


def install_program(db, session, data):
    package = validate_package(session, data)
    store = ScreenInstallStore(db)
    current = store.get(session)
    if current is not None and current.package.program == package.program:
        return current.receipt()
    installed = InstalledProgram(1 if current is None else current.installation + 1, package)
    store.save(session, installed)
    return installed.receipt()


def read_installed_program(db, session):
    installed = ScreenInstallStore(db).get(session)
    if installed is None:
        raise Problem(404, 'session_not_installed')
    return installed
