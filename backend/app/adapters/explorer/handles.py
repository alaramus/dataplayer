"""A file row's handle: where it stands and the version it was read with.

Shared by the two representations a file source can write back — a delimited
file and a Parquet file (D51, D551). The position is counted from the first
row of the file, never from the page: a filtered page is not a window into a
contiguous run, and a handle has to name the row where it actually is (D109).
"""

import base64
import json

from app.core.translation import say


def encode_handle(row: int, version: str) -> str:
    raw = json.dumps([row, version], separators=(",", ":")).encode()
    return base64.urlsafe_b64encode(raw).decode().rstrip("=")


def decode_handle(value: str) -> tuple[int, str]:
    try:
        padded = value + "=" * (-len(value) % 4)
        decoded = json.loads(base64.urlsafe_b64decode(padded).decode())
    except (ValueError, TypeError, json.JSONDecodeError) as exc:
        raise ValueError(say("The row handle is not valid for this file")) from exc
    if (
        not isinstance(decoded, list)
        or len(decoded) != 2
        or not isinstance(decoded[0], int)
        or isinstance(decoded[0], bool)
        or decoded[0] < 0
        or not isinstance(decoded[1], str)
    ):
        raise ValueError(say("The row handle is not valid for this file"))
    return decoded[0], decoded[1]
