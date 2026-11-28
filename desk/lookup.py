from desk.requests import DeskRequestStore
from local_http import Unavailable
from storage import Problem


def recover_result(desk, request, receipt):
    if receipt.get('command') != request.command or receipt.get('kind') != request.kind:
        raise Problem(502, 'mismatched_screen_receipt')
    outcome = receipt.get('outcome', {})
    if (
        outcome.get('status') not in {'applied', 'rejected'}
        or outcome.get('session') != request.session
        or outcome.get('operation') != request.operation
        or outcome.get('kind') != request.kind
    ):
        raise Problem(502, 'invalid_screen_receipt')
    with desk.transaction(write=True) as db:
        requests = DeskRequestStore(db)
        current = requests.get(request.session, request.operation)
        if current.result is not None:
            return current.result
        if outcome['status'] == 'applied':
            desk.accept_result(db, current, outcome)
        return requests.record_result(current, outcome)


def read_status(desk, session, operation):
    with desk.transaction() as db:
        request = DeskRequestStore(db).get(session, operation)
    if request is None:
        raise Problem(404, 'operation_not_found')
    if request.result is not None:
        return request.result
    try:
        receipt = desk.screen('/receipt', query={'session': session, 'operation': operation})
    except Unavailable:
        return request.status()
    except Problem as error:
        if error.code == 'receipt_not_found':
            return request.status()
        raise
    return recover_result(desk, request, receipt)


def deliver(desk, path, request):
    if request.result is not None:
        return request.result
    try:
        receipt = desk.screen(path, data=request.command)
    except Unavailable:
        return request.status()
    return recover_result(desk, request, receipt)
