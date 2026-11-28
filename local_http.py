import json
from contextlib import contextmanager
from http.client import HTTPException
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from threading import Thread
from urllib.error import HTTPError, URLError
from urllib.parse import parse_qs, urlencode, urlsplit
from urllib.request import ProxyHandler, Request, build_opener

from storage import Problem, canonical


class Unavailable(Exception):
    pass


class LocalServer(ThreadingHTTPServer):
    def __init__(self, port, handler, app):
        self.app = app
        super().__init__(('127.0.0.1', port), handler)

    @property
    def url(self):
        return f'http://127.0.0.1:{self.server_port}'


class JSONHandler(BaseHTTPRequestHandler):
    def do_GET(self):
        self.handle_json('GET')

    def do_POST(self):
        self.handle_json('POST')

    def log_message(self, format, *args):
        pass

    def handle_json(self, method):
        try:
            target = urlsplit(self.path)
            if method == 'POST':
                length = int(self.headers.get('Content-Length', '0'))
                if length <= 0:
                    raise Problem(400, 'invalid_json')
                data = json.loads(self.rfile.read(length))
                if not isinstance(data, dict):
                    raise Problem(400, 'invalid_json')
            else:
                query = parse_qs(target.query, keep_blank_values=True)
                if any(len(values) != 1 for values in query.values()):
                    raise Problem(400, 'duplicate_query_parameter')
                data = {key: values[0] for key, values in query.items()}
            response = self.route(method, target.path, data)
        except (ValueError, UnicodeError, RecursionError):
            response = 400, {'error': 'invalid_json_or_number'}
        except Problem as error:
            response = error.status, {'error': error.code}
        if response is None:
            self.close_connection = True
            return
        status, body = response
        payload = canonical(body).encode('ascii')
        try:
            self.send_response(status)
            self.send_header('Content-Type', 'application/json; charset=utf-8')
            self.send_header('Content-Length', str(len(payload)))
            self.end_headers()
            self.wfile.write(payload)
        except (BrokenPipeError, ConnectionResetError):
            self.close_connection = True


def request_json(base, path, *, data=None, query=None):
    if query:
        path += '?' + urlencode(query)
    body = None if data is None else canonical(data).encode('ascii')
    request = Request(base + path, data=body, headers={'Content-Type': 'application/json'})
    opener = build_opener(ProxyHandler({}))
    try:
        with opener.open(request, timeout=8) as response:
            return json.load(response)
    except HTTPError as error:
        with error:
            try:
                reply = json.load(error)
            except (ValueError, UnicodeError, OSError, HTTPException) as cause:
                raise Unavailable(path) from cause
        if not isinstance(reply, dict) or 'error' not in reply:
            raise Unavailable(path)
        raise Problem(error.code, reply['error']) from error
    except (URLError, OSError, HTTPException, ValueError) as cause:
        raise Unavailable(path) from cause


@contextmanager
def running(server):
    with server:
        thread = Thread(target=server.serve_forever, kwargs={'poll_interval': 0.02})
        thread.start()
        try:
            yield server
        finally:
            server.shutdown()
            thread.join()
