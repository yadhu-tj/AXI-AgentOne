"""Shared search predicates. Callers must scope their own query before resolving IDs."""

import re

from sqlalchemy import Text, false, func
from sqlalchemy.dialects.postgresql import ARRAY


def match_reference(name, code, value: str):
    """Require every whitespace token, in any order. Codes never match a partial name."""
    value = value.strip().lower()
    if not value:
        return false()
    if re.fullmatch(r"(?:emp|prj|tsk)-[0-9]+", value):
        return func.lower(code) == value
    tokens = list(dict.fromkeys(value.split()))
    words = func.regexp_split_to_array(func.lower(name), r"\s+", type_=ARRAY(Text))
    return (func.lower(code) == value) | words.contains(tokens)
