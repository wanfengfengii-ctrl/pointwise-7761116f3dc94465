import json
from contextlib import ExitStack
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Event, Lock
from unittest import TestCase

from desk.service import serve_desk
from local_http import request_json, running
from screen.service import ScreenHTTPHandler, serve_screen
from storage import Problem


class DeliveryControls:
    def __init__(self):
        self.lock = Lock()
        self.discards = set()
        self.pauses = {}

    def discard_reply(self, path, operation):
        with self.lock:
            self.discards.add((path, operation))

    def pause_request(self, path, operation):
        events = Event(), Event()
        with self.lock:
            self.pauses[path, operation] = events
        return events

    def handler(self):
        controls = self

        class ControlledScreen(ScreenHTTPHandler):
            def route(self, method, path, data):
                key = (path, data.get('operation'))
                with controls.lock:
                    pause = controls.pauses.pop(key, None)
                if pause is not None:
                    arrived, resume = pause
                    arrived.set()
                    if not resume.wait(6):
                        raise RuntimeError('test never released parked HTTP request')
                result = super().route(method, path, data)
                with controls.lock:
                    if key in controls.discards:
                        controls.discards.remove(key)
                        return None
                return result

        return ControlledScreen


class BoothTest(TestCase):
    session = 'matinee'
    notice = '更正：请右转。'

    def setUp(self):
        directory = self.enterContext(TemporaryDirectory(prefix='qinghe-test-'))
        self.root = Path(directory)
        self.controls = DeliveryControls()
        self.servers = self.enterContext(ExitStack())
        self.open_services()

    def open_services(self):
        self.screen_server = self.servers.enter_context(running(serve_screen(
            self.root / 'screen.sqlite', handler=self.controls.handler(),
        )))
        self.desk_server = self.servers.enter_context(running(serve_desk(
            self.root / 'desk.sqlite', self.screen_server.url,
        )))

    def reopen(self):
        self.servers.close()
        self.open_services()

    def desk(self, path, *, data=None, query=None):
        return request_json(self.desk_server.url, path, data=data, query=query)

    def screen(self, path, *, data=None, query=None):
        return request_json(self.screen_server.url, path, data=data, query=query)

    def post(self, path, **data):
        return self.desk(path, data={'session': self.session, **data})

    def seed(self):
        return self.desk('/sample', data={})

    def prepare(self):
        package = self.seed()
        checked = self.post('/load', issue=package['manifest']['issue'])
        self.assertEqual(checked['entries'], package['manifest']['entries'])
        return {entry['cue']: entry['frozen'] for entry in checked['entries']}

    def freeze(self, revision, cue='C'):
        package = self.post('/release', entries=[{'cue': cue, 'revision': revision}])
        return package['manifest']['entries'][0]['frozen']

    def step(self, operation, cue='C'):
        return self.post('/next', cue=cue, operation=operation)

    def correct(self, frozen, operation='E', text=None):
        return self.post('/correction', cue='C', operation=operation, frozen=frozen,
                         text=self.notice if text is None else text)

    def status(self, operation):
        return self.desk('/status', query={'session': self.session, 'operation': operation})

    def snapshot(self):
        return self.screen('/session', query={'session': self.session})

    def assert_problem(self, status, code, action, *args, **kwargs):
        with self.assertRaises(Problem) as caught:
            action(*args, **kwargs)
        self.assertEqual((caught.exception.status, caught.exception.code), (status, code))

    def assert_projection(self, expected):
        records = self.snapshot()['displays']
        self.assertEqual([row['sequence'] for row in records], list(range(1, len(expected) + 1)))
        actual = [(row['fragment'], row['text'], row['frozen']) for row in records]
        self.assertEqual(actual, expected)
        return records


def scenario(case_id, inputs, expected, actual, downstream_expected, downstream_actual, code_paths, oracle):
    print('POINTWISE_SCENARIO ' + json.dumps({
        'case_id': case_id, 'input': inputs, 'expected': expected, 'actual': actual,
        'downstream_expected': downstream_expected, 'downstream_actual': downstream_actual,
        'code_paths': code_paths, 'oracle': oracle,
    }, ensure_ascii=False, separators=(',', ':')))
