"""What BigQuery takes as a dataset's, a table's and a column's name (D486).

Google's rules: a dataset is letters, digits and underscores; a table may
also hold a dash and a space; a column starts with a letter or an underscore,
and names Google keeps for itself are refused here rather than by a job.
"""

import re

from app.core.translation import say

_DATASET = re.compile(r"[A-Za-z0-9_]{1,1024}")
_TABLE = re.compile(r"[\w\- ]{1,1024}")
_COLUMN = re.compile(r"[A-Za-z_][A-Za-z0-9_]{0,299}")
_RESERVED = ("_table_", "_file_", "_partition", "_row_timestamp", "__root__", "_colidentifier")


def dataset_name(value: str) -> str:
    if not _DATASET.fullmatch(value):
        raise ValueError(say("A dataset's name is letters, digits and underscores, at most 1,024 of them"))
    return value


def table_name(value: str) -> str:
    if value != value.strip() or not _TABLE.fullmatch(value):
        raise ValueError(say("A table's name is letters, digits, underscores, dashes and spaces, not at its ends"))
    return value


def column_name(value: str) -> str:
    if not _COLUMN.fullmatch(value):
        raise ValueError(
            say("A column's name starts with a letter or an underscore and holds letters, digits and underscores")
        )
    if value.lower().startswith(_RESERVED):
        raise ValueError(say('BigQuery keeps names beginning like "{name}" for itself', name=value))
    return value
