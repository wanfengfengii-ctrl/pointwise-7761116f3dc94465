from dataclasses import dataclass

from draft.fragments import Fragment
from storage import Problem


@dataclass(frozen=True, slots=True)
class Proof:
    fragments: tuple[Fragment, ...]

    def to_list(self):
        return [fragment.to_dict() for fragment in self.fragments]


def build_proof(fragments):
    ordered = tuple(sorted(fragments, key=lambda fragment: fragment.order))
    if not ordered:
        raise Problem(400, 'missing_fragments')
    if any(left.order == right.order for left, right in zip(ordered, ordered[1:])):
        raise Problem(400, 'duplicate_fragment_order')
    return Proof(ordered)
