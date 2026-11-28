from dataclasses import dataclass

from closeout.provenance import verify_display_origin
from storage import Problem


@dataclass(frozen=True, slots=True)
class ReconciledLedger:
    session: str
    issue: str
    installation: int
    entries: tuple[dict, ...]

    def to_dict(self):
        return {
            'session': self.session, 'issue': self.issue,
            'installation': self.installation, 'entries': list(self.entries),
        }


def reconcile_session(session, confirmed, snapshot, pending, frozen_store, read_result):
    if pending:
        raise Problem(409, 'results_pending')
    if snapshot['confirmed'] != confirmed:
        raise Problem(409, 'installation_not_confirmed')
    if not snapshot['finished']:
        raise Problem(409, 'session_not_finished')
    entries = []
    used_supplements = set()
    for sequence, row in enumerate(snapshot['displays'], start=1):
        if row['sequence'] != sequence or row['session'] != session:
            raise Problem(409, 'inconsistent_display_ledger')
        result = read_result(row['operation'])
        if not result or result.get('status') != 'applied' or result.get('display') != row:
            raise Problem(409, 'display_not_verified')
        origin = verify_display_origin(row, frozen_store, read_result)
        if origin.correction is not None:
            if origin.correction in used_supplements:
                raise Problem(409, 'duplicate_supplement')
            used_supplements.add(origin.correction)
        entries.append({**row, 'origin': origin.to_dict()})
    return ReconciledLedger(session, confirmed['issue'], confirmed['installation'], tuple(entries))
