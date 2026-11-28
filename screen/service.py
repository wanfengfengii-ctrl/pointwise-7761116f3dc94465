import argparse

from local_http import JSONHandler, LocalServer
from screen.correction import record_correction
from screen.history import ScreenHistory
from screen.install import ScreenInstallStore, install_program, read_installed_program
from screen.playback import PlaybackStore, next_display_candidate
from screen.present import DisplayCommand, present_next
from screen.receipts import ScreenReceiptStore
from storage import Problem, identifier, initialize, transaction


class ScreenHTTPHandler(JSONHandler):
    def route(self, method, path, data):
        session = identifier(data.get('session'))
        if method == 'POST':
            with transaction(self.server.app, write=True) as db:
                if path == '/load':
                    return 200, install_program(db, session, data.get('package'))
                if path == '/present':
                    return 200, present_next(db, DisplayCommand.parse(data)).to_dict()
                if path == '/correct':
                    return 200, record_correction(db, data).to_dict()
        if method == 'GET':
            with transaction(self.server.app) as db:
                return 200, self.read(db, path, session, data)
        raise Problem(404, 'route_not_found')

    def read(self, db, path, session, data):
        if path == '/receipt':
            receipt = ScreenReceiptStore(db).get(session, identifier(data.get('operation')))
            if receipt is None:
                raise Problem(404, 'receipt_not_found')
            return receipt.to_dict()
        installed = read_installed_program(db, session)
        history = ScreenHistory(db)
        if path == '/installed':
            return installed.receipt()
        if path == '/audience':
            if 'sequence' in data:
                sequence = int(data['sequence'])
                if sequence < 1 or sequence > 2**63 - 1:
                    raise Problem(404, 'display_not_found')
                record = history.read_by_sequence(session, sequence)
            else:
                record = history.read_current(session)
            if record is None:
                raise Problem(404, 'display_not_found')
            return record.to_dict()
        if path == '/session':
            store = PlaybackStore(db)
            finished = all(
                next_display_candidate(store.get(installed, cue)) is None
                for cue, _ in installed.package.program.entries
            )
            return {
                'confirmed': installed.receipt(), 'finished': finished,
                'displays': [row.to_dict() for row in history.read_session(session)],
            }
        raise Problem(404, 'route_not_found')


def serve_screen(db, port=0, *, handler=ScreenHTTPHandler):
    initialize(db, ScreenInstallStore.schema, PlaybackStore.schema, ScreenHistory.schema, ScreenReceiptStore.schema)
    return LocalServer(port, handler, db)


def main():
    parser = argparse.ArgumentParser(description='Local projection service')
    parser.add_argument('--db', required=True)
    parser.add_argument('--port', type=int, default=8091)
    args = parser.parse_args()
    with serve_screen(args.db, args.port) as server:
        print(server.url, flush=True)
        server.serve_forever()


if __name__ == '__main__':
    main()
