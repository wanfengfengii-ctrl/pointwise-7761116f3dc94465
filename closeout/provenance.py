from dataclasses import asdict, dataclass

from storage import Problem


@dataclass(frozen=True, slots=True)
class VerifiedOrigin:
    kind: str
    frozen: str
    revision: str
    correction: str | None = None
    corrected_frozen: str | None = None

    def to_dict(self):
        return asdict(self)


def verify_display_origin(row, frozen_store, read_result):
    try:
        frozen = frozen_store.get(row['frozen'])
    except Problem as error:
        raise Problem(409, 'origin_not_verified') from error
    if frozen.cue != row['cue']:
        raise Problem(409, 'origin_not_verified')
    if row['kind'] == 'fragment' and row['correction'] is None:
        for fragment in frozen.fragments:
            if fragment.fragment == row['fragment'] and fragment.text == row['text']:
                return VerifiedOrigin('fragment', frozen.frozen, frozen.source.revision)
    if row['kind'] == 'supplement' and row['correction'] == row['fragment']:
        decision = read_result(row['correction'])
        if decision and (
            decision.get('status') == 'applied'
            and decision.get('kind') == 'correction'
            and decision.get('decision') == 'supplement'
            and decision.get('cue') == row['cue']
            and decision.get('issue') == row['issue']
            and decision.get('installation') == row['installation']
            and decision.get('original_frozen') == row['frozen']
            and decision.get('text') == row['text']
            and decision.get('prefix_sequences')
            and max(decision['prefix_sequences']) < row['sequence']
        ):
            try:
                target = frozen_store.get(decision['new_frozen'])
            except Problem as error:
                raise Problem(409, 'origin_not_verified') from error
            if target.cue == row['cue']:
                return VerifiedOrigin(
                    'supplement', frozen.frozen, frozen.source.revision, row['correction'], target.frozen,
                )
    raise Problem(409, 'origin_not_verified')
