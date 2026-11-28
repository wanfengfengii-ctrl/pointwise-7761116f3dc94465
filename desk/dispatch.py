from desk.lookup import deliver
from desk.queue import LeadQueue
from desk.requests import DeskRequestStore


def dispatch_next(desk, session, cue, operation):
    params = {'cue': cue}
    with desk.transaction(write=True) as db:
        requests = DeskRequestStore(db)
        request = requests.get(session, operation)
        if request is None:
            desk.ensure_open(db, session)
            command = LeadQueue(db).next_fragment(session, cue, operation)
            request = requests.bind(session, operation, 'display', params, command)
        else:
            request.check_params('display', params)
    return deliver(desk, '/present', request)
