"""A Spanner table made from rows: pasted, copied or loaded from a file (D45, D72, D533).

Every Spanner table has a primary key and rows carry none, so the first column
is the key, as DynamoDB's is (D523): required, held once in every row. Every
value is checked against its column's type first and a key met twice is named
by its row, so nothing is made when a value would be refused.

The table is made by one `updateDatabaseDdl`, then its rows are inserted in
commits of at most `MUTATION_VALUES` values, Spanner's limit being 80,000
mutations a commit. DDL is not transactional, so a failed insert drops the
table again: the rows and the table arrive together or neither does.
"""

import json
from typing import Any

from app.adapters.protocol import AdapterError, NodeNotFound
from app.adapters.relation_changes import (
    CreateRelationRequest,
    CreateRelationResult,
    NewRelationOptions,
    RelationCreated,
)
from app.adapters.spanner.catalog import SpannerCatalog
from app.adapters.spanner.columns import checked_name
from app.adapters.spanner.ids import named, table_id
from app.adapters.spanner.inspection import relation_rows, schema_names
from app.adapters.spanner.session import Gone, SpannerSession, Transaction
from app.adapters.spanner.sql import Dialect
from app.adapters.spanner.types import parse_type, value_of
from app.adapters.spanner.vocabulary import column_type_options, indexable, option_sql
from app.adapters.update import RejectedValue, ValuesRejected
from app.adapters.words import worded_titles
from app.core.translation import say

# Values one commit carries, well under Spanner's 80,000 mutations, which an
# index on the table counts against too.
MUTATION_VALUES = 20_000
_SHOWN = 200


class SpannerNewTables:
    def __init__(self, session: SpannerSession, catalog: SpannerCatalog) -> None:
        self._session = session
        self._catalog = catalog

    async def _place(self, parent_node_id: str) -> tuple[str, str, str, Dialect] | None:
        """The instance, database, schema and dialect a table goes in; None when
        the id names no database or schema."""
        try:
            where = named(parent_node_id)
        except ValueError:
            return None
        if where.database is None or where.table is not None:
            return None
        try:
            if await self._session.database(where.instance, where.database) is None:
                raise NodeNotFound(parent_node_id)
            dialect = Dialect.of(await self._session.dialect(where.instance, where.database))
            schema = where.schema if where.schema is not None else dialect.default_schema
            if schema != dialect.default_schema and schema not in await schema_names(
                self._session, where.instance, where.database
            ):
                raise NodeNotFound(parent_node_id)
        except Gone:
            raise NodeNotFound(parent_node_id) from None
        return where.instance, where.database, schema, dialect

    async def new_relation_options(self, parent_node_id: str) -> NewRelationOptions:
        place = await self._place(parent_node_id)
        if place is None:
            return NewRelationOptions(supported=False, reason=say("A table is created in a database or a schema"))
        return NewRelationOptions(
            supported=True,
            column_type_options=worded_titles(column_type_options(place[3])),
            text_type="string",
        )

    async def create_relation(self, request: CreateRelationRequest) -> CreateRelationResult:
        place = await self._place(request.parent_node_id)
        if place is None:
            raise ValueError(say("A table is created in a database or a schema"))
        instance, database, schema, dialect = place
        checked_name(request.name)
        lowered = [column.name.lower() for column in request.columns]
        if len(set(lowered)) != len(lowered):
            # Spanner compares names without case.
            raise ValueError(say("A column may be named only once"))
        existing = await relation_rows(self._session, instance, database)
        if any(row.schema == schema and row.name.lower() == request.name.lower() for row in existing):
            raise ValueError(say('Something called "{name}" is already there', name=request.name))
        types = []
        for column in request.columns:
            checked_name(column.name)
            sql = option_sql(column.type_code, dialect)
            if sql is None:
                raise ValueError(say('Unknown column type "{code}"', code=column.type_code))
            types.append((column.name, sql, parse_type(sql, postgres=dialect.postgres)))
        key_name, _, key_type = types[0]
        if not indexable(key_type, dialect):
            raise ValueError(say('"{name}" has a type a primary key cannot hold', name=key_name))
        rejected: list[RejectedValue] = []
        values: list[list[Any]] = []
        seen: set[str] = set()
        for index, row in enumerate(request.rows):
            converted: list[Any] = []
            for (name, _, found), text in zip(types, row, strict=True):
                try:
                    if name == key_name and (text is None or text == ""):
                        raise ValueError(name)
                    converted.append(value_of(found, text))
                except ValueError:
                    rejected.append(RejectedValue(row=index, column=name, value=None if text is None else text[:_SHOWN]))
                    converted.append(None)
            key = json.dumps(converted[0])
            if converted[0] is not None and key in seen:
                rejected.append(RejectedValue(row=index, column=key_name, value=(row[0] or "")[:_SHOWN]))
            seen.add(key)
            values.append(converted)
        if rejected:
            return ValuesRejected(cells=rejected)
        quote = dialect.quote
        lines = [
            f"{quote(name)} {sql}" + (" NOT NULL" if name == key_name else "") for name, sql, _ in types
        ]
        path = dialect.path(schema, request.name)
        if dialect.postgres:
            statement = f"CREATE TABLE {path} (\n  " + ",\n  ".join([*lines, f"PRIMARY KEY ({quote(key_name)})"]) + "\n)"
        else:
            statement = f"CREATE TABLE {path} (\n" + "".join(f"  {line},\n" for line in lines) + f") PRIMARY KEY ({quote(key_name)})"
        await self._session.update_ddl(instance, database, [statement])
        try:
            await self._insert(instance, database, dialect.table_name(schema, request.name), [name for name, _, _ in types], values)
        except (AdapterError, Gone):
            await self._session.update_ddl(instance, database, [f"DROP TABLE {path}"], raises=False)
            raise
        node = table_id(instance, database, schema, request.name)
        return RelationCreated(node=(await self._catalog.path_to(node))[-1], inserted=len(values))

    async def _insert(
        self, instance: str, database: str, table: str, columns: list[str], values: list[list[Any]]
    ) -> None:
        step = max(1, MUTATION_VALUES // max(1, len(columns)))
        for start in range(0, len(values), step):
            chunk = values[start : start + step]

            async def work(transaction: Transaction, chunk: list[list[Any]] = chunk) -> None:
                transaction.mutations.append({"insert": {"table": table, "columns": columns, "values": chunk}})

            await self._session.read_write(instance, database, work)
