"""Planning and creating one designed Spanner table (D117, D532).

The plan a person reviews and the statements that run come from one composer:
a `CREATE TABLE` with its primary key and foreign keys, then a `CREATE INDEX`
for each index and each unique key — Spanner keeps uniqueness as a unique
index. They are sent as one `updateDatabaseDdl`, in the database's dialect.

What is not offered is said beside the object that asks for it: a check, a
computed column or a default written as an expression (written in the
console), a collation, an unlogged or partitioned table, a key action on
update. Interleaving a table in a parent is written in the console too.
"""

import hashlib
import json
import re
from collections.abc import Sequence
from dataclasses import dataclass, field

from app.adapters.catalog import CatalogNode, SchemaNode
from app.adapters.spanner.catalog import SpannerCatalog
from app.adapters.spanner.ids import named, table_id
from app.adapters.spanner.inspection import relation_rows
from app.adapters.spanner.relation import SpannerRelation
from app.adapters.spanner.session import SpannerSession
from app.adapters.spanner.sql import Dialect
from app.adapters.spanner.types import parse_type
from app.adapters.spanner.vocabulary import (
    KINDS,
    design_types,
    index_methods,
    indexable,
    literal,
    type_sql,
)
from app.adapters.table_design import (
    DesignAbilities,
    DesignChoice,
    DesignColumn,
    DesignForeignKey,
    DesignIndex,
    DesignLimits,
    DesignRefused,
    HypertableOffer,
    IndexColumnKey,
    LiteralDefault,
    NoGeneration,
    PlannedStatement,
    PlanProblem,
    TableDefinition,
    TableDesignOptions,
    TablePlan,
    TablePlanRequest,
)
from app.adapters.words import worded_titles
from app.core.translation import N_, say

NAME_LIMIT = 128
_PLAIN_NAME = re.compile(r"[A-Za-z][A-Za-z0-9_]*")
_ACTIONS = {"no_action": N_("No action"), "cascade": N_("Cascade")}


@dataclass
class _Draft:
    instance: str
    database: str
    schema: str
    dialect: Dialect
    definition: TableDefinition
    columns: dict[str, DesignColumn]
    taken: set[str]
    used: set[str] = field(default_factory=set)
    problems: list[PlanProblem] = field(default_factory=list)

    def problem(self, message: str, *, object_id: str | None = None, at: str | None = None) -> None:
        self.problems.append(PlanProblem(object_id=object_id, field=at, message=message))

    def quote(self, name: str) -> str:
        return self.dialect.quote(name)

    @property
    def path(self) -> str:
        return self.dialect.path(self.schema, self.definition.name)


def _plain(name: str) -> bool:
    return len(name) <= NAME_LIMIT and _PLAIN_NAME.fullmatch(name) is not None


class SpannerTableDesign:
    def __init__(self, session: SpannerSession, catalog: SpannerCatalog, relation: SpannerRelation) -> None:
        self._session = session
        self._catalog = catalog
        self._relation = relation

    async def _destination(self, node_id: str) -> tuple[str, str, str, Dialect] | str:
        """The instance, database, schema and dialect a table is made in, or why not."""
        node = (await self._catalog.path_to(node_id))[-1]
        if not isinstance(node, SchemaNode):
            return say("A table is created in a database or a schema")
        where = named(node_id)
        assert where.database is not None
        dialect = Dialect.of(await self._session.dialect(where.instance, where.database))
        return where.instance, where.database, where.schema or dialect.default_schema, dialect

    async def table_design_options(self, node_id: str) -> TableDesignOptions:
        found = await self._destination(node_id)
        if isinstance(found, str):
            return TableDesignOptions(supported=False, reason=found)
        _, database, schema, dialect = found
        return TableDesignOptions(
            supported=True,
            schema_label=f"{database}.{schema}" if schema and schema != dialect.default_schema else database,
            types=worded_titles(design_types()),
            index_methods=worded_titles(index_methods(dialect)),
            reference_actions=[DesignChoice(code=code, title=say(title)) for code, title in _ACTIONS.items()],
            hypertable=HypertableOffer(offered=False),
            abilities=DesignAbilities(unique_constraints=True, foreign_keys=True, index_direction=True, index_include=True),
            limits=DesignLimits(name_bytes=NAME_LIMIT),
        )

    async def plan_table(self, request: TablePlanRequest) -> TablePlan:
        draft = await self._draft(request.node_id, request.definition)
        statements = await self._statements(draft)
        if draft.problems:
            return TablePlan(revision=request.revision, problems=draft.problems)
        return TablePlan(revision=request.revision, fingerprint=_fingerprint(request.node_id, statements), statements=statements)

    async def create_table(self, node_id: str, definition: TableDefinition, fingerprint: str) -> CatalogNode:
        """The reviewed table, composed again rather than taken from the client, made in one batch."""
        plan = await self.plan_table(TablePlanRequest(node_id=node_id, definition=definition))
        if plan.problems:
            raise DesignRefused(plan.problems[0])
        if plan.fingerprint != fingerprint:
            raise DesignRefused(
                PlanProblem(kind="conflict", message=say("The plan changed since it was reviewed; look at it again"))
            )
        found = await self._destination(node_id)
        assert not isinstance(found, str)
        instance, database, schema, _ = found
        await self._session.update_ddl(instance, database, [statement.sql for statement in plan.statements])
        return (await self._catalog.path_to(table_id(instance, database, schema, definition.name)))[-1]

    async def _draft(self, node_id: str, definition: TableDefinition) -> _Draft:
        found = await self._destination(node_id)
        if isinstance(found, str):
            raise ValueError(found)
        instance, database, schema, dialect = found
        rows = await relation_rows(self._session, instance, database)
        return _Draft(
            instance=instance,
            database=database,
            schema=schema,
            dialect=dialect,
            definition=definition,
            columns={column.id: column for column in definition.columns},
            taken={row.name.lower() for row in rows if row.schema == schema},
        )

    async def _statements(self, draft: _Draft) -> list[PlannedStatement]:
        definition = draft.definition
        if not _plain(definition.name):
            draft.problem(
                say("A name is letters, digits and underscores, starting with a letter, at most {limit}", limit=NAME_LIMIT),
                at="name",
            )
        elif definition.name.lower() in draft.taken:
            draft.problems.append(
                PlanProblem(field="name", kind="conflict", message=say('Something called "{name}" is already there', name=definition.name))
            )
        for refused, where, message in (
            (definition.persistence != "permanent", "persistence", N_("Every Spanner table is kept durably; there is no unlogged one")),
            (definition.partition is not None, "partition", N_("Spanner splits a table by its key itself; there is no partitioning to choose")),
            (definition.hypertable is not None, "hypertable", N_("A hypertable is TimescaleDB's, not Spanner's")),
            (definition.engine is not None, "engine", N_("Spanner has one kind of table")),
            (bool(definition.comment), "comment", N_("Spanner keeps no comment on a table")),
        ):
            if refused:
                draft.problem(say(message), at=where)
        for check in definition.checks:
            draft.problem(say("Write a check in the console: Spanner's checks are expressions"), object_id=check.id)
        key = self._key(draft)
        lines = self._columns(draft, set(key))
        constraints: list[str] = []
        for item in definition.foreign_keys:
            line = await self._foreign_key(draft, item)
            if line is not None:
                constraints.append(line)
        indexes = [self._index(draft, index) for index in definition.indexes]
        uniques = [self._unique(draft, unique.id, unique.column_ids, unique.name) for unique in definition.unique_constraints]
        if draft.problems:
            return []
        keyed = ", ".join(draft.quote(draft.columns[column_id].name) for column_id in key)
        if draft.dialect.postgres:
            body = ",\n  ".join([*lines, f"PRIMARY KEY ({keyed})", *constraints])
            statement = f"CREATE TABLE {draft.path} (\n  {body}\n)"
        else:
            body = "".join(f"  {line},\n" for line in [*lines, *constraints])
            statement = f"CREATE TABLE {draft.path} (\n{body}) PRIMARY KEY ({keyed})"
        planned = [PlannedStatement(title=say("Table {name}", name=definition.name), sql=statement)]
        planned += [item for item in [*indexes, *uniques] if item is not None]
        return planned

    @staticmethod
    def _key(draft: _Draft) -> list[str]:
        key = draft.definition.primary_key
        if key is None:
            draft.problem(say("A Spanner table needs a primary key"), at="primary_key")
            return []
        for column_id in key.column_ids:
            column = draft.columns.get(column_id)
            if column is None:
                draft.problem(say("That names a column which is not there"), at="primary_key")
                return []
            if not _indexable(draft, column):
                draft.problem(say('"{name}" has a type a primary key cannot hold', name=column.name), object_id=column.id, at="type")
        return list(key.column_ids)

    @staticmethod
    def _columns(draft: _Draft, keyed: set[str]) -> list[str]:
        lines: list[str] = []
        seen: set[str] = set()
        for column in draft.definition.columns:
            if not _plain(column.name):
                draft.problem(say("A name is letters, digits and underscores, starting with a letter, at most {limit}", limit=NAME_LIMIT), object_id=column.id, at="name")
            if column.name.lower() in seen:
                draft.problem(say('Two columns cannot both be called "{name}"', name=column.name), object_id=column.id, at="name")
            seen.add(column.name.lower())
            kind = KINDS.get(column.type.code)
            if kind is None:
                draft.problem(say('Unknown column type "{code}"', code=column.type.code), object_id=column.id, at="type")
                continue
            if column.type.precision is not None or column.type.scale is not None or (column.type.length is not None and not kind.sized):
                draft.problem(say("{title} takes no length, precision or scale", title=say(kind.title)), object_id=column.id, at="type")
            if column.type.dimensions > 1:
                draft.problem(say("{title} cannot be held in a list here", title=say(kind.title)), object_id=column.id, at="type")
            if column.collation:
                draft.problem(say("Spanner has no collations"), object_id=column.id, at="collation")
            if column.comment:
                draft.problem(say("Spanner keeps no comment on a column"), object_id=column.id, at="comment")
            sql = type_sql(kind, draft.dialect, length=column.type.length, array=column.type.dimensions == 1)
            line = f"{draft.quote(column.name)} {sql}"
            if column.not_null or column.id in keyed:
                line += " NOT NULL"
            generation = column.generation
            if isinstance(generation, LiteralDefault):
                try:
                    written = literal(parse_type(sql, postgres=draft.dialect.postgres), generation.value, draft.dialect)
                except ValueError:
                    draft.problem(say("The column's type cannot hold that default"), object_id=column.id, at="generation")
                    written = ""
                line += f" DEFAULT {written}" if draft.dialect.postgres else f" DEFAULT ({written})"
            elif not isinstance(generation, NoGeneration):
                draft.problem(say("Write a computed column or a default expression in the console"), object_id=column.id, at="generation")
            lines.append(line)
        return lines

    async def _foreign_key(self, draft: _Draft, item: DesignForeignKey) -> str | None:
        if item.on_update != "no_action" or item.on_delete not in _ACTIONS:
            draft.problem(say("Spanner's foreign keys take no action on update, and on delete cascade or nothing"), object_id=item.id)
            return None
        if item.deferrable or item.match != "simple":
            draft.problem(say("Spanner's foreign keys are checked at once and match simply"), object_id=item.id)
            return None
        target = named(item.target_node_id) if item.target_node_id.count(".") == 3 else None
        if target is None or target.instance != draft.instance or target.database != draft.database or target.table is None:
            draft.problem(say("A foreign key points at a table of the same database"), object_id=item.id)
            return None
        try:
            facts = await self._relation.facts(item.target_node_id)
        except (ValueError, LookupError):
            draft.problem(say("That names a table which is not there"), object_id=item.id)
            return None
        names = []
        for column_id in item.column_ids:
            column = draft.columns.get(column_id)
            if column is None:
                draft.problem(say("That names a column which is not there"), object_id=item.id)
                return None
            names.append(column.name)
        for name in item.target_columns:
            if facts.column(name) is None:
                draft.problem(say("That names a column which is not there"), object_id=item.id)
                return None
        name = item.name or self._derived(draft, f"FK_{draft.definition.name}_{facts.name}")
        draft.used.add(name)
        rule = " ON DELETE CASCADE" if item.on_delete == "cascade" else ""
        return (
            f"CONSTRAINT {draft.quote(name)} FOREIGN KEY ({', '.join(draft.quote(n) for n in names)}) "
            f"REFERENCES {facts.path} ({', '.join(draft.quote(n) for n in item.target_columns)}){rule}"
        )

    def _index(self, draft: _Draft, index: DesignIndex) -> PlannedStatement | None:
        if index.predicate is not None:
            draft.problem(say("A Spanner index has no condition here"), object_id=index.id)
            return None
        if index.method not in {option.code for option in index_methods(draft.dialect)}:
            draft.problem(say("Unknown index method: {method}", method=index.method), object_id=index.id)
            return None
        parts: list[str] = []
        stems: list[str] = []
        for key in index.keys:
            if not isinstance(key, IndexColumnKey):
                draft.problem(say("A Spanner index covers columns, not expressions"), object_id=index.id)
                return None
            column = draft.columns.get(key.column_id)
            if column is None:
                draft.problem(say("That names a column which is not there"), object_id=index.id)
                return None
            if not _indexable(draft, column):
                draft.problem(say('"{name}" has a type an index cannot hold', name=column.name), object_id=index.id)
                return None
            parts.append(draft.quote(column.name) + (" DESC" if key.direction == "desc" else ""))
            stems.append(column.name)
        stored = []
        for column_id in index.include_column_ids:
            column = draft.columns.get(column_id)
            if column is None:
                draft.problem(say("That names a column which is not there"), object_id=index.id)
                return None
            stored.append(draft.quote(column.name))
        name = index.name or self._derived(draft, ("UX_" if index.unique else "IX_") + draft.definition.name + "_" + "_".join(stems))
        if not _plain(name) or name in draft.used:
            draft.problem(say('An index cannot be called "{name}" here', name=name), object_id=index.id, at="name")
            return None
        draft.used.add(name)
        words = "CREATE " + ("UNIQUE " if index.unique else "") + ("NULL_FILTERED " if index.method == "null_filtered" else "")
        sql = f"{words}INDEX {draft.quote(name)} ON {draft.path} ({', '.join(parts)})"
        if stored:
            sql += (" INCLUDE (" if draft.dialect.postgres else " STORING (") + ", ".join(stored) + ")"
        return PlannedStatement(object_id=index.id, title=say("Index {name}", name=name), sql=sql)

    def _unique(self, draft: _Draft, object_id: str, column_ids: list[str], name: str) -> PlannedStatement | None:
        columns = [draft.columns.get(column_id) for column_id in column_ids]
        if any(column is None for column in columns):
            draft.problem(say("That names a column which is not there"), object_id=object_id)
            return None
        names = [column.name for column in columns if column is not None]
        chosen = name or self._derived(draft, f"UX_{draft.definition.name}_" + "_".join(names))
        draft.used.add(chosen)
        sql = f"CREATE UNIQUE INDEX {draft.quote(chosen)} ON {draft.path} ({', '.join(draft.quote(n) for n in names)})"
        return PlannedStatement(object_id=object_id, title=say("Unique key {name}", name=chosen), sql=sql)

    @staticmethod
    def _derived(draft: _Draft, stem: str) -> str:
        stem = re.sub(r"[^A-Za-z0-9_]", "_", stem)[: NAME_LIMIT - 4]
        candidate, number = stem, 2
        while candidate in draft.used:
            candidate, number = f"{stem}_{number}", number + 1
        return candidate


def _indexable(draft: _Draft, column: DesignColumn) -> bool:
    kind = KINDS.get(column.type.code)
    if kind is None:
        return True
    sql = type_sql(kind, draft.dialect, length=column.type.length, array=column.type.dimensions == 1)
    return indexable(parse_type(sql, postgres=draft.dialect.postgres), draft.dialect)


def _fingerprint(node_id: str, statements: Sequence[PlannedStatement]) -> str:
    body = json.dumps({"node": node_id, "statements": [item.sql for item in statements]}, separators=(",", ":"), ensure_ascii=False)
    return hashlib.sha256(body.encode("utf-8")).hexdigest()
