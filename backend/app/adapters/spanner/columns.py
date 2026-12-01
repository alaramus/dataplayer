"""Changing a Spanner table's columns, indexes and constraints (D532).

Each change is one `updateDatabaseDdl`, waited for. What Spanner would refuse
because of the rows is counted first (D37–D40): a NULL before NOT NULL, a
value too long before a shorter length, repeated values before a unique
index, a row with nothing to point at before a foreign key.

GoogleSQL's `ALTER COLUMN c <type>` drops the column's NOT NULL, its default
and its commit-timestamp option unless they are written again (checked), so a
GoogleSQL column change restates the whole column. PostgreSQL's
`SET`/`DROP NOT NULL`, `SET`/`DROP DEFAULT` and `TYPE` keep the rest.
"""

import re

from app.adapters.column_changes import (
    AddColumnRequest,
    ColumnChangeResult,
    ColumnDefaultRequest,
    ColumnNullabilityRequest,
    ColumnNullabilityResult,
    ColumnTypeBlocked,
    ColumnTypeChanged,
    ColumnTypeChangeResult,
    ColumnTypeRequest,
    DropColumnRequest,
    NullabilityBlocked,
    NullabilityChanged,
)
from app.adapters.constraints import (
    ConstraintCreated,
    ConstraintDropped,
    CreateConstraintRequest,
    DropConstraintRequest,
    ForeignKeySpec,
    RepeatingValues,
    UnmatchedRows,
)
from app.adapters.indexes import (
    CreateIndexRequest,
    DropIndexRequest,
    IndexBlocked,
    IndexCreated,
    IndexDropped,
)
from app.adapters.spanner.ids import named
from app.adapters.spanner.inspection import ColumnFacts, TableFacts
from app.adapters.spanner.relation import SpannerRelation
from app.adapters.spanner.session import SpannerSession
from app.adapters.spanner.vocabulary import indexable, literal, option_sql, parse_option
from app.core.translation import say

NAME_LIMIT = 128
_NAME = re.compile(r"[A-Za-z][A-Za-z0-9_]*")


def checked_name(name: str) -> str:
    """A name Spanner takes unquoted in both dialects: letters, digits and `_`."""
    if len(name) > NAME_LIMIT or _NAME.fullmatch(name) is None:
        raise ValueError(
            say("A name is letters, digits and underscores, starting with a letter, at most {limit}", limit=NAME_LIMIT)
        )
    return name


def column_definition(facts: TableFacts, column: ColumnFacts, *, type_sql: str | None = None, not_null: bool | None = None, default: str | None | bool = True) -> str:
    """A GoogleSQL column restated whole, with what is asked changed.

    `default=True` keeps the column's own; a string sets one; None leaves it out.
    """
    quote = facts.dialect.quote
    text = f"{quote(column.name)} {type_sql or column.type.sql}"
    if not_null if not_null is not None else not column.nullable:
        text += " NOT NULL"
    kept = column.default if default is True else default
    if isinstance(kept, str):
        text += f" DEFAULT ({kept})"
    if column.commit_timestamp:
        text += " OPTIONS (allow_commit_timestamp = true)"
    return text


class SpannerStructure:
    def __init__(self, session: SpannerSession, relation: SpannerRelation) -> None:
        self._session = session
        self._relation = relation

    async def _table(self, node_id: str) -> TableFacts:
        facts = await self._relation.facts(node_id)
        if facts.is_view:
            raise ValueError(say("Only a table's structure can be changed"))
        return facts

    @staticmethod
    def _column(facts: TableFacts, name: str, *, stored: bool = True) -> ColumnFacts:
        column = facts.column(name)
        if column is None:
            raise ValueError(say('Relation has no column "{column}"', column=name))
        if stored and column.generated is not None:
            raise ValueError(say("A generated column takes its value from its expression"))
        return column

    @staticmethod
    def _not_key(facts: TableFacts, column: ColumnFacts) -> None:
        if column.name in facts.key:
            raise ValueError(
                say("A column of the primary key cannot be changed; Spanner keeps rows in its order")
            )

    @staticmethod
    def _not_indexed(facts: TableFacts, column: ColumnFacts) -> None:
        """Spanner changes no type and no NOT NULL of a column an index covers (checked)."""
        names = [index.name for index in facts.indexes if column.name in [name for name, _ in index.columns]]
        if names:
            raise ValueError(say("Drop the indexes over this column first: {names}", names=", ".join(names)))

    async def _ddl(self, facts: TableFacts, *statements: str) -> None:
        await self._session.update_ddl(facts.instance, facts.database, list(statements))

    async def _count(self, facts: TableFacts, sql: str) -> int:
        answer = await self._session.query(facts.instance, facts.database, sql)
        return int(answer.rows[0][0]) if answer.rows else 0

    def _alter(self, facts: TableFacts) -> str:
        return f"ALTER TABLE {facts.path}"

    # --- columns -----------------------------------------------------------------

    async def add_column(self, request: AddColumnRequest) -> ColumnChangeResult:
        facts = await self._table(request.node_id)
        checked_name(request.name)
        if facts.column(request.name) is not None:
            raise ValueError(say('Relation already has a column "{name}"', name=request.name))
        sql = option_sql(request.type_code, facts.dialect)
        if sql is None:
            raise ValueError(say('Unknown column type "{code}"', code=request.type_code))
        if not request.nullable:
            # Spanner fills no existing row for a new NOT NULL column without a default.
            raise ValueError(say("A new column must accept empty values; require a value once every row has one"))
        await self._ddl(facts, f"{self._alter(facts)} ADD COLUMN {facts.dialect.quote(request.name)} {sql}")
        return ColumnChangeResult(name=request.name)

    async def drop_column(self, request: DropColumnRequest) -> ColumnChangeResult:
        facts = await self._table(request.node_id)
        column = self._column(facts, request.name, stored=False)
        self._not_key(facts, column)
        used = [index.name for index in facts.indexes if request.name in [name for name, _ in index.columns] + index.storing]
        used += [key.name for key in facts.foreign_keys if request.name in key.columns]
        if used:
            raise ValueError(say("Drop what uses this column first: {names}", names=", ".join(used)))
        await self._ddl(facts, f"{self._alter(facts)} DROP COLUMN {facts.dialect.quote(request.name)}")
        return ColumnChangeResult(name=request.name)

    async def change_column_default(self, request: ColumnDefaultRequest) -> ColumnChangeResult:
        facts = await self._table(request.node_id)
        column = self._column(facts, request.name)
        quote = facts.dialect.quote
        if request.action == "drop":
            if column.default is None:
                raise ValueError(say("The column has no default to remove"))
            await self._ddl(facts, f"{self._alter(facts)} ALTER COLUMN {quote(column.name)} DROP DEFAULT")
            return ColumnChangeResult(name=column.name)
        try:
            written = literal(column.type, request.value or "", facts.dialect)
        except ValueError:
            raise ValueError(say("The column's type cannot hold that default")) from None
        if facts.dialect.postgres:
            await self._ddl(facts, f"{self._alter(facts)} ALTER COLUMN {quote(column.name)} SET DEFAULT {written}")
        else:
            await self._ddl(facts, f"{self._alter(facts)} ALTER COLUMN {quote(column.name)} SET DEFAULT ({written})")
        return ColumnChangeResult(name=column.name)

    async def change_column_nullability(self, request: ColumnNullabilityRequest) -> ColumnNullabilityResult:
        facts = await self._table(request.node_id)
        column = self._column(facts, request.name)
        if column.nullable == request.nullable:
            raise ValueError(
                say("The column already accepts rows with no value")
                if request.nullable
                else say("The column already requires a value in every row")
            )
        self._not_key(facts, column)
        self._not_indexed(facts, column)
        quote = facts.dialect.quote
        if not request.nullable:
            blocking = await self._count(
                facts, f"SELECT COUNT(*) FROM {facts.path} WHERE {quote(column.name)} IS NULL"  # noqa: S608 - names quoted
            )
            if blocking:
                return NullabilityBlocked(name=column.name, rows_without_value=blocking)
        if facts.dialect.postgres:
            word = "DROP NOT NULL" if request.nullable else "SET NOT NULL"
            await self._ddl(facts, f"{self._alter(facts)} ALTER COLUMN {quote(column.name)} {word}")
        else:
            definition = column_definition(facts, column, not_null=not request.nullable)
            await self._ddl(facts, f"{self._alter(facts)} ALTER COLUMN {definition}")
        return NullabilityChanged(name=column.name, nullable=request.nullable)

    async def change_column_type(self, request: ColumnTypeRequest) -> ColumnTypeChangeResult:
        """Only between STRING and BYTES or to another length, as Spanner allows (checked)."""
        facts = await self._table(request.node_id)
        column = self._column(facts, request.name)
        self._not_key(facts, column)
        self._not_indexed(facts, column)
        target = parse_option(request.type_code, facts.dialect)
        if target is None:
            raise ValueError(say('Unknown column type "{code}"', code=request.type_code))
        current = column.type.element or column.type
        wanted = target.element or target
        if (column.type.element is None) != (target.element is None) or {current.code, wanted.code} - {"STRING", "BYTES"}:
            raise ValueError(say("Spanner changes a column's type only between text and bytes, or its length"))
        if target.sql == column.type.sql:
            raise ValueError(say('The column already has type "{sql}"', sql=target.sql))
        if column.default is not None and current.code != wanted.code:
            # Spanner checks the default against the new type and refuses (checked).
            raise ValueError(say("Remove the column's default first: it is of the old type"))
        quote = facts.dialect.quote
        if current.code == "BYTES" and wanted.code == "STRING" and column.type.element is None and not facts.dialect.postgres:
            blocking = await self._count(
                facts,
                f"SELECT COUNT(*) FROM {facts.path} WHERE {quote(column.name)} IS NOT NULL "  # noqa: S608 - names quoted
                f"AND SAFE_CAST({quote(column.name)} AS STRING) IS NULL",
            )
            if blocking:
                return ColumnTypeBlocked(name=column.name, rows_not_convertible=blocking)
        if facts.dialect.postgres:
            await self._ddl(facts, f"{self._alter(facts)} ALTER COLUMN {quote(column.name)} TYPE {target.sql}")
        else:
            await self._ddl(facts, f"{self._alter(facts)} ALTER COLUMN {column_definition(facts, column, type_sql=target.sql)}")
        return ColumnTypeChanged(name=column.name, type_sql=target.sql)

    # --- indexes ---------------------------------------------------------------------

    def _index_name(self, facts: TableFacts, columns: list[str], unique: bool) -> str:
        taken = {index.name for index in facts.indexes}
        stem = ("UX_" if unique else "IX_") + facts.name + "_" + "_".join(columns)
        stem = re.sub(r"[^A-Za-z0-9_]", "_", stem)[: NAME_LIMIT - 4]
        name, number = stem, 2
        while name in taken:
            name, number = f"{stem}_{number}", number + 1
        return name

    async def _repeating(self, facts: TableFacts, columns: list[str]) -> int:
        quote = facts.dialect.quote
        names = ", ".join(quote(name) for name in columns)
        return await self._count(
            facts,
            f"SELECT COUNT(*) FROM (SELECT {names} FROM {facts.path} GROUP BY {names} HAVING COUNT(*) > 1) AS repeated",  # noqa: S608 - names quoted
        )

    async def create_index(self, request: CreateIndexRequest) -> IndexCreated | IndexBlocked:
        facts = await self._table(request.node_id)
        for name in request.columns:
            column = self._column(facts, name, stored=False)
            if not indexable(column.type, facts.dialect):
                raise ValueError(say('"{name}" has a type an index cannot hold', name=name))
        if request.method not in ("index", "null_filtered") or (request.method == "null_filtered" and facts.dialect.postgres):
            raise ValueError(say("Unknown index method: {method}", method=request.method))
        if request.unique:
            groups = await self._repeating(facts, request.columns)
            if groups:
                return IndexBlocked(duplicate_groups=groups)
        name = self._index_name(facts, request.columns, request.unique)
        quote = facts.dialect.quote
        words = "CREATE " + ("UNIQUE " if request.unique else "") + ("NULL_FILTERED " if request.method == "null_filtered" else "")
        columns = ", ".join(quote(column) for column in request.columns)
        await self._ddl(facts, f"{words}INDEX {quote(name)} ON {facts.path} ({columns})")
        return IndexCreated(name=name)

    async def drop_index(self, request: DropIndexRequest) -> IndexDropped:
        facts = await self._table(request.node_id)
        if request.name not in {index.name for index in facts.indexes}:
            raise ValueError(say('Relation has no index "{name}"', name=request.name))
        target = facts.dialect.path(facts.schema, request.name)
        await self._ddl(facts, f"DROP INDEX {target}")
        return IndexDropped(name=request.name)

    # --- constraints -------------------------------------------------------------------

    async def create_constraint(self, request: CreateConstraintRequest) -> ConstraintCreated | RepeatingValues | UnmatchedRows:
        """A unique key is a unique index in Spanner; a foreign key is a constraint."""
        facts = await self._table(request.node_id)
        spec = request.constraint
        if not isinstance(spec, ForeignKeySpec):
            created = await self.create_index(
                CreateIndexRequest(node_id=request.node_id, columns=spec.columns, method="index", unique=True)
            )
            if isinstance(created, IndexBlocked):
                return RepeatingValues(groups=created.duplicate_groups)
            return ConstraintCreated(name=created.name)
        if spec.on_update != "no_action" or spec.on_delete not in ("no_action", "cascade"):
            raise ValueError(say("Spanner's foreign keys take no action on update, and on delete cascade or nothing"))
        target = named(spec.target_node_id)
        if target.database != facts.database or target.instance != facts.instance or target.table is None or target.schema is None:
            raise ValueError(say("A foreign key points at a table of the same database"))
        target_facts = await self._relation.facts(spec.target_node_id)
        for name in spec.columns:
            self._column(facts, name, stored=False)
        for name in spec.target_columns:
            self._column(target_facts, name, stored=False)
        quote = facts.dialect.quote
        present = " AND ".join(f"s.{quote(name)} IS NOT NULL" for name in spec.columns)
        pairs = " AND ".join(f"r.{quote(there)} = s.{quote(here)}" for here, there in zip(spec.columns, spec.target_columns, strict=True))
        unmatched = await self._count(
            facts,
            f"SELECT COUNT(*) FROM {facts.path} AS s WHERE {present} "  # noqa: S608 - names quoted
            f"AND NOT EXISTS (SELECT 1 FROM {target_facts.path} AS r WHERE {pairs})",
        )
        if unmatched:
            return UnmatchedRows(rows=unmatched)
        taken = {key.name for key in facts.foreign_keys} | {check.name for check in facts.checks}
        stem = re.sub(r"[^A-Za-z0-9_]", "_", f"FK_{facts.name}_{target_facts.name}")[: NAME_LIMIT - 4]
        name, number = stem, 2
        while name in taken:
            name, number = f"{stem}_{number}", number + 1
        rule = " ON DELETE CASCADE" if spec.on_delete == "cascade" else ""
        await self._ddl(
            facts,
            f"{self._alter(facts)} ADD CONSTRAINT {quote(name)} FOREIGN KEY ("
            + ", ".join(quote(column) for column in spec.columns)
            + f") REFERENCES {target_facts.path} ("
            + ", ".join(quote(column) for column in spec.target_columns)
            + f"){rule}",
        )
        return ConstraintCreated(name=name)

    async def drop_constraint(self, request: DropConstraintRequest) -> ConstraintDropped:
        facts = await self._table(request.node_id)
        names = {key.name for key in facts.foreign_keys} | {check.name for check in facts.checks}
        if request.name not in names:
            if request.name in {index.name for index in facts.indexes}:
                await self.drop_index(DropIndexRequest(node_id=request.node_id, name=request.name))
                return ConstraintDropped(name=request.name)
            raise ValueError(say('Relation has no constraint "{name}"', name=request.name))
        await self._ddl(facts, f"{self._alter(facts)} DROP CONSTRAINT {facts.dialect.quote(request.name)}")
        return ConstraintDropped(name=request.name)
