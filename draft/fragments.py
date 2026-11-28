from dataclasses import asdict, dataclass

from draft.text import validate_text
from storage import Problem, identifier


@dataclass(frozen=True, slots=True)
class Fragment:
    fragment: str
    order: int
    text: str

    def to_dict(self):
        return asdict(self)


def parse_fragments(records):
    if not isinstance(records, list) or not records:
        raise Problem(400, 'missing_fragments')
    fragments = []
    identities = set()
    for record in records:
        if not isinstance(record, dict) or not {'fragment', 'order', 'text'} <= record.keys():
            raise Problem(400, 'missing_fragment_fields')
        identity = identifier(record['fragment'])
        if identity in identities:
            raise Problem(400, 'duplicate_fragment')
        if type(record['order']) is not int:
            raise Problem(400, 'invalid_fragment_order')
        identities.add(identity)
        fragments.append(Fragment(identity, record['order'], validate_text(record['text'])))
    return tuple(fragments)
