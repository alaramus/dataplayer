"""The cursors every MySQL connection is opened with.

They subclass aiomysql's own cursors, so this module imports the driver at
its top; `session`, `query` and `samples` import this module lazily, which
is what keeps the driver out of a process that has only registered the
type.
"""

from typing import Any

import aiomysql


class QuietCursor(aiomysql.Cursor):  # type: ignore[misc]  # aiomysql is untyped
    """A cursor that leaves the server's warnings where they are.

    aiomysql reads SHOW WARNINGS after any statement that left one, which
    resets @@warning_count before anybody can ask for it, and turns each into
    a Python warning in the server's log — one for every `IF EXISTS` that
    found nothing. The default class of every connection the adapter opens.
    """

    async def _show_warnings(self, conn: Any) -> None:
        return None


class QuietDictCursor(QuietCursor, aiomysql.DictCursor):  # type: ignore[misc]  # aiomysql is untyped
    pass


class QuietSSDictCursor(QuietCursor, aiomysql.SSDictCursor):  # type: ignore[misc]  # aiomysql is untyped
    pass


class CollectingCursor(aiomysql.Cursor):  # type: ignore[misc]  # aiomysql is untyped
    """A cursor that keeps the server's warnings instead of raising Python's.

    aiomysql reads SHOW WARNINGS after a statement that left any and hands each
    to `warnings.warn`, where nobody reading the run would see it.
    """

    notes: list[tuple[Any, ...]] = []

    async def _show_warnings(self, conn: Any) -> None:
        rows = await conn.show_warnings()
        self.notes = list(rows or [])
