import argparse
import json
from pathlib import Path
from tempfile import TemporaryDirectory
from urllib.parse import urlsplit

from closeout.reconcile import reconcile_session
from closeout.retrieve import read_closeout
from closeout.seal import CloseoutStore, seal_session
from desk.corrections import accept_correction_outcome, submit_correction
from desk.dispatch import dispatch_next
from desk.lookup import read_status
from desk.queue import LeadQueue
from desk.requests import DeskRequestStore
from draft.revisions import RevisionStore
from local_http import JSONHandler, LocalServer, Unavailable, request_json, running
from release.freeze import FrozenRevisionStore
from release.installations import InstallationLedger
from release.package import build_package
from release.program import ProgramStore
from storage import Problem, canonical, identifier, initialize, transaction


SAMPLES = Path(__file__).resolve().parents[1] / 'samples'
SAMPLE_SCHEMA = '''
    CREATE TABLE IF NOT EXISTS initialized_samples (
        session TEXT PRIMARY KEY,
        issue TEXT NOT NULL
    )
'''


def sample_data(name):
    with (SAMPLES / name).open(encoding='utf-8') as source:
        return json.load(source)


class DeskService:
    def __init__(self, db, screen_url):
        self.db = db
        self.screen_url = screen_url

    def transaction(self, *, write=False):
        return transaction(self.db, write=write)

    def screen(self, path, *, data=None, query=None):
        return request_json(self.screen_url, path, data=data, query=query)

    @staticmethod
    def ensure_open(db, session):
        if CloseoutStore(db).get_by_session(session) is not None:
            raise Problem(409, 'session_sealed')

    @staticmethod
    def accept_result(db, request, outcome):
        if request.kind == 'correction':
            accept_correction_outcome(db, request, outcome)
        else:
            display = outcome['display']
            keys = ('session', 'operation', 'issue', 'installation', 'cue', 'frozen', 'kind', 'fragment')
            if any(display[key] != request.command[key] for key in keys):
                raise Problem(502, 'invalid_display_receipt')
            LeadQueue(db).accept_display(outcome)

    @staticmethod
    def package(db, program):
        return build_package(program, FrozenRevisionStore(db)).to_dict()

    def seed(self):
        show = sample_data('show.json')
        session = show['session']
        with self.transaction(write=True) as db:
            programs = ProgramStore(db)
            existing = db.execute(
                'SELECT issue FROM initialized_samples WHERE session = ?', (session,)
            ).fetchone()
            if existing is not None:
                return self.package(db, programs.get(existing['issue']))
            self.ensure_open(db, session)
            store = RevisionStore(db)
            for draft in show['drafts'] + sample_data('corrections.json')['drafts']:
                try:
                    store.get(draft['cue'], draft['revision'])
                except Problem as error:
                    if error.code != 'revision_not_found':
                        raise
                    store.save(draft['cue'], draft['revision'], draft['fragments'])
            program = programs.issue(session, show['entries'])
            db.execute('INSERT INTO initialized_samples VALUES (?, ?)', (session, program.issue))
            return self.package(db, program)

    def load(self, session, issue):
        with self.transaction(write=True) as db:
            self.ensure_open(db, session)
            program = ProgramStore(db).get(issue)
            if program.session != session:
                raise Problem(409, 'wrong_session')
            receipt = self.screen('/load', data={'session': session, 'package': self.package(db, program)})
            return InstallationLedger(db).record_confirmed(program, receipt)

    def seal(self, session, operation):
        with self.transaction(write=True) as db:
            requests = DeskRequestStore(db)
            if requests.get(session, operation) is not None:
                raise Problem(409, 'operation_mismatch')
            existing = CloseoutStore(db).get_by_session(session)
            if existing is not None:
                return existing.to_dict()
            pending = requests.list_pending(session)
            if pending:
                raise Problem(409, 'results_pending')
            confirmed = InstallationLedger(db).get_confirmed(session)
            if confirmed is None:
                raise Problem(404, 'installation_not_confirmed')
            snapshot = self.screen('/session', query={'session': session})

            def read_result(number):
                request = requests.get(session, number)
                return None if request is None else request.result

            ledger = reconcile_session(session, confirmed, snapshot, pending, FrozenRevisionStore(db), read_result)
            return seal_session(db, ledger, operation).to_dict()


class DeskHTTPHandler(JSONHandler):
    def route(self, method, path, data):
        desk = self.server.app
        try:
            result = self.post(desk, path, data) if method == 'POST' else self.read(desk, path, data)
        except Unavailable as error:
            raise Problem(503, 'screen_unavailable') from error
        if result.get('status') == 'pending':
            return 202, result
        if method == 'POST' and result.get('status') == 'rejected':
            return 409, result
        return 200, result

    def post(self, desk, path, data):
        if path == '/sample':
            return desk.seed()
        if path == '/draft':
            with desk.transaction(write=True) as db:
                saved = RevisionStore(db).save(data.get('cue'), data.get('revision'), data.get('fragments'))
                return saved.to_dict()
        session = identifier(data.get('session'))
        if path == '/release':
            with desk.transaction(write=True) as db:
                program = ProgramStore(db).issue(session, data.get('entries'))
                return desk.package(db, program)
        if path == '/load':
            return desk.load(session, identifier(data.get('issue')))
        if path in {'/next', '/correction', '/seal'}:
            operation = identifier(data.get('operation'))
            if path == '/seal':
                return desk.seal(session, operation)
            cue = identifier(data.get('cue'))
            if path == '/next':
                return dispatch_next(desk, session, cue, operation)
            return submit_correction(
                desk, session, cue, operation, identifier(data.get('frozen')), data.get('text'),
            )
        raise Problem(404, 'route_not_found')

    def read(self, desk, path, data):
        if path == '/status':
            return read_status(desk, identifier(data.get('session')), identifier(data.get('operation')))
        with desk.transaction() as db:
            if path == '/proof':
                return RevisionStore(db).get(
                    identifier(data.get('cue')), identifier(data.get('revision')),
                ).to_dict()
            if path == '/release':
                program = ProgramStore(db).get(identifier(data.get('issue')))
                return desk.package(db, program)
            if path == '/installed':
                receipt = InstallationLedger(db).get_confirmed(identifier(data.get('session')))
                if receipt is None:
                    raise Problem(404, 'installation_not_confirmed')
                return receipt
            if path == '/closeout':
                return read_closeout(db, identifier(data.get('number')))
        raise Problem(404, 'route_not_found')


def serve_desk(db, screen_url, port=0):
    target = urlsplit(screen_url)
    if (
        target.scheme != 'http' or target.hostname != '127.0.0.1' or target.port is None
        or target.username is not None or target.path not in ('', '/') or target.query or target.fragment
    ):
        raise ValueError('screen URL must identify a local HTTP service on 127.0.0.1')
    initialize(
        db, RevisionStore.schema, FrozenRevisionStore.schema, ProgramStore.schema,
        InstallationLedger.schema, DeskRequestStore.schema, LeadQueue.schema, CloseoutStore.schema,
        SAMPLE_SCHEMA,
    )
    return LocalServer(port, DeskHTTPHandler, DeskService(db, screen_url.rstrip('/')))


def demo():
    from screen.service import serve_screen

    with TemporaryDirectory(prefix='qinghe-demo-') as directory:
        root = Path(directory)
        with running(serve_screen(root / 'screen.sqlite')) as screen:
            with running(serve_desk(root / 'desk.sqlite', screen.url)) as desk:
                package = request_json(desk.url, '/sample', data={})
                session = package['manifest']['session']

                def post(path, **data):
                    return request_json(desk.url, path, data={'session': session, **data})

                confirmed = post('/load', issue=package['manifest']['issue'])
                edited = post('/release', entries=[{'cue': 'C', 'revision': 'R1'}])
                updated = edited['manifest']['entries'][0]['frozen']
                post('/next', cue='C', operation='n1')
                correction = post('/correction', cue='C', operation='e1', frozen=updated,
                                  text=sample_data('corrections.json')['notice'])
                for operation, cue in [('n2', 'C'), ('n3', 'C'), ('k1', 'K'), ('k2', 'K')]:
                    post('/next', cue=cue, operation=operation)
                projection = request_json(screen.url, '/session', query={'session': session})
                sealed = post('/seal', operation='handover')
                actual = [row['text'] for row in projection['displays']]
                downstream = [row['origin']['revision'] for row in sealed['ledger']['entries']]
                expected = ['请', '右转', '到蓝厅', '灯光', '放映']
                origins = ['R0', 'R1', 'R1', 'R0', 'R0']
                if correction['decision'] != 'splice' or actual != expected or downstream != origins:
                    raise RuntimeError('demo projection or closeout ledger differs from the show script')
                evidence = {
                    'case_id': 'V8.mixed_revision_origin',
                    'input': {'session': session, 'issue': confirmed['issue'], 'replacement': updated},
                    'expected': expected, 'actual': actual,
                    'downstream_expected': origins, 'downstream_actual': downstream,
                    'code_paths': ['screen/correction.py', 'screen/present.py', 'closeout/provenance.py'],
                    'oracle': '按样例逐片手算实显文字，再核对首片及各尾片实际稿号',
                }
                print('POINTWISE_SCENARIO ' + json.dumps(evidence, ensure_ascii=False, separators=(',', ':')))
                print(canonical({'installation': confirmed, 'correction': correction, 'closeout': sealed}))


def main():
    parser = argparse.ArgumentParser(description='Local caption desk')
    commands = parser.add_subparsers(dest='command', required=True)
    serve = commands.add_parser('serve')
    serve.add_argument('--db', required=True)
    serve.add_argument('--screen', default='http://127.0.0.1:8091')
    serve.add_argument('--port', type=int, default=8090)
    commands.add_parser('demo')
    args = parser.parse_args()
    if args.command == 'demo':
        demo()
        return
    with serve_desk(args.db, args.screen, args.port) as server:
        print(server.url, flush=True)
        server.serve_forever()


if __name__ == '__main__':
    main()
