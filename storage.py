import hashlib
import json
import sqlite3
from contextlib import contextmanager


class Problem(Exception):
    def __init__(self, status, code):
        super().__init__(code)
        self.status = status
        self.code = code


def identifier(value):
    if not isinstance(value, str) or not value.strip():
        raise Problem(400, 'invalid_identifier')
    return value


def canonical(value):
    return json.dumps(value, ensure_ascii=True, sort_keys=True, separators=(',', ':'), allow_nan=False)


def fingerprint(value):
    return hashlib.sha256(canonical(value).encode('ascii')).hexdigest()


@contextmanager
def transaction(path, *, write=False):
    db = sqlite3.connect(path, timeout=12, isolation_level=None)
    db.row_factory = sqlite3.Row
    try:
        db.execute('BEGIN IMMEDIATE' if write else 'BEGIN')
        yield db
        db.commit()
    except BaseException:
        db.rollback()
        raise
    finally:
        db.close()


def initialize(path, *schemas):
    with transaction(path, write=True) as db:
        for schema in schemas:
            db.execute(schema)
