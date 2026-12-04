"""Both ends of a copy of Spanner tables, between databases of either dialect (D182, D534).

A table is described in no dialect: each column by its type's code in the
shared vocabulary (`vocabulary.KINDS`), a length and whether it is an array,
its key and its indexes by their columns. The destination writes `CREATE
TABLE` and `CREATE INDEX` in its own dialect from that, so a GoogleSQL table
can be copied into a PostgreSQL database and back. Defaults, computed
columns, checks, the commit-timestamp option and interleaving are written in
a dialect and are left behind, each said.

The rows are read in one snapshot — every read of a database at the moment
of its first — a page of `READ_PAGE` at a time in key order, and travel as
Spanner's own JSON, one row a line, which a mutation takes back in either
dialect (D530). They are inserted in commits of `MUTATION_VALUES` values;
indexes and foreign keys are made after the rows. A failure drops every table
this copy made, its keys and indexes first.
"""

import json
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from dataclasses import dataclass, field
from typing import Any, Literal

from app.adapters.protocol import AdapterError, NodeNotFound
from app.adapters.spanner.columns import NAME_LIMIT, checked_name
from app.adapters.spanner.ids import named, table_id
from app.adapters.spanner.inspection import (
    TableFacts,
    read_table,
    relation_rows,
    schema_names,
)
from app.adapters.spanner.new_tables import MUTATION_VALUES
from app.adapters.spanner.options import SpannerEmulator
from app.adapters.spanner.relation import SpannerRelation
from app.adapters.spanner.reports import in_section
from app.adapters.spanner.session import Gone, SpannerSession, Transaction, result_of
from app.adapters.spanner.sql import Dialect
from app.adapters.spanner.types import SpannerType
from app.adapters.spanner.vocabulary import KINDS, indexable, type_sql
from app.adapters.table_copy import (
    MAX_COPIED_TABLES,
    Arrived,
    CopiedColumn,
    CopiedConstraint,
    CopiedIndex,
    CopiedLink,
    CopiedTable,
    CopyLoad,
    CopyProblem,
    CopyStatement,
    RowsOf,
    TableCopyPlan,
    TableCopyRequest,
)
from app.core.translation import say

DIALECT = "spanner"
READ_PAGE = 1000


def _kind(found: SpannerType) -> tuple[str, int | None, bool] | None:
    """The column's code in the shared vocabulary, its length, and whether it is an array."""
    base = found.element or found
    code = base.code.lower()
    if code not in KINDS:
        return None
    return code, base.length, found.element is not None


def _left_behind(facts: TableFacts) -> list[str]:
    left: list[str] = []
    defaults = sum(1 for column in facts.columns if column.default is not None)
    if defaults:
        left.append(say("{count} defaults", count=defaults))
    for column in facts.columns:
        if column.generated is not None:
            left.append(say("the computed column {name}", name=column.name))
        elif column.commit_timestamp:
            left.append(say("the commit timestamp of {name}", name=column.name))
    if facts.checks:
        left.append(say("{count} checks", count=len(facts.checks)))
    if facts.row.parent is not None:
        left.append(say("interleaving in {parent}", parent=facts.row.parent))
    return left


def describe(node_id: str, facts: TableFacts) -> CopiedTable:
    if facts.is_view:
        return CopiedTable(node_id=node_id, schema_name=facts.schema, name=facts.name, refusal=say("A view is not copied"))
    columns: list[dict[str, Any]] = []
    for column in facts.columns:
        if column.generated is not None:
            continue
        kind = _kind(column.type)
        if kind is None:
            return CopiedTable(
                node_id=node_id,
                schema_name=facts.schema,
                name=facts.name,
                refusal=say("{column} is of a type this copy does not carry: {type}", column=column.name, type=column.type.sql),
            )
        code, length, array = kind
        columns.append({"name": column.name, "kind": code, "length": length, "array": array, "not_null": not column.nullable})
    key = [[name, ordering] for name, ordering in next((index.columns for index in facts.indexes if index.name == "PRIMARY_KEY"), [])] or [
        [name, "ASC"] for name in facts.key
    ]
    indexes: list[dict[str, Any]] = [
        {
            "name": index.name,
            "unique": index.unique,
            "null_filtered": index.null_filtered,
            "columns": [[name, ordering] for name, ordering in index.columns],
            "storing": index.storing,
        }
        for index in facts.indexes
    ]
    shape = {"columns": columns, "key": key, "indexes": indexes}
    return CopiedTable(
        node_id=node_id,
        schema_name=facts.schema,
        name=facts.name,
        columns=[CopiedColumn(name=column.name, type_sql=column.type.sql, not_null=not column.nullable) for column in facts.columns if column.generated is None],
        constraints=[CopiedConstraint(name="PRIMARY_KEY", kind="primary_key", definition=", ".join(name for name, _ in key))],
        indexes=[CopiedIndex(name=str(index["name"]), unique=bool(index["unique"]), body=json.dumps(index)) for index in indexes],
        links=[
            CopiedLink(
                name=key_facts.name,
                columns=key_facts.columns,
                target_node_id=table_id(facts.instance, facts.database, key_facts.target_schema, key_facts.target_table),
                target_schema=key_facts.target_schema,
                target_name=key_facts.target_table,
                target_columns=key_facts.target_columns,
                on_delete="cascade" if key_facts.on_delete.upper() == "CASCADE" else "no_action",
            )
            for key_facts in facts.foreign_keys
        ],
        left_behind=_left_behind(facts),
        options=json.dumps(shape, ensure_ascii=False, sort_keys=True),
    )


@dataclass
class _Place:
    instance: str
    database: str
    schema: str
    dialect: Dialect
    taken: set[str] = field(default_factory=set)


def _derived(stem: str, taken: set[str]) -> str:
    stem = stem[: NAME_LIMIT - 4]
    name, number = stem, 2
    while name.lower() in taken:
        name, number = f"{stem}_{number}", number + 1
    taken.add(name.lower())
    return name


class SpannerTableCopy:
    table_copy_dialect = DIALECT

    def __init__(self, session: SpannerSession, relation: SpannerRelation) -> None:
        self._session = session
        self._relation = relation

    @property
    def table_copy_database(self) -> str:
        """The project a connection shows; whether two tables share a database
        is read from their ids when a link keeps its original."""
        options = self._session.options
        if isinstance(options, SpannerEmulator):
            return f"spanner:{options.endpoint}/{options.project}"
        return f"spanner:{options.account}/{options.project}"

    # The source's half.

    async def describe_for_copy(self, node_ids: list[str]) -> list[CopiedTable]:
        described = []
        for node_id in node_ids:
            if in_section(node_id):
                raise NodeNotFound(node_id)
            try:
                facts = await self._relation.facts(node_id)
            except ValueError:
                raise NodeNotFound(node_id) from None
            described.append(describe(node_id, facts))
        return described

    @asynccontextmanager
    async def reading_tables(self) -> AsyncIterator[_Rows]:
        yield _Rows(self._session, self._relation)

    # The destination's half.

    async def _place(self, place_node_id: str) -> _Place | None:
        try:
            where = named(place_node_id)
        except ValueError:
            return None
        if where.database is None or where.table is not None:
            return None
        try:
            dialect = Dialect.of(await self._session.dialect(where.instance, where.database))
        except Gone:
            return None
        schema = where.schema if where.schema is not None else dialect.default_schema
        if schema != dialect.default_schema and schema not in await schema_names(self._session, where.instance, where.database):
            return None
        place = _Place(where.instance, where.database, schema, dialect)
        place.taken = {row.name.lower() for row in await relation_rows(self._session, where.instance, where.database) if row.schema == schema}
        indexes = await self._session.query(
            where.instance,
            where.database,
            "SELECT table_schema, index_name FROM information_schema.indexes WHERE index_type = 'INDEX'",
        )
        place.taken |= {str(row[1]).lower() for row in indexes.rows if str(row[0] or "") == schema}
        keys = await self._session.query(
            where.instance,
            where.database,
            "SELECT constraint_schema, constraint_name FROM information_schema.table_constraints",
        )
        place.taken |= {str(row[1]).lower() for row in keys.rows if str(row[0] or "") == schema}
        return place

    async def copied_node_id(self, place_node_id: str, name: str) -> str:
        where = named(place_node_id)
        database = where.database or ""
        schema = where.schema
        if schema is None:
            schema = Dialect.of(await self._session.dialect(where.instance, database)).default_schema
        return table_id(where.instance, database, schema, name)

    async def free_table_names(self, place_node_id: str, wanted: list[str]) -> list[str]:
        place = await self._place(place_node_id)
        taken = set(place.taken) if place is not None else set()
        free: list[str] = []
        for name in wanted:
            chosen = _free(name, taken)
            taken.add(chosen.lower())
            free.append(chosen)
        return free

    async def plan_table_copy(self, request: TableCopyRequest) -> TableCopyPlan:
        plan = TableCopyPlan()

        def problem(node_id: str | None, message: str, kind: Literal["invalid", "conflict"] = "invalid") -> None:
            plan.problems.append(CopyProblem(node_id=node_id, message=message, kind=kind))

        if request.dialect != DIALECT:
            problem(None, say("These tables are described in another dialect"))
            return plan
        if len(request.tables) > MAX_COPIED_TABLES:
            problem(None, say("Copy at most {count} tables at a time", count=MAX_COPIED_TABLES))
            return plan
        place = await self._place(request.place_node_id)
        if place is None:
            problem(None, say("A table is created in a database or a schema"))
            return plan
        dialect = place.dialect
        quote = dialect.quote
        copies = {target.table.node_id: target.name for target in request.tables}
        seen: set[str] = set()
        for target in request.tables:
            table = target.table
            name = target.name
            if table.refusal is not None:
                problem(table.node_id, f"{table.name}: {table.refusal}")
                continue
            try:
                checked_name(name)
            except ValueError as refused:
                problem(table.node_id, str(refused))
                continue
            if name.lower() in seen:
                problem(table.node_id, say("Two tables cannot both be called {name}", name=name))
                continue
            seen.add(name.lower())
            if name.lower() in place.taken:
                problem(table.node_id, say("{name} is already there", name=name), kind="conflict")
                continue
            try:
                shape = json.loads(table.options or "")
                columns: list[dict[str, Any]] = shape["columns"]
            except (ValueError, KeyError, TypeError):
                problem(table.node_id, say("These tables are described in another dialect"))
                continue
            path = dialect.path(place.schema, name)
            lines: list[str] = []
            kinds: dict[str, SpannerType] = {}
            for column in columns:
                kind = KINDS.get(str(column.get("kind")))
                if kind is None:
                    problem(table.node_id, say('Unknown column type "{code}"', code=str(column.get("kind"))))
                    break
                written = type_sql(kind, dialect, length=column.get("length"), array=bool(column.get("array")))
                kinds[column["name"]] = SpannerType(
                    "ARRAY" if column.get("array") else kind.google, written,
                    element=SpannerType(kind.google, written) if column.get("array") else None,
                )
                lines.append(f"{quote(column['name'])} {written}" + (" NOT NULL" if column.get("not_null") else ""))
            else:
                key: list[list[str]] = shape.get("key") or []
                unkeyed = [one for one, _ in key if one not in kinds or not indexable(kinds[one], dialect)]
                if unkeyed:
                    problem(table.node_id, say('"{name}" has a type a primary key cannot hold', name=unkeyed[0]))
                    continue
                keyed = ", ".join(f"{quote(one)}" + (" DESC" if ordering == "DESC" else "") for one, ordering in key)
                if dialect.postgres:
                    keyed = ", ".join(quote(one) for one, _ in key)
                    statement = f"CREATE TABLE {path} (\n  " + ",\n  ".join([*lines, f"PRIMARY KEY ({keyed})"]) + "\n)"
                else:
                    statement = f"CREATE TABLE {path} (\n" + "".join(f"  {line},\n" for line in lines) + f") PRIMARY KEY ({keyed})"
                plan.statements.append(CopyStatement(node_id=table.node_id, title=say("Create table {name}", name=name), sql=statement))
                for index in shape.get("indexes") or []:
                    sql = self._index(place, path, name, index, kinds, plan)
                    if sql is not None:
                        plan.statements.append(
                            CopyStatement(node_id=table.node_id, title=say("Index {name}", name=index["name"]), sql=sql, stage="after")
                        )
                for link in table.links:
                    decision = target.links.get(link.name, "drop")
                    if decision == "drop":
                        continue
                    if decision == "copy":
                        if link.target_node_id not in copies:
                            problem(table.node_id, say("{name} points at a table this copy does not make", name=link.name))
                            continue
                        referenced = dialect.path(place.schema, copies[link.target_node_id])
                    else:
                        original = named(link.target_node_id)
                        if (original.instance, original.database) != (place.instance, place.database):
                            problem(table.node_id, say("{name} can keep its original only in the same database", name=link.name))
                            continue
                        referenced = dialect.path(link.target_schema, link.target_name)
                    constraint = _derived(f"FK_{name}_{link.target_name}", place.taken)
                    plan.statements.append(
                        CopyStatement(
                            node_id=table.node_id,
                            title=say("Foreign key {name}", name=constraint),
                            sql=f"ALTER TABLE {path} ADD CONSTRAINT {quote(constraint)} FOREIGN KEY ("
                            + ", ".join(quote(one) for one in link.columns)
                            + f") REFERENCES {referenced} ("
                            + ", ".join(quote(one) for one in link.target_columns)
                            + ")"
                            + (" ON DELETE CASCADE" if link.on_delete == "cascade" else ""),
                            stage="after",
                        )
                    )
                if request.rows:
                    plan.loads.append(
                        CopyLoad(node_id=table.node_id, schema_name=place.schema, name=name, columns=[str(one["name"]) for one in columns])
                    )
        return plan

    @staticmethod
    def _index(
        place: _Place, path: str, table: str, index: dict[str, Any], kinds: dict[str, SpannerType], plan: TableCopyPlan
    ) -> str | None:
        dialect = place.dialect
        quote = dialect.quote
        names = [str(one[0]) for one in index.get("columns") or []]
        if any(name not in kinds or not indexable(kinds[name], dialect) for name in names):
            plan.warnings.append(say("Index {name} is not made: one of its columns cannot be indexed here", name=index["name"]))
            return None
        if index.get("null_filtered") and dialect.postgres:
            plan.warnings.append(say("Index {name} keeps rows with an empty column here", name=index["name"]))
        name = _derived(f"{index['name']}_{table}", place.taken)
        words = "CREATE " + ("UNIQUE " if index.get("unique") else "")
        if index.get("null_filtered") and not dialect.postgres:
            words += "NULL_FILTERED "
        columns = ", ".join(quote(str(one[0])) + (" DESC" if one[1] == "DESC" else "") for one in index["columns"])
        storing = [one for one in index.get("storing") or [] if one in kinds]
        tail = ""
        if storing:
            tail = (" INCLUDE (" if dialect.postgres else " STORING (") + ", ".join(quote(one) for one in storing) + ")"
        target = dialect.path(place.schema, name) if dialect.postgres else quote(name) if place.schema == dialect.default_schema else f"{quote(place.schema)}.{quote(name)}"
        return f"{words}INDEX {target} ON {path} ({columns}){tail}"

    async def carry_table_copy(self, request: TableCopyRequest, rows_of: RowsOf, arrived: Arrived) -> None:
        plan = await self.plan_table_copy(request)
        if plan.problems:
            raise ValueError(plan.problems[0].message)
        place = await self._place(request.place_node_id)
        if place is None:
            raise ValueError(say("A table is created in a database or a schema"))
        made = [target.name for target in request.tables]
        step = say("Preparing the copy")
        try:
            step = say("Creating the tables")
            await self._session.update_ddl(place.instance, place.database, [one.sql for one in plan.statements if one.stage == "before"])
            for load in plan.loads:
                step = say("Rows of {table}", table=load.name)
                await self._load(place, load, rows_of, arrived)
            after = [one.sql for one in plan.statements if one.stage == "after"]
            if after:
                step = say("Indexes and keys")
                await self._session.update_ddl(place.instance, place.database, after)
        except BaseException as failure:
            await self._undo(place, made)
            if isinstance(failure, ValueError | AdapterError):
                said = str(failure) if isinstance(failure, ValueError) else failure.message
                raise ValueError(f"{step}: {said[:1].lower()}{said[1:]}") from None
            raise

    async def _load(self, place: _Place, load: CopyLoad, rows_of: RowsOf, arrived: Arrived) -> None:
        table = place.dialect.table_name(place.schema, load.name)
        step = max(1, MUTATION_VALUES // max(1, len(load.columns)))
        counted = {"rows": 0, "bytes": 0}
        held = b""
        batch: list[list[Any]] = []

        async def flush() -> None:
            rows = list(batch)

            async def work(transaction: Transaction) -> None:
                transaction.mutations.append({"insert": {"table": table, "columns": load.columns, "values": rows}})

            await self._session.read_write(place.instance, place.database, work)
            counted["rows"] += len(rows)
            batch.clear()

        async for chunk in rows_of(load):
            counted["bytes"] += len(chunk)
            held += chunk
            *lines, held = held.split(b"\n")
            for line in lines:
                if line.strip():
                    batch.append(_row(line))
                    if len(batch) >= step:
                        await flush()
            await arrived(load, counted["rows"], counted["bytes"])
        if held.strip():
            batch.append(_row(held))
        if batch:
            await flush()
        await arrived(load, counted["rows"], counted["bytes"])

    async def _undo(self, place: _Place, made: list[str]) -> None:
        """Every table this copy made, dropped with what was made over it."""
        keys: list[str] = []
        indexes: list[str] = []
        tables: list[str] = []
        for name in made:
            try:
                facts = await read_table(self._session, place.instance, place.database, place.schema, name)
            except (AdapterError, Gone):
                continue
            if facts is None:
                continue
            keys += [f"ALTER TABLE {facts.path} DROP CONSTRAINT {place.dialect.quote(key.name)}" for key in facts.foreign_keys]
            indexes += [f"DROP INDEX {place.dialect.path(place.schema, index.name)}" for index in facts.indexes]
            tables.append(f"DROP TABLE {facts.path}")
        if tables:
            try:
                await self._session.update_ddl(place.instance, place.database, keys + indexes + tables, raises=False)
            except (AdapterError, Gone):
                return


def _row(line: bytes) -> list[Any]:
    try:
        found = json.loads(line)
    except ValueError:
        raise ValueError(say("A row did not arrive as Spanner's JSON")) from None
    if not isinstance(found, list):
        raise ValueError(say("A row did not arrive as Spanner's JSON"))
    return found


@dataclass
class _Rows:
    """Each table read in key order, every read of a database at one moment."""

    session: SpannerSession
    relation: SpannerRelation
    moments: dict[tuple[str, str], str] = field(default_factory=dict)

    def rows(self, node_id: str, columns: list[str]) -> AsyncIterator[bytes]:
        return self._read(node_id, columns)

    async def _read(self, node_id: str, columns: list[str]) -> AsyncIterator[bytes]:
        facts = await self.relation.facts(node_id)
        quote = facts.dialect.quote
        for name in columns:
            if facts.column(name) is None:
                raise ValueError(say('Relation has no column "{column}"', column=name))
        order = ", ".join(quote(name) for name in facts.key)
        names = ", ".join(quote(name) for name in columns)
        offset = 0
        place = (facts.instance, facts.database)
        while True:
            sql = f"SELECT {names} FROM {facts.path} ORDER BY {order} LIMIT {READ_PAGE} OFFSET {offset}"  # noqa: S608 - names are the table's own, quoted; numbers ours
            moment = self.moments.get(place)
            read_only: dict[str, Any] = {"readTimestamp": moment} if moment else {"strong": True, "returnReadTimestamp": True}
            body = {"sql": sql, "transaction": {"singleUse": {"readOnly": read_only}}}
            answer = await self.session.on_session(facts.instance, facts.database, "executeSql", body)
            if moment is None:
                stamp = ((answer.get("metadata") or {}).get("transaction") or {}).get("readTimestamp")
                if stamp:
                    self.moments[place] = str(stamp)
            result = result_of(answer)
            if result.rows:
                yield b"".join(json.dumps(row, ensure_ascii=False).encode() + b"\n" for row in result.rows)
            if len(result.rows) < READ_PAGE:
                return
            offset += len(result.rows)


def _free(name: str, taken: set[str]) -> str:
    """The name, or the first `…_copy`, `…_copy_2` nothing holds."""
    if name.lower() not in taken:
        return name
    number = 1
    while True:
        candidate = f"{name}_copy" if number == 1 else f"{name}_copy_{number}"
        if candidate.lower() not in taken:
            return candidate
        number += 1
