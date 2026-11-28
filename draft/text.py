from storage import Problem


def validate_text(value):
    if not isinstance(value, str) or not value.strip():
        raise Problem(400, 'empty_text')
    return value
