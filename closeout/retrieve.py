from closeout.seal import CloseoutStore
from storage import Problem


def read_closeout(db, number):
    bundle = CloseoutStore(db).get_by_number(number)
    if bundle is None:
        raise Problem(404, 'closeout_not_found')
    return bundle.to_dict()
