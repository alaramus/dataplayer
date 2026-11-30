"""An item named by its key and a digest of the whole of it (D512).

The handle carries the key as DynamoDB's own JSON, so a key of any type comes
back as exactly itself, and a digest of the item as it was read.
"""

import hashlib
import json
from collections.abc import Mapping
from typing import Any

from app.adapters.dynamodb.tables import TableFacts
from app.adapters.dynamodb.values import (
    Attribute,
    canonical,
    from_typed_json,
    typed_json,
)
from app.adapters.row_handles import decode_handle, encode_handle
from app.core.translation import say


def digest(item: Mapping[str, Mapping[str, Any]]) -> str:
    return hashlib.sha256(canonical(item).encode()).hexdigest()[:32]


def key_of(facts: TableFacts, item: Mapping[str, Mapping[str, Any]]) -> dict[str, Attribute] | None:
    if not all(name in item for name in facts.key_names):
        return None
    return {name: dict(item[name]) for name in facts.key_names}


def handle_of(facts: TableFacts, item: Mapping[str, Mapping[str, Any]]) -> str | None:
    key = key_of(facts, item)
    if key is None:
        return None
    named = json.dumps({name: typed_json(value) for name, value in key.items()}, sort_keys=True)
    return encode_handle([named], digest(item))


def read_handle(facts: TableFacts, value: str) -> tuple[dict[str, Attribute], str]:
    """The key a handle names and the digest it was read with."""
    handle = decode_handle(value, 1, nulls=False)
    text = handle.keys[0]
    assert text is not None
    try:
        loaded = json.loads(text)
        key = {str(name): from_typed_json(found) for name, found in loaded.items()}
    except (ValueError, AttributeError, TypeError):
        raise ValueError(say("The row handle is not valid")) from None
    if sorted(key) != sorted(facts.key_names):
        raise ValueError(say("The row handle is not valid for this relation"))
    return key, handle.version
