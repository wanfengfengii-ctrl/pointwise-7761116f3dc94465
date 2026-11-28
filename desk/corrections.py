from desk.lookup import deliver
from desk.queue import LeadQueue
from desk.requests import DeskRequestStore
from draft.text import validate_text
from release.freeze import FrozenRevisionStore
from storage import Problem


def submit_correction(desk, session, cue, operation, frozen, text):
    params = {'cue': cue, 'frozen': frozen, 'text': validate_text(text)}
    with desk.transaction(write=True) as db:
        requests = DeskRequestStore(db)
        request = requests.get(session, operation)
        if request is None:
            desk.ensure_open(db, session)
            confirmed, _ = LeadQueue(db).location(session, cue)
            revision = FrozenRevisionStore(db).get(frozen)
            if revision.cue != cue:
                raise Problem(409, 'wrong_revision_cue')
            command = {
                'session': session, 'cue': cue, 'operation': operation, 'text': text,
                'issue': confirmed['issue'], 'installation': confirmed['installation'],
                'revision': revision.to_dict(),
            }
            request = requests.bind(session, operation, 'correction', params, command)
        else:
            request.check_params('correction', params)
    return deliver(desk, '/correct', request)


def accept_correction_outcome(db, request, outcome):
    if (
        outcome['cue'] != request.params['cue']
        or outcome['new_frozen'] != request.params['frozen']
        or outcome['text'] != request.params['text']
        or outcome['installation'] != request.command['installation']
    ):
        raise Problem(502, 'invalid_correction_receipt')
    LeadQueue(db).accept_correction(outcome)
